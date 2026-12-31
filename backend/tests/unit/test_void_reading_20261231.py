"""공망 풀이 서술층(2026-12-31 공망 게시물 대조) — 역할 갈래·십성군 칸·성별 조건·순별 성향.

SSOT: doc/v2_2/GONGMANG_HAP_SEMANTICS.md §8. 전부 서술 전용이다(점수·게이트·선별 비개입).
실사례 명식(1980-11-22 09:40 서울 남, 庚申·丁亥·己亥·己巳, 공망 辰巳 → 시지 巳 정인 공망)과
기둥 값만 가진 대역 명식으로 갈래를 고정한다.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from saju_api.services.manse_service import calculate
from saju_engines import void_reading
from saju_engines.chart_interpretation import build_chart_interpretation
from saju_engines.dictionaries import VoidTenGodTextFile, _lint_void_ten_god_text
from saju_engines.gongmang_state import VOID_ROLE_RULE, natal_slot_lines, same_xun_line
from saju_engines.scene_vocab import scene_excerpts
from saju_engines.structural_context import GONGMANG_ACTIVATION_DIRECTIVE
from saju_engines.void_reading import void_slot_readings, xun_pair_note, xun_trait_reading
from saju_shared_types.birth_input import BirthInput

_PATH = (
    Path(__file__).resolve().parents[2] / "dictionaries" / "interpretations"
    / "void_ten_god_text.json"
)
_CASE = BirthInput(
    birth_date=date(1980, 11, 22), birth_time="09:40:00", birth_place_name="서울", gender="male",
)


def _raw() -> dict:
    return json.loads(_PATH.read_text("utf-8"))


def _pillar(ganji: str, stem_tg: str, branch_tg: str, *, void: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        ganji=ganji, stem=ganji[0], branch=ganji[1], stem_ten_god=stem_tg,
        branch_main_ten_god=branch_tg, gongmang_hit=void,
    )


def _fake(
    *, year: SimpleNamespace, month: SimpleNamespace, day: SimpleNamespace,
    hour: SimpleNamespace | None, gender: str = "unknown",
) -> SimpleNamespace:
    """기둥 값만 가진 대역 명식 — 서술층이 읽는 속성만 채운다."""
    return SimpleNamespace(
        pillars=SimpleNamespace(year=year, month=month, day=day, hour=hour),
        input_summary={"gender": gender}, hour_unknown=None, force_analysis=None,
        yongsin_analysis=None,
    )


def _patch_fav(monkeypatch: pytest.MonkeyPatch, fav: dict[str, str]) -> None:
    monkeypatch.setattr("saju_engines.event_scoring.favorability_map", lambda _r: fav)


# ── 사전 검사 ────────────────────────────────────────────────────────────────


def test_dictionary_passes_lint_and_covers_groups_and_xun() -> None:
    raw = _raw()
    assert _lint_void_ten_god_text(VoidTenGodTextFile.model_validate(raw)) == []
    assert {g["group"]: g["emerges"] for g in raw["groups"]} == {
        "인성": "식상", "식상": "관성", "재성": "인성", "관성": "비겁", "비겁": "재성",
    }
    assert {x["xun"]: x["void"] for x in raw["xun"]} == {
        "甲子旬": "戌亥", "甲戌旬": "申酉", "甲申旬": "午未", "甲午旬": "辰巳", "甲辰旬": "寅卯",
        "甲寅旬": "子丑",
    }


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (lambda d: d["groups"][0].__setitem__("emerges", "재성"), "극하는 군"),
        (
            lambda d: d["groups"][0]["conditions"][0].__setitem__("when", "emerges:lots"),
            "문법 오류",
        ),
        (
            lambda d: d["groups"][0]["conditions"][3].__setitem__("when", "god:정재"),
            "이 군이 아니다",
        ),
        (
            lambda d: d["groups"][2].__setitem__(
                "favorable", d["groups"][2]["favorable"] + " 단념하라.",
            ),
            "쓰지 않는 낱말 '단념'",
        ),
        (
            lambda d: d["xun"][0]["lines"][0].__setitem__("skipFor", ["甲寅"]),
            "이 순의 일주가 아니다",
        ),
        (lambda d: d["xun"][0].__setitem__("void", "子丑"), "void 는 戌亥"),
        (lambda d: d["xun"].pop(), "여섯 순"),
        (lambda d: d["xun"][0]["lines"][1].__setitem__("text", "반드시 사람을 가려 만나야 한다."),
         "단정 어휘"),
        (lambda d: d["xunPairs"][0].__setitem__("pair", ["甲辰旬", "甲辰旬"]), "순 표기 오류"),
    ],
)
def test_lint_catches_broken_entries(mutate, needle: str) -> None:  # type: ignore[no-untyped-def]
    raw = _raw()
    mutate(raw)
    errors = _lint_void_ten_god_text(VoidTenGodTextFile.model_validate(raw))
    assert any(needle in e for e in errors), errors


def test_skip_lists_never_drop_more_than_half_of_a_xun() -> None:
    for x in _raw()["xun"]:
        for ln in x["lines"]:
            assert len(ln.get("skipFor") or []) <= 5, (x["xun"], ln["text"])


# ── 역할 갈래 ────────────────────────────────────────────────────────────────


def test_real_case_favorable_branch_uses_group_text() -> None:
    result = calculate(_CASE)
    readings = void_slot_readings(result)
    assert len(readings) == 1
    key, text = readings[0]
    assert key.startswith("공망 巳(시주 정인")
    raw = _raw()
    item = next(it for it in raw["items"] if it["ten_god"] == "정인")
    assert text.startswith(item["text"])
    ci = build_chart_interpretation(result)
    assert ci is not None
    assert [(e.key, e.text) for e in ci.excerpts if e.kind == "void_ten_god"] == readings


@pytest.mark.parametrize("role", ["용신", "희신"])
def test_favorable_role_adds_group_line_conditions_and_let_go(
    monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    _patch_fav(monkeypatch, {"火": role})
    result = calculate(_CASE)
    ((key, text),) = void_slot_readings(result)
    raw = _raw()
    group = next(g for g in raw["groups"] if g["group"] == "인성")
    assert key == f"공망 巳(시주 정인 · {role} 火)"
    assert group["favorable"] in text
    assert "정인 공망이라 공부에는 마음이 잘 가지 않는다." in text
    assert "편인 공망이라" not in text
    assert ("인성이 용신이라 이 경향이 더 짙다." in text) is (role == "용신")
    assert raw["general"]["letGo"] in text
    assert text.endswith("(출처: 게시물 주장·단정 금지)")
    # 십성군 칸이 발현 방향을 말하므로 가설 문장(indirect)은 겹쳐 싣지 않는다.
    item = next(it for it in raw["items"] if it["ten_god"] == "정인")
    assert item["indirect"] not in text


@pytest.mark.parametrize("role", ["기신", "구신"])
def test_unfavorable_role_emits_only_common_line(
    monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    _patch_fav(monkeypatch, {"火": role})
    ((key, text),) = void_slot_readings(calculate(_CASE))
    raw = _raw()
    assert key == f"공망 巳(시주 정인 · {role} 火)"
    assert text == raw["unfavorable"]["text"] + "(출처: 게시물 주장·단정 금지)"
    item = next(it for it in raw["items"] if it["ten_god"] == "정인")
    assert item["text"] not in text


@pytest.mark.parametrize("fav", [{"火": "한신"}, {}])
def test_hansin_or_unconfirmed_keeps_previous_text(
    monkeypatch: pytest.MonkeyPatch, fav: dict[str, str],
) -> None:
    _patch_fav(monkeypatch, fav)
    ((key, text),) = void_slot_readings(calculate(_CASE))
    item = next(it for it in _raw()["items"] if it["ten_god"] == "정인")
    assert text == f"{item['text']} {item['indirect']}(출처: {item['evidence_status']}·단정 금지)"
    assert key == ("공망 巳(시주 정인 · 한신 火)" if fav else "공망 巳(시주 정인)")
    assert "내려놓" not in text


# ── 조건부 줄·성별 구절 ──────────────────────────────────────────────────────


def _wealth_void_chart(gender: str) -> SimpleNamespace:
    """丙子 일주(신유공망) — 월지 酉(정재) 공망. 재성 칸·정재 배우자 구절 검사용."""
    return _fake(
        year=_pillar("甲寅", "편인", "편인"), month=_pillar("癸酉", "정관", "정재", void=True),
        day=_pillar("丙子", "일간", "정관"), hour=_pillar("戊戌", "식신", "식신"), gender=gender,
    )


@pytest.mark.parametrize(
    ("gender", "has_spouse"), [("male", True), ("female", False), ("unknown", False)],
)
def test_spouse_phrase_follows_sex_for_jeongjae(
    monkeypatch: pytest.MonkeyPatch, gender: str, has_spouse: bool,
) -> None:
    _patch_fav(monkeypatch, {"金": "희신"})
    ((key, text),) = void_slot_readings(_wealth_void_chart(gender))
    assert key == "공망 酉(월주 정재 · 희신 金)"
    assert ("배우자 인연이 늦거나 거리가 생길 수 있다." in text) is has_spouse
    assert ("남성 명식이면 이성에 대한 욕심도 함께 줄이는 편이 편하다." in text) is has_spouse
    assert "운에서 형·충으로 이 공망이 풀리는 때에 재물을 구할 기회가 올 수 있다." in text


def test_spouse_phrase_for_pyeongwan_is_female_only(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_fav(monkeypatch, {})
    monkeypatch.setattr(void_reading, "_strength_side", lambda _r: None)

    def chart(gender: str) -> SimpleNamespace:
        # 甲戌 일주(신유공망) — 연지 申(편관) 공망.
        return _fake(
            year=_pillar("壬申", "편인", "편관", void=True), month=_pillar("乙巳", "겁재", "식신"),
            day=_pillar("甲戌", "일간", "편재"), hour=_pillar("丙寅", "식신", "비견"),
            gender=gender,
        )

    phrase = "배우자(관성) 인연이 얇게 느껴질 수 있다."
    assert phrase in void_slot_readings(chart("female"))[0][1]
    assert phrase not in void_slot_readings(chart("male"))[0][1]
    assert phrase not in void_slot_readings(chart("unknown"))[0][1]


def test_resource_void_emerges_many_and_few(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_fav(monkeypatch, {"木": "희신"})
    many = "식상이 많은 명식이라 남의 일에 나서서 참견하는 오지랖으로 나타나기 쉽다."
    few = "식상이 약한 명식이라 살아난 식상이 모자란 것을 채워 주어 오히려 좋게 본다."
    # 丙午 일주(인묘공망) — 연지 卯(정인) 공망. 식상(土) 글자 수만 바꾼다.
    with_many = _fake(
        year=_pillar("乙卯", "정인", "정인", void=True), month=_pillar("戊辰", "식신", "식신"),
        day=_pillar("丙午", "일간", "겁재"), hour=_pillar("己丑", "상관", "상관"),
    )
    with_few = _fake(
        year=_pillar("乙卯", "정인", "정인", void=True), month=_pillar("庚申", "편재", "편재"),
        day=_pillar("丙午", "일간", "겁재"), hour=_pillar("壬申", "편관", "편재"),
    )
    text_many = void_slot_readings(with_many)[0][1]
    text_few = void_slot_readings(with_few)[0][1]
    assert many in text_many and few not in text_many
    assert few in text_few and many not in text_few
    # 시주 미상이면 가려진 글자가 있을 수 있어 '약하다'를 말하지 않는다(미상≠없음).
    with_few.pillars.hour = None
    assert few not in void_slot_readings(with_few)[0][1]


def test_officer_void_weak_side_line(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_fav(monkeypatch, {"金": "용신"})
    line = "신약한 명식이라 비겁이 살아나는 것이 유리하게 작용한다."
    chart = _fake(
        year=_pillar("壬申", "편인", "편관", void=True), month=_pillar("乙巳", "겁재", "식신"),
        day=_pillar("甲戌", "일간", "편재"), hour=_pillar("丙寅", "식신", "비견"), gender="female",
    )
    monkeypatch.setattr(void_reading, "_strength_side", lambda _r: "weak")
    weak = void_slot_readings(chart)[0][1]
    assert line in weak
    assert "여성 명식이면 이성에 관심이 많은 편이고" in weak
    monkeypatch.setattr(void_reading, "_strength_side", lambda _r: "strong")
    assert line not in void_slot_readings(chart)[0][1]


def test_let_go_line_appears_once_across_slots(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_fav(monkeypatch, {"金": "희신"})
    chart = _fake(
        year=_pillar("壬申", "편인", "편관", void=True),
        month=_pillar("癸酉", "정인", "정관", void=True),
        day=_pillar("甲戌", "일간", "편재"), hour=_pillar("丙寅", "식신", "비견"),
    )
    monkeypatch.setattr(void_reading, "_strength_side", lambda _r: None)
    readings = void_slot_readings(chart)
    assert [k for k, _ in readings] == [
        "공망 申(연주 편관 · 희신 金)", "공망 酉(월주 정관 · 희신 金)",
    ]
    let_go = _raw()["general"]["letGo"]
    assert [let_go in t for _, t in readings] == [True, False]


# ── 순별 성향 ────────────────────────────────────────────────────────────────


def test_xun_reading_real_case_and_scene_wiring() -> None:
    result = calculate(_CASE)
    reading = xun_trait_reading(result)
    assert reading is not None
    key, text = reading
    assert key == "진사공망(甲午旬) 성향 장면(보조)"
    # 己亥 일주는 '예민하고 까칠'·'감추지 못한다' 줄이 일주 사전과 맞서 빠진다.
    assert "까칠" not in text and "감추지 못한다" not in text
    assert "속은 잘 드러나지 않는다." in text
    assert text.endswith("(일주 성향과 어긋나면 일주 쪽을 따른다)")
    scenes = scene_excerpts(result)
    assert (key, text) in [(e.key, e.text) for e in scenes]
    # 순별 성향은 공망 자리 장면보다 앞에 온다.
    keys = [e.key for e in scenes]
    assert keys.index(key) < keys.index("공망 시주 장면")


def test_xun_reading_skips_lines_for_listed_ilju() -> None:
    def chart(day: str) -> SimpleNamespace:
        return _fake(
            year=_pillar("壬申", "편인", "편관"), month=_pillar("乙巳", "겁재", "식신"),
            day=_pillar(day, "일간", "비견"), hour=None,
        )

    first = "겉으로는 사회생활을 잘하고 사람 좋아 보이는데, 속은 잘 드러나지 않는다."
    assert first not in xun_trait_reading(chart("甲午"))[1]  # type: ignore[index]
    assert first in xun_trait_reading(chart("乙未"))[1]  # type: ignore[index]
    # 60갑자에 없는 조합(甲丑)·간지가 아닌 표기는 사전에 순 칸이 없어 내지 않는다.
    assert xun_trait_reading(chart("甲丑")) is None
    assert xun_trait_reading(chart("가나")) is None


def test_xun_reading_swaps_lines_when_resource_is_many() -> None:
    charm = "도도한 분위기와 사람을 끄는 묘한 매력이 있다."
    shy = "인성이 많은 명식이면 반대로 숫기가 적고 어수룩해 보이기 쉽다."
    # 乙巳 일주(인묘공망). 인성(水) 가시 글자 3개 이상이면 매력·말솜씨·추진력 줄 대신 반대 줄.
    plain = _fake(
        year=_pillar("丙午", "상관", "식신"), month=_pillar("戊戌", "정재", "정재"),
        day=_pillar("乙巳", "일간", "상관"), hour=_pillar("庚辰", "정관", "정재"),
    )
    many = _fake(
        year=_pillar("壬子", "정인", "편인"), month=_pillar("癸亥", "편인", "정인"),
        day=_pillar("乙巳", "일간", "상관"), hour=_pillar("庚辰", "정관", "정재"),
    )
    text_plain = xun_trait_reading(plain)[1]  # type: ignore[index]
    text_many = xun_trait_reading(many)[1]  # type: ignore[index]
    assert charm in text_plain and shy not in text_plain
    assert shy in text_many and charm not in text_many and "말솜씨가 좋다." not in text_many


def test_xun_pair_note_only_for_listed_pair() -> None:
    assert "서로 끌리고" in xun_pair_note("甲辰旬", "甲寅旬")
    assert xun_pair_note("甲寅旬", "甲辰旬") == xun_pair_note("甲辰旬", "甲寅旬")
    assert xun_pair_note("甲辰旬", "甲辰旬") == ""
    assert xun_pair_note("甲子旬", "甲寅旬") == ""
    assert xun_pair_note(None, "甲寅旬") == ""
    line = same_xun_line({"day": "甲辰"}, {"day": "甲寅"})
    assert line is not None and "[순 사이 끌림(보조·게시물 주장)]" in line and "동순 아님" in line
    other = same_xun_line({"day": "甲子"}, {"day": "甲寅"})
    assert other is not None and "순 사이 끌림" not in other


# ── 공망 상태 줄·지시문 ──────────────────────────────────────────────────────

_P = {"year": "庚申", "month": "丁亥", "day": "己亥", "hour": "己巳"}
_V = ["辰", "巳"]


def test_natal_slot_lines_carry_role_only_when_given() -> None:
    base = natal_slot_lines(_P, "己", _V)
    assert base == natal_slot_lines(_P, "己", _V, {})
    assert base == natal_slot_lines(_P, "己", _V, {"木": "기신"})  # 공망 글자 오행(火)에 역할 없음
    assert VOID_ROLE_RULE not in base[0] and "희신" not in base[1]
    with_role = natal_slot_lines(_P, "己", _V, {"火": "희신", "木": "기신"})
    assert with_role[0] == base[0] + VOID_ROLE_RULE
    assert with_role[1].startswith("공망 자리 巳(시지 · 정인 · 희신 火) — 강도 ")
    assert with_role[1].split(" — ")[1] == base[1].split(" — ")[1]


def test_directive_tells_favorable_void_release_as_chance() -> None:
    t = GONGMANG_ACTIVATION_DIRECTIVE
    assert "비어 있던 그 십성이 살아나는 계기" in t
    assert "기신·구신 글자의 공망 자리에는 이 서술을 쓰지 않는다" in t
    # 2026-07-22 불변식 문장은 그대로 남는다(점수·게이트 불변).
    assert "공망 충발의 엔진 정의는 '발현 지연 + 변동성 보조'다" in t
