"""답변 시간 지평(Horizon) 정책 — 무시점 미래 질문의 서술 범위 산출.

2026-07-09 데굴님 지시: 답변이 질문의 시간 지평보다 장기로 흐르는 경향 교정.
기존에는 시점 없는 미래 질문이 전부 10년 연 단위 digest(vague_future)로 빠졌으나,
질문 유형별로 지평을 다르게 잡는다:

- 즉시형("지금 돈이 필요한데") → 향후 3개월 월 단위
- 시도·전망형("부업 해볼까, 성공할까") → 향후 6개월 월 단위 + 5년 연 단위
- 구조 결정형(사업·퇴사·이혼 등 인생 구조 변경) → 원국 적합성 + 현재 대운 +
  향후 5년 연 단위 + 당장 3개월 월 흐름
- 그 외 무시점 분야 질문 → 분야별 기본 기간(docs/03 B3·docs/08 C1,
  rewriter.DEFAULT_PERIOD_MONTHS — 기존 dead code를 여기서 소비)
- 명시적 장기 질문(대운·인생 흐름)만 기존 10년 digest 유지(None 반환)

지평 밖 서술은 금지하되 답변 끝 '더 먼 흐름은 이어서 물어보라' 한 줄 안내만 허용
(2026-07-09 확정). 감지는 규칙 기반 — LLM 판정 금지(절대원칙 1).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace

from saju_shared_types.events import EventKey
from saju_shared_types.intent import IntentJson, QueryType, TimeScope

from .job_move_gain import JOB_MOVE_RE
from .job_separation import is_bare_job_separation, is_job_separation
from .rewriter import DEFAULT_PERIOD_MONTHS
from .time_parser import YEAR_WHEN_RE

#: '몇 년도' 질문의 연 단위 지평(년) — 2026-10-28 데굴님: "향후 5년을 기준으로 봤을 때는 이러하다"로
#: 서술하고, 그 이후는 기간을 지정해 달라고 안내한다. 지정된 기간은 다음 턴의 절대 창이 된다.
YEAR_WHEN_SPAN_YEARS = 5
#: 횡재(로또·복권) '몇 년도' 질문의 연 단위 지평(년) — 2026-12-21 데굴님: "10년으로 넓히자".
#: 횡재 유입 표지인 편재 천간은 10년에 한 번 온다 — 5년 창으로는 절반쯤의 명식에서 그 해가 창
#: 밖에 놓인다(실답 명식: 유입 표지가 올해+6·+7년). 다른 주제의 '몇 년도'는 5년 그대로다.
YEAR_WHEN_WINDFALL_SPAN_YEARS = 10

# 유형 감지(우선순위: 장기/개방형시기 제외 > 구조 결정 > 즉시 > 시도·전망 > 분야 기본).
_LONG_TERM_RE = re.compile(r"대운|인생\s*전체|인생\s*흐름|평생|장기적|10년|노후|말년")
# 개방형 '언제' 질문 — 2026-06-18 확정(10년 연 digest + 연도 지정 유도) 보존.
# 12개월로 좁혀 특정 달을 단정하던 결함의 보완책이므로 지평 정책 밖에 둔다.
_OPEN_WHEN_RE = re.compile(r"언제|어느\s*(해|때|시기)|때를|시기를|타이밍")
_STRUCTURAL_RE = re.compile(r"사업|창업|폐업|퇴사|그만두|그만둘|이혼|전업|이민|귀농|독립")
_IMMEDIATE_RE = re.compile(r"지금|당장|급하|급전|급히|빨리|이번\s*(달|주)")
# 일터를 옮기는 일이 타고난 구조에 맞는지 묻는 질문(2026-12-31) — "이직할수록 연봉이 오르는
# 사주야?" · "이직을 자주 하는 게 나한테 맞아?" · "한 회사에 오래 다니는 게 좋을까 옮기는 게
# 좋을까?". 시점을 묻지 않고 구조를 묻는데도 분야 기본 12개월 지평을 타 달 이야기로 답했다.
# 질문 분류 결과에 기대지 않고 문자열 표지로만 본다(옮기는 일을 가리키는 말 + 구조·비교 표지).
_JOB_MOVE_TRAIT_RE = re.compile(
    r"사주(야|니|냐|인가|일까|예요|에요|인지|입니까|인가요|일까요|인\s*건가)|팔자|체질"
    r"|(나|저|내|제)\s*(한테|에게|게)\s*맞|할수록"
    r"|(자주|여러\s*번)\s*(하|옮|바꾸|다니)"
    r"|(오래\s*다니|한\s*(회사|직장|곳)).{0,24}(옮기|옮길|옮겨|이직)"
    r"|(옮기|옮길|옮겨|이직).{0,24}오래\s*다니"
)
_VENTURE_RE = re.compile(
    r"해\s*볼까|해도\s*될까|시작해\s*볼|성공할|잘\s*될까|될까요|될\s*수\s*있을까|어떨까|도전"
)


@dataclass(frozen=True)
class HorizonPolicy:
    """무시점 미래 질문 1건의 답변 지평.

    months_detail: 월 단위 상세 창(개월). years_span: 연(세운) 단위 서술 범위(년,
    0=연 digest 없음). natal_fit: 원국 적합성 중심 구성(구조 결정형).
    """

    # immediate | venture | structural | natal_trait | domain_default | transactional_when
    kind: str
    months_detail: int
    years_span: int
    natal_fit: bool
    label: str  # 디렉티브·로그용 지평 설명
    # 진입 사건(입사·이직) — 답을 '움직이는 달(제안·접수·면접) + 성사 달(입사)' 두 칸으로 낸다
    # (EMPLOYMENT_HISTORY_CALIBRATION.md §4, 2026-10-22). 구조 결정형·택일에는 붙이지 않는다.
    entry_window: bool = False


#: 진입 사건 키 — 두 칸 지시가 붙는 사건.
_ENTRY_EVENT_KEYS: frozenset[EventKey] = frozenset({EventKey.JOB_GAIN, EventKey.CAREER_CHANGE})
#: 진입 사건 두 칸 지시(리드타임 기본 1~2개월 — 사용자가 말한 값이 있으면 그 값).
ENTRY_WINDOW_DIRECTIVE = (
    "[진입 시기 두 칸] 입사·이직처럼 '들어가는' 사건은 입사·계약이 맺어질 수 있는 유력한 달과 "
    "그보다 한두 달 앞의 움직이는 달(제안·접수·면접)을 나눠 말하라. 어느 달이 유력한 달이고 어느 "
    "달이 약하지만 가능성 있는 달인지는 [진입 시기 두 칸 — 엔진 배정] 블록을 따르고(없으면 사건 "
    "후보가 강한 달을 유력한 달로), 움직이는 달은 유력한 달 한두 달 앞으로 잡고 사용자가 자기 "
    "리드타임(예: 보통 한 달)을 말했으면 그 값을 쓰라. "
    "행동 제안(지원·주변에 알리기)은 움직이는 달에 붙이고 유력한 달에는 결과를 단정하지 말 것. "
    "첫 문단은 엔진 배정 블록이 정한 틀('유력한 달을 찾아보니 ○월…')로 달 이름을 들어 시작하고, "
    "사용자가 특정 달을 물었으면 그 달이 유력한 달인지·약하지만 가능성 있는 달인지·움직이는 "
    "달인지부터 밝혀라. '달이 없다'는 선언으로 시작하지 말 것. 연도는 '2027년'처럼 숫자로 쓰고 "
    "'내년·내후년' 같은 상대 표현은 쓰지 말 것(한 해가 밀리는 오류가 났다). "
    "과거 사례의 회사명·고용주는 언급하지 말 것."
)


def year_when_span_years(intent: IntentJson) -> int:
    """'몇 년도' 질문의 연 단위 지평(년) — 횡재 사건이면 10년, 그 밖은 5년.

    지평 정책과 대화 계층('그 이후는?' 후속 창의 시작 해)이 같은 값을 쓴다.
    """
    if EventKey.WINDFALL in {intent.event_key, *intent.event_keys}:
        return YEAR_WHEN_WINDFALL_SPAN_YEARS
    return YEAR_WHEN_SPAN_YEARS


#: 진입 시기 두 칸을 싣지 않는 지평 종류 — 지평 지시가 첫 문단의 틀을 따로 정하는 종류다
#: (구조 결정형 "원국 기준 적합성을 먼저"·구조 질문 "달별 흐름은 풀지 말 것"·택일 "추천일을 먼저"·
#: 몇 년도 "월별 나열은 하지 말고"). `resolve_horizon` 이 이 종류에는 `entry_window` 를 켜지 않고,
#: 호출부(chat `_entry_window_directive_needed`)도 두 칸 지시를 따로 붙이지 않는다. 종전에는
#: 호출부가 지평이 두 칸을 끈 경우를 '지평이 안 붙였다'로 읽고 다시 붙여, "첫 문단은 '유력한 달을
#: 찾아보니 ○월…'로 시작"과 지평의 첫 문단 지시가 같은 입력에 실렸다(2027-01-01 후속: 구조 질문·
#: 몇 년도 / 후속 2: 택일·구조 결정형).
ENTRY_WINDOW_OFF_KINDS: frozenset[str] = frozenset(
    {"structural", "natal_trait", "date_window", "year_when"}
)


def resolve_horizon(question: str, intent: IntentJson) -> HorizonPolicy | None:
    """무시점 미래 질문의 지평 정책을 정한다. 명시적 장기 질문은 None(10년 digest 유지).

    호출 측(chat)은 vague_future(시점 미지정·미래·비구조 질문)에서만 호출한다 —
    명시 시점·과거 회고·CHART_ANALYSIS·택일은 기존 경로가 담당.
    진입 사건(job_gain·career_change)이면 구조 결정형·택일을 뺀 모든 지평에 `entry_window`를 켠다.
    """
    policy = _resolve_horizon_kind(question, intent)
    if (
        policy is not None
        and policy.kind not in ENTRY_WINDOW_OFF_KINDS
        and intent.event_key in _ENTRY_EVENT_KEYS
    ):
        return replace(policy, entry_window=True)
    return policy


def _resolve_horizon_kind(question: str, intent: IntentJson) -> HorizonPolicy | None:
    """지평 종류 판정(entry_window 제외)."""
    # 택일(날 고르기) 질문은 탐색 창(오늘부터 약 한 달 — 이번 달·다음 달) 지평이다(2026-10-19 데굴님
    # 승인). 실답: 시점 없는 '이력서 넣기 좋은 날'이 분야 기본 12개월 지평을 타 유력 달 종합·기반
    # 최고
    # 달 '누락 금지' 지시와 함께 2027년 달들을 먼저 풀고, 추천일은 여섯째 문단에 묻혔다.
    if intent.query_type is QueryType.DATE_RECOMMENDATION:
        return HorizonPolicy(
            kind="date_window", months_detail=2, years_span=0, natal_fit=False,
            label="택일 탐색 창(오늘부터 약 한 달)",
        )
    if _LONG_TERM_RE.search(question) or intent.time_scope in (
        TimeScope.LONG_TERM,
        TimeScope.LIFE_STAGE,
        TimeScope.DAEWOON_UNIT,
    ):
        return None
    # '몇 년도에/어느 해에'(연 단위 시점 탐색, 2026-10-28) — 향후 5년 연 단위. '언제'보다 먼저 본다
    # (사건 키 유무와 무관하게 연 입도가 명시됐다). 월 상세 창은 두지 않는다(months_detail=0).
    # 횡재 사건이면 10년(2026-12-21 — `year_when_span_years`).
    if YEAR_WHEN_RE.search(question) or (
        intent.time_range is not None
        and intent.time_range.type == "open_when"
        and intent.time_range.granularity.value == "year"
        and intent.time_scope is not TimeScope.PAST
    ):
        span = year_when_span_years(intent)
        return HorizonPolicy(
            kind="year_when",
            months_detail=0,
            years_span=span,
            natal_fit=False,
            label=f"향후 {span}년(연 단위)",
        )
    if _OPEN_WHEN_RE.search(question):
        # 개방형 시기 탐색. 사건 키가 잡힌 거래형 생활 사건(매도·계약·이사·취업 등)은 3년 전망 지평
        # (2026-10-14 데굴님 승인 — '부동산은 언제쯤 팔릴까'가 10년 digest 로 2034년까지 서술).
        # 2026-06-18 우려(12개월로 좁히면 특정 달 단정)는 3년 창 + 단정 금지 지시로 받는다.
        # 사건 키가 없는 순수 '언제' 질문은 기존 10년 digest(연도 지정 유도) 유지.
        if intent.event_key is not None:
            return HorizonPolicy(
                kind="transactional_when",
                months_detail=12,
                years_span=3,
                natal_fit=False,
                label="앞 12개월 월 단위 + 이후 2년 연 단위(총 3년)",
            )
        return None
    if is_job_move_trait_question(question):
        return HorizonPolicy(
            kind="natal_trait",
            months_detail=3,
            years_span=5,
            natal_fit=True,
            label="원국 구조 + 현재 대운 + 향후 5년(연 단위)",
        )
    # 직장 이탈 계열(해고·퇴사 통보·권고사직 — 한 계열, 2026-10-13)도 퇴사와 같은 구조 결정형이다.
    # 단 이미 겪은 보고일 때만 — "해고 당할까?"(미발생 걱정)는 전망형 경로로 둔다(2026-10-14 검수).
    # 일터 낱말 없는 '잘렸어'(2026-12-11)는 대화 계층이 직업 맥락으로 확인해 직업 변화 사건으로
    # 올린 경우에만 같은 계열로 본다.
    _job_sep = is_job_separation(question) or (
        intent.event_key is EventKey.CAREER_CHANGE and is_bare_job_separation(question)
    )
    if _STRUCTURAL_RE.search(question) or (
        _job_sep and intent.dialogue_act == "reported_event"
    ):
        return HorizonPolicy(
            kind="structural",
            months_detail=3,
            years_span=5,
            natal_fit=True,
            label="원국 적합성 + 현재 대운 + 향후 5년(연 단위) + 당장 3개월",
        )
    if _IMMEDIATE_RE.search(question):
        return HorizonPolicy(
            kind="immediate", months_detail=3, years_span=0, natal_fit=False, label="향후 3개월"
        )
    if _VENTURE_RE.search(question):
        return HorizonPolicy(
            kind="venture",
            months_detail=6,
            years_span=5,
            natal_fit=False,
            label="향후 6개월(월 단위) + 5년(연 단위)",
        )
    months = DEFAULT_PERIOD_MONTHS.get(intent.domain, 3)
    return HorizonPolicy(
        kind="domain_default",
        months_detail=months,
        years_span=0,
        natal_fit=False,
        label=f"향후 {months}개월",
    )


def is_job_move_trait_question(question: str) -> bool:
    """일터를 옮기는 일이 타고난 구조에 맞는지 묻는 질문인가(문자열 표지만 본다).

    옮기는 일을 가리키는 말(이직·옮기다·오래 다니다)과 구조·비교 표지(~하는 사주야·나한테 맞아·
    할수록·자주·오래 다닐까 옮길까)가 함께 있을 때만 참이다. "이직하면 연봉이 오를까?"처럼 지금의
    전망을 묻는 질문은 여기에 들지 않는다(분야 기본 지평 그대로).
    """
    return bool(JOB_MOVE_RE.search(question) and _JOB_MOVE_TRAIT_RE.search(question))


def month_add(label: str, months: int) -> str:
    """'YYYY-MM' 라벨에 개월 수를 더한 라벨(창의 끝 계산용)."""
    year, month = int(label[:4]), int(label[5:7])
    idx = (month - 1) + months
    return f"{year + idx // 12}-{idx % 12 + 1:02d}"


#: 달·해별 흐름을 풀지 않는 턴의 지평 문장 — '월 단위 흐름에 집중하라' 자리에 싣는다.
NO_TIMELINE_SENTENCE = (
    "이 턴은 이 기간의 달·해별 흐름을 풀지 않는다 — 시기는 답에 꼭 필요할 때만 한 문장으로 "
    "가리킬 것."
)


def horizon_directive(policy: HorizonPolicy, *, timeline: bool = True) -> str:
    """지평 강제 디렉티브 — 지평 밖 서술 금지 + 마지막 한 줄 안내만 허용.

    `timeline=False` 는 무엇을 고를지 묻는 턴·앞의 이야기를 이어 묻는 턴처럼 답의 축이 시기가 아닌
    턴에 쓴다 — '월 단위 흐름에 집중하라'·'월 단위로 구체적으로 짚고' 문장을 싣지 않고 그 자리에
    `NO_TIMELINE_SENTENCE` 를 싣는다(한 입력에 '월 단위 흐름에 집중'과 '달별 흐름은 풀지 않는다'가
    같이 들어가 뒤의 지시가 밀리던 결함, 2026-12-28 실답). 지평 창과 그 밖 서술 금지는 그대로다.
    시기가 답인 틀(택일·몇 년도·언제·구조 결정)은 이 인자와 무관하게 종전 문장을 쓴다.
    """
    parts = [
        f"[답변 지평] 이 질문의 답변 지평은 '{policy.label}'이다. "
        "제공된 자료에 더 먼 연·월이 있어도 이 지평 밖 기간은 본문에서 서술하지 말 것."
    ]
    if policy.kind == "natal_trait":
        parts.append(
            "이 질문은 타고난 구조가 그러한지를 묻는다 — ① 원국 기준으로 그런 구조인지 먼저 "
            "답하고 ② 현재 대운이 그 구조를 돕는지 ③ 향후 5년 연 단위로 그 구조가 드러나기 "
            "쉬운 시기 순으로 구성하라. 달별 흐름은 풀지 말 것."
        )
    elif policy.natal_fit:
        parts.append(
            "이 질문은 인생 구조를 바꾸는 결정이다 — ① 원국 기준 적합성(격국·용신·성향)을 "
            "먼저 판단하고 ② 현재 대운 배경 ③ 향후 5년 연 단위 흐름 ④ 당장 3개월의 "
            "움직임 순으로 구성하라."
        )
    elif policy.kind == "date_window":
        parts.append(
            "사용자는 '날'을 물었다 — 첫 문단에서 [택일 "
            "결과]의 추천일을 먼저 제시하고 날마다 이유를 "
            "한 줄씩 붙여라. 월운은 그 날의 배경으로 한두 "
            "줄만 쓰고, 탐색 창 밖의 달·해(내년 용신운 "
            "등)는 서술하지 말 것. 회피일은 표에 적힌 날짜를 그대로 나열하고, 추천일이 끼는 구간"
            "('○일부터 ○일까지')으로 묶지 말 것."
        )
    elif policy.kind == "year_when":
        parts.append(
            f"사용자는 '몇 년도'를 물었다 — 첫 문장을 '향후 {policy.years_span}년을 기준으로 "
            "보면'으로 시작해 올해부터 연(세운) 단위로 짚고, 유력한 해 1–2개를 들되 특정 해를 "
            "단정하지 말 것. "
            "월별 나열은 하지 말고, 이 창 밖의 해는 본문에 쓰지 말 것. 마지막 한 줄은 '그 이후 "
            # 예시 연도(2032~2036)는 5년 창 바로 뒤의 범위다 — 10년 창에서는 창 안의 해라 뺀다.
            "기간이 궁금하면 연도 범위를 지정해 달라"
            + (
                "(예: 2032년부터 2036년까지)"
                if policy.years_span == YEAR_WHEN_SPAN_YEARS else ""
            )
            + "'는 안내로 맺을 것."
        )
    elif policy.kind == "transactional_when":
        parts.append(
            "사용자는 '언제'를 물었다 — 앞 12개월은 월 단위로 짚고 그 뒤 2년은 연(세운) 단위 큰 "
            "줄기만 요약하라. 결론은 유력 구간 1–2개로 말하되 특정 달을 단정하지 말고, 사건 후보가 "
            "있는 달만 실행·계약 가능 시기로 들 것."
        )
    elif policy.months_detail and not timeline:
        parts.append(NO_TIMELINE_SENTENCE)
    elif policy.years_span and policy.months_detail:
        parts.append(
            f"당장의 흐름은 향후 {policy.months_detail}개월을 월 단위로 구체적으로 짚고, "
            f"그 뒤는 {policy.years_span}년 연(세운) 단위 큰 줄기만 요약하라."
        )
    elif policy.months_detail:
        parts.append(
            f"향후 {policy.months_detail}개월의 월 단위 흐름에 집중하라 — "
            "연 단위 장기 나열은 하지 말 것."
        )
    if policy.entry_window:
        parts.append(ENTRY_WINDOW_DIRECTIVE)
    parts.append(
        "더 먼 시기의 흐름은 답변 끝에 '더 긴 흐름이 궁금하면 이어서 물어봐 달라'는 "
        "한 줄 안내만 허용한다(그 한 줄에 구체 연도·간지·길흉을 담지 말 것)."
    )
    return " ".join(parts)
