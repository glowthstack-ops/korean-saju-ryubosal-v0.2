"""격국 판정 교정(2026-12-29 데굴님 승인) — 월지 충·형·자형·해 자리 구분 · 격 선정 · 정재격 상신.

1. 월지 충·형은 붙은 자리(연지·일지)만 병으로 센다. 충을 푸는 합이 있거나 격신이 투간하고 충
   밖에 뿌리가 있으면 '구제 있음'이다. 반례: 반합은 충을 풀지 못한다 / 巳申처럼 형이면서 합인
   같은 쌍은 구제가 아니다 / 합의 글자에 제3의 글자가 해를 걸면 구제가 아니다.
2. 떨어진 자리(시지)의 충은 요충이라 병으로 세지 않고 참고 표지로만 싣는다. 운 지지가 시지와
   같은 글자로 올 때 '월지 요충 발동' 표지가 선다. 반례: 월지가 이미 붙은 자리와 충하는 명식,
   시지와 다른 글자의 운.
3. 붙은 자형은 병이 아니라 격이 탁해지는 약한 요인이다. 자형 글자를 묶는 합이나 천간 설기
   흐름이 있으면 풀린 것으로 본다. 운 지지가 자형 글자와 육합·반합이면 '월지 자형 풀림' 표지.
4. 붙은 해는 격신 점수만 조금 깎는 약한 요인이고, 중기·여기로 잡은 격이면 청탁도 탁으로 본다.
5. 격 선정: 중기·여기의 비겁은 후보가 아니다 / 정기가 투간했으면 정기가 주격 / 동점이면 투간한
   쪽. 반례: 투간이 없으면 종전 순서 그대로.
6. 정재격 상신은 식상·관성이다(비겁 제외). 편재격은 그대로.
7. 세력 기준 재다신약은 격국의 병에 실리되 구조 패턴 층의 2중 판정 단계는 바뀌지 않는다.
8. 등급 경계는 같은 분위수로 다시 잡았다.

간지는 모두 실제 60갑자 조합으로 만든 합성 명식이다(실제 인물 아님). 1980-11-22 는 리포의 기준
픽스처다.
"""

from __future__ import annotations

import dataclasses
from collections.abc import Callable
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from saju_manse_analysis.force_analysis import ChartAnalysis, analyze_chart
from saju_manse_analysis.structure import geokguk_eval as ge
from saju_manse_analysis.structure.luck_structure_flags import (
    LuckStructureFlags,
    resolve_luck_structure_flags,
)

from saju_api.services.manse_service import calculate, luck_months
from saju_engines import EventEngineV2, event_engine_v2, period_v2_config
from saju_engines.context_reducer import (
    _geokguk_factor_lines,
    build_birth_summary,
    serialize_chart_prefix,
)
from saju_engines.llm_event_serializer import reason_codes_ko
from saju_manse_core.pillars.four_pillars import build_pillar
from saju_manse_core.pillars.gongmang import gongmang_branches
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.event_engine import EventCandidateV2
from saju_shared_types.ganji_calendar import GanjiLevel
from saju_shared_types.pillars import FourPillarsResult

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"


def _pillars(spec: str) -> FourPillarsResult:
    """'연주 월주 일주 시주' 간지 문자열 → 원국."""
    year, month, day, hour = spec.split()
    dm = Stem(day[0])
    void = gongmang_branches(dm, Branch(day[1]))
    void_set = set(void)

    def make(ganji: str, pos: str) -> Any:
        return build_pillar(dm, Stem(ganji[0]), Branch(ganji[1]), pos, void_set)

    return FourPillarsResult(
        year=make(year, "year"), month=make(month, "month"), day=make(day, "day"),
        hour=make(hour, "hour"), day_master=str(dm),
        gongmang_branches=[str(b) for b in void],
    )


def _analyze(spec: str) -> ChartAnalysis:
    return analyze_chart(_pillars(spec))


def _failure(analysis: ChartAnalysis, dtype: str) -> dict:
    assert analysis.geokguk.evaluation is not None
    return next(f for f in analysis.geokguk.evaluation.failures if f["type"] == dtype)


