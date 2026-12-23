"""문제 3 회귀 테스트: 고치기 전후 모두 통과해야 하는 픽업 예약 기능(검증 기준 harness/CONTRACT-3.md).

지금 = 2026-12-01(화) 14:00 서울 시각. 휴무 요일 판단과 시각이 다른 예약의 하루 합계는 재현 테스트가 맡는다.
"""

import re

from django.test import TestCase

from catalog.tests.factories import make_category, make_product
from reservations.models import DailyCapacity, Reservation
from reservations.tests.flow import at, frozen_now, make_pickup_store, product, reserve, saved_counts

NOW = "2026-12-01 14:00"
WALNUT = "walnut-campagne"  # 본점 하루 한도 12개
RYE = "rye-bread"  # 한도 행이 없는 상품(기본 20개)

DONE = "예약 완료"
MSG_QUANTITY = "한 번에 1~10개까지 예약할 수 있습니다."
MSG_DAYS = "픽업은 오늘부터 7일 이내로만 예약할 수 있습니다."
MSG_HOURS = "픽업 시각은 08:00~19:30 사이여야 합니다."
MSG_LEAD = "픽업은 지금부터 2시간 뒤부터 예약할 수 있습니다."
MSG_INPUT = "입력을 확인해 주세요(매장, 상품, 수량, 날짜, 시각)."


def msg_over(left):
    return f"선택한 날의 예약 가능 수량을 넘었습니다(남은 수량 {left}개)."


def accepted():
    return (DONE, 1, 1)  # (화면 결과, 늘어난 예약 수, 늘어난 알림 수)


def rejected(message):
    return (message, 0, 0)


class PickupTestCase(TestCase):
    """공통 Given: 지금 시각 고정, 본점(08:00~20:00, 월요일 휴무), 호두 깜빠뉴 한도 12개."""

    def setUp(self):
        self.enterContext(frozen_now(NOW))
        self.store = make_pickup_store("본점", opens=8, closes=20, closed_weekday=0)
        category = make_category("빵", "bread")
        walnut = make_product("호두 깜빠뉴", category, slug=WALNUT)
        make_product("호밀빵", category, slug=RYE)
        DailyCapacity.objects.create(store=self.store, product=walnut, daily_limit=12)

    def book(self, when, quantity, slug=WALNUT, store=None):
        """이미 저장돼 있는 예약(Given)."""
        Reservation.objects.create(
            store=store or self.store, product=product(slug), quantity=quantity, pickup_at=at(when), created_at=at(NOW)
        )

    def outcome(self, when, quantity, slug=WALNUT, store=None):
        """화면에서 예약하고 (화면 결과, 늘어난 예약 수, 늘어난 알림 수)를 돌려준다."""
        before = saved_counts()
        date, time = when.split(" ")
        message = reserve(self.client, store or self.store, slug, quantity, date, time)["message"]
        after = saved_counts()
        if re.fullmatch(r"예약 완료: 확인 번호 P\d{5}", message):
            message = DONE
        return (message, after["reservations"] - before["reservations"], after["notifications"] - before["notifications"])

    def check_rows(self, rows):
        """rows: [(픽업 일시, 수량, 기대 결과)] — 행마다 저장된 예약을 비우고 시작한다."""
        for when, quantity, expected in rows:
            with self.subTest(when=when, quantity=quantity):
                Reservation.objects.all().delete()  # Given
                actual = self.outcome(when, quantity)  # When
                self.assertEqual(actual, expected, f"{when} {quantity}개 기대 {expected} 지금 {actual}")  # Then


