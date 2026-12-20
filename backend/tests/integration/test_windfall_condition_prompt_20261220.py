"""횡재 조건 대조 블록의 대화 프롬프트 배선(2026-12-20).

블록의 내용 규칙은 `tests/unit/test_windfall_condition_20261220.py` 가 고정한다. 여기서는
그 블록이 로또·횡재 질문의 프롬프트에만 한 번 실리는지 본다(LLM 미호출 dry-run).
"""

from __future__ import annotations

from datetime import date
from types import SimpleNamespace
from typing import Any

import pytest

from saju_api.services import chat_service
from saju_engines import windfall_condition as wc
from saju_shared_types.birth_input import BirthInput

_TODAY = date(2026, 12, 20)
_BIRTH = BirthInput(
    calendar_type="solar", birth_date=date(1980, 1, 3), birth_time="10:00",
    birth_place_name="서울", gender="male", reference_date=_TODAY,
)


def _prompt(question: str) -> str:
    """질문 하나의 dry-run 프롬프트 전문."""
    return chat_service.chat(_BIRTH, question, today=_TODAY, dry_run=True).prompt_preview or ""


@pytest.mark.parametrize("question", [
    "나 로또 당첨될 수 있을까?",
    "이번주 로또 사기 좋은 날 알려줘",
    "연금복권 사볼까 하는데 언제가 좋아?",
])
def test_windfall_questions_carry_the_block_once(question: str) -> None:
    text = _prompt(question)
    assert text.count(wc.HEADER_MARK) == 1
    block = text[text.index(wc.HEADER_MARK):]
    assert "\n원국 조건: ① 일간의 감당" in block
    # 원국 횡재 그릇 블록은 그대로 실린다(대체가 아니라 추가).
    assert "[원국 횡재 그릇" in text


@pytest.mark.parametrize("question", [
    "2027년 재물운 어때?",
    "내년에 이직할 수 있을까?",
    "장기 투자로 주식 수익 날까?",
])
def test_other_questions_do_not_carry_the_block(question: str) -> None:
    """일반 재물·직업·투자 운용 질문에는 싣지 않는다 — 횡재를 묻지 않은 질문이다."""
    assert wc.HEADER_MARK not in _prompt(question)


def test_flag_off_removes_the_block_from_the_prompt(monkeypatch: pytest.MonkeyPatch) -> None:
    from saju_engines import period_v2_config

    monkeypatch.setattr(period_v2_config, "WINDFALL_CONDITION_ENABLED", False)
    assert wc.HEADER_MARK not in _prompt("나 로또 당첨될 수 있을까?")


def _intent(start: str | None = None, end: str | None = None) -> Any:
    """`_wealth_trailing_years` 가 읽는 것(시점 범위)만 가진 의도 대역."""
    return SimpleNamespace(time_range=SimpleNamespace(start=start, end=end))


def test_trailing_years_follow_the_question_scope() -> None:
    """말미 재물 블록의 연도 — 질문 범위 → 연 단위 흐름 → 후보 기간 → 올해(입춘 기준) 순."""
    years = chat_service._wealth_trailing_years
    assert years(_intent("2028-03-01", "2029-12-31"), [2031], ["2027-05"], _TODAY) == [2028, 2029]
    assert years(_intent(), [2031, 2032], ["2027-05"], _TODAY) == [2031, 2032]
    assert years(_intent(), [], ["2027-05", "2030"], _TODAY) == [2027, 2030]
    assert years(_intent(), [], [], _TODAY) == [2026]
    # 상한을 넘는 긴 범위는 올해부터 앞 여섯 해만 본다(지난 해부터 세지 않는다).
    assert years(_intent("2020-03-01", "2040-12-31"), [], [], _TODAY) == list(range(2026, 2032))
