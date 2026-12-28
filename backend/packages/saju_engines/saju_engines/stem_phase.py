"""대운 천간 오행 구간 층·월간·시간 글자 층 — 직업 변동 시기와 새 도구(AI) 활용의 결(2026-12-28).

배경(데굴님 제공 강의 원고 대조, doc/v2_2/EXTERNAL_TEXT_GAP_STEM_PHASE_LECTURE.md):

① 대운 천간 오행 구간 — 대운 천간을 木火 / 土 / 金水 세 묶음으로 나누면, 묶음이 바뀌는 무렵에 일·
   직업을 바꾸려는 고민이 많아진다. 같은 묶음이 이어지는 동안은 하던 일을 유지하기 쉽다. 경계 나이에
   곧바로가 아니라 그 뒤 어느 해부터 '새 일을 해 볼까' 하는 생각이 든다.
② 월간·시간 글자 — 일간 양옆(월간·시간)은 생각과 일하는 방식의 자리이고, 그 자리의 木·水 천간
   (甲·乙·壬·癸)이 새 도구(AI)를 기획·응용에 끌어다 쓰는 결이다. 양쪽 모두에 있으면 뚜렷하고 한쪽만
   있으면 덜하다. 그 글자가 대운 천간에 드는 때가 '차례'다.

데굴님 결정(2026-12-28):

- 경계 기준 = 세 묶음 경계는 큰 경계(`set`), 같은 묶음 안의 木→火·金→水는 작은 경계(`element`)로
  함께 싣는다. 같은 오행이 이어지는 교운(甲→乙 등)은 경계가 아니다(`same`).
- 글자 줄을 싣는 범위 = 일반 직업 분야 질문·리포트에는 양쪽(표본 2,000명식의 16.1%)만, AI를 직접
  물은 질문에는 한쪽(47.6%)·없음(36.3%)까지 답한다.
- "풀이로만 끝내지 말고 점수, 시기 판정에도 반영" — 교운 가중(`event_scoring.
  daewoon_transition_boost`)을 직업 전환 사건 키에 한해 경계 종류별로 차등한다
  (`transition_alpha`, 사전 `event_engine/stem_set_transition.json`, 플래그
  `SAJU_STEM_SET_TRANSITION_ENABLED`). 글자 층의 시기 판정은 '그 글자가 대운 천간으로 드는 구간'
  (`GlyphFacts.windows`·`current`)이다.

원칙:

- 구간·경계는 대운표의 천간만 본다(원문: 천간의 오행 변동 중심). 지지·용신 역할과 섞지 않는다.
- 글자 층은 한 상담가의 관찰을 옮긴 관점이다 — 적성 확정·부적합 판정이 아니며 십성 기능 표
  (`career_field`)와 합산하지 않는다. 글자가 없다는 것을 '맞지 않는다'로 옮기지 않는다.
- 출생시간 미상이면 월간만 보고 시간 자리는 '미확정'으로 적는다(없음으로 세지 않는다).
- 관계(결혼·이별)의 변화는 이 층으로 말하지 않는다(원문에 있으나 미반영 — 관계 단절 권유 금지).
"""

from __future__ import annotations

import json
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from saju_shared_types.manse_result import ManseV2Result

from .daewoon_turn import jiao_date_of
from .event_scoring import DAEWOON_TRANSITION_MIN_WEIGHT, daewoon_transition_weight

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"
_TEXT_REL = Path("interpretations") / "stem_phase_text.json"
_SCORE_REL = Path("event_engine") / "stem_set_transition.json"

