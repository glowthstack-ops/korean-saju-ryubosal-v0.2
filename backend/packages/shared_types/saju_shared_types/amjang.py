"""암장 십성(암재·암관·암인·암식·암비) 표시 모델 — 만세력 화면 노출용(2026-12-29).

암장 십성군 = 원국 천간(일간 제외)과 지지 본기에 없고 지장간 중기·여기에만 있는 십성군이다. 판정은
`saju_engines.amjang_ten_god` 가 하고, 이 모델은 결과를 화면에 넘기는 그릇이다. 길흉 미확정
서술이며 점수에 관여하지 않는다.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class AmjangHost(BaseModel):
    """숨은 글자를 품은 지지 하나."""

    pillar: Literal["year", "month", "day", "hour"]
    branch: str
    stage: Literal["middle", "residual"]


class AmjangTenGod(BaseModel):
    """암장 글자 하나 — 이름·자리·뜻.

    Attributes:
        group: 십성군(재성·관성·인성·식상·비겁).
        name: 암장 이름(암재·암관·암인·암식·암비).
        hanja: 한자 이름.
        stem: 숨은 글자(한자).
        ten_god: 그 글자의 십성.
        hosts: 그 글자를 품은 지지 목록.
        text: 뜻 문장(가능성형).
        partner_text: 배우자 줄(남성 암재·여성 암관의 주의형) — 해당 없으면 None.
    """

    group: str
    name: str
    hanja: str
    stem: str
    ten_god: str
    hosts: list[AmjangHost] = Field(default_factory=list)
    text: str
    partner_text: str | None = None


__all__ = ["AmjangHost", "AmjangTenGod"]
