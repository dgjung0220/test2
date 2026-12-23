# 문제 3 픽업 예약 — 원인 분석

## 코드 경로
- `bakery/urls.py:5` → `reservations/urls.py:8` (`/reservations/new/`) → `views.py:18 reservation_new`
- 입력 해석 `views.py:30-39` → `pickup_at` `:42`(서울 시각 aware) → 판단 `:47-70`(수량 → 날짜 → 휴무 → 영업시간 → 2시간 → 한도)
- 저장 · 알림 `:78-83` → `done.html`, 거절 → `new.html`. 둘 다 `_status.html`을 include하고 데이터는 `status.py:daily_status`
- 모델: `PickupSetting.closed_weekday`(0=월, `models.py:14,18`), `DailyCapacity`, `Reservation.pickup_at`, `Notification`
- 설정: `TIME_ZONE="Asia/Seoul"`, `USE_TZ=True`, `RESERVATION_*`(`settings.py:59-61,72-76`)

## 원인 1 — 휴무 요일 (RP1)
`views.py:51` `int(pickup_date.strftime("%w")) == setting.closed_weekday`
`%w`는 0=일 … 6=토, 설정은 0=월 … 6=일이다.

| 픽업 | %w | weekday() | 본점(0) 지금 | 규칙 |
|---|---|---|---|---|
| 12-07(월) | 1 | 0 | 받음 | 거절 |
| 12-06(일) | 0 | 6 | 「월요일」 휴무로 거절 | 받음 |
| 12-02(수) | 3 | 2 | 받음 | 받음 |

다른 설정도 하루씩 밀린다(`reservations/seeding.py:12-21`): 강남점(6=일)은 토요일을, 판교점(1=화)은 월요일을, 일산점(2=수)은 화요일을 막는다.

## 원인 2 — 하루 한도 (RP6)
`views.py:66` `filter(store=store, product=product, pickup_at=pickup_at)`
본점 호두 깜빠뉴(한도 12), 12-02:
1. 11:00 10개: already=0, 0+10 ≤ 12 → 저장
2. 12:00 10개: 시각이 12:00인 예약 없음 → already=0, 0+10 ≤ 12 → 저장
3. 「예약 현황」은 서울 날짜로 묶으므로(`status.py:25-26`) 합계 20 > 12 → 「한도 초과」

기본 한도 20을 쓰는 매장 · 상품도 같은 방식으로 시각별로 센다.

## 측정 (2026-12-23, 지금 = 2026-12-01 14:00 고정)
`harness/results/3/measure-analysis.json`: 2/5 (휴무 0/2, 한도 2/3). `measure-repro.json`과 같다.
10+10=20은 측정 경우에 없어 코드로만 계산했다.

## 독립성
휴무는 `:51` 분기, 한도는 `:63-70` 조회. 하나만 고치면 다른 증상은 남는다.

## 고칠 방법 비교
| | 방법 A (추천) | 방법 B |
|---|---|---|
| 바꾸는 것 | `:51`을 `pickup_date.weekday()`로, `:66`을 `pickup_at__date=pickup_date`로 | 휴무 판단을 `PickupSetting` 메서드로, 하루 합계를 `status.py`의 공용 함수로 옮김 |
| 파일 | `views.py` 1개, 2줄 | `views.py` · `models.py` · `status.py` |
| 예상 결과 | 5/5, 10+10의 둘째는 「남은 수량 2개」 | 같음 |
| 화면 값 | 규칙과 다른 판단만 바뀜 | 같음 |
| 위험 | 적음 | 「예약 현황」 표까지 건드리고 뮤테이션 대상 줄의 모양이 바뀔 수 있음 |

`pickup_at__date`는 USE_TZ=True에서 현재 시간대(서울)의 날짜로 비교한다(Django 동작, 여기서는 실행하지 않음).
08:00 서울 예약은 UTC로 전날이므로, UTC 날짜로 직접 자르는 구현은 안 된다.

## 고칠 때 지킬 것
- 판단 순서와 안내 문구 · 숫자 유지(제약 1 · 3). `WEEKDAYS[setting.closed_weekday]` 문구는 맞으므로 그대로 둔다.
- 거절하면 저장 0건, 성공하면 예약 1 + 알림 1(제약 2).
- `p3_pickup.py:89-125`의 뮤테이션이 찾는 문자열(`pickup_time > last_pickup`, `quantity > …`, 날짜 범위, 2시간 조건, `if already + quantity > daily_limit:`, `Notification.objects.create(`)을 유지한다.
- `max(daily_limit - already, 0)`(`:70`) 유지: 이미 초과된 날이 있으면 남은 수량이 음수가 된다.

## 해결되지 않는 것
- 이미 저장된 휴무일 · 한도 초과 예약은 남고 표에도 계속 보인다.
- (추측) `:63-78`은 확인과 저장 사이에 트랜잭션 · 잠금이 없어 동시 요청이면 한도를 넘을 수 있다. 재현하지 않았고 이번 요청 밖이다.

## 검색 결과와 범위
- `reservation_new` 호출: `reservations/urls.py:8`. 링크: `nav_extra.html:2`, `done.html:10`
- `daily_status`: `views.py:26,38,74,84`. `_status.html`: `new.html:23`, `done.html:11`
- `closed_weekday`: `models.py:14,18`, `seeding.py:34,43`, `views.py:51-52`
- `catalog/`의 예약 참조: `management/commands/seed.py:13-29`(데이터 삭제)만. 판단 코드는 쓰지 않는다.
- 수정: `reservations/views.py`
- 안 고침: `models.py`(번호 · 표시 맞음), `status.py`(날짜 기준 맞음), `urls.py`, `seeding.py`, `templates/reservations/`, `settings.py`, `catalog/`
- 체크리스트(`notes/keep-3.md`)에 없는 영향 기능: 예약 저장 · 알림, 2시간 뒤, 7일 이내, 1~10개, 하루 한도, 안내 우선순위, 예약 현황 표, 화면 기본값, 입력 오류 안내.