#: 천간 → 오행.
STEM_ELEMENT_OF: dict[str, str] = {
    "甲": "木", "乙": "木", "丙": "火", "丁": "火", "戊": "土",
    "己": "土", "庚": "金", "辛": "金", "壬": "水", "癸": "水",
}
#: 오행 → 묶음(원문: 木火 한 세트·金水 한 세트·土는 가운데 혼자).
ELEMENT_SET_OF: dict[str, str] = {
    "木": "木火", "火": "木火", "土": "土", "金": "金水", "水": "金水",
}
#: 월간·시간에서 보는 木·水 천간(원문: 甲·乙·壬·癸).
TOOL_STEMS: frozenset[str] = frozenset({"甲", "乙", "壬", "癸"})
#: 경계 종류 — 큰 경계(묶음이 바뀜) / 작은 경계(같은 묶음 안에서 오행이 넘어감) / 경계 아님.
KIND_SET = "set"
KIND_ELEMENT = "element"
KIND_SAME = "same"
#: 블록에 싣는 경계의 하한 나이 — 일·직업을 말하는 층이라 그보다 어린 경계는 싣지 않는다.
BOUNDARY_MIN_AGE = 15
#: 블록에 싣는 지난 경계 수 상한(가까운 것부터).
PAST_BOUNDARY_MAX = 3
#: 글자 층에 싣는 '그 글자가 드는 대운' 수 상한(지금 대운부터).
GLYPH_WINDOW_MAX = 3
#: 다가오는 경계·다가오는 대운을 싣는 나이 상한.
FUTURE_MAX_AGE = 80


def stem_set_of(stem: str) -> str:
    """천간 → 묶음 이름(木火·土·金水). 알 수 없는 글자는 빈 문자열."""
    return ELEMENT_SET_OF.get(STEM_ELEMENT_OF.get(stem, ""), "")


def jiao_kind(prev_stem: str, next_stem: str) -> str:
    """앞·뒤 대운 천간 → 경계 종류(`set`·`element`·`same`)."""
    prev_el, next_el = STEM_ELEMENT_OF.get(prev_stem, ""), STEM_ELEMENT_OF.get(next_stem, "")
    if not prev_el or not next_el or prev_el == next_el:
        return KIND_SAME
    return KIND_SET if ELEMENT_SET_OF[prev_el] != ELEMENT_SET_OF[next_el] else KIND_ELEMENT


@dataclass(frozen=True)
class StemBoundary:
    """대운 천간의 오행이 넘어가는 교운 1건.

    Attributes:
        kind: `set`(큰 경계) 또는 `element`(작은 경계).
        age: 뒤 대운의 시작 나이.
        jiao: 교운일(만세력 정확 교운일, 없으면 대운 시작 근사일).
        prev_ganji, next_ganji: 앞·뒤 대운 간지.
        prev_element, next_element: 앞·뒤 대운 천간 오행.
        prev_set, next_set: 앞·뒤 대운 천간 묶음.
    """

    kind: str
    age: int
    jiao: date
    prev_ganji: str
    next_ganji: str
    prev_element: str
    next_element: str
    prev_set: str
    next_set: str

    @property
    def shift(self) -> str:
        """넘어감 표기 — 큰 경계는 묶음("土→金水"), 작은 경계는 오행("金→水")."""
        if self.kind == KIND_SET:
            return f"{self.prev_set}→{self.next_set}"
        return f"{self.prev_element}→{self.next_element}"


@dataclass(frozen=True)
class StemSegment:
    """같은 묶음의 대운이 이어지는 구간.

    Attributes:
        set_name: 묶음 이름(木火·土·金水).
        start_age: 구간 첫 대운의 시작 나이.
        end_age: 구간 마지막 나이(다음 구간 시작 나이 − 1). 대운표의 마지막 구간이면 None.
        start_date, end_date: 구간 첫 대운의 시작 근사일·마지막 대운의 끝 근사일.
        ganji: 구간에 든 대운 간지.
    """

    set_name: str
    start_age: int
    end_age: int | None
    start_date: date
    end_date: date
    ganji: tuple[str, ...]

    @property
    def label(self) -> str:
        """"31~50세 土(戊申·己酉)" 꼴."""
        ages = f"{self.start_age}~{self.end_age}세" if self.end_age is not None else (
            f"{self.start_age}세~"
        )
        return f"{ages} {self.set_name}({'·'.join(self.ganji)})"


