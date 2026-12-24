"""운 천간 역할 100칸(docs/17 §53, 2026-12-24) — 같은 십성도 일간마다 오는 글자가 다르다.

데굴님 "같은 토일간이라도 정재를 보는 글자가 다른 걸 풀이에 녹여낼 수 있지 않아?" → (십성군으로 묶은
초안에) "편재와 정재의 역할이 다른데?". 한 칸 = 십성의 기능(정·편 고정) + 오행의 방식 + 글자의 크기.
오늘의 운세 올해·이번 달 패널(첫 문장), 채팅·리포트 단식 인용 문단(두 문장), 오행 결 블록의
'그 천간이 오는 모양' 구절이 같은 사전을 쓴다. 서술 전용(점수·판정 불변).

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

import copy
import json
from datetime import date, time
from pathlib import Path

import pytest
from pydantic import ValidationError

from saju_api.services.manse_service import calculate
from saju_engines import daily_flow_brief as fb
from saju_engines import daily_ilju_fortune as v1
from saju_engines import period_v2_config
from saju_engines import simple_reading as sr
from saju_engines import ten_god_element as T
from saju_engines.dictionaries import LuckStemRoleFile, _lint_luck_stem_role
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.constants import STEM_KO
from saju_shared_types.enums import Stem
from saju_shared_types.manse_result import ManseV2Result

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
_PATH = _DICTS / "interpretations" / "luck_stem_role.json"
_TEMPLATES = _DICTS / "daily_fortune" / "daily_phrase_templates.json"
_GODS = ("비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인")

# 庚申 丁亥 己亥 己巳 — 己 일간. 2027년(丁未)은 丁이 편인으로 든다.
_B = BirthInput(
    birth_date=date(1980, 11, 22), birth_time=time(9, 40), birth_place_name="서울", gender="male",
)


def _raw() -> dict:
    data: dict = json.loads(_PATH.read_text("utf-8"))
    return data


def _lint(doc: dict) -> list[str]:
    return _lint_luck_stem_role(LuckStemRoleFile.model_validate(doc))


def _cell(doc: dict, day: str, stem: str) -> dict:
    cell: dict = next(i for i in doc["items"] if i["day"] == day and i["stem"] == stem)
    return cell


@pytest.fixture(scope="module")
def templates() -> dict:
    data: dict = json.loads(_TEMPLATES.read_text("utf-8"))
    return data


@pytest.fixture(scope="module")
def chart_b() -> ManseV2Result:
    return calculate(_B)


def _panels(d: date, templates: dict) -> dict:
    return fb.build_current_panels(v1.build_day_context(d), templates, fb.load_flow_brief())


def _row(rows: list, day: str):  # type: ignore[no-untyped-def]
    return next(r for r in rows if r.day_stem_ko == STEM_KO[Stem(day)])


# ── 사전 ────────────────────────────────────────────────────────────────────────────────


def test_dictionary_passes_and_lint_catches_counterexamples() -> None:
    raw = _raw()
    assert _lint(raw) == []

    def broken(mutate) -> list[str]:  # type: ignore[no-untyped-def]
        doc = copy.deepcopy(raw)
        mutate(doc)
        return _lint(doc)

    # 십성을 잘못 적은 칸 — 己에게 壬은 정재다.
    assert any("tenGod 는 정재" in e for e in broken(
        lambda d: _cell(d, "己", "壬").update(tenGod="편재")
    ))
    # 같은 글자의 정·편 두 칸이 같은 문장(처음 낸 초안의 결함) — 戊의 편재 칸에 己의 정재 문장.
    assert any("칸과 같다" in e for e in broken(
        lambda d: _cell(d, "戊", "壬").update(text=_cell(d, "己", "壬")["text"])
    ))
    # 첫 문장만 같아도 막는다 — 패널에는 첫 문장만 나간다.
    assert any("칸과 같다" in e for e in broken(
        lambda d: _cell(d, "戊", "壬").update(
            text=_cell(d, "己", "壬")["text"].split(". ")[0] + ". 뒤 문장은 다르게 적었어요."
        )
    ))
    # 화면 문장에 십성 이름·오행 이름·근거 구절.
    for bad in ("정재가 들어와요. 돈이 늘어요.", "水 기운이 와요. 돈이 늘어요.",
                "물의 글자라 돈이 흘러요. 돈이 늘어나기도 해요."):
        assert any("쓰지 않는 낱말" in e for e in broken(
            lambda d, bad=bad: _cell(d, "己", "壬").update(text=bad + " 문장 길이를 채워요.")
        )), bad
    # 한 문장짜리 칸.
    assert any("두 문장" in e for e in broken(
        lambda d: _cell(d, "己", "壬").update(text="정해진 수입이 굵은 줄기로 꾸준히 들어와요.")
    ))
    # 칸이 빠지고 다른 칸이 겹침.
    assert any("한 번씩" in e for e in broken(
        lambda d: _cell(d, "己", "壬").update(day="戊", tenGod="편재")
    ))
    with pytest.raises(ValidationError):
        LuckStemRoleFile.model_validate({**raw, "items": raw["items"][:99]})


def test_same_ten_god_differs_by_glyph_and_same_glyph_differs_by_ten_god() -> None:
    # 같은 정재 — 戊 일간은 癸, 己 일간은 壬.
    assert sr.ten_god_name(Stem("戊"), Stem("癸")) == "정재"
    assert sr.ten_god_name(Stem("己"), Stem("壬")) == "정재"
    assert T.luck_stem_role("戊", "癸") != T.luck_stem_role("己", "壬")
    # 같은 壬 — 己에게는 정재, 戊에게는 편재.
    assert T.luck_stem_role(Stem("己"), Stem("壬")) != T.luck_stem_role(Stem("戊"), Stem("壬"))
    # 십성마다 열 글자의 문장이 모두 다르다(십성 이름으로만 고르던 종전에는 한 문장이었다).
    by_god: dict[str, set[str]] = {g: set() for g in _GODS}
    for it in _raw()["items"]:
        by_god[it["tenGod"]].add(it["text"])
    assert {g: len(v) for g, v in by_god.items()} == dict.fromkeys(_GODS, 10)
    assert T.luck_stem_role("戊", "子") is None  # 천간이 아닌 값


# ── 오늘의 운세 패널 ────────────────────────────────────────────────────────────────────


def test_panels_show_the_glyph_line_where_ten_god_sentences_were_identical(
    templates: dict,
) -> None:
    feb = _panels(date(2027, 2, 10), templates)  # 壬寅월 — 己에게 壬 정재
    mar = _panels(date(2027, 3, 10), templates)  # 癸卯월 — 戊에게 癸 정재
    gi, mu = _row(feb["month_flow"], "己").brief, _row(mar["month_flow"], "戊").brief
    # 종전 문장(결론 줄·할 일)은 두 탭이 똑같다 — 십성 이름으로만 고르기 때문.
    assert (gi.headline, gi.action) == (mu.headline, mu.action)
    # 운 천간 역할 줄은 글자에 따라 다르다.
    assert gi.stem_role == "정해진 수입이 굵은 줄기로 들어와요."
    assert mu.stem_role == "정해진 수입이 조금씩 자주 들어와요."
    # 같은 달 같은 글자(壬)도 戊 탭에서는 편재의 일이다.
    assert _row(feb["month_flow"], "戊").brief.stem_role == "밖에서 큰돈이 오가는 판이 열려요."


def test_every_tab_gets_first_sentence_only_for_year_and_month(templates: dict) -> None:
    d = date(2026, 12, 24)
    ctx, panels = v1.build_day_context(d), _panels(d, templates)
    for key, stem in (("year_flow", ctx.year_stem), ("month_flow", ctx.month_stem)):
        for day in Stem:
            full = T.luck_stem_role(day, stem)
            assert full is not None
            line = _row(panels[key], day.value).brief.stem_role
            assert line == fb.first_sentence(full) != full  # 패널은 첫 문장만
            assert len(line) <= 30


def test_flag_off_removes_the_line_everywhere(
    templates: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    on = sr.simple_reference_line("己", "壬寅", "month", year_ganji="丁未")
    assert "정해진 수입이 굵은 줄기로 들어와요." in on
    monkeypatch.setattr(period_v2_config, "TEN_GOD_ELEMENT_LAYER_ENABLED", False)
    panels = _panels(date(2027, 2, 10), templates)
    assert all(r.brief.stem_role is None for r in panels["month_flow"] + panels["year_flow"])
    off = sr.simple_reference_line("己", "壬寅", "month", year_ganji="丁未")
    assert "굵은 줄기" not in off
    # 같은 플래그의 문장(역할 줄과 운 기둥 안의 쌍 줄, §53 1·3층)만 빠진다.
    pair = T.luck_pillar_pair("土", "재성", "관성")
    assert pair is not None and pair in on
    assert on.replace(f" {T.luck_stem_role('己', '壬')} {pair}", "") == off


# ── 채팅·리포트 ─────────────────────────────────────────────────────────────────────────


def test_reference_paragraph_carries_both_sentences_before_the_ten_god_scene(
    templates: dict,
) -> None:
    full = T.luck_stem_role("戊", "癸")
    assert full is not None
    simple, layer = templates["simple_layer"], templates["month_layer"]
    # 연·일: 이름 문장 바로 뒤.
    for horizon, ganji, kwargs in (("year", "癸丑", {"year": 2033}), ("day", "癸巳", {})):
        text = sr.simple_reference_line("戊", ganji, horizon, **kwargs)  # type: ignore[arg-type]
        name_end = text.index("요.") + len("요.")  # 이름 문장("… 해예요.") 끝
        assert text[name_end:].startswith(" " + full), (horizon, text[:160])
    # 월: 세운×월운 연결 문장이 이름 문장 바로 뒤 자리를 지키고(§39-3), 역할 문장은 그 뒤 —
    # 운 천간 십성 장면 바로 앞이다.
    month = sr.simple_reference_line("戊", "癸卯", "month", year_ganji="丁未")
    link = sr._month_link_for(Stem("戊"), "丁未", Stem("癸"), sr.Branch("卯"), layer)
    scene = sr.simple_reading(Stem("戊"), Stem("癸"), sr.Branch("卯"), "month", simple, layer)
    # 역할 문장과 십성 장면 사이에는 운 기둥 안의 쌍 문장(§53 3층)이 선다.
    pair = sr.pillar_pair_line(Stem("戊"), Stem("癸"), sr.Branch("卯"))
    assert link and pair and f"달이에요. {link} {full} {pair} {scene.points[0]}" in month
    # 지난 기간은 과거형으로 옮겨진다(문단 전체가 과거형이어야 한다).
    past = sr.simple_reference_line("戊", "癸卯", "month", year_ganji="丁未", past=True)
    assert "정해진 수입이 조금씩 자주 들어왔을 수 있어요." in past
    assert "들어와요." not in past


def test_mode_block_adds_arrival_shape_for_luck_stems(
    chart_b: ManseV2Result, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 2027년 丁未 — 己 일간에게 丁은 편인(인성 줄의 '이 기간에 드는 자리').
    block = T.element_mode_block(chart_b, [("2027", "")], "wealth")
    line = next(x for x in block if x.startswith("인성 = "))
    shape = T.luck_stem_role("己", "丁")
    assert shape is not None
    assert f" · 그 천간이 오는 모양: 丁 — {shape}" in line
    # 대운 천간 壬(정재)도 같은 사전의 칸을 받는다 — 2027년은 壬辰 대운(2025~2035).
    wealth = next(x for x in block if x.startswith("재성 = "))
    assert f" · 그 천간이 오는 모양: 壬 — {T.luck_stem_role('己', '壬')}" in wealth
    # 지지로만 든 군(비겁 — 未·辰)과 원국 줄만 있는 블록에는 붙지 않는다.
    peer = next(x for x in block if x.startswith("비겁 = "))
    assert "이 기간에 드는 자리:" in peer and "그 천간이 오는 모양" not in peer
    assert all("그 천간이 오는 모양" not in x for x in T.element_mode_block(chart_b, [], "wealth"))
    # 한 줄에 싣는 문장 수 상한.
    monkeypatch.setattr(T, "MAX_STEM_SHAPES", 0)
    assert all(
        "그 천간이 오는 모양" not in x
        for x in T.element_mode_block(chart_b, [("2027", "")], "wealth")
    )
