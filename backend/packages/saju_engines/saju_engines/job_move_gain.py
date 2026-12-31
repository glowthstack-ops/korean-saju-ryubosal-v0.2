"""이직과 보수 — 자리를 옮기는 일이 조건 개선으로 이어지기 쉬운 구조·시기(서술 전용, 2026-12-31).

"이직할수록 연봉이 오르는 사주" 글 대조(doc/v2_2/EXTERNAL_TEXT_GAP_JOB_MOVE_PAY_20261231.md,
데굴님 "그래, 제안대로 진행해")에서 나온 층이다. 판정은 기존 엔진 값만 읽는다 — 용희기구한
역할(`event_scoring.favorability_map`), 대운표, 삼합·육충 상수, 강약 구간.

싣는 것은 두 가지다.

1. **월지·시지의 기·구신 글자를 운 지지가 충하는 시기.** 글은 "월지·시지가 기신이면 충하는 운에
   이직할수록 득"이라고 했으나 그대로 옮기지 않았다. 월지 또는 시지가 기·구신인 명식이 86.0%라
   원국 조건에 변별력이 없고, 滴天髓 地支論은 "旺者沖衰衰者拔，衰者沖旺旺神發"(약한 글자가 왕한
   글자를 충하면 왕한 쪽이 발동한다)이라 충의 결과를 왕쇠에 맡긴다. 그래서 충하는 운 글자가
   **용·희신일 때만** '짐이 되던 자리가 정리되는 쪽'으로 적고, 그 밖의 충은 '그 자리가 흔들리는
   시기'로만 적는다(운 지지가 용신이면서 원국 기신 글자를 충할 때 '기신 충거(정리)'로 보는
   `luck_cycles._branch_dynamics` 와 같은 방향이다).
2. **재성 삼합이 운으로 서는 시기.** 원국 두 글자 + 운 한 글자로 재성 삼합이 완성되는 대운·세운과,
   왕지를 낀 반합(완성 아님)을 구분해 적는다. 재성이 기·구신이거나 일간이 약하면 부담을 함께 적는다
   (재다신약). 2,000명식에서 대운 참여로 완성되는 명식 6.0%, 왕지 반합 9.4%.

불변식: 사건 점수·후보·선별·시기 판정을 바꾸지 않는다. 이직이 일어난다거나 연봉이 오른다는 확정
문장을 만들지 않는다(연봉이 실제로 올랐는지에 대한 기록이 없어 적중률을 잴 수 없다 — 그래서
서술 전용이다). 여기 없는 시기를 '옮기면 손해'로 뒤집는 문장도 만들지 않는다.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from saju_shared_types.constants import (
    BRANCH_CLASHES,
    BRANCH_ELEMENT,
    CONTROLS,
    STEM_ELEMENT,
    THREE_HARMONY,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result

from . import period_v2_config
from .event_scoring import favorability_map

#: 일터를 옮기는 일을 가리키는 말 — 지평 정책(`horizon.is_job_move_trait_question`)과 함께 쓴다.
JOB_MOVE_RE = re.compile(r"이직|전직|옮기|옮길|옮겨|회사를?\s*바꾸|직장을?\s*바꾸|오래\s*다니")
#: 보수를 가리키는 말.
_PAY_RE = re.compile(r"연봉|몸값|급여|월급|처우|임금")

#: 블록에 싣는 줄 수 상한(충 시기 · 재성 삼합 시기).
_MAX_CLASH_LINES = 4
_MAX_FRAME_LINES = 3

_USEFUL = ("용신", "희신")
_ADVERSE = ("기신", "구신")
#: 충을 보는 원국 자리와 그 자리의 뜻(궁위 표의 삶의 자리와 같은 뜻).
_SEATS: tuple[tuple[str, str], ...] = (
    ("month", "월지(직장·사회 자리)"),
    ("hour", "시지(내 손으로 세운 일의 자리)"),
)

JOB_MOVE_GAIN_HEADER = (
    "[이직과 보수 — 자리를 옮기는 일이 조건 개선으로 이어지기 쉬운 시기(엔진 판정, 서술 전용 — "
    "사건 점수·후보 불변)]"
)
JOB_MOVE_GAIN_RULE = (
    "[이직과 보수 읽는 법] ①위 줄은 '옮기는 일이 조건 개선으로 이어지기 쉬운가'의 재료다 — "
    "이직이 일어난다는 뜻이 아니며, 연봉이 오른다고 확정하지 말고 가능성으로 말할 것. ②월지는 "
    "원국에서 가장 힘센 자리라 충 한 번으로 치워지지 않는다 — '정리되는 쪽'은 방향이지 결과가 "
    "아니다. ③'그 자리가 흔들리는 시기'로 적힌 줄은 좋고 나쁨을 정하지 말 것. ④여기 없는 시기의 "
    "이직을 '손해'로 뒤집어 말하지 말 것. ⑤'삼합 완성'과 '반합'을 섞지 말 것 — 반합을 '국을 "
    "이룬다'고 쓰지 말 것. ⑥이동이 스스로 고른 것인지 떠밀린 것인지는 이 블록으로 정하지 말 것."
)


@dataclass(frozen=True)
class MoveClash:
    """운 지지가 월지·시지의 기·구신 글자를 충하는 시기 1건.

    Attributes:
        label: 시기 표기 — '壬辰 대운(2020–2030)' 또는 '2031년(辛亥)'.
        luck_branch: 충하는 운 지지. luck_role: 그 글자의 역할(용신·희신·기신·구신·한신).
        seat: 충 받는 자리의 표기 — '월지(직장·사회 자리)'. natal_branch: 그 자리의 글자.
        natal_role: 그 글자의 역할(기신 또는 구신).
    """

    label: str
    luck_branch: str
    luck_role: str
    seat: str
    natal_branch: str
    natal_role: str

    @property
    def clearing(self) -> bool:
        """충하는 운 글자가 용·희신인가 — 그럴 때만 '정리되는 쪽'으로 적는다."""
        return self.luck_role in _USEFUL

    @property
    def text(self) -> str:
        """한 줄 서술(가능성형)."""
        head = (
            f"{self.label}: 운 지지 {self.luck_branch}({self.luck_role})가 {self.seat} "
            f"{self.natal_branch}({self.natal_role})를 충"
        )
        if self.clearing:
            return (
                f"{head} — 짐이 되던 자리가 정리되는 쪽의 충이라, 이 시기에 자리를 옮기면 "
                "환경·조건이 나아지는 쪽으로 이어질 수 있다."
            )
        return (
            f"{head} — 그 자리가 흔들리는 시기. 충하는 글자가 도움이 되는 글자가 아니라 "
            "득실은 이 충만으로 정하지 말 것."
        )


@dataclass(frozen=True)
class WealthFrame:
    """재성 삼합·반합이 운으로 서는 시기 1건.

    Attributes:
        label: 시기 표기. luck_branch: 참여하는 운 지지. element: 재성 오행(한자).
        role: 재성 오행의 역할(없으면 빈 문자열). partners: 함께 서는 원국·대운 글자.
        full: 세 글자가 다 모인 삼합인가(False 면 왕지를 낀 반합). burdened: 재성이 기·구신이거나
        일간이 약해 부담을 함께 적어야 하는가.
    """

    label: str
    luck_branch: str
    element: str
    role: str
    partners: tuple[str, ...]
    full: bool
    burdened: bool

    @property
    def text(self) -> str:
        """한 줄 서술(가능성형)."""
        el = f"재성 {self.element}" + (f"({self.role})" if self.role else "")
        with_ = "·".join(self.partners)
        if self.full:
            body = (
                f"{self.label}: 운 지지 {self.luck_branch}가 {with_}와 {el} 삼합 완성 — 재성 "
                "세력이 커지는 시기라, 이직·협상이 보수 쪽 결과로 이어질 여지가 있다."
            )
        else:
            body = (
                f"{self.label}: 운 지지 {self.luck_branch}가 {with_}와 {el} 반합(삼합 완성 아님) "
                "— 재성 세력이 보태지는 정도다."
            )
        if self.burdened:
            body += (
                " 다만 이 명식에서는 재성이 커지면 일·책임·지출의 부담도 함께 커진다 — 감당할 "
                "수 있는 범위인지 함께 말할 것."
            )
        return body


def is_job_move_gain_question(question: str) -> bool:
    """이직·연봉 질문인가(문자열 표지만 본다 — 질문 분류 결과에 기대지 않는다).

    옮기는 일을 가리키는 말(이직·옮기다·오래 다니다)이나 보수를 가리키는 말(연봉·몸값·급여)이
    있으면 참이다.
    """
    return bool(JOB_MOVE_RE.search(question) or _PAY_RE.search(question))


def _year_branch(year: int) -> Branch:
    """그 해 세운 지지(입춘 뒤 기준) — 서기 4년이 甲子년."""
    return list(Branch)[(year - 4) % 12]


def _year_ganji(year: int) -> str:
    """그 해 세운 간지 두 글자."""
    return f"{list(Stem)[(year - 4) % 10].value}{_year_branch(year).value}"


def _role(fav: Mapping[str, str], branch: Branch) -> str:
    """지지 글자의 역할(본기 오행 기준) — 없으면 빈 문자열."""
    return fav.get(str(BRANCH_ELEMENT[branch].value), "")


def _luck_units(result: ManseV2Result, years: Sequence[int]) -> list[tuple[str, Branch, str]]:
    """질문 기간에 걸친 운 — (시기 표기, 운 지지, 'daewoon'|'year') 대운 먼저, 세운은 해 순서.

    대운은 `years` 의 어느 해라도 걸치면 싣는다(근사 교운일, 시작 포함·끝 제외 —
    `pattern_transit.daewoon_ganji_by_year` 와 같은 규칙).
    """
    out: list[tuple[str, Branch, str]] = []
    lc = result.luck_cycles
    ys = sorted(set(years))
    for d in lc.daewoon_table if lc is not None else []:
        lo, hi = d.approx_start_date.year, d.approx_end_date.year
        if any(lo <= y < hi for y in ys):
            out.append((f"{d.ganji} 대운({lo}–{hi})", Branch(d.branch), "daewoon"))
    for y in ys:
        out.append((f"{y}년({_year_ganji(y)})", _year_branch(y), "year"))
    return out


def move_clash_hits(
    result: ManseV2Result, years: Sequence[int], favorability: Mapping[str, str] | None = None,
) -> list[MoveClash]:
    """운 지지가 월지·시지의 기·구신 글자를 충하는 시기(대운 먼저, 세운은 해 순서).

    Args:
        result: 만세력 결과. years: 질문 기간의 연도들. favorability: 오행 → 역할(없으면 엔진 값).

    Returns:
        충 시기 목록. 역할이 미확정이거나 해당 자리가 기·구신이 아니면 빈 목록.
    """
    fav = favorability if favorability is not None else favorability_map(result)
    pil = result.pillars
    if not fav or pil is None:
        return []
    seats: list[tuple[str, Branch, str]] = []
    for pos, seat_ko in _SEATS:
        pillar = getattr(pil, pos, None)
        if pillar is None:
            continue
        nb = Branch(pillar.branch)
        if _role(fav, nb) in _ADVERSE:
            seats.append((seat_ko, nb, _role(fav, nb)))
    hits: list[MoveClash] = []
    for label, lb, _kind in _luck_units(result, years):
        for seat_ko, nb, n_role in seats:
            if frozenset({lb, nb}) in BRANCH_CLASHES:
                hits.append(MoveClash(
                    label=label, luck_branch=lb.value, luck_role=_role(fav, lb) or "역할 미상",
                    seat=seat_ko, natal_branch=nb.value, natal_role=n_role,
                ))
    return hits


def wealth_frame_hits(
    result: ManseV2Result, years: Sequence[int], favorability: Mapping[str, str] | None = None,
) -> list[WealthFrame]:
    """재성 삼합·반합이 운으로 서는 시기(대운 먼저, 세운은 해 순서).

    삼합 완성 = 원국 글자와 운 글자를 합쳐 세 글자가 다 모이고, 그 운 글자가 원국에 없던 글자일 때.
    세운은 그 해가 속한 대운 글자를 함께 센다(대운 + 세운으로 완성되는 해). 반합 = 세 글자가 다
    모이지 않았고, 운 글자가 원국에 없던 글자이며, 원국 글자와 합쳐 왕지를 낀 두 글자가 될 때.
    土 재성(木 일간)은 삼합국이 없어 빈 목록이다.

    Args:
        result: 만세력 결과. years: 질문 기간의 연도들. favorability: 오행 → 역할(없으면 엔진 값).
    """
    fav = favorability if favorability is not None else favorability_map(result)
    pil = result.pillars
    if pil is None:
        return []
    wealth_el = CONTROLS[STEM_ELEMENT[Stem(pil.day.stem)]]
    trine: frozenset[Branch] = frozenset()
    peak: Branch | None = None
    for members, element, royal in THREE_HARMONY:
        if element is wealth_el:
            trine, peak = members, royal
    if not trine or peak is None:
        return []
    natal = {
        Branch(getattr(pil, pos).branch)
        for pos in ("year", "month", "day", "hour") if getattr(pil, pos, None) is not None
    }
    role = fav.get(str(wealth_el.value), "")
    band = result.force_analysis.strength.band if result.force_analysis is not None else ""
    burdened = role in _ADVERSE or "약" in band
    lc = result.luck_cycles
    dw_by_year: dict[int, Branch] = {}
    for d in lc.daewoon_table if lc is not None else []:
        for y in range(d.approx_start_date.year, d.approx_end_date.year):
            dw_by_year.setdefault(y, Branch(d.branch))
    ys = sorted(set(years))
    hits: list[WealthFrame] = []
    for label, lb, kind in _luck_units(result, ys):
        if lb not in trine or lb in natal:
            continue
        base = set(natal & trine)
        if kind == "year":
            year = int(label[:4])
            upper = dw_by_year.get(year)
            if upper is not None and upper in trine:
                base.add(upper)
            if lb in base:
                continue  # 대운이 이미 채운 글자 — 그 해가 새로 보태는 것이 없다
        have = base | {lb}
        full = len(have) == 3
        if not full and not (len(have) == 2 and peak in have):
            continue
        hits.append(WealthFrame(
            label=label, luck_branch=lb.value, element=str(wealth_el.value), role=role,
            partners=tuple(b.value for b in Branch if b in base),
            full=full, burdened=burdened,
        ))
    return hits


def job_move_gain_lines(
    result: ManseV2Result, years: Sequence[int], favorability: Mapping[str, str] | None = None,
) -> list[str]:
    """[이직과 보수] 블록 — 실을 시기가 없으면 빈 목록(없다는 줄을 만들지 않는다).

    Args:
        result: 만세력 결과. years: 질문 기간의 연도들(대운은 이 해들에 걸친 것만).
        favorability: 오행 → 역할. 사용자가 확정한 용신이 있으면 호출부가 넘긴다.

    Returns:
        머리 줄 + 충 시기 줄(상한 4) + 재성 삼합 시기 줄(상한 3) + 읽는 법 한 줄.
    """
    if not period_v2_config.JOB_MOVE_GAIN_ENABLED or not years:
        return []
    clashes = move_clash_hits(result, years, favorability)
    # 정리되는 쪽의 충을 앞에 둔다(같은 종류 안에서는 대운 먼저·해 순서 그대로).
    clashes = sorted(clashes, key=lambda h: not h.clearing)[:_MAX_CLASH_LINES]
    frames = wealth_frame_hits(result, years, favorability)
    frames = sorted(frames, key=lambda h: not h.full)[:_MAX_FRAME_LINES]
    if not clashes and not frames:
        return []
    return [
        JOB_MOVE_GAIN_HEADER,
        *(f"- {h.text}" for h in clashes),
        *(f"- {h.text}" for h in frames),
        JOB_MOVE_GAIN_RULE,
    ]
