"""시점의 한난·조습 두 축(기록 전용, 2027-01-01) — doc/v2_2/FORTUNE_BALANCE_SHADOW.md §7.

원국의 축 값에 운 글자가 만든 변화를 더한 값이다. 식과 경계는 원국 판정과 같다
(`yongsin.climate_axes`). 반례가 있는 단언만 둔다. 명식은 합성 명식이다.
"""

from __future__ import annotations

from datetime import date

import pytest
from saju_manse_analysis.yongsin import climate_axes as ca
from saju_manse_analysis.yongsin.candidates import natal_climate_axes

from saju_api.services.manse_service import calculate
from saju_engines import fortune_balance_shadow as fb
from saju_engines import period_v2_config
from saju_engines.pattern_transit import LAYER_WEIGHT_SETS, LuckGlyph, compute_adjusted_strength
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.enums import Branch
from saju_shared_types.fortune_balance import PeriodClimate
from saju_shared_types.manse_result import ManseV2Result

_TODAY = date(2026, 9, 25)
# 庚 일간 · 巳월 — 원국 한난 +31.6(열) · 조습 +21.6(조).
_METAL = BirthInput(
    calendar_type="solar", birth_date=date(1991, 5, 20), birth_time="09:30",
    birth_place_name="서울", gender="female", reference_date=_TODAY,
)
_BALANCE = LAYER_WEIGHT_SETS["balance"]


@pytest.fixture(scope="module")
def metal() -> ManseV2Result:
    return calculate(_METAL)


def _climate(result: ManseV2Result, *glyphs: tuple[str, str]) -> PeriodClimate:
    """(층, 간지) 글자들을 차례로 더한 시점의 두 축."""
    stack = [LuckGlyph(layer, gz[0], gz[1]) for layer, gz in glyphs]
    strengths = [
        compute_adjusted_strength(result, stack[:i], layer_weights=_BALANCE)
        for i in range(len(stack) + 1)
    ]
    out = fb.period_climate(result, stack, strengths, _BALANCE)
    assert out is not None
    return out


def _natal_temperature(clim: PeriodClimate) -> float:
    """기록의 첫 층(원국)의 한난 값."""
    return clim.layers[0].temperature


# ── 계산식(원국 판정과 공용) ────────────────────────────────────────────────────────────
def test_axis_values_follow_the_natal_formula() -> None:
    # 한난 = (火 + 5 × 더운 지지) − (水 + 5 × 찬 지지), 조습 = (火 + 10 × 조토) − (水 + 10 × 습토).
    temp, moist = ca.climate_axis_values(
        30.0, 10.0, [(Branch.O, 1.0), (Branch.JA, 1.0), (Branch.SUL, 1.0), (Branch.JIN, 1.0)],
    )
    assert (temp, moist) == (20.0, 20.0)
    # 未는 더운 지지이면서 조토, 丑은 찬 지지이면서 습토다.
    assert ca.climate_axis_values(0.0, 0.0, [(Branch.MI, 1.0)]) == (5.0, 10.0)
    assert ca.climate_axis_values(0.0, 0.0, [(Branch.CHUK, 1.0)]) == (-5.0, -10.0)
    # 반례: 어느 묶음에도 들지 않는 지지는 값을 움직이지 않는다.
    assert ca.climate_axis_values(0.0, 0.0, [(Branch.MYO, 1.0), (Branch.YU, 1.0)]) == (0.0, 0.0)
    # 운 지지의 무게는 가산에 그대로 곱해진다.
    assert ca.climate_axis_values(0.0, 0.0, [(Branch.O, 0.36)]) == (pytest.approx(1.8), 0.0)


@pytest.mark.parametrize(
    ("value", "want"),
    [(19.9, "neutral"), (20.0, "heat"), (39.9, "heat"), (40.0, "severe_heat"),
     (-19.9, "neutral"), (-20.0, "cold"), (-40.0, "severe_cold")],
)
def test_axis_label_boundaries(value: float, want: str) -> None:
    assert ca.climate_axis_label(value, "heat", "cold") == want


def test_natal_axes_are_unchanged_by_the_shared_formula(metal: ManseV2Result) -> None:
    assert metal.pillars is not None and metal.force_analysis is not None
    axes = natal_climate_axes(metal.pillars, metal.force_analysis)
    assert (axes["temperature_value"], axes["moisture_value"]) == (31.6, 21.6)
    assert (axes["temperature_axis"], axes["moisture_axis"]) == ("heat", "dry")


# ── 시점의 두 축 ────────────────────────────────────────────────────────────────────────
def test_natal_layer_equals_the_natal_judgement(metal: ManseV2Result) -> None:
    clim = _climate(metal, ("month", "己未"))
    assert (clim.layers[0].layer, clim.layers[0].temperature, clim.layers[0].moisture) == (
        "natal", 31.6, 21.6,
    )
    assert (clim.natal_temperature_axis, clim.natal_moisture_axis) == ("heat", "dry")
    assert [b.layer for b in clim.layers] == ["natal", "month"]


def test_cold_and_hot_luck_move_the_temperature_in_opposite_directions(
    metal: ManseV2Result,
) -> None:
    cold = _climate(metal, ("year", "壬子")).layers[-1]
    hot = _climate(metal, ("year", "丙午")).layers[-1]
    assert cold.temperature < 31.6 < hot.temperature
    assert cold.moisture < 21.6 < hot.moisture


