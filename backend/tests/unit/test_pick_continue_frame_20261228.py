"""고르기 틀·시기 되풀이 금지(2026-12-28 실사용 대조).

실사용 대화 — "유튜브를 해도 될까?" → "어떤 주제로 하면 좋을까" → "그래도 일반 대중에게 먹히는
주제로 해야 잘되지 않겠어?" — 에서 둘째·셋째 답이 달별 흐름을 다시 풀고, 주제를 '전문 지식'으로만
말하던 결함의 회귀 방지.

①무엇을 고를지 묻는 질문 판정 ②시기를 묻는 말 판정·직전 답의 시기 뽑기 ③이어 묻는 턴 판정(사건
이어받기 포함) ④지평 지시문의 달별 흐름 생략 ⑤수락어('응 알려줘') ⑥채팅 배선 — 고르기 틀·시기
되풀이 금지 지시문, 달 서술 의무 면제(기반 최고 달·유력 달 종합의 누락 금지).
"""

from __future__ import annotations

import json
from datetime import date, time
from typing import Any

import pytest

from saju_api.services import chat_service, llm_client, question_frame_service
from saju_engines.conversation import is_affirm_continue
from saju_engines.counsel_frame import (
    PICK_FRAME_DIRECTIVE,
    asks_timing,
    is_pick_question,
    repeat_timeline_directive,
    said_periods,
)
from saju_engines.horizon import NO_TIMELINE_SENTENCE, HorizonPolicy, horizon_directive
from saju_engines.query_parser import parse_message
from saju_engines.question_frame import DOMAIN_FRAME_SYSTEM
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.conversation import ConversationState
from saju_shared_types.intent import Domain, EventKey, IntentJson, QueryType

_TODAY = date(2026, 12, 28)


# ── ① 무엇을 고를지 묻는 질문 ────────────────────────────────────────────────


@pytest.mark.parametrize("question", [
    "어떤 주제로 하면 좋을까",
    "무슨 장사가 맞을까",
    "어느 회사로 가야 해?",
    "어떤 업종이 나한테 맞아?",
    "뭘 팔아야 할까",
    "뭐가 좋을까",
    "주제 추천해줘",
])
def test_pick_question_positive(question: str) -> None:
    """무엇·어느 것을 묻는 말 + 고르는 뜻의 서술이면 고르기 질문이다."""
    assert is_pick_question(question)


@pytest.mark.parametrize("question", [
    "어떤 날이 좋을까",          # 때를 고르는 말 — 시기 질문
    "좋은 달 추천해줘",          # 때를 고르는 말
    "언제 시작하면 좋을까",      # '언제'
    "나는 어떤 사람이야",        # 고르는 뜻의 서술 없음
    "어떤 문제가 생길까",        # 고르는 뜻의 서술 없음
    "어떻게 하면 좋을까",        # 방법 — 무엇을 고르는 말이 아니다
    "회사 다닐까 사업할까",      # 둘 가운데 고르기 — 다른 틀
    "",
])
def test_pick_question_negative(question: str) -> None:
    """시기를 고르는 말·방법을 묻는 말·둘 가운데 고르기는 이 틀이 아니다."""
    assert not is_pick_question(question)


def test_pick_frame_directive_demands_names_and_no_timeline() -> None:
    """고르기 틀 — 후보를 이름으로, 묶음말 금지, 달·해별 흐름은 풀지 않는다."""
    assert PICK_FRAME_DIRECTIVE.startswith("[답의 틀 — 무엇을 고를지 묻는 질문]")
    for must in ("후보를 이름으로", "묶음말", "가장 권하는 것 하나", "달·해별 흐름은 풀지 않는다"):
        assert must in PICK_FRAME_DIRECTIVE


# ── ② 시기를 묻는 말·직전 답의 시기 ─────────────────────────────────────────


@pytest.mark.parametrize(("question", "expected"), [
    ("언제 시작해?", True),
    ("직업운은 어때?", True),
    ("내년은?", True),
    ("앞으로 흐름은?", True),
    ("어떤 달이 좋아?", True),
    ("그래도 일반 대중에게 먹히는 주제로 해야 잘되지 않겠어?", False),
    ("혼자 해도 될까?", False),
    ("운동을 해도 될까?", False),   # '운' 글자가 들었을 뿐 운세를 묻는 말이 아니다
    ("운영은 어떻게 해?", False),
])
def test_asks_timing(question: str, expected: bool) -> None:
    """'언제'·때를 가리키는 말·'○○운'·'흐름'이 시기를 묻는 말이다."""
    assert asks_timing(question) is expected


