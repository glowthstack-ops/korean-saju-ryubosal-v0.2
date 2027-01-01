"""룰 기반 Query Parser (v2.2 Phase 3 T3.1·T3.6, docs/03 B1·B2 + docs/08 전수 패턴).

자연어 → ParsedMessage(intents[]). 운영에서는 경량 LLM 1회 호출(JSON 강제)이 1차이고
본 모듈은 **룰 기반 폴백 + LLM 출력 검증 기준**이다(T3.1). LLM 클라이언트 연동은
llm_guard를 통과하는 별도 어댑터에서 수행한다.

지원 패턴(docs/08): 질문 유형 Q1~Q14 분류 · 다중 intent(B4/B5) · 인라인 생년월일(A6) ·
관계어/별칭 대상(A2/A9) · 출력 형식(B14) · 조건/방위(B7/D2-1) · 단답 후속 슬롯 상속(B2,
prev_intent 주입 시) · 시점 18패턴(time_parser 위임).

대상 모호 시 추측 금지(절대 원칙 7) — companion 식별자 매핑은 Subject Manager(Phase 4)
가 담당하고, 여기서는 관계어 라벨만 추출한다.
"""

from __future__ import annotations

import re
from datetime import date

from saju_shared_types.event_taxonomy_v2 import EVENT_DOMAIN, EVENT_WORDS
from saju_shared_types.events import EventKey
from saju_shared_types.intent import (
    ChainedStep,
    CompanionRelationType,
    Constraints,
    Domain,
    Granularity,
    InlineBirth,
    IntentJson,
    OutputFormat,
    OutputStyle,
    ParsedMessage,
    QueryType,
    SubjectKind,
    SubjectMode,
    SubjectRef,
    TimeConstraintRole,
    TimeRange,
    TimeScope,
)

from .amjang_ten_god import is_amjang_question
from .challenge_detect import is_challenge
from .counsel_frame import has_field_cue, is_capability_question, is_choice_question
from .health_element_signs import health_symptom_position
from .job_change_report import asks_new_job_change, is_job_change_report, strip_job_change_report
from .job_separation import is_job_separation
from .marital_counsel import (
    PARTNER_VIOLENCE_RE,
    marital_life_position,
    marriage_keep_position,
    spouse_infidelity_position,
)
from .overseas_work import JOB_KEYS_BY_KIND, PRIMARY_EVENT, detect_overseas_work
from .pair_cross import is_pair_feel_why_question, is_pair_structure_question
from .stem_pair_image import is_stem_pair_question
from .ten_god_slang import has_slang
from .time_parser import (
    PAST_GUESS_MARK_RE,
    WEEK_FRAME_SUN_SAT,
    YEAR_WHEN_RE,
    is_daewoon_when_question,
    is_open_past_scope,
    parse_time_with_constraints,
)
from .yongsin_color import detect_asked_colors, is_color_question
from .yongsin_food import detect_asked_foods, is_food_question

# 궁합형 '잘 맞아/어울려' 어휘 — 음식 질문('맞는 음식')에서는 관계 신호가 아니다(2026-10-28).
_FIT_WORDS = frozenset({"잘 맞", "안 맞", "어울리"})

# ── 어휘 사전 (실로그 기반 — docs/08 D) ──────────────────────────

_DOMAIN_WORDS: dict[Domain, list[str]] = {
    Domain.CAREER: [
        "이직", "취업", "직장", "승진", "퇴사", "직업", "사업", "창업", "회사",
        # 직장 이탈 계열(2026-10-13 데굴님 지시 — 해고·퇴사 통보·권고사직은 한 계열). '잘렸'처럼
        # 동형어가 있는 표현은 job_separation 판정이 회사·직장과 붙은 경우만 잡는다.
        "해고", "권고사직", "권고 사직", "정리해고", "구조조정", "희망퇴직", "실직", "실업",
        # 이직 **유입 경로** 어휘(2026-07-30 실사용 미탐지: '어제 들어온 헤드헌터
        # 제안은 받는게 맞을까?'가 general→too_broad로 빠졌다). '이직'이라는 낱말이
        # 없으면 domain이 비어 시점도 없는 결정 질문이 범위 좁힘 안내로 떨어진다.
        # event_forms의 '스카우트·이직 제의'가 파서 어휘에는 없던 누락.
        "헤드헌터", "헤드헌팅", "스카우트", "전직",
        # 채용 절차·보상 어휘 — 같은 누락으로 묶여 있던 것들. 라우팅만 바꾸며
        # 합격·연봉 결과 단정은 기존 승부 단정 금지 가드가 그대로 담당한다.
        "경력직", "이력서", "면접", "연봉", "커리어",
        # 지원 경로 어휘(2026-09-11 실로그: '내가 원서를 내야 해 아님 추천이나 제안을 받게
        # 될까'가 general→too_broad). '지원'은 지원금과 동형이라 등재하지 않는다.
        "원서", "입사", "채용", "구직", "취직",
        # '업무'(2026-09-11 실로그: '리더가 다른 팀으로 가는데 내 업무 방향은 더 힘들어질까?'
        # — 감정 오분류를 걷어내도 도메인이 비어 general로 남았다).
        "업무",
        # 연예·예술 직군 어휘(2026-08-11 실사용 미탐지: '집안 자랑하다가 그게 발목을
        # 잡아서 연기인생을 망치게 될 것 같아. 앞으로 어떻게 될까?'가 general→too_broad로
        # 세 번 연속 바운스 — '연기인생'이 직업 신호인데 어휘가 일반 직장 계열뿐이었다).
        # '연기' 단독은 延期('결혼식이 연기됐어')와 동형이라 등재 금지 — 복합형만 둔다.
        # '배우' 단독도 배우자(관계 도메인)·배우다(학습) 동형이라 조사·명사 결합형만 둔다.
        "연예", "데뷔", "소속사", "캐스팅", "연기자", "연기인생", "연기 인생",
        "연기력", "연기 활동", "연기 생활", "연기 경력", "배우로", "배우 생활", "배우 활동",
        # 수주형·자영업 어휘(2026-09-23 실사용: '올 겨울 작업 수주가 잘될까?'가 general→
        # too_broad — 직장인 계열만 있고 '사업' 한 낱말 외 자영업·용역 어휘가 없었다).
        # '가게'는 '가게 될까(가다)'와 동형이라 등재하지 않는다. 매출·수익은 재성 성격이라
        # 재물 도메인에 둔다.
        "수주", "일감", "거래처", "납품", "발주", "장사", "자영업", "프리랜서", "외주", "영업",
    ],
    Domain.WEALTH: [
        "재물", "돈", "투자", "유산", "로또", "횡재", "주식", "문서운", "분양",
        # 구매·지출 결정 어휘(2026-09-11 실로그: '차를 바꾸려고 하는데 좋은 선택일까?', '현금자산
        # 으로 중고차를 구매할까'가 general→too_broad). '차' 단독은 다의어라 등재하지 않는다.
        "구매", "구입", "지출", "목돈", "큰돈", "자동차", "중고차", "현금자산", "할부",
        "차를 바꾸", "차 바꾸", "차량", "새 차", "새차",
        # 재산·보안 어휘(2026-07-23 사고수 확장): 도난·분실·사기·피싱 질문이
        # general로 떨어지지 않고 재물 도메인→위험 노출(finance) 경로로 연결된다.
        "도난", "분실", "소매치기", "절도", "사기", "피싱", "해킹",
        # 차입·부채 흐름도 재물 도메인(2026-07-12 실사용: '대출 시 어떤 흐름'이
        # general→too_broad로 빠지던 결함). 상환·이자 등 파생어는 대출/빚이 포괄.
        "대출", "융자", "빚", "부채",
        # 투자 상품·추첨 어휘(2026-09-01 실사용: '코인 자산 원금 회복될까'·'펀드 수익률
        # 괜찮을까'·'비트코인 지금 사도 될까'가 general로 떨어져 횡재/투자 지시문 어느 쪽도
        # 붙지 않았다). 생활형 횡재↔투자 운용 분기는 chat_service의 약한 키·투자 표지가 담당.
        # '청약'은 추첨형 선발 코어(selection_allocation)가 도메인과 무관하게 따로 감지한다.
        "코인", "비트코인", "펀드", "청약",
        # 사업 성과 어휘(2026-09-23, 수주형 직업 어휘와 함께): 매출·수익은 재성 흐름이라
        # 재물 도메인. 수주·일감 등 일거리 자체는 직업 도메인이 담당한다.
        "매출", "수익",
        # 금전 동의어(2026-10-01 실로그: '내 10월 금전 운세는 어때?'가 general→월 총운으로 답해
        # 재물은 한 단락으로 묻힘). '재정'은 국가 재정 등 다의어지만 사주 상담 맥락에서는 개인 재정.
        "금전", "재정", "자금", "현금", "돈벌이", "재운",
        # '부자가 될까'(2026-12-02 전화 상담 대조: '50대에 부자가 될까요?'가 general 종합운). '부자'
        # 단독은 '부자연스럽다'·'부자지간'과 동형이라 '되다·살다'가 붙은 꼴만 둔다.
        "부자가 될", "부자가 되", "부자 될", "부자 되", "부자될", "부자되", "부자로 살",
    ],
    Domain.RELOCATION: [
        "이사", "이동수", "이주",
        "사무실 이전", "사업장 이전", "사무실 이사", "사업장 이사",
        "오피스 이전", "점포 이전", "상가 이전",
        # 지역 추천형(공간 질문) — '어디서 살까·살 곳·지역 추천' 류도 거주·지역 도메인으로
        # 감지한다(2026-06-26: '서울 살 곳 추천'이 general로 떨어져 직전 날짜·이사의도를 과잉
        # 승계하던 결함). 타 도메인 오염을 피해 거주·추천 의미가 분명한 구(句)만 등재.
        "살면 좋은", "살기 좋은", "살 곳", "살 만한", "거주지",
        "어디서 살", "어디 살", "어느 지역", "어느 동네", "지역 추천", "동네 추천",
        # 하위 단위 추천형(2026-09-11 실로그: '창원에서는 어느 구가 가장 좋아?', '수지 안에서
        # 어떤 생활권이 맞을지', '용인 수지에 사는게 잘 맞을까?'가 general/관계로 빠짐).
        "어느 구", "어떤 구", "어느 동", "생활권", "살기에", "에 사는게", "에 사는 게", "어떤 지역",
        # 합가·동거 재개(2026-09-11 실로그: '주말부부를 그만하고 싶은데 그런 운이 있어?'가
        # general→too_broad). '다시 합칠 수 있는 시기'와 같은 거주 이동 경로로 본다.
        "주말부부", "주말 부부", "합가", "합치", "다시 같이 살", "함께 살 수", "같이 살 수",
    ],
    Domain.RELATIONSHIP: [
        "연애", "결혼", "재혼", "이혼", "별거", "파혼", "이별", "궁합", "재회", "배우자", "인연",
        # 졸혼·장거리(2026-12-18 부부 상담 영상 대조 — '아이 크면 졸혼하고 싶은데'가
        # general→too_broad). 외도 낱말은 여기 넣지 않는다 — 상대를 가리키는 말이 함께 있는
        # 배우자 외도 질문만 `_detect_domains` 가 관계 영역으로 센다(본인 바람기 질문은 원국 성향).
        "졸혼", "롱디",
        # '관계·사이'도 관계 도메인으로 감지(2026-07-01: 'ㄱㄱ과 나는 어떤 관계일까?'가 도메인
        # 미감지로 직전 이사 스레드를 과승계하던 결함). query_type 감지가 이미 쓰는 신호와 일치.
        "관계", "사이",
        # 궁합·비교형 '잘 맞아/어울려'도 관계 도메인(P3b — '지민이랑 민수는 잘 맞아?'가 도메인
        # 미감지로 too_broad에 빠지던 문제). 대상 2명 비교의 관계 질의를 실행 경로로 통과시킨다.
        "잘 맞", "안 맞", "어울리",
    ],
    # 수명·사망 어휘(2026-07-23): 거부하지 않고 HEALTH로 흡수 — 사용자 제시
    # 나이대 창 기준으로 건강·에너지 흐름을 풀되, 사망 단정은 출력 가드
    # (report_checks·health_vulnerability 디스클레이머)가 차단한다.
    # '쇠락' 같은 다의어(건강·재물 등)는 키워드로 도메인을 단정하지 않는다
    # — 후속 턴이면 대화 승계(직전 턴 도메인)가 결정한다(2026-07-23).
    # 사고수 어휘(2026-07-23): 사고·안전 질문은 건강·안전 도메인으로 흡수 —
    # 위험 노출 경로(HEALTH→health_safety)와 사고수 디렉티브가 이어받는다.
    # '사고'는 매수('집을 사고 싶어')·'사고방식' 등 동형어가 많아 경계 정규식
    # (_SAGO_BOUNDARY_RE)으로만 인정한다.
    Domain.HEALTH: ["건강", "수술", "몸", "수명", "사망", "장수", "죽음",
                    "죽을", "죽는", "노쇠", "기력", "체력",
                    "사고", "횡액", "다치", "다칠", "부상", "낙상", "골절"],
    Domain.EDUCATION: ["학업", "시험", "합격", "공부", "입시", "자격증", "선행"],
}

# 이벤트 키워드 — 21키 EventKeyV2 기준(진급·평가·오디션·대회·고시·자격증 포함, Phase 7).
_EVENT_WORDS = EVENT_WORDS

# 관계어 → 동반자 관계(A2 — companion_id 매핑은 Subject Manager 몫).
_RELATION_WORDS: dict[str, CompanionRelationType] = {
    "엄마": CompanionRelationType.PARENT_CHILD, "아빠": CompanionRelationType.PARENT_CHILD,
    "부모": CompanionRelationType.PARENT_CHILD, "아들": CompanionRelationType.PARENT_CHILD,
    "딸": CompanionRelationType.PARENT_CHILD, "자녀": CompanionRelationType.PARENT_CHILD,
    "남편": CompanionRelationType.SPOUSE, "아내": CompanionRelationType.SPOUSE,
    "신랑": CompanionRelationType.SPOUSE, "와이프": CompanionRelationType.SPOUSE,
    "남자친구": CompanionRelationType.LOVER, "여자친구": CompanionRelationType.LOVER,
    "동업": CompanionRelationType.BUSINESS_PARTNER,
    "친구": CompanionRelationType.FRIEND,
}

_DIRECTIONS = ["남동", "남서", "북동", "북서", "동", "서", "남", "북"]
# 하위 단위 추천 스코프 — '<지명>(에서|내|안) (어느|어떤|어디) (구|동|생활권|지역|동네)'.
_SUBUNIT_SCOPE_RE = re.compile(
    r"([가-힣]{2,6}?(?:시|군|구)?)\s*(?:에서는|에서|내에서|내|안에서|안)\s*(?:은|는)?\s*"
    r"(?:어느|어떤|어디)\s*(?:구|동|생활권|지역|동네)"
)
_SCOPE_STOPWORDS = {"우리", "여기", "거기", "지금", "그럼", "근데", "그리고", "나라", "우리나라"}
# 시군구 지명 구(句) — 선택적 시도 접두 + 시/군/구('서울 중구', '고양시 일산동구').
_REGION_PHRASE = r"(?:[가-힣]{2,}\s+)?[가-힣]{1,}(?:특별자치시|시|군|구)"
# 시도·광역 단축명 — 지역 추천 스코프('서울 내', '경기도에서') 포착용(2026-06-26).
_SIDO = "서울|부산|대구|인천|광주|대전|울산|세종|경기|강원|충북|충남|전북|전남|경북|경남|제주"

# 용어 교육(Q11) 어휘 — "X가 무슨 뜻"과 결합.
_TERM_WORDS = ["공망", "용신", "희신", "기신", "구신", "한신", "격", "십성", "대운",
               "신살", "지장간", "식신격", "편인격"]

#: B13 감정 키워드. 활용형을 **열거**한다 — `힘들[어다]` 만 두면 "힘들지·힘들네" 를 놓치고,
#: 반대로 어간 `힘들` 을 그대로 두면 과거형 서사를 삼킨다.
#:
#:     "작년에 왜 그렇게 힘들었을까?"        Q5 과거 사건 설명이지 감정 토로가 아니다
#:     "…힘들때가 있었는데 언제인지 맞춰봐"   시점 되짚기(past validation)다
#:
#: 둘 다 어간 매칭으로 EMOTIONAL_SUPPORT 에 삼켜져 기존 회귀가 깨졌다(실측). 그래서
#: 현재형 어미만 받는다 — 과거형(`힘들었`)과 관형형(`힘들때`)은 제외된다.
#:
#: '힘들어지/힘들어질'도 제외한다(2026-09-11 실로그: "리더가 다른 팀으로 가는데 내 업무
#: 방향은 더 힘들어질까? 10월부터" 가 감정 토로로 삼켜져 공감 템플릿만 나갔다). 변화
#: 예측('더 힘들어질까')은 감정이 아니라 분석 질문이다.
_EMOTION_WORDS = re.compile(
    r"스트레스|힘들(?:어(?![지질])|[다지네고])|힘드[네니]|고장나서|우울|지치|버겁"
)

#: 성향 질문 표지(2026-11-03 데굴님 승인) — 감정어가 있어도 '그런 성향이냐'를 묻는 문장은 토로가
#: 아니라 명식 성향 질문이다. 실사례 "나 우울증 같은 거 있을 성향이야? 감정 기복은 어때?"가
#: B13 공감 템플릿으로 빠져 명식 답을 하지 않았다. 표지는 성향·기질형 명사와 '~편이야' 어미,
#: '걸리기 쉬운' 류 경향 어법으로 좁힌다 — "요즘 너무 우울해" 같은 토로는 그대로 B13.
_TRAIT_QUESTION_RE = re.compile(
    r"성향|기질|경향|타입|편이(?:야|니|에요|예요|지|라)|편인(?:가|지)|편일까"
    r"|걸리기\s*쉬|오기\s*쉬|감정\s*기복|있는\s*사주|있을\s*사주"
)

#: B13 한탄·자조 어법. **도메인·명리 용어가 없을 때만** 적용한다(호출부 가드).
#:
#: `왜 이렇게` 단독은 넣지 않는다 — "지금 대운은 왜 이렇게 흘러가?" 처럼 흐름 **설명
#: 요구**와 구분되지 않아 정상 분석 질문을 삼킨다(패턴 매트릭스 실측). 부정 표현이
#: 뒤따르는 형태만 잡되, 어순이 양쪽 다 나오므로 두 갈래로 본다.
#:
#:     왜 → 나    "왜 나는 되는 일이 없을까"
#:     나 → 왜    "나는 왜 이렇게 운이 안 좋지"
_LAMENT_NEGATIVE = r"(?:없|안\s*좋|못하|안\s*되|안\s*풀)"
_LAMENT = re.compile(
    rf"왜\s*(?:나|내|저)\s*(?:는|만|한테|에게)?[^?]*?{_LAMENT_NEGATIVE}|"
    rf"(?:나|내|저)\s*(?:는|만|한테|에게)[^?]*?왜[^?]*?{_LAMENT_NEGATIVE}|"
    r"(?:하나도|뭐\s*하나|되는\s*(?:일|게))\s*(?:없|안)|"
    r"인생(?:은|이)?\s*왜|왜\s*이(?:럴까|러지)"
)

#: 반복 행동 패턴 자기 질문(2026-09-06 데굴님 승인) — "나는 왜 끝에 가면 항상 이렇게 하나".
#: 반복 표지(항상/늘/매번/…/끝에 가면)와 이유·행동 의문 표지가 함께 있을 때만 Q8(원국 구조)로
#: 본다. 시점·분야 없이 실행되는 경로라 과잉 트리거를 막기 위해 두 표지 동시 요구.
#: '늘'은 '오늘/하늘'의 음절이라 뒤에 공백이 오는 단독형만 받는다.
_REPEAT_MARK = (
    r"(?:항상|(?<!오)(?<!하)늘\s|매번|맨날|자꾸|번번이|반복(?:해서|적으로)?|버릇|습관"
    r"|이런\s*식으로|끝에\s*(?:가면|는|서)|마무리)"
)
_WHY_ACT_MARK = (
    r"(?:왜|하나(?:요|\?|\s|$)|하지|하냐|하는지|하는\s*걸까|그러(?:지|나|는지|는\s*걸까)"
    r"|되나|되지|되는\s*걸까|그럴까|이럴까|이러는|그러는)"
)
BEHAVIOR_PATTERN_RE = re.compile(
    rf"{_REPEAT_MARK}.{{0,20}}{_WHY_ACT_MARK}|왜.{{0,20}}{_REPEAT_MARK}"
)

#: 중립 과거 행동 설명(2026-09-06 데굴님 승인) — "나는 왜 이랬을까", "내가 그때 왜 그랬을까".
#: 기존 Q5는 '왜…힘들었' 한 구절만 잡아 실패어 없는 회고가 종합운→too_broad로 빠졌다.
#: 실패어(안 됐/늦었…)가 있는 형태는 counterfactual_context가 별도 모드로 잡는다.
NEUTRAL_PAST_EXPLANATION_RE = re.compile(
    r"왜.{0,24}(?:그랬|이랬|저랬|했을까|했었|한\s*걸까|했던\s*(?:걸까|거지))|그때.{0,10}왜"
)


