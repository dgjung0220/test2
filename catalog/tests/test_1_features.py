"""문제 1 회귀 테스트: 상품 목록에서 고치기 전후에 그대로여야 하는 기능."""

import re

from django.test import TestCase

from catalog.models import Review, Stock
from catalog.tests.factories import make_category, make_product, make_store
from catalog.tests.pages import by_name, names, read_rows

DETAIL_RATING = re.compile(r"<h2>리뷰\s*<span[^>]*>(.*?)</span>", re.S)


class ProductListFeatureTest(TestCase):
    def setUp(self):
        self.cake = make_category("케이크", "cake", display_order=1)
        self.bread = make_category("식빵", "bread", display_order=2)
        self.main = make_store("본점")
        self.gangnam = make_store("강남점")
        self.closed = make_store("수원점", is_open=False)

    def page(self, url="/products/"):
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        return response.content.decode("utf-8")

    def rows(self, url="/products/"):
        return read_rows(self.page(url))

    def column(self, col, url="/products/"):
        return {row["name"]: row[col] for row in self.rows(url)}

    def row_count_title(self, html):
        return re.search(r'id="row-count">([^<]*)<', html).group(1)

    # 판매 중인 상품만 목록에 보인다
    def test_r1_only_active_products(self):
        for i in range(1, 6):
            make_product(f"판매 {i}", self.cake)
        make_product("판매 중지", self.cake, is_active=False)

        self.assertEqual(names(self.rows()), [f"판매 {i}" for i in range(1, 6)])

    # 종류 순서대로, 같은 종류 안에서는 상품명 가나다순으로 나열한다
    def test_r2_order_by_category_then_name(self):
        make_product("우유 식빵", self.bread)
        make_product("호두 롤", self.cake)
        make_product("곡물 식빵", self.bread)
        make_product("녹차 롤", self.cake)

        self.assertEqual(names(self.rows()), ["녹차 롤", "호두 롤", "곡물 식빵", "우유 식빵"])

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다
    def test_r3_three_ingredients_shows_all_sorted(self):
        make_product("재료 셋", self.cake, ingredients=["호두", "버터", "밀가루"])

        self.assertEqual(self.column("ingredients"), {"재료 셋": "밀가루, 버터, 호두"})

    # 주요 재료는 가나다순 3개까지 보이고, 더 있으면 「외 N개」로 줄인다
    def test_r3_more_than_three_ingredients_are_shortened(self):
        make_product("재료 넷", self.cake, ingredients=["호두", "설탕", "버터", "밀가루"])
        make_product("재료 다섯", self.cake, ingredients=["호두", "버터", "밀가루", "설탕", "달걀"])

        self.assertEqual(
            self.column("ingredients"),
            {"재료 넷": "밀가루, 버터, 설탕 외 1개", "재료 다섯": "달걀, 밀가루, 버터 외 2개"},
        )

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다
    def test_r4_sums_open_stores_only(self):
        # 재료 · 리뷰를 함께 넣는다: 한 번에 JOIN해서 더하면 합계가 부풀려진다
        make_product(
            "합산", self.cake,
            ingredients=["밀가루", "버터"],
            stocks=[(self.main, 3), (self.gangnam, 4), (self.closed, 10)],
            reviews=[4, 5, 3],
        )
        make_product("휴업만", self.cake, stocks=[(self.closed, 5)])

        self.assertEqual(self.column("stock"), {"합산": "7개", "휴업만": "품절"})

    # 재고는 영업 중인 매장만 더하고, 0이면 「품절」로 보인다
    def test_r4_sold_out_boundary(self):
        make_product("영업 0개", self.cake, stocks=[(self.main, 0)])
        make_product("영업 1개", self.cake, stocks=[(self.main, 1)])
        make_product("재고 행 없음", self.cake)

        self.assertEqual(self.column("stock"), {"영업 0개": "품절", "영업 1개": "1개", "재고 행 없음": "품절"})

    def make_rating_products(self):
        make_product(
            "반올림", self.cake, slug="round",
            ingredients=["밀가루", "버터"],
            stocks=[(self.main, 3), (self.gangnam, 4)],
            reviews=[4, 4, 5, 4, (1, True)],
        )
        make_product("리뷰 없는 상품", self.cake, slug="none")
        make_product("숨김만", self.cake, slug="hidden", reviews=[(5, True)])
        make_product("리뷰 하나", self.cake, slug="one", reviews=[5])
        # 4점 19개 + 5점 6개 = 106 ÷ 25 = 4.24 → 내림 쪽 경계
        make_product("내림", self.cake, slug="down", reviews=[4] * 19 + [5] * 6)
        return {
            "round": ("반올림", "4.3 (4)"),
            "none": ("리뷰 없는 상품", "리뷰 없음"),
            "hidden": ("숨김만", "리뷰 없음"),
            "one": ("리뷰 하나", "5.0 (1)"),
            "down": ("내림", "4.2 (25)"),
        }

    # 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다
    def test_r5_list_rating(self):
        expected = self.make_rating_products()

        self.assertEqual(self.column("rating"), {name: rating for name, rating in expected.values()})

    # 별점은 숨김 리뷰를 뺀 평균과 리뷰 수로 보이고, 없으면 「리뷰 없음」이다
    def test_r5_detail_rating_matches_list(self):
        expected = self.make_rating_products()

        shown = {}
        for slug in expected:
            found = DETAIL_RATING.search(self.page(f"/products/{slug}/"))
            shown[slug] = " ".join(found.group(1).split())

        self.assertEqual(shown, {slug: rating for slug, (_, rating) in expected.items()})

    # 상품명을 누르면 그 상품의 상세 화면으로 간다
    def test_r6_name_links_to_detail(self):
        make_product("첫 케이크", self.cake, slug="cake-001")
        make_product("둘 케이크", self.cake, slug="cake-002")

        links = self.column("href")

        self.assertEqual(links, {"첫 케이크": "/products/cake-001/", "둘 케이크": "/products/cake-002/"})
        for name, href in links.items():
            self.assertIn(name, self.page(href))

    # 재고 · 리뷰를 바꾸면 다음 요청에 바로 보인다
    def test_r7_stock_change_shows_on_next_request(self):
        product = make_product("재고 변경", self.cake, stocks=[(self.main, 3), (self.gangnam, 4)])
        self.assertEqual(self.column("stock"), {"재고 변경": "7개"})

        Stock.objects.filter(product=product, store=self.main).update(quantity=8)
        self.assertEqual(self.column("stock"), {"재고 변경": "12개"})

        Stock.objects.filter(product=product).update(quantity=0)
        self.assertEqual(self.column("stock"), {"재고 변경": "품절"})

    # 재고 · 리뷰를 바꾸면 다음 요청에 바로 보인다
    def test_r7_review_change_shows_on_next_request(self):
        product = make_product("리뷰 변경", self.cake)
        self.assertEqual(self.column("rating"), {"리뷰 변경": "리뷰 없음"})

        review = Review.objects.create(product=product, rating=5)
        self.assertEqual(self.column("rating"), {"리뷰 변경": "5.0 (1)"})

        review.is_hidden = True
        review.save()
        self.assertEqual(self.column("rating"), {"리뷰 변경": "리뷰 없음"})

    # 종류 이름과 정가가 상품마다 맞게 보인다
    def test_r8_category_and_price(self):
        make_product("딸기 케이크", self.cake, price=4350)
        make_product("우유 식빵", self.bread, price=12000)

        rows = by_name(self.rows())

        self.assertEqual(
            {name: (row["category"], row["price"]) for name, row in rows.items()},
            {"딸기 케이크": ("케이크", "4,350원"), "우유 식빵": ("식빵", "12,000원")},
        )

    # 골드 회원이면 목록에 회원가 칸이 보인다
    def test_r9_gold_member_price_column(self):
        make_product("버림", self.cake, price=4350)
        make_product("딱 맞음", self.cake, price=4000)
        for row in self.rows():
            self.assertNotIn("member_price", row, "일반 등급에는 회원가 칸이 없어야 한다")

        self.client.post("/member/tier/", {"tier": "gold"})

        self.assertEqual(self.column("member_price"), {"버림": "3,910원", "딱 맞음": "3,600원"})

    # 제목의 상품 개수와 빈 목록 안내가 맞게 보인다
    def test_r10_row_count_and_empty_notice(self):
        html = self.page()
        self.assertEqual(self.row_count_title(html), "0개")
        self.assertIn("판매 중인 상품이 없습니다.", html)

        make_product("하나", self.cake)
        make_product("둘", self.bread)
        make_product("중지", self.cake, is_active=False)
        html = self.page()

        self.assertEqual(self.row_count_title(html), "2개")
        self.assertNotIn("판매 중인 상품이 없습니다.", html)

    # 종류를 골라 보면 그 종류만 보인다
    def test_r11_category_filter(self):
        make_product("녹차 롤", self.cake)
        make_product("중지 롤", self.cake, is_active=False)
        make_product("우유 식빵", self.bread)

        html = self.page("/products/?category=cake")

        self.assertEqual(names(read_rows(html)), ["녹차 롤"])
        self.assertEqual(self.row_count_title(html), "1개")
        self.assertEqual(self.client.get("/products/?category=nothing").status_code, 404)
