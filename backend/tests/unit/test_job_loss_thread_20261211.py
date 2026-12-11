"""실직 대화 흐름 교정 고정 (2026-12-11 데굴님 승인 — "그래 진행해").

실로그(스레드 web-mxiziwwr) 네 턴:

1. "갑자기 직장을 잃었는데 대운때문일까?" — '직장을 잃었다'가 직장 이탈 어휘에 없어 시점 없는 사건
   설명으로 흘렀고, 엔진이 지난 구간에서 신호가 가장 강한 해를 골라 그 해를 일이 일어난 해로 서술.
2. "그럼 앞으로는 좋아져?" — 직전 유형(사건 설명)을 이어받아 회고로 답함.
3. "지난달에 쫒겨났는데?" — 직전 답을 되받는 사실 제시인데 '지난달 총운'을 풀이.
4. "그럼 안정적이고 더 좋은 곳으로 갈 수 있을까?" — 지난달 창을 이어받아 회고로 답함.

교정: 직장 이탈 어휘(잃다·오타 '쫒겨났') · 일터 낱말 없는 밀려남 동사는 직업 맥락에서만 · 사건
시점의 달력 환산 · 사실 제시형 반문(직전 질문에 다시 답함) · 앞날 표지가 있으면 사건 설명 유형과
지난 창을 잇지 않음 · '대운 때문인가' 질문에 지금 대운 위치와 사건 시점↔교운일 거리(엔진 값).
점수·판정 불변.
"""

from __future__ import annotations

from datetime import date

import pytest

from saju_api.services import chat_service
from saju_api.services.manse_service import calculate
from saju_engines.challenge_detect import is_challenge, is_stated_fact_rebuttal
from saju_engines.conversation import ConversationEngine
from saju_engines.daewoon_turn import reported_event_distance_line
from saju_engines.job_separation import is_bare_job_separation, is_job_separation
from saju_engines.time_parser import is_daewoon_cause_question
from saju_engines.user_facts import extract_user_facts, merge_user_facts, user_facts_block
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.conversation import ConversationState, LinkKind
from saju_shared_types.intent import Domain, IntentJson, QueryType

_T = date(2026, 12, 11)
_Q = [
    "갑자기 직장을 잃었는데 대운때문일까?",
    "그럼 앞으로는 좋아져?",
    "지난달에 쫒겨났는데?",
    "그럼 안정적이고 더 좋은 곳으로 갈 수 있을까?",
]


def _birth() -> BirthInput:
    """합성 명식 — 1970-11-27 08:30 여: 壬午 → 辛巳, 정확 교운일 2027-04-12."""
    return BirthInput(
        calendar_type="solar", birth_date="1970-11-27", birth_time="08:30",
        birth_place_name="서울", gender="female", reference_date=_T.isoformat(),
    )


class _MemStore:
    """DB 없는 스레드 저장소 — chat() 의 migrate/load/save 계약만 만족한다."""

    def __init__(self) -> None:
        self._s: dict[str, ConversationState] = {}

    def migrate(self) -> None:
        return None

    def load(self, thread_id: str) -> ConversationState | None:
        return self._s.get(thread_id)

    def save(self, state: ConversationState, owner_id: str = "default") -> None:
        self._s[state.thread_id] = state


def _trace(turns: list[str]) -> list[tuple[IntentJson, ConversationState, LinkKind]]:
    eng = ConversationEngine()
    st = ConversationState(thread_id="t")
    out: list[tuple[IntentJson, ConversationState, LinkKind]] = []
    for q in turns:
        parsed, st, _res, link = eng.process_turn(
            st, q, _T, birth_year=1970, current_month_label="2026-12",
        )
        out.append((parsed.intents[0], st, link.link_kind))
    return out


def _prompts(turns: list[str], tid: str) -> list[str]:
    store = _MemStore()
    out: list[str] = []
    for q in turns:
        res = chat_service.chat(_birth(), q, _T, dry_run=True, thread_id=tid, store=store)
        assert res.status == "dry_run", res.answer
        out.append(res.prompt_preview or "")
    return out