def stem_boundaries(result: ManseV2Result) -> list[StemBoundary]:
    """대운표에서 천간 오행이 넘어가는 교운(큰 경계·작은 경계)을 시간순으로.

    월주 → 첫 대운의 넘어감은 싣지 않는다(월주는 운이 아니다 — 원문은 대운표를 나눈다).
    """
    lc = result.luck_cycles
    if lc is None:
        return []
    out: list[StemBoundary] = []
    table = lc.daewoon_table
    for prev, nxt in zip(table, table[1:], strict=False):
        kind = jiao_kind(str(prev.stem), str(nxt.stem))
        if kind == KIND_SAME:
            continue
        prev_el, next_el = STEM_ELEMENT_OF[str(prev.stem)], STEM_ELEMENT_OF[str(nxt.stem)]
        out.append(StemBoundary(
            kind=kind, age=int(nxt.start_age), jiao=jiao_date_of(result, nxt.approx_start_date),
            prev_ganji=str(prev.ganji), next_ganji=str(nxt.ganji),
            prev_element=prev_el, next_element=next_el,
            prev_set=ELEMENT_SET_OF[prev_el], next_set=ELEMENT_SET_OF[next_el],
        ))
    return out


def stem_segments(result: ManseV2Result) -> list[StemSegment]:
    """대운표를 같은 묶음끼리 이은 구간 목록(시간순)."""
    lc = result.luck_cycles
    if lc is None or not lc.daewoon_table:
        return []
    groups: list[list[Any]] = []
    for dw in lc.daewoon_table:
        if groups and stem_set_of(str(groups[-1][-1].stem)) == stem_set_of(str(dw.stem)):
            groups[-1].append(dw)
        else:
            groups.append([dw])
    out: list[StemSegment] = []
    for i, group in enumerate(groups):
        end_age = int(groups[i + 1][0].start_age) - 1 if i + 1 < len(groups) else None
        out.append(StemSegment(
            set_name=stem_set_of(str(group[0].stem)), start_age=int(group[0].start_age),
            end_age=end_age, start_date=group[0].approx_start_date,
            end_date=group[-1].approx_end_date, ganji=tuple(str(d.ganji) for d in group),
        ))
    return out


def jiao_kinds(result: ManseV2Result) -> dict[date, str]:
    """교운일 → 경계 종류(`set`·`element`·`same`) — 교운 가중 차등의 입력.

    첫 대운의 교운은 월주 천간에서 넘어오는 것으로 본다(첫 대운 천간은 월간의 앞·뒤 글자).
    교운일은 `daewoon_turn.jiao_date_of` 와 같은 값이다(정확 교운일, 없으면 근사일).
    """
    lc, pillars = result.luck_cycles, result.pillars
    if lc is None or not lc.daewoon_table:
        return {}
    out: dict[date, str] = {}
    prev_stem = str(pillars.month.stem) if pillars is not None else ""
    for dw in lc.daewoon_table:
        out[jiao_date_of(result, dw.approx_start_date)] = jiao_kind(prev_stem, str(dw.stem))
        prev_stem = str(dw.stem)
    return out


# ── 점수 — 교운 가중의 경계 종류별 차등 ──────────────────────────────────────


@dataclass(frozen=True)
class StemSetTransitionConfig:
    """교운 가중 차등 설정(사전 `event_engine/stem_set_transition.json`).

    Attributes:
        event_keys: 차등을 받는 사건 키(직업 전환 계열).
        alpha: 경계 종류 → 교운 가중 배율 강도(기본 교운 가중의 α 자리에 들어간다).
    """

    event_keys: frozenset[str]
    alpha: Mapping[str, float]


def load_transition_config(dictionaries_dir: Path | None = None) -> StemSetTransitionConfig | None:
    """교운 가중 차등 사전을 읽는다 — 파일이 없으면 None(차등 없음)."""
    path = (dictionaries_dir or _DICTS_DEFAULT) / _SCORE_REL
    if not path.exists():
        return None
    data = json.loads(path.read_text(encoding="utf-8"))
    return StemSetTransitionConfig(
        event_keys=frozenset(str(k) for k in data["event_keys"]),
        alpha={str(k): float(v) for k, v in data["alpha"].items()},
    )


