"""ID 검사 공통 로직: notes/FEATURE_MAP.md와 테스트 주석이 어긋나는 곳을 찾는다.

ID 규칙은 CLAUDE.md 「이름 규칙」의 「ID 규칙」이다. 함수는 어긋난 곳을 한 줄씩 담은 목록을 돌려준다(없으면 빈 목록).
"""

import ast
import re

from django.conf import settings

DOMAINS = "CATALOG|PRICING|PICKUP|COMMON"
TYPES = "FUNC|REG|INT|PERF"
FEATURE_ID = re.compile(rf"F-((?:{DOMAINS})-(?!000)\d{{3}})")
TEST_ID = re.compile(rf"T-((?:{DOMAINS})-(?!000)\d{{3}})-(?:{TYPES})-(?!000)\d{{3}}")
ENTRY = re.compile(r"(\S+)\s*→\s*`([\w.]+)`")
COMMENT_IDS = re.compile(r"^\s*#.*·\s*(F-[\w-]+)\s*·\s*(T-[\w-]+)\s*$")


def read_map():
    """「기능 매핑」 표의 행: [(기능 ID, 테스트 칸)]."""
    text = (settings.BASE_DIR / "notes" / "FEATURE_MAP.md").read_text(encoding="utf-8")
    section = text.split("## 기능 매핑", 1)[-1].split("\n## ", 1)[0]
    rows = []
    for line in section.splitlines():
        if not line.startswith("|") or line.startswith("|---") or line.startswith("| 기능 ID"):
            continue
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows.append((cells[0], cells[3] if len(cells) == 5 else None))
    return rows


def entries(cell):
    """테스트 칸의 항목: [(항목 원문, 테스트 ID, 라벨)]. 꼴이 틀리면 ID와 라벨이 None이다."""
    found = []
    for part in filter(None, (p.strip() for p in cell.split("<br>"))):
        match = ENTRY.fullmatch(part)
        found.append((part, *match.groups()) if match else (part, None, None))
    return found


def test_functions(path):
    """테스트 파일의 {(클래스, 메서드): 바로 위 주석 줄}."""
    source = path.read_text(encoding="utf-8")
    lines = source.splitlines()
    found = {}
    for cls in (n for n in ast.parse(source).body if isinstance(n, ast.ClassDef)):
        for node in cls.body:
            if isinstance(node, ast.FunctionDef) and node.name.startswith("test"):
                first = min([node.lineno, *(d.lineno for d in node.decorator_list)])
                found[(cls.name, node.name)] = lines[first - 2] if first > 1 else ""
    return found


def split_label(label):
    """"앱.tests.모듈.클래스.메서드" → (파일 경로, 클래스, 메서드)."""
    module, cls, method = label.rsplit(".", 2)
    return settings.BASE_DIR.joinpath(*module.split(".")).with_suffix(".py"), cls, method


def map_errors():
    """매핑 자체의 오류: ID 형식 · 중복 · 기능과 테스트 ID의 불일치 · 없는 테스트."""
    errors, seen, labels = [], set(), set()
    rows = read_map()
    if not rows:
        return ["매핑의 「기능 매핑」 표에 행이 없다"]
    for feature_id, cell in rows:
        feature = FEATURE_ID.fullmatch(feature_id)
        if not feature:
            errors.append(f"기능 ID 형식: {feature_id}")
        if feature_id in seen:
            errors.append(f"기능 ID 중복: {feature_id}")
        seen.add(feature_id)
        if cell is None:
            errors.append(f"열 수가 5개가 아닌 행: {feature_id}")
            continue
        for part, test_id, label in entries(cell):  # 테스트 칸이 빈 행은 돌 것이 없다
            if test_id is None:
                errors.append(f"{feature_id}: 테스트 칸의 꼴이 「ID → `라벨`」이 아니다: {part}")
                continue
            test = TEST_ID.fullmatch(test_id)
            if not test:
                errors.append(f"테스트 ID 형식: {test_id}")
            elif feature and test.group(1) != feature.group(1):
                errors.append(f"{test_id}는 {feature_id}의 테스트 ID가 아니다")
            if test_id in seen:
                errors.append(f"테스트 ID 중복: {test_id}")
            seen.add(test_id)
            if label in labels:
                errors.append(f"같은 테스트가 두 번 적혔다: {label}")
            labels.add(label)
            try:
                path, cls, method = split_label(label)
                exists = path.is_file() and (cls, method) in test_functions(path)
            except ValueError:
                exists = False
            if not exists:
                errors.append(f"{test_id}: 없는 테스트 {label}")
    return errors


def comment_errors(problem):
    """test_<문제 번호>_*.py의 테스트 주석 끝 ID와 매핑이 어긋나는 곳."""
    mapped = {}
    for feature_id, cell in read_map():
        for _, test_id, label in entries(cell or ""):
            if label:
                mapped[label] = (feature_id, test_id)
    errors = []
    for app in ("catalog", "reservations"):
        for path in sorted((settings.BASE_DIR / app / "tests").glob(f"test_{problem}_*.py")):
            if path.stem == f"test_{problem}_ids":
                continue
            for (cls, method), comment in test_functions(path).items():
                label = f"{app}.tests.{path.stem}.{cls}.{method}"
                match = COMMENT_IDS.match(comment)
                written = match.groups() if match else None
                if written is None:
                    errors.append(f"주석 끝에 「· 기능 ID · 테스트 ID」가 없다: {label}")
                elif label not in mapped:
                    errors.append(f"매핑에 없는 테스트: {label}")
                elif written != mapped[label]:
                    errors.append(f"{label}: 주석 {' · '.join(written)} ≠ 매핑 {' · '.join(mapped[label])}")
    return errors