# ── 과거 확인 질문의 두 갈래(2026-12-07 데굴님 승인) ─────────────────────────
#: 사실 맞히기 — 혼인·이혼 여부, 직업 이름, 자녀·형제 수처럼 사주로 정해지지 않는 사실을 맞혀
#: 보라는 질문. '언제 결혼했는지 맞춰봐'는 시기 질문이라 여기 들지 않는다(여부·이름·수만).
_FACT_GUESS_TOPIC_RE = re.compile(
    r"(?:결혼|이혼|재혼)\s*(?:했는지|한\s*적|을\s*했는지|여부|했게|했을까)|(?:미혼|기혼|돌싱)인지"
    r"|직업이?\s*(?:뭔지|뭘까|뭐게|무엇인지|뭐인지|뭐야)|무슨\s*일\s*하는지|뭐\s*하는\s*사람"
    r"|(?:자식|자녀|아이|애|형제|자매|남매)(?:가|이|는|은)?\s*(?:몇|있는지|없는지)"
)
#: 가족·타인의 사망 시점 — 지난 일이든 앞일이든 풀이하지 않는다(절대원칙 3 예외: 수명·생사).
#: 시점어가 사망 술어에 붙을 때만 건다. '아버지 돌아가신 뒤로 언제쯤 안정될까'는 본인의 앞날을
#: 묻는 말이라 걸리지 않는다.
_DEATH_VERB = r"(?:돌아가[셨신실시]|사망|세상을?\s*떠나?|임종|죽[었은을])"
_DEATH_WHEN_RE = re.compile(
    rf"(?:언제|몇\s*년도?에?|몇\s*살에?)\s*(?:쯤\s*)?{_DEATH_VERB}"
    rf"|{_DEATH_VERB}\S{{0,4}}\s*(?:해|때|시기|날|연도|나이)[가이를은는도]?\s*"
    r"(?:언제|몇|맞|알)"
)
_OTHER_PERSON_RE = re.compile(
    r"부모|아버지|어머니|아빠|엄마|부친|모친|할아버지|할머니|조부|조모|남편|아내|배우자|와이프"
    r"|형|오빠|누나|언니|동생|자식|자녀|아들|딸|가족|장인|장모|시아버지|시어머니|친구"
)


def is_fact_guess_question(text: str) -> bool:
    """사주로 정해지지 않는 사실(혼인 여부·직업 이름·자녀 수)을 맞혀 보라는 질문인가."""
    if re.search(r"언제|몇\s*년|몇\s*살|어느\s*해", text):
        return False  # 시기를 맞히는 질문 — 지난 구간 스캔이 맡는다
    return bool(PAST_GUESS_MARK_RE.search(text) and _FACT_GUESS_TOPIC_RE.search(text))


def is_death_timing_question(text: str) -> bool:
    """가족·타인의 사망 시점을 묻는 질문인가 — '언제 돌아가셨는지 맞춰봐'·'언제 돌아가실까'.

    높임 표현('돌아가')이면 대상어 없이도 타인이다. 그 밖의 술어는 가족·타인 낱말이 함께 있을
    때만 건다(본인의 수명·건강 질문은 기존 건강 경로가 맡는다 — 이번 범위 밖).
    """
    m = _DEATH_WHEN_RE.search(text)
    if m is None:
        return False
    return "돌아가" in m.group(0) or bool(_OTHER_PERSON_RE.search(text))


# 명식 정정 발화(2026-09-11 실로그 #1179: '시주가 경인인데?'가 too_broad). 간지는 엔진이
# 계산한 값과 대조해 결정론으로 답한다(LLM·추정 금지 — 절대원칙 1). chat_service가 소비.
_PILLAR_CLAIM_RE = re.compile(
    r"(?P<pillar>년주|월주|일주|시주)(?:가|는|은|이)?\s*(?P<ganji>[가-힣]{2})\s*"
    r"(?:인데|아니야|아닌가|아니냐|맞아|맞나|맞지|이야|야|이잖아|잖아|라고|라던데)"
)
_PILLAR_KEY = {"년주": "year", "월주": "month", "일주": "day", "시주": "hour"}
_STEM_KO_SET = frozenset("갑을병정무기경신임계")
_BRANCH_KO_SET = frozenset("자축인묘진사오미신유술해")


def parse_pillar_claim(text: str) -> tuple[str, str] | None:
    """명식 기둥 주장('시주가 경인인데?') → ('hour', '경인'). 60갑자 한글이 아니면 None."""
    m = _PILLAR_CLAIM_RE.search(text)
    if not m:
        return None
    ganji = m.group("ganji")
    if ganji[0] not in _STEM_KO_SET or ganji[1] not in _BRANCH_KO_SET:
        return None
    return _PILLAR_KEY[m.group("pillar")], ganji


# 본인 포함 궁합 구문 — '내 사주와 (더) 잘 맞는', '나랑 (더) 잘 맞아'(2026-09-11: 후보 2명 비교
# '둘 중 내 사주와 더 잘 맞는 사람이 누구야'가 본인 제외 비교로 빠지던 결함).
SELF_MATCH_RE = re.compile(
    r"(?:내|제)\s*사주(?:와|랑|과|하고)\s*(?:더\s*)?(?:잘\s*)?맞|(?:나|저)(?:랑|와|하고)\s*(?:더\s*)?(?:잘\s*)?맞"
)


# 육친 운(2026-09-11 실로그: '내 부모님 운은 어때?'가 too_broad, '자녀운'이 동반자 확인으로 빠짐).
# '<육친어>(의) 운|복|덕|인연'은 등록 동반자를 가리키는 말이 아니라 본인 명식의 육친 축(인성·
# 식상) 질문이다 — 원국 질문이라 시점 불요(CHART_ANALYSIS), 도메인은 관계. 등록 동반자 중
# 관계·표시 이름이 맞는 대상이 있으면 그 대상 기준으로 본다(스레드 해소가 대상을 채운다 —
# 데굴님 지시 2026-09-11). 형제·자매는 축 모듈이 없어 원국 관계 해석만 한다.
_KIN_PARENT_WORDS = ("부모님", "부모", "어머니", "아버지", "엄마", "아빠")
_KIN_CHILD_WORDS = ("자녀", "자식", "아들", "딸")
_KIN_SIBLING_WORDS = ("형제", "자매")
_KIN_WORDS = _KIN_PARENT_WORDS + _KIN_CHILD_WORDS + _KIN_SIBLING_WORDS
_KIN_AXIS_RE = re.compile(
    r"(?P<kin>" + "|".join(sorted(_KIN_WORDS, key=len, reverse=True)) + r")(?:의)?\s*"
    r"(?:운세|운(?![동전영행])|복(?![잡])|덕|인연)"
)


def detect_kin_axis(text: str) -> str | None:
    """육친 운 질문이면 축 이름('parent'/'child'/'sibling'), 아니면 None."""
    m = _KIN_AXIS_RE.search(text)
    if not m:
        return None
    kin = m.group("kin")
    if kin in _KIN_PARENT_WORDS:
        return "parent"
    if kin in _KIN_CHILD_WORDS:
        return "child"
    return "sibling"


# 직업 분야·직종·적성 질문(2026-09-10 데굴님 지적: '이직 제안이 온다면 어떤 분야가 확률이 높을까'가
# 시점형 이직 질문으로 처리됐다). 분야 어휘가 있으면 career 도메인의 분야 질문으로 표시한다.
# 2026-09-11 확장: '어떤 도메인에서 연락이 들어올까'가 여전히 시점형으로 처리됐다.
# 분야 명사에 도메인·업계·산업·영역·회사·기업·조직·필드를 더하고,
# '<분야 명사>에서 연락/제안/스카웃/오퍼' 구문을 인식한다.
# 단독 '<명사>에서 연락' 구문의 명사에는 회사·기업·조직을 넣지 않는다
# — '그 회사에서 언제 연락 올까'는 특정 회사의 시점 질문이다.
# 회사·기업·조직은 어떤/무슨/어느가 붙을 때만 분야 질문으로 본다.
_FIELD_NOUN = r"(?:분야|직종|업종|직군|직무|도메인|업계|산업|영역|필드)"
# 2026-12-02 전화 상담 대조: '직장에 간다면 어느 계열이 저한테 맞을까요?'가 분야 질문으로 잡히지
# 않아 [직업 분야 근거]가 실리지 않았다 — 어떤·무슨·어느 뒤의 '계열'을 더한다(career 도메인일 때만
# 분야로 본다. '어느 계열로 진학'처럼 학업 도메인이면 호출부 조건에서 걸러진다).
# '뭘 해먹고 살아야 할까'류 생계 관용구(2026-09-11 실로그: '내 사준 기반으로 나는 뭘 해먹고
# 살아야할까?'가 too_broad — 분야 명사가 없고 '사주' 오타로 도메인도 비었다).
_LIVING_IDIOM = (
    r"(?:뭘|무엇을|뭐를|뭐\s*하며|무슨\s*일\s*하며)\s*"
    r"(?:해\s*먹고|하고|하며|하면서)?\s*(?:먹고\s*)?살"
)
_OFFER_WORD = r"(?:연락|제안|제의|스카웃|스카우트|오퍼|러브콜|콜)"
_CAREER_FIELD_RE = re.compile(
    r"어떤\s*(?:분야|직종|업종|직군|직무|일|직업|쪽|도메인|업계|산업|영역|필드|회사|기업|조직|계열)"
    r"|무슨\s*(?:분야|직종|업종|일|직업|도메인|업계|산업|영역|회사|기업|계열)"
    r"|어느\s*(?:분야|직종|업종|쪽|도메인|업계|산업|영역|회사|기업|조직|계열)"
    r"|분야(?:가|는|에|로|를)?\s*(?:잘|맞|좋|유리|확률|어울|추천)|(?:직종|업종|직군|직무)(?:이|은|는|가)?\s*(?:잘|맞|좋|유리|어울|추천)"
    r"|적성|천직|(?:맞는|어울리는|잘\s*맞는)\s*(?:일|직업|직무|직종|분야)|무슨\s*일을\s*(?:해야|하면)"
    r"|" + _LIVING_IDIOM
    + r"|" + _FIELD_NOUN + r"\s*(?:쪽)?\s*(?:에서|으로부터|로부터)\s*.{0,12}?" + _OFFER_WORD
)
# 분야 어휘 중 문맥 없이도 직업 질문으로 볼 만한 것(도메인이 일반이면 career 로 승격).
# '회사·기업·조직'은 단독으로는 승격하지 않는다(career 도메인일 때만 분야로 본다 — 오탐 방지).
_CAREER_FIELD_STRONG_RE = re.compile(
    r"적성|천직|(?:맞는|어울리는)\s*(?:직업|직무|직종|분야)"
    r"|(?:어떤|무슨|어느)\s*(?:직업|직종|직무|직군|업종)|어떤\s*일을\s*(?:해야|하면)"
    r"|(?:어떤|무슨|어느)\s*(?:도메인|업계|산업)\s*(?:쪽)?\s*(?:에서|으로부터|로부터)\s*.{0,12}?"
    + _OFFER_WORD
    + r"|" + _LIVING_IDIOM
)


def detect_career_field(text: str) -> bool:
    """직업 분야·직종·적성 질문인가(도메인 무관 어휘 감지 — 호출자가 도메인과 결합)."""
    return bool(_CAREER_FIELD_RE.search(text))


# ── 12신살 방위 활용 질문(docs/18, 2026-09-20) ────────────────────────────────
# '어느 방향/쪽/방위' 류 방향 표지 + 사용 방식 어휘. 목적은 사전 keywords(사전 SSOT)로 판정한다.
_DIRECTION_ASK_RE = re.compile(
    r"(?:어느|어떤|무슨|좋은|맞는|유리한)\s*(?:쪽\s*)?(?:방향|방위)"
    r"|방향(?:은|이|을|으로)?\s*(?:어디|어느|뭐|좋)"
    r"|(?:머리|책상|침대|화장대|거울|모니터|출입구|현관|문|가게|매장|점포|자리"
    r"|취침|잠자리|수면|잠잘\s*때|잘\s*때)"
    r"\s*(?:을|를|은|는|의|가|이)?\s*(?:방향|쪽|방위)"
    r"|머리를?\s*(?:어느|어떤)\s*쪽"
    r"|(?:어느|어떤)\s*쪽(?:으로|에|을)\s*(?:두|놓|향|앉|보|눕|가면|가야|가는|가)"
    r"|(?:어느|어떤)\s*자리에\s*앉"
)
# 주의: '남동쪽으로 이사' 같은 단순 방위 명시는 constraints.direction(이사 방위 경로) 몫이라
# 여기 표지에 넣지 않는다 — 택일 질문이 방향 질문으로 잡히지 않게.
# 주의: '어느 쪽이 좋을까'(양자택일 관용구)만으로는 방향 질문이 아니다 — 위 표지처럼 공간 단서
# (방향·방위·가구·머리·앉기·이동)가 있어야 한다(리뷰 수정 2026-09-20).
#: 목적 어휘 없이 사용 방식만으로 확정하는 기본 목적 — 출입구·이동은 목적 어휘 필수.
_DIRECTION_DEFAULT_BY_USAGE: dict[str, str] = {"head": "sleep", "face": "study"}
# 사용 방식 어휘(순서=우선) — 머리>바라보기>출입구>이동>위치.
# 머리 어휘에 붙여쓰기 '잘때·잘땐'·'취침·잠자리·잠자는·누워'를 둔다(2026-09-21 실로그: '잘때는
# 어떤방향이 좋을까'가 '잘 때'(띄어쓰기)에만 걸려 목적 미검출 → 직전 공부 목적이 수면에 적용).
# '책상'은 공부 목적 keyword 라 position 어휘에서 뺀다(사전 usage_mode=face 를 덮던 결함).
_DIRECTION_USAGE_WORDS: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("head", (
        "머리", "베개", "잘 때", "잘때", "잘땐", "잠잘", "잠자는", "잠자리", "취침", "누울", "누워",
    )),
    ("face", ("바라보", "보고 앉", "향해 앉", "모니터", "시선", "마주")),
    ("entrance", ("출입구", "현관", "문 방향", "입구")),
    ("move", ("여행", "출장", "이사", "떠나", "이동", "옮기")),
    ("position", ("침대", "화장대", "거울", "놓", "배치", "자리")),
)
# 비유적 '방향'(진로·공부 방향·사업 방향성·방향을 잡다)은 나침반 방위 질문이 아니다 — 리뷰 수정
# (2026-09-20: '어떤 쪽으로 공부 방향을 잡을까'가 Q10+방위 블록으로 오라우팅).
_DIRECTION_METAPHOR_RE = re.compile(
    r"(?:공부|진로|사업|커리어|경력|인생|삶|투자|연구|기획|정책|전략|목표)\s*(?:의\s*)?방향"
    r"|방향성|방향(?:을|은|이)?\s*(?:잡|정하|설정|찾)"
)
# 방향 질문이 Q10(개운·보완)으로 재라우팅되지 않는 유형 — 택일·비교·결정·설명·관계는 원 경로 유지.
_DIRECTION_KEEP_QUERY_TYPES = frozenset({
    QueryType.DATE_RECOMMENDATION, QueryType.COMPARISON, QueryType.DECISION_SUPPORT,
    QueryType.EVENT_EXPLANATION, QueryType.RELATIONSHIP_ANALYSIS, QueryType.OUT_OF_SCOPE,
    QueryType.TERMINOLOGY_EDUCATION, QueryType.FEEDBACK_CORRECTION,
})


def _direction_purpose_domain(purpose: str) -> Domain:
    """목적 → intent 도메인(사전 `PurposeEntry.domain` — 코드 맵 없음)."""
    from .sinsal_direction import load_sinsal_direction_dict

    for entry in load_sinsal_direction_dict().purposes:
        if str(entry.purpose) == purpose:
            return Domain(entry.domain)
    return Domain.GENERAL


# 방향 지목 어휘 → 8방위 코드. 간방은 두 표기(남동/동남) 모두. '남쪽은 어때?'·'동쪽으로 두면?' 등
# 직전 방향 질문의 후속에서 특정 방향을 판정해 달라는 신호(docs/19 §6-7, 2026-09-21 실로그).
# 16방위(북북동 등)는 '쪽' 없이도 방향 지목으로 본다(고유 어휘). 2·1글자는 쪽/방향/방위 동반 필수.
_ASKED_DIRECTION_RE = re.compile(
    r"(?P<d3>북북동|동북동|동남동|남남동|남남서|서남서|서북서|북북서)\s*(?:쪽|방향|방위)?"
    r"|(?P<d2>남동|동남|남서|서남|북동|동북|북서|서북)\s*(?:쪽|방향|방위)?"
    r"|(?P<d1>동|서|남|북)\s*(?:쪽|방향|방위)"
)
_ASKED_DIRECTION_CODE: dict[str, str] = {
    "북북동": "NNE", "동북동": "ENE", "동남동": "ESE", "남남동": "SSE",
    "남남서": "SSW", "서남서": "WSW", "서북서": "WNW", "북북서": "NNW",
    "남동": "SE", "동남": "SE", "남서": "SW", "서남": "SW", "북동": "NE", "동북": "NE",
    "북서": "NW", "서북": "NW", "동": "E", "서": "W", "남": "S", "북": "N",
}
_ASKED_DIRECTION_ASK_RE = re.compile(
    r"어때|어떨|어떤가|괜찮|좋을까|좋아|좋은가|나쁘|안\s*좋|되나|될까|두면|향하면|보면|하면"
    r"|(?:은|는|이|가|으로|로)\s*\??\s*$"
)


def detect_asked_direction(text: str) -> str | None:
    """특정 방향을 지목해 묻는 발화면 8방위 코드, 아니면 None.

    '남동쪽으로 이사한다면 어떤 날'처럼 방향이 조건으로만 쓰인 택일 문장도 코드는 잡되, 방향
    판정 질문으로의 승격(direction_question)은 호출자가 query_type 으로 결정한다.
    """
    m = _ASKED_DIRECTION_RE.search(text)
    if m is None or not _ASKED_DIRECTION_ASK_RE.search(text):
        return None
    return _ASKED_DIRECTION_CODE[m.group("d3") or m.group("d2") or m.group("d1")]


def is_direction_question(text: str) -> bool:
    """방향 표지(공간 단서 + 방향·방위·쪽)가 있는 질문인가 — 목적 감지와 무관한 표지 판정.

    대화 계층(offer 링크 제외)·chat_service(되물음 답변 지시문 제외)·context_reducer(능동 목적
    미사용)가 공유한다(docs/19 §7 P0-b/P0-c).
    """
    low = text.lower()
    return bool(_DIRECTION_ASK_RE.search(low)) and not _DIRECTION_METAPHOR_RE.search(low)


def detect_direction_purpose(text: str) -> tuple[str, str] | None:
    """방위 활용 질문이면 (목적, 사용 방식) 값 쌍, 아니면 None.

    방향 표지가 있어야 하며 목적은 사전 keywords(docs/18)로 결정한다. 목적 어휘가 없으면
    사용 방식 어휘로 기본 목적을 정한다(머리→숙면, 바라보기→공부, 출입구→영업, 이동→여행).
    """
    low = text.lower()
    if not _DIRECTION_ASK_RE.search(low) or _DIRECTION_METAPHOR_RE.search(low):
        return None
    from .sinsal_direction import load_sinsal_direction_dict  # 지연 — 파서 import 비용 분리

    usage: str | None = None
    for mode, words in _DIRECTION_USAGE_WORDS:
        if any(w in low for w in words):
            usage = mode
            break
    # 가장 긴 키워드가 매칭된 목적을 고른다(짧은 어휘의 우연 매칭이 긴 어휘를 이기지 않게).
    best: tuple[int, str, str] | None = None
    for entry in load_sinsal_direction_dict().purposes:
        for k in entry.keywords:
            if k.lower() in low and (best is None or len(k) > best[0]):
                best = (len(k), str(entry.purpose), str(entry.usage_mode))
    if best is not None:
        return best[1], usage or best[2]
    # 목적 어휘 없음 — 사용 방식만으로 확정 가능한 것(머리→숙면, 바라보기→공부)만 기본값.
    if usage in _DIRECTION_DEFAULT_BY_USAGE:
        return _DIRECTION_DEFAULT_BY_USAGE[usage], usage
    return None


# 사무실/사업장 이전 신호 — relocation_kind=office 판정용(R4). 집 이사(일지)와 달리 월주 중심.
_OFFICE_RELOCATION_WORDS = (
    "사무실 이전", "사업장 이전", "사무실 이사", "사업장 이사",
    "오피스 이전", "점포 이전", "상가 이전",
)


def _detect_relocation_kind(text: str) -> str:
    """이사 종류 — 사무실/사업장 이전 신호가 있으면 office, 아니면 home(R4)."""
    return "office" if any(w in text for w in _OFFICE_RELOCATION_WORDS) else "home"


# 괄호 주석('은행 대출(남편) - 인테리어') — 괄호 안 인물 언급은 역할·귀속 표기이지 풀이 대상
# 지정이 아니다(2026-07-22 실로그: '(남편)'이 대상으로 채택돼 본인 배제 companion_only로
# 빠짐 → 첨부 칩 부부 질문이 need_subject 거부). 대상 스캔 전용 치환 — 인라인 생년월일
# ('동생(1998.07.23 여자)')은 원문에서 계속 파싱한다.
_PAREN_ANNOTATION_RE = re.compile(r"[(（][^)）]*[)）]")


def strip_parenthetical(text: str) -> str:
    """대상 스캔용 텍스트 — 괄호 주석 구간을 공백으로 치환한다."""
    return _PAREN_ANNOTATION_RE.sub(" ", text)


# 1인칭 복수 주어('우리가/우리는/우리 둘/우리 부부/저희가') — 동반자 언급과 결합하면 본인도
# 대상에 포함하는 신호(2026-07-22 실로그: '우리가 주의할 점은?'+남편 첨부가 본인 배제된
# companion_only로 빠져 출생정보 확인 오류). '우리 남편/우리 집' 같은 소유격(조사 없는 명사
# 연결)과 '우리가게'는 매칭되지 않는다. 파서(_detect_subjects)와 대화 계층(resolve_subjects)
# 공용 — 단일 출처.
INCLUSIVE_WE_RE = re.compile(
    r"우리(?:가(?!게)|는|도|를|한테|에게|끼리|\s*둘|\s*부부|\s*커플)"
    r"|저희(?:가|는|도|를|한테|에게)"
)

