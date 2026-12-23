"""ID 검사(문제 3): 매핑의 ID 형식 · 중복, 매핑과 테스트 주석의 일치. 검사 로직은 catalog/tests/ids.py."""

from django.test import SimpleTestCase

from catalog.tests import ids


class FeatureIdTest(SimpleTestCase):
    # 매핑의 ID가 형식에 맞고 겹치지 않으며 가리키는 테스트가 있다
    def test_ids_in_feature_map(self):
        self.assertEqual(ids.map_errors(), [])

    # 문제 3 테스트 주석의 ID가 매핑과 같다
    def test_ids_in_problem_3_comments(self):
        self.assertEqual(ids.comment_errors(3), [])
