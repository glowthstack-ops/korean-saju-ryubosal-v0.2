"""지난 날 운세 질문의 시점 이해(2026-12-03 데굴님 실답).

실답 결함(오늘=12월 3일):
- "어제 내 운세는 어땠어?" — 시점 해석기가 '어제'를 몰라 시점이 비었고, 직전 턴의 12월 16일을
  승계해 그날로 답했다.
- "12월 2일 운세는 어땠어?" — 과거 표지가 '어땠'을 못 찾아, 연도 없는 지난 날짜를 내년으로 넘기는
  규칙이 2027-12-02(364일 뒤)로 답하게 했다.

데굴님 결정
- A. "어제의 면접은 어제 일어난 사건의 결과를 물어보는 거잖아. 그렇다면 그 어제를 시점으로 잡는게
  맞지." — 사건 보고의 '어제'도 시점이다.
- B. "현재시점 전후로 가장 가까운 12월 2일을 찾아주는게 맞지." — 연도 없는 'N월 N일'은 오늘 전후로
  가장 가까운 그 날짜(계획 표지가 있으면 종전대로 다가오는 쪽).

성공 조건
- 어제·그제·그저께가 그 날 하루로 잡히고, '엊그제'·'그제서야'는 날짜가 아니다.
- '어땠어·좋았어·어떻게 됐나'가 과거 표지다. 맞장구('알았어,'·'됐어,')와 소원('좋았으면')은 아니다.
- 연도 없는 날짜: 중립=가장 가까운 날, 계획 표지=다가오는 날, 과거 표지=지난 날은 그대로·아직
  오지 않은 날은 한 해 전과 견줘 가까운 쪽.
- 이미 지난 특정일은 '그 날 할 일' 대신 '그 날 흐른 기운'을 묻는 지시문을 받는다.

테스트 명식은 가상 생년월일이다.
"""

from __future__ import annotations

from datetime import date

import pytest

from saju_api.services import chat_service
from saju_engines.query_parser import parse_message
from saju_engines.time_parser import _PAST_TENSE_RE, DAY_WORD_OFFSETS
from saju_shared_types.birth_input import BirthInput

_TODAY = date(2026, 12, 3)


def _window(text: str, today: date = _TODAY, prev=None) -> tuple[str | None, str | None] | None:
    """parse_message 의 첫 intent 시점 창 (start, end)."""
    pm = parse_message(text, today, prev_intent=prev)
    tr = pm.intents[0].time_range
    return None if tr is None else (tr.start, tr.end)


# ── 실답 3턴 ────────────────────────────────────────────────────────────────


def test_live_three_turns_resolve_to_the_asked_days() -> None:
    first = parse_message("12월 16일 운세를 알려줘", _TODAY).intents[0]
    assert (first.time_range.start, first.time_range.end) == ("2026-12-16", "2026-12-16")
    # 직전 턴이 12월 16일이어도 '어제'는 어제다(종전: 시점 없음 → 12월 16일 승계).
    assert _window("어제 내 운세는 어땠어?", prev=first) == ("2026-12-02", "2026-12-02")
    # 종전: 2027-12-02.
    assert _window("12월 2일 운세는 어땠어?", prev=first) == ("2026-12-02", "2026-12-02")


# ── 어제·그제·그저께 ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(("text", "day"), [
    ("어제 운세 알려줘", "2026-12-02"),
    ("그제 운세는?", "2026-12-01"),
    ("그저께 운세 어땠어", "2026-12-01"),
    ("어제는?", "2026-12-02"),
    # 사건 보고의 어제도 시점(데굴님 A).
    ("어제 면접 봤는데 붙을까?", "2026-12-02"),
    ("오늘 집이 팔렸어. 어제 계약한 거 잘한 걸까?", "2026-12-02"),
    # 앞 순서가 우선 — 보고 절의 어제보다 오늘 운세 요청.
    ("어제 계약했는데 오늘 운세는?", "2026-12-03"),
])
def test_past_day_words(text: str, day: str) -> None:
    assert _window(text) == (day, day)


@pytest.mark.parametrize(
    "text", ["엊그제 면접 봤는데 붙을까?", "그제서야 알았어", "그제야 마음이 놓였어"]
)
def test_vague_or_adverbial_geuje_is_not_a_date(text: str) -> None:
    assert _window(text) is None


def test_past_day_words_share_narration_vocabulary() -> None:
    assert DAY_WORD_OFFSETS["어제"] == -1 and DAY_WORD_OFFSETS["그제"] == -2
    assert chat_service._relative_day_label(date(2026, 12, 1), _TODAY) == "그제"


def test_past_day_evaluation_routes_like_today() -> None:
    pm = parse_message("어제 계약한 거 잘한 결정일까?", _TODAY)
    assert pm.intents[0].query_type.value == "date_recommendation"


# ── 과거 표지 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("text", [
    "어땠어", "어땠나요", "어땠는지", "좋았어", "괜찮았어", "별로였어", "어떻게 됐나요",
])
def test_past_tense_marker_forms(text: str) -> None:
    assert _PAST_TENSE_RE.search(text)


