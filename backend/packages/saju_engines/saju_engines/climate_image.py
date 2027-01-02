"""조후 물상 층 — 원국의 한난·조습 치우침을 운 글자가 덜어 주는지·더하는지 말한다(2027-01-02).

배경(doc/v2_2/FORTUNE_BALANCE_SHADOW.md §8): 2027-01-01 시점의 한난·조습 두 축을 로그 전용으로
만들었다. 데굴님(2027-01-02): "한난조습의 경우에는 물상풀이시 사주에 수기가 많아 화가 들어와 수를
말려줘서 운이 트인다 같은 것과 같은 풀이를 위한 거야. 엔진 가산 목적은 아니야." → 제안 승인
"그래 제안대로 진행해"(대운·세운에만, '운이 트인다'는 그 글자가 용·희신일 때만).

시점 값의 라벨은 절반의 달에서 원국과 달라져 서술에 쓸 수 없었다. 이 층은 라벨을 쓰지 않고 세
가지가 모두 맞을 때만 줄을 낸다.

1. 원국의 축이 섰다(|값| ≥ 20 — 원국 판정 그대로).
2. 운 기둥의 글자 성질이 그 축을 움직이는 쪽이다(덥히는 글자 丙·丁·巳·午·未 / 식히는 글자
   壬·癸·亥·子·丑, 말리는 글자 丙·丁·巳·午·未·戌 / 적시는 글자 壬·癸·亥·子·丑·辰 — 글자 수의
   차이로 본다).
3. 운 적용 세력으로 계산한 축 값도 같은 쪽으로 `MIN_SHIFT` 이상 움직였다(글자가 왔어도 합·충으로
   묶여 값이 반대로 가면 싣지 않는다).

측정(무작위 150명식 × 2027년): 글자가 덜어 주는 칸 가운데 값도 같은 쪽인 비율이 대운 63/68 ·
세운 79/79 이고 반대는 3 · 0 이다. 월운은 축이 선 명식에서 달의 73%에 줄이 붙어 넣지 않았다.

- 대운 줄은 원국 값에서의 변화, 세운 줄은 그 대운까지 더한 값에서의 변화다.
- '막혔던 것이 풀린다·운이 트인다'는 덜어 주는 글자가 모두 용·희신일 때만 쓸 수 있게 적는다.
  그 밖(기·구·한신, 역할 미정)에는 환경이 풀린다는 데까지만 말하게 한다 — 길흉은 용신 줄이
  정한다(판정 우선순위). 1,000명식에서 덜어 주는 오행이 기·구신인 명식이 약 20%다.
- 치우침을 더하는 줄은 '주의가 필요하다'로 맺되, 더하는 글자에 용·희신이 하나라도 끼어 있으면
  같은 까닭으로 환경까지만 말하게 한다(용신 글자가 드는 시기를 이 층이 주의로 뒤집지 않는다).
- 서술 전용이다. 점수·쪽 분류·용신·조후 판정·사건 후보에 개입하지 않는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from saju_manse_analysis.distribution.element_distribution import EXCESSIVE_PERCENT
from saju_manse_analysis.luck.luck_calendar import sewoon_year_of
from saju_manse_analysis.yongsin.climate_axes import (
    COLD_BRANCHES,
    DAMP_SOIL,
    DRY_SOIL,
    HOT_BRANCHES,
)

from saju_manse_core.calendar.sexagenary_cycle import year_ganzi
from saju_shared_types.constants import STEM_ELEMENT, main_hidden_stem
from saju_shared_types.enums import Branch, Element, Stem
from saju_shared_types.manse_result import ManseV2Result

from .event_scoring import favorability_map
from .fortune_balance_shadow import period_climate
from .pattern_transit import (
    LuckGlyph,
    compute_adjusted_strength,
    default_layer_weights,
)

#: 줄을 내는 축 값 변화의 하한(그 층이 움직인 양) — 축 성립 경계 20 의 4분의 1. 설계값이다.
MIN_SHIFT = 5.0
#: 세운 줄 상한 — 넘으면 블록을 내지 않는다(다른 세운 서술 층과 같은 값).
MAX_YEARS = 6

_FIRE_STEMS = frozenset({Stem("丙"), Stem("丁")})
_WATER_STEMS = frozenset({Stem("壬"), Stem("癸")})
_FIRE_BRANCHES = frozenset({Branch("巳"), Branch("午")})
_WATER_BRANCHES = frozenset({Branch("亥"), Branch("子")})
_FAVORABLE_ROLES = frozenset({"용신", "희신"})

#: 축 → (양수 쪽 글자 묶음, 음수 쪽 글자 묶음) — 지지. 천간은 두 축 모두 火·水 천간이다.
_BRANCH_SETS: dict[str, tuple[frozenset[Branch], frozenset[Branch]]] = {
    "temperature": (HOT_BRANCHES, COLD_BRANCHES),
    "moisture": (_FIRE_BRANCHES | DRY_SOIL, _WATER_BRANCHES | DAMP_SOIL),
}
#: (축, 원국 쪽 부호) → (원국 상태, 덜어 줄 때, 더할 때).
_WORDS: dict[tuple[str, int], tuple[str, str, str]] = {
    ("temperature", -1): ("찬 쪽", "찬 기운을 데워 준다", "찬 기운이 더 차가워진다"),
    ("temperature", 1): ("더운 쪽", "더운 기운을 식혀 준다", "더운 기운이 더 뜨거워진다"),
    ("moisture", -1): ("습한 쪽", "습한 기운을 말려 준다", "습한 기운이 더 습해진다"),
    ("moisture", 1): ("마른 쪽", "마른 기운을 적셔 준다", "마른 기운이 더 마른다"),
}
_AXIS_KO: dict[str, str] = {"temperature": "한난", "moisture": "조습"}

CLIMATE_IMAGE_HEADER = (
    "[조후 물상 — 원국의 한난·조습과 운 글자(엔진 판정 · 서술 전용 · 길흉 판정 아님)] "
    "원국이 차거나 덥거나, 습하거나 마른 쪽으로 치우쳐 있을 때 대운·세운의 글자가 그 치우침을 "
    "덜어 주는지 더하는지를 적는다. 값은 양수가 덥고 마른 쪽, 음수가 차고 습한 쪽이다. 대운 줄은 "
    "원국에서의 변화, 세운 줄은 그 대운 위에서의 변화다."
)
CLIMATE_IMAGE_RULE = (
    "(위 줄은 물상으로 풀어 말하는 재료다 — 줄에 적힌 글자와 기운만 써서 '원국의 어떤 기운을 이 "
    "운의 어떤 글자가 어떻게 해 준다'로 말하고, 값의 숫자는 답에 쓰지 말 것. 원국 줄에 '(많음)'이 "
    "적힌 오행만 '그 기운이 많다'고 말할 것. '막혔던 것이 풀린다·운이 트인다'는 줄 끝에 '풀린다고 "
    "말할 수 있다'가 적힌 줄에만 쓸 것. '환경까지만'이 적힌 줄은 덥히고 식히는 환경의 변화까지만 "
    "말하고, 그 시기가 좋은지 나쁜지는 용신 역할과 후보 줄을 따를 것. '더해지는 시기' 줄은 그 "
    "치우침이 심해지니 주의가 필요하다고 말할 것. 줄이 실리지 않은 대운·해를 두고 조후가 "
    "나쁘다거나 문제없다고 말하지 말 것. 이 줄로 사건 후보의 점수나 유불리를 바꿔 말하지 말 것.)"
)


@dataclass(frozen=True)
class ClimateEffect:
    """운 기둥 하나가 원국의 한 축에 한 일.

    Attributes:
        axis: 'temperature' 또는 'moisture'.
        natal_sign: 원국 축의 쪽(+1 덥고 마른 쪽 / −1 차고 습한 쪽).
        relief: True 면 치우침을 덜어 줌, False 면 더함.
        before: 이 기둥을 더하기 전의 축 값.
        after: 더한 뒤의 축 값.
        glyphs: 그 쪽으로 움직이는 이 기둥의 글자(천간·지지 순).
    """

    axis: str
    natal_sign: int
    relief: bool
    before: float
    after: float
    glyphs: tuple[str, ...]


@dataclass(frozen=True)
class ClimateUnit:
    """대운 또는 세운 한 기둥의 조후 물상 판정.

    Attributes:
        layer: 'daewoon' 또는 'sewoon'.
        label: 대운은 '2024~2033', 세운은 '2027'.
        ganji: 운 간지.
        effects: 축별 판정(성립한 것만).
    """

    layer: str
    label: str
    ganji: str
    effects: tuple[ClimateEffect, ...]


def _movers(ganji: str, axis: str, sign: int) -> tuple[str, ...]:
    """운 기둥에서 그 축을 `sign` 쪽(+1 덥고 마른 쪽 / −1 차고 습한 쪽)으로 움직이는 글자."""
    stem, branch = Stem(ganji[0]), Branch(ganji[1])
    up, down = _BRANCH_SETS[axis]
    out: list[str] = []
    if stem in (_FIRE_STEMS if sign > 0 else _WATER_STEMS):
        out.append(stem.value)
    if branch in (up if sign > 0 else down):
        out.append(branch.value)
    return tuple(out)


def _nature(ganji: str, axis: str) -> int:
    """운 기둥의 글자 성질 — 그 축을 올리는 글자 수 − 내리는 글자 수."""
    return len(_movers(ganji, axis, 1)) - len(_movers(ganji, axis, -1))


def _glyph_element(glyph: str) -> str:
    """글자의 오행(한자) — 천간은 제 오행, 지지는 본기의 오행."""
    try:
        return str(STEM_ELEMENT[Stem(glyph)])
    except ValueError:
        return str(STEM_ELEMENT[main_hidden_stem(Branch(glyph))])


def climate_units(
    result: ManseV2Result, years: Sequence[int],
) -> tuple[dict[str, float], list[ClimateUnit]]:
    """해마다 대운·세운 기둥의 조후 물상 판정.

    Args:
        result: 본인 명식(시주·세력 분석 필요).
        years: 절기년 목록.

    Returns:
        (원국 축 값 — 선 축만 {'temperature': 값, 'moisture': 값}, 판정 목록(대운 먼저·시점 순)).
        원국 축이 하나도 서지 않았거나 계산할 수 없으면 ({}, []).
    """
    pil, force = result.pillars, result.force_analysis
    if pil is None or pil.hour is None or force is None or result.luck_cycles is None:
        return {}, []
    weights = default_layer_weights()
    natal_strength = compute_adjusted_strength(result, [])
    natal_axes: dict[str, float] = {}
    daewoon: dict[str, ClimateUnit] = {}
    sewoon: list[ClimateUnit] = []
    for year in sorted(set(years)):
        dw = next(
            (
                d for d in result.luck_cycles.daewoon_table
                if d.approx_start_date.year <= year < d.approx_end_date.year
            ),
            None,
        )
        if dw is None or len(dw.ganji) < 2:
            continue
        stem, branch = year_ganzi(year)
        year_ganji = f"{stem.value}{branch.value}"
        stack = [
            LuckGlyph("daewoon", dw.ganji[0], dw.ganji[1]),
            LuckGlyph("year", year_ganji[0], year_ganji[1]),
        ]
        strengths = [
            natal_strength,
            compute_adjusted_strength(result, stack[:1]),
            compute_adjusted_strength(result, stack),
        ]
        climate = period_climate(result, stack, strengths, weights)
        if climate is None or len(climate.layers) != 3:
            continue
        natal, at_dw, at_yr = climate.layers
        if not natal_axes:
            if climate.natal_temperature_axis != "neutral":
                natal_axes["temperature"] = natal.temperature
            if climate.natal_moisture_axis != "neutral":
                natal_axes["moisture"] = natal.moisture
            if not natal_axes:
                return {}, []
        span = f"{dw.approx_start_date.year}~{dw.approx_end_date.year}"
        for layer, label, ganji, prev, cur in (
            ("daewoon", span, dw.ganji[:2], natal, at_dw),
            ("sewoon", str(year), year_ganji, at_dw, at_yr),
        ):
            if layer == "daewoon" and span in daewoon:
                continue
            effects: list[ClimateEffect] = []
            for axis, natal_value in natal_axes.items():
                sign = 1 if natal_value > 0 else -1
                nature = _nature(ganji, axis)
                before, after = float(getattr(prev, axis)), float(getattr(cur, axis))
                shift = (after - before) * sign
                # 덜어 줌은 값이 가운데로 다가갈 때만, 더함은 가운데에서 멀어질 때만 센다 — 대운이
                # 이미 가운데를 넘긴 뒤의 세운을 '덜어 준다'로 적지 않는다.
                if nature * sign < 0 and shift <= -MIN_SHIFT and abs(after) < abs(before):
                    effects.append(ClimateEffect(
                        axis, sign, True, before, after, _movers(ganji, axis, -sign),
                    ))
                elif nature * sign > 0 and shift >= MIN_SHIFT and abs(after) > abs(before):
                    effects.append(ClimateEffect(
                        axis, sign, False, before, after, _movers(ganji, axis, sign),
                    ))
            unit = ClimateUnit(layer, label, ganji, tuple(effects))
            if layer == "daewoon":
                daewoon[span] = unit
            else:
                sewoon.append(unit)
    units = [u for u in (*daewoon.values(), *sewoon) if u.effects]
    return natal_axes, units


def _natal_line(result: ManseV2Result, natal_axes: Mapping[str, float]) -> str:
    """원국 줄 — 선 축의 값·쪽과 火·水 세력(원국 축 판정과 같은 분포)."""
    parts = [
        f"{_AXIS_KO[axis]} {value:+.1f}({_WORDS[(axis, 1 if value > 0 else -1)][0]})"
        for axis, value in natal_axes.items()
    ]
    line = "원국: " + " · ".join(parts)
    force = result.force_analysis
    if force is not None:
        fe = force.five_elements
        dist = fe.season_adjusted_element_strength or fe.distribution_environment
        total = sum(dist.values()) or 1.0
        shares: list[str] = []
        for element in (Element.FIRE, Element.WATER):
            share = dist.get(element, 0.0) / total * 100
            much = "(많음)" if share > EXCESSIVE_PERCENT else ""
            shares.append(f"{element.value} 세력 {share:.0f}%{much}")
        line += " — " + " · ".join(shares)
    return line


def _unit_line(unit: ClimateUnit, favorability: Mapping[str, str]) -> str:
    """운 기둥 한 줄 — 덜어 주는 일과 더하는 일을 함께 적는다."""
    name = "대운" if unit.layer == "daewoon" else "세운"
    head = f"{name} {unit.ganji}({unit.label})" if unit.layer == "daewoon" else (
        f"{name} {unit.label} {unit.ganji}"
    )
    clauses: list[str] = []
    for relief in (True, False):
        effects = [e for e in unit.effects if e.relief is relief]
        if not effects:
            continue
        glyphs = list(dict.fromkeys(g for e in effects for g in e.glyphs))
        deeds = " · ".join(
            _WORDS[(e.axis, e.natal_sign)][1 if relief else 2] for e in effects
        )
        values = " · ".join(
            f"{_AXIS_KO[e.axis]} {e.before:+.1f} → {e.after:+.1f}" for e in effects
        )
        roles = [favorability.get(_glyph_element(g), "") for g in glyphs]
        shown = "·".join(f"{g}({r})" if r else g for g, r in zip(glyphs, roles, strict=True))
        if not relief:
            # 더하는 글자에 용·희신이 끼어 있으면 '주의'로 맺지 않는다 — 길흉은 용신 줄이 정한다.
            tail = (
                "환경까지만 — 길흉은 용신 줄을 따른다"
                if any(r in _FAVORABLE_ROLES for r in roles)
                else "치우침이 더해지는 시기라 주의가 필요하다"
            )
        elif roles and all(r in _FAVORABLE_ROLES for r in roles):
            tail = "용·희신 글자라 막혔던 것이 풀린다고 말할 수 있다"
        else:
            tail = "환경까지만 — 길흉은 용신 줄을 따른다"
        clauses.append(f"{shown} 글자가 들어 원국의 {deeds}({values}) — {tail}")
    return f"{head}: " + " / ".join(clauses)


def climate_image_block(
    result: ManseV2Result,
    periods: Sequence[tuple[str, str]],
    *,
    favorability: Mapping[str, str] | None = None,
) -> list[str]:
    """조후 물상 블록(채팅 말미·리포트 기간 섹션 공용) — 실을 줄이 없으면 빈 목록.

    Args:
        result: 본인 명식.
        periods: (기간 라벨, 운 간지). 라벨이 속한 절기년만 쓴다(대운·세운 글자는 엔진이 정한다).
        favorability: 오행 → 역할. 없으면 엔진 판정(`favorability_map`) — 사용자가 검증으로 확정한
            용신이 있으면 호출부가 그 매핑을 넘긴다.

    Returns:
        머리말 + 원국 줄 + 대운 줄·세운 줄 + 사용 규칙. 원국 축이 서지 않았거나, 해가
        `MAX_YEARS` 를 넘거나, 성립한 줄이 없으면 빈 목록.
    """
    years = sorted({y for label, _g in periods if (y := sewoon_year_of(label)) is not None})
    if not years or len(years) > MAX_YEARS:
        return []
    natal_axes, units = climate_units(result, years)
    if not units:
        return []
    fav = favorability if favorability is not None else favorability_map(result)
    return [
        CLIMATE_IMAGE_HEADER,
        _natal_line(result, natal_axes),
        *(_unit_line(u, fav) for u in units),
        CLIMATE_IMAGE_RULE,
    ]


__all__ = [
    "CLIMATE_IMAGE_HEADER", "CLIMATE_IMAGE_RULE", "MAX_YEARS", "MIN_SHIFT", "ClimateEffect",
    "ClimateUnit", "climate_image_block", "climate_units",
]
