"""질문 이해 층(Question Frame) — 프롬프트·JSON 검증·룰 대조(순수 함수, LLM 호출 없음).

LLM 호출(사이드이펙트)은 서비스 계층 `saju_api.services.question_frame_service` 가 담당하고,
이 모듈은 ①분류 프롬프트 ②모델 출력 → `QuestionFrame` 검증(집합 밖 값이면 None)
③룰 intent 와의 불일치 분류만 한다. 불일치 분류는 shadow 측정의 축이며, 뒤에 게이트를 켤 때
'룰이 Q1/GENERAL 폴백으로 떨어진 턴만 보정한다'는 범위(데굴님 동의 3)를 그대로 코드 조건으로
쓴다.

점수·간지·시점·판정에는 일절 개입하지 않는다(절대 원칙 1·9) — 라우팅 라벨·답 형태 지시 전용.
"""

from __future__ import annotations

import json
import re

from saju_shared_types.intent import (
    Domain,
    IntentJson,
    QueryType,
    SubjectKind,
    SubjectMode,
    TimeScope,
)
from saju_shared_types.question_frame import (
    AnswerShape,
    AskKind,
    LifestyleItem,
    QuestionFrame,
    SubjectFrame,
    TimeDirection,
    TopicDomain,
)

QUESTION_FRAME_SYSTEM = (
    "너는 사주 상담 챗봇의 '질문 분류기'다. 사주를 풀거나 계산하지 않고, 사용자 질문 한 문장이 "
    "무엇을 어떤 형태로 묻는지만 분류한다. 아래 키를 가진 JSON 객체 하나만 출력한다"
    "(설명·마크다운 금지).\n"
    "- ask_kind: recommendation(무엇을 고를지·추천) | judgment(해도 될지·좋을지 판단) | "
    "timing(언제·시기) | explanation(왜·이유·구조 설명) | comparison(둘 이상 비교·우열) | "
    "venting(감정 토로, 질문 없음) | meta(시스템·모델·프롬프트 질문) | unknown\n"
    "- lifestyle_item: food(음식·끼니·메뉴) | color(색) | clothing(옷·복장) | "
    "direction(방향·방위·자리 배치) | place(장소·지역·여행지) | "
    "activity(운동·외출·약속 등 행동 가부) | "
    "grooming(머리·미용·외모 관리) | none(해당 없음)\n"
    "- answer_shape: short_pick(짧은 선택 추천) | analysis(흐름·근거 분석) | compare_table(비교) | "
    "timeline(시기 나열) | empathy_first(공감 우선) | policy(정책 안내·거절)\n"
    "- brevity: short | normal\n"
    "- topic_object: 질문이 실제로 묻는 대상(한국어 명사구, 20자 이내. "
    "예: '점심 메뉴', '이직 시기')\n"
    "- time_direction: past(이미 지난 일을 묻는다) | future(앞으로를 묻는다) | "
    "wish(바람·소원 — '~았/었으면 좋겠다'는 과거형 어미여도 과거가 아니다) | "
    "counterfactual(반사실 — '그때 ~했으면 어땠을까') | none(시간 방향 없음)\n"
    "- subject_frame: self_explicit(1인칭 명시 — '내가', '나는', '내 사주') | "
    "companion_single(제3자 한 명 — '남편의', '아들 운') | "
    "companions_only(본인을 뺀 둘 이상 — '남편이랑 아들 둘만') | "
    "self_with_companions(본인 포함 둘 이상 — '남편이랑 내 궁합', '우리 둘') | "
    "all(등록 전체 — '우리 가족 모두') | unspecified(대상 언급 없음)\n"
    "- mentioned_people: 질문에 나온 사람 지칭 원문 목록(호칭·이름, 최대 5개. 없으면 [])\n"
    "규칙: 각 키의 값은 반드시 그 키에 적힌 후보 중 하나만 쓴다(다른 키의 후보를 섞지 말 것 — "
    "ask_kind 에 analysis/none, answer_shape 에 normal/judgment 는 틀린 값). 질문이 아니거나 "
    "뜻이 불분명한 짧은 발화는 ask_kind=unknown, answer_shape=analysis, brevity=short 로 둔다. "
    "'내가 보기엔'·'제 생각엔' 같은 관점 표현은 대상 지정이 아니다(subject_frame 은 그 문장이 "
    "실제로 누구의 운을 묻는지로 정한다).\n"
    "예시:\n"
    '질문: 오늘 점심은 뭘 먹는게 좋을까 → {"ask_kind":"recommendation","lifestyle_item":"food",'
    '"answer_shape":"short_pick","brevity":"short","topic_object":"점심 메뉴",'
    '"time_direction":"future","subject_frame":"unspecified","mentioned_people":[]}\n'
    '질문: 올해 이직운 어때? → {"ask_kind":"judgment","lifestyle_item":"none",'
    '"answer_shape":"analysis","brevity":"normal","topic_object":"올해 이직 흐름",'
    '"time_direction":"future","subject_frame":"unspecified","mentioned_people":[]}\n'
    '질문: 언제 결혼하게 될까 → {"ask_kind":"timing","lifestyle_item":"none",'
    '"answer_shape":"timeline","brevity":"normal","topic_object":"결혼 시기",'
    '"time_direction":"future","subject_frame":"unspecified","mentioned_people":[]}\n'
    '질문: 아빠가 너무 혼내서 힘들어 → {"ask_kind":"venting","lifestyle_item":"none",'
    '"answer_shape":"empathy_first","brevity":"normal","topic_object":"아버지와의 갈등",'
    '"time_direction":"none","subject_frame":"unspecified","mentioned_people":["아빠"]}\n'
    '질문: 오늘 머리 자르러 가도 될까 → {"ask_kind":"judgment","lifestyle_item":"grooming",'
    '"answer_shape":"short_pick","brevity":"short","topic_object":"오늘 미용실",'
    '"time_direction":"future","subject_frame":"unspecified","mentioned_people":[]}\n'
    '질문: 그냥 일 적당히 있었으면 좋겠어 → {"ask_kind":"venting","lifestyle_item":"none",'
    '"answer_shape":"empathy_first","brevity":"normal","topic_object":"업무량",'
    '"time_direction":"wish","subject_frame":"unspecified","mentioned_people":[]}\n'
    '질문: 2027년 내가 이직을 하게 된다면 어느 쪽 회사가 좋아? → {"ask_kind":"recommendation",'
    '"lifestyle_item":"direction","answer_shape":"short_pick","brevity":"normal",'
    '"topic_object":"이직 시 회사 방향","time_direction":"future","subject_frame":"self_explicit",'
    '"mentioned_people":[]}\n'
    '질문: 남편이랑 아들 둘만 놓고 누가 더 재물운이 좋아? → {"ask_kind":"comparison",'
    '"lifestyle_item":"none","answer_shape":"compare_table","brevity":"normal",'
    '"topic_object":"남편·아들 재물운 비교","time_direction":"none",'
    '"subject_frame":"companions_only","mentioned_people":["남편","아들"]}\n'
    '질문: 작년에 왜 그렇게 힘들었을까 → {"ask_kind":"explanation","lifestyle_item":"none",'
    '"answer_shape":"analysis","brevity":"normal","topic_object":"작년 어려움의 이유",'
    '"time_direction":"past","subject_frame":"unspecified","mentioned_people":[]}'
)


