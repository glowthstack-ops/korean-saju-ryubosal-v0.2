"""시점 표현 파서 — 18패턴 (v2.2 Phase 3 T3.7, docs/08 C차원 전수).

실측: extracted_period 누락률 79% — 시점은 대부분 텍스트에서 직접 파싱해야 한다.
C1(무시점)~C18(분석 단위 지정)을 모두 처리하며, 패턴 ID는 docs/08과 동일하게 쓴다.

결정론: 같은 (텍스트, 기준일) → 같은 TimeRange. 기준일(today)은 호출 측이 주입한다.
"""

from __future__ import annotations

import re
from datetime import date, timedelta

from saju_manse_analysis.luck.luck_calendar import luck_month_label, shift_month_label

from saju_manse_core.calendar.lunar_solar_converter import lunar_to_solar
from saju_manse_core.calendar.solar_terms import get_table
from saju_shared_types.intent import (
    AgeRange,
    AnchorDate,
    Granularity,
    LabeledRange,
    TimeConstraintItem,
    TimeConstraintRole,
    TimeRange,
    TimeScope,
)

# C3 일 단위 상대어 — 글피(+3일)까지 사전 등재(docs/08 C3). 어제·그제·그저께(2026-12-03 데굴님
# 실답: "어제 내 운세는 어땠어?"가 시점 미파싱 → 직전 턴의 12월 16일을 승계해 그날로 답함). 사건
# 보고("어제 면접 봤는데 붙을까?")도 그 어제가 시점이다 — 어제 일어난 사건의 결과를 묻는 질문이다.
# 순서가 우선순위다('어제 계약했는데 오늘 운세는?'은 오늘).
_DAY_WORDS = {"오늘": 0, "내일": 1, "모레": 2, "글피": 3, "어제": -1, "그저께": -2, "그제": -2}
#: 낱말 경계 — '엊그제'(며칠 전, 막연)·'그제서야·그제야'(그때에야)는 날짜가 아니다.
_DAY_WORD_RES: dict[str, re.Pattern[str]] = {
    w: re.compile(r"(?<!엊)그제(?!서야|야)" if w == "그제" else (
        r"(?<!엊)그저께" if w == "그저께" else re.escape(w)
    ))
    for w in _DAY_WORDS
}
#: 같은 어휘를 서술 쪽(프롬프트의 날짜 지칭)에서도 쓴다 — 파싱과 서술이 다른 말을 쓰면
#: 사용자가 '모레'라고 물었는데 답은 '2일 뒤'라고 부르는 어긋남이 생긴다(2026-08-06).
DAY_WORD_OFFSETS: dict[str, int] = _DAY_WORDS
# C3.5 요일 — Python weekday()(월=0 … 일=6). '다음주 월요일'은 특정 일운(주 전체 아님).
_WEEKDAYS = {"월": 0, "화": 1, "수": 2, "목": 3, "금": 4, "토": 5, "일": 6}
# C13 인생 단계 어휘. '청년'은 인구통계 용법("청년 대출") 오탐이 잦아 단계 문맥
# 접미(기/때/시절/에)가 붙을 때만 인정한다(_YOUTH_STAGE_RE).
_LIFE_STAGES = {
    "초년": "초년", "중년": "중년", "말년": "말년", "노후": "말년",
    "평생": "평생", "일생": "평생",
}
_YOUTH_STAGE_RE = re.compile(r"청년\s*(?:기|때|시절|에)")
#: C6 '이 해'를 가리키는 표기 — 올해·금년 + 띄어쓰기·축약 변형(2026-11-11 실답: '올한해 난 힘든
#: 운이었을까?'가 시점 미파싱 → too_broad 로 반려). 앞 글자 가드는 '다가올 한 해'·'돌아올 한 해'
#: (앞날을 꾸미는 말)를 올해로 읽지 않기 위한 것이다. '이번 해'는 '이번 해고 통보'·'이번 해외여행'과
#: 동형이라 조사·문장 끝·띄어쓰기가 뒤따를 때만 인정한다.
THIS_YEAR_PATTERN = (
    r"올해|금년|(?<![가-힣])올\s*한\s*해|(?<![가-힣])올핸"
    r"|이번\s*[년연]도|이번\s*해(?=[는엔에의가를]|\s|[?.!,~]|$)"
)
THIS_YEAR_RE = re.compile(THIS_YEAR_PATTERN)
#: C6 '지난 해'(=작년) 변형 — '지지난해'(재작년)·'지난 해외여행'은 제외한다.
LAST_YEAR_RE = re.compile(r"작년|(?<![가-힣])지난해(?!외)|(?<![가-힣])지난\s*한\s*해")

# ── 과거 확인(검증) 질문 표지 — C15 확장(2026-12-07 데굴님 승인) ──────────────
# 사용자는 이미 지난 일을 이 풀이가 짚어 내는지로 서비스를 시험한다. 실측(검증 문형 31개): 연도를
# 말해도 '맞춰봐'가 먼저 걸려 시점을 버리고, 'N년 전'·'2010년대'는 해석하지 못했다.
#: 맞히기 요청 — '맞춰봐·맞혀 볼래·알아맞혀 봐·맞출 수 있어·언제였는지 알아'. '일정에 맞춰
#: 이사'·'맞춰줘' 같은 조정의 '맞춰'는 뒤에 '보다' 요청 꼴이 없어 걸리지 않는다.
PAST_GUESS_MARK_RE = re.compile(
    r"맞[춰혀]\s*(?:봐|볼래|볼\s*수|보세요|보실래|보라)|알아\s*맞[춰혀히추]|맞[출힐]\s*수\s*있"
    r"|언제인지\s*맞|언제였는지\s*(?:알|맞)|몇\s*년도?(?:였는지|인지)\s*(?:알|맞)"
)
#: 드러남 확인 — '그게 사주에 나와?'·'사주에 그런 게 보여?'.
PAST_SHOWN_MARK_RE = re.compile(
    r"사주에(?:도|서)?\s*(?:그런\s*게\s*|그게\s*)?(?:나와|나오|보여|보이|나타나|드러나|있어|있나|있니)"
)
#: 지난 일 전반 — '과거에 있었던 큰 일들'·'지금까지 살면서 큰 사건이 있었던 해'.
_PAST_OPEN_SCOPE_RE = re.compile(
    r"(?:과거|지금까지|그동안|여태|살아오면서|살아온|지나온|살면서)[^.?!]{0,16}"
    r"(?:큰\s*일|큰\s*사건|사건|무슨\s*일|있었던\s*일|일들)"
)
#: 앞날을 묻는 말 — 지난 일 전반 표지가 있어도 이 말이 있으면 과거 확인 질문이 아니다
#: ('지금까지 큰 일 없이 살았는데 앞으로 어떨까').
_FUTURE_ASK_RE = re.compile(
    r"앞으로|향후|이제부터|올해|내년|내후년|[될할올]까|[될할올]지|좋을까|괜찮을까|어떻게\s*(?:해|될)"
)
#: 지난 일을 묻는 의문 어미 — 과거형 음절(종성 ㅆ, '있'·'겠' 제외) 바로 뒤.
_PAST_ASK_TAILS = ("을까", "을지", "는지", "던가", "나요", "어?", "어요?", "니?")
#: C15 표지가 있어도 뒤 규칙이 해석할 시점 표현이 있으면 그 시점이 대상이다.
_C15_OTHER_TIME_RE = re.compile(
    r"\d{2,4}\s*년|\d{1,2}\s*월|작년|재작년|지난\s*(?:해|달|주|\d)|지난[달해주]|저번|올해|금년"
    r"|이번\s*(?:달|해|주)|이달|어제|그제|최근\s*\d"
)
_YEARS_AGO_RE = re.compile(r"(?<!\d)(\d{1,2})\s*년\s*전(?!\s*부터)")
_DECADE_YEARS_RE = re.compile(r"(?<!\d)((?:19|20)?\d0)\s*년대")
#: 1900년대 연도 — 출생 표기('1980년생'·'1980년 11월 22일생')는 제외.
_OLD_YEAR_RE = re.compile(r"(?<!\d)(19\d{2})\s*년(?!\s*대)(?![^.?!,]{0,10}생)")


def is_open_past_scope(text: str) -> bool:
    """지난 일 전반을 묻는 말인가('과거에 있었던 큰 일들 말해줘'). 앞날을 묻는 말이 있으면 제외."""
    return bool(_PAST_OPEN_SCOPE_RE.search(text)) and not _FUTURE_ASK_RE.search(text)


def past_verification_kind(text: str) -> str | None:
    """과거 확인(검증) 질문의 종류 — 'guess'(맞히기)·'shown'(사주에 나오나)·'open'(지난 일 전반).

    Returns:
        해당하면 종류 문자열, 아니면 None. 여러 표지가 겹치면 guess → shown → open 순.
    """
    if PAST_GUESS_MARK_RE.search(text):
        return "guess"
    if PAST_SHOWN_MARK_RE.search(text):
        return "shown"
    if is_open_past_scope(text):
        return "open"
    return None


def asks_about_past(text: str) -> bool:
    """질문이 지난 일을 묻는가 — 과거 확인 표지 또는 과거형 의문 어미('있었을까'·'했는지').

    'N년 전'·'2010년대'를 대상 기간으로 삼을지 가르는 데 쓴다. '3년 전에 시작한 사업이 앞으로
    잘될까'·'3년 전에 헤어진 사람과 다시 만날 수 있을까'의 'N년 전'은 배경이지 대상이 아니다.
    """
    if past_verification_kind(text) is not None or "어땠" in text:
        return True
    for i, ch in enumerate(text):
        if _is_past_syllable(ch) and text[i + 1:i + 5].lstrip().startswith(_PAST_ASK_TAILS):
            return True
    return False


def _explicit_past_range(text: str, today: date) -> tuple[str, str, str] | None:
    """지난 시점 표현 → (시작 연도, 끝 연도, type). 'N년 전'·'2010년대'·'1998년'.

    C6(20NN년)·작년·재작년은 기존 규칙이 맡는다. 여기는 그 규칙들이 못 읽던 표현만 다룬다.
    """
    m = _YEARS_AGO_RE.search(text)
    if m and 1 <= int(m.group(1)) <= 90:
        y = str(today.year - int(m.group(1)))
        return y, y, "relative"
    m = _DECADE_YEARS_RE.search(text)
    if m:
        raw = m.group(1)
        if len(raw) == 2:  # '90년대'·'10년대' — 올해보다 뒤가 되는 십년대는 1900년대로 읽는다.
            lo = 2000 + int(raw)
            if lo > today.year:
                lo -= 100
        else:
            lo = int(raw)
        if lo <= today.year:
            return str(lo), str(min(lo + 9, today.year)), "absolute"
    m = _OLD_YEAR_RE.search(text)
    if m:
        return m.group(1), m.group(1), "absolute"
    return None
#: C14 대운 단위 — 지금·이번·다음 대운, 대운 교운·교체(2026-10-29: '지금 대운은 어때요?'가
#: 시점 미파싱 → too_broad 로 반려되던 결함 — '지금·요즘' 추가, '대운이 언제 바뀌어요?' 포함).
DAEWOON_UNIT_RE = re.compile(
    r"(다음|이번|현재|지금|요즘)\s*(?:의\s*)?대운|대운\s*교운|대운\S{0,3}\s*(?:언제\s*)?(?:바뀌|교체)"
)
#: C14b '대운이 언제 들어오나요'·'좋은 대운은 언제' — 대운을 '좋은 운'으로 보고 시기를 묻는 질문
#: (2026-10-29 대운 강의 대조). 월 단위 시기 탐색으로 빠지던 결함 → 평생 스캔(전 대운 역할 흐름)으로
#: 보낸다. 이번·다음·지금 대운(C14)이 먼저 잡히므로 여기 오지 않는다.
#: '역마대운이 들어오는 시기'처럼 신살·간지가 앞에 붙은 '○○대운'은 낱말 '대운'이 아니다 — 한글 뒤의
#: 대운은 제외(2026-10-30 점검: 오해 교정 지시가 잘못 붙던 사례).
#: 2026-12-11 — '좋은 대운'만으로 걸리던 것을 시기 표지가 뒤따를 때로 좁혔다. '좋은 대운이라는데 왜
#: 이렇게 힘들까요?'가 '대운이 언제 오나' 질문으로 분류돼 평생 창과 오해 교정 지시를 받던 결함.
DAEWOON_WHEN_RE = re.compile(
    r"언제\s*(?:쯤\s*)?대운"
    r"|(?<![가-힣])대운\S{0,3}\s*(?:언제|들어오|들어와|오나|와요|올까|오는)"
)
#: '맞는(좋은) 운이라는데 왜 힘든가' 질문(2026-12-11 대운 변화 강의 대조) — 좋은 운이라는 전제와
#: 힘듦·막힘 표지가 한 문장에 함께 있을 때. 채팅이 지시문·사실 블록을 붙인다.
#: 전제는 전해 들은 말·지금 상태 꼴('~라는데·~다던데·~인데')로만 잡는다 — '운이 좋은 날에
#: 계약하면 안 되나요' 같은 택일 질문이 걸리지 않게.
GOOD_LUCK_HARD_RE = re.compile(
    r"(?:(?:좋은\s*(?:대운|운)|(?:용신|희신)\s*운).{0,12}?(?:는데|던데|다고|라고|이래|다며|면서|인데)"
    r"|(?<![가-힣])운이?\s*좋(?:다는데|다던데|다고|대는데|다며|다면서|은데))"
    r".{0,30}?(?:왜|힘들|힘든|안\s*풀|막히|막혀|밀려|잘렸|잘리|안\s*되|안\s*돼|나빠|배신)"
)
#: '운이 바뀌는(좋아지는) 신호인가·그때 무엇을 하나' 질문(2026-12-11) — 낱말 '운'(대운·세운·행운 등
#: 한글 뒤의 운 제외)이 바뀌다·좋아지다·풀리다와 만나고, 신호·준비를 묻는 표지가 있을 때. '언제'가
#: 있으면 시기 질문이고('운이 언제 좋아져요'), '좋아지려면'은 개운 질문이라 대상이 아니다.
LUCK_SHIFT_RE = re.compile(
    r"(?<![가-힣])운(?:이|은|도)?\s*(?:바뀌|바뀔|바뀐|좋아지(?!려면)|좋아질|좋아진|풀리|풀릴|트이|트일)"
)
_LUCK_SHIFT_ASK_RE = re.compile(
    r"신호|징조|조짐|건가|걸까|것인가|건지|준비|뭘|무엇을|무얼|어떻게\s*해야|해야\s*(?:하|할|돼|되)"
)

#: '겪은 일이 대운 때문인가' 질문(2026-12-11 실로그 "갑자기 직장을 잃었는데 대운때문일까?") —
#: 낱말 '대운'이 때문·탓·영향과 만날 때. '대운 영향을 받는 시기는 언제'처럼 시기를 묻는 말은 뺀다.
DAEWOON_CAUSE_RE = re.compile(
    r"대운\s*(?:이|의|이\s*바뀌어서|이\s*바뀐)?\s*(?:때문|탓|영향)"
    r"|(?:때문|탓)[^.?!\n]{0,8}대운\s*(?:인가|일까|이야|인지|이에요|인가요|일까요)"
    r"|대운\s*이?\s*바뀌어서?\s*(?:그런|그래|이런|이래)"
)


def is_daewoon_when_question(text: str) -> bool:
    """대운을 '좋은 운'으로 보고 그 시기를 묻는 질문인가(이번·다음·지금 대운 단위 질문 제외)."""
    return bool(DAEWOON_WHEN_RE.search(text)) and not DAEWOON_UNIT_RE.search(text)


def is_good_luck_hard_question(text: str) -> bool:
    """'좋은 운(대운·용신운)이라는데 왜 힘든가' 꼴의 질문인가."""
    return bool(GOOD_LUCK_HARD_RE.search(text))


def is_daewoon_cause_question(text: str) -> bool:
    """'겪은 일이 대운 때문(탓·영향)인가'를 묻는 질문인가('언제' 시기 질문 제외)."""
    return bool(DAEWOON_CAUSE_RE.search(text)) and "언제" not in text


def is_luck_shift_question(text: str) -> bool:
    """'운이 바뀌는(좋아지는) 신호인가·그때 무엇을 하나' 꼴의 질문인가('언제' 시기 질문 제외)."""
    return bool(
        LUCK_SHIFT_RE.search(text) and _LUCK_SHIFT_ASK_RE.search(text) and "언제" not in text
    )
