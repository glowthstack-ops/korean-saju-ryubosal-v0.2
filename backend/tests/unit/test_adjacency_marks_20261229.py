"""인접 점검 2·3단계(2026-12-29) — 공용 거리 기준·원국 관계의 거리 표기·십성 구조의 자리 표기.

근거: doc/v2_2/ADJACENCY_AUDIT_2026-12-29.md. 두 단계 모두 표기·서술 전용이다 — 성립 판정·점수는
바꾸지 않는다는 것을 반례로 함께 지킨다.
"""

from __future__ import annotations

from datetime import date, time

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config
from saju_engines.chart_interpretation import (
    RELATION_GAP_RULE,
    has_relation_gap_mark,
    relation_gap_mark,
)
from saju_engines.pattern_leg_position import LEG_POSITION_RULE, leg_position_note
from saju_engines.structure_patterns import detect_structure_patterns
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.pillar_gap import (
    gap_kind,
    gap_label_ko,
    is_adjacent,
    pillar_gap,
    relation_gap,
)

_TODAY = date(2026, 12, 29)


def _birth(d: date, t: time | None, gender: str) -> BirthInput:
    return BirthInput(birth_date=d, birth_time=t, birth_place_name="서울", gender=gender)


# 庚申 丁亥 己亥 己巳 — 申亥 해(연–월 붙음·연–일 한 칸), 申巳 합·파(연–시 멀리),
# 亥巳 충(월–시 한 칸·일–시 붙음), 亥亥 자형(월–일 붙음).
_BASE = _birth(date(1980, 11, 22), time(9, 40), "male")
# 庚午 癸未 己亥 癸酉 — 떨어진 두 자리 관계가 없는 명식(午未 합만, 연–월).
_NO_GAP = _birth(date(1990, 8, 2), time(17, 54), "female")
# 丁酉 庚戌 癸酉 己未 — 재생살의 두 글자가 연간·시간(멀리).
_FAR = _birth(date(1957, 10, 28), time(13, 59), "female")
# 甲戌 甲戌 壬辰 庚子 — 살인상생의 두 글자가 일지 본기·시간(천간과 지지로 갈림).
_SPLIT = _birth(date(1994, 11, 2), time(0, 42), "male")
# 壬申 壬寅 丙子 甲午 — 살인상생의 두 글자가 월간·시간(일간 양옆).
_FLANK = _birth(date(1992, 3, 1), time(12, 45), "female")
# 丁卯 戊申 癸巳 辛酉 — 재관인상생(다리 셋).
_THREE = _birth(date(1987, 8, 12), time(20, 24), "male")


# ── 공용 거리 기준 ─────────────────────────────────────────────────────────────
def test_pillar_gap_grades() -> None:
    assert [pillar_gap("year", p) for p in ("year", "month", "day", "hour")] == [0, 1, 2, 3]
    assert pillar_gap("year", "luck") is None
    assert is_adjacent("month", "day") and not is_adjacent("month", "hour")
    assert not is_adjacent("day", "day") and not is_adjacent("day", "luck")
    assert (gap_kind("year", "month"), gap_kind("year", "day"), gap_kind("year", "hour")) == (
        "adjacent", "skip", "far",
    )
    assert gap_kind("day", "day") is None
    assert (gap_label_ko("skip"), gap_label_ko("far")) == ("한 칸 건넘", "멀리 떨어짐")
    assert gap_label_ko("adjacent") == "" and gap_label_ko(None) == ""


def test_relation_gap_treats_month_hour_stems_as_adjacent() -> None:
    # 천간의 월간–시간은 사이에 일간만 있다(子平眞詮 "无所隔") — 붙은 것으로 본다.
    assert relation_gap("stem", ["month", "hour"]) == "adjacent"
    # 반례 — 지지의 월지–시지는 일지를 사이에 둔 한 칸 건넘이다. 천간의 연간–일간도 한 칸 건넘.
    assert relation_gap("branch", ["month", "hour"]) == "skip"
    assert relation_gap("stem", ["year", "day"]) == "skip"
    assert relation_gap("branch", ["year", "hour"]) == "far"
    # 세 자리 관계·지장간 관계·기둥 관계는 등급을 매기지 않는다.
    assert relation_gap("branch", ["year", "month", "day"]) is None
    assert relation_gap("hidden_stem", ["month", "day"]) is None
    assert relation_gap("pillar", ["year"]) is None


