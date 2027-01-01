"""용신·관성 고전 대조 반영분(2026-12-30 데굴님 승인) — 서술 표지 2종 + 용신 검증 경쟁 후보.

SSOT: doc/v2_2/YONGSIN_OFFICER_LITERATURE_20261230.md.

- 살인상생 표지 `strong_dm_seal`: 신강·인성 강 원국에서 작동하는 살인상생에만 붙는다
  (《子平眞詮》 "身强印旺，透煞孤貧"). 성립·점수는 그대로다.
- 운 요약 꼬리: '강한 용신운' 요약과 군겁쟁재 발동·강화가 한 기간에 함께 설 때만 붙는다.
- 관성 미투출 경쟁 후보: 비겁 과다 분기인데 관성이 천간·지지 본기에 없으면 식상 설기 모델을
  집계 밖에 함께 올린다(final 불변 — 용신 검증이 가른다).

반례가 있는 단언만 둔다. 명식은 모두 임의 날짜다(실제 인물 아님).
"""

from __future__ import annotations

from saju_manse_analysis.yongsin.candidates import _officer_exposed

from saju_api.services.manse_service import calculate
from saju_engines.dictionaries import lint_dictionaries
from saju_engines.pattern_conditions import (
    MIN_CONTROLLED,
    STRONG_DM_SEAL_BASIS_NOTE,
    dm_overfed_by_seal,
)
from saju_engines.pattern_transit import (
    CONTESTED_WEALTH_SUMMARY_NOTE,
    contested_wealth_summary_note,
    load_pattern_transit_text,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.constants import STEM_ELEMENT, group_elements
from saju_shared_types.enums import Stem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.structure_patterns import PatternState

_DICTS = __import__("pathlib").Path(__file__).resolve().parents[2] / "dictionaries"
_SEAL_FLAG_TEXT = "살의 힘이 인성을 거쳐"


def _chart(d: str, t: str, g: str) -> ManseV2Result:
    return calculate(BirthInput(
        birth_date=d, birth_time=t, birth_place_name="서울", gender=g,
        reference_date="2026-12-30",
    ))


def _year_lines(r: ManseV2Result, year: str) -> tuple[str, list[str]]:
    """그 해 세운의 (운 요약, 구조 변화 줄)."""
    assert r.luck_cycles is not None
    for d in r.luck_cycles.daewoon_table:
        for s in d.sewoon:
            if s.label == year:
                return s.luck_summary, list(s.pattern_changes)
    raise AssertionError(f"{year} 세운 없음")


def _state(pid: str, status: str, *, operating: bool = True) -> PatternState:
    return PatternState(
        pattern_id=pid, name_ko=pid, transit_type="T3", natal_established=True,
        operating=operating, status_vs_natal=status, status_vs_parent=status,
        strength_natal=0.5, strength_operating=0.5,
    )


# ── 살인상생 표지 ────────────────────────────────────────────────────────────


def test_seal_flag_condition_is_strong_band_and_heavy_resource_only() -> None:
    assert dm_overfed_by_seal("SAL_IN_SANGSAENG", "신강", MIN_CONTROLLED)
    assert dm_overfed_by_seal("SAL_IN_SANGSAENG", "태신강", 35.0)
    # 반례: 인성이 가벼우면(身重印輕) 살이 인성을 돕는 자리라 표지가 없다.
    assert not dm_overfed_by_seal("SAL_IN_SANGSAENG", "신강", MIN_CONTROLLED - 0.1)
    # 반례: 신약·중화는 살인상생이 제 구실을 하는 자리다.
    for band in ("태신약", "신약", "중화신약", "중화", "중화신강"):
        assert not dm_overfed_by_seal("SAL_IN_SANGSAENG", band, 40.0)
    # 반례: 정관은 대상이 아니다(子平眞詮 論印綬 "身旺印强，不愁太過").
    assert not dm_overfed_by_seal("GWAN_IN_SANGSAENG", "태신강", 40.0)


def test_seal_flag_text_on_strong_chart_and_absent_on_frail_chart() -> None:
    # 신강 명식(합성) — 2017년 세운에서 살인상생이 발동하고 표지 문구가 붙는다.
    # (2027-01-01 층별 무게로 세운 기둥이 가벼워져, 종전 예시 명식은 세운 발동이 서지 않는다.
    #  같은 날 운 글자가 원국 글자를 묶는 양에도 층 배수가 들어가 발동 해가 2014 → 2017 이 됐다.)
    strong = _chart("1985-04-22", "09:30", "male")
    assert strong.force_analysis is not None
    assert strong.force_analysis.strength.band == "신강"
    _, lines = _year_lines(strong, "2017")
    seal = [ln for ln in lines if "살인상생" in ln]
    assert seal and seal[0].startswith("[발동]") and _SEAL_FLAG_TEXT in seal[0]
    # 반례: 태신약 명식의 살인상생 발동에는 붙지 않는다.
    frail = _chart("1974-07-11", "04:30", "female")
    assert frail.force_analysis is not None
    assert frail.force_analysis.strength.band == "태신약"
    _, lines = _year_lines(frail, "2049")
    seal = [ln for ln in lines if "살인상생" in ln]
    assert seal and seal[0].startswith("[발동]") and _SEAL_FLAG_TEXT not in seal[0]


def test_seal_flag_text_is_in_dictionary_and_lint_passes() -> None:
    text = load_pattern_transit_text()
    assert _SEAL_FLAG_TEXT in text["flag_text"]["strong_dm_seal"]
    assert _SEAL_FLAG_TEXT in STRONG_DM_SEAL_BASIS_NOTE
    assert lint_dictionaries(_DICTS) == []


# ── 운 요약 꼬리 ─────────────────────────────────────────────────────────────


def test_contested_note_needs_strong_yongsin_label_and_active_gungeop() -> None:
    hit = [_state("GUNGEOP_JAENGJAE", "strengthened")]
    assert contested_wealth_summary_note(hit, "pure_yongsin_luck") == CONTESTED_WEALTH_SUMMARY_NOTE
    assert contested_wealth_summary_note(
        [_state("GUNGEOP_JAENGJAE", "new")], "pure_yongsin_luck",
    ) == CONTESTED_WEALTH_SUMMARY_NOTE
    # 반례: 다른 라벨의 요약은 이미 부담을 함께 적는다.
    for code in ("mixed_yongsin_surface", "mixed_gisin_surface", "partial_yongsin",
                 "pure_gisin_luck", "neutral_luck"):
        assert contested_wealth_summary_note(hit, code) == ""
    # 반례: 군겁쟁재가 풀리거나 그대로이거나 작동하지 않으면 붙지 않는다.
    for status in ("resolved", "weakened", "unchanged"):
        assert contested_wealth_summary_note(
            [_state("GUNGEOP_JAENGJAE", status)], "pure_yongsin_luck",
        ) == ""
    assert contested_wealth_summary_note(
        [_state("GUNGEOP_JAENGJAE", "strengthened", operating=False)], "pure_yongsin_luck",
    ) == ""
    # 반례: 다른 구조의 강화는 대상이 아니다.
    assert contested_wealth_summary_note(
        [_state("TODA_GEUMMAE", "strengthened")], "pure_yongsin_luck",
    ) == ""


def test_contested_note_appended_once_to_year_summary() -> None:
    r = _chart("1985-11-20", "18:30", "female")
    summary, lines = _year_lines(r, "2074")
    assert any("군겁쟁재" in ln and ln.startswith("[발동]") for ln in lines)
    assert summary.startswith("천간·지지가 모두 용신")
    assert summary.count(CONTESTED_WEALTH_SUMMARY_NOTE) == 1
    # 반례: 같은 '강한 용신운'이어도 군겁쟁재가 서지 않는 해에는 붙지 않는다.
    other = _chart("1974-07-11", "04:30", "female")
    summary, lines = _year_lines(other, "1992")
    assert summary.startswith("천간·지지가 모두 용신")
    assert not any("군겁쟁재" in ln for ln in lines)
    assert CONTESTED_WEALTH_SUMMARY_NOTE not in summary


# ── 관성 미투출 경쟁 후보 ────────────────────────────────────────────────────


def test_hidden_officer_adds_competing_model_without_changing_final() -> None:
    r = _chart("1977-11-06", "12:30", "female")
    assert r.pillars is not None and r.yongsin_analysis is not None
    g = group_elements(STEM_ELEMENT[Stem(r.pillars.day.stem)])
    assert not _officer_exposed(r.pillars, g)
    ya = r.yongsin_analysis
    by_type = {m.model_type: m for m in ya.candidate_models}
    assert "officer_controls_peer" in by_type
    rival = by_type["eokbu_normal"]
    assert "관성 미투출" in rival.label and not rival.is_auxiliary
    assert rival.yongsin == str(g["output"]) and rival.hansin == str(g["officer"])
    # 집계 밖 병기 — 최종 용신·채택 모델은 그대로 관성 제겁이다.
    assert ya.final["yongsin"] == str(g["officer"])
    assert ya.final["selected_model"] != "eokbu_normal"
    assert any("관성이 천간·지지 본기에 없음" in w for w in ya.warnings)
    # 용신 검증 문항이 두 모델을 함께 판별 대상으로 삼는다.
    assert r.calibration is not None
    targets = {t for q in r.calibration.questions for t in (q.target_models or [])}
    assert {"officer_controls_peer", "eokbu_normal"} <= targets


def test_exposed_officer_keeps_single_model() -> None:
    # 반례: 관성이 드러난 비겁 과다 명식에는 경쟁 후보를 올리지 않는다.
    r = _chart("1991-09-08", "13:30", "female")
    assert r.pillars is not None and r.yongsin_analysis is not None
    g = group_elements(STEM_ELEMENT[Stem(r.pillars.day.stem)])
    assert _officer_exposed(r.pillars, g)
    types = [m.model_type for m in r.yongsin_analysis.candidate_models]
    assert "officer_controls_peer" in types and "eokbu_normal" not in types
    assert not any("관성이 천간·지지 본기에 없음" in w for w in r.yongsin_analysis.warnings)
