"""문제 3 재현 테스트: 고치기 전에는 실패가 정상, 고친 뒤 통과(검증 기준 harness/CONTRACT-3.md C1 · C2).

지금 = 2026-12-01(화) 14:00 서울 시각. 공통 Given과 도우미는 test_3_features에 있다.
"""

from reservations.models import Reservation
from reservations.tests.flow import make_pickup_store
from reservations.tests.test_3_features import RYE, WALNUT, PickupTestCase, accepted, msg_over, rejected

MSG_MONDAY = "선택한 날(월요일)은 본점 휴무일입니다."
MSG_SUNDAY = "선택한 날(일요일)은 강남점 휴무일입니다."


class PickupProblemTest(PickupTestCase):
    # 기능: 휴무 요일에는 거절하고, 휴무가 아닌 요일에는 받는다 (C1) · F-PICKUP-008 · T-PICKUP-008-REG-001
    def test_c1_closed_weekday(self):
        gangnam = make_pickup_store("강남점", closed_weekday=6)  # 일요일 휴무
        for name, store, when, expected in [
            ("본점 월 11:00", None, "2026-12-07 11:00", rejected(MSG_MONDAY)),
            ("본점 일 11:00", None, "2026-12-06 11:00", accepted()),
            ("본점 월 08:00", None, "2026-12-07 08:00", rejected(MSG_MONDAY)),
            ("본점 월 07:00", None, "2026-12-07 07:00", rejected(MSG_MONDAY)),  # 휴무가 영업시간보다 먼저
            ("강남점 일", gangnam, "2026-12-06 11:00", rejected(MSG_SUNDAY)),
            ("강남점 토", gangnam, "2026-12-05 11:00", accepted()),
            ("강남점 월", gangnam, "2026-12-07 11:00", accepted()),
        ]:
            with self.subTest(name):
                Reservation.objects.all().delete()  # Given
                actual = self.outcome(when, 2, store=store)  # When
                self.assertEqual(actual, expected, f"{name} 기대 {expected[0][:14]} 지금 {actual[0][:20]}")  # Then

    # 기능: 하루 한도는 시각이 달라도 그날 합계로 센다 (C2) · F-PICKUP-009 · T-PICKUP-009-REG-001
    def test_c2_daily_limit_across_times(self):
        for name, booked_at, booked, when, quantity, slug, expected in [
            ("11시 10+12시 3", "2026-12-02 11:00", 10, "2026-12-02 12:00", 3, WALNUT, rejected(msg_over(2))),
            ("11시 10+12시 2", "2026-12-02 11:00", 10, "2026-12-02 12:00", 2, WALNUT, accepted()),
            ("다른 날 10+10", "2026-12-03 11:00", 10, "2026-12-02 12:00", 10, WALNUT, accepted()),
            ("08시 10+12시 3", "2026-12-02 08:00", 10, "2026-12-02 12:00", 3, WALNUT, rejected(msg_over(2))),
            ("기본한도 19+2", "2026-12-02 11:00", 19, "2026-12-02 12:00", 2, RYE, rejected(msg_over(1))),
        ]:
            with self.subTest(name):
                Reservation.objects.all().delete()  # Given
                self.book(booked_at, booked, slug)
                actual = self.outcome(when, quantity, slug)  # When
                shown = actual[0] if actual[0] == "예약 완료" else actual[0][-12:]
                self.assertEqual(actual, expected, f"{name} 기대 {expected[0][-12:]} 지금 {shown}")  # Then
