"""연도를 명시한 질문의 달 후보 — 그 해 열두 달에서 고른다(2027-01-01 실답 교정).

실답: 2026-12-31 에 "27년 재물운은 어때?"를 물으니 답이 1월 중심으로 쓰였고, 이어 물은 연애운·
건강운 답에도 "1월에는 재물·계약 신호가 매우 강하게"가 붙었다. 연도 명시 갈래가 그 해 달별
점수를 월별 요약 표에만 쓰고 후보 목록에는 넣지 않아, 올해 월운(올해 2월 ~ 다음 해 1월)에 걸친
2027-01 한 달만 달 후보로 남은 것이 원인이다. 반례가 있는 단언만 둔다(LLM 미호출 dry-run).
"""

from __future__ import annotations

import re
from datetime import date
from types import SimpleNamespace
from typing import cast

from saju_api.services import chat_service
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.conversation import TimeExclusion
from saju_shared_types.events import EventCandidate

_TODAY = date(2026, 12, 31)
# 庚申 丁亥 己亥 己巳 — 실답이 나온 명식.
_BIRTH = BirthInput(
    calendar_type="solar", birth_date=date(1980, 11, 22), birth_time="09:40",
    birth_place_name="서울", gender="male", reference_date=_TODAY,
)
_CAND_RE = re.compile(r"^재물 변화 @ (\d{4}-\d{2})\(", re.MULTILINE)
_OTHER_HEAD = "[같은 기간 다른 영역 신호 — 엔진 확정]"


def _prompt(question: str) -> str:
    """질문 하나의 dry-run 프롬프트 전문."""
    return chat_service.chat(_BIRTH, question, today=_TODAY, dry_run=True).prompt_preview or ""


def _wealth_months(text: str, year: int) -> list[str]:
    """메인 후보로 실린 그 해의 재물 변화 달(실린 순서)."""
    return [m for m in _CAND_RE.findall(text) if m.startswith(f"{year}-")]


def test_next_year_question_carries_months_across_the_year() -> None:
    text = _prompt("27년 재물운은 어때?")
    months = _wealth_months(text, 2027)
    # 종전에는 2027-01 하나뿐이었다 — 이제 그 해 열두 달에서 고른 다섯 달이 실린다.
    assert len(months) == 5 and months != ["2027-01"]
    # 그 해 재물 변화 점수가 가장 높은 달(12월)이 목록에 있다.
    assert "2027-12" in months and any(m >= "2027-02" for m in months)
    # 다른 영역 신호도 1월에 묶이지 않는다.
    other = next(ln for ln in text.split("\n") if ln.startswith(_OTHER_HEAD))
    assert "@ 2027-" in other and "@ 2027-01" not in other


def test_year_after_next_gets_month_candidates_too() -> None:
    # 2028년은 기본 월운(2026-02 ~ 2027-01)에 한 달도 걸치지 않아 종전에는 달 후보가 없었다.
    months = _wealth_months(_prompt("28년 재물운은 어때?"), 2028)
    assert len(months) >= 3 and len(set(months)) == len(months)


def test_single_month_question_stays_on_that_month() -> None:
    # 반례: 달 하나를 물으면 그 달만 — 연도 명시 갈래의 보강이 번지지 않는다.
    text = _prompt("2027년 3월 재물운은 어때?")
    assert set(_wealth_months(text, 2027)) <= {"2027-03"}


def _cand(event_key: str, period: str) -> EventCandidate:
    """보조 함수가 읽는 두 필드(event_key·period)만 가진 대역 후보."""
    return cast("EventCandidate", SimpleNamespace(event_key=event_key, period=period))


def test_helper_adds_only_new_months_of_the_target_year_in_range() -> None:
    scored = [
        _cand("wealth_change", "2027-01"),  # 이미 목록에 있다
        _cand("wealth_change", "2027-02"),
        _cand("job_change", "2027-02"),
        _cand("wealth_change", "2027-07"),
        _cand("wealth_change", "2028-01"),  # 그 해 세운의 끝 달이지만 달력으로는 다음 해다
        _cand("wealth_change", "2027"),  # 연 후보는 이 함수가 더하지 않는다
    ]
    existing = [_cand("wealth_change", "2027-01"), _cand("wealth_change", "2027")]
    added = chat_service._target_year_month_candidates(
        scored, 2027, existing, start="2027", end="2027",
    )
    assert [(c.event_key, c.period) for c in added] == [
        ("wealth_change", "2027-02"), ("job_change", "2027-02"), ("wealth_change", "2027-07"),
    ]
    # 질문 기간이 상반기면 그 안의 달만 더한다.
    half = chat_service._target_year_month_candidates(
        scored, 2027, existing, start="2027-01", end="2027-06",
    )
    assert {c.period for c in half} == {"2027-02"}


def test_helper_drops_excluded_years() -> None:
    scored = [_cand("wealth_change", "2027-02")]
    kept = chat_service._target_year_month_candidates(
        scored, 2027, [], start="2027", end="2027",
    )
    assert len(kept) == 1
    dropped = chat_service._target_year_month_candidates(
        scored, 2027, [], start="2027", end="2027",
        exclusions=[TimeExclusion(start_year=2027, end_year=2027)],
    )
    assert dropped == []
