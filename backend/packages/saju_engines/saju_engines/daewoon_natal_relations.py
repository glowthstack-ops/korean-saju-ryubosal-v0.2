"""대운이 원국과 이루는 충·형 — 그 대운 10년의 배경 블록(2026-12-29).

데굴님이 전한 운 풀이 위계 의견(대운은 10년 동안 원국 글자처럼 함께 놓여 합·충·형을 이루고, 세운·
월운은 그 판 위의 글자를 건드려 사건을 일으킨다)을 엔진과 대조하다 확인한 빈 곳을 메운다
(doc/v2_2/EXTERNAL_TEXT_GAP_LUCK_LAYER_ROLES_20261229.md §4 — "그래, 보완 2건 제안대로 진행해").

채팅·리포트의 기간 블록은 연·월·일 층의 계산 결과만 모으고, 각 층의 결과는 그 층 글자가 낀 관계만
담는다. 그래서 **대운 글자가 원국 글자와만 이루는 충·형·삼형 완성**은 계산돼 있어도 프롬프트에
실리지 않았다(합은 운 합 의미화 경로로 실린다). 실측: 壬子 戊申 戊戌 丁巳 · 甲寅 대운 — 寅申충과
寅巳申 삼형 완성이 "내년 운세"·"내년 3월 운세"·"요즘 내 대운" 프롬프트 어디에도 없었다.

이 모듈은 새 판정을 만들지 않는다. 사전계산 빌더와 같은 탐지기(`InteractionDetector`, 사전
`relations.json`)에 원국 네 기둥 + 대운 한 기둥을 넣어 나온 관계 가운데 대운 글자가 낀 충·형만
골라 층 표기와 함께 싣는다. 서술 전용 — 점수·사건 선별·분야별 상태·계층 요약 판정에 관여하지 않는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.precompute import (
    InteractionHit,
    InteractionKind,
    InteractionSource,
)

from .interactions import InteractionDetector, PoolEntry
from .layer_labels import natal_label

_RELATIONS_PATH = Path(__file__).resolve().parents[3] / "dictionaries" / "relations.json"

#: 싣는 관계 종류 — 충(천간·지지)과 형(삼형·상형·자형). 합은 운 합 의미화 경로가, 파·해·원진은
#: 기간 층의 근거 부록이 맡는다(이 블록의 범위는 승인된 '충·형·삼형 완성'이다).
_KINDS: frozenset[InteractionKind] = frozenset({
    InteractionKind.STEM_CLASH, InteractionKind.BRANCH_CLASH,
    InteractionKind.BRANCH_PUNISH, InteractionKind.SELF_PUNISH,
})
_NATAL_POSITION: dict[InteractionSource, str] = {
    InteractionSource.NATAL_YEAR: "year", InteractionSource.NATAL_MONTH: "month",
    InteractionSource.NATAL_DAY: "day", InteractionSource.NATAL_HOUR: "hour",
}
_TEXTURE_MAX_CHARS = 160
# 사용 규칙 ⑤(2026-12-31, doc/v2_2/EXTERNAL_TEXT_GAP_STUDY_NOTES_79_83_20261231.md §4·§5) — 충과
# 형의 기본 결. 滴天髓 地支論 "支神只以沖為重，刑與害兮動不動"(충은 반드시 움직이고 형·해는
# 움직이기도 아니기도 한다)과 현대 통변(충 = 변화가 빠름, 형 = 오래 끎)이 같은 방향이다. 쌍별 결
# 문장이 빠르기를 따로 적은 쌍(子午 "결판은 비교적 빠르고", 巳亥 "질질 끌리기 쉽다")은 그 문장이
# 앞선다. 합은 자료가 갈려 넣지 않는다.

DAEWOON_NATAL_RELATION_HEADER = (
    "[대운이 원국과 이루는 충·형 — 그 대운 10년의 배경(엔진 판정, 서술 전용)]"
)
_INTRO = (
    " 대운의 글자는 그 10년 동안 원국 글자처럼 함께 놓인다. 아래는 대운 글자가 원국 글자와 맺는 "
    "충·형이다."
)
DAEWOON_NATAL_RELATION_RULE = (
    "사용 규칙: ①이 관계는 어느 한 해의 사건이 아니라 그 대운 내내 깔리는 배경이다 — 그 해·그 달에 "
    "새로 생긴 일처럼 말하지 말 것. ②배경이 일로 드러나기 쉬운 때는 세운·월운이 같은 글자를 다시 "
    "건드리는 시기다. 드러나는 때와 사건의 종류는 세운·월운 줄과 사건 후보가 정한다. ③이 줄만으로 "
    "길흉이나 사건을 정하지 말 것 — 좋고 나쁨은 용신·기신 역할이 정한다. ④여기 없는 충·형을 "
    "대운에서 지어내지 말 것. ⑤충은 부딪쳐 움직이는 관계라 변화가 빨리 드러나는 편이고, 형은 마찰·"
    "조정이 되풀이되며 오래 끄는 편이다 — 줄의 '결'에 빠르기가 적혀 있으면 그 문장을 따를 것."
)


@dataclass(frozen=True)
class DaewoonNatalRelation:
    """대운 글자가 원국 글자와 이루는 충·형 한 건.

    Attributes:
        relation_id: 관계 사전 키('rel_寅申沖').
        name: 표시 이름('寅申충'·'寅巳申 삼형 완성'·'寅巳 형(삼형의 두 글자)'·'辰辰 자형').
        who: 참여 글자의 층 표기('원국 월지 申 + 대운 寅').
        rank: 정렬 순번(삼형 완성 → 지지충 → 천간충 → 형 → 자형).
    """

    relation_id: str
    name: str
    who: str
    rank: int

    @property
    def line(self) -> str:
        """블록 한 줄(결 문구 제외)."""
        return f"- {self.name} [{self.who}]"


@lru_cache(maxsize=1)
def _detector() -> InteractionDetector:
    return InteractionDetector(_RELATIONS_PATH)


def _chars(hit: InteractionHit) -> list[str]:
    """참여 글자(중복 제거, 탐지 순서 유지)."""
    return list(dict.fromkeys(p.ganji for p in hit.participants))


def _name_and_rank(hit: InteractionHit, natal_branches: Sequence[str]) -> tuple[str, int]:
    """표시 이름과 정렬 순번 — 글자 순서는 관계 사전 키의 순서를 따른다('rel_寅申沖' → '寅申충')."""
    key = hit.relation_id.removeprefix("rel_")
    if hit.kind is InteractionKind.STEM_CLASH:
        return f"{key.removesuffix('沖')}충", 2
    if hit.kind is InteractionKind.BRANCH_CLASH:
        return f"{key.removesuffix('沖')}충", 1
    if hit.kind is InteractionKind.SELF_PUNISH:
        return f"{key.removesuffix('自刑')} 자형", 5
    if key.endswith("三刑"):
        members = key.removesuffix("三刑")
        if hit.partial:
            found = set(_chars(hit))
            return f"{''.join(ch for ch in members if ch in found)} 형(삼형의 두 글자)", 4
        already = all(ch in natal_branches for ch in members)
        return (f"{members} 삼형" if already else f"{members} 삼형 완성"), 0
    return f"{key.removesuffix('刑')}형", 3


def _who(hit: InteractionHit, daewoon_ganji: str) -> str:
    """참여 글자의 층 표기 — 원국 글자를 앞에, 대운 글자를 뒤에('원국 월지 申 + 대운 寅').

    삼형이 세 글자로 선 경우가 아니면, 대운 글자와 같은 글자인 원국 자리는 뺀다 — 그 자리는 대운
    글자와 관계를 이루는 상대가 아니라 같은 글자다(자형은 같은 글자끼리의 관계라 그대로 둔다).
    """
    luck_chars = {p.ganji for p in hit.participants if p.source is InteractionSource.DAEWOON}
    keep_same = hit.kind is InteractionKind.SELF_PUNISH or (
        hit.kind is InteractionKind.BRANCH_PUNISH and "三刑" in hit.relation_id and not hit.partial
    )
    natal: list[str] = []
    for p in hit.participants:
        pos = _NATAL_POSITION.get(p.source)
        if pos is None or (p.ganji in luck_chars and not keep_same):
            continue
        natal.append(f"{natal_label(pos, p.ganji)} {p.ganji}")
    luck = [f"대운 {ch}" for ch in daewoon_ganji if ch in luck_chars]
    return " + ".join([*dict.fromkeys(natal), *luck])


def daewoon_natal_relations(
    result: ManseV2Result, daewoon_ganji: str,
) -> list[DaewoonNatalRelation]:
    """대운 한 기둥이 원국과 이루는 충·형 목록.

    Args:
        result: 대상 명식(시주 미상이면 아는 세 기둥만 본다).
        daewoon_ganji: 대운 간지 두 글자.

    Returns:
        관계 목록(삼형 완성 → 지지충 → 천간충 → 형 → 자형). 기둥이 없거나 간지가 두 글자가 아니면
        빈 목록. 같은 관계가 원국 여러 자리와 서면 한 줄에 자리를 모은다('원국 월지 亥 + 원국 일지
        亥 + 대운 巳'). 같은 두 글자가 충으로 실리면 그 두 글자의 '삼형의 두 글자' 줄은 싣지
        않는다(寅申·丑未).
    """
    pillars = result.pillars
    if pillars is None or len(daewoon_ganji) != 2:
        return []
    pool = [
        PoolEntry(InteractionSource.NATAL_YEAR, pillars.year.stem, pillars.year.branch),
        PoolEntry(InteractionSource.NATAL_MONTH, pillars.month.stem, pillars.month.branch),
        PoolEntry(InteractionSource.NATAL_DAY, pillars.day.stem, pillars.day.branch),
    ]
    if pillars.hour is not None:
        pool.append(PoolEntry(InteractionSource.NATAL_HOUR, pillars.hour.stem, pillars.hour.branch))
    natal_branches = [str(e.branch) for e in pool if e.branch]
    pool.append(PoolEntry(InteractionSource.DAEWOON, daewoon_ganji[0], daewoon_ganji[1]))
    hits = [
        h for h in _detector().detect(pool)
        if h.kind in _KINDS and any(p.source is InteractionSource.DAEWOON for p in h.participants)
    ]
    # 같은 관계가 원국 여러 자리와 따로 탐지되면(쌍 관계) 참여 글자를 한 건으로 모은다.
    merged: dict[str, InteractionHit] = {}
    for h in hits:
        prev = merged.get(h.relation_id)
        if prev is None:
            merged[h.relation_id] = h.model_copy(deep=True)
            continue
        seen = {(p.source, p.ganji) for p in prev.participants}
        prev.participants += [p for p in h.participants if (p.source, p.ganji) not in seen]
    clash_pairs = {
        frozenset(_chars(h)) for h in merged.values() if h.kind is InteractionKind.BRANCH_CLASH
    }
    out: list[DaewoonNatalRelation] = []
    for h in merged.values():
        if (
            h.kind is InteractionKind.BRANCH_PUNISH and h.partial
            and frozenset(_chars(h)) in clash_pairs
        ):
            continue
        name, rank = _name_and_rank(h, natal_branches)
        out.append(DaewoonNatalRelation(
            relation_id=h.relation_id, name=name, who=_who(h, daewoon_ganji), rank=rank,
        ))
    out.sort(key=lambda r: r.rank)
    return out


def _texture(relation_id: str) -> str:
    """쌍별 결 — 관계 문구 사전의 운 문장 첫 문장(기간 층의 '결:' 병기와 같은 출처).

    없으면 빈 문자열.
    """
    from .chart_interpretation import (  # 지역 import — 순환 의존 회피
        _first_sentence,
        _relation_text_by_id,
    )

    item = _relation_text_by_id().get(relation_id)
    if not item or not item.get("fromLuck"):
        return ""
    return f" · 결: {_first_sentence(item['fromLuck'], _TEXTURE_MAX_CHARS)}"


def daewoon_natal_relation_lines(
    result: ManseV2Result,
    *,
    daewoon_by_year: dict[int, str],
    labels: Sequence[str],
) -> list[str]:
    """기간 라벨이 걸친 대운마다 '대운이 원국과 이루는 충·형' 줄을 싣는 블록.

    Args:
        result: 대상 명식.
        daewoon_by_year: 연도 → 관할 대운 간지(`pattern_transit.daewoon_ganji_by_year`).
        labels: 기간 라벨('YYYY'·'YYYY-MM'). 절기월 1월은 앞 해에 속한다.

    Returns:
        머리말 + 대운별 줄 + 사용 규칙. 실을 관계가 하나도 없으면 빈 목록(없다는 선언을 싣지
        않는다).
    """
    years: set[int] = set()
    for lb in labels:
        if len(lb) == 4 and lb.isdigit():
            years.add(int(lb))
        elif len(lb) == 7 and lb[:4].isdigit():
            years.add(int(lb[:4]) - (1 if lb[5:7] == "01" else 0))
    seen: list[str] = []
    body: list[str] = []
    for y in sorted(years):
        dw = daewoon_by_year.get(y)
        if not dw or dw in seen:
            continue
        seen.append(dw)
        relations = daewoon_natal_relations(result, dw)
        if not relations:
            continue
        body.append(f"대운 {dw}:")
        body += [r.line + _texture(r.relation_id) for r in relations]
    if not body:
        return []
    return [DAEWOON_NATAL_RELATION_HEADER + _INTRO, *body, DAEWOON_NATAL_RELATION_RULE]


__all__ = [
    "DAEWOON_NATAL_RELATION_HEADER", "DAEWOON_NATAL_RELATION_RULE", "DaewoonNatalRelation",
    "daewoon_natal_relation_lines", "daewoon_natal_relations",
]
