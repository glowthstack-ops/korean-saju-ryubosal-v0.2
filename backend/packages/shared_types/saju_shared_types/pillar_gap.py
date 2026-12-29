"""기둥 사이의 거리 — 붙음·한 칸 건넘·멀리(공용 기준, 2026-12-29).

배경(doc/v2_2/ADJACENCY_AUDIT_2026-12-29.md): '붙어 있다'의 정의가 코드 11곳에 흩어져 있었고 원국
관계 결과에는 거리 정보가 없었다. 이 모듈이 그 기준을 한곳에 둔다.

- **붙음(adjacent)**: 연–월·월–일·일–시(기둥 차 1).
- **한 칸 건넘(skip, 隔位)**: 연–일·월–시(기둥 차 2).
- **멀리(far, 遙隔)**: 연–시(기둥 차 3).

천간의 월간–시간은 사이에 일간만 있어 막는 글자가 없는 자리다(子平眞詮 論生克先後分吉凶의
"无所隔"). 그래서 관계 표기(`relation_gap`)에서는 붙은 것으로 본다. 판정 코드가 쓰는 순수한 기둥
차는 `pillar_gap` 이 그대로 준다 — 이 모듈은 거리만 알려 주며 어떤 판정도 바꾸지 않는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

#: 기둥 순서(연 → 월 → 일 → 시).
PILLAR_ORDER: tuple[str, ...] = ("year", "month", "day", "hour")

GapKind = Literal["adjacent", "skip", "far"]

_KIND_BY_GAP: dict[int, GapKind] = {1: "adjacent", 2: "skip", 3: "far"}
#: 떨어진 관계의 표기 — 붙은 관계는 표기하지 않는다.
GAP_LABEL_KO: dict[str, str] = {"skip": "한 칸 건넘", "far": "멀리 떨어짐"}


def pillar_gap(a: str, b: str) -> int | None:
    """두 기둥의 차(0~3). 기둥 이름이 아니면 None.

    Args:
        a: 기둥 이름('year'·'month'·'day'·'hour').
        b: 기둥 이름.

    Returns:
        기둥 차. 같은 기둥이면 0.
    """
    if a not in PILLAR_ORDER or b not in PILLAR_ORDER:
        return None
    return abs(PILLAR_ORDER.index(a) - PILLAR_ORDER.index(b))


def is_adjacent(a: str, b: str) -> bool:
    """두 기둥이 붙어 있는가(연–월·월–일·일–시). 같은 기둥·모르는 이름은 거짓."""
    return pillar_gap(a, b) == 1


def gap_kind(a: str, b: str) -> GapKind | None:
    """두 기둥의 거리 등급. 같은 기둥이거나 기둥 이름이 아니면 None."""
    gap = pillar_gap(a, b)
    return _KIND_BY_GAP.get(gap) if gap else None


def relation_gap(scope: str, positions: Sequence[str]) -> GapKind | None:
    """두 자리 관계(합·충·형·파·해·반합)의 거리 등급 — 표기 전용.

    천간(`scope='stem'`)의 월간–시간은 사이에 일간만 있어 붙은 것으로 본다. 세 자리 관계(삼합·
    방합), 같은 기둥의 관계(간여지동), 지장간 관계는 등급을 매기지 않는다.

    Args:
        scope: 관계의 층('stem'·'branch').
        positions: 관계에 든 기둥 이름.

    Returns:
        'adjacent'·'skip'·'far'. 등급을 매기지 않는 관계는 None.
    """
    if scope not in ("stem", "branch") or len(positions) != 2:
        return None
    a, b = positions
    kind = gap_kind(a, b)
    if kind == "skip" and scope == "stem" and {a, b} == {"month", "hour"}:
        return "adjacent"
    return kind


def gap_label_ko(kind: str | None) -> str:
    """떨어진 관계의 한글 표기('한 칸 건넘'·'멀리 떨어짐'). 붙은 관계·등급 없음은 빈 문자열."""
    return GAP_LABEL_KO.get(kind or "", "")


__all__ = [
    "GAP_LABEL_KO", "PILLAR_ORDER", "GapKind", "gap_kind", "gap_label_ko", "is_adjacent",
    "pillar_gap", "relation_gap",
]
