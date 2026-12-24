"""운 기둥 안의 쌍 125칸(docs/17 §53 3층, 2026-12-24) — 같은 십성군 쌍도 일간 오행마다 다르다.

쌍 결 문장(`year_tone`·`month_tone`)은 십성군 순서쌍으로만 골라, 같은 '식상+재성' 문장이 土 일간
(金→水)과 木 일간(火→土)에 똑같이 나갔다. 한 칸 = 십성군 쌍의 뜻 + 두 군이 서는 오행 쌍의 모양.
오늘의 운세 올해·이번 달 패널(접힌 영역)과 채팅·리포트 단식 인용 문단이 같은 사전을 쓴다.
서술 전용(점수·판정 불변).

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from saju_engines import daily_flow_brief as fb
from saju_engines import daily_ilju_fortune as v1
from saju_engines import period_v2_config
from saju_engines import simple_reading as sr
from saju_engines import ten_god_element as T
from saju_engines.dictionaries import LuckPillarPairFile, _lint_luck_pillar_pair
from saju_shared_types.constants import STEM_KO
from saju_shared_types.enums import Branch, Stem

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
_PATH = _DICTS / "interpretations" / "luck_pillar_pair.json"
_TEMPLATES = _DICTS / "daily_fortune" / "daily_phrase_templates.json"
_GROUPS = ("비겁", "식상", "재성", "관성", "인성")
_EARTH = "다듬어 낸 결과물이 여러 곳으로 흘러 돈이 돼요."  # 土 일간 식상+재성 — 金→水
_WOOD = "드러내 보인 일이 손에 잡히는 돈으로 굳어요."  # 木 일간 식상+재성 — 火→土


def _raw() -> dict:
    data: dict = json.loads(_PATH.read_text("utf-8"))
    return data


def _lint(doc: dict) -> list[str]:
    return _lint_luck_pillar_pair(LuckPillarPairFile.model_validate(doc))


def _cell(doc: dict, day: str, stem_group: str, branch_group: str) -> dict:
    cell: dict = next(
        i for i in doc["items"]
        if (i["day"], i["stemGroup"], i["branchGroup"]) == (day, stem_group, branch_group)
    )
    return cell


@pytest.fixture(scope="module")
def templates() -> dict:
    data: dict = json.loads(_TEMPLATES.read_text("utf-8"))
    return data


def _panels(d: date, templates: dict) -> dict:
    return fb.build_current_panels(v1.build_day_context(d), templates, fb.load_flow_brief())


def _row(rows: list, day: str):  # type: ignore[no-untyped-def]
    return next(r for r in rows if r.day_stem_ko == STEM_KO[Stem(day)])


# ── 사전 검사 ───────────────────────────────────────────────────────


def test_dictionary_passes_and_lint_catches_counterexamples() -> None:
    """현재 사전은 위반이 없고, 규칙을 하나씩 어기면 그 위반만 잡힌다."""
    doc = _raw()
    assert _lint(doc) == [] and len(doc["items"]) == 125

    # 반례 1: 두 군이 서는 오행 표기가 계산값과 다르면 잡힌다(土 일간 식상+재성 = 金·水).
    bad = copy.deepcopy(doc)
    cell = _cell(bad, "土", "식상", "재성")
    assert (cell["stemElement"], cell["branchElement"]) == ("金", "水")
    cell["branchElement"] = "木"
    assert any("오행 표기는 金·水" in e for e in _lint(bad))

    # 반례 2: 같은 문장이 다른 일간 오행 칸에 나가면 잡힌다 — 칸을 가른 뜻이 없어진다.
    bad = copy.deepcopy(doc)
    _cell(bad, "木", "식상", "재성")["text"] = _cell(bad, "土", "식상", "재성")["text"]
    assert any("칸과 같다" in e for e in _lint(bad))

    # 반례 3: 화면 문장에 명리 용어·오행 이름이 들면 잡힌다.
    for word in ("식상", "水"):
        bad = copy.deepcopy(doc)
        _cell(bad, "土", "식상", "재성")["text"] = f"{word} 쪽 일이 흘러 돈이 돼요."
        assert any(f"쓰지 않는 낱말 '{word}'" in e for e in _lint(bad))

    # 반례 4: 두 문장이면 잡힌다(패널 한 줄 자리).
    bad = copy.deepcopy(doc)
    _cell(bad, "土", "식상", "재성")["text"] = "결과물이 흘러 돈이 돼요. 값을 정해 두세요."
    assert any("한 문장" in e for e in _lint(bad))

    # 반례 5: 칸의 열쇠가 겹치면 잡힌다(빠짐 + 중복).
    bad = copy.deepcopy(doc)
    cell = _cell(bad, "土", "식상", "재성")
    cell.update(branchGroup="관성", branchElement="木")
    assert any("한 번씩" in e for e in _lint(bad))

    # 반례 6: 칸 수가 모자라면 스키마에서 막힌다.
    with pytest.raises(ValidationError):
        LuckPillarPairFile.model_validate({**doc, "items": doc["items"][:124]})


# ── 칸 ──────────────────────────────────────────────────────────────


def test_same_group_pair_differs_by_day_element_and_order_matters() -> None:
    """같은 십성군 쌍도 일간 오행 다섯에 다섯 문장이고, 천간·지지 순서가 바뀌면 다른 칸이다."""
    for stem_group in _GROUPS:
        for branch_group in _GROUPS:
            lines = {T.luck_pillar_pair(day, stem_group, branch_group) for day in "木火土金水"}
            assert len(lines) == 5 and None not in lines, (stem_group, branch_group)
    assert T.luck_pillar_pair("土", "식상", "재성") == _EARTH
    assert T.luck_pillar_pair("木", "식상", "재성") == _WOOD
    assert T.luck_pillar_pair("土", "재성", "식상") != _EARTH  # 순서쌍
    assert T.luck_pillar_pair("土", "식상", "없는군") is None
    # 운 간지에서 군을 계산해 고른다 — 庚子는 戊에게 식상+재성, 甲에게는 관성+인성이다.
    assert sr.pillar_pair_line(Stem("戊"), Stem("庚"), Branch("子")) == _EARTH
    assert sr.pillar_pair_line(Stem("甲"), Stem("庚"), Branch("子")) == T.luck_pillar_pair(
        "木", "관성", "인성",
    )
    # 음양이 달라도 일간 오행이 같으면 같은 칸이다(戊·己) — 정·편은 1층(운 천간 역할)이 가른다.
    assert sr.pillar_pair_line(Stem("己"), Stem("庚"), Branch("子")) == _EARTH


# ── 오늘의 운세 패널 ────────────────────────────────────────────────


def test_panels_differ_where_the_pair_sentence_was_identical(templates: dict) -> None:
    """庚子월의 戊 탭과 丙戌월의 甲 탭 — 결론 줄(식상+재성)은 같고 이어지는 모양 줄은 다르다."""
    dec = _panels(date(2026, 12, 24), templates)  # 丙午년 庚子월
    octo = _panels(date(2025, 10, 20), templates)  # 乙巳년 丙戌월
    mu, gap = _row(dec["month_flow"], "戊"), _row(octo["month_flow"], "甲")
    assert mu.brief.headline == gap.brief.headline  # 십성군 쌍으로만 고르는 문장
    assert (mu.pair_shape, gap.pair_shape) == (_EARTH, _WOOD)
    # 올해 패널에도 같은 사전의 줄이 선다 — 丙午년은 戊에게 인성+인성.
    year_row = _row(dec["year_flow"], "戊")
    assert year_row.pair_shape == T.luck_pillar_pair("土", "인성", "인성")
    # 열 탭 모두 줄이 있고, 요약 칸에는 싣지 않는다(§40 분량).
    for key in ("month_flow", "year_flow"):
        for row in dec[key]:
            assert row.pair_shape and row.pair_shape.endswith("요.")
            assert row.pair_shape not in json.dumps(row.brief.model_dump(), ensure_ascii=False)


def test_flag_off_removes_the_line_everywhere(
    templates: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """층 플래그를 끄면 패널 줄과 인용 문단의 문장이 함께 빠진다."""
    on = sr.simple_reference_line("戊", "庚子", "month", year_ganji="丙午")
    assert _EARTH in on
    monkeypatch.setattr(period_v2_config, "TEN_GOD_ELEMENT_LAYER_ENABLED", False)
    panels = _panels(date(2026, 12, 24), templates)
    assert all(r.pair_shape is None for r in panels["month_flow"] + panels["year_flow"])
    assert sr.pillar_pair_line(Stem("戊"), Stem("庚"), Branch("子")) is None
    assert _EARTH not in sr.simple_reference_line("戊", "庚子", "month", year_ganji="丙午")


# ── 채팅·리포트 ─────────────────────────────────────────────────────


def test_reference_paragraph_puts_the_pair_right_after_the_stem_role(templates: dict) -> None:
    """인용 문단 — 운 천간 역할 문장 바로 뒤, 십성 이름으로 고른 문장 바로 앞에 선다."""
    simple, layer = templates["simple_layer"], templates["month_layer"]
    role = T.luck_stem_role("戊", "庚")
    assert role is not None
    # 월: 이름 문장 → 세운×월운 연결 → 역할 → 쌍 → 십성 장면.
    month = sr.simple_reference_line("戊", "庚子", "month", year_ganji="丙午")
    scene = sr.simple_reading(Stem("戊"), Stem("庚"), Branch("子"), "month", simple, layer)
    assert f"{role} {_EARTH} {scene.points[0]}" in month
    # 연: 이름 문장 → 역할 → 쌍 → 쌍 결 문장.
    year = sr.simple_reference_line("戊", "庚子", "year", year=2020)
    tone = sr.simple_reading(Stem("戊"), Stem("庚"), Branch("子"), "year", simple, layer).tone
    assert f"{role} {_EARTH} {tone}" in year
    # 일: 역할 → 쌍 → 십성 장면.
    day = sr.simple_reference_line("戊", "庚子", "day")
    assert f"{role} {_EARTH} " in day
    # 지난 기간은 문단과 같이 과거형으로 옮겨진다.
    past = sr.simple_reference_line("戊", "庚子", "month", year_ganji="丙午", past=True)
    assert _EARTH not in past and "흘러 돈이 됐을 수 있어요." in past
