"""오늘의 운세 일주 카드 — 날짜로 돌리지 않고 일주마다 고정(docs/17 §51, 2026-12-16).

데굴님: "오늘의 운세에서 일주별 특징이 고정되지 않고 돌려쓰는 것 같은 느낌이야. 왜 그렇게 됐는지를
파악하고 이전 제공한 원문을 바탕으로한 사전을 검토 후에 제대로된 일주별 특징을 제공해야할 것 같아."
→ 원인(얼굴 줄 날짜 회전·'더 보기'가 전부 일간·일지 공통 줄·성향 첫 문장이 천간 뜻+지지 방식 조합)과
제안(고정 구조 + 성향 세 문장 60일주 재작성)에 "그래 제안대로 진행할께".

성공 조건
- 카드 내용이 날짜와 무관하다 — 어느 날짜 보드에도 같은 성향 카드가 실린다.
- 늘 보이는 줄은 그 일주만의 성향 세 문장이고, 펼치면 상황별 세 줄(급할 때 → 무리 안에서 → 가까운
  사람에게)·그 일주 고유 놀림·대하는 법이다. 전부 사전에 있는 문장 그대로다.
- 일간·일지 공통 줄은 어느 카드에도 없다.
- 카드에 실린 줄은 한 일주에만 있다(같은 문장 없음). 서로 다른 일주의 성향 문장·상황 줄은 아홉 글자
  넘게 이어지는 같은 구절을 나눠 쓰지 않는다 — 종전에는 같은 일간·일지끼리 절이 통째로 같았다.
- 한 카드 안에서 성향 문장과 상황 줄이 같은 말을 되풀이하지 않고, 카드에 실은 놀림 줄도 성향 문장과
  같은 말이 아니다.
- 첫 문장은 원문이 그 일주를 직접 말한 판단이다(대표 일주 표본).
"""

from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from saju_api.services import daily_fortune_service as svc
from saju_engines import daily_ilju_fortune as v1
from saju_engines import daily_ilju_scene as scene_mod
from saju_engines import scene_bank as sb
from saju_engines.dictionaries import (
    IljuFile,
    SceneBankFile,
    _ilju_card_tease_errors,
    _lint_ilju,
)

_INTERP = Path(__file__).resolve().parents[2] / "dictionaries" / "interpretations"
_TODAY = date(2026, 12, 16)
_KINDS = ("crisis", "group", "bond")

#: 서로 다른 일주의 표시용 문장이 나눠 쓸 수 없는 구절 길이(공백 제외 글자 수).
_CROSS_RUN = 9
#: 한 카드 안에서 성향 문장·상황 줄끼리 나눠 쓸 수 없는 구절 길이.
_OWN_RUN = 7
#: 카드에 실은 놀림 줄이 그 카드의 성향 문장·상황 줄과 나눠 쓸 수 없는 구절 길이.
_TEASE_RUN = 6