def test_said_periods_and_directive() -> None:
    """직전 답의 시기를 나온 순서대로 겹치지 않게 뽑고, 지시문 머리에 싣는다."""
    periods = said_periods("2027년 3월 무렵, 2027년 3월과 2027년 05월, 그리고 2028년에는")
    assert periods == ["2027년 3월", "2027년 5월", "2028년"]
    assert said_periods(None) == [] and said_periods("시기 이야기가 없는 답") == []

    text = repeat_timeline_directive(periods)
    assert text.startswith("[시기 되풀이 금지 — 이어 묻는 턴] 직전 답에서 이미 풀이한 시기: ")
    assert "2027년 3월·2027년 5월·2028년" in text
    # 하지 말라는 말만이 아니라 무엇으로 답을 채울지를 차례로 적는다
    for must in (
        "①첫 문단은 이번에 물은 것에 대한 판단", "이름으로 둘이나 셋",
        "달 이름은 답 전체에서 둘까지",
    ):
        assert must in text
    # 직전 답에 시기가 없어도 지시문은 선다(시기 줄만 빠진다)
    bare = repeat_timeline_directive([])
    assert bare.startswith("[시기 되풀이 금지 — 이어 묻는 턴] 이번 질문은")


# ── ③ 이어 묻는 턴 판정 ──────────────────────────────────────────────────────


def _intent(**update: Any) -> IntentJson:
    """분야 분석 의도 하나(직업) — 필요한 필드만 바꿔 쓴다."""
    base = parse_message("직업은 어때", _TODAY).intents[0]
    return base.model_copy(update={
        "query_type": QueryType.DOMAIN_ANALYSIS, "domain": Domain.CAREER,
        "event_key": None, "event_keys": [], "dialogue_act": None, **update,
    })


def _cont(intent: IntentJson, prior: IntentJson | None, prior_domain: Domain | None,
          question: str, *, is_retro: bool = False, is_recheck: bool = False) -> bool:
    return chat_service._asks_continuation(
        intent, prior, prior_domain, question, is_retro=is_retro, is_recheck=is_recheck,
    )


def test_continuation_same_domain_without_timing() -> None:
    """같은 분야를 이어 물었고 시기를 묻지 않았으면 대상이다."""
    q = "그래도 일반 대중에게 먹히는 주제로 해야 잘되지 않겠어?"
    assert _cont(_intent(), _intent(), Domain.CAREER, q)
    # 종합운 유형으로 남은 이어 묻기도 대상이다(분야만 이어받은 턴)
    assert _cont(_intent(query_type=QueryType.FORTUNE_OVERVIEW), _intent(), Domain.CAREER, q)


def test_continuation_inherited_event_counts_new_event_does_not() -> None:
    """직전 턴과 같은 사건은 이어받은 것이다 — 새로 꺼낸 사건이면 그 사건의 시기가 답이다."""
    q = "그래도 일반 대중에게 먹히는 주제로 해야 잘되지 않겠어?"
    with_event = _intent(event_key=EventKey.BUSINESS_START)
    assert _cont(with_event, with_event, Domain.CAREER, q)
    assert not _cont(with_event, _intent(), Domain.CAREER, q)
    assert not _cont(_intent(event_key=EventKey.CAREER_CHANGE), with_event, Domain.CAREER, q)


def test_continuation_excluded_turns() -> None:
    """분야 전환·첫 턴·시기 질문·수락어·자기 계약이 있는 턴은 대상이 아니다."""
    q = "혼자 해도 될까?"
    prior = _intent()
    assert not _cont(_intent(), prior, None, q)                     # 직전 분석 답 없음·옛 스레드
    assert not _cont(_intent(), prior, Domain.WEALTH, q)            # 분야를 바꿨다
    assert not _cont(_intent(), prior, Domain.CAREER, "직업운은 어때?")
    assert not _cont(_intent(), prior, Domain.CAREER, "내년은?")
    assert not _cont(_intent(), prior, Domain.CAREER, "응 알려줘")
    assert not _cont(_intent(), prior, Domain.CAREER, "그래")
    assert not _cont(_intent(), prior, Domain.CAREER, q, is_retro=True)
    assert not _cont(_intent(), prior, Domain.CAREER, q, is_recheck=True)
    assert not _cont(_intent(dialogue_act="explain_request"), prior, Domain.CAREER, q)
    assert not _cont(_intent(query_type=QueryType.TIMING_SEARCH), prior, Domain.CAREER, q)


# ── ④ 지평 지시문 ────────────────────────────────────────────────────────────


