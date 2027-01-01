"""운 시점의 균형·역할 기록(관측 전용, 2027-01-01) — doc/v2_2/FORTUNE_BALANCE_SHADOW.md.

지위(원국)와 역할(운에서 하는 일)을 나눠 달마다 기록한다. 관측 전용이므로 '무엇을 기록하는가'만
고정한다 — 서술·점수·LLM 입력 연결은 검증 대상이 아니다(존재하지 않아야 한다).

반례가 있는 단언만 둔다. 명식은 합성 명식이다.
"""

from __future__ import annotations

from datetime import date

import pytest
from saju_manse_analysis.luck import luck_cycles

from saju_api.services.manse_service import calculate
from saju_engines import fortune_balance_shadow as fb
from saju_engines import period_v2_config
from saju_engines.pattern_transit import LuckGlyph, compute_adjusted_strength
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.manse_result import ManseV2Result

_TODAY = date(2026, 9, 25)
# 庚 일간 · 중화신약 · 용신 金 · 희신 土 · 기신 火 · 구신 木 · 한신 水.
# 2026 丙午년 戊戌월이 희신 겹침이다.
_METAL = BirthInput(
    calendar_type="solar", birth_date=date(1991, 5, 20), birth_time="09:30",
    birth_place_name="서울", gender="female", reference_date=_TODAY,
)


@pytest.fixture(scope="module")
def metal() -> ManseV2Result:
    return calculate(_METAL)


@pytest.fixture(autouse=True)
def _defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """로컬 `.env` 값과 무관하게 태과 규칙의 기본값(flip·적용 범위 all)에서 본다."""
    monkeypatch.setattr(luck_cycles, "YONGSIN_OVERFLOW_MODE", "flip")
    monkeypatch.setattr(luck_cycles, "YONGSIN_OVERFLOW_GROUPS", frozenset({"all"}))


# ── 경계 판정 ───────────────────────────────────────────────────────────────────────────
def test_element_state_uses_the_natal_thresholds() -> None:
    assert [fb.element_state(v) for v in (8.9, 9.0, 35.0, 35.1)] == [
        "deficient", "adequate", "adequate", "excess",
    ]


@pytest.mark.parametrize(
    ("band", "natal", "now", "want"),
    [
        ("신약", 41.1, 31.6, "weaker"),
        ("신약", 41.1, 43.7, "same"),
        ("신약", 41.1, 47.0, "supported"),
        ("신약", 41.1, 50.3, "over_supported"),   # 균형점을 넘어 반대편으로
        ("태신강", 62.0, 55.0, "relieved"),
        ("태신강", 62.0, 49.0, "over_relieved"),
        ("신강", 62.0, 68.0, "stronger"),
        ("중화", 48.0, 55.0, "up"),                # 중화 명식은 방향만 적는다
        ("중화신약", 44.3, 22.1, "down"),
        ("중화신강", 52.0, 50.0, "same"),
    ],
)
def test_self_side_state_reads_direction_from_the_natal_band(
    band: str, natal: float, now: float, want: str,
) -> None:
    assert fb.self_side_state(band, natal, now) == want


def test_functions_follow_the_relation_to_the_excess_element() -> None:
    """넘친 오행이 土 이면 — 키움 火 · 제어 木 · 빼 줌 金 · 다침 水."""
    assert fb.functions_for_excess("土") == {
        "土": "excess", "火": "feed", "木": "control", "金": "drain", "水": "struck",
    }
    # 반례 — 넘친 오행이 바뀌면 같은 오행의 일이 바뀐다(지위 이름으로 정하지 않는다).
    assert fb.functions_for_excess("火")["水"] == "control"
    assert fb.functions_for_excess("火")["土"] == "drain"


def test_balance_weights_keep_the_layer_order() -> None:
    """본 무게(균형 비중)는 대운 > 세운 > 월운 순서이고, 종전 무게는 층과 무관하게 같다."""
    balance, equal = fb.WEIGHT_SETS["balance"], fb.WEIGHT_SETS["equal"]
    assert balance["daewoon"] > balance["year"] > balance["month"] > 0
    assert set(equal.values()) == {1.0}
    # 원국 67 : 대운 15 : 세운 10 : 월운 6 → 원국 100 단위 기준 운 기둥 22.4 · 14.9 · 9.0 단위.
    assert [round(balance[k] * 27.5, 1) for k in ("daewoon", "year", "month")] == [
        22.4, 14.9, 9.0,
    ]


