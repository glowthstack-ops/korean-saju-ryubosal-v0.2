"""원국 공부 구조 층 — 월지와 연주로 '공부라는 길로 풀리는 구조인가'를 본다(2026-12-19).

배경(데굴님 제공 합격운 영상 대조, doc/v2_2/EXTERNAL_TEXT_GAP_EXAM_LUCK_VIDEO.md):
강의는 시험운을 볼 때 원국부터 본다 — "자기가 공부 사주인지 아닌지". 보는 자리는 둘이다.

- 월지: 인성이면 공부 사주라 하되, 월지 지장간의 글자가 천간에 투간해 있어야 공부로 풀린다.
  월지가 편재·상관이면 공부로 잘 풀리지 않고, 비견이면 승부욕은 있어도 마음이 약해 동기가 필요하다.
- 연주(학창 시절): 인성이 있으면(지장간 포함) 좋다. 다만 연지가 일간 기준 목욕·병·절이거나
  공망이면 공부운이 약하다 — 그 시기에 덜 하고 뒤에 하거나 공부가 길어진다.

- 판정은 전부 기존 엔진 값이다 — 새 임계·새 규칙을 만들지 않는다.
  · 월지 본기 십성: `Pillar.branch_main_ten_god`
  · 투간: 월지 지장간 글자가 연·월·시 천간에 있음(격국 후보 판정 `geokguk_eval.build_candidates`
    와 같은 관례 — 일간은 세지 않는다)
  · 연주 인성: 연간 십성 + 연지 지장간 십성(`HiddenStem.ten_god`)
  · 연지 12운성·공망: `Pillar.twelve_unseong`·`Pillar.gongmang_hit`
- 조건은 강의가 직접 말한 자리만이다(월지 정재·식신·겁재·관성 등에는 줄을 내지 않는다).
- 문구는 `interpretations/study_structure.json` 에서 고르기만 한다.
- 서술 전용이다 — 점수·순위·시기·합격 기류 표지·당락 판정에 개입하지 않는다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from saju_shared_types.manse_result import ManseV2Result

from . import period_v2_config
from .dictionaries import STUDY_STRUCTURE_IDS

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"

STUDY_STRUCTURE_HEADER = (
    "[원국 공부 구조 — 월지·연주로 보는 공부와의 거리(엔진 판정 · 서술 전용 · 성적·합격 판정 "
    "아님)] "
    "월지는 타고난 공부 구조를, 연주는 학창 시절(스무 살 무렵까지)의 공부 흐름을 본다."
)
STUDY_STRUCTURE_RULE = (
    "(위 줄은 공부라는 길로 풀리기 쉬운 구조인지 보는 참고다. 머리가 좋고 나쁨이나 성적·합격·"
    "불합격의 근거로 쓰지 말 것 — 똑똑한 것과 공부로 길이 풀리는 것은 별개다. 어려운 쪽으로 읽는 "
    "줄은 '공부로 가려면 남보다 더 노력이 필요하다'로 분명히 말하되 '공부를 못한다'·'공부와 인연이 "
    "없다'로 말하지 말 것. 연주 줄은 학창 시절 이야기다 — 그 나이를 지난 사람에게는 지난 일로 "
    "말하고, 지금의 시험은 운(대운·세운)을 함께 볼 것. 줄이 실리지 않은 자리를 두고 뜻을 지어내지 "
    "말 것. 표기된 글자만 쓸 것.)"
)

_SEAL = ("정인", "편인")
_MONTH_WEALTH_OUTPUT = ("편재", "상관")
_MONTH_PEER = "비견"
_LOW_STAGES = ("목욕", "병", "절")
_STAGE_BYEONG = "병"


@dataclass(frozen=True)
class StudyStructure:
    """원국 공부 구조 판정 — 성립한 사전 id 와 표기에 쓰는 엔진 값."""

    month_branch: str
    month_god: str
    #: 월지 지장간 글자(여기·중기·본기 순, 사전 표기 그대로).
    month_hidden: tuple[str, ...]
    #: 그 가운데 연·월·시 천간에 드러난 글자('甲(연간)' 꼴).
    month_revealed: tuple[str, ...]
    year_ganji: str
    year_stem_god: str
    year_branch_god: str
    year_stage: str
    year_void: bool
    #: 연주의 인성 자리('연간 편인'·'연지 지장간 정인' 꼴).
    year_seals: tuple[str, ...]
    items: tuple[str, ...]


@lru_cache(maxsize=4)
def _texts(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, dict[str, Any]]:
    """사전 id → 항목(사전 원본, 캐시)."""
    path = dictionaries_dir / "interpretations" / "study_structure.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {it["id"]: it for it in data["items"]}


def judge(result: ManseV2Result) -> StudyStructure | None:
    """원국 공부 구조 판정(명식이 없으면 None). 시주를 몰라도 판정한다(시간 투간만 빠진다)."""
    pil = result.pillars
    if pil is None:
        return None
    month, year = pil.month, pil.year
    hidden = tuple(h.stem for h in month.hidden_stems)
    stems = [("연간", year.stem), ("월간", month.stem)]
    if pil.hour is not None:
        stems.append(("시간", pil.hour.stem))
    revealed = tuple(f"{stem}({pos})" for pos, stem in stems if stem in hidden)
    seals: list[str] = []
    if year.stem_ten_god in _SEAL:
        seals.append(f"연간 {year.stem_ten_god}")
    for h in year.hidden_stems:
        if h.ten_god in _SEAL:
            where = "연지 본기" if h.type == "main" else "연지 지장간"
            seals.append(f"{where} {h.stem} {h.ten_god}")
    items: list[str] = []
    if month.branch_main_ten_god in _SEAL:
        items.append("month_seal_tougan" if revealed else "month_seal_plain")
    elif month.branch_main_ten_god in _MONTH_WEALTH_OUTPUT:
        items.append("month_wealth_output")
    elif month.branch_main_ten_god == _MONTH_PEER:
        items.append("month_peer")
    if seals:
        items.append("year_seal")
    if year.twelve_unseong in _LOW_STAGES or year.gongmang_hit:
        items.append("year_weak")
    return StudyStructure(
        month.branch, month.branch_main_ten_god, hidden, revealed, year.ganji,
        year.stem_ten_god, year.branch_main_ten_god, year.twelve_unseong,
        bool(year.gongmang_hit), tuple(seals), tuple(items),
    )


def study_structure_block(result: ManseV2Result) -> list[str]:
    """원국 공부 구조 블록(채팅 구조 블록·학업 리포트 원국 섹션 공용) — 실을 줄이 없으면 빈 목록.

    Returns:
        머리말 + 사실 줄 2(월지·연주) + 항목 줄(사전 순) + 사용 규칙. 플래그가 꺼져 있거나 성립한
        항목이 없으면 빈 목록.
    """
    if not period_v2_config.STUDY_STRUCTURE_ENABLED:
        return []
    judged = judge(result)
    if judged is None or not judged.items:
        return []
    texts = _texts()
    month_line = (
        f"월지 {judged.month_branch} = {judged.month_god}(지장간 {'·'.join(judged.month_hidden)})"
    )
    if judged.month_revealed:
        month_line += f" — 천간에 드러난 글자 {'·'.join(judged.month_revealed)}"
    year_facts = [f"12운성 {judged.year_stage}"]
    if judged.year_void:
        year_facts.append("공망")
    if judged.year_seals:
        year_facts.append("인성 — " + ", ".join(judged.year_seals))
    year_line = (
        f"연주 {judged.year_ganji}: 천간 {judged.year_ganji[0]} = {judged.year_stem_god} / "
        f"지지 {judged.year_ganji[1]} = {judged.year_branch_god} · {' · '.join(year_facts)}"
    )
    item_lines: list[str] = []
    for item_id in STUDY_STRUCTURE_IDS:
        item = texts.get(item_id)
        if item_id not in judged.items or item is None:
            continue
        text = str(item["text"])
        if item_id == "year_weak" and judged.year_stage == _STAGE_BYEONG and item.get("textByeong"):
            text = f"{text} {item['textByeong']}"
        item_lines.append(f"- {text}")
    if not item_lines:
        return []
    return [STUDY_STRUCTURE_HEADER, month_line, year_line, *item_lines, STUDY_STRUCTURE_RULE]


__all__ = [
    "STUDY_STRUCTURE_HEADER", "STUDY_STRUCTURE_RULE", "StudyStructure", "judge",
    "study_structure_block",
]
