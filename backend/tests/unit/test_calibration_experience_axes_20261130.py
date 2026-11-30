"""체감·결과가 어긋나는 응답 2종 채점 검증(docs/14 §10, 2026-11-30 데굴님 승인).

배경: 용신 검증이 '좋았다=+, 힘들었다=−' 한 축이라 '힘들었지만 얻은 게 있었다'(용신운의 전형)가
−나 0으로 흩어지고, '평온했고 별일 없었다'(기신운의 앞 단계일 수 있음)는 정보가 남지 않았다.
hard_growth=+1(용·희신 쪽), calm_idle=−0.5(기·구신 쪽 약한 증거)를 더한다. 종전 값의 채점은
불변이어야 하므로 반례를 함께 둔다.
"""

from __future__ import annotations

import pytest
from saju_manse_calibration import score_calibration, score_feedback

from saju_shared_types.calibration import (
    CALM_IDLE,
    EXPERIENCE_POLARITY,
    EXPERIENCE_VOLATILITY,
    HARD_GROWTH,
    CalibrationEventItem,
    CalibrationQuestion,
    DomainExpectation,
    FeedbackAnswer,
    experience_polarity,
    experience_volatility,
)
from saju_shared_types.life_event import OccurredEvent, RealityCalibrationYearAnswer
from saju_shared_types.yongsin import AggregatedYongsinResult, YongsinCandidateModel

_A, _B = "eokbu_normal", "eokbu_alt"


def _yongsin() -> AggregatedYongsinResult:
    return AggregatedYongsinResult(
        status="candidate",
        candidate_models=[
            YongsinCandidateModel(
                model_type=_A, label="억부형",
                yongsin="水", heesin="木", gisin="土", gusin="金", confidence=0.7,
            ),
            YongsinCandidateModel(
                model_type=_B, label="대안형",
                yongsin="火", heesin="土", gisin="水", gusin="木", confidence=0.7,
            ),
        ],
        final={"selected_model": _A, "yongsin": "水", "heesin": "木"},
    )


def _event_questions(n: int = 2) -> list[CalibrationQuestion]:
    """A 해석은 그 해 사건을 용신운(positive)으로, B 해석은 기신운(negative)으로 본다."""
    events = [
        CalibrationEventItem(
            event_key=f"e{i}", category=["career", "move", "affection", "money"][i],
            label=f"이벤트{i}", expected_by_model={_A: "positive", _B: "negative"},
        )
        for i in range(4)
    ]
    return [
        CalibrationQuestion(
            id=f"q{i}", question_type="event_list", period_type="year", year=2010 + i,
            period_label=str(2010 + i), question_text="…", events=events,
        )
        for i in range(n)
    ]


def _year_questions(expected_a: str, expected_b: str, n: int = 4) -> list[CalibrationQuestion]:
    """사건 없이 그 해 전체 체감만 받는 문항(사건이 전부 '그런 일 없었다'인 해와 같은 채점 경로)."""
    return [
        CalibrationQuestion(
            id=f"y{i}", question_type="useful", period_type="year", year=2000 + i,
            period_label=str(2000 + i), question_text="…",
            expected_effect_by_model={_A: expected_a, _B: expected_b},
        )
        for i in range(n)
    ]


def _all(rating: str) -> dict[str, str]:
    return {f"e{i}": rating for i in range(4)}


# ── 값 모델 ─────────────────────────────────────────────────────────────────


def test_new_ratings_polarity_and_volatility() -> None:
    assert experience_polarity(HARD_GROWTH) == 1.0  # '좋았다'와 같은 크기
    assert experience_polarity(CALM_IDLE) == -0.5  # '힘들었다'의 절반
    assert experience_volatility(HARD_GROWTH) == 0.0
    assert experience_volatility(CALM_IDLE) == 0.0


def test_existing_ratings_unchanged() -> None:
    assert {k: EXPERIENCE_POLARITY[k] for k in (
        "very_positive", "positive", "neutral", "mixed", "negative", "very_negative", "unknown",
    )} == {
        "very_positive": 2.0, "positive": 1.0, "neutral": 0.0, "mixed": 0.0,
        "negative": -1.0, "very_negative": -2.0, "unknown": None,
    }
    assert [k for k, v in EXPERIENCE_VOLATILITY.items() if v] == ["mixed"]


def test_score_feedback_calm_gets_no_credit_for_volatile_expectations() -> None:
    # 방향 기대에는 크기대로.
    assert score_feedback("positive", -0.5, calm=True) == -0.5
    assert score_feedback("negative", -0.5, calm=True) == 0.5
    # 혼재·변동 기대는 '세게 겪었다'에 가점하는 항 — 평온했다는 답에는 가점 없음.
    assert score_feedback("mixed", -0.5, calm=True) == 0.0
    assert score_feedback("volatile", -0.5, calm=True) == 0.0
    # 반례: 종전 응답의 혼재·변동 가점은 그대로.
    assert score_feedback("mixed", -1.0) == 0.5
    assert score_feedback("volatile", 2.0) == pytest.approx(0.6)


