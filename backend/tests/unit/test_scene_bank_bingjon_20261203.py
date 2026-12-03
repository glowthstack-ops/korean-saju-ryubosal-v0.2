"""말맛 사전 병존 조건(2026-12-03 8차 후속 — 데굴님 "4번은 그래 만들어").

원문 정의(천간편 2296~2301·지지편 3797~3801): 같은 글자가 **바로 옆 기둥에 붙어 있을 때만**
병존이고, 떨어져 있으면 아니다. 조건은 만세력 핵심의 인접 쌍 판정
(`stem_duplication`·`branch_duplication`)을 그대로 읽는다.

성공 조건
- 붙은 같은 천간·지지만 `bingjon:<글자>` 로 성립하고, 떨어진 같은 글자는 성립하지 않는다.
- `bingjon:day` 는 일지가 낀 지지 병존(월지·일지 또는 일지·시지)에서만 성립한다.
- 병존 줄은 일주 하나로 정해지지 않으므로 오늘의 운세(daily)에 쓰지 않는다.
- 22글자 모두 병존 줄이 있고, 사전 검증·린트가 통과한다.
- 삼존(같은 날 후속 — 데굴님 "의외로 흔해. 함부로 판단하지마."): 같은 글자가 세 기둥 이상 연달아
  붙을 때만 `samjon` 이 성립하고, 월지·일지·시지가 같을 때만 `samjon:day` 가 성립한다. 병존 쌍만
  있는 명식에서는 둘 다 성립하지 않는다. 1940~2025 전 명식(날 × 12시진)의 3.18%가 삼존이다.

테스트 명식은 가상 생년월일이다.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from saju_api.services.manse_service import calculate
from saju_engines import scene_bank as sb
from saju_engines.dictionaries import lint_dictionaries, validate_dictionaries
from saju_shared_types.birth_input import BirthInput

_DICT = Path(__file__).resolve().parents[2] / "dictionaries"


def _facts(d: date, birth_time: str = "10:00:00") -> sb.ChartFacts:
    result = calculate(BirthInput(
        birth_date=d, birth_time=birth_time, birth_place_name="서울", gender="female",
    ))
    facts = sb.chart_facts(result)
    assert facts is not None
    return facts


def _items() -> list[dict]:
    return json.loads((_DICT / "interpretations" / "scene_bank.json").read_text("utf-8"))["items"]


def test_adjacent_stem_and_branch_twins_hold() -> None:
    # 연·월 천간 壬壬, 연·월 지지 子子(일지는 申) — 일지가 끼지 않은 병존.
    f = _facts(date(1972, 12, 31))
    assert f.bingjon_chars == frozenset({"壬", "子"})
    assert sb.when_holds("bingjon", f)
    assert sb.when_holds("bingjon:壬", f) and sb.when_holds("bingjon:子", f)
    assert not sb.when_holds("bingjon:day", f)
    assert not sb.when_holds("bingjon:丙", f)


def test_day_branch_twin_holds_day_atom() -> None:
    # 월·일 천간 丙丙, 월·일 지지 午午.
    f = _facts(date(1997, 7, 3))
    assert f.bingjon_chars == frozenset({"丙", "午"})
    assert sb.when_holds("bingjon:day", f) and sb.when_holds("bingjon:午+bingjon:day", f)


def test_separated_same_glyphs_are_not_bingjon() -> None:
    """반례 — 戊·寅 은 연·일, 丁·巳 는 월·시에 있어 같은 글자가 있어도 붙어 있지 않다."""
    f = _facts(date(1998, 5, 31))
    assert f.bingjon_chars == frozenset()
    for atom in ("bingjon", "bingjon:戊", "bingjon:丁", "bingjon:寅", "bingjon:巳", "bingjon:day"):
        assert not sb.when_holds(atom, f), atom


def test_grammar_and_labels() -> None:
    for when in ("bingjon", "bingjon:day", "bingjon:甲", "bingjon:亥", "bingjon:亥+bingjon:day"):
        assert sb.WHEN_RE.match(when), when
    for bad in ("bingjon:木", "bingjon:year", "bingjon:甲甲"):
        assert not sb.WHEN_RE.match(bad), bad
    assert sb.atom_label("bingjon:亥") == "亥亥 병존"
    assert sb.atom_label("bingjon:day") == "일지가 낀 지지 병존"
    assert "(" not in sb.atom_label("bingjon")  # '직설(…)' 표기 안에서 괄호가 겹치지 않게


def test_lines_cover_every_glyph_and_never_daily() -> None:
    items = [it for it in _items() if it["when"].split("+")[0].startswith("bingjon")]
    heads = {it["when"] for it in items}
    for c in "甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥":
        assert f"bingjon:{c}" in heads, c
    assert {"bingjon", "bingjon:day"} <= heads
    assert all(not it.get("daily") for it in items)
    assert validate_dictionaries(_DICT) == []
    assert lint_dictionaries(_DICT) == []


def test_samjon_day_holds_on_month_day_hour_branch_triple() -> None:
    # 庚辰·壬午·壬午·丙午 — 월지·일지·시지가 午(일지를 가운데 둔 삼존), 천간 壬壬 은 병존.
    f = _facts(date(1940, 6, 8), "12:30:00")
    assert f.samjon and f.samjon_day
    assert sb.when_holds("samjon", f) and sb.when_holds("samjon:day", f)
    assert sb.when_holds("bingjon:午", f) and sb.when_holds("bingjon:day", f)  # 삼존 안의 병존 쌍


def test_samjon_without_day_center() -> None:
    # 壬午·丙午·甲午 — 연지·월지·일지 午. 일지가 가운데가 아니라 `samjon:day` 는 아니다.
    f = _facts(date(1942, 6, 10), "02:00:00")
    assert sb.when_holds("samjon", f)
    assert not sb.when_holds("samjon:day", f)


def test_pairs_only_are_not_samjon() -> None:
    """반례 — 병존 쌍만 있는 명식(壬壬·子子 연월, 丙丙·午午 월일)은 삼존이 아니다."""
    for d in (date(1972, 12, 31), date(1997, 7, 3)):
        f = _facts(d)
        assert sb.when_holds("bingjon", f)
        assert not sb.when_holds("samjon", f) and not sb.when_holds("samjon:day", f)


def test_samjon_grammar_lines_and_never_daily() -> None:
    for when in ("samjon", "samjon:day", "samjon+bingjon:午"):
        assert sb.WHEN_RE.match(when), when
    for bad in ("samjon:午", "samjon:year"):
        assert not sb.WHEN_RE.match(bad), bad
    assert sb.atom_label("samjon") == "같은 글자가 세 기둥에 연달아 붙은 삼존"
    items = [it for it in _items() if it["when"].split("+")[0].startswith("samjon")]
    assert {it["when"] for it in items} == {"samjon", "samjon:day"}
    assert all(not it.get("daily") for it in items)
