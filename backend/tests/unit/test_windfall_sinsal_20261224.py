"""12신살 관점의 로또 풀이 — 일지 기준 천살 대운·반안살 방향·망신 달(2026-12-24 데굴님 제공 풀이).

SSOT: doc/v2_2/WINDFALL_SIGNAL_REVIEW.md §12. 반례가 있는 단언만 둔다. 픽스처는 조건으로 탐색한
합성 명식이다.
"""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services.manse_service import calculate
from saju_engines import daily_flow_brief as fb
from saju_engines import daily_ilju_fortune as v1
from saju_engines import period_v2_config
from saju_engines import windfall_condition as wc
from saju_engines import windfall_sinsal as ws
from saju_engines.dictionaries import WindfallConditionTextFile, _lint_windfall_condition_text
from saju_engines.pattern_transit import daewoon_ganji_by_year
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result

_TEXT_FILE = (
    Path(wc.__file__).resolve().parents[3] / "dictionaries" / "interpretations"
    / "windfall_condition_text.json"
)
# 丙寅 甲午 丁未 庚戌 — 일지 未(亥卯未): 천살 戌·반안살 辰·망신살 寅, 대운 戊戌 2018–2028.
_IN = ("1986-07-02", "21:30", "male")
# 辛酉 辛卯 乙未 丁丑 — 일지 未: 천살 대운 戊戌 은 2047년(66세)부터.
_AHEAD = ("1981-03-18", "03:30", "female")
# 庚申 丁亥 己亥 己巳 — 일지 亥: 순행이라 戌 대운이 105세에 온다(100세 안에 없음).
_NONE = ("1980-11-22", "09:40", "male")
#: 2027년 월운 간지(양력 달 라벨 → 그 달에 시작하는 월운).
_MONTHS_2027 = dict(zip(
    (f"2027-{m:02d}" for m in range(1, 13)),
    ("辛丑", "壬寅", "癸卯", "甲辰", "乙巳", "丙午",
     "丁未", "戊申", "己酉", "庚戌", "辛亥", "壬子"),
    strict=True,
))


def _chart(spec: tuple[str, str, str]) -> ManseV2Result:
    d, hhmm, gender = spec
    y, m, dd = (int(x) for x in d.split("-"))
    hh, mm = (int(x) for x in hhmm.split(":"))
    return calculate(BirthInput(
        birth_date=date(y, m, dd), birth_time=time(hh, mm), birth_place_name="서울",
        gender=gender,
    ))


@pytest.fixture(scope="module")
def text() -> dict[str, str]:
    return wc.load_windfall_condition_text()


# ── 판정 표 ──────────────────────────────────────────────────────────────────

@pytest.mark.parametrize(("day", "daewoon", "direction", "month", "month_no"), [
    ("寅", "丑", "未", "巳", 5), ("午", "丑", "未", "巳", 5), ("戌", "丑", "未", "巳", 5),
    ("申", "未", "丑", "亥", 11), ("子", "未", "丑", "亥", 11), ("辰", "未", "丑", "亥", 11),
    ("巳", "辰", "戌", "申", 8), ("酉", "辰", "戌", "申", 8), ("丑", "辰", "戌", "申", 8),
    ("亥", "戌", "辰", "寅", 2), ("卯", "戌", "辰", "寅", 2), ("未", "戌", "辰", "寅", 2),
])
def test_sinsal_branches_follow_the_day_branch_trine(
    day: str, daewoon: str, direction: str, month: str, month_no: int,
) -> None:
    dw, dr, mo = ws.sinsal_branches(Branch(day))
    assert (dw.value, dr.value, mo.value) == (daewoon, direction, month)
    assert ws.month_no_of(mo) == month_no


def test_month_no_wraps_at_the_year_end() -> None:
    assert ws.month_no_of(Branch("子")) == 12
    assert ws.month_no_of(Branch("丑")) == 1


# ── 천살 대운 안 / 앞으로 옴 / 판정 없음 ───────────────────────────────────────

def test_in_state_when_the_asked_years_fall_in_the_cheonsal_daewoon() -> None:
    r = _chart(_IN)
    view = ws.windfall_sinsal_view(r, [2026, 2027], daewoon_ganji_by_year(r), _MONTHS_2027)
    assert view is not None
    assert (view.state, view.daewoon_ganji, view.daewoon_span) == ("in", "戊戌", "2018–2028년")
    assert (view.day_branch, view.trine) == ("未", "亥卯未")
    assert (view.direction_branch, view.direction_ko) == ("辰", "동남동")
    assert (view.month_branch, view.month_no) == ("寅", 2)
    assert view.months == ["2027-02"]  # 월운 지지 寅 — 한 해에 한 달


