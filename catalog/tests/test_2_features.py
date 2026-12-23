"""문제 2 회귀 테스트: 회원가 화면에서 고치기 전후에 그대로여야 하는 기능.

금액은 업무 규칙(docs/rules-2.md)으로 계산한 값이다. 할인율은 운영 설정(골드 10%)을 덮어쓰지 않고 쓴다.
골드 장바구니 단가가 지금 틀리는 정가(4,350원)는 장바구니만 빼고 확인한다(재현 테스트 C1이 맡는다).
"""

from django.test import TestCase

from catalog.models import Order, OrderLine
from catalog.tests.factories import make_category, make_product
from catalog.tests.pages import read_rows
from catalog.tests.pricing_flow import _rows, _text, screen_prices, set_tier
from reservations.tests.flow import frozen_now, make_pickup_store


class MemberPriceFeatureTest(TestCase):
    def setUp(self):
        self.bread = make_category("식빵", "bread")

    def product(self, price):
        return make_product(f"빵 {price}", self.bread, price=price, slug=f"p{price}")

    def fill_cart(self, tier, items):
        set_tier(self.client, tier)
        self.client.post("/cart/clear/")
        for slug, quantity in items:
            self.client.post(f"/cart/add/{slug}/", {"quantity": quantity})

    def page(self, url):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200, url)
        return response.content.decode("utf-8")

    def order(self):
        response = self.client.post("/order/", follow=True)
        return response.redirect_chain[-1][0], response.content.decode("utf-8")

    def amounts(self, html):
        """장바구니·주문 표의 {slug: (단가, 줄 금액)}."""
        return {row["slug"]: (row["unit_price"], row["line_total"]) for row in _rows(html, "data-line")}

    def header_screens(self, slug, store):
        """머리글을 함께 쓰는 일곱 화면 {화면: HTML}. 장바구니를 채워 주문하고 픽업 예약도 한 건 한다."""
        self.client.post(f"/cart/add/{slug}/", {"quantity": 1})
        screens = {
            "홈": self.page("/"),
            "목록": self.page("/products/"),
            "상세": self.page(f"/products/{slug}/"),
            "장바구니": self.page("/cart/"),
            "주문 완료": self.order()[1],
            "픽업 예약": self.page("/reservations/new/"),
        }
        with frozen_now("2026-12-01 14:00"):
            done = self.client.post(
                "/reservations/new/",
                {"store": store.pk, "product": slug, "quantity": 1, "pickup_date": "2026-12-02", "pickup_time": "11:00"},
            )
        self.assertContains(done, "예약 완료")
        screens["예약 완료"] = done.content.decode("utf-8")
        return screens

    # 기능: 일반 등급에는 모든 화면에서 정가가 보인다 (P1) · F-PRICING-001 · T-PRICING-001-FUNC-001
    def test_p1_basic_tier_sees_list_price(self):
        self.product(4350)  # Given
        self.product(2995)
        rows = [
            ("basic", 4350, 2, "4,350원", "8,700원"),
            ("gold", 4350, 2, "3,910원", "7,820원"),
            ("basic", 2995, 3, "2,995원", "8,985원"),
        ]
        for tier, price, quantity, unit, total in rows:
            with self.subTest(tier=tier, price=price):
                seen = screen_prices(self.client, f"p{price}", quantity=quantity, tier=tier)  # When
                expected = {"list": unit, "detail": unit, "order_unit": unit, "order_total": total}
                if tier == "basic":  # 골드 4,350원의 장바구니는 C1
                    expected.update(cart_unit=unit, cart_line=total, cart_total=total, banner="")
                self.assertEqual({k: seen[k] for k in expected}, expected, f"기대 {expected}, 지금 {seen}")  # Then
                if tier == "basic":  # 일반 등급에는 회원가 칸 자체가 없다
                    self.assertNotContains(self.client.get(f"/products/p{price}/"), 'id="member-price"')
                    listing = read_rows(self.page("/products/"))
                    self.assertEqual([r["slug"] for r in listing if "member_price" in r], [])

    # 기능: 골드 회원가는 정가에서 할인율만큼 깎고 10원 미만을 버린 값이다 (P2) · F-PRICING-002 · T-PRICING-002-FUNC-001
    def test_p2_gold_member_price(self):
        without_cart = ("list", "detail", "order_unit")  # 장바구니가 지금 틀리는 정가(C1)
        with_cart = without_cart + ("cart_unit",)
        rows = [(4350, "3,910원", without_cart), (5000, "4,500원", with_cart), (2990, "2,690원", with_cart)]
        for price, expected, screens in rows:
            with self.subTest(price=price):
                self.product(price)  # Given
                seen = screen_prices(self.client, f"p{price}")  # When
                for screen in screens:  # Then
                    self.assertEqual(seen[screen], expected, f"{screen}: 기대 {expected}, 지금 {seen[screen]}")

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-001
    def test_p3_order_line_and_total(self):
        self.product(4350)  # Given: 골드 회원가 3,910원
        self.product(5000)  # 골드 회원가 4,500원
        rows = [
            ([("p4350", 2)], {"p4350": ("3,910원", "7,820원")}, "7,820원"),
            ([("p4350", 2), ("p5000", 1)], {"p4350": ("3,910원", "7,820원"), "p5000": ("4,500원", "4,500원")}, "12,320원"),
        ]
        for items, lines, total in rows:
            with self.subTest(items=items):
                self.fill_cart("gold", items)
                html = self.order()[1]  # When
                seen = (self.amounts(html), _text(html, "order-total"))
                self.assertEqual(seen, (lines, total), f"주문: 기대 {total}, 지금 {seen}")  # Then

    # 기능: 줄 금액은 단가 × 수량이고, 합계는 줄 금액을 더한 값이다 (P3) · F-PRICING-003 · T-PRICING-003-FUNC-002
    def test_p3_cart_line_and_total(self):
        for price in (4350, 5000, 6000):  # Given
            self.product(price)
        rows = [
            ("gold", [("p5000", 3), ("p6000", 1)], {"p5000": ("4,500원", "13,500원"), "p6000": ("5,400원", "5,400원")}, "18,900원"),
            ("basic", [("p4350", 2), ("p5000", 1)], {"p4350": ("4,350원", "8,700원"), "p5000": ("5,000원", "5,000원")}, "13,700원"),
        ]
        for tier, items, lines, total in rows:
            with self.subTest(tier=tier):
                self.fill_cart(tier, items)
                html = self.page("/cart/")  # When
                seen = (self.amounts(html), _text(html, "cart-total"))
                self.assertEqual(seen, (lines, total), f"장바구니: 기대 {total}, 지금 {seen}")  # Then

    # 기능: 헤더 배너의 할인율은 실제로 적용하는 할인율과 같다 (P4) · F-PRICING-004 · T-PRICING-004-FUNC-001
    def test_p4_header_banner_rate(self):
        self.product(5000)  # Given: 골드 회원가 4,500원 = 10% 할인
        store = make_pickup_store()
        for tier, banner, price in [("gold", "골드 회원 10% 할인", "4,500원"), ("basic", "", "")]:
            with self.subTest(tier=tier):
                set_tier(self.client, tier)
                screens = self.header_screens("p5000", store)  # When
                seen = {name: _text(html, "member-banner") for name, html in screens.items()}
                self.assertEqual(seen, dict.fromkeys(screens, banner), f"배너: 기대 「{banner}」, 지금 {seen}")  # Then
                applied = _text(screens["상세"], "member-price")
                self.assertEqual(applied, price, f"상세 회원가: 기대 {price}, 지금 {applied}")

    # 기능: 주문하면 주문과 주문 줄이 저장되고 장바구니가 비워진다 (P5) · F-PRICING-009 · T-PRICING-009-INT-001
    def test_p5_order_saves_lines_and_empties_cart(self):
        first, second = self.product(5000), self.product(4000)  # Given
        for tier, total in [("gold", "12,600원"), ("basic", "14,000원")]:
            with self.subTest(tier=tier):
                first.price, second.price = 5000, 4000
                first.save()
                second.save()
                self.fill_cart(tier, [("p5000", 2), ("p4000", 1)])
                before = (Order.objects.count(), OrderLine.objects.count())
                url, html = self.order()  # When
                saved = (Order.objects.count() - before[0], OrderLine.objects.count() - before[1])
                self.assertEqual(saved, (1, 2), f"저장된 (주문, 줄): 기대 (1, 2), 지금 {saved}")  # Then
                self.assertEqual(_text(html, "order-total"), total)
                self.assertContains(self.client.get("/cart/"), 'id="cart-empty"')
                first.price, second.price = 7000, 8000  # 지난 주문은 당시 금액으로 보인다
                first.save()
                second.save()
                again = self.page(url)
                self.assertEqual(self.amounts(again), self.amounts(html))
                self.assertEqual(_text(again, "order-total"), total)

    # 기능: 주문하면 주문과 주문 줄이 저장되고 장바구니가 비워진다 (P5) · F-PRICING-009 · T-PRICING-009-FUNC-001
    def test_p5_empty_cart_saves_no_order(self):
        set_tier(self.client, "gold")  # Given: 빈 장바구니
        response = self.client.post("/order/")  # When
        self.assertRedirects(response, "/cart/")  # Then
        self.assertEqual((Order.objects.count(), OrderLine.objects.count()), (0, 0))

    # 기능: 머리글에서 고른 회원 등급이 모든 화면에 유지된다 (P6) · F-PRICING-010 · T-PRICING-010-INT-001
    def test_p6_chosen_tier_stays_on_every_screen(self):
        self.product(5000)  # Given
        store = make_pickup_store()
        rows = [
            ("gold", "gold", "골드", "4,500원"),
            ("basic", "basic", "일반", None),
            ("gold", "gold", "골드", "4,500원"),
            ("vip", "gold", "골드", "4,500원"),  # 없는 값은 무시한다
        ]
        for choice, tier, label, member_price in rows:
            with self.subTest(choice=choice):
                response = self.client.post("/member/tier/", {"tier": choice, "next": "/products/"})  # When
                self.assertRedirects(response, "/products/", fetch_redirect_response=False)  # Then
                screens = self.header_screens("p5000", store)
                for name, html in screens.items():
                    with self.subTest(screen=name):
                        self.assertInHTML(f'<option value="{tier}" selected>{label}</option>', html)
                self.assertEqual(read_rows(screens["목록"])[0].get("member_price"), member_price)
