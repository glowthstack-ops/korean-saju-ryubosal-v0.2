"""답의 틀·상담 화법 — 고르기·해낼 수 있나 질문 표지와 화법 지시문(2026-12-01 전화 상담 대조).

데굴님: "다음은 … 실제 전화를 통한 사주 상담이야. 우리의 풀이 방식을 확인해보고 개선하거나 활용할 수
있는 풀이 스킬이나 어투 및 엔진 개선 요소가 있는지 확인해서 적용해보자." → 정리안에 "제안대로
진행할께" (doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §14).

상담 8건을 엔진과 대조해 보니 두 가지가 달랐다.
- '연구를 계속할까요, 취업할까요'·'잘 해낼 수 있을까요' 같은 질문에 상담자는 원국으로 먼저 답하고
  시기는 뒤에 붙인다. 엔진은 같은 질문에 진입 시기 두 칸 지시('첫 문단은 유력한 달을 찾아보니…')를
  붙여 달 이름으로 답을 열게 했다.
- 듣기 싫은 답·맞지 않는 길·사람과 부딪친 이야기를 풀어 주는 화법이 지시문에 없었다.

이 모듈은
- 질문 문자열에서 **고르기**(`is_choice_question`)·**해낼 수 있나**(`is_capability_question`) 표지를
  읽고(도메인 분류는 환경에 따라 달라질 수 있어 문자열로 판정한다),
- 그 질문의 답 틀 지시문(`frame_directive`)과 화법 지시문(`counsel_style_directives`)을 낸다.

2026-12-02 전화 상담 7건 대조(같은 문서 §15)로 더한 것
- '제 사주에 맞을까요'도 해낼 수 있나 틀로 본다(그 길이 이 명식에 맞는지 — 원국이 답의 축).
- 이미 마음을 정하고 온 질문('~하려는데 맞을까요')의 화법 지시문(`DECIDED_MIND_DIRECTIVE`).
- 분야 질문에도 진입 시기 지시문의 순서 바꿈(`verdict_first`)을 쓴다(호출부 `chat_service`).

원칙
- 서술 전용이다. 점수·판정·간지·날짜·사건 선별·달 배정에 관여하지 않는다 — 답의 순서와 말투만
  정한다.
- '언제'를 묻는 질문, 선택지가 때(올해·내년·○월)인 질문은 종전 그대로 시기 질문이다.
- 화법 지시문은 엔진 판정을 굽히게 하지 않는다. 자료에 없는 시기·직업군·상대의 속마음을 지어내지
  못하게 문안에 적는다.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from saju_shared_types.manse_result import ManseV2Result

#: '언제'를 묻는 표지 — 있으면 고르기·해낼 수 있나 틀을 쓰지 않는다(종전 시기 질문).
_TIMING_RE = re.compile(r"언제|몇\s*(?:월|년|살|일|달)|어느\s*(?:달|해|시기)|시기|시점|타이밍|며칠")
#: 때를 가리키는 말 — 선택지가 둘 다 때이면 시기 질문이다('올해 할까 내년에 할까').
_TIME_TOKEN = (
    r"(?:올해|금년|내년|내후년|후년|상반기|하반기|\d{1,2}\s*월|\d{4}\s*년|이번\s*달|다음\s*달"
    r"|봄|여름|가을|겨울|지금|당장|나중|좀\s*더\s*있다)"
)
_TIME_CHOICE_RE = re.compile(_TIME_TOKEN + r"[^.!?\n]{0,16}?까[^.!?\n]{0,20}?" + _TIME_TOKEN)

#: 여럿 가운데 고르는 말.
_AMONG_RE = re.compile(
    r"중에?서?\s*(?:어떤|어느|뭐|뭘|무엇|무슨|어디)"
    r"|(?:어떤|어느|무슨)\s*(?:게|것이|쪽이|편이|길이)\s*(?:저|나|제|내)?(?:한테|에게)?\s*(?:더|잘)"
    r"|\bvs\b|\bVS\b"
)
#: '아니면'으로 잇는 고르기.
_OR_RE = re.compile(r"아니면|혹은|또는|그게\s*아니라면")
#: 하던 것을 이어 가도 되는지 — 그만둘지와 짝을 이루는 고르기다.
_KEEP_GOING_RE = re.compile(
    r"계속\s*[^.!?\n]{0,24}?(?:해도|가도|다녀도|준비해도|해야|하는\s*게|가는\s*게)\s*"
    r"(?:될까|되나|되는지|맞을까|맞나|맞는지|괜찮을까|괜찮나|좋을까|할까)"
)
#: 하다·말다 고르기('할까 말까').
_DO_OR_NOT_RE = re.compile(r"까\s*말까|[을를]지\s*말지|ㄹ지\s*말지|지\s*말지")

#: 해낼 수 있나 — 힘·끈기·적응을 묻는 말. '할 수 있을까' 단독은 사건이 일어날지를 묻는 말
#: ('이직할 수 있을까')이기도 해서 넣지 않는다.
_CAPABILITY_RE = re.compile(
    r"(?:해\s*낼|이겨\s*낼|버틸|견딜|적응할|감당할|따라갈|끝까지\s*할)\s*수\s*(?:있을까|있나|있을지|있겠)"
    r"|잘\s*(?:할|해\s*나갈)\s*수\s*(?:있을까|있나|있을지|있겠)"
    r"|꾸준히\s*[^.!?\n]{0,16}?수\s*(?:있을까|있나|있을지|있겠)"
    # '제 사주에 맞을까요'(2026-12-02 전화 상담 대조) — 그 길이 이 명식에 맞는지를 묻는 말도 원국이
    # 답의 축이다. '사주와 잘 맞는 사람'(궁합)은 어미가 달라 걸리지 않고, 걸려도 일·공부
    # 도메인에서만 쓰인다.
    r"|(?:사주|명식|팔자|적성)\s*(?:에|와|과|랑|하고)\s*(?:잘\s*)?맞(?:을까|나요|는지|을지|는\s*걸까)"
)

#: 일·공부 쪽 낱말 — 도메인어가 없는 고르기 질문('음악이랑 미술 중에 어떤 게 더 맞을까')을 적성
#: 질문으로 볼지 정한다.
FIELD_CUES: tuple[str, ...] = (
    "전공", "진로", "직업", "직장", "회사", "취업", "취직", "이직", "사업", "창업", "장사", "연구",
    "대학원", "공부", "시험", "고시", "공무원", "프리랜서", "부업", "음악", "미술", "예술", "연기",
    "무용", "체육", "디자인", "작가", "글쓰기", "개발", "영상", "유튜브", "요리", "교사", "간호",
)

_JONGSEONG_RIEUL = 8  # 한글 종성 ㄹ 의 순번


def _rieul_kka_count(text: str) -> int:
    """'~ㄹ까' 물음의 수 — '할까·갈까·들어갈까'처럼 ㄹ 받침 글자 뒤의 '까'."""
    count = 0
    for i in range(1, len(text)):
        if text[i] != "까":
            continue
        code = ord(text[i - 1]) - 0xAC00
        if 0 <= code < 11172 and code % 28 == _JONGSEONG_RIEUL:
            count += 1
    return count


def is_choice_question(text: str | None) -> bool:
    """둘(여럿) 가운데 고르는 질문인가 — '언제'를 묻거나 선택지가 때이면 아니다.

    성립: '~ㄹ까 … ~ㄹ까'가 둘 이상 / '아니면' + '~ㄹ까' / '○○ 중에 어떤 게' / '계속 ~해도 될까' /
    '할까 말까'.
    """
    q = text or ""
    if not q or _TIMING_RE.search(q) or _TIME_CHOICE_RE.search(q):
        return False
    kka = _rieul_kka_count(q)
    if kka >= 2 or (kka >= 1 and _OR_RE.search(q)):
        return True
    return bool(_AMONG_RE.search(q) or _KEEP_GOING_RE.search(q) or _DO_OR_NOT_RE.search(q))


def is_capability_question(text: str | None) -> bool:
    """해낼 힘이 있는지 묻는 질문인가('잘 해낼 수 있을까'·'꾸준히 할 수 있을까' 등)."""
    q = text or ""
    if not q or _TIMING_RE.search(q):
        return False
    return bool(_CAPABILITY_RE.search(q))


def has_field_cue(text: str | None) -> bool:
    """질문에 일·공부 쪽 낱말이 들었는가 — 도메인어 없는 고르기 질문의 적성 판정에만 쓴다."""
    q = text or ""
    return any(cue in q for cue in FIELD_CUES)


# ── 무엇을 고를지 묻는 질문·시기 되풀이(2026-12-28 실사용 대화 대조) ──────────────────────────
#
# 데굴님: "불필요한 월별 풀이가 반복되고, 주제면에서도 전문 지식이라고만 했지 명확한 추천 주제를
# 제안해주지 못하고 있어." — "유튜브를 해도 될까?" 뒤의 "어떤 주제로 하면 좋을까"·"그래도 일반
# 대중에게 먹히는 주제로 해야 잘되지 않겠어?" 두 턴이 모두 달별 흐름으로 채워졌다.

#: 무엇·어느 것을 묻는 말(닫힌 문법 부류 — 내용 낱말 표가 아니다). '어떻게'(방법)는 넣지 않는다.
_PICK_WH = r"(?:어떤|어느|무슨|뭘|뭐를|뭐가|뭐로|무엇을|무엇이|무엇으로|무얼)"
#: 고르는 뜻의 서술 — '~하면 좋을까'·'~해야 할까'·'~이 맞을까'.
_PICK_ASK = (
    r"면\s*[^.!?\n]{0,6}?(?:좋|될까|되나|나을|유리|맞)"
    r"|야\s*(?:할까|하나|하지|될까|되나|합니까|하죠|(?:해|돼)(?:요)?(?=[\s?.!]|$))"
    r"|(?:이|가|게)\s*[^.!?\n]{0,8}?"
    r"(?:좋을까|좋아|좋나|맞을까|맞아|맞나|나을까|나아|어울릴까|어울려|유리할까|유리해)"
)
_PICK_RE = re.compile(
    _PICK_WH + r"[^.!?\n]{0,30}?(?:" + _PICK_ASK + r")"
    # '뭐가 좋을까'·'어떤 게 맞을까' — 묻는 말 자체가 주어인 꼴.
    r"|(?:뭐가|무엇이|어떤\s*게|어느\s*게|어느\s*쪽이)\s*[^.!?\n]{0,8}?"
    r"(?:좋을까|좋아|맞을까|맞아|나을까|나아|어울릴까)"
)
#: 대상을 짚어 골라 달라는 말 — '주제 추천해줘'·'아이템 골라줘'.
_PICK_REQUEST_RE = re.compile(
    r"추천해|추천\s*(?:좀|부탁)|골라\s*(?:줘|주|봐)|정해\s*(?:줘|주)|권해\s*(?:줘|주)"
)
#: 때를 고르는 말 — 무엇을 고를지 묻는 틀이 아니라 시기 질문이다('어떤 날이 좋을까'·'좋은 달 추천').
_PICK_TIME_NOUN_RE = re.compile(
    r"(?:어떤|어느|무슨)\s*(?:날|달|해|요일|시간|때|시기|계절|월|년|대운|세운|월운|운)"
    r"(?:[이가을를에은는도\s?]|$)"
    r"|날짜|택일|길일|좋은\s*(?:날|달|해|때)"
)


def is_pick_question(text: str | None) -> bool:
    """무엇을 고르면 좋을지 묻는 질문인가 — '어떤 주제로 하면 좋을까'·'무슨 장사가 맞을까'.

    둘 가운데 고르기(`is_choice_question`)·'언제'를 묻는 말·때를 고르는 말은 아니다. '나는 어떤
    사람이야'·'어떤 문제가 생길까'처럼 고르는 뜻의 서술이 없는 말도 아니다.
    """
    q = text or ""
    if not q or _TIMING_RE.search(q) or _PICK_TIME_NOUN_RE.search(q) or is_choice_question(q):
        return False
    return bool(_PICK_RE.search(q) or _PICK_REQUEST_RE.search(q))


PICK_FRAME_DIRECTIVE = (
    "[답의 틀 — 무엇을 고를지 묻는 질문] 이 질문은 '언제'가 아니라 "
    "무엇을 고르면 이 명식에 맞는지를 묻는다. ①첫 문단에서 후보를 이름으로 "
    "둘에서 넷 내놓는다 — 사용자가 그대로 가져다 쓸 수 있는 낱말이어야 "
    "한다(주제를 물었으면 '○○ 비교 리뷰'·'△△ 기록'처럼 실제 주제 "
    "이름, 업종을 물었으면 실제 업종 이름). '전문 지식'·'실무 "
    "정보'·'강점을 살린 분야' 같은 묶음말로 끝내지 않는다. ②후보마다 왜 "
    "맞는지를 원국 근거 한 문장으로 붙인다 — [직업 분야 근거]가 실려 "
    "있으면 그 블록의 두드러진 십성·배합의 직무 예·업종 결 줄과 [십성의 "
    "오행 결]의 방식 문장에 닿는 후보만 고르고, 그 낱말을 사용자가 말한 "
    "일(유튜브·블로그·가게 등)의 갈래 이름으로 옮겨 말한다. 그 블록이 "
    "없으면 이 턴에 실린 원국 자료(많은 글자·두드러진 십성·역할)에서 "
    "근거를 든다. ③가장 권하는 것 하나를 밝히고, 맞지 않는 쪽이 있으면 "
    "한 문장으로 짚는다. ④사용자가 앞에서 자기 일·경력·관심사를 말했으면 "
    "그것과 이어지는 후보를 먼저 든다. ⑤달·해별 흐름은 풀지 않는다 — "
    "시작하기 좋은 때가 자료에 있으면 마지막에 한 문장만 쓴다. 이 지시는 "
    "달마다 흐름을 서술하라는 다른 지시보다 앞선다. 조회수·수익·성패를 "
    "확정하지 말 것."
)

#: 시기를 묻는 말 — 이 표지가 있으면 '시기 되풀이 금지'를 붙이지 않는다.
_ASKS_TIMING_RE = re.compile(
    r"흐름|운세|전망|앞으로|향후|월별|달별|연도별|[가-힣]운(?:세|은|이|도|을|에)?(?:[\s?.!,]|$)"
)
_TIME_TOKEN_RE = re.compile(_TIME_TOKEN)
_SAID_PERIOD_RE = re.compile(r"(20\d{2})년(?:\s*(\d{1,2})월)?")
SAID_PERIODS_MAX = 8


def asks_timing(text: str | None) -> bool:
    """질문이 시기·흐름을 묻는가 — '언제'·때를 가리키는 말·'○○운'·'흐름'."""
    q = text or ""
    return bool(
        _TIMING_RE.search(q) or _TIME_TOKEN_RE.search(q) or _ASKS_TIMING_RE.search(q)
        or _PICK_TIME_NOUN_RE.search(q)
    )


def said_periods(prior_answer: str | None) -> list[str]:
    """직전 답에 적힌 시기('2027년 1월'·'2028년') — 나온 순서대로, 겹치지 않게, 최대 8개."""
    out: list[str] = []
    for m in _SAID_PERIOD_RE.finditer(prior_answer or ""):
        label = f"{m.group(1)}년 {int(m.group(2))}월" if m.group(2) else f"{m.group(1)}년"
        if label not in out:
            out.append(label)
        if len(out) >= SAID_PERIODS_MAX:
            break
    return out


def repeat_timeline_directive(periods: list[str]) -> str:
    """이어 묻는 턴의 '시기 되풀이 금지' 지시문 — 직전 답에 적힌 시기가 있으면 그대로 든다.

    호출자는 '같은 분야를 이어 물었고, 시기를 묻지 않았고, 새 사건을 꺼내지 않은 턴'에만 붙인다.
    하지 말라는 말만으로는 달별 서술이 그대로 나왔다(2026-12-28 실답) — 무엇으로 답을 채울지를
    차례로 적은 답의 틀로 쓴다.
    """
    said = (
        "직전 답에서 이미 풀이한 시기: " + "·".join(periods) + ". " if periods else ""
    )
    return (
        "[시기 되풀이 금지 — 이어 묻는 턴] " + said
        + "이번 질문은 앞에서 나눈 이야기를 이어 물었고 '언제'를 묻지 "
        "않았다. ①첫 문단은 이번에 물은 것에 대한 판단과 그 까닭이다 — "
        "[명확한 답 계약] ①의 '핵심 시기 1–2개'는 이 턴의 첫 문단에 넣지 "
        "않는다. ②근거는 원국 구조(두드러진 십성·배합·많은 글자·역할)에서 "
        "든다. ③사용자가 다른 방향을 되물었으면('그래도 ○○ 쪽이 낫지 "
        "않겠어?') 판단을 밝힌 뒤, 그 방향 안에서 이 명식에 맞는 것을 "
        "이름으로 둘이나 셋 든다 — '전문 지식'·'실용 정보' 같은 묶음말이나 "
        "앞 답의 후보를 되풀이하는 것으로 끝내지 않는다. ④달·해별 흐름은 "
        "다시 풀지 않는다 — 달을 차례로 짚는 문단('월별로 보면 …')을 쓰지 "
        "않고, 시기는 답에 꼭 필요할 때만 '앞서 말한 ○월'처럼 한 문장으로 "
        "가리킨다(달 이름은 답 전체에서 둘까지). 묻지 않은 분야의 신호"
        "(결혼·재물 변화·취업 등)도 끌어오지 않는다. 이 지시는 달마다 흐름을 "
        "서술하라는 다른 지시보다 앞선다."
    )


#: 답의 틀을 쓰는 도메인 — 적성 근거 블록이 있는 일·공부 질문.
FRAME_DOMAINS: frozenset[str] = frozenset({"career", "education"})

CHOICE_FRAME_DIRECTIVE = (
    "[답의 틀 — 고르기 질문] 이 질문은 '언제'가 아니라 어느 쪽이 이 명식에 맞는지를 묻는다. "
    "첫 문단에서 어느 쪽인지 고른 답을 먼저 말한다 — 둘 다 가능하면 '둘 다 되지만 ○○ 쪽이 더 "
    "맞다'처럼 기울기를 밝힌다. 근거는 [직업 분야 근거]의 두드러진 십성·배합과 원국 구조(강약·많은 "
    "글자·없는 글자)에서 든다. 고르지 않은 쪽은 '안 된다'로 닫지 말고 그 길을 가려면 무엇이 더 "
    "필요한지 한 문장으로 붙인다. 지금 이 고민이 드는 까닭을 말해 주는 자료(곁들임 한마디의 '지금 "
    "대운·세운에 ○○' 줄, [원국 구조 × 운에서 온 글자])가 있으면 한두 문장으로 잇는다. 달·해 "
    "이야기는 그 뒤 문단에서 '움직이기 좋은 때'로 짧게 다룬다. 근거 블록에 없는 직업군·수치를 "
    "지어내지 말고, 당락·성패를 단정하지 말 것."
)
CAPABILITY_FRAME_DIRECTIVE = (
    "[답의 틀 — 해낼 수 있나 질문] 이 질문은 '언제'가 아니라 이 명식이 그 일을 해낼 힘이 있는지"
    "(그 길이 이 명식에 맞는지)를 묻는다. 첫 문단에서 '해낼 수 있다(맞는 길이다)' 또는 '이 부분은 "
    "힘이 든다'를 먼저 답하고, 타고난 강점(많은 "
    "글자·두드러진 십성)과 약한 고리(없는 글자·한 글자뿐인 십성군)를 원국 자료에서 하나씩 든다. "
    "약한 고리에는 메울 방법을 하나 붙인다 — 곁들임 한마디에 '권하는 행동' 줄이 있으면 그것을 "
    "쓴다. 달·해 이야기는 그 뒤 문단에서 짧게 다룬다. 합격·불합격 같은 결과는 단정하지 말 것."
)


def frame_kind(*, choice: bool, capability: bool, domain: str | None) -> str | None:
    """답의 틀 종류 — 'choice'·'capability'·None. 일·공부 도메인에서만 쓴다(고르기가 먼저)."""
    if str(domain or "") not in FRAME_DOMAINS:
        return None
    if choice:
        return "choice"
    return "capability" if capability else None


def frame_directive(kind: str | None) -> str | None:
    """답의 틀 지시문 — 종류가 없으면 None."""
    if kind == "choice":
        return CHOICE_FRAME_DIRECTIVE
    return CAPABILITY_FRAME_DIRECTIVE if kind == "capability" else None


# ── 상담 화법 ────────────────────────────────────────────────────────────────

#: 바라는 쪽이 드러나는 말 — 엔진 판정과 어긋날 때의 화법 지시를 붙일지 정한다.
WISH_CUES: tuple[str, ...] = (
    "고 싶", "하기 싫", "가기 싫", "다니기 싫", "지겨", "지긋지긋", "힘든데", "힘들어", "버거",
    "그만두", "그만둘", "때려치", "떠나고", "벗어나", "못 하겠", "못하겠", "안 가고",
)
#: 사람과 부딪친 이야기의 표지.
CONFLICT_CUES: tuple[str, ...] = (
    "싸우", "싸웠", "싸워", "다퉜", "다투", "부딪", "갈등", "미워", "괴롭히", "사이가 안", "트러블",
    "마찰", "따돌", "무시당",
)
#: 이미 하기로 한 일이 드러나는 말 — '퇴직하고 올라가려는데'·'하기로 했는데'·'할 생각인데'.
_DECIDED_RE = re.compile(
    r"려(?:는데|고\s*하는데|고\s*해요|고\s*합니다|고\s*했|고요|\s*하는데|\s*합니다)"
    r"|기로\s*(?:했|마음먹|결정|정했)"
)
#: '~ㄹ 생각인데·예정인데·계획인데' — 앞 글자의 받침이 ㄹ 인지는 `is_decided_question` 이 본다
#: ('좋은 생각인데'는 정한 일이 아니다).
_PLAN_NOUN_RE = re.compile(r"([가-힣])\s*(?:생각|예정|계획)(?:인데|이에요|입니다|이야)")
#: 정한 일을 두고 확인을 구하는 말 — 위 표지와 함께 있을 때만 화법 지시를 붙인다.
_CONFIRM_ASK_RE = re.compile(
    r"맞을까|맞나요|맞는\s*걸까|괜찮을까|괜찮나|괜찮은\s*걸까|될까|어떨까|어때|시기|타이밍|잘한\s*결정"
)
#: 화법 지시문을 붙이지 않는 도메인 — 무거운 주제(건강)는 대상이 아니다.
_STYLE_BLOCKED_DOMAINS: frozenset[str] = frozenset({"health"})

UNWELCOME_ANSWER_DIRECTIVE = (
    "[화법 — 바라는 답과 판정이 다를 때] 질문에 사용자가 바라는 쪽이 드러나 있는데(그만두고 싶다·"
    "떠나고 싶다·하기 싫다) 엔진 판정이 그 반대라면 판정을 굽히거나 흐리지 않는다. 대신 ①그 마음을 "
    "한 구절로 먼저 받아 주고('그만두고 싶은 마음이 드는 때가 맞아요') ②판정과 근거를 말한 뒤 "
    "③그 판정의 좋은 면을 하나 짚고 ④지금 자리를 지키면서 해 볼 수 있는 작은 것 하나를 권하고 "
    "⑤먼 기간을 말해야 하면 '올해만'·'반년씩'처럼 가까운 단위로 끊어 말한다. 판정이 바라는 쪽과 "
    "같으면 이 지시는 쓰지 않는다. 듣기 좋으라고 자료에 없는 시기·가능성을 지어내지 말 것."
)
ADJACENT_ROLE_DIRECTIVE = (
    "[화법 — 접으라고 하지 않고 옆자리로] 지금 하는 일·준비하는 길에서 이 명식과 맞지 않는 부분이 "
    "보여도 분야 전체를 접으라고 하지 않는다. 같은 분야 안에서 이 명식의 강한 쪽(많은 글자·"
    "두드러진 십성)을 쓰는 자리로 살짝 옮기는 안을 먼저 말한다(예: 긴 반복 연습이 힘든 명식이면 "
    "같은 분야의 기획·선별 쪽). 옮길 자리는 [직업 분야 근거]·곁들임 한마디·[제안 방향]에 있는 "
    "재료에서만 고르고, 재료가 없으면 '어떤 방식의 일이 맞는지'까지만 말한다."
)
COUNTERPART_DIRECTIVE = (
    "[화법 — 부딪친 이야기] 사람과 부딪친 이야기에는 상대 쪽 사정도 한 문장 넣는다. 상대 명식이 "
    "자료에 없으면 상대의 성격·속마음을 추정하지 말고, 이 명식의 성향이 상대에게 어떻게 "
    "보였을지로만 말한다(예: 감정이 얼굴에 드러나는 편이라 상대도 편하지 않았을 것). 누가 "
    "옳았는지는 가리지 않는다."
)

#: 남(남편·상사·엄마 …)의 성향을 물었는데 그 사람 명식이 자료에 없을 때(2026-12-03). 대상 우선
#: 확정(절대 원칙 7) — 이 명식으로 남의 성격을 단정하지 않고, 이 명식의 그 관계 자리로만 말한다.
#: 민감한 성향(바람기 등)은 이름을 돌려 말하지 않고 주의형으로 쓴다(데굴님 2026-12-03).
OTHER_PERSON_TRAIT_DIRECTIVE = (
    "[화법 — 남의 성향을 물은 질문] 질문은 다른 사람(남편·아내·연인·부모·상사·친구 등)의 "
    "성향·행동을 묻는다. 그 사람의 명식은 자료에 없다. ①첫 문장에서 '그분 명식이 있어야 그분의 "
    "성향을 직접 볼 수 있다'는 점을 한 문장으로 밝히고, 그 사람의 성격·속마음·앞으로의 행동을 이 "
    "명식만으로 단정하지 않는다. ②이어서 이 명식에서 볼 수 있는 것을 말한다 — 그 관계 자리(배우자 "
    "자리·윗사람 자리·부모 자리)에 어떤 결의 사람이 오기 쉬운지, 이 명식의 성향이 그 사람과 어디서 "
    "부딪치기 쉬운지. ③바람기·집착·폭언 같은 민감한 성향은 낱말을 돌려 말하지 않고 그대로 쓰되 "
    "'이 명식 또는 상대에게 이런 면이 있을 수 있으니 이런 때 주의하라'는 꼴로 말한다 — '반드시 "
    "그렇게 된다'처럼 결과를 확정하지 않는다. ④끝에 그분의 생년월일을 동반자로 등록하면 두 명식을 "
    "함께 볼 수 있다는 안내를 평서문 한 문장으로 붙인다."
)


DECIDED_MIND_DIRECTIVE = (
    "[화법 — 이미 마음을 정하고 온 질문] 질문에 이미 하기로 한 일이 드러나 "
    "있다('~하려는데'·'~하기로 했는데'). 말리거나 부추기는 말로 답을 채우지 "
    "않는다. ①엔진 판정(유리·불리·필요한 조건)은 그대로 먼저 말하고 ②그 길에서 "
    "지킬 것 하나를 원국 자료(약한 고리·곁들임 한마디의 '권하는 행동' 줄)에서 "
    "골라 붙이고 ③운 자료에 그 일의 결과를 따져 볼 만한 때(후보로 잡힌 달·해, "
    "운이 바뀌는 해)가 있으면 '그때 한 번 결과를 따져 보라'고 한 문장으로 말한다 "
    "— 그런 때가 자료에 없으면 ③은 쓰지 않는다. 판정이 불리해도 '하지 마라'로 "
    "닫지 말고 무엇을 갖추고 가야 하는지를 말한다. 자료에 없는 시기·가능성을 "
    "지어내지 말 것."
)


def is_decided_question(text: str | None) -> bool:
    """이미 하기로 한 일을 두고 확인을 구하는 질문인가('내년에 퇴직하고 올라가려는데 맞을까요')."""
    q = text or ""
    decided = bool(_DECIDED_RE.search(q)) or any(
        (ord(m.group(1)) - 0xAC00) % 28 == _JONGSEONG_RIEUL for m in _PLAN_NOUN_RE.finditer(q)
    )
    return decided and bool(_CONFIRM_ASK_RE.search(q))


#: 신강·신약에 따른 화법(2026-12-03 8차 S6,
#: doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §6-3·§7 결정 5 — 제안대로).
#: 명식이 문체에 영향을 주는 규칙이지만 판정·점수·날짜는 건드리지 않고 말하는 방식만 정한다.
#: 답 마무리 소유자(시스템 규칙 8)와 겹치지 않게 '답 끝에'를 요구하지 않는다.
STRONG_SIDE_STYLE_DIRECTIVE = (
    "화법(신강 쪽 명식) — 이 사람은 자기 판단이 서 있어 듣고 싶은 말만 골라 남기기 쉽다. 조심할 "
    "점이나 꼭 지킬 한 가지는 돌려 말하지 말고 결론 문장 안에서 분명한 말로 짚는다. 새 판정·새 "
    "근거를 보태거나 같은 말을 되풀이하지 않는다."
)
WEAK_SIDE_STYLE_DIRECTIVE = (
    "화법(신약 쪽 명식) — 이 사람은 무거운 말을 오래 붙들고 마음이 가라앉기 쉽다. 부담·조심을 "
    "말할 때는 바로 이어서 지금 할 수 있는 일 하나를 붙인다. 판정을 낮추거나 흐리지 않는다 — "
    "같은 판정을 감당할 수 있는 순서로 말할 뿐이다."
)


def strength_side_of(result: ManseV2Result) -> str | None:
    """명식의 강약 쪽 — 'strong'·'weak'·'balanced', 시주 미상으로 등급이 미확정이면 None.

    엔진 강약 등급(`force_analysis.strength.band`)을 `strength_traits.json` 의 쪽으로 옮긴 값이다
    (말맛 사전 `side:` 조건과 같은 기준). 화법 지시문을 고르는 데만 쓴다.
    """
    from . import scene_vocab  # 지역 import — 순환 의존 회피

    return scene_vocab._strength_side(result)  # noqa: SLF001 — 같은 패키지의 강약 쪽 기준을 공유


def counsel_style_directives(
    question: str | None, *, domain: str | None, frame: str | None = None,
    career_field: bool = False, other_person: bool = False, strength_side: str | None = None,
) -> list[str]:
    """질문에 맞는 상담 화법 지시문 — 해당 없으면 빈 목록.

    Args:
        question: 사용자 질문 원문(문자열 표지로 판정한다).
        domain: 질문 도메인 값('career'·'relationship' 등). 건강 질문에는 붙이지 않는다.
        frame: `frame_kind` 결과 — 고르기·해낼 수 있나 질문이면 옆자리 화법을 함께 붙인다.
        career_field: 적성·분야 질문 여부 — 참이면 옆자리 화법을 붙인다.
        other_person: 남의 성향을 물었고 그 사람 명식이 없는 질문 — 참이면 그 화법을 붙인다.
        strength_side: 이 명식의 강약 쪽('strong'·'weak'·'balanced'·None — 엔진 강약 등급에서 옮긴
            값). 신강·신약 쪽이면 그 화법을 붙인다. 남의 성향 화법이 붙는 턴에는 붙이지 않는다
            (그 답의 주인공은 이 명식이 아니다).

    Returns:
        지시문 목록(바라는 답과 판정이 다를 때 → 옆자리 → 부딪친 이야기 → 정한 마음 순).
    """
    q = question or ""
    dom = str(domain or "")
    if not q or dom in _STYLE_BLOCKED_DOMAINS:
        return []
    out: list[str] = []
    wish = any(cue in q for cue in WISH_CUES)
    if wish:
        out.append(UNWELCOME_ANSWER_DIRECTIVE)
    if dom in FRAME_DOMAINS and (frame is not None or career_field or wish):
        out.append(ADJACENT_ROLE_DIRECTIVE)
    if any(cue in q for cue in CONFLICT_CUES):
        out.append(COUNTERPART_DIRECTIVE)
    if is_decided_question(q):
        out.append(DECIDED_MIND_DIRECTIVE)
    if other_person:
        out.append(OTHER_PERSON_TRAIT_DIRECTIVE)
    elif strength_side == "strong":
        out.append(STRONG_SIDE_STYLE_DIRECTIVE)
    elif strength_side == "weak":
        out.append(WEAK_SIDE_STYLE_DIRECTIVE)
    return out


# ── 진입 시기 지시문의 순서 바꾸기 ───────────────────────────────────────────

#: 진입 시기 두 칸 지시문의 '첫 문단은 … 찾아보니'·'첫 문단은 엔진 배정 블록이 정한 틀' 머리.
_ENTRY_FIRST_PARAGRAPH_RE = re.compile(r"첫 문단은 (?='[^']*찾아보니|엔진 배정 블록이 정한 틀)")
#: 바꿔 넣는 머리 — 달 이야기를 고른 답·근거 다음 문단으로 내린다(달 목록·강도 지시는 그대로).
VERDICT_FIRST_LEAD = "달 이야기는 첫 문단이 아니라 판단과 그 근거를 말한 다음 문단에서 "


def verdict_first(text: str) -> str:
    """진입 시기 지시문의 '첫 문단은 달 이름으로' 요구를 '판단 다음 문단에서'로 바꾼다.

    고르기·해낼 수 있나 질문과 인생 구조 결정형 지평(원국 적합성을 먼저 판단)에서 쓴다 — 한 입력에
    '원국 적합성을 먼저'와 '첫 문단은 달 이름으로'가 같이 들어가 서로 부딪치던 결함(2026-12-01
    dry-run 실측). 달 목록·강도·'달이 없다' 금지 같은 나머지 지시는 건드리지 않는다.
    """
    return _ENTRY_FIRST_PARAGRAPH_RE.sub(VERDICT_FIRST_LEAD, text)


__all__ = [
    "STRONG_SIDE_STYLE_DIRECTIVE",
    "strength_side_of",
    "WEAK_SIDE_STYLE_DIRECTIVE",
    "ADJACENT_ROLE_DIRECTIVE",
    "DECIDED_MIND_DIRECTIVE",
    "is_decided_question",
    "CAPABILITY_FRAME_DIRECTIVE",
    "CHOICE_FRAME_DIRECTIVE",
    "CONFLICT_CUES",
    "COUNTERPART_DIRECTIVE",
    "FIELD_CUES",
    "FRAME_DOMAINS",
    "UNWELCOME_ANSWER_DIRECTIVE",
    "VERDICT_FIRST_LEAD",
    "WISH_CUES",
    "OTHER_PERSON_TRAIT_DIRECTIVE",
    "counsel_style_directives",
    "frame_directive",
    "frame_kind",
    "has_field_cue",
    "is_capability_question",
    "is_choice_question",
    "verdict_first",
    "PICK_FRAME_DIRECTIVE",
    "SAID_PERIODS_MAX",
    "asks_timing",
    "is_pick_question",
    "repeat_timeline_directive",
    "said_periods",
]