# ── 힘들었지만 얻은 게 있었다 ─────────────────────────────────────────────────


def test_hard_growth_supports_the_model_that_calls_it_yongsin_luck() -> None:
    qs = _event_questions()
    answers = [FeedbackAnswer(question_id=q.id, event_ratings=_all(HARD_GROWTH)) for q in qs]
    res = score_calibration(qs, answers, _yongsin())
    assert res.selected_model == _A and res.status == "calibrated"
    assert res.final_yongsin == "水"
    assert res.model_scores[_A] > 0 > res.model_scores[_B]
    assert res.match_rate == 1.0 and res.evidence_count == 8


def test_hard_growth_scores_exactly_like_positive() -> None:
    qs = _event_questions()
    hard = score_calibration(
        qs, [FeedbackAnswer(question_id=q.id, event_ratings=_all(HARD_GROWTH)) for q in qs],
        _yongsin(),
    )
    good = score_calibration(
        qs, [FeedbackAnswer(question_id=q.id, event_ratings=_all("positive")) for q in qs],
        _yongsin(),
    )
    assert hard.model_scores == good.model_scores


def test_plain_hard_still_supports_the_gisin_reading() -> None:
    # 반례: 얻은 것 없이 힘들기만 했다는 답은 종전대로 그 해를 기신운으로 본 해석 쪽이다.
    qs = _event_questions()
    answers = [FeedbackAnswer(question_id=q.id, event_ratings=_all("negative")) for q in qs]
    res = score_calibration(qs, answers, _yongsin())
    assert res.selected_model == _B and res.final_yongsin == "火"


def test_hard_growth_domain_rating_counts_as_positive_direction() -> None:
    q = CalibrationQuestion(
        id="d0", question_type="event_list", period_type="year", year=2015,
        period_label="2015", question_text="…",
        domain_expectations={
            _A: {"career": DomainExpectation(
                expected_polarity=1.0, expected_volatility=0.0, signal_strength=1.0,
                status="scored")},
            _B: {"career": DomainExpectation(
                expected_polarity=-1.0, expected_volatility=0.0, signal_strength=1.0,
                status="scored")},
        },
    )
    ans = FeedbackAnswer(question_id="d0", domain_ratings={"career": HARD_GROWTH})
    res = score_calibration([q], [ans], _yongsin())
    assert res.model_scores[_A] == 3.0 and res.model_scores[_B] == -3.0


# ── 평온했고 별일 없었다 ──────────────────────────────────────────────────────


def test_calm_idle_year_is_weak_evidence_for_the_gisin_reading() -> None:
    # A 는 그 해들을 용신운으로, B 는 기신운으로 본다 — 평온·무사는 B 쪽 약한 증거.
    qs = _year_questions("positive", "negative")
    answers = [FeedbackAnswer(question_id=q.id, overall_rating=CALM_IDLE) for q in qs]
    res = score_calibration(qs, answers, _yongsin())
    assert res.model_scores == {_A: -2.0, _B: 2.0}  # 4해 × ±0.5
    assert res.selected_model == _B
    assert res.evidence_count == 4 and res.match_rate == 1.0  # 분모·일치에 든다


def test_calm_only_answers_cannot_confirm() -> None:
    # 평온 응답은 약한 근거 — 판정 문턱의 근거 수에는 2건을 1건으로 센다. 평온한 해만으로는
    # 일치율이 100%여도 확정·유력이 되지 않는다(4해 → 2건, 5해 → 2건).
    for n in (4, 5):
        qs = _year_questions("positive", "negative", n)
        res = score_calibration(
            qs, [FeedbackAnswer(question_id=q.id, overall_rating=CALM_IDLE) for q in qs],
            _yongsin(),
        )
        assert res.match_rate == 1.0 and res.status == "uncertain" and res.final_yongsin is None
        assert any("약한 근거" in s for s in res.explanation)
    # 6해면 3건 → 유력까지(확정은 4건부터).
    qs = _year_questions("positive", "negative", 6)
    res = score_calibration(
        qs, [FeedbackAnswer(question_id=q.id, overall_rating=CALM_IDLE) for q in qs], _yongsin(),
    )
    assert res.status == "probable"


def test_calm_answers_add_half_evidence_next_to_strong_ones() -> None:
    # 강한 근거 3건(유력 문턱) + 평온 2건 = 4건 → 확정 문턱을 넘는다.
    qs = _year_questions("positive", "negative", 5)
    answers = [
        FeedbackAnswer(question_id=q.id, overall_rating="negative" if i < 3 else CALM_IDLE)
        for i, q in enumerate(qs)
    ]
    res = score_calibration(qs, answers, _yongsin())
    assert res.selected_model == _B and res.evidence_count == 5 and res.status == "calibrated"
    # 반례: 강한 근거 3건만이면 종전대로 유력.
    res3 = score_calibration(qs[:3], answers[:3], _yongsin())
    assert res3.status == "probable"