def _types(analysis: ChartAnalysis, *, active: bool) -> set[str]:
    assert analysis.geokguk.evaluation is not None
    return {f["type"] for f in analysis.geokguk.evaluation.failures if f["active"] is active}


# ── 1. 붙은 자리의 충·형 ──────────────────────────────────────────────────────


def test_adjacent_clash_is_disease_and_half_harmony_does_not_rescue() -> None:
    """월지 子가 연지 午와 충 — 병. 子辰 반합은 충을 푸는 합이 아니다."""
    a = _analyze("丙午 庚子 壬辰 乙巳")
    f = _failure(a, "chung_month_branch")
    assert f["active"] and f["tier"] == "disease"
    assert f["evidence"] == "월지 충(연지 午)"
    assert f["rescued"] is False and f["rescue_evidence"] == "충을 푸는 합·격신 투간 없음"


def test_adjacent_clash_rescued_by_combination() -> None:
    """寅申 충의 申을 巳申 육합이 묶는다(化 水는 申월에 相)."""
    f = _failure(_analyze("甲寅 壬申 丙辰 癸巳"), "chung_month_branch")
    assert f["rescued"] is True and f["rescue_evidence"] == "합으로 풀림(申巳合)"


def test_adjacent_clash_rescued_by_revealed_and_rooted_geoksin() -> None:
    """격신 壬이 월간에 투간하고 충 밖의 연지 申에 뿌리가 있다."""
    f = _failure(_analyze("壬申 壬子 甲午 己巳"), "chung_month_branch")
    assert f["rescued"] is True and f["rescue_evidence"] == "격신 壬 투간·통근(申)"


def test_combination_harmed_by_third_branch_is_not_a_rescue() -> None:
    """卯酉 충을 戌卯 육합이 풀 수 있으나, 시지 辰이 卯에 해를 걸면 구제가 아니다."""
    blocked = _failure(_analyze("丙戌 辛卯 乙酉 庚辰"), "chung_month_branch")
    assert blocked["rescued"] is False
    assert blocked["rescue_evidence"] == "戌卯合이 해(卯辰)로 방해받음"
    # 반례: 시지가 해를 걸지 않는 글자면 같은 합이 구제다. 충 당사자 酉가 戌에 거는 해는
    # 같은 충을 달리 본 것이라 방해로 세지 않는다.
    free = _failure(_analyze("丙戌 辛卯 乙酉 辛巳"), "chung_month_branch")
    assert free["rescued"] is True and free["rescue_evidence"] == "합으로 풀림(戌卯合)"


def test_adjacent_punishment_is_weaker_disease_and_same_pair_combination_is_no_rescue() -> None:
    """巳申 형(월지·일지) — 병으로 세되 巳申 육합은 같은 쌍이라 구제가 아니다."""
    a = _analyze("乙卯 辛巳 戊申 癸丑")
    f = _failure(a, "punish_month_branch")
    assert f["active"] and f["evidence"] == "월지 형(일지 申)" and f["rescued"] is False
    assert "chung_month_branch" not in _types(a, active=True)
    md = ge.month_damage(_pillars("乙卯 辛巳 戊申 癸丑"), a.structure)
    assert md.kind == "punishment"


def test_clash_and_punishment_on_same_branch_count_once() -> None:
    """寅申은 충이면서 형이다 — 병은 한 건이고 근거에 둘 다 적는다."""
    a = _analyze("甲子 丙寅 壬申 庚子")
    active = [t for t in _types(a, active=True) if t.endswith("month_branch")]
    assert active == ["chung_month_branch"]
    assert _failure(a, "chung_month_branch")["evidence"] == "월지 충(일지 申)·형(일지 申)"