def build_frame_prompt(question: str, prev_summary: str | None = None) -> str:
    """사용자 질문(+직전 턴 요지 한 줄) → 분류기 입력."""
    q = question.strip().replace("\n", " ")
    if prev_summary:
        return f"직전 턴 요지: {prev_summary.strip()[:80]}\n질문: {q}\nJSON:"
    return f"질문: {q}\nJSON:"


def frame_json_schema() -> dict:
    """Ollama 구조화 출력(format)에 넘길 JSON 스키마 — enum 닫힌 집합 그대로."""
    return {
        "type": "object",
        "properties": {
            "ask_kind": {"type": "string", "enum": [e.value for e in AskKind]},
            "lifestyle_item": {"type": "string", "enum": [e.value for e in LifestyleItem]},
            "answer_shape": {"type": "string", "enum": [e.value for e in AnswerShape]},
            "brevity": {"type": "string", "enum": ["short", "normal"]},
            "topic_object": {"type": "string"},
            "time_direction": {"type": "string", "enum": [e.value for e in TimeDirection]},
            "subject_frame": {"type": "string", "enum": [e.value for e in SubjectFrame]},
            "mentioned_people": {"type": "array", "items": {"type": "string"}},
        },
        "required": [
            "ask_kind", "lifestyle_item", "answer_shape", "brevity", "topic_object",
            "time_direction", "subject_frame", "mentioned_people",
        ],
    }


_FENCE_RE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE | re.MULTILINE)


_ASK_VALUES = frozenset(e.value for e in AskKind)
_SHAPE_VALUES = frozenset(e.value for e in AnswerShape)
_ITEM_VALUES = frozenset(e.value for e in LifestyleItem)
_TIME_VALUES = frozenset(e.value for e in TimeDirection)
_SUBJECT_VALUES = frozenset(e.value for e in SubjectFrame)