def test_months_outside_the_daewoon_are_not_listed() -> None:
    """망신 달이어도 그 해가 천살 대운이 아니면 적지 않는다(대운이 2028년에 끝난다)."""
    r = _chart(_IN)
    months = {"2027-02": "壬寅", "2029-02": "丙寅"}
    view = ws.windfall_sinsal_view(r, [2027, 2029], daewoon_ganji_by_year(r), months)
    assert view is not None and view.months == ["2027-02"]


def test_ahead_state_names_the_coming_daewoon() -> None:
    r = _chart(_AHEAD)
    view = ws.windfall_sinsal_view(r, [2026, 2027], daewoon_ganji_by_year(r), _MONTHS_2027)
    assert view is not None
    assert (view.state, view.daewoon_ganji, view.daewoon_start_age) == ("ahead", "戊戌", 66)
    assert view.months == []  # 아직 오지 않은 대운 — 질문 기간의 달을 고르지 않는다


def test_no_view_when_the_daewoon_is_past_or_beyond_the_age_limit() -> None:
    """지나간 대운·100세 안에 없는 대운은 줄을 싣지 않는다(부재 선언 금지 — 말하지 않는다)."""
    none = _chart(_NONE)
    assert ws.windfall_sinsal_view(none, [2026], daewoon_ganji_by_year(none)) is None
    passed = _chart(_IN)  # 戊戌 대운은 2028년에 끝난다
    assert ws.windfall_sinsal_view(passed, [2040, 2041], daewoon_ganji_by_year(passed)) is None
    # 반례 — 같은 명식도 대운 안의 해를 물으면 판정이 선다.
    assert ws.windfall_sinsal_view(passed, [2027], daewoon_ganji_by_year(passed)) is not None


# ── 블록 줄 ──────────────────────────────────────────────────────────────────

def test_block_appends_the_sinsal_lines_after_the_rule(text: dict[str, str]) -> None:
    r = _chart(_IN)
    block = wc.windfall_condition_block(r, [2026, 2027], daewoon_ganji_by_year(r))
    assert block.index(text["rule"]) < block.index(text["sinsal_header"])
    assert block[-1] == text["sinsal_rule"]
    joined = "\n".join(block)
    assert joined.count(ws.HEADER_MARK) == 1
    assert "- 천살 대운: 戊戌(2018–2028년 · 32세부터)" in joined
    assert "- 구입 방향: 사는 곳에서 동남동쪽(辰 방향 · 반안살)" in joined
    # 달을 묻지 않은 질문 — 달 라벨 없이 해마다의 달로 적는다.
    assert "- 망신 달: 해마다 월운 지지가 寅인 달(양력 2월 초부터 한 달)" in joined


def test_block_lists_the_month_labels_when_months_are_asked() -> None:
    r = _chart(_IN)
    block = "\n".join(wc.windfall_condition_block(
        r, [2026, 2027], daewoon_ganji_by_year(r), months=_MONTHS_2027,
    ))
    assert "- 망신 달: 2027-02(월운 지지 寅)" in block
    assert block.count(ws.MONTH_MARK) == 1
    row = next(x for x in block.splitlines() if x.startswith("- 2027-02 "))
    assert row.endswith(ws.MONTH_MARK)


def test_ahead_block_does_not_claim_the_current_period(text: dict[str, str]) -> None:
    r = _chart(_AHEAD)
    block = "\n".join(wc.windfall_condition_block(
        r, [2026, 2027], daewoon_ganji_by_year(r), months=_MONTHS_2027,
    ))
    assert "- 천살 대운: 戊戌(2047–2057년 · 66세부터)" in block
    assert "- 그 대운의 구입 방향: 사는 곳에서 동남동쪽(辰 방향 · 반안살)" in block
    assert text["sinsal_in"] not in block
    assert ws.MONTH_MARK not in block  # 달 표지는 천살 대운 안에서만


def test_block_without_a_view_is_unchanged(text: dict[str, str]) -> None:
    r = _chart(_NONE)
    block = wc.windfall_condition_block(r, [2026, 2027], daewoon_ganji_by_year(r))
    assert block[-1] == text["rule"]
    assert ws.HEADER_MARK not in "\n".join(block)