def test_success_failure_penalty_order_clash_punish_harm() -> None:
    """격신 점수 감점은 충 > 형 > 해 순이고, 구제되면 절반이다."""
    spec = "乙卯 癸未 甲子 甲子"
    pillars = _pillars(spec)
    a = analyze_chart(pillars)
    cand = next(c for c in ge.build_candidates(pillars, Stem.GAP) if c.hidden_type == "main")

    def score(md: ge.MonthDamage) -> float:
        return ge._success_failure(
            pillars, cand, "중화", ["output", "officer"],
            {"peer": 1, "resource": 1, "output": 1, "wealth": 1, "officer": 1},
            [], a.structure, True, md,
        )[0]

    base = score(ge.MonthDamage())
    clash = score(ge.MonthDamage(kind="clash"))
    clash_rescued = score(ge.MonthDamage(kind="clash", rescued=True))
    punish = score(ge.MonthDamage(kind="punishment"))
    harm = score(ge.MonthDamage(harm_adjacent=True))
    assert base - clash == pytest.approx(10.0)
    assert base - clash_rescued == pytest.approx(5.0)
    assert base - punish == pytest.approx(6.0)
    assert base - harm == pytest.approx(2.0)


# ── 2. 떨어진 자리의 충(요충) ─────────────────────────────────────────────────


@pytest.fixture(scope="module")
def reference_chart():
    """기준 명식 庚申 丁亥 己亥 己巳 — 월지 亥와 시지 巳의 요충, 亥亥 자형, 申亥 해."""
    return calculate(BirthInput(
        birth_date="1980-11-22", birth_time="09:40", birth_place_name="서울", gender="male",
        reference_date=date(2026, 12, 29),
    ))


def test_remote_clash_is_note_not_disease(reference_chart) -> None:
    ev = reference_chart.geokguk.evaluation
    assert reference_chart.geokguk.main_structure == "정재격"
    assert "chung_month_branch" not in ev.damage_types
    note = next(f for f in ev.failures if f["type"] == "remote_chung_month_branch")
    assert note["active"] is False and note["tier"] == "note"
    assert note["evidence"] == "월지 요충(시지 巳 — 떨어진 자리)"
    assert note["rescue_evidence"] == "운에 巳 글자가 올 때 드러날 수 있음"
    assert "month_branch_clashed_remote" in reference_chart.geokguk.stability["reasons"]
    assert "month_branch_clashed" not in reference_chart.geokguk.stability["reasons"]
    assert ev.success_failure_label == "반성반패"


def test_adjacent_and_remote_clash_together() -> None:
    """일지·시지가 모두 巳 — 붙은 충은 병, 시지 쪽은 요충 참고 표지."""
    a = _analyze("庚申 丁亥 己巳 己巳")
    assert _failure(a, "chung_month_branch")["evidence"] == "월지 충(일지 巳)"
    assert "remote_chung_month_branch" in _types(a, active=False)
    reasons = a.geokguk.stability["reasons"]
    assert "month_branch_clashed" in reasons and "month_branch_clashed_remote" in reasons


def _flags(pillars: FourPillarsResult, luck: str) -> LuckStructureFlags:
    return resolve_luck_structure_flags(pillars, {}, luck_stem=luck[0], luck_branch=luck[1])


def test_remote_clash_surfaces_when_luck_brings_hour_branch(reference_chart) -> None:
    fl = _flags(reference_chart.pillars, "丁巳")
    assert fl.month_remote_clash == "亥巳" and fl.any
    assert any(n.startswith("월지 요충 발동") and "운 巳" in n for n in fl.notes)
    # 반례: 시지와 다른 글자 / 월지가 이미 붙은 자리와 충하는 명식(잠복이 아님).
    assert _flags(reference_chart.pillars, "丙午").month_remote_clash == ""
    assert _flags(_pillars("庚申 丁亥 己巳 己巳"), "丁巳").month_remote_clash == ""
    # 요충이 없는 명식(시주 戊辰).
    assert _flags(_pillars("庚申 丁亥 己亥 戊辰"), "丁巳").month_remote_clash == ""


# ── 3. 붙은 자형 ──────────────────────────────────────────────────────────────