def test_dry_and_damp_soil_move_the_moisture_axis(metal: ManseV2Result) -> None:
    dry = _climate(metal, ("year", "己未")).layers[-1]
    damp = _climate(metal, ("year", "己丑")).layers[-1]
    assert damp.moisture < 21.6 < dry.moisture
    # 조습 축의 지지 가산(10)이 한난 축(5)보다 커서, 같은 글자가 조습 쪽을 더 크게 움직인다.
    assert abs(dry.moisture - 21.6) > abs(dry.temperature - 31.6)
    assert abs(damp.moisture - 21.6) > abs(damp.temperature - 31.6)


def test_the_same_glyph_moves_less_in_a_lower_layer(metal: ManseV2Result) -> None:
    # 합화가 끼지 않는 글자(壬子)로 본다 — 대운 > 세운 > 월운 순으로 크게 움직인다.
    moved = [
        31.6 - _climate(metal, (layer, "壬子")).layers[-1].temperature
        for layer in ("daewoon", "year", "month")
    ]
    assert moved[0] > moved[1] > moved[2] > 0
    assert all(_climate(metal, (layer, "壬子")).lost == 0.0
               for layer in ("daewoon", "year", "month"))


def test_lost_units_follow_the_layer_weight(
    metal: ManseV2Result, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 庚申의 申이 월지 巳와 합해 巳의 火 세력이 묶인다 — 묶이는 양도 그 운 층의 배수를 따른다
    # (월지 29.5 단위 × 대운 0.814 · 세운 0.543 · 월운 0.326).
    daewoon = _climate(metal, ("daewoon", "庚申"))
    year = _climate(metal, ("year", "庚申"))
    month = _climate(metal, ("month", "庚申"))
    assert (daewoon.lost, year.lost, month.lost) == (24.0, 16.0, 9.6)
    # 묶임이 가벼운 층일수록 원국의 열이 덜 꺼진다.
    assert (
        daewoon.layers[-1].temperature < year.layers[-1].temperature
        < month.layers[-1].temperature < _natal_temperature(month)
    )
    assert (month.natal_lost, month.transformed) == (0.0, 0.0)
    # 戊戌은 월간 癸와 합화한다 — 옮겨진 세력이 따로 적힌다.
    assert _climate(metal, ("month", "戊戌")).transformed > 5.0
    # 반례: 설정을 끄면 종전대로 층과 무관하게 통째로 묶인다.
    monkeypatch.setattr(period_v2_config, "TRANSIT_BIND_LAYER_WEIGHT", False)
    whole = [_climate(metal, (layer, "庚申")).lost for layer in ("daewoon", "year", "month")]
    assert whole == [29.5, 29.5, 29.5]
    monkeypatch.setattr(period_v2_config, "TRANSIT_BIND_LAYER_WEIGHT", True)
    # 반례: 원국 글자와 합·충하지 않는 글자는 두 값이 모두 0 이다.
    plain = _climate(metal, ("month", "壬子"))
    assert (plain.lost, plain.transformed) == (0.0, 0.0)


def test_label_comes_from_the_last_layer(metal: ManseV2Result) -> None:
    clim = _climate(metal, ("daewoon", "丙申"), ("year", "丙午"), ("month", "庚子"))
    last = clim.layers[-1]
    assert clim.temperature_axis == ca.climate_axis_label(last.temperature, "heat", "cold")
    assert clim.moisture_axis == ca.climate_axis_label(last.moisture, "dry", "damp")
    # 원국은 열·조인데 이 달은 찬 글자가 들어 축이 풀린다(원국 라벨은 그대로 남는다).
    assert (clim.natal_temperature_axis, clim.temperature_axis) == ("heat", "neutral")


def test_none_when_strengths_do_not_match_the_stack(metal: ManseV2Result) -> None:
    stack = [LuckGlyph("year", "丙", "午")]
    natal_only = [compute_adjusted_strength(metal, [], layer_weights=_BALANCE)]
    assert fb.period_climate(metal, stack, natal_only, _BALANCE) is None


# ── 기록 배선 ───────────────────────────────────────────────────────────────────────────
def test_record_carries_climate_and_the_log_line_shows_it(metal: ManseV2Result) -> None:
    rec = fb.fortune_balance_record(metal, "2026-12", "庚子", "balance")
    assert rec is not None and rec.climate is not None
    assert [b.layer for b in rec.climate.layers] == ["natal", "daewoon", "year", "month"]
    line = rec.compact()
    assert " temp=+31.6>" in line and " moist=+21.6>" in line
    assert " hwa=0.0>" in line and " lost=0.0>" in line
    assert f"({rec.climate.temperature_axis})" in line


def test_weight_set_changes_the_luck_branch_bonus(metal: ManseV2Result) -> None:
    # 같은 달이라도 무게 묶음이 다르면 값이 다르다(운 지지의 가산이 층 무게를 따른다).
    a = fb.fortune_balance_record(metal, "2026-04", "壬辰", "balance")
    b = fb.fortune_balance_record(metal, "2026-04", "壬辰", "equal")
    assert a is not None and b is not None and a.climate is not None and b.climate is not None
    assert a.climate.layers[0] == b.climate.layers[0]
    assert a.climate.layers[-1].moisture != b.climate.layers[-1].moisture