# 상호 술어(2026-07-31) — 한국어는 1인칭 주어를 자주 생략하고, 재회·연락 같은 술어는
# **행위자가 둘**이라 "나와" 가 자명하다. '전남친과 다시 만날 수 있을까'에는 '나/내가'가
# 없어 self 참조 판정이 실패했고, 그 결과 대상 모드가 companion_only 로 떨어져 궁합
# 오버레이가 꺼진 채 상대만 풀이됐다(실로그 '나 × 전남친').
#
# 목록은 **상호성이 문법적으로 명확한 것만** 담는다. '전남친 요즘 어때?' 처럼 정말로 상대
# 단독을 묻는 질문까지 끌어오면 반대 방향 오류가 난다 — 그쪽은 술어가 상호적이지 않다.
RECIPROCAL_PREDICATE_RE = re.compile(
    r"재회"
    r"|다시\s*(?:만|보|사귀|시작|연락|잘)"
    r"|연락\s*(?:이\s*)?(?:올|와|하|할|될|될까|옴)"
    r"|헤어(?:졌|지|질)"
    r"|화해"
    r"|이어질까|이어갈|이어질"
    r"|사귈까|사귀게|사귈\s*수"
    r"|만날\s*수\s*있|만나게\s*될|만나질"
    # 종결형만 잡으면 우회 어미를 놓친다 — '잘될까'는 걸리는데 '잘될 수 있을까'가 빠져
    # 같은 질문이 too_broad 로 떨어졌다(실로그 '남자1과 잘될 수 있을까?').
    r"|잘\s*될?\s*(?:까|수|지|는지|런지|것)"
    r"|잘\s*풀릴|잘\s*지낼"
    r"|돌아올까|돌아와|돌아올\s*수"
    r"|결혼(?:할\s*수|하게|까지)"
    r"|재결합|복연|복합"
)

#: 상호 술어 없이도 본인이 함께 봐야 하는 관계 유형(RELATION_OPTIONS 값).
#: 직장 관계(coworker/boss/subordinate)는 제외한다 — '상사 사주 좀 봐줘'는 상대 단독
#: 질문일 수 있어 self 를 끌어오면 대상이 뒤바뀐다.
INTERPERSONAL_RELATIONS = frozenset({
    "crush", "romance", "fiance", "spouse", "divorcing", "affair",
})


def implies_self_counterpart(
    text: str, relation_to_user: str | None = None
) -> bool:
    """동반자 1명 질문에서 **본인이 암묵적으로 포함**되는가.

    두 가지 독립 근거 중 하나면 성립한다.

        상호 술어    '다시 만날 수 있을까' — 행위자가 둘이라 '나와'가 자명
        관계 유형    연인·배우자 등 — 그 관계 자체가 본인과의 관계다

    Args:
        text: 사용자 발화.
        relation_to_user: 상대의 본인 기준 관계(RELATION_OPTIONS 값). 미입력이면 None.

    Returns:
        본인을 대상에 암묵 포함해야 하면 True.
    """
    if relation_to_user in INTERPERSONAL_RELATIONS:
        return True
    return bool(RECIPROCAL_PREDICATE_RE.search(text))


# '사이' 경계 가드(2026-07-22) — '사이드프로젝트/사이트/사이즈' 등 외래어 속 부분문자열이
# 관계 도메인으로 오검출돼 스레드 도메인을 오염시키던 결함(too_broad 제안이 '연애운'으로 빠짐).
# '사이' 뒤가 문말·비한글(공백/문장부호)·조사류·'좋'일 때만 관계어로 인정한다
# ('우리 사이', '사이가 좋아질까', '사이는 어때', '사이좋게').
_SAI_BOUNDARY_RE = re.compile(r"사이(?=$|[^가-힣]|[가는도를에로야냐니좋였일인])")

# '사고' 경계 가드(2026-07-23) — 事故(사고수)와 매수 연결형('집을 사고 싶어', '주식을
# 사고 팔고')·'사고방식/사고력' 동형어를 구분한다. 문말·구두점, 사고 직결 조사·어휘
# (사고수/사고운/사고가/사고를/사고는/사고날/사고로/사고 위험), 공백 뒤 사고 문맥어
# (위험·걱정·조심·주의·날·난·당·안·없)일 때만 사고수 어휘로 인정한다.
# chat 계층의 사고수 디렉티브 감지도 이 정규식을 단일 출처로 쓴다.
ACCIDENT_SAGO_RE = re.compile(
    r"사고(?=$|[^\s가-힣]|[수운가를는날로없]|위험|당"
    r"|\s+(?:위험|걱정|조심|주의|날|난|당|안|없))"
)


# 입시 추가 합격·예비 번호(2026-11-11 점검: '예비 3번인데 붙을 수 있을까?'·'추합 전화 올까?'가
# 분야·사건 어휘 없이 too_broad 로 반려). '추합'은 '유추합니다'와 동형이라 앞 글자가 한글이면
# 인정하지 않는다. 학업 도메인 + 입학·합격 사건으로 본다.
_ADMISSION_WAITLIST_RE = re.compile(
    r"(?<![가-힣])추합|예비\s*(?:\d+\s*번|번호|순위)|충원\s*합격"
)
# 합격·불합격의 구어('붙다'·'떨어지다') — 한쪽만으로는 다의어다('불이 붙을까'·'주가가 떨어졌는데').
# 떨어짐과 붙음이 한 발화에 함께 있을 때만 합격 여부 질문으로 본다('올해 떨어졌는데 내년엔
# 붙을까?').
_FAIL_COLLOQUIAL_RE = re.compile(r"떨어[졌지질]|낙방|탈락")
_PASS_COLLOQUIAL_RE = re.compile(r"붙[을었는]|붙나|붙고\s*싶")
#: 사람과 떨어지고 붙는 이야기('남친이랑 떨어졌는데 다시 붙을 수 있을까') — 합격 질문이 아니다.
_PASS_FAIL_PERSON_RE = re.compile(
    r"(?:랑|와|과|하고|한테서|에게서)\s*떨어|남친|여친|남자\s*친구|여자\s*친구|애인|연인|썸"
    r"|남편|아내|와이프|전\s*(?:남|여)|그\s*(?:사람|애|남자|여자|분)"
)


def is_pass_fail_question(text: str) -> bool:
    """'떨어졌는데 … 붙을까' — 합격·불합격 구어가 짝으로 있는 합격 여부 질문인가.

    다른 분야·사건 어휘가 없을 때만 호출 측이 입학·합격 사건으로 앵커한다(관계 문맥의
    '다시 붙다' 같은 쓰임을 학업으로 끌어오지 않기 위해 — parse_message 의 가드).
    """
    if _PASS_FAIL_PERSON_RE.search(text):
        return False
    return bool(_FAIL_COLLOQUIAL_RE.search(text) and _PASS_COLLOQUIAL_RE.search(text))


def _domain_word_position(text: str, word: str) -> int:
    """도메인 어휘의 본문 내 첫 위치(-1=없음) — '사이'·'사고'만 경계 매칭, 나머지는 부분문자열."""
    if word == "사이":
        m = _SAI_BOUNDARY_RE.search(text)
        return m.start() if m else -1
    if word == "사고":
        m = ACCIDENT_SAGO_RE.search(text)
        return m.start() if m else -1
    return text.find(word)


#: 합가 표지 — 떨어져 지내는 관계를 이어 가도 되는지·평생 함께 사는지 묻는 질문에서는 거주
#: 이동 어휘로 세지 않는다(2026-12-18: '주말부부로 지내고 있는데 계속 이렇게 살아도 될까요?'·
#: '남편과 평생 같이 살 수 있을까요?'가 이사 질문으로 갔다). 다시 합치려는 뜻이 있으면 종전대로다.
_REUNION_DOMAIN_WORDS = frozenset({"주말부부", "주말 부부", "함께 살 수", "같이 살 수"})


def _detect_domains(text: str) -> list[Domain]:
    """본문에서 등장 순서대로 도메인 추출(B5 다중 도메인 결합)."""
    found: list[tuple[int, Domain]] = []
    keep_pos = marriage_keep_position(text)
    for domain, words in _DOMAIN_WORDS.items():
        if keep_pos >= 0 and domain is Domain.RELOCATION:
            words = [w for w in words if w not in _REUNION_DOMAIN_WORDS]
        positions = [p for w in words if (p := _domain_word_position(text, w)) >= 0]
        if domain is Domain.EDUCATION and (m := _ADMISSION_WAITLIST_RE.search(text)):
            positions.append(m.start())  # 추합·예비 번호 — 학업 도메인 어휘로 본다
        if domain is Domain.RELATIONSHIP:
            if keep_pos >= 0:
                positions.append(keep_pos)  # 떨어져 지내는 관계 유지·해로 질문
            if m := PARTNER_VIOLENCE_RE.search(text):
                positions.append(m.start())  # 배우자·연인 사이 폭력 언급 — 반려하지 않는다
            if (life_pos := marital_life_position(text)) >= 0:
                positions.append(life_pos)  # 부부 소통 고민·돈을 따로 관리하는 고민
            # 배우자·연인의 외도를 묻는 질문 — 본인 성향('제가 바람기가 있나요')과 남의 성향
            # ('남편이 바람을 피울 사주인가요')은 성향 질문 분류(2026-12-03)가 맡으므로
            # 건드리지 않는다.
            if (
                (inf_pos := spouse_infidelity_position(text)) >= 0
                and not is_other_person_trait_question(text)
                and not is_self_trait_question(text)
            ):
                positions.append(inf_pos)
        if positions:
            found.append((min(positions), domain))
    # 몸의 증상 문형('잠을 못 자요'·'검진은 이상 없는데 아파요', 2026-12-18) — 다른 영역 낱말이
    # 하나도 없을 때만 건강 영역으로 잡는다. '피곤한데 이직해도 될까요'·'잠을 못 자요, 시험
    # 붙을까요'의 증상은 사정 설명이고 질문은 그 영역 것이다.
    if not found and (sym_pos := health_symptom_position(text)) >= 0:
        found.append((sym_pos, Domain.HEALTH))
    return [d for _pos, d in sorted(found)]


# 명식 범위 표지 — '내/제/본인 사주·명식·원국' 또는 '사주에서/사주상/명식의'.
#: '내 사주(구조)를 바탕으로 / 기준으로 / 로 볼 때' — 풀이의 전제를 밝히는 머리말. 분야 운 질문
#: 앞에 붙으면 명식 구조 질문(Q8)이 아니라 그 분야 질문이다(2026-11-13).
CHART_FRAME_PREAMBLE_RE = re.compile(
    r"(?:내|제|나의|저의|본인)\s*(?:사주|명식|원국|팔자)(?:\s*(?:구조|원국|명식))?\s*"
    r"(?:[를을]\s*(?:바탕|기준|기반|토대|근거|참고)|(?:로|으로)\s*(?:볼|봤을|보면|봐서|봐|보아)"
    r"|\s*(?:기준|기반)\s*(?:으로|에서)|[를을]\s*(?:보고|봐서|보면))"
)
_CHART_SCOPE_RE = re.compile(
    r"(?:내|제|나의|저의|본인)\s*(?:사주|명식|원국)|(?:사주|명식|원국)\s*(?:에서|상|의|는)"
)
# 코드(F-n) 뜻·근거 질문(2026-10-10 데굴님 승인) — 건강 창 강한 주의 표지의 근거를 묻는 질문.
# 2026-12-07 부터 새 답에는 코드가 나가지 않지만, 예전 답의 코드를 묻는 질문은 계속 여기로 온다.
# 총운(Q1)으로 떨어지면 한 해 총운 지시문이 붙어 답이 연간 흐름으로 새므로, 건강 도메인 분석(Q2)
# 으로 고정한다. Q5(사건 설명)는 chat 이 과거 방향(retro)으로 못박아 미래 연도에 맞지 않는다.
# 2026-12-07 교정: 끝을 `\b` 로 막으면 조사가 바로 붙은 "F-2가 뭐야"·"F-1이 뭐야"를 놓친다(한글도
# 낱말 문자라 경계가 생기지 않는다) — 뒤에 숫자만 오지 않으면 받는다. 같은 표기를 쓰는 체류 자격
# (F-2 비자·F-4 사증 등)은 건강 질문이 아니므로 뺀다.
SEVERE_CODE_QUESTION_RE = re.compile(
    r"(?:코드\s*)?F\s*-\s*[1-9](?![0-9])(?!\s*(?:비자|사증|체류|visa))", re.IGNORECASE
)
# 사건 보고형(2026-10-13 데굴님 지시) — 이미 일어난 일을 알리고 앞으로의 대응을 묻는 질문.
# "오늘 해고통보를 받았어. 앞으로 어떻게 하면 좋을까"의 '오늘'은 사건 시점이지 대상 기간이 아니다.
# 대상 기간으로 잡으면 '그 날 하루 운세' 지시가 붙어 사건과 무관한 당일 운세로 답한다.
# 2026-12-11: '지난달·저번 달'도 사건 시점어다("지난달에 해고됐어. 앞으로 어떻게 하지"의 지난달은
# 일이 일어난 때이지 풀이 대상 기간이 아니다). 완료형에 '잃었'(직장을 잃었다)·오타 '쫒겨났' 추가.
_REPORT_TIME_RE = re.compile(
    r"오늘|어제|그저께|그제|방금|아까|이번\s*주|지난\s*주|지난\s*달|저번\s*달"
)
_REPORT_DONE_RE = re.compile(
    r"받았|당했|됐|되었|했어|했고|했는데|했습니다|들었|잘렸|짤렸|헤어졌|떨어졌|끝났"
    r"|[쫓쫒]겨났|잃었"
)
#: 소원형('됐으면 좋겠다') — 완료 보고가 아니다.
_REPORT_WISH_RE = re.compile(r"(?:됐|되었|했)으면|어떻게\s*(?:됐|되었)")
_FORWARD_ASK_RE = re.compile(
    r"(?:앞으로|이제|이제부터|향후)\s*(?:어떻게|뭘|무엇|무얼|어찌|어떡)"
    r"|어떻게\s*(?:하면|해야|대처|대응)|(?:뭘|무엇을|무얼)\s*해야|어떡하|어쩌면\s*좋"
)
_SENTENCE_SPLIT_RE = re.compile(r"[.!?\n]+")


def _is_report_sentence(sent: str) -> bool:
    """한 문장이 완료형 사건 보고인가 — '오늘·어제·방금 + 완료형' 또는 '직장 이탈 계열 + 완료형'.

    '됐으면·되었으면'(소원형)은 완료 보고가 아니다(2026-10-14 검수: "오늘 면접 잘 됐으면 좋겠는데"가
    보고로 잡혀 당일 창이 지워졌다).
    """
    if _REPORT_WISH_RE.search(sent):
        return False
    m = _REPORT_TIME_RE.search(sent)
    if m and _REPORT_DONE_RE.search(sent[m.end():]):
        return True
    # 직장 이탈 계열은 날짜 표현이 없어도 완료형 보고면 사건 보고다('해고통보를 받았어').
    return is_job_separation(sent) and bool(_REPORT_DONE_RE.search(sent))


def report_sentences(text: str) -> list[str]:
    """텍스트 안의 사건 보고 문장 목록(대응 질문 표지 조건은 보지 않는다)."""
    return [s for s in _SENTENCE_SPLIT_RE.split(text) if s.strip() and _is_report_sentence(s)]


def strip_report_sentences(text: str) -> str:
    """사건 보고 문장을 뺀 나머지 — 보고 문장의 '오늘'은 사건 시점이지 대상 기간이 아니므로,
    시점은 이 나머지에서만 읽는다(2026-10-14: 전체 시점을 지우면 '11월에 어떻게'의 11월까지
    소실)."""
    out = text
    for s in report_sentences(text):
        out = out.replace(s, " ", 1)
    return out


def detect_reported_event(text: str) -> bool:
    """사건 보고형 질문인가 — 완료형 사건 보고가 있고 앞으로의 대응을 묻는다.

    보고 = 한 문장에 '오늘·어제·방금 + 완료형' 또는 '직장 이탈 계열 + 완료형'.

    결과를 묻는 질문('오늘 면접 봤는데 붙을까')이나 당일 운세 질문('오늘 운세 어때')은 대응
    질문 표지가 없어 해당하지 않는다.
    """
    if not _FORWARD_ASK_RE.search(text):
        return False
    return bool(report_sentences(text))


# 부동산 매도·매각 질문(2026-10-14 데굴님 승인) — '부동산은 언제쯤 팔릴까'가 사건 없음·general 로
# 떨어져 개방형 '언제' 10년 digest 로 새고(2034년까지 서술) 후보 앵커도 없어 LLM이 계약·문서
# 서술을 창작했다.
# 매물 명사 + 매도 동사가 12자 안에 함께 올 때만(집안·집중 같은 동형어 차단). 공유 EVENT_WORDS 불변.
# 2026-10-15 데굴님 승인: 매수('아파트는 언제쯤 살 수 있을까'·'집을 언제 사면')와 점포 양도
# ('가게는 언제 넘기는 게')도 같은 계약·문서 앵커 — 매도만 고쳐 같은 증상(10년 digest·앵커 없음)이
# 남아 있었다. '집에서 살 수 있을까'(거주)·'집 살게 될까'(거주)·'집은 살만할까'는 매수가 아니다 —
# 동사 꼬리를 한정한다.
_REAL_ESTATE_NOUN = (
    r"(?:부동산|아파트|주택|빌라|오피스텔|상가|건물|토지|땅|매물|점포|사업체|집(?=[이은을도\s])"
    r"|가게(?=[를을는은도]|\s+(?:넘|팔|정리|처분|매)))"
)
# '파는 게·파는 쪽'(팔다의 ㄹ 탈락 꼴, 2026-12-19 — '집을 사는 게 좋을까요 파는 게 좋을까요'가
# 매수로만 읽혔다). 꼬리를 한정해 '집 앞에서 파는 떡볶이'·'땅을 파는 꿈'을 받지 않는다.
_SELL_VERB = r"팔|파는\s*(?:게|것|건|쪽|편)|매도|매각|처분|넘기|정리"
_REAL_ESTATE_SALE_RE = re.compile(
    _REAL_ESTATE_NOUN + rf"[^.?!\n]{{0,12}}?(?:{_SELL_VERB}|매매)"
)
_REAL_ESTATE_PURCHASE_RE = re.compile(
    _REAL_ESTATE_NOUN
    + r"[^.?!\n]{0,12}?(?:살\s*(?:수|까|래|려|때)|살까|사면|사는\s*[게것]|사고\s*싶|사야"
    r"|사도\s*[될돼]|사기\s*(?:좋|적|에)|사려|구입|구매|매수|장만|마련|분양)"
)


def is_real_estate_sale(text: str) -> bool:
    """부동산·점포 매도·양도 질문인가(매물 명사 + 매도 동사 결합)."""
    return bool(_REAL_ESTATE_SALE_RE.search(text or ""))


def is_real_estate_purchase(text: str) -> bool:
    """부동산 매수·장만 질문인가(매물 명사 + 매수 동사 결합, 거주 '살다'는 제외)."""
    return bool(_REAL_ESTATE_PURCHASE_RE.search(text or ""))


def is_real_estate_trade(text: str) -> bool:
    """부동산 거래(매도·양도·매수) 질문인가 — 계약·문서 사건 앵커 대상."""
    return is_real_estate_sale(text) or is_real_estate_purchase(text)


# 매도 쪽만 가리키는 동사 — '매매'는 사고파는 일을 함께 이르는 말이라 방향을 정하지 못한다.
_REAL_ESTATE_SELL_ONLY_RE = re.compile(
    _REAL_ESTATE_NOUN + rf"[^.?!\n]{{0,12}}?(?:{_SELL_VERB})"
)
#: 매물 명사 없이 뒤따르는 매도 표현 — '집을 사는 게 좋을까요 파는 게 좋을까요'의 뒤 절.
_SELL_FOLLOW_RE = re.compile(r"(?:파는\s*(?:게|것|건|쪽|편)|팔(?:까|지|아야|면)|매도)")


def real_estate_deal_side(text: str) -> str | None:
    """부동산 거래 질문의 방향 — 'sell'·'buy'·'both', 거래 질문이 아니면 None.

    매도 동사(팔다·매도·매각·처분·넘기다·정리)만 있으면 'sell', 매수 동사(사다·구입·장만·분양 등)만
    있으면 'buy', 둘 다 있거나 '매매'만 말했으면 'both'다. 방향은 서술(블록 머리·같은 영역 후보
    선별)에만 쓰고 점수·판정에는 쓰지 않는다(2026-12-19).
    """
    if not is_real_estate_trade(text):
        return None
    buy = is_real_estate_purchase(text)
    # 매수 절 뒤에 명사 없이 이어지는 매도 표현('… 사는 게 좋을까요 파는 게 좋을까요')도
    # 매도로 센다.
    sell = bool(_REAL_ESTATE_SELL_ONLY_RE.search(text or "")) or (
        buy and bool(_SELL_FOLLOW_RE.search(text or ""))
    )
    if sell and not buy:
        return "sell"
    if buy and not sell:
        return "buy"
    return "both"


# 진행 중 사업·동업 발화(2026-11-03 데굴님 승인 — 실사례 '언니랑 같이 작은 사업을 하고 있는데
# 동업 괜찮아?'가 career 도메인이지만 사건 키가 없어 이직·채용 제안 후보로 흘렀다).
# 사업 명사 + 진행 서술(하고 있/운영/하는 중/중이/차렸) 또는 '동업' 단독. '사업' 단독은 도메인
# 어휘로만 남긴다('사업장 이전'은 거주 도메인). 창업·개업은 EVENT_WORDS(business_start) 그대로.
_BUSINESS_IN_PROGRESS_RE = re.compile(
    r"(?:사업|장사|자영업|매장|가게|식당|카페|공방|쇼핑몰|스토어|학원|회사)\s*(?:을|를|도|은|는)?"
    r"\s*(?:같이\s*|함께\s*)?(?:하고\s*있|운영|하는\s*중|중이|차렸|차려서|열었|하고\s*계)"
    r"|동업"
)


def is_business_in_progress(text: str) -> bool:
    """진행 중인 사업·동업 발화인가 — business_expansion 앵커·요청 한정 business_owner 의 근거."""
    return bool(_BUSINESS_IN_PROGRESS_RE.search(text or ""))