def test_adjacent_self_punishment_is_minor_and_muddies(reference_chart) -> None:
    ev = reference_chart.geokguk.evaluation
    item = next(f for f in ev.failures if f["type"] == "self_punish_month_branch")
    assert item["active"] is False and item["tier"] == "minor"
    assert item["evidence"] == "월지 자형(일지 亥)"
    md = ge.month_damage(reference_chart.pillars, reference_chart.structure_analysis)
    assert md.self_punish_unresolved is True and md.kind is None


def test_self_punishment_released_by_combination_is_note() -> None:
    """午午 자형에 寅·戌이 있어 합으로 풀린다 — 약한 요인이 아니라 참고 표지."""
    spec = "丙寅 甲午 庚午 丙戌"
    a = _analyze(spec)
    item = _failure(a, "self_punish_month_branch")
    assert item["tier"] == "note" and item["rescue_evidence"].endswith("合으로 풀림")
    assert ge.month_damage(_pillars(spec), a.structure).self_punish_unresolved is False


def test_self_punishment_muddiness_lowers_clarity_factor() -> None:
    pillars = _pillars("乙卯 癸未 甲子 甲子")
    a = analyze_chart(pillars)
    cand = next(c for c in ge.build_candidates(pillars, Stem.GAP) if c.hidden_type == "main")
    groups = {"peer": 1, "resource": 1, "output": 1, "wealth": 1, "officer": 1}

    def score(md: ge.MonthDamage, c: ge.GeokCandidate = cand) -> float:
        return ge._success_failure(
            pillars, c, "중화", ["output", "officer"], groups, [], a.structure, True, md,
        )[0]

    # 청탁 요소 50 → −20, 가중 0.05.
    assert score(ge.MonthDamage()) - score(
        ge.MonthDamage(self_punish_unresolved=True)
    ) == pytest.approx(3.5)
    # 붙은 해: 정기 격이면 격신 점수만(−2.0), 중기·여기 격이면 청탁까지(−5.5).
    side = dataclasses.replace(cand, hidden_type="residual")
    assert score(ge.MonthDamage(), side) - score(
        ge.MonthDamage(harm_adjacent=True), side
    ) == pytest.approx(5.5)


def test_self_punishment_release_flag_from_luck(reference_chart) -> None:
    """원국 亥亥 자형(묶는 합 없음) — 운 寅(육합)·卯(반합)가 오면 풀림 표지."""
    assert _flags(reference_chart.pillars, "甲寅").month_self_punish_released == "亥寅"
    assert _flags(reference_chart.pillars, "乙卯").month_self_punish_released == "亥卯"
    # 반례: 亥未는 삼합의 왕지(卯)가 빠진 두 글자라 반합이 아니다 / 합이 아닌 글자.
    assert _flags(reference_chart.pillars, "乙未").month_self_punish_released == ""
    assert _flags(reference_chart.pillars, "丙午").month_self_punish_released == ""
    # 반례: 원국에 이미 午를 묶는 寅·戌이 있다.
    assert _flags(_pillars("丙寅 甲午 庚午 丙戌"), "乙未").month_self_punish_released == ""


# ── 4. 붙은 해 ───────────────────────────────────────────────────────────────


def test_adjacent_harm_is_minor_item(reference_chart) -> None:
    ev = reference_chart.geokguk.evaluation
    item = next(f for f in ev.failures if f["type"] == "harm_month_branch")
    assert item["active"] is False and item["tier"] == "minor"
    assert item["evidence"] == "월지 해(연지 申)"
    assert "harm_month_branch" not in ev.damage_types


def test_inactive_items_are_not_counted_as_diseases(reference_chart) -> None:
    ev = reference_chart.geokguk.evaluation
    assert ev.total_active == len(ev.damage_types) == 1
    assert all(f["tier"] in ("minor", "note") for f in ev.failures if not f["active"])
    assert all(f["tier"] == "disease" for f in ev.failures if f["active"])


# ── 5. 격 선정 ───────────────────────────────────────────────────────────────


