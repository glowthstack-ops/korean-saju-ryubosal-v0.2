"""운 글자가 원국 글자를 묶거나 옮기거나 깎는 양의 층 배수(2027-01-01 데굴님 "묶임의 경우
층배수가 맞아보이네") — doc/v2_2/PATTERN_TRANSIT_STATES.md '운 글자의 층별 무게'.

운 글자 하나의 단위는 층에 따라 줄어드는데(대운 0.814 · 세운 0.543 · 월운 0.326), 그 글자가
원국 글자에서 덜어 내는 양은 줄지 않아 월운 글자 하나가 원국 월지를 통째로 지웠다. 덜어 내는
양에도 같은 배수를 곱한다. 글자의 '작용 중' 판정은 그대로다.

반례가 있는 단언만 둔다. 명식은 합성 명식이다(실제 인물 아님).
"""

from __future__ import annotations

from datetime import date

import pytest

from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config
from saju_engines.pattern_transit import (
    LAYER_WEIGHT_SETS,
    AdjustedStrength,
    LuckGlyph,
    compute_adjusted_strength,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.manse_result import ManseV2Result

# 庚 일간 — 辛未 癸巳 庚寅 庚辰.
# 월지 巳(관성 25 단위) · 일지 寅(재성 15 단위) · 연지 未(인성 15 단위).
_CHART = BirthInput(
    calendar_type="solar", birth_date=date(1991, 5, 20), birth_time="09:30",
    birth_place_name="서울", gender="female", reference_date=date(2026, 9, 25),
)
_BALANCE = LAYER_WEIGHT_SETS["balance"]


@pytest.fixture(scope="module")
def chart() -> ManseV2Result:
    return calculate(_CHART)


@pytest.fixture(autouse=True)
def _flag_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """환경 값과 무관하게 규칙을 켠 상태에서 잰다(끄는 검사는 각자 다시 끈다)."""
    monkeypatch.setattr(period_v2_config, "TRANSIT_BIND_LAYER_WEIGHT", True)
    monkeypatch.setattr(period_v2_config, "TRANSIT_LAYER_WEIGHT_MODE", "balance")


def _strength(result: ManseV2Result, *glyphs: tuple[str, str]) -> AdjustedStrength:
    """(층, 간지) 글자들을 더한 세력 — 본 무게."""
    return compute_adjusted_strength(
        result, [LuckGlyph(layer, gz[0], gz[1]) for layer, gz in glyphs],
    )


def _lost(s: AdjustedStrength) -> dict[str, float]:
    return {grp: round(v, 2) for grp, v in s.natal_lost.items()}


# ── 합으로 묶임 ─────────────────────────────────────────────────────────────────────────
def test_bound_amount_follows_the_layer_of_the_luck_glyph(chart: ManseV2Result) -> None:
    # 庚申의 申이 월지 巳와 합해 巳(관성 25 단위)가 빠지고, 일지 寅은 申과 충해 0.3 만큼 깎인다.
    daewoon = _strength(chart, ("daewoon", "庚申"))
    year = _strength(chart, ("year", "庚申"))
    month = _strength(chart, ("month", "庚申"))
    for layer, s in (("daewoon", daewoon), ("year", year), ("month", month)):
        w = _BALANCE[layer]
        assert _lost(s) == {"officer": round(25.0 * w, 2), "wealth": round(4.5 * w, 2)}
    # 월운 글자 하나는 관성을 3분의 1쯤만 덜어 낸다 — 관성 세력이 남는다.
    assert month.groups["officer"] > year.groups["officer"] > daewoon.groups["officer"]


def test_flag_off_restores_whole_binding(
    chart: ManseV2Result, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(period_v2_config, "TRANSIT_BIND_LAYER_WEIGHT", False)
    for layer in ("daewoon", "year", "month"):
        assert _lost(_strength(chart, (layer, "庚申"))) == {"officer": 25.0, "wealth": 4.5}


def test_equal_weights_keep_whole_binding(chart: ManseV2Result) -> None:
    # 반례: 층별 배수가 모두 1 이면(종전 무게) 규칙을 켜도 통째로 묶인다.
    s = compute_adjusted_strength(
        chart, [LuckGlyph("month", "庚", "申")], layer_weights=LAYER_WEIGHT_SETS["equal"],
    )
    assert _lost(s) == {"officer": 25.0, "wealth": 4.5}


def test_heaviest_layer_wins_when_several_layers_bind_one_glyph(chart: ManseV2Result) -> None:
    # 대운과 월운에 같은 글자가 함께 들면 더 무거운 층(대운)의 배수를 쓴다 — 더하지 않는다.
    both = _strength(chart, ("daewoon", "庚申"), ("month", "庚申"))
    assert _lost(both) == _lost(_strength(chart, ("daewoon", "庚申")))
    assert _lost(both) != _lost(_strength(chart, ("month", "庚申")))


# ── 충으로 깎임 · 合化로 옮겨짐 ─────────────────────────────────────────────────────────
def test_clash_amount_follows_the_layer(chart: ManseV2Result) -> None:
    # 乙丑의 丑이 연지 未와 충한다 — 未(인성 15 단위)의 0.3 이 그 층 배수만큼 깎인다.
    month = _strength(chart, ("month", "乙丑"))
    daewoon = _strength(chart, ("daewoon", "乙丑"))
    assert _lost(month) == {"resource": round(4.5 * _BALANCE["month"], 2)}
    assert _lost(daewoon) == {"resource": round(4.5 * _BALANCE["daewoon"], 2)}


def test_transformed_amount_follows_the_layer(
    chart: ManseV2Result, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 戊戌의 戊가 월간 癸와 합화한다 — 옮겨지는 세력도 월운 배수만큼이다.
    on = _strength(chart, ("month", "戊戌"))
    monkeypatch.setattr(period_v2_config, "TRANSIT_BIND_LAYER_WEIGHT", False)
    off = _strength(chart, ("month", "戊戌"))
    assert 0.0 < on.transformed_groups["officer"] < off.transformed_groups["officer"]
    assert _lost(off)["output"] == 10.0
    assert _lost(on)["output"] == round(10.0 * _BALANCE["month"], 2)
    # 월간 癸(식상)가 통째로 옮겨지지 않으니 식상 세력이 남는다.
    assert on.groups["output"] > off.groups["output"]


# ── 바뀌지 않는 것 ──────────────────────────────────────────────────────────────────────
def test_acting_glyphs_are_unchanged(
    chart: ManseV2Result, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 글자의 '작용 중' 판정은 세력과 따로다 — 月支 巳는 월운 합에도 작용 글자 목록에서 빠진다.
    stacks = [(("month", "庚申"),), (("month", "戊戌"),), (("daewoon", "乙亥"), ("month", "庚申"))]
    on = [_strength(chart, *st) for st in stacks]
    monkeypatch.setattr(period_v2_config, "TRANSIT_BIND_LAYER_WEIGHT", False)
    off = [_strength(chart, *st) for st in stacks]
    for a, b in zip(on, off, strict=True):
        assert a.natal_main == b.natal_main
        assert a.luck_glyphs == b.luck_glyphs
        assert a.luck_supply == b.luck_supply
        assert a.hwa_labels == b.hwa_labels
    assert "巳" not in [ch for ch, _tgs in on[0].natal_main]


def test_untouched_chart_is_identical(
    chart: ManseV2Result, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 반례: 원국 글자와 합·충하지 않는 운 글자(壬子)는 규칙을 켜든 끄든 세력이 같다.
    on = _strength(chart, ("month", "壬子"))
    assert on.natal_lost == {}
    monkeypatch.setattr(period_v2_config, "TRANSIT_BIND_LAYER_WEIGHT", False)
    off = _strength(chart, ("month", "壬子"))
    assert (on.groups, on.ten_gods) == (off.groups, off.ten_gods)
    # 운 글자가 없으면 원국 세력 그대로다.
    assert _strength(chart).natal_lost == {}