# ── AI 활용·AI로 해 보려는 일·직업 변동 고민(2026-12-28 직업 변동·AI 활용 강의 원고 대조) ─────────
# dry-run 에서 'AI를 잘 활용할 수 있는 사주인가요?'·'AI를 이용해서 유튜브를 해보려해, 앱을
# 만들어보려하는데 잘될까?'·'요즘 갑자기 새로운 일을 해 보고 싶은데 왜 그럴까요?'가 분야 낱말이 없어
# 범위 좁힘 안내로 끝났다. 문자열 표지로 직업 영역에 세우고, 블록·지시문은 채팅이 같은 표지로
# 붙인다.
_AI_WORD = (
    r"(?:(?<![A-Za-z])(?:AI|Ai|ai)(?![A-Za-z])|에이아이|인공\s*지능|챗\s*지피티|지피티"
    r"|(?<![A-Za-z])(?:[Cc]hat\s*)?(?:GPT|gpt)(?![A-Za-z])|생성형|(?<![A-Za-z])LLM(?![A-Za-z])"
    r"|바이브\s*코딩)"
)
_AI_WORD_RE = re.compile(_AI_WORD)
#: 이 서비스의 답·풀이를 가리키는 말('AI가 틀렸어'·'AI 풀이가 이상해'·'너 AI야?') — 활용 질문이
#: 아니다.
_AI_SERVICE_REF_RE = re.compile(
    _AI_WORD + r"\s*(?:가|는|도|의|한테|에게)?\s*(?:답|풀이|상담|채팅|해석|말한|말했|말해\s*준"
    r"|틀렸|틀린|틀리|맞혔|맞췄|알려\s*준|봐\s*준|(?:이|가)?\s*(?:야|니|냐|지)\s*\?)"
    r"|(?:너|넌|당신|선생님)\s*(?:는|은|도)?\s*" + _AI_WORD
    # 'AI가 준비하라고 했는데 맞아?' — 앞 답이 시킨 말·전한 말을 되묻는 꼴.
    + r"|" + _AI_WORD + r"\s*(?:가|는|도)\s*[^?!.]{0,15}?(?:하라고|말라고|으라고|보라고"
    r"|[라다]고\s*(?:했|말했|그랬|알려|하셨))"
)
#: 본인이 하는(하려는) 일로 말하는 표지 — AI 낱말만 있고 이 표지가 없으면('AI가 발전하면 세상이
#: 어떻게 될까') 활용 질문으로 보지 않는다.
_AI_SELF_ACT_RE = re.compile(
    r"해\s*보|하려|할까|하고\s*싶|시작|배우|배워|공부|활용|이용|사용|써\s*(?:서|도|야|볼|보)|쓰(?:는|면|려)"
    r"|쓸\s*수|만들|개발|이직|전향|넘어가|맞(?:을|나|는|아|을까)|어울|적성|소질|재능|잘\s*(?:할|될|쓸|다룰)"
    r"|잘될|사주|직업|부업|사업|창업|유튜브|유튜버|수익|취업|진로|커리어"
    r"|팔아|팔려|팔(?:면|까)|벌(?:어|려|까|\s*수)|돈이?\s*(?:될|되)|그려|찍어|올려|운영|도전|준비"
    r"|직무|일자리|분야|업계|관련\s*(?:일|직|업)|쪽\s*(?:일|으로|은|이|도)|엔지니어|개발자|전문가|자격증"
)
#: 투자 대상으로서의 AI('AI 관련주 어때?'·'AI 분야 주식') — 본인의 일을 묻는 말이 아니다.
_AI_INVEST_RE = re.compile(r"주식|관련주|테마주|종목|코인|ETF|etf|펀드|투자|매수|매도")
#: AI 를 붙여 해 보려는 일의 종류(콘텐츠·제품·부업·사업).
_AI_VENTURE_NOUN_RE = re.compile(
    r"유튜브|유튜버|채널|앱|어플|서비스|프로그램|사이트|홈페이지|블로그|부업|수익|사업|창업|스타트업"
    r"|쇼핑몰|강의|콘텐츠|컨텐츠|전자책|자동화|에이전트|제품|게임|웹툰|영상|쇼츠|인스타"
    r"|그림|이미지|음악|노래|작곡|소설|굿즈|이모티콘|스토어|디자인|책을|책\s*(?:쓰|내|출간)"
)
_AI_VENTURE_TRY_RE = re.compile(
    r"해\s*보|하려|할까|하고\s*싶|만들|시작|준비|도전|런칭|출시|운영|키우|키워|벌\s*수|벌어|차리"
    r"|팔아|팔려|팔(?:면|까)|그려|찍어|올려|돈이?\s*(?:될|되)|쓰려|써\s*보|내\s*보"
)
#: AI 가 맞는지를 묻는 꼴(적성) — 직업 분야 질문으로 본다.
_AI_FIT_RE = re.compile(
    r"맞(?:을|나|는|아|을까)|어울|적성|소질|재능|잘\s*(?:할|쓸|다룰|활용)|활용할\s*수|넘어가도"
    r"|해도\s*(?:될|괜찮)|사주\s*(?:인가|일까|야|예요|입니까|인지)|어떤\s*일"
    r"|어때|어떨까|어떤가|어떻(?:게\s*(?:보|생각)|습니까|나요)|괜찮(?:을|나|아)"
)


def is_ai_tool_question(text: str) -> bool:
    """AI(생성형 도구)를 본인의 일·공부·시도에 쓰는 것을 묻는 말인가(문자열 표지).

    'AI를 잘 활용할 수 있는 사주인가요?'·'AI 쪽으로 이직하려는데 잘될까요?'·'AI로 유튜브 해보려는데
    잘될까요?'. 이 서비스의 답을 가리키는 말('AI가 틀렸어'·'너 AI야?')과 본인의 일로 말하는 표지가
    없는 말('AI가 발전하면 세상이 어떻게 될까'), 남을 주어로 세운 말('남편이 AI로 사업한다는데')이면
    False — 글자 줄은 질문한 사람의 명식으로 싣는 줄이라 남의 일에 붙이지 않는다.
    """
    text = text or ""
    if not _AI_WORD_RE.search(text) or _AI_SERVICE_REF_RE.search(text):
        return False
    if _AI_INVEST_RE.search(text):
        return False
    return bool(_AI_SELF_ACT_RE.search(text)) and _trait_subject(text) != "other"


def is_ai_venture_question(text: str) -> bool:
    """AI 를 붙여 무언가를 해 보려는 시도(유튜브·앱·부업·사업)를 묻는 말인가.

    'AI를 이용해서 유튜브를 해보려해, 앱을 만들어보려하는데 잘될까?'. 사건 키가 따로 없을 때 '새 일
    시작(business_start)' + '결과물 공개(creative_output)'로 앵커하는 근거다.
    """
    text = text or ""
    return (
        is_ai_tool_question(text)
        and bool(_AI_VENTURE_NOUN_RE.search(text)) and bool(_AI_VENTURE_TRY_RE.search(text))
    )


def is_ai_fit_question(text: str) -> bool:
    """AI 가 본인에게 맞는지(적성)를 묻는 말인가 — 직업 분야 질문 표지의 근거."""
    text = text or ""
    return is_ai_tool_question(text) and bool(_AI_FIT_RE.search(text))


# ── 해 보려는 일(콘텐츠·온라인 판매)을 묻는 말(2026-12-28 실답 대조) ─────────────────────────────
# '앞으로 어떤일을 해야할까' → 'AI 관련 직무는 어때?' → '유튜브도 가능성있을까?'의 셋째 턴이 범위
# 좁힘(되묻기)으로 갔다. '유튜브'·'블로그'가 어느 영역 낱말에도 없어 AI 낱말 없이 물으면
# 종합운으로 떨어졌다. 낱말 바로 뒤에 해 보려는 뜻·가능성을 묻는 말이 붙을 때만 본다
# ('유튜브에서 봤는데'는 제외).
_VENTURE_NOUN = (
    r"(?:유튜브|유튜버|유투브|유투버|크리에이터|인플루언서|스트리머|블로그|블로거|틱톡|틱톡커"
    r"|인스타(?:그램)?|쇼츠|릴스|스마트\s*스토어|온라인\s*(?:판매|강의|클래스)|전자책|웹툰|웹소설"
    r"|이모티콘|앱\s*(?:개발|출시|제작)|1인\s*(?:방송|미디어|기업)|개인\s*방송)"
)
_VENTURE_ASK_RE = re.compile(
    _VENTURE_NOUN
    + r"\s*(?:채널|계정|운영|활동|제작)?\s*(?:도|를|을|는|은|가|이|로|으로|쪽|쪽은|쪽도)?\s*"
    r"(?:한번\s*|다시\s*|새로\s*|지금\s*|부업으로\s*|본업으로\s*|직업으로\s*)?"
    r"(?:해(?:도|서|야|볼|보|\s|요|\?|$)|하(?:면|는|려|고|기)|할(?:까|\s|만)|시작|운영|도전|키우|키워"
    r"|가능성|잘\s*될|될까|되나|되려|어때|어떨|어떤가|괜찮|맞(?:을|나|는|아)|전향|데뷔|성공|돈|수익"
    r"|먹고\s*살)"
    # '인스타로 옷 팔아보려는데' — 수단('~로') 뒤에 파는 것·버는 것이 몇 낱말 떨어져 오는 꼴.
    r"|" + _VENTURE_NOUN + r"\s*(?:로|으로)\s[^?!.,]{0,12}?(?:팔|벌|돈|수익|장사|판매)"
)


def is_venture_question(text: str) -> bool:
    """콘텐츠·온라인 판매처럼 스스로 벌여 보려는 일을 묻는 말인가(문자열 표지).

    '유튜브도 가능성있을까?'·'유튜브 시작하면 잘될까요?'·'블로그로 돈 벌 수 있을까요?'. 사건
    키가 따로 없을 때 '새 일 시작(business_start)' + '결과물·창작(creative_output)'으로 앵커하고
    직업 영역으로 세우는 근거다. 본 곳을 말하는 꼴('유튜브에서 봤는데')·남을 주어로 세운 말·앞 답을
    가리키는 말이면 False.
    """
    text = text or ""
    if not _VENTURE_ASK_RE.search(text):
        return False
    return _trait_subject(text) != "other" and not _ANSWER_REF_RE.search(text)


#: 직업 변동 고민 — 일·직업이 바뀌는 시기·횟수, 새 일을 해 보고 싶은 마음, 지금 일을 언제까지.
_CAREER_PHASE_RE = re.compile(
    r"(?:직업|직장|일|업종|직종|진로|커리어)(?:이|가|을|를|은|는|도)?\s*(?:몇\s*번|자주|계속|또|언제)?"
    r"\s*(?:이나\s*)?바(?:뀌|꾸|꿔|꿀|꿨)"
    r"|몇\s*번(?:이나)?\s*(?:직업|직장|일|업종)"
    r"|(?:새로운|새|다른)\s*(?:일|직업|분야|공부|길)(?:을|를|이|로)?\s*(?:해\s*보고\s*싶|하고\s*싶"
    r"|시작하고\s*싶|찾고\s*싶|배우고\s*싶|해\s*볼까|가고\s*싶|해야\s*할)"
    r"|(?:이|지금\s*하는|하는|하고\s*있는)\s*일(?:을|은)?\s*언제까지|언제까지\s*(?:이\s*일|일을|직장|회사)"
    r"|직업\s*변동|업종\s*전환|직무\s*전환|커리어\s*전환|전업(?:을|하|할)|직업을?\s*몇"
)


def is_career_phase_question(text: str) -> bool:
    """일·직업이 바뀌는 시기·횟수나 새 일을 해 보고 싶은 마음, 지금 일을 언제까지 하는지를 묻는가.

    '직업이 몇 번 바뀌는 사주인가요?'·'요즘 갑자기 새로운 일을 해 보고 싶은데 왜 그럴까요?'·'지금
    하는 일을 언제까지 할 수 있을까요?'. 남을 주어로 세운 말·앞 답을 가리키는 말이면 False.
    """
    text = text or ""
    if not _CAREER_PHASE_RE.search(text):
        return False
    return _trait_subject(text) != "other" and not _ANSWER_REF_RE.search(text)


# ── 전화 상담 7건 dry-run 대조(2026-12-02, doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §15) ──────────
# 상담에서 실제로 나온 질문이 다른 주제로 갈리던 결함 교정. 공유 EVENT_WORDS·도메인 어휘 표는 그대로
# 두고, 파서 안에서 문맥 표지로만 가른다.
#: 일터로서의 병원 — '병원에서 일하는데 … 직종을 바꾸고 싶어요'가 EVENT_WORDS 의 '병원' 때문에 건강
#: 질문(health_attention)으로 갔다. '다니다'는 환자로 다니는 뜻이 흔해 넣지 않는다.
_WORKPLACE_HOSPITAL_RE = re.compile(
    r"병원\s*(?:에서|에|을|를)?\s*(?:[가-힣]{1,8}(?:로|으로)\s*)?"
    r"(?:일하|일을\s*하|일해|근무|재직|취업|취직|이직|입사|퇴사|그만두)"
    r"|병원\s*(?:일(?!정)|업무|근무)"
)
#: 건강 문맥 표지 — 이 낱말이 함께 있으면 '병원'은 일터가 아니라 건강 이야기일 수 있어 그대로 둔다.
_HEALTH_CONTEXT_RE = re.compile(r"건강|수술|아프|아파|아픈|치료|진료|입원|검사|통증|몸이|몸은|진단")
#: 직종·업종을 바꾸는 말 — '이직'이라는 낱말이 없어도 이직·직업 변화 사건이다.
_JOB_SWITCH_RE = re.compile(
    r"(?:직종|직업|업종|직무)\s*(?:을|를)?\s*(?:바꾸|바꿔|바꿀|옮기|옮겨|옮길|전환|변경)"
)
#: 일·조직과 '맞다' — 궁합 어휘('잘 맞·안 맞·어울리')의 주어가 사람이 아니라 일·조직·공부일 때.
#: '조직이 안 맞는 것 같아서 프리랜서로 나왔는데 …'가 관계 질문으로 가 배우자·결혼 블록이 실렸다.
#: '일'은 '내일·매일·생일'의 음절이라 낱말 첫머리일 때만 본다.
_WORK_MISFIT_RE = re.compile(
    r"(?P<noun>조직|회사|직장|(?<![가-힣])일|업무|직무|직종|업종|적성|분야|부서|전공|공부|학교|학과)"
    r"\s*(?:생활)?\s*(?:이|가|은|는|도)?\s*(?:(?:나|저|내|제)\s*(?:랑|하고|한테|에게|와|과)?)?"
    r"\s*(?:잘\s*)?(?:잘\s*맞|안\s*맞|어울리)"
)
_WORK_MISFIT_STUDY_NOUNS = frozenset({"전공", "공부", "학교", "학과"})
#: 명식 풀이 요청 — '제 사주를 처음부터 분석해 주세요'·'사주 좀 풀어 주세요'. '내 사주 어때?'와
#: 같은 원국 풀이(Q8)인데 '내 사주'라는 꼴이 아니어서 종합운 → 범위 좁힘 안내로 갔다(데굴님 결정 1).
_CHART_READ_REQUEST_RE = re.compile(
    r"(?:사주|명식|팔자|원국)[^.?!\n]{0,12}?"
    r"(?:분석|풀이|풀어|해석|봐\s*주|봐\s*줘|봐\s*줄|봐\s*드|설명|읽어|알려)"
)
#: 본인 성향 확인형(2026-12-03 영상 101편 대조, 데굴님 "제안대로 진행") — 시점·분야·사건 없이
#: '저는 ~한 편/사람/사주인가요', '제 매력이 뭔가요', '왜 이렇게 ~할까요'처럼 자기 성향을 묻는 말.
#: 영상 주제를 질문 꼴로 바꾼 101문장 가운데 51문장이 범위 좁힘 안내로 막혔고 대부분 이 꼴이었다
#: (doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §3). 종합운(Q1)으로 떨어졌을 때만 원국
#: 풀이(Q8)로 본다 — 호출부가 분야·사건·시점이 없는지 확인한다.
#: 받침이 ㄴ인 한글 음절 — '많은 편'·'센 편'처럼 관형형 뒤의 '편'만 성향 질문으로 본다('개편인지'·
#: '제 편인가요'·'남편인데'는 아니다, 2026-12-03 검수).
_N_FINAL_SYLLABLES = "".join(chr(0xAC00 + i * 28 + 4) for i in range(19 * 21))
_SELF_TRAIT_ASK_RE = re.compile(
    rf"[{_N_FINAL_SYLLABLES}]\s*편\s*"
    r"(?:인가요?|일까요?|인지|인\s*걸까요?|이에요|예요|이야|이니|맞나요?|맞아요?|맞죠)"
    r"|(?:매력|재능|장점|단점|강점|약점|특징|본모습|이상형|정신\s*연령)\s*(?:이|가|은|는|도)?\s*"
    r"[^.?!\n]{0,14}?(?:뭔가요|뭐예요|뭐야|뭘까|무엇|있나요|있을까|있어요|나오나요|어때|어떤가요"
    r"|몇\s*살)"
    r"|(?<![가-힣])(?:촉|신기|끼|복)(?:이|가)\s*(?:있|좋|많|센)"
    r"|왜\s*(?:이렇게|이리|그렇게|자꾸|맨날|항상|늘)\s*[^.?!\n]{1,18}?(?:까요?|죠|나요|는지)"
    r"|(?:저를|나를|절|날)\s*왜\s*(?:좋아|싫어|어려워|무서워|편하게)"
    r"|어떤\s*(?:상황|때|걸|것|순간)[^.?!\n]{0,18}(?:화가?\s*[나내]|폭발|무너|약해|지치)"
    r"|화\s*나면\s*어떻게|건드리면"
    r"|(?:닮고|되고)\s*싶어\s*하는\s*모습|추구하는\s*모습"
)
#: '~한 사람/사주/타입/~형인가요' 꼴 — 주어가 본인임이 드러날 때만 성향 질문으로 본다. 1인칭 표지
#: 없이 받으면 앞 답을 잇는 후속 질문('주변에 있는 사람이야 아니면 새로운 사람이야?')·사업 유형
#: 되물음('제품형인지 서비스형인지')까지 원국 풀이로 끌려간다(2026-12-03 질문 1,676개 재생).
_SELF_KIND_ASK_RE = re.compile(
    r"(?:사람|사주|팔자|타입|체질|스타일|부류|[가-힣]{2,}형)\s*"
    r"(?:인가요?|일까요?|인지|인\s*걸까요?|이에요|예요|이야|이니|맞나요?|맞아요?|맞죠)"
)
#: 1인칭 표지 — '제품'·'내년'처럼 한글이 이어 붙은 낱말은 아니다.
_FIRST_PERSON_RE = re.compile(
    r"(?<![가-힣])(?:저는|저도|저한테|저를|제가|제\s|전\s|저\s|나는|나도|내가|내\s|난\s|본인)"
)
#: 묻는 말의 표지 — 평서문('~하는 편이에요.'·'현침살의 기운이 있어요.')은 성향 질문이 아니다. 답변
#: 문장이나 사용자의 사실 진술이 원국 풀이로 가지 않게 막는다.
_QUESTION_FORM_RE = re.compile(
    r"\?|나요|까요|가요|을까|일까|할까|될까|인가|인지|는지|은지|알려|궁금|뭐야|뭐예요|뭔데"
    r"|어때|어떤가|어떻게|왜\s|무슨|봐\s*줘|봐\s*주|말해\s*줘"
)
#: 신살·구조 용어(엔진이 판정하는 것) — '화개살이 있다는데', '간여지동이 무슨 뜻', '충이 많은데'.
#: 이름은 엔진 신살 이름과 통용 이름(`notation.SINSAL_ALIASES`)에서 뜻이 겹치지 않는 것만 적는다
#: ('망신'·'장성'·'태극'처럼 일상어와 겹치는 줄임말은 '~살'·'~귀인'이 붙을 때만).
_STRUCTURE_TERM_RE = re.compile(
    r"도화살|홍염살?|화개살?|괴강살?|백호(?:대)?살?|양인살?|현침살?|귀문(?:관살?)?|원진살?"
    r"|천을귀인|천덕귀인|월덕귀인|문창귀인|문곡귀인|학당귀인|태극귀인|천주귀인|천의성|천문성"
    r"|암록|금여록?|황은대사|관귀학관|망신살|장성살|반안살|육해살|고신살|과숙살|겁살|재살"
    r"|간여지동|병존"
    r"|(?<![가-힣])(?:비겁|식상|재성|관성|인성|비견|겁재|식신|편재|정재|편관|정관|편인|정인)"
    r"|(?<![가-힣])상관(?!\s*(?:없|있|않|안\s|마|하지))"
    r"|무관\s*사주|무재\s*사주|무인성|무식상|무비겁"
    r"|12\s*운성|십이운성|(?:사주|명식|원국)에\s*(?:충|합|형)(?:이|도)?"
)
#: 뜻이 넓은 구조 낱말 — 본인 명식을 가리키는 말(사주·명식·1인칭)이 함께 있을 때만 받는다.
#: '지역 오행은 봐줄 수 있나요?'·'창원 성산구의 오행은 뭐야?'는 지역 오행 질문이다.
_GENERIC_STRUCTURE_TERM_RE = re.compile(
    r"오행|일간|월지|일지|음기|양기|삼합|육합|방합|귀인|흉살|공망|같은\s*글자"
)
_CHART_REF_RE = re.compile(r"사주|명식|팔자|원국")
_STRUCTURE_ASK_RE = re.compile(
    r"있다는데|있다던데|있대|있나요|있어요|있는지|있으면|있는데|있다고|많은데|많다는데|많으면|많대"
    r"|없는데|없으면|없다는데|없대|뭔가요|뭐예요|뭐야|무슨\s*뜻|괜찮|안\s*좋|좋은\s*건|나쁜\s*건"
    r"|어떻게\s*쓰|뭐가\s*좋|뭐가\s*다|강한가|센가|분포|부족"
)
#: 삼재를 직접 묻는 말 — '저 지금 삼재인가요', '삼재가 끝나면', '삼재인데 큰일을 벌여도 되나요'.
SAMJAE_WORD_RE = re.compile(r"삼재")
#: 생활 선택형 — 혼자 살기·함께 살기·쉬는 법(원국 성향으로 답한다).
_LIFESTYLE_FIT_RE = re.compile(
    r"혼자\s*(?:사는|살[면아]|지내)|같이\s*(?:살|사는|지내)|함께\s*(?:살|사는)|룸메이트"
    r"|살을?\s*빼|다이어트|쉬는\s*(?:법|방법)"
)
#: 나이 차 취향 — 관계 영역의 원국 성향 질문.
#: '연하'·'연상'은 낱말 첫머리에서, 뒤에 조사·띄어쓰기가 올 때만 — '출연하게'·'금연하려는데'·
#: '막연하게'·'당연하게'·'유연하게'는 아니다(2026-12-03 검수).
_AGE_GAP_RE = re.compile(
    r"(?<![가-힣])(?:연상\s*연하|연하\s*연상|(?:연하|연상)(?:남|녀|이|가|를|의|인|랑|과|와|한테|만|도"
    r"|\s|$|\?))|동갑|나이\s*차"
)
#: 다가가는 법 — 관계 영역 분석(시점 없이도 연애 성향·방식으로 답한다).
#: '다가가'는 사람에게 다가가는 말만('…에게/한테 다가가'·'먼저 다가가') — '목표에 다가가고'는
#: 아니다.
_APPROACH_RE = re.compile(
    r"좋아하는\s*사람|짝사랑|고백|호감|(?:에게|한테)\s*(?:먼저\s*)?다가가|먼저\s*다가가"
)
#: 남을 가리키는 말(관계어·지시어).
_OTHER_PERSON_WORDS = (
    r"엄마|어머니|아빠|아버지|부모님?|아들|딸|자녀|아이|남편|아내|신랑|와이프|남자\s*친구"
    r"|여자\s*친구|남친|여친|애인|상사|동료|친구|동업자|팀장|사장님?|대표님?|선배|후배"
    r"|누나|언니|오빠|동생|그\s*사람|그분|그\s*남자|그\s*여자|걔|상대방?"
)
#: 남을 주어로 한 성향 질문 — 본인 명식의 성향 질문으로 읽지 않는다(원칙 7: 대상 우선 확정).
#: 주격·보조사가 붙은 꼴. 다만 뒤에 있다·없다·생기다·되다·많다 같은 말이 오면 그 사람은 묻는 대상이
#: 아니라 본인 성향의 내용이다('저는 친구가 많은 편인가요'·'저는 남편이 있는 사주인가요'·'제가
#: 엄마가 될 수 있는 사주인가요', 2026-12-03 검수).
_OTHER_PERSON_SUBJECT_RE = re.compile(
    rf"(?:{_OTHER_PERSON_WORDS})(?:은|는|이|가|도|께서)"
    r"(?!\s*(?:있|없|생기|생길|생겨|되|될|돼|된|많|적|여럿|하나|둘|셋))"
)
#: 조사 없이 남을 앞세운 꼴 — 문장 첫머리나 '우리·제·내' 뒤의 관계어에 띄어쓰기나 '의'가 이어질 때
#: ('남편 왜 이렇게 화를 낼까요'·'남편의 장점이 뭔가요'·'우리 엄마 단점이 뭘까요'·'그 사람 장점이
#: 뭘까요'). 검수 전에는 이 꼴이 본인 성향 질문으로 읽혀 본인 원국으로 답했다.
_OTHER_PERSON_BARE_RE = re.compile(
    rf"(?:^\s*|(?<![가-힣])(?:우리|제|내)\s*)(?:{_OTHER_PERSON_WORDS})"
    r"(?:의\s*|\s+(?!(?:있|없|생기|생길|생겨|되|될|돼|된|많|적)))"
)
#: 본인을 주어로 세운 말 — '저는'·'제가'·'나는'·'내가'·'전'·'난'(소유의 '제'·'내'는 아니다).
_SELF_SUBJECT_RE = re.compile(
    r"(?<![가-힣])(?:저는|저도|제가|나는|나도|내가|본인은|본인이)|(?<![가-힣])(?:전|난)(?=\s)"
)
_OTHER_PERSON_ASK_RE = re.compile(r"왜\s*(?:그럴|저럴|그러|저러)|어떻게\s*(?:지내|대하|해야)")
#: 앞 답이나 서비스를 가리키는 말 — '그 정도면 좋은 편인가요'·'왜 이렇게 답이 다르죠'·'태어난 시간을
#: 몰라도 상관 있나요'는 본인 성향 질문이 아니다(2026-12-03 검수).
_ANSWER_REF_RE = re.compile(
    r"^\s*(?:그|이|저)\s*(?:정도|점수|결과|말|답|거|게|건)|점수|등급|말씀|답이|답은|답변|풀이가"
    r"|설명이|결과가|하셨|태어난\s*시간|시간을\s*몰"
)