def test_peer_in_middle_or_residual_is_not_a_candidate() -> None:
    """건록·양인·월겁격은 월지 정기가 비겁일 때만 — 중기·여기의 비겁은 후보에서 빠진다."""
    a = _analyze("甲午 丙寅 丙午 甲午")  # 丙 일간 寅월: 중기 丙(비견)이 월간에 투간
    assert a.geokguk.main_structure == "편인격"
    assert {c["name"] for c in a.geokguk.candidates} == {"편인격", "식신격"}
    # 戊 일간 巳월 — 여기 戊(비견)는 후보가 아니라 건록격이 서지 않는다.
    names = {c["name"] for c in _analyze("乙卯 辛巳 戊申 癸丑").geokguk.candidates}
    assert "건록격" not in names and names == {"식신격", "편인격"}
    # 반례: 정기가 비겁이면 그대로 건록·양인격이다.
    assert _analyze("丙午 庚子 壬辰 乙巳").geokguk.main_structure == "양인격"
    assert _analyze("丙戌 辛卯 乙酉 辛巳").geokguk.main_structure == "건록격"


def test_reference_fixture_keeps_jeongjae_when_peer_residual_is_revealed() -> None:
    """庚申 丁亥 己亥 戊辰 — 여기 戊(겁재)가 시간에 투간해도 정재격이다."""
    a = _analyze("庚申 丁亥 己亥 戊辰")
    assert a.geokguk.main_structure == "정재격"
    assert "월겁격" not in {c["name"] for c in a.geokguk.candidates}


def test_tie_goes_to_revealed_candidate() -> None:
    """정기 辛(미투간)과 여기 庚(시간 투간)이 동점 — 투간한 庚으로 격을 잡는다."""
    a = _analyze("壬辰 己酉 戊寅 庚申")
    top, second = a.geokguk.candidates[0], a.geokguk.candidates[1]
    assert top["confidence"] == second["confidence"]
    assert (top["name"], top["hidden_stage"], top["revealed"]) == ("식신격", "여기", True)
    assert (second["name"], second["hidden_stage"], second["revealed"]) == ("상관격", "정기", False)


def test_revealed_main_qi_comes_first_even_with_lower_confidence() -> None:
    """정기 丁이 연간에 투간 — 중기 己의 신뢰도가 더 높아도 정기가 주격이다."""
    a = _analyze("丁亥 丙午 辛卯 己丑")
    top, second = a.geokguk.candidates[0], a.geokguk.candidates[1]
    assert (top["name"], top["hidden_stage"], top["status"]) == ("편관격", "정기", "주격")
    assert second["confidence"] > top["confidence"] and second["status"] == "보조후보"
    assert a.geokguk.main_structure == "편관격"


def test_no_revealed_stem_keeps_confidence_order() -> None:
    """반례: 투간한 글자가 없으면 종전처럼 신뢰도 순이다(통근·상신이 더 좋은 중기)."""
    a = _analyze("乙卯 辛巳 戊申 癸丑")
    assert not any(c["revealed"] for c in a.geokguk.candidates)
    assert a.geokguk.candidates[0]["name"] == "식신격"


# ── 6. 정재격 상신 ───────────────────────────────────────────────────────────


def test_jeongjae_sangsin_is_output_or_officer_not_peer() -> None:
    assert ge._GEOK_SANGSIN["정재격"] == ["output", "officer"]
    assert ge._GEOK_SANGSIN["편재격"] == ["output", "peer", "officer"]  # 그대로
    # 乙卯 癸未 甲子 甲子 — 정재격, 식상·관성이 없고 비겁만 있다 → 상신 없음.
    a = _analyze("乙卯 癸未 甲子 甲子")
    assert a.geokguk.main_structure == "정재격"
    factor = next(
        f for f in a.geokguk.evaluation.confidence_factors if f["factor"] == "상신 존재"
    )
    assert factor["score"] == 0 and factor["note"] == "식상·관성"


# ── 7. 세력 기준 재다신약 ────────────────────────────────────────────────────


