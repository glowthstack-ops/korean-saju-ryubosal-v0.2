"""결혼 결정 안정 창 — 운의 지지가 일지(배우자 자리)를 충하는 세운 해·대운 기간(2026-12-29).

배경(doc/v2_2/EXTERNAL_TEXT_GAP_MARRIAGE_DECISION.md): 결혼운 강의의 요지는 "결혼 결정은 상대의
조건보다 내 일지가 흔들리지 않는 때인가를 본다"였다. 종전 엔진은 일지 충을 여러 곳에서 탐지했지만
①이 명식의 일지를 충하는 글자와 그 해를 계산해 주는 줄이 없었고 ②대운의 일지 충은 기혼·부부 맥락
블록에만 있었으며 ③큰 결정 지시문은 일지 충을 입력으로 받지 않아 충 해에도 "미룰 불리 근거 없음"
으로 안내했다.

판정(순수 함수):
- **충 글자** = 일지와 六冲을 이루는 지지 하나.
- **세운 충 해** = 본 기간의 해 가운데 연지가 충 글자인 해(입춘 기준 세운 연도).
- **대운 충** = 본 기간과 겹치는 대운 가운데 지지가 충 글자인 대운(10년).
- 등급(해 단위): 대운+세운 겹침 / 세운 충 / 대운 충 배경 / 없음.

데굴님 결정(2026-12-29): 대운 충은 10년 배경으로만 알린다 — '서두르지 말라'는 권고는 세운 충 해
(대운과 겹치는 해 포함)에만 붙인다(만 25~39세에 대운 충이 걸치는 명식이 20.3%).

서술 전용이다. 사건 점수·선별에 관여하지 않는다 — 일지 충은 종전대로 관계 사건의 신호이고, 이
층은 '인연이 들어오는 신호'와 '굳히는 결정'을 나눠 읽게 한다. 일주가 확정되지 않은 명식(경계 당일의
시간 미상)은 판정하지 않는다. 문구는 사전 `interpretations/marriage_decision_text.json` 에서 고른다.
"""

from __future__ import annotations

import json
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from saju_manse_core.calendar.sexagenary_cycle import year_ganzi
from saju_shared_types.constants import BRANCH_CLASHES, BRANCH_ELEMENT, CONTROLS
from saju_shared_types.enums import Branch
from saju_shared_types.manse_result import ManseV2Result

from .pattern_transit import daewoon_ganji_by_year

_DICT_PATH = (
    Path(__file__).resolve().parents[3]
    / "dictionaries" / "interpretations" / "marriage_decision_text.json"
)

#: 사전 id 정확 커버리지(lint 가 대조한다).
MARRIAGE_DECISION_TEXT_IDS: tuple[str, ...] = (
    "header", "pair_water_fire", "pair_wood_metal", "pair_earth", "struck",
    "grade_overlap", "grade_sewoon", "grade_daewoon", "grade_none", "cand_overlap",
    "advice_after", "advice_rush", "advice_virtue", "rule", "reason",
    "pair_header", "pair_one", "pair_both", "pair_none", "pair_rule", "daewoon_tag",
)
#: 채팅에서 올해부터 앞으로 보는 해 수(올해 포함) — 결혼 결정 질문의 지평(6개월 + 5년)과 같다.
LOOKAHEAD_YEARS = 6
#: 충 쌍 → 결 문구 id.
_PAIR_KIND: dict[frozenset[str], str] = {
    frozenset({"子", "午"}): "pair_water_fire", frozenset({"巳", "亥"}): "pair_water_fire",
    frozenset({"卯", "酉"}): "pair_wood_metal", frozenset({"寅", "申"}): "pair_wood_metal",
    frozenset({"辰", "戌"}): "pair_earth", frozenset({"丑", "未"}): "pair_earth",
}

# ── 질문 표지 ────────────────────────────────────────────────────────────────────
_MARRIAGE_RE = re.compile(
    r"결혼|혼인|재혼|청혼|프러포즈|프로포즈|상견례|예식|약혼|"
    r"(?<![가-힣])식을?\s*올[리려]|살림을?\s*합[치쳐]"
)
#: 이미 결혼한 사람의 질문 표지 — 부부 맥락 블록(`marital_counsel`)이 맡는다.
_MARRIED_RE = re.compile(
    r"결혼\s*생활|결혼한(?!다)|결혼했(?!으면)|결혼하고\s*(?:나서|부터|나니)|결혼\s*(?:후|뒤)(?:에|로|부터)|"
    r"결혼\s*\d+\s*년\s*차|신혼|이혼|별거|파혼|졸혼"
)
_VIRTUE_RE = re.compile(r"배우자\s*(?:덕|복)|남편\s*(?:덕|복)|아내\s*(?:덕|복)|처\s*복|처덕")