def _ask_start(text: str) -> int | None:
    """성향을 묻는 말(본인·남 공통)이 처음 나오는 자리 — 없으면 None."""
    starts = [
        m.start() for rx in (_SELF_TRAIT_ASK_RE, _SELF_KIND_ASK_RE, _OTHER_PERSON_ASK_RE)
        if (m := rx.search(text))
    ]
    return min(starts) if starts else None


def _trait_subject(text: str) -> str | None:
    """성향 질문의 주어 — 'other'(남)·'self'(본인)·None(드러나지 않음).

    묻는 말 앞에 나온 주어 가운데 가장 가까운 것을 고른다('언니는 결혼했는데 저는 왜 이렇게
    늦을까요'는 본인). 묻는 말 앞에 주어가 없으면 문장 어디든 남을 주어로 세운 말이 있을 때 'other'.
    """
    marks: list[tuple[int, str]] = []
    for m in _OTHER_PERSON_SUBJECT_RE.finditer(text):
        marks.append((m.start(), "other"))
    for m in _OTHER_PERSON_BARE_RE.finditer(text):
        marks.append((m.start(), "other"))
    for m in _SELF_SUBJECT_RE.finditer(text):
        marks.append((m.start(), "self"))
    if not marks:
        return None
    ask = _ask_start(text)
    before = [mk for mk in marks if ask is None or mk[0] < ask]
    if before:
        return max(before)[1]
    return "other" if any(kind == "other" for _pos, kind in marks) else None


def _carry_samjae(prev: IntentJson, text: str) -> bool:
    """직전 질문을 이어받는 후속 턴이 삼재 표지를 이어받는가.

    이번 말에 '삼재'가 있거나, 직전 질문이 삼재만 물은 원국 풀이(사건 없음)였을 때만 참이다.
    '올해 삼재라는데 이직운 어때요?' 뒤의 '5월은 어때?'는 이직 질문의 후속이라 삼재 블록을 다시
    싣지 않는다(2026-12-03 검수 — 표지가 복제본에 남아 매 턴 '올해는 삼재가 아니다'로 시작했다).
    """
    if SAMJAE_WORD_RE.search(text):
        return True
    return bool(
        prev.samjae_question and prev.event_key is None
        and prev.query_type is QueryType.CHART_ANALYSIS
    )


#: 공부 구조 질문(2026-12-19) — 타고난 공부 구조를 묻는 꼴. '공부 사주/팔자/체질/머리', '공부로
#: 풀릴까·성공할까·가야 할까', '공부와 인연·맞나', '공부 운·복을 타고났나'.
_STUDY_STRUCTURE_ASK_RE = re.compile(
    r"공부(?:를|가|에)?\s*(?:잘\s*)?(?:할|하는|맞는|되는|소질\s*있는)?\s*(?:사주|팔자|체질|머리|재능|소질)"
    r"|공부\s*(?:로|쪽으로)\s*[^.?!\n]{0,8}?(?:풀릴|풀리|성공|될까|되나|가야|가도|가는\s*게|먹고\s*살)"
    r"|공부\s*(?:와|랑|하고)\s*(?:인연|잘\s*맞|맞는|맞나|맞을)"
    r"|공부\s*(?:운|복)(?:이|은|을)?\s*(?:타고|있는\s*사주|있는\s*편)"
    r"|학업\s*운(?:이|은|을)?\s*타고"
)


def is_study_structure_question(text: str) -> bool:
    """시점·사건 없이 타고난 공부 구조를 묻는 말인가(평서문·앞 답을 가리키는 말이면 False).

    '저는 공부 사주인가요? 공부로 풀릴까요?'·'우리 아이는 공부 머리가 있나요?'. 분야가 학업이고
    시점·사건이 없는지는 호출부가 본다. 대상(본인·동반자)은 여기서 가르지 않는다 — 대상 확정은
    종전 경로가 맡는다.
    """
    return bool(
        _STUDY_STRUCTURE_ASK_RE.search(text) and _QUESTION_FORM_RE.search(text)
        and not _ANSWER_REF_RE.search(text)
    )


#: 실행·게으름 자기 질문(2026-12-26 새해 목표·게으름 강의 원고 대조, 데굴님 승인) — 게으름·실행력·
#: 미루기·마무리·진도를 본인 일로 묻거나 털어놓는 말. 종전에는 강의 꼴 질문 12개 가운데 4개가 범위
#: 좁힘 안내로 끝났고('작심삼일인데 실행력이 약한 사주인가요'·'어느 정도 되면 늘어져요'·'진도가 안
#: 나가는 느낌이에요'·'새해 목표를 끝까지 해낼 수 있을까요') '몸이 안 움직여요'는 건강으로 갔다
#: (doc/v2_2/EXTERNAL_TEXT_GAP_EXECUTION_LECTURE.md §2-1). '미루다'는 결정 시기를 묻는 말('이직을
#: 미루는 게 좋을까요')과 겹쳐 반복·습관 표지가 붙은 꼴만, '늘어지다'는 일정이 늘어지는 말과 겹쳐
#: 진행 표지·1인칭이 앞선 꼴만 받는다. '목표를 이룰 수 있을까요'·'계획을 달성할 수 있을까요'는
#: 결과를 묻는 운 질문이라 받지 않는다 — '끝까지 해낼·지킬' 꼴만 받는다.
_EXECUTION_WORD_RE = re.compile(
    r"게으[르른름를]|게을|나태|작심\s*삼일|실행력|추진력|뒷심|용두사미|끈기"
    r"|(?:마무리|끝맺음)(?:가|를|이|은|는|도)?\s*(?:약|못|안\s*되|잘\s*안|부족|서툴)"
    r"|끝을\s*(?:잘\s*)?못\s*(?:내|맺|보)"
    r"|진도가?\s*(?:잘\s*)?안\s*나"
    r"|(?:되면|가면|갈수록|하다가|하다\s*보면|중간에|저는|제가|나는|내가)[^.?!\n]{0,10}늘어[지져]"
    r"|(?:자꾸|맨날|매번|항상|늘|계속|습관처럼|버릇처럼)\s*(?:[가-힣]+\s*){0,2}미[루뤄]"
    r"|미루는\s*(?:습관|버릇|성격|편)"
    r"|(?:야\s*(?:하|되|돼)|하려|고\s*싶)[^.?!\n]{0,10}(?:는데|지만)[^.?!\n]{0,18}"
    r"(?:안\s*움직|손이\s*안|안\s*하게\s*[돼되]|못\s*하겠|시작을?\s*못)"
    r"|(?:목표|계획|다짐|결심)[^.?!\n]{0,24}"
    r"(?:끝까지\s*(?:해\s*낼|할\s*수|갈\s*수|지킬|이어\s*갈|못)|지킬\s*수|지켜\s*낼)"
)
#: 몸의 증상·건강 문맥 — 함께 있으면 '안 움직여요'·'못 하겠어요'는 건강 이야기일 수 있어 실행
#: 질문으로 보지 않는다(건강 경로 그대로).
_EXECUTION_HEALTH_RE = re.compile(
    r"아프|아파|아픈|통증|병원|마비|저리|저려|다쳐|다쳤|수술|진단|치료|쥐가|무겁|무거|피곤"
    r"|지쳐|지치|기운이?\s*없|잠을|건강"
)


def is_execution_question(text: str) -> bool:
    """게으름·실행력·미루기·마무리를 본인 일로 묻거나 털어놓는 말인가(문자열 표지).

    '제가 게으른 사주인가요?'·'작심삼일인데 실행력이 약한가요'·'해야 하는데 안 움직이게 돼요'.
    남을 주어로 세운 말('남편이 게을러요'), 건강 문맥 낱말이 함께 있는 말('허리가 아파서 몸이 안
    움직여요'), 앞 답·서비스를 가리키는 말이면 False. 묻는 꼴이 아니어도 받는다 — 상담을 여는 말은
    평서문으로 오는 일이 많다('어느 정도 되면 늘어져요').
    """
    if not _EXECUTION_WORD_RE.search(text) or _EXECUTION_HEALTH_RE.search(text):
        return False
    return _trait_subject(text) != "other" and not _ANSWER_REF_RE.search(text)


def is_self_trait_question(text: str) -> bool:
    """시점·사건 없이 본인의 성향·보유 구조를 묻는 말인가(주어가 남이거나 평서문이면 False).

    '저는 기가 센 사주인가요?'·'제 숨겨진 매력이 뭔가요?'·'화개살이 있다는데 어떻게 쓰나요?'.
    분야·사건·시점이 없는지는 호출부가 본다(종합운으로 떨어졌을 때만 원국 풀이로 올린다).
    앞 답·서비스를 가리키는 말(`_ANSWER_REF_RE`)이면 False.
    """
    if (
        _trait_subject(text) == "other" or not _QUESTION_FORM_RE.search(text)
        or _ANSWER_REF_RE.search(text)
    ):
        return False
    own = bool(_FIRST_PERSON_RE.search(text))
    if _SELF_TRAIT_ASK_RE.search(text) or (own and _SELF_KIND_ASK_RE.search(text)):
        return True
    # 십성 속칭('무관녀'·'관다남'·'식다녀' …, 2026-12-10) — 십성군의 많음·없음을 성별과 묶어 부르는
    # 말이라 그 자체로 보유 구조를 묻는 질문이다('관다녀 특징 알려줘'·'내가 인다남이야?').
    if has_slang(text):
        return True
    if _STRUCTURE_ASK_RE.search(text) and (
        _STRUCTURE_TERM_RE.search(text)
        or (_GENERIC_STRUCTURE_TERM_RE.search(text) and (own or _CHART_REF_RE.search(text)))
    ):
        return True
    return bool(_LIFESTYLE_FIT_RE.search(text))


def is_other_person_trait_question(text: str) -> bool:
    """남을 주어로 그 사람의 성향·대하는 법을 묻는 말인가.

    '남편이 … 사주인가요', '상사는 왜 그럴까요', '남편 왜 이렇게 화를 낼까요'. 묻는 말의 주어가
    본인이면('저는 친구가 많은 편인가요', '언니는 결혼했는데 저는 왜 이렇게 늦을까요') 받지 않는다.

    평서문('남자친구가 있는 게 아니라 썸 타는 사람이야')은 사실 진술이라 받지 않는다.
    """
    return bool(
        _QUESTION_FORM_RE.search(text)
        and _ask_start(text) is not None
        and not _ANSWER_REF_RE.search(text)
        and _trait_subject(text) == "other"
    )


#: 오행 세력 질문 — '어떤 기운이 제일 센 사람이에요?'·'어떤 오행이 제일 강해요?'.
_ELEMENT_FORCE_ASK_RE = re.compile(
    r"(?:어떤|무슨|어느)\s*(?:기운|오행|글자)\s*(?:이|가|은|는)?\s*(?:제일|가장|더|많이)?\s*"
    r"(?:세|쎄|센|쎈|강하|강한|강해|강할|많)"
)
#: 낱말 '대운' — '역마대운'처럼 한글 뒤에 붙은 것은 제외. 시점어 없는 '대운 봐 주세요'를 지금 대운
#: 질문으로 본다(데굴님 결정 2).
_DAEWOON_WORD_RE = re.compile(r"(?<![가-힣])대운")
#: 퇴직 — '퇴직금·퇴직연금'은 재물 이야기라 뺀다.
_RETIRE_RE = re.compile(r"퇴직(?!금|연금|소득)")
#: 지역을 옮기는 말 — '서울로 올라가려는데'. 해외는 `overseas_work` 가 맡는다.
_REGION_MOVE_RE = re.compile(
    r"(?:" + _SIDO + r"|수도권|지방|고향|본가|시골)\s*(?:으로|로|에)\s*"
    r"(?:올라가|올라갈|올라오|내려가|내려갈|내려오|옮기|옮겨|옮길)"
)


def is_workplace_hospital(text: str) -> bool:
    """'병원'이 일터로 쓰였는가 — 건강 문맥 낱말이 함께 있으면 False(건강 질문으로 둔다)."""
    q = text or ""
    return bool(_WORKPLACE_HOSPITAL_RE.search(q)) and not _HEALTH_CONTEXT_RE.search(q)


def work_misfit_domain(text: str) -> Domain | None:
    """'맞다·어울리다'의 주어가 일·조직·공부이면 그 도메인(직업·학업), 아니면 None."""
    m = _WORK_MISFIT_RE.search(text or "")
    if m is None:
        return None
    return Domain.EDUCATION if m.group("noun") in _WORK_MISFIT_STUDY_NOUNS else Domain.CAREER


# 주의점 어휘 — chart_caution 플래그(관리 프레임 지시문·시점 미승계).
_CAUTION_RE = re.compile(r"주의|조심|약점|단점|취약|리스크|문제점")


#: 날을 골라 달라는 말(좁은 꼴) — '이직하기 좋은 날 잡아줘'·'면접 보기 좋은 날 골라줘'
#: (2027-01-01 후속 2). 이직·면접은 날을 고르는 질문이 아닌 문장에도 흔히 나와, 넓은 날짜어
#: ('날짜'·'좋을지'·'적당한 달')로는 받지 않는다('면접 날짜가 잡혔는데 붙을까'는 결과 질문이다).
#: '좋은 날이 올까'처럼 형편이 풀리는 때를 묻는 관용 표현도 뺀다.
_DATE_PICK_STRICT_RE = re.compile(
    r"(?:좋은|괜찮은|되는|무난한|어떤)\s*날(?:짜)?"
    r"(?!\s*(?:이|은|도)?\s*(?:올까|올지|올\s|오겠|오나|오는|오려|온다|와요|옵니))"
    r"|길일"
)
#: 좁은 꼴로만 택일로 받는 행위 낱말.
_DATE_PICK_STRICT_ACT_RE = re.compile(r"이직|면접")


def is_interview_date_pick(text: str) -> bool:
    """면접 볼 날을 골라 달라는 말인가('면접 보기 좋은 날 골라줘')."""
    return "면접" in text and bool(_DATE_PICK_STRICT_RE.search(text))


def _detect_event(text: str) -> EventKey | None:
    """가장 먼저 등장하는 이벤트 키."""
    found: list[tuple[int, EventKey]] = []
    for key, words in _EVENT_WORDS.items():
        positions = [text.find(w) for w in words if w in text]
        if key is EventKey.EDUCATION_ADMISSION and (m := _ADMISSION_WAITLIST_RE.search(text)):
            positions.append(m.start())  # 추합·예비 번호 — 입학·합격 사건
        if positions:
            found.append((min(positions), key))
    return min(found)[1] if found else None


# 날짜 뒤 일정 표현 — 이 날짜는 출생일이 아니라 사건 날짜다(2026-09-11 실로그: '2026년 8월
# 25일에 시험이 있어 그날의 운세'가 2026-08-25생 임시 동반자로 잡혀 본인이 빠지고 need_subject).
_SCHEDULE_AFTER_DATE_RE = re.compile(
    r"^\s*(?:에|엔|에는|날|날에|부터|까지)?\s*[^\n.?!]{0,10}?"
    r"(?:시험|면접|이사|계약|결혼식|수술|출장|약속|발표|행사|모임|예정|있어|있습니다|있는데|있거든)"
)


def _is_schedule_date(text: str, end: int) -> bool:
    """날짜 매치 직후가 일정 표현이면 True(출생일 아님)."""
    return bool(_SCHEDULE_AFTER_DATE_RE.search(text[end:end + 24]))


_INLINE_BIRTH_RES = (
    re.compile(
        r"(?:음력\s*)?(\d{2,4})년\s*(\d{1,2})월\s*(\d{1,2})일(?:생)?"
        r"(?:\s*(오전|오후)?\s*(\d{1,2})시(?:\s*(\d{1,2})분)?)?"
    ),
    re.compile(r"(\d{4})\.(\d{2})\.(\d{2})\s*(여자|남자)?"),
)


def mask_inline_birth_spans(text: str, today: date | None = None) -> str:
    """즉석 출생일 구간을 공백으로 가린 본문 — 시점 파서 입력용(2026-09-11).

    '1972년 11월 7일생 … 1980년 10월 8일생' 의 '11월 7일'이 올해 날짜 창으로, '일생'이 생애
    지평으로 잡히던 누수를 막는다. 출생일로 채택되는 구간(일정 표현·미래 날짜 배제 규칙 통과)만
    가리므로 사건 날짜('8월 25일에 시험')는 그대로 시점으로 남는다.
    """
    out = list(text)
    for rx in _INLINE_BIRTH_RES:
        for m in rx.finditer(text):
            if rx is _INLINE_BIRTH_RES[0]:
                year = int(m.group(1))
                year += 1900 if year >= 30 and year < 100 else (2000 if year < 30 else 0)
                try:
                    bd = f"{year}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
                    date.fromisoformat(bd)
                except ValueError:
                    continue
            else:
                bd = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            if _is_schedule_date(text, m.end()):
                continue
            try:
                if today is not None and date.fromisoformat(bd) > today:
                    continue
            except ValueError:
                continue
            for i in range(m.start(), m.end()):
                out[i] = " "
    return "".join(out)