def test_calm_idle_is_half_the_weight_of_plain_hard() -> None:
    qs = _year_questions("positive", "negative")
    calm = score_calibration(
        qs, [FeedbackAnswer(question_id=q.id, overall_rating=CALM_IDLE) for q in qs], _yongsin(),
    )
    hard = score_calibration(
        qs, [FeedbackAnswer(question_id=q.id, overall_rating="negative") for q in qs], _yongsin(),
    )
    assert calm.model_scores[_B] * 2 == hard.model_scores[_B]


def test_neutral_year_still_carries_no_information() -> None:
    # 반례: '그럭저럭이었다'(neutral)는 종전대로 0점·분모 제외 — 평온·무사와 구분된다.
    qs = _year_questions("positive", "negative")
    answers = [FeedbackAnswer(question_id=q.id, overall_rating="neutral") for q in qs]
    res = score_calibration(qs, answers, _yongsin())
    assert res.status == "uncertain" and res.evidence_count == 0
    assert res.model_scores == {_A: 0.0, _B: 0.0}


def test_calm_idle_against_volatile_expectation_is_not_counted() -> None:
    # 변동을 예상한 해석과 평온했다는 체감은 맞는 것이 아니다 — 가점도 분모도 없다.
    qs = _year_questions("mixed", "volatile")
    answers = [FeedbackAnswer(question_id=q.id, overall_rating=CALM_IDLE) for q in qs]
    res = score_calibration(qs, answers, _yongsin())
    assert res.model_scores == {_A: 0.0, _B: 0.0} and res.evidence_count == 0
    # 반례: 세게 겪은 해(힘들었다)는 종전대로 혼재·변동 기대에 가점된다.
    hard = score_calibration(
        qs, [FeedbackAnswer(question_id=q.id, overall_rating="negative") for q in qs], _yongsin(),
    )
    assert hard.model_scores[_A] == 2.0 and hard.model_scores[_B] == pytest.approx(1.2)


def test_overall_rating_is_used_when_every_event_did_not_occur() -> None:
    # '아무 일도 없었다' 해의 실제 입력 형태: 사건은 전부 '그런 일 없었다', 전체 체감은 평온.
    qs = [
        q.model_copy(update={"expected_effect_by_model": {_A: "positive", _B: "negative"}})
        for q in _event_questions(4)
    ]
    answers = [
        FeedbackAnswer(question_id=q.id, event_ratings=_all("not_occurred"),
                       overall_rating=CALM_IDLE)
        for q in qs
    ]
    res = score_calibration(qs, answers, _yongsin())
    assert res.model_scores == {_A: -2.0, _B: 2.0} and res.selected_model == _B
    assert res.status == "uncertain"  # 평온한 해만으로는 확정하지 않는다


# ── 결과 설명 ────────────────────────────────────────────────────────────────


def test_summary_explains_how_the_new_answers_were_read() -> None:
    qs = _event_questions()
    res = score_calibration(
        qs, [FeedbackAnswer(question_id=q.id, event_ratings=_all(HARD_GROWTH)) for q in qs],
        _yongsin(),
    )
    line = res.user_summary[1]
    assert "힘들었지만 얻은 게 있었다" in line and "용·희신" in line
    assert "평온했고 별일 없었다" not in line  # 고르지 않은 답은 언급하지 않는다
    yq = _year_questions("positive", "negative")
    res2 = score_calibration(
        yq, [FeedbackAnswer(question_id=q.id, overall_rating=CALM_IDLE) for q in yq], _yongsin(),
    )
    assert any("평온했고 별일 없었다" in s and "약한 신호" in s for s in res2.user_summary)


def test_summary_has_no_extra_line_for_plain_answers() -> None:
    qs = _event_questions()
    res = score_calibration(
        qs, [FeedbackAnswer(question_id=q.id, event_ratings=_all("positive")) for q in qs],
        _yongsin(),
    )
    assert len(res.user_summary) == 2 and "읽었어요" not in " ".join(res.user_summary)


# ── 현실 신호 캘리브레이션(저장 모델 공용) ────────────────────────────────────────


def test_reality_calibration_models_accept_the_new_ratings() -> None:
    ans = RealityCalibrationYearAnswer(
        year=2020,
        occurred=[OccurredEvent(event_key="career_change", experience=HARD_GROWTH)],
        overall_rating=CALM_IDLE,
        domain_ratings={"career": HARD_GROWTH},
    )
    assert ans.occurred[0].experience == HARD_GROWTH and ans.overall_rating == CALM_IDLE