def parse_frame(text: str) -> QuestionFrame | None:
    """모델 출력 → QuestionFrame. JSON 이 아니거나 라우팅 필드(lifestyle_item)가 집합 밖이면 None.

    형태 전용 필드(ask_kind·answer_shape·brevity)는 소형 모델이 다른 키의 후보를 섞어 쓰는 일이
    잦다(실측 2026-10-28: '침대헤드방향은?' → ask_kind "none", '보금자리 옮길까' → answer_shape
    "judgment" — lifestyle_item 은 둘 다 맞았다). 이 셋은 집합 밖이면 기본값(unknown/analysis/
    normal)으로 정규화하고, 라우팅에 쓰이는 lifestyle_item 만 엄격하게 본다(집합 밖 → 폐기).
    """
    if not text or not text.strip():
        return None
    body = _FENCE_RE.sub("", text.strip()).strip()
    start, end = body.find("{"), body.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        raw = json.loads(body[start:end + 1])
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    lowered = {k: (v.strip().lower() if isinstance(v, str) and k != "topic_object" else v)
               for k, v in raw.items()}
    if lowered.get("lifestyle_item") not in _ITEM_VALUES:
        return None
    if lowered.get("ask_kind") not in _ASK_VALUES:
        lowered["ask_kind"] = AskKind.UNKNOWN.value
    if lowered.get("answer_shape") not in _SHAPE_VALUES:
        lowered["answer_shape"] = AnswerShape.ANALYSIS.value
    if lowered.get("brevity") not in ("short", "normal"):
        lowered["brevity"] = "normal"
    # shadow 필드(2026-10-28) — 집합 밖·누락은 기본값(none/unspecified). 라우팅에 쓰이지 않는다.
    if lowered.get("time_direction") not in _TIME_VALUES:
        lowered["time_direction"] = TimeDirection.NONE.value
    if lowered.get("subject_frame") not in _SUBJECT_VALUES:
        lowered["subject_frame"] = SubjectFrame.UNSPECIFIED.value
    if not isinstance(raw.get("mentioned_people"), list):
        lowered["mentioned_people"] = []
    else:
        lowered["mentioned_people"] = raw["mentioned_people"]
    try:
        return QuestionFrame.model_validate(lowered)
    except ValueError:
        return None


# ── 룰 대조 — shadow 측정 축이자 향후 게이트 조건 ─────────────────────

_TIMING_RULE = frozenset({QueryType.TIMING_SEARCH, QueryType.DATE_RECOMMENDATION})
_COMPARE_RULE = frozenset({QueryType.COMPARISON, QueryType.DECISION_SUPPORT})


def is_rule_fallback(intent: IntentJson) -> bool:
    """룰이 아무 규칙에도 걸리지 않아 Q1 총운 + GENERAL 로 떨어진 턴 — 프레임 보정 허용 범위."""
    return intent.query_type is QueryType.FORTUNE_OVERVIEW and intent.domain is Domain.GENERAL


# 게이트 보정 대상(2026-10-28 데굴님 "우선 켜고" → 같은 날 "권장대로" A안으로 확장).
# clothing 은 색 층으로 본다(검색 결과 오행↔옷 대응은 색만 통용, 소재·패턴 기준 없음).
# activity/grooming 은 새 사전 없이 **답 형태 지시**만(그날 일운 길흉으로 가부 판정) — 시점이 없으면
# B3 판정표대로 되묻는다(too_broad 면제 대상 아님).
GATE_ITEMS: frozenset[LifestyleItem] = frozenset({
    LifestyleItem.COLOR, LifestyleItem.CLOTHING, LifestyleItem.DIRECTION, LifestyleItem.FOOD,
    LifestyleItem.PLACE, LifestyleItem.ACTIVITY, LifestyleItem.GROOMING,
})

ACTIVITY_JUDGMENT_DIRECTIVE = (
    "[행동 가부 질문 — 말미 고정] 이 턴은 '{topic}'을(를) 해도 되는지 묻는 질문이고 전체 3문장 "
    "이내다. ①첫 문장은 **확정형 판정 한 문장** — 질문한 날의 일운 길흉([질문한 날짜의 일운]·"
    "[해당 일 일운])을 근거로 '해도 돼요 / 가볍게 조절해서 하면 돼요 / 오늘은 미루는 게 좋아요' "
    "중 하나를 쉬운 말로 단정한다(첫 문장엔 한자·오행 원어 금지, '어떨까요' 같은 완곡형 금지). "
    "②둘째 문장은 이유 한 문장(그날 운의 결을 쉬운 말로). ③조절이 필요하면 강도·시간대·동반자 "
    "조절 권고 한 문장 — 기신이어도 '하지 말라'로 단정하지 않는다. 건강·안전에 닿는 행동(운동·"
    "시술 등)은 의료 조언이 아님을 한 구절로. 금지: 일·재물·관계·건강 영역별 총운, 사건·시기 나열, "
    "성격 서사. 질문(해도 되나)에 답하지 않고 그날 운세로 바꿔 답하는 것은 금지."
)


