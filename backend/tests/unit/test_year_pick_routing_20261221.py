"""해를 묻는 질문의 라우팅 교정(2026-12-21 실답: 12개월 달 질문 뒤 "그럼 횡재운이 있는 해는 있어?"에
같은 12개월의 달로 다시 답함).

네 가지를 고정한다 — ① '~는 해는 있어?'·'가능성이 높은 해' 꼴도 연 단위 시점 탐색이다 ② 현재
관형형 '-는' 뒤의 '해가 있어'는 지난 경험 절이 아니다 ③ 연 단위 탐색은 직전 달 창을 잇지 않는다
④ 횡재 사건의 연 단위 지평은 10년이고 그 창의 해가 표·횡재 조건 블록에 실린다(다른 주제는 5년).
반례가 있는 단언만 둔다.
"""

from __future__ import annotations

from datetime import date

import pytest

import saju_api.services.chat_service as cs
from saju_api.services.manse_service import calculate
from saju_engines import windfall_condition as wc
from saju_engines.conversation import ConversationEngine
from saju_engines.horizon import (
    YEAR_WHEN_SPAN_YEARS,
    YEAR_WHEN_WINDFALL_SPAN_YEARS,
    horizon_directive,
    resolve_horizon,
    year_when_span_years,
)
from saju_engines.pattern_transit import daewoon_ganji_by_year
from saju_engines.query_parser import parse_message
from saju_engines.time_parser import YEAR_WHEN_RE, parse_time
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.conversation import ConversationState
from saju_shared_types.intent import Granularity, IntentJson, QueryType

_TODAY = date(2026, 12, 21)
_MONTH_Q = "이후 12개월 중 로또 될 가능성이 높은 달을 알려줘"
_YEAR_Q = "그럼 횡재운이 있는 해는 있어?"
_B = BirthInput(
    calendar_type="solar", birth_date="1980-11-22", birth_time="09:40", birth_place_name="서울",
    gender="male", reference_date="2026-12-21",
)


# ── ① 해를 고르는 문형 ───────────────────────────────────────────────


@pytest.mark.parametrize("question", [
    "그럼 횡재운이 있는 해는 있어?",
    "횡재운 있는 해가 있을까",
    "로또 될 가능성이 높은 해를 알려줘",
    "당첨 확률이 가장 큰 해는 언제야?",
    "결혼운이 있는 해는 있어?",
    "돈 들어오는 해는?",
    "애 갖기 좋은 해가 언제야?",
    "이직하기 유리한 해 알려줘",
    "재물운이 좋은 연도는 언제야",
    "그럼 좋은 해도 있어?",
    # 종전 표지는 그대로다.
    "몇 년도에 횡재수가 있어?",
    "어느 해에 큰돈이 들어와?",
])
def test_year_pick_phrases_are_year_open_when(question: str) -> None:
    assert YEAR_WHEN_RE.search(question)
    tr, _scope = parse_time(question, _TODAY, current_month_label="2026-12")
    assert tr is not None and tr.type == "open_when" and tr.granularity is Granularity.YEAR
    assert parse_message(question, _TODAY).intents[0].query_type is QueryType.TIMING_SEARCH


@pytest.mark.parametrize("question", [
    "내년은 좋은 해야?",  # 서술어 꼴 — 시점이 이미 있는 평가 질문
    "올해는 돈이 들어오는 해인가요?",
    "올해는 좋은 해?",  # 조사 없이 끝남
    "내가 할 수 있는 해결책이 있어?",  # 해결
    "돈 되는 해외 주식이 있어?",  # 해외
    "이 문제를 푸는 좋은 해석이 있어?",  # 해석
    "내가 돈을 크게 잃은 해가 있는데 언제일까",  # 지난 경험('-은') — 연 탐색 꼴이 아니다
    "몇 년 걸릴까?",  # 기간
    "횡재운이 있어?",  # 해가 없다
])
def test_year_pick_counterexamples(question: str) -> None:
    assert not YEAR_WHEN_RE.search(question)


def test_explicit_period_wins_over_the_year_pick_phrase() -> None:
    """자체 기간이 있으면 그 기간이 창이다 — 연 탐색 꼴은 기간 없는 질문에서만 개방형 창이 된다."""
    tr, _scope = parse_time(
        "앞으로 10년 중 횡재운이 있는 해는 있어?", _TODAY, current_month_label="2026-12",
    )
    assert tr is not None and (tr.type, tr.start, tr.end) == ("relative", "2026-12", "2036-11")
    tr2, _ = parse_time("내년은 좋은 해야?", _TODAY, current_month_label="2026-12")
    assert tr2 is not None and (tr2.start, tr2.end) == ("2027", "2027")