#: 단계별 (시작나이, 끝나이) — 근묘화실(연주=초년·월주=청년·일주=중년·시주=말년)
#: 4분법을 100세 시대 기준으로 재조정한 현대 명리 통용 경계(2026-08-07 데굴님 확정).
#: '평생'=출생~100세. chat의 전 생애 스캔 창·100세 상한이 이 표를 공유한다.
LIFE_STAGE_AGE_RANGES: dict[str, tuple[int, int]] = {
    "초년": (0, 25), "청년": (26, 50), "중년": (51, 75), "말년": (76, 100),
    "평생": (0, 100),
}
_HALF = {"상반기": ("01", "06"), "하반기": ("07", "12")}
# C7b 계절 — 절기 기준 석 달(寅卯辰=봄·巳午未=여름·申酉戌=가을·亥子丑=겨울). 월 라벨이
# 절기 월운(YYYY-MM)이라 양력 통념(겨울=12~2월)이 아니라 절기 월로 잡는다(2026-09-23 데굴님
# 승인 — '올 겨울 작업 수주가 잘될까?'가 시점 미파싱→too_broad로 바운스되던 결함).
# 값 = 계절 첫 절기월 숫자(라벨 기준). 겨울은 11월 시작이라 익년 1월까지 연도를 넘는다.
_SEASON_START_MONTH = {"봄": 2, "여름": 5, "가을": 8, "겨울": 11}
# 수식어(올/이번/내년/작년/지난/다음/오는/다가오는) + 계절어. '봄'은 동사 명사형('사주 봄')과
# 동형이라 수식어 없이 단독이면 조사·접미(철/에/엔/은/는/까지/부터/동안/쯤)가 붙을 때만 인정.
_SEASON_RE = re.compile(
    r"(올해|올|이번|금년|내년|작년|지난|다가오는|오는|다음)?\s*(봄|여름|가을|겨울)"
    r"(철|에|엔|은|는|까지|부터|동안|쯤|경|이|의)?"
)


def _season_range(text: str, this_month: str) -> tuple[str, str] | None:
    """계절어를 절기 월 라벨 구간(start, end)으로 푼다(C7b). 없으면 None.

    연도 결정은 오늘의 절기 달(this_month) 기준으로, 그 해 계절이 '이전/진행/종료' 어느
    상태인지 본다. 겨울은 11·12·익년 1월이라 1월이면 진행 중인 겨울의 시작 연도는 전년.
    올/이번/금년=그 해 계절(지났어도 회고), 내년=+1, 작년=−1, 지난=가장 최근에 끝난 계절,
    다음/오는/다가오는·무수식=아직 오지 않았거나 진행 중이면 그 해, 끝났으면 다음 해.
    """
    m = _SEASON_RE.search(text)
    if m is None:
        return None
    qualifier, season, suffix = m.group(1), m.group(2), m.group(3)
    if season == "봄" and qualifier is None and suffix is None:
        return None
    # 특정 월('겨울 12월에')이 함께 있으면 더 좁은 월 규칙(C5)에 양보한다.
    if re.search(r"(?<![\d/\-])\d{1,2}\s*월", text):
        return None
    cy, cm = int(this_month[:4]), int(this_month[5:7])
    first = _SEASON_START_MONTH[season]
    if season == "겨울":
        base = cy - 1 if cm == 1 else cy
        state = "in" if cm in (11, 12, 1) else "before"
    else:
        base = cy
        last = first + 2
        state = "before" if cm < first else ("in" if cm <= last else "after")
    if qualifier in ("올해", "올", "이번", "금년"):
        year = base
    elif qualifier == "내년":
        year = base + 1
    elif qualifier == "작년":
        year = base - 1
    elif qualifier == "지난":
        year = base if state == "after" else base - 1
    elif qualifier in ("다음", "오는", "다가오는"):
        year = base if state == "before" else base + 1
    else:
        year = base + 1 if state == "after" else base
    start = f"{year}-{first:02d}"
    return start, shift_month_label(start, 2)
# C5b 슬래시/대시 날짜 — "6/17", "6-17", "2026-06-17"(선택 연도). 뒤에 숫자·구분자가
# 이어지거나(긴 수열) 기간·범위 단위(월/년/주/개월/시간/살/분/초/%)가 붙으면 제외해
# "8-10월"(월 범위)·"3-4년" 등 오인을 막는다. 일(日)·'에'·'이후/부터'는 허용.
_SLASH_DATE_RE = re.compile(
    r"(?:(20\d{2})\s*[/\-.]\s*)?(\d{1,2})\s*[/\-]\s*(\d{1,2})"
    r"(?![\d/\-.])(?!\s*(?:월|년|주|개월|시간|살|분|초|%))"
    r"\s*(이후로?|부터)?"
)
# 과거시제 표지 — 있으면 연도 미지정 과거 날짜를 '내년 택일'로 밀지 않고 그 해(과거)로 둔다
# ("6/17에 계약했는데" → 2026-06-17). 미래 택일("7월 4일 이사하려고")은 표지가 없어 영향 없음.
# 과거 관형형 서술('넣은 건 6월 17일이야'·'계약한 게 5월 3일')도 과거로 본다(2026-09-06).
# '어땠어'·'좋았어'·'어떻게 됐나'(2026-12-03 실답: "12월 2일 운세는 어땠어?"가 과거 표지를 못
# 찾아 2027-12-02 로 넘어감). 어미를 한정해 '좋았으면·됐으면'(소원·가정)은 빼고, 대화 맞장구
# '알았어'·'됐어(그만)'·'됐고'는 앞 말을 받는 말이라 뺀다.
_PAST_TENSE_RE = re.compile(
    r"했|찍었|샀|봤|갔|왔|였|었[어은는을다나]|땠|(?<!알)았[어나는다지고]|됐[나는지]"
    r"|지났|끝났|난\s*뒤|[가-힣][은ㄴ]\s*(?:건|게|거)\b"
)

# ── 날짜가 걸린 문장 기준의 과거·계획 판정(2026-11-21 데굴님 실답) ─────────────────────
# 실답 결함: 11월 21일에 "오늘 집이 팔렸어. 2월 12일 정도 이사를 해야해. … 좋은 선택일까?"를 묻자
# 대상 시점이 오늘로 잡히고(사건 보고 문장의 '오늘'이 계획 날짜를 이김), 같은 계열로 "집 계약했어.
# 2월 12일에 이사해야 해"는 앞 문장의 '했'이 날짜를 과거(2026-02-12)로 고정해 회고 모드로 답했다.
# 과거 표지는 날짜가 든 문장 안에서 먼저 보고, 그 문장에 계획·미래 표지가 있으면 다른 문장의 과거
# 표지를 쓰지 않는다. 그 문장에 어느 표지도 없으면 뒤 문장의 과거 표지만 인정한다('3월 5일 말이야.
# 그날 왜 힘들었을까') — 앞 문장은 배경 보고다.
_SENT_BOUNDARY_RE = re.compile(r"[.!?？。\n]+")
_RIEUL_JONG = 8  # 한글 음절 종성 인덱스 — ㄹ('할까·될까·좋을까'의 앞 음절 받침)
_PLAN_MARKER_RE = re.compile(
    r"해야|하려|려고|려는|려면|예정|계획|고\s*싶|할\s*거|할게|할\s*생각|해도\s*[될돼되]|수\s*있을"
)
#: 연도를 따로 말한 표현 — 있으면 연도 없는 달·반기를 다음 해로 넘기지 않는다.
_YEAR_WORD_RE = re.compile(r"작년|지난\s*해|재작년|전년|후년")
#: 연도 없이 말한 달·반기가 이만큼(개월)보다 오래 지났으면 다가올 해로 읽는다(계획·과거 표지가
#: 없는 중립 문장 한정 — 2026-11-21 데굴님 승인). 6월의 '5월은 어때?'는 올해 5월 그대로다.
_NEUTRAL_PAST_MONTH_GRACE = 3
#: 사건 보고 절의 시점어 — 이 말 뒤에 완료형 서술이 오면 그 절의 시점은 사건이 일어난 때다.
_EVENT_TIME_RE = re.compile(r"오늘|어제|그저께|그제|방금|아까|이번\s*주|지난\s*주")
#: 소원·가정형('됐으면 좋겠는데') — 완료 보고가 아니다.
_EVENT_WISH_RE = re.compile(r"[가-힣]으면")
#: 완료형 서술 뒤에 붙는 종결·연결 어미(긴 것부터 견준다).
_EVENT_DONE_ENDINGS: tuple[str, ...] = (
    "습니다", "어요", "네요", "거든", "는데", "지만", "어서", "으니", "더니",
    "어", "다", "네", "지", "죠", "음", "고",
)
#: 근사 날짜 표지 — '2월 12일 정도·쯤·무렵'은 그 날 하루가 아니라 그 무렵이다.
_APPROX_DATE_RE = re.compile(
    r"\s*(?:정도|쯤|무렵|즈음|전후|경(?=에|으로|쯤|\s|[,.?!]|$)|께(?=에|로|\s|[,.?!]|$))"
)


def _year_stated(text: str) -> bool:
    """발화가 연도를 따로 말했는가(2027년·내년·올해·작년 …)."""
    return bool(
        re.search(r"20\d{2}\s*년", text) or "내년" in text
        or THIS_YEAR_RE.search(text) or _YEAR_WORD_RE.search(text)
    )


def _sentence_bounds(text: str, pos: int) -> tuple[int, int]:
    """pos 가 속한 문장의 (시작, 끝) — 문장 부호·줄바꿈으로 가른다."""
    start = 0
    for m in _SENT_BOUNDARY_RE.finditer(text):
        if m.start() >= pos:
            return start, m.start()
        start = m.end()
    return start, len(text)


def _has_plan_marker(sent: str) -> bool:
    """문장에 계획·미래 표지가 있는가 — '해야·하려고·예정' 또는 '-ㄹ까'(할까·될까·좋을까).

    '-ㄹ까'는 받침 ㄹ 음절 + '까'로 본다. 이유의 '~니까'는 앞 음절에 받침이 없어 걸리지 않고,
    조사 '까지'('9월까지'·'12일까지')는 뒤에 '지'가 와서 뺀다.
    """
    if _PLAN_MARKER_RE.search(sent):
        return True
    for i in range(len(sent) - 1):
        ch = sent[i]
        if (
            sent[i + 1] == "까" and sent[i + 2 : i + 3] != "지"
            and "가" <= ch <= "힣" and (ord(ch) - 0xAC00) % 28 == _RIEUL_JONG
        ):
            return True
    return False


def _past_context(text: str, pos: int | None = None) -> bool:
    """시점 표현(pos)에 걸리는 과거 시제 표지가 있는가.

    Args:
        text: 발화 본문.
        pos: 시점 표현의 시작 위치. None 이면 본문 전체에서 찾는다(종전 동작).

    Returns:
        그 문장 안에 과거 표지가 있으면 True. 그 문장에 계획·미래 표지가 있으면 False(다른 문장의
        과거 표지는 배경 보고다). 둘 다 없으면 뒤 문장의 과거 표지 여부.
    """
    if pos is None:
        return bool(_PAST_TENSE_RE.search(text))
    start, end = _sentence_bounds(text, pos)
    sent = text[start:end]
    if _PAST_TENSE_RE.search(sent):
        return True
    if _has_plan_marker(sent):
        return False
    return bool(_PAST_TENSE_RE.search(text[end:]))


def _past_period_roll(
    text: str, pos: int, end_label: str, this_month: str, *, explicit_year: bool
) -> int:
    """연도 없이 말한 달·반기가 이미 지났을 때 다음 해로 넘길 해 수(0 또는 1).

    Args:
        text: 발화 본문.
        pos: 그 표현의 시작 위치(과거·계획 표지는 이 문장 기준).
        end_label: 올해로 읽었을 때 그 구간의 마지막 달 라벨(YYYY-MM).
        this_month: 오늘이 속한 절기월 라벨(YYYY-MM).
        explicit_year: 연도를 말했는가(연도·내년·올해·작년 등) — 말했으면 넘기지 않는다.

    Returns:
        과거 표지가 걸리면 0(회고). 계획·미래 표지가 있으면 1. 중립이면 지난 지
        `_NEUTRAL_PAST_MONTH_GRACE` 개월 이내는 0, 그보다 오래 지났으면 1.
    """
    if explicit_year or end_label >= this_month:
        return 0
    if _past_context(text, pos):
        return 0
    start, end = _sentence_bounds(text, pos)
    if _has_plan_marker(text[start:end]):
        return 1
    months_ago = (
        (int(this_month[:4]) - int(end_label[:4])) * 12
        + int(this_month[5:7]) - int(end_label[5:7])
    )
    return 1 if months_ago > _NEUTRAL_PAST_MONTH_GRACE else 0


def _event_report_end(sent: str) -> int | None:
    """문장 안 '사건 시점어 + 완료형 서술'이 끝나는 위치(없으면 None).

    완료형 서술 = 과거 선어말어미가 축약된 음절(했·됐·렸·았 …) + 종결·연결 어미. 소원·가정형
    ('됐으면 좋겠는데')은 보고가 아니다.
    """
    m = _EVENT_TIME_RE.search(sent)
    if m is None or _EVENT_WISH_RE.search(sent):
        return None
    for i in range(m.end(), len(sent)):
        if not _is_past_syllable(sent[i]):
            continue
        for ending in _EVENT_DONE_ENDINGS:
            if sent.startswith(ending, i + 1):
                return i + 1 + len(ending)
    return None


def strip_event_report_clauses(text: str) -> str:
    """사건 보고 절('오늘 집이 팔렸어'·'어제 계약했는데')을 뺀 본문.

    보고 절의 시점어는 사건이 일어난 때이지 질문이 묻는 때가 아니다. 문장 머리부터 완료형 서술이
    끝나는 곳까지를 지운다 — 연결 어미로 이어진 뒷부분('… 계약했는데 3월에 이사하려고')은 남는다.
    """
    out: list[str] = []
    start = 0
    for m in [*_SENT_BOUNDARY_RE.finditer(text), None]:
        end = m.start() if m is not None else len(text)
        sent = text[start:end]
        cut = _event_report_end(sent)
        out.append(" " * cut + sent[cut:] if cut is not None else sent)
        if m is None:
            break
        out.append(m.group(0))
        start = m.end()
    return "".join(out)


# ── C5d 복수 명시 일자 · 일 범위(2026-10-02 데굴님 승인) ─────────────────────────────
# 실답 결함: 택일 답 뒤 "10월 7일과 9일은 어때?"가 C5b 첫 매치(10-07) 하나로만 파싱되어 9일이
# 입력에서 통째로 사라지고, LLM 이 "9일 세부 정보는 제공되지 않았다"고 답했다. 다중 월
# ("8월과 10월")은 min~max 스팬 선례가 있는데 다중 일은 없었다.
#   ① 목록형: "10월 7일과 9일", "10월 7일, 9일", "7일이랑 9일", "8월 31일 … 9월 30일", "10/7과 10/9"
#      → TimeRange(start=min, end=max, dates=[…])  — 사이 날은 대상이 아니다.
#   ② 범위형: "10월 7일부터 9일까지", "7일~9일", "10월 7일에서 9일 사이"
#      → TimeRange(start=d1, end=d2) — dates 는 비움(연속 창).
# 월 생략 날의 달은 직전 명시 달을 잇고, 전부 생략이면 C5c 와 같은 규칙(이번 달/다음 달 접두,
# 아니면 가장 가까운 유효 미래 달)로 푼다. 연도 생략은 C5b 와 같다(지난 날짜면 내년, 과거시제면
# 그대로). 2개 미만이면 None 을 돌려 C5b/C5c 가 그대로 처리한다.
_MD_FULL_RE = re.compile(r"(?:(20\d{2})\s*년\s*)?(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일")
_DAY_LIST_SEP = r"(?:과|와|이랑|랑|하고|및|그리고|,|·)"
_DAY_RANGE_SEP = r"(?:부터|에서|~|∼|-|—)"
_BARE_DAY_CONT_RE = re.compile(
    r"\s*" + _DAY_LIST_SEP + r"\s*(?:(\d{1,2})\s*월\s*)?(?<!\d)(\d{1,2})\s*일"
    r"(?!\s*(?:동안|간|씩|마다|내|후|전|째|이내|안에))"
)
_DAY_RANGE_TAIL_RE = re.compile(
    r"\s*" + _DAY_RANGE_SEP + r"\s*(?:(\d{1,2})\s*월\s*)?(?<!\d)(\d{1,2})\s*일\s*(?:까지|사이)?"
)
_BARE_DAY_HEAD_RE = re.compile(
    r"(?:(이번\s*달|이달|다음\s*달|오는)\s*)?(?<!\d)(\d{1,2})\s*일(?=\s*(?:" + _DAY_LIST_SEP
    + r"|" + _DAY_RANGE_SEP + r")\s*(?:\d{1,2}\s*월\s*)?\d{1,2}\s*일)"
)
_MULTI_DAY_MAX = 4


