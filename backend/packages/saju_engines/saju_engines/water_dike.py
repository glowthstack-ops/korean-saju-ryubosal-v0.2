"""제방(制方) 층 — 넘치는 물(水)을 막는 흙은 글자마다 둑 구실이 다르다(2026-12-25).

배경(데굴님 제공 정리, doc/WORKLOG.md 2026-12-25): 제방은 지나치게 왕성한 水를 土로 막아 흐름을
다스리고 균형을 잡는 일이다. 종전에는 '제방'이 무토제수(戊 천간 + 水 과다) 한 곳에만 있었고,
토수지소("흙이 물을 가둔다")와 두 글자 관계 줄의 "土가 水를 누르는 관계(가둔다)"는 그 흙이 어느
글자인지 가리지 않았다(丑↔子 에도 '가둔다').

| 글자 | 구실 | 등급 |
|---|---|---|
| 戊(천간) | 큰 산·둑 — 범람을 막고 흐름을 다스린다 | strong |
| 戌 | 불기운을 품은 마르고 단단한 흙 — 견고한 둑 | strong |
| 未 | 木의 남은 기운과 丁火를 품은 여름 흙 — 다스리기는 하나 강한 제방은 아니다 | partial |
| 辰·丑 | 물을 품은 흙 — 제방이 어렵다. 불기운을 고르게 하고 물을 보탠다 | none |

이 모듈은 두 가지를 만든다.

1. `dike_block` — 원국의 水 세력이 클 때 원국 흙 글자마다 둑 구실 한 줄. 구조 패턴 블록이 실리는
   자리(채팅 말미·리포트 섹션)에 같이 싣는다.
2. `pair_verb` — 두 글자 관계 줄의 '土가 水를 누르는 관계' 구절에 쓸 그 흙 글자의 구실 한 낱말
   (`ten_god_element.relation_pair_phrase` 가 쓴다).

원칙:
- '水 세력이 크다'는 기존 구조 패턴의 기준을 그대로 쓴다 — 오행 과다 판정(`excessive_elements`)
  또는 표면 세력 30% 이상(`structure_patterns._THICK_VIS`). 새 임계는 없다.
- 구조 패턴(무토제수·토수지소·수다토류)의 성립 조건과 용신 판정은 바꾸지 않는다.
  표본 2,000명식: 水 세력이 큰 명식 19.4%, 블록이 실리는 명식 14.3%(둑 戊·戌 8.6% · 未뿐 2.2% ·
  辰·丑뿐 3.5%), 그중 세 구조가 하나도 서지 않는 명식 5.7%(戌 만 있는 水 과다 등).
- 己 는 제공 정리에 없어 등급을 두지 않는다 — 줄을 싣지 않고, 없다고 선언하지도 않는다.
- 戊 는 천간에서만 본다(일간 포함 — 무토제수 판정과 같은 범위). 戌·未·辰·丑 은 지지에서 본다.
- 시주를 모르면 블록을 내지 않는다 — 세력 판정이 미확정이다(미상≠없음).
- 서술 전용이다 — 점수·순위·시기·성립 판정에 개입하지 않는다. 둑의 유무는 길흉이 아니다.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from saju_shared_types.manse_result import ManseV2Result

from . import period_v2_config

_DICT_PATH = (
    Path(__file__).resolve().parents[3]
    / "dictionaries" / "interpretations" / "water_dike_text.json"
)

#: '두터움/왕' 표면 세력 하한(%) — `structure_patterns._THICK_VIS` 와 같은 값(토수지소·목토소통의
#: 기준). 순환 import 를 피하려고 값을 옮겨 적었고, 두 값이 같은지는 단위 테스트가 지킨다.
WATER_THICK_VIS = 30.0

_PILLAR_KO: dict[str, str] = {"year": "연", "month": "월", "day": "일", "hour": "시"}
_SUFFIX: dict[str, str] = {"stem": "간", "branch": "지"}


@dataclass(frozen=True)
class DikeGlyph:
    """원국의 흙 글자 하나와 그 둑 구실.

    Attributes:
        spot: 자리와 글자 — "월간 戊"·"일지 戌".
        glyph: 글자.
        grade: 'strong'(둑이 된다)·'partial'(약한 흙둑)·'none'(물을 품어 제방이 어렵다).
        label: 그 글자의 물상("큰 산·둑").
        text: 사전 문구.
    """

    spot: str
    glyph: str
    grade: str
    label: str
    text: str

    @property
    def line(self) -> str:
        """프롬프트 한 줄 — "- 월간 戊(큰 산·둑): …"."""
        return f"- {self.spot}({self.label}): {self.text}"


@lru_cache(maxsize=1)
def _dictionary() -> dict:
    """제방 사전(프로세스 캐시)."""
    data: dict = json.loads(_DICT_PATH.read_text(encoding="utf-8"))
    return data


@lru_cache(maxsize=1)
def _items_by_glyph() -> dict[str, dict]:
    """흙 글자 → 사전 항목."""
    return {str(it["glyph"]): it for it in _dictionary()["items"]}


def pair_verb(glyph: str) -> str | None:
    """두 글자 관계 줄에서 그 흙 글자가 水 글자에 하는 일 한 낱말 — 등급이 없는 글자면 None.

    제방 층 플래그(`WATER_DIKE_LAYER_ENABLED`)가 꺼져 있으면 항상 None(종전 구절 그대로).

    Args:
        glyph: 흙 글자(천간 또는 지지). 戊·戌·未·辰·丑 만 값이 있다.
    """
    if not period_v2_config.WATER_DIKE_LAYER_ENABLED:
        return None
    item = _items_by_glyph().get(glyph)
    return str(item["pairVerb"]) if item is not None else None


def water_strength_label(result: ManseV2Result) -> str | None:
    """원국의 水 세력이 큰가 — 크면 표기("水 34%·과다 판정"), 아니면 None.

    기준은 구조 패턴과 같다: 오행 과다 판정에 水가 있거나 표면 세력이 30% 이상.
    세력 분석이 없는 명식(시주 미상 등)은 None.
    """
    force = result.force_analysis
    if force is None:
        return None
    fe = force.five_elements
    share = float(fe.visible_percent.get("水", 0.0))
    excessive = "水" in set(fe.excessive_elements)
    if not excessive and share < WATER_THICK_VIS:
        return None
    return f"水 {share:.0f}%" + ("·과다 판정" if excessive else "")


def dike_glyphs(result: ManseV2Result) -> list[DikeGlyph]:
    """원국의 흙 글자 가운데 둑 구실 등급이 있는 글자 — 천간 戊(연 → 시) 다음 지지(연 → 시) 순.

    水 세력과 무관하게 글자만 본다(블록에 실을지는 `dike_block` 이 정한다).
    """
    pillars = result.pillars
    if pillars is None:
        return []
    by_glyph = _items_by_glyph()
    out: list[DikeGlyph] = []
    for position in ("stem", "branch"):
        for name in ("year", "month", "day", "hour"):
            pillar = getattr(pillars, name)
            if pillar is None:
                continue
            glyph = str(pillar.stem if position == "stem" else pillar.branch)
            item = by_glyph.get(glyph)
            if item is None or item["position"] != position:
                continue
            out.append(DikeGlyph(
                spot=f"{_PILLAR_KO[name]}{_SUFFIX[position]} {glyph}", glyph=glyph,
                grade=str(item["grade"]), label=str(item["label"]), text=str(item["text"]),
            ))
    return out


def dike_block(result: ManseV2Result) -> list[str]:
    """제방 블록 — 水 세력이 크고 등급이 있는 흙 글자가 원국에 있을 때만. 아니면 빈 목록.

    시주를 모르는 명식은 세력 판정이 미확정이라 블록을 내지 않는다(미상≠없음).

    Returns:
        머리말(水 세력 표기) + 글자별 줄 + 사용 규칙.
    """
    if not period_v2_config.WATER_DIKE_LAYER_ENABLED:
        return []
    if result.pillars is None or result.pillars.hour is None:
        return []  # 시주 미상 — 세력 판정이 미확정이라 '水 세력이 크다'를 말하지 않는다
    water = water_strength_label(result)
    if water is None:
        return []
    glyphs = dike_glyphs(result)
    if not glyphs:
        return []
    data = _dictionary()
    header = str(data["header"]).replace("{water}", water)
    return [header, *(g.line for g in glyphs), str(data["rule"])]


__all__ = [
    "WATER_THICK_VIS", "DikeGlyph", "dike_block", "dike_glyphs", "pair_verb",
    "water_strength_label",
]
