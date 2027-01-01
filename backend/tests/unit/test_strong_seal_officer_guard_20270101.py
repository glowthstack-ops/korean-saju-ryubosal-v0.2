"""일간·인성이 함께 강한 인수격의 칠살 상신 제외(2027-01-01 데굴님 "진행은 나로 진행해").

子平眞詮 論印綬 "若身印並重，而用七煞，非孤則貧矣" — 살이 인성을 생하고 인성이 다시 일간을 생해
이미 강한 쪽이 더 커진다. 인수격이고 신강·태신강이며 인성이 20% 이상인데 정관이 없으면 관성을
용신으로 세우는 두 후보(격국 상신·인성과다 관성 상신)를 내지 않는다. 정관이 있으면 그대로다
("身旺印强，不愁太過，只要官星淸純"). 규격: doc/v2_2/YONGSIN_OFFICER_LITERATURE_20261230.md §9.

반례가 있는 단언만 둔다. 명식은 합성 명식이다(데굴님 확정 목록은
tests/regression/test_yongsin_reference_charts.py 가 따로 지킨다).
"""

from __future__ import annotations

import pytest
from saju_manse_analysis.yongsin import candidates as cand
from saju_manse_analysis.yongsin.operational_role_config import (
    STRONG_SEAL_MIN_RESOURCE,
    STRONG_SEAL_OFFICER_REASON,
)

from saju_api.services.manse_service import _calculate
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.manse_result import ManseV2Result

_KEYS = ("yongsin", "heesin", "gisin", "gusin", "hansin")
# 戊 일간 午월 정인격 · 신강 · 인성 32% · 정관 0 · 편관 14.5%(甲 투간) — 격국 상신 경로.
_SANGSIN = ("1971-07-02", "13:30")
# 戊 일간 午월 편인격 · 신강 · 인성 36% · 정관 0 · 편관 31.5% — 인성과다 관성 상신 경로.
_OVERLOAD = ("1972-06-16", "05:30")
# 반례: 정관이 있는 인수격(정관 4.2% / 8.7%).
_WITH_JEONGGWAN = (("1971-06-12", "13:30"), ("1971-08-16", "05:30"))
# 반례: 인수격이 아닌 격(건록격 · 정관 0 · 편관 13.6%).
_OTHER_GEOK = ("1971-10-20", "13:30")


def _chart(day: str, time: str) -> ManseV2Result:
    """캐시를 거치지 않고 계산한다(규칙을 끄고 켜며 같은 명식을 다시 본다)."""
    return _calculate(BirthInput(
        calendar_type="solar", birth_date=day, birth_time=time, birth_place_name="서울",
        gender="male",
    ))


def _roles(result: ManseV2Result) -> str:
    assert result.yongsin_analysis is not None
    final = result.yongsin_analysis.final
    return "/".join(str(final.get(k)) for k in _KEYS)


def _model(result: ManseV2Result) -> str:
    assert result.yongsin_analysis is not None
    return str(result.yongsin_analysis.final.get("selected_model"))


@pytest.fixture(autouse=True)
def _guard_on(monkeypatch: pytest.MonkeyPatch) -> None:
    """환경변수와 무관하게 규칙을 켠 상태에서 본다."""
    monkeypatch.setattr(cand, "STRONG_SEAL_OFFICER_GUARD", True)


# ── 조건 ────────────────────────────────────────────────────────────────────────────────
def test_condition_needs_every_part() -> None:
    r = _chart(*_SANGSIN)
    fa = r.force_analysis
    assert fa is not None
    groups = dict(fa.ten_gods.groups)
    assert cand._strong_seal_without_officer(fa.strength.band, groups, fa, r.geokguk)
    # 반례: 신강·태신강이 아니면 해당하지 않는다(살인상생이 제 구실을 하는 자리).
    for band in ("태신약", "신약", "중화신약", "중화", "중화신강"):
        assert not cand._strong_seal_without_officer(band, groups, fa, r.geokguk)
    # 반례: 인성이 하한에 못 미치면 해당하지 않는다(身重印輕).
    light = {**groups, "resource": STRONG_SEAL_MIN_RESOURCE - 0.1}
    assert not cand._strong_seal_without_officer(fa.strength.band, light, fa, r.geokguk)
    assert cand._strong_seal_without_officer(
        fa.strength.band, {**groups, "resource": STRONG_SEAL_MIN_RESOURCE}, fa, r.geokguk,
    )