def apply_frame_correction(
    intent: IntentJson, frame: QuestionFrame, question: str
) -> tuple[IntentJson, str | None]:
    """룰 Q1/GENERAL 폴백 턴에 프레임 생활 항목을 적용한다 → (보정 intent, 적용 라벨|None).

    룰이 확정한 턴(`is_rule_fallback` False)·게이트 밖 항목이면 원본 그대로 None. 보정은 각 항목이
    이미 가진 룰 경로를 **그대로 켜는 것**이다 — 색/방향/음식은 Q10 REMEDY + 해당 표지, 장소는 거주·
    지역 분야 분석. 점수·시점·간지·판정에는 손대지 않는다.
    """
    if not is_rule_fallback(intent) or frame.lifestyle_item not in GATE_ITEMS:
        return intent, None
    item = frame.lifestyle_item
    if item in (LifestyleItem.COLOR, LifestyleItem.CLOTHING):
        from .yongsin_color import detect_asked_colors

        new = intent.model_copy(update={
            "query_type": QueryType.REMEDY, "color_question": True,
            "colors_asked": detect_asked_colors(question),
        })
    elif item in (LifestyleItem.ACTIVITY, LifestyleItem.GROOMING):
        new = intent.model_copy(update={
            "query_type": QueryType.REMEDY, "activity_question": True,
            "activity_topic": frame.topic_object or ("머리·미용" if item is LifestyleItem.GROOMING
                                                     else "그 행동"),
        })
    elif item is LifestyleItem.DIRECTION:
        new = intent.model_copy(update={
            "query_type": QueryType.REMEDY, "direction_question": True,
        })
    elif item is LifestyleItem.FOOD:
        from .yongsin_food import detect_asked_foods

        new = intent.model_copy(update={
            "query_type": QueryType.REMEDY, "food_question": True,
            "foods_asked": detect_asked_foods(question),
        })
    else:  # PLACE — 거주·지역 추천형(docs/08 D2-1·D2-3)은 거주 도메인 분야 분석 경로
        new = intent.model_copy(update={
            "query_type": QueryType.DOMAIN_ANALYSIS, "domain": Domain.RELOCATION,
        })
    return new, f"applied:{item.value}"


# ── 분야 분류(2026-12-28 데굴님 결정) — 낱말 표 밖의 일·분야를 문장 뜻으로 읽는 별도 호출 ──────
#
# 룰 파서의 분야 판정은 낱말 표에 기대므로 표에 없는 일("웹소설 써 볼까", "블로그는?")은 Q1 총운 +
# GENERAL 로 떨어지고, 시점이 없으면 '질문 범위가 넓어요' 되묻기가 된다. 프레임 프롬프트에 키를 더
# 얹지 않고 **분야만 묻는 작은 호출**을 따로 둔다 — ①프레임 프롬프트는 분류기 입력 한도(2,000토큰)에
# 이미 가깝고 ②생활 항목 보정의 측정 결과를 건드리지 않으며 ③소형 모델은 한 가지 일만 시킬 때 더
# 정확하다(실측 2026-12-28: 지연 p50 119ms).
#
# **적용 범위는 되묻기가 나가려는 턴(과 행동 가부 틀이 맞지 않는 턴)뿐이다** —
# `needs_domain_reading`. 룰이 유형을 정했든(보완·시기) 프레임이 생활 항목으로 읽었든, 되묻기가
# 나가려는 턴이면 분야를 읽는다 — 어떤 경로로 왔는지가 아니라 '되물으려 한다'는 결과를 기준으로
# 삼아야 같은 결함이 다른 입구로 남지 않는다. 폴백 턴 전체에 걸지는 않는다: 이미 잘 답하던 질문
# (성향·부부 상담·사실 제시형 반문 등 문자열 표지로 각자의 답 틀을 타는 질문)까지 분야 분석 경로로
# 옮겨진다(실측: 폴백 고유 질문 217개 중 51개에 분야가 붙는다). 되묻기 턴에서는 틀려도 잃는 것이
# '되묻기 한 번'뿐이고, 맞으면 사용자가 다시 묻지 않아도 된다.