def test_horizon_directive_drops_monthly_sentence_when_timeline_off() -> None:
    """달별 흐름을 풀지 않는 턴 — '월 단위 흐름에 집중하라' 자리에 생략 문장을 싣는다."""
    pol = HorizonPolicy(
        kind="domain_default", months_detail=12, years_span=0, natal_fit=False,
        label="향후 12개월",
    )
    on, off = horizon_directive(pol), horizon_directive(pol, timeline=False)
    assert "월 단위 흐름에 집중하라" in on and NO_TIMELINE_SENTENCE not in on
    assert "월 단위 흐름에 집중하라" not in off and NO_TIMELINE_SENTENCE in off
    assert "이 지평 밖 기간은 본문에서 서술하지 말 것" in off  # 지평 창은 그대로다

    both = HorizonPolicy(
        kind="venture", months_detail=6, years_span=5, natal_fit=False, label="6개월+5년",
    )
    assert "월 단위로 구체적으로 짚고" in horizon_directive(both)
    assert "월 단위로 구체적으로 짚고" not in horizon_directive(both, timeline=False)


def test_horizon_directive_timing_frames_ignore_timeline_flag() -> None:
    """시기가 답인 틀(구조 결정·언제)은 인자와 무관하게 종전 문장을 쓴다."""
    natal = HorizonPolicy(
        kind="structural", months_detail=3, years_span=5, natal_fit=True, label="원국+5년",
    )
    assert horizon_directive(natal, timeline=False) == horizon_directive(natal)
    when = HorizonPolicy(
        kind="transactional_when", months_detail=12, years_span=2, natal_fit=False,
        label="12개월+2년",
    )
    assert horizon_directive(when, timeline=False) == horizon_directive(when)


# ── ⑤ 수락어 ─────────────────────────────────────────────────────────────────


def test_affirm_continue_accepts_tell_me() -> None:
    """'응 알려줘'·'그래 말해줘'도 동의+이어보기다 — 새 분야가 붙으면 아니다."""
    assert is_affirm_continue("응 알려줘") and is_affirm_continue("그래 말해줘")
    assert not is_affirm_continue("응 연애운 알려줘")
    assert not is_affirm_continue("알려줘")  # 수락어 없이 동사만 — 이 판정의 대상이 아니다


def test_state_last_answer_domain_defaults_to_none() -> None:
    """새 상태 필드는 기본 None — 이 필드가 없는 옛 저장 상태도 그대로 읽힌다."""
    old = ConversationState(thread_id="t").model_dump()
    old.pop("last_answer_domain")
    assert ConversationState.model_validate(old).last_answer_domain is None


# ── ⑥ 채팅 배선 ──────────────────────────────────────────────────────────────


class _MemStore:
    """스레드 상태 메모리 저장소(채팅 서비스의 store 자리)."""

    def __init__(self) -> None:
        self.states: dict[str, Any] = {}

    def migrate(self) -> None:
        return None

    def load(self, thread_id: str) -> Any:
        return self.states.get(thread_id)

    def save(self, state: Any, owner_id: str = "default") -> None:
        self.states[state.thread_id] = state


def _run_thread(
    monkeypatch: pytest.MonkeyPatch, questions: list[str],
) -> tuple[list[str], _MemStore]:
    """같은 대화에 질문을 차례로 넣는다(dry-run) → (턴별 프롬프트, 저장소).

    분야 분류기는 항상 '직업'으로 답하는 대역이다. 임베딩 보강은 끈다 — 환경에 따라 결과가 달라
    어느 경로로 분야가 잡혔는지가 바뀐다(검사 환경에서는 분류 결과가 다르다).
    """

    def fake(role: str, system: str, prompt: str, **kw: Any) -> tuple[str, int, int]:
        if system == DOMAIN_FRAME_SYSTEM:
            return json.dumps({"topic_domain": "career"}), 700, 8
        return (
            '{"ask_kind":"judgment","lifestyle_item":"none","answer_shape":"analysis",'
            '"brevity":"short","topic_object":"대상"}', 1300, 50,
        )

    monkeypatch.setattr(llm_client, "call_role_raw", fake)
    monkeypatch.setattr(question_frame_service, "_record", lambda shadow: None)
    monkeypatch.setattr(chat_service, "_augment_domain_by_similarity", lambda intent, q: intent)
    monkeypatch.setattr(
        chat_service, "_augment_time_by_similarity", lambda intent, q, today, month: intent,
    )
    monkeypatch.setenv(question_frame_service.GATE_FLAG, "1")
    monkeypatch.setenv(question_frame_service.ENV_FLAG, "0")
    monkeypatch.setenv(question_frame_service.DOMAIN_GATE_FLAG, "1")
    birth = BirthInput(
        birth_date=date(1972, 5, 2), birth_time=time(12, 0), birth_place_name="서울",
        gender="male",
    )
    store = _MemStore()
    previews: list[str] = []
    prior = "지금은 목차를 짜 두고 2027년 3월 무렵을 목표로 준비하세요."
    for q in questions:
        res = chat_service.chat(
            birth, q, _TODAY, dry_run=True, thread_id="pc-t", store=store,
            prior_answer=prior if previews else None,
        )
        assert res.status == "dry_run", (q, res.status)
        previews.append(res.prompt_preview or "")
    return previews, store


