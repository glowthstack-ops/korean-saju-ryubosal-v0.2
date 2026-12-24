"""일주 × 운 관계의 발현(docs/17 §53, 2층 — 2026-12-24).

데굴님 지적: "오행별로 십성의 역할이 다를 것이라는 이론과, 그렇다면 이에 따른 합충형파해의 발현
형태도 달라질 것이다 라는 전제". 종전 오늘의 운세는 일지와 운 지지의 관계를 **관계 종류 하나로만**
골라 같은 문장을 썼다("올해는 내 자리가 흔들리는 해예요" — 충이면 60일주 어디에나 같은 문장).
같은 충이라도 내 자리(일지)가 어떤 십성군이고 들어오는 운 지지가 어떤 십성군인지, 두 오행이 어떤
쌍인지에 따라 벌어지는 일이 다르다(土 일간의 子午충 = 재성 자리가 인성을 식혀 밀어냄 / 金 일간의
子午충 = 식상 자리가 관성에 찬물). 이 모듈은 그 칸을 고른다.

칸의 열쇠
- 지지 관계(충·육합·형·파·해·같은 글자): 관계 종류 × (내 자리 오행, 운 지지 오행) × 일간 오행.
  십성군은 일간 오행과 두 오행에서 정해지므로 열쇠에 따로 두지 않는다(사전의 군 표기는 검산용).
- 삼합·반합: 국의 오행 × 일간 오행 — 두 글자가 손잡아 **어느 군으로 힘이 모이는가**가 문장을 가른다.
- 천간합·천간충: 일간 × 운 천간 — 합은 양간=정재·음간=정관, 충은 甲乙丙丁=편관에게 받는 충·
  庚辛壬癸=편재를 치는 충(戊己는 충이 없다).

판정 순서는 충 > 육합 > 삼합·반합 > 형 > 파 > 해 > 같은 글자다. 앞의 넷과 같은 글자는
`simple_reading.year_ilju_kind`(§31-3) 그대로이고, 파·해는 2026-12-24 데굴님 "파, 해도 이제는
포함하는게 낫겠어"로 넣었다(§24-3 의 '형·파·해 제외'는 관계 종류 한 문장으로 겁만 주던 때의 방침 —
이제 칸마다 벌어지는 일과 조언을 따로 적는다).

원칙
- 서술 전용 — 점수·판정·사건 선별에 관여하지 않는다. 오늘의 운세 패널 전용(채팅·리포트는
  `ten_god_element.relation_pair_phrase` 가 원국 관계 줄에 구절을 붙인다).
- 문장은 좋고 나쁨을 가르지 않는다. head 는 '무슨 일이 벌어지는가', tail 은 조언 한 문장.
- 층 플래그(`period_v2_config.TEN_GOD_ELEMENT_LAYER_ENABLED`)가 꺼져 있으면 모든 줄이 None —
  패널은 종전 문장 그대로다.
"""

from __future__ import annotations

from functools import lru_cache
from typing import NamedTuple

from saju_shared_types.constants import (
    BRANCH_BREAKS,
    BRANCH_ELEMENT,
    BRANCH_HARMS,
    STEM_CLASHES,
    STEM_COMBINATIONS,
    STEM_ELEMENT,
    THREE_HARMONY,
)
from saju_shared_types.enums import Branch, Stem

from .ten_god_element import _load

#: 지지 관계 종류 — 판정 우선순위 순. 'none' 은 칸이 없다.
BRANCH_KINDS: tuple[str, ...] = ("chung", "yukhap", "samhap", "hyeong", "pa", "hae", "same")
#: 사전 문장의 `{when}`·`{unit}` 자리 — 지평별 낱말.
_WHEN: dict[str, str] = {"year": "올해는", "month": "이번 달은"}
_UNIT: dict[str, str] = {"year": "해예요", "month": "달이에요"}
_FILE = "ilju_luck_relation.json"


class RelationCell(NamedTuple):
    """관계 한 칸 — 관계 종류와 문장 두 개(치환 전)."""

    kind: str
    head: str
    tail: str


def _element(value: object) -> str:
    """오행 enum·문자열을 한자 한 글자로."""
    return str(getattr(value, "value", value))


@lru_cache(maxsize=1)
def _branch_cells() -> dict[tuple[str, str, str, str], tuple[str, str]]:
    """(관계 종류, 내 자리 오행, 운 지지 오행, 일간 오행) → (head, tail)."""
    return {
        (it["kind"], it["seat"], it["luck"], it["day"]): (it["head"], it["tail"])
        for it in _load(_FILE)["branch"]
    }


@lru_cache(maxsize=1)
def _samhap_cells() -> dict[tuple[str, str], tuple[str, str]]:
    """(국 오행, 일간 오행) → (head, tail)."""
    return {(it["frame"], it["day"]): (it["head"], it["tail"]) for it in _load(_FILE)["samhap"]}