DOMAIN_FRAME_SYSTEM = (
    "너는 사주 상담 챗봇의 '질문 분야 분류기'다. 사주를 풀거나 계산하지 않고, 사용자 질문이 삶의 "
    "어느 분야를 묻는지만 고른다. {\"topic_domain\":\"값\"} 꼴의 JSON 객체 하나만 출력한다"
    "(설명·마크다운 금지).\n"
    "값 후보:\n"
    "- career: 일·직업·직무·취업·이직·사업·부업·장사, 그리고 방송·글·그림·앱·가게처럼 스스로 벌여 "
    "보려는 일과 그 일이 될지·맞을지\n"
    "- wealth: 돈·수입·투자·주식·코인·부동산 매매·빚·복권\n"
    "- relationship: 연애·결혼·이별·부부·가족·자녀·친구·직장 사람과의 사이\n"
    "- health: 몸·마음 건강·병·수술·체력\n"
    "- education: 공부·시험·합격·자격증·진학·유학\n"
    "- relocation: 이사·거주·집 옮기기·지역·해외 이주\n"
    "- none: 특정 분야 없음 — 전체 운세, 인사·잡담, 음식·색·옷·방향 같은 생활 선택, 사주 용어 "
    "설명, 뜻을 알 수 없는 말\n"
    "규칙: ①질문이 실제로 묻는 분야를 고른다 — 어디서 보았는지('유튜브에서 봤는데')나 누구에게 "
    "들었는지는 분야가 아니다. ②'직전 턴 요지'가 주어졌고 질문이 '~는?'·'~도 괜찮아?'처럼 대상만 "
    "바꿔 짧게 이어 묻는 말이면, 새 대상을 직전 턴의 분야 안에서 읽는다. 질문이 다른 분야를 분명히 "
    "말하면 그 분야를 쓴다. ③'올해 운 어때'·'내 사주 봐줘'·'앞으로 무슨 일이 생길까'처럼 분야를 "
    "짚지 않은 말은 none 이다 — 억지로 고르지 않는다. ④'고마워'·'ㅋㅋ'·'알겠어'·'그렇구나' 같은 "
    "인사·맞장구는 직전 턴 요지가 있어도 none 이다. ⑤감정만 털어놓는 말도 무엇 때문인지 드러나면 "
    "그 분야를 쓴다. ⑥누구인지 알리거나 등록했다고만 하는 말('남편이야', '친구 사주 추가했어')과, "
    "직전 턴 요지 없이는 무엇을 묻는지 알 수 없는 조각('몇 월쯤이 좋을까', '순위를 매겨줘')은 "
    "none 이다.\n"
    "예시:\n"
    "질문: 웹소설 써 보는 건 어떨까요? → {\"topic_domain\":\"career\"}\n"
    "질문: 카페 차려도 될까 → {\"topic_domain\":\"career\"}\n"
    "질문: 요즘 왜 이렇게 돈이 안 모이지 → {\"topic_domain\":\"wealth\"}\n"
    "질문: 그 사람이랑 다시 잘될 수 있을까 → {\"topic_domain\":\"relationship\"}\n"
    "질문: 허리가 계속 아픈데 괜찮을까 → {\"topic_domain\":\"health\"}\n"
    "질문: 편입 준비해도 될까요 → {\"topic_domain\":\"education\"}\n"
    "질문: 제주도로 내려가 살까 → {\"topic_domain\":\"relocation\"}\n"
    "질문: 올해 운세 어때? → {\"topic_domain\":\"none\"}\n"
    "질문: 앞으로 나한테 무슨 일이 생길까 → {\"topic_domain\":\"none\"}\n"
    "질문: 인스타에서 봤는데 올해 삼재래요 → {\"topic_domain\":\"none\"}\n"
    "질문: 동생 사주 등록했어요 → {\"topic_domain\":\"none\"}\n"
    "질문: 그럼 언제가 제일 좋아? → {\"topic_domain\":\"none\"}\n"
    "질문: 오늘 뭐 입지 → {\"topic_domain\":\"none\"}\n"
    "직전 턴 요지: 재물 분야를 물음('주식은 어때?') / 질문: 코인은? → "
    "{\"topic_domain\":\"wealth\"}\n"
    "직전 턴 요지: 직업 분야를 물음('공무원은 어때?') / 질문: 그럼 내년 연애운은? → "
    "{\"topic_domain\":\"relationship\"}\n"
    "직전 턴 요지: 직업 분야를 물음('이직해도 될까?') / 질문: 고마워요 → "
    "{\"topic_domain\":\"none\"}"
)

