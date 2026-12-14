"""오늘의 운세 일주 장면 한마디(docs/17 §41, 2026-12-01) + 일주 서사 5건 교정.

데굴님 결정: "새 장면문구를 살리고 일주 장면은 오늘의 운세에도 사용할께".

성공 조건
- 60일주 전부에 표시용 줄(해요체)이 있고 대하는 법 유무가 장면 칸과 같다. 2026-12-14(§50)부터
  표시용 줄은 장면 세 줄을 옮긴 것이 아니라 혼자 읽히는 두 문장이다(전수 검사 =
  test_ilju_standalone_lines_20261214.py).
- 카드에 보이는 줄은 사전에 있는 문장뿐이다(코드가 문장을 바꿔 쓰지 않는다).
- 날짜가 같으면 같은 줄, 풀 크기만큼의 날이면 모든 줄을 돈다. 일주마다 시작 위치가 달라 같은 날
  같은 일간의 카드들이 같은 줄을 보이지 않는다. 2026-12-01(§43): 말맛 사전의 일주·일간·일지 놀림이
  같은 회전에 들어가고 '더 보기'는 이어지는 세 줄이다.
- 2026-12-14(§49): 오늘 한 줄은 그 일주 고유 줄(표시용 장면·일주 놀림·말맛 사전의 일주 줄)에서만
  돌고, 일간·일지 공통 줄은 '더 보기' 세 줄로만 돈다(전수 검사 =
  test_daily_ilju_centered_20261214.py).
- 서비스가 캐시된 보드에 덧붙이되 카드 60장은 건드리지 않는다. 실패하면 한마디 없이 응답한다.
- 새 장면과 어긋나던 일주 5건의 서사·구절이 장면 쪽으로 맞춰졌다.
"""

from __future__ import annotations

import difflib
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from saju_api.services import daily_fortune_service as svc
from saju_engines import daily_ilju_fortune as v1
from saju_engines import daily_ilju_scene as scene_mod
from saju_engines.dictionaries import IljuFile, _lint_ilju
from saju_shared_types.daily_fortune import DailyFortuneBoard

_ILJU_PATH = Path(__file__).resolve().parents[2] / "dictionaries" / "interpretations" / "ilju.json"
_TODAY = date(2026, 12, 1)


@pytest.fixture(scope="module")
def ilju() -> dict:
    return json.loads(_ILJU_PATH.read_text(encoding="utf-8"))


def _lint(data: dict) -> list[str]:
    return _lint_ilju(IljuFile.model_validate(data))


# ── 사전 ─────────────────────────────────────────────────────────────


def test_every_ilju_has_display_lines_paired_with_scenes(ilju) -> None:
    """60일주 전부 표시용 줄 두 문장이 있고, 대하는 법 유무가 장면 칸과 같으며 해요체로 끝난다."""
    assert _lint(ilju) == []
    assert len(ilju["items"]) == 60
    for item in ilju["items"]:
        assert len(item["dailyScenes"]) == 2 and len(item["scenes"]) == 3, item["ganji"]
        assert ("dailyHowToTreat" in item) == ("howToTreat" in item), item["ganji"]
        shown = [*item["dailyScenes"], item.get("dailyHowToTreat") or "요."]
        assert all(line.endswith("요.") for line in shown), item["ganji"]


def test_display_lines_keep_the_scene_wording(ilju) -> None:
    """표시용 줄은 장면·대하는 법 문장과 같은 말이다 — 글자 유사도로 지킨다.

    2026-12-14(§50)부터 표시용 줄은 두 문장이다. 첫 문장 = 장면 첫 줄(속)과 둘째 줄(겉)을 한
    문장으로 이은 것(이음말이 달라 유사도 0.6 이상, 실측 최저 0.646), 둘째 문장 = 장면 셋째 줄에서
    '그래서'를 뗀 것(0.8 이상, 실측 최저 0.831). 대하는 법은 어미만 다르다(0.85 이상).

    뜻이 바뀐 줄이 섞이면 채팅·테마사주(평서체 칸)와 오늘의 운세(표시용 줄)가 다른 말을 하게 된다.
    """
    for item in ilju["items"]:
        inner, outer, result = item["scenes"]
        first, second = item["dailyScenes"]
        merged = f"{inner.split(' ', 1)[1]} {outer.split(' ', 1)[1]}"
        pairs = [(merged, first, 0.6), (result.split(" ", 1)[1], second, 0.8)]
        if "howToTreat" in item:
            pairs.append((item["howToTreat"], item["dailyHowToTreat"], 0.85))
        for plain, shown, floor in pairs:
            ratio = difflib.SequenceMatcher(None, plain, shown).ratio()
            assert ratio >= floor, (item["ganji"], plain, shown, ratio)


