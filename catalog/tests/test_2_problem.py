"""문제 2 재현 테스트: 고치기 전에는 실패가 정상이고, 고친 뒤 통과한다."""

from django.test import TestCase, override_settings

from catalog.tests.factories import make_category, make_product
from catalog.tests.pricing_flow import screen_prices
from harness.problems.p2_member_price import follow_report, source_report


class MemberPriceProblemTest(TestCase):
    def walnut(self):
        make_product("호두 깜빠뉴", make_category("하드빵", "hard"), price=4350, slug="walnut-campagne")

    # 기능: 장바구니 단가도 상세 화면의 회원가와 같다 (C1) · F-PRICING-005 · T-PRICING-005-REG-001
    def test_c1_cart_price_matches_detail(self):
        self.walnut()  # Given
        seen = screen_prices(self.client, "walnut-campagne", quantity=2, tier="gold")  # When
        self.assertEqual(  # Then
            (seen["cart_unit"], seen["cart_total"]),
            (seen["detail"], seen["order_total"]),
            f"장바구니 {seen['cart_unit']}/{seen['cart_total']}, 기대(상세/주문) {seen['detail']}/{seen['order_total']}",
        )

    # 기능: 할인율 설정만 바꾸면 다섯 화면이 모두 따라간다 (G1) · F-PRICING-006 · T-PRICING-006-REG-001
    @override_settings(MEMBER_DISCOUNT_RATES={"basic": 0, "gold": 15})
    def test_g1_every_screen_follows_the_setting(self):
        self.walnut()  # Given
        report = follow_report(screen_prices(self.client, "walnut-campagne", quantity=2, tier="gold"))  # When
        stale = {name: value for name, (ok, value) in report.items() if not ok}
        self.assertEqual(stale, {}, f"15%(3,690원)를 안 따름 {len(stale)}/5: {stale}")  # Then

    # 기능: 할인율은 설정 한 곳에서만 읽고, 화면 코드에 숫자를 적지 않는다 (G2) · F-PRICING-007 · T-PRICING-007-REG-001
    def test_g2_rate_is_read_in_one_place(self):
        found = source_report()  # Given · When: 앱 코드를 읽는다
        counts = (len(found["setting_reads"]), len(found["literals"]))
        self.assertEqual(counts, (1, 0), f"설정 참조 {counts[0]}곳(기대 1) · 하드코딩 {counts[1]}곳(기대 0)")  # Then
