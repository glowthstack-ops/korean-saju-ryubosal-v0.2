"""방위 시점 보정 — 운에 이미 겹쳐 든 용·희신 오행의 방위를 뒤로 둔다(2026-12-10 데굴님 승인).

배경(데굴님): "용신 방향도 좋긴 한데 애초에 오행 자체가 과하거나 모자란 게 문제다. 용신 방향을
무조건 강요할 게 아니라 그 시점과 관련된 운(대운·세운·월운·일운)을 고려해서 방향을 제시해야 한다."
종전 방위 계산 세 곳(횡재 택일 방위·이사 8방위·오행 보완 방향 첨언)은 원국 역할만 보아 어느
시점에 물어도 같은 방향이 나왔다. 운 점수는 2026-11-08 부터 '용신 오행이 천간·지지에 몰린 운은
과함(용신 태과)'으로 고쳐 놓았는데, 방위는 같은 운에서도 그 오행 방위를 계속 권했다.

규칙(승인안):
1. 용·희신 오행이 살펴보는 운 층의 천간·지지에 겹쳐 들어와 있으면 그 오행 방위를 '이미 채워짐'
   으로 뒤에 두고, 운에서 그렇게 들어오지 않은 용·희신 방위를 앞에 둔다. 판정은 운 점수의 용신
   태과 규칙 그대로다(`luck_cycles.yongsin_overflow_element` — 새 명리 규칙을 만들지 않는다).
2. 겹쳐 든 층이 없으면 종전 순서 그대로다.
3. 기신·구신 방위는 운과 무관하게 종전대로 권하지 않는다(이 모듈은 건드리지 않는다).
4. 질문의 길이에 맞는 운 층만 본다 — 하루 행동(로또 구매)은 세운·월운·일운, 그때그때 움직임은
   세운·월운, 오래 두는 배치(이사·책상·침대)는 대운·세운. 네 층을 합산하지 않는다.
5. 답에 근거(어느 운의 어떤 글자)를 싣는다.

서술·순서 전용이다 — 사건 점수·택일 날짜 등급·간지·12신살 방위 판정은 바꾸지 않는다.
순수 함수: `(역할 맵, 운 층 간지) -> 보정 결과`.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import date

from saju_manse_analysis.luck.luck_cycles import yongsin_overflow_element
from saju_manse_analysis.yongsin.operational_role_config import (
    is_favorable_role,
    is_unfavorable_role,
)

from saju_manse_core.calendar.sexagenary_cycle import year_ganzi
from saju_shared_types.direction_luck import (
    DirectionLuckAdjust,
    DirectionLuckHit,
    DirectionLuckLayer,
    DirectionLuckLevel,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.precompute import LuckComposite

from .ipchun_boundary import month_ganji_of_day, sewoon_year_of_day

#: 층 이름(한글)과 그 층이 덮는 기간을 가리키는 말.
LEVEL_KO: dict[str, str] = {"daewoon": "대운", "year": "세운", "month": "월운", "day": "일운"}
LEVEL_SPAN_KO: dict[str, str] = {
    "daewoon": "이 대운 동안은", "year": "이 해에는", "month": "이 달에는", "day": "이 날에는",
}

#: 질문 길이별로 살펴보는 층(바깥 층 → 안쪽 층 순서). 승인안 4번 표 그대로다.
PLACEMENT_LEVELS: tuple[DirectionLuckLevel, ...] = ("daewoon", "year")  # 이사·책상·침대
MOMENT_LEVELS: tuple[DirectionLuckLevel, ...] = ("year", "month")  # 이번 달·올해의 움직임
DAY_ACTION_LEVELS: tuple[DirectionLuckLevel, ...] = ("year", "month", "day")  # 하루 행동

#: 방위 표기에 붙는 짧은 표지.
FILLED_LABEL = "이미 채워짐"
#: 읽을 때 받침이 있는 지지(축·인·진·신·술) — 간지 뒤 조사 '은/는'을 고르는 데 쓴다.
_BRANCH_WITH_FINAL = frozenset("丑寅辰申戌")


def role_sets(favorability: dict[str, str]) -> tuple[set[str], set[str]]:
    """역할 맵({오행: 역할}) → (유리 오행, 불리 오행) — 운 판정과 같은 묶음(용·희 / 기·구)."""
    useful = {el for el, role in favorability.items() if is_favorable_role(role)}
    unfavorable = {el for el, role in favorability.items() if is_unfavorable_role(role)}
    return useful, unfavorable


def direction_luck_adjust(
    favorability: dict[str, str],
    layers: Sequence[DirectionLuckLayer],
    day_master: str | None = None,
) -> DirectionLuckAdjust:
    """살펴본 운 층 가운데 용·희신 오행이 천간·지지에 겹쳐 든 층을 찾는다.

    Args:
        favorability: 용희기구한 {오행(한자): 역할}. 비어 있으면 겹쳐 든 층 없음.
        layers: 살펴볼 운 층(층 종류 + 간지). 읽지 못하는 간지는 건너뛴다.
        day_master: 일간(한자) — 태과 규칙의 십성군 적용 범위 판정에만 쓴다. None 이면 군 미상.
    """
    useful, unfavorable = role_sets(favorability)
    try:
        dm = Stem(day_master) if day_master else None
    except ValueError:
        dm = None
    hits: list[DirectionLuckHit] = []
    kept: list[DirectionLuckLayer] = []
    for layer in layers:
        if len(layer.ganji) != 2:
            continue
        try:
            stem, branch = Stem(layer.ganji[0]), Branch(layer.ganji[1])
        except ValueError:
            continue
        kept.append(layer)
        if not useful:
            continue
        element = yongsin_overflow_element(stem, branch, useful, unfavorable, dm)
        if element is None:
            continue
        hits.append(DirectionLuckHit(
            level=layer.level, ganji=layer.ganji, element=element,
            role=favorability.get(element, "용신"),
        ))
    return DirectionLuckAdjust(layers=kept, hits=hits)


def composite_layers(
    composite: LuckComposite, levels: Sequence[DirectionLuckLevel],
) -> list[DirectionLuckLayer]:
    """일운 합성 레코드 하나 → 그 날의 운 층(레코드 자신 = 일운, 상위 운은 `parent_context`).

    상위 운 간지는 사전계산이 그 날 기준으로 이미 확정해 실어 둔 값이다(절기월 반영).
    레코드에 없는 층은 건너뛴다.
    """
    parent = composite.parent_context
    by_level: dict[str, str | None] = {
        "daewoon": parent.daewoon,
        "year": parent.year,
        "month": parent.month,
        "day": f"{composite.ganji.stem}{composite.ganji.branch}",
    }
    return [
        DirectionLuckLayer(level=level, ganji=ganji)
        for level in levels
        if (ganji := by_level.get(level))
    ]


def current_luck_layers(
    result: ManseV2Result, today: date, levels: Sequence[DirectionLuckLevel],
) -> list[DirectionLuckLayer]:
    """기준일의 운 층 — 대운은 기준일이 드는 줄, 세운은 입춘 기준 연도, 월운은 절기월.

    날짜 창 없이 방향을 물은 턴(오행 보완 방향 첨언)이 쓴다. 구하지 못한 층은 건너뛴다.
    """
    found: dict[str, str] = {}
    if result.luck_cycles is not None:
        for item in result.luck_cycles.daewoon_table:
            if item.approx_start_date <= today < item.approx_end_date:
                found["daewoon"] = f"{item.stem}{item.branch}"
                break
    try:
        y_stem, y_branch = year_ganzi(sewoon_year_of_day(today))
        found["year"] = f"{y_stem.value}{y_branch.value}"
        m_stem, m_branch = month_ganji_of_day(today)
        found["month"] = f"{m_stem.value}{m_branch.value}"
    except (ValueError, KeyError):  # 달력 변환 실패 — 구한 층까지만 쓴다
        pass
    return [
        DirectionLuckLayer(level=level, ganji=found[level]) for level in levels if level in found
    ]


def filled_tag(adjust: DirectionLuckAdjust, element: str) -> str:
    """방위 표기에 붙이는 짧은 표지 — '이미 채워짐(세운 丙午)'. 해당 없으면 빈 문자열."""
    hits = adjust.hits_for(element)
    if not hits:
        return ""
    where = "·".join(f"{LEVEL_KO[h.level]} {h.ganji}" for h in hits)
    return f"{FILLED_LABEL}({where})"


def hit_reason(hit: DirectionLuckHit) -> str:
    """겹쳐 든 층 하나의 근거 문장 — 어느 운의 어떤 글자가 어떤 오행을 넘치게 했는지."""
    topic = "은" if hit.ganji[-1:] in _BRANCH_WITH_FINAL else "는"
    return (
        f"{LEVEL_KO[hit.level]} {hit.ganji}{topic} 천간·지지가 모두 {hit.element}({hit.role})이라 "
        f"{LEVEL_SPAN_KO[hit.level]} {hit.element} 기운이 이미 넘치게 들어와 있다"
    )


def layers_label(adjust: DirectionLuckAdjust) -> str:
    """살펴본 층 표기 — '대운 壬辰·세운 丙午'."""
    return "·".join(f"{LEVEL_KO[layer.level]} {layer.ganji}" for layer in adjust.layers)


def hit_lines(
    hits: Sequence[DirectionLuckHit], directions_of: dict[str, list[str]],
) -> list[str]:
    """겹쳐 든 층마다 근거 한 줄 — '세운 丙午는 … — 남 방위는 지금 … 뒤로 둔다.'"""
    lines: list[str] = []
    for hit in hits:
        dirs = "·".join(directions_of.get(hit.element, []))
        tail = f" — {dirs} 방위는 지금 더 보탤 필요가 적어 뒤로 둔다" if dirs else ""
        lines.append(f"{hit_reason(hit)}{tail}.")
    return lines


def first_directions_text(
    adjust: DirectionLuckAdjust,
    favorability: dict[str, str],
    directions_of: dict[str, list[str]],
) -> str:
    """먼저 볼 방위 — 운에 겹쳐 들지 않은 용·희신 방위(역할 맵 순서). 없으면 그 사실을 말한다."""
    filled = adjust.filled_elements
    first = [
        f"{'·'.join(directions_of[el])}({el} {role})"
        for el, role in favorability.items()
        if is_favorable_role(role) and el not in filled and directions_of.get(el)
    ]
    if first:
        return "먼저 볼 방위: " + ", ".join(first) + "."
    return (
        "용·희신 오행이 모두 운에 넘치게 들어온 시기라 방위로 더 보탤 것이 적다 — "
        "방위는 무난한 쪽으로만 본다."
    )


def adjust_note_lines(
    adjust: DirectionLuckAdjust,
    favorability: dict[str, str],
    directions_of: dict[str, list[str]],
) -> list[str]:
    """보정 근거 줄 — 겹쳐 든 층마다 한 줄 + 지금 먼저 볼 방위 한 줄. 겹쳐 든 층이 없으면 빈 목록.

    Args:
        adjust: `direction_luck_adjust` 결과.
        favorability: 용희기구한 {오행: 역할}.
        directions_of: 오행(한자) → 방위 이름 목록(호출부의 방위 사전 — 5방위·8방위 무관).
    """
    if not adjust.hits:
        return []
    return [
        *hit_lines(adjust.hits, directions_of),
        "지금 " + first_directions_text(adjust, favorability, directions_of),
    ]


def horizon_note_lines(
    placement: DirectionLuckAdjust,
    moment: DirectionLuckAdjust,
    favorability: dict[str, str],
    directions_of: dict[str, list[str]],
) -> list[str]:
    """날짜 창 없이 방향을 물은 턴의 보정 줄 — 오래 두는 자리와 그때그때 움직임 두 범위.

    두 범위의 결과가 같으면 '지금 먼저 볼 방위' 한 줄, 다르면 범위마다 한 줄씩 싣는다. 어느 층에도
    겹쳐 든 오행이 없으면 살펴본 운과 '위 순서 그대로'를 한 줄로 알린다. 살펴본 층이 하나도 없으면
    (기준일 미상) 빈 목록이다.
    """
    seen: set[tuple[str, str]] = set()
    layers: list[DirectionLuckLayer] = []
    for layer in (*placement.layers, *moment.layers):
        if (layer.level, layer.ganji) not in seen:
            seen.add((layer.level, layer.ganji))
            layers.append(layer)
    if not layers:
        return []
    hits = merged_hits(placement, moment)
    if not hits:
        looked = "·".join(f"{LEVEL_KO[layer.level]} {layer.ganji}" for layer in layers)
        return [
            f"지금 운({looked})에는 용·희신 오행이 천간·지지에 겹쳐 든 층이 없다 — "
            "위 순서 그대로 본다."
        ]
    lines = hit_lines(hits, directions_of)
    if placement.filled_elements == moment.filled_elements:
        lines.append("지금 " + first_directions_text(placement, favorability, directions_of))
    else:
        lines.append(
            "오래 두는 자리(이사·책상·침대)는 대운·세운 기준 — "
            + first_directions_text(placement, favorability, directions_of)
        )
        lines.append(
            "그때그때 움직임(외출·만남·여행)은 세운·월운 기준 — "
            + first_directions_text(moment, favorability, directions_of)
        )
    return lines


def merged_hits(*adjusts: DirectionLuckAdjust) -> list[DirectionLuckHit]:
    """여러 범위의 겹쳐 든 층을 한 목록으로(같은 층은 한 번, 처음 나온 순서)."""
    seen: set[tuple[str, str]] = set()
    out: list[DirectionLuckHit] = []
    for adjust in adjusts:
        for hit in adjust.hits:
            if (hit.level, hit.ganji) not in seen:
                seen.add((hit.level, hit.ganji))
                out.append(hit)
    return out