@lru_cache(maxsize=1)
def _stem_cells() -> dict[tuple[str, str], RelationCell]:
    """(일간, 운 천간) → 천간합('hap')·천간충('chung') 칸."""
    return {
        (it["day"], it["stem"]): RelationCell(it["kind"], it["head"], it["tail"])
        for it in _load(_FILE)["stem"]
    }


def relation_kind(ilju_branch: Branch, luck_branch: Branch) -> str:
    """일지와 운 지지의 관계 — 충 > 육합 > 삼합·반합 > 형 > 파 > 해 > 같은 글자 > 'none'.

    충·육합·삼합·형·같은 글자는 `simple_reading.year_ilju_kind`(§31-3) 그대로다. 파·해는 그 뒤에
    본다 — 같은 지지 쌍이 앞 관계에 이미 걸리면(巳申 = 육합이자 파·형, 寅巳 = 형이자 해 등) 앞
    관계 한 가지만 말한다.
    """
    from .simple_reading import year_ilju_kind  # 지연 import — 순환 회피

    kind = year_ilju_kind(ilju_branch, luck_branch)
    if kind in ("chung", "yukhap", "samhap", "hyeong"):
        return kind
    pair = frozenset({ilju_branch, luck_branch})
    if pair in BRANCH_BREAKS:
        return "pa"
    if pair in BRANCH_HARMS:
        return "hae"
    return kind


def samhap_frame(ilju_branch: Branch, luck_branch: Branch) -> str | None:
    """두 지지가 함께 드는 삼합국의 오행 — 같은 국의 두 글자가 아니면 None."""
    pair = {ilju_branch, luck_branch}
    if len(pair) != 2:
        return None
    for members, element, _root in THREE_HARMONY:
        if pair <= members:
            return _element(element)
    return None


def relation_cell(
    day_master: Stem, ilju_branch: Branch, luck_branch: Branch,
) -> RelationCell | None:
    """그 일주에게 운 지지가 만드는 관계 칸 — 관계가 없거나 사전에 칸이 없으면 None."""
    kind = relation_kind(ilju_branch, luck_branch)
    if kind == "none":
        return None
    day = _element(STEM_ELEMENT[day_master])
    if kind == "samhap":
        frame = samhap_frame(ilju_branch, luck_branch)
        texts = _samhap_cells().get((frame, day)) if frame else None
    else:
        seat, luck = _element(BRANCH_ELEMENT[ilju_branch]), _element(BRANCH_ELEMENT[luck_branch])
        texts = _branch_cells().get((kind, seat, luck, day))
    return RelationCell(kind, *texts) if texts else None


def stem_relation_cell(day_master: Stem, luck_stem: Stem) -> RelationCell | None:
    """일간과 운 천간의 합·충 칸 — 합도 충도 아니면 None."""
    pair = frozenset({day_master, luck_stem})
    if len(pair) != 2 or not (pair in STEM_COMBINATIONS or pair in STEM_CLASHES):
        return None
    return _stem_cells().get((day_master.value, luck_stem.value))


def render(cell: RelationCell, horizon: str, *, with_tail: bool) -> str:
    """칸을 화면 문장으로 — horizon 은 'year' | 'month'. with_tail 이면 조언 문장을 잇는다."""
    head = cell.head.format(when=_WHEN[horizon], unit=_UNIT[horizon])
    return f"{head} {cell.tail}" if with_tail else head


def _enabled() -> bool:
    """층 플래그 — 십성 × 오행 풀이 층과 같은 플래그로 끈다."""
    from . import period_v2_config  # 지연 import — 설정 모듈은 이 경로에서만

    return bool(period_v2_config.TEN_GOD_ELEMENT_LAYER_ENABLED)


def relation_line(
    day_master: Stem, ilju_branch: Branch, luck_branch: Branch, horizon: str,
    *, with_tail: bool,
) -> str | None:
    """일주 줄 — 그 일주에게 운 지지가 만드는 관계의 발현 문장. 관계가 없거나 층이 꺼져 있으면 None.

    Args:
        day_master: 일간.
        ilju_branch: 일지(내 자리).
        luck_branch: 운 지지(세운 또는 월운).
        horizon: 'year' | 'month' — 문장 머리("올해는"/"이번 달은")와 맺음을 고른다.
        with_tail: 조언 문장까지 실을지. 요약 칸과 이번 달 패널은 head 만 싣는다(§40 분량).
    """
    if not _enabled():
        return None
    cell = relation_cell(day_master, ilju_branch, luck_branch)
    return render(cell, horizon, with_tail=with_tail) if cell else None


def stem_relation_line(day_master: Stem, luck_stem: Stem, horizon: str) -> str | None:
    """천간 줄 — 일간이 운 천간과 합하거나 충하는 기간의 두 문장. 해당 없거나 층이 꺼지면 None."""
    if not _enabled():
        return None
    cell = stem_relation_cell(day_master, luck_stem)
    return render(cell, horizon, with_tail=True) if cell else None