def is_marriage_decision_question(question: str) -> bool:
    """결혼을 할지·언제 할지를 묻는 질문인가(문자열 표지 — 질문 분류에 기대지 않는다).

    이미 결혼한 사람의 질문 표지(결혼 생활·이혼·별거 …)가 있으면 아니다.
    """
    return bool(_MARRIAGE_RE.search(question)) and not _MARRIED_RE.search(question)


def asks_spouse_virtue(question: str) -> bool:
    """배우자 덕·복을 물은 질문인가."""
    return bool(_VIRTUE_RE.search(question))


# ── 판정 ────────────────────────────────────────────────────────────────────────
@dataclass(frozen=True)
class ClashYear:
    """세운이 일지를 충하는 해 하나."""

    year: int
    ganji: str
    daewoon_too: bool  # 그 해의 대운 지지도 일지를 충하는가

    @property
    def label(self) -> str:
        return f"{self.year}년 {self.ganji}"


@dataclass(frozen=True)
class ClashDaewoon:
    """지지가 일지를 충하는 대운 하나(본 기간과 겹치는 것)."""

    start: int
    end: int
    ganji: str

    @property
    def label(self) -> str:
        return f"{self.start}~{self.end} {self.ganji}"


@dataclass(frozen=True)
class DecisionWindow:
    """한 명식의 결혼 결정 안정 창.

    Attributes:
        day_branch: 일지.
        clash_branch: 일지를 충하는 글자.
        years: 본 해(오름차순).
        sewoon: 그 가운데 세운이 일지를 충하는 해.
        daewoon: 본 해와 겹치는 대운 가운데 지지가 일지를 충하는 대운.
        daewoon_years: 본 해 가운데 충 대운에 속하는 해.
        next_year: 본 해 뒤에 오는 첫 세운 충 해.
    """

    day_branch: str
    clash_branch: str
    years: tuple[int, ...]
    sewoon: tuple[ClashYear, ...]
    daewoon: tuple[ClashDaewoon, ...]
    daewoon_years: frozenset[int]
    next_year: int

    @property
    def overlap(self) -> tuple[ClashYear, ...]:
        """대운과 세운이 함께 충하는 해."""
        return tuple(c for c in self.sewoon if c.daewoon_too)

    @property
    def sewoon_only(self) -> tuple[ClashYear, ...]:
        """세운만 충하는 해."""
        return tuple(c for c in self.sewoon if not c.daewoon_too)

    @property
    def sewoon_years(self) -> frozenset[int]:
        return frozenset(c.year for c in self.sewoon)


def clash_of(branch: str) -> str | None:
    """그 지지와 六冲을 이루는 지지 — 지지가 아니면 None."""
    try:
        me = Branch(branch)
    except ValueError:
        return None
    for pair in BRANCH_CLASHES:
        if me in pair:
            other = next(b for b in pair if b is not me)
            return str(other.value)
    return None


def _day_branch(result: ManseV2Result) -> str | None:
    """확정된 일지 — 기둥이 없거나 일주가 갈리는 명식(경계 당일·시간 미상)이면 None."""
    p = result.pillars
    if p is None:
        return None
    hu = result.hour_unknown
    if hu is not None and "day_master" in (hu.unconfirmed or []):
        return None
    return str(p.day.branch)


def decision_window(result: ManseV2Result, years: Iterable[int]) -> DecisionWindow | None:
    """본 해들에 대한 결혼 결정 안정 창 — 판정할 수 없으면 None.

    Args:
        result: 대상 명식(일지·대운 표).
        years: 볼 세운 연도(입춘 기준). 중복·순서는 정리한다.

    Returns:
        판정 결과. 일지가 확정되지 않았거나 볼 해가 없으면 None.
    """
    day = _day_branch(result)
    picked = tuple(sorted(set(years)))
    if day is None or not picked:
        return None
    clash = clash_of(day)
    if clash is None:
        return None
    dw_by_year = daewoon_ganji_by_year(result)
    dw_years = frozenset(
        y for y in picked if len(dw_by_year.get(y, "")) == 2 and dw_by_year[y][1] == clash
    )
    sewoon: list[ClashYear] = []
    for y in picked:
        stem, branch = year_ganzi(y)
        if str(branch.value) == clash:
            sewoon.append(ClashYear(y, f"{stem.value}{branch.value}", y in dw_years))
    daewoon: list[ClashDaewoon] = []
    table = result.luck_cycles.daewoon_table if result.luck_cycles is not None else []
    for d in table:
        if len(d.ganji) != 2 or d.ganji[1] != clash:
            continue
        # 끝 해는 다음 대운의 시작 해라 뺀다(`daewoon_ganji_by_year` 와 같은 규칙).
        start, end = d.approx_start_date.year, d.approx_end_date.year - 1
        if any(start <= y <= end for y in picked):
            daewoon.append(ClashDaewoon(start, end, d.ganji))
    nxt = picked[-1] + 1
    while str(year_ganzi(nxt)[1].value) != clash:
        nxt += 1
    return DecisionWindow(
        day_branch=day, clash_branch=clash, years=picked, sewoon=tuple(sewoon),
        daewoon=tuple(daewoon), daewoon_years=dw_years, next_year=nxt,
    )


