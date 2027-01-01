"""용·희신 겹침(과함) 표지 — 태과 기둥의 사건 후보를 '유리'가 아니라 '섞임'으로(2027-01-01).

운 등급은 천간·지지가 같은 용·희신 오행인 기둥을 '용신 태과'로 읽는데 사건 후보는 가장 높은
유리값으로 읽어, 한 입력에 "과한 운"과 "결과가 유리한 달"이 나란히 실렸다. 유불리 값·점수·순위는
그대로 두고 표지와 쪽 분류만 바꾼다(doc/WORKLOG.md 2027-01-01 '용·희신 겹침').

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

from types import SimpleNamespace

import pytest
from saju_manse_analysis.luck import luck_cycles

from saju_engines import asked_side, period_v2_config
from saju_engines import counseling_arbiter as ca
from saju_engines.candidate_semantics import (
    OVERFLOW_MARKER,
    OVERFLOW_NOTE,
    candidate_semantics,
    ganji_result_nuance,
    period_overflow,
)
from saju_shared_types.llm_input import LlmEventCandidate

# 용신 土 · 희신 火 · 기신 木 · 구신 水 · 한신 金.
_FAV = {"土": "용신", "火": "희신", "木": "기신", "水": "구신", "金": "한신"}


@pytest.fixture(autouse=True)
def _defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """로컬 `.env` 값과 무관하게 기본값(표지 ON·태과 규칙 flip·적용 범위 all)에서 본다."""
    monkeypatch.setattr(period_v2_config, "OVERFLOW_NUANCE_ENABLED", True)
    monkeypatch.setattr(luck_cycles, "YONGSIN_OVERFLOW_MODE", "flip")
    monkeypatch.setattr(luck_cycles, "YONGSIN_OVERFLOW_GROUPS", frozenset({"all"}))


@pytest.mark.parametrize(
    ("ganji", "want"),
    [
        ("戊戌", True),   # 용신 오행이 천간·지지에 겹침
        ("丙午", True),   # 희신 오행이 겹침
        ("丁酉", False),  # 천간만 희신
        ("庚戌", False),  # 지지만 용신
        ("甲寅", False),  # 기신 오행이 겹친 기둥은 이 표지의 대상이 아니다
        ("庚申", False),  # 한신 오행이 겹친 기둥도 아니다
    ],
)
def test_period_overflow_needs_the_same_useful_element_on_both_glyphs(
    ganji: str, want: bool,
) -> None:
    assert period_overflow(ganji, _FAV, "己") is want


def test_period_overflow_guards() -> None:
    """역할이 없거나 간지가 두 글자가 아니면 성립하지 않는다."""
    assert period_overflow("戊戌", None, "己") is False
    assert period_overflow("戊戌", {}, "己") is False
    assert period_overflow("戊", _FAV, "己") is False
    assert period_overflow("가나", _FAV, "己") is False
    # 일간을 넘기지 않아도(적용 범위 all) 성립한다.
    assert period_overflow("戊戌", _FAV) is True


def test_flag_off_keeps_the_legacy_reading(monkeypatch: pytest.MonkeyPatch) -> None:
    """`SAJU_OVERFLOW_NUANCE_ENABLED=false` 면 표지를 만들지 않는다."""
    monkeypatch.setattr(period_v2_config, "OVERFLOW_NUANCE_ENABLED", False)
    assert period_overflow("戊戌", _FAV, "己") is False
    cand = SimpleNamespace(signals=[])
    assert candidate_semantics(cand, "戊戌", _FAV, "己") == ("", "", False)  # type: ignore[arg-type]


def test_nuance_returns_the_overflow_category_first() -> None:
    assert ganji_result_nuance("土", "土", "용신", _FAV, overflow=True) == (
        OVERFLOW_MARKER, OVERFLOW_NOTE, "overflow",
    )
    # 반례 — 넘기지 않으면 같은 기둥은 아무 표지도 받지 않는다(종전 동작).
    assert ganji_result_nuance("土", "土", "용신", _FAV) == ("", "", "")
    # 확정 표현을 싣지 않는다 — '도움으로만 읽지 말 것'까지만.
    assert "도움으로만 읽지 말 것" in OVERFLOW_NOTE and "불리" not in OVERFLOW_NOTE


def test_candidate_semantics_marks_the_overflow_pillar_only() -> None:
    cand = SimpleNamespace(signals=[])
    assert candidate_semantics(cand, "戊戌", _FAV, "己") == (  # type: ignore[arg-type]
        "overflow", OVERFLOW_NOTE, False,
    )
    assert candidate_semantics(cand, "丁酉", _FAV, "己")[0] != "overflow"  # type: ignore[arg-type]


def test_side_counts_the_overflow_month_as_mixed_not_favorable() -> None:
    good = SimpleNamespace(period="2026-10", score=95, favorability=1.0, quality="")
    bad = SimpleNamespace(period="2026-10", score=95, favorability=-1.0, quality="")
    assert asked_side.side_with_nuance(good, "") == asked_side.POS
    assert asked_side.side_with_nuance(good, "overflow") == asked_side.NEUTRAL
    # 불리 쪽 후보는 그대로 불리다(표지가 유리로 끌어올리지 않는다).
    assert asked_side.side_with_nuance(bad, "overflow") == asked_side.NEG


def _cand(**kw: object) -> LlmEventCandidate:
    base: dict[str, object] = dict(
        event_key="job_gain", event_ko="구직·채용 국면", period="2026-10", ganji="戊戌",
        daewoon_context="", score=90, confidence="medium", polarity="neutral",
        activation=90.0, favorability=1.0,
    )
    base.update(kw)
    return LlmEventCandidate(**base)  # type: ignore[arg-type]


def test_outcome_outlook_is_workable_not_favorable() -> None:
    """유리 대역이어도 겹침 달은 '유리'로 올리지 않는다 — 불리로 내리지도 않는다."""
    assert ca.build_counseling(_cand()).outcome_outlook == "favorable"
    assert ca.build_counseling(_cand(result_nuance="overflow")).outcome_outlook == "workable"
    assert ca.build_counseling(
        _cand(result_nuance="overflow", favorability=-1.0),
    ).outcome_outlook == "adverse"
