"""오늘의 운세 일주 카드 — 일주 고유 줄이 중심, 일간·일지 공통 줄은 덧붙임(docs/17 §49, 2026-12-14).

데굴님: "(己亥 카드의 '힘든 일이 다 끝난 뒤에 나타나…' 줄) 이건 기토 성향이 아닌 것 같은데?" →
"기해일주만의 문제가 아닌 것 같아. 60일주 모두 전수 검사해" → "우리는 애초에 일주별 성향을
정리했던 결과가 있어. 그 내용을 중심으로 천간 혹은 지지별 공통 내용을 덧붙이는 게 맞을 것
같은데?" → "그래 진행해".

성공 조건
- 오늘 한 줄은 60일주 모두 그 일주 고유 줄(표시용 장면·일주 놀림·말맛 사전의 일주 줄)에서만 나온다.
  일간·일지 공통 줄은 '더 보기'에만 실린다.
- 일주의 정리된 성향과 뚜렷이 어긋나는 공통 줄 62쌍이 그 일주 카드에서 빠진다 — 사전의 제외 목록이
  검사에서 정한 62쌍과 정확히 같다(더도 덜도 없다). 같은 글자의 다른 일주 카드에는 그대로 실린다.
- 제외는 오늘의 운세 일주 카드에만 작용한다 — 일간 탭 한마디와 채팅·리포트 곁들임은 그대로다.
- 잘못 적은 제외 목록(다른 글자의 일주·중복·전부 제외·daily 아닌 줄·남는 줄 부족)은 lint 가 잡는다.
"""

from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from saju_api.services.manse_service import calculate
from saju_engines import daily_ilju_scene as scene_mod
from saju_engines import period_v2_config
from saju_engines import scene_bank as sb
from saju_engines.dictionaries import SceneBankFile, _lint_scene_bank
from saju_shared_types.birth_input import BirthInput

_DICT = Path(__file__).resolve().parents[2] / "dictionaries"
_TODAY = date(2026, 12, 14)
_STEMS = "甲乙丙丁戊己庚辛壬癸"
_BRANCHES = "子丑寅卯辰巳午未申酉戌亥"

#: 검사에서 정한 제외 — (조건, 문장 앞머리, 그 줄을 싣지 않는 일주들). 35줄 57쌍.
_SKIPS: list[tuple[str, str, tuple[str, ...]]] = [
    ("stem:甲", "싸울 힘은 넘치는데", ("甲子", "甲申")),
    ("stem:甲", "머리로는 다 아는데", ("甲午",)),
    ("stem:甲", "직함 하나만 달아 주면", ("甲辰", "甲午")),
    ("stem:甲", "하나 남은 걸 두고", ("甲辰",)),
    ("stem:乙", "누가 한 일인지 다 알면서도", ("乙酉",)),
    ("stem:丙", "잘하는 것도 못하는 것도", ("丙子",)),
    ("stem:丙", "싫은 티를 안 냈다고", ("丙子",)),
    ("stem:丁", "여러 사람한테 똑같이", ("丁卯", "丁未")),
    ("stem:丁", "쉬는 날에도 누가 불편해", ("丁卯",)),
    ("stem:丁", "좋아하면서 틱틱대는", ("丁卯", "丁丑", "丁未")),
    ("stem:戊", "누가 재미있다 싶으면", ("戊申", "戊戌")),
    ("stem:戊", "잘 져 줘서 성격 좋아", ("戊辰", "戊寅", "戊申")),
    ("stem:戊", "자기가 당한 쪽인데도", ("戊辰", "戊寅", "戊申")),
    ("stem:庚", "마음에 안 드는 곳에서는", ("庚辰", "庚寅", "庚戌")),
    ("stem:辛", "윗사람이든 아랫사람이든", ("辛亥",)),
    ("stem:辛", "다 끝난 줄 알았던 싸움도", ("辛巳", "辛亥")),
    ("stem:辛", "조금만 틀어져도 토라져서", ("辛亥",)),
    ("stem:壬", "겉으로는 듣고 있어도", ("壬寅",)),
    ("stem:壬", "급한 일에도 반응이", ("壬申", "壬寅")),
    ("stem:壬", "입이 무거워 보이지만", ("壬午",)),
    ("stem:壬", "세세한 숫자를 따지기보다", ("壬午",)),
    ("stem:壬", "처음부터 꼼꼼히 보겠다고", ("壬申", "壬戌")),
    ("stem:壬", "감정이 격해질 것 같으면", ("壬寅", "壬戌")),
    ("stem:壬", "똑바로 서 있는 일이", ("壬申", "壬午", "壬寅", "壬戌")),
    ("stem:癸", "일이 다 끝난 뒤에 나타났는데", ("癸未", "癸丑")),
    ("stem:癸", "보기 좋게 정리하기보다", ("癸酉",)),
    ("branch:子", "직접 웃기지는 못해도", ("庚子",)),
    ("branch:子", "신나서 하겠다고 나섰다가", ("甲子", "庚子")),
    ("daybranch:丑", "한번 우기기 시작하면", ("乙丑",)),
    ("branch:巳", "실제로 한 것보다", ("辛巳", "癸巳")),
    ("branch:申", "처음엔 누구보다 빨리 배우는데", ("壬申",)),
    ("branch:申", "웬만한 건 다 잘하면서도", ("丙申",)),
    ("branch:酉", "도와주겠다고 나섰다가", ("己酉",)),
    ("branch:亥", "힘든 일이 다 끝난 뒤에", ("己亥",)),
    ("branch:亥", "의지할 게 없어도", ("乙亥",)),
]
#: 未 일주 다섯 모두와 어긋나 제외 목록 대신 daily 표지를 뗀 줄(5쌍) — 채팅·리포트에는 남는다.
_UNDAILY = ("branch:未", "고민이 생기면 속에 담아 두지 못하고")
_PAIRS = [(when, head, ilju) for when, head, iljus in _SKIPS for ilju in iljus]