# ── 원국 관계의 거리 필드·표기 ─────────────────────────────────────────────────
def test_interactions_carry_gap_without_changing_judgment() -> None:
    chart = calculate(_BASE)
    assert chart.structure_analysis is not None
    got = {
        (i.relation_type, tuple(i.positions)): i.gap
        for i in chart.structure_analysis.interactions if i.scope == "branch"
    }
    assert got == {
        ("harm", ("year", "month")): "adjacent",
        ("harm", ("year", "day")): "skip",
        ("six_combination", ("year", "hour")): "far",
        ("break", ("year", "hour")): "far",
        ("clash", ("month", "hour")): "skip",
        ("clash", ("day", "hour")): "adjacent",
        ("self_punishment", ("month", "day")): "adjacent",
    }
    # 지장간 관계에는 등급이 없다.
    hidden = [i for i in chart.structure_analysis.interactions if i.scope == "hidden_stem"]
    assert hidden and all(i.gap is None for i in hidden)


def test_gap_mark_is_display_only() -> None:
    """거리 필드를 지워도 구조 패턴의 성립 목록·강도가 그대로다(표기 전용 — 판정이 읽지 않는다)."""
    chart = calculate(_BASE)
    sa = chart.structure_analysis
    assert sa is not None
    stripped = chart.model_copy(update={"structure_analysis": sa.model_copy(update={
        "interactions": [i.model_copy(update={"gap": None}) for i in sa.interactions],
    })})
    assert [(p.pattern_id, p.strength) for p in detect_structure_patterns(stripped)] == [
        (p.pattern_id, p.strength) for p in detect_structure_patterns(chart)
    ]


def test_prompt_marks_only_separated_relations(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "QUESTION_FRAME_SHADOW", False, raising=False)
    preview = chat_service.chat(_BASE, "내 사주 구조 알려줘", _TODAY, dry_run=True).prompt_preview
    assert preview is not None
    line = next(ln for ln in preview.splitlines() if ln.startswith("원국 관계: "))
    parts = line[len("원국 관계: "):].split(" / ")
    marked = {p.split(":")[0]: p for p in parts if "[" in p.split(" — ")[0]}
    # 한 칸 건넌 충(월–시)과 멀리 있는 합(연–시)에 표기가 붙는다.
    assert any("亥·巳" in p and "[한 칸 건넘]" in p for p in parts)
    assert any("申·巳" in p and "[멀리 떨어짐]" in p for p in parts)
    assert marked
    # 반례 — 붙은 관계(일–시 충, 월–일 자형)에는 표기가 없다.
    plain = [p for p in parts if "[한 칸 건넘]" not in p and "[멀리 떨어짐]" not in p]
    assert any("亥·巳" in p for p in plain) and any("亥·亥" in p for p in plain)
    assert preview.count(RELATION_GAP_RULE) == 1
    # 반례 — 떨어진 관계가 없는 명식에는 표기도 규칙 줄도 없다.
    none = chat_service.chat(_NO_GAP, "내 사주 구조 알려줘", _TODAY, dry_run=True).prompt_preview
    assert none is not None and RELATION_GAP_RULE not in none
    assert "[한 칸 건넘]" not in none and "[멀리 떨어짐]" not in none
    # 끄면 붙지 않는다.
    monkeypatch.setattr(period_v2_config, "RELATION_GAP_MARK_ENABLED", False)
    off = chat_service.chat(_BASE, "내 사주 구조 알려줘", _TODAY, dry_run=True).prompt_preview
    assert off is not None and RELATION_GAP_RULE not in off and "[한 칸 건넘]" not in off


def test_gap_mark_helpers() -> None:
    assert relation_gap_mark("skip") == " [한 칸 건넘]"
    assert relation_gap_mark("far") == " [멀리 떨어짐]"
    assert relation_gap_mark("adjacent") == "" and relation_gap_mark(None) == ""
    assert has_relation_gap_mark(["충: 子·午 (배우자궁·자녀·결과궁) [한 칸 건넘]"])
    assert not has_relation_gap_mark(["충: 子·午 (배우자궁·자녀·결과궁)"])


# ── 십성 구조의 자리 표기 ──────────────────────────────────────────────────────
def _notes(birth: BirthInput) -> dict[str, str]:
    return {p.pattern_id: p.position_note for p in detect_structure_patterns(calculate(birth))}