def test_reworded_display_line_is_caught(ilju) -> None:
    """반례 — 다른 일주의 문장이나 뜻을 바꿔 쓴 문장은 유사도 기준 아래로 떨어진다."""
    first, second = ilju["items"][0], ilju["items"][1]
    inner, outer, result = first["scenes"]
    merged = f"{inner.split(' ', 1)[1]} {outer.split(' ', 1)[1]}"
    assert difflib.SequenceMatcher(None, merged, second["dailyScenes"][0]).ratio() < 0.6
    assert difflib.SequenceMatcher(
        None, result.split(" ", 1)[1], second["dailyScenes"][1],
    ).ratio() < 0.8
    other = "새 일을 벌이기보다 하던 일을 지키는 편이에요."
    assert difflib.SequenceMatcher(None, merged, other).ratio() < 0.6


@pytest.mark.parametrize(("mutate", "needle"), [
    (lambda it: it["dailyScenes"].pop(), "dailyScenes 1줄 ≠ 2줄"),
    (lambda it: it.pop("dailyHowToTreat"), "유무가 howToTreat 와 다름"),
    (lambda it: it["dailyScenes"].__setitem__(0, "그림이 커서 답답해하기 쉽다."), "해요체"),
    (lambda it: it["dailyScenes"].__setitem__(0, "일간이 강해서 그림이 커요."), "명리 용어"),
    (lambda it: it["dailyScenes"].__setitem__(0, "반드시 끝까지 해내는 편이에요."), "단정 어휘"),
    (lambda it: it["dailyScenes"].__setitem__(0, "가" * 79 + "요."), "자 > 80"),
    (lambda it: it["dailyScenes"].__setitem__(1, it["dailyScenes"][0]), "같은 문장이 중복"),
    (lambda it: it.__setitem__("tease", "해고 통보를 받고도 웃는 쪽."), "닥치는 일"),
    (lambda it: it.__setitem__("tease", "천간 얘기만 나오면 눈이 반짝이는 쪽."), "명리 용어"),
])
def test_lint_catches_bad_display_lines(ilju, mutate, needle: str) -> None:
    """반례 — 짝 불일치·평서체·용어 노출·단정·길이·중복·닥치는 일 놀림."""
    data = json.loads(json.dumps(ilju))
    mutate(data["items"][0])  # 甲子 — 대하는 법이 있는 항목
    errors = _lint(data)
    assert any(needle in e for e in errors), errors


# ── 한마디 조립 ──────────────────────────────────────────────────────


def _own(item: dict) -> list[str]:
    """그 일주 고유 줄 — 표시용 장면, 일주 놀림, 말맛 사전의 그 일주 줄 순(오늘 한 줄이 도는 풀)."""
    base = [*item["dailyScenes"], item["tease"]]
    return [*base, *(t for t in scene_mod.own_teases(item["ganji"]) if t not in base)]


def _common(item: dict) -> list[str]:
    """그 일주 카드에 덧붙는 일간·일지 공통 줄('더 보기'가 도는 풀) — 고유 줄과 같은 문장은 뺀다."""
    own = _own(item)
    return [t for t in scene_mod.common_teases(item["ganji"]) if t not in own]


def _pool(item: dict) -> list[str]:
    """그 일주 카드에 보일 수 있는 줄 전부 — 고유 줄, 공통 줄 순."""
    return [*_own(item), *_common(item)]