def nearest_jiao_kind(target: date, kinds: Mapping[date, str]) -> str | None:
    """대상 날짜에 가장 가까운 교운의 경계 종류 — 교운이 없으면 None."""
    if not kinds:
        return None
    return kinds[min(kinds, key=lambda d: abs((d - target).days))]


def transition_alpha(
    config: StemSetTransitionConfig | None, event_key: str, kind: str | None,
) -> float | None:
    """그 사건 키·경계 종류에 쓸 교운 가중 α — 차등 대상이 아니면 None(기본 α 그대로)."""
    if config is None or kind is None or event_key not in config.event_keys:
        return None
    return config.alpha.get(kind)


# ── 서술 — 구간 블록 ─────────────────────────────────────────────────────────


@lru_cache(maxsize=4)
def _texts(dictionaries_dir: Path | None = None) -> dict[str, Any]:
    """문구 사전(프로세스 캐시)."""
    path = (dictionaries_dir or _DICTS_DEFAULT) / _TEXT_REL
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


def _boundary_cell(b: StemBoundary, names: Mapping[str, str]) -> str:
    """"51세 무렵(2023년, 대운 己酉→庚戌, 土→金水 · 큰 경계)" 꼴."""
    return (
        f"{b.age}세 무렵({b.jiao.year}년, 대운 {b.prev_ganji}→{b.next_ganji}, {b.shift} · "
        f"{names[b.kind]})"
    )


def _touches(b: StemBoundary, lo: date, hi: date) -> bool:
    """[lo, hi] 창이 그 경계의 교운 가중이 닿는 범위(앞뒤 약 3년)에 걸리는가."""
    nearest = min(max(b.jiao, lo), hi)
    return daewoon_transition_weight(nearest, [b.jiao]) >= DAEWOON_TRANSITION_MIN_WEIGHT


def stem_phase_lines(
    result: ManseV2Result,
    today: date,
    start_year: int | None = None,
    end_year: int | None = None,
    *,
    dictionaries_dir: Path | None = None,
) -> list[str]:
    """[대운 천간 오행 구간] 블록 — 구간 목록·지금 구간·지난 경계·다가오는 경계와 사전 문장.

    Args:
        result: 대운표가 있는 만세 결과.
        today: 기준일(지금 구간과 지난·다가오는 경계를 가른다).
        start_year, end_year: 질문·페이지 창(연, 양끝 포함). 주면 창에 닿는 경계에 표지를 붙인다.
        dictionaries_dir: 사전 루트(테스트용).

    Returns:
        머리말 + 줄 + 사용 규칙. 대운표가 없거나 구간이 하나뿐이고 경계도 없으면 빈 목록.
    """
    segments = stem_segments(result)
    bounds = [b for b in stem_boundaries(result) if b.age >= BOUNDARY_MIN_AGE]
    if not segments or not bounds:
        return []
    t = _texts(dictionaries_dir)["phase"]
    names: dict[str, str] = t["kind_names"]
    lines = [str(t["header"]), "- 구간: " + " → ".join(s.label for s in segments)]
    current = next((s for s in segments if s.start_date <= today < s.end_date), None)
    if current is not None:
        lines.append(f"- 지금: {current.label} 구간")
    lo = date(start_year, 1, 1) if start_year else None
    hi = date(end_year, 12, 31) if end_year else None
    mark = str(t["window_mark"])

    def cell(b: StemBoundary) -> str:
        text = _boundary_cell(b, names)
        return f"{text} {mark}" if lo and hi and _touches(b, lo, hi) else text

    past = [b for b in bounds if b.jiao <= today][-PAST_BOUNDARY_MAX:]
    upcoming = [b for b in bounds if b.jiao > today and b.age <= FUTURE_MAX_AGE]
    next_set = next((b for b in upcoming if b.kind == KIND_SET), None)
    next_el = next((b for b in upcoming if b.kind == KIND_ELEMENT), None)
    ahead = sorted((b for b in (next_set, next_el) if b is not None), key=lambda b: b.jiao)
    if past:
        lines.append("- 지난 경계: " + " / ".join(cell(b) for b in past))
    if ahead:
        lines.append("- 다가오는 경계: " + " / ".join(cell(b) for b in ahead))
    shown = {b.kind for b in (*past, *ahead)}
    if KIND_SET in shown:
        lines.append(f"- {names[KIND_SET]}: {t['set']}")
    if KIND_ELEMENT in shown:
        lines.append(f"- {names[KIND_ELEMENT]}: {t['element']}")
    lines.append(f"- {t['stay']} {t['hard']}")
    lines.append(str(t["rule"]))
    return lines


