"""십성 속칭 — '무관녀·관다남·식다녀' 같은 말을 엔진 값과 맞춰 보는 층(2026-12-10).

데굴님: "OO남 OO녀의 경우에는 특정 십성이 너무 많거나 적은 경우를 이야기해. 예를들어 관성이 많은
남자: 관다남, 관성이 없는 여자: 무관녀 같은 식으로 지칭해." / "남녀 판정에 따라 해석이 갈리는데"
(doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §15)

속칭 하나에는 세 값이 들어 있다.
- 십성군(또는 낱개 십성) — 관·재·인·식·비 / 편관·정재 …
- 상태 — '무'(표면에 없음)·'다'(많음)·낱개 십성 이름(그 십성이 자리 잡음)
- 성별 — 남·녀. '○다자'는 성별이 없다.

글자 수를 세는 일은 성별과 무관하지만, 그 십성이 **누구를 가리키는가**는 성별로 갈린다(여성의
관성 = 남편, 남성의 재성 = 아내, 여성의 식상 = 자녀). 그래서 '무관녀'는 여성 명식에 쓰는 말이고,
같은 '관성 없음'이 남성 명식에서는 자녀·직장·명예 쪽 이야기가 된다. 이 모듈은
- 질문에서 속칭을 찾아 세 값으로 읽고(`find_slang`),
- 대상 명식의 엔진 값(십성군 가시 글자 수·자리·출생시간 유무·성별)과 맞춰 판정 줄을 만들고
  (`slang_check_lines`),
- 곁들임 한마디가 그 조건의 줄을 먼저 고르도록 조건 낱개를 낸다(`focus_atoms`).

원칙
- 서술 전용이다. 점수·판정·간지·사건 선별에 관여하지 않는다.
- 판정 기준은 말맛 사전과 같다 — 많음 = 표면 글자 `LOVE_TYPE_COUNT_THRESHOLD` 이상, 없음 = 표면
  0글자(출생시간 미상이면 '세 기둥에서는 보이지 않는다'까지만), 낱개 십성 = 월지·일지 자리 또는
  `INDIVIDUAL_TEN_GOD_MIN_COUNT` 글자 이상.
- 성별 육친 기준은 `structural_context.gender_kin_line` 과 같은 통설 표다(테스트가 대조한다).
- 낙인 통설('남편을 잡아먹는다' 등)은 옮기지 않는다.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING

from saju_shared_types.manse_result import ManseV2Result

from . import period_v2_config

if TYPE_CHECKING:  # 질문 파서가 이 모듈을 읽는다 — 명식 사실 모듈은 판정 함수 안에서만 부른다.
    from .scene_bank import ChartFacts

#: 속칭의 줄임 글자 → 십성군.
GROUP_OF_SHORT: dict[str, str] = {
    "관": "관성", "재": "재성", "인": "인성", "식": "식상", "비": "비겁",
}
_GODS = "비견|겁재|식신|상관|편재|정재|편관|정관|편인|정인"
#: 성별 꼬리 — '남' 뒤에 '편'이 오면(남편) 속칭이 아니다.
_SEX_TAIL = r"(?P<sex>남자|여자|남(?!편)|녀)"
#: '○다녀' 뒤에 오가는 말이 이어지면('관 다녀왔어') 속칭이 아니다.
_NOT_GOING = r"(?!왔|와[서도요]?(?![가-힣])|올|갔|가[고서]|오[고는면])"

#: 표면에 없음 — 무관녀·무재남·무인성녀·무식상남·무비겁녀. 군 이름을 다 적으면 한 칸 띄워도 받는다
#: ('무관성 여자').
_ABSENT_RE = re.compile(
    rf"(?<![가-힣])무(?P<short>[관재인식비])(?:(?:성|상|겁)\s?)?{_SEX_TAIL}"
)
#: 많음 — 관다녀·재다남·인다남·식다녀·비다남, 성별 없는 '관다자·비겁다자'. 붙여 쓴 말만 받는다
#: ('간 재다 남자가'·'식다 남자'는 일상어다).
_EXCESS_RE = re.compile(
    rf"(?<![가-힣])(?P<short>[관재인식비])(?:성|상|겁)?다(?:{_SEX_TAIL}{_NOT_GOING}|자)"
)
#: 낱개 십성 + 성별 — 편관녀·정재남. 띄어 쓴 '상관 남자'는 다른 뜻일 수 있어 받지 않는다.
_GOD_RE = re.compile(rf"(?<![가-힣])(?P<god>{_GODS}){_SEX_TAIL}")

_SEX_KO = {"남": "남성", "여": "여성"}
_STATE_KO = {"excess": "많은", "absent": "표면에 없는", "present": "자리 잡은"}
_PALACE_KO = {"year": "연주", "month": "월주", "day": "일주", "hour": "시주"}
_PART_KO = {"stem": "천간", "branch": "지지"}
#: 낱개 십성 → 십성군(말맛 사전의 표와 같다 — 테스트가 대조한다).
_GROUP_OF_GOD: dict[str, str] = {
    "비견": "비겁", "겁재": "비겁", "식신": "식상", "상관": "식상", "편재": "재성",
    "정재": "재성", "편관": "관성", "정관": "관성", "편인": "인성", "정인": "인성",
}

#: 성별별 십성군이 가리키는 사람(통설 육친 — `structural_context._KIN_LINE_KO` 와 같은 내용).
KIN_OF: dict[tuple[str, str], str] = {
    ("여", "관성"): "남편(배우자 글자)",
    ("여", "식상"): "자녀",
    ("여", "재성"): "시댁·물질 환경(편재는 아버지)",
    ("여", "인성"): "어머니",
    ("여", "비겁"): "형제",
    ("남", "재성"): "아내(배우자 글자 — 편재는 아버지)",
    ("남", "관성"): "자녀·직장·명예",
    ("남", "식상"): "내 말과 솜씨(남성 명식의 자녀 글자는 관성)",
    ("남", "인성"): "어머니",
    ("남", "비겁"): "형제",
}
#: 성별별 배우자 글자(십성군).
SPOUSE_GROUP: dict[str, str] = {"여": "관성", "남": "재성"}

#: 속칭 질문에서 곁들임 한마디에 더하는 영역 — 속칭은 연애·일·사람됨을 두루 묻는 말이다.
SLANG_ASIDE_TOPICS: frozenset[str] = frozenset({"love", "work", "self", "talk"})

HEADER = "[속칭 확인 — 질문이 쓴 '○○남·○○녀' 말을 이 명식의 엔진 값과 맞춰 본 결과]"
USE_RULE = (
    "쓰는 법: ①답 첫머리에 이 명식이 그 말에 해당하는지를 아래 판정 그대로 먼저 말한다 — 글자 수를 "
    "스스로 다시 세지 않는다. ②'해당'이면 그 성향은 곁들임 한마디와 명식 해석 자료의 줄로 풀고, "
    "배우자·자녀 이야기는 '이 성별에서 가리키는 사람'을 따른다. ③'성별이 다름'이면 그 말이 다른 "
    "성별의 명식에 쓰는 말임을 한 문장으로 알려 주고, 같은 글자 상태가 이 명식에서는 누구를 "
    "가리키는지로 바꿔 말한다. 질문이 상대(연인·배우자) 이야기로 읽히면 상대의 명식이 있어야 "
    "판정할 수 있다고 덧붙인다. ④'해당 아님'이면 실제 글자 수와 자리를 말해 주고 그 말의 풀이를 이 "
    "명식에 씌우지 않는다. ⑤속칭은 풍문의 말이다 — 결혼·배우자를 두고 겁주는 통설은 옮기지 않고, "
    "시기·성사는 사건 후보와 운으로만 말한다."
)


@dataclass(frozen=True)
class TenGodSlang:
    """질문에 적힌 속칭 1건.

    Attributes:
        surface: 질문에 적힌 말(공백 제거 — '무관녀'·'비겁다자').
        target: 십성군 이름(관성·재성·인성·식상·비겁) 또는 낱개 십성 이름(편관 …).
        state: 'excess'(많음)·'absent'(표면에 없음)·'present'(낱개 십성이 자리 잡음).
        sex: 속칭의 성별('남'·'여'), '○다자'처럼 성별이 없으면 None.
    """

    surface: str
    target: str
    state: str
    sex: str | None

    @property
    def group(self) -> str:
        """이 속칭이 가리키는 십성군(낱개 십성이면 그 십성의 군)."""
        return _GROUP_OF_GOD.get(self.target, self.target)

    @property
    def atom(self) -> str:
        """말맛 사전 조건 낱개 — `group:관성:absent`·`god:편관`."""
        if self.state == "present":
            return f"god:{self.target}"
        return f"group:{self.target}:{self.state}"


def _sex_of_tail(tail: str | None) -> str | None:
    """성별 꼬리('남'·'남자'·'녀'·'여자') → '남'·'여'."""
    if not tail:
        return None
    return "남" if tail.startswith("남") else "여"


def find_slang(text: str | None) -> tuple[TenGodSlang, ...]:
    """질문에서 십성 속칭을 찾는다(적힌 순서, 같은 말은 한 번).

    '준비 다녀왔어'·'무관 남편'·'상관 없는 남자'처럼 속칭이 아닌 말은 받지 않는다.
    """
    src = text or ""
    found: list[tuple[int, TenGodSlang]] = []
    for m in _ABSENT_RE.finditer(src):
        found.append((m.start(), TenGodSlang(
            re.sub(r"\s", "", m.group(0)), GROUP_OF_SHORT[m.group("short")], "absent",
            _sex_of_tail(m.group("sex")),
        )))
    for m in _EXCESS_RE.finditer(src):
        found.append((m.start(), TenGodSlang(
            re.sub(r"\s", "", m.group(0)), GROUP_OF_SHORT[m.group("short")], "excess",
            _sex_of_tail(m.group("sex")),
        )))
    for m in _GOD_RE.finditer(src):
        found.append((m.start(), TenGodSlang(
            m.group(0), m.group("god"), "present", _sex_of_tail(m.group("sex")),
        )))
    out: list[TenGodSlang] = []
    for _pos, term in sorted(found, key=lambda x: x[0]):
        if all(term.surface != t.surface for t in out):
            out.append(term)
    return tuple(out)


def has_slang(text: str | None) -> bool:
    """질문에 십성 속칭이 들었는가."""
    return bool(find_slang(text))


def focus_atoms(terms: tuple[TenGodSlang, ...]) -> tuple[str, ...]:
    """곁들임 한마디가 먼저 고를 조건 낱개 — 속칭이 부른 십성군 상태·낱개 십성."""
    return tuple(dict.fromkeys(t.atom for t in terms))


def _spots(facts: ChartFacts, term: TenGodSlang) -> list[str]:
    """그 십성군(또는 낱개 십성)이 드러난 자리 표기 — '월주 지지(정관)'."""
    out: list[str] = []
    for pos, god in facts.visible:
        key = god if term.state == "present" else _GROUP_OF_GOD.get(god)
        hit = key == term.target
        if hit:
            palace, _, part = pos.partition("_")
            out.append(f"{_PALACE_KO.get(palace, palace)} {_PART_KO.get(part, part)}({god})")
    return out


def _verdict(facts: ChartFacts, term: TenGodSlang) -> str:
    """이 명식이 그 속칭의 글자 조건에 해당하는가 — 엔진 값으로만 말한다."""
    from . import scene_bank as _sb  # 지역 import — 질문 파서 쪽 의존을 가볍게 둔다
    from . import scene_vocab as _sv
    from .love_type import LOVE_TYPE_COUNT_THRESHOLD

    spots = _spots(facts, term)
    where = f" — {', '.join(spots)}" if spots else ""
    if term.state == "excess":
        n = facts.counts.get(term.target, 0)
        if n >= LOVE_TYPE_COUNT_THRESHOLD:
            return f"{term.target} 표면 {n}글자{where} → 해당(많음)"
        return (
            f"{term.target} 표면 {n}글자{where} → 해당 아님(엔진 기준은 표면 "
            f"{LOVE_TYPE_COUNT_THRESHOLD}글자 이상)"
        )
    if term.state == "absent":
        n = facts.counts.get(term.target, 0)
        if n > 0:
            return f"{term.target} 표면 {n}글자{where} → 해당 아님(표면에 있음)"
        if not facts.hour_known:
            return (
                f"{term.target} 세 기둥에서는 보이지 않음 → 출생시간이 없어 '없음'으로 확정하지 "
                "않는다(시주에 있을 수 있다)"
            )
        return f"{term.target} 표면 0글자 → 해당(표면에 없음)"
    if _sb.when_holds(term.atom, facts):
        return f"{term.target}{where} → 해당(월지·일지 자리 또는 두 글자 이상)"
    if spots:
        return (
            f"{term.target}{where} → 드러나 있으나 엔진 기준(월지·일지 자리 또는 "
            f"{_sv.INDIVIDUAL_TEN_GOD_MIN_COUNT}글자 이상)에는 못 미침"
        )
    return f"{term.target} 표면에 없음 → 해당 아님"


def _kin_note(sex: str | None, term: TenGodSlang) -> str:
    """성별에 따른 풀이 방향 — 속칭의 성별과 명식의 성별을 맞춰 본다."""
    group = term.group
    if term.sex is None:
        if sex is None:
            return "성별 미상 — 이 십성이 가리키는 사람은 성별로 갈려 말하지 않는다."
        return f"이 성별({_SEX_KO[sex]})에서 {group}이 가리키는 사람: {KIN_OF[(sex, group)]}."
    if sex is None:
        return (
            f"명식의 성별 미상 — 이 말은 {_SEX_KO[term.sex]} 명식에 쓰는 말이다. {group}이 "
            "가리키는 사람은 성별로 갈려 배우자·자녀 이야기로 풀지 않는다."
        )
    if sex == term.sex:
        return f"이 성별({_SEX_KO[sex]})에서 {group}이 가리키는 사람: {KIN_OF[(sex, group)]}."
    return (
        f"성별이 다름 — 이 말은 {_SEX_KO[term.sex]} 명식에 쓰는 말이다"
        f"({_SEX_KO[term.sex]}의 {group} = {KIN_OF[(term.sex, group)]}). "
        f"이 명식({_SEX_KO[sex]})에서 {group}이 가리키는 사람은 {KIN_OF[(sex, group)]}이고, "
        f"배우자 글자는 {SPOUSE_GROUP[sex]}이다."
    )


def slang_meaning(term: TenGodSlang) -> str:
    """속칭의 뜻 한 구절 — "여성 명식에서 관성이 표면에 없는 경우를 이르는 말"."""
    from .scene_bank import _iga  # 지역 import

    who = f"{_SEX_KO[term.sex]} 명식에서 " if term.sex else ""
    target = term.target
    return f"{who}{target}{_iga(target)} {_STATE_KO[term.state]} 경우를 이르는 말"


def slang_check_lines(
    result: ManseV2Result | None, terms: tuple[TenGodSlang, ...],
) -> list[str]:
    """속칭 확인 블록 — 머리말·쓰는 법·속칭마다 한 줄. 속칭이 없거나 원국이 없으면 빈 목록.

    Args:
        result: 대상 명식의 만세력 결과(질문이 가리킨 사람으로 이미 확정된 명식).
        terms: `find_slang` 이 찾은 속칭.
    """
    if not period_v2_config.TEN_GOD_SLANG_ENABLED or result is None or not terms:
        return []
    from . import scene_bank as _sb  # 지역 import

    facts = _sb.chart_facts(result)
    if facts is None:
        return []
    lines = [HEADER, USE_RULE]
    for term in terms:
        sex_ko = _SEX_KO.get(facts.sex or "", "성별 미상")
        lines.append(
            f"- '{term.surface}' = {slang_meaning(term)}. 이 명식({sex_ko}): "
            f"{_verdict(facts, term)}. {_kin_note(facts.sex, term)}"
        )
    return lines


__all__ = [
    "GROUP_OF_SHORT",
    "HEADER",
    "KIN_OF",
    "SLANG_ASIDE_TOPICS",
    "SPOUSE_GROUP",
    "USE_RULE",
    "TenGodSlang",
    "find_slang",
    "focus_atoms",
    "has_slang",
    "slang_check_lines",
    "slang_meaning",
]
