"""Orchestrate BirthInput → time correction → solar terms → 원국 → ManseV2Result."""

from __future__ import annotations

import hashlib
import json
import threading
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path

from saju_manse_analysis import analyze_chart
from saju_manse_analysis.luck import (
    compute_luck_cycles,
    daily_luck_for_month,
    daily_luck_for_range,
    luck_role_sets,
    monthly_luck_for_year,
    yearly_luck_for_range,
)
from saju_manse_calibration import generate_calibration, score_calibration

import saju_manse_core.pillars.four_pillars as four_pillars
import saju_manse_core.time_correction.true_solar_time as true_solar_time
from saju_engines.amjang_ten_god import amjang_display
from saju_engines.context_reducer import event_ko
from saju_engines.event_engine_v2 import EventEngineV2
from saju_engines.event_scoring import favorability_map_from_model
from saju_engines.folk_direction import enrich_folk_taboos
from saju_engines.pattern_transit import (
    LuckGlyph,
    build_pattern_timeline,
    contested_wealth_summary_note,
    daewoon_ganji_by_year,
    evaluate_pattern_states,
    pattern_change_lines,
)
from saju_engines.samjae_quality import enrich_samjae_quality
from saju_engines.stem_pair_image import stem_pair_display, stem_pair_timeline_rows
from saju_engines.structure_patterns import (
    detect_structure_patterns,
    select_manse_display_patterns,
)
from saju_manse_core.calendar.solar_terms import get_table
from saju_manse_core.pillars.day_pillar import day_pillar
from saju_manse_core.pillars.hour_pillar import hour_pillar_for_branch
from saju_manse_core.time_correction.input_normalizer import normalize
from saju_manse_core.time_correction.time_boundary import hour_branch
from saju_manse_core.time_correction.timezone_resolver import TZDATA_VERSION, resolve
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.calibration import (
    CalibrationEventItem,
    CalibrationResult,
    DeficiencyPairCandidate,
    FeedbackAnswer,
    TraitProbeCandidate,
)
from saju_shared_types.constants import (
    ENGINE_VERSION,
    RULESET_VERSION,
    STEM_ELEMENT,
    STEM_YINYANG,
    group_elements,
)
from saju_shared_types.enums import Branch, Stem, YinYang
from saju_shared_types.event_taxonomy_v2 import EVENT_CATEGORY
from saju_shared_types.events import Confidence
from saju_shared_types.hour_unknown import (
    APPROX_BAND_BRANCHES,
    HOUR_BRANCHES,
    ConsensusItem,
    HourCandidate,
    HourUnknownAnalysis,
    PillarVariant,
)
from saju_shared_types.luck import LuckPillar
from saju_shared_types.manse_result import EngineMetadata, ManseV2Result
from saju_shared_types.pillars import FourPillarsResult
from saju_shared_types.structure_patterns import DetectedPattern, PatternTimeline
from saju_shared_types.time_correction import SolarTermBasis, TimeCorrectionResult
from saju_shared_types.yongsin import YongsinCandidateModel

from ..location import resolve as resolve_location

# 용신 검증 이벤트 검출용 — 이벤트 사전 위치 + 단일 스코어러(지연 초기화).
_DICTS = Path(__file__).resolve().parents[4] / "dictionaries"
_event_scorer: EventEngineV2 | None = None
# EventCandidate.polarity → 검증 기대 극성 라벨.
_POLARITY_EXPECTED = {
    "positive": "positive",
    "negative_or_forced": "negative",
    "conditional": "mixed",
    "neutral": "neutral",
}
# 연도별 후보 사건 상한 — 질문 생성기가 카테고리 다양성·중복 회피로 4건을 고른다(CAL-P3).
_EVENTS_PER_QUESTION = 8
# 검증 질문 표시용 라벨 보수화 — 일부 이벤트는 실제 사건 판정이 아니라 십성·관계 신호에서
# 파생된 proxy 라벨이라 사용자가 구체 사건으로 오인하지 않게 완화한다(노출 전용, 사전 불변).
_CALIB_LABEL_OVERRIDE = {
    "business_start": "독립·사업 기운",
}
# 약한 proxy 판별 — 기여 신호가 전부 십성 baseline(미발동 글자 기본 가감)뿐이면 검증 질문에
# 노출하지 않는다(관계·룰 등 실신호가 하나라도 있어야 노출). 내부 점수에는 그대로 반영된다.
_BASELINE_SIGNAL = "baseline_favorability"


def _scorer() -> EventEngineV2:
    """이벤트 스코어러 단일 인스턴스(사전 1회 로드)."""
    global _event_scorer
    if _event_scorer is None:
        _event_scorer = EventEngineV2(_DICTS)
    return _event_scorer


# 십성 그룹 → 구성 십성/한글 라벨(축 predicate·병합 라벨용 — CAL-P1-b).
_GROUP_TEN_GODS: dict[str, tuple[str, str]] = {
    "officer": ("정관", "편관"), "wealth": ("정재", "편재"),
    "output": ("식신", "상관"), "resource": ("정인", "편인"),
    "peer": ("비견", "겁재"),
}
_ELEMENT_EN: dict[str, str] = {
    "木": "wood", "火": "fire", "土": "earth", "金": "metal", "水": "water",
}


@lru_cache(maxsize=1)
def _pair_question_entries() -> dict[tuple[str, str], dict]:
    """deficiency_pair_questions.json 로드 — (axis_type, axis_id) 인덱스(프로세스 캐시)."""
    data = json.loads(
        (_DICTS / "interpretations" / "deficiency_pair_questions.json").read_text(
            encoding="utf-8"
        )
    )
    return {(e["axis_type"], e["axis_id"]): e for e in data["entries"]}


def _disputed_elements(result: ManseV2Result) -> set[str]:
    """후보 모델 간 역할이 갈리는 오행 — 어느 모델에선 용·희, 다른 모델에선 기·구.

    CAL-P1 축 우선순위 1·2의 런타임 proxy(감수 플래그 축은 테스트 fixture 측 데이터라
    런타임 미접근 — 논쟁 축이 그 상위 개념을 덮는다).
    """
    ya = result.yongsin_analysis
    if ya is None:
        return set()
    fav: set[str] = set()
    unfav: set[str] = set()
    for m in ya.candidate_models:
        fav |= {x for x in (m.yongsin, m.heesin) if x}
        unfav |= {x for x in (m.gisin, m.gusin) if x}
    return fav & unfav