def touching_boundaries(
    result: ManseV2Result, start_year: int, end_year: int,
) -> list[StemBoundary]:
    """[start_year, end_year] 창에 교운 가중이 닿는(앞뒤 약 3년) 큰 경계·작은 경계."""
    lo, hi = date(start_year, 1, 1), date(end_year, 12, 31)
    return [
        b for b in stem_boundaries(result) if b.age >= BOUNDARY_MIN_AGE and _touches(b, lo, hi)
    ]


def stem_phase_entry_line(
    result: ManseV2Result, daewoon_ganji: str, *, dictionaries_dir: Path | None = None,
) -> str | None:
    """대운 한 페이지용 한 줄 — 그 대운이 큰 경계·작은 경계로 들어서는 대운일 때만.

    Args:
        result: 대운표가 있는 만세 결과.
        daewoon_ganji: 페이지의 대운 간지.
        dictionaries_dir: 사전 루트(테스트용).

    Returns:
        "- 대운 천간 오행 구간: 51세 무렵(…) — …" 한 줄, 경계로 들어서는 대운이 아니면 None.
    """
    t = _texts(dictionaries_dir)["phase"]
    for b in stem_boundaries(result):
        if b.next_ganji == daewoon_ganji and b.age >= BOUNDARY_MIN_AGE:
            return f"- {t['entry_label']}: {_boundary_cell(b, t['kind_names'])} — {t[b.kind]}"
    return None


# ── 서술 — 월간·시간 글자 블록 ───────────────────────────────────────────────


@dataclass(frozen=True)
class GlyphWindow:
    """木·水 천간이 대운 천간으로 드는 구간 1칸."""

    ganji: str
    start_age: int
    start_year: int
    end_year: int
    current: bool

    @property
    def label(self) -> str:
        """"대운 壬子(71세~, 2043–2053년)" 꼴 — 지금 대운이면 '지금' 표지.

        연도는 명식 머리말의 대운 줄("대운 乙亥 (2018–2028, 33–42세 …)")과 같은 표기다 — 끝 해를
        한 해 줄여 적으면 LLM 이 두 표기 가운데 하나를 골라 답의 연도가 달라진다(2026-12-28 실답).
        """
        head = "지금 대운" if self.current else "대운"
        return f"{head} {self.ganji}({self.start_age}세~, {self.start_year}–{self.end_year}년)"


@dataclass(frozen=True)
class GlyphFacts:
    """월간·시간의 木·水 천간 판정과 그 글자가 드는 대운.

    Attributes:
        tier: `both`(양쪽) · `one`(한쪽) · `none`(없음).
        spots: 근거 자리 — "월간 甲"·"시간 癸".
        hour_known: 시간(時干)을 확인했는가(출생시간 미상이면 False).
        windows: 지금부터의 '그 글자가 대운 천간으로 드는 구간'(지금 대운 포함, 상한 적용).
        current: 지금 대운 천간이 그 글자인가.
    """

    tier: str
    spots: tuple[str, ...]
    hour_known: bool
    windows: tuple[GlyphWindow, ...]
    current: bool


