"""위 층 운과 아래 층 운 사이의 천간 극(戰) — 서술 블록(2026-12-29).

데굴님 "2번의 보류 2건도 바로 진행해야 할 것 같은데?" · "실사례보다는 명리 서적 등의 정보 정리가
필요하지 않아?" — 근거와 한계는 doc/v2_2/LUCK_LAYER_LITERATURE_20261229.md §2·§3-2.

滴天髓 「歲運」 "戰沖視其孰降 和好視其孰切" 의 戰은 대운과 세운의 천간이 서로 극하는 것이다.
任鐵樵 주는 그 득실을 일간이 어느 쪽을 기뻐하느냐로 가린다("岁克运，日主喜庚则凶，喜丙则吉").
대운의 기신 천간을 그 해 세운 천간이 제압하면 흉이 없고("则无凶矣"), 千里命稿는 반대 방향(대운이
세운을 누름)도 같은 틀로 적는다("流年恶，运若克挫之，则恶力减轻").

기존 엔진은 운끼리의 합(묶임의 득실)과 충(성립 사실)은 싣지만 천간 극과 극의 득실 방향은 싣지
않았다. 오행이 서로 극하는 천간 20쌍 가운데 천간합 5쌍(甲己·乙庚·丙辛·丁壬·戊癸)은 같은 글의
和(합)에 해당해 운끼리의 합 블록이 맡으므로 여기서는 뺀다 — 남는 15쌍(충 4쌍 포함)이 대상이다.
이 모듈은 그 관계를 층별로 판정해 **극을 받는 글자의 역할**로
방향 문장을 붙인다. 월운과 세운·대운 사이도 같은 틀로 본다(千里命稿 「月建篇」).

서술 전용이다 — 점수·사건 선별·운 품질 판정에 관여하지 않는다. 문헌이 주는 것은 방향이고 크기가
아니며, 방향조차 학파가 갈린다(三命通會 계열은 '歲剋運 吉·運剋歲 凶'의 서열로 본다). 이 엔진의
판정 우선순위(길흉 = 용신·기신)에 맞는 희기 쪽을 따랐다. 原注가 함께 보라고 한 원국의 제압·설기·
통관 글자는 반영하지 않으므로 방향 문장은 가능성형으로만 적는다.

앉은 지지의 뿌리(2027-01-01, 데굴님 "그래 제안대로 진행해"): 原注가 함께 보라고 한 것 가운데 '각
천간이 앉은 지지의 강약'은 한 가지만 반영한다 — 극을 받는 천간이 제 기둥의 지지에 뿌리를 두면
(지지 본기가 같은 오행. 丙午·庚申·壬子 등) '눌려서 덜 드러난다·덜 실린다'는 방향 문장을 붙이지 않고,
뿌리가 있어 쉽게 눌리지 않는다는 사실만 적는다. 滴天髓 地支論 "旺者沖衰衰者拔，衰者沖旺旺神發"
(약한 글자가 왕한 글자를 치면 왕한 쪽이 움직인다)과 같은 방향이다. 다만 그 구절은 지지의 충을 말한
것이라, 천간의 극에 옮긴 것은 이 엔진의 해석이다 — 그래서 '격발한다'까지는 적지 않는다. 표본
1,000명식 10년치에서 방향 문장의 17.6%(부담 쪽 8.9%·도움 쪽 8.7%)가 여기에 든다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from saju_shared_types.constants import (
    BRANCH_CLASHES,
    CONTROLS,
    STEM_COMBINATIONS,
    STEM_ELEMENT,
    main_hidden_stem,
    ten_god,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.structure_patterns import DetectedPattern

from .luck_structure_tags import (
    ROLE_BLOCK_MAX_MONTHS,
    ROLE_BLOCK_MAX_YEARS,
    NatalStructureProfile,
    natal_structure_profile,
)
from .pattern_conditions import GROUP_OF

_FAVORABLE = frozenset({"용신", "희신"})
_UNFAVORABLE = frozenset({"기신", "구신"})
_WEAK_BANDS = frozenset({"신약", "태신약", "중화신약"})
#: 층 이름과, 그 층이 덮는 기간을 가리키는 말(아래 층 기준 문장에 쓴다).
_LAYER_KO: dict[str, str] = {"daewoon": "대운", "year": "세운", "month": "월운"}
_SPAN_KO: dict[str, str] = {"year": "그 해", "month": "그 달"}

LUCK_LAYER_STEM_CONTROL_HEADER = "[위 층 운과 아래 층 운 사이 — 천간의 극(엔진 판정, 서술 전용)]"
_INTRO = (
    " 대운과 세운, 세운과 월운의 천간이 서로 극하는 관계다. 극을 받는 글자가 이 명식에서 맡은 "
    "역할(용신·희신 = 도움, 기신·구신 = 부담)로 그 기간의 방향을 붙였다."
)
LUCK_LAYER_STEM_CONTROL_RULE = (
    "사용 규칙: ①방향 문장은 극을 받는 글자의 역할 하나로 붙인 것이다 — '~쪽일 수 있다'로만 말하고 "
    "그 해·그 달의 길흉 결론으로 쓰지 말 것. 결론은 용신·기신 판정과 사건 후보가 정한다. "
    "'쉽게 눌리지 않는다'고 적힌 줄은 극을 받는 글자가 제 지지에 뿌리를 둔 경우다 — 그 글자가 "
    "눌렸다거나 그 작용이 줄었다고 말하지 말 것. ②대운의 "
    "글자가 눌리는 것은 그 해·그 달에 한한 일이다 — 대운 자체가 바뀐 것처럼 말하지 말 것. ③여기 "
    "없는 극을 운 사이에서 지어내지 말 것. 합과 충은 다른 블록에 있다."
)


#: 한글 읽기에 받침이 없는 천간(무·기·계) — 역할 표기 없이 글자로 끝날 때 조사를 가른다.
_NO_FINAL_STEMS = frozenset({"戊", "己", "癸"})


def _particle(stem: str, role: str, with_final: str, without_final: str) -> str:
    """조사 — 역할 표기('…신)')로 끝나면 받침 있음, 글자로 끝나면 그 천간의 읽기를 따른다."""
    if role or stem not in _NO_FINAL_STEMS:
        return with_final
    return without_final


@dataclass(frozen=True)
class LayerStemControl:
    """위 층 운 천간과 아래 층 운 천간 사이의 극 한 건.

    Attributes:
        upper_layer: 위 층('daewoon' | 'year'). lower_layer: 아래 층('year' | 'month').
        upper_stem: 위 층 천간. lower_stem: 아래 층 천간.
        upper_role: 위 층 천간의 역할(용신·희신·한신·기신·구신, 없으면 빈 문자열).
        lower_role: 아래 층 천간의 역할.
        lower_controls_upper: 참이면 아래 층이 위 층을 극한다(세운이 대운을 극함 — 歲伐運).
        struck_root: 극을 받는 천간이 제 기둥에서 뿌리를 둔 지지(본기가 같은 오행).
            없으면 빈 문자열.
    """

    upper_layer: str
    lower_layer: str
    upper_stem: str
    lower_stem: str
    upper_role: str
    lower_role: str
    lower_controls_upper: bool
    struck_root: str = ""

    @property
    def struck_role(self) -> str:
        """극을 받는 글자의 역할."""
        return self.upper_role if self.lower_controls_upper else self.lower_role

    @property
    def struck_stem(self) -> str:
        """극을 받는 천간."""
        return self.upper_stem if self.lower_controls_upper else self.lower_stem

    def _rooted_sentence(self, fact: str) -> str:
        """극을 받는 글자가 제 지지에 뿌리를 둔 경우의 문장 — 방향을 붙이지 않는다."""
        kind = "부담" if self.struck_role in _UNFAVORABLE else "도움"
        stem = self.struck_stem
        return (
            f"{fact} — 다만 {stem}{_particle(stem, '', '은', '는')} 제 지지 {self.struck_root}에 "
            f"뿌리를 둔 글자라 이 극에 쉽게 눌리지 않는다(그 {kind}이 줄었다고 보지 않는다)."
        )

    @property
    def sentence(self) -> str:
        """관계 사실 + 극을 받는 글자의 역할에 따른 방향 문장(한신·역할 없음은 사실만).

        극을 받는 글자가 제 지지에 뿌리를 두면(`struck_root`) 방향 문장 대신 그 사실을 적는다.
        """
        up, low = _LAYER_KO[self.upper_layer], _LAYER_KO[self.lower_layer]
        span = _SPAN_KO[self.lower_layer]
        u = f"{up} 천간 {self.upper_stem}" + (f"({self.upper_role})" if self.upper_role else "")
        lo = f"{low} 천간 {self.lower_stem}" + (f"({self.lower_role})" if self.lower_role else "")
        directional = self.struck_role in _UNFAVORABLE or self.struck_role in _FAVORABLE
        if self.lower_controls_upper:
            fact = (
                f"{lo}{_particle(self.lower_stem, self.lower_role, '이', '가')} "
                f"{u}{_particle(self.upper_stem, self.upper_role, '을', '를')} 극한다"
            )
            if self.struck_root and directional:
                return self._rooted_sentence(fact)
            if self.upper_role in _UNFAVORABLE:
                return (
                    f"{fact} — {up}의 부담 글자가 눌려, {up}의 부담이 {span}에는 "
                    "덜 드러나는 쪽일 수 있다."
                )
            if self.upper_role in _FAVORABLE:
                return (
                    f"{fact} — {up}의 도움 글자가 눌려, {up}의 도움이 {span}에는 "
                    "덜 실리는 쪽일 수 있다."
                )
            return fact + "."
        fact = (
            f"{u}{_particle(self.upper_stem, self.upper_role, '이', '가')} "
            f"{lo}{_particle(self.lower_stem, self.lower_role, '을', '를')} 극한다"
        )
        if self.struck_root and directional:
            return self._rooted_sentence(fact)
        if self.lower_role in _UNFAVORABLE:
            return (
                f"{fact} — {span}에 든 부담 글자가 {up}에 눌려, {span}의 부담이 "
                "덜 드러나는 쪽일 수 있다."
            )
        if self.lower_role in _FAVORABLE:
            return (
                f"{fact} — {span}에 든 도움 글자가 {up}에 눌려, {span}의 도움이 "
                "덜 실리는 쪽일 수 있다."
            )
        return fact + "."


def _role(profile: NatalStructureProfile, stem: str) -> str:
    """천간 한 글자가 이 명식에서 맡은 역할 — '원국 구조 × 운' 블록과 같은 출처(십성군 역할)."""
    god = str(ten_god(Stem(profile.day_master), Stem(stem)))
    return str(profile.role_of(GROUP_OF[god]) or "")


def stem_control(
    profile: NatalStructureProfile,
    upper: tuple[str, str],
    lower: tuple[str, str],
) -> LayerStemControl | None:
    """두 층 운 천간 사이의 극.

    Args:
        profile: 원국 구조 프로필(역할 출처).
        upper: (층 이름, 간지) — 위 층. lower: (층 이름, 간지) — 아래 층.

    Returns:
        극이 있으면 그 관계, 없으면(같은 오행·생하는 사이·천간합 쌍) None.
    """
    (ul, ug), (ll, lg) = upper, lower
    if len(ug) != 2 or len(lg) != 2:
        return None
    if frozenset({Stem(ug[0]), Stem(lg[0])}) in STEM_COMBINATIONS:
        return None  # 합(和)은 운끼리의 합 블록이 맡는다.
    ue, le = STEM_ELEMENT[Stem(ug[0])], STEM_ELEMENT[Stem(lg[0])]
    if CONTROLS[le] == ue:
        down = True
    elif CONTROLS[ue] == le:
        down = False
    else:
        return None
    struck = ug if down else lg
    rooted = STEM_ELEMENT[Stem(struck[0])] == STEM_ELEMENT[main_hidden_stem(Branch(struck[1]))]
    return LayerStemControl(
        upper_layer=ul, lower_layer=ll, upper_stem=ug[0], lower_stem=lg[0],
        upper_role=_role(profile, ug[0]), lower_role=_role(profile, lg[0]),
        lower_controls_upper=down, struck_root=struck[1] if rooted else "",
    )


def _same_ganji_note(profile: NatalStructureProfile, daewoon: str, sewoon: str) -> str:
    """대운과 세운의 간지가 같은 해(歲運併臨)의 줄 — 같지 않으면 빈 문자열.

    무조건 흉으로 적지 않는다 — "獨羊刃七煞為凶，財官印綬亦吉"(三命通會), "灾祥更大"(命理約言).
    """
    if daewoon != sewoon:
        return ""
    stem_role = _role(profile, sewoon[0])
    return (
        f"대운과 세운의 간지가 같다({sewoon}) — 그 글자의 작용이 그 해에 겹쳐 커진다"
        + (f"(천간 {sewoon[0]} = {stem_role})" if stem_role else "")
        + ". 도움 글자면 도움이, 부담 글자면 부담이 커지는 쪽일 수 있다."
    )


def luck_layer_stem_control_lines(
    result: ManseV2Result,
    natal_patterns: Sequence[DetectedPattern],
    *,
    daewoon_by_year: dict[int, str],
    sewoon_by_year: dict[int, str],
    month_ganji: dict[str, str],
    labels: Sequence[str],
    max_years: int | None = None,
) -> list[str]:
    """기간 라벨이 가리키는 해·달마다 운 층 사이의 천간 극 줄을 싣는 블록.

    '원국 구조 × 운에서 온 글자' 블록과 같은 입력·같은 상한 규칙이다(세운 줄은 해 수가 상한을
    넘으면, 월운 줄은 달 수가 상한을 넘으면 그 층을 통째로 뺀다). 관계가 없는 해·달은 줄을 만들지
    않고, 실을 줄이 하나도 없으면 빈 목록이다.

    Args:
        result: 대상 명식.
        natal_patterns: 원국 감지 패턴 전체(역할 프로필용).
        daewoon_by_year: 연도 → 관할 대운 간지.
        sewoon_by_year: 연도 → 세운 간지.
        month_ganji: 절기월 라벨 → 월운 간지.
        labels: 기간 라벨('YYYY'·'YYYY-MM').
        max_years: 세운 줄 상한 덮어쓰기(None = `ROLE_BLOCK_MAX_YEARS`).

    Returns:
        머리말 + 줄 + 사용 규칙. 시주 미상·용신 미정이면 빈 목록(불완전 정보로 역할을 말하지
        않는다).
    """
    if result.pillars is None or result.pillars.hour is None:
        return []
    profile = natal_structure_profile(result, natal_patterns)
    if profile is None or not any(profile.group_role.values()):
        return []
    weak = profile.band in _WEAK_BANDS
    year_cap = ROLE_BLOCK_MAX_YEARS if max_years is None else max_years
    asked_months = {lb for lb in labels if len(lb) == 7}
    month_labels = (
        sorted(lb for lb in asked_months if lb in month_ganji)
        if len(asked_months) <= ROLE_BLOCK_MAX_MONTHS else []
    )
    month_year = {lb: int(lb[:4]) - (1 if lb[5:7] == "01" else 0) for lb in asked_months}
    years = sorted(
        {int(lb) for lb in labels if len(lb) == 4 and lb.isdigit()} | set(month_year.values())
    )
    body: list[str] = []
    if len(years) <= year_cap:
        for y in years:
            dw, sw = daewoon_by_year.get(y), sewoon_by_year.get(y)
            if not dw or not sw or len(dw) != 2 or len(sw) != 2:
                continue
            head = f"세운 {sw} {y}년 ↔ 대운 {dw}: "
            parts: list[str] = []
            rel = stem_control(profile, ("daewoon", dw), ("year", sw))
            if rel is not None:
                sentence = rel.sentence
                if frozenset({Branch(dw[1]), Branch(sw[1])}) in BRANCH_CLASHES:
                    sentence += (
                        f" 지지 {dw[1]}·{sw[1]}도 충이라 천간과 지지가 함께 부딪히는 해다 — "
                        "변동이 큰 쪽일 수 있다"
                        + ("(일간이 약한 명식이라 부담으로 기울기 쉽다)." if weak else ".")
                    )
                parts.append(sentence)
            same = _same_ganji_note(profile, dw, sw)
            if same:
                parts.append(same)
            if parts:
                body.append(head + " ".join(parts))
    for lb in month_labels:
        mg = month_ganji[lb]
        y = month_year[lb]
        for layer, ganji, tag in (
            ("year", sewoon_by_year.get(y), "세운"), ("daewoon", daewoon_by_year.get(y), "대운"),
        ):
            if not ganji:
                continue
            rel = stem_control(profile, (layer, ganji), ("month", mg))
            if rel is not None:
                body.append(f"월운 {lb} {mg} ↔ {tag} {ganji}: {rel.sentence}")
    if not body:
        return []
    return [LUCK_LAYER_STEM_CONTROL_HEADER + _INTRO, *body, LUCK_LAYER_STEM_CONTROL_RULE]


__all__ = [
    "LUCK_LAYER_STEM_CONTROL_HEADER", "LUCK_LAYER_STEM_CONTROL_RULE", "LayerStemControl",
    "luck_layer_stem_control_lines", "stem_control",
]
