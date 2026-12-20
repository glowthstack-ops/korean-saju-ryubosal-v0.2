"""횡재 조건 대조 층 — 원국 조건·감당 대운·유입·계기·주의, 그리고 신강 판정 교정(2026-12-20).

SSOT: doc/v2_2/EXTERNAL_TEXT_GAP_LOTTO_LECTURE.md. 반례가 있는 단언만 둔다.
픽스처는 조건으로 탐색한 합성 명식이다(1984-10-31 은 `test_wealth_capacity` 의 구조 검출 사례).
"""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services import report_service as report_svc
from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config
from saju_engines import windfall_condition as wc
from saju_engines.dictionaries import (
    WINDFALL_CONDITION_TEXT_IDS,
    WindfallConditionTextFile,
    _lint_windfall_condition_text,
)
from saju_engines.pattern_transit import daewoon_ganji_by_year
from saju_engines.wealth_capacity import _is_strong, analyze_wealth_capacity
from saju_engines.windfall_lens import BODY_NEUTRAL, BODY_STRONG, BODY_WEAK
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.manse_result import ManseV2Result

_TEXT_FILE = (
    Path(wc.__file__).resolve().parents[3] / "dictionaries" / "interpretations"
    / "windfall_condition_text.json"
)


def _chart(d: str, hhmm: str, gender: str = "male") -> ManseV2Result:
    y, m, dd = (int(x) for x in d.split("-"))
    hh, mm = (int(x) for x in hhmm.split(":"))
    return calculate(BirthInput(
        birth_date=date(y, m, dd), birth_time=time(hh, mm), birth_place_name="서울",
        gender=gender,
    ))


# 己未 丙子 乙亥 辛巳 — 乙 일간 신강: 편재 연간 己·연지 未, 편인 월지 子(세 조건 모두 갖춤).
_FULL = ("1980-01-03", "10:00")
# 甲子 甲戌 戊戌 壬戌 — 戊 일간 태신강: 편재 시간 壬, 편인 없음(정인 丁이 지장간에만).
_NO_PYEONIN = ("1984-10-31", "20:00")
# 乙巳 戊寅 甲辰 甲戌 — 甲 일간(재성 土): 원국 辰戌 충이 곧 편재끼리의 충이자 창고 충.
_EARTH = ("1965-02-19", "21:00")
# 庚午 癸未 辛巳 辛卯 — 辛 일간(재성 木): 원국 卯·未 + 세운 亥(2031) = 재성국 완성.
_TRINE = ("1990-07-15", "06:30", "female")
# 丁巳 癸卯 壬戌 乙巳 — 壬 일간 신약: 대운 戊戌(받침 없음) → 丁酉(지지 정인).
_WEAK = ("1977-03-06", "10:00")
# 戊辰 癸亥 辛巳 乙未 — 辛 일간 중화신약: 대운 己未(천간·지지 편인).
_WEAK_BOTH = ("1988-11-22", "14:00", "female")
# 庚戌 己卯 壬子 戊申 — 壬 일간: 편재(丙) 없음·정재(丁)만 지장간에.
_JEONGJAE_ONLY = ("1970-04-02", "17:30")
# 己酉 丙子 辛巳 戊子 — 辛 일간: 편재(乙)·정재(甲) 글자 없음.
_NO_WEALTH = ("1970-01-01", "00:30")
# 庚戌 戊寅 丁丑 戊申 — 丁 일간 중화(강신 게이트 미통과) → 중화.
_NEUTRAL = ("1970-02-26", "16:30")
# 庚戌 戊寅 癸亥 乙卯 — 癸 일간 신약인데 강신 게이트는 통과(종전에는 신왕임재로 판정됐다).
_WEAK_GATE = ("1970-02-12", "06:30")
# 庚戌 壬午 癸未 丁巳 — 癸 일간: 시간 丁 편재(丁癸는 충 쌍이지만 일간의 극은 재성의 정의다).
_DM_CONTROL = ("1970-07-02", "10:30")