# ── 직장 이탈 어휘 ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "q",
    [
        "갑자기 직장을 잃었는데 대운때문일까?",
        "일자리 잃고 나서 뭘 해야 할지 모르겠어",
        "회사에서 쫒겨났어",  # 오타
        "직장에서 쫓겨나서 막막해",
        "어제 해고통보를 받았어",
    ],
)
def test_job_separation_vocabulary(q: str) -> None:
    assert is_job_separation(q)


@pytest.mark.parametrize(
    "q",
    [
        "길을 잃었어", "회사 잃어버린 지갑 찾았어", "머리 잘렸어", "집에서 쫓겨났어",
        "직장 생활이 힘들어",
    ],
)
def test_job_separation_vocabulary_counterexamples(q: str) -> None:
    assert not is_job_separation(q)


@pytest.mark.parametrize(
    ("q", "expected"),
    [
        ("지난달에 쫒겨났는데?", True),
        ("결국 잘렸어", True),
        ("회사에서 잘렸어", False),  # 일터 낱말이 있으면 본 판정이 받는다
        ("집에서 쫓겨났어", False),
        ("머리 잘렸어", False),
        ("학원에서 짤렸어", False),
    ],
)
def test_bare_job_separation_candidates(q: str, expected: bool) -> None:
    assert is_bare_job_separation(q) is expected


# ── 사용자 제공 사실 ──────────────────────────────────────────────────────────


def _job_facts(q: str, *, job_context: bool = False) -> list[tuple[str, str | None]]:
    return [
        (f.quote, f.stated_date)
        for f in extract_user_facts(q, 1, _T, job_context=job_context)
        if f.key == "job_separation"
    ]


def test_job_loss_statement_is_recorded_without_forward_ask() -> None:
    assert _job_facts("갑자기 직장을 잃었는데 대운때문일까?") == [
        ("갑자기 직장을 잃었는데 대운때문일까", None)
    ]


def test_bare_ousted_verb_recorded_only_in_job_context() -> None:
    assert _job_facts("지난달에 쫒겨났는데?") == []
    assert _job_facts("지난달에 쫒겨났는데?", job_context=True) == [
        ("지난달에 쫒겨났는데", "2026-11")
    ]
    # 직업 맥락이어도 일터가 아닌 자리·제3자는 받지 않는다.
    assert _job_facts("집에서 쫓겨났어", job_context=True) == []
    assert _job_facts("친구가 잘렸어", job_context=True) == []


@pytest.mark.parametrize(
    ("q", "stated"),
    [
        ("어제 해고통보를 받았어", "2026-12-10"),
        ("11월에 권고사직 당했어", "2026-11"),
        # 연도 없는 달은 계획 날짜 규칙이면 다가오는 쪽으로 잡힌다 — 겪은 일은 지난 쪽이어야 한다.
        ("3월에 해고됐어", "2026-03"),
        ("1월에 해고됐어", "2026-01"),
    ],
)
def test_job_separation_event_time_is_calendar_resolved(q: str, stated: str) -> None:
    assert _job_facts(q) == [(q, stated)]


@pytest.mark.parametrize(
    "q", ["남편이 직장을 잃었어", "직장을 잃을까 걱정돼", "회사에서 쫓겨나면 어떡하지"],
)
def test_job_separation_fact_guards_still_hold(q: str) -> None:
    assert _job_facts(q) == []


def test_restated_job_separation_keeps_event_time_and_is_not_called_correction() -> None:
    st = ConversationState(thread_id="t")
    first = extract_user_facts("지난달에 해고됐어", 1, _T)
    st = st.model_copy(update={"user_facts": merge_user_facts(st, first, False)})
    again = extract_user_facts("직장을 잃었는데 뭘 해야 할까", 2, _T)
    merged = merge_user_facts(st, again, False)
    fact = next(f for f in merged if f.key == "job_separation")
    assert fact.stated_date == "2026-11"  # 앞서 남긴 사건 시점을 잃지 않는다
    block = user_facts_block(merged) or ""
    assert "같은 일을 앞서 이렇게 말함" in block and "정정됨" not in block


# ── 사실 제시형 반문 ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "q",
    ["지난달에 쫒겨났는데?", "나 이미 계약했거든?", "작년에 이혼했는데요?", "어제 면접 봤는데?"],
)
def test_stated_fact_rebuttal(q: str) -> None:
    assert is_stated_fact_rebuttal(q)