@pytest.mark.parametrize("text", ["알았어", "됐어", "됐고", "좋았으면", "됐으면", "괜찮아"])
def test_not_past_tense_markers(text: str) -> None:
    assert not _PAST_TENSE_RE.search(text)


# ── 연도 없는 'N월 N일'(데굴님 B) ────────────────────────────────────────────


@pytest.mark.parametrize(("text", "today", "day"), [
    # 중립 — 오늘 전후로 가장 가까운 그 날짜.
    ("12월 2일 운세 알려줘", _TODAY, "2026-12-02"),
    ("12/2 운세", _TODAY, "2026-12-02"),
    ("11월 2일 운세 알려줘", _TODAY, "2026-11-02"),
    ("1월 5일 운세", _TODAY, "2027-01-05"),
    ("6월 4일 운세 알려줘", _TODAY, "2026-06-04"),  # 182일 전 < 183일 뒤
    ("6월 2일 운세 알려줘", _TODAY, "2027-06-02"),  # 184일 전 > 181일 뒤
    ("12월 30일 운세 알려줘", date(2027, 1, 3), "2026-12-30"),
    # 과거 표지 — 지난 날짜는 그대로, 아직 오지 않은 날짜는 그 날과 한 해 전 중 가까운 쪽.
    ("12월 2일이 좋았어?", _TODAY, "2026-12-02"),
    ("12월 2일은 어떻게 됐나요", _TODAY, "2026-12-02"),
    ("12월 30일 운세 어땠어?", date(2027, 1, 3), "2026-12-30"),
    ("12월 30일 운세 어땠어?", _TODAY, "2026-12-30"),
    # '되었어'는 결정의 과거형 — 8일 뒤 7월 4일이 한 해 전보다 가깝다.
    ("7월 4일에 서울 중구로 이사가게 되었어", date(2026, 6, 26), "2026-07-04"),
    ("6/17에 계약했는데", _TODAY, "2026-06-17"),
    # 계획 표지 — 다가오는 날(종전 그대로).
    ("12월 1일에 이사하려고", _TODAY, "2027-12-01"),
    ("12월 1일에 이사해도 될까?", _TODAY, "2027-12-01"),
    ("12월 30일에 이사해도 될까?", date(2027, 1, 3), "2027-12-30"),
    ("1월 5일이 좋았으면 좋겠다", _TODAY, "2027-01-05"),
    # 맞장구('알았어,'·'됐어,')는 과거 표지가 아니다.
    ("알았어, 1월 5일 운세는?", _TODAY, "2027-01-05"),
    ("됐어, 1월 5일 운세는?", _TODAY, "2027-01-05"),
])
def test_yearless_date_picks_nearest(text: str, today: date, day: str) -> None:
    assert _window(text, today) == (day, day)


def test_yearless_dates_in_one_question_stay_together() -> None:
    # 종전: 12-05 와 2027-12-01 로 한 해가 갈라졌다.
    pm = parse_message("12월 1일과 12월 5일 운세", _TODAY)
    assert pm.intents[0].time_range.dates == ["2026-12-01", "2026-12-05"]


def test_schedule_anchor_uses_the_same_year_rule() -> None:
    pm = parse_message("발표는 12월 1일", _TODAY)
    assert [a.date for a in pm.intents[0].time_range.anchor_dates] == ["2026-12-01"]


def test_leap_day_after_leap_year_does_not_crash() -> None:
    # 종전: 2028-03-01 에 '2월 29일 운세'가 다음 해 2월 29일을 만들다 ValueError.
    assert _window("2월 29일 운세", date(2028, 3, 1)) == ("2028-02-29", "2028-02-29")


def test_bare_day_of_month_keeps_upcoming_rule() -> None:
    # 월 생략 날은 한 달 간격이라 가장 가까운 날이 지난 날이 되기 쉽다 — 종전 규칙(다가오는 날)
    # 유지.
    assert _window("28일 오전 필기 시험") == ("2026-12-28", "2026-12-28")
    assert _window("1일에 이사 어때") == ("2027-01-01", "2027-01-01")


# ── 지난 특정일 지시문 ───────────────────────────────────────────────────────


def _prompt(question: str) -> str:
    birth = BirthInput(
        birth_date=date(1990, 3, 10), birth_time="10:00:00", birth_place_name="서울",
        gender="female",
    )
    return chat_service.chat(birth, question, today=_TODAY, dry_run=True).prompt_preview or ""


def test_past_day_gets_past_focus_and_today_keeps_action_focus() -> None:
    past = _prompt("12월 2일 운세 알려줘")
    assert chat_service._SINGLE_DAY_FOCUS_PAST in past
    assert chat_service._SINGLE_DAY_FOCUS_AHEAD not in past
    assert "2026-12-02 = 기준 시점 대비 어제" in past
    today = _prompt("오늘 운세")
    assert chat_service._SINGLE_DAY_FOCUS_AHEAD in today
    assert chat_service._SINGLE_DAY_FOCUS_PAST not in today