# ── ② 지난 경험 절 ───────────────────────────────────────────────────


@pytest.mark.parametrize(("question", "past"), [
    ("그럼 횡재운이 있는 해는 있어?", False),  # 현재 관형형 '-는'
    ("결혼운이 있는 해는 있어?", False),
    ("돈이 들어오는 해가 있거든요", False),
    ("내가 돈을 크게 잃은 해가 있는데 언제일까", True),  # 과거 관형형 '-은'
    ("내가 큰 수술을 받은 적이 있는데 몇 년도인지 맞춰봐", True),
    ("크게 다친 적 있어", True),
    ("많이 힘들었던 시기가 있었는데 그게 언제였을까", True),
])
def test_present_adnominal_is_not_a_past_experience_clause(question: str, past: bool) -> None:
    assert cs._has_past_experience_clause(question) is past


# ── ③ 시점 승계 ──────────────────────────────────────────────────────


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


def test_year_pick_does_not_inherit_the_previous_month_window() -> None:
    first, second = _turns(_MONTH_Q, _YEAR_Q)
    assert first.time_range is not None
    assert (first.time_range.start, first.time_range.end) == ("2026-12", "2027-11")
    tr = second.time_range
    assert tr is not None and tr.type == "open_when" and tr.granularity is Granularity.YEAR
    assert tr.start is None and tr.end is None  # 12개월 창을 잇지 않았다
    assert second.query_type is QueryType.TIMING_SEARCH


def test_plain_follow_up_still_inherits_the_month_window() -> None:
    """반례 — 해를 묻지 않는 후속('건강은 어때?')은 종전대로 직전 창을 잇는다."""
    second = _turns(_MONTH_Q, "그럼 건강은 어때?")[1]
    assert second.time_range is not None
    assert (second.time_range.start, second.time_range.end) == ("2026-12", "2027-11")


def test_after_window_follow_up_starts_after_the_ten_year_windfall_window() -> None:
    """'그 이후는?'은 직전 지평 다음 해부터다 — 횡재 10년(2026~2035) 뒤는 2036년, 그 밖은 5년 뒤."""
    windfall = _turns(_YEAR_Q, "그 이후는?")[1].time_range
    assert windfall is not None and (windfall.start, windfall.end) == ("2036", "2040")
    other = _turns("결혼은 몇 년도에 하게 될까", "그 이후는?")[1].time_range
    assert other is not None and (other.start, other.end) == ("2031", "2035")


# ── ④ 횡재 연 단위 지평 10년 ─────────────────────────────────────────


def test_windfall_year_when_horizon_is_ten_years_and_others_stay_five() -> None:
    assert (YEAR_WHEN_SPAN_YEARS, YEAR_WHEN_WINDFALL_SPAN_YEARS) == (5, 10)
    for question, span in (
        ("횡재운이 있는 해는 있어?", 10),
        ("몇 년도에 횡재수가 있어?", 10),
        ("결혼은 몇 년도에 하게 될까", 5),
        ("어느 해에 큰돈이 들어와?", 5),  # 재물 일반 — 횡재 사건이 아니다
    ):
        intent = parse_message(question, _TODAY).intents[0]
        assert year_when_span_years(intent) == span, question
        policy = resolve_horizon(question, intent)
        assert policy is not None and policy.kind == "year_when", question
        assert (policy.years_span, policy.months_detail) == (span, 0), question
        directive = horizon_directive(policy)
        assert f"향후 {span}년을 기준으로 보면" in directive
        assert "연도 범위를 지정해 달라" in directive
        # 예시 범위(2032~2036)는 5년 창 바로 뒤의 해다 — 10년 창에서는 창 안의 해라 싣지 않는다.
        assert ("예: 2032년부터 2036년까지" in directive) is (span == 5), question


def test_windfall_block_year_cap_is_ten_in_chat_and_six_by_default() -> None:
    result = calculate(_B)
    years = list(range(2026, 2036))
    dw = daewoon_ganji_by_year(result)

    def _year_lines(lines: list[str]) -> list[int]:
        return [int(ln.split("년(")[0][-4:]) for ln in lines if ln.startswith("세운 ")]

    default = _year_lines(wc.windfall_condition_block(result, years, dw))
    chat = _year_lines(
        wc.windfall_condition_block(result, years, dw, max_years=wc.CHAT_MAX_YEARS)
    )
    assert default and max(default) <= 2026 + wc.MAX_YEARS - 1  # 리포트 쪽 상한은 그대로다
    assert set(default) <= set(chat)
    # 이 명식의 유입 표지(편재 지지 壬子·편재 천간 癸丑)는 일곱째·여덟째 해다.
    assert {2032, 2033} <= set(chat) and not {2032, 2033} & set(default)
    assert (wc.MAX_YEARS, wc.CHAT_MAX_YEARS) == (6, YEAR_WHEN_WINDFALL_SPAN_YEARS)