_DOMAIN_VALUES = frozenset(e.value for e in TopicDomain)

# 직전 턴 요지에 쓰는 분야 이름(사용자 노출 없음 — 분류기 입력 전용).
_DOMAIN_KO: dict[Domain, str] = {
    Domain.CAREER: "직업", Domain.WEALTH: "재물", Domain.RELATIONSHIP: "관계",
    Domain.HEALTH: "건강", Domain.EDUCATION: "학업", Domain.RELOCATION: "거주",
}


def prev_turn_summary(prev_domain: Domain | None, prev_question: str) -> str | None:
    """직전 턴 요지 한 줄 — "직업 분야를 물음('AI 관련 직무는 어때?')". 직전 질문이 없으면 None.

    분야 분류기가 '블로그는?' 같은 이어 묻는 말을 읽을 때만 쓰는 입력이다. 분야를 **규칙으로
    이어받게 하지 않는다**(데굴님 2026-12-28: 승계 규칙은 오동작 위험이 크다) — 요지는 재료일 뿐,
    분야는 분류기가 질문 문장과 함께 읽어 정하고 다른 분야를 말한 질문은 그 분야로 간다.
    """
    q = prev_question.strip().replace("\n", " ")
    if not q:
        return None
    q = q[:40]
    name = _DOMAIN_KO.get(prev_domain) if prev_domain is not None else None
    return f"{name} 분야를 물음('{q}')" if name else f"분야를 짚지 않고 물음('{q}')"


def build_domain_prompt(question: str, prev_summary: str | None = None) -> str:
    """사용자 질문(+직전 턴 요지 한 줄) → 분야 분류기 입력. 예시 줄과 같은 꼴로 싣는다."""
    q = question.strip().replace("\n", " ")
    if prev_summary:
        return f"직전 턴 요지: {prev_summary.strip()[:80]} / 질문: {q} →"
    return f"질문: {q} →"


def parse_domain(text: str) -> TopicDomain | None:
    """분야 분류기 출력 → TopicDomain. JSON 이 아니거나 값이 집합 밖이면 None(보정 없음)."""
    if not text or not text.strip():
        return None
    body = _FENCE_RE.sub("", text.strip()).strip()
    start, end = body.find("{"), body.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        raw = json.loads(body[start:end + 1])
    except ValueError:
        return None
    if not isinstance(raw, dict):
        return None
    value = raw.get("topic_domain")
    if not isinstance(value, str) or value.strip().lower() not in _DOMAIN_VALUES:
        return None
    return TopicDomain(value.strip().lower())


def is_domain_unset(intent: IntentJson) -> bool:
    """룰이 분야를 정하지 못한 턴 — 단일 분야가 GENERAL 이고 결합 분야 목록도 비었다.

    되묻기 판정(`rewriter.assess` 의 too_broad)이 나는 턴은 모두 이 상태다(분야가 있으면 분야 기본
    기간이 적용된다). 분야 보정은 이 상태에서만 한다 — 룰이 정한 분야는 덮어쓰지 않는다.
    """
    return intent.domain is Domain.GENERAL and not intent.domains


def apply_domain_correction(
    intent: IntentJson, domain: TopicDomain | None
) -> tuple[IntentJson, str | None]:
    """룰이 분야를 정하지 못한 턴에 분류기 분야를 적용한다 → (보정 intent, 적용 라벨|None).

    룰이 분야를 정한 턴(`is_domain_unset` False)·분야 없음(none/None)이면 원본 그대로 None. 보정은
    **분야를 채우는 것**뿐이다 — 유형이 Q1 총운이면 그 분야의 분야 분석(Q3)으로 옮기고, 룰이 정한
    다른 유형(시기·택일·보완 등)은 그대로 둔다. 사건 키·시점·점수·간지·판정에는 손대지 않는다.
    호출 범위(되묻기가 나가려는 턴 등)는 호출자가 정한다.
    """
    if not is_domain_unset(intent) or domain is None or domain is TopicDomain.NONE:
        return intent, None
    update: dict[str, object] = {"domain": Domain(domain.value)}
    if intent.query_type is QueryType.FORTUNE_OVERVIEW:
        update["query_type"] = QueryType.DOMAIN_ANALYSIS
    return intent.model_copy(update=update), f"applied:domain:{domain.value}"


