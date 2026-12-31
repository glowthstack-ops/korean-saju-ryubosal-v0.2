"""원국 천간의 뿌리 — 연간·월간·시간이 지지 지장간에 같은 오행을 두는지(2026-12-31).

배경(doc/v2_2/EXTERNAL_TEXT_GAP_STUDY_NOTES_79_83_20261231.md): 엔진은 통근을 판정 안에서 쓴다 —
일간 통근(`strength/rooting.py`), 용신 작동성(`no_root`), 종격 판정(투간 비겁 무근 = 조력 아님),
대운 천간(`weak_manifestation`). 그런데 **원국 천간마다 뿌리가 있는지**는 LLM 입력에 실리지 않아,
뿌리 없는 천간의 십성도 뿌리 있는 것과 같은 무게로 서술됐다. 이 모듈은 그 사실을 명식 머리말에
싣는 서술층이다.

기준은 일간 통근과 같다 — 네 지지의 지장간 전체에서 **같은 오행**을 찾고, 본기 뿌리를 깊은 뿌리로,
중기·여기 뿌리를 얕은 뿌리로 적는다(子平眞詮 「論十干得時不旺失時不弱」: 록·왕 = 무거운 뿌리,
묘고·여기 = 가벼운 뿌리, "干多不如根重"). 뿌리가 놓인 지지가 원국 안에서 충을 받거나 공망이면 그
사실을 함께 적는다(일간 통근의 신뢰도 감산과 같은 조건 — 0 으로 지우지 않는다).

점수·용신·격국·사건 후보에는 쓰지 않는다. 일간의 뿌리는 강약 판정이 이미 담고 있어 여기서 다루지
않는다.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from saju_shared_types.constants import BRANCH_CLASHES, STEM_ELEMENT, hidden_stems_for
from saju_shared_types.enums import Branch, Stem

#: 기둥 순서(연 → 시).
_POSITIONS: tuple[str, ...] = ("year", "month", "day", "hour")
#: 뿌리를 따지는 천간 자리 — 일간은 강약 판정이 맡는다.
_STEM_POSITIONS: tuple[str, ...] = ("year", "month", "hour")
_STEM_KO: dict[str, str] = {"year": "연간", "month": "월간", "hour": "시간"}
_BRANCH_KO: dict[str, str] = {"year": "연지", "month": "월지", "day": "일지", "hour": "시지"}
_DEPTH_KO: dict[str, str] = {"main": "본기", "middle": "중기", "residual": "여기"}
_DEPTH_RANK: dict[str, int] = {"main": 0, "middle": 1, "residual": 2}
#: 한 천간에 적는 뿌리 자리의 최대 수.
_MAX_SITES_SHOWN = 2

STEM_ROOT_LINE_PREFIX = "천간의 뿌리(엔진 판정): "
STEM_ROOT_RULE = (
    "[천간의 뿌리 읽는 법] 뿌리는 그 천간과 같은 오행이 지지 지장간에 있다는 뜻이다(본기 = "
    "깊은 뿌리, 중기·여기 = 얕은 뿌리). 뿌리가 깊은 천간의 십성은 실제로 쓰이는 힘이 있고, "
    "얕으면 그 힘이 약하다. '뿌리 없음'인 천간의 십성은 겉으로 드러나 있어도 받쳐 주는 힘이 "
    "약해 모습·명분에 머물기 쉽다 — 가능성으로 말하고 '없다·쓰지 못한다'로 단정하지 말 것. "
    "충을 받거나 공망인 뿌리는 흔들리며 쓰이지만 뿌리 없는 것보다는 힘이 있다. 이 줄은 힘이 "
    "실리는 정도만 알려 준다 — 좋고 나쁨은 용신·기신 역할이 정하고, 운에서 뿌리가 생기는 "
    "시기는 이 줄로 정하지 말 것."
)
#: 시주 미상 명식에만 덧붙인다 — 모르는 시지에 뿌리가 있을 수 있다.
STEM_ROOT_UNKNOWN_HOUR_RULE = (
    " '뿌리 미확정'은 시주를 몰라 판정하지 못한 것이다 — 뿌리가 없다고 말하지 말 것."
)


@dataclass(frozen=True)
class RootSite:
    """천간 하나가 뿌리를 둔 지지 한 곳.

    Attributes:
        position: 지지 자리('year'·'month'·'day'·'hour').
        branch: 지지 글자.
        depth: 뿌리가 된 지장간의 위계('main'·'middle'·'residual').
        clashed: 그 지지가 원국 안에서 충을 받는가.
        void: 그 지지가 공망인가.
    """

    position: str
    branch: str
    depth: str
    clashed: bool
    void: bool

    @property
    def text(self) -> str:
        """'시지 巳 본기(충 받음·공망)' 꼴."""
        marks = [m for m, on in (("충 받음", self.clashed), ("공망", self.void)) if on]
        tail = f"({'·'.join(marks)})" if marks else ""
        return f"{_BRANCH_KO[self.position]} {self.branch} {_DEPTH_KO[self.depth]}{tail}"


@dataclass(frozen=True)
class StemRoot:
    """원국 천간 하나의 뿌리 판정.

    Attributes:
        position: 천간 자리('year'·'month'·'hour').
        stem: 천간 글자.
        ten_god: 그 천간의 십성(일간 기준).
        sites: 뿌리가 놓인 지지들(깊은 뿌리 먼저, 같은 깊이는 연 → 시 순).
        hour_unknown: 시주를 몰라 뿌리 없음을 확정하지 못하는가.
    """

    position: str
    stem: str
    ten_god: str
    sites: tuple[RootSite, ...]
    hour_unknown: bool = False

    @property
    def grade(self) -> str:
        """'deep'(본기 뿌리 있음)·'shallow'(중기·여기뿐)·'none'·'undetermined'(시주 미상)."""
        if any(s.depth == "main" for s in self.sites):
            return "deep"
        if self.sites:
            return "shallow"
        return "undetermined" if self.hour_unknown else "none"

    @property
    def text(self) -> str:
        """'월간 丁(편인) 뿌리 깊음 — 시지 巳 본기(충 받음·공망)' 꼴."""
        head = f"{_STEM_KO[self.position]} {self.stem}({self.ten_god})"
        grade = self.grade
        if grade == "none":
            return f"{head} 뿌리 없음"
        if grade == "undetermined":
            return f"{head} 뿌리 미확정(세 기둥에는 없음 — 시주 미상)"
        label = "뿌리 깊음" if grade == "deep" else "뿌리 얕음"
        # 가장 깊은 위계의 자리만 적는다(본기 뿌리가 있으면 중기·여기 뿌리는 줄에서 뺀다) — 줄이
        # 길어져 깊은 뿌리가 묻히지 않게. 같은 위계가 여럿이면 둘까지 적고 나머지는 수만 적는다.
        best = _DEPTH_RANK[self.sites[0].depth]
        top = [s for s in self.sites if _DEPTH_RANK[s.depth] == best]
        shown = " · ".join(s.text for s in top[:_MAX_SITES_SHOWN])
        more = f" 외 {len(top) - _MAX_SITES_SHOWN}곳" if len(top) > _MAX_SITES_SHOWN else ""
        return f"{head} {label} — {shown}{more}"


def _clashed_branches(branches: list[str]) -> set[str]:
    """원국 안에서 육충에 걸린 지지 글자(일간 통근의 신뢰도 감산과 같은 조건)."""
    out: set[str] = set()
    for i, a in enumerate(branches):
        for b in branches[i + 1:]:
            if frozenset({Branch(a), Branch(b)}) in BRANCH_CLASHES:
                out.update({a, b})
    return out


def natal_stem_roots(pillars: Any) -> list[StemRoot]:
    """원국 연간·월간·시간의 뿌리 판정.

    Args:
        pillars: 네 기둥(`FourPillarsResult` 꼴 — `year`·`month`·`day`·`hour` 에 `stem`·`branch`·
            `stem_ten_god`, 그리고 `gongmang_branches`). 시주가 없으면 세 기둥으로 판정한다.

    Returns:
        연간 → 월간 → 시간 순의 판정 목록. 기둥이 없으면 빈 목록.
    """
    if pillars is None:
        return []
    present = [(pos, getattr(pillars, pos, None)) for pos in _POSITIONS]
    branches = [(pos, str(p.branch)) for pos, p in present if p is not None]
    if not branches:
        return []
    hour_unknown = getattr(pillars, "hour", None) is None
    void = {str(b) for b in (getattr(pillars, "gongmang_branches", None) or [])}
    clashed = _clashed_branches([b for _pos, b in branches])
    out: list[StemRoot] = []
    for pos in _STEM_POSITIONS:
        pillar = getattr(pillars, pos, None)
        if pillar is None:
            continue
        element = STEM_ELEMENT[Stem(str(pillar.stem))]
        sites: list[RootSite] = []
        for bpos, branch in branches:
            # 한 지지 안에 같은 오행 지장간이 둘이면(예: 午의 丙·丁) 위계가 높은 쪽 하나만 적는다.
            depths = [
                str(getattr(htype, "value", htype))
                for hstem, htype, _w in hidden_stems_for(Branch(branch))
                if STEM_ELEMENT[hstem] is element
            ]
            if not depths:
                continue
            sites.append(RootSite(
                position=bpos, branch=branch, depth=min(depths, key=_DEPTH_RANK.__getitem__),
                clashed=branch in clashed, void=branch in void,
            ))
        sites.sort(key=lambda s: (_DEPTH_RANK[s.depth], _POSITIONS.index(s.position)))
        out.append(StemRoot(
            position=pos, stem=str(pillar.stem), ten_god=str(pillar.stem_ten_god),
            sites=tuple(sites), hour_unknown=hour_unknown,
        ))
    return out


def stem_root_lines(pillars: Any) -> list[str]:
    """명식 머리말에 싣는 줄 — 판정 한 줄 + 읽는 법 한 줄.

    Args:
        pillars: 네 기둥(`natal_stem_roots` 와 같은 꼴).

    Returns:
        두 줄. 판정할 천간이 없으면 빈 목록.
    """
    roots = natal_stem_roots(pillars)
    if not roots:
        return []
    rule = STEM_ROOT_RULE
    if any(r.grade == "undetermined" for r in roots):
        rule += STEM_ROOT_UNKNOWN_HOUR_RULE
    return [STEM_ROOT_LINE_PREFIX + " / ".join(r.text for r in roots), rule]


__all__ = [
    "STEM_ROOT_LINE_PREFIX", "STEM_ROOT_RULE", "STEM_ROOT_UNKNOWN_HOUR_RULE",
    "RootSite", "StemRoot", "natal_stem_roots", "stem_root_lines",
]
