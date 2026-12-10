"""방위 시점 보정(2026-12-10 데굴님 승인) — 운에 이미 겹쳐 든 용·희신 오행의 방위를 뒤로 둔다.

데굴님: "용신 방향을 무조건 강요할 게 아니라 그 시점과 관련된 운(대운·세운·월운·일운)을 고려해서
방향을 제시해야 한다." 종전에는 횡재 택일 방위·이사 8방위·오행 보완 방향 첨언 모두 원국 역할만
보아 어느 시점에 물어도 같은 방향이 나왔다.

고정하는 것:
- 판정은 운 점수의 용신 태과(간여지동) 규칙 그대로다(운 기둥 라벨과 전수 일치).
- 용·희신 오행이 겹쳐 든 층이 있으면 그 방위는 한신 수준 + '이미 채워짐' 표지, 근거 줄이 붙는다.
- 겹쳐 든 층이 없거나 기신·구신 간여지동이면 종전 출력 그대로다(반례).
- 살펴보는 층은 질문 길이에 맞춘다(하루 행동 = 세운·월운·일운 / 움직임 = 세운·월운 /
  오래 두는 자리 = 대운·세운).
"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest
from saju_manse_analysis.luck import luck_cycles as LC

from saju_api.services.manse_service import calculate
from saju_engines.date_selection import DIRECTION_TOP_FIT, DateSelectionEngine, direction_fits
from saju_engines.direction_luck import (
    DAY_ACTION_LEVELS,
    MOMENT_LEVELS,
    PLACEMENT_LEVELS,
    adjust_note_lines,
    composite_layers,
    current_luck_layers,
    direction_luck_adjust,
    filled_tag,
    horizon_note_lines,
    role_sets,
)
from saju_engines.precompute import CompositeBuilder
from saju_engines.yongsin_direction import (
    YONGSIN_DIRECTION_INSTRUCTION,
    build_yongsin_direction_note,
    format_yongsin_direction_lines,
    load_direction_rules,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.direction_luck import DirectionLuckAdjust, DirectionLuckLayer
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.events import EventKey
from saju_shared_types.precompute import CompositeLevel

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
#: 土 용신·火 희신 — 2026 丙午(火火)가 희신 간여지동, 己丑·戊辰 같은 기둥이 용신 간여지동.
_FAV = {"土": "용신", "火": "희신", "金": "한신", "木": "기신", "水": "구신"}
#: 반례용 — 같은 丙午가 기신 간여지동이 되는 역할 맵.
_FAV_FIRE_BAD = {"水": "용신", "金": "희신", "木": "한신", "火": "기신", "土": "구신"}


def _layer(level: str, ganji: str) -> DirectionLuckLayer:
    return DirectionLuckLayer(level=level, ganji=ganji)  # type: ignore[arg-type]


@pytest.fixture(scope="module")
def chart():
    """기준 차트 — 일운은 2026-06(세운 丙午, 대운 壬辰)."""
    return calculate(BirthInput(
        calendar_type="solar", birth_date=date(1980, 11, 22), birth_time="09:08",
        birth_place_name="서울", gender="male", reference_date=date(2026, 6, 11),
    ))


@pytest.fixture(scope="module")
def composites(chart):
    return CompositeBuilder(_DICTS).build(chart, "본인", "1.0.0", "2026-06-11T00:00:00+00:00")


@pytest.fixture(scope="module")
def engine() -> DateSelectionEngine:
    return DateSelectionEngine(_DICTS)


# ── ① 판정 — 용신 태과 규칙 그대로 ───────────────────────────────────────────


def test_hit_only_when_favorable_element_fills_both_glyphs() -> None:
    """천간·지지가 같은 용·희신 오행일 때만 겹쳐 든 층이다."""
    adjust = direction_luck_adjust(
        _FAV,
        [_layer("daewoon", "壬辰"), _layer("year", "丙午"), _layer("month", "庚子")],
        "己",
    )
    assert [(h.level, h.ganji, h.element, h.role) for h in adjust.hits] == [
        ("year", "丙午", "火", "희신"),
    ]
    assert adjust.filled_elements == frozenset({"火"})
    assert filled_tag(adjust, "火") == "이미 채워짐(세운 丙午)"
    assert filled_tag(adjust, "土") == ""
    # 살펴본 층은 그대로 남는다(근거 표기용).
    assert [layer.ganji for layer in adjust.layers] == ["壬辰", "丙午", "庚子"]


@pytest.mark.parametrize(
    "ganji",
    # 천간만 火 / 火+土(둘 다 유리지만 다른 오행) / 지지만 火 / 구신 간여지동
    ["丙子", "丁未", "甲午", "壬子"],
)
def test_no_hit_for_mixed_or_unfavorable_pillars(ganji: str) -> None:
    """반례 — 한 글자만 유리하거나, 두 글자가 다른 오행이거나, 기·구신 간여지동이면 보정 없음."""
    assert direction_luck_adjust(_FAV, [_layer("year", ganji)], "己").hits == []


def test_unfavorable_same_element_pillar_is_not_a_hit() -> None:
    """반례 — 같은 丙午라도 火가 기신인 명식에서는 겹쳐 든 층이 아니다(기·구신은 종전 그대로)."""
    assert direction_luck_adjust(_FAV_FIRE_BAD, [_layer("year", "丙午")], "壬").hits == []


def test_rule_off_mode_disables_adjust(monkeypatch: pytest.MonkeyPatch) -> None:
    """운 점수의 태과 규칙을 끄면(off) 방위 보정도 함께 꺼진다 — 판정이 한 곳이라는 증거."""
    monkeypatch.setattr(LC, "YONGSIN_OVERFLOW_MODE", "off")
    assert direction_luck_adjust(_FAV, [_layer("year", "丙午")], "己").hits == []


def test_empty_roles_and_bad_ganji_are_ignored() -> None:
    """역할 맵이 비었거나 간지를 못 읽으면 조용히 빈 결과(기능 차단 없음)."""
    assert direction_luck_adjust({}, [_layer("year", "丙午")]).hits == []
    adjust = direction_luck_adjust(_FAV, [_layer("year", "??"), _layer("month", "丙")])
    assert adjust.hits == [] and adjust.layers == []


def test_predicate_matches_luck_pillar_labels(chart) -> None:
    """공개 판정 함수가 운 기둥 라벨(yongsin_overflow_luck)과 전수 일치한다(기준이 한 곳)."""
    useful, unfavorable = LC.luck_role_sets(chart.yongsin_analysis)
    dm = Stem(chart.pillars.day.stem)
    pillars = [
        *chart.luck_cycles.daewoon_table,
        *chart.luck_cycles.yearly_luck,
        *chart.luck_cycles.monthly_luck,
        *chart.luck_cycles.daily_luck,
    ]
    assert len(pillars) > 30
    labelled = 0
    for p in pillars:
        got = LC.yongsin_overflow_element(Stem(p.stem), Branch(p.branch), useful, unfavorable, dm)
        assert (got is not None) == (p.luck_label_code == "yongsin_overflow_luck"), p.ganji
        labelled += got is not None
    assert labelled >= 1  # 이 명식은 己丑 대운·丙午 세운이 태과 — 빈 비교가 아니다


# ── ② 횡재 택일 방위 — 세운·월운(기간 공통) + 일운(날짜별) ─────────────────────


def test_direction_fits_demotes_filled_favorable_direction() -> None:
    """겹쳐 든 희신 방위는 한신 수준(0.55)으로 내려가고 표지가 붙는다. 다른 방위는 그대로."""
    adjust = direction_luck_adjust(_FAV, [_layer("year", "丙午")], "己")
    base = {d.direction: d for d in direction_fits("水", _FAV)}
    got = {d.direction: d for d in direction_fits("水", _FAV, adjust)}
    assert base["남"].fit == 0.85 and base["남"].note == "희신"
    assert got["남"].fit == 0.55 and got["남"].note == "희신 · 이미 채워짐(세운 丙午)"
    assert got["남"].fit < DIRECTION_TOP_FIT  # 방위 줄 문턱 아래 — 앞세우지 않는다
    for name in ("중앙", "동", "북", "서"):
        assert got[name] == base[name]
    # 보정이 없으면(None·빈 결과) 종전 출력과 같다.
    assert direction_fits("水", _FAV, DirectionLuckAdjust()) == direction_fits("水", _FAV)


def test_windfall_select_adds_block_notes_and_day_lines(engine, composites) -> None:
    """2026-06 횡재 택일 — 세운 丙午(희신 태과)는 기간 공통 줄에, 일운 태과는 그날 줄에 실린다."""
    result = engine.select(
        EventKey.WINDFALL, composites, "2026-06-01", "2026-06-30",
        wealth_element="水", favorability=_FAV, top_n=30,
    )
    south = next(d for d in result.directions if d.direction == "남")
    assert "이미 채워짐(세운 丙午)" in south.note and south.fit < DIRECTION_TOP_FIT
    assert any("세운 丙午는 천간·지지가 모두 火(희신)" in n for n in result.direction_notes)
    assert result.direction_notes[-1].startswith("지금 먼저 볼 방위: 중앙(土 용신)")
    # 날짜별 줄 — 그날 운(세운·월운·일운)의 겹쳐 든 오행이 기간 공통과 다를 때만 붙는다.
    useful, unfavorable = role_sets(_FAV)
    day_by_key = {
        c.period_key: c for c in composites if c.level is CompositeLevel.DAY
    }
    natal = next(c for c in composites if c.level is CompositeLevel.NATAL)
    with_note = 0
    for cand in result.candidates:
        day = day_by_key[cand.date]
        day_adjust = direction_luck_adjust(
            _FAV, composite_layers(day, DAY_ACTION_LEVELS), natal.ganji.stem,
        )
        differs = day_adjust.filled_elements != frozenset({"火"})
        assert (cand.direction_note is not None) == differs, cand.date
        if cand.direction_note is not None:
            with_note += 1
            # 이 날은 火(세운)·土(일운)가 모두 채워졌다 — 방위마다 표지가 붙고, 근거는 그날 새로
            # 든 층(일운)만 적는다(세운 근거는 기간 공통 줄에 이미 있다).
            ganji = f"{day.ganji.stem}{day.ganji.branch}"
            assert cand.direction_note.startswith("이날 방위: ")
            assert f"중앙(용신 · 이미 채워짐(일운 {ganji}))" in cand.direction_note
            assert f"일운 {ganji}" in cand.direction_note
            assert "천간·지지가 모두 土(용신)이라 이 날에는" in cand.direction_note
            assert "세운 丙午는 천간·지지" not in cand.direction_note
    # 6월 한 달에는 土 간여지동 일진(戊辰·戊戌·己丑·己未)이 들어 있다 — 빈 비교가 아니다.
    assert with_note >= 1


def test_windfall_select_unchanged_without_overflow(engine, composites) -> None:
    """반례 — 水 용신·金 희신 명식에게 2026-06 은 세운·월운에 겹쳐 든 층이 없다: 공통 줄 없음."""
    fav = {"水": "용신", "金": "희신"}
    result = engine.select(
        EventKey.WINDFALL, composites, "2026-06-01", "2026-06-30",
        wealth_element="水", favorability=fav, top_n=30,
    )
    assert result.direction_notes == []
    assert result.directions == direction_fits("水", fav)
    assert result.directions[0].direction == "북"


# ── ③ 이사 8방위 — 대운·세운 ────────────────────────────────────────────────


def test_relocation_directions_use_daewoon_and_year(engine, composites) -> None:
    """이사 방위는 대운·세운만 본다 — 세운 丙午로 남(火 희신)이 뒤로 가고 근거 줄이 붙는다."""
    result = engine.select(
        EventKey.RELOCATION, composites, "2026-06-01", "2026-06-30",
        favorability=_FAV, stated_direction="남", top_n=30,
    )
    by_dir = {d.direction: d for d in result.directions}
    assert by_dir["남"].fit == 0.55 and by_dir["남"].note == "희신 · 이미 채워짐(세운 丙午)"
    assert by_dir["남서"].fit == 1.0 and by_dir["북동"].fit == 1.0  # 용신 土 — 종전 그대로
    assert by_dir["북"].fit == 0.15 and by_dir["북"].note == "구신"  # 기·구신 — 종전 그대로
    assert [d.direction for d in result.directions[:2]] == ["남서", "북동"]
    # 표지가 붙은 용·희신 방위는 같은 적합도의 한신 방위보다 앞에 온다.
    order = [d.direction for d in result.directions]
    assert order.index("남") < order.index("서")
    assert result.direction_notes == [
        "세운 丙午는 천간·지지가 모두 火(희신)이라 이 해에는 火 기운이 이미 넘치게 들어와 있다 — "
        "남 방위는 지금 더 보탤 필요가 적어 뒤로 둔다.",
        "지금 먼저 볼 방위: 남서·북동(土 용신).",
    ]
    # 지정 방위 '남' — 희신 방위지만 지금은 채워져 있다고 말하고, 유리한 방위 꼬리에서 뺀다.
    stated = next(c for c in result.cautions if c.startswith("지정 방위 남"))
    assert "희신 방위지만 이미 채워짐(세운 丙午)" in stated
    assert stated.endswith("유리한 방위: 남서, 북동.")
    # 이사 방위는 일운을 보지 않는다 — 날짜별 방위 줄이 없다.
    assert all(c.direction_note is None for c in result.candidates)


def test_relocation_directions_unchanged_without_overflow(engine, composites) -> None:
    """반례 — 火가 한신인 역할 맵이면 같은 기간에도 보정이 없다(종전 출력)."""
    fav = {"土": "용신", "金": "희신", "火": "한신", "木": "기신", "水": "구신"}
    result = engine.select(
        EventKey.RELOCATION, composites, "2026-06-01", "2026-06-30",
        favorability=fav, stated_direction="남", top_n=5,
    )
    assert result.direction_notes == []
    assert next(d for d in result.directions if d.direction == "남").note == "한신"
    stated = next(c for c in result.cautions if c.startswith("지정 방위 남"))
    assert "무난(특별한 유불리 약함)" in stated and "이미 채워짐" not in stated


# ── ④ 오행 보완 방향 첨언 — 자리(대운·세운) / 움직임(세운·월운) ────────────────


def test_note_without_luck_context_is_unchanged() -> None:
    """보정 인자를 주지 않으면 종전 출력 그대로다(시점 보정 줄 없음)."""
    note = build_yongsin_direction_note(_FAV, "S")
    assert note is not None and note.luck_lines == []
    text = "\n".join(format_yongsin_direction_lines(note))
    assert "[시점 보정]" not in text and "이미 채워짐" not in text
    assert "- 희신 火 → 남 (보완 방향·보조)" in text


def test_note_same_result_in_both_horizons_gives_one_first_line() -> None:
    """세운이 겹쳐 든 층이면 두 범위 결과가 같다 — '지금 먼저 볼 방위' 한 줄."""
    placement = direction_luck_adjust(
        _FAV, [_layer("daewoon", "壬辰"), _layer("year", "丙午")], "己",
    )
    moment = direction_luck_adjust(_FAV, [_layer("year", "丙午"), _layer("month", "庚子")], "己")
    note = build_yongsin_direction_note(_FAV, "S", placement=placement, moment=moment)
    assert note is not None
    text = "\n".join(format_yongsin_direction_lines(note))
    assert "- 희신 火 → 남 (보완 방향·보조 · 지금은 이미 채워짐(세운 丙午))" in text
    assert "- 용신 土 → 남서·북동 (보완 방향·우선)" in text  # 겹쳐 들지 않은 용신은 그대로
    assert "남 火(희신) — 보완 방향·보조 · 지금은 이미 채워짐(세운 丙午)" in text  # 질문한 방향 줄
    assert note.luck_lines == [
        "세운 丙午는 천간·지지가 모두 火(희신)이라 이 해에는 火 기운이 이미 넘치게 들어와 있다 — "
        "남 방위는 지금 더 보탤 필요가 적어 뒤로 둔다.",
        "지금 먼저 볼 방위: 남서·북동(土 용신).",
    ]
    assert "피할" not in text and "흉방" not in text


def test_note_splits_lines_when_horizons_differ() -> None:
    """월운만 겹쳐 든 달 — 오래 두는 자리는 그대로, 그때그때 움직임만 순서가 바뀐다."""
    placement = direction_luck_adjust(
        _FAV, [_layer("daewoon", "壬辰"), _layer("year", "丁未")], "己",
    )
    moment = direction_luck_adjust(_FAV, [_layer("year", "丁未"), _layer("month", "丙午")], "己")
    note = build_yongsin_direction_note(_FAV, placement=placement, moment=moment)
    assert note is not None
    assert note.luck_lines == [
        "월운 丙午는 천간·지지가 모두 火(희신)이라 이 달에는 火 기운이 이미 넘치게 들어와 있다 — "
        "남 방위는 지금 더 보탤 필요가 적어 뒤로 둔다.",
        "오래 두는 자리(이사·책상·침대)는 대운·세운 기준 — "
        "먼저 볼 방위: 남서·북동(土 용신), 남(火 희신).",
        "그때그때 움직임(외출·만남·여행)은 세운·월운 기준 — 먼저 볼 방위: 남서·북동(土 용신).",
    ]


def test_note_says_order_holds_when_nothing_overflows() -> None:
    """겹쳐 든 층이 없으면 살펴본 운과 '위 순서 그대로' 한 줄만 싣는다(표지 없음)."""
    placement = direction_luck_adjust(
        _FAV, [_layer("daewoon", "壬辰"), _layer("year", "丁未")], "己",
    )
    moment = direction_luck_adjust(_FAV, [_layer("year", "丁未"), _layer("month", "己酉")], "己")
    note = build_yongsin_direction_note(_FAV, placement=placement, moment=moment)
    assert note is not None
    assert note.luck_lines == [
        "지금 운(대운 壬辰·세운 丁未·월운 己酉)에는 용·희신 오행이 천간·지지에 겹쳐 든 층이 없다 — "
        "위 순서 그대로 본다."
    ]
    assert "이미 채워짐" not in "\n".join(format_yongsin_direction_lines(note))


def test_all_favorable_filled_says_little_to_add() -> None:
    """용신·희신이 모두 겹쳐 든 시기 — 방위로 더 보탤 것이 적다고 말한다(방위를 지어내지 않는다)."""
    adjust = direction_luck_adjust(
        _FAV, [_layer("daewoon", "己丑"), _layer("year", "丙午")], "己",
    )
    assert adjust.filled_elements == frozenset({"土", "火"})
    lines = adjust_note_lines(adjust, _FAV, load_direction_rules())
    assert lines[-1].startswith("지금 용·희신 오행이 모두 운에 넘치게 들어온 시기라")
    assert horizon_note_lines(DirectionLuckAdjust(), DirectionLuckAdjust(), _FAV, {}) == []


def test_instruction_tells_llm_to_follow_luck_lines() -> None:
    """지시문 ⑦ — 시점 보정 줄의 순서를 따르고, 채워진 방위를 '피할 방향'이라고 하지 않는다."""
    assert "⑦[시점 보정] 줄이 있으면" in YONGSIN_DIRECTION_INSTRUCTION
    assert "'피할 방향'·'나쁜 방향'이라고 하지 않는다" in YONGSIN_DIRECTION_INSTRUCTION


def test_current_luck_layers_by_scope(chart) -> None:
    """기준일의 운 층 — 자리는 대운·세운, 움직임은 세운·월운(절기월)."""
    today = date(2026, 12, 10)
    assert [(x.level, x.ganji) for x in current_luck_layers(chart, today, PLACEMENT_LEVELS)] == [
        ("daewoon", "壬辰"), ("year", "丙午"),
    ]
    assert [(x.level, x.ganji) for x in current_luck_layers(chart, today, MOMENT_LEVELS)] == [
        ("year", "丙午"), ("month", "庚子"),
    ]
    # 입춘 전(2027-01-20)은 아직 丙午 세운·辛丑 월운이다.
    early = current_luck_layers(chart, date(2027, 1, 20), MOMENT_LEVELS)
    assert [(x.level, x.ganji) for x in early] == [("year", "丙午"), ("month", "辛丑")]


def test_day_line_when_only_day_overflows(engine, composites) -> None:
    """일운만 겹쳐 든 날(세운·월운은 해당 없음) — 그날 줄에 표지와 일운 근거가 실린다."""
    # 土 용신·金 희신: 2026-06 의 세운 丙午·월운은 해당 없음, 土·金 간여지동 일진만 겹쳐 든다.
    fav = {"土": "용신", "金": "희신", "火": "한신", "木": "기신", "水": "구신"}
    result = engine.select(
        EventKey.WINDFALL, composites, "2026-06-01", "2026-06-30",
        wealth_element="水", favorability=fav, top_n=30,
    )
    assert result.direction_notes == []  # 기간 공통 보정 없음
    noted = [c for c in result.candidates if c.direction_note is not None]
    assert noted
    seen: set[str] = set()
    for cand in noted:
        # 그날 일운이 겹쳐 가져온 오행(土 용신 또는 金 희신)이 근거로 실리고, 그 방위는 표지가
        # 붙거나 방위 줄에서 빠진다(문턱 아래).
        note = cand.direction_note or ""
        assert note.startswith("이날 방위: ") and f"일운 {cand.ganji}" in note
        if "모두 土(용신)이라 이 날에는" in note:
            seen.add("土")
            assert "중앙(용신)" not in note  # 채워진 방위를 표지 없이 앞세우지 않는다
        else:
            seen.add("金")
            assert "모두 金(희신)이라 이 날에는" in note
            assert note.startswith("이날 방위: 중앙(용신) — ")  # 남은 용신 방위가 앞
    assert seen == {"土", "金"}  # 6월에는 두 경우가 모두 들어 있다
    # 조사 — 받침 있는 지지(申)는 '은', 없는 지지(午)는 '는'.
    assert any("일운 庚申은 천간·지지" in (c.direction_note or "") for c in noted)