# 행동 가부 틀(`ACTIVITY_JUDGMENT_DIRECTIVE`)이 맞는 시점 — 그날·그 시각·며칠 안. 이 틀은 '그날 해도
# 되나'를 일운으로 답한다. 날짜 단위 시점이 없는 질문("콘텐츠 일을 해보는 건 어떨 것 같아?"·"올해
# 가게를 해볼까")을 프레임이 행동 가부로 읽었으면 틀이 맞지 않는다.
ACTIVITY_DAY_SCOPES: frozenset[TimeScope] = frozenset({
    TimeScope.DATE_LEVEL, TimeScope.HOUR_LEVEL, TimeScope.SHORT_TERM,
})


def activity_frame_misfit(rule_intent: IntentJson, intent: IntentJson) -> bool:
    """프레임 보정이 이번 턴에 행동 가부 표지를 켰는데 날짜 단위 시점이 없는가.

    rule_intent 는 프레임 보정 전(룰·임베딩 보강까지 끝난) 의도, intent 는 프레임 보정 뒤 의도다.
    참이면 호출자는 행동 가부 보정을 버리고 보정 전 의도로 되돌린 뒤 분야를 읽는다(2026-12-28
    실사용: "유튜브나 블로그 같은 콘텐츠 일을 해보는건 어떨것 같아?"가 행동 가부로 읽혀, 날짜가
    없다는 이유로 되물었다). '오늘 운동해도 돼?'처럼 날짜가 있는 질문은 거짓 — 틀을 그대로 쓴다.
    """
    return (
        intent is not rule_intent
        and intent.activity_question
        and intent.time_scope not in ACTIVITY_DAY_SCOPES
    )


_DOMAIN_READ_HEAD = (
    "[질문 분야 읽기 — 이 턴] 이 질문은 {name} 분야를 묻는 말로 읽었다. 질문에 나온 대상을 "
    "이 사람이 {name} 분야에서 해 보려는 일·고민으로 받아 첫 문장부터 그것에 답한다 — 분야나 "
    "기간을 되묻지 않고, 전체 운세로 넓히지 않는다."
)
_DOMAIN_READ_PREV = (
    " 직전 질문은 '{prev}'였다 — 이번 질문이 대상만 바꿔 이어 물은 말이면 같은 물음(될지·맞을지·"
    "언제인지)을 이번 대상에 대해 답하고, 직전 답을 되풀이하지 않는다."
)


def domain_read_directive(domain: Domain, prev_question: str = "") -> str | None:
    """분야 보정이 걸린 턴의 말미 지시문 — 어느 분야로 읽었는지와 직전 질문 한 줄.

    분류기가 분야를 읽은 턴은 질문 문장이 짧거나('블로그는?') 낱말 표 밖이라, 답하는 LLM 이 무엇을
    묻는지 놓치지 않게 읽은 분야를 그대로 알린다. 분야 없음(GENERAL)이면 None. 문체·범위 지시일 뿐
    점수·간지·시점·판정에는 닿지 않는다.
    """
    name = _DOMAIN_KO.get(domain)
    if name is None:
        return None
    out = _DOMAIN_READ_HEAD.format(name=name)
    prev = prev_question.strip().replace("\n", " ")[:60]
    if prev:
        out += _DOMAIN_READ_PREV.format(prev=prev)
    return out


def rule_subject_frame(intent: IntentJson) -> str:
    """룰이 확정한 대상 틀을 프레임과 같은 어휘로 — self / companion_single / companions_only /
    self_with_companions. ID·별칭은 보지 않고 모양(본인 포함 여부·인원)만 본다."""
    subs = list(intent.subjects)
    has_self = any(s.kind is SubjectKind.SELF for s in subs)
    others = [s for s in subs if s.kind is not SubjectKind.SELF]
    if not others:
        return "self"
    if intent.subject_mode is SubjectMode.COMPARE_EXCLUDE_SELF or (
        not has_self and len(others) >= 2
    ):
        return "companions_only"
    if has_self or intent.subject_mode is SubjectMode.PAIRWISE:
        return "self_with_companions"
    return "companion_single"


_GROUP_FRAMES = frozenset({
    SubjectFrame.COMPANION_SINGLE, SubjectFrame.COMPANIONS_ONLY,
    SubjectFrame.SELF_WITH_COMPANIONS, SubjectFrame.ALL,
})


