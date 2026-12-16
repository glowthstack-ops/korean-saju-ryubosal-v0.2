"""일주 문장 재정리·행동 패턴·표기 정리(2026-12-02).

데굴님: "이번 추가 데이터를 바탕으로 일주 문장들을 전체적으로 다시 정리해줘. 상황비유는 AI채팅상담
이나 테마사주에서 나는 어떤사람?,성향? 등과 같은 유형의 질문을 할때 활용" → "상황에 대한 예시는
저작권이 있는 자료이기 때문에 우리는 일주별 성향 중심으로 행동이나 사고 패턴을 가져와서 활용" ·
"같은 카테고리 내에 한자와 한글 또는 영어로 각자 기록되어있어서 서비스에 활용되지 못하고 있는
항목이있는지도 체크해서 정상화하자." (doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §16)

성공 조건
- 일주 60개 모두 장면 3줄(표시용 줄과 짝)·행동 패턴 3칸이 있고, 특정 작품·세계관 낱말이 없다.
- 패턴은 명식 해석 자료의 일주 블록에 실리고, 성향 질문에만 쉬운 설명 지시문이 붙는다.
- 통용 신살 이름은 엔진 이름으로 옮겨져 조건·사전 대조에서 같은 것으로 읽힌다.
- 말맛 사전·나란히 보기의 조건 종류는 실제 명식에서 성립한다(표기가 엇갈려 죽은 조건이 없다).

테스트 명식은 가상 생년월일이다.
"""

from __future__ import annotations

import copy
import json
import random
from datetime import date, time, timedelta
from pathlib import Path

import pytest

from saju_api.services import chat_service
from saju_api.services.manse_service import calculate
from saju_engines import ilju_patterns as ip
from saju_engines import notation
from saju_engines import scene_bank as sb
from saju_engines.chart_interpretation import _serialize_ilju
from saju_engines.dictionaries import (
    _ILJU_SOURCE_SCENE_WORDS,
    IljuItem,
    _lint_ilju_patterns,
    lint_dictionaries,
    validate_dictionaries,
)
from saju_engines.structural_context import activity_keyword_lines
from saju_shared_types.birth_input import BirthInput

_DICT = Path(__file__).resolve().parents[2] / "dictionaries"
_TODAY = date(2026, 6, 1)


def _ilju() -> dict:
    return json.loads((_DICT / "interpretations" / "ilju.json").read_text("utf-8"))


def _birth(d: date) -> BirthInput:
    return BirthInput(
        birth_date=d, birth_time="10:00:00", birth_place_name="서울", gender="female",
    )


# ── 일주 문장 ────────────────────────────────────────────────────────────────


def test_all_sixty_iljus_have_three_scenes_and_patterns() -> None:
    data = _ilju()
    # 1.4.0 에서 세 줄 틀 도입, 1.5.0(2026-12-03 8차)에서 문장 보정. 1.6.0(2026-12-14, docs/17
    # §50)에서 둘째 줄 머리를 뜻으로 고르고(평소에는 추가), 표시용 줄은 혼자 읽히는 두 문장으로.
    # 1.7.0(2026-12-16, docs/17 §51)에서 표시용 줄을 그 일주만의 성향 세 문장으로 다시 쓰고
    # 상황별 표시용 줄(dailyPatterns)을 두었다 — 채팅·리포트용 scenes·patterns 는 그대로다.
    assert data["version"] in ("1.4.0", "1.5.0", "1.6.0", "1.7.0") and len(data["items"]) == 60
    for it in data["items"]:
        assert len(it["scenes"]) == 3 and len(it["dailyScenes"]) == 3, it["ganji"]
        assert set(it["dailyPatterns"]) == {"crisis", "group", "bond"}, it["ganji"]
        # 속으로는(천간에서 온 뜻) / 겉으로는·겉으로도·평소에는(지지에서 온 방식) / 그래서(결과).
        lines = it["scenes"]
        assert lines[0].startswith("속으로는 "), it["ganji"]
        assert lines[1].startswith(("겉으로는 ", "겉으로도 ", "평소에는 ")), it["ganji"]
        assert lines[2].startswith("그래서 "), it["ganji"]
        assert set(it["patterns"]) == {"crisis", "group", "bond"}, it["ganji"]
        for text in (*it["scenes"], *it["patterns"].values(), it["tease"]):
            for bad in _ILJU_SOURCE_SCENE_WORDS:
                assert bad not in text, (it["ganji"], bad)
    assert validate_dictionaries(_DICT) == []
    assert lint_dictionaries(_DICT) == []


