"""오늘의 운세 카드 — 쪽을 먼저 가르고 그 안에서 확률 순으로 고르는 계약(2027-01-01).

채팅·리포트의 '묻는 쪽 가르기'(docs/06 부록)와 같은 원칙이 카드 세 칸에 이미 서 있음을 지킨다.
좋은 칸은 좋은 사건 가운데, 주의 칸은 주의 사건 가운데 확률이 가장 높은 것이다 — 확률이 더 높은
반대쪽 사건이 그 칸에 서지 않는다(규격 docs/17 §55).
"""

from __future__ import annotations

from saju_engines.daily_ilju_fortune import _ScoredEvent, _select_slots


def _event(
    key: str, domain: str, valence: str, probability: int, slots: tuple[str, ...],
) -> _ScoredEvent:
    """합성 사건 한 건 — 선별에 쓰이는 값만 채운다."""
    return _ScoredEvent(
        event_key=key,
        domain=domain,
        valence=valence,
        slots=slots,
        headline_slots=slots,
        synonym_group=None,
        activation=probability / 100,
        probability=probability,
        supporting_groups=1,
        contradiction=0.0,
    )


def _pool() -> list[_ScoredEvent]:
    """주의 사건의 확률이 좋은 사건보다 모두 높은 날."""
    return [
        _event("caution_money", "money", "caution", 90, ("caution",)),
        _event("caution_love", "love", "caution", 85, ("caution",)),
        _event("good_work", "work", "good", 60, ("good", "support")),
        _event("good_love", "love", "good", 55, ("good", "support")),
        _event("good_health", "health", "good", 40, ("good", "support")),
    ]


def test_good_slot_is_top_probability_among_good_only() -> None:
    """좋은 칸 — 확률이 더 높은 주의 사건이 있어도 좋은 사건 가운데 최고 확률이 선다."""
    good, _caution, _support = _select_slots(_pool(), "seed")
    assert good.valence == "good"
    assert good.event_key == "good_work"


def test_caution_slot_is_top_probability_among_caution_only() -> None:
    """주의 칸 — 주의 사건 가운데 확률이 가장 높은 것."""
    _good, caution, _support = _select_slots(_pool(), "seed")
    assert caution.valence == "caution"
    assert caution.event_key == "caution_money"


def test_low_probability_good_day_still_fills_good_slot_with_good_event() -> None:
    """좋은 사건의 확률이 낮은 날에도 좋은 칸은 좋은 사건으로 채운다(반대쪽으로 메우지 않는다)."""
    pool = [
        _event("caution_money", "money", "caution", 95, ("caution",)),
        _event("caution_work", "work", "caution", 94, ("caution",)),
        _event("good_love", "love", "good", 10, ("good", "support")),
        _event("good_health", "health", "good", 8, ("good", "support")),
    ]
    good, caution, support = _select_slots(pool, "seed")
    assert (good.valence, caution.valence) == ("good", "caution")
    assert good.event_key == "good_love"
    assert support.event_key not in {good.event_key, caution.event_key}
