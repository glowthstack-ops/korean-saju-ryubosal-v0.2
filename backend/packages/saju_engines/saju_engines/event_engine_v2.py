"""EventEngineV2 (Phase 7) — 재설계 6계층을 거버닝 스택으로 묶는 통합 엔진.

만세 결과의 운(대운·세운·월운·일운)을 **거버닝 스택**으로 결합한다: 세운 후보는 관할 대운+세운의
십성으로, 월운은 +월운, 일운은 +일운까지 한 신호셋으로 모아 십성 조합 후보를 만든 뒤
12운성→층위·흐름→게이트→관계·궁성→용신 품질→랭커 순으로 보정한다. 같은 입력이면 같은 출력.

reviewed:false 사전 초안 기반이므로 점수 절대값보다 상대 순위·신호·confidence_level을 신뢰한다
(docs/07 리스크 1). LLM은 이 점수를 계산하지 않는다(절대 원칙 1).
"""

from __future__ import annotations

import json
import logging
import math
import threading as _threading
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Any

from saju_manse_analysis.luck.luck_calendar import luck_month_label, sewoon_year_of
from saju_manse_analysis.luck.luck_cycles import luck_role_sets, monthly_luck_for_year
from saju_manse_analysis.relations.hap_mitigation import resolve_hap_mitigation
from saju_manse_analysis.relations.hap_modes import resolve_stem_hap
from saju_manse_analysis.structure.luck_geok_break import geok_break
from saju_manse_analysis.structure.luck_structure_flags import resolve_luck_structure_flags
from saju_manse_analysis.yongsin.operational_role_config import is_unfavorable_role

