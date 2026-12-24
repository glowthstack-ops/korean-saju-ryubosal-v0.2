"""12신살 관점의 로또 풀이 — 대화 프롬프트 배선(2026-12-24).

줄의 내용 규칙은 `tests/unit/test_windfall_sinsal_20261224.py` 가 고정한다. 여기서는 그 줄이
로또·횡재 질문의 프롬프트에만 실리는지, 달·방향 질문에서 어떻게 달라지는지 본다(LLM 미호출
dry-run).
"""

from __future__ import annotations

from datetime import date

import pytest

from saju_api.services import chat_service
from saju_engines import period_v2_config
from saju_engines import windfall_condition as wc
from saju_engines import windfall_sinsal as ws
from saju_shared_types.birth_input import BirthInput

_TODAY = date(2026, 12, 24)
_DIRECTIVE_HEAD = "[로또 구입 방향 — 답 구성]"


def _birth(d: date, hhmm: str) -> BirthInput:
    return BirthInput(
        calendar_type="solar", birth_date=d, birth_time=hhmm, birth_place_name="서울",
        gender="male", reference_date=_TODAY,
    )


# 丙寅 甲午 丁未 庚戌 — 일지 未: 천살 대운 戊戌(2018–2028) 안.
_IN = _birth(date(1986, 7, 2), "21:30")
# 庚申 丁亥 己亥 己巳 — 일지 亥: 戌 대운이 100세 안에 없다.
_NONE = _birth(date(1980, 11, 22), "09:40")


def _prompt(birth: BirthInput, question: str) -> str:
    """질문 하나의 dry-run 프롬프트 전문."""
    return chat_service.chat(birth, question, today=_TODAY, dry_run=True).prompt_preview or ""


@pytest.mark.parametrize("question", [
    "나 로또 당첨될 수 있을까?",
    "복권은 몇 년도에 사는 게 좋아?",
])
def test_windfall_questions_carry_the_sinsal_lines_once(question: str) -> None:
    text = _prompt(_IN, question)
    assert text.count(ws.HEADER_MARK) == 1
    assert text.index(wc.HEADER_MARK) < text.index(ws.HEADER_MARK)  # 횡재 조건 블록 뒤
    assert "- 천살 대운: 戊戌(2018–2028년 · 32세부터)" in text
    assert "- 구입 방향: 사는 곳에서 동남동쪽(辰 방향 · 반안살)" in text
    assert _DIRECTIVE_HEAD not in text  # 방향을 묻지 않았다


def test_day_pick_question_keeps_the_direction_line() -> None:
    """날을 고르는 질문 — 대운·세운 줄은 빼도 구입 방향 줄은 싣는다."""
    text = _prompt(_IN, "이번주 로또 사기 좋은 날 알려줘")
    assert text.count(ws.HEADER_MARK) == 1
    assert "- 구입 방향: 사는 곳에서 동남동쪽" in text
    assert ws.MONTH_MARK not in text


def test_month_question_marks_the_mangsin_month() -> None:
    text = _prompt(_IN, "이후 12개월 중 로또 될 가능성이 높은 달을 알려줘")
    assert "- 망신 달: 2027-02(월운 지지 寅)" in text
    assert text.count(ws.MONTH_MARK) == 1
    row = next(x for x in text.splitlines() if x.startswith("- 2027-02 "))
    assert row.endswith(ws.MONTH_MARK)
    assert text.count(wc.MONTH_PICK_MARK) == 1  # 달 고르기 줄은 그대로 하나


def test_direction_question_gets_the_answer_frame_only_inside_the_daewoon() -> None:
    question = "로또는 어느 방향에서 사는 게 좋아?"
    inside = _prompt(_IN, question)
    assert inside.count(_DIRECTIVE_HEAD) == 1
    assert inside.index(ws.HEADER_MARK) < inside.index(_DIRECTIVE_HEAD)
    # 반례 — 천살 대운이 아닌 명식은 종전 방향 답 그대로(풀이 줄도 지시도 없다).
    outside = _prompt(_NONE, question)
    assert ws.HEADER_MARK not in outside
    assert _DIRECTIVE_HEAD not in outside


@pytest.mark.parametrize("question", [
    "2027년 재물운 어때?",
    "내년에 이직할 수 있을까?",
])
def test_other_questions_do_not_carry_the_lines(question: str) -> None:
    assert ws.HEADER_MARK not in _prompt(_IN, question)


def test_chart_without_a_view_carries_no_lines() -> None:
    text = _prompt(_NONE, "나 로또 당첨될 수 있을까?")
    assert wc.HEADER_MARK in text  # 횡재 조건 블록은 그대로
    assert ws.HEADER_MARK not in text


def test_flag_off_removes_the_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "WINDFALL_SINSAL_ENABLED", False)
    text = _prompt(_IN, "로또는 어느 방향에서 사는 게 좋아?")
    assert ws.HEADER_MARK not in text
    assert _DIRECTIVE_HEAD not in text
