"""인생 그래프 흐름선·흐름 두 패턴 — docs/10 §3-1(2026-11-08, 2026-12-17 개정).

2026-11-08 데굴님 "누적 운세는 의미가 없어" · "0~5세는 대운도 없는데 태어나면서부터 최대로
그려진다" · "색상·설명이 어려워 — 좋은 흐름/힘든 흐름 두 패턴으로".
2026-12-17 데굴님 "계절로 넣었던 운의 가중치는 사실 대운에서의 12운성의 운동성 에너지였다" ·
"기존 조후+억부는 그대로 유지하고, 인생 전체를 4계절로 두고 그 점수를 운 흐름에 반영했던 그걸
12운성으로 바꾸자"(doc/v2_2/TWELVE_STAGE_MOTION.md).

- 흐름 값 = 구간마다 운 점수와 일간 기준 12운성 높이의 평균(12운성 미상이면 운 점수 그대로).
- 흐름 두 패턴 = 흐름 값의 부호 — 대운 칸 배경색의 유일한 기준. 운 점수 자체는 바뀌지 않는다.
- 첫 대운 전 유년은 월주를 운처럼 본 구간, 추세 라벨은 직전 구간 대비 흐름 값 차이.
"""

from __future__ import annotations

from datetime import date

import pytest

from saju_api.services.report_service import _ReportData
from saju_engines.life_graph import TREND_EPS, _attach_trend, trend_lines
from saju_engines.stage_motion import stage_motion
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import SubjectKind, SubjectRef
from saju_shared_types.life_graph import (
    LifeGraph,
    LifeGraphDaewoon,
    LifeGraphPreDaewoon,
    LifeGraphYear,
)
from saju_shared_types.report import ReportPeriod, ReportSpec

_TODAY = date(2026, 11, 8)
# 데굴님 명식(亥월 己土, 첫 대운 戊子 5세 시작 → 0–4세는 월주 丁亥 구간). 대운 순행이라
# 12운성을 절·묘·사·병·쇠·제왕·건록·관대·목욕 순으로 밟는다.
_BIRTH = BirthInput(
    birth_date=date(1980, 11, 22), birth_time="09:40", birth_place_name="서울 구로구",
    gender="male", latitude=37.4944, longitude=126.8563, timezone="Asia/Seoul",
)
_STAGES = ["절", "묘", "사", "병", "쇠", "제왕", "건록", "관대", "목욕"]


def _spec() -> ReportSpec:
    return ReportSpec(
        product_code="RPT_FULL",
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        period=ReportPeriod(start="1980", end="2070"),
    )


def _graph() -> LifeGraph:
    g = _ReportData(_BIRTH, _spec(), _TODAY).life_graph
    assert g is not None
    return g


def test_pre_daewoon_segment_uses_month_pillar() -> None:
    g = _graph()
    pre = g.pre_daewoon
    assert pre is not None
    assert pre.ganji == "丁亥" and pre.start_age == 0 and pre.end_age == 4
    assert pre.start_year == 1980 and pre.end_year == 1984
    # 己土에게 亥는 태(높이 −0.87) — 운 점수가 양수여도 합친 흐름은 보통선 아래다.
    assert pre.stage == "태" and pre.side == "in"
    assert pre.score > 0
    assert pre.trend_score == pytest.approx((pre.score - 0.87) / 2, abs=0.001)
    assert pre.trend_score < 0 and pre.flow == "hard"  # 유년이 '최대'로 그려지지 않는다
    # 첫 대운 페이지(대운 칸)는 그대로 출생부터 — 마커·페이지 범위 불변.
    assert g.daewoons[0].start_year == 1980 and g.daewoons[0].start_age == 5


def test_flow_is_mean_of_luck_score_and_stage_height() -> None:
    g = _graph()
    assert g.trend_basis == "stage_blend"
    assert [d.stage for d in g.daewoons] == _STAGES
    prev = g.pre_daewoon.trend_score if g.pre_daewoon else None
    for d in g.daewoons:
        motion = stage_motion(d.stage)
        assert motion is not None and d.side == motion.side
        assert d.trend_score == pytest.approx((d.score + motion.height) / 2, abs=0.001)
        assert d.flow == ("good" if d.trend_score >= 0 else "hard")
        assert d.flow_ko == ("좋은 흐름" if d.flow == "good" else "힘든 흐름")
        assert prev is not None
        assert d.trend_delta == pytest.approx(d.trend_score - prev, abs=0.001)
        expected = (
            "상승" if d.trend_delta > TREND_EPS
            else "하강" if d.trend_delta < -TREND_EPS
            else "보합"
        )
        assert d.trend == expected, (d.ganji, d.trend, d.trend_delta)
        prev = d.trend_score
    # 데굴님 "45세 대운부터는 좋은 흐름이어야 해" — 5~44세 네 대운은 힘든 흐름, 壬辰부터 좋은 흐름.
    assert [d.flow for d in g.daewoons] == ["hard"] * 4 + ["good"] * 5
    cur = next(d for d in g.daewoons if d.ganji == "壬辰")
    assert cur.start_age == 45 and cur.trend == "상승"
    # 운 점수 자체는 그대로다(壬辰·癸巳는 운 점수만으로는 0 아래) — 12운성 높이가 흐름을 올린다.
    assert cur.score < 0 and next(d for d in g.daewoons if d.ganji == "癸巳").score < 0
    assert g.trend_low == "戊子" and g.trend_peak == "甲午" and g.trend_baseline == "壬辰"


