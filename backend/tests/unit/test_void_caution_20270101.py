"""공망 풀이 2차 대조 — 스스로 그르치기 쉬운 모습(주의형)·풀릴 때의 단서 (2027-01-01).

대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_GONGMANG_POST2_20270101.md. 사전 void_ten_god_text 1.4.0.
2026-12-31 의 역할 갈래(용·희신 공망에만 십성군 칸, 기·구신 공망은 공통 한 줄)는 그대로다 — 새
문장도 용·희신 공망 칸에만 붙는다.

반례가 있는 단언만 둔다. 명식은 기둥 값만 채운 대역이다.
"""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from saju_engines import void_reading
from saju_engines.dictionaries import VoidTenGodTextFile, _lint_void_ten_god_text
from saju_engines.void_reading import void_slot_readings

_PATH = (
    Path(__file__).resolve().parents[2] / "dictionaries" / "interpretations"
    / "void_ten_god_text.json"
)
_PYEONIN_LINE = "다음 강의, 다음 책으로 넘어가기 쉽고"


def _raw() -> dict:
    return json.loads(_PATH.read_text("utf-8"))


def _group(name: str) -> dict:
    return next(g for g in _raw()["groups"] if g["group"] == name)


def _pillar(ganji: str, stem_tg: str, branch_tg: str, *, void: bool = False) -> SimpleNamespace:
    return SimpleNamespace(
        ganji=ganji, stem=ganji[0], branch=ganji[1], stem_ten_god=stem_tg,
        branch_main_ten_god=branch_tg, gongmang_hit=void,
    )


def _fake(
    *, year: SimpleNamespace, month: SimpleNamespace, day: SimpleNamespace,
    hour: SimpleNamespace | None,
) -> SimpleNamespace:
    """기둥 값만 가진 대역 명식 — 서술층이 읽는 속성만 채운다."""
    return SimpleNamespace(
        pillars=SimpleNamespace(year=year, month=month, day=day, hour=hour),
        input_summary={"gender": "unknown"}, hour_unknown=None, force_analysis=None,
        yongsin_analysis=None,
    )


def _wealth_void() -> SimpleNamespace:
    """丙子 일주(신유공망) — 월지 酉(정재) 공망."""
    return _fake(
        year=_pillar("甲寅", "편인", "편인"), month=_pillar("癸酉", "정관", "정재", void=True),
        day=_pillar("丙子", "일간", "정관"), hour=_pillar("戊戌", "식신", "식신"),
    )


def _resource_void(branch_tg: str) -> SimpleNamespace:
    """丙午 일주(인묘공망) — 연지 卯 공망. 십성 이름만 바꿔 편인·정인 갈래를 본다."""
    return _fake(
        year=_pillar("乙卯", "정인", branch_tg, void=True), month=_pillar("庚申", "편재", "편재"),
        day=_pillar("丙午", "일간", "겁재"), hour=_pillar("壬申", "편관", "편재"),
    )


@pytest.fixture(autouse=True)
def _no_strength(monkeypatch: pytest.MonkeyPatch) -> None:
    """대역 명식에는 세력 분석이 없다 — 강약 쪽 조건은 이 검사의 대상이 아니다."""
    monkeypatch.setattr(void_reading, "_strength_side", lambda _r: None)


def _patch_fav(monkeypatch: pytest.MonkeyPatch, fav: dict[str, str]) -> None:
    monkeypatch.setattr("saju_engines.event_scoring.favorability_map", lambda _r: fav)


# ── 사전 ────────────────────────────────────────────────────────────────────────────────
def test_dictionary_carries_the_new_lines_and_passes_lint() -> None:
    raw = _raw()
    assert raw["version"] == "1.4.0"
    assert _lint_void_ten_god_text(VoidTenGodTextFile.model_validate(raw)) == []
    # 원문에 그 칸이 있는 세 군만 — 식상은 본문 교체, 인성은 편인 조건 줄로 넣었다.
    assert {g["group"] for g in raw["groups"] if g.get("caution")} == {"재성", "관성", "비겁"}
    food = _group("식상")["favorable"]
    assert "완성도 욕심이 앞서" in food and "게을러" not in food
    # 끝맺지 못한다는 결과는 그대로 둔다(까닭만 바꿨다).
    assert "시작한 일을 끝맺지 못하는 경향이 있다." in food
    conds = {c["when"]: c["text"] for c in _group("인성")["conditions"]}
    assert _PYEONIN_LINE in conds["god:편인"] and _PYEONIN_LINE not in conds["god:정인"]
    assert "쥐는 방식이 그대로면" in raw["general"]["releaseCaution"]