@pytest.mark.parametrize(
    "q",
    [
        "왜 떨어졌는데?",  # 의문사 — 되묻는 질문
        "언제 이사했는데?",
        "이사했는데 괜찮을까?",  # 뒤에 질문이 이어짐
        "지난달에 쫒겨났는데",  # 물음표 없음 — 이어 말하는 중
        "그럼 앞으로는 좋아져?",
    ],
)
def test_stated_fact_rebuttal_counterexamples(q: str) -> None:
    assert not is_stated_fact_rebuttal(q)


def test_stated_fact_rebuttal_is_not_a_parser_challenge() -> None:
    # 첫 턴에는 되받을 답이 없다 — 파서 Q12(정정·이의) 공용 판정에는 넣지 않는다.
    assert not is_challenge("지난달에 쫒겨났는데?")
    first = _trace(["지난달에 쫒겨났는데?"])[0]
    assert first[2] is LinkKind.NEW
    assert first[0].dialogue_act != "fact_rebuttal"


# ── 대화 계층 네 턴 ───────────────────────────────────────────────────────────


def test_four_turn_thread_routing() -> None:
    (i1, s1, _k1), (i2, s2, _k2), (i3, s3, k3), (i4, s4, _k4) = _trace(_Q)
    # T1: 직장 이탈로 잡히고 사실이 남는다.
    assert i1.domain is Domain.CAREER and str(i1.event_key) == "career_change"
    assert any(f.key == "job_separation" for f in s1.user_facts)
    # T2: 앞날을 묻는다 — 직전의 사건 설명 유형을 잇지 않고 분야만 잇는다.
    assert i2.query_type is not QueryType.EVENT_EXPLANATION
    assert i2.domain is Domain.CAREER
    # T3: 사실 제시형 반문 — 직전 의도를 그대로 잇고, '지난달'은 풀이 대상 기간이 아니다.
    assert k3 is LinkKind.CHALLENGE and i3.dialogue_act == "fact_rebuttal"
    assert i3.query_type is i2.query_type and i3.domain is Domain.CAREER
    assert i3.time_range == i2.time_range
    fact = next(f for f in s3.user_facts if f.key == "job_separation")
    assert fact.quote == "지난달에 쫒겨났는데" and fact.stated_date == "2026-11"
    assert s3.last_question_text == _Q[1]  # 다시 답할 질문은 그대로
    assert s2.last_question_text == _Q[1]
    # T4: 지난달 창을 잇지 않고, 반문 표시도 끌고 오지 않는다.
    assert i4.domain is Domain.CAREER and i4.dialogue_act != "fact_rebuttal"
    assert i4.time_range is None or not (i4.time_range.start or "").startswith("2026-11")
    assert i4.query_type is not QueryType.EVENT_EXPLANATION
    assert s4.last_question_text == _Q[3]


def test_bare_ousted_verb_outside_job_context_is_not_job_separation() -> None:
    (_i1, _s1, _k1), (i2, s2, k2) = _trace(["올해 운세 어때?", "지난달에 쫓겨났는데?"])
    assert k2 is LinkKind.CHALLENGE and i2.dialogue_act == "fact_rebuttal"  # 반문 자체는 받는다
    assert not any(f.key == "job_separation" for f in s2.user_facts)
    assert i2.domain is not Domain.CAREER


def test_bare_ousted_report_in_job_thread_becomes_reported_event() -> None:
    (_i1, _s1, _k1), (i2, s2, _k2) = _trace(
        ["이직운 봐줘", "결국 잘렸어. 앞으로 어떻게 해야 할까"]
    )
    assert i2.domain is Domain.CAREER and str(i2.event_key) == "career_change"
    assert i2.dialogue_act == "reported_event"
    assert any(f.key == "job_separation" for f in s2.user_facts)


def test_forward_question_does_not_inherit_a_past_window() -> None:
    (i1, _s1, _k1), (i2, _s2, _k2) = _trace(["지난달 운세 어땠어?", "그럼 앞으로는?"])
    assert i1.time_range is not None and i1.time_range.start == "2026-11"
    assert i2.time_range is None or not i2.time_range.start