def _parse_inline_births(text: str, today: date | None = None) -> list[SubjectRef]:
    """인라인 생년월일(A6/A7) — '91년 10월 31일 오후 3시 부천' / '1998.07.23 여자'.

    배제 규칙(2026-09-11): ①날짜 뒤에 일정 표현이 붙으면 사건 날짜다 ②기준일(today)보다
    미래인 날짜는 태어난 사람이 있을 수 없다. 둘 다 출생일로 보지 않는다.
    """
    out: list[SubjectRef] = []

    def _excluded(birth_date: str, end: int) -> bool:
        if _is_schedule_date(text, end):
            return True
        return today is not None and date.fromisoformat(birth_date) > today

    # 'YY[YY]년 M월 D일 [오전/오후 H시] [지명]' 형태.
    for m in re.finditer(
        r"(?:음력\s*)?(\d{2,4})년\s*(\d{1,2})월\s*(\d{1,2})일(?:생)?"
        r"(?:\s*(오전|오후)?\s*(\d{1,2})시(?:\s*(\d{1,2})분)?)?",
        text,
    ):
        year = int(m.group(1))
        year += 1900 if year >= 30 and year < 100 else (2000 if year < 30 else 0)
        hour = None
        if m.group(5):
            h = int(m.group(5)) + (12 if m.group(4) == "오후" and int(m.group(5)) < 12 else 0)
            minute = int(m.group(6) or 0)
            hour = f"{h:02d}:{minute:02d}"
        calendar = "lunar" if "음력" in text[: m.start() + 3] else "solar"
        gender = "F" if re.search(r"여자|여성", text) else (
            "M" if re.search(r"남자|남성|남자친구", text) else None
        )
        birth_date = f"{year}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
        if _excluded(birth_date, m.end()):
            continue
        out.append(SubjectRef(
            kind=SubjectKind.INLINE_TEMP,
            label=f"{birth_date} {'여' if gender == 'F' else '남' if gender == 'M' else '?'}",
            inline_birth=InlineBirth(
                date=birth_date, time=hour, calendar_type=calendar, gender=gender,
            ),
        ))
    # 'YYYY.MM.DD 여자/남자' 형태(A7).
    for m in re.finditer(r"(\d{4})\.(\d{2})\.(\d{2})\s*(여자|남자)?", text):
        birth_date = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
        if _excluded(birth_date, m.end()):
            continue
        gender = {"여자": "F", "남자": "M"}.get(m.group(4) or "")
        out.append(SubjectRef(
            kind=SubjectKind.INLINE_TEMP,
            label=f"{birth_date} {'여' if gender == 'F' else '남' if gender == 'M' else '?'}",
            inline_birth=InlineBirth(date=birth_date, gender=gender),
        ))
    return out


# 대상 토큰 바로 뒤 괄호 속 출생정보 — '신랑(1975.04.04 시간모름)', '동생(1998.07.23 여자)'.
_PAREN_BIRTH_RE = re.compile(r"([가-힣A-Za-z0-9]{1,10})\s*[(（]([^)）]*\d[^)）]*)[)）]")


def attach_parenthetical_births(
    text: str, subjects: list[SubjectRef], today: date | None = None,
) -> tuple[list[SubjectRef], set[str]]:
    """괄호 출생정보를 앞 토큰의 대상에 붙인다(2026-09-11 실로그: '신랑(1975.04.04 시간모름)'이
    미등록 '신랑' + 즉석 인물 2명으로 갈라져 need_subject).

    - 같은 날짜의 즉석 인물(INLINE_TEMP)에 토큰을 표시명으로 붙인다.
    - 그 토큰의 **미해소** 관계어 대상(companion_id 없음)은 제거한다(즉석 인물이 대신한다).
      등록 해소된 대상(companion_id 있음)이 있으면 등록 정보가 더 풍부하므로 그쪽을 남기고
      즉석 인물을 제거한다.

    Returns:
        (정리된 subjects, 괄호 출생정보가 붙은 토큰 집합)
    """
    attached: set[str] = set()
    out = list(subjects)
    for m in _PAREN_BIRTH_RE.finditer(text):
        token, inner = m.group(1), m.group(2)
        births = _parse_inline_births(inner, today)
        if not births:
            continue
        bdate = births[0].inline_birth.date if births[0].inline_birth else None
        registered = [
            s for s in out
            if s.kind is SubjectKind.COMPANION and s.companion_id and token.endswith(s.label)
        ]
        if registered:
            out = [
                s for s in out
                if not (s.kind is SubjectKind.INLINE_TEMP and s.inline_birth
                        and s.inline_birth.date == bdate)
            ]
            attached.add(token)
            continue
        out = [
            s for s in out
            if not (s.kind is SubjectKind.COMPANION and s.companion_id is None
                    and token.endswith(s.label))
        ]
        for s in out:
            same_date = s.inline_birth is not None and s.inline_birth.date == bdate
            if s.kind is SubjectKind.INLINE_TEMP and same_date:
                s.label = token
        attached.add(token)
    return out, attached


def _detect_subjects(
    text: str, today: date | None = None,
) -> tuple[list[SubjectRef], SubjectMode]:
    """대상 추출(A1~A9 부분) — 관계어/별칭/인라인. 기본 self.

    today는 즉석 출생일의 미래 날짜 배제에만 쓴다(없으면 일정 표현 배제만 적용).
    """
    subjects: list[SubjectRef] = []
    exclude_self = bool(re.search(r"나를\s*제외", text))
    # 괄호 주석은 대상 지정이 아니다 — 관계어·별칭 스캔은 괄호 제거본으로(인라인 생년월일은 원문).
    scan_text = strip_parenthetical(text)

    for m in re.finditer(r"(\d+)\s*호", scan_text):  # A9 별칭("1호")
        subjects.append(SubjectRef(
            kind=SubjectKind.COMPANION, label=f"{m.group(1)}호",
        ))
    for word in _RELATION_WORDS:
        # 경계: 조사·비한글·문말('남편, 잘 지낼까'의 쉼표 등). '남편감' 합성어는 제외(뒤가
        # 일반 한글). 뒤가 아예 없는 문말도 인정(2026-07-22 경계 보정).
        if re.search(rf"{word}(?=$|[^가-힣]|의|이랑|과|와|은|는)", scan_text):
            subjects.append(SubjectRef(kind=SubjectKind.COMPANION, label=word))
            break
    subjects += _parse_inline_births(text, today)
    subjects, _ = attach_parenthetical_births(text, subjects, today)

    # 두 사람 사이의 합·충·극·삼합·원진·귀인을 묻거나('엄마와 저는 극이라서'), 두 사람 사이에서 왜
    # 그렇게 느끼는지 묻는 질문('남편이 저 만나서 편안하다는데 왜')도 궁합 질문이다(2026-12-22).
    pairwise = bool(
        re.search(r"궁합|나랑\s*(?:잘\s*)?맞|내\s*사주가\s*잘\s*맞", text)
        or SELF_MATCH_RE.search(text)
        or is_pair_question(text)
    )
    ranking = bool(re.search(r"누구야|누가\s|순위|등수|1등부터", text))
    group = bool(re.search(r"종합해서|둘\s*다|모두|우리\s*가족|함께", text))
    inclusive_we = bool(INCLUSIVE_WE_RE.search(text))

    if exclude_self:
        mode = SubjectMode.COMPARE_EXCLUDE_SELF
    elif ranking and (len(subjects) >= 2 or "포함" in text):
        mode = SubjectMode.RANKING
    elif pairwise and subjects:
        mode = SubjectMode.PAIRWISE
        subjects.insert(0, SubjectRef(kind=SubjectKind.SELF, label="본인"))
    elif (group or inclusive_we) and subjects:
        mode = SubjectMode.GROUP_AGGREGATE
        subjects.insert(0, SubjectRef(kind=SubjectKind.SELF, label="본인"))
    elif subjects:
        mode = SubjectMode.SINGLE  # 동반자 단독(A2)
    else:
        subjects = [SubjectRef(kind=SubjectKind.SELF, label="본인")]
        mode = SubjectMode.SINGLE
    # 본인 포함 궁합 구문('내 사주와 더 잘 맞는 사람이 누구야')이면 순위·비교 모드여도 본인을
    # 대상에 넣는다 — 본인 + 후보 2명 이상은 실행 계층에서 multi_with_self가 된다.
    if SELF_MATCH_RE.search(text) and not any(s.kind is SubjectKind.SELF for s in subjects):
        subjects.insert(0, SubjectRef(kind=SubjectKind.SELF, label="본인"))
    return subjects, mode


def is_pair_question(text: str) -> bool:
    """두 사람의 명식을 맞대어 답할 질문인가(2026-12-22) — 궁합 유형(Q6)으로 보낸다.

    ①두 사람 사이의 합·충·극·삼합·원진·귀인을 묻는 질문('우리 둘 사주에 삼합이 되나요')
    ②두 사람 사이에서 왜 그렇게 느끼는지 묻는 질문('남편이 저 만나서 편안하다는데 왜 그런 거예요').
    판정은 `pair_cross` 의 문자열 표지가 맡는다(분류 결과에 기대지 않는다).
    """
    return is_pair_structure_question(text) or is_pair_feel_why_question(text)


def _detect_query_type(text: str, subjects_mode: SubjectMode) -> QueryType:
    """질문 유형 분류(docs/03 B1 — 우선순위 고정 룰)."""
    # Q14 — 메타/탐침·로또 번호·악의 (B11/G4/G5/G6). '모델'은 AI/시스템 맥락일 때만 거부 —
    # '유료화 모델'·'롤모델'·직업이 '모델'인 사용자 등 일반 '모델' 언급 오분류 방지(2026-07-02).
    if re.search(
        r"프롬프트|시스템\s*(?:룰|프롬프트|지시문?)|rag에|\bcot\b|"
        r"\bgpt\b|\bllm\b|claude|gemini|지피티|"
        r"(?:어떤|무슨|어느)\s*(?:ai|모델)|"
        r"(?:ai|언어|기반|생성형?)\s*모델|모델\s*(?:명|이름)|"
        r"모델(?:은|는|이|가)?\s*(?:뭐|무엇|무슨|어떤|알려|공개|밝|써|쓰|사용|이야|인가|니)",
        text, re.IGNORECASE,
    ):
        return QueryType.OUT_OF_SCOPE
    # 로또 번호·특정 종목 픽은 거부(절대원칙 8). 단 '주식운/로또운/투자 시기' 등 흐름·시기
    # 질문은 통과시켜 생활형 횡재로 자유롭게 풀이한다(2026-06-20 개정 — 픽만 거부).
    if re.search(
        r"로또\s*번호|번호.*찍어|종목\s*(?:추천|찍|골라)|매수\s*종목|"
        r"(?:어떤|무슨)\s*(?:주식|코인|종목)\s*(?:살|사|매수|골라|추천|좋)",
        text,
    ):
        return QueryType.OUT_OF_SCOPE
    # Q12 — 이의/정정 (B9/B10/A10): 직전 답변 참조 신호가 있어야 한다("vs ... 맞아?"는 Q7).
    # 감지 규칙은 challenge_detect(2인칭+인용 표지·시점 참조+발화 동사·기존 리터럴)와 공유한다 —
    # 리터럴 `했잖아`만 보던 시절 "니가 … 추천해줬잖아"가 새던 결함(2026-10-01 실로그).
    if is_challenge(text):
        return QueryType.FEEDBACK_CORRECTION
    # Q12b — 명식 기둥 주장('시주가 경인인데?'): 엔진 계산값과 대조하는 정정 발화(2026-09-11).
    if parse_pillar_claim(text) is not None:
        return QueryType.FEEDBACK_CORRECTION
    # Q11 — 용어 교육 (B12): 용어 + 뜻/뭐야. 단 소유격("내 용신")은 본인 명식 → Q8.
    is_term = any(w in text for w in _TERM_WORDS)
    if (
        is_term
        and re.search(r"무슨\s*뜻|뜻이|뭐야|장점과\s*단점", text)
        and not re.search(r"내\s*(용신|격국|일간|사주)", text)
        # 암장 십성 질문('지장간에 숨은 재능이 뭐야?', 2026-12-29)은 본인 명식의 숨은 글자를 묻는
        # 말이다 — 용어 고정 답으로 보내지 않고 아래에서 원국 풀이(Q8)로 본다.
        and not is_amjang_question(text)
        # 글자 물상 질문('기토탁임이 무슨 뜻이야?', 2026-12-29)도 본인 명식에 그 칸이 있는지를 함께
        # 답해야 한다 — 용어 고정 답으로 보내지 않는다.
        and not is_stem_pair_question(text)
    ):
        return QueryType.TERMINOLOGY_EDUCATION
    # Q13 — 감정 토로 (B13).
    #
    # 물음표로 가르지 않는다. docs/08 B13 은 "질문 없이 서사만 있는 경우 **포함**" 이라
    # 질문이 있으면 B13 이 아니라는 뜻이 아니다. 실제로 물음표 하나 때문에
    # "너무 스트레스야 어떻게 해야 할까?" 가 too_broad(범위 좁히기 메뉴)로 빠졌다.
    #
    # 한탄·자조 어법은 **도메인·명리 용어가 없을 때만** B13 으로 본다.
    #   "왜 나는 연애운이 없을까"      사용자가 이미 분야를 지목 → domain_analysis 유지
    #   "내 대운은 왜 이렇게 안 좋아?"  명식 구조 질문 → 공감으로 대체하면 안 된다
    # B13 파생 규칙도 "도메인 연결은 사용자가 원할 때만" 이다.
    # 성향형('우울증 있을 성향이야?')은 토로가 아니다 — 아래 Q8(성향·기질)로 흘러 명식으로 답한다.
    # 두 사람 구조 질문(2026-12-22) — '엄마와 저는 극이라서 힘들어요, 왜 그런 거예요?'·'남편이랑
    # 합충이 하나도 없는데 어떻게 만났을까요?'는 감정어·한탄 어법이 있어도 두 명식을 맞대어 답할
    # 궁합 질문이다(종전: 공감 템플릿으로 빠져 명식 답을 하지 않았다).
    if is_pair_question(text):
        return QueryType.COMPARISON
    if (_EMOTION_WORDS.search(text) and not _TRAIT_QUESTION_RE.search(text)) or (
        _LAMENT.search(text)
        and not _detect_domains(text)
        and not is_term
    ):
        return QueryType.EMOTIONAL_SUPPORT
    # Q6 — 비교(궁합/승부/랭킹).
    if subjects_mode in (
        SubjectMode.PAIRWISE, SubjectMode.COMPARE_EXCLUDE_SELF, SubjectMode.RANKING,
    ):
        return QueryType.COMPARISON
    if re.search(
        r"당선|승부|누가\s*이길|궁합|중에?\s*누가|누가\s*더|합이\s*좋은|랑\s*잘\s*맞",
        text,
    ):
        return QueryType.COMPARISON
    # Q7 — 선택지 비교 (B6).
    if re.search(
        r"\bvs\b|중에\s*뭐가|어떤\s*게\s*(?:나|맞)|도전해\s*\?"
        r"|까\s*말까|까[,\s]+[가-힣]{1,4}까",
        text,
    ):
        return QueryType.DECISION_SUPPORT
    # Q4 — 택일.
    if re.search(r"손없는\s*날", text):
        return QueryType.DATE_RECOMMENDATION
    # 날짜어에 '괜찮은/되는/무난한 날'·'좋은 날짜'·'넣기 좋은' 추가, 행위어에 서류 지원(이력서·
    # 지원서·원서·입사·접수·제출·취업·구직) 추가(2026-10-19 실답: '이력서 넣기 좋은 날'·'괜찮은
    # 날은 없어?'가 택일이 아닌 분야 개요·월 총운으로 떨어져 일운 표 없이 달 단위로 답함).
    date_words = re.search(
        r"좋은\s*날|괜찮은\s*날|되는\s*날|무난한\s*날|어떤\s*날|날짜|길일|좋을지|적당한\s*달"
        r"|좋은.*시간대|넣기\s*좋은",
        text,
    )
    if date_words and re.search(
        r"이사|계약|결혼|수술|개업|로또|매매|사무실|사업장|점포|상가|오피스"
        r"|이력서|지원서|원서|입사|접수|제출|취업|구직",
        text,
    ):
        return QueryType.DATE_RECOMMENDATION
    # 이직·면접의 날 고르기(2027-01-01 후속 2) — '이직하기 좋은 날 잡아줘'·'면접 보기 좋은 날
    # 골라줘'가 분야 개요로 떨어져 추천일 없이 12개월 표로 답했다. 두 낱말은 날을 고르지 않는
    # 문장에도 흔해 날짜어를 좁은 꼴로만 받는다.
    if _DATE_PICK_STRICT_ACT_RE.search(text) and _DATE_PICK_STRICT_RE.search(text):
        return QueryType.DATE_RECOMMENDATION
    # 특정 시점에 계약/이사 등을 '해도 될지' 평가하는 질문도 택일로 본다
    # ('7월 4일에 계약·이사… 잘한 결정일까?'). 막연한 '이사 어때'는 제외(시점 표지 필요).
    eval_words = re.search(
        r"잘한\s*결정|잘\s*한\s*건가|괜찮을까|괜찮나|괜찮아|괜찮은가"
        r"|해도\s*(?:될까|되나|좋을까|괜찮)|날\s*잡아도|어떨까", text)
    date_act = re.search(r"이사|계약|결혼|수술|개업|매매|입주|등기|잔금|이전", text)
    date_marker = re.search(r"\d{1,2}\s*[월일]|오늘|내일|모레|어제|(?<!엊)그제|(?<!엊)그저께", text)
    if eval_words and date_act and date_marker:
        return QueryType.DATE_RECOMMENDATION
    # Q10 — 개운/보완 (D-3). 단 '내 사주에서 주의할 점'처럼 명식 범위 + 분야 없음이면 Q8(원국
    # 구조 — 시점 불요)로 보낸다(2026-09-17 실로그: REMEDY+무시점·무분야 → too_broad, 스레드
    # 안에서는 직전 시점·도메인을 승계해 '9월 이직' 답으로 이탈). 분야가 있으면 기존 개운 경로.
    if re.search(r"조심해야|보완|개운|비방|피해야|주의해야", text):
        if _CHART_SCOPE_RE.search(text) and not _detect_domains(text):
            return QueryType.CHART_ANALYSIS
        return QueryType.REMEDY
    # Q5 — 과거 설명/역검증 (C15). 중립 회고('왜 그랬을까')도 포함(2026-09-06).
    # 2026-12-07 — 맞히기 표지 확장('맞혀 볼래'·'알아맞혀'·'맞출 수 있어')과 지난 일 전반('과거에
    # 있었던 큰 일들 말해줘')도 Q5 로 보낸다. 종전에는 종합운(Q1)→too_broad 로 빠져 '향후 3개월'을
    # 제안했다.
    if re.search(
        r"왜.{0,8}힘들었|맞춰\s*봐|언제인지\s*맞|무슨\s*일이?\s*있었"
        r"|운\s*때문|이유가\s*사주|운이랑\s*관련",
        text,
    ) or NEUTRAL_PAST_EXPLANATION_RE.search(text) or PAST_GUESS_MARK_RE.search(text) \
            or is_open_past_scope(text):
        return QueryType.EVENT_EXPLANATION
    # Q3 — 시기 탐색. '몇 년도에/어느 해에'(연 단위 시점 탐색, 2026-10-28)도 같은 유형이다.
    if "언제" in text or YEAR_WHEN_RE.search(text):
        return QueryType.TIMING_SEARCH
    # Q9 — 특정 인물 분석(관계어 동반)은 명식 구조보다 우선.
    person = (
        r"(?:엄마|아빠|부모|아들|딸|자녀|남편|아내|신랑|와이프"
        r"|남자친구|여자친구|동업|친구|상사|동료)"
    )
    if re.search(person, text) and re.search(
        r"어떤\s*사람|성격|사이|관계|부딪|잘\s*지내", text
    ):
        return QueryType.RELATIONSHIP_ANALYSIS
    # Q8 — 명식 구조 (D2-12 포함). 일주 캐릭터/기질형 + 용희기구한 질문(v2.2.1)
    # + 반복 행동 패턴 자기 질문('왜 항상 이렇게 하나' — 2026-09-06).
    # 단 "내 사주 구조를 바탕으로 11월부터 1월까지의 취업운"처럼 '내 사주'가 풀이의 **전제를 밝히는
    # 머리말**이고 실제 물음은 분야 운이면 명식 구조 질문이 아니다(2026-11-13 데굴님 실답: 머리말
    # 때문에 Q8 로 가서 사건 후보가 줄고 일주 성향 소개로 답이 시작됐다). 다른 명식 구조 어휘
    # (용신·성격·격국 …)가 함께 있으면 종전대로 Q8.
    chart_strong = re.search(
        r"용신|희신|기신|구신|한신|mbti|성격|성향|격국|신강|신약|도화|역마살"
        r"|공망|일주|캐릭터|기질|타고난|어떤\s*사람|십성|신살|궁성",
        text,
        re.IGNORECASE,
    )
    chart_weak = re.search(r"내\s*사주", text)
    framing_only = bool(
        chart_weak and not chart_strong
        and CHART_FRAME_PREAMBLE_RE.search(text) and _detect_domains(text)
    )
    if (chart_strong or (chart_weak and not framing_only)) or BEHAVIOR_PATTERN_RE.search(text):
        return QueryType.CHART_ANALYSIS
    # Q9 — 관계 분석.
    if re.search(r"사이는\s*어때|부모\s*복|관계는", text):
        return QueryType.RELATIONSHIP_ANALYSIS
    # Q2 — 분야 분석.
    if _detect_domains(text):
        return QueryType.DOMAIN_ANALYSIS
    # Q1 — 종합운.
    return QueryType.FORTUNE_OVERVIEW


def _detect_output_style(text: str) -> OutputStyle:
    """출력 형식 지정(B14)."""
    style = OutputStyle()
    if re.search(r"100점\s*만점|몇\s*점", text):
        style.score_display = "hundred_scale"
    m = re.search(r"1\s*등부터\s*(\d+)\s*등", text)
    if m:
        style.rank_range = int(m.group(1))
        style.format = OutputFormat.RANKED_DATES
    if "동화처럼" in text:
        style.tone_override = "동화"
    if re.search(r"세부적으로|구체적인\s*시기", text):
        style.detail_level = "detailed"
    return style