def test_force_based_wealth_overload_is_disease_without_changing_pattern_tier(
    reference_chart,
) -> None:
    ev = reference_chart.geokguk.evaluation
    item = next(f for f in ev.failures if f["type"] == "wealth_overwhelms_weak")
    assert item["active"] and item["basis"] == "force"
    assert item["evidence"].startswith("재성 세력 ") and item["rescued"] is True
    # 구조 패턴 층의 2중 판정은 그대로 — 개수 기준은 못 미치므로 '약한 성립(보정 세력만)'.
    jaeda = next(p for p in reference_chart.structure_patterns if p.pattern_id == "JAEDA_SINYAK")
    assert jaeda.strength == pytest.approx(0.5)
    assert "약한 성립(보정 세력만)" in (jaeda.basis_note or "")


def test_count_based_wealth_overload_has_no_force_basis() -> None:
    """반례: 개수 기준으로 잡힌 재다신약에는 basis 표지가 없다."""
    failures = ge._detect_failures(
        ge.Counter({"정재": 3, "비견": 1}), {"peer": 1, "resource": 0, "output": 0,
                                            "wealth": 3, "officer": 0},
        "신약", False, False, wealth_effective=45.0,
    )
    item = next(f for f in failures if f["type"] == "wealth_overwhelms_weak")
    assert "basis" not in item and item["evidence"].startswith("재성75%")
    # 세력이 30% 미만이면 세력 기준으로도 서지 않는다.
    none = ge._detect_failures(
        ge.Counter({"정재": 1}), {"peer": 3, "resource": 1, "output": 1, "wealth": 1,
                                  "officer": 1},
        "신약", False, False, wealth_effective=29.9,
    )
    assert not any(f["type"] == "wealth_overwhelms_weak" for f in none)


# ── 8. 등급 경계·합거 이름 ───────────────────────────────────────────────────


def test_grade_boundaries_requantiled() -> None:
    assert (ge._SF_COMPLETE, ge._SF_PARTIAL, ge._SF_FAILURE, ge._SF_SEVERE) == (
        37.0, 24.0, -0.5, -10.5,
    )


def test_combined_away_reads_real_relation_names() -> None:
    """종전의 '삼합'·'combine' 은 실제 관계 이름이 아니었다 — three_harmony 로 읽는다."""
    a = _analyze("丙寅 甲午 庚午 丙戌")  # 寅午戌 삼합에 월지 午가 든다
    kinds = {i.relation_type for i in a.structure.interactions if "month" in i.positions}
    assert "three_harmony" in kinds
    assert ge._geoksin_combined_away(a.structure) is True
    # 반례: 월지에 육합·삼합이 없는 명식.
    assert ge._geoksin_combined_away(_analyze("丙午 庚子 壬辰 乙巳").structure) is False


# ── 운 표지: 근거 코드·라벨·점수 불변 ────────────────────────────────────────


def test_month_marker_reasons_have_own_labels() -> None:
    labels = reason_codes_ko(["格_월지요충발동_亥巳", "格_월지자형풀림_亥寅"])
    assert len(labels) == 2
    assert labels[0].startswith("월지 요충 발동") and labels[1].startswith("월지 자형 풀림")
    assert all("길흉 가감 없는 표지" in x for x in labels)


