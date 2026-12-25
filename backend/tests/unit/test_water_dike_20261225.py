"""제방(制方) 층(2026-12-25) — 넘치는 물(水)을 막는 흙은 글자마다 둑 구실이 다르다.

戊(천간)·戌 = 둑, 未 = 약한 흙둑, 辰·丑 = 물을 품어 제방이 어렵다(己 는 등급 없음). 水 세력이 큰
원국에 흙 글자마다 한 줄을 싣고, 두 글자 관계 줄의 '土가 水를 누르는 관계' 구절에 그 흙 글자의
구실을 적는다. 구조 패턴 성립 조건·용신 판정은 그대로다(서술 전용).

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

import copy
import inspect
import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config, structure_patterns
from saju_engines import ten_god_element as T
from saju_engines import water_dike as W
from saju_engines.dictionaries import WaterDikeTextFile, _lint_water_dike_text
from saju_engines.structure_patterns import detect_structure_patterns
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.manse_result import ManseV2Result

_DICT = (
    Path(__file__).resolve().parents[2]
    / "dictionaries" / "interpretations" / "water_dike_text.json"
)
_TODAY = date(2026, 12, 25)
_HEAD = "[제방 — 넘치는 물(水)을 막는 흙: 이 명식은 水 세력이 크다("


def _birth(d: date, t: time | None, gender: str = "female") -> BirthInput:
    return BirthInput(birth_date=d, birth_time=t, birth_place_name="서울", gender=gender)


# 辛亥 庚子 辛卯 戊子 — 水 38%·과다, 시간 戊(둑). 무토제수가 서는 명식.
_MU = _birth(date(1972, 1, 1), time(0, 30))
# 辛亥 辛丑 己亥 癸酉 — 水 38%(과다 판정 아님·30% 이상), 흙은 월지 丑(물을 품은 흙)과 일간 己
# (등급 없음).
_CHUK = _birth(date(1972, 1, 9), time(19, 30))
# 壬子 壬寅 甲戌 乙亥 — 水 50%·과다, 흙은 일지 戌 하나. 戊가 없어 무토제수는 서지 않는다.
_SUL = _birth(date(1972, 2, 13), time(23, 30))
# 丙寅 甲午 丁未 庚戌 — 未·戌 이 있지만 水 세력이 크지 않다(반례).
_DRY = _birth(date(1986, 7, 2), time(21, 30), "male")
# 庚申 丁亥 己亥 (시주 미상) — 세 기둥만으로는 水 33%·과다로 읽히지만 세력 판정이 미확정이다.
_UNKNOWN_HOUR = _birth(date(1980, 11, 22), None, "male")


def _raw() -> dict:
    data: dict = json.loads(_DICT.read_text("utf-8"))
    return data


@pytest.fixture(scope="module")
def chart_mu() -> ManseV2Result:
    return calculate(_MU)


@pytest.fixture(scope="module")
def chart_chuk() -> ManseV2Result:
    return calculate(_CHUK)


@pytest.fixture(scope="module")
def chart_sul() -> ManseV2Result:
    return calculate(_SUL)


@pytest.fixture(scope="module")
def chart_dry() -> ManseV2Result:
    return calculate(_DRY)


# ── 사전 ──────────────────────────────────────────────────────────────────────


def test_dictionary_passes_lint_and_fixes_grades() -> None:
    file = WaterDikeTextFile.model_validate(_raw())
    assert _lint_water_dike_text(file) == []
    assert {it.glyph: (it.position, it.grade) for it in file.items} == {
        "戊": ("stem", "strong"), "戌": ("branch", "strong"), "未": ("branch", "partial"),
        "辰": ("branch", "none"), "丑": ("branch", "none"),
    }


@pytest.mark.parametrize(
    ("index", "field", "value", "needle"),
    [
        # 물을 품은 흙을 둑으로 올리지 않는다 · 未 는 戊 만큼 강한 제방이 아니다.
        (3, "grade", "strong", "辰 의 자리·등급은 branch·none"),
        (2, "grade", "strong", "未 의 자리·등급은 branch·partial"),
        (4, "glyph", "辰", "5종(戊·戌·未·辰·丑)을 한 번씩"),
        (0, "text", "넘치는 물의 범람을 반드시 막아 내는 제방이 된다.", "단정 어휘 '반드시'"),
    ],
)
def test_lint_rejects_regraded_glyphs_and_assertive_words(
    index: int, field: str, value: str, needle: str,
) -> None:
    raw = copy.deepcopy(_raw())
    raw["items"][index][field] = value
    errors = _lint_water_dike_text(WaterDikeTextFile.model_validate(raw))
    assert any(needle in e for e in errors), errors


def test_header_needs_water_slot() -> None:
    raw = copy.deepcopy(_raw())
    raw["header"] = raw["header"].replace("{water}", "水")
    errors = _lint_water_dike_text(WaterDikeTextFile.model_validate(raw))
    assert any("{water}" in e for e in errors)


def test_dictionary_has_no_grade_for_gi() -> None:
    """己 는 제공 정리에 없어 등급을 두지 않는다 — 스키마가 글자 자체를 받지 않는다."""
    raw = copy.deepcopy(_raw())
    raw["items"][4]["glyph"] = "己"
    with pytest.raises(ValueError, match="glyph"):
        WaterDikeTextFile.model_validate(raw)


# ── 판정 ──────────────────────────────────────────────────────────────────────


def test_water_threshold_matches_structure_patterns() -> None:
    """'水 세력이 크다'는 구조 패턴과 같은 기준이다 — 옮겨 적은 값이 어긋나지 않게 지킨다."""
    assert W.WATER_THICK_VIS == structure_patterns._THICK_VIS


def test_water_strength_label_uses_excess_or_thick_share(
    chart_mu: ManseV2Result, chart_chuk: ManseV2Result, chart_dry: ManseV2Result,
) -> None:
    assert W.water_strength_label(chart_mu) == "水 38%·과다 판정"
    # 과다 판정은 아니어도 표면 세력이 30% 이상이면 크다.
    assert chart_chuk.force_analysis is not None
    assert "水" not in chart_chuk.force_analysis.five_elements.excessive_elements
    assert W.water_strength_label(chart_chuk) == "水 38%"
    assert W.water_strength_label(chart_dry) is None


def test_block_grades_each_earth_glyph(
    chart_mu: ManseV2Result, chart_chuk: ManseV2Result, chart_sul: ManseV2Result,
) -> None:
    raw = _raw()
    mu = W.dike_block(chart_mu)
    assert mu[0] == raw["header"].replace("{water}", "水 38%·과다 판정") and mu[-1] == raw["rule"]
    assert mu[1:-1] == ["- 시간 戊(큰 산·둑): 넘치는 물의 범람을 막고 흐름을 다스리는 제방이 된다."]
    # 戌 은 戊 가 없어도 둑이다 — 무토제수가 서지 않는 명식에도 줄이 실린다.
    assert "MUTO_JESU" not in {p.pattern_id for p in detect_structure_patterns(chart_sul)}
    assert W.dike_block(chart_sul)[1:-1] == [
        "- 일지 戌(불기운을 품은 마르고 단단한 흙): 물을 막고 빨아들여 다스리는 견고한 둑이 된다.",
    ]
    # 丑 은 물을 품어 제방이 어렵다. 일간 己 는 등급이 없어 줄이 없다.
    chuk = W.dike_block(chart_chuk)
    assert chuk[1:-1] == [
        "- 월지 丑(물을 품은 흙): 제방이 되기 어렵다. 불기운을 고르게 하고 물을 보탠다.",
    ]
    assert chart_chuk.pillars is not None and str(chart_chuk.pillars.day.stem) == "己"
    assert not any("己" in ln for ln in chuk[1:-1])


def test_block_is_empty_without_strong_water_or_known_hour(chart_dry: ManseV2Result) -> None:
    # 未·戌 이 있어도 水 세력이 크지 않으면 블록이 없다(글자는 읽힌다).
    assert [(g.glyph, g.grade) for g in W.dike_glyphs(chart_dry)] == [
        ("未", "partial"), ("戌", "strong"),
    ]
    assert W.dike_block(chart_dry) == []
    # 시주 미상 — 세 기둥만으로 水 가 크게 읽혀도 세력 판정이 미확정이라 블록이 없다.
    unknown = calculate(_UNKNOWN_HOUR)
    assert W.water_strength_label(unknown) is not None
    assert W.dike_block(unknown) == []


def test_layer_does_not_change_pattern_detection(
    chart_mu: ManseV2Result, chart_sul: ManseV2Result, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """구조 패턴 성립 조건은 그대로다 — 플래그를 꺼도 감지 결과가 같다."""
    on = [[p.pattern_id for p in detect_structure_patterns(c)] for c in (chart_mu, chart_sul)]
    assert "MUTO_JESU" in on[0]
    monkeypatch.setattr(period_v2_config, "WATER_DIKE_LAYER_ENABLED", False)
    off = [[p.pattern_id for p in detect_structure_patterns(c)] for c in (chart_mu, chart_sul)]
    assert on == off
    assert W.dike_block(chart_mu) == []


# ── 관계 줄 구절 ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("day_master", "members", "verb"),
    [
        ("丙", ("戊", "癸"), "둑으로 막는다"),
        ("甲", ("戌", "亥"), "단단한 둑으로 막는다"),
        ("甲", ("子", "未"), "흙둑으로 얼마간 막는다"),   # 水 글자가 앞에 와도 흙 글자를 찾는다
        ("甲", ("丑", "子"), "물을 품어 막지 못한다"),
        ("甲", ("辰", "子"), "물을 품어 막지 못한다"),
        ("甲", ("己", "癸"), "가둔다"),                 # 己 는 등급이 없어 종전 낱말 그대로
    ],
)
def test_relation_phrase_names_the_earth_glyph_role(
    day_master: str, members: tuple[str, str], verb: str,
) -> None:
    phrase = T.relation_pair_phrase(day_master, members)
    assert phrase.endswith(f"오행으로는 土가 水를 누르는 관계({verb})")


def test_relation_phrase_other_pairs_and_flag_off(monkeypatch: pytest.MonkeyPatch) -> None:
    # 土·水 가 아닌 쌍은 그대로다 — 戌 이 끼어도 土→水 가 아니면 둑 낱말을 쓰지 않는다.
    assert "둑" not in T.relation_pair_phrase("甲", ("戌", "卯"))
    assert "막" not in T.relation_pair_phrase("甲", ("亥", "巳"))
    monkeypatch.setattr(period_v2_config, "WATER_DIKE_LAYER_ENABLED", False)
    assert W.pair_verb("丑") is None
    assert T.relation_pair_phrase("甲", ("丑", "子")).endswith("土가 水를 누르는 관계(가둔다)")


# ── 배선 ──────────────────────────────────────────────────────────────────────


def test_chat_carries_block_beside_structure_patterns(monkeypatch: pytest.MonkeyPatch) -> None:
    question = "저는 어떤 사람이에요?"
    prompt = chat_service.chat(_SUL, question, _TODAY, dry_run=True).prompt_preview or ""
    assert "[구조 패턴" in prompt
    assert prompt.count(_HEAD) == 1
    assert "- 일지 戌(불기운을 품은 마르고 단단한 흙):" in prompt
    # 반례 — 水 세력이 크지 않은 명식에는 없다.
    dry = chat_service.chat(_DRY, question, _TODAY, dry_run=True).prompt_preview or ""
    assert _HEAD not in dry
    # 끄면 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "WATER_DIKE_LAYER_ENABLED", False)
    off = chat_service.chat(_SUL, question, _TODAY, dry_run=True).prompt_preview or ""
    assert _HEAD not in off


def test_block_is_wired_to_chat_trailing_and_report_pattern_block() -> None:
    chat_src = inspect.getsource(chat_service)
    assert "if result is not None and payload.detected_patterns:" in chat_src
    assert "dike_block(result)" in chat_src
    assert "_dike = data.water_dike_lines()" in inspect.getsource(report_service)


def test_report_carries_block_only_with_structure_pattern_block() -> None:
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    def _bodies(birth: BirthInput) -> dict[str, str]:
        spec = ReportSpec(
            product_code="RPT_FOCUS",
            subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
            topic="career", period=ReportPeriod(start="2026-12-01", end="2031-12-31"),
        )
        return {
            c.section_id: c.body_prompt
            for c in report_service.plan_report(birth, spec, _TODAY)
        }

    bodies = _bodies(_SUL)
    hit = [sid for sid, body in bodies.items() if _HEAD in body]
    assert hit
    for sid in hit:
        assert "[구조 패턴 — 의미 설명 태그" in bodies[sid]  # 구조 패턴 블록이 실린 섹션에만
        assert bodies[sid].count(_HEAD) == 1
    # 반례 — 水 세력이 크지 않은 명식의 리포트에는 어느 섹션에도 없다.
    assert not any(_HEAD in body for body in _bodies(_DRY).values())
