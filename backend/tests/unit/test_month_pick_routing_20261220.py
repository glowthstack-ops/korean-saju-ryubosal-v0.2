"""달을 묻는 질문의 라우팅 교정(2026-12-20 실답: 로또 '달' 질문에 그 주의 날짜로 답함).

세 가지를 고정한다 — ① '가능성이 높은 달' 꼴도 달 입도 질문이다 ② 첫머리의 '이후 N개월'은
오늘부터의 기간이다 ③ 달을 고르는 질문은 한 달 이하의 직전 창을 잇지 않는다(한 달보다 넓은 창은
그 안에서 달을 고르는 질문이라 잇는다). 반례가 있는 단언만 둔다.
"""

from __future__ import annotations

from datetime import date

import pytest

from saju_api.services.chat_service import _timing_granularity
from saju_engines.conversation import ConversationEngine, _window_within_one_month
from saju_engines.time_parser import parse_time, timing_granularity
from saju_shared_types.conversation import ConversationState
from saju_shared_types.intent import Domain, Granularity, IntentJson, QueryType, TimeRange

_TODAY = date(2026, 12, 20)
_WEEK_DAY_Q = "이번주 로또사기 좋은 날을 알려줘"


# ── ① 달·날 입도 표지 ────────────────────────────────────────────────


@pytest.mark.parametrize(("question", "gran"), [
    ("로또 될 가능성이 높은 달을 알려줘", "month"),
    ("당첨 확률이 가장 큰 달은?", "month"),
    ("재물운이 강한 달 알려줘", "month"),
    ("합격 가능성이 제일 높은 날 알려줘", "day"),
    # 종전 표지는 그대로다.
    ("이직하기 좋은 달 추천해줘", "month"),
    ("개업하기 좋은 날 언제야?", "day"),
])
def test_likelihood_phrases_are_unit_pick_questions(question: str, gran: str) -> None:
    assert timing_granularity(question) == gran
    assert _timing_granularity(question) == gran  # 채팅 서비스는 같은 함수를 쓴다


@pytest.mark.parametrize("question", [
    "요즘 기온이 높은 날씨네, 올해 운세 어때?",  # 날씨
    "한 달 안에 취업될 가능성이 높아?",  # 기간 '한 달'
    "다음 달에 운이 좋아질까?",  # 시점 '다음 달'
    "가능성이 높은 건 어느 쪽이야?",  # 달·날이 없다
])
def test_unit_pick_counterexamples(question: str) -> None:
    assert timing_granularity(question) is None


# ── ② '이후 N개월' ───────────────────────────────────────────────────


def _span(text: str) -> tuple[str | None, str | None] | None:
    tr, _scope = parse_time(text, _TODAY, current_month_label="2026-12")
    return None if tr is None else (tr.start, tr.end)


@pytest.mark.parametrize(("text", "span"), [
    ("이후 12개월 중 로또 될 가능성이 높은 달을 알려줘", ("2026-12", "2027-11")),
    ("이후 3개월 재물운 어때?", ("2026-12", "2027-02")),
    ("그럼 이후 6개월은 어때?", ("2026-12", "2027-05")),
    ("오늘 이후 2년 흐름 알려줘", ("2026-12", "2028-11")),
    ("이후 두 달 재물운은?", ("2026-12", "2027-01")),
])
def test_leading_ihu_period_is_a_rolling_window_from_now(
    text: str, span: tuple[str, str],
) -> None:
    assert _span(text) == span
    assert _span(text.replace("이후", "앞으로")) == span  # '앞으로'와 같은 창이다


def test_ihu_with_a_deadline_marker_keeps_the_deadline_window() -> None:
    """'이후 3개월안에'는 종전대로 기한 창(오늘부터 90일)이다 — 달 창으로 바꾸지 않는다."""
    for text in ("이후 3개월안에 주의해야할게 있을까?", "이후 3개월 이내에 이직할까?"):
        tr, _scope = parse_time(text, _TODAY, current_month_label="2026-12")
        assert tr is not None
        assert (tr.start, tr.end, tr.end_offset_days) == ("2026-12-20", None, 90), text


def test_ihu_after_an_anchor_is_not_from_now() -> None:
    """앞말에 붙은 '이후'는 그 시점부터라는 뜻이다 — 오늘부터의 기간으로 읽지 않는다."""
    # 연도 뒤: 그 해부터의 창(C6c) 그대로.
    assert _span("2032년 이후 5년은 어때?") == ("2032", "2036")
    # 기간 뒤: 'N년 이후(부터)'의 시작 앵커(C8c) 그대로.
    assert _span("1년 이후 3개월은 어때?") == ("2027-12-01", None)
    # 사건 뒤: 오늘부터 6개월(2026-12~2027-05) 창으로 읽지 않는다.
    assert _span("이직 이후 6개월은 어때?") != ("2026-12", "2027-05")


# ── ③ 달 고르기 질문의 시점 승계 ──────────────────────────────────────


def _turns(*texts: str) -> list[IntentJson]:
    state = ConversationState(thread_id="t")
    engine = ConversationEngine()
    out: list[IntentJson] = []
    for text in texts:
        parsed, state, _res, _link = engine.process_turn(
            state, text, _TODAY, birth_year=1980, current_month_label="2026-12",
        )
        out.append(parsed.intents[0])
    return out