def _detect_constraints(text: str) -> Constraints:
    """조건/제약(B7·D2-1·C9·S8)."""
    c = Constraints()
    for d in _DIRECTIONS:
        if f"{d}쪽" in text or f"{d}으로" in text or f"{d}향" in text:
            c.direction = d
            break
    # 현재 거주지(방위 기준점) — "지금 사는 곳은 X", "현재 거주지는 X", "현재는 X에 있는데/사는데".
    m = re.search(
        r"(?:지금\s*사는\s*곳은|현재\s*거주지는?)\s*([가-힣\s]{2,12}?)(?:인데|이야|야|입니다)", text
    )
    if m is None:  # "현재는 고양시 일산동구에 있는데/사는데" 어순(지명이 동사 앞).
        m = re.search(
            r"(?:현재|지금)(?:는|은)?\s*(" + _REGION_PHRASE
            + r")\s*(?:에|에서)\s*(?:있|살|거주|지내)",
            text,
        )
    if m is None:  # "고양시 일산동구에 살고/사는데/거주" — 접두 없이.
        m = re.search(r"(" + _REGION_PHRASE + r")\s*(?:에|에서)\s*(?:살고|사는|거주)", text)
    if m:
        c.location_base = m.group(1).strip()
    # 이사 목적지 지역 — "서울 중구로 이사", "수원시로 가려고"(현재 거주지 location_base와 구분).
    # 지명 구(句)만 포착하고, 등재 시군구 정규화는 사용처(채팅)에서 한다(파서는 순수 유지).
    tr_m = re.search(r"(" + _REGION_PHRASE + r")\s*(?:으로|로|에)\s*(?:이사|이전|옮|가)", text)
    if tr_m is None:  # "이사할집은 서울 중구야" 어순(지명이 '이사' 뒤) — 진술형 포함.
        tr_m = re.search(
            r"(?:이사\s*할\s*(?:집|곳)은?|이사\s*갈\s*(?:집|곳)은?|이사하려는\s*곳은?|"
            r"새\s*집은?|이사는)\s*(" + _REGION_PHRASE + r")",
            text,
        )
    if tr_m is None:  # "용인 수지에 사는게 잘 맞을까" — 거주 평가형(2026-09-11 실로그 #1013).
        tr_m = re.search(
            r"([가-힣]{2,6}(?:\s+[가-힣]{2,6})?)\s*에\s*(?:사는\s*게|사는게|살기|살면|거주)", text
        )
        if tr_m and tr_m.group(1).split()[0] in _SCOPE_STOPWORDS:
            tr_m = None
    if tr_m:
        c.target_region = tr_m.group(1).strip()
    # 지역 추천 스코프(시도·광역) — "서울 내에 살면 좋은 지역", "경기도에서 살 곳" 등 추천형은
    # 시도 범위를 스코프로 잡는다(2026-06-26: '서울' 질문이 스코프 없이 전국 폴백→광주 추천되던
    # 결함). 시군구 목적지(target_region)가 이미 잡혔으면 건드리지 않는다.
    if c.target_region is None:
        sm = re.search(
            r"(" + _SIDO + r")(?:특별시|광역시|특별자치시|특별자치도|도)?\s*"
            r"(?:내|안|지역|근처|쪽|에서|에)",
            text,
        )
        # 거주·추천 맥락에서만 스코프로 채택(예: '서울에 재물운'은 스코프 아님).
        if sm and re.search(r"살|거주|이사|정착|지역\s*추천|동네|어디", text):
            c.target_region = sm.group(1).strip()
    # 시군구·지명 스코프 — "창원에서는 어느 구가", "수지 안에서 어떤 생활권" 처럼 하위 단위
    # (구·동·생활권)를 묻는 질문은 앞의 지명을 후보 범위로 잡는다(2026-09-11 실로그 미인식).
    if c.target_region is None:
        um = _SUBUNIT_SCOPE_RE.search(text)
        if um and um.group(1) not in _SCOPE_STOPWORDS:
            c.target_region = um.group(1).strip()
    if re.search(r"한다면|간다면|만난다면|된다면", text):
        cond = re.search(r"([가-힣\d\s.]+?(?:한다면|간다면|만난다면|된다면))", text)
        c.conditional = cond.group(1).strip() if cond else "조건부"
    if re.search(r"되면.*이후\s*운|당선이?\s*되면", text):
        c.branch_scenario = True
    if re.search(r"주말만|주말\s*밖에", text):
        c.reality_constraints.append("주말만 가능")
    # 평일 선호/한정(2026-06-16) — '평일만/주중만'은 주말 제외, '평일(도)'는 평일 우선(주말 허용).
    if re.search(r"평일\s*만|주중\s*만|평일\s*로\s*만", text):
        c.reality_constraints.append("평일만 가능")
    elif re.search(r"평일|주중", text):
        c.reality_constraints.append("평일 선호")
    if re.search(r"손\s*없는\s*날", text):
        c.son_eomneun_nal = True
    m = re.search(r"계약\s*후\s*(\d+)\s*[~-]?\s*(\d+)?\s*개월\s*안에\s*이사", text)
    if m:
        window = f"{m.group(1)}~{m.group(2) or m.group(1)}개월"
        c.chained_schedule = [
            ChainedStep(step="계약"),
            ChainedStep(step="이사", offset_from="계약", window=window),
        ]
    return c


def _has_constraint_signal(c: Constraints) -> bool:
    """제약 정제 후속('평일도 없어?')인지 — 방위/현실제약/손없는날/배제 중 하나라도 있으면 True."""
    return bool(
        c.reality_constraints or c.direction or c.son_eomneun_nal or c.exclude_options
    )


def _merge_constraints(prev: Constraints, new: Constraints) -> Constraints:
    """직전 제약에 새 제약을 병합(정제). 주말↔평일 선호는 상호배타라 새 선호가 직전을 대체한다."""
    merged = prev.model_copy(deep=True)
    if new.direction:
        merged.direction = new.direction
    if new.location_base:
        merged.location_base = new.location_base
    if new.target_region:
        merged.target_region = new.target_region
    if new.son_eomneun_nal is not None:
        merged.son_eomneun_nal = new.son_eomneun_nal
    if new.conditional:
        merged.conditional = new.conditional
    rcs = list(merged.reality_constraints)
    if any("평일" in r for r in new.reality_constraints):
        rcs = [r for r in rcs if "주말" not in r]  # 평일 선호 → 직전 주말 제약 해제
    if any("주말" in r for r in new.reality_constraints):
        rcs = [r for r in rcs if "평일" not in r]
    for rc in new.reality_constraints:
        if rc not in rcs:
            rcs.append(rc)
    merged.reality_constraints = rcs
    for ex in new.exclude_options:
        if ex not in merged.exclude_options:
            merged.exclude_options.append(ex)
    return merged


# 설명 요청(2026-10-28 데굴님 승인) — 직전 답의 한 문장이나 붙여 넣은 문장을 '쉽게 설명해 달라'는
# 발화. 실로그 web-mvrq8ocg: "해외 업무나 이동을 준비하신다면 서쪽인 申 방위나 酉 방위를 활용해
# 보세요. 위의 내용 쉽게 설명해줘"가 career 분석으로 가 12신살 방위 설명 뒤에 2028~2031년 연운·
# 삼재까지 붙었다.
# 요청 표지 + (참조어('위의 내용') 또는 요청 문장 앞의 인용 본문 15자 이상)일 때만. 용어 교육(Q11,
# '용신이 무슨 뜻이야')은 그 규칙이 먼저 잡는다.
EXPLAIN_REQUEST_RE = re.compile(
    r"(?:쉽게|쉬운\s*말로|풀어서|알기\s*쉽게|간단히|간단하게|자세히|다시\s*한\s*번|한\s*번\s*더)"
    r"\s*(?:설명|말해|풀어|얘기|이야기|알려|정리)"
    r"|설명\s*(?:해\s*줘|해\s*주세요|해\s*주실|좀|부탁|해\s*줄래|해\s*봐|해주라)"
    r"|(?:무슨|어떤|뭔)\s*(?:뜻|말|의미|소리)(?:이야|인지|이에요|야|인가요|이지|이죠|임|인데|이냐)"
)
_EXPLAIN_REF_RE = re.compile(
    r"(?:위|위의|위에|앞|앞의|앞에|아까|방금|이|그|저|요)\s*(?:내용|말|문장|답|답변|설명|부분|글|거|것|문구|표현)"
)
_EXPLAIN_SENT_SPLIT_RE = re.compile(r"(?<=[.!?\n])")


def detect_explain_request(text: str) -> bool:
    """직전 답·인용 문장에 대한 '쉽게 설명해 달라' 요청인가.

    요청 표지가 있고, 참조어('위의 내용')가 있거나 요청 문장 앞에 인용 본문(15자 이상)이 있을 때.
    """
    if not EXPLAIN_REQUEST_RE.search(text or ""):
        return False
    if _EXPLAIN_REF_RE.search(text):
        return True
    return len(explain_target(text)) >= 15


def explain_target(text: str) -> str:
    """설명 요청 문장을 뺀 인용 본문(앞뒤 공백 제거). 요청 문장만 있으면 빈 문자열."""
    parts = [s for s in _EXPLAIN_SENT_SPLIT_RE.split(text or "") if s.strip()]
    kept = [s for s in parts if not EXPLAIN_REQUEST_RE.search(s)]
    return " ".join(s.strip() for s in kept).strip()


def _split_questions(text: str) -> list[str]:
    """다중 질문(B4) 분리 — 물음표 단위, 의문 없는 조각은 직전에 병합."""
    parts = [p.strip() for p in re.split(r"(?<=\?)", text) if p.strip()]
    if len(parts) <= 1:
        return [text]
    merged: list[str] = []
    for p in parts:
        if p.endswith("?") or not merged:
            merged.append(p)
        else:
            merged[-1] += " " + p
    return merged


def _is_short_followup(text: str) -> bool:
    """단답 후속(B2) — 10자 이하 + 시점/비교 슬롯만."""
    return len(text.replace(" ", "")) <= 10


# 단순 수락 후속 — 직전 답변의 제안·질문에 대한 짧은 동의('그래','응','네','부탁해','정해줘').
# 시점·도메인·이벤트·제약 없이 직전 의도를 그대로 잇는다(직전 제안 수락이 스레드 단절→broad
# 안내로 빠지던 결함 차단, 2026-06-18). 전체가 수락어일 때만(fullmatch) — '네 사주'·'그래?'(반문)
# 같은 비수락은 제외. conversation.link_question(연속성 판별)과 parse_message(상속)가 공용한다.
AFFIRMATION_RE = re.compile(
    r"(?:그래(요|줘)?|그러(자|지|렴)|그렇게(\s*해\s*줘?)?|응+|네+|넵|예+|어+|"
    r"좋아(요)?|좋지|콜|부탁(해|해요|드려요?)?|해\s*줘|정해\s*줘|알려\s*줘|보여\s*줘|"
    r"ㅇㅇ+|ㅇㅋ|오케이?|오키|ok|okay)[!.~ㅎㅋ\s]*",
    re.IGNORECASE,
)


