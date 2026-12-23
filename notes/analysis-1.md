# 문제 1 원인 분석 — 상품 목록이 상품이 늘수록 느려진다

이번 분석에서는 앱 코드를 고치지 않았다.

## 1. 원인

목록 조회는 1번이지만, 표의 **행마다** DB를 5번 더 부른다(N+1 쿼리).

### 요청이 지나가는 길

1. 주소 `/products/` → `catalog/urls.py:9` → `views.product_list`
2. 뷰 `catalog/views.py:29` — `Product.objects.filter(is_active=True).order_by(...)`. 함께 읽어 오는 것(`select_related` · `prefetch_related`)이 없다.
3. 템플릿 `templates/catalog/product_list.html:17` — 행을 돌며 아래를 부른다.
4. 모델 `catalog/models.py:51-72` — 속성마다 새 쿼리를 보낸다.

### 행마다 나가는 쿼리

| 칸 | 템플릿 | 코드 | 행당 쿼리 |
|---|---|---|---|
| 종류 | `product_list.html:20` `product.category.name` | 관계를 그때 읽는다(`views.py:29`에 `select_related` 없음) | 1 |
| 주요 재료 | `:23` `product.ingredient_names` | `models.py:54` `self.ingredients.order_by("name")` | 1 |
| 재고 | `:24` `product.stock_total` (`with`로 1번만 계산) | `models.py:62` `aggregate(Sum)` | 1 |
| 평균 별점 | `:27` `product.rating_summary`를 **2번** 부른다(class 판단 + 글자) | `models.py:68` `aggregate(Sum, Count)` | 2 |

정가(`:21`), 회원가(`:22`), 상품 링크(`:19`)는 DB를 부르지 않는다.

### 고정 쿼리

- 상품 목록 1번(`products|length`가 읽고 `for`가 그 결과를 다시 쓴다)
- 종류 필터 1번(`views.py:11`)
- 종류를 골랐을 때만 종류 찾기 1번(`views.py:33`)

### 잰 숫자와 맞춰 보기

| 화면 | 상품 수 n | 계산 | 계산값 | 잰 값 |
|---|---|---|---|---|
| 케이크 | 20 | 3 + 5×20 | 103 | 103 |
| 식빵·하드빵 | 120 | 3 + 5×120 | 603 | 603 |
| 전체 | 600 | 2 + 5×600 | 3,002 | 3,002 |

케이크 목록을 `?sql=1`로 열어 패턴별 횟수도 확인했다: 리뷰 집계 40 · 종류 20 · 재료 20 · 재고 집계 20 · 고정 3(종류 찾기 · 상품 목록 · 종류 필터).

## 2. 고치는 방법 두 가지

| | A. 미리 한꺼번에 읽기(추천) | B. 목록 쿼리에서 DB가 계산 |
|---|---|---|
| 방법 | `select_related("category")` + `prefetch_related`로 재료 · 영업 매장 재고 · 보이는 리뷰를 한 번씩 읽고, 모델 속성은 미리 읽은 것이 있으면 그것을 쓴다 | `annotate` + `Subquery`로 재고 합 · 별점 합 · 리뷰 수를 목록 쿼리에 붙이고, 템플릿이 그 값을 읽는다 |
| 바꾸는 파일 | 2개: `catalog/models.py` · `catalog/views.py` | 3개: `catalog/views.py` · `templates/catalog/product_list.html` · `catalog/models.py`(별점 형식을 함께 쓰려면) |
| 쿼리 수(코드 설계상 예상) | 전체 5, 종류 선택 6 | A보다 1~2개 적음(재료는 여전히 미리 읽기가 필요) |
| 화면 값 | R3 · R4 · R5 계산식을 그대로 쓴다 | 템플릿 표현이 바뀐다. 속성과 같은 이름으로는 `annotate`할 수 없다 |
| 위험 | 리뷰 · 재고 행을 메모리로 읽어 온다(데이터가 늘면 전송량도 는다) | 재고와 리뷰를 JOIN하면 합이 부풀려진다. `Subquery`로 나눠야 한다 |

**추천: A.** 바꾸는 파일이 적고, 화면 값을 만드는 식을 다시 쓰지 않는다.

### A를 할 때 지킬 것

- 속성은 미리 읽은 것이 **없어도** 지금처럼 동작해야 한다. 상품 상세는 `rating_summary`를 미리 읽기 없이 쓴다(`product_detail.html:21`).
- 영업 매장(`store__is_open=True`) · 숨김 제외(`is_hidden=False`) 조건을 미리 읽기 쪽에도 같이 둔다.
- 그 조건(미리 읽기 정의)은 `models.py`에 둔다. 뮤테이션 `closed-store-stock`이 `catalog/models.py`의 `store__is_open=True`만 바꾸므로, 조건을 `views.py`로 옮기면 목록에는 버그가 들어가지 않아 검사가 약해진다(`harness/problems/p1_product_list.py`).
- 재료 미리 읽기에 가나다순 정렬을 넣는다(R3).
- 템플릿이 별점을 2번 부르는 것은 A에서는 추가 쿼리가 없으므로 템플릿을 고치지 않는다.
- 페이지 나누기 · 화면 캐시는 쓰지 않는다(제약 1 · 2).

