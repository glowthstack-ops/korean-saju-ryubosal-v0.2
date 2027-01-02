"""보고서 생성 서비스 (v2.2.1 PR-E — Phase 9 파이프라인 운영 배선, docs/10).

ReportBuilder(테스트 전용이던 골격)에 **실데이터 컨텍스트 빌더**와 LLM 호출을
주입한다. 섹션 프롬프트 = 고정 prefix(원국·명식 구조+해석 자료 — 대화와 동일,
캐시 적중) + 섹션 과제 + 섹션별 데이터 블록(대운표·이벤트 후보·근거 경로).

분석은 엔진(만세 계산·스코어링)이, 본 서비스는 직렬화와 호출만 한다.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path
from types import MappingProxyType
from typing import Any, Protocol

from saju_manse_analysis.luck.luck_calendar import luck_month_label
from saju_manse_analysis.luck.luck_cycles import month_pillar_as_luck

from saju_engines import counseling_arbiter, period_v2_config
from saju_engines.addendum_gate_modifier import profile_career_key_map
from saju_engines.ai_tell_audit import audit_ai_tells
from saju_engines.amjang_ten_god import amjang_block
from saju_engines.answer_label_audit import rewrite_rank_labels, rewrite_raw_period_labels
from saju_engines.asked_side import (
    BURDEN_EVENT_KEYS,
    NEG,
    POS,
    SIDE_OVERALL,
    SideOf,
    composition_line,
    keep_recommended,
    recommend_line,
    select_by_side,
    side_composition,
    side_with_nuance,
)
from saju_engines.candidate_semantics import OVERFLOW_MARKER, candidate_semantics
from saju_engines.career_field import build_career_field_facts, render_career_field_lines
from saju_engines.chart_interpretation import (
    build_chart_interpretation,
    build_luck_grounding,
    career_exit_lecture_block,
    mobility_marker_flip_lines,
)
from saju_engines.clash_relief import luck_clash_relief_block
from saju_engines.compatibility_engine import analyze_compatibility, compatibility_lines
from saju_engines.context_reducer import (
    _DOMAIN_EVENT_KEYS,
    _PROFILE_FACTS_INSTRUCTION,
    _STRUCTURE_PATTERN_INSTRUCTION,
    OVERVIEW_COVERAGE_MIN_SCORE,
    OVERVIEW_RELATIVE_WINDOW,
    PERIOD_OTHER_SIGNAL_MIN,
    PERSONAL_REPEAT_DIRECTIVE,
    SCORE_FLOOR,
    build_birth_summary,
    event_ko,
    first_sentence,
    has_personal_repeat_signal,
    overview_cluster_key,
    serialize_chart_prefix,
)
from saju_engines.contrast_rewrite import rewrite_false_contrast
from saju_engines.daewoon_background import (
    DaewoonHwaBackground,
    background_evidence_block,
)
from saju_engines.daewoon_progression import resolve_all_daewoon_progressions
from saju_engines.daewoon_turn import YearSignal as _YearSignal
from saju_engines.daewoon_turn import daewoon_turn_lines
from saju_engines.daewoon_turn import jiao_date_of as _jiao_date_of
from saju_engines.daewoon_turn import jiao_transition_note as _jiao_transition_note
from saju_engines.daewoon_turn import shift_year_lines as _shift_year_lines
from saju_engines.dictionary_version import report_dict_version
from saju_engines.direction_avoidance import annotate_avoidance, strong_avoid_lines
from saju_engines.direction_suggestion import (
    DIRECTION_SUGGESTION_INSTRUCTION,
    detect_direction_suggestions,
    format_direction_suggestion_lines,
    select_direction_suggestions,
)
from saju_engines.entry_channel import ENTRY_CHANNEL_DIRECTIVE, entry_channel_lines
from saju_engines.entry_slots import assign_entry_slots, entry_slot_directive
from saju_engines.event_engine_config import (
    DaewoonHwaMode,
    active_event_engine_flags,
    build_event_engine_v2,
)
from saju_engines.event_lexicon import event_narration_directive
from saju_engines.event_scoring import confirmed_yongsin_note, favorability_map
from saju_engines.exam_stage_traits import exam_stage_trait_lines
from saju_engines.folk_direction import (
    FOLK_TABOO_INSTRUCTION,
    folk_taboo_summary,
    format_folk_taboo_lines,
)
from saju_engines.gongmang_state import same_xun_line, transit_state, transit_suffix
from saju_engines.hap_lines import luck_hap_mode_lines
from saju_engines.health_element_signs import element_sign_lines
from saju_engines.health_vulnerability import analyze_health_vulnerability
from saju_engines.hidden_latent_activation import hidden_latent_block
from saju_engines.horizon import ENTRY_WINDOW_DIRECTIVE
from saju_engines.impossible_relation_audit import strip_impossible_relation_claims
from saju_engines.intent_event_filter import IntentEventFilter
from saju_engines.job_move_gain import job_move_gain_lines
from saju_engines.life_graph import (
    PARTNER_STAR_GODS,
    PER_DAEWOON_CAP,
    build_life_graph,
    daewoon_summary_lines,
    marker_lines,
    partner_star_daewoon_tag,
    positive_window_lines,
    trend_lines,
    when_tag,
)
from saju_engines.lifetime_scan import (
    PER_CLUSTER_CAP,
    REPORT_TABLE_MAX_YEARS,
    lifetime_pillars,
    merge_yearly_luck,
    select_lifetime_years,
)
from saju_engines.llm_event_serializer import EXAM_CURRENT_RULE, needs_exam_current_rule
from saju_engines.llm_guard import TokenBudgetExceeded
from saju_engines.love_period_notes import LOVE_NOTE_EVENT_KEYS, love_period_note_items
from saju_engines.love_separation import love_separation_block, love_separation_natal_lines
from saju_engines.love_type import age_from_result
from saju_engines.luck_phase import daewoon_life_stage_lines
from saju_engines.manifestation_branch import branch_summary
from saju_engines.marital_counsel import (
    marital_strain_block,
    own_turn_lines,
    pair_marital_lines,
    pair_stem_feed_lines,
)
from saju_engines.marriage_decision_window import (
    daewoon_clash_tag,
    decision_window_block,
    has_sewoon_clash,
    pair_decision_window_block,
)
from saju_engines.marriage_resource import analyze_marriage_resource
from saju_engines.marriage_windows import marriage_window_lines
from saju_engines.mobility_agency import (
    MOBILITY_AGENCY_DIRECTIVE,
    has_mobility_candidate,
    mobility_agency_claims,
)
from saju_engines.pair_bank import pair_aside_block
from saju_engines.pair_cross import pair_cross_block
from saju_engines.palace_relationship_network import (
    analyze_palace_network,
    palace_network_lines,
)
from saju_engines.pattern_leg_position import LEG_POSITION_RULE
from saju_engines.preparation_context import build_preparation_context
from saju_engines.profile_engine import (
    living_room_facing_from,
    profile_event_signals,
    profile_facts_lines,
)
from saju_engines.relationship_hints import (
    is_non_romantic_relation,
    normalize_relation_type,
    relation_context_lines,
)
from saju_engines.relationship_tendency import relationship_tendency_lines
from saju_engines.repetition_structure import activation_line, repetition_activations
from saju_engines.report_builder import ReportBuilder
from saju_engines.report_event_input import (
    candidate_brief,
    month_overview_lines,
    precise_candidate_clusters,
    score_table_lines,
    select_table_candidates,
    year_spectrum_lines,
)
from saju_engines.report_plan import (
    YONGSIN_SECTIONS,
    build_section_plans,
    is_pair_relationship,
)
from saju_engines.report_style_audit import (
    hedge_retrospective,
    strip_month_detail,
    unify_haeyo,
)
from saju_engines.scene_bank import scene_aside_block, topics_for_domain
from saju_engines.section_claim_audit import (
    CLAIM_POLICY_RELOCATION_CHECK,
    CLAIM_POLICY_WEALTH_BROAD,
    CLAIM_POLICY_WINDFALL_ONLY,
    SECTION_CLAIM_POLICIES,
    SectionClaimPolicy,
    audit_and_patch_generated_section,
    audit_daewoon_hwa_claims,
    claim_directive,
)
from saju_engines.sinsal_direction import (
    SAMJAE_INSTRUCTION,
    SINSAL_DIRECTION_INSTRUCTION,
    build_sinsal_direction_block,
    format_landmark_line,
    format_profile_lines,
    format_purpose_table_lines,
    format_samjae_lines,
    format_sinsal_direction_lines,
    landmark_from_facing,
    profile_from_result,
)
from saju_engines.stage_motion import MOTION_BLOCK_DECADE_YEARS, daewoon_motion_lines
from saju_engines.stem_pair_image import stem_pair_block, stem_pair_luck_lines
from saju_engines.stem_phase import (
    stem_phase_entry_line,
    stem_phase_lines,
    tool_glyph_lines,
    touching_boundaries,
)
from saju_engines.structural_context import (
    ANSWER_CLARITY_DIRECTIVE,
    AVOID_DATE_CERTAINTY_DIRECTIVE,
    BARNUM_SUPPRESSION_DIRECTIVE,
    DECISION_ATTITUDE_DIRECTIVE,
    DOCUMENT_IMAGERY_DIRECTIVE,
    EVIDENCE_FIDELITY_DIRECTIVE,
    GONGMANG_ACTIVATION_DIRECTIVE,
    KEYWORD_COMBO_TRANSLATION_DIRECTIVE,
    LUCK_FELT_CHAIN_DIRECTIVE,
    MANAGE_NOT_OVERCOME_DIRECTIVE,
    MARRIAGE_TWO_AXIS_DIRECTIVE,
    NON_NORMATIVE_REASSURANCE_DIRECTIVE,
    RELATIONSHIP_DIFFERENCE_PERSPECTIVE,
    RELATIONSHIP_SELF_AWARENESS_DIRECTIVE,
    SPOUSE_IMAGE_DIRECTIVE,
    SPOUSE_MARRIED_DIRECTIVE,
    TENDENCY_SHIFT_DIRECTIVE,
    TONE_LAYER_DIRECTIVE,
    UNCERTAINTY_TRANSLATION_DIRECTIVE,
    activity_keyword_lines,
    document_caution_block,
    document_contrast_block,
    dohwa_structure_lines,
    era_energy_lines,
    external_impression_lines,
    health_lines,
    hour_unknown_directive,
    load_remedy_action_map,
    marriage_age_prior_lines,
    marriage_alt_views_lines,
    marriage_resource_lines,
    preparation_context_lines,
    remedy_action_lines,
    spouse_form_directive,
    spouse_star_directive,
    wealth_capacity_lines,
    wealth_status_lines,
)
from saju_engines.structural_context import (
    DAEWOON_FRAMING_DIRECTIVE as _DAEWOON_FRAMING_DIRECTIVE,
)
from saju_engines.structural_context import (
    DAEWOON_SHIFT_READING_DIRECTIVE as _DAEWOON_SHIFT_READING_DIRECTIVE,
)
from saju_engines.structural_context import (
    DAEWOON_TRANSITION_SIGNALS_DIRECTIVE as _DAEWOON_TRANSITION_SIGNALS_DIRECTIVE,
)
from saju_engines.structural_context import (
    PROGRESSION_MODE_KO as _PROGRESSION_MODE_KO,
)
from saju_engines.structural_context import (
    daewoon_progression_lines as _daewoon_progression_lines,
)
from saju_engines.structure_patterns import (
    detect_structure_patterns,
    select_llm_patterns,
)
from saju_engines.study_structure import study_structure_block
from saju_engines.task_procedures import TASK_PACKS, procedure_reference_block
from saju_engines.ten_god_element import chain_note_legend
from saju_engines.ten_god_label_audit import audit_ten_god_labels, facts_from_pillars
from saju_engines.topic_builder import MODULES as _TOPIC_MODULES
from saju_engines.topic_builder import build_topic_context
from saju_engines.wealth_capacity import analyze_wealth_capacity
from saju_engines.wealth_growth import wealth_growth_daewoon_lines, wealth_growth_period_lines
from saju_engines.wealth_lecture import (
    daewoon_readiness_lines,
    wealth_period_block,
    wealth_vessel_lines,
)
from saju_engines.wealth_status_lean import analyze_wealth_status_lean
from saju_engines.wealth_storage import NATAL_MARK as WEALTH_STORAGE_NATAL_MARK
from saju_engines.wealth_storage import (
    wealth_storage_block,
    wealth_storage_daewoon_lines,
    wealth_storage_years,
)
from saju_engines.year_sinsal_flow import YEAR_SINSAL_INSTRUCTION, format_year_sinsal_lines
from saju_engines.yearly_environment import (
    build_yearly_environment,
    render_yearly_environment,
)
from saju_manse_core.calendar.solar_terms import get_table
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.constants import BRANCH_KO, STEM_KO
from saju_shared_types.event_taxonomy_v2 import EVENT_DOMAIN as _EVENT_DOMAIN_V2
from saju_shared_types.event_taxonomy_v2 import event_facets
from saju_shared_types.events import EventCandidate, EventKey, EventPolarity
from saju_shared_types.ganji_calendar import GanjiLevel
from saju_shared_types.intent import Domain, IntentJson, QueryType, SubjectKind
from saju_shared_types.life_graph import LifeGraph
from saju_shared_types.llm_input import LlmEventCandidate
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.report import (
    ReportResult,
    ReportSpec,
    SectionContext,
    SectionPlan,
    SectionResult,
    TargetChars,
)
from saju_shared_types.topic_context import PeriodSpec as _TopicPeriodSpec

from . import (
    llm_client,
    precompute_service,
    relationship_shadow,
    relationship_vector_sidecar,
    variant_branching,
)
from .manse_service import (
    _luck_role_sets,
    calculate,
    luck_months,
    luck_years,
    pattern_timeline,
)
from .personalization import (
    fetch_calibration_expression_hints,
    fetch_confirmed_yongsin_override,
    fetch_personal_inputs,
)

_logger = logging.getLogger(__name__)
# 이동 주체 미상 지시문을 뷰 id 기준으로도 붙이는 named view(직업 전이 트랙, 2026-10-15).
_MOBILITY_VIEW_IDS: frozenset[str] = frozenset({"career_transition"})

_BACKEND = Path(__file__).resolve().parents[4]
_DICTS = _BACKEND / "dictionaries"
_intent_filter: IntentEventFilter | None = None


def _get_intent_filter() -> IntentEventFilter:
    """채팅과 같은 사전(intent_event_filter.json) 기반 후보 필터 — 지연 생성 싱글턴."""
    global _intent_filter
    if _intent_filter is None:
        _intent_filter = IntentEventFilter(_DICTS)
    return _intent_filter
_SCORE_LEVELS = {GanjiLevel.YEAR, GanjiLevel.MONTH}
_TOP_CANDIDATES = 8
#: 구조 변화 블록의 대운 배경·세운 줄을 싣는 최대 해 수.
_PATTERN_BACKDROP_MAX_YEARS = 12
#: 순수 선별 헬퍼는 받은 후보 타입을 그대로 돌려준다 — `EventCandidate` 로 고정하면
#: 테스트 스텁이 계약을 못 맞추고, 반대로 하류(`luck_block`)는 실제 DTO 를 요구한다.
#: 그래서 헬퍼만 제네릭으로 두고 컨테이너(`PeriodGroup`)는 실제 타입을 유지한다.


class PeriodCandidate(Protocol):
    """시점 선별 헬퍼가 요구하는 최소 계약 — 표시 기간뿐.

    순위는 호출부가 넘기는 `rank_key` 가 읽으므로 여기서 요구하지 않는다.
    """

    @property
    def period(self) -> str: ...
#: 후보 원순위 — 현실 적합 > 점수 > 과거 유사. 그룹 대표 선정도 **이 키를 그대로** 쓴다.
#: 대표 선정에 새 점수나 타이브레이크를 만들면 점수 의미론이 바뀐다.
#:
#: 2026-11-19 데굴님 승인(리포트 한정): 종전 순서(현실 적합 > 과거 유사 > 점수)는 종류가 다른
#: 사건끼리도 과거 유사도로 먼저 겨뤘다. 과거 유사도에는 '같은 사건이 여러 번 확정됐으면 가산'
#: 하는 반복 항(상한 0.6)이 있어, 원장에 입사 이력 11건이 있는 명식은 취업이 어느 달이든
#: 80~115 로 1위였다(재물 변화 점수 100 이 유사도 18 로 밀림 · 프로필 상태로 6점이 된 이직이
#: 유사도 70 으로 2~3위). 한해 리포트 12달 전부의 대표가 취업이 되고, 관계 섹션에서는 점수
#: 97 인 결혼 신호가 '관계 변화'에 밀려 채팅과 다른 내용이 나갔다. 과거 유사도는 이미 점수
#: 보정(±`_PERSONAL_SCORE_CAP`)에 들어가 있으므로 여기서는 동점 가름에만 쓴다 — 같은 사건의
#: 달 사이 순서는 그대로 유사도가 가른다(점수가 상한에 포화되는 구간). 채팅(`context_reducer`)
#: 의 정렬축은 바꾸지 않았다.
_CANDIDATE_RANK_KEY = lambda c: (-c.life_fit, -c.score, -c.personal_match)  # noqa: E731
#: 시점당 프롬프트에 병기할 부수 사건 상한. 그룹 구성원 보존과 별개인 **전달 압축**
#: 이며 점수·사건 선택 의미를 바꾸지 않는다.
_PROMPT_COMPANIONS_PER_PERIOD = 2


def _period_representatives[CandT: PeriodCandidate](
    pool: list[CandT], limit: int, rank_key
) -> tuple[list[CandT], dict[str, list[CandT]]]:
    """시점 그룹화 → 대표 선정 → **고유 시점** 기준 top-K.

    사건 행을 먼저 자르면 같은 달이 슬롯을 독점한다. 그래서 절단 전에 전체 풀을 표시
    시점으로 묶고, 각 그룹에서 기존 순위 1위를 대표로 뽑은 뒤 고유 시점으로 K개를
    고른다. 고유 시점이 K개보다 적으면 중복으로 억지 충원하지 않고 실제 개수만 낸다.

    Args:
        pool: 기존 순위로 정렬된 전체 후보 풀(절단 전).
        limit: 고유 시점 상한.
        rank_key: 기존 후보 순위 키. 대표 선정에 그대로 쓴다.

    Returns:
        (대표 후보 리스트(시점 순위 순), 선정된 시점의 전체 구성원 그룹).
        구성원은 삭제하지 않는다 — 같은 달의 부수 사건을 보조 근거로 보존한다.
    """
    groups: dict[str, list[CandT]] = {}
    for c in pool:
        groups.setdefault(c.period, []).append(c)
    # pool 이 이미 순위순이라 dict 삽입 순서 = 그룹 최고 순위 순서. 대표는 순위 키로
    # 명시 선정한다(입력 배열 순서에 의존해 마지막 원소가 남는 사고 방지).
    picked = list(groups.items())[:limit]
    reps = [min(members, key=rank_key) for _, members in picked]
    return reps, {period: list(members) for period, members in picked}


def _representatives_by_side(
    scoped: list[EventCandidate],
    limit: int,
    side_of: SideOf,
    *,
    keep_recommend: bool = False,
) -> tuple[list[EventCandidate], dict[str, list[EventCandidate]]]:
    """시점 대표 전체를 유리·불리·섞임으로 먼저 나눠 구성 비율대로 `limit` 칸을 채운다.

    `_period_representatives` 는 쪽을 가르기 전에 순위 상위 `limit` 시점으로 자른다. 여러 해
    창에서는 그 상위가 한쪽으로 몰려, 유리한 달이 40개인 기간에도 실린 8시점이 모두 불리한 달인
    경우가 있었다. 여기서는 시점 대표 전체를 만든 뒤 `asked_side.select_by_side` 로 쪽별 칸을
    나누고 각 쪽 안에서는 기존 순위 순으로 고른다(새 점수 없음, 유리·불리는 후보가 있으면 한 칸
    이상). 테마 named view(`_build_period_view`)와 전역 후보(`_ReportData.candidates`)가 같이 쓴다.

    Args:
        scoped: 기존 순위로 정렬된 후보 풀(절단 전).
        limit: 고유 시점 상한.
        side_of: 후보 → 쪽 판정.
        keep_recommend: 추천 시기 후보(가능성 하한 이상·유리 쪽, 부담 사건 제외)가 유리 쪽
            칸에서 밀렸으면 그 쪽 끝자리와 바꿔 넣는가(`asked_side.keep_recommended`) — 추천
            시기 줄이 함께 실리는 뷰에만 쓴다.

    Returns:
        (대표 후보 리스트(순위 순), 선정된 시점의 전체 구성원 그룹).
    """
    all_reps, all_groups = _period_representatives(
        scoped, max(len(scoped), 1), _CANDIDATE_RANK_KEY,
    )
    picked = select_by_side(all_reps, SIDE_OVERALL, limit, side_of)
    if keep_recommend:
        picked = keep_recommended(
            picked,
            [c for c in all_reps if str(c.event_key) not in BURDEN_EVENT_KEYS],
            side_of,
        )
    reps = sorted(picked, key=_CANDIDATE_RANK_KEY)
    return reps, {c.period: all_groups[c.period] for c in reps}


def _domain_companions(
    reps: list[EventCandidate],
    groups: dict[str, list[EventCandidate]],
    per_period: int = _PROMPT_COMPANIONS_PER_PERIOD,
) -> dict[str, list[EventCandidate]]:
    """시점 대표와 **영역이 다른** 사건 중 품질 게이트를 통과한 것 — 영역별 최고 1건.

    개관 섹션(한눈에·운과 신호·행동 가이드 등)은 시점마다 대표 1건만 받아, 대표가 한 영역에
    몰리면 풀이 전체가 그 영역 이야기가 된다(2026-11-19 실답 — 한해 리포트가 직업에 쏠림).
    균등 배분은 하지 않는다: 채팅 총운형 다변화와 같은 게이트(절대 하한
    `OVERVIEW_COVERAGE_MIN_SCORE` · 그 시점 최고점 대비 `OVERVIEW_RELATIVE_WINDOW` 이내)를
    통과한 영역만 싣고, 통과한 것이 없으면 그 시점은 대표만 남는다. 새 점수는 만들지 않는다.

    Args:
        reps: 시점 대표(시점당 1건).
        groups: 시점 → 그 시점의 전체 후보(대표 포함).
        per_period: 시점당 상한.

    Returns:
        시점 → 다른 영역 사건(순위순, 최대 `per_period`건). 해당 없는 시점은 키가 없다.
    """
    out: dict[str, list[EventCandidate]] = {}
    for rep in reps:
        members = groups.get(rep.period, [])
        if not members:
            continue
        top_score = max(m.score for m in members)
        rep_domain = _EVENT_DOMAIN.get(str(rep.event_key))
        best: dict[str, EventCandidate] = {}
        for m in sorted(members, key=_CANDIDATE_RANK_KEY):
            domain = _EVENT_DOMAIN.get(str(m.event_key))
            if domain is None or domain == rep_domain or domain in best:
                continue
            if m.score < OVERVIEW_COVERAGE_MIN_SCORE:
                continue
            if m.score < top_score - OVERVIEW_RELATIVE_WINDOW:
                continue
            best[domain] = m
        picked = sorted(best.values(), key=_CANDIDATE_RANK_KEY)[:per_period]
        if picked:
            out[rep.period] = picked
    return out
# Context Reduction(report 경로, docs/09 L333) 최대 단계 — 1=다년 월별 흐름 ★주목 축소,
# 2=연도별 흐름도 ★주목 축소. 섹션 입력이 토큰 상한을 넘을 때만 단계가 올라간다(상한 내=0단계).
_MAX_REPORT_REDUCTION = 2

# [월별 흐름] 헤더 공통 꼬리 — 전체/축소(★주목) 양쪽 동일 서술 가이드(길흉=운 품질 1차 기준).
_MONTH_FLOW_GUIDE_TAIL = (
    "좋은 달과 주의할 달의 1차 기준은 사건 밀도가 아니라 각 달의 운 품질 등급〈…〉"
    "('강한 용신운'>'용신운(부분)'>'혼합'>'기신운')이며, 사건(이직·이사 등)은 그 위에 십성으로 "
    "얹어 '무슨 일'을 설명한다. '강한 용신운' 달은 두드러진 사건이 없어도 기반이 가장 좋은"
    "(가장 도움되는) 달로 짚고, 각 달 기운의 활용·대비 방향도 곁들일 것. 좋은/주의 라벨은 "
    "표의 등급·⚠ 마커가 실제로 있는 달에만 붙인다 — 표에 없는 주의 달이나 좋은 달을 균형을 "
    "위해 만들어 넣지 말 것."
)
# 지역 추천(거주지 평가 + 추천) — compiled 미빌드 시 None(graceful).
_COMPILED = _BACKEND / "compiled"
_region_orch: object | None = None
_region_orch_init = False


def _get_region_orchestrator() -> object | None:
    """지역 추천 오케스트레이터 lazy 싱글턴. compiled 프로필·행정 registry 필요(미빌드면 None)."""
    global _region_orch, _region_orch_init
    if _region_orch_init:
        return _region_orch
    _region_orch_init = True
    profiles = _COMPILED / "region_element_profiles_v1.json"
    admin = _COMPILED / "region_admin_units_v1.json"
    if not (profiles.exists() and admin.exists()):
        return None
    from saju_engines.region_element_engine import RegionElementEngine
    from saju_engines.region_geo_stubs import DirectionalFeatureAdapter
    from saju_engines.region_recommendation_orchestrator import (
        RegionRecommendationOrchestrator,
    )

    directional = _COMPILED / "region_directional_summary_v1.json"
    engine = RegionElementEngine(_DICTS, profiles, admin)
    _region_orch = RegionRecommendationOrchestrator(
        engine,
        DirectionalFeatureAdapter(directional if directional.exists() else None),
    )
    return _region_orch


def _residence_region(owner_id: str | None) -> str | None:
    """소유자 프로필의 거주 지역(없으면 None, 무DB/미설정 graceful)."""
    if owner_id is None:
        return None
    try:
        from .personalization import _get_profile_store

        store = _get_profile_store()
        if store is None:
            return None
        profile = store.load(owner_id)
        if profile is None or profile.extended is None or profile.extended.residence is None:
            return None
        return profile.extended.residence.region or None
    except Exception:  # noqa: BLE001 — 프로필 조회 실패가 리포트를 막지 않도록
        return None


def _load_extended_profile(subject_id: str | None):
    """subject 확장 프로필(물상 사실 맥락 주입용). 무DB/미설정/부재는 graceful None."""
    if subject_id is None:
        return None
    try:
        from .personalization import _get_profile_store

        store = _get_profile_store()
        if store is None:
            return None
        profile = store.load(subject_id)
        return profile.extended if profile is not None else None
    except Exception:  # noqa: BLE001 — 프로필 조회 실패가 리포트를 막지 않도록
        return None


# 이벤트 종류 → 도메인(21키 EventKeyV2 기준, Phase 7). FOCUS 주제 스코핑에 쓴다.
_EVENT_DOMAIN: dict[str, str] = {str(k): v for k, v in _EVENT_DOMAIN_V2.items()}
_TOPIC_DOMAINS = set(_EVENT_DOMAIN.values())
# 생애 변곡점 연표(F-14)의 도메인 라벨(docs/10 3-1 — 사용자 노출 한글).
_LIFETIME_DOMAIN_KO: dict[str, str] = {
    "career": "직업",
    "wealth": "재물",
    "relationship": "관계·결혼",
    "relocation": "이동",
    "health": "건강",
    "education": "학업",
}
# 길흉 결 라벨 — overview_cluster_key의 방향 축(pos/neg/mixed)을 사용자 어휘로.
_LIFETIME_TONE_KO: dict[str, str] = {"pos": "길", "neg": "주의", "mixed": "혼합"}
# 인생 그래프 대운 상태(지남/현재/예정) 한글 — 종합·요약 카드 표기(2026-11-07).
_STATUS_KO: dict[str, str] = {"past": "지남", "current": "현재", "future": "예정"}
# 예측(향후 N년) 테마 — 과거가 아닌 오늘 이후를 앵커링할 주제(총운/궁합 비교는 제외).
_FORECAST_TOPICS = {"career", "wealth", "relationship"}


_BLANK_LINES = re.compile(r"\n[ \t]*\n(?:[ \t]*\n)+")  # 연속 빈 줄(2줄 초과)
_TRAIL_WS = re.compile(r"[ \t]+\n")  # 줄 끝 공백
# 본문 끝에 누출된 '근거 경로: …' 줄(내부 근거) — 결정적 제거(2026-06-16, 순화).
_EVIDENCE_LINE = re.compile(r"(?m)^[ \t]*근거 경로\s*[:：].*$")
# 저작 지시 누출 줄(2026-08-14) — 부록 점수표의 verbatim 복사 지시에 딸려 LLM이 표 위
# '[점수표 …]' 라벨 줄이나 구 캡션 줄('(신호 강도는 좋고 나쁨이 아니라 …)')을 본문에
# 그대로 복사한 경우 결정적으로 제거한다(재생성 없이 후처리 안전망).
_AUTHORING_LEAK_LINE = re.compile(
    r"(?m)^[ \t]*(?:\[점수표[^\]\n]*\]|\(신호 강도는 좋고 나쁨이 아니라[^)\n]*\))[ \t]*$"
)


def _tighten(text: str) -> str:
    """LLM 출력의 지면 낭비 정규화 — 연속 빈 줄을 1개로, 줄 끝 공백 제거(공백수정 안전망).

    프롬프트 지시(지면 절약)를 LLM이 어겨도 렌더 페이지가 부풀지 않도록 후처리한다.
    마크다운 표·문단 구분에 필요한 빈 줄 1개는 보존한다. 아울러 내부 근거인 '근거 경로:'
    줄과 점수표 저작 지시 줄('[점수표 …]'·구 강도 캡션)이 본문에 그대로 노출된 경우
    (전문용어·지시문 누출) 결정적으로 제거한다.
    """
    text = _EVIDENCE_LINE.sub("", text)
    text = _AUTHORING_LEAK_LINE.sub("", text)
    text = _TRAIL_WS.sub("\n", text)
    text = _BLANK_LINES.sub("\n\n", text)
    return text.strip()


# 서두 반복 금지 재료로 보관하는 직전 섹션 첫 문장 개수 — 너무 많으면 프롬프트만 길어진다.
_MAX_RECENT_OPENINGS = 3


def _period_end_month(period: str) -> str:
    """기간의 끝 달(YYYY-MM) — 연('2026')=그 해 12월, 월('2026-02')=그대로, 일=그 달."""
    if len(period) == 4:
        return f"{period}-12"
    if len(period) == 7:
        return period
    return period[:7]


# 다년 월운·세운 스펙트럼이 다룰 예측 연도 폭(향후 N년). 월운은 비용·토큰을 감안해 +5년까지만
# 생성한다(그 이상은 세운 단위로 충분 — docs/10 FOCUS 스코프 '현재월~+5년'과 정합).
_FORECAST_FORWARD_YEARS = 5


_NATAL_LUCK_ROLE_HEADER = "[원국 구조 × 운에서 온 글자"


def _append_natal_luck_role(lines: list[str], data: _ReportData, labels: list[str]) -> None:
    """기간 섹션 본문에 '원국 구조 × 운에서 온 글자' 블록을 한 번만 붙인다(2026-11-18).

    같은 십성이라도 명식마다 역할이 다르므로 테마·한해 리포트의 기간 섹션(연도 스펙트럼·주목할
    달·연도별 상세·도메인 섹션) 전부에 싣는다 — 직업·재물·관계뿐 아니라 건강·학업·이사 테마도.
    라벨이 없거나 이미 붙었거나 엔진이 빈 목록을 주면(플래그 OFF·시주 미상) 아무것도 하지 않는다.
    """
    if not labels:
        return
    if not any(ln.startswith(_NATAL_LUCK_ROLE_HEADER) for ln in lines):
        block = data.natal_luck_role_lines(labels)
        if block:
            lines += ["", *block]
    # 대운이 원국과 이루는 충·형(2026-12-29) — 기간 층의 관계 블록에 없는 대운–원국 충·형·삼형
    # 완성을 그 대운 10년의 배경으로 싣는다. 섹션당 한 번.
    if not any(ln.startswith(_DAEWOON_NATAL_RELATION_HEADER) for ln in lines):
        dw_block = data.daewoon_natal_relation_lines(labels)
        if dw_block:
            lines += ["", *dw_block]
    # 운 층 사이의 천간 극(2026-12-29) — 대운과 세운, 세운·대운과 월운의 천간이 서로 극하는 관계와
    # 극을 받는 글자의 역할로 본 방향. 섹션당 한 번.
    if not any(ln.startswith(_LUCK_LAYER_STEM_CONTROL_HEADER) for ln in lines):
        sc_block = data.luck_layer_stem_control_lines(labels)
        if sc_block:
            lines += ["", *sc_block]
    # 글자 물상의 운 적용(2026-12-29) — 같은 기간의 운 글자가 일간과 만나 서는 그림과 원국 칸의
    # 묶임을 같은 층 순서(대운 → 세운 → 월운)로 싣는다. 섹션당 한 번.
    if not any(ln.startswith(_STEM_PAIR_LUCK_HEADER) for ln in lines):
        sp_block = data.stem_pair_luck_lines(labels)
        if sp_block:
            lines += ["", *sp_block]
    _append_stage_motion(lines, data, labels)
    _append_season_fortune(lines, data, labels)
    _append_climate_image(lines, data, labels)


_STAGE_MOTION_HEADER = "[대운 활동 방향"
_STEM_PAIR_LUCK_HEADER = "[글자 물상 — 운에서 드는 글자"
_DAEWOON_NATAL_RELATION_HEADER = "[대운이 원국과 이루는 충·형"
_LUCK_LAYER_STEM_CONTROL_HEADER = "[위 층 운과 아래 층 운 사이 — 천간의 극"
_CLIMATE_IMAGE_HEADER = "[조후 물상"


def _append_stage_motion(lines: list[str], data: _ReportData, labels: list[str]) -> None:
    """기간 섹션 본문에 대운 활동 방향 블록을 한 번만 붙인다(2026-12-17 데굴님 결정).

    '원국 구조 × 운' 블록과 같은 자리(테마·한해 리포트의 기간 섹션 전부)에 싣는다 — 여러 해를
    다루는 풀이는 대운의 배경이 가장 큰 흐름이다. 라벨(YYYY·YYYY-MM)의 해 범위를 창으로 쓴다.
    이미 붙었거나 엔진이 빈 목록을 주면(플래그 OFF·대운표 없음) 아무것도 하지 않는다.
    """
    if any(ln.startswith(_STAGE_MOTION_HEADER) for ln in lines):
        return
    years = sorted({int(lb[:4]) for lb in labels if lb[:4].isdigit()})
    if not years:
        return
    block = daewoon_motion_lines(data.result, years[0], years[-1])
    if block:
        lines += ["", *block]


def _append_season_fortune(lines: list[str], data: _ReportData, labels: list[str]) -> None:
    """기간 섹션 본문에 계절 길흉 구간 참고 줄을 한 번만 붙인다(2026-11-18 데굴님 제공 규칙).

    '원국 구조 × 운' 블록과 같은 자리(테마·한해 리포트의 기간 섹션)에 싣는다. 해 3개·달 6개
    상한을 넘는 섹션(총운 대운별 페이지 등)·월주 없음·플래그 OFF 면 아무것도 하지 않는다.
    """
    from saju_engines.season_fortune import SEASON_FORTUNE_HEADER

    if any(ln.startswith(SEASON_FORTUNE_HEADER) for ln in lines):
        return
    block = data.season_fortune_lines(labels)
    if block:
        lines += ["", *block]


def _append_climate_image(lines: list[str], data: _ReportData, labels: list[str]) -> None:
    """기간 섹션 본문에 조후 물상 블록을 한 번만 붙인다(2027-01-02 데굴님 결정 — 물상 풀이용).

    '원국 구조 × 운' 블록과 같은 자리(테마·한해 리포트의 기간 섹션)에 싣는다. 원국의 한난·조습
    축이 서지 않은 명식·해 상한을 넘는 섹션·성립한 줄이 없는 기간·플래그 OFF 면 아무것도 하지
    않는다.
    """
    if any(ln.startswith(_CLIMATE_IMAGE_HEADER) for ln in lines):
        return
    block = data.climate_image_lines(labels)
    if block:
        lines += ["", *block]


def _forecast_years(spec: ReportSpec, today: date) -> list[int]:
    """월운 생성·세운 스펙트럼이 다룰 연도 목록(오늘 연도 ~ min(기간 끝, 오늘+5년)).

    RPT_YEAR는 단일 대상 연도(미래 연도 가능)만 생성한다. 그 외(FOCUS·FULL)는 향후 창으로
    한정해 과거 달까지 대량 생성하지 않는다(과거 월 디테일은 세운/검증 섹션이 담당).
    """
    start_raw, end_raw = spec.period.start[:4], spec.period.end[:4]
    if spec.product_code == "RPT_YEAR" and start_raw.isdigit():
        return [int(start_raw)]
    lo = today.year
    hi = lo + _FORECAST_FORWARD_YEARS
    if end_raw.isdigit():
        hi = min(hi, max(int(end_raw), lo))
    return list(range(lo, hi + 1))


# 섹션별 작성 지침(docs/10 3·4장 데이터소스 요약 — 목차 규격은 report_plan이 강제).
# 부록 점수표 공통 가이드(W-09·J-08·R-08·RP-10) — 표 verbatim 유지 + 내부 표기 비노출.
# 2026-08-14 누출 수정: 표 위 '[점수표]' 라벨 등 대괄호 내부 표기는 본문 복사를 금지하고,
# '신호 강도=발동 강도(길흉 아님)' 안내는 표 안 캡션 대신 LLM이 자기 문장으로 풀어 쓴다
# (캡션을 표 블록에 끼우면 verbatim 지시에 따라 그대로 사용자 노출 — 실사용 리포트 실증).
_SCORE_TABLE_GUIDE = (
    "아래 점수표를 마크다운 표 형식(| ... |)과 구분선(|---|)까지 그대로 본문에 포함하라"
    "(이 부록 섹션은 평문 규칙의 예외 — 표 기호 유지). 표 안 수치·간지·방향은 한 글자도 바꾸지"
    " 말고, 표 밖에서 새 수치를 만들지 말 것. 표 위아래에 짧은 안내문만 덧붙여라. "
    "'[점수표]' 같은 대괄호 라벨 줄은 내부 표기이니 본문에 옮기지 말 것. 안내문에는 신호 "
    "강도가 좋고 나쁨이 아니라 그 주제가 얼마나 강하게 발동하는가를 뜻하며(강도가 높고 예상 "
    "방향이 부정이면 부정 쪽으로 강하게 움직인다는 뜻), 예상 방향과 함께 읽어야 한다는 점을 "
    "자기 문장으로 풀어 쓸 것."
)
# 비연애 관계(부모·자식·가족·친구·직장) 궁합의 RP-02 — 재성/관성·도화(애정 성향) 대신
# 관계를 맺는 성향으로 축을 바꾼다(2026-10-15 데굴님 승인). 제목은 docs/10 규격 그대로.
_RP02_NON_ROMANTIC_GUIDE = (
    "본인이 사람과 관계를 맺는 성향(소통 방식·거리 조절·역할 기대·갈등 대응)을 짧게 서술할 것. "
    "연애·배우자·도화·인연 프레임은 쓰지 말 것(상대는 연애 대상이 아니다)."
)
_SECTION_GUIDES: dict[str, str] = {
    "F-01": "사주 원국의 전체 그림을 소개할 것 — 4주 구성과 각 주의 십성·운성을 쉬운 비유로.",
    "F-02": "일간 글자의 물상과 일주 서사를 중심으로 타고난 기질을 풀어낼 것. 외면과 내면이 "
    "모두 장점이면 '…한 외면과 …한 내면을 함께 갖춘'처럼 병렬 한 문장으로 쓸 것(역접은 장점↔약점"
    "일 때만).",
    "F-03": "원국 십성 구성([명식 해석 자료]의 십성 발췌)을 엮어 사회적 성향을 서술할 것.",
    "F-04": "강약·격국·용신 판정과 그 근거를 설명할 것 — 용신 오행을 명시적으로 표기할 것.",
    "F-05": "신살·공망·특수 구조를 양면(빛/그림자)으로 설명할 것 — 신살은 보조 자료임을 전제. "
    "각 신살(길성·흉살)은 그 주의 정점 시기(년=초년·배경 / 월=청년·사회 / 일=중년·본인 / "
    "시=말년·결실)에 직접 작동하되, 정점 이전엔 잠재(늦게 발현)·정점 이후엔 배경·누적/잔존으로 "
    "평생 이어진다(초년 길성이 중년에 사라진다고 보지 말 것). 운이 그 자리를 합·충·형으로 "
    "건드리면 재활성되며, 그래도 단독 사건 단정은 금지(길성=완충·도움, 흉살=리스크·주의).",
    "F-06": "앞 섹션들의 재료를 종합해 성격·취향·행동 패턴의 이야기로 묶을 것.",
    # 1부 신설(2026-11-07 총운 개편) — 원국 전용. 대운·세운·연도·'언제'는 쓰지 않는다(2부 몫).
    "F-06b": "원국만으로 관계·연애의 결(사랑을 대하는 방식·연애 유형·배우자궁·배우자성 축)과 "
    "[미혼 배우자상](재미로 보는 겉모습 포함)을 서술할 것. 만남·결혼의 '시기'는 쓰지 말 것 — "
    "언제의 이야기는 2부 인생 그래프·대운별 상세 몫이다. 결혼 강요·낙인 표현 금지.",
    "F-06c": "원국만으로 적성·일하는 방식·재물 그릇을 서술할 것 — [직업 분야 근거]와 [직업 분야 "
    "지침]을 따르고 [조직 규모 적합]으로 어울리는 조직 결을 짚으며, [원국 횡재 그릇]과 부/귀 "
    "지향으로 돈을 담는 그릇의 크기·방식을 설명할 것. 취업·이직·재물의 '시기'는 쓰지 말 것"
    "(2부 몫).",
    # 2부 과거(F-07~F-09) — 시간범위를 '출생~현재'로 한정. 미래 연·월 사건 디테일은 3·4부
    # (현재 대운 정밀·향후 로드맵·고점 연도)의 몫이므로 여기서 끌어오지 말 것(데이터-목적 정합).
    "F-07": "첫 대운부터 90세까지 전체 대운(10년 단위)의 색깔·주제·전환점을 순서대로 짚어 인생 "
    "궤적의 큰 모양을 그릴 것 — [지남] 대운은 '이런 흐름이 지나갔을 시기'로 회고하며 적중 확인을 "
    "유도(단정 금지), '현재 대운' 표기 행은 진행형, [예정] 대운은 활성화 창으로. 대운표의 '발현' "
    "모드(계기 선인식→현실화 누적 경향과 그 예외)로 시기감을 주되 전반·후반 연차로 나눠 단정하지 "
    "말고, 특정 연도·월의 사건 디테일은 다루지 말 것 — 그건 뒤의 인생 그래프·대운별 상세 몫이다. "
    "[대운 전수 체크리스트]의 대운을 하나도 빠뜨리지 말 것.",
    "F-08": "과거 검증 신호(M14)를 토대로 지나온 시기의 주요 사건 가능성을 연도대별로 복원해 "
    "서술할 것. 대운표는 그 사건이 어느 대운기였는지 맥락으로만 쓰고, 미래 시점은 다루지 "
    "말 것.",
    "F-09": "사용자가 스스로 대조할 수 있도록 과거 검증 신호(M14)를 확인 포인트 체크리스트로 "
    "정리할 것 — 단정 말고 '이 무렵 이런 일이 있었는지' 묻는 형태. 미래 시점은 다루지 "
    "말 것.",
    # 4부 미래 — 생애 개편(2026-08-13, docs/10 3-1~3-4).
    "F-13": "현재 이후 잔여 생애의 모든 대운을 순서대로 로드맵화할 것 — 각 대운의 색깔·주제·"
    "전환점을 짚되, 특정 연·월 사건 디테일은 생애 변곡점 연표(다음 섹션) 몫이므로 대운 단위 "
    "큰 흐름만 서술할 것.",
    # 2026-12-17 — 굵은 선(흐름선) = 운 점수와 대운 12운성 높이의 평균, 대운 칸 배경색 = 그 부호.
    # 종전 문구는 2026-11-08 에 없앤 누적 운세선·[누적 흐름] 블록을 가리키고 있었다. 화면·본문에서
    # 배경색 칸을 '띠'라고 부르지 않는다(태어난 해의 띠로 읽힌다 — 데굴님 지적).
    "F-14": "이 섹션은 화면에 엔진이 그린 인생 그래프(대운 칸 배경색·굵은 선·해마다의 운 선·주요 "
    "이벤트 마커)와 함께 보인다. 아래 [인생 그래프 데이터]를 근거로 그래프 읽는 법(대운 칸 배경색="
    "대운마다의 흐름(좋은 흐름/힘든 흐름), 굵은 선=대운 흐름선(용신으로 본 운과 12운성의 기운을 "
    "합친 값), 점 옆 글자=그 대운의 12운성, 가는 선=해마다의 운, 마커=결혼·취업·이직·이사·재물 "
    "유입·위기 후보)과 큰 모양(흐름선이 어느 대운에서 보통선을 넘고 어디서 가장 높거나 낮은지)만 "
    "짧게 해설할 것. [운 흐름과 활동 방향]의 추세 라벨로 '지금이 이전 대운보다 좋아지는 흐름인지 "
    "나빠지는 흐름인지'를 한 문장으로 밝히고, 지금 대운이 밖에서 움직이는 때인지 안에서 다지는 "
    "때인지를 한 문장 덧붙일 것(라벨 밖 판단 금지). 본문에 '띠'라는 낱말은 쓰지 말고 '좋은 흐름'·"
    "'힘든 흐름'으로 쓸 것. 연도별 상세·개별 사건 서술은 하지 말 것 — 그건 다음 대운별 상세 페이지 "
    "몫이다. "
    "마커가 없는 대운을 '아무 일 없는 시기'로 단정하지 말 것. 마지막 문단은 "
    "[앞으로의 긍정 창]에서 종류별 **가장 가까운 창**을 한 줄씩 짚어 앞으로 기대할 시기를 먼저 "
    "보여 줄 것(먼 창만 골라 늦은 시기를 강조하지 말 것). 90세 이후는 '풀이는 90세까지를 기준으로 "
    "본다'고 한 줄로만 안내할 것.",
    "F-14b": "아래 [대운별 주요 이벤트 정리]와 [대운별 페이지 요약]을 통합해, 초년·청년·중년·말년 "
    "단계별로 내 인생이 어떤 모양으로 진행되는지 한 번에 정리할 것. 앞 페이지와 다른 연도·사건을 "
    "새로 만들지 말고, 과거는 회고·적중 확인 유도(단정 금지), 미래는 활성화 창(사건명은 그대로, "
    "확정 어미만 금지)으로. 단계마다 흐름의 결(상승·정체·전환)과 그 단계의 주요 이벤트를 짝지어 "
    "서술하고, 미래 단계는 [앞으로의 긍정 창]의 가장 가까운 창(결혼·취업·이직·재물 유입·이사)을 "
    "먼저 짚어 기대할 시기를 보여 준 뒤 주의 시기를 덧붙일 것. 마지막에 전체를 한 문단으로 요약할 "
    "것.",
    "F-15": "직업 구조(관성·식상·재성)와 적합 분야·추구 방향을 서술하되 적합 분야는 [직업 분야 "
    "근거](십성 기능 표)와 [직업 분야 지침]을 따르고, [조직 규모 적합] 지침에 따라 어울리는 조직 "
    "결(대기업/중견·중소/스타트업 등)을 짚을 것 — 합격·승진은 가능성형으로(확정 어미만 금지).",
    "F-17": "연애·결혼의 구조와 흐름(만남·결혼 신호·안정기)을 서술할 것 — 부모·자녀는 별도 "
    "섹션 몫이므로 다루지 말 것. 결혼은 가능성형으로('결혼이 거론될 수 있는 해'), 확정 어미·"
    "재촉·낙인 표현 금지.",
    "F-17b": "부모·가족과의 관계 결, 부모의 건강을 챙기면 좋을 주의 시기(부모성=인성(모친)·"
    "편재(부친)와 부모궁(월주)을 운이 충·형으로 자극하는 신호, 위험 항목 가족 책임 부담)와 "
    "돌봄 방향을 서술할 것. 사망·사별 단정은 절대 금지 — '이별·상실 계열 신호가 강해지는 "
    "시기', '곁을 지키고 건강을 챙길 시기' 프레임만 쓰고, 수명 예측 표현을 쓰지 말 것.",
    "F-17c": "자녀 인연의 구조(시주·자녀성), 출생 가능성이 활성화되는 시기 후보, 자녀와의 "
    "관계·양육 결을 서술할 것 — 임신·출산은 가능성형으로(확정 어미만 금지). 무자녀·미혼이면 "
    "가능성 서술로, 자녀 정보가 입력돼 있으면 그 관계 중심으로.",
    "F-20b": "아래 [방위 활용] 재료(연지 삼합 기준 12신살 방위판·목적 전체 표(피함 열)·강한 회피·"
    "민속 흉방·삼재 흐름)를 '나의 방향운' 형식으로 풀 것 — ①동·남·서·북 네 방향판(각 방향의 3신살 "
    "구간과 어울리는 활동)을 먼저 소개하고 ②공부·수면·만남·발표·영업·이사 등 목적별로 '어느 쪽을 "
    "어떻게(바라보기/위치/머리/이동/출입구)' 활용하는지와 그 목적에는 피하는 지지를 본인 방 "
    "기준으로 "
    "안내한 뒤 ③[강한 회피]가 있으면 시간 한정으로 짚고 ④민속 흉방은 '민속에서는 ○쪽은 …한 이유로 "
    "피하는 방향으로 본다'는 추가 정보로 이사·증축 등 큰 공간 변동에 한해 한 문단, ⑤가까운 "
    "삼재 해가 "
    "있으면 3단계 변화 흐름으로 짚을 것. 방향 자체의 길흉 단정·절대흉방 금지, 앞 섹션의 용신 오행 "
    "방위와 합산 금지(별개 질문임을 한 문장).",
    "Y-11b": "아래 [방위 활용]·[삼재 흐름] 재료로 이 해의 방위 활용과 삼재 단계를 풀 것 — 목적별 "
    "방향(본인 방 기준)과 피하는 지지를 올해 계획(시험·이사·만남·발표 등)과 연결해 안내하고, [강한 "
    "회피]가 있으면 올해 한정으로, 민속 흉방은 '민속에서는 ○쪽은 …한 이유로 피하는 방향으로 "
    "본다'는 "
    "추가 정보로 이사·증축 등에 한해 짧게, 올해가 삼재 해면 들/눌/날 어느 단계인지와 그 의미(이동→"
    "마찰·적응→정리)를, 아니면 삼재 해가 아님을 한 문장으로만. 길흉 단정·공포 조장·절대흉방 금지, "
    "Y-11 용신 오행 방위와 합산 금지.",
    "F-18b": "생애에서 이동(이사·주거 변화) 신호가 강해지는 시기와 이동의 성격(주거/직장 동반 "
    "등)을 서술할 것 — 이사는 '이사가 거론될 수 있는 시기'처럼 가능성형으로(확정 어미만 금지), "
    "신호 시기와 실제 이사 시기가 다를 수 있음은 한 문장으로만. 지역 추천은 아래 거주지 "
    "블록이 있을 때만 그 범위에서.",
    "F-22": "이 섹션 끝에는 대운(생애)·세운·월운 간지 달력표가 엔진 계산값으로 자동 첨부된다. "
    "본문에서 간지 표를 직접 만들지 말 것(간지를 지어내면 안 됨) — 그 표를 어떻게 읽는지 "
    "(대운의 천간=계기·지지=현실 기반 역할, 세운·월운의 의미) 안내하고, 본문에 등장한 "
    "용어를 아래 [용어 사전] 기준으로 짧게 풀이하는 데 집중할 것. 용어 풀이는 산문으로 "
    "뭉치지 말고 **용어마다 줄을 바꿔** '- 용어: 설명' 마크다운 목록으로 작성할 것 — "
    "이 부록 섹션은 조밀한 산문 규칙의 예외다(한 줄에 용어 하나, 목록 항목 사이 빈 줄 금지).",
    "C-01": "주제와 기간의 핵심 신호를 3–5줄로 요약할 것.",
    "C-02": "주제와 관련된 원국 글자(십성·궁위·관계)만 골라 구조를 설명할 것.",
    "C-04": "이벤트 후보 표의 시기·점수·동반 신호를 타임라인으로 서술할 것.",
    "C-08": "점수표를 그대로 정리하고, 근거는 분류 용어 없이 일상어로 풀어 부록으로 제시할 것. "
    "'[점수표]' 같은 대괄호 라벨 줄은 내부 표기이니 본문에 옮기지 말 것.",
    # ── 재물운 테마 전용(W-01~W-09) ──
    "W-01": "핵심만 5줄 이내로 요약할 것 — 어느 시점에 무엇이, 확장/변동/주의 중 무엇인지.",
    "W-02": "명식에서 드러나는 재물에 대한 성향·태도(정재/편재·안정/확장 지향)를 짧게 서술할 것.",
    "W-03": "재성(정재·편재)·재성궁(일지·월지)·식상생재 경로·재고 등 재물 '구조'만 설명할 것.",
    "W-04": "운에서 재물을 어떻게 모으고 키우는지(축재) 발현 형태를 서술할 것 — 발생≠결과.",
    "W-05": "횡재(편재)·상속(인성·재고)은 가능성으로만. 당첨·복권 단정 금지(로또 번호 거부).",
    "W-06": "향후 5년 재물 흐름을 시점 클러스터로 타임라인화할 것 — 같은 시점 사건은 묶어서.",
    "W-07": "주목할 달을 정밀 십성·관계로 풀되, 같은 원국 설명을 반복하지 말 것.",
    "W-08": "행동 전략을 시기별로 구체화 — 확장/소액 검증/계약 보류/현금 확보/레버리지 금지 단위.",
    "W-09": _SCORE_TABLE_GUIDE,
    # ── 직업·사업운 테마 전용(J-01~J-08) ──
    "J-01": "핵심만 5줄 이내로 요약할 것 — 어느 시점에 무엇이, 변동/안정/도전 중 무엇인지.",
    "J-02": "명식에 드러나는 일에 대한 태도(관성/식상·조직형/자유형, 안정/도전)를 짧게 서술할 것.",
    "J-03": "격국·관성(직장)·재성(사업·보상)·식상(표현·기술) 등 직업 '구조'만 설명할 것.",
    "J-04": "운에서 직업이 어떻게 움직이는지(이직·승진·창업·확장) 발현 형태만 — 발생≠결과.",
    "J-05": "향후 5년 직업 흐름을 시점 클러스터로 타임라인화할 것 — 같은 시점 사건은 묶어서.",
    "J-06": "주목할 달을 정밀 십성·관계로 풀되, 같은 원국 설명을 반복하지 말 것. 특정 달을 "
    "취업·합격 등 결과와 묶어 확정하지 말고, 사건명은 그대로 둔 채 '면접·제안이 들어올 수 있는 "
    "달'처럼 가능성형으로 표현할 것.",
    "J-07": "행동 전략을 시기별로 — 이동/유지/준비/네트워킹/도전 보류 단위. 승진·합격은 "
    "가능성형으로(확정 어미만 금지).",
    "J-08": _SCORE_TABLE_GUIDE,
    # ── 관계·애정운 테마 전용(R-01~R-08, 단독 모드 베이스) ──
    "R-01": "핵심만 5줄 이내로 — 어느 시점에 어떤 인연 에너지(만남/안정/갈등)가 활성인지.",
    "R-02": "명식에 드러나는 애정 성향(재성/관성·도화·표현 방식, 거리감/몰입)을 짧게 서술할 것.",
    "R-03": "일지(배우자궁)·재성/관성·도화/홍염 등 배우자·인연 '구조'만. 확정 어미·낙인 표현 금지.",
    "R-04": "운에서 인연이 어떻게 움직이는지(만남·결혼 신호·갈등·정리) 발현 형태만 — 발생≠결과.",
    "R-05": "향후 5년 애정 흐름을 시점 클러스터로 타임라인화할 것 — 같은 시점 사건은 묶어서.",
    "R-06": "주목할 달을 정밀 십성·관계로 풀되, 같은 원국 설명을 반복하지 말 것.",
    "R-07": "행동 전략을 — 다가서기/거리두기/대화/정리 준비 단위. 상대 강요·운명론 표현 금지. "
    "정리(이별·이혼)를 다룰 땐, 운이 저점인 시기엔 큰 결정을 서두르지 말고 보류·시간 "
    "견디기를 권하고(조급함 자체가 신호), 사유가 외도·폭력처럼 신뢰·안전이 깨지는 문제면 "
    "회복이 어려운 영역, 성격 차이·건강이면 노력·시간으로 달라질 수 있는 영역으로 결을 "
    "나눠 안내할 것.",
    "R-08": _SCORE_TABLE_GUIDE,
    # ── 관계·애정운 궁합(상대 선택) 모드 전용(RP-01~RP-10) ──
    "RP-01": "두 사람 관계를 5줄 이내로 — 어떤 결의 조합이고 어디에 강점/마찰이 있는지.",
    "RP-02": "본인의 애정 성향(재성/관성·도화·표현 방식)을 짧게 서술할 것.",
    "RP-03": "아래 상대 명식 블록만 근거로 상대가 어떤 사람인지 솔직하게 서술할 것 — "
    "좋은 점·부담스러운 점을 균형 있게. 확정 어미·낙인·외모/소득 추측 금지.",
    "RP-04": "아래 궁합 신호(일주·십성·용신)를 근거로 두 사람의 구조적 결합을 설명할 것. "
    "신호의 방향(보완/마찰)을 그대로 반영하되 점수를 지어내지 말 것.",
    "RP-05": "궁합 신호를 강점과 마찰점으로 나눠 솔직하게 정리할 것 — 좋게 포장하지 말 것. "
    "마찰점도 '관계가 끝난다' 류 단정 금지, 관리 가능한 영역으로 제시.",
    "RP-06": "운에서 두 사람이 함께 겪을 흐름을 시점 클러스터로 타임라인화할 것(향후 5년).",
    "RP-07": "주목할 달을 정밀 십성·관계로 풀되, 같은 원국 설명을 반복하지 말 것.",
    "RP-08": "마찰 신호가 있다면 그것을 극복하기 위한 마음가짐과 구체적 행동을 제시할 것 — "
    "상대 탓·운명론·강요 금지. 본인이 바꿀 수 있는 태도와 대화법 중심.",
    "RP-09": "관계 운영 전략을 — 다가서기/거리두기/대화/기대 조정 단위. 강요·확정 표현 금지. "
    "관계 정리를 고민하는 맥락이면, 운이 저점인 시기엔 큰 결정을 보류·시간 견디기를 "
    "권하고(조급함이 신호), 사유가 외도·폭력이면 회복이 어려운 영역, 성격·건강이면 "
    "노력·시간으로 달라질 수 있는 영역으로 결을 나눠 안내할 것.",
    "RP-10": _SCORE_TABLE_GUIDE,
    # ── 한해풀이 전용(Y-01~Y-12, 단일 년도 — 짧은 기간 전제) ──
    "Y-01": "선택한 해의 핵심을 5줄 이내로 — 무엇이(확장/변동/주의) 어느 분기에 활성인지.",
    "Y-02": "강약·격국·용신을 짧게 짚고 용신 오행을 명시할 것 — 이 해 해석의 기준이 됨. "
    "원국 전체 재설명은 생략하고 핵심만.",
    "Y-03": "올해가 속한 대운의 성격과 그 안에서 이 해의 위치를 설명할 것 — 대운 전체사는 생략.",
    "Y-04": "이 해 세운 간지와 활성 신호(원국과의 합·충·십성 작용)를 풀 것 — 발생≠결과.",
    "Y-05": "아래 [12개월 흐름]의 12개 달을 하나도 빠뜨리지 말고 각 달을 1–2문장으로 조밀하게 "
    "짚을 것 — 한두 강신호만 반복 금지. ★주목 달은 더 자세히, 좋은 달과 주의할 달을 함께, "
    "각 달 기운의 활용·대비 방향도 곁들일 것.",
    "Y-06": "이 해 직업·사업 흐름(이동·승진·확장·도전)을 발현 형태로 — 합격·승진은 가능성형으로"
    "(확정 어미만 금지).",
    "Y-07": "이 해 재물 흐름(수입·지출·투자·계약)을 발현 형태로 — 당첨·복권 단정 금지(로또 거부).",
    "Y-08": "이 해 관계·가정 흐름(만남·안정·갈등·정리)을 발현 형태로 — 확정 어미·낙인 금지.",
    "Y-09": "이 해 건강·주의 시기를 — 과로/사고/컨디션 저하 등 관리 관점으로. 주의 부위·시술 "
    "가능성은 가능성형으로 쓰되 특정 질병의 진단·확정은 금지.",
    "Y-10": "이 해 행동 전략을 분기·시기 단위로 구체화 — 시도/대기/준비/보류 단위.",
    "Y-11": "이 해 개운·보완 가이드를 용신 오행 기준으로 — 색·방위·생활 습관 등 실천 항목 중심.",
    "Y-12": "이 섹션 끝에는 이 해 12개월 간지 달력표가 엔진 계산값으로 자동 첨부된다. 본문에서 "
    "간지 표를 직접 만들지 말 것(간지를 지어내면 안 됨) — 월별 간지를 목록으로 다시 나열하는 "
    "것도 금지(첨부 표와 중복). 간지를 적을 때는 '癸丑(계축)'처럼 한 번만 병기하고 독음을 겹쳐 "
    "쓰지 말 것. 표 읽는 법을 안내하고, 본문에 "
    "등장한 용어를 아래 [용어 사전] 기준으로 짧게 풀이하는 데 집중할 것. 용어 풀이는 "
    "산문으로 뭉치지 말고 **용어마다 줄을 바꿔** '- 용어: 설명' 마크다운 목록으로 작성할 "
    "것 — 이 부록 섹션은 조밀한 산문 규칙의 예외다(한 줄에 용어 하나, 목록 항목 사이 "
    "빈 줄 금지).",
}
_DEFAULT_GUIDE = "아래 데이터 블록의 사실만 사용해 섹션 제목에 맞는 이야기로 서술할 것."
# 명식 구조 섹션(운 데이터 블록 미부착) — 인사·원국 재설명 1회 원칙.
_NATAL_SECTIONS = {
    "F-01",
    "F-02",
    "F-03",
    "F-04",
    "F-05",
    "F-06",
    "F-06b",  # 총운 개편(2026-11-07) — 관계·연애 성향·배우자상(원국 전용)
    "F-06c",  # 총운 개편(2026-11-07) — 적성·일 방식·재물 그릇(원국 전용)
    "C-02",
    "W-02",
    "W-03",
    "J-02",
    "J-03",
    "R-02",
    "R-03",
    "RP-02",
    "RL-02",  # 이사 테마 — 이동·정착 성향(원국 기초)
    "Y-02",  # 한해풀이 — 원국+용신 기초(운 데이터 블록 미부착)
}
# 부록 점수표 섹션(실제 표 부착).
_SCORE_TABLE_SECTIONS = {"C-08", "W-09", "J-08", "R-08", "RP-10", "RL-08"}

#: 커리어 전이 블록을 붙일 섹션 — 이직·전환의 **진행 형태와 관문**을 다루는 곳만.
#: 구조(J-03)·태도(J-02)·점수표(J-08)는 전이 서술 대상이 아니라 제외한다.
_CAREER_TRANSITION_SECTIONS = {"J-04", "J-05", "J-07", "Y-06", "F-15"}
# 이사 테마 — 십성 이유분류(reason_profiles) surface 섹션(이사 고도화 R2).
_RELOCATION_REASON_SECTIONS = {"RL-03"}
# 선발·배치 보조 부착 섹션(2026-07-14 방안 2, 데굴님 확정 — 목차 불변): 운 신호 섹션에
# 조건부(notable) 부착. education topic의 C-04는 build_section_context에서 동적 판정.
_SELECTION_AUX_SECTIONS: dict[str, str] = {
    "RL-04": "housing_subscription",  # 이사 테마 — 청약·공공주택
    "J-04": "workplace_assignment",  # 직업 테마 — 근무지·부서 배치
}
_RELOCATION_RISK_SECTIONS = {"RL-05"}
# 현실 과업 절차 참고(2026-07-22 데굴님 승인) — 행동 전략·체크리스트 섹션에 L1/L2 절차
# 지식(task_procedures 팩)을 부착해 운 신호를 실제 단계·의존관계에 연결한다. 목차 불변
# (절대원칙 10 — 컨텍스트 재료만 추가). 선발·배치는 전용 보조(_SELECTION_AUX_SECTIONS) 담당.
_PROCEDURE_PACK_SECTIONS: dict[str, str] = {
    "RL-05": "housing",  # 이사 — 리스크와 계약 전 체크리스트
    "RL-07": "housing",  # 이사 — 행동 전략
    "J-07": "employment",  # 직업 — 행동 전략
}
# 연간 총운(RPT_YEAR) — 세운 천간 십성 이사 유형을 '세운과 활성 신호'(Y-04)에 간결 부착
# (2026-06-18 사용자 확정: 인생 총운 RPT_FULL 미부착, 연간 총운에만 노출).
_RELOCATION_YEAR_SECTIONS = {"Y-04"}
# 이사 테마 — M10 방위 적합(RL-04) / 월별 이동운 흐름·충돌(RL-06) surface.
_RELOCATION_DIRECTION_SECTIONS = {"RL-04"}
_RELOCATION_FLOW_SECTIONS = {"RL-06"}
# 궁합 모드 — 상대 명식 블록 부착 섹션(RP-03).
_PARTNER_NATAL_SECTIONS = {"RP-03"}
# 궁합 모드 — 궁합 신호 블록 부착 섹션(RP-04·RP-05·RP-08).
_COMPAT_SECTIONS = {"RP-04", "RP-05", "RP-08"}
# 섹션 → 도메인(섹션별 도메인 스코프 후보 사용 — 강신호 반복·intent 편향 차단, 2026-06-16).
# 한해풀이 Y-06~Y-09 + 총운 F-15~F-18에 적용(RPT_YEAR·RPT_FULL 동일 강화 — 사용자 확정).
# 시주 미상(3주) 모드에서 바뀌는 섹션 지침 — 시주 궁위 서술을 요구하던 항목만 교체(2026-10-06).
_SECTION_GUIDES_HOUR_UNKNOWN: dict[str, str] = {
    "F-04": "강약·격국·용신 판정을 설명하되 명식 헤더에 '미확정'으로 표시된 항목은 확정하지 말 "
    "것 — 출생시간이 없어 12시진 후보에 따라 달라지는 항목은 '후보가 갈린다'고 밝히고, 용신이 "
    "미확정이면 용신 오행을 지목하지 말 것. 후보 전부 일치한 항목만 그 사실을 전제로 설명할 것.",
    "F-05": "신살·공망·특수 구조를 양면(빛/그림자)으로 설명할 것 — 신살은 보조 자료임을 전제. "
    "출생시간 미상이라 시주(말년·결실 자리) 신살은 산출되지 않았다 — 연·월·일주 세 자리의 정점 "
    "시기(년=초년·배경 / 월=청년·사회 / 일=중년·본인)만 다루고, 말년 자리는 '시주가 없어 보지 "
    "못한다'고 한 번 밝힐 것. 운이 그 자리를 합·충·형으로 건드리면 재활성되며, 그래도 단독 사건 "
    "단정은 금지.",
    "F-17c": "출생시간 미상이라 자녀궁(시주)은 산출되지 않았다 — 이 한계를 서두에 한 번 밝히고, "
    "다른 기둥의 자녀성(식상·관성 등 성별 기준 자녀성)과 운이 그 글자를 자극하는 시기만으로 자녀 "
    "인연·양육 결을 제한해 서술할 것. 시주 궁위 추정 금지, 임신·출산은 가능성형으로(확정 어미만 "
    "금지). 무자녀·미혼이면 가능성 "
    "서술로, 자녀 정보가 입력돼 있으면 그 관계 중심으로.",
}

_SECTION_DOMAIN: dict[str, str] = {
    "Y-06": "career",
    "Y-07": "wealth",
    "Y-08": "relationship",
    "Y-09": "health",
    "F-15": "career",
    "F-16": "wealth",
    "F-17": "relationship",
    "F-17c": "relationship",  # 자녀(CHILDBIRTH 포함 도메인) — 생애 개편(2026-08-13)
    "F-18": "health",
    "F-18b": "relocation",  # 이사·주거 이동 — 생애 개편(2026-08-13)
    "RL-04": "relocation",
    "RL-06": "relocation",  # 이사 테마 — 이동 신호·향후 흐름
    # 테마 FOCUS 종합·주목달 섹션 — 자기 도메인 후보(길·흉 포함)로 반복·편향 차단(2026-06-23).
    "W-06": "wealth",
    "W-07": "wealth",
    "J-05": "career",
    "J-06": "career",
    "R-05": "relationship",
    "R-06": "relationship",
    "RP-06": "relationship",
    "RP-07": "relationship",
}
# 십성의 오행 결(원국 줄)을 싣는 성향 섹션(2026-12-24) — 주제는 `spec.topic` 으로 가른다.
_ELEMENT_MODE_NATAL_SECTIONS = {"W-02", "J-02", "C-02"}
# 실행 흐름 블록(2026-12-26)을 싣는 성향 섹션 → 그 섹션을 쓰는 주제(None = 총운, 주제 없음).
# 총운의 성격·행동 패턴 / 직업 테마의 일에 대한 태도 / 학업 테마의 명식 속 주제 구조(공부를
# 이어 가고 맺는 속도 — 채팅도 학업 영역의 실행 질문에 같은 블록을 싣는다). C-02 는 여러 주제가
# 함께 쓰는 섹션이라 주제를 함께 본다.
_EXECUTION_FLOW_SECTIONS: dict[str, str | None] = {
    "F-06": None, "J-02": "career", "C-02": "education",
}
# 총운의 원국 섹션 가운데 십성의 오행 결(원국 줄)을 싣는 섹션 → 주제 십성군(2026-12-24).
_ELEMENT_MODE_FULL_SECTION_GROUPS: dict[str, tuple[str, ...]] = {
    "F-06c": ("관성", "식상", "재성"),
}
# 암장 십성 층(2026-12-29)의 배우자 줄(숨겨진 애인·비밀 연애 주의형)을 싣는 관계 성향 섹션 —
# 애정 테마 R-03 배우자·인연 구조, 총운 F-06b 관계·연애 성향과 배우자상, 궁합 RP-02 나의 애정
# 성향. 본인의 원국 성향을 말하는 섹션에만 싣는다(기간 섹션·상대 풀이 섹션에는 싣지 않는다).
_AMJANG_PARTNER_SECTIONS = {"R-03", "F-06b", "RP-02"}
# 결혼 결정 안정 창(2026-12-29) 전체 블록을 싣는 관계 기간 섹션 — 애정 테마 R-05 향후 5년, 총운
# F-17, 한해풀이 Y-08, 궁합 RP-06(두 사람 블록 포함). 그 밖의 관계 기간 섹션(R-06·RP-07·F-17c·
# 연도별 상세)에는 그 섹션이 보는 해에 세운의 일지 충 해가 있을 때만 싣는다(되풀이 방지).
_MARRIAGE_DECISION_FULL_SECTIONS = {"R-05", "F-17", "Y-08", "RP-06"}
# 월별 흐름 표(예측 창 각 해 12개월 전체, 연도별 그룹)를 부착하는 섹션 — 좋은·주의·평범 달
# 누락 없이. 한해풀이 Y-05 + 테마 FOCUS '주목할 달' + generic FOCUS 타임라인(2026-06-23 보강).
_MONTH_OVERVIEW_SECTIONS = {"Y-05", "W-07", "J-06", "R-06", "RP-07", "RL-06", "C-04"}
# 궁합 모드에서 상대 운 표(연도·월)가 본인 표 뒤에 함께 붙는 섹션(2026-10-15 데굴님 승인 ③).
# 연도별 상세 페이지(RP-06-Y{연도})도 포함 — _is_pair_luck_section 으로 판정.
_PAIR_LUCK_SECTIONS = {"RP-06", "RP-07"}
_PAIR_LUCK_DIRECTIVE = (
    "[두 사람 표 읽기] 본인 표와 상대 표를 같은 해·달끼리 나란히 읽을 것. 둘 다 움직임이 강한 "
    "시기는 '함께 겪을 시기'로, 한쪽만 강한 시기는 그 사람 쪽 변화로 서술하고 상대 쪽 서술을 "
    "생략하거나 본인만 쓰지 말 것. 두 사람의 사건을 한 사람 일처럼 합치지 말 것."
)


#: 연도별 상세 페이지의 단식 방향 기준 보조 줄 — 이 지면은 '[세운:]' 줄 대신 아래 두 줄에 운 역할이
#: 있다(docs/17 §39-1).
_SIMPLE_YEAR_PAGE_ROLE_HINT = (
    "이 페이지에서 이 해 운의 역할은 [이 해 세운] 줄의 운 품질 등급〈…〉과 [원국 구조 × 운에서 온 "
    "글자]의 세운 줄(용신·희신·기신·구신·한신 표기)에 있다 — 방향은 그 표기로만 정할 것."
)
#: 주목할 달 섹션에 세운×월운 단식 줄을 싣는 달 수 상한(docs/17 §39-1) — 섹션 도메인 후보의 달.
_SIMPLE_FOCUS_MONTHS_MAX = 6


def _simple_axis(spec: ReportSpec, domain: str | None) -> str | None:
    """단식 장면의 테마 영역 — 섹션 도메인이 우선, 없으면 리포트 주제(docs/17 §39-2).

    직업=일·재물=돈·연애/궁합=연애·건강=몸. 이사·학업·한해풀이는 None(십성의 기본 영역).
    """
    from saju_engines.simple_reading import THEME_AXIS

    return THEME_AXIS.get(domain or "") or THEME_AXIS.get(spec.topic or "")


def _simple_focus_months(data: _ReportData, domain: str | None) -> list[str]:
    """주목할 달 섹션이 다루는 달 라벨 — 섹션 도메인 후보(없으면 전역 후보)의 월 단위 기간."""
    cands = data.domain_candidates(domain) if domain else list(data.candidates)
    return sorted({c.period for c in cands if len(c.period) == 7})[:_SIMPLE_FOCUS_MONTHS_MAX]


def _is_pair_luck_section(sid: str) -> bool:
    """궁합 모드에서 상대 운 표가 붙는 섹션인가(RP-06·RP-07·RP-06-Y{연도})."""
    return sid in _PAIR_LUCK_SECTIONS or sid.startswith("RP-06-Y")


def _section_call_type(base: str, data: _ReportData, sid: str) -> str:
    """섹션 호출 유형 — 상대 운 표가 붙는 궁합 섹션만 입력 상한 두 배 유형(docs/09 §8)."""
    if data.partner_scored is not None and _is_pair_luck_section(sid):
        return "report_focus_section_pair"
    return base
# 세운 연도별 전체 흐름 표(예측 창 전 연도)를 부착하는 섹션 — '향후 N년 종합'·고점 연도 스캔.
# 테마 FOCUS 5년 종합 + generic FOCUS 기간 흐름 + 총운 고점 연도(F-14)(2026-06-23 보강).
_YEAR_SPECTRUM_SECTIONS = {"W-06", "J-05", "R-05", "RP-06", "RL-06", "C-03"}

# 조직 규모 적합(F-15 — docs/10 3-2, 2026-08-13 사용자 확정). 서술 전용 매핑: 점수·날짜·
# 간지·판정에 관여하지 않는다. 표의 SSOT는 docs/10 3-2 — 어휘가 커지면 사전(JSON) 승격.
# 직업 분야·적합 분야(2026-09-10 데굴님 제공 자료 — dictionaries/career_fields.json). 채팅의
# _CAREER_FIELD_DIRECTIVE 와 같은 규칙을 섹션 길이에 맞춘 것. 점수·판정 불변(서술 근거 전용).
_CAREER_FIELD_SECTIONS = frozenset({"F-15", "F-06c", "J-04", "J-07"})
# 대운 천간 오행 구간 블록(2026-12-28 직업 변동·AI 활용 강의 원고 대조) — 직업 테마의 '운에서 직업이
# 어떻게 움직이는가'(J-04)에는 늘, '향후 5년 흐름'(J-05)에는 예측 창에 경계가 닿을 때만 싣는다.
# 월간·시간 글자 관점 블록은 직업 분야 근거가 실리는 섹션(`_CAREER_FIELD_SECTIONS`)에 두 자리 모두에
# 글자가 있을 때만 싣는다(데굴님 결정 2). 원국 전용 섹션(F-06c)에는 대운 줄을 빼고 싣는다.
_STEM_PHASE_SECTIONS = frozenset({"J-04", "J-05"})
_STEM_PHASE_WINDOW_ONLY_SECTIONS = frozenset({"J-05"})
#: 구간 블록이 보는 예측 창 길이(해) — 테마 '향후 5년' 섹션과 같은 길이.
_STEM_PHASE_WINDOW_YEARS = 5
_NATAL_ONLY_FIELD_SECTIONS = frozenset({"F-06c"})
_CAREER_FIELD_REPORT_DIRECTIVE = (
    "[직업 분야 지침 — 서술 전용] 위 [직업 분야 근거]의 두드러진 십성·배합을 근거로 어울리는 "
    "직업군 2–3개를 이름으로 짚고, 각각 '어떤 기능과 방식으로 일하는가'(생산·표현·거래·관리·"
    "통제·탐구·전승)로 이유를 붙일 것. 원국 적성(어떤 일이 맞나)과 '제안·기회 통로'(현재 대운·"
    "세운 천간 십성 — 어떤 쪽에서 제안이 오기 쉬운가)를 구분해 쓰고, [조직 규모 적합]과 결합해 "
    "'어떤 직무를 어떤 규모의 조직에서'로 구체화할 것. 금지: '재성이 많으니 사업가'식 단정, 십성 "
    "유무로 적성 확정·부적합 단정, 'X격이면 Y직업' 고정, 근거에 없는 직업군 추가. 직업명은 여러 "
    "십성 기능이 겹치므로 일대일 고정을 피하고 조건(일간 감당력·용희신·배합)에 따른 강조점 차이를 "
    "짚을 것. 학파별 배속 차이가 있는 참고 해석임을 한 문장으로만 밝힐 것. [간지론 관점] 블록(직업 "
    "유형 축·궁위 우선·관성 위치·업종·사업 시기)이 있으면 '간지론에서는 …로 본다'는 학파 서술로 "
    "한 문단 덧붙일 것 — 직장형/상업형은 판정이 아니라 '결이 맞는 방식'이며 억부 용신 풀이와 "
    "합산·상쇄하지 말고 나란히 둘 것. 2단계 프로필의 실제 직업·고용형태가 있으면 그것이 사실이다."
)
_ORG_SCALE_DIRECTIVE = (
    "[조직 규모 적합 — 서술 전용 지침] 아래 매핑으로 본인 구조에 결이 맞는 조직 규모·문화"
    "(조직 구조·의사소통·매출 규모의 차이)를 짚을 것: ①정관·정인 중심(규범 수용·위계 적응·"
    "안정 지향)=대기업·공공(체계적 분업·공식 소통·프로세스) ②식상 발달+비겁 자립(자율·창의·"
    "수평 소통)=스타트업·소규모(빠른 의사결정·역할 유동·불확실성 내성) ③재성 실무+식신 지속"
    "(실리·성과 가시성·관계 밀착)=중견·중소(넓은 전결·대표와 직접 소통·성과 체감) ④편관·양인"
    "(경쟁 내성·압박 돌파)=경쟁 강도 높은 조직·영업 중심 ⑤인성 과다(숙고·전문성 축적)=연구·"
    "전문직형(규모 무관). 보조축: 신약+인성 의지면 체계 지원이 있는 큰 조직이 소모가 적고, "
    "신강+식상이면 자기 주도형 작은 조직이 결이 맞다. '어느 쪽이 맞다/틀리다'가 아니라 '결이 "
    "맞는/소모가 큰'으로 표현하고, 직업 정보가 입력돼 있으면 현 직장 규모를 감안해 서술할 것."
)
# 미혼 배우자상(F-17 — docs/10 3-3, 2026-08-13 사용자 확정: 재미요소로 외모 추측 허용).
# 실존 상대(궁합 RP-03)의 외모 추측 금지는 별개로 유지된다(이원 정책).
# 문장 SSOT 는 saju_engines.structural_context(채팅 상대 외모 턴과 공용, 2026-10-26).
_SPOUSE_IMAGE_DIRECTIVE = SPOUSE_IMAGE_DIRECTIVE
_SPOUSE_MARRIED_DIRECTIVE = SPOUSE_MARRIED_DIRECTIVE

# 십년 풀이 하위 페이지(F-14-D*) 서술 가이드 — docs/10 3-1(2026-08-13 사용자 제안
# '10년 단위 페이지 분리' 채택). 동적 sid라 _SECTION_GUIDES 대신 접두 판정으로 적용.
_DECADE_PAGE_GUIDE = (
    "이 페이지는 제목의 대운 10년만 다룬다(첫 대운 페이지는 출생~유년 포함). 이 대운의 "
    "천간·지지 십성이 만드는 환경을 배경으로 깔고, [이 대운의 주요 이벤트 후보 — 그래프 마커]의 "
    "해를 중심으로 아래 [십년 세운 흐름]의 각 해를 하나도 빠뜨리지 말고 1–3문장씩 짚되, 마커·"
    "★주목 해는 더 자세히. [지남] 대운이면 각 해를 '이런 흐름이 지나갔을 시기'로 회고하며 "
    "적중 확인을 유도(단정 금지), 현재 대운이면 지난 해는 회고·남은 해는 활성화 창, [예정] "
    "대운이면 사건명을 그대로 쓰되 '…할 수 있는 해'로(확정 어미만 금지). 다른 대운·다른 "
    "연도의 사건을 끌어오지 말고, 이미 앞 페이지에서 다룬 해를 같은 문장으로 반복하지 말 것. "
    "입력은 연 단위뿐이므로 달(월) 단위로 내려가지 말 것 — '몇 년 몇 월에'를 쓰지 않는다."
)

# 한해풀이 반기 페이지(Y-05-H1/H2) 서술 가이드 — 12개월을 한 섹션에서 다루기 어렵던
# 문제의 구조 해소(2026-08-13 데굴님 확정: 상·하반기 분리).
_HALF_YEAR_PAGE_GUIDE = (
    "이 페이지는 제목의 반기 6개 달만 다룬다. 아래 [월별 흐름]의 각 달을 하나도 빠뜨리지 "
    "말고 2–4문장씩 짚을 것 — ★주목 달은 더 자세히, 좋은 달과 주의할 달을 함께, 각 달 "
    "기운의 활용·대비 방향을 곁들일 것. 단 좋은/주의 라벨은 표의 등급·마커가 실제로 있는 "
    "달에만 붙인다(없는 축은 만들어 넣지 말 것). 한두 강신호를 여러 달에 반복하지 말고, "
    "다른 반기의 달은 다루지 말 것."
)
# 테마 집중 연도별 상세 페이지({종합섹션}-Y{연도}) 서술 가이드 — 특정 달·해만 반복되지
# 않도록 예측 창 전 연도에 상세 지면을 배정(2026-08-13 데굴님 확정).
_FOCUS_YEAR_PAGE_GUIDE = (
    "이 페이지는 제목의 한 해만 다룬다. [이 해 세운]을 배경으로 깔고, [월별 흐름]의 "
    "12개 달을 하나도 빠뜨리지 말고 1–2문장씩 짚을 것 — ★주목 달은 더 자세히. 특정 "
    "달을 결과와 묶어 확정하지 말고, 사건명은 그대로 둔 채 '면접·계약이 거론될 수 있는 달'처럼 "
    "가능성형으로 표현할 것. 다른 해의 "
    "사건을 끌어오거나 앞 페이지에서 이미 다룬 해를 같은 문장으로 반복하지 말 것."
)

# 12신살 방위 활용(docs/18, 2026-09-20 데굴님 결정) — 전용 섹션(총운 F-20b·한해 Y-11b)은 전체
# 방향판+목적 13종 표, 테마 리포트는 행동 전략 섹션에 주제 목적만 주입(목차 불변). generic FOCUS
# C-07은 topic(education→공부, health→숙면)으로 결정. 서술 전용 — 점수·판정·날짜 불변.
# 이 표가 리포트 섹션→목적의 **단일 원천**이다(사전 trigger_domains 는 채팅 능동 제안 전용).
_SINSAL_DIRECTION_FULL_SECTIONS = {"F-20b", "Y-11b"}
_SINSAL_DIRECTION_THEME_SECTIONS: dict[str, tuple[str, ...]] = {
    "W-08": ("sales",),
    "J-07": ("presentation", "leadership"),
    "R-07": ("dating", "beauty"),
    "RL-07": ("relocation", "travel"),
}
_SINSAL_DIRECTION_TOPIC_PURPOSES: dict[str, tuple[str, ...]] = {
    "education": ("study",), "health": ("sleep",),
}
# 삼재 흐름 부착 섹션 — 값=연도 범위 종류. today3=오늘~+2년, forecast=예측 창, year=대상 연도.
_SAMJAE_SECTIONS: dict[str, str] = {
    "F-11": "today3", "Y-04": "year",
    "W-06": "forecast", "J-05": "forecast", "R-05": "forecast", "RL-06": "forecast",
    "C-03": "forecast",
}

#: 관계 도메인이지만 연애 운의 결을 싣지 않는 섹션 — 자녀(출산 신호) 섹션(2026-10-27 재검토).
_NO_LOVE_NOTE_SECTIONS = frozenset({"F-17c"})
# 직장 강의 문구(휴직·겁재 천간·도식)를 전역 후보 클러스터 줄에 붙이는 일반(총운) 섹션 — 대운·세운·
# 연표·월별 흐름. 부모·가족(F-17b)·행동 전략(F-19/Y-10)·개운(F-20/Y-11)·방위(F-20b/Y-11b)·달력표
# (Y-12)처럼 도메인 미매핑이지만 총운이 아닌 섹션은 제외(2026-10-30 점검 — 관계 섹션 누출 교정).
_CAREER_LECTURE_GENERAL_SECTIONS = frozenset({
    "F-10", "F-11", "F-13", "Y-01", "Y-03", "Y-04", "Y-05",
})

# 도메인 섹션 → 생애 도메인 변곡 행(장기 연동) 매핑 — 모든 도메인 섹션이 근접 5년만
# 반복하던 결함 교정(2026-08-13). 값=(도메인, 사건 키 필터, 헤더 라벨).
_LIFETIME_DOMAIN_SECTIONS: dict[str, tuple[str, set[str] | None, str | None]] = {
    "F-15": ("career", None, None),
    "F-16": ("wealth", None, None),
    "F-17": ("relationship", None, None),
    "F-17c": ("relationship", {"childbirth"}, "자녀(출산 신호)"),
    "F-18": ("health", None, None),
    "F-18b": ("relocation", None, None),
}

# 대운 풀이 framing·교체기 신호 디렉티브는 채팅과 공용(structural_context) — 위에서 import.
# 평운/기신 대운 조언(2026-06-23, 강의 참고) — 안 맞는 구간은 포기가 아니라 유지·내실.
_OFF_PEAK_DAEWOON_ADVICE_DIRECTIVE = (
    "[안 맞는 대운 구간 조언] 대운이 용신에 맞지 않는(평운·기신) 구간이라면 '포기'가 아니라, "
    "새 확장보다 지금 하던 것을 지키며 내실을 다지고 다음 맞는 대운을 준비하는 전략으로 안내할 것."
)
# 운 블록에서 [대운표]만 받고 미래(+5년) 이벤트 후보 4블록(이벤트 후보·합작용·발현분기·내부근거)은
# 빼는 섹션(2026-06-27 데굴님 지적 — 데이터-목적 시간범위 불일치 교정). 2부 과거(F-07 출생~현재
# 대운별 테마 / F-08 과거 이벤트 복원 / F-09 과거 검증)는 미래 후보가 섞이면 안 되고, 메타 섹션
# (F-21 요약카드 / F-22 부록=간지달력·용어)도 원시 미래 클러스터가 부적절하다. 과거 데이터는 각
# 섹션의 M14(과거 검증) 모듈이, 시간 backbone은 [대운표](과거 포함)가 담당한다. docs/10 2부·5부.
# 2026-11-07 총운 개편: 인생 그래프(F-14)·인생 흐름 종합(F-14b)도 [대운표]만 — 세운 후보 블록은
# 총운 섹션에 싣지 않는다(세운은 대운별 페이지 연도 줄·그래프 마커 재료로만).
_DAEWOON_ONLY_SECTIONS = {"F-07", "F-08", "F-09", "F-14", "F-14b", "F-21", "F-22"}
# 간지 달력표(엔진 결정론적 표)를 본문 끝에 자동 첨부하고 terminology.json을 주입하는 섹션
# (docs/10 F-22 부록 / Y-12 간지 달력표). 표는 LLM이 만들지 않고(절대원칙 1) 분량 캡도 면제한다.
_GANJI_CALENDAR_SECTIONS = {"F-22", "Y-12"}
# 간지 한자→한글 음(병기용) — '庚寅'→'경인'. 표는 _sanitize_output을 거치지 않으므로 직접 병기한다.
_STEM_KO_BY_HANJA = {s.value: ko for s, ko in STEM_KO.items()}
_BRANCH_KO_BY_HANJA = {b.value: ko for b, ko in BRANCH_KO.items()}


def _ganji_ko(ganji: str) -> str:
    """간지 한자 2글자를 '한자(한글)'로 — 예 '庚寅'→'庚寅(경인)'. 매핑 실패 시 원문."""
    if len(ganji) != 2:
        return ganji
    ko = _STEM_KO_BY_HANJA.get(ganji[0], "") + _BRANCH_KO_BY_HANJA.get(ganji[1], "")
    return f"{ganji}({ko})" if len(ko) == 2 else ganji


def _year_title(text: str, year: int) -> str:
    """'올해…' 표기를 선택 연도로 바꾼다 — 예 '올해 한눈에'→'2027년 한눈에'.

    한해풀이(RPT_YEAR)는 올해가 아닌 해를 고를 수 있어 '올해'가 독자의 읽는 시점과 어긋난다
    (2026-10-08 데굴님 요청). 조사 호환: '올해가'→'{y}년이', '올해는'→'{y}년은',
    그 외 '올해'→'{y}년'.
    docs/10 §4-2 목차 규격 자체(항목·순서)는 불변이며 표기만 바꾼다.
    """
    ys = f"{year}년"
    return text.replace("올해가", f"{ys}이").replace("올해는", f"{ys}은").replace("올해", ys)


# '癸丑(계축) (계축)'처럼 LLM이 입력의 병기 뒤에 독음을 한 번 더 붙인 중복(2026-10-08 실측, Y-12).
_DUP_GANJI_KO_RE = re.compile(
    r"([甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥])\(([가-힣]{2})\)\s*\(\2\)"
)


_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?。])\s+")


def _first_sentences(text: str, n: int = 2) -> str:
    """본문 첫 n문장(마크다운 제목·불릿 기호 제거) — 대운별 페이지 요약 재료(2026-11-07)."""
    plain = " ".join(
        ln.lstrip("#-*> ").strip() for ln in text.splitlines() if ln.strip()
    )
    parts = [p for p in _SENTENCE_SPLIT_RE.split(plain) if p]
    return " ".join(parts[:n])[:400]


def _dedupe_ganji_ko(text: str) -> str:
    """간지 독음이 겹친 병기를 한 번으로 — '癸丑(계축) (계축)'→'癸丑(계축)'. 결정론적 후처리."""
    return _DUP_GANJI_KO_RE.sub(r"\1(\2)", text)


# 대운 framing 관점을 붙일 섹션(대운 개관·정밀·로드맵·한해 대운 맥락).
_DAEWOON_FRAMING_SECTIONS = {"F-07", "F-10", "F-13", "F-14b", "Y-03"}
# 교체기 체감 신호를 붙일 섹션(대운 흐름 개관 + 과거 검증 체크리스트).
_DAEWOON_TRANSITION_SIGNAL_SECTIONS = {"F-07", "F-09"}
# 안 맞는 대운 조언을 붙일 섹션(도메인·연·테마 행동 전략).
_OFF_PEAK_ADVICE_SECTIONS = {
    "F-19",
    "Y-10",
    "W-08",
    "J-07",
    "R-07",
    "RP-09",
    "RL-07",
    "C-07",
}
# 상담 사례 파생(P1·P2) — 활동 키워드·개운 행동 블록을 붙일 행동 전략 섹션. 감수 전 초안이라
# 직업 테마 J-07만 배선하고, 감수 통과 후 타 테마 확장을 검토한다(2026-07-03 데굴님 확정).
_ACTIVITY_REMEDY_SECTIONS = {"J-07"}
# 탈규범 안심 디렉티브를 붙일 관계 행동 전략 섹션(결혼 필수 강요 차단 — 사례 §5 P0-3).
_NON_NORMATIVE_SECTIONS = {"R-07", "RP-09"}
# 시기 단정 금지 디렉티브를 붙일 주목할 달 섹션 — 우선 직업 테마 J-06만(사례 §6 모방 금지,
# 감수·실측 후 타 테마 '주목할 달' 확장 검토).
_DATE_CERTAINTY_SECTIONS = {"J-06"}
#: 진입 시기 두 칸·진입 통로·개인 이력 반복 지시를 붙이는 직업 섹션(2026-10-22) — 주목할 달·
#: 행동 전략.
_ENTRY_WINDOW_SECTIONS = frozenset({"J-06", "J-07"})
#: 입사 뒤 재직 기간 가능성 줄의 대상 사건 키(입사·이직 — 채팅 `_ENTRY_CHANNEL_KEYS` 와 같다).
_ENTRY_EVENT_KEYS = frozenset({"job_gain", "career_change"})


@lru_cache(maxsize=1)
def _activity_keyword_map() -> dict:
    """activity_keyword_map.json 로드(프로세스 캐시) — reviewed:false 초안, 서술 재료 전용."""
    return json.loads(
        (_DICTS / "interpretations" / "activity_keyword_map.json").read_text(encoding="utf-8")
    )


def _remedy_action_map() -> dict:
    """remedy_action_map.json 로드 — 공용 캐시 로더(structural_context)에 위임."""
    return load_remedy_action_map(_DICTS)


# 원국 횡재 그릇 블록을 부착하는 재물 섹션(Phase 1 — 횡재 잠재구조 표면화).
_WEALTH_CAPACITY_SECTIONS = {"W-04", "W-05", "Y-07", "F-16", "F-06c"}
# 결혼·자산 자원 구조 블록을 부착하는 관계·재물구조 섹션(중립 구조 신호 — 신규 키 없음).
# 직업 테마(J-*)에는 부적합이라 미부착(개별 intent는 주제 적합 섹션만 — 선택적).
_MARRIAGE_RESOURCE_SECTIONS = {
    "R-03",
    "R-05",
    "RP-03",
    "RP-04",
    "F-17",
    "F-06b",  # 총운 개편(2026-11-07) — 원국 전용 관계·연애 성향
    "Y-08",
    "W-03",
}
# 건강 취약 구조 블록을 부착하는 건강 섹션(Y-09·F-18은 건강 전용, C-02·C-06은 health 주제만).
_HEALTH_VULN_SECTIONS = {"Y-09", "F-18"}
_HEALTH_TOPIC_SECTIONS = {"C-02", "C-06"}
#: 학업 주제 집중 리포트에서 합격 기류 읽는 법을 싣는 섹션 — 요약·연도 흐름·월 타임라인.
_EXAM_CURRENT_RULE_SECTIONS = {"C-01", "C-03", "C-04"}
# 부/귀 지향 블록을 부착하는 명식 구조·직업 섹션.
_WEALTH_STATUS_SECTIONS = {"F-04", "J-02", "J-03", "W-02", "F-06c"}
# (블록 한글화 매핑은 structural_context 단일 소스로 이관됨 — 누출 방지 포맷 일원화.)


class _ReportData:
    """보고서 1건의 공유 데이터 — 섹션마다 재계산하지 않는다(사전계산 우선)."""

    def __init__(
        self,
        birth: BirthInput,
        spec: ReportSpec,
        today: date,
        *,
        owner_id: str | None = None,
        subject_id: str | None = None,
        partner_birth: BirthInput | None = None,
    ) -> None:
        self.today = today  # 시제 앵커(프롬프트 주입) — 모델이 과거/현재/미래를 추론하지 않도록.
        self._spec = spec  # 연도 스펙트럼 창 계산용(예측 연도 폭).
        chart_birth = birth.model_copy(update={"reference_date": today})
        self._chart_birth = chart_birth  # 월운 10년 온디맨드 생성용(간지 달력표)
        # `calculate` 는 캐시된 객체를 돌려준다 — 아래에서 월운 목록을 바꾸므로 복사본에 싣는다
        # (2027-01-01 교정: 종전에는 캐시된 결과의 월운이 예측 창 전체로 늘어나, 같은 명식의 이후
        # 채팅 입력에 그 해의 달 후보가 섞였다).
        self.result: ManseV2Result = calculate(chart_birth).model_copy(deep=True)
        # 월운 다년 주입 — calculate()는 기준일 근방 12개월만 채운다. 예측 창(현재~+5년)의 각 해
        # 월운을 생성해 월 단위 후보·12개월 전체 표가 다년에 걸쳐 나오도록 한다(종전: 1년치만 존재해
        # '특정 달 반복'·다년 디테일 부재 — 2026-06-23 사용자 지적). 빈 결과는 무시(graceful).
        lc = self.result.luck_cycles
        if lc is not None:
            months: list = []
            for y in _forecast_years(spec, today):
                try:
                    months += luck_months(chart_birth, y)
                except (ValueError, RuntimeError):
                    continue
            if months:
                seen: set[str] = set()
                deduped = []
                for p in months:
                    if p.label not in seen:
                        seen.add(p.label)
                        deduped.append(p)
                lc.monthly_luck = deduped
        # 공통 팩토리 — 채팅과 동일 모드로 생성된다(event_engine_config).
        self.scorer = build_event_engine_v2(_DICTS)
        #: 시점 배경 맵(대표 선정 이후 서사 전용). score() 직후 소비해 채운다.
        self.daewoon_backgrounds: dict[str, DaewoonHwaBackground] = {}
        #: 요청 로컬 배경 중복 방지 — (시점, 방향). `_ReportData` 가 리포트 1건(=테마
        #: 1개)당 하나이므로 이 집합이 곧 '테마 identity + 시점 + 방향' 키다.
        self._bg_described: set[tuple[str, str]] = set()
        #: 배경 블록이 실제로 들어간 섹션 — 감사 안전 문장 분기에 쓴다.
        self.bg_injected_sections: set[str] = set()
        # 개인화(저장된 subject 한정): 현실 신호 시그니처 + 활성 코호트 → LEI 정렬축.
        # 미설정·실패 시 무개인화 폴백(규칙11).
        sig, cohort = fetch_personal_inputs(owner_id, subject_id, self.result)
        # 사용자 확정 용신 — 있으면 용희기구한 5역할을 그 용신으로 재도출해 fav_override로 점수에
        # 반영(엔진 최초 도출값=확정 전 후보는 yongsin_analysis.final로 비파괴 보존, 되돌림 기준).
        fav_override, self._confirmed_yongsin = fetch_confirmed_yongsin_override(
            owner_id,
            subject_id,
        )
        #: 확정 용신의 {오행: 역할} — 말맛 사전 '지금 운의 역할' 줄도 이 표를 쓴다(2026-12-03).
        self.fav_override: dict[str, str] | None = fav_override
        # 직업/관계 상태 분기(공직자 등)·특수직군 충형 길화(자료 9-6) — 채팅과 동일 신호를
        # 테마사주(리포트)에도 반영. 프로필 미설정·무DB면 None(게이트 미적용 — 규칙11).
        _form, occ_status, rel_status, occ_category = profile_event_signals(subject_id)
        #: 혼인 상태(프로필, 미입력 None) — 관계 섹션의 부부 운 결 줄은 기혼일 때만 싣는다.
        self.relationship_status: str | None = rel_status
        #: 직업 상태(프로필 미설정이면 None) — 토픽 요약 줄의 사건명 전환에 쓴다(2026-11-19).
        self.occupation_status: str | None = occ_status
        # 사용자가 지정한 '상대와의 관계'(RP 풀이 방향 — 2026-07-03). 테마 14종이 아니라 등록
        # 관계 키(mother·husband …)가 오면 테마 어휘로 번역한다(2026-10-15 — 종전엔 번역이 없어
        # '어머니' 등록에 연애 궁합 톤이 나왔다). 미지정·번역 불가 None(중립 톤).
        self.partner_relation_type: str | None = normalize_relation_type(
            next(
                (
                    s.relation_type
                    for s in spec.subjects
                    if s.kind != SubjectKind.SELF and s.relation_type
                ),
                None,
            )
        )
        #: 비연애 관계(부모·자식·가족·친구·직장) 궁합 — 채팅과 같은 가드(결혼 자원·배우자성 블록
        #: 생략, 결혼·인연 신호 후보 제외). 연애·배우자·미지정이면 False → 종전 출력 그대로.
        self.non_romantic_pair: bool = is_non_romantic_relation(self.partner_relation_type)
        scored = self.scorer.score_legacy_personalized(
            self.result,
            levels=_SCORE_LEVELS,
            fav_override=fav_override,
            signature=sig,
            cohort=cohort,
            occupation_status=occ_status,
            relationship_status=rel_status,
            occupation_category=occ_category,
            today=today,
        )
        if self.non_romantic_pair:
            # 채팅 pairwise(_event_filter_context="non_romantic_relation")와 같은 오버레이 —
            # marriage_signal·new_relationship·childbirth 를 후보·연도 표·월 표 모집단에서 뺀다.
            # 한 번만 걸러 하위 블록(domain_candidates·spectrum·month_slice)이 같은 모집단을 쓴다.
            scored = _get_intent_filter().filter(scored, "relationship", "non_romantic_relation")
        # 요청 로컬 위험 스냅샷(감수 62차 P0③) — 이 보고서 대상의 채점
        # 직후 즉시 확보. 싱글턴 scorer.risk_shadow는 동시 요청으로 덮일 수
        # 있어 위험 섹션에서 읽지 않는다. 보고서 단위 1회 계산(P0⑤)의 원천.
        self.risk_shadow: tuple = self.scorer.take_risk_shadow()
        # 관계 벡터 shadow projection(슬라이스 2 beta 노출용) — 채점 직후 확보.
        # 플래그 off면 소비하지 않으므로 출력 무변경.
        self.rel_projections: tuple = self.scorer.take_relationship_shadow()
        # 시점 배경 — 채점 직후 소비한다(take-and-reset). 랭킹·선정 경로는 이 값을
        # 보지 않는다. 대표 선정이 끝난 뒤 섹션 evidence 에서만 조회한다.
        self.daewoon_backgrounds = dict(self.scorer.take_daewoon_hwa_backgrounds())
        # 보고서 내 이미 상세 노출된 canonical episodeKey(중복 억제 원장).
        self.risk_exposed_keys: set[str] = set()
        in_period = [
            c for c in scored if spec.period.start[:4] <= c.period[:4] <= spec.period.end[:4]
        ]
        # LEI 정렬축(현실적합>과거유사>점수) — 개인 시그니처 미배선 시 -c.score와 동치.
        pool = sorted(in_period or scored, key=_CANDIDATE_RANK_KEY)
        # 예측 테마(향후 N년: 직업·재물·관계)는 과거 고점이 아니라 '오늘 이후'를 앵커링한다.
        # 생애 전체에서 과거 고점(예: 2022·2025)이 top을 점유해 '향후 5년'이 지난 시점에
        # 머무는 결함 차단 — 오늘이 속한 달 이후 ~ +5년 창으로 한정(2026-06-14 실로그 결함).
        if spec.product_code == "RPT_FOCUS" and spec.topic in _FORECAST_TOPICS:
            # 절기 기준 당월 — 양력 today.month는 절기 경계 직전 한 달 앞서 과거 신호를
            # '향후'에 끌어들일 수 있다. 월운 라벨이 생성된 차트 타임존으로 정합.
            tc = self.result.time_correction
            tz = tc.timezone if tc else "Asia/Seoul"
            cur = luck_month_label(today, get_table(), tz)
            forward = [
                c
                for c in pool
                if _period_end_month(c.period) >= cur and int(c.period[:4]) <= today.year + 5
            ]
            pool = forward or pool
        # 주제 스코핑(FOCUS): 해당 도메인 신호를 가진 후보만 남겨 직장운·금전운 본문을
        # 차별화한다. 도메인 후보가 없으면 빈 리포트 방지를 위해 전체를 유지한다.
        if spec.product_code == "RPT_FOCUS" and spec.topic in _TOPIC_DOMAINS:
            domain_pool = [c for c in pool if _EVENT_DOMAIN.get(str(c.event_key)) == spec.topic]
            pool = domain_pool or pool
        # 시점 슬롯 계상 교정(2026-07-30 데굴님 지적) — 사건 행을 top-8 로 먼저 자르면
        # 같은 달의 사건들이 슬롯을 독점해 '몇 개 달만 돌려쓰는' 결과가 된다(실측:
        # career top-8 의 고유 시점이 4개, 2027-02 가 5슬롯 점유). 그래서 **절단 전에**
        # 전체 풀을 시점으로 그룹화하고, 그룹 대표를 기존 순위 그대로 뽑은 뒤 고유 시점
        # 기준으로 top-K 를 고른다. 그룹의 나머지 사건은 버리지 않고 보조 근거로 남긴다.
        # 결실 뉘앙스·상담 결론 산출용 용희기구한 맵(채팅과 동일 원천).
        self.fav_map: dict[str, str] = favorability_map(self.result)
        # 기간 라벨 → 간지(뉘앙스 판정·상담 결론용 캐시).
        self._ganji_by_label: dict[str, str] = {}
        _lc0 = self.result.luck_cycles
        if _lc0 is not None:
            for _p in (*_lc0.yearly_luck, *_lc0.monthly_luck):
                self._ganji_by_label[_p.label] = _p.ganji
        # 전역 후보의 쪽별 배분(2027-01-01 후속 2) — 개관·행동 전략 섹션(총운 F-19·F-20·F-20b,
        # 한해풀이 Y-01·Y-03·Y-04·Y-10~Y-12, named view 가 없는 테마)이 받는 8시점도 유리·불리·
        # 섞임으로 먼저 나눠 구성 비율대로 채운다. 종전에는 순위 상위 8시점이라 유리한 달이 40개인
        # 6년 창에서 8시점이 모두 불리한 달인 명식이 있었다(쪽 판정이 위 두 맵을 읽으므로 그 뒤에
        # 둔다). `SAJU_ASKED_SIDE_ENABLED=false` 면 종전 규칙이다.
        if period_v2_config.ASKED_SIDE_ENABLED:
            self.candidates, self.period_groups = _representatives_by_side(
                pool, _TOP_CANDIDATES, self.side_of,
            )
        else:
            self.candidates, self.period_groups = _period_representatives(
                pool, _TOP_CANDIDATES, _CANDIDATE_RANK_KEY
            )
        #: 개관 섹션(전역 후보)에서 시점 대표와 함께 싣는 다른 영역의 사건(2026-11-19).
        self.overview_companions: dict[str, list[EventCandidate]] = _domain_companions(
            self.candidates, self.period_groups
        )
        # 부록 점수표용 전체 풀(P3, 2026-07-22) — 표 선별은 점수순 절단이 아니라 계층
        # 선별(중복 제거·방향별 대표)을 거친다. 본문 후보(self.candidates)는 불변.
        self.candidate_pool: list[EventCandidate] = pool
        self.scored = scored  # 전체 점수화(필터 전) — 발현 분기·섹션별 도메인 후보 산출용.
        # 생애 변곡점 연표(F-14, docs/10 3-1 — 2026-08-13 생애 개편): 출생~90세 창의
        # 연 단위 재채점. 세운 간지·운품질은 대운표 sewoon(이미 계산된 전 생애치)을
        # 재사용하고 첫 대운 이전 유년만 온디맨드 보충한다(절대원칙 9 — 채팅 lifetime
        # scan과 같은 공용 엔진 경로). RPT_FULL 전용 — 다른 상품은 빈 값(출력 불변).
        self.lifetime_window: tuple[int, int] | None = None
        self.lifetime_pool: list[EventCandidate] = []
        #: 선별된 (연도, 그 해 최고 후보) — F-14 표·도메인 섹션 생애 연동의 원천.
        self.lifetime_rows: list[tuple[int, EventCandidate]] = []
        self._lifetime_year_ganji: dict[int, str] = {}
        #: 전 생애 세운이 병합된 결과(십년 풀이 페이지의 세운 스펙트럼 원천).
        self._lifetime_result: ManseV2Result | None = None
        #: 대운별 상세 페이지(sid → (시작년, 끝년, 간지, 시작나이)) — plan 확장이 채움.
        self.decade_windows: dict[str, tuple[int, int, str, int]] = {}
        #: 대운별 상세 페이지(sid → 대운 index) — 그래프 마커를 그 대운으로 좁힐 때(2026-11-07).
        self.decade_index: dict[str, int] = {}
        #: 생성된 섹션 본문(sid → text) — 인생 흐름 종합(F-14b)이 대운 페이지 산출을 받는 통로.
        self.section_texts: dict[str, str] = {}
        #: 인생 그래프(총운 개편 2026-11-07) — 대운 곡선·세운 선·마커 5종. RPT_FULL 전용.
        self.life_graph: LifeGraph | None = None
        #: 분할 월별 페이지(sid → (달 라벨 집합, 구간 라벨)) — 한해 상·하반기/테마 연도별
        #: 상세(2026-08-13 확정). plan 확장이 채움.
        self.month_page_windows: dict[str, tuple[set[str], str]] = {}
        #: 테마 연도별 상세 페이지(sid → 대상 연도) — 그 해 세운 스펙트럼 행 부착용.
        self.year_page_years: dict[str, int] = {}
        if (
            spec.product_code == "RPT_FULL"
            and self.result.luck_cycles is not None
            and self.result.luck_cycles.daewoon_table
            and spec.period.start[:4].isdigit()
            and spec.period.end[:4].isdigit()
        ):
            _lt_lo, _lt_hi = int(spec.period.start[:4]), int(spec.period.end[:4])
            _from_dw, _missing = lifetime_pillars(self.result, _lt_lo, _lt_hi)
            _extra_lt = luck_years(chart_birth, _missing) if _missing else []
            _lt_result = merge_yearly_luck(self.result, [*_from_dw, *_extra_lt])
            _lt_scored = self.scorer.score_legacy_personalized(
                _lt_result,
                levels={GanjiLevel.YEAR},
                fav_override=fav_override,
                signature=sig,
                cohort=cohort,
                occupation_status=occ_status,
                relationship_status=rel_status,
                occupation_category=occ_category,
                today=today,
            )
            self.lifetime_window = (_lt_lo, _lt_hi)
            self.lifetime_pool = [
                c
                for c in _lt_scored
                if len(c.period) == 4
                and c.period.isdigit()
                and _lt_lo <= int(c.period) <= _lt_hi
            ]
            _lt_years = select_lifetime_years(
                self.lifetime_pool,
                _lt_lo,
                _lt_hi,
                max_rows=REPORT_TABLE_MAX_YEARS,
                per_cluster_cap=PER_CLUSTER_CAP,
            )
            _best_by_year: dict[int, EventCandidate] = {}
            for c in self.lifetime_pool:
                _y = int(c.period)
                if _y not in _best_by_year or c.score > _best_by_year[_y].score:
                    _best_by_year[_y] = c
            self.lifetime_rows = [(y, _best_by_year[y]) for y in _lt_years if y in _best_by_year]
            assert _lt_result.luck_cycles is not None
            self._lifetime_result = _lt_result
            self._lifetime_year_ganji = {
                int(p.label): p.ganji
                for p in _lt_result.luck_cycles.yearly_luck
                if p.label.isdigit()
            }
            # 전 생애 위험 shadow(건강·금전 family) — 그래프 위기 마커의 우선순위 보조(마커 생성
            # 아님, 2026-11-07 결정 3). 적격 후보만, 연도 → 도메인 집합.
            _lt_risk_years: dict[int, set[str]] = {}
            for _rk in self.scorer.take_risk_shadow():
                _pk = str(getattr(_rk, "period_key", ""))[:4]
                if _pk.isdigit() and getattr(_rk, "eligibility_status", None) is not None and (
                    str(getattr(_rk.eligibility_status, "value", _rk.eligibility_status))
                    == "eligible"
                ):
                    _lt_risk_years.setdefault(int(_pk), set()).add(str(_rk.domain.value))
            # 첫 대운 전 유년 = 월주를 운처럼(통설, 2026-11-08 데굴님 "0~5세는 대운도 없는데 최대로
            # 그려진다").
            _pre = (
                month_pillar_as_luck(
                    self.result.pillars, *_luck_role_sets(self.result.yongsin_analysis),
                )
                if self.result.pillars is not None and self.result.yongsin_analysis is not None
                else None
            )
            self.life_graph = build_life_graph(
                self.result, _lt_result, self.lifetime_pool, _lt_lo, _lt_hi,
                risk_years=_lt_risk_years, today_year=self.today.year,
                gender=str((self.result.input_summary or {}).get("gender") or ""),
                pre_daewoon=_pre,
            )
        # 기간 연도 경계(섹션별 도메인 후보 스코핑용) — 후보 필터와 동일 기준.
        self._yr_lo = spec.period.start[:4]
        self._yr_hi = spec.period.end[:4]
        # 섹션 도메인 후보의 시점 그룹(보조 근거 보존용) — domain_candidates 가 채운다.
        self._domain_period_groups: dict[str, dict[str, list[EventCandidate]]] = {}
        # CDS 리포트 배선(2026-08-21) — 도메인별 기간 내 상대 순위(rank, 동점, 모집단).
        # domain_candidates가 pool 산출 시 채운다. 절대 강도와 분리된 표기 전용.
        self._domain_rank: dict[str, dict[str, tuple[int, bool, int]]] = {}
        # 도메인별 기간 대표 전체(순위순) — 기간 구성·추천 시기 줄의 모집단(2027-01-01).
        self._domain_pool: dict[str, list[EventCandidate]] = {}
        # 테마 증거 번들 — 실행당 1회. 테마 FOCUS 가 아니면 None(기존 경로 유지).
        self.evidence_bundle: ThemeEvidenceBundle | None = (
            build_theme_evidence_bundle(pool, spec.topic, self.side_of)
            if spec.product_code == "RPT_FOCUS"
            and spec.topic in _THEME_SECTION_VIEWS
            else None
        )
        self.summary = build_birth_summary(self.result)
        self.detected_patterns = detect_structure_patterns(self.result)  # 구조 패턴(섹션별 선별)
        # 능동 제안(docs/15) — 재물·직업 도메인 섹션에 도메인 우선 top-2 주입.
        self.direction_suggestions = detect_direction_suggestions(self.result)
        # 12신살 방위 프로필(docs/18) — 연지 고정, 섹션마다 재계산하지 않는다(서술 전용).
        self.sinsal_direction_profile = profile_from_result(self.result)
        self._samjae_lines_cache: dict[str, list[str]] = {}
        self.wealth_capacity = analyze_wealth_capacity(self.result)  # 원국 횡재 그릇(운 분리)
        # 재물 준비기(P3) — 발현 후보년·선행 준비년 서술 전용 맥락(W-06/W-08 주입, inert).
        self.preparation_context = build_preparation_context(
            self.result.luck_cycles.yearly_luck if self.result.luck_cycles else [],
            today.year,
        )
        # 대운 발현 진행 모드(2026-07-21) — 하드 전/후반 분할 대체(서술 전용, 점수·판정 불변).
        self.daewoon_progression = (
            resolve_all_daewoon_progressions(
                self.result.luck_cycles.daewoon_table, self.result.pillars
            )
            if self.result.luck_cycles is not None and self.result.pillars is not None
            else []
        )
        # 결혼·자산 자원(성별 인지) — 용희신을 넘겨 '배우자성=용신(배우자 덕)'까지 판정(G).
        self.marriage_resource = analyze_marriage_resource(
            self.result,
            self.summary.useful_gods,
            age=age_from_result(self.result, today),  # 연애 유형 3단계 월지/일지 분기(2026-10-25)
        )
        self.health_vulnerability = analyze_health_vulnerability(
            self.result,
            favorability_map(self.result),
        )  # 원국 건강 취약 구조(운 미반영 — 의료 진단·수명 예측 아님)
        self.wealth_status_lean = analyze_wealth_status_lean(self.result)  # 부/귀 지향(원국 구조)
        self.prefix_lines = serialize_chart_prefix(
            self.summary,
            build_chart_interpretation(self.result),
        )
        # 출생시간 미상(2026-10-06) — 전 섹션 공통 해석 제한 지시문(시간이 있으면 None).
        self.hour_unknown = self.result.pillars is not None and self.result.pillars.hour is None
        _hour_directive = hour_unknown_directive(self.result)
        if _hour_directive:
            self.prefix_lines.append(_hour_directive)
            # 경계 당일 변형 완전 분기(2026-10-06) — 표시 변형 외 변형마다 보고서 기간 안의 시기
            # 후보를 따로 채점해 전 섹션 공통 prefix 에 싣는다(변형 하나면 빈 목록).
            self.prefix_lines.extend(variant_branching.variant_candidate_blocks(
                self.result, chart_birth, scorer=self.scorer, base_candidates=self.candidates,
                period_start=spec.period.start, period_end=spec.period.end,
                fav_override=fav_override, occupation_status=occ_status,
                relationship_status=rel_status, today=today,
            ))
        # 공망 해석 규칙(전 섹션 공통) — 원국 공망은 배경값·운 자극 시만 발동(미발동 시 언급 금지).
        # 불확실성 번역 규칙(전 섹션 공통, 2026-07-22) — '가능성이 열리는 달' 류 추상 문구
        # 단독 금지, 구체 사건·미확정 결과·실제 변수·행동으로 번역(chat과 공용 상수).
        self.prefix_lines = [
            *self.prefix_lines,
            GONGMANG_ACTIVATION_DIRECTIVE,
            UNCERTAINTY_TRANSLATION_DIRECTIVE,
            # P4(2026-07-22) — 근거 밖 사건 창작·저신뢰 정밀 단정·억지 긍정 보완 금지.
            EVIDENCE_FIDELITY_DIRECTIVE,
            # 질문 무관 성격 칭찬 서두 금지(2026-07-22 — 바넘 문장 억제).
            BARNUM_SUPPRESSION_DIRECTIVE,
            # 명확한 답 계약(2026-08-10 테스터 피드백 — chat과 공용): 섹션 첫 문단 판정
            # 선언, 유보 표현 총량 제한(조건문 번역), 판정 용어 결과어 번역, 중요도 순 서술.
            ANSWER_CLARITY_DIRECTIVE,
            # 표현 결(2026-09-10 daily §23 이식, chat 공용) — 기간 클러스터의 '운 결' 줄을
            # 문체 힌트로만 쓰게 한다(점수·판정 불변).
            TONE_LAYER_DIRECTIVE,
        ]
        # 사건 서술 계약(2026-09-18 전문가 참고 기준 B2, chat 공용) — 플래그 OFF면 byte 불변.
        if period_v2_config.EVENT_LEXICON_ENABLED:
            self.prefix_lines.append(event_narration_directive())
        # 확정 용신 적용 안내를 원국 prefix 뒤에 부착(전 섹션 공통) — 확정 5역할을 길흉 기준으로,
        # 엔진 최초 도출(확정 전 후보)은 기본값으로 병기. 확정=도출 일치 시 빈 문자열(미부착).
        if self._confirmed_yongsin is not None:
            note = confirmed_yongsin_note(self.result, self._confirmed_yongsin)
            if note:
                self.prefix_lines = [*self.prefix_lines, note]
        # 캘리브레이션 표현 조정 힌트(CAL-P0 trait 반박 + CAL-P1 pair 매트릭스, 전 섹션 공통)
        # — 저장된 검증 응답 기반 서술 조정 전용(판정·점수 불변, 처방 금지 조항 내장).
        _calib_hints = fetch_calibration_expression_hints(subject_id)
        if _calib_hints:
            self.prefix_lines = [*self.prefix_lines, *_calib_hints]
        self.evidence_paths = self._evidence_paths_for(self.candidates)
        self.allowed_ganji = self._collect_ganji()
        self.allowed_years = self._collect_years(spec)
        # 섹션별 도메인 후보·12개월 표가 surface하는 점수를 모두 허용(검사3 — 미제공 점수 차단은
        # '엔진이 산출하지 않은' 점수만 막으면 됨). 전 scored 점수는 모두 실제 엔진 산출값이다.
        self.allowed_scores = sorted({c.score for c in scored})
        # 생애 연표(F-14)·대운 페이지(F-14-D*)가 surface하는 세운 간지·점수·연도도 허용 목록에
        # 합류(검사 2·3). 연도까지 합류하는 이유(2026-11-07 실답): 첫 대운 페이지는 출생~유년
        # (첫 대운 시작 전 해)을 세운 표에 싣는데 허용 연도가 대운표 범위부터라 1981~1984년이
        # "입력에 없는 연도"로 2회 실패 → on_hold(F-14b·F-21 연쇄 미생성).
        if self.lifetime_pool:
            self.allowed_ganji = sorted(
                set(self.allowed_ganji) | set(self._lifetime_year_ganji.values())
            )
            self.allowed_scores = sorted(
                set(self.allowed_scores) | {c.score for c in self.lifetime_pool}
            )
            self.allowed_years = sorted(set(self.allowed_years) | set(self._lifetime_year_ganji))
        # 직전 생성 섹션들의 첫 문장(최근 _MAX_RECENT_OPENINGS개) — 섹션은 순차 생성되므로
        # 다음 섹션 프롬프트에 '서두 반복 금지' 재료로 주입한다(2026-07-06 테스터 지적:
        # 매 페이지가 비슷한 '나' 공통 묘사로 시작). 서술 전용 — 점수·판정 불변.
        self.recent_openings: list[str] = []

        # Topic Builder(M01~M15) extras — 섹션 module_calls 실행용(옵션1 배선, 지연 빌드).
        self.owner_id = owner_id
        self.subject_id = subject_id
        self.extended_profile = _load_extended_profile(subject_id)  # 물상(사실 맥락) 주입용
        self.birth = chart_birth  # M14 과거검증 extras
        self._composites: list | None = None
        _tg = getattr(self.result.force_analysis, "ten_gods", None)
        self.natal_ten_god_dist: dict[str, float] = (
            dict(_tg.distribution) if _tg and _tg.distribution else {}
        )

        # 관계운 상대(궁합) 모드 — 상대 명식 + 원국A↔원국B 궁합 신호(엔진 계산).
        self.partner_summary = None
        self.partner_result: ManseV2Result | None = None
        self.partner_prefix_lines: list[str] = []
        self.compatibility = None
        #: 상대 운 점수화 결과(궁합 모드 전용, 2026-10-15) — None 이면 상대 운 표 미부착.
        self.partner_scored: list[EventCandidate] | None = None
        self.self_label: str = spec.subjects[0].label if spec.subjects else "본인"
        self.partner_label: str = "상대"
        if partner_birth is not None:
            partner_chart = partner_birth.model_copy(update={"reference_date": today})
            # 본인 결과와 같은 이유로 복사본을 쓴다(아래에서 상대 월운 목록을 바꾼다).
            partner_result = calculate(partner_chart).model_copy(deep=True)
            self.partner_result = partner_result
            self.partner_summary = build_birth_summary(partner_result)
            self.partner_prefix_lines = serialize_chart_prefix(
                self.partner_summary,
                build_chart_interpretation(partner_result),
            )
            self_label = spec.subjects[0].label if spec.subjects else "본인"
            partner_label = next(
                (s.label for s in spec.subjects if s.kind != SubjectKind.SELF),
                "상대",
            )
            self.compatibility = analyze_compatibility(
                self.result,
                partner_result,
                self.summary.useful_gods,
                self.partner_summary.useful_gods,
                self_label=self_label,
                partner_label=partner_label,
            )
            self.self_label = self_label
            self.partner_label = partner_label
            # 상대 운 점수화(2026-10-15 데굴님 승인 ③) — 종전엔 상대는 원국만 계산해 RP-06·RP-07·
            # 연도별 페이지가 본인 운만 담았고(상대 서술 불가), 궁합 엔진도 원국 전용이다.
            # 예측 창 월운을 상대 명식에도 주입하고 같은 엔진으로 한 번 점수화한다(개인화·프로필
            # 보정 없음 — 상대 프로필은 없다). 비연애 관계면 본인과 같은 오버레이로 거른다.
            _plc = partner_result.luck_cycles
            if _plc is not None:
                _pmonths: list = []
                for _py in _forecast_years(spec, today):
                    try:
                        _pmonths += luck_months(partner_chart, _py)
                    except (ValueError, RuntimeError):
                        continue
                if _pmonths:
                    _pseen: set[str] = set()
                    _pdeduped = []
                    for _pp in _pmonths:
                        if _pp.label not in _pseen:
                            _pseen.add(_pp.label)
                            _pdeduped.append(_pp)
                    _plc.monthly_luck = _pdeduped
            _pscored = self.scorer.score_legacy_personalized(partner_result, levels=_SCORE_LEVELS)
            if self.non_romantic_pair:
                _pscored = _get_intent_filter().filter(
                    _pscored, "relationship", "non_romantic_relation"
                )
            self.partner_scored = _pscored
            # take-and-reset 상태 배출 — 상대 채점분이 본인 섹션 evidence 에 섞이지 않게.
            self.scorer.take_daewoon_hwa_backgrounds()
            self.scorer.take_risk_shadow()
            self.scorer.take_relationship_shadow()

    def record_opening(self, text: str) -> None:
        """생성된 섹션의 첫 문장을 기록 — 다음 섹션의 '서두 반복 금지' 프롬프트 재료.

        섹션은 순차 생성되므로, 여기 쌓인 최근 문장들이 곧 '직전 페이지들의 서두'다.
        최근 _MAX_RECENT_OPENINGS개만 유지한다(프롬프트 비대 방지).
        """
        first = first_sentence(text)
        if first:
            self.recent_openings.append(first)
            del self.recent_openings[:-_MAX_RECENT_OPENINGS]

    def partner_natal_block(self) -> list[str]:
        """상대 명식 구조 블록(RP-03 — 상대는 어떤 사람인가)."""
        if not self.partner_prefix_lines:
            return ["[상대 명식 없음 — 상대 출생정보가 등록되지 않았습니다.]"]
        return ["[상대 명식 — 엔진 확정값]", *self.partner_prefix_lines[1:]]

    def compatibility_block(self) -> list[str]:
        """궁합 신호 블록(RP-04·RP-05·RP-08 — 엔진 계산 사실)."""
        if self.compatibility is None:
            return ["[궁합 신호 없음 — 상대 명식이 없어 비교할 수 없습니다.]"]
        lines = compatibility_lines(self.compatibility)
        # 두 사람 교차 작용표(2026-12-22) — 채팅 궁합 블록과 같은 함수. 서술 전용(궁합 신호 불변).
        _cross = pair_cross_block(
            self.result, self.partner_result,
            a_label="본인", b_label=getattr(self, "partner_label", "상대"),
        )
        if _cross:
            lines += ["", *_cross]
        # 두 사람 사이 한마디(2026-12-01 말맛 사전 4차) — 채팅 궁합 블록과 같은 함수. 서술 전용.
        _pair = pair_aside_block(self.result, self.partner_result, seed=self.today.toordinal())
        if _pair:
            lines += ["", *_pair]
        # 두 사람 대운 방향·일간 천간 합(2026-12-18) — 채팅 궁합 블록과 같은 함수, 로맨스 관계에만.
        # 일간 상생 다섯 쌍은 관계 종류와 무관하게 싣는다(데굴님 결정).
        if period_v2_config.MARITAL_COUNSEL_ENABLED and self.partner_result is not None:
            _partner_label = getattr(self, "partner_label", "상대")
            _pair_luck = (
                pair_stem_feed_lines(self.result, self.partner_result, "본인", _partner_label)
                if getattr(self, "non_romantic_pair", False)
                else pair_marital_lines(
                    self.result, self.partner_result, self.today, "본인", _partner_label,
                )
            )
            if _pair_luck:
                lines += ["", *_pair_luck]
        if self.hour_unknown or (
            self.partner_result is not None and self.partner_result.pillars is not None
            and self.partner_result.pillars.hour is None
        ):
            lines.append(
                "[궁합 한계] 한쪽 이상 출생시간 미상 — 3기둥 기준 궁합이며 시지가 참여하는 "
                "상호작용은 산출하지 않았다. 확정 궁합으로 서술하지 말 것."
            )
        # 12신살 상대위치(P2) — 년지(사회)·일지(친밀) 상대 12신살 양방향(설명 레이어, 점수 미개입).
        partner = getattr(self, "partner_result", None)
        if partner is not None:
            from saju_engines.relationship_relative_sinsal import relative_sinsal_lines
            from saju_engines.relationship_trine_dynamics import trine_dynamics_lines

            lines += relative_sinsal_lines(self.result, partner)
            # 삼합국 관계 역학(P1) — 년지 삼합국 오행 생극 경향(설명 레이어, 점수 미개입).
            lines += trine_dynamics_lines(self.result, partner)
            # 동순(同旬) 사실(2026-10-23, 채팅 패리티) — 두 일주의 旬 일치 여부만.
            _ps = getattr(self, "partner_summary", None)
            if _ps is not None:
                _xun = same_xun_line(self.summary.pillars, _ps.pillars, "본인", "상대")
                if _xun:
                    lines.append(_xun)
        return lines

    @property
    def composites(self) -> list:
        """Topic Builder용 LuckComposite(연·월) — 사전계산 우선, 미적중 시 즉석 빌드.

        cache-aside(CLAUDE.md 원칙 9 배선). 사전계산은 지연·비용 최적화이지 기능 요건이
        아니므로 저장소가 없거나 비어 있어도 결과는 같아야 한다 — 두 경로의 의미 필드
        동일성은 `tests/regression/test_precompute_wiring.py` 가 강제한다.
        """
        if self._composites is None:
            from saju_shared_types.precompute import CompositeLevel

            levels = {CompositeLevel.YEAR, CompositeLevel.MONTH}
            cached = precompute_service.read_composites(self.subject_id, levels)
            if cached is not None:
                self._composites = cached
            else:
                # 이번 응답은 즉석 빌드로 만들고, 경계 보충은 다음 요청을 위해 남긴다.
                self._composites = self._build_composites(levels)
                precompute_service.backfill(self.subject_id, self.today)
        return self._composites

    def _build_composites(self, levels: set) -> list:
        """즉석 빌드 폴백 — 사전계산 미적중·미사용·오류 시 경로.

        저장소와 **같은 dict_version** 을 쓴다 — 다르면 캐시가 영구 미적중이 된다.
        """
        from saju_engines.precompute import CompositeBuilder

        try:
            return CompositeBuilder(_DICTS).build(
                self.result,
                self.subject_id or "report",
                precompute_service.PRECOMPUTE_DICT_VERSION,
                f"{self.today.isoformat()}T00:00:00+00:00",
                levels=levels,
            )
        except (ValueError, RuntimeError):
            return []

    def topic_module_block(self, module_id: str, spec: ReportSpec) -> list[str]:
        """섹션이 의존하는 Topic Builder 모듈(M01~M15) 실행 → 확정 신호·정책 톤 줄(옵션1).

        T0/T1/E* 등 비-토픽 ref는 무시. 모듈별 extras를 공급하고, 실패는 graceful(빈 줄).
        findings는 점수 확정값, style은 절대원칙 8 정책 톤(LLM 입력 일관 적용).
        """
        return _topic_module_block(module_id, self, spec)

    def _collect_ganji(self) -> list[str]:
        ganji = list(self.summary.pillars.values())
        lc = self.result.luck_cycles
        if lc is not None:
            ganji += [d.ganji for d in lc.daewoon_table]
            ganji += [p.ganji for p in [*lc.yearly_luck, *lc.monthly_luck]]
        return sorted(set(ganji))

    def _collect_years(self, spec: ReportSpec) -> list[int]:
        years = {int(c.period[:4]) for c in self.candidates if c.period[:4].isdigit()}
        years |= {int(spec.period.start[:4]), int(spec.period.end[:4])}
        lc = self.result.luck_cycles
        if lc is not None:
            for d in lc.daewoon_table:
                years.update(range(d.approx_start_date.year, d.approx_end_date.year + 1))
        return sorted(years)

    # ── 12신살 방위 활용·삼재(docs/18) ─────────────────────────────────────
    def _living_room_facing(self) -> str | None:
        """확장 프로필의 거실 주 창 8방위(랜드마크) — 채팅과 같은 순수 함수 재사용."""
        return living_room_facing_from(self.extended_profile)

    def sinsal_direction_full_block(self, spec: ReportSpec) -> list[str]:
        """전용 섹션(F-20b·Y-11b) — 4방 방향판 + 목적 13종 표 + 랜드마크 + 기준점 고지."""
        profile = self.sinsal_direction_profile
        if profile is None:
            return []
        lines = ["[방위 활용 — 12신살 기준(서술 전용, 점수·판정 무관)]"]
        lines += format_profile_lines(profile)
        lines += format_purpose_table_lines(profile)
        # 강한 회피(docs/19 §4) — 기준 연도(한해=대상 연도, 총운=오늘 연도)의 중첩 판정만 한 줄씩.
        _year = self.report_year(spec) if spec.product_code == "RPT_YEAR" else self.today.year
        _sa = strong_avoid_lines(profile, self.result, _year, list(self.scored))
        if _sa:
            lines += _sa
        # 민속 흉방(docs/19 §5) — 기준 연도의 연간 4종(손방은 날짜 단위라 리포트엔 없음). 추가 정보.
        lines += format_folk_taboo_lines(folk_taboo_summary(_year), full=True)
        lines.append(FOLK_TABOO_INSTRUCTION)
        lm = landmark_from_facing(profile, self._living_room_facing())
        if lm is not None:
            lines.append(format_landmark_line(lm))
        else:
            lines.append(
                "랜드마크 없음 — '본인 방(지금 있는 자리) 기준 절대 방위'로 안내하고 나침반 앱 "
                "확인을 권할 것."
            )
        lines.append("기준점: 본인 방(책상·침대 등 본인 위치) 기준 — 본문에 한 줄로 밝힐 것.")
        return lines

    def sinsal_direction_theme_block(self, purposes: tuple[str, ...]) -> list[str]:
        """테마·generic 행동 전략 섹션 — 주제 목적만 짧게(목차 불변, 능동 제안)."""
        from saju_shared_types.sinsal_direction import DirectionPurpose

        if not purposes:
            return []
        block = build_sinsal_direction_block(
            self.result, [DirectionPurpose(p) for p in purposes],
            living_room_facing=self._living_room_facing(), proactive=True,
            profile=self.sinsal_direction_profile,  # __init__ 에서 1회 계산한 프로필 재사용
        )
        if block is not None:
            block = annotate_avoidance(block, self.result, self.today.year, list(self.scored))
        return format_sinsal_direction_lines(block)[1:]  # 선행 빈 줄 제거(호출부가 넣는다)

    def report_year(self, spec: ReportSpec) -> int:
        """방향 판정·민속 흉방 기준 연도 — 리포트 기간 시작 연도(없으면 오늘 연도)."""
        start = spec.period.start[:4]
        return int(start) if start.isdigit() else self.today.year

    def folk_taboo_lines(self, spec: ReportSpec, *, full: bool) -> list[str]:
        """[민속 흉방] — 기준 연도의 연간 4종(손방은 날짜 단위라 리포트엔 없음). 추가 정보 전용."""
        return format_folk_taboo_lines(folk_taboo_summary(self.report_year(spec)), full=full)

    def samjae_lines(self, kind: str, spec: ReportSpec) -> list[str]:
        """[삼재 흐름] — kind=today3(오늘~+2년) / forecast(예측 창) / year(대상 연도).

        섹션마다 같은 입력(같은 연도·같은 후보 풀)이라 kind 별로 1회만 계산해 캐시한다.
        """
        cached = self._samjae_lines_cache.get(kind)
        if cached is not None:
            return cached
        lines = self._samjae_lines_uncached(kind, spec)
        self._samjae_lines_cache[kind] = lines
        return lines

    def _samjae_lines_uncached(self, kind: str, spec: ReportSpec) -> list[str]:
        """samjae_lines 의 실제 계산."""
        if kind == "year":
            start = spec.period.start[:4]
            years = [int(start)] if start.isdigit() else [self.today.year]
        elif kind == "forecast":
            years = _forecast_years(spec, self.today)
        else:
            years = list(range(self.today.year, self.today.year + 3))
        return format_samjae_lines(
            self.result, years, current_year=self.today.year, candidates=list(self.scored),
        )[1:]

    def tense_anchor_lines(self, spec: ReportSpec) -> list[str]:
        """[기준 시점] — '오늘'과 과거/현재/미래 시제를 사실로 못박는다(시제 추론 불요).

        thinking이 low라 모델이 오늘 날짜·시제를 스스로 못 잡는 결함을 차단한다. RPT_YEAR는
        대상 연도의 월별 과거/현재/미래까지 명시한다(예: 2026 풀이를 6월에 보면 1~5월=과거).
        """
        t = self.today
        lines = [
            "",
            "[기준 시점 — 시제 판단의 절대 기준. 이 사실로 시제를 정하고 추측하지 말 것]",
            f"오늘은 {t.year}년 {t.month}월 {t.day}일이며, 이 보고서를 작성하는 시점이다.",
            f"- {t.year}년 {t.month}월 이전(연·월)은 이미 지난 과거다 → 과거 시제로 서술한다.",
            f"- {t.year}년 {t.month}월은 현재(이번 달)다.",
            f"- {t.year}년 {t.month}월 이후(연·월)는 아직 오지 않은 미래다"
            " → 미래(예측) 시제로 서술한다.",
            "지난 시점을 다가올 일처럼, 다가올 시점을 이미 일어난 일처럼 쓰지 말 것.",
        ]
        # RPT_YEAR — 대상 연도의 월별 시제를 못박아 한 해 안의 과거/미래 혼동을 차단.
        if spec.product_code == "RPT_YEAR" and spec.period.start[:4].isdigit():
            y = int(spec.period.start[:4])
            if y < t.year:
                lines.append(f"이 보고서가 다루는 {y}년은 올해보다 이전이므로 전체가 과거다.")
            elif y > t.year:
                lines.append(f"이 보고서가 다루는 {y}년은 올해보다 이후이므로 전체가 미래다.")
            else:
                past = f"1–{t.month - 1}월은 이미 지난 과거" if t.month > 1 else "(지난 달 없음)"
                if t.month < 12:
                    future = f"{t.month + 1}~12월은 아직 오지 않은 미래"
                else:
                    future = "(남은 달 없음)"
                lines.append(f"{y}년은 올해다 — {past}, {t.month}월은 이번 달, {future}다.")
            # 제목·목차가 '{y}년 …'으로 표기되므로 본문도 같은 지칭을 쓴다(독자가 읽는 시점과
            # 다를 수 있어 '올해'는 혼동 원인 — 2026-10-08 데굴님 요청).
            lines.append(
                f"본문에서 이 해를 가리킬 때 '올해'라 쓰지 말고 항상 '{y}년'으로 지칭할 것"
                "(제목·목차도 연도로 표기된다)."
            )
        return lines

    def _evidence_paths_for(self, candidates: list[EventCandidate]) -> list[str]:
        """후보 상위 3건의 사람용 근거 경로(내부 근거 — 본문엔 일상어로 풀어 녹임)."""
        return [
            " → ".join(self.scorer.readable_path(c))
            for c in candidates[:3]
            if self.scorer.readable_path(c)
        ]

    def natal_luck_role_lines(
        self, labels: list[str], *, max_years: int | None = None,
    ) -> list[str]:
        """'원국 구조 × 운에서 온 글자' 줄(헤더 포함) — 채팅 말미와 같은 엔진 함수.

        같은 십성이라도 명식마다 역할이 다르므로(2026-11-18 데굴님), 섹션 후보 기간의 운 글자를
        역할·원국 대비 위치·구조 변화로 옮겨 대운 → 세운 → 월운 순으로 싣는다. 플래그 OFF·시주 미상·
        라벨 없음이면 빈 목록. `max_years` 는 세운 줄 상한 덮어쓰기(대운별 페이지 전용).
        """
        from saju_engines.luck_structure_tags import natal_luck_role_lines
        from saju_engines.pattern_transit import daewoon_ganji_by_year

        lc = self.result.luck_cycles
        if not period_v2_config.NATAL_LUCK_ROLE_BLOCK_ENABLED or lc is None or not labels:
            return []
        sewoon = {
            int(p.label[:4]): p.ganji
            for d in lc.daewoon_table for p in (getattr(d, "sewoon", None) or [])
            if p.label[:4].isdigit()
        }
        month_ganji = {
            lb: g for lb, g in self._ganji_by_label.items() if len(lb) == 7 and len(g) == 2
        }
        return natal_luck_role_lines(
            self.result, self.detected_patterns,
            daewoon_by_year=daewoon_ganji_by_year(self.result), sewoon_by_year=sewoon,
            month_ganji=month_ganji, labels=sorted(set(labels)), max_years=max_years,
        )

    def luck_layer_stem_control_lines(
        self, labels: list[str], *, max_years: int | None = None,
    ) -> list[str]:
        """운 층 사이의 천간 극 줄(헤더 포함) — 채팅 기간 블록과 같은 엔진 함수(2026-12-29).

        대운과 세운, 세운·대운과 월운의 천간이 서로 극하는 관계를 골라 극을 받는 글자의 역할로
        방향 문장을 붙인다(doc/v2_2/LUCK_LAYER_LITERATURE_20261229.md §3-2). '원국 구조 × 운' 블록과
        같은 운 글자·같은 상한이다. 플래그 OFF·시주 미상·용신 미정·라벨 없음·실을 관계 없음이면
        빈 목록. 서술 전용(점수·판정 불변). `max_years` 는 세운 줄 상한 덮어쓰기(대운별 페이지
        전용).
        """
        from saju_engines.luck_layer_stem_control import luck_layer_stem_control_lines
        from saju_engines.pattern_transit import daewoon_ganji_by_year

        lc = self.result.luck_cycles
        if (
            not period_v2_config.LUCK_LAYER_STEM_CONTROL_BLOCK_ENABLED
            or lc is None or not labels
        ):
            return []
        sewoon = {
            int(p.label[:4]): p.ganji
            for d in lc.daewoon_table for p in (getattr(d, "sewoon", None) or [])
            if p.label[:4].isdigit()
        }
        month_ganji = {
            lb: g for lb, g in self._ganji_by_label.items() if len(lb) == 7 and len(g) == 2
        }
        return luck_layer_stem_control_lines(
            self.result, self.detected_patterns,
            daewoon_by_year=daewoon_ganji_by_year(self.result), sewoon_by_year=sewoon,
            month_ganji=month_ganji, labels=sorted(set(labels)), max_years=max_years,
        )

    def daewoon_natal_relation_lines(self, labels: list[str]) -> list[str]:
        """대운이 원국과 이루는 충·형 줄(헤더 포함) — 채팅 기간 블록과 같은 엔진 함수(2026-12-29).

        기간 층(연·월)의 관계 블록에는 대운 글자가 원국 글자와만 이루는 충·형·삼형 완성이 없어,
        섹션 후보 기간이 걸친 대운마다 '그 대운 10년의 배경' 줄로 싣는다. 플래그 OFF·라벨 없음·
        실을 관계 없음이면 빈 목록. 서술 전용(점수·판정 불변).
        """
        from saju_engines.daewoon_natal_relations import daewoon_natal_relation_lines
        from saju_engines.pattern_transit import daewoon_ganji_by_year

        if not period_v2_config.DAEWOON_NATAL_RELATION_BLOCK_ENABLED or not labels:
            return []
        return daewoon_natal_relation_lines(
            self.result, daewoon_by_year=daewoon_ganji_by_year(self.result),
            labels=sorted(set(labels)),
        )

    def stem_pair_luck_lines(
        self, labels: list[str], *, max_years: int | None = None,
    ) -> list[str]:
        """글자 물상의 운 적용 줄(헤더 포함) — 채팅 기간 블록과 같은 엔진 함수(2026-12-29).

        섹션 후보 기간의 운 글자(운 천간·운 지지의 본기)가 일간과 만나 서는 칸과, 원국 칸이 운
        글자와 합·충으로 묶이는 변화를 대운 → 세운 → 월운 순으로 싣는다('원국 구조 × 운에서 온
        글자' 블록과 같은 라벨·상한 규칙). 플래그 OFF·시주 미상·라벨 없음이면 빈 목록. `max_years`
        는 세운 줄 상한 덮어쓰기(0 = 대운 줄만 — 대운별 페이지 전용). 서술 전용(점수·판정 불변).
        """
        from saju_engines.pattern_transit import daewoon_ganji_by_year

        lc = self.result.luck_cycles
        if not period_v2_config.STEM_PAIR_IMAGE_LAYER_ENABLED or lc is None or not labels:
            return []
        sewoon = {
            int(p.label[:4]): p.ganji
            for d in lc.daewoon_table for p in (getattr(d, "sewoon", None) or [])
            if p.label[:4].isdigit()
        }
        month_ganji = {
            lb: g for lb, g in self._ganji_by_label.items() if len(lb) == 7 and len(g) == 2
        }
        return stem_pair_luck_lines(
            self.result, daewoon_by_year=daewoon_ganji_by_year(self.result),
            sewoon_by_year=sewoon, month_ganji=month_ganji, labels=sorted(set(labels)),
            max_years=max_years,
        )

    def axis_lens_lines(self, labels: list[str], lens_key: str) -> list[str]:
        """축 글자 도래 블록 — 채팅 말미와 같은 엔진 함수(2026-11-20 영상 스크립트 대조).

        섹션 주제의 중심 십성군(직업·학업 = 관성·인성, 재물 = 재성 천간/지지 양상)이 원국에 어떻게
        놓였고 섹션 후보 기간의 운 어느 층·자리로 오는지를 주제의 말로 싣는다. 플래그 OFF·시주 미상·
        라벨 없음·축 글자가 들지 않으면 빈 목록. 서술 전용(점수·판정 불변).
        """
        from saju_engines.axis_arrival_lens import axis_arrival_block

        if not period_v2_config.AXIS_LENS_BLOCK_ENABLED or not labels:
            return []
        periods = [(lb, self._ganji_by_label.get(lb, "")) for lb in sorted(set(labels))]
        return axis_arrival_block(
            self.result, periods, lens_key, natal_patterns=self.detected_patterns,
        )

    def element_mode_lines(
        self,
        labels: list[str],
        domain: str | None,
        *,
        event_key: str | None = None,
        groups: tuple[str, ...] | None = None,
    ) -> list[str]:
        """십성의 오행 결 블록 — 채팅 말미와 같은 엔진 함수(2026-12-24 십성×오행 정리 글 대조).

        섹션 주제의 십성군(재물 = 재성, 직업 = 관성·식상, 사업 = 재성·식상, 학업 = 인성)과 섹션 후보
        기간의 운(대운·세운)에서 온 십성군이 이 명식에서 어느 오행으로 서 있고 어떤 방식으로
        일하는지를 싣는다. labels 가 비면 원국 줄만 만든다(원국 섹션). groups 를 주면 주제 군을
        그 군들로 정한다(총운 F-06c 처럼 한 섹션이 두 주제를 다룰 때). 플래그 OFF·시주 미상·실을
        군이 없으면 빈 목록. 서술 전용(점수·판정 불변).
        """
        from saju_engines.ten_god_element import element_mode_block

        if not period_v2_config.TEN_GOD_ELEMENT_LAYER_ENABLED:
            return []
        periods = [(lb, self._ganji_by_label.get(lb, "")) for lb in sorted(set(labels))]
        return element_mode_block(
            self.result, periods, domain,
            event_key=event_key, natal_patterns=self.detected_patterns, groups=groups,
        )

    def ten_god_position_lines(
        self, domain: str | None, *, groups: tuple[str, ...] | None = None,
    ) -> list[str]:
        """십성 자리 블록 — 채팅 말미와 같은 엔진 함수(2026-12-25 십성 자리 글 대조).

        섹션 주제의 십성군(재물 = 재성, 직업 = 관성·식상, 학업 = 인성)이 원국의 천간에 드러나
        있는지 지지에 놓여 있는지에 따라 나타나는 모습을 싣는다. 원국 글자만 보므로 성향 섹션에만
        쓴다(기간 섹션마다 되풀이하지 않는다). groups 를 주면 주제 군을 그 군들로 정한다(총운
        F-06c). 플래그 OFF·실을 줄이 없으면 빈 목록. 서술 전용(점수·판정 불변).
        """
        from saju_engines.ten_god_position import position_block

        if not period_v2_config.TEN_GOD_POSITION_LAYER_ENABLED:
            return []
        return position_block(self.result, domain, groups=groups)

    def amjang_lines(
        self, domain: str | None, *, groups: tuple[str, ...] | None = None,
    ) -> list[str]:
        """암장 십성 블록 — 채팅 말미와 같은 엔진 함수(2026-12-29 암재·암관·암인·암식·암비 조사).

        섹션 주제의 십성군이 원국 천간(일간 제외)·지지 본기에 없고 지장간 중기·여기에만 숨은 경우의
        풀이를 싣는다(데굴님 결정 "좁게"). domain 이 "relationship" 이면 성별의 배우자성 군과 배우자
        줄(숨겨진 애인·비밀 연애 주의형)만 싣는다. 원국 글자만 보므로 성향 섹션에만 쓴다. groups 를
        주면 주제 군을 그 군들로 정한다(총운 F-06c). 플래그 OFF·시주 미상·해당 글자 없음이면 빈
        목록. 서술 전용(점수·판정 불변).
        """
        if not period_v2_config.AMJANG_TEN_GOD_LAYER_ENABLED:
            return []
        return amjang_block(self.result, domain, groups=groups)

    def stem_pair_lines(
        self, domain: str | None, *, groups: tuple[str, ...] | None = None,
    ) -> list[str]:
        """글자 물상 블록 — 채팅 말미와 같은 엔진 함수(2026-12-29 십간론 100칸).

        일간이 원국의 다른 글자(연·월·시 천간, 네 지지의 본기)와 만나 이루는 그림의 이름 가운데
        섹션 주제 십성의 칸만 싣는다(암장 십성 층과 같은 주제 표). 원국 글자만 보므로 성향 섹션에만
        쓴다. groups 를 주면 주제 군을 그 군들로 정한다(총운 F-06c). 플래그 OFF·해당 칸 없음이면 빈
        목록. 서술 전용(점수·판정 불변).
        """
        if not period_v2_config.STEM_PAIR_IMAGE_LAYER_ENABLED:
            return []
        return stem_pair_block(self.result, domain, groups=groups)

    def marriage_decision_lines(
        self, cands: list[EventCandidate], *, years: list[int] | None = None, full: bool = True,
    ) -> list[str]:
        """결혼 결정 안정 창 블록 — 채팅 말미와 같은 엔진 함수(2026-12-29 결혼운 강의 대조).

        이 명식의 일지(배우자 자리)를 충하는 글자와, 섹션이 보는 해 가운데 세운이 일지를 충하는 해·
        지지가 일지를 충하는 대운을 싣는다. 대운 충은 10년 배경으로만, '서두르지 말라'는 권고는 세운
        충 해에만 붙는다(데굴님 결정). 기혼 프로필(부부 운 결 블록이 맡는다)·비연애 궁합에는 싣지
        않는다. 궁합 리포트(로맨스 관계)의 전체 블록에는 두 사람의 창을 나란히 덧붙인다.

        Args:
            cands: 섹션 후보 — 결혼·인연 신호 후보의 해가 세운 충 해와 겹치면 읽는 법 줄이 붙는다.
            years: 볼 세운 연도. None 이면 예측 창의 해 전부.
            full: 거짓이면 본 해에 세운 충 해가 있을 때만 싣는다(연도별 상세·달 정리 섹션).
        """
        if (
            not period_v2_config.MARRIAGE_DECISION_WINDOW_ENABLED
            or getattr(self, "relationship_status", None) == "married"
            or getattr(self, "non_romantic_pair", False)
        ):
            return []
        picked = years or _forecast_years(self._spec, self.today)
        if not full and not has_sewoon_clash(self.result, picked):
            return []
        lines = decision_window_block(
            self.result, picked,
            cand_years=wealth_storage_years(
                c.period for c in cands
                if str(c.event_key) in ("marriage_signal", "new_relationship")
            ),
        )
        partner = getattr(self, "partner_result", None)
        if full and lines and partner is not None:
            pair = pair_decision_window_block(
                self.result, partner, picked, "본인", getattr(self, "partner_label", "상대"),
            )
            if pair:
                lines = [*lines, "", *pair]
        return lines

    def water_dike_lines(self) -> list[str]:
        """제방 블록 — 채팅 말미와 같은 엔진 함수(2026-12-25 데굴님 제공 정리).

        원국의 水 세력이 클 때 흙 글자마다 물을 막는 구실(戊·戌 = 둑, 未 = 약한 흙둑, 辰·丑 = 물을
        품어 제방이 어렵다)을 싣는다. 구조 패턴 블록이 실리는 섹션에만 붙인다. 플래그 OFF·水 세력이
        크지 않음·등급 있는 흙 글자 없음이면 빈 목록. 서술 전용(구조 패턴 성립·용신 판정 불변).
        """
        from saju_engines.water_dike import dike_block

        return dike_block(self.result)

    def execution_flow_lines(self) -> list[str]:
        """실행 흐름 블록 — 채팅 말미와 같은 엔진 함수(2026-12-26 새해 목표·게으름 강의 원고 대조).

        일을 시작하고 이어 가고 맺는 속도에 닿는 원국 구조 두 칸(편인이 힘을 쥠 / 식신이 용·희신
        천간을 묶음) 가운데 성립한 것만 싣는다. 원국 글자만 보므로 성향 섹션에만 쓰고, 운 줄과
        '해당 없음' 줄은 싣지 않는다(묻지 않은 '게으르지 않다'가 본문에 끼어들지 않게). 플래그 OFF·
        성립한 칸이 없으면 빈 목록. 서술 전용(점수·판정 불변).
        """
        from saju_engines.execution_flow import execution_block

        if not period_v2_config.EXECUTION_FLOW_LAYER_ENABLED:
            return []
        return execution_block(self.result, asked=False)

    def exam_form_lines(self, labels: list[str]) -> list[str]:
        """합격 형태 블록 — 채팅 말미와 같은 엔진 함수(2026-12-05 일간×세운 합격운 강의 대조).

        섹션 후보 기간의 세운 글자와 결이 맞는 전형의 형태(필기·작품 심사·면접·조직·자격증·특수
        직렬)를 싣는다. 플래그 OFF·라벨 없음·성립한 형태 없음이면 빈 목록. 서술 전용(점수·합격 기류
        표지·판정 불변).
        """
        from saju_engines.exam_form_lens import exam_form_block

        if not period_v2_config.EXAM_FORM_LENS_ENABLED or not labels:
            return []
        periods = [(lb, self._ganji_by_label.get(lb, "")) for lb in sorted(set(labels))]
        return exam_form_block(self.result, periods)

    def exam_caution_lines(self, labels: list[str]) -> list[str]:
        """시험운 주의 신호 블록 — 채팅 말미와 같은 엔진 함수(2026-12-19 합격운 영상 대조).

        섹션 후보 기간의 세운 글자가 시험운에 불리하게 읽히는 해(십성 상관·편재·비견, 12운성
        목욕·병·절, 원국 지지와의 형·충·파)를 알리고 더 챙길 것을 말한다. 플래그 OFF·라벨 없음·
        선 신호 없음이면 빈 목록. 서술 전용(점수·합격 기류 표지·판정 불변).
        """
        from saju_engines.exam_caution_lens import exam_caution_block

        if not period_v2_config.EXAM_CAUTION_LENS_ENABLED or not labels:
            return []
        periods = [(lb, self._ganji_by_label.get(lb, "")) for lb in sorted(set(labels))]
        return exam_caution_block(self.result, periods)

    def offer_reversal_lines(self, labels: list[str]) -> list[str]:
        """성사 뒤 번복 주의 블록 — 채팅 말미와 같은 엔진 함수(2027-01-01 실사례 대조).

        섹션 후보 기간의 달 가운데 세운 천간 상관이 월운 천간 정관을 극하는 달을 알린다. 플래그
        OFF·라벨 없음·성립한 달 없음이면 빈 목록. 서술 전용(점수·합격 기류 표지·판정 불변).
        """
        from saju_engines.offer_reversal_lens import offer_reversal_block

        if not period_v2_config.OFFER_REVERSAL_LENS_ENABLED or not labels:
            return []
        periods = [(lb, self._ganji_by_label.get(lb, "")) for lb in sorted(set(labels))]
        return offer_reversal_block(self.result, periods)

    def pass_path_lines(self, labels: list[str]) -> list[str]:
        """합격의 길 블록 — 채팅 말미와 같은 엔진 함수(2027-01-02 합격 당락 강의 문답 대조).

        섹션 후보 기간의 대운·세운 천간이 이 명식에서 생으로 이어지는지, 원국 천간에 드러난 관성을
        극하는지를 싣는다. 플래그 OFF·라벨 없음·중립뿐인 기간이면 빈 목록. 서술 전용(점수·합격
        기류 표지·판정 불변).
        """
        from saju_engines.pass_path_lens import pass_path_block

        if not period_v2_config.PASS_PATH_LENS_ENABLED or not labels:
            return []
        periods = [(lb, self._ganji_by_label.get(lb, "")) for lb in sorted(set(labels))]
        return pass_path_block(self.result, periods)

    def climate_image_lines(self, labels: list[str]) -> list[str]:
        """조후 물상 블록 — 채팅 창 블록과 같은 엔진 함수(2027-01-02).

        원국의 한난·조습 축이 섰을 때 섹션 기간의 대운·세운 글자가 그 치우침을 덜어 주는지
        더하는지를 싣는다. 덜어 주는 글자의 역할은 사용자가 확정한 용신이 있으면 그 매핑으로
        적는다. 플래그 OFF·라벨 없음·성립한 줄 없음이면 빈 목록. 서술 전용(점수·쪽 분류·용신 불변).
        """
        from saju_engines.climate_image import climate_image_block

        if not period_v2_config.CLIMATE_IMAGE_ENABLED or not labels:
            return []
        periods = [(lb, self._ganji_by_label.get(lb, "")) for lb in sorted(set(labels))]
        return climate_image_block(self.result, periods, favorability=self.fav_override)

    def season_fortune_lines(self, labels: list[str]) -> list[str]:
        """계절 길흉 구간 참고 줄 — 채팅 창 블록과 같은 엔진 함수(2026-11-18).

        섹션 후보 기간의 해(연 라벨, 없으면 달 라벨의 절기년)와 달(절기월 라벨·월운 간지)을
        넘긴다. 상한(해 3·달 6)은 엔진이 정한다. 플래그 OFF·월주 없음·라벨 없음이면 빈 목록.
        """
        from saju_engines.season_fortune import season_fortune_lines

        pillars = self.result.pillars
        if (
            not period_v2_config.SEASON_FORTUNE_LINE_ENABLED or not labels
            or pillars is None or pillars.month is None
        ):
            return []
        months = sorted(
            (lb, self._ganji_by_label[lb]) for lb in set(labels)
            if len(lb) == 7 and len(self._ganji_by_label.get(lb, "")) == 2
        )
        years = sorted({int(lb) for lb in labels if len(lb) == 4 and lb.isdigit()})
        if not years:
            years = sorted({
                int(lb[:4]) - (1 if lb[5:7] == "01" else 0) for lb, _ in months
            })
        return season_fortune_lines(str(pillars.month.branch), years, months)

    def entry_season_tenure_line(self, periods: list[str]) -> str | None:
        """계절로 본 재직 기간 가능성 줄(J-06·J-07) — 채팅과 같은 엔진 함수(2026-11-18).

        입사·이직 후보 달이 태어난 달(특히 나쁜 구간)이면 '오래 다니지 못할 수도', 많이 좋은
        구간이면 '오래 다니게 될 수도' 가능성 지시를 돌려준다. 플래그 OFF·월주 없음·해당 달
        없음이면 None.
        """
        from saju_engines.season_fortune import entry_season_tenure_line

        pillars = self.result.pillars
        if (
            not period_v2_config.ENTRY_TENURE_NOTE_ENABLED
            or not period_v2_config.SEASON_FORTUNE_LINE_ENABLED
            or pillars is None or pillars.month is None
        ):
            return None
        return entry_season_tenure_line(str(pillars.month.branch), periods)

    def entry_tenure_line(self, periods: list[str]) -> str | None:
        """입사 뒤 재직 기간 가능성 줄(J-06·J-07) — 채팅과 같은 엔진 함수(2026-11-18).

        입사·이직 후보 기간의 세운에 용신 군 글자가 오는 해가 있으면 '오래 재직하게 될 수도 있다'
        가능성 한 문장 지시를 돌려준다. 플래그 OFF·해당 해 없음이면 None.
        """
        from saju_engines.luck_structure_tags import entry_tenure_possibility_line
        from saju_engines.pattern_transit import daewoon_ganji_by_year

        lc = self.result.luck_cycles
        if not period_v2_config.ENTRY_TENURE_NOTE_ENABLED or lc is None or not periods:
            return None
        sewoon = {
            int(p.label[:4]): p.ganji
            for d in lc.daewoon_table for p in (getattr(d, "sewoon", None) or [])
            if p.label[:4].isdigit()
        }
        return entry_tenure_possibility_line(
            self.result, self.detected_patterns,
            daewoon_by_year=daewoon_ganji_by_year(self.result), sewoon_by_year=sewoon,
            periods=periods,
        )

    def lecture_block(
        self, domain: str | None, cands: list[EventCandidate], *,
        decision_years: list[int] | None = None, decision_full: bool = False,
    ) -> list[str]:
        """테마 기간 섹션의 운 간지별 강의 문구(2026-10-30 점검 배선) — 채팅 말미 블록과 같은 함수.

        관계 섹션에는 결혼 결정 안정 창(2026-12-29, `marriage_decision_lines`)을 함께 싣는다 —
        `decision_full` 이면 전체 블록(후보가 없어도), 아니면 `decision_years`(없으면 예측 창)에
        세운의 일지 충 해가 있을 때만.

        2026-10-29 강의 번역층의 운 간지별 문구(직장 운 결·재물 운 결·이별운 운 문구)는 채팅 말미
        블록에만 배선돼 테마 리포트의 기간 섹션(J-05/J-06·W-06/W-07·R-05/R-06·연도별 상세)에서
        빠져 있었다(2026-10-30 dry-run 실측: 1978-01-02 픽스처의 2026-03 辛卯 자기형·2026-04 壬辰
        휴직 조건이 J-06 후보 줄에 없음). 섹션 도메인 후보의 (기간, 운 간지)를 그대로 넘긴다.

        - career: `career_exit_lecture_block`(원국 천간×운 글자·겁재 역할 무관·편인 휴직·도식 1회)
          + `job_move_gain_lines`(이직과 보수 — 이직 후보 기간의 해, 2026-12-31)
        - wealth: `wealth_period_block`(식상·재성 보완·그릇×유입 만족도·재성×겁재 경계·도식 1회) —
          만족도 칸은 그 기간 재물 후보(재물 변화·횡재) 최고점으로 채팅과 같은 기준
        - relationship: `love_separation_block`(이별운 강의 운 문구 4종) + 다름의 인정 관점
        - relocation: `mobility_marker_flip_lines`(이동지 양면 1줄, 후보 무관 — 2026-11-03)
        - 네 도메인 공통: `luck_clash_relief_block`(충 완화 글자 — 후보 기간 운 지지가 원국 용·희신
          글자를 충할 때, 2026-11-07)
        - 직업·재물·관계 공통: `hidden_latent_block`(지장간 잠복 십성 발현 — 섹션 도메인의
          십성군만, 2026-11-10. 이사 섹션은 대상 군이 없어 빈 목록)
        '원국 구조 × 운에서 온 글자' 블록은 도메인을 가리지 않으므로 여기서 싣지 않고 호출부가
        `_append_natal_luck_role` 로 기간 섹션 전부에 붙인다(2026-11-18).
        네 도메인 밖이거나(이사 제외) 후보가 없으면 빈 목록. 점수·판정 불변(서술 전용).
        """
        periods = [(c.period, self._ganji_by_label.get(c.period, "")) for c in cands]
        # 충 완화 글자(2026-11-07) — 섹션 후보 기간의 운 지지가 원국 용·희신 글자를 충하면 채팅
        # 말미와 같은 블록을 네 도메인 섹션 끝에 함께 싣는다(서술 전용).
        relief = luck_clash_relief_block(self.result, periods) if cands else []
        # 지장간 잠복 십성 발현(2026-11-10) — 채팅 말미와 같은 블록(섹션 도메인의 십성군만,
        # 서술 전용).
        # 충 완화 블록과 함께 섹션 끝에 싣는다(이사 섹션은 `domain_groups` 가 None 이라 빈 목록).
        relief = [*relief, *(hidden_latent_block(self.result, periods, domain) if cands else [])]
        if domain == "relocation":
            # 이동지 양면 줄(2026-11-03) — 후보 유무와 무관하게 보유 글자가 있으면 항상(채팅과
            # 같은 줄).
            return [*mobility_marker_flip_lines(self.result), *relief]
        if domain == "relationship" and not cands:
            return self.marriage_decision_lines([], years=decision_years, full=decision_full)
        if domain not in ("career", "wealth", "relationship") or not cands:
            return []
        # 축 글자 도래 층(2026-11-20) — 직업 섹션은 자리·자격 렌즈(관성·인성) + 사업 사건 후보
        # 기간에 사업 렌즈(재성·식상), 재물 섹션은 재성의 천간/지지 양상, 관계 섹션은 출산·자녀
        # 후보 기간에 자녀 렌즈(성별 분기). 배우자성은 기존 층이 같은 일을 해 싣지 않는다.
        from saju_engines.axis_arrival_lens import (
            BUSINESS_EVENT_KEYS,
            CHILDBIRTH_EVENT_KEY,
            children_lens,
        )

        _labels = [p for p, _g in periods]
        if domain == "career":
            _biz = [c.period for c in cands if str(c.event_key) in BUSINESS_EVENT_KEYS]
            # 이직과 보수(2026-12-31) — 이직 후보가 실린 기간의 해에만(채팅 말미와 같은 블록).
            _move_years = sorted({
                int(c.period[:4]) for c in cands
                if str(c.event_key) == "career_change" and c.period[:4].isdigit()
            })
            return [
                *career_exit_lecture_block(self.result, periods),
                *job_move_gain_lines(self.result, _move_years),
                *self.axis_lens_lines(_labels, "position_seal"),
                # 합격 형태 층(2026-12-05) — 취업 합격 후보가 실린 기간에만(이직·승진 기간에는
                # 전형의 형태를 말할 일이 없다).
                *self.exam_form_lines(
                    [c.period for c in cands if str(c.event_key) == "job_gain"]
                ),
                # 합격의 길(2027-01-02) — 같은 취업 합격 후보 기간의 대운·세운 천간.
                *self.pass_path_lines(
                    [c.period for c in cands if str(c.event_key) == "job_gain"]
                ),
                *self.axis_lens_lines(_biz, "business"),
                # 십성의 오행 결(2026-12-24) — 관성·식상 + 이 기간의 운에서 온 십성군. 사업 후보만
                # 실린 섹션이면 재성·식상.
                *self.element_mode_lines(
                    _labels, "career",
                    event_key=(
                        "business_start" if _biz and len(_biz) == len(_labels) else None
                    ),
                ),
                *relief,
            ]
        if domain == "wealth":
            best: dict[str, int] = {}
            for c in cands:
                if str(c.event_key) in ("wealth_change", "windfall"):
                    best[c.period] = max(best.get(c.period, 0), c.score)
            from saju_engines.wealth_lecture import investment_month_advice_lines

            return [
                *wealth_period_block(self.result, [(p, g, best.get(p)) for p, g in periods]),
                # 재물이 자리 잡는 때(2026-12-01) — 섹션 후보 기간과 그 해의 세운·월운·겹치는 대운.
                *wealth_growth_period_lines(self.result, self._ganji_by_label, _labels),
                # 투자 매수 시점 참고(2026-11-18 데굴님 — 전문가 의견, 조언 전용).
                *(
                    investment_month_advice_lines(list(periods))
                    if period_v2_config.INVEST_MONTH_ADVICE_ENABLED else []
                ),
                *self.axis_lens_lines(_labels, "wealth"),
                # 십성의 오행 결(2026-12-24) — 재성 + 이 기간의 운에서 온 십성군.
                *self.element_mode_lines(_labels, "wealth"),
                *relief,
            ]
        _child = [c.period for c in cands if str(c.event_key) == CHILDBIRTH_EVENT_KEY]
        _child_lens = children_lens(self.birth.gender)
        # 부부 운 결(2026-12-18 부부 상담 영상 대조) — 기혼 프로필의 관계 섹션에만(채팅은 질문
        # 표지로도 붙지만 리포트에는 질문이 없다). 섹션 후보 기간의 해와 그 해가 속한 대운, 후보
        # 기간의 달(배우자궁 충), 본인 대운 전환 무렵의 읽는 법.
        _marital: list[str] = []
        if (
            period_v2_config.MARITAL_COUNSEL_ENABLED
            and getattr(self, "relationship_status", None) == "married"
            and not getattr(self, "non_romantic_pair", False)
        ):
            from saju_engines.pattern_transit import daewoon_ganji_by_year

            _marital = [
                *marital_strain_block(
                    self.result, wealth_storage_years(c.period for c in cands),
                    daewoon_ganji_by_year(self.result),
                    month_periods=[(lb, gj) for lb, gj in periods if len(lb) == 7],
                ),
                *own_turn_lines(self.result, self.today),
            ]
        return [
            *love_separation_block(self.result, periods), *_marital,
            *self.marriage_decision_lines(cands, years=decision_years, full=decision_full),
            RELATIONSHIP_DIFFERENCE_PERSPECTIVE,
            *(self.axis_lens_lines(_child, _child_lens) if _child_lens is not None else []),
            *relief,
        ]

    def domain_candidates(self, domain: str, n: int = 6) -> list[EventCandidate]:
        """섹션 도메인 후보 — 기간 내 같은 도메인 신호를 길·흉 모두 담아 시점순 top-n.

        전 섹션이 같은 전역 top-8을 공유해 한두 강신호가 모든 섹션에 반복되는 문제(2026-06-16
        사용자 확정)를 막는다. self.scored(필터 전 전체)에서 도메인·기간으로 좁히고, 같은 시점은
        최고 점수 1건으로 병합한다. 길·흉 배분(2027-01-01): 결과의 유불리로 먼저 나누고 기간
        대표 전체의 구성 비율대로 칸을 나눠 각 쪽 안에서 가능성 순으로 고른다
        (`asked_side.select_by_side`). `SAJU_ASKED_SIDE_ENABLED=false` 면 종전 규칙(주의운 최대
        2건 보장)이다.
        """
        scoped = sorted(
            (
                c for c in self.scored
                if _EVENT_DOMAIN.get(str(c.event_key)) == domain
                and self._yr_lo <= c.period[:4] <= self._yr_hi
            ),
            key=_CANDIDATE_RANK_KEY,
        )
        # 전역 경로와 같은 헬퍼로 시점 대표를 뽑는다 — 이전에는 여기만 `score` 로
        # 병합해 전역 경로와 기준이 달랐다(같은 판정을 두 곳에서 계산하던 drift).
        # 극성 예비분을 확보해야 하므로 상한을 넉넉히 주고 아래에서 n 으로 자른다.
        pool, groups = _period_representatives(scoped, max(n * 4, n), _CANDIDATE_RANK_KEY)
        self._domain_period_groups[domain] = groups
        # CDS-P1a 리포트 배선 — 기간 대표 pool 전량 competition rank(raw 기준, 표기 전용).
        _raws = [c.raw_total for c in pool]
        self._domain_rank[domain] = {
            str(c.period): (
                1 + sum(1 for v in _raws if v > c.raw_total),
                sum(1 for v in _raws if v == c.raw_total) > 1,
                len(pool),
            )
            for c in pool
        }
        salience = _CANDIDATE_RANK_KEY
        # 구성·배분의 모집단은 기간 대표 전체다(위 pool 은 n 에 따라 잘린 상위 시점).
        _all_reps, _ = _period_representatives(scoped, max(len(scoped), 1), salience)
        self._domain_pool[domain] = sorted(_all_reps, key=salience)
        if period_v2_config.ASKED_SIDE_ENABLED:
            # 묻는 쪽 가르기(2027-01-01) — 결과의 유불리로 먼저 나누고 각 쪽 안에서 가능성 순.
            # 칸은 기간 대표 전체의 구성 비율대로 나눈다(종전 '주의운 최대 2건'은 불리한 시기가
            # 더 많은 기간에도 둘만 실었다). 표시 순서는 종전대로 시점순.
            picked_side = select_by_side(
                self._domain_pool[domain], SIDE_OVERALL, n, self.side_of,
            )
            return sorted(picked_side, key=lambda c: c.period)
        cautions = sorted(
            (c for c in pool if str(c.polarity) == EventPolarity.NEGATIVE_OR_FORCED),
            key=salience,
        )
        others = sorted(
            (c for c in pool if str(c.polarity) != EventPolarity.NEGATIVE_OR_FORCED),
            key=salience,
        )
        reserve = min(2, len(cautions))
        picked = others[: max(0, n - reserve)] + cautions[:reserve]
        return sorted(picked, key=lambda c: c.period)

    def entry_month_candidates(self) -> list[EventCandidate]:
        """예측 창의 진입(취업·이직) 월 후보 전부 — 진입 시기 두 칸 배정의 입력.

        섹션에 실리는 기간 대표가 아니라 점수 하한(`SCORE_FLOOR`)을 넘는 월 후보 전체다. 배정이
        선별 순서에 좌우되지 않게 한다(채팅의 `entry_window_candidates` 와 같은 모집단 원칙).
        """
        return [
            c for c in self.scored
            if str(c.event_key) in _ENTRY_EVENT_KEYS
            and len(c.period) == 7
            and self._yr_lo <= c.period[:4] <= self._yr_hi
            and c.score >= SCORE_FLOOR
        ]

    def side_of(self, c: EventCandidate) -> str:
        """후보의 쪽(유리·불리·섞임) — 유불리 값에 그 기간 간지 역할 뉘앙스를 겹쳐 본다.

        채팅과 같은 판정(`asked_side.side_with_nuance`)이다. 천간 흉신으로 '계약·결실 불리'
        표지가 붙는 달을 '결과가 유리한 달'로 세지 않는다.
        """
        cat, _note, _review = candidate_semantics(
            c, self._ganji_by_label.get(str(c.period), ""), self.fav_map, self._day_master(),
        )
        return side_with_nuance(c, cat)

    def _day_master(self) -> str:
        """일간(한자) — 기둥이 없으면 빈 문자열."""
        return str(self.result.pillars.day_master) if self.result.pillars else ""

    def side_lines(self, domain: str, *, recommend: bool = False) -> list[str]:
        """[기간 구성]·[추천 시기] 줄 — 섹션 도메인의 기간 대표 전체로 센다(2027-01-01).

        채팅과 같은 공용 함수(`asked_side`)를 쓴다. 후보 줄에 실린 시기(상위 N개)가 아니라 그
        도메인의 기간 대표 전체로 세므로, 섹션에 실리지 않은 달도 구성에는 들어간다. 시기가
        하나뿐이면 구성을 말할 것이 없어 빈 목록이다. 서술 전용(점수·선별·판정 불변).

        Args:
            domain: 섹션 도메인.
            recommend: 추천 시기 줄(가능성이 높고 결과도 유리한 시기)을 함께 싣는가 — 시기를
                고르는 섹션(주목할 달)에만. 부담 사건만 있는 도메인(건강)에는 싣지 않는다.
        """
        if not period_v2_config.ASKED_SIDE_ENABLED:
            return []
        if domain not in self._domain_pool:
            self.domain_candidates(domain)
        pool = self._domain_pool.get(domain, [])
        comp = side_composition(pool, self.side_of)
        if comp is None:
            return []
        burden = bool(pool) and all(str(c.event_key) in BURDEN_EVENT_KEYS for c in pool)
        out = [composition_line(comp, burden=burden)]
        if recommend and not burden:
            rec = recommend_line(
                [c for c in pool if str(c.event_key) not in BURDEN_EVENT_KEYS],
                self._ganji_by_label, self.side_of,
            )
            if rec:
                out.append(rec)
        return out

    def month_overview_block(
        self, domain: str | None = None, *, notable_only: bool = False
    ) -> list[str]:
        """[월별 흐름] — 예측 창 각 해의 12개월 전체를 빠짐없이(반복 방지 — 연도별 그룹).

        domain 지정(테마 섹션) 시 대표 사건을 그 주제로 한정한다(운 품질 등급은 항상 표기).
        notable_only=True(Context Reduction 1단계 — 섹션 토큰 상한 초과 시): 다년 창에서 ★주목
        달만 남기고 헤더도 그에 맞춰 바꾼다(단년은 전체 유지).
        """
        overview = month_overview_lines(self.result, self.scored, domain, notable_only=notable_only)
        if not overview:
            return []
        # 기반 최고 달을 이름 박아 지목 — 그 달에 두드러진 사건이 없어도 누락되지 않게(채팅과 동일).
        lc = self.result.luck_cycles
        best = [p.label for p in (lc.monthly_luck if lc else []) if p.luck_label == "강한 용신운"]
        n_years = len({p.label[:4] for p in (lc.monthly_luck if lc else [])})
        scope = f"향후 {n_years}개 해의 각 12개월" if n_years > 1 else "이 해 12개월"
        callout = (
            f" 특히 {', '.join(best[:3])}은(는) '강한 용신운'이라 두드러진 사건이 없어도 "
            "기반이 가장 좋은 달이니 반드시 그렇게 짚을 것."
            if best
            else ""
        )
        if notable_only and n_years > 1:
            # 축소 단계 — 데이터에 ★주목 달만 담기므로 '모든 달' 지시를 '주목 달 중심'으로 바꾼다.
            intro = (
                f"[월별 흐름 — 예측 창이 길어({scope}) 지면 관계상 각 해의 ★주목 달(가장 "
                "좋은 달·주의할 달)만 추렸다(〈연도〉별로 묶음). 추려진 달을 한두 문장으로 짚되, "
            )
        else:
            intro = (
                f"[월별 흐름 — {scope} 전체(〈연도〉별로 묶음). 한두 강신호만 반복하지 말고 "
                "각 달을 한두 문장으로 고르게 짚되, 좋은 달·주의할 달·평범한 달을 모두 다룰 것. "
                "★주목 표시된 달은 더 자세히. "
            )
        header = intro + _MONTH_FLOW_GUIDE_TAIL + callout + "]"
        return [header, *overview]

    def year_spectrum_block(
        self, domain: str | None = None, *, notable_only: bool = False
    ) -> list[str]:
        """[연도별 흐름] — 예측 창 세운 전 연도를 빠짐없이('향후 N년 종합' 섹션 반복·편향 방지).

        domain 지정(테마 섹션) 시 대표 사건을 그 주제로 한정한다(운 품질 등급은 항상 표기).
        notable_only=True(Context Reduction 2단계): ★주목 해로만 좁힌다(월별 축소로도 부족할 때).
        """
        years = _forecast_years(self._spec, self.today)
        spectrum = year_spectrum_lines(
            self.result, self.scored, years, domain, notable_only=notable_only
        )
        if not spectrum:
            return []
        return [
            "[연도별 흐름 — 예측 창의 세운을 해마다 빠짐없이. 상위 몇 해만 반복하지 말고 "
            "좋은 해·주의할 해·평범한 해를 모두 짚을 것. ★주목 표시된 해는 더 자세히. "
            "좋은 해·주의할 해의 1차 기준은 사건 밀도가 아니라 세운 운 품질 등급〈…〉"
            "(길흉=용신/기신)이며, 각 해 기운의 활용·대비 방향을 곁들일 것. 좋은/주의 "
            "라벨은 표의 등급이 실제로 있는 해에만 — 없는 축을 만들어 넣지 말 것.]",
            *spectrum,
        ]

    def remaining_daewoon_checklist(self, *, scope: str = "remaining") -> list[str]:
        """[잔여/전수 대운 체크리스트] — 대운을 엔진이 나열해 조기 종료를 막는다.

        2026-08-13 데굴님 실사용 발견: 향후 대운 서술이 중간(65~75세 구간)에서 임의로
        끊겼다. scope="remaining"(F-13)은 현재 대운부터, scope="all"(F-07, 2026-11-07 총운
        개편 — 첫 대운부터 90세까지 전 대운 담당)은 표 전체(지남·현재·예정 표기 포함).
        """
        lc = self.result.luck_cycles
        if lc is None:
            return []
        cur = lc.current_daewoon_index
        if scope == "all":
            rows = list(lc.daewoon_table)
            head = "[대운 전수 체크리스트 — 첫 대운부터 표 끝까지"
        else:
            if cur is None:
                return []
            rows = [d for d in lc.daewoon_table if d.index >= cur]
            head = "[잔여 대운 체크리스트 — 현재 대운부터 표 끝까지"
        if not rows:
            return []

        def _tag(d) -> str:
            if cur is None:
                return ""
            return " 현재" if d.index == cur else (" 지남" if d.index < cur else " 예정")

        items = " · ".join(
            f"{d.ganji}({d.start_age}–{d.start_age + 9}세{_tag(d) if scope == 'all' else ''})"
            for d in rows
        )
        return [
            f"{head}, 아래 대운을 하나도 빠뜨리지 "
            f"말고 순서대로 모두 서술할 것(중간에 뭉뚱그려 끝내지 말 것): {items}]",
        ]

    def life_graph_block(self) -> list[str]:
        """[인생 그래프 데이터] — F-14 해설 근거(엔진 확정): 대운별 한 줄 + 마커 전체."""
        g = self.life_graph
        if g is None or not g.daewoons:
            return []
        lines = [
            "[인생 그래프 데이터 — 엔진 확정값. 화면의 그래프와 같은 값이므로 숫자·연도·간지를 "
            "바꾸거나 새로 만들지 말 것. 대운별 한 줄 뒤에 주요 이벤트 마커(인연·결혼·취업·이직·"
            "이사·재물 유입·건강 위기·금전 위기 — 품질 게이트 통과분, 대운당 최대 "
            f"{PER_DAEWOON_CAP}, 종류별 최고 후보 우선 배정)가 온다. 오늘은 "
            f"{self.today.year}년 — [지남] 표식이 붙은 해는 이미 지난 해이므로 '내년·다가올·"
            "앞으로'로 쓰지 말고 회고형으로, [올해]는 진행형, [예정]만 앞으로의 창으로 쓸 것. 결혼 "
            "마커의 메모 '운의 결 주의'는 결혼 불가가 아니라 '시기는 열리나 운이 유리하지 않음 → "
            "숙고·궁합 확인'으로 쓸 것]",
            *daewoon_summary_lines(g),
            "",
            *trend_lines(g),  # 흐름 = 운 점수와 12운성 높이의 평균(2026-12-17)
        ]
        markers = marker_lines(g)
        if markers:
            lines += ["", "주요 이벤트 마커(연도·만 나이·세운 간지·종류·결·점수):", *markers]
        else:
            lines.append(
                "주요 이벤트 마커: 게이트를 넘는 후보 없음(빈 시기를 '아무 일 없음'으로 단정 금지)"
            )
        # 앞으로의 긍정 창(2026-11-07 데굴님 "좀 더 희망을 주는 내용") — 해설이 가장 가까운 창부터.
        windows = positive_window_lines(g)
        if windows:
            lines += ["", *windows]
        return lines

    def life_summary_block(self) -> list[str]:
        """[대운별 주요 이벤트 정리] + [대운별 페이지 요약] — F-14b 통합 근거(2026-11-07).

        마커는 그래프와 같은 엔진값, 페이지 요약은 앞서 생성된 대운별 상세 본문의 첫 두 문장
        (`section_texts` — dry-run 에서는 비어 있어 안내 문구만). 인생 단계 경계는
        `time_parser.LIFE_STAGE_AGE_RANGES`(초년 0~25 / 청년 26~50 / 중년 51~75 / 말년 76~100).
        """
        from saju_engines.time_parser import LIFE_STAGE_AGE_RANGES

        g = self.life_graph
        if g is None or not g.daewoons:
            return []
        stages = " / ".join(
            f"{name}({lo}–{hi}세)" for name, (lo, hi) in LIFE_STAGE_AGE_RANGES.items()
            if name != "평생"
        )
        lines = [
            "[대운별 주요 이벤트 정리 — 엔진 확정값(그래프 마커와 동일). 대운마다 마커를 그대로 "
            f"쓰고 새 연도·사건을 만들지 말 것. 인생 단계 경계: {stages}]",
        ]
        for d in g.daewoons:
            lines += [
                f"- {d.ganji} 대운 {d.start_age}–{d.end_age}세({d.start_year}–{d.end_year}년)"
                f" 〈{d.label or '역할 미상'}〉 [{_STATUS_KO.get(d.status, '')}]",
                *[f"  {ln[2:]}" for ln in marker_lines(g, d.index)],
            ]
        # 앞으로의 긍정 창 — 종합이 "가장 가까운 창"을 먼저 쓰게(늦은 마커만 남기는 문제 보완).
        windows = positive_window_lines(g)
        if windows:
            lines += ["", *windows]
        pages = [
            (sid, self.section_texts[sid])
            for sid in sorted(self.decade_index, key=lambda k: self.decade_index[k])
            if self.section_texts.get(sid)
        ]
        lines.append("")
        if pages:
            lines.append(
                "[대운별 페이지 요약 — 앞서 생성된 대운별 상세 본문의 첫 두 문장. 이 결론과 "
                "어긋나는 서술을 만들지 말 것]"
            )
            for sid, text in pages:
                win = self.decade_windows.get(sid)
                label = (
                    f"{_ganji_ko(win[2])} 대운({win[3]}–{win[3] + 9}세)" if win else sid
                )
                lines.append(f"- {label}: {_first_sentences(text, 2)}")
        else:
            lines.append(
                "[대운별 페이지 요약 — 생성 전(미리보기)이라 본문 요약 없음. 위 마커 정리만으로 "
                "서술]"
            )
        return lines

    def record_section_text(self, sid: str, text: str) -> None:
        """생성된 섹션 본문 기록 — 인생 흐름 종합(F-14b)·요약 카드가 앞 페이지 산출을 받는 통로."""
        if text:
            self.section_texts[sid] = text

    def lifetime_table_block(self) -> list[str]:
        """[생애 변곡점 연표] — 출생~90세 연 단위 스캔의 선별 표(F-14 골격, docs/10 3-1).

        각 행 = 연도·만 나이·세운 간지·도메인 라벨·길흉 결·대표 사건·점수. 간지·점수는
        엔진 산출값 그대로(allowed_ganji/scores에 합류돼 검사 2·3과 정합).
        """
        if not self.lifetime_rows or self.lifetime_window is None:
            return []
        lo, _hi = self.lifetime_window
        rows = []
        for y, c in self.lifetime_rows:
            ganji = self._lifetime_year_ganji.get(y, "")
            domain = _LIFETIME_DOMAIN_KO.get(
                _EVENT_DOMAIN.get(str(c.event_key), ""), "종합"
            )
            tone = _LIFETIME_TONE_KO.get(overview_cluster_key(c)[1], "혼합")
            era = "과거" if y < self.today.year else ("올해" if y == self.today.year else "미래")
            rows.append(
                f"- {y}년(만 {y - lo}세, {_ganji_ko(ganji)}, {era}) "
                f"[{domain}·{tone}] {event_ko(c.event_key)} {c.score}점"
            )
        return [
            "[생애 변곡점 연표 — 출생–90세 연 단위 스캔에서 선별된 변곡 후보. 이 표가 이 "
            "섹션의 골격이다. 과거 연도는 회고·적중 확인 유도(단정 금지), 미래 연도는 "
            "사건명을 그대로 쓰되 '…할 수 있는 해'로(확정 어미만 금지). 표에 없는 해를 "
            "'아무 일 없는 해'로 단정하지 말 것.]",
            *rows,
        ]

    def lifetime_domain_lines(
        self,
        domain: str,
        n: int = 5,
        event_keys: set[str] | None = None,
        label: str | None = None,
    ) -> list[str]:
        """해당 도메인의 생애 변곡 후보 — 도메인 섹션의 장기(근접 5년 밖) 연동(docs/10 3장).

        전역 연표 선별(20행)이 아니라 **도메인 풀에서 직접 선별**한다 — 전역 표에서
        밀린 도메인이라도 자기 섹션에서는 생애 흐름을 갖도록(모든 도메인 섹션이 26~31년
        5년 창만 반복하던 결함 교정, 2026-08-13). 같은 lifetime_pool 원천이라 F-14와
        수치가 어긋나지 않는다. 해당 도메인 후보가 없으면 빈 목록(무언급).

        Args:
            domain: 이벤트 도메인. n: 행 상한. event_keys: 사건 키 추가 필터
                (예: 자녀 섹션=CHILDBIRTH만). label: 헤더 라벨 오버라이드.
        """
        if not self.lifetime_pool or self.lifetime_window is None:
            return []
        lo, hi = self.lifetime_window
        pool = [
            c
            for c in self.lifetime_pool
            if _EVENT_DOMAIN.get(str(c.event_key), "") == domain
            and (event_keys is None or str(c.event_key) in event_keys)
        ]
        years = select_lifetime_years(
            pool, lo, hi, max_rows=n, per_decade_cap=2, per_cluster_cap=PER_CLUSTER_CAP
        )
        best: dict[int, EventCandidate] = {}
        for c in pool:
            _y = int(c.period)
            if _y in set(years) and (_y not in best or c.score > best[_y].score):
                best[_y] = c
        rows = []
        for y in years:
            cand = best.get(y)
            if cand is None:
                continue
            ganji = self._lifetime_year_ganji.get(y, "")
            tone = _LIFETIME_TONE_KO.get(overview_cluster_key(cand)[1], "혼합")
            rows.append(
                f"- {y}년(만 {y - lo}세, {_ganji_ko(ganji)}) [{tone}] "
                f"{event_ko(cand.event_key)} {cand.score}점"
            )
        if not rows:
            return []
        head = label or _LIFETIME_DOMAIN_KO.get(domain, domain)
        return [
            f"[생애 {head} 변곡 후보 — 근접 5년 밖의 장기 흐름 참고(생애 변곡점 연표와 "
            "같은 스캔). 과거는 회고로, 미래는 활성화 창으로만 짚고, 가까운 5년만 "
            "반복하지 말 것.]",
            *rows,
        ]

    def month_slice_block(
        self, months: set[str], scope_label: str, domain: str | None = None
    ) -> list[str]:
        """[월별 흐름 — 구간] — 분할 페이지(한해 상·하반기, 테마 연도별 상세)의 달 표.

        month_overview_lines에 구간 필터를 걸어 그 페이지의 달만 빠짐없이 제공한다
        (2026-08-13 확정 — 특정 달·해 반복 대신 페이지 분리로 전 구간 상세 서술).
        """
        overview = month_overview_lines(
            self.result, self.scored, domain, months_filter=months
        )
        if not overview:
            return []
        lc = self.result.luck_cycles
        best = [
            p.label
            for p in (lc.monthly_luck if lc else [])
            if p.label in months and p.luck_label == "강한 용신운"
        ]
        callout = (
            f" 특히 {', '.join(best[:3])}은(는) '강한 용신운'이라 두드러진 사건이 없어도 "
            "기반이 가장 좋은 달이니 반드시 그렇게 짚을 것."
            if best
            else ""
        )
        block = [
            f"[월별 흐름 — {scope_label}. 아래 각 달을 하나도 빠뜨리지 말고 서술할 것 — "
            "좋은 달·주의할 달의 1차 기준은 사건 밀도가 아니라 운 품질 등급〈…〉"
            f"(길흉=용신/기신).{callout}]",
            *overview,
        ]
        _rep = self._repetition_month_lines(months)
        if _rep:
            block += ["", *_rep]
        if domain == "relationship" and not self.non_romantic_pair:
            # 연애 운의 결(2026-10-27, 채팅 월별 표 패리티) — 관계 사건이 '가능성이 높습니다'(70)
            # 이상인 달만(하한 40은 관계 변화가 거의 매달 넘어 12달 전부가 붙었다 — 재검토).
            _love = self._love_note_lines([
                c for c in self.scored
                if str(c.period) in months and c.score >= PERIOD_OTHER_SIGNAL_MIN
            ])
            if _love:
                block += ["", *_love]
        return block

    # ── 상대 운 표(궁합 모드, 2026-10-15) — 본인 표와 같은 형식, 머리줄로 주체를 명시 ──
    def pair_subject_header(self, partner: bool) -> str:
        """두 사람 표의 주체 머리줄 — 어느 표가 누구 기준인지 LLM 이 혼동하지 않게."""
        if partner:
            return f"[아래 표는 상대({self.partner_label}) 기준]"
        return f"[아래 표는 본인({self.self_label}) 기준]"

    def wealth_form_block(self, n: int = 8) -> list[str]:
        """[재물 입출 형태] — 재물 도메인 후보(상위 n)에 '들어오거나 나가는 방식' 통설 후보를 붙인다
        (2026-11-07 데굴님 "금전운도 들어오거나 나가는 방식이 중요"). 동반 후보는 전체 점수화
        목록."""
        from saju_engines.wealth_flow_forms import wealth_form_lines

        cands = self.domain_candidates("wealth", n)
        if not cands:
            return []
        return wealth_form_lines(cands, self.scored)

    def partner_marriage_window_block(self, *, limit: int = 5) -> list[str]:
        """[상대 결혼·인연 신호 창] — 궁합 리포트에서 상대 명식의 결혼·새 인연 후보 연도(오늘 이후,
        게이트 55 이상, 주의 방향 제외). 채팅 궁합과 같은 헬퍼(`marriage_windows`, 2026-11-07)."""
        if self.partner_result is None or self.partner_scored is None:
            return []
        return marriage_window_lines(
            self.partner_label, self.partner_scored, self.today.year, limit=limit,
        )

    def partner_year_spectrum_block(
        self, domain: str | None = None, *, notable_only: bool = False
    ) -> list[str]:
        """[상대 — 연도별 흐름] — 본인 year_spectrum_block 과 같은 연도·축소 단계."""
        if self.partner_result is None or self.partner_scored is None:
            return []
        years = _forecast_years(self._spec, self.today)
        spectrum = year_spectrum_lines(
            self.partner_result, self.partner_scored, years, domain, notable_only=notable_only
        )
        if not spectrum:
            return []
        return [
            self.pair_subject_header(partner=True),
            "[연도별 흐름 — 상대의 세운을 해마다. 본인 표와 같은 해를 나란히 읽을 것.]",
            *spectrum,
        ]

    def partner_month_overview_block(
        self, domain: str | None = None, *, notable_only: bool = False
    ) -> list[str]:
        """[상대 — 월별 흐름] — 본인 month_overview_block 과 같은 창·축소 단계."""
        if self.partner_result is None or self.partner_scored is None:
            return []
        overview = month_overview_lines(
            self.partner_result, self.partner_scored, domain, notable_only=notable_only
        )
        if not overview:
            return []
        return [
            self.pair_subject_header(partner=True),
            "[월별 흐름 — 상대의 각 달(〈연도〉별로 묶음). 본인 표와 같은 달을 나란히 읽을 것.]",
            *overview,
        ]

    def partner_month_slice_block(
        self, months: set[str], scope_label: str, domain: str | None = None
    ) -> list[str]:
        """[상대 — 월별 흐름 구간] — 연도별 상세 페이지의 상대 달 표(본인 표와 같은 구간)."""
        if self.partner_result is None or self.partner_scored is None:
            return []
        overview = month_overview_lines(
            self.partner_result, self.partner_scored, domain, months_filter=months
        )
        if not overview:
            return []
        return [
            self.pair_subject_header(partner=True),
            f"[월별 흐름 — 상대, {scope_label}. 본인 표와 같은 달을 나란히 읽을 것.]",
            *overview,
        ]

    def partner_year_row_lines(self, year: int, domain: str | None = None) -> list[str]:
        """[이 해 세운 — 상대] — 연도별 상세 페이지 배경 행(본인 행과 같은 해)."""
        if self.partner_result is None or self.partner_scored is None:
            return []
        rows = year_spectrum_lines(self.partner_result, self.partner_scored, [year], domain)
        if not rows:
            return []
        return [f"[이 해 세운 — 상대({self.partner_label}), {year}년]", *rows]

    def decade_detail_block(self, sid: str) -> list[str]:
        """[십년 세운 흐름] — 십년 풀이 하위 페이지(F-14-D*)의 데이터 블록(docs/10 3-1).

        그 대운 10년의 세운 전 연도를 빠짐없이(간지·운 품질 등급·대표 사건) 제공한다 —
        year_spectrum_lines 재사용(전 생애 병합 결과 + 생애 후보 풀).
        """
        win = self.decade_windows.get(sid)
        if win is None or self._lifetime_result is None:
            return []
        y0, y1, ganji, age = win
        lines: list[str] = []
        lc = self.result.luck_cycles
        dw = (
            next((d for d in lc.daewoon_table if d.start_age == age), None)
            if lc is not None
            else None
        )
        if dw is not None:
            _cur = lc.current_daewoon_index if lc is not None else None
            tag = ""
            if _cur is not None:
                tag = (
                    " ← 현재 대운(오늘 포함, 엔진 판정)"
                    if dw.index == _cur
                    else (" [지남]" if dw.index < _cur else " [예정]")
                )
                # 정확한 교운일과 어긋나는 구간 표기(2026-12-11) — 채팅 간지달력과 같은 문구.
                tag += _jiao_transition_note(
                    "현재" if dw.index == _cur else ("지남" if dw.index < _cur else "예정"),
                    _jiao_date_of(self.result, dw.approx_start_date).isoformat(), self.today,
                )
            # 대운 역할 라벨(2026-10-29 대운 강의 — '원국을 받쳐 주는 대운인가'가 핵심인데 채팅과
            # 달리 이 페이지에만 빠져 있던 결함). 엔진 luck_label 그대로.
            role = f" · 역할: {dw.luck_label}" if dw.luck_label else ""
            lines.append(
                f"[이 페이지의 대운] {dw.ganji}(천간 {dw.stem}={dw.stem_ten_god}/지지 "
                f"{dw.branch}={dw.branch_ten_god}) {y0}-{y1}년, {age}-{age + 9}세{role}{tag}"
            )
            # 배우자성 대운(2026-11-07) — 남=재성·여=관성이 대운 글자에 있으면 '결혼·이성 인연이
            # 본격 거론되는 10년'(통설) 라벨. 서술 전용·점수 무관.
            _pg = PARTNER_STAR_GODS.get(
                str((self.result.input_summary or {}).get("gender") or ""), frozenset()
            )
            _pstar = {str(dw.stem_ten_god or ""), str(dw.branch_ten_god or "")} & _pg
            if _pstar:
                lines.append(
                    f"[배우자성 대운] 대운에 배우자성({'·'.join(sorted(_pstar))})이 들어와 "
                    "결혼·이성 인연이 본격 거론되는 10년으로 보는 통설 — 이 대운 안의 인연·결혼 "
                    "창을 적극 탐색할 시기로 안내할 것(확정 금지, 운의 결은 별도 축)"
                )
            # 총운 개편(2026-11-07) — 과거/현재/미래 대운별 서술 계약을 데이터 줄로 고정.
            if _cur is not None:
                if dw.index < _cur:
                    lines.append(
                        "[서술 계약] 지난 대운 — 각 해를 '이런 흐름이 지나갔을 시기'로 회고하며 "
                        "적중 확인을 유도할 것(단정 금지). 미래형 어미 금지."
                    )
                elif dw.index == _cur:
                    lines.append(
                        f"[서술 계약] 현재 대운 — 오늘은 {self.today.year}년이다. [지남] 표식 해"
                        f"({y0}–{self.today.year - 1}년)는 이미 지난 해라 '내년·다가올·앞으로 "
                        "찾아올'로 쓰지 말고 회고형으로, [올해]는 진행형, [예정] 해만 활성화 "
                        "창으로."
                    )
                else:
                    lines.append(
                        "[서술 계약] 예정 대운 — 활성화 창(사건명은 그대로, 확정 어미만 금지)."
                    )
            # 이 대운의 그래프 마커(엔진 확정) — 그림·종합·요약 카드와 같은 값.
            _di = self.decade_index.get(sid)
            if self.life_graph is not None and _di is not None:
                _mk = marker_lines(self.life_graph, _di)
                lines.append(
                    "[이 대운의 주요 이벤트 후보 — 그래프 마커(엔진 확정, 결혼·취업·이직·이사·건강 "
                    "위기·금전 위기). 이 해들을 중심으로 서술하되 연도·종류를 바꾸지 말 것]"
                )
                lines += _mk if _mk else [
                    "- 게이트를 넘는 마커 없음(빈 대운을 '아무 일 없음'으로 단정 금지)"
                ]
            # 재성 대운 받을 준비 — 앞 대운 끝 해와 겹치지 않게 이 대운 안쪽 해(y0+1)로 고정.
            lines += daewoon_readiness_lines(self.result, y0 + 1, y0 + 1)
            # 재물이 자리 잡는 대운(2026-12-01) — 이 대운 지지가 정재를 길러 내는 글자일 때.
            lines += wealth_growth_daewoon_lines(self.result, y0 + 1, y0 + 1)
            # 재물 창고(2026-12-10) — 이 대운이 재물 창고를 건드릴 때(기간 줄은 싣지 않는다).
            lines += wealth_storage_daewoon_lines(self.result, dw.ganji)
            # 대운과 나이대(2026-12-02) — 이 대운이 공부·일자리·아이 기르기 나이와 겹칠 때.
            lines += daewoon_life_stage_lines(self.result, y0 + 1, y0 + 1)
            # 대운 활동 방향(2026-12-17) — 이 대운의 12운성(밖·안)과 운의 결, 그 위의 세운 십 해.
            # 첫 대운 페이지는 출생부터 담지만 블록은 이 대운의 해만 본다.
            lines += daewoon_motion_lines(
                self.result, max(y0, dw.approx_start_date.year), y1,
                max_years=MOTION_BLOCK_DECADE_YEARS,
            )
            lines += daewoon_turn_lines(self.result, y0, y1)  # 교운 방향(2026-10-29 길흉 강의)
            # 대운 천간 오행 구간(2026-12-28) — 이 대운이 큰 경계·작은 경계로 들어서는 대운일 때
            # 한 줄.
            if period_v2_config.STEM_PHASE_LAYER_ENABLED:
                _entry = stem_phase_entry_line(self.result, dw.ganji)
                if _entry:
                    lines.append(_entry)
            # 전환이 드러나기 쉬운 해(2026-12-11 대운 변화 강의) — 이 대운 앞뒤 교운의 가중이 닿는
            # 해 가운데 연 단위 전환성 사건 신호가 가장 강한 해(생애 후보 풀 = 그래프와 같은 출처).
            lines += _shift_year_lines(self.result, y0, y1, [
                _YearSignal(
                    year=int(c.period), ganji=self._lifetime_year_ganji.get(int(c.period), ""),
                    event_key=str(c.event_key), event_label=event_ko(c.event_key),
                    strength=float(c.raw_total or c.score),
                )
                for c in self.lifetime_pool
                if len(c.period) == 4 and c.period.isdigit()
            ])
            lines += self.decade_structure_lines(y0, y1, dw.ganji)
            lines += self.decade_role_lines(y0, y1, dw.ganji)
        rows = [
            # 시제 표식(2026-11-07) — 행 머리 'YYYY년' 뒤에 [지남]/[올해]/[예정].
            (ln[:5] + when_tag(int(ln[:4]), self.today.year) + ln[5:])
            if ln[:4].isdigit() and ln[4:5] == "년" else ln
            for ln in year_spectrum_lines(
                self._lifetime_result, self.lifetime_pool, list(range(y0, y1 + 1))
            )
        ]
        if rows:
            lines += [
                "",
                f"[십년 세운 흐름 — {y0}–{y1}년. 아래 각 해를 하나도 빠뜨리지 말고 짚을 것"
                "(좋은 해·주의할 해·평범한 해 모두). 좋은/주의 판단의 1차 기준은 운 품질 "
                "등급〈…〉(길흉=용신/기신) — 등급이 없는 축의 해를 만들어 넣지 말 것]",
                *rows,
            ]
        return lines

    # ── 구조 해석 블록(누출 안전) — 포맷은 structural_context 단일 소스에 위임. ──
    def wealth_capacity_block(self) -> list[str]:
        """[원국 횡재 그릇] — structural_context.wealth_capacity_lines 위임(재물 섹션 전용).

        재성 오행의 용희기구한 역할을 병기한다(2026-10-08 — 기·구신 재성 미화 차단).
        """
        from saju_engines.event_scoring import favorability_map

        role = favorability_map(self.result).get(self.wealth_capacity.wealth_element)
        # 재물 강의 3편(2026-10-29) — 재물 그릇 4분류·부재 경로·관점(원국 분류 해설, 판정 아님).
        return wealth_capacity_lines(self.wealth_capacity, role) + wealth_vessel_lines(self.result)

    def activity_remedy_block(self) -> list[str]:
        """[활동 키워드]+[개운 행동] — 용신·희신/기신·구신·원국 신살 기준 결정론 선별.

        상담 사례 파생 P1·P2(doc/v2_2/cases/1980_1122_job_report_case.md §5). 사전은
        reviewed:false 초안이라 서술 재료로만 쓰며 점수·판정에 개입하지 않는다(원칙 5).
        확정 용신 오버라이드는 self.summary에 이미 반영돼 있어 그대로 따른다.
        """
        ug = self.summary.useful_gods
        favorable = [(el, "용신") for el in ug.yongsin] + [(el, "희신") for el in ug.heesin]
        cautious = [(el, "기신") for el in ug.gisin] + [(el, "구신") for el in ug.gusin]
        natal_sinsal: set[str] = set()
        extras = self.result.traditional_extras
        if extras is not None and extras.sinsal is not None:
            for names in extras.sinsal.summary.model_dump().values():
                if isinstance(names, list):
                    natal_sinsal.update(str(n) for n in names)
        keyword_block = activity_keyword_lines(
            favorable, cautious, natal_sinsal, _activity_keyword_map()
        )
        _fa = self.result.force_analysis
        remedy_block = remedy_action_lines(
            [el for el, _ in favorable], _remedy_action_map(),
            excess_elements=list(_fa.five_elements.excessive_elements) if _fa else None,
        )
        if not keyword_block and not remedy_block:
            return []
        out = [*keyword_block]
        if remedy_block:
            if out:
                out.append("")
            out += remedy_block
        return out

    def marriage_resource_block(self) -> list[str]:
        """[결혼·자산 자원 구조] — structural_context 위임(성별 인지·중립).

        MT6 혼기 static prior를 함께 첨부(활성 프로파일 off면 빈 줄 — 출력 불변).
        """
        # 이별운 강의 원국 분류 해설(2026-10-29) — 무인성·정인 약함(판정 아님, 관계 섹션 전용 블록).
        return (
            marriage_resource_lines(self.marriage_resource)
            + marriage_age_prior_lines(self.result)
            + love_separation_natal_lines(self.result)
            + relationship_tendency_lines(self.result)  # 관계 결(2026-10-29 관계 강의)
        )

    def selection_block(self, domain: str) -> list[str]:
        """[선발·배치 보조] — 추첨·선발형(청약·발령·학교 배정) 조건부 블록(방안 2).

        목차 불변(원칙 10) — 신규 섹션이 아니라 기존 운 신호 섹션에 부착한다.
        기관·자격 신호가 작동 수준(notable)일 때만 표면화하고, 미해당이면 빈 목록 —
        '해당될 때만 언급, 아니면 무언급'(외적 인상 신호 관행, 2026-07-14 데굴님 확정).
        """
        from saju_engines.selection_allocation import selection_report_lines

        return selection_report_lines(self.result, domain)

    def external_impression_block(self) -> list[str]:
        """[외적 인상·분위기 구조] — 인상·표현매력·관계적 끌림 보조(미모 단정 아님).

        리포트는 질문 intent가 없으므로 관계 챕터 배치 자체를 노출 근거로 보고 합성 RELATIONSHIP
        intent로 동일 게이트 함수를 호출한다(정책 단일 소스). band=none(미해당)이면 빈 목록 —
        '예쁜 경우에만 언급, 아니면 무언급' 보장. 성별 미상(confidence=low)은 strong일 때만 노출.
        """
        from saju_engines.external_impression import analyze_external_impression

        intent = IntentJson(
            intent_id="report_impression",
            query_type=QueryType.DOMAIN_ANALYSIS,
            domain=Domain.RELATIONSHIP,
        )
        return external_impression_lines(analyze_external_impression(self.result), intent)

    def _dohwa(self) -> tuple[list[str], list[str]]:
        """도화 구조 블록과 노출 문구 키 — 관계 챕터 배치가 노출 근거(합성 RELATIONSHIP intent)."""
        from saju_engines.dohwa import analyze_dohwa

        intent = IntentJson(
            intent_id="report_dohwa",
            query_type=QueryType.DOMAIN_ANALYSIS,
            domain=Domain.RELATIONSHIP,
        )
        return dohwa_structure_lines(analyze_dohwa(self.result), intent)

    def dohwa_block(self) -> list[str]:
        """[도화 구조] — 진도화(자리·기준·십성군)·월담도화·사정지(가도화) 보조 자료."""
        return self._dohwa()[0]

    def dohwa_keys(self) -> list[str]:
        """도화 블록에 실린 해석 문구 키(노출 원장 로그용)."""
        return self._dohwa()[1]

    def health_vulnerability_block(self) -> list[str]:
        """[원국 건강 취약 구조 + 관리 권장 시기] — structural_context 위임(의료 면책)."""
        lines = health_lines(self.result, self.health_vulnerability, self.today.year)
        # 오행 상태별 몸의 신호(2026-12-18) — 장부 대응 / 과다·부족 오행의 몸 신호 / 운에서의 자극.
        if period_v2_config.HEALTH_ELEMENT_SIGNS_ENABLED:
            lines += element_sign_lines(self.result, self.today, getattr(self, "fav_map", None))
        return lines

    def wealth_status_block(self) -> list[str]:
        """[부/귀 지향] — structural_context 위임(영문·점수 비노출)."""
        return wealth_status_lines(self.wealth_status_lean)

    def _relocation_ctx(self, spec: ReportSpec) -> dict[str, Any]:
        """이사 M10 컨텍스트(이유분류 + 방위 적합 + 월별 이동운/충돌) — 리포트 1회 캐시.

        리포트는 EventEngineV2를 쓰지만 M10은 LuckComposite가 필요하므로 대상의 YEAR/MONTH
        컴포짓을 별도 산출해 RelocationResolver를 재사용한다(spec에 동반자 있으면 그룹 집계).
        일자 택일(DAY)은 리포트 미포함 — move_dates 대신 방위·월별 흐름을 surface한다.
        실패·신호 약함이면 빈 컨텍스트(이사 테마라도 리포트가 깨지지 않게 — 규칙11 폴백).
        """
        cache = getattr(self, "_reloc_cache", None)
        if cache is not None:
            return cache
        ctx: dict[str, Any] = {
            "profiles": [],
            "directions": {},
            "monthly": {},
            "conflicts": [],
        }
        try:
            from saju_engines.precompute import CompositeBuilder
            from saju_engines.relocation import RelocationResolver
            from saju_shared_types.precompute import CompositeLevel
            from saju_shared_types.relocation import RelocationPeriod, RelocationQuery

            comps = CompositeBuilder(_DICTS).build(
                self.result,
                "report",
                "1.0.0",
                f"{self.today.isoformat()}T00:00:00+00:00",
                levels={CompositeLevel.YEAR, CompositeLevel.MONTH},
            )
            anchor = spec.period.start[:4]
            subject = spec.subjects[0]
            yongsin = (
                self.summary.useful_gods.yongsin[0] if self.summary.useful_gods.yongsin else "土"
            )
            resolver = RelocationResolver(_DICTS)
            result = resolver.resolve(
                RelocationQuery(
                    group_subjects=[subject],
                    period=RelocationPeriod(start=f"{anchor}-01", end=f"{anchor}-12"),
                    current_location="미지정",
                ),
                {subject.label: comps},
                {subject.label: yongsin},
            )
            # 유형 분류(세운·대운 천간 십성)는 후보월 게이팅과 무관하게 항상 산출한다 —
            # 천간 십성은 '이사 유형'을, 지지 합충은 '실제 발생'을 판단(사용자 스펙 2·4장).
            # 연간/테마 리포트는 월 발동축 없이 세운+대운만으로 분류(month_key=None).
            ctx["profiles"] = resolver.classify_reasons(comps, anchor, None)
            ctx["monthly"] = result.group_summary.monthly_scores
            ctx["conflicts"] = result.group_summary.conflicts
            ctx["directions"] = resolver.direction_fit({subject.label: yongsin})
        except Exception:  # noqa: BLE001 — 이사 분석 실패가 리포트를 막지 않도록
            pass
        self._reloc_cache = ctx
        return ctx

    def relocation_reason_block(self, spec: ReportSpec) -> list[str]:
        """[이사의 이유·집 성격] — 십성 분류(천간=명분/지지=현장). 라벨을 일상어로 풀어 서술."""
        profiles = self._relocation_ctx(spec)["profiles"]
        if not profiles:
            return [
                "[이사 이유·집 성격 — 이번 기간 뚜렷한 이동 십성 신호가 약함. "
                "일반적 이동·정착 성향으로 서술하고 단정하지 말 것]"
            ]
        lines = [
            "[이사의 이유·집 성격 — 십성 분류. 천간=명분(이유)/지지=현장(집·지역). "
            "아래 라벨을 일상어로 풀어 서술하고 단정 표현은 금지]"
        ]
        for p in profiles:
            lines.append(
                f"- {p.source} {p.ten_god} → {p.type}: 이유 {'·'.join(p.move_reason)} / "
                f"집·지역 {'·'.join(p.property_tendency)}"
            )
        return lines

    def relocation_risk_block(self, spec: ReportSpec) -> list[str]:
        """[리스크·계약 전 체크리스트] — 십성별 리스크와 점검 항목. 공포 조장 없이 점검 안내."""
        profiles = self._relocation_ctx(spec)["profiles"]
        if not profiles:
            return [
                "[리스크·체크리스트 — 일반 이사 점검(등기부·계약 조건·실거주·하자 확인)으로 "
                "안내하고 공포를 조장하지 말 것]"
            ]
        lines = [
            "[리스크·계약 전 체크리스트 — 십성별. 겁주지 말고 "
            "'확인하면 안심되는' 점검 항목으로 안내]"
        ]
        for p in profiles:
            lines.append(
                f"- {p.ten_god}({p.type}, 리스크 {p.risk_level}): 주의 {'·'.join(p.risk)} / "
                f"확인 {'·'.join(p.required_checks)} / 핵심 질문 {p.main_question}"
            )
        return lines

    def relocation_year_block(self, spec: ReportSpec) -> list[str]:
        """[올해 이사·이동의 성격] — 연간 총운(Y-04)용 세운·대운 천간 십성 이사 유형 간결 surface.

        '올해 이사를 한다면 어떤 결의 이사인가'를 세운 천간(대표)·대운 천간(장기 배경) 십성으로
        분류한다(사용자 스펙 1·3장). 실제 이사 발생 여부는 별개이며 단정 표현 금지(절대원칙 3).
        신호 약하면 빈 줄(연간 리포트라 폴백 강제 안 함 — 이사 주제가 아닐 수 있음).
        """
        profiles = [
            p
            for p in self._relocation_ctx(spec)["profiles"]
            if p.source.startswith(("세운", "대운"))
        ]
        if not profiles:
            return []
        lines = [
            "[올해 이사·이동의 성격 — 세운 천간(올해 대표)·대운 천간(장기 배경) 십성. "
            "이사를 한다면 이런 결이라는 유형 분류일 뿐, 실제 이사 여부 단정은 금지]"
        ]
        for p in profiles:
            lines.append(
                f"- {p.source} {p.ten_god} → {p.type}: 이유 {'·'.join(p.move_reason[:3])} / "
                f"집·지역 {'·'.join(p.property_tendency[:2])}"
            )
        return lines

    def relocation_direction_block(self, spec: ReportSpec) -> list[str]:
        """[방위 적합] — 용신 기준 8방위 적합도(M10). 단정 말고 '유리/무난' 참고로 안내."""
        directions = self._relocation_ctx(spec)["directions"]
        if not directions:
            return []
        top = sorted(directions.items(), key=lambda x: -x[1])
        favorable = [d for d, f in top if f >= 1.0] or [d for d, _ in top[:2]]
        return [
            "[방위 적합 — 용신 기준(참고). 당위적 단정 금지, '유리한 방위' 참고로 녹일 것]",
            f"유리한 방위: {', '.join(favorable)}",
        ]

    def relocation_flow_block(self, spec: ReportSpec) -> list[str]:
        """[그룹 월별 이동운 흐름] — 월별 이동운 점수와 구성원 충돌 월(M10 group_summary)."""
        ctx = self._relocation_ctx(spec)
        monthly, conflicts = ctx["monthly"], ctx["conflicts"]
        if not monthly:
            return []
        ranked = sorted(monthly.items(), key=lambda x: -x[1])[:4]
        flow = ", ".join(f"{m}({'+' if s >= 0 else ''}{round(s, 2)})" for m, s in ranked)
        lines = [
            "[월별 이동운 흐름 — 점수 높을수록 이동 에너지가 강한 달(참고). 발생≠결과]",
            f"이동운이 두드러지는 달: {flow}",
        ]
        if conflicts:
            lines.append(f"구성원 이동운이 엇갈리는 달: {', '.join(conflicts)}")
        return lines

    def simple_year_lines(
        self, year: int, ganji: str, *, axis: str | None = None, span: bool = True,
        conditions: bool = True, role_hint: str | None = None,
    ) -> list[str]:
        """[단식 참고] 연 문단 + 사용 규칙(+ 조건 줄) — 한해 Y-04·테마 연도별 상세 공용.

        채팅 연 총운과 같은 함수·같은 규칙이다(docs/17 §26-3·§31). 대상 연도가 이미 끝난 해면
        과거형 문단(기간 끝 12/31 < 오늘 — 2026-11-10 점검: 채팅만 고치고 이 입구를 놓쳤다).

        Args:
            year: 대상 세운 연도.
            ganji: 그 해 세운 간지.
            axis: 테마 영역(`simple_reading.THEME_AXIS` 값, docs/17 §39-2) — 테마 연도별 상세
                페이지는 일반 흐름 문장 대신 그 영역의 십성 장면을 싣는다. 한해 Y-04 는 None.
            span: 여러 해 흐름 문장 포함 여부 — 연도별 상세는 False(종합 섹션이 한 번 싣는다).
            conditions: 조건 줄(신강약·과다 오행, 엔진 확인 항목만) 포함 여부.
            role_hint: 방향 기준 규칙 뒤에 붙일 한 줄 — 그 지면에서 운 역할 표기가 어느 줄에
                있는지(연도별 상세 페이지에는 '[세운:]' 줄이 없다).

        Returns:
            줄 목록. 일간·사전이 없으면 빈 목록(줄 생략).
        """
        from saju_engines.context_reducer import (
            SIMPLE_CONDITION_HEADER,
            SIMPLE_CONDITION_RULE,
            SIMPLE_READING_DIRECTION_RULE,
            SIMPLE_READING_HEADER,
            SIMPLE_READING_USAGE_RULE,
        )
        from saju_engines.simple_reading import simple_reference_line

        line = simple_reference_line(
            self.result.pillars.day_master if self.result.pillars else "",
            ganji, "year", past=date(year, 12, 31) < self.today,
            year=year, today=self.today, axis=axis, span=span,
        )
        if not line:
            return []
        lines = [
            f"{SIMPLE_READING_HEADER} {line}", SIMPLE_READING_USAGE_RULE,
            SIMPLE_READING_DIRECTION_RULE,
        ]
        if role_hint:
            lines.append(role_hint)
        if conditions:
            from .chat_service import _simple_condition_lines

            cond = _simple_condition_lines(self.result, ganji)
            if cond:
                lines.append(SIMPLE_CONDITION_HEADER)
                lines += [f"- {c}" for c in cond]
                lines.append(SIMPLE_CONDITION_RULE)
        return lines

    def year_ganji(self, year: int) -> str:
        """그 해 세운 간지 — 운 표에 있으면 그 값, 없으면 연도로 계산한 값(입춘 뒤 기준)."""
        from saju_engines.simple_reading import year_branch_of, year_stem_of

        known = self._ganji_by_label.get(str(year), "")
        if len(known) == 2:
            return known
        return f"{year_stem_of(year).value}{year_branch_of(year).value}"

    def _current_luck_month(self) -> str:
        """오늘이 속한 절기월 라벨('YYYY-MM') — 지난 달 판정의 기준(양력 today.month 금지)."""
        tc = self.result.time_correction
        return luck_month_label(self.today, get_table(), tc.timezone if tc else "Asia/Seoul")

    def simple_year_month_block(
        self, labels: Iterable[str], axis: str | None, *, partner: bool = False,
        who: str | None = None,
    ) -> list[str]:
        """[단식 참고 — 세운×월운] — 리포트 월별 지면의 달 줄(docs/17 §39-1, 2026-11-27).

        데굴님 "테마사주에서는 한해운세 같이 월별 풀이를 하는 경우 세운과 월운을 함께 보는 단식도
        필요". 달마다 ① 그 해 흐름과의 연결(세운 천간 군 × 월운 천간 군, 오늘의 운세 §34 와 같은
        규칙·같은 사전 문장) ② 그 달 장면(월운 천간 십성의 테마 영역) ③ 표지를 싣는다. 丑월(01)은
        전년도 세운이 관할한다. 지난 달은 과거형. 점수·판정·후보 선별 불변(서술 전용).

        Args:
            labels: 월운 라벨('YYYY-MM') — 간지는 `_ganji_by_label`(월운 간지는 누구에게나 같다).
            axis: 테마 영역(없으면 십성의 기본 영역).
            partner: 궁합 모드의 상대 명식 기준으로 낼지(일간만 다르다).
            who: 머리줄에 붙일 주체 라벨(궁합 모드에서 본인·상대 구분).

        Returns:
            머리줄 + 달 줄 + 사용 규칙. 해당 명식·사전·달이 없으면 빈 목록.
        """
        from saju_engines.context_reducer import (
            SIMPLE_YEAR_MONTH_HEADER,
            SIMPLE_YEAR_MONTH_RULE,
        )
        from saju_engines.simple_reading import year_month_simple_lines

        res = self.partner_result if partner else self.result
        if res is None or res.pillars is None:
            return []
        months = [
            (lb, self._ganji_by_label[lb]) for lb in sorted(set(labels))
            if len(lb) == 7 and len(self._ganji_by_label.get(lb, "")) == 2
        ]
        body = year_month_simple_lines(
            str(res.pillars.day_master), months, axis=axis,
            past_before=self._current_luck_month(),
        )
        if not body:
            return []
        header = (
            f"{SIMPLE_YEAR_MONTH_HEADER[:-1]} · {who} 기준]" if who else SIMPLE_YEAR_MONTH_HEADER
        )
        return [header, *body, SIMPLE_YEAR_MONTH_RULE]

    def simple_span_block(self) -> list[str]:
        """[단식 참고 — 여러 해 흐름] — 테마 종합 섹션에 한 번(docs/17 §39-1).

        기준 해는 오늘이 속한 세운(절기 기준 — 입춘 전이면 전년도)이다.
        """
        from saju_engines.context_reducer import SIMPLE_SPAN_HEADER, SIMPLE_SPAN_RULE
        from saju_engines.simple_reading import governing_year, year_span_reference_line

        year = governing_year(self._current_luck_month())
        if year is None or self.result.pillars is None:
            return []
        line = year_span_reference_line(str(self.result.pillars.day_master), year)
        return [f"{SIMPLE_SPAN_HEADER} {line}", SIMPLE_SPAN_RULE] if line else []

    def yearly_sewoon_block(self, year: int) -> list[str]:
        """[해당 연 세운 grounding] — 채팅 '해당 연 총운'과 같은 세운 줄 + 월주 상대 관점 환경 블록.

        2026-10-25 리포트 패리티(데굴님 승인): F-11·Y-04 는 `luck_block`(대운표·후보 클러스터)만
        있어 그 해 세운 자체의 십성·십이운성·형충회합·신살·공망 줄이 없었다(채팅
        `build_luck_grounding` 미호출). 같은 함수로 세운 1줄 grounding 을 내고, 월주 상대 관점
        (세운 전용) 환경 블록을 붙인다.
        계층 블록(composite 기반)은 리포트에 넣지 않는다 — 관계는 기존 relation 줄이 담당.
        해당 연 세운이 없으면 빈 목록(graceful).
        """
        lc = self.result.luck_cycles
        if lc is None:
            return []
        pillar = next((p for p in lc.yearly_luck if p.label == str(year)), None)
        if pillar is None:
            return []
        g = build_luck_grounding(self.result, pillar)
        lines = [
            f"[해당 연 세운 grounding — {year} {pillar.ganji} · 엔진 확정값(채팅 패리티)]",
            f"세운: {g['pillar_line']}",
        ]
        if pillar.luck_label or pillar.luck_summary:
            lines.append(f"운 요약: {pillar.luck_label} — {pillar.luck_summary}")
        lines += render_yearly_environment(build_yearly_environment(self.result, pillar))
        # 세운 12신살 결(docs/18 §9, 2026-11-21) — 채팅 연 총운과 같은 블록·같은 지침(서술 전용).
        if period_v2_config.YEAR_SINSAL_FLOW_ENABLED:
            _ys = format_year_sinsal_lines(self.result, [year], current_year=self.today.year)
            if _ys:
                lines += [*_ys[1:], YEAR_SINSAL_INSTRUCTION]
        # 단식 참고 줄(docs/17 §26-3, 2026-11-08) — 채팅 연 총운과 같은 줄·같은 사용 규칙
        # (`simple_year_lines`, 계절 구간 줄 뒤에 붙는다).
        # 계절로 보는 길흉 구간(2026-11-18 데굴님 제공 규칙) — 그 해의 계절 구간 참고 줄.
        if (
            period_v2_config.SEASON_FORTUNE_LINE_ENABLED
            and self.result.pillars is not None and self.result.pillars.month is not None
        ):
            from saju_engines.season_fortune import season_fortune_lines

            lines += season_fortune_lines(str(self.result.pillars.month.branch), [year])
        lines += self.simple_year_lines(year, str(pillar.ganji))
        lines += [f"형충회합: {rl}" for rl in g["relation_lines"]]
        lines += list(g["sinsal_lines"])
        if g["gongmang"]:
            lines.append("공망: " + ", ".join(g["gongmang"]))
        lines.append(
            "서술 순서: [월주 상대 관점]이 있으면 ①시절이 만드는 환경 한 문장 → ②[세운:] 줄의 "
            "일간 기준 십성·십이운성으로 그 환경에서 취하기 쉬운 태도 한 문장 → ③둘을 합친 한 해 "
            "주제를 이 섹션 "
            "첫 판정 문단 바로 뒤에 둘 것(환경·태도는 길흉이 아니며 용희기신 판정을 바꾸지 않는다)."
        )
        return lines

    def era_energy_block(self, year: int) -> list[str]:
        """[올해 시대 기운] — structural_context 위임 + 리포트 전용 연결 지시."""
        lines = era_energy_lines(self.result, year)
        if lines:
            lines.append(
                "이 시대 기운을 배경으로 깔고, 개인 사주가 그 안에서 어떻게 작동하는지 이어 풀 것."
            )
        return lines

    def _branch_lines(self, candidates: list[EventCandidate]) -> list[str]:
        """후보 기간별 발현 분기 — 같은 계열·같은 시점에 점수화된 형제 사건(강도순).

        후보(top) 사건의 같은 EVENT_CATEGORY 계열 형제를 전체 점수화(self.scored)에서
        같은 시점으로 스코프해 도출한다(같은 시점 점수화된 형제만 — 추측 배제).
        """
        out: list[str] = []
        by_period: dict[str, list[Any]] = {}
        for c in candidates:
            by_period.setdefault(c.period, []).append(c)
        for period in sorted(by_period):
            siblings = [s for s in self.scored if s.period == period]
            focal_keys = [c.event_key for c in by_period[period]]
            line = branch_summary(focal_keys, siblings)
            if line:
                out.append(f"{period}: {line}")
        return out

    def entry_channel_block(self) -> list[str]:
        """진입 통로 블록(J-06·J-07) — 직업 후보 상위 달 2개의 운 십성을 관계 범주로(공용 모듈).

        운 기둥은 라벨의 절기 연도 월운(1월 라벨은 전년) 또는 세운에서 찾는다. 없으면 빈 목록.
        """
        def _pillar(label: str) -> object | None:
            try:
                if len(label) == 4:
                    pls = luck_years(self._chart_birth, [int(label)])
                elif len(label) == 7:
                    year = int(label[:4]) - (1 if label[5:7] == "01" else 0)
                    pls = luck_months(self._chart_birth, year)
                else:
                    return None
            except (ValueError, TypeError):
                return None
            return next((p for p in pls if p.label == label), None)

        gender = str((self.result.input_summary or {}).get("gender", ""))
        lines, keys, periods = entry_channel_lines(
            self.domain_candidates("career"), _pillar, self.fav_map, gender,
        )
        if lines:
            _logger.info("entry_channel_exposed surface=report periods=%s keys=%s", periods, keys)
            lines = [*lines, ENTRY_CHANNEL_DIRECTIVE]
        return lines

    def career_field_block(self) -> list[str]:
        """[직업 분야 근거] 블록(캐시) — 원국 십성 기능 표 + 제안 통로(현재 대운·세운 천간 십성).

        채팅 `_career_field_context` 와 같은 엔진. 실패는 빈 목록(섹션 생성을 막지 않는다).
        """
        cached = getattr(self, "_career_field_lines", None)
        if cached is not None:
            return list(cached)
        incoming: list[tuple[str, str]] = []
        try:
            lc = self.result.luck_cycles
            if lc is not None:
                for d in lc.daewoon_table:
                    if d.approx_start_date <= self.today < d.approx_end_date and d.stem_ten_god:
                        incoming.append((f"대운 {d.ganji}", d.stem_ten_god))
                        break
            yp = luck_years(self._chart_birth, [self.today.year])
            if yp and yp[0].stem_ten_god:
                incoming.append((str(self.today.year), yp[0].stem_ten_god))
        except Exception:  # noqa: BLE001 — 통로 계산 실패가 분야 근거를 막지 않는다
            incoming = []
        try:
            lines = render_career_field_lines(
                build_career_field_facts(self.result, incoming, today=self.today)
            )
        except Exception:  # noqa: BLE001
            _logger.exception("career field block failed")
            lines = []
        self._career_field_lines = lines
        return list(lines)

    def tool_glyph_block(self, *, period: bool = True) -> list[str]:
        """[월간·시간 글자 관점] 블록 — 채팅과 같은 엔진 함수(2026-12-28 AI 활용 강의 원고 대조).

        일간 양옆 월간·시간 두 자리 모두에 木·水 천간(甲·乙·壬·癸)이 있을 때만 싣는다(리포트는
        묻지 않은 자리라 한 자리·없음은 싣지 않는다 — 데굴님 결정 2). 플래그 OFF·해당 없음이면 빈
        목록. 관점 서술이며 십성 기능 표와 합산하지 않는다.

        Args:
            period: 그 글자가 대운 천간으로 드는 때 줄을 싣는가 — 원국 전용 섹션이면 False.
        """
        if not period_v2_config.STEM_PHASE_LAYER_ENABLED:
            return []
        try:
            return tool_glyph_lines(self.result, self.today, asked=False, period=period)
        except Exception:  # noqa: BLE001 — 블록 실패가 섹션 생성을 막지 않는다
            _logger.exception("tool glyph block failed")
            return []

    def stem_phase_block(self, *, window_only: bool = False) -> list[str]:
        """[대운 천간 오행 구간] 블록 — 채팅과 같은 엔진 함수(2026-12-28 직업 변동 강의 원고 대조).

        대운 천간을 木火 / 土 / 金水 세 묶음으로 나눈 구간과 경계(큰 경계·작은 경계)를 싣고, 예측
        창(오늘부터 5년)에 닿는 경계에 표지를 붙인다. 플래그 OFF·대운표 없음이면 빈 목록.

        Args:
            window_only: 참이면 예측 창에 경계가 닿을 때만 싣는다('향후 5년 흐름' 섹션).
        """
        if not period_v2_config.STEM_PHASE_LAYER_ENABLED:
            return []
        y0, y1 = self.today.year, self.today.year + _STEM_PHASE_WINDOW_YEARS
        try:
            if window_only and not touching_boundaries(self.result, y0, y1):
                return []
            return stem_phase_lines(self.result, self.today, y0, y1)
        except Exception:  # noqa: BLE001 — 블록 실패가 섹션 생성을 막지 않는다
            _logger.exception("stem phase block failed")
            return []

    def luck_hap_lines(self, candidates: list[EventCandidate]) -> list[str]:
        """후보 기간 운(세운·월운·대운) 천간이 원국과 맺는 천간합의 작용 모드 줄.

        원국 합은 prefix(serialize_chart_prefix)에 이미 있으므로, 여기서는 운 관여 합만.
        """
        lc = self.result.luck_cycles
        if lc is None:
            return []
        # 2026-10-25(데굴님 승인, 합 체계 대조 P0-1): 종전에는 후보 기간 전체의 세운·월운·대운
        # 글자를
        # **집합**으로 합쳐 한 번에 판정해 ①서로 다른 기간의 운 글자끼리 쌍(운–운 합) ②같은 글자
        # 중복 소실 ③운–운 쌍에도 "원국 글자 합거" 라벨이 붙었다. 기간별(그 기간 운 간지 + 그
        # 기간이 속한 대운)로 따로 판정하고 기간·층위 라벨을 붙인다. 점수·후보 불변(서술 입력).
        by_label = {p.label: p.ganji for p in [*lc.yearly_luck, *lc.monthly_luck]}

        def _daewoon_for(year: int) -> str | None:
            for d in lc.daewoon_table:
                if d.approx_start_date.year <= year <= d.approx_end_date.year and len(d.ganji) >= 2:
                    return d.ganji
            return None

        lines: list[str] = []
        seen_periods: set[str] = set()
        for c in sorted(candidates, key=lambda x: x.period):
            period = c.period
            if period in seen_periods:
                continue
            seen_periods.add(period)
            ganji = by_label.get(period) or by_label.get(period[:4])
            if not ganji or len(ganji) < 2 or not period[:4].isdigit():
                continue
            dw = _daewoon_for(int(period[:4]))
            layer = f"[{period} {ganji}" + (f" · 대운 {dw}" if dw else "") + "]"
            stack = [ganji] + ([dw] if dw and dw != ganji else [])
            for ln in luck_hap_mode_lines(
                self.result, [g[0] for g in stack], [g[1] for g in stack],
            ):
                lines.append(f"{layer} {ln}")
        return list(dict.fromkeys(lines))

    def decade_role_lines(self, y0: int, y1: int, ganji: str) -> list[str]:
        """대운별 페이지(F-14-D*)의 '원국 구조 × 운에서 온 글자' 블록(2026-11-18 데굴님 "넣어줘").

        이 대운의 글자가 이 명식에서 맡는 역할(대운 줄) 위에, 그 대운에 속한 해의 세운 글자 역할을
        해마다 한 줄씩 싣는다. 구조 상태 줄(`decade_structure_lines`)이 '무엇이 달라졌는지'를,
        이 블록이 '어떤 글자가 어떤 역할로 와서 그랬는지'를 맡는다. 테마·한해 섹션과 같은 엔진
        함수이며, 한 대운의 10년이 페이지 본문이라 세운 상한만 10해로 넓힌다.

        Returns:
            빈 줄 + 블록. 플래그 OFF·시주 미상·용신 미정·그 대운에 속한 해 없음이면 빈 목록.
        """
        from saju_engines.luck_structure_tags import ROLE_BLOCK_DECADE_YEARS
        from saju_engines.pattern_transit import daewoon_ganji_by_year

        by_year = daewoon_ganji_by_year(self.result)
        labels = [str(y) for y in range(y0, y1 + 1) if by_year.get(y) == ganji]
        block = self.natal_luck_role_lines(labels, max_years=ROLE_BLOCK_DECADE_YEARS)
        # 글자 물상의 운 적용(2026-12-29) — 대운별 페이지에는 대운 줄만 싣는다. 대운 글자는 그
        # 10년 동안 원국 글자처럼 함께 서는 판이고, 세운 글자는 해마다 스치는 그림이라 10해를 다
        # 실으면 페이지의 큰 줄기를 가린다.
        sp_block = self.stem_pair_luck_lines(labels, max_years=0)
        out: list[str] = ["", *block] if block else []
        # 대운이 원국과 이루는 충·형(2026-12-29) — 이 대운 10년의 배경.
        dw_block = self.daewoon_natal_relation_lines(labels)
        if dw_block:
            out += ["", *dw_block]
        # 운 층 사이의 천간 극(2026-12-29) — 이 대운의 천간과 그 10년 세운 천간 사이.
        sc_block = self.luck_layer_stem_control_lines(labels, max_years=ROLE_BLOCK_DECADE_YEARS)
        if sc_block:
            out += ["", *sc_block]
        if sp_block:
            out += ["", *sp_block]
        return out

    def decade_structure_lines(self, y0: int, y1: int, ganji: str) -> list[str]:
        """[이 대운의 구조 상태] — 대운별 페이지(F-14-D*)의 대운 층·세운 층 구조 줄(2026-11-13).

        대운별 페이지에는 대운 간지·십성·역할 라벨과 세운 표만 있고, 그 대운에서 원국 구조가
        어떻게 달라지는지는 없었다 — 데굴님 "총운에는 대운층이 반영되는 거지?". 채팅과 같은
        타임라인(대운·세운 층만)을 읽어 옮긴다(재판정 없음, 길흉 아님).

        Args:
            y0: 페이지 창의 첫 해. y1: 마지막 해. ganji: 이 페이지의 대운 간지.

        Returns:
            머리말 + 대운 줄 1 + 그 대운에 속한 해의 세운 줄. 시주 미상·산출 불가면 빈 목록.
            첫 페이지의 유년(첫 대운 이전 해)은 대운이 없어 싣지 않는다.
        """
        from saju_engines.pattern_transit import daewoon_ganji_by_year, window_structure_lines

        if self.hour_unknown:
            return []
        by_year = daewoon_ganji_by_year(self.result)
        years = [y for y in range(y0, y1 + 1) if by_year.get(y) == ganji]
        if not years:
            return []
        try:
            timelines = [pattern_timeline(self.birth, y, include_months=False) for y in years]
        except Exception:  # noqa: BLE001 — 구조 줄 조회 실패가 페이지를 막지 않는다
            return []
        from saju_engines.storage_gates import storage_gate_block

        labels = [str(y) for y in years]
        body = window_structure_lines(timelines, labels)
        out: list[str] = []
        if body:
            out += [
                "[이 대운의 구조 상태 — 엔진 판정(구조 작동의 변화이며 길흉이 아님). 대운 줄이 이 "
                "10년의 가장 큰 배경이고, 세운 줄은 그 위에서 해마다 달라지는 점이다. 구조 이름은 "
                "사건 확정이 아니라 작동 방식의 설명이며, 도움이 되는 변화만 고르지 말고 부담이 "
                "되는 변화도 함께 다룰 것. 여기 없는 구조를 운에서 성립했다고 말하지 말 것]",
                *body,
            ]
        # 창고(입고·개고) — 이 대운과 그 10년 세운에서 열리고 들어가는 때(2026-11-13).
        storage = storage_gate_block(self.result, timelines, labels)
        if storage:
            out += ["", *storage] if out else storage
        return out

    def wealth_storage_lines(self, labels: list[str]) -> list[str]:
        """[재물 창고] 블록 — 기간 라벨이 걸친 해의 작용·이어지는 기간(2026-12-10).

        채팅 말미와 같은 함수(`wealth_storage.wealth_storage_block`)를 쓴다. 갖춤 판정이 없거나
        (드러난 재성·창고 글자 모두 없음, 시주 미상) 라벨이 없으면 빈 목록.
        """
        from saju_engines.pattern_transit import daewoon_ganji_by_year

        years = wealth_storage_years(labels)
        if not years:
            return []
        return wealth_storage_block(self.result, years, daewoon_ganji_by_year(self.result))

    def windfall_condition_lines(self, labels: list[str], *, period: bool = True) -> list[str]:
        """[횡재 조건 대조] 블록 — 원국이 갖춘 횡재 조건과 그 조건이 서는 대운·세운(2026-12-20).

        채팅 횡재 질문 말미와 같은 함수(`windfall_condition.windfall_condition_block`)를 쓴다.

        Args:
            labels: 섹션이 다루는 기간 라벨('YYYY'·'YYYY-MM'). 걸친 세운 연도로 옮겨 쓴다.
                운 구간 섹션은 리포트 전망 연도 전체를 넘긴다 — 재물 후보의 기간만 넘기면
                후보가 서지 않은 해의 편재 세운·받침 대운이 빠진다(2026-12-20 배선 점검).
            period: 대운·세운 줄을 싣는가 — 원국 전용 섹션(F-06c)이면 False.

        Returns:
            판정이 없으면(시주 미상·플래그 OFF) 빈 목록.
        """
        from saju_engines.pattern_transit import daewoon_ganji_by_year
        from saju_engines.windfall_condition import windfall_condition_block

        return windfall_condition_block(
            self.result, wealth_storage_years(labels), daewoon_ganji_by_year(self.result),
            period=period,
        )

    def storage_gate_lines(self, candidates: list[EventCandidate]) -> list[str]:
        """[창고(입고·개고)] 블록 — 후보 기간(연·월)의 개고·입고와 원국 창고 상태(2026-11-13).

        채팅과 같은 함수(`storage_gates.storage_gate_block`)·같은 타임라인을 쓴다. 후보 달은
        월운 줄로, 후보 기간이 걸친 해는 세운 줄로 낸다. 시주 미상·산출 불가면 빈 목록.
        """
        from saju_engines.storage_gates import storage_gate_block

        months: list[str] = []
        years: list[int] = []
        for c in candidates:
            p = str(c.period)
            if len(p) not in (4, 7) or not p[:4].isdigit():
                continue
            if len(p) == 7 and p not in months:
                months.append(p)
            y = int(p[:4]) - (1 if len(p) == 7 and p[5:7] == "01" else 0)
            if y not in years:
                years.append(y)
        years = sorted(years)[:_PATTERN_BACKDROP_MAX_YEARS]
        months = months[:_PATTERN_BACKDROP_MAX_YEARS]
        if not years or self.hour_unknown:
            return []
        month_years = {int(m[:4]) - (1 if m[5:7] == "01" else 0) for m in months}
        try:
            timelines = [
                pattern_timeline(self.birth, y, include_months=y in month_years) for y in years
            ]
        except Exception:  # noqa: BLE001 — 창고 줄 조회 실패가 섹션을 막지 않는다
            return []
        return storage_gate_block(self.result, timelines, [*months, *(str(y) for y in years)])

    def pattern_backdrop_lines(self, candidates: list[EventCandidate]) -> list[str]:
        """후보 기간이 걸친 해들의 대운 배경·세운 구조 상태 줄(2026-11-13).

        `pattern_change_lines` 는 후보 달·해의 변동 줄(최대 3)뿐이라 여러 해를 다루는 리포트에
        가장 큰 배경인 대운 층이 실리지 않았다 — 데굴님 "여러 해를 다룰 때는 대운에서의 배경이
        가장 큰 흐름". 채팅과 같은 타임라인(`pattern_timeline`, 대운·세운 층만)을 읽어 옮긴다
        (재판정 없음). 시주 미상·산출 불가·후보 없음이면 빈 목록.
        """
        from saju_engines.pattern_transit import window_structure_lines

        years: list[int] = []
        for c in candidates:
            p = str(c.period)
            if len(p) not in (4, 7) or not p[:4].isdigit():
                continue
            # 절기월 1월은 앞 해의 세운에 속한다.
            y = int(p[:4]) - (1 if len(p) == 7 and p[5:7] == "01" else 0)
            if y not in years:
                years.append(y)
        years = sorted(years)[:_PATTERN_BACKDROP_MAX_YEARS]
        if not years or self.hour_unknown:
            return []
        try:
            timelines = [
                pattern_timeline(self.birth, y, include_months=False) for y in years
            ]
        except Exception:  # noqa: BLE001 — 배경 줄 조회 실패가 섹션을 막지 않는다
            return []
        return window_structure_lines(timelines, [str(y) for y in years])

    def pattern_change_lines(self, candidates: list[EventCandidate]) -> list[str]:
        """후보 기간(연·월)의 운 적용 구조 상태 줄(F8-P1) — composite.pattern_states 읽기만(원칙 9).

        후보 기간 순으로 훑어 변동(신규 성립·강화·완화·해소)이 있는 줄을 최대 3개. 성립≠길흉.
        """
        from saju_engines.pattern_transit import pattern_change_lines

        periods: list[str] = []
        for c in candidates:
            p = str(c.period)
            if p not in periods and len(p) in (4, 7):
                periods.append(p)
        if not periods:
            return []
        try:
            comps = {(c.level.value, c.period_key): c for c in self.composites}
        except Exception:  # noqa: BLE001 — 사전계산 조회 실패가 섹션을 막지 않는다
            return []
        out: list[str] = []
        for p in periods:
            level = "year" if len(p) == 4 else "month"
            comp = comps.get((level, p))
            if comp is None or not comp.pattern_states:
                continue
            for ln in pattern_change_lines(comp.pattern_states, level, max_count=3 - len(out)):
                out.append(f"{p}: {ln}")
                if len(out) >= 3:
                    return out
        return out

    def counseling_lines(self, domain: str, spec: ReportSpec) -> list[str]:
        """[상담 결론] 블록 — 도메인 대표 후보 1건의 stage 행동지침(CDS 리포트 배선).

        채팅과 동일한 arbiter(순수 함수·INV-A~G)를 쓴다. 플래그 OFF면 빈 목록
        (섹션 프롬프트 byte 불변). 목차·판정·점수 불변 — 컨텍스트 재료만 추가
        (절대원칙 10). 도메인 캡: 교육(선발)=competition, 관계=big_decision(조건부
        상한), 건강=health, 분석 창 시작 시점 미성년=미산출.
        """
        if not counseling_arbiter.COUNSELING_SEMANTICS_ENABLED:
            return []
        cands = self.domain_candidates(domain)
        if not cands:
            return []
        top = max(cands, key=lambda c: (c.score, c.raw_total))
        period = str(top.period)
        cat, _note, review = candidate_semantics(
            top, self._ganji_by_label.get(period, ""), self.fav_map, self._day_master(),
        )
        llm_c = LlmEventCandidate(
            event_key=top.event_key, event_ko=event_ko(top.event_key),
            period=period, ganji=self._ganji_by_label.get(period, ""), daewoon_context="",
            score=min(100, top.score), confidence=str(top.confidence),
            polarity=str(top.polarity), activation=top.activation,
            favorability=top.favorability, quality=top.quality or "",
            evidence_path=list(top.evidence_path),
            result_nuance=cat, review_month=review,
        )
        start_year = int(spec.period.start[:4])
        minor = 0 <= (start_year - self._chart_birth.birth_date.year) <= 19
        sem = counseling_arbiter.build_counseling(
            llm_c, None,
            competition=domain == "education",
            big_decision=domain == "relationship",
            health=domain == "health",
            minor=minor,
        )
        return counseling_arbiter.counseling_block_lines(sem)

    def _gongmang_transit_lines(self, cands: list[EventCandidate]) -> list[str]:
        """후보 기간(연 'YYYY'·월 'YYYY-MM')별 공망 자극 줄 — 활성 자극이 있는 기간만.

        간지는 세운은 `luck_years`, 월운은 `luck_months`(절기 기준·결정론)로 구한다. 원국 공망
        자리가 없으면 빈 목록(연·월 모두 미산출).
        """
        if not self.summary.void_branches:
            return []
        periods = sorted({c.period for c in cands if len(c.period) in (4, 7)})
        if not periods:
            return []
        years = sorted({int(p[:4]) for p in periods})
        ganji_of: dict[str, str] = {}
        try:
            for ly in luck_years(self._chart_birth, years):
                ganji_of[ly.label] = ly.ganji
            for y in years:
                if any(len(p) == 7 and p.startswith(str(y)) for p in periods):
                    for lm in luck_months(self._chart_birth, y):
                        ganji_of[lm.label] = lm.ganji
        except Exception:  # noqa: BLE001 — 간지 조회 실패가 리포트 블록을 막지 않는다
            return []
        out: list[str] = []
        for p in periods:
            g = ganji_of.get(p)
            if not g:
                continue
            sfx = transit_suffix(transit_state(
                self.summary.pillars, self.summary.day_master, self.summary.void_branches, p, g,
            ))
            if sfx:
                out.append(f"{'세운' if len(p) == 4 else '월운'} {p} {g}{sfx}")
        return out

    def _repetition_month_lines(self, months: set[str]) -> list[str]:
        """월별 표 구간의 반복 구조 활성화 줄(2026-10-27, 채팅 후보 블록 패리티).

        같은 글자 유입·반복 그룹 충을 달마다 한 줄씩 — 새 사건이 아니라 구조의 기간 활성화다.
        서술 전용(점수·선별 불변). 해당 달이 없으면 빈 목록.
        """
        rows: list[str] = []
        for m in sorted(months):
            gj = self._ganji_by_label.get(m, "")
            for act in repetition_activations(self.result, "month", m, gj):
                rows.append(f"{m} {gj}: {activation_line(act)}")
        if not rows:
            return []
        return [
            "[반복 구조 활성화(월) — 원국 반복 그룹·자형이 이 달에 두드러지는 표지. "
            "새 사건이 아니며 관계 쌍 수만큼 사건을 세지 말 것. 유불리는 반복 글자의 "
            "십성·용희기구한이 정한다]",
            *rows,
        ]

    def _love_note_lines(self, cands: list[EventCandidate]) -> list[str]:
        """관계 후보 기간별 연애 운의 결 — 라벨은 기간마다, 구절은 범례에 한 번(2026-10-27).

        채팅 후보 블록·월별 표와 같은 `love_period_note_items` 를 쓴다. 서술 전용(점수·선별 불변).
        """
        periods = sorted({
            str(c.period) for c in cands
            if str(c.event_key) in LOVE_NOTE_EVENT_KEYS and len(str(c.period)) in (4, 7)
        })
        rows: list[str] = []
        legend: dict[str, str] = {}
        for p in periods:
            gj = self._ganji_by_label.get(p, "")
            items = love_period_note_items(self.result, gj, self.fav_map)
            if not items:
                continue
            rows.append(f"{p} {gj}: " + " · ".join(label for label, _t in items))
            for label, text in items:
                legend.setdefault(label, text)
        if not rows:
            return []
        return [
            "[연애 운의 결(후보 기간) — '그럴 수 있다'는 경향이다. "
            "'반드시'·'운명'·'끝난다' 단정 금지]",
            *rows,
            *(f"  · {label}: {text}" for label, text in legend.items()),
        ]

    def luck_block(
        self, candidates: list[EventCandidate] | None = None, *, daewoon_only: bool = False,
        include_event_candidates: bool = True, domain: str | None = None,
        love_notes: bool = True,
            career_lecture: bool = True,
) -> list[str]:
        """[대운표]+[이벤트 후보] — 운 관련 섹션의 데이터 블록.

        candidates를 주면 그 후보만(섹션별 도메인 스코프), 없으면 전역 top 후보를 쓴다.
        daewoon_only=True면 [대운표](생애 전체 — 과거 포함 backbone)만 반환하고 미래(+5년)
        이벤트 후보·합작용·발현분기·내부근거는 생략한다 — 2부 과거·메타 섹션의 시간범위 정합용
        (_DAEWOON_ONLY_SECTIONS, 2026-06-27). 과거 사건은 해당 섹션의 M14 모듈이 담당한다.
        """
        cands = self.candidates if candidates is None else candidates
        lines = [
            "[대운표]",
            "(대운 풀이 시: 천간이 나타내는 계기·외부 변화가 상대적으로 먼저 인식되고, 지지가 "
            "나타내는 생활환경·관계·현실 조건은 시간이 지나며 누적·구체화되기 쉽다 — 고정된 "
            "전/후반 연차 분할이 아니며, 각 행의 '발현' 모드는 이 순서를 뒤집는 엔진 판정 예외다)",
        ]
        lc = self.result.luck_cycles
        if lc is not None:
            # 현재 대운 마커 — 엔진 판정(current_daewoon_index) 확정값. LLM이 나이 계산으로
            # 현재 대운을 임의 추정해 지난 대운을 '현재', 현재 대운을 '시작될 미래'로
            # 서술하던 결함 차단(2026-08-13 데굴님 실사용 발견 — 모든 풀이 공통 교정).
            _cur_dw = lc.current_daewoon_index
            prog_by_idx = {p.daewoon_index: p for p in self.daewoon_progression}
            for d in lc.daewoon_table:
                prog = prog_by_idx.get(d.index)
                mode_ko = (
                    _PROGRESSION_MODE_KO.get(prog.mode, prog.mode)
                    if prog is not None
                    else _PROGRESSION_MODE_KO["default_gradient"]
                )
                _dw_tag = ""
                if _cur_dw is not None:
                    _dw_tag = (
                        " ← 현재 대운(오늘 포함, 엔진 판정)"
                        if d.index == _cur_dw
                        else (" [지남]" if d.index < _cur_dw else " [예정]")
                    )
                    # 정확한 교운일과 어긋나는 구간 표기(2026-12-11) — 채팅 간지달력과 같은 문구.
                    _dw_tag += _jiao_transition_note(
                        "현재" if d.index == _cur_dw
                        else ("지남" if d.index < _cur_dw else "예정"),
                        _jiao_date_of(self.result, d.approx_start_date).isoformat(), self.today,
                    )
                # 공망 자극(2026-10-23, 채팅 패리티) — 원국 공망 자리가 이 대운 지지로 활성되는
                # 경우만.
                _gm = transit_suffix(transit_state(
                    self.summary.pillars, self.summary.day_master, self.summary.void_branches,
                    f"{d.approx_start_date.year}-{d.approx_end_date.year}", d.ganji,
                    is_daewoon=True,
                ))
                _ps_dw = partner_star_daewoon_tag(
                    self.summary.day_master, d.ganji,
                    str((self.result.input_summary or {}).get("gender") or ""),
                )
                # 그 대운의 지지가 일지(배우자 자리)를 충하면 읽는 법을 덧붙인다(2026-12-29, 채팅
                # 간지달력과 같은 문구). 기혼 프로필·비연애 궁합·재물·직업 주제 섹션에는 붙이지
                # 않는다.
                if (
                    _ps_dw and period_v2_config.MARRIAGE_DECISION_WINDOW_ENABLED
                    and domain in (None, "relationship")
                    and self._spec.topic in (None, "relationship")
                    and not getattr(self, "non_romantic_pair", False)
                    and getattr(self, "relationship_status", None) != "married"
                ):
                    _ps_dw += daewoon_clash_tag(self.result, d.ganji)
                lines.append(
                    f"대운 {d.ganji}(천간 {d.stem}={d.stem_ten_god}/지지 {d.branch}="
                    f"{d.branch_ten_god}) {d.approx_start_date.year}-{d.approx_end_date.year}, "
                    f"{d.start_age}-{d.start_age + 9}세: 발현 {mode_ko}{_dw_tag}{_gm}{_ps_dw}"
                )
            if _cur_dw is not None:
                lines.append(
                    "※ 현재 대운·지남/예정 판정은 위 엔진 표기가 확정값이다 — 나이·연도 "
                    "계산으로 재추정하지 말고 표기를 그대로 따를 것(지난 대운을 현재로, "
                    "현재 대운을 '시작될' 미래로 쓰지 말 것)."
                )
        if daewoon_only:
            return lines  # 미래 이벤트 후보 4블록 생략(과거·메타 섹션 — 시간범위 정합)
        # 개관 섹션(전역 후보)에는 시점 대표와 영역이 다른 사건도 같은 줄 형식으로 싣는다
        # (2026-11-19) — 섹션 도메인 후보를 받은 호출은 그 영역만 다루므로 그대로 둔다.
        shown_companions: list[EventCandidate] = (
            [m for c in cands for m in self.overview_companions.get(c.period, [])]
            if candidates is None and include_event_candidates else []
        )
        # P1 정책 경로는 이벤트 후보를 named view 로 따로 낸다 — 이 legacy 전역 블록만
        # 끄고 합작용·발현분기·내부근거는 **같은 후보 범위로** 유지한다(2026-07-30).
        if include_event_candidates:
            lines.append("")
            lines.append(
                "[이벤트 후보 — 시점 클러스터·정밀 십성/관계. 점수는 확정값, 재계산 금지. "
                "아래 십성·관계 라벨만 사용하고 '재성 지지 충' 같은 임의 표현을 만들지 말 것]"
            )
            # CDS 리포트 배선 — 결실 뉘앙스·검토월·기간 내 상대 순위 병기(채팅 패리티).
            clusters = precise_candidate_clusters(
                self.result, [*cands, *shown_companions],
                fav_map=self.fav_map,
                rank_by_period=self._domain_rank.get(domain or ""),
                # 직장 강의 문구는 호출자가 섹션으로 결정(2026-10-30 — 관계 섹션 누출 교정: 일반
                # 총운 섹션·직업 섹션만). 도식은 일반 섹션 클러스터 줄에 1회 — 직업·재물 섹션은
                # 말미 강의 블록(lecture_block)이 담당.
                career_lecture=career_lecture,
                include_dosik=career_lecture and domain is None,
            )
            if clusters:
                lines += clusters
            else:
                lines.append("이 도메인의 두드러진 후보 신호는 약함 — 원국 구조 중심으로 서술.")
            # 공망 자극(2026-10-23, 채팅 간지달력 접미와 패리티) — 후보 기간(연·월)에서 원국 공망
            # 자리가 활성되는 경우만 한 줄씩. 서술 참고값이며 점수·선별 불변.
            _gm_lines = self._gongmang_transit_lines(cands)
            if _gm_lines:
                lines.append("")
                lines.append(
                    "[공망 자극(후보 기간) — 엔진 사실. 상태는 해공 정도이지 길흉이 아니다 — "
                    "살아난 글자의 십성·용희기구한으로 별도 판정]"
                )
                lines += _gm_lines
            # 연애 운의 결(2026-10-27, 채팅 패리티) — 관계 섹션 후보 기간에만, 라벨 + 범례 1회.
            # 비연애 관계(부모·자녀 등) 짝 리포트와 자녀 섹션은 제외(2026-10-27 재검토).
            if domain == "relationship" and love_notes and not self.non_romantic_pair:
                _love = self._love_note_lines(cands)
                if _love:
                    lines.append("")
                    lines += _love
            # 이동 주체 미상(2026-10-15 데굴님 지시, 채팅과 동일) — 이 섹션 후보에 직장·역할 이동이
            # 있으면 자발·타의 단정 금지 지시를 같이 싣는다.
            if has_mobility_candidate(cands):
                lines.append("")
                lines.append(MOBILITY_AGENCY_DIRECTIVE)
        # 같은 시점의 부수 사건(그룹 구성원) — 시점 슬롯은 대표 1건이 차지하지만 같은
        # 달의 다른 신호를 삭제하지 않는다(2026-07-30 교정). 새 판정이 아니라 이미
        # 점수화된 사건의 이름만 병기한다.
        co = (
            self._co_signal_lines(cands, shown=shown_companions)
            if include_event_candidates else []
        )
        if co:
            lines.append("")
            lines.append(
                "[같은 시점의 함께 나타나는 신호 — 위 대표 신호와 같은 달에 걸린 다른 "
                "사건이다. 대표 신호를 중심으로 서술하되, 그 달을 다룰 때 이 신호들을 "
                "함께 얽어 한 달의 성격을 두텁게 설명할 것. 새 사건을 만들지 말 것]"
            )
            lines += co
        hap_lines = self.luck_hap_lines(cands)
        if hap_lines:
            lines.append("")
            lines.append(
                "[합 작용(운) — 후보 기간 운 천간이 원국과 맺는 천간합의 모드·신뢰도(엔진 판정). "
                "단정 말고 신뢰도(확정/조건부/불성)대로, 합거된 십성은 그 시기 기능 "
                "약화/전환으로 서술]"
            )
            lines += hap_lines
        pattern_lines = self.pattern_change_lines(cands)
        backdrop_lines = self.pattern_backdrop_lines(cands)
        if pattern_lines or backdrop_lines:
            lines.append("")
            lines.append(
                "[구조 변화(운) — 후보 기간에 원국 구조 배합이 신규 성립·강화·완화·해소되는지"
                "(엔진 판정, 기간 한정 작동). 구조 작동의 변화이지 길흉이 아니다 — "
                "재물운 상승·하락으로 번역하지 말 것. 층의 크기를 지킬 것 — 대운 줄이 가장 큰 배경 "
                "흐름이고, 세운은 그 위에서 해마다 달라지는 점, 달 줄은 그 해 안의 짧은 변화다. "
                "세운·달 줄의 '발동'·'차단'은 그 해·그 달에만 나타나는 작동이다 — 그 줄을 두고 "
                "명식의 구조가 새로 섰다거나 없어졌다고 말하지 말 것. "
                "도움이 되는 변화만 고르지 말고 부담이 되는 변화도 함께 다룰 것]"
            )
            lines += backdrop_lines
            lines += pattern_lines
        storage_lines = self.storage_gate_lines(cands)
        if storage_lines:
            lines.append("")
            lines += storage_lines
        branch_lines = self._branch_lines(cands)
        if branch_lines:
            lines.append("")
            lines.append(
                "[발현 분기 — 같은 계열(이동·재물·학업 등)에서 같은 에너지가 갈릴 수 있는 형제 "
                "사건. 둘 다 나열만 하지 말고, 사용자의 상황(직업 유무 등)·맥락에서 성립 불가능한 "
                "형제는 배제해 가능한 쪽으로 좁혀 해석할 것 — 예: 직장이 없으면 '이직'은 성립하지 "
                "않아 같은 이동 에너지는 '이사'다.]"
            )
            lines += branch_lines
        paths = self._evidence_paths_for(cands)
        if paths:
            lines.append("")
            lines.append(
                "[내부 근거 — 신호가 왜 그렇게 판정됐는지의 인과(참고용). '관계 발동·용기신 품질·"
                "복수 가능성' 같은 분류 용어나 '근거 경로:' 표기를 본문에 그대로 쓰지 말 것. "
                "이 인과를 일상어로 풀어 설명에 자연스럽게 녹일 것]"
            )
            lines += paths
        link_lines = self._structure_link_lines(cands)
        if link_lines:
            lines.append("")
            lines += link_lines
        return lines

    def _structure_link_lines(self, cands: list[EventCandidate]) -> list[str]:
        """후보 상위 3건의 '이어진 구조' 줄 — 채팅 [근거 경로]와 같은 그래프 검색(2026-12-03).

        그래프가 사건과 구조를 잇고, 성립·운 변동은 엔진 판정(원국 감지·구조 타임라인)이다. 후보
        기간에 걸친 층만 싣는다. 이어진 구조가 없거나 산출하지 못하면 빈 목록(섹션 생성 불변).
        """
        from saju_engines.context_reducer import STRUCTURE_LINK_GUIDE
        from saju_engines.graph_retrieval import render_structure_links

        from .chat_service import _graph_bundles

        top = cands[:3]
        if not top:
            return []
        periods: dict[EventKey, list[str]] = {}
        for c in top:
            periods.setdefault(c.event_key, []).append(c.period)
        out: list[str] = []
        try:
            bundles = _graph_bundles(self.birth, list(periods), top)
        except Exception:  # noqa: BLE001 — 그래프 스냅샷을 읽지 못해도 섹션 생성은 계속한다
            _logger.exception("report structure links failed")
            return []
        for bundle in bundles:
            links = render_structure_links(
                bundle.structure_links, periods.get(bundle.event_key, []),
            )
            if links:
                out.append(f"{event_ko(bundle.event_key)} 이어진 구조: " + " / ".join(links))
        return [*out, STRUCTURE_LINK_GUIDE] if out else []

    def _co_signal_lines(
        self, cands: list[EventCandidate], shown: Sequence[EventCandidate] = (),
    ) -> list[str]:
        """대표 후보와 같은 시점에 걸린 부수 사건(프롬프트 전달분).

        2026-11-19: 사건 키(영문) 나열을 한글 사건명 + 신호 강도 + 방향으로 바꿨다 — 키만으로는
        LLM 이 그 사건을 서술할 근거가 없다. 언급 생략 구간(`SCORE_FLOOR` 미만 — 프로필 상태로
        눌린 사건 포함)은 싣지 않고, `shown`(이미 후보 줄로 실린 사건)은 다시 싣지 않는다.

        **저장과 전달을 분리한다.** 그룹 구성원 전체는 `period_groups` 에 남기고(감사·
        디버깅), 프롬프트에는 시점당 `_PROMPT_COMPANIONS_PER_PERIOD` 건만 보낸다 —
        전부 넣으면 토큰이 늘고 중요 신호와 약한 신호의 경계가 흐려지며 LLM 이 부수
        사건을 중심처럼 확대할 수 있다(실측: career 62건 보존).

        같은 `event_key` 는 다시 나열하지 않는다. 순서는 기존 후보 순위 그대로이며
        새 점수·타이브레이크를 만들지 않는다.
        """
        reps = {c.period: str(c.event_key) for c in cands}
        shown_keys = {(c.period, str(c.event_key)) for c in shown}
        pools: list[dict[str, list[EventCandidate]]] = [self.period_groups]
        pools += list(self._domain_period_groups.values())
        out: list[str] = []
        for period in sorted(reps):
            seen: list[EventCandidate] = []
            for groups in pools:
                for member in groups.get(period, []):
                    key = str(member.event_key)
                    if key == reps[period] or (period, key) in shown_keys:
                        continue
                    if member.score < SCORE_FLOOR:
                        continue      # 언급 생략 구간 — 약한 신호를 부수로 올리지 않는다
                    if any(str(x.event_key) == key for x in seen):
                        continue      # 같은 event_key 중복 후보는 한 번만
                    seen.append(member)
            companions = sorted(seen, key=_CANDIDATE_RANK_KEY)[
                :_PROMPT_COMPANIONS_PER_PERIOD
            ]
            if companions:
                names = ", ".join(candidate_brief(c) for c in companions)
                out.append(f"{period}: {names}")
        return out

    def terminology_block(self) -> list[str]:
        """[용어 사전] — terminology.json 정의를 주입(용어 해설을 사전 기준으로, 임의 정의 금지).

        간지 달력표 섹션(F-22·Y-12)의 '용어 해설'이 LLM 임의 설명이 아니라 검수 사전을 따르도록.
        파일 부재·파싱 실패는 graceful(빈 블록 — 섹션은 정상 생성).
        """
        try:
            items = json.loads((_DICTS / "terminology.json").read_text(encoding="utf-8")).get(
                "items", []
            )
        except (OSError, ValueError):
            return []
        rows = [
            f"- {it['term']}({it['hanja']}): {it['definition']}"
            if it.get("hanja")
            else f"- {it['term']}: {it['definition']}"
            for it in items
            if it.get("term") and it.get("definition")
        ]
        if not rows:
            return []
        return [
            "[용어 사전 — 본문에 등장한 용어만 골라 아래 정의를 기준으로 짧게 풀이할 것(임의 정의 "
            "생성 금지). 전부 나열하지 말 것]",
            *rows,
        ]

    def ganji_calendar_md(self) -> str:
        """[간지 달력표] — 엔진 결정론적 간지를 마크다운 표로(대운 생애·세운·월운).

        절대원칙 1(간지는 LLM이 계산·변형 금지)에 따라 이 표는 LLM이 만들지 않고 엔진 계산값을
        그대로 렌더링해 섹션 끝에 첨부한다(분량 캡 면제 — 참조 자료). 범위는 상품별: 인생총운
        (RPT_FULL)=세운·월운 향후 10년, 그 외(지정년 등)=해당 연도 1년. 대운은 항상 생애 전체.
        간지 데이터 부재 시 빈 문자열(graceful).
        """
        lc = self.result.luck_cycles
        if lc is None or not lc.daewoon_table:
            return ""
        is_full = self._spec.product_code == "RPT_FULL"
        base_year = self.today.year if is_full else int(self._spec.period.start[:4])
        span = 10 if is_full else 1
        out: list[str] = ["## 간지 달력표 (엔진 계산값 — 참고용)"]
        # 대운(생애) — 천간(계기)·지지(현실 기반) 십성까지.
        out += [
            "",
            "### 대운 (10년 주기 · 생애)",
            "| 나이 | 연도 | 간지 | 천간(십성) | 지지(십성) |",
            "|---|---|---|---|---|",
        ]
        for d in lc.daewoon_table:
            out.append(
                f"| {d.start_age}–{d.start_age + 9}세 | "
                f"{d.approx_start_date.year}–{d.approx_end_date.year} | {_ganji_ko(d.ganji)} | "
                f"{d.stem} {d.stem_ten_god} | {d.branch} {d.branch_ten_god} |"
            )
        # 세운(향후 span년) — 생애 세운(daewoon.sewoon)에서 창에 드는 해만.
        sew: dict[int, Any] = {}
        for d in lc.daewoon_table:
            for p in d.sewoon:
                try:
                    yr = int(p.label)
                except ValueError:
                    continue
                if base_year <= yr < base_year + span:
                    sew[yr] = p
        if sew:
            title = f"### 세운 (향후 {span}년)" if span > 1 else f"### 세운 ({base_year}년)"
            out += [
                "",
                title,
                "| 연도 | 간지 | 천간(십성) | 지지(십성) |",
                "|---|---|---|---|",
            ]
            for yr in sorted(sew):
                p = sew[yr]
                out.append(
                    f"| {yr} | {_ganji_ko(p.ganji)} | {p.stem} {p.stem_ten_god} | "
                    f"{p.branch} {p.branch_ten_god} |"
                )
        # 월운(향후 span년 · 절기 기준) — 연도별 그룹. luck_months는 결정론적 온디맨드 생성.
        out += ["", f"### 월운 (향후 {span}년 · 절기 기준)" if span > 1 else "### 월운 (절기 기준)"]
        for yr in range(base_year, base_year + span):
            try:
                months = luck_months(self._chart_birth, yr)
            except (ValueError, RuntimeError):
                continue
            if not months:
                continue
            out += [
                "",
                f"**{yr}년**",
                "| 월 | 간지 | 천간(십성) | 지지(십성) |",
                "|---|---|---|---|",
            ]
            for p in months:
                mm = int(p.label[5:7]) if len(p.label) >= 7 else 0
                out.append(
                    f"| {mm}월 | {_ganji_ko(p.ganji)} | {p.stem} {p.stem_ten_god} | "
                    f"{p.branch} {p.branch_ten_god} |"
                )
        return "\n".join(out)


# 주제 코드 → 한글 라벨(프레이밍 표기용). frontend themeLabel과 의미 정합.
_TOPIC_KO: dict[str, str] = {
    "career": "직업·사업운",
    "wealth": "재물운",
    "relationship": "애정·관계운",
    "health": "건강운",
    "education": "학업·시험운",
    "relocation": "이사·이동운",
    "compatibility": "궁합",
}


def _product_framing(spec: ReportSpec) -> str:
    """상품·기간 유형별 프롬프트 프레이밍 — 케이스마다 서술 태도를 명시(반복·편향 방지).

    인생총운(RPT_FULL)/지정년총운(RPT_YEAR)/지정기간 intent운(RPT_FOCUS)을 구분해, 강신호
    반복·단일 intent 편향을 프롬프트 차원에서 차단한다(2026-06-16 사용자 확정 이슈2·3).
    """
    if spec.product_code == "RPT_FULL":
        return (
            "[풀이 유형 — 인생총운] 출생–90세 생애 전체를 '나(원국) → 대운 흐름 → 인생 그래프' "
            "순서로 조망하는 풀이다(2026-11-07 개편). 1부는 원국만으로 나를 설명하며 운·시기를 "
            "쓰지 않고, 2부는 대운 단위의 큰 흐름과 대운별 상세(그 10년의 해마다 운과 주요 이벤트 "
            "후보)로 인생이 어떤 모양으로 진행되는지 보여 준다. 세운(특정 해)은 대운별 상세 안에서"
            "만 "
            "다루고 다른 섹션에서 반복하지 말 것. 각 섹션은 자기 주제에 고유한 내용으로 채운다."
        )
    if spec.product_code == "RPT_YEAR":
        y = spec.period.start[:4]
        return (
            f"[풀이 유형 — {y}년 한해풀이] 단일 연도 풀이다. 한두 개의 강한 신호(예: 특정 달의 큰 "
            "이동수)를 모든 섹션에 반복하지 말 것. 12개월 전체를 고르게 다루고, 도메인(직업·재물·"
            "관계·건강)별로 내용을 분산한다. 좋은 운만이 아니라 주의(흉)운도 함께 짚고, 각 운을 "
            "어떻게 활용·대비할지 실천 방향을 곁들인다. 단, 좋은/주의는 데이터의 등급·마커가 "
            "실제로 있는 시기에만 붙인다 — 없는 주의 시기나 좋은 시기를 균형을 위해 만들어 "
            "넣지 말 것."
        )
    topic_ko = _TOPIC_KO.get(spec.topic or "", spec.topic or "주제")
    return (
        f"[풀이 유형 — {topic_ko} 집중({spec.period.start}–{spec.period.end})] 이 주제에 집중하는 "
        "풀이다. 주제와 무관한 일반론으로 분량을 채우지 말고, 이 도메인의 신호를 시점 클러스터로 "
        "묶어 해당 기간의 흐름 중심으로 서술한다. 좋은 시기와 주의 시기를 함께 짚되, 데이터에 "
        "실제로 있는 쪽만 짚는다 — 없는 주의/기회 시기를 균형을 위해 만들어 넣지 말 것."
    )


def _topic_period(spec: ReportSpec) -> _TopicPeriodSpec:
    """ReportSpec 기간 → Topic Builder PeriodSpec(연 단위 — 모듈은 연·월 신호 사용)."""
    return _TopicPeriodSpec(
        start=spec.period.start,
        end=spec.period.end,
        granularity="year",
    )


def _topic_module_block(module_id: str, data: _ReportData, spec: ReportSpec) -> list[str]:
    """섹션 의존 Topic Builder 모듈(M01~M15) 실행 → 확정 신호·정책 톤(옵션1 배선).

    T0/T1/E* 등 비-토픽 ref는 무시. 모듈별 extras 공급, 실패는 graceful(빈 줄). findings는 점수
    확정값(새 수치 금지), tone_notes의 모듈 특화분만 정책 지침으로 싣는다(절대원칙 8 일관 적용).
    """
    if module_id not in _TOPIC_MODULES:
        return []
    period = _topic_period(spec)
    try:
        if module_id == "M07":
            # 직업 상태에 따른 사건 종류 전환(구직 중: 이직→취업 등) — 개인 채점을 거치지 않는
            # 사전계산 요약에도 같은 전환표를 적용한다(2026-11-19, 표기 전용).
            ctx = build_topic_context(
                module_id, spec.subjects, period, data.composites,
                event_key_map=profile_career_key_map(data.occupation_status),
            )
        elif module_id in ("M01", "M02", "M08", "M09", "M11", "M12", "M15"):
            ctx = build_topic_context(module_id, spec.subjects, period, data.composites)
        elif module_id in ("M03", "M04", "M05", "M06"):
            if not data.natal_ten_god_dist:
                return []
            extras: dict[str, object] = {"natal_ten_god_dist": data.natal_ten_god_dist}
            if module_id == "M05":
                # C7 D2: 자녀성 성별 분기(남명 관살·여명/미상 식상) — M05 만 받는다.
                extras["gender"] = getattr(data.marriage_resource, "gender", None)
            ctx = build_topic_context(
                module_id, spec.subjects, period, data.composites, **extras,
            )
        elif module_id == "M14":
            ctx = build_topic_context(
                module_id,
                spec.subjects,
                period,
                [],
                birth=data.birth,
                scorer=data.scorer,
                compute=calculate,
            )
        elif module_id == "M13":
            if data.partner_result is None or data.partner_summary is None:
                return []
            ctx = build_topic_context(
                module_id,
                spec.subjects,
                period,
                [],
                self_result=data.result,
                partner_result=data.partner_result,
                self_useful=data.summary.useful_gods,
                partner_useful=data.partner_summary.useful_gods,
            )
        else:  # M10 이사 복합은 별도 relocation_* 경로가 담당
            return []
    except Exception:  # noqa: BLE001 — 모듈 실패가 섹션·리포트를 막지 않도록(규칙11)
        return []
    if not ctx.findings:
        return []
    lines = [
        f"[{module_id}·{_TOPIC_MODULES[module_id]} 토픽 신호 — 엔진 확정(점수·근거 고정, "
        "표 밖 새 수치 생성 금지)]"
    ]
    lines += [f"- {f.summary} (점수 {f.score})" for f in ctx.findings[:4]]
    # 모듈 특화 정책 톤(base 톤 1줄 제외)만 표현 지침으로 — 절대원칙 8 가드 일관 적용.
    module_notes = ctx.style_rules.tone_notes[1:]
    if module_notes:
        lines.append("표현 지침(정책): " + " / ".join(module_notes))
    return lines


def _region_report_block(data: _ReportData, spec: ReportSpec) -> list[str]:
    """거주지 정보가 있으면 현 지역 평가 + 살면 좋은 지역 추천(사용자 확정). 없으면 빈 줄.

    내 용희기구신 × 지역 오행으로 현 거주지 적합을 평가하고, 읍면동 계산→시군구 surface로 추천한다.
    검수 전 초안·지형 GIS 미반영 1차 추정(단정 금지). compiled 미빌드·거주지 미설정 시 graceful.
    """
    residence = _residence_region(data.owner_id)
    if not residence:
        return []
    orch = _get_region_orchestrator()
    if orch is None:
        return []
    try:
        from saju_engines.region_recommendation_orchestrator import resolve_intent_mode
        from saju_shared_types.region_element import RegionResolution

        ug = data.summary.useful_gods
        roles = {
            "yongsin": ug.yongsin,
            "huisin": ug.heesin,
            "gisin": ug.gisin,
            "gusin": ug.gusin,
        }
        if not roles["yongsin"]:
            return []
        intent_mode = resolve_intent_mode("이사")
        eval_payload = orch.recommend_payload(  # type: ignore[attr-defined]
            orch.build_query(  # type: ignore[attr-defined]
                intent_mode=intent_mode,
                roles=roles,
                base_location=residence,
                candidate_regions=[residence],
                resolution=RegionResolution.SIGUNGU,
                top_n=1,
            )
        )
        sido = residence.split()[0] if residence.split() else None
        rec_payload = orch.recommend_payload(  # type: ignore[attr-defined]
            orch.build_query(  # type: ignore[attr-defined]
                intent_mode=intent_mode,
                roles=roles,
                base_location=residence,
                candidate_scope=sido,
                resolution=RegionResolution.EUP_MYEON_DONG,
                top_n=20,
            )
        )
    except Exception:  # noqa: BLE001 — 지역 평가 실패가 리포트를 막지 않도록
        return []
    lines = [
        "[거주 지역 평가·추천(참고) — 내 용희기구신 × 지역 오행. 검수 전 초안·지형 GIS 미반영 "
        "1차 추정, 단정 금지(실거주 만족은 생활 여건이 좌우)]"
    ]
    er = eval_payload.get("regions", [])
    if er:
        e = er[0]
        pos = "·".join(f"{f['element']}({f['role']})" for f in e["fit_summary"]["positive"])
        neg = "·".join(f"{f['element']}({f['role']})" for f in e["fit_summary"]["negative"])
        line = f"현 거주지 {residence}: 적합 {e['match_score']}"
        if pos:
            line += f" / 유리 {pos}"
        if neg:
            line += f" / 주의 {neg}"
        lines.append(line)
    surface = rec_payload.get("surface", [])
    if surface:
        recs = ", ".join(f"{g['sigungu_full_name']}(적합 {g['match_score']})" for g in surface[:5])
        lines.append(f"살면 좋은 지역(시군구 단위): {recs}")
    return lines if len(lines) > 1 else []


# 거주지 평가·추천을 싣는 섹션 — 개운·보완(F-20)·이사 방위(RL-04).
_REGION_REPORT_SECTIONS = {"F-20", "RL-04", "F-18b"}  # F-18b — 생애 개편(docs/10 3-4)


# ── P1 섹션 증거 라우팅 (2026-07-30 데굴님 확정 — 가′) ──────────────────
#
# 문제: 여러 섹션이 같은 전역/도메인 후보열을 각각 다시 출력해 '몇 개 달만 돌려쓰는'
# 결과가 됐다(실측: wealth 7섹션·career 6섹션이 후보열 완전 동일).
#
# 해법: 테마마다 증거 번들을 **한 번만** 만들고, 섹션은 named view 를 읽는다.
# 섹션이 후보를 다시 고르지 않으므로 같은 목록이 반복 출력되지 않는다.
#
# 불변식:
#   - `TIMING` 섹션은 테마당 정확히 1개(전체 대표 시점 목록의 유일한 출력 위치).
#   - `SUMMARY`·`REUSE` 는 view 를 **읽기만** 한다(재선택·재정렬 금지).
#   - `DIRECT` 는 **필터 → A′ 그룹화 → 대표 선정** 순서다. 전체 top-K 의 부분집합을
#     추출하는 방식이면 전체 순위에서 밀린 promotion·contract_document 가 자기
#     섹션에도 나타나지 못한다.
#   - companion 은 그 view **내부** 후보만 쓴다(W-04 에 windfall 이 섞이면 W-05 의
#     역할과 경계가 무너진다).
#   - facet 이 UNKNOWN 인 축으로는 세부 라우팅하지 않는다(fail-closed).
MODE_NONE = "NONE"
MODE_DIRECT = "DIRECT"
MODE_TIMING = "TIMING"
MODE_SUMMARY = "SUMMARY"
MODE_REUSE = "REUSE"
MODE_DAEWOON_ONLY = "DAEWOON_ONLY"

#: 서술 형식 — 같은 view 를 같은 포맷으로 두 번 렌더링하지 않기 위한 명시 축.
NARRATIVE_HEADLINE = "headline_summary"
NARRATIVE_PERIOD_FLOW = "period_flow_summary"
NARRATIVE_TIMING_LIST = "timing_list"


@dataclass(frozen=True)
class PeriodGroup:
    """한 시점의 그룹 — 대표 1건 + 전체 구성원 + **그 view 안에서** 압축한 전달분.

    `members` 는 감사·디버깅용 전체 보존이고 `companions` 는 프롬프트 전달분이다.
    companion 을 view 밖에서 뽑으면 섹션 의미 경계가 무너진다(W-04 에 windfall 혼입).
    """

    period: str
    representative: EventCandidate
    members: tuple[EventCandidate, ...]
    companions: tuple[EventCandidate, ...]


@dataclass(frozen=True)
class PeriodView:
    """한 관점의 시점 뷰 — 왜 이 시점이 뽑혔는지까지 보존한다(감사 가능성).

    내부를 전부 불변 컨테이너로 둔다. `frozen=True` 만으로는 dict·list 내부가 섹션
    렌더링 중 바뀔 수 있어 '실행당 1회 생성되는 SSOT' 계약이 코드로 보장되지 않는다.
    """

    view_id: str
    representatives: tuple[EventCandidate, ...]
    groups: tuple[PeriodGroup, ...]
    qualifying_event_keys: frozenset[str]
    qualifying_families: frozenset[str]
    polarity_filter: frozenset[str] | None

    def group_for(self, period: str) -> PeriodGroup | None:
        """시점의 그룹 조회."""
        return next((g for g in self.groups if g.period == period), None)


@dataclass(frozen=True)
class SectionPeriodCluster:
    """한 섹션이 표시할 기간 묶음 — 여러 view 가 같은 달을 가리킬 때 병합한다.

    표시 조립 단계이며 **점수 합산·대표 교체·view 우선순위를 만들지 않는다.** 같은
    기간의 출처(`source_view_ids`)만 병합한다. 이 단계가 없으면 J-04 처럼 두 view 를
    쓰는 섹션에서 같은 달이 한 섹션 안에 두세 번 출력된다.
    """

    period: str
    source_view_ids: tuple[str, ...]
    representatives: tuple[EventCandidate, ...]
    #: 프롬프트 전달용 — 병합 후 재압축된 최대 `_PROMPT_COMPANIONS_PER_PERIOD` 건.
    companions: tuple[EventCandidate, ...]
    #: 감사용 — 병합 전 view 별 companion 전체(압축 이전). 표시에는 쓰지 않는다.
    audit_companions: tuple[EventCandidate, ...] = ()


@dataclass(frozen=True)
class ThemeEvidenceBundle:
    """테마 증거 SSOT — 리포트 실행당 1회 생성, 이후 불변."""

    timing_overview: PeriodView
    opportunity: PeriodView
    risk: PeriodView
    section_views: Mapping[str, PeriodView]

    def view(self, view_id: str) -> PeriodView | None:
        """named view 조회. 없으면 `None` — 호출부는 전역 후보로 대체하지 않는다."""
        if view_id == "timing_overview":
            return self.timing_overview
        if view_id == "opportunity":
            return self.opportunity
        if view_id == "risk":
            return self.risk
        return self.section_views.get(view_id)


def _compress_cluster_companions(
    representatives, companions
) -> tuple[EventCandidate, ...]:
    """다중 view 병합 후 companion 재압축.

    view 내부에서는 상한·중복 제거를 지키지만, 같은 달을 가리키는 두 view 를 이어
    붙이면 2+2 가 되고 같은 `event_key` 가 겹친다(실측: 상한초과 1 · 중복 1).

    정렬은 기존 `_CANDIDATE_RANK_KEY` 오름차순이다 — 이 키는 음수를 반환하므로
    오름차순이 상위다(`reverse=True` 를 쓰면 최하위가 앞에 온다).
    """
    rep_ids = {id(c) for c in representatives}
    rep_keys = {str(c.event_key) for c in representatives}
    out: list[EventCandidate] = []
    seen_ids: set[int] = set()
    seen_keys: set[str] = set()
    for c in sorted(companions, key=_CANDIDATE_RANK_KEY):
        cid, key = id(c), str(c.event_key)
        if cid in rep_ids or key in rep_keys:
            continue                       # 대표와 겹치는 것은 부수로 내지 않는다
        if cid in seen_ids or key in seen_keys:
            continue
        out.append(c)
        seen_ids.add(cid)
        seen_keys.add(key)
        if len(out) >= _PROMPT_COMPANIONS_PER_PERIOD:
            break
    return tuple(out)


def _section_period_clusters(
    views: tuple[PeriodView, ...]
) -> tuple[SectionPeriodCluster, ...]:
    """여러 view 를 기간별로 묶는다(재선택·재순위 없음, 출처만 병합)."""
    order: list[str] = []
    acc: dict[str, dict[str, list]] = {}
    for view in views:
        for g in view.groups:
            if g.period not in acc:
                acc[g.period] = {"views": [], "reps": [], "cos": []}
                order.append(g.period)
            slot = acc[g.period]
            if view.view_id not in slot["views"]:
                slot["views"].append(view.view_id)
            slot["reps"].append(g.representative)
            slot["cos"].extend(g.companions)
    return tuple(
        SectionPeriodCluster(
            period=period,
            source_view_ids=tuple(acc[period]["views"]),
            representatives=tuple(acc[period]["reps"]),
            companions=_compress_cluster_companions(
                acc[period]["reps"], acc[period]["cos"]
            ),
            audit_companions=tuple(acc[period]["cos"]),
        )
        for period in sorted(order)
    )


@dataclass(frozen=True)
class SectionEvidencePolicy:
    """섹션이 증거를 **어떻게 소비하는지**. 사건 판정 규칙이 아니다."""

    mode: str
    view_ids: tuple[str, ...] = ()
    narrative_mode: str | None = None
    #: `broad_only` — facet 이 미확정이라 넓은 의미까지만 서술한다.
    detail_level: str | None = None
    #: claim 정책 ID. **claim 문자열은 여기 두지 않는다** — 이름이 두 곳에 있으면
    #: drift 가 난다. 실제 허용·금지 목록은 SECTION_CLAIM_POLICIES 가 SSOT.
    claim_policy_id: str | None = None


def _filter_pool(
    pool: list[EventCandidate],
    *,
    event_keys: frozenset[str] | None = None,
    polarities: tuple[str, ...] | None = None,
) -> list[EventCandidate]:
    """섹션 조건으로 canonical 풀을 좁힌다. 정렬은 입력 순서(기존 순위)를 유지한다."""
    out = pool
    if event_keys is not None:
        out = [c for c in out if str(c.event_key) in event_keys]
    if polarities is not None:
        out = [c for c in out if str(c.polarity) in polarities]
    return out


def _build_period_view(
    pool: list[EventCandidate],
    *,
    view_id: str,
    event_keys: frozenset[str] | None = None,
    polarities: tuple[str, ...] | None = None,
    limit: int = _TOP_CANDIDATES,
    side_of: SideOf | None = None,
) -> PeriodView:
    """**필터 → A′ 시점 그룹화 → 대표 선정** 순서로 뷰를 만든다.

    전체 top-K 의 부분집합을 뽑는 방식이 아니다 — 그렇게 하면 전체 순위에서 밀린
    후보가 자기 섹션에서도 대표가 되지 못한다.

    쪽별 배분(2027-01-01 후속): `side_of` 가 있고 극성으로 좁히지 않은 뷰는 시점 대표 전체를
    유리·불리·섞임으로 먼저 나눠 구성 비율대로 `limit` 칸을 채운다(`asked_side.select_by_side`,
    각 쪽 안에서는 기존 순위 순). 종전에는 쪽을 가르기 전에 순위 상위 `limit` 시점으로 잘라,
    6년 창(72달)에서는 유리한 달이 34개인 기간에도 실린 8시점이 모두 불리한 달이었다 — 같은
    섹션의 [기간 구성] 줄·[추천 시기] 줄과 어긋났다. 추천 시기 후보(가능성 하한 이상·유리 쪽,
    부담 사건 제외)가 유리 쪽 칸에서 밀렸으면 그 쪽 끝자리와 바꿔 넣는다(`keep_recommended`).
    극성으로 좁힌 뷰(기회·주의)는 필터가 이미 쪽을 정하므로 종전대로 순위 상위다.
    `SAJU_ASKED_SIDE_ENABLED=false` 면 종전 규칙이다.

    Args:
        pool: 기존 순위로 정렬된 canonical 풀.
        view_id: 뷰 식별자.
        event_keys: 사건 키 필터(없으면 전체).
        polarities: 극성 필터(없으면 전체).
        limit: 고유 시점 상한.
        side_of: 후보 → 쪽 판정. None 이면 쪽별 배분을 하지 않는다.
    """
    scoped = _filter_pool(pool, event_keys=event_keys, polarities=polarities)
    if side_of is not None and polarities is None and period_v2_config.ASKED_SIDE_ENABLED:
        # 추천 시기 줄(`side_lines`)이 가리키는 시기는 목록에 남긴다 — 유리 쪽 칸 안에서만 바꾼다.
        reps, groups = _representatives_by_side(scoped, limit, side_of, keep_recommend=True)
    else:
        reps, groups = _period_representatives(scoped, limit, _CANDIDATE_RANK_KEY)
    by_period = {c.period: c for c in reps}
    built: list[PeriodGroup] = []
    for period, members in groups.items():
        rep = by_period[period]
        # companion 압축은 **이 view 안에서** 한다 — 같은 event_key 중복은 한 번만.
        seen: list[EventCandidate] = []
        for m in sorted(members, key=_CANDIDATE_RANK_KEY):
            key = str(m.event_key)
            if key == str(rep.event_key):
                continue
            if any(str(x.event_key) == key for x in seen):
                continue
            seen.append(m)
        built.append(PeriodGroup(
            period=period, representative=rep, members=tuple(members),
            companions=tuple(seen[:_PROMPT_COMPANIONS_PER_PERIOD]),
        ))
    fams = {str(event_facets(str(c.event_key))["event_family"]) for c in scoped}
    return PeriodView(
        view_id=view_id,
        representatives=tuple(reps),
        groups=tuple(built),
        qualifying_event_keys=frozenset(str(c.event_key) for c in scoped),
        qualifying_families=frozenset(fams),
        polarity_filter=frozenset(polarities) if polarities else None,
    )


#: 테마별 섹션 view 정의 — 의미가 확정된 event_key 만 연결한다(가′).
_THEME_SECTION_VIEWS: dict[str, dict[str, frozenset[str]]] = {
    "wealth": {
        # facet subtype 미확정 — 넓은 '재물 변화' 까지만(W-04 broad_only).
        "wealth_change": frozenset({"wealth_change"}),
        "windfall": frozenset({"windfall"}),
    },
    "career": {
        "career_transition": frozenset({
            "career_change", "job_gain", "promotion",
            "business_start", "business_expansion",
        }),
        "contract_document": frozenset({"contract_document"}),
        "career_risk": frozenset({
            "legal_conflict", "social_conflict", "preparation_delay",
            "career_leave",  # 2026-10-29 휴직(복귀 전제) — 이탈이 아니라 주의·쉼 신호로 묶는다
        }),
    },
    "relationship": {
        # marriage_signal 은 공식화 성격이라 '인연 변화' 에 자동 포함하지 않는다.
        "relationship_shift": frozenset({"new_relationship", "relationship_change"}),
    },
    "relocation": {
        "relocation_signal": frozenset({"relocation"}),
    },
}

_FAVORABLE = (str(EventPolarity.POSITIVE),)
_ADVERSE_MIXED = (
    str(EventPolarity.NEGATIVE_OR_FORCED), str(EventPolarity.CONDITIONAL),
)

#: 섹션 증거 정책. 테마당 TIMING 1개(계약 테스트가 고정).
_SECTION_EVIDENCE_POLICY: dict[str, SectionEvidencePolicy] = {
    # ── 재물 ──
    "W-01": SectionEvidencePolicy(
        MODE_SUMMARY, ("timing_overview",), NARRATIVE_HEADLINE),
    "W-02": SectionEvidencePolicy(MODE_NONE),
    "W-03": SectionEvidencePolicy(MODE_NONE),
    "W-04": SectionEvidencePolicy(
        MODE_DIRECT, ("wealth_change",), detail_level="broad_only",
        claim_policy_id=CLAIM_POLICY_WEALTH_BROAD,
    ),
    "W-05": SectionEvidencePolicy(
        MODE_DIRECT, ("windfall",), claim_policy_id=CLAIM_POLICY_WINDFALL_ONLY),
    "W-06": SectionEvidencePolicy(
        MODE_SUMMARY, ("timing_overview",), NARRATIVE_PERIOD_FLOW),
    "W-07": SectionEvidencePolicy(
        MODE_TIMING, ("timing_overview",), NARRATIVE_TIMING_LIST),
    "W-08": SectionEvidencePolicy(
        MODE_REUSE, ("timing_overview", "wealth_change", "windfall")),
    "W-09": SectionEvidencePolicy(MODE_NONE),
    # ── 직업 ──
    "J-01": SectionEvidencePolicy(
        MODE_SUMMARY, ("timing_overview",), NARRATIVE_HEADLINE),
    "J-02": SectionEvidencePolicy(MODE_NONE),
    "J-03": SectionEvidencePolicy(MODE_NONE),
    "J-04": SectionEvidencePolicy(
        MODE_DIRECT, ("career_transition", "contract_document")),
    "J-05": SectionEvidencePolicy(
        MODE_SUMMARY, ("timing_overview",), NARRATIVE_PERIOD_FLOW),
    "J-06": SectionEvidencePolicy(
        MODE_TIMING, ("timing_overview",), NARRATIVE_TIMING_LIST),
    "J-07": SectionEvidencePolicy(
        MODE_REUSE, ("timing_overview", "career_transition", "career_risk")),
    "J-08": SectionEvidencePolicy(MODE_NONE),
    # ── 애정 ──
    "R-01": SectionEvidencePolicy(
        MODE_SUMMARY, ("timing_overview",), NARRATIVE_HEADLINE),
    "R-02": SectionEvidencePolicy(MODE_NONE),
    "R-03": SectionEvidencePolicy(MODE_NONE),
    "R-04": SectionEvidencePolicy(MODE_DIRECT, ("relationship_shift",)),
    "R-05": SectionEvidencePolicy(
        MODE_SUMMARY, ("timing_overview",), NARRATIVE_PERIOD_FLOW),
    "R-06": SectionEvidencePolicy(
        MODE_TIMING, ("timing_overview",), NARRATIVE_TIMING_LIST),
    "R-07": SectionEvidencePolicy(
        MODE_REUSE, ("timing_overview", "relationship_shift")),
    "R-08": SectionEvidencePolicy(MODE_NONE),
    # ── 궁합 ──
    "RP-01": SectionEvidencePolicy(MODE_NONE),
    "RP-02": SectionEvidencePolicy(MODE_NONE),
    "RP-03": SectionEvidencePolicy(MODE_NONE),
    "RP-04": SectionEvidencePolicy(MODE_NONE),
    "RP-05": SectionEvidencePolicy(MODE_NONE),
    "RP-06": SectionEvidencePolicy(
        MODE_SUMMARY, ("timing_overview",), NARRATIVE_PERIOD_FLOW),
    "RP-07": SectionEvidencePolicy(
        MODE_TIMING, ("timing_overview",), NARRATIVE_TIMING_LIST),
    "RP-08": SectionEvidencePolicy(MODE_REUSE, ("risk",)),
    "RP-09": SectionEvidencePolicy(
        MODE_REUSE, ("timing_overview", "opportunity")),
    # ── 이사 ──
    "RL-01": SectionEvidencePolicy(
        MODE_SUMMARY, ("timing_overview",), NARRATIVE_HEADLINE),
    "RL-02": SectionEvidencePolicy(MODE_NONE),
    "RL-03": SectionEvidencePolicy(MODE_NONE),
    "RL-04": SectionEvidencePolicy(MODE_DIRECT, ("relocation_signal",)),
    # 계약 후보가 relocation 풀에 0건이라 DIRECT 로 두면 항상 비거나 career 풀을
    # 끌어오게 된다 — REUSE 로 바꾸고 계약 문제 발생 단정을 금지한다.
    "RL-05": SectionEvidencePolicy(
        MODE_REUSE, ("risk",), claim_policy_id=CLAIM_POLICY_RELOCATION_CHECK),
    "RL-06": SectionEvidencePolicy(
        MODE_TIMING, ("timing_overview",), NARRATIVE_TIMING_LIST),
    "RL-07": SectionEvidencePolicy(
        MODE_REUSE, ("relocation_signal", "risk", "timing_overview")),
    "RL-08": SectionEvidencePolicy(MODE_NONE),
}


def build_theme_evidence_bundle(
    pool: list[EventCandidate], topic: str | None, side_of: SideOf | None = None,
) -> ThemeEvidenceBundle:
    """테마 증거 번들 — 리포트 실행당 **1회** 생성한다.

    각 view 는 canonical 풀에서 자기 조건으로 필터한 뒤 A′ 그룹화를 거친다. 전체
    top-K 의 부분집합을 추출하는 방식이 아니므로, 전체 순위에서 밀린 후보도 자기
    섹션에서는 대표가 될 수 있다.

    Args:
        pool: 기존 순위로 정렬된 canonical 풀.
        topic: 테마 주제.
        side_of: 후보 → 쪽 판정 — 시점 목록 뷰와 사건 키 뷰의 대표 시점을 쪽별로 배분한다
            (`_build_period_view`). 기회·주의 뷰는 극성 필터가 쪽을 정하므로 쓰지 않는다.
    """
    views = {
        vid: _build_period_view(pool, view_id=vid, event_keys=keys, side_of=side_of)
        for vid, keys in _THEME_SECTION_VIEWS.get(topic or "", {}).items()
    }
    return ThemeEvidenceBundle(
        timing_overview=_build_period_view(pool, view_id="timing_overview", side_of=side_of),
        opportunity=_build_period_view(
            pool, view_id="opportunity", polarities=_FAVORABLE
        ),
        risk=_build_period_view(pool, view_id="risk", polarities=_ADVERSE_MIXED),
        # frozen 만으로는 내부 dict 가 렌더링 중 바뀔 수 있다 — 복사 후 읽기 전용.
        section_views=MappingProxyType(dict(views)),
    )


#: 모드별 표시 기간 상한. TIMING 만 전체를 낸다 — '테마당 전체 목록 1개' 불변식이
#: 형식상만 성립하지 않게 하려면 DIRECT·REUSE 도 표현을 좁혀야 한다. 기존 view 순서
#: 상위를 쓰므로 새 점수·타이브레이크가 아니다.
_MODE_PERIOD_LIMIT: dict[str, int | None] = {
    MODE_TIMING: None,      # 전체
    MODE_DIRECT: 2,
    MODE_REUSE: 2,
    MODE_SUMMARY: 0,        # 개별 달 나열 금지
}


def section_claim_policy(
    policy: SectionEvidencePolicy,
) -> SectionClaimPolicy | None:
    """evidence 정책의 claim 정책 ID 를 실제 정책으로 해소한다.

    ID 가 없으면 `None`(claim 제한 없는 섹션). ID 가 있는데 등록돼 있지 않으면
    조용히 통과시키지 않고 예외로 드러낸다 — fail closed.
    """
    if policy.claim_policy_id is None:
        return None
    resolved = SECTION_CLAIM_POLICIES.get(policy.claim_policy_id)
    if resolved is None:
        raise KeyError(
            f"UNKNOWN_CLAIM_POLICY_ID: {policy.claim_policy_id}"
        )
    return resolved


def _dedupe_candidates(items) -> tuple[EventCandidate, ...]:
    """같은 후보 객체를 한 번만 남긴다. `EventCandidate` 는 해시 불가라 동일성 기준.

    `(period, event_key)` 를 키로 쓰지 않는다 — 같은 달·같은 키에 신호원이 다른 여러
    후보가 있을 수 있어 선택하지 않은 후보의 근거까지 끌려온다.
    """
    out: list[EventCandidate] = []
    seen: set[int] = set()
    for c in items:
        if id(c) not in seen:
            seen.add(id(c))
            out.append(c)
    return tuple(out)


#: 요약형 섹션(첫 장 결론·기간 종합)이 근거 블록에 싣는 시점 수.
_SUMMARY_SUPPORT_PERIODS = 2


def _core_clusters(
    clusters: tuple[SectionPeriodCluster, ...], limit: int, side_of: SideOf,
) -> tuple[SectionPeriodCluster, ...]:
    """시점 클러스터에서 핵심 `limit` 개를 고른다(표시는 시점순).

    핵심은 순위 상위 시점이다(2027-01-01 교정) — 클러스터가 시점순이라 종전에는 가장 이른
    `limit` 개가 '핵심'으로 실렸다. 대표의 순위 키로 고르고, 유리·불리가 함께 있으면 구성 비율대로
    나눠 각 쪽 안에서 순위 상위를 싣는다(채팅과 같은 공용 함수 `asked_side.select_by_side`).
    한쪽만 있는 view(주의 관점 등)는 그 쪽의 순위 상위 `limit` 개다.
    `SAJU_ASKED_SIDE_ENABLED=false` 면 종전 규칙(시점순 앞 `limit` 개)이다.

    Args:
        clusters: 시점순 클러스터.
        limit: 고를 시점 수(0 이면 빈 튜플).
        side_of: 후보 → 쪽 판정.
    """
    if not period_v2_config.ASKED_SIDE_ENABLED:
        return clusters[:limit]
    by_rep = {id(cl.representatives[0]): cl for cl in clusters if cl.representatives}
    reps = sorted(
        (cl.representatives[0] for cl in clusters if cl.representatives),
        key=_CANDIDATE_RANK_KEY,
    )
    top = [by_rep[id(c)] for c in select_by_side(reps, SIDE_OVERALL, limit, side_of)]
    return tuple(sorted(top, key=lambda cl: cl.period))


@dataclass(frozen=True)
class PolicyEvidenceResult:
    """정책 렌더링 결과 — 표시 내용과 근거 범위를 **일치**시키기 위한 반환값.

    `support_candidates` 는 실제로 렌더링된 기간을 뒷받침하는 후보만 담는다. view 의
    전체 그룹을 근거 블록에 넘기면 사용자에게 보이지 않는 후보 반복과 토큰 증가가 남는다.
    """

    lines: tuple[str, ...]
    period_clusters: tuple[SectionPeriodCluster, ...]
    support_candidates: tuple[EventCandidate, ...]


def _policy_evidence(
    data: _ReportData, policy: SectionEvidencePolicy, section_id: str = ""
) -> PolicyEvidenceResult:
    """정책이 지정한 named view 로 표시 lines·기간 클러스터·근거 범위를 만든다.

    section_id 는 배경 evidence 주입 기록용이다(감사 안전 문장 분기).
    """
    bundle = data.evidence_bundle
    if bundle is None:
        return PolicyEvidenceResult((), (), ())
    resolved = tuple(
        v for v in (bundle.view(vid) for vid in policy.view_ids) if v is not None
    )
    present = tuple(v for v in resolved if v.groups)
    if not present:
        return PolicyEvidenceResult(
            (
                "",
                "[시점 근거 없음 — 이 섹션 조건에 해당하는 운 후보가 없다. 특정 달·"
                "연도를 지목하지 말고 원국 구조와 일반 대응으로만 서술할 것. 다른 "
                "사건군의 시점을 끌어와 채우지 말 것]",
            ), (), (),
        )
    clusters = _section_period_clusters(present)
    limit = _MODE_PERIOD_LIMIT.get(policy.mode)
    shown = clusters if limit is None else _core_clusters(clusters, limit, data.side_of)
    support = _dedupe_candidates(
        [c for cl in shown for c in cl.representatives]
        + [c for cl in shown for c in cl.companions]
    )
    lines: list[str] = [""]
    if policy.mode == MODE_SUMMARY:
        # 개별 달을 내지 않는다 — 연도 축으로만 압축한다.
        years = sorted({cl.period[:4] for cl in clusters})
        lines.append(
            "[흐름 요약용 근거 — 개별 달을 나열하지 말 것. 신호가 걸린 해: "
            + ", ".join(years)
            + f" (총 {len(clusters)}개 시점). 연도·구간 흐름으로만 압축해 서술할 것]"
        )
        # 요약을 뒷받침하는 범위만 근거로 쓴다(상위 2개). 상위는 순위 상위 시점이고 유리·불리가
        # 함께 있으면 쪽별로 나눈다(2027-01-01 후속 2 — 직접 서술·재사용 섹션의 핵심 2개와 같은
        # 규칙). 클러스터가 시점순이라 종전에는 가장 이른 두 시점의 근거만 실려, 머리말은 여섯 해를
        # 적는데 합 작용·구조 변화 블록은 첫 해 두 달 것이었다.
        support = _dedupe_candidates(
            c
            for cl in _core_clusters(clusters, _SUMMARY_SUPPORT_PERIODS, data.side_of)
            for c in cl.representatives
        )
    else:
        label = {
            MODE_TIMING: "[주목할 시점 — 이 테마의 대표 시점 전체 목록]",
            MODE_DIRECT: (
                "[이 섹션 조건의 핵심 시기 — 전체 목록이 아니다. 나머지 후보는 "
                "'그 밖에도 약한 신호가 분산됨' 정도로만 요약할 것]"
            ),
            MODE_REUSE: (
                "[앞서 확정된 근거 재사용 — 새 시점 목록을 만들지 말 것. 아래 기간에 "
                "대한 대응·주의로만 서술할 것]"
            ),
        }.get(policy.mode, "[시점 근거]")
        lines.append(label)
        # CDS 리포트 배선(2026-08-21) — 시점별 상대 순위·결실 뉘앙스·검토월 병기
        # (채팅 패리티, 표기 전용). rank 기준 pool은 도메인 기간 대표 집합.
        _cds_domain = _SECTION_DOMAIN.get(section_id, "")
        # 기간 구성·추천 시기(2027-01-01) — 시기를 고르는 섹션(전체 목록)에 싣는다. 진입 시기
        # 두 칸이 붙는 섹션은 추천 문장을 두 칸 지시문이 맡는다.
        if policy.mode == MODE_TIMING and _cds_domain:
            lines += data.side_lines(
                _cds_domain, recommend=section_id not in _ENTRY_WINDOW_SECTIONS,
            )
        if _cds_domain and _cds_domain not in data._domain_rank:
            data.domain_candidates(_cds_domain)  # rank map 채움(선별 결과는 미사용)
        _rank_map = data._domain_rank.get(_cds_domain, {})
        for cl in shown:
            reps = ", ".join(
                dict.fromkeys(str(c.event_key) for c in cl.representatives)
            )
            line = f"{cl.period}: {reps} (근거 관점 {', '.join(cl.source_view_ids)})"
            if cl.period in _rank_map:
                _r, _tied, _n = _rank_map[cl.period]
                line += (
                    f" · 기간 내 상대 {_r}/{_n}위{'(공동)' if _tied else ''}"
                    "(절대 강도와 별개)"
                )
            _rep0 = cl.representatives[0] if cl.representatives else None
            if _rep0 is not None:
                _cat, _nnote, _rev = candidate_semantics(
                    _rep0, data._ganji_by_label.get(cl.period, ""), data.fav_map,
                    data._day_master(),
                )
                _marker = {
                    "unfavorable": "⚠계약·결실 불리",
                    "leak": "⚠천간 길신 누설",
                    "tonggwan": "↗통관 순화",
                    "overflow": OVERFLOW_MARKER,
                }.get(_cat, "")
                if _marker:
                    line += f" · {_marker}"
                if _rev:
                    line += " · 검토월(공망 충발 — 조사·조건 확인까지)"
                if period_v2_config.ASKED_SIDE_ENABLED:
                    # 결과 유불리(2027-01-01) — 채팅 후보 줄의 '결과 유불리'와 같은 밴드.
                    # 간지 역할 표지(⚠계약·결실 불리 등)와 맞서는 달은 '섞임'으로 적는다.
                    _side0 = data.side_of(_rep0)
                    if _side0 == POS:
                        line += " · 결과 유리"
                    elif _side0 == NEG:
                        line += " · 결과 불리(주의)"
                    else:
                        line += " · 유불리 섞임"
            if cl.companions:
                cos = ", ".join(
                    dict.fromkeys(candidate_brief(c) for c in cl.companions)
                )
                line += f" / 같은 시점 함께 나타나는 신호: {cos}"
            lines.append(line)
        if limit is not None and len(clusters) > limit:
            lines.append(
                f"(이 섹션은 핵심 {limit}개만 다룬다. 나머지 {len(clusters) - limit}개 "
                "시점은 전체 목록 섹션에서 다루므로 여기서 나열하지 말 것)"
            )
    # 장기 대운 배경 — **이 섹션이 실제로 고른 시점**만. 본문에서 시점 문자열을 되짚지
    # 않고 클러스터의 canonical period key 로만 조회한다. SUMMARY 는 개별 달을 내지
    # 않으므로 배경도 붙이지 않는다(연도 축 압축과 층이 맞지 않는다).
    # **주입도 모드로 막는다.** current 에서 블록만 넣어도 LLM 입력이 달라져 출력이
    # 바뀐다 — 'current 모드 출력 불변'은 patch 를 끄는 것만으로는 지켜지지 않는다.
    if (
        active_event_engine_flags().daewoon_hwa_mode is DaewoonHwaMode.POST_SELECTION
        and policy.mode != MODE_SUMMARY
        and data.daewoon_backgrounds
    ):
        bg_lines = background_evidence_block(
            [cl.period for cl in shown],
            data.daewoon_backgrounds,
            # _ReportData 는 리포트 1건(=테마 1개)당 하나라 요청 로컬 집합이 곧
            # '테마 identity + 시점 + 방향' 키다. 같은 배경을 여러 섹션이 반복
            # 서술하면 실제보다 강한 신호처럼 읽힌다.
            already_described=data._bg_described,
        )
        if bg_lines:
            lines += bg_lines
            if section_id:
                data.bg_injected_sections.add(section_id)
    if policy.detail_level == "broad_only":
        lines.append(
            "이 사건은 '변화가 두드러지는 시기' 까지만 보장한다 — 변화의 세부 형태·"
            "방향을 단정하지 말 것."
        )
    claim_pol = section_claim_policy(policy)
    if claim_pol is not None:
        directive = claim_directive(claim_pol)
        if directive:
            lines.append(directive)
    return PolicyEvidenceResult(tuple(lines), shown, support)


def _policy_evidence_lines(
    data: _ReportData, policy: SectionEvidencePolicy
) -> list[str]:
    """`_policy_evidence` 의 lines 만 반환하는 호환 래퍼(진단·테스트용)."""
    return list(_policy_evidence(data, policy).lines)


# 테마 FOCUS의 '기간 종합' 섹션 — 연도별 상세 페이지를 그 뒤에 삽입한다(2026-08-13).
_FOCUS_SPECTRUM_BASE: dict[str, str] = {
    "wealth": "W-06",
    "career": "J-05",
    "relationship": "R-05",
    "relocation": "RL-06",
}


def _expand_report_plans(plans: list[SectionPlan], data: _ReportData) -> list[SectionPlan]:
    """고정 목차의 동적 분할 페이지 확장(docs/10 — 2026-08-13 확정, 확장 규칙 자체가 규격).

    - RPT_FULL: F-14 뒤 십년 풀이 페이지(F-14-D*, 현재 대운~90세 창 대운당 1페이지).
    - RPT_YEAR: Y-05(월별 흐름)를 절기 기준 상반기(寅~未월 = 입춘 2월~7월)·하반기(申~丑월 =
      8월~다음해 1월) 2페이지로 교체 — 12개월 전부를 한 섹션에서 다루기 어렵던 문제의 구조
      해소. 월운 라벨(luck_months)이 입춘부터 열두 달(y-02 … (y+1)-01)이라 양력 1~6/7~12 로
      자르면 다음 해 1월(丑월)이 빠지고 전년 丑월이 섞였다(2026-10-08 데굴님 지적·승인).
    - RPT_FOCUS: '기간 종합' 섹션 뒤에 예측 창 연도당 1페이지(연도별 상세) 삽입 —
      특정 달·해만 반복되지 않도록 전 연도에 상세 지면을 배정.

    plan 계층(build_section_plans)은 spec만 알아 순수 유지 — 잔여 대운 수·예측 연도는
    명식·기준일 데이터가 필요해 이 확장 훅(리포트 1건 데이터 준비 후)에서 수행한다.
    """
    spec = data._spec
    if spec.product_code == "RPT_YEAR":
        year_s = spec.period.start[:4]
        if not year_s.isdigit():
            return plans
        y = int(year_s)
        out: list[SectionPlan] = []
        for p in plans:
            if p.section_id != "Y-05":
                # '올해 한눈에' 등 규격 제목의 '올해'를 선택 연도로 표기(2026-10-08 데굴님 요청).
                out.append(p.model_copy(update={"title": _year_title(p.title, y)}))
                continue
            # 절기 기준 반기(2026-10-08): 상반기 = y-02..y-07(寅~未), 하반기 = y-08..y-12 +
            # (y+1)-01(申~丑).
            halves = (
                ("H1", "상반기(입춘 2월–7월)", [f"{y}-{m:02d}" for m in range(2, 8)]),
                ("H2", "하반기(8월–다음해 1월)",
                 [f"{y}-{m:02d}" for m in range(8, 13)] + [f"{y + 1}-01"]),
            )
            for half, label, months in halves:
                sid = f"Y-05-{half}"
                data.month_page_windows[sid] = (
                    set(months),
                    f"{y}년 {label}의 6개 달 — 절기(입춘–입춘) 기준",
                )
                out.append(
                    SectionPlan(
                        section_id=sid,
                        title=f"월별 흐름 — {label}",
                        module_calls=list(p.module_calls),
                        target_chars=TargetChars(min=900, max=2_900),
                        depends_on=["Y-02"],
                    )
                )
        return out

    if spec.product_code == "RPT_FOCUS":
        base = (
            "RP-06"
            if is_pair_relationship(spec)
            else _FOCUS_SPECTRUM_BASE.get(spec.topic or "", "C-03")
        )
        if not any(p.section_id == base for p in plans):
            return plans
        years = _forecast_years(spec, data.today)
        _pair = data.partner_scored is not None
        out = []
        for p in plans:
            if p.section_id == "RP-02" and data.non_romantic_pair:
                # 비연애 관계(부모·자식·가족·친구·직장) 궁합 — 애정 성향이 아니라 관계 성향
                # (2026-10-15 데굴님 승인 ④; 지시문은 _RP02_NON_ROMANTIC_GUIDE).
                p = p.model_copy(update={"title": "나의 관계 성향"})
            out.append(p)
            if p.section_id != base:
                continue
            for y in years:
                sid = f"{base}-Y{y}"
                data.year_page_years[sid] = y
                data.month_page_windows[sid] = (
                    {f"{y}-{m:02d}" for m in range(1, 13)},
                    f"{y}년 12개월",
                )
                # 궁합 모드는 두 사람 라벨을 제목에 — 누구 이야기인지 페이지에서 보이게(④).
                _ytitle = (
                    f"연도별 상세 — {y}년 · {data.self_label}·{data.partner_label}"
                    if _pair else f"연도별 상세 — {y}년"
                )
                out.append(
                    SectionPlan(
                        section_id=sid,
                        title=_ytitle,
                        module_calls=[],
                        target_chars=TargetChars(min=900, max=2_900),
                        depends_on=list(p.depends_on),
                    )
                )
        return out

    if spec.product_code != "RPT_FULL":
        return plans
    lc = data.result.luck_cycles
    if (
        lc is None
        or not lc.daewoon_table
        or data.lifetime_window is None
        or not any(p.section_id == "F-14" for p in plans)
    ):
        return plans
    lo_year, hi_year = data.lifetime_window
    # 총운 개편(2026-11-07 데굴님 결정 2): **첫 대운부터** 90세 창 끝까지 대운당 1페이지 — 과거
    # 대운도 포함해야 대운 단위 입력으로 그 10년 세운의 주요 이벤트를 잡아낸다. 첫 페이지는
    # 출생~유년(첫 대운 이전)까지 창에 넣는다.
    rows = [d for d in lc.daewoon_table if d.approx_start_date.year <= hi_year]
    if not rows:
        return plans
    _cur = lc.current_daewoon_index
    out = []
    decade_ids: list[str] = []
    for p in plans:
        out.append(p)
        if p.section_id != "F-14":
            continue
        for k, d in enumerate(rows, start=1):
            sid = f"F-14-D{k}"
            y0 = lo_year if k == 1 else d.approx_start_date.year
            y1 = min(d.approx_end_date.year - 1, hi_year)
            data.decade_windows[sid] = (y0, y1, d.ganji, d.start_age)
            data.decade_index[sid] = d.index
            decade_ids.append(sid)
            status = (
                "" if _cur is None
                else " · 현재" if d.index == _cur
                else " · 지남" if d.index < _cur
                else " · 예정"
            )
            out.append(
                SectionPlan(
                    section_id=sid,
                    title=f"대운별 상세 — {_ganji_ko(d.ganji)} 대운"
                    f"({d.start_age}–{d.start_age + 9}세{status})",
                    module_calls=[],
                    target_chars=TargetChars(min=900, max=2_900),
                    depends_on=["F-04"],
                )
            )
    # 인생 흐름 종합(F-14b)은 모든 대운 페이지 완료 후(산출 통합) — F-21은 F-14b 뒤(plan 규칙).
    for p in out:
        if p.section_id == "F-14b":
            p.depends_on = [*p.depends_on, *decade_ids]
    return out


def build_section_context(
    plan: SectionPlan, spec: ReportSpec, data: _ReportData, *, reduction_level: int = 0
) -> SectionContext:
    """섹션 1개의 실데이터 컨텍스트(docs/06 계약 + docs/10 검사 기준).

    reduction_level>0 — Context Reduction(report 경로, docs/09 L333). 섹션 입력이 토큰 상한을
    넘을 때만 generate_fn이 단계를 올려 재호출한다. 1단계=다년 월별 흐름을 ★주목 달로 축소,
    2단계=연도별 흐름도 ★주목 해로 축소. 상한 내 섹션은 reduction_level=0(전체 유지).
    """
    yongsin = (
        data.summary.useful_gods.yongsin[0]
        if plan.section_id in YONGSIN_SECTIONS and data.summary.useful_gods.yongsin
        else None
    )
    sid = plan.section_id
    if data.hour_unknown and sid in _SECTION_GUIDES_HOUR_UNKNOWN:
        guide = _SECTION_GUIDES_HOUR_UNKNOWN[sid]  # 시주 의존 섹션의 3주 모드 지침(2026-10-06)
    elif sid == "RP-02" and data.non_romantic_pair:
        guide = _RP02_NON_ROMANTIC_GUIDE  # 부모·친구·직장 상대 — 애정 성향 대신 관계 성향
    elif sid in _SECTION_GUIDES:
        guide = _SECTION_GUIDES[sid]
    elif sid.startswith("F-14-D"):
        guide = _DECADE_PAGE_GUIDE
    elif sid.startswith("Y-05-H"):
        guide = _HALF_YEAR_PAGE_GUIDE
    elif sid in data.year_page_years:
        guide = _FOCUS_YEAR_PAGE_GUIDE
    else:
        guide = _DEFAULT_GUIDE
    is_natal_section = sid in _NATAL_SECTIONS
    lines = list(data.prefix_lines)
    lines += data.tense_anchor_lines(spec)  # '오늘'·시제 사실 주입(시제 추론 불요)
    lines += ["", _product_framing(spec)]  # 케이스별 프레이밍(반복·편향 방지)
    lines += [
        "",
        f"[섹션 과제 — {sid}. {plan.title}]",
        f"분량: {plan.target_chars.min}–{plan.target_chars.max}자(공백 포함).",
        guide,
        "입력에 없는 간지·점수·연도를 만들지 말 것. 단정(결과를 확정하는 어미)만 금지 — 구체 "
        "사건명에 '…할 수 있다'를 붙인 가능성형이 기본 서술이다.",
        "인사말·원국 전체 재설명은 생략하고(앞 섹션에서 1회면 충분) 이 섹션 과제에 바로 집중할 것.",
        "첫 문장을 '○○님은 …한 사주/일간/성향' 류 명식 공통 묘사로 시작하지 말 것 — 독자는 "
        "앞 페이지에서 같은 소개를 이미 읽었다. 이 섹션 주제의 구체 내용으로 바로 시작하고, "
        "명식 근거는 본문 중간에 필요한 만큼만 인용한다.",
        "지면 절약: 문단은 빈 줄 하나로만 구분하고 연속 빈 줄을 넣지 말 것. 잔 소제목 남발과 "
        "한 문장씩 끊은 단락을 피하고, 여러 문장을 묶은 조밀한 산문 문단으로 작성할 것.",
    ]
    # 서두 반복 금지(동적) — 직전에 생성된 섹션들의 실제 첫 문장을 보여주고 같은 패턴의 서두를
    # 막는다(2026-07-06 테스터 지적: 매 페이지 첫 문장이 비슷해 페이지를 안 넘긴 느낌).
    # plan_report(dry-run)·첫 섹션은 기록이 없어 미부착(하위호환).
    if data.recent_openings:
        lines += [
            "",
            "[서두 반복 금지 — 직전 섹션들이 이미 사용한 첫 문장]",
            *[f"- {s}" for s in data.recent_openings],
            "위 문장들과 같은 패턴·유사 표현으로 이 섹션을 시작하지 말 것. 독자가 페이지를 "
            "넘길 때마다 새 내용이 시작된다고 느끼도록, 이 섹션 주제 고유의 내용으로 서두를 "
            "열 것.",
        ]
    # 구조 패턴 태그(구조 라벨 — 사건·길흉 확정 아님). 원국 섹션=도메인 무관 상위 N,
    # 도메인 섹션=해당 도메인 우선 선별. 과거·메타 등 도메인 없는 섹션은 생략(반복 방지).
    _sp_domains = None if is_natal_section else _DOMAIN_EVENT_KEYS.get(_SECTION_DOMAIN.get(sid, ""))
    if is_natal_section or _sp_domains:
        _patterns = select_llm_patterns(data.detected_patterns, domains=_sp_domains)
        if _patterns:
            lines += [
                "",
                "[구조 패턴 — 의미 설명 태그(구조 라벨일 뿐, 사건·길흉 확정 아님·도메인은 후보)]",
                *[p.llm_line for p in _patterns],  # 별칭 병기(F6)
                _STRUCTURE_PATTERN_INSTRUCTION,
            ]
            # 구조 줄의 '[자리: …]' 표기를 읽는 법(2026-12-29 인접 점검 3단계) — 실린 패턴에 자리
            # 표기가 없으면 미주입(기존 섹션 프롬프트 byte 불변).
            if any(p.position_note for p in _patterns):
                lines.append(LEG_POSITION_RULE)
            # 사슬 구조의 '[이 명식: 金 식상 → 水 재성 — …]' 표기를 읽는 법(2026-12-24) — 실린
            # 패턴에 사슬 표기가 없으면 미주입(기존 섹션 프롬프트 byte 불변).
            _chain_legend = chain_note_legend(_patterns)
            if _chain_legend:
                lines.append(_chain_legend)
            # 제방 층(2026-12-25) — 水 세력이 큰 원국이면 흙 글자마다 물을 막는 구실을 구조 패턴
            # 블록 바로 뒤에 싣는다. 해당 없으면 미주입(기존 섹션 프롬프트 byte 불변).
            _dike = data.water_dike_lines()
            if _dike:
                lines += ["", *_dike]
    # 십성의 오행 결(2026-12-24) — 재물·직업·학업 주제 집중 리포트의 성향 섹션(W-02 나의 재물 성향·
    # J-02 나의 직업 성향·C-02 명식 속 주제 구조)에 주제 십성군이 어느 오행으로 서 있고 어떤
    # 방식으로 일하는지(원국 줄만 — 기간 섹션은 말미 lecture_block 이 운에서 온 십성군과 함께
    # 싣는다). 드러난 글자가 없으면 미주입(기존 섹션 프롬프트 byte 불변).
    if sid in _ELEMENT_MODE_NATAL_SECTIONS and spec.topic in ("wealth", "career", "education"):
        _em_natal = data.element_mode_lines([], spec.topic)
        if _em_natal:
            lines += ["", *_em_natal]
        # 십성 자리 층(2026-12-25) — 같은 주제 십성군이 천간에 드러나 있는지 지지에 놓여 있는지에
        # 따라 나타나는 모습. 해당 글자가 없으면 미주입.
        _tp_natal = data.ten_god_position_lines(spec.topic)
        if _tp_natal:
            lines += ["", *_tp_natal]
        # 암장 십성 층(2026-12-29) — 같은 주제 십성군이 지장간 중기·여기에만 숨은 경우의 풀이.
        # 해당 글자가 없으면 미주입.
        _aj_natal = data.amjang_lines(spec.topic)
        if _aj_natal:
            lines += ["", *_aj_natal]
        # 글자 물상 층(2026-12-29) — 일간이 같은 주제 십성의 글자를 만나 이루는 그림의 이름.
        # 해당 칸이 없으면 미주입.
        _sp_natal = data.stem_pair_lines(spec.topic)
        if _sp_natal:
            lines += ["", *_sp_natal]
    # 총운 F-06c(적성·일하는 방식·재물 그릇, 원국 전용 — 2026-12-24 데굴님 "총운 F-06c에도 일하는
    # 방식 블록을 넣고") — 섹션이 직업과 재물을 함께 다루므로 관성·식상·재성 세 군의 원국 줄을 한
    # 블록으로 싣는다. 총운은 주제(spec.topic)가 없어 위 분기를 타지 않는다.
    if sid in _ELEMENT_MODE_FULL_SECTION_GROUPS:
        _em_full = data.element_mode_lines(
            [], None, groups=_ELEMENT_MODE_FULL_SECTION_GROUPS[sid],
        )
        if _em_full:
            lines += ["", *_em_full]
        # 십성 자리 층(2026-12-25) — 같은 세 군의 천간·지지 자리별 모습.
        _tp_full = data.ten_god_position_lines(
            None, groups=_ELEMENT_MODE_FULL_SECTION_GROUPS[sid],
        )
        if _tp_full:
            lines += ["", *_tp_full]
        # 암장 십성 층(2026-12-29) — 같은 세 군 가운데 지장간에만 숨은 군.
        _aj_full = data.amjang_lines(None, groups=_ELEMENT_MODE_FULL_SECTION_GROUPS[sid])
        if _aj_full:
            lines += ["", *_aj_full]
        # 글자 물상 층(2026-12-29) — 같은 세 군의 글자를 일간이 만나 이루는 그림의 이름.
        _sp_full = data.stem_pair_lines(None, groups=_ELEMENT_MODE_FULL_SECTION_GROUPS[sid])
        if _sp_full:
            lines += ["", *_sp_full]
    # 암장 십성 층의 배우자 줄(2026-12-29 데굴님 결정 "숨겨진 애인, 비밀 연애라고 직접 서술") —
    # 본인의 관계 성향을 말하는 섹션에만(남성 암재·여성 암관). 비연애 궁합에는 싣지 않는다.
    if sid in _AMJANG_PARTNER_SECTIONS and not data.non_romantic_pair:
        _aj_partner = data.amjang_lines("relationship")
        if _aj_partner:
            lines += ["", *_aj_partner]
        # 글자 물상 층(2026-12-29) — 일간이 배우자성 글자를 만나 이루는 그림의 이름.
        _sp_partner = data.stem_pair_lines("relationship")
        if _sp_partner:
            lines += ["", *_sp_partner]
    # 실행 흐름 층(2026-12-26) — 성향 섹션(총운 F-06 성격·취향·행동 패턴, 직업 테마 J-02 일에 대한
    # 태도, 학업 테마 C-02 명식 속 주제 구조)에 일의 속도에 닿는 원국 구조를 싣는다. 성립한 칸이
    # 없으면 미주입(기존 섹션 프롬프트 byte 불변).
    if sid in _EXECUTION_FLOW_SECTIONS and _EXECUTION_FLOW_SECTIONS[sid] in (None, spec.topic):
        _ef_natal = data.execution_flow_lines()
        if _ef_natal:
            lines += ["", *_ef_natal]
    # 능동 제안(docs/15 Phase C) — 재물·직업 도메인 섹션에 '고려' 수준 재료 주입.
    # 목차·판정·점수 불변(절대원칙 10) — 섹션 컨텍스트 재료만 추가한다.
    _ds_domain = _SECTION_DOMAIN.get(sid)
    if _ds_domain in ("wealth", "career"):
        _suggestion_lines = format_direction_suggestion_lines(
            select_direction_suggestions(data.direction_suggestions, domains=[_ds_domain])
        )
        if _suggestion_lines:
            lines += [*_suggestion_lines, DIRECTION_SUGGESTION_INSTRUCTION]
    # 문서·계약 주의점/대비 + 물상 어휘(2026-08-10 리포트 배선) — 문서·계약이 걸리는
    # 도메인 섹션(직업/이사/학업)에만. 인성 과다/약세=주의점, 용신·희신+적정 세력=대비
    # 관점(상호 배타). 조건 미성립=미주입 → 기존 섹션 프롬프트 byte 불변. 서술 전용(inert).
    if _ds_domain in ("career", "relocation", "education"):
        _doc_block = document_caution_block(data.result) or document_contrast_block(data.result)
        if _doc_block:
            lines += ["", _doc_block, DOCUMENT_IMAGERY_DIRECTIVE]
    # 합격 준비 성향(2026-11-11 외부 '합격운' 글 5·6번, 채팅과 같은 줄) — 학업 주제 집중 리포트의
    # 원국 구조 섹션(C-02)에만. 학업은 전용 섹션 도메인이 없어(_SECTION_DOMAIN) 주제로 판정한다.
    # 원국 식상·재성 다자일 때만 성립하고, 미성립이면 미주입(기존 섹션 프롬프트 byte 불변).
    if sid == "C-02" and spec.topic == "education":
        _exam_stage = exam_stage_trait_lines(data.result)
        if _exam_stage:
            lines += ["", *_exam_stage]
        # 원국 공부 구조(2026-12-19 합격운 영상 대조, 채팅과 같은 블록) — 월지·연주로 보는 공부와의
        # 거리. 플래그 OFF·성립 항목 없음이면 미주입.
        _study = study_structure_block(data.result)
        if _study:
            lines += ["", *_study]
    # 합격 기류 표지 읽는 법(2026-11-11 데굴님) — 학업 주제의 요약·기간 섹션(후보 줄이 실리는 곳).
    # '합격 기류 있음' 표지가 없는 기간은 관련 신호 없음이지 불합격 위험이 아니다.
    if spec.topic == "education" and sid in _EXAM_CURRENT_RULE_SECTIONS:
        lines += ["", EXAM_CURRENT_RULE]
    # 상담 결론(CDS 리포트 배선, 2026-08-21) — 도메인 섹션에 stage 행동지침·요약 태세
    # 주입(테마사주 패리티). 플래그 OFF=byte 불변, 목차·판정·점수 불변(절대원칙 10).
    if _ds_domain:
        _counsel = data.counseling_lines(_ds_domain, spec)
        if _counsel:
            lines += ["", *_counsel]
    # 12신살 방위 활용·삼재(docs/18) — 전용 섹션은 전체 방향판, 테마는 주제 목적만, 삼재는 창 안
    # 삼재 해만(무소음). 전부 서술 전용 재료(목차·점수·판정 불변).
    if sid in _SINSAL_DIRECTION_FULL_SECTIONS:
        _sd_full = data.sinsal_direction_full_block(spec)
        if _sd_full:
            lines += ["", *_sd_full, SINSAL_DIRECTION_INSTRUCTION]
        _sj = data.samjae_lines("year" if sid == "Y-11b" else "forecast", spec)
        if _sj:
            lines += ["", *_sj, SAMJAE_INSTRUCTION]
        elif sid == "Y-11b":
            lines += [
                "",
                "[삼재 흐름] 이 해는 삼재 해가 아니다 — 삼재를 언급하지 말고 한 문장으로만 밝힐 것",
            ]
    else:
        _sd_purposes = _SINSAL_DIRECTION_THEME_SECTIONS.get(sid) or (
            _SINSAL_DIRECTION_TOPIC_PURPOSES.get(spec.topic or "", ()) if sid == "C-07" else ()
        )
        _sd_theme = data.sinsal_direction_theme_block(_sd_purposes)
        if _sd_theme:
            lines += ["", *_sd_theme, SINSAL_DIRECTION_INSTRUCTION]
            # 민속 흉방(docs/19 §5) — 테마사주 행동 전략 섹션에도 반영(2026-09-21 데굴님 지시):
            # 이사·이동 테마는 전체 블록, 그 외 테마는 고지 한 줄(추가 정보).
            # 기준 연도 = 리포트 대상 연도.
            _folk_full = bool({"relocation", "travel"} & set(_sd_purposes))
            _folk = data.folk_taboo_lines(spec, full=_folk_full)
            if _folk:
                lines += [*_folk, FOLK_TABOO_INSTRUCTION]
        _sj_kind = _SAMJAE_SECTIONS.get(sid)
        if _sj_kind:
            _sj = data.samjae_lines(_sj_kind, spec)
            if _sj:
                lines += ["", *_sj, SAMJAE_INSTRUCTION]
    # 재물 준비기(P3) — 5년 종합(W-06)·행동 전략(W-08)에만 서술 전용 맥락 주입(판정 불변).
    if sid in ("W-06", "W-08"):
        _prep_lines = preparation_context_lines(data.preparation_context)
        if _prep_lines:
            lines += ["", *_prep_lines]
    # 물상(2단계 프로필) 사실 맥락 — 도메인 섹션에만 해당 항목 주입(상황 구체화, 판정 불변).
    _sd = _SECTION_DOMAIN.get(sid)
    if _sd:
        _facts = profile_facts_lines(data.extended_profile, _sd)
        if _facts:
            lines += [
                "",
                "[사용자 정보 — 입력한 사실 맥락(상황 구체화용, 판정 불변)]",
                *_facts,
                _PROFILE_FACTS_INSTRUCTION,
            ]
        # 이사 도메인 섹션(F-18b·RL-04·RL-06) — 이동지 양면 줄을 항상 동반(2026-11-03 데굴님,
        # 채팅 이사 질문 블록과 같은 함수). 연도별 상세 페이지는 lecture_block 이 담당.
        if _sd == "relocation":
            _mm = mobility_marker_flip_lines(data.result)
            if _mm:
                lines += ["", *_mm]
    # 궁합(RP-*) 전 섹션 — 사용자가 지정한 '상대와의 관계'를 풀이 방향으로 주입
    # (2026-07-03 데굴님 지시: 상사/연인/결혼예정/이혼예정 등 관계에 맞는 풀이).
    # 미지정이면 빈 목록 — 기존 중립 궁합 톤 그대로(하위호환·판정 불변).
    if sid.startswith("RP-"):
        _rel_lines = relation_context_lines(data.partner_relation_type)
        if _rel_lines:
            lines += ["", *_rel_lines]
    if sid in _PARTNER_NATAL_SECTIONS:
        lines += ["", *data.partner_natal_block()]
    elif sid in _COMPAT_SECTIONS:
        lines += ["", *data.compatibility_block()]
    elif sid.startswith("F-14-D"):
        # 십년 풀이 하위 페이지 — 그 대운 10년의 세운 전 연도 표만(전역 top 후보·
        # 근접 5년 스펙트럼 미부착: 다른 페이지와 같은 5년을 반복하는 결함 차단).
        lines += ["", *data.decade_detail_block(sid)]
    elif sid in data.month_page_windows:
        # 분할 월별 페이지(한해 상·하반기 / 테마 연도별 상세, 2026-08-13) — 자기 구간의
        # 달 표만 부착(전역 top 후보 미부착: 특정 달·해 반복 차단). 연도별 상세는 그 해
        # 세운 스펙트럼 행을 배경으로 먼저 깐다.
        _mp_months, _mp_label = data.month_page_windows[sid]
        _mp_base = sid.split("-Y")[0] if "-Y" in sid else "Y-05"
        _mp_domain = _SECTION_DOMAIN.get(_mp_base)
        lines.append("")
        _yp = data.year_page_years.get(sid)
        _mp_pair = data.partner_scored is not None and _is_pair_luck_section(sid)
        if _mp_pair:
            lines.append(data.pair_subject_header(partner=False))
        if _yp is not None:
            _yp_rows = year_spectrum_lines(data.result, data.scored, [_yp], _mp_domain)
            if _yp_rows:
                lines += [f"[이 해 세운 — {_yp}년]", *_yp_rows, ""]
        lines += data.month_slice_block(_mp_months, _mp_label, _mp_domain)
        # 단식(docs/17 §39, 2026-11-27) — 테마 연도별 상세는 그 해 연 단식 문단(테마 영역, 여러 해
        # 흐름은 종합 섹션이 한 번) + 세운×월운 달 줄, 한해 상·하반기는 달 줄만(연 단식은 Y-04).
        _sm_axis = _simple_axis(spec, _mp_domain)
        if _yp is not None:
            _sm_year = data.simple_year_lines(
                _yp, data.year_ganji(_yp), axis=_sm_axis, span=False, conditions=False,
                role_hint=_SIMPLE_YEAR_PAGE_ROLE_HINT,
            )
            if _sm_year:
                lines += ["", *_sm_year]
        _sm_month = data.simple_year_month_block(
            _mp_months, _sm_axis, who=f"본인({data.self_label})" if _mp_pair else None,
        )
        if _sm_month:
            lines += ["", *_sm_month]
        # 테마 연도별 상세 — 그 해 구간의 도메인 후보에 운 간지별 강의 문구(2026-10-30 배선).
        if _mp_domain is not None:
            _mp_lec = data.lecture_block(
                _mp_domain,
                [
                    c for c in data.domain_candidates(_mp_domain, n=24)
                    if c.period in _mp_months or (_yp is not None and c.period == str(_yp))
                ],
                decision_years=[_yp] if _yp is not None else None,
            )
            if _mp_lec:
                lines += ["", *_mp_lec]
        # 재물 창고(2026-12-10) — 재물 테마 연도별 상세: 그 해의 작용과 그 해부터 이어지는 기간.
        if _mp_domain == "wealth" and _yp is not None:
            _mp_ws = data.wealth_storage_lines([str(_yp)])
            if _mp_ws:
                lines += ["", *_mp_ws]
        # 원국 구조 × 운에서 온 글자 — 이 페이지의 달(3개 이하일 때만 달 줄)과 그 해의 판.
        _append_natal_luck_role(
            lines, data, [*_mp_months, *([str(_yp)] if _yp is not None else [])],
        )
        if _mp_pair:
            # 상대의 같은 해 세운 행 + 같은 구간 달 표(2026-10-15 ③) — 본인 표 뒤에 나란히.
            lines.append("")
            if _yp is not None:
                _p_rows = data.partner_year_row_lines(_yp, _mp_domain)
                if _p_rows:
                    lines += [*_p_rows, ""]
            lines += data.partner_month_slice_block(_mp_months, _mp_label, _mp_domain)
            # 상대 명식 기준 세운×월운 단식(일간만 다르다) — 본인 줄과 같은 달.
            _sm_partner = data.simple_year_month_block(
                _mp_months, _sm_axis, partner=True, who=f"상대({data.partner_label})",
            )
            if _sm_partner:
                lines += ["", *_sm_partner]
            lines.append(_PAIR_LUCK_DIRECTIVE)
    elif sid in _SCORE_TABLE_SECTIONS:
        lines.append("")
        # 중립 데이터 라벨만 — 지시문(그대로 인용·수치 생성 금지)은 _SCORE_TABLE_GUIDE가
        # 담당한다. 지시문을 표 옆에 붙이면 verbatim 복사 지시에 딸려 사용자 본문에
        # 그대로 노출된다(2026-08-14 실사용 리포트 실증 → 누출 수정).
        lines.append("[점수표]")
        # P3(2026-07-22) — 표 후보는 계층 선별: 동일 사건·인접 기간 중복 제거 + 결과
        # 방향별 대표(존재하는 방향만·고정 긍정 쿼터 금지). '부정 일색 Top-N' 편향 교정.
        lines += score_table_lines(
            data.result,
            select_table_candidates(data.candidate_pool or data.candidates,
                                    cap=_TOP_CANDIDATES),
        )
    elif not is_natal_section:
        lines.append("")
        section_domain = _SECTION_DOMAIN.get(sid)
        # 재물 입출 형태(2026-11-07) — 재물 도메인 섹션에 후보별 방식 통설 블록.
        if section_domain == "wealth":
            _wf = data.wealth_form_block()
            if _wf:
                lines += ["", *_wf]
        # 생애 변곡점 연표(F-14 골격, docs/10 3-1) — 근접 5년 스펙트럼 표보다 앞에 부착
        # (연표가 골격, 스펙트럼은 가까운 몇 해의 해상도 보강).
        if sid == "F-14":
            # 총운 개편(2026-11-07) — 인생 그래프 데이터(엔진 확정)만. 연표·근접 5년 스펙트럼 없음.
            _lg_block = data.life_graph_block()
            if _lg_block:
                lines += [*_lg_block, ""]
        elif sid == "F-14b":
            _ls_block = data.life_summary_block()
            if _ls_block:
                lines += [*_ls_block, ""]
        elif sid == "F-21":
            # 핵심 요약 카드 — 그래프와 같은 대운별 한 줄·마커 + 앞으로의 긍정 창(docs/10 §3 F-21).
            _lg_block = data.life_graph_block()
            if _lg_block:
                lines += [*_lg_block, ""]
        # 전 구간 스펙트럼(반복·편향 차단) — 연도 표 → 월 표 순. 테마 섹션은 대표 사건을 주제로
        # 한정(운 품질 등급은 도메인 무관 표기). Y-05 등 도메인 없는 섹션은 교차도메인 그대로.
        _pair_luck = data.partner_scored is not None and _is_pair_luck_section(sid)
        if sid in _YEAR_SPECTRUM_SECTIONS:
            if _pair_luck:
                lines.append(data.pair_subject_header(partner=False))
            lines += data.year_spectrum_block(section_domain, notable_only=reduction_level >= 2)
            if _pair_luck:
                lines += ["", *data.partner_year_spectrum_block(
                    section_domain, notable_only=reduction_level >= 2,
                ), _PAIR_LUCK_DIRECTIVE]
            # 단식 여러 해 흐름(docs/17 §39-1) — 종합 섹션에 한 번(연도별 상세는 싣지 않는다).
            _sm_span = data.simple_span_block()
            if _sm_span:
                lines += ["", *_sm_span]
            lines.append("")
        if sid in _MONTH_OVERVIEW_SECTIONS:
            if _pair_luck:
                lines.append(data.pair_subject_header(partner=False))
            lines += data.month_overview_block(section_domain, notable_only=reduction_level >= 1)
            if _pair_luck:
                lines += ["", *data.partner_month_overview_block(
                    section_domain, notable_only=reduction_level >= 1,
                ), _PAIR_LUCK_DIRECTIVE]
            # 세운×월운 단식(docs/17 §39-1) — 이 섹션이 다루는 후보 달만(여러 해 창이라 전 달을
            # 실으면 지면을 넘는다). 후보에 달이 없으면 블록 없음.
            _sm_labels = _simple_focus_months(data, section_domain)
            _sm_axis = _simple_axis(spec, section_domain)
            _sm_focus = data.simple_year_month_block(
                _sm_labels, _sm_axis, who=f"본인({data.self_label})" if _pair_luck else None,
            )
            if _sm_focus:
                lines += ["", *_sm_focus]
            if _pair_luck:
                _sm_focus_p = data.simple_year_month_block(
                    _sm_labels, _sm_axis, partner=True, who=f"상대({data.partner_label})",
                )
                if _sm_focus_p:
                    lines += ["", *_sm_focus_p]
            # 상담 사례 파생(P0) — 주목할 달의 시기 단정 차단('8월에 됩니다' 금지,
            # activation window 표현). 사례 모방 금지 포인트 §6 — 우선 J-06만(데굴님 확정 스코프).
            if sid in _DATE_CERTAINTY_SECTIONS:
                lines.append(AVOID_DATE_CERTAINTY_DIRECTIVE)
            lines.append("")
        # 직장 이력 캘리브레이션 P2 리포트 배선(2026-10-22, EMPLOYMENT_HISTORY_CALIBRATION.md §4-4):
        # 주목할 달(J-06)·행동 전략(J-07)에 진입 시기 두 칸·진입 통로·개인 이력 반복 수치 지시 —
        # 채팅과 같은 공용 모듈·지시문(회사명 없음). 후보가 없으면 블록 없음(규칙 11).
        if sid in _ENTRY_WINDOW_SECTIONS:
            lines += ["", *data.entry_channel_block(), ENTRY_WINDOW_DIRECTIVE]
            # 두 칸 엔진 배정(2026-10-24, 채팅과 동일 모듈) — 국면 후보 달을 성사 달로 세우지 않게
            # 한다.
            # 배정의 입력은 섹션에 실리는 기간 대표(6건)가 아니라 예측 창의 진입 월 후보 전부다
            # (2027-01-01 교정 — 채팅은 2026-11-20 에 같은 교정을 했다). 기간 대표는 대개 계약·
            # 문서라, 종전에는 취업·이직 신호가 강한 달이 있어도 배정이 서지 않았다.
            _slot_assignment = assign_entry_slots(
                data.entry_month_candidates()
                if period_v2_config.ASKED_SIDE_ENABLED
                else data.domain_candidates("career")
            )
            if _slot_assignment is not None:
                lines.append(entry_slot_directive(
                    _slot_assignment, event_ko="취업·이직",
                    # 추천하는 달(2027-01-01) — 유력한 달과 조건을 함께 본 엔진 확정값으로 맺는다.
                    recommend=period_v2_config.ASKED_SIDE_ENABLED,
                ))
            # 재직 기간 가능성(2026-11-18) — 입사·이직 후보 기간의 세운에 용신 군 글자가 오는 해만.
            # 후보가 없으면 이 리포트가 다루는 해(향후 창)를 본다.
            _tenure_periods = sorted({
                c.period for c in data.domain_candidates("career")
                if str(c.event_key) in _ENTRY_EVENT_KEYS and len(c.period) in (4, 7)
            }) or [str(y) for y in _forecast_years(spec, data.today)]
            _tenure = data.entry_tenure_line(_tenure_periods)
            if _tenure:
                lines.append(_tenure)
            # 계절로 본 재직 기간 가능성(2026-11-18) — 입사·이직 후보 달이 양 끝 등급일 때만.
            _season_tenure = data.entry_season_tenure_line([
                c.period for c in data.domain_candidates("career")
                if str(c.event_key) in _ENTRY_EVENT_KEYS and len(c.period) == 7
            ])
            if _season_tenure:
                lines.append(_season_tenure)
            if has_personal_repeat_signal(data.domain_candidates("career")):
                lines.append(PERSONAL_REPEAT_DIRECTIVE)
            lines.append("")
        # P1 — 정책 등록 섹션은 named view 만 쓴다. 전역 top-8 fallback 을 타지 않는다.
        policy = (
            _SECTION_EVIDENCE_POLICY.get(sid)
            if data.evidence_bundle is not None else None
        )
        if policy is not None:
            if policy.mode == MODE_DAEWOON_ONLY:
                lines += data.luck_block(daewoon_only=True)
            elif policy.mode != MODE_NONE:
                res = _policy_evidence(data, policy, sid)
                # legacy 전역 이벤트 후보 블록만 끄고, 합작용·발현분기·내부근거는
                # **렌더링된 기간을 뒷받침하는 후보 범위로** 복구한다(2026-07-30).
                lines += data.luck_block(
                    list(res.support_candidates), include_event_candidates=False,
                    career_lecture=False,  # 직업 섹션은 말미 lecture_block 이 간지당 1회 담당
                )
                lines += list(res.lines)
                # 이동 주체 미상(2026-10-15) — named view 경로는 luck_block 의 후보 블록을 끄므로
                # 뒷받침 후보에 직장·역할 이동이 있으면 여기서 지시문을 붙인다(채팅과 동일).
                # DIRECT 뷰(career_transition)는 뒷받침 후보에 이동 사건을 싣지 않고 클러스터로만
                # 내므로 뷰 id 로도 판정한다(J-04·J-05 실측).
                if has_mobility_candidate(res.support_candidates) or any(
                    v in _MOBILITY_VIEW_IDS for v in policy.view_ids
                ):
                    lines += ["", MOBILITY_AGENCY_DIRECTIVE]
            if policy.narrative_mode:
                lines.append(f"[서술 형식: {policy.narrative_mode}]")
        # 후보 상세 — 도메인 스코프면 자기 도메인 후보(길·흉 포함), 아니면 전역 top 후보.
        elif section_domain is not None:
            _dom_cands = data.domain_candidates(section_domain)
            # 기간 구성(2027-01-01) — 후보 목록을 읽기 전에 그 도메인 기간 전체의 유불리 구성을.
            _dom_side = data.side_lines(section_domain) if _dom_cands else []
            if _dom_side:
                lines += ["", *_dom_side]
            lines += data.luck_block(
                _dom_cands, domain=section_domain,
                love_notes=sid not in _NO_LOVE_NOTE_SECTIONS,
                career_lecture=False,  # 도메인 섹션은 말미 lecture_block(직업·재물·관계)이 담당
            )
        else:
            # 2부 과거·메타 섹션은 [대운표]만 — 미래 이벤트 후보가 섞이는 시간범위 불일치 차단.
            lines += data.luck_block(
                daewoon_only=sid in _DAEWOON_ONLY_SECTIONS,
                career_lecture=sid.split("-Y")[0] in _CAREER_LECTURE_GENERAL_SECTIONS,
            )
        # 테마 기간 섹션 — 운 간지별 강의 문구(직장 운 결·재물 운 결·이별운 운 문구, 2026-10-30
        # 배선). 정책 분기(J-05 등)·일반 도메인 분기 모두 같은 도메인 후보를 쓴다.
        if section_domain in ("career", "wealth", "relationship"):
            _dom_lec = data.lecture_block(
                section_domain, data.domain_candidates(section_domain),
                decision_full=sid in _MARRIAGE_DECISION_FULL_SECTIONS,
            )
            if _dom_lec:
                lines += ["", *_dom_lec]
            # 재물 창고(2026-12-10) — 재물 섹션: 후보 기간이 걸친 해(후보가 없으면 예측 창의 해).
            if section_domain == "wealth":
                _dom_ws = data.wealth_storage_lines(
                    [c.period for c in data.domain_candidates("wealth")]
                    or [str(y) for y in _forecast_years(spec, data.today)]
                )
                if _dom_ws:
                    lines += ["", *_dom_ws]
            # 곁들임 한마디(2026-12-01 말맛 사전) — 채팅 말미와 같은 함수. 섹션 도메인에 맞춰
            # 고른 이 명식의 직설·놀림 재료(서술 전용). 섹션마다 다른 줄이 가도록 섹션 번호로
            # 돌리고, 대상이 미성년(만 나이 근사 19세 이하 — 채팅과 같은 기준)이면 친밀한 자리
            # 줄을 내지 않는다.
            _aside = scene_aside_block(
                data.result, topics_for_domain(section_domain),
                minor=0 <= data.today.year - data.birth.birth_date.year <= 19,
                seed=sum(ord(ch) for ch in sid), today=data.today,
                role_override=data.fav_override,
            )
            if _aside:
                lines += ["", *_aside]
        # 원국 구조 × 운에서 온 글자(2026-11-18) — 기간 섹션 전부(도메인 무관). 도메인 섹션은 그
        # 도메인 후보 기간, 진입 시기 섹션은 직업 후보 기간, 도메인 없는 연도 스펙트럼·주목할 달
        # 섹션(건강·학업 등 일반 테마)은 예측 창의 해를 본다.
        _role_labels: list[str] = []
        if section_domain:
            _role_labels = [c.period for c in data.domain_candidates(section_domain)]
        elif sid in _ENTRY_WINDOW_SECTIONS:
            _role_labels = [c.period for c in data.domain_candidates("career")]
        if not _role_labels and (
            section_domain or sid in _YEAR_SPECTRUM_SECTIONS or sid in _MONTH_OVERVIEW_SECTIONS
        ):
            _role_labels = [str(y) for y in _forecast_years(spec, data.today)]
        _append_natal_luck_role(lines, data, _role_labels)
        # 축 글자 도래 층(2026-11-20) — 학업 주제는 섹션 도메인이 없어 lecture_block 을 타지
        # 않으므로 기간 섹션에 자리·자격 렌즈(관성·인성)를 예측 창의 해로 싣는다(직업·재물은
        # lecture_block).
        if spec.topic == "education" and not section_domain and _role_labels:
            _axis = data.axis_lens_lines(_role_labels, "position_seal")
            if _axis:
                lines += ["", *_axis]
            # 합격 형태 층(2026-12-05) — 같은 기간의 세운 글자와 결이 맞는 전형의 형태.
            _exam_form = data.exam_form_lines(_role_labels)
            if _exam_form:
                lines += ["", *_exam_form]
            # 합격의 길(2027-01-02) — 같은 기간의 대운·세운 천간이 생으로 이어지는가.
            _pass_path = data.pass_path_lines(_role_labels)
            if _pass_path:
                lines += ["", *_pass_path]
            # 시험운 주의 신호(2026-12-19) — 같은 기간의 세운 글자가 불리하게 읽히는 해.
            _exam_caution = data.exam_caution_lines(_role_labels)
            if _exam_caution:
                lines += ["", *_exam_caution]
            # 십성의 오행 결(2026-12-24 배선 점검) — 학업 주제는 섹션 도메인이 없어 lecture_block 을
            # 타지 않는다. 채팅 학업 질문과 같은 블록(인성 + 이 기간의 운에서 온 십성군)을 여기서
            # 싣는다(처음에는 직업·재물 기간 섹션에만 실려 학업 기간 섹션 C-03·C-04 에서 빠졌다).
            _em_edu = data.element_mode_lines(_role_labels, "education")
            if _em_edu:
                lines += ["", *_em_edu]
        # 성사 뒤 번복 주의(2027-01-01 실사례 대조) — 직업 도메인 섹션(연도 스펙트럼 섹션 제외 — 한
        # 리포트에 한 번)과 학업 주제의 주목할 달 섹션에, 세운 상관 × 월운 정관이 서는 달을 싣는다
        # (채팅과 같은 블록). 조건이 서는 달은 후보 선별과 무관하게 예측 창의 달 전체에서 본다 —
        # 후보로 뽑힌 달만 넘기면 줄이 빠진다(2026-12-20 횡재 조건 대조와 같은 배선 교훈).
        if (section_domain == "career" and sid not in _YEAR_SPECTRUM_SECTIONS) or (
            spec.topic == "education" and sid in _MONTH_OVERVIEW_SECTIONS
        ):
            _offer_years = set(_forecast_years(spec, data.today))
            _offer_rev = data.offer_reversal_lines([
                lb for lb in data._ganji_by_label
                if len(lb) == 7 and lb[:4].isdigit() and int(lb[:4]) in _offer_years
            ])
            if _offer_rev:
                lines += ["", *_offer_rev]
        # 재물 섹션 — 원국 횡재 그릇(운 분리 잠재구조) 표면화(Phase 1).
        if sid in _WEALTH_CAPACITY_SECTIONS:
            # 재물 창고 갖춤 줄이 위 블록에 이미 실렸으면 되풀이하지 않는다.
            _has_ws_natal = any(WEALTH_STORAGE_NATAL_MARK in ln for ln in lines)
            lines += ["", *(
                ln for ln in data.wealth_capacity_block()
                if not (_has_ws_natal and ln.startswith(WEALTH_STORAGE_NATAL_MARK))
            )]
            # 횡재 조건 대조(2026-12-20) — 횡재 그릇 블록과 같은 섹션에, 리포트 기간의 해 전부를
            # 넘긴다. 처음에는 재물 후보 기간이 걸친 해만 넘겨, 편재가 드는 해라도 후보가 없으면
            # 줄이 빠졌다(같은 날 배선 점검: 1980-01-03 명식의 2027 丁未 — 채팅에는 실리고 재물
            # 테마에는 없었다). 조건이 서는 때는 후보 선별과 무관하게 기간 전체에서 본다.
            _wc_lines = data.windfall_condition_lines(
                [str(y) for y in _forecast_years(spec, data.today)]
            )
            if _wc_lines:
                lines += ["", *_wc_lines]
        # 생애 도메인 변곡 연동(docs/10 3장 — 도메인 섹션 전체): F-14 연표와 같은
        # 스캔에서 자기 도메인 행을 직접 선별해 근접 5년 밖 장기 흐름을 보강한다.
        # 모든 도메인 섹션이 26~31년 5년 창만 반복하던 결함 교정(2026-08-13).
        _lt_map = _LIFETIME_DOMAIN_SECTIONS.get(sid)
        if _lt_map is not None:
            _lt_dom, _lt_keys, _lt_label = _lt_map
            _lt_domain_rows = data.lifetime_domain_lines(
                _lt_dom, event_keys=_lt_keys, label=_lt_label
            )
            if _lt_domain_rows:
                lines += ["", *_lt_domain_rows]
    elif data.evidence_paths:
        # 명식 섹션도 내부 근거를 활용하되, 분류 용어를 그대로 노출하지 말고 일상어로 풀어 녹인다.
        lines += [
            "",
            "[내부 근거 — '관계 발동·용기신 품질' 등 분류 용어나 '근거 경로:' 표기를 본문에 "
            "그대로 쓰지 말고, 이 인과를 일상어로 풀어 설명에 녹일 것]",
            *data.evidence_paths,
        ]
    # 직업 분야 근거(2026-09-10) — 십성 기능 표 블록 + 지침. F-15(적합 분야)·J-04(발현 형태)·
    # J-07(행동 전략). 채팅과 같은 엔진(career_field)·같은 규칙, 점수 불변.
    if sid in _CAREER_FIELD_SECTIONS:
        field_block = data.career_field_block()
        if field_block:
            lines += ["", *field_block, _CAREER_FIELD_REPORT_DIRECTIVE]
        # 월간·시간 글자 관점(2026-12-28) — 두 자리 모두에 木·水 천간이 있을 때만.
        glyph_block = data.tool_glyph_block(period=sid not in _NATAL_ONLY_FIELD_SECTIONS)
        if glyph_block:
            lines += ["", *glyph_block]
    # 대운 천간 오행 구간(2026-12-28) — 직업 테마의 운 섹션.
    if sid in _STEM_PHASE_SECTIONS:
        phase_block = data.stem_phase_block(window_only=sid in _STEM_PHASE_WINDOW_ONLY_SECTIONS)
        if phase_block:
            lines += ["", *phase_block]
    # 생애 개편 서술 디렉티브(docs/10 3-2·3-3) — 조직 규모 적합(F-15)·미혼 배우자상(F-17).
    if sid in ("F-15", "F-06c"):
        lines += ["", _ORG_SCALE_DIRECTIVE]
    if sid in ("F-17", "F-06b") and spec.product_code == "RPT_FULL":
        _marital = getattr(data.extended_profile, "marital_status", None)
        lines += [
            "",
            # 별거도 기혼 계열(법적 배우자 있음 — 2026-11-08 통일, profile_engine 과 같은 기준).
            _SPOUSE_MARRIED_DIRECTIVE
            if _marital in ("기혼", "재혼", "별거")
            else _SPOUSE_IMAGE_DIRECTIVE,
        ]
    # 관계·재물구조 섹션 — 결혼·자산 자원 구조(성별 인지, 중립) 표면화. 명식/운 분기와 무관.
    # 배우자성 성별 가드(남=재성·여=관성) + 연애 자기인식(이상형 인정) 가드를 함께 실어 반대 성별
    # 기준 오역·취향 부정을 차단(2026-06-22).
    if sid in _MARRIAGE_RESOURCE_SECTIONS and data.non_romantic_pair:
        # 비연애 관계 궁합(RP-03·RP-04) — 채팅 비연애 pairwise 와 동일: 배우자성·결혼 자원·외적
        # 인상·도화 블록을 싣지 않고 궁위 관계망 + 자기인식 가드만(2026-10-15).
        network = palace_network_lines(analyze_palace_network(data.result), Domain.RELATIONSHIP)
        if network:
            lines += ["", *network]
        lines += ["", RELATIONSHIP_SELF_AWARENESS_DIRECTIVE]
    elif sid in _MARRIAGE_RESOURCE_SECTIONS:
        lines += [
            "",
            spouse_star_directive(data.marriage_resource.gender),
            # 성별 서술 형태(호칭·배우자상 어휘·축) — 총운 F-06b 뿐 아니라 테마 애정운·궁합·한해풀이
            # 관계 섹션 전부(2026-11-07 데굴님 "범용 반영" 확인).
            spouse_form_directive(data.marriage_resource.gender),
            *data.marriage_resource_block(),
            RELATIONSHIP_SELF_AWARENESS_DIRECTIVE,
            TENDENCY_SHIFT_DIRECTIVE,
            # 결혼 2축 계약 + 참고 통설(2026-11-07 결혼운 강의 7편) — 시기 ≠ 길흉, 불리하면 숙고.
            MARRIAGE_TWO_AXIS_DIRECTIVE,
            *marriage_alt_views_lines(data.result),
        ]
        # 동반자(상대) 결혼·인연 신호 창 — 둘 중 한쪽만 들어와도 결혼 가능(강의: 배우자 운 따라감).
        _pw = data.partner_marriage_window_block()
        if _pw:
            lines += ["", *_pw]
        # 외적 인상·매력 신호 — notable 이상일 때만 표면화(미해당이면 빈 목록 → 무언급).
        impression = data.external_impression_block()
        if impression:
            lines += ["", *impression]
        # 도화 구조(2026-10-13) — 진도화 성립만 '도화'로, 사정지는 성향으로. 검수 전 문구도 싣고
        # 노출 원장 로그로 실답(리포트 본문) 검수 경로를 남긴다.
        dohwa = data.dohwa_block()
        if dohwa:
            lines += ["", *dohwa]
            _logger.info(
                "dohwa_text_exposed surface=report section=%s keys=%s", sid, data.dohwa_keys(),
            )
        # 궁위 관계망(P3) — 연·월·일·시 궁위 간 관계질(설명 레이어, 점수 미개입).
        network = palace_network_lines(analyze_palace_network(data.result), Domain.RELATIONSHIP)
        if network:
            lines += ["", *network]
    # 건강 섹션 — 원국 취약 구조(의료 면책 동반). C-02/C-06은 health 주제일 때만.
    if sid in _HEALTH_VULN_SECTIONS or (sid in _HEALTH_TOPIC_SECTIONS and spec.topic == "health"):
        lines += ["", *data.health_vulnerability_block()]
    # 원국 전용 재물 그릇 섹션(총운 F-06c) — 원국 횡재 그릇과 횡재 조건의 원국 줄. 운 섹션용
    # 분기(위 `elif not is_natal_section`) 안에만 있어, 섹션 과제가 [원국 횡재 그릇]을 가리키는데
    # 블록은 실리지 않았다(2026-12-20 배선 점검). 원국 섹션이라 대운·세운 줄은 싣지 않는다.
    if is_natal_section and sid in _WEALTH_CAPACITY_SECTIONS:
        lines += ["", *data.wealth_capacity_block()]
        _wc_natal = data.windfall_condition_lines([], period=False)
        if _wc_natal:
            lines += ["", *_wc_natal]
    # 부/귀 지향 — 명식 구조·직업 섹션.
    if sid in _WEALTH_STATUS_SECTIONS:
        lines += ["", *data.wealth_status_block()]
    # 이사 테마 — 십성 이유분류(이유·집성격 / 리스크·체크리스트) surface(이사 고도화 R2).
    if sid in _RELOCATION_REASON_SECTIONS:
        lines += ["", *data.relocation_reason_block(spec)]
    if sid in _RELOCATION_RISK_SECTIONS:
        lines += ["", *data.relocation_risk_block(spec)]
    # 현실 과업 절차 참고(2026-07-22) — 행동 전략·체크리스트 섹션에 L1/L2 절차 지식 부착.
    _proc_key = _PROCEDURE_PACK_SECTIONS.get(sid)
    if _proc_key is not None:
        lines += ["", procedure_reference_block(TASK_PACKS[_proc_key])]
    # 이사 테마 — M10 방위 적합(RL-04) / 월별 이동운 흐름·충돌(RL-06) surface.
    if sid in _RELOCATION_DIRECTION_SECTIONS:
        lines += ["", *data.relocation_direction_block(spec)]
    if sid in _RELOCATION_FLOW_SECTIONS:
        lines += ["", *data.relocation_flow_block(spec)]
    # 선발·배치 보조(2026-07-14 방안 2 — 목차 불변): 운 신호 섹션에 조건부 부착.
    # 이사→청약(RL-04), 직업→근무지 배치(J-04), 학업 FOCUS→학교·기숙사 배정(C-04).
    # notable 미달이면 빈 목록 → 무언급.
    _sel_domain = _SELECTION_AUX_SECTIONS.get(sid) or (
        "school_assignment" if sid == "C-04" and spec.topic == "education" else None
    )
    if _sel_domain is not None:
        _sel_aux = data.selection_block(_sel_domain)
        if _sel_aux:
            lines += ["", *_sel_aux]
    # 연간 총운(Y-04) — 세운·대운 천간 십성 이사 유형 간결 surface(인생 총운엔 미부착).
    if sid in _RELOCATION_YEAR_SECTIONS:
        lines += ["", *data.relocation_year_block(spec)]
    # 해당 연 세운 grounding + 월주 상대 관점(2026-10-25 채팅 패리티) — F-11(올해)·Y-04(그 해).
    if sid == "Y-04":
        lines += ["", *data.yearly_sewoon_block(int(spec.period.start[:4]))]
    elif sid == "F-11":
        lines += ["", *data.yearly_sewoon_block(data.today.year)]
    # 시대 기운(연운) — 개인 풀이 앞 맥락. Y-01(한해풀이 그 해)·F-11(총운 올해).
    if sid == "Y-01":
        lines += ["", *data.era_energy_block(int(spec.period.start[:4]))]
    elif sid == "F-11":
        lines += ["", *data.era_energy_block(data.today.year)]
    # F-13 잔여 생애 전체 대운 — 엔진 나열 체크리스트로 조기 종료 차단(2026-08-13).
    if sid == "F-13":
        _rem_dw = data.remaining_daewoon_checklist()
        if _rem_dw:
            lines += ["", *_rem_dw]
    elif sid == "F-07":
        # 총운 개편(2026-11-07) — F-07이 첫 대운부터 90세까지 전 대운을 담당(F-13 흡수).
        _all_dw = data.remaining_daewoon_checklist(scope="all")
        if _all_dw:
            lines += ["", *_all_dw]
    # 대운 풀이 관점·교체기 신호·안 맞는 구간 조언(2026-06-23, 전문가 강의 참고 — 서술 가이드).
    if sid in _DAEWOON_FRAMING_SECTIONS:
        lines += ["", _DAEWOON_FRAMING_DIRECTIVE]
        # 발현 진행 예외 모드(2026-07-21) — 기본 그라데이션을 뒤집는 대운만 주입(서술 전용).
        _prog_lines = _daewoon_progression_lines(data.daewoon_progression)
        if _prog_lines:
            lines += ["", *_prog_lines]
    if sid in _DAEWOON_TRANSITION_SIGNAL_SECTIONS:
        lines += ["", _DAEWOON_TRANSITION_SIGNALS_DIRECTIVE]
        # 대운이 바뀌는 때 읽는 법(2026-12-11 대운 변화 강의) — 대운수 나이에 딱 맞춰 바뀌지 않음·
        # 힘든 일을 좋아질 신호로 포장하지 않음(채팅과 같은 지시문).
        lines += ["", _DAEWOON_SHIFT_READING_DIRECTIVE]
    if sid in _OFF_PEAK_ADVICE_SECTIONS:
        lines += ["", _OFF_PEAK_DAEWOON_ADVICE_DIRECTIVE]
        # 상담 사례 파생(P0) — 행동 전략은 '극복 아니라 관리' + 운 품질→의사결정 태도 번역.
        lines += [MANAGE_NOT_OVERCOME_DIRECTIVE, DECISION_ATTITUDE_DIRECTIVE]
        # 운의 체감을 원인→결과로(2026-11-28).
        lines.append(LUCK_FELT_CHAIN_DIRECTIVE)
    # 상담 사례 파생(P1·P2) — 활동 키워드·개운 행동 블록 + 키워드 조합 번역 지시(J-07).
    if sid in _ACTIVITY_REMEDY_SECTIONS:
        _ar = data.activity_remedy_block()
        if _ar:
            lines += ["", *_ar, KEYWORD_COMBO_TRANSLATION_DIRECTIVE]
    # 상담 사례 파생(P0) — 관계 행동 전략의 탈규범 안심(결혼 필수 강요 차단).
    if sid in _NON_NORMATIVE_SECTIONS:
        lines += ["", NON_NORMATIVE_REASSURANCE_DIRECTIVE]
    # 거주지 평가·추천(옵션1) — 거주 정보가 있으면 현 지역 평가 + 살면 좋은 지역(F-20·RL-04).
    if sid in _REGION_REPORT_SECTIONS:
        region_block = _region_report_block(data, spec)
        if region_block:
            lines += ["", *region_block]
    # Topic Builder(M01~M15) 배선(옵션1) — 섹션이 선언한 모듈을 실행해 확정 신호·정책 톤 주입.
    seen_modules: set[str] = set()
    for mc in plan.module_calls:
        if mc.module_id in seen_modules:
            continue
        seen_modules.add(mc.module_id)
        block = data.topic_module_block(mc.module_id, spec)
        if block:
            lines += ["", *block]
    # 간지 달력표 섹션(F-22·Y-12) — 용어 해설을 검수 사전 기준으로(간지 달력표 자체는 생성 후
    # 엔진이 결정론적으로 첨부하므로 여기 본문 데이터엔 넣지 않는다 — 절대원칙 1).
    if sid in _GANJI_CALENDAR_SECTIONS:
        term_block = data.terminology_block()
        if term_block:
            lines += ["", *term_block]
    # 관계 인사이트 beta 노출(슬라이스 2 — 테스터, RELATIONSHIP_BETA_EXPOSE 플래그).
    # 플래그 off면 실행되지 않아 기존 리포트 byte-identical. 관계 도메인 섹션에만 질문
    # 창 기간의 관계 벡터 3축(평가분)을 beta 블록으로 주입 + 단정 금지 가드. 미평가
    # 4축 미노출. 실패해도 섹션 생성 비차단.
    if (relationship_shadow.RELATIONSHIP_BETA_EXPOSE
            and _SECTION_DOMAIN.get(sid) == "relationship"
            and getattr(data, "rel_projections", None)):
        try:
            _beta_block = _relationship_beta_report_block(data, spec)
            if _beta_block:
                lines += ["", *_beta_block]
        except Exception:  # noqa: BLE001 — beta 노출 실패는 섹션 생성 비차단
            _logger.exception("relationship beta 리포트 블록 실패 — 비차단")
    # 관계 위험 dev beta 노출(슬라이스 3 — RELATIONSHIP_RISK_BETA_EXPOSE, dev 전용 우회).
    # production 위험 노출 파이프라인 미변경. 관계 도메인 섹션에서 live 관계 유래 위험
    # 후보만 도메인·밴드 수준으로. 플래그 off면 미실행 → byte-identical. 실패해도 비차단.
    if (relationship_shadow.RELATIONSHIP_RISK_BETA_EXPOSE
            and _SECTION_DOMAIN.get(sid) == "relationship"
            and getattr(data, "risk_shadow", None)):
        try:
            _risk_beta_block = _relationship_risk_beta_report_block(data)
            if _risk_beta_block:
                lines += ["", *_risk_beta_block]
        except Exception:  # noqa: BLE001 — beta 노출 실패는 섹션 생성 비차단
            _logger.exception("relationship risk beta 리포트 블록 실패 — 비차단")
    # 커리어 전이 beta(P4-2 — chat 과 **같은** payload·감사·문구 규약을 재사용한다).
    # report 전용 점수·병목·판정을 새로 만들지 않는다 — 만들면 chat/report 가 서로 다른
    # 판단을 낸다. flag off 면 미실행 → 기존 리포트 byte-identical.
    if sid in _CAREER_TRANSITION_SECTIONS:
        try:
            _career_block = _career_transition_report_block(data)
            if _career_block:
                # 원자적 소유권(INV-29) — 블록이 실제로 만들어졌을 때만 기존 직업 테마
                # 상세 서술의 소유권을 넘긴다. 실패하면 아무것도 붙이지 않는다.
                lines += ["", *_career_block]
        except Exception:  # noqa: BLE001 — beta 노출 실패는 섹션 생성 비차단
            _logger.exception("career transition 리포트 블록 실패 — 비차단")
    # 합격 기류 표지 읽는 법(2026-11-11 점검) — 표지는 후보 줄을 따라 주제·섹션과 무관하게 실린다
    # (학업 리포트 C-02·C-05~07 등). 위에서 규칙을 붙이지 않은 섹션이면 본문 끝에 붙인다.
    if needs_exam_current_rule("\n".join(lines)):
        lines += ["", EXAM_CURRENT_RULE]
    subject_label = spec.subjects[0].label if spec.subjects else "본인"
    return SectionContext(
        section_id=plan.section_id,
        subject_label=subject_label,
        allowed_ganji=data.allowed_ganji,
        allowed_scores=data.allowed_scores,
        allowed_years=data.allowed_years,
        yongsin_element=yongsin,
        evidence_paths=data.evidence_paths,
        multi_subject=len(spec.subjects) > 1,
        gender=str((data.result.input_summary or {}).get("gender") or "unknown"),
        body_prompt="\n".join(lines),
    )


# 관계 인사이트 beta(슬라이스 2) — 3축 라벨·가드(채팅 슬라이스1과 동일 규격).
_REL_BETA_ACT_KO = {"strong": "강", "moderate": "중", "weak": "약", "low": "미약"}
_REL_BETA_STAB_KO = {"favorable": "우호", "neutral": "중립", "adverse": "불리"}
def _career_transition_report_block(data) -> list[str]:
    """직업 테마용 커리어 전이 블록 — chat 과 **같은** consumer 를 쓴다.

    report 전용 해석기·점수·병목·문구 판정을 만들지 않는다. 같은
    `CareerConsumerPayload` + 효과 벡터 + 병목 + claim ledger + 입력 감사를 통과한
    결과만 붙이므로, 같은 명식에 대해 chat 과 report 가 다른 판단을 낼 수 없다.

    **범위는 일반 전망이다.** 리포트는 대화 thread 가 아니라 확인된 지원·면접 사실을
    갖지 않는다. 없는 Episode 를 만들어 "진행 중"처럼 쓰지 않고, 흐름·관문만 말한다.

    Returns:
        LLM 입력 지시문 목록. flag off·근거 부족·감사 실패면 빈 목록(기존 서술 유지).
    """
    from saju_engines import career_chat_consumer
    from saju_shared_types.career_transition import (
        CareerEpisodeStore,
        CareerQueryResolution,
        CareerTransitionKind,
    )

    if not (career_chat_consumer.CAREER_TRANSITION_CHAT_ENABLED
            and career_chat_consumer.CAREER_TRANSITION_CHAT_BETA_EXPOSE):
        return []
    from .chat_service import _career_effect_vector_for

    prep = career_chat_consumer.prepare_career_chat_block(
        CareerEpisodeStore(),
        query_resolution=CareerQueryResolution.GENERAL_CAREER,
        subject_count=1,
        kind=CareerTransitionKind.EXTERNAL_MOVE,
        vector=_career_effect_vector_for(data.candidates),
    )
    if not prep.eligible or not prep.directive:
        return []
    return [
        "[커리어 전이 — 엔진 계산 관문·강약(beta). 아래 범위 안에서만 서술할 것]",
        *prep.directive.splitlines(),
        _CAREER_TRANSITION_REPORT_DIRECTIVE,
    ]


#: 리포트 서술 가드 — chat 의 출력 감사와 같은 금지 범위를 문장으로 고정한다.
_CAREER_TRANSITION_REPORT_DIRECTIVE = (
    "이 블록이 있으면 이직·전환의 진행 단계와 관문 서술은 위 값만 근거로 하고, "
    "본문에서 별도 판정을 새로 만들지 말 것. 합격·성사·입사 확정 단정, 상대 회사의 "
    "의향 추정, 확인되지 않은 진행 상황(지원한 곳·진행 중인 전형) 언급은 금지한다."
)


_RELATIONSHIP_BETA_REPORT_DIRECTIVE = (
    "아래 [관계 인사이트(beta)]는 사람 감수 전 잠정 관측치다. '활성'은 관계 영역이 움직이는 "
    "에너지 세기일 뿐 결혼·이별의 확정이 아니며, 성사·현실 접촉·공식화는 아직 판정하지 않는다. "
    "단정·낙인 없이 활성·유지 우호도·종료압력 세 흐름만 참고해 서술한다. beta·잠정 관측 같은 "
    "내부 상태 고지 문구는 본문에 노출하지 않는다(2026-08-24 사용자 확정 — 실서비스 톤 유지)."
)


def _relationship_beta_report_block(
    data: _ReportData, spec: ReportSpec,
) -> list[str]:
    """관계 도메인 섹션용 관계 벡터 3축 beta 블록(평가분만·미평가 4축 미노출)."""
    signals = relationship_vector_sidecar.build_relationship_beta_signals(
        data.rel_projections, data.result, dictionaries_dir=_DICTS,
        window=(spec.period.start, spec.period.end), cap=8)
    if not signals:
        return []
    lines = [_RELATIONSHIP_BETA_REPORT_DIRECTIVE, "",
             "[관계 인사이트(beta) — 잠정 관측치, 확정 아님]"]
    for s in signals:
        act = _REL_BETA_ACT_KO.get(s.activation_band or "", s.activation_band or "관측")
        stab = _REL_BETA_STAB_KO.get(s.stability_sign or "", "관측 안 됨")
        sep = _REL_BETA_ACT_KO.get(s.separation_band or "", "관측 안 됨")
        lines.append(f"- {s.label}: 관계 활성 {act} · 유지 우호도 {stab} · 종료압력 {sep}")
    return lines


# 관계 위험 dev beta(슬라이스 3 — RELATIONSHIP_RISK_BETA_EXPOSE) — 도메인·밴드만.
_REL_RISK_DOMAIN_LABEL_KO = {
    "finance": "재물", "career": "일·직장", "contract_legal": "계약·법적",
    "health_safety": "건강·안전", "relationship": "관계", "relocation": "이동·이사",
    "selection": "선발·경쟁",
}
_REL_RISK_KIND_BAND_KO = {"pressure": "주의 신호", "incident_risk": "사건 가능 신호"}
_RELATIONSHIP_RISK_BETA_REPORT_DIRECTIVE = (
    "아래 [관계 주의 신호(beta)]는 사람 감수 전의 미검증 잠정 관측치다(calibration 감수·증거 "
    "계약 미완). '주의 신호'는 그 영역에서 신경 쓸 에너지가 있다는 방향일 뿐 사고·갈등·이별의 "
    "확정이 아니다. 구체 사건·날짜·상대 단정, 불안 조장·과장, 미평가 축 언급은 금지하고 도메인·"
    "강도 흐름만 예방적·차분한 톤으로 서술한다. beta·잠정 관측 같은 내부 상태 고지 문구는 "
    "본문에 노출하지 않는다(2026-08-24 사용자 확정 — 실서비스 톤 유지)."
)


def _relationship_risk_beta_report_block(data: _ReportData) -> list[str]:
    """관계 도메인 섹션용 live 관계 유래 위험 beta 블록(도메인·밴드만·구체 사건 미노출)."""
    cands = relationship_shadow.select_live_relationship_risk_candidates(
        list(getattr(data, "risk_shadow", ()) or ()))
    seen: set[tuple[str, str]] = set()
    rows: list[tuple[str, str]] = []
    for c in cands:
        if getattr(c, "suppressed_by_specificity", None):
            continue
        if getattr(getattr(c, "eligibility_status", None), "value", "eligible") != "eligible":
            continue
        band = _REL_RISK_KIND_BAND_KO.get(getattr(getattr(c, "kind", None), "value", ""))
        dom = _REL_RISK_DOMAIN_LABEL_KO.get(getattr(getattr(c, "domain", None), "value", ""))
        if band is None or dom is None:  # VULNERABILITY 등 비노출
            continue
        key = (dom, band)
        if key in seen:
            continue
        seen.add(key)
        rows.append(key)
    if not rows:
        return []
    lines = [_RELATIONSHIP_RISK_BETA_REPORT_DIRECTIVE, "",
             "[관계 주의 신호(beta) — 미검증 잠정 관측치, 사건 확정 아님]"]
    for dom, band in rows[:4]:
        lines.append(f"- {dom} 영역: {band}")
    return lines


def expected_section_total(
    birth: BirthInput, spec: ReportSpec, today: date | None = None,
) -> int:
    """잡 생성 시점의 **확장 후** 섹션 수 — 진행률 분모용(2026-11-07 데굴님 "1/16으로 시작하던데").

    `_expand_report_plans` 의 규칙만 가볍게 재현한다(점수화 없이 명식 계산만):
    RPT_FULL = 고정 + 90세 창 안의 대운 수 / RPT_YEAR = 고정 + 1(Y-05 → 반기 2페이지) /
    RPT_FOCUS = 고정 + 예측 창 연도 수(기간 종합 섹션이 있을 때). 계산 실패 시 고정 수.
    """
    plans = build_section_plans(spec)
    n = len(plans)
    try:
        if spec.product_code == "RPT_YEAR":
            if spec.period.start[:4].isdigit() and any(p.section_id == "Y-05" for p in plans):
                return n + 1
            return n
        if spec.product_code == "RPT_FOCUS":
            base = (
                "RP-06"
                if is_pair_relationship(spec)
                else _FOCUS_SPECTRUM_BASE.get(spec.topic or "", "C-03")
            )
            if not any(p.section_id == base for p in plans):
                return n
            return n + len(_forecast_years(spec, today or date.today()))
        if spec.product_code == "RPT_FULL" and any(p.section_id == "F-14" for p in plans):
            if not (spec.period.start[:4].isdigit() and spec.period.end[:4].isdigit()):
                return n
            result = calculate(birth.model_copy(update={"reference_date": today or date.today()}))
            lc = result.luck_cycles
            if lc is None or not lc.daewoon_table:
                return n
            hi_year = int(spec.period.end[:4])
            return n + sum(1 for d in lc.daewoon_table if d.approx_start_date.year <= hi_year)
    except Exception:  # noqa: BLE001 — 분모 추정 실패는 잡 생성을 막지 않는다(진행 중 갱신됨)
        _logger.exception("expected_section_total 실패 — 고정 섹션 수로 대체")
    return n


def plan_report(
    birth: BirthInput,
    spec: ReportSpec,
    today: date | None = None,
    *,
    partner_birth: BirthInput | None = None,
) -> list[SectionContext]:
    """dry-run — 전 섹션의 실데이터 컨텍스트만 생성(LLM 미호출, 검증·개발용)."""
    data = _ReportData(birth, spec, today or date.today(), partner_birth=partner_birth)
    plans = _expand_report_plans(build_section_plans(spec), data)  # 분할 페이지 포함
    return [build_section_context(p, spec, data) for p in plans]


# 위험 노출 대상 섹션(감수 62차 확대 — RISK_ENGINE.md §7 지정 지점 + Y-09):
# 기존 목차 슬롯 재사용(목차 변경 없음). 감수된 채팅 경로와 동일한 게이트·
# 상태기·감사(run_exposed_reading)를 소비한다. 섹션별 질문 유형·대상
# 도메인은 payload 필터(선별보다 먼저)로 강제된다.
_RISK_EXPOSED_SECTIONS: dict[str, dict] = {
    "C-06": {"question_type": "period_overview", "target_domains": ()},
    "F-18": {"question_type": "single_domain_period",
             "target_domains": ("health_safety",)},
    "Y-09": {"question_type": "single_domain_period",
             "target_domains": ("health_safety",)},
    "RL-05": {"question_type": "single_domain_period",
              "target_domains": ("relocation",)},
}
# 하위 호환(기존 로그·테스트 참조) — 대표 섹션 ID.
_RISK_EXPOSED_SECTION_ID = "C-06"

# 위험 서술 3층 프레임 + 건강 가드(2026-07-23 데굴님 승인 D·E) — 위험 payload가
# 실제 주입되는 섹션에만 부착한다(비주입·BYPASS 경로 프롬프트 불변). 기존 위험
# instruction 블록(RISK_EXPOSURE_INSTRUCTION_BLOCK)은 shape 검증과 얽혀 불변 유지.
_RISK_SECTION_LAYER_DIRECTIVE = (
    "[위험 서술 프레임 — 3층 분리]\n"
    "riskEpisodes 서술 순서: ①전통 해석 — classicalInterpretation을 활용해 '전통적으로 "
    "…로 해석하기도 합니다' 형으로, 감추거나 지나치게 완화하지 말고 전달 ②이번 명식에서 "
    "확인된 근거 — 제공된 관계·시기 근거로만 ③현실 확인 항목 — exposureCheckItems를 "
    "확인 조건('실제로 해당 활동이 많다면 주의 수준을 높이라')으로 ④보호·반대 신호가 "
    "있으면 함께. 세 층을 한 문장에 섞지 않는다. suddenAdversitySummary가 있으면 "
    "'횡액'은 단독 사건이 아니라 구성 위험(componentRefs)을 함께 나열하는 묶음 설명으로만 "
    "쓴다. '조금 조심하면 아무 문제 없다'식 상쇄 완화 금지.\n"
    "[건강 서술 가드] 특정 질병 진단·사망·생명 위험 예측·치료 중단·약물 변경 권고 금지. "
    "실제 증상이 있다면 의료적 확인을 안내한다. 전통 오행-신체 대응(bodyAreaHint)은 "
    "'전통적으로 그렇게 해석한다'로만 쓰고 실제 의학 판정과 분리한다. 사고·수술을 "
    "살(煞)·귀신·조상 등 초자연 인과로 설명하지 않는다. 사용자가 제공한 병력은 해당 "
    "대상의 풀이에서만 쓰고 동반자 서술로 전이하지 않는다."
)

# 도메인별 전문(주 소유) 섹션 — (product 계열, domain) → 섹션 ID.
_RISK_DOMAIN_SPECIALIST: dict[str, dict[str, str]] = {
    "health_safety": {"RPT_FULL": "F-18", "RPT_YEAR": "Y-09"},
    "relocation": {"RPT_FOCUS": "RL-05"},
}


def resolve_risk_owner(
    product_code: str, domain: str,
    available_section_ids: frozenset[str],
) -> str | None:
    """(product, domain)의 위험 상세(OWNER_DETAIL) 주 소유 섹션(감수 62차 P1).

    **실존 섹션 안에서만** 결정: ①전문 섹션이 실제 목차에 있으면 그 섹션
    ②없고 C-06이 있으면 C-06 ③둘 다 없으면 None(NO_AVAILABLE_OWNER_
    SECTION — 감사 기록·미노출). 불변식: owner ∈ available ∪ {None}.
    """
    specialist = _RISK_DOMAIN_SPECIALIST.get(domain, {}).get(product_code)
    if specialist and specialist in available_section_ids:
        return specialist
    if "C-06" in available_section_ids:
        return "C-06"
    return None


def _try_risk_exposed_section(
    data: _ReportData,
    spec: ReportSpec,
    body_prompt: str,
    system: str,
    call_type: str,
    subject_id: str | None,
    section_id: str = "C-06",
    available_section_ids: frozenset[str] = frozenset({"C-06"}),
    owner_id: str | None = None,
) -> tuple[str | None, str]:
    """위험 노출 섹션 시도(감수 62차 확대) — (완성 본문 | None, 유효 prompt).

    owner_id(2026-11-28): 구조화 호출의 사용량 적재용 — 이 경로의 호출은 지금까지
    `llm_usage` 에 남지 않았다. 중단·메인 공급자 쿨다운이거나 provider 장애로 안전 문구만
    남으면 위험 본문 없이 기존 생성 경로(폴백 공급자·중단 처리 포함)로 넘긴다.

    리포트는 기간이 상품 파라미터로 명시적이므로 파서 매핑 없이 섹션별
    질문 유형·도메인을 직접 전달한다(시간 재해석 없음 — allowed_years가
    SSOT, **정확한 연도 집합**으로 payload를 필터: {2026,2028}에서 2027
    배제). 보고서 단위 소유권(owner resolver)·중복 억제: 이미 다른 섹션이
    상세 노출한 canonicalEpisodeKey는 결정적으로 제외하고 운영 오류로
    적재한다(보고서 실패 없음). 반환 계약은 기존과 동일.
    """
    from saju_engines.risk_presentation import estimate_tokens

    from . import risk_exposure_bootstrap as _reb
    from . import risk_exposure_service as _res

    if not _res.exposure_mode_active():
        return None, body_prompt
    try:
        years = data.allowed_years
        if not years:
            return None, body_prompt
        section_cfg = _RISK_EXPOSED_SECTIONS.get(
            section_id, _RISK_EXPOSED_SECTIONS["C-06"])
        payload = _reb.build_risk_payload(
            # 요청 로컬 snapshot 만 쓴다(보안 점검 S6, 2026-10-24): 본인 후보가 0건일 때
            # `scorer.risk_shadow` 로 폴백하면 직전 채점분(궁합 상대)의 위험 후보가 본인
            # 섹션에 들어갔다. 폴백 없음 = 후보 없음.
            list(getattr(data, "risk_shadow", ()) or ()),
            question_type=section_cfg["question_type"],
            target_domains=tuple(section_cfg["target_domains"]),
            allowed_periods=frozenset(str(y) for y in years))
        # 보고서 단위 소유권·중복 억제(P0⑤): 이 섹션이 owner가 아닌
        # 도메인의 episode와, 이미 상세 노출된 key를 결정적으로 제외.
        if payload:
            kept_records, kept_llm, removed = [], [], []
            llm_iter = iter(payload.get("llmRiskEpisodes") or [])
            for rec in payload.get("presentationRecords") or []:
                llm_ep = (next(llm_iter, None)
                          if rec.get("presentationLevel") != "none"
                          else None)
                key = str((rec.get("diagnostics") or {}).get(
                    "episodeKey", ""))
                domains = [str(d) for d in (rec.get("domains") or [])]
                owner = resolve_risk_owner(
                    spec.product_code, domains[0] if domains else "",
                    available_section_ids)
                reason = None
                if owner is None:
                    reason = "NO_AVAILABLE_OWNER_SECTION"
                elif owner != section_id:
                    reason = f"OWNED_BY:{owner}"
                elif key in data.risk_exposed_keys:
                    reason = "DUPLICATE_EPISODE_SUPPRESSED"
                    _logger.error(
                        "report_risk duplicate episode key=%s section=%s"
                        " — 결정적 dedup(운영 오류)", key, section_id)
                if reason is None:
                    kept_records.append(rec)
                    if llm_ep is not None:
                        kept_llm.append(llm_ep)
                else:
                    removed.append({"episodeKey": key, "reason": reason})
                    kept_records.append(
                        {**rec, "reportOwnershipStatus": reason})
            payload = {**payload, "presentationRecords": kept_records,
                       "llmRiskEpisodes": kept_llm,
                       "reportOwnershipRemoved": removed}
            if not kept_llm:
                payload = None  # 이 섹션 몫 없음 — SUPPRESSED 경로
        if payload:
            # 3층 프레임·건강 가드(승인 D·E) — 주입 예정 섹션에만 부착
            # (이후 base_prompt_tokens·baseline_prompt 모두 이 본문 기준).
            body_prompt = body_prompt + "\n\n" + _RISK_SECTION_LAYER_DIRECTIVE
        inputs = _reb.exposure_runtime_inputs(call_type)
        prompt, _sys, obs = _res.apply_risk_exposure(
            body_prompt, system,
            payload=payload,
            subject_id=subject_id,
            question_type=section_cfg["question_type"],
            temporal_scope="future",
            future_period_range=(str(min(years)), str(max(years))),
            counter=inputs["counter"],
            counter_model_id=inputs["counter_model_id"],
            resolved_model_id=inputs["resolved_model_id"],
            model_context_limit=inputs["context_limit"],
            base_prompt_tokens=estimate_tokens(body_prompt),
            user_input_tokens=0,
            existing_context_tokens=estimate_tokens(system),
            response_reserve=inputs["response_reserve"])
        _logger.info("report_risk_gate section=%s %s", section_id, obs)
        from .risk_exposure_monitor import observe_disposition
        observe_disposition(obs, surface=f"report:{section_id}")
        if obs.get("disposition") != "INJECTED" or not payload:
            # SUPPRESSED=guard 부착 prompt·BYPASS=원본 — 기존 경로로.
            return None, prompt
        if not llm_client.direct_primary_call_ready():
            # 구조화 호출은 폴백 공급자가 없다 — 실패할 호출을 내지 않고 기존 경로로.
            _logger.info("report_risk_flow_not_run section=%s reason=primary_unavailable",
                         section_id)
            return None, body_prompt
        flow = _reb.run_exposed_reading(
            baseline_prompt=body_prompt,
            injected_prompt=prompt,
            system=system,
            observability=obs,
            payload=payload,
            call_type=call_type,
            request_context_id=(
                f"report:{subject_id or 'anon'}:{spec.product_code}:"
                f"{section_id}"),
            renderer=_tighten,
            owner_id=owner_id, ref_id=subject_id, surface="report",
            product_code=f"{spec.product_code}:{section_id}")
        _logger.info(
            "report_risk_flow_result section=%s outcome=%s attempts=%s provider_calls=%s",
            section_id, flow.get("outcome"),
            [a.get("kind") for a in flow.get("attempts") or []],
            flow.get("provider_reports"))
        if _reb.ended_on_provider_failure(flow):
            # provider 장애·소진 — 안전 문구를 섹션 본문으로 싣지 않고 기존 생성으로.
            return None, body_prompt
        if flow["outcome"] in ("DELIVER_GENERATED",
                               "DELIVER_SAFE_FALLBACK"):
            if flow["outcome"] == "DELIVER_GENERATED":
                # 상세 노출 원장 기록 — 보고서 내 동일 key 중복 억제(P0⑤).
                for rec in payload.get("presentationRecords") or []:
                    key = str((rec.get("diagnostics") or {}).get(
                        "episodeKey", ""))
                    if key and rec.get("presentationLevel") != "none" \
                            and "reportOwnershipStatus" not in rec:
                        data.risk_exposed_keys.add(key)
            return flow["final_text"], prompt
        # BLOCK: 위험 본문 미전달 — 위험 없는 기존 생성으로 폴백(원본).
        return None, body_prompt
    except Exception:  # noqa: BLE001 — 위험 경로 실패=기존 경로(불변)
        _logger.exception("report_risk_section 실패 — 기존 경로 폴백")
        return None, body_prompt


#: 배경 claim 재감사 잔존 시 이 섹션을 대체할 문구(새 LLM 호출 없음).
_BG_SECTION_FALLBACK = (
    "이 시기의 장기 대운 배경은 이미 선택된 흐름의 체감을 이해하는 참고로만 씁니다. "
    "사건의 발생 여부나 이 시기가 선택된 이유를 여기서 단정하지 않습니다."
)


def _audit_section_text(
    section_id: str, text: str, *, background_present: bool = False
) -> str:
    """섹션 본문 감사 — ①금지 주장 감사·교체 ②한글 AI 티 문체 감사(2026-10-19).

    ②는 자동 교정 3종(A-3·A-8·D-1a)만 본문에 반영하고 나머지는 로그 전용. 간지·숫자가
    변하면 엔진이 교정을 폐기한다. 섹션 제목은 본문 밖이라 대상이 아니다.
    """
    text = _audit_section_claims(section_id, text, background_present=background_present)
    tell = audit_ai_tells(text, "report")
    if tell.fixes or tell.findings:
        _logger.warning("ai_tell_audit scope=report section=%s %s", section_id, tell.summary())
    return tell.text


def _audit_section_claims(
    section_id: str, text: str, *, background_present: bool = False
) -> str:
    """섹션 본문의 금지 주장 감사·교체. 정책이 없으면 원문 그대로.

    새 LLM 호출을 만들지 않는다. patch 로 해결되지 않으면 그 섹션만 안전 문구가 된다.

    대운 배경 claim 은 **전 섹션** 대상이라 evidence 정책과 무관하게 먼저 감사한다.
    다만 enforcement 는 `post_selection` 모드에서만 — current 모드는 탐지·계수만 하고
    출력을 건드리지 않는다(모드 분기가 patch 호출 이전에 있다).
    """
    enforce = (
        active_event_engine_flags().daewoon_hwa_mode is DaewoonHwaMode.POST_SELECTION
    )
    bg = audit_daewoon_hwa_claims(
        section_id, text, enforce=enforce,
        background_present=background_present,
        fallback_text=_BG_SECTION_FALLBACK if enforce else None,
    )
    if bg.violations:
        _logger.warning(
            "대운 배경 claim 감사: section=%s 위반=%s 배경=%s enforce=%s "
            "patch=%s 잔존=%s fallback=%s",
            section_id, [v.claim_id for v in bg.violations],
            background_present, enforce, bg.patched,
            [v.claim_id for v in bg.remaining], bg.fell_back,
        )
    text = bg.text
    policy = _SECTION_EVIDENCE_POLICY.get(section_id)
    if policy is None or policy.claim_policy_id is None:
        return text
    claim_pol = section_claim_policy(policy)
    if claim_pol is None:
        return text
    outcome = audit_and_patch_generated_section(
        text, claim_pol, policy_id=policy.claim_policy_id
    )
    if outcome.violations:
        _logger.warning(
            "섹션 금지 주장 감사: section=%s 위반=%s patch=%s fallback=%s",
            section_id,
            [v.claim_id for v in outcome.violations],
            outcome.patched,
            outcome.fell_back,
        )
    return outcome.text


def generate_report(
    birth: BirthInput,
    spec: ReportSpec,
    today: date | None = None,
    display_name: str = "회원",
    *,
    owner_id: str | None = None,
    subject_id: str | None = None,
    partner_birth: BirthInput | None = None,
    progress_fn: Callable[[int, int], None] | None = None,
    prior_sections: Mapping[str, SectionResult] | None = None,
    section_sink: Callable[[SectionResult], None] | None = None,
) -> ReportResult:
    """보고서 실생성 — ReportBuilder에 실데이터 컨텍스트 + llm_client 주입.

    owner_id·subject_id가 있으면 개인화(현실 신호 시그니처·코호트) LEI 정렬축이 후보 선별에 반영.
    prior_sections·section_sink 는 LLM 서비스 중단 재개용(통과 섹션 재사용·부분 보존 —
    report_builder 참조).

    Raises:
        RuntimeError: LLM 키 미설정(메인·폴백 모두) — 호출 측에서 dry-run 안내.
        LLMServiceSuspended: 비용 소진 일시 중단(llm_client) — 호출 측이 잡을 보류한다.
    """
    if not llm_client.is_available():
        raise RuntimeError("LLM API 키 미설정 — plan_report(dry-run)로 검증하세요")
    data = _ReportData(
        birth,
        spec,
        today or date.today(),
        owner_id=owner_id,
        subject_id=subject_id,
        partner_birth=partner_birth,
    )
    _base_call_type = (
        "report_full_section" if spec.product_code == "RPT_FULL" else "report_focus_section"
    )
    persona_block = None
    try:
        from saju_engines.persona import PersonaEngine

        persona_block = PersonaEngine(_DICTS).build_block(spec.persona, display_name)
    except ValueError:
        persona_block = None

    def _regen_note(prompt: str, attempt: int) -> str:
        """정합성 재생성(attempt>0) 시 본문에 덧붙는 교정 지시 — 토큰 축소와 무관."""
        if attempt <= 0:
            return prompt
        return prompt + (
            f"\n\n[재생성 {attempt}회차] 직전 응답이 정합성 검사에 실패했다 — "
            "분량·간지·점수 규칙을 다시 확인하고, 내부 분류 용어(관계 발동/용기신 품질/"
            "복수 가능성 등)와 '근거 경로:' 표기를 본문에 노출하지 말 것(일상어로 풀어 서술)."
        )

    # 이 보고서의 실존 위험 섹션 집합(owner resolver 입력 — 감수 62차 P1).
    _available_risk_sections = frozenset(
        p.section_id for p in build_section_plans(spec)) & frozenset(
        _RISK_EXPOSED_SECTIONS)

    def generate_fn(plan: SectionPlan, context: SectionContext, attempt: int):
        # 섹션별 호출 유형 — 상대 운 표가 붙는 궁합 섹션만 두 배 상한(2026-10-15).
        call_type = _section_call_type(_base_call_type, data, plan.section_id)
        # 보고서 전용 시스템 프롬프트(대화와 분리 — '정보 없음' 회피 문구 미포함).
        system = llm_client._REPORT_SYSTEM_PROMPT
        if persona_block:
            system = system + "\n\n" + persona_block
        # C-06 위험 노출(테마사주 배선): 감수된 게이트·상태기·감사 전체를
        # 채팅과 동일하게 소비 — INJECTED 성공 시 그 본문 사용, 그 외
        # (BYPASS/SUPPRESSED/BLOCK)는 유효 prompt로 기존 경로 계속.
        risk_prompt_override: str | None = None
        if plan.section_id in _RISK_EXPOSED_SECTIONS and attempt == 0:
            risk_text, effective_prompt = _try_risk_exposed_section(
                data, spec, context.body_prompt, system, call_type,
                subject_id or owner_id,
                section_id=plan.section_id,
                available_section_ids=_available_risk_sections,
                owner_id=owner_id)
            if risk_text is not None:
                risk_text = _apply_style_audits(plan.section_id, risk_text, data, spec)
                data.record_opening(risk_text)
                data.record_section_text(plan.section_id, risk_text)
                return risk_text, 0, len(risk_text)
            if effective_prompt != context.body_prompt:
                risk_prompt_override = effective_prompt  # SUPPRESSED guard
        # Context Reduction(docs/09 L333) — 섹션 입력(본문+시스템)이 토큰 상한을 넘으면(가드
        # 예외) 단계를 올려 가변 블록(다년 월별·연도별 흐름)을 ★주목 위주로 축소하고 재호출한다.
        # 상한 내 섹션은 0단계로 한 번에 통과(전체 12개월 유지) — 초과한 섹션만 축소된다.
        last_exc: TokenBudgetExceeded | None = None
        for reduction_level in range(_MAX_REPORT_REDUCTION + 1):
            ctx = (
                context
                if reduction_level == 0
                else build_section_context(plan, spec, data, reduction_level=reduction_level)
            )
            try:
                body = (risk_prompt_override
                        if risk_prompt_override is not None
                        and reduction_level == 0 else ctx.body_prompt)
                text = llm_client.generate_reading(
                    _regen_note(body, attempt),
                    call_type=call_type,
                    system=system,
                    product_code=f"{spec.product_code}:{plan.section_id}",
                    owner_id=owner_id,
                    surface="report",
                    ref_id=subject_id,
                )
                if reduction_level > 0:
                    _logger.info(
                        "report Context Reduction 적용: section=%s level=%d (입력 상한 초과 회피)",
                        plan.section_id,
                        reduction_level,
                    )
                text = _tighten(text)  # 지면 낭비 정규화(공백수정)
                # 성립 불가 간지 관계 주장 제거(2026-10-27, 채팅과 동일 — 재호출 없음).
                text, _bad_rel = strip_impossible_relation_claims(text)
                if _bad_rel:
                    _logger.warning(
                        "impossible_relation_stripped surface=report section=%s pairs=%s",
                        plan.section_id, [f"{c.pair}{c.relation}" for c in _bad_rel],
                    )
                # 겉/속 거짓 역접 재작성(2026-10-01) — 채팅과 같은 결정론 후처리(재호출 없음).
                text, _fc = rewrite_false_contrast(text)
                if _fc:
                    _logger.warning(
                        "false_contrast_rewritten surface=report section=%s count=%d",
                        plan.section_id, len(_fc),
                    )
                # 내부 표기 누수 교정(2026-10-22, 채팅과 동일): '1위로' → 서술어, 'YYYY-MM' →
                # 'YYYY년 M월'.
                text, _rank = rewrite_rank_labels(text)
                text, _plabel = rewrite_raw_period_labels(text)
                if _rank or _plabel:
                    _logger.warning(
                        "internal_label_rewritten surface=report section=%s rank=%s period=%s",
                        plan.section_id, _rank, _plabel,
                    )
                # 원국 지지 자리 십성 표기 감사(2026-10-13) — 명확한 불일치만 결정론 교정. 궁합처럼
                # 두 사람이 나오는 리포트는 어느 사람의 자리인지 확정할 수 없어 건너뛴다.
                if data.partner_result is None and data.result.pillars is not None:
                    text, _tg = audit_ten_god_labels(
                        text, facts_from_pillars(data.result.pillars),
                    )
                    if _tg:
                        _logger.warning(
                            "ten_god_label_fixed surface=report section=%s fixes=%s",
                            plan.section_id, [(f.position, f.written, f.corrected) for f in _tg],
                        )
                # 섹션 claim 감사 — 생성 직후, **이 섹션 범위**에서만. 전체 문서
                # 오프셋 변환이 필요 없고 W-05 정책이 W-03 문장에 적용될 여지도 없다.
                # 위반 → 결정적 patch → 재감사 → 남으면 이 섹션만 안전 문구로 대체.
                text = _audit_section_text(
                    plan.section_id, text,
                    background_present=plan.section_id in data.bg_injected_sections,
                )
                # 이동 주체 단정 감사(2026-10-15) — 로그 전용, 본문 불변(채팅과 동일 어구).
                _agency_hits = mobility_agency_claims(text)
                if _agency_hits:
                    _logger.warning(
                        "mobility_agency_audit surface=report result=violation section=%s hits=%s",
                        plan.section_id, _agency_hits[:6],
                    )
                # 문체 통일·회고 어미·월 단위 감사(2026-11-07, 재호출 없음).
                text = _apply_style_audits(plan.section_id, text, data, spec)
                data.record_opening(text)  # 다음 섹션의 '서두 반복 금지' 재료(순차 생성)
                data.record_section_text(plan.section_id, text)  # F-14b 통합 재료(2026-11-07)
                return text, 0, len(text)  # 토큰은 llm_client 장부가 집계(cached 포함)
            except TokenBudgetExceeded as exc:
                last_exc = exc  # 다음 단계로 더 축소해 재시도
        # 최대 축소(연도별까지)로도 상한을 못 맞춘 경우만 마감 — 현실 입력에선 미발생.
        raise last_exc  # type: ignore[misc]

    builder = ReportBuilder(
        dictionaries_dir=_DICTS,
        # 표지·부록의 '사전 버전' — 기본값 "1.0.0" 고정 노출 결함 수정(2026-09-10 사문 감사).
        dict_version=report_dict_version(_DICTS),
        context_builder=lambda plan, s: build_section_context(plan, s, data),
        generate_fn=generate_fn,
        progress_fn=progress_fn,
        # 분할 페이지 확장(십년 풀이·한해 반기·테마 연도별 상세, docs/10) — 잔여 대운
        # 수·예측 연도는 명식 데이터가 필요해 plan 계층이 아닌 여기서 확장한다.
        plan_expander=lambda plans: _expand_report_plans(plans, data),
        section_sink=section_sink,
    )
    result = builder.build(spec, display_name=display_name, prior_sections=prior_sections)
    # 간지 달력표 결정론적 첨부 — LLM 생성·분량 캡(_repair_section) 모두 거친 뒤 본문 끝에 붙인다.
    # 표는 엔진 계산값이므로 절단·정합성 검사·간지 변형 대상에서 제외한다(절대원칙 1).
    cal_md = ""
    for sec in result.sections:
        if sec.passed:
            # LLM이 '癸丑(계축) (계축)'처럼 독음을 겹쳐 쓴 병기를 결정론적으로 정리(간지 자체 불변).
            sec.text = _dedupe_ganji_ko(sec.text)
        if sec.section_id in _GANJI_CALENDAR_SECTIONS and sec.passed:
            if not cal_md:
                cal_md = data.ganji_calendar_md()
            if cal_md:
                sec.text = f"{sec.text}\n\n{cal_md}".strip()
    if cal_md:
        result.total_chars = sum(len(s.text) for s in result.sections if s.passed)
    attach_structured_sections(result, data)
    return result


def apply_report_style_audits(
    section_id: str, text: str, *, style: str, past_decade_page: bool, decade_page: bool,
) -> str:
    """섹션 본문의 문체·시제·단위 결정론 교정(2026-11-07 데굴님 "제안대로 + 문체 통일").

    ① 페르소나 말투가 해요체면 하다체·합쇼체 종결을 해요체로(안전한 활용만, 나머지는 로그).
    ② 대운별 페이지는 'YYYY년 M월'을 'YYYY년'으로(입력이 연 단위뿐). 연도 없는 'M월'은 로그.
    ③ 지난 대운 페이지는 과거 사실 단정 종결을 '~을 수 있어요'(적중 확인 유도형)로.
    순서는 ①→②→③ — ③의 패턴이 해요체 종결을 전제한다.
    """
    if style == "haeyo":
        r = unify_haeyo(text)
        if r.fixes or r.unresolved:
            _logger.warning(
                "style_unified surface=report section=%s fixes=%d unresolved=%s",
                section_id, len(r.fixes), r.unresolved[:8],
            )
        text = r.text
    if decade_page:
        text, stripped, bare = strip_month_detail(text)
        if stripped or bare:
            _logger.warning(
                "month_detail_audit surface=report section=%s stripped=%s bare=%s",
                section_id, stripped[:6], bare[:6],
            )
    if past_decade_page:
        text, hedged = hedge_retrospective(text)
        if hedged:
            _logger.warning(
                "retro_tense_hedged surface=report section=%s fixes=%s",
                section_id, hedged[:6],
            )
    return text


def _apply_style_audits(
    section_id: str, text: str, data: _ReportData, spec: ReportSpec,
) -> str:
    """generate_fn 배선 — 페르소나 말투·대운 페이지 상태(지남/현재/예정)를 데이터에서 읽는다."""
    lc = data.result.luck_cycles
    idx = data.decade_index.get(section_id)
    cur = lc.current_daewoon_index if lc is not None else None
    return apply_report_style_audits(
        section_id, text,
        style=spec.persona.speech.style,
        decade_page=idx is not None,
        past_decade_page=idx is not None and cur is not None and idx < cur,
    )


def attach_structured_sections(result: ReportResult, data: _ReportData) -> None:
    """엔진 확정 구조 데이터를 섹션 결과에 붙인다(LLM 비생성, 검사·절단 대상 아님 — 절대원칙 1).

    총운 F-14 인생 그래프(`LifeGraph`, 2026-11-07) — 프론트가 SVG로 그리고, 대운별 상세·종합·
    요약 카드의 마커 목록과 같은 객체라 그림과 글이 어긋나지 않는다. 다른 상품·섹션은 None.
    """
    if data.life_graph is None:
        return
    for sec in result.sections:
        if sec.section_id == "F-14":
            sec.data = data.life_graph.model_dump(mode="json")
