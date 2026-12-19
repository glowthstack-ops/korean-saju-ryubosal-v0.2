"""운의 단계 문구 — 대운과 나이대, 세운 천간이 넘어가는 해(2026-12-02 라이브·전화 상담 대조).

대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §15.

① 대운과 나이대 — 상담자는 "공부해야 될 때 인성 대운, 취직해야 될 때 관 대운, 아이 낳아야 될 때쯤
식신 대운"을 좋은 순서로 읽었다. 나이 구간은 데굴님 지정(2026-12-02): "공부할 나이는 대운 시작
나이부터 30세까지고(대학원 때문에), 취직나이는 20세부터 65세까지, 아이키울 나이는 빠르면 20세부터
긴한데 요샌 많이들 늦어서 30대 중반부터 시작되기도 해." 아이 기르기 구간의 끝과 겹침 하한(5년)은
사전에 적은 구현 값이다. 2026-12-19(합격운 영상 대조, doc/v2_2/EXTERNAL_TEXT_GAP_EXAM_LUCK_VIDEO.md,
데굴님 "8은 넣는게 나을 것 같아"): 공부할 나이 × 식상·재성·비겁 대운 줄(`study_outside`)을 더했다 —
대운이 '공부 판인지 다른 데로 마음이 가는 판인지'를 말한다. 한 항목이 세 십성군을 함께 보며
(`extraGroups`), 같은 대운에 인성이 함께 있으면 내지 않는다(`unlessGroup` — 공부 줄과 엇갈린 말을
한 대운에 싣지 않는다).

② 세운 천간이 넘어가는 해 — 세운 천간은 두 해씩 같은 오행이고(甲乙·丙丁·戊己·庚辛·壬癸), 일간
기준 십성군은 비겁→식상→재성→관성→인성 순으로 넘어간다. 상담자가 그 넘어감을 마음의 변화로 푼 세
쌍(비겁→식상·식상→재성·재성→관성)만 문장이 있다. 문장이 없는 쌍의 해에는 아무것도 내지 않는다.

서술 전용 — 사건 점수·후보 선별·판정에 관여하지 않는다. 문구는 사전
`interpretations/luck_phase_text.json` 에서 고르기만 한다. 플래그 `SAJU_LUCK_PHASE_ENABLED`.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from saju_shared_types.constants import STEM_ELEMENT
from saju_shared_types.enums import Stem
from saju_shared_types.manse_result import ManseV2Result

from . import period_v2_config
from .simple_reading import CHAT_YEAR_SCOPE, element_group

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"
#: 십성 → 십성군(`simple_reading._GROUP_OF` 와 같은 분류).
_GROUP_OF: dict[str, str] = {
    "비견": "비겁", "겁재": "비겁", "식신": "식상", "상관": "식상",
    "편재": "재성", "정재": "재성", "편관": "관성", "정관": "관성",
    "편인": "인성", "정인": "인성",
}
#: 대운 한 구간의 햇수.
DAEWOON_YEARS = 10


@lru_cache(maxsize=4)
def _texts(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, Any]:
    path = dictionaries_dir / "interpretations" / "luck_phase_text.json"
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _group_absent(result: ManseV2Result, group: str) -> bool:
    """원국 표면에 그 십성군이 없는가 — 시주를 모르면 말하지 않는다(시주에 있을 수 있다)."""
    from .love_type import group_visible_counts  # 지역 import — 순환 의존 회피

    if result.pillars is None or result.pillars.hour is None:
        return False
    return group_visible_counts(result).get(group, 0) == 0


def daewoon_life_stage_lines(
    result: ManseV2Result, start_year: int, end_year: int,
    *, only: frozenset[str] | None = None,
) -> list[str]:
    """[start_year, end_year] 와 겹치는 대운 가운데 나이대와 십성군이 맞물리는 대운마다 1줄.

    공부할 나이 × 인성 대운, 공부할 나이 × 식상·재성·비겁 대운(인성이 함께 없을 때), 일할 나이 ×
    관성 대운, 아이 기를 나이 × 식상 대운. 대운의 천간 또는 지지 본기 십성이 그 군이고, 대운 10년
    가운데 사전의 겹침 하한(년) 이상이 나이 구간 안에 들 때만 줄을 낸다. 맞물리지 않는 대운에
    대해서는 아무 줄도 내지 않는다(어긋남을 말하지 않는다).

    Args:
        result: 대운표가 있는 만세 결과.
        start_year, end_year: 질문·페이지 창(연, 양끝 포함).
        only: 이 id 의 항목만 본다(None 이면 전부) — 시험·공부 질문은 공부 항목만 싣는다.

    Returns:
        머리말 + 나이대 항목마다 1줄(해당 대운이 없거나 플래그가 꺼져 있으면 빈 목록).
    """
    if not period_v2_config.LUCK_PHASE_ENABLED:
        return []
    lc = result.luck_cycles
    if lc is None or not lc.daewoon_table:
        return []
    stage = _texts()["daewoonLifeStage"]
    min_overlap = int(stage["minOverlapYears"])
    first_age = int(lc.daewoon_table[0].start_age)
    # 나이대 항목마다 맞물리는 대운을 모아 한 줄로 낸다(같은 문장을 대운마다 되풀이하지 않는다).
    hits: dict[str, list[str]] = {}
    for dw in lc.daewoon_table:
        s = dw.approx_start_date.year if dw.approx_start_date else None
        e = dw.approx_end_date.year if dw.approx_end_date else None
        if s is None or (e or 9999) < start_year or s > end_year:
            continue
        a0 = int(dw.start_age)
        a1 = a0 + DAEWOON_YEARS - 1
        sides = [
            (side, str(god))
            for side, god in (("천간", dw.stem_ten_god), ("지지", dw.branch_ten_god))
            if god
        ]
        for item in stage["items"]:
            if only is not None and item["id"] not in only:
                continue
            groups = {item["group"], *item.get("extraGroups", [])}
            hit = [f"{side} {god}" for side, god in sides if _GROUP_OF.get(god) in groups]
            if not hit:
                continue
            unless = item.get("unlessGroup")
            if unless and any(_GROUP_OF.get(god) == unless for _side, god in sides):
                continue
            lo = first_age if item.get("ageFrom") is None else int(item["ageFrom"])
            ov_lo, ov_hi = max(a0, lo), min(a1, int(item["ageTo"]))
            if ov_hi - ov_lo + 1 < min_overlap:
                continue
            hits.setdefault(item["id"], []).append(
                f"대운 {dw.ganji}({s}–{e}, {a0}–{a1}세 · {'·'.join(hit)} · 겹치는 나이 "
                f"{ov_lo}–{ov_hi}세)"
            )
    lines: list[str] = []
    for item in stage["items"]:
        found = hits.get(item["id"])
        if not found:
            continue
        text = str(item["text"])
        if item.get("textAbsent") and _group_absent(result, item["group"]):
            text = f"{text} {item['textAbsent']}"
        lines.append(f"- {item['label']} — {' / '.join(found)}: {text}")
    if not lines:
        return []
    return [str(stage["header"]), *lines]


def year_stem_shift_line(day_master: str, year: int, *, scope: str = CHAT_YEAR_SCOPE) -> str:
    """세운 천간이 넘어가는 해 한 문장 — 문장이 있는 쌍일 때만, 아니면 빈 문자열.

    세운 천간이 양간인 해는 새 오행의 첫 해(앞 군에서 넘어온 해), 음간인 해는 둘째 해(다음 해에
    넘어간다). 군은 일간 기준 십성군이며 연도는 입춘 기준 세운 연도다.

    Args:
        day_master: 일간 글자('甲' 등). 비었거나 잘못된 글자면 빈 문자열.
        year: 세운 연도(서기, 입춘 기준).
        scope: 그 해를 가리키는 말('이 해'·'올해').
    """
    if not period_v2_config.LUCK_PHASE_ENABLED or not day_master:
        return ""
    try:
        dm = Stem(day_master)
    except ValueError:
        return ""
    stems = list(Stem)
    idx = (year - 4) % len(stems)

    def group(i: int) -> str:
        return element_group(dm, STEM_ELEMENT[stems[i % len(stems)]])

    shift = _texts()["yearStemShift"]
    pairs = {(p["from"], p["to"]): p for p in shift["pairs"]}
    cur = group(idx)
    if idx % 2 == 0:  # 양간 해 — 새 오행의 첫 해
        prev = group(idx - 1)
        pair = pairs.get((prev, cur))
        if pair is None:
            return ""
        return str(shift["enter"]).format(this=scope, prev=prev, cur=cur, body=pair["enter"])
    nxt = group(idx + 1)
    pair = pairs.get((cur, nxt))
    if pair is None:
        return ""
    return str(shift["ahead"]).format(next_year=year + 1, cur=cur, next=nxt, body=pair["ahead"])


#: 공부할 나이의 대운 항목 — 시험·공부 질문에 싣는 묶음.
STUDY_STAGE_IDS: frozenset[str] = frozenset({"study", "study_outside"})

__all__ = ["STUDY_STAGE_IDS", "daewoon_life_stage_lines", "year_stem_shift_line"]