def _deficiency_pair_candidates(result: ManseV2Result) -> list[DeficiencyPairCandidate]:
    """CAL-P1-b axis predicate — 이원 질문 쌍 후보를 우선순위 순으로 만든다(결정론).

    predicate(기존 엔진 값 재사용, 새 임계값 없음):
    - element 축: 표면 부재(raw_visible == 0 — 지장간에 있어도 표면에 없으면 해당.
      이 사례의 '木 지장간 有·표면 無'를 잡는 핵심).
    - ten_god_group 축: 그룹 구성 십성이 모두 visible_absent.
    - 그룹 축의 대상 오행이 동시에 표면 부재면 하나로 병합(구체 문구인 그룹 축 채택,
      engine_basis에 양쪽 기재 — 설계 §6-1 예시와 동일).

    우선순위(§P1-b 확정): 논쟁 축(모델 간 역할 갈림 — 감수 플래그 축의 런타임 proxy)
    > 병합 축(결핍 신호 2중) > 결핍 강도(그룹 세력/분포 오름차순). intent 축은 온보딩
    캘리브레이션에 intent가 없어 미적용. 질문 문구는 사전(reviewed:false 초안)에서만.
    """
    fa = result.force_analysis
    pillars = result.pillars
    if fa is None or pillars is None:
        return []
    entries = _pair_question_entries()
    day_element = STEM_ELEMENT[Stem(pillars.day.stem)]
    group_element = {g: str(el) for g, el in group_elements(day_element).items()}
    visible_absent = set(fa.ten_gods.visible_absent)
    raw_visible = fa.five_elements.raw_visible
    absent_elements = {
        el for el in _ELEMENT_EN if raw_visible.get(el, 0.0) == 0.0
    }
    disputed = _disputed_elements(result)

    candidates: list[tuple[tuple, DeficiencyPairCandidate]] = []
    merged_elements: set[str] = set()
    for group, ten_gods in _GROUP_TEN_GODS.items():
        if not set(ten_gods) <= visible_absent:
            continue
        el = group_element[group]
        entry = entries[("ten_god_group", group)]
        basis = [entry["basis_label"]]
        suppress = [group]
        merged = el in absent_elements
        if merged:
            basis = [entries[("element", _ELEMENT_EN[el])]["basis_label"], *basis]
            suppress.append(_ELEMENT_EN[el])
            merged_elements.add(el)
        severity = fa.ten_gods.groups.get(group, 0.0)
        rank = (0 if el in disputed else 1, 0 if merged else 1, severity, group)
        candidates.append((rank, DeficiencyPairCandidate(
            axis_type="ten_god_group", axis_id=group, axis_element=el,
            engine_basis=basis,
            static_question_text=entry["static_question"],
            transit_question_text=entry["transit_question"],
            suppress_axis_keys=suppress,
        )))
    for el in absent_elements - merged_elements:
        en = _ELEMENT_EN[el]
        entry = entries[("element", en)]
        severity = fa.five_elements.distribution_total.get(el, 0.0)
        rank = (0 if el in disputed else 1, 1, severity, en)
        candidates.append((rank, DeficiencyPairCandidate(
            axis_type="element", axis_id=en, axis_element=el,
            engine_basis=[entry["basis_label"]],
            static_question_text=entry["static_question"],
            transit_question_text=entry["transit_question"],
            suppress_axis_keys=[en],
        )))
    candidates.sort(key=lambda x: x[0])
    return [c for _, c in candidates]


def _daewoon_element_years(result: ManseV2Result) -> dict[str, set[int]]:
    """오행 → 그 오행이 대운에서 활성인 연도 집합(B 앵커 boost용 — CAL-P1-b)."""
    out: dict[str, set[int]] = {}
    if result.luck_cycles is None:
        return out
    for d in result.luck_cycles.daewoon_table:
        years = range(d.approx_start_date.year, d.approx_end_date.year + 1)
        for el in d.raw_elements:
            out.setdefault(el, set()).update(years)
    return out


def _trait_probe_candidates(result: ManseV2Result) -> list[TraitProbeCandidate]:
    """명식 사실 → trait_probe 후보(결정론 predicate) — CAL-P0-b.

    성향 해석 '표현'의 적중도 검수 재료만 만들며 판정·점수와 무관하다(채점 비반영은
    scorer가 보장). 후보 순서 고정(재현성) — cap(기본 1)은 질문 생성기가 적용한다.
    """
    candidates: list[TraitProbeCandidate] = []
    sinsal_names: set[str] = set()
    extras = result.traditional_extras
    if extras is not None and extras.sinsal is not None:
        for names in extras.sinsal.summary.model_dump().values():
            if isinstance(names, list):
                sinsal_names.update(str(n) for n in names)
    if "현침" in sinsal_names:
        candidates.append(TraitProbeCandidate(
            target="communication_style",
            engine_basis=["현침"],
            question_text=(
                "사주에 말·글로 콕 집어 표현하는 정밀한 전달력 신호(현침)가 보여요. "
                "실제로도 생각을 말이나 글로 전하는 일이 편한 편인가요? 즉흥적인 대면 "
                "대화보다 글이나 정리된 설명이 편하다면 '상황에 따라 다르다'를 골라 주세요."
            ),
        ))
    fa = result.force_analysis
    if fa is not None and {"정관", "편관"} <= set(fa.ten_gods.visible_absent):
        candidates.append(TraitProbeCandidate(
            target="decision_style",
            engine_basis=["관성 표면 부재"],
            question_text=(
                "정해진 규칙이나 소속으로 자신을 묶기보다 흘러가는 대로 움직이는 편이라는 "
                "신호(관성이 겉으로 드러나지 않음)가 보여요. 실제 본인도 그런 편인가요?"
            ),
            # CAL-P1 §1-C — 같은 officer 축의 P1 pair가 생성되면 이 후보는 suppress.
            axis_key="officer",
        ))
    return candidates


def _event_items_provider(
    result: ManseV2Result, models: list[YongsinCandidateModel]
) -> Callable[[int], list[CalibrationEventItem]]:
    """연도 → 그 해의 검출 이벤트 목록(모델별 기대 극성 포함) 공급 클로저.

    그 해를 차트 용신으로 스코어링해 표시 이벤트(상위 N, 카테고리 보유분)를 고르고, 후보
    모델마다 fav_override로 재계산한 극성을 이벤트별 기대값으로 싣는다. 연도별로 지연
    계산·캐시한다(질문에 쓰이는 소수 연도만 스코어링).
    """
    scorer = _scorer()
    fav_by_model = {
        m.model_type: fav for m in models if (fav := favorability_map_from_model(m))
    }
    cache: dict[int, list[CalibrationEventItem]] = {}

    def provider(year: int) -> list[CalibrationEventItem]:
        if year in cache:
            return cache[year]
        # 차트 용신으로 그 해 표시 이벤트 선별(상위 N, 카테고리 보유분).
        base = sorted(scorer.score_legacy_years(result, [year]), key=lambda c: -c.score)
        # 모델별 그 해 재계산 극성: {model_type: {event_key: polarity}}.
        per_model = {
            mt: {str(c.event_key): str(c.polarity) for c in scorer.score_legacy_years(
                result, [year], fav_override=fav)}
            for mt, fav in fav_by_model.items()
        }
        items: list[CalibrationEventItem] = []
        seen: set[str] = set()
        for c in base:
            ek = str(c.event_key)
            category = EVENT_CATEGORY.get(c.event_key)
            if category is None or ek in seen:
                continue
            # 약한 proxy(십성 baseline 신호만)인 후보는 검증 질문에서 제외 — 사용자가 사건으로
            # 오인하지 않도록. 관계·룰 등 baseline 외 신호가 하나라도 있으면 노출한다.
            if c.confidence == Confidence.LOW:
                continue
            seen.add(ek)
            expected = {
                mt: _POLARITY_EXPECTED.get(pm.get(ek, "neutral"), "neutral")
                for mt, pm in per_model.items()
            }
            items.append(CalibrationEventItem(
                event_key=ek, category=category,
                label=_CALIB_LABEL_OVERRIDE.get(ek, event_ko(ek)),
                expected_by_model=expected,
            ))
            if len(items) >= _EVENTS_PER_QUESTION:
                break
        cache[year] = items
        return items

    return provider