def test_trend_block_and_removed_fields() -> None:
    data = _ReportData(_BIRTH, _spec(), _TODAY)
    g = data.life_graph
    assert g is not None
    lines = trend_lines(g)
    assert lines[0].startswith("[운 흐름과 활동 방향 —")
    assert "운 점수와 일간 기준 12운성 높이" in lines[0]
    pre_line = next(ln for ln in lines if ln.startswith("- 대운 전 丁亥(월주) 0–4세(1980–1984년)"))
    assert "12운성 태(안에서 다지는 때) -0.87 → 흐름 -0.34 [힘든 흐름]" in pre_line
    first = next(ln for ln in lines if ln.startswith("- 戊子 "))
    assert "직전 대비 -0.36 → 하강 [힘든 흐름]" in first  # 첫 대운은 유년 구간 대비
    cur = next(ln for ln in lines if ln.startswith("- 壬辰 "))
    assert "[현재]" in cur
    assert "운 점수 -0.22 · 12운성 쇠(밖에서 움직이는 때) +0.87 → 흐름 +0.33" in cur
    assert cur.endswith("→ 상승 [좋은 흐름] · 밖에서 하는 일이 성과로 이어지기 쉬운 때")
    assert "- 흐름 최고 甲午 · 최저 戊子 · 보통선(0) 도달: 壬辰" in lines
    ahead = next(ln for ln in lines if ln.startswith("- 앞으로: "))
    assert ahead.startswith("- 앞으로: 癸巳 55–64세 +0.48(상승)")
    assert ahead.endswith("→ 앞으로의 대운이 전부 좋은 흐름")
    # 대운 칸 배경색을 '띠'라고 부르지 않는다(태어난 해의 띠로 읽힌다) — 머리말이 금지하고
    # 줄에는 그 낱말이 없다. 내려가는 쪽을 '소극적'으로도 쓰지 않는다.
    assert "'띠'라는 낱말을 쓰지 말고" in lines[0]
    assert not any("띠" in ln or "소극" in ln or "움츠러" in ln for ln in lines[1:])
    block = "\n".join(data.life_graph_block())
    assert "[운 흐름과 활동 방향 —" in block
    for gone in ("[추세 흐름", "[누적 흐름", "[조후 흐름"):
        assert gone not in block
    # 운 지지 사계절 온도(조후 축)·누적선 필드는 더 이상 없다.
    assert "climate" not in LifeGraphDaewoon.model_fields
    assert "climate" not in LifeGraphYear.model_fields
    assert "climate" not in LifeGraphPreDaewoon.model_fields
    for name in ("climate_axis", "climate_need_ko", "climate_peak_daewoon", "cumulative"):
        assert name not in LifeGraph.model_fields
    assert "cumulative" not in LifeGraphYear.model_fields
    assert "mean_total" not in LifeGraphDaewoon.model_fields


def _daewoon(i: int, ganji: str, stage: str, score: float) -> LifeGraphDaewoon:
    return LifeGraphDaewoon(
        index=i, ganji=ganji, stem_ten_god="", branch_ten_god="", start_age=3 + 10 * i,
        end_age=12 + 10 * i, start_year=2003 + 10 * i, end_year=2012 + 10 * i,
        score=score, label="", status="future", stage=stage,
    )


def _synthetic(rows: tuple[tuple[str, str, float], ...]) -> LifeGraph:
    g = LifeGraph(
        birth_year=2000, end_year=2090,
        daewoons=[_daewoon(i, gj, st, sc) for i, (gj, st, sc) in enumerate(rows)],
    )
    _attach_trend(g)
    return g


def test_attach_trend_without_pre_daewoon_and_unknown_stage() -> None:
    """유년 구간 없이 만든 그래프 — 첫 대운이 '시작', 12운성 미상 구간은 운 점수 그대로."""
    g = _synthetic(
        (("甲子", "제왕", -0.5), ("乙丑", "쇠", 0.2), ("丙寅", "사", -0.6), ("丁卯", "", 0.1)),
    )
    assert [d.trend_score for d in g.daewoons] == [0.25, 0.535, -0.3, 0.1]
    assert [d.side for d in g.daewoons] == ["out", "out", "in", ""]
    assert [d.trend for d in g.daewoons] == ["시작", "상승", "하강", "상승"]
    assert g.daewoons[0].trend_delta is None
    # 운 점수가 음수여도 12운성이 높으면 좋은 흐름이다(甲子), 높이 0(사)이면 운 점수의 절반.
    assert [d.flow for d in g.daewoons] == ["good", "good", "hard", "good"]
    assert g.trend_peak == "乙丑" and g.trend_low == "丙寅" and g.trend_baseline == "甲子"
    lines = trend_lines(g)
    assert "- 흐름 최고 乙丑 · 최저 丙寅 · 보통선(0) 도달: 甲子" in lines
    unknown = next(ln for ln in lines if ln.startswith("- 丁卯 "))
    assert "운 점수 +0.10 · 12운성 미상 → 흐름 +0.10" in unknown and unknown.endswith("[좋은 흐름]")
    assert lines[-1].endswith("앞으로의 대운 4개 중 3개가 좋은 흐름 — 오르내림이 섞인 쪽")
    # 반례: 한 번도 0 이상이 되지 않으면 '미도달', 대운이 없으면 블록이 없다.
    low = _synthetic((("甲子", "절", -0.2), ("乙丑", "묘", 0.3)))
    assert low.trend_baseline is None
    assert any(ln.endswith("보통선(0) 미도달") for ln in trend_lines(low))
    assert trend_lines(low)[-1].endswith("→ 앞으로의 대운이 전부 힘든 흐름")
    assert trend_lines(LifeGraph(birth_year=2000, end_year=2090)) == []