def _nearest_month_day(dy: int, today: date, prefix: str, past_ok: bool) -> date | None:
    """월 생략 날(C5c 규칙) — 접두(이번 달/다음 달) 고정, 아니면 가장 가까운 유효 미래 달."""
    if prefix in ("이번달", "이달"):
        offsets = [0]
    elif prefix == "다음달":
        offsets = [1]
    else:
        offsets = [0, 1, 2]
    for off in offsets:
        yy = today.year + (today.month - 1 + off) // 12
        mm = (today.month - 1 + off) % 12 + 1
        try:
            cand = date(yy, mm, dy)
        except ValueError:
            continue
        if past_ok or prefix in ("이번달", "이달") or cand >= today:
            return cand
    return None


def _shift_year(d: date, years: int) -> date | None:
    """같은 달·일의 다른 해 날짜(2월 29일처럼 그 해에 없으면 None)."""
    try:
        return date(d.year + years, d.month, d.day)
    except ValueError:
        return None


def _roll_future(
    d: date, today: date, year_explicit: bool, text: str, pos: int | None = None
) -> date:
    """연도 미지정 'N월 N일'의 해를 정한다(C5b·C5d·C11).

    - 명시 연도·'내년' → 그대로(d 는 올해 또는 '내년' 기준 해).
    - 과거 표지 → 지난 날짜는 그대로, 아직 오지 않은 날짜는 그 날과 한 해 전 중 가까운 쪽.
    - 날짜가 든 문장에 계획·미래 표지('하려고·할까·해야') → 지난 날짜만 내년으로(택일 의도).
    - 둘 다 없는 중립 문장 → 오늘 전후로 가장 가까운 그 날짜, 같은 거리면 다가오는 쪽
      (2026-12-03 데굴님 "현재시점 전후로 가장 가까운 12월 2일" — 종전엔 12월 3일의 '12월 2일
      운세 알려줘'가 364일 뒤인 2027-12-02 로 넘어갔다).

    pos(날짜 표현 위치)를 주면 과거·계획 표지는 그 문장 기준으로 본다(`_past_context`).
    """
    if year_explicit or "내년" in text:
        return d
    cands = [c for c in (_shift_year(d, -1), d, _shift_year(d, 1)) if c is not None]
    if _past_context(text, pos):
        # 지난 날짜는 올해 그대로(내년으로 넘기지 않는다). 아직 오지 않은 날짜는 앞뒤로 가장 가까운
        # 쪽 — 1월의 '12월 30일 운세 어땠어?'는 지난 12월, 6월 26일의 '7월 4일에 이사가게
        # 되었어'(결정의 과거형)는 다가오는 7월.
        if d <= today:
            return d
        return min((c for c in cands if c <= d), key=lambda c: abs((c - today).days))
    if pos is None:
        plan = _has_plan_marker(text)
    else:
        start, end = _sentence_bounds(text, pos)
        plan = _has_plan_marker(text[start:end])
    if plan:
        return d if d >= today else (_shift_year(d, 1) or d)
    return min(cands, key=lambda c: (abs((c - today).days), c < today))


def parse_multi_day(
    text: str, today: date, hour_level: bool = False, urgency: str | None = None
) -> tuple[TimeRange, TimeScope] | None:
    """C5d — 복수 명시 일자(목록) 또는 일 범위를 파싱한다. 해당 없음·날짜 2개 미만이면 None.

    Args:
        text: 사용자 발화 원문.
        today: 기준일.
        hour_level: C17 시간대 요청 동반 여부(granularity HOUR).
        urgency: C16 즉시성.

    Returns:
        (TimeRange, TimeScope) 또는 None. 목록형은 ``dates`` 에 날짜 전부(최대 4), 범위형은
        start~end 만.
    """
    base_year = today.year + (1 if "내년" in text else 0)
    gran = Granularity.HOUR if hour_level else Granularity.DAY

    def _mk(d_list: list[date], is_range: bool) -> tuple[TimeRange, TimeScope]:
        ds = sorted(set(d_list))
        return TimeRange(
            type="absolute", granularity=gran,
            start=ds[0].isoformat(), end=ds[-1].isoformat(),
            dates=[] if is_range else [d.isoformat() for d in ds[:_MULTI_DAY_MAX]],
            urgency=urgency,
        ), TimeScope.SHORT_TERM

    # ① 'N월 D일' 명시 매치 전부 + 각 매치 뒤의 월 생략 연속('과 9일', ', 11일') / 범위 꼬리.
    fulls = list(_MD_FULL_RE.finditer(text))
    if fulls:
        found: list[date] = []
        year_explicit = any(m.group(1) for m in fulls)
        range_pair: tuple[date, date] | None = None
        for m in fulls:
            yr = int(m.group(1)) if m.group(1) else base_year
            mo = int(m.group(2))
            try:
                head = date(yr, mo, int(m.group(3)))
            except ValueError:
                continue
            found.append(head)
            pos = m.end()
            rt = _DAY_RANGE_TAIL_RE.match(text, pos)
            if rt and range_pair is None and len(fulls) == 1:
                mo2 = int(rt.group(1)) if rt.group(1) else mo
                tail: date | None
                try:
                    tail = date(yr, mo2, int(rt.group(2)))
                except ValueError:
                    tail = None
                if tail is not None and tail > head:
                    range_pair = (head, tail)
                    break
            cur_mo = mo
            while True:
                ct = _BARE_DAY_CONT_RE.match(text, pos)
                if not ct:
                    break
                if ct.group(1):  # 'N월 D일'이 이어지면 다음 full 매치가 처리한다
                    break
                try:
                    found.append(date(yr, cur_mo, int(ct.group(2))))
                except ValueError:
                    pass
                pos = ct.end()
        if range_pair is not None:
            a, b = range_pair
            a2 = _roll_future(a, today, year_explicit, text, fulls[0].start())
            delta = (b - a).days
            return _mk([a2, a2 + timedelta(days=delta)], is_range=True)
        uniq = sorted(set(found))
        if len(uniq) >= 2:
            # 가장 이른 날이 지났고 연도 미지정이면 전부 한 해 뒤로(한 질문의 날짜는 같은 해 의도).
            _pos = fulls[0].start()
            shifted = _roll_future(uniq[0], today, year_explicit, text, _pos)
            if shifted != uniq[0]:
                uniq = [_roll_future(d, today, year_explicit, text, _pos) for d in uniq]
            return _mk(uniq, is_range=False)
        return None

    # ② 슬래시 날짜 복수("10/7과 10/9").
    slashes = [m for m in _SLASH_DATE_RE.finditer(text)]
    if len(slashes) >= 2:
        found = []
        year_explicit = any(m.group(1) for m in slashes)
        for m in slashes:
            yr = int(m.group(1)) if m.group(1) else base_year
            try:
                found.append(date(yr, int(m.group(2)), int(m.group(3))))
            except ValueError:
                continue
        uniq = sorted(set(found))
        if len(uniq) >= 2:
            _pos = slashes[0].start()
            if _roll_future(uniq[0], today, year_explicit, text, _pos) != uniq[0]:
                uniq = [_roll_future(d, today, year_explicit, text, _pos) for d in uniq]
            return _mk(uniq, is_range=False)
        return None

    # ③ 월 전부 생략 — "7일이랑 9일은", "7일부터 9일까지"(C5c 달 규칙).
    hm = _BARE_DAY_HEAD_RE.search(text)
    if not hm:
        return None
    prefix = (hm.group(1) or "").replace(" ", "")
    past_ok = _past_context(text, hm.start())
    bare_head = _nearest_month_day(int(hm.group(2)), today, prefix, past_ok)
    if bare_head is None:
        return None
    pos = hm.end()
    rt = _DAY_RANGE_TAIL_RE.match(text, pos)
    if rt and not rt.group(1):
        try:
            bare_tail = date(bare_head.year, bare_head.month, int(rt.group(2)))
        except ValueError:
            return None
        if bare_tail > bare_head:
            return _mk([bare_head, bare_tail], is_range=True)
        return None
    found = [bare_head]
    while True:
        ct = _BARE_DAY_CONT_RE.match(text, pos)
        if not ct or ct.group(1):
            break
        try:
            found.append(date(bare_head.year, bare_head.month, int(ct.group(2))))
        except ValueError:
            pass
        pos = ct.end()
    uniq = sorted(set(found))
    return _mk(uniq, is_range=False) if len(uniq) >= 2 else None


#: 주 틀 식별자 — 일요일~토요일(로또 판매 회차·사용자 지정).
WEEK_FRAME_SUN_SAT = "sun_sat"

#: 가능성·확률·운 뒤의 정도 표현 — '가능성이 높은 달·날·해' 꼴의 앞부분(달·날·해 표지가 같이 쓴다).
_LIKELY_UNIT = r"(?:가능성|확률|운)\S{0,2}\s*(?:가장\s*|제일\s*)?(?:높은|큰|많은|강한|센|좋은)\s*"
#: 개방형 '몇 년도' 시점 탐색(2026-10-28) — "몇년도에 있어?", "어느 해에", "몇 년쯤". '몇 년' 단독
#: ("몇 년 걸릴까")은 기간이라 제외한다. 파서(Q3)·horizon(5년 창)·시점 파서가 공유한다.
#: 해를 고르는 꾸밈 꼴(2026-12-21 실답: 12개월 달 질문 뒤 "그럼 횡재운이 있는 해는 있어?"가 어느
#: 표지에도 걸리지 않아 직전 12개월 창을 이어받고 달로 답했다) — 달 쪽 `MONTH_GRAN_RE` 의 '~는 달'·
#: '가능성이 높은 달'과 같은 문형이다. '해'는 '해결·해외·해도(하다)'와 겹치므로 ① 뒤에 찾는 말
#: (있어·언제·알려줘 …)이 오거나 ② '~는 해는?'으로 문장이 끝날 때만 받는다. '내년은 좋은 해야?'·
#: '올해는 돈 들어오는 해인가요'(서술어 꼴)는 이미 시점이 있는 평가 질문이라 받지 않는다.
_YEAR_PICK_SEEK = r"(?:있|없|언제|알려|말해|짚어|골라|꼽|뽑|찾아|궁금|몇)"
_YEAR_PICK_PART = (
    rf"(?:[가-힣]{{1,6}}[는할될]\s*|좋은\s*|유리한\s*|{_LIKELY_UNIT})(?:해|년도|연도)"
    rf"(?:(?:가|는|를|도|에|엔|에는|만)?\s*{_YEAR_PICK_SEEK}|(?:는|가)\s*요?\s*[?]*\s*$)"
)
YEAR_WHEN_RE = re.compile(
    r"몇\s*년도|몇\s*년(?:에|쯤|도에|이|인지|일지)|어느\s*(?:해|연도|년도)|어떤\s*해"
    rf"|{_YEAR_PICK_PART}"
)
_SUNDAY = 6  # Python weekday()
# 로또 — 일요일~토요일 저녁 판매분을 토요일 저녁에 추첨한다. 주 단위 표현은 이 회차 단위로 읽는다.
# 연금복권 등 다른 복권은 추첨 요일이 달라 대상이 아니다.
_LOTTO_RE = re.compile(r"로또")
_WEEKDAY_RANGE_RE = re.compile(
    r"([월화수목금토일])요일\s*(?:부터|에서|~|-|–)\s*([월화수목금토일])요일(?:\s*까지)?"
    # 줄임 표기 '일~토'·'월-금' — 기호 구분자만, 앞이 숫자·한글이면 제외('7일~토', '3월~5월').
    r"|(?<![0-9가-힣])([월화수목금토일])\s*[~\-–]\s*([월화수목금토일])(?=\s|로|까지|요일|$)"
)


def _weekday_range_match(text: str) -> tuple[int, int] | None:
    """요일 범위 표현의 (시작 요일, 끝 요일) — 정식('일요일부터 토요일')·줄임('일~토') 공용."""
    m = _WEEKDAY_RANGE_RE.search(text)
    if m is None:
        return None
    first, second = (m.group(1), m.group(2)) if m.group(1) else (m.group(3), m.group(4))
    return _WEEKDAYS[first], _WEEKDAYS[second]


def _week_word(text: str) -> tuple[int, str] | None:
    """주 지정어 → (일 오프셋, 호칭). '다다음 주'를 '다음 주'보다 먼저 본다(한 주 어긋남 방지)."""
    if re.search(r"다다음\s*주", text):
        return 14, "다다음 주"
    if re.search(r"다음\s*주", text):
        return 7, "다음 주"
    if re.search(r"이번\s*주|금주", text):
        return 0, "이번 주"
    return None


def _week_start(day: date, start_weekday: int) -> date:
    """``day`` 가 속한 주의 시작일 — ``start_weekday``(월=0 … 일=6) 시작 기준."""
    return day - timedelta(days=(day.weekday() - start_weekday) % 7)


def week_frame_start_weekday(text: str) -> int | None:
    """발화가 **주 틀 정의**('일요일부터 토요일까지' — 7일을 꽉 채우는 요일 범위)면 시작 요일.

    Returns:
        시작 요일(월=0 … 일=6). 요일 범위가 없거나 7일 미만 구간이면 None.
    """
    pair = _weekday_range_match(text)
    if pair is None:
        return None
    a, b = pair
    return a if (b - a) % 7 == 6 else None


def reframe_week(anchor: date, start_weekday: int) -> tuple[date, date]:
    """``anchor`` 가 속한 주를 ``start_weekday`` 시작 7일 창으로 다시 잡는다."""
    start = _week_start(anchor, start_weekday)
    return start, start + timedelta(days=6)


def parse_weekday_range(
    text: str, today: date, urgency: str | None = None,
) -> tuple[TimeRange, TimeScope] | None:
    """요일 범위('일요일부터 토요일까지'·'월요일~수요일')를 일 단위 창으로 파싱한다(C3.4).

    7일을 꽉 채우는 범위는 주 틀 정의다 — 오늘이 속한 그 틀의 주('다음 주' 동반 시 +7일)를
    돌려주고, 일~토면 ``week_frame`` 을 표시한다. 7일 미만은 이번 주(월요일 기준) 안의 구간이며,
    주 지정어 없이 이미 끝난 구간이면 다음 주로 넘긴다.

    Returns:
        (TimeRange, TimeScope) 또는 요일 범위가 없으면 None.
    """
    pair = _weekday_range_match(text)
    if pair is None:
        return None
    a, b = pair
    span = (b - a) % 7
    word = _week_word(text)
    has_week_word = word is not None
    week_offset = word[0] if word else 0
    if span == 6:
        start = _week_start(today, a) + timedelta(days=week_offset)
        return TimeRange(
            type="relative", granularity=Granularity.DAY,
            start=start.isoformat(), end=(start + timedelta(days=6)).isoformat(),
            urgency=urgency,
            week_frame=WEEK_FRAME_SUN_SAT if a == _SUNDAY else None,
            week_label=word[1] if word else None,
        ), TimeScope.SHORT_TERM
    start = _week_start(today, 0) + timedelta(days=a + week_offset)
    end = start + timedelta(days=span)
    if not has_week_word and end < today:
        start, end = start + timedelta(days=7), end + timedelta(days=7)
    return TimeRange(
        type="relative", granularity=Granularity.DAY,
        start=start.isoformat(), end=end.isoformat(), urgency=urgency,
    ), TimeScope.SHORT_TERM


# ── 기간 미지정 + '달/날짜' 입도 명시 질문(2026-07-03 데굴님 지적) ────────────────
# 실사례: '연애를 시작하는 달은 언제야?' → 기간이 없어 vague_future(10년 연 단위 digest)로
# 빠지며 연 나열로 오답. 질문이 입도(월/일)를 명시하면 연 단위가 아니라 그 입도로 답해야
# 한다. '한 달(기간)'·'다음 달(시점)'은 여기 표지와 다르다. 채팅 서비스(월별 창·지시문)와 대화
# 계층(시점 승계 가드)이 같은 판정을 쓴다(2026-12-20 — 그 전에는 채팅 서비스에만 있었다).
# '가능성이 높은 달'·'확률이 큰 날' 꼴(2026-12-20 실답: "로또 될 가능성이 높은 달을 알려줘"가
# 어느 표지에도 걸리지 않았다) — 가능성·확률·운 뒤의 정도 표현 + 달/날.
MONTH_GRAN_RE = re.compile(
    r"몇\s*월|몇\s*달|어느\s*달|무슨\s*달|어떤\s*달|좋은\s*달|유리한\s*달"
    r"|[가-힣]{1,6}[는할될]\s*달|달\s*(?:은|이)\s*언제|월\s*(?:은|이)\s*언제"
    rf"|{_LIKELY_UNIT}달"
)
DAY_GRAN_RE = re.compile(
    r"며칠|몇\s*일에|길일|날짜|(?:어느|무슨|어떤|좋은|유리한)\s*날(?!씨)"
    r"|[가-힣]{1,6}[는할될]\s*날(?!씨)|날\s*(?:은|이)\s*언제"
    rf"|{_LIKELY_UNIT}날(?!씨)"
)


def timing_granularity(question: str) -> str | None:
    """질문이 명시적으로 요구한 시점 입도 — 'month' / 'day' / None(입도 미지정)."""
    if MONTH_GRAN_RE.search(question):
        return "month"
    if DAY_GRAN_RE.search(question):
        return "day"
    return None