class PickupFeatureTest(PickupTestCase):
    # 기능: 규칙을 모두 지킨 예약은 받고, 예약 1건과 매장 알림 1건을 저장한다 (OK) · F-PICKUP-001 · T-PICKUP-001-FUNC-001
    def test_ok_saves_reservation_and_notification(self):
        self.check_rows([("2026-12-02 11:00", 2, accepted())])

    # 기능: 픽업 시각은 영업시간 안, 마감 30분 전까지만 받는다 (RP2) · F-PICKUP-002 · T-PICKUP-002-FUNC-001
    def test_rp2_opening_hours_boundaries(self):
        self.check_rows([
            ("2026-12-02 19:30", 2, accepted()),
            ("2026-12-02 19:31", 2, rejected(MSG_HOURS)),
            ("2026-12-02 08:00", 2, accepted()),
            ("2026-12-02 07:59", 2, rejected(MSG_HOURS)),
        ])

    # 기능: 픽업은 지금부터 2시간 뒤부터 받는다 (RP3) · F-PICKUP-003 · T-PICKUP-003-FUNC-001
    def test_rp3_two_hours_from_now(self):
        self.check_rows([
            ("2026-12-01 16:00", 2, accepted()),
            ("2026-12-01 15:59", 2, rejected(MSG_LEAD)),
        ])

    # 기능: 픽업 날짜는 오늘부터 7일 이내만 받는다 (RP4) · F-PICKUP-004 · T-PICKUP-004-FUNC-001
    def test_rp4_within_seven_days(self):
        self.check_rows([
            ("2026-12-01 16:00", 2, accepted()),
            ("2026-11-30 11:00", 2, rejected(MSG_DAYS)),
            ("2026-12-08 11:00", 2, accepted()),
            ("2026-12-09 11:00", 2, rejected(MSG_DAYS)),
        ])

    # 기능: 한 번에 1~10개만 받는다 (RP5) · F-PICKUP-005 · T-PICKUP-005-FUNC-001
    def test_rp5_one_to_ten(self):
        self.check_rows([
            ("2026-12-02 11:00", 1, accepted()),
            ("2026-12-02 11:00", 0, rejected(MSG_QUANTITY)),
            ("2026-12-02 11:00", 10, accepted()),
            ("2026-12-02 11:00", 11, rejected(MSG_QUANTITY)),
        ])

    # 기능: 같은 시각에 몰린 예약이 하루 한도를 넘으면 남은 수량을 안내하고 거절한다 (RP6) · F-PICKUP-006 · T-PICKUP-006-FUNC-001
    def test_rp6_daily_limit_at_same_time(self):
        other_store = make_pickup_store("강남점", closed_weekday=6)
        when = "2026-12-02 11:00"
        others = [("2026-12-03 11:00", WALNUT, None), (when, RYE, None), (when, WALNUT, other_store)]
        for name, existing, slug, quantity, expected in [
            ("딱 채움", [(when, 10, WALNUT, None)], WALNUT, 2, accepted()),
            ("하나 넘음", [(when, 10, WALNUT, None)], WALNUT, 3, rejected(msg_over(2))),
            ("이미 초과", [(when, 15, WALNUT, None)], WALNUT, 1, rejected(msg_over(0))),
            ("기본 한도 딱", [(when, 19, RYE, None)], RYE, 1, accepted()),
            ("기본 한도 넘음", [(when, 19, RYE, None)], RYE, 2, rejected(msg_over(1))),
            ("다른 날·상품·매장", [(w, 10, s, st) for w, s, st in others], WALNUT, 10, accepted()),
        ]:
            with self.subTest(name):
                Reservation.objects.all().delete()  # Given
                for booked_at, booked, booked_slug, booked_store in existing:
                    self.book(booked_at, booked, booked_slug, booked_store)
                actual = self.outcome(when, quantity, slug)  # When
                self.assertEqual(actual, expected, f"{name} 기대 {expected} 지금 {actual}")  # Then

    # 기능: 여러 규칙을 함께 어기면 우선순위가 가장 높은 안내 하나만 보인다 (PRIO) · F-PICKUP-007 · T-PICKUP-007-FUNC-001
    def test_prio_first_broken_rule_only(self):
        for when, quantity, full, message in [
            ("2026-12-09 11:00", 11, False, MSG_QUANTITY),  # 수량 > 날짜
            ("2026-12-02 19:45", 11, False, MSG_QUANTITY),  # 수량 > 영업시간
            ("2026-12-02 11:00", 11, True, MSG_QUANTITY),  # 수량 > 한도
            ("2026-12-09 19:45", 2, False, MSG_DAYS),  # 날짜 > 영업시간
            ("2026-11-28 07:00", 2, False, MSG_DAYS),  # 날짜 > 영업시간 · 2시간
            ("2026-12-09 11:00", 2, True, MSG_DAYS),  # 날짜 > 한도
            ("2026-12-01 07:00", 2, False, MSG_HOURS),  # 영업시간 > 2시간
            ("2026-12-02 19:45", 2, True, MSG_HOURS),  # 영업시간 > 한도
            ("2026-12-01 15:00", 2, True, MSG_LEAD),  # 2시간 > 한도
        ]:
            with self.subTest(when=when, quantity=quantity, full=full):
                Reservation.objects.all().delete()  # Given
                if full:
                    self.book(when, 12)
                actual = self.outcome(when, quantity)  # When
                self.assertEqual(actual, rejected(message), f"{when} {quantity}개 기대 「{message}」 지금 {actual}")  # Then


def status_table(response):
    """「예약 현황」 표에 보이는 줄: [(날짜, 매장, 상품, 합계, 한도, 상태)]. 빈 표는 안내 글자 한 칸."""
    table = re.search(r'id="reservation-status">(.*?)</table>', response.content.decode("utf-8"), flags=re.S).group(1)
    rows = []
    for row in re.findall(r"<tr>(.*?)</tr>", table, flags=re.S):
        cells = tuple(" ".join(re.sub(r"<[^>]+>", "", c).split()) for c in re.findall(r"<td[^>]*>(.*?)</td>", row, flags=re.S))
        if cells:
            rows.append(cells)
    return rows


