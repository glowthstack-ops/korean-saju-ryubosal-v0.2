"""횡재 조건 대조 — 세운 받침 표기(2026-12-31 보수).

받침 표기는 대운 줄과 달별 줄에는 있고 세운 줄에만 없었다. 신약 쪽 명식에서 세운 천간·지지 본기가
모두 인성·비겁이고 재성의 충·형이 걸리지 않은 해에만 '받침' 조각이 선다.
SSOT: doc/v2_2/WINDFALL_SIGNAL_REVIEW.md §13. 반례가 있는 단언만 둔다.
"""

from __future__ import annotations

from datetime import date, time

from saju_api.services.manse_service import calculate
from saju_engines import windfall_condition as wc
from saju_engines.dictionaries import WINDFALL_CONDITION_TEXT_IDS
from saju_engines.pattern_transit import daewoon_ganji_by_year
from saju_engines.windfall_lens import BODY_STRONG, BODY_WEAK
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.manse_result import ManseV2Result

_MARK = "받침: "

# 庚申 丁亥 己亥 己巳 — 己 일간 신약: 2027 丁未(편인·비견) 둘 다 받침, 2028 戊申(겁재·상관) 천간만,
# 2030 庚戌(상관·겁재) 지지만.
_WEAK_EARTH = ("1980-11-22", "09:40")
# 丁巳 癸卯 壬戌 乙巳 — 壬 일간 신약(편재 巳): 2031 辛亥(정인·비견)는 둘 다 받침이지만 亥가 원국
# 편재 巳를 충한다. 2032 壬子(비견·겁재)는 충이 없다.
_WEAK_WATER = ("1977-03-06", "10:00")
# 己未 丙子 乙亥 辛巳 — 乙 일간 신강: 2032 壬子(정인·편인)는 둘 다 인성이지만 신강 쪽이다.
_STRONG = ("1980-01-03", "10:00")


def _chart(d: str, hhmm: str) -> ManseV2Result:
    y, m, dd = (int(x) for x in d.split("-"))
    hh, mm = (int(x) for x in hhmm.split(":"))
    return calculate(BirthInput(
        birth_date=date(y, m, dd), birth_time=time(hh, mm), birth_place_name="서울",
        gender="male",
    ))


def _year_lines(fixture: tuple[str, str], years: list[int]) -> dict[int, str]:
    """연도 → 세운 줄(줄이 서지 않은 해는 키가 없다)."""
    r = _chart(*fixture)
    lines = wc.windfall_condition_block(r, years, daewoon_ganji_by_year(r), max_years=10)
    return {
        int(ln.split("년(")[0][-4:]): ln for ln in lines if ln.startswith("세운 ")
    }


def test_year_support_text_is_in_the_dictionary() -> None:
    text = wc.load_windfall_condition_text()
    assert "yr_support_both" in WINDFALL_CONDITION_TEXT_IDS
    assert "유입 표지는 아니다" in text["yr_support_both"]
    # 규칙 줄이 받침만 적힌 해를 횡재가 드는 해로 쓰지 못하게 막는다.
    assert "받침만 적힌 해" in text["rule"] and "'횡재가 드는 해'로 쓰지 말고" in text["rule"]
    assert "대운과 해" in text["header"]


def test_weak_chart_gets_support_only_when_both_stem_and_branch_support() -> None:
    natal = wc.windfall_condition_natal(_chart(*_WEAK_EARTH))
    assert natal is not None and natal.body == BODY_WEAK
    text = wc.load_windfall_condition_text()
    rows = _year_lines(_WEAK_EARTH, [2027, 2028, 2030])
    assert rows[2027] == (
        f"세운 丁未 2027년(천간 편인 · 지지 비견): {_MARK}{text['yr_support_both']}"
    )
    # 반례: 천간만(2028 戊申)·지지만(2030 庚戌) 받치는 해에는 받침 조각이 서지 않는다.
    assert _MARK not in rows.get(2028, "")
    assert _MARK not in rows.get(2030, "")


def test_support_is_dropped_when_wealth_is_clashed_that_year() -> None:
    rows = _year_lines(_WEAK_WATER, [2031, 2032])
    # 2031 辛亥 — 둘 다 받침이지만 亥가 원국 편재 巳를 충한다: 주의만 싣는다.
    assert "주의: " in rows[2031] and "충" in rows[2031]
    assert _MARK not in rows[2031]
    # 반례: 같은 명식의 2032 壬子 는 충이 없어 받침이 선다.
    assert _MARK in rows[2032] and "주의: " not in rows[2032]


def test_strong_chart_never_gets_year_support() -> None:
    natal = wc.windfall_condition_natal(_chart(*_STRONG))
    assert natal is not None and natal.body == BODY_STRONG
    rows = _year_lines(_STRONG, [2032])
    assert _MARK not in rows.get(2032, "")


def test_natal_only_block_has_no_year_support() -> None:
    r = _chart(*_WEAK_EARTH)
    block = wc.windfall_condition_block(r, [2027], daewoon_ganji_by_year(r), period=False)
    assert block and not any(_MARK in ln for ln in block)