# '이후 N개월'(2026-12-20 실답: "이후 12개월 중 로또 될 가능성이 높은 달") — '앞으로 N개월'과 같은
# 뜻이지만, '이후'는 앞말에 붙으면 그 시점부터라는 뜻이 된다('2032년 이후 5년'·'이직 이후 6개월'·
# '1년 이후 3개월'). 그래서 문장 첫머리(이음말 뒤 포함)이거나 지금·오늘 뒤에 올 때만 오늘부터의
# 기간으로 읽는다. 'N개월 안에·이내'가 붙은 꼴('이후 3개월안에 주의할 게 있을까')은 종전대로
# 기한 창(오늘부터 N개월 안) 규칙이 읽으므로 건드리지 않는다.
_FROM_NOW_AFTER_RE = re.compile(
    r"(?:^|[.?!,]\s*)\s*(?:(?:그럼|그러면|그리고|그래서|혹시|근데|그런데)\s*)?"
    r"(?:(?:지금|오늘|현재|이제|이번\s*달)\s*(?:부터)?\s*)?이후\s*"
    r"(?=\d+\s*(?:개월|달|년)(?!\s*(?:안|이내|내)))"
)


def _normalize_from_now_after(text: str) -> str:
    """오늘부터의 기간을 뜻하는 '이후 N개월·N년'을 '앞으로 N개월·N년'으로 바꾼다(그 밖은 그대로)."""
    return _FROM_NOW_AFTER_RE.sub(lambda m: m.group(0).replace("이후", "앞으로"), text)


# 한글 수사 기간 정규화(2026-10-13 데굴님 지시) — "앞으로 두 달 안에"가 숫자 규칙(C8a·C8·C8c·C8b)에
# 걸리지 않아 12개월 지평으로 새던 결함. 기간 표지가 붙은 경우만 숫자로 바꿔 기존 규칙을 그대로 쓴다
# — "한 달에 한 번"처럼 빈도·관용 표현은 표지가 없어 바꾸지 않는다(숫자 입력과 같은 조건).
_KO_NATIVE_COUNT: dict[str, int] = {
    "한": 1, "두": 2, "세": 3, "석": 3, "네": 4, "넉": 4, "다섯": 5, "여섯": 6, "일곱": 7,
    "여덟": 8, "아홉": 9, "열": 10, "열한": 11, "열두": 12,
}
_KO_SINO_COUNT: dict[str, int] = {
    "일": 1, "이": 2, "삼": 3, "사": 4, "오": 5, "육": 6, "칠": 7, "팔": 8, "구": 9, "십": 10,
    "십일": 11, "십이": 12,
}
_KO_COUNT_PRE_RE = re.compile(r"(?:향후|앞으로|다가오는|지난|최근|이후)\s*$")
_KO_COUNT_POST_RE = re.compile(
    r"^\s*(?:안|이내|내(?!내)|동안|간|후|뒤|이후|만에|정도|쯤|까지)"
)
_KO_NATIVE_SPAN_RE = re.compile(
    r"(?<![가-힣])(열한|열두|다섯|여섯|일곱|여덟|아홉|한|두|세|석|네|넉|열)\s*(달)(?![가-힣])"
)
_KO_SINO_SPAN_RE = re.compile(
    r"(?<![가-힣])(십일|십이|일|이|삼|사|오|육|칠|팔|구|십)\s*(개월|년)"
)


def normalize_korean_counts(text: str) -> str:
    """기간 표지가 붙은 한글 수사 기간을 숫자로 바꾼다("앞으로 두 달 안에" → "앞으로 2달 안에").

    고유어 수사+'달'과 한자어 수사+'년'은 앞에 향후·앞으로·다가오는·지난·최근이 있거나 뒤에
    안·이내·내·동안·간·후·뒤·이후·만에·정도·쯤·까지가 올 때만 바꾼다. 한자어 수사+'개월'은 수사
    외 쓰임이 없어 항상 바꾼다. 나머지 텍스트는 그대로 둔다.
    """

    def _sub(pattern: re.Pattern[str], table: dict[str, int], always: frozenset[str]) -> None:
        nonlocal text
        out: list[str] = []
        cursor = 0
        for m in pattern.finditer(text):
            num, unit = m.group(1), m.group(2)
            ok = unit in always or bool(
                _KO_COUNT_PRE_RE.search(text[: m.start()])
                or _KO_COUNT_POST_RE.match(text[m.end():])
            )
            if not ok:
                continue
            out.append(text[cursor: m.start()])
            out.append(f"{table[num]}{unit}")
            cursor = m.end()
        out.append(text[cursor:])
        text = "".join(out)

    _sub(_KO_NATIVE_SPAN_RE, _KO_NATIVE_COUNT, frozenset())
    _sub(_KO_SINO_SPAN_RE, _KO_SINO_COUNT, frozenset({"개월"}))
    return text


# ── C5.r 방향이 있는 월 범위(2026-11-13) ────────────────────────────────────────────
_MONTH_RANGE_RE = re.compile(
    r"(?:(?P<sy>20\d{2})\s*년\s*|(?P<snext>내년)\s*|올해\s*)?"
    r"(?:(?<![\d/\-])(?P<sm>\d{1,2})\s*월|(?P<srel>이번\s*달|이달|다음\s*달|내달))"
    r"\s*(?:부터|에서|~|∼|–|-)\s*"
    r"(?:(?P<ey>20\d{2})\s*년\s*|(?P<enext>내년)\s*)?(?P<em>\d{1,2})\s*월"
)
#: "11~1월" — 시작 달에 '월'이 붙지 않는 축약형.
_MONTH_RANGE_SHORT_RE = re.compile(
    r"(?<![\d/\-.])(?P<sm>\d{1,2})\s*(?:~|∼|–|-)\s*(?P<em>\d{1,2})\s*월(?!\s*\d{1,2}\s*일)"
)
#: 나열형이 해를 넘길 때 허용하는 최대 폭(시작 달에서 끝 달까지 달 수).
_WRAPPED_LIST_MAX_SPAN = 5


def _directed_month_range(text: str, today: date, this_month: str) -> tuple[str, str] | None:
    """범위 표지(부터·에서·~)가 있는 월 구간을 (시작 라벨, 끝 라벨 — YYYY-MM)로 푼다.

    말한 순서를 방향으로 본다. 끝 달 번호가 시작 달보다 작으면 다음 해로 넘긴다("11월부터 1월
    까지" → 올해 11월 ~ 내년 1월). '내년'·'20XX년'은 붙은 쪽 달에만 적용한다("11월부터 내년 1월").
    과거 시제 문장에서 해를 넘긴 끝이 오늘보다 뒤면 한 해 당겨 지난 구간으로 읽는다.

    Args:
        text: 질문 원문.
        today: 오늘 날짜(연도 기준).
        this_month: 오늘이 속한 절기 월 라벨(YYYY-MM) — '이번 달'·'다음 달' 시작의 기준.

    Returns:
        (start, end) 월 라벨. 범위 표지가 없거나 달 번호가 유효하지 않으면 None.
    """
    m = _MONTH_RANGE_RE.search(text)
    rel: str | None = None
    if m is not None:
        rel = (m.group("srel") or "").replace(" ", "") or None
        sm_raw, em_raw = m.group("sm"), m.group("em")
        sy, snext, ey, enext = m.group("sy"), m.group("snext"), m.group("ey"), m.group("enext")
    else:
        m = _MONTH_RANGE_SHORT_RE.search(text)
        if m is None:
            return None
        sm_raw, em_raw = m.group("sm"), m.group("em")
        sy = snext = ey = enext = None
    end_month = int(em_raw)
    if not 1 <= end_month <= 12:
        return None
    if rel is not None:
        start_label = shift_month_label(this_month, 1) if rel in ("다음달", "내달") else this_month
        start_year, start_month = int(start_label[:4]), int(start_label[5:7])
    else:
        start_month = int(sm_raw)
        if not 1 <= start_month <= 12:
            return None
        # '내년'이 범위 앞에 떨어져 있어도("내년에는 3월부터 5월까지") 시작에 적용한다.
        lead_next = snext or (not enext and "내년" in text[: m.start()])
        start_year = int(sy) if sy else today.year + (1 if lead_next else 0)
    if ey:
        end_year = int(ey)
    elif enext:
        end_year = max(today.year + 1, start_year)
    else:
        end_year = start_year + (1 if end_month < start_month else 0)
    if (end_year, end_month) < (start_year, start_month):
        return None
    wrapped = end_year > start_year and not (sy or snext or ey or enext or rel)
    if wrapped:
        now_year, now_month = int(this_month[:4]), int(this_month[5:7])
        # 지금이 그 구간의 뒤쪽 달 안이면(1월에 "12월부터 2월까지") 진행 중인 구간으로 읽고,
        # 과거 시제인데 끝이 아직 오지 않았으면("11월부터 1월까지 힘들었어") 지난 구간으로 읽는다.
        in_tail = now_month <= end_month
        past_ahead = bool(_PAST_TENSE_RE.search(text)) and (
            (end_year, end_month) > (now_year, now_month)
        )
        if in_tail or past_ahead:
            start_year, end_year = start_year - 1, end_year - 1
    elif not (sy or snext or ey or enext or rel):
        # 연도 없이 말한 구간이 통째로 지났으면 단일 달 규칙(C5)과 같은 기준으로 다음 해로 넘긴다
        # (2026-11-21 같은 계열: 11월의 "3-5월 이사운"이 지난 봄으로 풀려 회고 모드가 됐다).
        roll = _past_period_roll(
            text, m.start(), f"{end_year}-{end_month:02d}", this_month,
            explicit_year=_year_stated(text),
        )
        start_year, end_year = start_year + roll, end_year + roll
    return f"{start_year}-{start_month:02d}", f"{end_year}-{end_month:02d}"


def _wrapped_month_list(
    months: list[int], today: date, *, explicit_year: bool, past: bool
) -> tuple[int, int] | None:
    """범위 표지 없이 나열한 달이 해를 넘기는 구간이면 (시작 달, 끝 달)을 돌려준다.

    조건(모두): 연도 명시·과거 시제가 아니다 / 말한 순서가 달력 순으로 정확히 한 번 넘어간다
    (11·12·1, 11·1) / 폭이 5개월 이내 / 시작 달이 이번 달 이후이고 끝 달은 올해 기준으로 이미
    지났다(같은 해로 읽으면 지난 달이 되는 경우만). 그 밖에는 None — 종전의 같은 해 최소~최대 구간.
    """
    seq: list[int] = []
    for mth in months:
        if 1 <= mth <= 12 and mth not in seq:
            seq.append(mth)
    if explicit_year or past or len(seq) < 2:
        return None
    descents = sum(1 for a, b in zip(seq, seq[1:], strict=False) if b < a)
    first, last = seq[0], seq[-1]
    if descents != 1 or last >= first:
        return None
    if (last - first) % 12 > _WRAPPED_LIST_MAX_SPAN:
        return None
    if first < today.month or last >= today.month:
        return None
    return first, last


#: C11 일정 낱말이 앞에 오는 어순 — "발표는 6월 4일". 이 식이 맞아야 C11 로 읽는다.
_ANCHOR_FWD_RE = re.compile(
    r"(투표일|개표|발표|시험일?|면접)[은는이]?\s*(\d{1,2})월\s*(\d{1,2})일"
)
#: C11 로 읽기로 한 질문에서 함께 모으는 시험 날 낱말("수능은 11월 14일이고 발표는 …") — 이 식만
#: 맞는 질문("수능 11월 14일인데")은 C11 로 읽지 않는다(종전처럼 그 날짜 질문).
_EXAM_DAY_FWD_RE = re.compile(
    r"(수능|필기|실기|논술)[은는이]?\s*(\d{1,2})월\s*(\d{1,2})일"
)
#: C11 날짜가 앞에 오는 시험 날 어순 — "11월 14일이 수능이고"(2026-12-19).
_EXAM_DAY_REV_RE = re.compile(
    r"(\d{1,2})월\s*(\d{1,2})일(?:이|은|는|에)?\s*(수능|시험|면접|필기|실기|논술)"
)
#: 시험을 치르는 날을 가리키는 앵커 라벨 — 발표·개표 날보다 앞에 둔다.
EXAM_DAY_WORDS: frozenset[str] = frozenset(
    {"수능", "시험", "시험일", "면접", "필기", "실기", "논술"}
)