def _block(fixture: tuple[str, ...], years: list[int], **kw: bool) -> list[str]:
    r = _chart(*fixture)
    return wc.windfall_condition_block(r, years, daewoon_ganji_by_year(r), **kw)


def _line(lines: list[str], head: str) -> str:
    hit = [ln for ln in lines if ln.startswith(head)]
    assert len(hit) == 1, (head, lines)
    return hit[0]


# ── 사전 ─────────────────────────────────────────────────────────────


def test_dictionary_ids_and_lint() -> None:
    doc = json.loads(_TEXT_FILE.read_text(encoding="utf-8"))
    assert _lint_windfall_condition_text(WindfallConditionTextFile.model_validate(doc)) == []
    assert set(wc.load_windfall_condition_text()) == set(WINDFALL_CONDITION_TEXT_IDS)
    assert all(it["reviewed"] is False for it in doc["items"])


@pytest.mark.parametrize("bad", ["당첨", "큰돈", "횡재운이 없", "논하기 어렵"])
def test_lint_rejects_assertion_and_absence_words(bad: str) -> None:
    """확정 어휘와 '기회가 없다'로 읽히는 낱말은 규칙 문장 밖에서 막는다."""
    doc = json.loads(_TEXT_FILE.read_text(encoding="utf-8"))
    for it in doc["items"]:
        if it["id"] == "pi_none":
            it["text"] += f" {bad}"
    errors = _lint_windfall_condition_text(WindfallConditionTextFile.model_validate(doc))
    assert any("pi_none" in e and bad in e for e in errors)
    # 반례: 규칙 문장은 '확정이 아니다'처럼 부정문으로 쓰므로 검사하지 않는다.
    doc = json.loads(_TEXT_FILE.read_text(encoding="utf-8"))
    assert "당첨" in next(it["text"] for it in doc["items"] if it["id"] == "rule")


def test_lint_requires_exact_id_coverage() -> None:
    doc = json.loads(_TEXT_FILE.read_text(encoding="utf-8"))
    doc["items"] = [it for it in doc["items"] if it["id"] != "caution_earth"]
    errors = _lint_windfall_condition_text(WindfallConditionTextFile.model_validate(doc))
    assert any("caution_earth" in e for e in errors)


# ── 신강 판정 교정 ───────────────────────────────────────────────────


@pytest.mark.parametrize(("band", "gate", "strong"), [
    ("신약", True, False),  # 종전에는 게이트 통과만으로 신강이었다
    ("태신약", True, False),
    ("중화신약", True, False),
    ("중화", True, True),  # 중화 밴드는 게이트로 가른다(종전과 같다)
    ("중화", False, False),
    ("중화신강", False, True),
    ("신강", False, True),
    ("태신강", True, True),
])
def test_is_strong_gate_is_only_a_minimum_condition(band: str, gate: bool, strong: bool) -> None:
    assert _is_strong(band, gate) is strong


def test_weak_band_chart_no_longer_holds_wealth_through_the_gate() -> None:
    """신약 밴드 + 강신 게이트 통과 명식 — 재성이 있어도 신왕임재가 서지 않는다."""
    r = _chart(*_WEAK_GATE)
    strength = r.force_analysis.strength
    assert strength.band == "신약" and strength.strong_chart_gate["passed"] is True
    cap = analyze_wealth_capacity(r)
    assert (cap.visible_wealth_stem or cap.wealth_rooted) and not cap.body_can_hold
    assert "신왕임재(재성 감당)" not in cap.flags and cap.capacity_band != "strong"
    natal = wc.windfall_condition_natal(r)
    assert natal is not None and natal.body == BODY_WEAK
    # 반례: 신강 밴드 명식은 그대로 신왕임재다.
    assert analyze_wealth_capacity(_chart(*_NO_PYEONIN)).body_can_hold


