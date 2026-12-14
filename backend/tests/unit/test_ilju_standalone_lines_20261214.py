"""일주 표시용 줄 — 혼자 읽히는 두 문장 + 채팅용 둘째 줄 머리는 뜻으로(docs/17 §50, 2026-12-14).

데굴님: "이어지는 문장이 하나의 유형으로 작성된 경우 — '그래서 넓히기보다 깊이 파고, 새로운 것을
권하면 내켜 하지 않아요.'" · "앞문장과 뒷문장이 상반된 내용이 아님에도 상반된 내용인 것처럼 서술.
보다 정리된 문장 필요 — '겉으로는 힘을 빼고 공을 남에게 돌리는 편이에요.'" → 제안에 "그래 진행해".

성공 조건
- 카드에 한 줄씩 떼어 보이는 표시용 줄은 60일주 모두 두 문장이고, 앞 문장에 기대는 말('속으로는'·
  짝 없는 '겉으로는'·'겉으로도'·'평소에는'·'그래서'·이음말)로 시작하지 않는다.
- 어느 날 어느 카드에도 조각 문장이 얼굴로 서지 않는다(60일주 × 60일).
- 채팅·리포트용 장면 둘째 줄 머리는 오행이 아니라 뜻으로 고른다 — 맞서는 14일주만 '겉으로는',
  같은 오행 12일주는 '겉으로도', 나머지 34일주는 '평소에는'.
- 표시용 첫 문장도 같은 판정을 따른다 — 맞서지 않는 일주의 문장에는 맞세우는 말이 없다.
- 처음 짚인 두 문장(己卯·己亥)이 고쳐졌고 종전 문장은 사전에 없다.
"""

from __future__ import annotations

import copy
import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from saju_engines import daily_ilju_scene as scene_mod
from saju_engines.dictionaries import IljuFile, _lint_ilju

_INTERP = Path(__file__).resolve().parents[2] / "dictionaries" / "interpretations"
_TODAY = date(2026, 12, 14)

#: 속(천간의 뜻)과 겉(지지의 방식)이 실제로 맞서는 일주 — 판정 근거는 docs/17 §50-3.
_CONTRAST = frozenset({
    "甲子", "丁卯", "辛未", "壬申", "甲戌", "丙子", "壬午",
    "甲申", "丁亥", "戊子", "庚子", "乙巳", "辛亥", "壬戌",
})
#: 일간과 일지가 같은 오행인 일주 — 보이는 그대로라 '겉으로도'.
_SAME = frozenset({
    "戊辰", "己丑", "戊戌", "己未", "甲寅", "乙卯", "丙午", "丁巳", "庚申", "辛酉", "壬子", "癸亥",
})
#: 혼자 나오면 앞 문장이 빠진 것처럼 읽히는 머리말.
_DANGLING = ("속으로는 ", "겉으로도 ", "평소에는 ", "그래서 ", "그런데 ", "하지만 ", "그리고 ")


@pytest.fixture(scope="module")
def ilju() -> dict:
    return json.loads((_INTERP / "ilju.json").read_text(encoding="utf-8"))


def _lint(data: dict) -> list[str]:
    return _lint_ilju(IljuFile.model_validate(data))


def _is_fragment(line: str) -> bool:
    """앞 문장 없이는 뜻이 서지 않는 줄 — 머리말로 시작하거나, 짝 없는 '겉으로는 …'."""
    return line.startswith(_DANGLING) or (line.startswith("겉으로는 ") and "," not in line)


def test_display_lines_are_two_standalone_sentences(ilju) -> None:
    """60일주 표시용 줄은 두 문장이고 어느 것도 앞 문장에 기대는 말로 시작하지 않는다."""
    assert ilju["version"] == "1.6.0" and _lint(ilju) == []
    for item in ilju["items"]:
        lines = item["dailyScenes"]
        assert len(lines) == 2, item["ganji"]
        for line in lines:
            assert not _is_fragment(line), (item["ganji"], line)
            assert line.endswith("요.") and len(line) <= 80, (item["ganji"], line)


def test_no_card_ever_shows_a_fragment(ilju) -> None:
    """60일을 돌려도 60장 모두 얼굴 줄·더 보기 줄에 조각 문장이 없다."""
    for offset in range(60):
        for scene in scene_mod.build_ilju_scenes(_TODAY + timedelta(days=offset)):
            for line in (scene.line, *scene.more):
                assert not _is_fragment(line), (scene.ilju, offset, line)


def test_old_three_line_frame_would_have_shown_fragments(ilju) -> None:
    """반례 — 종전 세 줄('속으로는 / 겉으로는 / 그래서')이면 조각 판정에 전부 걸린다."""
    for item in ilju["items"]:
        inner, outer, result = item["scenes"]
        old_daily = [inner, outer.replace("평소에는 ", "겉으로는 ", 1), result]
        assert all(_is_fragment(line) for line in old_daily if "," not in line), item["ganji"]
        assert _is_fragment(result), item["ganji"]


def test_scene_second_line_head_follows_meaning_not_element(ilju) -> None:
    """채팅용 둘째 줄 머리 — 맞서는 14일주 '겉으로는', 같은 오행 12일주 '겉으로도', 그 밖 34일주."""
    heads = {it["ganji"]: it["scenes"][1].split(" ", 1)[0] for it in ilju["items"]}
    assert {g for g, h in heads.items() if h == "겉으로는"} == _CONTRAST
    assert {g for g, h in heads.items() if h == "겉으로도"} == _SAME
    rest = {g for g, h in heads.items() if h == "평소에는"}
    assert len(rest) == 34 and rest | _CONTRAST | _SAME == set(heads)
    # 처음 짚인 일주 — 일을 되게 만들려는 뜻과 공을 남에게 돌리는 방식은 맞서는 내용이 아니다.
    assert "己亥" in rest and "己卯" in rest


