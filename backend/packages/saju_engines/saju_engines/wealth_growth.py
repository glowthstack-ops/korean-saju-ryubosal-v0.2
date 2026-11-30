"""재물을 키우는 행동 층 — 정재를 길러 내는 글자(정재 천간의 장생지)와 그 십성(2026-12-01).

데굴님 제공 규칙: "재물운을 끌어올리거나 안정시키는 팁은 본인 사주에서 정재를 장생하는 글자를
활용하는 것" — 癸 일간이면 정재 丙이 寅에서 장생하고 寅은 癸에게 상관이라 상관에 해당하는 행동이
재물을 키운다. 丁 일간은 庚→巳(겁재 — 주변 사람·인간관계), 丙 일간은 辛→子(정관). "대운에서 정재를
장생시키는 글자가 들어오는 시점에 재물의 안정기·전성기가 시작된다" — 세운·월운·일운에도 같이 쓴다.

계산(엔진 상수만 쓴다 — 표를 사전에 두지 않는다)
- 정재 천간 = 일간이 극하는 오행의 음양 다른 천간(`ten_god`).
- 정재를 길러 내는 글자 = 그 천간의 장생지(`JANGSAENG_BRANCH`, 양순음역 — 일간 12운성과 같은 표).
- 행동 십성 = 그 지지 본기의 십성(일간 기준). 일간 10종의 결과는 정관(甲·丙·戊·庚)·정인(壬)·
  겁재(乙·丁)·상관(己·辛·癸) 네 가지다.

서술
- 원국: 행동 문장 + 그 글자가 놓인 자리의 시기(근묘화실 — 연지 초년·월지 청년·일지 중년·시지 말년,
  나이 경계는 `time_parser.LIFE_STAGE_AGE_RANGES`). 일지는 '평생 곁에 두고 쓰는 자리'로 따로
  강조한다.
- 운: 대운·세운·월운·일운 지지가 그 글자면 층 크기에 맞춘 문장(대운=안정기·전성기의 시작).
- 길흉은 용신·기신이 정한다(판정 우선순위). 그 십성군이 넘치거나(35%+) 그 오행이 기신·구신이면
  행동 문장을 guard 로 바꾸고, 운 지지 오행이 기신·구신이면 부담 문장을 덧붙인다.

서술 전용 — 사건 점수·후보 선별·재물 그릇 분류·용희기신 판정에 관여하지 않는다. 문구는 사전
`interpretations/wealth_growth_text.json` 에서 고르기만 한다.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from saju_shared_types.constants import (
    BRANCH_ELEMENT,
    JANGSAENG_BRANCH,
    main_hidden_stem,
    ten_god,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result

from . import period_v2_config
from .direction_suggestion import EXCESS_PCT
from .event_scoring import favorability_map
from .time_parser import LIFE_STAGE_AGE_RANGES

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"

#: 부담 쪽 역할 — 이 오행이면 행동·도래 문장을 좋은 일로만 쓰지 않는다.
BURDEN_ROLES: frozenset[str] = frozenset({"기신", "구신"})
#: 원국 자리 → (자리 이름, 근묘화실 시기). 순서 = 연·월·일·시.
_PALACES: tuple[tuple[str, str, str], ...] = (
    ("year", "연지", "초년"), ("month", "월지", "청년"),
    ("day", "일지", "중년"), ("hour", "시지", "말년"),
)
#: 기간 라벨 길이 → 운 층(사전 arrival 키) — '2027'=세운, '2027-03'=월운, '2027-03-05'=일운.
_LAYER_BY_LABEL_LEN: dict[int, str] = {4: "year", 7: "month", 10: "day"}
_LAYER_KO: dict[str, str] = {"daewoon": "대운", "year": "세운", "month": "월운", "day": "일운"}
STATIC_HEADER = "재물을 키우는 행동(정재를 길러 내는 글자 — 조언, 판정 아님)"
DAEWOON_HEADER = (
    "[재물이 자리 잡는 대운 — 정재를 길러 내는 글자가 대운 지지로 들어오는 때(서술 전용)]"
)
PERIOD_HEADER = (
    "[재물이 자리 잡는 때 — 정재를 길러 내는 글자가 운 지지로 들어오는 시기(서술 전용). 층이 "
    "클수록 큰 흐름이다: 대운=십 년의 판도, 세운=그 해, 월운=그 달, 일운=그 날. 재물이 안정되는 "
    "계기로 서술하되 수익·액수를 확정하지 말고, 여기 없는 기간을 같은 근거로 지어내지 말 것]"
)
#: 기간 블록의 층별 줄 상한 — 월운은 해마다 한 달씩 나와 여러 해 질문에서 길어진다.
_PERIOD_CAPS: dict[str, int] = {"daewoon": 2, "year": 3, "month": 3, "day": 3}


@dataclass(frozen=True)
class WealthGrowth:
    """일간 1개의 '정재를 길러 내는 글자' 계산 결과(엔진 상수에서만 나온다)."""

    day_master: Stem
    wealth_stem: Stem  # 정재 천간
    branch: Branch  # 정재 천간의 장생지
    god: str  # 그 지지 본기의 십성(일간 기준) — 정관·정인·겁재·상관 중 하나


def wealth_growth(day_master: Stem) -> WealthGrowth:
    """일간의 정재 천간·그 장생지·장생지 본기의 십성을 계산한다.

    Args:
        day_master: 일간.

    Returns:
        정재 천간, 정재를 길러 내는 지지, 그 지지가 일간에게 갖는 십성.
    """
    wealth_stem = next(s for s in Stem if str(ten_god(day_master, s)) == "정재")
    branch = JANGSAENG_BRANCH[wealth_stem]
    god = str(ten_god(day_master, Stem(main_hidden_stem(branch).value)))
    return WealthGrowth(day_master=day_master, wealth_stem=wealth_stem, branch=branch, god=god)


@lru_cache(maxsize=4)
def load_texts(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, Any]:
    """문구 사전(`interpretations/wealth_growth_text.json`)을 로드한다(프로세스 캐시)."""
    path = dictionaries_dir / "interpretations" / "wealth_growth_text.json"
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _growth_of(result: ManseV2Result) -> WealthGrowth | None:
    """명식의 계산 결과 — 층이 꺼져 있거나 기둥이 없으면 None."""
    if not period_v2_config.WEALTH_GROWTH_ENABLED or result.pillars is None:
        return None
    return wealth_growth(Stem(result.pillars.day_master))


def _burden(result: ManseV2Result, branch: Branch) -> bool:
    """그 지지 오행이 이 명식에서 기신·구신인가(용희신 미확정이면 False — 중립)."""
    return favorability_map(result).get(BRANCH_ELEMENT[branch].value) in BURDEN_ROLES


def _guarded(result: ManseV2Result, g: WealthGrowth, group: str) -> bool:
    """행동 십성군이 원국에서 넘치거나(35%+) 그 글자 오행이 기신·구신인가."""
    fa = result.force_analysis
    pct = float(fa.ten_gods.groups.get(group, 0.0)) if fa is not None else 0.0
    return pct >= EXCESS_PCT or _burden(result, g.branch)


def natal_positions(result: ManseV2Result, branch: Branch) -> list[tuple[str, str, str]]:
    """원국 지지에서 그 글자가 놓인 자리 — (자리 키, 자리 이름, 시기) 목록(연→시 순)."""
    p = result.pillars
    if p is None:
        return []
    return [
        (key, name, stage) for key, name, stage in _PALACES
        if (pil := getattr(p, key, None)) is not None and str(pil.branch) == branch.value
    ]


def wealth_growth_lines(result: ManseV2Result) -> list[str]:
    """원국 줄 — 재물을 키우는 행동 1줄 + 그 글자의 원국 자리(시기) 1줄.

    재물 그릇 해설(`wealth_lecture.wealth_vessel_lines`)이 끝의 관점 줄 앞에 싣는다(채팅 재물·총운
    질문, 리포트 재물 그릇 블록).

    Args:
        result: 본인 명식.

    Returns:
        [행동 줄, 자리 줄]. 층이 꺼져 있거나 기둥이 없으면 빈 목록.
    """
    g = _growth_of(result)
    if g is None:
        return []
    t = load_texts()
    entry = t["gods"][g.god]
    body = entry["guard"] if _guarded(result, g, entry["group"]) else ""
    lines = [
        f"{STATIC_HEADER}: {t['principle']} 이 명식 — 일간 {g.day_master.value} · 정재 "
        f"{g.wealth_stem.value} · 정재의 장생지 {g.branch.value} · 그 지지의 십성(일간 기준) "
        f"{g.god}. {g.god}에 해당하는 행동: {entry['action']}{(' ' + body) if body else ''}",
    ]
    spots = natal_positions(result, g.branch)
    hour_missing = result.pillars is not None and result.pillars.hour is None
    if spots:
        parts: list[str] = []
        for key, name, stage in spots:
            lo, hi = LIFE_STAGE_AGE_RANGES[stage]
            text = t["natal"]["day" if key == "day" else "other"]
            parts.append(f"{name}({stage} {lo}~{hi}세 무렵) — {text}")
        lines.append(f"이 글자({g.branch.value})의 원국 자리: " + " / ".join(parts))
    else:
        scope = "연·월·일지에는" if hour_missing else "원국 지지에는"
        tail = "(시지는 출생 시간을 몰라 볼 수 없다) " if hour_missing else ""
        lines.append(
            f"이 글자({g.branch.value})의 원국 자리: {scope} 없다 {tail}— {t['natal']['absent']}"
        )
    return lines


def layer_of_period(period: str) -> str | None:
    """기간 라벨의 운 층 — '2027'=year · '2027-03'=month · '2027-03-05'=day, 그 밖은 None."""
    return _LAYER_BY_LABEL_LEN.get(len(period)) if period[:4].isdigit() else None


def arrival_text(result: ManseV2Result, ganji: str, layer: str | None) -> str | None:
    """운 간지 1개의 도래 문장 — 운 지지가 정재를 길러 내는 글자일 때만.

    Args:
        result: 본인 명식.
        ganji: 운 간지(천간+지지).
        layer: 'daewoon'·'year'·'month'·'day'. 층을 모르면(None) 싣지 않는다 — 층 크기를 모른 채
            '전성기의 시작'과 '하루의 흐름'을 섞어 쓰지 않기 위해서다.

    Returns:
        "[세운 지지 寅 = 정재 丙의 장생지] …" 꼴의 한 문장(부담 오행이면 부담 문장 포함).
        해당하지 않으면 None.
    """
    g = _growth_of(result)
    if g is None or layer not in _LAYER_KO or len(ganji) < 2 or ganji[1] != g.branch.value:
        return None
    t = load_texts()
    text = (
        f"[{_LAYER_KO[layer]} 지지 {g.branch.value} = 정재 {g.wealth_stem.value}의 장생지] "
        f"{t['arrival'][layer]} 이때 재물을 키우는 행동({t['gods'][g.god]['short']})에 평소보다 "
        "힘을 싣도록 권한다."
    )
    if _burden(result, g.branch):
        text += " " + t["arrival"]["burden"]
    return text


def wealth_growth_daewoon_lines(
    result: ManseV2Result, start_year: int, end_year: int,
) -> list[str]:
    """[start_year, end_year] 와 겹치는 대운 가운데 지지가 정재를 길러 내는 글자인 대운마다 1줄.

    대운 배경을 싣는 자리(여러 해 흐름·전 생애 스캔·리포트 십년 페이지)가 대운 받을 준비 줄과
    나란히 싣는다. 해당 대운이 없으면 빈 목록.
    """
    lc = result.luck_cycles
    if lc is None or not lc.daewoon_table:
        return []
    lines: list[str] = []
    for dw in lc.daewoon_table:
        s = dw.approx_start_date.year if dw.approx_start_date else None
        e = dw.approx_end_date.year if dw.approx_end_date else None
        if s is None or (e or 9999) < start_year or s > end_year:
            continue
        text = arrival_text(result, dw.ganji, "daewoon")
        if text is not None:
            lines.append(f"- 대운 {dw.ganji}({s}–{e}, {dw.start_age}세–): {text}")
    return [DAEWOON_HEADER, *lines] if lines else []


def wealth_growth_period_lines(
    result: ManseV2Result,
    ganji_by_label: Mapping[str, str],
    periods: Iterable[str],
    *,
    include_daewoon: bool = True,
) -> list[str]:
    """질문·섹션이 다루는 기간에서 정재를 길러 내는 글자가 운 지지로 들어오는 때 1블록.

    사건 후보로 뽑힌 기간만 보면 빠진다(2026-12-01 dry-run: 10년 재물 흐름 질문에서 2029 己酉 세운과
    丁酉 대운이 후보가 아니라 실리지 않았다). 그래서 기간 라벨 전체를 받아, 그 라벨과 그 라벨이 속한
    해의 세운·월운을 함께 본다. 줄 순서는 층이 큰 것부터(대운 → 세운 → 월운 → 일운).

    Args:
        result: 본인 명식.
        ganji_by_label: 운 기둥 라벨('YYYY'·'YYYY-MM'·'YYYY-MM-DD') → 간지. 없는 라벨은 건너뛴다.
        periods: 다루는 기간 라벨. 월·일 라벨은 그 해의 세운도, 연 라벨은 그 해의 월운도 함께 본다.
            일운은 라벨로 직접 들어온 날만 본다(날 단위 질문).
        include_daewoon: 그 기간과 겹치는 대운 줄을 함께 실을지 — 대운 줄을 따로 싣는 자리(여러 해
            흐름의 구조 블록)가 이미 있으면 False.

    Returns:
        [머리 줄, *줄] — 해당 기간이 없으면 빈 목록. 층별 상한(`_PERIOD_CAPS`)을 넘는 줄은
        싣지 않는다.
    """
    if _growth_of(result) is None:
        return []
    labels = sorted({p for p in periods if layer_of_period(p) is not None})
    years = sorted({p[:4] for p in labels})
    wanted: dict[str, list[str]] = {
        "year": years,
        "month": sorted(
            lb for lb in ganji_by_label if len(lb) == 7 and lb[:4] in years and lb[:4].isdigit()
        ),
        "day": [p for p in labels if len(p) == 10],
    }
    lines: list[str] = []
    if include_daewoon and years:
        lines += wealth_growth_daewoon_lines(result, int(years[0]), int(years[-1]))[1:][
            : _PERIOD_CAPS["daewoon"]
        ]
    for layer in ("year", "month", "day"):
        hits = 0
        for label in wanted[layer]:
            text = arrival_text(result, ganji_by_label.get(label, ""), layer)
            if text is None:
                continue
            lines.append(f"- {label} {ganji_by_label[label]}: {text}")
            hits += 1
            if hits >= _PERIOD_CAPS[layer]:
                break
    return [PERIOD_HEADER, *lines] if lines else []


def daily_wealth_tip(day_master: Stem) -> str:
    """오늘의 운세 일간 탭용 고정 팁 한 줄(해요체·명리 용어 없음, docs/17 §42).

    오늘의 운세는 일주만 보므로 운 도래·기신 여부를 알 수 없다 — 일간만으로 정해지는 행동
    문장만 쓴다.
    """
    return str(load_texts()["gods"][wealth_growth(day_master).god]["daily"])
