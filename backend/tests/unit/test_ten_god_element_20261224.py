"""십성 × 오행 풀이 층(2026-12-24) — 일하는 방식 블록·사슬 구조 표기·관계 줄 십성 구절·원국 천간충.

같은 십성도 어느 오행으로 서 있느냐에 따라 일하는 방식이 다르다는 점을 세 자리에 싣는다. 모두
일간 오행에서 바로 나오는 계산값이고 문구는 사전에서 고른다(점수·판정 불변).

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

import copy
import inspect
import json
from datetime import date, time, timedelta
from itertools import combinations
from pathlib import Path

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import chart_interpretation as ci
from saju_engines import period_v2_config
from saju_engines import ten_god_element as T
from saju_engines.context_reducer import _append_structure_patterns
from saju_engines.dictionaries import (
    ElementPairFlowFile,
    ElementTenGodStyleFile,
    RelationTenGodPairsFile,
    _lint_element_pair_flow,
    _lint_element_ten_god_style,
    _lint_relation_ten_god_pairs,
)
from saju_engines.structure_patterns import (
    detect_structure_patterns,
    element_group,
    load_structure_patterns,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.constants import STEM_CLASHES
from saju_shared_types.manse_result import ManseV2Result

_INTERP = Path(__file__).resolve().parents[2] / "dictionaries" / "interpretations"
_TODAY = date(2026, 12, 24)
_ELEMENTS = ("木", "火", "土", "金", "水")
_GROUPS = ("비겁", "식상", "재성", "관성", "인성")

# 丙寅 甲午 丁未 庚戌 — 甲·庚 천간충(월간·시간), 火 비겁이 金 재성을 누르는 구조(비겁탈재).
_A = BirthInput(
    birth_date=date(1986, 7, 2), birth_time=time(21, 30), birth_place_name="서울", gender="male",
)
# 庚申 丁亥 己亥 己巳 — 亥·巳 충이 두 자리에 서고, 관성(木)은 드러난 글자가 없다. 천간충 없음.
_B = BirthInput(
    birth_date=date(1980, 11, 22), birth_time=time(9, 40), birth_place_name="서울", gender="male",
)
# 辛酉 辛卯 乙未 丁丑 — 일간 乙이 연간·월간 辛과 천간충(을신충), 未·丑 은 같은 土끼리의 충.
_C = BirthInput(
    birth_date=date(1981, 3, 18), birth_time=time(3, 30), birth_place_name="서울",
    gender="female",
)
_B_UNKNOWN_HOUR = BirthInput(
    birth_date=date(1980, 11, 22), birth_time=None, birth_place_name="서울", gender="male",
)


def _raw(name: str) -> dict:
    data: dict = json.loads((_INTERP / name).read_text("utf-8"))
    return data


@pytest.fixture(scope="module")
def chart_a() -> ManseV2Result:
    return calculate(_A)


@pytest.fixture(scope="module")
def chart_b() -> ManseV2Result:
    return calculate(_B)


@pytest.fixture(scope="module")
def chart_c() -> ManseV2Result:
    return calculate(_C)


# ── 사전 ─────────────────────────────────────────────────────────────────────


def test_mode_cells_cover_twenty_five_and_never_fix_a_trade() -> None:
    raw = _raw("element_ten_god_style.json")
    assert _lint_element_ten_god_style(ElementTenGodStyleFile.model_validate(raw)) == []
    modes = T.element_modes()
    assert set(modes) == {(e, g) for e in _ELEMENTS for g in _GROUPS}
    assert set(T.mode_labels()) == set(_GROUPS)
    # mode 는 text(성격이 드러나는 모습)와 다른 문장이다 — 같은 문장을 두 칸에 복사하지 않았다.
    assert all(it["mode"] != it["text"] for it in raw["items"])

    def _errors(mutate) -> list[str]:
        doc = copy.deepcopy(raw)
        mutate(doc)
        return _lint_element_ten_god_style(ElementTenGodStyleFile.model_validate(doc))

    def _fix_trade(doc) -> None:  # "金 재성이니 금융업" 꼴
        cell = next(it for it in doc["items"] if (it["element"], it["group"]) == ("金", "재성"))
        cell["mode"] = "금융 쪽 일에서 돈을 번다 — 숫자를 다루는 자리가 맞는다."

    def _fix_asset(doc) -> None:
        cell = next(it for it in doc["items"] if (it["element"], it["group"]) == ("土", "재성"))
        cell["mode"] = "부동산으로 모아서 지킨다 — 눈에 보이는 것으로 쌓아 둔다."

    def _drop_label(doc) -> None:
        del doc["modeLabels"]["재성"]

    def _assert_outcome(doc) -> None:
        doc["items"][0]["mode"] += " 그래서 반드시 성공한다."

    assert any("mode 에 직업·자산 확정 낱말 '금융'" in e for e in _errors(_fix_trade))
    assert any("mode 에 직업·자산 확정 낱말 '부동산'" in e for e in _errors(_fix_asset))
    assert any("modeLabels" in e for e in _errors(_drop_label))
    assert any("단정 어휘 '반드시'" in e for e in _errors(_assert_outcome))


def test_element_pair_flow_lint_catches_counterexamples() -> None:
    raw = _raw("element_pair_flow.json")
    assert _lint_element_pair_flow(ElementPairFlowFile.model_validate(raw)) == []
    flows = T.pair_flows()
    assert len(flows) == 10
    assert sum(1 for it in flows.values() if it["kind"] == "generate") == 5
    assert all(("over" in it) == (it["kind"] == "control") for it in flows.values())

    def _errors(mutate) -> list[str]:
        doc = copy.deepcopy(raw)
        mutate(doc)
        return _lint_element_pair_flow(ElementPairFlowFile.model_validate(doc))

    def _wrong_kind(doc) -> None:
        doc["items"][0]["kind"] = "control"   # 木→火 는 生
        doc["items"][0]["over"] = "꺼진다"

    def _over_on_generate(doc) -> None:
        doc["items"][1]["over"] = "넘친다"

    def _duplicate_pair(doc) -> None:
        doc["items"][2]["from"], doc["items"][2]["to"] = "木", "火"

    def _reverse_pair(doc) -> None:  # 火→木 은 生도 克도 아니다
        doc["items"][0]["from"], doc["items"][0]["to"] = "火", "木"

    assert any("kind 는 generate" in e for e in _errors(_wrong_kind))
    assert any("over 는 克" in e for e in _errors(_over_on_generate))
    assert any("한 번씩" in e for e in _errors(_duplicate_pair))
    assert any("한 번씩" in e for e in _errors(_reverse_pair))


def test_relation_ten_god_pairs_lint_catches_counterexamples() -> None:
    raw = _raw("relation_ten_god_pairs.json")
    assert _lint_relation_ten_god_pairs(RelationTenGodPairsFile.model_validate(raw)) == []
    texts = T.group_pair_texts()
    assert set(texts) == {frozenset((a, b)) for a in _GROUPS for b in _GROUPS}
    assert len(texts) == 15

    def _errors(mutate) -> list[str]:
        doc = copy.deepcopy(raw)
        mutate(doc)
        return _lint_relation_ten_god_pairs(RelationTenGodPairsFile.model_validate(doc))

    def _wrong_kind(doc) -> None:
        item = next(it for it in doc["items"] if it["groups"] == ["식상", "관성"])
        item["kind"] = "generate"  # 식상과 관성은 서로 누르는 군

    def _duplicate(doc) -> None:
        doc["items"][5]["groups"] = ["재성", "식상"]  # 순서만 바꾼 같은 쌍

    def _kin_word(doc) -> None:  # 육친은 명식 머리의 육친 줄이 맡는다
        doc["items"][2]["text"] = "아내와 돈 사이의 일 — 수입원끼리, 가진 것끼리."

    assert any("식상–관성 kind 는 control" in e for e in _errors(_wrong_kind))
    assert any("15종" in e for e in _errors(_duplicate))
    assert any("금지 어휘 '아내'" in e for e in _errors(_kin_word))


# ── 오행 ↔ 십성군 ─────────────────────────────────────────────────────────────


def test_group_element_is_the_inverse_of_element_group() -> None:
    for day in _ELEMENTS:
        seen = set()
        for group in _GROUPS:
            element = T.group_element(day, group)
            assert element is not None and element_group(day, element) == group
            seen.add(element)
        assert seen == set(_ELEMENTS)  # 한 명식에서 다섯 군은 다섯 오행에 하나씩 선다
    assert T.group_element("土", "재성") == "水" and T.group_element("木", "재성") == "土"
    assert T.group_element("?", "재성") is None and T.group_element("土", "배우자") is None


# ── 사슬 구조 표기 ────────────────────────────────────────────────────────────


def test_same_chain_structure_reads_differently_by_day_element() -> None:
    family = ["generation_flow"]
    earth = T.chain_chart_note("output -> wealth", family, "土")
    wood = T.chain_chart_note("output -> wealth", family, "木")
    assert earth == "金 식상 → 水 재성 — 흘러 쓰인다"
    assert wood == "火 식상 → 土 재성 — 자리 잡는다"
    assert earth != wood  # 같은 식상생재도 일간이 다르면 이어지는 모양이 다르다
    # 누르는 쌍은 지나칠 때의 모습을 함께 적는다.
    assert T.chain_chart_note("peer X wealth", ["conflict"], "火") == (
        "火 비겁 → 金 재성 — 달군다(지나치면 녹는다)"
    )
    # 방향은 오행이 정한다 — 관계식에 인성이 먼저 적혀도 누르는 쪽(재성)이 앞에 온다.
    assert T.chain_chart_note("resource(excess) X by wealth", ["control"], "土") == (
        "水 재성 → 火 인성 — 식힌다(지나치면 열이 꺼진다)"
    )
    # 마디가 셋이면 이웃한 쌍마다 잇고, 일간은 '일간'으로 적는다.
    assert T.chain_chart_note(
        "ZHENGGUAN -> resource -> day_master", ["generation_flow"], "土",
    ) == "木 관성 → 火 인성 — 드러난다 · 火 인성 → 土 일간 — 자리 잡는다"
    # 쉼표 뒤 조건은 마디가 아니다.
    assert T.chain_chart_note("wealth(excess) -> QISHA, DM weak", ["overload"], "土") == (
        "水 재성 → 木 관성 — 자란다"
    )


def test_chain_note_is_empty_where_there_is_no_ten_god_chain() -> None:
    # 오행으로 적힌 구조는 오행=십성군 표기가 맡는다.
    assert T.chain_chart_note("火 excessive -> 金 melted", ["element_image"], "火") == ""
    # 이어지는 마디가 없는 관계식.
    assert T.chain_chart_note("wealth (overload) + weak day_master", ["overload"], "土") == ""
    # 십성군 낱말이 없는 마디.
    assert T.chain_chart_note("庚 splits 甲 -> feeds 丁", ["control"], "土") == ""
    # 일간 오행을 모르면 붙이지 않는다.
    assert T.chain_chart_note("output -> wealth", ["generation_flow"], "") == ""


def test_every_ten_god_chain_entry_gets_a_note_for_every_day_element() -> None:
    entries = [
        e for e in load_structure_patterns().patterns
        if ("->" in e.structure or " X " in e.structure) and "element_image" not in e.family
    ]
    assert len(entries) >= 20
    flows = T.pair_flows()
    for e in entries:
        notes = {day: T.chain_chart_note(e.structure, e.family, day) for day in _ELEMENTS}
        assert all(notes.values()), e.pattern_id
        assert len(set(notes.values())) == 5, e.pattern_id  # 일간 오행마다 다른 오행 쌍
        for note in notes.values():
            for leg in note.split(" · "):
                head, verb = leg.split(" — ")
                src, _a, _arrow, dst, _b = head.split(" ")
                item = flows[(src, dst)]  # 적힌 방향이 실제 生·克 방향이다
                assert verb.startswith(item["verb"])
                assert ("지나치면" in verb) == (item["kind"] == "control")


def test_detected_chain_pattern_carries_note_and_legend(
    chart_a: ManseV2Result, chart_b: ManseV2Result,
) -> None:
    pats = {p.pattern_id: p for p in detect_structure_patterns(chart_a)}
    assert pats["BIGEOP_TALJAE"].chart_note == "火 비겁 → 金 재성 — 달군다(지나치면 녹는다)"
    legend = T.chain_note_legend(list(pats.values()))
    assert legend is not None
    assert "火→金 달군다 = 단단한 것을 달궈 쓸모 있는 모양으로 만든다" in legend
    assert legend.count("火→金") == 1  # 같은 쌍을 가진 구조가 둘이어도 뜻은 한 번
    # 구조 패턴 블록 끝에 읽는 법 한 줄이 붙는다.
    lines: list[str] = []
    _append_structure_patterns(lines, [pats["BIGEOP_TALJAE"]])
    assert lines[-1] == legend
    # 반례 — 사슬 표기가 없는 패턴만 실리면 읽는 법 줄도 없다(오행=십성군 표기는 대상이 아니다).
    only_element = [pats["HWADA_GEUMSAK"]]
    assert T.chain_note_legend(only_element) is None
    lines = []
    _append_structure_patterns(lines, only_element)
    assert not any("읽는 법" in line for line in lines)
    assert T.chain_note_legend(detect_structure_patterns(chart_b)) is None


# ── 관계 줄 십성 구절 ─────────────────────────────────────────────────────────


def test_relation_pair_phrase_names_both_sides_and_the_element_relation() -> None:
    assert T.relation_pair_phrase("己", ["亥", "巳"]) == (
        "亥 정재(水) ↔ 巳 정인(火): 돈·현실과 배움·문서·뒷받침 사이 · "
        "오행으로는 水가 火를 누르는 관계(식힌다)"
    )
    # 같은 사해충도 일간이 다르면 다른 십성 사이의 일이다.
    assert T.relation_pair_phrase("甲", ["亥", "巳"]).startswith(
        "亥 편인(水) ↔ 巳 식신(火): 받아들이고 준비하는 것과 만들어 내놓는 것 사이"
    )
    # 낳는 관계.
    assert T.relation_pair_phrase("己", ["申", "亥"]).endswith(
        "오행으로는 金이 水를 낳는 관계(흘러 쓰인다)"
    )
    # 오행이 같은 두 글자 — 오행 구절은 붙이지 않는다.
    same = T.relation_pair_phrase("甲", ["辰", "戌"])
    assert same == "辰 편재(土) ↔ 戌 편재(土): 돈과 돈 사이의 일 — 수입원끼리, 가진 것끼리"
    # 일간이 낀 관계 — '일간'으로 적고 십성군 쌍 문장은 붙이지 않는다.
    with_self = T.relation_pair_phrase("己", ["己", "甲"], self_index=0)
    assert with_self == "己 일간(土) ↔ 甲 정관(木): 오행으로는 木이 土를 누르는 관계(뚫는다)"
    # 같은 글자·세 글자·모르는 글자에는 붙이지 않는다.
    assert T.relation_pair_phrase("甲", ["辰", "辰"]) == ""
    assert T.relation_pair_phrase("甲", ["寅", "午", "戌"]) == ""
    assert T.relation_pair_phrase("甲", ["亥", "?"]) == ""


def test_natal_relation_lines_carry_phrase_once_per_glyph_pair(chart_b: ManseV2Result) -> None:
    lines, _ids = ci._natal_relations(chart_b)
    clash = [ln for ln in lines if ln.startswith("사해충: ")]
    assert len(clash) == 2  # 월지·시지, 일지·시지 두 자리
    # 월지·시지는 일지를 사이에 둔 자리라 거리 표기가 붙는다(2026-12-29 인접 점검 2단계).
    assert clash[0] == (
        "사해충: 亥·巳 (직업·환경궁·자녀·결과궁) [한 칸 건넘] — 亥 정재(水) ↔ 巳 정인(火): "
        "돈·현실과 배움·문서·뒷받침 사이 · 오행으로는 水가 火를 누르는 관계(식힌다)"
    )
    assert "[한 칸 건넘]" not in clash[1]  # 일지·시지는 붙은 자리
    assert "↔" not in clash[1]  # 같은 글자 쌍은 되풀이하지 않는다
    # 申·巳 는 합과 파가 함께 서지만 구절은 먼저 실린 줄에만 붙는다.
    pair = [ln for ln in lines if "申·巳" in ln]
    assert len(pair) == 2 and sum("↔" in ln for ln in pair) == 1
    # 병존·자형(같은 글자)에는 붙지 않는다.
    assert all("↔" not in ln for ln in lines if "병존" in ln or "자형" in ln)


def test_natal_stem_clash_is_listed_with_self_marked(
    chart_a: ManseV2Result, chart_b: ManseV2Result, chart_c: ManseV2Result,
) -> None:
    lines_a, ids_a = ci._natal_relations(chart_a)
    assert (
        "갑경충: 甲·庚 (직업·환경궁·자녀·결과궁) — 甲 정인(木) ↔ 庚 정재(金): "
        "돈·현실과 배움·문서·뒷받침 사이 · 오행으로는 金이 木을 누르는 관계(자른다)"
    ) in lines_a
    assert "rel_甲庚沖" in ids_a
    # 암합 보조 줄은 여전히 맨 끝이다.
    assert lines_a[-1].startswith("암합(보조") and lines_a.index(lines_a[-1]) > max(
        i for i, ln in enumerate(lines_a) if ln.startswith("갑경충")
    )
    # 일간이 낀 천간충 — 같은 글자가 두 기둥에 있어도 한 줄, 궁은 연 → 월 → 일 순.
    lines_c, ids_c = ci._natal_relations(chart_c)
    stem_c = [ln for ln in lines_c if ln.startswith("을신충: ")]
    assert stem_c == [
        "을신충: 辛·乙 (뿌리·가족궁·직업·환경궁·배우자궁) — 辛 편관(金) ↔ 乙 일간(木): "
        "오행으로는 金이 木을 누르는 관계(자른다)"
    ]
    assert "rel_乙辛沖" in ids_c
    # 반례 — 천간충 글자 쌍이 없는 명식에는 천간충 줄이 없다.
    assert ci.natal_stem_clashes(chart_b) == []
    lines_b, ids_b = ci._natal_relations(chart_b)
    assert not any(ln.split(":")[0] in ("갑경충", "을신충", "병임충", "정계충") for ln in lines_b)
    assert not any(i.endswith("沖") and i[4] in "甲乙丙丁戊己庚辛壬癸" for i in ids_b)


def test_natal_stem_clash_matches_brute_force_over_many_charts() -> None:
    hits = 0
    for step in range(60):
        day = date(1970, 1, 5) + timedelta(days=step * 293)
        result = calculate(BirthInput(
            birth_date=day, birth_time=time((step * 5) % 24, 20), birth_place_name="서울",
            gender="female" if step % 2 else "male",
        ))
        assert result.pillars is not None and result.pillars.hour is not None
        stems = [
            str(getattr(result.pillars, n).stem) for n in ("year", "month", "day", "hour")
        ]
        expected = {
            frozenset(pair) for pair in combinations(stems, 2) if frozenset(pair) in STEM_CLASHES
        }
        found = ci.natal_stem_clashes(result)
        assert {frozenset(members) for members, _p, _s in found} == expected
        assert len(found) == len(expected)  # 글자 쌍당 한 건
        for members, palaces, self_index in found:
            assert len(palaces) == len(set(palaces)) >= 2
            day_stem = stems[2]
            assert (self_index is not None) == (day_stem in members)
            if self_index is not None:
                assert members[self_index] == day_stem
        hits += bool(expected)
    assert 10 <= hits < 60  # 있는 명식과 없는 명식을 모두 지났다


def test_layer_flag_off_restores_plain_relation_lines(
    monkeypatch: pytest.MonkeyPatch, chart_a: ManseV2Result,
) -> None:
    on, _ = ci._natal_relations(chart_a)
    assert any("↔" in ln for ln in on) and any(ln.startswith("갑경충") for ln in on)
    monkeypatch.setattr(period_v2_config, "TEN_GOD_ELEMENT_LAYER_ENABLED", False)
    off, ids = ci._natal_relations(chart_a)
    assert not any("↔" in ln for ln in off)
    assert not any(ln.startswith("갑경충") for ln in off) and "rel_甲庚沖" not in ids
    assert [ln.split(" — ")[0] for ln in on if not ln.startswith("갑경충")] == off


# ── 일하는 방식 블록 ──────────────────────────────────────────────────────────


def test_topic_groups_by_domain_and_event() -> None:
    assert T.topic_groups("wealth") == ("재성",)
    assert T.topic_groups("career") == ("관성", "식상")
    assert T.topic_groups("career", "business_start") == ("재성", "식상")
    assert T.topic_groups("education") == ("인성",)
    assert T.topic_groups("general") == ()
    # 관계·건강·이사 질문에는 블록을 내지 않는다(재성·관성이 사람·몸의 뜻으로 읽힌다).
    for domain in ("relationship", "health", "relocation", None):
        assert T.topic_groups(domain) is None


def test_mode_block_states_how_the_topic_group_works_in_this_chart(
    chart_b: ManseV2Result, chart_c: ManseV2Result,
) -> None:
    block_b = T.element_mode_block(chart_b, [], "wealth")
    assert block_b[0] == T.ELEMENT_MODE_HEADER and block_b[-1] == T.ELEMENT_MODE_RULE
    assert len(block_b) == 3
    line = block_b[1]
    # 己 일간의 재성은 水 — 같은 재성이라도 乙 일간(재성 土)과 문장이 다르다.
    assert line.startswith("재성 = 水 · 벌고 관리하는 방식: 돌려서 번다 — ")
    assert "드러난 자리 월지 亥(정재)·일지 亥(정재)" in line
    assert "세력 33%" in line and "구신" in line
    assert "월령: 태어난 달과 같은 기운이라 힘이 가장 셈" in line
    assert "이 기간에 드는 자리" not in line  # 기간을 주지 않았다
    line_c = T.element_mode_block(chart_c, [], "wealth")[1]
    assert line_c.startswith("재성 = 土 · 벌고 관리하는 방식: 모아서 지킨다 — ")
    assert "월령: 태어난 달에 눌리는 쪽이라 힘을 쓰기 어려움" in line_c
    # 생사 낱말로 읽힐 수 있는 한자 이름(死·囚)은 싣지 않는다.
    assert not any(ch in ln for ln in (line, line_c) for ch in "旺相休囚死")


def test_mode_block_never_declares_an_absent_group(chart_b: ManseV2Result) -> None:
    # 己 일간의 관성(木)은 원국에 드러난 글자가 없다 — 기간에도 들지 않으면 줄을 싣지 않는다.
    natal_only = T.element_mode_block(chart_b, [], "career")
    assert [ln.split(" = ")[0] for ln in natal_only[1:-1]] == ["식상"]
    assert not any(ln.startswith("관성 =") for ln in natal_only)
    # 2034 甲寅 — 세운 천간·지지에 관성(木)이 든다. 이때는 원국 상태와 드는 자리를 함께 싣는다.
    arriving = T.element_mode_block(chart_b, [("2034", "")], "career")
    officer = next(ln for ln in arriving if ln.startswith("관성 ="))
    assert officer.startswith(
        "관성 = 木 · 조직과 책임을 다루는 방식: 방향을 잡아 주는 규칙을 세운다"
    )
    assert "원국: 드러난 글자 없음(세력 " in officer
    assert "이 기간에 드는 자리: 세운 2034 천간 甲(정관)·세운 2034 지지 寅(정관)" in officer


def test_mode_block_adds_groups_arriving_by_luck_and_caps_lines(chart_b: ManseV2Result) -> None:
    # 2027 丁未 — 세운 천간 丁(편인)·지지 未(비견), 대운 壬辰(정재·겁재).
    block = T.element_mode_block(chart_b, [("2027", "")], "wealth")
    heads = [ln.split(" = ")[0] for ln in block[1:-1]]
    assert heads[0] == "재성"                       # 주제 군이 먼저
    assert set(heads[1:]) == {"인성", "비겁"}        # 운에서 온 군(세운 → 대운 순)
    assert "세운 2027 천간 丁(편인)" in next(ln for ln in block if ln.startswith("인성 ="))
    assert "대운 2025~2035 천간 壬(정재)" in block[1]
    assert len(block) - 2 <= T.MAX_GROUP_LINES
    # 여러 해를 물으면 세운 층은 통째로 보지 않는다(다섯 군이 모두 실려 표가 되지 않게).
    years = [(str(y), "") for y in range(2027, 2027 + T.MAX_YEARS + 1)]
    wide = T.element_mode_block(chart_b, years, "wealth")
    assert not any("세운 " in ln for ln in wide)
    assert any("대운 " in ln for ln in wide)
    # 종합 질문은 주제 군 없이 운에서 온 군만 싣는다.
    general = T.element_mode_block(chart_b, [("2027", "")], "general")
    assert general and all("이 기간에 드는 자리" in ln for ln in general[1:-1])
    assert T.element_mode_block(chart_b, [], "general") == []


def test_mode_block_is_empty_outside_its_scope(chart_b: ManseV2Result) -> None:
    for domain in ("relationship", "health", "relocation"):
        assert T.element_mode_block(chart_b, [("2027", "")], domain) == []
    # 시주 미상이면 '드러난 글자 없음'을 말할 수 없다 — 블록을 내지 않는다.
    unknown = calculate(_B_UNKNOWN_HOUR)
    assert unknown.pillars is not None and unknown.pillars.hour is None
    assert T.element_mode_block(unknown, [("2027", "")], "wealth") == []
    # 사업 사건이면 주제 군이 재성·식상으로 바뀐다(직업 = 관성·식상).
    biz = T.element_mode_block(chart_b, [], "career", event_key="business_start")
    assert [ln.split(" = ")[0] for ln in biz[1:-1]] == ["재성", "식상"]


# ── 배선 ─────────────────────────────────────────────────────────────────────


def test_chat_carries_mode_block_and_relation_phrase(monkeypatch: pytest.MonkeyPatch) -> None:
    wealth_q = "내년 재물운 어때?"
    res = chat_service.chat(_B, wealth_q, _TODAY, dry_run=True)
    prompt = res.prompt_preview or ""
    assert "[십성의 오행 결 — 이 명식에서 그 십성이 일하는 방식" in prompt
    assert "재성 = 水 · 벌고 관리하는 방식: 돌려서 번다" in prompt
    assert "亥 정재(水) ↔ 巳 정인(火): 돈·현실과 배움·문서·뒷받침 사이" in prompt
    # 반례 — 건강 질문에는 블록이 없다(관계 줄 구절은 명식 머리라 그대로 있다).
    health = chat_service.chat(_B, "내년 건강운은 어때?", _TODAY, dry_run=True)
    assert "[십성의 오행 결" not in (health.prompt_preview or "")
    assert "亥 정재(水) ↔ 巳 정인(火)" in (health.prompt_preview or "")
    # 끄면 둘 다 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "TEN_GOD_ELEMENT_LAYER_ENABLED", False)
    off = chat_service.chat(_B, wealth_q, _TODAY, dry_run=True)
    assert "[십성의 오행 결" not in (off.prompt_preview or "")
    assert "亥 정재(水) ↔" not in (off.prompt_preview or "")
    assert "사해충: 亥·巳 (직업·환경궁·자녀·결과궁)" in (off.prompt_preview or "")  # 줄은 남는다


def test_block_is_wired_to_chat_trailing_and_report() -> None:
    """운에서 온 글자를 다루는 서술층은 채팅 말미와 리포트 두 곳에 같이 배선한다."""
    assert "element_mode_block(" in inspect.getsource(chat_service)
    lecture = inspect.getsource(report_service._ReportData.lecture_block)
    assert 'self.element_mode_lines(_labels, "wealth")' in lecture
    assert '_labels, "career",' in lecture
    source = inspect.getsource(report_service)
    assert "data.element_mode_lines([], spec.topic)" in source   # 성향 섹션의 원국 줄
    # 학업 주제는 섹션 도메인이 없어 lecture_block 을 타지 않는다 — 기간 섹션에서 따로 싣는다.
    assert 'data.element_mode_lines(_role_labels, "education")' in source
    # 총운은 주제가 없어 섹션 → 군 표로 싣는다.
    assert report_service._ELEMENT_MODE_FULL_SECTION_GROUPS == {"F-06c": ("관성", "식상", "재성")}
    assert "chain_note_legend(_patterns)" in source               # 구조 패턴 블록의 읽는 법


def test_report_lecture_block_carries_mode_lines_for_wealth_and_career() -> None:
    from types import SimpleNamespace

    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    def _data(topic: str):
        spec = ReportSpec(
            product_code="RPT_FOCUS",
            subjects=[SubjectRef(kind=SubjectKind.SELF, label="회원")],
            topic=topic, period=ReportPeriod(start="2026-12", end="2031-12"),
        )
        return report_service._ReportData(_B, spec, _TODAY)

    def _cand(event_key: str, period: str):
        return SimpleNamespace(event_key=event_key, period=period, score=70)

    wealth = "\n".join(_data("wealth").lecture_block("wealth", [_cand("wealth_change", "2027")]))
    assert "재성 = 水 · 벌고 관리하는 방식: 돌려서 번다" in wealth
    assert "세운 2027 천간 丁(편인)" in wealth
    career = _data("career")
    job = "\n".join(career.lecture_block("career", [_cand("job_gain", "2034")]))
    assert "관성 = 木 · 조직과 책임을 다루는 방식" in job and "식상 = 金" in job
    # 사업 후보만 실린 섹션이면 주제 군이 재성·식상이다.
    biz = "\n".join(career.lecture_block("career", [_cand("business_start", "2028")]))
    assert "재성 = 水 · 벌고 관리하는 방식" in biz and "관성 = 木" not in biz
    # 반례 — 관계 섹션에는 싣지 않는다.
    rel = "\n".join(_data("relationship").lecture_block(
        "relationship", [_cand("marriage_signal", "2027")],
    ))
    assert "[십성의 오행 결" not in rel
    # 원국 줄만(기간 없음).
    natal = career.element_mode_lines([], "career")
    assert natal and not any("이 기간에 드는 자리" in ln for ln in natal)


def test_education_theme_period_sections_carry_mode_block() -> None:
    """학업 테마의 기간 섹션 — 채팅 학업 질문과 같은 블록이 실린다(배선 점검에서 누락 발견)."""
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    def _bodies(topic: str) -> dict[str, str]:
        spec = ReportSpec(
            product_code="RPT_FOCUS",
            subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
            topic=topic, period=ReportPeriod(start="2026-12-01", end="2031-12-31"),
        )
        return {
            c.section_id: c.body_prompt
            for c in report_service.plan_report(_B, spec, _TODAY)
        }

    head = "[십성의 오행 결 — 이 명식에서 그 십성이 일하는 방식"
    edu = _bodies("education")
    hit = {sid for sid, body in edu.items() if head in body}
    assert {"C-02", "C-03", "C-04"} <= hit
    assert "인성 = 火 · 배우고 받아들이는 방식: 감으로 먼저 알아듣는다" in edu["C-03"]
    assert all(body.count(head) <= 1 for body in edu.values())  # 한 섹션에 두 번 실리지 않는다
    # 반례 — 건강 주제는 같은 목차(C-xx)를 쓰지만 대상 밖이라 어느 섹션에도 없다.
    assert not any(head in body for body in _bodies("health").values())


def test_mode_block_accepts_explicit_groups(chart_c: ManseV2Result) -> None:
    """한 섹션이 두 주제를 다룰 때 군을 직접 정한다 — 도메인 표를 보지 않는다."""
    block = T.element_mode_block(chart_c, [], None, groups=("관성", "식상", "재성"))
    assert [ln.split(" = ")[0] for ln in block[1:-1]] == ["관성", "식상", "재성"]
    assert block.count(T.ELEMENT_MODE_HEADER) == 1 and block.count(T.ELEMENT_MODE_RULE) == 1
    # 반례 — 군을 주지 않고 도메인도 없으면 블록이 없고, 모르는 군 이름이 섞여도 없다.
    assert T.element_mode_block(chart_c, [], None) == []
    assert T.element_mode_block(chart_c, [], None, groups=("관성", "배우자")) == []


def test_full_report_carries_mode_block_only_in_aptitude_section() -> None:
    """총운 — F-06c(적성·일하는 방식·재물 그릇)에만 관성·식상·재성 원국 줄이 한 블록으로 실린다."""
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code="RPT_FULL",
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        period=ReportPeriod(start="2026-12-01", end="2031-12-31"),
    )
    bodies = {
        c.section_id: c.body_prompt for c in report_service.plan_report(_C, spec, _TODAY)
    }
    head = "[십성의 오행 결 — 이 명식에서 그 십성이 일하는 방식"
    assert [sid for sid, body in bodies.items() if head in body] == ["F-06c"]
    body = bodies["F-06c"]
    assert body.count(head) == 1
    assert "관성 = 金 · 조직과 책임을 다루는 방식: 기준대로 가린다" in body
    assert "식상 = 火 · 만들어 내놓는 방식: 말하고 보여 주는 일로 내놓는다" in body
    assert "재성 = 土 · 벌고 관리하는 방식: 모아서 지킨다" in body
    assert "이 기간에 드는 자리" not in body  # 원국 전용 섹션 — 운에서 온 글자는 싣지 않는다