# ── 원국 조건 ────────────────────────────────────────────────────────


def test_natal_all_three_conditions_met() -> None:
    natal = wc.windfall_condition_natal(_chart(*_FULL))
    assert natal is not None and natal.body == BODY_STRONG
    assert natal.pyeonjae_surface == ["연간 己", "연지 未"]
    assert natal.pyeonin_surface == ["월지 子"]
    line = wc.windfall_condition_natal_line(natal)
    assert line.count("(갖춤)") == 3
    assert "강약 신강" in line and "유리한 방향으로 쓰이기 쉽다" in line  # 재성 土 = 희신


def test_natal_without_pyeonin_states_the_fact_only() -> None:
    """편인이 없으면 사실만 적는다 — 정인이 있으면 그 자리를 밝힌다."""
    natal = wc.windfall_condition_natal(_chart(*_NO_PYEONIN))
    assert natal is not None and not natal.has_pyeonin and natal.jeongin_seats
    assert natal.pyeonjae_surface == ["시간 壬"] and natal.pyeonjae_hidden == ["연지 子 지장간 壬"]
    line = wc.windfall_condition_natal_line(natal)
    assert "③ 편인 — 정인 월지 戌 지장간 丁" in line
    assert "원국에 편인은 없고 정인이 있다" in line and line.count("(갖춤)") == 2
    for banned in ("횡재운이 없", "논하기 어렵", "안 된다"):
        assert banned not in line


def test_natal_jeongjae_only_and_no_wealth() -> None:
    only = wc.windfall_condition_natal(_chart(*_JEONGJAE_ONLY))
    assert only is not None and not only.has_pyeonjae and only.jeongjae_seats
    line = wc.windfall_condition_natal_line(only)
    assert "② 편재 — 정재 " in line and "꾸준히 모으는 쪽에 맞는 구성" in line
    assert "재성은 도움이 되는 오행" not in line and "부담이 되는 오행" not in line  # 편재가 없다
    none = wc.windfall_condition_natal(_chart(*_NO_WEALTH))
    assert none is not None and not none.has_pyeonjae and not none.jeongjae_seats
    assert "원국에 편재·정재 글자가 없다" in wc.windfall_condition_natal_line(none)


def test_natal_body_three_ways() -> None:
    assert wc.windfall_condition_natal(_chart(*_NEUTRAL)).body == BODY_NEUTRAL
    weak_line = wc.windfall_condition_natal_line(wc.windfall_condition_natal(_chart(*_WEAK)))
    assert "인성·비겁이 드는 대운에 감당할 힘이 선다" in weak_line
    neutral_line = wc.windfall_condition_natal_line(wc.windfall_condition_natal(_chart(*_NEUTRAL)))
    assert "한쪽으로 치우치지 않는다" in neutral_line
    assert "인성·비겁이 드는 대운" not in neutral_line


def test_natal_wealth_clash_and_earth_storage_note() -> None:
    natal = wc.windfall_condition_natal(_chart(*_EARTH))
    assert natal is not None
    assert natal.natal_conflicts == ["원국 일지 辰 × 원국 시지 戌(편재) 충"]
    assert natal.natal_earth_clash is True
    line = wc.windfall_condition_natal_line(natal)
    assert "타고난 재성이 흔들리는 구성" in line and "창고가 열리는 계기이기도 하다" in line
    # 반례: 재성이 土가 아닌 명식의 천간 충에는 창고 문장이 붙지 않는다.
    other = wc.windfall_condition_natal(_chart(*_WEAK))
    assert other.natal_conflicts == ["원국 월간 癸 × 원국 연간 丁(정재) 충"]
    assert other.natal_earth_clash is False
    assert "창고가 열리는 계기" not in wc.windfall_condition_natal_line(other)


