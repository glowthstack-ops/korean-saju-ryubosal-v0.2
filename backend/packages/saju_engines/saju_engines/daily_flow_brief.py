"""올해의 흐름·이번 달 흐름 패널의 요약 칸(docs/17 §39, 2026-11-28).

데굴님 지적: 두 패널이 "한눈에 들어오지 않게 무리하게 글자수만 늘려둔 느낌"(기 일간 기준 올해
약 850자 7칸, 이번 달은 341자 한 문단). 패널 위쪽에 **한 줄 결론 → 세 칸 → 한마디**만 두고
나머지 문장은 접는다. 이 모듈은 그 요약 칸을 만든다.

원칙
- 새 판정·새 사건을 만들지 않는다. 결론 줄은 기존 단식 문장의 첫 문장(연)·쌍 결 문장(월)이고,
  세 칸은 체감 포인트(`simple_reading.god_points`)와 **같은 칸**(십성×축)을 짧은 구로 줄인 것이다.
- 패널은 하루치 카드와 달리 날짜마다 바뀌지 않는다(세운·월운이 바뀔 때까지 고정). 그래서 서비스가
  캐시된 보드의 패널을 **현재 사전**으로 다시 만들어 덮는다(`build_current_panels`) — 보드 재생성·
  LLM 교정 없이 배포 즉시 반영된다. 카드(일주별 60장)는 날짜 계약 그대로다.
- 한마디의 놀림은 성향만 대상으로 한다. 올해 패널은 응원만 쓴다(연 문장은 무게가 크다).
- 문체 전용 — 점수·판정·사건 선별·채팅·리포트에 관여하지 않는다.
- 운 천간 역할 줄(`stem_role`, docs/17 §53 — 2026-12-24): 결론 줄 아래 한 줄. 세운·월운 천간이 그
  일간에게 하는 십성 역할을 그 글자의 방식으로 적은 문장(일간 10 × 운 천간 10)이다. 세 칸·할 일은
  십성 이름으로만 골라 같은 문장이 여러 일간에 나가므로, 글자 차이는 이 줄이 싣는다.
- 이번 달 패널의 조건 줄(`conditions`, docs/17 §52 — 2026-12-24)도 여기서 채운다: 12신살 관점의 로또
  풀이 한 줄(`windfall_sinsal.daily_month_condition_lines`). 요약 칸과 같이 응답 직전에만 붙는다.
"""

from __future__ import annotations

import json
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from saju_manse_core.calendar.sexagenary_cycle import ganzi_from_index
from saju_shared_types.constants import BRANCH_KO, STEM_KO
from saju_shared_types.daily_fortune import (
    DailyFlowBrief,
    DailyFlowChip,
    DailyMonthIljuFlow,
    DailyMonthStemFlow,
    DailyYearStemFlow,
)
from saju_shared_types.enums import Branch, Stem

from . import daily_ilju_fortune as v1
from . import daily_month_layer as _month
from . import simple_reading as _simple
from .windfall_condition import load_windfall_condition_text
from .windfall_sinsal import daily_month_condition_lines

_BRIEF_PATH = (
    Path(__file__).resolve().parents[3]
    / "dictionaries" / "interpretations" / "flow_brief_text.json"
)
#: 한마디의 기간 지칭 — 사전 문장의 `{when}` 자리.
_WHEN_KO: dict[str, str] = {"year": "올해", "month": "이번 달"}
_FIRST_SENTENCE_RE = re.compile(r"^(.+?[.!?])(?:\s|$)")


@lru_cache(maxsize=1)
def load_flow_brief() -> dict[str, Any]:
    """요약 칸 사전(`interpretations/flow_brief_text.json`)을 로드한다(프로세스 캐시)."""
    data: dict[str, Any] = json.loads(_BRIEF_PATH.read_text(encoding="utf-8"))
    return data


def first_sentence(text: str) -> str:
    """문단의 첫 문장 — 마침표·물음표·느낌표까지. 구두점이 없으면 원문 그대로."""
    m = _FIRST_SENTENCE_RE.match(text.strip())
    return m.group(1) if m else text.strip()


