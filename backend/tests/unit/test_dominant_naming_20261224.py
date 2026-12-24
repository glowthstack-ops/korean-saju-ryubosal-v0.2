"""전왕 신호 이름·성패 라벨 교정(2026-12-24 데굴님 승인).

1. 전왕 신호의 이름은 일간 기준으로 가른다. 일간 오행이 압도 오행과 같으면 일행득기 이름
   (윤하격·염상격 …), 인성이 압도하면 종강격이다. 癸 일간에 金이 압도한 명식을 '종혁격'이라
   부르던 결함의 교정이다. 문턱·신뢰도·용신·점수는 그대로다.
   반례: 식상·재성·관살이 60%를 넘으면서 신강인 명식은 전왕 신호를 내지 않는다. 용신 쪽
   전왕 검출도 같은 전제를 써서 '가전왕' 후보·경고가 붙지 않는다(최종 용신 불변).
2. 운의 특수격 역행 판정은 신호가 싣는 압도 오행을 읽는다 — 종강격도 종전과 같은 운(압도
   오행을 극하는 운)에서 역행이다. 반례: 압도 오행을 극하지 않는 운은 역행이 아니다.
3. 구조 배합은 종강격 항목(JONGGANG_GYEOK)으로 나가고 종혁격 항목은 붙지 않는다.
4. 특수격으로 치환된 명식의 프롬프트 격국 줄은 성패 라벨이 무엇을 잰 값인지 밝힌다
   ("정격 ○○격 기준: …"). 반례: 치환되지 않은 명식의 줄은 종전 그대로다.

명식은 모두 1950~2009년 전 날짜 전수 계산에서 고른 합성 사례다(실제 인물 아님).
"""

from __future__ import annotations

import pytest
from saju_manse_analysis.strength.dominant_check import dominant_kind
from saju_manse_analysis.structure.luck_structure_flags import resolve_luck_structure_flags

from saju_api.services.manse_service import calculate
from saju_engines.context_reducer import build_birth_summary
from saju_engines.event_scoring import favorability_map
from saju_engines.structure_patterns import detect_structure_patterns
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.enums import Element
from saju_shared_types.manse_result import ManseV2Result


def _chart(birth_date: str, birth_time: str, ganji: list[str]) -> ManseV2Result:
    """날짜·시각으로 명식을 만들고 네 기둥이 기대와 같은지 확인한다."""
    result = calculate(BirthInput(
        calendar_type="solar", birth_date=birth_date, birth_time=birth_time,
        birth_place_name="서울", gender="male",
    ))
    assert result.pillars is not None and result.pillars.hour is not None
    p = result.pillars
    assert [p.year.ganji, p.month.ganji, p.day.ganji, p.hour.ganji] == ganji
    return result


@pytest.fixture(scope="module")
def yunha() -> ManseV2Result:
    """壬 일간에 水가 압도 — 일행득기(윤하격)."""
    return _chart("1953-01-01", "00:50", ["壬辰", "壬子", "壬子", "庚子"])


@pytest.fixture(scope="module")
def jonggang() -> ManseV2Result:
    """癸 일간에 金(인성)이 압도 — 종강격."""
    return _chart("1950-10-05", "18:30", ["庚寅", "乙酉", "癸酉", "辛酉"])


@pytest.fixture(scope="module")
def yeomsang() -> ManseV2Result:
    """丁 일간에 火가 압도 — 일행득기(염상격). 재성·관살 글자와 충이 없는 명식."""
    return _chart("1966-06-27", "12:30", ["丙午", "甲午", "丁巳", "丙午"])


def test_dominant_kind_reads_day_master_relation() -> None:
    """같은 오행 = peer, 일간을 생하는 오행 = resource, 그 밖(식상·재성·관살) = None."""
    assert dominant_kind(Element("水"), Element("水")) == "peer"
    assert dominant_kind(Element("水"), Element("金")) == "resource"
    assert dominant_kind(Element("金"), Element("水")) is None  # 식상
    assert dominant_kind(Element("土"), Element("水")) is None  # 재성
    assert dominant_kind(Element("土"), Element("木")) is None  # 관살


def test_peer_dominant_keeps_one_element_name(yunha: ManseV2Result) -> None:
    """일간 오행 = 압도 오행이면 이름·치환·용신이 종전과 같다."""
    geok = yunha.geokguk
    assert geok is not None and geok.special_pattern is not None
    sp = geok.special_pattern
    assert (sp["name"], sp["type"], sp["override"]) == ("윤하격", "dominant", True)
    assert (sp["dominant_element"], sp["dominant_kind"]) == ("水", "peer")
    assert geok.main_structure == "윤하격"
    assert yunha.yongsin_analysis is not None
    assert yunha.yongsin_analysis.final["yongsin"] == "水"
    labels = [m.label for m in yunha.yongsin_analysis.candidate_models
              if m.model_type == "dominant_one_element"]
    assert labels == ["전왕/일행득기형"]