def test_same_stem_shares_inner_line_theme_and_like_pillars_say_so() -> None:
    """속과 겉이 같은 오행인 일주는 둘째 줄이 '겉으로도'로 시작한다(보이는 그대로인 일주)."""
    same = {
        "戊辰", "己丑", "戊戌", "己未", "甲寅", "乙卯",
        "丙午", "丁巳", "庚申", "辛酉", "壬子", "癸亥",
    }
    for it in _ilju()["items"]:
        also = it["scenes"][1].startswith("겉으로도 ")
        if also:
            assert it["ganji"] in same, it["ganji"]
    # 반례 — 속과 겉이 맞서는 일주는 '겉으로는'으로 갈라 쓴다.
    by = {it["ganji"]: it for it in _ilju()["items"]}
    for ganji in ("戊子", "壬午", "丙子", "壬戌"):
        assert by[ganji]["scenes"][1].startswith("겉으로는 "), ganji
    # 오행이 달라도 내용이 맞서지 않으면 '겉으로는'을 쓰지 않는다(2026-12-14 데굴님 지적 — 己亥).
    assert by["己亥"]["scenes"][1].startswith("평소에는 ")


def test_pattern_lint_catches_missing_and_source_scene_words() -> None:
    raw = next(it for it in _ilju()["items"] if it["ganji"] == "甲寅")
    assert _lint_ilju_patterns(IljuItem.model_validate(raw)) == []
    missing = copy.deepcopy(raw)
    del missing["patterns"]
    assert "patterns 없음" in "\n".join(_lint_ilju_patterns(IljuItem.model_validate(missing)))
    bad = copy.deepcopy(raw)
    bad["patterns"]["crisis"] = "좀비가 나타나면 제일 먼저 문밖으로 나서는 사람이에요"
    bad["scenes"][2] = "나라가 썩으면 먼저 깃발을 드는 왕자 같은 사람이다."
    errors = "\n".join(_lint_ilju_patterns(IljuItem.model_validate(bad)))
    for needle in ("낱말 '좀비'", "낱말 '왕자'", "평서체", "세 줄이어야 함"):
        assert needle in errors


def test_patterns_ride_in_ilju_block_of_chart_material() -> None:
    entry = next(it for it in _ilju()["items"] if it["ganji"] == "己未")
    text = _serialize_ilju(entry)
    assert "행동·생각 패턴(성향을 묻는 질문에서 쉬운 설명의 재료): 급하거나 어수선할 때: " in text
    assert "무리 안에서: " in text and "가까운 사람에게: " in text
    # 패턴이 없는 엔트리는 줄을 내지 않는다.
    bare = {k: v for k, v in entry.items() if k != "patterns"}
    assert "행동·생각 패턴" not in _serialize_ilju(bare)


@pytest.mark.parametrize("question", [
    "나는 어떤 사람이야?", "제 성향이 궁금해요", "내 성격 좀 알려 줘", "저를 한 마디로 하면요?",
    "제 사주 좀 풀어 주세요",
])
def test_self_portrait_question_cues(question: str) -> None:
    assert ip.is_self_portrait_question(question)


@pytest.mark.parametrize("question", [
    "올해 이직운 어때요?", "다음 달에 이사해도 될까요", "남자친구는 어떤 마음일까요",
    "오늘 뭐 먹지",
])
def test_self_portrait_counter_examples(question: str) -> None:
    assert not ip.is_self_portrait_question(question)


def test_chat_trait_question_gets_directive_and_patterns_and_others_do_not() -> None:
    birth = _birth(date(1990, 3, 10))
    trait = chat_service.chat(birth, "나는 어떤 사람이야?", today=_TODAY, dry_run=True)
    text = trait.prompt_preview or ""
    assert ip.SELF_PORTRAIT_DIRECTIVE in text and "행동·생각 패턴(" in text
    job = chat_service.chat(birth, "올해 이직운 어때요?", today=_TODAY, dry_run=True)
    assert ip.SELF_PORTRAIT_DIRECTIVE not in (job.prompt_preview or "")
    for must in ("특정 작품의 인물이나 설정에 빗대지 말 것", "패턴에 없는 성향을 지어내지 말 것"):
        assert must in ip.SELF_PORTRAIT_DIRECTIVE