def parse_time(
    text: str,
    today: date,
    birth_year: int | None = None,
    current_month_label: str | None = None,
    sunday_week: bool = False,
) -> tuple[TimeRange | None, TimeScope]:
    """텍스트에서 시점 표현을 파싱한다 (C1~C18).

    Args:
        text: 사용자 발화 원문.
        today: 기준일(상대 표현 해석용 — 호출 측 주입).
        birth_year: 나이↔연도 변환용 출생 연도(C12, 없으면 나이만 기록).
        current_month_label: 오늘이 속한 절기 월운 라벨(YYYY-MM). 주입 시 '이번 달'·
            '다음 달'·미래/과거 롤링 창의 기준 달을 절기 기준으로 잡는다. 미주입 시
            양력 ``today.month`` 폴백(절기 경계 직전 구간에서 한 달 어긋날 수 있음).
        sunday_week: 주 단위 표현을 일요일~토요일 틀로 잡는다(직전 턴이 로또 회차 틀이었던
            후속 '다음 주는?' 승계용). 발화에 '로또'가 있으면 이 값과 무관하게 일~토 틀이다.

    Returns:
        (TimeRange | None, TimeScope). 무시점(C1)이면 (None, TIMELESS) —
        분야별 기본 기간 적용은 Broad Query Rewriter 몫.
    """
    text = normalize_korean_counts(text)  # "두 달 안에" → "2달 안에"(기간 표지 있을 때만)
    text = _normalize_from_now_after(text)  # 첫머리 "이후 12개월" → "앞으로 12개월"
    # 절기 기준 '당월' 라벨 — 주입 없으면 양력 폴백(경계 직전 한 달 어긋남 감수).
    this_month = current_month_label or f"{today.year}-{today.month:02d}"
    # 로또 주 = 판매 회차(일요일~토요일 저녁 판매분을 토요일 저녁 추첨, 2026-10-04 데굴님 지적).
    sunday_week = sunday_week or bool(_LOTTO_RE.search(text))
    # C16 즉시성 수식 — 다른 패턴과 결합 가능하므로 먼저 추출.
    urgency = "asap" if re.search(r"빠를\s*수록|최대한\s*빨리|빨리\s*좋", text) else None

    # C17 시진(時) 단위 — "시간대" 요청.
    hour_level = bool(re.search(r"시간대|몇\s*시에", text))

    # C18 분석 단위 지정 — "월로 따지면", "일운보다 월운".
    override = re.search(r"(대운|연|월|일|주)\s*(?:운)?\s*(?:으로|로)\s*(?:따지|보)", text)

    # C9 데드라인 — "YYYY년 M월까지 (완료)".
    m = re.search(r"(\d{4})년\s*(\d{1,2})월\s*까지", text)
    if m:
        deadline = f"{m.group(1)}-{int(m.group(2)):02d}"
        return TimeRange(
            type="deadline", granularity=Granularity.MONTH,
            deadline=deadline, end=deadline, urgency=urgency,
        ), TimeScope.MID_TERM

    # C10 연도 범위 묶음 — "26-27 / 28-30 / 31-33년".
    pairs = re.findall(r"(\d{2})\s*[-~]\s*(\d{2})", text)
    if len(pairs) >= 2 and "년" in text:
        ranges = [
            LabeledRange(
                label=f"{a}-{b}", start=f"20{a}", end=f"20{b}",
            )
            for a, b in pairs
        ]
        return TimeRange(
            type="user_ranges", granularity=Granularity.YEAR, ranges=ranges,
            urgency=urgency,
        ), TimeScope.LONG_TERM

    # C11 외부 일정 앵커 — "투표일이 6월 3일", "발표는 6월 4일".
    # 2026-12-19(합격운 영상 대조): 시험 날과 발표 날이 함께 있으면 시험 날이 첫 앵커다 — 날짜가
    # 앞에 오는 어순("11월 14일이 수능이고 발표는 12월 6일")에서 발표 날만 앵커로 잡히던 결함.
    # 날짜가 앞에 오는 어순은 다른 일정 앵커가 함께 있을 때만 읽는다(날짜 하나뿐인 질문은 종전
    # 경로 그대로).
    m = _ANCHOR_FWD_RE.search(text)
    if m:
        found: list[tuple[int, str, int, int]] = [
            (fm.start(), fm.group(1), int(fm.group(2)), int(fm.group(3)))
            for fm in _ANCHOR_FWD_RE.finditer(text)
        ]
        found += [
            (fm.start(), fm.group(1), int(fm.group(2)), int(fm.group(3)))
            for fm in _EXAM_DAY_FWD_RE.finditer(text)
        ]
        found += [
            (rm.start(), rm.group(3), int(rm.group(1)), int(rm.group(2)))
            for rm in _EXAM_DAY_REV_RE.finditer(text)
        ]
        # 시험 날 낱말이 먼저, 그 안에서는 질문에 나온 순서.
        found.sort(key=lambda f: (f[1] not in EXAM_DAY_WORDS, f[0]))
        anchors: list[AnchorDate] = []
        for pos, label, month, day in found:
            # 연도 미지정 날짜의 해는 C5b 와 같은 규칙(2026-12-03 — 종전엔 지난 날짜면 무조건 내년).
            try:
                when = _roll_future(
                    date(today.year + (1 if "내년" in text else 0), month, day),
                    today, False, text, pos,
                )
            except ValueError:  # 2월 30일 등 — 종전처럼 문자열로 둔다
                when = None
            year = when.year if when else today.year
            iso = f"{year}-{month:02d}-{day:02d}"
            if all(a.date != iso for a in anchors):
                anchors.append(AnchorDate(label=label, date=iso))
        return TimeRange(
            type="anchor_based", granularity=Granularity.DAY,
            anchor_dates=anchors, urgency=urgency,
        ), TimeScope.DATE_LEVEL

    # C12 나이 기반(2026-07-23 확장 — 사용자 제시 나이대를 기준 창으로 풀이).
    # ①경계형: "20살 전까지", "40세부터" ②단일/근사형: "88세쯤", "70살에"
    # ③십년대: "60대(초반/중반/후반)" ④한자어: 환갑/칠순/팔순 등.
    # 세는나이 모호 → 만나이 기준 산출(기존 계약 유지), 근사어(쯤/무렵/즈음/
    # 경)는 ±1년 창. birth_year 없으면 AgeRange만 남긴다(하류 확인 질문용).
    m = re.search(r"(\d{1,3})\s*[살세]\s*(전까지|까지|부터|이후)", text)
    if m:
        age_num = int(m.group(1))
        suffix = m.group(2)
        age = (
            AgeRange(to_age=age_num) if suffix in ("전까지", "까지")
            else AgeRange(from_age=age_num)
        )
        start = end = None
        if birth_year is not None:  # 나이↔연도 변환(세는나이 모호 → 만나이 기준 산출)
            year = birth_year + age_num
            start, end = (None, str(year)) if age.to_age else (str(year), None)
        return TimeRange(
            type="age_based", granularity=Granularity.YEAR, age=age,
            start=start, end=end, urgency=urgency,
        ), TimeScope.LIFE_STAGE

    # C12-b 십년대 — "60대", "60대 초반/중반/후반"(만나이 십년 창).
    m = re.search(r"([1-9]\d?)0\s*대(?!\s*운)\s*(초반|중반|후반)?", text)
    if m:
        base = int(m.group(1)) * 10
        band = m.group(2)
        lo_off, hi_off = {"초반": (0, 3), "중반": (4, 6),
                          "후반": (7, 9)}.get(band, (0, 9))
        # 경계를 지역변수로 유지한다 — AgeRange 의 두 경계는 optional 이고('20살
        # 전까지' 처럼 한쪽만 오는 질의 때문), 모델에서 되읽으면 None 가능성이 붙는다.
        lo_age, hi_age = base + lo_off, base + hi_off
        age = AgeRange(from_age=lo_age, to_age=hi_age)
        start = end = None
        if birth_year is not None:
            start = str(birth_year + lo_age)
            end = str(birth_year + hi_age)
        return TimeRange(
            type="age_based", granularity=Granularity.YEAR, age=age,
            start=start, end=end, urgency=urgency,
        ), TimeScope.LIFE_STAGE

    # C12-c 단일·근사 나이 — "88세쯤", "70살에", "88세" (경계 접미사 없음).
    # 근사어(쯤/무렵/즈음/경)는 ±1년 창, 그 외 단일 연도.
    m = re.search(r"(\d{1,3})\s*[살세](?:\s*(쯤|무렵|즈음|경))?", text)
    if m and 1 <= int(m.group(1)) <= 120:
        age_num = int(m.group(1))
        approx = m.group(2) is not None
        pad = 1 if approx else 0
        lo_age, hi_age = max(0, age_num - pad), age_num + pad
        age = AgeRange(from_age=lo_age, to_age=hi_age)
        start = end = None
        if birth_year is not None:
            start = str(birth_year + lo_age)
            end = str(birth_year + hi_age)
        return TimeRange(
            type="age_based", granularity=Granularity.YEAR, age=age,
            start=start, end=end, urgency=urgency,
        ), TimeScope.LIFE_STAGE

    # C12-d 한자어 나이 — 환갑(60)·칠순(70)·팔순(80)·구순(90), ±1년 창
    # (세는나이/만나이 경계 모호 흡수).
    _HANJA_AGES = {"환갑": 60, "회갑": 60, "칠순": 70, "고희": 70,
                   "팔순": 80, "구순": 90}
    for word, hanja_age in _HANJA_AGES.items():
        if word in text:
            lo_age, hi_age = hanja_age - 1, hanja_age + 1
            age = AgeRange(from_age=lo_age, to_age=hi_age)
            start = end = None
            if birth_year is not None:
                start = str(birth_year + lo_age)
                end = str(birth_year + hi_age)
            return TimeRange(
                type="age_based", granularity=Granularity.YEAR, age=age,
                start=start, end=end, urgency=urgency,
            ), TimeScope.LIFE_STAGE

    # C13 인생 단계 — birth_year가 있으면 단계 경계 나이(LIFE_STAGE_AGE_RANGES)를
    # 연도로 환산해 start/end를 채운다. C12 나이 표현과의 비대칭('88세쯤'은 연도가
    # 잡히는데 '말년에'는 안 잡혀 올해 창으로 오답하던 결함) 보완(2026-08-07).
    # '7일생·1980년 10월 8일생'(출생일 접미)의 '일생'은 생애가 아니다(2026-09-11 실로그 #1791:
    # 즉석 출생일 2건이 '평생' 창(출생~100세)으로 잡혀 궁합 비교가 생애 지평으로 풀리던 결함).
    stage_text = re.sub(r"\d\s*일생", "", text)
    # '평생 같이 살 수 있을까'의 '평생'은 앞으로 오래라는 뜻이지 출생~100세 창이 아니다(2026-12-18:
    # '남편과 평생 같이 살 수 있을까요?'가 출생부터 훑는 생애 스캔으로 풀렸다).
    stage_text = re.sub(r"(?:평생|일생)(?=\s*(?:동안\s*)?(?:같이|함께))", "", stage_text)
    stage_hit = next((s for w, s in _LIFE_STAGES.items() if w in stage_text), None)
    if stage_hit is None and _YOUTH_STAGE_RE.search(text):
        stage_hit = "청년"
    if stage_hit is not None:
        lo_age, hi_age = LIFE_STAGE_AGE_RANGES[stage_hit]
        start = end = None
        if birth_year is not None:
            start = str(birth_year + lo_age)
            end = str(birth_year + hi_age)
        return TimeRange(
            type="relative", granularity=Granularity.DAEWOON,
            life_stage=stage_hit, start=start, end=end, urgency=urgency,
        ), TimeScope.LIFE_STAGE

    # C15 과거 개방형(역검증) — "언제인지 맞춰봐", "왜 힘들었을까", "과거에 있었던 큰 일들".
    # 2026-12-07: 표지가 있어도 시점을 말했으면 그 시점이 대상이다("2019년에 안 좋은 일이
    # 있었는데 뭔지 맞춰봐"가 2019를 버리고 올해 달로 답하던 결함). 'N년 전'·'2010년대'·'1998년'은
    # 지난 일을 묻는 질문에서만 대상으로 읽고, 그 밖의 시점 표현은 뒤 규칙에 넘긴다. 시점이 끝내
    # 없으면 C14 앞에서 개방형으로 돌려준다.
    c15_open = bool(
        PAST_GUESS_MARK_RE.search(text) or re.search(r"왜\s*힘들었", text)
        or is_open_past_scope(text)
    )
    if c15_open or asks_about_past(text):
        past_rng = _explicit_past_range(text, today)
        if past_rng is not None:
            return TimeRange(
                type=past_rng[2], granularity=Granularity.YEAR,
                start=past_rng[0], end=past_rng[1], urgency=urgency,
            ), TimeScope.PAST
    if c15_open and not _C15_OTHER_TIME_RE.search(text):
        return TimeRange(
            type="open_when", granularity=Granularity.YEAR, urgency=urgency,
        ), TimeScope.PAST

    # C8b 과거 상대 기간 — "지난 1년(내)", "최근 6개월", "지난 반년"(2026-06-12 추가).
    # 현재 달 포함 직전 N개월 창(미래 롤링과 대칭). '재취업한 달은 언제' 류 과거 회고용.
    m = re.search(r"(지난|최근)\s*(\d+)?\s*(개월|달|년|반년)", text)
    # 숫자 없는 '지난달/지난해' 단수 표현은 별개 의미 — 이 규칙은 N 명시·반년만 처리.
    if m and (m.group(2) or m.group(3) == "반년"):
        n_raw, unit = m.group(2), m.group(3)
        months = (
            6 if unit == "반년"
            else int(n_raw) * (12 if unit == "년" else 1)
        )
        end_label = this_month  # 현재(절기) 달 포함
        start_label = shift_month_label(end_label, -(months - 1))
        return TimeRange(
            type="relative", granularity=Granularity.MONTH,
            start=start_label, end=end_label,
            urgency=urgency,
        ), TimeScope.PAST

    # C8a 미래 상대 기간 — "향후 5년", "앞으로 N개월(간)", "다가오는 3년"(2026-06-14).
    # 현재 달부터 N×12(년)/N(개월) 롤링 미래 창. '앞으로 5년 이사운 월별' 등에서 N을
    # 살린다(기존 C8 offset·롤링 12개월 고정이 N을 무시해 2026만 답하던 결함 수정).
    m = re.search(r"(향후|앞으로|다가오는)\s*(\d+)\s*(개월|달|년)", text)
    if m:
        n, unit = int(m.group(2)), m.group(3)
        months = n * 12 if unit == "년" else n
        return TimeRange(
            type="relative", granularity=Granularity.MONTH,
            start=this_month,
            end=shift_month_label(this_month, months - 1), urgency=urgency,
        ), (TimeScope.LONG_TERM if months > 24 else TimeScope.MID_TERM)

    # C6c 절대 연도 '이후'(2026-10-28) — "2032년 이후는?"의 2032는 N년이 아니라 연도다. C8c 의
    # '(\d+)년 이후' 가 먼저 잡으면 오늘+2032년(4058)으로 튀었다. 그 해부터 5년 창(연 단위)으로
    # 잡는다 — '몇 년도' 답의 "그 이후 기간은 연도 범위를 지정해 달라" 안내에 대한 지정 형식.
    m = re.search(r"(?<!\d)(20\d{2})\s*년\s*(?:이후|부터)(?!\s*(?:20\d{2}|\d{1,2}\s*월))", text)
    if m:
        y0 = int(m.group(1))
        return TimeRange(
            type="absolute", granularity=Granularity.YEAR,
            start=str(y0), end=str(y0 + 4), urgency=urgency,
        ), (TimeScope.LONG_TERM if y0 - today.year >= 3 else TimeScope.MID_TERM)

    # C8c 미래 상대 시작 앵커 — "1년 이후(부터)", "6개월 후", "2년 뒤"(2026-06-18 추가).
    # '현재 계약 1년 뒤부터 다음 이사 언제'처럼 미래의 특정 시점'부터' 탐색을 시작한다. C8의
    # '~안에/이내'(현재~N 구간)와 달리 '~이후/후/뒤'는 그 시점부터 미래 개방이므로 start를
    # 미래로 앵커한다(미앵커 시 open_when=과거 회고로 오분류돼 과거 달이 답으로 나오던 결함 수정).
    m = re.search(r"(\d+)\s*(개월|달|년)\s*(?:이후|후|뒤)(?:\s*부터)?", text)
    if m:
        n, unit = int(m.group(1)), m.group(2)
        months = n * 12 if unit == "년" else n
        start_label = shift_month_label(this_month, months)
        return TimeRange(
            type="relative", granularity=Granularity.MONTH,
            start=f"{start_label}-01", urgency=urgency,
        ), (TimeScope.LONG_TERM if months > 24 else TimeScope.MID_TERM)

    # C8 상대 기간 — "6개월 안에", "3개월 이내", "1년 안으로", "향후 30년", "12개월 내에는".
    # '내' 단독은 '내내'(3년 내내)를 배제하는 lookahead 가드(2026-07-21 데굴님 실로그:
    # '12개월 내에는 없어?'가 창 미파싱 → too_broad로 빠지던 결함).
    m = re.search(r"(\d+)\s*(개월|달|년)\s*(안에|안으로|이내에|이내|내에|내로|내(?!내))?", text)
    if m and (m.group(3) or re.search(r"향후|앞으로", text)):
        n, unit = int(m.group(1)), m.group(2)
        days = n * 30 if unit in ("개월", "달") else n * 365
        scope = TimeScope.SHORT_TERM if days <= 200 else (
            TimeScope.MID_TERM if days <= 800 else TimeScope.LONG_TERM
        )
        return TimeRange(
            type="relative", granularity=Granularity.MONTH,
            end_offset_days=days, start=today.isoformat(), urgency=urgency,
        ), scope

    # C3 일 단위 상대어 (글피 포함).
    for word, offset in _DAY_WORDS.items():
        if _DAY_WORD_RES[word].search(text):
            target = today + timedelta(days=offset)
            return TimeRange(
                type="relative", granularity=Granularity.DAY,
                start=target.isoformat(), end=target.isoformat(), urgency=urgency,
            ), TimeScope.DATE_LEVEL

    # C3.4 요일 범위 — '일요일부터 토요일까지'·'월요일~수요일'. 단일 요일(C3.5)로 읽으면 첫
    #     요일 하루로 축소된다(2026-10-04 실로그: '한주를 일요일부터 토요일까지로 잡고'가
    #     오늘 하루로 떨어짐). 7일을 꽉 채우면 주 틀 정의로 본다.
    wr = parse_weekday_range(text, today, urgency=urgency)
    if wr is not None:
        return wr

    # C3.5 요일 — '다음주 월요일'·'이번주 금요일'·'월요일'은 단일 일운(주 전체 아님).
    wd = re.search(
        r"(?:(이번|다다음|다음|금|지난|저번)\s*주\s*|(지난|저번)\s*)?([월화수목금토일])요일", text
    )
    if wd and wd.group(2):
        # '지난 일요일' — 오늘 이전의 가장 가까운 그 요일(2026-10-04: '지난'이 무시돼 다가오는
        # 요일로 잡히던 결함). 오늘과 같은 요일이면 7일 전.
        back = (today.weekday() - _WEEKDAYS[wd.group(3)]) % 7 or 7
        target = today - timedelta(days=back)
        return TimeRange(
            type="relative", granularity=Granularity.DAY,
            start=target.isoformat(), end=target.isoformat(), urgency=urgency,
        ), TimeScope.DATE_LEVEL
    if wd:
        week_word, day_ch = wd.group(1), wd.group(3)
        if sunday_week:
            # 일~토 틀 — 주 시작이 일요일이므로 요일 오프셋도 일요일 기준으로 센다.
            monday = _week_start(today, _SUNDAY)
            day_offset = (_WEEKDAYS[day_ch] - _SUNDAY) % 7
        else:
            monday = today - timedelta(days=today.weekday())
            day_offset = _WEEKDAYS[day_ch]
        monday += timedelta(
            days={"다음": 7, "다다음": 14, "지난": -7, "저번": -7}.get(week_word or "", 0)
        )
        target = monday + timedelta(days=day_offset)
        # 일~토 틀에서 '이번주 일요일'이 이미 지났으면 다가오는 일요일로(구어 관행 유지).
        if sunday_week and week_word in (None, "이번", "금") and target < today:
            target += timedelta(days=7)
        # 주 지정어 없이 지난 요일이면 다가오는 같은 요일로(예: 오늘이 화요일인데 '월요일').
        if week_word is None and target < today:
            target += timedelta(days=7)
        return TimeRange(
            type="relative", granularity=Granularity.DAY,
            start=target.isoformat(), end=target.isoformat(), urgency=urgency,
        ), TimeScope.DATE_LEVEL

    # C4b 한 주(롤링 7일) — '한주간/일주일/앞으로·다음·향후·이번 한 주'는 오늘부터 7일 창.
    #     ('이번 주/다음 주/금주'는 아래 C4가 월~일 캘린더 주로 처리한다.) 과거형(지난/저번/
    #     최근)은 제외 — 그 경우는 과거 롤링/회고 규칙이 잡는다. '다음 한주간'이 '다음\s*주'에
    #     안 걸려 '시점 미지정'으로 새던 결함 수정(2026-06-20 데굴님 — 월운이 지난달로 노출).
    if re.search(r"한\s*주\s*간|한\s*주|일\s*주\s*일", text) and not re.search(
        r"지난|저번|최근|지지난", text
    ):
        return TimeRange(
            type="relative", granularity=Granularity.DAY,
            start=today.isoformat(), end=(today + timedelta(days=6)).isoformat(),
            urgency=urgency,
        ), TimeScope.SHORT_TERM

    # C4a 주말 — '이번 주말'·'다음 주말'·'이번주 주말'은 그 주의 토·일 이틀(2026-10-04: C4 가
    #     '이번\s*주'로 잡아 주 전체가 되던 결함). 주 지정어가 있을 때만 — 지정어 없는 '주말만'은
    #     현실 제약(_detect_constraints)이지 시점이 아니다. 주말은 월~일 주의 토·일로 센다
    #     (로또도 동일 — 토요일은 이번 회차, 일요일은 다음 회차라는 안내는 지시문이 맡는다).
    wk_end = re.search(r"(이번|다다음|다음|금)\s*(?:주\s*)?주말", text)
    if wk_end:
        end_offset = {"다음": 7, "다다음": 14}.get(wk_end.group(1), 0)
        saturday = _week_start(today, 0) + timedelta(days=5 + end_offset)
        return TimeRange(
            type="relative", granularity=Granularity.DAY,
            start=saturday.isoformat(), end=(saturday + timedelta(days=1)).isoformat(),
            urgency=urgency,
        ), TimeScope.SHORT_TERM

    # C4 주 단위.
    week_word_c4 = _week_word(text)
    if week_word_c4 is not None:
        offset, week_label = week_word_c4
        # 기본은 월~일 캘린더 주. 로또(판매 회차)·일~토 틀 승계면 일요일~토요일.
        week_base = _week_start(today, _SUNDAY if sunday_week else 0)
        monday = week_base + timedelta(days=offset)
        return TimeRange(
            type="relative", granularity=Granularity.DAY,
            start=monday.isoformat(), end=(monday + timedelta(days=6)).isoformat(),
            urgency=urgency,
            week_frame=WEEK_FRAME_SUN_SAT if sunday_week else None,
            week_label=week_label,
        ), TimeScope.SHORT_TERM

    # C7b 계절 — "올 겨울", "이번 봄에", "내년 여름", "지난 가을"(절기 석 달, 반기와 같은 형).
    season = _season_range(text, this_month)
    if season is not None:
        return TimeRange(
            type="absolute", granularity=Granularity.MONTH,
            start=season[0], end=season[1], urgency=urgency,
        ), TimeScope.MID_TERM

    # C7 반기 (특정월보다 먼저 — "하반기"가 월 표현과 혼동되지 않게).
    for word, (m1, m2) in _HALF.items():
        if word in text:
            ym = re.search(r"(20\d{2})\s*년", text)
            year = int(ym.group(1)) if ym else today.year + (1 if "내년" in text else 0)
            # 연도 없이 말한 반기가 이미 지났으면 다음 해로(월 규칙 C5 와 같은 기준, 2026-11-21).
            year += _past_period_roll(
                text, text.index(word), f"{year}-{m2}", this_month,
                explicit_year=_year_stated(text),
            )
            return TimeRange(
                type="absolute", granularity=Granularity.MONTH,
                start=f"{year}-{m1}", end=f"{year}-{m2}", urgency=urgency,
            ), TimeScope.MID_TERM

    # C5d 복수 명시 일자·일 범위 — "10월 7일과 9일", "7일부터 9일까지"(2026-10-02). C5b 보다 먼저
    # 본다(C5b 는 첫 매치 하나로 반환). 2개 미만이면 None → 기존 규칙 그대로.
    multi = parse_multi_day(text, today, hour_level=hour_level, urgency=urgency)
    if multi is not None:
        return multi

    # C5b 특정 일자(+이후/부터) — "7월 4일 이후(로)", "8월 1일부터", "2026년 7월 4일 이후".
    # 택일(E10)의 시작 앵커. '이후/부터'면 개방형(end=None — 호출 측이 탐색 윈도우 결정),
    # 없으면 단일 일운. C5 월 규칙이 'N월 N일'을 가드로 제외해 날짜가 통째 소실되던 결함 수정
    # (2026-06-16 사용자 지적 — "7월 4일 이후 이사일"이 6월 답으로 축소). C11(외부 일정 앵커:
    # 투표일·면접 등)·C9(데드라인 'M월까지')는 앞서 매칭되므로 충돌하지 않는다.
    # "N월 N일" 우선, 없으면 "6/17"·"6-17"·"2026-06-17" 슬래시/대시 형식(C5b 동일 처리).
    m = re.search(r"(?:(20\d{2})\s*년\s*)?(\d{1,2})\s*월\s*(\d{1,2})\s*일\s*(이후로?|부터)?", text)
    slash = None if m else _SLASH_DATE_RE.search(text)
    if m or slash:
        g = m or slash
        assert g is not None
        yr_explicit = g.group(1)
        yr = int(yr_explicit) if yr_explicit else today.year + (1 if "내년" in text else 0)
        mo, dy = int(g.group(2)), int(g.group(3))
        open_kw = g.group(4)
        try:
            anchor_d: date | None = date(yr, mo, dy)
        except ValueError:  # 2월 30일 등 비정상 날짜는 무시(다음 규칙으로 통과)
            anchor_d = None
        if anchor_d is not None:
            # 연도 미지정이면 `_roll_future` — 과거 표지면 올해 그대로, 계획 표지면 지난 날짜만
            # 내년, 중립이면 오늘 전후로 가장 가까운 그 날짜(2026-12-03). 명시 연도는 항상 존중.
            anchor_d = _roll_future(anchor_d, today, yr_explicit is not None, text, g.start())
            # 근사 날짜('2월 12일 정도·쯤·무렵', 2026-11-21 데굴님 승인) — 그 날 하루의 일진이
            # 아니라 그 날이 든 절기월을 대상으로 하고, 말한 날짜는 앵커로 남긴다(그 무렵 일운은
            # 호출 측이 붙인다). '이후/부터'·시간대 요청은 날짜 고정이라 제외.
            if open_kw is None and not hour_level and _APPROX_DATE_RE.match(text, g.end()):
                label = luck_month_label(anchor_d, get_table())
                return TimeRange(
                    type="absolute", granularity=Granularity.MONTH, start=label, end=label,
                    anchor_dates=[
                        AnchorDate(label=g.group(0).strip(), date=anchor_d.isoformat())
                    ],
                    urgency=urgency,
                ), TimeScope.SHORT_TERM
            # '시간대'(C17) 동반이면 시진 단위 — 단, 날짜 앵커는 유지(로또 실행 패키지 등).
            # '이후/부터'면 개방형(end=None) — 시진 단위는 특정일 고정이라 단일 앵커.
            open_ended = open_kw is not None and not hour_level
            return TimeRange(
                type="absolute",
                granularity=Granularity.HOUR if hour_level else Granularity.DAY,
                start=anchor_d.isoformat(),
                end=None if open_ended else anchor_d.isoformat(),
                urgency=urgency,
            ), TimeScope.SHORT_TERM

    # C8b 상대 일수 범위 — "이후/앞으로/향후 N일", "N일 내에/안에/이내" → 오늘부터 N일 롤링 창.
    #     N월 N일(C5b)은 위에서 이미 처리·반환되므로 여기 도달하지 않는다(날짜 오인 방지). 미래
    #     상대 일수만 잡는다(2026-07-01 데굴님 지적: '이후 10일 내에 로또 좋은 날'이 시점 미파싱으로
    #     직전 하루를 과승계해 택일이 하루만 잡히던 결함). '열흘'(10) 한글수도 허용.
    md = re.search(r"(?:이후|앞으로|향후|다가오는)\s*(\d{1,3})\s*일", text) or re.search(
        # '3일내'(띄어쓰기·조사 없음)도 받는다(2026-09-11 실로그 #1315). '내내'는 제외.
        r"(\d{1,3})\s*일\s*(?:내에|안에|이내|이내에|안으로|내(?!내))", text
    )
    n_days = int(md.group(1)) if md else 0
    if not n_days and re.search(
        r"열흘\s*(?:내에|안에|이내|안으로)|(?:이후|앞으로|향후)\s*열흘", text
    ):
        n_days = 10
    if 1 <= n_days <= 366:
        return TimeRange(
            type="relative", granularity=Granularity.DAY,
            start=today.isoformat(), end=(today + timedelta(days=n_days)).isoformat(),
            urgency=urgency,
        ), TimeScope.DATE_LEVEL if n_days <= 31 else TimeScope.SHORT_TERM

    # C5c 월 생략 단일 날짜 — "28일 오전에 시험", "이번 달 28일에", "다음 달 3일부터".
    # 임박한 특정일을 대화에서 가장 흔하게 지칭하는 형태인데 규칙이 없어 시점이 통째로
    # 소실되던 결함 수정(2026-08-14 데굴님 지적: '28일 오전 필기 시험'이 TIMELESS로
    # 떨어져 내년 상반기 전망으로 답함). 오탐을 막기 위해 날짜 지칭 문맥(조사 에/날/은/
    # 이/부터 또는 오전/오후/아침/저녁)이 뒤따를 때만 잡고, 기간·빈도 용법("3일 동안",
    # "3일에 한 번", "100일 남았어")은 제외한다. 'N월 N일'(C5b)·'N일 내에'(C8b)는
    # 앞서 반환되므로 여기 도달하지 않는다. 연도 미지정 이월 규칙은 C5b와 동일: 이미
    # 지난 날짜면 미래로(과거시제 표지 시 그대로), '이번 달' 명시는 그 달 고정.
    m = re.search(
        r"(?:(이번\s*달|이달|다음\s*달|오는)\s*)?(?<!\d)(\d{1,2})\s*일"
        r"(?=\s*(?:오전|오후|아침|저녁|날|부터"
        r"|에(?!\s*(?:한\s*번|\d+\s*번|번씩|꼴))"
        r"|이(?![내후])|은))",
        text,
    )
    if m:
        prefix = (m.group(1) or "").replace(" ", "")
        dy = int(m.group(2))
        if 1 <= dy <= 31:
            past_ok = _past_context(text, m.start())
            if prefix in ("이번달", "이달"):
                offsets = [0]  # 명시된 이번 달 고정(지난 날짜여도 그 달)
            elif prefix == "다음달":
                offsets = [1]
            else:
                offsets = [0, 1, 2]  # 가장 가까운 유효 날짜(31일 등 짧은 달 건너뜀)
            anchor_d = None
            for off in offsets:
                yy = today.year + (today.month - 1 + off) // 12
                mm = (today.month - 1 + off) % 12 + 1
                try:
                    cand = date(yy, mm, dy)
                except ValueError:  # 그 달에 없는 날(9월 31일 등)은 다음 달로
                    continue
                if past_ok or prefix in ("이번달", "이달") or cand >= today:
                    anchor_d = cand
                    break
            if anchor_d is not None:
                return TimeRange(
                    type="absolute",
                    granularity=Granularity.HOUR if hour_level else Granularity.DAY,
                    start=anchor_d.isoformat(),
                    end=anchor_d.isoformat(),
                    urgency=urgency,
                ), TimeScope.SHORT_TERM

    # C5 월 단위 — "5월", "이번달", "다음 달". 당해 연도 기준(실로그 B2 "5월은 어때?"가
    # 6월 발화에서도 같은 해 5월과의 비교 맥락) — "내년" 명시 시에만 +1.
    # 다중 월 비교("8월과 10월 중 언제가 나아?")는 두 달을 모두 잡아 min~max 구간으로 스팬한다
    # — 첫 달만 잡혀 한쪽만 후보·근거가 붙던 비대칭 비교 결함을 차단(2026-06-16 사용자 지적).
    # C5.r 방향이 있는 월 범위 — "11월부터 1월까지", "11~1월", "11월부터 내년 1월까지",
    #      "이번 달부터 1월까지"(2026-11-13 데굴님 실답: 11월에 "11월부터 1월까지의 취업운"을
    #      물었는데 아래 다중 월 규칙이 월 번호를 작은 순으로 정렬해 2026-01~2026-11 로 풀었고,
    #      답이 지난 2~9월을 다가올 시기처럼 서술했다). 범위 표지가 있으면 말한 순서가 곧
    #      방향이다 — 끝 달이 시작 달보다 앞 번호면 해를 넘긴다.
    if not re.search(r"\d{1,2}\s*월\s*\d{1,2}\s*일", text):
        ranged = _directed_month_range(text, today, this_month)
        if ranged is not None:
            return TimeRange(
                type="absolute", granularity=Granularity.MONTH,
                start=ranged[0], end=ranged[1], urgency=urgency,
            ), (TimeScope.SHORT_TERM if ranged[0] == ranged[1] else TimeScope.MID_TERM)
    # 없는 달("13월"·"0월")은 달로 치지 않는다 — 걸러 내지 않으면 아래에서 빈 목록의 첫 원소를 읽어
    # 파서가 죽었다(2026-12-03 질문 문자열 전수 재생에서 확인, 사용자 입력 한 줄로 재현).
    months_found = [m for m in re.findall(r"(\d{1,2})\s*월", text) if 1 <= int(m) <= 12]
    if months_found and not re.search(r"\d{1,2}\s*월\s*\d{1,2}\s*일", text):
        ym = re.search(r"(20\d{2})\s*년", text)
        year = int(ym.group(1)) if ym else today.year + (1 if "내년" in text else 0)
        _first_month = re.search(r"\d{1,2}\s*월", text)
        # 나열형이 해를 넘기는 경우("11월, 12월, 1월"·"11월과 1월 중") — 말한 순서가 달력 순으로
        # 한 번 넘어가고, 같은 해로 읽으면 뒤에 말한 달이 이미 지난 달일 때만 다음 해로 잇는다.
        wrapped = _wrapped_month_list(
            [int(x) for x in months_found], today,
            explicit_year=bool(ym) or "내년" in text,
            past=_past_context(text, _first_month.start() if _first_month else None),
        )
        if wrapped is not None:
            return TimeRange(
                type="absolute", granularity=Granularity.MONTH,
                start=f"{year}-{wrapped[0]:02d}", end=f"{year + 1}-{wrapped[1]:02d}",
                urgency=urgency,
            ), TimeScope.MID_TERM
        month_nums = sorted({int(x) for x in months_found if 1 <= int(x) <= 12})
        # 연도 없이 말한 달이 전부 이미 지났으면 다가올 해로 넘긴다(2026-11-21 데굴님 실답: 11월의
        # "2월에 이사해도 될까?"가 2026-02 로 풀려 회고 모드로 답했다). 과거 표지가 걸리면 그대로,
        # 계획·미래 표지가 있으면 다음 해, 중립이면 지난 지 3개월 이내만 올해로 둔다.
        if month_nums and _first_month is not None:
            year += _past_period_roll(
                text, _first_month.start(), f"{year}-{month_nums[-1]:02d}", this_month,
                explicit_year=_year_stated(text),
            )
        if len(month_nums) >= 2:  # 다중 시점 비교 — 양 끝 달 포함 구간(둘 다 후보·근거 확보)
            return TimeRange(
                type="absolute", granularity=Granularity.MONTH,
                start=f"{year}-{month_nums[0]:02d}", end=f"{year}-{month_nums[-1]:02d}",
                urgency=urgency,
            ), TimeScope.MID_TERM
        key = f"{year}-{month_nums[0]:02d}"
        return TimeRange(
            type="absolute", granularity=Granularity.MONTH,
            start=key, end=key, urgency=urgency,
        ), TimeScope.SHORT_TERM
    # C5.0 올해 남은 달 — "올해 남은 달들", "남은 개월", "연말까지". 당월(절기)~연말 월별 스팬.
    # '이번달' 단수 규칙(아래)이 먼저 잡아 당월만 답하던 결함 차단(2026-06-16 사용자 지적).
    # 연말 고정 종료라 미래 롤링(C8a 향후 N개월)과 구분되며, '내년'은 연 규칙(C6)에 양보.
    if "내년" not in text and re.search(
        r"남은\s*(?:달|개월|기간)|올해\s*남은|연말\s*까지|올해\s*말\s*까지", text
    ):
        cur_year = int(this_month[:4])
        return TimeRange(
            type="relative", granularity=Granularity.MONTH,
            start=this_month, end=f"{cur_year}-12", urgency=urgency,
        ), TimeScope.MID_TERM
    # C5e 지난 달·지지난 달 — '저번달 운세는 어때?'·'지난달 어땠어?'(2026-11-08 실답: 단수 표현이
    #     어느 규칙에도 안 걸려 시점 미지정 → too_broad 또는 당월(11월) 오답). 절기 기준 당월의
    #     직전 달(지지난 달 = 두 달 전). 창이 과거라 방향 판정은 window_past 로 회고 모드가 된다.
    #     '전달·전월'은 '전달하다'와 동형이라 등재하지 않는다.
    if re.search(r"지지난\s*달", text):
        key = shift_month_label(this_month, -2)
        return TimeRange(
            type="relative", granularity=Granularity.MONTH, start=key, end=key,
            urgency=urgency,
        ), TimeScope.SHORT_TERM
    last_month = re.search(r"(?:지난|저번)\s*달", text)
    if last_month and not re.search(r"(?:지난|저번)\s*달\s*(?:력|\d)", text):
        key = shift_month_label(this_month, -1)
        return TimeRange(
            type="relative", granularity=Granularity.MONTH, start=key, end=key,
            urgency=urgency,
        ), TimeScope.SHORT_TERM
    # '이번 달이나 다음 달'·'이달과 내달' — 두 달 병기면 당월~다음 달 범위(2026-10-19 실답:
    # '이번 달' 분기가 먼저 반환해 '다음 달'이 버려지고 11월이 답에서 통째로 빠짐).
    if re.search(r"이번\s*달|이달", text) and re.search(r"다음\s*달|내달", text):
        return TimeRange(
            type="relative", granularity=Granularity.MONTH,
            start=this_month, end=shift_month_label(this_month, 1), urgency=urgency,
        ), TimeScope.SHORT_TERM
    if re.search(r"이번\s*달|이달", text):
        key = this_month  # 절기 기준 당월(주입 없으면 양력 폴백)
        return TimeRange(
            type="relative", granularity=Granularity.MONTH, start=key, end=key,
            urgency=urgency,
        ), TimeScope.SHORT_TERM
    if re.search(r"다음\s*달|내달", text):
        key = shift_month_label(this_month, 1)  # 당월(절기)의 다음 달
        return TimeRange(
            type="relative", granularity=Granularity.MONTH, start=key, end=key,
            urgency=urgency,
        ), TimeScope.SHORT_TERM

    # C6 연 단위 — "올해", "내년", "2027년".
    m = re.search(r"(20\d{2})\s*년", text)
    if m:
        year_key = m.group(1)
        return TimeRange(
            type="absolute", granularity=Granularity.YEAR, start=year_key, end=year_key,
            urgency=urgency,
        ), TimeScope.MID_TERM
    if THIS_YEAR_RE.search(text):  # 올해·금년·올 한 해·올핸·이번 해·이번 년도
        year_key = str(today.year)
        return TimeRange(
            type="relative", granularity=Granularity.YEAR, start=year_key, end=year_key,
            urgency=urgency,
        ), TimeScope.MID_TERM
    if "내년" in text:
        year_key = str(today.year + 1)
        return TimeRange(
            type="relative", granularity=Granularity.YEAR, start=year_key, end=year_key,
            urgency=urgency,
        ), TimeScope.MID_TERM
    if "내후년" in text:
        year_key = str(today.year + 2)
        return TimeRange(
            type="relative", granularity=Granularity.YEAR, start=year_key, end=year_key,
            urgency=urgency,
        ), TimeScope.MID_TERM
    # 과거 연 단위 — '재작년'이 '작년'을 포함하므로 먼저 본다. chat의 회고 키워드에는
    # 있었으나 파서에 없어 '작년에 왜 그랬을까'가 시점 없음→too_broad로 빠졌다(2026-09-06).
    if "재작년" in text:
        year_key = str(today.year - 2)
        return TimeRange(
            type="relative", granularity=Granularity.YEAR, start=year_key, end=year_key,
            urgency=urgency,
        ), TimeScope.MID_TERM
    if LAST_YEAR_RE.search(text):  # 작년·지난해·지난 한 해
        year_key = str(today.year - 1)
        return TimeRange(
            type="relative", granularity=Granularity.YEAR, start=year_key, end=year_key,
            urgency=urgency,
        ), TimeScope.MID_TERM

    # C6b 축약 연도 — "27년", "28년의 이사운"(2026-06-14). 2자리 연도를 20NN으로 해석
    # (사주 미래 질의 편향: 00~69→2000년대, 70~99→1900년대 생년/과거). 앞에 숫자가 없고
    # (4자리 연도의 일부 제외) 뒤에 기간 어미(후·뒤·동안·간·내·째·차)가 없을 때만 — 'N년 후/간'
    # 같은 기간 표현과 충돌 방지(그건 C8/C8a가 처리).
    m = re.search(r"(?<!\d)(\d{2})\s*년(?!\s*(?:후|뒤|동안|간|내|째|차))", text)
    if m:
        yy = int(m.group(1))
        year_key = str(2000 + yy if yy <= 69 else 1900 + yy)
        return TimeRange(
            type="absolute", granularity=Granularity.YEAR, start=year_key, end=year_key,
            urgency=urgency,
        ), TimeScope.MID_TERM

    # C15 표지는 있는데 위 규칙이 시점을 못 읽었으면 개방형 과거로 돌려준다(2026-12-07).
    if c15_open:
        return TimeRange(
            type="open_when", granularity=Granularity.YEAR, urgency=urgency,
        ), TimeScope.PAST

    # C14 대운 단위 — 명시 시점(연·월·상대 기간·나이) 규칙 **뒤**에 둔다(2026-10-30 점검: '지금
    # 대운이 안 좋은데 내년엔?'·'2030년 3월에 대운이 바뀌나요?'가 내년·2030-03 을 잃고 대운 단위로
    # 빠지던 결함). 대운 낱말이 섞여도 시점이 명시됐으면 그 시점이 창이고, 대운 관점 지시는
    # chat_service 가 '대운' 키워드로 따로 붙인다. 개방형 '언제'(C2)보다는 앞이다('대운이 언제
    # 바뀌어요?').
    # C14c(2026-12-11) '운이 바뀌는 신호인가요'·'운이 좋아지는 시기에 뭘 해야' — 대운이라는 낱말이
    # 없어도 지금 대운과 가장 가까운 교운을 묻는 질문이다(종전엔 범위 좁힘 안내로 반려). '좋은
    # 대운이라는데 왜 힘들까요'도 지금 대운을 묻는다. 명시 시점 규칙 뒤라 '내년에 운이 바뀌나요'는
    # 그대로 내년이다.
    if (
        DAEWOON_UNIT_RE.search(text)
        or is_luck_shift_question(text)
        or ("대운" in text and is_good_luck_hard_question(text))
    ):
        return TimeRange(
            type="relative", granularity=Granularity.DAEWOON, urgency=urgency,
        ), TimeScope.DAEWOON_UNIT

    # C14b 대운 시기 질문('언제쯤 대운이 들어오나요'·'좋은 대운은 언제') → 평생 창
    # (전 대운 역할 흐름). '2028년에 좋은 대운이 오나요?'는 C6 이 먼저 2028 로 잡는다.
    if is_daewoon_when_question(text):
        lo_age, hi_age = LIFE_STAGE_AGE_RANGES["평생"]
        start = end = None
        if birth_year is not None:
            start = str(birth_year + lo_age)
            end = str(birth_year + hi_age)
        return TimeRange(
            type="relative", granularity=Granularity.DAEWOON,
            life_stage="평생", start=start, end=end, urgency=urgency,
        ), TimeScope.LIFE_STAGE

    # C2a 개방형 '몇 년도'(2026-10-28 데굴님 승인) — "해외에서 일한 운이 몇년도에 있어?"는 연 단위
    # 시점 탐색이다. '언제'와 달리 연 입도를 명시했으므로 granularity=YEAR 로 두고, 답변 지평은
    # horizon 이 '향후 5년(연 단위) + 이후 기간 지정 안내'로 잡는다.
    if YEAR_WHEN_RE.search(text):
        return TimeRange(
            type="open_when", granularity=Granularity.YEAR, urgency=urgency,
        ), TimeScope.MID_TERM

    # C2 개방형 "언제".
    if "언제" in text:
        granularity = Granularity.HOUR if hour_level else Granularity.MONTH
        return TimeRange(
            type="open_when", granularity=granularity, urgency=urgency,
        ), TimeScope.MID_TERM

    # C17/C18 단독 — 시간대/단위 지정만 있는 경우.
    if hour_level:
        return TimeRange(
            type="relative", granularity=Granularity.HOUR, urgency=urgency,
        ), TimeScope.HOUR_LEVEL
    if override:
        unit = {"대운": Granularity.DAEWOON, "연": Granularity.YEAR,
                "월": Granularity.MONTH, "일": Granularity.DAY,
                "주": Granularity.DAY}[override.group(1)]
        return TimeRange(
            type="relative", granularity=unit, granularity_override=True,
            urgency=urgency,
        ), TimeScope.MID_TERM

    # C1 무시점 — 분야 기본 기간은 Rewriter가 적용.
    return None, TimeScope.TIMELESS