@lru_cache(maxsize=1)
def _texts() -> dict[str, str]:
    data = json.loads(_DICT_PATH.read_text(encoding="utf-8"))
    return {str(it["id"]): str(it["text"]) for it in data["items"]}


def _years_ko(items: Sequence[ClashYear]) -> str:
    return "·".join(c.label for c in items)


def _pair_line(win: DecisionWindow, t: dict[str, str]) -> str:
    """충의 결 한 줄 — 쌍의 결 + (운이 일지를 극하는 방향이면) 체감 구절."""
    text = t[_PAIR_KIND[frozenset({win.day_branch, win.clash_branch})]]
    day_el = BRANCH_ELEMENT[Branch(win.day_branch)]
    luck_el = BRANCH_ELEMENT[Branch(win.clash_branch)]
    if CONTROLS[luck_el] == day_el:
        text += " " + t["struck"].format(luck_el=str(luck_el), day_el=str(day_el))
    return f"- 충의 결: {text}"


def _grade_lines(win: DecisionWindow, t: dict[str, str]) -> list[str]:
    """등급 줄 — 겹침 → 세운 → 대운 배경 → 없음."""
    lines: list[str] = []
    if win.overlap:
        lines.append("- " + t["grade_overlap"].format(years=_years_ko(win.overlap)))
    if win.sewoon_only:
        lines.append("- " + t["grade_sewoon"].format(years=_years_ko(win.sewoon_only)))
    for d in win.daewoon:
        clear = [
            y for y in win.years if d.start <= y <= d.end and y not in win.sewoon_years
        ]
        clear_ko = "·".join(str(y) for y in clear) + "년" if clear else "그 밖의 해"
        lines.append("- " + t["grade_daewoon"].format(span=d.label, clear=clear_ko))
    if not win.sewoon and not win.daewoon:
        lines.append("- " + t["grade_none"].format(next=f"{win.next_year}년"))
    return lines


def decision_window_block(
    result: ManseV2Result,
    years: Iterable[int],
    *,
    cand_years: Iterable[int] = (),
    virtue: bool = False,
) -> list[str]:
    """결혼 결정 안정 창 블록(채팅 말미·리포트 관계 기간 섹션 공용) — 판정할 수 없으면 빈 목록.

    Args:
        result: 대상 명식.
        years: 볼 세운 연도.
        cand_years: 결혼·인연 신호 후보가 있는 해 — 세운 충 해와 겹치면 읽는 법 줄을 더한다.
        virtue: 배우자 덕을 물은 질문이면 그 문구를 더한다.

    Returns:
        머리말 + 충의 결 + 본 기간 + 등급 줄 + (후보 대조) + (함께 전할 말) + 사용 규칙.
    """
    win = decision_window(result, years)
    if win is None:
        return []
    t = _texts()
    lines = [
        t["header"].format(day=win.day_branch, clash=win.clash_branch),
        _pair_line(win, t),
        f"- 본 기간: {win.years[0]}~{win.years[-1]}년(세운은 입춘 기준)",
        *_grade_lines(win, t),
    ]
    hit = [c for c in win.sewoon if c.year in set(cand_years)]
    if hit:
        lines.append("- " + t["cand_overlap"].format(years=_years_ko(hit)))
    advice: list[str] = []
    if win.sewoon:
        advice += [t["advice_after"], t["advice_rush"]]
    if virtue:
        advice.append(t["advice_virtue"])
    if advice:
        lines.append("- 함께 전할 말(해당하는 것만 한두 문장): " + " / ".join(advice))
    lines.append(t["rule"])
    return lines


def decision_years(
    now_year: int,
    question_years: Sequence[int] | None = None,
    cand_years: Iterable[int] = (),
) -> list[int]:
    """채팅에서 볼 세운 연도 — 올해부터 `LOOKAHEAD_YEARS` 해, 질문·후보가 더 먼 해면 거기까지.

    사이를 비우지 않는다(블록의 '본 기간'이 처음~끝으로 적히므로 그 사이 해를 모두 판정한다).
    지난 해는 보지 않고, 길이는 12해(지지 한 바퀴)를 넘기지 않는다 — 한 바퀴 안에 충 해는 한 번이다.

    Args:
        now_year: 올해 세운 연도(입춘 기준).
        question_years: 질문이 가리킨 해(없으면 None).
        cand_years: 결혼·인연 신호 후보의 해.
    """
    last = now_year + LOOKAHEAD_YEARS - 1
    for y in (*(question_years or ()), *cand_years):
        last = max(last, y)
    return list(range(now_year, min(last, now_year + 11) + 1))


