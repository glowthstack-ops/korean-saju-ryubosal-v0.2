"""시험운 주의 신호 층 — 그 해 세운 글자로 '시험운에 불리하게 읽는 해'를 알린다(2026-12-19).

배경(데굴님 제공 합격운 영상 대조, doc/v2_2/EXTERNAL_TEXT_GAP_EXAM_LUCK_VIDEO.md):
강의는 시험운이 불리한 시기를 ① 상관·편재·비견이 드는 때 ② 12운성 목욕·병·절 ③ 공망 ④ 형·충·
파가 드는 때로 꼽고, "불리하다고 떨어지는 것이 아니라 노력에 비해 결과가 덜 나오니 기대치를 낮추고
더 심기일전하라"고 맺는다. 데굴님 결정: "해당 위험을 고지하는게 맞을 것 같아. 위험하니 더 노력이
필요하다 식으로".

- 판정은 전부 기존 엔진 값이다. 블록에는 세 신호 가운데 둘 이상 겹친 해만 싣는다(`MIN_FACTORS`,
  데굴님 결정 2026-12-19 — 신호 하나는 87.5%의 해에 서서 가르는 힘이 없다).
  · 세운 한 기둥의 십성: 천간 + 지지 본기(`ten_god`·`main_hidden_stem`)
  · 세운 지지의 12운성: `twelve_unseong`(일간 기준)
  · 세운 지지 × 원국 지지의 형·충·파: 공유 상수(`BRANCH_CLASHES`·`PUNISHMENT_*`·`BRANCH_BREAKS`).
    육합이 함께 서는 쌍(巳申·寅亥)의 파는 세지 않는다(합 체계 P0 — 육합 자체 파 제외).
- ③ 운의 공망은 싣지 않는다 — 현행 공망 의미론은 운에서 공망 글자가 직접 오는 것을 전실(塡實)로
  읽어 강의와 방향이 다르다(데굴님 결정 2026-12-19: 넣지 않는다).
- 상관은 원국에 정인이 드러나 있거나 같은 세운 기둥에 정인이 함께 들면 세지 않는다(2026-12-19 두
  번째 합격운 강의 대조 — 정인이 상관을 다듬는 모양, 엔진의 상관패인 합격 패턴과 같은 조합).
- 대운은 이 층에서 보지 않는다 — 대운의 판은 `luck_phase` 의 '공부할 나이의 대운' 줄이 맡는다.
- 문구는 `interpretations/exam_caution_lens.json` 에서 고르기만 한다.
- 서술 전용이다 — 점수·순위·시기·합격 기류 표지·당락 판정에 개입하지 않는다.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from saju_manse_core.pillars.twelve_unseong import twelve_unseong
from saju_shared_types.constants import (
    BRANCH_BREAKS,
    BRANCH_CLASHES,
    PUNISHMENT_MUTUAL,
    PUNISHMENT_TRIPLES,
    SELF_PUNISHMENT,
    SIX_COMBINATIONS,
    main_hidden_stem,
    ten_god,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result

from .dictionaries import EXAM_CAUTION_LENS_IDS
from .exam_form_lens import natal_visible_gods
from .hidden_latent_activation import luck_units

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"

#: 세운 줄 상한 — 넘으면 블록을 내지 않는다(합격 형태 층과 같은 값·같은 이유).
MAX_YEARS = 6
#: 블록에 싣는 해의 신호 수 하한(2026-12-19 데굴님 결정 — 제안 "둘 이상 겹친 해에만"). 신호
#: 하나는 87.5%의 해에 서서 가르는 힘이 없다(무작위 명식 400개 × 12해: 하나 39.7%·둘 40.0%·
#: 셋 7.8%). 둘 이상이면 47.8%(상관 예외를 넣기 전 값).
MIN_FACTORS = 2

EXAM_CAUTION_HEADER = (
    "[시험운 주의 신호 — 그 해 세운 글자(엔진 판정 · 서술 전용 · 불합격 판정 아님)] "
    "세운 한 기둥의 십성, 세운 지지의 12운성, 세운 지지와 원국 지지의 형·충·파로 본다."
)
EXAM_CAUTION_RULE = (
    "(위 줄은 그 해 시험·공부에서 더 챙겨야 할 위험을 알리는 줄이다. 실린 해에는 '시험운이 불리한 "
    "쪽이라 평소보다 더 노력이 필요하다'를 분명히 말하되, 불합격·탈락으로 말하지 말 것. 같은 해에 "
    "'합격 기류 있음' 표지나 [합격 형태] 줄이 함께 있으면 유리한 쪽을 먼저 말하고 주의는 그 뒤에 "
    "'그래도 이 점은 더 챙겨야 한다'로 덧붙일 것. 줄이 실리지 않은 해를 두고 '걱정할 것이 없다'고 "
    "말하지 말 것(신호가 둘 이상 겹친 해만 실었다). 세 가지가 모두 겹친 해는 두 가지인 해보다 더 "
    "무겁게 말할 것. 표기된 해·글자만 쓰고, 답에는 해마다 1~2문장으로 말할 것.)"
)

#: 강의가 시험운에 불리하게 꼽은 십성 — 정확히 이 셋(겁재·정재·식신은 꼽지 않았다).
_SCATTER_GODS: tuple[str, ...] = ("상관", "편재", "비견")
_HURT = "상관"
_SEAL = "정인"
#: 강의가 불리하게 꼽은 12운성.
_LOW_STAGES: tuple[str, ...] = ("목욕", "병", "절")
_STAGE_BYEONG = "병"
#: 원국 자리 이름(표기용).
_PALACE_KO: dict[str, str] = {"year": "연지", "month": "월지", "day": "일지", "hour": "시지"}
#: 읽은 소리에 받침이 있는 지지(丑 축·寅 인·辰 진·申 신·戌 술) — 조사 '과', 나머지는 '와'.
_FINAL_CONSONANT_BRANCHES: frozenset[str] = frozenset("丑寅辰申戌")


def with_particle(branch: str) -> str:
    """지지 글자에 '와/과'를 붙인 표기('申과'·'午와')."""
    return f"{branch}{'과' if branch in _FINAL_CONSONANT_BRANCHES else '와'}"


@dataclass(frozen=True)
class ExamCautionYear:
    """세운 한 해의 주의 신호 판정 — 성립한 사전 id 와 표기에 쓰는 엔진 값."""

    year: str
    ganji: str
    stem_god: str
    branch_god: str
    stage: str
    #: 든 불리 십성('천간 상관'·'지지 비견' 꼴).
    gods: tuple[str, ...]
    #: 원국 지지와의 형·충·파('일지 申과 충' 꼴).
    relations: tuple[str, ...]
    factors: tuple[str, ...]


@lru_cache(maxsize=4)
def _dict(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, Any]:
    """사전 원본(캐시)."""
    path = dictionaries_dir / "interpretations" / "exam_caution_lens.json"
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def branch_hit_kind(luck: Branch, natal: Branch) -> str | None:
    """세운 지지 × 원국 지지 한 쌍의 형·충·파(없으면 None).

    충 → 형(삼형의 두 글자·상형·같은 글자 자형) → 파 순으로 하나만 낸다. 육합이 함께 서는 쌍의 파는
    세지 않는다(巳申은 형으로, 寅亥는 관계 없음으로 남는다).
    """
    pair = frozenset({luck, natal})
    if pair in BRANCH_CLASHES:
        return "충"
    if luck is natal:
        return "형" if luck in SELF_PUNISHMENT else None
    if pair in PUNISHMENT_MUTUAL or any(pair <= triple for triple in PUNISHMENT_TRIPLES):
        return "형"
    if pair in BRANCH_BREAKS and pair not in SIX_COMBINATIONS:
        return "파"
    return None


def _natal_branches(result: ManseV2Result) -> list[tuple[str, Branch]]:
    """원국 (자리, 지지) — 시주 미상이면 세 자리."""
    pil = result.pillars
    if pil is None:
        return []
    out: list[tuple[str, Branch]] = []
    for pos in ("year", "month", "day", "hour"):
        pillar = getattr(pil, pos)
        if pillar is None:
            continue
        try:
            out.append((pos, Branch(pillar.branch)))
        except ValueError:
            continue
    return out


def judge_year(result: ManseV2Result, year: str, ganji: str) -> ExamCautionYear | None:
    """세운 한 기둥의 주의 신호 판정(간지·일간이 온전하지 않으면 None).

    Args:
        result: 본인 명식(일간·원국 지지).
        year: 세운 라벨('2027').
        ganji: 세운 간지('丁未').
    """
    if result.pillars is None or len(ganji) < 2:
        return None
    try:
        dm = Stem(result.pillars.day_master)
        stem, branch = Stem(ganji[0]), Branch(ganji[1])
    except ValueError:
        return None
    stem_god = str(ten_god(dm, stem))
    branch_god = str(ten_god(dm, main_hidden_stem(branch)))
    stage = twelve_unseong(dm, branch)
    # 정인이 원국에 드러나 있거나 같은 기둥에 함께 들면 상관은 불리로 세지 않는다.
    seal_guard = _SEAL in {stem_god, branch_god} or _SEAL in natal_visible_gods(result)
    gods = tuple(
        f"{side} {god}"
        for side, god in (("천간", stem_god), ("지지", branch_god))
        if god in _SCATTER_GODS and not (god == _HURT and seal_guard)
    )
    relations = tuple(
        f"{_PALACE_KO[pos]} {with_particle(natal.value)} {kind}"
        for pos, natal in _natal_branches(result)
        if (kind := branch_hit_kind(branch, natal)) is not None
    )
    factors: list[str] = []
    if gods:
        factors.append("scatter_gods")
    if stage in _LOW_STAGES:
        factors.append("stage_low")
    if relations:
        factors.append("branch_hit")
    return ExamCautionYear(
        year, ganji[:2], stem_god, branch_god, stage, gods, relations, tuple(factors),
    )


def exam_caution_years(
    result: ManseV2Result, periods: Sequence[tuple[str, str]],
) -> list[ExamCautionYear]:
    """기간들의 세운 해마다 주의 신호 판정(시점 순). 일간이 없으면 빈 목록.

    Args:
        result: 본인 명식.
        periods: (기간 라벨, 운 간지) — `hidden_latent_activation.luck_units` 와 같은 약속
            ('YYYY-MM' 라벨도 그 달이 속한 절기년의 세운으로 환원된다).
    """
    if result.pillars is None or not periods:
        return []
    units = sorted(
        (u for u in luck_units(result, list(periods)) if u.layer == "sewoon"),
        key=lambda u: u.label,
    )
    out: list[ExamCautionYear] = []
    for u in units:
        judged = judge_year(result, u.label, u.ganji)
        if judged is not None:
            out.append(judged)
    return out


def exam_caution_block(
    result: ManseV2Result, periods: Sequence[tuple[str, str]],
) -> list[str]:
    """시험운 주의 신호 블록(채팅 말미·리포트 기간 섹션 공용) — 실을 줄이 없으면 빈 목록.

    Args:
        result: 본인 명식.
        periods: (기간 라벨, 운 간지). 세운 해만 본다.

    Returns:
        머리말 + 세운 줄(신호가 `MIN_FACTORS` 개 이상 겹친 해만) + 신호 줄(사전 순, 같은 신호의
        해를 묶음) + 공통 문장 + 사용 규칙. 세운 해가 `MAX_YEARS` 를 넘거나 그런 해가 없으면
        빈 목록.
    """
    years = exam_caution_years(result, periods)
    if not years or len(years) > MAX_YEARS:
        return []
    hit = [y for y in years if len(y.factors) >= MIN_FACTORS]
    if not hit:
        return []
    data = _dict()
    items = {it["id"]: it for it in data["items"]}
    unit_lines: list[str] = []
    for y in hit:
        facts: list[str] = [*y.gods]
        if "stage_low" in y.factors:
            facts.append(f"12운성 {y.stage}")
        facts += [f"원국 {rel}" for rel in y.relations]
        unit_lines.append(
            f"세운 {y.year} {y.ganji}: 천간 {y.ganji[0]} = {y.stem_god} / "
            f"지지 {y.ganji[1]} = {y.branch_god} — {' · '.join(facts)}"
        )
    factor_lines: list[str] = []
    for factor_id in EXAM_CAUTION_LENS_IDS:
        when = [y for y in hit if factor_id in y.factors]
        item = items.get(factor_id)
        if not when or item is None:
            continue
        text = str(item["text"])
        if factor_id == "stage_low" and item.get("textByeong"):
            byeong = [y.year for y in when if y.stage == _STAGE_BYEONG]
            if byeong:
                text = f"{text} ({'·'.join(byeong)}년) {item['textByeong']}"
        factor_lines.append(f"- [{'·'.join(y.year for y in when)}] {text}")
    if not factor_lines:
        return []
    return [
        EXAM_CAUTION_HEADER, *unit_lines, *factor_lines, f"- {data['common']}", EXAM_CAUTION_RULE,
    ]


__all__ = [
    "EXAM_CAUTION_HEADER", "EXAM_CAUTION_RULE", "MAX_YEARS", "MIN_FACTORS", "ExamCautionYear",
    "branch_hit_kind", "exam_caution_block", "exam_caution_years", "judge_year", "with_particle",
]
