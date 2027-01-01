"""오행분포 — visible / hidden_included / effective_force + display_summary 레이어.

버그픽스(saju_v2_five_element_weight_bugfix_spec): 지장간은 '추가'가 아니라 '분배'다 —
지지별 지장간 가중치 합은 1.0. 월령(월지) 보정은 본기에만 강하게 적용하고 중기/여기는 cap.
표면(visible)에 없고 지장간에만 있는 오행은 '암장(hidden-only)'으로 분리 표기한다.
관계/병존 보정은 구조작용 단계로 연기.
"""

from __future__ import annotations

from saju_shared_types.constants import (
    BRANCH_ELEMENT,
    BRANCH_KO,
    SEASON_FACTOR,
    STEM_ELEMENT,
    STEM_KO,
    hidden_stems_for,
    ten_god,
)
from saju_shared_types.enums import Element, Stem
from saju_shared_types.pillars import FourPillarsResult

from .._chart import (
    BRANCH_POS_WEIGHT,
    DIST_BRANCH_WEIGHT,
    DIST_STEM_WEIGHT,
    STEM_POS_WEIGHT,
    ChartView,
    view,
)

#: 오행 실세력(%)의 과다·결핍 경계. 원국 분포의 `excessive_elements`·`deficient_elements` 가 쓰고,
#: 운을 더한 시점의 상태를 같은 잣대로 볼 때도 이 값을 쓴다(`saju_engines.fortune_balance_shadow`).
EXCESSIVE_PERCENT = 35.0
DEFICIENT_PERCENT = 9.0

_ELEMENTS = [str(e) for e in Element]
_MONTH_MAIN_QI_BONUS = 1.30  # 월령 본기 강화
_NON_MAIN_BONUS_CAP = 1.03  # 중기/여기 보정 상한
_HIDDEN_TYPE_KO = {"main": "정", "middle": "중", "residual": "여"}
# 암장(hidden-only) 출처 표기용 — 위치·단계 한글(전체 표기는 한글 통일).
_POS_JI_KO = {"year": "년지", "month": "월지", "day": "일지", "hour": "시지"}
_STAGE_FULL_KO = {"main": "정기", "middle": "중기", "residual": "여기"}


def _empty() -> dict[str, float]:
    return {e: 0.0 for e in _ELEMENTS}


def _percent(power: dict[str, float]) -> dict[str, float]:
    total = sum(power.values())
    if total <= 0:
        return {e: 0.0 for e in power}
    return {e: round(v / total * 100, 2) for e, v in power.items()}


def _rooting_multiplier(cv: ChartView, stem: Stem) -> float:
    """1.0..1.18 — boost a heavenly stem that has a root among the branches."""
    stem_el = STEM_ELEMENT[stem]
    best = 1.0
    for _pos, branch in cv.branches:
        for hstem, htype, _w in hidden_stems_for(branch):
            strength = {"main": "strong", "middle": "medium", "residual": "weak"}[htype.value]
            if hstem == stem:
                best = max(best, {"strong": 1.18, "medium": 1.12, "weak": 1.06}[strength])
            elif STEM_ELEMENT[hstem] == stem_el:
                best = max(best, {"strong": 1.12, "medium": 1.08, "weak": 1.04}[strength])
    return best


def _exposure_multiplier(cv: ChartView, hidden_stem: Stem) -> float:
    if hidden_stem in cv.heavenly_stems:
        return 1.15
    if str(STEM_ELEMENT[hidden_stem]) in cv.heavenly_elements:
        return 1.08
    return 1.0


def _position_ratio_element(cv: ChartView, include_day_master: bool) -> dict[str, float]:
    """표시용 오행 분포율 — 자리별 가중치 × 지장간 비율(월령/투간/공망 미적용), 100% 정규화.

    include_day_master=True → 원국 오행(일간 포함, raw 110), False → 환경 오행(일간 제외, 100).
    """
    acc = _empty()
    for pos, stem in cv.stems:
        if pos == "day" and not include_day_master:
            continue
        acc[str(STEM_ELEMENT[stem])] += DIST_STEM_WEIGHT[pos]
    for pos, branch in cv.branches:
        for hstem, _kind, ratio in hidden_stems_for(branch):
            acc[str(STEM_ELEMENT[hstem])] += DIST_BRANCH_WEIGHT[pos] * ratio
    return _percent(acc)