from saju_manse_core.calendar.solar_terms import get_table
from saju_shared_types.constants import (
    BRANCH_ELEMENT,
    CONTROLS,
    SIX_COMBINATIONS,
    STEM_CLASHES,
    STEM_ELEMENT,
    main_hidden_stem,
    season_state,
    ten_god,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.event_engine import (
    TEN_GOD_GROUP,
    TEN_GOD_KO_TO_KEY,
    TWELVE_STAGE_KO_TO_KEY,
    ConfidenceLevel,
    EventCandidateV2,
    EventKeyV2,
    EventQuality,
    LuckLayer,
    Pillar4,
    PolarityRole,
    RelationKind,
    TenGod,
    TenGodGroup,
    TwelveStage,
    lei_rank_key,
)
from saju_shared_types.event_taxonomy_v2 import (
    CONFIDENCE_KO,
    EVENT_TYPE,
    PALACE_KO,
    QUALITY_KO,
)
from saju_shared_types.events import (
    Confidence,
    EventCandidate,
    EventPolarity,
    EventType,
    Signal,
)
from saju_shared_types.ganji_calendar import GanjiLevel, RelationHit, RelationType
from saju_shared_types.life_event import LifeEventRow
from saju_shared_types.luck import DaewoonItem, LuckPillar
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.risk_engine import RiskCandidate, RiskEngineMode
from saju_shared_types.twelve_sinsal import self_sinsal_bases
from saju_shared_types.wealth_capacity import WealthCapacity

from . import period_v2_config
from .addendum_gate_modifier import AddendumGateModifier, GateContext, is_past_period
from .career_exit_seed import load_career_exit_config, produce_career_exit_seeds
from .career_mobility_modifier import CareerMobilityContext, CareerMobilityModifier
from .cohort_calibration import CohortStats
from .contribution_provenance import (
    CandidateAlignment,
    EvidenceRole,
    FavorabilityEffect,
    FormulaRelation,
    ModifierContributionEvidence,
    OccurrenceAttribution,
    ProvenanceRecorder,
    SupportEligibility,
)
from .daewoon_background import (
    DaewoonHwaBackground,
    derive_daewoon_hwa_background,
)
from .event_ranker import EventRanker, RankContext
from .event_scoring import daewoon_transition_boost, favorability_map
from .exam_outcome_modifier import ExamOutcomeModifier
from .favorable_role_tiering import load_favorable_tiering
from .ganji_calendar import relation_hits
from .glyph_context import GlyphContext
from .layer_evidence_scope import normalize_layers
from .layer_flow_modifier import LayerFlowModifier
from .life_fit_ranker import LifeFitRanker
from .llm_event_serializer import reason_codes_ko
from .love_separation import produce_love_separation_seeds
from .love_timing import (
    apply_month_clash_partner_tag,
    apply_partner_element_daewoon,
    apply_partner_star_hap_confluence,
    hap_overload_damping,
    produce_female_officer_resource_seeds,
    produce_female_qisha_seeds,
    produce_male_peer_breaks_wealth_seeds,
    resolve_love_experiments,
)
from .marriage_awareness_seed import produce_mt1_awareness_seeds
from .marriage_directional_tag import apply_mt3_directional_tags
from .marriage_emergence_modifier import (
    MarriageEmergenceModifier,
    analyze_marriage_emergence_natal,
)
from .marriage_flow_modifier import (
    MarriageFlowModifier,
    MarriageFlowNatal,
    analyze_marriage_flow_natal,
    apply_marriage_gender_weight,
    detect_marriage_flow_activations,
)
from .peer_mobility_seed import (
    GISIN_SECTION,
    load_peer_mobility_rule,
    merge_peer_mobility_seeds,
    produce_peer_mobility_seeds,
)
from .reality_context import RealityContext
from .relation_palace_engine import RelationActivation, RelationPalaceEngine
from .relocation_mobility_seed import (
    load_relocation_mobility_rule,
    merge_relocation_mobility_seeds,
    produce_relocation_mobility_seeds,
)
from .risk_auxiliary import apply_auxiliary_amplifiers, build_auxiliary_facts
from .risk_engine import (
    HealthContext,
    LegalProcessContext,
    MobilityContext,
    RelationFact,
    RelationshipContext,
    RiskEngine,
    SelectionContext,
    build_raw_period_facts,
)
from .role_event_seed import (
    load_role_event_seed_config,
    merge_role_event_seeds,
    produce_role_event_seeds,
)
from .stem_phase import (
    KIND_ELEMENT,
    KIND_SET,
    StemSetTransitionConfig,
    jiao_kinds,
    load_transition_config,
    nearest_jiao_kind,
    transition_alpha,
)
from .ten_god_brancher import TenGodEventBrancher, TransitSignal
from .transit_clash_support import (
    apply_transit_clash_support,
    load_transit_clash_rule,
    transit_clashes,
)
from .twelve_stage_modifier import TwelveStageModifier
from .wealth_activation_modifier import WealthActivationModifier
from .wealth_capacity import analyze_wealth_capacity, detect_wealth_activations
from .yearly_ten_god_signals import apply_yearly_ten_god_signals, load_yearly_signal_rules
from .yongi_quality_engine import YongiQualityEngine

# 만세 운 계층 → 새 엔진 LuckLayer.
_LEVEL_TO_LAYER: dict[GanjiLevel, LuckLayer] = {
    GanjiLevel.DAEWOON: LuckLayer.DAEWOON,
    GanjiLevel.YEAR: LuckLayer.SEWOON,
    GanjiLevel.MONTH: LuckLayer.WOLWOON,
    GanjiLevel.DAY: LuckLayer.ILWOON,
}
# 합충형파해 RelationType → 발동 종류(RelationKind). 공망류는 None(GateContext.void_active로 처리).
_REL_KIND = {
    RelationType.STEM_COMBINATION: "HAP",
    RelationType.SIX_COMBINATION: "HAP",
    RelationType.THREE_HARMONY_CONTRIB: "HAP",
    RelationType.THREE_HARMONY_HALF: "HAP",
    RelationType.THREE_HARMONY_FULL: "HAP",
    RelationType.DIRECTIONAL_CONTRIB: "HAP",
    RelationType.DIRECTIONAL_FULL: "HAP",
    RelationType.BRANCH_CLASH: "CHUNG",
    RelationType.BRANCH_BREAK: "PA",
    RelationType.HARM: "HAE",
    RelationType.PUNISHMENT_TRIPLE: "HYEONG",
    RelationType.PUNISHMENT_MUTUAL: "HYEONG",
    RelationType.SELF_PUNISHMENT: "HYEONG",
}
_VOID_TYPES = {
    RelationType.VOID_FILL,
    RelationType.VOID_TRIGGER_CLASH,
    RelationType.VOID_RELEASE_COMBINE,
}
# 공망 신호의 원국 궁위 한글 표기(오지목 방지용 쌍 라벨).
_VOID_POS_KO = {"year": "년지", "month": "월지", "day": "일지", "hour": "시지"}
_POS_PILLAR: dict[str, Pillar4] = {
    "year": Pillar4.YEAR, "month": Pillar4.MONTH,
    "day": Pillar4.DAY, "hour": Pillar4.HOUR,
}
# 오행 용기신 역할(한글) → 극성.
_FAV_ROLE: dict[str, PolarityRole] = {
    "용신": PolarityRole.YONG, "희신": PolarityRole.HEE,
    "기신": PolarityRole.GI, "구신": PolarityRole.GI,
}
# 오행 상생(생, 生): 木→火→土→金→水→木. 한신의 간접 길흉 판정에 쓴다.
_GENERATES: dict[str, str] = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
# 천간충 4쌍(甲庚·乙辛·丙壬·丁癸) — 만세 calendar 관계 경로엔 없어 어댑터로 직접 계산한다
# (manse_core 불변, CLAUDE.md "어댑터만 추가"). 천충지충 동시 퇴직 리스크 판정용(자료 13-1).
_STEM_CLASH_PAIRS: frozenset[frozenset[str]] = STEM_CLASHES  # 天干四沖 공용 상수
# 이직 분류(자료 12) — 최종 favorability 임계. 이하=압박성, 이상=기회성, 사이=중립.
_JOBCHANGE_PRESSURE_TH = -0.2
_JOBCHANGE_OPPORTUNITY_TH = 0.2
# TenGod → 그룹 문자열(RankContext 신호 분류용).
_GROUP_OF: dict[TenGod, str] = {g: grp.value for g, grp in TEN_GOD_GROUP.items()}

# 정렬은 공식 정렬축 lei_rank_key를 쓴다(LIFE_EVENT_INFERENCE.md §1, 엔진·랭커 공용).
# 엔진 단독에선 life_fit·personal_match=0이라 (사건화 강도, display score) 순서로 환원된다.
_rank_key = lei_rank_key


@dataclass(frozen=True)
class RelationActivationProjection:
    """관계 벡터 shadow용 발동 1건 불변 projection(P1-6 §12).

    스코어링이 이미 만든 RelationActivation의 primitive 복사 — 원본 객체를 들고
    나가지 않아 사이드카가 엔진 상태를 변형할 경로가 없다.
    """

    kind: str                   # RelationKind.value
    palace: str                 # Pillar4.value
    layer: str                  # LuckLayer.value
    position: str               # 'stem' | 'branch'
    hap_subtype: str | None
    element: str | None


@dataclass(frozen=True)
class RelationshipShadowProjection:
    """기간 1건의 관계 탐지 결과 불변 snapshot(P1-6 §12 — chat 배선 계약).

    수집 시점 = relpalace 단계(기존 탐지 결과가 전부 계산된 직후). 탐지기 재호출·
    yield 변경 없이 이미 존재하는 값만 primitive로 복사한다 — 신호·후보 0으로
    조기 반환된 기간은 legacy도 비평가라 관측 대상이 아니다.
    """

    layer: str                              # LuckLayer.value(채점 대상 층)
    label: str                              # 기간 라벨('2027'/'2027-04'/'1995~2004')
    luck_stem: str                          # 운 천간(한자) — EXACT trigger 재료
    luck_branch: str                        # 운 지지(한자)
    activations: tuple[RelationActivationProjection, ...]
    spouse_palace_clashed: bool             # 일지 충 동반(MT2 blocker 판정 재료)


class EventEngineV2:
    """6계층 통합 — score/score_years는 EventCandidateV2 목록을 반환한다."""

    def __init__(
        self,
        dictionaries_dir: Path,
        *,
        enable_mt1_awareness: bool = False,
        enable_mt2_emergence: bool = False,
        enable_mt3_directional: bool = False,
        enable_mt4_subtype: str = "off",
        risk_mode: str | None = None,
        daewoon_hwa_mode: str = "current",
        enable_resource_clash_renewal: bool = False,
        enable_peer_mobility: bool = True,
        enable_peer_gisin_mobility: bool = True,
        enable_yearly_ten_god_signals: bool = True,
        yong_tier_mode: str = "off",
        enable_transit_clash_support: bool = False,
        enable_role_event_seed: bool = False,
        role_event_seed_rule_ids: Collection[str] | None = None,
        enable_career_exit_seed: bool = False,
        enable_wealth_natal_complement: bool = False,
        enable_wealth_storage_strict: bool = False,
        enable_relocation_mobility_seed: bool = False,
        enable_stem_set_transition: bool = False,
        stem_set_transition_config: StemSetTransitionConfig | None = None,
        career_exit_rule_ids: Collection[str] | None = None,
        tamhap_mangchung_mode: str = "shadow",
        love_experiments: Collection[str] | None = None,
        love_experiments_off: Collection[str] | None = None,
        clash_direction_mode: str | None = None,
    ) -> None:
        """재설계 6계층 + 만세 신호 추출에 필요한 사전을 로드한다.

        Args:
            dictionaries_dir: 사전 원본 루트.
            enable_mt1_awareness: MT1 일간 干合 awareness seed 생성 활성화(기본 OFF — feature
                flag). OFF면 seed producer를 완전히 비활성화해 기존 결과가 불변이다
                (MARRIAGE_TIMING_ENHANCEMENT §6, reviewed:false).
            enable_mt2_emergence: MT2 일지 투출 글자 운 회귀 증폭 활성화(기본 OFF — feature flag).
                OFF면 modifier를 완전히 비활성화해 기존 결과가 불변이다(§7, reviewed:false).
            enable_mt3_directional: MT3 방합 배우자궁 게이트 태깅 활성화(기본 OFF — feature flag).
                점수는 안 바꾸고 reason_code 태그만 부여한다(§8, A안). OFF면 결과 불변.
            enable_mt4_subtype: MT4 관계 도메인 HAP 합 종류 재가중(§9). 'off'(기본)=불변 /
                'shadow'=점수·reason 불변 + diagnostics(mt4_shadow)만 기록 / 'apply'=실제 재분배.
            risk_mode: 위험 엔진 모드 강제("off"/"shadow"/"expose", RISK_ENGINE.md). None(기본)
                이면 risk_engine_config.RISK_ENGINE_MODE를 score() 호출 시점에 읽는다(테스트
                monkeypatch 가능). off면 위험 계산을 전혀 하지 않아 기존 출력이 byte-identical.
            daewoon_hwa_mode: 대운 합화 배경 처리(기본 'current' — 기존 ±3% 랭킹 반영).
                'post_selection'이면 점수·reason_codes를 건드리지 않고 시점 배경 맵만
                채운다(DW-HWA 감사 판정 반영). 기본값이 'current'라 production 불변.
            enable_resource_clash_renewal: 인성 동요 신호(기본 OFF — feature flag,
                2026-08-10 승인). 운 충이 원국 인성 글자를 칠 때 문서 교체 계열
                (contract_document/relocation/career_change) 가산 + 인성군 세력 게이트
                (relation_target_ten_god_rules, reviewed:false). OFF면 기존 결과 불변.
            enable_peer_mobility: 비겁 용신 × 비겁 운 유입 → career_change 시드(2026-10-14 데굴님
                확정, 기본 ON). 규칙·점수는 브랜처 사전 `peer_yongsin_mobility_rules` 절.
                OFF면 불변.
            enable_peer_gisin_mobility: 비겁 기신 × 비겁 운 유입 → career_change 시드(용신 시드의
                대칭, 2026-10-15 데굴님 확정, 기본 ON). 사전 `peer_gisin_mobility_rules` 절.
                OFF면 불변.
            love_experiments: 연애운 실험 플래그 이름 모음(2026-10-25 — `love_timing`
                키: new_relationship_palace / female_qisha_partner / hap_overload_damping /
                partner_element_daewoon). None 이면 환경 기본값.
            tamhap_mangchung_mode: 탐합망충(2026-10-25 P0-4) 'off'|'shadow'|'apply'. shadow 는
                적용 후보를 로그·`take_tamhap_shadow()` 로만 남기고 점수 불변, apply 는 사전
                `relationAlso: six_combination` 감점을 이동형 후보 점수에 곱한다(측정 전용).
            enable_yearly_ten_god_signals: 세운 육신별 사건 신호 5계열(외부 교재 6장 대조,
                2026-10-15, 기본 ON — 85사례 재생으로 적중 확인 후 유지). 사전
                `yearly_ten_god_signal_rules`. OFF면 불변.
            yong_tier_mode: 용신 배율 품질군 차등(2026-10-15 데굴님 승인). 'off'(기본)=기존 일괄
                배율 / 'a'·'b'=유입 십성별 유익형 후보만 모드 배율(1.10/1.20), 그 외 1.00 + 사전
                `favorable_role_tiering.extra_base_events`(편관 promotion·편인 creative_output)
                브랜처 합류. off 면 불변.
            enable_transit_clash_support: 운↔운 충(대운↔월운 辰戌충 등) → 이동형 후보
                (career_change·relocation) 보조 가산(2026-10-15 승인, 선택 항목, 기본 OFF). 후보당
                1회·사전 상수. OFF면 불변.
            enable_relocation_mobility_seed: 식상+관성 운 기둥에 이동 동반 신호(역마·충·합)가
                붙으면 relocation 후보를 만든다(2026-11-18 데굴님 승인 — 기준 회귀 사례 2025-08
                甲申월 이사). 점수 규칙이라 기본 OFF.
            enable_stem_set_transition: 대운 천간 오행 경계의 교운 가중 차등(2026-12-28 데굴님
                "점수, 시기 판정에도 반영"). 직업 전환 사건 키의 교운 가중 α 를 가장 가까운 교운의
                경계 종류(큰 경계·작은 경계·같은 오행)로 바꾼다 — 사전
                `event_engine/stem_set_transition.json`. 점수 규칙이라 기본 OFF. OFF면 불변.
            stem_set_transition_config: 위 사전 대신 쓸 설정(측정 스크립트·테스트 전용 — 주면
                플래그와 무관하게 그 설정으로 켜진다).
            enable_role_event_seed: 역할별 사건 전환 시드(2026-10-16 데굴님 확정 6규칙 — 상관·편관·
                편인 용신 운 / 정관·정인·식신 기신 운). 브랜처 직후 합류, 사전
                `role_event_seed_rules`. 점수 규칙이라 기본 OFF — 85사례 적중률·실사례로 ON 결정.
                OFF면 불변.
            role_event_seed_rule_ids: 측정용 — 지정하면 그 규칙 id 만 적용(None=사전 enabled 전부).
        """
        self._enable_mt1_awareness = enable_mt1_awareness
        # 식상+관성 운 × 이동 동반 신호 → 이사 시드(2026-11-18 데굴님 승인). 점수 규칙이라 기본
        # OFF — 측정 뒤 ON 을 정한다. 규칙은 브랜처 사전 `output_authority_relocation_rules`.
        self._relocation_mobility_rule = (
            load_relocation_mobility_rule(dictionaries_dir)
            if enable_relocation_mobility_seed else None
        )
        # 비겁 용신 × 비겁 운 → 직장 이동 시드(2026-10-14 데굴님 확정, 기본 ON). 규칙은 브랜처 사전
        # `peer_yongsin_mobility_rules` 절 — OFF 또는 절 부재면 기존 결과 불변.
        self._enable_peer_mobility = enable_peer_mobility
        self._peer_mobility_rule = (
            load_peer_mobility_rule(dictionaries_dir) if enable_peer_mobility else None
        )
        # 기신 대칭 시드(2026-10-15) — 용신 시드와 같은 자리에서 합류, 길흉은 기신 품질 반전이
        # 정한다.
        self._peer_gisin_rule = (
            load_peer_mobility_rule(dictionaries_dir, GISIN_SECTION)
            if enable_peer_gisin_mobility else None
        )
        # 역할별 사건 전환 시드(2026-10-16) — 비겁 시드 다음 자리에서 합류. 기본 OFF.
        self._role_seed_cfg = (
            load_role_event_seed_config(dictionaries_dir) if enable_role_event_seed else None
        )
        self._role_seed_rule_ids = (
            frozenset(role_event_seed_rule_ids) if role_event_seed_rule_ids is not None else None
        )
        # 재물 강의(2026-10-29) — 원국 한쪽 + 운 한쪽 식상생재 횡재 발동(실험, 기본 OFF).
        self._wealth_natal_complement = enable_wealth_natal_complement
        self._wealth_storage_strict = enable_wealth_storage_strict
        # 외부 강의 번역 시드(2026-10-29 데굴님 결정) — 역할 시드 다음 자리에서 합류. 기본 OFF.
        self._career_exit_cfg = (
            load_career_exit_config(dictionaries_dir) if enable_career_exit_seed else None
        )
        self._career_exit_rule_ids = (
            frozenset(career_exit_rule_ids) if career_exit_rule_ids is not None else None
        )
        # 대운 천간 오행 경계의 교운 가중 차등(2026-12-28 데굴님 "점수, 시기 판정에도 반영") —
        # 직업 전환 사건 키의 교운 가중 α 를 가장 가까운 교운의 경계 종류(큰 경계·작은 경계·같은
        # 오행)로 바꾼다. OFF·사전 부재면 기본 α 그대로(불변).
        self._stem_set_cfg = stem_set_transition_config or (
            load_transition_config(dictionaries_dir) if enable_stem_set_transition else None
        )
        # 세운 육신별 사건 신호(2026-10-15, 교재 6장 대조) — 사전 절 부재·OFF면 불변.
        self._tamhap_mode = tamhap_mangchung_mode
        # 기본 ON 실험(2026-11-07 결혼운 강의 P1 4종)은 off 목록으로만 끈다.
        self._love = resolve_love_experiments(love_experiments, off=love_experiments_off)
        self._tamhap_rules = (
            load_tamhap_rules(dictionaries_dir) if tamhap_mangchung_mode != "off" else {}
        )
        self._tamhap_shadow: list[dict[str, Any]] = []
        # 강충 방향(2026-11-07) — None 이면 설정값(기본 shadow). off=로그도 없음.
        self._clash_direction_mode = (
            clash_direction_mode if clash_direction_mode is not None
            else period_v2_config.CLASH_DIRECTION_MODE
        )
        if self._clash_direction_mode not in period_v2_config.CLASH_DIRECTION_MODES:
            raise ValueError(f"clash_direction_mode 미지원: {self._clash_direction_mode}")
        self._clash_direction_shadow: list[dict[str, Any]] = []
        self._yearly_rules = (
            load_yearly_signal_rules(dictionaries_dir) if enable_yearly_ten_god_signals else ()
        )
        self._enable_mt2_emergence = enable_mt2_emergence
        self._enable_mt3_directional = enable_mt3_directional
        self._mt4_mode = enable_mt4_subtype
        self._enable_resource_clash_renewal = enable_resource_clash_renewal
        # MT4 shadow 진단 사이드채널(결과 payload·LLM 입력 미포함 — debug-only). score()마다 초기화.
        self.mt4_shadow: list[dict] = []
        # ── 위험 엔진 R0(RISK_ENGINE.md) — 기회 파이프라인과 독립 shadow 사이드채널 ──
        # risk_shadow는 LLM 입력·리포트·토큰에 주입하지 않는다(구조화 로그/QA 전용).
        self._risk_mode_override = risk_mode
        self.risk_shadow: list[RiskCandidate] = []
        # 요청 로컬 위험 수집 sink(감수 62차 P0③ — 싱글턴 scorer의 비동기/
        # 스레드 interleaving 오귀속 차단): score() 동안 thread-local에
        # 수집하고, EXPOSE 경로는 take_risk_shadow()(불변 tuple)만 읽는다.
        # self.risk_shadow는 레거시 QA 사이드채널로만 유지(EXPOSE 사용 금지).
        self._daewoon_hwa_mode = daewoon_hwa_mode
        # 대운 합화 시점 배경 sink — risk_shadow와 동일한 요청 로컬 패턴.
        # 싱글턴 필드로 두면 동시 요청에서 마지막 호출분에 덮인다. 이 맵은 (랭킹이 아니라)
        # 서사 렌더러가 실제로 읽을 값이므로 요청 로컬이어야 한다.
        self._dw_bg_tls = _threading.local()
        self._risk_tls = _threading.local()
        # 관계 벡터 shadow projection sink(P1-6 §12) — risk_shadow와 동일한 요청
        # 로컬 패턴: score() 동안 thread-local에 수집, take_relationship_shadow()로
        # 이 호출분의 불변 tuple만 소비한다(점수·후보·가드 어디에도 관여하지 않음).
        self._rel_shadow_tls = _threading.local()
        # shadow 컨텍스트(감수 19차 — QA·시나리오 밀도 전용): set_risk_shadow_contexts로
        # 주입하면 shadow 후보 생성에 현실 컨텍스트(선발·관계·이동)가 반영된다.
        # LLM 입력·긍정 파이프라인과 무관하며 off 모드에선 사용되지 않는다.
        # 보안 점검 S5(2026-10-24): 싱글턴 인스턴스 속성이던 컨텍스트를 thread-local 로 —
        # 동기 엔드포인트가 스레드풀에서 병렬 실행되면 다른 요청의 관계·이동 컨텍스트로
        # 채점되던 경합의 교정. set→score→clear 는 같은 워커 스레드에서 직선으로 일어난다.
        self._risk_ctx_tls = _threading.local()
        self._dictionaries_dir = dictionaries_dir  # 보조 증폭 사전(P2) 지연 로드 경로
        try:
            self._risk: RiskEngine | None = RiskEngine(dictionaries_dir)
        except FileNotFoundError:
            # fresh-clone graceful — risks/ 사전이 없으면 위험 엔진만 비활성(기존 기능 무영향).
            self._risk = None
        # 용신 품질군 차등(2026-10-15) — 모드가 켜졌을 때만 규칙을 읽고 유익형 기본 후보를
        # 브랜처에 더한다.
        self._tiering = (
            load_favorable_tiering(dictionaries_dir) if yong_tier_mode != "off" else None
        )
        self._yong_tier_mode = yong_tier_mode if self._tiering is not None else "off"
        self._brancher = TenGodEventBrancher(
            dictionaries_dir,
            extra_base_events=self._tiering.extra_base_events if self._tiering else (),
        )
        # 운↔운 충 이동형 보조 가산(2026-10-15, 선택 항목) — OFF 또는 절 부재면 불변.
        self._transit_clash_rule = (
            load_transit_clash_rule(dictionaries_dir) if enable_transit_clash_support else None
        )
        self._stage = TwelveStageModifier(dictionaries_dir)
        self._flow = LayerFlowModifier(dictionaries_dir)
        self._gate = AddendumGateModifier()
        self._relpalace = RelationPalaceEngine(dictionaries_dir)
        self._yongi = YongiQualityEngine(
            dictionaries_dir, tiering=self._tiering, tier_mode=self._yong_tier_mode,
        )
        self._exam = ExamOutcomeModifier(dictionaries_dir)
        self._career_mobility = CareerMobilityModifier(dictionaries_dir)
        self._wealth_act = WealthActivationModifier()
        self._marriage_flow = MarriageFlowModifier()
        self._ranker = EventRanker(dictionaries_dir)

    # ── 공개 API ─────────────────────────────────────────────────

    def score(
        self,
        result: ManseV2Result,
        levels: set[GanjiLevel] | None = None,
        fav_override: dict[str, str] | None = None,
        *,
        occupation_status: str | None = None,
        relationship_status: str | None = None,
        occupation_category: str | None = None,
        provenance_recorder: ProvenanceRecorder | None = None,
        today: date | None = None,
    ) -> list[EventCandidateV2]:
        """만세 결과의 운을 거버닝 스택으로 스코어링해 EventCandidateV2 목록을 산출한다.

        today 는 프로필 시점 가드 기준일(2026-11-08) — 프로필 상태(혼인·직업) 분기는 끝 연도가
        today 연도 이상인 기간에만 적용한다. None 이면 date.today().

        provenance_recorder는 P2-PROV 감사 전용이다. None이면(운영 기본) 아무것도
        기록하지 않고 기존 실행 경로·결과와 완전히 동일하다.

        위험 shadow는 호출 스레드 로컬 sink에 수집된다(감수 62차 P0③) —
        직후 take_risk_shadow()로 **이 호출분의 불변 tuple**을 얻는다.
        싱글턴 필드(self.risk_shadow)는 레거시 QA 전용이며 동시 요청에서
        마지막 호출분으로 덮일 수 있으므로 EXPOSE 경로에서 읽지 않는다.
        """
        sink: list[RiskCandidate] = []
        rel_sink: list[RelationshipShadowProjection] = []
        dw_bg_sink: dict[str, DaewoonHwaBackground] = {}
        self._risk_tls.sink = sink
        self._rel_shadow_tls.sink = rel_sink
        self._dw_bg_tls.sink = dw_bg_sink
        try:
            out = self._score_impl(
                result, levels, fav_override,
                occupation_status=occupation_status,
                relationship_status=relationship_status,
                occupation_category=occupation_category,
                provenance_recorder=provenance_recorder, today=today)
        finally:
            self._risk_tls.sink = None
            self._risk_tls.last = tuple(sink)
            self.risk_shadow = sink  # 레거시 QA 사이드채널(EXPOSE 금지)
            self._rel_shadow_tls.sink = None
            self._rel_shadow_tls.last = tuple(rel_sink)
            self._dw_bg_tls.sink = None
            self._dw_bg_tls.last = MappingProxyType(dict(dw_bg_sink))
        # C5-1(2026-10-07): 연·월 health_attention 은 건강 창 점수에서 파생(기존 규칙 후보 치환).
        # 6계층 보정·랭킹 뒤의 후처리라 다른 도메인 후보의 점수·순위는 바뀌지 않는다.
        if period_v2_config.HEALTH_WINDOW_CHANNEL_ENABLED and (
            levels is None or {GanjiLevel.YEAR, GanjiLevel.MONTH} & set(levels)
        ):
            from .health_window_channel import inject_health_window_candidates
            out = inject_health_window_candidates(result, out)
        return out

    def take_daewoon_hwa_backgrounds(self) -> Mapping[str, DaewoonHwaBackground]:
        """직전 score() 호출(같은 스레드)의 시점 배경 맵 — 불변. **소비하면 비운다.**

        **대표 선정 이후 서사 렌더러 전용.** 후보에 필드로 달지 않았으므로
        `_CANDIDATE_RANK_KEY`·eligibility·period grouping 은 이 값에 접근할 수 없다.

        take 즉시 비우는 것이 계약이다. chat_service 의 scorer 는 모듈 싱글턴이고 워커
        스레드는 재사용되므로, 남겨두면 **score() 를 부르지 않는 조기 반환 요청**
        (need_subject·too_broad·정책 응답)이 직전 요청의 배경 맵을 그대로 본다. 실측으로
        재현했다 — 요청 A 채점 후 123건, score 를 부르지 않은 다음 take 에서도 123건.
        """
        # take-and-reset — 읽기와 비우기 사이에 다른 소비자가 끼어들 여지를 두지 않는다.
        empty: Mapping[str, DaewoonHwaBackground] = MappingProxyType({})
        out = getattr(self._dw_bg_tls, "last", None) or empty
        self._dw_bg_tls.last = empty
        return out

    def take_risk_shadow(self) -> tuple[RiskCandidate, ...]:
        """직전 score() 호출(같은 스레드)의 위험 shadow — 불변 tuple.

        요청 로컬 subject_id→risk 결과 맵 구성 전용(감수 62차 P0③).

        **`take_` 라는 이름과 달리 소비하지 않는다(peek).** 저장값을 비우지 않으므로
        반복 호출은 같은 snapshot 을 돌려준다. 2026-07-31 저장소 계약 감사에서 확인:
        production 호출부는 전부 같은 함수 안에서 score() 뒤 직선으로 오고 요청당
        1회만 호출해, score 없는 후속 take 로 이전 요청 값을 읽는 경로가 없다.
        EXPOSE 파이프라인 회귀 범위가 넓어 consume 전환은 하지 않았다 — 관측 이름을
        위해 동작 계약을 바꾸는 일이 되기 때문이다.
        """
        return tuple(getattr(self._risk_tls, "last", ()) or ())

    def take_tamhap_shadow(self) -> list[dict[str, Any]]:
        """탐합망충 shadow 기록을 비우며 반환(측정 스크립트용)."""
        out, self._tamhap_shadow = self._tamhap_shadow, []
        return out

    def take_clash_direction_shadow(self) -> list[dict[str, Any]]:
        """강충 방향 shadow 기록을 비우며 반환(측정 스크립트용)."""
        out, self._clash_direction_shadow = self._clash_direction_shadow, []
        return out

    def _apply_clash_direction(
        self,
        cands: list[EventCandidateV2],
        target: LuckPillar,
        result: ManseV2Result,
        hits: list[RelationHit],
        label: str,
    ) -> list[EventCandidateV2]:
        """강충(剋沖) 방향(2026-11-07 충 강의 대조) — 운 글자가 원국 글자를 극하는 충이 가장 세다.

        조건: ①운 지지 오행이 원국 피격 지지 오행을 극한다(金→木·水→火. 土끼리는 붕충이라 제외)
        ②피격 글자가 원국에서 고립 — 그 자리를 빼면 같은 오행의 가시 글자(천간·지지 본기)가 없다
        (강의: "묘목이 약한 분"). 둘 다 맞으면 강의가 든 사건 계열(수술·사고·이별·갑자기 그만둠 →
        health_attention·relationship_change·career_change) 점수를 ×(1+CLASH_DIRECTION_BONUS).
        shadow 는 기록·로그만, apply 는 점수 반영(측정 전용 — 85사례 비교 후 데굴님 결정).
        """
        pil = result.pillars
        if pil is None or not target.branch or self._clash_direction_mode == "off":
            return cands
        luck_el = BRANCH_ELEMENT[Branch(target.branch)]
        natal_pillars = [
            (pos, p) for pos, p in (
                ("year", pil.year), ("month", pil.month), ("day", pil.day), ("hour", pil.hour),
            ) if p is not None
        ]
        struck: list[str] = []
        for h in hits:
            if h.type is not RelationType.BRANCH_CLASH:
                continue
            for ref in h.natal_refs:
                if ref.side != "natal" or not ref.branch:
                    continue
                natal_el = BRANCH_ELEMENT[Branch(ref.branch)]
                if CONTROLS[luck_el] != natal_el:
                    continue
                # 고립 — 피격 자리를 뺀 나머지 천간·지지(본기)에 같은 오행이 없다.
                others = 0
                for pos, p in natal_pillars:
                    if STEM_ELEMENT[Stem(p.stem)] == natal_el:
                        others += 1
                    if pos != ref.position and BRANCH_ELEMENT[Branch(p.branch)] == natal_el:
                        others += 1
                if others == 0:
                    struck.append(f"{ref.position}:{ref.branch}")
        if not struck:
            return cands
        struck = list(dict.fromkeys(struck))
        affected = [c for c in cands if str(c.event_key) in _CLASH_DIRECTION_EVENTS]
        self._clash_direction_shadow.append({
            "period": label, "luck_branch": target.branch, "struck": struck,
            "events": [str(c.event_key) for c in affected], "mode": self._clash_direction_mode,
        })
        _logger.info(
            "clash_direction mode=%s period=%s luck=%s struck=%s events=%s",
            self._clash_direction_mode, label, target.branch, struck,
            [str(c.event_key) for c in affected],
        )
        if self._clash_direction_mode != "apply" or not affected:
            return cands
        code = f"沖_강충_{target.branch}→{'·'.join(s.split(':')[1] for s in struck)}"
        bonus = period_v2_config.CLASH_DIRECTION_BONUS
        out: list[EventCandidateV2] = []
        for c in cands:
            if str(c.event_key) not in _CLASH_DIRECTION_EVENTS or code in c.reason_codes:
                out.append(c)
                continue
            out.append(c.model_copy(update={  # provenance-audit: not-risk (EventCandidateV2)
                "score": round(c.score * (1.0 + bonus)),
                "reason_codes": [*c.reason_codes, code],
                "contributions": {**c.contributions, "clash_direction": bonus},
            }))
        return out

    def _apply_tamhap_mangchung(
        self,
        cands: list[EventCandidateV2],
        target: LuckPillar,
        result: ManseV2Result,
        fav_map: dict[str, str],
        hits: list[RelationHit],
        stack: list[tuple[LuckLayer, LuckPillar]],
        label: str,
    ) -> list[EventCandidateV2]:
        """탐합망충(貪合忘沖) — 운 충의 구성 지지가 같은 기간 육합으로 묶이면 이동 발동 약화.

        통설(2026-10-25 조사): 합이 충을 자동 해소하는 것이 아니라 월령·뿌리·거리·완성도를 비교한다.
        그래서 육합 판정(`resolve_branch_hap`)이 tier none 이 아닌(confirmed/conditional) 경우에만
        '묶임'으로 본다. 대상은 사전 `relationAlso: six_combination` 규칙의 사건(career_change·
        relocation)이며 감점은 사전 값(-0.2/-0.25)을 점수에 곱한다. shadow 모드는 기록만.
        """
        if result.pillars is None or not target.branch:
            return cands
        clash_hits = [h for h in hits if h.type is RelationType.BRANCH_CLASH]
        if not clash_hits:
            return cands
        # 충 구성 지지(운 지지·맞은 원국 지지)가 원국·운 스택의 다른 지지와 육합 짝인가.
        # 합 자체의 월령 조건(化神 왕·상·휴 — 사·수(囚)면 합이 충을 붙잡을 힘이 없다)만 본다:
        # `resolve_branch_hap` 의 등급은 '구성 지지가 충을 받음'을 방해로 쳐서(P0-5) 여기서는
        # 항상 none 이 되므로 쓰지 않는다 — 탐합망충은 바로 그 충·합 경쟁을 묻는 판정이다.
        pil = result.pillars
        natal_branches = [
            x.branch for x in (pil.year, pil.month, pil.day, pil.hour) if x is not None
        ]
        pool = list(dict.fromkeys(
            [*natal_branches, *(p.branch for _, p in stack if p.branch)]
        ))
        month_branch = Branch(pil.month.branch)
        bound: list[str] = []
        for h in clash_hits:
            struck = [ref.branch for ref in h.natal_refs if ref.side == "natal" and ref.branch]
            for member in dict.fromkeys([target.branch, *struck]):
                for other in pool:
                    if other == member:
                        continue
                    elem = SIX_COMBINATIONS.get(frozenset({Branch(member), Branch(other)}))
                    if elem is None:
                        continue
                    season = season_state(elem, month_branch)
                    if season in ("qiu", "si"):
                        continue  # 합이 월령을 잃어 충을 붙잡지 못함
                    bound.append(f"{member}{other}合({elem.value}·{season})")
        if not bound:
            return cands
        bound = list(dict.fromkeys(bound))
        affected = [c for c in cands if str(c.event_key) in self._tamhap_rules]
        self._tamhap_shadow.append({
            "period": label, "luck_branch": target.branch, "bound_by": bound,
            "events": [str(c.event_key) for c in affected], "mode": self._tamhap_mode,
        })
        _logger.info(
            "tamhap_mangchung mode=%s period=%s luck=%s bound_by=%s events=%s",
            self._tamhap_mode, label, target.branch, bound, [str(c.event_key) for c in affected],
        )
        if self._tamhap_mode != "apply" or not affected:
            return cands
        code = f"合_탐합망충_{target.branch}:{'·'.join(bound)}"
        out: list[EventCandidateV2] = []
        for c in cands:
            delta = self._tamhap_rules.get(str(c.event_key))
            if delta is None or code in c.reason_codes:
                out.append(c)
                continue
            out.append(c.model_copy(update={  # provenance-audit: not-risk (EventCandidateV2)
                "score": max(0, round(c.score * (1.0 + delta))),
                "reason_codes": [*c.reason_codes, code],
                "contributions": {**c.contributions, "tamhap_mangchung": delta},
            }))
        return out

    def take_relationship_shadow(self) -> tuple[RelationshipShadowProjection, ...]:
        """직전 score() 호출(같은 스레드)의 관계 탐지 불변 projection(P1-6 §12).

        관계 벡터 sidecar 전용 — 후보·점수·LLM 입력 경로에서 읽지 않는다.

        **`take_` 라는 이름과 달리 소비하지 않는다(peek).** `take_risk_shadow` 와 같은
        계약이며 같은 감사에서 확인했다. sidecar 는 요청당 1회만 조회하고 take 이후
        재조회하지 않는다.
        """
        return tuple(getattr(self._rel_shadow_tls, "last", ()) or ())

    def _score_impl(
        self,
        result: ManseV2Result,
        levels: set[GanjiLevel] | None = None,
        fav_override: dict[str, str] | None = None,
        *,
        occupation_status: str | None = None,
        relationship_status: str | None = None,
        occupation_category: str | None = None,
        provenance_recorder: ProvenanceRecorder | None = None,
        today: date | None = None,
    ) -> list[EventCandidateV2]:
        self.mt4_shadow = []  # MT4 shadow 진단 사이드채널 초기화(이번 호출분만)
        if result.pillars is None or result.luck_cycles is None:
            return []
        today_year = (today or date.today()).year  # 프로필 시점 가드 기준 연도
        wanted = levels or set(GanjiLevel)
        fav_map = fav_override if fav_override is not None else favorability_map(result)
        capacity = analyze_wealth_capacity(result)  # 원국 횡재 그릇(1회 — 발동 가산 배율)
        marriage_flow = analyze_marriage_flow_natal(result)  # 원국 비식재 결혼 그릇(1회)
        idx = _StackIndex(result)
        out: list[EventCandidateV2] = []
        if GanjiLevel.DAEWOON in wanted:
            for dwi in result.luck_cycles.daewoon_table:
                label = f"{dwi.approx_start_date.year}~{dwi.approx_end_date.year}"
                out += self._score_target(
                    result, GanjiLevel.DAEWOON, label, _daewoon_pillar(dwi), idx, fav_map,
                    occupation_status, relationship_status, capacity, marriage_flow,
                    occupation_category, provenance_recorder, today_year=today_year,
                )
        for level, pillars in (
            (GanjiLevel.YEAR, result.luck_cycles.yearly_luck),
            (GanjiLevel.MONTH, result.luck_cycles.monthly_luck),
            (GanjiLevel.DAY, result.luck_cycles.daily_luck),
        ):
            if level in wanted:
                for p in pillars:
                    out += self._score_target(
                        result, level, p.label, p, idx, fav_map,
                        occupation_status, relationship_status, capacity, marriage_flow,
                        occupation_category, provenance_recorder, today_year=today_year,
                    )
        return sorted(out, key=_rank_key)

    def score_years(
        self,
        result: ManseV2Result,
        years: list[int],
        fav_override: dict[str, str] | None = None,
        *,
        occupation_status: str | None = None,
        relationship_status: str | None = None,
        occupation_category: str | None = None,
        today: date | None = None,
    ) -> list[EventCandidateV2]:
        """지정 세운 연도를 직접 스코어링한다(용신 검증용 — 과거 연도 포함)."""
        self.mt4_shadow = []  # MT4 shadow 진단 사이드채널 초기화(이번 호출분만)
        self.risk_shadow = []  # 위험 shadow 사이드채널 초기화(이번 호출분만)
        if result.pillars is None or result.luck_cycles is None:
            return []
        today_year = (today or date.today()).year  # 프로필 시점 가드 기준 연도
        fav_map = fav_override if fav_override is not None else favorability_map(result)
        capacity = analyze_wealth_capacity(result)
        marriage_flow = analyze_marriage_flow_natal(result)
        idx = _StackIndex(result)
        out: list[EventCandidateV2] = []
        for y in years:
            p = idx.sewoon_by_year.get(y)
            if p is None:
                continue
            out += self._score_target(
                result, GanjiLevel.YEAR, p.label, p, idx, fav_map,
                occupation_status, relationship_status, capacity, marriage_flow,
                occupation_category, today_year=today_year,
            )
        return sorted(out, key=_rank_key)

    # ── 레거시 호환 API (다운스트림 DTO) ─────────────────────────

    def score_legacy(
        self,
        result: ManseV2Result,
        levels: set[GanjiLevel] | None = None,
        fav_override: dict[str, str] | None = None,
        *,
        occupation_status: str | None = None,
        relationship_status: str | None = None,
        today: date | None = None,
    ) -> list[EventCandidate]:
        """score()를 레거시 EventCandidate 목록으로 변환(다운스트림 호환)."""
        return [to_legacy_candidate(c) for c in self.score(
            result, levels, fav_override,
            occupation_status=occupation_status, relationship_status=relationship_status,
            today=today,
        )]

    def score_legacy_years(
        self,
        result: ManseV2Result,
        years: list[int],
        fav_override: dict[str, str] | None = None,
        *,
        occupation_status: str | None = None,
        relationship_status: str | None = None,
        today: date | None = None,
    ) -> list[EventCandidate]:
        """score_years()를 레거시 EventCandidate 목록으로 변환(용신 검증 호환)."""
        return [to_legacy_candidate(c) for c in self.score_years(
            result, years, fav_override,
            occupation_status=occupation_status, relationship_status=relationship_status,
            today=today,
        )]

    def score_legacy_personalized(
        self,
        result: ManseV2Result,
        levels: set[GanjiLevel] | None = None,
        fav_override: dict[str, str] | None = None,
        *,
        signature: list[LifeEventRow] | None = None,
        reality_context: RealityContext | None = None,
        cohort: CohortStats | None = None,
        occupation_status: str | None = None,
        relationship_status: str | None = None,
        occupation_category: str | None = None,
        today: date | None = None,
    ) -> list[EventCandidate]:
        """score() → LifeFitRanker(개인 시그니처·코호트·현실 맥락) → 레거시 후보.

        시그니처·맥락·코호트가 전부 없으면 score_legacy()와 동치(LEI 필드 0). subject_id로 조회한
        개인 시그니처·코호트가 있으면 LEI 정렬축(life_fit>confidence>personal_match>score)이 출력에
        반영된다(다운스트림 정렬도 LEI-aware). DB 게이트는 호출 서비스가 담당.

        occupation_status·relationship_status는 user_profile_event_gate 분기에, occupation_category
        (O0x)는 특수직군 충형 길화(자료 9-6)에 쓰인다(미입력이면 보정 없음 — 규칙11). today 는
        프로필 시점 가드 기준일(과거 연도 후보엔 현재 상태 미적용, 2026-11-08).

        reality_context(apply_life_fit 의 직업·교제 life_fit 가산)는 2026-11-08 현재 어떤 운영
        호출자도 넘기지 않는다(미배선) — 넘기면 LEI 정렬축이 바뀌므로 배선은 별도 승인 사항.
        """
        v2 = self.score(
            result, levels, fav_override,
            occupation_status=occupation_status, relationship_status=relationship_status,
            occupation_category=occupation_category, today=today,
        )
        v2 = LifeFitRanker().rank(
            v2, signature=signature, reality_context=reality_context, cohort=cohort,
            glyph_context=GlyphContext.from_result(result) if signature else None,
        )
        return [to_legacy_candidate(c) for c in v2]

    @staticmethod
    def readable_path(candidate: EventCandidate) -> list[str]:
        """후보 근거 경로(reason_codes) → 사람용 한글 경로."""
        return reason_codes_ko(candidate.evidence_path)

    # ── 한 시점 스코어링 ──────────────────────────────────────────

    def _score_target(
        self,
        result: ManseV2Result,
        level: GanjiLevel,
        label: str,
        target: LuckPillar,
        idx: _StackIndex,
        fav_map: dict[str, str],
        occupation_status: str | None,
        relationship_status: str | None,
        capacity: WealthCapacity,
        marriage_flow: MarriageFlowNatal,
        occupation_category: str | None = None,
        provenance_recorder: ProvenanceRecorder | None = None,
        today_year: int | None = None,
    ) -> list[EventCandidateV2]:
        """거버닝 스택으로 한 시점의 후보를 만들고 6계층 보정을 적용한다.

        today_year 는 프로필 시점 가드(게이트·충돌 해결기 프로필 플래그) 기준 연도 — None 이면
        가드 없음(단위 테스트·구 호출자).

        provenance_recorder가 있으면 base 기여(brancher)와 대운 합화 배경 보정을
        **실제 파이프라인 위치에서** 관측한다. 계산에는 개입하지 않는다.
        """
        stack = idx.stack_for(level, label, target)
        if not stack:
            return []
        # 동일계열 집중(운 간여지동) 배율은 채점 대상 층에만 — 배경층 일괄 증폭 방지.
        target_layer = _LEVEL_TO_LAYER[level]
        signals = [
            s
            for layer, pillar in stack
            for s in self._brancher.collect_from_pillar(
                pillar, layer, is_target=layer is target_layer,
                # 지장간 신호(shadow)는 채점 대상 기둥만
                day_master=result.pillars.day_master if result.pillars else None,
            )
        ]
        # ── 위험 엔진 R0 shadow(RISK_ENGINE.md) — reducer·모디파이어 이전 원시 신호 소비 ──
        # 긍정 후보가 없어도(아래 조기 반환) 위험 근거는 남아야 하므로 조기 반환보다 앞에
        # 둔다. OFF면 아무 계산도 하지 않아 기존 결과가 byte-identical이다(수집은 읽기 전용 —
        # cands·signals를 변형하지 않는다).
        self._collect_risk_shadow(result, level, label, target, signals, fav_map)
        if not signals:
            return []
        # 사건 '종류'는 십성(세운·월운)이 결정한다 — 합화는 여기(라벨 생성기)에 넣지 않는다.
        cands = self._brancher.branch(
            signals, label, provenance_recorder=provenance_recorder
        )
        # MT1 — 일간 干合 배우자성 awareness seed '생성'(modifier 아님, feature flag·기본 OFF).
        # branch 직후 합류시켜 이후 6계층 보정·랭킹·soft_cap을 동일하게 거친다.
        if self._enable_mt1_awareness:
            cands = [
                *cands,
                *produce_mt1_awareness_seeds(target, result, fav_map, marriage_flow.gender, label),
            ]
        # 연애운 P1-1(2026-10-25, 실험): 여성 편관 운 → 새 인연·관계 변동 시드(남 편재 30 과 대칭).
        if self._love["female_qisha_partner"]:
            cands = merge_role_event_seeds(
                cands,
                produce_female_qisha_seeds(
                    signals, target_layer, result, marriage_flow.gender, label,
                ),
            )
        # 결혼운 강의 7편(2026-11-07, 기본 ON): 여성 관인상생 인성 운 시드 / 남성 비겁 운 관계 변동
        # 시드.
        if self._love["female_officer_resource"]:
            cands = merge_role_event_seeds(
                cands,
                produce_female_officer_resource_seeds(
                    signals, target_layer, result, marriage_flow.gender, label,
                ),
            )
        if self._love["male_peer_breaks_wealth"]:
            cands = merge_role_event_seeds(
                cands,
                produce_male_peer_breaks_wealth_seeds(
                    signals, target_layer, result, marriage_flow.gender, label,
                ),
            )
        # 이별운 강의(2026-10-29, 실험 OFF) — 원국 글자 × 운 글자 관계 변동 시드.
        # 켜진 키가 없으면 무동작.
        cands = merge_role_event_seeds(
            cands,
            produce_love_separation_seeds(signals, target_layer, result, label, self._love),
        )
        # 비겁 용신 × 비겁 유입 → career_change 시드(2026-10-14). 브랜처 직후 합류 → 6계층 보정·랭킹
        # 공통 적용(관성 충 등 다른 작용이 뒤에서 풀이를 바꿀 수 있어야 한다는 데굴님 지시).
        for _peer_rule in (self._peer_mobility_rule, self._peer_gisin_rule):
            if _peer_rule is not None:
                cands = merge_peer_mobility_seeds(
                    cands,
                    produce_peer_mobility_seeds(
                        signals, target_layer, result, fav_map, label, _peer_rule,
                    ),
                )
        # 식상+관성 운 × 이동 동반 신호(역마·충·합) → relocation 시드(2026-11-18). 비겁 이동 시드와
        # 같은 자리에서 합류 — 뒤 계층 보정·충돌 해결을 그대로 거친다.
        if self._relocation_mobility_rule is not None:
            cands = merge_relocation_mobility_seeds(
                cands,
                produce_relocation_mobility_seeds(
                    signals, target_layer, target, result, label,
                    self._relocation_mobility_rule,
                ),
            )
        # 역할별 사건 전환 시드(2026-10-16 데굴님 확정) — 사흉신 용신 운·사길신 기신 운의 사건
        # 후보를 더해 순위로 전환한다. 브랜처 기본 가지는 불변, OFF 면 불변.
        if self._role_seed_cfg is not None:
            cands = merge_role_event_seeds(
                cands,
                produce_role_event_seeds(
                    signals, target_layer, result, fav_map, label, self._role_seed_cfg,
                    rule_ids=self._role_seed_rule_ids,
                ),
            )
        # 외부 강의 번역 시드(2026-10-29) — 원국 천간 정관×운 상관(환경형)·원국 천간 상관×운 정관
        # (자기형)·겁재 역할 무관 이동·편인 휴직(career_leave). 병합 규칙은 역할 시드와 같다.
        if self._career_exit_cfg is not None:
            cands = merge_role_event_seeds(
                cands,
                produce_career_exit_seeds(
                    signals, target_layer, result, fav_map, label, self._career_exit_cfg,
                    rule_ids=self._career_exit_rule_ids,
                ),
            )
        if not cands:
            return []
        # 세운 육신별 사건 신호(2026-10-15) — 겁재 관살 완화·운 천간합 동육신 가중·인재 합 투기·
        # 관성년 장소 변경·식상년 인연 교체. 배율·가산·약한 시드(시드 극성은 뒤 계층이 덮어쓴다).
        if self._yearly_rules:
            cands = apply_yearly_ten_god_signals(
                cands, signals=signals, target_layer=target_layer, target=target, result=result,
                hits=self._relation_hits(result, level, target), rules=self._yearly_rules,
                period=label,
            )
        # 배우자성 성별 가중(③) — 남=재성·여=관성. 반대 성별 별만으로 뜬 결혼신호를 amplifier 전에
        # 약화(남:정관 단독=직위·자식 / 여:재성 단독=시댁). base 교정이라 브랜칭 직후 적용.
        cands = apply_marriage_gender_weight(cands, marriage_flow.gender)
        # 12운성 상태 — 스택 각 층 지지 운성.
        stage_by_layer = {
            layer: st
            for layer, pillar in stack
            if (st := _stage_of(pillar)) is not None
        }
        cands = self._stage.apply(cands, stage_by_layer)
        cands = self._flow.apply(cands, signals)
        # 게이트 — 스택 전체 십성, 층위, 공망, 프로필.
        present_gods = {s.ten_god for s in signals}
        layers = {layer for layer, _ in stack}
        hits = self._relation_hits(result, level, target)
        # 공망 자극 종류 분리(2026-08-21 확정 의미론) — 충발만 지연, 전실·합은 신호만.
        # 글자 쌍·궁위를 함께 보존한다 — 쌍이 없으면 LLM이 공망지를 다른 지지로
        # 오지목한다(실측: 시지 巳 공망을 '일지 亥 공망'으로 작문).
        void_kinds: set[str] = set()
        void_pairs: dict[str, str] = {}
        for h in hits:
            if h.type is RelationType.VOID_TRIGGER_CLASH:
                void_kinds.add("clash")
            elif h.type is RelationType.VOID_FILL:
                void_kinds.add("fill")
                nb = h.natal_refs[0] if h.natal_refs else None
                if nb is not None and nb.branch:
                    void_pairs.setdefault(
                        "fill", f"{nb.branch}({_VOID_POS_KO.get(nb.position, nb.position)})"
                    )
            elif h.type is RelationType.VOID_RELEASE_COMBINE:
                void_kinds.add("combine")
                nb = h.natal_refs[0] if h.natal_refs else None
                if h.luck_ref.branch and nb is not None and nb.branch:
                    void_pairs.setdefault(
                        "combine",
                        f"{h.luck_ref.branch}-{nb.branch}"
                        f"({_VOID_POS_KO.get(nb.position, nb.position)})",
                    )
        void_active = bool(void_kinds)
        gate_ctx = GateContext(
            present_gods=present_gods, layers=layers, void_active=void_active,
            void_kinds=void_kinds, void_pairs=void_pairs,
            occupation_status=occupation_status, relationship_status=relationship_status,
            today_year=today_year,
        )
        cands = self._gate.apply(cands, gate_ctx)
        # 발동·궁성 — 해당 시점 관계 적중(+ 일지 복음 발동: 운 지지=원국 일지).
        layer = target_layer
        activations = (
            _activations(hits, layer, result) + _bokeum_activations(result, target, layer)
        )
        # P1-6 §12 — 관계 벡터 shadow projection 수집(읽기 전용 — cands·hits·
        # activations를 변형하지 않고 primitive만 복사한다. 탐지 재호출 0).
        rel_shadow_sink = getattr(self._rel_shadow_tls, "sink", None)
        if rel_shadow_sink is not None:
            rel_shadow_sink.append(RelationshipShadowProjection(
                layer=layer.value, label=label,
                luck_stem=target.stem, luck_branch=target.branch,
                activations=tuple(RelationActivationProjection(
                    kind=a.kind.value, palace=a.palace.value, layer=a.layer.value,
                    position=a.position, hap_subtype=a.hap_subtype,
                    element=a.element,
                ) for a in activations),
                spouse_palace_clashed=any(
                    h.type is RelationType.BRANCH_CLASH
                    and any(r.position == "day" for r in h.natal_refs)
                    for h in hits
                ),
            ))
        day_el = (
            str(STEM_ELEMENT[Stem(result.pillars.day.stem)])
            if self._mt4_mode != "off" and result.pillars and result.pillars.day
            else ""
        )
        # 인성 동요 신호(feature flag) — 원국 십성군 세력 %는 약근 게이트 판정용.
        group_powers = (
            dict(result.force_analysis.ten_gods.groups)
            if self._enable_resource_clash_renewal and result.force_analysis is not None
            else None
        )
        cands = self._relpalace.apply(
            cands, activations,
            mt4_mode=self._mt4_mode, gender=marriage_flow.gender,
            day_element=day_el, shadow_sink=self.mt4_shadow,
            renewal_enabled=self._enable_resource_clash_renewal,
            ten_god_group_powers=group_powers,
            # 연애운 실험(2026-10-25): new_relationship 일지 HAP·복음 편입 / 원국 합 과다 감쇠.
            new_relationship_palace=self._love["new_relationship_palace"],
            day_hap_damping=(
                hap_overload_damping(result) if self._love["hap_overload_damping"] else 1.0
            ),
        )
        # 연애운 P1-3(2026-10-25, 실험): 배우자성 약 + 대운 오행이 배우자성 오행 → 결혼 배경 가산.
        if self._love["partner_element_daewoon"]:
            cands = apply_partner_element_daewoon(cands, stack, result, marriage_flow.gender)
        # 결혼운 강의 7편(2026-11-07, 기본 ON): 배우자성 운 × 일지 합 동반 ×1.15 / 월지 충 동반
        # 태그.
        if self._love["partner_star_hap_confluence"]:
            cands = apply_partner_star_hap_confluence(cands, marriage_flow.gender)
        if self._love["month_clash_partner_tag"]:
            cands = apply_month_clash_partner_tag(cands, marriage_flow.gender)
        # 운↔운 충(대운↔월운 등) — 이동형 후보 보조 가산(2026-10-15 승인, 기본 OFF). 궁위 관계
        # 보정과 같은 raw 단계에 둔다(용신 배율 앞). 후보당 1회·쌍 전부를 reason 1건에 기록.
        if self._transit_clash_rule is not None:
            cands = apply_transit_clash_support(
                cands, transit_clashes(stack), self._transit_clash_rule,
            )
        # 용신 품질 — 시점 유입 글자 오행의 용기신 역할. 본 천간이 합화(化)면 化神 오행으로 길흉
        # 판단(生剋制化 우선 — 사건 종류는 불변, 길흉만 化神 기준). 대운 배경 합화는 제외(국소).
        # 生剋制化 우선순위(化 > 制): 합화면 化神 길흉, 아니면 합거(기신 무력화) 여부를 본다.
        hwa_el = _target_hwa_element(target, result, fav_map)
        stem_bound = _target_stem_bound(target, result, fav_map) if hwa_el is None else False
        role = _period_role(target, fav_map, stem_element=hwa_el, stem_bound=stem_bound)
        # P1 합 완화(2026-09-18): 점수 채널(polarity_role→yongi)은 위 기존 판정 그대로 두고,
        # 아래 _apply_hap_mitigation이 길흉 채널(favorability)만 완화 역할 기준으로 다시 잰다.
        # 천간 합거의 '제거→완화' 통일도 길흉 채널에서만 나타난다(잔존 약흉) — 점수·순위 불변.
        _hap_on = period_v2_config.HAP_MITIGATION_ENABLED
        # 접힘 전 천간/지지 역할 라벨 보존(P0-1) — NEUTRAL이어도 evidence는 남긴다(INV-E).
        stem_lbl, branch_lbl = _period_role_labels(
            target, fav_map, stem_element=hwa_el, stem_bound=stem_bound
        )
        role_labels = {"stem_role": stem_lbl, "branch_role": branch_lbl}
        if role is not PolarityRole.NEUTRAL:
            note = (
                f"HWA_길흉_{hwa_el}" if hwa_el
                else ("制_합거_흉무력화" if stem_bound else "")
            )
            cands = [  # provenance-audit: not-risk (EventCandidateV2)
                c.model_copy(update={
                    "polarity_role": role,
                    **role_labels,
                    **({"reason_codes": [*c.reason_codes, note]} if note else {}),
                })
                for c in cands
            ]
            cands = self._yongi.apply(cands)
        else:
            cands = [  # provenance-audit: not-risk (EventCandidateV2)
                c.model_copy(update=role_labels) for c in cands
            ]
        # P1 합 완화(2026-09-18) — 합거로 묶인 흉 글자의 유불리를 한 단계 완화하고, 합 결과가
        # 관이면 관 계열 후보에 관운 강화를 더한다. favorability(fav_adj)만 — 점수·순위 불변.
        if _hap_on:
            cands = _apply_hap_mitigation(cands, target, result, fav_map, hwa_el, role)
            # 4번(2026-09-18 승인) — 運破格·기신 성국 배경 감점(favorability만, 점수·순위 불변).
            cands = _apply_structure_background(cands, target, result, fav_map)
        if period_v2_config.STRUCTURE_BACKGROUND_ENABLED:
            # A2(2026-09-18 승인) — 충근·개두절각·통관 부재·구응 손상·특수격 역행(favorability만).
            cands = _apply_luck_structure_flags(cands, target, result, fav_map)
        if period_v2_config.DOUBLE_CLASH_FLAG_ENABLED:
            # 이중 충(2026-10-15, 교재 2장·기타절 '원국 충이 있는데 운이 또 충하면 큰 화·충 둘은
            # 불가') — favorability 만 소폭 감점, 점수·순위·사건 종류 불변.
            cands = _apply_double_clash_flag(cands, target, result, hits)
        if self._tamhap_rules:
            # 탐합망충(2026-10-25 P0-4) — shadow 는 기록만, apply 는 이동형 후보 점수 감산
            # (측정 전용).
            cands = self._apply_tamhap_mangchung(
                cands, target, result, fav_map, hits, stack, label,
            )
        # 강충 방향(2026-11-07) — shadow 는 기록만, apply 는 수술·이별·퇴직 계열 가산(측정 전용).
        cands = self._apply_clash_direction(cands, target, result, hits, label)
        # 시험·합격·취업 결과 길흉 — 십성 구조 합·불 패턴으로 favorability만 보정(점수 불변,
        # 자료 9-3·9-4). 극성 NEUTRAL이어도 적용되도록 yongi 블록 밖에서 호출한다.
        cands = self._exam.apply(cands, present_gods)
        # 직업운 결과 길흉 — 특수직군 충형 길화(9-6) + 천충지충 퇴직 리스크(13-1). favorability만.
        cands = self._career_mobility.apply(cands, CareerMobilityContext(
            present_gods=present_gods,
            activation_kinds={a.kind.value for a in activations},
            stem_clash=_has_stem_clash(target.stem, result),
            branch_clash=any(h.type is RelationType.BRANCH_CLASH for h in hits),
            occupation_category=occupation_category,
        ))
        # 횡재 발동 — 원국 그릇 × 운 완성(재성국/충개고/투간/식상생재)을 재물 후보에 보수 가산.
        cands = self._wealth_act.apply(
            cands, capacity, self._wealth_activations(result, stack, capacity),
        )
        # 비식재 흐름 결혼 발동 — 원국 비식재 그릇 × 운 식재/재생관 보강을 결혼·관계 후보에 보수
        # 가산(증폭만). 시점 십성군을 그룹값으로 환원해 발동 판정.
        present_groups = {_GROUP_OF[g] for g in present_gods if g in _GROUP_OF}
        cands = self._marriage_flow.apply(
            cands, marriage_flow,
            detect_marriage_flow_activations(present_groups, marriage_flow.gender),
        )
        # MT2 — 일지 투출 글자 운 회귀 증폭(증폭만·feature flag·기본 OFF). 회귀 글자가 일지 충에
        # 관여하면 긍정 증폭하지 않고 stability 하향 태그만 남긴다(spouse_palace_clashed).
        if self._enable_mt2_emergence:
            spouse_palace_clashed = any(
                h.type is RelationType.BRANCH_CLASH
                and any(r.position == "day" for r in h.natal_refs)
                for h in hits
            )
            cands = MarriageEmergenceModifier.apply(
                cands, analyze_marriage_emergence_natal(result),
                target.stem, spouse_palace_clashed,
            )
        # MT3 — 방합이 일지(배우자궁)를 물면 관계 후보에 태그만 부여(점수 무변경·증폭 아님,
        # feature flag·기본 OFF). 런타임 점수 보강은 relation_palace(HAP/DAY)가 이미 처리한다.
        if self._enable_mt3_directional:
            cands = apply_mt3_directional_tags(cands, hits, result, marriage_flow.gender)
        # 대운 합화 체용 배경 — 대운 化神의 용기신 역할로 성패율에 약한 배경 보정(직접 치환 아님).
        dw_role = _daewoon_hwa_role(stack, result, fav_map)
        # 시점 배경 수집 — 모드와 무관하게 채운다. 맵 계산이 대표 선정 전이어도 무방하며,
        # 중요한 것은 **소비가 선정 이후에만 가능하고 선별 경로로 전달되지 않는 것**이다.
        _dw_sink = getattr(self._dw_bg_tls, "sink", None)
        if _dw_sink is not None:
            _dw_sink[label] = derive_daewoon_hwa_background(dw_role)
        cands = _apply_daewoon_hwa_background(
            cands, dw_role,
            provenance_recorder=provenance_recorder,
            period=label,
            daewoon_occurrence_id=_daewoon_occurrence_id(stack),
            mode=self._daewoon_hwa_mode,
        )
        # 증거 등급·충돌 해결(랭커의 등급 보너스도 raw 누적의 일부).
        rank_ctx = _rank_context(
            activations, present_gods, cands, occupation_status, relationship_status,
            profile_active=not is_past_period(label, today_year),
        )
        ranked = self._ranker.rank(cands, rank_ctx)
        # 포화 제어 — 단계별 하드 클램프를 없앤 누적 raw에 최종 soft_cap만 적용(매달 100 포화 해소,
        # 순위 보존). raw_score에 cap 전 누적을 남겨 2차 계열 인지 감쇠의 계측으로 쓴다.
        capped = [_apply_soft_cap(c) for c in ranked]
        # 교운 가중 복원(2026-06-23) — 전환성 이벤트는 교운일 근접도로 raw_score(랭킹축, 비포화)에
        # 곱셈 배율을 가산 기여로 반영한다. 구 EventScorer의 daewoonTransition 신호 가중이 21키
        # 재설계에서 누락된 회귀 복원. 유력 달 판정은 strength_rank(raw_total=raw_score)로 가므로
        # 이 보정이 직접 반영된다. display score·activation(포화 채널)은 base raw 기준 그대로 둬
        # 변별·포화 특성을 보존한다(사건 종류·극성 불변). 대운 후보는 midpoint=None으로 제외.
        midpoint = _period_midpoint(level, label)
        if midpoint is None or not idx.jiao_dates:
            return capped
        # 대운 천간 오행 경계 차등(2026-12-28) — 가장 가까운 교운이 큰 경계·작은 경계·같은 오행
        # 가운데 무엇인지로 직업 전환 사건 키의 α 를 정한다(설정 없으면 None → 기본 α).
        stem_kind = (
            nearest_jiao_kind(midpoint, idx.stem_jiao_kinds())
            if self._stem_set_cfg is not None else None
        )
        boosted: list[EventCandidateV2] = []
        for c in capped:
            stem_alpha = transition_alpha(self._stem_set_cfg, str(c.event_key.value), stem_kind)
            if stem_alpha is None:
                new_raw, w = daewoon_transition_boost(
                    c.raw_score, midpoint, idx.jiao_dates, c.event_key,
                )
            else:
                new_raw, w = daewoon_transition_boost(
                    c.raw_score, midpoint, idx.jiao_dates, c.event_key, alpha=stem_alpha,
                )
            if w <= 0.0:
                boosted.append(c)
                continue
            delta = round(new_raw - c.raw_score, 2)
            codes = [*c.reason_codes, f"DAEWOON_TRANSITION_BOOST_{w:.2f}"]
            if stem_alpha is not None and stem_kind in (KIND_SET, KIND_ELEMENT):
                codes.append(f"STEM_PHASE_BOUNDARY_{stem_kind.upper()}")
            # provenance-audit: not-risk (EventCandidateV2)
            boosted.append(c.model_copy(update={
                "raw_score": round(new_raw, 2),
                "contributions": {**c.contributions, "daewoon_transition": delta},
                "reason_codes": codes,
            }))
        return boosted

    def _relation_hits(
        self, result: ManseV2Result, level: GanjiLevel, target: LuckPillar
    ) -> list[RelationHit]:
        """시점 기둥의 합충형파해·공망 적중."""
        assert result.pillars is not None
        return relation_hits(
            level, target.stem, target.branch,
            target.relations_to_chart, target.gongmang_activation, result.pillars,
        )

    # ── 위험 엔진 R0 shadow (RISK_ENGINE.md) ─────────────────────

    def _active_risk_mode(self) -> RiskEngineMode:
        """유효 위험 모드 — 생성자 강제값 우선, 없으면 config를 호출 시점에 읽는다."""
        raw = self._risk_mode_override
        if raw is None:
            from . import risk_engine_config
            raw = risk_engine_config.RISK_ENGINE_MODE
        try:
            return RiskEngineMode(raw)
        except ValueError:
            return RiskEngineMode.OFF  # 미상 값은 안전하게 OFF(byte-identical)로 처리.

    def set_risk_shadow_contexts(
        self,
        selection_context: SelectionContext | None = None,
        selection_contexts: list[SelectionContext] | None = None,
        relationship_contexts: list[RelationshipContext] | None = None,
        mobility_contexts: list[MobilityContext] | None = None,
        health_contexts: list[HealthContext] | None = None,
        legal_contexts: list[LegalProcessContext] | None = None,
    ) -> None:
        """shadow 후보 생성용 현실 컨텍스트 주입(감수 19·21차 — QA·시나리오 밀도 전용).

        프로필·질문 컨텍스트가 확인된 시나리오의 위험 밀도를 실측하기 위한 통로다.
        긍정 파이프라인·LLM 입력에는 어떤 영향도 없다(risk_shadow 사이드채널 한정).
        """
        self._risk_ctx_tls.ctx = {
            "selection_context": selection_context,
            "selection_contexts": selection_contexts,
            "relationship_contexts": relationship_contexts,
            "mobility_contexts": mobility_contexts,
            "health_contexts": health_contexts,
            "legal_contexts": legal_contexts,
        }

    def _risk_shadow_ctx(self) -> dict:
        """이 스레드에 주입된 현실 컨텍스트(없으면 전부 None)."""
        return getattr(self._risk_ctx_tls, "ctx", None) or {}

    @staticmethod
    def _yeokma_reference_sets(result: ManseV2Result) -> dict[str, set[str]]:
        """기준 지지별 실제 역마 글자 — 삼합국 상대 계산(사고수 확장 2026-07-23).

        글자살(寅申巳亥 보유)로 판정하지 않는다(승인 조건 1). relativeStarMatch 룰이
        이 집합과 피자극 글자를 대조한다. pillars 부재 시 빈 dict(fail-closed).

        기준 자리는 공용 상수(SELF_SINSAL_BASE_SLOTS — 2026-11-21 부터 연지·일지)를 따른다.
        위험 사전 룰의 reference 목록('day_branch'·'year_branch')은 그대로이고, 사실 쪽이 상수에 든
        자리의 키만 낸다(2026-11-12~20 에는 일지만이라 'year_branch' 키가 없었다 — 감수 해시로
        잠긴 사전은 불변).
        """
        pillars = result.pillars
        if pillars is None:
            return {}
        from .relationship_relative_sinsal import get_relative_sinsal
        out: dict[str, set[str]] = {}
        for slot, _label, base in self_sinsal_bases(
            pillars.year.branch if pillars.year is not None else None,
            pillars.day.branch if pillars.day is not None else None,
        ):
            out[f"{slot}_branch"] = {
                b.value for b in Branch
                if get_relative_sinsal(base, b).sinsal == "역마살"
            }
        return out

    def _collect_risk_shadow(
        self,
        result: ManseV2Result,
        level: GanjiLevel,
        label: str,
        target: LuckPillar,
        signals: list[TransitSignal],
        fav_map: dict[str, str],
    ) -> None:
        """한 시점의 원시 신호를 위험 엔진에 넘겨 원자 후보를 shadow 수집한다.

        OFF면 즉시 반환(계산 없음 — 기존 출력 byte-identical). SHADOW/EXPOSE(R0에선 동작
        동일)면 모디파이어 적용 전 재료(십성 신호·관계 적중·시점 극성·공망·운성)로
        RawPeriodFacts를 구성해 risk_shadow에 누적한다. 긍정 파이프라인의 어떤 상태도
        변형하지 않는다(읽기 전용). 관계 적중은 시점당 1회 재계산(순수 함수)이라 안전하다.
        """
        if self._active_risk_mode() is RiskEngineMode.OFF or self._risk is None:
            return
        ten_god_layers: dict[TenGod, set[LuckLayer]] = {}
        for s in signals:
            ten_god_layers.setdefault(s.ten_god, set()).add(s.layer)
        hits = self._relation_hits(result, level, target)
        layer = _LEVEL_TO_LAYER[level]
        # 피자극 대상 provenance — 충·형은 '무엇을 쳤는가'로 도메인이 갈리므로(재성 충≠
        # 배우자궁 충≠사회궁 충) 자극 궁성의 천간/지지 십성·글자를 사실에 보존한다.
        relations: list[RelationFact] = []
        for a in _activations(hits, layer, result):
            god, letter = _natal_target(result, a.palace, a.position)
            relations.append(RelationFact(
                kind=a.kind, palace=a.palace, position=a.position,
                target_ten_god=god, target_letter=letter,
            ))
        hwa_el = _target_hwa_element(target, result, fav_map)
        stem_bound = _target_stem_bound(target, result, fav_map) if hwa_el is None else False
        facts = build_raw_period_facts(
            period_key=label,
            layer=layer,
            ten_god_layers=ten_god_layers,
            relations=relations,
            void_active=any(h.type in _VOID_TYPES for h in hits),
            polarity_role=_period_role(
                target, fav_map, stem_element=hwa_el, stem_bound=stem_bound,
            ),
            twelve_stage=_stage_of(target),
            yeokma_by_reference=self._yeokma_reference_sets(result),
        )
        _sink = getattr(self._risk_tls, "sink", None)
        if _sink is None:  # score() 밖 직접 호출(테스트 등) — 레거시 경로
            _sink = self.risk_shadow
        _ctx = self._risk_shadow_ctx()
        generated = self._risk.generate(
            facts,
            selection_context=_ctx.get("selection_context"),
            selection_contexts=_ctx.get("selection_contexts"),
            relationship_contexts=_ctx.get("relationship_contexts"),
            mobility_contexts=_ctx.get("mobility_contexts"),
            health_contexts=_ctx.get("health_contexts"),
            legal_contexts=_ctx.get("legal_contexts"),
        )
        if period_v2_config.RISK_AUX_AMPLIFIER_ENABLED and generated:
            # family 단위 보조 증폭 층(P2) — 위험 사전 항목 불변. 흉 극성 동반 신살·구조·합
            # 배경을 기존 후보에 aux:* AMPLIFIER 근거 + aux_bonus로 덧붙인다(후보 신설 없음).
            generated = apply_auxiliary_amplifiers(
                generated,
                build_auxiliary_facts(
                    result, target, fav_map, polarity_role=facts.polarity_role.value,
                ),
                dictionaries_dir=self._dictionaries_dir,
            )
        _sink.extend(generated)

    def _wealth_activations(
        self,
        result: ManseV2Result,
        stack: list[tuple[LuckLayer, LuckPillar]],
        capacity: WealthCapacity,
    ) -> list[str]:
        """거버닝 스택(운)+원국으로 그 시점 재물 발동을 판정한다(운 완성 경로 포함, Phase 2)."""
        assert result.pillars is not None
        p = result.pillars
        day_pillar = p.day
        if day_pillar is None:
            return []
        natal_branches = {
            pil.branch for pil in (p.year, p.month, p.day, p.hour) if pil is not None
        }
        luck_branches = {pillar.branch for _layer, pillar in stack}
        luck_stem_elements = {
            str(STEM_ELEMENT[Stem(pillar.stem)]) for _layer, pillar in stack
        }
        groups = result.force_analysis.ten_gods.groups if result.force_analysis else {}
        return detect_wealth_activations(
            day_element=str(STEM_ELEMENT[Stem(day_pillar.stem)]),
            wealth_element=capacity.wealth_element,
            natal_branches=natal_branches,
            luck_branches=luck_branches,
            luck_stem_elements=luck_stem_elements,
            natal_output_present=float(groups.get("output", 0.0)) >= 10.0,
            natal_wealth_present=float(groups.get("wealth", 0.0)) >= 10.0,
            natal_complement=self._wealth_natal_complement,
            storage_requires_wealth=self._wealth_storage_strict,
        )


# ── 거버닝 스택 인덱스 ─────────────────────────────────────────────


class _StackIndex:
    """관할 대운·세운·월운 조회 인덱스(거버닝 스택 구성용)."""

    def __init__(self, result: ManseV2Result) -> None:
        lc = result.luck_cycles
        assert lc is not None
        self._result = result
        self._tz = result.time_correction.timezone if result.time_correction else "Asia/Seoul"
        self._jeolgi_month_cache: dict[str, str] = {}
        self._filled_years: set[int] = set()
        self.dw_by_year: dict[int, DaewoonItem] = {}
        self.sewoon_by_year: dict[int, LuckPillar] = {}
        self.wolwoon_by_ym: dict[str, LuckPillar] = {}
        # 정확 교운일(대운 시작) — 교운 가중(전환성 이벤트 곱셈 배율)의 거리 기준. 만세 엔진
        # trace에 ISO 문자열로 들어온다(approx_start_date는 대략값이라 쓰지 않음).
        self.jiao_dates: list[date] = []
        for x in (lc.trace.get("exact_jiao_un_dates", []) if lc.trace else []):
            try:
                self.jiao_dates.append(date.fromisoformat(x) if isinstance(x, str) else x)
            except (ValueError, TypeError):
                continue
        self._stem_jiao_kinds: dict[date, str] | None = None
        for dwi in lc.daewoon_table:
            for y in range(dwi.approx_start_date.year, dwi.approx_end_date.year + 1):
                self.dw_by_year.setdefault(y, dwi)
            for p in dwi.sewoon or []:
                if p.label.isdigit():
                    self.sewoon_by_year.setdefault(int(p.label), p)
        for p in lc.yearly_luck:
            if p.label.isdigit():
                self.sewoon_by_year[int(p.label)] = p
        for p in lc.monthly_luck:
            self.wolwoon_by_ym.setdefault(p.label, p)

    def stem_jiao_kinds(self) -> dict[date, str]:
        """교운일 → 대운 천간 오행 경계 종류(처음 쓸 때 한 번 계산)."""
        if self._stem_jiao_kinds is None:
            self._stem_jiao_kinds = jiao_kinds(self._result)
        return self._stem_jiao_kinds

    def stack_for(
        self, level: GanjiLevel, label: str, target: LuckPillar
    ) -> list[tuple[LuckLayer, LuckPillar]]:
        """시점 종류에 따라 (층위, 기둥) 스택을 구성한다(상위 관할 운 + 시점).

        절기 기준 플래그가 켜지면 관할 세운·월운을 절기로 고른다 — `JEOLGI_PARENT_YEAR_ENABLED`:
        丑월('YYYY-01')과 입춘 전 날은 전년 세운, `JEOLGI_PARENT_MONTH_ENABLED`: 절입 전 초순
        날은 앞 절기월의 월운(그 절기월이 `monthly_luck` 기준 연도 12달에 없으면 만들어 채운다).
        """
        if level is GanjiLevel.DAEWOON:
            return [(LuckLayer.DAEWOON, target)]
        by_year = period_v2_config.JEOLGI_PARENT_YEAR_ENABLED
        by_month = period_v2_config.JEOLGI_PARENT_MONTH_ENABLED and level is GanjiLevel.DAY
        if (by_year or by_month) and level is not GanjiLevel.YEAR:
            return self._stack_for_jeolgi(level, label, target, by_year=by_year, by_month=by_month)
        year = int(label[:4]) if label[:4].isdigit() else None
        stack: list[tuple[LuckLayer, LuckPillar]] = []
        if year is not None:
            dwi = self.dw_by_year.get(year)
            if dwi is not None:
                stack.append((LuckLayer.DAEWOON, _daewoon_pillar(dwi)))
        if level is GanjiLevel.YEAR:
            stack.append((LuckLayer.SEWOON, target))
            return stack
        # 월운·일운: 관할 세운 추가.
        if year is not None and year in self.sewoon_by_year:
            stack.append((LuckLayer.SEWOON, self.sewoon_by_year[year]))
        if level is GanjiLevel.MONTH:
            stack.append((LuckLayer.WOLWOON, target))
            return stack
        # 일운: 관할 월운(YYYY-MM) 추가 후 일운.
        ym = label[:7]
        if ym in self.wolwoon_by_ym:
            stack.append((LuckLayer.WOLWOON, self.wolwoon_by_ym[ym]))
        stack.append((LuckLayer.ILWOON, target))
        return stack


    def _stack_for_jeolgi(
        self, level: GanjiLevel, label: str, target: LuckPillar, *, by_year: bool, by_month: bool,
    ) -> list[tuple[LuckLayer, LuckPillar]]:
        """월운·일운 스택 — 관할 세운(by_year)·월운(by_month)을 절기 기준으로 고른다.

        꺼진 갈래는 종전대로 라벨의 양력 연·월을 쓴다. 대운은 항상 양력 연도다.
        """
        year = int(label[:4]) if label[:4].isdigit() else None
        stack: list[tuple[LuckLayer, LuckPillar]] = []
        if year is not None:
            dwi = self.dw_by_year.get(year)
            if dwi is not None:
                stack.append((LuckLayer.DAEWOON, _daewoon_pillar(dwi)))
        jeolgi_month = label[:7] if level is GanjiLevel.MONTH else self._jeolgi_month(label)
        sewoon_year = sewoon_year_of(jeolgi_month) if by_year else year
        if sewoon_year is not None and sewoon_year in self.sewoon_by_year:
            stack.append((LuckLayer.SEWOON, self.sewoon_by_year[sewoon_year]))
        if level is GanjiLevel.MONTH:
            stack.append((LuckLayer.WOLWOON, target))
            return stack
        if by_month:
            wolwoon = self.wolwoon_by_ym.get(jeolgi_month) or self._fill_month(jeolgi_month)
        else:
            wolwoon = self.wolwoon_by_ym.get(label[:7])
        if wolwoon is not None:
            stack.append((LuckLayer.WOLWOON, wolwoon))
        stack.append((LuckLayer.ILWOON, target))
        return stack

    def _jeolgi_month(self, day_label: str) -> str:
        """일 라벨('YYYY-MM-DD')이 속한 절기월 라벨 — 계산 실패 시 양력 달로 폴백."""
        cached = self._jeolgi_month_cache.get(day_label)
        if cached is not None:
            return cached
        try:
            out = luck_month_label(date.fromisoformat(day_label[:10]), get_table(), self._tz)
        except (ValueError, TypeError):
            out = day_label[:7]
        self._jeolgi_month_cache[day_label] = out
        return out

    def _fill_month(self, month_label: str) -> LuckPillar | None:
        """`monthly_luck` 에 없는 절기월 기둥 — 그 절기 연도의 월운 12달을 만들어 채운다."""
        year = sewoon_year_of(month_label)
        pillars, yongsin = self._result.pillars, self._result.yongsin_analysis
        if year is None or year in self._filled_years or pillars is None or yongsin is None:
            return self.wolwoon_by_ym.get(month_label)
        self._filled_years.add(year)
        useful, unfavorable = luck_role_sets(yongsin)
        for p in monthly_luck_for_year(
            pillars, Stem(pillars.day.stem), useful, unfavorable, year, get_table(), self._tz,
        ):
            self.wolwoon_by_ym.setdefault(p.label, p)
        return self.wolwoon_by_ym.get(month_label)


# ── 보조 함수 ──────────────────────────────────────────────────────


def _period_midpoint(level: GanjiLevel, label: str) -> date | None:
    """기간 라벨의 대표 날짜(교운 거리 계산용). 연=7/1, 월=15일, 일=당일.

    대운 후보(label='YYYY~YYYY')는 교운 가중 대상이 아니므로 None을 반환한다.
    """
    try:
        if level is GanjiLevel.YEAR:
            return date(int(label[:4]), 7, 1)
        if level is GanjiLevel.MONTH:
            return date(int(label[:4]), int(label[5:7]), 15)
        if level is GanjiLevel.DAY:
            return date.fromisoformat(label[:10])
    except (ValueError, TypeError):
        return None
    return None


def _daewoon_pillar(d: DaewoonItem) -> LuckPillar:
    """대운 항목을 LuckPillar로 투영(스택 신호 수집·운성용)."""
    return LuckPillar(
        label=d.ganji, period_type="daewoon", ganji=d.ganji,
        stem=d.stem, branch=d.branch,
        stem_ten_god=d.stem_ten_god, branch_ten_god=d.branch_ten_god,
        twelve_unseong=d.twelve_unseong,
        relations_to_chart=d.relations_to_chart,
        gongmang_activation=d.gongmang_activation,
        luck_sinsal=d.luck_sinsal,
    )


def _stage_of(pillar: LuckPillar) -> TwelveStage | None:
    """기둥 지지 12운성(한글) → TwelveStage enum."""
    return TWELVE_STAGE_KO_TO_KEY.get(pillar.twelve_unseong or "")


def _natal_target(
    result: ManseV2Result, palace: Pillar4, position: str
) -> tuple[TenGod | None, str | None]:
    """관계 발동의 피자극 글자(자극 궁성의 천간/지지) — (십성, 글자) provenance.

    한글 십성을 로마자 enum으로 환원한다. 일간(비교 기준 자신)·미정의 라벨은 십성 None,
    글자는 있으면 그대로 보존한다(정밀 매칭·자리 구분용 — 2026-07-15 감수 2차).
    """
    if result.pillars is None:
        return None, None
    natal = {
        Pillar4.YEAR: result.pillars.year, Pillar4.MONTH: result.pillars.month,
        Pillar4.DAY: result.pillars.day, Pillar4.HOUR: result.pillars.hour,
    }.get(palace)
    if natal is None:
        return None, None
    if position == "stem":
        return TEN_GOD_KO_TO_KEY.get(natal.stem_ten_god or ""), natal.stem or None
    return TEN_GOD_KO_TO_KEY.get(natal.branch_main_ten_god or ""), natal.branch or None


# MT4(§9): HAP으로 붕괴되는 합의 원 종류(subtype) 보존 — RelationType → subtype 라벨.
_HAP_SUBTYPE: dict[RelationType, str] = {
    RelationType.SIX_COMBINATION: "six_harmony",
    RelationType.THREE_HARMONY_CONTRIB: "three_harmony",
    RelationType.THREE_HARMONY_HALF: "three_harmony",
    RelationType.THREE_HARMONY_FULL: "three_harmony",
    RelationType.DIRECTIONAL_CONTRIB: "directional",
    RelationType.DIRECTIONAL_FULL: "directional",
    RelationType.STEM_COMBINATION: "stem",
}
#: HAP 등급(2026-10-25 연애운 P0-1) — 궁위 가산 배율 키(`hap_grade_multipliers`). 완성 > 왕지 반합 >
#: 육합·천간합 = 기여(종전 7 유지).
_HAP_GRADE: dict[RelationType, str] = {
    RelationType.THREE_HARMONY_FULL: "full",
    RelationType.DIRECTIONAL_FULL: "full",
    RelationType.THREE_HARMONY_HALF: "half",
    RelationType.THREE_HARMONY_CONTRIB: "contrib",
    RelationType.DIRECTIONAL_CONTRIB: "contrib",
    RelationType.SIX_COMBINATION: "six",
    RelationType.STEM_COMBINATION: "stem",
}


def _activations(
    hits: list[RelationHit], layer: LuckLayer, result: ManseV2Result
) -> list[RelationActivation]:
    """합충형파해 적중 → (관계종류, 자극궁, 층위) 발동 목록(공망류 제외).

    피자극 원국 글자의 십성(target_ten_god)을 함께 보존한다 — 충·형은 '무엇을
    쳤는가'로 의미가 갈리므로(인성 충=문서 동요 등). 기존 필드·순서는 불변.
    """
    out: list[RelationActivation] = []
    for hit in hits:
        kind = _REL_KIND.get(hit.type)
        if kind is None:
            continue
        position = "stem" if hit.type is RelationType.STEM_COMBINATION else "branch"
        subtype = _HAP_SUBTYPE.get(hit.type)  # HAP일 때만 채워짐(MT4용)
        grade = _HAP_GRADE.get(hit.type, "")
        for ref in hit.natal_refs:
            palace = _POS_PILLAR.get(ref.position)
            if palace is not None:
                target_god, _ = _natal_target(result, palace, position)
                out.append(RelationActivation(
                    RelationKind(kind), palace, layer, position=position,
                    hap_subtype=subtype, element=hit.element, hap_grade=grade,
                    # 관측 가능성 — 어느 운 글자가 어느 원국 글자를 건드렸는지.
                    # 점수·reason_codes 에는 영향이 없다(2026-07-31).
                    relation_id=hit.relation_id,
                    luck_stem=hit.luck_ref.stem or "",
                    luck_branch=hit.luck_ref.branch or "",
                    natal_stem=ref.stem or "",
                    natal_branch=ref.branch or "",
                    target_ten_god=target_god.value if target_god else None,
                ))
    return out


def _bokeum_activations(
    result: ManseV2Result, target: LuckPillar, layer: LuckLayer
) -> list[RelationActivation]:
    """복음(伏吟) 발동 — 운 지지가 원국 일지(배우자궁)와 같은 글자일 때 일지궁 자극 1건.

    복음은 합충형파해 RelationType에 없어 _activations가 잡지 못한다(자료: 일지 복음 해는
    결혼·관계 형성의 보조 트리거). 일지(배우자궁)에 한정해 BOKEUM 발동을 합성하며, 단독으로
    사건을 만들지 않고 relation_palace_modifier가 기존 marriage_signal 후보를 강화한다(자극궁
    event_domains 교집합일 때만). 층위 가중(sewoon>wolwoon>ilwoon)은 사전이 처리한다.

    Args:
        result: 만세 결과(pillars.day 필요).
        target: 점수 대상 운 기둥.
        layer: 대상 층위(세운/월운/일운/대운).

    Returns:
        일지 복음이면 BOKEUM 발동 1건, 아니면 빈 목록.
    """
    if result.pillars is None or result.pillars.day is None:
        return []
    if target.branch and target.branch == result.pillars.day.branch:
        return [RelationActivation(
            RelationKind.BOKEUM, Pillar4.DAY, layer, position="branch",
            relation_id="bokeum_day_branch",
            luck_branch=target.branch or "",
            natal_branch=result.pillars.day.branch or "",
        )]
    return []


# 포화 제어 soft_cap — knee 이하는 그대로, 이상은 100에 완만히 접근(거의 정확히 100 안 됨).
# raw 85→85, 100→약 91.8, 120→약 96.3, 150→약 98.9. 순위 보존(단조 증가).
_SOFT_KNEE = 85.0
_SOFT_TAU = 25.0

# 극성 역할 → 결과 길흉 기준값(−1.0~+1.0). 용기신 오행 신호 세기에 비례한 유불리.
# 직접 역할(용·희·기) > 한신 간접(생, 生). NEUTRAL은 길흉 미정(0.0).
_ROLE_FAV: dict[PolarityRole, float] = {
    PolarityRole.YONG_STRONG: 1.0,
    PolarityRole.YONG: 0.7,
    PolarityRole.HEE: 0.5,
    PolarityRole.HAN_GOOD: 0.3,
    PolarityRole.NEUTRAL: 0.0,
    PolarityRole.HAN_BAD: -0.3,
    PolarityRole.GI: -0.7,
    PolarityRole.GI_STRONG: -1.0,
}


def _soft_cap(raw: float) -> float:
    """누적 raw 점수를 표시용(≤100)으로 압축. knee 이하 항등, 이상은 지수 포화."""
    if raw <= _SOFT_KNEE:
        return raw
    return 100.0 - (100.0 - _SOFT_KNEE) * math.exp(-(raw - _SOFT_KNEE) / _SOFT_TAU)


def _apply_soft_cap(c: EventCandidateV2) -> EventCandidateV2:
    """누적 raw를 raw_score에 보존하고 score를 soft_cap 표시값으로 교체한다.

    동시에 활성/길흉 이중 채널을 확정한다(자료 0·15장). activation은 길흉(yongi) 기여를 뺀
    사건 형성도, favorability는 극성 기준값에 모디파이어 보정(fav_adj — 예: 시험 합·불 패턴)을
    더해 [−1, 1]로 클램프한 결과 유불리. 사건 종류·점수는 바꾸지 않는 파생 출력이다.
    """
    raw = float(c.score)
    yongi = c.contributions.get("yongi", 0.0)
    activation = round(_soft_cap(max(0.0, raw - yongi)), 2)
    fav = _ROLE_FAV.get(c.polarity_role, 0.0) + c.contributions.get("fav_adj", 0.0)
    favorability = round(max(-1.0, min(1.0, fav)), 3)
    update: dict = {
        "score": round(_soft_cap(raw)),
        "raw_score": round(raw, 2),
        "activation": activation,
        "favorability": favorability,
    }
    # 이직 분류(자료 12) — 최종 길흉으로 압박성/기회성 라벨(reason_code, 점수 불변).
    if c.event_key is EventKeyV2.CAREER_CHANGE:
        if favorability <= _JOBCHANGE_PRESSURE_TH:
            update["reason_codes"] = [*c.reason_codes, "JOBCHANGE_PRESSURE_DRIVEN"]
        elif favorability >= _JOBCHANGE_OPPORTUNITY_TH:
            update["reason_codes"] = [*c.reason_codes, "JOBCHANGE_OPPORTUNITY"]
    return c.model_copy(update=update)  # provenance-audit: not-risk (EventCandidateV2)


def _has_stem_clash(target_stem: str, result: ManseV2Result) -> bool:
    """그 시점 운 천간이 원국 천간(년·월·일·시)과 천간충을 이루는지(어댑터 — 4쌍 고정)."""
    if not target_stem or result.pillars is None:
        return False
    p = result.pillars
    return any(
        pil is not None and frozenset({target_stem, pil.stem}) in _STEM_CLASH_PAIRS
        for pil in (p.year, p.month, p.day, p.hour)
    )


def _target_hwa_element(
    target: LuckPillar, result: ManseV2Result, fav_map: dict[str, str]
) -> str | None:
    """그 시점 본 천간(세운·월운 등)이 confirmed 합화면 化神 오행(한자)을 반환(아니면 None).

    生剋制化 우선(化): 사건 라벨은 본 운의 원래 십성·궁위·관계작용(합충형파해)이 결정하고, 합화는
    그 사건의 길흉·강약·성패 판단에만 반영한다(사용자 확정 2026-06-16). 본 천간이 합화하면 化神
    오행으로 '용신/기신=길흉'을 본다 — 사건 종류·개수는 불변. 일간 자합(본신지합)은
    hap_mode!='transform'이라 제외. 대운 합화는 per-월 길흉/본신 십성을 직접 치환하지 않으며,
    대운 기간의 체용·용신 적합도·성패율에 배경값으로만 반영한다(_apply_daewoon_hwa_background).
    """
    if result.pillars is None or not target.stem:
        return None
    try:
        resolutions = resolve_stem_hap(result.pillars, fav_map, luck_stems=[target.stem])
    except (ValueError, KeyError):
        return None
    for res in resolutions:
        if not (
            res.luck_origin and res.transform_tier == "confirmed"
            and res.hap_mode == "transform" and res.transform_element
        ):
            continue
        # 그 합에 본 천간(target.stem)이 운 자리로 참여했는지 확인.
        if any(
            pos == "luck" and st == target.stem
            for pos, st in zip(res.positions, res.pair, strict=False)
        ):
            return res.transform_element
    return None


# 대운 합화 체용 배경 보정(슬라이스 2) — 길/흉 품질 집합 + 보정폭(잠정, Phase 4 캘리브레이션).
_GOOD_Q = {EventQuality.OPPORTUNITY, EventQuality.ACHIEVEMENT, EventQuality.RESOLUTION}
_BAD_Q = {EventQuality.LOSS, EventQuality.PRESSURE, EventQuality.CONFLICT}
_DAEWOON_HWA_BG = 0.03


def _daewoon_hwa_role(
    stack: list[tuple[LuckLayer, LuckPillar]],
    result: ManseV2Result,
    fav_map: dict[str, str],
) -> PolarityRole | None:
    """현재 대운 천간이 confirmed 합화면 化神 오행의 용기신 역할(체용 배경값). 아니면 None.

    대운 합화는 사건 라벨·본신 십성을 치환하지 않고, 대운 기간의 성패율(길흉)에만 약한 배경으로
    반영한다(10년 배경 체질 변화). 본신지합(일간 자합)은 hap_mode!='transform'이라 제외.
    """
    if result.pillars is None:
        return None
    dw_stem = next((p.stem for layer, p in stack if layer is LuckLayer.DAEWOON), None)
    if not dw_stem:
        return None
    try:
        resolutions = resolve_stem_hap(result.pillars, fav_map, luck_stems=[dw_stem])
    except (ValueError, KeyError):
        return None
    for res in resolutions:
        if (
            res.luck_origin and res.transform_tier == "confirmed"
            and res.hap_mode == "transform" and res.transform_element
            and any(
                pos == "luck" and st == dw_stem
                for pos, st in zip(res.positions, res.pair, strict=False)
            )
        ):
            return _FAV_ROLE.get(fav_map.get(res.transform_element, ""))
    return None


def _daewoon_occurrence_id(stack: list[tuple[LuckLayer, LuckPillar]]) -> str:
    """관측용 대운 식별자 — **request-local**이다.

    `_daewoon_pillar`가 `label=간지`라 기간 표현이 없어 전역 식별자가 되지 못한다.
    서로 다른 요청의 감사 행을 이 값만으로 합치면 안 된다(설계 §14-7).
    """
    for layer, pillar in stack:
        if layer is LuckLayer.DAEWOON:
            return f"daewoon:{pillar.ganji}:{pillar.stem}{pillar.branch}"
    return ""


def _apply_daewoon_hwa_background(
    cands: list[EventCandidateV2],
    dw_role: PolarityRole | None,
    *,
    provenance_recorder: ProvenanceRecorder | None = None,
    period: str = "",
    daewoon_occurrence_id: str = "",
    mode: str = "current",
) -> list[EventCandidateV2]:
    """대운 합화 化神의 용기신 역할로 사건 성패율에 약한 배경 보정(직접 치환 아님).

    보강 대운(化神 용·희): 길 사건↑·흉 사건 완화. 압력 대운(化神 기·구): 흉 사건↑·길 사건↓.
    폭은 작고 잠정(체용 배경) — 사건 종류·개수는 불변. 같은 대운 내 길/흉 상대 성패만 미세 조정.

    P2-PROV-2a: 6종 modifier 중 **유일하게 특정 대운 occurrence를 집어낼 수 있어**
    관측 대상이다. 다만 분기가 `event_key`가 아니라 `quality`(길/흉)군이라, occurrence를
    특정할 수 있다는 것이 곧 "이 사건의 발생을 대운이 지지했다"는 뜻은 아니다.
    그래서 `support_eligibility=REVIEW_REQUIRED`로 남기고 승격은 감수에 맡긴다.

    감사(DW-HWA, 2026-07-31)가 그 감수였고 정합은 입증되지 않았다. `mode='post_selection'`
    이 그 결론을 반영한 경로다 — 점수·reason 을 건드리지 않고 배경은 `daewoon_background`
    의 시점 맵으로 옮긴다. 기본값은 `'current'`(기존 동작)라 production 은 불변이다.

    Args:
        cands: 보정 대상 후보.
        dw_role: 대운 化神의 용기신 역할(None·NEUTRAL이면 무보정).
        provenance_recorder: 감사 수집기. None이면 기존 동작과 완전히 동일하다.
        period: 관측 기록용 시점 라벨(recorder가 있을 때만 사용).
        daewoon_occurrence_id: 관측 기록용 대운 식별자(request-local).
        mode: 'current'(기본 — 점수 ±3% 반영) | 'post_selection'(점수·reason 불변).
    """
    if dw_role is None or dw_role is PolarityRole.NEUTRAL:
        return cands
    if mode == "post_selection":
        # 감사 판정(DAEWOON_HWA_RANKING_EFFECT_NOT_JUSTIFIED_ON_AUDITED_FIXTURES) 반영 —
        # 점수도 reason_codes 도 건드리지 않는다. 배경은 `daewoon_background` 의 시점 맵이
        # 담고 대표 선정 이후 서사에서만 소비된다.
        #
        # `reason_codes` 에 태그만 남기고 기여를 0 으로 두는 방식은 채택하지 않았다 —
        # 점수에 영향이 없어도 근거 목록을 읽는 guard·리포트·감사가 여전히 occurrence
        # evidence 로 오독한다. 문자열 계약은 `DaewoonHwaBackground.evidence_code` 가 잇는다.
        if provenance_recorder is not None:
            for c in cands:
                provenance_recorder.record_modifier(period, _daewoon_hwa_evidence(
                    c, None, c.score, daewoon_occurrence_id
                ))
        return cands
    boon = dw_role in (PolarityRole.YONG, PolarityRole.HEE)
    tag = f"DAEWOON_HWA_BG_{'보강' if boon else '압력'}"
    out: list[EventCandidateV2] = []
    for c in cands:
        if c.quality in _GOOD_Q:
            factor = 1 + _DAEWOON_HWA_BG if boon else 1 - _DAEWOON_HWA_BG
        elif c.quality in _BAD_Q:
            factor = 1 - _DAEWOON_HWA_BG if boon else 1 + _DAEWOON_HWA_BG
        else:
            if provenance_recorder is not None:
                # 품질 미상 후보는 호출은 됐으나 적용 조건을 만족하지 못했다.
                provenance_recorder.record_modifier(period, _daewoon_hwa_evidence(
                    c, None, c.score, daewoon_occurrence_id
                ))
            out.append(c)
            continue
        new_score = max(0, round(c.score * factor))
        # provenance-audit: not-risk (EventCandidateV2)
        out.append(c.model_copy(update={
            "score": new_score,
            "reason_codes": [*c.reason_codes, tag],
            "contributions": {**c.contributions, "daewoon_hwa": float(new_score - c.score)},
        }))
        if provenance_recorder is not None:
            provenance_recorder.record_modifier(period, _daewoon_hwa_evidence(
                c, factor, new_score, daewoon_occurrence_id
            ))
    return out


def _daewoon_hwa_evidence(
    c: EventCandidateV2,
    factor: float | None,
    new_score: int,
    occurrence_id: str,
) -> ModifierContributionEvidence:
    """대운 합화 배경 보정 1건을 관측 레코드로 만든다(계산에 되먹이지 않는다).

    `factor=None`은 품질 미상이라 적용 조건을 만족하지 못한 경우다.

    발생 방향(`candidate_alignment`)과 결과 유불리(`favorability_effect`)를 분리한다 —
    흉 사건 점수를 올리면 발생은 `SUPPORTS`지만 결과는 `WORSENS`다.
    """
    if factor is None:
        return ModifierContributionEvidence(
            modifier_id="daewoon_hwa_background",
            event_key=str(c.event_key),
            role=EvidenceRole.QUALITY_ADJUSTER,
            candidate_specific=False,  # quality군 단위 — event_key로 분기하지 않는다
            occurrence_attribution=OccurrenceAttribution.CANDIDATE,
            support_eligibility=SupportEligibility.REVIEW_REQUIRED,
            source_occurrence_ids=(occurrence_id,) if occurrence_id else (),
            source_layers=(str(LuckLayer.DAEWOON),),
            formula_relation=FormulaRelation.UNRELATED,
            value_before=float(c.score),
            value_after=float(c.score),
            invoked=True,
            eligible=False,
        )
    pre = c.score * factor - c.score
    delta = new_score - c.score
    good = c.quality in _GOOD_Q
    up = factor > 1.0
    return ModifierContributionEvidence(
        modifier_id="daewoon_hwa_background",
        event_key=str(c.event_key),
        role=EvidenceRole.QUALITY_ADJUSTER,
        candidate_specific=False,
        occurrence_attribution=OccurrenceAttribution.CANDIDATE,
        support_eligibility=SupportEligibility.REVIEW_REQUIRED,
        source_occurrence_ids=(occurrence_id,) if occurrence_id else (),
        source_layers=(str(LuckLayer.DAEWOON),),
        # base 승자 formula와 무관하게 quality만 보고 적용된다.
        formula_relation=FormulaRelation.UNRELATED,
        value_before=float(c.score),
        value_after=float(new_score),
        pre_quantized_effect=float(pre),
        numeric_effect=float(delta),
        invoked=True,
        eligible=True,
        changed_numeric_value=delta != 0,
        candidate_alignment=(
            CandidateAlignment.SUPPORTS if up else CandidateAlignment.OPPOSES
        ),
        favorability_effect=(
            (FavorabilityEffect.IMPROVES if up else FavorabilityEffect.WORSENS)
            if good
            else (FavorabilityEffect.WORSENS if up else FavorabilityEffect.IMPROVES)
        ),
    )


_LOCAL_COMPLETE_KINDS = ("삼합완성", "반합성립", "방합완성")  # 국(局) 성립으로 보는 관계 표기


def _natal_ten_gods(result: ManseV2Result) -> list[str]:
    """원국 천간(일간 제외)·지지 본기의 십성 목록(운 파격 구응 판정용)."""
    p = result.pillars
    if p is None:
        return []
    dm = Stem(p.day_master)
    out: list[str] = []
    for pos, pil in (("year", p.year), ("month", p.month), ("day", p.day), ("hour", p.hour)):
        if pil is None:
            continue
        if pos != "day":
            out.append(str(ten_god(dm, Stem(pil.stem))))
        out.append(str(ten_god(dm, main_hidden_stem(Branch(pil.branch)))))
    return out


def _apply_structure_background(
    cands: list[EventCandidateV2],
    target: LuckPillar,
    result: ManseV2Result,
    fav_map: dict[str, str],
) -> list[EventCandidateV2]:
    """運破格·기신 성국 배경 감점(2026-09-18 데굴님 승인) — favorability(fav_adj)만 보정한다.

    - 기신 성국: 운 지지가 원국과 삼합완성·반합성립·방합완성을 이루고 그 국의 오행이 기·구신이면
      GISIN_LOCAL_PENALTY 감점(기존 불균형의 확대). 월 등급 쪽은 luck_cycles._relation_modifier가
      이미 −0.1을 반영하므로 여기서는 사건 길흉 채널만 다룬다.
    - 運破格: 운 천간·지지 십성이 원국 격의 상신을 손상하는 파격 십성이고 원국에 구응이 없으면
      GEOK_BREAK_PENALTY 감점. 구응이 있으면 감점 없이 '경향' 근거 코드만 남긴다(성패·구응 병행).
    상위 설명(충·용신 손상·파격)의 중복 계산을 피하려고 각 항목은 한 시점에 최대 1회만 적용한다.
    """
    delta = 0.0
    reasons: list[str] = []
    for rel in target.relations_to_chart:
        kind, _, el = rel.partition(":")
        if kind in _LOCAL_COMPLETE_KINDS and is_unfavorable_role(fav_map.get(el, "")):
            delta -= period_v2_config.GISIN_LOCAL_PENALTY
            reasons.append(f"局_기신성국_{el}")
            break
    geok = result.geokguk.main_structure if result.geokguk is not None else None
    breaks = geok_break(geok, [target.stem_ten_god, target.branch_ten_god], _natal_ten_gods(result))
    for b in breaks:
        if b.rescued:
            reasons.append(f"格_운파격경향_{b.pattern}")
            continue
        delta -= period_v2_config.GEOK_BREAK_PENALTY
        reasons.append(f"格_운파격_{b.pattern}")
        break
    if not reasons:
        return cands
    out: list[EventCandidateV2] = []
    for c in cands:
        prev = c.contributions.get("fav_adj", 0.0)
        out.append(c.model_copy(update={  # provenance-audit: not-risk (EventCandidateV2)
            "reason_codes": [*c.reason_codes, *reasons],
            **({"contributions": {**c.contributions, "fav_adj": round(prev + delta, 4)}}
               if delta else {}),
        }))
    return out


_logger = logging.getLogger(__name__)
_TIER_KO_SHORT = {"confirmed": "확정", "conditional": "조건부", "none": "불성"}


def load_tamhap_rules(dictionaries_dir: Path) -> dict[str, float]:
    """events/*.json 의 탐합망충 규칙(signal.relation=branch_clash + relationAlso=six_combination)
    → {사건 키: 감점 비율}. 종전에는 검증만 되고 소비자가 없던 사전 항목(2026-10-25 P0-4)."""
    out: dict[str, float] = {}
    events_dir = Path(dictionaries_dir) / "events"
    if not events_dir.is_dir():
        return out
    for path in sorted(events_dir.glob("*.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for item in data.get("signals") or data.get("items") or []:
            sig = item.get("signal") or {}
            if sig.get("relation") != "branch_clash":
                continue
            if sig.get("relationAlso") != "six_combination":
                continue
            for cand in item.get("eventCandidates") or []:
                ev, sc = cand.get("event"), cand.get("score")
                if isinstance(ev, str) and isinstance(sc, int | float) and sc < 0:
                    out[ev] = float(sc)
    return out


#: 강충 방향 가산 대상 — 강의가 든 '수술·사고·이별·갑자기 그만둠' 계열(2026-11-07).
_CLASH_DIRECTION_EVENTS: frozenset[str] = frozenset(
    {"health_attention", "relationship_change", "career_change"}
)


def _apply_double_clash_flag(
    cands: list[EventCandidateV2],
    target: LuckPillar,
    result: ManseV2Result,
    hits: list[RelationHit],
) -> list[EventCandidateV2]:
    """이중 충 표지(2026-10-15) — 원국 충 쌍에 든 지지를 운 지지가 다시 충하면 fav_adj 소폭 감점.

    교재(2장·기타절): 원국에 충이 있는데 운에서 또 충하면 큰 화, 충 하나는 괜찮아도 둘은 불가.
    점수·순위·사건 종류는 건드리지 않고 favorability(fav_adj)만 STRUCTURE_PILLAR_PENALTY 의
    절반을 뺀다. 측정은 85사례 방향 오탐으로.
    """
    sa = result.structure_analysis
    if sa is None or not target.branch:
        return cands
    natal_clash = {m for i in sa.interactions if i.relation_type == "clash" for m in i.members}
    if not natal_clash:
        return cands
    struck = sorted({
        ref.branch for h in hits if h.type is RelationType.BRANCH_CLASH
        for ref in h.natal_refs if ref.side == "natal" and ref.branch in natal_clash
    })
    if not struck:
        return cands
    code = f"沖_이중충_{target.branch}→{''.join(struck)}"
    delta = -period_v2_config.STRUCTURE_PILLAR_PENALTY / 2
    out: list[EventCandidateV2] = []
    for c in cands:
        if code in c.reason_codes:
            out.append(c)
            continue
        prev = c.contributions.get("fav_adj", 0.0)
        out.append(c.model_copy(update={  # provenance-audit: not-risk (EventCandidateV2)
            "reason_codes": [*c.reason_codes, code],
            # double_clash 키는 감사용(뒤 모디파이어가 fav_adj 를 덮어써도 적용 사실이 남는다).
            "contributions": {
                **c.contributions, "fav_adj": round(prev + delta, 4), "double_clash": delta,
            },
        }))
    return out


def _apply_luck_structure_flags(
    cands: list[EventCandidateV2],
    target: LuckPillar,
    result: ManseV2Result,
    fav_map: dict[str, str],
) -> list[EventCandidateV2]:
    """A2 구조 배경(2026-09-18 승인) — favorability(fav_adj)만 보정, 점수·순위·사건 종류 불변.

    - 충근: 용·희신 천간의 유일한 뿌리가 충 → −STRUCTURE_ROOT_PENALTY, 기·구신 뿌리 충 →
      +절반(흉 정리 — 충하는 운 지지가 용·희신일 때만). 土끼리의 충(辰戌·丑未)은 충근이 아니다
      (2027-01-01, 판정은 `luck_structure_flags`).
    - 개두·절각(운 기둥): 억제되는 쪽이 용·희신이면 −STRUCTURE_PILLAR_PENALTY, 기·구신이면 +절반.
      원국 기둥의 개두·절각은 감점 없이 표지만(데굴님 결정 — 실증 근거 부재).
    - 통관 부재: −STRUCTURE_PILLAR_PENALTY(대립을 중재할 기운 없음).
    - 구응 손상: 運破格 '경향'을 '파격'으로 격상 — GEOK_BREAK_PENALTY(경향 코드는 그대로 두고 손상
      코드를 추가 — 상위 설명의 중복 계산 방지를 위해 한 시점 1회).
    - 원국 구응 묶임: 감점 없이 근거 코드(`格_원국구응묶임_…`)만 — 서술 표지(2026-12-08).
    - 월지 요충 발동·월지 자형 풀림: 감점 없이 근거 코드(`格_월지요충발동_…`·`格_월지자형풀림_…`)만
      — 서술 표지(2026-12-29).
    - 특수격 역행: −GEOK_BREAK_PENALTY.
    """
    if result.pillars is None:
        return cands
    geok = result.geokguk.main_structure if result.geokguk is not None else None
    special = result.geokguk.special_pattern if result.geokguk is not None else None
    try:
        fl = resolve_luck_structure_flags(
            result.pillars, fav_map, luck_stem=target.stem, luck_branch=target.branch,
            geok_name=geok, luck_ten_gods=(target.stem_ten_god, target.branch_ten_god),
            special_pattern=special,
        )
    except (KeyError, ValueError):
        return cands
    if not fl.any:
        return cands
    delta = 0.0
    reasons: list[str] = []
    root_p = period_v2_config.STRUCTURE_ROOT_PENALTY
    pil_p = period_v2_config.STRUCTURE_PILLAR_PENALTY
    if fl.chunggeun_useful:
        delta -= root_p
        reasons.append("根_충근_기반손상")
    elif fl.chunggeun_unfavorable:
        delta += root_p / 2
        reasons.append("根_충근_흉정리")
    if fl.luck_gaedu or fl.luck_jeolgak:
        code = "柱_개두" if fl.luck_gaedu else "柱_절각"
        if fl.suppressed_role in ("용신", "희신"):
            delta -= pil_p
            reasons.append(f"{code}_길신억제")
        elif fl.suppressed_role in ("기신", "구신"):
            delta += pil_p / 2
            reasons.append(f"{code}_흉신억제")
        else:
            reasons.append(f"{code}_표지")
    # 원국 기둥 개두·절각은 달과 무관한 상수라 후보 근거에 넣지 않는다(모든 달에 반복되는 잡음).
    # 표지는 LuckStructureFlags.natal_gaedu_jeolgak에 남겨 원국 서술 쪽에서 쓴다.
    if fl.tonggwan_absent:
        delta -= pil_p
        reasons.append("通_통관부재")
    if fl.rescue_damaged:
        delta -= period_v2_config.GEOK_BREAK_PENALTY
        reasons.append(f"格_운파격_구응손상_{fl.rescue_damaged[0]}")
    if fl.natal_rescue_bound:
        # 원국 구응 묶임(2026-12-08 데굴님 결정) — 서술 표지만 남기고 감점하지 않는다.
        reasons.append(f"格_원국구응묶임_{fl.natal_rescue_bound[0]}")
    # 월지 요충 발동·월지 자형 풀림(2026-12-29 데굴님 결정) — 서술 표지만 남기고 가감하지 않는다.
    if fl.month_remote_clash:
        reasons.append(f"格_월지요충발동_{fl.month_remote_clash}")
    if fl.month_self_punish_released:
        reasons.append(f"格_월지자형풀림_{fl.month_self_punish_released}")
    # 종살 인성 운(2026-10-08 데굴님 결정): 역행이 성립한 인성 천간은 한신 기준값을 대체(replace)
    # 하고 공통 −GEOK_BREAK_PENALTY 는 얹지 않는다. 운 천간이 합거로 묶이면 둘 다 적용하지 않는다.
    # 그 외(다른 종격·전왕·비겁 천간 등)는 기존 공통 역행 감점 그대로.
    jongsal_mode = (
        _jongsal_resource_breach_mode(target, result, special) if fl.special_breach else None
    )
    if fl.special_breach and jongsal_mode is None:
        delta -= period_v2_config.GEOK_BREAK_PENALTY
        reasons.append("特_특수격역행")
    elif jongsal_mode == "mitigated":
        reasons.append("特_종살역행_인성_합거완화")
    if not reasons and jongsal_mode != "replace":
        return cands
    out: list[EventCandidateV2] = []
    for c in cands:
        c_delta, c_reasons = delta, list(reasons)
        if jongsal_mode == "replace":
            if c.polarity_role is PolarityRole.HAN_BAD:
                # 한신 기준값(−0.3) → 대체값: 차이만 fav_adj 에 더해 '기준값 교체'와 같게 만든다.
                c_delta += (
                    period_v2_config.JONGSAL_RESOURCE_BREACH_FAV
                    - _ROLE_FAV[PolarityRole.HAN_BAD]
                )
                c_reasons.append("特_종살역행_인성_강도대체")
            else:
                # 지지가 기·구신 등으로 극성이 이미 직접 흉이면 대체 대상이 아니다 — 기존 공통 감점.
                c_delta -= period_v2_config.GEOK_BREAK_PENALTY
                c_reasons.append("特_특수격역행")
        if not c_reasons:
            out.append(c)
            continue
        prev = c.contributions.get("fav_adj", 0.0)
        out.append(c.model_copy(update={  # provenance-audit: not-risk (EventCandidateV2)
            "reason_codes": [*c.reason_codes, *c_reasons],
            **({"contributions": {**c.contributions, "fav_adj": round(prev + c_delta, 4)}}
               if c_delta else {}),
        }))
    return out


def _jongsal_resource_breach_mode(
    target: LuckPillar, result: ManseV2Result, special: dict | None,
) -> str | None:
    """종살격(override) 명식에 **인성 천간**이 운으로 들어온 경우의 처리 모드.

    - 'replace': 역행 성립(종살 확정 + 일간을 生하는 천간 유입) → 한신 기준값을 대체.
    - 'mitigated': 그 운 천간이 원국 천간과 합거(bind·away)로 묶임 → 대체·감점 모두 없음.
    - None: 종살격이 아니거나 인성 천간이 아님(비겁 천간·지지 인성·다른 종격) → 기존 공통 처리.
    '역행 성립'은 파격 확정이 아니다 — 근거 문구는 "종살에 역행하는 인성 유입으로 불리 강도 조정".
    범위 결정(2026-10-08): 천간만, 종살만, 가종·지지 인성은 별도.
    """
    if not special or special.get("name") != "종살격" or not special.get("override"):
        return None
    p = result.pillars
    if p is None:
        return None
    try:
        luck_el = str(STEM_ELEMENT[Stem(target.stem)])
        dm_el = str(STEM_ELEMENT[Stem(p.day_master)])
    except (KeyError, ValueError):
        return None
    if _GENERATES.get(luck_el) != dm_el:
        return None  # 인성(일간을 生) 천간만 — 비겁 천간은 극성(GI) 쪽이 직접 다룬다.
    try:
        res = resolve_stem_hap(p, {}, luck_stems=[target.stem])
    except (KeyError, ValueError):
        res = []
    for sr in res:
        if (
            sr.luck_origin and not sr.blocked and sr.hap_mode == "bind"
            and sr.direction == "away" and target.stem in sr.pair
        ):
            return "mitigated"
    return "replace"


# 관운 강화 대상 — 관(官) 계열 사건(이직·취업·승진). 합 결과 오행이 관일 때만 보정한다.
_OFFICER_EVENT_KEYS: frozenset[EventKeyV2] = frozenset({
    EventKeyV2.CAREER_CHANGE, EventKeyV2.JOB_GAIN, EventKeyV2.PROMOTION,
})


def _apply_hap_mitigation(
    cands: list[EventCandidateV2],
    target: LuckPillar,
    result: ManseV2Result,
    fav_map: dict[str, str],
    hwa_el: str | None,
    base_role: PolarityRole,
) -> list[EventCandidateV2]:
    """P1 합 완화·관운 강화(2026-09-18 데굴님 지시, 전문가 취지) — favorability만 보정한다.

    - 완화: 운 흉신 글자가 원국과의 합거로 묶이면 극성을 원값(base_role) 대신 완화 역할로 다시
      매기고, 그 차이(_ROLE_FAV 기준)를 fav_adj에 더한다. polarity_role·score·순위는 그대로
      둔다(점수 불변 — 활성/길흉 이중 채널 중 길흉 채널만).
    - 관운 강화: 합/합화 결과 오행이 관이면 관 계열 후보(_OFFICER_EVENT_KEYS)에 한해, 본 천간이
      관으로 합화(化)한 경우 그 천간도 완화 대상으로 보고 HAP_OFFICER_BOOST를 더한다
      ("재성이 관으로 합 → 기신 억제 + 관운 강화"). 다른 사건 계열은 化神 역할(기신)을 그대로 본다.
    """
    if result.pillars is None:
        return cands
    try:
        mit = resolve_hap_mitigation(
            result.pillars, fav_map, luck_stem=target.stem, luck_branch=target.branch,
        )
    except (KeyError, ValueError):
        return cands
    if not mit.any:
        return cands
    general = _period_role(
        target, fav_map, stem_element=hwa_el,
        stem_mitigated=mit.stem_mitigated, branch_mitigated=mit.branch_mitigated,
    )
    officer_hwa = hwa_el is not None and hwa_el in mit.officer_elements
    officer = _period_role(
        target, fav_map, stem_element=hwa_el,
        stem_mitigated=mit.stem_mitigated or officer_hwa, branch_mitigated=mit.branch_mitigated,
    )
    base_fav = _ROLE_FAV.get(base_role, 0.0)
    out: list[EventCandidateV2] = []
    for c in cands:
        career = bool(mit.officer_elements) and c.event_key in _OFFICER_EVENT_KEYS
        mitigated_delta = _ROLE_FAV.get(officer if career else general, 0.0) - base_fav
        delta = mitigated_delta
        reasons: list[str] = []
        if mitigated_delta != 0.0:  # 완화가 실제로 길흉을 움직인 경우에만 근거 코드를 남긴다
            reasons.append("制_합거_흉완화")
        if career:
            delta += period_v2_config.HAP_OFFICER_BOOST
            reasons.append("化_관운강화")
        if mit.stem_harmed or mit.branch_harmed:
            # 희용신 손상·합반 — 운 글자가 원국 길신을 묶어 지원·조절 기능이 약해진다(완화의 대칭).
            delta -= period_v2_config.HAP_HARM_PENALTY
            reasons.append("制_합거_길신손상")
        if delta == 0.0:
            out.append(c)
            continue
        prev = c.contributions.get("fav_adj", 0.0)
        out.append(c.model_copy(update={  # provenance-audit: not-risk (EventCandidateV2)
            "reason_codes": [*c.reason_codes, *reasons],
            "contributions": {**c.contributions, "fav_adj": round(prev + delta, 4)},
        }))
    return out


def _target_stem_bound(
    target: LuckPillar, result: ManseV2Result, fav_map: dict[str, str]
) -> bool:
    """본 천간이 기·구신(흉)인데 합거(合去)로 묶여 흉이 제거되면 True — 制/탐합망극 흉 무력화.

    生剋制化의 制: 기신이 합으로 묶이면 극(흉) 작용을 못 한다(탐합망극). 이때 그 천간의 흉 역할을
    길흉 판정에서 건너뛴다(사건 종류·개수 불변). 길신 묶임(harm)은 무력화 대상이 아니다(별도).
    합거(direction 'away')만 대상 — 합반(부분 묶임)은 제외(보수적).
    """
    if result.pillars is None or not target.stem:
        return False
    try:
        stem_el = str(STEM_ELEMENT[Stem(target.stem)])
    except (KeyError, ValueError):
        return False
    if not is_unfavorable_role(fav_map.get(stem_el)):
        return False
    try:
        resolutions = resolve_stem_hap(result.pillars, fav_map, luck_stems=[target.stem])
    except (ValueError, KeyError):
        return False
    return any(
        res.luck_origin and res.hap_mode == "bind" and res.direction == "away"
        and any(a.stem == target.stem and a.effect == "boon" for a in res.affected)
        for res in resolutions
    )


def _han_gen_role(element: str, fav_map: dict[str, str]) -> PolarityRole | None:
    """한신 오행의 간접(생, 生) 길흉 — 생하는 대상의 역할로 약한 길/흉을 판정.

    element가 한신일 때만 동작한다. 한신이 생하는 오행이 용신·희신이면 약한 길(HAN_GOOD),
    기신·구신이면 약한 흉(HAN_BAD), 그 외(한신/무관)면 None(중립). 한신이 아니면 None.
    """
    if fav_map.get(element) != "한신":
        return None
    generated_role = _FAV_ROLE.get(fav_map.get(_GENERATES.get(element, ""), ""))
    if generated_role in (PolarityRole.YONG, PolarityRole.HEE):
        return PolarityRole.HAN_GOOD
    if generated_role is PolarityRole.GI:
        return PolarityRole.HAN_BAD
    return None


def _period_role(
    target: LuckPillar,
    fav_map: dict[str, str],
    stem_element: str | None = None,
    stem_bound: bool = False,
    stem_mitigated: bool = False,
    branch_mitigated: bool = False,
) -> PolarityRole:
    """시점 유입 글자(천간 우선, 지지 보조) 오행의 용기신 역할 → 극성.

    1) 직접 역할(용·희·기·구) — 천간 우선, 지지 보조. 2) 천간·지지 모두 직접 역할이 없을 때만
    한신의 생(生) 관계로 간접 길흉(약)을 판정한다(직접 신호를 덮지 않는 보조 계층).
    stem_element: 본 천간이 합화(化)했을 때의 化神 오행 — 길흉을 化神 기준으로 본다(生剋制化 우선).
    stem_bound: 본 천간이 합거(制)로 묶여 흉이 무력화되면 True — 천간을 길흉 판정에서 건너뛴다.
    stem_mitigated/branch_mitigated(P1 합 완화, 2026-09-18): 묶인 흉 글자를 직접 역할에서는
    빼되 없애지는 않는다 — 다른 글자의 직접 역할이 없으면 약한 흉(HAN_BAD)이 잔존한다
    ("지병 완화, 제거 아님" — 전문가 취지). 길신 글자에는 적용하지 않는다.
    """
    try:
        stem_el = stem_element or str(STEM_ELEMENT[Stem(target.stem)])
        branch_el = str(BRANCH_ELEMENT[Branch(target.branch)])
    except (KeyError, ValueError):
        return PolarityRole.NEUTRAL
    # 制/합거 무력화 — 묶인 천간은 역할 없음(빈 라벨)으로 처리해 흉을 끌지 않게 한다.
    stem_lbl = "" if stem_bound else fav_map.get(stem_el, "")
    branch_lbl = fav_map.get(branch_el, "")
    residual = False
    if stem_mitigated and is_unfavorable_role(stem_lbl):
        stem_lbl, residual = "", True
    if branch_mitigated and is_unfavorable_role(branch_lbl):
        branch_lbl, residual = "", True
    # 0) 천간·지지가 같은 방향으로 겹친 강한 신호 — 모두 용신(강한 용신운)/모두 흉(기·구).
    if stem_lbl == "용신" and branch_lbl == "용신":
        return PolarityRole.YONG_STRONG
    if is_unfavorable_role(stem_lbl) and is_unfavorable_role(branch_lbl):
        return PolarityRole.GI_STRONG
    # 1) 직접 역할(천간 우선).
    for lbl in (stem_lbl, branch_lbl):
        direct = _FAV_ROLE.get(lbl)
        if direct is not None:
            return direct
    # 1.5) 완화된 흉 글자만 남음 → 약한 흉 잔존(제거가 아니라 완화).
    if residual:
        return PolarityRole.HAN_BAD
    # 2) 직접 역할 없음 → 한신 생(生) 간접 길흉(천간 우선 — 묶인 천간은 제외).
    elems = (branch_el,) if stem_bound else (stem_el, branch_el)
    for el in elems:
        indirect = _han_gen_role(el, fav_map)
        if indirect is not None:
            return indirect
    return PolarityRole.NEUTRAL


def _period_role_labels(
    target: LuckPillar,
    fav_map: dict[str, str],
    stem_element: str | None = None,
    stem_bound: bool = False,
) -> tuple[str, str]:
    """시점 유입 천간/지지 오행의 역할 라벨 두 개를 접지 않고 보존(P0-1, 2026-08-21).

    _period_role이 PolarityRole 1개로 접으면서 버리던 원천 라벨('용신'~'한신'|'')을
    독립 evidence로 돌려준다. 합화(化)·합거(制) 처리 기준은 _period_role과 동일.
    ⚠ INV-E: "천간=결과축, 지지=과정축" 같은 단계 의미 부여 금지 — 라벨은 evidence 전용.
    """
    try:
        stem_el = stem_element or str(STEM_ELEMENT[Stem(target.stem)])
        branch_el = str(BRANCH_ELEMENT[Branch(target.branch)])
    except (KeyError, ValueError):
        return "", ""
    return ("" if stem_bound else fav_map.get(stem_el, ""), fav_map.get(branch_el, ""))


def _rank_context(
    activations: list[RelationActivation],
    present_gods: set[TenGod],
    cands: list[EventCandidateV2],
    occupation_status: str | None,
    relationship_status: str | None,
    profile_active: bool = True,
) -> RankContext:
    """충돌 해결 priority_rules가 참조하는 컨텍스트 플래그를 도출한다.

    profile_active=False(과거 연도 후보, 2026-11-08 시점 가드)면 프로필 유래 플래그를 세우지
    않는다. 미입력(None)은 중립 — 사전 missing_profile_behavior("게이트 미적용").
    """
    flags: set[str] = set()
    palaces = {a.palace for a in activations}
    if Pillar4.DAY in palaces:
        flags.add("day_branch_activated")
    if Pillar4.MONTH in palaces:
        flags.add("month_pillar_activated")
    if Pillar4.HOUR in palaces:
        flags.add("hour_pillar_activated")
    groups = {TenGodGroup(_GROUP_OF[g]) for g in present_gods if g in _GROUP_OF}
    has_wealth = TenGodGroup.WEALTH in groups
    has_authority = TenGodGroup.AUTHORITY in groups
    has_output = TenGodGroup.OUTPUT in groups
    has_resource = TenGodGroup.RESOURCE in groups
    has_peer = TenGodGroup.PEER in groups
    if has_wealth or has_authority:
        flags.add("wealth_or_authority_signal")
    if has_resource or has_wealth:
        flags.add("resource_or_wealth_signal")
    if has_authority or has_output:
        flags.add("authority_or_output_signal")
    if has_output:
        flags.add("output_signal")
    if has_wealth:
        flags.add("wealth_signal")
    if has_peer:
        flags.add("peer_signal")
    if profile_active:
        if relationship_status in ("dating", "married"):
            flags.add("relationship_context_exists")
        # 사업자 제외(2026-11-08): 이 플래그가 켜는 규칙은 '이직 선호'라 사업자에겐 맞지 않는다.
        if occupation_status in ("employee", "freelancer"):
            flags.add("career_context_exists")
        # 비사업자 플래그는 직업이 **입력된** 비사업자에게만(2026-11-08) — 종전엔 None 에도 세워져
        # 미입력 사용자의 사업 시작 후보가 재성+비겁 신호 때 −10 을 받았다(미입력≠중립 위반).
        # 주부·은퇴(2026-11-30 상태 필드 신설)는 직업 분기 중립 — 이 플래그도 세우지 않는다
        # (주부=분기 미적용, 은퇴=은퇴 규칙 태그만). 종전부터 있던 상태의 동작은 그대로다.
        if occupation_status not in (None, "business_owner", "homemaker", "retired"):
            flags.add("no_business_context")
    # 출산 플래그는 '상대 확인 안 됨'(미입력 포함) 안전 기본값이라 시점 무관(게이트와 같은 기준).
    # 주의: priority_rule 의 over(childbirth −10)는 게이트가 먼저 출산→창작으로 바꿔 발동하지
    # 않지만, prefer(creative_output +6)는 창작 후보만 있어도 붙는다 — live 가산(2026-11-08 감사).
    if relationship_status in (None, "single", "divorced"):
        flags.add("childbirth_profile_gate_false")
    ekeys = {str(c.event_key) for c in cands}
    if "relocation" in ekeys and Pillar4.DAY in palaces:
        flags.add("relocation_relation_signal_exists")
    return RankContext(flags=flags)


# ── 레거시 어댑터 (EventCandidateV2 → 다운스트림 DTO EventCandidate) ──
# 하드 스위치: 새 엔진이 산출하되 다운스트림(context_reducer·report·chat·past_validation)은
# 기존 EventCandidate를 소비한다. 새 차원(품질·확신도·궁성·단계)은 동반 신호로 표면화(풍부화).
_CONF_TO_LEGACY: dict[ConfidenceLevel, Confidence] = {
    ConfidenceLevel.HIGH_PROBABILITY_EVENT: Confidence.HIGH,
    ConfidenceLevel.STRONG_EVENT_CANDIDATE: Confidence.MEDIUM_HIGH,
    ConfidenceLevel.EVENT_CANDIDATE: Confidence.MEDIUM,
    ConfidenceLevel.WEAK_EVENT_CANDIDATE: Confidence.MEDIUM_LOW,
    ConfidenceLevel.THEME_ONLY: Confidence.LOW,
}
_QUALITY_TO_POLARITY: dict[EventQuality, EventPolarity] = {
    EventQuality.OPPORTUNITY: EventPolarity.POSITIVE,
    EventQuality.ACHIEVEMENT: EventPolarity.POSITIVE,
    EventQuality.RESOLUTION: EventPolarity.POSITIVE,
    EventQuality.LOSS: EventPolarity.NEGATIVE_OR_FORCED,
    EventQuality.PRESSURE: EventPolarity.NEGATIVE_OR_FORCED,
    EventQuality.CONFLICT: EventPolarity.NEGATIVE_OR_FORCED,
    EventQuality.DELAY: EventPolarity.CONDITIONAL,
    EventQuality.MIXED: EventPolarity.CONDITIONAL,
}
_EVENT_TYPE_LEGACY: dict[str, EventType] = {
    "progress": EventType.PROGRESS, "instant": EventType.INSTANT, "hybrid": EventType.HYBRID,
}

# 12운성 event_phase 내부값 → 한글 라벨(P0-5, 2026-08-21). 그동안 영문 원시값
# (formalization 등)이 동반 신호 문자열로 프롬프트까지 그대로 누출되던 버그 수정.
# 값 목록 SSOT = dictionaries/event_engine/twelve_stage_modifier.json의 event_phase.
_EVENT_PHASE_KO: dict[str, str] = {
    "new_start": "새 국면 시작",
    "exposure_volatility": "노출·변동",
    "formalization": "공식화 단계",
    "stabilization": "안정화 단계",
    "peak": "정점 단계",
    "decline_adjustment": "조정·숨고르기",
    "fatigue_problem": "피로·문제 표면화",
    "closure_hidden": "마무리·잠복",
    "storage_concealment": "갈무리·보관",
    "cut_reset": "단절·재정비",
    "conception_planning": "구상·기획",
    "nurturing_preparation": "준비·육성",
}


def to_legacy_candidate(c: EventCandidateV2) -> EventCandidate:
    """EventCandidateV2 → 레거시 EventCandidate(다운스트림 DTO). 신 차원은 동반 신호로 표면화."""
    quality_txt = QUALITY_KO.get(c.quality, "") if c.quality else ""
    conf_txt = CONFIDENCE_KO.get(c.confidence_level, "")
    palace_txt = PALACE_KO.get(c.palace, "") if c.palace else ""
    phase_txt = _EVENT_PHASE_KO.get(c.event_phase or "", c.event_phase or "")
    head = [b for b in (conf_txt, quality_txt, palace_txt, phase_txt) if b]
    signals: list[Signal] = []
    if head:  # 사건화 강도·품질·궁성·단계 — LLM 입력 풍부화(첫 동반 신호).
        signals.append(Signal(
            type="materialization", name="materialization",
            effect=" · ".join(head), weight=float(c.score),
        ))
    for ko in reason_codes_ko(c.reason_codes):
        signals.append(Signal(type="reason", name=ko, effect=ko, weight=0.0))
    # 불안정 신호 텍스트 보존(공망 충발 → context_reducer 검토월 판정). 서브타입 구분
    # (2026-08-21 확정 의미론): 지연은 충발(VOID_delay)만, 전실·합은 별도 라벨 —
    # '해소'가 '지연·공허'로 서술되던 결함(申·巳 육합 사례) 차단.
    if any(r.startswith("VOID_delay") for r in c.reason_codes):
        signals.append(Signal(type="void", name="void", effect="공망 지연", weight=0.0))
    _fill = next((r for r in c.reason_codes if r.startswith("VOID_FILL")), None)
    if _fill is not None:
        _fb = _fill.partition(":")[2]
        signals.append(Signal(
            type="void", name="void_fill",
            effect=(
                f"공망 전실(실체화 — 공망지 {_fb} 채움)" if _fb
                else "공망 전실(실체화)"
            ),
            weight=0.0,
        ))
    _comb = next((r for r in c.reason_codes if r.startswith("VOID_COMBINE_RELEASE")), None)
    if _comb is not None:
        _pair = _comb.partition(":")[2]
        if _pair and "-" in _pair:
            _lb, _, _nb = _pair.partition("-")
            _eff = f"공망 해소·접촉(운 {_lb}이 공망지 {_nb}와 합 — 억제 완화)"
        else:
            _eff = "공망 해소·접촉(합 — 억제 완화)"
        signals.append(Signal(type="void", name="void_combine", effect=_eff, weight=0.0))
    polarity = (
        _QUALITY_TO_POLARITY.get(c.quality, EventPolarity.NEUTRAL)
        if c.quality else EventPolarity.NEUTRAL
    )
    etype = _EVENT_TYPE_LEGACY.get(EVENT_TYPE.get(c.event_key, "progress"), EventType.PROGRESS)
    return EventCandidate(
        event_key=c.event_key,
        event_type=etype,
        period=c.period,
        score=c.score,
        confidence=_CONF_TO_LEGACY.get(c.confidence_level, Confidence.LOW),
        polarity=polarity,
        quality=c.quality.value if c.quality else None,  # 방향(길흉) 보존
        timing=c.timing.value,  # 타이밍(즉시/지연) 보존
        signals=signals,
        evidence_path=list(c.reason_codes),
        # 평가 스택 층위 보존 — EventCandidateV2.source_layers는 이름과 달리 후보별
        # 기여가 아니라 그 시점 signal stack 전체의 층위다(브랜처가 후보 루프 밖에서
        # 한 번 계산해 전 후보에 같은 값을 넣는다). 이름으로 의미를 고정한다.
        stack_layers=normalize_layers(c.source_layers),
        # 후보별 기여 층위 — base 승자 근거에서만 온다(PROV-4 §17-5).
        candidate_source_layers=list(c.candidate_source_layers),
        raw_total=c.raw_score,
        life_fit=c.life_fit,
        personal_match=c.personal_match,
        favorability=c.favorability,  # 결과 길흉 채널 — 다운스트림 LLM 입력까지 전달
        # 활성 채널 복구(P0-1) — favorability와 독립 유지(INV-C: 단일 축 재합성 금지).
        activation=c.activation,
        # 천간/지지 역할 라벨 — 독립 evidence 전용(INV-E: 단계 의미 부여 금지).
        stem_role=c.stem_role,
        branch_role=c.branch_role,
    )