### 한계

A와 B 모두 **쿼리 수**를 상품 수와 무관하게 만든다. 600행을 그리는 시간은 행 수에 따라 계속 늘어난다(제약 1 때문에 한 화면에 다 그린다). 요청서 완료 조건 「여는 시간이 함께 늘지 않는다」를 글자 그대로 만족시키지는 못한다. 검증 기준 G1은 쿼리 수로 잰다. 고친 뒤 시간은 `--label after`로 확인한다.

## 3. 영향 범위

### 수정 파일

`catalog/models.py` · `catalog/views.py`

### 건드리지 않을 파일

`templates/` 전체 · `catalog/shop_views.py` · `catalog/templatetags/` · `catalog/context_processors.py` · `reservations/` · `bakery/` · `catalog/migrations/`(모델 필드를 바꾸지 않는다) · seed · `harness/`의 `.py`

### 함께 바뀌는 화면과 기능

| 화면 | 기능 | 검증 기준 번호 |
|---|---|---|
| 상품 목록 | 판매 중인 상품만 보인다 | R1 |
| 상품 목록 | 종류 순서 · 상품명 가나다순 | R2 |
| 상품 목록 | 주요 재료 3개 + 「외 N개」 | R3 |
| 상품 목록 | 영업 매장 재고 합 · 「품절」 | R4 |
| 상품 목록 | 평균 별점(리뷰 수) · 「리뷰 없음」 | R5 |
| 상품 목록 | 상품명 → 상세 링크 | R6 |
| 상품 목록 | 재고 · 리뷰 변경이 다음 요청에 보인다 | R7 |
| 상품 목록 | 종류 이름 · 정가 칸 | 새 기능 |
| 상품 목록 | 골드 회원일 때 회원가 칸(값을 만드는 코드는 안 바뀐다) | 새 기능 |
| 상품 목록 | 제목의 상품 개수 「N개」 · 빈 목록 안내 | 새 기능 |
| 상품 목록 | 종류를 골라 보기(없는 종류는 404) | 새 기능 |
| 상품 상세 | 리뷰 제목의 평균 별점(`rating_summary` 공용) | R5 |

영향이 없는 곳: 홈(`category_nav`를 안 바꾼다) · 장바구니 · 주문 · 예약(바꾸는 속성과 목록 뷰를 쓰지 않는다. 검색: `ingredient_names` · `stock_total`은 `product_list.html`에서만 쓴다).

### 지킬 기능 후보

R1~R7, 상세 화면의 별점, 골드 회원가 칸, 상품 개수, 종류 선택.
지금 `notes/keep-1.md`에는 「재고가 없으면 품절」 하나만 있다. 나머지는 체크리스트에 없다.

## 4. 수정 파일의 근거 — 쓰는 곳 검색

검색 범위: 앱 전체(`.venv` · `.git` · `__pycache__` · `*.md` · `*.json` 제외). `Product` 조회는 `catalog` · `reservations` · `bakery`의 `.py`(seed · 테스트 제외).

| 찾은 것 | 쓰는 곳 | 판단 |
|---|---|---|
| `ingredient_names` | 정의 `catalog/models.py:52` / 사용 `product_list.html:23` | 목록만 쓴다 |
| `stock_total` | 정의 `models.py:60` / 사용 `product_list.html:24` | 목록만 쓴다 |
| `rating_summary` | 정의 `models.py:66` / 사용 `product_list.html:27`, `product_detail.html:21` | 목록과 상세가 함께 쓴다 |
| `product_list` 뷰 | `catalog/urls.py:9`, 정의 `views.py:27`, 템플릿 지정 `views.py:40` | 주소 하나만 부른다. `bakery/diagnostics.py:7`은 설명 글, `harness/`는 검사 도구 |
| `Product` 조회 | `views.py:18`(홈 개수) · `views.py:29`(목록) · `shop_views.py:15,42,62,82` · `reservations/views.py:21,32` | 행마다 쿼리를 내는 속성이 붙는 목록 조회는 `views.py:29`뿐 |

### 그래서 두 파일인 이유

- `views.py`: 미리 읽기(`select_related` · `prefetch_related`)는 목록을 만드는 조회에 붙인다.
- `models.py`: 속성 안의 `self.ingredients.order_by(...)` · `self.stocks.filter(...)` · `self.reviews.filter(...)`는 미리 읽은 결과를 쓰지 않고 다시 조회한다(Django 동작). 속성도 함께 바꿔야 한다.
