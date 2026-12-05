"""합격 형태 층 — 그 해 세운 글자로 '어떤 형태의 전형과 결이 맞는가'를 한 줄씩(2026-12-05).

배경(데굴님 제공 일간×세운 합격운 강의 대조, doc/v2_2/EXTERNAL_TEXT_GAP_EXAM_YEAR_LECTURE.md):
합격 기류 표지(`ExamOutcomeModifier`)는 기류가 '있다'만 말하고, 준비 성향 층(`exam_stage_traits`)은
원국만 본다. 강의는 같은 세운 글자를 두고 "필기보다 작품 발표 쪽", "면접 쪽", "조직·자격증 쪽",
"특수 직렬 쪽"처럼 **전형의 형태**를 함께 말한다. 이 층은 그 형태 해설만 옮긴다.

- 판정은 전부 기존 엔진 값이다 — 새 임계·새 규칙을 만들지 않는다.
  · 세운 한 기둥의 십성: 천간 + 지지 본기(`ten_god`·`main_hidden_stem`)
  · 세운 지지의 12운성: `twelve_unseong`(일간 기준)
  · 세운 지지의 천을귀인: `sinsal_catalog.CHEONEUL`(일간 기준)
- 조건은 강의가 직접 말한 조합만이다(상관+편재·제왕지처럼 강의에 형태 설명이 없는 것은 싣지 않는다).
- 문구는 `interpretations/exam_form_lens.json` 에서 고르기만 한다.
- 서술 전용이다 — 점수·순위·시기·합격 기류 표지·당락 판정에 개입하지 않는다.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from saju_manse_analysis.sinsal import sinsal_catalog as _cat

from saju_manse_core.pillars.twelve_unseong import twelve_unseong
from saju_shared_types.constants import main_hidden_stem, ten_god
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result

from .dictionaries import EXAM_FORM_LENS_IDS
from .hidden_latent_activation import luck_units

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"

#: 세운 줄 상한 — 넘으면 블록을 내지 않는다(일부 해만 실으면 실리지 않은 해를 오독한다).
MAX_YEARS = 6

EXAM_FORM_HEADER = (
    "[합격 형태 — 그 해 세운 글자와 결이 맞는 전형(엔진 판정 · 서술 전용 · 당락 판정 아님)] "
    "세운 한 기둥의 십성 조합, 세운 지지의 12운성·천을귀인으로 본다."
)
EXAM_FORM_RULE = (
    "(위 줄은 그 해에 어떤 형태의 전형과 결이 맞는지 보는 참고다. 합격·불합격이나 합격 시기의 "
    "근거로 쓰지 말고, 합격 기류는 후보 줄의 표지만 따를 것. 줄이 실리지 않은 해를 두고 '맞는 "
    "전형이 없다'고 말하지 말 것. 표기된 해·글자만 쓰고, 답에는 1~2문장으로 '~와 결이 맞는다'·"
    "'~를 살펴볼 만하다'처럼 가능성으로 말할 것.)"
)

#: 형태 줄을 싣는 한 기둥 십성 쌍 — (사전 id, 두 십성). 강의가 직접 말한 조합만.
_PAIR_FORMS: tuple[tuple[str, frozenset[str]], ...] = (
    ("officer_seal_jeong", frozenset({"정관", "정인"})),
    ("officer_seal_pyeon", frozenset({"편관", "편인"})),
    ("output_wealth", frozenset({"상관", "정재"})),
    ("output_wealth", frozenset({"식신", "편재"})),
)
_STAGE_GWANDAE = "관대"


@dataclass(frozen=True)
class ExamFormYear:
    """세운 한 해의 형태 판정 — 성립한 사전 id 와 표기에 쓰는 엔진 값."""

    year: str
    ganji: str
    stem_god: str
    branch_god: str
    stage: str
    cheoneul: bool
    forms: tuple[str, ...]


@lru_cache(maxsize=4)
def _texts(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, str]:
    """사전 id → 문구(사전 원본, 캐시)."""
    path = dictionaries_dir / "interpretations" / "exam_form_lens.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {it["id"]: it["text"] for it in data["items"]}


def judge_year(day_master: Stem, year: str, ganji: str) -> ExamFormYear | None:
    """세운 한 기둥의 형태 판정(간지가 온전하지 않으면 None).

    Args:
        day_master: 일간.
        year: 세운 라벨('2027').
        ganji: 세운 간지('丁未').
    """
    if len(ganji) < 2:
        return None
    try:
        stem, branch = Stem(ganji[0]), Branch(ganji[1])
    except ValueError:
        return None
    stem_god = str(ten_god(day_master, stem))
    branch_god = str(ten_god(day_master, main_hidden_stem(branch)))
    stage = twelve_unseong(day_master, branch)
    cheoneul = branch in _cat.CHEONEUL.get(day_master, [])
    gods = {stem_god, branch_god}
    forms: list[str] = []
    for form_id, pair in _PAIR_FORMS:
        if pair <= gods and form_id not in forms:
            forms.append(form_id)
    if stage == _STAGE_GWANDAE:
        forms.append("stage_gwandae")
    if cheoneul:
        forms.append("noble_cheoneul")
    return ExamFormYear(year, ganji[:2], stem_god, branch_god, stage, cheoneul, tuple(forms))


def exam_form_years(
    result: ManseV2Result, periods: Sequence[tuple[str, str]],
) -> list[ExamFormYear]:
    """기간들의 세운 해마다 형태 판정(시점 순). 일간이 없으면 빈 목록.

    Args:
        result: 본인 명식.
        periods: (기간 라벨, 운 간지) — `hidden_latent_activation.luck_units` 와 같은 약속
            ('YYYY-MM' 라벨도 그 달이 속한 절기년의 세운으로 환원된다).
    """
    if result.pillars is None or not periods:
        return []
    try:
        dm = Stem(result.pillars.day_master)
    except ValueError:
        return []
    units = sorted(
        (u for u in luck_units(result, list(periods)) if u.layer == "sewoon"),
        key=lambda u: u.label,
    )
    out: list[ExamFormYear] = []
    for u in units:
        judged = judge_year(dm, u.label, u.ganji)
        if judged is not None:
            out.append(judged)
    return out


def exam_form_block(
    result: ManseV2Result, periods: Sequence[tuple[str, str]],
) -> list[str]:
    """합격 형태 블록(채팅 말미·리포트 기간 섹션 공용) — 실을 줄이 없으면 빈 목록.

    Args:
        result: 본인 명식.
        periods: (기간 라벨, 운 간지). 세운 해만 본다.

    Returns:
        머리말 + 세운 줄(형태가 성립한 해만) + 형태 줄(사전 순, 같은 형태의 해를 묶음) + 사용 규칙.
        세운 해가 `MAX_YEARS` 를 넘거나 성립한 형태가 없으면 빈 목록.
    """
    years = exam_form_years(result, periods)
    if not years or len(years) > MAX_YEARS:
        return []
    hit = [y for y in years if y.forms]
    if not hit:
        return []
    texts = _texts()
    unit_lines: list[str] = []
    for y in hit:
        tail = f" · 12운성 {y.stage}" if "stage_gwandae" in y.forms else ""
        tail += " · 천을귀인" if y.cheoneul else ""
        unit_lines.append(
            f"세운 {y.year} {y.ganji}: 천간 {y.ganji[0]} = {y.stem_god} / "
            f"지지 {y.ganji[1]} = {y.branch_god}{tail}"
        )
    form_lines: list[str] = []
    for form_id in EXAM_FORM_LENS_IDS:
        when = [y.year for y in hit if form_id in y.forms]
        if when and form_id in texts:
            form_lines.append(f"- [{'·'.join(when)}] {texts[form_id]}")
    if not form_lines:
        return []
    return [EXAM_FORM_HEADER, *unit_lines, *form_lines, EXAM_FORM_RULE]