@pytest.mark.parametrize("follow_up", [
    "로또 될 가능성이 높은 달을 알려줘",
    "로또 사기 좋은 달은 몇 월이야?",
    "좋은 달은 없어?",
])
def test_month_pick_does_not_inherit_a_week_window(follow_up: str) -> None:
    first, second = _turns(_WEEK_DAY_Q, follow_up)
    assert first.time_range is not None and first.time_range.granularity is Granularity.DAY
    assert second.time_range is None  # 12개월 롤링 창은 채팅 서비스가 입도 질문으로 연다


def test_month_pick_does_not_inherit_a_single_day_or_single_month() -> None:
    month_q = "로또 될 가능성이 높은 달을 알려줘"
    assert _turns("12월 24일 로또 사도 돼?", month_q)[1].time_range is None
    assert _turns("이번 달 연애운 어때?", "그럼 고백하기 좋은 달은?")[1].time_range is None


def test_month_pick_inherits_a_window_wider_than_a_month() -> None:
    """'내년'·'앞으로 6개월' 뒤의 달 질문은 그 창 안에서 달을 고르는 질문이다."""
    year = _turns("내년 재물운 어때?", "로또 될 가능성이 높은 달을 알려줘")[1].time_range
    assert year is not None and (year.start, year.end) == ("2027", "2027")
    half = _turns("앞으로 6개월 재물운 어때?", "그 중 로또 될 가능성이 높은 달은?")[1].time_range
    assert half is not None and (half.start, half.end) == ("2026-12", "2027-05")


def test_own_period_wins_over_the_previous_week() -> None:
    """실답의 세 번째 질문 — 자체 기간('이후 12개월')이 있으면 그 기간이다."""
    third = _turns(
        _WEEK_DAY_Q, "로또 될 가능성이 높은 달을 알려줘",
        "이후 12개월 중 로또 될 가능성이 높은 달을 알려줘",
    )[2].time_range
    assert third is not None
    assert (third.granularity, third.start, third.end) == (Granularity.MONTH, "2026-12", "2027-11")


def test_day_pick_inside_the_week_still_inherits() -> None:
    """직전 택일 창에서 날을 고르는 후속은 종전대로 그 창을 잇는다(달 질문 가드와 무관)."""
    for follow_up in ("그럼 가장 좋은 날은 언제야?", "그 중에 하루만 골라줘"):
        tr = _turns(_WEEK_DAY_Q, follow_up)[1].time_range
        assert tr is not None and (tr.start, tr.end) == ("2026-12-20", "2026-12-26")


def test_month_follow_up_keeps_the_topic_but_not_the_day_pick_type() -> None:
    """택일 뒤의 달 질문 — 주제(횡재)는 잇고, 택일 유형은 잇지 않는다(이으면 날짜 표로 답한다)."""
    for follow_up in ("좋은 달은 없어?", "어느 달이 제일 좋아?"):
        first, second = _turns(_WEEK_DAY_Q, follow_up)
        assert first.query_type is QueryType.DATE_RECOMMENDATION
        assert second.query_type is QueryType.DOMAIN_ANALYSIS, follow_up
        assert (second.domain, second.event_key) == (first.domain, first.event_key), follow_up
        assert second.time_range is None, follow_up
    # 날을 묻는 후속은 종전대로 택일 유형과 그 주를 잇는다.
    day = _turns(_WEEK_DAY_Q, "좋은 날은 없어?")[1]
    assert day.query_type is QueryType.DATE_RECOMMENDATION
    assert day.time_range is not None and day.time_range.end == "2026-12-26"


def test_short_unit_pick_follow_up_stays_in_the_previous_domain() -> None:
    """분야 낱말 없는 짧은 달 질문은 직전 분야에서 달을 고르는 질문이다."""
    second = _turns("내년 재물운 어때?", "어느 달이 제일 좋아?")[1]
    assert second.domain is Domain.WEALTH
    assert second.time_range is not None and second.time_range.start == "2027"
    # 반례 — 분야 낱말이 있으면 그 분야로 간다 / 일반 운세 요청은 새 질문이다.
    assert _turns("내년 재물운 어때?", "이직하기 좋은 달은?")[1].domain is Domain.CAREER
    assert _turns(_WEEK_DAY_Q, "오늘 운세 좋은 날이야?")[1].domain is Domain.GENERAL


@pytest.mark.parametrize(("tr", "narrow"), [
    (TimeRange(type="relative", granularity=Granularity.DAY,
               start="2026-12-20", end="2026-12-26"), True),
    (TimeRange(type="absolute", granularity=Granularity.DAY,
               start="2026-12-24", end="2026-12-24"), True),
    (TimeRange(type="relative", granularity=Granularity.MONTH,
               start="2026-12", end="2026-12"), True),
    (TimeRange(type="relative", granularity=Granularity.MONTH,
               start="2026-12-20", end_offset_days=30), True),
    (TimeRange(type="relative", granularity=Granularity.MONTH,
               start="2026-12", end="2027-05"), False),
    (TimeRange(type="relative", granularity=Granularity.DAY,
               start="2026-12-20", end="2027-03-20"), False),
    (TimeRange(type="relative", granularity=Granularity.YEAR, start="2027", end="2027"), False),
    (TimeRange(type="relative", granularity=Granularity.MONTH,
               start="2026-12-20", end_offset_days=180), False),
    (TimeRange(type="relative", granularity=Granularity.MONTH, start="2027-06-01"), False),
    (TimeRange(type="open_when", granularity=Granularity.MONTH), False),
    (None, False),
])
def test_window_within_one_month(tr: TimeRange | None, narrow: bool) -> None:
    assert _window_within_one_month(tr) is narrow