def bucket_to_range(
    label: str, today: date, current_month_label: str | None = None
) -> tuple[TimeRange | None, TimeScope]:
    """시점 버킷(TimeBucketClassifier 출력) → 결정론 TimeRange. today 기준 계산.

    합성 버킷(rolling_week·rolling_month·this_month·next_month·this_year·next_year)만
    범위를 만들고, vague_future·past_retro·timeless·미등록은 (None, TIMELESS)로 둔다(합성하지
    않고 다운스트림이 처리 — 막연 미래/과거 회고/구조 질문 경로 보존). 규칙 파서가 시점을 못
    잡았을 때만 호출되는 보조 경로다(rules-first).
    """
    this_month = current_month_label or f"{today.year}-{today.month:02d}"
    if label == "rolling_week":
        return TimeRange(
            type="relative", granularity=Granularity.DAY,
            start=today.isoformat(), end=(today + timedelta(days=6)).isoformat(),
        ), TimeScope.SHORT_TERM
    if label == "rolling_month":
        return TimeRange(
            type="relative", granularity=Granularity.DAY,
            start=today.isoformat(), end=(today + timedelta(days=30)).isoformat(),
        ), TimeScope.MID_TERM
    if label == "this_month":
        return TimeRange(
            type="relative", granularity=Granularity.MONTH,
            start=this_month, end=this_month,
        ), TimeScope.SHORT_TERM
    if label == "next_month":
        key = shift_month_label(this_month, 1)
        return TimeRange(
            type="relative", granularity=Granularity.MONTH, start=key, end=key,
        ), TimeScope.SHORT_TERM
    if label == "this_year":
        year_key = str(today.year)
        return TimeRange(
            type="relative", granularity=Granularity.YEAR, start=year_key, end=year_key,
        ), TimeScope.MID_TERM
    if label == "next_year":
        year_key = str(today.year + 1)
        return TimeRange(
            type="relative", granularity=Granularity.YEAR, start=year_key, end=year_key,
        ), TimeScope.MID_TERM
    return None, TimeScope.TIMELESS


