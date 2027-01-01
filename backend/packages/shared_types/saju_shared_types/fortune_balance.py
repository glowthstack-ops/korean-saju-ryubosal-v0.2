"""운 시점의 균형·역할 기록 타입 — 지위(원국)와 역할(운에서의 기능)을 나눠 담는다.

`saju_engines.fortune_balance_shadow` 의 입출력이다. 기록(로그) 전용이며 점수·서술·LLM 입력에
쓰지 않는다(2027-01-01 데굴님 승인). 규격: doc/v2_2/FORTUNE_BALANCE_SHADOW.md.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

#: 층 이름 — 원국과 운 세 층(일운은 범위 밖).
BalanceLayer = Literal["natal", "daewoon", "year", "month"]
#: 오행 하나의 그 시점 상태(원국 과다·결핍 기준과 같은 경계).
ElementState = Literal["deficient", "adequate", "excess"]
#: 그 시점에 오행이 하는 일. 넘친 오행이 있을 때는 그 오행과의 생극 관계로 정한다
#: (excess=넘친 오행 자신·feed=그것을 생함·control=극함·drain=그것이 생함·struck=그것이 극함).
#: 넘친 오행이 없으면 운으로 들어온 오행만 지위로 가른다(supply=모자란 용·희신 보충·
#: maintain=모자라지 않은 용·희신·aggravate=기·구신). 그 밖은 none.
LuckFunction = Literal[
    "excess", "feed", "control", "drain", "struck", "supply", "maintain", "aggravate", "none",
]
#: 일간 쪽 세력(비겁 + 인성)의 그 시점 상태. 원국의 신강약 라벨을 바꾸는 값이 아니다.
#: 약한 명식: weaker·same·supported·over_supported / 강한 명식: stronger·same·relieved·
#: over_relieved / 중화 명식: up·same·down.
SelfSideState = Literal[
    "weaker", "same", "supported", "over_supported",
    "stronger", "relieved", "over_relieved", "up", "down",
]


class LayerBalance(BaseModel):
    """한 층까지 누적한 오행 세력."""

    layer: BalanceLayer
    ganji: str = ""  # 원국 층은 빈 문자열
    elements: dict[str, float] = Field(default_factory=dict)  # 오행(한자) → %
    self_side: float = 0.0  # 일간 쪽 세력(비겁 + 인성, %)


class ElementRole(BaseModel):
    """오행 하나의 지위와 그 시점 역할."""

    element: str
    status: str = ""  # 원국 지위 — 용신·희신·기신·구신·한신(운으로 바뀌지 않는다)
    share: float = 0.0  # 마지막 층의 세력(%)
    delta: float = 0.0  # 원국 대비 변화(%p)
    state: ElementState = "adequate"
    arrives_in: list[BalanceLayer] = Field(default_factory=list)  # 이 오행 글자가 든 운 층
    function: LuckFunction = "none"


class FortuneBalanceRecord(BaseModel):
    """한 달의 균형·역할 기록 1건(무게 묶음 하나 기준)."""

    period: str  # 절기월 라벨 'YYYY-MM'
    month_ganji: str
    year: int  # 그 달이 속한 세운 연도
    year_ganji: str
    daewoon_ganji: str = ""
    weight_set: str
    natal_band: str = ""
    layers: list[LayerBalance] = Field(default_factory=list)
    self_side_state: SelfSideState = "same"
    #: 과다 판정 세 가지를 나란히 둔다 — 어느 것이 실제와 맞는지는 기록을 쌓아 본 뒤 정한다.
    excess_abs: list[str] = Field(default_factory=list)  # 용·희신 오행 가운데 과다 기준 초과
    rank_in_year: int | None = None  # 그 해 열두 달 중 용·희신 최고 세력의 순위(1 = 가장 높음)
    overflow_rule: str | None = None  # 지금 태과 규칙(천간·지지 같은 용·희신 오행)에 걸린 오행
    over_element: str | None = None  # 역할을 가른 기준 오행(excess_abs → overflow_rule 순)
    roles: list[ElementRole] = Field(default_factory=list)

    def compact(self) -> str:
        """로그 한 줄 — 층별 일간 쪽 세력, 세 판정, 오행별 역할."""
        side = ">".join(f"{b.self_side:.1f}" for b in self.layers)
        fn = ",".join(f"{r.element}:{r.function}" for r in self.roles if r.function != "none")
        return (
            f"period={self.period} {self.month_ganji} w={self.weight_set} band={self.natal_band} "
            f"self={side}({self.self_side_state}) abs={self.excess_abs} "
            f"rank={self.rank_in_year} rule={self.overflow_rule} over={self.over_element} fn=[{fn}]"
        )