def _season_adjusted_strength(cv: ChartView) -> dict[str, float]:
    """월령 보정 오행 세력 — 환경 오행 분포(일간 제외) × SEASON_FACTOR[월지], 100% 정규화.

    세력 판단용(신강약/용신)이며, 표시용 오행/십성 분포 그래프에는 섞지 않는다.
    """
    env = _position_ratio_element(cv, include_day_master=False)  # 일간 제외 환경 오행 %
    factor = SEASON_FACTOR[cv.month_branch]
    adjusted = {e: env[e] * factor[Element(e)] for e in _ELEMENTS}
    return _percent(adjusted)


def _hidden_sources(cv: ChartView) -> dict[str, list[str]]:
    """오행별 지장간 출처(표면 유무와 무관). 예: 土 → [申여戊, 巳여戊]."""
    m: dict[str, list[str]] = {e: [] for e in _ELEMENTS}
    for _pos, branch in cv.branches:
        for hstem, htype, _w in hidden_stems_for(branch):
            m[str(STEM_ELEMENT[hstem])].append(
                f"{branch}{_HIDDEN_TYPE_KO[htype.value]}{hstem}"
            )
    return {e: s for e, s in m.items() if s}


def compute_element_distribution(pillars: FourPillarsResult) -> dict:
    cv = view(pillars)

    # Layer 1: raw_visible — simple count of stems + branch surface elements.
    raw = _empty()
    for _pos, stem in cv.stems:
        raw[str(STEM_ELEMENT[stem])] += 1.0
    for _pos, branch in cv.branches:
        raw[str(BRANCH_ELEMENT[branch])] += 1.0

    # Layer 2: hidden_base — stems (1.0) + branch hidden stems (pillar weights).
    hidden_base = _empty()
    for _pos, stem in cv.stems:
        hidden_base[str(STEM_ELEMENT[stem])] += 1.0
    for _pos, branch in cv.branches:
        for hstem, _htype, w in hidden_stems_for(branch):
            hidden_base[str(STEM_ELEMENT[hstem])] += w

    # Layer 3: effective_force. 지장간은 지지별 budget(합=1.0)으로 분배.
    eff = _empty()
    void = set(pillars.gongmang_branches)  # 공망: 0.85배(제거하지 않음)
    rooting_trace: dict[str, float] = {}
    exposure_trace: dict[str, float] = {}
    month_bonus_trace: list[str] = []
    void_trace: list[str] = []
    for pos, stem in cv.stems:
        w = STEM_POS_WEIGHT[pos]
        if w == 0:  # day master excluded as reference point
            continue
        mult = _rooting_multiplier(cv, stem)
        if mult != 1.0:
            rooting_trace[f"{pos}:{stem}"] = round(mult, 4)
        eff[str(STEM_ELEMENT[stem])] += w * mult
    for pos, branch in cv.branches:
        for hstem, htype, budget in hidden_stems_for(branch):  # budget: 지지별 합=1.0
            is_main = htype.value == "main"
            base = BRANCH_POS_WEIGHT[pos] * budget
            if pos == "month" and is_main:
                base *= _MONTH_MAIN_QI_BONUS  # 월령 본기에만 강한 보정
                month_bonus_trace.append(f"{pos}:{branch}:{hstem}")
            exp = _exposure_multiplier(cv, hstem)
            if not is_main:
                exp = min(exp, _NON_MAIN_BONUS_CAP)  # 중기/여기 cap
            if exp != 1.0:
                exposure_trace[f"{pos}:{branch}:{hstem}"] = round(exp, 4)
            base *= exp
            if str(branch) in void:
                base *= 0.85  # 공망 보정(글자는 유지)
                void_trace.append(f"{pos}:{branch}")
            eff[str(STEM_ELEMENT[hstem])] += base
    eff = {e: round(v, 4) for e, v in eff.items()}

    trace = {
        "position_weights": {"stem": STEM_POS_WEIGHT, "branch": BRANCH_POS_WEIGHT},
        "hidden_weight": "지지별 budget(합=1.0)",
        "month_main_qi_bonus": {"factor": _MONTH_MAIN_QI_BONUS, "applied_to": month_bonus_trace},
        "non_main_bonus_cap": _NON_MAIN_BONUS_CAP,
        "rooting_multipliers": rooting_trace,
        "exposure_multipliers": exposure_trace,
        "void_modifier": {"factor": 0.85, "applied_to": sorted(set(void_trace))},
        "deferred_modifiers": ["relation", "coexistence"],
    }

    percent = _percent(eff)
    strongest = max(percent, key=lambda e: percent[e])
    weakest = min(percent, key=lambda e: percent[e])
    excessive = [e for e, p in percent.items() if p > EXCESSIVE_PERCENT]
    deficient = [e for e, p in percent.items() if p < DEFICIENT_PERCENT]

    # 암장(hidden-only): 표면(visible)엔 없고 지장간에만 존재하는 오행.
    hidden_only = _hidden_only_elements(cv, raw, hidden_base)
    hidden_only_names = [h["element"] for h in hidden_only]
    # 표시용(display) 분포 — **단순 표면 글자 수** 기준(위치가중치 미사용). 사용자 화면 기본값.
    # raw = 천간 8글자(일간 포함) + 지지 표면. 시간 모름이면 이미 시주가 빠져 있어 정규화 자연 처리.
    visible_percent = _percent(raw)
    # 일간 제외 버전(필요 시): 일간 1글자만 제외.
    raw_wo_dm = dict(raw)
    raw_wo_dm[str(STEM_ELEMENT[cv.day_master])] -= 1.0
    visible_percent_without_day_master = _percent(raw_wo_dm)
    hidden_support = _hidden_sources(cv)
    deficient_visible = [e for e in _ELEMENTS if raw[e] == 0]
    present = [e for e in _ELEMENTS if raw[e] > 0]
    max_cnt = max((raw[e] for e in present), default=0.0)
    min_cnt = min((raw[e] for e in present), default=0.0)
    # tie 안전: 표면 최강/최약을 배열로(개수 동률 처리).
    strongest_visible_elements = [e for e in present if raw[e] == max_cnt]
    weakest_visible_elements = [e for e in present if raw[e] == min_cnt]
    warnings = [
        f"{name}은 지장간에만 존재(암장)하므로 화면 분포에서 강한 오행으로 보지 않습니다."
        for name in hidden_only_names
    ]
    display_summary = {
        "visible_counts": raw,
        "visible_percent": visible_percent,
        "strongest_visible_elements": strongest_visible_elements,
        "weakest_visible_elements": weakest_visible_elements,
        "strongest_effective": strongest,
        "hidden_only_elements": hidden_only_names,
        "deficient_visible_elements": deficient_visible,
        "excessive_effective_elements": excessive,
        "warnings": warnings,
    }

    return {
        "raw_visible": raw,
        "hidden_base": {e: round(v, 4) for e, v in hidden_base.items()},
        "effective_force": eff,
        "effective_percent": percent,
        # 표시용 분포율(자리별 가중치 × 지장간 비율).
        "distribution_total": _position_ratio_element(cv, include_day_master=True),
        "distribution_environment": _position_ratio_element(cv, include_day_master=False),
        # 세력 판단용(월령 보정). 표시 분포엔 미적용.
        "season_adjusted_element_strength": _season_adjusted_strength(cv),
        "visible_percent": visible_percent,
        "visible_percent_without_day_master": visible_percent_without_day_master,
        "strongest_element": strongest,
        "weakest_element": weakest,
        "excessive_elements": excessive,
        "deficient_elements": deficient,
        "hidden_only_elements": hidden_only,
        "hidden_support": hidden_support,
        "display_summary": display_summary,
        "calculation_trace": trace,
    }


def _hidden_only_elements(
    cv: ChartView, raw: dict[str, float], hidden_base: dict[str, float]
) -> list[dict]:
    out: list[dict] = []
    for el in _ELEMENTS:
        if raw[el] == 0 and hidden_base[el] > 0:
            # 암장은 오행이자 십성 — 위치별로 지장간·오행·십성을 함께 제공(한글 통일).
            sources = [
                {
                    "position": _POS_JI_KO[pos],
                    "branch": BRANCH_KO[branch],
                    "stage": _STAGE_FULL_KO[htype.value],
                    "stem": STEM_KO[hstem],
                    "element": el,  # 木 (오행 색배지·라벨용)
                    "ten_god": str(ten_god(cv.day_master, hstem)),
                }
                for pos, branch in cv.branches
                for hstem, htype, _w in hidden_stems_for(branch)
                if str(STEM_ELEMENT[hstem]) == el
            ]
            out.append({
                "element": el,
                "sources": sources,
                "label": "암장",
                "operability": "low",
            })
    return out