def test_scenes_cover_sixty_ilju_from_dictionary_text(ilju) -> None:
    """60일주 전부 한마디가 있고, 보이는 문장은 전부 사전 원문이다(일주 사전 + 말맛 사전)."""
    scenes = scene_mod.build_ilju_scenes(_TODAY)
    assert [s.ilju for s in scenes] == [it["ganji"] for it in ilju["items"]]
    for s, item in zip(scenes, ilju["items"], strict=True):
        own, common = _own(item), _common(item)
        shown = [s.line, *s.more]
        assert len(shown) == len(set(shown)) == 1 + scene_mod.MAX_MORE_LINES
        # 오늘 한 줄은 고유 줄, '더 보기'는 공통 줄이 날짜로 돈 이어지는 세 줄이다(§49)
        assert s.line in own and s.line not in common, item["ganji"]
        at = common.index(s.more[0])
        steps = range(scene_mod.MAX_MORE_LINES)
        assert s.more == [common[(at + k) % len(common)] for k in steps], item["ganji"]
        assert s.kind == ("scene" if s.line in item["dailyScenes"] else "tease")
        assert s.how_to_treat == item.get("dailyHowToTreat")
        # 평서체 칸은 안 보인다
        assert all(plain not in shown for plain in item["scenes"])


def test_bank_teases_join_the_rotation(ilju) -> None:
    """말맛 사전의 그 일주 놀림은 회전에, 일간·일지 놀림은 '더 보기'에 들어간다(docs/17 §43·§49)."""
    sizes = [len(_pool(item)) for item in ilju["items"]]
    assert min(sizes) >= 3 + 4  # 일간 2줄·일지 2줄 이상은 사전 lint 가 보장한다
    assert min(len(_common(item)) for item in ilju["items"]) >= 4
    item = next(it for it in ilju["items"] if it["ganji"] == "乙卯")
    extra = scene_mod.bank_teases("乙卯")
    # 2026-12-02: 일화를 모르면 성향이 읽히지 않는 놀림 줄을 풀어 썼다(대조 문서 §16-5).
    assert any("늘 비상 상황처럼 아끼고" in t for t in extra)  # 일간 乙
    assert any("자기 끼니는 조용히 따로 챙기는" in t for t in extra)  # 일지 卯
    assert len(extra) == len(set(extra)) and item["tease"] not in extra


def test_bank_off_keeps_the_three_line_rotation(ilju, monkeypatch) -> None:
    """반례 — 말맛 사전을 끄면 종전처럼 장면 두 줄과 놀림 한 줄만 돈다."""
    from saju_engines import period_v2_config

    monkeypatch.setattr(period_v2_config, "SCENE_BANK_ENABLED", False)
    for s, item in zip(scene_mod.build_ilju_scenes(_TODAY), ilju["items"], strict=True):
        assert sorted([s.line, *s.more]) == sorted([*item["dailyScenes"], item["tease"]])


def test_rotation_is_deterministic_and_cycles_through_the_pool(ilju) -> None:
    """같은 날짜면 같은 줄, 풀 크기만큼의 날이 지나면 모든 줄을 한 번씩 돈다.

    오늘 한 줄은 고유 줄 풀을, '더 보기' 첫 줄은 공통 줄 풀을 각각 한 바퀴 돈다(§49).
    """
    first = scene_mod.build_ilju_scenes(_TODAY)
    assert first == scene_mod.build_ilju_scenes(_TODAY)
    item = ilju["items"][0]
    own, common = _own(item), _common(item)
    seen = [
        scene_mod.build_ilju_scenes(_TODAY + timedelta(days=n))[0].line for n in range(len(own))
    ]
    assert sorted(seen) == sorted(own)
    assert scene_mod.build_ilju_scenes(_TODAY + timedelta(days=len(own)))[0].line == first[0].line
    more_heads = [
        scene_mod.build_ilju_scenes(_TODAY + timedelta(days=n))[0].more[0]
        for n in range(len(common))
    ]
    assert sorted(more_heads) == sorted(common)


def test_same_day_cards_show_different_positions() -> None:
    """반례 — 시작 위치를 밀지 않으면 같은 일간의 카드 여섯 장이 같은 날 같은 일간 줄을 보인다."""
    scenes = scene_mod.build_ilju_scenes(_TODAY)
    by_stem: dict[str, list[str]] = {}
    for s in scenes:
        by_stem.setdefault(s.ilju[0], []).append(s.line)
    assert all(len(set(lines)) >= 5 for lines in by_stem.values()), by_stem
    assert {s.kind for s in scenes} == {"scene", "tease"}  # 장면 줄도 여전히 돈다


