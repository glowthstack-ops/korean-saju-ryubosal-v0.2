"""운 시점의 균형·역할 기록 — 지위와 역할을 나눠 본다(기록 전용, 2027-01-01 데굴님 승인).

배경(데굴님): "용신·희신이 운에서 추가된다고 항상 길한 것은 아니다 … 지위와 역할을 분리해야
한다. 원국에서 용신이었던 오행이 운에서 과다해지면 기신이 오히려 유리한 역할을 수행할 수 있다."
"운으로 인해 해당 시점에 그 사람이 어떤 상태인지를 보는 것이지, 원국 자체의 신강약을 논하는
것이 아니다 — 신약이 보완되어 어떤 일을 할 수 있다, 신약 보완이 과해서 과도하게 진행할지 모른다."

세 값을 달마다 계산해 **로그에만** 남긴다.
  - 지위: 원국의 용신·희신·기신·구신·한신. 운으로 바뀌지 않는다.
  - 균형: 원국 → +대운 → +세운 → +월운으로 누적한 오행 세력과 일간 쪽 세력(비겁 + 인성).
    기존 운 적용 세력 모델(`pattern_transit.compute_adjusted_strength`)을 그대로 쓴다.
  - 역할: 넘친 오행이 있으면 그 오행과의 생극 관계로(키움·제어·빼 줌·다침), 없으면 운으로
    들어온 오행을 지위로(보충·유지·부담) 가른다.

정하지 않은 것 두 가지는 나란히 기록한다(어느 쪽이 실제와 맞는지는 기록을 쌓아 본 뒤 정한다).
  - 운 층의 무게: 본 무게인 균형 비중(원국 67 : 대운 15 : 세운 10 : 월운 6 — 2027-01-01 데굴님
    결정)과 종전 무게(층과 무관하게 같음). 서열(대운 ≥ 세운 > 월운)은 문헌의 자연어 서술과 같다 —
    doc/v2_2/LUCK_LAYER_LITERATURE_20261229.md §5.
  - 과다 판정: 절대 기준(원국 과다 기준과 같은 값)·상대 기준(그 해 열두 달 중 순위)·지금 태과
    규칙(`luck_cycles.yongsin_overflow_element`).

한난·조습(2027-01-01 데굴님 "만드는 쪽으로 진행"): 원국의 한난·조습 두 축 값에 운 글자가 만든
변화를 더해 그 달의 두 축을 함께 남긴다. 식과 경계는 원국 판정과 같다(`yongsin.climate_axes`).
변화는 운 적용 세력의 火·水 비율 차이와 운 지지의 가산(더운·찬 지지, 조토·습토)이며, 운 지지의
가산은 원국 지지 하나에 대한 그 층 기둥의 무게 비율로 줄인다(대운 0.90 · 세운 0.60 · 월운 0.36 —
세력 모델의 무게를 따른 설계값). 운 글자가 원국 글자와 합·충하면 그 원국 글자의 세력이 통째로
묶이거나 옮겨져 값이 층 무게와 무관하게 크게 움직이므로, 합화 세력과 원국이 잃은 단위를 같이 적는다.

하지 않는 것: 원국의 신강약 라벨·조후 판정을 바꾸지 않는다. 사건 점수·운 등급·서술·LLM 입력에
연결하지 않는다. 일운은 범위 밖이다(운 적용 세력 모델과 같다). 경계값은 기록용 임시값이다.
순수 함수: `(만세 결과, 기간 라벨과 월운 간지) -> 기록`.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import cast

from saju_manse_analysis.distribution.element_distribution import (
    DEFICIENT_PERCENT,
    EXCESSIVE_PERCENT,
)
from saju_manse_analysis.luck.luck_calendar import sewoon_year_of
from saju_manse_analysis.luck.luck_cycles import yongsin_overflow_element
from saju_manse_analysis.yongsin.candidates import natal_climate_axes
from saju_manse_analysis.yongsin.climate_axes import climate_axis_label, climate_axis_values
from saju_manse_analysis.yongsin.operational_role_config import (
    is_favorable_role,
    is_unfavorable_role,
)

from saju_manse_core.calendar.sexagenary_cycle import year_ganzi
from saju_shared_types.constants import BRANCH_ELEMENT, CONTROLS, GENERATES, STEM_ELEMENT
from saju_shared_types.enums import Branch, Element, Stem
from saju_shared_types.fortune_balance import (
    BalanceLayer,
    ClimateLayer,
    ElementRole,
    ElementState,
    FortuneBalanceRecord,
    LayerBalance,
    LuckFunction,
    PeriodClimate,
    SelfSideState,
)
from saju_shared_types.manse_result import ManseV2Result

from .event_scoring import favorability_map
from .pattern_transit import (
    LAYER_WEIGHT_SETS,
    LUCK_PILLAR_UNITS,
    AdjustedStrength,
    LuckGlyph,
    compute_adjusted_strength,
    daewoon_ganji_by_year,
)
from .simple_reading import month_ganji_of_year

#: 무게 묶음 — 이름 → 층별 배수. 세력 모델의 묶음을 그대로 쓴다(balance = 본 무게, equal = 종전).
#: 설정으로 본 무게를 바꿔도 기록은 늘 두 묶음을 나란히 남긴다.
WEIGHT_SETS: dict[str, dict[str, float]] = {
    "balance": dict(LAYER_WEIGHT_SETS["balance"]),
    "equal": dict(LAYER_WEIGHT_SETS["equal"]),
}
#: 일간 쪽 세력이 '그대로'인 범위(%p) — 구조 상태 판정의 세력 변화 기준과 같은 값.
SELF_SIDE_BAND = 5.0
#: 일간 쪽 세력의 균형점(%) — 이 선을 넘어 반대편으로 가면 '과함 후보'로 적는다.
SELF_SIDE_HALF = 50.0
#: 한 번에 기록하는 달의 상한(채팅 턴마다 부르므로 작게 둔다).
MAX_PERIODS = 3
#: 원국 기둥 하나의 단위(원국 합 100 ÷ 네 기둥) — 운 지지의 한난·조습 가산을 줄이는 기준.
NATAL_PILLAR_UNITS = 25.0

_WEAK_BANDS = frozenset({"태신약", "신약"})
_STRONG_BANDS = frozenset({"신강", "태신강"})
_ELEMENTS: tuple[str, ...] = tuple(str(e) for e in Element)
_LAYERS: tuple[BalanceLayer, ...] = ("daewoon", "year", "month")


def element_state(share: float) -> ElementState:
    """오행 세력(%)의 상태 — 원국 과다·결핍 기준과 같은 경계."""
    if share > EXCESSIVE_PERCENT:
        return "excess"
    if share < DEFICIENT_PERCENT:
        return "deficient"
    return "adequate"


def self_side_state(band: str, natal: float, now: float) -> SelfSideState:
    """일간 쪽 세력의 그 시점 상태 — 원국 밴드는 방향을 정하는 데만 쓴다(밴드를 바꾸지 않는다).

    Args:
        band: 원국 신강약 밴드.
        natal: 원국의 일간 쪽 세력(%).
        now: 그 시점(마지막 층)의 일간 쪽 세력(%).
    """
    delta = now - natal
    if band in _WEAK_BANDS:
        if natal <= SELF_SIDE_HALF < now:
            return "over_supported"
        if delta > SELF_SIDE_BAND:
            return "supported"
        return "weaker" if delta < -SELF_SIDE_BAND else "same"
    if band in _STRONG_BANDS:
        if natal >= SELF_SIDE_HALF > now:
            return "over_relieved"
        if delta < -SELF_SIDE_BAND:
            return "relieved"
        return "stronger" if delta > SELF_SIDE_BAND else "same"
    if delta > SELF_SIDE_BAND:
        return "up"
    return "down" if delta < -SELF_SIDE_BAND else "same"


def functions_for_excess(over: str) -> dict[str, LuckFunction]:
    """넘친 오행 기준의 오행별 역할 — 그 오행과의 생극 관계만으로 정한다.

    Args:
        over: 넘친 오행(한자).

    Returns:
        오행 → 역할. 넘친 오행 자신은 excess, 그것을 생하는 오행은 feed, 극하는 오행은 control,
        그것이 생하는 오행은 drain, 그것이 극하는 오행은 struck.
    """
    x = Element(over)
    feed = next(e for e in Element if GENERATES[e] == x)
    control = next(e for e in Element if CONTROLS[e] == x)
    return {
        str(x): "excess", str(feed): "feed", str(control): "control",
        str(GENERATES[x]): "drain", str(CONTROLS[x]): "struck",
    }


def _stack(daewoon: str, year_ganji: str, month_ganji: str) -> list[LuckGlyph]:
    out: list[LuckGlyph] = []
    if len(daewoon) == 2:
        out.append(LuckGlyph("daewoon", daewoon[0], daewoon[1]))
    out.append(LuckGlyph("year", year_ganji[0], year_ganji[1]))
    out.append(LuckGlyph("month", month_ganji[0], month_ganji[1]))
    return out


def _balance_of(s: AdjustedStrength, layer: BalanceLayer, ganji: str) -> LayerBalance:
    return LayerBalance(
        layer=layer, ganji=ganji,
        elements={e: round(float(s.elements.get(e, 0.0)), 1) for e in _ELEMENTS},
        self_side=round(float(s.groups.get("peer", 0.0)) + float(s.groups.get("resource", 0.0)), 1),
    )


def _balance(
    result: ManseV2Result, stack: Sequence[LuckGlyph], weights: Mapping[str, float],
    layer: BalanceLayer, ganji: str,
) -> LayerBalance:
    s = compute_adjusted_strength(result, stack, layer_weights=weights)
    return _balance_of(s, layer, ganji)


def _model_climate(
    s: AdjustedStrength, natal_branches: Sequence[str], stack: Sequence[LuckGlyph],
    weights: Mapping[str, float],
) -> tuple[float, float]:
    """운 적용 세력으로 본 한난·조습 값 — 층 사이의 차이를 내는 데만 쓴다."""
    total = sum(float(v) for v in s.elements.values()) or 1.0
    fire = float(s.elements.get(str(Element.FIRE), 0.0)) / total * 100
    water = float(s.elements.get(str(Element.WATER), 0.0)) / total * 100
    branches = [(Branch(b), 1.0) for b in natal_branches]
    ratio = LUCK_PILLAR_UNITS / NATAL_PILLAR_UNITS
    branches += [(Branch(g.branch), float(weights.get(g.layer, 1.0)) * ratio) for g in stack]
    return climate_axis_values(fire, water, branches)


def period_climate(
    result: ManseV2Result, stack: Sequence[LuckGlyph], strengths: Sequence[AdjustedStrength],
    weights: Mapping[str, float],
) -> PeriodClimate | None:
    """그 달의 한난·조습 두 축 — 원국의 축 값 + 운 글자가 만든 변화.

    Args:
        result: 본인 명식.
        stack: 운 글자(대운 → 세운 → 월운 순).
        strengths: 운 적용 세력 — 원국(운 없음)부터 `stack` 을 하나씩 더한 순서. 길이는
            `len(stack) + 1`.
        weights: 층별 배수(세력 계산에 쓴 것과 같은 묶음).

    Returns:
        층별 값과 라벨. 세력 분석이 없거나 `strengths` 길이가 맞지 않으면 None.
    """
    pillars, force = result.pillars, result.force_analysis
    if pillars is None or force is None or len(strengths) != len(stack) + 1:
        return None
    natal = natal_climate_axes(pillars, force)
    natal_branches = [
        p.branch for p in (pillars.year, pillars.month, pillars.day, pillars.hour) if p is not None
    ]
    base_t, base_m = _model_climate(strengths[0], natal_branches, [], weights)
    nat_t, nat_m = float(natal["temperature_value"]), float(natal["moisture_value"])
    layers = [ClimateLayer(layer="natal", ganji="", temperature=nat_t, moisture=nat_m)]
    for i, g in enumerate(stack):
        t, m = _model_climate(strengths[i + 1], natal_branches, stack[: i + 1], weights)
        layers.append(ClimateLayer(
            layer=cast(BalanceLayer, g.layer), ganji=f"{g.stem}{g.branch}",
            temperature=round(nat_t + t - base_t, 1), moisture=round(nat_m + m - base_m, 1),
        ))
    last = layers[-1]
    return PeriodClimate(
        layers=layers,
        natal_temperature_axis=str(natal["temperature_axis"]),
        natal_moisture_axis=str(natal["moisture_axis"]),
        temperature_axis=climate_axis_label(last.temperature, "heat", "cold"),
        moisture_axis=climate_axis_label(last.moisture, "dry", "damp"),
        natal_transformed=round(sum(strengths[0].transformed_groups.values()), 1),
        transformed=round(sum(strengths[-1].transformed_groups.values()), 1),
        natal_lost=round(sum(strengths[0].natal_lost.values()), 1),
        lost=round(sum(strengths[-1].natal_lost.values()), 1),
    )


def _useful_peak(balance: LayerBalance, useful: Sequence[str]) -> float:
    return max((balance.elements.get(e, 0.0) for e in useful), default=0.0)


def _arrivals(stack: Sequence[LuckGlyph]) -> dict[str, list[BalanceLayer]]:
    """오행 → 그 오행 글자(천간·지지 본 오행)가 든 운 층."""
    out: dict[str, list[BalanceLayer]] = {}
    for g in stack:
        layer = cast(BalanceLayer, g.layer)
        for el in (str(STEM_ELEMENT[Stem(g.stem)]), str(BRANCH_ELEMENT[Branch(g.branch)])):
            if layer not in out.setdefault(el, []):
                out[el].append(layer)
    return out


def fortune_balance_record(
    result: ManseV2Result, label: str, month_ganji: str, weight_set: str,
) -> FortuneBalanceRecord | None:
    """한 달의 균형·역할 기록 1건.

    Args:
        result: 본인 명식. 시주 미상이거나 용·희신이 정해지지 않았으면 기록하지 않는다.
        label: 절기월 라벨('YYYY-MM').
        month_ganji: 그 달의 월운 간지.
        weight_set: `WEIGHT_SETS` 의 이름.

    Returns:
        기록. 계산할 수 없는 입력(연 라벨·빈 간지·시주 미상·역할 미정)이면 None.
    """
    pillars, force = result.pillars, result.force_analysis
    if pillars is None or pillars.hour is None or force is None:
        return None
    fav = favorability_map(result)
    year = sewoon_year_of(label)
    if not fav or year is None or len(label) != 7 or len(month_ganji) != 2:
        return None
    weights = WEIGHT_SETS[weight_set]
    ys, yb = year_ganzi(year)
    year_ganji = f"{ys}{yb}"
    daewoon = daewoon_ganji_by_year(result).get(year, "")
    stack = _stack(daewoon, year_ganji, month_ganji)
    strengths = [
        compute_adjusted_strength(result, stack[:i], layer_weights=weights)
        for i in range(len(stack) + 1)
    ]
    layers = [_balance_of(strengths[0], "natal", "")]
    for i, g in enumerate(stack):
        layers.append(_balance_of(
            strengths[i + 1], cast(BalanceLayer, g.layer), f"{g.stem}{g.branch}",
        ))
    natal, last = layers[0], layers[-1]

    useful = [e for e, r in fav.items() if is_favorable_role(r)]
    unfavorable = {e for e, r in fav.items() if is_unfavorable_role(r)}
    excess_abs = [e for e in useful if element_state(last.elements.get(e, 0.0)) == "excess"]
    overflow = yongsin_overflow_element(
        Stem(month_ganji[0]), Branch(month_ganji[1]), set(useful), unfavorable,
        Stem(pillars.day.stem),
    )
    # 상대 기준 — 같은 해 열두 달의 용·희신 최고 세력 가운데 이 달의 순위.
    peak = _useful_peak(last, useful)
    peaks = [
        _useful_peak(
            _balance(result, _stack(daewoon, year_ganji, f"{ms}{mb}"), weights, "month", ""),
            useful,
        )
        for ms, mb, _no in month_ganji_of_year(ys)
    ]
    rank = 1 + sum(1 for p in peaks if p > peak)

    over = excess_abs[0] if excess_abs else overflow
    by_excess = functions_for_excess(over) if over else {}
    arrivals = _arrivals(stack)
    roles: list[ElementRole] = []
    for el in _ELEMENTS:
        share = last.elements.get(el, 0.0)
        status = fav.get(el, "")
        function: LuckFunction = by_excess.get(el, "none")
        if not over and el in arrivals:
            if is_favorable_role(status):
                deficient = element_state(natal.elements.get(el, 0.0)) == "deficient"
                function = "supply" if deficient else "maintain"
            elif is_unfavorable_role(status):
                function = "aggravate"
        roles.append(ElementRole(
            element=el, status=status, share=share,
            delta=round(share - natal.elements.get(el, 0.0), 1),
            state=element_state(share), arrives_in=arrivals.get(el, []), function=function,
        ))
    band = str(force.strength.band)
    return FortuneBalanceRecord(
        period=label, month_ganji=month_ganji, year=year, year_ganji=year_ganji,
        daewoon_ganji=daewoon, weight_set=weight_set, natal_band=band, layers=layers,
        self_side_state=self_side_state(band, natal.self_side, last.self_side),
        excess_abs=excess_abs, rank_in_year=rank, overflow_rule=overflow,
        over_element=over, roles=roles,
        climate=period_climate(result, stack, strengths, weights),
    )


def fortune_balance_records(
    result: ManseV2Result, periods: Sequence[tuple[str, str]],
) -> list[FortuneBalanceRecord]:
    """기간 라벨들의 기록 — 달마다 무게 묶음 수만큼(넘긴 순서, 중복 제거, 상한 `MAX_PERIODS`).

    Args:
        result: 본인 명식.
        periods: (기간 라벨, 운 간지). 'YYYY-MM' 라벨과 그 월운 간지만 본다. 앞에 둔 달부터
            상한까지 기록하므로 호출부가 살펴볼 달을 앞에 둔다.
    """
    seen: set[str] = set()
    out: list[FortuneBalanceRecord] = []
    for label, ganji in periods:
        if label in seen or len(label) != 7 or len(ganji) != 2:
            continue
        if len(seen) >= MAX_PERIODS:
            break
        seen.add(label)
        for name in WEIGHT_SETS:
            rec = fortune_balance_record(result, label, ganji, name)
            if rec is not None:
                out.append(rec)
    return out
