"""부부·이혼 상담 영상 대조층 — 질문 표지·답의 형태 지시문·원국×운 서술 줄(2026-12-18 데굴님 승인).

대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_DIVORCE_COUNSEL.md.

세 가지를 담는다.
  ① 질문 표지(문자열) — 배우자 외도 질문·배우자 폭력 언급·이혼 질문·떨어져 지내는 부부 질문·
     평생 함께 사는가 질문·부부 소통 고민·돈을 따로 관리하는 고민·만난 해가 적힌 질문·인연 시기
     질문. 파서(`query_parser`)의 도메인 감지와 채팅 지시문 부착이 같은 표지를
     쓴다(분류 결과에만 기대지 않는다 — 검사 환경에서 분류가 달라진 전례, 2026-12-01).
  ② 답의 형태 지시문 — 이혼 답 2축 계약(흔들리는 시기 ≠ 매듭지어지는 시기)·배우자 외도 질문의
     답 형태(사실 확정 불가)·폭력 언급 시 안전 안내 우선·이혼 사유와 준비·대화 방식 조언·함께
     세우는 계획·인연 시기의 행동.
  ③ 서술 줄 — 여성 명식 관성 × 운 겁재(대운·세운), 배우자궁 충(대운·세운은 '떨어져 지내는 형태',
     월운은 '다툼이 커지기 쉬운 달'), 본인 대운 전환 무렵의 마음 변화, 이혼 질문의 일간 실행 결,
     만난 해의 세운 천간 역할, 두 사람 대운 방향(같이·엇갈림 — 배우자 덕 강의의 '궁합보다 운
     흐름' 포함)·앞으로 30년 대운 흐름·일간 천간 합·일간 상생 다섯 쌍. 문구는 사전
     `interpretations/marital_counsel_text.json` 에서 고르기만 한다.

원칙
- 서술 전용이다. 사건 후보 점수·선별·궁합 신호·상담 결론(arbiter) 판정을 바꾸지 않는다.
- 외도·이혼의 사실 여부를 판정하지 않는다. 운 글자는 '그런 일이 걸리기 쉬운 환경'까지만 말한다.
- 운 품질(용신운·기신운)은 '정리가 매듭지어지기 쉬운 때'라는 전망 서술에만 쓰고 행동 권고의
  근거로 쓰지 않는다 — 행동 권고는 상담 결론 블록이 맡는다(INV-B·INV-F).
- 규칙 기반이며 LLM 판정을 쓰지 않는다(절대원칙 1).
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping, Sequence
from datetime import date
from functools import lru_cache
from pathlib import Path

from saju_shared_types.constants import (
    BRANCH_CLASHES,
    STEM_COMBINATIONS,
    main_hidden_stem,
    ten_god,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.luck import DaewoonItem
from saju_shared_types.manse_result import ManseV2Result

from .daewoon_turn import BAD_CODES, GOOD_CODES
from .simple_reading import year_branch_of, year_stem_of

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"

# ── ① 질문 표지 ─────────────────────────────────────────────────────────────

#: 배우자·연인을 가리키는 말(질문 속 상대).
_PARTNER = (
    r"(?:남편|아내|와이프|집사람|신랑|배우자|부부|남자\s*친구|여자\s*친구|남친|여친|애인|연인)"
)
_PARTNER_RE = re.compile(_PARTNER)
#: 법적 배우자를 가리키는 말 — 부부 맥락 판정용(연인은 넣지 않는다).
_SPOUSE_RE = re.compile(r"남편|아내|와이프|집사람|신랑|배우자|부부")

#: 외도를 가리키는 붙은 말 — '바람'만으로는 소망('바람이 있다')·날씨와 겹쳐 넣지 않는다
#: (`scene_bank` 바람기 표지와 같은 기준). 파서는 상대를 가리키는 말이 함께 있을 때만 관계 영역으로
#: 센다(`spouse_infidelity_position`).
INFIDELITY_WORDS: tuple[str, ...] = (
    "외도", "불륜", "바람기", "바람 피", "바람피", "바람을 피", "바람날", "바람 날", "바람났",
    "바람이 났", "바람 났", "한눈 팔", "한눈팔", "한눈을 팔",
)
#: 이혼·별거·파혼·졸혼 — 이혼 상담 질문의 표지.
DIVORCE_WORDS: tuple[str, ...] = ("이혼", "별거", "파혼", "졸혼")

#: 배우자·연인 사이의 폭력 언급 — 상대를 가리키는 말과 때리다·폭행이 한 문장 안에서 가깝게 붙거나,
#: '가정폭력'·'맞고 산다'처럼 그 자체로 뜻이 서는 말. '때려치우다'(그만두다)는 뺀다.
PARTNER_VIOLENCE_RE = re.compile(
    r"가정\s*폭력|데이트\s*폭력|맞고\s*(?:사|살)"
    rf"|{_PARTNER}[^.!?\n]{{0,15}}?(?:때리|때려(?!\s*[치쳤])|때렸|때린|폭행|폭력|손찌검|주먹질)"
    rf"|(?:때리는|때린|폭행하는|손찌검하는)\s*{_PARTNER}"
)

#: 떨어져 지내는 부부·연인(주말부부·장거리).
_LIVING_APART_RE = re.compile(r"주말\s*부부|롱디|장거리\s*(?:부부|연애|커플)")
#: 다시 합치려는 뜻 — 이 말이 있으면 거주 이동(합가) 질문이다(2026-09-11 실로그 기준 유지).
_REUNITE_RE = re.compile(
    r"그만|합치|합가|끝내|청산|벗어나|다시\s*(?:같이|함께)|(?:같이|함께)\s*살|이사"
)
#: 평생 함께 사는가(해로) — '같이 살 수'는 합가 표지이기도 해서 '평생·끝까지·오래'가 붙을 때만.
_LIFELONG_TOGETHER_RE = re.compile(
    r"(?:평생|끝까지|오래오래|오래|백년|죽을\s*때까지)[^.!?\n]{0,12}?(?:같이|함께)\s*(?:살|할|지낼)"
    r"|해로(?![운워울우])"  # '해로운·해로워'(해롭다)는 뺀다
)


def is_divorce_question(question: str) -> bool:
    """이혼·별거·파혼·졸혼 상담 질문 여부."""
    return any(w in question for w in DIVORCE_WORDS)


def is_spouse_infidelity_question(question: str) -> bool:
    """배우자·연인의 외도를 묻는 질문 여부 — 외도 낱말과 상대를 가리키는 말이 함께 있을 때.

    상대를 가리키는 말이 없으면('제가 바람기가 있나요') 본인 성향 질문이라 말맛 사전의 바람기
    줄이 맡는다(`scene_bank.focus_words_for`).
    """
    return any(w in question for w in INFIDELITY_WORDS) and bool(_PARTNER_RE.search(question))


def spouse_infidelity_position(question: str) -> int:
    """배우자·연인 외도 질문의 외도 낱말 위치 — 그런 질문이 아니면 -1. 파서 도메인 감지용."""
    if not is_spouse_infidelity_question(question):
        return -1
    return min(p for w in INFIDELITY_WORDS if (p := question.find(w)) >= 0)


def is_partner_violence(question: str) -> bool:
    """배우자·연인 사이의 폭력이 언급된 질문 여부."""
    return bool(PARTNER_VIOLENCE_RE.search(question))


def is_living_apart_question(question: str) -> bool:
    """떨어져 지내는 관계를 이어 가도 되는지 묻는 질문 — 다시 합치려는 뜻이 없을 때만."""
    return bool(_LIVING_APART_RE.search(question)) and not _REUNITE_RE.search(question)


#: 해로 질문에서 상대를 가리키는 말 — 배우자·연인 말에 더해 '이 사람·그 사람·우리'.
_TOGETHER_WITH_RE = re.compile(rf"{_PARTNER}|[이그]\s*(?:사람|분|남자|여자)|우리")


def is_lifelong_together_question(question: str) -> bool:
    """배우자·연인과 평생 함께 사는가(해로)를 묻는 질문 여부 — 사람을 가리키는 말이 있을 때만
    ('평생 함께할 직업'은 아니다)."""
    return bool(_LIFELONG_TOGETHER_RE.search(question)) and bool(
        _TOGETHER_WITH_RE.search(question)
    )


#: 부부·연인 사이의 소통 고민 — 말이 안 통함·각방·잦은 다툼·냉전.
_TALK_TROUBLE_RE = re.compile(
    r"말이\s*안\s*통|대화[가는도]?\s*(?:안\s*[돼되통]|없|끊)|소통이?\s*(?:안|어렵|힘들)|각방"
    r"|(?:자주|매일|맨날|계속|툭하면)\s*(?:싸우|싸워|싸움|다투|다퉈)|싸우기만|냉전"
    r"|말을?\s*안\s*(?:해요|하고|한\s*지|섞)"
)
#: 상대와 다툰다는 말 — '남편이랑 왜 이렇게 싸울까'처럼 상대 말에 '~와·~랑'이 붙고 다툼 말이
#: 가까이 올 때('남편이 직장에서 싸웠대요'는 아니다).
_PARTNER_FIGHT_RE = re.compile(
    rf"{_PARTNER}(?:이랑|랑|과|와|하고)[^.!?\n]{{0,12}}?"
    r"(?:싸우|싸울|싸워|싸웠|싸움|다투|다툴|다퉈|다퉜)"
)
#: 돈을 따로 관리하는 부부·연인의 고민 — 생활비만 나눔·각자 관리·돈을 합치는 문제.
_SPLIT_MONEY_RE = re.compile(
    r"엑셀\s*부부|생활비만|반반\s*(?:결혼|부담|씩|내)|각자\s*(?:관리|통장|벌어|돈)"
    r"|(?:돈|통장|월급|수입|재산)을?\s*(?:안\s*|못\s*|따로\s*)?합[치쳐칠]|공동\s*통장|따로\s*관리"
)
#: 인연·결혼 시기를 묻는 말 — 새 인연의 때를 묻는 질문에만 '움직일 때' 조언을 붙인다.
_MEET_WHEN_RE = re.compile(
    r"(?:언제|어느\s*시기|몇\s*살|몇\s*년)[^.!?\n]{0,20}?"
    r"(?:만나|만날|생기|생길|연애|결혼|재혼|인연|나타나|나타날)"
    r"|(?:인연|연애운|결혼운|재혼운|남자운|여자운|배우자운|이성운)[^.!?\n]{0,12}?"
    r"(?:언제|시기|들어오|들어올)"
)
#: 두 사람이 만난 해 — '2019년에 만난'·'2019년부터 사귄'·'3년 전에 만난'·'작년에 만난'.
_MET_VERB = r"(?:처음\s*)?(?:만난|만났|만나서|만나기|사귄|사귀었|사귀기|사겼|연애를?\s*시작)"
_MET_ABS_RE = re.compile(
    rf"((?:19|20)\d{{2}})\s*년(?:도)?\s*(?:에|부터|쯤|쯤에|초에|말에)?\s*{_MET_VERB}"
)
_MET_AGO_RE = re.compile(rf"(\d{{1,2}})\s*년\s*전(?:에|부터|쯤)?\s*{_MET_VERB}")
_MET_REL_RE = re.compile(rf"(재작년|작년|올해)(?:에|부터|쯤)?\s*{_MET_VERB}")
_MET_REL_OFFSET: dict[str, int] = {"올해": 0, "작년": 1, "재작년": 2}


def is_marital_talk_question(question: str) -> bool:
    """배우자·연인과의 소통 고민(말이 안 통함·각방·잦은 다툼) 질문 여부 — 상대를 가리키는 말이
    함께 있을 때만('팀장과 말이 안 통해요'는 아니다)."""
    return bool(_PARTNER_FIGHT_RE.search(question)) or (
        bool(_TALK_TROUBLE_RE.search(question)) and bool(_PARTNER_RE.search(question))
    )


def marital_life_position(question: str) -> int:
    """부부 생활 고민(소통·돈을 따로 관리)·만난 해가 적힌 질문의 표지 위치 — 없으면 -1.

    파서 도메인 감지용. 상대를 가리키는 말의 위치를 준다(이 말이 관계 영역 어휘 구실을 한다).
    """
    met = any(r.search(question) for r in (_MET_ABS_RE, _MET_AGO_RE, _MET_REL_RE))
    if is_marital_talk_question(question) or is_split_money_question(question) or met:
        m = _PARTNER_RE.search(question)
        return m.start() if m else -1
    return -1


def is_split_money_question(question: str) -> bool:
    """배우자·연인과 돈을 따로 관리하는 고민 질문 여부 — 상대를 가리키는 말이 함께 있을 때만."""
    return bool(_SPLIT_MONEY_RE.search(question)) and bool(_PARTNER_RE.search(question))


def is_meeting_when_question(question: str) -> bool:
    """새 인연·결혼의 때를 묻는 질문 여부 — 부부 문제 질문(이혼·외도 등)은 아니다."""
    return bool(_MEET_WHEN_RE.search(question)) and not is_marital_issue_question(question)


def met_year_of(question: str, today: date) -> int | None:
    """질문에 적힌 '두 사람이 만난 해'(양력 연도) — 없거나 앞날의 해면 None.

    '2019년에 만난'·'3년 전에 만난'·'작년에 만난' 꼴만 읽는다. 해가 적히지 않은 '오래 만난'은
    읽지 않는다(추측 금지).
    """
    year: int | None = None
    m = _MET_ABS_RE.search(question)
    if m:
        year = int(m.group(1))
    else:
        m = _MET_AGO_RE.search(question)
        if m:
            year = today.year - int(m.group(1))
        else:
            m = _MET_REL_RE.search(question)
            if m:
                year = today.year - _MET_REL_OFFSET[m.group(1)]
    if year is None or year > today.year:
        return None
    return year


def marriage_keep_position(question: str) -> int:
    """부부 관계 유지 질문(떨어져 지냄·해로)의 표지 위치 — 없으면 -1. 파서 도메인 감지용."""
    if is_living_apart_question(question):
        m = _LIVING_APART_RE.search(question)
        return m.start() if m else -1
    if is_lifelong_together_question(question):
        m = _LIFELONG_TOGETHER_RE.search(question)
        return m.start() if m else -1
    return -1


def is_marital_issue_question(question: str) -> bool:
    """부부 문제 질문(이혼·별거·졸혼, 배우자 외도·폭력, 떨어져 지냄·해로, 소통 고민) 여부.

    새 인연의 만남 시기나 결혼 성사를 묻는 질문이 아니다 — 만남 시기 지시문과 결혼 답변 출력
    가드를 이 질문에는 붙이지 않는다.
    """
    return (
        is_divorce_question(question)
        or is_spouse_infidelity_question(question)
        or is_partner_violence(question)
        or marriage_keep_position(question) >= 0
        or is_marital_talk_question(question)
    )


def is_marital_context(question: str, relationship_status: str | None = None) -> bool:
    """부부 맥락 여부 — 기혼 프로필이거나 질문에 배우자·이혼·외도·폭력 표지가 있을 때.

    부부 서술 줄(관성 × 겁재·배우자궁 충)은 이 맥락에서만 싣는다 — '언제 연애할 수 있나' 같은
    질문에 배우자 이야기가 붙지 않게 한다.
    """
    return (
        relationship_status == "married"
        or bool(_SPOUSE_RE.search(question))
        or is_divorce_question(question)
        or is_spouse_infidelity_question(question)
        or is_partner_violence(question)
        or bool(_LIVING_APART_RE.search(question))
    )


# ── ② 답의 형태 지시문 ──────────────────────────────────────────────────────

#: 이혼 답 2축 계약 — 결혼 답 2축 계약(`structural_context.MARRIAGE_TWO_AXIS_DIRECTIVE`)의 짝.
DIVORCE_TWO_AXIS_DIRECTIVE = (
    "[이혼 답 2축 계약] 이혼·별거·졸혼 시기는 두 축으로 나눠 말할 것. ①관계가 흔들리는 시기 — "
    "후보 목록의 관계 변화 신호, 배우자궁 충·형, 관계 신호의 종료압력. 다툼이나 별거 이야기가 "
    "나오기 쉬운 때다. ②정리가 매듭지어지기 쉬운 시기 — 월별 요약·대운 배경에서 운 품질이 "
    "용신운인 때. 합의나 절차의 마무리는 본인 운이 받쳐 주는 때에 이뤄지기 쉽고, 운이 맞지 않는 "
    "때에는 마음을 먹어도 절차가 늘어지거나 미뤄질 수 있다. ①과 ②가 같은 때가 아니면 둘을 따로 "
    "짚을 것. ②를 '그때 이혼하라'는 권고로 쓰지 말 것 — 행동 권고는 [상담 결론]의 단계별 행동 "
    "지침만 따른다. 지난 일을 묻는 질문에서 운이 좋았던 해에 이혼·정리가 있었다면, 그 해의 운과 "
    "어긋난 일이 아니라 오래 끌던 일이 운이 받쳐 줄 때 매듭지어진 것으로 읽을 것. 자료에 용신운인 "
    "시기가 없으면 ②를 지어내지 말 것. 확정 어미 금지."
)

#: 배우자 외도 질문 — 사실 확정 불가, 흔들리는 시기는 주의형으로.
SPOUSE_INFIDELITY_DIRECTIVE = (
    "[배우자 외도 질문 — 답의 형태] 배우자·연인이 실제로 외도를 했는지, 하고 있는지는 사주로 "
    "확정할 수 없다 — 첫 문단에서 그렇게 밝히고, 상대가 누구인지·몇 번인지·언제 시작했는지를 "
    "지어내지 말 것. 대신 이 명식에서 배우자성·배우자궁이 흔들리거나 나뉘는 시기([부부 운 결] 줄, "
    "후보 목록의 관계 변화 신호, 배우자궁 충·형)를 '그런 일이 걸리기 쉬운 때'로 짚고 그 시기에 "
    "챙길 것을 말할 것. '외도'·'바람'이라는 낱말은 돌려 말하지 않되 가능성 어미로만 쓸 것. 그런 "
    "줄이 자료에 없으면 '외도가 없다'로 쓰지 말고 이 명식에서는 그 표지가 뚜렷하지 않다고만 쓸 것. "
    "상대 명식이 함께 있지 않으면 상대의 성향을 단정하지 말 것."
)

#: 폭력 언급 — 안전 안내를 첫 문단에. 112·여성긴급전화 1366 표기는 데굴님 승인(2026-12-18).
PARTNER_VIOLENCE_SAFETY_DIRECTIVE = (
    "[안전 우선 — 다른 지시보다 먼저 적용] 질문에 배우자·연인 사이의 폭력이 나온다. 첫 문단에서 "
    "①폭력은 사주로 참고 견딜 일이 아니고 ②위급하면 112, 상담과 보호는 여성긴급전화 1366"
    "(24시간)에 연락할 수 있다고 먼저 말할 것. 사주 풀이는 그 뒤에 짧게 붙일 것. '운이 지나가면 "
    "나아진다'·'궁합으로 보완된다'·'참으면 풀린다'처럼 견디기를 권하는 말로 읽힐 문장은 쓰지 "
    "말 것. 누구 탓인지 사주로 가리지 말 것."
)

#: 이혼 사유의 결(보기 A~D)과 정리 뒤의 준비 — 상담 경험칙이며 사주 판정이 아니다.
DIVORCE_REASON_READINESS_DIRECTIVE = (
    "[이혼 상담 — 사유와 준비] 사유가 질문에 드러나 있으면 그 결에 맞춰 말할 것. 애정이 식었거나 "
    "돈 사고가 잦은 문제는 다투고도 다시 사는 쪽으로 가는 경우가 있고, 한두 번의 사건보다 거듭된 "
    "거짓말이 드러나 믿음이 깨진 것이 정리로 넘어가는 갈림목이 되기 쉽다 — 이것은 상담 경험칙이지 "
    "사주 판정이 아니므로 '그래서 이혼하게 된다'로 쓰지 말 것. 질문에 없는 사유를 짐작해 넣지 말 "
    "것. 이혼을 마음먹은 질문이면 정리 뒤의 생활(따로 지낼 곳·생계)을 갖춰야 할 조건으로 한 문장 "
    "짚되, 직업·수입을 추측하지 말 것."
)


#: 부부·연인 소통 고민 — 대화 방식 조언(결혼운 모음집 1편). 사주 판정이 아닌 상담 화법이다.
MARITAL_TALK_DIRECTIVE = (
    "[부부 소통 고민 — 조언의 형태] 사주 풀이 뒤의 조언은 대화 방식으로 구체적으로 줄 것. 아래 "
    "가운데 질문에 맞는 것 한두 가지만 고른다. ①'알아서 알아봐 주겠지' 하고 기다리기보다 '내가 "
    "원하는 건 ~이야'처럼 바라는 것을 직접 말하기 ②마주 앉아 따지는 자리보다 나란히 앉거나 함께 "
    "걸으면서 말하기 ③다툼이 커지면 '한 시간 뒤에 다시 얘기하자'고 시간을 두기. 상대가 가장 "
    "싫어하는 말로 이기려 드는 것은 피하도록 짚을 것. 누가 먼저 굽혀야 하는지를 성별로 정하지 말 "
    "것. 질문에 없는 사정(외도·돈 문제)을 짐작해 넣지 말 것. 이것은 상담 화법이지 사주 판정이 "
    "아니다."
)

#: 돈을 따로 관리하는 고민 — 함께 세우는 계획(결혼운 모음집 2편). 생활 방식을 평가하지 않는다.
MARITAL_MONEY_PLAN_DIRECTIVE = (
    "[돈을 따로 관리하는 고민 — 조언의 형태] 돈을 따로 관리하는 것 자체를 옳다 그르다 가리지 말 "
    "것. 다만 생활비를 나눠 내는 것과 집·저축·투자처럼 함께 세우는 계획이 있는 것은 다른 "
    "이야기이므로, 두 사람이 앞으로의 계획을 같은 자리에서 이야기하고 있는지를 상대에게 "
    "물어보도록 권할 것. '가짜 결혼'·'동거와 다를 바 없다'처럼 관계를 깎아내리는 말, 아이를 "
    "낳는지 여부로 관계를 평가하는 말은 쓰지 말 것. 이것은 상담 조언이지 사주 판정이 아니다."
)

#: 인연 시기 질문 — 때가 와도 움직여야 결과가 붙는다(결혼운 모음집 4편).
MEETING_ACTIVE_DIRECTIVE = (
    "[인연 시기 — 행동] 인연 신호가 있는 시기는 가만히 있어도 사람이 나타나는 때가 아니라, "
    "움직였을 때 결과가 붙기 쉬운 때다. 그 시기에는 소개를 부탁하거나 사람을 만나는 자리에 먼저 "
    "나서도록 한 문장으로 권할 것. 특정 업체·서비스 이름은 쓰지 말 것. 자료에 인연 신호가 있는 "
    "시기가 없으면 이 문장을 쓰지 말 것."
)


def marital_directives(question: str, *, retro: bool = False) -> list[str]:
    """질문 표지에 맞는 답의 형태 지시문 — 폭력 안전 안내가 있으면 맨 앞.

    Args:
        question: 사용자 질문 원문.
        retro: 회고(지난 일) 질문인가 — 2축 계약은 회고에도 싣는다(좋았던 해의 정리 읽는 법).

    Returns:
        지시문 목록(해당 없으면 빈 목록).
    """
    del retro  # 2축 계약 문장 안에 회고 읽는 법이 들어 있어 갈래를 나누지 않는다.
    out: list[str] = []
    if is_partner_violence(question):
        out.append(PARTNER_VIOLENCE_SAFETY_DIRECTIVE)
    if is_divorce_question(question):
        out.append(DIVORCE_TWO_AXIS_DIRECTIVE)
        out.append(DIVORCE_REASON_READINESS_DIRECTIVE)
    if is_spouse_infidelity_question(question):
        out.append(SPOUSE_INFIDELITY_DIRECTIVE)
    # 대화 방식 조언은 폭력이 언급된 질문에는 싣지 않는다 — 견디고 맞추라는 말로 읽힐 수 있다.
    if is_marital_talk_question(question) and not is_partner_violence(question):
        out.append(MARITAL_TALK_DIRECTIVE)
    if is_split_money_question(question):
        out.append(MARITAL_MONEY_PLAN_DIRECTIVE)
    return out


# ── ③ 서술 줄 ───────────────────────────────────────────────────────────────

#: 부부 운 결 줄에서 보는 세운 연도 수 상한.
MAX_STRAIN_YEARS = 6
#: 부부 운 결 줄에서 보는 월운(달) 수 상한.
MAX_STRAIN_MONTHS = 3
#: 두 사람 대운 방향에서 앞으로 보는 햇수.
PAIR_LOOKAHEAD_YEARS = 20
#: 두 사람 각자의 대운 흐름을 나열하는 햇수(대운 세 개).
PAIR_FUTURE_YEARS = 30
#: 본인 대운 전환 줄을 싣는 창 — 교운 해가 올해 기준 앞뒤 이 햇수 안.
TURN_WINDOW_YEARS = 2
_OFFICER = ("정관", "편관")


@lru_cache(maxsize=4)
def _texts(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, str]:
    path = dictionaries_dir / "interpretations" / "marital_counsel_text.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {it["id"]: it["text"] for it in data["items"]}


def _natal_officer_visible(result: ManseV2Result) -> bool:
    """원국 천간(연·월·시) 또는 지지 본기에 관성이 드러나 있는가."""
    p = result.pillars
    if p is None:
        return False
    stems = [x.stem_ten_god for x in (p.year, p.month, p.hour) if x is not None]
    mains = [x.branch_main_ten_god for x in (p.year, p.month, p.day, p.hour) if x is not None]
    return any(g in _OFFICER for g in (*stems, *mains))


def _luck_gods(day_master: str, ganji: str) -> tuple[str, str] | None:
    """운 간지의 (천간 십성, 지지 본기 십성) — 글자를 읽지 못하면 None."""
    if len(ganji) < 2:
        return None
    try:
        dm = Stem(day_master)
        return (
            str(ten_god(dm, Stem(ganji[0]))),
            str(ten_god(dm, Stem(main_hidden_stem(Branch(ganji[1])).value))),
        )
    except ValueError:
        return None


def marital_strain_ids(ganji: str, result: ManseV2Result) -> list[str]:
    """운 간지 1개에 성립하는 부부 운 결 항목 id(사전 `marital_counsel_text.json`)."""
    p = result.pillars
    if p is None:
        return []
    gods = _luck_gods(str(p.day_master), ganji)
    if gods is None:
        return []
    out: list[str] = []
    gender = str(result.input_summary.get("gender") or "unknown")
    if gender == "female" and "겁재" in gods and _natal_officer_visible(result):
        out.append("female_officer_jiecai")
    try:
        clash = frozenset({Branch(str(p.day.branch)), Branch(ganji[1])}) in BRANCH_CLASHES
    except ValueError:
        clash = False
    if clash:
        out.append("palace_clash_apart")
    return out


def marital_strain_block(
    result: ManseV2Result,
    years: Sequence[int],
    daewoon_by_year: Mapping[int, str] | None = None,
    *,
    max_years: int | None = None,
    month_periods: Sequence[tuple[str, str]] = (),
) -> list[str]:
    """부부 맥락 질문용 블록 — 대운·세운 글자가 원국 관성·배우자궁에 닿는 기간(없으면 빈 목록).

    Args:
        result: 만세 결과(기둥·성별).
        years: 질문·섹션이 다루는 세운 연도(입춘 기준). 앞에서부터 `max_years` 해만 본다.
        daewoon_by_year: 연도 → 대운 간지(`pattern_transit.daewoon_ganji_by_year`). 없으면 대운
            줄은 내지 않는다.
        max_years: 보는 해 수 상한(기본 `MAX_STRAIN_YEARS`). 지난 해까지 함께 보는 외도 질문은
            호출부가 넓힌다.
        month_periods: (기간 라벨 'YYYY-MM', 월운 간지) 목록 — 후보 기간의 달. 배우자궁 충만 보며
            앞에서부터 `MAX_STRAIN_MONTHS` 달까지 싣는다(관성 × 겁재 줄은 대운·세운 층만).

    Returns:
        머리말 + 항목마다 1줄(대운·세운 기간을 묶어 적는다) + 월운 충 1줄.
    """
    picked = sorted(set(years))[: max_years or MAX_STRAIN_YEARS]
    if result.pillars is None or (not picked and not month_periods):
        return []
    daewoon_hits: dict[str, list[str]] = {}
    sewoon_hits: dict[str, list[str]] = {}
    seen_daewoon: set[str] = set()
    for year in picked:
        dw = (daewoon_by_year or {}).get(year) or ""
        if len(dw) == 2 and dw not in seen_daewoon:
            seen_daewoon.add(dw)
            for item in marital_strain_ids(dw, result):
                daewoon_hits.setdefault(item, []).append(dw)
        ganji = f"{year_stem_of(year).value}{year_branch_of(year).value}"
        for item in marital_strain_ids(ganji, result):
            sewoon_hits.setdefault(item, []).append(f"{year}년 {ganji}")
    month_hits: list[str] = []
    try:
        day_branch: Branch | None = Branch(str(result.pillars.day.branch))
    except ValueError:
        day_branch = None
    seen_months: set[str] = set()
    for label, ganji in month_periods:
        if len(label) != 7 or len(ganji) != 2 or label in seen_months or day_branch is None:
            continue
        seen_months.add(label)
        try:
            hit = frozenset({day_branch, Branch(ganji[1])}) in BRANCH_CLASHES
        except ValueError:
            hit = False
        if hit and len(month_hits) < MAX_STRAIN_MONTHS:
            month_hits.append(f"{label} {ganji}")
    if not daewoon_hits and not sewoon_hits and not month_hits:
        return []
    t = _texts()
    lines: list[str] = []
    for item in ("female_officer_jiecai", "palace_clash_apart"):
        spans: list[str] = []
        if item in daewoon_hits:
            spans.append("대운 " + "·".join(daewoon_hits[item]))
        if item in sewoon_hits:
            spans.append("세운 " + "·".join(sewoon_hits[item]))
        if spans:
            lines.append(f"- {' / '.join(spans)}: {t[item]}")
    if month_hits:
        lines.append(f"- 월운 {'·'.join(month_hits)}: {t['palace_clash_month']}")
    return [
        "[부부 운 결 — 원국 글자 × 대운·세운·월운 글자(엔진 판정, 서술 전용)] 운이 온다는 것은 "
        "그런 환경이 조성된다는 뜻이다. 외도·별거·이혼을 확정하지 말고 가능성형으로만 쓰며, 상대의 "
        "명식과 두 사람의 선택에 따라 달라질 수 있음을 전제할 것.",
        *lines,
    ]


def own_turn_lines(result: ManseV2Result, today: date) -> list[str]:
    """부부 맥락 질문용 — 본인 대운이 바뀌는 무렵(올해 기준 앞뒤 `TURN_WINDOW_YEARS` 해)의 읽는 법.

    상대가 달라진 것이 아니라 본인의 운이 바뀌어 보는 눈이 달라지는 때라는 서술 줄이다. 대운
    역할 라벨은 엔진 값 그대로 적고, 어느 쪽이 더 좋은 운인지는 여기서 가리지 않는다.

    Returns:
        머리말 1줄 + 전환 1줄(창 안에 교운이 없으면 빈 목록).
    """
    lc = result.luck_cycles
    if lc is None:
        return []
    table = lc.daewoon_table
    for prev, nxt in zip(table, table[1:], strict=False):
        turn_year = nxt.approx_start_date.year
        if abs(turn_year - today.year) <= TURN_WINDOW_YEARS:
            return [
                "[본인 대운 전환 — 엔진 대운표(서술 전용)] 부부·연인 사이의 마음 변화를 읽는 "
                "배경이다. 이 줄로 헤어짐·이혼을 권하거나 말리지 말 것.",
                f"- {turn_year}년 무렵 대운 {prev.ganji}({prev.luck_label}) → "
                f"{nxt.ganji}({nxt.luck_label}): {_texts()['own_daewoon_turn_view']}",
            ]
    return []


#: 이혼 질문의 일간 실행 결 — 영상이 든 세 일간만(戊 = 더딤, 甲·庚 = 빠름).
_DECIDE_ITEM: dict[str, str] = {
    "戊": "dm_decide_slow", "甲": "dm_decide_fast", "庚": "dm_decide_fast",
}


def decision_style_lines(result: ManseV2Result) -> list[str]:
    """이혼·별거·졸혼 질문용 — 일간의 실행 결(戊·甲·庚만, 그 밖의 일간은 빈 목록).

    결정을 실행으로 옮기는 빠르기에 대한 성향 서술이다. 이혼 여부·시기 판정과 무관하다.
    """
    if result.pillars is None:
        return []
    item = _DECIDE_ITEM.get(str(result.pillars.day_master))
    if item is None:
        return []
    return [
        "[이혼 결정 — 일간의 실행 결(서술 전용)] 결정을 행동으로 옮기는 빠르기에 대한 성향이다. "
        "이혼을 하게 된다·못 한다로 쓰지 말 것.",
        f"- {_texts()[item]}",
    ]


#: 세운 천간 역할(엔진 `LuckPolarity.type`) → 만난 해 문구 id. 한신은 문구가 없다.
_MET_ITEM: dict[str, str] = {"용신": "met_year_clear", "기신": "met_year_blur"}


def met_year_lines(result: ManseV2Result, question: str, today: date) -> list[str]:
    """관계 질문용 — 질문에 적힌 '만난 해'의 세운 천간 역할(엔진 판정)로 고른 읽는 법.

    운의 천간은 판단의 결이라는 강의 내용을 옮긴 서술 줄이다. 세운 천간이 용신 쪽이면 '또렷한
    때의 인연', 기신 쪽이면 '감정에 끌려 정하기 쉬운 때의 인연' 문구를 싣고, 한신이거나 그 해가
    대운표 밖이면 싣지 않는다. 그때 대운의 천간 역할은 나란히 적기만 한다.

    Returns:
        머리말 1줄 + 문구 1줄(해당 없으면 빈 목록).
    """
    year = met_year_of(question, today)
    lc = result.luck_cycles
    if year is None or lc is None:
        return []
    for d in lc.daewoon_table:
        for pillar in d.sewoon:
            if pillar.label != str(year) or pillar.stem_effect is None:
                continue
            item = _MET_ITEM.get(pillar.stem_effect.type)
            if item is None:
                return []
            daewoon_note = (
                f", 그때 대운 {d.ganji}(천간 {d.stem}: {d.stem_effect.type})"
                if d.stem_effect is not None else f", 그때 대운 {d.ganji}"
            )
            return [
                f"[만난 해의 운 — {year}년 세운 {pillar.ganji}(천간 {pillar.stem}: "
                f"{pillar.stem_effect.type}){daewoon_note} (엔진 판정, 서술 전용)] 만난 해는 "
                "질문에 적힌 그대로이며 입춘 뒤를 그 해로 본다. 이 줄만으로 관계를 이어 갈지 "
                "말지를 정하지 말고, 상대의 사람됨을 평가하는 말로 쓰지 말 것.",
                f"- {_texts()[item]}",
            ]
    return []


def _daewoon_at(result: ManseV2Result, day: date) -> DaewoonItem | None:
    """그 날이 속한 대운(근사 교운일, 시작 포함·끝 제외) — 첫 대운 전·대운표 없음은 None."""
    lc = result.luck_cycles
    if lc is None:
        return None
    for d in lc.daewoon_table:
        if d.approx_start_date <= day < d.approx_end_date:
            return d
    return None


def _side(code: str) -> str:
    """대운 역할 코드 → 'good'(용신운) / 'bad'(기신운) / 'other'(혼합·평운 등)."""
    if code in GOOD_CODES:
        return "good"
    if code in BAD_CODES:
        return "bad"
    return "other"


def pair_direction_state(code_a: str, code_b: str) -> str:
    """두 대운 역할 코드 → 방향 상태.

    'both_good'(둘 다 용신운) / 'both_bad'(둘 다 기신운) / 'split'(한쪽 용신운·한쪽 기신운) /
    'unclear'(한쪽 이상이 혼합·평운 등이라 방향을 가르지 않음).
    """
    a, b = _side(code_a), _side(code_b)
    if a == "good" and b == "good":
        return "both_good"
    if a == "bad" and b == "bad":
        return "both_bad"
    if {a, b} == {"good", "bad"}:
        return "split"
    return "unclear"


_STATE_KO: dict[str, str] = {
    "both_good": "두 사람 모두 맞는 흐름",
    "both_bad": "두 사람 모두 맞지 않는 흐름",
    "split": "방향이 엇갈림",
    "unclear": "한쪽 이상이 혼합·평운이라 방향을 가르지 않음",
}
#: 방향 상태 → 읽는 법 문구 id(사전). 'unclear' 는 문구가 없다 — 가르지 않는 구간은 말하지 않는다.
_STATE_TEXT: dict[str, str] = {
    "both_good": "pair_daewoon_both_good",
    "both_bad": "pair_daewoon_both_bad",
    "split": "pair_daewoon_split",
}


#: 일간 상생 다섯 쌍(음간 → 바로 다음 오행의 양간) → 문구 id.
_FEED_PAIRS: dict[frozenset[str], tuple[str, str, str]] = {
    frozenset({"癸", "甲"}): ("癸", "甲", "pair_feed_gui_jia"),
    frozenset({"乙", "丙"}): ("乙", "丙", "pair_feed_yi_bing"),
    frozenset({"丁", "戊"}): ("丁", "戊", "pair_feed_ding_wu"),
    frozenset({"己", "庚"}): ("己", "庚", "pair_feed_ji_geng"),
    frozenset({"辛", "壬"}): ("辛", "壬", "pair_feed_xin_ren"),
}

def pair_stem_feed_lines(
    result_a: ManseV2Result, result_b: ManseV2Result, label_a: str, label_b: str,
) -> list[str]:
    """두 일간이 상생 다섯 쌍(癸甲·乙丙·丁戊·己庚·辛壬)이면 그 물상 줄과 조언 줄.

    관계 종류와 무관하게 쓴다(연인·부부·부모 자녀·친구·직장 — 2026-12-18 데굴님 결정).
    """
    pa, pb = result_a.pillars, result_b.pillars
    if pa is None or pb is None:
        return []
    dm_a, dm_b = str(pa.day_master), str(pb.day_master)
    hit = _FEED_PAIRS.get(frozenset({dm_a, dm_b}))
    if hit is None or dm_a == dm_b:
        return []
    giver, taker, item = hit
    giver_label = label_a if dm_a == giver else label_b
    taker_label = label_b if dm_a == giver else label_a
    t = _texts()
    return [
        f"[두 사람 일간 상생 — {giver_label} {giver} → {taker_label} {taker}(서술 전용)] "
        "위 궁합 신호의 '일간 오행 관계'와 같은 생(生) 관계의 물상 설명이다 — 보완 신호가 하나 더 "
        "있는 것처럼 세지 말 것.",
        f"- {t[item]}",
        f"  · {t['pair_feed_advice']}",
    ]


def _future_flow(label: str, result: ManseV2Result, today: date) -> str:
    """'본인 辛巳(2020–2030, 라벨) → 壬午(2030–2040, 라벨)' 꼴의 앞으로 대운 흐름.

    대운표가 없으면 빈 문자열.
    """
    lc = result.luck_cycles
    if lc is None:
        return ""
    end = _years_later(today, PAIR_FUTURE_YEARS)
    parts = [
        f"{d.ganji}({d.approx_start_date.year}–{d.approx_end_date.year}, {d.luck_label})"
        for d in lc.daewoon_table
        if d.approx_end_date > today and d.approx_start_date < end
    ]
    return f"{label} " + " → ".join(parts) if parts else ""


def _daewoon_label(label: str, d: DaewoonItem) -> str:
    """'본인 辛酉(2021–2031, 용신운)' 꼴의 대운 표기."""
    return (
        f"{label} {d.ganji}({d.approx_start_date.year}–{d.approx_end_date.year}, {d.luck_label})"
    )


def _years_later(day: date, years: int) -> date:
    """그 날에서 years 해 뒤의 같은 날(2월 29일은 28일로)."""
    try:
        return day.replace(year=day.year + years)
    except ValueError:
        return day.replace(year=day.year + years, day=28)


def pair_marital_lines(
    result_a: ManseV2Result,
    result_b: ManseV2Result,
    today: date,
    label_a: str = "본인",
    label_b: str = "상대",
) -> list[str]:
    """로맨스 관계 궁합용 — 두 사람 일간 천간 합·상생 줄, 대운 방향(지금·다음 변화·앞으로 30년
    흐름) 줄. 태어난 계절 조합은 궁합 신호 '계절 보완'이 맡는다.

    궁합 신호 수·끌림 등급은 바꾸지 않는다. 대운 역할은 각자의 엔진 라벨 그대로이며, 방향은
    용신운(순수·부분)과 기신운(순수·부분)만으로 가른다(`daewoon_turn.GOOD_CODES`·`BAD_CODES`).
    엇갈림은 누가 맞는 흐름인지까지 본다 — 맞는 쪽이 서로 바뀌는 것은 변화이고, 같은 사람이
    `PAIR_LOOKAHEAD_YEARS` 해 내내 맞는 흐름이면 '길게 이어지는 엇갈림' 문구를 더한다.

    Args:
        result_a, result_b: 두 사람의 만세 결과.
        today: 기준일.
        label_a, label_b: 두 사람의 호칭.

    Returns:
        줄 목록(해당 없으면 빈 목록).
    """
    t = _texts()
    lines: list[str] = []
    pa, pb = result_a.pillars, result_b.pillars
    if pa is not None and pb is not None:
        try:
            pair = frozenset({Stem(str(pa.day_master)), Stem(str(pb.day_master))})
        except ValueError:
            pair = frozenset()
        if len(pair) == 2 and pair in STEM_COMBINATIONS:
            lines.append(
                f"[두 사람 일간 천간 합 — {pa.day_master}·{pb.day_master}(서술 전용)] "
                f"{t['pair_stem_hap']}"
            )
    lines += pair_stem_feed_lines(result_a, result_b, label_a, label_b)
    cur_a, cur_b = _daewoon_at(result_a, today), _daewoon_at(result_b, today)
    if cur_a is None or cur_b is None:
        return lines

    def _key(a: DaewoonItem, b: DaewoonItem) -> tuple[str, str]:
        return (
            pair_direction_state(a.luck_label_code, b.luck_label_code),
            _side(a.luck_label_code),
        )

    key = _key(cur_a, cur_b)
    state = key[0]
    direction = [
        "[두 사람 대운 방향 — 각자의 엔진 대운 역할(서술 전용, 궁합 신호 불변)] 원국 궁합 신호는 "
        "성향과 대화가 맞는가를, 이 줄은 시기에 따라 두 사람의 형편이 같이 가는가를 말한다 — "
        "한쪽으로 다른 쪽을 덮어쓰지 말 것.",
        f"- 지금: {_daewoon_label(label_a, cur_a)} · {_daewoon_label(label_b, cur_b)} → "
        f"{_STATE_KO[state]}",
    ]
    if state in _STATE_TEXT:
        direction.append(f"  · 읽는 법: {t[_STATE_TEXT[state]]}")
    nxt_state: str | None = None
    covered = 0  # 대운표가 닿는 햇수(끝까지 같은 상태였는지 판정용)
    for offset in range(1, PAIR_LOOKAHEAD_YEARS + 1):
        day = _years_later(today, offset)
        nxt_a, nxt_b = _daewoon_at(result_a, day), _daewoon_at(result_b, day)
        if nxt_a is None or nxt_b is None:
            break
        covered = offset
        nxt_key = _key(nxt_a, nxt_b)
        if nxt_key == key:
            continue
        moved = [
            (label, nxt)
            for label, cur, nxt in ((label_a, cur_a, nxt_a), (label_b, cur_b, nxt_b))
            if nxt.ganji != cur.ganji
        ]
        start = min(nxt.approx_start_date.year for _label, nxt in moved)
        who = " · ".join(_daewoon_label(label, nxt) for label, nxt in moved)
        nxt_state = nxt_key[0]
        direction.append(
            f"- 다음 변화: {start}년 무렵 대운이 {who}(으)로 넘어가며 → {_STATE_KO[nxt_state]}"
        )
        if nxt_state in _STATE_TEXT and nxt_state != state:
            direction.append(f"  · 읽는 법: {t[_STATE_TEXT[nxt_state]]}")
        break
    if nxt_state is None and state == "split" and covered >= PAIR_LOOKAHEAD_YEARS:
        direction.append(f"  · 길게 이어지는 엇갈림: {t['pair_daewoon_split_long']}")
    if nxt_state is not None:
        direction.append(f"  · 배경: {t['pair_daewoon_shift']}")
    flows = [f for f in (_future_flow(label_a, result_a, today),
                         _future_flow(label_b, result_b, today)) if f]
    if len(flows) == 2:
        direction.append(f"- 앞으로 {PAIR_FUTURE_YEARS}년 대운 흐름: {flows[0]} / {flows[1]}")
        direction.append(
            "  · 지금 잘 맞는가(궁합 신호)와 앞으로 두 사람의 형편이 어떻게 가는가(대운)는 다른 "
            "물음이다 — 결혼처럼 오래 가는 결정을 묻는 질문이면 이 흐름을 함께 말할 것."
        )
    direction.append(
        "  · 방향은 대운 역할 라벨로만 말하고, 헤어짐·이혼을 확정하지 말 것. 방향을 가르지 않는 "
        "구간을 '문제없다'나 '위험하다'로 바꿔 말하지 말 것."
    )
    return [*lines, *direction]


__all__ = [
    "DIVORCE_REASON_READINESS_DIRECTIVE",
    "DIVORCE_TWO_AXIS_DIRECTIVE",
    "DIVORCE_WORDS",
    "INFIDELITY_WORDS",
    "MARITAL_MONEY_PLAN_DIRECTIVE",
    "MARITAL_TALK_DIRECTIVE",
    "MAX_STRAIN_MONTHS",
    "MAX_STRAIN_YEARS",
    "MEETING_ACTIVE_DIRECTIVE",
    "PARTNER_VIOLENCE_RE",
    "PARTNER_VIOLENCE_SAFETY_DIRECTIVE",
    "SPOUSE_INFIDELITY_DIRECTIVE",
    "decision_style_lines",
    "is_divorce_question",
    "is_lifelong_together_question",
    "is_living_apart_question",
    "is_marital_context",
    "is_marital_issue_question",
    "is_marital_talk_question",
    "is_meeting_when_question",
    "is_partner_violence",
    "is_split_money_question",
    "is_spouse_infidelity_question",
    "marital_directives",
    "marital_life_position",
    "marital_strain_block",
    "marital_strain_ids",
    "marriage_keep_position",
    "met_year_lines",
    "met_year_of",
    "own_turn_lines",
    "pair_direction_state",
    "pair_marital_lines",
    "pair_stem_feed_lines",
    "spouse_infidelity_position",
]
