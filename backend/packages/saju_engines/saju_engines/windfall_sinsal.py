"""12신살 관점의 로또 풀이 — 일지 기준 천살 대운·반안살 방향·망신 달 (서술 전용, 2026-12-24).

배경: 데굴님 제공 풀이 — "내 일지 기준으로 천살 대운에 반안살 방향 로또를 꾸준히 구입하면 망신운
들어오는 달에 당첨될 가능성 높다". 엔진의 횡재 층은 십성(편재 = 유입 표지)으로만 보았고, 12신살
방위판(docs/18)은 연지 기준에 로또 목적이 없었다. 이 모듈은 풀이의 세 조건을 엔진 표로 판정해
`[횡재 조건 대조]` 블록 뒤에 붙는 줄 묶음과 오늘의 운세 이번 달 패널의 조건 줄을 만든다.

확정 규칙(2026-12-24 데굴님 승인):
- **기준** = 일지의 삼합국(공용 표 `saju_shared_types.twelve_sinsal.BASE_MAPS`). 연지 기준
  방위판(`sinsal_direction`)과 섞지 않는다 — 다른 기준이라 방향이 다를 수 있다.
- **천살 대운** = 대운 지지가 일지 기준 천살인 대운. 질문이 다루는 해 가운데 그 대운인 해가
  있으면 'in', 없고 그 대운이 뒤에 오면(시작 나이 100세 미만) 'ahead'. 이미 지났거나 100세
  안에 없으면 판정을 내지 않는다(줄을 싣지 않는다 — 부재 선언 금지).
- **구입 방향** = 일지 기준 반안살 지지의 방위(`BRANCH_COMPASS`, 사는 곳 기준).
- **망신 달** = 월운 지지가 일지 기준 망신살인 달(해마다 한 달). 달을 묻는 질문이면 천살 대운인
  해의 그 달 라벨을 적는다.
- 사건 점수·달 등급([추천]·[무난]·[주의])·택일·후보 선별에 관여하지 않는다. 달별 대조 줄에는
  표지만 붙는다. 유입 표지는 편재라는 횡재 층 원칙과 다른 관점이라 합산하지 않는다.

순수 함수다. 문구는 사전 `interpretations/windfall_condition_text.json` 의 `sinsal_*` 항목에서
고르기만 한다(호출자가 id → 문구 표를 넘긴다 — 이 모듈은 사전 파일을 직접 읽지 않는다).
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

from saju_shared_types.constants import BRANCH_KO, STEM_KO, THREE_HARMONY
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.sinsal_direction import BRANCH_COMPASS
from saju_shared_types.twelve_sinsal import (
    BRANCH_ORDER,
    branch_of_sinsal,
    trine_group_label,
)
from saju_shared_types.windfall_condition import WindfallSinsalState, WindfallSinsalView

from . import period_v2_config

#: 풀이가 쓰는 세 신살(공용 표의 이름 그대로).
SINSAL_DAEWOON = "천살"
SINSAL_DIRECTION = "반안살"
SINSAL_MONTH = "망신살"
#: 'ahead' 로 알리는 대운의 시작 나이 상한(이 나이 이상에 시작하는 대운은 알리지 않는다).
AHEAD_MAX_START_AGE = 100
#: 프롬프트 블록 머리말 표지 — 테스트·감사가 블록 유무를 이 문자열로 본다.
HEADER_MARK = "[12신살 관점의 로또 풀이 —"
#: 달별 대조 줄에 붙는 표지.
MONTH_MARK = "〔12신살 풀이의 달〕"


def month_no_of(branch: Branch) -> int:
    """월운 지지 → 그 월운이 시작하는 양력 달(寅 = 2 … 子 = 12 · 丑 = 1)."""
    idx = BRANCH_ORDER.index(branch)
    return idx if idx >= 1 else 12


def sinsal_branches(day_branch: Branch) -> tuple[Branch, Branch, Branch]:
    """일지 기준 (천살 지지, 반안살 지지, 망신살 지지)."""
    return (
        branch_of_sinsal(day_branch, SINSAL_DAEWOON),
        branch_of_sinsal(day_branch, SINSAL_DIRECTION),
        branch_of_sinsal(day_branch, SINSAL_MONTH),
    )


def windfall_sinsal_view(
    result: ManseV2Result,
    years: Sequence[int],
    daewoon_by_year: Mapping[int, str] | None = None,
    months: Mapping[str, str] | None = None,
) -> WindfallSinsalView | None:
    """12신살 관점 판정 — 천살 대운 안('in')이거나 앞으로 올 때('ahead')만 값을 낸다.

    Args:
        years: 질문·섹션이 다루는 세운 연도.
        daewoon_by_year: 연도 → 대운 간지(`pattern_transit.daewoon_ganji_by_year`).
        months: 달을 묻는 질문일 때 월운 라벨('YYYY-MM') → 간지. 주면 천살 대운인 해의 망신 달
            라벨을 채운다.

    Returns:
        플래그 OFF·명식/대운 없음·해 없음·천살 대운이 지났거나 100세 안에 없으면 None.
    """
    if not period_v2_config.WINDFALL_SINSAL_ENABLED:
        return None
    pillars, cycles = result.pillars, result.luck_cycles
    if pillars is None or cycles is None or not years or not daewoon_by_year:
        return None
    day_branch = Branch(pillars.day.branch)
    dw_b, dir_b, mon_b = sinsal_branches(day_branch)
    table = list(cycles.daewoon_table)
    by_ganji = {d.ganji: d for d in table}
    in_years = sorted(
        y for y in set(years)
        if len(daewoon_by_year.get(y) or "") == 2 and daewoon_by_year[y][1] == dw_b.value
    )
    hit = by_ganji.get(daewoon_by_year[in_years[0]]) if in_years else None
    state: WindfallSinsalState = "in"
    if hit is None:
        last = max(years)
        hit = next(
            (
                d for d in table
                if d.branch == dw_b.value
                and d.approx_start_date.year > last
                and d.start_age < AHEAD_MAX_START_AGE
            ),
            None,
        )
        state = "ahead"
    if hit is None:
        return None
    labels: list[str] = []
    if state == "in" and months:
        labels = sorted(
            lb for lb, gj in months.items()
            if len(lb) == 7 and len(gj) == 2 and gj[1] == mon_b.value
            and int(lb[:4]) in in_years
        )
    return WindfallSinsalView(
        day_branch=day_branch.value,
        trine=trine_group_label(day_branch),
        daewoon_branch=dw_b.value,
        direction_branch=dir_b.value,
        direction_ko=BRANCH_COMPASS[dir_b.value][0],
        month_branch=mon_b.value,
        month_no=month_no_of(mon_b),
        state=state,
        daewoon_ganji=hit.ganji,
        daewoon_span=f"{hit.approx_start_date.year}–{hit.approx_end_date.year}년",
        daewoon_start_age=hit.start_age,
        months=labels,
        months_asked=bool(months),
    )


def windfall_sinsal_lines(view: WindfallSinsalView | None, text: Mapping[str, str]) -> list[str]:
    """LLM 입력 줄 — 머리말 + 기준 줄 + 천살 대운·구입 방향·망신 달 + 서술 규칙.

    Args:
        view: `windfall_sinsal_view` 의 판정. None 이면 빈 목록.
        text: 횡재 조건 문구 사전(id → 문구, `sinsal_*` 항목을 쓴다).
    """
    if view is None:
        return []
    v = view
    month_every = f"해마다 월운 지지가 {v.month_branch}인 달(양력 {v.month_no}월 초부터 한 달)"
    direction = f"사는 곳에서 {v.direction_ko}쪽({v.direction_branch} 방향 · 반안살)"
    span = f"{v.daewoon_span} · {v.daewoon_start_age}세부터"
    out = [
        text["sinsal_header"],
        f"- 기준: 일지 {v.day_branch}({v.trine} 삼합) — 천살 {v.daewoon_branch} · 반안살 "
        f"{v.direction_branch} · 망신살 {v.month_branch}",
    ]
    if v.state == "in":
        out.append(f"- 천살 대운: {v.daewoon_ganji}({span}) — {text['sinsal_in']}")
        out.append(f"- 구입 방향: {direction} — {text['sinsal_direction']}")
        if v.months:
            out.append(
                f"- 망신 달: {' · '.join(v.months)}(월운 지지 {v.month_branch}) — "
                f"{text['sinsal_month']}"
            )
        elif v.months_asked:
            out.append(f"- 망신 달: {month_every} — {text['sinsal_month_outside']}")
        else:
            out.append(f"- 망신 달: {month_every} — {text['sinsal_month']}")
    else:
        out.append(f"- 천살 대운: {v.daewoon_ganji}({span}) — {text['sinsal_ahead']}")
        out.append(f"- 그 대운의 구입 방향: {direction}")
        out.append(f"- 그 대운의 망신 달: {month_every}")
    out.append(text["sinsal_rule"])
    return out


def _trine_members(month_branch: Branch) -> list[Branch]:
    """월운 지지가 망신살이 되는 일지 삼합국의 세 지지 — 생지·왕지·고지 순. 없으면 빈 목록."""
    for members, _element, _wangji in THREE_HARMONY:
        base = next(iter(members))
        if branch_of_sinsal(base, SINSAL_MONTH) is not month_branch:
            continue
        return [Branch(ch) for ch in trine_group_label(base)]
    return []


def daily_month_condition_lines(
    day_stem: Stem, month_branch: Branch, text: Mapping[str, str]
) -> list[str]:
    """오늘의 운세 이번 달 패널의 조건 줄(0~1줄) — 일간 탭 하나 분량.

    일주만 아는 화면이라 대운을 판정하지 않고 "○○·○○·○○ 일주이고 지금 대운의 지지가 ○인
    분이라면" 조건문으로 적는다. 이번 달 월운 지지가 망신살이 되는 일지 삼합국의 일주 가운데 이
    일간의 일주(음양이 맞는 세 일주)가 있을 때만 한 줄을 낸다 — 寅·申·巳·亥 달에만 선다.

    Args:
        day_stem: 일간(패널 탭).
        month_branch: 이번 달 월운 지지.
        text: 횡재 조건 문구 사전(id → 문구).
    """
    if not period_v2_config.WINDFALL_SINSAL_ENABLED:
        return []
    members = _trine_members(month_branch)
    if not members:
        return []
    stem_parity = list(Stem).index(day_stem) % 2
    mine = [b for b in members if BRANCH_ORDER.index(b) % 2 == stem_parity]
    if not mine:
        return []
    dw_b, dir_b, _mon_b = sinsal_branches(members[0])
    return [
        text["sinsal_daily_month"].format(
            iljus="·".join(f"{STEM_KO[day_stem]}{BRANCH_KO[b]}" for b in mine),
            daewoon=f"{BRANCH_KO[dw_b]}({dw_b.value})",
            direction=BRANCH_COMPASS[dir_b.value][0],
        )
    ]


__all__ = [
    "AHEAD_MAX_START_AGE",
    "HEADER_MARK",
    "MONTH_MARK",
    "daily_month_condition_lines",
    "month_no_of",
    "sinsal_branches",
    "windfall_sinsal_lines",
    "windfall_sinsal_view",
]