def test_condition_is_false_with_jeonggwan_or_outside_seal_patterns() -> None:
    for day, time in (*_WITH_JEONGGWAN, _OTHER_GEOK):
        r = _chart(day, time)
        fa = r.force_analysis
        assert fa is not None
        assert not cand._strong_seal_without_officer(
            fa.strength.band, dict(fa.ten_gods.groups), fa, r.geokguk,
        )


# ── 격국 상신 경로 ──────────────────────────────────────────────────────────────────────
def test_pattern_sangsin_officer_is_not_chosen(monkeypatch: pytest.MonkeyPatch) -> None:
    on = _chart(*_SANGSIN)
    # 木(편관) 대신 재성 水가 용신, 식상 金이 희신이 된다. 관성 木은 한신으로 물러난다.
    assert (_roles(on), _model(on)) == ("水/金/土/火/木", "eokbu_normal")
    ya = on.yongsin_analysis
    assert ya is not None and ya.decision_trace is not None
    hit = [x for x in ya.decision_trace.rejected if x["reason"] == STRONG_SEAL_OFFICER_REASON]
    assert [(x["element"], x["model"]) for x in hit] == [("木", "pattern_sangsin")]
    assert "편관이 인성을 거쳐 일간을 더 키움" in hit[0]["reason_ko"]
    assert any("편관을 용신으로 세우지 않음" in w for w in ya.warnings)
    assert not any(m.model_type == "pattern_sangsin" for m in ya.candidate_models)
    # 반례: 규칙을 끄면 종전대로 편관이 용신이다.
    monkeypatch.setattr(cand, "STRONG_SEAL_OFFICER_GUARD", False)
    off = _chart(*_SANGSIN)
    assert (_roles(off), _model(off)) == ("木/水/火/土/金", "pattern_sangsin")
    assert off.yongsin_analysis is not None
    assert not any("편관을 용신으로 세우지 않음" in w for w in off.yongsin_analysis.warnings)


# ── 인성과다 경로 ───────────────────────────────────────────────────────────────────────
def test_resource_overload_takes_the_wealth_route(monkeypatch: pytest.MonkeyPatch) -> None:
    on = _chart(*_OVERLOAD)
    # 인성과다 인수격 — 관성 상신 대신 재성으로 인성을 누르는 쪽(印重身强，透財以抑太過).
    assert (_roles(on), _model(on)) == ("水/木/火/土/金", "wealth_breaks_resource")
    ya = on.yongsin_analysis
    assert ya is not None and ya.decision_trace is not None
    hit = [x for x in ya.decision_trace.rejected if x["reason"] == STRONG_SEAL_OFFICER_REASON]
    assert ("木", "resource_pattern_officer") in [(x["element"], x["model"]) for x in hit]
    monkeypatch.setattr(cand, "STRONG_SEAL_OFFICER_GUARD", False)
    off = _chart(*_OVERLOAD)
    assert (_roles(off), _model(off)) == ("木/水/火/土/金", "resource_pattern_officer")


# ── 반례: 바뀌지 않는 명식 ──────────────────────────────────────────────────────────────
@pytest.mark.parametrize(("day", "time"), [*_WITH_JEONGGWAN, _OTHER_GEOK])
def test_charts_outside_the_condition_are_unchanged(
    day: str, time: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    on = _chart(day, time)
    ya = on.yongsin_analysis
    assert ya is not None and ya.decision_trace is not None
    assert not [x for x in ya.decision_trace.rejected if x["reason"] == STRONG_SEAL_OFFICER_REASON]
    monkeypatch.setattr(cand, "STRONG_SEAL_OFFICER_GUARD", False)
    off = _chart(day, time)
    assert (_roles(on), _model(on)) == (_roles(off), _model(off))


def test_reason_text_is_korean_and_other_codes_are_untouched() -> None:
    assert cand.rejected_reason_ko(STRONG_SEAL_OFFICER_REASON).startswith("일간과 인성이 이미 강해")
    assert cand.rejected_reason_ko("climate_demote") == "조후 역행으로 강등"
