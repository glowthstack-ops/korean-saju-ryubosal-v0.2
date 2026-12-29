"""글자 물상(일간 × 상대 글자, 십간론) 표시 모델 — 만세력 화면 노출용(2026-12-29).

글자 물상 = 일간이 원국의 다른 글자(연·월·시 천간, 지지의 본기 — 창고 지지 辰·戌·丑·未 제외)와
만나 이루는 그림의 이름이다(기토탁임·독산고목 등 100칸). 판정은 `saju_engines.stem_pair_image` 가
하고, 이 모델은 결과를 화면에 넘기는 그릇이다. 이름과 그림은 두 글자가 만난 모양일 뿐 길흉 판정이
아니며 점수에 관여하지 않는다.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class StemPairSpot(BaseModel):
    """상대 글자가 놓인 원국 자리 하나.

    Attributes:
        pillar: 기둥.
        kind: 'stem' = 그 기둥의 천간, 'main' = 그 기둥 지지의 본기.
        branch: `kind='main'` 일 때 본기를 품은 지지(한자). 천간이면 None.
    """

    pillar: Literal["year", "month", "day", "hour"]
    kind: Literal["stem", "main"]
    branch: str | None = None


class StemPairImage(BaseModel):
    """글자 물상 한 칸 — 이름·자리·그림 뜻.

    Attributes:
        name: 이름(한글 네 글자).
        hanja: 한자 이름.
        day_stem: 일간(한자).
        other: 상대 글자(한자).
        ten_god: 상대 글자의 십성(일간 기준).
        spots: 상대 글자가 놓인 자리 목록(천간 → 지지 본기, 기둥 순).
        text: 그림 뜻 문장.
        note: 덧붙이는 한 줄(이름이 다른 판정과 헷갈릴 때) — 없으면 None.
        exposed: 천간 자리가 하나라도 있는 칸인가(거짓 = 지지 본기로만 선 칸).
        tier_label: 드러남·숨음 표기("천간에 드러남"·"지지에 숨음") — 화면에 그대로 싣는다.
    """

    name: str
    hanja: str
    day_stem: str
    other: str
    ten_god: str
    spots: list[StemPairSpot] = Field(default_factory=list)
    text: str
    note: str | None = None
    exposed: bool = True
    tier_label: str = ""


__all__ = ["StemPairImage", "StemPairSpot"]
