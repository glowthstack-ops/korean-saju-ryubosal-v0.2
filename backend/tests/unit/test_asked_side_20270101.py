"""묻는 쪽 가르기 — 유리/불리로 먼저 가르고 그 안에서 가능성 순(2027-01-01 데굴님 확정).

점수(`score`)는 그 시점에 그 사건이 일어날 가능성의 세기이고 결과의 유불리(`favorability`)는
따로 있는 값이다. 종전 선별은 어느 질문이든 점수 순 상위 N개였다. 반례가 있는 단언만 둔다.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from saju_engines import asked_side as m
from saju_engines import context_reducer, entry_slots
from saju_engines.asked_side import (
    SIDE_EVENT_TIMING,
    SIDE_FAVORABLE,
    SIDE_NONE,
    SIDE_OVERALL,
    SIDE_UNFAVORABLE,
)


def _c(period: str, score: int, fav: float, key: str = "wealth_change",
       quality: str | None = None) -> Any:
    """선별·구성 함수가 읽는 필드만 가진 대역 후보."""
    return SimpleNamespace(
        event_key=key, period=period, score=score, favorability=fav, quality=quality,
        review_month=False, timing="active", direction="",
    )


# 실답 명식의 2027년 재물 변화(달 · 점수 · 유불리) — 유리 8 · 불리 4, 점수 상위 5 중 4가 불리.
_Y2027 = [
    ("2027-01", 94, 0.70), ("2027-02", 97, -1.00), ("2027-03", 94, -1.00), ("2027-04", 90, 0.70),
    ("2027-05", 91, 0.45), ("2027-06", 84, 0.50), ("2027-07", 91, 0.50), ("2027-08", 93, 0.70),
    ("2027-09", 85, 0.70), ("2027-10", 81, 0.70), ("2027-11", 94, -0.75), ("2027-12", 99, -1.00),
]


def _ranked() -> list[Any]:
    """가능성 순으로 정렬한 2027년 열두 달."""
    return sorted((_c(p, s, f) for p, s, f in _Y2027), key=lambda c: (-c.score, c.period))


# ── 묻는 쪽 판정 ─────────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("question", "overall_default", "want"),
    [
        ("돈 조심해야 하는 달은?", False, SIDE_UNFAVORABLE),
        ("27년 재물운은 어때?", True, SIDE_OVERALL),
        ("언제 돈이 들어와?", False, SIDE_FAVORABLE),
        ("언제 이직하게 될까?", False, SIDE_EVENT_TIMING),
        ("언제 이사 가?", False, SIDE_EVENT_TIMING),
        ("내년 좋은 달과 조심할 달 알려줘", True, SIDE_OVERALL),
        # 앞 절의 상황 설명은 묻는 쪽이 아니다 — 맨 끝의 묻는 절에서만 읽는다.
        ("요즘 회사가 너무 힘든데 올해 직장운 어때?", True, SIDE_OVERALL),
        ("투자했다가 손해 봤는데 올해 재물운 어때", True, SIDE_OVERALL),
        ("힘든데 언제 좋아질까?", False, SIDE_FAVORABLE),
        ("사업이 잘 되고 있는데 조심할 건 없을까?", True, SIDE_UNFAVORABLE),
        # 좋은 쪽 낱말을 부정한 꼴은 불리 표지다.
        ("올해 안 좋은 달은 언제야?", True, SIDE_UNFAVORABLE),
        # 할지 말지를 묻는 '좋다'는 쪽을 묻는 말이 아니다 — 시기 표지가 있을 때만 유리한 쪽.
        ("이직하는 게 좋을까?", True, SIDE_NONE),
        ("이직해도 될까?", True, SIDE_NONE),
        ("언제 이직하는 게 좋을까?", False, SIDE_FAVORABLE),
        ("이직해도 될까?", False, SIDE_NONE),
    ],
)
def test_read_asked_side(question: str, overall_default: bool, want: str) -> None:
    assert m.read_asked_side(question, overall_default=overall_default) == want


def test_timing_query_flag_reads_event_timing_without_marker() -> None:
    assert m.read_asked_side("결혼 시기 알려줘") == SIDE_NONE
    assert m.read_asked_side("결혼 시기 알려줘", timing_query=True) == SIDE_EVENT_TIMING


def test_asking_clause_drops_the_situation_clause() -> None:
    assert m.asking_clause("요즘 회사가 너무 힘든데 올해 직장운 어때?") == "올해 직장운 어때"
    assert m.asking_clause("돈 조심해야 하는 달은?") == "돈 조심해야 하는 달은"


# ── 후보의 쪽 ────────────────────────────────────────────────────────────────
def test_candidate_side_uses_the_band_first_then_quality() -> None:
    assert m.candidate_side(_c("2027-01", 90, 0.2)) == m.POS
    assert m.candidate_side(_c("2027-01", 90, -0.2)) == m.NEG
    # 중립대에서만 성격 라벨을 본다 — 손실·갈등만 불리, 압박·부담은 어느 쪽도 아님.
    assert m.candidate_side(_c("2027-01", 90, 0.1, quality="loss")) == m.NEG
    assert m.candidate_side(_c("2027-01", 90, 0.1, quality="pressure")) == m.NEUTRAL
    assert m.candidate_side(_c("2027-01", 90, 0.1, quality="opportunity")) == m.POS
    # 유불리 값이 밴드를 넘으면 성격 라벨과 달라도 값이 앞선다.
    assert m.candidate_side(_c("2027-01", 90, 0.7, quality="loss")) == m.POS


def test_side_with_nuance_marks_conflicting_values_as_mixed() -> None:
    good, bad = _c("2027-04", 90, 0.7), _c("2027-02", 97, -1.0)
    # 유불리 값은 유리인데 그 달 천간이 흉신(계약·결실 불리)·길신 누설이면 어느 쪽으로도 세지
    # 않는다.
    assert m.side_with_nuance(good, "unfavorable") == m.NEUTRAL
    assert m.side_with_nuance(good, "leak") == m.NEUTRAL
    assert m.side_with_nuance(bad, "tonggwan") == m.NEUTRAL
    # 반례: 값과 표지가 같은 쪽이면 그대로다.
    assert m.side_with_nuance(good, "tonggwan") == m.POS
    assert m.side_with_nuance(good, "") == m.POS
    assert m.side_with_nuance(bad, "unfavorable") == m.NEG


def test_mixed_periods_get_their_own_group_in_the_composition() -> None:
    cands = [_c("2027-04", 90, 0.7), _c("2027-05", 91, 0.45), _c("2027-02", 97, -1.0)]

    def side_of(c: Any) -> str:
        return m.side_with_nuance(c, "unfavorable" if c.period == "2027-04" else "")

    comp = m.side_composition(cands, side_of)
    assert comp is not None
    assert comp.favorable == ("2027-05",) and comp.neutral == ("2027-04",)
    line = m.composition_line(comp)
    assert "유불리가 섞인 달 1: 2027년 4월(유리·불리 어느 쪽으로도 단정하지 말 것)" in line
    # 섞인 달은 추천 시기로도, 유리한 쪽 선별로도 오르지 않는다.
    assert "2027-04" not in m.recommend_line(sorted(cands, key=lambda c: -c.score), None, side_of)
    got = m.select_by_side(sorted(cands, key=lambda c: -c.score), SIDE_FAVORABLE, 5, side_of)
    assert [c.period for c in got] == ["2027-05"]


def test_band_matches_the_llm_input_favorability_line() -> None:
    # 구성 줄과 후보 줄의 '결과 유불리'가 다른 기준으로 갈리면 한 답에서 어긋난다.
    assert context_reducer._FAVORABILITY_BAND_TH == m.FAVORABILITY_BAND


# ── 쪽별 선별 ────────────────────────────────────────────────────────────────
def test_legacy_top5_is_skewed_and_side_none_keeps_it() -> None:
    top = m.select_by_side(_ranked(), SIDE_NONE, 5)
    assert [c.period for c in top] == ["2027-12", "2027-02", "2027-01", "2027-03", "2027-11"]
    assert sum(m.candidate_side(c) == m.NEG for c in top) == 4  # 유리 8 : 불리 4 인 해인데


def test_unfavorable_side_lists_only_unfavorable_by_probability() -> None:
    got = m.select_by_side(_ranked(), SIDE_UNFAVORABLE, 5)
    assert [c.period for c in got] == ["2027-12", "2027-02", "2027-03", "2027-11"]


def test_favorable_side_lists_only_favorable_by_probability() -> None:
    got = m.select_by_side(_ranked(), SIDE_FAVORABLE, 5)
    assert [c.period for c in got] == ["2027-01", "2027-08", "2027-05", "2027-07", "2027-04"]
    assert all(m.candidate_side(c) == m.POS for c in got)


def test_overall_side_allocates_slots_by_composition() -> None:
    got = m.select_by_side(_ranked(), SIDE_OVERALL, 5)
    sides = [m.candidate_side(c) for c in got]
    # 유리 8 : 불리 4 → 다섯 칸을 3 : 2 로, 많은 쪽 먼저·각 쪽 안에서 가능성 순.
    assert sides == [m.POS, m.POS, m.POS, m.NEG, m.NEG]
    assert [c.period for c in got] == ["2027-01", "2027-08", "2027-05", "2027-12", "2027-02"]


def test_side_falls_back_to_top_n_when_that_side_is_empty() -> None:
    only_bad = [_c("2027-02", 97, -1.0), _c("2027-03", 94, -1.0)]
    assert m.select_by_side(only_bad, SIDE_FAVORABLE, 5) == only_bad


def test_side_prefers_periods_whose_best_candidate_is_that_side() -> None:
    # 2027-02 의 최고 후보는 불리(계약)이고 같은 달에 유리 후보(재물)가 있다 — 유리 쪽을 물으면
    # 최고 후보가 유리인 달(2027-05)을 먼저 싣고, 그 뒤에 같은 쪽의 나머지를 싣는다.
    ranked = [
        _c("2027-02", 98, -1.0, key="contract_document"),
        _c("2027-02", 95, 0.7),
        _c("2027-05", 90, 0.7),
    ]
    got = m.select_by_side(ranked, SIDE_FAVORABLE, 5)
    assert [(c.period, c.score) for c in got] == [("2027-05", 90), ("2027-02", 95)]


def test_event_timing_keeps_probability_order_and_brings_in_the_recommended() -> None:
    ranked = [
        _c("2027-02", 97, -1.0), _c("2027-03", 96, -1.0), _c("2027-11", 95, -1.0),
        _c("2027-12", 94, -1.0), _c("2027-06", 93, -1.0), _c("2027-08", 80, 0.7),
    ]
    got = m.select_by_side(ranked, SIDE_EVENT_TIMING, 5)
    # 가능성 순 상위 다섯에 유리한 시기가 없다 — 추천 후보(80·유리)를 끝자리와 바꿔 넣는다.
    assert [c.period for c in got] == ["2027-02", "2027-03", "2027-11", "2027-12", "2027-08"]


# ── 기간 구성·추천 시기 ──────────────────────────────────────────────────────
def test_composition_counts_every_period_not_the_selected_few() -> None:
    comp = m.side_composition(_ranked())
    assert comp is not None and comp.unit == "month"
    assert len(comp.favorable) == 8 and len(comp.unfavorable) == 4 and not comp.neutral
    line = m.composition_line(comp, "재물 변화")
    assert line.startswith(m.COMPOSITION_HEADER)
    assert "결과가 유리한 달 8: 2027년 1·4·5·6·7·8·9·10월" in line
    assert "결과가 불리한 달 4: 2027년 2·3·11·12월" in line


def test_composition_is_none_for_a_single_period() -> None:
    assert m.side_composition([_c("2027-03", 90, 0.7)]) is None


def test_composition_uses_years_when_months_are_absent_and_fixes_particles() -> None:
    comp = m.side_composition([_c("2027", 90, 0.7), _c("2028", 80, -0.7)])
    assert comp is not None and comp.unit == "year"
    line = m.composition_line(comp)
    assert "결과가 유리한 해 1: 2027년" in line and "후보가 없는 해는" in line
    assert "해은" not in line and "해이" not in m.side_directive(SIDE_OVERALL, comp)


def test_months_of_several_years_are_grouped_by_year() -> None:
    comp = m.side_composition(
        [_c("2026-12", 97, -1.0), _c("2027-02", 98, -1.0), _c("2027-05", 90, 0.7)]
    )
    assert comp is not None
    assert "결과가 불리한 달 2: 2026년 12월 · 2027년 2월" in m.composition_line(comp)


def test_recommend_line_names_likely_and_favorable_periods() -> None:
    line = m.recommend_line(_ranked(), {"2027-01": "辛丑", "2027-08": "戊申"})
    assert line.startswith(m.RECOMMEND_HEADER)
    assert "2027-01(辛丑) · 2027-08(戊申)" in line and "2027-12" not in line


def test_recommend_line_splits_when_the_likely_periods_are_all_unfavorable() -> None:
    ranked = [_c("2027-11", 80, -0.7), _c("2027-01", 60, 0.7)]
    line = m.recommend_line(ranked)
    assert "유리로 판정되지 않았다" in line and "2027-01" in line
    assert "'추천할 시기가 없다'고 쓰지 말 것" in line
    # 반례: 유리한 시기가 하나도 없으면 줄을 내지 않는다.
    assert m.recommend_line([_c("2027-11", 80, -0.7)]) == ""


def test_burden_events_use_weight_words_and_no_recommendation_frame() -> None:
    assert m.is_burden_scope(["health_attention"]) is True
    assert m.is_burden_scope(["health_attention", "wealth_change"]) is False
    assert m.is_burden_scope([]) is False
    comp = m.side_composition(
        [_c("2027-05", 80, 0.7, key="health_attention"),
         _c("2027-02", 60, -0.7, key="health_attention")]
    )
    assert comp is not None
    line = m.composition_line(comp, "건강 주의", burden=True)
    assert "부담이 가벼운 달 1" in line and "부담이 큰 달 1" in line and "결과가 유리한" not in line
    directive = m.side_directive(SIDE_EVENT_TIMING, comp, burden=True)
    assert "'추천하는 시기'로 맺지 말고" in directive
    assert m.side_directive(SIDE_EVENT_TIMING, comp) == ""  # 부담 사건이 아니면 추천 줄이 맡는다


def test_side_directive_says_once_when_the_asked_side_is_empty() -> None:
    comp = m.side_composition([_c("2027-02", 97, -1.0), _c("2027-03", 94, -1.0)])
    assert comp is not None
    text = m.side_directive(SIDE_FAVORABLE, comp, has_asked_side=False)
    assert "보이지 않는다" in text and "'기회가 없다'" in text


# ── 입력 조립의 적용 조건 ────────────────────────────────────────────────────
def _intent(query_type: str, dialogue_act: str | None = None) -> Any:
    from saju_shared_types.intent import QueryType

    return SimpleNamespace(query_type=QueryType(query_type), dialogue_act=dialogue_act)


def test_resolve_asked_side_gates(monkeypatch: pytest.MonkeyPatch) -> None:
    f = context_reducer.resolve_asked_side
    kw: dict[str, Any] = {"period_start": "2027", "current_label": "2026-12"}
    assert f("돈 조심해야 하는 달은?", _intent("remedy"), **kw) == SIDE_UNFAVORABLE
    assert f("27년 재물운은 어때?", _intent("domain_analysis"), **kw) == SIDE_OVERALL
    # 감정 지원·명식 분석 질문은 대상이 아니다("너무 힘들어"는 묻는 쪽이 아니다).
    assert f("요즘 너무 힘들어", _intent("emotional_support"), **kw) == SIDE_NONE
    assert f("조심할 성격이 있어?", _intent("chart_analysis"), **kw) == SIDE_NONE
    # 지난 기간·기간 미정 창·택일·설명 요청에는 적용하지 않는다.
    past: dict[str, Any] = {"period_start": "2020", "current_label": "2026-12"}
    assert f("돈 조심해야 하는 달은?", _intent("remedy"), **past) == SIDE_NONE
    none: dict[str, Any] = {"period_start": None, "current_label": "2026-12"}
    assert f("돈 조심해야 하는 달은?", _intent("remedy"), **none) == SIDE_NONE
    assert f("돈 조심해야 하는 달은?", _intent("remedy"), date_selection=True, **kw) == SIDE_NONE
    assert f(
        "돈 조심해야 하는 달은?", _intent("remedy", "explain_request"), **kw
    ) == SIDE_NONE
    monkeypatch.setattr(context_reducer.period_v2_config, "ASKED_SIDE_ENABLED", False)
    assert f("돈 조심해야 하는 달은?", _intent("remedy"), **kw) == SIDE_NONE


def test_reduce_candidates_applies_the_side_only_when_given() -> None:
    cands = _ranked()
    legacy = context_reducer.reduce_candidates(cands, [], period_start="2027", period_end="2027")
    assert [c.period for c in legacy] == ["2027-12", "2027-02", "2027-01", "2027-03", "2027-11"]
    bad = context_reducer.reduce_candidates(
        cands, [], period_start="2027", period_end="2027", side=SIDE_UNFAVORABLE,
    )
    assert [c.period for c in bad] == ["2027-12", "2027-02", "2027-03", "2027-11"]


# ── 진입 두 칸의 추천하는 달 ─────────────────────────────────────────────────
def _entry(period: str, score: int, quality: str) -> Any:
    return SimpleNamespace(
        event_key="career_change", period=period, score=score, quality=quality,
        review_month=False, timing="active", direction="",
    )


def test_entry_recommend_names_smooth_likely_months() -> None:
    a = entry_slots.assign_entry_slots(
        [_entry("2027-02", 97, "pressure"), _entry("2027-05", 95, "opportunity")], mode="trigger",
    )
    assert a is not None and entry_slots.recommended_periods(a) == ["2027-05"]
    text = entry_slots.entry_slot_directive(a, event_ko="이직·직업 변화", recommend=True)
    assert "추천하는 달(유력한 달 가운데 조건이 순조인 달): 2027-05" in text
    # 반례: recommend 를 주지 않으면 문장이 붙지 않는다(종전 지시문 그대로).
    assert "추천하는 달" not in entry_slots.entry_slot_directive(a, event_ko="이직·직업 변화")


def test_entry_recommend_falls_back_to_better_condition_months() -> None:
    # 실답 명식의 꼴 — 유력한 달은 없고(91·조건 불리) 78·76점 달이 조건 순조다.
    a = entry_slots.assign_entry_slots(
        [_entry("2027-02", 91, "pressure"), _entry("2027-05", 78, "opportunity"),
         _entry("2027-08", 76, "opportunity"), _entry("2027-01", 67, "opportunity")],
        mode="trigger",
    )
    assert a is not None and not a.likely_periods
    assert entry_slots.better_condition_periods(a) == ["2027-05", "2027-08"]  # 67점은 하한 미만
    text = entry_slots.entry_slot_directive(a, event_ko="이직·직업 변화", recommend=True)
    assert "조건이 나은 달(신호는 더 약하지만 조건이 순조인 달): 2027-05·2027-08" in text
    assert "이 달을 '유력한 달'이라고 부르지 말고" in text


def test_entry_recommend_without_smooth_month_does_not_declare_absence() -> None:
    a = entry_slots.assign_entry_slots([_entry("2027-02", 97, "pressure")], mode="trigger")
    assert a is not None
    text = entry_slots.entry_slot_directive(a, event_ko="이직·직업 변화", recommend=True)
    assert "'추천할 달이 없다'고 쓰지 말고" in text
