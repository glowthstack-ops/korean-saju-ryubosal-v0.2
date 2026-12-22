"""두 사람 교차 작용표 결과 타입 — 두 명식의 네 기둥을 서로 엇갈려 본 작용(2026-12-22).

엔진(`saju_engines.pair_cross`)이 두 원국의 천간·지지를 자리별로 맞대어 합·충·극·육합·원진·귀문·
형·파를 계산해 채운다. LLM 은 이 사실을 서술만 한다(CLAUDE.md 1조 — 계산 금지).

서술 전용이다. 궁합의 보완·마찰 수와 끌림 등급(`CompatibilityReport`)을 바꾸지 않는다.
대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §16.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

from .palace_scope import PalaceKey

#: 두 사람 가운데 한쪽 — a = 본인(기준 명식), b = 상대.
PairSide = Literal["a", "b"]


class CrossKind(StrEnum):
    """교차 작용의 종류(전체 규격) — 해(害)·자형·방합은 싣지 않는다."""

    STEM_HAP = "stem_hap"            # 천간합
    STEM_CLASH = "stem_clash"        # 천간충
    STEM_CTRL = "stem_ctrl"          # 천간극(합·충이 아닌 오행의 극 — 방향 있음)
    BRANCH_SIX = "branch_six"        # 지지 육합
    BRANCH_CLASH = "branch_clash"    # 지지충
    BRANCH_WONJIN = "branch_wonjin"  # 원진
    BRANCH_GWIMUN = "branch_gwimun"  # 귀문
    BRANCH_PUNISH = "branch_punish"  # 형(삼형 가운데 두 글자·子卯)
    BRANCH_BREAK = "branch_break"    # 파


class CrossRelation(BaseModel):
    """두 사람의 글자 한 쌍에 성립한 작용 1건.

    Attributes:
        kind: 작용 종류.
        a_pos: 본인 쪽 글자의 자리.
        b_pos: 상대 쪽 글자의 자리.
        a_glyph: 본인 쪽 글자.
        b_glyph: 상대 쪽 글자.
        same_position: 두 글자가 같은 자리(연주↔연주 …)인가.
        controller: 극하는 쪽(천간극 전용, 그 밖은 None).
        overlap: 육합 쌍에 함께 걸린 파·형인가 — 육합의 겹침으로만 적고 따로 세지 않는다.
    """

    kind: CrossKind
    a_pos: PalaceKey
    b_pos: PalaceKey
    a_glyph: str
    b_glyph: str
    same_position: bool
    controller: PairSide | None = None
    overlap: bool = False


class TrineCompletion(BaseModel):
    """두 사람의 지지를 모아 삼합 세 글자가 갖춰진 경우 1건.

    Attributes:
        name: 삼합 이름(세 글자 — 예: '申子辰').
        element: 삼합이 이루는 오행(한자).
        center: 가운데 글자(왕지).
        mode: 'joint' = 어느 쪽도 혼자서는 못 이루고 둘이 모여 갖춰짐 /
            'one_side' = 한쪽이 혼자 이미 갖췄고 다른 쪽이 그 삼합의 글자를 가짐.
        a_glyphs: 본인이 가진 그 삼합의 글자(중복 제거, 삼합 순서).
        b_glyphs: 상대가 가진 그 삼합의 글자.
        center_holders: 가운데 글자를 가진 쪽.
        felt_more: 체감이 큰 쪽 — joint 는 가운데 글자가 없던 쪽, one_side 는 혼자 못 이룬 쪽.
            두 사람 모두 가운데 글자를 가졌으면 None.
        whole_side: 혼자서 이미 갖춘 쪽(one_side 전용).
    """

    name: str
    element: str
    center: str
    mode: Literal["joint", "one_side"]
    a_glyphs: list[str]
    b_glyphs: list[str]
    center_holders: list[PairSide]
    felt_more: PairSide | None = None
    whole_side: PairSide | None = None


class TriplePunishment(BaseModel):
    """두 사람의 지지를 모아 삼형 세 글자가 갖춰진 경우 1건(어느 쪽도 혼자서는 못 갖춤)."""

    name: str
    a_glyphs: list[str]
    b_glyphs: list[str]


class NobleCross(BaseModel):
    """천을귀인 교차 1방향 — owner 의 일간 기준 귀인 글자를 다른 쪽이 지지에 가짐.

    Attributes:
        owner: 귀인을 받는 쪽(그 사람의 일간이 기준).
        day_stem: owner 의 일간.
        holder_positions: 다른 쪽이 그 글자를 가진 자리.
        holder_glyphs: 그 자리의 글자(holder_positions 와 같은 순서).
    """

    owner: PairSide
    day_stem: str
    holder_positions: list[PalaceKey]
    holder_glyphs: list[str]


class PairCrossTable(BaseModel):
    """두 사람 교차 작용표 — 엔진 계산값.

    Attributes:
        a_label: 본인 호칭.
        b_label: 상대 호칭.
        positions: 두 사람 모두 글자가 있는 자리(시주 미상이면 시주가 빠진다).
        same: 같은 자리끼리의 작용.
        other: 다른 자리끼리의 작용.
        trines: 두 사람을 모아 갖춰진 삼합.
        triple_punishments: 두 사람을 모아 갖춰진 삼형.
        nobles: 천을귀인 교차(방향별).
        core_same_count: 같은 자리에서 맞물린 글자 쌍의 수(0~8) — 천간합·천간충·육합·지지충·
            원진·귀문·형이 하나라도 걸린 자리(연·월·일·시 × 천간/지지)를 센다(극·파·겹침 제외).
            한 글자 쌍에 원진·귀문이 함께 걸려도 한 곳이다.
        full_pillars: 두 사람 모두 네 기둥이 있는가(건수 줄은 이때만 싣는다).
    """

    a_label: str = "본인"
    b_label: str = "상대"
    positions: list[PalaceKey] = Field(default_factory=list)
    same: list[CrossRelation] = Field(default_factory=list)
    other: list[CrossRelation] = Field(default_factory=list)
    trines: list[TrineCompletion] = Field(default_factory=list)
    triple_punishments: list[TriplePunishment] = Field(default_factory=list)
    nobles: list[NobleCross] = Field(default_factory=list)
    core_same_count: int = 0
    full_pillars: bool = False


__all__ = [
    "CrossKind",
    "CrossRelation",
    "NobleCross",
    "PairCrossTable",
    "PairSide",
    "TriplePunishment",
    "TrineCompletion",
]