def test_new_lines_are_caution_form_without_frequency_claims() -> None:
    """빈도 주장('~쪽이 많다')·결과 확정 없이 '~기 쉽다·주의' 꼴로만 적는다."""
    raw = _raw()
    texts = [g["caution"] for g in raw["groups"] if g.get("caution")]
    texts.append(raw["general"]["releaseCaution"])
    for text in texts:
        assert "쉽" in text or "쉬우" in text
        assert "많다" not in text and "대부분" not in text


@pytest.mark.parametrize(
    ("mutate", "needle"),
    [
        (
            lambda d: next(g for g in d["groups"] if g["group"] == "재성").__setitem__(
                "caution", "돈은 어차피 남지 않으니 주의가 필요하다.",
            ),
            "쓰지 않는 낱말 '어차피'",
        ),
        (
            lambda d: d["general"].__setitem__(
                "releaseCaution", "풀리는 때가 와도 반드시 다시 허전해진다.",
            ),
            "단정 어휘",
        ),
    ],
)
def test_lint_checks_the_new_fields(mutate, needle: str) -> None:  # type: ignore[no-untyped-def]
    raw = _raw()
    mutate(raw)
    errors = _lint_void_ten_god_text(VoidTenGodTextFile.model_validate(raw))
    assert any(needle in e for e in errors), errors


# ── 선별 ────────────────────────────────────────────────────────────────────────────────
@pytest.mark.parametrize("role", ["용신", "희신"])
def test_favorable_void_carries_caution_and_release_caution(
    monkeypatch: pytest.MonkeyPatch, role: str,
) -> None:
    _patch_fav(monkeypatch, {"金": role})
    ((key, text),) = void_slot_readings(_wealth_void())
    raw = _raw()
    group = _group("재성")
    assert key == f"공망 酉(월주 정재 · {role} 金)"
    # 십성군 칸 바로 뒤에 주의 줄이 온다.
    assert f"{group['favorable']} {group['caution']}" in text
    assert f"{raw['general']['letGo']} {raw['general']['releaseCaution']}" in text
    assert text.endswith("(출처: 게시물 주장·단정 금지)")


@pytest.mark.parametrize("fav", [{"金": "기신"}, {"金": "구신"}, {"金": "한신"}, {}])
def test_other_roles_carry_neither_line(
    monkeypatch: pytest.MonkeyPatch, fav: dict[str, str],
) -> None:
    """기·구신 공망은 공통 한 줄만, 한신·미확정은 종전 문장만 — 새 문장을 붙이지 않는다."""
    _patch_fav(monkeypatch, fav)
    ((_key, text),) = void_slot_readings(_wealth_void())
    raw = _raw()
    assert _group("재성")["caution"] not in text
    assert raw["general"]["releaseCaution"] not in text


def test_resource_line_is_for_pyeonin_only(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_fav(monkeypatch, {"木": "희신"})
    assert _PYEONIN_LINE in void_slot_readings(_resource_void("편인"))[0][1]
    # 반례 — 정인 공망은 종전 줄("공부에는 마음이 잘 가지 않는다")만 나간다.
    jeongin = void_slot_readings(_resource_void("정인"))[0][1]
    assert _PYEONIN_LINE not in jeongin
    assert "정인 공망이라 공부에는 마음이 잘 가지 않는다." in jeongin


def test_release_caution_appears_once_across_slots(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_fav(monkeypatch, {"金": "희신"})
    chart = _fake(
        year=_pillar("壬申", "편인", "편관", void=True),
        month=_pillar("癸酉", "정인", "정관", void=True),
        day=_pillar("甲戌", "일간", "편재"), hour=_pillar("丙寅", "식신", "비견"),
    )
    readings = void_slot_readings(chart)
    line = _raw()["general"]["releaseCaution"]
    assert [line in t for _, t in readings] == [True, False]
    # 십성군 주의 줄은 자리마다 붙는다(두 자리 모두 관성).
    assert [_group("관성")["caution"] in t for _, t in readings] == [True, True]