class PickupScreenTest(PickupTestCase):
    # 기능: 「예약 현황」 표는 저장된 예약을 픽업 날짜 · 매장 · 상품별로 더하고, 하루 한도를 넘으면 「한도 초과」로 보인다 (STATUS) · F-PICKUP-010 · T-PICKUP-010-FUNC-001
    def test_status_table_sums_by_day(self):
        store = "본점 (08:00~20:00, 월요일 휴무)"

        def row(date, total, limit=12, state="정상", name="호두 깜빠뉴"):
            return (date, store, name, f"{total}개", f"{limit}개", state)

        for name, existing, expected in [
            ("예약 없음", [], [("아직 예약이 없습니다.",)]),
            ("같은 날 두 건", [("2026-12-02 08:00", 3), ("2026-12-02 11:00", 4)], [row("12-02(수)", 7)]),
            ("한도와 같음", [("2026-12-02 11:00", 12)], [row("12-02(수)", 12)]),
            ("한도 하나 넘음", [("2026-12-02 11:00", 13)], [row("12-02(수)", 13, state="한도 초과")]),
            ("기본 한도", [("2026-12-02 11:00", 20, RYE)], [row("12-02(수)", 20, limit=20, name="호밀빵")]),
            ("날짜순", [("2026-12-03 11:00", 4), ("2026-12-02 11:00", 5)], [row("12-02(수)", 5), row("12-03(목)", 4)]),
        ]:
            with self.subTest(name):
                Reservation.objects.all().delete()  # Given
                for booking in existing:
                    self.book(*booking)
                actual = status_table(self.client.get("/reservations/new/"))  # When
                self.assertEqual(actual, expected, f"{name} 기대 {expected} 지금 {actual}")  # Then

        with self.subTest("화면에서 예약하면 바로 늘어남"):
            Reservation.objects.all().delete()  # Given
            done = self.client.post(  # When
                "/reservations/new/",
                {"store": self.store.pk, "product": WALNUT, "quantity": 2, "pickup_date": "2026-12-02", "pickup_time": "11:00"},
            )
            self.assertEqual(status_table(done), [row("12-02(수)", 2)])  # Then
            self.assertEqual(status_table(self.client.get("/reservations/new/")), [row("12-02(수)", 2)])

    # 기능: 픽업 예약 화면은 내일 11:00 · 1개로 열린다 (DEFAULT) · F-PICKUP-011 · T-PICKUP-011-FUNC-001
    def test_default_form_values(self):
        html = self.client.get("/reservations/new/").content.decode("utf-8")  # When
        actual = {
            field: re.search(rf'id="{field}" value="([^"]*)"', html).group(1)
            for field in ("pickup_date", "pickup_time", "quantity")
        }
        expected = {"pickup_date": "2026-12-02", "pickup_time": "11:00", "quantity": "1"}
        self.assertEqual(actual, expected, f"기대 {expected} 지금 {actual}")  # Then
        self.assertEqual(saved_counts(), {"reservations": 0, "notifications": 0})

    # 기능: 잘못된 입력은 입력 확인 안내를 보이고 저장하지 않는다 (INPUT) · F-PICKUP-012 · T-PICKUP-012-FUNC-001
    def test_input_error_notice(self):
        closed_store = make_pickup_store("수원점")
        closed_store.is_open = False
        closed_store.save()
        stopped = make_product("단종빵", make_category("단종", "stopped"), slug="stopped-bread", is_active=False)
        valid = {"store": self.store, "slug": WALNUT, "quantity": 2, "date": "2026-12-02", "time": "11:00"}
        for name, change in [
            ("빈 날짜", {"date": ""}),
            ("없는 날짜", {"date": "2026-12-32"}),
            ("없는 시각", {"time": "25:00"}),
            ("숫자 아닌 수량", {"quantity": "두개"}),
            ("없는 상품", {"slug": "no-such-bread"}),
            ("판매 중지 상품", {"slug": stopped.slug}),
            ("휴업 매장", {"store": closed_store}),
        ]:
            with self.subTest(name):
                v = {**valid, **change}  # Given
                result = reserve(self.client, v["store"], v["slug"], v["quantity"], v["date"], v["time"])  # When
                actual = (result["status"], result["message"], saved_counts()["reservations"], saved_counts()["notifications"])
                self.assertEqual(actual, (400, MSG_INPUT, 0, 0), f"{name} 기대 400·입력 안내·0건 지금 {actual}")  # Then