# ── 시간 제약 역할 분류 (2026-07-14 시점 정합 P1) ──────────────────────────
#
# 실측 결함: "2026년 27년은 초딩때라 의미없고 2033년 시험운 합격운이 중요해"에서
# C6이 첫 4자리 연도(2026)만 잡아 배제 대상이 스레드 시점으로 저장·승계됨.
# 처음/마지막 연도의 기계적 선택을 금지하고, 모든 연도 표현을 추출해 술어·접속
# 관계로 역할(target/excluded/comparison/correction/…)을 부여한 뒤 담화상 중심
# 시점을 결정한다. 우선순위: 명시적 정정 > 명시적 요청 대상 > 긍정 절 중심 >
# (승계는 대화 엔진 몫) > 단순 언급.

# 배제 술어 — 연도 그룹 뒤 창(다음 그룹 전까지)에서 탐지. '아니라/말고/됐고'는
# 정정 접속을 겸한다(_CORRECTION_MARK_RE).
_NEG_PRED_RE = re.compile(
    r"의미\s*없|필요\s*없|중요하지\s*않|소용\s*없|상관\s*없[다어고]|빼고|제외|말고"
    r"|아니라|아니고|[은는]\s*됐고|넘어가|안\s*봐도|보지\s*마|이미\s*지났|다\s*지난"
)
# 요청·중요 술어 — 명시적 분석 대상 신호.
_POS_PRED_RE = re.compile(
    r"중요|궁금|봐\s*줘|봐줘|보고\s*싶|알려|어때|결론|기준|중심|봐야|볼래|보자"
    r"|필요해|다시\s*봐|풀어|중점"
)
# 정정 접속 — 앞 그룹 배제 + 뒤 그룹이 정정 시점(correction).
_CORRECTION_MARK_RE = re.compile(r"말고|아니라|아니고|[은는]\s*됐고|까지는\s*아니고")
# 비교 신호 — 복수 그룹이 모두 비교 대상(comparison, 스팬 유지).
_COMPARE_MARK_RE = re.compile(r"비교|둘\s*중|중\s*(?:언제|어디|뭐|누가|어느)|어느\s*(?:해|쪽)|vs")
# 과거 서술절 — 연도 그룹 뒤 창에서 과거형 음절(종성 ㅆ) + 연결어미. 그 연도는 지난 일을
# 가리키는 배경(reference)이고 분석 대상이 아니다('올해 떨어졌는데 내년엔 붙을까?', 2026-11-11).
_PAST_CONNECTIVE_RE = re.compile(r"([가-힣])(?:는데|더니|지만|으니|어서|고\b|고\s)")
_SSANG_SIOT_JONG = 20  # 한글 음절 종성 인덱스 — ㅆ
# 가정 신호 — 그룹 직후 어미('2030년이라면').
_HYPO_TAIL_RE = re.compile(r"^\s*(?:이?라면|이면)")
# 연도 그룹 내부 구분자 — 이것만으로 이어지면 같은 그룹("2026년 27년", "2026, 2027년").
_YEAR_SEP_RE = re.compile(r"^[\s,·~\-—∼과와랑년및]*(?:이랑)?[\s,·~\-—∼과와랑년및]*$")
# 범위 연결 짝 — 'A년부터 B년까지'·'A년에서 B년 사이/동안'만 한 그룹(스팬 A~B)으로 묶는다
# (2026-09-20 데굴님 지적: '부터'가 그룹을 끊어 끝 연도만 대상이 되던 결함). 짝이 없는
# '에서'('2027년에서 2028년으로 미뤄도')·'그리고'(비교 나열)는 종전대로 그룹을 끊는다.
_YEAR_RANGE_OPEN_RE = re.compile(r"^\s*년?\s*(?:부터|에서)(?:는|라도|만)?\s*$")
_YEAR_RANGE_CLOSE_RE = re.compile(r"^\s*년?\s*(?:까지|사이|동안)")
# 상대 연도 어휘(정규식 → 올해 기준 차이) — 배제/정정 구문에 흔한 '올해 말고 내년' 지원.
# '이 해' 표기는 C6 과 같은 THIS_YEAR_PATTERN 을 쓴다('올 한 해 말고 내년').
_REL_YEAR_WORDS = {THIS_YEAR_PATTERN: 0, "내년": 1, "내후년": 2}


def _year_mentions(text: str, today: date) -> list[tuple[int, int, int]]:
    """텍스트의 연 단위 언급을 (연도, 시작, 끝) 목록으로 추출한다.

    4자리 연도(년 선택)·상대 연도 어휘(올해/내년…)는 항상, 2자리 축약 연도('27년')는
    4자리 연도가 앞서 등장한 체인 문맥에서만 잡는다(C6b 오탐 가드 동일 + '생' 제외).
    """
    out: list[tuple[int, int, int]] = []
    # (?!\s*년?\s*생) — '2020년생'·'2020생' 출생 표기 제외(년? 백트래킹으로 가드가
    # 비켜가지 않도록 소비 전에 검사).
    for m in re.finditer(r"(?<!\d)(20\d{2})(?!\d)(?!\s*년?\s*생)\s*년?", text):
        out.append((int(m.group(1)), m.start(), m.end()))
    for word, off in _REL_YEAR_WORDS.items():
        for m in re.finditer(word, text):
            # '내후년'이 '내년'으로 중복 매칭되지 않게 더 긴 어휘 우선(스팬 겹침 제거는 아래).
            out.append((today.year + off, m.start(), m.end()))
    first_full = min((s for _, s, _ in out), default=None)
    if first_full is not None:
        for m in re.finditer(
            r"(?<![\d.])(\d{2})\s*년(?!\s*(?:후|뒤|동안|간|내|째|차|생))", text
        ):
            if m.start() < first_full or m.group(1).startswith("20"):
                continue
            yy = int(m.group(1))
            if any(s <= m.start() < e for _, s, e in out):  # 4자리 연도의 꼬리 재매칭 방지
                continue
            out.append((2000 + yy if yy <= 69 else 1900 + yy, m.start(), m.end()))
    # 스팬 겹침 제거(긴 매칭 우선: '내후년' > '내년') 후 위치순 정렬.
    out.sort(key=lambda t: (t[1], -(t[2] - t[1])))
    dedup: list[tuple[int, int, int]] = []
    for y, s, e in out:
        if dedup and s < dedup[-1][2]:
            continue
        dedup.append((y, s, e))
    return dedup


