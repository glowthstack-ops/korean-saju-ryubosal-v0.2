"""조후 온도 축·조후 점수 블렌드(B안) — 2026-11-08 데굴님 "겨울생이라 바닥에서 서서히 쌓인다".

사전 일치(월지 축 = 조후 용신 사전 climate_axis), 온도표 방향·가중, blend 산술·기본 off 를 고정한다.
인생 그래프의 조후 흐름선(A안)은 2026-12-17 대운 12운성 높이로 바뀌어 여기서 다루지 않는다
(doc/v2_2/TWELVE_STAGE_MOTION.md, tests/unit/test_stage_motion_20261217.py).
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest
from saju_manse_analysis.luck import climate as CL
from saju_manse_analysis.luck import luck_cycles as LC

from saju_api.services.manse_service import _calculate
from saju_shared_types.birth_input import BirthInput

_COMPILED = Path(__file__).resolve().parents[2] / "compiled"
_TODAY = date(2026, 11, 8)
# 데굴님 명식(亥월 己土 겨울생, 대운 순행 戊子→己丑→庚寅→辛卯→壬辰→癸巳→甲午→乙未→丙申→丁酉).
_BIRTH = BirthInput(
    birth_date=date(1980, 11, 22), birth_time="09:40", birth_place_name="서울 구로구",
    gender="male", latitude=37.4944, longitude=126.8563, timezone="Asia/Seoul",
)


def test_month_axis_matches_johu_dictionary() -> None:
    """월지 조후 축은 조후 용신 사전(최신 compiled)의 climate_axis 와 같다(일간 무관)."""
    latest = sorted(_COMPILED.glob("johu_yongsin_v*.json"))[-1]
    entries = json.loads(latest.read_text(encoding="utf-8"))["entries"]
    seen: dict[str, set[str]] = {}
    for row in entries.values():
        for br, cell in row.items():
            seen.setdefault(br, set()).add(cell["climate_axis"])
    assert {br: next(iter(v)) for br, v in seen.items() if len(v) == 1} == CL.MONTH_CLIMATE_AXIS


def test_climate_score_direction_and_weight() -> None:
    assert CL.climate_score("亥", "午") == 1.0 and CL.climate_score("亥", "子") == -1.0
    # 여름생은 반전, 습·조 월은 절반 가중.
    assert CL.climate_score("午", "子") == 1.0 and CL.climate_score("午", "午") == -1.0
    assert CL.climate_score("辰", "午") == 0.5 and CL.climate_score("戌", "子") == 0.5
    assert CL.climate_score("卯", "午") == 0.0


def test_blend_mode_mixes_climate_into_luck_score(monkeypatch: pytest.MonkeyPatch) -> None:
    """B안: blend 면 세운·대운 점수 = (1−w)×억부 + w×조후. 기본은 off(측정 전)."""
    assert LC.CLIMATE_LUCK_MODE == "off"
    base = _calculate(_BIRTH.model_copy(update={"reference_date": _TODAY}))
    monkeypatch.setattr(LC, "CLIMATE_LUCK_MODE", "blend")
    monkeypatch.setattr(LC, "CLIMATE_LUCK_WEIGHT", 0.3)
    r = _calculate(_BIRTH.model_copy(update={"reference_date": _TODAY}))
    b_dw = {d.ganji: d.luck_score for d in base.luck_cycles.daewoon_table}
    for d in r.luck_cycles.daewoon_table:
        expect = 0.7 * b_dw[d.ganji] + 0.3 * CL.climate_score("亥", d.ganji[-1])
        assert d.luck_score == pytest.approx(expect, abs=0.002), d.ganji
        assert "조후" in d.luck_summary
    b_y = {p.label: p.luck_score for p in base.luck_cycles.yearly_luck}
    for p in r.luck_cycles.yearly_luck:
        expect = 0.7 * b_y[p.label] + 0.3 * CL.climate_score("亥", p.ganji[-1])
        assert p.luck_score == pytest.approx(expect, abs=0.002), p.label
    # 월운·일운은 손대지 않는다.
    b_m = {p.label: p.luck_score for p in base.luck_cycles.monthly_luck}
    assert all(
        p.luck_score == pytest.approx(b_m[p.label], abs=1e-6) for p in r.luck_cycles.monthly_luck
    )
