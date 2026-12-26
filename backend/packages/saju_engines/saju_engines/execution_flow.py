"""실행 흐름 층 — 일을 시작하고 이어 가고 맺는 속도에 닿는 구조(2026-12-26).

배경(데굴님 제공 강의 원고 대조, doc/v2_2/EXTERNAL_TEXT_GAP_EXECUTION_LECTURE.md): '게으르다'는 한
낱말이 아니라 시작이 늦음 / 하다가 늘어짐 / 마무리가 약함 / 결과가 늦게 나옴으로 나뉘고, 그 까닭은
타고난 구조일 수도 지금 운일 수도 있다. 종전에는 이 둘을 가르는 판정이 없어 게으름·실행력을 물은
질문이 범위 좁힘 안내로 끝나거나, 일주 그림자 문장만으로 답이 만들어졌다.

- 편인이 힘을 쥔 구조: 월지 본기 십성이 편인, 또는 연·월·시 천간에 편인이 있고 편인 세력 20% 이상
  (표본 2,000명식의 16.9%).
- 식신이 도움 되는 글자를 묶은 구조: 원국 천간합(일간이 낀 합 제외)의 한쪽이 식신이고 다른 쪽이
  용신·희신(1.8%).
- 지금 운: 질문 해(없으면 올해와 내년)의 세운과 그 해가 드는 대운의 운 품질이 **함께** 기신운
  (16.8% — 데굴님 결정 2026-12-26 "대운과 세운이 함께 기신운일 때만 싣도록 좁혀줘". 대운이나
  세운 한쪽만 기신운이어도 싣던 첫 조건은 63.9%라 '지금 운이 배경'이라는 말이 가벼웠다).

원칙:
- 일지 편인만으로는 서지 않는다(원문: 일지 편인이어도 사주 전체에서 문제를 일으키지 않으면 해당
  없음). '왕성' 임계 20%는 십성 열 칸의 고른 몫(10%)의 두 배다 — 원문은 수치를 주지 않았다.
- 편인 칸은 인성 오행이 용신·희신이면 '받아들인 것이 쓸모로 이어지는' 문장, 기신·구신이면 '느려짐
  주의' 문장을 덧붙인다(데굴님 결정 3). 한신·역할 미확정이면 공통 문장만 싣는다.
- 식신 칸은 식신이 있다는 것만으로 서지 않는다 — 엔진이 용신·희신으로 판정한 천간을 묶을 때만
  선다(데굴님 결정 2). 용신 축은 그대로다(원문은 월지 재를 용신으로 두는 격국 기준).
- 운 줄은 대운과 세운이 함께 불리한 해에만 싣는다 — 한쪽만 불리한 해는 싣지 않고, 불리한 운이
  없다는 선언도 만들지 않는다. 불리한 해에는 그 해 월운
  가운데 용신운인 달을 함께 싣는다(원문: 세운이 나빠도 그 해를 덜어 주는 월운을 확인).
- 운 품질 코드는 교운 층과 같은 상수(`daewoon_turn.GOOD_CODES`·`BAD_CODES`)를 쓴다 — 새 임계·새
  판정은 없다.
- 서술 전용이다 — 점수·순위·시기·성립 판정에 개입하지 않는다.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from saju_manse_analysis.luck.luck_calendar import luck_month_label, sewoon_year_of
from saju_manse_analysis.luck.luck_cycles import luck_role_sets, monthly_luck_for_year

from saju_manse_core.calendar.solar_terms import get_table
from saju_shared_types.enums import Stem
from saju_shared_types.luck import LuckPillar
from saju_shared_types.manse_result import ManseV2Result

from .daewoon_turn import BAD_CODES, GOOD_CODES
from .event_scoring import favorability_map

_DICT_PATH = (
    Path(__file__).resolve().parents[3]
    / "dictionaries" / "interpretations" / "execution_flow_text.json"
)

#: 천간에 드러난 편인을 '왕성'으로 보는 편인 세력(effective_percent) 하한(%).
OWL_POWER_MIN_PERCENT = 20.0
#: 운 줄에 싣는 세운 해 수 상한 — 질문 창이 길면 앞에서부터 이만큼만 본다.
LUCK_MAX_YEARS = 3

_PILLAR_KO: dict[str, str] = {"year": "연", "month": "월", "day": "일", "hour": "시"}
_USEFUL_ROLES = frozenset({"용신", "희신"})
_BURDEN_ROLES = frozenset({"기신", "구신"})


@dataclass(frozen=True)
class ExecutionFact:
    """원국에서 성립한 실행 흐름 1칸.

    Attributes:
        key: 'owl_power'(편인 권세) 또는 'food_binds_helper'(식신이 용·희신 천간을 묶음).
        label: 줄 머리("편인이 힘을 쥔 구조").
        spots: 근거 글자 자리 — "월지 亥(편인)"·"연간 丙(식신) ↔ 월간 辛(정관·희신)" 꼴.
        role: 편인 칸의 인성 오행 역할(용신·희신·기신·구신·한신), 미확정·식신 칸은 None.
        text: 사전 문장(역할별 문장을 덧붙인 것).
        action: 챙길 것.
    """

    key: str
    label: str
    spots: tuple[str, ...]
    role: str | None
    text: str
    action: str

    @property
    def line(self) -> str:
        """프롬프트 한 줄 — "- 월지 亥(편인) — 편인이 힘을 쥔 구조: … 챙길 것: …"."""
        return f"- {' · '.join(self.spots)} — {self.label}: {self.text} 챙길 것: {self.action}"


@lru_cache(maxsize=1)
def _dictionary() -> dict:
    """실행 흐름 사전(프로세스 캐시)."""
    data: dict = json.loads(_DICT_PATH.read_text(encoding="utf-8"))
    return data


def _item(key: str) -> dict:
    """사전의 한 칸."""
    for item in _dictionary()["items"]:
        if item["key"] == key:
            found: dict = item
            return found
    raise KeyError(key)


def _owl_fact(result: ManseV2Result, fav: dict[str, str]) -> ExecutionFact | None:
    """편인 권세 — 월지 본기 편인, 또는 천간 편인이면서 편인 세력이 임계 이상."""
    pillars = result.pillars
    if pillars is None:
        return None
    spots: list[str] = []
    element: str | None = None
    month_owl = str(pillars.month.branch_main_ten_god) == "편인"
    if month_owl:
        spots.append(f"월지 {pillars.month.branch}(편인)")
        element = str(pillars.month.branch_element)
    stem_spots: list[str] = []
    for name in ("year", "month", "hour"):
        pillar = getattr(pillars, name)
        if pillar is not None and str(pillar.stem_ten_god) == "편인":
            stem_spots.append(f"{_PILLAR_KO[name]}간 {pillar.stem}(편인)")
            element = element or str(pillar.stem_element)
    force = result.force_analysis
    percent = float((force.ten_gods.effective_percent or {}).get("편인", 0.0)) if force else 0.0
    stem_power = bool(stem_spots) and percent >= OWL_POWER_MIN_PERCENT
    if not (month_owl or stem_power):
        return None
    spots += stem_spots  # 월지가 잡았으면 천간의 편인도 근거 자리로 함께 적는다
    if stem_power:
        spots.append(f"편인 세력 {percent:.0f}%")
    item = _item("owl_power")
    role = fav.get(element) if element else None
    text = str(item["text"])
    if role in _USEFUL_ROLES:
        text = f"{text} {item['useful']}"
    elif role in _BURDEN_ROLES:
        text = f"{text} {item['burden']}"
    return ExecutionFact(
        key="owl_power", label=str(item["label"]), spots=tuple(spots), role=role, text=text,
        action=str(item["action"]),
    )


def _food_fact(result: ManseV2Result, fav: dict[str, str]) -> ExecutionFact | None:
    """식신 천간이 용신·희신 천간을 합으로 묶음 — 일간이 낀 합은 보지 않는다."""
    pillars, structure = result.pillars, result.structure_analysis
    if pillars is None or structure is None or not fav:
        return None
    spots: list[str] = []
    for rel in structure.interactions:
        positions = [str(p) for p in rel.positions]
        if str(rel.relation_type) != "stem_combination" or "day" in positions:
            continue
        if len(positions) != 2 or any(getattr(pillars, p, None) is None for p in positions):
            continue
        first, second = (getattr(pillars, p) for p in positions)
        pairs = (
            (positions[0], first, positions[1], second),
            (positions[1], second, positions[0], first),
        )
        for food_pos, food, other_pos, other in pairs:
            role = fav.get(str(other.stem_element))
            if str(food.stem_ten_god) != "식신" or role not in _USEFUL_ROLES:
                continue
            spots.append(
                f"{_PILLAR_KO[food_pos]}간 {food.stem}(식신) ↔ {_PILLAR_KO[other_pos]}간 "
                f"{other.stem}({other.stem_ten_god}·{role}) {food.stem}{other.stem}합"
            )
    if not spots:
        return None
    item = _item("food_binds_helper")
    return ExecutionFact(
        key="food_binds_helper", label=str(item["label"]), spots=tuple(spots), role=None,
        text=str(item["text"]), action=str(item["action"]),
    )


def execution_facts(result: ManseV2Result) -> list[ExecutionFact]:
    """원국에서 성립한 실행 흐름 칸 — 사전 순서(편인 권세 → 식신). 성립한 칸이 없으면 빈 목록.

    Args:
        result: 대상 명식. 시주가 없으면 확인된 세 기둥의 글자만 본다. 출생시간 미상으로 용·희신이
            갈리면(`favorability_map` 이 빈 매핑) 식신 칸은 서지 않고 편인 칸은 공통 문장만 실린다.

    Returns:
        성립한 칸 목록.
    """
    fav = favorability_map(result)
    facts = (_owl_fact(result, fav), _food_fact(result, fav))
    return [f for f in facts if f is not None]


def _daewoon_on(result: ManseV2Result, day: date) -> tuple[str, str, str] | None:
    """그 날이 드는 대운의 (표기, 운 품질 라벨, 코드) — 없으면 None."""
    lc = result.luck_cycles
    if lc is None:
        return None
    for dw in lc.daewoon_table:
        if dw.approx_start_date <= day < dw.approx_end_date:
            y0, y1 = dw.approx_start_date.year, dw.approx_end_date.year - 1
            return f"대운 {dw.ganji}({y0}–{y1}년)", str(dw.luck_label), str(dw.luck_label_code)
    return None


def _year_pillars(result: ManseV2Result) -> dict[int, LuckPillar]:
    """세운 해 → 세운 기둥(대운의 세운 목록을 깔고 기본 창을 우선한다)."""
    lc = result.luck_cycles
    out: dict[int, LuckPillar] = {}
    if lc is None:
        return out
    for dw in lc.daewoon_table:
        for pillar in dw.sewoon:
            if str(pillar.label)[:4].isdigit():
                out.setdefault(int(str(pillar.label)[:4]), pillar)
    for pillar in lc.yearly_luck:
        if str(pillar.label)[:4].isdigit():
            out[int(str(pillar.label)[:4])] = pillar
    return out


def _good_months(result: ManseV2Result, year: int, from_label: str) -> list[str]:
    """그 해(절기년) 월운 가운데 용신운인 달 — "2027-04(월운 壬辰)" 꼴. 산출 불가면 빈 목록.

    from_label(오늘이 드는 절기월 라벨 'YYYY-MM')보다 앞선 달은 이미 지났으므로 싣지 않는다.
    """
    pillars, yongsin = result.pillars, result.yongsin_analysis
    if pillars is None or yongsin is None:
        return []
    useful, unfavorable = luck_role_sets(yongsin)
    tz = result.time_correction.timezone if result.time_correction else "Asia/Seoul"
    try:
        day_master = Stem(str(pillars.day.stem))
    except ValueError:
        return []
    months = monthly_luck_for_year(
        pillars, day_master, useful, unfavorable, year, get_table(), tz,
    )
    return [
        f"{p.label}(월운 {p.ganji})" for p in months
        if str(p.luck_label_code) in GOOD_CODES and str(p.label) >= from_label
    ]


def luck_lines(
    result: ManseV2Result,
    today: date,
    years: Sequence[int] | None = None,
    *,
    natal: bool = False,
) -> list[str]:
    """지금 운 줄 — 대상 해의 세운과 그 해가 드는 대운이 함께 기신운일 때만. 없으면 빈 목록.

    한 해가 드는 대운은 오늘이 드는 세운 해면 오늘 기준, 다른 해면 그 해 7월 1일 기준으로 본다
    (대운이 바뀌는 해는 더 오래 머무는 쪽).

    Args:
        result: 대운표가 있는 만세 결과.
        today: 기준일(기본 대상 해와 올해의 대운을 정한다).
        years: 대상 세운 해(질문 기간의 해). 없으면 오늘이 드는 세운 해와 그다음 해.
        natal: 원국 칸이 섰는가 — 참이면 '구조에 이 시기가 겹친다' 문장을, 거짓이면 '타고난
            성향보다 지금 운이 배경' 문장을 덧붙인다(원국 칸 줄과 어긋나지 않게).

    Returns:
        머리말 + 대운과 세운이 함께 불리하게 드는 때 + 문장 + (그 해마다) 용신운 달. 없으면 빈
        목록.
    """
    if result.luck_cycles is None:
        return []
    tz = result.time_correction.timezone if result.time_correction else "Asia/Seoul"
    month_label = luck_month_label(today, get_table(), tz)
    this_year = sewoon_year_of(month_label) or today.year
    targets = sorted(set(years))[:LUCK_MAX_YEARS] if years else [this_year, this_year + 1]
    by_year = _year_pillars(result)
    daewoon_cells: list[str] = []
    year_cells: list[str] = []
    bad_years: list[int] = []
    for year in targets:
        pillar = by_year.get(year)
        daewoon = _daewoon_on(result, today if year == this_year else date(year, 7, 1))
        if pillar is None or daewoon is None:
            continue
        if str(pillar.luck_label_code) not in BAD_CODES or daewoon[2] not in BAD_CODES:
            continue
        cell = f"{daewoon[0]} 〈{daewoon[1]}〉"
        if cell not in daewoon_cells:
            daewoon_cells.append(cell)
        year_cells.append(f"{year}년 세운 {pillar.ganji} 〈{pillar.luck_label}〉")
        bad_years.append(year)
    if not bad_years:
        return []
    cells = [*daewoon_cells, *year_cells]
    luck = _dictionary()["luck"]
    tail = luck["overlap"] if natal else luck["alone"]
    lines = [
        str(luck["header"]),
        "- 대운과 세운이 함께 불리하게 드는 때: " + " · ".join(cells),
        f"- {luck['burden']} {tail}",
    ]
    for year in bad_years:
        months = _good_months(result, year, month_label)
        if months:
            lines.append(f"- {year}년 {luck['months']}: " + " · ".join(months))
    return lines


def execution_block(
    result: ManseV2Result,
    *,
    asked: bool,
    today: date | None = None,
    years: Sequence[int] | None = None,
) -> list[str]:
    """실행 흐름 블록(채팅 말미·리포트 성향 섹션 공용) — 실을 줄이 없으면 빈 목록.

    Args:
        result: 대상 명식.
        asked: 게으름·실행력을 직접 물은 질문인가. 참이면 원국 칸이 없어도 '해당 없음' 줄을 싣고
            (일주 그림자 문장만으로 '게으른 사주'라고 합성하지 않게) 지금 운 줄을 붙인다. 거짓이면
            (일반 성향 질문·리포트 성향 섹션) 성립한 원국 칸만 싣는다.
        today: 기준일 — asked 일 때 지금 운 줄에 쓴다(없으면 운 줄 생략).
        years: 질문 기간의 세운 해(없으면 올해와 내년).

    Returns:
        머리말 + 칸별 줄(+ 지금 운) + 사용 규칙.
    """
    data = _dictionary()
    lines = [f.line for f in execution_facts(result)]
    natal = bool(lines)
    if not asked:
        return [str(data["header"]), *lines, str(data["rule"])] if lines else []
    if not lines:
        lines = [f"- {data['none']}"]
    luck = luck_lines(result, today, years, natal=natal) if today is not None else []
    return [str(data["header"]), *lines, *luck, str(data["rule"])]


__all__ = [
    "LUCK_MAX_YEARS", "OWL_POWER_MIN_PERCENT", "ExecutionFact", "execution_block",
    "execution_facts", "luck_lines",
]
