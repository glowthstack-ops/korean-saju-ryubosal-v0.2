"""Conversation Layer 엔진 (v2.2 Phase 4 T4.2~T4.4, docs/03 A0~A3 + docs/08 F).

턴 처리 순서(절대 원칙 7 — 대상 우선 확정):
  1. Subject Resolution(A0): 별칭/관계어/인라인/누적 참조/정정 발화 해소
  2. Question Linking(A3): 룰 우선 — 참조어 → follow-up, 단답+1슬롯 → 슬롯 상속
  3. Query Parser 호출(+상속 슬롯 병합) → 상태/엔티티 갱신
  4. 반복 감지(F7): 동일 질문 2회 이상 → 다른 각도 제시 신호

애매한 연속성의 LLM 분류기(T4.3 5순위)는 운영 연동 시 llm_client 경유로 추가한다 —
본 엔진은 룰 경로의 결정론을 보장한다.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from saju_shared_types.conversation import (
    ConversationState,
    EntityType,
    LinkKind,
    LinkResult,
    ResultSummaryRef,
    SubjectResolution,
    TimeExclusion,
    TrackedEntity,
)
from saju_shared_types.intent import (
    Domain,
    EventKey,
    Granularity,
    IntentJson,
    ParsedMessage,
    QueryType,
    SubjectKind,
    SubjectMode,
    SubjectRef,
    TimeRange,
    TimeScope,
)

from .assistant_commitments import mentions_commitment
from .challenge_detect import is_challenge, is_stated_fact_rebuttal
from .companion_alias import (
    RELATION_SYNONYMS,
    AliasEntry,
    normalize_token,
)
from .horizon import YEAR_WHEN_SPAN_YEARS, year_when_span_years
from .job_change_report import strip_job_change_report
from .job_separation import is_bare_job_separation
from .query_parser import (
    _FORWARD_ASK_RE,
    AFFIRMATION_RE,
    INCLUSIVE_WE_RE,
    SELF_MATCH_RE,
    _detect_domains,
    _parse_inline_births,
    attach_parenthetical_births,
    detect_asked_direction,
    detect_direction_purpose,
    detect_explain_request,
    detect_kin_axis,
    implies_self_counterpart,
    is_direction_question,
    parse_message,
    strip_parenthetical,
)
from .time_parser import (
    THIS_YEAR_PATTERN,
    reframe_week,
    timing_granularity,
    week_frame_start_weekday,
)
from .user_facts import extract_user_facts, merge_user_facts

# 대상 정정(A10) — subject 교체 + 동일 intent 재실행.
# 'X와의 관계/사이' 문형 — 상대 1명 + 조사(와·과·랑·이랑·하고) + 관계·사이.
# 사이드/사이트/사이즈/사이클은 제외.
_WITH_RELATION_RE = re.compile(
    r"(?:와|과|랑|이랑|하고)의?\s*(?:(?:나의|내|저의|제)\s*)?(?:관계|사이)(?!드|트|즈|클)"
)
_CORRECTION_RE = re.compile(r"헷갈려|헷갈렸|잘못\s*봤|다시\s*체크|아니\s.*사주")
# 정책 라우트 query_type — 약한 후속 상속 대상에서 제외(주제가 아니라 정책이므로).
_POLICY_QTYPES = frozenset({
    QueryType.FEEDBACK_CORRECTION, QueryType.TERMINOLOGY_EDUCATION,
    QueryType.EMOTIONAL_SUPPORT, QueryType.OUT_OF_SCOPE,
})
# 본인 복귀(A8).
_SELF_RETURN_RE = re.compile(r"본인\s*사주로|내\s*사주로\s*봐")
# 1인칭 주어·소유 표지(A0 3단계 보강, 2026-10-28) — 동반자 지칭이 전혀 없을 때 직전 대상 상속
# 대신 본인으로 확정한다. 앞글자 한글 금지('하나는'·'안내가' 오매칭 차단), '난'은 뒤가 공백·
# 문장 끝·부호일 때만('난리' 제외).
_FIRST_PERSON_SUBJECT_RE = re.compile(
    r"(?<![가-힣])(?:내가|나는|나도|나만|나의|제가|저는|저도|저의)(?![가-힣])"
    r"|(?<![가-힣])(?:내|제)\s*(?:사주|명식)"
    r"|(?<![가-힣])난(?=\s|$|[,.!?])"
)
# 1인칭 관점 표현 — 대상 지정이 아니다('내가 보기엔 성실해' = 동반자 스레드의 되물음 답).
_FIRST_PERSON_VIEW_RE = re.compile(
    r"(?:내가|제가)\s*(?:보기|알기|듣기|느끼기|생각하기)|(?:내|제)\s*생각(?:엔|에는|으로)"
)
# 생시 미상(A13).
_TIME_UNKNOWN_RE = re.compile(r"태어난\s*시간[은는]?\s*몰라|시간\s*모름")
# 누적 참조(F4) — "앞서 물어본 2명까지 포함".
_CUMULATIVE_RE = re.compile(r"앞서\s*물어본\s*(\d+)\s*명|이전에\s*물어본")
# 명시적 대상 지칭(A9 fallback) — 등록에서 못 찾으면 임의 추정 대신 확인 질문으로 넘긴다.
# 강한 별칭(신랑/아가/N호)은 인물 지칭이 명확해 조사와 무관하게 감지('아가는'도 대상).
# '아가'는 '나아가/들어가' 부분문자열 오인 방지로 앞 한글 음절·뒤 '씨' 제외.
_STRONG_REF_RE = re.compile(r"(?<![가-힣])(\d+\s*호|신랑|아가)(?!씨)")
# 일반 별칭 지칭(2026-09-11 실로그: '남자1과 잘될 수 있을까?', 'jw의 사주가 궁금합니다'가
# 대상 없이 too_broad). 영문 2~10자 또는 한글+숫자 토큰이 소유격·동반격·'사주' 앞에 오면
# 대상 지칭으로 보고, 미등록이면 확인 질문(원칙 7)으로 넘긴다. 일반 한글 단어는 제외.
_GENERIC_REF_RE = re.compile(
    r"(?<![가-힣A-Za-z0-9])([A-Za-z]{2,10}|[가-힣]{1,4}\d{1,2})"
    r"(?=의\s*사주|이랑|랑|과\s|와\s|\s*사주)"
)
# 괄호 출생정보 토큰 — attach_parenthetical_births와 같은 형태('신랑(1975.04.04 시간모름)').
_PAREN_BIRTH_TOKEN_RE = re.compile(r"([가-힣A-Za-z0-9]{1,10})\s*[(（][^)）]*\d[^)）]*[)）]")
_KIN_WORDS_SET = {
    "부모님", "부모", "어머니", "아버지", "엄마", "아빠",
    "자녀", "자식", "아들", "딸", "형제", "자매",
}
# 관계어(엄마/와이프/아들…)는 소유격·동반격·사주/궁합/운 인접일 때만 — 일반 주격('엄마가 …')
# 오탐 방지. '신랑'은 강한 별칭으로 이미 처리하므로 제외.
# 소유격('아들의 …')은 뒤에 풀이성 명사(사주/궁합/운 등)가 이어질 때만 대상 지칭으로 본다 —
# "이사는 아들의 교육을 위해 가는거야" 같은 문맥 언급이 확인 질문을 유발하던 결함(2026-07-12).
_REL_SYN_ALL = sorted(
    {w for ws in RELATION_SYNONYMS.values() for w in ws} - {"신랑"}, key=len, reverse=True
)
_REL_REF_RE = re.compile(
    r"(?<![가-힣])(" + "|".join(_REL_SYN_ALL) + r")(?!씨)"
    r"(?=의\s*[가-힣\s]{0,8}?(?:사주|팔자|궁합|운세|신수|운(?![동전영행]))"
    r"|이랑|랑|이라도|과|와|\s*사주|\s*궁합|\s*운세|\s*운[^동전영행]|$)"
)
# 명시적 제외 지칭(2026-07-12 실사용 결함) — "아들 사주는 빼고 봐줘 / 안 봐도 된다니까 /
# 보지 마 / 필요 없어 / 말고". 지칭 토큰 직후(정규화·공백 제거 창)에서 제외 의사가 확인되면
# 그 토큰은 대상 지정도, 미등록 확인 질문 대상도 아니다(반복 need_subject 차단).
_EXCLUDE_TAIL_RE = re.compile(
    r"^(?:이|가)?(?:사주|명식|팔자|것|거)?[은는도만]?"
    r"(?:빼|제외|안봐|안보|보지마|보지않|필요없|말고|없이)"
)


def _mention_excluded(norm_text: str, token_norm: str) -> bool:
    """정규화 텍스트에서 토큰의 모든 출현 뒤 창(12자)에 제외 표현이 있는지 검사."""
    i = norm_text.find(token_norm)
    while i != -1:
        if _EXCLUDE_TAIL_RE.search(norm_text[i + len(token_norm): i + len(token_norm) + 12]):
            return True
        i = norm_text.find(token_norm, i + 1)
    return False
# 조건 추가(F3) / 세분화(F8).
_CONSTRAINT_RE = re.compile(r"간다면|한다면|이라면|쪽으로")
# 제약 정제 후속(F8b, 2026-06-16) — 직전 질문을 좁히는 짧은 보완(요일·시간대·달력 선호·배제).
# '평일도 없어?'가 새 질문(NEW)으로 분류돼 스레드가 끊기던 결함 차단.
# 부정 존재형('12개월 내에는 없어?'·'그 전에는 없을까') 추가 — 직전 답의 시기 제안을 좁혀
# 되묻는 후속이 NEW→too_broad로 끊기던 결함(2026-07-21 데굴님 실로그).
_REFINE_RE = re.compile(
    r"평일|주말|주중|오전|오후|아침|저녁|새벽|낮|밤"
    r"|손\s*없는|공휴일|연휴|휴일"
    r"|말고|이외|외에|그\s*외|빼고"
    r"|다른\s*(?:날|거|것|쪽)|딴\s*(?:날|거)"
    r"|없(?:어|나|나요|을까|는지)"
)
_DRILL_RE = re.compile(r"세부적으로|구체적으로|시기별로|자세히")
# 새 스레드를 여는 '처음부터 다시'·새 풀이 요청 신호 — 토픽 연속 후속에서 제외(직전 분야 미상속).
_FRESH_OVERVIEW_RE = re.compile(r"총운|전체\s*운|평생|사주\s*전체|명식|처음부터|새로\s*봐")
# 요청형만 매칭 — '사주 봐줘/사주 풀어줘/사주 풀이 해줘·부탁'. '사주 풀이를 해주는 (서비스)'처럼
# 관형형('해주는')으로 이어지는 서술은 새 풀이 요청이 아니다(2026-07-22 실로그: 자기 서비스 설명
# 발화가 요청으로 오인돼 토픽 연속이 차단 → NEW → too_broad로 빠지던 결함).
_READING_REQUEST_RE = re.compile(
    r"사주\s*봐|봐\s*줘|봐주|풀어\s*[줘봐주]"
    r"|사주\s*풀이?[를은도]?\s*(?:좀\s*)?(?:해(?!\s*주는)|부탁|줘)"
)
# 일반 운세 요청('내일 운세를 알려줘'·'오늘 운세'·'하루 운세') — 도메인 키워드가 없을 때 직전 특정
# 주제(이사·재물 등)를 물려받지 않고 새 일반 운세로 리셋한다. '내일' 같은 시점 슬롯이 붙어도
# 직전 스레드를 통째 승계하던 과승계 차단(2026-07-01 데굴님 지적: '내일 운세'가 이사 답으로 샘).
_GENERAL_FORTUNE_RE = re.compile(r"운세|하루\s*운|오늘\s*하루")
# bare 절대 시점('2026년'·'2026'·'상반기') — 상대시점 정규식(올해/내년/5월)이 못 잡는 절대 연도·
# 반기 슬롯. 도메인/총운/새풀이 신호가 없을 때만 직전 스레드 시점 교체 후속으로 본다(2026-07-01
# 데굴님 지적: '난 언제쯤 돈이 생길까?' 뒤 '2026년'이 NEW로 떨어져 재물 맥락을 잃던 결함).
_BARE_ABS_TIME_RE = re.compile(r"\d{3,4}\s*년|\b\d{4}\b|상반기|하반기|연초|연말")
# 연도 범위만 적은 후속(공백 제거 후 전체 일치) — '2032년부터2036년까지는?', '2032~2036년은어때?',
# '2032년이후는?'. '몇 년도' 답의 '이후 기간 지정' 안내에 대한 지정 형식(2026-10-28).
_YEAR_RANGE_ONLY_RE = re.compile(
    r"^(?:그럼|그러면)?20\d{2}년?(?:부터|에서|~|-|–|부터는)?(?:20\d{2}년?)?(?:까지)?"
    r"(?:는|은|에는|에|도|이후는?|이후|부터는?|사이는?|사이|의)?"
    r"(?:어때요?|어떨까요?|어떤가요?|어떻게|봐줘|알려줘|는|요|운세는?)?\??$"
)
# '그 이후 5년은?'·'그 다음은?'·'이후 5년 어때?' — 직전 창 끝 다음부터의 연 창(2026-10-28).
_AFTER_WINDOW_RE = re.compile(
    r"^(?:그럼|그러면)?\s*(?:그|이)?\s*(?:이후|다음|뒤|후)(?:로|에|에는|는|은|의)?\s*"
    r"(?:(?P<n>\d+)\s*년)?(?:은|는|에는|동안|간)?\s*(?:어때요?|어떨까요?|어떤가요?|어떻게|봐줘|알려줘|도)?\s*\??$"
)


def _window_end_year(tr: TimeRange) -> int | None:
    """창의 끝 연도(YYYY 또는 YYYY-MM… 라벨) — 없으면 None."""
    label = tr.end or tr.start
    if label and len(label) >= 4 and label[:4].isdigit():
        return int(label[:4])
    return None
# 직전 제안이 '월별 흐름'을 제시했는지 — 슬롯 답변('2026년') 시 granularity를 월로 승격한다.
_OFFER_MONTHLY_RE = re.compile(r"월별|달별|월\s*단위|매월|달마다")
# 시점-탐색 질문(스스로 시점을 찾는 질문) — 직전 시점 창을 승계하면 안 된다(2026-06-23: 7/4 이사
# 지정 뒤 '연애 언제 시작?'까지 7/4에 고정되던 과잉승계 부작용). '언제'는 파서가 open_when으로
# 잡지만, '할 수 있을까/가능할까/몇 년 후'처럼 open_when이 안 붙는 표현도 함께 차단한다.
_TIME_SEEKING_RE = re.compile(
    r"언제|할\s*수\s*있을[까지]|가능할[까지]|몇\s*살|몇\s*년\s*(뒤|후)|언제부터"
)
# 택일 창 안의 최상급 선택 후속('그럼 가장 좋은 날은 언제야?') — 직전 택일 답이 제시한 후보
# 중 하나를 고르는 질문이라 '언제'가 붙어도 시점-탐색이 아니다. 직전 택일 질문(유계 창)의
# query_type·event·시점 창을 그대로 잇는다(2026-09-30 실로그: '이번 주 로또 좋은 날' 뒤
# '가장 좋은 날은 언제야?'가 timing_search·open_when 10년 창으로 열려 재물 도메인 상위 후보인
# 계약·문서 2027~2028 답으로 이탈). 최상급·선택 표지 + 날/때 표지가 함께 있을 때만.
_BEST_PICK_RE = re.compile(
    r"(?:가장|제일|최고|그\s*중|이\s*중|그중|하나만|딱\s*(?:하루|한\s*날))"
    r".{0,12}(?:날|하루|때|타이밍|언제)"
)
# 장소-탐색 질문(어디서 살까·지역 추천) — '언제'가 아니라 '어디'를 묻는 공간 질문이라 직전 시점
# 창을 승계하면 안 된다(2026-06-26 데굴님 지적: 7/4 이사 지정 뒤 '서울 살 곳 추천'까지 7/4
# 일운·질문기간·이사 타이밍 장치가 통째로 승계되던 과잉승계). 추천형 거주·지역 표현을 차단한다.
_PLACE_SEEKING_RE = re.compile(
    r"살면\s*좋은|살기\s*좋은|살\s*곳|살\s*만한|거주지|어디\s*살|어디서\s*살"
    r"|어느\s*지역|어느\s*동네|지역\s*추천|동네\s*추천"
)
# 동의+이어보기('그래 봐줘'·'응 보여줘'·'좋아 계속') — 직전 답변의 제안 수락. AFFIRMATION_RE에
# '봐줘'가 없어 fullmatch 실패하고, '봐줘'가 _READING_REQUEST_RE에 걸려 '새 풀이 요청'으로
# 끊기던 결함 차단(2026-06-25 데굴님 지적: '그래 봐줘'가 직전 이직 맥락을 잃고 일반 총운으로 빠짐).
#: 도메인 중립 사건 — 사건 기본 도메인(직업)이 있지만 이사·결혼·학업 어느 스레드에나 붙는다.
#: 후속 턴이 명시 도메인어 없이 이 사건만 들고 오면 직전 스레드 도메인을 유지한다.
_DOMAIN_NEUTRAL_EVENTS = frozenset({"contract_document"})
# 앞날을 묻는 표지(2026-12-11) — '그럼 앞으로는 좋아져?'·'더 좋은 곳으로 갈 수 있을까?'. 직전 턴이
# 지난 일의 설명이었거나 지난 기간을 다뤘어도, 이 표지가 있으면 유형(사건 설명)·지난 창을 잇지
# 않는다. '수 있었을까'(지난 일의 가정)는 해당하지 않는다.
_FORWARD_OUTLOOK_RE = re.compile(
    r"앞으로|향후|이제부터|이제는|이후로|수\s*있을까|수\s*있을지|좋아질까|좋아져\s*\?|나아질까|풀릴까"
    r"|괜찮아질까"
)
#: 명시 연도·미래 표지 — 있으면 회고 앵커링을 하지 않는다(사용자가 미래를 말한 것).
_FUTURE_DATE_MARK_RE = re.compile(r"20\d{2}\s*년|내년|내후년|다음\s*달|내달|다음\s*주")


def _window_all_past(
    tr: TimeRange | None, today: date, current_month_label: str | None,
) -> bool:
    """시점 창 전체가 오늘 이전인가 — 월 단위 창은 절기월 라벨로 견준다(양력 달 금지).

    끝이 없는 열린 창·시작 없는 창은 False. 일 단위는 날짜로, 달·연 단위는 오늘이 속한 절기월
    라벨('YYYY-MM')로 비교한다(연 단위 'YYYY'는 그 해 12월로 본다).
    """
    if tr is None or not (tr.start or tr.end) or tr.end_offset_days:
        return False
    end = tr.end or tr.start
    if not end:
        return False
    if len(end) >= 10:
        return end[:10] < today.isoformat()
    cur_month = current_month_label or f"{today.year}-{today.month:02d}"
    end_m = end[:7] if len(end) >= 7 else f"{end}-12"
    return end_m < cur_month


def _window_within_one_month(tr: TimeRange | None) -> bool:
    """시점 창이 한 달 이하인가 — '어느 달' 질문이 이을 수 없는 좁은 창을 가린다(2026-12-20).

    '이번 주 로또 사기 좋은 날' 뒤의 "로또 될 가능성이 높은 달을 알려줘"가 그 주(7일) 창을 이어받아
    달 대신 날짜로 답했다. 달을 고르는 질문은 한 달보다 넓은 창('내년'·'앞으로 6개월')만 잇는다.
    일 단위 창은 31일 이내, 달 단위 창은 시작과 끝이 같은 달일 때 True. 끝이 없는 열린 창·연 단위
    창은 False.
    """
    if tr is None or not tr.start:
        return False
    if tr.end_offset_days:
        return tr.end_offset_days <= 31
    if not tr.end:
        return False
    if len(tr.start) >= 10 and len(tr.end) >= 10:
        try:
            span = date.fromisoformat(tr.end[:10]) - date.fromisoformat(tr.start[:10])
        except ValueError:
            return False
        return span.days <= 31
    if len(tr.start) >= 7 and len(tr.end) >= 7:
        return tr.start[:7] == tr.end[:7]
    return False


def _retro_anchor_bare_date(tr: TimeRange | None, today: date) -> TimeRange | None:
    """회고 스레드에서 미래로 잡힌 일·월 단위 절대 시점을 한 해 전(과거)으로 되돌린다.

    파서의 연도 미지정 날짜 규칙은 택일 의도(미래 편향)라 지난 날짜를 내년으로 올린다.
    회고 스레드에서는 반대로 지난 해 같은 날이 맞다. 되돌린 날짜가 오늘 이전일 때만 적용.
    """
    if tr is None or tr.type != "absolute" or not tr.start:
        return tr
    if tr.granularity not in (Granularity.DAY, Granularity.MONTH):
        return tr
    start, end = tr.start, tr.end or tr.start
    if len(start) < 7 or start[:10] <= today.isoformat():
        return tr  # 이미 과거·오늘이면 손대지 않는다

    def _back(label: str) -> str:
        return f"{int(label[:4]) - 1:04d}{label[4:]}"

    new_start, new_end = _back(start), _back(end)
    probe = new_start if len(new_start) >= 10 else f"{new_start}-01"
    if probe > today.isoformat():
        return tr
    # 복수 명시 일자(C5d)도 함께 되돌린다 — start/end 만 옮기면 dates 가 미래에 남는다.
    return tr.model_copy(update={
        "start": new_start, "end": new_end, "dates": [_back(d) for d in tr.dates],
    })


# 동의어로 시작 + (선택)이어보기/풀이 동사로 끝나고 새 도메인이 없을 때만 직전 의도를 승계한다.
_AFFIRM_CONTINUE_RE = re.compile(
    r"^(?:그래(?:요)?|그러[자지]|응+|네+|넵|예+|어+|좋아(?:요)?|좋지|콜|오케이?|오키|ok|okay"
    r"|ㅇㅇ+|ㅇㅋ)"
    r"\s*[,.!~ㅎㅋ]*\s*"
    r"(?:봐\s*줘|봐주|보여\s*줘|풀어\s*줘|알려\s*줘|말해\s*줘|해\s*줘|계속(?:해)?|이어(?:서)?|마저|더)?"
    r"[!.~ㅎㅋ\s]*$",
    re.IGNORECASE,
)


def is_affirm_continue(text: str) -> bool:
    """'그래 봐줘'·'응 보여줘' 류 동의+이어보기인가(새 도메인 없음).

    직전 답변의 제안을 그대로 수락·이어보는 발화 판정 — 링크 승계 및 '제안 이어보기' 지시문에 공용.
    """
    return bool(_AFFIRM_CONTINUE_RE.match(text.strip())) and not _detect_domains(text)


# 결론 요구형 후속(2026-07-14 P4) — "그래서 붙는다는거야 아니라는거야?"류. 도메인 intent보다
# 상위의 대화 행위로, 새 월별 분석 대신 직전 분석의 압축 결론(1문장 결론→확실성→근거→조건)을
# 계약한다. 실측: 이 유형이 domain_analysis로 떨어져 월별 흐름을 통째 재서술하던 결함.
_CONCLUSION_SEEK_RE = re.compile(
    r"(?:그래서|결국|그러니까|그니까)[^\n]{0,40}?(?:[다이]라는\s*거야|다는\s*거야|는\s*거야)"
    r"|결론(?:이|은|만)?\s*(?:뭐|무엇|어떻|말해|알려)"
    r"|(?:된다는|안\s*된다는|맞다는|아니라는)\s*거(?:야|지|냐)"
    r"|(?:되는\s*거야|안\s*되는\s*거야)\s*(?:아니(?:야|냐))?"
    # '~(한)다는 소리야/뜻이야/말이야' 변형(2026-07-14 후속②) — '무슨 뜻이야'(용어 질문)는
    # (다는|라는) 선행 조건으로 배제된다.
    r"|[가-힣]+(?:다는|라는)\s*(?:소리|뜻|말)\s*이?[야지냐]"
)


def tr_year_span(tr: TimeRange | None) -> tuple[int, int] | None:
    """TimeRange의 연 단위 창을 (시작연, 끝연)으로 환산한다(연도 미상이면 None)."""
    if tr is None:
        return None
    ys: list[int] = []
    for key in (tr.start, tr.end):
        if key and key[:4].isdigit():
            ys.append(int(key[:4]))
    return (min(ys), max(ys)) if ys else None


def overlaps_exclusions(
    span: tuple[int, int] | None, exclusions: list[TimeExclusion]
) -> bool:
    """연도 창이 배제 목록과 겹치는가 — 승계·커밋 가드 공용."""
    if span is None:
        return False
    return any(
        not (span[1] < e.start_year or e.end_year < span[0]) for e in exclusions
    )


class ConversationEngine:
    """스레드 1개의 턴 처리기 — 상태는 호출 측이 보존/주입(저장소 분리)."""

    def __init__(
        self,
        aliases: dict[str, str] | None = None,
        alias_index: dict[str, list[AliasEntry]] | None = None,
    ) -> None:
        """대상 해소용 별칭 인덱스를 구성한다.

        Args:
            aliases: 레거시 별칭('1호'/'신랑') → companion_id(E14 학습분·테스트 호환).
            alias_index: 등록 동반자 레지스트리 기반 인덱스(별칭→AliasEntry 목록, 모호성 표현).

        둘을 단일 인덱스 ``self._index``로 병합한다 — alias_index가 SSOT, aliases는 보조.
        """
        self._index: dict[str, list[AliasEntry]] = {
            normalize_token(k): list(v) for k, v in (alias_index or {}).items()
        }
        for alias, cid in (aliases or {}).items():
            key = normalize_token(alias)
            if len(key) < 2:
                continue
            bucket = self._index.setdefault(key, [])
            if not any(e.subject_id == cid for e in bucket):
                bucket.append(AliasEntry(
                    subject_id=cid, label=alias, relation_to_user=None, source="legacy",
                ))

    # ── 공개 API ─────────────────────────────────────────────────

    def process_turn(
        self,
        state: ConversationState,
        text: str,
        today: date,
        birth_year: int | None = None,
        current_month_label: str | None = None,
    ) -> tuple[ParsedMessage, ConversationState, SubjectResolution, LinkResult]:
        """한 턴을 처리해 (파싱 결과, 갱신 상태, 대상 해소, 연속성)을 반환한다.

        current_month_label: 오늘이 속한 절기 월운 라벨(YYYY-MM) — '이번 달' 등 상대 시점을
            절기 기준으로 파싱하도록 parse_message에 전달(미주입 시 양력 폴백).
        """
        resolution = self.resolve_subjects(state, text, today)
        link = self.link_question(state, text)

        prev = state.last_intent if link.is_follow_up else None
        parsed = parse_message(
            text, today, prev_intent=prev, birth_year=birth_year,
            current_month_label=current_month_label,
        )

        # 사실 제시형 반문("지난달에 쫓겨났는데?", 2026-12-11) — 사용자가 알린 사실 위에서 직전
        # 질문에 다시 답해야 한다. 이번 발화의 시점어는 일이 일어난 때(사실 원장이 달력으로 남긴다)
        # 이지 풀이 대상 기간이 아니므로, 유형·분야·사건·시점을 모두 직전 의도에서 가져온다.
        fact_rebuttal = (
            prev is not None
            and link.link_kind is LinkKind.CHALLENGE
            and not is_challenge(text)
            and is_stated_fact_rebuttal(text)
        )
        if fact_rebuttal and prev is not None:
            parsed.intents = [
                prev.model_copy(update={
                    "intent_id": parsed.intents[0].intent_id,
                    "dialogue_act": "fact_rebuttal",
                    "time_exclusions": [],
                })
            ]
        else:
            # 반문 표시는 그 턴 한정이다 — 파서의 단답 후속 복제(직전 의도 model_copy)가 다음
            # 턴으로 끌고 오지 않게 지운다.
            for intent in parsed.intents:
                if intent.dialogue_act == "fact_rebuttal":
                    intent.dialogue_act = None

        # 일터 낱말 없는 '잘렸다·쫓겨났다'(2026-12-11 데굴님 승인) — 대화가 직업 이야기 중이거나
        # 실직 사실이 이미 저장돼 있을 때만 직장 이탈로 받는다("집에서 쫓겨났어"는 대상이 아니다).
        job_context = (
            state.last_intent is not None and state.last_intent.domain is Domain.CAREER
        ) or any(
            f.key == "job_separation" and f.status == "confirmed" for f in state.user_facts
        )
        bare_job = job_context and is_bare_job_separation(text)
        if bare_job and not fact_rebuttal:
            for intent in parsed.intents:
                if intent.domain is Domain.GENERAL:
                    intent.domain = Domain.CAREER
                if intent.event_key is None:
                    intent.event_key = EventKey.CAREER_CHANGE
                # '결국 잘렸어. 앞으로 어떻게 해야 할까' — 파서는 일터 낱말이 없어 사건 보고로 보지
                # 못한다. 직업 맥락이 확인됐으니 여기서 사건 보고형으로 올린다.
                if intent.dialogue_act is None and _FORWARD_ASK_RE.search(text):
                    intent.dialogue_act = "reported_event"

        # 택일 창 안의 최상급 선택 후속 — 직전 택일 질문의 유계 창·사건·유형을 그대로 잇는다.
        # 아래 '언제' 시점-탐색 미승계 가드보다 먼저 판정해 창이 10년으로 열리지 않게 한다.
        best_pick_inherited = self._inherit_best_pick(parsed, prev, link, text)

        # 주 틀 정정 후속('한주를 일요일부터 토요일까지로 잡고 확인해줘') — 직전 주 단위 창을
        # 새 요일 경계로 다시 잡는다. 파서는 오늘이 속한 주를 돌려주므로, 직전 창이 다른 주
        # (예: '다음 주')였다면 여기서 직전 창 기준으로 재조준한다.
        self._reframe_prev_week(parsed, prev, text, today)

        # '그 이후 5년은?'(2026-10-28) — 직전 창(예: '몇 년도' 답의 향후 5년) 끝 다음 해부터 N년.
        self._inherit_after_window(parsed, prev, text, today)

        # 슬롯 상속 보강: 파서가 직접 상속 못 한 경우(참조어형) 도메인/대상 병합.
        explicit_domains = bool(_detect_domains(text))
        prev_domain = prev.domain if prev is not None else Domain.GENERAL
        for intent in parsed.intents:
            if (
                link.is_follow_up and intent.domain is Domain.GENERAL and link.inherited_domain
                and not intent.chart_caution  # 명식 주의점은 원국 전반 — 직전 분야로 좁히지 않는다
            ):
                intent.domain = link.inherited_domain
            # 도메인 중립 사건(계약·문서)은 사건 기본 도메인(직업)으로 스레드를 갈아타지 않는다 —
            # 이사 스레드의 '계약금을 넣은 건 6월 17일이야'가 직업 도메인으로 새던 결함
            # (2026-09-06 데굴님 테스트 대화). 명시 도메인어가 있으면 전환을 존중한다.
            neutral_event = (
                link.is_follow_up and not explicit_domains
                and intent.event_key in _DOMAIN_NEUTRAL_EVENTS
                and prev_domain is not Domain.GENERAL
            )
            if neutral_event:
                intent.domain = prev_domain
                intent.domains = []
            # 의도 연속성: 후속 턴이 새 사건·도메인을 들고 오지 않은 '시점·사실 보완'(예:
            # '7월 4일은 갑오월이야')이면 직전 질문의 query_type·event_key를 이어받아 같은
            # 주제(계약·이사 평가 등)를 계속 다룬다 — 막연한 하루 운세로 리셋되지 않게.
            # 설명 요청은 직전 유형·사건·시점을 잇지 않는다(인용 본문만 풀이, 2026-10-28).
            if (
                link.is_follow_up and prev is not None
                and intent.dialogue_act != "explain_request"
            ):
                introduces_new = (
                    intent.event_key is not None and not neutral_event
                ) or explicit_domains
                weak = intent.query_type in (
                    QueryType.FORTUNE_OVERVIEW, QueryType.DOMAIN_ANALYSIS,
                )
                # 앞날을 묻는 후속('그럼 앞으로는 좋아져?', 2026-12-11)은 직전의 사건 설명 유형을
                # 잇지 않는다 — 이으면 지난 일을 되짚는 답이 된다. 분야는 위에서 이미 이어받았다.
                forward_after_explain = (
                    prev.query_type is QueryType.EVENT_EXPLANATION
                    and bool(_FORWARD_OUTLOOK_RE.search(text))
                )
                # 달을 묻는 후속('좋은 달은 없어?', 2026-12-20)은 한 달 이하 창의 택일 유형을 잇지
                # 않는다 — 이으면 '오늘부터 한 달' 택일 표와 '날을 물었다'는 지평으로 답한다.
                # 사건(주제)은 잇고 유형만 분야 분석으로 둔다(달 입도 12개월 창은 채팅 서비스가
                # 연다).
                month_after_day_pick = (
                    prev.query_type is QueryType.DATE_RECOMMENDATION
                    and timing_granularity(text) == "month"
                    and intent.time_range is None
                    and (prev.time_range is None or _window_within_one_month(prev.time_range))
                )
                if (
                    not introduces_new and weak
                    and prev.query_type is not QueryType.FORTUNE_OVERVIEW
                    and prev.query_type not in _POLICY_QTYPES  # 정책류(정정·용어·공감·범위밖)
                    and not forward_after_explain
                ):
                    intent.query_type = (
                        QueryType.DOMAIN_ANALYSIS if month_after_day_pick else prev.query_type
                    )
                    if intent.event_key is None:
                        intent.event_key = prev.event_key
                        intent.event_keys = intent.event_keys or list(prev.event_keys)
                    intent.relocation_kind = prev.relocation_kind
                    # 해외 근무 유형도 같은 주제의 시점·사실 보완 후속에 이어진다(2026-10-28).
                    if intent.overseas_work is None:
                        intent.overseas_work = prev.overseas_work
                    # 부동산 거래 방향도 같은 주제 후속에 이어진다(2026-12-19).
                    if intent.real_estate_deal is None:
                        intent.real_estate_deal = prev.real_estate_deal
                # 되물음 답(2026-10-28 데굴님 승인) — 직전 '언제쯤 안정될까'(시점 탐색) 답 말미의
                # 되물음("업무량 때문인지 관계 때문인지?")에 사용자가 상황을 서술해 답하면, 그
                # 서술은 새 분석 질문이 아니라 직전 시점 탐색의 재료다. 분야 어휘('업무')가 있어도
                # 시점 탐색 유형과 개방형 시점을 이어받는다. 자체 사건·시점을 새로 들면 미승계.
                # 위 약한 후속 규칙이 유형(TIMING_SEARCH)만 먼저 승계한 경우도 개방형 시점은 여기서
                # 잇는다(2026-10-28 실로그: "아니 새롭게 하고싶은건 없고 그냥 일 적당히 있었으면
                # 좋겠어"가 유형만 받고 시점은 비어 '언제 줄어들까'의 개방형 창을 놓쳤다 — 일반 시점
                # 승계는 시작일 없는 open_when 을 잇지 않는다).
                if (
                    state.last_offer
                    and prev.query_type is QueryType.TIMING_SEARCH
                    and intent.event_key is None
                    and (intent.time_range is None or not intent.time_range.start)
                    and intent.query_type in (
                        QueryType.FORTUNE_OVERVIEW, QueryType.DOMAIN_ANALYSIS,
                        QueryType.TIMING_SEARCH,
                    )
                ):
                    intent.query_type = QueryType.TIMING_SEARCH
                    if intent.time_range is None and prev.time_range is not None:
                        intent.time_range = prev.time_range
                        intent.time_scope = prev.time_scope
            if resolution.subjects:
                intent.subjects = resolution.subjects
                intent.subject_mode = resolution.subject_mode
                # 등록 기반 대상 해소로 비교/경쟁/다자 모드가 확정되면 질문 유형도 비교로 승격한다
                # — query_type은 parse_message에서 레지스트리 해소 전에 잡혀 비교를 놓칠 수 있다
                # (예: '지민 민수 영희 비교해줘'). 정책류(정정·용어·공감·범위밖)는 건드리지 않는다.
                if (
                    resolution.subject_mode in (
                        SubjectMode.PAIRWISE, SubjectMode.COMPARE_EXCLUDE_SELF,
                        SubjectMode.RANKING,
                    )
                    and intent.query_type not in _POLICY_QTYPES
                ):
                    intent.query_type = QueryType.COMPARISON
            if resolution.correction:
                intent.query_type = QueryType.FEEDBACK_CORRECTION

        # 회고 스레드의 연도 없는 날짜('6월 17일이야')는 과거로 앵커링한다(2026-09-06 데굴님
        # 테스트 대화: 7/4 이사 회고 뒤 '계약금 넣은 건 6월 17일'이 택일용 미래 편향으로 2027년이
        # 되어 회고가 꺼지고 다음 턴까지 미래 서술로 흐른 결함). 파서는 스레드 방향을 모르므로
        # 여기서 보정한다 — 명시 연도·미래 표지가 없고, 한 해 전 같은 날이 오늘 이전일 때만.
        if link.is_follow_up and state.last_retro and not _FUTURE_DATE_MARK_RE.search(text):
            for intent in parsed.intents:
                intent.time_range = _retro_anchor_bare_date(intent.time_range, today)

        # 방향 지목 후속('남쪽은 어때?'·'그럼 동쪽은?') — 이번 발화의 방향이 클론(직전 값)을 덮고,
        # 직전 방향 질문의 목적·사용 방식을 잇는다(docs/19 §6-7). 목적 없이 방향만 물은 첫 턴은
        # 방향판 전체로 답한다.
        _asked_now = detect_asked_direction(text)
        if _asked_now is not None:
            for intent in parsed.intents:
                if intent.query_type not in (
                    QueryType.DATE_RECOMMENDATION, QueryType.COMPARISON,
                ):
                    intent.direction_asked = _asked_now
        if link.is_follow_up and prev is not None and prev.direction_purpose:
            for intent in parsed.intents:
                if intent.direction_asked and not intent.direction_purpose:
                    intent.direction_purpose = prev.direction_purpose
                    intent.direction_usage_mode = prev.direction_usage_mode
                    intent.direction_question = True
                    if intent.query_type not in (
                        QueryType.DATE_RECOMMENDATION, QueryType.COMPARISON,
                    ):
                        intent.query_type = QueryType.REMEDY
                    if intent.domain is Domain.GENERAL:
                        intent.domain = prev.domain

        # 이번 턴 자체 시점 보유 여부 — 배제 재요청 해제(P2)·시점 출처 메타(P7)의 근거.
        # 승계로 덮어쓰기 전에 판정해야 한다.
        primary = parsed.intents[0]
        own_time = (
            primary.time_range is not None and bool(primary.time_range.start)
            and not fact_rebuttal  # 반문 턴의 시점은 직전 의도에서 이어받은 것이다
        )

        # P2 — 배제 시점 병합: 스코프 만료 → 이번 턴 배제 추가 → 명시적 재요청 해제.
        exclusions = self._merge_time_exclusions(state, primary, link, own_time)

        # P4 — 결론 요구형 후속: 같은 주제의 결론 재확인이면 대화 행위를 표시한다.
        # 도메인 전환(다른 주제의 결론 요구)은 새 분석이므로 제외.
        if (
            link.is_follow_up and prev is not None
            and _CONCLUSION_SEEK_RE.search(text)
            and (primary.domain is prev.domain or primary.domain is Domain.GENERAL)
        ):
            for intent in parsed.intents:
                intent.dialogue_act = "conclusion_summary"
                # '~라는 소리야 뭐야'의 '뭐야'가 용어 질문(policy)으로 오분류되면 canned
                # 응답으로 빠진다 — 결론 재확인은 직전 분석 주제를 잇는다.
                if intent.query_type in _POLICY_QTYPES:
                    intent.query_type = prev.query_type
                    intent.event_key = intent.event_key or prev.event_key
                    intent.event_keys = intent.event_keys or list(prev.event_keys)

        # 도메인 승계(2026-07-23): 후속 턴이 도메인 감지 없이(GENERAL) 이어지면
        # 직전 턴의 도메인을 잇는다 — '그럼 언제야?'류 후속이 전 도메인 후보
        # (이동·계약 등)로 흩어져 엉뚱한 주제를 서술하는 결함 방지. 이번 턴이
        # 명시 도메인을 새로 감지하면 미승계(도메인 전환 존중).
        if (
            link.is_follow_up and prev is not None
            and primary.domain is Domain.GENERAL
            and prev.domain is not Domain.GENERAL
            and not primary.chart_caution  # 명식 주의점은 원국 전반 — 직전 분야(재물)로 안 좁힘
            # 방향 질문은 목적이 도메인을 정한다 — 직전 도메인(공부 등)을 잇지 않는다(docs/19 §7).
            and not primary.direction_question
        ):
            for intent in parsed.intents:
                if intent.domain is Domain.GENERAL:
                    intent.domain = prev.domain
                    if not intent.domains:
                        intent.domains = [prev.domain]

        # 시점 슬롯은 스레드 레벨로 유지 — 후속이든 도메인 전환(link=NEW 포함)이든, 이번 턴이 자체
        # 시점을 안 들고 오고 '새 풀이/리셋' 신호도 아니면 직전 턴의 시점 창을 이어받는다(2026-06-23
        # 데굴님 지적: 8/31·9/30=2026 맥락의 후속 '대출 안 나오나?'가 link=NEW로 떨어져 막연한 미래
        # 10년 흐름으로 빠짐). 사용자가 명시 시점을 새로 주거나 총운·새 풀이를 요청하면 미승계.
        inherited_time_used = best_pick_inherited
        last = state.last_intent
        if (
            last is not None and last.time_range is not None and last.time_range.start
            and not _FRESH_OVERVIEW_RE.search(text)
            and not _READING_REQUEST_RE.search(text)
            and not _TIME_SEEKING_RE.search(text)
            and not _PLACE_SEEKING_RE.search(text)
            # 직업 분야·적성 질문은 원국 축이라 직전 시점(예: '9월')을 잇지 않는다(2026-09-10).
            and not any(getattr(i, "career_field", False) for i in parsed.intents)
            # 명식 주의점('내 사주 주의점')도 원국 축 — 직전 시점을 잇지 않는다(2026-09-17).
            and not any(getattr(i, "chart_caution", False) for i in parsed.intents)
            # 12신살 방위 활용 질문(책상·머리 방향)도 원국 연지 축 — 시점 미승계(docs/18).
            and not any(getattr(i, "direction_purpose", None) for i in parsed.intents)
            # 사건 보고형('오늘 해고통보 받았어. 앞으로…')의 시점 없음은 '앞으로'라는 뜻이다 — 직전
            # 창(특히 과거 회고 창)을 이으면 회고 지시와 보고형 지시가 함께 붙는다(2026-10-14 검수).
            and not any(
                getattr(i, "dialogue_act", None) in ("reported_event", "explain_request")
                for i in parsed.intents
            )
            # P2 승계 가드 — 직전 시점이 배제 창과 겹치면 오염 승계를 차단한다(배제 기간은
            # 절대 target으로 승격 금지). 시점 미확정으로 두면 broad/재질문 경로가 처리.
            and not overlaps_exclusions(tr_year_span(last.time_range), exclusions)
            # 직전 창이 모두 지났는데 이번 질문이 앞날을 물으면 잇지 않는다(2026-12-11 실로그:
            # '지난달' 창 뒤의 "더 좋은 곳으로 갈 수 있을까?"가 지난달 회고로 답해졌다).
            and not (
                _FORWARD_OUTLOOK_RE.search(text)
                and _window_all_past(last.time_range, today, current_month_label)
            )
            # 달을 고르는 질문은 한 달 이하의 직전 창을 잇지 않는다(2026-12-20 실답: '이번 주' 창을
            # 이은 "가능성이 높은 달을 알려줘"가 그 주의 날짜별 흐름으로 답해졌다). 직전 창이 한 달
            # 보다 넓으면('내년'·'앞으로 6개월') 그 안에서 달을 고르는 질문이라 그대로 잇는다.
            and not (
                timing_granularity(text) == "month"
                and _window_within_one_month(last.time_range)
            )
        ):
            for intent in parsed.intents:
                # 자체 시점이 있거나(다른 시점을 새로 지정 → 그 시점이 이후 승계 기준이 됨) '언제'
                # 개방형 시점-탐색이면 승계하지 않는다(2026-06-23 과잉승계 부작용 수정: 7/4 이사 뒤
                # '연애 언제 시작?'까지 7/4에 고정되던 결함).
                if intent.time_range is not None and (
                    intent.time_range.start or intent.time_range.type == "open_when"
                ):
                    continue
                intent.time_range = last.time_range
                # 시점 창과 함께 time_scope도 승계(2026-07-17 데굴님 지적:
                # '이후 3개월' 맥락의 후속 '건강은 어때?'가 창(90일)은
                # 이어받고 scope는 timeless로 남아 응답이 '오늘' 중심으로
                # 좁혀지던 결함). 이번 턴이 자체적으로 의미 있는 scope
                # 신호(과거 회고·인생 단계 등)를 갖고 있으면 보존하고,
                # 미확정 기본값(timeless)일 때만 직전 scope를 잇는다.
                if intent.time_scope is TimeScope.TIMELESS:
                    intent.time_scope = last.time_scope
                inherited_time_used = True

        # offer-slot: 직전 제안이 '월별 흐름'이었고 이번이 후속이면 연 단위 시점을 월별로 승격한다
        # ('어느 해의 월별 흐름?' → '2026년' = 2026년 월별). 사용자가 명시 월을 준 경우는 유지.
        if link.is_follow_up and state.last_offer and _OFFER_MONTHLY_RE.search(state.last_offer):
            for intent in parsed.intents:
                tr = intent.time_range
                if tr is not None and tr.granularity is Granularity.YEAR:
                    intent.time_range = tr.model_copy(
                        update={"granularity": Granularity.MONTH, "granularity_override": True}
                    )

        # P0 — 시점 해소 추적(대화 계층): 파싱 계층 trace에 승계·배제·행위를 덧붙인다.
        parsed.trace.update({
            "own_time": own_time,
            "inherited_time": (
                (last.time_range.start, last.time_range.end)
                if inherited_time_used and last is not None and last.time_range is not None
                else None
            ),
            "active_exclusions": [e.model_dump() for e in exclusions],
            "dialogue_act": parsed.intents[0].dialogue_act,
        })
        # 사실 원장(P0) — 주제 전환(NEW + 도메인 변경)이면 topic 스코프 사실 만료.
        topic_reset = (
            not link.is_follow_up
            and state.last_intent is not None
            and primary.domain is not state.active_topic
        )
        new_state = self._advance_state(
            state, text, parsed, resolution, exclusions, own_time,
            topic_reset=topic_reset, today=today, job_context=job_context,
        )
        return parsed, new_state, resolution, link

    @staticmethod
    def _merge_time_exclusions(
        state: ConversationState,
        intent: IntentJson,
        link: LinkResult,
        own_time: bool,
    ) -> list[TimeExclusion]:
        """배제 시점 상태 병합 (2026-07-14 P2).

        규칙: ①current_turn 스코프는 다음 턴에 만료 ②주제 전환(link=NEW)이면
        current_topic 스코프 만료(thread 스코프만 존속) ③이번 턴 명시 배제 추가
        ④이번 턴 자체 명시 시점이 배제 창과 겹치면 그 배제 해제(명시적 재요청 —
        "아까는 의미 없다 했지만 이번에는 2026년만 다시 봐줘").
        """
        turn = state.turn_no + 1
        kept = [
            e for e in state.time_exclusions
            if e.scope != "current_turn"
            and not (e.scope == "current_topic" and not link.is_follow_up)
        ]
        for it in intent.time_exclusions:
            if not any(
                k.start_year == it.start_year and k.end_year == it.end_year
                for k in kept
            ):
                kept.append(TimeExclusion(
                    start_year=it.start_year, end_year=it.end_year,
                    scope="current_topic", source_turn=turn,
                    explicit=it.explicit, reason=it.reason,
                    confidence=it.confidence,
                ))
        if own_time:
            span = tr_year_span(intent.time_range)
            if span is not None:
                kept = [
                    k for k in kept
                    if span[1] < k.start_year or k.end_year < span[0]
                ]
        return kept

    # ── T4.4 Subject Resolution (A0) ─────────────────────────────

    def resolve_subjects(
        self, state: ConversationState, text: str, today: date | None = None,
    ) -> SubjectResolution:
        """대상 확정 — intent보다 먼저. 모호하면 추측하지 않고 unresolved로 표시.

        today는 즉석 출생일의 미래 날짜 배제에 쓴다(query_parser와 같은 규칙).
        """
        correction = bool(_CORRECTION_RE.search(text))
        # 육친 운('부모님 운·자녀운') — 미등록 관계어면 확인 질문 대신 본인 명식 육친 축으로
        # 본다(2026-09-11 데굴님 지시: 등록 동반자가 있으면 그 대상, 없으면 본인 원국).
        kin_axis = detect_kin_axis(text)
        # 괄호 출생정보가 붙은 토큰('신랑(1975.04.04 시간모름)')은 미등록이어도 확인 대상이 아니다.
        paren_tokens = {
            m.group(1) for m in _PAREN_BIRTH_TOKEN_RE.finditer(text)
        }
        time_unknown = bool(_TIME_UNKNOWN_RE.search(text))

        subjects: list[SubjectRef] = []
        unresolved: list[str] = []

        # A8 — 본인 복귀.
        if _SELF_RETURN_RE.search(text):
            return SubjectResolution(
                subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
                subject_mode=SubjectMode.SINGLE,
                correction=correction,
            )

        # A9 — 별칭/관계어/번호: 등록 동반자 인덱스 기반 최장 매칭(SSOT=레지스트리).
        # 단일 후보만 자동 해소하고, 복수 후보(ambiguous)는 추측 없이 확인 질문으로 넘긴다.
        # 괄호 주석('은행 대출(남편)')은 역할 표기이지 대상 지정이 아니므로 스캔에서 제외
        # (2026-07-22 실로그: '(남편)'이 대상 채택 → 본인 배제 companion_only 오판).
        scan_text = strip_parenthetical(text)
        norm_text = normalize_token(scan_text)
        for token, entries in self._match_aliases(scan_text):
            if _mention_excluded(norm_text, token):  # "아들 사주는 빼고" — 등록돼 있어도 제외
                continue
            uniq_ids = {ae.subject_id for ae in entries}
            if len(uniq_ids) == 1:
                ae = entries[0]
                subjects.append(SubjectRef(
                    kind=SubjectKind.COMPANION, label=ae.label or token,
                    companion_id=ae.subject_id,
                ))
            else:  # 복수 등록 대상이 같은 별칭 → 어느 분인지 확인(자동 첫 후보 선택 금지)
                unresolved.append(token)
        # 미등록 관계어/별칭 지칭(예: 배우자 미등록인데 "와이프랑 봐줘") — 임의 추정 대신 확인.
        resolved_ids = {s.companion_id for s in subjects if s.companion_id}
        ref_tokens = [m.group(1).replace(" ", "") for m in _STRONG_REF_RE.finditer(scan_text)]
        ref_tokens += [m.group(1).replace(" ", "") for m in _REL_REF_RE.finditer(scan_text)]
        ref_tokens += [m.group(1) for m in _GENERIC_REF_RE.finditer(scan_text)]
        kin_axis_self = False
        for tok in ref_tokens:
            key = normalize_token(tok)
            if _mention_excluded(norm_text, key):  # 미등록 + 제외 의사 — 확인 질문 대상 아님
                continue
            if any(pt.endswith(tok) for pt in paren_tokens):  # 괄호 출생정보 → 즉석 인물로 처리
                continue
            if kin_axis is not None and tok in _KIN_WORDS_SET:  # 미등록 육친 운 → 본인 원국
                kin_axis_self = True
                continue
            already = key in self._index and any(
                ae.subject_id in resolved_ids for ae in self._index[key]
            )
            if not already and tok not in unresolved:
                unresolved.append(tok)

        # A6/A7 — 인라인 생년월일 → 임시 인물(Entity Tracking 등록은 상태 갱신에서).
        inline = _parse_inline_births(text, today)
        subjects += inline
        subjects, _ = attach_parenthetical_births(text, subjects, today)

        # F4 — 누적 참조: 이전 턴의 임시 인물을 집합으로 재호출.
        cumulative = _CUMULATIVE_RE.search(text)
        if cumulative:
            wanted = int(cumulative.group(1)) if cumulative.group(1) else None
            past_temps = [
                e for e in state.entities
                if e.type is EntityType.PERSON and e.attributes.get("kind") == "inline_temp"
            ]
            recall = past_temps[-wanted:] if wanted else past_temps
            for e in recall:
                subjects.append(SubjectRef(
                    kind=SubjectKind.INLINE_TEMP, label=e.label, entity_id=e.id,
                ))

        # 1인칭 복수 주어('우리가/우리는/우리 둘/우리 부부/저희가') — 동반자가 해소됐으면
        # 본인도 대상에 포함한다(2026-07-22 실로그: '우리가 주의할 점은?'+남편 첨부가 본인
        # 배제된 companion_only로 빠져 출생정보 확인 오류·남편 단독 풀이 오판). '우리 남편'
        # 소유격은 INCLUSIVE_WE_RE가 조사 필수라 매칭되지 않는다.
        # 본인 포함 궁합 구문('내 사주와 더 잘 맞는 사람이 누구야')도 같은 취급(2026-09-11).
        if (
            subjects
            and (INCLUSIVE_WE_RE.search(text) or SELF_MATCH_RE.search(text))
            and not any(s.kind is SubjectKind.SELF for s in subjects)
        ):
            subjects.insert(0, SubjectRef(kind=SubjectKind.SELF, label="본인"))

        if not subjects and not unresolved and kin_axis_self:
            # 미등록 육친 운 — 직전 대상을 잇지 않고 본인 명식(육친 축)으로 확정.
            subjects = [SubjectRef(kind=SubjectKind.SELF, label="본인")]
        if (
            not subjects and not unresolved
            and _FIRST_PERSON_SUBJECT_RE.search(scan_text)
            and not _FIRST_PERSON_VIEW_RE.search(scan_text)
            and not INCLUSIVE_WE_RE.search(scan_text)
        ):
            # 1인칭 주어·소유 표지('내가/나는/난/제가/내 사주') + 동반자 지칭 없음 → 본인 복귀
            # (A0 3단계, 2026-10-28 실로그: "남편과의 2027년 관계" 뒤 "2027년 내가 이직을 하게
            # 된다면 …"이 직전 동반자(남편)를 상속해 남편 풀이로 나갔다). 관점 표현('내가 보기엔')
            # 과 1인칭 복수('우리가')는 대상 지정이 아니라 제외. SELF 는 스레드 기준 명식이다.
            subjects = [SubjectRef(kind=SubjectKind.SELF, label="본인")]
        inherited_flag = False
        if not subjects and not unresolved:
            # 직전 턴 subject 상속, 그것도 없으면 self (A0 4순위).
            inherited_flag = bool(state.active_subjects)
            inherited = state.active_subjects or [
                SubjectRef(kind=SubjectKind.SELF, label="본인")
            ]
            subjects = list(inherited)

        mode = self._subject_mode(text, subjects, state)
        return SubjectResolution(
            subjects=subjects,
            subject_mode=mode,
            unresolved=unresolved,
            correction=correction,
            time_unknown=time_unknown,
            inherited=inherited_flag,
        )

    def _match_aliases(self, text: str) -> list[tuple[str, list[AliasEntry]]]:
        """발화에서 인덱스 별칭을 최장 우선으로 찾는다(공백 정규화·짧은 키 임베딩 제외).

        정규화 텍스트에 별칭 키가 부분문자열로 존재하면 후보. 더 긴 별칭에 포함되는 짧은
        별칭은 건너뛴다(예: '큰아들' 매칭 시 '아들'은 스킵 — 잘못된 모호 판정 방지). 반환은
        (매칭 별칭, 그 별칭의 AliasEntry 목록) 목록으로, 복수 대상 판정은 호출 측이 한다.
        """
        norm = normalize_token(text)
        out: list[tuple[str, list[AliasEntry]]] = []
        accepted: list[str] = []
        for key in sorted(self._index, key=len, reverse=True):
            if key in norm and not any(key in ak for ak in accepted):
                out.append((key, self._index[key]))
                accepted.append(key)
        return out

    @staticmethod
    def _subject_mode(
        text: str, subjects: list[SubjectRef], state: ConversationState
    ) -> SubjectMode:
        if re.search(r"나를\s*제외", text):
            return SubjectMode.COMPARE_EXCLUDE_SELF
        # 관계/비교·경쟁·순위 질의 신호. 비교 대상은 등록 동반자 + 인라인 임시 인물 모두 센다.
        _companions = [s for s in subjects if s.kind is SubjectKind.COMPANION]
        _non_self = [s for s in subjects if s.kind is not SubjectKind.SELF]
        _has_self = any(s.kind is SubjectKind.SELF for s in subjects)
        # 1인칭 표지 — '나와·저와·저랑·제가·나 사이'도 포함(2026-10-14 실로그: "나와 어머니와의
        # 관계를 풀어줘"가 1인칭을 못 잡아 어머니 단독 풀이로 나갔다). '하나와'류 오매칭은 앞글자
        # 한글 금지.
        _self_ref = bool(re.search(
            r"나랑|나하고|내가|나\s*vs|나\s*대\b|우리\s*둘|나는"
            r"|(?<![가-힣])(?:나와|저와|저랑|저하고|저는|제가|나의|저의)|(?<![가-힣])나\s*사이",
            text,
        ))
        _compare_kw = re.search(r"궁합|잘\s*맞|안\s*맞|비교|어울리|사이|관계", text)
        _compet_kw = re.search(
            r"누가|이길|이겨|합격|승부|당선|우승|선발|오디션|대회|붙|더\s*잘", text
        )
        _ranking_kw = re.search(r"누가|누구|순위|제일|가장|랭킹|비교|합이\s*좋은|더\s*잘", text)
        # 비교 대상 3명 이상(본인 미포함) + 비교/순위 → 다자 비교(ranking). 2명은 아래 경쟁/비교로.
        if len(_non_self) >= 3 and not _has_self and _ranking_kw:
            return SubjectMode.RANKING
        # 본인 vs 동반자 1명 경쟁/비교 — self-ref면 pairwise(build_effective_subjects가 self 삽입).
        if _self_ref and len(_companions) == 1 and (_compet_kw or _compare_kw):
            return SubjectMode.PAIRWISE
        # 상호 술어는 1인칭 생략을 허용한다 — '전남친과 다시 만날 수 있을까'에는 '나'가 없지만
        # 만나는 주체는 둘이다. _self_ref(명시적 1인칭)만 보면 이 부류를 통째로 놓친다.
        if len(_non_self) == 1 and implies_self_counterpart(text):
            return SubjectMode.PAIRWISE
        # 'X와의 관계·X랑 사이' — 상대 1명을 조사(와·과·랑·하고)로 붙여 관계·사이를 묻는 문형은
        # 그 자체가 '나와 X'의 관계다(2026-10-14 실로그: 등록 어머니 첨부 + "어머니와의 관계는
        # 어때?"가 어머니 단독 풀이·어머니의 월주 모친궁 서술로 나갔다). '대인관계'(조사 없음)·
        # '엄마랑 아빠 사이'(상대 2명)는 해당하지 않는다.
        if len(_non_self) == 1 and not _has_self and _WITH_RELATION_RE.search(text):
            return SubjectMode.PAIRWISE
        # 동반자 2명(본인 미포함) 비교/경쟁 → 동반자끼리(본인 제외). '궁합/누가 이길' 등.
        if len(_companions) == 2 and not _has_self and (_compare_kw or _compet_kw):
            return SubjectMode.COMPARE_EXCLUDE_SELF
        if re.search(r"궁합|나랑\s*맞", text):
            return SubjectMode.PAIRWISE
        if (
            re.search(r"둘\s*다|모두|종합해서", text) or INCLUSIVE_WE_RE.search(text)
        ) and len(subjects) >= 2:
            return SubjectMode.GROUP_AGGREGATE
        return state.last_intent.subject_mode if (
            state.last_intent and len(subjects) == len(state.last_intent.subjects)
            and subjects == state.last_intent.subjects
        ) else SubjectMode.SINGLE

    # ── T4.3 Question Linking (A3 — 룰 우선) ─────────────────────

    def link_question(self, state: ConversationState, text: str) -> LinkResult:
        """연속성 판별 — 룰 1~4순위(5순위 LLM 분류기는 운영 연동 시)."""
        if state.last_intent is None:
            return LinkResult(is_follow_up=False, link_kind=LinkKind.NEW)
        parent_id = state.last_intent.intent_id

        # 최우선 — 이의·인용 반문("니가 초록을 추천해줬잖아", "아까는 9월이 좋다고 했잖아")은 어떤
        # 되물음의 답도, 단답 슬롯도 아니다. offer-slot/offer-answer 보다 앞에 두지 않으면 직전 답
        # 말미 되물음에 대한 '답'으로 링크돼 LLM이 자기 발언을 부인하는 답을 낸다(2026-10-01
        # 실로그).
        if is_challenge(text):
            return self._follow(parent_id, LinkKind.CHALLENGE, state)
        # 사실 제시형 반문("지난달에 쫓겨났는데?", 2026-12-11) — 직전 분석 답이 놓친 사실을 되받는
        # 말이다. 시점어('지난달')가 있어도 새 기간의 풀이 요청이 아니다. 직전이 분석 답일 때만.
        if (
            is_stated_fact_rebuttal(text)
            and state.last_intent.query_type not in _POLICY_QTYPES
        ):
            return self._follow(parent_id, LinkKind.CHALLENGE, state)

        # 설명 요청('위의 내용 쉽게 설명해줘', 2026-10-28) — 인용 본문에 분야 어휘가 있어도 새
        # 질문이 아니라 직전 답의 풀이 요청이다. 직전 스레드(대상·도메인)를 잇는다.
        if detect_explain_request(text):
            return self._follow(parent_id, LinkKind.DRILL_DOWN, state)

        # 연도 범위만 적은 후속('2032년부터 2036년까지는?', '2032~2036년은?', 2026-10-28) —
        # '몇 년도'
        # 답의 "이후 기간은 연도 범위를 지정해 달라" 안내에 대한 지정. 길이와 무관하게 직전 질문의
        # 시점만 바꾸는 후속이다(아래 10자 단답 규칙은 15자 범위 표현을 놓친다).
        if _YEAR_RANGE_ONLY_RE.fullmatch(text.replace(" ", "")):
            return self._follow(parent_id, LinkKind.TIME_SHIFT, state)
        # '그 이후 5년은?'·'그 다음은?' — 직전 창 끝 다음부터의 연 창(process_turn 이 계산).
        if (
            _AFTER_WINDOW_RE.fullmatch(text.strip())
            and state.last_intent.time_range is not None
            and (
                _window_end_year(state.last_intent.time_range) is not None
                or state.last_intent.time_range.type == "open_when"
            )
        ):
            return self._follow(parent_id, LinkKind.TIME_SHIFT, state)

        # 주 틀 정정('일요일부터 토요일까지로 잡고 확인해줘') — 직전 시점 질문의 주 경계만 바꾸는
        # 후속이다. 새 도메인이 없을 때만(2026-10-04 실로그: 로또 택일 뒤 주 정의 정정).
        if (
            week_frame_start_weekday(text) is not None
            and state.last_intent.time_range is not None
            and not _detect_domains(text)
        ):
            return self._follow(parent_id, LinkKind.TIME_SHIFT, state)

        # 택일 창 안의 최상급 선택('가장 좋은 날은 언제야?') — '그럼' 같은 참조어가 없어도 직전
        # 택일 답의 후보 중 하나를 고르는 후속이다(2026-10-04: 참조어 없으면 NEW 로 끊겨 주제·
        # 기간을 모두 잃던 공백). 창·사건 승계는 process_turn 의 _inherit_best_pick 이 맡는다.
        _last_tr = state.last_intent.time_range
        if (
            state.last_intent.query_type is QueryType.DATE_RECOMMENDATION
            and _last_tr is not None and _last_tr.start and _last_tr.end
            and _BEST_PICK_RE.search(text)
            and not _detect_domains(text)
            and not _READING_REQUEST_RE.search(text)
        ):
            return self._follow(parent_id, LinkKind.TIME_SHIFT, state)

        # 달·날을 고르는 짧은 후속('어느 달이 제일 좋아?', 2026-12-20) — 분야 낱말이 없으면 직전
        # 분야에서 달·날을 고르는 질문이다. 12자 미만이라 아래 토픽 연속 규칙에 닿지 못해 NEW 로
        # 끊기고 분야 없는 총운으로 답하던 공백. 일반 운세·새 풀이 요청은 종전대로 새 질문이다.
        if (
            state.last_intent.domain is not Domain.GENERAL
            and state.last_intent.query_type not in _POLICY_QTYPES
            and timing_granularity(text) is not None
            and not _detect_domains(text)
            and not _GENERAL_FORTUNE_RE.search(text)
            and not _FRESH_OVERVIEW_RE.search(text)
            and not _READING_REQUEST_RE.search(text)
        ):
            return self._follow(parent_id, LinkKind.TIME_SHIFT, state)

        # 0순위 — 직전 턴이 방향 질문이고 이번 발화가 특정 방향을 지목('남쪽은 어때?')하면 같은
        # 목적의 방향 판정 후속이다(docs/19 §6-7). 새 목적·도메인 어휘가 있으면 아래 일반 규칙으로.
        if (
            state.last_intent.direction_purpose
            and detect_asked_direction(text) is not None
            and detect_direction_purpose(text) is None
            and not _detect_domains(text)
        ):
            return self._follow(parent_id, LinkKind.DRILL_DOWN, state)

        # 1순위 — 명시적 참조어/판정 인용 → follow-up 확정.
        if re.search(r"그\s*사람|그때|그\s*시기|이번\s*운|라고\s*했잖|그럼\s", text):
            kind = (
                LinkKind.CHALLENGE if re.search(r"했잖|아니야", text)
                else LinkKind.DOMAIN_SHIFT if _detect_domains(text)
                else LinkKind.TIME_SHIFT
            )
            return self._follow(parent_id, kind, state)

        # 일반 운세 요청('내일 운세를 알려줘'·'운세 알려줘') — 도메인 키워드가 없으면 직전 특정
        # 주제(이사·재물 등)를 승계하지 않고 새 일반 운세로 리셋한다(과승계 차단, 2026-07-01).
        # 시점(내일 등)은 파서가 자체 파싱하므로 NEW로 끊어도 시점은 유지된다.
        if _GENERAL_FORTUNE_RE.search(text) and not _detect_domains(text):
            return LinkResult(is_follow_up=False, link_kind=LinkKind.NEW)

        # 2순위 — 단답(10자 이하) + 슬롯 1개만 → 교체상속(B2/B3).
        compact = text.replace(" ", "")
        if len(compact) <= 10:
            if re.search(
                r"\d{1,2}월|오늘|내일|모레|글피|어제|(?<!엊)그제|(?<!엊)그저께|내년|이번\s*주|다음\s*주|금주"
                # '이 해' 표기는 시점 파서(C6)와 같은 정의를 쓴다('올한해는?').
                rf"|{THIS_YEAR_PATTERN}"
                # 달·요일 단답('이번달은?'·'토요일은 어때?') — 직전 질문의 시점만 바꾸는 후속
                # (2026-10-04: 로또 택일 뒤 일반 운세로 끊기던 공백).
                r"|이번\s*달|다음\s*달|이달|내달|[월화수목금토일]요일"
                r"|[년연월주일]\s*단위"  # '년단위였어' — 직전 질문의 기간 단위 정정(2026-06-12)
                # 상대 창 단답('12개월 내에는 없어?'·'6개월 안에는?') — 직전 의도에 창만
                # 교체하는 시점 후속(2026-07-21 데굴님 실로그: NEW→too_broad로 끊기던 결함).
                r"|\d{1,3}\s*(?:개월|년|주|일)\s*(?:안|이내|내)",
                text,
            ):
                return self._follow(parent_id, LinkKind.TIME_SHIFT, state)
            if _detect_domains(text):
                return self._follow(parent_id, LinkKind.DOMAIN_SHIFT, state)
            # bare 절대 시점('2026년'·'상반기') — 새 도메인/총운/새풀이 신호가 없을 때만 직전 스레드
            # 시점 교체 후속. parse_message(prev)의 시점 클론이 domain·query_type·event를 승계한다.
            if (
                _BARE_ABS_TIME_RE.search(text)
                and not _FRESH_OVERVIEW_RE.search(text)
                and not _READING_REQUEST_RE.search(text)
            ):
                return self._follow(parent_id, LinkKind.TIME_SHIFT, state)
            if re.search(r"남편|아내|엄마|아빠|아들|딸|\d+호", text):
                return self._follow(parent_id, LinkKind.SUBJECT_SHIFT, state)

        # 3순위 — 조건 누적(F3) / 세분화(F8).
        if _CONSTRAINT_RE.search(text) and not _detect_domains(text):
            return self._follow(parent_id, LinkKind.CONSTRAINT_ADD, state)
        # 제약 정제(F8b) — 새 도메인 없이 직전 질문을 좁히는 짧은 보완('평일도 없어?').
        if _REFINE_RE.search(text) and not _detect_domains(text) and len(compact) <= 20:
            return self._follow(parent_id, LinkKind.CONSTRAINT_ADD, state)
        if _DRILL_RE.search(text) and len(compact) <= 20:
            return self._follow(parent_id, LinkKind.DRILL_DOWN, state)

        # 정정/이의(B9·A10) — challenge.
        if _CORRECTION_RE.search(text):
            return self._follow(parent_id, LinkKind.CHALLENGE, state)

        # 선택지 확인 후속(2026-10-01) — 발화가 시스템이 앞서 추천·비권장한 대상어(초록·북쪽·9월
        # …)를
        # 언급하면 새 질문이 아니라 그 선택지에 대한 확인이다("녹색을 추가해도 돼?"가 NEW로 끊겨
        # 직전
        # 추천과 연결되지 않던 결함). 새 도메인·새 풀이 요청이 붙으면 제외.
        _opt_doms = _detect_domains(text)
        if (
            state.assistant_commitments
            and (not _opt_doms or state.last_intent.domain in _opt_doms)  # 같은 분야 어휘는 허용
            and not _FRESH_OVERVIEW_RE.search(text)
            and not _READING_REQUEST_RE.search(text)
            and mentions_commitment(state.assistant_commitments, text)
        ):
            return self._follow(parent_id, LinkKind.CONSTRAINT_ADD, state)

        # 단순 수락 — 직전 답변이 제안·질문으로 끝났고('…정해드릴까요?') '그래/응/부탁해'로 수락한
        # 경우. 직전 의도를 그대로 이어 같은 주제·창을 계속 다룬다(수락이 새 질문으로 끊겨 broad
        # 안내로 빠지던 결함 차단 — 2026-06-18 데굴님 지적).
        if AFFIRMATION_RE.fullmatch(text.strip()):
            return self._follow(parent_id, LinkKind.DRILL_DOWN, state)
        # 동의+이어보기('그래 봐줘') — 새 도메인 없으면 직전 의도 승계(위 _READING_REQUEST_RE
        # 가드보다 먼저 잡아 '새 풀이'로 끊기지 않게).
        if is_affirm_continue(text):
            return self._follow(parent_id, LinkKind.DRILL_DOWN, state)
        # offer-slot — 직전 답변이 제안(offer)으로 끝났고('어느 해의 월별 흐름?') 짧게 슬롯값으로
        # 답하면('2026년'·'A안') '그래' 없이도 제안 수락으로 본다. 새 도메인/총운/새풀이는 제외
        # (우선순위 #1: 명시 새 도메인 최우선). 시점 슬롯은 위 2순위가 이미 처리한다.
        # 방향 질문('잘때는 어떤방향이 좋을까')은 직전 되물음의 답이 아니라 새 질문이다 — offer
        # 슬롯·
        # offer 답변 링크에서 제외(docs/19 §7 P0-b, 2026-09-21 실로그: 공부 방향 되물음 뒤 수면
        # 방향 질문이 제안 수락으로 링크돼 query_type·도메인을 승계).
        is_direction_q = is_direction_question(text)
        # 되물음 답의 도메인 판정은 완료형 이직 보고 절을 뺀 잔여 텍스트로 한다(2026-10-28 실로그:
        # "업무량 때문인지 관계 때문인지?" 되물음에 "이직을 했는데 업무의 양이 많아"로 답했는데
        # 보고 절의 '이직'이 새 도메인으로 잡혀 NEW 로 끊기고 이직 시기 서술로 흘렀다). 잔여에
        # 같은 분야 어휘('업무')가 남아도 직전 스레드(일·업무)의 답이므로 직전 도메인은 허용한다.
        _offer_residual = strip_job_change_report(text)
        _offer_doms = _detect_domains(_offer_residual)
        _offer_new_domain = bool(_offer_doms) and (
            _offer_residual == text
            or (
                state.last_intent.domain not in _offer_doms
                and state.last_intent.domain is not Domain.GENERAL
            )
        )
        if (
            state.last_offer
            and len(compact) <= 12
            and not is_direction_q
            and not _offer_new_domain
            and not _FRESH_OVERVIEW_RE.search(text)
            and not _READING_REQUEST_RE.search(text)
        ):
            return self._follow(parent_id, LinkKind.TIME_SHIFT, state)
        # offer-answer(2026-07-22) — 직전 답변이 되물음/제안(offer)으로 끝났고 이번 발화가
        # 새 도메인·총운·새 풀이 신호 없는 서술형 답변이면 길이와 무관하게 직전 스레드를
        # 잇는다(위 offer-slot의 12자 제한이 문장형 답변 '…웹 서비스인데, 이미 개발은
        # 끝났어'를 NEW로 끊어 too_broad로 빠지던 공백). 시점 슬롯이 아닌 내용 답변이므로
        # drill-down으로 승계한다.
        if (
            state.last_offer
            and not is_direction_q
            and not _offer_new_domain
            and not _FRESH_OVERVIEW_RE.search(text)
            and not _READING_REQUEST_RE.search(text)
        ):
            return self._follow(parent_id, LinkKind.DRILL_DOWN, state)

        # 결론 요구형(P4, 2026-07-14) — "그래서 ~라는 소리야/거야"는 같은 도메인 단어('합격')가
        # 들어 있어도 새 질문이 아니라 직전 분석의 결론 재확인이다. 도메인이 직전과 같거나
        # 미검출일 때만 후속으로 잇는다(다른 주제의 결론 요구는 새 분석 — 4순위로).
        if _CONCLUSION_SEEK_RE.search(text):
            doms = _detect_domains(text)
            if not doms or state.last_intent.domain in doms:
                return self._follow(parent_id, LinkKind.DRILL_DOWN, state)

        # 토픽 연속(2026-06-22) — 활성 스레드(직전 분야 확정)에서 '새 도메인을 안 들고 온' 충분히
        # 구체적인 후속은 직전 분야를 잇는 drill-down으로 본다(예: 관계 풀이 뒤 '주변 사람이야
        # 새로운 사람이야?'). 지시어·도메인 키워드가 없어 NEW로 떨어진 뒤 시점·분야 부재로
        # too_broad 바운스되던 결함 차단 — 기존 intent 분류(_detect_domains) 재사용. 가드: 짧은
        # 반응어('그래?')·새 풀이·리셋 요청('네 사주 봐줘'·'총운 처음부터')은 제외(새 스레드 보존).
        if (
            state.last_intent.domain is not Domain.GENERAL
            and len(compact) >= 12
            and not _detect_domains(text)
            and not _FRESH_OVERVIEW_RE.search(text)
            and not _READING_REQUEST_RE.search(text)
        ):
            return self._follow(parent_id, LinkKind.DRILL_DOWN, state)

        # 4순위 — 새로운 도메인+완결 질문 → 새 스레드 문맥.
        return LinkResult(is_follow_up=False, link_kind=LinkKind.NEW)

    @staticmethod
    def _inherit_after_window(
        parsed: ParsedMessage, prev: IntentJson | None, text: str, today: date,
    ) -> bool:
        """'그 이후 N년은?' 후속이면 직전 창의 끝 다음 해부터 N년(기본 5년)의 절대 연 창을 잡는다.

        직전 창이 개방형(open_when)이면 '몇 년도' 답의 기본 지평(올해부터 5년, 횡재 사건은 10년 —
        `horizon.year_when_span_years`)을 직전 창으로 본다.
        """
        m = _AFTER_WINDOW_RE.fullmatch(text.strip())
        if m is None or prev is None or prev.time_range is None:
            return False
        end_year = _window_end_year(prev.time_range)
        if end_year is None:
            if prev.time_range.type != "open_when":
                return False
            end_year = today.year + year_when_span_years(prev) - 1
        n = int(m.group("n")) if m.group("n") else YEAR_WHEN_SPAN_YEARS
        start = end_year + 1
        new_tr = TimeRange(
            type="absolute", granularity=Granularity.YEAR, start=str(start), end=str(start + n - 1),
        )
        for intent in parsed.intents:
            intent.time_range = new_tr
            intent.time_scope = (
                TimeScope.LONG_TERM if start - today.year >= 3 else TimeScope.MID_TERM
            )
            intent.query_type = prev.query_type
            if intent.domain is Domain.GENERAL:
                intent.domain = prev.domain
            intent.event_key = intent.event_key or prev.event_key
            intent.event_keys = intent.event_keys or list(prev.event_keys)
            intent.overseas_work = intent.overseas_work or prev.overseas_work
            intent.real_estate_deal = intent.real_estate_deal or prev.real_estate_deal
        return True

    @staticmethod
    def _reframe_prev_week(
        parsed: ParsedMessage, prev: IntentJson | None, text: str, today: date,
    ) -> bool:
        """주 틀 정정 후속이면 직전 7일 창을 새 시작 요일 기준 주로 다시 잡는다.

        조건: 후속(prev 존재) + 발화가 7일을 꽉 채우는 요일 범위('일요일부터 토요일까지') +
        발화에 자체 주 지정어('이번 주'·'다음 주')가 없음 + 직전 창이 일 단위 7일 창.
        새 창 = 직전 주 호칭(week_label '이번 주'·'다음 주')을 새 시작 요일 기준으로 다시 센 주.
        호칭이 없으면 직전 창 시작일이 속한 주. 호칭은 그대로 유지한다.

        Returns:
            재조준했으면 True.
        """
        start_wd = week_frame_start_weekday(text)
        if start_wd is None or prev is None or prev.time_range is None:
            return False
        if re.search(r"이번\s*주|다음\s*주|금주", text):
            return False
        ptr = prev.time_range
        if ptr.granularity is not Granularity.DAY or not (ptr.start and ptr.end):
            return False
        try:
            p_start, p_end = date.fromisoformat(ptr.start), date.fromisoformat(ptr.end)
        except ValueError:
            return False
        if (p_end - p_start).days != 6:
            return False
        label_offset = {"이번 주": 0, "다음 주": 7, "다다음 주": 14}.get(ptr.week_label or "")
        if label_offset is not None:
            anchor = today + timedelta(days=label_offset)
        else:
            anchor = p_start
        new_start, new_end = reframe_week(anchor, start_wd)
        week_label = ptr.week_label
        if new_end <= today < p_end:
            # 호칭 기준 주가 이미 다 지났는데 직전 창에는 남은 날이 있었다(일요일에 '이번 주'를
            # 월~일로 되돌리는 경우) — 직전 창과 가장 많이 겹치는 주로 잡고 호칭은 비운다.
            new_start, new_end = new_start + timedelta(days=7), new_end + timedelta(days=7)
            week_label = None
        for intent in parsed.intents:
            if intent.time_range is None:
                continue
            intent.time_range = intent.time_range.model_copy(update={
                "start": new_start.isoformat(), "end": new_end.isoformat(),
                "week_label": week_label,
            })
        return True

    @staticmethod
    def _inherit_best_pick(
        parsed: ParsedMessage, prev: IntentJson | None, link: LinkResult, text: str,
    ) -> bool:
        """택일 창 안의 최상급 선택 후속이면 직전 택일 intent의 창·사건·유형을 잇는다.

        조건: 후속 링크 + 직전 query_type이 DATE_RECOMMENDATION이고 시점 창이 유계(start·end)
        + 이번 턴에 새 도메인·사건이 없음 + 최상급/선택 표지(_BEST_PICK_RE). 조건을 만족하면
        모든 intent를 직전 창으로 덮고 True를 반환한다(시점 출처 메타의 '승계' 근거).
        최상급 표지가 없는 '그럼 언제야?'류는 기존대로 시점-탐색(미승계)으로 남긴다.
        """
        if (
            not link.is_follow_up or prev is None
            or prev.query_type is not QueryType.DATE_RECOMMENDATION
            or prev.time_range is None
            or not (prev.time_range.start and prev.time_range.end)
            or _detect_domains(text)
            or not _BEST_PICK_RE.search(text)
        ):
            return False
        if any(i.event_key is not None and i.event_key != prev.event_key for i in parsed.intents):
            return False
        for intent in parsed.intents:
            intent.query_type = prev.query_type
            intent.domain = prev.domain
            intent.domains = list(prev.domains)
            intent.event_key = prev.event_key
            intent.event_keys = list(prev.event_keys)
            intent.relocation_kind = prev.relocation_kind
            intent.real_estate_deal = prev.real_estate_deal
            intent.time_range = prev.time_range
            intent.time_scope = prev.time_scope
            intent.constraints = prev.constraints.model_copy(deep=True)
        return True

    @staticmethod
    def _follow(parent_id: str, kind: LinkKind, state: ConversationState) -> LinkResult:
        assert state.last_intent is not None
        return LinkResult(
            is_follow_up=True,
            parent_intent_id=parent_id,
            link_kind=kind,
            inherited_domain=state.last_intent.domain,
            inherited_subjects=state.last_intent.subjects,
        )

    # ── T4.2 Entity Tracking + 상태 전이 ─────────────────────────

    def _advance_state(
        self,
        state: ConversationState,
        text: str,
        parsed: ParsedMessage,
        resolution: SubjectResolution,
        time_exclusions: list[TimeExclusion] | None = None,
        own_time: bool = False,
        topic_reset: bool = False,
        today: date | None = None,
        job_context: bool = False,
    ) -> ConversationState:
        """턴 종료 상태 — 엔티티·반복·활성 문맥·배제 시점·시점 출처·사실 원장 갱신.

        today 는 사실 원장의 연도 없는 일정 날짜를 달력으로 환산하는 기준일이다.
        job_context 는 이번 턴 전까지 대화가 직업 이야기였거나 실직 사실이 저장돼 있었는지다
        (일터 낱말 없는 '잘렸다·쫓겨났다'를 직장 이탈 사실로 받는 조건).
        """
        turn = state.turn_no + 1
        intent = parsed.intents[0]
        entities = list(state.entities)

        # 인라인 임시 인물(A6/A7)은 반드시 Entity Tracking 등록 — 누적 참조(F4) 대비.
        known = {e.id for e in entities}
        for s in resolution.subjects:
            if s.kind is SubjectKind.INLINE_TEMP and s.inline_birth is not None:
                eid = s.entity_id or f"temp_{s.inline_birth.date.replace('-', '')}" + (
                    f"_{s.inline_birth.gender or 'u'}".lower()
                )
                if eid not in known:
                    entities.append(TrackedEntity(
                        id=eid, type=EntityType.PERSON, label=s.label,
                        source_turn=turn, source_role="user",
                        attributes={"kind": "inline_temp",
                                    "birth": s.inline_birth.model_dump()},
                    ))
                    known.add(eid)
        # 외부 일정 앵커(C11).
        if intent.time_range is not None:
            for a in intent.time_range.anchor_dates:
                eid = f"anchor_{a.date}"
                if eid not in known:
                    entities.append(TrackedEntity(
                        id=eid, type=EntityType.ANCHOR_DATE, label=a.label,
                        source_turn=turn, source_role="user",
                        attributes={"date": a.date},
                    ))
                    known.add(eid)

        # F7 — 동일 질문 반복 감지(정규화 비교).
        norm = re.sub(r"[\s?.!~ㅋㅎ]", "", text)
        repeat = state.repeat_count + 1 if norm == state.last_question_norm else 0

        # P7 lite — 활성 시점의 출처 메타. 명시 시점이 승계보다 우선하며, 이번 턴이
        # 시점을 못 정했으면 기존 메타 유지(낮은 신뢰 갱신이 상태를 덮지 않게).
        time_meta = state.active_time_meta
        if intent.time_range is not None and intent.time_range.start:
            time_meta = {
                "value": intent.time_range.start,
                "source_turn": turn,
                "resolution_type": "explicit" if own_time else "inherited",
                "confidence": 0.95 if own_time else 0.7,
            }

        # 사실 원장(P0, 2026-07-22) — 이번 턴 사용자 명시 사실 추출·병합(user_explicit만).
        facts = merge_user_facts(
            state, extract_user_facts(text, turn, today, job_context=job_context), topic_reset,
        )

        return state.model_copy(update={
            "turn_no": turn,
            "active_subjects": resolution.subjects,
            "active_topic": intent.domain,
            "active_time_scope": (
                intent.time_range.start if intent.time_range else state.active_time_scope
            ),
            "active_event": intent.event_key or state.active_event,
            "last_intent": intent,
            "repeat_count": repeat,
            "last_question_norm": norm,
            # 반문 턴은 '다시 답할 질문'을 그대로 둔다 — 반문이 거듭돼도 원래 질문을 가리킨다.
            "last_question_text": (
                state.last_question_text
                if intent.dialogue_act == "fact_rebuttal" and state.last_question_text
                else text.strip()[:200]
            ),
            "entities": entities,
            "time_exclusions": (
                time_exclusions if time_exclusions is not None else state.time_exclusions
            ),
            "active_time_meta": time_meta,
            "user_facts": facts,
        })

    # ── T4.5 claim 엔티티(시스템 답변 발) ─────────────────────────

    @staticmethod
    def register_system_results(
        state: ConversationState, summaries: list[ResultSummaryRef]
    ) -> ConversationState:
        """시스템 답변의 명리 판정/이벤트를 엔티티로 등록 — 수 턴 뒤 이의 재검산 대비."""
        entities = list(state.entities)
        known = {e.id for e in entities}
        for idx, s in enumerate(summaries):
            eid = f"claim_t{state.turn_no}_{idx}" if s.kind == "claim" else (
                f"{s.kind}_t{state.turn_no}_{idx}"
            )
            if eid in known:
                continue
            entities.append(TrackedEntity(
                id=eid,
                type=EntityType.CLAIM if s.kind == "claim" else EntityType.EVENT,
                label=s.label,
                source_turn=state.turn_no,
                source_role="assistant",
                attributes={"detail": s.detail},
            ))
        return state.model_copy(update={
            "entities": entities, "last_results": summaries,
        })