class _MemStore:
    """DB 없는 스레드 저장소 대역 — chat() 이 쓰는 load/save/migrate/owner_of 만."""

    def __init__(self) -> None:
        self.d: dict[str, ConversationState] = {}

    def migrate(self) -> None:
        return None

    def load(self, tid: str) -> ConversationState | None:
        return self.d.get(tid)

    def save(self, st: ConversationState, owner_id: str = "default") -> None:
        self.d[st.thread_id] = st.model_copy(deep=True)

    def owner_of(self, tid: str) -> str | None:
        return None


def _dry(store: _MemStore, tid: str, question: str) -> str:
    r = cs.chat(_B, question, _TODAY, dry_run=True, thread_id=tid, store=store, owner_id="t")
    assert r.status == "dry_run", r.answer
    return r.prompt_preview or ""


def _block(prompt: str, header: str) -> str:
    """줄 머리에서 시작하는 블록 하나(다음 블록 머리 전까지) — 본문 속 같은 낱말은 세지 않는다."""
    i = prompt.find("\n" + header)
    j = prompt.find("\n[", i + 1)
    return prompt[i:j] if i >= 0 else ""


def test_chat_year_pick_after_month_question_answers_in_years() -> None:
    """실답 재현 — 둘째 턴이 10년 연 단위 표·횡재 조건의 해·해 고르기 지시로 답한다."""
    store = _MemStore()
    first = _dry(store, "a", _MONTH_Q)
    assert "달 고르기(엔진 확정):" in first and "[해 고르기 — 횡재]" not in first
    p = _dry(store, "a", _YEAR_Q)
    assert "[답변 지평] 이 질문의 답변 지평은 '향후 10년(연 단위)'이다" in p
    assert "[연도별 흐름 — 2026–2035 10년" in p
    table = _block(p, "[연도별 흐름 — 2026–2035 10년")
    for year in range(2026, 2036):  # 기본 세운 창(올해±5) 밖의 2032~2035년도 표에 실린다
        assert f"\n{year} " in table, year
    wc_block = _block(p, wc.HEADER_MARK)
    assert "세운 壬子 2032년" in wc_block and "세운 癸丑 2033년" in wc_block
    assert "[해 고르기 — 횡재]" in p
    # 직전 12개월 창의 달 재료와 회고 지시가 따라오지 않는다.
    assert "달 고르기(엔진 확정):" not in p and "[월별 요약 — 2026-12" not in p
    assert "[회고 모드" not in p and "[응답 형식 — 과거 확인 질문]" not in p
    # 같은 영역의 연 후보(재물 변화)가 있으므로 '후보 없음 — 신호 없다고 안내'가 붙지 않는다.
    assert "질문 기간 내 해당 도메인 후보 없음" not in p
    assert "재물 변화 @ 2032" in _block(p, "[같은 영역 다른 사건 후보 —")


def test_chat_year_pick_standalone_is_not_a_past_verification() -> None:
    """단독 질문 — 종전에는 '있는 해는 있어'가 지난 경험 절로 읽혀 지난 해를 훑는 답이 됐다."""
    p = _dry(_MemStore(), "b", "결혼운이 있는 해는 있어?")
    assert "[응답 형식 — 과거 확인 질문]" not in p and "[회고 모드" not in p
    assert "[답변 지평] 이 질문의 답변 지평은 '향후 5년(연 단위)'이다" in p
    assert "[해 고르기 — 횡재]" not in p  # 횡재 질문이 아니다


def test_chat_explicit_ten_year_windfall_window_keeps_late_inflow_years() -> None:
    """'앞으로 10년 중' — 횡재 조건 블록이 일곱째 해부터의 유입 표지를 자르지 않는다."""
    p = _dry(_MemStore(), "c", "앞으로 10년 중 횡재운이 있는 해는 있어?")
    wc_block = _block(p, wc.HEADER_MARK)
    assert "세운 壬子 2032년" in wc_block and "세운 癸丑 2033년" in wc_block
    assert "[해 고르기 — 횡재]" not in p  # 지시는 연 단위 탐색 지평에만 붙는다
