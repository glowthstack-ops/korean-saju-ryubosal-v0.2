"""대운·세운·월운·일운 산출 + 용신 후보 관계.

운은 원국 분포를 바꾸지 않는다(별도 레이어). 대운표는 출생 기준 결정론적으로 산출하고,
세운/월운/일운은 날짜 함수라 결정론적이되 '현재' 구간은 reference_date 가 있을 때만 채운다.
"""

from __future__ import annotations

import calendar as _cal
import os
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from saju_manse_analysis.luck.climate import climate_need, climate_score
from saju_manse_analysis.relations.hap_mitigation import HapMitigation, resolve_hap_mitigation
from saju_manse_analysis.sinsal.sinsal_aggregator import sinsal_for_luck
from saju_manse_analysis.structure.luck_structure_flags import resolve_luck_structure_flags
from saju_manse_core.calendar.sexagenary_cycle import (
    day_ganzi,
    ganzi_from_index,
    ganzi_index,
    year_ganzi,
)
from saju_manse_core.calendar.solar_terms import SolarTermTable
from saju_manse_core.pillars.twelve_unseong import twelve_unseong
from saju_shared_types.constants import (
    BRANCH_BREAKS,
    BRANCH_CLASHES,
    BRANCH_ELEMENT,
    BRANCH_HARMS,
    DIRECTIONAL_COMBINATIONS,
    MONTH_BRANCH_ORDER,
    MONTH_STEM_START,
    PUNISHMENT_MUTUAL,
    PUNISHMENT_TRIPLES,
    SELF_PUNISHMENT,
    SIX_COMBINATIONS,
    STEM_COMBINATIONS,
    STEM_ELEMENT,
    STEM_INDEX,
    STEMS,
    THREE_HARMONY,
    hidden_stems_for,
    main_hidden_stem,
    ten_god,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.luck import DaewoonItem, LuckCycles, LuckPillar, LuckPolarity
from saju_shared_types.pillars import FourPillarsResult
from saju_shared_types.twelve_sinsal import samjae_for

# 운 종류별 (천간, 지지) 가중치 — 긴 운일수록 지지(기반) 비중↑.
_PERIOD_WEIGHTS: dict[str, tuple[float, float]] = {
    "daewoon": (0.35, 0.65), "year": (0.45, 0.55),
    "month": (0.40, 0.60), "day": (0.40, 0.60),
}


def _add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # Feb 29 → Feb 28
        return d.replace(year=d.year + years, day=28)


def _polarity_type(score: float) -> str:
    if score > 0.15:
        return "용신"
    if score < -0.15:
        return "기신"
    return "한신"


def _stem_effect(stem: Stem, useful: set[str], unfavorable: set[str]) -> LuckPolarity:
    """천간(드러남) 효과 — 표면 오행 하나로 용신/기신 판정."""
    el = str(STEM_ELEMENT[stem])
    score = 1.0 if el in useful else (-1.0 if el in unfavorable else 0.0)
    return LuckPolarity(element=el, type=_polarity_type(score), score=score)


def _branch_effect(branch: Branch, useful: set[str], unfavorable: set[str]) -> LuckPolarity:
    """지지(기반) 효과 — 지장간(정기·중기·여기) 가중 합으로 강약까지 반영."""
    score = 0.0
    parts: list[str] = []
    for hstem, _htype, weight in hidden_stems_for(branch):
        hel = str(STEM_ELEMENT[hstem])
        sign = 1.0 if hel in useful else (-1.0 if hel in unfavorable else 0.0)
        score += weight * sign
        parts.append(f"{hstem}{hel}")
    score = round(score, 4)
    return LuckPolarity(
        element=str(BRANCH_ELEMENT[branch]),  # 정기 대표 오행
        type=_polarity_type(score), score=score, detail="·".join(parts),
    )


# P1 합 완화(2026-09-18 데굴님 지시 — 전문가 취지 "기신 억제 + 관운 강화", "지병 완화").
# 운 흉신 글자가 원국과의 합거로 묶이면 그 글자의 흉 점수를 절반으로 낮추고 등급에 '합거 완화'를
# 표기한다(제거 아님 — 방향은 유지). 플래그는 saju_engines.period_v2_config와 같은 환경변수를
# 읽는다(이 패키지는 saju_engines를 import 할 수 없어 여기서 따로 읽는다). 기본 OFF = 기존 byte.
# 전실(세운·월운·일운 지지가 공망 글자) 지지 점수 ×0.60 감산 비활성 — 사례집 적중률 측정 전용
# (2026-10-23 P4). 기본 false = 기존 동작 그대로.
TRANSIT_VOID_DISCOUNT_DISABLED: bool = (
    os.environ.get("SAJU_TRANSIT_VOID_DISCOUNT_DISABLED", "false").strip().lower()
    in ("1", "true", "yes")
)
HAP_MITIGATION_ENABLED: bool = (
    os.environ.get("SAJU_HAP_MITIGATION_ENABLED", "false").strip().lower() in ("1", "true", "yes")
)
# CALIBRATE: 묶인 흉 글자의 점수 배율(데굴님 승인 제안값 — shadow 실측 후 조정).
HAP_MITIGATION_FACTOR = 0.5
#: 용신 태과(간여지동) — 운 천간·지지가 **같은 오행**이고 둘 다 용·희신이면 '강한 용신운'이 아니라
#: 기운이 한쪽으로 과하게 몰린 운으로 본다(2026-11-08 데굴님 실측: 己丑 대운·2026 丙午 모두 '강한
#: 용신운' 판정이었으나 가정 불안·진학 실패·군입대 / 놀기만 하다 10월 권고사직 — "용신운이
#: 간여지동으로 강해지는 시기는 오히려 좋지 않다"). off=종전, damp=점수 ×YONGSIN_OVERFLOW_FACTOR,
#: flip=점수를 YONGSIN_OVERFLOW_FLIP 으로(약한 흉). 점수 규칙이라 ON/OFF·모드는 85사례 재생 적중률로
#: 정한다 — 2026-11-08 측정: damp 세운 일치 14→13(악화), flip 쌍 33→34·세운 14→15·대운 25→26(개선,
#: 악화 지표 없음) → 기본 flip.
YONGSIN_OVERFLOW_MODE: str = (
    os.environ.get("SAJU_YONGSIN_OVERFLOW_MODE", "flip").strip().lower() or "flip"
)
YONGSIN_OVERFLOW_FACTOR = 0.25
YONGSIN_OVERFLOW_FLIP = -0.3
#: 조후 점수 블렌드(B안, 2026-11-08 데굴님 "조후로만 봐도 겨울생이라 바닥에서 서서히 쌓인다") —
#: 세운·대운 점수 = (1−w)×억부 점수 + w×조후 점수(`climate.climate_score`, 월지 필요 온도 × 운 지지
#: 온도). 중립 월 명식은 조후 점수 0 이라 (1−w) 배만 된다. 점수 규칙 → 85사례 재생 적중률로 모드를
#: 정한다(기본 off).
CLIMATE_LUCK_MODE: str = (
    os.environ.get("SAJU_CLIMATE_LUCK_MODE", "off").strip().lower() or "off"
)
CLIMATE_LUCK_WEIGHT: float = float(os.environ.get("SAJU_CLIMATE_LUCK_WEIGHT", "0.3") or 0.3)
#: 블렌드 적용 범위(쉼표 목록: year, daewoon). 측정에서 세운·대운을 따로 끄고 켜기 위한 손잡이.
CLIMATE_LUCK_SCOPE: frozenset[str] = frozenset(
    g.strip()
    for g in os.environ.get("SAJU_CLIMATE_LUCK_SCOPE", "year,daewoon").split(",")
    if g.strip()
)


def _apply_climate_blend(
    eff: dict, pillars: FourPillarsResult, branch: Branch, period_type: str,
) -> None:
    """B안 blend — eff 의 luck_score 를 조후 점수와 섞고 요약에 조후 항을 덧붙인다(off 면 no-op)."""
    if CLIMATE_LUCK_MODE != "blend" or period_type not in CLIMATE_LUCK_SCOPE:
        return
    month_branch = str(pillars.month.branch)
    _axis, need, weight = climate_need(month_branch)
    if not need or weight <= 0:
        return
    w = CLIMATE_LUCK_WEIGHT
    cs = climate_score(month_branch, branch)
    eff["luck_score"] = round((1.0 - w) * float(eff["luck_score"]) + w * cs, 4)
    eff["luck_summary"] = f"{eff['luck_summary']} · 조후 {cs:+.1f}(가중 {w:.1f})"


#: 태과 규칙을 적용할 용신 십성군(일간 기준) — all 또는 '비겁,인성' 처럼 쉼표 목록.
#: 데굴님(2026-11-08): "내 경우 용신이 비겁이라 과하면 안 좋아지는데 다른 십성은 다를 수도"
#: → 군별 적용 범위를 측정으로 정한다.
YONGSIN_OVERFLOW_GROUPS: frozenset[str] = frozenset(
    g.strip()
    for g in os.environ.get("SAJU_YONGSIN_OVERFLOW_GROUPS", "all").split(",")
    if g.strip()
)
#: 태과의 십성군별 얼굴(통설): 비겁=군겁쟁재, 인성=인다(모다멸자·게으름), 식상=설기 과다,
#: 재성=재다신약, 관성=관살 과중. 점수는 군 무관(측정으로 조정), 서술만 갈린다.
_OVERFLOW_FACE: dict[str, str] = {
    "비겁": "군겁쟁재 — 같은 편이 많아져 내 몫이 나뉘고 고집·독단·놀기로 흐르기 쉬움",
    "인성": "인다(모다멸자) — 받기만 하고 움직이지 않아 게으름·의존·멈춤, 식상이 눌림",
    "식상": "설기 과다 — 벌이기만 하고 기운이 빠져 결실이 적고 구설이 따름",
    "재성": "재다신약 — 돈·일을 쫓다 감당이 안 되고 몸이 상하기 쉬움",
    "관성": "관살 과중 — 책임·압박이 과해 짓눌리고 건강·자리가 흔들림",
}
_TEN_GOD_GROUP_OF: dict[str, str] = {
    "비견": "비겁", "겁재": "비겁", "식신": "식상", "상관": "식상", "정재": "재성", "편재": "재성",
    "정관": "관성", "편관": "관성", "정인": "인성", "편인": "인성",
}


def _overflow_group(day_master: Stem | None, stem: Stem) -> str | None:
    """운 천간(=지지와 같은 오행)의 일간 기준 십성군. 일간 미상이면 None."""
    if day_master is None:
        return None
    return _TEN_GOD_GROUP_OF.get(str(ten_god(day_master, stem)))


def _yongsin_overflow_applies(
    stem_type: str, branch_type: str, stem: Stem, branch: Branch, overflow_group: str | None,
) -> bool:
    """용신 태과(간여지동) 성립 여부 — 운 점수 규칙과 방위 시점 보정이 같이 쓰는 한 기준.

    천간·지지 판정이 모두 용신 쪽(용·희신)이고 두 글자의 오행이 같으며, 규칙 모드가 꺼져 있지
    않고 그 십성군이 적용 범위에 들 때 성립한다.
    """
    return (
        YONGSIN_OVERFLOW_MODE != "off"
        and stem_type == "용신" and branch_type == "용신"
        and str(STEM_ELEMENT[stem]) == str(BRANCH_ELEMENT[branch])
        and ("all" in YONGSIN_OVERFLOW_GROUPS or (overflow_group or "") in YONGSIN_OVERFLOW_GROUPS)
    )


def yongsin_overflow_element(
    stem: Stem, branch: Branch, useful: set[str], unfavorable: set[str],
    day_master: Stem | None = None,
) -> str | None:
    """운 기둥 하나가 용신 태과(간여지동)이면 그 오행(한자), 아니면 None.

    `_luck_effect` 의 태과 판정과 같은 기준(`_yongsin_overflow_applies`)을 쓴다 — 운 글자와
    역할 집합만으로 정해지며 원국과의 충·공망은 판정에 들지 않는다(지지 판정 종류는 동태 보정으로
    바뀌지 않는다). 방위 시점 보정(`saju_engines.direction_luck`)처럼 운 기둥 객체 없이 간지만
    가진 호출부를 위한 공개 함수다(2026-12-10).

    Args:
        stem, branch: 운 기둥의 천간·지지.
        useful: 유리 오행(용신·희신). unfavorable: 불리 오행(기신·구신).
        day_master: 일간 — 십성군 적용 범위(`YONGSIN_OVERFLOW_GROUPS`) 판정에만 쓴다.
    """
    stem_type = _stem_effect(stem, useful, unfavorable).type
    branch_type = _branch_effect(branch, useful, unfavorable).type
    if not _yongsin_overflow_applies(
        stem_type, branch_type, stem, branch, _overflow_group(day_master, stem),
    ):
        return None
    return str(STEM_ELEMENT[stem])
HAP_HARM_MODIFIER = 0.1  # CALIBRATE: 희용신 합반 감점(관계 보정 ±0.2 범위와 같은 자릿수)
# A2 구조 배경(2026-09-18 승인) — 운 기둥 개두·절각으로 억제되는 쪽의 점수 배율, 충근 요약 표기.
STRUCTURE_BACKGROUND_ENABLED: bool = (
    os.environ.get("SAJU_STRUCTURE_BACKGROUND_ENABLED", "false").strip().lower()
    in ("1", "true", "yes")
)
STRUCTURE_SUPPRESS_FACTOR = 0.85  # CALIBRATE
# C6 B/C(2026-10-08 데굴님 승인) — 세운 luck_score 는 원국×60갑자 순환값이라 어느 대운에
# 떨어져도 같다(SEWOON_DAEWOON_CONTEXT_C6.md §1). 실험으로 세운에 소속 대운 극성을 섞은
# **별도 필드** LuckPillar.daewoon_context_score 를 채운다. luck_score·라벨·기존 소비자는
# 불변(이중 반영 방지). 기본 OFF = 기존 byte. 환경변수는 period_v2_config 와 같은 이름을
# 여기서 따로 읽는다(패키지 의존 방향).
SEWOON_DAEWOON_CONTEXT_ENABLED: bool = (
    os.environ.get("SAJU_SEWOON_DAEWOON_CONTEXT_ENABLED", "false").strip().lower()
    in ("1", "true", "yes")
)
# blend: w·세운 + (1−w)·대운 / gate: |대운| ≥ GATE_MIN 일 때만 GATE_W·세운 + (1−GATE_W)·대운,
# 아니면 세운 그대로 / gate_protect: gate + 강한 세운(|세운| ≥ PROTECT_MIN) 원본 보호.
SEWOON_DAEWOON_CONTEXT_MODE: str = (
    os.environ.get("SAJU_SEWOON_DAEWOON_CONTEXT_MODE", "blend").strip().lower() or "blend"
)
SEWOON_DAEWOON_CONTEXT_W: float = float(os.environ.get("SAJU_SEWOON_DAEWOON_CONTEXT_W", "0.5"))
SEWOON_DAEWOON_GATE_MIN: float = 0.3  # CALIBRATE(C6 조사 §4 대운지배 게이트 임계)
SEWOON_DAEWOON_GATE_W: float = 0.3  # CALIBRATE(게이트 통과 시 세운 가중)
# gate_protect(2026-10-08 데굴님 지시 — 검증 가설, 사례 맞춤 반복 조정 금지): 세운 |점수| ≥
# PROTECT_MIN 이면 강한 세운 신호로 보고 원본을 그대로 둔다(약신호만 대운에 기댄다).
# 묻힘(세운 부호 뒤집힘) 감소가 목적.
SEWOON_DAEWOON_PROTECT_MIN: float = 0.5


def daewoon_context_score(sewoon_score: float, daewoon_score: float) -> float:
    """세운 점수에 소속 대운 점수를 섞은 실험값(C6 B/C). 모드는 모듈 상수가 결정한다.

    Args:
        sewoon_score: 해당 연도 세운 luck_score(불변 원본).
        daewoon_score: 그 연도가 속한 대운의 luck_score.

    Returns:
        blend 모드 = w·세운 + (1−w)·대운, gate 모드 = |대운| ≥ 임계일 때만 블렌드
        (아니면 세운 그대로), gate_protect 모드 = gate + 세운 |점수| ≥ PROTECT_MIN 이면 원본 유지.
    """
    if SEWOON_DAEWOON_CONTEXT_MODE in ("gate", "gate_protect"):
        if (SEWOON_DAEWOON_CONTEXT_MODE == "gate_protect"
                and abs(sewoon_score) >= SEWOON_DAEWOON_PROTECT_MIN):
            return round(sewoon_score, 4)
        if abs(daewoon_score) < SEWOON_DAEWOON_GATE_MIN:
            return round(sewoon_score, 4)
        w = SEWOON_DAEWOON_GATE_W
        return round(w * sewoon_score + (1 - w) * daewoon_score, 4)
    w = SEWOON_DAEWOON_CONTEXT_W
    return round(w * sewoon_score + (1 - w) * daewoon_score, 4)


def _attach_daewoon_context(sewoon: list[LuckPillar], daewoon_score: float | None) -> None:
    """플래그 ON 이고 대운 점수가 있으면 세운 목록에 daewoon_context_score 를 채운다.

    원본 luck_score·라벨은 건드리지 않는다.
    """
    if not SEWOON_DAEWOON_CONTEXT_ENABLED or daewoon_score is None:
        return
    for sp in sewoon:
        sp.daewoon_context_score = daewoon_context_score(sp.luck_score, daewoon_score)


def daewoon_score_by_year(daewoon: list[DaewoonItem]) -> dict[int, float]:
    """연도 → 소속 대운 luck_score(정수 나이 기반 approx_start_date 기준, 10년 구간)."""
    out: dict[int, float] = {}
    for item in daewoon:
        y0 = item.approx_start_date.year
        for y in range(y0, y0 + 10):
            out.setdefault(y, item.luck_score)
    return out


def _fav_map_from_sets(useful: set[str], unfavorable: set[str]) -> dict[str, str]:
    """useful/unfavorable 오행 집합 → 합 판정용 역할 맵(용신/기신 2역할 — boon 판정에 충분)."""
    return {**{el: "용신" for el in useful}, **{el: "기신" for el in unfavorable}}


def _mitigated_label(code: str, label: str, summary: str) -> tuple[str, str, str]:
    """합거 완화가 적용된 달의 등급 표기 — '강한 기신운'은 별도 코드, 그 외는 괄호 안에 병기."""
    if code == "pure_gisin_luck":
        return (
            "gisin_mitigated", "기신운(합거 완화)",
            "천간·지지가 흉신이나 흉 글자가 합으로 묶여 부담이 완화된 운 — 지병 완화(제거 아님)",
        )
    new_label = label[:-1] + "·합거 완화)" if label.endswith(")") else f"{label}(합거 완화)"
    return (code, new_label, f"{summary} · 흉 글자 합거로 부담 완화(제거 아님)")


def _relation_modifier(
    transformed: list[str], useful: set[str], unfavorable: set[str],
) -> float:
    """합 변환 오행의 용신/기신 방향만 가감(±0.2). 충/공망은 지지 동태에서 처리(이중 감산 방지)."""
    mod = 0.0
    for el in transformed:
        if el in useful:
            mod += 0.10
        elif el in unfavorable:
            mod -= 0.10
    return round(max(min(mod, 0.2), -0.2), 4)


def _branch_dynamics(
    branch_eff: LuckPolarity, branch: Branch, void: bool, relations: list[str],
    useful: set[str], unfavorable: set[str],
) -> None:
    """공망/충이 지지 용신·기신의 발현을 바꾼다(실속·사건성). branch_eff를 제자리 갱신.

    방향성(용신/기신)은 유지하고, 공망은 작동력·실속을, 충은 사건화·변동성을 조정한다.
    여기서 void 는 '운 지지 자체가 공망 글자'(전실)다 — 호출측이 대운이면 False 를 넘긴다
    (대운 공망 무시, 2026-10-23).
    같은 충/공망을 _relation_modifier에서 다시 깎지 않는다(이중 감산 방지).
    """
    base = branch_eff.score
    clashes = [r for r in relations if r.startswith("충")]
    has_clash = bool(clashes)
    btype = branch_eff.type

    score, trigger, volatility, reliability = base, 0.0, 0.0, 1.0
    if void and has_clash:  # 비어 있던 것이 충으로 자극 → 사건화, 안정성 낮음
        score *= 0.65
        trigger, volatility, reliability = 1.5, 1.5, 0.5
    elif void:  # 작동력 저하·지연·실속 부족
        score *= 0.60
        volatility, reliability = 1.0, 0.6
    elif has_clash:  # 변화·충돌을 통해 발현
        score *= 0.80
        trigger, volatility, reliability = 1.0, 1.0, 0.85

    # 충 상대(원국 지지) 성격에 따른 방향성(경우 A/B).
    note = ""
    for r in clashes:
        pair = r.split(":", 1)[1].split("-")
        other = pair[1] if pair[0] == str(branch) else pair[0]
        nel = str(BRANCH_ELEMENT[Branch(other)])
        if btype == "용신" and nel in unfavorable:
            note, trigger = f" · 원국 기신({nel}) 충거(정리)", trigger + 0.5
        elif btype == "기신" and nel in useful:
            note, volatility = f" · 원국 용신({nel}) 기반 손상", volatility + 0.5

    label = ""
    if btype in ("용신", "기신"):
        kind = "용신운" if btype == "용신" else "기신운"
        # 운 지지가 공망 글자 = 전실(塡實, 공망 글자 유입). 이벤트 엔진의 '충발'(운 지지가 원국
        # 공망지를 충)과 용어가 겹치지 않게 '전실·충'으로 부른다(2026-10-23). 감산 계수(×0.60·
        # ×0.65)는 사례집 적중률 측정(P4) 전까지 유지.
        if void and has_clash:
            label = f"전실·충 {kind}"
        elif void:
            label = f"전실 {kind}"
        elif has_clash:
            label = "충발 용신운" if btype == "용신" else "충동 기신운"

    branch_eff.base_score = round(base, 4)
    branch_eff.score = round(score, 4)
    branch_eff.is_void = void
    branch_eff.has_clash = has_clash
    branch_eff.branch_label = (label + note) if label else note.lstrip(" ·").strip()
    branch_eff.event_trigger = round(trigger, 2)
    branch_eff.volatility = round(volatility, 2)
    branch_eff.reliability = round(reliability, 2)


def _luck_label(stem_t: str, branch_t: str, strong_relation: bool) -> tuple[str, str, str]:
    """천간/지지 용신관계 조합 → (code, 한글 라벨, 요약)."""
    if stem_t == "용신" and branch_t == "용신":
        return ("pure_yongsin_luck", "강한 용신운",
                "천간·지지가 모두 용신 — 기회와 실제 기반이 함께 좋아지는 운")
    if stem_t == "기신" and branch_t == "기신":
        return ("pure_gisin_luck", "강한 기신운",
                "천간·지지가 모두 기신 — 현실 부담이 크고 사건화되기 쉬운 운")
    if stem_t == "용신" and branch_t == "기신":
        return ("mixed_yongsin_surface", "천간 용신·지지 기신(혼합)",
                "겉으로 기회·도움이 보이나 현실 기반은 부담이 함께 오는 운")
    if stem_t == "기신" and branch_t == "용신":
        return ("mixed_gisin_surface", "천간 기신·지지 용신(혼합)",
                "초반엔 압박이 드러나나 실제 기반은 회복되는 운")
    if "용신" in (stem_t, branch_t):
        return ("partial_yongsin", "용신운(부분)",
                "천간·지지 중 한쪽만 용신이라 작동이 부분적인 운")
    if "기신" in (stem_t, branch_t):
        return ("partial_gisin", "기신운(부분)",
                "천간·지지 중 한쪽만 기신이라 압박이 부분적인 운")
    if strong_relation:
        return ("trigger_luck", "변동·트리거운",
                "용신·기신색은 옅으나 충·합·공망 자극으로 변동이 큰 운")
    return ("neutral_luck", "평운", "용신·기신 작용이 뚜렷하지 않은 운")


def _coarse_alignment(code: str) -> str:
    """세분 라벨 → 기존 coarse 라벨(용신운/기신운/혼합/평운) 호환."""
    if code in ("pure_yongsin_luck", "partial_yongsin"):
        return "용신운"
    if code in ("pure_gisin_luck", "partial_gisin", "gisin_mitigated"):
        return "기신운"
    if code in ("mixed_yongsin_surface", "mixed_gisin_surface", "yongsin_overflow_luck"):
        return "혼합"
    return "평운"


def _luck_effect(
    stem: Stem, branch: Branch, useful: set[str], unfavorable: set[str], period_type: str,
    relations: list[str], transformed: list[str], void: bool,
    mitigation: HapMitigation | None = None,
    day_master: Stem | None = None,
) -> dict:
    """천간·지지·관계를 분리 평가하고 가중 점수·세분 라벨을 산출.

    day_master(2026-11-08)는 용신 태과(간여지동) 규칙의 십성군 판정·서술에만 쓴다(None 이면
    군 미상 — 규칙은 적용하되 서술은 일반형).

    지지는 방향(용신/기신) 평가 후 공망·충 동태(_branch_dynamics)로 작동력·사건성을 조정한다.
    mitigation(P1, 플래그 ON일 때만 전달)이 있으면 합거로 묶인 흉 글자의 점수를
    HAP_MITIGATION_FACTOR 배로 낮추고 등급 표기에 '합거 완화'를 병기한다 — 방향(기신)은 유지.
    """
    stem_eff = _stem_effect(stem, useful, unfavorable)
    branch_eff = _branch_effect(branch, useful, unfavorable)
    _branch_dynamics(branch_eff, branch, void, relations, useful, unfavorable)
    mitigated = False
    if mitigation is not None:
        if mitigation.branch_mitigated and branch_eff.type == "기신":
            branch_eff.score = round(branch_eff.score * HAP_MITIGATION_FACTOR, 4)
            branch_eff.branch_label = (
                f"{branch_eff.branch_label} · 합거 완화" if branch_eff.branch_label else "합거 완화"
            )
            mitigated = True
        if mitigation.stem_mitigated and stem_eff.type == "기신":
            stem_eff.score = round(stem_eff.score * HAP_MITIGATION_FACTOR, 4)
            stem_eff.detail = f"{stem_eff.detail} · 합거 완화".lstrip(" ·")
            mitigated = True
    rel_mod = _relation_modifier(transformed, useful, unfavorable)
    harmed = mitigation is not None and (mitigation.stem_harmed or mitigation.branch_harmed)
    if harmed:
        # 희용신 손상·합반 — 원국 길신이 운 글자에 묶여 지원·조절 기능이 약해진다(완화의 대칭).
        rel_mod = round(rel_mod - HAP_HARM_MODIFIER, 4)
    w_s, w_b = _PERIOD_WEIGHTS.get(period_type, (0.4, 0.6))
    score = round(w_s * stem_eff.score + w_b * branch_eff.score + rel_mod, 4)
    strong = branch_eff.has_clash or branch_eff.is_void or any(
        ("완성" in r or "성립" in r) for r in relations
    )
    code, label, summary = _luck_label(stem_eff.type, branch_eff.type, strong)
    if mitigated:
        code, label, summary = _mitigated_label(code, label, summary)
    if harmed:
        summary = f"{summary} · 원국 용·희신이 합으로 묶여 지원·조절 기능 약화(희용신 합반)"
    if HAP_MITIGATION_ENABLED and any(
        r.partition(":")[0] in ("삼합완성", "반합성립", "방합완성")
        and r.partition(":")[2] in unfavorable
        for r in relations
    ):
        # 기신 성국(局) — 점수는 _relation_modifier(변환 오행 −0.1)가 이미 반영, 표기만 덧붙인다.
        summary = f"{summary} · 기신 성국(局) — 불리 오행이 국을 이뤄 기존 불균형 확대"
    # 용신 태과(간여지동) — 같은 용신 오행이 천간·지지에 몰린 운(위 YONGSIN_OVERFLOW_MODE 주석).
    overflow_group = _overflow_group(day_master, stem)
    if _yongsin_overflow_applies(stem_eff.type, branch_eff.type, stem, branch, overflow_group):
        if YONGSIN_OVERFLOW_MODE == "flip":
            score = round(min(score, 0.0) + YONGSIN_OVERFLOW_FLIP, 4)
        else:
            score = round(score * YONGSIN_OVERFLOW_FACTOR, 4)
        code = "yongsin_overflow_luck"
        label = (
            f"용신 태과(간여지동·{overflow_group})" if overflow_group else "용신 태과(간여지동)"
        )
        face = _OVERFLOW_FACE.get(overflow_group or "", "")
        summary = (
            "천간·지지가 같은 용신 오행으로 몰려 기운이 한쪽으로 과한 운(강한 용신운이 아님)"
            + (
                f" — {face}" if face
                else " — 뒷받침 없이 세기만 커져 멈추거나 놀기 쉽고 실속이 적다"
            )
        )
    if branch_eff.branch_label:  # 공망/충 동태를 요약에 덧붙임
        summary = f"{summary} · 지지 {branch_eff.branch_label}"
    return {
        "stem_effect": stem_eff, "branch_effect": branch_eff, "luck_score": score,
        "luck_label_code": code, "luck_label": label, "luck_summary": summary,
        "coarse": _coarse_alignment(code), "rel_mod": rel_mod,
    }


def _apply_structure_background_month(
    eff: dict, pillars: FourPillarsResult, useful: set[str], unfavorable: set[str],
    stem: Stem, branch: Branch, period_type: str,
) -> None:
    """A2 — 운 기둥 개두·절각으로 억제되는 쪽 점수를 STRUCTURE_SUPPRESS_FACTOR 배로 낮춘다.

    충근·통관 부재는 요약 표기만(충 동태·관계 보정이 점수는 이미 반영). eff를 제자리 갱신한다.
    """
    fl = resolve_luck_structure_flags(
        pillars, _fav_map_from_sets(useful, unfavorable),
        luck_stem=str(stem), luck_branch=str(branch),
    )
    if not fl.any:
        return
    stem_eff, branch_eff = eff["stem_effect"], eff["branch_effect"]
    marks: list[str] = []
    if fl.luck_gaedu and branch_eff.score != 0.0:
        branch_eff.score = round(branch_eff.score * STRUCTURE_SUPPRESS_FACTOR, 4)
        marks.append("운 기둥 개두(지지 작용 억제)")
    elif fl.luck_jeolgak and stem_eff.score != 0.0:
        stem_eff.score = round(stem_eff.score * STRUCTURE_SUPPRESS_FACTOR, 4)
        marks.append("운 기둥 절각(천간 작용 억제)")
    if marks:
        w_s, w_b = _PERIOD_WEIGHTS.get(period_type, (0.4, 0.6))
        eff["luck_score"] = round(
            w_s * stem_eff.score + w_b * branch_eff.score + eff.get("rel_mod", 0.0), 4
        )
    if fl.chunggeun_useful:
        marks.append("충근(필요한 천간의 뿌리가 충 — 유지 기반 약화)")
    elif fl.chunggeun_unfavorable:
        marks.append("충근(불리한 기운의 뿌리 정리)")
    if fl.tonggwan_absent:
        marks.append(f"통관 부재({fl.tonggwan_absent})")
    if marks:
        eff["luck_summary"] = f"{eff['luck_summary']} · " + " · ".join(marks)


def _relations_to_chart(stem: Stem, branch: Branch, pillars: FourPillarsResult) -> list[str]:
    """운 간지가 원국과 만드는 형충회합. 형(刑)은 운으로 들어와 완성될 때도 성립시킨다.

    인사신(寅巳申·무은지형)은 원국 일지가 寅·巳·申 중 하나일 때만 성립(일지 관여설).
    축술미·자형·무례지형은 위치 무관(운+원국 글자만 모이면 성립).
    """
    natal_branches = [Branch(p.branch) for p in _natal(pillars)]
    natal_stems = [Stem(p.stem) for p in _natal(pillars)]
    day_branch = Branch(pillars.day.branch)
    out: list[str] = []
    for nb in natal_branches:
        key = frozenset({branch, nb})
        if branch != nb and key in BRANCH_CLASHES:
            out.append(f"충:{branch}-{nb}")
        if branch != nb and key in SIX_COMBINATIONS:
            out.append(f"육합:{branch}-{nb}")
        if branch != nb and key in BRANCH_BREAKS:
            out.append(f"파:{branch}-{nb}")
        if branch != nb and key in BRANCH_HARMS:
            out.append(f"해:{branch}-{nb}")
        if branch != nb and key in PUNISHMENT_MUTUAL:
            out.append(f"무례지형:{branch}-{nb}")
    for ns in natal_stems:
        if stem != ns and frozenset({stem, ns}) in STEM_COMBINATIONS:
            out.append(f"천간합:{stem}-{ns}")
    for members, element, _royal in THREE_HARMONY:
        natal_have = members & set(natal_branches)
        if branch not in members or not natal_have:
            continue
        if (members - {branch}) <= set(natal_branches):
            out.append(f"삼합완성:{element}")
        elif _royal == branch or _royal in natal_have:
            out.append(f"반합성립:{element}")
        else:
            out.append(f"삼합기여:{element}")
    for members, element in DIRECTIONAL_COMBINATIONS:
        natal_have = members & set(natal_branches)
        if branch not in members or not natal_have:
            continue
        if (members - {branch}) <= set(natal_branches):
            out.append(f"방합완성:{element}")
        else:
            out.append(f"방합기여:{element}")
    # 자형: 운 지지가 자형 지지이고 원국에 같은 지지가 있으면(2개 이상) 성립.
    if branch in SELF_PUNISHMENT and branch in natal_branches:
        out.append(f"자형:{branch}")
    # 삼형: 운 지지+원국 지지로 2글자 이상 모이면 성립. 인사신은 일지 조건 충족 시만.
    insashin = frozenset({Branch.IN, Branch.SA, Branch.SIN})
    for triple in PUNISHMENT_TRIPLES:
        if branch not in triple:
            continue
        others = (triple - {branch}) & set(natal_branches)
        if not others:
            continue
        if triple == insashin and day_branch not in insashin:
            continue
        partners = "".join(str(o) for o in others)
        out.append(f"삼형:{branch}-{partners}")
    return out


def _transformed_elements(branch: Branch, pillars: FourPillarsResult) -> list[str]:
    """운 지지가 원국과 육합/삼합/방합으로 만들어내는 변환 오행(target element).

    T-3(2026-10-25 데굴님 승인, 실험 플래그 `HAP_EXPERIMENTS["luck_transform_requires_tier"]`):
    ON 이면 '합국 성립 ≠ 합화' 원칙대로 정본 판정기(`resolve_branch_hap`)의 化 등급이 confirmed
    인 육합·삼합만, 그리고 방합 완성(강화)만 변환 오행으로 넣는다 — 종전에는 반합·공합·조건부
    합까지 결과 오행을 ±0.1 운 점수에 가산했다. 대운·세운·월운·일운 모두 이 함수를 거친다.
    """
    from ..relations import hap_modes as _hm

    strict = _hm.HAP_EXPERIMENTS.get("luck_transform_requires_tier")
    exclude_weak = _hm.HAP_EXPERIMENTS.get("luck_transform_exclude_weak")
    if strict or exclude_weak:
        out_t: set[str] = set()
        for r in _hm.resolve_branch_hap(pillars, {}, luck_branches=[branch.value]):
            if not r.luck_origin or not r.transform_element:
                continue
            if r.kind == "directional":
                if r.hap_mode == "strengthen":
                    out_t.add(r.transform_element)
                continue
            if r.kind == "gonghap":
                continue  # 공합은 두 변형 모두 제외(가상 왕지 세력 부여 금지)
            if strict:
                if r.kind in ("six", "three_harmony") and r.transform_tier == "confirmed":
                    out_t.add(r.transform_element)
            elif r.transform_tier != "none":  # 중간안 — 등급 none 만 제외(조건부·왕지 반합 유지)
                out_t.add(r.transform_element)
        return sorted(out_t)
    natal_branches = [Branch(p.branch) for p in _natal(pillars)]
    natal_set = set(natal_branches)
    out: set[str] = set()
    for nb in natal_branches:
        key = frozenset({branch, nb})
        if branch != nb and key in SIX_COMBINATIONS:
            out.add(str(SIX_COMBINATIONS[key]))
    for members, element, _royal in THREE_HARMONY:
        natal_have = members & natal_set
        if branch not in members or not natal_have:
            continue
        if (members - {branch}) <= natal_set or _royal == branch or _royal in natal_have:
            out.add(str(element))
    for members, element in DIRECTIONAL_COMBINATIONS:
        if branch in members and (members - {branch}) <= natal_set:
            out.add(str(element))
    return sorted(out)


def _natal(pillars: FourPillarsResult) -> list:
    items = [pillars.year, pillars.month, pillars.day]
    if pillars.hour is not None:
        items.append(pillars.hour)
    return items


def _gongmang_activation(branch: Branch, pillars: FourPillarsResult) -> list[str]:
    """운 지지가 원국 공망 지지를 자극: 전실(채움)/충(발동)/합(해소)."""
    out: list[str] = []
    for vb in pillars.gongmang_branches:
        vbranch = Branch(vb)
        if branch == vbranch:
            out.append(f"공망전실:{vb}")
            continue
        key = frozenset({branch, vbranch})
        if key in BRANCH_CLASHES:
            out.append(f"공망발동(충):{branch}-{vb}")
        elif key in SIX_COMBINATIONS:
            out.append(f"공망해소(합):{branch}-{vb}")
    return out


def _volatility(relations: list[str]) -> float:
    return round(sum(3.0 if r.startswith("충") else 1.0 for r in relations), 2)


def month_pillar_as_luck(
    pillars: FourPillarsResult, useful: set[str], unfavorable: set[str],
) -> LuckPillar:
    """첫 대운 전 유년 — 통설대로 **월주 간지를 운처럼** 채점한다(2026-11-08 인생 그래프 추세선용).

    period_type 은 'year'(세운과 같은 가중·관계 평가). 조후 블렌드(B안)도 세운과 같은 규칙으로 탄다.
    """
    return _luck_pillar(
        "대운 전", "year", Stem(pillars.month.stem), Branch(pillars.month.branch),
        pillars, Stem(pillars.day.stem), useful, unfavorable,
    )


def _luck_pillar(
    label: str,
    period_type: str,
    stem: Stem,
    branch: Branch,
    pillars: FourPillarsResult,
    dm: Stem,
    useful: set[str],
    unfavorable: set[str],
    solar_range: str | None = None,
) -> LuckPillar:
    rels = _relations_to_chart(stem, branch, pillars)
    elements = {str(STEM_ELEMENT[stem]), str(BRANCH_ELEMENT[branch])}
    gong = _gongmang_activation(branch, pillars)
    transformed = _transformed_elements(branch, pillars)
    void = str(branch) in set(pillars.gongmang_branches) and not TRANSIT_VOID_DISCOUNT_DISABLED
    mitigation = (
        resolve_hap_mitigation(
            pillars, _fav_map_from_sets(useful, unfavorable),
            luck_stem=str(stem), luck_branch=str(branch),
        )
        if HAP_MITIGATION_ENABLED else None
    )
    eff = _luck_effect(
        stem, branch, useful, unfavorable, period_type, rels, transformed, void, day_master=dm,
        mitigation=mitigation,
    )
    if STRUCTURE_BACKGROUND_ENABLED:
        _apply_structure_background_month(
            eff, pillars, useful, unfavorable, stem, branch, period_type,
        )
    if period_type == "year":
        _apply_climate_blend(eff, pillars, branch, "year")  # B안(기본 off) — 월운·일운 제외
    return LuckPillar(
        label=label,
        period_type=period_type,
        ganji=f"{stem}{branch}",
        stem=str(stem),
        branch=str(branch),
        stem_ten_god=str(ten_god(dm, stem)),
        branch_ten_god=str(ten_god(dm, main_hidden_stem(branch))),
        twelve_unseong=twelve_unseong(dm, branch),
        raw_elements=sorted(elements),
        relations_to_chart=rels,
        gongmang_activation=gong,
        yongsin_alignment=eff["coarse"],
        stem_effect=eff["stem_effect"],
        branch_effect=eff["branch_effect"],
        luck_score=eff["luck_score"],
        luck_label=eff["luck_label"],
        luck_label_code=eff["luck_label_code"],
        luck_summary=eff["luck_summary"],
        solar_term_range=solar_range,
        luck_sinsal=sinsal_for_luck(pillars, stem, branch, period_type),
        # 삼재(세운만) — 원국 연지 삼합국 기준 역마/육해/화개 세운. 맥락 라벨 전용(점수 무관).
        samjae=(
            samjae_for(Branch(pillars.year.branch), branch) if period_type == "year" else None
        ),
    )


def _daewoon_start(absolute_instant: datetime, direction: str, table: SolarTermTable) -> float:
    # 대운수: 절기(월령 節)까지의 거리 / 3 (3일=1년). 中氣가 아니라 節 경계를 사용.
    prev_jeol, next_jeol = table.bounding_month_terms(absolute_instant)
    if direction == "forward":
        diff = next_jeol - absolute_instant
    else:
        diff = absolute_instant - prev_jeol
    return max(diff.total_seconds() / 86400.0 / 3.0, 0.0)


def compute_luck_cycles(
    pillars: FourPillarsResult,
    absolute_instant: datetime,
    birth_date: date,
    direction: str,
    useful_elements: set[str],
    unfavorable_elements: set[str],
    table: SolarTermTable,
    reference_date: date | None = None,
    timezone: str = "Asia/Seoul",
) -> LuckCycles:
    dm = Stem(pillars.day.stem)
    step = 1 if direction == "forward" else -1
    month_idx = ganzi_index(Stem(pillars.month.stem), Branch(pillars.month.branch))

    start_exact = _daewoon_start(absolute_instant, direction, table)
    start_age = max(int(round(start_exact)), 0)

    daewoon: list[DaewoonItem] = []
    exact_jiao_un: list[str] = []
    for i in range(10):
        stem, branch = ganzi_from_index(month_idx + step * (i + 1))
        age = start_age + 10 * i
        sdate = _add_years(birth_date, age)
        edate = _add_years(birth_date, age + 10)
        # 정밀 교운일시(소수 나이 기반): 출생 절대시각 + (정확 시작나이 + 10i)년.
        exact_dt = absolute_instant + timedelta(days=(start_exact + 10 * i) * 365.2425)
        exact_jiao_un.append(exact_dt.date().isoformat())
        rels = _relations_to_chart(stem, branch, pillars)
        raw = sorted({str(STEM_ELEMENT[stem]), str(BRANCH_ELEMENT[branch])})
        transformed = _transformed_elements(branch, pillars)
        gong = _gongmang_activation(branch, pillars)
        # 대운 지지가 공망 글자인 것(대운 공망)은 영향을 보지 않는다 — 현대 통설(대운 공망 무시·
        # 세운 공망 일부 인정, 2026-10-23 데굴님). 전실 신호(gong)와 '대운 지지 공망' 사실 명시는
        # 그대로 두고 지지 점수 감산·is_void 라벨만 끈다. 세운·월운·일운은 _luck_pillar 그대로.
        void = False
        eff = _luck_effect(
            stem, branch, useful_elements, unfavorable_elements, "daewoon",
            rels, transformed, void, day_master=dm,
        )
        _apply_climate_blend(eff, pillars, branch, "daewoon")  # B안(기본 off)
        # 이 대운 10년의 세운(연동 표시용).
        sew_years = range(birth_date.year + age, birth_date.year + age + 10)
        sewoon = _yearly(pillars, dm, useful_elements, unfavorable_elements, sew_years)
        _attach_daewoon_context(sewoon, eff["luck_score"])  # C6 B/C(플래그 OFF 면 no-op)
        daewoon.append(DaewoonItem(
            index=i, start_age=age, approx_start_date=sdate, approx_end_date=edate,
            ganji=f"{stem}{branch}", stem=str(stem), branch=str(branch),
            stem_ten_god=str(ten_god(dm, stem)),
            branch_ten_god=str(ten_god(dm, main_hidden_stem(branch))),
            twelve_unseong=twelve_unseong(dm, branch),
            relations_to_chart=rels,
            gongmang_activation=gong,
            raw_elements=raw,
            transformed_elements=transformed,
            yongsin_relation=eff["coarse"],
            stem_effect=eff["stem_effect"],
            branch_effect=eff["branch_effect"],
            luck_score=eff["luck_score"],
            luck_label=eff["luck_label"],
            luck_label_code=eff["luck_label_code"],
            luck_summary=eff["luck_summary"],
            volatility_score=_volatility(rels),
            luck_sinsal=sinsal_for_luck(pillars, stem, branch),
            sewoon=sewoon,
        ))

    cycles = LuckCycles(
        direction=direction,
        start_age=start_age,
        start_age_exact=round(start_exact, 3),
        daewoon_table=daewoon,
        trace={
            "rule": "3일=1년 절기거리",
            "month_pillar_index": month_idx,
            "exact_jiao_un_dates": exact_jiao_un,
            "approx_date_note": "approx_*_date는 정수나이 기반 근사; 정밀일은 exact_jiao_un_dates",
        },
    )

    if reference_date is not None:
        before_birthday = (reference_date.month, reference_date.day) < (
            birth_date.month, birth_date.day
        )
        current_age = reference_date.year - birth_date.year - (1 if before_birthday else 0)
        cycles.current_age = current_age
        cycles.current_year = reference_date.year
        cycles.current_month = reference_date.month
        for item in daewoon:
            if item.start_age <= current_age < item.start_age + 10:
                cycles.current_daewoon_index = item.index
                break
        cycles.yearly_luck = _yearly(
            pillars, dm, useful_elements, unfavorable_elements,
            range(reference_date.year - 4, reference_date.year + 6),
        )
        if SEWOON_DAEWOON_CONTEXT_ENABLED:
            dw_by_year = daewoon_score_by_year(daewoon)
            for sp in cycles.yearly_luck:
                _attach_daewoon_context([sp], dw_by_year.get(int(sp.label)))
        cycles.monthly_luck = _monthly(
            pillars, dm, useful_elements, unfavorable_elements,
            reference_date.year, table, timezone
        )
        cycles.daily_luck = _daily(
            pillars, dm, useful_elements, unfavorable_elements,
            reference_date.year, reference_date.month,
        )

    return cycles


def _yearly(pillars, dm, useful, unfavorable, years) -> list[LuckPillar]:
    out = []
    for y in years:
        stem, branch = year_ganzi(y)
        out.append(_luck_pillar(str(y), "year", stem, branch, pillars, dm, useful, unfavorable))
    return out


def _monthly(
    pillars, dm, useful, unfavorable, year: int, table: SolarTermTable,
    timezone: str = "Asia/Seoul",
) -> list[LuckPillar]:
    out = []
    year_stem, _yb = year_ganzi(year)
    tz = ZoneInfo(timezone)
    for inst, name, branch in table.month_terms_in_solar_year(year):
        offset = MONTH_BRANCH_ORDER.index(branch)
        stem = STEMS[(STEM_INDEX[MONTH_STEM_START[year_stem]] + offset) % 10]
        local = inst.astimezone(tz)
        label = f"{local.year}-{local.month:02d}"
        out.append(_luck_pillar(
            label, "month", stem, branch, pillars, dm, useful, unfavorable, solar_range=name
        ))
    return out


def _daily_range(pillars, dm, useful, unfavorable, start: date, end: date) -> list[LuckPillar]:
    """[start, end] 구간(양 끝 포함)의 일운을 날짜순으로 만든다. start>end면 빈 목록."""
    out = []
    d = start
    while d <= end:
        stem, branch = day_ganzi(d)
        out.append(_luck_pillar(
            d.isoformat(), "day", stem, branch, pillars, dm, useful, unfavorable
        ))
        d = d + timedelta(days=1)
    return out


def _daily(pillars, dm, useful, unfavorable, year: int, month: int) -> list[LuckPillar]:
    days = _cal.monthrange(year, month)[1]
    return _daily_range(
        pillars, dm, useful, unfavorable, date(year, month, 1), date(year, month, days)
    )


def luck_role_sets(yongsin: Any) -> tuple[set[str], set[str]]:
    """운 판정에 쓰는 (유리 오행, 불리 오행) — 검증 전이라도 최종 역할 배정(용·희 / 기·구) 우선.

    최종 배정이 비어 있으면 후보 목록으로 폴백한다. 서비스 계층과 엔진(절기 기준 월운 보충)이
    같은 기준을 쓰도록 한 곳에 둔다.
    """
    final = yongsin.final or {}
    useful = {v for v in (final.get("yongsin"), final.get("heesin")) if v}
    unfavorable = {v for v in (final.get("gisin"), final.get("gusin")) if v}
    if not useful:
        useful = {c.element for c in yongsin.useful_candidates}
    if not unfavorable:
        unfavorable = {c.element for c in yongsin.unfavorable_candidates}
    return useful, unfavorable


def monthly_luck_for_year(
    pillars: FourPillarsResult,
    day_master: Stem,
    useful: set[str],
    unfavorable: set[str],
    year: int,
    table: SolarTermTable,
    timezone: str = "Asia/Seoul",
) -> list[LuckPillar]:
    """주어진 연도의 월운 12개 — 세운 선택 시 온디맨드 조회용(메인 응답엔 미포함)."""
    return _monthly(pillars, day_master, useful, unfavorable, year, table, timezone)


def yearly_luck_for_range(
    pillars: FourPillarsResult,
    day_master: Stem,
    useful: set[str],
    unfavorable: set[str],
    years: list[int],
    daewoon_table: list[DaewoonItem] | None = None,
) -> list[LuckPillar]:
    """주어진 연도 목록의 세운 — 기본 창(올해±5) 밖 연도를 온디맨드로 채울 때 쓴다.

    막연한 시점 질문의 '올해부터 10년' 연 단위 흐름처럼 기본 yearly_luck 창을 넘는
    구간을 조회하는 용도. 결정론적이라 차트 재계산 없이 세운 간지·점수만 만든다.
    daewoon_table 을 주면(C6 B/C 플래그 ON 일 때) daewoon_context_score 도 채운다 — 기존 호출자는
    생략하므로 None 유지.
    """
    out = _yearly(pillars, day_master, useful, unfavorable, years)
    if SEWOON_DAEWOON_CONTEXT_ENABLED and daewoon_table:
        dw_by_year = daewoon_score_by_year(daewoon_table)
        for sp in out:
            _attach_daewoon_context([sp], dw_by_year.get(int(sp.label)))
    return out


def daily_luck_for_month(
    pillars: FourPillarsResult,
    day_master: Stem,
    useful: set[str],
    unfavorable: set[str],
    year: int,
    month: int,
) -> list[LuckPillar]:
    """주어진 연·월의 일운(날짜별) — 간지달력의 십성·십이운성·신살 오버레이용 온디맨드 조회.

    각 LuckPillar.label은 'YYYY-MM-DD'(민간력 날짜)라 달력 셀과 날짜로 매칭한다.
    """
    return _daily(pillars, day_master, useful, unfavorable, year, month)


def daily_luck_for_range(
    pillars: FourPillarsResult,
    day_master: Stem,
    useful: set[str],
    unfavorable: set[str],
    start: date,
    end: date,
) -> list[LuckPillar]:
    """임의 [start, end] 구간(양 끝 포함)의 일운 — 택일(E10) 등 월 경계를 넘는 구간 조회용.

    기존 ``daily_luck_for_month``가 달력 월 단위로만 일운을 생성해 '7월 4일 이후' 같은
    구간 택일이 불가능하던 결함을 해소한다(2026-06-16). 호출 측이 탐색 윈도우를 정한다.
    """
    return _daily_range(pillars, day_master, useful, unfavorable, start, end)