def test_window_inheritance_counterexamples() -> None:
    # 지난 창이어도 앞날 표지가 없으면 종전대로 잇는다.
    (_a1, _s, _k), (a2, _s2, _k2) = _trace(["지난달 운세 어땠어?", "그럼 재물은?"])
    assert a2.time_range is not None and a2.time_range.start == "2026-11"
    # 앞날 표지가 있어도 직전 창이 지나지 않았으면 잇는다.
    (_b1, _s3, _k3), (b2, _s4, _k4) = _trace(
        ["내년 이직운 어때?", "그럼 더 좋은 곳으로 갈 수 있을까?"]
    )
    assert b2.time_range is not None and b2.time_range.start == "2027"


# ── 시간 방향 ─────────────────────────────────────────────────────────────────


def _intent(qt: QueryType, act: str | None = None) -> IntentJson:
    return IntentJson(intent_id="i", query_type=qt, domain=Domain.CAREER, dialogue_act=act)


def test_forward_marker_beats_inherited_event_explanation() -> None:
    reason = chat_service._question_time_direction_reason
    it = _intent(QueryType.EVENT_EXPLANATION)
    assert reason("그럼 앞으로는 좋아져?", it, None, _T, "2026-12") == (False, "future_phrase")
    # 과거 문구가 함께 있으면 종전대로 회고다.
    assert reason("그때 왜 그랬을까, 앞으로도 그럴까", it, None, _T, "2026-12")[0] is True
    # 앞날 표지가 없으면 사건 설명은 종전대로 회고다.
    assert reason("대운 때문일까", it, None, _T, "2026-12") == (True, "event_explanation")


def test_fact_rebuttal_keeps_previous_direction() -> None:
    reason = chat_service._question_time_direction_reason
    it = _intent(QueryType.DOMAIN_ANALYSIS, "fact_rebuttal")
    fwd = ConversationState(thread_id="t", last_retro=False)
    retro = ConversationState(thread_id="t", last_retro=True)
    assert reason("그럼 앞으로는 좋아져?", it, fwd, _T, "2026-12") == (False, "fact_rebuttal")
    assert reason("작년엔 왜 그랬을까", it, retro, _T, "2026-12") == (True, "fact_rebuttal")


# ── '대운 때문인가' 질문 ───────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "q",
    [
        "갑자기 직장을 잃었는데 대운때문일까?",
        "이게 다 대운 탓인가요",
        "요즘 힘든 게 대운 영향인가",
        "대운이 바뀌어서 그런 걸까",
    ],
)
def test_daewoon_cause_question(q: str) -> None:
    assert is_daewoon_cause_question(q)


@pytest.mark.parametrize(
    "q", ["대운 영향을 언제 받나요", "이번 대운 어때", "대운이 뭐야", "좋은 대운은 언제 와요"],
)
def test_daewoon_cause_question_counterexamples(q: str) -> None:
    assert not is_daewoon_cause_question(q)


def test_reported_event_distance_line_uses_engine_zones() -> None:
    chart = calculate(_birth())
    near = reported_event_distance_line(chart, "2026-11")
    assert near is not None
    assert "2026년 11월" in near and "교운일 2027-04-12" in near
    assert "약 5개월 앞" in near and "교운 앞뒤 1년 안" in near
    day = reported_event_distance_line(chart, "2027-06-01")
    assert day is not None and "2027년 6월 1일" in day and "뒤" in day
    far = reported_event_distance_line(chart, "2022-04")
    assert far is not None and "교운 앞뒤 구간 밖" in far
    assert reported_event_distance_line(chart, "지난달") is None
    assert reported_event_distance_line(chart, "") is None


# ── 채팅 dry-run ─────────────────────────────────────────────────────────────


