"""횡재 조건 대조 — 원국이 갖춘 조건과 그 조건이 서는 대운·세운 (서술 전용, 2026-12-20 데굴님 승인).

배경: 외부 강의('로또 사주') 대조(`doc/v2_2/EXTERNAL_TEXT_GAP_LOTTO_LECTURE.md`). 엔진에는 원국
횡재 그릇(`wealth_capacity`)·운 발동·일진 라벨(`windfall_lens`)이 있었지만 ① 재성을 편재와 정재로
가르지 않았고 ② 편인을 보지 않았으며 ③ 신약 명식의 '감당 조건이 서는 대운'을 대운 단위로 적지
않았고 ④ 재성 글자의 충·형을 횡재의 주의로 적지 않았다. 이 모듈은 그 네 가지를 한 블록으로 묶는다.

확정 규칙:
- **원국 조건 셋**: ① 일간의 감당(`windfall_lens.body_side` — 신강 쪽 = 갖춤, 신약 쪽 = 대운의
  받침을 본다) ② 편재(천간·지지 본기·지장간 어디든 있으면 갖춤, 정재만 있으면 '꾸준히 쌓는 재물'
  쪽) ③ 편인(천간·지지 본기·지장간 어디든 있으면 갖춤).
- **감당 대운(신약 쪽만)**: 대운 천간·지지 본기의 십성이 인성·비겁이면 받침이 드는 대운이다.
  질문이 다루는 해의 대운에 받침이 없으면 받침이 드는 다음 대운을 한 줄로 알린다.
- **받침 세운(신약 쪽만, 2026-12-31 보수)**: 세운 천간·지지 본기의 십성이 **모두** 인성·비겁인
  해에는 세운 줄에 '받침' 조각을 붙인다. 받침 표기는 대운 줄과 달별 줄에는 있었고 세운 줄에만
  없어, 신약 명식에 일간을 받치는 해가 블록에 보이지 않았다. 유입 표지(편재·식신)와는 따로 적고,
  하나만 받치는 해는 싣지 않는다(무작위 2,000 명식에서 신약 쪽 명식의 해 가운데 54.6% — 둘 다
  받치는 해는 23.9%). 그 해에 재성의 충·형(주의)이 걸리면 받침을 싣지 않는다 — 주의가 앞선다.
- **유입(대운·세운)**: 편재 = 횡재 유입 표지. 식신 = 원국 편재로 이어지는 징검다리(원국에 편재가
  있을 때만 적는다).
- **계기**: 재성국 삼합이 운의 참여로 완성(`wealth_capacity.detect_wealth_activations` 의 '재성국
  완성'과 같은 조건) / 인성 세운 천간이 원국 재성 천간과 천간합(`yearly_ten_god_signals` 규칙 ③과
  같은 조건).
- **주의**: 재성 글자(편재·정재)의 충·형 — 원국 안, 운과 원국 사이, 대운과 세운 사이. 천간은
  천간충, 지지는 육충과 형(삼형의 두 글자 쌍·子卯). 일간이 재성 천간을 극하는 것은 재성의 정의라
  세지 않는다.
- 채택하지 않은 것: 자형(같은 글자가 오는 해는 재성 유입과 겹친다), 재성의 육합·겁재와의 천간합
  (강의에 세부가 없다), 복성귀인(판정 표가 자료마다 다르다 — 보류), 점수·택일 반영.

- **12신살 관점의 로또 풀이(2026-12-24 데굴님 제공 풀이)**: 일지 기준 천살 대운·반안살 방향·
  망신 달은 `windfall_sinsal` 이 판정해 규칙 줄 뒤에 따로 붙는다. 달별 대조 줄에는 표지만 붙고
  달 등급은 그대로다(편재 = 유입 표지 원칙과 다른 관점이라 합산하지 않는다).

순수 함수다. 점수·사건 선발·택일·길흉 판정에 관여하지 않는다. 시주 미상이면 판정하지 않는다.
문구는 사전 `interpretations/windfall_condition_text.json` 에서 고르기만 한다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from itertools import combinations
from pathlib import Path

from saju_shared_types.constants import (
    BRANCH_CLASHES,
    PUNISHMENT_MUTUAL,
    PUNISHMENT_TRIPLES,
    STEM_CLASHES,
    STEM_COMBINATIONS,
    STEM_ELEMENT,
    THREE_HARMONY,
    main_hidden_stem,
    ten_god,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.luck import DaewoonItem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.pillars import FourPillarsResult
from saju_shared_types.windfall_condition import (
    WindfallConditionNatal,
    WindfallMonthGrade,
    WindfallMonthLine,
    WindfallRoleClass,
    WindfallSupport,
)

from . import period_v2_config
from .storage_gates import _POS_BRANCH_KO, _POS_STEM_KO, _Chart
from .wealth_storage import _year_ganji, wealth_element_of
from .windfall_lens import BODY_WEAK, body_side
from .windfall_sinsal import MONTH_MARK as SINSAL_MONTH_MARK
from .windfall_sinsal import windfall_sinsal_lines, windfall_sinsal_view

_TEXT_PATH = (
    Path(__file__).resolve().parents[3]
    / "dictionaries"
    / "interpretations"
    / "windfall_condition_text.json"
)

_POS: tuple[str, ...] = ("year", "month", "day", "hour")
_PYEONJAE = "편재"
_JEONGJAE = "정재"
_PYEONIN = "편인"
_JEONGIN = "정인"
_SIKSIN = "식신"
_WEALTH_GODS: frozenset[str] = frozenset({_PYEONJAE, _JEONGJAE})
_RESOURCE_GODS: frozenset[str] = frozenset({_PYEONIN, _JEONGIN})
#: 일간을 받치는 십성(인성·비겁) — 신약 명식의 감당 조건.
_SUPPORT_GODS: frozenset[str] = frozenset({"비견", "겁재", _PYEONIN, _JEONGIN})
#: 형으로 세는 지지 쌍 — 삼형의 두 글자 쌍과 子卯. 육충과 겹치는 쌍(寅申·丑未)은 충으로 적는다.
_PUNISH_PAIRS: frozenset[frozenset[Branch]] = frozenset(
    {frozenset(pair) for triple in PUNISHMENT_TRIPLES for pair in combinations(sorted(triple), 2)}
    | set(PUNISHMENT_MUTUAL)
) - frozenset(BRANCH_CLASHES)
#: 재성이 土인 甲·乙 일간에서 재성 지지끼리의 충 — 창고 충과 같은 쌍이다.
_EARTH_CLASH: frozenset[frozenset[str]] = frozenset(
    {frozenset({"辰", "戌"}), frozenset({"丑", "未"})}
)
#: 작용 줄을 내는 해의 상한(재물 창고 층과 같다).
MAX_YEARS = 6
#: 채팅 횡재 질문의 해 상한 — 횡재 '몇 년도' 지평(10년, `horizon.YEAR_WHEN_WINDFALL_SPAN_YEARS`)과
#: 같다(2026-12-21). 줄은 할 말(유입·계기·주의)이 있는 해에만 나므로 10해를 봐도 길어지지 않는다.
CHAT_MAX_YEARS = 10
#: 받침이 드는 다음 대운을 알리는 나이 상한(대운 시작 나이).
_NEXT_SUPPORT_MAX_AGE = 80
#: 블록 머리말 표지 — 같은 블록이 이미 실렸는지 호출부가 판별하는 데 쓴다.
HEADER_MARK = "[횡재 조건 대조 —"
#: 달별 대조 줄을 내는 달의 상한(12개월 롤링 창 + 경계 한 달).
MAX_MONTHS = 13
#: 달 고르기 줄의 표지 — 달을 묻는 횡재 질문에서 엔진이 정한 달 등급 요약.
MONTH_PICK_MARK = "달 고르기(엔진 확정):"
_BAD_STEM_ROLES: frozenset[str] = frozenset({"기신", "구신"})
_GRADE_KO: dict[str, str] = {"recommended": "[추천]", "fair": "[무난]", "caution": "[주의]"}
_SUPPORT_SEAT: dict[str, WindfallSupport] = {
    "dw_support_both": "both", "dw_support_stem": "stem",
    "dw_support_branch": "branch", "dw_support_none": "none",
}


@lru_cache(maxsize=2)
def load_windfall_condition_text(path: Path = _TEXT_PATH) -> dict[str, str]:
    """`windfall_condition_text.json` → id → 문구(캐시). 스키마·린트는 dictionaries.py."""
    doc = json.loads(path.read_text("utf-8"))
    return {str(it["id"]): str(it["text"]) for it in doc["items"]}


@dataclass(frozen=True)
class _Glyph:
    """충·형 대조에 쓰는 글자 하나 — 어느 층의 어느 자리인지와 일간 기준 십성."""

    label: str  # '원국 연지'·'대운 천간'·'세운 지지'
    glyph: str
    god: str
    is_stem: bool

    def shown(self, with_god: bool) -> str:
        """'원국 연지 亥(편재)' 꼴 표기."""
        base = f"{self.label} {self.glyph}"
        return f"{base}({self.god})" if with_god else base


def _stem_god(day_master: str, stem: str) -> str:
    """일간 기준 천간의 십성(한글)."""
    return str(ten_god(Stem(day_master), Stem(stem)).value)


def _branch_god(day_master: str, branch: str) -> str:
    """일간 기준 지지 본기의 십성(한글)."""
    return str(ten_god(Stem(day_master), main_hidden_stem(Branch(branch))).value)


def _seats(pillars: FourPillarsResult, god: str) -> tuple[list[str], list[str]]:
    """그 십성이 원국에 놓인 자리 — (천간·지지 본기, 지장간[본기 제외])."""
    surface: list[str] = []
    hidden: list[str] = []
    for pos in _POS:
        p = getattr(pillars, pos)
        if p.stem_ten_god == god:  # 일간 자리는 십성이 '일간'이라 걸리지 않는다
            surface.append(f"{_POS_STEM_KO[pos]} {p.stem}")
    for pos in _POS:
        p = getattr(pillars, pos)
        if p.branch_main_ten_god == god:
            surface.append(f"{_POS_BRANCH_KO[pos]} {p.branch}")
        hidden += [
            f"{_POS_BRANCH_KO[pos]} {p.branch} 지장간 {h.stem}"
            for h in p.hidden_stems if h.type != "main" and h.ten_god == god
        ]
    return surface, hidden


def _natal_glyphs(pillars: FourPillarsResult) -> list[_Glyph]:
    """원국의 천간(일간 제외)·지지 글자 — 일간이 재성 천간을 극하는 것은 재성의 정의라 뺀다."""
    out: list[_Glyph] = []
    for pos in _POS:
        p = getattr(pillars, pos)
        if pos != "day":
            out.append(_Glyph(f"원국 {_POS_STEM_KO[pos]}", p.stem, p.stem_ten_god, True))
        out.append(_Glyph(f"원국 {_POS_BRANCH_KO[pos]}", p.branch, p.branch_main_ten_god, False))
    return out


def _luck_glyphs(day_master: str, layer: str, ganji: str) -> list[_Glyph]:
    """운 기둥 하나의 천간·지지 글자."""
    return [
        _Glyph(f"{layer} 천간", ganji[0], _stem_god(day_master, ganji[0]), True),
        _Glyph(f"{layer} 지지", ganji[1], _branch_god(day_master, ganji[1]), False),
    ]


def _relation(a: _Glyph, b: _Glyph) -> str | None:
    """두 글자의 관계 — '충'·'형' 또는 None(천간은 천간충, 지지는 육충·형)."""
    if a.is_stem != b.is_stem or a.glyph == b.glyph:
        return None
    if a.is_stem:
        return "충" if frozenset({a.glyph, b.glyph}) in STEM_CLASHES else None
    pair = frozenset({Branch(a.glyph), Branch(b.glyph)})
    if pair in BRANCH_CLASHES:
        return "충"
    return "형" if pair in _PUNISH_PAIRS else None


def _conflicts(group_a: Sequence[_Glyph], group_b: Sequence[_Glyph]) -> list[tuple[str, bool]]:
    """두 묶음 사이에서 재성 글자가 낀 충·형 — (표기, 재성 土 창고 충인가) 목록.

    한쪽 이상이 재성(편재·정재)인 쌍만 센다. 표기는 '상대 × 재성 글자(십성) 충' 꼴이며, 둘 다
    재성이면 뒤쪽 묶음의 글자를 재성 자리로 적는다.
    """
    out: list[tuple[str, bool]] = []
    for a in group_a:
        for b in group_b:
            if a.god not in _WEALTH_GODS and b.god not in _WEALTH_GODS:
                continue
            rel = _relation(a, b)
            if rel is None:
                continue
            other, target = (a, b) if b.god in _WEALTH_GODS else (b, a)
            earth = (
                rel == "충" and not target.is_stem
                and frozenset({a.glyph, b.glyph}) in _EARTH_CLASH
            )
            out.append((f"{other.shown(False)} × {target.shown(True)} {rel}", earth))
    return out


def windfall_condition_natal(result: ManseV2Result) -> WindfallConditionNatal | None:
    """원국의 횡재 조건 갖춤 — 일간의 감당·편재·편인·원국 안의 재성 충·형.

    Returns:
        시주 미상이거나 세력 분석이 없으면 None(판정하지 않는다).
    """
    pillars = result.pillars
    if pillars is None or pillars.hour is None or result.force_analysis is None:
        return None
    strength = result.force_analysis.strength
    chart = _Chart(result)
    el = wealth_element_of(str(pillars.day.stem))
    rc = chart.role_class(el)
    role: WindfallRoleClass = "good" if rc == "good" else "bad" if rc == "bad" else "neutral"
    pj_surface, pj_hidden = _seats(pillars, _PYEONJAE)
    jj_surface, jj_hidden = _seats(pillars, _JEONGJAE)
    pi_surface, pi_hidden = _seats(pillars, _PYEONIN)
    ji_surface, ji_hidden = _seats(pillars, _JEONGIN)
    glyphs = _natal_glyphs(pillars)
    found = [hit for a, b in combinations(glyphs, 2) for hit in _conflicts([a], [b])]
    return WindfallConditionNatal(
        band=strength.band,
        body=body_side(strength.band, bool(strength.strong_chart_gate.get("passed"))),
        wealth_element=el,
        wealth_tag=chart.element_tag(el),
        wealth_role_class=role,
        pyeonjae_surface=pj_surface,
        pyeonjae_hidden=pj_hidden,
        jeongjae_seats=[*jj_surface, *jj_hidden],
        pyeonin_surface=pi_surface,
        pyeonin_hidden=pi_hidden,
        jeongin_seats=[*ji_surface, *ji_hidden],
        natal_conflicts=[shown for shown, _earth in found],
        natal_earth_clash=any(earth for _shown, earth in found),
    )


def windfall_condition_natal_line(natal: WindfallConditionNatal) -> str:
    """원국 조건 한 줄 — 갖춘 것과 갖추지 않은 것을 그대로 적는다."""
    text = load_windfall_condition_text()
    body = text[f"body_{natal.body}"]
    if natal.pyeonjae_surface:
        seats = "·".join([*natal.pyeonjae_surface, *natal.pyeonjae_hidden])
        wealth = f"{seats}: {text['pj_surface']}"
    elif natal.pyeonjae_hidden:
        wealth = f"{'·'.join(natal.pyeonjae_hidden)}: {text['pj_hidden']}"
    elif natal.jeongjae_seats:
        wealth = f"정재 {'·'.join(natal.jeongjae_seats)}: {text['pj_jeongjae_only']}"
    else:
        wealth = text["pj_none"]
    # 득실은 재성 오행의 역할로 가른다(길흉 = 용신·기신 층) — 편재가 있을 때만 덧붙인다.
    if natal.has_pyeonjae and natal.wealth_role_class != "neutral":
        wealth += f" 재성 {natal.wealth_tag} — {text['role_' + natal.wealth_role_class]}"
    if natal.pyeonin_surface:
        seats = "·".join([*natal.pyeonin_surface, *natal.pyeonin_hidden])
        resource = f"{seats}: {text['pi_surface']}"
    elif natal.pyeonin_hidden:
        resource = f"{'·'.join(natal.pyeonin_hidden)}: {text['pi_hidden']}"
    elif natal.jeongin_seats:
        resource = f"정인 {'·'.join(natal.jeongin_seats)}: {text['pi_none_jeongin']}"
    else:
        resource = text["pi_none"]
    line = (
        f"원국 조건: ① 일간의 감당 — 강약 {natal.band}: {body} "
        f"② 편재 — {wealth} ③ 편인 — {resource}"
    )
    if natal.natal_conflicts:
        found = " / ".join(natal.natal_conflicts)
        line += f" · 원국 안의 재성 충·형: {found} — {text['natal_clash']}"
        if natal.natal_earth_clash:
            line += f" {text['caution_earth']}."
    return line


def _support_key(stem_god: str, branch_god: str) -> str:
    """대운의 받침 문구 id — 천간·지지에 인성·비겁이 든 자리."""
    s, b = stem_god in _SUPPORT_GODS, branch_god in _SUPPORT_GODS
    if s and b:
        return "dw_support_both"
    if s:
        return "dw_support_stem"
    return "dw_support_branch" if b else "dw_support_none"


def _inflow(natal: WindfallConditionNatal, glyphs: Sequence[_Glyph]) -> list[str]:
    """운 기둥 하나의 유입 — 편재(유입 표지)·식신(원국 편재가 있을 때 징검다리)."""
    text = load_windfall_condition_text()
    out: list[str] = []
    for god, key in ((_PYEONJAE, "inflow_pyeonjae"), (_SIKSIN, "inflow_siksin")):
        if god == _SIKSIN and not natal.has_pyeonjae:
            continue
        seats = [("천간" if g.is_stem else "지지") for g in glyphs if g.god == god]
        if seats:
            out.append(f"{god}({'·'.join(seats)}) — {text[key]}")
    return out


def _trine(wealth_element: str) -> frozenset[str]:
    """재성 오행의 삼합 세 글자(土는 삼합국이 없어 빈 집합)."""
    for members, element, _peak in THREE_HARMONY:
        if str(element.value) == wealth_element:
            return frozenset(str(b.value) for b in members)
    return frozenset()


def _caution(pairs: Sequence[tuple[str, bool]]) -> list[str]:
    """충·형 목록 → '주의: …' 한 조각(없으면 빈 목록). 같은 표기는 한 번만 싣는다."""
    if not pairs:
        return []
    text = load_windfall_condition_text()
    shown = list(dict.fromkeys(t for t, _earth in pairs))
    part = f"주의: {' / '.join(shown)} — {text['caution']}"
    if any(earth for _t, earth in pairs):
        part += f" · {text['caution_earth']}"
    return [part]


def _daewoon_span(item: DaewoonItem) -> str:
    """대운의 해 범위 표기 — '2026–2036년'."""
    return f"{item.approx_start_date.year}–{item.approx_end_date.year}년"


def windfall_condition_block(
    result: ManseV2Result,
    years: Sequence[int],
    daewoon_by_year: Mapping[int, str] | None = None,
    *,
    period: bool = True,
    months: Mapping[str, str] | None = None,
    max_years: int = MAX_YEARS,
    sinsal: bool | None = None,
) -> list[str]:
    """LLM 입력 블록 — 머리말 + 원국 조건 + 대운 줄 + 해마다의 줄 (+ 달별 대조) + 규칙
    (+ 12신살 관점의 로또 풀이).

    채팅의 횡재 질문 말미와 리포트 재물 섹션이 같은 함수를 쓴다.

    Args:
        years: 질문·섹션이 다루는 세운 연도(입춘 기준). 앞에서부터 `max_years` 해만 본다.
        daewoon_by_year: 연도 → 대운 간지(`pattern_transit.daewoon_ganji_by_year`). 없으면 대운
            줄과 대운이 낀 충·형·삼합 판정을 생략한다.
        period: 대운·세운 줄을 싣는가(원국 전용 섹션이면 False).
        months: 달을 묻는 질문일 때 월운 라벨('YYYY-MM') → 간지. 주면 달별 대조 줄과 '달 고르기'
            줄, 달 고르기 지시 줄을 덧붙인다(`period` 가 False 면 싣지 않는다).
        max_years: 해마다의 줄을 내는 해의 상한(기본 `MAX_YEARS`, 채팅은 `CHAT_MAX_YEARS`).
        sinsal: 12신살 관점의 로또 풀이 줄(`windfall_sinsal`, 2026-12-24)을 규칙 줄 뒤에 싣는가.
            None 이면 `period` 를 따른다 — 원국 전용 섹션에는 싣지 않는다. 날을 고르는 채팅
            질문은 대운·세운 줄 없이(`period=False`) 이 줄만 싣도록 True 를 넘긴다.

    Returns:
        플래그가 꺼져 있거나 판정이 없으면(시주 미상) 빈 목록.
    """
    if not period_v2_config.WINDFALL_CONDITION_ENABLED:
        return []
    natal = windfall_condition_natal(result)
    pillars = result.pillars
    if natal is None or pillars is None:
        return []
    text = load_windfall_condition_text()
    lines = [text["header"], windfall_condition_natal_line(natal)]
    month_lines: list[str] = []
    if period:
        lines += _period_lines(
            result, natal, pillars, years, daewoon_by_year or {}, max_years,
        )
        if months:
            month_lines = windfall_month_lines(
                windfall_condition_months(result, months, daewoon_by_year)
            )
    sinsal_lines: list[str] = []
    if period if sinsal is None else sinsal:
        sinsal_lines = windfall_sinsal_lines(
            windfall_sinsal_view(result, years, daewoon_by_year, months if period else None),
            text,
        )
    return [*lines, *month_lines, text["rule"], *sinsal_lines]


def windfall_condition_months(
    result: ManseV2Result,
    months: Mapping[str, str],
    daewoon_by_year: Mapping[int, str] | None = None,
) -> list[WindfallMonthLine]:
    """달별 대조 — 월운 간지마다 유입·받침·주의를 판정하고 달 등급을 매긴다.

    등급 규칙(횡재 택일의 [추천] 규칙과 같은 기준 — 유리 방향 신호가 있고 천간이 기신·구신이
    아닐 때만 추천, 2026-12-20 데굴님 승인):

    - **주의**: 월운 천간이 기신·구신이거나, 재성 글자의 충·형이 걸리거나(월운 × 원국, 월운 ×
      그 해 대운), 편재가 들었는데 재성 오행이 기신·구신인 달.
    - **추천**: 주의가 아니고 월운(천간·지지 본기)에 편재가 든 달.
    - **무난**: 주의·추천이 아니고, 신약 쪽 명식이면 인성·비겁이 일간을 받치는 달(그 밖의
      명식은 걸리는 것이 없는 달 전부).
    - **표시 없음**: 그 밖(신약 쪽 명식에 받침이 없는 달).

    Args:
        months: 월운 라벨('YYYY-MM') → 간지. 라벨 순으로 `MAX_MONTHS` 달까지 본다.
        daewoon_by_year: 연도 → 대운 간지. 없으면 대운과의 충·형은 보지 않는다.

    Returns:
        라벨 순 목록. 플래그가 꺼져 있거나 판정이 없으면(시주 미상) 빈 목록.
    """
    if not period_v2_config.WINDFALL_CONDITION_ENABLED:
        return []
    natal = windfall_condition_natal(result)
    pillars = result.pillars
    if natal is None or pillars is None:
        return []
    text = load_windfall_condition_text()
    dm = str(pillars.day.stem)
    role_of = _Chart(result).role_of
    natal_glyphs = _natal_glyphs(pillars)
    weak = natal.body == BODY_WEAK
    # 12신살 관점의 달 표지(2026-12-24) — 천살 대운인 해의 망신 달. 등급에는 관여하지 않는다.
    sinsal_view = windfall_sinsal_view(
        result, sorted({int(lb[:4]) for lb in months if len(lb) == 7}), daewoon_by_year, months,
    )
    sinsal_months = set(sinsal_view.months) if sinsal_view is not None else set()
    out: list[WindfallMonthLine] = []
    labels = sorted(lb for lb, gj in months.items() if len(lb) == 7 and len(gj) == 2)
    for label in labels[:MAX_MONTHS]:
        ganji = months[label]
        glyphs = _luck_glyphs(dm, "월운", ganji)
        stem_role = role_of.get(str(STEM_ELEMENT[Stem(ganji[0])]), "")
        dw = (daewoon_by_year or {}).get(int(label[:4])) or ""
        dw_glyphs = _luck_glyphs(dm, "대운", dw) if len(dw) == 2 else []
        notes = _inflow(natal, glyphs)
        cautions: list[str] = []
        has_pyeonjae = any(g.god == _PYEONJAE for g in glyphs)
        if has_pyeonjae and natal.wealth_role_class == "bad":
            cautions.append(text["month_inflow_bad"])
        if stem_role in _BAD_STEM_ROLES:
            cautions.append(f"월운 천간 {ganji[0]}({stem_role}) — {text['month_stem_bad']}")
        cautions += _caution(
            [*_conflicts(natal_glyphs, glyphs), *_conflicts(dw_glyphs, glyphs)]
        )
        support = _SUPPORT_SEAT[_support_key(glyphs[0].god, glyphs[1].god)]
        if weak and support != "none":
            notes.append(text[f"month_support_{support}"])
        grade: WindfallMonthGrade
        if cautions:
            grade = "caution"
        elif has_pyeonjae:
            grade = "recommended"
        elif not weak or support != "none":
            grade = "fair"
        else:
            grade = "plain"
        out.append(WindfallMonthLine(
            label=label, ganji=ganji, stem_god=glyphs[0].god, branch_god=glyphs[1].god,
            stem_role=stem_role, grade=grade, support=support, notes=[*notes, *cautions],
            sinsal_mark=label in sinsal_months,
        ))
    return out


def windfall_month_lines(rows: Sequence[WindfallMonthLine]) -> list[str]:
    """달별 대조 줄 — 머리말 + 달마다 한 줄 + '달 고르기' 요약 + 달 고르기 지시.

    '달 고르기' 줄의 순서가 답에서 달을 드는 순서다: [추천]은 이른 달부터, [무난]은 천간·지지가
    모두 일간을 받치는 달을 앞에 두고 그다음은 이른 달부터.
    """
    if not rows:
        return []
    text = load_windfall_condition_text()
    out = [text["month_header"]]
    for r in rows:
        role = f"·{r.stem_role}" if r.stem_role else ""
        head = f"- {r.label} {r.ganji}(천간 {r.stem_god}{role} · 지지 {r.branch_god})"
        parts = [
            head, _GRADE_KO.get(r.grade, ""), " / ".join(r.notes),
            SINSAL_MONTH_MARK if r.sinsal_mark else "",
        ]
        out.append(" ".join(x for x in parts if x))
    rec = [r.label for r in rows if r.grade == "recommended"]
    fair_rows = [r for r in rows if r.grade == "fair"]
    fair = [
        f"{r.label}(천간·지지 모두 받침)" if r.support == "both" else r.label
        for r in sorted(fair_rows, key=lambda r: (r.support != "both", r.label))
    ]
    rec_part = " · ".join(rec) if rec else f"없음 — {text['month_pick_none']}"
    fair_part = " · ".join(fair) if fair else "없음"
    out.append(f"{MONTH_PICK_MARK} [추천] {rec_part} / [무난] {fair_part}")
    out.append(text["month_rule"])
    return out


def _period_lines(
    result: ManseV2Result,
    natal: WindfallConditionNatal,
    pillars: FourPillarsResult,
    years: Sequence[int],
    daewoon_by_year: Mapping[int, str],
    max_years: int = MAX_YEARS,
) -> list[str]:
    """대운 줄(받침·유입·계기·주의)과 해마다의 줄(받침·유입·계기·주의) — 앞에서부터 `max_years` 해.

    세운의 받침은 신약 쪽 명식에서 천간·지지 본기가 모두 인성·비겁이고 재성의 충·형이 걸리지
    않은 해에만 적는다.
    """
    text = load_windfall_condition_text()
    dm = str(pillars.day.stem)
    natal_glyphs = _natal_glyphs(pillars)
    natal_branches = {g.glyph for g in natal_glyphs if not g.is_stem}
    natal_wealth_stems = [g for g in natal_glyphs if g.is_stem and g.god in _WEALTH_GODS]
    trine = _trine(natal.wealth_element)
    table = list(result.luck_cycles.daewoon_table) if result.luck_cycles is not None else []
    by_ganji = {d.ganji: d for d in table}
    weak = natal.body == BODY_WEAK
    out: list[str] = []
    seen_daewoon: list[str] = []
    supported = False
    for year in sorted(set(years))[:max_years]:
        dw = daewoon_by_year.get(year) or ""
        dw_glyphs = _luck_glyphs(dm, "대운", dw) if len(dw) == 2 else []
        if dw_glyphs and dw not in seen_daewoon:
            seen_daewoon.append(dw)
            sg, bg = dw_glyphs[0].god, dw_glyphs[1].god
            parts: list[str] = []
            if weak:
                key = _support_key(sg, bg)
                supported = supported or key != "dw_support_none"
                parts.append(text[key])
            parts += _inflow(natal, dw_glyphs)
            if trine and trine <= natal_branches | {dw[1]} and not trine <= natal_branches:
                parts.append(f"계기: {text['trigger_trine']}")
            parts += _caution(_conflicts(natal_glyphs, dw_glyphs))
            if parts:
                item = by_ganji.get(dw)
                span = f"{_daewoon_span(item)} · " if item is not None else ""
                out.append(f"대운 {dw}({span}천간 {sg} · 지지 {bg}): " + " / ".join(parts))
        st, br = _year_ganji(year)
        ganji = f"{st.value}{br.value}"
        yr_glyphs = _luck_glyphs(dm, "세운", ganji)
        cautions = _caution(
            [*_conflicts(natal_glyphs, yr_glyphs), *_conflicts(dw_glyphs, yr_glyphs)]
        )
        parts = []
        # 받침 세운 — 재성의 충·형이 걸린 해에는 싣지 않는다('쥐기 쉬운 때'와 '재성이 흔들리는
        # 때'가 한 줄에서 맞선다. 일간을 받치는 글자가 재성 글자를 치는 해가 여기에 든다).
        if (
            weak
            and not cautions
            and _support_key(yr_glyphs[0].god, yr_glyphs[1].god) == "dw_support_both"
        ):
            parts.append(f"받침: {text['yr_support_both']}")
        parts += _inflow(natal, yr_glyphs)
        triggers: list[str] = []
        with_daewoon = natal_branches | ({dw[1]} if dw_glyphs else set())
        if trine and br.value in trine and trine <= with_daewoon | {br.value} and not (
            trine <= with_daewoon
        ):
            triggers.append(text["trigger_trine"])
        if yr_glyphs[0].god in _RESOURCE_GODS and any(
            frozenset({st, Stem(w.glyph)}) in STEM_COMBINATIONS for w in natal_wealth_stems
        ):
            triggers.append(text["trigger_resource_hap"])
        if triggers:
            parts.append("계기: " + " · ".join(triggers))
        parts += cautions
        if parts:
            out.append(
                f"세운 {ganji} {year}년(천간 {yr_glyphs[0].god} · 지지 {yr_glyphs[1].god}): "
                + " / ".join(parts)
            )
    if weak and seen_daewoon and not supported:
        nxt = _next_support(dm, table, seen_daewoon[-1])
        if nxt is not None:
            out.append(
                f"{text['dw_next']}: {nxt.ganji}({_daewoon_span(nxt)} · 천간 "
                f"{_stem_god(dm, nxt.stem)} · 지지 {_branch_god(dm, nxt.branch)})"
            )
    return out


def _next_support(
    day_master: str, table: Sequence[DaewoonItem], after_ganji: str
) -> DaewoonItem | None:
    """`after_ganji` 대운 뒤에 처음 오는, 인성·비겁이 드는 대운(시작 나이 상한 안에서)."""
    passed = False
    for item in table:
        if item.ganji == after_ganji:
            passed = True
            continue
        if not passed or item.start_age > _NEXT_SUPPORT_MAX_AGE:
            continue
        if _support_key(
            _stem_god(day_master, item.stem), _branch_god(day_master, item.branch)
        ) != "dw_support_none":
            return item
    return None


__all__ = [
    "HEADER_MARK",
    "MAX_MONTHS",
    "CHAT_MAX_YEARS",
    "MAX_YEARS",
    "MONTH_PICK_MARK",
    "load_windfall_condition_text",
    "windfall_condition_block",
    "windfall_condition_months",
    "windfall_condition_natal",
    "windfall_condition_natal_line",
    "windfall_month_lines",
]