def test_first_display_sentence_contrasts_only_where_the_ilju_does(ilju) -> None:
    """표시용 첫 문장 — 맞서는 일주만 '겉으로는'으로 가르고, 그 밖에는 맞세우는 말을 쓰지 않는다."""
    for item in ilju["items"]:
        first = item["dailyScenes"][0]
        if item["ganji"] in _CONTRAST:
            assert "겉으로는 " in first, (item["ganji"], first)
        else:
            assert "겉으로는" not in first and "싶은데" not in first, (item["ganji"], first)
            assert "지만" not in first and "하는데" not in first, (item["ganji"], first)


def test_reported_lines_are_rewritten(ilju) -> None:
    """처음 짚인 두 문장이 고쳐졌고, 종전 문장은 표시용 줄 어디에도 없다."""
    by = {it["ganji"]: it for it in ilju["items"]}
    assert by["己卯"]["dailyScenes"][1] == (
        "일을 넓히기보다 한 가지를 깊이 파고, 새로운 것을 권하면 내켜 하지 않아요."
    )
    assert by["己亥"]["dailyScenes"] == [
        "일이 실제로 되게 만들고 싶어 하고, 해낸 뒤에는 힘을 빼고 공을 남에게 돌리는 편이에요.",
        "해낸 일을 말하고 싶어도 참고, 누가 했는지는 은근히 알게 해 둬요.",
    ]
    shown = {line for it in ilju["items"] for line in it["dailyScenes"]}
    assert "그래서 넓히기보다 깊이 파고, 새로운 것을 권하면 내켜 하지 않아요." not in shown
    assert "겉으로는 힘을 빼고 공을 남에게 돌리는 편이에요." not in shown


def test_face_line_pool_for_gihae_has_no_fragment() -> None:
    """己亥 카드의 얼굴 줄 풀(표시용 두 문장 + 놀림 + 일주 말맛 줄)을 한 바퀴 돌려 전부 확인한다."""
    items = scene_mod.load_ilju_items()
    index, item = next((n, it) for n, it in enumerate(items) if it["ganji"] == "己亥")
    faces = set()
    for offset in range(30):
        scene = scene_mod.ilju_scene(item, index, _TODAY + timedelta(days=offset))
        assert scene is not None
        faces.add(scene.line)
    assert set(item["dailyScenes"]) <= faces
    assert not any(_is_fragment(line) for line in faces)


def _set_daily(item: dict, index: int, line: str) -> None:
    """표시용 줄 하나를 바꾼다(반례 만들기용)."""
    item["dailyScenes"][index] = line


@pytest.mark.parametrize(("mutate", "needle"), [
    (lambda it: _set_daily(it, 1, "그래서 나서지 않는데도 첫 번째 자리에 가 있어요."),
     "앞 문장에 기대는 말로 시작"),
    (lambda it: _set_daily(it, 0, "겉으로는 늘 웃는 순한 얼굴로 여럿 속에 섞여 있어요."),
     "앞 문장에 기대는 말로 시작"),
    (lambda it: _set_daily(it, 0, "속으로는 어디서든 맨 앞자리에 서고 싶어요."),
     "앞 문장에 기대는 말로 시작"),
    (lambda it: _set_daily(it, 0, "평소에는 늘 웃는 순한 얼굴로 여럿 속에 섞여 있어요."),
     "앞 문장에 기대는 말로 시작"),
    (lambda it: it["dailyScenes"].append("큰 그림만큼 몸이 안 따라 주면 혼자 답답해해요."),
     "dailyScenes 3줄 ≠ 2줄"),
    (lambda it: it["scenes"].__setitem__(1, "밖에서는 늘 웃는 순한 얼굴로 여럿 속에 섞여 있다."),
     "세 줄이어야 함"),
    (lambda it: it["scenes"].__setitem__(2, "나서지 않는데도 어느새 첫 번째 자리에 가 있다."),
     "세 줄이어야 함"),
])
def test_lint_catches_fragments_and_bad_heads(ilju, mutate, needle: str) -> None:
    """반례 — 조각 문장 네 꼴·표시용 줄 수·장면 둘째 줄의 없는 머리말·'그래서' 없는 셋째 줄."""
    data = copy.deepcopy(ilju)
    mutate(data["items"][0])  # 甲子
    errors = _lint(data)
    assert any(needle in e for e in errors), errors


def test_paired_contrast_inside_one_sentence_passes(ilju) -> None:
    """'겉으로는 …'으로 시작해도 같은 문장 안에 맞서는 절이 있으면 조각이 아니다(辛未)."""
    by = {it["ganji"]: it for it in ilju["items"]}
    first = by["辛未"]["dailyScenes"][0]
    assert first.startswith("겉으로는 조심스러워 보여도, ") and not _is_fragment(first)


def test_hae_branch_line_no_longer_fakes_a_contrast() -> None:
    """말맛 사전 亥 줄 — 앞뒤가 맞서지 않는데 '사실은'으로 잇던 문장을 한 문장으로 정리했다."""
    bank = json.loads((_INTERP / "scene_bank.json").read_text(encoding="utf-8"))
    texts = {it["text"] for it in bank["items"] if it["when"] == "branch:亥"}
    assert "의지할 게 없어도 먹고 눕는 것만으로 이미 충분히 편한 사람." in texts
    assert not any(t.startswith("의지할 게 없어도 괜찮아 보이는데") for t in texts)