@pytest.fixture(scope="module")
def bank() -> dict:
    path = _DICT / "interpretations" / "scene_bank.json"
    return json.loads(path.read_text(encoding="utf-8"))


def _ilju_with(glyph: str) -> list[str]:
    """그 천간(또는 지지)이 든 60갑자 일주."""
    if glyph in _STEMS:
        parity = _STEMS.index(glyph) % 2
        return [glyph + b for n, b in enumerate(_BRANCHES) if n % 2 == parity]
    parity = _BRANCHES.index(glyph) % 2
    return [s + glyph for n, s in enumerate(_STEMS) if n % 2 == parity]


def _own(item: dict) -> list[str]:
    """그 일주 고유 줄 — 표시용 장면, 일주 놀림, 말맛 사전의 그 일주 줄."""
    base = [*item["dailyScenes"], item["tease"]]
    return [*base, *(t for t in scene_mod.own_teases(item["ganji"]) if t not in base)]


def _full(bank: dict, when: str, head: str) -> str:
    """사전에서 그 조건·앞머리의 문장 전체 — 하나뿐이어야 한다."""
    texts = [
        it["text"] for it in bank["items"] if it["when"] == when and it["text"].startswith(head)
    ]
    assert len(texts) == 1, (when, head, texts)
    return str(texts[0])


# ── 사전: 제외 목록이 검사 결과와 정확히 같다 ─────────────────────────


def test_skip_list_matches_the_audit_exactly(bank) -> None:
    """사전의 제외 쌍이 검사에서 정한 57쌍과 같고, 未 줄은 daily 가 아니다 — 합 62쌍."""
    assert _lint_scene_bank(SceneBankFile.model_validate(bank), _DICT) == []
    in_dict = {
        (it["when"], it["text"], ilju) for it in bank["items"] for ilju in it.get("dailySkip", [])
    }
    expected = {(when, _full(bank, when, head), ilju) for when, head, ilju in _PAIRS}
    assert in_dict == expected
    assert len(_PAIRS) == 57 and len(_SKIPS) == 35
    undaily = [
        it for it in bank["items"]
        if it["when"] == _UNDAILY[0] and it["text"].startswith(_UNDAILY[1])
    ]
    assert len(undaily) == 1 and not undaily[0].get("daily")  # 줄 자체는 남는다(채팅·리포트)
    assert len(_PAIRS) + len(_ilju_with("未")) == 62