def clash_reason(result: ManseV2Result, target_years: Iterable[int]) -> str | None:
    """질문이 가리키는 해에 세운 충 해가 들어 있으면 큰 결정 지시문에 더할 불리 근거 — 없으면 None.

    대운 충은 배경이라 근거로 올리지 않는다(데굴님 결정 2026-12-29).

    Args:
        result: 대상 명식.
        target_years: 질문이 가리키는 세운 연도(시점이 없으면 올해와 내년).
    """
    win = decision_window(result, target_years)
    if win is None or not win.sewoon:
        return None
    return _texts()["reason"].format(years=_years_ko(win.sewoon))


def _person_line(label: str, win: DecisionWindow) -> str:
    sewoon = _years_ko(win.sewoon) if win.sewoon else "없음"
    daewoon = "·".join(d.label for d in win.daewoon) + " 대운" if win.daewoon else "없음"
    return (
        f"- {label}: 일지 {win.day_branch} ← 충하는 글자 {win.clash_branch} · "
        f"세운 충 해 {sewoon} · 대운 충 {daewoon}(10년 배경)"
    )


def pair_decision_window_block(
    result_a: ManseV2Result,
    result_b: ManseV2Result,
    years: Iterable[int],
    label_a: str = "본인",
    label_b: str = "상대",
) -> list[str]:
    """두 사람의 결혼 결정 안정 창(로맨스 관계 궁합용) — 한쪽이라도 판정할 수 없으면 빈 목록.

    Args:
        result_a, result_b: 두 사람의 만세 결과.
        years: 볼 세운 연도.
        label_a, label_b: 두 사람의 호칭.

    Returns:
        머리말 + 사람별 줄 + 해별 읽는 법(한 사람만 / 둘 다 / 없음) + 사용 규칙.
    """
    picked = tuple(sorted(set(years)))
    wa, wb = decision_window(result_a, picked), decision_window(result_b, picked)
    if wa is None or wb is None:
        return []
    t = _texts()
    lines = [t["pair_header"], _person_line(label_a, wa), _person_line(label_b, wb)]
    both = sorted(wa.sewoon_years & wb.sewoon_years)
    one = sorted(wa.sewoon_years ^ wb.sewoon_years)
    if one:
        named = "·".join(
            f"{y}년({label_a if y in wa.sewoon_years else label_b})" for y in one
        )
        lines.append("- " + t["pair_one"].format(years=named))
    if both:
        lines.append("- " + t["pair_both"].format(years="·".join(f"{y}년" for y in both)))
    if not one and not both:
        lines.append("- " + t["pair_none"])
    lines.append(t["pair_rule"])
    return lines


def daewoon_clash_tag_for(day_branch: str | None, ganji: str) -> str:
    """대운표 꼬리(일지를 직접 받는 꼴 — 채팅 간지달력용) — 그 대운의 지지가 일지를 충하면 문구.

    Args:
        day_branch: 확정된 일지(확정되지 않았으면 None).
        ganji: 대운 간지.
    """
    if not day_branch or len(ganji) != 2 or clash_of(day_branch) != ganji[1]:
        return ""
    return _texts()["daewoon_tag"]


def daewoon_clash_tag(result: ManseV2Result, ganji: str) -> str:
    """대운표 꼬리 — 그 대운의 지지가 일지를 충하면 문구, 아니면 빈 문자열.

    배우자성 대운 라벨("결혼·이성 인연이 본격 거론되는 10년")이 붙는 대운에 함께 단다 — 같은
    대운이 일지를 충해도 긍정 라벨만 실리던 공백을 메운다.
    """
    return daewoon_clash_tag_for(_day_branch(result), ganji)


def has_sewoon_clash(result: ManseV2Result, years: Iterable[int]) -> bool:
    """본 해 가운데 세운이 일지를 충하는 해가 있는가(판정할 수 없으면 거짓)."""
    win = decision_window(result, years)
    return win is not None and bool(win.sewoon)


__all__ = [
    "LOOKAHEAD_YEARS", "MARRIAGE_DECISION_TEXT_IDS", "ClashDaewoon", "ClashYear",
    "DecisionWindow", "asks_spouse_virtue", "clash_of", "clash_reason", "daewoon_clash_tag",
    "daewoon_clash_tag_for", "decision_window", "decision_window_block", "decision_years",
    "has_sewoon_clash", "is_marriage_decision_question",
    "pair_decision_window_block",
]
