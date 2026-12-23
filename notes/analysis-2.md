# 문제 2 회원가 — 원인 분석

## 1. 요청 주소부터 따라간 길

| 화면 | 주소 → 뷰 → 계산 → 템플릿 |
|---|---|
| 목록 | `catalog/urls.py:9` → `views.py:27-45 product_list` → `templatetags/member.py:14-18` → `product_list.html:22` |
| 상세 | `urls.py:10` → `shop_views.py:14-28` (계산 17-19) → `product_detail.html:9` |
| 담기 | `urls.py:13` → `shop_views.py:41-50` (세션에는 slug·수량만) |
| 장바구니 | `urls.py:12` → `shop_views.py:59-75` (계산 68-73) → `cart.html:13,15,20` |
| 주문 | `urls.py:15` → `shop_views.py:79-101` (계산 91-97, 저장 96·99) → `urls.py:16` → `shop_views.py:104-106` → `order_complete.html:12,14,19` |
| 머리글 | `context_processors.py:6-13` → `base.html:57` → `partials/header_extra.html:11` |
| 등급 선택 | `urls.py:11` → `shop_views.py:32-37` |

표시 형식은 `bakery_format.py:9-12 won`, 설정은 `bakery/settings.py:69 {"basic": 0, "gold": 10}`.

## 2. 원인 후보를 잰 값으로 거르기 (골드 · 4,350원 · 2개)

| 후보 | 코드에서 읽은 결과 | 잰 값 | 판정 |
|---|---|---|---|
| 장바구니의 반올림 (`shop_views.py:70`) | 3,920 / 7,840 | 3,920 / 7,840 | 원인 |
| float 오차 | 4350×0.9 = 정확히 3915.0 | — | 원인 아님 |
| 주문의 `int(float)//10*10` (`:92`) | 3,910 / 7,820 | 7,820 | 지금은 규칙과 같음. 다만 0.9 고정 |
| 상세·목록 정수 계산 | 3,910 | 3,910 | 규칙과 같음 |
| 표시 필터 `won` | `int(value)`와 쉼표만 | — | 원인 아님 |

장바구니 계산: 0.9(double) = 0.9000000000000000222… → ×4350 = 3915.0000000000000966… → ulp(3915) = 2⁻⁴¹ ≈ 4.5e-13 이므로 3915.0 → `Decimal(3915.0)` = 3915 → `quantize(1E1, ROUND_HALF_UP)`: 391.5 → 392 → 3920.
HALF_EVEN도 3920, ROUND_DOWN이면 3910.

- 시드의 생성 가격은 50원 단위다(`catalog/seeding.py:92`). 10%에서는 50원의 홀수 배인 가격이 모두 할인값 끝자리 5가 되어 장바구니만 10원 높아진다.
- 15%에서 숫자만 0.85로 바꾸면: 4350×0.85 = 3697.5 → HALF_UP → 3,700 (규칙 3,690). 손 계산(추측).

측정(`measure.py 2 --label analysis`): 목록 3,910 · 상세 3,910 · 장바구니 3,920/7,840 · 주문 7,820 · 배너 10% · 설정 반영 화면 2/5 · 설정 참조 2곳(`shop_views.py:17`, `member.py:16`) · 하드코딩 3곳(`shop_views.py:70`, `:92`, `header_extra.html:11`) · 15%로 바꿀 곳 4곳.

15%로 바꿀 곳 4곳: `bakery/settings.py:69`(설정값, 운영팀이 바꿈) · `catalog/shop_views.py:70`(장바구니) · `catalog/shop_views.py:92`(주문) · `templates/partials/header_extra.html:11`(배너).

## 3. 고칠 방법 비교

| 항목 | A. `catalog/pricing.py` 신설 | B. 기존 `templatetags/member.py`로 모음 (추천) |
|---|---|---|
| 바꾸는 것 | 새 모듈에 계산·할인율. 뷰·필터·context processor가 사용, 배너는 context 값 | `member_price`를 유일한 계산으로, 새 필터 `discount_rate`. 뷰가 함수 호출, 배너는 필터 |
| 파일 | 5개 (pricing.py, shop_views.py, member.py, context_processors.py, header_extra.html) | 3개 (member.py, shop_views.py, header_extra.html) |
| 예상 결과 | 설정 반영 5/5, 참조 1, 하드코딩 0, 바꿀 곳 1 | 같음 (실행 전 예상) |
| 화면 값 | 장바구니만 3,920→3,910 / 7,840→7,820 | 같음 |
| 위험 | 파일이 많고 공용 context processor를 건드림 | 뷰가 templatetags에서 import 한다(계층이 어색함) |