@pytest.mark.parametrize(("when", "head", "ilju"), _PAIRS)
def test_skipped_line_is_off_that_card_only(bank, when: str, head: str, ilju: str) -> None:
    """뺀 줄은 그 일주 카드에 실리지 않고, 같은 글자의 나머지 일주 카드에는 그대로 실린다."""
    text = _full(bank, when, head)
    assert text not in scene_mod.bank_teases(ilju)
    skipped = set(next(iljus for w, h, iljus in _SKIPS if (w, h) == (when, head)))
    others = [g for g in _ilju_with(when[-1]) if g not in skipped]
    assert others, (when, head)  # 전부 빠지는 줄은 제외 목록이 아니라 daily 를 뗀다
    assert all(text in scene_mod.common_teases(g) for g in others), (when, head)


def test_line_that_fits_no_mi_card_left_daily(bank) -> None:
    """未 일주 다섯 모두와 어긋난 줄은 어느 未 카드에도 실리지 않는다."""
    text = _full(bank, *_UNDAILY)
    assert all(text not in scene_mod.bank_teases(g) for g in _ilju_with("未"))
    assert text not in sb.daily_lines_for("branch", "未")


def test_first_reported_line_stays_where_it_fits(bank) -> None:
    """처음 짚인 줄 — 己亥 카드에는 한 바퀴를 돌아도 없고, 기록과 맞는 丁亥·癸亥 카드에는 있다."""
    text = _full(bank, "branch:亥", "힘든 일이 다 끝난 뒤에")
    items = {it["ganji"]: (n, it) for n, it in enumerate(scene_mod.load_ilju_items())}

    def shown_over_cycle(ganji: str) -> set[str]:
        index, item = items[ganji]
        days = len(scene_mod.bank_teases(ganji)) + len(_own(item))
        out: set[str] = set()
        for n in range(days):
            scene = scene_mod.ilju_scene(item, index, _TODAY + timedelta(days=n))
            assert scene is not None
            out.update([scene.line, *scene.more])
        return out

    assert text not in shown_over_cycle("己亥")
    assert text in shown_over_cycle("丁亥") and text in shown_over_cycle("癸亥")


# ── 회전: 오늘 한 줄은 고유 줄, 공통 줄은 '더 보기' ────────────────────


def test_headline_is_always_the_iljus_own_line() -> None:
    """60일주 × 40일 — 오늘 한 줄은 고유 줄뿐이고, '더 보기'는 그 카드에 허용된 공통 줄뿐이다."""
    items = scene_mod.load_ilju_items()
    for n in range(40):
        day = _TODAY + timedelta(days=n)
        for scene, item in zip(scene_mod.build_ilju_scenes(day), items, strict=True):
            own = _own(item)
            common = [t for t in scene_mod.common_teases(scene.ilju) if t not in own]
            assert scene.line in own, (day, scene.ilju)
            assert scene.line not in common, (day, scene.ilju)
            assert len(scene.more) == scene_mod.MAX_MORE_LINES
            assert all(line in common for line in scene.more), (day, scene.ilju)


def test_mixed_rotation_would_have_put_common_lines_up_front() -> None:
    """반례 — 종전처럼 고유 줄과 공통 줄을 섞어 돌리면 같은 날 카드 대부분의 얼굴이 공통 줄이다."""
    items = scene_mod.load_ilju_items()
    common_faces = 0
    for index, item in enumerate(items):
        own = _own(item)
        pool = [*own, *(t for t in scene_mod.common_teases(item["ganji"]) if t not in own)]
        if pool[(_TODAY.toordinal() + index) % len(pool)] not in own:
            common_faces += 1
    assert common_faces > 30, common_faces
    assert all(s.line in _own(it) for s, it in zip(
        scene_mod.build_ilju_scenes(_TODAY), items, strict=True,
    ))