# ── 표기 정리 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("alias", "name"), [
    ("도화살", "도화"), ("괴강살", "괴강"), ("백호대살", "백호"), ("현침살", "현침"),
    ("역마", "역마살"), ("화개", "화개살"), ("귀문", "귀문관살"), ("수옥살", "재살"),
])
def test_sinsal_alias_maps_to_engine_name(alias: str, name: str) -> None:
    assert notation.canonical_sinsal_name(alias) == name
    assert notation.canonical_sinsal_name(name) == name  # 엔진 이름은 그대로


def test_alias_table_never_remaps_an_engine_name_and_keeps_yeonsal() -> None:
    # 통용 이름이 옮겨 가는 곳은 다시 옮겨지지 않는다(사슬·순환 없음).
    for target in notation.SINSAL_ALIASES.values():
        assert target not in notation.SINSAL_ALIASES
    # '년살'은 12신살 경로가 내보내는 이름이라 '도화'로 옮기지 않는다.
    assert notation.canonical_sinsal_name("년살") == "년살"
    assert notation.yinyang_ko("陰") == "음" and notation.yinyang_ko("양") == "양"


def test_sinsal_atom_and_activity_star_accept_alias() -> None:
    chart = None
    random.seed(4)
    for _ in range(200):  # 현침이 있는 가상 명식을 찾는다
        d = date(1960, 1, 1) + timedelta(days=random.randrange(0, 365 * 40))
        r = calculate(_birth(d))
        if "현침" in sb.chart_facts(r).sinsal:
            chart = r
            break
    assert chart is not None
    facts = sb.chart_facts(chart)
    assert sb.when_holds("sinsal:현침", facts) and sb.when_holds("sinsal:현침살", facts)
    keyword_map = json.loads(
        (_DICT / "interpretations" / "activity_keyword_map.json").read_text("utf-8")
    )
    lines = activity_keyword_lines([], [], set(facts.sinsal), keyword_map)
    assert any("원국 신살 현침살" in ln for ln in lines)


def test_condition_kinds_hold_on_real_charts() -> None:
    """조건 종류마다 실제 명식에서 한 번은 성립한다 — 표기가 엇갈려 죽은 조건을 잡는다.

    2026-12-02 이전에는 기둥 음양 값(한자)을 한글 조건과 견줘 `yinyang:`·`inout:` 이 한 번도
    성립하지 않았는데, 테스트가 사실 값을 직접 바꿔 넣어 드러나지 않았다. 글자를 그대로 견주는 조건
    (일간·지지·일주)은 표기가 엇갈릴 일이 없어 뺀다.
    """
    items = json.loads((_DICT / "interpretations" / "scene_bank.json").read_text("utf-8"))["items"]
    contrast = json.loads(
        (_DICT / "interpretations" / "contrast_scenes.json").read_text("utf-8")
    )["items"]
    whens = {it["when"] for it in items} | {r["when"] for it in contrast for r in it["reactions"]}
    atoms = {
        a for w in whens for a in w.split("+")
        if a.split(":")[0] not in ("stem", "branch", "ilju")
    }
    hit = dict.fromkeys(atoms, 0)
    random.seed(5)
    today = date(2026, 12, 2)
    for _ in range(260):
        d = date(1955, 1, 1) + timedelta(days=random.randrange(0, 365 * 55))
        r = calculate(BirthInput(
            birth_date=d, birth_time=time(random.randrange(24), random.randrange(60)),
            birth_place_name="서울", gender=random.choice(["female", "male"]),
        ))
        facts = sb.chart_facts(
            r, luck_groups=sb.current_luck_groups(r, today),
            luck_elements=sb.current_luck_elements(r, today),
            luck_branches=sb.current_luck_branches(r, today),  # luckclash(8차, 2026-12-03)
            luck_glyphs=sb.current_luck_glyphs(r, today),  # lucktwin(8차 검수, 2026-12-03)
        )
        for a in atoms:
            if sb._atom_holds(a, facts):
                hit[a] += 1
    assert sorted(a for a, n in hit.items() if n == 0) == []
