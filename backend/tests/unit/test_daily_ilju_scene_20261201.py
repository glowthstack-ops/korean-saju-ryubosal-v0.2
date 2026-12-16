"""오늘의 운세 일주 장면 한마디(docs/17 §41, 2026-12-01) + 일주 서사 5건 교정.

데굴님 결정: "새 장면문구를 살리고 일주 장면은 오늘의 운세에도 사용할께".

성공 조건
- 60일주 전부에 표시용 줄(해요체)이 있고 대하는 법 유무가 장면 칸과 같다.
- 카드에 보이는 줄은 사전에 있는 문장뿐이다(코드가 문장을 바꿔 쓰지 않는다).
- 2026-12-16(§51): 카드는 날짜로 돌지 않는다 — 일주마다 성향 세 문장이 늘 보이고 상황별 줄·고유
  놀림·대하는 법은 접힌다. 일간·일지 공통 줄은 싣지 않는다(전수 검사 =
  test_daily_ilju_fixed_20261216.py). 종전의 회전(§41·§43·§49)과 두 문장 틀(§50)을 지키던 검사는
  이 파일에서 걷어 냈다 — 표시용 성향 문장은 이제 장면 세 줄(채팅·리포트용)을 옮긴 것이 아니다.
- 서비스가 캐시된 보드에 덧붙이되 카드 60장은 건드리지 않는다. 실패하면 한마디 없이 응답한다.
- 새 장면과 어긋나던 일주 5건의 서사·구절이 장면 쪽으로 맞춰졌다.
"""

from __future__ import annotations

import difflib
import json
from datetime import date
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
    """60일주 전부 성향 세 문장·상황별 세 줄이 있고, 대하는 법 유무가 장면 칸과 같으며 해요체다."""
    assert _lint(ilju) == []
    assert len(ilju["items"]) == 60
    for item in ilju["items"]:
        assert len(item["dailyScenes"]) == 3 and len(item["scenes"]) == 3, item["ganji"]
        assert sorted(item["dailyPatterns"]) == ["bond", "crisis", "group"], item["ganji"]
        assert ("dailyHowToTreat" in item) == ("howToTreat" in item), item["ganji"]
        shown = [
            *item["dailyScenes"], *item["dailyPatterns"].values(),
            item.get("dailyHowToTreat") or "요.",
        ]
        assert all(line.endswith("요.") for line in shown), item["ganji"]


def test_how_to_treat_keeps_the_plain_wording(ilju) -> None:
    """표시용 대하는 법은 평서체 칸과 같은 말이다 — 어미만 다르다(글자 유사도 0.85 이상).

    성향 문장(dailyScenes)은 1.7.0(§51)부터 장면 세 줄을 옮긴 것이 아니라 그 일주만의 판단을 따로
    적은 것이라 이 대조에서 뺀다. 대하는 법은 여전히 채팅·테마사주(평서체)와 오늘의 운세가
    같은 말을 한다.
    """
    paired = 0
    for item in ilju["items"]:
        if "howToTreat" not in item:
            continue
        paired += 1
        ratio = difflib.SequenceMatcher(
            None, item["howToTreat"], item["dailyHowToTreat"],
        ).ratio()
        assert ratio >= 0.85, (item["ganji"], ratio)
    assert paired >= 30


def test_reworded_how_to_treat_is_caught(ilju) -> None:
    """반례 — 다른 일주의 대하는 법은 유사도 기준 아래로 떨어진다."""
    pairs = [it for it in ilju["items"] if "howToTreat" in it]
    first, second = pairs[0], pairs[1]
    assert difflib.SequenceMatcher(
        None, first["howToTreat"], second["dailyHowToTreat"],
    ).ratio() < 0.85