def frame_disagreements(
    frame: QuestionFrame,
    intent: IntentJson,
    *,
    rule_retro: bool | None = None,
    rule_time_reason: str | None = None,
    rule_subject_inherited: bool | None = None,
) -> list[str]:
    """프레임과 룰 intent 의 불일치 라벨(없으면 빈 목록). 측정·검수용 — 라우팅을 바꾸지 않는다.

    rule_retro: 채팅의 회고 판정(`_question_time_direction`) — None 이면 시제 대조를 건너뛴다.
    rule_time_reason: 그 판정의 근거(`_question_time_direction_reason`). 창 구조 판정(window_*)은
        오늘 날짜를 모르는 프레임이 어긋나도 룰이 맞다 — `time_window_*` 로 따로 세고 게이트 후보
        군(`time_rule_*`)에서 뺀다(2026-10-28 측정: '5월은 어때?'류 24건 중 대부분이 이 잡음).
    rule_subject_inherited: 룰이 A0 4순위(직전 대상 상속)로 대상을 정했는가 — 상속 턴에 프레임이
        1인칭 명시를 읽으면 '본인 복귀 놓침' 후보(2026-10-28 실로그 "2027년 내가 이직을 …").
    """
    out: list[str] = []
    if frame.lifestyle_item is not LifestyleItem.NONE and is_rule_fallback(intent):
        out.append("lifestyle_on_overview_fallback")  # '오늘 옷 뭐 입을까' 류 — 핵심 결함군
    if (
        frame.lifestyle_item is not LifestyleItem.NONE
        and intent.query_type is QueryType.DOMAIN_ANALYSIS
    ):
        out.append("lifestyle_on_domain")  # 룰이 분야 분석으로 확정 — 보정 대상 아님, 관찰만
    if frame.ask_kind is AskKind.VENTING and intent.query_type is not QueryType.EMOTIONAL_SUPPORT:
        out.append("venting_vs_rule_analysis")
    if frame.ask_kind is not AskKind.VENTING and intent.query_type is QueryType.EMOTIONAL_SUPPORT:
        out.append("rule_venting_vs_frame_question")
    # 룰이 시점 창을 잡았으면('내년 한 해는', '5월은 어때?') 프레임의 timing 은 답 형태일 뿐 라우팅
    # 충돌이 아니다 — 시점도 시기 라우트도 없는데 프레임만 '언제'를 읽은 경우('괜찮은 때야?')만
    # 남긴다.
    if (
        frame.ask_kind is AskKind.TIMING
        and intent.query_type not in _TIMING_RULE
        and intent.time_range is None
    ):
        out.append("timing_vs_rule")
    if frame.ask_kind is AskKind.COMPARISON and intent.query_type not in _COMPARE_RULE:
        out.append("comparison_vs_rule")
    if frame.ask_kind is AskKind.META and intent.query_type is not QueryType.OUT_OF_SCOPE:
        out.append("meta_vs_rule")
    if frame.ask_kind is not AskKind.META and intent.query_type is QueryType.OUT_OF_SCOPE:
        out.append("rule_out_of_scope_vs_frame")
    # ── 시제(shadow) — 룰 회고 판정 vs 프레임 time_direction ──
    _structural = (rule_time_reason or "").startswith("window_")
    _time_head = "time_window" if _structural else "time_rule"
    if rule_retro is True and frame.time_direction in (TimeDirection.WISH, TimeDirection.FUTURE):
        out.append(f"{_time_head}_past_vs_frame_{frame.time_direction.value}")  # '있었으면' 류 후보
    if rule_retro is False and frame.time_direction in (
        TimeDirection.PAST, TimeDirection.COUNTERFACTUAL,
    ):
        out.append(f"{_time_head}_future_vs_frame_{frame.time_direction.value}")
    # ── 대상(shadow) — 룰 대상 틀 vs 프레임 subject_frame(ID 매핑은 대조하지 않는다) ──
    rule_subj = rule_subject_frame(intent)
    if frame.subject_frame is SubjectFrame.SELF_EXPLICIT and rule_subj != "self":
        out.append(f"subject_frame_self_vs_rule_{rule_subj}")
        if rule_subject_inherited:
            out.append("subject_self_on_inherited")  # 본인 복귀 놓침 후보(게이트 1순위 검토군)
    elif frame.subject_frame in _GROUP_FRAMES and rule_subj == "self":
        out.append(f"subject_frame_{frame.subject_frame.value}_vs_rule_self")
    elif (
        frame.subject_frame is SubjectFrame.COMPANIONS_ONLY
        and rule_subj in ("self_with_companions", "companion_single")
    ) or (
        frame.subject_frame is SubjectFrame.SELF_WITH_COMPANIONS
        and rule_subj in ("companions_only", "companion_single")
    ):
        out.append(f"subject_frame_{frame.subject_frame.value}_vs_rule_{rule_subj}")
    return out
