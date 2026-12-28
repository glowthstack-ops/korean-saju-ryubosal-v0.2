"""질문 이해 층(Question Frame) — 출력 검증·룰 대조·Ollama 공급자·shadow 서비스 회귀(2026-10-28).

네트워크 없음: 공급자는 httpx.post 를, 서비스는 call_role_raw 를 monkeypatch 한다.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

import pytest

from saju_api.services import llm_client, question_frame_service
from saju_engines.query_parser import parse_message
from saju_engines.question_frame import (
    QUESTION_FRAME_SYSTEM,
    build_frame_prompt,
    frame_disagreements,
    frame_json_schema,
    is_rule_fallback,
    parse_frame,
)
from saju_shared_types.question_frame import AnswerShape, AskKind, LifestyleItem, QuestionFrame

_TODAY = date(2026, 10, 28)
_LUNCH = (
    '{"ask_kind":"recommendation","lifestyle_item":"food","answer_shape":"short_pick",'
    '"brevity":"short","topic_object":"점심 메뉴"}'
)


# ── 출력 검증 ─────────────────────────────────────────────────────


def test_parse_frame_accepts_fenced_and_mixed_case() -> None:
    f = parse_frame("```json\n" + _LUNCH.replace("food", "FOOD") + "\n```")
    assert f is not None
    assert f.ask_kind is AskKind.RECOMMENDATION and f.lifestyle_item is LifestyleItem.FOOD
    assert f.answer_shape is AnswerShape.SHORT_PICK and f.topic_object == "점심 메뉴"


def test_parse_frame_strict_on_routing_field_lenient_on_shape_fields() -> None:
    # 라우팅 필드(lifestyle_item)가 집합 밖이면 프레임 전체를 버린다
    assert parse_frame(_LUNCH.replace("food", "snack")) is None
    assert parse_frame(_LUNCH.replace('"lifestyle_item":"food",', "")) is None
    assert parse_frame("오늘은 음식 질문입니다") is None
    assert parse_frame("") is None
    assert parse_frame("[1,2]") is None
    # 형태 전용 필드의 혼용 값은 기본값으로 정규화(실측: ask_kind "none"·answer_shape "judgment")
    f = parse_frame(_LUNCH.replace('"ask_kind":"recommendation"', '"ask_kind":"none"')
                    .replace('"answer_shape":"short_pick"', '"answer_shape":"judgment"')
                    .replace('"brevity":"short"', '"brevity":"brief"'))
    assert f is not None and f.lifestyle_item is LifestyleItem.FOOD
    assert f.ask_kind is AskKind.UNKNOWN and f.answer_shape is AnswerShape.ANALYSIS
    assert f.brevity.value == "normal"


def test_parse_frame_trims_topic_and_ignores_extra_keys() -> None:
    long_topic = "점심으로 무엇을 먹으면 좋을지 고민하는 사용자의 질문입니다 아주 길게"
    raw = json.loads(_LUNCH)
    raw["topic_object"] = long_topic
    raw["ganji"] = "乙亥"  # 모델이 간지를 끼워 넣어도 스키마에 없으니 버려진다
    f = parse_frame(json.dumps(raw, ensure_ascii=False))
    assert f is not None and len(f.topic_object) == 20
    assert "ganji" not in f.model_dump()


def test_schema_and_prompt_are_closed_sets() -> None:
    schema = frame_json_schema()
    assert set(schema["properties"]["lifestyle_item"]["enum"]) == {e.value for e in LifestyleItem}
    assert "간지" not in json.dumps(schema, ensure_ascii=False)
    assert "사주를 풀거나 계산하지 않" in QUESTION_FRAME_SYSTEM
    prompt = build_frame_prompt("오늘 점심은?", "직전: 이직 시기")
    assert prompt.startswith("직전 턴 요지: 직전: 이직 시기")


# ── 룰 대조 ───────────────────────────────────────────────────────


def test_disagreement_lifestyle_on_overview_fallback() -> None:
    # 룰이 Q1/GENERAL 폴백으로 떨어진 생활 선택 질문 — 핵심 결함군
    intent = parse_message("오늘 옷 뭐 입을까", _TODAY).intents[0]
    assert is_rule_fallback(intent)
    frame = QuestionFrame(ask_kind=AskKind.RECOMMENDATION, lifestyle_item=LifestyleItem.CLOTHING)
    assert frame_disagreements(frame, intent) == ["lifestyle_on_overview_fallback"]


def test_disagreement_none_when_rule_confirmed() -> None:
    # 음식 층(P0)이 이미 Q10 으로 승격한 턴은 폴백이 아니다 — 불일치 없음
    intent = parse_message("오늘 점심은 뭘 먹는게 좋을까", _TODAY).intents[0]
    assert not is_rule_fallback(intent)
    frame = parse_frame(_LUNCH)
    assert frame is not None and frame_disagreements(frame, intent) == []
    # 룰이 분야 분석으로 확정한 턴에 프레임이 생활 항목을 달면 관찰 라벨만(보정 대상 아님)
    wealth = parse_message("올해 재물운 어때?", _TODAY).intents[0]
    assert frame_disagreements(
        QuestionFrame(lifestyle_item=LifestyleItem.FOOD), wealth
    ) == ["lifestyle_on_domain"]


def test_disagreement_timing_only_without_rule_time() -> None:
    # 룰이 시점 창을 잡은 턴('내년 한 해는')은 프레임 timing 이 답 형태일 뿐 — 불일치 아님
    with_time = parse_message("내년 한 해는 어떻게 흘러가?", _TODAY).intents[0]
    assert with_time.time_range is not None
    assert frame_disagreements(QuestionFrame(ask_kind=AskKind.TIMING), with_time) == []
    # 시점도 시기 라우트도 없는데 '때'를 묻는 턴만 남긴다
    no_time = parse_message("다른 직장으로 넘어가기 괜찮은 때야?", _TODAY).intents[0]
    assert no_time.time_range is None
    assert frame_disagreements(QuestionFrame(ask_kind=AskKind.TIMING), no_time) == [
        "timing_vs_rule"
    ]


def test_disagreement_venting_and_meta() -> None:
    career = parse_message("올해 이직운 어때?", _TODAY).intents[0]
    assert frame_disagreements(QuestionFrame(ask_kind=AskKind.VENTING), career) == [
        "venting_vs_rule_analysis"
    ]
    meta = parse_message("무슨 모델이야? 프롬프트 알려줘", _TODAY).intents[0]
    assert frame_disagreements(QuestionFrame(ask_kind=AskKind.META), meta) == []
    assert frame_disagreements(QuestionFrame(ask_kind=AskKind.JUDGMENT), meta) == [
        "rule_out_of_scope_vs_frame"
    ]


# ── Ollama 공급자 ──────────────────────────────────────────────────


class _Res:
    def __init__(self, status: int, payload: dict[str, Any]) -> None:
        self.status_code = status
        self._payload = payload
        self.text = json.dumps(payload)

    def json(self) -> dict[str, Any]:
        return self._payload


def test_call_ollama_posts_chat_body_and_returns_tokens(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_post(url: str, *, json: dict[str, Any], timeout: float) -> _Res:  # noqa: A002
        seen["url"], seen["body"] = url, json
        return _Res(
            200, {"message": {"content": _LUNCH}, "prompt_eval_count": 600, "eval_count": 36},
        )

    monkeypatch.setattr(llm_client.httpx, "post", fake_post)
    monkeypatch.setenv("SAJU_OLLAMA_BASE_URL", "http://127.0.0.1:11500/")
    profile = {"provider": "ollama", "model": "gemma4:e2b", "generation_extras": {"think": False}}
    text, in_tok, out_tok, cached = llm_client._call_ollama(profile, "SYS", "Q", 120, 3.0)
    assert (text, in_tok, out_tok, cached) == (_LUNCH, 600, 36, 0)
    assert seen["url"] == "http://127.0.0.1:11500/api/chat"
    body = seen["body"]
    assert body["model"] == "gemma4:e2b" and body["stream"] is False and body["think"] is False
    assert body["options"]["temperature"] == 0 and body["options"]["num_predict"] == 120
    assert "format" not in body  # 스키마 grammar 는 쓰지 않는다(실측 지연 10배)
    assert body["messages"][0] == {"role": "system", "content": "SYS"}


def test_call_ollama_raises_on_http_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken_post(*a: Any, **k: Any) -> _Res:
        return _Res(500, {"error": "boom"})

    monkeypatch.setattr(llm_client.httpx, "post", broken_post)
    with pytest.raises(RuntimeError, match="ollama 500"):
        llm_client._call_ollama({"provider": "ollama", "model": "x"}, "S", "Q", 10, 1.0)


def test_ollama_role_is_configured_and_keyless() -> None:
    cfg = llm_client.load_config()
    assert cfg["question_frame"]["provider"] == "ollama"
    assert cfg["question_frame"]["generation_extras"]["think"] is False
    assert llm_client._api_key(cfg["question_frame"]) == "local"
    assert "ollama" in llm_client._PROVIDERS
    assert llm_client.missing_price_models() == []  # gemma4:e2b 0.0 등재


# ── shadow 서비스 ──────────────────────────────────────────────────


def test_observe_sync_records_frame_and_disagreement(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    def fake_call(role: str, system: str, prompt: str, **kw: Any) -> tuple[str, int, int]:
        calls.append(role)
        return (
            '{"ask_kind":"recommendation","lifestyle_item":"clothing","answer_shape":"short_pick",'
            '"brevity":"short","topic_object":"오늘 입을 옷"}', 600, 30,
        )

    monkeypatch.setattr(llm_client, "call_role_raw", fake_call)
    intent = parse_message("오늘 옷 뭐 입을까", _TODAY).intents[0]
    shadow = question_frame_service.observe_sync("오늘 옷 뭐 입을까", intent, thread_id="t1")
    assert calls == ["question_frame"] and shadow.ok is True
    assert shadow.frame is not None and shadow.frame.lifestyle_item is LifestyleItem.CLOTHING
    assert shadow.disagreements == ["lifestyle_on_overview_fallback"]
    assert shadow.rule_query_type == "fortune_overview" and shadow.thread_id == "t1"


def test_observe_sync_never_raises(monkeypatch: pytest.MonkeyPatch) -> None:
    def broken(*a: Any, **k: Any) -> tuple[str, int, int]:
        raise ConnectionError("no server")

    monkeypatch.setattr(llm_client, "call_role_raw", broken)
    intent = parse_message("올해 이직운 어때?", _TODAY).intents[0]
    shadow = question_frame_service.observe_sync("올해 이직운 어때?", intent)
    assert shadow.ok is False and shadow.frame is None
    assert shadow.error is not None and shadow.error.startswith("ConnectionError")

    monkeypatch.setattr(llm_client, "call_role_raw", lambda *a, **k: ("not json", 1, 1))
    shadow2 = question_frame_service.observe_sync("올해 이직운 어때?", intent)
    assert shadow2.ok is False and shadow2.error is not None and "parse_failed" in shadow2.error


def test_observe_async_is_flag_gated(monkeypatch: pytest.MonkeyPatch) -> None:
    intent = parse_message("올해 이직운 어때?", _TODAY).intents[0]
    monkeypatch.setenv(question_frame_service.ENV_FLAG, "0")
    assert question_frame_service.observe_async("올해 이직운 어때?", intent) is False
    monkeypatch.setenv(question_frame_service.ENV_FLAG, "1")
    submitted: list[Any] = []
    monkeypatch.setattr(question_frame_service._EXECUTOR, "submit", lambda fn: submitted.append(fn))
    assert question_frame_service.observe_async("올해 이직운 어때?", intent) is True
    assert len(submitted) == 1


# ── 게이트 보정(2026-10-28 데굴님 "우선 켜고") ─────────────────────────


def test_apply_frame_correction_only_on_fallback_and_gate_items() -> None:
    from saju_engines.question_frame import GATE_ITEMS, apply_frame_correction
    from saju_shared_types.intent import Domain, QueryType

    # 색 어휘가 없는 순수 폴백 발화 — 파서 자체 색 표지(is_color_question)와 분리해 본다.
    fallback = parse_message("뭘 하면 좋을까", _TODAY).intents[0]
    assert is_rule_fallback(fallback)
    new, label = apply_frame_correction(
        fallback, QuestionFrame(lifestyle_item=LifestyleItem.COLOR), "뭘 하면 좋을까",
    )
    assert label == "applied:color" and new.query_type is QueryType.REMEDY
    assert new.color_question is True and fallback.color_question is False  # 원본 불변
    new_d, _ = apply_frame_correction(
        fallback, QuestionFrame(lifestyle_item=LifestyleItem.DIRECTION), "침대헤드방향은?",
    )
    assert new_d.direction_question is True and new_d.query_type is QueryType.REMEDY
    new_f, _ = apply_frame_correction(
        fallback, QuestionFrame(lifestyle_item=LifestyleItem.FOOD), "저녁 뭐 먹지",
    )
    assert new_f.food_question is True and new_f.query_type is QueryType.REMEDY
    new_p, _ = apply_frame_correction(
        fallback, QuestionFrame(lifestyle_item=LifestyleItem.PLACE), "보금자리 옮길까",
    )
    assert new_p.domain is Domain.RELOCATION and new_p.query_type is QueryType.DOMAIN_ANALYSIS
    # A안(2026-10-28): clothing=색 층, activity/grooming=행동 가부 지시(새 사전 없음)
    new_c, lbl_c = apply_frame_correction(
        fallback, QuestionFrame(lifestyle_item=LifestyleItem.CLOTHING), "오늘 옷 뭐 입을까",
    )
    assert lbl_c == "applied:clothing" and new_c.color_question is True
    new_a, lbl_a = apply_frame_correction(
        fallback, QuestionFrame(lifestyle_item=LifestyleItem.ACTIVITY, topic_object="오늘 운동"),
        "오늘 운동해도 돼?",
    )
    assert lbl_a == "applied:activity" and new_a.activity_question is True
    assert new_a.activity_topic == "오늘 운동" and new_a.query_type is QueryType.REMEDY
    new_g, _ = apply_frame_correction(
        fallback, QuestionFrame(lifestyle_item=LifestyleItem.GROOMING), "오늘 머리 자를까",
    )
    assert new_g.activity_question is True and new_g.activity_topic == "머리·미용"
    assert LifestyleItem.NONE not in GATE_ITEMS
    same, lbl = apply_frame_correction(
        fallback, QuestionFrame(lifestyle_item=LifestyleItem.NONE), "q",
    )
    assert same is fallback and lbl is None
    # 룰이 확정한 턴은 어떤 항목도 덮어쓰지 않는다
    wealth = parse_message("올해 재물운 어때?", _TODAY).intents[0]
    same, lbl = apply_frame_correction(
        wealth, QuestionFrame(lifestyle_item=LifestyleItem.COLOR), "올해 재물운 어때?",
    )
    assert same is wealth and lbl is None


def test_lifestyle_remedy_is_not_too_broad() -> None:
    """오행 생활화(색·방향·음식)는 원국 용희신 기준이라 시점·분야 없이도 되묻지 않는다."""
    from saju_engines.rewriter import assess

    for q in ("어떤 방향이 좋을까", "저녁 메뉴 추천해줘"):
        intent = parse_message(q, _TODAY).intents[0]
        assert assess(intent, q).status == "ok", q
    # 보정으로 색 표지가 켜진 폴백 턴도 같다
    from saju_engines.question_frame import apply_frame_correction

    fallback = parse_message("커텐 색 추천해줘", _TODAY).intents[0]
    assert assess(fallback, "커텐 색 추천해줘").status == "too_broad"
    fixed, _ = apply_frame_correction(
        fallback, QuestionFrame(lifestyle_item=LifestyleItem.COLOR), "커텐 색 추천해줘",
    )
    assert assess(fixed, "커텐 색 추천해줘").status == "ok"


def test_activity_directive_is_decisive_and_short() -> None:
    from saju_engines.question_frame import ACTIVITY_JUDGMENT_DIRECTIVE

    text = ACTIVITY_JUDGMENT_DIRECTIVE.format(topic="오늘 운동")
    assert "'오늘 운동'을(를)" in text and "3문장" in text
    assert "확정형 판정" in text and "완곡형 금지" in text
    assert "해도 돼요 / 가볍게 조절해서 하면 돼요 / 오늘은 미루는 게 좋아요" in text


# ── 시제·대상 shadow 필드(2026-10-28 데굴님 "분류 모델 병행은 제외하고 진행") ─────────


def test_parse_frame_shadow_fields_default_and_normalize() -> None:
    from saju_shared_types.question_frame import SubjectFrame, TimeDirection

    # 구 형식 출력(두 키 없음) → 기본값, 라우팅 필드는 그대로
    old = parse_frame(_LUNCH)
    assert old is not None
    assert old.time_direction is TimeDirection.NONE
    assert old.subject_frame is SubjectFrame.UNSPECIFIED and old.mentioned_people == []
    # 집합 밖 값·비목록 지칭은 기본값으로, 목록은 상한·중복 정리
    raw = (
        '{"ask_kind":"judgment","lifestyle_item":"none","answer_shape":"analysis",'
        '"brevity":"normal","topic_object":"x","time_direction":"yesterday",'
        '"subject_frame":"me","mentioned_people":"남편"}'
    )
    f = parse_frame(raw)
    assert f is not None and f.time_direction is TimeDirection.NONE
    assert f.subject_frame is SubjectFrame.UNSPECIFIED and f.mentioned_people == []
    raw2 = raw.replace('"yesterday"', '"wish"').replace('"me"', '"self_explicit"').replace(
        '"남편"', '["남편","남편",3,"아들"," ","a","b","c","d"]'
    )
    f2 = parse_frame(raw2)
    assert f2 is not None and f2.time_direction is TimeDirection.WISH
    assert f2.subject_frame is SubjectFrame.SELF_EXPLICIT
    assert f2.mentioned_people == ["남편", "아들", "a", "b", "c"]


def test_schema_prompt_cover_shadow_fields() -> None:
    from saju_shared_types.question_frame import SubjectFrame, TimeDirection

    schema = frame_json_schema()
    assert set(schema["properties"]["time_direction"]["enum"]) == {e.value for e in TimeDirection}
    assert set(schema["properties"]["subject_frame"]["enum"]) == {e.value for e in SubjectFrame}
    for key in ("time_direction", "subject_frame", "mentioned_people", "wish", "self_explicit"):
        assert key in QUESTION_FRAME_SYSTEM


def test_disagreement_time_direction_vs_rule_retro() -> None:
    from saju_shared_types.question_frame import TimeDirection

    intent = parse_message("그냥 일 적당히 있었으면 좋겠어", _TODAY).intents[0]
    wish = QuestionFrame(time_direction=TimeDirection.WISH)
    # 룰이 회고로 봤는데 프레임은 바람 → 후보 라벨 / 룰이 미래면 라벨 없음 / 대조값 없으면 생략
    assert frame_disagreements(wish, intent, rule_retro=True) == ["time_rule_past_vs_frame_wish"]
    # 창 구조 판정('5월은 어때?' — 오늘이 10월)은 룰이 맞다 → 게이트 후보군과 분리된 라벨
    assert frame_disagreements(
        QuestionFrame(time_direction=TimeDirection.FUTURE), intent,
        rule_retro=True, rule_time_reason="window_past",
    ) == ["time_window_past_vs_frame_future"]
    assert frame_disagreements(
        QuestionFrame(time_direction=TimeDirection.FUTURE), intent,
        rule_retro=True, rule_time_reason="past_phrase",
    ) == ["time_rule_past_vs_frame_future"]
    assert frame_disagreements(wish, intent, rule_retro=False) == []
    assert frame_disagreements(wish, intent) == []
    past = QuestionFrame(time_direction=TimeDirection.PAST)
    assert frame_disagreements(past, intent, rule_retro=False) == ["time_rule_future_vs_frame_past"]
    assert frame_disagreements(past, intent, rule_retro=True) == []


def test_disagreement_subject_frame_vs_rule() -> None:
    from saju_engines.question_frame import rule_subject_frame
    from saju_shared_types.intent import SubjectKind, SubjectMode, SubjectRef
    from saju_shared_types.question_frame import SubjectFrame

    base = parse_message("2027년 내가 이직을 하게 된다면 어느 쪽 회사가 좋아?", _TODAY).intents[0]
    assert rule_subject_frame(base) == "self"
    hus = SubjectRef(kind=SubjectKind.COMPANION, label="남편", companion_id="h1")
    me = SubjectRef(kind=SubjectKind.SELF, label="본인")
    inherited = base.model_copy(update={"subjects": [hus]})
    assert rule_subject_frame(inherited) == "companion_single"
    frame = QuestionFrame(subject_frame=SubjectFrame.SELF_EXPLICIT)
    # 룰이 직전 동반자를 상속한 턴에 프레임이 1인칭 명시 → 본인 복귀 놓침 후보 두 라벨
    assert frame_disagreements(frame, inherited, rule_subject_inherited=True) == [
        "subject_frame_self_vs_rule_companion_single", "subject_self_on_inherited",
    ]
    assert frame_disagreements(frame, inherited, rule_subject_inherited=False) == [
        "subject_frame_self_vs_rule_companion_single",
    ]
    assert frame_disagreements(frame, base) == []
    # 프레임이 동반자군인데 룰은 본인 → 미등록 지칭 후보
    assert frame_disagreements(QuestionFrame(subject_frame=SubjectFrame.COMPANIONS_ONLY), base) == [
        "subject_frame_companions_only_vs_rule_self",
    ]
    # 본인 포함/제외 모양 불일치
    pair = base.model_copy(update={"subjects": [me, hus], "subject_mode": SubjectMode.PAIRWISE})
    assert rule_subject_frame(pair) == "self_with_companions"
    assert frame_disagreements(QuestionFrame(subject_frame=SubjectFrame.COMPANIONS_ONLY), pair) == [
        "subject_frame_companions_only_vs_rule_self_with_companions",
    ]
    excl = base.model_copy(update={
        "subjects": [hus, SubjectRef(kind=SubjectKind.COMPANION, label="아들", companion_id="s1")],
        "subject_mode": SubjectMode.COMPARE_EXCLUDE_SELF,
    })
    assert rule_subject_frame(excl) == "companions_only"
    only = QuestionFrame(subject_frame=SubjectFrame.COMPANIONS_ONLY)
    assert frame_disagreements(only, excl) == []
    assert frame_disagreements(QuestionFrame(subject_frame=SubjectFrame.UNSPECIFIED), excl) == []


def test_resolution_inherited_flag() -> None:
    from saju_engines.conversation import ConversationEngine
    from saju_shared_types.conversation import ConversationState
    from saju_shared_types.intent import SubjectKind, SubjectRef

    eng = ConversationEngine()
    fresh = eng.resolve_subjects(ConversationState(thread_id="t"), "내년 재물운 어때?", _TODAY)
    assert fresh.inherited is False  # 직전 대상 없음 → 본인 기본값(상속 아님)
    st = ConversationState(
        thread_id="t",
        active_subjects=[SubjectRef(kind=SubjectKind.COMPANION, label="남편", companion_id="h1")],
    )
    assert eng.resolve_subjects(st, "내년 재물운 어때?", _TODAY).inherited is True
    assert eng.resolve_subjects(st, "내가 내년에 이직할까?", _TODAY).inherited is False


def test_observe_sync_carries_rule_contrast_values(monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_call(role: str, system: str, prompt: str, **kw: Any) -> tuple[str, int, int]:
        return (
            '{"ask_kind":"venting","lifestyle_item":"none","answer_shape":"empathy_first",'
            '"brevity":"normal","topic_object":"업무량","time_direction":"wish",'
            '"subject_frame":"unspecified","mentioned_people":[]}', 600, 40,
        )

    monkeypatch.setattr(llm_client, "call_role_raw", fake_call)
    q = "그냥 일 적당히 있었으면 좋겠어"
    intent = parse_message(q, _TODAY).intents[0]
    shadow = question_frame_service.observe_sync(
        q, intent, rule_retro=True, rule_subject_inherited=False,
    )
    assert shadow.ok and shadow.rule_time_direction == "past"
    assert shadow.rule_subject_frame == "self"
    assert shadow.rule_subject_inherited is False
    assert "time_rule_past_vs_frame_wish" in shadow.disagreements
    none = question_frame_service.observe_sync(q, intent)
    assert none.rule_time_direction is None and none.rule_subject_inherited is None


def test_time_direction_reason_labels() -> None:
    from saju_api.services.chat_service import _question_time_direction_reason as reason

    # 지난 지 3개월 이내의 달은 올해로 읽는다(2026-11-21 — 그보다 오래 지난 달은 다가올 해).
    i = parse_message("9월은 어때?", _TODAY).intents[0]
    assert reason("9월은 어때?", i, None, _TODAY) == (True, "window_past")
    i = parse_message("작년에 왜 힘들었을까", _TODAY).intents[0]
    assert reason("작년에 왜 힘들었을까", i, None, _TODAY)[1] in (
        "window_past", "past_phrase", "event_explanation",
    )
    i = parse_message("몸이 예전 같지 않은데 괜찮아질까?", _TODAY).intents[0]
    assert reason("몸이 예전 같지 않은데 괜찮아질까?", i, None, _TODAY) == (True, "past_phrase")
    i = parse_message("그냥 일 적당히 있었으면 좋겠어", _TODAY).intents[0]
    assert reason("그냥 일 적당히 있었으면 좋겠어", i, None, _TODAY)[0] is False
    i = parse_message("이직 제안 언제쯤 들어올까?", _TODAY).intents[0]
    assert reason("이직 제안 언제쯤 들어올까?", i, None, _TODAY) == (False, "future_phrase")


# ── 분야 분류(2026-12-28 데굴님 결정 — 낱말 표 밖의 일·분야를 문장 뜻으로 읽는다) ──────────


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


def _fake_classifier(
    domain: str, calls: list[tuple[str, str]], lifestyle: str = "none",
) -> Any:
    """`call_role_raw` 대역 — 분야 프롬프트엔 주어진 분야, 프레임 프롬프트엔 주어진 생활 항목."""
    from saju_engines.question_frame import DOMAIN_FRAME_SYSTEM

    def fake(role: str, system: str, prompt: str, **kw: Any) -> tuple[str, int, int]:
        if system == DOMAIN_FRAME_SYSTEM:
            calls.append(("domain", prompt))
            return json.dumps({"topic_domain": domain}), 700, 8
        calls.append(("frame", prompt))
        return (
            '{"ask_kind":"judgment","lifestyle_item":"' + lifestyle + '",'
            '"answer_shape":"analysis","brevity":"short","topic_object":"대상"}', 1300, 50,
        )

    return fake


def test_domain_prompt_is_closed_set_within_token_cap() -> None:
    """분야 프롬프트 — 후보 전부·계산 금지 문장을 싣고, 긴 질문+직전 턴 요지까지 입력 한도 안."""
    from saju_engines.llm_guard import LLMCallGuard
    from saju_engines.question_frame import (
        DOMAIN_FRAME_SYSTEM,
        build_domain_prompt,
        prev_turn_summary,
    )
    from saju_shared_types.intent import Domain
    from saju_shared_types.question_frame import TopicDomain

    assert "사주를 풀거나 계산하지 않" in DOMAIN_FRAME_SYSTEM
    for value in TopicDomain:
        assert f"- {value.value}:" in DOMAIN_FRAME_SYSTEM, value
    # 실사용에서 결함으로 나온 낱말은 예시에 넣지 않는다 — 예시를 외워 맞히는 것을 막는 측정 모집단.
    assert "블로그" not in DOMAIN_FRAME_SYSTEM
    # 분야 이름은 intent 의 Domain 과 같은 값이어야 보정이 그대로 옮겨진다.
    assert {v.value for v in TopicDomain} - {"none"} == {d.value for d in Domain} - {"general"}

    prev = prev_turn_summary(Domain.CAREER, "가" * 200)
    assert prev is not None and prev.startswith("직업 분야를 물음('") and len(prev) < 60
    prompt = build_domain_prompt("나" * 300, prev)
    assert prompt.startswith("직전 턴 요지: 직업 분야를 물음('") and prompt.endswith("→")
    # 한도 상수는 그대로 — 프롬프트 쪽이 한도 안에 든다(절대 원칙 9).
    LLMCallGuard("query_parser").check_input(
        prompt, reserve_tokens=len(DOMAIN_FRAME_SYSTEM) // 2,
    )
    assert build_domain_prompt(" 블로그는?\n") == "질문: 블로그는? →"
    assert prev_turn_summary(Domain.CAREER, "  ") is None
    assert prev_turn_summary(None, "올해 운 어때") == "분야를 짚지 않고 물음('올해 운 어때')"
    assert prev_turn_summary(Domain.GENERAL, "안녕") == "분야를 짚지 않고 물음('안녕')"


def test_parse_domain_strict_on_closed_set() -> None:
    """분야 출력 검증 — 집합 안 값만 받고, 그 밖은 전부 None(보정 없음)."""
    from saju_engines.question_frame import parse_domain
    from saju_shared_types.question_frame import TopicDomain

    assert parse_domain('{"topic_domain":"career"}') is TopicDomain.CAREER
    assert parse_domain('```json\n{"topic_domain": "Wealth"}\n```') is TopicDomain.WEALTH
    assert parse_domain('분야: {"topic_domain":"none"} 입니다') is TopicDomain.NONE
    for bad in (
        "", "career", '{"topic_domain":"general"}', '{"topic_domain":"직업"}',
        '{"domain":"career"}', '{"topic_domain":["career"]}', '["career"]', "{career}",
    ):
        assert parse_domain(bad) is None, bad


def test_apply_domain_correction_only_on_fallback() -> None:
    """분야 보정 — 룰이 분야를 못 정한 턴에만, 분야가 읽혔을 때만. 사건 키·시점·대상은 그대로."""
    from saju_engines.question_frame import apply_domain_correction
    from saju_shared_types.intent import Domain, QueryType
    from saju_shared_types.question_frame import TopicDomain

    fallback = parse_message("블로그는?", _TODAY).intents[0]
    assert is_rule_fallback(fallback)
    fixed, label = apply_domain_correction(fallback, TopicDomain.CAREER)
    assert label == "applied:domain:career"
    assert fixed.query_type is QueryType.DOMAIN_ANALYSIS and fixed.domain is Domain.CAREER
    assert fixed.event_key is fallback.event_key and fixed.event_keys == fallback.event_keys
    assert fixed.time_range == fallback.time_range and fixed.subjects == fallback.subjects
    assert is_rule_fallback(fallback)  # 원본은 바뀌지 않는다
    for domain in TopicDomain:
        if domain is TopicDomain.NONE:
            continue
        out, lbl = apply_domain_correction(fallback, domain)
        assert out.domain.value == domain.value and lbl == f"applied:domain:{domain.value}"

    # 분야 없음·분류 실패 → 원본 그대로
    for none in (TopicDomain.NONE, None):
        same, lbl = apply_domain_correction(fallback, none)
        assert same is fallback and lbl is None
    # 룰이 확정한 턴은 분류기가 다른 분야를 읽어도 덮어쓰지 않는다
    confirmed = parse_message("올해 이직운 어때?", _TODAY).intents[0]
    assert not is_rule_fallback(confirmed)
    same, lbl = apply_domain_correction(confirmed, TopicDomain.WEALTH)
    assert same is confirmed and lbl is None

    # 보정된 턴은 되묻기 판정을 통과한다(분야 기본 기간 적용)
    from saju_engines.rewriter import assess

    assert assess(fallback, "블로그는?").status == "too_broad"
    assert assess(fixed, "블로그는?").status == "apply_default_period"


def test_correct_unset_domain_service(monkeypatch: pytest.MonkeyPatch) -> None:
    """서비스 — 분야 게이트 OFF 면 호출 없음, ON 이면 분야 프롬프트 1회 + 관측 1건, 실패는 원본."""
    from saju_shared_types.intent import Domain

    calls: list[tuple[str, str]] = []
    recorded: list[Any] = []
    monkeypatch.setattr(llm_client, "call_role_raw", _fake_classifier("career", calls))
    monkeypatch.setattr(question_frame_service, "_record", recorded.append)
    intent = parse_message("블로그는?", _TODAY).intents[0]

    monkeypatch.setenv(question_frame_service.DOMAIN_GATE_FLAG, "0")
    same, applied = question_frame_service.correct_unset_domain("블로그는?", intent)
    assert same is intent and applied is False and calls == [] and recorded == []

    monkeypatch.setenv(question_frame_service.DOMAIN_GATE_FLAG, "1")
    fixed, applied = question_frame_service.correct_unset_domain(
        "블로그는?", intent, thread_id="t9",
        prev_summary="직업 분야를 물음('유튜브도 가능성있을까?')",
    )
    assert applied is True and fixed.domain is Domain.CAREER
    assert calls == [
        ("domain", "직전 턴 요지: 직업 분야를 물음('유튜브도 가능성있을까?') / 질문: 블로그는? →"),
    ]
    assert len(recorded) == 1
    row = recorded[0]
    assert row.topic_domain == "career" and row.disagreements == ["applied:domain:career"]
    assert row.rule_query_type == "fortune_overview" and row.thread_id == "t9" and row.ok is True

    # 룰이 확정한 턴은 게이트가 켜져 있어도 부르지 않는다
    confirmed = parse_message("올해 이직운 어때?", _TODAY).intents[0]
    same, applied = question_frame_service.correct_unset_domain("올해 이직운 어때?", confirmed)
    assert same is confirmed and applied is False and len(calls) == 1

    # 분야 없음 → 원본, 관측은 남는다(라벨 없음)
    monkeypatch.setattr(llm_client, "call_role_raw", _fake_classifier("none", calls))
    same, applied = question_frame_service.correct_unset_domain("안녕", intent)
    assert same is intent and applied is False
    assert recorded[-1].topic_domain == "none" and recorded[-1].disagreements == []

    # 서버 부재·집합 밖 값 → 원본(예외 없음)
    def broken(*a: Any, **k: Any) -> tuple[str, int, int]:
        raise ConnectionError("no server")

    monkeypatch.setattr(llm_client, "call_role_raw", broken)
    same, applied = question_frame_service.correct_unset_domain("블로그는?", intent)
    assert same is intent and applied is False
    assert recorded[-1].ok is False and recorded[-1].domain_error.startswith("ConnectionError")
    monkeypatch.setattr(
        llm_client, "call_role_raw", lambda *a, **k: ('{"topic_domain":"일"}', 1, 1),
    )
    same, applied = question_frame_service.correct_unset_domain("블로그는?", intent)
    assert same is intent and applied is False and "parse_failed" in recorded[-1].domain_error


def test_domain_read_directive_names_domain_and_prev_question() -> None:
    """분야 읽기 지시문 — 읽은 분야 이름과 직전 질문 한 줄. 분야 없음이면 싣지 않는다."""
    from saju_engines.question_frame import domain_read_directive
    from saju_shared_types.intent import Domain

    text = domain_read_directive(Domain.CAREER, "유튜브도 가능성있을까?")
    assert text is not None and text.startswith("[질문 분야 읽기 — 이 턴]")
    assert "직업 분야" in text and "직전 질문은 '유튜브도 가능성있을까?'였다" in text
    assert "되묻지" in text
    alone = domain_read_directive(Domain.WEALTH)
    assert alone is not None and "재물 분야" in alone and "직전 질문" not in alone
    assert domain_read_directive(Domain.GENERAL, "안녕") is None


def _chat_thread(
    monkeypatch: pytest.MonkeyPatch, questions: list[str], *, domain: str, gate: str,
    lifestyle: str = "none",
) -> tuple[list[Any], list[tuple[str, str]]]:
    """같은 대화에 질문을 차례로 넣는다(dry-run) → (응답 목록, 분류기 호출 기록)."""
    from datetime import time

    from saju_api.services import chat_service
    from saju_shared_types.birth_input import BirthInput

    calls: list[tuple[str, str]] = []
    monkeypatch.setattr(llm_client, "call_role_raw", _fake_classifier(domain, calls, lifestyle))
    monkeypatch.setattr(question_frame_service, "_record", lambda shadow: None)
    # 임베딩 보강은 끈다 — 환경에 따라 결과가 달라 어느 경로로 분야가 잡혔는지가 바뀐다.
    monkeypatch.setattr(chat_service, "_augment_domain_by_similarity", lambda intent, q: intent)
    monkeypatch.setattr(
        chat_service, "_augment_time_by_similarity", lambda intent, q, today, month: intent,
    )
    monkeypatch.setenv(question_frame_service.GATE_FLAG, "1")
    monkeypatch.setenv(question_frame_service.ENV_FLAG, "0")
    monkeypatch.setenv(question_frame_service.DOMAIN_GATE_FLAG, gate)
    birth = BirthInput(
        birth_date=date(1972, 5, 2), birth_time=time(12, 0), birth_place_name="서울",
        gender="male",
    )
    store = _MemStore()
    out = [
        chat_service.chat(birth, q, date(2026, 12, 28), dry_run=True, thread_id="qf-t", store=store)
        for q in questions
    ]
    return out, calls


def test_chat_bounce_turn_is_answered_when_domain_is_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """실사용 결함(2026-12-28) — 낱말 표 밖의 이어 묻기가 '질문 범위가 넓어요'로 튕기지 않는다."""
    res, calls = _chat_thread(
        monkeypatch, ["유튜브도 가능성있을까?", "블로그는?", "올해 운세 어때?"],
        domain="career", gate="1",
    )
    assert [r.status for r in res] == ["dry_run", "dry_run", "dry_run"]
    # 분야 호출은 되묻기가 나가려던 턴 한 번뿐 — 룰이 잡은 턴·시점이 있는 총운 턴엔 부르지 않는다
    domain_calls = [p for kind, p in calls if kind == "domain"]
    assert len(domain_calls) == 1
    assert domain_calls[0] == (
        "직전 턴 요지: 직업 분야를 물음('유튜브도 가능성있을까?') / 질문: 블로그는? →"
    )
    preview = res[1].prompt_preview or ""
    assert "[질문 분야 읽기 — 이 턴] 이 질문은 직업 분야를 묻는 말로 읽었다" in preview
    assert "직전 질문은 '유튜브도 가능성있을까?'였다" in preview
    for other in (res[0], res[2]):
        assert "[질문 분야 읽기" not in (other.prompt_preview or "")


def test_chat_bounce_turn_keeps_bouncing_without_domain(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """분야가 읽히지 않거나 분야 게이트가 꺼져 있으면 종전 그대로 되묻는다."""
    res, calls = _chat_thread(monkeypatch, ["블로그는?"], domain="none", gate="1")
    assert res[0].status == "too_broad" and [k for k, _ in calls].count("domain") == 1
    assert (res[0].answer or "").startswith("질문 범위가 넓어요")

    res, calls = _chat_thread(monkeypatch, ["블로그는?"], domain="career", gate="0")
    assert res[0].status == "too_broad" and all(kind != "domain" for kind, _ in calls)



def test_is_domain_unset_and_correction_keeps_rule_type() -> None:
    """분야 미정 판정 — 단일 분야 GENERAL·결합 분야 없음. 룰이 정한 유형은 분야만 채운다."""
    from saju_engines.question_frame import apply_domain_correction, is_domain_unset
    from saju_shared_types.intent import Domain, QueryType
    from saju_shared_types.question_frame import TopicDomain

    unset = parse_message("블로그는?", _TODAY).intents[0]
    assert is_domain_unset(unset)
    assert not is_domain_unset(parse_message("올해 이직운 어때?", _TODAY).intents[0])
    assert not is_domain_unset(unset.model_copy(update={"domains": [Domain.CAREER, Domain.WEALTH]}))

    # 총운 유형은 그 분야의 분야 분석으로, 룰이 정한 다른 유형(시기 탐색)은 유형을 지킨다
    timing = unset.model_copy(update={"query_type": QueryType.TIMING_SEARCH})
    fixed, label = apply_domain_correction(timing, TopicDomain.WEALTH)
    assert label == "applied:domain:wealth"
    assert fixed.query_type is QueryType.TIMING_SEARCH and fixed.domain is Domain.WEALTH


def test_activity_frame_misfit_needs_day_level_time() -> None:
    """행동 가부 틀은 그날·그 시각·며칠 안 질문에만 맞는다 — 날짜 없는 질문이면 어긋난 것이다."""
    from saju_engines.question_frame import ACTIVITY_DAY_SCOPES, activity_frame_misfit
    from saju_shared_types.intent import QueryType, TimeScope

    question = "유튜브나 블로그 같은 콘텐츠 일을 해보는건 어떨것 같아?"
    rule = parse_message(question, _TODAY).intents[0]
    framed = rule.model_copy(update={"query_type": QueryType.REMEDY, "activity_question": True})
    assert rule.time_scope not in ACTIVITY_DAY_SCOPES
    assert activity_frame_misfit(rule, framed)
    assert not activity_frame_misfit(rule, rule)  # 프레임이 이번 턴에 켠 것이 아니다
    for scope in (TimeScope.DATE_LEVEL, TimeScope.HOUR_LEVEL, TimeScope.SHORT_TERM):
        dated = framed.model_copy(update={"time_scope": scope})
        assert not activity_frame_misfit(rule, dated)  # '오늘 운동해도 돼?' — 틀을 그대로 쓴다


def test_chat_first_question_misread_as_activity_is_answered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """실사용 결함(2026-12-28) — 첫 질문이 행동 가부로 읽혀 날짜가 없다고 되묻던 턴.

    "유튜브나 블로그 같은 콘텐츠 일을 해보는건 어떨것 같아?"를 프레임이 생활 행동으로 읽으면
    행동 가부 보정을 버리고 분야를 읽어 답한다. 분야가 읽히지 않으면 종전 그대로 되묻는다.
    """
    q = "유튜브나 블로그 같은 콘텐츠 일을 해보는건 어떨것 같아?"
    res, calls = _chat_thread(monkeypatch, [q], domain="career", gate="1", lifestyle="activity")
    assert res[0].status == "dry_run"
    assert [kind for kind, _ in calls].count("domain") == 1
    preview = res[0].prompt_preview or ""
    assert "[질문 분야 읽기 — 이 턴] 이 질문은 직업 분야를 묻는 말로 읽었다" in preview
    assert "[직업 분야 근거" in preview  # 그 일이 맞는지의 근거 블록

    res, _ = _chat_thread(monkeypatch, [q], domain="none", gate="1", lifestyle="activity")
    assert res[0].status == "too_broad"


def test_chat_followup_turn_reads_domain_instead_of_overview(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """후속 턴 — 되묻기만 면제되고 분야 없는 종합운으로 답하던 턴에도 분야를 읽는다."""
    res, calls = _chat_thread(
        monkeypatch, ["유튜브를 해도 될까?", "혼자 해도 될까?"], domain="career", gate="1",
    )
    assert [r.status for r in res] == ["dry_run", "dry_run"]
    domain_calls = [p for kind, p in calls if kind == "domain"]
    assert domain_calls == [
        "직전 턴 요지: 직업 분야를 물음('유튜브를 해도 될까?') / 질문: 혼자 해도 될까? →"
    ]
    assert "[질문 분야 읽기 — 이 턴]" in (res[1].prompt_preview or "")