def _chart_id(birth: BirthInput) -> str:
    """Stable identity for a chart + its calibration question set.

    Identity contract: same person (birth date/time/calendar/leap-month/gender/
    location) + same calculation options (time_options, 대운 방향 설정) + same
    reference YEAR → same chart_id.

    The reference date is hashed at YEAR granularity on purpose: the frontend
    sends ``reference_date = today`` on every visit, while the calibration
    question set depends only on the reference *year*
    (``generate_calibration(..., reference_date.year)``). Hashing the full date
    would silently invalidate client-side calibration answers keyed by chart_id
    the very next day. Full-date-dependent output (현재 나이 기준 세운/월운/일운
    anchoring) is NOT part of chart identity.
    """
    canonical = "|".join(
        str(x)
        for x in (
            birth.calendar_type,
            birth.is_leap_month,
            birth.birth_date,
            birth.birth_time,
            birth.birth_time_unknown,
            birth.birth_place_name,
            birth.latitude,
            birth.longitude,
            birth.timezone,
            birth.gender,
            birth.daewoon_direction_basis,
            birth.manual_daewoon_direction,
            birth.reference_date.year if birth.reference_date is not None else None,
            birth.time_options.model_dump(),
            birth.chart_variant,
            birth.twin_shift,
        )
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def _daewoon_direction(birth: BirthInput, year_stem: Stem) -> str | None:
    """양남음녀 順行 / 음남양녀 逆行 (direction only; full 대운 is a later phase)."""
    if birth.daewoon_direction_basis == "manual":
        return birth.manual_daewoon_direction
    if birth.gender not in ("male", "female"):
        return None
    year_yang = STEM_YINYANG[year_stem] is YinYang.YANG
    male = birth.gender == "male"
    forward = (male and year_yang) or (not male and not year_yang)
    return "forward" if forward else "backward"


def _term_basis_instant(birth: BirthInput, tc, tz) -> datetime:
    """절기 경계 비교 기준.

    진태양시 적용 시 원국의 일·시뿐 아니라 년·월 절기 경계와 대운수도 같은
    chart datetime 기준으로 맞춘다. ``final_chart_datetime``은 naive이므로 출생지
    timezone을 붙여 solar-term table의 UTC instant와 비교 가능한 aware datetime으로 만든다.
    """
    if birth.time_options.apply_true_solar_time:
        return tc.final_chart_datetime.replace(tzinfo=tz.aware_datetime.tzinfo)
    return tz.aware_datetime


def _luck_role_sets(y) -> tuple[set[str], set[str]]:
    """운 판정은 검증 전이라도 최종 역할 배정(용·희 / 기·구)을 우선 사용한다.

    기준은 `saju_manse_analysis.luck.luck_role_sets` 한 곳에 있다(엔진의 절기 기준 월운 보충과
    공용).
    """
    return luck_role_sets(y)


# 시두 경계 민감 임계(초) — 출생기록 ±2~3분 오차로 시주가 바뀔 수 있는 범위(데굴님 감수).
_BOUNDARY_SENSITIVE_SECONDS = 180.0


def _hour_boundary_diagnostics(tc, time_known: bool, opts) -> tuple[list[str], dict, dict]:
    """Flag minute-sensitive hour/day-boundary cases without changing pillars.

    Returns:
        (warnings, trace, fields) — fields 는 TimeCorrectionResult 의 구조화 경계
        필드(hour_boundary_distance_seconds / boundary_sensitive /
        alternative_hour_pillar). 민감 구간이면 경계 반대편 시각으로 시주를 재산출해
        '기록 오차 시 바뀔 수 있는 시주'를 제공한다(2026-07-13 데굴님 감수 P5).
    """
    if not time_known:
        return (
            ["time_unknown: 시주·시지 기반 관계/신살은 확정할 수 없습니다."],
            {"time_unknown": True},
            {},
        )
    dt = tc.final_chart_datetime
    minutes = dt.hour * 60 + dt.minute + dt.second / 60
    # Hour branches turn every odd hour: 23, 01, 03 ... 21. Include 23:00 of the
    # previous day as -60 minutes so births just after midnight are measured well.
    boundaries = [-60] + [60, 180, 300, 420, 540, 660, 780, 900, 1020, 1140, 1260, 1380]
    closest = min(boundaries, key=lambda b: abs(minutes - b))
    delta = round(minutes - closest, 2)
    abs_delta = abs(delta)
    delta_seconds = round(delta * 60, 1)
    sensitive = abs(delta_seconds) <= _BOUNDARY_SENSITIVE_SECONDS
    fields: dict = {
        "hour_boundary_distance_seconds": delta_seconds,
        "boundary_sensitive": sensitive,
    }
    if sensitive:
        # 경계 반대편(±1초 여유) 시각의 시주 — 자시/일경계 규칙까지 동일하게 재산출.
        if delta >= 0:
            alt_dt = dt - timedelta(seconds=delta_seconds + 1)
        else:
            alt_dt = dt + timedelta(seconds=-delta_seconds + 1)
        alt_day_stem, _ = day_pillar(alt_dt, opts.day_boundary_rule, opts.ja_hour_rule)
        alt_s, alt_b = hour_pillar_for_branch(alt_day_stem, hour_branch(alt_dt))
        fields["alternative_hour_pillar"] = f"{alt_s}{alt_b}"
    warnings: list[str] = []
    if abs_delta <= 10:
        warnings.append(f"hour_boundary_sensitive: 시주 경계 {abs_delta:.1f}분 이내")
    day_delta = min(abs(minutes), abs(minutes - 24 * 60), abs(minutes - 23 * 60))
    if day_delta <= 10:
        warnings.append(f"day_boundary_sensitive: 일주/자시 경계 {day_delta:.1f}분 이내")
    return warnings, {
        "time_unknown": False,
        "minutes_from_nearest_hour_boundary": delta,
        "within_10_minutes": abs_delta <= 10,
    }, fields


# In-process memoization of calculate(). calibrate_feedback / luck_months /
# luck_days each deterministically recompute the full pipeline (analysis +
# calibration generation + 100+ luck pillars) per request, and the calendar UI
# calls luck_days once per month navigation — caching makes those O(1) lookups.
#
# Key: the FULL canonical serialized BirthInput (model_dump_json), NOT the
# year-granular chart_id — calculate() output depends on the full
# reference_date (세운/월운 anchoring), so a coarser key would serve stale luck
# data. Bounded OrderedDict-LRU (maxsize 64) so memory stays flat under varied
# inputs; threading.Lock because FastAPI may run sync endpoints in a thread
# pool, and OrderedDict mutation is not thread-safe.
_CACHE_MAXSIZE = 64
_cache: OrderedDict[str, ManseV2Result] = OrderedDict()
_cache_lock = threading.Lock()


def calculate(birth: BirthInput) -> ManseV2Result:
    """Compute (or fetch from the in-process LRU cache) the full manse result.

    Deterministic for a given BirthInput; cached results are shared objects and
    must be treated as read-only by callers.
    """
    key = birth.model_dump_json()
    with _cache_lock:
        cached = _cache.get(key)
        if cached is not None:
            _cache.move_to_end(key)
            return cached
    result = _calculate(birth)
    with _cache_lock:
        _cache[key] = result
        _cache.move_to_end(key)
        while len(_cache) > _CACHE_MAXSIZE:
            _cache.popitem(last=False)
    return result


def _calculate(birth: BirthInput) -> ManseV2Result:
    """Run the full pipeline: time correction → 원국 → 분석 → 대운/보정 질문."""
    table = get_table()
    opts = birth.time_options

    loc = resolve_location(
        birth.birth_place_name, birth.latitude, birth.longitude, birth.timezone
    )
    # 시간 미상 + 후보 범위(추정 시진·변형 선택·시간대)가 있으면 연·월·일주의 기준 시각을 정오가
    # 아니라 그 범위의 대표 시각으로 잡는다 — 경계 당일에 고른 변형이 실제 표시 명식이 되게 한다.
    # 시주는 여전히 만들지 않는다(time_known=False 고정). manse_core 는 건드리지 않는 어댑터 처리.
    anchor_birth, force_unknown = _unknown_anchor(birth)
    norm = normalize(anchor_birth)
    if force_unknown:
        norm.time_known = False
        norm.warnings.append(
            "time_unknown: hour pillar suppressed; candidate-range anchor used for date stability"
        )
    calc_naive = norm.naive_local_datetime
    twin_adjusted = birth.chart_variant == "twin_adjusted" and birth.twin_shift != 0
    if twin_adjusted:
        calc_naive = calc_naive + timedelta(minutes=birth.twin_shift)
    tz = resolve(calc_naive, loc.iana_timezone)
    tc = true_solar_time.compute(calc_naive, loc.longitude, tz, opts)

    absolute_instant = tz.aware_datetime  # civil instant, tz-aware
    term_basis_instant = _term_basis_instant(birth, tc, tz)
    pillars, term_info = four_pillars.compute(
        absolute_instant=term_basis_instant,
        final_local=tc.final_chart_datetime,
        time_known=norm.time_known,
        day_boundary_rule=opts.day_boundary_rule,
        ja_hour_rule=opts.ja_hour_rule,
        table=table,
        warnings=norm.warnings + tz.warnings + tc.warnings,
    )

    # Civil vs true-solar hour-pillar comparison (only meaningful with a time).
    std_hp: str | None = None
    ts_hp: str | None = None
    hour_changed = False
    if norm.time_known:
        civil_day_stem, _ = day_pillar(
            tc.civil_datetime, opts.day_boundary_rule, opts.ja_hour_rule
        )
        ts_day_stem, _ = day_pillar(
            tc.true_solar_datetime, opts.day_boundary_rule, opts.ja_hour_rule
        )
        cs, cb = hour_pillar_for_branch(civil_day_stem, Branch(tc.civil_hour_branch))
        ts_s, ts_b = hour_pillar_for_branch(ts_day_stem, Branch(tc.true_solar_hour_branch))
        std_hp = f"{cs}{cb}"
        ts_hp = f"{ts_s}{ts_b}"
        hour_changed = std_hp != ts_hp
        if hour_changed:
            pillars.warnings.append(
                f"true_solar_time_changes_hour: {std_hp}(일반시) → {ts_hp}(진태양시)"
            )

    boundary_warnings, boundary_trace, boundary_fields = _hour_boundary_diagnostics(
        tc, norm.time_known, opts
    )
    time_correction = TimeCorrectionResult(
        input_datetime_local=norm.naive_local_datetime,
        calendar_type=birth.calendar_type,
        lunar_converted_solar_date=norm.lunar_converted_solar_date,
        is_leap_month=norm.is_leap_month,
        birth_place_name=loc.name,
        latitude=loc.latitude,
        longitude=loc.longitude,
        timezone=loc.iana_timezone,
        timezone_offset_minutes=tz.total_offset_minutes,
        daylight_saving_applied=tz.dst_applied and opts.apply_daylight_saving,
        local_time_status=tz.local_time_status,
        standard_meridian=tc.standard_meridian,
        longitude_correction_minutes=round(tc.longitude_correction_minutes, 4),
        equation_of_time_minutes=round(tc.equation_of_time_minutes, 4),
        true_solar_datetime=tc.true_solar_datetime,
        final_chart_datetime=tc.final_chart_datetime,
        standard_time_hour_pillar=std_hp,
        true_solar_time_hour_pillar=ts_hp,
        hour_pillar_changed_by_true_solar_time=hour_changed,
        date_changed_by_true_solar_time=tc.date_changed_by_true_solar_time,
        day_boundary_rule=opts.day_boundary_rule,
        ja_hour_rule=opts.ja_hour_rule,
        warnings=tc.warnings,
        **boundary_fields,
    )
    time_correction.warnings.extend(boundary_warnings)

    prev_term, next_term = term_info.prev_term, term_info.next_term
    solar_basis = SolarTermBasis(
        previous_term_name=prev_term[1],
        previous_term_datetime=prev_term[0],
        next_term_name=next_term[1],
        next_term_datetime=next_term[0],
        month_branch=str(term_info.month_branch),
        month_pillar_confirmed=pillars.month.ganji,
        birth_after_month_term=True,
        solar_terms_version=table.version,
    )

    year_stem = Stem(pillars.year.stem)
    input_summary = {
        "calendar_type": birth.calendar_type,
        "birth_date": birth.birth_date.isoformat(),
        "birth_time": birth.birth_time.isoformat() if birth.birth_time else None,
        "birth_time_unknown": not norm.time_known,
        "birth_place_name": loc.name,
        "gender": birth.gender,
        "daewoon_direction": _daewoon_direction(birth, year_stem),
        "chart_variant": birth.chart_variant,
        "twin_shift": birth.twin_shift,
    }

    metadata = EngineMetadata(
        engine_version=ENGINE_VERSION,
        ruleset_version=RULESET_VERSION,
        tzdata_version=TZDATA_VERSION,
        solar_terms_version=table.version,
    )

    chart_analysis = analyze_chart(pillars, birth.gender)

    # 출생시간 미상 — 12시진(또는 시간대/추정 시진) 후보 비교. 운 계산 **앞**에서 돌려 용희신이
    # 후보 간 갈리면 운 극성(용신운/기신운)도 중립으로 둔다(2026-10-06 데굴님 원칙: 불완전 정보는
    # 확정이 아니다). 후보 계산은 캐시를 타 1회 비용(약 3초)만 든다.
    hour_unknown_analysis: HourUnknownAnalysis | None = None
    if not norm.time_known:
        hour_unknown_analysis = _hour_unknown_analysis(birth, pillars, chart_analysis)

    direction = _daewoon_direction(birth, year_stem)
    luck_cycles = None
    if direction is not None:
        useful_elements, unfavorable_elements = _luck_role_sets(chart_analysis.yongsin)
        if (hour_unknown_analysis is not None
                and hour_unknown_analysis.is_unconfirmed("useful_gods")):
            useful_elements, unfavorable_elements = set(), set()  # 운 카드 극성 중립(평운)
        luck_cycles = compute_luck_cycles(
            pillars=pillars,
            absolute_instant=term_basis_instant,
            birth_date=tc.civil_datetime.date(),
            direction=direction,
            useful_elements=useful_elements,
            unfavorable_elements=unfavorable_elements,
            table=table,
            reference_date=birth.reference_date,
            timezone=loc.iana_timezone,
        )

    result = ManseV2Result(
        chart_id=_chart_id(birth),
        input_summary=input_summary,
        time_correction=time_correction,
        solar_term_basis=solar_basis,
        pillars=pillars,
        force_analysis=chart_analysis.force,
        structure_analysis=chart_analysis.structure,
        geokguk=chart_analysis.geokguk,
        yongsin_analysis=chart_analysis.yongsin,
        luck_cycles=luck_cycles,
        calibration=None,
        traditional_extras=chart_analysis.traditional,
        hour_unknown=hour_unknown_analysis,
        metadata=metadata,
        trace={
            "absolute_instant_utc": absolute_instant.astimezone(UTC).isoformat(),
            "solar_term_basis_instant_utc": term_basis_instant.astimezone(UTC).isoformat(),
            "final_chart_datetime": tc.final_chart_datetime.isoformat(),
            "standard_datetime": tc.standard_datetime.isoformat(),
            "twin_adjustment": {
                "applied": twin_adjusted,
                "shift_minutes": birth.twin_shift if twin_adjusted else 0,
                "calculation_datetime": calc_naive.isoformat(),
            },
            "boundary_diagnostics": boundary_trace,
        },
    )

    # 삼재 quality(복/평/악·강도·겹삼재) — 세운 카드용, 기존 운 점수 불변(docs/18 §4-2).
    enrich_samjae_quality(result)
    # 민속 흉방(삼살·대장군·태세·세파) — 세운 카드 배지용 추가 정보, 점수 불변(docs/19 §5).
    enrich_folk_taboos(result)
    # 원국 구조 배합(상관생재·재다신약·재극인 등) — 만세력 화면 '원국 구조 상세' 노출용.
    # 감지 전체가 아니라 화면 선별본만 싣고, 점수·용신·이벤트에는 관여하지 않는다
    # (inert, 2026-10-17).
    # 시주 미상이면 detect 가 '후보 전부 일치' 패턴만 남긴다. 3기둥에서는 안 보이지만 후보 전부에서
    # 성립하는 패턴은 첫 후보 결과에서 가져와 보탠다(후보 결과는 LRU 캐시에 있다).
    detected = detect_structure_patterns(result)
    if hour_unknown_analysis is not None and hour_unknown_analysis.candidates:
        cand_sets = (set(c.structure_pattern_ids) for c in hour_unknown_analysis.candidates)
        agreed = set.intersection(*cand_sets)
        missing = agreed - {d.pattern_id for d in detected}
        if missing:
            first_hb = hour_unknown_analysis.candidates[0].hour_branch
            first = calculate(candidate_birth(birth, first_hb))
            detected += [d for d in detect_structure_patterns(first) if d.pattern_id in missing]
            detected.sort(key=lambda d: d.strength, reverse=True)
    result.structure_patterns = select_manse_display_patterns(detected)
    # 암장 십성(2026-12-29) — 십성군이 천간·지지 본기에 없고 지장간 중기·여기에만 있는 경우의
    # 이름·자리·뜻. 만세력 화면 노출용이며 점수·용신·이벤트에 관여하지 않는다(시주 미상 = 빈 목록).
    result.amjang_ten_gods = amjang_display(result)
    # 글자 물상(2026-12-29) — 일간이 연·월·시 천간과 네 지지의 본기를 만나 이루는 그림의 이름
    # (십간론 100칸). 만세력 화면 노출용이며 점수·용신·이벤트에 관여하지 않는다.
    result.stem_pair_images = stem_pair_display(result)
    # F8-P1 — 세운 카드 '구조 변화'(원국+대운+세운 스택). 시주 미상이면 빈 목록(정책).
    _enrich_year_pattern_changes(result, detected)
    if result.luck_cycles is not None and result.luck_cycles.monthly_luck:
        _cur_year = int(result.luck_cycles.monthly_luck[0].label[:4])
        _enrich_month_pattern_changes(result, _cur_year, list(result.luck_cycles.monthly_luck))

    # 검증 질문은 result(루크·용신 포함)가 있어야 이벤트 엔진으로 연도별 이벤트를 검출하므로
    # result 구성 후 생성해 부착한다(이벤트형 질문 — 모델별 기대 극성).
    # CAL-P0: 교운기 연도(질문 후보 ranking 전용)와 trait_probe 후보(채점 비반영)를 주입.
    if birth.reference_date is not None and chart_analysis.yongsin.candidate_models:
        transition_years = (
            [d.approx_start_date.year for d in luck_cycles.daewoon_table]
            if luck_cycles is not None
            else None
        )
        result.calibration = generate_calibration(
            chart_analysis.yongsin,
            tc.civil_datetime.date().year,
            birth.reference_date.year,
            pillars=pillars,
            gender=birth.gender,
            event_provider=_event_items_provider(
                result, chart_analysis.yongsin.candidate_models
            ),
            transition_years=transition_years,
            trait_candidates=_trait_probe_candidates(result),
            # CAL-P1-b — 이원 질문 쌍 축 후보 + 대운 오행 활성 연도(B 앵커 boost).
            pair_candidates=_deficiency_pair_candidates(result),
            daewoon_element_years=_daewoon_element_years(result),
        )
    return result


_UNCONFIRMED_KO = {
    "strength_band": "신강약", "geokguk": "격국", "useful_gods": "용희신",
    "year_pillar": "연주", "month_branch": "월주", "day_master": "일주(일간)",
    "structure_patterns": "구조 배합",
}


def _useful_gods_key(ya) -> tuple[str, str]:
    """(비교 키 '용土·희火·기木', 용신) — 용신 분석이 없으면 빈 문자열."""
    if ya is None:
        return "", ""
    f = ya.final or {}
    y, h, g = (str(f.get(k) or "") for k in ("yongsin", "heesin", "gisin"))
    return f"용{y or '-'}·희{h or '-'}·기{g or '-'}", y


def _consensus(base: str, values: list[str]) -> ConsensusItem:
    uniq = list(dict.fromkeys(v for v in values if v))
    return ConsensusItem(status="agree" if len(uniq) <= 1 else "differ", base=base, values=uniq)


def candidate_hour_branches(birth: BirthInput) -> tuple[list[str], str]:
    """시간 미상 명식의 후보 시진과 근거 — 추정 시진 > 변형 선택 > 시간대 > 전체 12시진."""
    if birth.hour_branch_hint:
        return [birth.hour_branch_hint], f"hint:{birth.hour_branch_hint}"
    if birth.hour_branch_candidates:
        chosen = [b for b in HOUR_BRANCHES if b in set(birth.hour_branch_candidates)]
        if chosen:
            return chosen, f"variant:{''.join(chosen)}"
    if birth.birth_time_approx:
        band = birth.birth_time_approx
        return list(APPROX_BAND_BRANCHES[band]), f"band:{band}"
    return list(HOUR_BRANCHES), "all12"


def _unknown_anchor(birth: BirthInput) -> tuple[BirthInput, bool]:
    """시간 미상 + 후보 범위가 있으면 (대표 시각을 넣은 입력, True). 아니면 (원본, False).

    대표 시각 = 후보 시진 목록의 가운데 시진의 짝수 정시. 추정 시진이면 그 시진. 범위가 없으면
    종전처럼 정오(normalize 기본)를 쓴다.
    """
    time_unknown = birth.birth_time is None or birth.birth_time_unknown
    if not time_unknown or not (
        birth.hour_branch_hint or birth.hour_branch_candidates or birth.birth_time_approx
    ):
        return birth, False
    branches, _basis = candidate_hour_branches(birth)
    mid = branches[len(branches) // 2]
    return birth.model_copy(update={
        "birth_time": time(HOUR_BRANCHES.index(mid) * 2, 0), "birth_time_unknown": False,
    }), True


def candidate_birth(birth: BirthInput, hour_branch: str) -> BirthInput:
    """후보 시진의 대표 시각(짝수 정시)으로 바꾼 BirthInput — 시간 '있음'으로 계산한다."""
    idx = HOUR_BRANCHES.index(hour_branch)
    return birth.model_copy(update={
        "birth_time": time(idx * 2, 0), "birth_time_unknown": False,
        "birth_time_approx": None, "hour_branch_hint": None,
    })


def _hour_unknown_analysis(
    birth: BirthInput, pillars: FourPillarsResult, chart_analysis,
) -> HourUnknownAnalysis:
    """시간 미상 명식의 후보 비교 — 미상을 없음으로 처리하지 않기 위한 메타.

    대표 시각은 각 시진의 짝수 정시(00:00 子 … 22:00 亥)다. 23시대(야자시)는 일 경계 규칙에 따라
    일주가 바뀔 수 있어 대표 시각에서 제외하고, 연·월·일주 변동은 명식 변형(pillar_variants)과
    경계 경고로 알린다. 후보 집합은 추정 시진(성향 좁히기) > 대략 시간대 > 12시진 전체 순이다.
    """
    base_strength = chart_analysis.force.strength.band if chart_analysis.force else ""
    base_geok = (chart_analysis.geokguk.main_structure if chart_analysis.geokguk else None) or ""
    base_ug, _ = _useful_gods_key(chart_analysis.yongsin)
    branches, basis = candidate_hour_branches(birth)
    # 명식 변형은 범위와 무관하게 12시진 전체로 구한다(사용자가 다른 변형으로 되돌릴 수 있게).
    all_cands: list[HourCandidate] = []
    pattern_objs: dict[str, DetectedPattern] = {}  # 후보에서 본 패턴 ID → 객체(상이 목록 표기용)
    for hb in HOUR_BRANCHES:
        try:
            r = calculate(candidate_birth(birth, hb))
        except Exception:  # noqa: BLE001 — 후보 1개 실패가 전체 분석을 막지 않도록
            continue
        if r.pillars is None or r.pillars.hour is None:
            continue
        ug, y = _useful_gods_key(r.yongsin_analysis)
        detected = detect_structure_patterns(r)  # 후보는 시간 '있음'이라 무필터 전체 감지
        pattern_objs.update({d.pattern_id: d for d in detected})
        all_cands.append(HourCandidate(
            hour_branch=hb, ganji=r.pillars.hour.ganji,
            strength_band=r.force_analysis.strength.band if r.force_analysis else "",
            geokguk=(r.geokguk.main_structure if r.geokguk else None) or "",
            useful_gods=ug, yongsin=y,
            year_ganji=r.pillars.year.ganji, month_ganji=r.pillars.month.ganji,
            day_ganji=r.pillars.day.ganji,
            daewoon_start_exact=r.luck_cycles.start_age_exact if r.luck_cycles else None,
            daewoon_direction=r.luck_cycles.direction if r.luck_cycles else "",
            structure_pattern_ids=[d.pattern_id for d in detected],
        ))
    cands = [c for c in all_cands if c.hour_branch in set(branches)]
    strength = _consensus(base_strength, [c.strength_band for c in cands])
    geok = _consensus(base_geok, [c.geokguk for c in cands])
    ug_item = _consensus(base_ug, [c.useful_gods for c in cands])
    # 구조 배합: 후보 전부에서 성립하면 일치, 일부에서만 성립하는 배합이 있으면 상이.
    # 비교 대상은 화면 '구조 배합'과 같은 선별 규칙(격국·합충·내부 신호 제외)을 거친 패턴이다.
    id_sets = [set(c.structure_pattern_ids) for c in cands]
    agreed_ids = set.intersection(*id_sets) if id_sets else set()
    differ_ids = (set.union(*id_sets) - agreed_ids) if id_sets else set()
    def _display_names(ids: set[str]) -> list[str]:
        objs = [pattern_objs[i] for i in sorted(ids) if i in pattern_objs]
        return sorted(d.name_ko for d in select_manse_display_patterns(objs))
    differ_names = _display_names(differ_ids)
    pat_item = ConsensusItem(
        status="differ" if differ_names else "agree",
        base="·".join(_display_names(agreed_ids)),
        values=differ_names,
    )
    unconfirmed = [
        key for key, item in (
            ("strength_band", strength), ("geokguk", geok), ("useful_gods", ug_item),
            ("structure_patterns", pat_item),
        ) if item.status == "differ"
    ]
    # 명식 변형(경계 당일) — 12시진 전체를 연·월·일주 조합별로 묶고 변형별 핵심 사실을 모은다.
    groups: dict[tuple[str, str, str], list[HourCandidate]] = {}
    for c in all_cands:
        groups.setdefault((c.year_ganji, c.month_ganji, c.day_ganji), []).append(c)
    base_key = (pillars.year.ganji, pillars.month.ganji, pillars.day.ganji)

    def _uniq(values: list[str]) -> list[str]:
        return list(dict.fromkeys(v for v in values if v))

    variants = [
        PillarVariant(
            year_ganji=k[0], month_ganji=k[1], day_ganji=k[2],
            hour_branches=[c.hour_branch for c in cs], is_base=(k == base_key),
            day_master=k[2][0] if k[2] else "",
            strength_bands=_uniq([c.strength_band for c in cs]),
            geokguks=_uniq([c.geokguk for c in cs]),
            useful_gods=_uniq([c.useful_gods for c in cs]),
            daewoon_directions=_uniq([c.daewoon_direction for c in cs]),
        )
        for k, cs in groups.items()
    ]
    warnings: list[str] = []
    # 사용자가 변형(또는 추정 시진·시간대)으로 범위를 좁혀 그 안에서 연·월·일주가 하나면 경계
    # 미확정은 붙이지 않는다 — 다만 '보기 선택'일 뿐 확정이 아님을 notice 에 남긴다.
    scope_keys = {(c.year_ganji, c.month_ganji, c.day_ganji) for c in cands}
    if len({k[0] for k in scope_keys}) > 1:
        unconfirmed.append("year_pillar")
        warnings.append("입춘 경계: 출생시각에 따라 연주가 달라질 수 있음 — 연주·대운 배열 보류")
    if len({k[1] for k in scope_keys}) > 1:
        unconfirmed.append("month_branch")
        warnings.append("절입 경계: 출생시각에 따라 월주가 달라질 수 있음 — 월령·격국 확정 보류")
    if len({k[2] for k in scope_keys}) > 1:
        unconfirmed.append("day_master")
        warnings.append("일 경계: 출생시각에 따라 일주가 달라질 수 있음 — 일간 확정 보류")
        # 일간이 갈리면 그 위에 선 판정도 전부 확정 불가.
        for key in ("strength_band", "geokguk", "useful_gods", "structure_patterns"):
            if key not in unconfirmed:
                unconfirmed.append(key)
    starts = [c.daewoon_start_exact for c in cands if c.daewoon_start_exact is not None]
    rng = (round(min(starts), 2), round(max(starts), 2)) if starts else None
    agree_ko = [ko for key, ko in _UNCONFIRMED_KO.items()
                if key in ("strength_band", "geokguk", "useful_gods", "structure_patterns")
                and key not in unconfirmed]
    differ_ko = [_UNCONFIRMED_KO[k] for k in unconfirmed]
    if basis.startswith("hint:"):
        scope = f"성향 추정 시진 {birth.hour_branch_hint}(확정 아님)"
    elif basis.startswith("variant:"):
        scope = f"사용자가 고른 명식 변형({''.join(branches)}시, 확정 아님) {len(cands)}후보"
    elif basis.startswith("band:"):
        scope = f"시간대 '{birth.birth_time_approx}' {len(cands)}후보"
    else:
        scope = "12시진 후보"
    notice = (
        "출생시간 미상 — 연·월·일주 3기둥 기준이며 시주·시지 항목은 산출하지 않는다. "
        f"{scope} 비교: 일치 {'·'.join(agree_ko) or '없음'} / "
        f"상이 {'·'.join(differ_ko) or '없음'}. 상이 항목은 확정하지 않는다."
    )
    if len(variants) > 1:
        notice += f" 경계 당일: 명식 자체가 {len(variants)}갈래(연·월·일주 변형)"
        notice += (" — 선택한 변형 기준으로 표시 중(확정 아님)."
                   if basis.startswith("variant:") else ".")
    if rng is not None:
        notice += f" 대운수 {rng[0]}–{rng[1]}세(시각 범위)."
    return HourUnknownAnalysis(
        candidates=cands, basis=basis, approx_band=birth.birth_time_approx,
        hint_branch=birth.hour_branch_hint,
        variant_choice=list(branches) if basis.startswith("variant:") else None,
        pillar_variants=variants,
        strength_band=strength, geokguk=geok, useful_gods=ug_item,
        structure_patterns=pat_item,
        unconfirmed=unconfirmed, daewoon_start_range=rng, boundary_warnings=warnings,
        notice=notice,
    )


def calibrate_feedback(birth: BirthInput, answers: list[FeedbackAnswer]) -> CalibrationResult:
    """Recompute the chart deterministically and score user feedback against the
    same validation questions (stateless calibration)."""
    result = calculate(birth)
    if result.calibration is None or result.yongsin_analysis is None:
        raise ValueError(
            "calibration unavailable: provide reference_date and a chart with candidate models"
        )
    return score_calibration(
        result.calibration.questions, answers, result.yongsin_analysis
    )


def _with_contested_note(summary: str, states: list, luck_label_code: str) -> str:
    """운 요약 끝에 군겁쟁재 꼬리를 붙인다(해당할 때만·한 번만) — 점수·라벨 불변.

    Args:
        summary: 운 기둥의 요약 문구.
        states: 그 층의 구조 상태(`evaluate_pattern_states`).
        luck_label_code: 그 운 기둥의 세분 라벨 코드.

    Returns:
        꼬리를 붙인 요약. 해당 없거나 이미 붙어 있으면 그대로.
    """
    note = contested_wealth_summary_note(states, luck_label_code)
    if not note or note in summary:
        return summary
    return f"{summary} · {note}" if summary else note


def _enrich_year_pattern_changes(result: ManseV2Result, natal_patterns: list) -> None:
    """대운표·세운 LuckPillar(yearly_luck + 대운표 sewoon)에 '구조 변화' 줄을 채운다.

    제자리 갱신·서술 전용(점수 불변). 시주 미상이면 아무것도 채우지 않는다.
    """
    lc = result.luck_cycles
    if lc is None or result.pillars is None or result.pillars.hour is None:
        return
    dw_by_year = daewoon_ganji_by_year(result)
    # 대운 층(원국+대운) — 대운 카드·'대운 상세 정리'·선택한 대운 노트용.
    for d in lc.daewoon_table:
        if not d.pattern_changes:
            dw_states = evaluate_pattern_states(
                result, natal_patterns, [LuckGlyph("daewoon", d.stem, d.branch)],
            )
            d.pattern_changes = pattern_change_lines(dw_states, "daewoon")
            d.luck_summary = _with_contested_note(d.luck_summary, dw_states, d.luck_label_code)
    pillars: list[LuckPillar] = list(lc.yearly_luck)
    for d in lc.daewoon_table:
        pillars.extend(getattr(d, "sewoon", []) or [])
    for p in pillars:
        if not p.label.isdigit() or p.pattern_changes:
            continue
        dw = dw_by_year.get(int(p.label))
        stack = [LuckGlyph("daewoon", dw[0], dw[1])] if dw else []
        stack.append(LuckGlyph("year", p.stem, p.branch))
        states = evaluate_pattern_states(result, natal_patterns, stack)
        p.pattern_changes = pattern_change_lines(states, "year")
        p.luck_summary = _with_contested_note(p.luck_summary, states, p.luck_label_code)


def _year_ganji_for(result: ManseV2Result, year: int) -> str | None:
    """세운 간지 조회(yearly_luck → 대운표 sewoon 순)."""
    lc = result.luck_cycles
    if lc is None:
        return None
    for p in lc.yearly_luck:
        if p.label == str(year):
            return p.ganji
    for d in lc.daewoon_table:
        for p in getattr(d, "sewoon", []) or []:
            if p.label == str(year):
                return p.ganji
    return None


def _enrich_month_pattern_changes(
    result: ManseV2Result, year: int, months: list[LuckPillar],
) -> None:
    """월운 LuckPillar 에 '구조 변화' 줄(원국+대운+세운+월운 스택). 시주 미상이면 비움."""
    if result.pillars is None or result.pillars.hour is None:
        return
    natal_patterns = detect_structure_patterns(result)
    dw = daewoon_ganji_by_year(result).get(year)
    yg = _year_ganji_for(result, year)
    base = [LuckGlyph("daewoon", dw[0], dw[1])] if dw else []
    if yg:
        base.append(LuckGlyph("year", yg[0], yg[1]))
    for p in months:
        stack = [*base, LuckGlyph("month", p.stem, p.branch)]
        states = evaluate_pattern_states(result, natal_patterns, stack)
        p.pattern_changes = pattern_change_lines(states, "month")
        p.luck_summary = _with_contested_note(p.luck_summary, states, p.luck_label_code)


def luck_months(birth: BirthInput, year: int) -> list[LuckPillar]:
    """주어진 연도의 월운 12개(세운 선택 시 온디맨드 조회). 차트를 결정론적으로 재계산."""
    result = calculate(birth)
    pillars = result.pillars
    y = result.yongsin_analysis
    if pillars is None or y is None:
        raise ValueError("luck months unavailable: chart could not be computed")
    useful, unfavorable = _luck_role_sets(y)
    months = monthly_luck_for_year(
        pillars,
        Stem(pillars.day.stem),
        useful,
        unfavorable,
        year,
        get_table(),
        timezone=result.time_correction.timezone if result.time_correction else "Asia/Seoul",
    )
    _enrich_month_pattern_changes(result, year, months)
    return months


def luck_years(birth: BirthInput, years: list[int]) -> list[LuckPillar]:
    """주어진 연도 목록의 세운 — 기본 yearly_luck 창(올해±5) 밖 연도를 온디맨드로 채운다.

    막연한 시점 질문의 '올해부터 10년' 연 단위 흐름에서 기본 창을 넘는 연도(예: 올해+6~+9)를
    조회하는 용도. 차트를 결정론적으로 재계산한다.
    """
    result = calculate(birth)
    pillars = result.pillars
    y = result.yongsin_analysis
    if pillars is None or y is None:
        raise ValueError("luck years unavailable: chart could not be computed")
    useful, unfavorable = _luck_role_sets(y)
    return yearly_luck_for_range(
        pillars, Stem(pillars.day.stem), useful, unfavorable, years
    )


def pattern_timeline(
    birth: BirthInput, year: int, *, include_months: bool = True
) -> PatternTimeline:
    """선택 연도의 구조 배합 흐름(원국 → 대운 → 세운 → 월) 종합 — 만세력 페이지 단일 영역용.

    월운은 `luck_months`(절기월 12개)를 그대로 쓰고, 대운·세운 간지는 결과의 대운표에서 찾는다.
    시주 미상이면 빈 행(정책). 점수·용신 불변.

    Args:
        include_months: False 면 대운·세운 층만 산출한다(여러 해 기간 질문의 세운 단위 줄용 —
            해마다 월 12층을 돌 필요가 없다).
    """
    result = calculate(birth)
    if result.pillars is None:
        raise ValueError("pattern timeline unavailable: chart could not be computed")
    months = (
        luck_months(birth, year) if include_months and result.pillars.hour is not None else []
    )
    natal = detect_structure_patterns(result)
    month_rows = [(m.label, m.stem, m.branch) for m in months]
    dw_ganji = daewoon_ganji_by_year(result).get(year)
    yr_ganji = _year_ganji_for(result, year)
    tl = build_pattern_timeline(
        result, natal, year=year, daewoon_ganji=dw_ganji, year_ganji=yr_ganji, months=month_rows,
    )
    # 글자 물상의 같은 해 흐름(2026-12-29) — 일간이 운 글자와 만나 서는 칸·원국 칸의 묶임.
    tl.stem_pair_rows = stem_pair_timeline_rows(
        result, daewoon_ganji=dw_ganji, year_ganji=yr_ganji, months=month_rows,
    )
    return tl


def luck_days(birth: BirthInput, year: int, month: int) -> list[LuckPillar]:
    """주어진 연·월의 일운(날짜별) — 간지달력 오버레이용 온디맨드 조회(차트 재계산)."""
    result = calculate(birth)
    pillars = result.pillars
    y = result.yongsin_analysis
    if pillars is None or y is None:
        raise ValueError("luck days unavailable: chart could not be computed")
    useful, unfavorable = _luck_role_sets(y)
    return daily_luck_for_month(
        pillars,
        Stem(pillars.day.stem),
        useful,
        unfavorable,
        year,
        month,
    )


def daily_luck_window(result: ManseV2Result, start: date, end: date) -> list[LuckPillar]:
    """이미 계산된 차트의 일운을 임의 [start, end] 구간으로 생성한다(차트 재계산 없음).

    택일(E10)이 월 경계를 넘는 탐색 윈도우(예: '7월 4일 이후' → 7/4~8/3)의 일운 합성을
    만들 때 사용한다. 용희/기구 역할 집합은 차트의 용신 분석에서 추출한다(2026-06-16).
    """
    pillars = result.pillars
    y = result.yongsin_analysis
    if pillars is None or y is None:
        raise ValueError("daily luck window unavailable: chart could not be computed")
    useful, unfavorable = _luck_role_sets(y)
    return daily_luck_for_range(
        pillars, Stem(pillars.day.stem), useful, unfavorable, start, end,
    )