def test_natal_only_section_skips_the_lines_unless_asked() -> None:
    """원국 전용(period=False)에는 싣지 않는다. 날을 고르는 채팅 질문만 sinsal=True 로 싣는다."""
    r = _chart(_IN)
    dw = daewoon_ganji_by_year(r)
    assert ws.HEADER_MARK not in "\n".join(wc.windfall_condition_block(r, [2026], dw, period=False))
    day_level = "\n".join(wc.windfall_condition_block(r, [2026], dw, period=False, sinsal=True))
    assert day_level.count(ws.HEADER_MARK) == 1
    assert "- 구입 방향: 사는 곳에서 동남동쪽" in day_level
    assert "\n대운 " not in day_level and "\n세운 " not in day_level  # 대운·세운 줄은 그대로 생략


# ── 달 등급은 그대로 ─────────────────────────────────────────────────────────

def test_month_mark_does_not_change_the_grades(monkeypatch: pytest.MonkeyPatch) -> None:
    r = _chart(_IN)
    dw = daewoon_ganji_by_year(r)
    on = wc.windfall_condition_months(r, _MONTHS_2027, dw)
    assert [m.label for m in on if m.sinsal_mark] == ["2027-02"]
    monkeypatch.setattr(period_v2_config, "WINDFALL_SINSAL_ENABLED", False)
    off = wc.windfall_condition_months(r, _MONTHS_2027, dw)
    assert not any(m.sinsal_mark for m in off)
    assert [(m.label, m.grade, m.notes) for m in on] == [(m.label, m.grade, m.notes) for m in off]
    # '달 고르기' 줄도 같다 — 표지는 달 줄 끝에만 붙는다.
    pick_on = next(x for x in wc.windfall_month_lines(on) if x.startswith(wc.MONTH_PICK_MARK))
    pick_off = next(x for x in wc.windfall_month_lines(off) if x.startswith(wc.MONTH_PICK_MARK))
    assert pick_on == pick_off


def test_flag_off_removes_lines_and_daily_line(
    monkeypatch: pytest.MonkeyPatch, text: dict[str, str],
) -> None:
    monkeypatch.setattr(period_v2_config, "WINDFALL_SINSAL_ENABLED", False)
    r = _chart(_IN)
    block = wc.windfall_condition_block(r, [2026, 2027], daewoon_ganji_by_year(r))
    assert block[-1] == text["rule"]
    assert ws.daily_month_condition_lines(Stem("乙"), Branch("寅"), text) == []


# ── 오늘의 운세 이번 달 패널 조건 줄 ──────────────────────────────────────────

def test_daily_condition_line_names_the_iljus_daewoon_and_direction(text: dict[str, str]) -> None:
    (line,) = ws.daily_month_condition_lines(Stem("乙"), Branch("寅"), text)
    assert line.startswith("을해·을묘·을미 일주이고 지금 대운의 지지가 술(戌)인 분이라면,")
    assert "집에서 동남동쪽 판매점에서 소액으로만" in line
    assert "{" not in line
    # 반례 — 음양이 맞지 않는 일간(甲 은 亥·卯·未 일주가 없다)·망신 달이 아닌 달에는 없다.
    assert ws.daily_month_condition_lines(Stem("甲"), Branch("寅"), text) == []
    assert ws.daily_month_condition_lines(Stem("乙"), Branch("卯"), text) == []


def test_daily_condition_lines_stand_only_in_four_months(text: dict[str, str]) -> None:
    hits = {
        (b.value, s.value)
        for b in Branch for s in Stem
        if ws.daily_month_condition_lines(s, b, text)
    }
    assert {b for b, _s in hits} == {"寅", "巳", "申", "亥"}
    assert len(hits) == 20  # 달마다 음양이 맞는 다섯 일간


def test_month_panel_carries_the_condition_line_in_the_mangsin_month() -> None:
    """패널은 응답 직전에 현재 사전으로 만든다 — 寅월(2027-02)에 음간 탭에만 한 줄."""
    templates, brief = v1.load_daily_dicts().templates, fb.load_flow_brief()
    feb = fb.build_current_panels(v1.build_day_context(date(2027, 2, 10)), templates, brief)
    by_stem = {row.day_stem_ko: row.conditions for row in feb["month_flow"]}
    assert len(by_stem["을"]) == 1 and "을해·을묘·을미" in by_stem["을"][0]
    assert by_stem["갑"] == []
    dec = fb.build_current_panels(v1.build_day_context(date(2026, 12, 24)), templates, brief)
    assert all(row.conditions == [] for row in dec["month_flow"])  # 子월 — 없음