def tool_glyph_facts(result: ManseV2Result, today: date) -> GlyphFacts | None:
    """월간·시간 글자 판정 — 명식이 없으면 None."""
    pillars = result.pillars
    if pillars is None:
        return None
    spots: list[str] = []
    month_stem = str(pillars.month.stem)
    if month_stem in TOOL_STEMS:
        spots.append(f"월간 {month_stem}")
    hour_known = pillars.hour is not None
    if pillars.hour is not None and str(pillars.hour.stem) in TOOL_STEMS:
        spots.append(f"시간 {pillars.hour.stem}")
    tier = "both" if len(spots) == 2 else ("one" if spots else "none")
    windows: list[GlyphWindow] = []
    lc = result.luck_cycles
    for dw in (lc.daewoon_table if lc is not None else []):
        if dw.approx_end_date <= today or str(dw.stem) not in TOOL_STEMS:
            continue
        current = dw.approx_start_date <= today
        if not current and int(dw.start_age) > FUTURE_MAX_AGE:
            continue
        windows.append(GlyphWindow(
            ganji=str(dw.ganji), start_age=int(dw.start_age),
            start_year=dw.approx_start_date.year, end_year=dw.approx_end_date.year,
            current=current,
        ))
    windows = windows[:GLYPH_WINDOW_MAX]
    return GlyphFacts(
        tier=tier, spots=tuple(spots), hour_known=hour_known, windows=tuple(windows),
        current=any(w.current for w in windows),
    )


def tool_glyph_lines(
    result: ManseV2Result,
    today: date,
    *,
    asked: bool,
    tiers: Collection[str] | None = None,
    period: bool = True,
    dictionaries_dir: Path | None = None,
) -> list[str]:
    """[월간·시간 글자 관점] 블록 — 실을 줄이 없으면 빈 목록.

    Args:
        result: 대상 명식.
        today: 기준일(그 글자가 드는 대운을 지금부터 센다).
        asked: AI를 직접 물은 질문인가. 참이면 한쪽·없음까지 답한다(없음 = '이 관점으로 짚이는
            자리는 없다' 한 줄 — 부적합 판정이 아니다). 거짓이면(일반 직업 분야 질문·리포트)
            양쪽일 때만 싣는다(데굴님 결정 2).
        tiers: 싣는 등급을 직접 지정(테스트·특수 자리용). 주면 asked 보다 우선한다.
        period: 그 글자가 대운 천간으로 드는 때 줄을 싣는가 — 원국 전용 섹션이면 False.
        dictionaries_dir: 사전 루트(테스트용).

    Returns:
        머리말 + 판정 줄 + (시간 미확정 줄) + 그 글자가 드는 대운 줄 + 사용 규칙.
    """
    facts = tool_glyph_facts(result, today)
    if facts is None:
        return []
    allowed = set(tiers) if tiers is not None else ({"both", "one", "none"} if asked else {"both"})
    if facts.tier not in allowed:
        return []
    t = _texts(dictionaries_dir)["glyph"]
    lines = [str(t["header"])]
    if facts.tier == "none":
        lines.append(f"- {t['none'] if facts.hour_known else t['none_hour_unknown']}")
    else:
        lines.append(
            f"- {' · '.join(facts.spots)} — {t['tier_names'][facts.tier]}: {t[facts.tier]} "
            f"챙길 것: {t['action']}"
        )
    if not facts.hour_known and facts.tier != "none":
        lines.append(f"- {t['hour_unknown']}")
    if period and facts.windows:
        if facts.tier == "none":
            key = "turn_luck_only"
        else:
            key = "turn_now" if facts.current else "turn"
        lines.append(
            f"- {t['turn_label']}: " + " · ".join(w.label for w in facts.windows) + f" — {t[key]}"
        )
    lines.append(str(t["rule"]))
    return lines


__all__ = [
    "BOUNDARY_MIN_AGE", "ELEMENT_SET_OF", "FUTURE_MAX_AGE", "KIND_ELEMENT", "KIND_SAME", "KIND_SET",
    "STEM_ELEMENT_OF", "TOOL_STEMS", "GlyphFacts", "GlyphWindow", "StemBoundary", "StemSegment",
    "StemSetTransitionConfig", "jiao_kind", "jiao_kinds", "load_transition_config",
    "nearest_jiao_kind", "stem_boundaries", "stem_phase_entry_line", "stem_phase_lines",
    "stem_segments", "stem_set_of", "tool_glyph_facts", "tool_glyph_lines", "touching_boundaries",
    "transition_alpha",
]
