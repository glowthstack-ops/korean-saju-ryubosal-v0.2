"""원국 관계 줄의 이름과 오행 구조의 십성 표기(2026-12-24 점검 결함 교정).

- 형이 같은 두 글자의 충·파·해 이름으로 표시되던 것(丑未·未戌·寅申·寅巳), 영문 종류명이 그대로
  나가던 것(반합·파·병존)을 막는다.
- 오행 과다 구조 문구에 한 일간에서만 맞는 십성 낱말이 고정돼 있던 것을 막고, 십성은 엔진이
  일간 오행으로 계산해 붙인다.

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

import re
from datetime import date, time
from itertools import combinations

import pytest

from saju_api.services.manse_service import calculate
from saju_engines import chart_interpretation as ci
from saju_engines.context_reducer import _pattern_four_stage_line
from saju_engines.structure_patterns import (
    detect_structure_patterns,
    element_chart_note,
    element_group,
    load_structure_patterns,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.constants import (
    BRANCH_BREAKS,
    BRANCH_CLASHES,
    BRANCH_HARMS,
    DIRECTIONAL_COMBINATIONS,
    PUNISHMENT_MUTUAL,
    PUNISHMENT_TRIPLES,
    SELF_PUNISHMENT,
    SIX_COMBINATIONS,
    STEM_COMBINATIONS,
    THREE_HARMONY,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result

# 丙寅 甲午 丁未 庚戌 — 未·戌 에 파와 형이 함께 선다. 일간 丁(火)에게 火=비겁·金=재성.
_A = ("1986-07-02", "21:30", "male")
# 庚申 丁亥 己亥 己巳 — 申·巳 에 합과 파가 함께 서고 亥·亥 병존, 己·己 병존.
_B = ("1980-11-22", "09:40", "male")
# 辛酉 辛卯 乙未 丁丑 — 未·丑 에 충과 형이 함께 서고 酉·丑, 卯·未 반합.
_C = ("1981-03-18", "03:30", "female")

_TEN_GOD_WORDS = re.compile(
    "비겁|비견|겁재|식상|식신|상관|재성|정재|편재|관살|관성|정관|편관|칠살|인성|정인|편인|일간"
)
#: manse_core 가 원국에서 내보내는 가시 관계 종류 전부(간여지동은 기둥 단위라 따로 이름표가 있다).
_ENGINE_KINDS = (
    "stem_combination", "stem_duplication", "six_combination", "clash", "break", "harm",
    "punishment", "self_punishment", "half_harmony", "three_harmony", "directional",
    "branch_duplication",
)


def _chart(spec: tuple[str, str, str]) -> ManseV2Result:
    d, hhmm, gender = spec
    y, m, dd = (int(x) for x in d.split("-"))
    hh, mm = (int(x) for x in hhmm.split(":"))
    return calculate(BirthInput(
        birth_date=date(y, m, dd), birth_time=time(hh, mm), birth_place_name="서울",
        gender=gender,
    ))


@pytest.mark.parametrize(("relation_type", "members", "label"), [
    ("punishment", ["未", "丑"], "축미형(축술미삼형 중 두 글자)"),
    ("punishment", ["未", "戌"], "미술형(축술미삼형 중 두 글자)"),
    ("punishment", ["寅", "申"], "인신형(인사신삼형 중 두 글자)"),
    ("punishment", ["寅", "巳"], "인사형(인사신삼형 중 두 글자)"),
    ("punishment", ["申", "巳"], "사신형(인사신삼형 중 두 글자)"),
    ("punishment", ["丑", "丑", "未"], "축미형(축술미삼형 중 두 글자)"),
    ("punishment", ["寅", "巳", "申"], "인사신삼형"),
    ("punishment", ["子", "卯"], "자묘형"),
    ("clash", ["未", "丑"], "축미충"),
    ("break", ["未", "戌"], "미술파"),
    ("break", ["申", "巳"], "사신파"),
    ("six_combination", ["申", "巳"], "사신합"),
    ("harm", ["寅", "巳"], "인사해"),
    ("half_harmony", ["酉", "丑"], "축유반합"),
    ("self_punishment", ["亥", "亥"], "해해자형"),
    ("branch_duplication", ["亥", "亥"], "지지 병존"),
    ("stem_duplication", ["辛", "辛"], "천간 병존"),
])
def test_relation_label_follows_engine_kind(
    relation_type: str, members: list[str], label: str,
) -> None:
    assert ci.relation_label(relation_type, members)[0] == label


def test_partial_punishment_does_not_borrow_other_relation_text() -> None:
    # 삼형의 두 글자는 그 글자 쌍의 충·파·해 문장도, 세 글자 삼형의 문장도 빌리지 않는다.
    for members in (["未", "丑"], ["未", "戌"], ["寅", "申"], ["寅", "巳"], ["申", "巳"]):
        assert ci.relation_label("punishment", members)[1] is None
    assert ci.relation_label("punishment", ["寅", "巳", "申"])[1] == "rel_寅巳申三刑"
    assert ci.relation_label("clash", ["未", "丑"])[1] == "rel_丑未沖"


def _engine_emittable() -> list[tuple[str, list[str]]]:
    """manse_core 관계 표에서 원국에 설 수 있는 (종류, 글자) 전부 — 삼형·삼합의 두 글자 포함."""
    out: list[tuple[str, list[str]]] = []
    out += [("stem_combination", [s.value for s in pair]) for pair in STEM_COMBINATIONS]
    out += [("six_combination", [b.value for b in pair]) for pair in SIX_COMBINATIONS]
    out += [("clash", [b.value for b in pair]) for pair in BRANCH_CLASHES]
    out += [("break", [b.value for b in pair]) for pair in BRANCH_BREAKS]
    out += [("harm", [b.value for b in pair]) for pair in BRANCH_HARMS]
    out += [("punishment", [b.value for b in pair]) for pair in PUNISHMENT_MUTUAL]
    for triple in PUNISHMENT_TRIPLES:
        out.append(("punishment", [b.value for b in triple]))
        out += [("punishment", [a.value, b.value]) for a, b in combinations(sorted(triple), 2)]
    for members, _element, royal in THREE_HARMONY:
        out.append(("three_harmony", [b.value for b in members]))
        out += [("half_harmony", [royal.value, b.value]) for b in members if b != royal]
    out += [("directional", [b.value for b in members]) for members, _ in DIRECTIONAL_COMBINATIONS]
    out += [("self_punishment", [b.value, b.value]) for b in SELF_PUNISHMENT]
    out += [("branch_duplication", [b.value, b.value]) for b in Branch]
    out += [("stem_duplication", [s.value, s.value]) for s in Stem]
    return out


def test_no_engine_kind_leaks_as_ascii_label() -> None:
    cases = _engine_emittable()
    assert {kind for kind, _ in cases} == set(_ENGINE_KINDS)
    for kind, members in cases:
        label = ci.relation_label(kind, members)[0]
        assert not label.isascii(), (kind, members, label)


def test_label_kind_matches_engine_kind_for_every_pair() -> None:
    # 어떤 두 글자에서도 형이 충·파·해·합 이름으로, 충·파·해가 다른 이름으로 나가지 않는다.
    tail = {"clash": "충", "break": "파", "harm": "해", "six_combination": "합"}
    branches = [b.value for b in Branch]
    for a, b in combinations(branches, 2):
        for kind, end in tail.items():
            item = ci._match_relation_item(kind, [a, b])
            if item is not None:
                assert item["name"].endswith(end), (kind, a, b, item["name"])
        item = ci._match_relation_item("punishment", [a, b])
        if item is not None:
            assert item["name"].endswith("형"), (a, b, item["name"])


def test_natal_relation_lines_show_punishment_once_under_its_own_name() -> None:
    lines_c, _ = ci._natal_relations(_chart(_C))
    core_c = [x for x in lines_c if not x.startswith("암합")]
    assert sum(x.startswith("축미충:") for x in core_c) == 1
    assert sum(x.startswith("축미형(축술미삼형 중 두 글자):") for x in core_c) == 1
    assert sum(x.startswith("축유반합:") for x in core_c) == 1
    assert sum(x.startswith("천간 병존:") for x in core_c) == 1

    lines_a, _ = ci._natal_relations(_chart(_A))
    assert sum(x.startswith("미술파:") for x in lines_a) == 1
    assert sum(x.startswith("미술형(축술미삼형 중 두 글자):") for x in lines_a) == 1

    lines_b, ids_b = ci._natal_relations(_chart(_B))
    assert sum(x.startswith("사신파:") for x in lines_b) == 1
    assert sum(x.startswith("지지 병존:") for x in lines_b) == 1
    assert "rel_巳申破" in ids_b

    for lines in (lines_a, lines_b, lines_c):
        core = [x for x in lines if not x.startswith("암합")]
        assert len(core) == len(set(core))
        assert all(not x.split(":", 1)[0].isascii() for x in core)


def test_element_group_by_day_element() -> None:
    groups = [element_group("火", e) for e in "火土金水木"]
    assert groups == ["비겁", "식상", "재성", "관성", "인성"]
    assert element_group("金", "火") == "관성"
    assert element_group("", "火") is None


def test_element_chart_note_only_for_element_structures() -> None:
    by_id = {p.pattern_id: p for p in load_structure_patterns().patterns}
    assert element_chart_note(by_id["HWADA_GEUMSAK"], "火") == "火=비겁 · 金=재성"
    assert element_chart_note(by_id["HWADA_GEUMSAK"], "金") == "火=관성 · 金=비겁"
    assert element_chart_note(by_id["MOKHWA_TONGMYEONG"], "土") == "木=관성 · 火=인성"
    # 십성 사슬 구조·몸의 부담 구조·천간 글자로만 적힌 구조에는 붙이지 않는다.
    assert element_chart_note(by_id["SIKSANG_SAENGJAE"], "火") == ""
    assert element_chart_note(by_id["HEAT_DRYNESS_BURDEN"], "火") == ""
    assert element_chart_note(by_id["JEONGHWA_YEONGEUM"], "火") == ""
    assert element_chart_note(by_id["HWADA_GEUMSAK"], "") == ""


def test_overload_element_tags_carry_no_fixed_ten_god_word() -> None:
    # 오행 과다 구조의 문구는 모든 일간에 쓰인다 — 한 일간에서만 맞는 십성 낱말은 두지 않는다.
    patterns = [
        p for p in load_structure_patterns().patterns
        if "element_image" in p.family and "overload" in p.family
    ]
    assert len(patterns) == 20
    for p in patterns:
        assert not _TEN_GOD_WORDS.search(p.llm_tag), (p.pattern_id, p.llm_tag)


def test_detected_element_pattern_line_names_this_charts_ten_gods() -> None:
    pats = {p.pattern_id: p for p in detect_structure_patterns(_chart(_A))}
    p = pats["HWADA_GEUMSAK"]
    assert p.chart_note == "火=비겁 · 金=재성"
    assert "[이 명식: 火=비겁 · 金=재성]" in p.llm_line
    assert "관살" not in p.llm_line
    assert "[이 명식: 火=비겁 · 金=재성]" in _pattern_four_stage_line(p)
    # 십성 사슬 구조는 오행=십성군 표기가 아니라 오행 쌍 사슬 표기를 받는다(같은 날 2차 반영).
    assert "火=비겁" not in pats["BIGEOP_TALJAE"].llm_line
    assert "[이 명식: 火 비겁 → 金 재성 — " in pats["BIGEOP_TALJAE"].llm_line