def test_items_without_display_lines_are_skipped(monkeypatch) -> None:
    """반례 — 표시용 줄이 없는 항목은 평서체 장면으로 대신 채우지 않고 건너뛴다."""
    from saju_engines import period_v2_config

    monkeypatch.setattr(period_v2_config, "SCENE_BANK_ENABLED", False)
    items = (
        {"ganji": "甲子", "scenes": ["평서체 장면 문장이다."], "tease": "놀림 줄인 쪽."},
        {"ganji": "乙丑", "dailyScenes": ["장면 줄이에요."], "tease": None},
    )
    scenes = scene_mod.build_ilju_scenes(_TODAY, items)
    assert [s.ilju for s in scenes] == ["乙丑"]
    assert scenes[0].line == "장면 줄이에요." and scenes[0].more == []
    assert scenes[0].kind == "scene" and scenes[0].how_to_treat is None


# ── 서비스: 캐시된 보드에 덧붙인다 ────────────────────────────────────


@pytest.fixture(scope="module")
def old_board() -> DailyFortuneBoard:
    """날짜 계약으로 만든 보드 — 운영(v2 채점)이 캐시에 넣는 보드와 같은 경로."""
    from saju_engines.daily_fortune_v2 import compute_board_v2

    return compute_board_v2(v1.build_day_context(_TODAY), v1.load_daily_dicts_for(_TODAY))


def test_overlay_adds_scenes_without_touching_cards(old_board) -> None:
    """한마디만 실리고 카드 60장·패널·버전은 그대로다."""
    assert old_board.ilju_scenes is None  # 엔진 보드에는 없다
    out = svc._with_ilju_scenes(old_board)
    assert out is not old_board
    assert out.fortunes == old_board.fortunes and out.top5 == old_board.top5
    assert out.content_version == old_board.content_version
    assert out.month_flow == old_board.month_flow and out.year_flow == old_board.year_flow
    assert out.ilju_scenes is not None
    assert [s.ilju for s in out.ilju_scenes] == [f.ilju for f in out.fortunes]


def test_overlay_returns_copies_not_cache(old_board) -> None:
    """응답 쪽 수정이 프로세스 캐시를 오염시키지 않는다."""
    first = svc._with_ilju_scenes(old_board)
    assert first.ilju_scenes is not None
    first.ilju_scenes[0].line = "바뀐 문장"
    second = svc._with_ilju_scenes(old_board)
    assert second.ilju_scenes is not None and second.ilju_scenes[0].line != "바뀐 문장"


def test_overlay_failure_or_empty_keeps_board(old_board, monkeypatch) -> None:
    """한마디 조립이 실패하거나 줄이 없으면 오늘의 운세 응답은 보드 그대로 나간다."""

    def boom(d: date) -> tuple:
        raise RuntimeError("사전 없음")

    monkeypatch.setattr(svc, "_current_ilju_scenes", boom)
    assert svc._with_ilju_scenes(old_board) is old_board
    monkeypatch.setattr(svc, "_current_ilju_scenes", lambda d: ())
    assert svc._with_ilju_scenes(old_board) is old_board


# ── 일주 서사 5건 — 새 장면 쪽으로 맞춤 ───────────────────────────────


@pytest.mark.parametrize(("ganji", "gone", "kept"), [
    ("丁卯", ["눈치가 빨라서", "섬세한 공감력"], ["배워 가며 애써서", "배워서라도 챙기려는"]),
    ("己卯", ["환경 변화에 빠르게 적응", "적응하는 유연함"],
     ["꾸준히 파고들어", "깊이 파고드는 꾸준함"]),
    ("乙卯", ["무리에 자연스럽게 스며들고", "타고난 친화력"],
     ["익숙한 사람들 곁에서", "오래 가는 연대"]),
    ("壬辰", ["판을 이끄는 카리스마", "독선"], ["두루 받아들이는", "마음이 없는 일에는"]),
    ("乙巳", ["평판에 마음이 출렁"], ["뒤처질까 늘 긴장", "스스로를 몰아세우기 쉬움"]),
])
def test_narrative_follows_new_scenes(ilju, ganji: str, gone: list[str], kept: list[str]) -> None:
    """서사·강점 구절에서 장면과 어긋나던 표현이 빠지고 장면과 같은 결의 표현이 들어갔다."""
    item = next(it for it in ilju["items"] if it["ganji"] == ganji)
    text = item["narrative"] + " ".join(item["traits"]["light"] + item["traits"]["shadow"])
    assert not [g for g in gone if g in text]
    assert not [k for k in kept if k not in text]