def test_month_markers_add_reason_codes_without_touching_scores(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """엔진: 巳·寅·卯 월운 후보에 근거 코드만 붙고 점수·활성·기여 항목은 그대로다."""
    birth = BirthInput(
        birth_date="1980-11-22", birth_time="09:40", birth_place_name="서울", gender="male",
        reference_date=date(2026, 12, 29),
    )
    chart = calculate(birth)
    months = luck_months(birth, 2026) + luck_months(birth, 2027)
    branches = {m.label: m.branch for m in months}
    monkeypatch.setattr(period_v2_config, "STRUCTURE_BACKGROUND_ENABLED", True)
    original: Callable[..., LuckStructureFlags] = event_engine_v2.resolve_luck_structure_flags

    def score(with_marker: bool) -> dict[tuple[str, str], EventCandidateV2]:
        def resolver(*args: Any, **kwargs: Any) -> LuckStructureFlags:
            fl = original(*args, **kwargs)
            if with_marker:
                return fl
            return dataclasses.replace(
                fl, month_remote_clash="", month_self_punish_released="",
            )

        monkeypatch.setattr(event_engine_v2, "resolve_luck_structure_flags", resolver)
        c = chart.model_copy(deep=True)
        assert c.luck_cycles is not None
        c.luck_cycles.monthly_luck = months
        cands = EventEngineV2(_DICTS).score(c, levels={GanjiLevel.MONTH})
        return {(x.period, str(x.event_key)): x for x in cands}

    on, off = score(True), score(False)
    assert set(on) == set(off) and on
    clash_code, release_prefix = "格_월지요충발동_亥巳", "格_월지자형풀림_亥"
    clash_periods = {k[0] for k, c in on.items() if clash_code in c.reason_codes}
    release_periods = {
        k[0] for k, c in on.items() if any(r.startswith(release_prefix) for r in c.reason_codes)
    }
    assert clash_periods and all(branches[p] == "巳" for p in clash_periods)
    assert release_periods and all(branches[p] in ("寅", "卯") for p in release_periods)
    for k, c in on.items():
        o = off[k]
        assert not any(r.startswith("格_월지") for r in o.reason_codes)
        assert (c.score, c.raw_score, c.activation, c.contributions) == (
            o.score, o.raw_score, o.activation, o.contributions,
        )


# ── 9. 프롬프트 격국 줄 — 병·약한 요인·참고(채팅·리포트 공용 고정 머리) ────────────────


def test_prompt_geokguk_lines_carry_disease_minor_and_note(reference_chart) -> None:
    """격국 줄 바로 아래에 병·약한 요인·참고 줄과 서술 규칙이 순서대로 실린다."""
    summary = build_birth_summary(reference_chart)
    f = summary.geokguk_factors
    assert f[0].startswith("격국의 병(격을 흔드는 요인 — 엔진 판정): ")
    assert "재성 세력" in f[0] and "(구제 있음: 비겁/인성 보강)" in f[0]
    assert f[1].startswith("격국의 약한 요인(병으로 세지 않음): ")
    assert "월지 해(연지 申)" in f[1] and "월지 자형(일지 亥)" in f[1]
    assert f[2].startswith("격국 참고(병·파격으로 세지 않음): ") and "월지 요충(시지 巳" in f[2]
    assert f[3].startswith("[격국 병 서술 규칙]") and len(f) == 4
    # 약한 요인·참고 항목이 병 줄에 섞이지 않는다.
    assert "월지 해" not in f[0] and "요충" not in f[0]
    prefix = serialize_chart_prefix(summary, None)
    at = prefix.index("격국: 정재격 · 중성 · 반성반패")
    assert prefix[at + 1 : at + 5] == f


def test_prompt_geokguk_lines_say_none_counted_when_no_disease() -> None:
    """병으로 센 항목이 없는 명식은 그 사실을 적어 원국 관계 줄에서 파격을 지어내지 않게 한다."""
    analysis = _analyze("庚午 丁亥 辛丑 丁卯")
    g = analysis.geokguk
    assert g is not None and g.evaluation is not None and not g.evaluation.failures
    lines = _geokguk_factor_lines(g)
    assert lines[0].endswith("병으로 센 항목 없음")
    assert lines[-1].startswith("[격국 병 서술 규칙]") and len(lines) == 2


def test_prompt_geokguk_lines_empty_when_hour_unknown() -> None:
    """시주 미상이면 병 줄을 싣지 않는다 — 요충·구제가 시지에 따라 달라진다."""
    chart = calculate(BirthInput(
        birth_date="1980-11-22", birth_time_unknown=True, birth_place_name="서울", gender="male",
        reference_date=date(2026, 12, 29),
    ))
    summary = build_birth_summary(chart)
    assert summary.geokguk_factors == []
    assert not any(
        line.startswith(("격국의 병", "격국의 약한 요인", "격국 참고", "[격국 병 서술 규칙]"))
        for line in serialize_chart_prefix(summary, None)
    )