# ── 사전 lint ────────────────────────────────────────────────────────────────

def _doc() -> dict:
    return json.loads(_TEXT_FILE.read_text(encoding="utf-8"))


def _mutate(doc: dict, item_id: str, new_text: str) -> dict:
    for it in doc["items"]:
        if it["id"] == item_id:
            it["text"] = new_text
    return doc


def test_dictionary_passes_lint_with_the_sinsal_items() -> None:
    doc = _doc()
    assert doc["version"] == "1.2.0"
    assert _lint_windfall_condition_text(WindfallConditionTextFile.model_validate(doc)) == []


@pytest.mark.parametrize(("item_id", "bad_text", "needle"), [
    ("sinsal_month", "풀이대로면 이 달에 당첨된다고 본다", "당첨 가능성"),
    ("sinsal_direction", "이 방향에서 사면 반드시 된다", "반드시"),
    ("sinsal_daily_month", "{iljus} 일주라면 {direction}쪽에서 사 보세요.", "자리표"),
    ("sinsal_daily_month", "{iljus} 일주, 대운 지지 {daewoon}인 분은 {direction}쪽이다.", "해요체"),
])
def test_lint_rejects_assertive_or_broken_sinsal_text(
    item_id: str, bad_text: str, needle: str,
) -> None:
    doc = _mutate(_doc(), item_id, bad_text)
    errors = _lint_windfall_condition_text(WindfallConditionTextFile.model_validate(doc))
    assert any(item_id in e and needle in e for e in errors), errors


# ── 리포트 배선(섹션 본문으로 확인 — LLM 미호출) ──────────────────────────────

def _report_bodies(
    product: str, spec3: tuple[str, str, str], topic: str | None = None,
) -> dict[str, str]:
    """리포트 상품 하나의 섹션 번호 → LLM 입력 본문(계획 단계)."""
    from saju_api.services import report_service as report_svc
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    d, hhmm, gender = spec3
    y, m, dd = (int(x) for x in d.split("-"))
    hh, mm = (int(x) for x in hhmm.split(":"))
    spec = ReportSpec(
        product_code=product,
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start="2026-12-01", end="2031-12-31"),
    )
    birth = BirthInput(
        calendar_type="solar", birth_date=date(y, m, dd), birth_time=time(hh, mm),
        birth_place_name="서울", gender=gender,
    )
    return {
        c.section_id: c.body_prompt
        for c in report_svc.plan_report(birth, spec, date(2026, 12, 24))
    }


def test_wealth_theme_sections_carry_the_sinsal_lines() -> None:
    """재물 테마의 운 구간 섹션 — 횡재 조건 블록이 실리는 곳에 같이 실린다(달 표지는 채팅 전용)."""
    bodies = _report_bodies("RPT_FOCUS", _IN, topic="wealth")
    hit = sorted(sid for sid, body in bodies.items() if ws.HEADER_MARK in body)
    assert hit == sorted(sid for sid, body in bodies.items() if wc.HEADER_MARK in body)
    assert hit  # 블록이 실리는 섹션이 있다
    for sid in hit:
        assert bodies[sid].count(ws.HEADER_MARK) == 1
        assert "- 구입 방향: 사는 곳에서 동남동쪽(辰 방향 · 반안살)" in bodies[sid]
        assert ws.MONTH_MARK not in bodies[sid]


def test_full_report_natal_section_does_not_carry_the_sinsal_lines() -> None:
    """총운 F-06c 는 원국 전용 섹션이라 대운에 기대는 이 줄을 싣지 않는다."""
    bodies = _report_bodies("RPT_FULL", _IN)
    assert wc.HEADER_MARK in bodies["F-06c"]
    assert all(ws.HEADER_MARK not in body for body in bodies.values())


def test_report_of_a_chart_without_a_view_carries_no_lines() -> None:
    bodies = _report_bodies("RPT_FOCUS", _NONE, topic="wealth")
    assert any(wc.HEADER_MARK in body for body in bodies.values())
    assert all(ws.HEADER_MARK not in body for body in bodies.values())