def test_chat_four_turn_prompts() -> None:
    p1, p2, p3, p4 = _prompts(_Q, "job-loss-thread")
    # T1: 최근 여섯 달 창 + 지금 대운 위치 + 전용 지시문. '전부 과거 추정형' 지시는 붙지 않는다.
    assert "질문 기간: 2026-07 – 2026-12" in p1
    assert "[시점 없는 직장 이탈 보고" in p1
    assert "[지금 대운 위치" in p1 and "[대운 때문인지 묻는 질문]" in p1
    assert "[회고 모드" not in p1
    assert "(직장 이탈(사용자 진술))" in p1
    # T2: 앞날 답 — 회고가 아니고, 실직 사실 위에서 새 직장 진입을 함께 본다.
    assert "[회고 모드" not in p2
    assert "(직장 이탈(사용자 진술))" in p2
    assert "대상은 현재 정직원이 아니다" in p2
    # T3: 직전 질문에 다시 답한다 — 인용 반문용 계약·지난달 운세 풀이가 아니다.
    assert "[사실 정정" in p3 and "[정정 답 계약" not in p3
    assert f"[질문] {_Q[1]}" in p3
    assert f"[사용자가 방금 한 말] {_Q[2]}" in p3
    assert "[달력 환산: 2026년 11월]" in p3
    assert "[회고 모드" not in p3 and "질문 기간: 2026-11" not in p3
    assert ("간단히 봤을 때" in p3) == ("간단히 봤을 때" in p2)  # 이달 운세 경로로 새지 않는다
    # T4: 지난달 창·회고를 잇지 않는다.
    assert f"[질문] {_Q[3]}" in p4
    assert "[회고 모드" not in p4 and "질문 기간: 2026-11" not in p4
    assert "[사실 정정" not in p4
    assert "대상은 현재 정직원이 아니다" in p4


def test_chat_fact_rebuttal_carries_prior_answer_text() -> None:
    # LLM 은 이전 턴의 답을 보지 못한다 — 원문이 없으면 '무엇이 어긋났는지'를 지어낸다(실답 확인).
    store = _MemStore()
    tid = "job-loss-prior"
    prior = "앞으로는 점차 안정된 흐름을 되찾을 수 있어요. 지금 자리에서 버티면 인정받는 달이 와요."
    prompts: list[str] = []
    for i, q in enumerate(_Q[:3]):
        res = chat_service.chat(
            _birth(), q, _T, dry_run=True, thread_id=tid, store=store,
            prior_answer=prior if i == 2 else None,
        )
        prompts.append(res.prompt_preview or "")
    assert "[직전 답 원문" in prompts[2] and prior in prompts[2]
    assert "지어내지 말 것" in prompts[2]
    # 원문이 넘어오지 않은 턴에는 머리줄도 싣지 않는다.
    (_p1, _p2, p3, _p4) = _prompts(_Q, "job-loss-noprior")
    assert "[직전 답 원문 —" not in p3


def test_chat_dated_job_loss_cause_question_carries_distance_line() -> None:
    (p,) = _prompts(["지난달에 해고됐는데 대운 때문일까?"], "job-loss-dated")
    assert "[지금 대운 위치" in p and "[대운 때문인지 묻는 질문]" in p
    assert "- 사용자가 알린 일의 시점 2026년 11월 — 가장 가까운 교운일 2027-04-12" in p
    assert "[시점 없는 직장 이탈 보고" not in p  # 시점을 말했으면 최근 창으로 바꾸지 않는다
    assert "질문 기간: 2026-11" in p


def test_chat_first_report_turn_is_not_treated_as_unemployed_outlook() -> None:
    (p,) = _prompts(["회사에서 잘렸는데 왜 그런 걸까"], "job-loss-first")
    assert "대상은 현재 정직원이 아니다" not in p


def test_chat_bare_report_in_job_thread_uses_reported_event_contract() -> None:
    _p1, p2 = _prompts(["이직운 봐줘", "결국 잘렸어. 앞으로 어떻게 해야 할까"], "job-loss-bare")
    assert "[사건 보고형" in p2 and "재직 중이라는 전제로 쓰지 말 것" in p2
    assert "[회고 모드" not in p2


def test_chat_unrelated_thread_has_no_job_loss_directives() -> None:
    p1, p2 = _prompts(["올해 재물운 어때?", "그럼 내년은?"], "job-loss-unrelated")
    for p in (p1, p2):
        assert "[사실 정정" not in p and "[시점 없는 직장 이탈 보고" not in p
        assert "[대운 때문인지 묻는 질문]" not in p
        assert "대상은 현재 정직원이 아니다" not in p
