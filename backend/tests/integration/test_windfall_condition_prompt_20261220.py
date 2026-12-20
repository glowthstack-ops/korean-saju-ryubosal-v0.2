"""횡재 조건 대조 블록의 대화 프롬프트 배선(2026-12-20).

블록의 내용 규칙은 `tests/unit/test_windfall_condition_20261220.py` 가 고정한다. 여기서는
그 블록이 로또·횡재 질문의 프롬프트에만 한 번 실리는지 본다(LLM 미호출 dry-run).
"""

from __future__ import annotations

import re
from datetime import date
from types import SimpleNamespace
from typing import Any, cast

import pytest

from saju_api.services import chat_service
from saju_engines import windfall_condition as wc
from saju_engines.conversation_store import ConversationStore
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.conversation import ConversationState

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


# ── 2026-12-20 실답 교정: 날을 물으면 원국 줄만, 달을 물으면 달별 대조 ──────────────

#: 블록의 대운·세운 줄 머리(다른 블록의 '대운 壬辰(원국 대비 …' 줄과 구별된다).
_PERIOD_LINE_RE = re.compile(r"^(?:대운 \S+\(\d{4}–\d{4}년 · 천간|세운 \S+ \d{4}년\(천간)", re.M)
_ONCE_ONLY = "부담·손실·주의 이야기는 답 전체에서 한 번만"


def test_day_pick_question_carries_the_natal_line_only() -> None:
    """한 주 안의 날을 고르는 질문 — 대운·세운·달 줄은 답할 것이 아니라 싣지 않는다."""
    text = _prompt("이번주 로또 사기 좋은 날 알려줘")
    block = text[text.index(wc.HEADER_MARK):]
    assert "\n원국 조건: ① 일간의 감당" in block
    assert not _PERIOD_LINE_RE.search(block)
    assert wc.MONTH_PICK_MARK not in text
    # 반례 — 날을 고르는 질문이 아니면 대운·세운 줄이 실린다.
    other = _prompt("나 로또 당첨될 수 있을까?")
    assert _PERIOD_LINE_RE.search(other[other.index(wc.HEADER_MARK):])
    assert wc.MONTH_PICK_MARK not in other  # 달을 묻지 않았다


@pytest.mark.parametrize("question", [
    "로또 될 가능성이 높은 달을 알려줘",
    "이후 12개월 중 로또 될 가능성이 높은 달을 알려줘",
])
def test_month_question_carries_month_grades_once(question: str) -> None:
    text = _prompt(question)
    assert text.count(wc.MONTH_PICK_MARK) == 1
    assert "[월별 요약 — 2026-12–2027-11 12개월" in text
    block = text[text.index(wc.HEADER_MARK):]
    # 달 줄은 월별 요약의 달과 같은 열두 달이다(엔진 값 — LLM 이 달을 계산하지 않는다).
    assert len(re.findall(r"^- 20\d\d-\d\d \S\S\(천간 ", block, re.M)) == 12
    assert "[택일 결과" not in text


def test_lifestyle_windfall_directive_limits_the_warning_to_once() -> None:
    assert _ONCE_ONLY in _prompt("나 로또 당첨될 수 있을까?")
    assert _ONCE_ONLY not in _prompt("2027년 재물운 어때?")  # 횡재 질문 지시문에만 있다


class _MemStore:
    """DB 없는 스레드 저장소 대역 — chat() 이 쓰는 load/save/migrate/owner_of 만."""

    def __init__(self) -> None:
        self.states: dict[str, ConversationState] = {}

    def migrate(self) -> None:
        return None

    def load(self, thread_id: str) -> ConversationState | None:
        state = self.states.get(thread_id)
        return state.model_copy(deep=True) if state is not None else None

    def save(self, state: ConversationState, owner_id: str = "default") -> None:
        self.states[state.thread_id] = state.model_copy(deep=True)

    def owner_of(self, thread_id: str) -> str | None:
        return None


def test_three_turn_thread_answers_months_after_a_week_question() -> None:
    """실답 재현 — '이번 주 좋은 날' 뒤의 달 질문 둘이 그 주의 날짜 표로 답하지 않는다."""
    birth = BirthInput(
        calendar_type="solar", birth_date=date(1980, 11, 22), birth_time="09:40",
        birth_place_name="서울", gender="male", reference_date=_TODAY,
    )
    store = cast(ConversationStore, _MemStore())

    def turn(question: str) -> tuple[Any, str]:
        res = chat_service.chat(
            birth, question, today=_TODAY, dry_run=True, thread_id="t-lotto", store=store,
        )
        return res.intents[0], res.prompt_preview or ""

    first, text1 = turn("이번주 로또사기 좋은 날을 알려줘")
    assert first.time_range is not None and first.time_range.end == "2026-12-26"
    assert "[택일 결과 — 횡재 · 2026-12-20 – 2026-12-26" in text1
    assert wc.MONTH_PICK_MARK not in text1

    second, text2 = turn("로또 될 가능성이 높은 달을 알려줘")
    assert second.time_range is None or not second.time_range.start
    third, text3 = turn("이후 12개월 중 로또 될 가능성이 높은 달을 알려줘")
    assert third.time_range is not None
    assert (third.time_range.start, third.time_range.end) == ("2026-12", "2027-11")
    for text in (text2, text3):
        assert "[월별 요약 — 2026-12–2027-11 12개월" in text
        assert "[택일 결과" not in text
        assert "2026-12-20–2026-12-26) 일별 흐름" not in text
        assert text.count(wc.MONTH_PICK_MARK) == 1
    # 이 명식은 재성이 부담 오행이라 추천 달이 없다 — 받치는 달을 무난으로 싣는다.
    pick = next(ln for ln in text3.splitlines() if ln.startswith(wc.MONTH_PICK_MARK))
    assert "[추천] 없음" in pick and "[무난] 2027-07(천간·지지 모두 받침)" in pick