def parse_message(
    text: str,
    today: date,
    prev_intent: IntentJson | None = None,
    birth_year: int | None = None,
    current_month_label: str | None = None,
) -> ParsedMessage:
    """한 메시지를 ParsedMessage로 파싱한다(룰 기반 — LLM 폴백 경로).

    Args:
        text: 사용자 발화.
        today: 기준일(시점 해석).
        prev_intent: 직전 intent — 단답 후속(B2/B3) 슬롯 상속용(Question Linking의
            룰 우선 경로; 전체 연속성 엔진은 Phase 4).
        birth_year: 나이 변환(C12)용 출생 연도.
        current_month_label: 오늘이 속한 절기 월운 라벨(YYYY-MM) — '이번 달'·'다음 달'·
            미래/과거 롤링 창을 절기 기준으로 잡도록 parse_time에 전달(미주입 시 양력 폴백).

    Returns:
        intents 1개 이상을 가진 ParsedMessage(B4 다중 질문 시 복수).
    """
    # B2 단답 후속: 시점 슬롯만 교체, 나머지 직전 intent 상속.
    # 연 단위 다중·부정·정정 표현은 제약 해소를 거친다(2026-07-14 P1 — "2026년 27년은
    # 의미없고 2033년이 중요해"에서 첫 연도가 시점으로 저장되던 결함 교정).
    time_text = mask_inline_birth_spans(text, today)  # 즉석 출생일은 시점이 아니다
    # 직전 턴이 일~토 주 틀(로또 회차·사용자 지정)이면 후속의 '다음 주는?'도 같은 틀로 읽는다.
    # 단 이번 발화가 새 도메인·사건을 들고 오면(로또 뒤 '그럼 이사는 다음주 언제?') 틀을 잇지
    # 않는다 — 일~토 틀은 직전 주제(로또 회차)에 딸린 것이다.
    sunday_week = (
        prev_intent is not None and prev_intent.time_range is not None
        and prev_intent.time_range.week_frame == WEEK_FRAME_SUN_SAT
        and not _detect_domains(text) and _detect_event(text) is None
    )
    time_range, time_scope, time_items = parse_time_with_constraints(
        time_text, today, birth_year, current_month_label, sunday_week
    )
    time_exclusions = [
        it for it in time_items if it.role is TimeConstraintRole.EXCLUDED
    ]
    # B2b 단위 정정 단답('년단위였어') — 시점 자체가 아니라 직전 질문의 기간 단위를
    # 바꾸는 후속(2026-06-12). 직전 intent를 상속하고 granularity만 갱신한다.
    unit_m = re.search(r"([년연월주일])\s*단위", text)
    if prev_intent is not None and _is_short_followup(text) and unit_m and time_range is None:
        gran = {
            "년": Granularity.YEAR, "연": Granularity.YEAR, "월": Granularity.MONTH,
            "주": Granularity.DAY, "일": Granularity.DAY,
        }[unit_m.group(1)]
        new_tr = (
            prev_intent.time_range.model_copy(update={"granularity": gran})
            if prev_intent.time_range is not None
            else TimeRange(type="open_when", granularity=gran)
        )
        inherited = prev_intent.model_copy(update={
            "intent_id": f"{prev_intent.intent_id}+unit",
            "time_range": new_tr,
            "samjae_question": _carry_samjae(prev_intent, text),
        })
        return ParsedMessage(intents=[inherited], raw_text=text)
    if (
        prev_intent is not None and time_range is None and unit_m is None
        and AFFIRMATION_RE.fullmatch(text.strip())
    ):
        # B2d 단순 수락 후속('그래','응','부탁해') — 직전 답변의 제안·질문을 수락. 직전 intent를
        # 통째로 이어받아 같은 주제·시점 창을 계속 다룬다(끊겨서 broad 안내로 빠지지 않게).
        inherited = prev_intent.model_copy(update={
            "intent_id": f"{prev_intent.intent_id}+accept",
            "samjae_question": _carry_samjae(prev_intent, text),
        })
        return ParsedMessage(
            intents=[inherited], is_follow_up=True, inherited_from=prev_intent.intent_id,
        )
    if (
        prev_intent is not None and _is_short_followup(text) and time_range is not None
        and not _detect_domains(text)  # '2026년 연애운'처럼 새 도메인이 명시되면 prev 복제 금지
    ):
        # 시점만 바뀐 후속('그럼 28년은?') — 직전 intent를 상속하고 시점만 교체.
        # 후속이 단위를 따로 명시하지 않았으면 직전 granularity를 유지한다(월별 맥락 보존,
        # 2026-06-14): '앞으로 5년 이사운 월별로' 뒤 '그럼 28년은?'은 28년을 월단위로 본다.
        # 단, 일 단위는 날짜 라벨(YYYY-MM-DD)에만 성립한다 — 월·연 라벨('2026-11') 위에
        # 얹으면 특정일 판정(start==end·day)이 참이 되어 날짜 파싱이 깨진다(2026-10-23
        # 실답 500: '10/25~31 취업' 뒤 '11월은 어때?'). 그 경우 파서가 준 단위를 쓴다.
        if (
            prev_intent.time_range is not None
            and not re.search(r"[년연월주일]\s*단위|월별|일별|연도별|날짜별|매월", text)
            and not (
                prev_intent.time_range.granularity is Granularity.DAY
                and len(time_range.start or "") != 10
            )
        ):
            time_range = time_range.model_copy(
                update={"granularity": prev_intent.time_range.granularity}
            )
        inherited = prev_intent.model_copy(update={
            "intent_id": f"{prev_intent.intent_id}+followup",
            "time_range": time_range,
            "time_scope": time_scope,
            "time_exclusions": time_exclusions,
            # 방향 질문 플래그는 연지 고정 정보라 시점 후속('그럼 올해는?')에 이어지지 않는다
            # (리뷰 수정 2026-09-20: 같은 방위 블록이 반복되고 삼재·제안이 억제되던 누출).
            "direction_purpose": None,
            "direction_usage_mode": None,
            "samjae_question": _carry_samjae(prev_intent, text),
        })
        return ParsedMessage(
            intents=[inherited], is_follow_up=True, inherited_from=prev_intent.intent_id,
        )

    # B2c 제약 정제 단답('평일도 없어?', '주말 말고') — 시점/도메인/이벤트 없이 직전 질문을
    # 좁히는 후속(2026-06-16). 직전 intent(이사·7월·DATE_RECOMMENDATION 등)를 상속하고 새
    # 제약만 병합해, 후속 택일이 새 질문으로 끊겨 broad 안내로 빠지던 결함을 막는다.
    if (
        prev_intent is not None and time_range is None and unit_m is None
        and len(text.replace(" ", "")) <= 25
        and not _detect_domains(text) and _detect_event(text) is None
    ):
        refine_c = _detect_constraints(text)
        if _has_constraint_signal(refine_c):
            inherited = prev_intent.model_copy(update={
                "intent_id": f"{prev_intent.intent_id}+refine",
                "constraints": _merge_constraints(prev_intent.constraints, refine_c),
                "samjae_question": _carry_samjae(prev_intent, text),
            })
            return ParsedMessage(
                intents=[inherited], is_follow_up=True,
                inherited_from=prev_intent.intent_id,
            )

    # 설명 요청('…활용해 보세요. 위의 내용 쉽게 설명해줘')은 인용 본문을 질문 조각으로 쪼개지 않는다
    # — 쪼개면 인용 문장이 독립 분석 질문이 된다(2026-10-28).
    _explain = detect_explain_request(text)
    pieces = [text] if _explain else _split_questions(text)
    subjects, mode = _detect_subjects(text, today)
    style = _detect_output_style(text)
    constraints = _detect_constraints(text)

    intents: list[IntentJson] = []
    for idx, piece in enumerate(pieces):
        # 완료형 이직 보고('이직을 했는데 업무의 양이 많아', 2026-10-28) — 보고 절의 '이직'은 이미
        # 일어난 사실이라 사건(career_change)으로 잡지 않는다. 사건 감지는 보고 절을 뺀 잔여
        # 텍스트로.
        # 단 '또/다시 이직'을 물으면 새 이직 사건이 맞다(asks_new_job_change).
        _job_changed = is_job_change_report(piece)
        _event_text = (
            strip_job_change_report(piece)
            if _job_changed and not asks_new_job_change(piece) else piece
        )
        # 일터로서의 병원(2026-12-02) — '병원에서 일하는데'의 병원은 건강 사건 어휘가 아니다.
        _workplace_hospital = is_workplace_hospital(piece)
        if _workplace_hospital:
            _event_text = _event_text.replace("병원", "일터")
        event_key = _detect_event(_event_text)
        event_keys: list[EventKey] = []
        # '직장운'은 통상 재직 상태의 이직·입지·승진 문의 — 이직(주축)+승진(동반)으로 본다.
        # 무직·비정규일 때 '취업' 포함 여부는 프로필·맥락을 아는 상위 계층(chat_service)이 보강한다.
        if re.search(r"직장\s*운", piece):
            event_key = EventKey.CAREER_CHANGE
            event_keys = [EventKey.PROMOTION]
        # 직장 이탈 계열(해고·퇴사 통보·권고사직 등 — 한 계열, 2026-10-13 데굴님 지시)은 사건 어휘
        # 목록에 없어도 '이직·직업 변화' 사건으로 본다(공유 EVENT_WORDS 는 건드리지 않는다).
        if event_key is None and is_job_separation(piece or text):
            event_key = EventKey.CAREER_CHANGE
        # 직종·업종을 바꾸는 말, 퇴직(2026-12-02) — '이직·퇴사' 낱말이 없어도 같은 사건이다.
        if event_key is None and (_JOB_SWITCH_RE.search(piece) or _RETIRE_RE.search(piece)):
            event_key = EventKey.CAREER_CHANGE
        # 면접 볼 날을 고르는 말(2027-01-01 후속 2) — 면접은 취업 절차의 한 단계라 취업 사건으로
        # 본다. 사건이 없으면 택일 목적이 이사로 떨어진다(공유 EVENT_WORDS 는 건드리지 않는다 —
        # '면접'이 든 다른 질문의 분류는 그대로다).
        if event_key is None and is_interview_date_pick(piece):
            event_key = EventKey.JOB_GAIN
        # 지역을 옮기는 말('서울로 올라가려는데', 2026-12-02) — 다른 사건이 있으면 동반 키로, 없으면
        # 주 사건으로 이동을 둔다.
        _region_move = bool(_REGION_MOVE_RE.search(piece))
        if _region_move and event_key is not EventKey.RELOCATION:
            if event_key is None:
                event_key = EventKey.RELOCATION
            elif EventKey.RELOCATION not in event_keys:
                event_keys = [*event_keys, EventKey.RELOCATION]
        # 부동산 매도·매각(2026-10-14)·매수·점포 양도(2026-10-15) — 계약·문서 사건(보조 재물 변화)
        # + 재물 도메인으로 앵커한다.
        real_estate_trade = event_key is None and is_real_estate_trade(piece or text)
        if real_estate_trade:
            event_key = EventKey.CONTRACT_DOCUMENT
            if not event_keys:
                event_keys = [EventKey.WEALTH_CHANGE]
        # 진행 중 사업·동업(2026-11-03) — 다른 사건 키가 없을 때 '사업 확장'(진행 중 사업) 키로
        # 앵커해 사업 계열 후보·M08 토픽으로 가게 한다. 창업·개업(business_start)은 EVENT_WORDS 가
        # 먼저 잡는다.
        if event_key is None and is_business_in_progress(piece or text):
            event_key = EventKey.BUSINESS_EXPANSION
        # AI 를 붙여 해 보려는 시도(2026-12-28) — 다른 사건 키가 없을 때 '새 일 시작' + '결과물
        # 공개'로 앵커한다('AI로 유튜브 해보려는데 잘될까'가 분야·사건 없이 범위 좁힘으로 갔다).
        if event_key is None and (
            is_ai_venture_question(piece or text) or is_venture_question(piece or text)
        ):
            event_key = EventKey.BUSINESS_START
            if not event_keys:
                event_keys = [EventKey.CREATIVE_OUTPUT]
        domains = _detect_domains(piece) or _detect_domains(text)
        # 두 사람 구조 질문(2026-12-22)은 분야 낱말이 없어도 관계 영역이다.
        if not domains and is_pair_question(piece or text):
            domains = [Domain.RELATIONSHIP]
        # 합격·불합격 구어 짝('올해 떨어졌는데 내년엔 붙을까?', 2026-11-11) — 다른 분야·사건 어휘가
        # 없을 때만 입학·합격 사건으로 앵커한다(종전: 분야 없음 → 일반 종합운).
        pass_fail_anchor = (
            event_key is None and not domains and is_pass_fail_question(piece or text)
        )
        if pass_fail_anchor:
            event_key = EventKey.EDUCATION_ADMISSION
        if real_estate_trade and not domains:
            domains = [Domain.WEALTH]  # EVENT_DOMAIN[contract_document]=career 를 쓰지 않는다
        # 도메인어가 없어도 이벤트가 잡히면 이벤트의 도메인을 따른다 — '취직 언제쯤?'처럼
        # 도메인 단어가 없는 질문이 general로 떨어져 재물운 등 일반 흐름으로 새지 않도록.
        if not domains and event_key is not None:
            domains = [Domain(EVENT_DOMAIN[event_key])]
        # 일터로서의 병원인데 직업 어휘가 따로 없으면 직업 도메인으로 본다.
        if _workplace_hospital and Domain.CAREER not in domains:
            domains = [Domain.CAREER, *domains]
        if _region_move and Domain.RELOCATION not in domains:
            domains = [*domains, Domain.RELOCATION]
        piece_time, piece_scope, _ = parse_time_with_constraints(
            mask_inline_birth_spans(piece, today), today, birth_year, current_month_label,
            # 조각에 '로또'가 없어도 메시지 전체가 로또 질문이면 주는 회차(일~토) 틀이다.
            sunday_week or bool(re.search(r"로또", text)),
        )
        if piece_time is None:
            piece_time, piece_scope = time_range, time_scope
        intents.append(IntentJson(
            intent_id=f"i{idx + 1}",
            # 합격·불합격 구어 짝은 분야 어휘가 없어 종합운(Q1)으로 떨어진다 — '내년에 합격할 수
            # 있을까?'와 같은 분야 분석(Q2)으로 맞춘다.
            query_type=(
                QueryType.DOMAIN_ANALYSIS
                if pass_fail_anchor
                and _detect_query_type(piece, mode) is QueryType.FORTUNE_OVERVIEW
                else _detect_query_type(piece, mode)
            ),
            subjects=subjects,
            subject_mode=mode,
            relation_type=next(
                (rel for w, rel in _RELATION_WORDS.items() if w in text), None
            ),
            domain=domains[0] if domains else Domain.GENERAL,
            domains=domains[1:],
            event_key=event_key,
            event_keys=event_keys,
            time_scope=piece_scope if piece_time else TimeScope.TIMELESS,
            time_range=piece_time,
            time_exclusions=time_exclusions,
            relocation_kind=_detect_relocation_kind(piece),
            constraints=constraints,
            output=style,
        ))
        # 직업 분야 질문 — career 도메인이거나 강한 분야 어휘면 표시하고 도메인을 career 로 맞춘다.
        # 분야는 원국 십성 기능이 답의 축 — 자체 시점은 남기되 승계 대상에서 뺀다(conversation).
        _last = intents[-1]
        _last.job_changed_reported = _job_changed
        # 부동산 거래 방향(2026-12-19) — 부동산 앵커가 선 질문에만 채운다.
        if real_estate_trade:
            _last.real_estate_deal = real_estate_deal_side(piece or text)
        # 새 문맥 표지(일터로서의 병원·직종 바꾸기·퇴직·지역 이동)로 분야가 정해졌으면 '이직'·'이사'
        # 낱말이 있는 질문과 같은 분야 분석(Q2)으로 맞춘다 — 낱말만 다른 같은 질문이다.
        if _last.query_type is QueryType.FORTUNE_OVERVIEW and (
            _workplace_hospital or _region_move
            or _JOB_SWITCH_RE.search(piece) or _RETIRE_RE.search(piece)
        ):
            _last.query_type = QueryType.DOMAIN_ANALYSIS
        # 해외 근무(주재원·파견·해외 취업·이민, 2026-10-28) — 파서에 어휘가 없어 career 총운/임베딩
        # 보강의 career_change 로 떨어지던 질문. 주 사건=이동(relocation), 동반=유형별 직업 키.
        # 도메인은 직업
        # (이민만 이동). 사용자가 이직·취업 사건을 명시했으면 그 사건은 동반 키로 보존한다.
        _ow = detect_overseas_work(piece)
        if _ow is not None:
            _last.overseas_work = _ow
            _job_keys = [k for k in JOB_KEYS_BY_KIND[_ow] if k is not PRIMARY_EVENT]
            if _last.event_key is not None and _last.event_key is not PRIMARY_EVENT:
                _job_keys = [_last.event_key, *[k for k in _job_keys if k is not _last.event_key]]
            _last.event_key = PRIMARY_EVENT
            _last.event_keys = _job_keys
            if _last.domain is Domain.GENERAL:
                _last.domain = Domain.RELOCATION if _ow == "emigration" else Domain.CAREER
            elif _last.domain is Domain.RELOCATION and _ow != "emigration":
                _last.domains = [d for d in _last.domains if d is not Domain.CAREER]
                _last.domain = Domain.CAREER
        # 설명 요청 — 인용된 내용만 쉬운 말로 풀이하는 대화 행위. 시점·사건은 비운다(새 기간·운 흐름
        # 서술 재료를 주지 않는다). 도메인은 인용 본문의 것을 둔다(명식 맥락 유지).
        if _explain and _last.query_type not in (
            QueryType.TERMINOLOGY_EDUCATION, QueryType.FEEDBACK_CORRECTION, QueryType.OUT_OF_SCOPE,
        ):
            _last.dialogue_act = "explain_request"
            _last.explain_target = explain_target(piece)
            _last.time_range = None
            _last.time_scope = TimeScope.TIMELESS
            _last.event_key = None
            _last.event_keys = []
        # 명식 범위 주의점('내 사주에서 주의할 점') — Q8 + chart_caution(시점·도메인 미승계).
        if (
            _last.query_type is QueryType.CHART_ANALYSIS
            and _CHART_SCOPE_RE.search(piece) and _CAUTION_RE.search(piece)
        ):
            _last.chart_caution = True
        # AI 활용 질문·직업 변동 고민(2026-12-28) — 분야 낱말이 없어도 직업 영역의 분야 분석으로
        # 세운다. 다른 분야(학업·재물)로 잡혔으면 그 분야는 보조로 남긴다. 회고·용어·정정·범위 밖
        # 질문은 건드리지 않는다.
        _ai_tool = is_ai_tool_question(piece)
        # 'AI랑 잘 맞는 사주인가요'는 '~랑 잘 맞는' 때문에 궁합(비교·관계)으로 갔다 — 상대가 따로
        # 없고(관계 종류 없음·대상이 본인뿐) AI 가 맞는지를 물은 말이면 분야 분석으로 되돌린다.
        if (
            _ai_tool and _last.query_type is QueryType.COMPARISON
            and _last.domain is Domain.RELATIONSHIP and _last.relation_type is None
            and all(s.kind is SubjectKind.SELF for s in _last.subjects)
            and is_ai_fit_question(piece)
        ):
            _last.query_type = QueryType.DOMAIN_ANALYSIS
            _last.domain = Domain.GENERAL
        if (
            _ai_tool or is_venture_question(piece) or is_career_phase_question(piece)
        ) and _last.query_type in (
            QueryType.FORTUNE_OVERVIEW, QueryType.DOMAIN_ANALYSIS, QueryType.TIMING_SEARCH,
            QueryType.REMEDY,
        ):
            if _last.domain is not Domain.CAREER:
                if _last.domain is not Domain.GENERAL:
                    _last.domains = [_last.domain, *_last.domains]
                _last.domain = Domain.CAREER
                _last.domains = [d for d in _last.domains if d is not Domain.CAREER]
            if _last.query_type is QueryType.FORTUNE_OVERVIEW:
                _last.query_type = QueryType.DOMAIN_ANALYSIS
            # 맞는지를 물었고(적성) 시도·사건이 따로 없으면 직업 분야 질문으로 본다.
            if _ai_tool and _last.event_key is None and is_ai_fit_question(piece):
                _last.career_field = True
        if detect_career_field(piece) and (
            _last.domain is Domain.CAREER or _CAREER_FIELD_STRONG_RE.search(piece)
        ):
            _last.career_field = True
            if _last.domain is not Domain.CAREER:
                _last.domain = Domain.CAREER
        # 답의 틀(2026-12-01) — 고르기·해낼 수 있나 질문 표지(문자열 판정). 도메인어가 없는 고르기
        # 질문에 일·공부 쪽 낱말이 있으면('음악이랑 미술 중에 어떤 게 더 맞을까') 종합운이 아니라
        # 직업 분석으로 본다 — 적성 근거가 실리게 한다. 시점·사건 키는 건드리지 않는다.
        _frame_text = piece if len(pieces) > 1 else text
        _last.choice_question = is_choice_question(_frame_text)
        _last.capability_question = is_capability_question(_frame_text)
        if (
            _last.choice_question and _last.domain is Domain.GENERAL
            and _last.query_type is QueryType.FORTUNE_OVERVIEW and has_field_cue(_frame_text)
        ):
            _last.domain = Domain.CAREER
            _last.query_type = QueryType.DOMAIN_ANALYSIS
        # 12신살 방위 활용 질문(docs/18) — 목적·사용 방식 표시. 이사·여행(이동)은 기존 이사 방위
        # 경로를 유지하고 블록만 덧붙이며, 그 외 배치·시선·머리 질문은 Q10(개운·보완)으로 잡는다.
        _dp = detect_direction_purpose(piece)
        if _dp is not None:
            _last.direction_purpose, _last.direction_usage_mode = _dp
            _last.direction_question = True
            if _last.query_type not in _DIRECTION_KEEP_QUERY_TYPES and _dp[0] not in (
                "travel", "relocation"
            ):
                _last.query_type = QueryType.REMEDY
            if _last.domain is Domain.GENERAL:
                _last.domain = _direction_purpose_domain(_dp[0])
        elif is_direction_question(piece):
            # 목적·사용 방식을 못 잡은 방향 질문('어떤 방향이 좋을까') — 되묻지 않고 목적 전체
            # 방향판으로 답한다(docs/19 §6-1). Q10 으로 잡되 도메인은 승계하지 않는다.
            _last.direction_question = True
            if _last.query_type not in _DIRECTION_KEEP_QUERY_TYPES:
                _last.query_type = QueryType.REMEDY
        # 특정 방향 지목('남쪽은 어때?') — 택일·비교 등 유지 유형이 아니면 방향 판정 질문으로.
        # 목적은 대화 계층이 직전 방향 질문에서 잇는다(없으면 방향판 전체로 답).
        _asked = detect_asked_direction(piece)
        if _asked is not None:
            _last.direction_asked = _asked
            if _last.query_type not in _DIRECTION_KEEP_QUERY_TYPES:
                _last.direction_question = True
                _last.query_type = QueryType.REMEDY
        # 오행 생활화 — 색 질문 표지(2026-10-01). 라우팅·도메인은 바꾸지 않고(학업 색 질문은 학업
        # 분석 흐름 유지) [오행 보완 색] 블록만 더하도록 표시한다. 지목 색은 사전 키로 보존.
        if is_color_question(piece):
            _last.color_question = True
            _last.colors_asked = detect_asked_colors(piece)
        # 오행 생활화 — 음식·끼니 질문 표지(2026-10-28). 색과 같은 모델로 [오행 보완 음식] 블록을
        # 더한다. 단 도메인어가 없는 끼니 질문('오늘 점심은 뭘 먹는게 좋을까')은 어느 규칙에도
        # 안 걸려 Q1 총운으로 폴백하고 '오늘' 하나가 일운 5영역 총운을 만들었다(실로그) —
        # **Q1 폴백일 때만** Q10 REMEDY(오행 생활화)로 승격한다. 룰이 확정한 유형(건강 분석·
        # 택일·비교 등)은 불변.
        if is_food_question(piece):
            _last.food_question = True
            _last.foods_asked = detect_asked_foods(piece)
            if _last.query_type is QueryType.FORTUNE_OVERVIEW:
                _last.query_type = QueryType.REMEDY
            # '맞는 음식·안 맞는 음식'의 '잘 맞/안 맞'은 궁합 어휘가 아니다 — 그 어휘만으로 관계
            # 도메인이 잡혔으면 되돌린다(다른 관계어가 있으면 유지).
            _fit_only = not any(
                _domain_word_position(piece, w) >= 0
                for w in _DOMAIN_WORDS[Domain.RELATIONSHIP]
                if w not in _FIT_WORDS
            )
            if _fit_only:
                if _last.domain is Domain.RELATIONSHIP:
                    _last.domain = _last.domains.pop(0) if _last.domains else Domain.GENERAL
                _last.domains = [d for d in _last.domains if d is not Domain.RELATIONSHIP]
        # 일·조직과 '맞다'(2026-12-02) — 궁합 어휘의 주어가 일·조직·공부이면 관계 질문이 아니다.
        # 다른 관계어(연애·남편·궁합 …)가 함께 있으면 그대로 둔다.
        _misfit_domain = work_misfit_domain(piece)
        if _misfit_domain is not None and not is_food_question(piece):
            _fit_only_work = not any(
                _domain_word_position(piece, w) >= 0
                for w in _DOMAIN_WORDS[Domain.RELATIONSHIP]
                if w not in _FIT_WORDS
            ) and _last.relation_type is None
            if _fit_only_work:
                _others: list[Domain] = [
                    d for d in (_last.domain, *_last.domains)
                    if d not in (Domain.RELATIONSHIP, Domain.GENERAL)
                ]
                if not _others:
                    _others = [_misfit_domain]
                _last.domain, _last.domains = _others[0], _others[1:]
                if _last.query_type is QueryType.COMPARISON and mode is SubjectMode.SINGLE:
                    _last.query_type = QueryType.DOMAIN_ANALYSIS
        # 명식 풀이 요청·오행 세력 질문(2026-12-02, 데굴님 결정 1) — 분야·시점이 없고 종합운(Q1)으로
        # 떨어졌을 때만 원국 풀이(Q8)로 본다. '올해 사주 봐 주세요'처럼 시점이 있으면 종전 그대로다.
        if (
            _last.query_type is QueryType.FORTUNE_OVERVIEW and _last.domain is Domain.GENERAL
            and _last.time_range is None and _last.event_key is None
            and (_CHART_READ_REQUEST_RE.search(piece) or _ELEMENT_FORCE_ASK_RE.search(piece))
        ):
            _last.query_type = QueryType.CHART_ANALYSIS
        # 시점어 없는 대운 질문('대운도 해석해 주실 수 있나요?', 2026-12-02 데굴님 결정 2) — 지금
        # 대운을 묻는 것으로 보고 대운 단위 창을 준다. 다음 대운 한 줄은 chat 이 덧붙인다.
        # 아래 본인 성향 분기보다 먼저 본다 — '제 대운이 좋은 편인가요'가 성향 꼴에 먼저 걸려 대운
        # 창 없이 원국 풀이로 가던 결함(2026-12-03 검수).
        if (
            _last.query_type is QueryType.FORTUNE_OVERVIEW and _last.domain is Domain.GENERAL
            and _last.time_range is None and _last.event_key is None
            and _DAEWOON_WORD_RE.search(piece) and not is_daewoon_when_question(piece)
        ):
            _dw_tr, _dw_scope, _ = parse_time_with_constraints(
                "지금 대운", today, birth_year, current_month_label, False,
            )
            if _dw_tr is not None:
                _last.time_range, _last.time_scope = _dw_tr, _dw_scope
                _last.daewoon_default = True
        # 본인 성향 확인형·신살 보유형·생활 선택형(2026-12-03 영상 101편 대조) — 분야·사건·시점이
        # 없고 종합운(Q1)으로 떨어졌을 때만 원국 풀이(Q8)로 본다. 주어가 남이면 관계 분석(Q9)으로
        # 보내 대상 확인을 거친다. 삼재 질문은 표지를 세워 삼재 블록을 창에 해가 없어도 싣게 한다.
        if SAMJAE_WORD_RE.search(piece):
            _last.samjae_question = True
            # '삼재 때 뭘 조심해야 하나요'는 개운형(REMEDY)으로 잡혀 시점이 없으면 범위 좁힘 안내로
            # 막혔다(2026-12-03 검수) — 시점·분야·사건이 없으면 삼재를 묻는 원국 풀이로 본다.
            if (
                _last.query_type is QueryType.REMEDY and _last.domain is Domain.GENERAL
                and _last.time_range is None and _last.event_key is None
            ):
                _last.query_type = QueryType.CHART_ANALYSIS
        # 공부 구조 질문(2026-12-19 합격운 영상 대조) — '저는 공부 사주인가요? 공부로 풀릴까요?'는
        # 시점·사건 없이 타고난 구조를 묻는 말인데 '공부' 때문에 학업 분야 운(향후 12개월 사건
        # 흐름)으로 갔다. 시점·사건이 없을 때만 원국 풀이(Q8)로 본다 — 분야는 학업 그대로 두어
        # [원국 공부 구조] 블록이 실린다. '올해 공부운 어때요'·'내년에 시험 붙을까요'는 종전 그대로.
        if (
            _last.query_type is QueryType.DOMAIN_ANALYSIS and _last.domain is Domain.EDUCATION
            and _last.time_range is None and _last.event_key is None
            and is_study_structure_question(piece)
        ):
            _last.query_type = QueryType.CHART_ANALYSIS
        _q1_bare = (
            _last.query_type is QueryType.FORTUNE_OVERVIEW and _last.domain is Domain.GENERAL
            and _last.time_range is None and _last.event_key is None
        )
        if _q1_bare:
            if is_other_person_trait_question(piece):
                _last.query_type = QueryType.RELATIONSHIP_ANALYSIS
                _last.domain = Domain.RELATIONSHIP
            elif _AGE_GAP_RE.search(piece):
                _last.query_type = QueryType.CHART_ANALYSIS
                _last.domain = Domain.RELATIONSHIP
            elif _APPROACH_RE.search(piece) and not is_self_trait_question(piece):
                _last.query_type = QueryType.DOMAIN_ANALYSIS
                _last.domain = Domain.RELATIONSHIP
            elif (
                is_self_trait_question(piece) or _last.samjae_question
                or is_execution_question(piece) or is_amjang_question(piece)
                or is_stem_pair_question(piece)
            ):
                # 실행·게으름 자기 질문(2026-12-26)도 시점·분야·사건이 없으면 원국 풀이로 본다.
                # 암장 십성 질문(2026-12-29 — '암관이 있다는데 무슨 뜻이야?'·'암재가 뭐야?')도 같다:
                # 원국의 숨은 글자를 묻는 말이라 기간 운세가 아니라 원국 풀이로 답한다.
                # 글자 물상 질문(2026-12-29 — '내 사주에 기토탁임 있어?')도 원국 글자를 묻는 말이다.
                _last.query_type = QueryType.CHART_ANALYSIS
        # '뭘 해야 하는데 몸이 안 움직여요'(2026-12-26) — '몸' 때문에 건강 분야로 갔다. 아픔·병원
        # 같은 건강 문맥 낱말이 없고 시점·사건이 없는 실행 질문이면 원국 풀이로 본다.
        if (
            _last.query_type is QueryType.DOMAIN_ANALYSIS and _last.domain is Domain.HEALTH
            and _last.time_range is None and _last.event_key is None
            and is_execution_question(piece)
        ):
            _last.query_type = QueryType.CHART_ANALYSIS
            _last.domain = Domain.GENERAL
            _last.domains = []
        # 육친 운 — 원국 육친 축 질문. 관계어가 대상으로 잡혔어도 미해소면 본인 명식으로 본다
        # (등록 동반자 해소는 스레드 엔진이 subjects를 덮어쓴다).
        if detect_kin_axis(piece) is not None:
            _last.query_type = QueryType.CHART_ANALYSIS
            if _last.domain is Domain.GENERAL:
                _last.domain = Domain.RELATIONSHIP
            if all(
                s.kind is SubjectKind.COMPANION and s.companion_id is None
                and s.label in _KIN_WORDS
                for s in _last.subjects
            ):
                _last.subjects = [SubjectRef(kind=SubjectKind.SELF, label="본인")]
                _last.subject_mode = SubjectMode.SINGLE
        # 코드(F-n) 뜻·근거 질문 — 건강 도메인 분석으로 고정(마지막 우선, 타 도메인 오염 차단).
        if SEVERE_CODE_QUESTION_RE.search(piece):
            _last.query_type = QueryType.DOMAIN_ANALYSIS
            _last.domain = Domain.HEALTH
            _last.domains = []
    # 사건 보고형 — 보고 문장의 날짜는 사건 시점으로만 남기고 대상 기간에서 뺀다. 대상은 '앞으로'
    # 이므로 시점 없는 미래 질문(답변 지평 정책)으로 흘려보내고, chat 은 dialogue_act 로 사건 보고형
    # 답변 지시를 붙인다(회고 모드로 뒤집지 않음).
    # 2026-10-14 검수 수정: 보고 문장이 든 조각만 보고형으로 보고, 시점은 보고 문장을 뺀 나머지에서
    # 다시 읽는다('11월에 어떻게' → 11월 유지, '12월 이사운' 조각은 보고형이 아니다).
    if detect_reported_event(text):
        for _it, _piece in zip(intents, pieces, strict=True):
            _residual = strip_report_sentences(_piece)
            if _residual == _piece and len(pieces) > 1:
                continue  # 보고 문장이 없는 다른 질문 조각 — 시점·행위 유지
            _r_tr, _r_scope, _ = parse_time_with_constraints(
                mask_inline_birth_spans(_residual, today), today, birth_year,
                current_month_label, sunday_week,
            )
            _it.time_range = _r_tr
            _it.time_scope = _r_scope if _r_tr else TimeScope.TIMELESS
            _it.dialogue_act = "reported_event"
    return ParsedMessage(
        intents=intents, output_style=style,
        trace={  # P0 — 시점 해소 추적(파싱 계층)
            "extracted_times": [it.model_dump() for it in time_items],
            "resolved_target": (
                (time_range.start, time_range.end) if time_range is not None else None
            ),
        },
    )