def test_day_master_controlling_wealth_is_not_a_clash() -> None:
    """丁癸는 천간충 쌍이지만 일간이 재성 천간을 극하는 것은 재성의 정의다 — 세지 않는다."""
    natal = wc.windfall_condition_natal(_chart(*_DM_CONTROL))
    assert natal is not None and "시간 丁" in natal.pyeonjae_surface
    assert natal.natal_conflicts == []


def test_hour_unknown_is_not_judged() -> None:
    r = calculate(BirthInput(
        birth_date=date(1980, 1, 3), birth_time_unknown=True, birth_place_name="서울",
        gender="male",
    ))
    assert wc.windfall_condition_natal(r) is None
    assert wc.windfall_condition_block(r, [2027], daewoon_ganji_by_year(r)) == []


# ── 대운·세운 줄 ─────────────────────────────────────────────────────


def test_block_frame_and_period_switch() -> None:
    lines = _block(_NO_PYEONIN, [2026, 2027])
    text = wc.load_windfall_condition_text()
    assert lines[0] == text["header"] and lines[0].startswith(wc.HEADER_MARK)
    assert lines[1].startswith("원국 조건: ") and lines[-1] == text["rule"]
    assert any(ln.startswith("세운 ") for ln in lines)
    natal_only = _block(_NO_PYEONIN, [2026, 2027], period=False)
    assert natal_only == [lines[0], lines[1], lines[-1]]


def test_year_lines_inflow_trigger_and_caution() -> None:
    lines = _block(_NO_PYEONIN, list(range(2026, 2032)))
    # 주의 — 세운이 원국 재성 지지를 충, 세운 천간이 원국 편재 천간을 충.
    y26 = _line(lines, "세운 丙午 2026년")
    assert "세운 지지 午 × 원국 연지 子(정재) 충" in y26
    assert "세운 천간 丙 × 원국 시간 壬(편재) 충" in y26 and "가볍게만 본다" in y26
    # 계기 — 인성 세운 천간 丁이 원국 편재 천간 壬과 천간합.
    assert "계기: 인성 운 천간이 원국 재성 천간과 합한다" in _line(lines, "세운 丁未 2027년")
    # 유입 — 식신은 원국 편재로 이어지는 징검다리, 편재는 유입 표지.
    assert "식신(지지) — 원국 편재로 이어지는 징검다리" in _line(lines, "세운 戊申 2028년")
    assert "편재(지지) — 횡재 유입 표지" in _line(lines, "세운 辛亥 2031년")
    # 반례: 아무 것도 걸리지 않는 해(2029 己酉)는 줄을 내지 않는다.
    assert not any(ln.startswith("세운 己酉 2029년") for ln in lines)
    # 신강 쪽 명식의 대운 줄에는 받침 문구가 없다(주의만 있다).
    dw = _line(lines, "대운 己卯(2026–2036년")
    assert "대운 지지 卯 × 원국 연지 子(정재) 형" in dw and "일간을 받치는 글자" not in dw


def test_siksin_is_listed_only_with_natal_pyeonjae() -> None:
    """식신은 원국 편재로 이어지는 징검다리 — 원국에 편재가 없으면 적지 않는다."""
    lines = _block(_NO_WEALTH, [2032, 2033])  # 辛 일간: 壬子(지지 식신)·癸丑(천간 식신)
    assert any(ln.startswith("세운 癸丑 2033년") or ln.startswith("대운 ") for ln in lines)
    assert not any(" — 원국 편재로 이어지는 징검다리" in ln for ln in lines[2:-1])
    with_pj = _block(_NO_PYEONIN, [2028])
    assert any("식신(지지) — 원국 편재로 이어지는 징검다리" in ln for ln in with_pj[2:-1])