# ── 세력 모델의 층별 배수 ───────────────────────────────────────────────────────────────
def test_layer_weights_default_is_the_configured_set(
    metal: ManseV2Result, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """무게를 넘기지 않으면 설정이 고른 묶음(기본 balance)을 쓴다 — equal 로 돌리면 종전 값이다."""
    stack = [LuckGlyph("year", "丙", "午"), LuckGlyph("month", "戊", "戌")]
    monkeypatch.setattr(period_v2_config, "TRANSIT_LAYER_WEIGHT_MODE", "balance")
    base = compute_adjusted_strength(metal, stack)
    same = compute_adjusted_strength(metal, stack, layer_weights=fb.WEIGHT_SETS["balance"])
    equal = compute_adjusted_strength(metal, stack, layer_weights=fb.WEIGHT_SETS["equal"])
    assert equal.elements != base.elements
    monkeypatch.setattr(period_v2_config, "TRANSIT_LAYER_WEIGHT_MODE", "equal")
    assert compute_adjusted_strength(metal, stack).elements == equal.elements
    # 모르는 이름은 종전 무게로 돌아가지 않고 본 무게로 본다.
    monkeypatch.setattr(period_v2_config, "TRANSIT_LAYER_WEIGHT_MODE", "typo")
    assert compute_adjusted_strength(metal, stack).elements == base.elements
    light = compute_adjusted_strength(
        metal, stack, layer_weights={"year": 1.0, "month": 0.1},
    )
    assert same.elements == base.elements and same.groups == base.groups
    # 반례 — 월운 배수를 낮추면 같은 운 글자라도 오행 세력이 달라진다.
    assert light.elements != base.elements


# ── 기록 ────────────────────────────────────────────────────────────────────────────────
def test_record_keeps_status_apart_from_function(metal: ManseV2Result) -> None:
    rec = fb.fortune_balance_record(metal, "2026-10", "戊戌", "equal")
    assert rec is not None
    assert (rec.year, rec.year_ganji, rec.natal_band) == (2026, "丙午", "중화신약")
    assert [b.layer for b in rec.layers][0] == "natal"
    assert [b.layer for b in rec.layers][-2:] == ["year", "month"]
    assert rec.layers[-1].ganji == "戊戌"
    # 지금 태과 규칙에 걸린 달 — 역할은 넘친 오행(土) 기준으로 갈린다.
    assert rec.overflow_rule == "土" and rec.over_element == "土"
    by_el = {r.element: r for r in rec.roles}
    assert by_el["土"].status == "희신" and by_el["土"].function == "excess"
    # 기신(火)은 지위가 그대로이고, 하는 일은 넘친 오행을 키우는 쪽으로 적힌다.
    assert by_el["火"].status == "기신" and by_el["火"].function == "feed"
    assert by_el["木"].status == "구신" and by_el["木"].function == "control"
    # 어느 운 층의 글자로 들었는지 — 土 는 월운(戊戌)에만, 火 는 세운(丙午)에 든다.
    assert by_el["土"].arrives_in == ["month"] and "year" in by_el["火"].arrives_in
    assert "month" not in by_el["火"].arrives_in
    assert rec.rank_in_year is not None and 1 <= rec.rank_in_year <= 12
    assert "rule=土 over=土" in rec.compact() and "w=equal" in rec.compact()


def test_record_without_excess_reads_arrivals_by_status(metal: ManseV2Result) -> None:
    """넘친 오행이 없으면 운으로 든 오행만 지위로 가른다."""
    rec = fb.fortune_balance_record(metal, "2026-12", "庚子", "equal")
    assert rec is not None and rec.over_element is None and rec.overflow_rule is None
    by_el = {r.element: r.function for r in rec.roles}
    assert by_el["火"] == "aggravate"            # 세운으로 든 기신
    assert by_el["金"] in ("supply", "maintain")  # 월운으로 든 용신
    assert by_el["木"] == "none"                  # 운으로 들지 않은 오행은 적지 않는다


def test_the_two_weight_sets_give_different_balances(metal: ManseV2Result) -> None:
    cur = fb.fortune_balance_record(metal, "2026-10", "戊戌", "equal")
    adv = fb.fortune_balance_record(metal, "2026-10", "戊戌", "balance")
    assert cur is not None and adv is not None
    assert cur.layers[0].elements == adv.layers[0].elements       # 원국은 같다
    assert cur.layers[-1].elements != adv.layers[-1].elements     # 운을 더한 뒤는 다르다
    assert cur.overflow_rule == adv.overflow_rule                 # 태과 규칙은 무게와 무관하다


def test_no_record_for_inputs_it_cannot_compute(metal: ManseV2Result) -> None:
    assert fb.fortune_balance_record(metal, "2026", "丙午", "equal") is None
    assert fb.fortune_balance_record(metal, "2026-10", "", "equal") is None
    unknown = calculate(_METAL.model_copy(update={"birth_time": None}))
    assert fb.fortune_balance_record(unknown, "2026-10", "戊戌", "equal") is None


def test_records_dedupe_and_cap_the_months(metal: ManseV2Result) -> None:
    periods = [
        ("2026-10", "戊戌"), ("2026", "丙午"), ("2026-10", "戊戌"), ("2026-11", "己亥"),
        ("2026-12", "庚子"), ("2026-09", "丁酉"),
    ]
    recs = fb.fortune_balance_records(metal, periods)
    # 달마다 무게 묶음 수만큼, 넘긴 순서로, 상한까지.
    assert [(r.period, r.weight_set) for r in recs] == [
        (p, w) for p in ("2026-10", "2026-11", "2026-12") for w in fb.WEIGHT_SETS
    ]
    assert fb.fortune_balance_records(metal, [("2026", "丙午")]) == []