추천 B: 화면 값은 규칙과 다른 것만 바뀌고, 바꾸는 파일이 적다. 검사 도구 `APP_CODE`에 `catalog/pricing.py`가 있지만(`harness/problems/p2_member_price.py:26-27`) 필수 조건으로 보이지는 않는다(추측).

## 4. 고칠 때 지킬 것

- 일반 등급은 정가를 그대로 돌려준다. 할인율 0으로 같은 식을 태우면 10원 미만이 있는 정가가 깎인다(P1 위반). 지금 `member_price`와 상세의 식은 그렇게 깎지만, 화면에는 골드일 때만 보여서 드러나지 않는다(`product_list.html:22`, `product_detail.html:9`). 장바구니·주문이 함께 쓰면 드러난다.
- `product_detail`에는 지역 변수 `member_price`(`shop_views.py:19`)가 있다. 같은 이름의 함수를 import 하면 `UnboundLocalError`가 나므로 지역 변수를 없앤다.
- `header_extra.html`은 include 파일이라 그 파일 안에 `{% load member %}`가 필요하다. 틀리면 `base.html`을 쓰는 모든 화면이 깨진다.
- 설정 참조는 한 곳이어야 한다(G2). 검사 도구는 `settings.MEMBER_DISCOUNT_RATES`를 찾는다(`p2_member_price.py:40`).
- `catalog/*.py`의 docstring과 템플릿에 `10%`, `0.9`를 적지 않는다(`:42`, `#` 주석만 제외됨).
- 주문에 저장된 단가·금액은 바꾸지 않는다. 지난 주문은 당시 금액으로 보인다(`shop_views.py:104-106`).
- 배너의 문구 형식 「골드 회원 N% 할인」과 `id="member-banner"`는 유지한다(`pricing_flow.py:55`).

## 5. 범위와 검색 결과

- `member_price` 사용처: `product_list.html:2,22`. (`shop_views.py:19,22`와 `product_detail.html:9`는 같은 이름의 context 값)
- `MEMBER_DISCOUNT_RATES`: `settings.py:69`, `member.py:16`, `shop_views.py:17`
- 할인 글자: `shop_views.py:69,70,92`, `header_extra.html:11`
- `header_extra.html` include: `base.html:57`. `base.html`을 잇는 것: home, product_list, product_detail, cart, order_complete, reservations/new, reservations/done
- `reservations/`는 `catalog.models`의 Product·Store만 가져다 쓴다(`views.py:10`, `models.py:5`, `seeding.py:7`). 회원가 코드는 쓰지 않는다.
- `Order`·`OrderLine`: `shop_views.py`, `management/commands/seed.py:26-27`

수정 파일: `catalog/templatetags/member.py` · `catalog/shop_views.py` · `templates/partials/header_extra.html`

건드리지 않을 파일: `bakery/settings.py`(제약 3), `context_processors.py`(등급만 넘김), `views.py`·`product_list.html`(필터 이름·인자 그대로), `product_detail.html`·`cart.html`·`order_complete.html`(값을 보이기만 함), `bakery_format.py`(제약 4), `models.py`, `base.html`, `reservations/`

## 6. 남는 점

- `test_1_features.test_r9_gold_member_price_column`은 설정을 덮어쓰지 않고 3,910원을 기대한다. 운영팀이 설정을 15%로 바꾸면 이 테스트는 실패하게 된다. 이번 수정으로 생기는 문제는 아니고, 베이스라인 테스트라 고치지 않는다. 문제 2 테스트는 할인율을 `override_settings`로 고정하는 편이 안전하다.
- 체크리스트(`notes/keep-2.md`)에 없는 영향 기능: 골드 회원가, 줄 금액·합계, 배너 할인율, 주문 저장과 장바구니 비우기, 머리글 등급 선택.
