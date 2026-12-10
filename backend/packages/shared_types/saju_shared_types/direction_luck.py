"""방위 시점 보정 타입(2026-12-10 데굴님 승인) — 운에 이미 겹쳐 든 용·희신 오행의 방위.

용희기구한 방위(오행 보완 방향·택일 방위)는 원국 역할만 보면 어느 시점에 물어도 같다. 그런데
용·희신 오행이 그 시점 운의 천간·지지에 함께 들어와 있으면(용신 태과 — `luck_cycles` 의 판정)
그 오행은 이미 넘치게 들어온 상태라, 같은 오행의 방위를 더 보태라고 권하는 것은 운 판정과 어긋난다.
이 타입들은 그 판정 결과를 담는다. 서술·순서 전용이며 사건 점수·택일 등급·날짜·간지는 바꾸지 않는다.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

#: 운 층 — 대운·세운·월운·일운.
DirectionLuckLevel = Literal["daewoon", "year", "month", "day"]


class DirectionLuckLayer(BaseModel):
    """살펴본 운 층 하나(층 종류 + 간지)."""

    level: DirectionLuckLevel
    ganji: str  # '丙午'


class DirectionLuckHit(BaseModel):
    """용·희신 오행이 천간·지지에 겹쳐 든 운 층 하나(용신 태과 성립)."""

    level: DirectionLuckLevel
    ganji: str
    element: str  # 겹쳐 든 오행(한자)
    role: str  # 그 오행의 역할(용신/희신)


class DirectionLuckAdjust(BaseModel):
    """한 시점·한 범위(살펴본 층 묶음)의 방위 시점 보정 결과."""

    layers: list[DirectionLuckLayer] = Field(default_factory=list)
    hits: list[DirectionLuckHit] = Field(default_factory=list)

    @property
    def filled_elements(self) -> frozenset[str]:
        """이미 채워진 오행 묶음(겹쳐 든 층이 하나라도 있는 용·희신 오행)."""
        return frozenset(h.element for h in self.hits)

    def hits_for(self, element: str) -> list[DirectionLuckHit]:
        """그 오행이 겹쳐 든 층 목록(살펴본 순서)."""
        return [h for h in self.hits if h.element == element]