def brief_chips(
    stem_god: str, branch_god: str, simple: dict[str, Any], brief: dict[str, Any],
) -> list[DailyFlowChip]:
    """세 칸 — 체감 포인트 3줄과 같은 칸(운 천간 십성 2 + 운 지지 십성 1)의 짧은 구."""
    return [
        DailyFlowChip(axis=axis, **brief["chips"][god][axis])
        for god, axis in _simple.god_point_cells(stem_god, branch_god, simple)
    ]


def pick_quip(stem_god: str, horizon: str, the_date: date, brief: dict[str, Any]) -> str | None:
    """한마디 한 줄 — 올해는 응원만, 이번 달은 놀림과 응원을 날짜로 돌려 쓴다.

    같은 문장이 한 달·한 해 내내 보이면 금방 질리므로 날짜 서수로 고른다(결정론). 사전에 그
    십성이 없으면 None.
    """
    pool = brief["quips"].get(stem_god)
    if not pool:
        return None
    lines = list(pool["cheer"]) if horizon == "year" else [*pool["tease"], *pool["cheer"]]
    if not lines:
        return None
    return str(lines[the_date.toordinal() % len(lines)]).replace("{when}", _WHEN_KO[horizon])


def stem_role_brief(day_master: Stem, stem: Stem) -> str | None:
    """요약 칸의 운 천간 역할 줄(§53) — 사전 문장의 **첫 문장만** 싣는다.

    요약 칸은 한눈에 들어오는 분량이어야 한다(§40-1 "무리하게 글자수만 늘려둔 느낌"). 첫 문장이
    '어떻게 오는가'를 말하고 둘째 문장은 그 뒤에 따르는 일을 말하므로, 패널에는 첫 문장만 두고
    두 문장 전체는 채팅·리포트 단식 인용 문단이 싣는다. 층 플래그가 꺼져 있으면 None.
    """
    text = _simple.stem_role_line(day_master, stem)
    return first_sentence(text) if text else None


def year_brief(
    day_master: Stem, ctx: v1.DayGanjiContext, simple: dict[str, Any],
    layer: dict[str, Any], brief: dict[str, Any],
) -> DailyFlowBrief:
    """올해의 흐름 요약 — 결론 한 줄 + 한마디 + 세 칸 + 시기 줄 + 걸리는 일주 줄."""
    year_stem, year_branch = Stem(ctx.year_stem), Branch(ctx.year_branch)
    sr = _simple.simple_reading(day_master, year_stem, year_branch, "year", simple, layer)
    timeline: list[str] = []
    phase = _simple.year_phase(day_master, year_stem)
    if phase is not None:
        passed = _simple.phase_peak_passed(year_stem, Branch(ctx.month_branch))
        months = _simple.phase_months_label(phase.peak_months)
        # 쏠림 달이 있는 해(§46-3, dict.v1.27)는 '가장' 을 뺀다 — 쏠림 달 줄이 그 해의 최고조다.
        soft = bool(simple.get("year_phase_peak_soft")) and bool(
            _simple.surge_months(day_master, year_stem, year_branch)
        )
        head = "센 때는" if soft else "가장 센 때는"
        timeline.append(f"{head} {months}{'이었어요' if passed else '이에요'}.")
        turn = simple.get("year_phase_turn", {}).get(f"{phase.year_group}>{phase.turn_group}")
        if turn and phase.turn_month is not None:
            timeline.append(first_sentence(str(turn).format(month=phase.turn_month)))
    # 쏠림 달(§45-2, dict.v1.26) — 그 해에 있을 때만 짧은 한 문장. 이미 지난 달이면 과거형.
    surge = _simple.year_surge_line(
        day_master, year_stem, year_branch, simple, brief=True,
        passed=_simple.surge_passed(
            Branch(ctx.month_branch), _simple.surge_months(day_master, year_stem, year_branch),
        ),
    )
    if surge:
        timeline.append(surge)
    pool = simple.get("year_ilju") or {}
    notes: list[DailyMonthIljuFlow] = []
    for ilju_stem, ilju_branch in map(ganzi_from_index, range(60)):
        if ilju_stem != day_master:
            continue
        kind = _simple.year_ilju_kind(ilju_branch, year_branch)
        if kind == "none" or kind not in pool:
            continue  # 걸리는 것이 없는 일주는 요약에 싣지 않는다('해당 없음' 줄이 자리만 차지했다)
        notes.append(DailyMonthIljuFlow(
            ilju=f"{ilju_stem.value}{ilju_branch.value}",
            ilju_ko=f"{STEM_KO[ilju_stem]}{BRANCH_KO[ilju_branch]}",
            note=first_sentence(str(pool[kind])),
        ))
    return DailyFlowBrief(
        headline=first_sentence(sr.tone),
        stem_role=stem_role_brief(day_master, year_stem),
        quip=pick_quip(sr.stem_god, "year", ctx.the_date, brief),
        chips=brief_chips(sr.stem_god, sr.branch_god, simple, brief),
        timeline=timeline,
        ilju_notes=notes,
    )


