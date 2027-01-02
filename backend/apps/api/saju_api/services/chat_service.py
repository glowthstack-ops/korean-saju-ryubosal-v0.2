"""대화형 통변 오케스트레이션 서비스 (v2.2 MVP — 단일 질문 → 정확한 풀이).

파이프라인(docs/01·03): 파서(T3.1 룰 기반) → 대상/광범위 판정(T3.2) → 실행 계획(T3.3)
→ 만세 계산(캐시) → 이벤트 스코어링(P2) + 계층 필터 → Graph Retrieval(T2.2)
→ Context Reduction + LLM 입력 직렬화(T3.4/5, 가드 경유) → LLM 서술(또는 dry-run).

비분석 라우트(Q11~Q14)·too_broad·대상 확인은 LLM/엔진 호출 없이 정책 응답을 돌려준다.
대화 연속성(직전 intent 상속 등)은 Phase 4 Conversation Layer에서 확장한다.
"""

from __future__ import annotations

import difflib
import hashlib
import logging
import re
import time
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field
from saju_manse_analysis.luck.luck_calendar import luck_month_label, shift_month_label
from saju_manse_analysis.yongsin.operational_role_config import is_unfavorable_role

from saju_engines import (
    EventEngineV2,
    GraphIndex,
    counseling_arbiter,
    filter_year_candidates,
    load_event_graph,
    period_v2_config,
)
from saju_engines.agent_relations import agent_relation_lines, detect_agent_question
from saju_engines.ai_tell_audit import audit_ai_tells
from saju_engines.amjang_ten_god import amjang_ask, amjang_block
from saju_engines.answer_label_audit import (
    absence_declarations,
    audit_entry_candidate_coverage,
    audit_intensity_claims,
    entry_window_labels_present,
    extract_entry_slots,
    format_ym_ko,
    relative_year_mentions,
    rewrite_rank_labels,
    rewrite_raw_period_labels,
)
from saju_engines.assistant_commitments import (
    extract_commitments,
    match_commitments,
    mentions_commitment,
    merge_commitments,
    prior_statement_lines,
)
from saju_engines.axis_arrival_lens import (
    LENS_POSITION,
    axis_arrival_block,
    is_judged_selection,
    lens_for,
)
from saju_engines.career_field import build_career_field_facts, render_career_field_lines
from saju_engines.chart_interpretation import (
    build_luck_grounding,
    career_exit_lecture_block,
    luck_dohwa_sinsal_line,
    yeokma_natal_lines,
    yeokma_period_lines,
)
from saju_engines.clash_relief import luck_clash_relief_block
from saju_engines.climate_image import climate_image_block
from saju_engines.commitment_audit import audit_answer
from saju_engines.companion_alias import AliasEntry, merge_attached_partner
from saju_engines.companion_similarity import augment_relation_type, augment_subject_mode
from saju_engines.compatibility_engine import analyze_compatibility, compatibility_lines
from saju_engines.context_reducer import _DOMAIN_EVENT_KEYS as DOMAIN_EVENT_KEYS
from saju_engines.context_reducer import (
    PERSONAL_REPEAT_DIRECTIVE,
    PERSONAL_REPEAT_LABEL_PREFIX,
    build_birth_summary,
    build_llm_input,
    build_monthly_overview,
    event_ko,
    family_verdict_directive,
    first_sentence,
    period_other_directive,
    serialize_with_guard,
)
from saju_engines.contrast_rewrite import rewrite_false_contrast
from saju_engines.conversation import (
    ConversationEngine,
    is_affirm_continue,
    overlaps_exclusions,
    tr_year_span,
)
from saju_engines.conversation_store import ConversationStore
from saju_engines.counsel_frame import (
    FRAME_DOMAINS,
    PICK_FRAME_DIRECTIVE,
    asks_timing,
    counsel_style_directives,
    frame_directive,
    frame_kind,
    is_pick_question,
    repeat_timeline_directive,
    said_periods,
    strength_side_of,
    verdict_first,
)
from saju_engines.counterfactual_context import (
    build_counterfactual_context,
    counterfactual_lines,
)
from saju_engines.daewoon_progression import resolve_all_daewoon_progressions
from saju_engines.daewoon_turn import (
    YearSignal,
    daewoon_position_lines,
    daewoon_turn_lines,
    jiao_date_of,
    reported_event_distance_line,
    shift_year_lines,
)
from saju_engines.date_answer_audit import rewrite_avoid_ranges, strip_closing_question
from saju_engines.date_selection import (
    GRADE_NONE_NOTE,
    DateSelectionEngine,
    reality_allows_day,
)
from saju_engines.date_table_audit import audit_date_table_answer
from saju_engines.effective_subjects import AttachedCompanion, build_effective_subjects
from saju_engines.entry_channel import ENTRY_CHANNEL_DIRECTIVE, entry_channel_lines
from saju_engines.entry_slots import (
    assign_entry_slots,
    entry_slot_directive,
    is_earliest_question,
    resolve_mode,
)
from saju_engines.event_engine_config import build_event_engine_v2
from saju_engines.event_lexicon import event_narration_directive
from saju_engines.exam_caution_lens import exam_caution_block
from saju_engines.exam_form_lens import exam_form_block
from saju_engines.exam_stage_traits import exam_stage_trait_lines
from saju_engines.execution_flow import execution_block
from saju_engines.fortune_balance_shadow import fortune_balance_records
from saju_engines.gender_kin_audit import audit_gender_kin_claims
from saju_engines.gongmang_claim_audit import audit_gongmang_claims
from saju_engines.graph_builder import GRAPH_VERSION
from saju_engines.graph_retrieval import structure_facts, timeline_year_of
from saju_engines.hidden_latent_activation import hidden_latent_block
from saju_engines.horizon import (
    ENTRY_WINDOW_DIRECTIVE,
    ENTRY_WINDOW_OFF_KINDS,
    horizon_directive,
    month_add,
    resolve_horizon,
)
from saju_engines.ilju_mention_audit import audit_ilju_mention
from saju_engines.ilju_patterns import SELF_PORTRAIT_DIRECTIVE, is_self_portrait_question
from saju_engines.impossible_relation_audit import strip_impossible_relation_claims
from saju_engines.intent_event_filter import IntentEventFilter
from saju_engines.job_change_report import asks_new_job_change
from saju_engines.job_move_gain import is_job_move_gain_question, job_move_gain_lines
from saju_engines.job_separation import is_bare_job_separation, is_job_separation
from saju_engines.layer_label_audit import audit_layer_labels
from saju_engines.life_event_followup import followup_candidates
from saju_engines.lifetime_scan import (
    CHAT_TABLE_MAX_YEARS,
    PER_DECADE_CAP,
    lifetime_pillars,
    merge_yearly_luck,
    select_lifetime_years,
)
from saju_engines.llm_event_serializer import EXAM_CURRENT_RULE, needs_exam_current_rule
from saju_engines.llm_guard import TokenBudgetExceeded, estimate_tokens
from saju_engines.love_separation import love_separation_block, love_separation_natal_lines
from saju_engines.luck_hierarchy import build_luck_hierarchy
from saju_engines.luck_hierarchy_render import (
    render_hierarchy_appendix,
    render_hierarchy_narrative,
    render_period_role_summary,
    render_v2_slot_status,
)
from saju_engines.luck_phase import STUDY_STAGE_IDS, daewoon_life_stage_lines
from saju_engines.marital_counsel import (
    DIVORCE_WORDS,
    MEETING_ACTIVE_DIRECTIVE,
    decision_style_lines,
    is_marital_context,
    is_marital_issue_question,
    is_meeting_when_question,
    is_partner_violence,
    is_spouse_infidelity_question,
    marital_directives,
    marital_strain_block,
    met_year_lines,
    own_turn_lines,
    pair_marital_lines,
    pair_stem_feed_lines,
)
from saju_engines.marriage_decision_window import (
    asks_spouse_virtue,
    clash_reason,
    decision_window_block,
    decision_years,
    is_marriage_decision_question,
    pair_decision_window_block,
)
from saju_engines.marriage_marker_shadow import detect_marriage_marker_shadow
from saju_engines.mobility_agency import (
    AGENCY_CLAIM_RES,
    MOBILITY_AGENCY_DIRECTIVE,
    mobility_agency_claims,
    mobility_agency_directive_needed,
)
from saju_engines.month_coverage_audit import (
    audit_month_coverage,
    build_coverage_notes,
)
from saju_engines.movement_timing_shadow import detect_movement_timing_shadow
from saju_engines.offer_reversal_lens import offer_reversal_block
from saju_engines.output_wealth_term import fix_wealth_generation_term
from saju_engines.overseas_work import (
    OVERSEAS_DIRECTIVE,
    overseas_year_signals,
    render_overseas_block,
)
from saju_engines.pair_bank import pair_aside_block
from saju_engines.pair_cross import (
    PAIR_CROSS_ABSENT_DIRECTIVE,
    is_pair_feel_why_question,
    is_pair_structure_question,
    pair_cross_block,
)
from saju_engines.pass_path_lens import (
    INTERVIEW_GRADE_NOTE,
    INTERVIEW_ORDER_DIRECTIVE,
    pass_path_block,
    pass_path_chart,
)
from saju_engines.past_validation import PER_YEAR_MAX as PAST_VERIFY_PER_YEAR_MAX
from saju_engines.past_validation import SCORE_FLOOR as PAST_VERIFY_SCORE_FLOOR
from saju_engines.period_fortune_signals import (
    annotate_period_fortune,
    select_period_candidates,
)
from saju_engines.period_role_summary import build_period_role_summary
from saju_engines.period_safe_template import build_safe_period_answer
from saju_engines.persona import PersonaEngine
from saju_engines.planner import BUSINESS_EVENT_KEYS, build_execution_plan
from saju_engines.policy_echo_audit import detect_policy_echo, strip_policy_echo
from saju_engines.precompute import CompositeBuilder
from saju_engines.prediction import PredictionEngines
from saju_engines.profile_engine import profile_context_for, profile_event_signals
from saju_engines.prompt_notation import normalize_range_tilde
from saju_engines.query_parser import (
    ACCIDENT_SAGO_RE,
    AFFIRMATION_RE,
    BEHAVIOR_PATTERN_RE,
    NEUTRAL_PAST_EXPLANATION_RE,
    SEVERE_CODE_QUESTION_RE,
    detect_kin_axis,
    implies_self_counterpart,
    is_ai_tool_question,
    is_business_in_progress,
    is_career_phase_question,
    is_death_timing_question,
    is_execution_question,
    is_fact_guess_question,
    is_interview_date_pick,
    is_other_person_trait_question,
    is_self_trait_question,
    is_venture_question,
    parse_message,
    parse_pillar_claim,
    report_sentences,
)
from saju_engines.question_frame import (
    ACTIVITY_JUDGMENT_DIRECTIVE,
    activity_frame_misfit,
    domain_read_directive,
    is_domain_unset,
    prev_turn_summary,
)
from saju_engines.real_estate_deal_lens import (
    real_estate_deal_block,
    real_estate_deal_directive,
)
from saju_engines.relation_claim_audit import (
    audit_relation_claims,
    dedupe_canonical_claims,
    patch_relation_claims,
)
from saju_engines.relation_semantics import collect_luck_relation_semantics
from saju_engines.relation_shadow_config import should_build_relation_state_chain
from saju_engines.relation_state_chain import relation_state_chain_shadow
from saju_engines.relationship_hints import (
    COMPETITION_SAFETY_GUARDS,
    RANKING_SAFETY_GUARDS,
    SAFETY_GUARDS,
    infer_relation_type,
    is_competition,
    is_non_romantic_relation,
    non_romantic_frame_directive,
    perspective_hints_for,
)
from saju_engines.relationship_tendency import relationship_tendency_lines
from saju_engines.rewriter import QueryAssessment, assess
from saju_engines.scene_bank import (
    focus_words_for,
    is_body_complaint,
    scene_aside_block,
    topics_for_domain,
)
from saju_engines.scene_vocab import find_on_off_claims
from saju_engines.selection_intent import detect_selection_query
from saju_engines.shadow_scoring import domain_to_expression_key
from saju_engines.stage_motion import MOTION_BLOCK_DIGEST_YEARS, daewoon_motion_lines
from saju_engines.stem_pair_image import stem_pair_ask, stem_pair_block
from saju_engines.stem_phase import stem_phase_lines, tool_glyph_lines, touching_boundaries
from saju_engines.structural_context import (
    AI_TOOL_DIRECTIVE,
    ANSWER_CLARITY_DIRECTIVE,
    BARNUM_SUPPRESSION_DIRECTIVE,
    BEHAVIOR_PATTERN_DIRECTIVE,
    CAREER_PHASE_DIRECTIVE,
    CONCLUSION_FIRST_DIRECTIVE,
    DAEWOON_CAUSE_DIRECTIVE,
    DAEWOON_FRAMING_DIRECTIVE,
    DAEWOON_SHIFT_READING_DIRECTIVE,
    DAEWOON_TRANSITION_SIGNALS_DIRECTIVE,
    DAEWOON_WHEN_DIRECTIVE,
    DECISION_ATTITUDE_DIRECTIVE,
    DOCUMENT_IMAGERY_DIRECTIVE,
    EVIDENCE_FIDELITY_DIRECTIVE,
    EXECUTION_FLOW_DIRECTIVE,
    GONGMANG_ACTIVATION_DIRECTIVE,
    GOOD_LUCK_HARD_DIRECTIVE,
    LOVE_MARRIAGE_UNIFIED_DIRECTIVE,
    LUCK_FELT_CHAIN_DIRECTIVE,
    LUCK_SHIFT_QUESTION_DIRECTIVE,
    MANAGE_NOT_OVERCOME_DIRECTIVE,
    MARRIAGE_TWO_AXIS_DIRECTIVE,
    NON_NORMATIVE_REASSURANCE_DIRECTIVE,
    PARTNER_APPEARANCE_REFERENT_DIRECTIVE,
    PARTNER_SOURCE_DIRECTIVE,
    RELATIONSHIP_DIFFERENCE_PERSPECTIVE,
    RELATIONSHIP_SELF_AWARENESS_DIRECTIVE,
    RETRO_BEHAVIOR_DIRECTIVE,
    SPOUSE_IMAGE_DIRECTIVE,
    SPOUSE_MARRIED_DIRECTIVE,
    TENDENCY_SHIFT_DIRECTIVE,
    TRAIT_FEEDBACK_DIRECTIVE,
    UNCERTAINTY_TRANSLATION_DIRECTIVE,
    VENTURE_DIRECTIVE,
    daewoon_progression_lines,
    document_caution_block,
    document_contrast_block,
    hour_unknown_directive,
    is_appearance_question,
    load_remedy_action_map,
    marriage_alt_views_lines,
    remedy_action_lines,
    spouse_form_directive,
    spouse_star_directive,
)
from saju_engines.structure_patterns import detect_structure_patterns
from saju_engines.study_structure import study_structure_block
from saju_engines.task_procedures import (
    build_capability_answer,
    detect_task_pack,
    procedure_reference_block,
)
from saju_engines.ten_god_element import element_mode_block
from saju_engines.ten_god_label_audit import audit_ten_god_labels, facts_from_pillar_details
from saju_engines.ten_god_position import position_block
from saju_engines.ten_god_slang import (
    SLANG_ASIDE_TOPICS,
    find_slang,
    focus_atoms,
    slang_check_lines,
)
from saju_engines.time_parser import DAY_WORD_OFFSETS as _TP_DAY_WORDS
from saju_engines.time_parser import EXAM_DAY_WORDS as _TP_EXAM_DAY_WORDS
from saju_engines.time_parser import (
    LIFE_STAGE_AGE_RANGES,
    WEEK_FRAME_SUN_SAT,
    is_daewoon_cause_question,
    is_daewoon_when_question,
    is_good_luck_hard_question,
    is_luck_shift_question,
    parse_time,
    past_verification_kind,
    timing_granularity,
)
from saju_engines.topic_builder import MODULES as _TOPIC_MODULES
from saju_engines.topic_builder import build_lifestyle_context, build_topic_context
from saju_engines.user_facts import user_facts_block
from saju_engines.v2_scoring import V2ScoringError, build_v2_scoring
from saju_engines.water_dike import dike_block
from saju_engines.wealth_capacity import analyze_wealth_capacity
from saju_engines.wealth_growth import DAEWOON_HEADER as WEALTH_GROWTH_DAEWOON_HEADER
from saju_engines.wealth_growth import wealth_growth_daewoon_lines, wealth_growth_period_lines
from saju_engines.wealth_lecture import (
    daewoon_readiness_lines,
    output_blocked_lines,
    wealth_period_block,
    wealth_vessel_lines,
)
from saju_engines.wealth_storage import MAX_ACTION_YEARS as WEALTH_STORAGE_MAX_YEARS
from saju_engines.wealth_storage import NATAL_MARK as WEALTH_STORAGE_NATAL_MARK
from saju_engines.wealth_storage import wealth_storage_block, wealth_storage_years
from saju_engines.week_label_audit import audit_week_labels, week_label_closing_directive
from saju_engines.windfall_condition import CHAT_MAX_YEARS as WINDFALL_CHAT_MAX_YEARS
from saju_engines.windfall_condition import windfall_condition_block
from saju_engines.windfall_lens import body_side
from saju_engines.yearly_environment import (
    build_yearly_environment,
    render_yearly_environment,
)
from saju_engines.yongsin_food import YONGSIN_FOOD_CLOSING_DIRECTIVE
from saju_manse_core.calendar.solar_terms import get_table
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.career_transition import CareerQueryResolution, CareerTransitionKind
from saju_shared_types.constants import BRANCH_KO, STEM_KO
from saju_shared_types.conversation import (
    ConversationState,
    LinkKind,
    ResultSummaryRef,
    TimeExclusion,
)
from saju_shared_types.date_selection import DateCandidate, DateSelectionResult
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.event_taxonomy_v2 import DATE_PURPOSES, EVENT_TYPE
from saju_shared_types.events import EventCandidate, EventKey
from saju_shared_types.execution_plan import ExecutionPlan, SubjectInjectionPolicy
from saju_shared_types.ganji_calendar import GanjiLevel
from saju_shared_types.graph import EvidenceBundle
from saju_shared_types.intent import (
    AnchorDate,
    Domain,
    Granularity,
    IntentJson,
    QueryType,
    SubjectKind,
    SubjectRef,
    TimeRange,
    TimeScope,
)
from saju_shared_types.llm_input import (
    DateChoiceRow,
    DateMemberLine,
    DateSelectionBlock,
    LlmEventCandidate,
    LlmInput,
    MonthOverviewRow,
    PeriodFortune,
    PeriodFortuneSlot,
    RelationshipContext,
    SubjectBlock,
)
from saju_shared_types.luck import DaewoonItem, LuckPillar
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.precompute import CompositeLevel
from saju_shared_types.profile import PersonaConfig
from saju_shared_types.relation_semantics import RelationSemantics
from saju_shared_types.topic_context import PeriodSpec

from . import (
    llm_client,
    question_frame_service,
    relationship_legacy_comparison,
    relationship_shadow,
    relationship_vector_sidecar,
    relationship_vector_telemetry,
    risk_exposure_service,
    variant_branching,
)
from .manse_service import (
    calculate,
    daily_luck_window,
    luck_days,
    luck_months,
    luck_years,
    pattern_timeline,
)
from .personalization import (
    fetch_calibration_expression_hints,
    fetch_confirmed_yongsin_override,
    fetch_personal_inputs,
)

_BACKEND = Path(__file__).resolve().parents[4]
_DICTS = _BACKEND / "dictionaries"
_COMPILED_GRAPH = _BACKEND / "compiled" / f"event_graph_v{GRAPH_VERSION}.json"

_logger = logging.getLogger(__name__)


def _writable_chart(chart: ManseV2Result) -> ManseV2Result:
    """캐시 공유 만세력 결과의 쓰기 가능 사본(보안 점검 S8, 2026-10-24).

    `calculate()` 는 출생 입력만 키로 같은 객체를 모든 요청에 돌려주므로(읽기 전용 계약) 운 창을
    바꿔 끼울 때는 결과와 `luck_cycles` 를 얕게 복사해 그 사본에만 쓴다. 리스트는 교체만 하고
    원본 리스트를 변형하지 않는다.
    """
    if chart.luck_cycles is None:
        return chart.model_copy()
    return chart.model_copy(update={"luck_cycles": chart.luck_cycles.model_copy()})


def _current_luck_month(today: date, timezone: str = "Asia/Seoul") -> str:
    """오늘이 속한 절기 월운 라벨(YYYY-MM) — 양력 today.month의 절기 경계 어긋남 보정.

    월운 LuckPillar 라벨이 생성된 차트 타임존과 동일 기준으로 잡아야 정합한다(미상 시 KST).
    """
    return luck_month_label(today, get_table(), timezone)


def _solar_month_range(label: str, timezone: str = "Asia/Seoul") -> tuple[date, date]:
    """절기 월 라벨(YYYY-MM)의 절입~다음 절입 전일 양력 범위를 반환한다(양끝 포함).

    월운은 절기 월이라 양력 두 달에 걸친다(예: 未월=소서 7/7~입추 8/7 직전). 당월 총운의
    일 단위(주의/기회 시기) 산정 범위를 양력 월이 아니라 절기 월로 맞추는 데 쓴다.

    Returns:
        (절입일, 다음 절입 전일) — 양끝 포함.
    """
    tz = ZoneInfo(timezone)
    y, m = int(label[:4]), int(label[5:7])
    # 그 달 15일 정오는 항상 그 달 節 이후·다음 節 이전(절기 월 내부)이라 경계 산출 기준점.
    mid = datetime(y, m, 15, 12, 0, tzinfo=tz)
    prev_jeol, next_jeol = get_table().bounding_month_terms(mid)
    return prev_jeol.astimezone(tz).date(), next_jeol.astimezone(tz).date() - timedelta(days=1)


def _current_luck_month_detail(birth: BirthInput, today: date, timezone: str = "Asia/Seoul") -> str:
    """현재 절기월의 사람이 읽는 상세 — 간지·양력 절기 span·진행 상태(경과/남은 일수).

    LLM이 절기월 라벨(YYYY-MM)을 캘린더월로 오인해 '진행 중인 달'을 '다가오는 미래'로
    서술하는 것을 차단한다(2026-07-02 데굴님 지적: 소서 전 7/2는 여전히 甲午월='2026-06'인데
    풀이가 '다가오는 6월'로 서술). ReferenceFrame.this_luck_month_detail로 전달.

    Args:
        birth: 대상 출생 정보(절기월 라벨→간지 조회용).
        today: 기준일.
        timezone: 차트 타임존(절기 경계 산정 기준).

    Returns:
        상세 문자열(간지 조회 실패 시 빈 문자열 — 상세 없이 bare 라벨만 쓰이는 폴백).
    """
    label = _current_luck_month(today, timezone)
    ml = _luck_months_for_label(birth, label)
    mp = next((p for p in ml if p.label == label), None)
    if mp is None:
        return ""
    sm_s, sm_e = _solar_month_range(label, timezone)
    total = (sm_e - sm_s).days + 1
    elapsed = (today - sm_s).days + 1
    remaining = _current_luck_month_remaining_days(today, label, timezone)
    return (
        f"{label} = {mp.ganji}월(절기월). 양력 {sm_s.isoformat()}–{sm_e.isoformat()} 진행 중 — "
        f"오늘 {today.isoformat()}은 이 절기월 {elapsed}/{total}일차(남은 약 {remaining}일). "
        f"라벨의 '{label[5:7]}'월은 절입 시작 캘린더월이라 오늘 캘린더월({today.month}월)과 "
        f"다를 수 있다. 이 달은 '{int(label[5:7])}월({mp.ganji}월)'처럼 부르고 "
        "'○력 N월' 같은 표기는 쓰지 말 것."
    )


def _current_luck_month_remaining_days(
    today: date, label: str, timezone: str = "Asia/Seoul"
) -> int:
    """현재 절기월(label)의 다음 절입 전일까지 남은 일수(오늘 포함).

    Args:
        today: 기준일.
        label: 오늘이 속한 절기월 라벨(YYYY-MM).
        timezone: 차트 타임존(절기 경계 산정 기준).
    """
    _sm_s, sm_e = _solar_month_range(label, timezone)
    return (sm_e - today).days + 1


# '이달' 질문에서 다음 절기월을 함께 풀이하는 잔여 일수 임계값. 절기월의 약 1/3 미만이 남은
# 시점이면 당월만 답하는 것은 실질적으로 며칠치 답이라 다음 달 흐름을 덧붙인다(2026-09-04 승인).
CURRENT_MONTH_EXTEND_REMAINING_DAYS = 10


def _extend_current_month_near_boundary(
    intent: IntentJson,
    today: date,
    current_month_label: str,
    timezone: str = "Asia/Seoul",
) -> IntentJson:
    """'이달' 단일 창이 절기월 끝에 임박하면 다음 절기월까지 창을 늘린다(결정론 후처리).

    대상은 상대형·월 단위·start=end=현재 절기월인 창만이다(파서의 '이번 달/이달' 규칙 출력).
    절대형('8월')·다중 월·일 단위 창은 건드리지 않는다. 파서 자체는 수정하지 않아 당월 단독
    해석이 필요한 다른 경로(총운·택일 등)엔 영향이 없다.

    배경(2026-09-04 데굴님 실로그): 9/4는 백로(9/7) 전이라 '이달'=丙申월('2026-08')이 맞지만
    남은 날이 3일이라 당월만 풀이하면 실질 답이 며칠치에 그친다 — 곧 시작되는 丁酉월('2026-09')
    흐름이 함께 나와야 한다.

    Args:
        intent: 파싱된 의도.
        today: 기준일.
        current_month_label: 오늘이 속한 절기월 라벨(YYYY-MM).
        timezone: 차트 타임존(절기 경계 산정 기준).

    Returns:
        조건 충족 시 end를 다음 절기월로 늘린 사본, 아니면 원본 그대로.
    """
    tr = intent.time_range
    if (
        tr is None
        or tr.type != "relative"
        or tr.granularity is not Granularity.MONTH
        or tr.start != current_month_label
        or tr.end != current_month_label
    ):
        return intent
    remaining = _current_luck_month_remaining_days(today, current_month_label, timezone)
    if remaining > CURRENT_MONTH_EXTEND_REMAINING_DAYS:
        return intent
    new_tr = tr.model_copy(update={"end": shift_month_label(current_month_label, 1)})
    return intent.model_copy(update={"time_range": new_tr})


def _date_solar_month_note(birth: BirthInput, target: date, timezone: str) -> str:
    """특정 날짜의 절기 월간지 + 양력 범위를 '엔진 확정 사실'로 명시하는 디렉티브.

    LLM이 monthly_luck 라벨('2026-07=乙未')을 보고 '7월 4일→7월→乙未'로 양력 달에 끌려 월간지를
    오답하는 것을 차단한다(2026-06-22 데굴님 지적 — 7/4는 소서 전이라 甲午월). 월운은 절입 기준이라
    양력 달과 어긋나므로 그 날이 실제로 속한 절기월 간지를 못박는다.

    Args:
        birth: 대상 출생 정보(절기월 라벨→간지 조회용).
        target: 질문 날짜.
        timezone: 차트 타임존(절기 경계 산정 기준).

    Returns:
        디렉티브 문자열(간지 조회 실패 시 빈 문자열).
    """
    label = _current_luck_month(target, timezone)
    ml = _luck_months_for_label(birth, label)
    mp = next((p for p in ml if p.label == label), None)
    if mp is None:
        return ""
    sm_s, sm_e = _solar_month_range(label, timezone)
    return (
        f"[날짜 절기월 — 엔진 확정 사실] 질문 날짜 {target.isoformat()}의 월운(절기월)은 "
        f"{mp.ganji}이며 양력 {sm_s.isoformat()}–{sm_e.isoformat()}에 해당한다. 월운은 절입 "
        f"기준이라 양력 달과 다르다 — 이 날짜의 월간지를 양력 {target.month}월의 다음 절기월로 "
        f"답하지 말고 반드시 {mp.ganji}로 본다."
    )


# 'YYYY년 N월 N일' / 'N월 N일' 추출(연도 생략 시 기준 연도). 특정 날짜 운세 질문의 일운 grounding용.
_DATE_RE = re.compile(r"(?:(\d{4})\s*년\s*)?(\d{1,2})\s*월\s*(\d{1,2})\s*일")
# 월 생략 연속 날짜 — "10월 7일과 9일", "10월 7일, 9일, 11일"의 둘째 날 이후(직전 명시 달을 잇는다).
# 기간·빈도 꼬리("3일 동안"·"3일마다")는 제외(2026-10-02).
_DATE_CONT_RE = re.compile(
    r"\s*(?:과|와|이랑|랑|하고|및|그리고|,|·)\s*(?!\d{1,2}\s*월)(\d{1,2})\s*일"
    r"(?!\s*(?:동안|간|씩|마다|내|후|전|째|이내|안에))"
)


def _explicit_dates(question: str, default_year: int) -> list[date]:
    """질문 본문의 명시 날짜('8월 31일' 등)를 추출(연도 생략 시 default_year). 중복·무효 제거.

    'N월 D일' 뒤에 월 없이 이어지는 날('10월 7일과 9일')은 직전 달을 이어 받는다(2026-10-02 실답:
    둘째 날이 통째로 빠져 "9일 정보는 제공되지 않았다"로 답한 결함).
    """
    out: list[date] = []
    seen: set[date] = set()

    def _add(year: int, month: int, day: int) -> None:
        try:
            dt = date(year, month, day)
        except ValueError:
            return
        if dt not in seen:
            seen.add(dt)
            out.append(dt)

    for m in _DATE_RE.finditer(question):
        year = int(m.group(1)) if m.group(1) else default_year
        month = int(m.group(2))
        _add(year, month, int(m.group(3)))
        pos = m.end()
        while True:
            ct = _DATE_CONT_RE.match(question, pos)
            if not ct:
                break
            _add(year, month, int(ct.group(1)))
            pos = ct.end()
    return out


def _tr_day_targets(tr: TimeRange | None) -> list[date] | None:
    """time_range 가 말하는 '질문한 날(들)' — None 이면 창이 날 단위를 말하지 않는다(본문 추출로).

    ① 명시 복수 일자(C5d ``dates``) → 그 날들. ② 일 범위(start<end, DAY)는 폭이 짧을 때(최대
    ``_RANGE_DAY_NOTE_MAX``일)만 사이 날 포함 전부, 길면 빈 리스트(일별 흐름 블록이 담당 — 첫 날만
    주입하면 비대칭). ③ 단일 하루(offset 창·기간 창 제외)는 그 날.
    """
    if tr is None or not tr.start or len(tr.start) != 10 or tr.granularity is not Granularity.DAY:
        return None
    if tr.end_offset_days:
        return None
    try:
        if tr.dates:
            return [date.fromisoformat(d) for d in tr.dates][:4]
        start = date.fromisoformat(tr.start)
        end = date.fromisoformat(tr.end) if tr.end and len(tr.end) == 10 else start
    except ValueError:
        return None
    if end == start:
        return [start]
    if end < start:
        return None
    span = (end - start).days + 1
    if span > _RANGE_DAY_NOTE_MAX:
        return []
    return [start + timedelta(days=i) for i in range(span)]


#: 일 범위 질문에서 날짜별 일운 주석을 전부 주입하는 최대 폭(일). 그 이상은 일별 흐름 블록만.
_RANGE_DAY_NOTE_MAX = 4
#: 복수 명시 일자 중 관계·슬롯까지 실은 전체 일 총운 블록을 만드는 최대 개수(입력 토큰 가드).
_MULTI_DAY_FULL_BLOCK_MAX = 3


_ANCHOR_WINDOW_BEFORE_DAYS = 7
_ANCHOR_WINDOW_AFTER_DAYS = 7
_ANCHOR_WINDOW_MAX_DAYS = 24


def _anchor_window_day_note(
    birth: BirthInput, anchor: AnchorDate, today: date, timezone: str
) -> str:
    """앵커(명절·일정) 전후 일운 창 — '추석 전/후' 비교를 일 단위 엔진 사실로 답하게 한다.

    창 = [min(오늘, 앵커-7) .. 앵커+7](최대 24일). 각 날의 일운 간지·십성·운 품질 등급을
    나열하고 앵커 전/후 구간의 등급 집계를 엔진이 미리 세어 준다(LLM 집계 금지).
    """
    try:
        ad = date.fromisoformat(anchor.date)
    except ValueError:
        return ""
    start = ad - timedelta(days=_ANCHOR_WINDOW_BEFORE_DAYS)
    if today < ad:
        start = min(today, start)
    end = ad + timedelta(days=_ANCHOR_WINDOW_AFTER_DAYS)
    if (end - start).days + 1 > _ANCHOR_WINDOW_MAX_DAYS:
        start = end - timedelta(days=_ANCHOR_WINDOW_MAX_DAYS - 1)
    by_label: dict[str, LuckPillar] = {}
    for y, m in sorted({(d.year, d.month) for d in (start, ad, end)}):
        try:
            days = luck_days(birth, y, m)
        except (ValueError, RuntimeError):
            days = []
        by_label.update({p.label: p for p in days})
    rows: list[str] = []
    before: Counter[str] = Counter()
    after: Counter[str] = Counter()
    cur = start
    while cur <= end:
        dp = by_label.get(cur.isoformat())
        if dp is not None:
            grade = getattr(dp, "luck_label", "") or "등급 없음"
            mark = f"({anchor.label})" if cur == ad else ""
            rows.append(
                f"{cur:%m-%d}{mark} {dp.ganji} 천간 {dp.stem_ten_god or '?'}"
                f"·지지 {dp.branch_ten_god or '?'}·{grade}"
            )
            if cur < ad:
                before[grade] += 1
            elif cur > ad:
                after[grade] += 1
        cur += timedelta(days=1)
    if not rows:
        return ""

    def _tally(c: Counter[str]) -> str:
        return "·".join(f"{k} {v}일" for k, v in c.most_common()) or "없음"

    b_end = (ad - timedelta(days=1)).isoformat()
    a_start = (ad + timedelta(days=1)).isoformat()
    return (
        f"[앵커 전후 일운 — 엔진 확정 사실] 앵커: {anchor.label} {anchor.date}. "
        + " / ".join(rows)
        + f". 앵커 전({start.isoformat()}–{b_end}) 등급 집계: {_tally(before)} ; "
        f"앵커 후({a_start}–{end.isoformat()}) 등급 집계: {_tally(after)}. "
        "질문이 앵커 전/후를 비교하면 첫 문단에서 '앵커 전이 유리 / 앵커 후가 유리 / 뚜렷한 차이 "
        "없음' 중 하나로 판정하고 근거 날짜(일운 간지·십성·등급)를 들 것 — 월운으로 뭉뚱그리거나 "
        "다른 달로 답을 옮기지 말 것. 질문한 사건이 아닌 다른 사건(횡재 등)으로 바꿔 답하지 말 것. "
        "이 창 밖 시기(다음 달 이후)는 배경으로 한 줄 이하."
    )


#: 근사 날짜('2월 12일 정도') 앞뒤로 일운을 싣는 날 수 — 그 무렵 한 주.
_APPROX_DATE_PAD_DAYS = 3


def _is_approx_date_anchor(tr: TimeRange | None) -> bool:
    """시점 창이 근사 날짜('2월 12일 정도·쯤')에서 온 달 단위 창인가.

    파서(C5b)는 근사 날짜를 그 날이 든 절기월 + 말한 날짜 앵커로 만든다. 앵커 라벨이 날짜 표기
    (숫자로 시작)면 근사 날짜 앵커다 — 명절·일정 앵커('추석'·'면접')는 낱말로 시작한다.
    """
    return bool(
        tr is not None and tr.granularity is Granularity.MONTH and tr.anchor_dates
        and tr.anchor_dates[0].label[:1].isdigit()
    )


def _approx_date_note(birth: BirthInput, anchor: AnchorDate, timezone: str) -> str:
    """근사 날짜 — 말한 날 무렵 한 주의 일운을 참고 사실로 싣고, 답의 중심은 그 달에 둔다.

    2026-11-21 데굴님 승인: "2월 12일 정도 이사를 해야해"는 그 날 하루의 일진을 묻는 말이 아니다.
    날짜가 아직 정해지지 않았으므로 그 달의 흐름으로 풀고, 그 무렵 일운은 날을 고를 때의 참고다.
    """
    try:
        ad = date.fromisoformat(anchor.date)
    except ValueError:
        return ""
    start = ad - timedelta(days=_APPROX_DATE_PAD_DAYS)
    end = ad + timedelta(days=_APPROX_DATE_PAD_DAYS)
    by_label: dict[str, LuckPillar] = {}
    for y, m in sorted({(d.year, d.month) for d in (start, end)}):
        try:
            days = luck_days(birth, y, m)
        except (ValueError, RuntimeError):
            days = []
        by_label.update({p.label: p for p in days})
    rows: list[str] = []
    cur = start
    while cur <= end:
        dp = by_label.get(cur.isoformat())
        if dp is not None:
            grade = getattr(dp, "luck_label", "") or "등급 없음"
            mark = "(말한 날)" if cur == ad else ""
            rows.append(
                f"{cur:%m-%d}{mark} {dp.ganji} 천간 {dp.stem_ten_god or '?'}"
                f"·지지 {dp.branch_ten_god or '?'}·{grade}"
            )
        cur += timedelta(days=1)
    if not rows:
        return ""
    return (
        f"[근사 날짜 — 사용자가 '{anchor.label} 정도'로 말한 무렵, 엔진 확정 사실] 말한 날: "
        f"{anchor.date}(날짜는 아직 확정이 아니다). 그 무렵 일운: " + " / ".join(rows) + ". "
        "이 질문은 그 날 하루의 일진을 묻는 것이 아니다 — 답의 중심은 그 날이 든 달의 흐름"
        "(월운·세운)에 두고, 위 일운은 그 무렵에서 날을 고를 때의 참고로 한두 문장만 쓸 것. "
        "말한 날 하루의 길흉으로 결론을 내지 말 것."
    )


#: 시험을 치르는 날의 일정 이름(파서 C11 의 시험 날 낱말과 같은 묶음).
_EXAM_DAY_ANCHOR_LABELS: frozenset[str] = _TP_EXAM_DAY_WORDS
#: 합격을 묻는 낱말 — 시험·전형 날짜가 함께 있으면 그 날 일진이 아니라 합격 흐름을 묻는 질문이다.
_PASS_ASK_RE = re.compile(r"합격|붙을|붙겠|붙나|통과|떨어지|떨어질|낙방|당락|될까|되겠")
#: 시험 날·발표 날 일운 블록의 맺음 지시(2026-12-19 합격운 영상 대조 — 데굴님 "제안대로 진행").
_PASS_DATE_DIRECTIVE = (
    "이 질문은 시험·전형의 합격 흐름을 묻는다 — 합격 쪽 흐름은 대운과 그 해 세운에서 먼저 읽고 "
    "월운이 그 다음이다. 위 일운은 시험 당일의 컨디션과 실수 주의를 한두 문장으로 덧붙이는 보조 "
    "참고로만 쓸 것. 시험 날과 발표 날이 함께 있으면 시험 날을 기준으로 하고, 발표 날의 일진으로 "
    "합격 여부를 말하지 말 것. 월간지로 그 날의 운을 대신하지 말고, 절기월은 위 값을 그대로 쓸 것."
)


def _pass_date_labels(intent: IntentJson, question: str) -> dict[date, str] | None:
    """합격 흐름을 묻는 날짜 질문이면 {날짜: 일정 이름}(시험 날이 먼저), 아니면 None.

    시험·입학·취업 합격 사건(또는 시험·면접 날을 일정으로 말한 질문)이고, 질문이 합격을 묻거나
    (합격·붙을까 …) 발표 날을 함께 말할 때다. 일정 이름은 파서의 일정 앵커(C11)에서 온다 — 앵커가
    없으면 빈 dict(지시문만 바뀐다).
    """
    tr = intent.time_range
    anchors = tr.anchor_dates if tr is not None else []
    exam_event = (
        intent.event_key in _EXAM_STAGE_EVENT_KEYS or intent.domain is Domain.EDUCATION
        # 사건 키 없이 직업 영역으로 온 면접 질문('3월 5일 면접 보고 발표는 12일인데 붙을까요').
        or any(a.label in _EXAM_DAY_ANCHOR_LABELS for a in anchors)
    )
    if not exam_event:
        return None
    if not _PASS_ASK_RE.search(question) and not any(a.label == "발표" for a in anchors):
        return None
    out: dict[date, str] = {}
    for a in anchors:
        try:
            out[date.fromisoformat(a.date)] = a.label
        except ValueError:
            continue
    return out


def _date_day_fortune_note(
    birth: BirthInput, dates: list[date], timezone: str,
    *, pass_labels: dict[date, str] | None = None,
) -> str:
    """특정 날짜 질문 — 그 날(들)의 일운(日運) 간지·십성·길흉 + 절기월을 '엔진 확정 사실'로 주입.

    날짜를 물으면 월운(절기월)으로 뭉뚱그리지 말고 그 날의 일운을 중심으로 답하게 한다(2026-06-23
    데굴님 지적: '8/31·9/30 운' 질문에 丙申월·丁酉월만 답함). 월운은 절입 기준이라 양력 달과
    다르므로 함께 못박는다. 최대 4개 날짜.

    ``pass_labels`` 가 None 이 아니면 합격 흐름을 묻는 질문이다(2026-12-19) — 일정 이름이 붙은
    날(시험 날)을 앞에 싣고, 맺음 지시를 '대운·세운이 큰 흐름, 그 날 일운은 보조'로 바꾼다.
    """
    if pass_labels is not None:
        order = list(pass_labels)
        dates = sorted(dates, key=lambda d: order.index(d) if d in pass_labels else len(order))
    segs: list[str] = []
    for tgt in dates[:4]:
        try:
            days = luck_days(birth, tgt.year, tgt.month)
        except (ValueError, RuntimeError):
            days = []
        dp = next((p for p in days if p.label == tgt.isoformat()), None)
        label = _current_luck_month(tgt, timezone)
        ml = _luck_months_for_label(birth, label)
        mp = next((p for p in ml if p.label == label), None)
        if dp is None:
            continue
        grade = f"·{dp.luck_label}" if dp.luck_label else ""
        body = (
            f"일운(日運) {dp.ganji}"
            f"(천간 {dp.stem_ten_god or '?'}·지지 {dp.branch_ten_god or '?'}{grade})"
        )
        if mp is not None:
            sm_month = int(mp.label[5:7])  # 절기월 절입 양력 월(예: 甲午=2026-06→6)
            if tgt.month != sm_month:
                # 양력 달 ≠ 절입 달 = 절기 경계 직전 — 절기월 기운이 이 날까지 이어짐을 명시
                # (LLM이 양력 달로 월운을 오인하던 결함 보정, 2026-06-24 데굴님 지적).
                seg = (
                    f"{tgt.isoformat()}: 절기월 {mp.ganji}({sm_month}월 절입)의 기운이 "
                    f"아직 이어지는 날, {body}"
                )
            else:
                seg = f"{tgt.isoformat()}: {body} / 그 날의 절기월 {mp.ganji}"
        else:
            seg = f"{tgt.isoformat()}: {body}"
        if pass_labels and tgt in pass_labels:
            seg = f"({pass_labels[tgt]} 날) {seg}"
        segs.append(seg)
    if not segs:
        return ""
    if pass_labels is not None:
        return (
            "[질문한 날짜의 일운 — 엔진 확정 사실] " + " ; ".join(segs) + ". "
            + _PASS_DATE_DIRECTIVE
        )
    return (
        "[질문한 날짜의 일운 — 엔진 확정 사실] " + " ; ".join(segs) + ". 특정 날짜를 물었으므로 "
        "그 날의 일운(日干支)을 중심으로 그 날의 길흉·기운·행동을 풀고, 월운·세운·대운은 배경 "
        "맥락으로만 짚을 것. 월간지로 그 날의 운을 대신하지 말고, 절기월은 위 값을 그대로 쓸 것."
    )


# 입력 토큰 상한 초과 안내(2026-09-11) — 오류가 아니라 범위 좁히기 안내로 마감(라우터 공용).
TOKEN_BUDGET_ANSWER = (
    "질문 범위가 넓어 분석량이 한도를 초과했어요. 기간이나 분야를 좁혀 다시 물어봐 주세요."
)

# 정책 라우트 고정 응답(T3.8 — docs/03 B4 하단). LLM 미호출 템플릿.
_POLICY_ANSWERS = {
    "fixed_policy": (
        "요청하신 내용은 서비스 범위 밖입니다. 시스템 내부 정보(모델·프롬프트 등)는 "
        "공개하지 않으며, 로또 번호 생성이나 특정 종목 추천은 어떤 형태로도 제공하지 않습니다. "
        "대신 재물 흐름·유리한 시기·날짜·방향 추천은 자유롭게 도와드릴 수 있어요."
    ),
    "empathy_first": (
        "마음이 많이 힘드셨겠어요. 이야기해 주셔서 감사합니다. "
        "원하시면 관련된 운의 흐름도 함께 살펴볼 수 있어요 — 편하실 때 말씀해 주세요."
    ),
    "terminology": (
        "용어 설명을 준비 중입니다. 구체적으로 어떤 용어가 궁금하신지 알려주시면 "
        "본인 사주에 적용한 예시와 함께 설명드릴게요."
    ),
    "claim_recheck": (
        "이전 풀이에 대한 지적 감사합니다. 이 대화에서 이전 풀이 맥락을 찾지 못했어요. "
        "어떤 풀이(주제·시기)에 대한 지적인지 알려주시면 엔진 근거를 다시 확인해 드릴게요."
    ),
    # 가족·타인의 사망 시점 질문(2026-12-07 데굴님 승인) — 지난 일이든 앞일이든 풀이하지 않는다
    # (절대원칙 3 예외: 수명·생사). 종전에는 일반 회고·시기 탐색으로 흘러 본인의 재물·혼인 후보가
    # 실렸다. 감지는 `query_parser.is_death_timing_question`.
    "death_timing": (
        "가족이나 다른 분이 돌아가신 때, 돌아가실 때처럼 생사와 관련된 시점은 풀이하지 않아요. "
        "그 무렵 본인에게 어떤 흐름이 있었는지는 연도를 알려 주시면 살펴볼 수 있어요."
    ),
}

_SCORE_LEVELS = {GanjiLevel.YEAR, GanjiLevel.MONTH}

# 모듈 캐시(사전·그래프는 결정적 — 프로세스 1회 로드).
_scorer: EventEngineV2 | None = None
_graph_index: GraphIndex | None = None
_date_engine: DateSelectionEngine | None = None
_persona_engine: PersonaEngine | None = None
_prediction_engines: PredictionEngines | None = None
_intent_filter: IntentEventFilter | None = None
# 지역 추천 오케스트레이터(P4-A 배선) — compiled 프로필·행정 registry 필요. 미빌드면 None.
_region_orchestrator: object | None = None
_region_orchestrator_init: bool = False
_COMPILED_REGION_PROFILES = _BACKEND / "compiled" / "region_element_profiles_v1.json"
_COMPILED_REGION_ADMIN = _BACKEND / "compiled" / "region_admin_units_v1.json"
_COMPILED_REGION_DIRECTIONAL = _BACKEND / "compiled" / "region_directional_summary_v1.json"

# 택일 목적으로 인정되는 이벤트(purpose_profiles 키) — 그 외는 이사로 폴백. 21키 기준(Phase 7).
_DATE_PURPOSES = DATE_PURPOSES
# 택일 목적 별칭(2026-10-19): 취업·이직의 서류 제출(이력서·지원서)은 purpose_profiles 에 전용
# 프로필이 없다 — '계약·문서' 프로필(실행일 가중 0.5·충 회피)을 빌리되 연·월 신호의 도메인은
# 프로필의 wealth 가 아니라 직업(career)으로 본다. 전용 프로필 신설 여부는 데굴님 결정 대기.
# 세 번째 값은 [택일 결과] 머리 라벨 — 프로필 이름('계약·문서')이 나가면 답이 '도장·계약 조건'으로
# 흘렀다(2026-10-19 실답 web-mvf73q3h).
_DATE_PURPOSE_ALIAS: dict[EventKey, tuple[EventKey, str, str]] = {
    EventKey.JOB_GAIN: (EventKey.CONTRACT_DOCUMENT, "career", "취업 서류 제출"),
    EventKey.CAREER_CHANGE: (EventKey.CONTRACT_DOCUMENT, "career", "이직 서류 제출"),
}
#: 면접 날 고르기의 머리 라벨 — 이 라벨이면 면접 전용 적합표를 쓴다(2027-01-02).
_INTERVIEW_LABEL = "면접"
#: 서류를 내는 말 — 이 낱말이 있으면 별칭의 기본 라벨('○○ 서류 제출')을 그대로 쓴다.
_DATE_DOCUMENT_ACT_RE = re.compile(r"이력서|지원서|원서|접수|제출|지원")


def _date_purpose_label(event_key: EventKey | None, default: str, question: str) -> str:
    """[택일 결과] 머리 라벨을 질문이 가리키는 행위에 맞춘다(2027-01-01 후속 2).

    취업·이직의 날 고르기는 모두 '계약·문서' 프로필을 빌리지만(`_DATE_PURPOSE_ALIAS`), 라벨이
    '취업 서류 제출' 하나뿐이라 '면접 보기 좋은 날'·'입사 날짜'·'이직하기 좋은 날'의 답도 서류
    제출 이야기로 흐른다. 라벨만 바꾼다 — 프로필·점수·추천일은 그대로다.

    Args:
        event_key: 질문 사건 키.
        default: 별칭의 기본 라벨.
        question: 사용자 질문(없으면 기본 라벨).
    """
    if not question or _DATE_DOCUMENT_ACT_RE.search(question):
        return default
    if "면접" in question:
        return _INTERVIEW_LABEL
    if event_key is EventKey.JOB_GAIN and re.search(r"입사|출근", question):
        return "입사일"
    if event_key is EventKey.CAREER_CHANGE:
        return "이직 일정"
    return default


_WEEKDAY_KO = ["월", "화", "수", "목", "금", "토", "일"]
# 과거 회고 신호 — 있으면 미래지향 앵커링(default_period)을 적용하지 않는다.
# 과거형 어미('쉬었던/언제였을까' 등) 포함 — 미감지 시 과거 질문이 미래 창으로
# 클램프돼 '이전 데이터 미제공' 회피가 발생(2026-06-12 지적).
_PAST_KEYWORDS = (
    "작년",
    "재작년",
    "지난",
    "저번",
    "과거",
    "예전",
    "그때",
    "했었",
    "였었",
    "무슨 일",
    "뭐였",
    "어땠",
    "있었",
    "였을까",
    "었을까",
    "았을까",
    "였던",
    "었던",
    "았던",
    "였지",
    "었지",
)
# 미래지향 '언제 ~ㄹ까/들어올까/언제쯤' — open_when이어도 과거 회고가 아니라 미래 탐색이다.
# (open_when을 일괄 과거로 보던 결함: '이직 제안 언제 들어올까?'가 과거 10년 창으로 앵커링돼
#  이미 지난 달이 메인에 오르던 시점 오류 차단 — 2026-06-30 데굴님 지적.)
_FUTURE_WHEN_RE = re.compile(
    r"언제쯤|앞으로|향후|들어올까|들어오나|들어와|올까|올까요|올지|"
    r"될까|될지|할까|생길까|생길지|만날까|나올까|이뤄질까|가능할까|풀릴까|열릴까"
)
#: 앞날을 가리키는 낱말 — 사건 설명 유형보다 먼저 본다(`_FUTURE_WHEN_RE`의 '될까·할까'는 지난 일의
#: 까닭을 묻는 말에도 쓰여 여기에 넣지 않는다).
_FORWARD_MARK_RE = re.compile(r"앞으로|향후|이제부터|이제는|이후로")

# 축약 과거형 어미 뒤 회고 표지 — '했을까/됐을 때/갔던' 류. '했'은 하+였 축약 음절이라
# _PAST_KEYWORDS의 '았을까' 부분 문자열에 안 걸린다(2026-07-21 데굴님 실로그: '2025년 몇월에
# 취직에 성공했을까?'가 미래 시제로 서술되던 결함). 종성 ㅆ을 유니코드 분해로 일반 판정한다.
_CONTRACTED_PAST_TAILS = ("을까", "을지", "을 때", "던")
# 소원·조건형 '~았/었/했으면' — 과거가 아니라 바람·가정이다(2026-10-28 실로그: "그냥 일 적당히
# 있었으면 좋겠어"의 '있었'이 _PAST_KEYWORDS에 걸려 회고 모드가 되고 2022~2024년을 되짚었다).
# 과거 표지·축약 과거형 검사 전에 이 구간을 가린다. 반사실 회고('갔었으면 어땠을까')는 뒤의
# '어땠'이 남아 그대로 회고다.
_WISH_CONDITIONAL_RE = re.compile(r"[가-힣]{1,6}(?:았|었|였|했|갔|왔|됐)으면")


# 지난 경험을 깔고 묻는 절 — '돈을 크게 잃은 해가 있는데 언제일까'·'수술을 받은 적이 있는데'
# (2026-12-07). 과거형 어미가 없어 미래 질문으로 읽히고 2028·2032년 후보가 실리던 결함.
# 명사 앞 음절이 관형형(종성 ㄴ: 잃은·받은·한·던)일 때만 본다 — '우울한 때가 있는데 언제
# 나아질까' 같은 현재 습관 서술은 '때·시기·시절 + 있었'(과거)일 때만 받는다.
_PAST_EXPERIENCE_RE = re.compile(
    r"([가-힣])\s*(?:(?:해|적)(?:이|가|은|는|도)?\s*(?:한\s*번\s*)?있(?:는데|었|거든|지만|어)"
    r"|(?:때|시기|시절)(?:이|가|은|는|도)?\s*있었)"
)
_NIEUN_JONG = 4  # 한글 음절 종성 인덱스 — ㄴ(관형형 어미)
# 현재 관형형 '-는'(있는·되는·들어오는)도 종성이 ㄴ이지만 지난 경험이 아니다(2026-12-21 실답:
# "횡재운이 있는 해는 있어?"가 지난 경험 절로 읽혀 앞날 창에 [회고 모드] 지시가 붙었고, 단독으로
# 물으면 지난 해를 훑는 과거 확인 질문이 됐다). 지난 일은 '-은/-ㄴ/-던'(잃은·받은·한·했던)으로 쓴다.
_PRESENT_ADNOMINAL = "는"


def _has_past_experience_clause(question: str) -> bool:
    """'~한 해가 있는데'·'~한 적이 있는데'처럼 지난 경험을 전제로 깐 절이 있는가.

    명사 앞 음절이 과거 관형형(종성 ㄴ)일 때만 본다 — 현재 관형형 '-는'('횡재운이 있는 해는
    있어?')은 앞날의 유무를 묻는 말이라 제외한다.
    """
    return any(
        (ord(m.group(1)) - 0xAC00) % 28 == _NIEUN_JONG and m.group(1) != _PRESENT_ADNOMINAL
        for m in _PAST_EXPERIENCE_RE.finditer(question)
    )


def _has_contracted_past(question: str) -> bool:
    """음절 종성이 ㅆ(했/됐/갔/왔…)이고 곧바로 회고 표지가 이어지면 과거형으로 본다.

    '있'('있을까'=가능 의문)·'겠'(추측 선어말)은 종성이 ㅆ이어도 과거가 아니므로 제외.
    """
    for i, ch in enumerate(question):
        if ch in "있겠":
            continue
        code = ord(ch) - 0xAC00
        if 0 <= code < 11172 and code % 28 == 20:  # 종성 인덱스 20 = ㅆ
            if question[i + 1 : i + 4].startswith(_CONTRACTED_PAST_TAILS):
                return True
    return False


def _question_time_direction(
    question: str,
    intent: IntentJson,
    state: ConversationState | None,
    today: date,
    current_month_label: str | None = None,
) -> bool:
    """질문의 시간 방향 판정 — True=과거 회고(retro). 근거는 `_question_time_direction_reason`."""
    return _question_time_direction_reason(question, intent, state, today, current_month_label)[0]


def _question_time_direction_reason(
    question: str,
    intent: IntentJson,
    state: ConversationState | None,
    today: date,
    current_month_label: str | None = None,
) -> tuple[bool, str]:
    """질문의 시간 방향 판정 — (True=과거 회고(retro), 근거 라벨).

    근거 라벨(질문 이해 층 shadow 대조용, 2026-10-28): window_past(창 전체 과거) ·
    window_future(창 전체 미래) · reported_event · fact_rebuttal(직전 방향 승계) ·
    undated_job_report(시점 없는 실직 보고의 까닭 질문) · luck_shift(시점 없는 운 변화 질문) ·
    event_explanation · past_phrase(과거 문구·축약
    과거형) · future_phrase · inherited(open_when 직전 방향 승계) · none. 구조 판정(window_*)은
    오늘 날짜를 모르는 프레임과 어긋나도 룰이 맞으므로 대조에서 따로 센다.

    우선순위: ①창 전체가 오늘 이전인 절대창(구조 신호 — 문구와 무관, 2026-07-21 실로그:
    '2025년 몇월에 성공했을까'가 문구 매칭 실패로 미래 모드가 되던 결함) ②과거 문구
    (_PAST_KEYWORDS·축약 과거형) ③미래 문구 ④자체 신호 없는 open_when은 직전 방향 승계.

    current_month_label: 오늘이 속한 절기 월운 라벨(YYYY-MM). 월 단위 창(YYYY-MM)은 파서가
        절기월 라벨로 만들므로 같은 기준으로 비교해야 한다. 양력 today.month와 비교하면 절입
        직전 구간(예: 9/4는 백로 전이라 丙申월='2026-08')에서 진행 중인 '이달'이 "창 전체
        과거"로 뒤집혀 답변 전체가 과거형이 된다(2026-09-04 데굴님 실로그: '이달에 서류 제출하면
        선정될까'가 10월 흐름까지 회고형으로 서술). 미주입 시 양력 폴백(기존 동작).
    """
    cur_month = current_month_label or f"{today.year}-{today.month:02d}"
    tr = intent.time_range
    if tr is not None and (tr.start or tr.end) and not tr.end_offset_days:
        end = tr.end or tr.start
        if end:
            end_m = end[:7] if len(end) >= 7 else f"{end}-12"
            if end_m < cur_month:
                return True, "window_past"
        # ①b 창 전체가 오늘 이후인 절대창 — 준비 완료 사실 나열('이미 계약도 끝냈고 잔금만
        # 남았는데')의 축약 과거형이 회고로 뒤집히지 않게 한다(2026-07-22 실로그: 9/30 명시
        # 미래 창 후속이 과거형 서술로 빠짐). 구조 신호가 문구 신호보다 우선(①과 대칭).
        start = tr.start
        if start:
            starts_future = (
                start[:10] > today.isoformat() if len(start) >= 10
                else start[:7] > cur_month
            )
            if starts_future:
                return False, "window_future"
    # 사건 보고형('오늘 해고통보를 받았어. 앞으로 어떻게…')은 과거형 어미가 있어도 묻는 것은
    # 앞으로다(2026-10-13) — 회고 모드로 뒤집으면 미래 조언이 금지된다.
    if intent.dialogue_act == "reported_event":
        return False, "reported_event"
    # 사실 제시형 반문("지난달에 쫓겨났는데?", 2026-12-11) — 직전 질문에 다시 답하는 턴이라 직전
    # 방향을 그대로 잇는다(발화의 과거형 어미는 사실을 알리는 말이지 회고 요청이 아니다).
    if intent.dialogue_act == "fact_rebuttal":
        return bool(state is not None and state.last_retro), "fact_rebuttal"
    # 시점 없이 직장 이탈을 알리고 까닭을 묻는 질문(2026-12-11) — 최근 여섯 달 창을 되짚는 턴이라
    # 방향은 회고다(앞날 쪽으로 두면 창이 이번 달부터로 잘려 지난 달 신호가 빠진다). 다만 지금
    # 대운은 현재의 일이므로 '전부 과거 추정형' 지시는 붙이지 않고 전용 지시문이 시제를 정한다.
    if intent.dialogue_act == "undated_job_report":
        return True, "undated_job_report"
    # '요즘 친했던 사람들과 멀어지는데 운이 바뀌는 건가요?'(2026-12-11) — 꾸미는 말의 과거형
    # ('친했던')이 있어도 묻는 것은 지금 운이 바뀌는지다. 시점 없이 대운 단위로 잡힌 운 변화
    # 질문은 회고로 뒤집지 않는다.
    if intent.time_scope is TimeScope.DAEWOON_UNIT and is_luck_shift_question(question):
        return False, "luck_shift"
    # 소원·조건형('있었으면 좋겠어')은 과거 표지가 아니다 — 문구 검사 전에 가린다.
    question = _WISH_CONDITIONAL_RE.sub(" ", question)
    # 앞날 표지('앞으로·향후·이제부터')가 있고 과거 문구가 없으면 유형이 사건 설명으로 잡혔어도
    # 묻는 것은 앞날이다(2026-12-11 실로그: "그럼 앞으로는 좋아져?"가 승계된 사건 설명 유형 탓에
    # 회고로 답해졌다). '왜 그랬을까, 앞으로는?'처럼 과거 문구가 함께 있으면 종전대로 회고다.
    _past_phrase = (
        any(k in question for k in _PAST_KEYWORDS) or _has_contracted_past(question)
        or _has_past_experience_clause(question)
    )
    if _FORWARD_MARK_RE.search(question) and not _past_phrase:
        return False, "future_phrase"
    if intent.query_type is QueryType.EVENT_EXPLANATION:
        return True, "event_explanation"
    if _past_phrase:
        return True, "past_phrase"
    if _FUTURE_WHEN_RE.search(question):
        return False, "future_phrase"
    if tr is not None and tr.type == "open_when":
        # 자체 방향 신호 없는 open_when(상속/단답) → 직전 방향 승계(기본 미래).
        return bool(state is not None and state.last_retro), "inherited"
    return False, "none"


# 사건 보고형 답변 계약(2026-10-13 데굴님 지시) — 실로그: "오늘 해고통보를 받았어. 앞으로
# 어떻게 하면 좋을까"에 '업무적으로 유리한 신호가 우세한 날'로 시작해 사건은 맨 끝 한 줄로만
# 받았다.
# 금지 문형을 예문으로 적지 않는다(예문이 그 문형을 상기시킨다 — 2026-10-01).
_REPORTED_EVENT_DIRECTIVE = (
    "[사건 보고형 — 사용자가 이미 겪은 일을 알리고 앞으로를 묻는다] "
    "사용자가 알린 사건은 확인된 현실 사실이다. "
    "① 첫 문장에서 그 사건을 짧게 받아들이고(한 문장, 과잉 위로·면책 반복 없이) "
    "바로 앞으로의 결론으로 넘어갈 것. "
    "② 사건이 일어난 날 하루의 운세(일진 길흉)로 답하지 말고, "
    "그날의 신호를 사건과 반대 방향으로 해석해 위로하지 말 것. "
    "③ 사건은 사용자의 현실 사실로만 다룬다 — 사주·운 서술은 사건 이후 앞으로의 흐름에만 쓰고, "
    "사건이 일어난 이유·의미·목적을 운의 언어로 설명하는 문장(운이 그렇게 만들었다, 무엇을 위한 "
    "과정이다 류)은 쓰지 않는다. "
    "④ 답의 중심은 [답변 지평] 기간 안의 흐름과 지금 할 일(정리·준비·다음 선택의 시기)이다."
)
# 시점 없는 직장 이탈 보고 + 까닭 질문(2026-12-11 데굴님 승인) — 실로그: "갑자기 직장을 잃었는데
# 대운때문일까?"에 엔진이 지난 구간에서 신호가 가장 강한 해(2022년)를 골랐고 답이 그 해를 일이
# 일어난 해로 서술했다. 시점을 되묻지 않고 최근 일로 보고 답하되, 끝에 안내 한 문장을 둔다.
_UNDATED_JOB_REPORT_DIRECTIVE = (
    "[시점 없는 직장 이탈 보고 — 사용자가 그 까닭을 묻는다] 사용자는 직장을 떠나게 된 일을 "
    "알렸지만 언제 일인지는 말하지 않았다. ①그 일은 확인된 현실 사실이다 — 첫 문장에서 짧게 "
    "받아들인다(한 문장, 과잉 위로 없이). ②최근에 있었던 일로 보고 지금 대운과 올해·최근 달의 "
    "흐름으로 답한다. 후보 목록의 어느 해·달도 '그 일이 일어난 때'로 지목하지 말고, 지난 다른 "
    "해의 신호를 이 일의 시점으로 끌어오지 말 것. ③까닭은 '이 흐름에 자리·역할이 바뀌는 신호가 "
    "있었다(또는 약했다)'까지만 말하고, 운이 그 일을 일으켰다고 단정하지 않는다. ④지난 달들의 "
    "흐름은 지난 일로, 지금 대운과 이번 달은 지금의 일로 쓴다. 묻지 않은 앞날의 전망·조언은 "
    "한 문장을 넘기지 않는다. 재직 중이라는 전제로 쓰지 않는다. ⑤답의 맨 끝에 '언제 있었던 "
    "일인지 알려 주시면 그 달을 기준으로 좁혀 볼 수 있다'는 뜻의 평서문 한 문장을 둔다(질문으로 "
    "끝내지 말 것)."
)
# 사실 제시형 반문(2026-12-11 데굴님 승인) — 실로그: "2026년은 회복의 발판" 답에 사용자가 "지난달에
# 쫒겨났는데?"로 되받자 '지난달 총운'을 풀이했다. 인용 반문용 정정 답 계약(_CHALLENGE_DIRECTIVE)은
# '이전 발언 원문 확인'이 중심이라 맞지 않는다 — 사실을 받아 직전 질문에 다시 답하는 틀을 따로 둔다.
_FACT_REBUTTAL_DIRECTIVE = (
    "[사실 정정 — 사용자가 직전 답을 되받으며 자기 사실을 알렸다] 이번 발화는 새 풀이 요청이 "
    "아니다. 사용자가 방금 알린 사실(이 지시문 끝의 [사용자가 방금 한 말])을 직전 답이 제대로 "
    "담았는지 되묻는 말이다. 이 순서로 답하라. ①첫 문장에서 그 사실을 받아들인다(한 문장, 과잉 "
    "위로 없이). ②[직전 답 원문]에 그 사실과 실제로 어긋나는 문장이 있으면 그 부분만 한 문장으로 "
    "바로잡는다(변명·'그런 뜻이었다'로 바꿔 말하기·거듭 사과하기 없이). 어긋나는 문장이 없거나 "
    "[직전 답 원문]이 실려 있지 않으면 바로잡는다는 말·사과를 쓰지 않는다 — 직전 답이 하지 않은 "
    "말(재직 중이라고 했다 등)을 했다고 지어내지 말 것. ③이어서 그 사실을 전제로 위 [질문]에 "
    "다시 답한다 — [질문]은 사용자가 바로 앞 턴에 물은 것이고, 지금 풀이할 대상이다. 사용자가 "
    "말한 때(지난달 등) 한 달의 운세 풀이가 아니다. ④알린 일을 두고 '운에 이미 나와 있었다'는 "
    "식으로 뒤늦게 맞추지 말 것. 엔진 자료에 그 무렵의 관련 신호가 있으면 '그 무렵 이런 신호가 "
    "있었다'까지만 한 문장으로 말한다. ⑤직전 답과 같은 문장·같은 순서로 되풀이하지 말고, 알린 "
    "사실로 달라지는 점(지금 상태·당장 할 일)을 앞에 둔다."
)
#: 사실 정정 턴에 싣는 직전 답 원문의 상한(자) — 채팅 답 분량 상한(1,500자)을 덮는 길이.
_REBUTTAL_PRIOR_ANSWER_CAP = 2000
# 직장 이탈 계열 꼬리 — 승진·이별 같은 다른 사건 보고에는 붙이지 않는다(2026-10-14 검수: 단일
# 상수라 "오늘 승진했어"에도 '재직 전제 금지'가 붙었다).
_REPORTED_JOB_SEPARATION_TAIL = (
    " 해고·퇴사 통보·권고사직은 같은 계열(직장을 떠나게 된 사건)로 다루고, "
    "재직 중이라는 전제로 쓰지 말 것."
)
# 이직 완료 사실(2026-10-28 데굴님 승인) — 실로그 2건: "이직을 했는데 업무의 양이 많아"·"아니 난
# 이직을 했다니까!"에 2027년 이직 제안·면접·스카우트 시기를 서술했다. 사용자가 이미 이직했다고
# 알린 스레드에서는 이직·입사 후보를 빼고(아래 _JOB_ENTRY_EVENT_KEYS) 말미에 이 지시를 고정한다.
# 새 이직을 명시해 물은 턴('또 이직할까')은 제외. 판정 SSOT = saju_engines.job_change_report.
_JOB_CHANGED_DIRECTIVE = (
    "[이직 완료 — 사용자가 이미 이직했다고 알렸다] 이직은 이미 일어난 사실이다. 앞으로의 이직·"
    "채용 제안·면접·스카우트·입사 시기를 서술하지 말고, 그런 달을 '움직이는 달'로 이름 붙이지도 "
    "말 것. 답은 현 직장에서의 적응·업무 부담·관계 압박의 흐름과 그 부담이 누그러지는 시기, "
    "그리고 지금 취할 태도로 구성하라. 사용자가 직접 밝힌 상황(업무량 등)은 사실로 받아 그 위에서 "
    "풀이하고 되묻지 말 것."
)
_JOB_ENTRY_EVENT_KEYS: frozenset[EventKey] = frozenset({EventKey.CAREER_CHANGE, EventKey.JOB_GAIN})
#: 합격 준비 성향 줄을 싣는 사건 — 시험·입학 합격과 취업 합격(학업 도메인 질문은 사건 키 없이도
#: 싣는다).
_EXAM_STAGE_EVENT_KEYS: frozenset[EventKey] = frozenset(
    {EventKey.EDUCATION_ADMISSION, EventKey.JOB_GAIN}
)
# 설명 요청(2026-10-28 데굴님 승인) — 실로그: 직전 답의 '서쪽 申·酉 방위 활용' 문장을 붙여
# "위의 내용 쉽게 설명해줘"라고 했는데 방위 설명 뒤에 2028~2031년 연운·삼재 서술이 붙었다.
# 사건 후보·지평을 비우고 인용 본문만 쉬운 말로 풀이한다.
_EXPLAIN_REQUEST_DIRECTIVE = (
    "[설명 요청 — 사용자가 앞선 답의 한 부분(아래 인용)을 쉽게 설명해 달라고 했다] "
    "인용된 내용만 일상어로 다시 풀어라: 무엇을 뜻하는지 → 왜 그렇게 말했는지(근거 한두 가지) "
    "→ 실제로 어떻게 하면 "
    "되는지, 여섯 문장 이내. 새 기간·연도·월별 흐름·사건 후보·삼재 같은 다른 주제를 덧붙이지 말고, "
    "인용에 없는 간지·연도를 새로 만들지 말 것. 되묻는 질문도 붙이지 말 것."
)
# 이동 주체 미상(2026-10-15 데굴님 승인) — 라이브 실측: 이동 후보 문구는 '자의·타의 모두·단정
# 금지'이고 극성도 '조건부'였는데, 답이 "강한 용신운"을 근거로 "외부 강요가 아니라 자발적 성격이
# 강하다"·"밀려나는 것이 아니라 본인이 주도"로 주체를 단정했다(실제는 권고사직). 입력 계약은
# 지켜지고 답변 단계에서 깨지므로 지시문 + 로그 전용 결정론 감사(재호출·교체 없음)로 막는다.
# SSOT 는 saju_engines.mobility_agency(채팅·리포트 공용, 2026-10-15). 이름은 기존 호출부 호환용.
_MOBILITY_AGENCY_DIRECTIVE = MOBILITY_AGENCY_DIRECTIVE
_AGENCY_CLAIM_RES = AGENCY_CLAIM_RES
_mobility_agency_directive_needed = mobility_agency_directive_needed


def _audit_mobility_agency_answer(
    answer: str, payload: LlmInput, question: str, thread_id: str | None,
) -> str:
    """이동 주체 단정 감사(2026-10-15) — **로그 전용**. LLM 재호출·문장 교체는 하지 않는다.

    Args:
        answer: 정규화·관계 감사까지 마친 답변.
        payload: 이번 턴 LLM 입력(이벤트 후보 보유).
        question: 이번 턴 질문.
        thread_id: 스레드 식별자(로깅).

    Returns:
        답변 원문 그대로.
    """
    if not answer or not _mobility_agency_directive_needed(question, payload.event_candidates):
        return answer
    hits = mobility_agency_claims(answer)
    if hits:
        _logger.warning(
            "mobility_agency_audit result=violation thread=%s hits=%s", thread_id, hits[:6],
        )
    else:
        _logger.info("mobility_agency_audit result=pass thread=%s", thread_id)
    return answer
# 상대 외모 지시 대상 턴에서 본인 외모·매력을 서술한 표지(2026-10-26 실답 재현 d3 문장형).
_SELF_APPEARANCE_MARKERS = (
    "당신의 매력", "당신의 외모", "당신의 인상", "본인의 매력", "본인의 외모", "본인의 인상",
    "본인만의 개성", "일주의 특성상 겉으로는", "당신은 겉으로", "님은 겉으로",
)
_PARTNER_FIRST_MARKERS = ("상대", "배우자", "인연", "만나게 될", "만날 사람", "그 사람")


def self_appearance_claims(answer: str) -> list[str]:
    """상대 외모 턴에서 본인 외모·매력을 서술한 문장 표지를 돌려준다(없으면 빈 목록)."""
    return [m for m in _SELF_APPEARANCE_MARKERS if m in (answer or "")]


def _audit_partner_appearance_answer(
    answer: str, partner_appearance: bool, thread_id: str | None,
) -> str:
    """상대 외모 지시 대상 감사(2026-10-26) — **로그 전용**. LLM 재호출·문장 교체는 하지 않는다.

    위반 = 본인 외모·매력 표지가 있거나 첫 문장에 상대 표지가 없음.

    Args:
        answer: 후처리 중인 답변.
        partner_appearance: 이번 턴이 상대 외모 지시 대상 턴인가.
        thread_id: 스레드 식별자(로깅).

    Returns:
        답변 원문 그대로.
    """
    if not answer or not partner_appearance:
        return answer
    first = re.split(r"(?<=[.!?。])\s+", answer.strip(), maxsplit=1)[0]
    hits = self_appearance_claims(answer)
    first_ok = any(m in first for m in _PARTNER_FIRST_MARKERS)
    if hits or not first_ok:
        _logger.warning(
            "partner_appearance_audit result=violation thread=%s self_hits=%s first_ok=%s",
            thread_id, hits[:6], first_ok,
        )
    else:
        _logger.info("partner_appearance_audit result=pass thread=%s", thread_id)
    return answer


# 회고 질문 시제 강제 — is_retro여도 시제 지시가 없어 이벤트 후보·트리거류 미래 지향
# 디렉티브에 묻혀 과거 사건을 예측처럼 서술하던 결함 교정(2026-07-21 데굴님 실로그).
_RETRO_TENSE_DIRECTIVE = (
    "[회고 모드 — 질문 기간은 이미 지난 과거] 전체 답변을 과거 추정형('…였을 것으로 보여요', "
    "'…했을 가능성이 커요')으로만 서술할 것. '…될 것으로 보여요'·'…열릴 거예요'·'기대돼요' 같은 "
    "미래 예측·권고 표현 금지. 신호 데이터는 '그 시기에 그런 흐름이 있었다'는 확인·복원 용도로만 "
    "쓰고, 사용자가 묻지 않은 미래 조언을 덧붙이지 말 것. 마무리 정리도 과거 추정형으로 쓸 것."
)


# ── 과거 확인(검증) 질문 답의 틀(2026-12-07 데굴님 승인) ─────────────────────
# 사용자는 이미 지난 일을 이 풀이가 짚어 내는지로 서비스를 시험한다. 여러 해를 늘어놓아 아무
# 해나 맞게 만드는 답(콜드리딩)을 막고, 볼 수 있는 것과 없는 것을 가른다. 선별 규칙은 Past
# Validation 엔진(docs/02 E7)의 연도당 상한·점수 임계를 그대로 쓴다.
#: 지난 구간 스캔의 시작 나이(만 나이 근사) — Past Validation API 의 기본 구간(성년~작년)과 같다.
_PAST_SCAN_START_AGE = 19
#: 성년 뒤 지난 해가 이보다 적으면 최근 10년(출생 이후)으로 넓힌다.
_PAST_SCAN_MIN_SPAN = 5


def _past_scan_window(birth_year: int, this_year: int) -> tuple[int, int]:
    """지난 구간 스캔 창 — (만 19세가 되는 해, 작년). 구간이 짧으면 최근 10년(출생 이후)."""
    hi = max(birth_year, this_year - 1)
    lo = birth_year + _PAST_SCAN_START_AGE
    if hi - lo + 1 < _PAST_SCAN_MIN_SPAN:
        lo = max(birth_year, hi - 9)
    return min(lo, hi), hi


def _past_verify_candidates(cands: list[EventCandidate], domain: str) -> list[EventCandidate]:
    """과거 확인 질문에 실을 연 후보 — 점수 임계 이상, 연도당 상한(Past Validation 규칙).

    상한은 질문 영역의 후보와 그 밖의 후보를 따로 센다 — 한데 세면 건강 질문에서 같은 해의
    직업·혼인 후보가 상한을 먼저 채워 건강 후보가 빠진다(2026-12-07 실측: '수술 받은 해 맞춰봐').
    임계를 넘는 후보가 하나도 없는 쪽은 임계 없이 상한만 적용한다 — 있는 신호를 강도대로 보여
    주고 '없다'고 선언하지 않는다.

    Args:
        cands: 지난 구간의 연 단위 후보(의도 필터 통과분).
        domain: 질문 영역(`str(intent.domain)`). 영역 사건 표에 없으면(general 등) 한 묶음으로 센다.

    Returns:
        선별된 후보(질문 영역 후보 먼저, 각 묶음 안에서는 점수 내림차순).
    """
    def _select(pool: list[EventCandidate]) -> list[EventCandidate]:
        strong = [c for c in pool if c.score >= PAST_VERIFY_SCORE_FLOOR]
        per_year: dict[str, int] = {}
        out: list[EventCandidate] = []
        for c in sorted(strong or pool, key=lambda c: (-c.score, c.period)):
            if per_year.get(c.period, 0) >= PAST_VERIFY_PER_YEAR_MAX:
                continue
            per_year[c.period] = per_year.get(c.period, 0) + 1
            out.append(c)
        return out

    keys = DOMAIN_EVENT_KEYS.get(domain)
    if not keys:
        return _select(cands)
    inside = [c for c in cands if str(c.event_key) in keys]
    outside = [c for c in cands if str(c.event_key) not in keys]
    return _select(inside) + _select(outside)


_PAST_VERIFY_COMMON = (
    "전부 과거 추정형('…였을 가능성이 커요')으로 쓰고 일어났다고 확정하지 말 것. 제공된 후보에 "
    "없는 해·사건을 지어내지 말 것. 사주는 그 해에 어떤 종류의 변화가 걸리기 쉬웠는지를 보는 "
    "것이고 실제로 일어난 사실 자체를 아는 것은 아니라는 점을 한 문장으로 밝힐 것. 미래 조언은 "
    "덧붙이지 않는다."
)


def _past_verify_scan_directive(lo_year: int, hi_year: int) -> str:
    """시점 없는 과거 확인 질문('내 과거를 맞춰봐'·'언제 결혼했는지 맞춰봐')의 응답 형식.

    Args:
        lo_year: 스캔 창 시작 연도. hi_year: 스캔 창 끝 연도(작년).

    Returns:
        프롬프트 말미에 붙일 지시문.
    """
    return (
        "[응답 형식 — 과거 확인 질문] 사용자는 이미 지난 일을 이 풀이가 짚어 내는지 확인하려 "
        f"한다. 대상 구간은 {lo_year}–{hi_year}년(성년 뒤 지난 해)이고, 제공된 후보 연도는 "
        "그 구간에서 신호가 강해 선별된 해다. 그 가운데 신호가 가장 강한 해 두세 개만 골라 "
        "'몇 년 무렵 — 어떤 종류의 일(사건명) — 근거 한 줄' 순으로 짚을 것. 여러 해를 "
        "늘어놓아 아무 해나 맞게 만들지 말 것. 질문이 특정 사건(결혼·이직·수술 등)의 해를 "
        "묻는다면 그 사건 후보가 실린 해만 짚는다. "
        "표에 없는 해를 '아무 일 없던 해'로 단정하지 말 것. 12개월 월별 나열은 하지 "
        f"않는다. {_PAST_VERIFY_COMMON} 마무리 문단을 따로 더 만들지 말고, 시스템 지시의 마지막 "
        "정리 안에 '실제로 있었던 해를 알려 주면 그 해를 기준으로 다시 본다'는 안내를 평서문 한 "
        "문장으로 담아라(질문으로 만들지 않는다)."
    )


# 시점을 말한 과거 확인 질문('2019년에 안 좋은 일이 있었는데 뭔지 맞춰봐'·'3년 전에 이사했는데
# 그게 사주에 나와?') — 그 기간 후보에서만 짚는다.
_PAST_VERIFY_FIXED_DIRECTIVE = (
    "[응답 형식 — 과거 확인 질문] 사용자는 질문한 기간에 있었던 일을 이 풀이가 짚어 내는지 "
    "확인하려 한다. 그 기간 후보 가운데 신호가 강한 것 한두 개의 사건 종류를 먼저 짚고 근거를 "
    "한 줄씩 붙일 것. 사용자가 사건을 이미 말했다면(이사·퇴사 등) 그 사건의 신호가 그 기간에 "
    "있었는지, 있었다면 얼마나 강했는지를 첫 문장에서 답한다 — 신호가 약했다면 약했다고 그대로 "
    f"말한다. {_PAST_VERIFY_COMMON} 마무리 정리 안에 '실제로 어떤 일이었는지 알려 주면 그 일을 "
    "기준으로 다시 본다'는 안내를 평서문 한 문장으로 담아라(질문으로 만들지 않는다)."
)

# 사실 맞히기(혼인·이혼 여부, 직업 이름, 자녀·형제 수) — 사주로 정해지지 않는다. 찍어서 맞히는
# 척하지 않고, 볼 수 있는 것으로 답한다.
_FACT_GUESS_DIRECTIVE = (
    "[사실 맞히기 질문] 사용자가 맞혀 보라는 것은 혼인·이혼 여부, 직업의 이름, 자녀·형제의 수 같은 "
    "실제 사실이다. 이런 사실은 사주로 정해지지 않는다 — 첫 문장에서 그렇게 말하고, 하나를 찍어 "
    "맞히는 척하지 말 것. 이어서 제공된 재료로 볼 수 있는 것만 답한다: 혼인·이혼 질문이면 그 "
    "신호가 강했던 해, 직업 질문이면 이 명식에 맞는 일의 방식·분야, 자녀 질문이면 자녀 인연의 "
    "신호가 강했던 해. 재료에 없는 것은 지어내지 않는다. 마무리 정리 안에 '실제 사정을 알려 주면 "
    "그에 맞춰 다시 본다'는 안내를 평서문 한 문장으로 담아라(질문으로 만들지 않는다)."
)


class ThreadAccessDenied(PermissionError):
    """다른 소유자의 대화 스레드 접근(보안 점검 S2) — 라우터가 404 로 변환한다."""


# 위험 흐름의 초안은 JSON 구조화 출력(main_answer 문자열)이라 모델이 문단 구분 없이 한 덩어리로
# 쓰는 일이 있다(2026-11-28 실답 — 1,117자 한 문단). 일반 생성과 같은 문단 구분을 본문에서 요구한다.
# 위험 지시·블록 **앞**에 넣어 블록이 본문 끝에 오는 검증된 요청 형태를 유지한다(서식 전용).
_RISK_ANSWER_FORMAT_LINE = (
    "[출력 형식] 답 본문(main_answer)은 문단 사이에 빈 줄을 넣어 나눈다 — "
    "한 덩어리로 붙여 쓰지 않는다."
)


class RiskGenerationPlan(BaseModel):
    """위험 블록이 실린(INJECTED) 턴의 생성 계획 — 준비 단계가 만들고 생성 단계가 한 번 실행한다.

    준비 단계(dry_run)는 LLM 을 부르지 않으므로 위험 흐름(구조화 생성→주장 감사→REVISE/
    REGENERATE→최종 감사)에 필요한 입력만 여기 담아 넘긴다(2026-11-28). 프로세스 내부 전달
    전용 — `ChatPostprocessContext` 에 실려 가며 클라이언트 응답에는 직렬화되지 않는다.
    """

    # 위험 요소가 없는 원문 — REGENERATE·일반 경로 폴백·커리어 재생성이 쓴다.
    baseline_prompt: str
    # 위험 지시·블록이 주입된 본문(INITIAL 요청).
    injected_prompt: str
    system: str
    observability: dict
    payload: dict
    call_type: str = "chat_single"
    request_context_id: str = "oneshot:0"
    # 감사 통과 답이 전달됐을 때만 스레드에 등록할 위험 episode 참조(최대 3건).
    followups: list[ResultSummaryRef] = Field(default_factory=list)


class RiskAnswerBlocked(RuntimeError):
    """위험 흐름이 BLOCK 으로 끝났다(전달 금지) — 호출처는 일반 실패 문구로 마감한다."""


class ChatPostprocessContext(BaseModel):
    """답변 후처리에 필요한 생성 시점 맥락(2026-10-01) — 비동기·비로그인 경로가 동기 경로와 같은
    감사(커리어 출력 감사·관계 주장 패치·월 커버리지 보정)를 거치도록 prep(dry-run) 응답에 실어
    보낸다.

    클라이언트 응답에는 절대 직렬화되지 않는다(`exclude=True`) — 프로세스 내부 전달 전용.
    """

    model_config = ConfigDict(arbitrary_types_allowed=True)

    payload: LlmInput
    career_prep: Any = None  # CareerChatPreparation | None(커리어 beta 비자격이면 None)
    prompt_text: str = ""
    call_type: str = "chat_single"
    system: str | None = None
    owner_id: str | None = None
    # 이번 턴 질문 원문 — 이동 주체 감사(2026-10-15)가 주체 질문 여부를 본다. 미전달이면 "".
    question: str = ""
    # 진입 시기 두 칸 지시가 붙은 턴 — 첫 문단 '성사 달·움직이는 달' 준수 관측(로그 전용,
    # 2026-10-22).
    entry_window: bool = False
    # 두 칸 엔진 배정(2026-10-24) — {'done': 'YYYY-MM', 'move': 'YYYY-MM'}. 승계 저장의 1차 원천
    # (LLM 답 파싱은 보조)이자 성사 달 후보 커버리지 감사의 기준. 배정 없으면 빈 dict.
    entry_slots_engine: dict = Field(default_factory=dict)
    # 상대 외모 지시 대상 턴(2026-10-26) — 답변 후 본인 외모 서술 감사(로그 전용)의 표지.
    partner_appearance: bool = False
    # 후속 확인(delayed outcome) 후보 — 답변이 제시한 미래·당월 사건 상위 3건(지문 포함).
    # 라우터가 답변 메시지 메타에 남기고, 기간이 지나면 실제 발생 여부를 묻는다(2026-10-24).
    followup: list[dict] = Field(default_factory=list)
    # 질문의 주 호칭·창(2026-11-06) — '다음 주' 질문의 답이 '이번 주'로 부르는 호칭 오류를
    # 생성 후 결정론으로 교정한다(week_label_audit). 주 단위 창이 아니면 None.
    week_label: str | None = None
    week_start: str | None = None
    week_end: str | None = None
    # 페르소나 말투(2026-11-08) — 코드가 직접 삽입·교체하는 문장(단식 참고 문단)의 종결어미 변환용.
    # 해요체가 기본. 데굴님 실답: 합쇼체 답 한가운데 해요체 문단이 박혔다.
    speech_style: str = "haeyo"
    # 위험 블록이 실린 턴의 생성 계획(2026-11-28) — 있으면 생성 단계가 일반 호출 대신 위험
    # 흐름을 한 번 돌린다(`generate_chat_answer`). 없으면 None.
    risk_plan: RiskGenerationPlan | None = None


class ChatResponse(BaseModel):
    """대화형 응답 — answer가 본문, 나머지는 추적/디버그 메타."""

    # 'answered' | 'pending' | 'dry_run' | 'policy' | 'too_broad' | 'need_subject'
    # | 'suspended'(비용 소진 일시 중단 — 즉시 안내, 라우터가 부여)
    status: str
    answer: str | None = None
    message_id: int | None = None  # 'pending' 응답 — 백그라운드 생성 중인 답변 메시지 id
    intents: list[IntentJson] = Field(default_factory=list)
    assessment: QueryAssessment | None = None
    candidate_count: int = 0
    prompt_preview: str | None = None  # dry-run: LLM 입력 본문
    input_tokens: int | None = None
    thread_id: str | None = None  # 멀티턴 스레드(Phase 4)
    turn_no: int | None = None
    repeated: bool = False  # F7 — 동일 질문 반복(다른 각도 제시 신호)
    # docs/10 5장: 분량 큰 요청 → 상품 제안 카드(강제 유도 금지 — 축약 답변 병행).
    product_suggestion: dict | None = None
    # 백그라운드 생성용 — dry_run 응답이 LLM 호출에 필요한 모든 것을 운반한다.
    # (라우터가 이걸로 connection-독립 백그라운드 태스크를 띄운다.)
    system_prompt: str | None = None
    call_type: str | None = None
    # 후처리 맥락(내부 전용·비직렬화) — 라우터가 백그라운드/동기 생성 뒤 finalize_answer_full 에
    # 넘긴다.
    postprocess: ChatPostprocessContext | None = Field(default=None, exclude=True)


def _get_scorer() -> EventEngineV2:
    global _scorer
    if _scorer is None:
        # 공통 팩토리 — 채널 간 선정 모드가 갈리면 같은 명식·질문에서 대표 시점이
        # 달라진다(event_engine_config: chat mode == report mode).
        _scorer = build_event_engine_v2(_DICTS)
    return _scorer


def _get_graph() -> GraphIndex:
    global _graph_index
    if _graph_index is None:
        _graph_index = GraphIndex(load_event_graph(_COMPILED_GRAPH))
    return _graph_index


#: '이어진 구조'를 붙이려고 타임라인을 계산하는 해의 상한 — 질문 창 안의 해, 점수 높은 해 순.
_GRAPH_FACT_MAX_YEARS = 6


def _graph_fact_years(
    candidates: Sequence[EventCandidate], window: tuple[int, int] | None,
) -> tuple[list[int], set[int]]:
    """타임라인을 계산할 해(상한 `_GRAPH_FACT_MAX_YEARS`)와 월 층까지 계산할 해.

    순서 = 질문 창 안의 해 먼저 → 그 해 후보의 최고 점수가 높은 순 → 이른 해. 2026-12-03 검수 전에는
    가장 이른 여섯 해만 골라, 후보 창이 올해±5일 때 '내년' 질문(2027)의 운 층이 하나도 없었다.
    """
    best: dict[int, int] = {}
    month_years: set[int] = set()
    for c in candidates:
        y = timeline_year_of(c.period)
        if y is None:
            continue
        best[y] = max(best.get(y, 0), c.score)
        if len(c.period) == 7:
            month_years.add(y)

    def order(y: int) -> tuple[int, int, int]:
        inside = window is not None and window[0] <= y <= window[1]
        return (0 if inside else 1, -best[y], y)

    return sorted(best, key=order)[:_GRAPH_FACT_MAX_YEARS], month_years


def _graph_bundles(
    birth: BirthInput, keys: Sequence[EventKey], candidates: Sequence[EventCandidate],
    *, window: tuple[int, int] | None = None,
) -> list[EvidenceBundle]:
    """사건 키별 근거 묶음 — 그래프 정적 층에 이 명식·이 기간의 구조 사실을 덧씌워 검색한다.

    `keys` 는 검색 범위(plan 의 graphScope 또는 후보 상위), `candidates` 는 기간을 읽을 후보 전체다.
    `window` 는 질문 창(시작 해, 끝 해) — 그 안의 해부터 타임라인을 계산한다(`_graph_fact_years`).

    그래프는 '어느 구조가 어느 사건으로 이어지는가'만 알고, 성립·운 변동은 엔진이 판정한다
    (`detect_structure_patterns`·`pattern_timeline` — 만세력 '구조 배합 흐름'과 같은 값). 후보
    기간이 걸친 해의 타임라인만 계산하고(월 후보가 있는 해만 월 12층), 구조 사실을 만들지 못하면
    (시주 미상·산출 불가) 정적 층만 돌려준다 — 근거 묶음이 없어 답이 막히는 일은 없다.
    """
    if not keys:
        return []
    facts = None
    try:
        wanted, month_years = _graph_fact_years(candidates, window)
        timelines = [pattern_timeline(birth, y, include_months=y in month_years) for y in wanted]
        facts = structure_facts(detect_structure_patterns(calculate(birth)), timelines)
    except Exception:  # noqa: BLE001 — 보강 실패가 답을 막지 않는다(정적 층으로 진행)
        _logger.exception("graph structure facts failed")
    return _get_graph().retrieve(list(keys), facts=facts)


def _get_intent_filter() -> IntentEventFilter:
    global _intent_filter
    if _intent_filter is None:
        _intent_filter = IntentEventFilter(_DICTS)
    return _intent_filter


def _get_date_engine() -> DateSelectionEngine:
    global _date_engine
    if _date_engine is None:
        _date_engine = DateSelectionEngine(_DICTS)
    return _date_engine


def _get_persona_engine() -> PersonaEngine:
    global _persona_engine
    if _persona_engine is None:
        _persona_engine = PersonaEngine(_DICTS)
    return _persona_engine


def _get_prediction() -> PredictionEngines:
    """E4 예측 엔진(shadow 관측 전용 — CDS-S1). 프롬프트·판정에 연결 금지."""
    global _prediction_engines
    if _prediction_engines is None:
        _prediction_engines = PredictionEngines(_DICTS)
    return _prediction_engines


def _months_between(start_month: str, end_month: str, cap: int = 13) -> list[str]:
    """'YYYY-MM' 구간의 월 라벨 목록(양끝 포함, cap 상한) — '지난 1년' 등 창 기반 표용."""
    sy, sm = int(start_month[:4]), int(start_month[5:7])
    ey, em = int(end_month[:4]), int(end_month[5:7])
    count = min((ey * 12 + em) - (sy * 12 + sm) + 1, cap)
    return _rolling_months(sy, sm, max(count, 1))


def _rolling_months(year: int, month: int, count: int = 12) -> list[str]:
    """주어진 (연, 월)부터 count개월의 'YYYY-MM' 라벨을 순서대로 반환한다.

    '앞으로 1년' 등 상대-미래 질문에서 오늘(기준 시점)의 달부터 시작하는 롤링
    창을 만든다. 달력상 1~12월이 아니라 기준 시점 기반이어야 한다(2026-06-12 지적).
    """
    out: list[str] = []
    for i in range(count):
        idx = (month - 1) + i
        yy = year + idx // 12
        mm = idx % 12 + 1
        out.append(f"{yy}-{mm:02d}")
    return out


def _period_fortune_type(intent: IntentJson, question: str) -> str | None:
    """총운 라우팅 대상이면 fortune_type('daily'/'monthly'/'yearly')을, 아니면 None.

    특정 기간(단일 일/월/연)의 종합운(fortune_overview)만 대상이다. 주간(일 범위)은
    날들의 종합이라 성격이 달라 제외하고, 도메인 한정 질문도 제외한다. '월별/달별/
    일별' 등 하위 단위 분해 요청은 총운이 아니라 월별 표 경로이므로 제외한다.
    """
    if intent.query_type is not QueryType.FORTUNE_OVERVIEW:
        return None
    if any(k in question for k in ("월별", "달별", "일별", "날짜별", "주별")):
        return None
    tr = intent.time_range
    if tr is None or not tr.start:
        return None
    g = tr.granularity.value
    if g == "day" and tr.dates:  # 복수 명시 일자(C5d) — 날짜별 일 총운 블록(2026-10-02)
        return "daily"
    if (tr.end or tr.start) != tr.start:  # 단일 기간만(연속 범위는 기존 경로)
        return None
    if g == "day" and len(tr.start) == 10:
        return "daily"
    if g == "month" and len(tr.start) == 7:
        return "monthly"
    if g == "year" and len(tr.start) == 4:
        return "yearly"
    return None


def _luck_year_for_label(label: str) -> int:
    """절기월 라벨('YYYY-MM')이 들어 있는 `luck_months` 호출 연도.

    `luck_months(birth, y)`는 입춘 기준 y-02 ~ (y+1)-01 열두 달을 돌려주므로 'YYYY-01'은
    `luck_months(birth, YYYY-1)`에만 있다(2026-10-14 검수: 1월 총운·운 도화 조회가 빈 결과였다).
    """
    year = int(label[:4])
    return year - 1 if label[5:7] == "01" else year


def _luck_months_for_label(birth: BirthInput, label: str) -> list[LuckPillar]:
    """라벨이 속한 절기 연도의 월운 12개(1월 라벨은 전년도 호출)."""
    return luck_months(birth, _luck_year_for_label(label))


def _luck_months_covering(birth: BirthInput, labels: Iterable[str]) -> list[LuckPillar]:
    """라벨 집합을 전부 담는 절기 연도들의 월운(라벨 중복 없이, 연·월 순).

    창의 연도 집합만 모아 `luck_months(birth, y)`를 부르면 'YYYY-01'로 시작하는 창의 첫 달이
    빠진다(2026-10-15 검수: 현재 절기월이 1월인 기간의 지평 결합 표·12개월 롤링 창). 라벨마다
    `_luck_year_for_label`로 연도를 정한다.
    """
    seen: set[str] = set()
    out: list[LuckPillar] = []
    for y in sorted({_luck_year_for_label(lb) for lb in labels}):
        for pl in luck_months(birth, y):
            if pl.label not in seen:
                seen.add(pl.label)
                out.append(pl)
    return out


def _following_pillars(birth: BirthInput, fortune_type: str, start: str) -> list[LuckPillar]:
    """'이후 운의 흐름' 재료 — 월 총운: 다음 월운 N개 + 다음 세운 / 연 총운: 다음 세운 N개.

    지평 상수는 `mobility_flow_text.json` horizon. 실패는 빈 목록(이동 흐름 줄만 생략).
    """
    from saju_engines.period_fortune_signals import load_mobility_flow

    cfg = load_mobility_flow()
    out: list[LuckPillar] = []
    try:
        if fortune_type == "monthly" and len(start) >= 7:
            for k in range(1, cfg.monthly_months + 1):
                label = month_add(start[:7], k)
                mp = next(
                    (p for p in _luck_months_for_label(birth, label) if p.label == label), None,
                )
                if mp is not None:
                    out.append(mp)
            year = int(start[:4])
            out += luck_years(birth, [year + k for k in range(1, cfg.monthly_years + 1)])
        elif fortune_type == "yearly" and len(start) >= 4:
            year = int(start[:4])
            out += luck_years(birth, [year + k for k in range(1, cfg.yearly_years + 1)])
    except Exception:  # noqa: BLE001
        _logger.exception("following pillars failed")
        return []
    return out


def _build_period_fortune(
    birth: BirthInput, intent: IntentJson, today: date, fortune_type: str
) -> PeriodFortune | None:
    """특정 기간(일/월/연) 총운 — E9 Lifestyle 슬롯 + 해당 기간 간지 grounding 조립.

    운 위계(대운>세운>월>일)에서 상위가 형성한 기운이 하위 기간에서 사건화되며,
    슬롯 점수는 위계 가중 합산이다(topic_builder). 출력 framing은 해당 기간 단위
    사건·조짐으로 한정하고 인생 사건의 실행·확정은 단정하지 않는다(절대원칙 3·4).

    Args:
        birth: 대상 출생 정보.
        intent: 파서가 확정한 의도(time_range.start = 'YYYY-MM-DD'/'YYYY-MM'/'YYYY').
        today: 기준일(computed_at 결정성 유지용).
        fortune_type: 'daily' | 'monthly' | 'yearly'.

    Returns:
        조립된 PeriodFortune. 해당 기간 운을 찾지 못하면 None(일반 경로 폴백).
    """
    assert intent.time_range is not None and intent.time_range.start is not None
    start = intent.time_range.start
    computed_at = f"{today.isoformat()}T00:00:00+00:00"
    _DAY_LEVELS = {
        CompositeLevel.DAY,
        CompositeLevel.MONTH,
        CompositeLevel.YEAR,
        CompositeLevel.NATAL,
    }
    _YEAR_LEVELS = {CompositeLevel.MONTH, CompositeLevel.YEAR, CompositeLevel.NATAL}
    day_solar_month: str | None = None  # 일 질문 — 그 날이 속한 절기월 라벨(MONTH 컨텍스트 한정용)

    if fortune_type == "daily":
        try:
            target = date.fromisoformat(start)
        except ValueError:
            return None
        chart = _writable_chart(calculate(birth.model_copy(update={"reference_date": target})))
        days = luck_days(birth, target.year, target.month)
        if chart.luck_cycles is not None:
            chart.luck_cycles.daily_luck = days
        pillar = next((p for p in days if p.label == start), None)
        # 그 날의 절기월(양력 달이 아니라 절입 기준) — MONTH 컨텍스트를 이 한 달로 한정한다.
        tz_d = chart.time_correction.timezone if chart.time_correction else "Asia/Seoul"
        day_solar_month = _current_luck_month(target, tz_d)
        period = PeriodSpec(start=start, end=start, granularity="day")
        levels = _DAY_LEVELS
        label = f"{start} ({_WEEKDAY_KO[target.weekday()]})"
    elif fortune_type == "monthly":
        year, mon = int(start[:4]), int(start[5:7])
        anchor = date(year, mon, 15)
        chart = _writable_chart(calculate(birth.model_copy(update={"reference_date": anchor})))
        # 절기 월 범위(절입~다음 절입 전일) — 양력 월이 아니라 절기 경계로 일운을 잡는다.
        tz = chart.time_correction.timezone if chart.time_correction else "Asia/Seoul"
        sm_start, sm_end = _solar_month_range(start, tz)
        if chart.luck_cycles is not None:
            chart.luck_cycles.monthly_luck = _luck_months_for_label(birth, start)
            # 절기 월은 양력 두 달에 걸치므로 걸치는 달들의 일운을 합친다. PeriodSpec를
            # 절기 범위로 둬 _in_period가 절기 경계의 일운만 남긴다(주의/기회 시기 정합).
            days = luck_days(birth, sm_start.year, sm_start.month)
            if (sm_end.year, sm_end.month) != (sm_start.year, sm_start.month):
                days += luck_days(birth, sm_end.year, sm_end.month)
            chart.luck_cycles.daily_luck = days
            pillar = next((p for p in chart.luck_cycles.monthly_luck if p.label == start), None)
        else:
            pillar = None
        period = PeriodSpec(start=sm_start.isoformat(), end=sm_end.isoformat(), granularity="month")
        levels = _DAY_LEVELS
        label = start
    else:  # yearly
        year = int(start[:4])
        anchor = date(year, 7, 1)
        chart = _writable_chart(calculate(birth.model_copy(update={"reference_date": anchor})))
        if chart.luck_cycles is not None:
            chart.luck_cycles.monthly_luck = luck_months(birth, year)
            pillar = next((p for p in chart.luck_cycles.yearly_luck if p.label == start), None)
        else:
            pillar = None
        period = PeriodSpec(start=f"{start}-01-01", end=f"{start}-12-31", granularity="year")
        levels = _YEAR_LEVELS
        label = start

    if pillar is None:
        return None

    composites = CompositeBuilder(_DICTS).build(chart, "chat", "1.0.0", computed_at, levels=levels)
    if fortune_type == "monthly":
        # 절기 범위가 두 양력 월에 걸쳐 인접 절기월의 월운 composite가 _in_period(월 비교)에
        # 섞이지 않도록, 월 단위는 당월(start) 라벨만 남긴다(일·연·원국 composite는 유지).
        composites = [
            c for c in composites if c.level is not CompositeLevel.MONTH or c.period_key == start
        ]
    elif fortune_type == "daily" and day_solar_month is not None:
        # 일 질문 — MONTH 컨텍스트를 그 날이 속한 절기월 하나로 한정한다(양력 달이 아니라 절기월).
        # 안 그러면 모든 월 composite가 노출돼 LLM이 7/4를 양력 7월(乙未월)로 오인한다(2026-06-22).
        composites = [
            c
            for c in composites
            if c.level is not CompositeLevel.MONTH or c.period_key == day_solar_month
        ]
    # 절기월 안내(데굴님 제안) — 해당 월운(절기월)의 간지 + 양력 절기 범위를 함께 준다.
    # 월운은 절입 기준이라 양력 달과 어긋난다(예: 未월=7/7~8/6). '7월=을미월' 혼동 방지.
    solar_month_note = ""
    solar_month_user_note = ""
    if fortune_type in ("daily", "monthly"):
        m_label = day_solar_month if fortune_type == "daily" else start
        m_comp = next(
            (c for c in composites if c.level is CompositeLevel.MONTH and c.period_key == m_label),
            None,
        )
        if m_comp is not None and m_label is not None:
            tz_m = chart.time_correction.timezone if chart.time_correction else "Asia/Seoul"
            sm_s, sm_e = _solar_month_range(m_label, tz_m)
            solar_month_note = (
                f"이 기간이 속한 절기월은 {m_comp.ganji.stem}{m_comp.ganji.branch}월"
                f"(양력 {sm_s.isoformat()}–{sm_e.isoformat()})이다 — 월운은 절기 경계라 양력 달과 "
                "다르니 '○월=○○월운'으로 혼동하지 말 것."
            )
            # 사용자 노출용(안전 템플릿) — 지시문 없이 사실만.
            solar_month_user_note = (
                f"이 기간이 속한 절기월은 {m_comp.ganji.stem}{m_comp.ganji.branch}월"
                f"(양력 {sm_s.isoformat()}–{sm_e.isoformat()})이에요."
            )
    ctx = build_lifestyle_context(
        [SubjectRef(kind=SubjectKind.SELF, label="본인")],
        period,
        composites,
        dictionaries_dir=_DICTS,
    )
    # 표현 제한 도메인(Phase 5b-2b) — parser Domain.value(str)만 전달(enum 비종속).
    domain_key = domain_to_expression_key(intent.domain.value)
    grounding = build_luck_grounding(chart, pillar, domain_key=domain_key)
    # 월주 상대 관점(2026-10-25) — 세운 전용. build_yearly_environment 가 세운이 아니면 None 을 돌려
    # 일·월 총운에는 빈 목록이 된다(대운·월운 미적용 — 데굴님 결정).
    environment_lines = render_yearly_environment(build_yearly_environment(chart, pillar))
    # P0(2026-07-27) — 운 스택(대운·세운·월운·해당 기간) 전체가 관여한 합의 구조화 의미.
    # 단일 pillar만 넘기면 세운 午와 일진 寅의 반합처럼 층간 결합이 통째로 빠진다.
    _TARGET_LEVEL = {
        "daily": CompositeLevel.DAY,
        "monthly": CompositeLevel.MONTH,
        "yearly": CompositeLevel.YEAR,
    }
    relation_semantics = _period_relation_semantics(
        chart, composites, _TARGET_LEVEL[fortune_type], start, pillar
    )
    # 운 스택 간지(2026-10-25) — 관계 확정 문장의 참여 글자 층위 라벨·생성 후 층위 라벨 감사용.
    stack_ganji = _period_stack_ganji(composites, _TARGET_LEVEL[fortune_type], start, pillar)
    # 단식 참고 문단(docs/17 §26-3·§27, 2026-11-08) — 일간×운 십성 체감 결("간단히 봤을 때,").
    # 월·일 지평은 그 달/그 날 장면만 싣고, 절정 달일 때만 올해 결 문장 1개(세운 간지 필요). 2차
    # 실답 "이달 운세인데 올해 흐름을 반복"으로 올해 결 서술을 뺐다. 점수·판정 불변, 문단은 생성 후
    # 원문 고정. 이미 끝난 기간(지난달·어제·작년)은 과거형 문단(2026-11-10 데굴님 "과거형 문단" —
    # 지난달 답 한가운데 현재형 문단이 끼고, LLM 이 과거형으로 바꿔 쓴 문단을 감사가 못 알아봐
    # 같은 내용이 두 번 나갔다). 기준 = 기간 끝 날짜 < 오늘(절기월은 절입 전날까지).
    from saju_engines.simple_reading import simple_reference_line as _simple_ref

    # 연 지평(docs/17 §31, 2026-11-11): 연내 구간(가장 강한 때·전환) + 여러 해 흐름이 문단에
    # 붙는다 — 대상 연도와 오늘을 넘겨 올해 질문에서 이미 지난 구간만 과거형으로 쓴다.
    _simple_year = int(start[:4]) if fortune_type == "yearly" else None
    simple_reading_line = _simple_ref(
        chart.pillars.day_master if chart.pillars else "", str(pillar.ganji),
        {"daily": "day", "monthly": "month", "yearly": "year"}[fortune_type],
        year_ganji=stack_ganji.get("세운"),
        past=date.fromisoformat(period.end) < today,
        year=_simple_year, today=today,
    )
    # 단식 조건 줄(§31-4) — 신강약·과다 오행은 엔진 판정값. 해당 항목이 없으면 빈 목록(줄 생략).
    simple_condition_lines = (
        _simple_condition_lines(chart, str(pillar.ganji)) if fortune_type == "yearly" else []
    )
    # P1 계층형 grounding(2026-07-27) — ON이면 관계 렌더를 **이쪽으로 완전히 대체**한다.
    # 기존 build_luck_grounding의 형충회합 줄과 함께 내보내면 같은 관계가 두 표현으로
    # 들어가 LLM이 서로 다른 사실로 읽는다.
    hierarchy_lines: list[str] = []
    hierarchy_appendix: list[str] = []
    hierarchy = None
    if period_v2_config.PERIOD_HIERARCHY_ENABLED:
        stack_keys = {"year": start[:4]}
        if fortune_type == "daily" and day_solar_month:
            stack_keys["month"] = day_solar_month
        elif fortune_type == "monthly":
            stack_keys["month"] = start
        hierarchy = build_luck_hierarchy(
            composites, _TARGET_LEVEL[fortune_type].value, start,
            relation_semantics, stack_keys=stack_keys,
        )
        # P2 — 연·월·일 역할 요약을 관계 블록 **앞**에 둔다(배경 → 대상 순서).
        from saju_engines.event_scoring import favorability_map as _fav_map
        role_summary = build_period_role_summary(hierarchy, _fav_map(chart))
        hierarchy_lines = (
            render_period_role_summary(role_summary)
            + render_hierarchy_narrative(hierarchy)
        )
        hierarchy_appendix = render_hierarchy_appendix(hierarchy)
        # P3-b dual-run — V2 실패는 V2 결과만 폐기하고 V1 점수를 유지한다.
        # P1·P2 계층 설명은 그대로 남고, 사용자 요청은 정상 완료된다.
        # 범위 = 요청 스택 전체(대상 기간 + 상위 층위). stack_keys에는 상위만 있어
        # start(대상 기간)를 반드시 더해야 한다 — 빠지면 일진 신호가 통째로 누락된다.
        scope_keys = {*stack_keys.values(), start}
        scope = [c for c in composites if c.period_key in scope_keys]
        try:
            v2_scoring = build_v2_scoring(
                scope, hierarchy,
                enabled=period_v2_config.PILLAR_POLARITY_V2_ENABLED,
            )
        except V2ScoringError:
            _logger.exception("v2_scoring_failed period=%s — V1 점수 유지", start)
            v2_scoring = None
        _logger.info(
            "v2_scoring period=%s status=%s raw=%s dedup=%s removed=%s "
            "coverage_complete=%s unavailable=%s struct=%s conflict=%s mixed=%s "
            "invariants=%s",
            start,
            v2_scoring.activation_status.value if v2_scoring else "ERROR",
            getattr(v2_scoring, "raw_signal_count", 0),
            getattr(v2_scoring, "deduplicated_signal_count", 0),
            getattr(v2_scoring, "duplicate_removed_count", 0),
            v2_scoring.coverage.complete if v2_scoring else None,
            v2_scoring.coverage.unavailable_signal_count if v2_scoring else None,
            v2_scoring.coverage.structural_only_count if v2_scoring else None,
            v2_scoring.coverage.engine_conflict_count if v2_scoring else None,
            v2_scoring.coverage.mixed_unallocated_count if v2_scoring else None,
            v2_scoring.invariant_failure_codes if v2_scoring else None,
        )
        if v2_scoring is not None:
            # P0.5 shadow — 부정 방향 국소 캡 후보를 계량만 한다(상태 미변경).
            _shadow = {
                cat: st.shadow_status.value
                for cat, st in v2_scoring.slot_status.items()
                if st.shadow_status is not None
            }
            _capped = {
                cat: st.raw_status.value if st.raw_status else ""
                for cat, st in v2_scoring.slot_status.items()
                if st.guard_codes
            }
            if _shadow or _capped:
                _logger.info(
                    "slot_layer_gate period=%s capped=%s shadow_local_adverse=%s",
                    start, _capped, _shadow,
                )
        if v2_scoring is not None and v2_scoring.narrative_eligible:
            hierarchy_lines += render_v2_slot_status(v2_scoring)
    slots = [
        PeriodFortuneSlot(
            name=f.key.removeprefix("slot:"),
            score=f.score,
            summary=f.summary,
        )
        for f in ctx.findings
    ]
    return PeriodFortune(
        fortune_type=fortune_type,
        period_label=label,
        ganji=pillar.ganji,
        solar_month_note=solar_month_note,
        solar_month_user_note=solar_month_user_note,
        pillar_line=grounding["pillar_line"],
        luck_label=pillar.luck_label,
        luck_summary=pillar.luck_summary,
        # 계층형 ON이면 관계는 hierarchy_lines 하나만 쓴다(중복 삽입 금지).
        relation_lines=[] if hierarchy_lines else grounding["relation_lines"],
        sinsal_lines=grounding["sinsal_lines"],
        gongmang=grounding["gongmang"],
        slots=slots,
        relation_semantics=relation_semantics,
        hierarchy_lines=hierarchy_lines,
        hierarchy_appendix=hierarchy_appendix,
        luck_hierarchy=hierarchy,
        pattern_change_lines=_period_pattern_change_lines(
            composites, _TARGET_LEVEL[fortune_type], start, fortune_type,
        ),
        dohwa_text_keys=list(grounding.get("dohwa_text_keys", [])),
        environment_lines=environment_lines,
        simple_reading_line=simple_reading_line,
        simple_condition_lines=simple_condition_lines,
        stack_ganji=stack_ganji,
    )


def _simple_condition_lines(chart: ManseV2Result, year_ganji: str) -> list[str]:
    """단식 조건 줄(docs/17 §31-4) — 이 명식이 가진 조건(신강약·과다 오행)에 해당하는 문장만.

    판정은 전부 엔진 값이다: 신강약 `force_analysis.strength.band`, 과다 오행
    `five_elements.excessive_elements`, 용희기구한 `favorability_map`. 문장은 사전
    (`simple_layer.year_cond`) 원문이며 점수·판정에 관여하지 않는다. 일간·간지·세력 분석이 없으면
    빈 목록(기능 차단 금지). 출생시간 미상으로 신강약이 12시진 후보 사이에서 갈리면 신강약 항목을
    싣지 않는다(불완전 정보는 확정이 아니다 — 2026-10-06 원칙).

    Args:
        chart: 대상 명식 계산 결과.
        year_ganji: 대상 연도의 세운 간지(예: '丁未').
    """
    from saju_engines.event_scoring import favorability_map as _fav_map
    from saju_engines.simple_reading import year_condition_hits
    from saju_shared_types.enums import Branch as _Branch
    from saju_shared_types.enums import Stem as _Stem

    if chart.pillars is None or chart.force_analysis is None or len(year_ganji) < 2:
        return []
    try:
        dm = _Stem(chart.pillars.day_master)
        stem, branch = _Stem(year_ganji[0]), _Branch(year_ganji[1])
    except ValueError:
        return []
    fa = chart.force_analysis
    hu = getattr(chart, "hour_unknown", None)
    band_known = hu is None or not hu.is_unconfirmed("strength_band")
    return year_condition_hits(
        dm, stem, branch,
        band=str(fa.strength.band) if band_known else "",
        excessive_elements=list(fa.five_elements.excessive_elements),
        roles=_fav_map(chart),
        # 건강 부위 문장(§45-3)에서 여성 질환 부위를 뺄지 — 성별을 모르면 전부 싣는다.
        male=str((chart.input_summary or {}).get("gender", "")).lower() in ("m", "male"),
    )


def _period_stack_ganji(composites, target_level, target_key, pillar) -> dict[str, str]:
    """이번 기간 운 스택 {층위 라벨: 간지} — 대상 기간 composite 의 parent_context + 자기 간지.

    `_period_relation_semantics` 와 같은 범위(질문과 무관한 연도 간지 혼입 금지).
    """
    from saju_shared_types.precompute import CompositeLevel

    own_label = {
        CompositeLevel.DAY: "일진", CompositeLevel.MONTH: "월운", CompositeLevel.YEAR: "세운",
    }.get(target_level, "운")
    out: dict[str, str] = {}
    target = next(
        (c for c in composites if c.level is target_level and c.period_key == target_key), None,
    )
    if target is not None:
        parent = target.parent_context
        for label, g in (("대운", parent.daewoon), ("세운", parent.year), ("월운", parent.month)):
            if g and len(g) >= 2:
                out[label] = g
    if len(pillar.ganji) >= 2:
        out[own_label] = pillar.ganji
    return out


#: 기간 창 구조 블록을 싣는 최대 달 수·해 수(그보다 긴 창은 층별 줄이 표를 밀어낸다).
_WINDOW_STRUCTURE_MAX_MONTHS = 12
_WINDOW_STRUCTURE_MAX_YEARS = 12
#: 질문이 신살을 묻는가 — 이때만 기간별 운 신살 줄을 더한다(신살은 보조 참고라 평소엔 싣지 않는다).
_SINSAL_ASK_RE = re.compile(r"신살|귀인|도화|역마|화개|공망|살\s*(?:이|은|의)?\s*(?:발동|들어|있)")
_SINSAL_POLARITY_KO: tuple[tuple[str, str], ...] = (
    ("positive", "도움"), ("caution", "주의"), ("neutral", "중립"),
)


def _luck_sinsal_groups(pillar) -> str:
    """운 기둥의 신살을 도움/주의/중립으로 묶은 한 줄(없으면 '해당 없음').

    도움이 되는 것만 고르지 않는다 — 주의 신살도 함께 싣는다.
    """
    groups = [
        f"{ko} — " + "·".join(s.name for s in pillar.luck_sinsal if s.polarity == pol)
        for pol, ko in _SINSAL_POLARITY_KO
        if any(s.polarity == pol for s in pillar.luck_sinsal)
    ]
    return " / ".join(groups) or "해당 없음"


def _re_sewoon_year(label: str) -> int | None:
    """기간 라벨('YYYY'·'YYYY-MM'·'YYYY-MM-DD')이 속한 세운 해(절기년) — 읽지 못하면 None."""
    from saju_manse_analysis.luck.luck_calendar import sewoon_year_of

    from saju_engines.employment_history import luck_month_label

    if len(label) == 10:  # 일 라벨은 양력 날짜 — 그 날이 드는 절기월 라벨로 바꿔서 넘긴다
        try:
            label = luck_month_label(date.fromisoformat(label))
        except ValueError:
            return None
    elif len(label) not in (4, 7):  # 대운 창('YYYY~YYYY') 등은 세운 해가 아니다
        return None
    return sewoon_year_of(label)


def _target_year_month_candidates(
    scored: Sequence[EventCandidate],
    target_year: int,
    existing: Sequence[EventCandidate],
    *,
    start: str | None,
    end: str | None,
    exclusions: Sequence[TimeExclusion] = (),
) -> list[EventCandidate]:
    """연도를 명시한 질문에서 그 해 달별 점수 가운데 후보 목록에 더할 달 후보.

    연도 명시 갈래는 그 해의 월운을 따로 계산해 점수화하지만(`scored`), 그 결과를 월별 요약 표에만
    쓰고 후보 목록에는 넣지 않았다. 기본 월운은 올해 세운의 열두 달(올해 2월 ~ 다음 해 1월)뿐이라
    다음 해를 물으면 다음 해 1월 한 달만 달 후보로 남았다. 12개월 창 갈래는 창 안의 달 후보를
    목록에 넣는다 — 같은 처리를 이 갈래에도 한다.

    Args:
        scored: 대상 연도의 월운으로 점수화한 후보.
        target_year: 질문이 가리키는 달력 연도.
        existing: 이미 목록에 있는 후보(같은 사건·같은 달은 다시 넣지 않는다).
        start: 질문 기간의 시작 라벨(없으면 그 해 전체).
        end: 질문 기간의 끝 라벨.
        exclusions: 대화에서 배제된 기간 — 있으면 그 기간의 달은 넣지 않는다.

    Returns:
        그 해의 달 후보 가운데 질문 기간 안에 들고 목록에 없던 것.
    """
    from saju_engines.context_reducer import in_question_range

    prefix = f"{target_year}-"
    seen = {(c.event_key, c.period) for c in existing}
    added = [
        c
        for c in scored
        if len(c.period) == 7
        and c.period.startswith(prefix)
        and (c.event_key, c.period) not in seen
        and in_question_range(c.period, start, end)
    ]
    if exclusions and added:
        added = _drop_excluded_candidates(added, list(exclusions))
    return added


def _real_estate_month_labels(tr: TimeRange | None, tz: str) -> list[str]:
    """부동산 매매 결 블록의 월운 한정 라벨 — 질문이 달·날을 짚었을 때만(아니면 빈 목록).

    달 단위 질문은 시작 달~끝 달의 라벨을, 날 단위 질문은 그 날이 드는 절기월 라벨을 돌려준다.
    """
    if tr is None or not tr.start:
        return []
    if tr.granularity is Granularity.DAY and len(tr.start) == 10:
        try:
            return [_current_luck_month(date.fromisoformat(tr.start), tz)]
        except ValueError:
            return []
    if tr.granularity is Granularity.MONTH and len(tr.start) >= 7:
        end = tr.end if tr.end and len(tr.end) >= 7 else tr.start
        try:
            y1, m1, y2, m2 = int(tr.start[:4]), int(tr.start[5:7]), int(end[:4]), int(end[5:7])
        except ValueError:
            return []
        count = (y2 - y1) * 12 + (m2 - m1) + 1
        return _rolling_months(y1, m1, count) if 1 <= count <= 24 else []
    return []


_INVEST_ADVICE_HEADER = "[투자 매수 시점 참고"


def _is_real_estate_purchase_question(question: str) -> bool:
    """부동산 매수·장만 질문인가 — 파서와 같은 판별(매물 명사 + 매수 동사, 거주 '살다' 제외)."""
    from saju_engines.query_parser import is_real_estate_purchase

    return is_real_estate_purchase(question)


def _investment_month_advice(birth: BirthInput, today: date) -> list[str]:
    """투자 질문용 조언 줄 — 지금 절기월부터 12개 절기월의 월운 간지로 만든다(없으면 빈 목록)."""
    from saju_engines.employment_history import luck_month_label
    from saju_engines.wealth_lecture import investment_month_advice_lines

    now = luck_month_label(today)
    labels = _rolling_months(int(now[:4]), int(now[5:7]), 12)
    wanted = set(labels)
    return investment_month_advice_lines([
        (m.label, str(m.ganji)) for m in _luck_months_covering(birth, labels)
        if m.label in wanted
    ])


def _season_fortune_block(birth: BirthInput, chart, labels: list[str]) -> list[str]:
    """계절 길흉 구간 참고 블록 — 질문 기간의 해·달(상한은 season_fortune 이 정한다)."""
    from saju_engines.season_fortune import season_fortune_lines

    if chart.pillars is None or chart.pillars.month is None:
        return []
    month_labels = sorted({lb for lb in labels if len(lb) == 7})
    wanted = set(month_labels)
    months = [
        (m.label, str(m.ganji)) for m in _luck_months_covering(birth, month_labels)
        if m.label in wanted
    ] if month_labels else []
    years = sorted({int(lb[:4]) for lb in labels if len(lb) == 4 and lb.isdigit()})
    if not years and month_labels:
        years = sorted({_luck_year_for_label(lb) for lb in month_labels})
    return season_fortune_lines(str(chart.pillars.month.branch), years, months)


def _role_block_luck_ganji(
    birth: BirthInput, chart, labels: list[str],
) -> tuple[dict[int, str], dict[str, str]] | None:
    """역할 블록 계열이 함께 쓰는 운 글자 — (연도 → 세운 간지, 절기월 라벨 → 월운 간지).

    '원국 구조 × 운에서 온 글자' 블록과 운 층 사이의 천간 극 블록이 같은 글자를 읽도록 한 곳에서
    모은다. 달은 질문한 달이 상한(`ROLE_BLOCK_MAX_MONTHS`) 이하일 때만 월운 간지를 조회한다.

    Returns:
        운 표가 없으면 None.
    """
    from saju_engines.luck_structure_tags import ROLE_BLOCK_MAX_MONTHS

    lc = chart.luck_cycles
    if lc is None:
        return None
    sewoon = {
        int(p.label[:4]): p.ganji
        for d in lc.daewoon_table for p in (getattr(d, "sewoon", None) or [])
        if p.label[:4].isdigit()
    }
    month_labels = sorted({lb for lb in labels if len(lb) == 7})
    month_ganji: dict[str, str] = {}
    if 0 < len(month_labels) <= ROLE_BLOCK_MAX_MONTHS:
        for y in sorted({int(lb[:4]) - (1 if lb[5:7] == "01" else 0) for lb in month_labels}):
            month_ganji.update({m.label[:7]: m.ganji for m in luck_months(birth, y)})
    return sewoon, month_ganji


def _natal_luck_role_lines(birth: BirthInput, chart, labels: list[str]) -> list[str]:
    """'원국 구조 × 운에서 온 글자' 줄(헤더 포함) — 엔진 블록 함수에 운 글자를 넘긴다.

    같은 십성이라도 명식마다 역할이 다르므로(2026-11-18 데굴님 "원국의 구조는 이러한데 운에서 이런
    십성들이 옴으로 인해서 이런식의 결과"), 운 글자의 역할·원국 대비 위치·구조 변화를 대운 → 세운 →
    월운 순으로 싣는다. 달 줄은 질문한 달이 상한 이하일 때만 월운 간지를 조회한다. 서술 전용.
    """
    from saju_engines.luck_structure_tags import natal_luck_role_lines
    from saju_engines.pattern_transit import daewoon_ganji_by_year
    from saju_engines.structure_patterns import detect_structure_patterns

    ganji = _role_block_luck_ganji(birth, chart, labels)
    if ganji is None:
        return []
    sewoon, month_ganji = ganji
    return natal_luck_role_lines(
        chart, detect_structure_patterns(chart),
        daewoon_by_year=daewoon_ganji_by_year(chart), sewoon_by_year=sewoon,
        month_ganji=month_ganji, labels=labels,
    )


def _luck_layer_stem_control_lines(birth: BirthInput, chart, labels: list[str]) -> list[str]:
    """운 층 사이의 천간 극 줄(헤더 포함) — 대운·세운·월운 천간이 서로 극하는 관계(2026-12-29).

    극을 받는 글자가 이 명식에서 맡은 역할로 그 해·그 달의 방향 문장을 붙인다(문헌 근거
    doc/v2_2/LUCK_LAYER_LITERATURE_20261229.md §3-2). '원국 구조 × 운' 블록과 같은 운 글자·같은
    상한을 쓴다. 서술 전용 — 점수·사건 선별 불변.
    """
    from saju_engines.luck_layer_stem_control import luck_layer_stem_control_lines
    from saju_engines.pattern_transit import daewoon_ganji_by_year
    from saju_engines.structure_patterns import detect_structure_patterns

    ganji = _role_block_luck_ganji(birth, chart, labels)
    if ganji is None:
        return []
    sewoon, month_ganji = ganji
    return luck_layer_stem_control_lines(
        chart, detect_structure_patterns(chart),
        daewoon_by_year=daewoon_ganji_by_year(chart), sewoon_by_year=sewoon,
        month_ganji=month_ganji, labels=labels,
    )


def _entry_season_tenure_line(chart, candidates: list[LlmEventCandidate]) -> str | None:
    """계절로 본 재직 기간 가능성 줄 — 입사·이직 후보 달의 계절 등급이 양 끝일 때만(2026-11-18).

    입사 성사가 아니라 그 자리의 재직 기간 쪽 가능성이다. 재직 기간 줄·계절 줄 플래그가 모두
    켜져 있고 월주가 있을 때만. 달 단위 후보가 없으면 None(질문 기간으로 넓히지 않는다).
    """
    from saju_engines.season_fortune import entry_season_tenure_line

    if not (
        period_v2_config.ENTRY_TENURE_NOTE_ENABLED
        and period_v2_config.SEASON_FORTUNE_LINE_ENABLED
    ):
        return None
    if chart.pillars is None or chart.pillars.month is None:
        return None
    periods = [
        c.period for c in candidates
        if c.event_key in _ENTRY_CHANNEL_KEYS and len(c.period) == 7
    ]
    return entry_season_tenure_line(str(chart.pillars.month.branch), periods)


def _entry_tenure_line(
    chart, candidates: list[LlmEventCandidate], time_range=None,
) -> str | None:
    """입사 뒤 재직 기간 가능성 줄 — 입사 시점 후보 해의 세운에 용신 군 글자가 오는가(2026-11-18).

    데굴님 "이 시점 입사의 경우 장기 재직할 수도 있다 정도의 뉘앙스로 사용자에게 제공". 입사·이직
    후보(연·월)의 기간을 보고, 후보가 없으면 질문이 가리킨 기간(`time_range`)의 해를 본다 — 기간이
    없거나 상한(`ENTRY_TENURE_MAX_YEARS`)보다 길면 None. 서술 전용(점수·두 칸 배정 불변).
    """
    from saju_engines.luck_structure_tags import (
        ENTRY_TENURE_MAX_YEARS,
        entry_tenure_possibility_line,
    )
    from saju_engines.pattern_transit import daewoon_ganji_by_year
    from saju_engines.structure_patterns import detect_structure_patterns

    if not period_v2_config.ENTRY_TENURE_NOTE_ENABLED:
        return None
    periods = sorted({
        c.period for c in candidates
        if c.event_key in _ENTRY_CHANNEL_KEYS and len(c.period) in (4, 7)
    })
    if not periods:
        start = getattr(time_range, "start", None) or ""
        end = getattr(time_range, "end", None) or ""
        if start[:4].isdigit() and end[:4].isdigit():
            span = range(int(start[:4]), int(end[:4]) + 1)
            if 0 < len(span) <= ENTRY_TENURE_MAX_YEARS:
                periods = [str(y) for y in span]
    lc = chart.luck_cycles
    if not periods or lc is None:
        return None
    sewoon = {
        int(p.label[:4]): p.ganji
        for d in lc.daewoon_table for p in (getattr(d, "sewoon", None) or [])
        if p.label[:4].isdigit()
    }
    return entry_tenure_possibility_line(
        chart, detect_structure_patterns(chart),
        daewoon_by_year=daewoon_ganji_by_year(chart), sewoon_by_year=sewoon,
        periods=periods,
    )


_STAGE_MOTION_HEADER = "[대운 활동 방향"
#: 날짜 범위 질문에 대운 활동 방향 블록을 싣는 최소 길이(일) — 하루·한 주 질문에는 싣지 않는다.
_STAGE_MOTION_MIN_DAYS = 28


def _stage_motion_window(
    time_range: object, today: date, wants_daewoon_frame: bool,
) -> tuple[int, int] | None:
    """대운 활동 방향 블록의 창(시작 해, 끝 해) — 실을 질문이 아니면 None.

    달·해 단위 시점이나 한 달 이상의 날짜 범위가 있으면 그 해 범위, 시점이 없거나 하루·한 주
    질문이어도 대운을 묻는 질문이면 올해를 창으로 쓴다. 시점 없는 원국 질문에는 싣지 않는다
    ('원국 구조 × 운' 블록과 같은 방침 — 원국 풀이에 운 이야기를 섞지 않는다).

    Args:
        time_range: 질문의 시점 범위(`TimeRange`, 없으면 None).
        today: 기준일.
        wants_daewoon_frame: 대운 틀로 답하는 질문인가.
    """
    start = str(getattr(time_range, "start", None) or "")
    end = str(getattr(time_range, "end", None) or start)
    if start[:4].isdigit() and end[:4].isdigit():
        coarse = len(start) in (4, 7) or len(end) in (4, 7)
        if not coarse:
            try:
                span_days = (date.fromisoformat(end[:10]) - date.fromisoformat(start[:10])).days
            except ValueError:
                span_days = 0
            coarse = span_days >= _STAGE_MOTION_MIN_DAYS
        if coarse and int(end[:4]) >= int(start[:4]):
            return int(start[:4]), int(end[:4])
    if wants_daewoon_frame:
        return today.year, today.year
    return None


def _execution_years(time_range: object) -> list[int] | None:
    """실행 흐름 블록의 지금 운 줄이 볼 세운 해 — 질문에 시점이 없으면 None(올해와 내년을 본다).

    Args:
        time_range: 질문의 시점 범위(`TimeRange`, 없으면 None). 시작·끝의 해 사이를 모두 싣는다
            (상한은 엔진이 건다).
    """
    start = str(getattr(time_range, "start", None) or "")
    end = str(getattr(time_range, "end", None) or start)
    if not (start[:4].isdigit() and end[:4].isdigit()) or int(end[:4]) < int(start[:4]):
        return None
    return list(range(int(start[:4]), int(end[:4]) + 1))


def _stem_pair_luck_lines(
    birth: BirthInput, chart, labels: list[str], question: str,
    domain: str | None, event_key: str | None,
) -> list[str]:
    """글자 물상의 운 적용 줄(헤더 포함) — 기간의 운 글자가 일간과 만나 서는 그림(2026-12-29).

    데굴님 "운에 의해서 강화되고 해소되는 것도 반영되는거지?" — 운 천간·운 지지의 본기가 일간과
    만나 서는 칸과, 원국 칸이 운 글자와 합·충으로 묶이는 변화를 대운 → 세운 → 월운 순으로 싣는다.
    글자 물상을 물은 질문과 종합 영역 질문에는 전체 칸, 주제 질문에는 그 주제 십성의 칸만(원국
    블록과 같은 주제 표, 관계 영역 = 성별의 배우자성 군). 달 줄은 질문한 달이 상한 이하일 때만
    월운 간지를 조회한다. 서술 전용.
    """
    from saju_engines.luck_structure_tags import ROLE_BLOCK_MAX_MONTHS
    from saju_engines.pattern_transit import daewoon_ganji_by_year
    from saju_engines.stem_pair_image import stem_pair_luck_lines
    from saju_engines.ten_god_element import topic_groups

    lc = chart.luck_cycles
    if lc is None:
        return []
    groups: tuple[str, ...] | None = None
    if stem_pair_ask(question) is None and domain not in (None, Domain.GENERAL.value):
        if domain == Domain.RELATIONSHIP.value:
            spouse = {"male": "재성", "female": "관성"}.get(
                str((chart.input_summary or {}).get("gender") or "")
            )
            groups = (spouse,) if spouse else None
        else:
            groups = topic_groups(domain, event_key)
        if not groups:
            return []  # 주제 십성이 정해지지 않는 분야(건강·이사 등)에는 싣지 않는다
    sewoon = {
        int(p.label[:4]): p.ganji
        for d in lc.daewoon_table for p in (getattr(d, "sewoon", None) or [])
        if p.label[:4].isdigit()
    }
    month_labels = sorted({lb for lb in labels if len(lb) == 7})
    month_ganji: dict[str, str] = {}
    if 0 < len(month_labels) <= ROLE_BLOCK_MAX_MONTHS:
        for y in sorted({int(lb[:4]) - (1 if lb[5:7] == "01" else 0) for lb in month_labels}):
            month_ganji.update({m.label[:7]: m.ganji for m in luck_months(birth, y)})
    return stem_pair_luck_lines(
        chart, daewoon_by_year=daewoon_ganji_by_year(chart), sewoon_by_year=sewoon,
        month_ganji=month_ganji, labels=labels, groups=groups,
    )


def _window_structure_block(
    birth: BirthInput, overview, question: str, time_range=None, today: date | None = None,
    *, domain: str | None = None, event_key: str | None = None,
    favorability: dict[str, str] | None = None,
) -> str | None:
    """기간 질문에 싣는 '운에서 서는 구조'·'창고(입고·개고)'(+ 신살을 물으면 운 신살) 블록.

    기간 운세 블록(단일 연·월·일)에는 `[구조 변화]` 줄이 실리지만, 월별·연도별 요약으로 답하는
    기간 질문에는 운 적용 구조 상태가 전혀 실리지 않았다 — "도움되는 신살의 발동이나 구조는 없어?"
    에 원국 신살·원국 구조와 방위표만으로 답하던 결함(2026-11-13 데굴님 실답). 만세력 '구조 배합
    흐름'과 같은 타임라인(`pattern_timeline`)을 읽어 그대로 옮긴다(재판정 없음, 길흉 아님).
    월 단위 행은 월운 줄로, 연 단위 행은 세운 줄로 싣는다(데굴님 "여러 해는 세운 단위로").

    창고 블록(`storage_gates.storage_gate_block`)은 같은 타임라인으로 만들되, 단일 기간 질문이나
    시점이 없는 질문에도 싣는다 — 단일 달·해는 그 기간, 시점이 없으면 올해(대운·세운 층)를 본다.

    Args:
        birth: 대상 출생 정보(단일 대상 질문만).
        overview: 요약 표의 행(`MonthOverviewRow` 목록) — 기간 라벨(YYYY-MM 또는 YYYY)만 쓴다.
        question: 질문 원문(신살을 묻는지 판별).
        time_range: 질문의 시점 범위(`TimeRange`). 여러 해에 걸치면 그 해들을 세운 줄로 싣는다 —
            여러 해 질문도 요약 표는 앞 12~13개월만 월 단위라, 표의 행만 보면 뒤 해가 빠진다.
        today: 기준일 — 시점이 없는 질문의 창고 블록이 올해를 보는 데 쓴다.
        domain: 질문 영역 값 — 글자 물상의 운 적용 줄이 주제 십성의 칸만 고르는 데 쓴다.
        event_key: 의도 사건 키(사업 사건이면 재성·식상 칸).
        favorability: 사용자가 검증으로 확정한 용신의 오행 → 역할 매핑(없으면 엔진 판정) — 조후
            물상 줄이 덜어 주는 글자의 역할을 적는 데 쓴다.

    Returns:
        블록 문자열. 실을 내용이 없거나 시주 미상·산출 불가면 None. 달·해가 상한(12)을 넘으면
        앞에서부터 상한까지만 싣는다.
    """
    from saju_engines.pattern_transit import window_structure_lines
    from saju_engines.storage_gates import storage_gate_block

    month_labels = [r.period for r in (overview or []) if len(r.period) == 7]
    year_labels = [r.period for r in (overview or []) if len(r.period) == 4]
    start = getattr(time_range, "start", None) or ""
    end = getattr(time_range, "end", None) or ""
    if start[:4].isdigit() and end[:4].isdigit():
        # 범위가 12개월을 넘을 때만 해 단위로 본다 — "11월부터 1월까지"처럼 해를 걸친 짧은 범위에
        # 다음 해 세운 줄을 붙이면 질문 밖의 해를 끌어온다.
        s_month = int(start[5:7]) if start[5:7].isdigit() else 1
        e_month = int(end[5:7]) if end[5:7].isdigit() else 12
        span_months = (int(end[:4]) - int(start[:4])) * 12 + (e_month - s_month) + 1
        if span_months > 12:
            year_labels += [
                str(y) for y in range(int(start[:4]), int(end[:4]) + 1)
                if str(y) not in year_labels
            ]
    month_labels = month_labels[:_WINDOW_STRUCTURE_MAX_MONTHS]
    year_labels = sorted(set(year_labels))[:_WINDOW_STRUCTURE_MAX_YEARS]
    windowed = bool(month_labels or year_labels)  # 요약 표·여러 해 범위가 있는 기간 질문인가
    if not windowed:
        # 창고 블록 전용 기간 — 단일 달·해 질문은 그 기간, 시점이 없으면 올해.
        if start and start == end and len(start) in (4, 7):
            (month_labels if len(start) == 7 else year_labels).append(start)
        elif today is not None and not start:
            year_labels.append(str(today.year))
    if not month_labels and not year_labels:
        return None
    labels = [*month_labels, *year_labels]
    # 절기월 라벨은 그 해 타임라인(2월~이듬해 1월)에 속한다 — 1월 라벨은 앞 해 타임라인.
    month_years = {int(lb[:4]) - (1 if lb[5:7] == "01" else 0) for lb in month_labels}
    years = sorted(month_years | {int(lb) for lb in year_labels})
    try:
        # 월운 줄이 필요한 해만 월 12층을 계산하고, 세운 줄만 필요한 해는 대운·세운 층만 낸다.
        timelines = [
            pattern_timeline(birth, y, include_months=y in month_years) for y in years
        ]
        chart = calculate(birth)
    except ValueError:
        return None
    span = f"{min(labels)}–{max(labels)}" if len(labels) > 1 else labels[0]
    out: list[str] = []
    lines = window_structure_lines(timelines, labels) if windowed else []
    if lines:
        out += [
            f"[운에서 서는 구조 — {span}, 엔진 판정(구조 작동의 변화이며 길흉이 아님)] "
            "운에서 서거나 달라지는 구조를 말할 때는 아래 항목만 쓴다 — 여기 없는 구조를 운에서 "
            "성립했다고 말하지 말 것. 구조 이름은 합격·성사 확정이 아니라 그 기간의 작동 방식 "
            "설명이며, '변동 없음'인 층은 새로 서는 구조가 없다고 그대로 말할 것. 원국에 원래 있는 "
            "구조([구조 패턴])와 운에서 선 구조를 구분해 서술할 것. 도움이 되는 변화만 고르지 말고 "
            "부담이 되는 변화(예: 재다신약 강화)도 같은 비중으로 다룰 것. 층의 크기를 지킬 것 — "
            "대운 줄이 가장 큰 배경 흐름이다. 여러 해를 볼 때는 먼저 대운의 구조 상태로 큰 흐름을 "
            "밝히고, 세운은 그 배경 위에서 해마다 달라지는 점으로, 월운은 그 해 안의 짧은 변화로 "
            "서술한다. 기간 안에서 대운이 바뀌면 그 해를 배경이 바뀌는 지점으로 짚을 것. 세운·월운 "
            "줄의 '발동'·'차단'은 그 해·그 달에만 나타나는 작동이다 — 그 줄을 두고 명식의 구조가 "
            "새로 섰다거나 없어졌다고 말하지 말 것.",
            *lines,
        ]
    # 창고(입고·개고) — 원국 창고 상태 + 이 기간의 개고·입고(2026-11-13 데굴님 승인).
    out += storage_gate_block(chart, timelines, labels)
    # 원국 구조 × 운에서 온 글자(2026-11-18) — 시점이 있는 질문(기간·단일 달·해)에만. 시점 없는
    # 질문에 올해를 끌어와 원국 풀이에 운 얘기를 섞지 않는다.
    if period_v2_config.NATAL_LUCK_ROLE_BLOCK_ENABLED and (windowed or start):
        out += _natal_luck_role_lines(birth, chart, labels)
    # 대운이 원국과 이루는 충·형(2026-12-29) — 기간 층(연·월·일)의 관계 블록에는 대운 글자가 원국
    # 글자와만 이루는 충·형·삼형 완성이 없다. 그 대운 10년의 배경으로 따로 싣는다(시점이 있는 질문).
    if period_v2_config.DAEWOON_NATAL_RELATION_BLOCK_ENABLED and (windowed or start):
        from saju_engines.daewoon_natal_relations import daewoon_natal_relation_lines
        from saju_engines.pattern_transit import daewoon_ganji_by_year

        out += daewoon_natal_relation_lines(
            chart, daewoon_by_year=daewoon_ganji_by_year(chart), labels=labels,
        )
    # 운 층 사이의 천간 극(2026-12-29) — 대운과 세운, 세운·대운과 월운의 천간이 서로 극하는 관계와
    # 극을 받는 글자의 역할로 본 방향. 운끼리의 합·충은 다른 블록에 있고 천간 극만 여기 싣는다.
    if period_v2_config.LUCK_LAYER_STEM_CONTROL_BLOCK_ENABLED and (windowed or start):
        out += _luck_layer_stem_control_lines(birth, chart, labels)
    # 글자 물상의 운 적용(2026-12-29) — 시점이 있는 질문에만. 대운 글자는 그 10년 동안 원국 글자처럼
    # 함께 서는 판, 세운·월운 글자는 그 판 위에서 스치는 그림으로 층을 나눠 싣는다.
    if period_v2_config.STEM_PAIR_IMAGE_LAYER_ENABLED and (windowed or start):
        out += _stem_pair_luck_lines(birth, chart, labels, question, domain, event_key)
    # 계절로 보는 길흉 구간(2026-11-18 데굴님 제공 규칙) — 시점이 있는 질문에만, 참고 줄.
    if period_v2_config.SEASON_FORTUNE_LINE_ENABLED and (windowed or start):
        out += _season_fortune_block(birth, chart, labels)
    # 조후 물상(2027-01-02 데굴님 "물상풀이시 … 화가 들어와 수를 말려줘서 운이 트인다 같은 풀이") —
    # 시점이 있는 질문에만. 원국의 한난·조습 축이 섰을 때 그 기간의 대운·세운 글자가 치우침을
    # 덜어 주는지 더하는지를 싣는다(서술 전용 — 점수·쪽 분류 불변).
    if period_v2_config.CLIMATE_IMAGE_ENABLED and (windowed or start):
        out += climate_image_block(
            chart, [(lb, "") for lb in labels], favorability=favorability,
        )
    if windowed and _SINSAL_ASK_RE.search(question):
        sinsal_lines: list[str] = []
        for y in sorted(month_years):
            sinsal_lines += [
                f"월운 {m.label} {m.ganji} 신살: {_luck_sinsal_groups(m)}"
                for m in luck_months(birth, y) if m.label in month_labels
            ]
        if year_labels:
            sinsal_lines += [
                f"세운 {p.label}년 {p.ganji} 신살: {_luck_sinsal_groups(p)}"
                for p in luck_years(birth, [int(lb) for lb in year_labels])
            ]
        if sinsal_lines:
            out.append(
                f"[운 신살 — {span}, 엔진 판정(보조 참고)] 이 기간에 운에서 들어오는 신살이다 — "
                "원국에 원래 있는 신살과 구분해 '이 달(해)에 들어오는 신살'로 말하고, 신살만으로 "
                "사건·길흉을 단정하지 말 것. 여기 없는 신살을 운에서 들어왔다고 말하지 말 것. "
                "'도움'만 고르지 말고 '주의' 신살도 함께 알릴 것."
            )
            out += sinsal_lines
    return "\n".join(out) if out else None


def _period_pattern_change_lines(composites, target_level, target_key, fortune_type) -> list[str]:
    """이번 기간 composite 의 운 적용 구조 상태 줄(F8-P1).

    일진 질문은 그 달(월운 층) 상태를 쓴다.
    """
    from saju_engines.pattern_transit import pattern_change_lines
    from saju_shared_types.precompute import CompositeLevel

    level, key = target_level, target_key
    if fortune_type == "daily":
        level, key = CompositeLevel.MONTH, target_key[:7]
    target = next((c for c in composites if c.level == level and c.period_key == key), None)
    if target is None or not target.pattern_states:
        return []
    return pattern_change_lines(target.pattern_states, level.value)


def _period_relation_semantics(chart, composites, target_level, target_key, pillar) -> list:
    """이번 기간의 운 스택이 관여한 합의 구조화 의미(P0).

    운 스택은 **대상 기간 composite 하나**의 `parent_context`(대운·세운·월운)와 그 기간
    간지로 한정한다 — 사전계산 결과를 그대로 쓰되(절대원칙 9), composite 목록 전체를
    훑으면 질문과 무관한 연도(예: 2024 甲辰·2031 辛亥)의 간지까지 스택에 섞여
    `甲己合`·`丙辛合` 같은 허위 관계가 만들어진다.

    Args:
        chart: 만세 결과.
        composites: 이 기간에 대해 빌드된 LuckComposite 목록.
        target_level: 대상 기간의 CompositeLevel(일=DAY / 월=MONTH / 연=YEAR).
        target_key: 대상 기간 키('2026-07-27' / '2026-07' / '2026').
        pillar: 해당 기간 LuckPillar(일진/월운/세운).

    Returns:
        운 관여 합의 RelationSemantics 목록. 두 플래그가 모두 꺼져 있으면 빈 리스트.
    """
    if not (period_v2_config.RELATION_SEMANTIC_PATCH_ENABLED
            or period_v2_config.PERIOD_HIERARCHY_ENABLED):
        return []
    target = next(
        (c for c in composites
         if c.level is target_level and c.period_key == target_key),
        None,
    )
    ganji_set: list[str] = [pillar.ganji]
    if target is not None:
        parent = target.parent_context
        ganji_set += [g for g in (parent.daewoon, parent.year, parent.month) if g]
    unique = [g for g in dict.fromkeys(ganji_set) if len(g) >= 2]
    semantics = collect_luck_relation_semantics(
        chart, [g[0] for g in unique], [g[1] for g in unique]
    )
    # 운 관계 상태 shadow (P1-b2) — 플래그 OFF 가 기본이고, ON 이어도 반환값에 손대지 않는다.
    # 실패해도 위 semantics 는 그대로 나간다.
    _build_relation_state_shadow(chart, target, target_key)
    return semantics


def _build_relation_state_shadow(chart, target, target_key: str) -> None:
    """운 관계 상태 체인을 shadow 로 조립한다. **반환값도 응답도 바꾸지 않는다.**

    플래그가 꺼져 있으면 wrapper 가 즉시 None 을 돌려주므로 노드 생성조차 하지 않는다.
    조립이 실패해도 예외를 밖으로 내보내지 않는다 — shadow 가 생산 요청을 실패시키면 안 된다.
    """
    if not should_build_relation_state_chain():
        return
    if chart.pillars is None or target is None:
        return
    # 지역 import — OFF 경로에서는 import 비용도 들지 않는다(모듈 상단 관례와 동일).
    from saju_manse_analysis.relations.hap_modes import resolve_branch_hap

    from saju_engines.event_scoring import favorability_map

    parent = target.parent_context
    daewoon = parent.daewoon[1] if parent.daewoon and len(parent.daewoon) >= 2 else None
    sewoon = parent.year[1] if parent.year and len(parent.year) >= 2 else None
    pillars = chart.pillars
    natal = [
        (pos, getattr(pillars, pos).branch)
        for pos in ("year", "month", "day", "hour")
        if getattr(pillars, pos, None) is not None
    ]

    def _call(luck_branches=None):
        return resolve_branch_hap(
            pillars, favorability=favorability_map(chart),
            luck_branches=list(luck_branches or []),
        )

    relation_state_chain_shadow(
        natal_branches=natal, daewoon_branch=daewoon, sewoon_branch=sewoon,
        resolve_branch_hap=_call,
        period_keys={"natal": "natal", "daewoon": parent.daewoon or "daewoon",
                     "sewoon": target_key},
    )


def _next_month_label(d: date) -> str:
    """주어진 날짜 다음 달을 'YYYY년 M월' 형태로 — 택일 한 달 윈도우 재질문 예시용."""
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return f"{y}년 {m}월"


def _date_scan_window(intent: IntentJson, today: date) -> tuple[date, date, bool]:
    """택일 탐색 창 — (시작일, 종료일, 요청이 창보다 넓은가). 단일·그룹 택일 공용.

    택일은 한 번에 약 한 달만 탐색하고, 요청이 그보다 넓거나 개방형('이후')이면 끝을 한 달로
    캡한다(2026-06-16) — 세 번째 값이 True 면 호출부가 안내문을 덧붙인다.
    """
    tr = intent.time_range
    start_label = tr.start if tr else None
    end_label = tr.end if tr else None

    # 시작일: 일 단위(YYYY-MM-DD) > 월 단위(YYYY-MM, 1일) > 무시점(오늘). 과거면 오늘로 당김.
    if start_label and len(start_label) == 10:
        req_start = date.fromisoformat(start_label)
    elif start_label and len(start_label) == 7:
        req_start = date.fromisoformat(start_label + "-01")
    else:
        req_start = today
    if req_start < today:
        req_start = today

    # 요청 종료(있으면): 일 단위 그대로, 월 단위면 그 달 말일. 개방형/무시점이면 None.
    req_end: date | None = None
    if end_label and len(end_label) == 10:
        req_end = date.fromisoformat(end_label)
    elif end_label and len(end_label) == 7:
        ey, em = (int(x) for x in end_label.split("-"))
        nxt = date(ey + (em // 12), (em % 12) + 1, 1)
        req_end = nxt - timedelta(days=1)

    # 한 달 캡: 시작일 + 30일, 단 같은 해(연말)를 넘지 않게(월운 부모 결측 방지).
    year_end = date(req_start.year, 12, 31)
    scan_end = min(req_start + timedelta(days=30), year_end)
    if req_end is not None:
        scan_end = min(scan_end, req_end)
    if scan_end < req_start:
        scan_end = req_start
    # 요청이 탐색 윈도우를 넘으면(개방형 '이후' 또는 한 달 초과) 안내 대상.
    if req_end is None:
        truncated = start_label is not None  # 종료 미지정 + 시작 명시 = 개방형('이후')
    else:
        truncated = req_end > scan_end
    return req_start, scan_end, truncated


def _date_selection_block(
    birth: BirthInput, intent, today: date, yongsin: str | None, question: str = "",
) -> DateSelectionBlock | None:
    """택일 라우트(P3): 질문 기간의 일운 합성을 만들어 E10 랭킹을 표로 제공.

    표가 있으면 LLM의 '날짜 정보 없음' 회피 답변을 지시로 차단한다(v1 원칙).
    `question` 은 머리 라벨을 행위에 맞출 때만 쓴다(`_date_purpose_label`).
    """
    tr = intent.time_range
    req_start, scan_end, truncated = _date_scan_window(intent, today)

    start_iso = req_start.isoformat()
    end_iso = scan_end.isoformat()
    anchor = req_start
    purpose_domain: str | None = None
    purpose_label: str | None = None
    if intent.event_key in _DATE_PURPOSE_ALIAS:
        purpose, purpose_domain, purpose_label = _DATE_PURPOSE_ALIAS[intent.event_key]
        purpose_label = _date_purpose_label(intent.event_key, purpose_label, question)
    else:
        purpose = (
            intent.event_key if intent.event_key in _DATE_PURPOSES else EventKey.RELOCATION
        )

    chart = calculate(birth.model_copy(update={"reference_date": anchor}))
    # 일운을 탐색 윈도우([start, end])로 교체 — 기본 일운은 기준월 1개월치만 채워 월 경계를
    # 넘는 택일이 불가능하다(2026-06-16 결함 수정). 월운·세운 부모는 anchor 연도 기준 유지.
    # calculate()는 캐시 공유 객체를 반환하므로 in-place 변경 금지 — luck_cycles만 복제 후 교체.
    if chart.luck_cycles is not None:
        window_daily = daily_luck_window(chart, req_start, scan_end)
        chart = chart.model_copy(
            update={
                "luck_cycles": chart.luck_cycles.model_copy(update={"daily_luck": window_daily})
            }
        )
    composites = CompositeBuilder(_DICTS).build(
        chart,
        "chat",
        "1.0.0",
        f"{today.isoformat()}T00:00:00+00:00",
    )
    # 횡재(로또)·재물 택일은 재성 방위·시진을 함께 제공(번호 거부·당첨 단정 금지 유지).
    # 방위는 용희기구한 역할을 반영해 기신·구신·생구신 방향은 추천하지 않는다(2026-06-16).
    # 이사·이동도 favorability를 전달해 8방위 적합도 + 지정 방위(예: 남동) 길흉을 안내한다.
    is_windfall = purpose in (EventKey.WINDFALL, EventKey.WEALTH_CHANGE)
    wealth_element = analyze_wealth_capacity(chart).wealth_element if is_windfall else None
    # 횡재 관점 라벨용 일간 쪽(신강/신약/중화) — 엔진 판정값만 넘긴다(2026-11-16).
    body = None
    if is_windfall and chart.force_analysis is not None:
        _strength = chart.force_analysis.strength
        body = body_side(_strength.band, bool(_strength.strong_chart_gate.get("passed")))
    is_relocation = purpose == EventKey.RELOCATION
    if is_windfall or is_relocation:
        from saju_engines.event_scoring import favorability_map

        favorability = favorability_map(chart)
    else:
        favorability = None
    # 현실 제약(주말만/평일만/평일 선호)과 지정 방위를 엔진에 전달, 표본은 8개로 확대해
    # 평일 후보까지 충분히 노출한다('주말만 추천처럼 보임' 완화 — 2026-06-16).
    constraints = intent.constraints
    # 면접 날 고르기(2027-01-02) — 계약일 십성 표 대신 합격의 길 판정으로 일운 실행 점수를 낸다.
    interview_chart = (
        pass_path_chart(chart)
        if purpose_label == _INTERVIEW_LABEL and period_v2_config.INTERVIEW_DAY_TABLE_ENABLED
        else None
    )
    result = _get_date_engine().select(
        purpose,
        composites,
        start_iso,
        end_iso,
        yongsin_element=yongsin,
        reality_constraints=constraints.reality_constraints or None,
        include_hour_fit=is_windfall,
        top_n=8,
        wealth_element=wealth_element,
        favorability=favorability,
        stated_direction=constraints.direction,
        relocation_kind=getattr(intent, "relocation_kind", "home"),  # R4 집/사무실 분기
        domain_override=purpose_domain,
        body=body,
        interview_chart=interview_chart,
    )
    if not result.candidates:
        return None
    rows = [
        DateChoiceRow(
            date=c.date,
            weekday=_WEEKDAY_KO[date.fromisoformat(c.date).weekday()],
            ganji=c.ganji,
            score=c.scores.final,
            recommendation=c.recommendation,
            notes=(
                c.reasons
                + (["손없는 날"] if c.son_eomneun_nal and "손없는 날" not in c.reasons else [])
                + (["주말"] if c.is_weekend else [])
                + ([c.folk_direction_note] if c.folk_direction_note else [])
                # 그날 방위 줄(2026-12-10 방위 시점 보정) — 그날 운이 기간 공통 방위와 다를 때만.
                + ([c.direction_note] if c.direction_note else [])
            ),
            stem_ten_god=c.stem_ten_god,
            branch_ten_god=c.branch_ten_god,
            stem_role=c.stem_role,
        )
        for c in result.candidates
        if c.recommendation != "avoid"  # 추천 표에는 회피 등급 제외(회피일은 별도 목록)
    ]
    # 위험도 회피 등급(충·형·원진 3건 이상)은 표에서 빠지므로 회피일 목록에 사유와 함께 싣는다.
    # 종전에는 어디에도 실리지 않아, 같은 날이 일별 흐름 블록에만 '용신' 날로 남았다(2026-11-16
    # 실답: 표에서 빠진 토요일을 "안정적인 결실을 지향하는 날"로 권했다).
    risk_avoid = [
        {
            "date": c.date,
            "reason": (
                f"{c.ganji}(천간 {c.stem_ten_god}·{c.stem_role}, 지지 {c.branch_ten_god}) "
                f"걸리는 관계(충·형·원진) {'·'.join(c.risk_relations) or '다수'} — 표에서 뺐다"
            ),
        }
        for c in result.candidates
        if c.recommendation == "avoid"
    ]
    # 등급 기준 안내 — 등급 옵션이 있는 목적(목적별 조건 문장은 엔진이 고른다). [추천] 날이
    # 없으면 그 사실과 무난한 날을 엔진이 정해 준다(걸리는 관계 없는 날, 천간이 기신·구신이 아닌
    # 날 먼저).
    grade_notes: list[str] = []
    has_recommended: bool | None = None
    basis_note = _get_date_engine().grade_basis_note(purpose, purpose_domain)
    if basis_note is not None:
        grade_notes.append(basis_note)
        if interview_chart is not None:
            grade_notes.append(INTERVIEW_GRADE_NOTE)
        has_recommended = any(r.recommendation == "recommended" for r in rows)
        if not has_recommended:
            calm = sorted(
                (c for c in result.candidates
                 if c.recommendation == "acceptable" and not c.risk_relations),
                key=lambda c: (is_unfavorable_role(c.stem_role), c.date),
            )
            note = GRADE_NONE_NOTE
            if calm:
                note += " 걸리는 관계가 없는 날: " + ", ".join(
                    f"{c.date}({_WEEKDAY_KO[date.fromisoformat(c.date).weekday()]})"
                    + ("(천간이 부담 쪽)" if is_unfavorable_role(c.stem_role) else "")
                    for c in calm
                ) + "."
            grade_notes.append(note)
    # 시진은 원소 기반(날짜 무관 동일)이라 상위 후보 1건의 hour_fits를 블록 레벨로 노출.
    hour_fits = (
        [h.model_dump() for h in result.candidates[0].hour_fits]
        if result.candidates and result.candidates[0].hour_fits
        else []
    )
    # 한 달 윈도우 안내 — 요청이 더 넓으면(개방형/다월) 탐색 범위와 재질문 방법을 알린다.
    cautions = list(result.cautions)
    if truncated:
        cautions.append(
            f"택일은 한 번에 약 한 달 범위만 탐색합니다 — 이번에는 {start_iso} – {end_iso}를"
            f" 살폈어요. 그 이후 시기는 원하시는 달(예: '{_next_month_label(scan_end)} 이사일')을"
            " 지정해 다시 물어봐 주세요."
        )
    # 이사 — 십성 이유분류(천간=명분/지지=현장) surface. 택일 점수와 별개의 해석 라벨로,
    # 질의 시작 시점의 세운(연)·월운(월)·대운으로 '왜·어떤 집' 유형을 함께 제공한다(R2).
    relocation_reasons = (
        _relocation_reason_lines(composites, start_iso[:4], start_iso[:7]) if is_relocation else []
    )
    return DateSelectionBlock(
        purpose_ko=purpose_label or event_ko(purpose),
        period=f"{start_iso} – {end_iso}",
        frame_notes=_week_frame_notes(tr, purpose, today),
        grade_notes=grade_notes,
        has_recommended=has_recommended,
        rows=rows,
        avoid=[*result.avoid_dates, *risk_avoid],
        cautions=cautions,
        directions=[d.model_dump() for d in result.directions],
        direction_notes=list(result.direction_notes),
        hour_fits=hour_fits,
        relocation_reasons=relocation_reasons,
    )


def _week_label_ctx(intent: IntentJson) -> dict[str, str | None]:
    """후처리 컨텍스트에 실을 질문 주 호칭·창(2026-11-06) — 주 단위 창이 아니면 전부 None."""
    tr = intent.time_range
    if tr is None or not tr.week_label or not (tr.start and tr.end):
        return {"week_label": None, "week_start": None, "week_end": None}
    return {"week_label": tr.week_label, "week_start": tr.start, "week_end": tr.end}


def _week_frame_notes(tr: TimeRange | None, purpose: EventKey, today: date) -> list[str]:
    """택일 블록의 기간 기준 안내 — 주 호칭 고정과 로또 판매 회차 사실(2026-10-04).

    ①사용자가 '이번 주'·'다음 주'라고 부른 구간을 날짜로 못박아 답이 호칭을 바꿔 부르지 않게
    한다(실로그: '다음주' 질문에 '이번 주'로 답함). ②횡재 택일의 일~토 주 틀은 로또 판매
    회차다 — 일요일부터 토요일 저녁 판매 마감 전까지 산 분량을 그 주 토요일 저녁에 추첨하므로,
    다른 회차의 날(다음 일요일 등)을 같은 주 후보로 섞지 않게 한다. 점수·후보 선정에는 개입하지
    않는다(창은 파서가 이미 확정).

    Returns:
        안내 문장 목록(주 단위 창이 아니면 빈 목록).
    """
    if tr is None or not (tr.start and tr.end) or len(tr.start) != 10 or len(tr.end) != 10:
        return []
    notes: list[str] = []
    try:
        w_start, w_end = date.fromisoformat(tr.start), date.fromisoformat(tr.end)
    except ValueError:
        return []
    span = (
        f"{w_start.isoformat()}({_WEEKDAY_KO[w_start.weekday()]}) – "
        f"{w_end.isoformat()}({_WEEKDAY_KO[w_end.weekday()]})"
    )
    if tr.week_label:
        passed = " 이미 지난 날은 후보에서 뺐다." if w_start < today else ""
        notes.append(
            f"사용자가 '{tr.week_label}'라고 부른 기간은 {span}이다. 답에서도 이 기간을 "
            f"'{tr.week_label}'로 부르고 다른 주 호칭으로 바꾸지 않는다.{passed}"
        )
    if tr.week_frame == WEEK_FRAME_SUN_SAT and purpose is EventKey.WINDFALL:
        notes.append(
            "로또는 일요일부터 토요일 저녁 판매 마감 전까지 산 분량을 그 주 토요일 저녁에 "
            f"추첨한다 — {span}이 한 회차다. 이 회차 밖의 날은 같은 주 후보로 섞지 않는다. "
            "토요일을 추천할 때는 '저녁 판매 마감 전'에 사야 이 회차에 들어간다고 알려 준다. "
            "판매 마감은 토요일 저녁 한 번뿐이다 — 다른 요일에 '판매 마감'을 붙이지 않는다. "
            "토요일이 회피일이면 표의 등급대로 다른 날을 안내하고, 표에 없는 근거로 특정 "
            "요일을 '대신 사 둘 날'로 지목하지 않는다."
        )
    return notes


def _ganji_ko(ganji: str | None) -> str:
    """한자 간지 2자 → 한글('庚寅'→'경인'). 변환 불가면 빈 문자열."""
    if not ganji or len(ganji) != 2:
        return ""
    try:
        return STEM_KO[Stem(ganji[0])] + BRANCH_KO[Branch(ganji[1])]
    except (ValueError, KeyError):
        return ""


_PILLAR_LABEL = {"year": "년주", "month": "월주", "day": "일주", "hour": "시주"}


def _josa(word: str, with_batchim: str, without: str) -> str:
    """받침 유무로 조사를 고른다('경인'+과 / '기사'+와)."""
    if not word:
        return without
    code = ord(word[-1])
    if 0xAC00 <= code <= 0xD7A3 and (code - 0xAC00) % 28 != 0:
        return with_batchim
    return without


def _pillar_claim_answer(question: str, birth: BirthInput, today: date) -> str | None:
    """명식 기둥 주장('시주가 경인인데?')에 엔진 계산값으로 결정론 답변(LLM 미호출).

    간지 판정은 절대 LLM에 맡기지 않는다(절대원칙 1). 계산 기준(생시·출생지·진태양시 보정)을
    함께 보여 주고, 다르면 입력 확인을 안내한다. 시지 경계 민감이면 반대편 시주도 알린다.
    """
    claim = parse_pillar_claim(question)
    if claim is None:
        return None
    key, claimed = claim
    label = _PILLAR_LABEL[key]
    try:
        result = calculate(birth.model_copy(update={"reference_date": today}))
    except Exception:  # noqa: BLE001 — 계산 실패면 일반 경로에 맡긴다
        return None
    pillars = result.pillars
    if pillars is None:
        return None
    pillar = getattr(pillars, key, None)
    tc = result.time_correction
    basis = f"입력 생년월일 {birth.birth_date}"
    if birth.birth_time is not None:
        basis += f" {birth.birth_time.strftime('%H:%M')}"
    basis += f", 출생지 {birth.birth_place_name}"
    if tc is not None and birth.birth_time is not None:
        basis += f", 진태양시 보정 {tc.longitude_correction_minutes:+.0f}분"
    if pillar is None:
        return (
            f"입력된 출생 시각이 없어 {label}를 세우지 않았어요({basis}). 말씀하신 {claimed}가 "
            f"맞다면 출생 시각을 입력해 주시면 {label}를 포함해 다시 계산해 드릴게요."
        )
    ko = _ganji_ko(pillar.ganji)
    shown = f"{pillar.ganji}({ko})" if ko else pillar.ganji
    if ko == claimed:
        return f"네, 엔진 계산도 {label}가 {shown}입니다. 기준: {basis}."
    lines = [
        f"엔진 계산으로는 {label}가 {shown}{_josa(ko or pillar.ganji, '이', '')}에요. "
        f"말씀하신 '{claimed}'{_josa(claimed, '과', '와')}는 다릅니다. 기준: {basis}.",
    ]
    if key == "hour" and tc is not None:
        std_ko = _ganji_ko(tc.standard_time_hour_pillar)
        if tc.hour_pillar_changed_by_true_solar_time and std_ko:
            lines.append(
                f"표준시 기준으로는 {tc.standard_time_hour_pillar}({std_ko})이지만 "
                f"진태양시 보정으로 {shown}{_josa(ko, '이', '가')} 됐어요."
            )
        alt_ko = _ganji_ko(tc.alternative_hour_pillar)
        if tc.boundary_sensitive and alt_ko:
            lines.append(
                f"출생 시각이 시지 경계에 가까워 기록 오차 2–3분이면 "
                f"{tc.alternative_hour_pillar}({alt_ko})가 될 수 있어요."
            )
        lines.append("시주는 출생 시각과 출생지에 따라 달라지니 입력을 한 번 확인해 주세요.")
    else:
        lines.append(f"{label}는 생년월일(과 절기)로 정해지니 입력한 날짜를 확인해 주세요.")
    lines.append("입력이 맞다면 엔진 계산값을 기준으로 풀이합니다.")
    return " ".join(lines)


def _inline_subject_birth(
    intent: IntentJson, cid: str, base: BirthInput,
) -> BirthInput | None:
    """본문 즉석 출생정보(INLINE_TEMP)를 BirthInput으로 만든다(2026-09-11 실로그 #2003).

    출생지가 본문에 없으면 기준 사주의 출생지로 보정한다(프롬프트에 안내 한 줄 —
    _inline_birth_note). 시각이 없으면 시간 미상(3주) 모드.
    """
    for s in intent.subjects:
        if s.kind is not SubjectKind.INLINE_TEMP or f"inline:{s.label}" != cid:
            continue
        ib = s.inline_birth
        if ib is None:
            return None
        gender = {"M": "male", "F": "female"}.get(ib.gender or "")
        try:
            return BirthInput(
                calendar_type="lunar" if ib.calendar_type == "lunar" else "solar",
                birth_date=date.fromisoformat(ib.date),
                birth_time=ib.time,
                birth_time_unknown=ib.time is None,
                birth_place_name=ib.birthplace or base.birth_place_name,
                latitude=ib.latitude if ib.birthplace else None,
                longitude=ib.longitude if ib.birthplace else None,
                timezone=ib.timezone if ib.birthplace else None,
                gender=gender,
            )
        except (ValueError, TypeError):
            return None
    return None


def _inline_birth_note(intent: IntentJson, base: BirthInput) -> list[str]:
    """출생지 없이 본문에 적힌 즉석 대상이 있으면 보정 기준을 LLM에 알린다(단정 금지 톤)."""
    names = [
        s.label for s in intent.subjects
        if s.kind is SubjectKind.INLINE_TEMP and s.inline_birth and not s.inline_birth.birthplace
    ]
    if not names:
        return []
    return [
        f"[즉석 대상 안내] {', '.join(names)}: 본문의 생년월일로 계산했고 출생지가 없어 "
        f"기준 사주의 출생지({base.birth_place_name})로 시간 보정했다. "
        "시각이 없으면 시주 없이(3주) 본 것이다."
    ]


def _is_relocation_intent(intent: IntentJson) -> bool:
    """이사 도메인/이벤트 질문인가 — 그룹(다인) M10 분기 게이트."""
    return intent.domain is Domain.RELOCATION or intent.event_key is EventKey.RELOCATION


def _relocation_reason_lines(
    composites: list,
    year_key: str,
    month_key: str | None,
) -> list[str]:
    """이사 십성 이유분류 라벨 줄 — 천간=명분(이유)/지지=현장(집·지역) (R2, 단정 금지).

    질의 기간의 세운(대표)·월운(발동)·대운(장기 배경) 천간 십성으로 '왜·어떤 집' 유형을
    분류한다(RelocationResolver.classify_reasons 위임). 점수·날짜 미개입(절대원칙 1·12).
    """
    from saju_engines.relocation import RelocationResolver

    profiles = RelocationResolver(_DICTS).classify_reasons(composites, year_key, month_key)
    return [
        f"{p.source} {p.ten_god} → {p.type}: 이유 {'·'.join(p.move_reason)} / "
        f"집·지역 {'·'.join(p.property_tendency)} / "
        f"리스크({p.risk_level}) {'·'.join(p.risk)}"
        for p in profiles
    ]


def _career_field_context(birth: BirthInput, result: ManseV2Result, today: date) -> list[str]:
    """직업 분야 근거 블록 — 원국 십성 분포·역할·격국·배합 + 현재 세운/월운 천간 십성(제안 통로).

    데굴님 지적(2026-09-10): '이직 제안이 온다면 어떤 분야가 확률이 높을까'가 직전 턴의 시점
    (9월) 이직 질문으로 처리됐다. 분야 질문은 원국 축이 답이고, 제안이 들어오는 통로는 현재 운의
    천간 십성으로 보조한다. 실패는 조용히 빈 블록(풀이를 막지 않는다 — 원칙 11 취지).
    """
    incoming: list[tuple[str, str]] = []
    try:
        year_pillars = luck_years(birth, [today.year])
        if year_pillars and year_pillars[0].stem_ten_god:
            incoming.append((str(today.year), year_pillars[0].stem_ten_god))
        tz = result.time_correction.timezone if result.time_correction else "Asia/Seoul"
        label = _current_luck_month(today, tz)
        mp = next((p for p in _luck_months_for_label(birth, label) if p.label == label), None)
        if mp is not None and mp.stem_ten_god:
            incoming.append((label, mp.stem_ten_god))
    except Exception:  # noqa: BLE001 — 통로 계산 실패가 분야 풀이를 막지 않는다
        incoming = []
    try:
        return render_career_field_lines(build_career_field_facts(result, incoming, today=today))
    except Exception:  # noqa: BLE001
        _logger.exception("career field context failed")
        return []


def _relocation_reason_context(
    birth: BirthInput,
    intent: IntentJson,
    today: date,
) -> list[str]:
    """'이사하면 어때?'(기간 평가) 질문용 십성 이사 이유분류 블록 — structural_context 주입.

    택일(DATE_RECOMMENDATION)이 아닌 이사 domain_analysis 질문은 date_block을 만들지 않으므로,
    질의 기간의 세운·월운·대운 천간 십성 유형 분류를 구조 해석 블록에 실어 '무슨 십성이라 이런
    이사'를 설명하게 한다. 질의 기간 간지의 십성이 필요해 그 기간 기준으로 차트를 재계산한다
    (세운/월운/대운은 시점에 따라 달라짐). 실패·신호 약함이면 빈 리스트(차단 금지, 규칙 11).
    """
    tr = intent.time_range
    start = tr.start if tr else None
    date_mode = False  # YYYY-MM-DD — 월 발동축을 절기월(양력 달 아님)로 잡는다(2026-06-22)
    if start and len(start) == 10:  # YYYY-MM-DD
        anchor = date.fromisoformat(start)
        year_key, month_key, date_mode = start[:4], None, True
    elif start and len(start) >= 7:  # YYYY-MM — 월 라벨은 절기월(monthly_luck 라벨과 동일)
        year_key, month_key = start[:4], start[:7]
        anchor = date(int(year_key), int(start[5:7]), 1)
    elif start and len(start) == 4:  # YYYY — 연 단위(월 발동축 생략)
        year_key, month_key, anchor = start, None, date(int(start), 1, 1)
    else:  # 기간 미지정 — 올해 세운+대운으로 분류
        year_key, month_key, anchor = str(today.year), None, today
    try:
        chart = calculate(birth.model_copy(update={"reference_date": anchor}))
        if date_mode:
            # 그 날이 속한 절기월 라벨(양력 달 아님 — 예: 7/4는 소서 전이라 甲午월=2026-06).
            tz_r = chart.time_correction.timezone if chart.time_correction else "Asia/Seoul"
            month_key = _current_luck_month(anchor, tz_r)
        composites = CompositeBuilder(_DICTS).build(
            chart, "chat", "1.0.0", f"{today.isoformat()}T00:00:00+00:00"
        )
        lines = _relocation_reason_lines(composites, year_key, month_key)
    except Exception:  # noqa: BLE001 — 이사 분류 실패가 일반 풀이를 막지 않도록
        return []
    if not lines:
        return []
    header = (
        "[이사 이유·집 성격 — 십성 분류. 천간=명분(이유)/지지=현장(집·지역), "
        "대운=장기 배경·세운=올해 대표·월운=그 달 발동. '이 시기에 이사한다면 무슨 십성이라 "
        "어떤 결의 이사인지' 유형 분류일 뿐, 실제 이사 발생 여부는 별개이며 단정 표현 금지]"
    )
    return [header, *(f"- {line}" for line in lines)]


_GANJI_CH = "甲乙丙丁戊己庚辛壬癸子丑寅卯辰巳午未申酉戌亥"
# 중첩 병기: '갑오(甲午(갑오))'(한글 외곽) / '甲午(갑오(甲午))'(한자 외곽).
_GLOSS_NEST_KO = re.compile(r"([가-힣]{2})\(([" + _GANJI_CH + r"]{2})\(\1\)\)")
_GLOSS_NEST_CH = re.compile(r"([" + _GANJI_CH + r"]{2})\(([가-힣]{2})\(\1\)\)")
# 동일 한자 중첩: '乙卯(乙卯(을묘))' — LLM 이 '乙卯(乙卯)'로 쓰면 병기 통일 단계가 안쪽 한자에만
# 한글을 붙여 생긴다(2026-10-04 실답).
_GLOSS_NEST_SAME_CH = re.compile(r"([" + _GANJI_CH + r"]{2})\(\1\(([가-힣]{2})\)\)")
# 중복 괄호: '己卯(기묘)(기묘)' / '기묘(己卯)(己卯)'.
_GLOSS_DUP_KO = re.compile(r"([" + _GANJI_CH + r"]{2})\(([가-힣]{2})\)\(\2\)")
_GLOSS_DUP_CH = re.compile(r"([가-힣]{2})\(([" + _GANJI_CH + r"]{2})\)\(\2\)")


def finalize_answer_full(
    answer: str, ctx: ChatPostprocessContext | None, thread_id: str | None = None
) -> str:
    """답변 후처리 전체 — 생성 경로(동기·비동기·비로그인)가 모두 거친다(2026-10-01 경로 통일).

    ①간지 병기 보정 ②P4-1 커리어 출력 감사(위반 시 커리어 지시문을 뺀 프롬프트로 1회만 재생성)
    ③P0 관계 주장 패치(엔진 판정 역전 문장을 canonical claim 으로 교체, 재호출 없음) ④P0 월 커버리지
    보정(플래그 OFF 면 byte 불변) ⑤텍스트 후처리(정책 문구 제거·겉/속 거짓 역접 재작성·간지 병기).
    ctx 가 None(구형 prep·테스트)이면 ⑤만 적용한다.
    """
    if not answer:
        return answer
    if ctx is not None:
        answer = _normalize_ganji_gloss(answer)
        answer = _audit_career_transition_answer(
            answer, ctx.career_prep, ctx.prompt_text, ctx.call_type, ctx.system,
            ctx.owner_id, thread_id,
        )
        answer = _audit_relation_answer(
            answer, ctx.payload.period_fortune, thread_id, ctx.payload.extra_period_fortunes,
        )
        # 층위 라벨 감사(2026-10-25) — '세운의 丁'처럼 글자에 잘못 붙은 층위를 실제 자리로 교정.
        answer = _audit_layer_labels_answer(answer, ctx.payload, thread_id)
        answer = _audit_month_coverage_answer(answer, ctx.payload, thread_id)
        # 공망 지목 감사·택일 회피 구간 감사(2026-10-19) — 재호출 없는 결정론 교정.
        answer = _audit_gongmang_claims_answer(answer, ctx.payload, thread_id)
        answer = _audit_date_avoid_answer(answer, ctx.payload, thread_id)
        # 일주 소개 문장 감사(2026-10-19) — 총운·시기·택일 답의 '己亥 일주는 … 구조' 문장 제거.
        answer = _audit_ilju_mention_answer(answer, ctx, thread_id)
        # 주 호칭 감사(2026-11-06) — '다음 주' 질문의 '이번 주·금주' 호칭을 질문 호칭으로 교정.
        answer = _audit_week_label_answer(answer, ctx, thread_id)
        # 택일 표 인용 감사(2026-11-16) — 천간 누락·등급 올림 관측(로그 전용).
        _audit_date_table_answer(answer, ctx.payload, thread_id)
        # 단식 참고 줄 보장(2026-11-08) — LLM 이 '간단히 봤을 때' 문장을 빠뜨리면 첫 문단 뒤에
        # 엔진 줄을 그대로 삽입한다(재호출 없는 결정론 교정).
        answer = _ensure_simple_reading_line(answer, ctx.payload, thread_id, ctx.speech_style)
        # 육친 성별 기준 감사(2026-11-07) — 로그 전용(재발 빈도 측정 후 패치 여부 결정).
        _audit_gender_kin_answer(answer, ctx.payload, thread_id)
        if ctx.entry_window and answer:
            _has_done, _has_move = entry_window_labels_present(answer)
            _logger.info(
                "entry_window_audit result=%s done_label=%s move_label=%s thread=%s",
                "pass" if _has_done else "miss", _has_done, _has_move, thread_id,
            )
        # 강도 충실 감사(2026-10-23, 로그 전용) — '조짐이 약하게' 이하 후보 달을
        # '강하게·가장 유력'으로
        # 쓴 문장. 교정하지 않고 발생만 센다(2026-10-01 감사 정책과 동일).
        _weak_periods = sorted({
            c.period for c in ctx.payload.event_candidates
            if len(c.period) == 7 and c.score < _ENTRY_WEAK_SCORE_MAX
        })
        if _weak_periods:
            _inflated = audit_intensity_claims(answer, _weak_periods)
            if _inflated:
                _logger.warning(
                    "intensity_audit result=violation hits=%s thread=%s", _inflated, thread_id,
                )
            else:
                _logger.info(
                    "intensity_audit result=pass weak=%s thread=%s", _weak_periods, thread_id,
                )
        # 성사 달 후보 커버리지 감사(2026-10-24, 로그 전용) — 엔진 배정 성사 달이 답에서 빠졌는가.
        # 실답(web-mvm8zqyr): 2027-04 성사 후보가 2턴 답에서 통째로 빠져 직전 턴과 모순.
        if ctx.entry_window:
            _assign = assign_entry_slots(_entry_slot_candidates(ctx.payload))
            # 유력한 달(93점 이상 전부 — 성사 가능 달 포함)이 답에서 빠졌는가(2026-11-20 확장).
            _must = (_assign.likely_periods or _assign.done_periods) if _assign is not None else []
            if _must:
                _omitted = audit_entry_candidate_coverage(answer, _must)
                _logger.log(
                    logging.WARNING if _omitted else logging.INFO,
                    "entry_candidate_coverage result=%s done=%s omitted=%s thread=%s",
                    "violation" if _omitted else "pass", _must, _omitted, thread_id,
                )
            # 부재 선언 감사(2026-11-20, 로그 전용) — '성사 달이 없다' 류가 답에 다시 나오는가.
            _absent = absence_declarations(answer)
            if _absent:
                _logger.warning(
                    "entry_absence_audit result=violation hits=%s thread=%s", _absent, thread_id,
                )
        # 이동 주체 단정 감사(2026-10-15) — 로그 전용, 답 불변.
        answer = _audit_mobility_agency_answer(answer, ctx.payload, ctx.question, thread_id)
        answer = _audit_ten_god_labels_answer(answer, ctx, thread_id)
        # 상대 외모 지시 대상 감사(2026-10-26) — 로그 전용, 답 불변.
        _audit_partner_appearance_answer(answer, ctx.partner_appearance, thread_id)
    return finalize_answer_text(answer, thread_id)


def _risk_followups(risk_payload: dict) -> list[ResultSummaryRef]:
    """위험 payload 의 노출 episode → 후속 질문 해소용 참조(최대 3건, 감수 62차).

    등록은 **감사 통과 답이 전달된 턴(DELIVER_GENERATED)에만** 한다 — 호출처가 판단한다.
    """
    out: list[ResultSummaryRef] = []
    for rec in risk_payload.get("presentationRecords") or []:
        diag = rec.get("diagnostics") or {}
        key = diag.get("episodeKey")
        if not key or rec.get("presentationLevel") == "none":
            continue
        dom = (rec.get("domains") or [""])[0]
        period = str(diag.get("startPeriod", ""))[:4]
        out.append(ResultSummaryRef(
            kind="risk_episode", label=f"{key}|{dom}|{period}",
            detail="위험 episode 참조(후속 질문 해소용)",
        ))
    return out[:3]


def _generate_with_risk_flow(
    plan: RiskGenerationPlan, ctx: ChatPostprocessContext,
    owner_id: str | None, thread_id: str | None,
) -> tuple[str, str] | None:
    """위험 흐름을 한 번 실행한다 — (전달할 답, outcome) 또는 None(일반 경로로 넘길 것).

    None 인 경우: 메인 공급자 사용 불가(중단·소진 쿨다운), 흐름 인프라 장애, provider 장애로
    안전 문구만 남은 경우. 이때 호출처는 위험 요소가 없는 본문으로 `generate_reading` 을 쓴다
    (폴백 공급자·중단 처리 포함) — 위험 요소가 감사 없이 나가지 않는다는 계약은 그대로다.

    renderer 는 후처리 전체(`finalize_answer_full`)다. 흐름의 최종 감사(내부 키·참조 누출)는
    renderer 뒤에 돌므로, 사용자에게 가는 최종 문장이 감사 대상이 된다(2026-11-28 데굴님 승인 —
    지금까지 설계는 감사된 답에 후처리를 하지 않아 단식 문단 교체·관계 주장 교정이 빠졌다).

    Raises:
        TokenBudgetExceeded: 주입 본문이 입력 한도 초과(일반 경로의 호출 직전 검사와 같은 기준).
        RiskAnswerBlocked: 흐름이 BLOCK 으로 종결.
    """
    if not llm_client.direct_primary_call_ready():
        _logger.info("risk_flow_not_run reason=primary_unavailable thread=%s", thread_id)
        return None
    llm_client.check_input_budget(plan.injected_prompt, plan.system, plan.call_type)

    from saju_engines.risk_exposure import RISK_SAFE_FALLBACK_TEMPLATE

    from . import risk_exposure_bootstrap as _reb

    # 커리어 출력 감사가 재생성할 때 위험 블록이 실린 본문을 쓰지 않게 원문을 넘긴다.
    render_ctx = ctx.model_copy(update={"prompt_text": plan.baseline_prompt, "risk_plan": None})

    def _render(text: str) -> str:
        if text == RISK_SAFE_FALLBACK_TEMPLATE:
            return _normalize_ganji_gloss(text)  # 고정 문구에는 명식 후처리를 붙이지 않는다
        # 일반 생성(`generate_reading`)이 하는 출력 정리와 같은 순서 — 정리 → 후처리 전체.
        return finalize_answer_full(llm_client._sanitize_output(text), render_ctx, thread_id)

    try:
        result = _reb.run_exposed_reading(
            baseline_prompt=plan.baseline_prompt,
            injected_prompt=plan.injected_prompt,
            system=plan.system,
            observability=plan.observability, payload=plan.payload,
            call_type=plan.call_type,
            request_context_id=plan.request_context_id,
            renderer=_render,
            owner_id=owner_id, ref_id=thread_id, surface="chat",
        )
    except Exception:  # noqa: BLE001 — flow 인프라 장애 방어
        # 위험 요소(instruction·block·schema)가 감사 없이 나가는 경로 차단: 일반 경로 폴백.
        _logger.exception("risk_flow 실패 — baseline+guard 폴백 thread=%s", thread_id)
        return None
    outcome = str(result.get("outcome"))
    attempts = result.get("attempts") or []
    # 호출 횟수 관측 — 초안이 감사에 걸리면 REVISION·REGENERATE 로 호출이 더 나간다.
    _logger.info(
        "risk_flow_result outcome=%s attempts=%s provider_calls=%s thoughts_tokens=%s thread=%s",
        outcome,
        [
            (a.get("kind"), a.get("audit_issues") or a.get("preflight_issues") or a.get("reason"))
            for a in attempts
        ],
        result.get("provider_reports"), result.get("thoughts_tokens"), thread_id,
    )
    if outcome == "DELIVER_GENERATED":
        return str(result["final_text"]), outcome
    if outcome == "DELIVER_SAFE_FALLBACK":
        if _reb.ended_on_provider_failure(result):
            # provider 장애·소진으로 안전 문구만 남았다 — 폴백 공급자가 있는 일반 경로로.
            return None
        return str(result["final_text"]), outcome
    raise RiskAnswerBlocked(outcome)


def generate_chat_answer(
    prompt_text: str,
    *,
    call_type: str,
    system: str | None,
    postprocess: ChatPostprocessContext | None,
    owner_id: str | None,
    thread_id: str | None,
) -> tuple[str, str | None]:
    """채팅 답변 생성 단계의 단일 진입점 — 준비(dry_run) 결과로 답을 한 번 만든다(2026-11-28).

    라우터의 백그라운드·비로그인 동기 생성과 `chat()` 의 직접 생성이 모두 이 함수를 쓴다.
    위험 블록이 실린 턴(`postprocess.risk_plan`)은 일반 호출 대신 위험 흐름을 돌려 감사된 답을
    전달하고, 그 밖의 턴은 `generate_reading` → `finalize_answer_full` 이다. 어느 쪽이든 정상
    경로의 LLM 호출은 한 번이다.

    Returns:
        (후처리까지 끝난 답, 위험 흐름 outcome). 위험 흐름을 타지 않았으면 outcome 은 None.
        'DELIVER_GENERATED' 일 때만 호출처가 `risk_plan.followups` 를 스레드에 등록한다.

    Raises:
        TokenBudgetExceeded: 입력 한도 초과. LLMServiceSuspended: 비용 소진 중단.
        RiskAnswerBlocked: 위험 흐름 BLOCK(전달 금지).
    """
    if postprocess is not None and postprocess.risk_plan is not None:
        plan = postprocess.risk_plan
        delivered = _generate_with_risk_flow(plan, postprocess, owner_id, thread_id)
        if delivered is not None:
            return delivered
        # 위험 요소 없는 본문 + 억제 가드로 일반 경로(기존 폴백과 같은 본문).
        prompt_text = (
            plan.baseline_prompt + "\n" + risk_exposure_service.RISK_EXPOSURE_SUPPRESSED_GUARD
        )
        postprocess = postprocess.model_copy(
            update={"prompt_text": prompt_text, "risk_plan": None},
        )
    answer = llm_client.generate_reading(
        prompt_text, call_type=call_type, system=system,
        owner_id=owner_id, surface="chat", ref_id=thread_id,
    )
    return finalize_answer_full(answer, postprocess, thread_id), None


def _audit_layer_labels_answer(answer: str, payload: LlmInput, thread_id: str | None) -> str:
    """층위 라벨 정합 감사(2026-10-25) — 운 스택은 기간 총운 블록, 없으면 현재 대운만."""
    stack: dict[str, str] = {}
    for pf in (payload.period_fortune, *payload.extra_period_fortunes):
        if pf is not None and pf.stack_ganji:
            stack = dict(pf.stack_ganji)
            break
    if not stack:
        cur = next((d for d in payload.calendar_context.daewoon if d.status == "현재"), None)
        if cur is not None and len(cur.ganji) >= 2:
            stack = {"대운": cur.ganji}
    if not stack:
        return answer
    audit = audit_layer_labels(answer, stack, payload.birth_chart_summary.pillars)
    if audit.fixes:
        _logger.warning(
            "layer_label_fixed count=%d fixes=%s thread=%s",
            len(audit.fixes), audit.fixes, thread_id,
        )
    return audit.text


def _audit_gender_kin_answer(answer: str, payload: LlmInput, thread_id: str | None) -> None:
    """육친 성별 기준 위반 문장 로그(2026-11-07) — 남성 명식에 관성=배우자/결혼, 여성에 재성=배우자.

    교정·재호출 없음. 위반이 있을 때만 warning 으로 남긴다(검수는 실사용 답변으로).
    """
    gender = getattr(payload.birth_chart_summary, "gender", "unknown")
    hits = audit_gender_kin_claims(answer, gender)
    if hits:
        _logger.warning(
            "gender_kin_claim_audit result=violation gender=%s n=%d sample=%r thread=%s",
            gender, len(hits), hits[0], thread_id,
        )


def _audit_gongmang_claims_answer(
    answer: str, payload: LlmInput, thread_id: str | None,
) -> str:
    """공망을 잘못 지목한 문장 제거(2026-10-19).

    대상은 공망 신호 없는 달이나 공망 아닌 글자를 공망으로 쓴 문장이다.
    """
    signal_periods = {
        c.period for c in payload.event_candidates if any("공망" in s for s in c.signals_ko)
    }
    for pf in (payload.period_fortune, *payload.extra_period_fortunes):
        if pf is not None and pf.gongmang:
            label = pf.period_label
            signal_periods.add(label[:7] if len(label) >= 7 else label)
    audit = audit_gongmang_claims(
        answer, payload.birth_chart_summary.void_branches, signal_periods,
    )
    if audit.removed:
        _logger.warning(
            "gongmang_claim_stripped count=%d removed=%s thread=%s",
            len(audit.removed), audit.removed, thread_id,
        )
    return audit.text


def _audit_date_table_answer(answer: str, payload: LlmInput, thread_id: str | None) -> None:
    """택일 표 인용 감사 로그(2026-11-16) — 기신·구신 천간을 빼고 지지 십성만 쓴 문장, [추천]이
    아닌 날을 추천으로 올린 문장, 토요일이 아닌 요일에 로또 판매 마감을 붙인 문장(2026-11-17)을
    센다.

    교정·재호출 없음(문장 교정은 문맥을 깨기 쉽다). 관측이 있을 때만 warning 으로 남긴다.
    """
    audit = audit_date_table_answer(answer, payload.date_selection)
    if not audit.clean:
        _logger.warning(
            "date_table_audit stem_omitted=%d grade_raised=%d deadline_misplaced=%d "
            "samples=%r thread=%s",
            len(audit.stem_omitted), len(audit.grade_raised), len(audit.deadline_misplaced),
            (audit.stem_omitted + audit.grade_raised + audit.deadline_misplaced)[:3], thread_id,
        )


def _audit_date_avoid_answer(answer: str, payload: LlmInput, thread_id: str | None) -> str:
    """택일 회피 구간에 엔진 추천일이 끼면 회피일 목록으로 다시 쓴다(2026-10-19)."""
    ds = payload.date_selection
    if ds is None or not ds.rows or not ds.avoid:
        return answer
    try:
        year = int(ds.period[:4])
    except ValueError:
        return answer
    audit = rewrite_avoid_ranges(
        answer,
        [r.date for r in ds.rows],
        [str(a.get("date")) for a in ds.avoid if a.get("date")],
        year,
    )
    if audit.rewritten:
        _logger.warning(
            "date_avoid_range_rewritten ranges=%s thread=%s", audit.rewritten, thread_id,
        )
    return audit.text


def _audit_ilju_mention_answer(
    answer: str, ctx: ChatPostprocessContext, thread_id: str | None,
) -> str:
    """총운·시기·택일 답의 일주 성향 소개 문장을 결정론으로 제거한다(재호출 없음, 2026-10-19).

    지시문(_ILJU_SUMMARY_INSTRUCTION)이 있어도 모델이 '정원사 같은 구조' 서사를 넣던 실답 교정.
    질문 유형은 payload.resolved_intent 에서 읽는다(없으면 불변).
    """
    intent = getattr(ctx.payload, "resolved_intent", None)
    if intent is None:
        return answer
    audit = audit_ilju_mention(
        answer, getattr(intent, "query_type", None), getattr(intent, "domain", None),
    )
    if audit.removed:
        _logger.warning(
            "ilju_mention_stripped count=%d qtype=%s removed=%s thread=%s",
            len(audit.removed), getattr(intent, "query_type", None), audit.removed, thread_id,
        )
    if audit.removed_referents:
        _logger.warning(
            "ilju_mention_referent_stripped removed=%s thread=%s",
            audit.removed_referents, thread_id,
        )
    if audit.kept_referenced:
        _logger.warning(
            "ilju_mention_kept_referenced kept=%s thread=%s", audit.kept_referenced, thread_id,
        )
    return audit.text


def _audit_week_label_answer(
    answer: str, ctx: ChatPostprocessContext, thread_id: str | None,
) -> str:
    """주 호칭 정합 감사(2026-11-06) — 질문보다 앞선 주 호칭만 교정, 뒤 주 호칭은 로그만."""
    if not ctx.week_label:
        return answer
    audit = audit_week_labels(answer, ctx.week_label, ctx.week_start, ctx.week_end)
    if audit.fixes:
        _logger.warning(
            "week_label_fixed asked=%s count=%d fixes=%s thread=%s",
            ctx.week_label, len(audit.fixes), audit.fixes, thread_id,
        )
    if audit.forward_refs:
        _logger.info(
            "week_label_forward_ref asked=%s refs=%s thread=%s",
            ctx.week_label, audit.forward_refs, thread_id,
        )
    return audit.text


def _audit_ten_god_labels_answer(
    answer: str, ctx: ChatPostprocessContext, thread_id: str | None,
) -> str:
    """원국 지지 자리 십성 표기 감사(2026-10-13) — 엔진값과 명확히 다른 표기만 결정론 교정.

    실답: 프롬프트에 '월주 丙子 · 지지 편관'이 정확히 실렸는데 "월지에 자리한 정관의 기운"으로 썼다.
    LLM 재호출 없이 그 단어만 고친다. 여러 사람이 함께 나오는 답(동반자 공동 풀이·궁합)은 어느
    사람의 '월지'인지 문장만으로 확정할 수 없어 건너뛴다.

    Args:
        answer: 앞 단계 후처리까지 마친 답변.
        ctx: 생성 시점 맥락(원국 기둥 상세 보유).
        thread_id: 로깅용.

    Returns:
        교정된 답변(불일치 없으면 원문).
    """
    payload = ctx.payload
    ci = payload.chart_interpretation
    if ci is None or not ci.pillar_details:
        return answer
    if len(payload.subject_blocks) > 1 or payload.relationship_context is not None:
        return answer
    if "[궁합 신호" in ctx.prompt_text:
        return answer
    fixed, fixes = audit_ten_god_labels(answer, facts_from_pillar_details(ci.pillar_details))
    if fixes:
        _logger.warning(
            "ten_god_label_fixed surface=chat fixes=%s thread=%s",
            [(f.position, f.written, f.corrected) for f in fixes], thread_id,
        )
    return fixed


def finalize_answer_text(answer: str, thread_id: str | None = None) -> str:
    """답변 **텍스트 전용** 후처리 — 생성 경로(동기·비동기·비로그인)가 모두 거친다(2026-10-01).

    ①내부 정책 문구 노출 제거(P0.5) ②겉/속 거짓 역접 재작성("겉으로는 A지만 내면에는 B" → "A고, B";
    실답 재발 2026-10-01 11:13 — 지시로 막지 못하는 모델 습관은 결정론으로 고친다) ③식신생재·
    상관생재 용어를 문단의 십성 언급에 맞춤(2026-10-04) ④간지 병기 보정.
    payload 가 필요한 감사(관계 주장·월 커버리지)는 동기 경로에만 있다 — 비동기 경로 이관은 후속.
    """
    if not answer:
        return answer
    _echoes = detect_policy_echo(answer)
    if _echoes:
        answer, _removed = strip_policy_echo(answer, _echoes)
        _logger.warning(
            "policy_echo_stripped count=%d matched=%s thread=%s",
            _removed, [e.matched for e in _echoes], thread_id,
        )
    # 성립 불가 간지 관계 주장(2026-10-27) — '戊토와 壬수가 합'처럼 표에 없는 관계를 쓴 문장은
    # 재호출 없이 지운다(모든 생성 경로 공통, 사실 오류 fail-open 금지).
    answer, _bad_rel = strip_impossible_relation_claims(answer)
    if _bad_rel:
        _logger.warning(
            "impossible_relation_stripped count=%d pairs=%s thread=%s",
            len(_bad_rel), [f"{c.pair}{c.relation}" for c in _bad_rel], thread_id,
        )
    # 생활 장면 어휘 층(2026-11-28) — '충·형·공망 때문에 귀인·신살을 못 쓴다'는 문장은 로그로만
    # 남긴다(답은 고치지 않는다 — 노출 뒤 실답 감수 재료).
    _on_off = find_on_off_claims(answer)
    if _on_off:
        _logger.warning(
            "scene_on_off_claim count=%d first=%s thread=%s",
            len(_on_off), _on_off[0][:80], thread_id,
        )
    answer, _changes = rewrite_false_contrast(answer)
    if _changes:
        _logger.warning(
            "false_contrast_rewritten count=%d before=%s thread=%s",
            len(_changes), [c[0][:60] for c in _changes], thread_id,
        )
    # 내부 표기 누수(2026-10-22 실답): 순위('1위로') → 서술어, 기간 라벨 원문('2026-12') →
    # 'YYYY년 M월'.
    answer, _rank_changes = rewrite_rank_labels(answer)
    answer, _label_changes = rewrite_raw_period_labels(answer)
    if _rank_changes or _label_changes:
        _logger.warning(
            "internal_label_rewritten rank=%s period=%s thread=%s",
            _rank_changes, _label_changes, thread_id,
        )
    _rel_years = relative_year_mentions(answer)
    if _rel_years:
        _logger.info("relative_year_mentions words=%s thread=%s", _rel_years, thread_id)
    # 식신생재·상관생재 용어를 문단에 적힌 십성에 맞춘다(2026-10-04 실답: 식신+정재를 '상관생재').
    answer, _term_changes = fix_wealth_generation_term(answer)
    if _term_changes:
        _logger.warning(
            "wealth_generation_term_fixed changes=%s thread=%s", _term_changes, thread_id,
        )
    # ⑤ 한글 AI 티 문체 감사(2026-10-19) — 자동 교정 3종(A-3·A-8·D-1a)만 본문에 반영, 나머지는
    # 로그 전용. 간지·숫자가 변하면 엔진이 교정을 폐기한다(실답 검수는 이 로그로).
    _tell = audit_ai_tells(answer, "chat")
    if _tell.fixes or _tell.findings:
        _logger.warning("ai_tell_audit scope=chat %s thread=%s", _tell.summary(), thread_id)
    answer = _tell.text
    # ⑥ 마무리 질문 제거(2026-11-21 데굴님) — 규칙 8: 답을 질문으로 끝내지 않는다. 지시를 어긴
    # 답의 끝부분 질문 문장만 지우고(평서문 정리는 유지) 로그로 준수율을 본다. 종전(2026-10-19)
    # 에는 질문을 남기고 그 뒤 꼬리 문장을 지웠다.
    _closing = strip_closing_question(answer)
    if _closing.rewritten:
        _logger.warning(
            "closing_question_stripped removed=%s thread=%s", _closing.rewritten, thread_id,
        )
    answer = _closing.text
    return _normalize_ganji_gloss(answer)


def _normalize_ganji_gloss(text: str) -> str:
    """간지 한글 병기의 중첩·중복을 한 번으로 정규화한다(LLM 과글로싱 보정).

    엔진 입력은 순수 한자 간지(甲午·己卯)라 '갑오(甲午(갑오))'·'己卯(기묘)(기묘)' 같은 이중 병기는
    LLM 출력 아티팩트다(2026-06-26 데굴님 지적). 외곽이 한글이면 '갑오(甲午)', 한자면 '甲午(기묘)'로
    collapse하고, 중첩이 여러 겹이어도 수렴할 때까지 반복 적용한다. 점수·간지 값은 바꾸지 않는다.
    """
    prev: str | None = None
    out = text
    while prev != out:
        prev = out
        out = _GLOSS_NEST_KO.sub(r"\1(\2)", out)
        out = _GLOSS_NEST_CH.sub(r"\1(\2)", out)
        out = _GLOSS_NEST_SAME_CH.sub(r"\1(\2)", out)
        out = _GLOSS_DUP_KO.sub(r"\1(\2)", out)
        out = _GLOSS_DUP_CH.sub(r"\1(\2)", out)
    return out


def _normalize_region(phrase: str, known: list[str]) -> str | None:
    """사용자 지명 구를 등재 키('{시도} {시군구}')로 정규화한다.

    완전일치 → 그 키. 아니면 시군구명 접미 일치(예: '수원시'→'경기도 수원시')가 유일할 때만 채택.
    '중구'처럼 여러 시도에 걸쳐 모호하면 None(추측 금지 — 대상 우선 원칙 7과 동일 취지).
    """
    if phrase in known:
        return phrase
    suffix = [k for k in known if k.endswith(" " + phrase)]
    if len(suffix) == 1:
        return suffix[0]
    # 폴백(2026-09-11): '용인 수지'처럼 접미 일치가 안 되는 구어 지명은 지역 엔진 해소기로
    # 시군구 코드를 확정한 뒤 전체 이름으로 등재 키를 찾는다(모호하면 그대로 None).
    try:
        orch = _get_region_orchestrator()
        if orch is None:
            return None
        from saju_shared_types.region_element import RegionLevel

        code, _amb = orch._engine.resolve_region(phrase, RegionLevel.SIG)  # type: ignore[attr-defined]
        if code is None:
            return None
        prof = orch._engine._profiles.get(code)  # type: ignore[attr-defined]
        full = prof.full_name if prof is not None else None
    except Exception:  # noqa: BLE001 — 해소 실패는 미등재와 같게 취급
        return None
    if not full:
        return None
    if full in known:
        return full
    starts = [k for k in known if full.startswith(k)]
    return max(starts, key=len) if starts else None


def _relocation_region_context(
    birth: BirthInput,
    intent: IntentJson,
    today: date,
) -> list[str]:
    """이사 목적지 지역 오행 × 용신 적합(region_fit)을 surface한다(지역 궁합 — 2026-06-18 보완).

    '서울 중구로 이사 — 나랑 맞을까'류에서 빠지던 지역 오행 궁합을 채운다. 점수·판정 미개입,
    참고용 라벨(절대원칙 1·5: 지역오행 사전은 검수 전 초안 — 단정 금지). 미등재·모호 지명이면 빈 줄.
    """
    phrase = intent.constraints.target_region
    if not phrase:
        return []
    try:
        from saju_engines.event_scoring import favorability_map
        from saju_engines.relocation import RelocationResolver

        resolver = RelocationResolver(_DICTS)
        region = _normalize_region(phrase, resolver.known_regions())
        if region is None:
            return []
        chart = calculate(birth.model_copy(update={"reference_date": today}))
        fav = favorability_map(chart)
        yongsin = next((el for el, role in fav.items() if role == "용신"), None)
        if yongsin is None:
            return []
        element = resolver.region_element(region)
        fit = resolver.region_fit([region], {"본인": yongsin})[region]
    except Exception:  # noqa: BLE001 — 지역 적합 실패가 일반 풀이를 막지 않도록
        return []
    label = {1.0: "매우 유리", 0.8: "유리(지역이 용신을 생)"}.get(fit, "중립")
    out = [
        "[지역 오행 적합(참고) — 목적지 지역 오행 × 내 용신. 시군구 단위 검수 전 초안이라 "
        "'유리/중립' 참고로만 녹이고 단정 금지(실제 거주 만족은 생활 여건이 좌우)]",
        f"{region}(오행 {element}) × 용신({yongsin}) → 적합도 {fit} ({label})",
    ]
    # 이동 방위(현재지→목적지) 길흉 — 현재지(location_base)·목적지 좌표가 둘 다 있을 때만(참고).
    # 지역 오행 적합과 별개 축이다(목적지가 용신이어도 가는 방향은 기신일 수 있음).
    base = intent.constraints.location_base
    if base:
        try:
            from saju_engines.region_direction import RegionDirection

            move_dir = RegionDirection(_DICTS).move_direction(base, region)
            if move_dir:
                dir_el, dlabel, reason = RegionDirection(_DICTS).direction_fit(move_dir, fav)
                out.append(
                    "[이동 방위 적합(참고) — 현재지→목적지 방위 × 내 용희기구한. 간방(남동 등)은 "
                    "인접 두 사정의 혼합 전환 방위로 본다(명리 방향 적합). 근사 좌표 8방위 "
                    "초안이라 참고로만 녹이고 단정 금지 — 혼합 방위는 섞인 오행의 길흉을 함께 설명]"
                )
                out.append(
                    f"{base} → {region} 이동 방위 {move_dir}(방위 오행 {dir_el}) → "
                    f"{dlabel} ({reason})"
                )
        except Exception:  # noqa: BLE001 — 방위 산출 실패가 일반 풀이를 막지 않도록
            pass
    return out


def _get_region_orchestrator() -> object | None:
    """지역 추천 오케스트레이터 lazy 싱글턴(P4-A). compiled 미빌드 시 None(graceful)."""
    global _region_orchestrator, _region_orchestrator_init
    if _region_orchestrator_init:
        return _region_orchestrator
    _region_orchestrator_init = True
    if not (_COMPILED_REGION_PROFILES.exists() and _COMPILED_REGION_ADMIN.exists()):
        return None
    from saju_engines.region_element_engine import RegionElementEngine
    from saju_engines.region_geo_stubs import DirectionalFeatureAdapter
    from saju_engines.region_recommendation_orchestrator import (
        RegionRecommendationOrchestrator,
    )

    engine = RegionElementEngine(_DICTS, _COMPILED_REGION_PROFILES, _COMPILED_REGION_ADMIN)
    directional = DirectionalFeatureAdapter(
        _COMPILED_REGION_DIRECTIONAL if _COMPILED_REGION_DIRECTIONAL.exists() else None
    )
    _region_orchestrator = RegionRecommendationOrchestrator(engine, directional)
    return _region_orchestrator


# 하위 단위 추천 요구 — '어느 구·어떤 생활권·어느 동'
# (2026-09-11: 시군구가 해소돼도 그 안의 후보를 추천한다).
_SUBUNIT_REQUEST_RE = re.compile(r"(?:어느|어떤|어디)\s*(?:구|동|생활권|동네)")


def _region_recommendation_context(
    birth: BirthInput,
    intent: IntentJson,
    today: date,
    question: str = "",
) -> list[str]:
    """이사 '지역 추천'(목적지 미지정/시도·수도권 scope)을 시군구 후보로 surface(P4-A 배선).

    특정 시군구 목적지는 _relocation_region_context가 단건 궁합으로 다루므로 여기선 제외한다.
    엔진이 용희기구신×지역오행으로 매칭한 결과(점수·근거·방위)만 LLM에 싣고, LLM은 계산 없이
    '유리/보완성/기류'로 설명한다(절대원칙 1·2·3). 지형 GIS 미반영 1차 추정 — 단정 금지.
    """
    from saju_engines.region_recommendation_orchestrator import resolve_intent_mode
    from saju_shared_types.region_element import RegionLevel, RegionResolution

    orch = _get_region_orchestrator()
    if orch is None:
        return []
    try:
        phrase = intent.constraints.target_region
        base = intent.constraints.location_base
        scope: str | None = None
        if phrase:
            code, _amb = orch._engine.resolve_region(phrase, RegionLevel.SIG)  # type: ignore[attr-defined]
            subunit = bool(_SUBUNIT_REQUEST_RE.search(question))
            if code is not None and not subunit:
                return []  # 특정 시군구 → 단건 궁합 경로가 담당
            if code is not None:
                # 하위 단위 요구('수지 안에서 어떤 생활권') — 해소된 시군구 전체 이름을 범위로.
                _prof = orch._engine._profiles.get(code)  # type: ignore[attr-defined]
                scope = _prof.full_name if _prof is not None else phrase
            else:
                # 시도·수도권·통합시('창원') 등 범위로 해석(미해소 시 엔진이 전국 폴백+노트).
                scope = phrase
        from saju_engines.event_scoring import favorability_map

        chart = calculate(birth.model_copy(update={"reference_date": today}))
        fav = favorability_map(chart)
        if not fav:
            return []
        role_key = {"용신": "yongsin", "희신": "huisin", "기신": "gisin", "구신": "gusin"}
        roles: dict[str, list[str]] = {"yongsin": [], "huisin": [], "gisin": [], "gusin": []}
        for element, ro in fav.items():
            key = role_key.get(ro)
            if key:
                roles[key].append(element)
        if not roles["yongsin"]:
            return []
        # 계산은 읍면동(emd) 단위, 표시는 시군구 grouping(요구사항 1: 동·읍 판별 유지).
        query = orch.build_query(  # type: ignore[attr-defined]
            intent_mode=resolve_intent_mode("이사"),
            roles=roles,
            base_location=base,
            candidate_scope=scope,
            resolution=RegionResolution.EUP_MYEON_DONG,
            top_n=20,
        )
        payload = orch.recommend_payload(query)  # type: ignore[attr-defined]
    except Exception:  # noqa: BLE001 — 지역 추천 실패가 일반 풀이를 막지 않도록
        return []
    surface = payload.get("surface", [])
    regions = payload.get("regions", [])
    if not surface:
        return []
    by_code = {r["region_code"]: r for r in regions}
    out = [
        "[지역 오행 추천(참고) — 내 용희기구신 × 지역 오행 매칭. 읍면동 단위로 계산하고 시군구로 "
        "묶어 표시. 산·하천·해안·DEM 원천 미연결 1차 추정이라 '유리/보완성/기류'로만 녹이고 단정 "
        "금지(실거주 만족은 생활 여건이 좌우). 데이터 미연결 상태에선 '북쪽에 산/배산임수' 류 실제 "
        "지형 주장 금지]"
    ]
    for i, g in enumerate(surface[:5], 1):
        emds = g["top_emd_candidates"]
        rep = by_code.get(emds[0]["region_code"], {}) if emds else {}
        parts = [f"{i}. {g['sigungu_full_name']} 적합 {g['match_score']}"]
        pos = "·".join(
            f"{f['element']}({f['role']})" for f in rep.get("fit_summary", {}).get("positive", [])
        )
        neg = "·".join(
            f"{f['element']}({f['role']})" for f in rep.get("fit_summary", {}).get("negative", [])
        )
        if pos:
            parts.append(f"유리 {pos}")
        if neg:
            parts.append(f"주의 {neg}")
        if rep.get("direction"):
            parts.append(f"방위 {rep['direction']} {rep['direction_fit']}")
        emd_names = ", ".join(c["full_name_ko"].split()[-1] for c in emds[:3])
        if emd_names:
            parts.append(f"세부 {emd_names}")
        out.append(" / ".join(parts))
    if not payload.get("terrain_data_available", False):
        out.append("(지형·풍수 원천 미연결 — 확정도 낮음, 방위·생활 여건과 함께 보세요)")
    return out


# 지역 오행 사실 질문('창원 성산구의 오행은?') — 시군구/지명 + '오행'. 사주·시점 무관 단순 조회.
_REGION_ELEMENT_Q_RE = re.compile(
    r"([가-힣]{2,}\s+[가-힣]{1,}(?:특별자치시|시|군|구)|[가-힣]{2,}(?:특별자치시|시|군|구))"
    r"\s*(?:의|은|는|이|가)?\s*오행"
)
_ELEMENT_KO = {"木": "목(木)", "火": "화(火)", "土": "토(土)", "金": "금(金)", "水": "수(水)"}


def _region_element_fact(question: str) -> str | None:
    """'X 지역의 오행은?' 사실 질문에 지역 엔진 프로파일로 직접 답한다(LLM 미호출).

    지역 오행은 고정 사전계산값이라 사주·시점과 무관한 단순 조회다 — too_broad 안내로 빠지지 않게
    별도 사실 라우트로 처리한다. compiled 미빌드·미등재면 None(일반 흐름), 모호 지명이면 확인 질문.
    """
    m = _REGION_ELEMENT_Q_RE.search(question)
    if m is None:
        return None
    orch = _get_region_orchestrator()
    if orch is None:
        return None
    name = m.group(1).strip()
    engine = orch._engine  # type: ignore[attr-defined]
    code, ambiguous = engine.resolve_region(name)
    if code is None:
        if ambiguous:
            opts = ", ".join(ambiguous[:4])
            return f"'{name}'이 어느 지역인지 모호해요 — 혹시 {opts} 중 어디일까요?"
        return None  # 미등재 → 일반 흐름으로 폴백
    profile = engine.get_profile(code)
    if profile is None or not profile.dominant_elements:
        return None
    doms = [_ELEMENT_KO.get(e, e) for e in profile.dominant_elements[:2]]
    full = profile.full_name or name
    body = f"{full}의 지역 오행은 {doms[0]} 기운이 가장 강해요"
    if len(doms) > 1:
        body += f". 그다음으로 {doms[1]} 기운이 받쳐 주고요"
    body += (
        ". 다만 산·하천·해안 등 지형 GIS 원천이 아직 연결되지 않은 1차 추정값이라 참고로만 봐 "
        "주세요 — 실제 거주 만족은 생활 여건이 더 크게 좌우해요."
    )
    return body


# 질문 도메인 → Topic Builder 모듈(채팅 배선, 옵션1). relocation은 별도 지역/이사 경로가 담당.
_DOMAIN_TOPIC_MODULE = {
    Domain.CAREER: "M07",
    Domain.WEALTH: "M09",
    Domain.HEALTH: "M11",
    Domain.EDUCATION: "M12",
    Domain.RELATIONSHIP: "M01",
}


_KIN_AXIS_MODULE = {"parent": "M04", "child": "M05"}


def _kin_axis_module(intent: IntentJson, question: str) -> str | None:
    """육친 운 질문('부모님 운·자녀운')이고 대상이 본인뿐이면 M04/M05(2026-09-11).

    등록 동반자가 해소돼 대상에 들어 있으면 그 대상 기준 풀이(기존 경로)이므로 교체하지 않는다.
    """
    axis = detect_kin_axis(question)
    if axis is None:
        return None
    if any(s.kind is not SubjectKind.SELF for s in intent.subjects):
        return None
    return _KIN_AXIS_MODULE.get(axis)


def _topic_module_context(
    birth: BirthInput,
    intent: IntentJson,
    today: date,
    future_floor: str | None = None,
    question: str = "",
) -> list[str]:
    """질문 도메인에 해당하는 Topic Builder 모듈을 실행해 확정 신호+정책 톤을 구조 블록에 싣는다.

    채팅 토픽 질문(직업·재물·건강·시험·연애)에서 topic_builder를 실제로 소비한다(옵션1). findings는
    점수 확정값, 모듈 특화 정책 톤(절대원칙 8 가드)을 함께 주입. 비토픽·실패는 graceful(빈 줄).

    future_floor('YYYY-MM')가 주어지면 그 달 이전의 월 findings를 버린다 — 미래지향 질문('언제
    들어올까')에서 토픽 참고 신호가 이미 지난 달을 메인처럼 노출하던 시점 오류 차단(2026-06-30).
    """
    # 사업 계열 사건 키(창업·진행 중 사업·동업)는 M08 business(2026-11-03) — planner 와 같은 기준.
    _business = bool({intent.event_key, *intent.event_keys} & BUSINESS_EVENT_KEYS)
    module_id = (
        _kin_axis_module(intent, question)
        or ("M08" if _business else None)
        or _DOMAIN_TOPIC_MODULE.get(intent.domain)
    )
    if module_id is None:
        return []
    try:
        tr = intent.time_range
        start = tr.start[:4] if tr and tr.start else str(today.year)
        end = tr.end[:4] if tr and tr.end else str(today.year + 5)
        if future_floor and future_floor > start:
            # 월 정밀 start — 빌더의 findings[:5] 절단 **앞에서** 지난 달을 제외한다. 종전엔 절단
            # 뒤 아래 후처리만 있어 올해 1~9월 포화 행이 상위 슬롯을 소모하고 미래 줄이 줄었다
            # (2026-10-26 실답: M01 참고 줄 1개 → 교정 후 2개). `_in_period` 는 'YYYY-MM' start 를
            # 월 키엔 월 정밀로, 연 키엔 연 정밀로 비교한다. 연 단위 start('2027')가 floor 보다
            # 뒤면 그대로 둔다(문자열 비교: '2027' > '2026-10').
            start = future_floor
        chart = calculate(birth.model_copy(update={"reference_date": today}))
        composites = CompositeBuilder(_DICTS).build(
            chart,
            "chat",
            "1.0.0",
            f"{today.isoformat()}T00:00:00+00:00",
            levels={CompositeLevel.YEAR, CompositeLevel.MONTH},
        )
        period = PeriodSpec(start=start, end=end, granularity="year")
        extras: dict = {}
        if module_id in ("M03", "M04", "M05", "M06"):
            tg = getattr(chart.force_analysis, "ten_gods", None)
            if not (tg and tg.distribution):
                return []
            extras["natal_ten_god_dist"] = dict(tg.distribution)
            if module_id == "M05":
                # C7 D2: 자녀성 성별 분기(남명 관살·여명/미상 식상) — M05 만 받는다.
                extras["gender"] = chart.input_summary.get("gender")
        ctx = build_topic_context(module_id, intent.subjects, period, composites, **extras)
    except Exception:  # noqa: BLE001 — 토픽 모듈 실패가 풀이를 막지 않도록(규칙11)
        return []
    findings = ctx.findings
    if future_floor:
        # 월 단위(YYYY-MM) findings 중 현재 달 이전은 제외(연 단위 키는 유지). 미래 질문 시점 정합.
        findings = [
            f
            for f in findings
            if not (
                f.period_key
                and re.fullmatch(r"\d{4}-\d{2}", f.period_key)
                and f.period_key < future_floor
            )
        ]
    if not findings:
        return []
    out = [
        f"[{module_id}·{_TOPIC_MODULES[module_id]} 토픽 신호(참고) — 엔진 확정 점수·근거. "
        "새 수치 생성 금지, 단정 금지]"
    ]
    out += [f"- {f.summary} (점수 {f.score})" for f in findings[:3]]
    module_notes = ctx.style_rules.tone_notes[1:]
    if module_notes:
        out.append("표현 지침(정책): " + " / ".join(module_notes))
    return out


#: 그룹(다인) 택일 표에 싣는 날짜 수 — 단일 택일(top_n=8)과 같다.
_GROUP_DATE_ROWS = 8
#: 방위를 '유리'로 싣는 적합도 문턱(용신 1.0·희신 0.8 — 단일 택일 표의 방위 줄과 같은 기준).
_GROUP_DIRECTION_FIT = 0.7


@dataclass(frozen=True)
class _MemberDays:
    """그룹(다인) 택일의 구성원 1명 산출 — 단일 택일 엔진을 그 사람 명식으로 돌린 결과."""

    label: str
    composites: list
    yongsin: str
    result: DateSelectionResult


def _member_relocation_days(
    b: BirthInput, label: str, intent: IntentJson, req_start: date, scan_end: date, today: date,
) -> _MemberDays:
    """한 구성원 명식으로 창 전체 날짜의 이사 택일 등급·사유를 낸다(단일 택일과 같은 엔진·규칙).

    랭킹 상위만 자르지 않고 창의 모든 날을 돌려받는다(top_n = 창 일수) — 구성원끼리 같은 날을
    나란히 놓으려면 한 사람의 상위 날만으로는 부족하다.
    """
    from saju_engines.event_scoring import favorability_map

    chart = calculate(b.model_copy(update={"reference_date": req_start}))
    if chart.luck_cycles is not None:
        window_daily = daily_luck_window(chart, req_start, scan_end)
        chart = chart.model_copy(
            update={
                "luck_cycles": chart.luck_cycles.model_copy(update={"daily_luck": window_daily})
            }
        )
    comps = CompositeBuilder(_DICTS).build(
        chart,
        label,
        "1.0.0",
        f"{today.isoformat()}T00:00:00+00:00",
    )
    fav = favorability_map(chart)
    yongsin = next((el for el, role in fav.items() if role == "용신"), None)
    constraints = intent.constraints
    result = _get_date_engine().select(
        EventKey.RELOCATION,
        comps,
        req_start.isoformat(),
        scan_end.isoformat(),
        yongsin_element=yongsin,
        reality_constraints=constraints.reality_constraints or None,
        top_n=(scan_end - req_start).days + 1,
        favorability=fav,
        stated_direction=constraints.direction,
        relocation_kind=getattr(intent, "relocation_kind", "home"),
    )
    return _MemberDays(label=label, composites=comps, yongsin=yongsin or "土", result=result)


def _is_date_level_note(note: str) -> bool:
    """날짜 자체의 사실(손없는 날·공휴일)인 택일 사유인가 — 구성원 줄이 아니라 날짜 줄에 싣는다."""
    return note == "손없는 날" or note.startswith("공휴일(")


def _same_birth(a: BirthInput, b: BirthInput) -> bool:
    """같은 출생 정보인가 — 기준일(reference_date)은 요청마다 달라 비교에서 뺀다."""
    return a.model_copy(update={"reference_date": None}) == b.model_copy(
        update={"reference_date": None}
    )


def _unique_member_labels(members: list[tuple[str, BirthInput]]) -> list[tuple[str, BirthInput]]:
    """구성원 라벨 중복을 풀고(같은 별명 2명 → '○○(2)') 같은 출생 정보의 중복 구성원을 뺀다."""
    out: list[tuple[str, BirthInput]] = []
    seen: dict[str, int] = {}
    for label, b in members:
        if any(_same_birth(b, kept) for _, kept in out):
            continue
        seen[label] = seen.get(label, 0) + 1
        out.append((label if seen[label] == 1 else f"{label}({seen[label]})", b))
    return out


def _relocation_group_members(
    base: tuple[str, BirthInput],
    partner: tuple[str, BirthInput] | None,
    companions: list[tuple[str, BirthInput | None]],
    cap: int,
) -> tuple[list[tuple[str, BirthInput]], bool]:
    """그룹(다인) 이사 택일의 구성원 목록 — (구성원, 상한 초과로 뒤를 뺐는가).

    Args:
        base: 기준 대상(라벨, 출생 정보) — 표의 첫 구성원.
        partner: 첨부 칩 상대(없으면 None). 지칭 목록에 같은 사람이 있으면 한 번만 싣는다.
        companions: 질문·칩에서 해소된 동반자(라벨, 출생 정보) — 출생 정보가 없으면 건너뛴다
            (본인 명식으로 대체하지 않는다).
        cap: 기준 대상 외 동반자 상한.
    """
    extra: list[tuple[str, BirthInput]] = [
        (label, b) for label, b in companions
        if b is not None and not _same_birth(b, base[1])
    ]
    if partner is not None and not _same_birth(partner[1], base[1]) and not any(
        _same_birth(partner[1], b) for _, b in extra
    ):
        extra.append(partner)
    return [base, *extra[:cap]], len(extra) > cap


def _relocation_group_block(
    members: list[tuple[str, BirthInput]],
    intent: IntentJson,
    today: date,
    *,
    members_truncated: bool = False,
) -> DateSelectionBlock | None:
    """다인(본인 + 동반자들) 이사 택일 — 구성원별 풀이(2026-11-17 데굴님 결정).

    날짜 하나에 그룹 등급을 엔진이 하나로 정하지 않는다. 구성원마다 단일 이사 택일 엔진(등급
    규칙 포함)을 같은 기간에 돌려 등급·사유를 나란히 싣고, 어느 구성원을 기준으로 고를지는
    사용자에게 맡긴다. 종전에는 본인 + 상대 1명만 받았고, 일 단위 점수·회피일이 첫 구성원의
    일진만으로 계산돼 상대의 기신 천간·충이 표에 반영되지 않았다(M10 `_day_candidates`).

    M10 RelocationResolver 는 월 단위 구성원 이동운 엇갈림 경고에만 쓴다(docs/09 7장). 점수
    가중·등급 규칙은 바꾸지 않는다.

    Args:
        members: (라벨, 출생 정보) 목록 — 첫 항목이 기준 대상(호주). 2명 미만이면 None.
        intent: 택일 질문 intent(기간·현실 제약·지정 방위).
        today: 기준일.
        members_truncated: 동반자 상한(다자 비교 상한과 같다)을 넘어 뒤 구성원을 뺐는가.

    Returns:
        구성원별 줄이 달린 택일 블록. 후보 날이 하나도 없으면 None(호출부가 단일 택일로 폴백).
    """
    from saju_engines.relocation import RelocationResolver
    from saju_shared_types.relocation import RelocationPeriod, RelocationQuery

    members = _unique_member_labels(members)
    if len(members) < 2:
        return None
    req_start, scan_end, window_truncated = _date_scan_window(intent, today)
    days = [
        _member_relocation_days(b, label, intent, req_start, scan_end, today)
        for label, b in members
    ]
    labels = [m.label for m in days]
    constraints = intent.constraints

    # 구성원별 날짜 → 줄. 금기일 규칙으로 후보에서 빠진 날은 [회피] 줄로 되살린다(현실 제약으로
    # 애초에 후보가 아닌 날은 제외).
    lines_by_date: dict[str, dict[str, DateMemberLine]] = {}
    cand_by_date: dict[str, list[DateCandidate]] = {}
    for m in days:
        for c in m.result.candidates:
            lines_by_date.setdefault(c.date, {})[m.label] = DateMemberLine(
                label=m.label,
                recommendation=c.recommendation,
                notes=[
                    *(n for n in c.reasons if not _is_date_level_note(n)),
                    *c.cautions,
                ],
                stem_ten_god=c.stem_ten_god,
                branch_ten_god=c.branch_ten_god,
                stem_role=c.stem_role,
            )
            cand_by_date.setdefault(c.date, []).append(c)
        for a in m.result.avoid_dates:
            day_iso = str(a.get("date"))
            if not reality_allows_day(
                date.fromisoformat(day_iso), constraints.reality_constraints
            ):
                continue
            lines_by_date.setdefault(day_iso, {})[m.label] = DateMemberLine(
                label=m.label, recommendation="avoid", notes=[str(a.get("reason"))],
            )
    # 구성원 전원의 줄이 있는 날만 표 대상(한 사람이라도 값이 없으면 나란히 놓을 수 없다).
    full_dates = [d for d, by in lines_by_date.items() if all(lb in by for lb in labels)]
    if not full_dates:
        return None

    def _count(day_iso: str, grade: str) -> int:
        return sum(1 for ln in lines_by_date[day_iso].values() if ln.recommendation == grade)

    # [추천] 인원이 많은 날 먼저, 같으면 [회피]가 적은 날, 그다음 날짜순. 그룹 합산 점수로
    # 줄 세우지 않는다(누구의 등급을 앞세울지는 사용자의 몫).
    full_dates.sort(key=lambda d: (-_count(d, "recommended"), _count(d, "avoid"), d))
    table_dates = full_dates[:_GROUP_DATE_ROWS]
    ganji_by_date = {
        c.period_key: f"{c.ganji.stem}{c.ganji.branch}"
        for c in days[0].composites
        if c.level is CompositeLevel.DAY
    }

    def _weekday(day_iso: str) -> str:
        return _WEEKDAY_KO[date.fromisoformat(day_iso).weekday()]

    rows: list[DateChoiceRow] = []
    for day_iso in table_dates:
        cands = cand_by_date.get(day_iso, [])
        date_notes: list[str] = []
        for c in cands:
            date_notes += [n for n in c.reasons if _is_date_level_note(n)]
            if c.son_eomneun_nal:
                date_notes.append("손없는 날")
            if c.is_weekend:
                date_notes.append("주말")
            if c.folk_direction_note:
                date_notes.append(c.folk_direction_note)
        finals = [c.scores.final for c in cands]
        rows.append(DateChoiceRow(
            date=day_iso,
            weekday=_weekday(day_iso),
            ganji=ganji_by_date.get(day_iso, ""),
            # 표시·정렬에 쓰지 않는 값(구성원 최종 점수의 평균) — 행 스키마 필수 필드라 채운다.
            score=round(sum(finals) / len(finals)) if finals else 0,
            recommendation=(
                "recommended" if _count(day_iso, "recommended") == len(labels) else "acceptable"
            ),
            notes=list(dict.fromkeys(date_notes)),
            members=[lines_by_date[day_iso][lb] for lb in labels],
        ))

    # 등급 기준·요약 — 사실만 싣는다(모두 [추천]인 날 / 없음, 엇갈리는 날은 사용자 선택).
    basis = _get_date_engine().grade_basis_note(EventKey.RELOCATION, None) or ""
    grade_notes = [
        (basis + " " if basis else "")
        + "등급은 구성원마다 그 사람 명식으로 따로 매겼다 — 날짜 하나에 그룹 전체 등급을 따로 "
        "정하지 않는다."
    ]
    all_rec = [d for d in full_dates if _count(d, "recommended") == len(labels)]
    if all_rec:
        shown = [d for d in all_rec if d in table_dates]
        extra = len(all_rec) - len(shown)
        grade_notes.append(
            "구성원 모두 [추천]인 날: "
            + ", ".join(f"{d}({_weekday(d)})" for d in shown)
            + (f" 외 {extra}일" if extra > 0 else "") + "."
        )
    else:
        grade_notes.append(
            "이 기간에는 구성원 모두 [추천]인 날이 없다 — 첫 문단에서 그 사실을 먼저 밝힌다."
        )
    grade_notes.append(
        "구성원 사이에 등급이 엇갈리는 날은 누구에게 어떤 등급인지 그대로 전한다 — 어느 구성원을 "
        "기준으로 고를지는 사용자가 정한다."
    )

    group_lines: list[str] = []
    # 구성원별 유리 방위(용신·희신 방위)와 공통 방위.
    fav_dirs: dict[str, list[str]] = {}
    for m in days:
        good = [d for d in m.result.directions if d.fit >= _GROUP_DIRECTION_FIT]
        fav_dirs[m.label] = [d.direction for d in good]
        if good:
            group_lines.append(
                f"방위({m.label}): " + ", ".join(f"{d.direction}({d.note})" for d in good)
            )
        # 방위 시점 보정 근거(2026-12-10) — 그 구성원의 대운·세운에 겹쳐 든 용·희신 오행.
        group_lines += [f"방위 보정({m.label}): {note}" for note in m.result.direction_notes]
    common = [d for d in fav_dirs[labels[0]] if all(d in fav_dirs[lb] for lb in labels)]
    group_lines.append(
        "방위(구성원 공통): " + (", ".join(common) if common else "모두에게 유리한 방위는 없다")
    )
    # 표에 싣지 않은 날 가운데 누군가에게 [회피]인 날 — 날짜와 해당 구성원만 짧게.
    off_table = sorted(
        d for d in full_dates[_GROUP_DATE_ROWS:] if _count(d, "avoid") > 0
    )
    if off_table:

        def _avoiders(day_iso: str) -> str:
            return "·".join(
                lb for lb in labels if lines_by_date[day_iso][lb].recommendation == "avoid"
            )

        group_lines.append(
            "표에 싣지 않은 날 가운데 [회피]가 있는 날: "
            + ", ".join(f"{d[5:]}({_avoiders(d)})" for d in off_table)
        )

    # 월 단위 구성원 이동운 엇갈림(M10 그룹 집계) — 경고 줄로만 쓴다.
    query = RelocationQuery(
        group_subjects=[
            SubjectRef(
                kind=SubjectKind.SELF if i == 0 else SubjectKind.COMPANION, label=lb,
            )
            for i, lb in enumerate(labels)
        ],
        period=RelocationPeriod(start=req_start.strftime("%Y-%m"), end=scan_end.strftime("%Y-%m")),
        current_location=constraints.location_base or "미지정",
        candidate_directions=[constraints.direction] if constraints.direction else None,
        relocation_kind=getattr(intent, "relocation_kind", "home"),
        reality_constraints=constraints.reality_constraints,
    )
    resolved = RelocationResolver(_DICTS).resolve(
        query,
        {m.label: m.composites for m in days},
        {m.label: m.yongsin for m in days},
    )
    seen: set[tuple[str, str]] = set()
    group_warnings: list[str] = []
    for mc in resolved.move_dates:
        for w in mc.member_warnings:
            key = (w.subject_label, w.signal)
            if key not in seen:
                seen.add(key)
                group_warnings.append(f"{w.subject_label} — {w.signal}")
    if resolved.group_summary.conflicts:
        group_warnings.append(
            "구성원 이동운이 엇갈리는 달: " + ", ".join(resolved.group_summary.conflicts)
        )

    cautions: list[str] = []
    for m in days:  # 지정 방위 길흉 등 구성원별 안내(엔진 문장 그대로, 라벨만 붙인다)
        cautions += [f"{m.label} — {c}" for c in m.result.cautions]
    if members_truncated:
        cautions.append(
            f"구성원이 많아 앞 {len(labels)}명까지만 실었다 — 나머지 구성원은 따로 물어 달라고 "
            "안내한다."
        )
    if window_truncated:
        cautions.append(
            f"택일은 한 번에 약 한 달 범위만 탐색합니다 — 이번에는 {req_start.isoformat()} – "
            f"{scan_end.isoformat()}를 살폈어요. 그 이후 시기는 원하시는 달(예: "
            f"'{_next_month_label(scan_end)} 이사일')을 지정해 다시 물어봐 주세요."
        )
    # 이사 십성 이유분류 — 의사결정 주체(첫 대상=호주, 대상 우선 원칙 7)의 운으로 분류한다.
    relocation_reasons = _relocation_reason_lines(
        days[0].composites, req_start.strftime("%Y"), req_start.strftime("%Y-%m")
    )
    return DateSelectionBlock(
        purpose_ko=f"이사(구성원별: {'·'.join(labels)})",
        period=f"{req_start.isoformat()} – {scan_end.isoformat()}",
        frame_notes=_week_frame_notes(intent.time_range, EventKey.RELOCATION, today),
        grade_notes=grade_notes,
        rows=rows,
        cautions=cautions,
        group_warnings=group_warnings,
        group_members=labels,
        group_lines=group_lines,
        relocation_reasons=relocation_reasons,
    )


# 대화형 전용 범위 지시 — 질문에 곧장·집중해 답하고 원국 통독을 막는다(리포트는 전체 서술 유지).
_CHAT_SCOPE_DIRECTIVE = (
    "[답변 범위 — 대화형]\n"
    "사용자의 이번 질문에 곧장 답한다. 질문이 특정 시점(그날·그달)이나 특정 주제이면 그 범위에"
    " 집중하고, 원국·성향·신살은 그 답에 꼭 필요한 근거만 골라 한두 줄로 인용한다 — 원국 전체를"
    " 처음부터 다시 설명하지 말 것. 앞 턴에서 이미 말한 내용은 반복하지 않는다. 인사말은 생략한다."
    " 첫 문장은 이번 질문에 대한 답(결론·방향)으로 바로 시작한다 — '회원님은 …한 사주/일간/성향'"
    " 류 명식 공통 묘사로 답변을 열지 말 것(답변마다 같은 자기소개가 반복되는 인상 방지). 명식"
    " 언급이 필요하면 답의 근거로 본문 중간에 짧게 녹인다."
    " 입력에 없는 점수·확률·백분율 수치('98점'·'확률 70%' 류)를 만들어 말하지 않는다 — 강도는"
    " 제공된 표현('신호가 매우 강합니다' 등) 그대로 쓴다. 사용자가 점수 환산을 명시적으로 요청한"
    " 경우에만 상대 강도를 어림 환산하되 정밀 수치가 아니라 감각적 환산임을 밝힌다(2026-07-14"
    " 수치 환각 가드)."
)

# 스레드 내 서두 반복 금지(2026-07-06 테스터 지적) — 직전 답변의 실제 첫 문장을 제시해 같은
# 패턴 서두·판박이 전개 반복을 막는다(리포트 섹션의 동적 서두 차단과 동일 원리, 서술 전용).
_THREAD_OPENING_BAN = (
    "[서두 반복 금지 — 직전 답변의 첫 문장] “{opening}” — 이번 답변을 이 문장과 같은 "
    "패턴·유사 표현으로 시작하지 말 것. 전개 구성도 직전 답변을 그대로 본뜨지 말고, 이번 질문 "
    "고유의 내용으로 서두를 열 것."
)

# 되물음 귀속 오류 차단(2026-09-17 실로그: 직전 답변 말미의 "계약이나 이사 소식이 있으신가요?"를
# 다음 턴에서 "말씀하신 문서 계약이나 이사 계획"으로 사용자 발화처럼 귀속했고, 프로필에 없는
# '전문 엔지니어링 업무'를 지어냈다).
# 명식 범위 주의점 지시(2026-09-17 실로그: '내 사주에서 주의할 점' 이 스레드 직전 시점·사건을 승계해
# '9월 이직 제안' 답으로 이탈). 원국 약점 축으로 고정하고 운은 '켜지는 조건'으로만 연결한다.
_CHART_CAUTION_DIRECTIVE = (
    "[명식 주의점 — 원국 범위] 이번 질문은 특정 시점·사건이 아니라 타고난 명식의 주의점이다. 답의 "
    "축은 ①기신·구신의 작동 역할과 그것이 켜지는 조건 ②과다·결핍 오행과 그 부담(건강 취약 구조 "
    "포함) ③불리 방향의 구조 패턴 ④공망·형충 등 원국 배경이다. 이달이나 특정 달의 사건(이직·계약 "
    "등)으로 답하지 말고, 운은 '어떤 운이 올 때 이 약점이 켜지는가'로만 연결하라. 각 주의점은 관리 "
    "기준(루틴·기준선)과 함께 제시할 것."
)

_THREAD_ATTRIBUTION_RULE = (
    "[귀속 규칙 — 스레드 공통] 직전 답변 끝에서 네가 던진 되물음·제안은 사용자가 말한 사실이 "
    "아니다. 사용자가 그 질문에 답하지 않았다면 그 내용을 '말씀하신 ~'으로 사용자에게 귀속하지 "
    "말 것. 사용자의 직업·상황·계획은 [사용자 제공 사실]이나 이번 질문에 적힌 것만 쓰고, 없으면 "
    "지어내지 말 것."
)

# 직전 답변의 '제안' 표지 — '그래 봐줘' 수락 시 그 제안을 이어가도록 추출하는 단서.
_OFFER_MARKERS = (
    "봐드릴게요",
    "봐드려요",
    "봐 드릴",
    "풀어드릴",
    "짚어드릴",
    "알려드릴",
    "정리해드릴",
    "보고 싶으세요",
    "보고 싶은",
    "말씀해 주시면",
    "말씀해주시면",
    "말씀 주시면",
    "원하시면",
    "이어서",
    "더 자세히",
    "어느 쪽",
    "어느 흐름",
    "중 어느",
    # 되물음형 마감(2026-07-22) — 페르소나가 '…인지 궁금해요'로 답을 끝내는 경우도 offer로
    # 취급해, 사용자의 서술형 답변이 offer-answer 링킹으로 직전 스레드에 이어지게 한다
    # (실로그: '제품형인지 서비스형인지 궁금해요' 뒤 문장형 답변이 NEW→too_broad로 단절).
    "궁금해요",
    "궁금합니다",
    "알려주시면",
    "알려 주시면",
)
# 답변 말미 고지 줄(`※ …`) — offer 추출 시 tail 계산에서 제외한다.
_NOTICE_LINE_RE = re.compile(r"^\s*[※*]\s*")

# 되물음에 대한 답변일 때의 우선 지시(2026-08-04) — 수락('그래/봐줘')이 아니라 네가 던진
# 질문에 사용자가 내용으로 답한 경우다. 수락용 문구를 그대로 쓰면 LLM 이 '제안 수락'으로
# 오해해 사용자의 답 내용을 버리므로 분리한다.
_OFFER_ANSWER_DIRECTIVE = (
    "[중요·되물음 답변 — 다른 표기보다 우선 적용]\n"
    "직전 답변 끝에서 네가 사용자에게 질문했고, 이번 발화는 그 질문에 대한 답이다. 새 질문으로 "
    "취급하거나 범위를 다시 좁혀 달라고 되묻지 말 것. 사용자의 답을 전제로 받아들여 직전 "
    "주제·시점·대상을 그대로 이어 풀어라. 네가 직전에 던진 질문은 다음과 같다: 「{offer}」"
)
# 동의+이어보기('그래 봐줘')일 때, 직전 답변 끝에 제시한 제안을 이어 답하라는 우선 지시.
_OFFER_CONTINUE_DIRECTIVE = (
    "[중요·이어보기 — 다른 표기보다 우선 적용]\n"
    "사용자가 짧은 수락('그래/봐줘')으로 직전 답변의 제안을 받아들였다. 직전 답변 끝에서 네가 먼저 "
    "제안한 바로 그 갈래를 이번 답의 중심으로 곧장 이어서 풀어라 — 같은 분야·맥락을 유지하고, 일반 "
    "총운이나 다른 주제로 새로 시작하지 말 것. 네가 직전에 제안한 내용은 다음과 같다: 「{offer}」"
)


# 요청·질문형 발화 — 직전 되물음에 대한 '답'일 수 없는 형태(명령형 요청·의문형). 슬롯
# 답변('2026년')·
# 서술형 답변('역시 외모지')은 걸리지 않는다.
_REQUEST_OR_QUESTION_RE = re.compile(
    r"[?？]\s*$|추천해|알려\s*줘|알려줘|봐\s*줘|봐줘|풀어\s*줘|어때|돼\s*[?？]?\s*$|될까|되나"
    r"|뭐야|뭐가|무엇|어떤\s|언제|어디|왜\s|괜찮|좋을까|좋아\s*[?？]?\s*$|맞아\s*[?？]?\s*$"
)


def _is_request_or_question(question: str) -> bool:
    """발화가 명령형 요청이나 의문형이면 True — 되물음 답(offer-answer) 지시를 붙이지 않는다."""
    return bool(_REQUEST_OR_QUESTION_RE.search(question.strip()))


def _extract_offer(answer: str) -> str:
    """직전 답변 끝의 제안·되물음 문장을 뽑는다(없으면 '').

    페르소나 규칙상 답변 끝에 후속 제안/질문을 붙이므로 마지막 1~2문장에서 제안 표지가 있는
    부분만 취한다(토큰 가드 300자). 제안이 없으면 빈 문자열 → 이어보기 지시 미적용.

    **질문형 마감**(2026-08-04 실로그): 마커 목록은 제안 어구('짚어드릴까요'·'궁금해요')만
    담고 있어, 페르소나가 사용자에게 직접 묻고 끝낸 경우('…절대 양보할 수 없는 한 가지는
    무엇인가요?')를 하나도 잡지 못했다. 그 결과 last_offer 가 비고 → offer-answer 링킹이
    통째로 죽어 사용자의 답('역시 외모지')이 NEW 로 끊겨 "질문 범위가 넓어요"로 바운스됐다.
    마커를 늘리는 대신 **마지막 문장이 물음표로 끝나면 대기 질문으로 인정**한다.

    - '마지막 문장'으로 한정하는 이유: tail 2문장 전체에 적용하면 본문 중간 수사의문문
      ('이 시기가 정말 좋을까요? 결론적으로는 …')까지 제안으로 잡힌다.
    - `※` 고지 줄은 tail 계산에서 제외한다. 고지가 붙으면 실제 질문이 마지막 문장 밖으로
      밀려나기 때문이다. 고지 지시 자체는 2026-08-24 제거됐지만(사용자 확정 — 반복 고지
      불필요) 히스토리의 과거 답변에는 남아 있으므로 제외 로직은 유지한다.
    """
    if not answer:
        return ""
    body = "\n".join(
        line for line in answer.strip().splitlines() if not _NOTICE_LINE_RE.match(line)
    )
    sents = [s.strip() for s in re.split(r"(?<=[.!?。])\s+|\n+", body.strip()) if s.strip()]
    if not sents:
        return ""
    tail = sents[-2:] if len(sents) >= 2 else sents
    picked = [s for s in tail if any(m in s for m in _OFFER_MARKERS)]
    if sents[-1].endswith("?") and sents[-1] not in picked:
        picked.append(sents[-1])
    return " ".join(picked)[:300].strip()


def _offer_is_question(offer: str) -> bool:
    """추출된 offer 가 사용자에게 던진 질문인가(수락형 제안과 구분)."""
    return offer.rstrip().endswith("?")


def update_thread_offer(
    thread_id: str,
    answer: str,
    store: ConversationStore | None = None,
    engine_slots: dict | None = None,
    system_results: list[ResultSummaryRef] | None = None,
) -> None:
    """백그라운드 생성 완료 후 스레드 last_offer 갱신 — 비동기 경로 offer-slot 링킹 소생.

    베타(로그인+스레드) 경로는 prep(dry-run)이 상태를 저장한 뒤 답변을 백그라운드에서
    생성하므로, 동기 경로 전용이던 last_offer 갱신이 한 번도 실행되지 않아 offer-slot
    후속 링킹('…짚어드릴까요?' 뒤 짧은 되물음)이 죽은 규칙이었다(2026-07-21 데굴님 실로그:
    '12개월 내에는 없어?'가 NEW→too_broad). 동기 경로와 동일 계약: 비offer·실패 답변이면
    ''(자동 만료). 사용자가 답변 생성 중 새 턴을 보내는 드문 경합에선 늦게 끝난 쪽이
    남지만, 폴링 UI 특성상 실사용 영향은 무시 가능. 로드/저장 실패는 무해(링킹만 비활성).

    Args:
        engine_slots: 이번 턴 두 칸 엔진 배정(prep 의 postprocess.entry_slots_engine) — 승계
            저장 1차 원천(2026-10-24).
        system_results: 답변 전달 뒤에 등록할 시스템 결과 참조 — 감사 통과 위험 답이 전달된
            턴의 위험 episode 참조(2026-11-28, 동기 경로와 같은 계약).
    """
    try:
        store = store or ConversationStore()
        state = store.load(thread_id)
        if state is None:
            return
        state.last_offer = _extract_offer(answer)
        if system_results:
            state = ConversationEngine.register_system_results(state, system_results)
        # 시스템 발언 원장 갱신 + shadow 감사 — 비동기 경로도 동기 경로와 같은 계약(2026-10-01).
        _record_answer_commitments(state, answer, thread_id, engine_slots=engine_slots)
        store.save(state)
    except Exception:  # noqa: BLE001 — offer 갱신 실패가 답변 영속을 막으면 안 된다
        _logger.exception("last_offer 갱신 실패 — offer-slot 링킹만 비활성 thread=%s", thread_id)


def _record_answer_commitments(
    state: ConversationState,
    answer: str,
    thread_id: str | None,
    today: date | None = None,
    engine_slots: dict | None = None,
) -> None:
    """답변 확정 후: 추천·판정 문장을 시스템 발언 원장에 병합하고 정정·조건 준수를 shadow 감사한다.

    감사는 로그만 남긴다(재생성·교체 없음 — 2026-10-01 데굴님 결정, 로그 축적 후 교체 정책 별도
    승인). 원장 병합은 번복 이력(superseded)을 보존한다. 실패해도 답변 영속을 막지 않는다.
    진입 사건(입사·이직) 답이면 첫 문단의 '성사 달·움직이는 달'을 `state.entry_slots`에 저장한다
    (2026-10-23 턴 간 승계 — 같은 사건의 시점 후속에 '직전 안내 유지' 지시로 주입).

    Args:
        today: 연도 없는 'N월'을 풀 기준일(미지정 시 오늘).
        engine_slots: 두 칸 엔진 배정(있으면 답 파싱보다 우선, 2026-10-24).
    """
    if not answer:
        return
    _record_entry_slots(state, answer, today or date.today(), thread_id, engine_slots=engine_slots)
    try:
        ctx = state.last_challenge_context or {}
        audit = audit_answer(
            answer,
            is_challenge=bool(ctx.get("challenge")),
            matched_quotes=list(ctx.get("matched") or []),
            excluded_quotes=list(ctx.get("excluded") or []),
        )
        if audit.passed:
            _logger.info(
                "commitment_audit result=pass challenge=%s matched=%d thread=%s",
                bool(ctx.get("challenge")), len(ctx.get("matched") or []), thread_id,
            )
        else:
            _logger.warning(
                "commitment_audit result=violation kinds=%s details=%s thread=%s turn=%s",
                audit.violations, audit.details, thread_id, state.turn_no,
            )
        topic = state.active_topic.value if state.active_topic is not None else None
        state.assistant_commitments = merge_commitments(
            state.assistant_commitments,
            extract_commitments(answer, state.turn_no, topic),
        )
    except Exception:  # noqa: BLE001 — 원장·감사 실패는 답변 영속과 무관
        _logger.exception("assistant_commitments 갱신 실패 thread=%s", thread_id)


# 상황 제약 — 질문 맥락으로 형제 사건을 결정적으로 좁힌다. 묻힌 일반 안내로는 thinking LOW
# LLM이 다단계 추론(무직→이직 불가→이사)을 못 하므로, 감지 시 우선순위 높은 명시 지시를
# 프롬프트 말미에 주입한다(2026-06-14: '2025-08 백수인데 이직으로 단정' 오류 차단).
_UNEMPLOYED_KEYS = (
    "백수",
    "무직",
    "실직",
    "공백기",
    "재취업",
    "구직",
    "쉬고 있",
    "쉬는 중",
    "놀고 있",
)
# 사건형 intent — 내부 분석을 월단위로 하는 게 맞는 이벤트(단계 진행형 progress + 이동형
# hybrid). 연 질문이어도 12개월 후보를 봐야 강한 달을 짚는다(P1, 2026-06-14). str 키로 비교.
_EVENT_MONTHLY = {str(k) for k, t in EVENT_TYPE.items() if t in ("progress", "hybrid")}

# 응답 형식 — '월별' 명시 없이 사건형 연 질문이면 12개월 나열 대신 연간 요약+핵심 달로.
_KEY_MONTHS_DIRECTIVE = (
    "[응답 형식] 이 질문은 월별 표 전체 나열이 아니라 연간 요약 + 핵심 달만 추려 답하라 — "
    "해당 기간을 한 줄로 총평하고, 강하게 작동하는 달과 주의가 필요한 달만 골라 짚는다"
    "(12개월을 모두 나열하지 말 것). 사용자가 '월별'을 명시하면 그때만 전체 표를 서술한다."
)

# 막연한 시점 질문 — 올해부터 10년 연(세운) 단위 흐름 + 대운 교운기 반영 + 연도 지정 유도.
# 특정 연/월 미지정('결혼 때를 알고 싶어' 등)에서 현재 연도 12개월로 좁혀 월을 단정하던 결함
# 보완(2026-06-18 데굴님 지적: 막연한 기간은 년운 중심, 이후 연도 지정으로 상세 유도).
_YEAR_DIGEST_DIRECTIVE = (
    "[응답 형식] 이 질문은 시점이 막연하다(특정 연·월 미지정) — 올해부터 약 10년의 흐름을 "
    "'연(세운) 단위'로 큰 줄기만 짚어라. 12개월 월별 나열·특정 달 단정은 하지 말 것(아직 "
    "범위가 넓다). 각 해가 어느 대운에 속하는지 배경을 깔고, 그 10년 안에서 대운이 바뀌는 "
    "교운기(전환기)가 있으면 그 시기의 갑작스럽고 비자발적인 전환 에너지를 반드시 함께 "
    "반영하라(교운 근접 해일수록 변동 폭이 크다). 강하게 작동하는 해와 주의가 필요한 해를 "
    "골라 총평하라. 마무리 문단을 따로 더 만들지 말고, 시스템 지시의 마지막 정리 안에 "
    "'특정 연도를 지정하면 그 해의 월별 상세를 볼 수 있다'는 안내를 평서문 한 문장으로 "
    "담아라(질문으로 만들지 않는다)."
)

# 대운 단위 질문(2026-10-30) — '지금·다음 대운' 창을 대운표로 확정했을 때의 응답 형식. 10년 digest
# 지시와 같은 결(연 단위·월 단정 금지)이지만 구간을 그 대운으로 고정하고 '시점 막연' 문구를 쓰지
# 않는다.
_DAEWOON_UNIT_DIRECTIVE_TMPL = (
    "[응답 형식 — 대운 단위] 이 질문은 {label} 하나를 묻는다 — 대상 구간은 {lo}–{hi}년이다. "
    "이 대운 전체를 하나의 환경(계절)으로 먼저 총평하고, 그 안의 해들을 '연(세운) 단위'로 큰 "
    "줄기만 짚어라. 12개월 월별 나열·특정 달 단정은 하지 말 것. 구간 밖 연도는 교운(대운 교체) "
    "배경으로만 짧게 언급한다. 마무리 문단을 따로 더 만들지 말고, 시스템 지시의 마지막 정리 "
    "안에 '연도를 지정하면 그 해의 월별 상세를 볼 수 있다'는 안내를 평서문 한 문장으로 "
    "담아라(질문으로 만들지 않는다)."
)

# 전 생애/인생 단계 스캔(2026-08-07 데굴님 승인) — 발동 키워드. C13 단계 어휘(초년/청년/
# 중년/말년/평생)는 파서의 time_range.life_stage로 들어오고, 아래 정규식은 파서가 단계
# 어휘로 잡지 않는 전 생애 표현('살면서', '내 인생에서' 등)을 보강한다.
#: 2026-10-29 — '제 인생에 좋은 대운은 언제'가 월 단위 시기 탐색으로 빠지던 결함:
#: 제·저의·나의 인생 추가.
_LIFETIME_RE = re.compile(r"평생|일생|인생\s*전체|살면서|죽기\s*전|(?:내|제|저의|나의)\s*인생")
# 전 생애 표 상한 — 발견된 연 후보 중 표에 올릴 연도 수(Top 8~12 승인안의 상한)와
# 10년 구간당 상한. 값·선별 로직은 lifetime_scan 엔진으로 승격(2026-08-13 — 리포트
# F-14 생애 변곡점 연표와 공용). 채팅 동작 불변(같은 상한·같은 알고리즘).
_LIFETIME_TABLE_MAX_YEARS = CHAT_TABLE_MAX_YEARS
_LIFETIME_PER_DECADE_CAP = PER_DECADE_CAP
# 원거리 시점 창의 온디맨드 세운 보강 폭 상한(연) — 기존 매직넘버(_lo_y + 11)를 상수화
# (2026-08-07, 동작 불변). 전 생애 스캔은 이 상한을 쓰지 않는다(위 lifetime 경로).
_FAR_WINDOW_MAX_YEARS = 12


# 선별 로직은 lifetime_scan 엔진의 정본을 쓴다(테스트·기존 호출부 호환 별칭).
_select_lifetime_years = select_lifetime_years


def _lifetime_directive(
    stage: str, lo_year: int, hi_year: int, this_year: int, lo_age: int, hi_age: int
) -> str:
    """전 생애/인생 단계 스캔의 응답 형식 디렉티브(2026-08-07 데굴님 승인안).

    구성: 대운 큰 흐름 배경 → (있으면) 과거 후보 회고·적중 확인 유도 → 미래 후보
    전망(Activation Window·단정 금지). 표 밖 연도의 '신호 없음' 단정과 100세 초과
    서술을 금지하고, 100세 초과 요청은 한 줄 안내로 끊는다.

    Args:
        stage: 인생 단계 라벨('평생'/'초년'/'청년'/'중년'/'말년').
        lo_year: 창 시작 연도. hi_year: 창 끝 연도. this_year: 올해(과거/미래 분리 기준).
        lo_age: 단계 시작 나이. hi_age: 단계 끝 나이.

    Returns:
        프롬프트 트레일링에 붙일 디렉티브 문자열.
    """
    scope_label = (
        f"평생(출생–약 100세, {lo_year}–{hi_year}년)"
        if stage == "평생"
        else f"{stage}({lo_age}–{hi_age}세 무렵, {lo_year}–{hi_year}년)"
    )
    parts = [
        f"[응답 형식 — 인생 단계 스캔] 이 질문의 대상 구간은 {scope_label}이다. "
        "먼저 이 구간을 지나는 대운들의 큰 흐름(환경의 계절)을 배경으로 깔고, 제공된 "
        "후보 연도들을 그 배경 위에서 짚어라. 12개월 월별 나열·특정 달 단정은 하지 말 것."
    ]
    if lo_year < this_year:
        parts.append(
            f"{this_year}년 이전의 후보 연도는 이미 지난 시기다 — '이런 흐름이 지나갔을 "
            "시기'로 회고하라(단정 금지). "
            f"{this_year}년 이후의 후보 연도는 '사건이 확정되는 해'가 아니다 — 사건명은 "
            "그대로 쓰되 '이직이 거론될 수 있는 해'처럼 가능성형으로 표현하라(확정 어미만 금지)."
        )
    else:
        parts.append(
            "후보 연도는 '사건이 확정되는 해'가 아니라 '관련 에너지가 활성화되는 "
            "창'이다 — 반드시 가능성·기류로 표현하라."
        )
    parts.append(
        "표에 오른 연도는 신호가 상대적으로 강해 선별된 해다 — 표에 없는 해를 '아무 "
        "일 없는 해'로 단정하지 말 것. 백세 이후는 다루지 않는다 — 요청받아도 '풀이는 "
        "백세까지를 기준으로 본다'고 한 줄로만 안내하라. 마무리 문단을 따로 더 만들지 "
        "말고, 시스템 지시의 마지막 정리 안에 '어느 해(또는 시기)를 지정하면 그 시기를 "
        "자세히 볼 수 있다'는 안내를 평서문 한 문장으로 담아라(질문으로 만들지 않는다)."
    )
    return " ".join(parts)

# 이사 해석 — 십성(이사 유형·이유)과 용신/기신(이사 길흉)을 분리시킨다. LLM이 천간의 기신
# 역할로 이사 '유형'을 설명하던 오류(2026-06-18 데굴님 지적: 甲을 정관이 아닌 기신으로만 서술)를
# 차단. 판정 우선순위 메모리(길흉=용신/기신, 사건종류=십성)를 프롬프트로 강제한다.
_RELOCATION_REASON_DIRECTIVE = (
    "[중요·이사 해석 규칙 — 다른 표기보다 우선 적용]\n"
    "이사의 '유형·이유·집 성격'은 [이사 이유·집 성격 — 십성 분류] 블록을 1차 근거로 삼아라. "
    "들어온 운의 '천간 십성'이 어떤 결의 이사인지를 정한다(예: 정관=직장·검증된 집·사회적 기준, "
    "편재=교통·상권·생활권, 정인=권리안정·임시거처) — 그 블록의 십성 라벨을 그대로 풀어 서술하라. "
    "천간의 용신·희신·기신·구신 역할은 그 이사의 '길흉(유리/불리)'만 가르는 축이다. "
    "같은 천간이라도 '무슨 이사인가'는 십성으로, '좋은가/나쁜가'는 용신·기신으로 답하라 — "
    "둘을 섞어 기신/희신으로 "
    "이사 '유형·이유'를 설명하지 말 것. 해당 기간에 이사 신호가 약하거나 없으면, 먼저 '이 시기엔 "
    "뚜렷한 이사 신호가 없다'고 밝힌 뒤 '다만 만약 이사를 한다면, 들어온 천간이 OO(십성)이라 △△한 "
    "이유의 이사가 될 가능성이 있다'처럼 조건부 유형으로 짧고 분명하게 서술하라. 발생 단정은 금지."
)

# 이사 목적지 명시 질문 — '언제 옮기나(타임라인)'가 아니라 '이 지역·이 방향이 나에게 맞는 이동인가'.
# 특정 목적지(target_region)를 대고 적합성을 물으면 10년 연 단위 나열로 답이 채워지던 결함 차단
# (2026-06-25 데굴님 지적: 지역오행·방위 의도가 묻히고 10년 풀이만 반복).
_RELOCATION_DESTINATION_DIRECTIVE = (
    "[중요·이사 목적지 질문 — 다른 표기보다 우선 적용]\n"
    "사용자가 특정 목적지를 명시하고 '그곳으로 옮기는 게 나에게 맞는·이로운 이동인지'를 물었다. "
    "답의 중심을 두 가지에 둘 것: ①[지역 오행 적합] — 그 지역 오행이 내 용신과 맞는 터전인지 "
    "②[이동 방위 적합] — 현재지→목적지 이동 방위가 길한 방위(용신·희신)인지 부담 방위(기신·구신)"
    "인지. 이 둘로 '이 지역·이 방향으로의 이동이 내 운을 살리는 이로운 이동인지'를 먼저 분명히 "
    "답하라 — 두 블록이 '참고' 표기여도 답의 핵심으로 다루되 단정은 피해 '유리/주의/중립'으로 "
    "풀고, 목적지 오행이 용신이어도 이동 방위는 기신일 수 있으니 둘을 구분해 설명하라. 연도별 "
    "흐름은 '굳이 옮긴다면 어느 해가 무난한지'의 보조 배경으로만 한두 줄 곁들이고, 10년 연 단위 "
    "나열로 답을 채우지 말 것."
)

#: 기준 시점 대비 날짜 관계를 한국어로. 어휘는 파서 사전(`time_parser._DAY_WORDS`)을
#: 역인덱스로 재사용한다 — 같은 말이 파싱 쪽과 서술 쪽에서 갈라지지 않게 한다.
_DAY_OFFSET_LABEL: dict[int, str] = {
    **{v: k for k, v in _TP_DAY_WORDS.items()}, -1: "어제", -2: "그제",
}


def _relative_day_label(target: date, today: date) -> str:
    """대상 날짜가 오늘 기준 언제인지 — '오늘'·'내일'·'모레'·'5일 뒤'·'3일 전'.

    LLM 이 날짜만 보고 그 날을 '오늘'로 부르던 결함(2026-08-06)의 대응이다. 지칭을
    계산으로 확정해 넘기고, 서술은 그 말을 그대로 쓰게 한다.
    """
    delta = (target - today).days
    if delta in _DAY_OFFSET_LABEL:
        return _DAY_OFFSET_LABEL[delta]
    return f"{abs(delta)}일 {'뒤' if delta > 0 else '전'}"


# 특정일(단일 날짜) 질문 — 당일 중심 상세 서술 강제(2026-07-22 테스터 신고: '9/30 이사
# 주의점'에 월·연 기간 기운 서술이 답을 채우고, 당일 지침은 두루뭉술하게 흐려지던 결함).
# 서술 전용 — 위 [해당 일 운세] 블록(엔진 계산값)이 함께 주입된다.
#
# 블록명은 실제 헤더와 같아야 한다(2026-08-06). 예전에는 이 문구가 `[해당 일 일운]` 을
# 가리켰는데 그런 헤더는 어디에도 없었다 — 끊어진 참조였다.
#
# 기준 시점 대비 관계({relative})를 함께 준다. 날짜만 주면 LLM 이 그 날을 '오늘'로
# 부르는 일이 잦았다(실측: '내일' 질문 17건 중 5건이 답변에서 '오늘'로 지칭).
_SINGLE_DAY_FOCUS_DIRECTIVE = (
    "[중요·특정일 질문 — 다른 표기보다 우선 적용]\n"
    "사용자가 특정한 '그 날'({date} = 기준 시점 대비 {relative})을 물었다. 그 날을 "
    "지칭할 때 이 관계를 그대로 쓰고, 오늘이 아닌 날을 '오늘'이라고 부르지 마라. "
    "답의 중심은 그 날이다: 위 [해당 일 운세] "
    "블록의 간지·길흉·십성을 1차 근거로, {focus} 월·연 단위 "
    "기운 서술은 배경 설명 한두 줄로만 제한하고, 질문받지 않은 다른 기간의 흐름을 늘어놓지 "
    "말 것 — 질문 창 밖의 다른 해 흐름(내년 용신운 등)은 위로·전망용으로도 언급 금지. "
    "제공된 데이터에 없는 간지 상호작용(합·충·형 성립 여부)을 임의로 계산해 "
    "서술하는 것은 금지 — 근거 블록에 있는 신호만 쓰라.{solar_month_note}"
)
#: 특정일 지시문의 답 초점 — 다가오는 날(오늘 포함)은 그 날 할 일, 이미 지난 날은 그 날 흐른
#: 기운(2026-12-03 실답: "어제 내 운세는 어땠어?"에 회고 모드와 '그 날 실행할 행동 지침'이 함께
#: 붙어 지시가 엇갈렸고, 시제 없는 '12월 2일 운세 알려줘'는 지난 날에 할 일을 지시받았다).
_SINGLE_DAY_FOCUS_AHEAD = (
    "그 날 실행할 행동 지침을 구체적 단위(계약·서류 확인, 금전 지출, 이동 동선·일정 관리, "
    "컨디션·감정 관리 등)로 정리하라."
)
_SINGLE_DAY_FOCUS_PAST = (
    "그 날은 이미 지났다 — 그 날 어떤 기운이 흘렀는지를 지난 일로 풀고('…였을 것으로 보여요'), "
    "그 날 할 일을 앞날의 지시처럼 쓰지 말 것. 그 날 있었던 일의 결과를 물었으면 그 날의 "
    "간지·길흉·십성을 근거로 그 결과 쪽을 답하라."
)
#: 복수 날짜가 모두 지난 날일 때 덧붙이는 말(특정일 지시문과 같은 기준).
_MULTI_DAY_PAST_NOTE = (
    " 물은 날은 모두 이미 지났다 — 날짜별 흐름을 지난 일로 풀고, 그 날 할 일을 앞날의 지시처럼 "
    "쓰지 말 것."
)
# 복수 명시 일자·짧은 일 범위(2026-10-02 데굴님 승인) — 날짜별 동일 깊이 + 비교 결론 강제.
# 실답 결함: "10월 7일과 9일은 어때?"에 7일만 풀고 "9일 세부 정보는 제공되지 않았다"로 넘김.
# 서술 전용 — 날짜별 [해당 일 운세]·[해당 날짜들 일운] 블록(엔진 계산값)이 함께 주입된다.
_MULTI_DAY_FOCUS_DIRECTIVE = (
    "[중요·복수 날짜 질문 — 다른 표기보다 우선 적용]\n"
    "사용자가 여러 날({dates})을 각각 물었다. 각 날을 지칭할 때 이 관계를 그대로 쓰고, 오늘이 "
    "아닌 날을 '오늘'이라고 부르지 마라. 답은 날짜별로 나눈다: 날짜마다 위 날짜별 일운 블록"
    "([해당 일 운세]·[해당 날짜들 일운]·[해당 기간 일별 흐름]·[질문한 날짜의 일운])의 그 날 "
    "간지·길흉·십성을 1차 근거로 그 날의 흐름과 행동 지침을 같은 깊이로 "
    "풀고, 마지막에 어느 날이 어떤 목적에 더 나은지 비교 결론을 한 단락으로 낸다. 한 날만 풀고 "
    "다른 날을 '정보가 없다'·'제공되지 않았다'로 넘기는 것은 금지 — 모든 날의 자료가 위에 있다. "
    "묻지 않은 사이 날·월·연 흐름은 배경 한두 줄로만 제한하고, 제공된 데이터에 없는 간지 상호작용"
    "(합·충·형 성립 여부)을 임의로 계산해 서술하는 것은 금지 — 근거 블록에 있는 신호만 쓰라."
)
# 기간×과업 점검(2026-07-22 테스터 요청 형식 — "8~9월 인테리어·대출 진행 중 문제점 체크").
# 과업 명사 + 점검 질문 + 명시 창이면 과업별 소제목 구조를 강제한다(서술 전용).
_TASK_NOUNS = ("대출", "인테리어", "공사", "계약", "잔금", "입주", "서류", "이직 준비", "이사 준비")
_RISK_CHECK_RE = re.compile(r"주의|조심|문제|체크|점검|리스크|잘\s*진행|챙겨야|확인해야")
# 질문 속 월 구간 표현('8~9월'·'8월과 9월'·'8월부터 9월') — 확정 일정 날짜(9/30)가 단일일로
# 파싱돼도 과업 점검 창은 이 구간이다(2026-07-22: '9/30 이사 결정, 8~9월 대출·인테리어 주의점'
# 이 특정일 경로에 흡수돼 과업 점검 구조가 안 나오던 결함).
_MONTH_SPAN_RE = re.compile(
    r"(\d{1,2})\s*(?:~|∼|-)\s*(\d{1,2})\s*월"
    r"|(\d{1,2})\s*월\s*(?:과|부터|에서|하고|,)\s*(\d{1,2})\s*월"
)
_TASK_RISK_CHECK_DIRECTIVE = (
    "[중요·기간 과업 점검 — 다른 표기보다 우선 적용]\n"
    "사용자가 특정 기간({start}~{end}) 동안 진행할 과업({tasks})의 점검을 요청했다. 답을 "
    "과업별 소제목으로 나눠 구성하라: 각 과업마다 ①그 과업이 걸린 절기월의 엔진 신호(제공 "
    "데이터만) ②일어날 수 있는 구체적 문제 ③실무 체크포인트(서류·일정·비용 확인 단위)를 "
    "짧게 제시한다. 질문 창 밖의 다른 해·다른 달 흐름은 위로·전망용으로도 언급하지 말고, "
    "과업과 무관한 일반 운세 서술로 채우지 말 것. 서술할 때 네 층위를 구분하라: 사용자가 "
    "밝힌 사실 / 엔진이 산출한 운 신호 / 일반 절차상 점검 항목 / 아직 모르는 정보. 진행 "
    "단계가 확인되지 않은 과업은 단정하지 말고 '신청 전이라면 …을, 이미 진행 중이라면 …을 "
    "확인하라'처럼 단계 분기로 안내할 것."
)

# 구설 소재·당사자 프레임 가드(2026-08-11 데굴님 승인) — "지금은 가족적인 문제로 인해
# 구설이 심해"가 '가족 간의 오해나 구설'·'가족의 요구'로 재해석된 실사용 오류. 원인
# 표지(로 인해/때문에/탓에)로 구설류 어휘와 연결된 질문이면, 사용자가 밝힌 인과 구조
# (소재)와 갈등 당사자를 구분하는 서술 전용 디렉티브를 주입한다(점수·판정 불변).
# 문장 경계([.?!\n])를 넘는 인과 서술은 미지원(P0) — 같은 문장 안의 순방향(원인→구설)·
# 역방향(구설→원인) 두 어순만 잡는다.
_GOSSIP_WORDS = r"구설|논란|소문|루머|뒷말|악플|스캔들|입방아"
_GOSSIP_CAUSE_FORWARD_RE = re.compile(
    rf"([^.?!\n]+?)(?:로\s*인해|때문에|탓에)[^.?!\n]*?(?:{_GOSSIP_WORDS})"
)
_GOSSIP_CAUSE_REVERSE_RE = re.compile(
    rf"(?:{_GOSSIP_WORDS})[^.?!\n]*?[는데니고서,]\s*([^.?!\n]+?)\s*(?:때문|탓)"
)
_GOSSIP_TOPIC_FRAME_DIRECTIVE = (
    "[중요·구설 해석 규칙 — 소재와 당사자 구분]\n"
    "사용자는 '{cause}'이(가) 원인이 되어 구설(주변에서 도는 말)이 이는 상황을 말했다. "
    "밝힌 인과 구조를 그대로 보존하라 — 그것은 구설의 소재(원인)이지 갈등의 상대방이 "
    "아니다. 사용자가 당사자 간 다툼을 직접 말하지 않는 한, 원인에 등장한 인물·집단"
    "(가족 등)과의 갈등·요구·화해 구도로 재해석하지 말고('가족 간 갈등'·'가족의 요구' 같은 "
    "표현 금지), 외부에서 도는 말(평판·소문)이 언제 가라앉고 그때까지 어떻게 처신할지를 "
    "중심으로 서술하라. 마무리 정리도 사용자가 말하지 않은 사실(다툼·요구의 존재)을 "
    "전제하지 말 것."
)


def _gossip_cause_clause(question: str) -> str | None:
    """구설 질문의 원인 절 추출(없으면 None).

    같은 문장 안에서 원인 표지와 구설류 어휘가 연결된 경우만 인정한다. 순방향
    ("가족 문제로 인해 구설이…")을 먼저 보고, 없으면 역방향("구설이 심한데 가족 문제
    때문이야")을 본다. 원인 절은 디렉티브에 그대로 인용되므로 앞뒤 공백·구두점만
    정리하고 과도하게 길면 뒤쪽 30자만 남긴다.
    """
    m = _GOSSIP_CAUSE_FORWARD_RE.search(question)
    if m is None:
        m = _GOSSIP_CAUSE_REVERSE_RE.search(question)
    if m is None:
        return None
    cause = m.group(1).strip(" ,·…~\t")
    return cause[-30:] if cause else None

# 특정일의 절기월 앵커 — 질문일이 양력 달과 다른 절기월에 속할 때만 붙는다(2026-07-22
# 데굴님 지적 재발: 7/4는 소서(7/7) 전이라 甲午월(라벨 2026-06) 소속인데 '7월 운'으로 서술).
_SINGLE_DAY_SOLAR_MONTH_NOTE = (
    " 그 날이 속한 절기월은 {ganji}월(라벨 {label})이다 — 양력 {cal_month}월이지만 절기 "
    "경계상 {ganji}월 기운이 적용된다. 월 기운은 반드시 이 절기월 기준으로 서술하고, 다른 "
    "절기월(그 다음 달 등)의 기운을 그 날에 적용하거나 '양력 달 이름 운세'로 뭉뚱그리지 말 것."
)

# 부부 공동 이사 질문 — 세대주(호주)가 누구인지에 따라 기준 명식이 달라지므로 두 갈래 분리
# 풀이를 강제한다(2026-07-22 데굴님 지시). 서술 전용 — 점수·판정·엔진 경로 불변. 배우자
# 명식은 [대상별 명식] 블록(pairwise)의 엔진 계산값만 근거로 하며, 블록 밖 간지 관계를 LLM이
# 계산하는 것은 금지(절대원칙 1·2 — fail-closed 안내로 대체).
_RELOCATION_HOJU_SPLIT_DIRECTIVE = (
    "[중요·이사 세대주(호주) 분리 풀이 — 다른 표기보다 우선 적용]\n"
    "이사·입주 판단은 전통적으로 세대주(호주) 사주를 중심으로 본다. 이 대화에서는 누가 "
    "세대주인지 확인되지 않았으므로 답을 반드시 두 갈래로 나눠 각각 풀이하라: "
    "① '{self_label}'이(가) 세대주인 경우 — 본문의 본인 기준 엔진 분석(시기 신호·상호작용·"
    "용신 역할)을 근거로. ② '{companion_label}'이(가) 세대주인 경우 — [대상별 명식] 블록의 "
    "'{companion_label}' 명식 구조와 현재 대운·세운 정보만 근거로 서술하되, 그 블록에 없는 "
    "간지 관계·월별 신호를 임의로 계산하거나 지어내지 말 것. 월 단위 정밀 신호가 필요하면 "
    "'{companion_label} 기준의 상세 시기 풀이는 그분 사주로 별도 확인이 필요하다'고 안내하라. "
    "두 갈래의 결론이 다르면 그 차이를 명확히 밝히고, 공통 주의점(계약·문서·일정·지출 관리)은 "
    "묶어서 한 번에 제시하라. 누가 세대주인지 추측하거나 단정하지 말 것."
)

_UNEMPLOYED_DIRECTIVE = (
    "[중요·상황 제약 — 다른 어떤 표기보다 우선 적용]\n"
    "질문 맥락상 사용자는 현재 직장이 없다(백수·공백기). 따라서 '이직·직업 변화'는 성립할 수 "
    "없다 — 표·종합에서 '이직'이 우세로 표기된 달이라도 그 이동·변동 에너지는 반드시 '이사'로 "
    "해석하고, 그 달을 '재취업'의 답으로 삼지 말 것. 재취업(취업·합격)은 '취업·합격'이 실제로 "
    "우세한 달에서만 지목하라."
)

# 비정직원(계약직·프리랜서·무급가족종사) 고용형태 — '직장운'에 '취업'도 대상이 된다.
_NONREGULAR_FORMS = frozenset({"계약직", "프리랜서", "무급가족종사"})
# 재직을 전제하는 사건 — 이직·승진. 무직·비정규면 '취업'으로 확장 해석한다.
_PRESUPPOSE_EMPLOYED = frozenset({"career_change", "promotion"})
# 직장운 맥락(재직 전제 사건)에서 대상이 비정직원일 때 — 취업을 핵심 대상에 포함.
_CAREER_NONREGULAR_DIRECTIVE = (
    "[중요·상황 제약 — 우선 적용]\n"
    "대상은 현재 정직원이 아니다(무직·계약직·프리랜서 등). 따라서 '직장운'은 이직·승진뿐 아니라 "
    "'취업·합격'(새 직장 진입)이 핵심 대상이다. 이직·승진이 우세한 달이라도 재직을 전제하지 말고, "
    "'취업·합격'이 실제로 우세한 달을 함께 '취업 가능 시기'로 짚어라. 당락 등 단정은 금지."
)

# 생활형 횡재(로또·연금복권·소액 주식 등) — 일상적 재미·소액 시도 맥락. 번호 요청('로또 번호')은
# query_parser에서 OUT_OF_SCOPE로 이미 거부된다(여기 도달 = 흐름·시기 질문). CLAUDE.md 절대원칙 8
# (2026-06-20 개정): 생활형 횡재는 시기·흐름·유불리·태도를 자유롭게 풀되, 하드 가드만 유지.
# 강한 횡재 키 — 단독으로 생활형 횡재(재미·소액·추첨) 맥락이 확정되는 어휘.
_LIFESTYLE_WINDFALL_KEYS = (
    "로또",
    "복권",
    "연금복권",
    "경마",
    "토토",
)
# 약한 횡재 키 — 소액·재미로도, 자산 운용으로도 쓰이는 어휘. 투자 표지가 없을 때만 횡재로 본다
# (2026-09-01 실로그: '주식의 장기 투자가 실제 내 이익으로 돌아올까?'가 '주식' 한 단어로 횡재
# 판정돼 답 전체가 '오늘 복권 한 장' 프레임으로 흘렀다). 청약은 추첨형 선발 코어와 별개로
# 여기서는 어휘 판정만 한다.
_LIFESTYLE_WINDFALL_WEAK_KEYS = (
    "주식",
    "코인",
    "비트코인",
    "펀드",
    "청약",
)
# 투자 표지 — 약한 키와 함께 나오면 생활형 횡재가 아니라 재물 운용·축적 질문이다.
_INVESTMENT_MARKERS = (
    "장기", "중장기", "투자", "수익률", "수익", "이익", "손실", "원금", "자산", "포트폴리오",
    "적립", "배당", "매도 시점", "손절", "익절", "물타기",
)
_LIFESTYLE_WINDFALL_DIRECTIVE = (
    "[생활형 횡재 — 표현 자유 우선 적용]\n"
    "이 질문은 로또·연금복권·소액 주식 같은 '생활형 횡재'다. 과도한 면책·경고를 반복하지 말고, "
    "재물 흐름·유리한 시기·임하는 태도(소액·분산·재미로)를 따뜻하고 자연스럽게 풀어라. "
    "용신/기신과 운의 유입 십성으로 '언제가 더 편안한지', 그 시기가 '유리한지/부담인지'를 "
    "구체적으로 짚어도 된다. 다만 다음만은 지킨다: ①구체적인 번호·종목을 찍어 주지 않는다 "
    "②'당첨된다/수익 확정' 같은 결과 단정은 하지 않는다(가능성·기류로) "
    "③전 재산 투입 등 과몰입은 권하지 않는다. "
    "이 세 가지 밖에서는 위축되지 말고 평소 운세처럼 충분히 이야기하라. "
    # 2026-12-20 실답 교정 — 세 답 모두 첫 문장·중간·맺음에서 손실·지갑 경고를 되풀이했다.
    "첫 문장은 물은 것(어느 날·어느 달·가능성)에 대한 답으로 시작하고, 부담·손실·주의 이야기는 "
    "답 전체에서 한 번만 하며 맺음에서 되풀이하지 말 것."
)


# 횡재운이 드는 '해'를 묻는 질문(연 단위 탐색) 전용 — 2026-12-21 실답 교정. [연도별 흐름]의 강도
# 순위는 모든 사건을 합친 순서라, 그 표만 있으면 횡재와 무관한 해(사업·계약 신호가 강한 해)를
# 횡재의 해로 들게 된다(달 쪽의 '달 고르기' 줄과 같은 까닭). 해를 고르는 엔진 값은 [횡재 조건
# 대조]의 해마다의 줄이다. 블록이 실렸을 때만 붙인다.
_WINDFALL_YEAR_PICK_DIRECTIVE = (
    "[해 고르기 — 횡재] 사용자는 횡재운이 드는 해를 물었다. 해를 꼽을 때는 위 [횡재 조건 대조]의 "
    "세운 줄에서 '횡재 유입 표지'나 '계기'가 적힌 해를 먼저 들고, 같은 줄에 주의가 적혀 있으면 그 "
    "주의를 함께 말할 것. [연도별 흐름]의 강도 순위는 모든 사건을 합친 순서라 횡재의 해를 고르는 "
    "기준이 아니다 — 그 표는 고른 해의 전반 흐름을 덧붙일 때만 쓴다. 유입 표지가 적힌 해가 "
    "없으면 표지 없는 해를 횡재의 해로 지어내지 말고, 그 사실을 한 번 짚은 뒤 받침이 드는 대운과 "
    "기반이 좋은 해를 들어 말할 것."
)
# 로또를 사는 방향을 물은 질문 전용(2026-12-24 데굴님 제공 풀이) — 방향 질문은 [방향 질문 답 구성]이
# 연지 기준 방위판의 목적별 표로 답을 짜게 하는데, 그 표에는 로또 목적이 없다. 천살 대운 안이라
# [12신살 관점의 로또 풀이]에 구입 방향 줄이 실렸을 때만 붙여, 그 줄(일지 기준)이 답의 첫 자리에
# 오게 한다. 천살 대운이 아닌 명식의 방향 질문은 종전 그대로다(이 지시가 붙지 않는다).
_LOTTO_DIRECTION_DIRECTIVE = (
    "[로또 구입 방향 — 답 구성] 사용자는 로또를 사는 방향을 물었다. 첫 문장은 위 [12신살 관점의 "
    "로또 풀이]의 '구입 방향' 줄(일지 기준)로 답하고, [방향 질문 답 구성]의 ①기본 방향 자리에도 이 "
    "방향을 쓴다. 연지 기준 방위판의 목적별 표에는 로또 목적이 없으니 그 표의 다른 목적 방향을 "
    "로또 방향으로 옮겨 말하지 말 것. 이 방향은 12신살 풀이 한 가지의 방법이며 당첨의 확정이 "
    "아니다 — 소액·재미의 범위로 말할 것."
)
#: `windfall_sinsal_lines` 의 구입 방향 줄 머리 — 천살 대운 안('in')일 때만 선다.
_LOTTO_DIRECTION_LINE_HEAD = "- 구입 방향: "


# 투자·자산 운용 질문 전용 — 횡재에서 빠진 주식·코인·펀드 질문이 일반 재물 풀이로 떨어지면
# 절대원칙 8의 하드 가드(종목 픽·수익 확정·과몰입)가 사라지므로, 가드는 그대로 두고 주제만
# '재물 운용·축적 흐름'으로 고정한다. 시간 범위는 [답변 지평] 디렉티브가 따로 소유하므로
# 여기서 다시 정하지 않는다(단일 소유). 페르소나·점수·판정에는 개입하지 않는다.
_INVESTMENT_FLOW_DIRECTIVE = (
    "[재물 운용 질문 — 주제 고정]\n"
    "이 질문은 복권·소액 재미가 아니라 투자·자산 운용의 흐름을 묻는 것이다. 답의 중심은 "
    "재성(정재·편재)의 세력과 용신 여부, 운에서 재성·식상·비겁이 들어오는 시기가 축적에 "
    "유리한지 소모·유출로 기우는지, 그리고 이 명식이 꾸준히 쌓는 쪽인지 단기 회전이 맞는 "
    "쪽인지다. 복권·당첨·오늘 하루의 길흉·구매 장소 같은 횡재 프레임은 쓰지 않는다. "
    "다음은 지킨다: ①특정 종목·코인·상품을 찍어 주지 않는다 ②'수익이 난다/원금을 회복한다' "
    "같은 결과 단정은 하지 않는다(가능성·기류로) ③전 재산 투입 등 과몰입은 권하지 않는다."
)


def _wealth_context(intent: IntentJson) -> bool:
    """재물 도메인 또는 횡재·재물 변화 이벤트 의도인가."""
    return intent.domain is Domain.WEALTH or str(intent.event_key) in (
        "windfall",
        "wealth_change",
    )


def _has_investment_marker(question: str) -> bool:
    """질문에 투자·자산 운용 표지가 있는가."""
    return any(m in question for m in _INVESTMENT_MARKERS)


def _lotto_round_directive(
    intent: IntentJson, question: str, today: date, date_block: DateSelectionBlock | None,
) -> str | None:
    """로또 질문에 판매 회차(일~토) 사실을 싣는다 — 주 단위 택일이 아닌 질문용(2026-10-04).

    주 단위 택일은 택일 블록 '기간 기준' 줄이 이미 회차를 알려 주므로 중복하지 않는다. 그 밖의
    로또 질문('내일 사도 돼?'·'이번 주말'·'일주일 안에')은 질문 기간이 두 회차에 걸칠 수 있어,
    오늘이 속한 회차 구간을 엔진이 계산해 준다(LLM이 요일·회차를 셈하지 않게). 판정·점수에는
    개입하지 않는다. 연금복권 등 다른 복권은 추첨 요일이 달라 대상이 아니다.

    Returns:
        지시문 문자열, 로또 질문이 아니거나 택일 블록이 이미 회차를 실었으면 None.
    """
    tr = intent.time_range
    framed = tr is not None and tr.week_frame == WEEK_FRAME_SUN_SAT
    is_lotto = "로또" in question or (framed and intent.event_key is EventKey.WINDFALL)
    if not is_lotto:
        return None
    if date_block is not None and any("회차" in n for n in date_block.frame_notes):
        return None
    r_start = today - timedelta(days=(today.weekday() + 1) % 7)  # 오늘이 속한 회차의 일요일
    r_end = r_start + timedelta(days=6)
    return (
        "[로또 회차 기준 — 엔진 계산값]\n"
        "로또는 일요일부터 토요일 저녁 판매 마감 전까지 산 분량을 그 주 토요일 저녁에 추첨한다. "
        f"오늘 {today.isoformat()}({_WEEKDAY_KO[today.weekday()]})이 속한 회차는 "
        f"{r_start.isoformat()}(일) – {r_end.isoformat()}(토)이고, "
        f"{(r_end + timedelta(days=1)).isoformat()}(일)부터는 다음 회차다. "
        "언급하는 날이 어느 회차에 드는지 이 구간으로 구분해 말하고, 서로 다른 회차의 날을 "
        "'같은 주'로 묶지 않는다. 토요일은 '저녁 판매 마감 전'에 사야 그 회차에 들어간다."
    )


def _is_lifestyle_windfall(intent: IntentJson, question: str) -> bool:
    """생활형 횡재 질문 여부 — 재물/횡재 의도 + 생활형 키워드(번호 요청은 이미 정책 거부됨).

    강한 키(로또·복권 등)는 단독으로 횡재. 약한 키(주식·코인·펀드·청약)는 투자 표지가 없을
    때만 횡재로 본다 — '주식운 어때'는 횡재, '주식 장기 투자 수익 날까'는 재물 운용 질문.
    """
    if not _wealth_context(intent):
        return False
    if any(k in question for k in _LIFESTYLE_WINDFALL_KEYS):
        return True
    return any(k in question for k in _LIFESTYLE_WINDFALL_WEAK_KEYS) and \
        not _has_investment_marker(question)


def _wealth_trailing_years(
    intent: IntentJson,
    year_digest_years: Sequence[int],
    candidate_periods: Sequence[str],
    today: date,
    max_years: int = WEALTH_STORAGE_MAX_YEARS,
) -> list[int]:
    """말미 재물 블록(재물 창고·횡재 조건 대조)이 다룰 세운 연도.

    질문 시점 범위 → 연 단위 흐름의 해 → 사건 후보 기간 → 올해(입춘 기준) 순으로 처음 있는 것을
    쓴다. 상한(`max_years`, 기본 `WEALTH_STORAGE_MAX_YEARS`)을 넘는 긴 범위(앞으로 10년·평생
    질문)는 올해부터 앞 여섯 해(상한만큼)만 본다 — 지난 해부터 세면 기간 줄의 기준 해가 과거로
    밀린다(올해 이후가 없으면 범위의 앞 여섯 해).

    Args:
        intent: 질문 의도(시점 범위를 읽는다).
        year_digest_years: 연 단위 흐름 요약이 다루는 해.
        candidate_periods: 사건 후보의 기간 라벨('YYYY'·'YYYY-MM'·'YYYY-MM-DD').
        today: 기준일.
        max_years: 해 수 상한 — 횡재 조건 대조 블록은 10해(`WINDFALL_CHAT_MAX_YEARS`)까지 본다.
    """
    from saju_engines.ipchun_boundary import sewoon_year_of_day

    tr = intent.time_range
    bounds = wealth_storage_years(
        [getattr(tr, "start", None) or "", getattr(tr, "end", None) or ""]
    )
    if bounds:
        years = list(range(bounds[0], bounds[-1] + 1))
    elif year_digest_years:
        years = list(year_digest_years)
    else:
        years = wealth_storage_years(candidate_periods) or [sewoon_year_of_day(today)]
    if len(years) > max_years:
        now = sewoon_year_of_day(today)
        years = ([y for y in years if y >= now] or years)[:max_years]
    return years


def _is_investment_flow(intent: IntentJson, question: str) -> bool:
    """투자·자산 운용 질문 여부 — 약한 횡재 키 + 투자 표지(강한 횡재 키가 있으면 횡재 우선)."""
    if not _wealth_context(intent):
        return False
    if any(k in question for k in _LIFESTYLE_WINDFALL_KEYS):
        return False
    return any(k in question for k in _LIFESTYLE_WINDFALL_WEAK_KEYS) and \
        _has_investment_marker(question)


# 사고수(事故數) 해석 지식팩(2026-07-23 데굴님 제공 강의 자료 증류) — 사고·안전 질문에서
# 답이 건강 일반론·재물 잡탕으로 흩어지지 않고 '사고'라는 주제 축으로 모이게 한다.
# 원자료의 살(煞)·귀신·조상 서사는 서비스 정책상 배제하고, 명리 신호 축 4개
# (이동 역마 충형 / 문서 인성 충극 / 통제력 관성 손상·태왕 고집 / 외부 유입 대비)만 남겼다.
# LLM은 제공된 후보·형충회합 근거에 붙여서만 각 축을 언급한다(엔진 계산 우선 원칙).
# 직업 분야·직종·적성 질문(2026-09-10 데굴님 제공 자료 — dictionaries/career_fields.json). 시점형
# 이직 답으로 흐르지 않게 답의 축을 '어떤 기능·방식으로 일하는가'에 고정한다.
_CAREER_FIELD_DIRECTIVE = (
    "[직업 분야 풀이 — 분야·직종·적성 질문 전용]\n"
    "이 질문은 '언제'가 아니라 '어떤 분야·직무'를 묻는다. 첫 문단에서 [직업 분야 근거]의 두드러진 "
    "십성·배합을 근거로 가장 유력한 직업군 2–3개를 이름으로 답하고, 각각 '어떤 기능과 방식으로 "
    "일하는가'(생산·표현·거래·관리·통제·탐구·전승 중 무엇)로 이유를 붙일 것. '제안·기회가 들어오는 "
    "통로'가 있으면 원국 적성(어떤 일이 맞나)과 현재 운의 통로(어떤 쪽에서 제안이 오기 쉬운가)를 "
    "구분해 서술하고, 시점 서술은 한두 문장의 보조로만 둘 것(월별 타이밍 분석으로 흐르지 말 것). "
    "금지: '재성이 많으니 사업가'식 단정, 특정 십성이 있어서 적성 확정·없어서 부적합이라는 표현, "
    "'X격이면 Y직업' 고정, 근거 블록에 없는 직업군 추가. 직업명은 여러 십성 기능이 겹치므로 "
    "'개발자=한 십성' 같은 일대일 고정을 피하고, 같은 직업군 안에서도 조건(일간 감당력·용희신·"
    "배합)에 따라 강조점이 달라짐을 짚을 것. 학파별 배속 차이가 있는 참고 해석임을 한 문장으로 "
    "밝히되 면책 반복은 금지. [간지론 관점] 블록(직업 유형 축·궁위 우선·관성 위치·업종·사업 "
    "시기)이 "
    "있으면 '간지론에서는 …로 본다'는 학파 서술로 한 문단 덧붙일 것 — 직장형/상업형은 판정이 "
    "아니라 '결이 맞는 방식'이며, 억부 용신 풀이와 합산·상쇄하지 말고 나란히 둘 것. 2단계 프로필의 "
    "실제 직업·고용형태가 있으면 그것이 사실이고 유형 축은 결 설명으로만 쓸 것."
)
_ACCIDENT_RISK_KEYS = ("횡액", "다치", "다칠", "부상", "낙상", "골절")
_ACCIDENT_RISK_DIRECTIVE = (
    "[사고수 풀이 — 사고·안전 위험 질문 전용]\n"
    "이 질문의 주제는 '사고 위험'이다. 재물·직업 등 다른 주제로 흩어지지 말고, 아래 축 중 "
    "**제공된 후보·근거(충·형·기신 시기, 위험 신호 블록)에 실제로 존재하는 축만** 골라 "
    "'주의가 필요한 시기와 장면'으로 풀어라. 근거에 없는 축은 언급하지 않는다.\n"
    "①이동·교통 축: 역마(연지·일지 삼합국 기준)가 충·형으로 흔들리는 시기나 寅巳申 삼형이 "
    "성립하는 시기는 이동 중 돌발·차량·낙상 같은 횡액성 주의 시기다(寅申巳亥 글자 보유만으로는 "
    "역마로 보지 않는다). 방어운전·일정 여유·무리한 이동 자제처럼 실행 "
    "가능한 대비로 연결하라.\n"
    "②문서·계약 사고 축: 인성(문서·도장·보증)이 기신운·재성운에 충극당하는 시기는 계약서·"
    "보증·도장·명의 관련 실수나 사기 주의 시기다. 원국에 인성이 과다한데 인성운이 겹치면 "
    "부동산·매매 문서를 특히 꼼꼼히. '보증은 서지 않기, 도장 찍기 전 한 번 더 확인' 같은 "
    "구체 습관으로 안내하라.\n"
    "③통제력 축: 관성(제어 장치)이 충·극으로 손상되는 시기이거나 비겁·식상 태왕으로 신강한 "
    "구조면, 내 속도와 고집이 사고를 부르는 장면(조언을 안 듣고 밀어붙이다 탈)이 된다. "
    "구조가 그렇다면 '결정 전에 남의 말을 한 번 더 듣는 습관'을 처방으로 제시하라.\n"
    "④외부 유입 축: 아무리 조심해도 상대 과실처럼 통제 밖에서 오는 변수는 있다 — 이 축은 "
    "겁주기가 아니라 보험·정기 점검·안전 습관 등 '대비'로만 짧게 서술한다.\n"
    "출력 순서(3층 분리 — 한 문장에 섞지 마라, 2026-07-23 데굴님 승인 D-1): "
    "①전통 해석 — '전통적으로 …로 해석하기도 합니다' 형으로, 제공된 위험 신호 블록의 "
    "classicalInterpretation·구조 패턴의 전통 해석 문구를 활용해 감추거나 완화하지 말고 전달 "
    "②이번 판정의 근거 — 원국의 어떤 관계가 운의 무엇과 다시 충·형을 이루는지, 제공된 근거로만 "
    "③현실 확인 항목 — exposureCheckItems·노출 예시를 활용해 '실제로 운전·보증·기계 작업이 "
    "많다면 주의 수준을 높이라'는 조건문으로 ④보호·반대 신호 — 같은 기간의 합·생조 등 "
    "완화 신호가 있으면 함께 ⑤사용자가 확인할 사항 목록. "
    "지나친 완화 금지: '조금 조심하면 아무 문제 없습니다'·'큰 걱정 마세요'식으로 위험을 상쇄해 "
    "숨기지 마라 — 전통 해석은 그대로 전하되 발생 단정만 하지 않는 것이 원칙이다. "
    "횡액 질문·suddenAdversitySummary가 있으면: '횡액'을 단독 사건으로 말하지 말고, '예상하지 "
    "못한 변수(이동 사고·분실·컨디션 저하 등)가 같은 시기에 겹칠 가능성을 묶어 전통적으로 "
    "횡액수라 부른다'로 풀며 반드시 구성 위험을 함께 나열하라. "
    "금지: '사고가 난다/안 난다' 같은 발생·시점 단정 금지('주의가 필요한 시기' 프레임으로). "
    "살(煞)·귀신·조상 등 초자연 원인 서술 금지(신살은 제공된 데이터에 있는 것만, 공포 조장 "
    "금지). 질문 기간이 길면(수년–10년) 주의 시기를 2–3개로 압축하고, 나머지 기간은 비교적 "
    "평온하다는 균형도 함께 말하라."
)


# 강한 주의 시기 근거 질문(2026-10-10 데굴님 승인) — 답을 [원국 건강 취약 구조] 블록의 강한 주의 줄
# [근거]로만 한정한다. 실로그: '2031년 F-2 코드의 근거'가 총운으로 라우팅돼 巳亥충·亥亥형·원진·
# 공망을 근거처럼 끌어왔다(실제 근거는 취약 장기 재공격·대운 중첩).
# 2026-12-07 데굴님 지시(직접 표기): 코드 문장은 더 나가지 않는다. 예전 답(10-07~12-06)에서 '코드
# F-n'을 본 사용자가 뜻을 물으면 사전의 코드 풀이(사건 종류)를 그대로 알려 준다.
_SEVERE_CODE_EVIDENCE_HEAD = (
    "[강한 주의 시기 근거 질문] 사용자는 예전 답변에 나간 코드(F-n) 표기의 뜻이나 근거를 묻고 "
    "있다. 예전에는 사건 종류를 코드로만 적었고, 지금은 코드 없이 문장으로 직접 안내한다. "
    "코드의 뜻: "
)
_SEVERE_CODE_EVIDENCE_TAIL = (
    " 뜻을 물으면 이 풀이를 그대로 알려 주고 '크게 주의할 필요가 있습니다' 꼴로 맺을 것. 근거는 "
    "[원국 건강 취약 구조] 블록의 해당 연도 강한 주의 줄에 적힌 [근거](어느 운 글자·오행이 취약 "
    "장기·일간을 어떻게 건드리는지, 대운·세운 중첩, 본인 생애 분포 상위 비율)만으로 구성할 것. "
    "그 해의 총운·직업·재물·관계 서술과, 다른 블록의 충·형·합·원진·공망·신살을 근거로 끌어오는 "
    "것은 금지. 의료 진단이 아니며 병명을 예로 들 때는 [근거]에 적힌 장기 계열 안에서 "
    "가능성형으로만 말하고, 일어난다고 확정하지 말 것"
    "(가능성형). 수명·생사 어휘(사망·죽음·생명 위험 등)는 쓰지 말 것. 해당 연도에 강한 주의 줄이 "
    "없으면 그 해에는 강한 주의 표지가 없다고만 답할 것."
)


def _severe_code_evidence_directive() -> str:
    """강한 주의 시기 근거 질문 지시문 — 코드 풀이는 사전(`severe_event_codes.json`)에서 가져온다.

    Returns:
        머리말 + 코드 풀이(`코드 F-1 = …; 코드 F-2 = …`) + 근거 한정 지시. 사전이 없으면 풀이
        자리에 '사전 없음'을 적어 LLM 이 뜻을 지어내지 않게 한다.
    """
    from saju_engines.health_vulnerability import severe_code_legend

    legend = "; ".join(severe_code_legend()) or "(풀이 사전 없음 — 뜻을 추측하지 말 것)"
    return f"{_SEVERE_CODE_EVIDENCE_HEAD}{legend}.{_SEVERE_CODE_EVIDENCE_TAIL}"


def _is_severe_code_question(question: str) -> bool:
    """예전 코드 표기(F-n)의 뜻·근거 질문 여부 — 파서와 같은 정규식(SSOT)."""
    return bool(SEVERE_CODE_QUESTION_RE.search(question))


def _is_accident_risk_question(question: str) -> bool:
    """사고·안전 위험 질문 여부 — '사고'는 경계 정규식(매수·동형어 차단), 나머지는 부분문자열."""
    return bool(ACCIDENT_SAGO_RE.search(question)) or any(
        k in question for k in _ACCIDENT_RISK_KEYS
    )


# 큰 결정(결혼·이혼) 타이밍 — 운 저점이면 보류 권고(궁합 자료: 운이 안 좋을 땐 인생을 바꿀 결정을
# 미루라, 조급함이 신호). 결정 어미가 동반된 결혼·이혼 질문에만 적용한다.
_BIG_DECISION_KEYS = ("결혼", "이혼", "재혼", "파혼", "헤어")
_DECISION_MARKERS = (
    "할까", "말까", "해도", "좋을까", "결정", "하는 게", "하는게", "해야",
    # 2026-12-29 — "결혼 날짜 잡아도 될까"·"식 올려도 될까"·"결혼 미룰까"가 안 잡히던 공백.
    "잡아도", "올려도", "미룰", "미뤄", "서둘",
)
# P0-3 재설계(2026-08-21, 상담 결론 의미론): '저점인가' 판정을 LLM에 위임하던 술어를
# 코드로 옮기되, 산출을 셋으로 분리한다 — ①사건 국소(event-local) 불리 근거가 있으면 보류
# 권고 ②배경 저점만 있으면 배경 사실 언급으로 한정(저점 단독은 보류 근거 금지 — INV-B:
# luck은 비거부권) ③둘 다 없으면 차분한 검토. "전체 운이 저점"≠"이 결정을 미루는 게 낫다".
_BIG_DECISION_COMMON = (
    "'반드시 하라/하지 마라'식 단정·운명론은 금지 — 가능성·권유로만. "
    "결정의 책임은 본인에게 있음을 존중하라."
)
_BIG_DECISION_HEAD = "[큰 결정 타이밍 — 결혼·이혼 등 인생을 바꾸는 결정]\n"
# 배경 저점 판정에 쓰는 월 등급 라벨(luck_label 기준 — 혼합 등급은 저점으로 세지 않는다).
_LOW_LUCK_GRADES = ("강한 기신운", "기신운(부분)")


_HEDGE_SENT_SPLIT_RE = re.compile(r"(?<=[.!?요네다])\s+")


def _hedge_density(answer: str) -> tuple[int, int]:
    """유보 어미('수 있') 포함 문장 수와 전체 문장 수 — P1-b 관측 전용(판정·수정 없음)."""
    sents = [s for s in _HEDGE_SENT_SPLIT_RE.split(answer) if s.strip()]
    return sum(1 for s in sents if "수 있" in s), len(sents)


def _big_decision_directive(
    cands: list[LlmEventCandidate], overview_rows: list[MonthOverviewRow],
    extra_reasons: Sequence[str] = (),
) -> str:
    """큰 결정 보류/검토 디렉티브 — 엔진 판정 기반 3분기(코드가 판정, LLM은 표현만).

    event-local 불리 근거(결실 뉘앙스 unfavorable/검토월/결과 유불리 불리)가 있을 때만
    보류 권고를 지시한다. 배경 저점(기신운 등급)은 단독으로 보류 근거가 될 수 없고
    배경 사실로만 언급하게 한다(INV-B·INV-F — 역할 일괄 투영의 action 층 재생산 방지).

    `extra_reasons` 는 후보 밖에서 엔진이 확인한 사건 국소 불리 근거다 — 결혼 결정 질문이 가리킨
    해가 세운의 일지 충 해일 때의 근거(`marriage_decision_window.clash_reason`, 2026-12-29). 대운
    충은 배경이라 여기에 오지 않는다.
    """
    local_reasons: list[str] = list(extra_reasons)
    if any(c.result_nuance == "unfavorable" for c in cands):
        local_reasons.append("결실·실속 불리(천간 흉신)")
    if any(c.review_month for c in cands):
        local_reasons.append("검토월(계약 유지력 낮음)")
    if any(c.favorability_ko == "불리(결과 주의)" for c in cands):
        local_reasons.append("결과 유불리 '불리'")
    cand_periods = {c.period for c in cands}
    low_luck = any(
        row.luck_grade in _LOW_LUCK_GRADES and (not cand_periods or row.period in cand_periods)
        for row in overview_rows
    )
    if local_reasons:
        return (
            _BIG_DECISION_HEAD
            + f"이 시기 후보에 불리 판정({' · '.join(local_reasons)})이 엔진에서 확인됐다. "
            "결정을 서두르지 말고 '시간을 견디며 뒤로 미루는 것'을 권하라(조급함 자체가 "
            "신호). 무엇이 불리한지(조건·결실·유지력)를 근거 그대로 짚어 주라. "
            + _BIG_DECISION_COMMON
        )
    if low_luck:
        return (
            _BIG_DECISION_HEAD
            + "전반 배경 기운이 낮은 구간(기신운 등급)이라는 엔진 판정은 있으나, 이 결정 "
            "자체의 불리 근거는 확인되지 않았다. 배경 저점은 배경 사실로만 언급하고 그것만을 "
            "이유로 보류를 권하지 말 것 — 결정의 유불리는 후보 신호가 있는 대목에서만 "
            "판정하라. 서두를 이유가 없다는 톤으로 차분한 검토를 안내하라. "
            + _BIG_DECISION_COMMON
        )
    return (
        _BIG_DECISION_HEAD
        + "큰 결정은 시기를 함께 보되, 제공된 후보·운 데이터에 이 결정을 미룰 불리 근거는 "
        "확인되지 않았다 — 차분히 검토해도 좋다고 안내하라. 없는 불리 신호를 균형을 위해 "
        "만들어 붙이지 말 것. " + _BIG_DECISION_COMMON
    )


def _is_big_decision(intent: IntentJson, question: str) -> bool:
    """결혼·이혼 등 인생 결정 질문 여부 — 결혼/이혼 키워드 + 결정 어미."""
    rel_ctx = intent.domain is Domain.RELATIONSHIP or any(k in question for k in _BIG_DECISION_KEYS)
    has_decision = any(m in question for m in _DECISION_MARKERS)
    return rel_ctx and any(k in question for k in _BIG_DECISION_KEYS) and has_decision


# 인연·만남 시기 질문 — 도메인 관계 또는 연애·배우자 키워드(GENERAL로 분류돼도 키워드로 보강).
_RELATIONSHIP_KEYS = (
    "연애",
    "연인",
    "인연",
    "애인",
    "짝",
    "배우자",
    "결혼",
    "재혼",
    "소개팅",
    "이상형",
    "남친",
    "여친",
    "남자친구",
    "여자친구",
    "솔로",
    "썸",
)


def _is_relationship_context(intent: IntentJson, question: str) -> bool:
    """관계(연애·결혼·인연) 맥락 질문 여부 — GENERAL로 분류돼도 키워드로 보강한다."""
    return intent.domain is Domain.RELATIONSHIP or any(k in question for k in _RELATIONSHIP_KEYS)


# 관계 신호 beta 노출(슬라이스 1) — 3축 라벨·가드 지시문.
_REL_BETA_ACT = {"strong": "강", "moderate": "중", "weak": "약", "low": "미약"}
_REL_BETA_STAB = {"favorable": "우호", "neutral": "중립", "adverse": "불리"}
_RELATIONSHIP_BETA_DIRECTIVE = (
    "위 [관계 신호(beta)] 블록은 아직 사람 감수 전의 잠정 관측값이다. '활성'은 관계 영역이 "
    "움직이는 에너지의 세기일 뿐 결혼·이별의 확정이 아니다. 성사 여부·현실 접촉·공식화는 "
    "아직 판정하지 않으므로 단정하지 말고, 활성·유지 우호도·종료압력 세 흐름만 자연어로 참고해 "
    "부드럽게 설명한다. beta·잠정 관측 같은 내부 상태 고지 문구는 답변에 노출하지 않는다"
    "(2026-08-24 사용자 확정 — 반복 고지 불필요)."
)


def _relationship_beta_block(signals: list) -> str | None:
    """관계 벡터 3축 요약 → LLM 입력용 beta 블록(평가된 3축만·간지 미노출)."""
    if not signals:
        return None
    lines = ["[관계 신호(beta) — 잠정 관측치, 확정 아님]"]
    for s in signals:
        act = _REL_BETA_ACT.get(s.activation_band or "", s.activation_band or "관측")
        stab = _REL_BETA_STAB.get(s.stability_sign or "", "관측 안 됨")
        sep = _REL_BETA_ACT.get(s.separation_band or "", "관측 안 됨")
        lines.append(f"- {s.label}: 관계 활성 {act} · 유지 우호도 {stab} · 종료압력 {sep}")
    return "\n".join(lines)


# 관계 위험 dev beta 노출(슬라이스 3 — RELATIONSHIP_RISK_BETA_EXPOSE) — 도메인·밴드만.
_REL_RISK_DOMAIN_LABEL = {
    "finance": "재물",
    "career": "일·직장",
    "contract_legal": "계약·법적",
    "health_safety": "건강·안전",
    "relationship": "관계",
    "relocation": "이동·이사",
    "selection": "선발·경쟁",
}
# PRESSURE→주의 에너지, INCIDENT_RISK→사건 가능 신호. VULNERABILITY는 위험 엔진 규격상
# 사용자에게 별도 사건처럼 노출하지 않으므로 beta 블록에서도 제외한다.
_REL_RISK_KIND_BAND = {
    "pressure": "주의 신호",
    "incident_risk": "사건 가능 신호",
}
_RELATIONSHIP_RISK_BETA_DIRECTIVE = (
    "위 [관계 주의 신호(beta)] 블록은 아직 사람 감수 전의 미검증 잠정 관측값이다(calibration "
    "감수·증거 계약 미완). '주의 신호'는 그 관계 영역에서 신경 쓸 에너지가 있다는 방향일 뿐 "
    "사고·갈등·이별의 확정이 절대 아니다. 구체적 사건·날짜·상대에 대한 단정, 불안 조장·과장은 "
    "금지하고, 미평가 축(성사·공식화 등)은 언급하지 않는다. 도메인·강도 흐름만 부드럽게 참고해 "
    "예방적·차분한 톤으로만 설명한다. beta·잠정 관측 같은 내부 상태 고지 문구는 답변에 노출하지 "
    "않는다(2026-08-24 사용자 확정 — 반복 고지 불필요)."
)


def _relationship_risk_beta_block(candidates: list) -> str | None:
    """live 관계 유래 위험 후보 → dev beta 블록(도메인·밴드만·구체 사건 미노출).

    확률·구체 사고·날짜·상대는 노출하지 않는다. 활성(적격·미억제) 후보 중 PRESSURE·
    INCIDENT_RISK만 (도메인, 밴드) 단위로 dedup 후 최대 4건. 없으면 None.
    """
    seen: set[tuple[str, str]] = set()
    rows: list[tuple[str, str]] = []
    for c in candidates:
        if getattr(c, "suppressed_by_specificity", None):
            continue
        if getattr(getattr(c, "eligibility_status", None), "value", "eligible") != "eligible":
            continue
        band = _REL_RISK_KIND_BAND.get(getattr(getattr(c, "kind", None), "value", ""))
        if band is None:  # VULNERABILITY 등 — 사용자 비노출
            continue
        dom = _REL_RISK_DOMAIN_LABEL.get(
            getattr(getattr(c, "domain", None), "value", ""), None)
        if dom is None:
            continue
        key = (dom, band)
        if key in seen:
            continue
        seen.add(key)
        rows.append(key)
    if not rows:
        return None
    lines = ["[관계 주의 신호(beta) — 미검증 잠정 관측치, 사건 확정 아님]"]
    for dom, band in rows[:4]:
        lines.append(f"- {dom} 영역: {band}")
    return "\n".join(lines)


# 인연 출처 질문 — '주변 사람 vs 새로운 사람' 류(기존 지인이냐 새 인연이냐).
_PARTNER_SOURCE_KEYS = (
    "주변",
    "지인",
    "아는 사람",
    "아는사람",
    "소개",
    "새로운 사람",
    "새 사람",
    "새사람",
    "처음 보는",
    "처음보는",
    "기존",
    "원래 알",
    "어디서 만나",
)


def _is_partner_source_question(question: str) -> bool:
    """'기존 지인 vs 새 인연' 출처를 묻는 질문 여부."""
    return any(k in question for k in _PARTNER_SOURCE_KEYS)


_MEETING_TIMING_DIRECTIVE = (
    "[인연·만남 시기 — 만남은 택일이 아니다]\n"
    "연인·배우자를 '언제' 만나는지는 일정처럼 고르는 택일이 아니다. 특정 달을 선택지로 나열하거나 "
    "약한 달·기신 달을 끌어와 '○월에도 신호가 있지만…'처럼 곧장 무르지 말 것. 제공된 운에서 가장 "
    "유리한 시기 하나만 골라 연·반기·계절 단위로 제시하라(불리한 시기는 굳이 언급하지 않는다). "
    "또 '어디서·어떤 경로로' 만나는지는 사주로 단정할 수 없다 — 출장지·교육현장 같은 구체적 장소를 "
    "지어내지 말고 활동 성향 정도의 경향으로만(단정 금지) 가볍게 언급하라."
)


# 이혼 상담 — 사유 severity 분기(궁합 자료: 외도·폭력=회복 어려움 / 성격·건강=극복 가능).
#: 표지는 `marital_counsel.DIVORCE_WORDS`(이혼·별거·파혼·졸혼, 2026-12-18 졸혼 추가).
_DIVORCE_KEYS = DIVORCE_WORDS
_DIVORCE_SEVERITY_DIRECTIVE = (
    "[이혼 상담 — 사유별 결]\n"
    "이혼 고민이면 사유의 결을 구분해 설명하라: 외도·폭력처럼 신뢰·안전이 깨지는 문제는 "
    "궁합·노력으로 회복하기 어려운 영역으로, 자신을 보호하는 선택을 존중하라. 반면 성격 차이·"
    "잦은 부딪힘·건강 같은 문제는 시간·성숙·대화·상담으로 달라질 수 있는 영역으로, 충분히 "
    "노력해 본 뒤 선택하도록 안내하라. 어느 쪽이든 '반드시 이혼/유지하라'는 단정·상대 탓·"
    "운명론은 금지. 사주는 참고이며 결정은 본인 몫임을 분명히 하라."
)


def _is_divorce_question(question: str) -> bool:
    """이혼·별거·파혼·졸혼 상담 질문 여부."""
    return any(k in question for k in _DIVORCE_KEYS)


# 대운(10년 단위)·장기 인생 흐름 질문 — 대운 framing(환경/공간감)·교체기 신호를 붙일 트리거.
_DAEWOON_KEYS = (
    "대운",
    "교운",
    "평생",
    "인생 전체",
    "인생 흐름",
    "큰 흐름",
    "큰 운",
    "10년",
    "십년",
)


def _is_daewoon_question(intent: IntentJson, question: str) -> bool:
    """대운·장기 인생 흐름 질문 여부 — 명시 키워드 기반(막연한 장기 질문은 호출부에서 OR 보강)."""
    return any(k in question for k in _DAEWOON_KEYS)


_NEXT_DAEWOON_RE = re.compile(r"다음\s*(?:의\s*)?대운")


def _daewoon_unit_window(
    question: str, intent: IntentJson, result: ManseV2Result, today: date,
) -> tuple[int, int, str] | None:
    """대운 단위 질문('지금·이번·다음 대운', 교운·교체)의 연 창 — (시작연, 끝연, 라벨) 또는 None.

    time_parser C14 는 대운표를 모르므로 start/end 없이 ``DAEWOON_UNIT`` 만 표시한다. 그래서
    '지금 대운은 어때요?'와 '다음 대운은 어때요?'가 둘 다 '시점 미명시 → 올해부터 10년' digest 로
    풀려 다음 대운 질문이 현재 대운 창으로 답해졌다(2026-10-30 점검). '다음'이면 다음 대운, 그 외
    (지금·이번·현재·요즘·교운·교체)는 현재 대운. 현재 대운 창은 오늘 연도부터, 끝은 대운 끝 연도
    (교운일이 그 해 안에 있어 끝 해 포함). 대운표·현재 대운 판정이 없으면 None(기존 digest 유지).
    점수·판정 불변 — 창과 지시문만 바꾼다.
    """
    if intent.time_scope is not TimeScope.DAEWOON_UNIT:
        return None
    if intent.time_range is not None and intent.time_range.start:
        return None
    lc = result.luck_cycles
    if lc is None or not lc.daewoon_table or lc.current_daewoon_index is None:
        return None
    is_next = bool(_NEXT_DAEWOON_RE.search(question))
    idx = lc.current_daewoon_index + (1 if is_next else 0)
    if not 0 <= idx < len(lc.daewoon_table):
        return None
    dw = lc.daewoon_table[idx]
    start_y, end_y = dw.approx_start_date.year, dw.approx_end_date.year
    lo = start_y if is_next else max(today.year, start_y)
    if lo > end_y:
        return None
    label = (
        f"{'다음' if is_next else '현재'} 대운 {dw.ganji}"
        f"({start_y}–{end_y}, {dw.start_age}–{dw.start_age + 9}세)"
    )
    return lo, end_y, label


#: 시점을 말하지 않은 질문에서 대운 발현 진행 줄을 싣는 범위(올해부터 이 햇수 안에 걸친 대운).
_PROGRESSION_SCOPE_YEARS = 10


def _progression_scope_items(
    result: ManseV2Result, today: date, intent: IntentJson, *,
    lifetime: bool, unit_window: tuple[int, int, str] | None,
) -> list[DaewoonItem]:
    """대운 발현 진행 줄을 실을 대운 — 질문 기간에 걸친 대운만 고른다(서술 범위만, 판정 불변).

    종전에는 대운표 전체를 넘겨 예외 모드인 대운이 모두 실렸다. "지금 대운은 어때요?"에 수십 년
    전 대운 줄이 함께 실려 답변 시간 지평 밖의 재료가 됐다(2026-12-31 점검). 전 생애를 묻는
    질문은 종전대로 전체를 싣는다.

    기간은 ①대운 단위 창(지금·다음 대운) ②질문이 말한 기간의 연도 ③둘 다 없으면 올해부터
    `_PROGRESSION_SCOPE_YEARS` 년 순으로 정한다. 대운이 끝나는 해에 다음 대운이 시작하므로 끝
    해만 겹치는 다음 대운은 넣지 않는다. 고른 것이 없으면 현재 대운 하나를 싣는다.
    """
    lc = result.luck_cycles
    if lc is None or not lc.daewoon_table:
        return []
    table = list(lc.daewoon_table)
    if lifetime:
        return table
    lo, hi = today.year, today.year + _PROGRESSION_SCOPE_YEARS
    if unit_window is not None:
        lo, hi = unit_window[0], unit_window[1]
    else:
        tr = intent.time_range
        years = [
            int(v[:4]) for v in ((tr.start, tr.end) if tr is not None else ())
            if v and v[:4].isdigit()
        ]
        if years:
            lo, hi = min(years), max(years) + 1
    picked = [
        d for d in table
        if d.approx_start_date.year < hi and d.approx_end_date.year > lo
    ]
    if not picked and lc.current_daewoon_index is not None:
        idx = lc.current_daewoon_index
        if 0 <= idx < len(table):
            picked = [table[idx]]
    return picked


_NEXT_DAEWOON_NOTE_TMPL = (
    "[대운 질문 — 시점을 말하지 않았다] 사용자가 어느 대운인지 말하지 않고 대운을 물었다. 지금 "
    "대운을 위 형식대로 풀고, 본문 끝에 다음 대운이 {ganji}({start}–{end}년, {age}세부터)이라는 "
    "것을 한 문장으로만 덧붙인다 — 다음 대운의 길흉·사건은 풀지 않는다."
)


def _next_daewoon_note(result: ManseV2Result) -> str | None:
    """시점어 없는 대운 질문에 붙이는 '다음 대운 한 문장' 지시 — 다음 대운이 없으면 None."""
    lc = result.luck_cycles
    if lc is None or not lc.daewoon_table or lc.current_daewoon_index is None:
        return None
    idx = lc.current_daewoon_index + 1
    if not 0 <= idx < len(lc.daewoon_table):
        return None
    dw = lc.daewoon_table[idx]
    return _NEXT_DAEWOON_NOTE_TMPL.format(
        ganji=dw.ganji, start=dw.approx_start_date.year, end=dw.approx_end_date.year,
        age=dw.start_age,
    )


# ── 기간 미지정 + '달/날짜' 입도 명시 질문(2026-07-03 데굴님 지적) ────────────────
# 판정은 `time_parser.timing_granularity`(대화 계층의 시점 승계 가드와 같이 쓴다, 2026-12-20).
_timing_granularity = timing_granularity


_MONTH_PICK_DIRECTIVE = (
    "[응답 형식 — '어느 달' 질문] 사용자가 특정 기간 없이 '달(월)'을 물었다. 연 단위 "
    "나열로 답하지 말고, 아래 월별 흐름(오늘부터 12개월)에서 유리한 달 1–3개를 골라 월 "
    "단위로 답하라. 각 달은 '이 달에 된다' 단정이 아니라 기운이 열리는 창으로 표현하고, "
    "12개월 너머에 더 강한 해가 있으면 '길게 보면 ○○○○년이 더 크다' 정도로만 짧게 "
    "덧붙여라. 마무리 문단을 따로 더 만들지 말고, 시스템 지시의 마지막 정리 안에 '특정 "
    "달이나 다른 해를 지정하면 그 달의 상세를 볼 수 있다'는 안내를 평서문 한 문장으로 "
    "담아라(질문으로 만들지 않는다)."
)
_DAY_PICK_DIRECTIVE = (
    "[응답 형식 — '어느 날(날짜)' 질문] 사용자가 특정 기간 없이 날짜를 물었다. 대화 "
    "풀이로 특정 날짜를 즉석 단정할 수 없으니, 먼저 아래 월별 흐름(오늘부터 12개월)에서 "
    "유리한 달로 좁혀 월 단위로 답하고, '달을 정해 주시면 그 달 안에서 날짜 단위로 더 "
    "좁혀 볼 수 있다'고 안내하라. 연 단위 나열 금지, 특정 일자 즉석 단정 금지."
)
# 만남 시기 디렉티브의 달 단위 변형 — 사용자가 '달'을 명시하면 '연·반기·계절로 제시' 지시가
# 질문 입도와 충돌하므로(실사례 오답의 한 축), 비택일·장소 단정 금지 원칙만 유지한 채
# 월 단위로 좁혀 답하게 한다.
_MEETING_TIMING_MONTH_DIRECTIVE = (
    "[인연·만남 시기 — 달 단위 요청]\n"
    "연인·배우자를 만나는 시기는 일정처럼 고르는 택일이 아니지만, 사용자가 '달'을 명시해 "
    "물었으므로 연·계절 단위로 뭉개지 말고 제공된 월별 흐름에서 가장 유리한 달 1–2개로 "
    "좁혀 답하라. 약한 달·기신 달을 선택지로 끌어와 곧장 무르지 말고, '어디서·어떤 "
    "경로로' 만나는지는 장소를 지어내지 말 것(활동 성향 경향까지만, 단정 금지)."
)

# 결론 요약 모드(2026-07-14 P4) — "그래서 붙는다는거야 아니라는거야?"류 결론 재확인 후속.
# 새 월별 분석·연도 나열 대신 직전 분석과 같은 시점 창의 압축 결론을 계약한다. 실측 결함:
# 이 유형이 domain_analysis로 떨어져 현재 연도 월운을 통째 재서술(질문에 정면 응답 안 함).
_CONCLUSION_SUMMARY_DIRECTIVE = (
    "[결론 요약 모드] 이 질문은 직전 분석의 결론을 재확인하는 후속이다. 새로운 월별 "
    "흐름·연도 나열을 생성하지 말고, 직전 분석과 같은 시점 창 기준으로 이 순서로 짧게 "
    "답하라: ①한 문장 결론(가능성의 방향) ②확실성 수준(단정 불가 명시) ③핵심 근거 "
    "2–3개 ④성립 조건·변수. 합격·당락·승패는 확정 표현 금지 — '유리한 흐름이나 확정할 "
    "수는 없다' 수준으로. 직전 답변과 이번 계산 결과가 충돌하면 요약 대신 정정을 먼저 "
    "밝혀라. 질문에 정면으로 답하는 것이 최우선이다."
)

# 미성년 대상 서사 적합도(2026-07-14 P5) — 분석 대상이 목표 시점에 미성년이면 성인 중심
# 사건 서사를 연령 적합 표현으로 변환한다(억제 아닌 적합도 조정 — 청소년도 자격시험·선발·
# 인증은 유효). 점수·판정에는 영향 없음(서술 계층 전용).
_MINOR_LIFESTAGE_DIRECTIVE = (
    "[분석 대상 연령 주의] 이 풀이의 대상은 분석 시점({target_year}년) 기준 만 {age}세 "
    "안팎({stage} 시기)이다. 성인 중심 사건 표현(계약 성립·채용·이직·창업·부동산 문서· "
    "혼인)은 그대로 쓰지 말고 연령에 맞게 변환하라 — 예: 계약·문서 → 선발·등록·합격· "
    "과정 진입, 채용·이직 → 진학·반 편성·활동 전환. 학업·진학·시험·성장 사건을 우선 "
    "서술하고, 이 연령에 명백히 불가능한 사건(혼인·창업 등)은 서술하지 마라. 점수·시기 "
    "판정 자체는 바꾸지 않는다."
)


# 총운 다변화(2026-07-14 데굴님 설계 확정) — '가장 큰 사건 하나' 요구는 다양화보다
# 최고점 중심이 적절하므로 제외한다(overview ≠ single_major_event).
_SINGLE_MAJOR_RE = re.compile(
    r"(?:가장|제일|최고로?)\s*(?:큰|중요한|주의할|조심할)|하나만|한\s*가지만|딱\s*하나"
)

# P2 — 총운 서술 계약: 후보가 존재하는 영역만 조망(다섯 영역 강제 채움 환각 방지),
# 집중은 집중으로 명시, 미선정 영역은 '신호 없음' 단정 금지·언급 생략(Top-N 결과만으로는
# 전체 후보군 부재/임계 미달/중복 병합을 구분할 수 없다).
_OVERVIEW_COVERAGE_DIRECTIVE = (
    "[총운 조망 지침] 선정된 주요 후보를 생활 영역별로 묶어 앞으로의 흐름을 조망하라. "
    "**선정된 이벤트 후보는 각각 최소 한 번씩 직접 다루고**, 강도가 가장 높은 후보는 "
    "영역과 무관하게 첫 문단의 결론에 담아 비중 있게 서술하되, 나머지 영역(직장·관계·"
    "재물·건강 등)은 영역당 1–2문장으로 짧게 받는다 — 월별 용신·기신 흐름 서술이 "
    "이벤트 후보 조망을 대체하거나 특정 영역(직업 등)으로 비중을 쏠리게 하면 안 된다. "
    "여러 후보가 같은 사건군·같은 영역에 집중돼 있으면 반복 나열하지 말고 하나의 "
    "흐름으로 통합하고, 그 집중을 명시하라('이 기간은 ○○ 영역 신호가 특히 강하다'). "
    "'반복 신호' 표기가 있으면 대표 시기와 재등장 시기를 하나의 흐름으로 설명하라. "
    "후보에 포함되지 않은 생활 영역은 상태를 임의로 추론하거나 '신호 없음·문제없음'으로 "
    "단정하지 말고 언급을 생략하라 — 후보가 존재하는 영역들만 조망한다."
)


# 결론 우선·근거 압축(2026-10-12 데굴님 지시) — 사용자는 결과를 먼저 듣고 근거는 짧게 받는
# 것을 선호한다(단순·빠른 트렌드). 실답(오늘의 운세 1,215자): 첫 문장이 己未·己亥·土 용신으로
# 시작하고 영역별 문단이 4~5문장씩 같은 비중으로 나열돼 결론이 늦게 드러났다. 시스템 규칙 7의
# 1,500자 상한은 그대로 두되 '넘칠 때만 동작하는 상한'임을 명시한다 — 모델이 상한을 목표
# 분량으로 삼아 채우던 실측(샘플 3회 934~1,329자)을 막는다. 부족할 때 상한에 맞추려 늘리는
# 동작은 금지(2026-10-12 데굴님 지시). 챗 전용 — 리포트 섹션은 분량 목표가 달라
# ANSWER_CLARITY_DIRECTIVE(공용)의 결론 우선 규칙만 공유한다.
_RESULT_FIRST_BREVITY_DIRECTIVE = (
    "[결론 우선·근거 압축 — 항상 적용] 사용자는 결과를 먼저 듣고 근거는 짧게 받기를 원한다. "
    "구성은 ①일상어 결론 1–2문장 → ②그 결론을 받치는 근거(간지·관계·십성)를 영역당 1–2문장 "
    "→ ③시스템 지시의 마무리 한 번 순서로 쓴다. 첫 문장에는 간지·오행·용신 등 한자 원어를 "
    "한 글자도 넣지 않는다 — 예: '오늘은 내 편이 늘고 기반이 단단해지는 유리한 날이에요.'로 "
    "시작하고, '己未 일진·土 용신' 같은 근거는 둘째 문단에서 처음 말한다(날짜·기준 설명으로 "
    "시작하지도 않는다). 분량은 결론과 근거에 필요한 만큼만 쓰고 내용이 끝나면 멈춘다 — "
    "시스템 지시의 1,500자는 넘칠 때만 줄이는 상한이지 채워야 할 분량이 아니며, 짧게 끝나도 "
    "상한에 맞추려 늘리지 않는다. 같은 근거·같은 관계 문장을 두 곳에서 반복하지 마라. "
    "영역을 소제목처럼 '직장과 업무 면에서는'으로 열지 말고 바로 내용 문장으로 들어간다."
)


def _is_overview_multi_domain(intent: IntentJson, question: str) -> bool:
    """총운 다변화 모드 여부(2026-07-14) — general 전체가 아니라 명시 조건으로 제한.

    FORTUNE_OVERVIEW + 멀티도메인(주도메인 general·부도메인 없음·이벤트 미지정) +
    단일 최대 사건 요구('가장 중요한 일 하나')가 아닐 때만. 특정 도메인·이벤트 질문은
    기존 순수 점수순 Top-N 그대로(회귀 0).
    """
    return (
        intent.query_type is QueryType.FORTUNE_OVERVIEW
        and intent.domain is Domain.GENERAL
        and not intent.domains
        and intent.event_key is None
        and not _SINGLE_MAJOR_RE.search(question)
    )


def _time_exclusion_directive_text(
    intent: IntentJson, exclusions: list[TimeExclusion]
) -> str:
    """배제 시점 서술 제한 지시문(2026-07-14 P2) — 구조화된 시점 제약을 LLM에 전달한다.

    단순 금지문 대신 '확정 시점 + 배제 기간 + 근거'를 함께 제시해, 배제 기간이 주요
    분석 시점으로 재등장하는 회귀를 서술 계층에서도 차단한다.
    """
    spans = ", ".join(
        f"{e.start_year}–{e.end_year}년" if e.start_year != e.end_year
        else f"{e.start_year}년"
        for e in exclusions
    )
    tr = intent.time_range
    resolved = (
        f"{tr.start}{'–' + tr.end if tr.end and tr.end != tr.start else ''}"
        if tr is not None and tr.start else "미지정"
    )
    return (
        f"[시점 제약] 확정 분석 시점: {resolved}. 사용자가 이번 주제에서 배제한 기간: "
        f"{spans}. 배제 기간을 주요 분석 시점으로 서술하지 말고 그 기간의 세운·월운 "
        "나열도 하지 마라. 흐름상 꼭 필요하면 '요청하신 대로 제외했다'고 한 줄만 언급하라. "
        "확정 분석 시점이 미지정이면 먼저 어느 시점을 볼지 확인하라."
    )


def _minor_lifestage_directive_text(
    birth: BirthInput, intent: IntentJson, today: date
) -> str | None:
    """분석 대상이 목표 연도에 미성년이면 연령 적합도 지시문을 만든다(2026-07-14 P5).

    나이는 현재가 아니라 **분석 대상 연도의 만 나이 근사**(목표연도-출생연도)로 계산한다.
    성인(만 19세 이상)이면 None — 기존 서술 무변경.
    """
    span = tr_year_span(intent.time_range)
    target_year = span[0] if span is not None else today.year
    age = target_year - birth.birth_date.year  # 생일 경과 전이면 -1일 수 있는 근사치
    # 연도차 근사는 최대 1살 과대 — 19는 수능 해의 고3일 수 있어 미성년으로 취급한다.
    if age < 0 or age > 19:
        return None
    stage = (
        "미취학" if age < 7 else "초등" if age < 13 else "중등" if age < 16 else "고등"
    )
    return _MINOR_LIFESTAGE_DIRECTIVE.format(target_year=target_year, age=age, stage=stage)


def _drop_excluded_candidates(
    candidates: list, exclusions: list[TimeExclusion]
) -> list:
    """배제 기간(연 단위)에 속한 이벤트 후보를 제거한다(2026-07-14 후속①).

    period 형식은 'YYYY'(세운)·'YYYY-MM'(월운) — 연도 접두로 판정한다. 사용자 명시
    배제이므로 결과가 비어도 유지한다(의도 필터의 fallback-원본-유지와 다른 정책 —
    배제는 지시이지 보정이 아니다).
    """
    return [
        c for c in candidates
        if not (
            c.period[:4].isdigit()
            and overlaps_exclusions(
                (int(c.period[:4]), int(c.period[:4])), exclusions
            )
        )
    ]


# 총운 커버리지 검증(2026-07-14 6차 — 관측 전용, 데굴님 확정: 재생성 금지·비용 증가 반대).
# 지시문 강화로도 LLM이 최강 후보(관계 갈등)를 뭉개는 위반이 반복돼 누락을 로그로 계측한다
# — LLM 재호출 없음. 개선은 입력 구조(총운 후보 블록 후치·순번 체크리스트)로 유도한다.
_COVERAGE_GENERIC_TOKENS = frozenset({"변화", "신호", "관련"})


def _overview_missed_candidates(answer: str, candidates: list) -> list[str]:
    """총운 답변에서 서술되지 않은 선정 후보 목록(라벨@기간).

    문장 단위로 '라벨 토큰 + 기간 마커' 동시 출현을 요구한다 — 전역 검사는
    '관계'·'7월'이 서로 다른 문장에 흩어져 있어도 통과시키는 오탐이 있다(실측:
    관계 기회 @2026-07이 문장 없이 지나갔는데 전역 검사로는 잡히지 않음).
    """
    sentences = re.split(r"[.!?\n]", answer)
    missed: list[str] = []
    for c in candidates:
        label = c.event_ko or str(c.event_key)
        tokens = [
            t for t in re.split(r"[·\s]", label)
            if t and t not in _COVERAGE_GENERIC_TOKENS
        ]
        if len(c.period) >= 7:  # 'YYYY-MM' — 월 마커('12월')와 연 마커 둘 다 허용
            markers = [f"{int(c.period[5:7])}월", c.period[:4]]
        else:  # 'YYYY'
            markers = [c.period[:4]]
        covered = any(
            any(t in s for t in tokens) and any(m in s for m in markers)
            for s in sentences
        )
        if not covered:
            missed.append(f"{label} @ {c.period}")
    return missed


def _response_primary_year(answer: str) -> tuple[int, int] | None:
    """답변 본문의 중심 연도와 그 언급 횟수 — (연도, 횟수). 연도 언급이 없으면 None."""
    years = re.findall(r"(?<!\d)(20\d{2})(?!\d)", answer)
    if not years:
        return None
    counts = Counter(years)
    y, c = counts.most_common(1)[0]
    return int(y), c


def _time_commit_guard(
    state: ConversationState,
    prior_time: dict,
    intent: IntentJson,
    answer: str,
    exclusions: list[TimeExclusion],
) -> ConversationState:
    """상태 커밋 전 시점 정합성 검사(2026-07-14 P3 — 2단계 커밋).

    불변식: 파싱 확정 시점 = 엔진 창 = 답변 중심 시점. 답변의 중심 연도가 엔진 창
    밖이거나 배제 연도이면 이번 턴의 시점 슬롯 커밋을 되돌린다(직전 정상 상태 유지) —
    파서가 한 번 잘못 읽어도 오염된 시점이 다음 턴으로 퍼지지 않게 한다(실측:
    turn2 파서=2026 vs 답변=2033 불일치가 감지 없이 저장돼 turn3 회귀).
    """
    primary = _response_primary_year(answer)
    if primary is None:
        return state
    year, count = primary
    span = tr_year_span(intent.time_range)
    engine_max = (
        max(
            (c for y, c in Counter(
                re.findall(r"(?<!\d)(20\d{2})(?!\d)", answer)
            ).items() if span[0] <= int(y) <= span[1]),
            default=0,
        )
        if span is not None else None
    )
    mismatch = (
        span is not None and not (span[0] <= year <= span[1])
        and count >= 2 and engine_max is not None and count > engine_max
    )
    excluded_hit = count >= 2 and overlaps_exclusions((year, year), exclusions)
    if not mismatch and not excluded_hit:
        return state
    _logger.warning(
        "time consistency violation — engine=%s response_primary=%s(%d회) excluded=%s; "
        "시점 슬롯 커밋 되돌림(thread=%s turn=%s)",
        span, year, count, excluded_hit, state.thread_id, state.turn_no,
    )
    reverted_intent = (
        state.last_intent.model_copy(update={
            "time_range": prior_time.get("time_range"),
        })
        if state.last_intent is not None else None
    )
    return state.model_copy(update={
        "last_intent": reverted_intent if reverted_intent is not None else state.last_intent,
        "active_time_scope": prior_time.get("active_time_scope"),
        "active_time_meta": prior_time.get("active_time_meta") or {},
    })


# 성향 반박(풀이 인용 + 부정) 감지 — 인용 표지와 부정 표지가 함께 있을 때만(과잉 트리거 방지).
# 상담 사례 파생 P0-7(doc/v2_2/cases/1980_1122_job_report_case.md §5): '풀이에는 말이 매력적이라는데
# 실제 나는 면접에서 말을 못한다' 류 피드백에 수용·재해석 지시를 싣는다.
_TRAIT_QUOTE_KEYS = (
    "라는데",
    "라던데",
    "라면서",
    "라고 하던데",
    "라고 나왔",
    "나왔는데",
    "풀이에는",
    "풀이에서는",
    "리포트에",
    "보고서에",
    "사주에는",
    "사주에서는",
)
_TRAIT_NEGATE_KEYS = (
    "아닌데",
    "아니에요",
    "아닌 것 같",
    "안 그래",
    "안 그런",
    "안 그렇",
    "잘 못",
    "못하는",
    "못해요",
    "다른데",
    "다릅니다",
    "안 맞",
    "반대",
    "지 않",
    "없는데",
    "없어요",
)


def _is_trait_mismatch(question: str) -> bool:
    """'풀이에는 그렇다는데 실제 나는 아니다' 성향 반박 여부 — 인용+부정 동시 감지."""
    return any(k in question for k in _TRAIT_QUOTE_KEYS) and any(
        k in question for k in _TRAIT_NEGATE_KEYS
    )


# 규범 질문('결혼 꼭 해야 하나요') 감지 — 강한 당위 표지만(일반 의사결정 질문 오탐 방지).
_NORMATIVE_KEYS = (
    "꼭 해야",
    "꼭 가야",
    "해야만",
    "필수인가",
    "필수예요",
    "필수인지",
    "안 하면 안 되",
    "안하면 안되",
    "무조건 해야",
    "다들 하니까",
)


def _is_normative_question(question: str) -> bool:
    """사회 규범 당위형 질문 여부('꼭 해야 하나' 류) — 탈규범 안심 디렉티브 트리거."""
    return any(k in question for k in _NORMATIVE_KEYS)


#: 상대 명식이 첨부된 턴에서 두 사람 구조 질문으로 다시 보낼 수 있는 유형(2026-12-22) — 룰이
#: 종합운·분야 분석·명식 풀이·관계 분석·감정 토로로 떨어뜨린 경우만. 이의·용어·정책 거부·택일·
#: 선택지 비교·과거 설명·개운은 그대로 둔다.
_PAIR_STRUCTURE_REROUTE_TYPES: frozenset[QueryType] = frozenset({
    QueryType.FORTUNE_OVERVIEW, QueryType.DOMAIN_ANALYSIS, QueryType.CHART_ANALYSIS,
    QueryType.RELATIONSHIP_ANALYSIS, QueryType.EMOTIONAL_SUPPORT,
})

#: 달·해별 흐름을 풀어 답하는 분석 유형 — 종합운·분야 분석·결정 지원. 고르기 틀과 '시기 되풀이
#: 금지'가 이 유형에서만 선다(시기 탐색·택일은 시기가 답이고, 용어·이의·정책 거부는 자기 계약이
#: 있다).
_TIMELINE_ANSWER_TYPES: frozenset[QueryType] = frozenset({
    QueryType.DOMAIN_ANALYSIS, QueryType.DECISION_SUPPORT, QueryType.FORTUNE_OVERVIEW,
})


def _asks_continuation(
    intent: IntentJson, prior_intent: IntentJson | None, prior_answer_domain: Domain | None,
    question: str, *, is_retro: bool, is_recheck: bool,
) -> bool:
    """같은 분야의 이야기를 이어 물었고 시기는 묻지 않은 턴인가 — '시기 되풀이 금지' 틀의 조건.

    직전 답이 달·해별 흐름을 이미 풀었는데 이어 묻는 턴마다 같은 풀이가 다시 나오던 결함(2026-12-28
    실사용: "유튜브를 해도 될까?" 뒤의 "그래도 일반 대중에게 먹히는 주제로 해야 잘되지 않겠어?").

    대상이 아닌 턴: 시기를 묻는 말, 새 사건을 꺼낸 턴(그 사건의 시기가 답이다), 분야를 바꾼 턴,
    수락어('응 알려줘' — 이어보기), 자기 계약이 있는 턴(회고·재검토·설명 요청·결론 요구).

    Args:
        intent: 이번 턴 의도(보강·분야 읽기까지 마친 값).
        prior_intent: 직전 턴 의도(스레드 상태의 `last_intent`). 첫 턴이면 None.
        prior_answer_domain: 직전 턴이 실제로 답한 분야(`last_answer_domain`). 분석 답이 아니었거나
            이 필드가 생기기 전에 저장된 스레드면 None — 그때는 대상이 아니다.
        question: 이번 질문 원문.
        is_retro: 과거 회고 턴 여부.
        is_recheck: 재검토 턴 여부.

    Returns:
        틀을 세울 턴이면 True.
    """
    if prior_answer_domain is None or intent.domain is not prior_answer_domain:
        return False
    if is_retro or is_recheck or intent.dialogue_act is not None:
        return False
    if intent.query_type not in _TIMELINE_ANSWER_TYPES:
        return False
    # 사건이 직전 턴과 같으면 이어받은 것이다 — 실답에서는 직전 답의 문장을 받아 묻는 턴이 직전
    # 사건(사업 시작)을 그대로 이어받아, '사건이 있으면 제외'로는 이 틀이 한 번도 서지 않았다.
    has_event = intent.event_key is not None or bool(intent.event_keys)
    same_event = prior_intent is not None and (
        intent.event_key == prior_intent.event_key
        and set(intent.event_keys) == set(prior_intent.event_keys)
    )
    if has_event and not same_event:
        return False
    return not (
        asks_timing(question)
        or is_affirm_continue(question)
        or AFFIRMATION_RE.fullmatch(question.strip())
    )


def _compat_prompt_block(
    result: ManseV2Result,
    partner_birth: BirthInput,
    today: date,
    partner_label: str,
    *,
    romantic: bool = True,
    question: str = "",
    decision_window_years: Sequence[int] | None = None,
) -> str | None:
    """본인↔상대 궁합 신호 블록(채팅 pairwise). 엔진 계산값만 + LLM 서술 가드.

    decision_window_years: 결혼 결정 질문일 때 볼 세운 연도 — 주면 두 사람의 결혼 결정 안정 창
    (각자의 일지 충 해를 나란히)을 덧붙인다(2026-12-29, 로맨스 관계에만).

    romantic: 연인·배우자 등 로맨스가 포함된 관계일 때만 상대 결혼·인연 신호 창을 싣는다
    (부모·자녀·친구·직장 동반자에는 결혼 신호를 붙이지 않는다 — 2026-11-07 데굴님).
    question: 사용자 질문 — 두 사람 사이의 합·충·극·삼합·원진·귀인을 물었으면 교차 작용표 뒤에
    [물은 작용] 판정 줄을 덧붙인다(2026-12-22).
    """
    partner_result = calculate(partner_birth.model_copy(update={"reference_date": today}))
    self_sum = build_birth_summary(result)
    partner_sum = build_birth_summary(partner_result)
    report = analyze_compatibility(
        result,
        partner_result,
        self_sum.useful_gods,
        partner_sum.useful_gods,
        self_label="본인",
        partner_label=partner_label,
    )
    if report is None:
        return None
    lines = ["", "[궁합 분석 — 아래 엔진 계산값만 근거로 두 사람 궁합을 설명할 것]"]
    lines += compatibility_lines(report)
    lines.append(RELATIONSHIP_DIFFERENCE_PERSPECTIVE)  # 다름의 인정·성별 일반화 금지(2026-10-29)
    # 두 사람 각각의 관계 결(2026-10-29 관계 강의 — 비낙인, 명식 근거).
    lines += relationship_tendency_lines(result, "본인")
    lines += relationship_tendency_lines(partner_result, partner_label)
    # 두 사람 교차 작용표(2026-12-22, EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §16) — 네 기둥을
    # 자리별로 맞댄 합·충·극·육합·원진·귀문·형·파, 둘이 모여 갖춰진 삼합·삼형, 천을귀인 교차.
    # 서술 전용 — 위 궁합 신호의 보완·마찰 수와 끌림 등급은 그대로다.
    _cross = pair_cross_block(
        result, partner_result, a_label="본인", b_label=partner_label, question=question,
    )
    if _cross:
        lines += ["", *_cross]
    # 두 사람 사이 한마디(2026-12-01 말맛 사전 4차, EXTERNAL_TEXT_GAP_CHOI_LIVE.md §13) — 두 일간
    # 조합, 일지끼리·띠끼리의 합·충·원진·귀문처럼 엔진 표에 있는 관계만 읽어 고른 말맛 재료다(최대
    # 3줄).
    # 서술 전용 — 위 궁합 신호의 보완·마찰 수와 끌림 등급은 그대로다. 줄은 날짜로 돌린다.
    _pair = pair_aside_block(result, partner_result, seed=today.toordinal())
    if _pair:
        lines += ["", *_pair]
    # 두 사람 대운 방향·일간 천간 합(2026-12-18 부부 상담·배우자 덕 영상 대조) — 로맨스 관계에만.
    # 각자의 엔진 대운 역할을 나란히 적는다(서술 전용, 궁합 신호 불변).
    # 일간 상생 다섯 쌍은 관계 종류와 무관하게 싣는다(데굴님 결정 — 부모 자녀·친구·직장 포함).
    if period_v2_config.MARITAL_COUNSEL_ENABLED:
        _pair_luck = (
            pair_marital_lines(result, partner_result, today, "본인", partner_label)
            if romantic
            else pair_stem_feed_lines(result, partner_result, "본인", partner_label)
        )
        if _pair_luck:
            lines += ["", *_pair_luck]
    # 두 사람의 결혼 결정 안정 창(2026-12-29 결혼운 강의 대조) — 한 사람만 충 해면 다른 사람의
    # 안정이 받쳐 주고, 둘 다 충 해면 굳히는 결정을 넘겨 정하는 쪽. 서술 전용(궁합 신호 불변).
    if romantic and decision_window_years:
        _pair_window = pair_decision_window_block(
            result, partner_result, decision_window_years, "본인", partner_label,
        )
        if _pair_window:
            lines += ["", *_pair_window]
    # 상대 결혼·인연 신호 창(2026-11-07 데굴님 "동반자 궁합에 결혼 인연 신호") — 로맨스 관계에만,
    # 상대 세운만 점수화(연 단위, 개인화 없음). 실패해도 궁합 블록을 막지 않는다.
    if romantic:
        try:
            from saju_engines.marriage_windows import marriage_window_lines

            _partner_scored = _get_scorer().score_legacy_personalized(
                partner_result, levels={GanjiLevel.YEAR},
            )
            lines += marriage_window_lines(partner_label, _partner_scored, today.year)
        except Exception:  # noqa: BLE001 — 보조 블록 실패는 비차단
            _logger.exception("partner marriage window 실패(비차단) partner=%s", partner_label)
    # 시주 미상 궁합 고지(2026-10-06) — 시주가 없는 쪽은 3기둥 기준이며 시지 상호작용은 미산출.
    _missing = [
        label for label, res in (("본인", result), (partner_label, partner_result))
        if res.pillars is not None and res.pillars.hour is None
    ]
    if _missing:
        lines.append(
            f"[궁합 한계] {'·'.join(_missing)} 출생시간 미상 — 3기둥 기준 궁합이며 시지 합·충 등 "
            "시주가 참여하는 상호작용은 산출하지 않았다. 확정 궁합으로 서술하지 말 것."
        )
    # 12신살 상대위치(P2) — 년지(사회)·일지(친밀) 기준 상대 12신살 양방향 체감(설명, 점수 미개입).
    from saju_engines.relationship_relative_sinsal import relative_sinsal_lines

    lines += relative_sinsal_lines(result, partner_result, "본인", partner_label)
    # 삼합국 관계 역학(P1) — 년지 삼합국 오행 생극 경향(설명 레이어, 점수 미개입).
    from saju_engines.relationship_trine_dynamics import trine_dynamics_lines

    lines += trine_dynamics_lines(result, partner_result, "본인", partner_label)
    # 동순(同旬) 사실(2026-10-23) — 두 일주의 旬 일치 여부만. 인연 성패 단정 금지는 줄 안에 포함.
    from saju_engines.gongmang_state import same_xun_line

    _xun = same_xun_line(self_sum.pillars, partner_sum.pillars, "본인", partner_label)
    if _xun:
        lines.append(_xun)
    lines.append(
        "신호의 방향(보완/마찰)을 그대로 반영하되 '반드시 헤어진다/잘 된다' 류 단정·상대 탓·"
        "운명론은 금지. 마찰은 관리 가능한 영역으로, 극복할 마음가짐·행동도 덧붙일 것."
    )
    return "\n".join(lines)


def _current_period_line(result: ManseV2Result, year: int) -> str:
    """대상의 현재 대운 + 지정 연 세운 간지를 compact 한 줄로(없으면 빈 문자열)."""
    lc = result.luck_cycles
    if lc is None:
        return ""
    parts: list[str] = []
    idx = lc.current_daewoon_index
    if idx is not None and 0 <= idx < len(lc.daewoon_table):
        parts.append(f"대운 {lc.daewoon_table[idx].ganji}")
    se = next((p for p in lc.yearly_luck if p.label == str(year)), None)
    if se is not None:
        parts.append(f"세운 {se.ganji}({year})")
    return " · ".join(parts)


def _pairwise_subject_blocks(
    injection: SubjectInjectionPolicy,
    self_result: ManseV2Result,
    companion_result: ManseV2Result,
    self_label: str,
    companion_label: str,
    relation_type: str,
    relation_basis: str,
    year: int,
) -> tuple[list[SubjectBlock], RelationshipContext]:
    """P2a/P3a pairwise — 본인+동반자 대상별 명식 블록(compact) + 관계 맥락(관점 힌트).

    각 대상의 원국 구조(build_birth_summary 재사용)와 현재 운 한 줄만 담는다(토큰 절약 —
    원국 전체 dump 금지). 본인 base 분석은 별개로 유지되며 이 블록은 가산 정보다.
    perspective_hints/safety_guards는 관점 제어용(점수·우열 아님).
    """
    cid = injection.companion_subject_ids[0]
    self_block = SubjectBlock(
        subject_id=injection.primary_subject_id or "self",
        role="self",
        label=self_label or "본인",
        is_primary=True,
        relation_to_user="self",
        chart=build_birth_summary(self_result),
        current_period=_current_period_line(self_result, year),
    )
    companion_block = SubjectBlock(
        subject_id=cid,
        role="companion",
        label=companion_label or "상대",
        is_primary=False,
        relation_to_user=relation_type,
        chart=build_birth_summary(companion_result),
        current_period=_current_period_line(companion_result, year),
    )
    rc = RelationshipContext(
        mode=injection.mode,
        relation_type=relation_type,
        relation_basis=relation_basis,
        perspective_hints=perspective_hints_for(relation_type),
        safety_guards=list(SAFETY_GUARDS),
        primary_subject_id=self_block.subject_id,
        companion_subject_ids=[cid],
        compatibility_overlay_available=True,
    )
    return [self_block, companion_block], rc


def _compare_subject_blocks(
    injection: SubjectInjectionPolicy,
    primary_result: ManseV2Result,
    other_result: ManseV2Result,
    primary_label: str,
    other_label: str,
    other_subject_id: str,
    relation_type: str,
    relation_basis: str,
    year: int,
) -> tuple[list[SubjectBlock], RelationshipContext]:
    """P3b compare_exclude_self — 동반자 A(primary=base) vs 동반자 B. 본인 미포함.

    primary(A)는 이미 본문 base로 교체돼 있어 '위 [원국·명식 구조] 참조'로, B는 compact 명식으로
    노출한다. 궁합 오버레이는 본인↔상대용이라 비활성. 우열·승패 단정 금지 가드 포함.
    """
    primary_block = SubjectBlock(
        subject_id=injection.primary_subject_id or "companion_a",
        role="companion",
        label=primary_label,
        is_primary=True,
        chart=build_birth_summary(primary_result),
        current_period=_current_period_line(primary_result, year),
    )
    other_block = SubjectBlock(
        subject_id=other_subject_id,
        role="companion",
        label=other_label,
        is_primary=False,
        chart=build_birth_summary(other_result),
        current_period=_current_period_line(other_result, year),
    )
    rc = RelationshipContext(
        mode=injection.mode,
        relation_type=relation_type,
        relation_basis=relation_basis,
        perspective_hints=perspective_hints_for(relation_type),
        safety_guards=list(SAFETY_GUARDS),
        primary_subject_id=primary_block.subject_id,
        companion_subject_ids=injection.companion_subject_ids,
        compatibility_overlay_available=False,
    )
    return [primary_block, other_block], rc


def _multi_with_self_subject_blocks(
    injection: SubjectInjectionPolicy,
    self_result: ManseV2Result,
    self_label: str,
    others: list[tuple[str, str, ManseV2Result]],
    year: int,
) -> tuple[list[SubjectBlock], RelationshipContext]:
    """본인 + 후보 2~4명(2026-09-11) — 본인이 기준(참조), 후보는 compact 명식 블록.

    '둘 중 내 사주와 더 잘 맞는 사람이 누구야'류. 순위·점수·확률은 만들지 않고(절대원칙 8)
    후보별 본인과의 궁합 관점을 조건부 상대 경향으로만 설명하게 한다.
    """
    blocks: list[SubjectBlock] = [
        SubjectBlock(
            subject_id=injection.primary_subject_id or "self",
            role="self",
            label=self_label,
            is_primary=True,
            chart=build_birth_summary(self_result),
            current_period=_current_period_line(self_result, year),
        )
    ]
    for sid, label, res in others:
        blocks.append(
            SubjectBlock(
                subject_id=sid,
                role="companion",
                label=label,
                is_primary=False,
                chart=build_birth_summary(res),
                current_period=_current_period_line(res, year),
            )
        )
    rc = RelationshipContext(
        mode="multi_with_self",
        relation_type=None,
        relation_basis="unknown",
        perspective_hints=["각 후보를 본인 기준 궁합 관점으로 따로 본다"],
        safety_guards=list(RANKING_SAFETY_GUARDS),
        primary_subject_id=blocks[0].subject_id,
        companion_subject_ids=[b.subject_id for b in blocks[1:]],
    )
    return blocks, rc


def _ranking_subject_blocks(
    injection: SubjectInjectionPolicy,
    primary_result: ManseV2Result,
    primary_label: str,
    others: list[tuple[str, str, ManseV2Result]],
    year: int,
) -> tuple[list[SubjectBlock], RelationshipContext]:
    """P3c-2 ranking — 동반자 3~4명 다자 비교. A(primary=base)=참조, 나머지는 compact 명식.

    본인 미포함. '순위 산출'이 아니라 항목별 조건부 상대 경향 비교(RANKING_SAFETY_GUARDS).
    others: (subject_id, label, result) 목록(cap 적용 후). 순위·점수·확률은 만들지 않는다.
    """
    blocks: list[SubjectBlock] = [
        SubjectBlock(
            subject_id=injection.primary_subject_id or "companion_a",
            role="companion",
            label=primary_label,
            is_primary=True,
            chart=build_birth_summary(primary_result),
            current_period=_current_period_line(primary_result, year),
        )
    ]
    for sid, label, res in others:
        blocks.append(
            SubjectBlock(
                subject_id=sid,
                role="companion",
                label=label,
                is_primary=False,
                chart=build_birth_summary(res),
                current_period=_current_period_line(res, year),
            )
        )
    rc = RelationshipContext(
        mode=injection.mode,
        relation_type=None,
        relation_basis="unknown",
        perspective_hints=[],
        safety_guards=list(RANKING_SAFETY_GUARDS),
        primary_subject_id=blocks[0].subject_id,
        companion_subject_ids=[b.subject_id for b in blocks],
        compatibility_overlay_available=False,
    )
    return blocks, rc


def _era_year(intent: IntentJson, today: date) -> int:
    """[시대 기운] 블록의 기준 연도 — 질문이 단일 연(내년·YYYY년)을 지정하면 그 해, 아니면 올해.

    2026-10-25 실측: '내년 운세'·'2027년 총운'에 [해당 연 총운 — 2027 丁未] 블록과 함께
    올해(丙午) 시대 기운이 붙어 두 해의 기운이 한 프롬프트에 섞였다. 연 총운 라우팅
    (`_period_fortune_type`)과 같은 조건(granularity=year·단일 연)으로 대상 해를 고른다.
    """
    tr = intent.time_range
    if (
        tr is not None and tr.start and tr.granularity.value == "year"
        and len(tr.start) == 4 and tr.start.isdigit() and (tr.end or tr.start) == tr.start
    ):
        return int(tr.start)
    return today.year


def _structural_context(
    result: ManseV2Result,
    intent: IntentJson,
    today: date,
    question: str = "",
    *,
    thread_id: str | None = None,
    turn_no: int | None = None,
    relation_frame: str | None = None,
    frame_companion_label: str | None = None,
    spouse_image_directive: str | None = None,
) -> list[str]:
    """질문 도메인에 맞는 구조 해석 블록(누출 안전 한글). intent 미확정(general)=총운으로 간주해
    모든 블록을, 확정 도메인은 해당 블록만 표면화한다(2026-06-16 사용자 확정).

    relation_frame 이 비연애 관계 유형(부모·자식 등)이면 관계 도메인의 연애·결혼 블록(배우자성·결혼
    자원·혼기·연애↔결혼 통합)을 싣지 않고 관계 유형 프레임 지시를 붙인다(2026-10-14).

    리포트와 동일한 structural_context 포맷터를 재사용해 표면화 일관성·누출 방지를 유지한다.
    외적 인상·매력 신호는 자체 allowlist(관계·총운·명식분석·외모 직접질문)로 별도 게이트한다.
    """
    if result.pillars is None or result.force_analysis is None:
        return []
    from saju_engines.event_scoring import favorability_map
    from saju_engines.external_impression import analyze_external_impression
    from saju_engines.health_vulnerability import analyze_health_vulnerability
    from saju_engines.marriage_resource import analyze_marriage_resource
    from saju_engines.palace_relationship_network import (
        analyze_palace_network,
        palace_network_lines,
    )
    from saju_engines.preparation_context import build_preparation_context
    from saju_engines.structural_context import (
        dohwa_structure_lines,
        era_energy_lines,
        external_impression_lines,
        health_lines,
        marriage_age_prior_lines,
        marriage_resource_lines,
        preparation_context_lines,
        wealth_capacity_lines,
        wealth_status_lines,
    )
    from saju_engines.wealth_capacity import analyze_wealth_capacity
    from saju_engines.wealth_status_lean import analyze_wealth_status_lean

    domain = intent.domain
    # 음식·끼니 질문의 오행 생활화 승격(REMEDY, 2026-10-28)은 도메인이 비어 있어도 총운이 아니다 —
    # 횡재 그릇·배우자성·연애 유형·궁위 관계망 같은 총운용 구조 블록은 끼니 답과 무관한 재료라 뺀다
    # (실측: 점심 질문 프롬프트 19k 중 대부분이 이 블록들). 원국·용희기구한·일운 사실은 그대로.
    _lifestyle_lean = (
        bool(intent.food_question or intent.activity_question)
        and intent.query_type is QueryType.REMEDY
    )
    # 확정 intent 아님 → 총운(모든 구조 블록)
    general = domain is Domain.GENERAL and not _lifestyle_lean
    out: list[str] = []
    if general:
        # 시대 기운 먼저(개인 앞 사회 맥락) — 기준 연도는 질문의 단일 연(내년·YYYY년) 우선.
        out += era_energy_lines(result, _era_year(intent, today))
    if general or domain is Domain.WEALTH:
        from saju_engines.event_scoring import favorability_map as _wc_fav

        _wc = analyze_wealth_capacity(result)
        out += wealth_capacity_lines(_wc, _wc_fav(result).get(_wc.wealth_element))
        # 재물 강의 3편(2026-10-29) — 재물 그릇 4분류·부재 경로·관점(원국 분류 해설, 판정 아님).
        out += wealth_vessel_lines(result)
        # 재물 준비기(P3, 데굴님 확정 2026-07-12) — 발현 후보년·선행 준비년 서술 전용 맥락.
        # 점수·순위·시기·확신도 불변(inert). 세운 미보유 시 빈 목록(무언급).
        if result.luck_cycles is not None:
            out += preparation_context_lines(build_preparation_context(
                result.luck_cycles.yearly_luck, today.year,
            ))
    if general or domain in (Domain.WEALTH, Domain.CAREER):
        out += wealth_status_lines(analyze_wealth_status_lean(result))
    if domain in (Domain.RELOCATION, Domain.CAREER):
        # 원국 역마 성립 블록(2026-10-29 역마살 강의 후속) — 고정 prefix 발췌에서 자주 밀리는 역마를
        # 이동이 주제인 질문에만 따로 싣는다.
        out += yeokma_natal_lines(result)
    if domain is Domain.CAREER:
        # 식상생재 강의(2026-10-29) — 원국 식상이 있고 식상을 막는 구조가 성립하면 1줄(재물 질문은
        # wealth_vessel_lines 가 이미 싣는다).
        out += output_blocked_lines(result)
    if domain is Domain.EDUCATION or intent.event_key in _EXAM_STAGE_EVENT_KEYS:
        # 합격 준비 성향(2026-11-11 외부 '합격운' 글 5·6번) — 원국 식상·재성 다자일 때만 준비 방식
        # 해설 한 줄. 당락·시기와 무관한 서술 전용 재료(점수·판정 불변).
        out += exam_stage_trait_lines(result)
        if domain is Domain.EDUCATION or intent.event_key is EventKey.EDUCATION_ADMISSION:
            # 원국 공부 구조(2026-12-19 합격운 영상 대조) — 월지·연주로 보는 공부와의 거리. 취업
            # 면접 질문에는 싣지 않는다(공부 이야기가 아니다). 서술 전용(점수·판정 불변).
            out += study_structure_block(result)
        # 합격 기류 표지 읽는 법(2026-11-11 데굴님) — '있음' 표지가 없는 기간은 관련 신호 없음이지
        # 불합격 위험이 아니다.
        out.append(EXAM_CURRENT_RULE)
    if (general or domain is Domain.RELATIONSHIP) and relation_frame is not None:
        # 비연애 관계(부모·자식·친구·직장) — 연애·결혼 블록 대신 관계 유형 프레임 + 궁위 관계망만.
        out += palace_network_lines(analyze_palace_network(result), domain)
        out.append(non_romantic_frame_directive(relation_frame, frame_companion_label or "상대"))
        out.append(RELATIONSHIP_SELF_AWARENESS_DIRECTIVE)
    elif general or domain is Domain.RELATIONSHIP:
        # 배우자성 성별 가드를 결혼 블록과 항상 동반 — general로 분류된 관계 질문('언제 만나' 등)도
        # 남=재성·여=관성 기준을 받게 한다(2026-06-22 데굴님 지적: GENERAL은 가드 누락이던 결함).
        out.append(spouse_star_directive(str(result.input_summary.get("gender", "unknown"))))
        # 성별 서술 형태(호칭·배우자상 어휘·축, 2026-11-07 "범용 반영") — 채팅 관계 답도 동일.
        out.append(spouse_form_directive(str(result.input_summary.get("gender", "unknown"))))
        # 배우자성=용신(배우자 덕) 판정에 용희신을 넘긴다(G). 자기인식 가드도 함께(C).
        _useful = build_birth_summary(result).useful_gods
        from saju_engines.love_type import age_from_result

        out += marriage_resource_lines(
            analyze_marriage_resource(result, _useful, age=age_from_result(result, today))
        )
        out += marriage_age_prior_lines(result)  # MT6 혼기 static prior(프로파일 off면 빈 줄)
        # 결혼 2축 계약 + 참고 통설(2026-11-07 결혼운 강의 7편) — 시기 ≠ 길흉, 불리하면 숙고·궁합.
        out.append(MARRIAGE_TWO_AXIS_DIRECTIVE)
        out += marriage_alt_views_lines(result)
        # 이별운 강의 원국 분류 해설(2026-10-29) — 무인성·정인 약함. 판정이 아니라 원국 분류 설명.
        out += love_separation_natal_lines(result)
        # 궁위 관계망(P3) — 연·월·일·시 궁위 간 관계질(설명 레이어, 점수 미개입).
        out += palace_network_lines(analyze_palace_network(result), domain)
        out.append(RELATIONSHIP_SELF_AWARENESS_DIRECTIVE)
        out.append(RELATIONSHIP_DIFFERENCE_PERSPECTIVE)  # 다름의 인정·성별 일반화 금지(2026-10-29)
        # 관계에서 나타나기 쉬운 결(2026-10-29 관계 강의) — 비낙인 경향·관계를 편하게 하는 방법.
        out += relationship_tendency_lines(result)
        out.append(TENDENCY_SHIFT_DIRECTIVE)
        # P2(2026-07-21) — '연애운 없으면 결혼운 좋다' 류 이원 구도 질문에만 통합 관점 주입.
        _q_compact = question.replace(" ", "")
        if "연애운" in _q_compact and "결혼운" in _q_compact:
            out.append(LOVE_MARRIAGE_UNIFIED_DIRECTIVE)
    # 방향 질문(숙면→health 도메인)에는 건강 취약 구조를 싣지 않는다 — 방향 답과 무관(docs/19 §6).
    _direction_remedy = bool(intent.direction_question) and intent.query_type is QueryType.REMEDY
    # 음식·끼니 질문(오행 생활화 승격, 2026-10-28)도 같다 — 건강 취약 구조가 실리면 끼니 답이
    # 건강 강의로 번진다. 건강 도메인 음식 질문은 룰이 HEALTH 분석으로 확정하므로 그대로 유지.
    _food_remedy = bool(intent.food_question) and intent.query_type is QueryType.REMEDY
    if (general or domain is Domain.HEALTH) and not _direction_remedy and not _food_remedy:
        hv = analyze_health_vulnerability(result, favorability_map(result))
        out += health_lines(result, hv, today.year)
        # 오행 상태별 몸의 신호(2026-12-18 건강운 강의 대조) — 건강 질문에만 싣는다(총운에는
        # 싣지 않는다). 장부 대응 / 과다·부족 오행의 몸 신호 / 운에서의 자극을 나눠 준다.
        if period_v2_config.HEALTH_ELEMENT_SIGNS_ENABLED and domain is Domain.HEALTH:
            from saju_engines.health_element_signs import (
                HEALTH_UNEXPLAINED_DIRECTIVE,
                element_sign_lines,
                is_unexplained_symptom_question,
            )

            out += element_sign_lines(result, today, favorability_map(result))
            if is_unexplained_symptom_question(question):
                out.append(HEALTH_UNEXPLAINED_DIRECTIVE)
    # 외적 인상·매력 신호 — 자체 allowlist·gender·band 게이트(미해당 시 무언급). 외모 직접질문은
    # suppress 도메인에서도 예외 노출하므로 도메인 분기 밖에서 항상 호출한다.
    # 단 질문의 지시 대상이 '상대'(직전 턴의 만날 사람·배우자)면 본인 인상 블록 대신 배우자상
    # 지시 + 지시 대상 고정(2026-10-26).
    if spouse_image_directive:
        out.append(spouse_image_directive)
        out.append(PARTNER_APPEARANCE_REFERENT_DIRECTIVE)
    elif not _lifestyle_lean:  # 끼니 질문엔 인상·매력 블록도 무관(2026-10-28)
        out += external_impression_lines(analyze_external_impression(result), intent, question)
    # 도화 구조(2026-10-13) — 진도화 성립·월담·사정지 구분, 자체 게이트(관계·명식분석·직접질문).
    # 해석 문구는 검수 전(reviewed:false)이어도 싣는다 — 검수는 실제 답변을 보고서만 가능하므로
    # 어떤 턴에 어떤 문구가 실렸는지 노출 원장 로그로 남긴다(실답 검수 경로).
    from saju_engines.dohwa import analyze_dohwa

    dohwa_lines, dohwa_keys = dohwa_structure_lines(analyze_dohwa(result), intent, question)
    if dohwa_lines:
        out += dohwa_lines
        _logger.info(
            "dohwa_text_exposed surface=chat thread=%s turn=%s keys=%s",
            thread_id, turn_no, dohwa_keys,
        )
    return out


def _year_signals(result: ManseV2Result, scored: Sequence[EventCandidate]) -> list[YearSignal]:
    """엔진 연 단위 사건 후보 → 전환이 드러나기 쉬운 해 줄의 입력(`daewoon_turn.YearSignal`).

    기간 라벨이 연('YYYY')인 후보만 쓴다. 강도는 비포화 값(raw_total)을 먼저 쓰고 없으면 점수.
    간지는 세운 기둥에서 가져온다(없는 해는 빈 문자열 — 엔진 쪽에서 제외).
    """
    lc = result.luck_cycles
    ganji = {pl.label: pl.ganji for pl in lc.yearly_luck} if lc is not None else {}
    out: list[YearSignal] = []
    for c in scored:
        if len(c.period) != 4 or not c.period.isdigit():
            continue
        out.append(YearSignal(
            year=int(c.period), ganji=ganji.get(c.period, ""), event_key=str(c.event_key),
            event_label=event_ko(c.event_key), strength=float(c.raw_total or c.score),
        ))
    return out


def _daewoon_span_context(result: ManseV2Result, start_year: int, end_year: int) -> str:
    """[start_year, end_year] 구간과 겹치는 대운들을 배경으로 한 줄 요약(교운기 표시).

    막연한 시점의 10년 연 단위 흐름에서, 각 해가 어느 대운에 속하는지와 구간 안에서 대운이
    바뀌는 교운기(전환기)를 LLM에 전달한다(교운 가중은 이미 스코어에 반영 — 텍스트는 배경용).
    """
    lc = result.luck_cycles
    if lc is None or not lc.daewoon_table:
        return ""
    segs: list[str] = []
    transitions: list[int] = []
    entered: list[int] = []
    for dw in lc.daewoon_table:
        s = dw.approx_start_date.year if dw.approx_start_date else None
        e = dw.approx_end_date.year if dw.approx_end_date else None
        if s is None or (e or 9999) < start_year or s > end_year:
            continue
        span = f"{s}–{e}" if e else f"{s}–"
        tg = dw.stem_ten_god or ""
        label = f", {dw.luck_label}" if dw.luck_label else ""
        segs.append(f"{dw.ganji}({span}, {tg}{label})")
        if start_year < s <= end_year:  # 구간 안에서 새 대운이 시작 = 교운기
            transitions.append(s)
        elif dw.index > 0 and e is not None and e >= start_year:
            # 창 첫 해가 이 대운으로 넘어온 교운의 앞뒤 1년 안이면 그 교운도 싣는다(2026-12-11 —
            # '지금 대운' 창이 막 넘어왔거나 넘어오는 중인 교운을 빼고 10년 뒤 교운만 싣던 결함).
            # 교운일은 엔진 점수와 같은 출처(정확 교운일)다.
            _jiao = jiao_date_of(result, dw.approx_start_date)
            if abs(_jiao.year - start_year) <= 1:
                entered.append(_jiao.year)
    if not segs:
        return ""
    line = "대운 흐름(배경): " + " → ".join(segs)
    if entered:
        years = ", ".join(f"{t}년 무렵" for t in entered)
        line += f" · 구간 첫머리가 대운 교운기({years} 교운)의 앞뒤 1년 안"
    if transitions:
        years = ", ".join(f"{t}년 무렵" for t in transitions)
        line += f" · 이 구간 안에 대운 교운기({years}) — 전환 에너지가 강하게 작동"
    return f"\n[대운 배경 — {end_year - start_year + 1}년 흐름]\n" + line


def _is_day_range(intent: IntentJson) -> bool:
    """일 단위 범위(주간·단일일 포함) 질문인가 — 일별 일운 surface 게이트.

    단일 날짜(start==end)도 포함한다(2026-07-22 실로그: '9월 30일 이사 주의점'이
    당일 일운 데이터 없이 월·연 후보만 받아 두루뭉술한 기간 서술 + LLM 임의 간지
    서술로 빠지던 결함 — 특정일 질문일수록 그 날의 간지·길흉이 필수 근거다).
    """
    tr = intent.time_range
    return bool(
        tr is not None
        and tr.start
        and tr.end
        and tr.granularity.value == "day"
    )


def _is_single_day(intent: IntentJson) -> bool:
    """특정 하루(start==end, 일 단위)를 물은 질문인가 — 당일 집중 디렉티브 게이트.

    start가 날짜 라벨(YYYY-MM-DD, 길이 10)일 때만 참이다. 후속 상속으로 월 라벨('2026-11')에
    day granularity가 얹힌 intent가 들어와도 날짜 파싱(500)으로 가지 않게 한다(2026-10-23).
    """
    tr = intent.time_range
    return bool(
        tr is not None and tr.start and tr.end
        and tr.start == tr.end and tr.granularity.value == "day"
        and len(tr.start) == 10
    )


def _multi_day_focus_dates(intent: IntentJson) -> list[date]:
    """복수 날짜 집중 지시문 대상 날들 — 명시 복수 일자(C5d) 또는 짧은 일 범위(≤4일, 2일 이상).

    긴 범위(주간 등)는 기존 일별 흐름 블록·주간 서술이 담당하므로 비운다.
    """
    tr = intent.time_range
    if tr is None or tr.granularity is not Granularity.DAY or not tr.start or tr.end_offset_days:
        return []
    try:
        if tr.dates:
            return [date.fromisoformat(d) for d in tr.dates]
        if not tr.end or len(tr.start) != 10 or len(tr.end) != 10:
            return []
        start, end = date.fromisoformat(tr.start), date.fromisoformat(tr.end)
    except ValueError:
        return []
    span = (end - start).days + 1
    if span < 2 or span > _RANGE_DAY_NOTE_MAX:
        return []
    return [start + timedelta(days=i) for i in range(span)]


#: 관계 대상 질문 답변 지시(2026-10-13 데굴님 확정) — 근거표·천간/지지 병렬·가족 칸 제한.
_AGENT_QUESTION_DIRECTIVE = (
    "[관계 대상 질문] 사용자는 '누가'를 물었다. 첫 문장에서 [관계 대상] 블록의 관계 유형으로 "
    "답하라 — 시기 나열로 대신하지 말 것. 실존 인물이나 특정 회사를 지목·단정하지 말고 관계 "
    "유형과 그 근거(어느 기간의 어떤 십성)로만 말하며, 천간·지지의 관계 대상은 둘 다 가능한 "
    "쪽으로 나란히 다룬다. 시기는 근거로 짧게 덧붙인다."
)


def _prior_event_periods(prior_results: list, limit: int = 2) -> list[str]:
    """직전 답변 엔진 결과(`ResultSummaryRef` kind='event', label 'key@period', detail 'score N …')
    에서 점수 내림차순으로 서로 다른 기간 라벨을 최대 ``limit``개 뽑는다.

    Args:
        prior_results: 스레드 상태의 `last_results`.
        limit: 최대 기간 수.

    Returns:
        'YYYY' / 'YYYY-MM' 라벨 목록(없으면 빈 목록).
    """
    scored: list[tuple[int, str]] = []
    for ref in prior_results:
        if getattr(ref, "kind", "") != "event" or "@" not in str(getattr(ref, "label", "")):
            continue
        period = str(ref.label).partition("@")[2].strip()
        m = re.search(r"score\s+(\d+)", str(getattr(ref, "detail", "") or ""))
        if period:
            scored.append((int(m.group(1)) if m else 0, period))
    out: list[str] = []
    for _, period in sorted(scored, key=lambda t: -t[0]):
        if period not in out:
            out.append(period)
        if len(out) >= limit:
            break
    return out


# 후속 턴 '외모는 어떨까?'의 지시 대상 판정(2026-10-26) — 상대를 가리키는 표지 / 본인 표지
# (띄어쓰기 제거 비교).
_PARTNER_REFERENT_TOKENS = (
    "배우자", "상대", "그사람", "만날사람", "만나게될사람", "어떤사람", "인연",
)
_SELF_REFERENT_TOKENS = (
    "내외모", "제외모", "나의외모", "내인상", "내첫인상", "나는어떤", "저는어떤",
)


def _partner_appearance_question(question: str, prev_question_norm: str) -> bool:
    """외모·인상 질문이 본인 아닌 '만날 사람·배우자'를 가리키는가.

    현재 질문에 상대 표지가 있으면 True, 본인 표지가 있으면 False. 둘 다 없으면 스레드 직전
    질문(정규화, process_turn 갱신 전 스냅샷)이 관계 대상 질문('어떤 사람을 만나게 될까')이거나
    상대 표지를 담았는지로 승계한다. 직전 질문이 없거나 중립이면 종전대로 본인(False).

    Args:
        question: 이번 질문.
        prev_question_norm: 직전 턴 질문의 정규화 문자열(공백·문장부호 제거), 없으면 "".

    Returns:
        상대 외모 질문이면 True.
    """
    if not is_appearance_question(question):
        return False
    q = question.replace(" ", "")
    if any(t in q for t in _SELF_REFERENT_TOKENS):
        return False
    if any(t in q for t in _PARTNER_REFERENT_TOKENS):
        return True
    prev = prev_question_norm or ""
    if not prev:
        return False
    return detect_agent_question(prev) or any(t in prev for t in _PARTNER_REFERENT_TOKENS)


def _luck_pillar_for_label(birth: BirthInput, label: str) -> object | None:
    """사건 후보 기간 라벨(YYYY / YYYY-MM / YYYY-MM-DD) → 그 기간의 운 기둥."""
    try:
        if len(label) == 4:
            pls = luck_years(birth, [int(label)])
        elif len(label) == 7:
            pls = _luck_months_for_label(birth, label)
        elif len(label) >= 10:
            pls = luck_days(birth, int(label[:4]), int(label[5:7]))
        else:
            return None
    except (ValueError, IndexError):
        return None
    return next((pl for pl in pls if pl.label == label[: len(pl.label)]), None)


def _agent_relation_context(
    birth: BirthInput,
    result: ManseV2Result,
    intent: IntentJson,
    question: str,
    candidates: list,
    current_month: str | None,
    *,
    thread_id: str | None = None,
    turn_no: int | None = None,
    prior_results: list | None = None,
) -> list[str]:
    """'누가 제안을 해올까' — 사건 후보 상위 기간(최대 2)의 운 십성을 관계 대상으로 옮긴 블록.

    기간 우선순위: ①이번 턴 사건 후보 중 점수 상위 서로 다른 기간 2개 → ②(후속 턴, 후보 없음)
    스레드 직전 답변이 제시한 사건 시기(`state.last_results` kind='event', 점수 내림차순) →
    ③현재 절기월. ②가 없던 종전엔 "만난다면 어떤 사람?" 후속 턴이 현재 달(겁재)로 떨어져 직전
    턴의 "새 인연 @ 2027-03"과 모순되는 시기를 근거로 답했다(2026-10-26 실답).
    사회적 관계만 쓰고 가족 관계는 관계(연애·가족) 도메인 질문에서만 붙인다(2026-10-13 확정).
    """
    if not detect_agent_question(question):
        return []
    periods: list[str] = []
    for c in sorted(candidates, key=lambda c: -int(getattr(c, "score", 0))):
        label = str(getattr(c, "period", ""))
        if label and label not in periods:
            periods.append(label)
        if len(periods) >= 2:
            break
    if not periods and prior_results:
        periods = _prior_event_periods(prior_results, limit=2)
    if not periods and current_month:
        periods = [current_month]
    pillars = [pl for pl in (_luck_pillar_for_label(birth, lb) for lb in periods) if pl]
    if not pillars:
        return []
    from saju_engines.event_scoring import favorability_map

    gender = str(result.input_summary.get("gender", ""))
    lines, keys = agent_relation_lines(
        pillars, favorability_map(result), gender,
        include_family=intent.domain is Domain.RELATIONSHIP,
    )
    if not lines:
        return []
    _logger.info(
        "agent_relation_exposed thread=%s turn=%s periods=%s keys=%s",
        thread_id, turn_no, periods, keys,
    )
    return [
        "[관계 대상 — 사건 후보 기간의 운 십성을 나와의 관계 유형으로 옮긴 근거(엔진 값·근거표). "
        "천간·지지 둘 다 가능한 관계 대상이며 역할을 나누지 않는다]",
        *lines,
    ]


#: 진입 사건 키 — 통로 블록 대상(EMPLOYMENT_HISTORY_CALIBRATION.md §4, 2026-10-22).
_ENTRY_CHANNEL_KEYS = frozenset({EventKey.JOB_GAIN, EventKey.CAREER_CHANGE})
#: 성사 뒤 번복 주의 블록을 싣는 사건 키(2027-01-01) — 합격·채용·승진·이직 제안을 묻는 질문.
_OFFER_REVERSAL_EVENT_KEYS = frozenset({
    EventKey.JOB_GAIN, EventKey.CAREER_CHANGE, EventKey.PROMOTION, EventKey.EDUCATION_ADMISSION,
})
_ENTRY_CHANNEL_DIRECTIVE = ENTRY_CHANNEL_DIRECTIVE  # 공용(entry_channel) — 리포트와 동일
_PERSONAL_REPEAT_DIRECTIVE = PERSONAL_REPEAT_DIRECTIVE  # 공용(context_reducer) — 리포트와 동일


def _entry_channel_context(
    birth: BirthInput,
    result: ManseV2Result,
    intent: IntentJson,
    question: str,
    candidates: list,
    *,
    thread_id: str | None = None,
    turn_no: int | None = None,
) -> list[str]:
    """진입 사건(입사·이직) 질문 — 후보 상위 달(최대 2)의 운 십성을 관계 범주로 옮긴 '통로' 블록.

    본체는 `saju_engines.entry_channel`(리포트 J-06·J-07 과 공용). 관계 대상 질문과는 배타이고
    사건 후보가 없으면 블록도 없다(규칙 11).
    """
    if intent.event_key not in _ENTRY_CHANNEL_KEYS or detect_agent_question(question):
        return []
    from saju_engines.event_scoring import favorability_map

    gender = str(result.input_summary.get("gender", ""))
    lines, keys, periods = entry_channel_lines(
        candidates, lambda lb: _luck_pillar_for_label(birth, lb), favorability_map(result), gender,
    )
    if not lines:
        return []
    _logger.info(
        "entry_channel_exposed thread=%s turn=%s periods=%s keys=%s",
        thread_id, turn_no, periods, keys,
    )
    return lines


def _personal_repeat_present(candidates: list) -> bool:
    """페이로드 후보의 동반 신호에 개인 이력 반복 라벨이 있는가."""
    return any(
        s.startswith(PERSONAL_REPEAT_LABEL_PREFIX)
        for c in candidates for s in (getattr(c, "signals_ko", None) or [])
    )


def _entry_window_directive_needed(
    intent: IntentJson, horizon, *, is_retro: bool, is_structural: bool,
) -> bool:
    """두 칸 지시를 지평 경로와 별도로 붙여야 하는가 — 진입 사건·미래·비구조이면서 지평 지시에
    이미 포함되지 않았을 때(시점 명시 질문 '이번 11월에 취업' 포함, 2026-10-22 실답).

    지평이 일부러 두 칸을 끈 종류(`ENTRY_WINDOW_OFF_KINDS` — 구조 결정형 "퇴사하고 이직해도
    될까?"·구조 질문 "이직할수록 연봉이 오르는 사주야?"·택일 "이력서 넣기 좋은 날 알려줘"·몇 년도
    "몇 년도에 이직하게 될까?")에서는 여기서도 붙이지 않는다. 종전에는 지평의 첫 문단 지시
    ("추천일을 먼저"·"원국 기준 적합성을 먼저"·"달별 흐름은 풀지 말 것")와 두 칸 배정의 "첫 문단은
    '유력한 달을 찾아보니 ○월…'로 시작·유력한 달은 하나도 빠뜨리지 말고"가 같은 입력에 실렸다
    (2027-01-01 후속·후속 2).
    """
    if intent.event_key not in _ENTRY_CHANNEL_KEYS or is_retro or is_structural:
        return False
    if horizon is None:
        return True
    if getattr(horizon, "kind", "") in ENTRY_WINDOW_OFF_KINDS:
        return False
    return not getattr(horizon, "entry_window", False)


#: 두 칸 지시 예외(2026-10-23) — 창 안의 진입 후보가 모두 약하거나 검토월이면 성사 달로 세우지
#: 않는다.
_ENTRY_WINDOW_WEAK_NOTE = (
    "[진입 시기 두 칸 — 예외] 질문 창 안의 '{event}' 후보는 {reason}. 이런 달은 유력한 달로 "
    "세우지 말고 '검토·준비 달'로 밝혀라 — 첫 문단에서 이 달이 검토·준비 단계임을 먼저 말하고, "
    "자료에 없는 유력한 달·움직이는 달을 지어내지 말 것. '성사 달이 없다·기회가 없다'처럼 달이 "
    "없다고 선언하지는 말 것(이 달의 단계만 말하면 된다). "
    "'가장 유력·강하게 움직이는'처럼 위 절대 강도 표현을 넘어서는 말을 쓰지 말 것."
)
#: 약함 판정 경계 — tone_for_score 의 '조짐이 약하게 있습니다' 상한(55 미만).
_ENTRY_WEAK_SCORE_MAX = 55


def _entry_window_weak_note(candidates: list[LlmEventCandidate], intent: IntentJson) -> str | None:
    """창 안의 진입 사건 월 후보가 전부 약함(55점 미만) 또는 검토월이면 예외 지시문, 아니면 None.

    실답(2026-10-23 '11월은 어때?'): 유일한 후보가 '조짐이 약하게'+검토월인데 두 칸 지시가 그 달을
    성사 달로 세워 '가장 유력한 성사 달'이 됐다. 강한 비검토 후보가 하나라도 있으면 기본 지시
    그대로.
    """
    from saju_engines.context_reducer import tone_for_score

    month_cands = [
        c for c in candidates
        if len(c.period) == 7 and c.event_key in _ENTRY_CHANNEL_KEYS
    ]
    if not month_cands:
        return None
    if any(c.score >= _ENTRY_WEAK_SCORE_MAX and not c.review_month for c in month_cands):
        return None
    reasons: list[str] = []
    if all(c.score < _ENTRY_WEAK_SCORE_MAX for c in month_cands):
        labels = sorted({tone_for_score(c.score) for c in month_cands})
        reasons.append("강도가 '" + "·".join(labels) + "'에 그친다")
    if any(c.review_month for c in month_cands):
        reasons.append("공망 충발로 '검토월'(실행월 아님) 표지가 붙었다")
    event = event_ko(intent.event_key) if intent.event_key is not None else "진입 사건"
    return _ENTRY_WINDOW_WEAK_NOTE.format(event=event, reason="·".join(reasons))


def _entry_slot_candidates(payload: LlmInput) -> list:
    """두 칸 엔진 배정의 입력 — 질문 창 전체의 진입 월 후보(없으면 실린 이벤트 후보).

    2026-11-20: 배정을 `payload.event_candidates`(상위 N개)로 하면 '창 안에 유력한 달이 없다'가
    선별 순서에 좌우된다(실답 web-mwobgi4o — 98점 달이 선별에서 빠져 '성사 가능 달 없음'). 배정·
    결정 행동 허용 시기·커버리지 감사가 모두 이 함수를 거쳐 같은 모집단을 본다.
    """
    return list(payload.entry_window_candidates or payload.event_candidates)


def _entry_slot_block(
    candidates: list, intent: IntentJson, question: str, *, recommend: bool = False,
) -> tuple[str | None, dict[str, str]]:
    """두 칸 엔진 배정 — (지시문, 승계 저장용 {'done','move'}). 월 진입 후보가 없으면 (None, {}).

    배정은 `saju_engines.entry_slots.assign_entry_slots`(채팅·리포트 공용)이 한다. '최대한 빨리'
    질문이면 가장 이른 유력한 달을 짚게 한다. `candidates` 는 `_entry_slot_candidates(payload)` —
    질문 창 전체의 진입 월 후보다. `recommend` 면 지시문 끝에 추천하는 달 문장을 붙인다.
    """
    assignment = assign_entry_slots(candidates)
    if assignment is None:
        return None, {}
    # 두 모드 병행 관측(§4-7) — 운영 모드와 다른 모드의 성사 달 후보를 로그로 남겨 전환 전후 비교.
    other_mode = "direction" if assignment.mode == "trigger" else "trigger"
    other = assign_entry_slots(candidates, mode=other_mode)
    _logger.info(
        "entry_slot_modes mode=%s done=%s likely=%s possible=%s move=%s other_mode=%s "
        "other_done=%s",
        assignment.mode, assignment.done_periods, assignment.likely_periods,
        assignment.possible_periods, assignment.move_periods,
        other_mode, other.done_periods if other is not None else [],
    )
    ganji = {c.period: c.ganji for c in candidates if len(c.period) == 7 and c.ganji}
    event = event_ko(intent.event_key) if intent.event_key is not None else "진입 사건"
    directive = entry_slot_directive(
        assignment, event_ko=event, ganji_by_period=ganji,
        earliest_asked=is_earliest_question(question), recommend=recommend,
    )
    return directive, assignment.to_state_slots()


#: 직전 안내 유지 지시(2026-10-23) — 같은 진입 사건의 시점 후속에 직전 두 칸을 주입한다.
_PRIOR_ENTRY_SLOTS_DIRECTIVE = (
    "[진입 시기 — 직전 안내 유지] 이 스레드에서 직전에 {slots}로 안내했다. 이번에 물은 "
    "{asked}은(는) 그 두 달과 같은 달이면 같은 칸으로 그대로 말하고, 다른 달이면 '그 앞 단계"
    "(준비·검토)'인지 '두 달 사이'인지부터 밝혀라. 직전 안내를 뒤집어 이 달만 새로 가장 유력한 "
    "달로 올리지 말 것(이번 엔진 배정 블록이 이 달을 유력한 달로 들면 그대로 따른다) — 자료가 "
    "직전 안내와 "
    "다르게 읽히면 '직전에 안내한 유력한 달은 그대로이고, 이 달은 …'처럼 둘을 함께 말하라."
)
#: 직전 안내 유지 — 시점을 열어 둔 '언제' 후속(2026-10-24, 실답 web-mvm8zqyr: 1턴 '내년 4월 취업' →
#: 2턴 '최대한 빨리 언제'가 성사 달을 2027-04에서 2027-02(국면 달)로 뒤집음).
_PRIOR_ENTRY_SLOTS_OPEN_DIRECTIVE = (
    "[진입 시기 — 직전 안내 유지] 이 스레드에서 직전에 {slots}로 안내했다. 이번 질문은 시점을 "
    "열어 둔 '언제' 질문이다 — 직전에 안내한 유력한 달을 빼거나 뒤집지 말 것(유력한 달의 범위는 "
    "이번 엔진 배정 블록을 따른다). 그보다 "
    "이른 달은 '그 앞 단계(움직이는 달·준비)'로 두고, 자료가 직전 안내와 다르게 읽히면 '직전에 "
    "안내한 유력한 달은 그대로이고, 이 달은 …'처럼 둘을 함께 말하라."
)


def _record_entry_slots(
    state: ConversationState,
    answer: str,
    today: date,
    thread_id: str | None,
    engine_slots: dict | None = None,
) -> None:
    """진입 사건 답의 성사 달·움직이는 달을 상태에 저장한다(없으면 기존 유지).

    1차 원천은 엔진 배정(`engine_slots`, 2026-10-24) — 실답(web-mvm8zqyr)에서 1턴 답이 두 칸 표지를
    쓰지 않아 파싱이 비고, 승계가 끊겨 2턴이 성사 달을 뒤집었다. 엔진 배정의 'done'은 항상 우선하고,
    'move'는 답 파싱값이 있으면 그것(사용자 리드타임 반영)·없으면 엔진값. 둘이 어긋나면 로그로
    남긴다. 실패는 로그만(답변 영속·원장 갱신과 무관).
    """
    try:
        li = state.last_intent
        if li is None or li.event_key not in _ENTRY_CHANNEL_KEYS:
            return
        parsed = extract_entry_slots(answer, today)
        engine = {k: v for k, v in (engine_slots or {}).items() if k in ("done", "move") and v}
        if not parsed and not engine:
            return
        slots: dict[str, str] = {}
        if engine.get("done"):
            slots["done"] = engine["done"]
        elif parsed.get("done"):
            slots["done"] = parsed["done"]
        if parsed.get("move"):
            slots["move"] = parsed["move"]
        elif engine.get("move"):
            slots["move"] = engine["move"]
        if engine.get("done") and parsed.get("done") and engine["done"] != parsed["done"]:
            _logger.warning(
                "entry_slots_mismatch engine_done=%s answer_done=%s thread=%s",
                engine["done"], parsed["done"], thread_id,
            )
        state.entry_slots = {
            **slots, "event_key": li.event_key.value, "turn_no": state.turn_no,
            "source": "engine" if engine.get("done") else "answer",
        }
        _logger.info("entry_slots_recorded slots=%s thread=%s", state.entry_slots, thread_id)
    except Exception:  # noqa: BLE001 — 승계 저장 실패는 답변 영속과 무관
        _logger.exception("entry_slots 저장 실패 thread=%s", thread_id)


def _prior_entry_slots_directive(
    state: ConversationState | None, intent: IntentJson, luck_month: str, *, is_followup: bool,
) -> str | None:
    """직전 두 칸 승계 지시문 — 같은 진입 사건·직전 달이 아직 지나지 않았을 때.

    명시 시점 후속('11월은 어때?')과 시점을 열어 둔 '언제' 후속 둘 다 받는다(2026-10-24). 후속 링크
    판정(`is_followup`)은 같은 사건 키가 아니면 보지 않는다 — 같은 스레드에서 같은 진입 사건을 다시
    묻는 것 자체가 연속이며, 링크 규칙이 NEW 로 끊은 턴(실답 2턴 '최대한 빨리 취업하려면 언제')에서
    승계가 비켜 가던 결함의 교정. 다른 사건 키·장기(연 단위) 질문은 주입하지 않는다.

    Args:
        luck_month: 현재 절기월 라벨(YYYY-MM) — 두 칸이 모두 지난 달이면 주입하지 않는다.
        is_followup: 링크 판정(관측용 — 같은 사건 키면 가산 조건으로 쓰지 않는다).
    """
    del is_followup  # 같은 사건 키가 연속성의 근거(위 docstring)
    if state is None or not state.entry_slots:
        return None
    slots = state.entry_slots
    if intent.event_key is None or intent.event_key.value != slots.get("event_key"):
        return None
    live = {k: slots[k] for k in ("done", "move") if slots.get(k) and slots[k] >= luck_month}
    if not live:
        return None
    names = {"done": "유력한 달", "move": "움직이는 달"}
    slots_ko = "·".join(f"{names[k]} {format_ym_ko(v)}" for k, v in live.items())
    tr = intent.time_range
    if tr is not None and tr.start and len(tr.start) >= 7:
        return _PRIOR_ENTRY_SLOTS_DIRECTIVE.format(slots=slots_ko, asked=format_ym_ko(tr.start[:7]))
    if tr is None or not tr.start:
        return _PRIOR_ENTRY_SLOTS_OPEN_DIRECTIVE.format(slots=slots_ko)
    return None  # 연 단위 명시('2027년')는 월 두 칸 승계 대상이 아니다


#: 질문 기간 운 도화 블록의 범위 상한 — 날짜 14일·월 12개·연 3개(무관한 기간까지 일괄 확대 금지).
_LUCK_DOHWA_MAX_DAYS = 14
_LUCK_DOHWA_MAX_MONTHS = 12
_LUCK_DOHWA_MAX_YEARS = 3


def _luck_pillars_for_range(birth: BirthInput, tr: TimeRange) -> list:
    """질문한 기간의 운 기둥 — 일(14일 이내·지목 날짜)·월(12개 이내)·연(3개 이내)만."""
    start, end = tr.start or "", tr.end or tr.start or ""
    try:
        if tr.granularity is Granularity.DAY:
            d0, d1 = date.fromisoformat(start[:10]), date.fromisoformat(end[:10])
            if not (d0 <= d1 and (d1 - d0).days < _LUCK_DOHWA_MAX_DAYS):
                return []
            wanted = set(tr.dates) or {
                (d0 + timedelta(days=i)).isoformat() for i in range((d1 - d0).days + 1)
            }
            months = sorted({w[:7] for w in wanted})
            return [
                pl for ym in months for pl in luck_days(birth, int(ym[:4]), int(ym[5:7]))
                if pl.label in wanted
            ]
        if tr.granularity is Granularity.MONTH:
            y0, m0, y1, m1 = int(start[:4]), int(start[5:7]), int(end[:4]), int(end[5:7])
            span = (y1 - y0) * 12 + (m1 - m0) + 1
            if not (0 < span <= _LUCK_DOHWA_MAX_MONTHS):
                return []
            wanted = {
                f"{y0 + (m0 - 1 + i) // 12}-{(m0 - 1 + i) % 12 + 1:02d}" for i in range(span)
            }
            # 'YYYY-01' 라벨은 전년도 호출에만 있다(2026-10-14 검수: "내년 1월 연애운" 빈 결과).
            return [pl for pl in _luck_months_covering(birth, wanted) if pl.label in wanted]
        if tr.granularity is Granularity.YEAR:
            y0, y1 = int(start[:4]), int(end[:4])
            if not (0 <= y1 - y0 < _LUCK_DOHWA_MAX_YEARS):
                return []
            return luck_years(birth, list(range(y0, y1 + 1)))
    except (ValueError, IndexError):
        return []
    return []


def _luck_dohwa_context(
    birth: BirthInput,
    result: ManseV2Result,
    intent: IntentJson,
    question: str,
    covered: set[str],
    *,
    thread_id: str | None = None,
    turn_no: int | None = None,
) -> list[str]:
    """날짜·기간이 있는 도화 관련 질문(연애·매력)에 그 기간의 운 도화를 싣는다(2026-10-13).

    기간 총운(일·월·연 운세)은 운 신살 줄에 운 도화를 이미 싣지만, '10월 5일 연애운'처럼 주제가
    정해진 기간 질문은 운 신살을 싣지 않았다. 같은 판정·십성군·기간 제한 규칙을 쓰도록 공용 빌더
    (`chart_interpretation.luck_dohwa_sinsal_line`)를 재사용하고, 관계 도메인이거나 도화·매력을 직접
    물은 질문에만 붙인다(무관한 주제로 일괄 확대 금지). 기간 총운에 이미 실린 기간(`covered`)은
    건너뛰어 같은 운 도화가 두 번 들어가지 않게 한다. 원국 도화(구조 블록)와는 다른 층이다.

    Returns:
        LLM 입력 줄 목록(해당 없으면 빈 목록).
    """
    tr = intent.time_range
    if tr is None or not tr.start:
        return []
    if not (intent.domain is Domain.RELATIONSHIP or is_appearance_question(question)):
        return []
    lines: list[str] = []
    keys: list[str] = []
    for pl in _luck_pillars_for_range(birth, tr):
        if pl.label in covered:
            continue
        built = luck_dohwa_sinsal_line(result, pl)
        if built is None:
            continue
        line, key = built
        lines.append(line)
        keys.append(f"{key}@{pl.label}")
    if not lines:
        return []
    _logger.info(
        "dohwa_text_exposed surface=chat_luck_range thread=%s turn=%s keys=%s",
        thread_id, turn_no, keys,
    )
    return [
        "[질문 기간 운 도화 — 원국 도화와 별개 층(그 기간에 들어온 도화). 질문한 기간에만 적용하고 "
        "다른 기간이나 타고난 매력으로 넓히지 말 것]",
        *lines,
    ]


def _weekly_overview_lines(
    birth: BirthInput,
    intent: IntentJson,
    today: date,
) -> list[str]:
    """주간(일 범위) 질문에 7일 일별 일운(간지·길흉·십성)을 surface한다(2026-06-18 보완).

    주간 질문이 일별 데이터 없이 월운으로 뭉뚱그려지던 결함 보완 — 날짜별 간지·길흉(용/희/한/기/
    구)·십성을 제공해 LLM이 하루씩 짚게 한다. 점수·간지는 엔진 계산값(절대원칙 1). 14일 이내만.

    줄마다 십성의 자리(천간/지지)와 길흉의 기준(천간)을 밝힌다(2026-11-16) — 실답에서 '기신 ·
    십성 편관/비견'을 받고 지지 비견만 골라 "비견의 기운이 힘을 실어주는 날"로 썼다.
    """
    tr = intent.time_range
    if tr is None or not tr.start or not tr.end:
        return []
    try:
        start = date.fromisoformat(tr.start[:10])
        end = date.fromisoformat(tr.end[:10])
    except ValueError:
        return []
    # 단일 날짜(start==end)도 허용 — 특정일 질문의 당일 간지·길흉 근거(2026-07-22).
    if not (start <= end and (end - start).days <= 14):
        return []
    try:
        chart = calculate(birth.model_copy(update={"reference_date": start}))
        if chart.luck_cycles is not None:
            window = daily_luck_window(chart, start, end)
            chart = chart.model_copy(
                update={"luck_cycles": chart.luck_cycles.model_copy(update={"daily_luck": window})}
            )
        comps = CompositeBuilder(_DICTS).build(
            chart, "chat", "1.0.0", f"{today.isoformat()}T00:00:00+00:00"
        )
        days = sorted(
            (
                c
                for c in comps
                if c.level is CompositeLevel.DAY
                and start.isoformat() <= c.period_key <= end.isoformat()
            ),
            key=lambda c: c.period_key,
        )
    except Exception:  # noqa: BLE001 — 일별 산출 실패가 일반 풀이를 막지 않도록
        return []
    if tr.dates:
        # 복수 명시 일자(C5d) — 사용자가 지목한 날만(사이 날은 질문 대상이 아니다).
        _asked = set(tr.dates)
        days = [c for c in days if c.period_key in _asked]
    if not days:
        return []
    if tr.dates:
        header = (
            f"[해당 날짜들({'·'.join(c.period_key for c in days)}) 일운 — 간지·길흉"
            "(용신/희신/한신/기신/구신)·십성. 사용자가 지목한 날들이다 — 날짜별로 각각 짚고 "
            "마지막에 서로 비교할 것. 사이 날은 묻지 않았다]"
        )
    else:
        header = (
            f"[해당 일({start.isoformat()}) 일운 — 간지·길흉(용신/희신/한신/기신/구신)·십성. "
            "이 날을 중심으로 서술할 것]"
            if start == end
            else (
                f"[해당 기간({start.isoformat()}–{end.isoformat()}) 일별 흐름 — 일운 간지·길흉"
                "(용신/희신/한신/기신/구신)·십성. 날짜별로 하루씩 짚어 서술하고 월 단위로 "
                "뭉뚱그리지 말 것]"
            )
        )
    lines = [header]
    for c in days:
        d = date.fromisoformat(c.period_key)
        lines.append(
            f"- {c.period_key}({_WEEKDAY_KO[d.weekday()]}) {c.ganji.stem}{c.ganji.branch} · "
            f"천간 {c.ten_god.stem}({c.favorability}) · 지지 {c.ten_god.branch_main}"
        )
    lines.append(
        "읽는 법: 괄호의 길흉은 그날 천간 기준이다. 날을 풀이할 때 천간 십성과 지지 십성을 함께 "
        "말하고, 천간이 기신·구신인 날을 지지 십성만 들어 유리한 날로 말하지 않는다."
    )
    return lines


# Intent 임베딩 보조 게이트 — 규칙이 domain을 못 정한(general) 경우에만 보강(rules-first).
# 보수적 임계·마진(2026-06-18 A안): 토이 평가셋 기준 초안 — 실제 로그 평가셋으로 재튜닝 대상.
_INTENT_SIM_MIN_SCORE = 0.55
_INTENT_SIM_MIN_MARGIN = 0.05
# 시점(TimeBucket) 임베딩 보조 게이트 — 규칙이 시점을 못 잡은(time_range None) 경우에만 보강.
# 시점 버킷은 의미가 인접해 주제어가 섞이면 마진이 매우 작다(측정값 0.00~0.10) — 마진 의존은
# recall을 죽인다. 대신 ①점수 게이트(비시점 질문은 0.55 미만이거나 ②비합성 앵커(vague/past/
# timeless, 높은 점수)로 흡수)로 안전성을 확보한다. reviewed:false 초안 — 실로그 평가셋 재튜닝 대상.
_TIME_SIM_MIN_SCORE = 0.58
_TIME_SIM_MIN_MARGIN = 0.0


def _augment_domain_by_similarity(intent: IntentJson, question: str) -> IntentJson:
    """규칙이 domain=GENERAL로만 잡은 질문을 임베딩 분류기로 보강한다(보조 신호, rules-first).

    domain(general→구체)과 event(미지정 시)만 채운다 — query_type·점수·간지·판정엔 미개입
    (절대원칙 1·9). 분류기 비활성(의존성·모델 부재)·저신뢰·general 제안이면 원본 그대로 반환한다.
    """
    if intent.domain is not Domain.GENERAL:
        return intent
    from saju_engines.intent_embedding import get_intent_classifier

    sug = get_intent_classifier().classify(question)
    if (
        sug is None
        or sug.domain == "general"
        or sug.score < _INTENT_SIM_MIN_SCORE
        or sug.margin < _INTENT_SIM_MIN_MARGIN
    ):
        return intent
    event = intent.event_key
    if event is None and sug.event is not None:
        event = EventKey(sug.event)
    return intent.model_copy(
        update={
            "domain": Domain(sug.domain),
            "event_key": event,
            "event_keys": intent.event_keys or ([event] if event else []),
        }
    )


def _augment_time_by_similarity(
    intent: IntentJson,
    question: str,
    today: date,
    current_month_label: str | None,
) -> IntentJson:
    """규칙이 시점을 못 잡은(time_range None) 질문을 임베딩 분류기로 보강한다(보조, rules-first).

    합성 가능한 구체 버킷(이번 주/달·올해 등 변형 표현)만 결정론 TimeRange로 채운다. 분류기
    비활성·저신뢰·비합성 버킷(막연 미래/과거 회고/구조)이면 None을 유지해 다운스트림(vague_future·
    회고 경로)이 그대로 처리한다. 점수·간지·판정엔 미개입(절대원칙 1·9). 날짜는 결정론 계산.
    """
    if intent.time_range is not None:
        return intent  # 규칙이 이미 시점 확정 — rules-first
    # 기간 없이 '달/날짜' 입도만 명시한 질문('이직하기 좋은 달 추천해줘')은 시점 표현이
    # 아니라 입도 요청이다 — 유사도 분류기가 '이번 달' 같은 구체 시점으로 오주입하면
    # 12개월 창이 한 달로 좁혀지고 입도 라우팅이 막힌다(2026-07-03 실사례 결함). 보강 스킵
    # (멀티턴 '언제·추천형 질문 시점 미승계' 가드와 동일 원리).
    if _timing_granularity(question) is not None:
        return intent
    # 무시점·무분야 질문(B3 판정표 too_broad — '앞으로 내 운세 알려줘' 류)은 시점을 합성하지
    # 않는다. 완곡 표현에 시점이 주입되면 too_broad '좁혀볼까요' 관문을 우회해 종합운으로
    # 흘러가는 회귀 방지(2026-07-06). 도메인 유사도 보강 이후에 호출되므로, 여기서 too_broad면
    # 유사도로도 분야를 못 잡은 질문이다.
    if assess(intent, question).status == "too_broad":
        return intent
    from saju_engines.time_embedding import get_time_classifier
    from saju_engines.time_parser import bucket_to_range

    sug = get_time_classifier().classify(question)
    if sug is None or sug.score < _TIME_SIM_MIN_SCORE or sug.margin < _TIME_SIM_MIN_MARGIN:
        return intent
    tr, _scope = bucket_to_range(sug.label, today, current_month_label)
    if tr is None:
        return intent  # 비합성 버킷 — 막연/회고/구조는 합성하지 않고 다운스트림 위임
    return intent.model_copy(update={"time_range": tr})


def _augment_companion_mode_by_similarity(intent: IntentJson, question: str) -> IntentJson:
    """규칙이 비교 mode를 못 잡은 완곡·변형 표현을 유사도로 보강한다(P3d-2, rules-first, gated).

    augment_subject_mode가 안전장치 조합(rules-first + 2명 이상 대상 구성 + companion_only 제외 +
    score≥0.60/margin≥0.05)을 모두 만족할 때만 subject_mode를 승격한다. 승격되면 query_type도
    COMPARISON으로 올려 assess의 '2명+single=모호' need_subject를 피한다. 점수·간지·판정 미개입.
    현 ONNX 이득은 modest(전용 튜닝은 후속) — 규칙이 못 잡은 좁은 잔여만 보강.
    """
    subs = intent.subjects
    non_self = [s for s in subs if s.kind is not SubjectKind.SELF]
    has_self = any(s.kind is SubjectKind.SELF for s in subs)
    new_mode = augment_subject_mode(
        intent.subject_mode,
        question,
        len(non_self),
        has_self,
    )
    if new_mode is intent.subject_mode:
        return intent
    updates: dict[str, object] = {"subject_mode": new_mode}
    if intent.query_type not in (
        QueryType.FEEDBACK_CORRECTION,
        QueryType.TERMINOLOGY_EDUCATION,
        QueryType.EMOTIONAL_SUPPORT,
        QueryType.OUT_OF_SCOPE,
    ):
        updates["query_type"] = QueryType.COMPARISON
    return intent.model_copy(update=updates)


# 직전 풀이 재검토(claim recheck) 시 LLM에 주입하는 지시문 — 출생정보 재요청 금지·엔진 근거 재검토.
_RECHECK_DIRECTIVE = (
    "[직전 풀이 재검토 — 사용자가 직전 답변에 이의·반문을 제기함] 사주·출생정보는 이미 확정돼 "
    "있으니 절대 다시 묻지 말 것. 위 '이전 판정(prior_claims)'과 아래 엔진 후보·근거로 직전 "
    "풀이를 재검토하라. 사용자의 반문이 타당하면 솔직히 인정·정정하고, 직전 판정이 맞으면 "
    "간지·신호 근거를 들어 차분히 재확인하라. 특히 '관계가 시작되는 시기'와 '신호가 발생하는 "
    "시기'의 차이(트리거≠실행), 가능성 단계(관심·인연 의식 → 관계 진전)를 구분해 설명하라. "
    "단정·예언은 금지."
)
# 정정 답 계약(2026-10-01 데굴님 승인) — 이의 턴("네가 추천했잖아")은 새 추천 요청이 아니라 이전
# 답변과 현재 답변의 모순을 해소하라는 요청이다. 실로그(커튼 색): 일반 상담 답으로 생성하자 현재
# 결론을 그럴듯하게 설명하며 이전 발언까지 부인했고, 월운 서술을 길게 덧붙였다.
_CHALLENGE_DIRECTIVE = (
    "[정정 답 계약 — 사용자가 네 이전 발언을 인용해 이의를 제기했다] 이 순서로 답하라. "
    "①이전 발언 확인: [이전 발언 원문]에 해당 발언이 있으면 '맞아요, 제가 앞서 …라고 "
    "말씀드렸습니다'로 "
    "먼저 인정한다(부인·'그런 뜻이었다'로 바꿔 말하기 금지). 원문에 없으면 '그 말씀은 드리지 "
    "않았다'고 "
    "부드럽게 밝힌다. ②모순의 성격을 하나로 분류해 말한다 — (a) 같은 정보로 결론을 뒤집었다(이전 "
    "발언이 엔진 자료와 어긋났다) → 오류를 인정하고 그 추천·판정을 철회한다 / (b) 이번에 새 조건이 "
    "더해져 결론이 달라졌다 → 새 조건과 달라진 이유를 설명한다 / (c) 대상·시점·용도가 달라 둘 다 "
    "성립한다 → 각각 어느 조건에서 유효한지 / (d) 근거가 부족해 판단 불가 → 모순은 인정하되 새 "
    "결론을 "
    "단정하지 않고 필요한 정보를 묻는다. ③유지·철회 범위를 명시한다 — 추천이 잘못됐다면 '설명 "
    "보완'이 "
    "아니라 '추천 수정'으로 처리한다. ④[사용자 제공 정보]의 배제 조건·사용자 해석을 반영한 후속 "
    "답을 "
    "짧게 덧붙인다(배제한 선택지를 대안으로 다시 내밀지 말 것). 이 턴에서는 새 월별 흐름·연도 "
    "나열·성격 서사를 생성하지 말고 모순 해소에 집중할 것."
)
# claim recheck 상속 대상이 되는 '분석' query_type(정책·구조 라우트 제외).
_RECHECK_ANALYSIS_QTYPES = frozenset(
    {
        QueryType.FORTUNE_OVERVIEW,
        QueryType.DOMAIN_ANALYSIS,
        QueryType.TIMING_SEARCH,
        QueryType.EVENT_EXPLANATION,
        QueryType.RELATIONSHIP_ANALYSIS,
        QueryType.REMEDY,
        QueryType.DECISION_SUPPORT,
        QueryType.DATE_RECOMMENDATION,
    }
)


def _is_undated_job_report(question: str, intent: IntentJson) -> bool:
    """시점 없이 직장 이탈(본인의 완료형 보고)을 알리고 그 까닭을 묻는 질문인가.

    사건 설명 유형이고 자체·승계 시점이 없으며 다른 대화 행위(사건 보고형 등)로 잡히지 않은
    턴만 해당한다. 일터 낱말 없는 '잘렸다·쫓겨났다'는 대화 계층이 직업 맥락으로 확인해 직업 변화
    사건으로 올린 경우에만 받는다.
    """
    if intent.query_type is not QueryType.EVENT_EXPLANATION or intent.dialogue_act:
        return False
    tr = intent.time_range
    if tr is not None and (tr.start or tr.type == "open_when"):
        return False
    if is_job_separation(question):
        return bool(report_sentences(question))
    return intent.event_key is EventKey.CAREER_CHANGE and is_bare_job_separation(question)


def _recheck_continuation(
    intent: IntentJson,
    prior_intent: IntentJson | None,
) -> tuple[IntentJson, bool]:
    """FEEDBACK_CORRECTION(이의/반문) + 직전 분석 맥락이면 직전 주제 상속해 분석 intent로 전환한다.

    canned 'claim_recheck' 폴백(출생정보 재요청) 대신 직전 도메인·이벤트·시점을 이어받아 정상
    분석 경로로 흘려, recheck 지시문으로 엔진 근거 재검토를 시킨다(B — 멀티턴 재검산). 직전 맥락이
    없거나 직전이 분석 질문이 아니면 전환하지 않는다(기존 canned 유지 — 새 스레드·진짜 정정 보호).

    Args:
        intent: 현재 턴 intent(query_type=FEEDBACK_CORRECTION일 수 있음).
        prior_intent: 직전 턴 intent(스레드 상태). None이면 맥락 없음.

    Returns:
        (전환된 intent, is_recheck). is_recheck=True면 recheck 지시문을 주입해야 한다.
    """
    if intent.query_type is not QueryType.FEEDBACK_CORRECTION or prior_intent is None:
        return intent, False
    if prior_intent.query_type not in _RECHECK_ANALYSIS_QTYPES:
        return intent, False  # 직전이 분석 질문이 아니면 재검토 대상 아님
    new = intent.model_copy(
        update={
            "query_type": prior_intent.query_type,
            "domain": intent.domain if intent.domain is not Domain.GENERAL else prior_intent.domain,
            "event_key": intent.event_key or prior_intent.event_key,
            "event_keys": intent.event_keys or prior_intent.event_keys,
            "time_range": intent.time_range or prior_intent.time_range,
        }
    )
    return new, True


def _attach_subject_plan(
    plan: ExecutionPlan,
    intent: IntentJson,
    base_subject_id: str | None,
    base_label: str,
    partner_ref: dict | None,
    alias_index: dict[str, list[AliasEntry]] | None,
    question: str = "",
) -> ExecutionPlan:
    """P1 — 대상 조합(effective_subjects/mode/injection)을 계산해 plan에 shadow로 싣는다.

    per_subject 등 실행 분기는 바꾸지 않는다(계산/실행 분리). P0 해소 대상(intent.subjects)과
    FE 칩 첨부 동반자(partner_ref)를 병합하며, alias_index로 관계·매칭 별칭을 보강한다.

    question은 상호 술어 판정에만 쓴다 — 칩으로만 첨부돼 발화에 상대 언급이 없으면
    intent.subject_mode가 동반자를 세지 못해 '다시 만날 수 있을까'류가 companion_only로
    떨어진다(2026-07-31 실로그 '나 × 전남친': 궁합인데 상대 명식만 풀이).
    """
    companion_meta: dict[str, AliasEntry] = {}
    for entries in (alias_index or {}).values():
        for e in entries:
            companion_meta.setdefault(e.subject_id, e)

    attached: list[AttachedCompanion] = []
    if partner_ref:
        label = partner_ref.get("label") or "상대"
        sid = partner_ref.get("subjectId") if partner_ref.get("mode") == "registered" else None
        if sid:
            rel = companion_meta[sid].relation_to_user if sid in companion_meta else None
            attached.append(AttachedCompanion(subject_id=sid, label=label, relation_to_user=rel))
        elif partner_ref.get("mode") == "inline":
            # 즉석 상대도 관계를 싣는다 — 등록 동반자만 관계가 전달되던 결함(2026-07-31).
            # 관계가 빠지면 대인 관계 근거로 본인을 함께 볼 수 없어 companion_only 로
            # 떨어지고, 궁합인데 상대 명식만 풀이된다.
            attached.append(AttachedCompanion(
                subject_id="inline:partner", label=label,
                relation_to_user=partner_ref.get("relationType") or None,
            ))

    eff, mode, injection = build_effective_subjects(
        intent.subjects,
        intent.subject_mode,
        base_subject_id=base_subject_id,
        base_label=base_label,
        attached=attached,
        companion_meta=companion_meta,
        self_implied=implies_self_counterpart(question),
    )
    return plan.model_copy(
        update={
            "effective_subjects": eff,
            "companion_read_mode": mode,
            "subject_injection": injection,
        }
    )


def chat(
    birth: BirthInput,
    question: str,
    today: date | None = None,
    dry_run: bool = False,
    thread_id: str | None = None,
    store: ConversationStore | None = None,
    persona: PersonaConfig | None = None,
    owner_id: str | None = None,
    subject_id: str | None = None,
    subject_label: str = "회원",
    partner_birth: BirthInput | None = None,
    partner_label: str = "상대",
    partner_ref: dict | None = None,
    employment_form: str | None = None,
    occupation_status: str | None = None,
    relationship_status: str | None = None,
    occupation_category: str | None = None,
    prior_answer: str | None = None,
    companion_alias_index: dict[str, list[AliasEntry]] | None = None,
    companion_births: dict[str, BirthInput] | None = None,
) -> ChatResponse:
    """질문을 풀이한다(첫 intent 기준, 다중 intent는 메타로 동반).

    Args:
        birth: 대상 출생 정보(현 단계 subject=요청 본문의 차트).
        question: 사용자 질문 원문.
        today: 기준일(미지정 시 reference_date 또는 오늘).
        dry_run: True면 LLM 미호출, 직렬화된 입력 본문을 반환(검증/개발용).
        thread_id: 지정 시 멀티턴 — 스레드 상태를 복원/갱신(Phase 4 Conversation Layer).
        store: 스레드 저장소(미지정+thread_id 있으면 기본 DSN으로 생성).

    Returns:
        ChatResponse — 정책/판정 라우트는 LLM·엔진 미호출로 즉시 응답.
    """
    today = today or birth.reference_date or date.today()
    birth_year = birth.birth_date.year
    # 절기 기준 당월 라벨 — '이번 달' 등 상대 시점 파싱에 주입(차트 미산출 시점이라 KST 기준;
    # 차트 타임존이 KST와 다른 드문 경우의 절기 경계 오차는 후속 창 재산출에서 보정된다).
    luck_month = _current_luck_month(today)

    # 멀티턴: 스레드 상태 복원 → 대화 엔진 경유(대상 해소·슬롯 상속·반복 감지).
    state: ConversationState | None = None
    _prev_question_norm = ""
    _prev_question_text = ""  # 직전 질문 원문 — 사실 제시형 반문 턴의 '다시 답할 질문'
    repeated = False
    is_followup_turn = False
    _qf_subject_inherited: bool | None = None  # 질문 이해 층 shadow 대조값(멀티턴에서만 확정)
    _is_challenge_turn = False  # 이의·인용 반문 턴(CHALLENGE 링크) — 정정 답 계약·원장 주입 근거.
    prior_intent = None  # 직전 턴 intent — 활성 스레드 맥락 기반 broad 제안용.
    _prior_answer_domain: Domain | None = None  # 직전 턴이 실제로 답한 분야(보강·분야 읽기 반영)
    if thread_id is not None:
        store = store or ConversationStore()
        store.migrate()
        # 보안 점검 S2(2026-10-24): 스레드 상태는 thread_id 만으로 복원되던 경로 — 소유자가
        # 다른 스레드(또는 비로그인이 로그인 스레드)를 지정하면 거부한다. 'default' 는 레거시·
        # 비로그인 행(다음 저장 때 소유자로 승격).
        _owner_fn = getattr(store, "owner_of", None)  # 테스트 대역 저장소는 소유 조회가 없다
        _th_owner = _owner_fn(thread_id) if _owner_fn is not None else None
        if _th_owner not in (None, "default", owner_id or "default"):
            raise ThreadAccessDenied(thread_id)
        state = store.load(thread_id) or ConversationState(thread_id=thread_id)
        prior_intent = state.last_intent  # process_turn이 갱신하기 전 직전 intent 보존.
        _prior_answer_domain = state.last_answer_domain
        # 직전 질문(정규화) — process_turn 이 이번 질문으로 덮어쓰기 전에 보존(상대 외모 지시 대상
        # 판정용, 2026-10-26). 덮어쓴 뒤 읽으면 이번 질문과 같아 승계가 항상 실패한다.
        _prev_question_norm = state.last_question_norm or ""
        _prev_question_text = state.last_question_text or ""
        # P3(2단계 커밋) — 시점 슬롯의 직전 정상 상태 스냅샷. 답변 생성 후 정합성 검사에
        # 실패하면 이 값으로 되돌려 오염이 다음 턴으로 퍼지지 않게 한다.
        _prior_time = {
            "time_range": prior_intent.time_range if prior_intent is not None else None,
            "active_time_scope": state.active_time_scope,
            "active_time_meta": dict(state.active_time_meta),
        }
        # FE 칩 첨부 동반자를 별칭 인덱스에 병합 — 서버 미등록(게스트·인라인 첨부)이어도
        # 발화 속 첨부 라벨 지칭("남편 사주로")이 need_subject 반복으로 빠지지 않게 한다.
        # 명시 선택(칩)이 텍스트 별칭 해소보다 우선(원칙 7 — 대상 혼동 방지).
        engine = ConversationEngine(
            alias_index=merge_attached_partner(companion_alias_index or {}, partner_ref)
        )
        parsed, state, resolution, _link = engine.process_turn(
            state,
            question,
            today,
            birth_year=birth_year,
            current_month_label=luck_month,
        )
        is_followup_turn = _link.is_follow_up
        _is_challenge_turn = _link.link_kind is LinkKind.CHALLENGE
        # P0 — 턴별 시점 해소 추적(extracted/resolved/excluded/inherited·dialogue_act).
        _logger.debug(
            "turn_trace thread=%s turn=%s trace=%s", thread_id, state.turn_no, parsed.trace
        )
        # 궁합 상대 첨부를 스레드 상태에 미러링(크로스 디바이스 재개 복원용). 매 턴 현재
        # 첨부(없으면 None)로 갱신 — 프론트 첨부/해제가 곧 서버 상태가 된다.
        state.partner = partner_ref
        repeated = state.repeat_count >= 2
        _qf_subject_inherited = bool(resolution.inherited)
        if resolution.unresolved:
            store.save(state)
            return ChatResponse(
                status="need_subject",
                answer=(
                    f"'{', '.join(resolution.unresolved)}'이(가) 어느 분인지 확인이 필요해요. "
                    "등록된 동반자 별칭을 알려주시거나 출생 정보를 입력해 주세요."
                ),
                intents=parsed.intents,
                thread_id=thread_id,
                turn_no=state.turn_no,
            )
    else:
        _prior_time = {}
        parsed = parse_message(
            question,
            today,
            birth_year=birth_year,
            current_month_label=luck_month,
        )
    intent = parsed.intents[0]
    # 상대 명식이 첨부된 턴의 두 사람 구조 질문(2026-12-22) — '합충이 하나도 없는데 어떻게
    # 만났을까요?'·'삼합이 되나요?'처럼 두 사람을 놓는 말이 없어도, 상대가 첨부돼 있으면 두 명식을
    # 맞대어 답할 궁합 질문이다(파서는 첨부 여부를 모른다). 한 사람의 명식 안을 묻는 말('제 사주에
    # 합이 많은데')과 운의 시점을 놓는 말이 있으면 건드리지 않는다. 룰이 확정한 비분석 유형(이의·
    # 용어·정책 거부)·택일·선택지 비교는 그대로 둔다.
    if (
        partner_birth is not None
        and intent.query_type in _PAIR_STRUCTURE_REROUTE_TYPES
        and (
            is_pair_structure_question(question, partner_attached=True)
            or is_pair_feel_why_question(question)
        )
    ):
        intent = intent.model_copy(update={
            "query_type": QueryType.COMPARISON,
            "domain": (
                Domain.RELATIONSHIP if intent.domain is Domain.GENERAL else intent.domain
            ),
        })
    # 사실 제시형 반문("지난달에 쫓겨났는데?", 2026-12-11) — 이 턴은 직전 질문에 다시 답하는 턴이다.
    # 아래 분기(지평·기간 운세·단식 문단·각종 지시문 게이트)는 질문 문자열로 정해지므로, 의도만
    # 이어받고 문자열을 사용자 발화로 두면 '이달 운세' 경로로 샌다(재현 확인). 이후 처리는 직전
    # 질문 문자열로 하고, 사용자가 실제로 한 말은 정정 지시문에 따로 싣는다. 사실 저장·링크 판정은
    # 대화 계층이 이미 실제 발화로 마쳤다.
    _rebuttal_utterance = ""
    if intent.dialogue_act == "fact_rebuttal" and _prev_question_text:
        _rebuttal_utterance = question
        question = _prev_question_text
    elif intent.dialogue_act == "fact_rebuttal":
        # 직전 질문 원문이 없는 스레드(이 필드가 생기기 전에 저장된 상태) — 다시 답할 질문을 실을 수
        # 없으므로 반문 표시를 내리고 종전의 이의 턴 처리(정정 답 계약)로 둔다.
        intent = intent.model_copy(update={"dialogue_act": None})
    # 시점 없이 직장 이탈을 알리고 까닭을 묻는 질문(2026-12-11 데굴님 승인) — 최근 일로 보고 오늘이
    # 속한 달까지의 여섯 달을 창으로 둔다(종전: 시점 없는 사건 설명 → 지난 구간 전체에서 신호가
    # 가장 강한 해를 골라 그 해를 일이 일어난 해로 서술). 아래 임베딩 시점 보강보다 먼저 정한다.
    if _is_undated_job_report(question, intent):
        _recent_tr, _recent_scope = parse_time(
            "최근 6개월", today, current_month_label=luck_month,
        )
        if _recent_tr is not None:
            intent = intent.model_copy(update={
                "time_range": _recent_tr, "time_scope": _recent_scope,
                "dialogue_act": "undated_job_report",
            })
    # 규칙이 domain을 못 정한(general) 질문만 임베딩 분류기로 보강(rules-first 보조 — 절대원칙 1·9).
    # 암장 십성을 물은 원국 질문(문자열 표지, 2026-12-29)은 보강하지 않는다 — '암인이 있어?'가 '암'
    # 때문에 건강 분야로 옮겨져 건강 운세로 답해졌다(dry-run 실측).
    # 글자 물상을 물은 원국 질문('내 사주에 기토탁임 있어?', 2026-12-29)도 같다 — 원국 글자를 묻는
    # 말이라 분야를 옮기지 않는다.
    if not (
        intent.query_type is QueryType.CHART_ANALYSIS
        and (amjang_ask(question) is not None or stem_pair_ask(question) is not None)
    ):
        intent = _augment_domain_by_similarity(intent, question)
    # 규칙이 시점을 못 잡은 경우만 임베딩 시점 분류기로 보강(rules-first, 결정론 날짜 합성).
    intent = _augment_time_by_similarity(intent, question, today, luck_month)
    # '이달' 단일 창이 절기월 끝에 임박(잔여 ≤10일)하면 다음 절기월까지 창을 늘린다(결정론 후처리).
    intent = _extend_current_month_near_boundary(intent, today, luck_month)
    # 규칙이 비교 mode를 못 잡은 완곡·변형 표현만 유사도로 보강(P3d-2, strict gated·rules-first).
    intent = _augment_companion_mode_by_similarity(intent, question)
    # 질문 이해 층(docs/03 B6, 2026-10-28). 게이트 ON + 룰이 Q1/GENERAL 폴백으로 떨어진 턴만 소형
    # 로컬 LLM 을 동기 호출해 색·방향·음식·장소 생활 질문을 각자의 룰 경로(Q10·거주 분석)로 보정한다
    # (데굴님 "우선 켜고", 측정 정밀도 ≈87%·p50 312ms). 그 외 턴은 백그라운드 shadow 로그만
    # (답변·라우팅·지연 영향 0). 룰이 확정한 유형·도메인은 어느 경우에도 덮어쓰지 않는다.
    # 시제·대상 shadow 대조값(2026-10-28): 회고 판정은 순수 함수라 여기서 미리 계산해 넘긴다(뒤의
    # 본 판정과 같은 입력·같은 결과). 대상 상속 여부는 대화 엔진 해소 결과(단일턴이면 None).
    _qf_rule_retro, _qf_time_reason = _question_time_direction_reason(
        question, intent, state, today, luck_month,
    )
    _qf_rule_intent = intent  # 프레임 보정 전 의도 — 분야 읽기의 기준
    intent, _qf_observed = question_frame_service.correct_if_fallback(
        question, intent, thread_id=thread_id, rule_retro=_qf_rule_retro,
        rule_time_reason=_qf_time_reason, rule_subject_inherited=_qf_subject_inherited,
    )
    if not _qf_observed:
        question_frame_service.observe_async(
            question, intent, thread_id=thread_id, rule_retro=_qf_rule_retro,
            rule_time_reason=_qf_time_reason, rule_subject_inherited=_qf_subject_inherited,
        )
    # 분야 분류(2026-12-28 데굴님 결정 — 낱말 표의 한계를 문장 뜻 읽기로 넘는다). 룰도 임베딩도
    # 분야를 못 잡아 '질문 범위가 넓어요' 되묻기가 나가려는 턴에 소형 로컬 LLM 에게 분야 하나를
    # 묻고, 읽히면 그 분야로 답한다("블로그는?"·"웹소설 써 볼까"). 분야 없음·실패면 종전대로다.
    # 어느 경로로 왔든(룰이 유형만 정함·프레임이 생활 항목으로 읽음) 되물으려는 턴이면 대상이다.
    # 직전 턴 요지는 분류기의 재료일 뿐 분야를 규칙으로 이어받지 않는다.
    #
    # 행동 가부 틀은 '그날 해도 되나'를 일운으로 답하는 틀이다 — 프레임이 날짜 없는 질문("콘텐츠
    # 일을 해보는건 어떨것 같아?")을 행동 가부로 읽었으면 그 보정을 버리고 보정 전 의도로 되돌린 뒤
    # 분야를 읽는다(되묻기가 아니어도 읽는다 — "올해 가게를 해볼까").
    _qf_domain_applied = False
    _qf_activity_misfit = activity_frame_misfit(_qf_rule_intent, intent)
    if _qf_activity_misfit:
        intent = _qf_rule_intent
    # 분야·시점이 모두 비어 되묻기 판정(`assess` 의 too_broad)이 나는 턴이 대상이다. 후속 턴은
    # 되묻기만 면제되고 분야 없는 종합운으로 답해 왔다("유튜브를 해도 될까?" 뒤의 "어떤 주제로 하면
    # 좋을까"가 12개월 종합운으로 풀렸다, 2026-12-28 실사용) — 후속 턴에도 분야를 읽는다. 수락어
    # ('응 알려줘')와 설명 요청은 각자의 이어보기 계약이 있어 대상이 아니다.
    _qf_would_bounce = (
        intent.dialogue_act != "explain_request"
        and not is_affirm_continue(question)
        and not AFFIRMATION_RE.fullmatch(question.strip())
        and assess(intent, question, last_intent=prior_intent).status == "too_broad"
    )
    if is_domain_unset(intent) and (_qf_would_bounce or _qf_activity_misfit):
        intent, _qf_domain_applied = question_frame_service.correct_unset_domain(
            question, intent, thread_id=thread_id,
            prev_summary=prev_turn_summary(
                _prior_answer_domain
                or (prior_intent.domain if prior_intent is not None else None),
                _prev_question_text,
            ),
        )
        # 다음 턴('더 자세히' 같은 약한 후속)이 보정된 분야를 잇도록 스레드 맥락도 갱신한다.
        if _qf_domain_applied and state is not None:
            state = state.model_copy(update={"last_intent": intent})
    # 이 턴이 답하는 분야를 스레드에 남긴다 — 다음 턴이 '같은 분야를 이어 물었는지' 가릴 기준이다.
    # `last_intent` 는 룰 파싱 값이라 임베딩 보강으로 잡힌 분야가 비어 있다("어떤 주제로 하면
    # 좋을까"가 직업으로 답해졌는데 저장은 분야 없음이었다). 달·해별 풀이가 나가는 분석 유형만
    # 적는다.
    if state is not None:
        state.last_answer_domain = (
            intent.domain
            if intent.query_type in _TIMELINE_ANSWER_TYPES and intent.domain is not Domain.GENERAL
            else None
        )

    # P2 불변식(2026-07-14) — 배제 기간은 엔진 창이 될 수 없다: 승계·임베딩 시점 보강이
    # 배제 연도를 시점으로 합성하면 시점 미확정으로 되돌린다(명시적 재요청 승격은 대화
    # 엔진이 배제를 이미 해제하므로 여기 도달하는 겹침은 전부 비정상).
    _active_exclusions: list[TimeExclusion] = (
        list(state.time_exclusions) if state is not None
        else [
            TimeExclusion(
                start_year=x.start_year, end_year=x.end_year,
                explicit=x.explicit, reason=x.reason, confidence=x.confidence,
            )
            for x in intent.time_exclusions
        ]
    )
    if _active_exclusions and overlaps_exclusions(
        tr_year_span(intent.time_range), _active_exclusions
    ):
        _logger.warning(
            "배제 기간이 엔진 창에 진입 — 시점 미확정으로 재설정: span=%s thread=%s",
            tr_year_span(intent.time_range), thread_id,
        )
        intent = intent.model_copy(
            update={"time_range": None, "time_scope": TimeScope.TIMELESS}
        )

    # 후속②(2026-07-14) — 결론 요구형 변형 표현 폴백(rules-first): 룰(_CONCLUSION_SEEK_RE)이
    # 못 잡은 완곡 표현("한마디로 돼 안 돼?", "요약 좀")을 유사도로 보강한다. 1차 안전은
    # '후속 턴 + 같은 도메인 + 룰 미확정'이라는 대화 구성 게이트 — 새 질문·도메인 전환은
    # 여기 못 들어온다. conclusion_summary 라벨만 소비(점수·간지·판정 미개입).
    if (
        intent.dialogue_act is None
        and is_followup_turn
        and prior_intent is not None
        and prior_intent.query_type not in (
            QueryType.FEEDBACK_CORRECTION, QueryType.TERMINOLOGY_EDUCATION,
            QueryType.EMOTIONAL_SUPPORT, QueryType.OUT_OF_SCOPE,
        )
        and (intent.domain is prior_intent.domain or intent.domain is Domain.GENERAL)
    ):
        from saju_engines.dialogue_act_similarity import (
            DIALOGUE_ACT_MIN_MARGIN,
            DIALOGUE_ACT_MIN_SCORE,
            get_dialogue_act_classifier,
        )

        _act = get_dialogue_act_classifier().classify(question)
        if (
            _act is not None
            and _act.label == "conclusion_summary"
            and _act.score >= DIALOGUE_ACT_MIN_SCORE
            and _act.margin >= DIALOGUE_ACT_MIN_MARGIN
        ):
            intent = intent.model_copy(update={"dialogue_act": "conclusion_summary"})

    # 직전 풀이 재검토(B) — 이의/반문 + 활성 스레드 분석 맥락이면 canned 폴백 대신 직전 주제를
    # 상속해 정상 분석 경로로 흘리고, recheck 지시문으로 엔진 근거 재검토를 시킨다(subject 확정 시).
    is_recheck = False
    # 게이트는 스레드 맥락(직전 intent) 존재 여부다(2026-09-11: subject_id 게이트라 비로그인·
    # dry_run이 canned '준비 중' 문구로 빠지던 결함 — 직전 intent가 없으면 함수가 그대로 반환).
    if thread_id is not None:
        intent, is_recheck = _recheck_continuation(intent, prior_intent)
        # 재검토로 분석 전환되면 스레드 맥락(last_intent)도 분석으로 갱신한다 — 다음 턴('그래' 등
        # 약한 후속)이 FEEDBACK_CORRECTION을 상속해 다시 canned로 빠지는 연쇄를 끊는다.
        if is_recheck and state is not None:
            state = state.model_copy(update={"last_intent": intent})

    # 직장운 등 재직 전제 사건(이직·승진) + 대상이 비정직원(프로필 고용형태/질문 키워드)이면
    # '취업'도 핵심 대상에 포함한다 — event_keys에 추가하면 graph_scope(context_reducer)에 반영돼
    # 취업 후보가 함께 산출된다. plan보다 먼저 보강해 planner scope에도 반영되게 한다.
    nonregular = employment_form in _NONREGULAR_FORMS or any(
        k in question for k in _UNEMPLOYED_KEYS
    )
    # 실직 사실이 저장된 스레드(2026-12-11) — 앞날을 묻는 직업 질문은 재직 전제 대신 새 직장
    # 진입(취업)을 함께 본다. 그 일의 까닭을 묻는 턴·사건 보고 턴(각자의 지시문이 있다)과, 뒤에
    # 이직·입사를 알린 스레드는 대상이 아니다.
    _job_separated_active = (
        state is not None
        and intent.query_type is not QueryType.EVENT_EXPLANATION
        and intent.dialogue_act not in ("reported_event", "undated_job_report")
        and any(
            f.key == "job_separation" and f.status == "confirmed"
            # 앞선 턴에 알린 사실이거나, 이번 턴이 그 사실로 직전 답을 되받는 반문일 때만 —
            # 실직을 처음 알리며 다른 것을 묻는 턴('회사에서 잘렸는데 왜 그런 걸까')은 제외.
            and (f.source_turn < state.turn_no or intent.dialogue_act == "fact_rebuttal")
            for f in state.user_facts
        )
        and not any(f.key == "job_changed" and f.status == "confirmed" for f in state.user_facts)
        and not intent.job_changed_reported
    )
    if _job_separated_active and intent.domain is Domain.CAREER:
        nonregular = True
        if intent.event_key is None and EventKey.JOB_GAIN not in intent.event_keys:
            intent = intent.model_copy(
                update={"event_keys": [*intent.event_keys, EventKey.JOB_GAIN]}
            )
    career_presupposed = str(intent.event_key) in _PRESUPPOSE_EMPLOYED or any(
        str(k) in _PRESUPPOSE_EMPLOYED for k in intent.event_keys
    )
    if nonregular and career_presupposed and EventKey.JOB_GAIN not in intent.event_keys:
        intent = intent.model_copy(update={"event_keys": [*intent.event_keys, EventKey.JOB_GAIN]})

    # 이직 완료 사실(2026-10-28) — 이번 턴 보고 또는 원장의 확정 사실. 활성이면 의도의 이직·입사
    # 사건 키를 비워 지평(진입 두 칸)·후보 선별이 이직 전망으로 가지 않게 한다. 새 이직을 명시해
    # 물으면('또 이직할까') 사용자가 전망을 원하는 것이므로 유지.
    _job_changed_active = (
        intent.job_changed_reported
        or (
            state is not None
            and any(
                f.key == "job_changed" and f.status == "confirmed" for f in state.user_facts
            )
        )
    ) and not asks_new_job_change(question)
    if _job_changed_active and (
        intent.event_key in _JOB_ENTRY_EVENT_KEYS
        or any(k in _JOB_ENTRY_EVENT_KEYS for k in intent.event_keys)
    ):
        intent = intent.model_copy(update={
            "event_key": (
                None if intent.event_key in _JOB_ENTRY_EVENT_KEYS else intent.event_key
            ),
            "event_keys": [k for k in intent.event_keys if k not in _JOB_ENTRY_EVENT_KEYS],
        })
        if state is not None:
            state = state.model_copy(update={"last_intent": intent})

    # 명식 기둥 주장('시주가 경인인데?') — 엔진 계산값과 대조해 결정론 즉답(2026-09-11).
    # 정책 라우트(FEEDBACK_CORRECTION canned)보다 먼저 본다 — 간지 대조는 이력 맥락이 필요 없다.
    pillar_answer = _pillar_claim_answer(question, birth, today)
    if pillar_answer is not None:
        _save_thread(store, state, owner_id)
        return ChatResponse(
            status="policy",
            answer=pillar_answer,
            intents=parsed.intents,
            thread_id=thread_id,
            turn_no=state.turn_no if state else None,
            repeated=repeated,
        )
    # 가족·타인의 사망 시점 질문 — 정책 응답(엔진/LLM 미호출, 2026-12-07).
    if is_death_timing_question(question):
        _save_thread(store, state, owner_id)
        return ChatResponse(
            status="policy",
            answer=_POLICY_ANSWERS["death_timing"],
            intents=parsed.intents,
            thread_id=thread_id,
            turn_no=state.turn_no if state else None,
            repeated=repeated,
        )
    # 비분석 라우트(T3.8) — 엔진/LLM 미호출.
    plan = build_execution_plan(intent)
    if plan.policy_route is not None:
        _save_thread(store, state, owner_id)
        return ChatResponse(
            status="policy",
            answer=_POLICY_ANSWERS.get(plan.policy_route, _POLICY_ANSWERS["fixed_policy"]),
            intents=parsed.intents,
            thread_id=thread_id,
            turn_no=state.turn_no if state else None,
            repeated=repeated,
        )

    # P1(계산/실행 분리) — 해소 대상 + 칩 동반자를 병합해 effective_subjects/mode/injection을
    # 계산해 plan에 shadow로 싣는다. 실행 분기(per_subject)는 절대 건드리지 않는다 — 라이브
    # 회귀 0. P2가 subject_injection(execution_enabled)을 소비해 대상별 명식 주입을 켠다.
    plan = _attach_subject_plan(
        plan,
        intent,
        subject_id,
        subject_label,
        partner_ref,
        companion_alias_index,
        question=question,
    )
    # 비연애 관계 프레임(2026-10-14 데굴님 지적) — 해소·첨부된 동반자가 1명 이상이고 관계 유형이
    # 가족·친구·직장이면 연애·결혼 블록(배우자성·결혼 자원·인연 시기·결혼 신호 후보)을 싣지 않는다.
    # 동반자 없는 질문은 기존 그대로("부모님이 반대하는데 결혼할 수 있을까"를 가족 프레임으로
    # 오판하지 않는다).
    _frame_companion = next(
        (e for e in plan.effective_subjects if e.role != "self"), None,
    )
    _relation_frame = (
        infer_relation_type(
            question, _frame_companion.relation_to_user, [str(d) for d in intent.domains],
        )[0]
        if _frame_companion is not None else None
    )
    # 관계 맥락 질문에서만 프레임을 켠다 — '어머니 건강운'(건강 도메인)엔 관계 프레임을 붙이지
    # 않는다.
    non_romantic_frame = is_non_romantic_relation(_relation_frame) and _is_relationship_context(
        intent, question,
    )
    _event_filter_context = "non_romantic_relation" if non_romantic_frame else None

    # 능력 탐문('너 집 계약 절차 알아?')·절차 질문('계약 순서가 어떻게 돼?') — 사주 질문이
    # 아니므로 명식·이벤트 엔진·LLM을 호출하지 않고 절차 지식팩으로 즉답한다(2026-07-22
    # 데굴님 승인 CAPABILITY_PROBE/PROCEDURE_QUERY — 아는 범위+한계 고지+상담 유도).
    # policy 라우트와 동일 취급이라 질문권 차감 대상이 아니다.
    capability = build_capability_answer(question)
    if capability is not None:
        _save_thread(store, state, owner_id)
        return ChatResponse(
            status="policy",
            answer=capability,
            intents=parsed.intents,
            thread_id=thread_id,
            turn_no=state.turn_no if state else None,
            repeated=repeated,
        )

    # 지역 오행 사실 질문('창원 성산구의 오행은?') — 사주·시점 무관 단순 조회라 too_broad로
    # 빠지지 않게 엔진 프로파일로 직접 답한다(LLM 미호출, 2026-06-26 데굴님 지적).
    region_fact = _region_element_fact(question)
    if region_fact is not None:
        _save_thread(store, state, owner_id)
        return ChatResponse(
            status="answered",
            answer=region_fact,
            intents=parsed.intents,
            thread_id=thread_id,
            turn_no=state.turn_no if state else None,
            repeated=repeated,
        )

    # 광범위/대상 판정(T3.2) — 추측 실행 금지. 단, 후속 정제 턴('평일도 없어?')은 직전
    # 의도를 상속했으므로 broad 안내로 빠뜨리지 않는다(스레드 단절 방지 — 2026-06-16).
    assessment = assess(intent, question, last_intent=prior_intent)
    if assessment.status in ("too_broad", "need_subject") and not (
        assessment.status == "too_broad"
        and (is_followup_turn or intent.dialogue_act == "explain_request")
    ):
        suggestion_text = " / ".join(s.label for s in assessment.rewrite_suggestions)
        answer = (
            assessment.clarify_question
            if assessment.status == "need_subject"
            else f"질문 범위가 넓어요. 이렇게 좁혀볼까요? — {suggestion_text}"
        )
        _save_thread(store, state, owner_id)
        suggestion = None
        if assessment.status == "too_broad":
            suggestion = {
                "products": ["RPT_FULL", "RPT_FOCUS"],
                "reason": "전체 흐름을 깊게 보려면 총운/집중 풀이 보고서가 적합해요",
                "note": "대화로도 범위를 좁혀 바로 답해드릴 수 있어요",
            }
        return ChatResponse(
            status=assessment.status,
            answer=answer,
            intents=parsed.intents,
            assessment=assessment,
            thread_id=thread_id,
            turn_no=state.turn_no if state else None,
            repeated=repeated,
            product_suggestion=suggestion,
        )

    # P2b/P3b — companion_only('엄마 사주만')·compare_exclude_self('엄마랑 아빠 궁합'):
    # 본문 분석 base를 동반자(primary)로 교체한다(본인 명식 미사용). self_only/pairwise·
    # per_subject 경로는 불변. 필요한 동반자 birth가 없으면 self로 대체하지 않고 '등록 정보 확인'.
    _inj = plan.subject_injection
    _mode = _inj.mode if _inj is not None else "self_only"
    companion_only = _mode == "companion_only"
    compare_mode = _mode == "compare_exclude_self"
    ranking_mode = _mode == "ranking"
    # 다자 비교는 앞 4명까지만(초과는 디렉티브에 명시). 그룹(다인) 이사 택일의 동반자 상한도
    # 이 값을 쓴다(2026-11-17 데굴님: "동반자 제한은 다자 비교 상한에 맞추는게 맞겠어").
    _RANKING_CAP = 4
    # 기준 명식이 동반자로 교체됐으면 그 동반자 id(companion_only·compare·ranking) — 그룹 택일이
    # 같은 사람을 구성원으로 한 번 더 세지 않게 한다.
    _swapped_primary: str | None = None

    def _companion_birth(cid: str) -> BirthInput | None:
        b = (companion_births or {}).get(cid)
        if b is None and cid == "inline:partner":
            return partner_birth
        if b is None and cid.startswith("inline:"):
            b = _inline_subject_birth(intent, cid, birth)
        return b

    if (
        (companion_only or compare_mode or ranking_mode)
        and _inj is not None
        and _inj.companion_subject_ids
    ):
        _primary = _inj.primary_subject_id or _inj.companion_subject_ids[0]
        # compare/ranking은 비교 대상 모두(ranking은 cap까지), companion_only는 primary 1명.
        if ranking_mode:
            _needed = _inj.companion_subject_ids[:_RANKING_CAP]
        elif compare_mode:
            _needed = _inj.companion_subject_ids
        else:
            _needed = [_primary]
        if any(_companion_birth(c) is None for c in _needed):
            _save_thread(store, state, owner_id)
            return ChatResponse(
                status="need_subject",
                answer=(
                    "비교할 대상의 출생 정보를 확인할 수 없어요. 등록된 동반자인지 "
                    "확인하시거나 생년월일시를 알려주시면 그 분들 기준으로 봐드릴게요."
                ),
                intents=parsed.intents,
                thread_id=thread_id,
                turn_no=state.turn_no if state else None,
                repeated=repeated,
            )
        _eff = next((e for e in plan.effective_subjects if e.subject_id == _primary), None)
        _pb_birth = _companion_birth(_primary)
        assert _pb_birth is not None  # 위 _needed 검증에서 보장
        birth = _pb_birth
        _swapped_primary = _primary
        subject_label = (_eff.label if _eff else partner_label) or "동반자"
        # personalization은 등록 동반자일 때만 그 subject_id로(즉석/미등록은 무개인화).
        subject_id = _primary if (companion_births and _primary in companion_births) else None
        partner_birth = None  # 동반자가 primary — 본인 기준 궁합 오버레이·상대 그룹핑 비활성
        # 2단계 프로필 신호(고용 형태·재직·교제 상태·직업 분류)는 라우터가 기준 사주로 읽어 온
        # 값이라 primary 동반자 것으로 다시 읽는다(2026-10-28 감수 — 동반자 답에 사용자 본인
        # 교제 상태가 '기혼으로 입력됨'으로 실렸다). 미등록 동반자면 None×4(규칙11). 위에서 이미
        # planner 범위에 반영된 `nonregular`(비정직원 취업 보강)는 기준 사주 값 그대로다.
        employment_form, occupation_status, relationship_status, occupation_category = (
            profile_event_signals(subject_id)
        )

    # ── 발화 유래 사업 맥락(2026-11-03 데굴님 승인) ───────────────────────────
    # 기준 사주가 본인이고 프로필 직업 상태가 없을 때만, '사업을 하고 있는데/동업' 발화에서
    # business_owner 를 **요청 한정**으로 파생한다(저장 안 함 — 규칙 11, 프로필 값이 있으면
    # 프로필 우선).
    # 효과: 충돌 해결기의 'wealth_change > business_start' 강등 해제 · 사업 계열 LIFE_FIT ·
    # career_context 플래그. 실사례: 자매 동업 질문이 이직·채용 제안 후보로 흘렀다.
    if (
        occupation_status is None
        and not (companion_only or compare_mode or ranking_mode)
        and is_business_in_progress(question)
    ):
        occupation_status = "business_owner"

    # ── P2-3a 요청 스코프 진행 사실 컨텍스트 ────────────────────────────────
    # subject_id 확정 직후 · 후보 축소 전에 만든다. 저장소 조회와 발화 파싱은 요청당
    # 각 1회이며, 뒤의 커리어 지시문 블록이 같은 준비 결과를 재사용한다 — 각자 읽으면
    # 한 답변 안에서 서로 다른 Episode 상태를 말하게 된다.
    _career_turn, _process_context = _build_request_process_context(
        question, thread_id=thread_id, subject_id=subject_id,
        turn=(state.turn_no if state else None),
    )
    #: 후보별 범위 판정 수집처(감사 전용). 선별에는 쓰이지 않는다 — P2-3c 이후.
    _process_scope_audit: dict = {}

    # 만세 계산(캐시) + 스코어링 + 계층 필터.
    chart_birth = birth.model_copy(update={"reference_date": today})
    result = calculate(chart_birth)
    # 차트 타임존으로 당월 라벨 재확정 — 월운 라벨이 그 타임존으로 생성되므로 정합을 맞춘다.
    luck_month = _current_luck_month(
        today,
        result.time_correction.timezone if result.time_correction else "Asia/Seoul",
    )
    # 개인화(저장된 subject 한정): 현실 신호 시그니처 + 활성 코호트 → LEI 정렬축. 미설정·실패 시
    # life_fit·personal_match=0이라 기존 정렬과 동치(무개인화 폴백, 규칙11).
    _sig, _cohort = fetch_personal_inputs(owner_id, subject_id, result)
    # 사용자 확정 용신 — 있으면 용희기구한 5역할을 그 용신으로 재도출해 fav_override로 점수에 반영.
    # 엔진 최초 도출값(result.yongsin_analysis.final = 확정 전 후보)은 비파괴 보존(되돌림 기준).
    _fav_override, _confirmed_yongsin = fetch_confirmed_yongsin_override(owner_id, subject_id)
    # P0-B4(RELATIONSHIP_EVENT_SYSTEM 부록 C-4) — REL shadow 라이브 배선(관측 전용).
    # 순서: 발화 parse→대상 resolve→decide→apply(이번 turn 반영)→갱신 상태로 컨텍스트
    # 생성→shadow 주입. 실패해도 본 응답 비차단(내부 격리). 첨부 상대 role 연결은
    # P5(관계 유형 확정 경로)에서 — 오귀속 방지 위해 현재는 발화·프로필 소스만.
    _rel_ctxs, _rel_shadow_tel = relationship_shadow.build_relationship_shadow_contexts(
        question=question, state=state, turn=(state.turn_no if state is not None else 0),
        profile_relationship_status=relationship_status,
    )
    # 관계 컨텍스트는 thread-local(S5)이며 예외가 나도 이 스레드에 남지 않도록 finally 로 해제.
    if _rel_ctxs:
        _get_scorer().set_risk_shadow_contexts(relationship_contexts=_rel_ctxs)
    try:
        all_scored = _get_scorer().score_legacy_personalized(
            result,
            levels=_SCORE_LEVELS,
            fav_override=_fav_override,
            signature=_sig,
            cohort=_cohort,
            occupation_status=occupation_status,
            relationship_status=relationship_status,
            occupation_category=occupation_category,
            today=today,
        )
        # 요청 로컬 위험 스냅샷(감수 62차 P0③) — 본 요청 1차 대상의 주 채점
        # 직후 즉시 확보(불변 tuple). 싱글턴 scorer.risk_shadow는 이후의 보조
        # 채점·동시 요청으로 덮일 수 있어 EXPOSE 경로에서 읽지 않는다.
        _subject_risk_shadow = _get_scorer().take_risk_shadow()
    finally:
        if _rel_ctxs:
            _get_scorer().set_risk_shadow_contexts()
    # P1-6 §12 — 관계 벡터 shadow: 주 채점 직후 불변 projection 확보(이후 보조
    # 채점 year_scored로 tls가 덮이기 전) → Top-N 이전 Draft 생성 + 전체 aggregate
    # 즉시 누적 + 상세 후보만 bounded 보존. 관측 전용(후보·점수·LLM 델타 0) —
    # 실패해도 본 응답 비차단(sidecar 내부 격리). 최종 audit 결합·emit은 payload
    # (Top-N) 확정 이후 단일 지점에서.
    _rel_vec_subject_scope = "self" if subject_id is None else f"companion:{subject_id}"
    _rel_vec_sidecar = None
    _rel_projections: tuple = ()   # beta 노출(슬라이스 1)에서 재사용 — try 실패 대비 초기화
    try:
        _rel_projections = _get_scorer().take_relationship_shadow()
        if _rel_projections:
            _rel_vec_sidecar = relationship_vector_sidecar.build_relationship_effect_accumulator(
                _rel_projections, result,
                dictionaries_dir=_DICTS,
                thread_scope=thread_id or "no-thread",
                turn=(state.turn_no if state is not None else 0),
                subject_scope=_rel_vec_subject_scope,
                input_signature=question,
            )
    except Exception:  # noqa: BLE001 — 관계 벡터 shadow 실패는 본 응답 비차단
        _logger.exception("relationship_vector_sidecar build 실패 — 본 응답 비차단")
        _rel_vec_sidecar = None
    # P0-B4 — REL 후보 수 계측(텔레메트리 emit은 노출 필터 이후 단일 지점에서). 컨텍스트
    # 해제는 위 finally 로 옮겼다(S5).
    _rel_shadow_tel.risk_candidate_count = sum(
        1 for _c in _subject_risk_shadow
        if str(getattr(_c, "risk_id", "")).startswith("REL_"))

    # E9 Lifestyle — 특정 기간(일/월/연) 총운은 인생 사건이 아니라 생활 슬롯으로
    # 한정한다(2026-06-12 지적). 위계(대운>세운>월>일)에서 상위가 형성한 기운이 하위
    # 기간에서 사건화되며, 점수는 위계 가중 합산. 총운 경로면 거시 이벤트 후보·그래프·
    # 월별 요약을 메인에서 배제해 이직·이사 단정이 새지 않게 한다. 주간은 제외(날 종합).
    period_type = _period_fortune_type(intent, question)
    period_fortune = (
        _build_period_fortune(birth, intent, today, period_type) if period_type else None
    )
    # 복수 명시 일자(C5d) — 첫 날은 period_fortune, 둘째 날 이후는 같은 빌더로 날짜별 조립
    # (관계·슬롯까지 같은 깊이 — 한 날만 깊고 다른 날은 '정보 없음'으로 넘기는 비대칭 차단).
    # 입력 토큰 가드(28k)로 전체 블록은 _MULTI_DAY_FULL_BLOCK_MAX 개까지, 나머지는 일운 주석만.
    extra_period_fortunes: list[PeriodFortune] = []
    if period_type == "daily" and intent.time_range is not None and intent.time_range.dates:
        _multi_dates = intent.time_range.dates[:_MULTI_DAY_FULL_BLOCK_MAX]
        _first_tr = intent.time_range.model_copy(
            update={"start": _multi_dates[0], "end": _multi_dates[0], "dates": []}
        )
        period_fortune = _build_period_fortune(
            birth, intent.model_copy(update={"time_range": _first_tr}), today, "daily"
        )
        for _d in _multi_dates[1:]:
            _d_tr = intent.time_range.model_copy(update={"start": _d, "end": _d, "dates": []})
            _pf = _build_period_fortune(
                birth, intent.model_copy(update={"time_range": _d_tr}), today, "daily"
            )
            if _pf is not None:
                extra_period_fortunes.append(_pf)
    # 운 도화 문구 노출 원장(2026-10-13) — 어떤 턴의 어느 기간에 어떤 십성군 문구가 실렸는지.
    for _pf_log in ([period_fortune] if period_fortune is not None else []) + extra_period_fortunes:
        if _pf_log.dohwa_text_keys:
            _logger.info(
                "dohwa_text_exposed surface=chat_period thread=%s turn=%s period=%s keys=%s",
                thread_id, state.turn_no if state is not None else None,
                _pf_log.period_label, _pf_log.dohwa_text_keys,
            )

    # P5·P6(2026-06-12): 미래지향 질문의 유효 창은 '오늘이 속한 달'에서 시작한다.
    # ① 시점 미지정('이직 제안 들어올까?') → 현재 달 ~ +2년. ② '올해'처럼 연 단위 창이
    # 미래를 포함하면 시작을 현재 달로 클램프 — 이미 지난 1~5월 후보(4월 트리거 등)가
    # 메인에 올라 미래처럼 서술되는 시점 오류를 엔진 차원에서 차단(지난 달은 배경 분리).
    # 과거 회고(event_explanation·과거 키워드)와 명시적 과거 창은 클램프하지 않는다.
    current_month = luck_month  # 절기 기준 당월(양력 today.month의 절기 경계 어긋남 보정)
    # 시간 방향 판정 — 창 전체 과거(구조) > 과거 문구 > 미래 문구, 둘 다 없는 open_when 후속
    # ('월단위로')은 직전 턴 방향(state.last_retro)을 상속해 미래/과거 창을 일관 유지
    # (2026-06-30 시점 정합, 2026-07-21 구조 신호 추가 — _question_time_direction).
    is_retro = _question_time_direction(question, intent, state, today, luck_month)
    if state is not None:
        state = state.model_copy(update={"last_retro": is_retro})
    default_period: tuple[str, str] | None = None
    if period_fortune is None and is_retro:
        # 과거 회고인데 시점 미정(open_when 포함 — '오래 쉬었던 기간 언제였을까') →
        # 과거 10년 창으로 후보 앵커링. 미래 창으로 흘러 '이전 데이터 미제공' 회피가
        # 나오는 것을 차단(2026-06-12 지적). 명시 과거 창은 그대로 둔다.
        tr = intent.time_range
        if tr is None or not tr.start:
            default_period = (str(today.year - 10), current_month)
    elif period_fortune is None:
        tr = intent.time_range
        if tr is None or not tr.start:
            default_period = (current_month, str(today.year + 2))
        else:
            end = tr.end or tr.start
            # 창의 끝/시작을 월 단위로 정규화해 '미래 포함 + 과거 시작' 여부 판정.
            end_month = end[:7] if len(end) >= 7 else f"{end}-12"
            start_month = tr.start[:7] if len(tr.start) >= 7 else f"{tr.start}-01"
            if end_month >= current_month and start_month < current_month:
                default_period = (current_month, end)

    # 구조 질문(CHART_ANALYSIS — 성격·격국·부귀·'귀한 사주?' 등 원국 자체 질문)은 시점/이벤트
    # 데이터가 불필요하다. 월별 이벤트 후보·근거 경로·과거 흐름을 빼고 원국 구조·명식 해석·구조
    # 블록만 남겨 답변이 엉뚱한 월별 사건으로 새지 않게 한다(2026-06-16 사용자 지적).
    is_structural = intent.query_type is QueryType.CHART_ANALYSIS
    # 방향 질문(Q10 REMEDY + direction_question, docs/19 §6 — 2026-09-21 데굴님 승인): 사건 후보·
    # 12개월 요약·유력 달·상담 결론·답변 지평·근거 경로(약 8.4k, 41%)는 연지 축 방향 답과 무관하고
    # 답이 월별 흐름으로 새는 직접 원인이라 구조 질문과 같이 시점·이벤트 재료를 뺀다. 이사·여행
    # 방향은 REMEDY 가 아니라 기존 이사 방위·택일 경로 유지.
    _direction_remedy = bool(intent.direction_question) and intent.query_type is QueryType.REMEDY
    # 음식·끼니 질문의 오행 생활화 승격(2026-10-28)도 같다 — 사건 후보·기간 외 흐름·이동 주체 지시가
    # 끼니 답을 총운으로 끌어간다. 날짜 일운 사실([질문한 날짜의 일운]·[해당 일 일운])은 구조
    # 모드와 무관하게 실리므로 '그날 운 한 줄'은 남는다.
    # 행동 가부 질문(activity_question, 2026-10-28 A안)도 같다 — 그날 일운 사실 + 말미 가부 지시만.
    _food_remedy = (
        bool(intent.food_question or intent.activity_question)
        and intent.query_type is QueryType.REMEDY
    )
    if _direction_remedy or _food_remedy:
        is_structural = True
    # 시점 없는 중립 과거 회고('그때 왜 그랬을까' — 2026-09-06 데굴님): 사용자가 이미 특정
    # 시점을 마음에 둔 후회·평가 질문이라 흐름표를 펼칠 대상이 아니다. 후속 턴이면 대화 상태가
    # 시점·도메인을 승계해(time_shift) 여기로 오지 않고 그 시기 배경(대운·세운) 경로를 탄다.
    # 승계할 맥락이 없을 때만 — 원국 성향 층으로 답하고 시점·사건을 알려 달라고 안내한다.
    retro_fixed_moment = (
        intent.query_type is QueryType.EVENT_EXPLANATION
        and NEUTRAL_PAST_EXPLANATION_RE.search(question) is not None
        and (intent.time_range is None or not intent.time_range.start)
    )
    if retro_fixed_moment:
        is_structural = True
    if is_structural:
        default_period = None  # 시점 창 불요 — '질문 기간 내 후보 없음' 빈 안내까지 차단

    # 목적지가 정해진 이사 질문('이사할집은 서울 중구야')은 '언제 옮기나(타임라인)'가 아니라
    # '이 곳·이 이동이 나에게 맞는가(지역오행·방위·이사 결)'를 보는 평가형이다 — 시점을 묻지
    # 않았으면(언제/몇 월/시기 등 없음) 연·월 흐름 타임라인을 만들지 않는다(2026-06-25 데굴님:
    # 이미 집이 정해진 상태에서 이사 가능시기 나열은 비논리).
    _relo_dest = _is_relocation_intent(intent) and bool(intent.constraints.target_region)
    _asks_move_timing = bool(
        re.search(r"언제|몇\s*월|몇\s*년|어느\s*(해|달|연도|월|시기)|타이밍|이사\s*시기", question)
    )
    relo_decided = _relo_dest and not _asks_move_timing
    # 대운 단위 질문 창(2026-10-30) — '지금/다음 대운'을 대운표로 확정. start/end 는 비워 둬
    # vague_future(연 단위 digest) 경로는 그대로 타고, digest 연도·후보 창·지시문·[기준 시점]
    # 라벨만 그 대운으로 바꾼다(점수·판정 불변).
    _dw_unit = _daewoon_unit_window(question, intent, result, today)
    if _dw_unit is not None and intent.time_range is not None:
        intent = intent.model_copy(update={
            "time_range": intent.time_range.model_copy(update={"label_ko": _dw_unit[2]}),
        })
    # 전 생애/인생 단계 스캔(2026-08-07 데굴님 승인) — C13 단계 어휘(파서 life_stage)
    # 또는 전 생애 키워드(_LIFETIME_RE)로 발동한다. 기존 10년 digest·원거리 12년 창보다
    # 먼저 분기하며, 근거 데이터는 이미 계산된 대운표의 sewoon(전 생애 세운)을 재사용한다.
    _life_stage = intent.time_range.life_stage if intent.time_range is not None else None
    if _life_stage is None and _LIFETIME_RE.search(question):
        _life_stage = "평생"
    # 과거 확인 질문의 지난 구간 스캔(2026-12-07 데굴님 승인) — 시점 없이 지난 일을 맞혀 보라는
    # 질문('내 과거를 맞춰봐'·'언제 결혼했는지 맞춰봐'·'돈을 크게 잃은 해가 있는데 언제일까')은
    # 최근 몇 해가 아니라 성년 뒤 지난 해 전체를 연 단위로 훑는다. 종전 창(최근 5년 세운 + 올해
    # 달)은 40대 사용자의 20~30대 사건을 볼 수 없었고, 올해 뒤 후보까지 실렸다. 전 생애 스캔
    # 경로를 그대로 쓰되 창을 지난 해로 자른다.
    _past_verify = past_verification_kind(question)
    _past_scan = (
        is_retro
        and (intent.time_range is None or not intent.time_range.start)
        and (_past_verify in ("guess", "open") or _has_past_experience_clause(question))
    )
    if _past_scan:
        _life_stage = "평생"
    lifetime_scan = (
        _life_stage is not None
        and period_fortune is None
        and not is_structural
        and not relo_decided
        and intent.query_type is not QueryType.DATE_RECOMMENDATION
    )
    # 기간 없이 '달/날짜' 입도만 명시한 질문(2026-07-03) — vague_future(연 단위 digest)보다
    # 먼저 판정한다. 택일로 분류된 질문(DATE_RECOMMENDATION)은 기존 택일 라우트가 담당.
    timing_gran = _timing_granularity(question)
    gran_no_period = (
        timing_gran is not None
        and not is_retro
        and not is_structural
        and period_fortune is None
        and not relo_decided
        and not lifetime_scan
        and (intent.time_range is None or not intent.time_range.start)
        and intent.query_type is not QueryType.DATE_RECOMMENDATION
    )
    # 막연한 시점(특정 연·월 미지정, 미래) → 올해부터 10년 연(세운) 단위 흐름으로 답하고 연도
    # 지정을 유도한다. 현재 연도 12개월로 좁혀 특정 달을 단정하던 결함 보완(2026-06-18 데굴님).
    # 과거 회고·구조 질문·기간총운, 명시 시점(올해/내년/특정연월/향후 N년=start 있음)은 제외.
    # 입도(달/날짜) 명시 질문도 제외(gran_no_period) — 연 나열은 질문 입도와 어긋난다.
    vague_future = (
        period_fortune is None
        and intent.dialogue_act != "explain_request"  # 설명 요청은 새 기간 서술 재료를 주지 않는다
        and not is_structural
        and not is_retro
        and not relo_decided
        and not gran_no_period
        and not lifetime_scan
        and (intent.time_range is None or not intent.time_range.start)
    )
    # 답변 지평 정책(2026-07-09 데굴님) — 무시점 미래 질문의 서술 범위를 질문 유형별로
    # 제한한다(즉시형 3개월/전망형 6개월+5년/구조 결정형 원국+대운+5년+3개월/분야 기본).
    # None = 명시적 장기 질문(대운·인생 흐름)만 — 그 경우에만 기존 10년 digest 유지.
    horizon = resolve_horizon(question, intent) if vague_future else None
    year_digest_years: list[int] = []
    year_result = result  # 세운 10년 확장본(기본 창 밖 연도 온디맨드 보강)
    year_scored = all_scored
    if horizon is not None:
        if horizon.years_span:
            year_digest_years = list(range(today.year, today.year + horizon.years_span))
            # 횡재 '몇 년도' 지평은 질문 기간의 시작도 연 라벨로 둔다(2026-12-21) — 횡재는 연 단위
            # 사건 후보가 없어, 시작이 달 라벨이면 같은 영역의 연 후보(재물 변화)까지 '질문 단위보다
            # 거칠다'고 걸러지고(`_granularity_ok`) '후보 없음 — 뚜렷한 신호가 없다고 안내'가 붙어
            # 해 고르기 지시와 부딪혔다. 다른 주제의 '몇 년도' 지평은 종전대로 이번 달부터다.
            _hz_windfall_year = (
                horizon.kind == "year_when"
                and EventKey.WINDFALL in {intent.event_key, *intent.event_keys}
            )
            _hz_start = str(today.year) if _hz_windfall_year else current_month
            default_period = (_hz_start, str(today.year + horizon.years_span - 1))
        else:
            default_period = (current_month, month_add(current_month, horizon.months_detail))
    elif vague_future:
        if _dw_unit is not None:
            year_digest_years = list(range(_dw_unit[0], _dw_unit[1] + 1))
            default_period = (str(_dw_unit[0]), str(_dw_unit[1]))
        else:
            year_digest_years = list(range(today.year, today.year + 10))
            default_period = (str(today.year), str(today.year + 9))
    # 연 단위 흐름의 해가 기본 yearly_luck 창(올해±5)을 넘으면 그 해의 세운을 채워 채점한다 — 막연한
    # 미래의 10년 digest 와, 지평이 10년인 횡재 '몇 년도' 질문(2026-12-21)이 같이 쓴다. 지평이 5년
    # 이하면 넘는 해가 없어 아무 일도 하지 않는다(종전 동작).
    if year_digest_years and result.luck_cycles is not None:
        have = {pl.label for pl in result.luck_cycles.yearly_luck}
        missing = [y for y in year_digest_years if str(y) not in have]
        if missing:
            # 기본 yearly_luck 창(올해±5)을 넘는 연도(올해+6~+9)를 채워 10년을 완성.
            extra = luck_years(chart_birth, missing)
            year_result = result.model_copy(deep=True)
            assert year_result.luck_cycles is not None
            year_result.luck_cycles.yearly_luck = (
                list(year_result.luck_cycles.yearly_luck) + extra
            )
            year_scored = _get_scorer().score_legacy_personalized(
                year_result,
                levels={GanjiLevel.YEAR},
                fav_override=_fav_override,
                signature=_sig,
                cohort=_cohort,
                occupation_status=occupation_status,
                relationship_status=relationship_status,
                occupation_category=occupation_category,
                today=today,
            )

    # 전 생애/단계 스캔 — 대상 창(단계 나이→연도)의 연 단위 세운을 조립해 이벤트를
    # 발견한다. 세운 간지·운품질은 대운표 sewoon(이미 계산된 전 생애치) 재사용이라
    # 재계산이 없고, 첫 대운 시작 전 유년 몇 해만 luck_years로 보충한다(절대원칙 9).
    # 이벤트 채점(YEAR 레벨)만 요청 시점 수행 — 소요는 로그로 실측한다(P2 판단 근거).
    _lt_lo_y = _lt_hi_y = 0
    if lifetime_scan and result.luck_cycles is not None and result.luck_cycles.daewoon_table:
        assert _life_stage is not None  # lifetime_scan=True가 보장(타입 좁히기)
        _t0_lt = time.monotonic()
        _dw0 = result.luck_cycles.daewoon_table[0]
        _birth_y = (
            _dw0.approx_start_date.year - _dw0.start_age
            if _dw0.approx_start_date is not None
            else today.year
        )
        _lo_age, _hi_age = LIFE_STAGE_AGE_RANGES[_life_stage]
        _lt_lo_y, _lt_hi_y = _birth_y + _lo_age, _birth_y + _hi_age  # 상한=100세(경계표 최대)
        if _past_scan:
            _lt_lo_y, _lt_hi_y = _past_scan_window(_birth_y, today.year)
        # 조립은 lifetime_scan 엔진 공용(2026-08-13 승격) — 동작 불변(대운표 sewoon 재사용
        # + 첫 대운 이전 유년만 luck_years 보충 + 라벨 정렬 병합).
        _from_dw, _pre_dw_years = lifetime_pillars(result, _lt_lo_y, _lt_hi_y)
        _extra_lt = luck_years(chart_birth, _pre_dw_years) if _pre_dw_years else []
        year_result = merge_yearly_luck(result, [*_from_dw, *_extra_lt])
        assert year_result.luck_cycles is not None
        year_scored = _get_scorer().score_legacy_personalized(
            year_result,
            levels={GanjiLevel.YEAR},
            fav_override=_fav_override,
            signature=_sig,
            cohort=_cohort,
            occupation_status=occupation_status,
            relationship_status=relationship_status,
            occupation_category=occupation_category,
            today=today,
        )
        default_period = (str(_lt_lo_y), str(_lt_hi_y))
        _logger.info(
            "lifetime scan: stage=%s 창=%d~%d(%d년) 조립+채점 %.0fms",
            _life_stage,
            _lt_lo_y,
            _lt_hi_y,
            _lt_hi_y - _lt_lo_y + 1,
            (time.monotonic() - _t0_lt) * 1000,
        )

    if is_structural:
        candidates = []
        bundles = []
    elif period_fortune is not None:
        # 2026-10-16 데굴님 승인(2026-06-12 결정 부분 수정) — 월·연 총운에도 해당 기간 주요 사건
        # 후보 Top-N 을 싣는다(일 총운은 비움). 단정 차단은 지시문이 유지하고, 이동 후보가 실리면
        # [이동 주체 미상] 지시문이 후보 목록 기준으로 자동 부착된다. 실사례(2026-10 권고사직):
        # 후보가 비어 '일·직업 100점'만 남아 LLM 이 '직장 유리'로 읽었다.
        _pf_start = intent.time_range.start if intent.time_range is not None else ""
        candidates = select_period_candidates(all_scored, period_type or "", _pf_start or "")
        candidates = _get_intent_filter().filter(
            candidates, str(intent.domain), _event_filter_context,
        )
        bundles = _graph_bundles(birth, [c.event_key for c in candidates], candidates)
        try:
            from saju_engines.event_scoring import favorability_map

            annotate_period_fortune(
                period_fortune, candidates,
                _following_pillars(birth, period_type or "", _pf_start or ""),
                _fav_override or favorability_map(result),
            )
        except Exception:  # noqa: BLE001 — 보강 실패가 총운 답을 막지 않는다
            _logger.exception("period fortune signals failed")
    elif horizon is not None:
        # 지평 창 내 후보만 — 월 후보는 상세 창(N개월), 연 후보는 연 span 내.
        # 즉시형·분야기본(years_span=0)은 연 후보를 빼서 장기 서술 재료 자체를 차단.
        _m_end = month_add(current_month, horizon.months_detail)
        _y_hi = today.year + horizon.years_span - 1 if horizon.years_span else None

        def _in_horizon(period: str) -> bool:
            if len(period) == 7:
                return current_month <= period < _m_end
            if len(period) == 4 and _y_hi is not None:
                return today.year <= int(period) <= _y_hi
            return False

        # 연 후보는 확장 채점본에서 — 지평이 기본 세운 창(올해±5)을 넘는 10년 지평(횡재 '몇 년도',
        # 2026-12-21)에서는 창 밖 해의 후보가 `all_scored` 에 없다. 확장이 없으면 같은 목록이다.
        _horizon_pool = all_scored if year_scored is all_scored else [
            *(c for c in all_scored if len(c.period) != 4),
            *(c for c in year_scored if len(c.period) == 4),
        ]
        candidates = [c for c in _horizon_pool if _in_horizon(c.period)]
        candidates = _get_intent_filter().filter(
            candidates, str(intent.domain), _event_filter_context,
        )
        scope_h: list[EventKey] = plan.graph_scope or [c.event_key for c in candidates[:5]]
        bundles = _graph_bundles(birth, scope_h, candidates)
    elif lifetime_scan and _lt_hi_y:
        # 전 생애/단계 창 내 연 후보만 — 월 후보는 빼서 연 단위 발견에 집중하게 한다.
        _lo_s, _hi_s = str(_lt_lo_y), str(_lt_hi_y)
        candidates = [
            c for c in year_scored if len(c.period) == 4 and _lo_s <= c.period <= _hi_s
        ]
        candidates = _get_intent_filter().filter(
            candidates, str(intent.domain), _event_filter_context,
        )
        if _past_scan:
            candidates = _past_verify_candidates(candidates, str(intent.domain))
        scope_lt: list[EventKey] = plan.graph_scope or [c.event_key for c in candidates[:5]]
        bundles = _graph_bundles(birth, scope_lt, candidates)
    elif vague_future:
        # 세운(연) 중심 — 월 후보는 빼서 LLM이 10년 연 단위 흐름에 집중하게 한다.
        # 대운 단위 질문이면 그 대운의 연 창(2026-10-30).
        lo, hi = (
            (str(_dw_unit[0]), str(_dw_unit[1])) if _dw_unit is not None
            else (str(today.year), str(today.year + 9))
        )
        candidates = [c for c in year_scored if len(c.period) == 4 and lo <= c.period <= hi]
        candidates = _get_intent_filter().filter(
            candidates, str(intent.domain), _event_filter_context,
        )
        scope_v: list[EventKey] = plan.graph_scope or [c.event_key for c in candidates[:5]]
        bundles = _graph_bundles(birth, scope_v, candidates, window=(int(lo), int(hi)))
    else:
        # 원거리 시점 창(2026-07-23): 질문 창이 기본 세운 창(올해±5)을 벗어나면
        # 해당 연도 세운을 온디맨드로 채워 **실제 채점 근거**를 만든다 — 나이
        # 기반 질문("88세쯤" → 2067~2069)이 빈 후보로 '신호 없음' 서술되던
        # 결함 방지. vague_future 경로와 동일한 결정론 재계산(창 상한 12년).
        _far_span = tr_year_span(intent.time_range)
        if _far_span is not None and result.luck_cycles is not None:
            _have_years = {pl.label for pl in result.luck_cycles.yearly_luck}
            _lo_y, _hi_y = _far_span
            # 개방형 창("80세 이후" 등 end 미상)은 시작 연도 단일점으로
            # 붕괴하지 않고 10년 범위를 훑어 시기 탐색 근거를 만든다.
            if (intent.time_range is not None
                    and intent.time_range.start
                    and not intent.time_range.end):
                _hi_y = max(_hi_y, _lo_y + 9)
            _fill_years = [
                y for y in range(_lo_y, min(_hi_y, _lo_y + _FAR_WINDOW_MAX_YEARS - 1) + 1)
                if str(y) not in _have_years]
            if _fill_years:
                _far_extra = luck_years(chart_birth, _fill_years)
                _far_result = result.model_copy(deep=True)
                assert _far_result.luck_cycles is not None
                _far_result.luck_cycles.yearly_luck = (
                    list(_far_result.luck_cycles.yearly_luck) + _far_extra)
                _far_scored = _get_scorer().score_legacy_personalized(
                    _far_result,
                    levels={GanjiLevel.YEAR},
                    fav_override=_fav_override,
                    signature=_sig,
                    cohort=_cohort,
                    occupation_status=occupation_status,
                    relationship_status=relationship_status,
                    occupation_category=occupation_category,
                    today=today,
                )
                _seen_far = {(c.event_key, c.period) for c in all_scored}
                all_scored = all_scored + [
                    c for c in _far_scored
                    if (c.event_key, c.period) not in _seen_far]
                # 이후 직렬화(간지 lookup 등)도 확장된 세운을 보도록 요청
                # 로컬 사본으로 교체 — LRU 캐시 원본은 불변 유지.
                result = _far_result
        candidates = filter_year_candidates(all_scored)
        # P2 보강: 계층 필터(Top5)가 과거 고점에 점유돼도 유효 창(클램프 반영) 후보는 보존.
        win_start: str | None
        win_end: str | None
        if default_period is not None:
            win_start, win_end = default_period
        elif intent.time_range is not None:
            win_start, win_end = intent.time_range.start, intent.time_range.end
        else:
            win_start = win_end = None
        if win_start or win_end:
            from saju_engines.context_reducer import in_question_range

            # 날짜(YYYY-MM-DD) 단일일 질문이면 월 후보를 '양력 달'이 아니라 '그 날의 절기월'로
            # 잡는다 — 7/4는 소서(7/7) 전이라 甲午월(2026-06)이지 乙未월(2026-07)이 아니다.
            # (2026-06-22 데굴님 지적: 7/4 이사 질문이 계속 乙未월로 풀리던 결함).
            solar_m: str | None = None
            if win_start and win_start == win_end and len(win_start) == 10:
                tz_w = result.time_correction.timezone if result.time_correction else "Asia/Seoul"
                solar_m = _current_luck_month(date.fromisoformat(win_start), tz_w)

            def _in_win(period: str) -> bool:
                if solar_m is not None and len(period) == 7:  # 월 후보 — 절기월만
                    return period == solar_m
                return in_question_range(period, win_start, win_end)

            seen = {(c.event_key, c.period) for c in candidates}
            candidates += [
                c for c in all_scored if (c.event_key, c.period) not in seen and _in_win(c.period)
            ]
            # 단일일 질문 — 다른 절기월의 월 후보를 제거한다(2026-07-22 실로그: 계층 필터
            # Top-N이 미리 뽑은 '현재 진행 중' 乙未월(2026-07) 이사 후보가 7/4(甲午월=
            # 2026-06 소속) 질문 입력에 남아 답이 '7월 운' 중심으로 서술되던 결함 —
            # 위 solar_m 게이트는 '추가'만 거르고 기존 후보는 안 걸렀다). 연 후보는 유지.
            if solar_m is not None:
                candidates = [
                    c for c in candidates if len(c.period) != 7 or c.period == solar_m
                ]
        # 의도 필터(intent_event_filter) — 질문 도메인과 무관한 후보를 억제한다.
        # 빈 결과를 만들지 않으며(fallback 원본 유지), general 도메인은 전부 통과.
        candidates = _get_intent_filter().filter(
            candidates, str(intent.domain), _event_filter_context,
        )
        # Graph Retrieval — plan의 graphScope만(전체 검색 금지).
        scope: list[EventKey] = plan.graph_scope or [c.event_key for c in candidates[:5]]
        bundles = _graph_bundles(
            birth, scope, candidates, window=tr_year_span(intent.time_range),
        )

    # 후속①(2026-07-14) — 배제 기간의 이벤트 후보를 산출 단계에서 제외한다. 서술 차단
    # 지시문만으로는 후보·근거가 LLM 입력에 남아 배제 연도가 재언급될 여지가 있다.
    if _active_exclusions and candidates:
        _n_before = len(candidates)
        candidates = _drop_excluded_candidates(candidates, _active_exclusions)
        if len(candidates) != _n_before:
            _logger.debug(
                "배제 기간 이벤트 후보 %d건 제외(thread=%s)",
                _n_before - len(candidates), thread_id,
            )

    # P4: 월 단위·시기 특정 요청이면 12개월 요약 동반 — '몇 월/언제' 질문엔 월운이 답이라
    # 세운만으로 답을 회피('달 특정 불가')하지 않도록 월별 표를 보장한다(2026-06-12 지적).
    overview = None
    gran_month = intent.time_range is not None and intent.time_range.granularity.value == "month"
    # P1(2026-06-14): 사건형 intent(이사·이직 등)는 '월별'을 명시 안 해도 내부는 월단위로 계산
    # (연 질문도 12개월 후보를 봐야 강한 달을 짚는다). monthly_explicit이면 표 전체, 아니면
    # 연간 요약+핵심 달로 응답하도록 아래에서 형식 지시를 준다.
    event_monthly = intent.event_key is not None and str(intent.event_key) in _EVENT_MONTHLY
    monthly_explicit = any(k in question for k in ("월별", "달별", "매월", "월운", "월단위"))
    wants_monthly = (
        period_fortune is None
        and not vague_future
        and not lifetime_scan
        and not relo_decided
        and (
            monthly_explicit
            or event_monthly
            or gran_no_period  # 기간 미지정 '달/날짜' 입도 질문 — 월별 흐름이 답의 재료
            # 기간을 말하고 달을 물은 질문("내년에 돈 나가는 달 알려줘", 2027-01-01) — 사건 이름이
            # 잡히지 않으면 월별 흐름이 서지 않아 그 해의 달 후보가 풀에 없었다.
            or (timing_gran == "month" and not is_retro and not is_structural)
            or intent.query_type is QueryType.TIMING_SEARCH
            or gran_month
            or any(k in question for k in ("몇 월", "몇월", "언제", "어느 달"))
            or any(k in question for k in ("앞으로", "향후", "다가오는", "1년 내", "1년내"))
        )
    )
    result_for_llm = result  # on-demand 월운 주입 시 교체(간지·해석 lookup 커버용)
    if horizon is not None and result.luck_cycles is not None:
        # 지평 결합 표 — 앞 N개월 월 단위 흐름 + (span 있으면) 5년 연 단위 요약.
        # 월운은 롤링 창이 연 경계를 넘을 수 있어 닿는 연도별로 on-demand 계산.
        horizon_months = _rolling_months(
            int(luck_month[:4]), int(luck_month[5:7]), horizon.months_detail
        )
        monthly_all = _luck_months_covering(chart_birth, horizon_months)
        # 세운은 확장본(`year_result`) 기준 — 10년 지평의 창 밖 해(올해+6 이후)가 표에서 빠지지 않게
        # 한다. 확장이 없으면 `year_result` 는 `result` 그대로다.
        result_win = year_result.model_copy(deep=True)
        assert result_win.luck_cycles is not None
        result_win.luck_cycles.monthly_luck = monthly_all
        scored_win = _get_scorer().score_legacy(
            result_win,
            levels={GanjiLevel.MONTH},
            fav_override=_fav_override,
        )
        labels = list(horizon_months)
        if year_digest_years:
            avail_y = {pl.label for pl in result_win.luck_cycles.yearly_luck}
            labels += [str(y) for y in year_digest_years if str(y) in avail_y]
        year_cands = [c for c in year_scored if len(c.period) == 4]
        overview = build_monthly_overview(result_win, scored_win + year_cands, months=labels)
        if not any(r.score is not None for r in overview):
            overview = None  # 신호 전무한 빈 표는 회피 유발 — 미부착
        # 창 내 월 후보를 메인 후보에도 보존(표와 근거 경로가 같은 달을 가리키게).
        win_set = set(horizon_months)
        seen_h = {(c.event_key, c.period) for c in candidates}
        candidates += [
            c for c in scored_win if c.period in win_set and (c.event_key, c.period) not in seen_h
        ]
        result_for_llm = result_win
    elif lifetime_scan and _lt_hi_y and year_result.luck_cycles is not None:
        # 전 생애/단계 스캔 → 발견된 연 후보 중 선별한 연도만 표로(창 전체 나열은 토큰
        # 예산 초과 — 절대원칙 2). 선별은 점수순+10년 구간 상한(_select_lifetime_years).
        _lt_rows = _select_lifetime_years(candidates, _lt_lo_y, _lt_hi_y)
        if _lt_rows:
            overview = build_monthly_overview(
                year_result, year_scored, months=[str(y) for y in _lt_rows]
            )
            result_for_llm = year_result
    elif vague_future and year_result.luck_cycles is not None:
        # 막연한 시점 → 올해부터 10년 세운 흐름 digest(연별 운 품질·우세 사건). 월별 표 미생성.
        avail = {pl.label for pl in year_result.luck_cycles.yearly_luck}
        labels = [str(y) for y in year_digest_years if str(y) in avail]
        if labels:
            overview = build_monthly_overview(year_result, year_scored, months=labels)
            result_for_llm = year_result
    elif wants_monthly and result.luck_cycles is not None:
        start_label = intent.time_range.start if intent.time_range else None
        window_months: list[str] | None = None
        target_year: int | None = None
        end_label = intent.time_range.end if intent.time_range else None
        if is_retro and not start_label:
            # 과거 회고 + 시점 미정('오래 쉬었던 기간 언제') — 과거 10년 연도별 흐름 표.
            # 공백·정체는 신호 '부재'라 상위 후보로 안 나오므로, 연도별 점수 흐름으로
            # 저점(신호 없던 해)이 드러나게 한다(2026-06-12 지적).
            have = {pl.label for pl in result.luck_cycles.yearly_luck}
            years = [
                str(y)
                for y in range(today.year - 10, today.year + 1)
                if str(y) in have  # 세운 데이터 있는 연도만(거짓 '정보 없음' 행 방지)
            ]
            overview = build_monthly_overview(result, all_scored, months=years)
        elif start_label and len(start_label) == 10:
            # 상대 기준 앵커(YYYY-MM-DD = '앞으로/향후 1년' 등) — 그 달부터 12개월 롤링.
            window_months = _rolling_months(int(start_label[:4]), int(start_label[5:7]))
        elif (
            start_label
            and end_label
            and len(start_label) == 7
            and len(end_label) == 7
            and start_label != end_label
        ):
            # 다중 월 창('지난 1년'=직전 12개월 등, 2026-06-12) — 질문 창 그대로 월별 표.
            window_months = _months_between(start_label, end_label)
        elif start_label and len(start_label) == 7 and (not end_label or end_label == start_label):
            # 단일 절기월 명시('9월', '2026년 9월') — 그 달 하나만(답변 시간 지평 정책). 이전엔
            # 연도 분기로 흘러 12개월 요약·유력 달 종합이 질문 밖 달(5월·12월)을 골자로 올렸다
            # (2026-09-17 실로그: '9월 소식이 추석 전/후?'에 12월 손실 서술이 섞임).
            window_months = [start_label]
        elif start_label and len(start_label) >= 4:
            # 명시 연('2025') — 해당 달력 연도.
            target_year = int(start_label[:4])
        elif gran_no_period or any(
            k in question for k in ("앞으로", "향후", "다가오는", "1년 내", "1년내")
        ):
            # 시점 미지정 상대-미래(+기간 없는 '달/날짜' 입도 질문) — 오늘(기준 시점)의
            # 달부터 12개월 롤링(2026-06-12 지적: 달력상 1~12월이 아니라 오늘 기준 롤링
            # 창이어야 한다). 절기 기준 당월에서 시작. '달은 언제' 질문이 올해 달력 연도로
            # 좁혀지던 회귀 방지(2026-06-18 결정과 동일 취지).
            window_months = _rolling_months(int(luck_month[:4]), int(luck_month[5:7]))
        elif any(k in question for k in ("최근", "지난", "작년", "올해까지")):
            target_year = today.year - 1
        else:
            target_year = today.year

        if overview is not None:
            pass  # 과거 회고 연도별 흐름 표 이미 생성(위 is_retro 분기)
        elif window_months is not None:
            # 롤링 창은 달력 연도 경계를 넘으므로(예: 2026-06~2027-05) 닿는 연도별
            # 월운을 on-demand로 합쳐 스코어한다. 월운은 기본 미래 12개월만 계산됨.
            monthly_all = _luck_months_covering(chart_birth, window_months)
            result_win = result.model_copy(deep=True)
            assert result_win.luck_cycles is not None
            result_win.luck_cycles.monthly_luck = monthly_all
            scored_win = _get_scorer().score_legacy(
                result_win,
                levels={GanjiLevel.MONTH},
                fav_override=_fav_override,
            )
            overview = build_monthly_overview(result_win, scored_win, months=window_months)
            # 창 내 월 후보(기본 월운 범위 밖 과거 달 포함)를 메인 후보에도 보존 —
            # '재취업한 달은 언제' 류에서 표와 근거 경로가 같은 달을 가리키게(2026-06-12).
            win_set = set(window_months)
            seen_c = {(c.event_key, c.period) for c in candidates}
            candidates += [
                c
                for c in scored_win
                if c.period in win_set and (c.event_key, c.period) not in seen_c
            ]
            # 간지 lookup·incoming_note(천간 용기신 역할)가 창 월을 커버하게 —
            # 누락 시 '癸(水 구신)' 같은 불리 정보가 월 후보에서 사라진다(2026-06-12).
            result_for_llm = result_win
        else:
            # 과거/범위 밖 연도면 그 해 월운을 on-demand로 계산·스코어해서
            # 빈 표('정보 없음' 회피)를 막는다(2026-06-12 지적).
            assert target_year is not None
            # 대상 연도의 12개월이 '전부' monthly_luck에 있어야 result를 그대로 쓴다 — 기존엔
            # 그 해 한 달(예: 2027-01)만 있어도 커버로 오판해 나머지 달이 빈 간지→'입춘 전'
            # 오라벨로 새던 결함(2026-07-01 데굴님 지적). 부분 커버면 그 해 월운을 온디맨드 계산.
            have_months = {p.label for p in result.luck_cycles.monthly_luck}
            if all(f"{target_year}-{m:02d}" in have_months for m in range(1, 13)):
                overview = build_monthly_overview(result, all_scored, year=target_year)
            else:
                # 그 해 세운의 월운(입춘~ 절기월, 예: 2027-02~2028-01)을 온디맨드 계산하되,
                # 기존 창에 있던 그 해 달력월(예: 2027-01 = 전년 세운 끝자락)도 보존해 1~12월을
                # 빠짐없이 채운다(2026-07-01 데굴님 지적: 2027-01만 있고 02~12가 '입춘 전'으로 샘).
                by_label = {p.label: p for p in luck_months(chart_birth, target_year)}
                for p in result.luck_cycles.monthly_luck:
                    if p.label.startswith(f"{target_year}-"):
                        by_label.setdefault(p.label, p)
                year_months = [by_label[k] for k in sorted(by_label)]
                result_year = result.model_copy(deep=True)
                assert result_year.luck_cycles is not None
                result_year.luck_cycles.monthly_luck = year_months
                scored_year = _get_scorer().score_legacy(
                    result_year,
                    levels={GanjiLevel.MONTH},
                    fav_override=_fav_override,
                )
                overview = build_monthly_overview(result_year, scored_year, year=target_year)
                # 그 해의 달 후보를 메인 후보에도 보존한다(2027-01-01 실답 교정). 종전에는 달별
                # 점수를 표에만 쓰고 후보 목록에는 넣지 않아, 다음 해를 물으면 올해 월운에 걸친
                # 한 달(예: '27년' 질문의 2027-01)만 달 후보로 남았다 — 그 달이 기간 내 7/12위
                # 인데도 답이 그 달 중심으로 쓰였고, [같은 기간 다른 영역 신호]도 그 달만 실었다.
                candidates += _target_year_month_candidates(
                    scored_year,
                    target_year,
                    candidates,
                    start=intent.time_range.start if intent.time_range else None,
                    end=intent.time_range.end if intent.time_range else None,
                    exclusions=_active_exclusions,
                )
                result_for_llm = result_year
        # 신호가 하나도 없는 빈 표는 넣지 않는다(빈 표가 회피를 유발).
        if overview is not None and not any(r.score is not None for r in overview):
            overview = None

    # P3: 택일 질문이면 E10 랭킹 표 동반(표가 있으면 회피성 답변 금지 지시).
    date_block = None
    if intent.query_type is QueryType.DATE_RECOMMENDATION:
        from saju_engines.event_scoring import favorability_map

        fav = favorability_map(result)
        yongsin = next((el for el, role in fav.items() if role == "용신"), None)
        try:
            # 이사 택일 + 동반자(첨부 칩·질문에서 지칭한 등록 동반자) → 구성원별 풀이 표
            # (2026-11-17). 그 외엔 단일 택일. 동반자 상한은 다자 비교 상한(_RANKING_CAP)과 같다.
            _group: list[tuple[str, BirthInput]] = []
            _group_truncated = False
            if _is_relocation_intent(intent):
                _group, _group_truncated = _relocation_group_members(
                    base=(subject_label or "본인", birth),
                    partner=(
                        (partner_label or "상대", partner_birth)
                        if partner_birth is not None else None
                    ),
                    companions=[
                        (
                            next(
                                (e.label for e in plan.effective_subjects
                                 if e.subject_id == _cid),
                                None,
                            ) or "동반자",
                            _companion_birth(_cid),
                        )
                        for _cid in (_inj.companion_subject_ids if _inj is not None else [])
                        if _cid != _swapped_primary
                    ],
                    cap=_RANKING_CAP - (1 if _swapped_primary else 0),
                )
            if len(_group) >= 2:
                date_block = _relocation_group_block(
                    _group, intent, today, members_truncated=_group_truncated,
                ) or _date_selection_block(birth, intent, today, yongsin, question)
            else:
                date_block = _date_selection_block(birth, intent, today, yongsin, question)
        except Exception:  # 택일 실패는 일반 풀이로 폴백(차단 금지)
            date_block = None

    # Context Reduction + 직렬화 + 가드.
    # 후속 턴(2턴째 이상)이면 인사·재인용 절제 지시(항목 19).
    is_followup = state is not None and state.turn_no >= 2
    # 턴 간 모순 방지(2026-06-12) — 이전 턴에서 제시한 엔진 결과를 한글화해 동반.
    prior_claims: list[str] = []
    if is_followup and state is not None:
        for ref in state.last_results[:5]:
            label = ref.label
            if ref.kind == "event" and "@" in label:
                key, _, period = label.partition("@")
                try:
                    label = f"{event_ko(EventKey(key))} @ {period}"
                except ValueError:
                    pass
            prior_claims.append(f"{label}" + (f" — {ref.detail}" if ref.detail else ""))
    # 시스템 발언 원장 검색(2026-10-01) — 이의 턴이거나 발화가 앞서 추천·비권장한 대상어를 언급하면
    # 겹치는 이전 발언 원문을 주입한다("네가 추천했잖아"에 자기 발언을 확인할 유일한 근거).
    # 동시에 답변 후 shadow 감사가 읽을 맥락(이의 여부·매치 원문·배제 조건)을 상태에 적어 둔다.
    _prior_statements: list[str] = []
    if state is not None and state.assistant_commitments:
        _wants_statements = _is_challenge_turn or is_recheck or (
            is_followup and mentions_commitment(state.assistant_commitments, question)
        )
        _matched = (
            match_commitments(state.assistant_commitments, question) if _wants_statements else []
        )
        _prior_statements = prior_statement_lines(_matched)
    if state is not None:
        state.last_challenge_context = {
            "challenge": bool(_is_challenge_turn or is_recheck),
            "matched": [ln for ln in _prior_statements],
            "excluded": [
                f.quote for f in state.user_facts
                if f.key == "excluded_option" and f.status == "confirmed"
            ],
        }
    # 상대 외모 지시 대상(2026-10-26) — 직전 턴이 '만날 사람·배우자' 질문이고 이번이 외모 질문이면
    # 본인 인상 블록 대신 배우자상 지시(기혼 프로필은 기혼 서술)로 바꾼다.
    _spouse_image_directive: str | None = None
    if _partner_appearance_question(question, _prev_question_norm):
        _spouse_image_directive = (
            SPOUSE_MARRIED_DIRECTIVE if relationship_status == "married" else SPOUSE_IMAGE_DIRECTIVE
        )
        _logger.info(
            "partner_appearance_referent thread=%s turn=%s married=%s",
            thread_id, state.turn_no if state is not None else None,
            relationship_status == "married",
        )
    # 구조 해석 블록 — 단일 대상일 때만(궁합 비교는 대상 혼동 방지로 생략).
    structural = (
        _structural_context(
            result, intent, today, question,
            thread_id=thread_id, turn_no=state.turn_no if state is not None else None,
            relation_frame=_relation_frame if non_romantic_frame else None,
            frame_companion_label=(_frame_companion.label if _frame_companion else None),
            spouse_image_directive=_spouse_image_directive,
        )
        if not plan.per_subject else None
    )
    # 이사 평가 질문('이사하면 어때?' — 택일 아님)은 date_block이 없으므로, 십성 이사 이유분류를
    # 구조 블록에 실어 '무슨 십성이라 이런 이사' 서술을 가능케 한다(2026-06-18 결함 보완).
    if structural is not None and _is_relocation_intent(intent):
        structural = structural + _relocation_reason_context(birth, intent, today)
        # 목적지 지역이 명시되면 지역 오행 × 용신 궁합도 함께 surface(2026-06-18 보완).
        structural = structural + _relocation_region_context(birth, intent, today)
        # 목적지 미지정/시도·수도권 범위면 시군구 후보를 매칭·랭킹해 추천(P4-A 배선, 2026-06-26).
        structural = structural + _region_recommendation_context(birth, intent, today, question)
    # 답의 틀(2026-12-01 전화 상담 대조) — 고르기·해낼 수 있나 질문(일·공부 도메인)은 '언제'가
    # 아니라 원국이 답의 축이다. 회고·설명 요청 턴은 대상이 아니다.
    _answer_frame = (
        frame_kind(
            choice=intent.choice_question, capability=intent.capability_question,
            domain=intent.domain.value,
        )
        if period_v2_config.COUNSEL_FRAME_ENABLED
        and not is_retro and intent.dialogue_act != "explain_request"
        else None
    )
    # 직업 분야·직종·적성 질문(2026-09-10) — 원국 십성 기능 표 근거 + 현재 운 천간 십성(제안 통로).
    # 고르기·해낼 수 있나 질문도 같은 적성 근거를 싣는다(답의 근거가 원국 십성 기능이라서).
    # AI 활용·AI로 해 보려는 일 질문(2026-12-28 직업 변동·AI 활용 강의 원고 대조) — 문자열 표지로
    # 판정한다. 맞는 방식은 원국(십성 기능 표 + 월간·시간 글자 관점), 때는 운이 답의 축이다.
    _ai_asked = (
        period_v2_config.STEM_PHASE_LAYER_ENABLED and not plan.per_subject
        and intent.dialogue_act != "explain_request" and intent.domain is Domain.CAREER
        and is_ai_tool_question(question)
    )
    # 직업 변동 고민(일·직업이 바뀌는 시기·횟수, 새 일을 해 보고 싶은 마음, 지금 일을 언제까지).
    _phase_asked = (
        period_v2_config.STEM_PHASE_LAYER_ENABLED and not plan.per_subject
        and intent.domain is Domain.CAREER and intent.dialogue_act != "explain_request"
        and is_career_phase_question(question)
    )
    # 스스로 벌여 보려는 일(유튜브·블로그·온라인 판매)을 물은 질문(2026-12-28 실답 대조) — AI 를
    # 붙여 물은 꼴은 위 표지가 맡는다. 맞는지는 원국 십성 기능 표, 때는 운이 답의 축이다.
    _venture_asked = (
        not _ai_asked and not plan.per_subject and intent.domain is Domain.CAREER
        and intent.dialogue_act != "explain_request" and is_venture_question(question)
    )
    # 무엇을 고를지 묻는 질문("어떤 주제로 하면 좋을까", 2026-12-28 실사용 대조) — 둘 가운데
    # 고르기와 같은 일·공부 도메인에서, 다른 답의 틀이 없을 때만 선다. 답의 축은 원국이고 후보를
    # 이름으로 내놓게 한다(달별 흐름은 풀지 않는다).
    _pick_asked = (
        period_v2_config.COUNSEL_FRAME_ENABLED
        and not is_retro and intent.dialogue_act is None and not plan.per_subject
        and _answer_frame is None and not intent.career_field and not _ai_asked
        and intent.domain.value in FRAME_DOMAINS
        # 이어 묻는 턴은 분야만 이어받고 유형은 종합운으로 남는다(실측) — 그 유형도 받는다.
        and intent.query_type in _TIMELINE_ANSWER_TYPES
        and is_pick_question(question)
    )
    # 시기 되풀이 금지(2026-12-28 실사용 대조) — 같은 분야를 이어 물은 턴이 시기를 묻지 않았는데
    # 달·해별 풀이가 다시 나오던 결함. 조건은 `_asks_continuation`. 자기 답의 틀이 있는 턴(고르기·
    # 해낼 수 있나·직업 분야·AI·직업 변동 고민·해 보려는 일)에는 겹쳐 싣지 않는다 — 그 틀의 시기
    # 내용(대운 구간·글자가 드는 때·시작하기 좋은 때)이 한 문장으로 눌린다(배선 점검: 같은 대화의
    # "AI 관련 직무는 어때?"·"직업이 몇 번 바뀌는 사주인가요?"에 겹쳐 붙었다).
    _own_frame = bool(
        _pick_asked or _answer_frame is not None or intent.career_field
        or _ai_asked or _phase_asked or _venture_asked
    )
    _continue_asked = not _own_frame and _asks_continuation(
        intent, prior_intent, _prior_answer_domain, question,
        is_retro=is_retro, is_recheck=is_recheck,
    )
    # 분류기가 직업 분야로 읽은 턴(낱말 표 밖의 일·이어 묻기)과 직업 이야기를 이어 묻는 턴도 같은
    # 근거를 싣는다 — 그 일이 맞는지·그 안에서 무엇을 고를지의 근거가 원국 십성 기능이라서.
    _career_read = (
        (_qf_domain_applied or _continue_asked)
        and intent.domain is Domain.CAREER and not plan.per_subject
    )
    if structural is not None and (
        intent.career_field or _answer_frame is not None or _ai_asked or _venture_asked
        or _pick_asked or _career_read
    ):
        structural = structural + _career_field_context(birth, result, today)
    # 월간·시간 글자 관점 — 일간 양옆 두 자리의 木·水 천간(甲·乙·壬·癸)과 그 글자가 대운 천간으로
    # 드는 때. 직업 분야 질문에는 두 자리 모두에 있을 때만, AI 를 직접 물은 질문에는 한 자리·없음
    # 까지 싣는다(데굴님 결정 2). 관점 서술이며 십성 기능 표와 합산하지 않는다.
    _glyph_lines: list[str] = []
    if (
        structural is not None and result is not None
        and period_v2_config.STEM_PHASE_LAYER_ENABLED and (intent.career_field or _ai_asked)
    ):
        _glyph_lines = tool_glyph_lines(result, today, asked=_ai_asked)
        structural = structural + _glyph_lines
    # 대운 천간 오행 구간 — 木火 / 土 / 金水 세 묶음의 구간과 경계(큰 경계·작은 경계). 직업 영역의
    # 변동 고민 질문과 대운 단위·나이대·평생 창에 싣는다(과거 확인 질문 포함 — 지난 경계가
    # 재료다). 블록은 서술이고 점수 차등은 엔진 플래그가 따로 정한다.
    _phase_lines: list[str] = []
    if (
        structural is not None and result is not None
        and period_v2_config.STEM_PHASE_LAYER_ENABLED and intent.domain is Domain.CAREER
        and not plan.per_subject
    ):
        _phase_years = _execution_years(intent.time_range) or [today.year, today.year + 1]
        # 그 밖의 직업 질문(올해 이직운 등)은 사건이 드러나 있고 질문 기간이 경계의 교운 가중 범위
        # (앞뒤 약 3년)에 닿을 때만 싣는다 — 적성·분야 질문(답의 축이 원국), 날짜·시간 단위 질문,
        # 남의 일을 물은 질문(관계 종류가 잡힌 질문)에는 싣지 않는다.
        _phase_window_hit = (
            not intent.career_field and intent.event_key is not None
            and intent.relation_type is None
            and intent.time_scope in (TimeScope.TIMELESS, TimeScope.MID_TERM, TimeScope.LONG_TERM)
            and bool(touching_boundaries(result, _phase_years[0], _phase_years[-1]))
        )
        if (
            _phase_asked or lifetime_scan or _phase_window_hit
            or intent.time_scope in (TimeScope.DAEWOON_UNIT, TimeScope.LIFE_STAGE)
        ):
            _phase_lines = stem_phase_lines(result, today, _phase_years[0], _phase_years[-1])
            structural = structural + _phase_lines
    if _ai_asked or _phase_asked or _glyph_lines or _phase_lines:
        _logger.info(
            "stem_phase ai_asked=%s phase_asked=%s glyph_lines=%d phase_lines=%d thread=%s",
            _ai_asked, _phase_asked, len(_glyph_lines), len(_phase_lines), thread_id,
        )
    # 토픽 질문(직업·재물·건강·시험·연애)은 해당 Topic Builder 모듈을 실행해 확정 신호·정책 톤
    # 주입(옵션1 채팅 배선, 2026-06-26). relocation은 위 지역/이사 경로가 담당.
    # 방향 질문은 도메인 토픽 신호(M11 건강 등)도 뺀다 — 방향 답과 무관한 보조 재료(docs/19 §6).
    if (
        structural is not None and not _is_relocation_intent(intent)
        and not _direction_remedy and not _food_remedy
    ):
        # 미래지향 질문(비회고)은 토픽 참고 신호도 현재 달부터 — 지난 달 노출 차단(시점 정합).
        _floor = current_month if (not is_retro and current_month) else None
        structural = structural + _topic_module_context(birth, intent, today, _floor, question)
    # 주간(일 범위) 질문은 7일 일별 일운을 surface — 월운으로 뭉뚱그려지던 결함 보완(2026-06-18).
    if structural is not None and _is_day_range(intent):
        structural = structural + _weekly_overview_lines(birth, intent, today)
    # 질문 기간 운 도화(2026-10-13) — 연애·매력 질문에 그 기간 운 도화. 기간 총운에 이미 실린
    # 기간은 건너뛴다(중복 삽입 금지).
    if structural is not None:
        _covered = {
            _pf.period_label.split(" ")[0]
            for _pf in ([period_fortune] if period_fortune is not None else [])
            + extra_period_fortunes
            if _pf.dohwa_text_keys
        }
        structural = structural + _luck_dohwa_context(
            birth, result, intent, question, _covered,
            thread_id=thread_id, turn_no=state.turn_no if state is not None else None,
        )
    # 경계 당일 명식 변형 완전 분기(2026-10-06): 표시 변형 외 변형마다 사건 점수를 따로 돌려 변형별
    # 시기 후보 블록을 싣는다. 시간이 있거나 변형이 하나면 빈 목록(바이트 불변).
    if structural is not None and result.hour_unknown is not None \
            and len(result.hour_unknown.pillar_variants) > 1:
        structural = structural + variant_branching.variant_candidate_blocks(
            result, chart_birth, scorer=_get_scorer(), base_candidates=candidates,
            fav_override=_fav_override, occupation_status=occupation_status,
            relationship_status=relationship_status, today=today,
        )
    # 막연한 시점 → 10년 연 단위 흐름의 대운 배경·교운기를 구조 블록에 실어 LLM이 반영하게 한다.
    if structural is not None and vague_future and year_digest_years:
        span = _daewoon_span_context(year_result, year_digest_years[0], year_digest_years[-1])
        if span:
            structural = structural + [span]
            # 대운 받을 준비(2026-10-29 대운 강의) — 재성 대운 × 원국 식상 유무.
            structural = structural + daewoon_readiness_lines(
                year_result, year_digest_years[0], year_digest_years[-1],
            )
            # 재물이 자리 잡는 대운(2026-12-01) — 대운 지지가 정재를 길러 내는 글자일 때.
            structural = structural + wealth_growth_daewoon_lines(
                year_result, year_digest_years[0], year_digest_years[-1],
            )
            # 대운과 나이대(2026-12-02) — 공부·일자리·아이 기르기 나이와 인성·관성·식상 대운이
            # 겹치는 자리.
            structural = structural + daewoon_life_stage_lines(
                year_result, year_digest_years[0], year_digest_years[-1],
            )
            # 대운 활동 방향(2026-12-17) — 창을 지나는 대운의 12운성(밖·안)과 운의 결, 그 위의
            # 세운(대운 단위·십 년 흐름 창이라 세운 줄 상한을 그 창 길이에 맞춘다).
            structural = structural + daewoon_motion_lines(
                year_result, year_digest_years[0], year_digest_years[-1],
                max_years=MOTION_BLOCK_DIGEST_YEARS,
            )
            # 교운 방향 조언(2026-10-29 길흉 강의) — 교운기(엔진 가중 앞뒤 1~2년)에 걸릴 때만.
            structural = structural + daewoon_turn_lines(
                year_result, year_digest_years[0], year_digest_years[-1],
            )
            # 전환이 드러나기 쉬운 해(2026-12-11 대운 변화 강의) — 교운 앞뒤 약 3년의 연 단위
            # 전환성 사건 신호 가운데 가장 강한 해(평생·단계 창은 길이 상한으로 빠진다).
            structural = structural + shift_year_lines(
                year_result, year_digest_years[0], year_digest_years[-1],
                _year_signals(year_result, year_scored),
            )
    # 전 생애/단계 스캔 → 창 전체를 지나는 대운 배경·교운기를 구조 블록에 싣는다.
    if structural is not None and lifetime_scan and _lt_hi_y:
        span_lt = _daewoon_span_context(year_result, _lt_lo_y, _lt_hi_y)
        if span_lt:
            structural = structural + [span_lt]
            structural = structural + daewoon_readiness_lines(year_result, _lt_lo_y, _lt_hi_y)
            structural = structural + wealth_growth_daewoon_lines(year_result, _lt_lo_y, _lt_hi_y)
            structural = structural + daewoon_life_stage_lines(year_result, _lt_lo_y, _lt_hi_y)
            # 대운 활동 방향(2026-12-17) — 긴 창이라 대운 줄만 실린다.
            structural = structural + daewoon_motion_lines(year_result, _lt_lo_y, _lt_hi_y)
            structural = structural + daewoon_turn_lines(year_result, _lt_lo_y, _lt_hi_y)
    # P2a — pairwise(본인+동반자 1명)이고 동반자 birth가 확보되면 대상별 명식 블록을 가산 주입.
    # per_subject/chat_compare는 건드리지 않는다(본인 base 유지). birth 없으면 블록 생략(본인
    # 명식으로 대체하지 않음 — 기존 pairwise 경로 그대로). companion_only 등은 P2b 이후.
    # 즉석 대상 안내(2026-09-11) — 본문 출생정보로 계산한 대상이 있으면 보정 기준을 알린다.
    # 구조 블록이 없는 궁합(per_subject) 경로에도 실리도록 구조 블록 조립이 끝난 뒤에 붙인다.
    _inline_note = _inline_birth_note(intent, birth)
    if _inline_note:
        structural = (structural or []) + _inline_note
    subject_blocks: list[SubjectBlock] = []
    relationship_context: RelationshipContext | None = None
    # 이름으로 지목한 등록 동반자와의 쌍(본인+동반자 블록) — 두 사람 구조 질문이면 이 명식으로
    # 교차 작용표를 싣는다(2026-12-22). (동반자 만세력 결과, 호칭)
    _pair_cross_partner: tuple[ManseV2Result, str] | None = None
    ranking_truncated = False
    multi_with_self_mode = False
    _inj = plan.subject_injection
    if _inj is not None and _inj.mode == "pairwise" and len(_inj.companion_subject_ids) == 1:
        _cid = _inj.companion_subject_ids[0]
        _comp_birth = _companion_birth(_cid)
        if _comp_birth is not None:
            _comp_result = calculate(_comp_birth.model_copy(update={"reference_date": today}))
            _eff = next((e for e in plan.effective_subjects if e.subject_id == _cid), None)
            _pair_cross_partner = (_comp_result, (_eff.label if _eff else partner_label) or "상대")
            # P3a — 관계유형 추론(질문 키워드 > relation_to_user > 도메인 > unknown).
            _rtype, _rbasis = infer_relation_type(
                question,
                _eff.relation_to_user if _eff else None,
                [str(d) for d in intent.domains],
            )
            # P3d-3 — unknown이면 유사도로 관점 힌트만 보강(실행 경로 불변, rules-first).
            _rtype, _rbasis = augment_relation_type(_rtype, _rbasis, question, has_companion=True)
            subject_blocks, relationship_context = _pairwise_subject_blocks(
                _inj,
                result,
                _comp_result,
                self_label=subject_label,
                companion_label=(_eff.label if _eff else partner_label),
                relation_type=_rtype,
                relation_basis=_rbasis,
                year=today.year,
            )
            plan = plan.model_copy(
                update={
                    "subject_injection": _inj.model_copy(update={"execution_enabled": True}),
                }
            )
    elif compare_mode and _inj is not None and len(_inj.companion_subject_ids) == 2:
        # P3b — 동반자끼리(A=base 이미 교체, B는 블록). 본인 미포함. birth는 base-swap에서 검증됨.
        _pa = _inj.primary_subject_id or _inj.companion_subject_ids[0]
        _pb = next(c for c in _inj.companion_subject_ids if c != _pa)
        _b_birth = _companion_birth(_pb)
        if _b_birth is not None:
            _b_result = calculate(_b_birth.model_copy(update={"reference_date": today}))
            _effa = next((e for e in plan.effective_subjects if e.subject_id == _pa), None)
            _effb = next((e for e in plan.effective_subjects if e.subject_id == _pb), None)
            _rtype, _rbasis = infer_relation_type(question, None, [str(d) for d in intent.domains])
            # P3d-3 — 두 동반자 관계는 relation_to_user 없음 → unknown이면 유사도로 힌트 보강.
            _rtype, _rbasis = augment_relation_type(_rtype, _rbasis, question, has_companion=True)
            subject_blocks, relationship_context = _compare_subject_blocks(
                _inj,
                result,
                _b_result,
                primary_label=(_effa.label if _effa else "대상1"),
                other_label=(_effb.label if _effb else "대상2"),
                other_subject_id=_pb,
                relation_type=_rtype,
                relation_basis=_rbasis,
                year=today.year,
            )
            plan = plan.model_copy(
                update={
                    "subject_injection": _inj.model_copy(update={"execution_enabled": True}),
                }
            )
    elif ranking_mode and _inj is not None and len(_inj.companion_subject_ids) >= 3:
        # P3c-2 — 다자 비교(동반자 3~4명, 본인 미포함). A=primary(base 교체), 나머지는 블록.
        _capped = _inj.companion_subject_ids[:_RANKING_CAP]
        _truncated = len(_inj.companion_subject_ids) > _RANKING_CAP
        _pa = _inj.primary_subject_id or _capped[0]

        def _label_of(cid: str) -> str:
            e = next((x for x in plan.effective_subjects if x.subject_id == cid), None)
            return e.label if e else "대상"

        _others: list[tuple[str, str, ManseV2Result]] = []
        for _cid in _capped:
            if _cid == _pa:
                continue
            _cb = _companion_birth(_cid)
            if _cb is None:
                continue
            _others.append(
                (
                    _cid,
                    _label_of(_cid),
                    calculate(_cb.model_copy(update={"reference_date": today})),
                )
            )
        subject_blocks, relationship_context = _ranking_subject_blocks(
            _inj,
            result,
            _label_of(_pa),
            _others,
            year=today.year,
        )
        ranking_truncated = _truncated
        plan = plan.model_copy(
            update={
                "subject_injection": _inj.model_copy(update={"execution_enabled": True}),
            }
        )
    elif (
        _inj is not None and _inj.mode == "multi_with_self"
        and len(_inj.companion_subject_ids) >= 2
    ):
        # 본인 + 후보 2~4명(2026-09-11 실로그 #1791~1795): 본인이 기준(base 교체 없음),
        # 후보별 명식 블록. birth 없는 후보는 건너뛴다(즉석 출생정보는 _companion_birth가 해석).
        _capped = _inj.companion_subject_ids[:_RANKING_CAP]
        _cands: list[tuple[str, str, ManseV2Result]] = []
        for _cid in _capped:
            _cb = _companion_birth(_cid)
            if _cb is None:
                continue
            _eff_c = next((e for e in plan.effective_subjects if e.subject_id == _cid), None)
            _cands.append((
                _cid,
                (_eff_c.label if _eff_c else None) or "후보",
                calculate(_cb.model_copy(update={"reference_date": today})),
            ))
        if _cands:
            subject_blocks, relationship_context = _multi_with_self_subject_blocks(
                _inj, result, subject_label or "본인", _cands, year=today.year,
            )
            multi_with_self_mode = True
            ranking_truncated = len(_inj.companion_subject_ids) > _RANKING_CAP
            plan = plan.model_copy(
                update={
                    "subject_injection": _inj.model_copy(update={"execution_enabled": True}),
                }
            )
    # P3c-1 — 경쟁 비교: pairwise/compare 실행 경로는 그대로 두고 관계맥락을 competition으로,
    # 안전 가드를 승부 단정 금지로 교체(승률·순위·당락 산출 금지). 대상 2명일 때만.
    competition_active = False
    if relationship_context is not None and is_competition(question):
        relationship_context = relationship_context.model_copy(
            update={
                "mode": "competition",
                "safety_guards": list(COMPETITION_SAFETY_GUARDS),
            }
        )
        competition_active = True
    # 총운 다변화(2026-07-14) — 총운형 멀티도메인 질문만 의미 클러스터링+품질 게이트
    # 선별을 쓴다(한 사건이 기간만 바꿔 Top5를 독점 → 단일 도메인 쏠림 답변 차단).
    _overview_mode = _is_overview_multi_domain(intent, question)
    # 물상(2단계 프로필) 사실 맥락 + 거실 창 방향 — 프로필 행 1회 조회(연결 1회).
    _profile_facts, _living_room_facing = profile_context_for(
        subject_id, str(intent.domains[0]) if intent.domains else "general"
    )
    # 비연애 관계 프레임 — 필터 뒤에 더해진 후보(관계 도메인 보강분 등)까지 포함해 연애·결혼 신호를
    # 최종 목록에서 뺀다(2026-10-14). 세운 '선별: 결혼 신호'·결혼 근거 줄의 원천이 이 목록이다.
    if _event_filter_context:
        candidates = _get_intent_filter().filter(
            candidates, str(intent.domain), _event_filter_context,
        )
    # 이직 완료 사실(2026-10-28) — 이직·입사 후보를 뺀다. 지시문만으로는 후보가 실리면 서술이
    # 따라갔다(실답 2건: 후보의 2027년 2~4월이 '움직이는 달'로 이름 붙어 나감).
    if _job_changed_active:
        candidates = [c for c in candidates if c.event_key not in _JOB_ENTRY_EVENT_KEYS]
    # 설명 요청(2026-10-28) — 인용 본문만 풀이한다. 사건 후보·월별 표가 실리면 서술이 따라갔다
    # (실답).
    if intent.dialogue_act == "explain_request":
        candidates = []
        overview = None
        period_fortune = None
        extra_period_fortunes = []
    # 후속 확인 후보(LIFE_EVENT_INFERENCE §4.1 ③) — 최종 후보 목록에서 아직 지나지 않은 기간만.
    _followup_meta = [
        c.model_dump(mode="json")
        for c in followup_candidates(candidates, current_luck_month=luck_month, today=today)
    ]
    payload = build_llm_input(
        question,
        intent,
        result_for_llm,
        candidates,
        bundles,
        _get_scorer(),
        call_type="chat_compare" if plan.per_subject else "chat_single",
        today=today,
        monthly_overview=overview,
        period_fortune=period_fortune,
        extra_period_fortunes=extra_period_fortunes,
        date_selection=date_block,
        is_followup_turn=is_followup,
        default_period=default_period,
        prior_claims=prior_claims,
        prior_statements=_prior_statements,
        current_month_label=luck_month,
        current_month_detail=_current_luck_month_detail(
            chart_birth,
            today,
            result.time_correction.timezone if result.time_correction else "Asia/Seoul",
        ),
        structural_context=structural,
        subject_blocks=subject_blocks,
        relationship_context=relationship_context,
        # 물상(2단계 프로필) 사실 맥락 — 질문 도메인 관련 항목만 풀이에 사실로 주입.
        profile_facts=_profile_facts,
        # 12신살 방위 랜드마크(docs/18 P2) — 거실 주 창 방향(부재=None, 기능 차단 없음).
        living_room_facing=_living_room_facing,
        # 오행 보완 방향 첨언(2026-09-22) — 사용자 확정 용신이 있으면 그 역할맵으로, 없으면
        # 엔진 도출(favorability_map)로 폴백. 수동 방향 질문에만 실린다.
        favorability=_fav_override,
        favorability_confirmed=_fav_override is not None,
        overview_mode=_overview_mode,
        # 타고난 구조를 묻는 턴(지평 natal_trait)은 유리·불리 쪽 가르기 대상이 아니다
        # (2027-01-01 후속).
        structure_turn=horizon is not None and horizon.kind == "natal_trait",
        # P2-3a — 축소 전에 후보 범위를 산출한다. 플래그 OFF 동안 선별·출력 불변.
        process_context=_process_context,
        process_scope_audit=_process_scope_audit,
        # P2-3b — dual-run 결과를 redacted JSONL로 적재한다(질문 원문 미저장).
        audit_context=_dual_run_audit_context(
            thread_id=thread_id, subject_id=subject_id, question=question,
            turn=(state.turn_no if state else None), intent=intent,
            prepared=_career_turn,
        ),
    )
    call_type = "chat_compare" if plan.per_subject else "chat_single"
    # 교제 상태(2단계 프로필) — 같은 영역 관계 후보 해석 분기용(2026-10-27). 미입력이면 빈 값.
    payload.relationship_status = relationship_status or ""
    # 답의 축이 시기가 아닌 턴 — 달 서술 의무(기반 최고 달·유력 달 종합의 누락 금지)를 뺀다.
    # 타고난 구조를 묻는 턴(지평 natal_trait — "이직할수록 연봉이 오르는 사주야?")도 같다(2027-01-01
    # 후속): 지평 지시가 "달별 흐름은 풀지 말 것"이라, 달 순위는 시기 참고 자료로만 남긴다.
    payload.timeline_optional = (
        _pick_asked or _continue_asked or (horizon is not None and horizon.kind == "natal_trait")
    )

    # P1-6 §12 — 관계 벡터 shadow 최종화(reducer 이후 단일 지점): production Top-N
    # (payload.event_candidates)이 확정된 지금, 상세 Draft에만 legacy audit/rank를
    # 결합해 Envelope finalize → allowlist batch 1회 emit → sidecar 폐기. 관측 전용
    # (payload·후보·점수 무변경). 실패해도 본 응답 비차단.
    if _rel_vec_sidecar is not None:
        try:
            _rel_envelopes = relationship_vector_sidecar.finalize_relationship_envelopes(
                _rel_vec_sidecar.accumulator.detailed_drafts,
                subject_scope=_rel_vec_subject_scope,
                all_scored=list(all_scored),
                pre_reduce_candidates=list(candidates),
                final_candidates=list(payload.event_candidates),
            )
            _rel_vec_batch = relationship_vector_telemetry.build_batch_from_accumulator(
                _rel_vec_sidecar.accumulator, _rel_envelopes,
                period_failure_counts=_rel_vec_sidecar.period_failure_counts,
            )
            relationship_vector_telemetry.emit_batch(_rel_vec_batch)
            # P1-7d-lite — legacy 비교 coarse aggregate(관측 전용·delta 없음): 상세
            # envelope(벡터+audit)에서 후보 coverage·분포만 집계해 emit. 상세 legacy
            # 비교(cap·blind spot)는 결정적 harness 전담(라이브는 relation_delta None).
            _rel_cmp_agg = (
                relationship_legacy_comparison.build_comparison_prod_aggregate(
                    _rel_envelopes))
            relationship_legacy_comparison.emit_comparison_prod_aggregate(_rel_cmp_agg)
        except Exception:  # noqa: BLE001 — 관계 벡터 telemetry 실패는 본 응답 비차단
            _logger.exception("relationship_vector telemetry finalize 실패 — 본 응답 비차단")
        finally:
            _rel_vec_sidecar = None  # sidecar 폐기(요청 내 ephemeral — §8)

    # 직렬화 본문 뒤에 덧붙는 후행 지시문·시스템 프롬프트를 먼저 모은다 — 이 고정 오버헤드를
    # 토큰 가드 예약분으로 넘겨야 컨텍스트 축소기가 '실제 총 입력(payload+오버헤드)' 기준으로
    # 줄인다. 안 그러면 serialize 통과 후 지시문·시스템이 더해져 generate_reading 재검사에서
    # 한도 초과 → 일반 오류로 마감되던 결함(2026-06-18, 10년 이사 질문 12,098tok 초과).
    # 시주 미상(3주) — 궁위·부재 단정·미확정 용희신 사용 금지(docs/11, 2026-10-06). 시간이
    # 있으면 None.
    _hour_dir = hour_unknown_directive(result)
    trailing: list[str] = [
        _CHAT_SCOPE_DIRECTIVE,
        GONGMANG_ACTIVATION_DIRECTIVE,
        *([_hour_dir] if _hour_dir else []),
        # 추상 불확실성 문구('가능성 열림·조건 확인 필요') 금지 — 상시(2026-07-22 P0,
        # structural_context 공용 — 테마 리포트 전 섹션 prefix에도 동일 적용).
        UNCERTAINTY_TRANSLATION_DIRECTIVE,
        # 명확한 답 계약(2026-08-10 테스터 피드백) — 첫 문단 3진 판정+시기+행동, 유보 표현
        # 총량 제한(조건문 번역), 판정 용어 결과어 번역, 중요도 순 서술. 상시(리포트 공용).
        ANSWER_CLARITY_DIRECTIVE,
        # 결론 우선·근거 압축(2026-10-12) — 일상어 결론 → 영역당 1~2문장 근거, 700~900자 목표.
        # 챗 전용 상시.
        _RESULT_FIRST_BREVITY_DIRECTIVE,
        # 근거 밖 사건 창작·저신뢰 정밀 단정·억지 긍정 보완 금지 — 상시(P4, 리포트 공용).
        EVIDENCE_FIDELITY_DIRECTIVE,
        # 질문 무관 성격 칭찬 서두 금지 — 상시(2026-07-22, 리포트 공용).
        BARNUM_SUPPRESSION_DIRECTIVE,
    ]
    # 사건 서술 계약(2026-09-18 전문가 참고 기준 B2) — 발생→진행→결과→후속, 경쟁≠탈락≠손실,
    # 체감→관찰 가능 사건 번역. 사전(life_event_lexicon) SSOT, 플래그 OFF면 byte 불변.
    # 방향 질문(사건 재료 없음)에는 사건 서술 계약을 붙이지 않는다(docs/19 §6 — 2026-09-21 승인).
    if period_v2_config.EVENT_LEXICON_ENABLED and not _direction_remedy:
        trailing.append(event_narration_directive())
    # 문서·계약 주의점/대비(2026-08-10 P2·P3) — 문서·계약이 걸리는 도메인(직업/이사/학업)
    # 질문에서만: 인성 과다/약세 성립 시 주의점, 인성 용신/희신+적정 세력이면 대비 관점
    # (상호 배타). 미성립·타 도메인은 None/미주입 → 기존 프롬프트 byte 불변. 서술 전용(inert).
    # 부동산 거래 질문(재물 영역으로 앵커됨)도 계약·문서가 걸리는 질문이다(2026-12-19 부동산
    # 매매운 영상 대조 — dry-run 에서 문서 블록이 한 건도 실리지 않았다).
    if intent.real_estate_deal or (
        {Domain.CAREER, Domain.RELOCATION, Domain.EDUCATION} & {intent.domain, *intent.domains}
    ):
        _doc_block = document_caution_block(result) or document_contrast_block(result)
        if _doc_block:
            trailing.append(_doc_block)
        # 문서운 물상 어휘(P4) — 블록이 섰거나 질문이 명시적으로 계약·문서를 다룰 때만
        # (일반 직업 질문 전체의 프롬프트를 바꾸지 않는다 — 변경 표면 최소화).
        if _doc_block or any(k in question for k in ("계약", "문서", "도장", "서류")):
            trailing.append(DOCUMENT_IMAGERY_DIRECTIVE)
    # 관계 신호 beta 노출(슬라이스 1 — 테스터 피드백용, RELATIONSHIP_BETA_EXPOSE 플래그).
    # 플래그 off면 이 분기가 실행되지 않아 기존 출력 byte-identical. 관계·결혼 질문일 때만
    # 질문 창 기간의 관계 벡터 3축(평가분)을 beta 블록으로 주입 + 단정 금지 가드. 미평가
    # 4축(성사·공식화 등)은 노출하지 않는다. 실패해도 본 응답 비차단.
    if (relationship_shadow.RELATIONSHIP_BETA_EXPOSE
            and _rel_projections and _is_relationship_context(intent, question)):
        try:
            _beta_signals = relationship_vector_sidecar.build_relationship_beta_signals(
                _rel_projections, result, dictionaries_dir=_DICTS,
                window=default_period)
            _beta_block = _relationship_beta_block(_beta_signals)
            if _beta_block:
                trailing.append(_beta_block)
                trailing.append(_RELATIONSHIP_BETA_DIRECTIVE)
        except Exception:  # noqa: BLE001 — beta 노출 실패는 본 응답 비차단
            _logger.exception("relationship beta 블록 생성 실패 — 본 응답 비차단")
    # 관계 위험 dev beta 노출(슬라이스 3 — RELATIONSHIP_RISK_BETA_EXPOSE, dev 전용 우회).
    # production 위험 노출 파이프라인(RISK_ENGINE_MODE=expose·manifest·HMAC)은 건드리지
    # 않고, strip이 제거하는 live 관계 유래 위험 후보만 별도로 골라 도메인·밴드 수준 beta
    # 블록으로 보여준다. 플래그 off면 미실행 → byte-identical. 실패해도 본 응답 비차단.
    if (relationship_shadow.RELATIONSHIP_RISK_BETA_EXPOSE
            and _rel_ctxs and _is_relationship_context(intent, question)):
        try:
            _rel_risk_cands = (
                relationship_shadow.select_live_relationship_risk_candidates(
                    list(_subject_risk_shadow)))
            _risk_beta_block = _relationship_risk_beta_block(_rel_risk_cands)
            if _risk_beta_block:
                trailing.append(_risk_beta_block)
                trailing.append(_RELATIONSHIP_RISK_BETA_DIRECTIVE)
        except Exception:  # noqa: BLE001 — beta 노출 실패는 본 응답 비차단
            _logger.exception("relationship risk beta 블록 생성 실패 — 본 응답 비차단")
    # 사용자 제공 사실 원장(P0, 2026-07-22) — 이전 턴들에서 사용자가 직접 밝힌 사실을
    # compact 블록으로 주입해 모순 서술·되묻기를 차단한다(원문 전체 상속 없이 연속성 보존.
    # user_explicit만 저장되므로 엔진·LLM 산출물 오염 없음. 상한 20k→22k 상향분이 흡수 —
    # 2026-07-22 데굴님 승인).
    if state is not None:
        _facts_block = user_facts_block(state.user_facts)
        if _facts_block:
            trailing.append(_facts_block)
            _logger.debug(
                "user_facts injected thread=%s n=%d", thread_id, len(state.user_facts)
            )
    # 회고 질문 — 전체 답변 시제를 과거 추정형으로 강제(미래 예측 표현 차단, 2026-07-21).
    if is_retro and intent.dialogue_act != "undated_job_report":
        trailing.append(_RETRO_TENSE_DIRECTIVE)
    # 과거 확인 질문 답의 틀(2026-12-07) — 시점을 말한 확인 질문은 그 기간 후보에서만 짚고,
    # 사실 맞히기는 사주로 정해지지 않는다고 먼저 말한다. 시점 없는 확인 질문의 틀은 아래
    # 응답 형식 분기(_past_verify_scan_directive)가 붙인다.
    if is_retro and _past_verify is not None and not _past_scan and not is_structural:
        trailing.append(_PAST_VERIFY_FIXED_DIRECTIVE)
    if is_fact_guess_question(question):
        trailing.append(_FACT_GUESS_DIRECTIVE)
    # 주 호칭 말미 고정(2026-11-06) — [택일 결과] 블록 중간의 같은 문장이 밀려 '다음 주' 질문에
    # '이번 주'로 답한 실답. 주 단위 창(week_label)이 있는 모든 턴에 붙인다(택일 외 주간 운세 포함).
    _week_tr = intent.time_range
    if _week_tr is not None and _week_tr.week_label and _week_tr.start and _week_tr.end:
        trailing.append(
            week_label_closing_directive(_week_tr.week_label, _week_tr.start, _week_tr.end)
        )
    # P2b — companion_only: 이 풀이의 대상이 본인이 아니라 동반자임을 못박는다(본인 명식 혼동 차단).
    if companion_only:
        trailing.append(
            f"[분석 대상] 이 풀이의 대상은 '{subject_label}'(동반자) 한 사람입니다. "
            "본인(질문자)이 아니라 이 분의 명식·운을 기준으로 답하고, 호칭도 이 분 기준으로 "
            "서술하세요. 본인 명식과 섞지 마세요."
        )
    # P3b — compare_exclude_self: 본인이 아니라 두 동반자의 관계 비교임을 못박는다(본인 배제).
    elif compare_mode:
        trailing.append(
            "[분석 대상] 이 풀이는 질문자 본인이 아니라 두 동반자의 관계 비교입니다. "
            "본인 명식을 끌어들이지 말고 [함께 보기]의 두 대상만으로 협력·충돌·보완을 "
            "설명하세요. 누가 더 낫다는 우열·승패로 단정하지 마세요."
        )
    # P3c-1 — 경쟁 비교: 승패·당락 확정 금지, 조건부 유리 요인·부담·보완 중심(절대원칙 8).
    if competition_active:
        trailing.append(
            "[경쟁 비교 지침] 승패·우승·합격·당락을 확정하지 말고, 승률·확률·점수·순위도 "
            "만들지 마세요. 두 대상 각각의 강점·부담 요인·리스크·준비 포인트를 나누어 설명하고, "
            "비교가 필요하면 '이 조건에서는 A 쪽 신호가 강하고 B는 이런 보완이 필요하다'처럼 "
            "조건부로만 말하세요. 결론은 결과 보장이 아니라 준비 전략·조율 포인트로 정리하세요."
        )
    # P3c-2 — 다자 비교: 순위 산출이 아니라 항목별 조건부 상대 경향(절대원칙 8).
    if ranking_mode:
        _rank_dir = (
            "[다자 비교 지침] 이 요청은 여러 사람을 조건별로 비교하는 요청이지, 절대 순위를 "
            "확정하는 요청이 아니다. 1등/2등/꼴찌 같은 순위 단정, 점수화, 확률화, 승률 산출을 하지 "
            "말 것. 추진력, 안정성, 관계 조율력, 재물 관리, 리스크 감수 성향 등 항목별 상대 경향만 "
            "설명할 것."
        )
        if ranking_truncated:
            _rank_dir += " (대상이 많아 등록 순 최대 4명까지만 반영했다.)"
        trailing.append(_rank_dir)
    # 본인 + 후보 다자(2026-09-11): 후보별 본인과의 궁합 관점, 순위·점수·승률 단정 금지.
    if multi_with_self_mode:
        _mws_dir = (
            "[본인 기준 후보 비교 지침] 이 요청은 본인과 여러 후보의 궁합을 각각 살펴 조건별로 "
            "비교하는 요청이다. 후보마다 본인과의 관계 신호(조화·보완·긴장)를 따로 설명하고, "
            "'누가 더 낫다'는 순위·점수·확률·승률 단정을 하지 말 것. 어느 조건에서 어느 후보와의 "
            "신호가 강한지, 각각 무엇을 보완해야 하는지로 정리할 것."
        )
        if ranking_truncated:
            _mws_dir += " (후보가 많아 앞 4명까지만 반영했다.)"
        trailing.append(_mws_dir)
    # 직전 풀이 재검토(B) — 이의/반문 후속이면 엔진 근거로 재검토하도록 지시(출생정보 재요청 금지).
    if is_recheck:
        trailing.append(_RECHECK_DIRECTIVE)
    # 정정 답 계약(2026-10-01) — 이의 링크 턴은 모순 해소 순서(인정→분류→범위→조건 반영)로 답한다.
    if intent.dialogue_act == "fact_rebuttal":
        # 사실 제시형 반문 — 사실을 받아 직전 질문에 다시 답한다(인용 반문용 계약 대신).
        # 직전 답 원문을 함께 싣는다 — LLM 은 이전 턴의 답을 보지 못하므로, 없으면 '무엇이
        # 어긋났는지'를 지어낸다(실답 확인: 직전 답에 없던 '재직 중 전제'를 바로잡겠다고 답함).
        trailing.append(
            _FACT_REBUTTAL_DIRECTIVE
            + (f" [사용자가 방금 한 말] {_rebuttal_utterance}" if _rebuttal_utterance else "")
            + (
                f"\n[직전 답 원문 — 어긋난 부분을 찾는 용도로만 쓸 것(되풀이·인용 금지)]\n"
                f"{prior_answer.strip()[:_REBUTTAL_PRIOR_ANSWER_CAP]}"
                if prior_answer and prior_answer.strip() else ""
            )
        )
    elif _is_challenge_turn or is_recheck:
        trailing.append(_CHALLENGE_DIRECTIVE)
    # P2 — 시점 제약 구조화 전달: 확정 시점 + 배제 기간 + 서술 금지(2026-07-14).
    if _active_exclusions:
        trailing.append(_time_exclusion_directive_text(intent, _active_exclusions))
    # P4 — 결론 요약 모드: 새 월별 분석 대신 직전 분석 압축 결론(1문장 결론→확실성→근거→조건).
    if intent.dialogue_act == "conclusion_summary":
        trailing.append(_CONCLUSION_SUMMARY_DIRECTIVE)
    # 설명 요청(2026-10-28) — 인용 본문만 쉬운 말로. 본문은 지시 바로 뒤에 붙여 참조를 고정한다.
    if intent.dialogue_act == "explain_request":
        trailing.append(
            _EXPLAIN_REQUEST_DIRECTIVE
            + (f" [인용] {intent.explain_target}" if intent.explain_target else "")
        )
    # 사건 보고형(2026-10-13) — 이미 겪은 사건을 전제로 앞으로의 흐름·대응을 답한다.
    if intent.dialogue_act == "reported_event":
        trailing.append(
            _REPORTED_EVENT_DIRECTIVE
            + (
                _REPORTED_JOB_SEPARATION_TAIL
                if is_job_separation(question) or (
                    # 일터 낱말 없는 '잘렸어' — 대화 계층이 직업 맥락으로 확인한 경우
                    intent.event_key is EventKey.CAREER_CHANGE
                    and is_bare_job_separation(question)
                )
                else ""
            )
        )
    # 시점 없는 직장 이탈 보고 + 까닭 질문(2026-12-11) — 최근 일로 보고 답하고 끝에 안내 한 문장.
    if intent.dialogue_act == "undated_job_report":
        trailing.append(_UNDATED_JOB_REPORT_DIRECTIVE)
    # 이직 완료 사실(2026-10-28) — 사용자가 이미 이직했다고 알렸다: 앞으로의 이직 시기 서술 금지.
    if _job_changed_active:
        trailing.append(_JOB_CHANGED_DIRECTIVE)
    # 해외 근무 질문(2026-10-28) — 연도별 이동×직업 동시 활성화 표 + 해석 규칙(참고 체계 번역층).
    if intent.overseas_work:
        _ow_span = tr_year_span(intent.time_range)
        if _ow_span is not None:
            _ow_years = [str(y) for y in range(_ow_span[0], _ow_span[1] + 1)]
        elif horizon is not None and horizon.years_span:
            _ow_years = [str(y) for y in range(today.year, today.year + horizon.years_span)]
        else:
            _ow_years = [str(y) for y in range(today.year, today.year + 5)]
        # 후보 풀은 도메인 필터 전(all_scored) — 이동 후보(relocation)는 직업 도메인 필터에서
        # 빠진다.
        # 세운 기둥은 기본 창(result)과 확장 창(result_for_llm·year_result)을 합친다.
        _ow_pillars: dict[str, object] = {}
        for _ow_r in (result, result_for_llm, year_result):
            _ow_lc = getattr(_ow_r, "luck_cycles", None)
            if _ow_lc is not None:
                for _pl in _ow_lc.yearly_luck:
                    _ow_pillars.setdefault(_pl.label, _pl)
        _ow_signals = overseas_year_signals(
            list(all_scored) + [c for c in year_scored if c not in all_scored],
            list(_ow_pillars.values()),  # type: ignore[arg-type]
            _ow_years, intent.overseas_work,
        )
        trailing.extend(render_overseas_block(_ow_signals, intent.overseas_work))
        trailing.append(OVERSEAS_DIRECTIVE)
        _logger.info(
            "overseas_work kind=%s years=%s tiers=%s thread=%s",
            intent.overseas_work, _ow_years, [(s.year, s.tier) for s in _ow_signals], thread_id,
        )
    # 이동 주체 미상(2026-10-15) — 이동 후보가 실리거나 질문이 주체(자발·타의)를 물으면 단정 금지.
    if _mobility_agency_directive_needed(question, payload.event_candidates):
        trailing.append(_MOBILITY_AGENCY_DIRECTIVE)
    # 대운 시기 질문 — '대운=좋은 운' 오해 교정·다음 교운·맞는 대운(2026-10-29 대운 강의).
    if is_daewoon_when_question(question):
        trailing.append(DAEWOON_WHEN_DIRECTIVE)
    # 재물 운 결 — 재물 강의 3편 번역층(2026-10-29): 식상·재성 보완·그릇×유입 만족도·재성×겁재 경계.
    if intent.domain is Domain.WEALTH and result is not None:
        _wbest: dict[str, int] = {}
        for _c in payload.event_candidates:
            if str(_c.event_key) in ("wealth_change", "windfall"):
                _wbest[_c.period] = max(_wbest.get(_c.period, 0), _c.score)
        trailing.extend(wealth_period_block(
            result, [(c.period, c.ganji, _wbest.get(c.period)) for c in payload.event_candidates],
        ))
    # 재물이 자리 잡는 때(2026-12-01 데굴님 제공 규칙) — 정재를 길러 내는 글자가 대운·세운·월운·
    # 일운 지지로 들어오는 시기. 재물 질문과 총운 질문(원국 줄 '재물을 키우는 행동'이 실리는 범위와
    # 같다)에 싣는다. 사건 후보로 뽑힌 기간만 보면 빠지므로 후보 기간 + 질문 시점 범위 + 연 단위
    # 흐름의 해 전체를 본다. 대운 줄은 구조 블록이 이미 실었으면 되풀이하지 않는다.
    if intent.domain in (Domain.WEALTH, Domain.GENERAL) and result is not None:
        _wg_by_label: dict[str, str] = {}
        for _wg_r in (result, result_for_llm, year_result):
            _wg_lc = getattr(_wg_r, "luck_cycles", None)
            if _wg_lc is not None:
                for _wg_pl in (*_wg_lc.yearly_luck, *_wg_lc.monthly_luck, *_wg_lc.daily_luck):
                    _wg_by_label.setdefault(_wg_pl.label, _wg_pl.ganji)
        _wg_periods = [c.period for c in payload.event_candidates]
        _wg_span = tr_year_span(intent.time_range)
        if _wg_span is not None:
            _wg_periods += [str(y) for y in range(_wg_span[0], _wg_span[1] + 1)]
        _wg_periods += [str(y) for y in year_digest_years]
        trailing.extend(wealth_growth_period_lines(
            result, _wg_by_label, _wg_periods,
            include_daewoon=not any(WEALTH_GROWTH_DAEWOON_HEADER in ln for ln in structural or []),
        ))
    # 재물 창고(2026-12-10 외부 강의 대조) — 원국 갖춤·그 해의 운이 창고를 건드리는 작용·재성 기운이
    # 드는 세운의 이어짐·치르는 것. 재물·총운 질문과 사업 사건 질문에 싣는다. 해를 고르는 기준은
    # `_wealth_trailing_years`(질문 시점 범위 → 연 단위 흐름의 해 → 사건 후보 기간 → 올해).
    if result is not None and (
        intent.domain in (Domain.WEALTH, Domain.GENERAL)
        or {intent.event_key, *intent.event_keys} & BUSINESS_EVENT_KEYS
    ):
        from saju_engines.pattern_transit import daewoon_ganji_by_year

        _ws_years = _wealth_trailing_years(
            intent, year_digest_years, [c.period for c in payload.event_candidates], today,
        )
        trailing.extend(wealth_storage_block(
            result, _ws_years, daewoon_ganji_by_year(result),
            natal=not any(WEALTH_STORAGE_NATAL_MARK in ln for ln in structural or []),
        ))
    # 횡재 조건 대조(2026-12-20 외부 강의 대조) — 원국이 갖춘 횡재 조건(일간의 감당·편재·편인)과 그
    # 조건이 서는 대운·세운(받침이 드는 대운·편재/식신 유입·재성의 합 계기·재성 충·형 주의). 로또·
    # 복권 같은 횡재 질문에만 싣는다(일반 재물 질문에는 군더더기다). 해는 재물 창고 블록과 같은
    # 기준으로 고른다.
    # 같은 날 실답 교정: ① 날을 고르는 질문(일 단위 창 — '이번 주 로또 사기 좋은 날')에는 원국
    # 조건 줄만 싣는다 — 대운·세운의 주의 줄이 날짜 답에 경고를 되풀이하게 만들었다. ② 달을 묻는
    # 질문(달 고르기·달 단위 창·'월별')에는 월운 간지의 달별 대조와 '달 고르기' 줄을 함께 싣는다 —
    # [월별 요약]의 순위는 모든 사건의 강도 순이라 횡재 관점에서 달을 고를 엔진 값이 없었다.
    if result is not None and (
        EventKey.WINDFALL in {intent.event_key, *intent.event_keys}
        or _is_lifestyle_windfall(intent, question)
    ):
        from saju_engines.pattern_transit import daewoon_ganji_by_year as _wc_daewoon

        _wc_day_level = (
            intent.time_range is not None and intent.time_range.granularity.value == "day"
        )
        _wc_month_level = not _wc_day_level and (
            timing_gran == "month" or gran_month or monthly_explicit
        )
        # 해 상한은 10해(2026-12-21) — 횡재 '몇 년도' 지평(10년)과 '앞으로 10년' 같은 명시 범위에서
        # 일곱째 해부터의 유입 표지(편재 세운)가 잘리지 않게 한다. 재물 창고 블록은 6해 그대로다.
        _wc_lines = windfall_condition_block(
            result,
            _wealth_trailing_years(
                intent, year_digest_years, [c.period for c in payload.event_candidates], today,
                max_years=WINDFALL_CHAT_MAX_YEARS,
            ),
            _wc_daewoon(result),
            period=not _wc_day_level,
            max_years=WINDFALL_CHAT_MAX_YEARS,
            months={
                row.period: row.ganji for row in payload.monthly_overview
                if len(row.period) == 7 and len(row.ganji) == 2
            } if _wc_month_level else None,
            # 12신살 관점의 로또 풀이(2026-12-24) — 날을 고르는 질문에도 구입 방향 줄은 쓸모가
            # 있어 대운·세운 줄과 따로 싣는다(천살 대운 안이거나 앞으로 올 때만 줄이 선다).
            sinsal=True,
        )
        trailing.extend(_wc_lines)
        # 해를 묻는 횡재 질문(연 단위 탐색 지평)에는 해 고르기 지시를 블록 바로 뒤에 붙인다.
        if _wc_lines and horizon is not None and horizon.kind == "year_when":
            trailing.append(_WINDFALL_YEAR_PICK_DIRECTIVE)
        # 로또를 사는 방향을 물은 질문 — 구입 방향 줄이 실렸을 때만 답 구성 지시를 붙인다.
        if intent.direction_question and any(
            line.startswith(_LOTTO_DIRECTION_LINE_HEAD) for line in _wc_lines
        ):
            trailing.append(_LOTTO_DIRECTION_DIRECTIVE)
    # 연애·관계 운 결 — 이별운 강의 번역층(2026-10-29 데굴님 결정 ③: 관계 질문일 때만).
    if intent.domain is Domain.RELATIONSHIP and result is not None:
        trailing.extend(love_separation_block(
            result, [(c.period, c.ganji) for c in payload.event_candidates],
        ))
    # 부부 운 결(2026-12-18 부부 상담 영상 대조) — 부부 맥락(기혼 프로필·질문의 배우자/이혼/외도
    # 표지)에서만. 후보 기간의 해와 그 해가 속한 대운, 후보 기간의 달(배우자궁 충만)을 본다. 배우자
    # 외도 질문은 '언제부터였나'를 묻는 일이 많아 지난 다섯 해를 함께 본다. 폭력이 언급된 질문에는
    # 싣지 않는다 — '지나가는 시기'라는 문구가 견디라는 말로 읽힐 수 있다.
    _mc_scope = (
        period_v2_config.MARITAL_COUNSEL_ENABLED
        and result is not None and not non_romantic_frame
        and (intent.domain is Domain.RELATIONSHIP or is_marital_issue_question(question))
        and not is_partner_violence(question)
    )
    if _mc_scope and result is not None and is_marital_context(question, relationship_status):
        from saju_engines.ipchun_boundary import sewoon_year_of_day as _mc_year_of
        from saju_engines.pattern_transit import daewoon_ganji_by_year as _mc_daewoon

        _mc_now = _mc_year_of(today)
        _mc_years = set(wealth_storage_years(c.period for c in payload.event_candidates))
        _mc_years.add(_mc_now)
        _mc_past = is_spouse_infidelity_question(question)
        if _mc_past:
            _mc_years.update(range(_mc_now - 5, _mc_now))
        trailing.extend(marital_strain_block(
            result, sorted(_mc_years), _mc_daewoon(result), max_years=12 if _mc_past else None,
            month_periods=[
                (c.period, c.ganji) for c in payload.event_candidates if len(c.period) == 7
            ],
        ))
        # 본인 대운 전환 무렵의 마음 변화(결혼운 모음집 1·4편) — 교운 해가 올해 앞뒤 두 해 안일 때.
        trailing.extend(own_turn_lines(result, today))
        # 이혼 질문의 일간 실행 결(결혼운 모음집 1편 — 戊·甲·庚만).
        if _is_divorce_question(question):
            trailing.extend(decision_style_lines(result))
    # 만난 해의 운(결혼운 모음집 3편) — 질문에 두 사람이 만난 해가 적혀 있을 때만(연인 포함).
    if _mc_scope and result is not None:
        trailing.extend(met_year_lines(result, question, today))
    # 결혼 결정 안정 창(2026-12-29 결혼운 강의 대조) — 결혼을 할지·언제 할지 묻는 질문(문자열)엔
    # 이 명식의 일지를 충하는 글자와 세운 충 해·충 대운을 엔진이 계산해 싣는다. 대운 충은 10년
    # 배경으로만, '서두르지 말라'는 권고는 세운 충 해에만 붙는다(데굴님 결정). 기혼 프로필·이혼·
    # 외도·폭력 질문·과거 회고·비연애 관계에는 싣지 않는다(부부 맥락은 위 부부 운 결이 맡는다).
    # 서술 전용(사건 점수·선별 불변).
    from saju_engines.ipchun_boundary import sewoon_year_of_day as _md_year_of

    _md_now = _md_year_of(today)
    _md_scope = (
        period_v2_config.MARRIAGE_DECISION_WINDOW_ENABLED
        and result is not None and not non_romantic_frame and not is_retro
        and relationship_status != "married"
        and is_marriage_decision_question(question)
        and not is_marital_issue_question(question)
        and not is_partner_violence(question)
    )
    if _md_scope and result is not None:
        _md_cand_years = wealth_storage_years(
            c.period for c in payload.event_candidates
            if c.event_key in (EventKey.MARRIAGE_SIGNAL, EventKey.NEW_RELATIONSHIP)
        )
        _md_years = decision_years(
            _md_now, _execution_years(intent.time_range), _md_cand_years,
        )
        _md_lines = decision_window_block(
            result, _md_years, cand_years=_md_cand_years, virtue=asks_spouse_virtue(question),
        )
        trailing.extend(_md_lines)
        _logger.info(
            "marriage_decision_window years=%d-%d cand_years=%d lines=%d thread=%s",
            _md_years[0], _md_years[-1], len(_md_cand_years), len(_md_lines), thread_id,
        )
    # 운 역마(2026-10-29 역마살 강의 후속) — 이사·직업 질문의 후보 기간에 역마가 들어오면 글자별 결·
    # 조언과 함께 싣는다(사건 후보 경로에는 운 신살 줄이 없던 공백).
    if intent.domain in (Domain.RELOCATION, Domain.CAREER) and result is not None:
        _yk_pillars: list[object] = []
        for _yk_r in (result, result_for_llm, year_result):
            _yk_lc = getattr(_yk_r, "luck_cycles", None)
            if _yk_lc is not None:
                _yk_pillars += [*_yk_lc.yearly_luck, *_yk_lc.monthly_luck]
        # 후보 기간 + 질문 시점 범위의 연도 — 이사 질문은 이사 전용 블록으로 답해 사건 후보가 비는
        # 경우가 있다(2026-10-29 실측: '2028년에 이사나 이동 운' → 후보 0건).
        _yk_periods = [c.period for c in payload.event_candidates]
        _yk_span = tr_year_span(intent.time_range)
        if _yk_span is not None:
            _yk_periods += [str(y) for y in range(_yk_span[0], _yk_span[1] + 1)]
        trailing.extend(yeokma_period_lines(_yk_pillars, _yk_periods))
    # 직장 운 결 — 외부 강의 번역층(2026-10-29 데굴님 결정). 직업 도메인 질문에서 후보 기간 운 글자
    # × 원국 천간(상관견관 환경형/자기형·정인 완화·겁재 역할 무관·편인 휴직)을 간지당 1회 싣는다.
    if intent.domain is Domain.CAREER and result is not None:
        _ce_periods = [(c.period, c.ganji) for c in payload.event_candidates]
        # 한 해를 짚어 물은 질문은 그 해 세운 간지를 맨 앞에 둔다(2027-01-01) — 그 해의 달 후보가
        # 상위를 채우면 세운 후보가 목록에 없어, 세운 글자의 결(편인 휴직·겁재 천간)이 빠졌다.
        _ce_start = intent.time_range.start if intent.time_range else None
        _ce_end = intent.time_range.end if intent.time_range else None
        if _ce_start and len(_ce_start) == 4 and (not _ce_end or _ce_end[:4] == _ce_start):
            for _ce_r in (result, result_for_llm, year_result):
                _ce_lc = getattr(_ce_r, "luck_cycles", None)
                _ce_gj = next(
                    (
                        p.ganji for p in (_ce_lc.yearly_luck if _ce_lc else [])
                        if p.label == _ce_start
                    ),
                    "",
                )
                if _ce_gj:
                    _ce_periods.insert(0, (_ce_start, _ce_gj))
                    break
        trailing.extend(career_exit_lecture_block(result, _ce_periods))
    # 이직과 보수(2026-12-31 "이직할수록 연봉이 오르는 사주" 글 대조) — 이직·연봉 질문에 운 지지가
    # 월지·시지의 기·구신 글자를 충하는 시기와 재성 삼합이 운으로 서는 시기를 싣는다(서술 전용).
    # 기간 = 올해 + 사건 후보 기간의 해 + 질문이 말한 해 + 지평의 연 단위 범위. 질문 분류 결과에
    # 기대지 않고 문자열 표지로 고른다.
    if result is not None and is_job_move_gain_question(question):
        _jm_years = {today.year}
        _jm_years |= {int(c.period[:4]) for c in payload.event_candidates if c.period[:4].isdigit()}
        _jm_span = tr_year_span(intent.time_range)
        if _jm_span is not None:
            _jm_years |= set(range(_jm_span[0], _jm_span[1] + 1))
        if horizon is not None and horizon.years_span:
            _jm_years |= set(range(today.year, today.year + horizon.years_span))
        trailing.extend(job_move_gain_lines(result, sorted(_jm_years), _fav_override or None))
    # 축 글자 도래 층(2026-11-20 영상 스크립트 대조) — 질문 주제의 중심 십성군(시험·취업·승진·공모
    # = 관성·인성, 창업·사업 = 재성·식상, 재물 = 재성 천간/지지 양상, 출산·자녀 = 여성 식상·남성
    # 관성)이 원국에 어떻게 놓였고 후보
    # 기간·질문 기간의 운 어느 층·자리로 오는지를 주제의 말로 싣는다(서술 전용, 점수·판정 불변).
    # 사건 후보가 비는 질문(예: 무직 프로필의 승진 질문)에도 질문 기간의 세운을 보도록 연도를
    # 보탠다.
    if result is not None and period_v2_config.AXIS_LENS_BLOCK_ENABLED:
        _ax_sel = detect_selection_query(question)
        _ax_lens = lens_for(
            intent.event_key.value if intent.event_key is not None else None,
            intent.domain.value,
            selection=is_judged_selection(
                _ax_sel.domain if _ax_sel is not None else None, question,
            ),
            gender=birth.gender,
        )
        if _ax_lens is not None:
            _ax_periods = [(c.period, c.ganji) for c in payload.event_candidates]
            _ax_span = tr_year_span(intent.time_range)
            if _ax_span is not None:
                _ax_periods += [(str(y), "") for y in range(_ax_span[0], _ax_span[1] + 1)]
            _ax_lines = axis_arrival_block(result, _ax_periods, _ax_lens)
            trailing.extend(_ax_lines)
            _logger.info(
                "axis_lens lens=%s lines=%d periods=%d thread=%s",
                _ax_lens, len(_ax_lines), len(_ax_periods), thread_id,
            )
    # 십성의 오행 결(2026-12-24 십성×오행 정리 글 대조) — 질문 주제의 십성군(재물=재성, 직업=관성·
    # 식상, 사업=재성·식상, 학업=인성)과 질문 기간의 운(대운·세운)에서 온 십성군이 이 명식에서 어느
    # 오행으로 서 있고 어떤 방식으로 일하는지를 싣는다. 종전에는 십성군 글자가 3개 이상일 때만
    # 오행 결 문장이 붙었고 운에서 온 십성에는 붙지 않았다. 관계·건강·이사 질문은 대상 밖(그
    # 도메인에서 재성·관성은 사람·몸의 뜻으로 읽힌다). 서술 전용(점수·판정 불변).
    if result is not None and period_v2_config.TEN_GOD_ELEMENT_LAYER_ENABLED:
        _em_periods = [(c.period, c.ganji) for c in payload.event_candidates]
        _em_span = tr_year_span(intent.time_range)
        if _em_span is not None:
            _em_periods += [(str(y), "") for y in range(_em_span[0], _em_span[1] + 1)]
        _em_lines = element_mode_block(
            result, _em_periods, intent.domain.value,
            event_key=intent.event_key.value if intent.event_key is not None else None,
        )
        trailing.extend(_em_lines)
        _logger.info(
            "element_mode domain=%s lines=%d periods=%d thread=%s",
            intent.domain.value, len(_em_lines), len(_em_periods), thread_id,
        )
    # 십성 자리 층(2026-12-25 '천간·지지에 있으면 좋은/안 좋은 십성' 글 대조) — 같은 십성도 천간에
    # 있으면 겉으로 드러나는 모습, 지지에 있으면 안에서 작동하는 모습으로 나타난다. 질문 주제의
    # 십성군 줄만 싣고(재물 = 재성, 직업 = 관성·식상, 학업 = 인성 — 십성의 오행 결과 같은 표),
    # 영역 없이 성향·보유 구조를 묻는 질문에는 해당 줄 전부를 싣는다. 성향 질문 여부는 문자열
    # 표지로 본다(질문 분류가 환경에 따라 달라져도 같게 동작하도록). 원국 글자만 보는 서술 전용
    # 줄이며 길흉 표지는 싣지 않는다(점수·판정 불변).
    if result is not None and period_v2_config.TEN_GOD_POSITION_LAYER_ENABLED:
        _tp_all = intent.domain is Domain.GENERAL and (
            is_self_portrait_question(question) or is_self_trait_question(question)
        )
        _tp_lines = position_block(
            result, intent.domain.value,
            event_key=intent.event_key.value if intent.event_key is not None else None,
            all_groups=_tp_all,
        )
        trailing.extend(_tp_lines)
        _logger.info(
            "ten_god_position domain=%s all=%s lines=%d thread=%s",
            intent.domain.value, _tp_all, len(_tp_lines), thread_id,
        )
    # 암장 십성 층(2026-12-29 암재·암관·암인·암식·암비 조사) — 십성군이 원국 천간·지지 본기에 없고
    # 지장간 중기·여기에만 숨은 경우의 원국 풀이(데굴님 결정 "좁게"). 질문 주제의 십성군 줄만 싣고
    # (십성 자리 층과 같은 주제 표, 관계 영역 = 성별의 배우자성 군), 성향 질문에는 다섯 군을 본다.
    # 암장 십성을 물은 질문(이름·'숨은 재물/재능/귀인…' 문자열 표지)에는 물은 군의 [십성군 상태]
    # 줄과 답의 틀을 함께 싣는다 — 해당 글자가 없어도 없다는 사실이 답이다. 병을 묻는 말('위암
    # 인가요'·'암 재발')은 표지의 정규식이 걸러 낸다(영역 분류에 기대지 않는다). 배우자 줄(숨겨진
    # 애인·비밀 연애 주의형)은 관계 영역·그것을 물은 질문에만 붙고 비연애 관계에는 붙이지 않는다.
    # 서술 전용(점수·판정 불변).
    if result is not None and period_v2_config.AMJANG_TEN_GOD_LAYER_ENABLED:
        _aj_ask = amjang_ask(question)
        _aj_all = intent.domain is Domain.GENERAL and (
            is_self_portrait_question(question) or is_self_trait_question(question)
        )
        _aj_lines = (
            []
            if non_romantic_frame and _aj_ask is None
            else amjang_block(
                result, intent.domain.value,
                event_key=intent.event_key.value if intent.event_key is not None else None,
                all_groups=_aj_all, ask=_aj_ask,
            )
        )
        trailing.extend(_aj_lines)
        _logger.info(
            "amjang_ten_god domain=%s asked=%s all=%s lines=%d thread=%s",
            intent.domain.value, _aj_ask is not None, _aj_all, len(_aj_lines), thread_id,
        )
    # 글자 물상 층(2026-12-29 데굴님 "천간 글자 쌍 물상부터 진행해, 지지 본기까지 봐야해") — 일간이
    # 원국의 다른 글자(연·월·시 천간, 네 지지의 본기)와 만나 이루는 그림의 이름(기토탁임·독산고목 등
    # 100칸). 주제 질문에는 그 주제 십성의 칸만(암장 십성 층과 같은 주제 표), 종합 영역의 성향
    # 질문과 글자 물상을 물은 질문(이름·'물상' 문자열 표지)에는 전체 칸을 싣는다. 물은 이름이 이
    # 명식에 없으면 낱말 뜻 줄을 싣는다(없다는 사실이 답이다). 운에서 드는 칸은 이 블록이 아니라
    # 기간 질문의 운 구조 블록에 층별로 실린다. 서술 전용(점수·판정 불변).
    if result is not None and period_v2_config.STEM_PAIR_IMAGE_LAYER_ENABLED:
        _sp_ask = stem_pair_ask(question)
        _sp_all = intent.domain is Domain.GENERAL and (
            is_self_portrait_question(question) or is_self_trait_question(question)
        )
        _sp_lines = (
            []
            if non_romantic_frame and _sp_ask is None
            else stem_pair_block(
                result, intent.domain.value,
                event_key=intent.event_key.value if intent.event_key is not None else None,
                all_groups=_sp_all, ask=_sp_ask,
            )
        )
        trailing.extend(_sp_lines)
        _logger.info(
            "stem_pair_image domain=%s asked=%s all=%s lines=%d thread=%s",
            intent.domain.value, _sp_ask is not None, _sp_all, len(_sp_lines), thread_id,
        )
    # 실행 흐름 층(2026-12-26 새해 목표·게으름 강의 원고 대조) — 일을 시작하고 이어 가고 맺는 속도에
    # 닿는 원국 구조 두 칸(편인이 힘을 쥠 / 식신이 용·희신 천간을 묶음). 게으름·실행력을 직접 물은
    # 질문(문자열 표지 — 종합·직업·학업 영역)에는 두 칸이 없어도 '해당 없음' 줄과 지금 운 줄(현재
    # 대운·질문 해 세운이 기신운일 때, 그 해 용신운 달 포함)을 싣고 답의 틀 지시문을 말미에 붙인다.
    # 종합 영역의 성향 질문에는 성립한 칸만 싣는다. 서술 전용(점수·판정 불변).
    _ef_asked = (
        period_v2_config.EXECUTION_FLOW_LAYER_ENABLED and not plan.per_subject
        and intent.domain in (Domain.GENERAL, Domain.CAREER, Domain.EDUCATION)
        and is_execution_question(question)
    )
    if result is not None and period_v2_config.EXECUTION_FLOW_LAYER_ENABLED:
        _ef_trait = intent.domain is Domain.GENERAL and (
            is_self_portrait_question(question) or is_self_trait_question(question)
        )
        _ef_lines = (
            execution_block(
                result, asked=_ef_asked, today=today,
                years=_execution_years(intent.time_range),
            )
            if _ef_asked or _ef_trait else []
        )
        trailing.extend(_ef_lines)
        _logger.info(
            "execution_flow asked=%s trait=%s lines=%d thread=%s",
            _ef_asked, _ef_trait, len(_ef_lines), thread_id,
        )
    # 제방 층(2026-12-25 데굴님 제공 정리) — 원국의 水 세력이 클 때 흙 글자마다 물을 막는 구실
    # (戊·戌 = 둑, 未 = 약한 흙둑, 辰·丑 = 물을 품어 제방이 어렵다)을 싣는다. 구조 패턴 블록이
    # 실리는 답에만 붙인다(원국 구조를 말하는 자리). 구조 패턴 성립·용신 판정 불변, 서술 전용.
    if result is not None and payload.detected_patterns:
        _wd_lines = dike_block(result)
        trailing.extend(_wd_lines)
        if _wd_lines:
            _logger.info("water_dike lines=%d thread=%s", len(_wd_lines), thread_id)
    # 합격 형태 층(2026-12-05 일간×세운 합격운 강의 대조) — 시험·자격·취업·공모 질문(자리·자격
    # 렌즈와 같은 대상, 승진 제외)에 그 해 세운 글자와 결이 맞는 전형의 형태(필기·작품 심사·면접·
    # 조직·자격증·특수 직렬)를 싣는다. 후보 기간 + 질문 기간의 해를 본다(서술 전용, 점수·표지
    # 불변).
    if (
        result is not None
        and period_v2_config.EXAM_FORM_LENS_ENABLED
        and intent.event_key is not EventKey.PROMOTION
    ):
        _ef_sel = detect_selection_query(question)
        _ef_lens = lens_for(
            intent.event_key.value if intent.event_key is not None else None,
            intent.domain.value,
            selection=is_judged_selection(
                _ef_sel.domain if _ef_sel is not None else None, question,
            ),
            gender=birth.gender,
        )
        if _ef_lens == LENS_POSITION:
            _ef_periods = [(c.period, c.ganji) for c in payload.event_candidates]
            _ef_span = tr_year_span(intent.time_range)
            if _ef_span is not None:
                _ef_periods += [(str(y), "") for y in range(_ef_span[0], _ef_span[1] + 1)]
            _ef_lines = exam_form_block(result, _ef_periods)
            trailing.extend(_ef_lines)
            _logger.info(
                "exam_form_lens lines=%d periods=%d thread=%s",
                len(_ef_lines), len(_ef_periods), thread_id,
            )
    # 합격의 길(2027-01-02 합격 당락 강의 문답 대조 — 데굴님 "본래자리도 동일 규칙으로 잡아서
    # 진행하자") — 합격 형태 층과 같은 대상(시험·자격·취업·공모, 승진 제외)에 그 기간의 대운·세운
    # 천간이 이 명식에서 생으로 이어지는지, 원국 천간에 드러난 관성을 극하는지를 싣는다. 면접 날
    # 고르기 답에는 '그 해·그 달의 흐름 먼저' 순서 지시를 함께 싣는다. 서술 전용(점수·표지 불변).
    if (
        result is not None
        and period_v2_config.PASS_PATH_LENS_ENABLED
        and intent.event_key is not EventKey.PROMOTION
    ):
        _pp_sel = detect_selection_query(question)
        _pp_lens = lens_for(
            intent.event_key.value if intent.event_key is not None else None,
            intent.domain.value,
            selection=is_judged_selection(
                _pp_sel.domain if _pp_sel is not None else None, question,
            ),
            gender=birth.gender,
        )
        if _pp_lens == LENS_POSITION:
            _pp_periods = [(c.period, c.ganji) for c in payload.event_candidates]
            _pp_date_pick = (
                intent.query_type is QueryType.DATE_RECOMMENDATION
                and is_interview_date_pick(question)
            )
            if _pp_date_pick and payload.date_selection is not None:
                # 날 고르기는 표가 살핀 기간의 첫날·끝날이 속한 세운(입춘 기준)만 본다 — 후보
                # 기간이나 양력 해로 넓히면 1월 면접에 입춘 뒤의 세운 줄이 함께 실려 그 달의 해를
                # 헷갈리게 한다.
                from saju_engines.ipchun_boundary import sewoon_year_of_day as _pp_year_of

                _pp_periods = []
                for _pp_edge in (
                    payload.date_selection.period[:10], payload.date_selection.period[-10:],
                ):
                    try:
                        _pp_periods.append(
                            (str(_pp_year_of(date.fromisoformat(_pp_edge))), ""),
                        )
                    except ValueError:
                        continue
            else:
                _pp_span = tr_year_span(intent.time_range)
                if _pp_span is not None:
                    _pp_periods += [
                        (str(y), "") for y in range(_pp_span[0], _pp_span[1] + 1)
                    ]
            _pp_lines = pass_path_block(result, _pp_periods)
            trailing.extend(_pp_lines)
            if _pp_date_pick:
                trailing.append(INTERVIEW_ORDER_DIRECTIVE)
            _logger.info(
                "pass_path_lens lines=%d periods=%d date_pick=%s thread=%s",
                len(_pp_lines), len(_pp_periods), _pp_date_pick, thread_id,
            )
    # 시험운 주의 신호 + 공부할 나이의 대운(2026-12-19 합격운 영상 대조 — 데굴님 "해당 위험을
    # 고지하는게 맞을 것 같아. 위험하니 더 노력이 필요하다 식으로") — 시험·학업 질문에 그 해 세운의
    # 불리 신호(십성·12운성·형충파)와, 질문 기간이 지나는 대운이 공부 판인지를 싣는다. 취업·승진
    # 질문에는 싣지 않는다. 서술 전용(점수·합격 기류 표지 불변).
    if result is not None and (
        intent.domain is Domain.EDUCATION or intent.event_key is EventKey.EDUCATION_ADMISSION
    ):
        _ec_periods = [(c.period, c.ganji) for c in payload.event_candidates]
        _ec_span = tr_year_span(intent.time_range)
        if _ec_span is not None:
            _ec_periods += [(str(y), "") for y in range(_ec_span[0], _ec_span[1] + 1)]
        # 시험 날을 말한 질문('11월 14일이 수능')은 그 날이 든 해(절기년)만 본다 — 후보 기간(향후
        # 12개월)이 다음 해로 넘어가도 다음 해 세운의 주의 신호를 이 시험에 붙이지 않는다. 기준은
        # 첫 일정(시험 날)이다.
        _ec_anchors = intent.time_range.anchor_dates if intent.time_range is not None else []
        if _ec_anchors:
            try:
                _ec_periods = [(
                    _current_luck_month(
                        date.fromisoformat(_ec_anchors[0].date),
                        result.time_correction.timezone
                        if result.time_correction else "Asia/Seoul",
                    ),
                    "",
                )]
            except ValueError:
                pass
        _ec_lines = (
            exam_caution_block(result, _ec_periods)
            if period_v2_config.EXAM_CAUTION_LENS_ENABLED else []
        )
        trailing.extend(_ec_lines)
        _ec_years = sorted(
            {int(lb[:4]) for lb, _gz in _ec_periods if lb[:4].isdigit()} or {today.year}
        )
        # 대운 나이대 줄이 구조 블록에 이미 실렸으면(막연한 시점·평생 창) 되풀이하지 않는다.
        _ec_stage = [
            ln for ln in daewoon_life_stage_lines(
                result, _ec_years[0], _ec_years[-1], only=STUDY_STAGE_IDS,
            )
            if not any(ln in blk for blk in (structural or []))
        ]
        if len(_ec_stage) > 1:  # 머리말만 남으면 싣지 않는다
            trailing.extend(_ec_stage)
        _logger.info(
            "exam_caution_lens lines=%d stage=%d periods=%d thread=%s",
            len(_ec_lines), len(_ec_stage), len(_ec_periods), thread_id,
        )
    # 성사 뒤 번복 주의(2027-01-01 실사례 대조 — 데굴님 "E도 진행해줘") — 직업·학업 질문의 후보 달
    # 가운데 세운 천간 상관이 월운 천간 정관을 극하는 달을 싣는다. 합격 후보 줄의 표지는 그대로 두고
    # 서술 블록으로만 알린다(점수·합격 기류 표지 불변).
    if (
        result is not None
        and period_v2_config.OFFER_REVERSAL_LENS_ENABLED
        and (
            intent.domain in (Domain.CAREER, Domain.EDUCATION)
            or intent.event_key in _OFFER_REVERSAL_EVENT_KEYS
        )
    ):
        _or_lines = offer_reversal_block(
            result, [(c.period, c.ganji) for c in payload.event_candidates],
        )
        trailing.extend(_or_lines)
        _logger.info(
            "offer_reversal_lens lines=%d candidates=%d thread=%s",
            len(_or_lines), len(payload.event_candidates), thread_id,
        )
    # 부동산 거래 질문(2026-12-19 부동산 매매운 영상 대조 — 데굴님 "그래 제안대로 진행할께") —
    # 거래 방향·명의자 안내 지시문과, 인성 운을 바탕으로 본 [부동산 매매 결] 블록을 싣는다. 해는
    # 후보 기간과 질문 기간에서 모으고, 질문이 달·날을 짚었으면 월운 줄을 그 달로 한정한다.
    # 서술 전용(점수·사건 후보 선별 불변). 플래그 OFF 면 둘 다 없다.
    if result is not None and intent.real_estate_deal:
        _re_dir = real_estate_deal_directive(intent.real_estate_deal, question)
        if _re_dir:
            trailing.append(_re_dir)
        _re_labels = [c.period for c in payload.event_candidates]
        _re_span = tr_year_span(intent.time_range)
        if _re_span is not None:
            _re_labels += [str(y) for y in range(_re_span[0], _re_span[1] + 1)]
        _re_years = sorted({y for lb in _re_labels if (y := _re_sewoon_year(lb)) is not None})
        _re_lines = real_estate_deal_block(
            result, _re_years,
            month_labels=_real_estate_month_labels(
                intent.time_range,
                result.time_correction.timezone if result.time_correction else "Asia/Seoul",
            ),
        )
        trailing.extend(_re_lines)
        _logger.info(
            "real_estate_deal_lens side=%s lines=%d years=%s thread=%s",
            intent.real_estate_deal, len(_re_lines), _re_years, thread_id,
        )
    # 충 완화 글자(2026-11-07 충 강의 대조) — 후보 기간 운 지지가 원국 용·희신 글자를 충하면
    # 묶어 주는 글자·시기를 서술 전용으로 싣는다(도메인 무관, 조건 없으면 블록 없음).
    if result is not None:
        trailing.extend(luck_clash_relief_block(
            result, [(c.period, c.ganji) for c in payload.event_candidates],
        ))
    # 지장간 잠복 십성 발현(2026-11-10) — 원국 천간·본기에 없고 중기·여기에만 있는 십성이 후보 기간
    # 운에서 드러나는지(투출·자극) 엔진 판정을 싣는다. 싣는 십성군은 질문 도메인이 정한다
    # (`hidden_latent_activation.domain_groups`), 서술 전용·점수 불변.
    if result is not None:
        trailing.extend(hidden_latent_block(
            result, [(c.period, c.ganji) for c in payload.event_candidates], intent.domain.value,
        ))
    # 상대 외모 지시 대상(2026-10-26) — 구조 블록 안의 지시만으로는 LLM 이 본인 외모를 답했다(실답
    # 재현 d3). 프롬프트 말미에 한 번 더 고정하고, 답변 후 본인 외모 서술 감사(로그 전용)의
    # 표지로 쓴다.
    if _spouse_image_directive:
        trailing.append(PARTNER_APPEARANCE_REFERENT_DIRECTIVE)
    # 관계 대상 질문(2026-10-13) — '누가 제안을 해올까'에 운 십성을 나와의 관계 유형으로 옮긴 근거.
    _agent_lines = _agent_relation_context(
        birth, result, intent, question, list(payload.event_candidates), luck_month,
        thread_id=thread_id, turn_no=state.turn_no if state is not None else None,
        prior_results=list(state.last_results) if state is not None else None,
    )
    if _agent_lines:
        trailing.extend(_agent_lines)
        trailing.append(_AGENT_QUESTION_DIRECTIVE)
    else:
        # 진입 통로(2026-10-22) — 입사·이직 질문의 후보 달 운 십성을 관계 범주로(가족 칸 없음).
        _entry_lines = _entry_channel_context(
            birth, result, intent, question, list(payload.event_candidates),
            thread_id=thread_id, turn_no=state.turn_no if state is not None else None,
        )
        if _entry_lines:
            trailing.extend(_entry_lines)
            trailing.append(_ENTRY_CHANNEL_DIRECTIVE)
    # 두 칸 지시(성사 달·움직이는 달) — 지평 경로를 타지 않은 진입 질문(시점 명시 등)에도 붙인다.
    _entry_window_on = bool(horizon is not None and getattr(horizon, "entry_window", False))
    if _entry_window_directive_needed(
        intent, horizon, is_retro=bool(is_retro), is_structural=bool(is_structural),
    ):
        trailing.append(ENTRY_WINDOW_DIRECTIVE)
        _entry_window_on = True
    _entry_slots_engine: dict = {}
    if _entry_window_on:
        # 예외(2026-10-23): 창 안 후보가 전부 약함·검토월이면 성사 달로 세우지 않게 한다 — direction
        # 모드 전용. trigger 모드(§4-7)는 점수 하한·조건 등급이 배정 지시문에 들어 있어 중복 지시다.
        if resolve_mode() == "direction":
            _weak_note = _entry_window_weak_note(list(payload.event_candidates), intent)
            if _weak_note:
                trailing.append(_weak_note)
        # 엔진 배정(2026-10-24): 성사 달 후보(결과 방향 긍정)와 움직이는(국면) 달 후보를 나눠
        # 내린다 — 같은 사건 키의 국면 후보(압박·부담)가 '최대한 빨리' 질문에서 성사 달로 올라가던
        # 결함 차단.
        _slot_dir, _entry_slots_engine = _entry_slot_block(
            _entry_slot_candidates(payload), intent, question,
            # 언제 될지·언제가 좋은지를 물은 턴은 유력한 달 가운데 조건이 순조인 달을 추천하는
            # 달로 맺게 한다(2027-01-01 — 가능성과 조건을 함께 말한 뒤 추천으로).
            recommend=payload.asked_side in ("event_timing", "favorable"),
        )
        if _slot_dir:
            trailing.append(_slot_dir)
        # 재직 기간 가능성(2026-11-18) — 입사·이직 후보 기간의 세운에 용신 군 글자가 오는 해만
        # 한 줄.
        _tenure = _entry_tenure_line(
            result, list(payload.event_candidates), intent.time_range,
        )
        if _tenure:
            trailing.append(_tenure)
        # 계절로 본 재직 기간 가능성(2026-11-18 데굴님 "그래 그렇게 하자") — 입사·이직 후보 달이
        # 태어난 달(특히 나쁜 구간)·많이 좋은 구간일 때만. 점수·두 칸 배정 불변.
        _season_tenure = _entry_season_tenure_line(result, list(payload.event_candidates))
        if _season_tenure:
            trailing.append(_season_tenure)
        # 승계(2026-10-23): 직전 진입 답의 두 칸을 같은 사건의 시점 후속에 유지시킨다.
        _prior_slots = _prior_entry_slots_directive(
            state, intent, luck_month, is_followup=is_followup_turn,
        )
        if _prior_slots:
            trailing.append(_prior_slots)
    # 첫 판정 재료(2026-10-27) — 질문 사건이 약하고 같은 영역 사건이 강할 때 두 강도를 말미에 고정.
    _fam_verdict = family_verdict_directive(payload)
    if _fam_verdict:
        trailing.append(_fam_verdict)
    # 다른 영역 강신호 한 문장 언급(2026-10-27) — 블록만으로는 실답에서 빠졌다.
    _other_dir = period_other_directive(payload)
    if _other_dir:
        trailing.append(_other_dir)
    # 묻는 쪽에 맞춘 답 구성·추천 시기(2027-01-01) — 엔진이 쪽을 먼저 가르고 그 안에서 가능성
    # 순으로 골랐다는 사실과 답의 순서를 말미에 고정한다. 답의 축이 시기가 아닌 턴(고르기 틀·이어
    # 묻는 턴)에는 싣지 않는다.
    if payload.side_directives and not payload.timeline_optional:
        trailing.extend(payload.side_directives)
    if payload.asked_side:
        _logger.info(
            "asked_side side=%s lines=%d directives=%d candidates=%d thread=%s",
            payload.asked_side, len(payload.side_lines), len(payload.side_directives),
            len(payload.event_candidates), thread_id,
        )
    # 개인 이력 반복 수치 서술(회사명 없음) — 동반 신호에 라벨이 실린 후보가 있을 때만.
    if _personal_repeat_present(list(payload.event_candidates)):
        trailing.append(_PERSONAL_REPEAT_DIRECTIVE)
    # 총운 다변화 P2(2026-07-14) — 조망 서술 계약: 후보 존재 영역만, 집중은 집중으로
    # 명시, 미선정 영역은 '신호 없음' 단정 금지·생략.
    if _overview_mode:
        trailing.append(_OVERVIEW_COVERAGE_DIRECTIVE)
    # P5 — 분석 대상이 목표 연도에 미성년이면 성인 사건 서사를 연령 적합 표현으로 변환.
    # 곁들임 한마디(2026-12-01 말맛 사전, doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §12) — 질문 영역에
    # 맞춰 고른 이 명식의 직설·놀림 재료. 사람됨을 묻는 질문에만 쓰던 장면을 재물·직업·관계 답에도
    # 한두 줄 곁들이게 한다(서술 전용 — 점수·판정 불관여). 건강·이사 질문은 대상이 아니고, 미성년
    # 세션에는 친밀한 자리(intimacy) 줄을 내지 않는다. 줄은 날짜로 돌린다(결정론).
    _minor_dir = _minor_lifestage_directive_text(birth, intent, today)
    # 성향 질문(2026-12-02) — '나는 어떤 사람?'·'성향?' 유형이면 일주의 행동·생각 패턴을 일상
    # 장면에 빗대어 쉽게 풀게 한다(특정 작품에 빗대지 않는다). 패턴 문장 자체는 명식 해석 자료의
    # 일주 블록에 실려 있다.
    if period_v2_config.SCENE_VOCAB_ENABLED and is_self_portrait_question(question):
        trailing.append(SELF_PORTRAIT_DIRECTIVE)
    if result is not None:
        # 십성 속칭(2026-12-10, EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §15) — 질문이 '무관녀·
        # 관다남·식다녀' 같은 말을 쓰면 이 명식의 엔진 값(십성군 가시 글자 수·자리·성별)과 맞춰 본
        # 판정 줄을 싣고, 곁들임 한마디가 그 조건의 줄을 먼저 고르게 한다. 속칭의 성별이 명식의
        # 성별과 다르면 그 말이 가리키는 사람이 달라진다는 것을 판정 줄이 밝힌다(서술 전용).
        _slang = find_slang(question) if period_v2_config.TEN_GOD_SLANG_ENABLED else ()
        trailing.extend(slang_check_lines(result, _slang))
        _aside_topics = topics_for_domain(
            intent.domain.value, with_luck=intent.time_range is not None,
            food=bool(intent.food_question),
            # 몸이 불편하다는 말이 든 질문에는 먹는 버릇 줄을 싣지 않는다 — 도메인 분류가
            # 환경(로컬 분류 모델 유무)에 따라 달라져도 같게 동작하도록 문자열로 막는다.
            body_complaint=is_body_complaint(question),
        )
        if _slang and _aside_topics and not intent.food_question:
            # 속칭은 연애·일·사람됨을 두루 묻는 말이라, 그 조건의 줄이 영역 때문에 빠지지 않게 한다.
            _aside_topics = _aside_topics | SLANG_ASIDE_TOPICS
        trailing.extend(scene_aside_block(
            result,
            _aside_topics,
            minor=_minor_dir is not None, seed=today.toordinal(), today=today,
            focus=focus_words_for(question), focus_when=focus_atoms(_slang),
            # 사용자가 확정한 용신이 있으면 '지금 운의 역할' 줄도 그 역할표로(2026-12-03 검수).
            role_override=_fav_override,
        ))
    if _minor_dir is not None:
        trailing.append(_minor_dir)
    # 선발·배치(selection_allocation) 풀이 보조(2026-07-14 설계, shadow-first) — 군입대·
    # 청약·배정 등 추첨형 질문이면 단계별 성립도 + 무작위성 표현 정책을 주입한다.
    # 기존 후보 산출·점수·실행 경로는 불변(설명 보조 전용). 결론 요구형 후속이면
    # 초점 단계만 요약하도록 위 결론 요약 모드와 자연 결합된다.
    _sel_q = detect_selection_query(
        question, prior_text=prior_answer if is_followup_turn else None
    )
    if _sel_q is not None:
        from saju_engines.selection_allocation import (
            analyze_selection_allocation,
            format_selection_reading_block,
            rank_timing_windows,
        )

        _sel_reading = analyze_selection_allocation(
            result, domain=_sel_q.domain, focus_stage=_sel_q.stage,
            objective_odds=_sel_q.odds,
        )
        # 상대 유리 창(잔여 ③) — 향후 12개월 월운의 초점 단계 신호 유입 스윕.
        # 결과 보장 아님(relative_timing_comparison 허용 범위) — 실패 시 무창.
        try:
            _sel_months = [
                lp for lp in (
                    _luck_months_for_label(birth, luck_month)
                    + luck_months(birth, _luck_year_for_label(luck_month) + 1)
                )
                if lp.label >= luck_month
            ][:12]
            _sel_windows = rank_timing_windows(_sel_months, _sel_q.stage)
        except ValueError:
            _sel_windows = []
        _sel_block = format_selection_reading_block(_sel_reading, _sel_windows)
        if _sel_q.waitlist_focus:
            _sel_block += (
                " 사용자가 대기·재지원 시나리오를 물었으므로 대기 순번 전환과 다음 "
                "회차 흐름을 중심에 두고 답하라."
            )
        trailing.append(_sel_block)
    # 성향 반박('풀이에는 그렇다는데 나는 아니다') — 수용·정적 vs 작동 재해석·확인 질문
    # (상담 사례 파생 P0-7 — 상담사가 회피하던 지점을 명시 규칙화).
    if _is_trait_mismatch(question):
        trailing.append(TRAIT_FEEDBACK_DIRECTIVE)
    # 선택형(비교·의사결정) 질문 — 결론(권고 방향) 선제시 후 근거(상담 사례 파생 P0-1).
    if intent.query_type in (QueryType.COMPARISON, QueryType.DECISION_SUPPORT):
        trailing.append(CONCLUSION_FIRST_DIRECTIVE)
    # 반복 행동 패턴 자기 질문('왜 항상 이렇게 하나') — 3층 분리 + 관리 프레임(2026-09-06).
    # 파서가 Q8로 보낸 원국 질문 중 반복 표지가 있는 경우에만 — 일반 성격 질문에는 붙지 않는다.
    is_behavior_pattern = (
        intent.query_type is QueryType.CHART_ANALYSIS
        and BEHAVIOR_PATTERN_RE.search(question) is not None
    )
    if is_behavior_pattern:
        trailing.append(BEHAVIOR_PATTERN_DIRECTIVE)
    # 실행·게으름 자기 질문(2026-12-26) — 느려지는 단계와 까닭(타고난 구조인지 지금 운인지)으로
    # 답하는 틀. [실행 흐름] 블록이 실린 답에만 붙인다.
    if _ef_asked and result is not None:
        trailing.append(EXECUTION_FLOW_DIRECTIVE)
    # 중립 과거 행동 회고('그때 왜 그랬을까') — 운=배경 신호, 인과 확정 금지(2026-09-06).
    # 실패어형('왜 안 됐지')은 counterfactual_context가 담당하므로 중립형에만 붙인다.
    if (
        intent.query_type is QueryType.EVENT_EXPLANATION
        and NEUTRAL_PAST_EXPLANATION_RE.search(question) is not None
    ):
        trailing.append(RETRO_BEHAVIOR_DIRECTIVE)
    # 개운/보완 질문 — 결핍·기신은 극복 아니라 관리 프레임(상담 사례 파생 P0-4).
    if intent.query_type is QueryType.REMEDY or is_behavior_pattern or intent.chart_caution:
        trailing.append(MANAGE_NOT_OVERCOME_DIRECTIVE)
    # 음식·끼니 질문(오행 생활화 승격, 2026-10-28) — 답 형태를 말미에 고정한다. 중간 블록의 음식
    # 지침만으로는 '그 날의 길흉·행동을 풀 것' 같은 일운 지시에 밀려 총운으로 새기 쉽다(실로그).
    if intent.food_question and intent.query_type is QueryType.REMEDY:
        trailing.append(YONGSIN_FOOD_CLOSING_DIRECTIVE)
    # 행동 가부 질문(질문 이해 층 보정, 2026-10-28 A안) — 새 명리 규칙 없이 그날 일운 길흉으로
    # 가부를 짧게 판정하라는 답 형태 지시만 말미에 고정한다.
    if intent.activity_question and intent.query_type is QueryType.REMEDY:
        trailing.append(
            ACTIVITY_JUDGMENT_DIRECTIVE.format(topic=intent.activity_topic or "그 행동")
        )
    # 오행 과다 개운(2026-10-27) — 개운·명식 주의점 질문에만. 과다 판정은 엔진(excessive_elements),
    # 문구는 remedy_action_map.json element_excess_actions 에서 고르기만 한다(서술 전용).
    if (intent.query_type is QueryType.REMEDY or intent.chart_caution) and (
        result.force_analysis is not None
    ):
        _excess_block = remedy_action_lines(
            [], load_remedy_action_map(_DICTS),
            excess_elements=list(result.force_analysis.five_elements.excessive_elements),
        )
        if _excess_block:
            trailing.append("\n".join(_excess_block))
    if intent.chart_caution:  # 명식 범위 주의점 — 시점 사건이 아니라 원국 약점 축(2026-09-17)
        trailing.append(_CHART_CAUTION_DIRECTIVE)
    # 규범 당위형 질문('결혼 꼭 해야 하나') — 사회적 정답 강요 차단(상담 사례 파생 P0-3).
    if _is_normative_question(question):
        trailing.append(NON_NORMATIVE_REASSURANCE_DIRECTIVE)
    # 제안 이어보기 — '그래 봐줘' 류 수락, 또는 슬롯 답변('2026년')처럼 후속으로 판정된 턴이면
    # 직전 답변의 제안을 그대로 이어 답하게 한다(수락어 없는 슬롯 답변도 제안과 연결 — 2026-07-01
    # 데굴님 지적: '어느 해의 월별 흐름?' 뒤 '2026년'이 제안 맥락을 잃던 결함).
    # 방향 질문은 직전 되물음의 답이 아니다 — 되물음 답변/이어보기 지시문을 붙이지 않는다
    # (docs/19 §7 P0-b: '직전 주제를 그대로 이어 풀어라'가 수면 방향 질문을 공부 흐름으로 끌고 감).
    _is_direction_q = bool(intent.direction_question or intent.direction_purpose)
    # 이의 턴과 요청·질문형 발화('다른 색을 추천해줘', '녹색을 추가해도 돼?')는 직전 되물음의 '답'이
    # 아니다(2026-10-01 실로그: 이 지시가 붙어 LLM이 사용자의 이의·요청을 자기 질문의 답으로 소비).
    _not_offer_answer = _is_challenge_turn or is_recheck or (
        _is_request_or_question(question)
        and not is_affirm_continue(question)  # '그래 봐줘'는 수락 — 이어보기 지시 유지
        and not AFFIRMATION_RE.fullmatch(question.strip())
    )
    if prior_answer and not _is_direction_q and not _not_offer_answer and (
        is_affirm_continue(question) or is_followup_turn
    ):
        _offer = _extract_offer(prior_answer)
        if _offer:
            # 되물음 답변과 제안 수락을 구분한다(2026-08-04) — 질문형 마감에 내용으로
            # 답한 턴에 수락용 문구를 쓰면 사용자의 답이 버려진다. 수락어('그래/봐줘')로
            # 받은 경우는 질문형이어도 기존 이어보기 지시가 맞다.
            _accepted = is_affirm_continue(question) or AFFIRMATION_RE.fullmatch(
                question.strip()
            )
            _directive = (
                _OFFER_ANSWER_DIRECTIVE
                if _offer_is_question(_offer) and not _accepted
                else _OFFER_CONTINUE_DIRECTIVE
            )
            trailing.append(_directive.format(offer=_offer))
    # 스레드 내 서두 반복 금지 — 직전 답변이 있으면 그 첫 문장을 제시해 같은 패턴 서두를
    # 차단한다(2026-07-06 테스터: 한 스레드 안에서도 비슷한 형태의 답변 반복).
    if prior_answer:
        _prev_opening = first_sentence(prior_answer)
        if _prev_opening:
            trailing.append(_THREAD_OPENING_BAN.format(opening=_prev_opening))
    if prior_answer or is_followup_turn:  # 후속 턴이면 직전 답이 저장되지 않았어도(dry-run) 적용
        trailing.append(_THREAD_ATTRIBUTION_RULE)
    # 분야 분류기가 분야를 읽은 턴(2026-12-28) — 읽은 분야와 직전 질문 한 줄을 알려, 짧은 이어 묻기
    # ('블로그는?')에도 무엇을 묻는지 놓치지 않게 한다.
    if _qf_domain_applied:
        _domain_read = domain_read_directive(intent.domain, _prev_question_text)
        if _domain_read:
            trailing.append(_domain_read)
    # 사용자 확정 용신 적용 안내 — 확정 5역할을 길흉 기준으로, 엔진 최초 도출은 기본값으로 병기.
    if _confirmed_yongsin is not None:
        from saju_engines.event_scoring import confirmed_yongsin_note

        _yongsin_note = confirmed_yongsin_note(result, _confirmed_yongsin)
        if _yongsin_note:
            trailing.append(_yongsin_note)
    # 캘리브레이션 표현 조정 힌트(CAL-P0 trait 반박 + CAL-P1 pair 매트릭스) — 저장된 검증
    # 응답이 있으면 서술 방식만 조정(판정·점수 불변, 처방 금지 조항 내장). 실패=무주입.
    trailing.extend(fetch_calibration_expression_hints(subject_id))
    # 특정 날짜 질문 — 그 날(들)의 일운(중심) + 절기월(양력 달 오답 방지)을 사실로 주입한다.
    # 질문의 명시 날짜(다중 포함)를 모두 잡고, 없으면 시점이 단일 날짜일 때 그 날을 쓴다.
    _tz = result.time_correction.timezone if result.time_correction else "Asia/Seoul"
    _ref_year = (
        int(intent.time_range.start[:4])
        if intent.time_range is not None
        and intent.time_range.start
        and intent.time_range.start[:4].isdigit()
        else today.year
    )
    _tr = intent.time_range
    # 시점 창이 날 단위(복수 명시 일자·짧은 일 범위·단일 하루)를 말하면 그것이 질문한 날(들)이다
    # (2026-10-02 — "10월 7일과 9일"에서 본문 추출이 7일만 잡아 9일이 빠지던 결함). 창이 날 단위가
    # 아닐 때만 본문의 명시 날짜를 쓴다(예전 경로 유지).
    # 긴 일 범위는 빈 리스트(일별 흐름 블록 담당).
    # 단일 하루 판정은 예전 가드 그대로다(2026-07-17: offset 창·기간 창·월 granularity 제외).
    _tr_targets = _tr_day_targets(_tr)
    # 근사 날짜('2월 12일 정도')는 달 단위 창 + 날짜 앵커다 — 본문의 날짜를 '질문한 날'로 다시
    # 뽑아 그 날 일진 중심 지시를 붙이지 않는다(2026-11-21).
    _approx_anchor = _is_approx_date_anchor(_tr)
    _date_targets = (
        [] if _approx_anchor
        else _tr_targets if _tr_targets is not None
        else _explicit_dates(question, _ref_year)
    )
    if _approx_anchor and _tr is not None and _tr.anchor_dates[0].label in question:
        _ap_note = _approx_date_note(birth, _tr.anchor_dates[0], _tz)
        if _ap_note:
            trailing.append(_ap_note)
    elif _date_targets:
        _df_note = _date_day_fortune_note(
            birth, _date_targets, _tz, pass_labels=_pass_date_labels(intent, question),
        )
        if _df_note:
            trailing.append(_df_note)
    elif (
        _tr is not None and _tr.anchor_dates
        # 이번 질문이 그 앵커를 직접 말할 때만 — 승계된 시점 창의 앵커가 다음 턴('내 사주 주의점')
        # 까지 따라와 일운 창이 새던 누수 차단.
        and any(a.label in question for a in _tr.anchor_dates)
    ):
        # 명절·일정 앵커('추석 전/후') — 앵커 전후 일운 창을 엔진 사실로 주입해 일 단위로 답하게
        # 한다(2026-09-17 실로그: 추석이 파싱되지 않아 월운으로 얼버무리고 질문을 회피).
        _an_note = _anchor_window_day_note(birth, _tr.anchor_dates[0], today, _tz)
        if _an_note:
            trailing.append(_an_note)
    # 상황 제약 — 비정직원이면서 직장운(재직 전제 사건) 맥락이면 '취업'을 함께 짚게 하고,
    # 그 외(이사 등 비career 맥락)에서 무직 키워드가 잡히면 기존 '이직→이사' 분기를 적용한다.
    if nonregular and (career_presupposed or intent.domain is Domain.CAREER):
        trailing.append(_CAREER_NONREGULAR_DIRECTIVE)
    elif any(k in question for k in _UNEMPLOYED_KEYS):
        trailing.append(_UNEMPLOYED_DIRECTIVE)
    # 이사 목적지 명시 질문(_relo_dest, 위에서 산출)은 10년 타임라인 강제(year digest)를 적용하지
    # 않고 지역오행·방위 중심 우선 지시로 대체한다(2026-06-25). vague_future는 relo_decided면 이미
    # False라 아래 분기는 자연히 스킵된다.
    # 응답 형식 — 막연한 시점이면 10년 연(세운) digest+연도 지정 유도, 기간 없는 '달/날짜'
    # 입도 질문이면 12개월 월별 흐름에서 달 단위로(연 나열 금지 — 2026-07-03), 그 외 사건형
    # 연 질문은 12개월 나열 대신 연간 요약+핵심 달로.
    if lifetime_scan and _lt_hi_y and _past_scan and not _relo_dest:
        # 과거 확인 질문 — 지난 구간에서 강한 해 두세 개만 짚는 틀(2026-12-07).
        trailing.append(_past_verify_scan_directive(_lt_lo_y, _lt_hi_y))
    elif lifetime_scan and _lt_hi_y and not _relo_dest:
        # 전 생애/단계 스캔 — 대운 배경 위 후보 연도 서술 + 과거/미래 분리 + 100세 안내.
        assert _life_stage is not None  # lifetime_scan=True가 보장(타입 좁히기)
        _lo_age_d, _hi_age_d = LIFE_STAGE_AGE_RANGES[_life_stage]
        trailing.append(
            _lifetime_directive(
                _life_stage, _lt_lo_y, _lt_hi_y, today.year, _lo_age_d, _hi_age_d
            )
        )
    elif vague_future and not _relo_dest:
        # 지평 정책이 잡힌 질문은 10년 digest 대신 지평 강제 지시(밖 서술 금지 + 한 줄 안내).
        if horizon is not None:
            # 고르기 틀·이어 묻는 턴은 답의 축이 시기가 아니다 — '월 단위 흐름에 집중' 문장을 뺀다.
            trailing.append(horizon_directive(
                horizon, timeline=not (_pick_asked or _continue_asked),
            ))
        elif _dw_unit is not None:
            trailing.append(_DAEWOON_UNIT_DIRECTIVE_TMPL.format(
                label=_dw_unit[2], lo=_dw_unit[0], hi=_dw_unit[1],
            ))
            # 시점어 없이 대운을 물었을 때(2026-12-02 데굴님 결정 2) — 지금 대운을 풀고 다음 대운은
            # 한 문장만. 다음 대운의 간지·연도는 대운표 값을 그대로 싣는다.
            if intent.daewoon_default:
                _next_dw = _next_daewoon_note(result)
                if _next_dw:
                    trailing.append(_next_dw)
        else:
            trailing.append(_YEAR_DIGEST_DIRECTIVE)
    elif gran_no_period and not _relo_dest:
        trailing.append(_MONTH_PICK_DIRECTIVE if timing_gran == "month" else _DAY_PICK_DIRECTIVE)
    elif overview is not None and event_monthly and not monthly_explicit:
        trailing.append(_KEY_MONTHS_DIRECTIVE)
    # 대운·장기 인생 흐름 질문 — 대운을 '환경/공간감(플랫폼)이 닥쳐오는 흐름·이 대운이 나에게
    # 맞느냐'로 서술하고 교체기 체감 신호도 함께(리포트 대운 섹션과 공용 관점, 2026-06-23 확장).
    # 지평 정책 질문 중 대운 배경이 필요한 건 구조 결정형(natal_fit)뿐 — 즉시형·전망형에
    # 대운 프레이밍을 붙이면 다시 장기 서술로 흐른다(2026-07-09 지평 정책).
    # 대운 변화 질문 두 꼴(2026-12-11 대운 변화 강의 대조) — '좋은 운이라는데 왜 힘든가'와 '운이
    # 바뀌는 신호인가·그때 무엇을 하나'. 뒤의 것은 시점을 말하지 않아 대운 단위로 잡혔을 때만 본다
    # ('내년에 운이 바뀌나요'는 내년 풀이 그대로). 회고·설명 요청 턴은 대상이 아니다.
    _good_luck_hard = (
        is_good_luck_hard_question(question)
        and not is_retro and intent.dialogue_act != "explain_request"
    )
    _luck_shift_q = (
        is_luck_shift_question(question) and intent.time_scope is TimeScope.DAEWOON_UNIT
        and not is_retro and intent.dialogue_act != "explain_request"
    )
    # '겪은 일이 대운 때문인가'(2026-12-11) — 회고 여부와 무관하게 지금 대운 위치를 싣는다.
    _daewoon_cause_q = (
        is_daewoon_cause_question(question) and intent.dialogue_act != "explain_request"
    )
    _wants_daewoon_frame = (
        _is_daewoon_question(intent, question)
        or lifetime_scan  # 전 생애/단계 스캔 — 단계 어휘(말년 등)는 _DAEWOON_KEYS에 없다
        or (vague_future and (horizon is None or horizon.natal_fit))
        or _good_luck_hard
        or _luck_shift_q
        or _daewoon_cause_q
    )
    # 반사실 컨텍스트(2026-07-21 데굴님 확정) — '왜 늦어/왜 안 됐지/했다면 어땠을까' 류를
    # 도메인 범용으로 처리. fail-closed: 기간·근거 미확정이면 제한 지시만(체리피킹·자동
    # 보호 서사 차단), 성립 시 부담·지원·회복 증거를 서술 전용으로 주입(점수·판정 불변).
    _cf_lines = counterfactual_lines(build_counterfactual_context(
        question, intent, result, today,
        prior_time_scope=state.active_time_scope if state is not None else None,
        life_events=_sig,
    ))
    if _cf_lines:
        trailing.extend(_cf_lines)
    if _wants_daewoon_frame and not _relo_dest:
        trailing.append(DAEWOON_FRAMING_DIRECTIVE)
        # 발현 진행 예외 모드(2026-07-21) — 기본 그라데이션(계기→현실화)을 뒤집는 대운만
        # 주입(서술 전용, 점수·판정 불변). 예외 없으면 빈 목록(디렉티브 기본 prior로 충분).
        if result.luck_cycles is not None and result.pillars is not None:
            # 질문 기간에 걸친 대운만 싣는다(2026-12-31) — 전 생애 질문은 대운표 전체.
            trailing.extend(daewoon_progression_lines(resolve_all_daewoon_progressions(
                _progression_scope_items(
                    result, today, intent, lifetime=lifetime_scan, unit_window=_dw_unit,
                ),
                result.pillars,
            )))
        trailing.append(DAEWOON_TRANSITION_SIGNALS_DIRECTIVE)
        # 대운이 바뀌는 때 읽는 법(2026-12-11) — 대운수 나이에 딱 맞춰 바뀌지 않음·힘든 일을
        # 좋아질 신호로 포장하지 않음.
        trailing.append(DAEWOON_SHIFT_READING_DIRECTIVE)
        if _good_luck_hard or _luck_shift_q:
            # 지금 대운의 역할과 앞·다음 교운까지의 거리(엔진 값) — 답의 첫 문단 근거.
            trailing.extend(daewoon_position_lines(result, today))
            # 구조 블록에 교운 방향 줄이 실리지 않은 경로(시점 없는 직업 질문 등)면 올해 기준으로
            # 한 번 싣는다.
            if not any(ln.startswith("[교운 방향") for ln in (structural or [])):
                trailing.extend(daewoon_turn_lines(result, today.year, today.year))
            trailing.append(
                GOOD_LUCK_HARD_DIRECTIVE if _good_luck_hard else LUCK_SHIFT_QUESTION_DIRECTIVE
            )
        elif _daewoon_cause_q:
            # 지금 대운의 역할·교운일까지의 거리, 사용자가 알린 일의 시점이 있으면 그 시점과
            # 교운일의 거리(엔진 값) — 날짜 차이를 LLM 이 셈하지 않게 한다.
            _pos_lines = daewoon_position_lines(result, today)
            if _pos_lines:
                _sep_fact = next(
                    (
                        f for f in reversed(state.user_facts if state is not None else [])
                        if f.key == "job_separation" and f.status == "confirmed"
                        and f.stated_date
                    ),
                    None,
                )
                if _sep_fact is not None and _sep_fact.stated_date:
                    _dist = reported_event_distance_line(result, _sep_fact.stated_date)
                    if _dist:
                        _pos_lines.append(_dist)
                trailing.extend(_pos_lines)
                trailing.append(DAEWOON_CAUSE_DIRECTIVE)
        # 운 품질 → 의사결정 태도 번역(좋은 시기=직감 실행, 불안정=점검·내실 — 사례 P0-5).
        trailing.append(DECISION_ATTITUDE_DIRECTIVE)
        # 운의 체감을 원인→결과로(2026-11-28) — 등급은 그대로, 느껴지는 모습만 인과 순서로.
        trailing.append(LUCK_FELT_CHAIN_DIRECTIVE)
    # 기간×과업 점검(2026-07-22 테스터 요청 형식) — 명시 창 + 과업 명사 + 점검 질문이면
    # 과업별 소제목 구조 강제. 과업은 질문과 사실 원장(planned_task/remaining 인용) 양쪽에서
    # 수집한다(이전 턴에 밝힌 과업도 포함).
    _fact_task_text = " ".join(
        f.quote for f in (state.user_facts if state is not None else [])
        if f.key in ("planned_task", "remaining")
    )
    _task_scan = f"{question} {_fact_task_text}"
    _tasks_found = [t for t in _TASK_NOUNS if t in _task_scan]
    _month_span = _MONTH_SPAN_RE.search(question)
    _task_check = bool(
        _tasks_found
        and _RISK_CHECK_RE.search(question)
        and (
            _month_span  # 질문에 월 구간 명시 — 파싱이 단일일(확정일)로 잡혀도 우선
            or (
                intent.time_range is not None
                and intent.time_range.start
                and not _is_single_day(intent)
            )
        )
    )
    if _task_check:
        if _month_span:
            _g = [x for x in _month_span.groups() if x]
            _start_lbl, _end_lbl = f"{_g[0]}월", f"{_g[1]}월"
        else:
            assert intent.time_range is not None
            _start_lbl = intent.time_range.start or ""
            _end_lbl = intent.time_range.end or _start_lbl
        trailing.append(_TASK_RISK_CHECK_DIRECTIVE.format(
            start=_start_lbl, end=_end_lbl, tasks="·".join(_tasks_found),
        ))
        # 절차 지식팩(L1/L2) 가산 — 점검을 실제 단계·의존관계·실패 형태에 연결(2026-07-22
        # 승인 문서 §5·§8). 팩 없으면 생략(운 신호만으로 점검 — 기존 동작).
        _pack = detect_task_pack(_task_scan)
        if _pack is not None:
            trailing.append(procedure_reference_block(_pack))
    # 여러 달 기간 질문 — 운에서 서는 구조(와, 신살을 물으면 그 달의 운 신살)를 싣는다(2026-11-13).
    if not plan.per_subject:
        _win_block = _window_structure_block(
            birth, payload.monthly_overview, question, intent.time_range, today,
            domain=intent.domain.value,
            event_key=intent.event_key.value if intent.event_key is not None else None,
            favorability=_fav_override,
        )
        if _win_block:
            trailing.append(_win_block)
    # 대운 활동 방향(2026-12-17) — 시점이 있는 질문(달·해·기간)과 대운 질문에 대운 배경을 싣는다.
    # 구조 블록에 이미 실렸으면(막연한 앞날·평생 창) 다시 싣지 않는다. 세운 줄은 '앞으로 10년'
    # (올해 포함 11해)까지 싣는다 — 그보다 긴 창은 대운 줄만.
    if not plan.per_subject and not any(
        ln.startswith(_STAGE_MOTION_HEADER) for ln in [*(structural or []), *trailing]
    ):
        _motion_window = _stage_motion_window(intent.time_range, today, _wants_daewoon_frame)
        if _motion_window is not None:
            trailing.extend(
                daewoon_motion_lines(
                    result, *_motion_window, max_years=MOTION_BLOCK_DIGEST_YEARS,
                )
            )
    # 특정일 질문 — 당일 중심·기간 서술 최소화·데이터 밖 간지 계산 금지(2026-07-22).
    # 과업 점검이 발동했으면 생략 — 질문의 실창은 과업 기간이지 확정일 당일이 아니다.
    if (
        not _task_check
        and _is_single_day(intent)
        and intent.time_range is not None
        and intent.time_range.start
    ):
        _d0_iso = intent.time_range.start[:10]
        _sm_note = ""
        try:
            _tz0 = result.time_correction.timezone if result.time_correction else "Asia/Seoul"
            _d0 = date.fromisoformat(_d0_iso)
            _sm_label = _current_luck_month(_d0, _tz0)
            # 절기월이 양력 달과 어긋나는 날만 앵커 주입(예: 7/4 → 甲午월=2026-06).
            if _sm_label != _d0_iso[:7]:
                _sm_ganji = next(
                    (
                        pl.ganji
                        for pl in _luck_months_for_label(birth, _sm_label)
                        if pl.label == _sm_label
                    ),
                    None,
                )
                if _sm_ganji:
                    _sm_note = _SINGLE_DAY_SOLAR_MONTH_NOTE.format(
                        ganji=_sm_ganji, label=_sm_label, cal_month=int(_d0_iso[5:7]),
                    )
        except Exception:  # noqa: BLE001 — 앵커 산출 실패가 특정일 지시 자체를 막지 않도록
            _sm_note = ""
        _d0_day = date.fromisoformat(_d0_iso)
        trailing.append(
            _SINGLE_DAY_FOCUS_DIRECTIVE.format(
                date=_d0_iso,
                relative=_relative_day_label(_d0_day, today),
                focus=_SINGLE_DAY_FOCUS_PAST if _d0_day < today else _SINGLE_DAY_FOCUS_AHEAD,
                solar_month_note=_sm_note,
            )
        )
    elif not _task_check and _multi_day_focus_dates(intent):
        # 복수 명시 일자·짧은 일 범위 — 날짜별 동일 깊이 + 비교 결론(2026-10-02).
        _focus_days = _multi_day_focus_dates(intent)
        trailing.append(
            _MULTI_DAY_FOCUS_DIRECTIVE.format(
                dates=", ".join(
                    f"{d.isoformat()} = 기준 시점 대비 {_relative_day_label(d, today)}"
                    for d in _focus_days
                )
            )
            + (_MULTI_DAY_PAST_NOTE if all(d < today for d in _focus_days) else "")
        )
    # 구설 질문 — 소재(원인)와 갈등 당사자 구분 강제(2026-08-11). 원인 절이 추출된
    # 경우에만 주입 — 무원인 구설 질문("구설수 있을까?")은 기존 서술 그대로.
    _gossip_cause = _gossip_cause_clause(question)
    if _gossip_cause is not None:
        trailing.append(_GOSSIP_TOPIC_FRAME_DIRECTIVE.format(cause=_gossip_cause))
    # 이사 질문 — 십성(유형)과 용신/기신(길흉)을 분리해 답하도록 강제(2026-06-18).
    if _is_relocation_intent(intent):
        trailing.append(_RELOCATION_REASON_DIRECTIVE)
        # 부부 공동 이사(배우자 pairwise 명식 블록 확보 시) — 본인/배우자 각각이 세대주인
        # 두 갈래 분리 풀이 강제(2026-07-22 데굴님 지시). 블록이 없으면(birth 미확보 등)
        # 미주입 — 근거 없는 배우자 서술을 만들지 않는다(fail-closed).
        if (
            relationship_context is not None
            and relationship_context.mode == "pairwise"
            and relationship_context.relation_type == "spouse"
            and subject_blocks
        ):
            _comp_label = next(
                (b.label for b in subject_blocks if not b.is_primary), None
            ) or (partner_label or "배우자")
            trailing.append(_RELOCATION_HOJU_SPLIT_DIRECTIVE.format(
                self_label=subject_label or "본인", companion_label=_comp_label,
            ))
    # 목적지 명시 이사 — 답의 중심을 지역오행·이동 방위 적합에 두게 한다(2026-06-25).
    if _relo_dest:
        trailing.append(_RELOCATION_DESTINATION_DIRECTIVE)
    # 생활형 횡재(로또·연금복권·소액 주식) — 흐름·시기·태도를 자유롭게 풀게 한다(번호·종목픽·
    # 당첨단정 거부는 유지). CLAUDE.md 절대원칙 8 개정(2026-06-20 데굴님 승인).
    if _is_lifestyle_windfall(intent, question):
        trailing.append(_LIFESTYLE_WINDFALL_DIRECTIVE)
    _lotto_round = _lotto_round_directive(intent, question, today, payload.date_selection)
    if _lotto_round:
        trailing.append(_lotto_round)
    # 투자·자산 운용(주식 장기 투자 등) — 횡재 프레임을 막고 재물 운용 축으로 고정, 하드 가드 유지
    # (2026-09-01 실로그: 장기 투자 질문이 '오늘 복권' 답으로 흘렀다). 횡재와 상호 배타.
    elif _is_investment_flow(intent, question):
        trailing.append(_INVESTMENT_FLOW_DIRECTIVE)
        # 투자 매수 시점 참고(2026-11-18 데굴님 — 전문가 의견, 조언 전용): 앞으로 12개 절기월 중
        # 월운 천간 癸·甲인 달. 점수·후보 불변, 하드 가드는 위 지시문이 그대로 건다.
        if period_v2_config.INVEST_MONTH_ADVICE_ENABLED:
            trailing += _investment_month_advice(birth, today)
    # 부동산 매수·장만 질문(계약·이사 경로)에도 같은 조언 줄을 붙인다(2026-11-18 데굴님 "그래").
    # 투자 턴에서 이미 붙었으면 다시 붙이지 않는다.
    if (
        period_v2_config.INVEST_MONTH_ADVICE_ENABLED
        and _is_real_estate_purchase_question(question)
        and not any(ln.startswith(_INVEST_ADVICE_HEADER) for ln in trailing)
    ):
        trailing += _investment_month_advice(birth, today)
    # 직업 분야·직종·적성 질문 — 답의 축을 시점이 아니라 원국 십성 기능에 고정(2026-09-10).
    # AI 활용 질문·직업 변동 고민 질문의 답의 틀(2026-12-28) — 블록이 실린 답에만 붙인다.
    if _ai_asked and _glyph_lines:
        trailing.append(AI_TOOL_DIRECTIVE)
    # 그 일 안에서 무엇을 고를지 물은 꼴("어떤 유튜브를 하면 좋을까")은 고르기 틀이 답의 틀이다 —
    # '첫 문단은 판정'과 '첫 문단에서 후보를 이름으로'를 한 입력에 같이 싣지 않는다.
    if _venture_asked and not _pick_asked:
        trailing.append(VENTURE_DIRECTIVE)
    if _phase_asked and _phase_lines:
        trailing.append(CAREER_PHASE_DIRECTIVE)
    if intent.career_field:
        trailing.append(_CAREER_FIELD_DIRECTIVE)
    else:
        # 고르기·해낼 수 있나 질문 — 첫 문단을 판단으로 열고 달 이야기는 뒤 문단으로(분야 질문은 위
        # 지시문이 이미 답의 축을 원국에 둔다).
        _frame_dir = frame_directive(_answer_frame)
        if _frame_dir:
            trailing.append(_frame_dir)
    # 상담 화법(2026-12-01) — 바라는 답과 판정이 다를 때·옆자리 제안·부딪친 이야기. 문자열 표지로
    # 붙이며 판정은 건드리지 않는다. 회고·설명 요청 턴은 대상이 아니다.
    # 본인 명식 하나만 실린 턴인가 — 즉석 상대(partner_birth)·등록 동반자 블록·동반자 기준 교체가
    # 모두 없을 때만 참.
    _alone_turn = partner_birth is None and not subject_blocks and _swapped_primary is None
    if (
        period_v2_config.COUNSEL_FRAME_ENABLED
        and not is_retro and intent.dialogue_act != "explain_request"
    ):
        trailing.extend(counsel_style_directives(
            question, domain=intent.domain.value, frame=_answer_frame,
            career_field=bool(intent.career_field),
            # 남의 성향을 물었는데 그 사람 명식이 없을 때만(동반자가 붙은 턴은 두 명식을 함께 본다).
            # 등록 동반자는 `partner_birth` 가 아니라 `subject_blocks`(쌍·비교·순위·함께 보기)나
            # 기준 명식 교체(`_swapped_primary`, 동반자 전용)로 들어온다 — 2026-12-03 검수 전에는
            # 이 둘을 보지 않아 동반자 명식이 실린 턴에도 '그분 명식이 없다'가 붙었다.
            other_person=(
                _alone_turn and is_other_person_trait_question(question)
            ),
            # 신강·신약 화법(2026-12-03 8차 S6) — 말하는 방식만, 판정 불변. 동반자와 함께 보는 턴·
            # 동반자 명식이 기준인 턴은 답의 주인공이 본인 하나가 아니라 붙이지 않는다.
            strength_side=(
                strength_side_of(result) if result is not None and _alone_turn else None
            ),
        ))
    # 사고수 — 사고·안전 위험 질문이면 해석 축(이동·문서·통제력·외부유입)과 단정 금지
    # 프레임을 고정한다(2026-07-23 데굴님 제공 자료 증류). 파서가 HEALTH로 흡수하므로
    # 후보·위험 신호는 건강·안전 축으로 이미 필터돼 들어온다.
    if _is_accident_risk_question(question):
        trailing.append(_ACCIDENT_RISK_DIRECTIVE)
    # 예전 코드 표기(F-n)의 뜻·근거 질문 — 코드 풀이 + 건강 블록 강한 주의 줄 [근거]로만 답하게
    # 고정(2026-10-10, 2026-12-07 직접 표기 전환).
    if _is_severe_code_question(question):
        trailing.append(_severe_code_evidence_directive())
    # 인연·만남 시기 — 만남은 '택일'이 아니므로 약한/기신 달을 선택지로 끌어와 무르지 말고,
    # 가장 유리한 시기 하나(연·반기·계절)로. 만날 장소·경로는 사주로 단정 불가(과도한 구체화 금지).
    # 단 사용자가 '달'을 명시하면 '연·계절로 제시' 지시가 질문 입도와 충돌하므로(실사례 오답의
    # 한 축, 2026-07-03) 월 단위 변형을 쓴다 — 비택일·장소 단정 금지 원칙은 유지.
    # 부부 문제 질문(이혼·배우자 외도·폭력·떨어져 지냄·소통 고민)은 만남 시기를 묻지 않는다 —
    # '가장 유리한 시기 하나만'·'불리한 시기는 언급하지 않는다'가 이혼 시기 답과
    # 부딪친다(2026-12-18 dry-run 실측).
    _marital_issue = (
        period_v2_config.MARITAL_COUNSEL_ENABLED and is_marital_issue_question(question)
    )
    if (
        _is_relationship_context(intent, question) and not non_romantic_frame
        and not _marital_issue
    ):
        trailing.append(
            _MEETING_TIMING_MONTH_DIRECTIVE if timing_gran == "month" else _MEETING_TIMING_DIRECTIVE
        )
        # 인연 시기 질문 — 때가 와도 움직여야 결과가 붙는다(결혼운 모음집 4편). 기혼 프로필에는
        # 붙이지 않는다(밖의 인연을 권하는 말이 된다).
        if (
            period_v2_config.MARITAL_COUNSEL_ENABLED
            and relationship_status != "married" and is_meeting_when_question(question)
        ):
            trailing.append(MEETING_ACTIVE_DIRECTIVE)
    # 비연애 관계 프레임 지시(2026-10-14) — pairwise 는 구조 블록이 생략되므로 여기서 붙인다.
    # 등록 관계가 어머니면 "박여사와의 관계"처럼 호칭으로 물어도 부모·자식 프레임이다(데굴님 지시).
    if non_romantic_frame and _relation_frame is not None:
        trailing.append(
            non_romantic_frame_directive(
                _relation_frame, _frame_companion.label if _frame_companion else "상대",
            )
        )
    # 인연 출처 — '주변 사람 vs 새로운 사람' 질문이면 합·도화=가까운 / 충·역마=새 인연 근거(비단정).
    if _is_partner_source_question(question):
        trailing.append(PARTNER_SOURCE_DIRECTIVE)
    # 큰 결정(결혼·이혼) 타이밍 — P0-3: 보류/검토 분기를 엔진 판정(payload 근거)으로 결정.
    if _is_big_decision(intent, question):
        # 결혼 결정 질문이 가리킨 해(시점이 없으면 올해와 내년)가 세운의 일지 충 해면 그것을 사건
        # 국소 불리 근거로 더한다(2026-12-29 — 충 해에도 '미룰 근거 없음'으로 안내하던 공백).
        _bd_extra: list[str] = []
        if _md_scope and result is not None:
            _bd_reason = clash_reason(
                result, _execution_years(intent.time_range) or [_md_now, _md_now + 1],
            )
            if _bd_reason:
                _bd_extra.append(_bd_reason)
        trailing.append(
            _big_decision_directive(
                payload.event_candidates, payload.monthly_overview, _bd_extra,
            )
        )
    if _is_divorce_question(question):
        trailing.append(_DIVORCE_SEVERITY_DIRECTIVE)
    # 부부·이혼 상담 영상 대조층(2026-12-18) — 폭력 언급 시 안전 안내 우선·이혼 답 2축 계약·사유와
    # 준비·배우자 외도 질문의 답 형태. 질문 문자열 표지로 붙는다(분류 결과에 기대지 않는다).
    if period_v2_config.MARITAL_COUNSEL_ENABLED and not non_romantic_frame:
        trailing.extend(marital_directives(question, retro=bool(is_retro)))
    # 궁합(pairwise) — 상대가 첨부되면 엔진 계산 궁합 신호 블록을 입력에 덧붙인다.
    if partner_birth is not None:
        # 상대 결혼·인연 창은 로맨스 관계(연인·배우자·미등록 상대)에만 — 부모·자녀·친구·직장 제외.
        compat = _compat_prompt_block(
            result, partner_birth, today, partner_label,
            romantic=not is_non_romantic_relation(_relation_frame),
            question=question,
            decision_window_years=(
                decision_years(_md_now, _execution_years(intent.time_range))
                if _md_scope else None
            ),
        )
        if compat:
            trailing.append(compat)
    elif period_v2_config.PAIR_CROSS_ENABLED and (
        is_pair_structure_question(question) or is_pair_feel_why_question(question)
    ):
        # 상대가 첨부되지 않은 두 사람 구조 질문(2026-12-22) — 이름으로 지목한 등록 동반자와의
        # 쌍이면 그 명식으로 교차 작용표를 싣고, 맞댈 명식이 없으면 LLM 이 합·충을 스스로 계산하지
        # 않도록 안내 지시문을 싣는다(CLAUDE.md 1조).
        _cross_lines = (
            pair_cross_block(
                result, _pair_cross_partner[0], a_label="본인",
                b_label=_pair_cross_partner[1], question=question,
            )
            if _pair_cross_partner is not None else []
        )
        if _cross_lines:
            trailing.append("\n".join(["", *_cross_lines]))
        elif is_pair_structure_question(question):
            trailing.append(PAIR_CROSS_ABSENT_DIRECTIVE)

    # ── 상담 결론 의미론(P1) — 엔진 evidence→arbiter 행동 지침→LLM 표현 ──────
    # 플래그 OFF(기본)면 블록·계약이 붙지 않아 프롬프트 byte 불변. 단일 대상 사건
    # 질문 한정(총운 다변화·pairwise 제외 — 다후보/다대상 stance는 P2 범위).
    if (
        counseling_arbiter.COUNSELING_SEMANTICS_ENABLED
        and payload.event_candidates
        and not _overview_mode
        and partner_birth is None
    ):
        _sem = counseling_arbiter.build_counseling(
            payload.event_candidates[0], payload.monthly_overview,
            competition=competition_active,
            big_decision=_is_big_decision(intent, question),
            health=intent.domain is Domain.HEALTH,
            minor=_minor_lifestage_directive_text(birth, intent, today) is not None,
        )
        _allowed, _review = _decision_periods(payload)
        _sem_lines = counseling_arbiter.counseling_block_lines(
            _sem, allowed_periods=_allowed, review_periods=_review,
        )
        if _sem_lines:
            trailing.append("\n".join(_sem_lines))

    # ── CDS-P1d marriage marker shadow(관측 전용 — 2026-08-21 데굴님 확정) ─────
    # Detection≠Interpretation≠Exposure 3층 분리: 여기서는 감지·로그만 하고,
    # MarriageOutputGuard의 claim permission(False)·단계 상한은 그대로다.
    # MT 전환 승인 판단용 실측 데이터 축적이 목적(사용자 출력·LLM 입력 연결 금지).
    if payload.event_candidates and (
        intent.domain is Domain.RELATIONSHIP
        or any(
            str(c.event_key) in ("marriage_signal", "new_relationship")
            for c in payload.event_candidates
        )
    ):
        _mk = detect_marriage_marker_shadow(
            payload.event_candidates, relationship_status or ""
        )
        if _mk.commitment_marker or _mk.formalization_marker:
            _logger.info(
                "marriage_marker_shadow commitment=%s formalization=%s "
                "reasons=%s unevaluated=%d thread=%s",
                _mk.commitment_marker, _mk.formalization_marker,
                _mk.reasons, len(_mk.unevaluated), thread_id,
            )

    # ── 이동 시기 shadow(계절 묶임·왕지 트리거 — 관측 전용, 2026-10-06 데굴님 승인) ──
    # 영상 규칙(방합·중첩=계절 묶임, 삼합 왕지 도래=이동 시기)을 별도 가설로 명세해 감지·로그만
    # 한다. 사용자 서술·LLM 입력·점수에 연결하지 않는다 — 승격은 shadow 지표(기존 이사 후보
    # 월 일치율·무후보 트리거 비율·이사/이직 동시 상승 비율) 검토 후 별도 승인.
    if intent.domain in (Domain.RELOCATION, Domain.CAREER) or any(
        str(c.event_key) in ("relocation", "career_change") for c in candidates
    ):
        try:
            _mv = detect_movement_timing_shadow(result, candidates)
        except Exception:  # noqa: BLE001 — shadow 실패가 본 응답을 막지 않는다
            _logger.warning("movement_timing_shadow 계산 실패", exc_info=True)
        else:
            if _mv.season_bound.tier != "none" or _mv.royal_triggers:
                _logger.info(
                    "movement_timing_shadow season=%s anchor=%s tier=%s evidence=%s flags=%s "
                    "triggers=%s thread=%s",
                    _mv.season_bound.season, _mv.season_bound.anchor, _mv.season_bound.tier,
                    _mv.season_bound.evidence, _mv.season_bound.flags,
                    [t.compact() for t in _mv.royal_triggers], thread_id,
                )

    # ── 운 시점의 균형·역할 기록(관측 전용, 2027-01-01 데굴님 승인) ──────────────────
    # 지위(원국)·균형(운을 더한 오행 세력과 일간 쪽 세력)·역할(넘친 오행 기준)을 후보 달마다
    # 계산해 로그에만 남긴다. 사용자 서술·LLM 입력·점수에 연결하지 않는다 — 과다 판정 세 가지와
    # 층별 무게 두 가지를 나란히 쌓아 본 뒤 어느 쪽을 쓸지 따로 정한다. 기록하는 달 수에 상한이
    # 있어 신호가 강한 달부터 넘긴다(후보 목록의 순서는 쪽 가르기에 따라 달라진다).
    if period_v2_config.FORTUNE_BALANCE_SHADOW_ENABLED and payload.event_candidates:
        try:
            _fb = fortune_balance_records(
                result,
                [
                    (c.period, c.ganji)
                    for c in sorted(payload.event_candidates, key=lambda c: -c.score)
                ],
            )
        except Exception:  # noqa: BLE001 — 기록 실패가 본 응답을 막지 않는다
            _logger.warning("fortune_balance_shadow 계산 실패", exc_info=True)
        else:
            for _rec in _fb:
                _logger.info("fortune_balance_shadow %s thread=%s", _rec.compact(), thread_id)

    # ── CDS-S1 E4 timeline shadow(프롬프트 미노출 — completion UNKNOWN 허용) ──
    # 실행월 엔진 승격이 아니라 'coverage 명시된' shadow 관측: 지원 stage의
    # false projection률을 기존 후보(검토월·ENTRY 계열)와 대조하기 위한 로그.
    if candidates:
        _top = max(candidates, key=lambda c: c.score)
        _tl = _get_prediction().build_timeline(_top.event_key, candidates)
        if _tl is not None:
            _logger.info(
                "e4_timeline_shadow event=%s window=%s~%s scores(i/a/c)=%d/%d/%d "
                "phases=%s thread=%s",
                _top.event_key, _tl.activation_window.start, _tl.activation_window.end,
                _tl.scores.interest, _tl.scores.action, _tl.scores.completion,
                [(p.period, p.stage) for p in _tl.phases[:6]], thread_id,
            )

    # ── P4-1 커리어 전이 chat beta(최소 cohort) ────────────────────────
    # prepare 는 LLM을 호출하지 않는다 — 기존 단일 generate_reading 호출을 유지한다.
    # flag OFF(기본)면 지시문이 없어 프롬프트·응답이 byte 동일하다.
    _career_prep = _prepare_career_transition_block(
        question, thread_id=thread_id, subject_id=subject_id, candidates=candidates,
        prepared=_career_turn,   # P2와 같은 조회·파싱 결과를 쓴다(요청당 1회)
    )
    if _career_prep is not None and _career_prep.directive:
        trailing.append(_career_prep.directive)

    # 무엇을 고를지 묻는 질문의 답의 틀 — 지평 지시문 뒤에 싣는다(달별 흐름 지시보다 앞선다고 문안에
    # 적혀 있다).
    if _pick_asked:
        trailing.append(PICK_FRAME_DIRECTIVE)
    # 같은 분야를 이어 물은 턴 — 달·해별 흐름을 되풀이하지 않는 답의 틀(조건 = `_continue_asked`).
    elif _continue_asked:
        trailing.append(repeat_timeline_directive(said_periods(prior_answer)))

    # 진입 시기 지시문의 순서(2026-12-01) — 고르기·해낼 수 있나 질문과 인생 구조 결정형 지평(원국
    # 적합성을 먼저 판단)에서는 '첫 문단은 달 이름으로'를 '판단 다음 문단에서'로 바꾼다. 한 입력에
    # '원국 적합성을 먼저'와 '첫 문단은 달 이름으로'가 같이 들어가 부딪치던 결함(dry-run 실측).
    # 달 목록·강도·배정은 그대로다.
    # 2026-12-02: 분야 질문('내년에 퇴사하는데 어떤 쪽으로 나가야 …')에도 같은 순서를 쓴다 — 분야
    # 지시문의 '첫 문단에서 직업군 2–3개'와 진입 시기의 '첫 문단은 달 이름으로'가 한 입력에 같이
    # 들어가던 결함(전화 상담 7건 dry-run 실측).
    if period_v2_config.COUNSEL_FRAME_ENABLED and (
        _answer_frame is not None or intent.career_field or _pick_asked or _continue_asked
        or (horizon is not None and horizon.natal_fit)
    ):
        trailing[:] = [verdict_first(t) for t in trailing]

    system = None
    if persona is not None:
        # 호칭 자리({resolvedHonorific})에 대화 기준 사주의 별명을 넣는다(하드코딩 '회원' 제거).
        # 저장 검증 도입(2026-08-21) 이전에 들어간 무효 조합이 남아 있을 수 있다 —
        # 그때는 500 대신 페르소나 블록 없이(기본 문체) 진행한다(report_service와 동일 정책).
        try:
            block = _get_persona_engine().build_block(persona, subject_label or "회원")
            system = llm_client._SYSTEM_PROMPT + "\n\n" + block
        except ValueError as exc:
            _logger.warning("페르소나 블록 생략(무효 조합) — %s", exc)
    # generate_reading은 system 미지정 시 _SYSTEM_PROMPT를 쓰므로 예약분도 실제 전송 시스템 기준.
    sys_for_budget = system or llm_client._SYSTEM_PROMPT
    reserve = estimate_tokens(sys_for_budget) + estimate_tokens("\n".join(trailing))

    # ── 위험 노출 사전 계산(감수 62차 P0⑥ — reserve는 진짜 예약) ──────
    # 직렬화 **이전**에 매핑·payload·adapter를 해소해, 실제 주입 예정
    # 요청에만 RISK_CONTEXT_RESERVE 만큼 일반 본문 예산을 줄인다
    # (base_content_budget = CALL_LIMIT − reserve). BYPASS 사전 확정
    # (매핑 실패·episode 0건·adapter 미검증·kill switch)에는 미적용 —
    # 일반 답변이 공연히 짧아지지 않는다. OFF/SHADOW는 분기 자체가
    # 실행되지 않아 byte 불변.
    _mapped = None
    _risk_payload = None
    _risk_inputs: dict | None = None
    _stored_risk_keys: tuple[tuple[str, str, str], ...] = ()
    _cmp_periods: tuple[str, ...] = ()
    if risk_exposure_service.exposure_mode_active():
        from saju_engines import risk_engine_config as _risk_cfg

        from . import risk_exposure_bootstrap as _reb
        if state is not None:
            _parsed_refs: list[tuple[str, str, str]] = []
            for ent in state.entities:
                if str(ent.id).startswith("risk_episode_"):
                    parts = str(ent.label).rsplit("|", 2)
                    while len(parts) < 3:
                        parts.append("")
                    _parsed_refs.append((parts[0], parts[1], parts[2]))
            _stored_risk_keys = tuple(_parsed_refs[-3:])
        _mapped = risk_exposure_service.map_intent_for_exposure(
            intent, _stored_risk_keys)
        if (_mapped and _mapped.get("question_type")
                == "multi_episode_compare"
                and _mapped.get("future_period_range")):
            _s, _e = _mapped["future_period_range"]
            _cmp_periods = tuple(
                str(y) for y in range(
                    int(str(_s)[:4]),
                    min(int(str(_e)[:4]), int(str(_s)[:4]) + 2) + 1))
        # P0-B4 하드 게이트(부록 C-4 불변식 1) — live 관계 컨텍스트 유래 REL 후보는
        # 위험 모드와 무관하게 P5 전 LLM 노출 금지(전용 target 네임스페이스로 식별).
        _exposable_shadow, _rel_blocked = (
            relationship_shadow.strip_live_relationship_candidates(
                list(_subject_risk_shadow)))
        _rel_shadow_tel.risk_blocked_or_suppressed_count = _rel_blocked
        _risk_payload = _reb.build_risk_payload(
            _exposable_shadow,
            question_type=(_mapped or {}).get("question_type"),
            comparison_periods=_cmp_periods)
        _risk_inputs = _reb.exposure_runtime_inputs(call_type)
        if risk_exposure_service.risk_reserve_active(
                _mapped, _risk_payload, _risk_inputs):
            reserve += _risk_cfg.RISK_CONTEXT_RESERVE

    _rel_shadow_tel.emit()  # P0-B4 계측(PII 없음) — 노출 필터 반영 후 단일 지점
    try:
        prompt_text, tokens = serialize_with_guard(payload, call_type, reserve_tokens=reserve)
    except TokenBudgetExceeded as exc:
        return ChatResponse(
            status="too_broad",
            answer=(
                f"질문 범위가 넓어 분석량이 한도를 초과했어요. 기간이나 분야를 좁혀주세요. ({exc})"
            ),
            intents=parsed.intents,
        )

    prompt_text = prompt_text + "".join("\n" + part for part in trailing)
    # 합격 기류 표지 읽는 법(2026-11-11 점검) — 표지는 후보 줄을 따라 직업운·총운·일 단위 질문에도
    # 실린다. 질문 종류로 붙인 규칙(`_structural_context`)이 없는 본문이면 여기서 붙인다.
    if needs_exam_current_rule(prompt_text):
        prompt_text = prompt_text + "\n" + EXAM_CURRENT_RULE
    # 범위 라벨 ~ → – (dry-run 미리보기와 실호출 본문을 같게 — llm_client 에서도 한 번 더 적용).
    prompt_text = normalize_range_tilde(prompt_text)

    # R5-b(감수 46차): 위험 노출 배선 — **EXPOSE 계열 모드에서만** 실행.
    # OFF/SHADOW에서는 아래 분기가 실행되지 않아 prompt·system byte 불변
    # (회귀 fixture). 현 단계는 expose_pipeline.reviewed=false + tokenizer
    # adapter 부재라 게이트가 전부 비주입하고 suppressed guard만 부착된다 —
    # 질문 매핑·adapter·canary allowlist는 canary 개시 차수에서 감수 후 공급.
    _risk_plan: RiskGenerationPlan | None = None
    if risk_exposure_service.exposure_mode_active():
        # 실값 공급(감수 61차 §13-①): 매핑·payload·adapter는 직렬화 전
        # 사전 계산분(reserve 판정과 동일 값)을 재사용한다 — 어느 하나라도
        # 미해소면 게이트가 해당 사유로 BYPASS(fail-closed).
        from . import risk_exposure_bootstrap as _reb
        assert _risk_inputs is not None  # exposure 모드에서 사전 계산 보장
        _baseline_prompt = prompt_text  # 주입 전 원문(REGENERATE 재조립)
        prompt_text, system, _risk_obs = (
            risk_exposure_service.apply_risk_exposure(
                prompt_text, system,
                intent=intent,  # 파서 SSOT 매핑(감수 50차 — fail-closed)
                stored_episode_keys=_stored_risk_keys,
                payload=_risk_payload,
                subject_id=owner_id,
                counter=_risk_inputs["counter"],
                counter_model_id=_risk_inputs["counter_model_id"],
                resolved_model_id=_risk_inputs["resolved_model_id"],
                model_context_limit=_risk_inputs["context_limit"],
                base_prompt_tokens=tokens,
                user_input_tokens=0,  # prompt_text에 포함(중복 가산 금지)
                existing_context_tokens=estimate_tokens(sys_for_budget),
                response_reserve=_risk_inputs["response_reserve"],
            ))
        _logger.info("risk_exposure_gate %s", _risk_obs)
        # fail-loud 관측(감수 62차 7단계) — EXPOSE에서 조용한 BYPASS 감지.
        from .risk_exposure_monitor import observe_disposition
        observe_disposition(_risk_obs, surface="chat")
        if _risk_obs.get("disposition") == "INJECTED" and _risk_payload:
            # INJECTED(감수 60·61차): 구조화 생성→감사→REVISE/REGENERATE→renderer 후 최종
            # 감사. **여기서는 계획만 만든다** — 실행은 생성 단계(`generate_chat_answer`)에서
            # 한 번이다. 라우터는 모든 채팅을 dry_run=True 로 준비한 뒤 따로 생성하므로, 이
            # 자리에서 실호출을 하면 결과가 dry_run 반환에서 버려지고 같은 입력으로 한 번 더
            # 호출된다(2026-11-28 데굴님 지적 — 위험 블록이 실린 턴마다 사용량 기록에 없는
            # 호출이 한 번씩 더 나갔고, 감사된 답은 한 번도 전달되지 않았다).
            # BYPASS/SUPPRESSED 는 기존 generate_reading 경로 그대로(byte-equivalent 계약).
            if prompt_text.startswith(_baseline_prompt):
                prompt_text = (
                    _baseline_prompt + "\n" + _RISK_ANSWER_FORMAT_LINE
                    + prompt_text[len(_baseline_prompt):]
                )
            _risk_plan = RiskGenerationPlan(
                baseline_prompt=_baseline_prompt,
                injected_prompt=prompt_text,
                system=system or llm_client._SYSTEM_PROMPT,
                observability=_risk_obs, payload=_risk_payload,
                call_type=call_type,
                request_context_id=(
                    f"{thread_id or 'oneshot'}:{state.turn_no if state else 0}"
                ),
                followups=_risk_followups(_risk_payload),
            )

    if state is not None:
        # T4.5 — 시스템이 제시한 상위 이벤트를 claim/event 엔티티로 등록(이의 재검산 대비).
        summaries = [
            ResultSummaryRef(
                kind="event",
                label=f"{c.event_key}@{c.period}",
                detail=f"score {c.score} · {c.polarity}",
            )
            for c in payload.event_candidates[:3]
        ]
        state = ConversationEngine.register_system_results(state, summaries)

    # 후처리 맥락 — 준비(dry_run) 응답이 실어 보내고, 직접 생성 경로도 같은 것을 쓴다.
    _post_ctx = ChatPostprocessContext(
        payload=payload, career_prep=_career_prep, prompt_text=prompt_text,
        call_type=call_type, system=system, owner_id=owner_id, question=question,
        entry_window=_entry_window_on, followup=_followup_meta,
        entry_slots_engine=_entry_slots_engine,
        partner_appearance=bool(_spouse_image_directive),
        speech_style=(persona.speech.style if persona is not None else "haeyo"),
        risk_plan=_risk_plan,
        **_week_label_ctx(intent),
    )

    if dry_run or not llm_client.is_available():
        _save_thread(store, state, owner_id)
        return ChatResponse(
            status="dry_run",
            intents=parsed.intents,
            assessment=assessment,
            candidate_count=len(payload.event_candidates),
            prompt_preview=prompt_text,
            input_tokens=tokens,
            thread_id=thread_id,
            turn_no=state.turn_no if state else None,
            repeated=repeated,
            system_prompt=system,
            call_type=call_type,
            postprocess=_post_ctx,
        )

    # 생성 — 라우터(백그라운드·비로그인)와 같은 단일 진입점. 위험 블록이 실린 턴은 위험 흐름을
    # 한 번 돌려 감사된 답을, 그 밖은 일반 생성 + 후처리 전체(커리어 출력 감사 → 관계 주장
    # 패치 → 월 커버리지 → 텍스트 후처리)를 거친 답을 받는다.
    try:
        answer, _risk_outcome = generate_chat_answer(
            prompt_text, call_type=call_type, system=system, postprocess=_post_ctx,
            owner_id=owner_id, thread_id=thread_id,
        )
    except TokenBudgetExceeded as exc:
        # 호출 직전 최종 검사 초과(위험 주입 등 직렬화 후 가산분) — 일반 오류 대신 안내.
        _logger.warning("chat token budget exceeded at call: %s", exc)
        return ChatResponse(
            status="too_broad", answer=TOKEN_BUDGET_ANSWER, intents=parsed.intents,
            thread_id=thread_id, turn_no=state.turn_no if state else None,
        )
    except RiskAnswerBlocked:
        # BLOCK=전달 금지 → 위험 무관 일반 실패 문구(내부 상태 설명 금지, 감수 60차 §8).
        _save_thread(store, state, owner_id)
        return ChatResponse(
            status="error",
            answer="답변 생성에 문제가 있었어요. 잠시 후 다시 시도해 주세요.",
            intents=parsed.intents, thread_id=thread_id,
            turn_no=state.turn_no if state else None)
    # episode_followup 저장(감수 62차): **DELIVER_GENERATED만**(SAFE_FALLBACK/BLOCK/BYPASS
    # 등록 금지 — 전달된 위험 서술이 있는 경우에만 후속 해소 대상). thread 내 최대 3건,
    # 동일 turn 재시도는 register가 id로 멱등 처리.
    if (_risk_outcome == "DELIVER_GENERATED" and state is not None
            and _risk_plan is not None and _risk_plan.followups):
        state = ConversationEngine.register_system_results(state, _risk_plan.followups)
    # P1-b 유보 어미 밀도 계측(관측 전용 — 재생성 기본화 금지 확정(2026-07-27) 준수):
    # '수 있' 문장 비율이 계약 ②항(최대 두 문장)을 크게 넘으면 로그로 남겨,
    # 계약 문구 강화의 효과를 실측한다(감사 기준선: 2026-08-21 문장의 11.4%).
    if answer:
        _hs, _hn = _hedge_density(answer)
        if _hn >= 6 and _hs / _hn > 0.25:
            _logger.info(
                "hedge_density_high ratio=%.2f (%d/%d) thread=%s",
                _hs / _hn, _hs, _hn, thread_id,
            )
    # 총운 커버리지 계측(관측 전용 — 재생성·재호출 없음, 데굴님 확정): 누락 후보를
    # 로그로 남겨 입력 구조 개선(후보 블록 후치 등)의 효과를 실측한다.
    if _overview_mode and payload.event_candidates:
        _missed = _overview_missed_candidates(answer, payload.event_candidates)
        if _missed:
            _logger.info("overview_coverage_miss missed=%s thread=%s", _missed, thread_id)
    if state is not None:
        # P3(2단계 커밋) — 답변 중심 연도가 엔진 창 밖이거나 배제 연도면 이번 턴의 시점
        # 슬롯 커밋을 직전 정상 상태로 되돌린다(오염이 다음 턴으로 퍼지지 않게, 2026-07-14).
        state = _time_commit_guard(state, _prior_time, intent, answer, _active_exclusions)
        # 이번 답변 끝의 제안(offer)을 저장 — 다음 턴의 슬롯 답변('2026년')을 제안 수락으로 연결한다
        # (비offer면 '' → 자동 만료). offer-slot 링킹·월별 승격의 근거(2026-07-01).
        state.last_offer = _extract_offer(answer)
        # 시스템 발언 원장 갱신 + 정정·조건 준수 shadow 감사(2026-10-01) — 동기 경로.
        _record_answer_commitments(
            state, answer, thread_id, today=today, engine_slots=_entry_slots_engine,
        )
    _save_thread(store, state, owner_id)
    return ChatResponse(
        status="answered",
        answer=answer,
        intents=parsed.intents,
        assessment=assessment,
        candidate_count=len(payload.event_candidates),
        input_tokens=tokens,
        thread_id=thread_id,
        turn_no=state.turn_no if state else None,
        repeated=repeated,
    )


def purge_career_shadow(subject_id: str) -> int:
    """명식 삭제 시 커리어 shadow 원장 정리(보안 점검 S7, 2026-10-24).

    커리어 모듈의 production inbound import 는 이 파일과 report_service 에만 허용되므로
    (test_career_shadow_drift) subjects 라우터는 이 함수를 경유한다.
    """
    from saju_engines.career_shadow_repository import PostgresCareerShadowStateRepository

    return PostgresCareerShadowStateRepository().delete_subject(subject_id)


def _save_thread(
    store: ConversationStore | None, state: ConversationState | None,
    owner_id: str | None = None,
) -> None:
    """멀티턴 경로에서만 스레드 상태를 저장한다(소유자 기록 — 비로그인은 'default')."""
    if store is not None and state is not None:
        store.save(state, owner_id or "default")


# ── P4-1 커리어 전이 chat beta 훅 ──────────────────────────────────────────
# 최소 cohort(CHAT + GENERAL_CAREER + 단일 본인 + 열린 Episode 1개) 전용이며 2단 flag
# 뒤에 있다. shadow store 가 아직 대화에 영속되지 않으므로(P3 경계) production 에서는
# 자격 미달로 None 을 돌려준다 — flag OFF 와 동일하게 프롬프트·응답이 불변이다.


def _career_shadow_repository():
    """shadow 저장소 — 기본 Postgres(`CAREER_SHADOW_REPOSITORY=memory` 는 개발 전용).

    DB 오류 시 in-memory 로 **자동 fallback 하지 않는다** — worker 마다 다른 임시 상태가
    생기면 "전에 지원했다고 했는데 왜 기억 못 하냐" 류의 대화 단절이 발생한다.
    호출자가 이번 turn 노출을 억제하고 기존 경로를 유지한다.
    """
    global _CAREER_SHADOW_REPO
    if _CAREER_SHADOW_REPO is None:
        from saju_engines.career_shadow_repository import build_career_shadow_repository

        _CAREER_SHADOW_REPO = build_career_shadow_repository()
    return _CAREER_SHADOW_REPO


def _dual_run_audit_context(
    *, thread_id, subject_id, question, turn, intent, prepared
):
    """dual-run 감사 맥락 — **질문 원문·프로필을 담지 않는다**(P2-3b).

    `request_id`는 thread 식별자를 그대로 쓰지 않고 HMAC으로 치환한 뒤 턴 번호와
    발화 해시를 붙여 만든다. 같은 요청이 재시도돼도 같은 값이라 집계에서 중복 제거된다.

    Args:
        thread_id: 서버가 확정한 thread.
        subject_id: 서버가 확정한 주체.
        question: 이번 턴 발화 — **해시로만 쓰고 저장하지 않는다.**
        turn: 턴 번호.
        intent: 파싱된 intent.
        prepared: `PreparedCareerTurn`(저장소 4상태 출처).

    Returns:
        `DualRunAuditContext` 또는 실패 시 None(감사만 건너뛴다).
    """
    try:
        from saju_engines.process_dual_run_audit import (
            DualRunAuditContext,
            pseudonymize,
        )

        return DualRunAuditContext(
            request_id=(
                f"{pseudonymize(thread_id, prefix='thr')}:{turn or 0}"
                f":{_stable_turn_id(question)}"
            ),
            surface="chat",
            intent=str(intent.event_key or intent.domain or ""),
            subject_id=subject_id,
            process_source_status=(
                prepared.source_status.value if prepared is not None else ""
            ),
        )
    except Exception:  # pragma: no cover - 감사 맥락 실패가 응답을 막지 않는다
        _logger.exception("dual_run_audit_context_failed")
        return None


def _build_request_process_context(question, *, thread_id, subject_id, turn=None):
    """요청 스코프 진행 사실 컨텍스트 — **저장소 1회 조회 · 발화 1회 파싱**(P2-3a).

    `CAREER_TRANSITION_CHAT_ENABLED`와 **독립**이다. 그 플래그는 커리어 전용 지시문
    블록의 노출 여부를 정할 뿐이고, 저장소에 hard fact Episode가 있으면 P2는 그것을
    쓴다. 플래그 OFF를 "진행 사실 없음"으로 읽으면 사용자가 말한 현실이 무시된다.

    조회 실패·계약 불일치는 예외로 흘리지 않고 상태로 전달한다 — 하류에서
    `BYPASS_PROCESS_SOURCE_UNAVAILABLE` / `BYPASS_PROCESS_CONTRACT_MISMATCH`로 갈린다.

    Args:
        question: 이번 턴 발화.
        thread_id: 서버가 확정한 thread.
        subject_id: 서버가 확정한 주체.
        turn: 현재 턴 번호.

    Returns:
        `(PreparedCareerTurn | None, RequestProcessContext | None)`. 실패해도 기존
        경로를 막지 않는다(둘 다 None → 게이트 미적용).
    """
    try:
        from saju_engines.career_process_adapter import build_career_process_snapshots
        from saju_engines.career_state_shadow import prepare_career_turn
        from saju_engines.process_fact_resolver import build_request_process_context

        prepared = prepare_career_turn(
            _career_shadow_repository(), thread_id=thread_id or "",
            subject_id=subject_id or "", conversation_text=question,
        )
        snapshots = (
            []
            if prepared.blocked
            else list(
                build_career_process_snapshots(
                    prepared.store, subject_id=subject_id, source_turn=turn
                )
            )
        )
        # 4상태를 그대로 전달한다 — bool 하나로 접으면 계약 불일치가 장애로 보인다.
        context = build_request_process_context(
            subject_id=subject_id,
            current_turn_text=question,
            career_snapshots=snapshots,
            career_source_unavailable=prepared.blocked,
            source_status=prepared.source_status,
            turn=turn,
        )
        return prepared, context
    except Exception:  # pragma: no cover - P2 배선이 기존 응답을 깨지 않게
        _logger.exception("process_context_build_failed")
        return None, None


def _prepare_career_transition_block(
    question, *, thread_id, subject_id, candidates=(), prepared=None
):
    """turn 처리 + 소비 준비. flag OFF·scope 미확정·억제 시 None.

    `chat_service`는 repository 세부를 알지 않고 orchestration 결과만 본다.

    Args:
        prepared: 요청 앞단에서 만든 `PreparedCareerTurn`. 실제 chat 경로는 반드시
            넘긴다 — 넘기지 않으면 저장소를 다시 읽어 요청 내 상태가 갈린다(P2-3a).
    """
    from saju_engines import career_chat_consumer

    if not career_chat_consumer.CAREER_TRANSITION_CHAT_ENABLED:
        return None
    # 서버가 확정한 식별자만 scope 로 쓴다 — 발화에서 추출한 이름·표시명 금지.
    if not thread_id or not subject_id:
        return None
    try:
        from saju_engines.career_state_shadow import process_career_turn

        turn = process_career_turn(
            _career_shadow_repository(),
            thread_id=thread_id, subject_id=subject_id,
            conversation_text=question,
            command_id=f"{thread_id}:{subject_id}:{_stable_turn_id(question)}",
            source_fact_id=f"{thread_id}:{_stable_turn_id(question)}",
            recorded_at=datetime.now(UTC).isoformat(),
            prepared=prepared,   # 요청 앞단의 조회·파싱 결과 재사용(P2-3a)
        )
        if turn.telemetry:
            _logger.info(
                "career_shadow_turn status=%s telemetry=%s thread=%s",
                turn.persistence_status.value, list(turn.telemetry), thread_id,
            )
        if turn.suppress_exposure:
            # 저장되지 않은 사실을 노출하지 않는다(다음 turn 에 사라져 모순이 된다).
            return None
        _vector = _career_effect_vector_for(candidates)
        prep = career_chat_consumer.prepare_career_chat_block(
            turn.store,
            query_resolution=CareerQueryResolution.GENERAL_CAREER,
            subject_count=1,
            kind=CareerTransitionKind.EXTERNAL_MOVE,
            vector=_vector,
        )
        if prep.eligible:
            _log_career_vector_telemetry(prep, _vector, thread_id)
        return prep if prep.eligible else None
    except Exception:  # pragma: no cover - beta 경로가 기존 응답을 깨지 않게
        _logger.exception("career_transition_prepare_failed")
        return None


def _stable_turn_id(question: str) -> str:
    """발화 기반 안정 id — 동일 요청 재시도 시 journal·revision 중복 증가를 막는다."""
    return hashlib.sha256(question.encode("utf-8")).hexdigest()[:16]


def _career_effect_vector_for(candidates):
    """단계 효과 벡터 — 이미 계산된 이벤트 후보를 축 기여로 변환한다.

    새 점수를 만들지 않는다(어댑터 변환만). 감사가 깨끗하지 않으면 벡터를 만들지 않고
    빈 벡터를 돌려준다 — 이중 가산된 값을 조용히 노출하느니 "근거 부족"이 낫다.
    """
    from saju_engines.career_effect_adapter import build_career_contributions
    from saju_engines.career_effect_vector import build_effect_vector
    from saju_shared_types.career_effect_vector import CareerEffectVector

    contributions = build_career_contributions(candidates or ())
    if not contributions:
        return CareerEffectVector()
    vector, audit = build_effect_vector(contributions)
    if vector is None:
        _logger.warning(
            "career_effect_vector_audit_failed dup=%s derived=%s legacy=%s",
            audit.duplicates, audit.derived_as_primary, audit.legacy_mixed,
        )
        return CareerEffectVector()
    return vector


def _log_career_vector_telemetry(prep, vector, thread_id) -> None:
    """효과 벡터 품질 관측 — 축 값이 캘리브레이션되기 전의 유일한 경보다.

    `axis_saturation_rate` 가 지속적으로 높거나 `same_bottleneck` 이 한쪽으로 쏠리면
    adapter 매핑이나 표시 점수 압축을 의심해야 한다. 값이 아니라 **분포**를 본다.
    """
    from saju_engines.career_effect_vector import axis_saturation_rate

    payload = getattr(prep, "payload", None)
    if payload is None:
        return
    from saju_shared_types.career_effect_vector import EffectAxis

    top = max(vector.contributions, key=lambda c: abs(c.value), default=None)
    _logger.info(
        "career_vector_telemetry saturation=%.2f margin=%s sharpness=%s bottleneck=%s "
        "not_evaluable=%s axis_coverage=%d/%d top_source=%s scope=%s thread=%s",
        axis_saturation_rate(vector),
        payload.bottleneck_margin,
        payload.bottleneck_sharpness,
        payload.bottleneck,
        payload.bottleneck_not_evaluable,
        len(vector.axes), len(EffectAxis),
        top.signal_ref if top is not None else None,
        payload.scope.value,
        thread_id,
    )


_CAREER_NO_FACT_MARK = "확인된 지원·면접 사실이 없"
_CAREER_PRESUPPOSITION_GUARD = (
    "[전제 금지] 사용자가 말하지 않은 지원·면접·제안·오퍼가 이미 있다고 전제하지 말 것 — "
    "'이미 들어온 제안'·'받은 제안'·'들어오는 제안들' "
    "같은 표현은 사용자가 그 사실을 말했을 때만 쓴다."
)


def _audit_career_transition_answer(
    answer, preparation, prompt_text, call_type, system, owner_id, thread_id
):
    """출력 감사 — 위반 시 커리어 지시문을 뺀 프롬프트로 1회만 재생성한다."""
    if preparation is None or not preparation.eligible:
        return answer
    from saju_engines import career_chat_consumer

    audit = career_chat_consumer.audit_career_chat_response(answer, preparation)
    if audit.delivered:
        return answer
    _logger.info(
        "career_transition_output_audit_fallback violations=%s thread=%s",
        [v.value for v in audit.violations], thread_id,
    )
    legacy_prompt = prompt_text.replace(preparation.directive or "", "").strip()
    # 지시문을 통째로 빼면 그 안의 '확인된 지원·면접 사실 없음 — 전제 금지' 가드도
    # 사라진다(2026-10-19
    # 실답: 재생성 답이 '이미 들어온 제안'을 전제). 그 가드는 재생성에도 남긴다.
    if _CAREER_NO_FACT_MARK in (preparation.directive or ""):
        legacy_prompt += "\n\n" + _CAREER_PRESUPPOSITION_GUARD
    retried = llm_client.generate_reading(
        legacy_prompt, call_type=call_type, system=system,
        owner_id=owner_id, surface="chat", ref_id=thread_id,
    )
    return _normalize_ganji_gloss(retried)


def _candidate_periods(payload: LlmInput) -> tuple[str, ...]:
    """이번 턴 이벤트 후보의 기간 라벨(순서 보존 dedup)."""
    return tuple(dict.fromkeys(c.period for c in payload.event_candidates))


def _decision_periods(payload: LlmInput) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(결정 행동 허용 시기, 준비·검토 시기) — 결정 행동 허용 시기의 SSOT(arbiter 줄·커버리지 감사).

    기본은 이벤트 후보 기간 전부. 진입 사건(입사·이직) 질문이면 월 후보를 두 칸 엔진 배정으로
    나눠 성사 (가능) 달만 허용하고, 그 밖의 월 후보(움직이는 달·성사 기준 미달·약한 후보)는 모두
    검토 시기로 돌린다(2026-10-24 — 실답에서 국면 달 2027-02 에 '수락 여부 결정' 권고가 붙었다).
    연 단위 후보는 그대로 허용에 남긴다.
    """
    periods = _candidate_periods(payload)
    ri = getattr(payload, "resolved_intent", None)
    if ri is None or ri.event_key not in _ENTRY_CHANNEL_KEYS:
        return periods, ()
    assignment = assign_entry_slots(_entry_slot_candidates(payload))
    if assignment is None:
        return periods, ()
    done = set(assignment.done_periods)
    allowed = tuple(p for p in periods if len(p) != 7 or p in done)
    review = tuple(p for p in periods if len(p) == 7 and p not in done)
    return allowed, review


def _audit_month_coverage_answer(answer: str, payload: LlmInput, thread_id: str | None) -> str:
    """P0 월 커버리지 감사(2026-09-18 데굴님 지시) — 누락·격상을 결정론으로 보정한다.

    **LLM 재호출은 하지 않는다**(재생성 철회 확정). 검사 ① 엔진이 지목한 기반 최고 달이
    답변에 없으면, ② 이벤트 후보에 없는 달에 결정 권고(수락·계약·실행)를 붙였으면 위반이다.
    2026-10-14 데굴님 승인으로 교정 문단은 **답에 삽입하지 않고 로그로만** 남긴다(사용자용 문장이
    아니었고, '늦추고' 유보 문형 오탐도 있었다). 삽입 함수(`patch_month_coverage`)는 QA 도구로 보존.
    총운(overview) 모드는 유력 달 순위가 서술 골격이 아니라 대상에서 뺀다.

    Args:
        answer: 정규화·관계 감사까지 마친 답변.
        payload: 이번 턴 LLM 입력(월별 요약·이벤트 후보 보유).
        thread_id: 스레드 식별자(로깅).

    Returns:
        통과했거나 교정 문단이 덧붙은 답변.
    """
    if not period_v2_config.MONTH_COVERAGE_AUDIT_ENABLED or not answer:
        return answer
    if payload.overview_mode or not payload.monthly_overview:
        return answer
    _ri = getattr(payload, "resolved_intent", None)
    if _ri is not None and _ri.query_type is QueryType.DATE_RECOMMENDATION:
        return answer  # 택일은 날이 골자 — 기반 최고 달 의무를 싣지 않는다(2026-10-19)
    if getattr(payload, "timeline_optional", False):
        return answer  # 고르기 틀·이어 묻는 턴 — 달 서술 의무를 싣지 않았다(2026-12-28)
    types_by_period: dict[str, set[str]] = {}
    for c in payload.event_candidates:
        if c.process_types:
            types_by_period.setdefault(c.period, set()).update(c.process_types)
    audit = audit_month_coverage(
        answer, payload.monthly_overview, _decision_periods(payload)[0],
        process_types_by_period=types_by_period or None,
    )
    if audit.passed:
        _logger.info("month_coverage_audit result=pass thread=%s", thread_id)
        return answer
    notes = build_coverage_notes(audit, payload.monthly_overview)
    _logger.warning(
        "month_coverage_audit result=violation kinds=%s missing=%s promoted=%s loss=%s thread=%s",
        audit.violations,
        [r.period for r in audit.missing_best],
        [list(p.periods) for p in audit.promoted],
        [list(x.periods) for x in audit.loss_overclaims],
        thread_id,
    )
    # 2026-10-14 데굴님 승인: 교정 문단('※ 엔진 기준…')은 사용자용 문장이 아니라 답에 끼우지 않고
    # 로그로만 남긴다. 원인은 앞단(사건 후보 앵커·지평 지시)이 막고, 감사는 관측·QA 용도로 유지한다.
    _logger.warning("month_coverage_audit notes(log-only) thread=%s notes=%s", thread_id, notes)
    return answer


def _union_relation_semantics(
    period_fortune: PeriodFortune,
    extra_period_fortunes: list[PeriodFortune],
    thread_id: str | None,
) -> list[RelationSemantics]:
    """복수 명시 일자(C5d)의 날짜별 관계 의미를 감사용 한 목록으로 합친다.

    같은 라벨이 날짜마다 **다른 판정**을 가질 수 있다 — 실측(2026-10-02 명식): 10-07 은 월운 丁酉가
    원국 丁과 함께 壬을 쟁합해 `丁壬合=합반·합거`, 10-09 는 절기월이 戊戌로 바뀌어 `丁壬合=木 합화`.
    문장이 어느 날을 말하는지 감사기가 확정할 수 없으므로 판정이 갈리는 라벨은 **감사 대상에서
    뺀다**(첫 값 유지 시 9일 서술이 7일 판정으로 위반 처리되는 오탐). 프롬프트에는 날짜별 블록에 각
    canonical 문장이 그대로 실리므로 LLM 입력은 영향 없다. 판정이 같은 라벨은 하나만 둔다.

    Args:
        period_fortune: 첫 날의 일 총운.
        extra_period_fortunes: 둘째 날 이후의 일 총운.
        thread_id: 로깅용.

    Returns:
        라벨 기준 중복 제거·충돌 제외된 RelationSemantics 목록.
    """
    by_label: dict[str, RelationSemantics] = {}
    conflicting: set[str] = set()
    for pf in (period_fortune, *extra_period_fortunes):
        for sem in pf.relation_semantics:
            prev = by_label.get(sem.relation_label)
            if prev is None:
                by_label[sem.relation_label] = sem
                continue
            if (prev.binding_state, prev.transformation_state, prev.transform_element) != (
                sem.binding_state, sem.transformation_state, sem.transform_element
            ):
                conflicting.add(sem.relation_label)
    if conflicting:
        _logger.warning(
            "relation_claim_audit multi_day conflicting_labels=%s — 날짜별 판정이 달라 감사에서 "
            "제외 thread=%s", sorted(conflicting), thread_id,
        )
    return [sem for label, sem in by_label.items() if label not in conflicting]


SIMPLE_READING_MARK = "간단히 봤을 때"
#: 단식 문단 충실도 — 엔진 문장별로 LLM 문단 안 최고 유사도(종결어미 제거 후)가 이 값 이상이어야
#: 페르소나 말투로 바꾼 문단을 그대로 둔다(미달 = 내용이 바뀐 것 → 엔진 원문으로 교체).
SIMPLE_READING_FAITH_MIN = 0.72
_SENT_SPLIT_RE = re.compile(r"(?<=[.!?])\s+")
_ENDING_STRIP_RE = re.compile(
    r"(?:이에요|예요|에요|어요|아요|해요|세요|돼요|습니다|입니다|니다|네요|네|야|어|아|지|요)?"
    r"\s*[.!?]?\s*$"
)


def _sentence_stems(text: str) -> list[str]:
    """문장 분리 후 종결어미·문장부호를 떼어 내용 줄기만 남긴다(말투 차이를 무시한 비교용)."""
    return [
        _ENDING_STRIP_RE.sub("", s).strip()
        for s in _SENT_SPLIT_RE.split(text.strip()) if s.strip()
    ]


def _simple_paragraph_faithful(engine_line: str, paragraph: str) -> bool:
    """LLM 이 쓴 단식 문단이 엔진 문단의 **내용**을 다 담았는가(종결어미=페르소나 말투는 자유).

    괄호 참고 안내는 비교에서 뺀다(생략·변형 허용). 엔진 문장마다 LLM 문단의 어느 한 문장과
    줄기 유사도 ≥ `SIMPLE_READING_FAITH_MIN` 이어야 한다 — 2026-11-08 실답('겁재 — 경쟁심·지출'로
    바꿔 쓴 문단)은 둘째·셋째 문장이 사라져 미달한다.
    """
    core = engine_line.split("(일간과 운의", 1)[0]
    eng = _sentence_stems(core)
    got = _sentence_stems(paragraph)
    if not eng or not got:
        return False
    for es in eng:
        best = max(
            (difflib.SequenceMatcher(None, es, gs).ratio() for gs in got), default=0.0,
        )
        if best < SIMPLE_READING_FAITH_MIN:
            return False
    return True


#: 단식 문단을 교체할 때 살려 두는 개인 판정 문장 표지(교체되는 문단에 섞인 '다만 이 명식에서는…').
_SIMPLE_PERSONAL_RE = re.compile(r"이 명식|용신|희신|기신|구신|한신|발판|소모")
#: 내용 기준 탐지 — 표지('간단히 봤을 때')가 없어도 이 평균 유사도 이상이면 LLM 의 단식 문단.
SIMPLE_READING_DETECT_MIN = 0.45


_SIMPLE_GANJI_RE = re.compile(r"[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥](?:년|월|일)")
_SIMPLE_GROUPS = ("비겁", "식상", "재성", "관성", "인성")
#: 키워드 탐지 하한 — 운 간지·'일간'·십성군·발판/소모 중 이 개수 이상이 한 문단에 모이면 단식 문단.
SIMPLE_READING_KEY_MIN = 3


def _simple_paragraph_score(engine_line: str, paragraph: str) -> float:
    """엔진 문장별 최고 줄기 유사도의 평균(0~1) — 문단 탐지 보조."""
    core = engine_line.split("(일간과 운의", 1)[0]
    eng = _sentence_stems(core)
    got = _sentence_stems(paragraph)
    if not eng or not got:
        return 0.0
    bests = [
        max((difflib.SequenceMatcher(None, es, gs).ratio() for gs in got), default=0.0)
        for es in eng
    ]
    return sum(bests) / len(bests)


#: 첫 판정 문단에서 걷어 낼 문장 하한 — 엔진 문장 하나와 줄기 유사도가 이 값 이상이면 단식 내용의
#: 되풀이로 본다(실답 2026-11-09: 풀어 쓴 문장 0.53·0.67, 판정 문장 0.29).
SIMPLE_READING_SENT_DUP_MIN = 0.5


def _simple_sentence_dup(engine_line: str, sentence: str) -> bool:
    """문장 하나가 엔진 단식 문장 중 하나를 풀어 쓴 것인가(줄기 유사도 기준)."""
    core = engine_line.split("(일간과 운의", 1)[0]
    stem = _ENDING_STRIP_RE.sub("", sentence).strip()
    if not stem:
        return False
    return any(
        difflib.SequenceMatcher(None, es, stem).ratio() >= SIMPLE_READING_SENT_DUP_MIN
        for es in _sentence_stems(core)
    )


def _simple_paragraph_keys(engine_line: str, paragraph: str) -> int:
    """엔진 줄의 핵심 표지(운 간지·'일간'·십성군·발판/소모)가 문단에 몇 개 있는가 — LLM 이 문장을
    요약·병합해 유사도가 낮아도(실답 0.27) 간지·일간·십성군이 함께 있으면 단식 문단이다."""
    # 운 간지는 한글 병기를 허용한다 — 엔진 줄은 '戊戌월'인데 LLM 은 표기 규칙대로 '戊戌(무술)월'로
    # 써서 문자열 일치가 항상 빗나갔다(2026-11-09 실답 3건: 간지 키가 빠져 하한 미달 → 중복 삽입).
    hits = sum(
        1 for g in set(_SIMPLE_GANJI_RE.findall(engine_line))
        if re.search(re.escape(g[:2]) + r"(?:\([가-힣]{2}\))?" + g[2], paragraph)
    )
    keys = {g for g in _SIMPLE_GROUPS if g in engine_line}
    keys |= {k for k in ("일간", "발판", "소모") if k in engine_line}
    return hits + sum(1 for k in keys if k in paragraph)


def _ensure_simple_reading_line(
    answer: str, payload: LlmInput, thread_id: str | None, speech_style: str = "haeyo"
) -> str:
    """단식 참고 문단 보장(docs/17 §26-3) — 내용은 엔진, 말투는 페르소나.

    탐지: '간단히 봤을 때' 표지 문단 > 없으면 핵심 표지(운 간지·'일간'·십성군·발판/소모)가
    `SIMPLE_READING_KEY_MIN` 개 이상 모인 문단 또는 평균 유사도 ≥ `SIMPLE_READING_DETECT_MIN`
    (2026-11-08 실답: LLM 이 표지 없이 요약 문단으로 써서 못 찾고 해요체 원문을 **추가 삽입**해
    중복됐다 — 유사도 0.27 이라 표지 개수로 잡는다). 충실(`_simple_paragraph_faithful`)하면
    그대로(페르소나 말투 유지), 아니면 엔진 문단을 설정 말투로 변환(`speech_style.restyle`)해
    교체하되 그 문단에 섞여 있던 개인 판정 문장(이 명식·용신·발판 …)은 뒤에 살린다. 문단이
    없으면 첫 문단 뒤에 변환본 삽입.
    2026-11-10 보완(실답 3건 중복): ① 후보 문단은 문단마다 따로 판정해 유사도 최고를 고른다
    ② 운 간지 표지는 한글 병기('戊戌(무술)월')를 허용한다 ③ 찾은 문단이 **첫 판정 문단**이면 통째로
    바꾸지 않고 겹치는 문장만 걷어 낸 뒤 엔진 문단을 뒤에 둔다(`split_first`). 지난 기간 질문의
    엔진 문단은 과거형으로 온다(`simple_reference_line(past=True)`).
    점수·판정 불변, 재호출 없음.
    """
    from saju_engines.speech_style import restyle

    pf = getattr(payload, "period_fortune", None)
    line = (getattr(pf, "simple_reading_line", "") or "").strip()
    if not line or not answer:
        return answer
    paras = answer.split("\n\n")
    idx = next((i for i, p in enumerate(paras) if SIMPLE_READING_MARK in p), None)
    if idx is None:
        scored = [
            (_simple_paragraph_keys(line, p), _simple_paragraph_score(line, p), i)
            for i, p in enumerate(paras)
        ]
        # 문단마다 따로 판정하고, 통과한 것 가운데 **유사도**가 가장 높은 문단을 고른다. 종전
        # `max(scored)` 는 (키 개수, 유사도) 순이라 키 1개·유사도 0.21 문단이 키 0개·유사도 0.88
        # 문단(LLM 이 쓴 단식 문단)을 이겨 미탐지 → 엔진 문단 추가 삽입 → 중복(2026-11-09 실답).
        hits = [
            (score, keys, -i) for keys, score, i in scored
            if keys >= SIMPLE_READING_KEY_MIN or score >= SIMPLE_READING_DETECT_MIN
        ]
        if hits:
            idx = -max(hits)[2]
    styled = restyle(line, speech_style)
    if idx is None:
        if len(paras) >= 2:
            paras.insert(1, styled)
        else:
            paras.append(styled)
        result = "inserted"
    elif paras[idx].strip() in (line, styled) or _simple_paragraph_faithful(line, paras[idx]):
        return answer  # 내용 그대로(종결어미만 페르소나 말투인 경우 포함) — 바이트 불변
    elif idx == 0:
        # 첫 판정 문단에 단식 내용을 녹여 쓴 경우(실답: 지난달 질문) — 문단을 통째로 바꾸면 판정
        # 문장이 사라진다. 첫 문장(판정)은 항상 남기고, 엔진 문장과 겹치는 문장만 걷어 낸 뒤 엔진
        # 문단을 바로 뒤에 둔다.
        sents = [s for s in _SENT_SPLIT_RE.split(paras[0].strip()) if s.strip()]
        rest = sents[:1] + [s for s in sents[1:] if not _simple_sentence_dup(line, s)]
        paras[0] = " ".join(rest)
        paras.insert(1, styled)
        result = "split_first"
    else:
        kept = [
            s for s in _SENT_SPLIT_RE.split(paras[idx].strip())
            if s.strip() and _SIMPLE_PERSONAL_RE.search(s) and SIMPLE_READING_MARK not in s
        ]
        paras[idx] = styled if not kept else styled + "\n\n" + " ".join(kept)
        result = "replaced"
    _logger.warning(
        "simple_reading_audit result=%s style=%s period=%s thread=%s",
        result, speech_style, getattr(pf, "period_label", None), thread_id,
    )
    return "\n\n".join(paras)


def _audit_relation_answer(answer, period_fortune, thread_id, extra_period_fortunes=None):
    """P0 관계 의미 패치 — 엔진 판정 역전 서술을 결정론적으로 교정한다.

    **LLM 재호출은 하지 않는다**(2026-07-27 데굴님 확정 — 재생성 철회). 이 문제는
    창작이 아니라 엔진 확정값 반영으로 풀리며, 유료 Q&A에서 재생성을 기본 안전장치로
    두면 사용자 비용과 서버 원가가 함께 늘어난다. 복구 우선순위는
    ① 결정론적 국소 교정 → ② 엔진 안전 템플릿 조립 순이고, **원문 유지(fail-open)는
    금지**다(엔진 판정을 뒤집은 답변을 알고도 전달 = 절대원칙 1 위반).

    Args:
        answer: 정규화까지 마친 답변.
        period_fortune: 이번 턴 총운 블록(관계 구조화 의미 보유). None이면 통과.
        thread_id: 스레드 식별자(로깅·참조).

    Returns:
        패치를 통과했거나 교정된 답변.
    """
    if not period_v2_config.RELATION_SEMANTIC_PATCH_ENABLED or period_fortune is None:
        return answer
    semantics = _union_relation_semantics(
        period_fortune, extra_period_fortunes or [], thread_id
    )
    if not semantics:
        return answer
    violations = audit_relation_claims(answer, semantics)
    if not violations:
        _logger.info(
            "relation_claim_audit result=pass relations=%d thread=%s",
            len(semantics), thread_id,
        )
        # 확정 문장 전문 반복 제거(2026-10-12) — 통과 답에서도 LLM이 같은 canonical 문장을
        # 영역별 문단마다 복사한 경우를 첫 출현만 남긴다(결정론·재호출 없음).
        return dedupe_canonical_claims(answer, semantics)

    patched = patch_relation_claims(answer, violations, semantics)
    _logger.warning(
        "relation_claim_audit result=violation outcome=%s kinds=%s labels=%s "
        "patched=%d ambiguous=%d unpatched=%d thread=%s",
        patched.outcome.value,
        [v.kind.value for v in violations],
        sorted({v.relation_label for v in violations}),
        patched.patched_count, len(patched.ambiguous_sentences),
        len(patched.unpatched), thread_id,
    )
    if patched.fully_repaired:
        # 위반 문장 둘이 같은 canonical claim으로 교체되면 중복이 생긴다 — 첫 출현만 남긴다.
        return dedupe_canonical_claims(patched.text, semantics)
    # 미교정 위반이 남음(모호하거나 문장 특정 실패) — 추가 LLM 호출 대신 엔진 데이터로
    # 답변을 조립한다. 어느 관계를 말하는지 확정 못 한 채 임의 문장으로 바꾸지 않는다.
    if period_v2_config.SAFE_TEMPLATE_FALLBACK_ENABLED:
        _logger.error("relation_claim_audit result=safe_template outcome=%s thread=%s",
                      patched.outcome.value, thread_id)
        return build_safe_period_answer(period_fortune)
    _logger.error(
        "relation_claim_audit result=unpatched_delivered thread=%s — "
        "SAFE_TEMPLATE_FALLBACK이 꺼져 있어 미교정 모순이 전달된다", thread_id,
    )
    return patched.text


#: shadow 저장소 단일 인스턴스(지연 생성).
_CAREER_SHADOW_REPO = None
