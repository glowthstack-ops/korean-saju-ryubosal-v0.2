"""대운 활동 방향 층 — 일간 기준 12운성을 운 흐름과 활동 방식에 싣는다(2026-12-17 데굴님 결정).

규격: doc/v2_2/TWELVE_STAGE_MOTION.md.

데굴님 "계절로 넣었던 운의 가중치는 사실 대운에서의 12운성의 운동성 에너지였다" · "기존 조후+억부는
그대로 유지하고, 인생 전체를 4계절로 두고 그 점수를 운 흐름에 반영했던 그걸 12운성으로 바꾸자".
고정하는 것 — ①음간은 엔진의 12운성 이름 그대로 ②흐름 = 운 점수와 12운성 높이의 평균(그래프와
서술 블록이 같은 값) ③높이표는 첫 그림 ④그림의 붉은 글자는 쓰지 않음 ⑤활동 방식의 오르내림은 단계
이름 순서가 아니라 실제 높이 차이. 그리고 변화 문구에 '소극적'을 쓰지 않는다(검토 결과).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from saju_api.services import chat_service
from saju_api.services import report_service as rs
from saju_engines import period_v2_config
from saju_engines.dictionaries import StageMotionTextFile, _lint_stage_motion_text
from saju_engines.life_graph import trend_lines
from saju_engines.report_plan import build_section_plans
from saju_engines.stage_motion import (
    MOTION_BLOCK_DECADE_YEARS,
    SHIFT_EPS,
    blend_score,
    daewoon_motion_lines,
    flow_key,
    quadrant_text,
    shift_key,
    side_label,
    stage_motion,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import SubjectKind, SubjectRef
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.report import ReportPeriod, ReportSpec

_DICT = (
    Path(__file__).resolve().parents[2]
    / "dictionaries" / "interpretations" / "stage_motion_text.json"
)
_T = date(2026, 12, 17)
_HEADER = "[대운 활동 방향"
# 데굴님 명식(己土·대운 순행 — 12운성을 절·묘·사·병·쇠·제왕… 으로 밟는다).
_BIRTH = BirthInput(
    birth_date=date(1980, 11, 22), birth_time="09:40", birth_place_name="서울 구로구",
    gender="male", latitude=37.4944, longitude=126.8563, timezone="Asia/Seoul",
)
# 甲木·대운 역행 — 쇠 → 제왕 → 건록 → 관대 → 목욕 → 장생 → 양 → 태 → 절. 12운성 이름 순서의
# 거꾸로 밟는 명식이라 첫 걸음(쇠→제왕)은 이름으로는 뒤로 가는데 선은 오른다.
_BIRTH_REVERSE = BirthInput(
    birth_date=date(1991, 5, 14), birth_time="10:30", birth_place_name="서울", gender="male",
    latitude=37.5665, longitude=126.978, timezone="Asia/Seoul",
)


def _spec(start: str = "1980", end: str = "2070", code: str = "RPT_FULL", **kw) -> ReportSpec:
    return ReportSpec(
        product_code=code, subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        period=ReportPeriod(start=start, end=end), **kw,
    )


def _data(birth: BirthInput = _BIRTH, spec: ReportSpec | None = None) -> rs._ReportData:
    return rs._ReportData(birth, spec or _spec(), _T, owner_id=None, subject_id=None)


def _result(birth: BirthInput = _BIRTH) -> ManseV2Result:
    return _data(birth).result


def _raw() -> dict:
    return json.loads(_DICT.read_text("utf-8"))


# ── 사전 ──────────────────────────────────────────────────────────────────────────────────────


def test_dictionary_passes_lint_and_matches_first_figure() -> None:
    parsed = StageMotionTextFile.model_validate(_raw())
    assert _lint_stage_motion_text(parsed) == []
    table = {it.stage: (it.height, it.side) for it in parsed.stages}
    # 첫 그림(사인형) — 장생·사가 기준선, 제왕 꼭대기, 절 바닥.
    assert table == {
        "장생": (0.0, "out"), "목욕": (0.38, "out"), "관대": (0.71, "out"),
        "건록": (0.92, "out"), "제왕": (1.0, "out"), "쇠": (0.87, "out"), "병": (0.5, "out"),
        "사": (0.0, "in"), "묘": (-0.71, "in"), "절": (-1.0, "in"), "태": (-0.87, "in"),
        "양": (-0.5, "in"),
    }
    # 내려가는 쪽도 '늘어난다'로 맞춘다 — 활동이 줄어드는 것이 아니라 방식이 바뀌는 것.
    assert parsed.shifts["up"].endswith("늘어난다") and parsed.shifts["down"].endswith("늘어난다")


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        # 관대가 건록보다 높으면 '태→제왕은 단계마다 오른다'는 규칙이 깨진다.
        (lambda d: d["stages"][2].update(height=0.95), "오르는 순서"),
        # 병이 쇠보다 높으면 '쇠→절은 단계마다 내린다'가 깨진다.
        (lambda d: d["stages"][6].update(height=0.9), "내리는 순서"),
        # 같은 단계가 두 번이면(양 자리에 절) 열두 단계를 다 덮지 못한다.
        (lambda d: d["stages"][-1].update(stage="절"), "12운성 커버리지"),
        (lambda d: d["shifts"].update(down="직전 대운보다 소극적으로 된다"), "금지 어휘 '소극'"),
        (lambda d: d["quadrants"].update(in_hard="움츠러드는 때"), "금지 어휘 '움츠러'"),
        (lambda d: d["quadrants"].update(out_good="반드시 성과가 난다"), "금지 어휘 '반드시'"),
        (lambda d: d["quadrants"].pop("in_good"), "quadrants 키 집합"),
        (lambda d: d["shifts"].update(extra="x"), "shifts 키 집합"),
    ],
)
def test_lint_rejects_broken_tables_and_passive_wording(mutate, needle: str) -> None:
    raw = _raw()
    mutate(raw)
    errors = _lint_stage_motion_text(StageMotionTextFile.model_validate(raw))
    assert any(needle in e for e in errors), errors


# ── 값·변화 ───────────────────────────────────────────────────────────────────────────────────


def test_stage_motion_values_and_zero_height_sides() -> None:
    top, bottom = stage_motion("제왕"), stage_motion("절")
    assert top is not None and bottom is not None
    assert (top.height, top.side) == (1.0, "out") and (bottom.height, bottom.side) == (-1.0, "in")
    # 높이가 같은 0이어도 쪽은 글의 뜻대로 갈린다 — 장생은 세상에 나옴, 사는 정신 활동의 시작.
    born, dead = stage_motion("장생"), stage_motion("사")
    assert born is not None and dead is not None
    assert born.height == dead.height == 0.0 and (born.side, dead.side) == ("out", "in")
    # 쇠·병은 기준선 위(밖)다 — 내려가는 중이어도 자리는 밖.
    for name in ("쇠", "병"):
        m = stage_motion(name)
        assert m is not None and m.side == "out" and m.height > 0
    assert stage_motion("") is None and stage_motion(None) is None and stage_motion("록") is None
    assert side_label("out") == "밖에서 움직이는 때" and side_label("in") == "안에서 다지는 때"


@pytest.mark.parametrize(
    ("prev", "height", "key"),
    [
        (None, 0.5, None),
        (0.87, 1.0, "up"),  # 쇠 → 제왕(이름으로는 뒤로 가지만 선은 오른다)
        (1.0, 0.92, "flat"),  # 제왕 → 건록 0.08 차이 — 비슷하다
        (0.92, 0.71, "down"),
        (0.0, 0.0, "flat"),  # 장생 ↔ 사는 높이가 같다
        (0.0, SHIFT_EPS, "flat"),  # 경계값은 '비슷하다'
        (-1.0, -0.87, "up"),
        (-0.5, -0.87, "down"),
    ],
)
def test_shift_key_uses_height_difference(
    prev: float | None, height: float, key: str | None,
) -> None:
    assert shift_key(prev, height) == key


def test_flow_and_quadrant_text() -> None:
    # 흐름 값 = 운 점수와 12운성 높이의 평균. 12운성 미상이면 운 점수 그대로.
    assert blend_score(-0.22, 0.87) == 0.325 and blend_score(-0.75, 0.5) == -0.125
    assert blend_score(0.3, None) == 0.3
    assert flow_key(0.0) == "good" and flow_key(-0.001) == "hard"
    cells = {quadrant_text(s, v) for s in ("out", "in") for v in (0.3, -0.3)}
    assert len(cells) == 4  # 네 칸이 서로 다른 문구
    assert quadrant_text("in", 0.3) == "공부·자격·정리처럼 조용히 쌓는 일이 남는 때"
    assert quadrant_text("out", -0.3).startswith("밖에서 하는 일은 많은데")


# ── 블록 ──────────────────────────────────────────────────────────────────────────────────────


def test_block_for_short_window_carries_daewoon_and_year_lines() -> None:
    lines = daewoon_motion_lines(_result(), 2026, 2027)
    assert lines[0].startswith(_HEADER) and len(lines) == 4
    assert lines[1].startswith("- 대운 壬辰(2025–2034년, 45–54세) [현재] 〈")
    # 운 점수(−0.22)는 0 아래지만 12운성 쇠(+0.87)와 합친 흐름은 좋은 흐름이다(그래프와 같은 값).
    assert (
        "쇠 — 밖에서 움직이는 때 · [좋은 흐름] 밖에서 하는 일이 성과로 이어지기 쉬운 때"
        in lines[1]
    )
    assert lines[1].endswith("나서는 일이 늘어난다(직전 대운 辛卯 병)")
    assert lines[2].startswith("  · 이 단계의 방식: 운에서 쇠를 만나면")
    assert lines[3] == "  · 이 대운 위의 세운: 2026년 丙午 건록(밖) / 2027년 丁未 관대(밖)"
    # 대운과 세운의 쪽이 다르면 그 사실을 표지한다(대운 = 배경, 세운 = 그 위의 점).
    other = daewoon_motion_lines(_result(), 2030, 2030)
    assert other[-1] == "  · 이 대운 위의 세운: 2030년 庚戌 양(안·대운과 다른 쪽)"
    # 머리말 밖의 줄에는 '소극적'류 낱말이 없다.
    assert not any("소극" in ln or "움츠러" in ln for ln in [*lines[1:], *other[1:]])


def test_block_window_rules() -> None:
    result = _result()
    # 창이 상한(기본 6해)을 넘으면 대운 줄만 싣는다 — 창을 지나는 대운 전부.
    long = daewoon_motion_lines(result, 1985, 2070)
    assert sum(1 for ln in long if ln.startswith("- 대운 ")) == 9
    assert not any("이 대운 위의 세운" in ln for ln in long)
    # 첫 대운의 비교 대상은 월주를 운처럼 본 유년이다.
    first = next(ln for ln in long if ln.startswith("- 대운 戊子"))
    assert "[지남]" in first and first.endswith("(대운 전 유년 월주 丁亥 태)")
    assert "절 — 안에서 다지는 때 · [힘든 흐름] 물러나 버티며 다음을 준비하는 때" in first
    assert "혼자 깊이 파고드는 일이 늘어난다" in first  # 태(−0.87) → 절(−1.0)
    # 창이 두 대운에 걸치면 세운 줄은 대운마다 자기 해만 싣는다.
    two = daewoon_motion_lines(result, 2033, 2036)
    year_lines = [ln for ln in two if "이 대운 위의 세운" in ln]
    assert len(year_lines) == 2
    first_years, second_years = year_lines
    assert "2033년" in first_years and "2034년" in first_years and "2035년" not in first_years
    assert second_years.count("년 ") == 2
    assert "2035년" in second_years and "2036년" in second_years
    # 상한을 올리면 한 대운의 십 해가 모두 실린다(총운 대운별 페이지).
    decade = daewoon_motion_lines(result, 2025, 2034, max_years=MOTION_BLOCK_DECADE_YEARS)
    assert decade[-1].count(" / ") == 9
    # 반례: 대운이 시작되기 전의 창·뒤집힌 창은 블록이 없다.
    assert daewoon_motion_lines(result, 1980, 1984) == []
    assert daewoon_motion_lines(result, 2030, 2029) == []


def test_reverse_chart_shift_follows_height_not_stage_order() -> None:
    data = _data(_BIRTH_REVERSE, _spec("1991", "2081"))
    table = data.result.luck_cycles.daewoon_table
    assert [d.twelve_unseong for d in table[:9]] == [
        "쇠", "제왕", "건록", "관대", "목욕", "장생", "양", "태", "절",
    ]
    lines = daewoon_motion_lines(data.result, 1994, 2081)
    by = {ln.split("(")[0].removeprefix("- 대운 "): ln for ln in lines if ln.startswith("- 대운 ")}
    # 쇠 → 제왕: 12운성 이름으로는 한 단계 뒤로 가지만 선은 오른다.
    assert by["辛卯"].endswith("나서는 일이 늘어난다(직전 대운 壬辰 쇠)")
    # 제왕 → 건록은 비슷하고, 건록 → 관대부터 내려간다(이름으로는 '앞 단계'로 가는 중).
    assert "활동하는 방식이 비슷하다(직전 대운 辛卯 제왕)" in by["庚寅"]
    assert "혼자 깊이 파고드는 일이 늘어난다(직전 대운 庚寅 건록)" in by["己丑"]
    assert "양 — 안에서 다지는 때" in by["丙戌"]
    # 그래프: 흐름 값은 운 점수와 12운성 높이의 평균이라 양(−0.5)으로 드는 丙戌부터 힘든 흐름.
    g = data.life_graph
    assert g is not None
    assert [d.flow for d in g.daewoons] == ["good"] * 6 + ["hard"] * 3
    assert "- 흐름 최고 辛卯 · 최저 乙酉 · 보통선(0) 도달: 癸巳(대운 전)" in trend_lines(g)


def test_block_flow_label_matches_graph_band() -> None:
    """서술 블록의 흐름 라벨은 인생 그래프 대운 칸 배경색과 같은 값이다(두 명식 전 대운)."""
    for birth, start in ((_BIRTH, "1980"), (_BIRTH_REVERSE, "1991")):
        data = _data(birth, _spec(start, str(int(start) + 90)))
        g = data.life_graph
        assert g is not None
        lines = daewoon_motion_lines(data.result, int(start), int(start) + 90)
        for d in g.daewoons:
            line = next(ln for ln in lines if ln.startswith(f"- 대운 {d.ganji}("))
            assert f"[{d.flow_ko}]" in line, (d.ganji, d.flow_ko, line)


def test_flag_off_removes_block_only(monkeypatch: pytest.MonkeyPatch) -> None:
    data = _data()
    monkeypatch.setattr(period_v2_config, "STAGE_MOTION_ENABLED", False)
    assert daewoon_motion_lines(data.result, 2026, 2027) == []
    lines: list[str] = []
    rs._append_stage_motion(lines, data, ["2027"])
    assert lines == []
    # 그래프의 선·띠 규격은 플래그와 무관하다(블록만 끈다).
    g = data.life_graph
    assert g is not None and g.trend_basis == "stage_blend"


# ── 리포트 ────────────────────────────────────────────────────────────────────────────────────


def test_report_period_helper_appends_block_once() -> None:
    data = _data(spec=_spec("2027", "2027", "RPT_YEAR", topic="general"))
    lines: list[str] = ["본문"]
    rs._append_stage_motion(lines, data, ["2027-01", "2027-02", "2027-03"])
    rs._append_stage_motion(lines, data, ["2027-04"])  # 이미 붙었으면 다시 붙이지 않는다
    assert sum(1 for ln in lines if ln.startswith(_HEADER)) == 1
    assert any("2027년 丁未 관대(밖)" in ln for ln in lines)
    # 라벨의 해 범위가 창이다 — 두 해에 걸친 라벨이면 두 해의 세운이 실린다.
    two: list[str] = []
    rs._append_stage_motion(two, data, ["2026-12", "2027-01"])
    assert any("2026년 丙午 건록(밖) / 2027년 丁未 관대(밖)" in ln for ln in two)
    # 반례: 해를 읽을 수 없는 라벨뿐이면 붙이지 않는다.
    none: list[str] = []
    rs._append_stage_motion(none, data, ["상반기"])
    assert none == []


def test_full_report_pages_carry_block_without_duplicates() -> None:
    spec = _spec()
    data = _data(spec=spec)
    plans = rs._expand_report_plans(build_section_plans(spec), data)
    bodies = {p.section_id: rs.build_section_context(p, spec, data).body_prompt for p in plans}
    decades = [sid for sid in bodies if sid.startswith("F-14-D")]
    assert len(decades) >= 9
    for sid in decades:  # 대운별 페이지마다 그 대운의 블록이 한 번
        assert bodies[sid].count(_HEADER) == 1, sid
        ganji = data.decade_windows[sid][2]
        assert f"- 대운 {ganji}(" in bodies[sid]
    cur = next(sid for sid in decades if data.decade_windows[sid][2] == "壬辰")
    year_line = next(ln for ln in bodies[cur].splitlines() if "이 대운 위의 세운" in ln)
    assert year_line.count(" / ") == 9  # 그 대운의 세운 십 해
    # 그래프 해설(F-14)은 그래프 블록을 싣고, 원국 전용 섹션(F-01)에는 어느 블록도 없다.
    # (섹션 지시문이 블록 이름을 '[운 흐름과 활동 방향]'으로 가리키므로 머리말의 줄표까지 센다.)
    graph_header = "[운 흐름과 활동 방향 —"
    assert bodies["F-14"].count(graph_header) == 1
    assert "굵은 선=대운 흐름선" in bodies["F-14"]  # 지시문도 새 그래프를 가리킨다
    assert "'띠'라는 낱말은 쓰지 말고" in bodies["F-14"]  # 태어난 해의 띠로 읽힌다(데굴님 지적)
    assert "누적 운세선" not in bodies["F-14"]
    assert _HEADER not in bodies["F-01"] and graph_header not in bodies["F-01"]
    assert not any("[추세 흐름" in b or "[조후 흐름" in b for b in bodies.values())


def test_theme_and_year_reports_carry_block_in_period_sections_only() -> None:
    for spec in (
        _spec("2026-12", "2029-12", "RPT_FOCUS", topic="career"),
        _spec("2027", "2027", "RPT_YEAR", topic="general"),
    ):
        data = _data(spec=spec)
        counts = {
            p.section_id: rs.build_section_context(p, spec, data).body_prompt.count(_HEADER)
            for p in rs._expand_report_plans(build_section_plans(spec), data)
        }
        assert max(counts.values()) == 1, counts  # 한 섹션에 두 번 실리지 않는다
        assert sum(counts.values()) >= 3, counts  # 기간 섹션에는 실린다
        first = "J-01" if spec.product_code == "RPT_FOCUS" else "Y-01"
        assert counts[first] == 0, counts  # 반례: 원국 섹션에는 싣지 않는다


# ── 채팅 ──────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("start", "end", "frame", "expected"),
    [
        ("2027", "2027", False, (2027, 2027)),
        ("2027-03", "2027-03", False, (2027, 2027)),
        ("2027", "2030", False, (2027, 2030)),
        ("2026-12-17", "2036-12-17", False, (2026, 2036)),  # 앞으로 10년
        ("2027-01-01", "2027-01-29", False, (2027, 2027)),  # 28일 이상 범위
        # 반례: 하루·한 주·28일 미만 범위에는 싣지 않는다.
        ("2026-12-17", "2026-12-17", False, None),
        ("2026-12-14", "2026-12-20", False, None),
        ("2027-01-01", "2027-01-28", False, None),
        (None, None, False, None),  # 시점 없는 원국 질문
        # 대운을 묻는 질문은 시점이 없거나 하루여도 올해를 창으로 쓴다.
        (None, None, True, (2026, 2026)),
        ("2026-12-17", "2026-12-17", True, (2026, 2026)),
    ],
)
def test_chat_motion_window(
    start: str | None, end: str | None, frame: bool, expected: tuple[int, int] | None,
) -> None:
    tr = None if start is None else SimpleNamespace(start=start, end=end)
    assert chat_service._stage_motion_window(tr, _T, frame) == expected


def _preview(q: str) -> str:
    r = chat_service.chat(_BIRTH, q, _T, dry_run=True)
    assert r.status == "dry_run", (q, r.status)
    return r.prompt_preview or ""


def test_chat_year_question_carries_block_once() -> None:
    p = _preview("내년 이직운 어때요?")
    assert p.count(_HEADER) == 1
    assert "- 대운 壬辰(2025–2034년, 45–54세) [현재]" in p
    assert "  · 이 대운 위의 세운: 2027년 丁未 관대(밖)" in p


def test_chat_ten_year_question_carries_year_lines_for_both_daewoon() -> None:
    p = _preview("앞으로 10년 흐름 알려줘")
    assert p.count(_HEADER) == 1
    assert "- 대운 壬辰(" in p and "- 대운 癸巳(" in p
    assert p.count("이 대운 위의 세운") == 2  # 올해 포함 11해 — 종전 상한(6해)에서는 빠졌다


@pytest.mark.parametrize("q", ["오늘 운세 어때?", "나는 어떤 사람이야?"])
def test_chat_day_and_natal_questions_carry_no_block(q: str) -> None:
    assert _HEADER not in _preview(q)