def month_brief(
    day_master: Stem, ctx: v1.DayGanjiContext, simple: dict[str, Any],
    layer: dict[str, Any], brief: dict[str, Any],
) -> DailyFlowBrief:
    """이번 달 흐름 요약 — 결론 한 줄 + 한마디 + 세 칸 + 이번 달 할 일."""
    month_stem, month_branch = Stem(ctx.month_stem), Branch(ctx.month_branch)
    sr = _simple.simple_reading(day_master, month_stem, month_branch, "month", simple, layer)
    return DailyFlowBrief(
        headline=sr.tone or first_sentence(layer["month_action"][sr.stem_god]),
        stem_role=stem_role_brief(day_master, month_stem),
        quip=pick_quip(sr.stem_god, "month", ctx.the_date, brief),
        chips=brief_chips(sr.stem_god, sr.branch_god, simple, brief),
        action=layer["month_action"][sr.stem_god],
    )


def build_current_panels(
    ctx: v1.DayGanjiContext, templates: dict[str, Any], brief: dict[str, Any],
) -> dict[str, Any]:
    """현재 사전으로 두 패널 전체(+요약 칸)를 만든다 — 서비스가 캐시된 보드에 덮어쓸 필드 묶음.

    Args:
        ctx: 오늘 일진·월운·세운 간지.
        templates: **현재** 문구 사전(`daily_phrase_templates.json`). 날짜 계약 사전이 아니다.
        brief: 요약 칸 사전(`load_flow_brief()`).

    Returns:
        `DailyFortuneBoard` 의 패널 필드 이름 → 값. `simple_layer`·`god_scene` 이 없는 사전이면
        빈 dict(덮어쓰지 않음).
    """
    layer, simple = templates.get("month_layer"), templates.get("simple_layer")
    if not layer or not simple or "god_scene" not in simple:
        return {}
    preview_ctx = _month.next_month_preview_context(ctx)
    months: list[DailyMonthStemFlow] = _month.month_flow(ctx, layer, preview_ctx, simple)
    years: list[DailyYearStemFlow] = _month.year_flow(ctx, simple, layer)
    for stem, month_row, year_row in zip(Stem, months, years, strict=True):
        month_row.brief = month_brief(stem, ctx, simple, layer, brief)
        # 12신살 관점의 로또 풀이 조건 줄(docs/17 §52) — 寅·申·巳·亥 달, 음양이 맞는 일간 탭에만.
        month_row.conditions = daily_month_condition_lines(
            stem, Branch(ctx.month_branch), load_windfall_condition_text(),
        )
        year_row.brief = year_brief(stem, ctx, simple, layer, brief)
    return {
        "month_flow": months,
        "month_label": _month.month_label(ctx),
        "next_month_label": (
            _month.next_month_label(preview_ctx) if preview_ctx is not None else None
        ),
        "year_flow": years,
        "year_label": _month.year_label(ctx),
        "year_direction_note": simple.get("direction_note"),
    }
