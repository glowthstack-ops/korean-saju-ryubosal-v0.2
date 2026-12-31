"""생활 장면 어휘 층 2차(2026-11-30) — 지지 12·60일주·오행·오행×십성군·바라는 상대·음양·신살 6종.

근거: doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §11~. 각 검증에 반례(성립하면 안 되는 쪽)를 둔다.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path

import pytest

_INTERP = Path(__file__).resolve().parents[2] / "dictionaries" / "interpretations"
_BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
_ELEMENTS = ("木", "火", "土", "金", "水")
_GROUPS = ("비겁", "식상", "재성", "관성", "인성")
_GENDER_WORDS = ("남자", "여자", "남성", "여성", "남편", "아내", "시집", "장가")


def _gender_hits(text: str) -> list[str]:
    """성별어가 들어 있으면 그 낱말 목록 — '아내'는 낱말 첫머리일 때만("찾아내다" 제외)."""
    hits = [w for w in _GENDER_WORDS if w != "아내" and w in text]
    if re.search(r"(?<![가-힣])아내", text):
        hits.append("아내")
    return hits


def _raw(name: str) -> dict:
    return json.loads((_INTERP / name).read_text("utf-8"))


def _result(birth_date: str, birth_time: str | None):  # type: ignore[no-untyped-def]
    from saju_api.services.manse_service import calculate
    from saju_shared_types.birth_input import BirthInput

    return calculate(BirthInput(
        birth_date=birth_date, birth_time=birth_time, birth_place_name="서울", gender="female",
        reference_date="2026-11-30",
    ))


def _scenes(result: object) -> dict[str, str]:
    from saju_engines.scene_vocab import scene_excerpts

    return {e.key: e.text for e in scene_excerpts(result)}  # type: ignore[arg-type]


# ── 1. 지지 12 — 드러내는 방식 ────────────────────────────────────────────────


def test_all_twelve_branches_have_mode_and_scene_fields() -> None:
    from saju_engines.dictionaries import StemsBranchesTextFile, _lint_stems_branches_text

    raw = _raw("stems_branches_text.json")
    by = {b["char"]: b for b in raw["branches"]}
    assert "".join(by) == _BRANCHES
    for char, b in by.items():
        assert b["mode"] and 2 <= len(b["scenes"]) <= 3 and b["howToTreat"] and b["tease"], char
        assert b["imagery"] and b["keywords"], char  # 물상 칸은 그대로
    assert len({b["mode"] for b in by.values()}) == 12  # 방식 문구가 서로 겹치지 않는다
    assert "천간은 속에 품은 뜻" in raw["pillarReadingRule"]
    assert _lint_stems_branches_text(StemsBranchesTextFile.model_validate(raw)) == []
    # 반례: 방식 칸에 단정 어휘를 쓰면 lint 가 잡는다.
    bad = copy.deepcopy(raw)
    bad["branches"][0]["mode"] = "무조건 사람들 속에서"
    errors = _lint_stems_branches_text(StemsBranchesTextFile.model_validate(bad))
    assert any("子 mode 에 단정 어휘 '무조건'" in e for e in errors)


# ── 2. 60일주 장면 ────────────────────────────────────────────────────────────


def test_sixty_ilju_have_scenes_without_touching_narrative() -> None:
    from saju_engines.dictionaries import IljuFile, _lint_ilju

    raw = _raw("ilju.json")
    assert len(raw["items"]) == 60
    for it in raw["items"]:
        # 2026-12-02: 장면은 속으로는 / 겉으로는 / 그래서 세 줄이다(ilju.json 1.4.0).
        assert len(it["scenes"]) == 3 and it["tease"], it["ganji"]
        assert len(it["narrative"]) >= 100 and it["traits"]["light"], it["ganji"]
        # 장면은 서사 문장을 베끼지 않는다.
        assert not any(s in it["narrative"] for s in it["scenes"]), it["ganji"]
        blob = " ".join([*it["scenes"], it.get("howToTreat") or "", it["tease"]])
        assert not _gender_hits(blob), (it["ganji"], _gender_hits(blob))
    teases = [it["tease"] for it in raw["items"]]
    assert len(set(teases)) == 60  # 일주마다 다른 놀림
    assert _lint_ilju(IljuFile.model_validate(raw)) == []
    # 반례: 장면 중복·낙인 어휘·단정 어휘는 lint 가 잡는다.
    bad = copy.deepcopy(raw)
    bad["items"][0]["scenes"][1] = bad["items"][0]["scenes"][0]
    # 2026-12-03 결정 4: '바람'은 낱말 그대로 주의형으로 쓴다 — 사람 낙인 '바람둥이'만 막는다.
    bad["items"][1]["tease"] = "바람둥이라고들 하는 쪽."
    bad["items"][2]["howToTreat"] = "반드시 먼저 사과해야 풀리는 사람이다."
    errors = _lint_ilju(IljuFile.model_validate(bad))
    assert any("甲子 scenes 에 같은 문장이 중복" in e for e in errors)
    assert any("乙丑 tease 에 금지 어휘 '바람둥이'" in e for e in errors)
    assert any("丙寅 howToTreat 에 단정 어휘 '반드시'" in e for e in errors)


# ── 3. 신살 6종 ───────────────────────────────────────────────────────────────


def test_six_temperament_sinsal_have_scenes() -> None:
    items = {it["name"]: it for it in _raw("sinsal_text.json")["items"]}
    for name in ("망신살", "괴강", "백호", "양인", "고신살", "과숙살"):
        it = items[name]
        assert len(it["scenes"]) == 2 and it["howToTreat"] and it["tease"], name
        assert it["meaning"] and it["flipSide"], name  # 종전 칸은 그대로
        blob = json.dumps({k: it[k] for k in ("scenes", "howToTreat", "tease")}, ensure_ascii=False)
        # 겁주는 말로 쓰지 않는다 — 사고·혈광·죽음 같은 낱말이 장면 칸에 없다.
        for bad in ("혈광", "사고", "죽", "과부", "홀아비"):
            assert bad not in blob, (name, bad)
        assert not _gender_hits(blob), name
    assert "scenes" not in items["천덕귀인"]  # 반례: 저작하지 않은 항목
    from saju_engines.scene_vocab import SINSAL_SCENE_PRIORITY

    assert set(SINSAL_SCENE_PRIORITY) <= set(items)
    assert all(items[n].get("scenes") for n in SINSAL_SCENE_PRIORITY)


# ── 4. 오행 성향·오행×십성군 결 ────────────────────────────────────────────────


def test_element_traits_cover_five_and_lint_counter_examples() -> None:
    from saju_engines.dictionaries import ElementTraitsFile, _lint_element_traits

    raw = _raw("element_traits.json")
    assert [it["element"] for it in raw["items"]] == list(_ELEMENTS)
    assert _lint_element_traits(ElementTraitsFile.model_validate(raw)) == []
    assert "하고 싶지 않은 일" in raw["principle"]
    for it in raw["items"]:
        assert not set(it["scenesExcess"]) & set(it["scenesAbsent"]), it["element"]
    # 표면에 없는 火 에게 '더 드러내라'고 권하지 않는다(용신 보완 행동과 대상이 다르다).
    fire = next(it for it in raw["items"] if it["element"] == "火")
    assert "더 드러내려 애쓰기보다" in fire["adviceAbsent"]
    # 반례: 오행이 겹치거나 빠지면, 성별·낙인 어휘를 쓰면, 장면이 겹치면 lint 가 잡는다.
    bad = copy.deepcopy(raw)
    bad["items"][1]["element"] = "木"
    bad["items"][2]["teaseAbsent"] = "여자 친구 생일도 잊는 쪽이라는 말을 듣는 쪽."
    bad["items"][3]["scenesAbsent"][0] = bad["items"][3]["scenesExcess"][0]
    errors = _lint_element_traits(ElementTraitsFile.model_validate(bad))
    assert any("오행 5종" in e for e in errors)
    assert any("土 teaseAbsent 에 금지 어휘 '여자'" in e for e in errors)
    assert any("金 장면 문장이 중복" in e for e in errors)


def test_element_ten_god_style_covers_twenty_five_cells() -> None:
    from saju_engines.dictionaries import ElementTenGodStyleFile, _lint_element_ten_god_style
    from saju_engines.scene_vocab import _group_element

    raw = _raw("element_ten_god_style.json")
    keys = {(it["element"], it["group"]) for it in raw["items"]}
    assert keys == {(e, g) for e in _ELEMENTS for g in _GROUPS}
    assert _lint_element_ten_god_style(ElementTenGodStyleFile.model_validate(raw)) == []
    # 십성군이 서는 오행은 일간 오행에서 상생 순서로 정해진다(식상=내가 생하는 쪽, 관성=나를 극하는
    # 쪽).
    assert _group_element("土", "식상") == "金" and _group_element("土", "관성") == "木"
    assert _group_element("水", "비겁") == "水" and _group_element("水", "인성") == "金"
    assert _group_element("火", "재성") == "金"
    # 반례: 한 칸이 겹치면(다른 칸이 빠지면) lint 가 잡는다.
    bad = copy.deepcopy(raw)
    bad["items"][0]["group"] = bad["items"][5]["group"]
    bad["items"][0]["element"] = bad["items"][5]["element"]
    assert any(
        "25칸" in e
        for e in _lint_element_ten_god_style(ElementTenGodStyleFile.model_validate(bad))
    )


# ── 5. 일지 십성별 바라는 상대 ────────────────────────────────────────────────


def test_spouse_palace_ten_god_section_covers_ten_gods_once() -> None:
    from saju_engines.dictionaries import SpousePalaceTendencyFile, _lint_spouse_palace_tendency

    raw = _raw("spouse_palace_tendency.json")
    gods = [g for it in raw["ten_god"] for g in it["tenGods"]]
    assert len(gods) == 10 and len(set(gods)) == 10
    assert _lint_spouse_palace_tendency(SpousePalaceTendencyFile.model_validate(raw)) == []
    assert raw["four_factor"]["text"] and len(raw["season"]) == 2  # 종전 절은 그대로
    blob = json.dumps(raw["ten_god"], ensure_ascii=False) + raw["ten_god_principle"]
    assert not _gender_hits(blob)  # 성별 구분 없이 쓴다
    for bad in ("못생", "예쁜", "잘생"):
        assert bad not in blob, bad  # 상대의 외모를 판정하지 않는다
    # 반례: 십성 하나가 빠지면 lint 가 잡는다.
    bad = copy.deepcopy(raw)
    bad["ten_god"][0]["tenGods"] = ["비견"]
    errors = _lint_spouse_palace_tendency(SpousePalaceTendencyFile.model_validate(bad))
    assert any("10십성을 한 번씩 덮지 않음" in e for e in errors)


# ── 6. 강약 겉과 속·일간 음양·나란히 보기 문법 ─────────────────────────────────


def test_strength_facade_polarity_and_contrast_grammar() -> None:
    from saju_engines.dictionaries import (
        ContrastScenesFile,
        StrengthTraitsFile,
        _lint_contrast_scenes,
        _lint_strength_traits,
    )

    raw = _raw("strength_traits.json")
    by = {it["side"]: it for it in raw["items"]}
    assert by["weak"]["facade"] and by["strong"]["facade"] and "facade" not in by["balanced"]
    assert sorted(p["polarity"] for p in raw["polarity"]) == ["양", "음"]
    assert _lint_strength_traits(StrengthTraitsFile.model_validate(raw)) == []
    bad = copy.deepcopy(raw)
    bad["polarity"][1]["polarity"] = "양"
    assert any(
        "양·음 각 1건" in e for e in _lint_strength_traits(StrengthTraitsFile.model_validate(bad))
    )

    con = _raw("contrast_scenes.json")
    assert {it["id"] for it in con["items"]} >= {"tense_car_ride", "trip_story", "after_persuasion"}
    assert _lint_contrast_scenes(ContrastScenesFile.model_validate(con)) == []
    # 반례: 새 문법도 정해진 값만 받는다(오행 상태·음양·강약 쪽 — 중화는 대상이 아니다).
    bad = copy.deepcopy(con)
    car = next(it for it in bad["items"] if it["id"] == "tense_car_ride")
    car["reactions"][0]["when"] = "element:水:many"
    car["reactions"][1]["when"] = "polarity:중"
    car["reactions"][2]["when"] = "side:balanced"
    errors = _lint_contrast_scenes(ContrastScenesFile.model_validate(bad))
    for when in ("element:水:many", "polarity:중", "side:balanced"):
        assert any(f"when 문법 오류 — {when}" in e for e in errors), when


# ── 7. 배선 — 엔진 판정을 따라 고른다 ──────────────────────────────────────────


def test_new_scene_excerpts_follow_engine_judgments() -> None:
    from saju_engines.love_type import group_visible_counts
    from saju_engines.scene_vocab import MAX_SCENE_EXCERPTS, SCENE_VOCAB_USE_RULE

    r = _result("1990-06-15", "18:10")  # 庚午 壬午 辛亥 丁酉 — 관성(火) 3글자, 木·土 표면 0
    counts = group_visible_counts(r)
    scenes = _scenes(r)
    keys = list(scenes)
    assert keys[0] == "일간 辛 장면" and "음간 쪽 결: 이길 만한 싸움을 고른다" in scenes[keys[0]]
    assert "양간 쪽 결" not in scenes[keys[0]]  # 반례: 반대 음양의 줄은 싣지 않는다
    # 일주 줄 — 일지의 방식 + (일지와 다른) 월지의 방식.
    assert keys[1] == "일주 辛亥 장면"
    assert "일간 辛의 뜻을 일지 亥의 방식(힘을 빼고 내려놓으며)으로 편다" in scenes[keys[1]]
    assert "월지 午 — 사회에서 드러내는 방식: 밖으로 드러내어 알리며" in scenes[keys[1]]
    # 십성군 많음 줄에 그 군이 선 오행의 결과 쓰임·넘칠 때가 붙는다(일간 金의 관성 = 火).
    group_key = f"관성 많음({counts['관성']}글자) 장면"
    assert "이 명식의 결(火 관성): 옳다고 믿는 것을 드러내 말하며" in scenes[group_key]
    assert "쓰임을 만드는 것: 식상이 받쳐 주면" in scenes[group_key]
    assert "넘칠 때: 넘치는 책임감은" in scenes[group_key]
    # 오행 — 많음은 십성군 많음과 같은 기준, 표면에 없음은 천간·지지 0개. 상한 2.
    element_keys = [k for k in keys if k.startswith("오행 ")]
    assert element_keys == [
        f"오행 火 많음(관성 {counts['관성']}글자) 장면", "오행 木 표면에 없음(천간·지지 기준) 장면",
    ]
    assert scenes[element_keys[0]].startswith("오행 읽는 법: ")  # 읽는 법은 첫 줄에만
    assert "오행 읽는 법" not in scenes[element_keys[1]]
    # 반례: 3글자 미만이면 '많음'이 아니고, 1글자라도 있으면 '표면에 없음'이 아니다.
    assert not any(k.startswith(("오행 金", "오행 水")) for k in keys)
    # 바라는 상대 — 일지 본기 십성(亥 본기 壬 = 상관).
    assert r.pillars.day.branch_main_ten_god == "상관"
    spouse = scenes["바라는 상대(일지 상관) 장면"]
    assert "일지 식상 — 반응과 표현이 많은 상대" in spouse
    assert "일지 정관" not in spouse  # 반례: 다른 십성의 줄은 싣지 않는다
    # 2026-12-31: 순별 성향 줄 1건이 들어와 상한 14 → 15.
    assert len(keys) <= MAX_SCENE_EXCERPTS == 15
    for mark in ("⑨일주·월지 줄", "⑩'바라는 상대' 줄", "⑪'권하는 행동'"):
        assert mark in SCENE_VOCAB_USE_RULE


def test_ilju_line_skips_month_mode_when_same_branch_and_hour_unknown_guards() -> None:
    from saju_engines.scene_vocab import _element_states

    same = _result("1984-01-08", "10:30")
    assert same.pillars.month.branch == same.pillars.day.branch == "丑"  # 乙丑월 辛丑일
    ilju_key = f"일주 {same.pillars.day.ganji} 장면"
    assert "사회에서 드러내는 방식" not in _scenes(same)[ilju_key]

    unknown = _result("1973-05-20", None)  # 시주 미상
    scenes = _scenes(unknown)
    keys = list(scenes)
    assert any(k.startswith("일주 ") for k in keys)  # 일주·바라는 상대는 시주 없이도 판정된다
    assert any(k.startswith("바라는 상대(일지 ") for k in keys)
    assert not any("표면에 없음" in k for k in keys)  # 미상≠없음
    assert "겉과 속" not in " ".join(scenes.values())  # 강약 등급 미확정이면 강약 줄이 없다
    assert _element_states(unknown)[1] == []


def test_contrast_holds_for_new_conditions(monkeypatch: pytest.MonkeyPatch) -> None:
    from saju_engines import scene_vocab

    r = _result("1990-06-15", "18:10")  # 음간·신약·火 많음
    only = {"version": "t", "items": [
        it for it in _raw("contrast_scenes.json")["items"]
        if it["id"] in ("tense_car_ride", "trip_story", "after_persuasion")
    ]}
    real = scene_vocab._load

    def fake(name: str) -> dict:
        return only if name == "contrast_scenes.json" else real(name)

    monkeypatch.setattr(scene_vocab, "_load", fake)
    ex = scene_vocab._contrast_excerpt(r)
    assert ex is not None
    # 세 상황 모두 한 반응씩 해당 — 먼저 나온 상황이 뽑히고, 해당 반응에만 '이 명식' 표지가 붙는다.
    assert ex.key == "나란히 보기 — 차 안에서 어른들이 싸워 분위기가 얼어붙었을 때"
    assert "이 명식(火가 많은 쪽) →" in ex.text and "이 명식(水가 많은 쪽)" not in ex.text
    only["items"] = [it for it in only["items"] if it["id"] != "tense_car_ride"]
    ex = scene_vocab._contrast_excerpt(r)
    assert ex is not None and "이 명식(음간 쪽) →" in ex.text and "이 명식(양간 쪽)" not in ex.text
    only["items"] = [it for it in only["items"] if it["id"] == "after_persuasion"]
    ex = scene_vocab._contrast_excerpt(r)
    assert ex is not None and "이 명식(신약 쪽) →" in ex.text and "이 명식(신강 쪽)" not in ex.text


def test_no_source_attribution_in_new_dictionaries() -> None:
    names = (
        "element_traits.json", "element_ten_god_style.json", "spouse_palace_tendency.json",
        "contrast_scenes.json", "strength_traits.json",
    )
    blob = "".join((_INTERP / n).read_text("utf-8") for n in names)
    ilju = _raw("ilju.json")
    blob += json.dumps(
        [{k: it.get(k) for k in ("scenes", "howToTreat", "tease")} for it in ilju["items"]],
        ensure_ascii=False,
    )
    blob += json.dumps(_raw("stems_branches_text.json")["branches"], ensure_ascii=False)
    for bad in ("포스텔러", "금사빠", "초이", "유튜브", "라이브", "MBTI", "에겐", "테토", "돈가스"):
        assert bad not in blob, bad