def test_resource_dominant_is_named_jonggang(jonggang: ManseV2Result) -> None:
    """인성이 압도하면 종강격 — 문턱·용신은 그대로이고 이름과 모델 라벨만 다르다."""
    geok = jonggang.geokguk
    assert geok is not None and geok.special_pattern is not None
    sp = geok.special_pattern
    assert (sp["name"], sp["type"], sp["override"]) == ("종강격", "dominant", True)
    assert (sp["dominant_element"], sp["dominant_kind"]) == ("金", "resource")
    assert "인성 金" in sp["reason"] and "종강" in sp["reason"]
    assert geok.main_structure == "종강격" and geok.formation_level == "특수격"
    assert jonggang.yongsin_analysis is not None
    final = jonggang.yongsin_analysis.final
    assert (final["yongsin"], final["selected_model"]) == ("金", "dominant_one_element")
    labels = [m.label for m in jonggang.yongsin_analysis.candidate_models
              if m.model_type == "dominant_one_element"]
    assert labels == ["종강(從强)형"]


def test_non_day_master_side_dominance_emits_no_signal() -> None:
    """辛 일간에 水(식상)가 68%이고 신강인 명식 — 전왕도 종강도 아니므로 전왕 신호가 없다."""
    result = _chart("1952-12-21", "02:30", ["壬辰", "壬子", "辛丑", "己丑"])
    assert result.geokguk is not None
    sp = result.geokguk.special_pattern
    assert sp is None or sp.get("type") != "dominant"
    assert result.geokguk.main_structure not in ("윤하격", "종강격")
    # 용신 쪽도 같은 전제 — '가전왕' 후보와 경고가 붙지 않는다(최종 용신은 종전과 같은 조후 火).
    ys = result.yongsin_analysis
    assert ys is not None
    assert all(m.model_type != "dominant_one_element" for m in ys.candidate_models)
    assert not any("가전왕" in w for w in ys.warnings)
    assert (ys.final["yongsin"], ys.final["selected_model"]) == ("火", "johu")


def test_jonggang_breach_uses_dominant_element(jonggang: ManseV2Result) -> None:
    """종강격은 압도 오행(金)을 극하는 火 운에서 역행이다 — 이름표에 없는 격도 종전과 같다."""
    assert jonggang.pillars is not None and jonggang.geokguk is not None
    fav = favorability_map(jonggang)
    sp = jonggang.geokguk.special_pattern
    fire = resolve_luck_structure_flags(
        jonggang.pillars, fav, luck_stem="丙", luck_branch="午", special_pattern=sp)
    assert "종강격 역행" in fire.special_breach
    assert "압도하는 인성 金을 극하는 火" in fire.special_breach
    # 반례: 金을 극하지 않는 운(土·水)은 역행이 아니다.
    for stem, branch in (("戊", "辰"), ("壬", "子")):
        other = resolve_luck_structure_flags(
            jonggang.pillars, fav, luck_stem=stem, luck_branch=branch, special_pattern=sp)
        assert other.special_breach == ""


def test_peer_breach_text_is_unchanged(yunha: ManseV2Result) -> None:
    """일행득기 역행 문구는 종전 그대로다(윤하격 — 水를 극하는 土 운)."""
    assert yunha.pillars is not None and yunha.geokguk is not None
    earth = resolve_luck_structure_flags(
        yunha.pillars, favorability_map(yunha), luck_stem="戊", luck_branch="戌",
        special_pattern=yunha.geokguk.special_pattern)
    assert earth.special_breach == "윤하격 역행(전왕 水을 극하는 土 유입)"


def test_structure_pattern_follows_the_name(yunha: ManseV2Result, jonggang: ManseV2Result) -> None:
    """구조 배합 줄은 격 이름을 따른다 — 종강격 명식에 종혁격 항목이 붙지 않는다."""
    jg_ids = {p.pattern_id for p in detect_structure_patterns(jonggang)}
    assert "JONGGANG_GYEOK" in jg_ids and "JONGHYEOK_GYEOK" not in jg_ids
    yh_ids = {p.pattern_id for p in detect_structure_patterns(yunha)}
    assert "YUNHA_GYEOK" in yh_ids and "JONGGANG_GYEOK" not in yh_ids


def test_prompt_geokguk_line_states_what_was_graded(
    yeomsang: ManseV2Result, jonggang: ManseV2Result,
) -> None:
    """치환 명식의 성패 라벨은 밀려난 정격 후보를 잰 값임을 밝힌다."""
    assert yeomsang.geokguk is not None and yeomsang.geokguk.evaluation is not None
    label = yeomsang.geokguk.evaluation.success_failure_label
    jeong = yeomsang.geokguk.special_pattern["jeonggyeok"]  # type: ignore[index]
    assert build_birth_summary(yeomsang).geokguk == f"염상격 · 특수격 · 정격 {jeong} 기준: {label}"
    assert build_birth_summary(jonggang).geokguk.startswith("종강격 · 특수격 · 정격 ")


def test_prompt_geokguk_line_unchanged_without_override() -> None:
    """반례: 치환되지 않은 명식(전왕 신호만 있거나 없음)의 줄에는 기준 표기가 붙지 않는다."""
    result = _chart("1952-12-21", "02:30", ["壬辰", "壬子", "辛丑", "己丑"])
    assert result.geokguk is not None and result.geokguk.evaluation is not None
    line = build_birth_summary(result).geokguk
    assert "기준:" not in line
    assert line.endswith(result.geokguk.evaluation.success_failure_label)