def test_chat_pick_and_continue_turns_drop_timeline_duty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """실사용 세 턴 — 둘째는 고르기 틀, 셋째는 시기 되풀이 금지. 두 턴 모두 달 서술 의무가 없다."""
    first, pick, cont = _run_thread(monkeypatch, [
        "유튜브를 해도 될까?",
        "어떤 주제로 하면 좋을까",
        "그래도 일반 대중에게 먹히는 주제로 해야 잘되지 않겠어?",
    ])[0]

    # 첫 턴 — 종전 그대로: 달 서술 의무가 실린다
    assert "[유력 달 종합 — 엔진 확정 골자" in first and "(누락 금지)" in first
    assert "[답의 틀 — 무엇을 고를지" not in first and "[시기 되풀이 금지" not in first

    assert "[답의 틀 — 무엇을 고를지 묻는 질문]" in pick
    assert "[시기 되풀이 금지" not in pick       # 고르기 틀이 선 턴에는 겹쳐 싣지 않는다
    assert "[시기 되풀이 금지 — 이어 묻는 턴] 직전 답에서 이미 풀이한 시기: 2027년 3월." in cont
    assert "[답의 틀 — 무엇을 고를지" not in cont

    for turn in (pick, cont):
        assert "[직업 분야 근거" in turn                      # 후보·판단의 근거 블록
        assert "[유력 달 종합 — 시기 참고 자료." in turn      # 달 순위는 참고 자료로만
        assert "[유력 달 종합 — 엔진 확정 골자" not in turn
        assert "기반 최고 달" not in turn                     # '반드시 한 번 짚을 것' 없음
        assert NO_TIMELINE_SENTENCE in turn
        assert "월 단위 흐름에 집중하라" not in turn


def test_chat_turns_with_own_frame_do_not_stack_frames(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """자기 답의 틀이 있는 턴(AI·직업 변동 고민·해 보려는 일)에는 시기 되풀이 금지를 겹치지 않는다.

    배선 점검(2026-12-28): 같은 대화의 "AI 관련 직무는 어때?"·"직업이 몇 번 바뀌는 사주인가요?"에
    겹쳐 붙어, 그 틀의 시기 내용(글자가 드는 때·대운 구간)이 한 문장으로 눌릴 수 있었다.
    """
    previews = _run_thread(monkeypatch, [
        "앞으로 어떤일을 해야할까",
        "AI 관련 직무는 어때?",
        "직업이 몇 번 바뀌는 사주인가요?",
        "유튜브도 가능성있을까?",
        "혼자 해도 될까?",
    ])[0]
    assert "[AI 활용·AI로 해 보려는 일 질문" in previews[1]
    assert "[직업 변동 고민 질문" in previews[2]
    assert "[해 보려는 일 질문" in previews[3]
    for own in previews[1:4]:
        assert "[시기 되풀이 금지" not in own and "시기 참고 자료" not in own
    assert "[시기 되풀이 금지" in previews[4]  # 틀이 없는 이어 묻기는 그대로 대상


def test_chat_pick_inside_a_venture_uses_pick_frame_only(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """해 보려는 일 안에서 무엇을 고를지 물으면 고르기 틀만 싣는다(두 틀의 첫 문단이 부딪친다)."""
    (preview,) = _run_thread(monkeypatch, ["어떤 유튜브를 하면 좋을까"])[0]
    assert "[답의 틀 — 무엇을 고를지 묻는 질문]" in preview
    assert "[해 보려는 일 질문" not in preview and "[직업 분야 근거" in preview


def test_chat_timing_and_acceptance_turns_keep_timeline(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """시기를 묻는 턴·수락어 턴·분야를 바꾼 턴에는 시기 되풀이 금지가 붙지 않는다."""
    previews, store = _run_thread(monkeypatch, [
        "유튜브를 해도 될까?",
        "혼자 해도 될까?",        # 이어 묻기 — 대상
        "응 알려줘",              # 수락어 — 이어보기 계약
        "직업운은 어때?",         # 시기·흐름을 묻는 말
        "그럼 연애는?",           # 분야 전환
    ])
    assert "[시기 되풀이 금지" in previews[1]
    for other in (previews[2], previews[3], previews[4]):
        assert "[시기 되풀이 금지" not in other
        assert "시기 참고 자료" not in other
    assert "월 단위 흐름에 집중하라" in previews[3]
    # 스레드에는 그 턴이 실제로 답한 분야가 남는다
    assert store.states["pc-t"].last_answer_domain is Domain.RELATIONSHIP