def test_trine_completion_needs_the_luck_glyph() -> None:
    lines = _block(_TRINE, list(range(2026, 2032)))
    assert "계기: 재성국 삼합이 운에서 완성된다" in _line(lines, "세운 辛亥 2031년")
    # 반례: 삼합 글자가 아닌 해에는 계기가 서지 않는다.
    assert sum("재성국 삼합" in ln for ln in lines) == 1
    y29 = _line(lines, "세운 己酉 2029년")
    assert "세운 지지 酉 × 원국 시지 卯(편재) 충" in y29
    assert "세운 지지 酉 × 대운 지지 卯(편재) 충" in y29  # 대운의 편재 글자도 재성 자리다


def test_earth_wealth_year_clash_carries_the_storage_note() -> None:
    lines = _block(_EARTH, [2030])
    y30 = _line(lines, "세운 庚戌 2030년")
    assert "원국 일지 辰 × 세운 지지 戌(편재) 충" in y30
    assert "창고가 열리는 계기이기도 하다" in y30
    # 반례: 형만 걸린 해(2027 丁未 — 戌未 형)에는 창고 문장이 붙지 않는다.
    y27 = _line(_block(_EARTH, [2027]), "세운 丁未 2027년")
    assert "형" in y27 and "창고가 열리는 계기" not in y27


def test_weak_chart_support_daewoon_and_next_pointer() -> None:
    text = wc.load_windfall_condition_text()
    # 질문이 다루는 해의 대운에 받침이 없으면 받침이 드는 다음 대운을 알린다.
    lines = _block(_WEAK, [2026])
    assert text["dw_support_none"] in _line(lines, "대운 戊戌(2017–2027년")
    assert _line(lines, text["dw_next"]) == (
        f"{text['dw_next']}: 丁酉(2027–2037년 · 천간 정재 · 지지 정인)"
    )
    # 반례: 다루는 해 안에 받침이 드는 대운이 있으면 다음 대운 줄을 내지 않는다.
    wider = _block(_WEAK, [2026, 2027])
    assert text["dw_support_branch"] in _line(wider, "대운 丁酉(2027–2037년")
    assert not any(ln.startswith(text["dw_next"]) for ln in wider)
    both = _block(_WEAK_BOTH, [2026])
    assert text["dw_support_both"] in _line(both, "대운 己未(2023–2033년")


def test_flag_off_removes_the_block(monkeypatch: pytest.MonkeyPatch) -> None:
    assert _block(_FULL, [2027])
    monkeypatch.setattr(period_v2_config, "WINDFALL_CONDITION_ENABLED", False)
    assert _block(_FULL, [2027]) == []


def test_years_are_capped() -> None:
    lines = _block(_FULL, list(range(2026, 2046)))
    years = {int(ln.split("년")[0][-4:]) for ln in lines if ln.startswith("세운 ")}
    assert years and max(years) <= 2026 + wc.MAX_YEARS - 1


# ── 배선 ─────────────────────────────────────────────────────────────


def test_report_service_wires_the_block_with_the_capacity_block() -> None:
    src = (Path(report_svc.__file__).resolve().parent / "report_service.py").read_text("utf-8")
    assert src.count("data.windfall_condition_lines(") == 1
    assert "_wc_natal_only = sid in _NATAL_SECTIONS" in src


def test_report_data_block_natal_only_and_period() -> None:
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code="RPT_FOCUS",
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="회원")],
        topic="wealth", period=ReportPeriod(start="2026-12", end="2031-12"),
    )
    birth = BirthInput(
        birth_date=date(1984, 10, 31), birth_time=time(20, 0), birth_place_name="서울",
        gender="male",
    )
    data = report_svc._ReportData(birth, spec, date(2026, 12, 20))
    natal_only = data.windfall_condition_lines([], period=False)
    assert len(natal_only) == 3 and natal_only[1].startswith("원국 조건: ")
    # 달 라벨은 관할 세운으로 옮긴다(2028-01 = 丑월은 2027년 세운).
    lines = data.windfall_condition_lines(["2028-01"])
    assert any(ln.startswith("세운 丁未 2027년") for ln in lines)
    assert not any(ln.startswith("세운 戊申 2028년") for ln in lines)
