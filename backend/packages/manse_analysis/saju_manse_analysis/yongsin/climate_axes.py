"""한난(寒暖)·조습(燥濕) 두 축의 계산식 — 원국 판정과 시점 기록이 같은 식을 쓴다.

원국의 축 판정(`candidates._climate_axes`, 2026-07-13 감수 확정)에서 식과 경계만 떼어 낸 것이다.
값은 그대로다. 시점 기록(`saju_engines.fortune_balance_shadow.period_climate`)이 운 글자를 더한
세력에 같은 식을 적용할 수 있도록 공개했다(2027-01-01 데굴님 "만드는 쪽으로 진행").

  한난 = (火 세력 + 더운 지지 가산) − (水 세력 + 찬 지지 가산)
  조습 = (火 세력 + 조토 未·戌 가산) − (水 세력 + 습토 丑·辰 가산)

|값| ≥ 40 이면 심한 쪽(`severe_*`), ≥ 20 이면 축 성립, 그 아래는 `neutral` 이다.
"""

from __future__ import annotations

from collections.abc import Iterable

from saju_shared_types.enums import Branch

#: 축 성립 경계와 심한 쪽 경계(세력 % 단위).
CLIMATE_MILD: float = 20.0
CLIMATE_SEVERE: float = 40.0
#: 더운 지지·찬 지지(한난 축 가산 대상) — 여름·겨울 월지와 같은 묶음이다.
HOT_BRANCHES: frozenset[Branch] = frozenset({Branch.SA, Branch.O, Branch.MI})
COLD_BRANCHES: frozenset[Branch] = frozenset({Branch.HAE, Branch.JA, Branch.CHUK})
#: 조토·습토(조습 축 가산 대상).
DRY_SOIL: frozenset[Branch] = frozenset({Branch.MI, Branch.SUL})
DAMP_SOIL: frozenset[Branch] = frozenset({Branch.CHUK, Branch.JIN})
#: 지지 하나의 가산(원국 지지 하나 기준).
TEMPERATURE_BRANCH_UNIT: float = 5.0
MOISTURE_SOIL_UNIT: float = 10.0


def climate_axis_values(
    fire: float, water: float, branches: Iterable[tuple[Branch, float]],
) -> tuple[float, float]:
    """한난·조습 두 축의 값.

    Args:
        fire: 火 세력(%).
        water: 水 세력(%).
        branches: (지지, 무게). 원국 지지는 무게 1.0, 운 지지는 호출부가 정한 무게.

    Returns:
        (한난 값, 조습 값). 양수는 덥고 마른 쪽, 음수는 차고 습한 쪽이다.
    """
    hot = cold = dry = damp = 0.0
    for branch, weight in branches:
        if branch in HOT_BRANCHES:
            hot += weight
        if branch in COLD_BRANCHES:
            cold += weight
        if branch in DRY_SOIL:
            dry += weight
        if branch in DAMP_SOIL:
            damp += weight
    temperature = (fire + TEMPERATURE_BRANCH_UNIT * hot) - (water + TEMPERATURE_BRANCH_UNIT * cold)
    moisture = (fire + MOISTURE_SOIL_UNIT * dry) - (water + MOISTURE_SOIL_UNIT * damp)
    return temperature, moisture


def climate_axis_label(value: float, positive: str, negative: str) -> str:
    """축 값의 라벨 — `severe_<쪽>` · `<쪽>` · `neutral`.

    Args:
        value: 축 값.
        positive: 양수 쪽 이름(한난 축은 'heat', 조습 축은 'dry').
        negative: 음수 쪽 이름(한난 축은 'cold', 조습 축은 'damp').
    """
    if value >= CLIMATE_SEVERE:
        return f"severe_{positive}"
    if value >= CLIMATE_MILD:
        return positive
    if value <= -CLIMATE_SEVERE:
        return f"severe_{negative}"
    if value <= -CLIMATE_MILD:
        return negative
    return "neutral"


__all__ = [
    "CLIMATE_MILD",
    "CLIMATE_SEVERE",
    "COLD_BRANCHES",
    "DAMP_SOIL",
    "DRY_SOIL",
    "HOT_BRANCHES",
    "MOISTURE_SOIL_UNIT",
    "TEMPERATURE_BRANCH_UNIT",
    "climate_axis_label",
    "climate_axis_values",
]