def test_more_falls_back_to_own_lines_without_the_bank(monkeypatch) -> None:
    """말맛 사전을 끄면 공통 줄이 없으므로 '더 보기'는 이어지는 고유 줄로 채운다."""
    monkeypatch.setattr(period_v2_config, "SCENE_BANK_ENABLED", False)
    items = scene_mod.load_ilju_items()
    for scene, item in zip(scene_mod.build_ilju_scenes(_TODAY), items, strict=True):
        base = [*item["dailyScenes"], item["tease"]]
        at = base.index(scene.line)
        assert scene.more == [base[(at + k) % len(base)] for k in range(1, len(base))]


# ── 제외는 일주 카드에만 작용한다 ─────────────────────────────────────


def test_stem_tab_quips_ignore_the_skip_list(bank) -> None:
    """일간 탭 한마디는 일주를 모르는 자리라 뺀 줄도 그대로 후보에 있다."""
    for when, head, _iljus in _SKIPS:
        if when.startswith("stem:"):
            assert _full(bank, when, head) in scene_mod.stem_quips(when[-1]), (when, head)


def test_chat_aside_still_matches_skipped_lines(bank) -> None:
    """채팅·리포트 곁들임(`matched_items`)은 제외 목록을 읽지 않는다 — 丙子 명식에 丙 줄이 성립."""
    chart = calculate(BirthInput(
        birth_date=date(1988, 7, 20), birth_time="10:00:00", birth_place_name="서울",
        gender="female",
    ))
    assert f"{chart.pillars.day.stem}{chart.pillars.day.branch}" == "丙子"
    text = _full(bank, "stem:丙", "잘하는 것도 못하는 것도")
    assert text not in scene_mod.bank_teases("丙子")
    assert text in [it["text"] for it in sb.matched_items(chart, {"self"})]


# ── lint 반례 ────────────────────────────────────────────────────────


def _item(data: dict, when: str, head: str) -> dict:
    return next(
        it for it in data["items"] if it["when"] == when and it["text"].startswith(head)
    )


def _skip_all_but_one_ding_line(data: dict) -> None:
    """丁卯 카드에서 丁 줄을 하나만 남긴다 — 남는 줄 부족."""
    lines = [
        it for it in data["items"]
        if it["when"] == "stem:丁" and it.get("daily") and "丁卯" not in it.get("dailySkip", [])
    ]
    for it in lines[1:]:
        it["dailySkip"] = sorted({*it.get("dailySkip", []), "丁卯"})


@pytest.mark.parametrize(("mutate", "needle"), [
    (lambda d: _item(d, "stem:甲", "싸울 힘은").__setitem__("dailySkip", ["乙丑"]),
     "甲 이 든 일주가 아님"),
    (lambda d: _item(d, "stem:甲", "싸울 힘은").__setitem__("dailySkip", ["甲丑"]),
     "甲 이 든 일주가 아님"),
    (lambda d: _item(d, "branch:亥", "힘든 일이").__setitem__("dailySkip", ["己亥", "己亥"]),
     "같은 일주가 중복"),
    (lambda d: _item(d, "branch:亥", "힘든 일이").__setitem__(
        "dailySkip", ["乙亥", "丁亥", "己亥", "辛亥", "癸亥"]), "daily 를 뗀다"),
    (lambda d: _item(d, "branch:未", "고민이 생기면").__setitem__("dailySkip", ["乙未"]),
     "daily 줄에만 둔다"),
    (lambda d: next(
        it for it in d["items"] if it["when"] == "ilju:己亥" and it.get("daily")
    ).__setitem__("dailySkip", ["己亥"]), "daily 줄에만 둔다"),
    (_skip_all_but_one_ding_line, "丁卯 카드에 남는 stem:丁 daily 줄 1개 < 2"),
])
def test_lint_catches_bad_skip_lists(bank, mutate, needle: str) -> None:
    """반례 — 다른 글자의 일주·없는 일주·중복·전부 제외·daily 아닌 줄·일주 줄·남는 줄 부족."""
    data = copy.deepcopy(bank)
    mutate(data)
    errors = _lint_scene_bank(SceneBankFile.model_validate(data), _DICT)
    assert any(needle in e for e in errors), errors
