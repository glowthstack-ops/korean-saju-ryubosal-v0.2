"""두 번째 합격운 강의(격·상신) 대조 — 원국 만남 줄·뿌리 덧말·상관 예외 (2026-12-19).

데굴님이 함께 검토해 달라고 준 강의를 대조해 ① 원국에 정인·정관이 드러난 명식의 상관 세운 줄
② 원국에 편인·편관이 드러난 명식의 식신 세운 줄 ③ 편관 계열 줄이 선 해에 일간의 뿌리가 없을 때의
덧말 ④ 시험운 주의 신호에서 정인이 있으면 상관을 세지 않는 예외를 반영했다. 격별 상신 운과 원국
글자 + 운 글자 짝은 측정에서 가르는 힘이 없어 표지·점수에 넣지 않았다. 전부 서술 전용이다.
대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_EXAM_GEOK_LECTURE.md.
"""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services.manse_service import calculate
from saju_engines import exam_caution_lens as C
from saju_engines import exam_form_lens as F
from saju_engines.dictionaries import (
    EXAM_FORM_LENS_IDS,
    ExamFormLensFile,
    _lint_exam_form_lens,
    lint_dictionaries,
    validate_dictionaries,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.enums import Stem

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"

# 甲申·己巳·丙申·癸巳(丙 일간) — 원국에 편인·상관·비견·정관·편재가 드러나 있고 정인은 없다.
# 일간의 뿌리는 있다(巳).
_CASE = BirthInput(
    birth_date=date(2004, 5, 17), birth_time=time(10, 30), birth_place_name="서울", gender="male",
)


def _forms(
    day_master: str, ganji: str, natal: set[str], rooted: bool | None = None,
) -> tuple[str, ...]:
    judged = F.judge_year(
        Stem(day_master), "2030", ganji, natal_gods=frozenset(natal), rooted=rooted,
    )
    assert judged is not None
    return judged.forms


# ── ①·② 원국 글자와 세운 글자가 만나는 줄 ────────────────────────────────────────


@pytest.mark.parametrize(
    ("ganji", "natal", "expected"),
    [
        ("丁亥", {"정인", "정관"}, True),    # 甲 일간 — 천간 丁 = 상관
        ("壬午", {"정인", "정관"}, True),    # 지지 午 본기 丁 = 상관
        ("丁亥", {"정인"}, False),            # 정관이 원국에 없다
        ("丁亥", {"정관", "편인"}, False),    # 정인이 아니라 편인
        ("丙戌", {"정인", "정관"}, False),    # 丙 = 식신 — 상관이 아니다
        ("丁亥", set(), False),
    ],
)
def test_seal_officer_chart_meets_hurting_officer_year(
    ganji: str, natal: set[str], expected: bool,
) -> None:
    assert ("natal_seal_hurt" in _forms("甲", ganji, natal)) is expected


@pytest.mark.parametrize(
    ("ganji", "natal", "expected"),
    [
        ("丙戌", {"편인", "편관"}, True),     # 甲 일간 — 천간 丙 = 식신
        ("壬巳", {"편인", "편관"}, True),     # 지지 巳 본기 丙 = 식신
        ("丙戌", {"편인"}, False),
        ("丙戌", {"정인", "편관"}, False),
        ("丁亥", {"편인", "편관"}, False),    # 丁 = 상관
    ],
)
def test_killing_seal_chart_meets_eating_god_year(
    ganji: str, natal: set[str], expected: bool,
) -> None:
    assert ("natal_killseal_food" in _forms("甲", ganji, natal)) is expected


# ── ③ 일간의 뿌리 덧말 ───────────────────────────────────────────────────────────


def test_root_note_follows_killing_lines_only() -> None:
    # 甲 일간 × 壬申 = 편인·편관 한 기둥(officer_seal_pyeon)
    assert "officer_seal_pyeon" in _forms("甲", "壬申", set(), rooted=False)
    assert "root_weak" in _forms("甲", "壬申", set(), rooted=False)
    assert "root_weak" not in _forms("甲", "壬申", set(), rooted=True)
    assert "root_weak" not in _forms("甲", "壬申", set(), rooted=None)   # 판정 못 함 — 덧말 없음
    # 식신 세운 × 원국 편인·편관 줄에도 붙는다.
    assert "root_weak" in _forms("甲", "丙戌", {"편인", "편관"}, rooted=False)
    # 편관 계열 줄이 없으면 뿌리가 없어도 붙지 않는다(정관+정인 줄 · 상관 줄).
    assert "officer_seal_jeong" in _forms("甲", "癸酉", set(), rooted=False)
    assert "root_weak" not in _forms("甲", "癸酉", set(), rooted=False)
    assert "root_weak" not in _forms("甲", "丁亥", {"정인", "정관"}, rooted=False)


def test_day_master_root_uses_existing_rooting_rule() -> None:
    result = calculate(_CASE)
    assert F.day_master_rooted(result) is True          # 丙 일간 — 월지·시지 巳
    assert F.natal_visible_gods(result) == frozenset({"편인", "상관", "비견", "정관", "편재"})
    assert "일간" not in F.natal_visible_gods(result)


def test_block_carries_natal_facts_and_root_note() -> None:
    result = calculate(_CASE)
    years = F.exam_form_years(result, [("2026", ""), ("2027", ""), ("2028", "")])
    assert all("root_weak" not in y.forms for y in years)  # 뿌리 있는 명식
    assert "붙은 뒤의 부담을 말하는 줄" in F.EXAM_FORM_RULE
    texts = F._texts()
    assert "붙은 뒤가 버거울 수 있다" in texts["root_weak"]
    assert "남다른 능력" in texts["natal_seal_hurt"]
    assert "공적인 일을 맡는" in texts["natal_killseal_food"]


# ── ④ 주의 신호의 상관 예외 ──────────────────────────────────────────────────────


def test_hurting_officer_is_not_counted_when_seal_is_present(monkeypatch) -> None:
    result = calculate(_CASE)  # 丙 일간 — 상관 = 己, 정인 = 乙
    plain = C.judge_year(result, "2029", "己酉")  # 원국에 정인 없음 → 상관을 센다
    assert plain is not None and "천간 상관" in plain.gods
    same_pillar = C.judge_year(result, "2059", "己卯")  # 같은 기둥에 정인(卯 본기 乙)
    assert same_pillar is not None and same_pillar.gods == ()
    assert "scatter_gods" not in same_pillar.factors
    # 원국에 정인이 드러난 명식이면 상관만 든 해는 세지 않고, 편재·비견은 그대로 센다.
    monkeypatch.setattr(C, "natal_visible_gods", lambda _r: frozenset({"정인"}))
    guarded = C.judge_year(result, "2029", "己酉")
    assert guarded is not None and "천간 상관" not in guarded.gods
    wealth = C.judge_year(result, "2030", "庚戌")  # 천간 庚 = 편재
    assert wealth is not None and "천간 편재" in wealth.gods


# ── 사전 ────────────────────────────────────────────────────────────────────────


def test_dictionary_ids_and_lint() -> None:
    assert validate_dictionaries(_DICTS) == []
    assert lint_dictionaries(_DICTS) == []
    assert EXAM_FORM_LENS_IDS[-3:] == ("natal_seal_hurt", "natal_killseal_food", "root_weak")
    raw = json.loads(
        (_DICTS / "interpretations" / "exam_form_lens.json").read_text(encoding="utf-8")
    )
    assert _lint_exam_form_lens(ExamFormLensFile.model_validate(raw)) == []
    bad = json.loads(json.dumps(raw))
    bad["items"][-1]["text"] = "일간의 뿌리가 없는 명식은 붙어도 반드시 그만두게 된다고 읽는다."
    assert any(
        "금지 어휘" in e for e in _lint_exam_form_lens(ExamFormLensFile.model_validate(bad))
    )
    caution = json.loads(
        (_DICTS / "interpretations" / "exam_caution_lens.json").read_text(encoding="utf-8")
    )
    assert "정인" in caution["items"][0]["condition"]