def test_leg_position_grades() -> None:
    base = _notes(_BASE)
    # 같은 기둥의 천간과 지지 — 비겁 다리는 일간도 센다.
    assert base["DEUKBI_IJAE"] == "일지 亥의 본기 壬(정재) ↔ 일간 己: 붙어 있음(같은 기둥)"
    no_gap = _notes(_NO_GAP)
    assert no_gap["SIKSANG_SAENGJAE"] == "연간 庚(상관) ↔ 월간 癸(편재): 붙어 있음(옆자리)"
    # 같은 층에서 한 칸을 사이에 두면 사이 글자와 그 십성을 함께 적는다.
    assert no_gap["SIKSANG_SEOLSU"] == (
        "일간 己 ↔ 연간 庚(상관): 한 칸 건너 있음 — 사이에 월간 癸(편재)"
    )
    assert _notes(_FAR)["JAE_SAENGSAL"] == (
        "연간 丁(편재) ↔ 시간 己(편관): 멀리 떨어져 있음(연–시)"
    )
    assert _notes(_SPLIT)["SAL_IN_SANGSAENG"] == (
        "일지 辰의 본기 戊(편관) ↔ 시간 庚(편인): 천간과 지지로 갈려 있음"
    )
    # 천간의 월간–시간은 사이에 일간만 있어 붙은 것으로 적는다.
    assert _notes(_FLANK)["SAL_IN_SANGSAENG"] == (
        "월간 壬(편관) ↔ 시간 甲(편인): 붙어 있음(일간 양옆)"
    )
    # 다리가 셋이면 이웃한 두 다리마다 적는다.
    assert _notes(_THREE)["JAEGWANIN_SANGSAENG"] == (
        "연간 丁(편재) ↔ 월간 戊(정관): 붙어 있음(옆자리) / "
        "월간 戊(정관) ↔ 시간 辛(편인): 붙어 있음(일간 양옆)"
    )


def test_leg_position_is_absent_where_it_does_not_apply(monkeypatch: pytest.MonkeyPatch) -> None:
    base = _notes(_BASE)
    # 세력·밴드로만 서는 구조(다리가 둘 미만)에는 자리 표기가 없다.
    assert base["JAEDA_SINYAK"] == ""
    assert leg_position_note(calculate(_BASE), "NO_SUCH_PATTERN") == ""
    # 시주 미상은 적지 않는다(출생시간에 따라 자리가 달라진다).
    unknown = calculate(_birth(date(1980, 11, 22), None, "male"))
    assert leg_position_note(unknown, "DEUKBI_IJAE") == ""
    assert all(p.position_note == "" for p in detect_structure_patterns(unknown))
    # 떨어져 있어도 구조는 그대로 선다 — 표기를 꺼도 성립 목록·강도가 같다(성립 조건 불변).
    on = [(p.pattern_id, p.strength) for p in detect_structure_patterns(calculate(_FAR))]
    monkeypatch.setattr(period_v2_config, "STRUCTURE_LEG_POSITION_NOTE_ENABLED", False)
    off = detect_structure_patterns(calculate(_FAR))
    assert [(p.pattern_id, p.strength) for p in off] == on
    assert all(p.position_note == "" for p in off)


def test_llm_line_and_blocks_carry_position(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "QUESTION_FRAME_SHADOW", False, raising=False)
    far = next(
        p for p in detect_structure_patterns(calculate(_FAR)) if p.pattern_id == "JAE_SAENGSAL"
    )
    assert far.llm_line.endswith(
        "[자리: 연간 丁(편재) ↔ 시간 己(편관): 멀리 떨어져 있음(연–시)]"
    )
    # 반례 — 자리 표기가 없는 구조의 줄은 그대로다.
    plain = next(p for p in detect_structure_patterns(calculate(_BASE)) if not p.position_note)
    assert "[자리:" not in plain.llm_line
    preview = chat_service.chat(_FAR, "내 사주 구조 알려줘", _TODAY, dry_run=True).prompt_preview
    assert preview is not None
    if "[자리: " in preview:  # 선별된 구조에 자리 표기가 있을 때만 규칙 줄이 붙는다
        assert preview.count(LEG_POSITION_RULE) == 1
    else:
        assert LEG_POSITION_RULE not in preview
    monkeypatch.setattr(period_v2_config, "STRUCTURE_LEG_POSITION_NOTE_ENABLED", False)
    off = chat_service.chat(_FAR, "내 사주 구조 알려줘", _TODAY, dry_run=True).prompt_preview
    assert off is not None and "[자리: " not in off and LEG_POSITION_RULE not in off


def test_report_sections_carry_position_rule_with_marked_patterns() -> None:
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code="RPT_FULL",
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=None, period=ReportPeriod(start="2026-12-01", end="2031-12-31"),
    )
    bodies = [c.body_prompt for c in report_service.plan_report(_FAR, spec, _TODAY)]
    marked = [b for b in bodies if "[자리: " in b]
    assert marked, "자리 표기가 실린 섹션이 하나는 있어야 한다"
    assert all(b.count(LEG_POSITION_RULE) == 1 for b in marked)
    # 반례 — 자리 표기가 없는 섹션에는 규칙 줄이 없다.
    assert all(LEG_POSITION_RULE not in b for b in bodies if "[자리: " not in b)