def _is_past_syllable(ch: str) -> bool:
    """과거 선어말어미가 축약된 음절(했·됐·졌·었·았 …)인가 — 종성 ㅆ, '있'·'겠' 제외."""
    return (
        "가" <= ch <= "힣" and ch not in "있겠"
        and (ord(ch) - 0xAC00) % 28 == _SSANG_SIOT_JONG
    )


def _past_connective_pos(window: str) -> int | None:
    """창 안 첫 과거 서술 연결절('떨어졌는데'·'힘들었지만')의 위치(없으면 None)."""
    for m in _PAST_CONNECTIVE_RE.finditer(window):
        if _is_past_syllable(m.group(1)):
            return m.start()
    return None


def extract_time_constraints(text: str, today: date) -> list[TimeConstraintItem]:
    """연 단위 시간 표현을 전수 추출해 담화 역할을 부여한다 (P1).

    처리 순서: ①연도 언급 전수 추출 ②인접 언급의 그룹핑(구분자만 사이에 있으면
    같은 그룹 — "2026년 27년") ③그룹별 술어 창(다음 그룹 전까지) 분석 ④역할 분류
    ⑤같은 연도가 배제·대상 양쪽에 놓이면 나중 긍정이 승리(명시적 재요청 해제).

    Returns:
        위치순 TimeConstraintItem 목록. 연도 언급이 없으면 [].
    """
    mentions = _year_mentions(text, today)
    if not mentions:
        return []
    # ② 그룹핑 — 사이 텍스트가 구분자뿐이면 같은 그룹.
    groups: list[list[tuple[int, int, int]]] = [[mentions[0]]]
    for cur in mentions[1:]:
        prev_end = groups[-1][-1][2]
        between = text[prev_end:cur[1]]
        if _YEAR_SEP_RE.match(between) or (
            _YEAR_RANGE_OPEN_RE.match(between) and _YEAR_RANGE_CLOSE_RE.match(text[cur[2]:])
        ):
            groups[-1].append(cur)
        else:
            groups.append([cur])
    comparison = bool(_COMPARE_MARK_RE.search(text)) and len(groups) >= 2

    # 그룹별 술어 창(다음 그룹 전까지)과, 창에 과거형 음절이 하나도 없는 그룹 — 과거 서술절
    # 배경(reference) 판정은 '뒤에 과거형이 아닌 그룹이 있을 때'만 한다(둘 다 지난 일이면
    # 종전대로 단순 언급 — '2025년에 결혼했는데 2026년에 이혼했어').
    windows = [
        text[grp[-1][2]:(groups[gi + 1][0][1] if gi + 1 < len(groups) else len(text))]
        for gi, grp in enumerate(groups)
    ]
    non_past = [not any(_is_past_syllable(ch) for ch in w) for w in windows]

    items: list[TimeConstraintItem] = []
    prev_neg_correction = False  # 직전 그룹이 정정 접속으로 배제됐는가
    for gi, grp in enumerate(groups):
        g_start, g_end = grp[0][1], grp[-1][2]
        window = windows[gi]
        past_pos = _past_connective_pos(window) if any(non_past[gi + 1:]) else None
        years = sorted(y for y, _, _ in grp)
        span_text = text[g_start:g_end]
        neg = _NEG_PRED_RE.search(window)
        pos = _POS_PRED_RE.search(window)
        role: TimeConstraintRole
        reason = ""
        if neg and (not pos or neg.start() < pos.start()):
            # 부정 술어가 먼저 — 배제. 창 안 긍정 술어는 다음 그룹 몫일 수 있으나,
            # 창은 다음 그룹 앞에서 끊기므로 이 그룹에 대한 술어만 남는다.
            role = TimeConstraintRole.EXCLUDED
            reason = neg.group(0)
        elif _HYPO_TAIL_RE.match(window):
            role = TimeConstraintRole.HYPOTHETICAL
            reason = "가정 어미"
        elif prev_neg_correction:
            role = TimeConstraintRole.CORRECTION
            reason = "정정 접속 뒤 제시"
        elif comparison:
            role = TimeConstraintRole.COMPARISON
            reason = "비교 구문"
        elif past_pos is not None and (not pos or past_pos < pos.start()):
            role = TimeConstraintRole.REFERENCE
            reason = "과거 서술절"
        elif pos:
            role = TimeConstraintRole.TARGET
            reason = pos.group(0)
        else:
            role = TimeConstraintRole.MENTION
        prev_neg_correction = (
            role is TimeConstraintRole.EXCLUDED
            and bool(_CORRECTION_MARK_RE.search(window))
        )
        items.append(TimeConstraintItem(
            role=role, start_year=years[0], end_year=years[-1],
            source_span=span_text, reason=reason,
        ))

    # ⑤ 재요청 해제 — 같은 연도가 EXCLUDED와 (TARGET|CORRECTION) 양쪽이면 긍정이 승리.
    positive_years: set[int] = set()
    for it in items:
        if it.role in (TimeConstraintRole.TARGET, TimeConstraintRole.CORRECTION):
            positive_years.update(range(it.start_year, it.end_year + 1))
    return [
        it for it in items
        if not (
            it.role is TimeConstraintRole.EXCLUDED
            and set(range(it.start_year, it.end_year + 1)) <= positive_years
        )
    ]


def resolve_time_target(items: list[TimeConstraintItem]) -> tuple[int, int] | None:
    """제약 목록에서 담화상 중심 연도 스팬을 결정한다 (P1 우선순위).

    명시적 정정 > 명시적 요청 대상 > 비교(전체 스팬) > 단일 단순 언급.
    배제(EXCLUDED)·가정(HYPOTHETICAL)은 절대 중심 시점이 되지 않는다.
    복수 그룹이 모두 단순 언급이면 None(모호 — 기존 규칙·승계에 양보).
    """
    def _span(role: TimeConstraintRole) -> tuple[int, int] | None:
        ys = [
            y for it in items if it.role is role
            for y in (it.start_year, it.end_year)
        ]
        return (min(ys), max(ys)) if ys else None

    for role in (TimeConstraintRole.CORRECTION, TimeConstraintRole.TARGET):
        span = _span(role)
        if span is not None:
            return span
    span = _span(TimeConstraintRole.COMPARISON)
    if span is not None:
        return span
    mentions = [it for it in items if it.role is TimeConstraintRole.MENTION]
    if len(mentions) == 1:
        return mentions[0].start_year, mentions[0].end_year
    return None


# 현재 날짜/시기 진술 절 — '오늘은 7월 22일이고'·'지금은 7월인데' 류. 날짜가 목적어가 아니라
# 화자의 현재 위치 설명이므로 시점 추출 대상에서 제외한다(연결어미 필수 — '7월 22일 운세'
# 같은 대상 지정과 구분).
_TODAY_DATE_STATEMENT_RE = re.compile(
    r"(?:오늘|지금)은?\s*(?:\d{4}년\s*)?\d{1,2}월(?:\s*\d{1,2}일)?"
    r"(?:이고|이며|인데|이라서|이니까|이라|이야|이잖아|입니다|이에요|이지)"
)


# 안 되고 있는 형편을 말한 배경 절의 시점어(2026-12-19 부동산 매매운 대조 dry-run: "올해 집이 안
# 팔리는데 언제 팔릴까요?"의 질문 기간이 올해로 고정돼, '언제'를 올해 안에서만 찾았다). '올해'는
# 지금까지 안 된 기간을 말한 것이고 묻는 때는 그 뒤다. 조건: 시점어(올해·이번 달) + 부정(안·못)
# 용언 + 이어 주는 어미(는데·서·지만·네·면) + 뒤에 '언제'. '올해 안에 언제'(안=범위)·'올해
# 이직하려는데 언제가 좋을까요'(부정 없음)는 해당하지 않는다. 붙여 쓴 부정('안되는데')은 흔한
# 용언 머리만 받는다('안정되는데'를 부정으로 읽지 않기 위해).
_BACKGROUND_NEG_TIME_RE = re.compile(
    r"(?P<t>올해|금년|이번\s*해|이번\s*달|이달)(?:에는|에도|는|은|도|엔|에)?(?=\s)"
    r"(?P<body>[^.?!\n,]{0,24}?(?<![가-힣])"
    r"(?:(?:안|못)\s+(?!에\b)[가-힣]|안(?=팔|되|돼|나가|구해|풀리|잡히|생기|들어)|못(?=팔|구하|찾|하고|했))"
    r"[가-힣 ]{0,12}?(?:는데|은데|인데|서|지만|네요|네|면))"
    r"(?=[^.?!\n]{0,30}언제)"
)


def strip_background_negative_time(text: str) -> str:
    """안 되고 있는 형편을 말한 배경 절에서 시점어만 지운 본문(자릿수 보존).

    "올해 집이 안 팔리는데 언제 팔릴까요?" → "   집이 안 팔리는데 언제 팔릴까요?". 조건에 맞지
    않으면 원문을 그대로 돌려준다.
    """
    def _blank(m: re.Match[str]) -> str:
        whole = m.group(0)
        head_len = m.start("body") - m.start()
        return " " * head_len + whole[head_len:]

    return _BACKGROUND_NEG_TIME_RE.sub(_blank, text)


# 명절 앵커(2026-09-17 실로그: "추석 전에 들어올까 아니면 추석 후에" — 추석이 시점으로 파싱되지
# 않아 월운으로만 답했다). 음력 명절은 음력→양력 변환(캘린더 규칙, 명리 계산 아님). '설'은
# '설명·설득' 오탐을 막기 위해 명절 문맥 접미가 있을 때만 잡는다.
_HOLIDAY_RES: tuple[tuple[re.Pattern[str], str, str, int, int], ...] = (
    (re.compile(r"추석|한가위"), "추석", "lunar", 8, 15),
    (
        re.compile(r"설날|구정|음력\s*설|설\s*(?:연휴|명절|전에|후에|전후|때|지나)"),
        "설날", "lunar", 1, 1,
    ),
    (re.compile(r"신정"), "신정", "solar", 1, 1),
    (re.compile(r"크리스마스|성탄절"), "크리스마스", "solar", 12, 25),
)
# 이만큼 지난 명절까지는 '올해 것'(회고·직후 질문), 그보다 지나면 내년.
_HOLIDAY_PAST_GRACE_DAYS = 45


def _holiday_date(kind: str, month: int, day: int, year: int) -> date:
    if kind == "lunar":
        return lunar_to_solar(date(year, month, day), False)
    return date(year, month, day)


def holiday_anchor(text: str, today: date) -> AnchorDate | None:
    """텍스트의 명절 표현 → 가장 가까운 해당 명절 양력 날짜 앵커(없으면 None)."""
    for pat, label, kind, month, day in _HOLIDAY_RES:
        if not pat.search(text):
            continue
        try:
            this_year = _holiday_date(kind, month, day, today.year)
            target = (
                this_year
                if (today - this_year).days <= _HOLIDAY_PAST_GRACE_DAYS
                else _holiday_date(kind, month, day, today.year + 1)
            )
        except (ValueError, KeyError, IndexError):
            return None
        return AnchorDate(label=label, date=target.isoformat())
    return None


def _attach_holiday_anchor(
    text: str, today: date, tr: TimeRange | None, scope: TimeScope
) -> tuple[TimeRange | None, TimeScope]:
    """명절 앵커를 시점 결과에 붙인다 — 시점이 없으면 그 명절이 든 달(단일 달)로 세운다."""
    anchor = holiday_anchor(text, today)
    if anchor is None:
        return tr, scope
    if tr is None:
        ym = anchor.date[:7]
        return TimeRange(
            type="absolute", granularity=Granularity.MONTH, start=ym, end=ym,
            anchor_dates=[anchor],
        ), TimeScope.SHORT_TERM
    if any(a.date == anchor.date for a in tr.anchor_dates):
        return tr, scope
    return tr.model_copy(update={"anchor_dates": [*tr.anchor_dates, anchor]}), scope


def parse_time_with_constraints(
    text: str,
    today: date,
    birth_year: int | None = None,
    current_month_label: str | None = None,
    sunday_week: bool = False,
) -> tuple[TimeRange | None, TimeScope, list[TimeConstraintItem]]:
    """parse_time + 연 단위 제약 해소 — 배제 연도가 시점으로 뽑히는 것을 교정한다.

    기존 18패턴 결과를 유지하되, ①결과가 없거나 ②결과의 연도가 배제 연도이거나
    ③복수 연도 그룹의 중심 스팬과 다르면 연/월 단위에 한해 재조준(retarget)한다.
    나이·구간묶음·데드라인·앵커 등 복합 표현은 손대지 않는다(회귀 0 원칙).

    Returns:
        (TimeRange | None, TimeScope, 제약 목록). 제약 목록은 배제 지속(P2)·LLM
        서술 제한에 쓰인다.
    """
    # 현재 날짜 '진술' 제거 — "오늘은 7월 22일이고 이사는 미래의 일이야"처럼 오늘 날짜를
    # 맥락으로 언급한 절은 분석 대상 시점이 아니다(2026-07-22 실로그: 시제 정정 발화의
    # '7월 22일'이 explicit 시점으로 채택돼 미래 이사 질문이 오늘 일운으로 앵커됨).
    # 진술 절만 제거하므로 "오늘 운세 봐줘"류 순수 '오늘' 요청은 영향 없다.
    text = _TODAY_DATE_STATEMENT_RE.sub(" ", text)
    text = normalize_korean_counts(text)  # 제약 추출도 같은 정규화 본문을 본다
    # 사건 보고 절('오늘 집이 팔렸어')의 시점어는 사건이 일어난 때다 — 보고 절 밖에 시점이 따로
    # 있으면 그 시점이 질문 대상이다(2026-11-21 데굴님 실답: "오늘 집이 팔렸어. 2월 12일 정도 이사를
    # 해야해"가 오늘로 잡혀 내년 2월 이사를 오늘 일진으로 풀었다). 보고 절 밖에 시점이 없으면
    # 종전대로 둔다('오늘 면접 봤는데 붙을까'는 오늘).
    _residual = strip_event_report_clauses(text)
    if _residual != text:
        _r_tr, _ = parse_time(_residual, today, birth_year, current_month_label, sunday_week)
        if _r_tr is not None or holiday_anchor(_residual, today) is not None:
            text = _residual
    # 배경 절의 시점어('올해 집이 안 팔리는데 언제 …')는 묻는 때가 아니다 — 지우고 읽는다. 다른
    # 시점이 없으면 시점 미확정(개방형 '언제')이 된다.
    text = strip_background_negative_time(text)
    tr, scope = parse_time(text, today, birth_year, current_month_label, sunday_week)
    tr, scope = _attach_holiday_anchor(text, today, tr, scope)
    items = extract_time_constraints(text, today)
    if not items:
        return tr, scope, items
    excluded_years = {
        y for it in items if it.role is TimeConstraintRole.EXCLUDED
        for y in range(it.start_year, it.end_year + 1)
    }
    target = resolve_time_target(items)
    multi_group = len(items) >= 2

    def _tr_year(t: TimeRange) -> int | None:
        key = t.start or t.end
        return int(key[:4]) if key and key[:4].isdigit() else None

    retargetable = tr is None or (
        tr.type in ("absolute", "relative")
        and tr.granularity in (Granularity.YEAR, Granularity.MONTH)
        and not tr.ranges and tr.age is None and not tr.anchor_dates
    )
    if not retargetable:
        return tr, scope, items
    naive_year = _tr_year(tr) if tr is not None else None
    naive_excluded = naive_year is not None and naive_year in excluded_years
    if target is not None:
        y1, y2 = target
        needs_fix = tr is None or naive_excluded or (
            (multi_group or y1 != y2)  # 복수 그룹 또는 한 그룹 복수 연도 스팬(비교 나열)
            and tr.granularity is Granularity.YEAR
            and (tr.start, tr.end) != (str(y1), str(y2))
        )
        if needs_fix:
            if tr is not None and tr.granularity is Granularity.MONTH and naive_excluded:
                # '2026년 말고 2033년 3월' — 월 유지, 연도만 교체.
                fix = {
                    "start": tr.start and f"{y1}{tr.start[4:]}",
                    "end": tr.end and f"{y1}{tr.end[4:]}",
                }
                return tr.model_copy(update=fix), scope, items
            return TimeRange(
                type="absolute", granularity=Granularity.YEAR,
                start=str(y1), end=str(y2),
                urgency=tr.urgency if tr is not None else None,
            ), TimeScope.MID_TERM, items
    elif naive_excluded:
        # 언급된 연도가 전부 배제 — 시점 미확정으로 되돌린다(승계·재질문 경로가 처리,
        # 승계 시 배제 창 회피는 대화 엔진 가드 몫).
        return None, TimeScope.TIMELESS, items
    return tr, scope, items
