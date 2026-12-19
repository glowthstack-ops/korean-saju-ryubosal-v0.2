"""부동산 매매 결 층 — 인성 운을 바탕으로 그 안에 드는 운의 십성으로 매매의 결을 말한다(2026-12-19).

배경(데굴님 제공 부동산 매매운 영상 대조, doc/v2_2/EXTERNAL_TEXT_GAP_REAL_ESTATE_DEAL_VIDEO.md):
강의는 매매운의 중심을 인성(문서·도장)에 두고 ① 인성 대운 안에서 세운이 어떤 십성으로 드는지
② 인성 대운이 아니어도 인성 세운이면 월운이 어떤 십성으로 드는지 ③ 운 지지가 원국 월지·일지·
연지·시지와 합·충·형으로 만나는지로 본다. 또 "매매운은 명의자의 사주로 본다", "대운은 끌림이지
결과가 아니다"를 앞에 둔다. 데굴님 결정: "그래 제안대로 진행할께".

- 판정은 전부 기존 엔진 값이다.
  · 운 한 기둥의 십성: 천간 + 지지 본기(`ten_god`·`main_hidden_stem`)
  · 그 해가 드는 대운: 대운 표에서 그 해 7월 1일이 드는 대운(교운 해는 뒤 대운 쪽으로 기운다)
  · 그 해의 월운 12달: `monthly_luck_for_year`(절기월, 라벨은 절기가 드는 양력 달)
  · 세운 지지 × 원국 지지의 육합·충·형: 공유 상수(`SIX_COMBINATIONS`·`BRANCH_CLASHES`·
    `PUNISHMENT_*`). 삼합·방합·반합은 세지 않는다(둘이 만나는 것만으로 서지 않는다).
  · 원국 다자: `love_type.group_visible_counts`(천간 + 지지 본기, 일간 제외) 3글자 이상
  · 인성·비겁 오행의 역할: `event_scoring.favorability_map`(출생시간 미상으로 미확정이면 빈 표)
- 바탕(인성 대운·인성 세운)이 없는 해는 싣지 않는다. 바탕이 하나도 없으면 블록이 없다.
- 개고·입고는 이 층에서 다루지 않는다 — 창고 층(doc/v2_2/STORAGE_GATES.md)이 현행 정의로 맡는다.
- 문구는 `interpretations/real_estate_deal_lens.json` 에서 고르기만 한다.
- 서술 전용이다 — 점수·순위·시기·사건 후보 선별에 개입하지 않는다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from saju_manse_analysis.luck.luck_cycles import luck_role_sets, monthly_luck_for_year

from saju_manse_core.calendar.sexagenary_cycle import year_ganzi
from saju_manse_core.calendar.solar_terms import get_table
from saju_shared_types.constants import (
    BRANCH_CLASHES,
    GENERATES,
    PUNISHMENT_MUTUAL,
    PUNISHMENT_TRIPLES,
    SELF_PUNISHMENT,
    SIX_COMBINATIONS,
    STEM_ELEMENT,
    main_hidden_stem,
    ten_god,
)
from saju_shared_types.enums import Branch, Element, Stem
from saju_shared_types.manse_result import ManseV2Result

from . import period_v2_config
from .event_scoring import favorability_map
from .exam_caution_lens import with_particle
from .love_type import LOVE_TYPE_COUNT_THRESHOLD, group_visible_counts

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"

#: 세운 줄 상한 — 넘으면 블록을 내지 않는다(평생·십여 년 창에 해마다 줄을 싣지 않는다).
MAX_YEARS = 10
#: 월운 줄을 싣는 질문 해 수 상한 — 질문이 한두 해일 때만 달 단위까지 싣는다.
MONTH_DETAIL_MAX_YEARS = 2

REAL_ESTATE_DEAL_HEADER = (
    "[부동산 매매 결 — 인성 운을 바탕으로 본 그 해·그 달(엔진 판정 · 서술 전용)] "
    "인성(문서·도장) 운을 바탕으로 두고, 그 안에 드는 운의 십성과 세운 지지가 원국 지지와 만나는 "
    "모양으로 매매의 결을 본다."
)
REAL_ESTATE_DEAL_RULE = (
    "(위 줄은 매매가 어떤 결로 풀리기 쉬운지를 말하는 줄이다 — 계약이 된다·안 된다를 정하는 줄이 "
    "아니다. 표기된 해·달·글자만 쓰고, 십성 이름은 '문서 쪽 운'·'현금이 생기는 쪽'처럼 일상어로 "
    "풀어 말할 것. 줄이 실리지 않은 해·달을 두고 '매매운이 없다'·'팔리지 않는다'고 말하지 말 것"
    "(인성 운 바탕이 있는 해만 실었다). 원국 자리와 만나는 줄은 매매가 어떤 일과 맞물리기 쉬운지를 "
    "말하는 맥락이다 — 그 해 매매의 성사 근거로 쓰지 말 것. 주의 줄(상관·비겁·형·재성 충)이 있는 "
    "해·달은 그 주의를 분명히 말하되 '하지 말라'로 단정하지 말고 무엇을 더 챙길지로 말할 것. "
    "시기의 중심은 사건 후보 표의 신호이고, 이 블록은 그 시기의 매매가 어떤 모양인지를 보탠다.)"
)

#: 거래 방향 표기(`IntentJson.real_estate_deal`).
_SIDE_KO: dict[str, str] = {
    "sell": "파는 쪽(매도·양도)",
    "buy": "사는 쪽(매수·장만)",
    "both": "사고파는 일 모두(방향을 정해 말하지 않음)",
}
_SIDE_FOCUS: dict[str, str] = {
    "sell": "답의 주어는 '파는 일'이다 — 사는 일 이야기로 답을 채우지 말 것.",
    "buy": "답의 주어는 '사는 일'이다 — 파는 일 이야기로 답을 채우지 말 것.",
    "both": "파는 일과 사는 일을 나눠서, 어느 때가 어느 쪽에 더 가까운지로 말할 것.",
}
#: 명의자를 다른 사람으로 말한 표현 — '남편 명의 집'·'명의는 아내'.
_OWNER_WORDS = (
    r"남편|아내|와이프|집사람|배우자|신랑|부모님|부모|아버지|어머니|아빠|엄마|시부모님?|시어머니"
    r"|시아버지|장인|장모|자녀|아들|딸|형|누나|언니|오빠|동생|회사|법인"
)
_OWNER_RE = re.compile(
    rf"(?P<a>{_OWNER_WORDS})\s*(?:의\s*)?(?:단독\s*)?명의"
    rf"|명의(?:자)?\s*(?:는|가)\s*(?P<b>{_OWNER_WORDS})"
)

_GROUP_OF: dict[str, str] = {
    "비견": "비겁", "겁재": "비겁", "식신": "식상", "상관": "식상",
    "편재": "재성", "정재": "재성", "편관": "관성", "정관": "관성",
    "편인": "인성", "정인": "인성",
}
#: 십성 → 문구 id(비겁은 용·희신 여부로 따로 고른다).
_UNIT_ID_OF: dict[str, str] = {
    "편인": "unit_seal", "정인": "unit_seal", "편재": "unit_wealth", "정재": "unit_wealth",
    "식신": "unit_food", "상관": "unit_hurt", "편관": "unit_officer", "정관": "unit_officer",
}
#: 문구 줄을 싣는 순서(사전 순서와 같다).
_UNIT_ORDER: tuple[str, ...] = (
    "unit_seal", "unit_wealth", "unit_food", "unit_hurt", "unit_officer",
    "unit_peer_ok", "unit_peer_hold",
)
_PALACE_ID: dict[str, str] = {
    "month": "palace_month", "day": "palace_day", "year": "palace_year", "hour": "palace_hour",
}
_PALACE_KO: dict[str, str] = {"year": "연지", "month": "월지", "day": "일지", "hour": "시지"}
#: 형 주의 줄을 내는 원국 자리.
_HYEONG_PALACES: frozenset[str] = frozenset({"month", "day"})
_FAVORABLE_ROLES = ("용신", "희신")
_UNFAVORABLE_ROLES = ("기신", "구신")


@dataclass(frozen=True)
class DealUnit:
    """바탕 안에 드는 운 한 기둥(세운 또는 월운)의 판정."""

    label: str
    ganji: str
    stem_god: str
    branch_god: str
    #: 성립한 문구 id(지지 쪽 먼저 — 섞이면 지지에 비중).
    unit_ids: tuple[str, ...]


@dataclass(frozen=True)
class DealYear:
    """세운 한 해의 판정 — 바탕·그 해 결·원국 자리와의 만남·달."""

    year: int
    ganji: str
    daewoon: str
    #: 인성 대운 안의 해인가 / 인성 세운인가.
    daewoon_seal: bool
    sewoon_seal: bool
    unit: DealUnit
    #: 원국 자리와의 만남('월지 午와 충' 꼴)과 그 사전 id.
    relations: tuple[str, ...]
    relation_ids: tuple[str, ...]
    #: 인성 세운일 때 그 해의 월운(달 단위까지 싣는 질문에서만).
    months: tuple[DealUnit, ...]


@lru_cache(maxsize=4)
def _dict(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, Any]:
    """사전 원본(캐시)."""
    path = dictionaries_dir / "interpretations" / "real_estate_deal_lens.json"
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def owner_mention(question: str) -> str | None:
    """질문이 명의자로 말한 다른 사람('남편 명의 집' → '남편'). 없으면 None."""
    m = _OWNER_RE.search(question or "")
    if m is None:
        return None
    return m.group("a") or m.group("b")


def branch_meet_kind(luck: Branch, natal: Branch) -> str | None:
    """세운 지지 × 원국 지지 한 쌍의 만남 — '충'·'형'·'합'(없으면 None).

    충 → 형(삼형의 두 글자·상형·같은 글자 자형) → 육합 순으로 하나만 낸다. 육합과 형이 함께 서는
    쌍(巳申)은 형으로 낸다(강의가 형을 따로 주의로 꼽았다).
    """
    pair = frozenset({luck, natal})
    if pair in BRANCH_CLASHES:
        return "충"
    if luck is natal:
        return "형" if luck in SELF_PUNISHMENT else None
    if pair in PUNISHMENT_MUTUAL or any(pair <= triple for triple in PUNISHMENT_TRIPLES):
        return "형"
    if pair in SIX_COMBINATIONS:
        return "합"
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


def _group_role(result: ManseV2Result, group: str) -> str | None:
    """십성군(인성·비겁) 오행의 용희기구한 역할 — 미확정·미산출이면 None."""
    if result.pillars is None:
        return None
    try:
        dm_el = STEM_ELEMENT[Stem(result.pillars.day_master)]
    except ValueError:
        return None
    element: Element | None
    if group == "비겁":
        element = dm_el
    elif group == "인성":
        element = next((src for src, dst in GENERATES.items() if dst is dm_el), None)
    else:
        return None
    if element is None:
        return None
    return favorability_map(result).get(str(element.value))


def _judge_unit(
    dm: Stem, label: str, ganji: str, peer_role: str | None,
) -> DealUnit | None:
    """운 한 기둥의 십성과 문구 id(간지가 온전하지 않으면 None)."""
    if len(ganji) < 2:
        return None
    try:
        stem, branch = Stem(ganji[0]), Branch(ganji[1])
    except ValueError:
        return None
    stem_god = str(ten_god(dm, stem))
    branch_god = str(ten_god(dm, main_hidden_stem(branch)))
    ids: list[str] = []
    for god in (branch_god, stem_god):  # 지지 먼저 — 섞이면 지지에 비중
        if _GROUP_OF.get(god) == "비겁":
            if peer_role is None:
                continue  # 역할 미확정 — 권함·권하지 않음을 가르지 않는다
            unit_id = "unit_peer_ok" if peer_role in _FAVORABLE_ROLES else "unit_peer_hold"
        else:
            unit_id = _UNIT_ID_OF.get(god, "")
        if unit_id and unit_id not in ids:
            ids.append(unit_id)
    return DealUnit(label, ganji[:2], stem_god, branch_god, tuple(ids))


def _is_seal(dm: Stem, ganji: str) -> bool:
    """운 기둥의 천간 또는 지지 본기가 인성인가."""
    if len(ganji) < 2:
        return False
    try:
        gods = (
            str(ten_god(dm, Stem(ganji[0]))),
            str(ten_god(dm, main_hidden_stem(Branch(ganji[1])))),
        )
    except ValueError:
        return False
    return any(_GROUP_OF.get(g) == "인성" for g in gods)


def _daewoon_of(result: ManseV2Result, year: int) -> str:
    """그 해 7월 1일이 드는 대운 간지(없으면 빈 문자열)."""
    if result.luck_cycles is None:
        return ""
    mid = date(year, 7, 1)
    for dw in result.luck_cycles.daewoon_table:
        if dw.approx_start_date <= mid <= dw.approx_end_date:
            return str(dw.ganji)
    return ""


def _months_of(
    result: ManseV2Result, dm: Stem, year: int, peer_role: str | None,
) -> tuple[DealUnit, ...]:
    """그 해(절기년)의 월운 12달 판정 — 용신 분석이 없으면 빈 목록."""
    pillars, yongsin = result.pillars, result.yongsin_analysis
    if pillars is None or yongsin is None:
        return ()
    useful, unfavorable = luck_role_sets(yongsin)
    tz = result.time_correction.timezone if result.time_correction else "Asia/Seoul"
    out: list[DealUnit] = []
    for p in monthly_luck_for_year(pillars, dm, useful, unfavorable, year, get_table(), tz):
        unit = _judge_unit(dm, str(p.label), str(p.ganji), peer_role)
        if unit is not None:
            out.append(unit)
    return tuple(out)


def deal_years(
    result: ManseV2Result, years: Sequence[int], *, month_labels: Sequence[str] = (),
) -> list[DealYear]:
    """질문 해마다 매매 결 판정(시점 순) — 바탕(인성 대운·인성 세운)이 없는 해는 뺀다.

    Args:
        result: 본인 명식.
        years: 세운 해(절기년) 목록.
        month_labels: 질문이 달을 짚었으면 그 달 라벨('YYYY-MM') — 월운 줄을 이 달로 한정한다.
            비어 있으면 인성 세운 해의 12달을 모두 본다(해 수가 `MONTH_DETAIL_MAX_YEARS`
            이하일 때만).
    """
    if result.pillars is None:
        return []
    try:
        dm = Stem(result.pillars.day_master)
    except ValueError:
        return []
    uniq = sorted(set(years))
    peer_role = _group_role(result, "비겁")
    with_months = len(uniq) <= MONTH_DETAIL_MAX_YEARS
    wanted = set(month_labels)
    natal = _natal_branches(result)
    out: list[DealYear] = []
    for year in uniq:
        stem, branch = year_ganzi(year)
        ganji = f"{stem.value}{branch.value}"
        daewoon = _daewoon_of(result, year)
        dw_seal = _is_seal(dm, daewoon)
        sw_seal = _is_seal(dm, ganji)
        if not (dw_seal or sw_seal):
            continue
        unit = _judge_unit(dm, str(year), ganji, peer_role)
        if unit is None:
            continue
        relations: list[str] = []
        relation_ids: list[str] = []
        clash = False
        for pos, nb in natal:
            kind = branch_meet_kind(branch, nb)
            if kind is None:
                continue
            relations.append(f"{_PALACE_KO[pos]} {with_particle(nb.value)} {kind}")
            relation_ids.append(_PALACE_ID[pos])
            # 형 주의 줄은 강의가 형을 말한 자리(월지·일지)에서만 낸다 — 네 자리 모두에서 내면 바탕
            # 있는 해의 34%에 선다(무작위 명식 400개 × 12해).
            if kind == "형" and pos in _HYEONG_PALACES and "palace_hyeong" not in relation_ids:
                relation_ids.append("palace_hyeong")
            clash = clash or kind == "충"
        if clash:
            group = _GROUP_OF.get(unit.branch_god)
            if group == "재성":
                relation_ids.append("wealth_clash")
            elif group == "인성":
                relation_ids.append("seal_clash")
        months: tuple[DealUnit, ...] = ()
        if sw_seal and with_months:
            months = tuple(
                m for m in _months_of(result, dm, year, peer_role)
                if not wanted or m.label in wanted
            )
        out.append(DealYear(
            year, ganji, daewoon, dw_seal, sw_seal, unit,
            tuple(relations), tuple(relation_ids), months,
        ))
    return out


def real_estate_deal_directive(side: str | None, question: str) -> str | None:
    """부동산 거래 질문의 답 형태 지시문 — 거래 방향·명의자 안내·읽는 법(플래그 OFF·비거래면 None).

    Args:
        side: `IntentJson.real_estate_deal`('sell'·'buy'·'both'). None 이면 거래 질문이 아니다.
        question: 사용자 질문(명의자 표현 감지용).
    """
    if not period_v2_config.REAL_ESTATE_DEAL_LENS_ENABLED or side not in _SIDE_KO:
        return None
    data = _dict()
    parts = [
        f"[부동산 거래 질문 — 답 형태] 질문이 말한 거래: {_SIDE_KO[side]}. {_SIDE_FOCUS[side]}",
        "이 질문의 사건은 부동산 계약이다 — 이직·승진·창업 같은 직업 사건을 매매 판단의 근거나 "
        "답의 본론으로 삼지 말 것(다른 영역 신호로 실렸으면 한 문장으로만 짚는다).",
        str(data["ownerNote"]),
    ]
    owner = owner_mention(question)
    if owner:
        parts.append(
            f"질문이 '{owner} 명의'라고 말했다 — 지금 풀이하는 명식이 {owner} 본인의 것이 아니면, "
            f"이 풀이는 명의자가 아닌 사람의 운이라 참고로 보라는 점과 {owner}의 사주로 보면 더 "
            "정확하다는 점을 첫 문단에서 한 문장으로 말할 것."
        )
    else:
        parts.append(
            "이 풀이는 명식 주인이 계약하는 사람(명의자)이라고 보고 푼 것임을 답 안에서 한 번 "
            "짧게 밝힐 것."
        )
    parts.append(str(data["readingNote"]))
    return " ".join(parts)


def _unit_fact(prefix: str, unit: DealUnit) -> str:
    """운 한 기둥의 사실 표기('세운 2027 丁未: 천간 丁 = 식신 / 지지 未 = 편재')."""
    return (
        f"{prefix} {unit.label} {unit.ganji}: 천간 {unit.ganji[0]} = {unit.stem_god} / "
        f"지지 {unit.ganji[1]} = {unit.branch_god}"
    )


def real_estate_deal_block(
    result: ManseV2Result, years: Sequence[int], *, month_labels: Sequence[str] = (),
) -> list[str]:
    """부동산 매매 결 블록(채팅 말미) — 실을 줄이 없으면 빈 목록.

    Args:
        result: 본인 명식.
        years: 질문 기간의 세운 해(절기년).
        month_labels: 질문이 달을 짚었으면 그 달 라벨.

    Returns:
        머리말 + 해마다 사실 줄(대운·세운·원국 자리와의 만남·월운) + 문구 줄(사전 순, 같은 문구의
        해·달을 묶음) + 사용 규칙. 플래그 OFF, 해가 `MAX_YEARS` 를 넘거나 바탕이 있는 해가 없으면
        빈 목록.
    """
    if not period_v2_config.REAL_ESTATE_DEAL_LENS_ENABLED:
        return []
    uniq = sorted(set(years))
    if not uniq or len(uniq) > MAX_YEARS:
        return []
    hit = deal_years(result, uniq, month_labels=month_labels)
    if not hit:
        return []
    data = _dict()
    items = {it["id"]: it for it in data["items"]}
    fact_lines: list[str] = []
    when: dict[str, list[str]] = {}

    def _mark(item_id: str, label: str) -> None:
        bucket = when.setdefault(item_id, [])
        if label not in bucket:
            bucket.append(label)

    mixed = False
    for y in hit:
        base = [
            name
            for name, on in (("인성 대운", y.daewoon_seal), ("인성 세운", y.sewoon_seal))
            if on
        ]
        tail = f" · 원국 {' · '.join(y.relations)}" if y.relations else ""
        dw = f"대운 {y.daewoon} · " if y.daewoon else ""
        fact_lines.append(f"{dw}{_unit_fact('세운', y.unit)} — 바탕: {' + '.join(base)}{tail}")
        label = str(y.year)
        if y.daewoon_seal:
            _mark("base_daewoon_seal", label)
            for unit_id in y.unit.unit_ids:
                _mark(unit_id, label)
            mixed = mixed or len(y.unit.unit_ids) > 1
        if y.sewoon_seal:
            _mark("base_sewoon_seal", label)
        for rel_id in y.relation_ids:
            _mark(rel_id, label)
        if y.months:
            fact_lines.append(
                f"  {y.year}년 월운(천간/지지 십성): " + " · ".join(
                    f"{m.label} {m.ganji}({m.stem_god}/{m.branch_god})" for m in y.months
                )
            )
            for m in y.months:
                for unit_id in m.unit_ids:
                    _mark(unit_id, m.label)
                mixed = mixed or len(m.unit_ids) > 1
    text_lines: list[str] = []
    order = (
        "base_daewoon_seal", "base_sewoon_seal", *_UNIT_ORDER,
        "palace_month", "palace_day", "palace_year", "palace_hour", "palace_hyeong",
        "wealth_clash", "seal_clash",
    )
    for item_id in order:
        labels = when.get(item_id)
        item = items.get(item_id)
        if not labels or item is None:
            continue
        text_lines.append(f"- [{'·'.join(labels)}] {item['text']}")
    # 원국 쪽 줄 — 해와 무관하게 명식에 붙는다.
    counts = group_visible_counts(result)
    natal_ids: list[str] = []
    if counts.get("인성", 0) >= LOVE_TYPE_COUNT_THRESHOLD:
        natal_ids.append("seal_excess")
    seal_role = _group_role(result, "인성")
    if seal_role in _FAVORABLE_ROLES:
        natal_ids.append("seal_role_good")
    elif seal_role in _UNFAVORABLE_ROLES:
        natal_ids.append("seal_role_bad")
    if counts.get("비겁", 0) >= LOVE_TYPE_COUNT_THRESHOLD and (
        when.get("unit_peer_ok") or when.get("unit_peer_hold")
    ):
        natal_ids.append("peer_excess")
    for item_id in natal_ids:
        item = items.get(item_id)
        if item is not None:
            text_lines.append(f"- [원국] {item['text']}")
    if mixed:
        text_lines.append(f"- {data['mixedNote']}")
    return [REAL_ESTATE_DEAL_HEADER, *fact_lines, *text_lines, REAL_ESTATE_DEAL_RULE]


__all__ = [
    "MAX_YEARS", "MONTH_DETAIL_MAX_YEARS", "REAL_ESTATE_DEAL_HEADER", "REAL_ESTATE_DEAL_RULE",
    "DealUnit", "DealYear", "branch_meet_kind", "deal_years", "owner_mention",
    "real_estate_deal_block", "real_estate_deal_directive",
]