@pytest.fixture(scope="module")
def ilju() -> dict:
    return json.loads((_INTERP / "ilju.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def bank() -> dict:
    return json.loads((_INTERP / "scene_bank.json").read_text(encoding="utf-8"))


def _lint(data: dict) -> list[str]:
    return _lint_ilju(IljuFile.model_validate(data))


def _sentences(item: dict) -> list[str]:
    """그 일주 카드의 성향 문장 세 줄 + 상황별 세 줄."""
    return [*item["dailyScenes"], *(item["dailyPatterns"][k] for k in _KINDS)]


def _grams(text: str, size: int) -> set[str]:
    """공백을 뺀 문장의 연속 글자 묶음 — 같은 구절을 나눠 쓰는지 볼 때 쓴다."""
    flat = text.replace(" ", "")
    return {flat[i : i + size] for i in range(len(flat) - size + 1)}


def _shared_runs(items: list[dict], size: int) -> list[tuple[str, str, str]]:
    """서로 다른 일주의 표시용 문장이 같이 쓰는 구절 — (먼저 나온 일주, 뒤 일주, 구절)."""
    owner: dict[str, str] = {}
    found: list[tuple[str, str, str]] = []
    for item in items:
        mine: set[str] = set()
        for line in _sentences(item):
            mine |= _grams(line, size)
        for gram in sorted(mine):
            first = owner.setdefault(gram, item["ganji"])
            if first != item["ganji"]:
                found.append((first, item["ganji"], gram))
    return found


# ── 고정: 날짜와 무관하다 ─────────────────────────────────────────────


def test_card_does_not_depend_on_the_date() -> None:
    """서로 다른 날짜의 보드에 실리는 성향 카드가 60장 모두 같다(40일)."""
    first_board = v1.compute_board(v1.build_day_context(_TODAY), v1.load_daily_dicts_for(_TODAY))
    first = svc._with_ilju_scenes(first_board).ilju_scenes
    assert first is not None and len(first) == 60
    for offset in (1, 2, 7, 30, 39):
        day = _TODAY + timedelta(days=offset)
        board = first_board.model_copy(update={"fortune_date": day})
        assert svc._with_ilju_scenes(board).ilju_scenes == first, day
    assert scene_mod.build_ilju_scenes() == list(first)


def test_old_rotation_rule_would_have_changed_the_face_line(ilju) -> None:
    """반례 — 종전 규칙(날짜 서수 + 일주 순번으로 고유 줄을 돌림)이면 이틀 연속 같은 줄이 아니다."""
    changed = 0
    for index, item in enumerate(ilju["items"]):
        own = [*item["dailyScenes"], item["tease"], *scene_mod.own_teases(item["ganji"])]
        own = list(dict.fromkeys(own))
        today = own[(_TODAY.toordinal() + index) % len(own)]
        tomorrow = own[(_TODAY.toordinal() + 1 + index) % len(own)]
        changed += today != tomorrow
    assert changed == 60  # 풀이 두 줄 이상이면 매일 바뀐다 — 지금은 한 줄도 바뀌지 않는다


# ── 구조: 성향 세 문장 + 상황별 세 줄 + 고유 놀림 + 대하는 법 ─────────


def test_card_shows_dictionary_text_in_the_fixed_layout(ilju) -> None:
    """60일주 — 성향 세 문장이 사전 순서 그대로, 상황별 줄은 정해진 순서로, 전부 사전 원문이다."""
    assert ilju["version"] == "1.7.0" and _lint(ilju) == []
    scenes = scene_mod.build_ilju_scenes()
    assert [s.ilju for s in scenes] == [it["ganji"] for it in ilju["items"]]
    for scene, item in zip(scenes, ilju["items"], strict=True):
        assert scene.traits == item["dailyScenes"] and len(scene.traits) == 3, item["ganji"]
        assert [row.kind for row in scene.situations] == list(_KINDS), item["ganji"]
        assert [row.text for row in scene.situations] == [
            item["dailyPatterns"][k] for k in _KINDS
        ], item["ganji"]
        assert scene.teases == item.get("dailyTeases", []), item["ganji"]
        assert scene.how_to_treat == item.get("dailyHowToTreat"), item["ganji"]
        shown = [*scene.traits, *(r.text for r in scene.situations), *scene.teases]
        assert len(shown) == len(set(shown)), item["ganji"]
        # 채팅·리포트용 평서체 칸은 카드에 보이지 않는다
        plain = [*item["scenes"], *item["patterns"].values()]
        assert not [line for line in plain if line in shown], item["ganji"]


def test_items_without_trait_sentences_are_skipped() -> None:
    """반례 — 성향 문장이 없는 항목은 평서체 장면으로 대신 채우지 않고 건너뛴다."""
    items = (
        {"ganji": "甲子", "scenes": ["평서체 장면 문장이다."], "tease": "놀림 줄인 사람."},
        {"ganji": "乙丑", "dailyScenes": ["성향 문장이에요."], "tease": "놀림 줄인 사람."},
    )
    scenes = scene_mod.build_ilju_scenes(items)
    assert [s.ilju for s in scenes] == ["乙丑"]
    assert scenes[0].traits == ["성향 문장이에요."]
    # 사전이 고르지 않은 놀림 줄(tease)·없는 상황 줄은 코드가 채워 넣지 않는다
    assert scenes[0].situations == [] and scenes[0].teases == []
    assert scenes[0].how_to_treat is None


def test_partial_situations_keep_the_order() -> None:
    """상황 줄이 일부만 있어도 급할 때 → 무리 안에서 → 가까운 사람에게 순서를 지킨다."""
    item = {
        "ganji": "甲子", "dailyScenes": ["성향 문장이에요."],
        "dailyPatterns": {
            "bond": "가까운 사람에게 하는 행동이에요.", "crisis": "급할 때 행동이에요.",
        },
        "dailyTeases": ["놀림 줄인 사람."],
    }
    scene = scene_mod.ilju_scene(item)
    assert scene is not None
    assert [row.kind for row in scene.situations] == ["crisis", "bond"]
    assert scene.teases == ["놀림 줄인 사람."]


# ── 공통 줄은 카드에 없다 ─────────────────────────────────────────────


def test_no_card_carries_stem_or_branch_common_lines(ilju) -> None:
    """60일주 — 일간·일지 공통 줄(말맛 사전 stem·branch·daybranch)은 어느 카드에도 실리지 않는다."""
    for scene in scene_mod.build_ilju_scenes():
        stem, branch = scene.ilju[0], scene.ilju[1]
        common = {
            *sb.daily_lines_for("stem", stem), *sb.daily_lines_for("branch", branch),
            *sb.daily_lines_for("daybranch", branch),
        }
        assert len(common) >= 4, scene.ilju  # 견줄 공통 줄이 실제로 있다
        shown = {*scene.traits, *(r.text for r in scene.situations), *scene.teases}
        assert not shown & common, (scene.ilju, shown & common)


def test_old_more_lines_were_all_shared_with_other_iljus() -> None:
    """반례 — 종전 '더 보기'가 싣던 공통 줄은 한 줄도 빠짐없이 다른 일주 카드에도 실리는 줄이다."""
    cards: dict[str, set[str]] = {}
    for item in scene_mod.load_ilju_items():
        for line in scene_mod.common_teases(item["ganji"]):
            cards.setdefault(line, set()).add(item["ganji"])
    assert len(cards) > 150
    assert min(len(iljus) for iljus in cards.values()) >= 2


# ── 일주마다 고유하다 ─────────────────────────────────────────────────


def test_every_card_line_belongs_to_one_ilju_only() -> None:
    """카드에 실린 줄(성향·상황·놀림)은 60일주를 통틀어 같은 문장이 없다."""
    owner: dict[str, str] = {}
    for scene in scene_mod.build_ilju_scenes():
        for line in (*scene.traits, *(r.text for r in scene.situations), *scene.teases):
            assert owner.setdefault(line, scene.ilju) == scene.ilju, (line, owner[line])
    assert len(owner) >= 60 * 6


def test_iljus_do_not_share_clauses(ilju) -> None:
    """서로 다른 일주의 성향 문장·상황 줄은 아홉 글자 넘게 이어지는 같은 구절을 나눠 쓰지 않는다."""
    assert _shared_runs(ilju["items"], _CROSS_RUN) == []


def test_shared_clause_between_two_iljus_is_caught(ilju) -> None:
    """반례 — 종전처럼 같은 지지의 두 일주가 뒤 절을 같이 쓰면 구절 검사에 걸린다(辛丑·癸丑)."""
    data = copy.deepcopy(ilju)
    by = {it["ganji"]: it for it in data["items"]}
    by["辛丑"]["dailyScenes"][0] = "엉킨 것을 바로잡고 싶어 하고, 묵묵히 일을 하고 있어요."
    by["癸丑"]["dailyScenes"][0] = "조용히 다 헤아려 두고 싶어 하고, 묵묵히 일을 하고 있어요."
    found = _shared_runs(data["items"], _CROSS_RUN)
    assert {(a, b) for a, b, _gram in found} == {("辛丑", "癸丑")}


def test_trait_and_situation_lines_do_not_repeat_each_other(ilju) -> None:
    """한 카드 안에서 성향 문장과 상황 줄 여섯 줄은 같은 구절을 되풀이하지 않는다."""
    for item in ilju["items"]:
        seen: dict[str, str] = {}
        for line in _sentences(item):
            for gram in _grams(line, _OWN_RUN):
                assert seen.setdefault(gram, line) == line, (item["ganji"], gram)


def test_card_teases_do_not_repeat_the_trait_sentences(ilju) -> None:
    """카드에 실은 놀림 줄은 그 카드의 성향 문장·상황 줄과 같은 말이 아니다."""
    picked = 0
    for item in ilju["items"]:
        own: set[str] = set()
        for line in _sentences(item):
            own |= _grams(line, _TEASE_RUN)
        for tease in item.get("dailyTeases", []):
            picked += 1
            assert not _grams(tease, _TEASE_RUN) & own, (item["ganji"], tease)
    assert picked >= 80  # 놀림 줄이 실제로 실린다(60일주 가운데 56일주)


def test_tease_that_restates_a_trait_is_left_out(ilju) -> None:
    """반례 — 성향 첫 문장과 같은 말인 놀림 줄은 카드에 고르지 않았고, 골랐다면 검사에 걸린다."""
    item = next(it for it in ilju["items"] if it["ganji"] == "丙寅")
    assert item["tease"].startswith("자기가 해 보고 좋았던 것은")
    assert item["dailyScenes"][0].startswith("자기가 해 보고 좋았던 것은")
    assert item["tease"] not in item["dailyTeases"]
    own: set[str] = set()
    for line in _sentences(item):
        own |= _grams(line, _TEASE_RUN)
    assert _grams(item["tease"], _TEASE_RUN) & own


# ── 첫 문장 = 원문이 그 일주를 직접 말한 판단 ─────────────────────────


@pytest.mark.parametrize(("ganji", "needles"), [
    ("癸酉", ("머리가 좋고", "빈틈없이")),
    ("丁卯", ("딱딱해 보이는데", "친해질수록")),
    ("戊辰", ("확고하고", "주변을 자기 쪽으로 바꾸려")),
    ("甲辰", ("주변이 알아서 자리를 내주고",)),
    ("丙戌", ("제가 하겠습니다", "손해 보는 사람처럼")),
    ("壬子", ("자기 마음대로", "티가 나지 않아요")),
    ("庚申", ("잔소리 대신", "말없이 마음에서 정리")),
    ("辛丑", ("힘을 빼고 할 때", "작정하고 꼼꼼히")),
    ("乙酉", ("두루뭉술하게 넘기지 못해서", "그 자리에서 짚어요")),
    ("戊子", ("확답을 끝까지 미뤄요",)),
])
def test_first_sentence_is_the_direct_judgment(ilju, ganji: str, needles: tuple[str, ...]) -> None:
    """대표 일주 — 첫 문장에 원문이 그 일주를 직접 말한 판단이 들어 있다."""
    item = next(it for it in ilju["items"] if it["ganji"] == ganji)
    first = item["dailyScenes"][0]
    assert not [n for n in needles if n not in first], first


def test_stem_meaning_plus_branch_manner_openers_are_gone(ilju) -> None:
    """종전 첫 문장(천간 뜻 + 지지 방식 조합)의 되풀이 절이 60일주 어디에도 없다.

    종전에는 같은 일간의 여섯 일주가 앞 절을, 같은 일지의 다섯 일주가 뒤 절을 거의 같은 말로 썼다
    (예: 己 '일이 실제로 되게 만들고 싶어', 酉 '정해진 대로 가지런히',
    丑 '묵묵히 일을 하고 있어요').
    """
    old_clauses = (
        "일이 실제로 되게 만들고 싶어", "어떻게든 끝까지 살아남으려고", "묵묵히 일을 하고 있어요",
        "평소에는 조심스럽게 참고 버티는", "자기 사람을 따뜻하게 챙기고 싶",
        "앞장서서 끌고 가고 싶은데",
    )
    shown = [line for it in ilju["items"] for line in it["dailyScenes"]]
    assert not [(c, line) for c in old_clauses for line in shown if c in line]
    # 한 줄씩 읽어도 뜻이 서야 한다 — 속/겉 틀의 머리말로 시작하는 문장이 없다
    assert not [line for line in shown if line.startswith(("속으로는 ", "겉으로는 ", "그래서 "))]


# ── lint 반례 ────────────────────────────────────────────────────────


@pytest.mark.parametrize(("mutate", "needle"), [
    (lambda d: d["items"][0].pop("dailyPatterns"), "dailyPatterns 없음"),
    (lambda d: d["items"][0]["dailyPatterns"].__setitem__(
        "crisis", "급할 때는 자기 판단대로 움직인다."), "해요체"),
    (lambda d: d["items"][0]["dailyPatterns"].__setitem__(
        "group", "평소에는 맨 앞에 서게 되고 다른 말이 별로 안 나와요."),
     "앞 문장에 기대는 말로 시작"),
    (lambda d: d["items"][0]["dailyPatterns"].__setitem__(
        "bond", "일간이 강해서 자기 사람들을 한 식구처럼 챙겨요."), "명리 용어"),
    (lambda d: d["items"][0]["dailyPatterns"].__setitem__(
        "bond", d["items"][0]["dailyScenes"][0]), "같은 문장이 중복"),
    (lambda d: d["items"][0]["dailyPatterns"].__setitem__(
        "crisis", "기숙사에서도 자기 판단대로 움직이고 멀쩡한 얼굴로 돌아와요."),
     "특정 작품·세계관 낱말"),
    (lambda d: d["items"][0].__setitem__("dailyTeases", ["맨 꼭대기를 목표로 적어 놓는 쪽."]),
     "'~사람.' 꼴이 아님"),
    (lambda d: d["items"][0].__setitem__("dailyTeases", ["해고 통보를 받고도 웃는 사람."]),
     "닥치는 일"),
    (lambda d: d["items"][1]["dailyScenes"].__setitem__(0, d["items"][0]["dailyScenes"][0]),
     "표시용 줄이 甲子 와 같음"),
    (lambda d: d["items"][1].__setitem__("dailyTeases", [d["items"][0]["dailyTeases"][0]]),
     "표시용 줄이 甲子 와 같음"),
])
def test_lint_catches_bad_fixed_lines(ilju, mutate, needle: str) -> None:
    """반례 — 상황 줄 없음·평서체·조각 머리말·용어·카드 안 중복·작품 낱말·놀림 꼴·
    일주 간 같은 줄."""
    data = copy.deepcopy(ilju)
    mutate(data)
    errors = _lint(data)
    assert any(needle in e for e in errors), errors


def test_card_teases_must_come_from_that_iljus_own_lines(ilju, bank, tmp_path: Path) -> None:
    """카드 놀림 줄은 그 일주의 놀림 줄에서 고른 것이어야 한다 — 다른 일주 줄·새로 쓴 줄은
    걸린다."""
    file = SceneBankFile.model_validate(bank)
    assert _ilju_card_tease_errors(file, _INTERP.parent) == []
    (tmp_path / "interpretations").mkdir()
    data = copy.deepcopy(ilju)
    by = {it["ganji"]: it for it in data["items"]}
    by["甲子"]["dailyTeases"] = [by["乙丑"]["tease"]]  # 다른 일주의 놀림 줄
    by["丙寅"]["dailyTeases"] = ["사전에 없는 줄을 새로 쓴 사람."]
    path = tmp_path / "interpretations" / "ilju.json"
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    errors = _ilju_card_tease_errors(file, tmp_path)
    assert len(errors) == 2
    assert any("甲子 dailyTeases" in e for e in errors)
    assert any("丙寅 dailyTeases" in e for e in errors)
    # 일주 사전이 없는 디렉터리(다른 사전만 검사하는 경우)는 건너뛴다
    assert _ilju_card_tease_errors(file, tmp_path / "없는곳") == []