@pytest.mark.parametrize(("mutate", "needle"), [
    (lambda it: it["dailyScenes"].pop(), "dailyScenes 2줄 ≠ 3줄"),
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


# ── 카드 조립 ────────────────────────────────────────────────────────


def test_scenes_cover_sixty_ilju_from_dictionary_text(ilju) -> None:
    """60일주 전부 성향 카드가 있고, 보이는 문장은 전부 일주 사전의 표시용 칸 원문이다."""
    scenes = scene_mod.build_ilju_scenes()
    assert [s.ilju for s in scenes] == [it["ganji"] for it in ilju["items"]]
    for s, item in zip(scenes, ilju["items"], strict=True):
        assert s.traits == item["dailyScenes"]
        assert {row.kind: row.text for row in s.situations} == item["dailyPatterns"]
        assert s.teases == item.get("dailyTeases", [])
        assert s.how_to_treat == item.get("dailyHowToTreat")
        shown = [*s.traits, *(row.text for row in s.situations), *s.teases]
        # 평서체 칸은 안 보인다
        assert all(plain not in shown for plain in item["scenes"])


def test_bank_lines_stay_in_the_dictionary_but_off_the_card(ilju) -> None:
    """말맛 사전의 일간·일지 놀림은 사전에 그대로 있고(검수용 조회), 일주 카드에는 실리지 않는다.

    종전(docs/17 §43·§49)에는 같은 회전·'더 보기'에 들어갔다. §51 부터 카드는 일주 고유 줄만 싣는다.
    """
    extra = scene_mod.bank_teases("乙卯")
    # 2026-12-02: 일화를 모르면 성향이 읽히지 않는 놀림 줄을 풀어 썼다(대조 문서 §16-5).
    stem_line = next(t for t in extra if "늘 비상 상황처럼 아끼고" in t)  # 일간 乙
    branch_line = next(t for t in extra if "자기 끼니는 조용히 따로 챙기는" in t)  # 일지 卯
    assert len(extra) == len(set(extra))
    card = next(s for s in scene_mod.build_ilju_scenes() if s.ilju == "乙卯")
    shown = [*card.traits, *(row.text for row in card.situations), *card.teases]
    assert stem_line not in shown and branch_line not in shown
    assert min(len(scene_mod.common_teases(it["ganji"])) for it in ilju["items"]) >= 4


def test_bank_switch_does_not_change_the_card(monkeypatch) -> None:
    """말맛 사전을 꺼도 카드는 그대로다 — 카드에 싣는 줄은 전부 일주 사전에 적혀 있다(§51)."""
    from saju_engines import period_v2_config

    on = scene_mod.build_ilju_scenes()
    monkeypatch.setattr(period_v2_config, "SCENE_BANK_ENABLED", False)
    assert scene_mod.own_teases("甲子") == []  # 꺼진 것은 맞다
    assert scene_mod.build_ilju_scenes() == on


def test_cards_of_one_stem_do_not_open_with_the_same_words() -> None:
    """같은 일간의 카드 여섯 장이 첫 문장을 같은 말로 시작하지 않는다(앞 여섯 글자)."""
    by_stem: dict[str, list[str]] = {}
    for s in scene_mod.build_ilju_scenes():
        by_stem.setdefault(s.ilju[0], []).append(s.traits[0].replace(" ", "")[:6])
    assert all(len(set(heads)) == 6 for heads in by_stem.values()), by_stem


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
    first.ilju_scenes[0].traits[0] = "바뀐 문장"
    second = svc._with_ilju_scenes(old_board)
    assert second.ilju_scenes is not None and second.ilju_scenes[0].traits[0] != "바뀐 문장"


def test_overlay_failure_or_empty_keeps_board(old_board, monkeypatch) -> None:
    """한마디 조립이 실패하거나 줄이 없으면 오늘의 운세 응답은 보드 그대로 나간다."""

    def boom() -> tuple:
        raise RuntimeError("사전 없음")

    monkeypatch.setattr(svc, "_current_ilju_scenes", boom)
    assert svc._with_ilju_scenes(old_board) is old_board
    monkeypatch.setattr(svc, "_current_ilju_scenes", lambda: ())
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
