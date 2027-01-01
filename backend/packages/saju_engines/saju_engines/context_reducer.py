"""Context Reduction Engine + LLM 입력 직렬화기 (v2.2 Phase 3 T3.4·T3.5).

LLM 입력 직전 최종 필터(docs/03 B5 — 규칙 전체):
1. **간지 계층 압축**: 대운 전체 / 선택된 세운만 / 선택 세운 내 월운만 / 택일 시에만 일운
2. 그래프 노드: intent graphScope의 evidence path만
3. 사전: dictionaryScope 외 로드 금지(Planner가 결정 — 본 모듈은 사전을 싣지 않음)
4. 이벤트 후보: Top N(기본 5) + score 임계값(40 미만 = 언급 생략 구간, docs/06 톤 표)
5. 모든 후보에 해당 간지와 대운 맥락 필수 — LLM은 간지를 계산할 수 없다

직렬화(T3.5)는 docs/06 "좋은 입력 예" 형태의 한국어 사실 문장으로 만들고,
llm_guard로 입력 토큰을 호출 전 검증한다(초과 시 후보 수를 줄여 재축소).
"""

from __future__ import annotations

import logging
import re
from collections.abc import Iterable
from datetime import date as date_cls
from datetime import timedelta
from typing import TYPE_CHECKING

from saju_shared_types.constants import (
    BRANCH_ELEMENT,
    STEM_ELEMENT,
    ten_god,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.event_engine import LayerEvidenceScope
from saju_shared_types.process_fact import EventGateAction

if TYPE_CHECKING:  # 순환 import 방지 — 런타임에는 함수 안에서 지연 import 한다.
    from .process_event_compatibility import CandidateProcessScope
from saju_shared_types.direction_luck import DirectionLuckAdjust
from saju_shared_types.event_taxonomy_v2 import (
    EVENT_DOMAIN,
    direction_label,
    event_display_ko,
)
from saju_shared_types.event_taxonomy_v2 import EVENT_KO as _EVENT_KO_V2
from saju_shared_types.events import EventCandidate, EventKey
from saju_shared_types.graph import EvidenceBundle
from saju_shared_types.intent import Domain, Granularity, IntentJson, QueryType
from saju_shared_types.llm_input import (
    BirthChartSummary,
    ChartInterpretation,
    DaewoonEntry,
    DateSelectionBlock,
    EntryWindowCandidate,
    LlmBudget,
    LlmCalendarContext,
    LlmEventCandidate,
    LlmEvidence,
    LlmInput,
    LlmLayerGrounding,
    LlmStyleRules,
    MonthOverviewRow,
    PeriodFortune,
    ReferenceFrame,
    RelationshipContext,
    SelectedDay,
    SelectedMonth,
    SelectedYear,
    SubjectBlock,
    UsefulGods,
    YongsinOperationalSummary,
)
from saju_shared_types.luck import LuckPillar
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.marriage_timing import derive_marriage_stage
from saju_shared_types.palace_scope import (
    PALACE_KEYS,
    PALACE_LIFE_RULE,
    PALACE_SCOPE_RULE,
    PALACE_TABLE,
    palace_life_legend,
)
from saju_shared_types.sinsal import LlmSinsalModifier
from saju_shared_types.sinsal_direction import DirectionPurpose
from saju_shared_types.structure import GeokgukResult
from saju_shared_types.structure_patterns import DetectedPattern

from . import marriage_timing_profile as _mtp
from . import period_v2_config
from . import sinsal_modifier_config as _sinsal_cfg
from .amhap_luck import detect_luck_amhap
from .asked_side import (
    NEG,
    POS,
    SIDE_EVENT_TIMING,
    SIDE_FAVORABLE,
    SIDE_NONE,
    SIDE_OVERALL,
    SIDE_RANK_HEADER,
    SIDE_RANK_HEADER_YEAR,
    SIDE_UNFAVORABLE,
    AskedSide,
    SideOf,
    composition_line,
    is_burden_scope,
    read_asked_side,
    recommend_line,
    select_by_side,
    side_composition,
    side_directive,
    side_with_nuance,
)
from .assistant_commitments import PRIOR_STATEMENTS_HEADER
from .candidate_semantics import (
    candidate_semantics,
    ganji_result_nuance,
    period_overflow,
    review_month_from_signals,
)
from .chart_interpretation import (
    RELATION_GAP_RULE,
    WEAK_HALF_MARK,
    WEAK_HALF_RULE,
    build_chart_interpretation,
    domain_interaction_note,
    has_relation_gap_mark,
    incoming_stage_note,
    incoming_ten_god_note,
)
from .daewoon_turn import jiao_transition_note
from .direction_avoidance import annotate_avoidance
from .direction_luck import (
    MOMENT_LEVELS,
    PLACEMENT_LEVELS,
    current_luck_layers,
    direction_luck_adjust,
)
from .direction_suggestion import (
    DIRECTION_SUGGESTION_INSTRUCTION,
    detect_direction_suggestions,
    format_direction_suggestion_lines,
    select_direction_suggestions,
)
from .entry_channel import ENTRY_CHANNEL_KEYS
from .event_engine_v2 import EventEngineV2
from .event_lexicon import derive_process_types, process_type_legend
from .event_scoring import favorability_map
from .folk_direction import FOLK_TABOO_INSTRUCTION, folk_taboo_summary, format_folk_taboo_lines
from .gongmang_state import natal_slot_lines, same_xun_line, transit_state, transit_suffix
from .graph_retrieval import render_structure_links
from .hap_lines import luck_hap_mode_lines
from .hidden_latent_activation import NATAL_LATENT_PERIOD_RULE
from .ipchun_boundary import (
    detect_ipchun_boundary,
    format_ipchun_lines,
    sewoon_year_of_day,
    sewoon_year_of_start,
)
from .layer_evidence_scope import (
    classify_layer_evidence_scope,
    normalize_layers,
)
from .llm_guard import CALL_LIMITS, LLMCallGuard, TokenBudgetExceeded, estimate_tokens
from .love_period_notes import LOVE_NOTE_EVENT_KEYS, love_period_note_items, love_period_notes
from .manifestation_branch import branch_summary
from .marital_counsel import is_marital_issue_question
from .marriage_decision_window import daewoon_clash_tag_for
from .marriage_output_guard import (
    compute_marriage_output_guard,
    has_stability_risk,
    marriage_guard_directive,
)
from .marriage_telemetry import build_marriage_telemetry, emit_marriage_telemetry
from .month_coverage_audit import best_quality_rows
from .opportunity_engine import EVENT_DOMAINS, detect_opportunities, format_opportunity_notes
from .pattern_leg_position import LEG_POSITION_RULE
from .relation_claim_audit import canonical_claim_lines
from .relationship_hints import is_non_romantic_relation
from .scene_vocab import SCENE_KIND, SCENE_VOCAB_USE_RULE
from .sinsal_direction import (
    ASKED_DIRECTION_DIRECTIVE,
    DIRECTION_ANSWER_DIRECTIVE,
    SAMJAE_ASKED_ABSENT_INSTRUCTION,
    SAMJAE_INSTRUCTION,
    SINSAL_DIRECTION_INSTRUCTION,
    build_sinsal_direction_block,
    detect_purposes_for_intent,
    format_samjae_lines,
    format_sinsal_direction_lines,
)
from .sinsal_modifier import derive_natal_sinsal_modifiers, select_llm_sinsal_modifiers
from .sinsal_numeric_scoring import apply_sinsal_channel_shadow, channel_note_ko
from .structural_context import (
    TONE_LAYER_DIRECTIVE,
    gender_kin_line,
    partner_star_daewoon_tag,
)
from .structure_patterns import detect_structure_patterns, select_llm_patterns
from .ten_god_element import chain_note_legend
from .year_sinsal_flow import YEAR_SINSAL_INSTRUCTION, format_year_sinsal_lines
from .yongsin_color import (
    YONGSIN_COLOR_INSTRUCTION,
    build_yongsin_color_note,
    format_yongsin_color_lines,
)
from .yongsin_direction import (
    YONGSIN_DIRECTION_INSTRUCTION,
    build_yongsin_direction_note,
    format_yongsin_direction_lines,
)
from .yongsin_food import (
    YONGSIN_FOOD_INSTRUCTION,
    build_yongsin_food_note,
    format_yongsin_food_lines,
)

TOP_N_CANDIDATES = 5  # 기본 Top N (docs/03 B5 — 3~5)
SCORE_FLOOR = 40  # docs/06 톤 표: <40은 언급 생략 구간 → LLM 미전달
MAX_PATHS_PER_EVENT = 3  # 근거 경로 상한(토큰 절약, 초안)
#: [근거 경로]의 '이어진 구조' 줄을 읽는 법(2026-12-03) — 그래프가 사건과 구조를 잇고, 성립·변동은
#: 엔진이 판정한 값이다. 사건의 배경을 설명하는 재료이지 사건 확정 근거가 아니다.
STRUCTURE_LINK_GUIDE = (
    "('이어진 구조' 읽는 법: 이 명식에서 성립했거나 이 기간 운에서 달라지는 구조 가운데 그 사건과 "
    "이어진 것만 엔진이 고른 것이다. 사건이 왜 이 시기에 거론되는지 배경을 설명할 때 '원래 이런 "
    "구조인데 이번 운에서 이렇게 달라져서'의 순서로 쓰고, 구조 이름은 한 번만 말한 뒤 일상어로 풀 "
    "것. 여기 없는 구조를 이 사건의 근거로 들지 말 것. 구조의 강화·완화는 작동 방식의 변화이며 "
    "길흉·성사 확정이 아니다.)"
)
# 도메인 → 대표 이벤트(다중 도메인 질문에서 secondary 도메인 후보를 포함시키기 위함).
_DOMAIN_PRIMARY_EVENT: dict[str, EventKey] = {
    "career": EventKey.CAREER_CHANGE,
    "relocation": EventKey.RELOCATION,
    "wealth": EventKey.WEALTH_CHANGE,
    "relationship": EventKey.MARRIAGE_SIGNAL,
    "health": EventKey.HEALTH_ATTENTION,
    "education": EventKey.EDUCATION_ADMISSION,
}

# 질문 도메인(intent.domains) → 구조 패턴 domain_hints(EventKeyV2 값) 집합. 도메인 우선 선별용.
# general/미지원 도메인은 매핑 없음 → domains=None(strength desc)로 폴백.
_DOMAIN_EVENT_KEYS: dict[str, set[str]] = {
    # contract_document는 taxonomy상 career 도메인(event_taxonomy_v2) — 계약·문서 질문에서
    # 관인상생 등 domain_hints의 contract_document가 매칭되도록 포함한다(2026-08-10 감사).
    "career": {
        "career_change", "job_gain", "promotion", "business_start",
        "business_expansion", "contract_document",
        # 휴직·휴가(복귀 전제) — 2026-10-29 신설 키, 도메인 필터 누락 보완(2026-10-30).
        "career_leave",
    },
    "wealth": {"wealth_change", "windfall"},
    "relationship": {"relationship_change", "new_relationship", "marriage_signal", "childbirth"},
    "education": {"education_admission", "education_completion"},
    "health": {"health_attention"},
    "relocation": {"relocation"},
}

def _pattern_domain_keys(intent: IntentJson) -> set[str]:
    """구조 패턴 도메인 우선 선별용 EventKey 집합.

    domains(복수)가 비고 domain(단수)만 채워지는 파서 경로가 있어 둘을 합친다
    (능동 제안 경로와 동일한 방어 — 2026-08-10 감사에서 이 경로만 누락 확인).
    미지원 도메인은 빈 집합 → 호출부가 None으로 폴백(strength desc).
    """
    keys: set[str] = set()
    for name in {str(d) for d in intent.domains} | {str(intent.domain)}:
        keys |= _DOMAIN_EVENT_KEYS.get(name, set())
    return keys


# 능동 제안(docs/15) 미노출 질문 유형 — 방향 제안이 소음·부적절이 되는 유형.
_NO_SUGGESTION_QUERY_TYPES = (
    QueryType.TERMINOLOGY_EDUCATION,
    QueryType.FEEDBACK_CORRECTION,
    QueryType.EMOTIONAL_SUPPORT,
    QueryType.OUT_OF_SCOPE,
)

# docs/06 점수→표현 강도 매핑(toneGuide 기본).
_TONE_GUIDE = (
    "85+: '…신호가 매우 강합니다' / 70–84: '…가능성이 높습니다' / "
    "55–69: '…흐름이 나타날 수 있습니다' / 40–54: '…조짐이 약하게 있습니다' / "
    "40 미만: 언급 생략 또는 '뚜렷한 신호는 없습니다'"
)
_BASE_PROHIBITED = ["반드시 이직한다", "무조건 헤어진다", "확정적으로 발생한다"]
_BASE_INSTRUCTION = (
    "사건은 구체 사건명으로 부르되 가능성형('…할 수 있다')으로 쓰고(단정은 결과를 확정하는 "
    "어미만 — 시스템 지시의 공통 정의), 촉발→진행→결과의 인과 흐름으로 "
    "설명하되 '촉발/진행/결과'를 단계 표제·소제목으로 달지 말고 자연스러운 문장으로 녹일 것. "
    "제공된 간지·점수·근거 외의 명리 계산을 시도하지 말 것 — 데이터에 없으면 지어내지 말고 "
    "해당 대목을 조용히 생략하고, '제공되지 않았다'·'재계산은 제공되지 않았다' 같은 안내·메타 "
    "문구는 답변에 쓰지 말 것."
)
# 표현 결 층 — chat·report 공용 상수(structural_context.TONE_LAYER_DIRECTIVE) 를 지시문에 잇는다.
_TONE_LAYER_INSTRUCTION = " " + TONE_LAYER_DIRECTIVE
# 기간 총운(E9) framing — 같은 위계·사건화 철학, 출력은 해당 기간 단위로 한정.
# 하루 운세(E9 daily) — 하루 안에 가능한 범위로 한정(사용자 확정 2026-06-12).
_DAILY_INSTRUCTION = (
    " 이 질문은 '하루 운세'다 — 하루 안에 실제로 일어날 수 있는 범위로만 풀 것: "
    "주요 사건의 '조짐/신호'(실행·확정 단정 금지), 소소한 금전·횡재, 직장에서의 가벼운 "
    "변화나 기분, 애정 관련 만남·연락, 작은 다툼·신경전, 이동·건강·컨디션 정도다. "
    "이직·이사 같은 인생 사건을 '그날 일어난다'고 확정하지 말고, 사건명은 그대로 둔 채 '그날 "
    "이직 이야기가 나올 수 있다'처럼 가능성형으로 언급한다. [해당 일 운세] 블록의 일진·생활 "
    "슬롯 점수 "
    "범위 안에서 핵심기운→분야별(일·돈·관계·건강)→주의·활용 순으로 간결히 서술할 것. "
    "그 날을 지칭할 때는 [기준 시점]의 오늘과 대조해 정확히 부를 것 — 오늘이 아닌 날을 "
    "'오늘'이라고 쓰지 말 것."
)
# 월간 총운 — 그 달의 큰 흐름. 대운·세운이 형성한 기운이 이 달에 작동하는 양상 중심.
_MONTHLY_INSTRUCTION = (
    " 이 질문은 '특정 한 달의 총운'이다 — 그 달의 큰 흐름을 잡되, 대운·세운이 형성한 "
    "기운이 이 달에 어떻게 작동하는지를 중심으로 풀 것. 그 달을 지칭할 때는 [기준 시점]의 "
    "오늘과 대조해 정확히 부를 것 — 이번 달이 아닌 달을 '이번 달'이라고 쓰지 말 것. "
    "[해당 월 총운] 블록의 분야별"
    "(일·직업/재물/관계·연애/건강) 점수와, 그 달 안에서 상대적으로 주의할 시기·기회 "
    "시기(주·일)를 함께 짚는다. 한 달 안에 가능한 사건은 사건명을 그대로 쓰되 가능성형으로 "
    "표현하고(확정 어미만 금지), [이벤트 후보]가 있으면 그 사건 종류를 해당 슬롯 서술에 "
    "'…할 수 있다'로 반영할 것 — 슬롯 점수는 활성 강도이지 길흉이 아니며, "
    "'강한 용신운'만으로 그 분야가 유리하다고 쓰지 말 것. 이동(이직·역할 변동) 후보가 있으면 "
    "주체(자발·타의)를 정하지 말고 '이동이 걸릴 수 있는 달'로 쓰며, '이동 뒤 흐름'은 "
    "[이동 흐름] 줄의 판정(이후 운 긍정/부정/엇갈림)만 근거로 쓸 것."
)
# 연간 총운 — 한 해 핵심 주제. 대운이 형성한 배경 위에서 세운으로 푼다.
_YEARLY_INSTRUCTION = (
    " 이 질문은 '한 해(특정 연)의 총운'이다 — 한 해의 핵심 주제를, 대운이 형성한 큰 "
    "배경 위에서 세운으로 풀 것. 그 해를 지칭할 때는 [기준 시점]의 올해와 대조해 정확히 "
    "부를 것 — 올해가 아닌 해를 '올해'라고 쓰지 말 것. "
    "[해당 연 총운] 블록의 상·하반기 흐름과 분야별(직업/재물/"
    "관계/건강) 기운, 주의 시기·기회 시기(월)를 짚는다. 연 단위라 사건의 방향·가능성·"
    "시기 흐름으로 서술하되 사건명은 그대로 쓰고 확정 어미만 피할 것. [이벤트 후보]가 있으면 "
    "그 사건 종류를 해당 분야 서술에 '…할 수 있는 해'로 반영할 것 — 슬롯 점수는 활성 강도이지 "
    "길흉이 아니다. 이동 후보가 있으면 주체를 정하지 말고 '이동 뒤 흐름'은 [이동 흐름] 줄의 "
    "판정만 근거로 쓸 것. [월주 상대 관점] 블록이 있으면 ①그 블록으로 '시절이 만드는 환경' 한 문장 "
    "→ ②[세운:] 줄의 일간 기준 십성·십이운성으로 '그 환경에서 취하기 쉬운 태도' 한 문장 → ③둘을 "
    "합친 한 해 주제 순으로 첫 판정 문단 바로 뒤에 둘 것(환경·태도는 길흉이 아니며 용희기신 판정을 "
    "바꾸지 않는다)."
)
# 계층형 grounding 공통 규칙(P2, 2026-07-27) — 일·월·연·M15가 **같은 SSOT**를 쓴다.
# 일운 전용 지시문에만 넣으면 월운·연운에서 평면 합산이 다시 나타난다(데굴님 지적).
_PERIOD_HIERARCHY_INSTRUCTION = (
    " [계층 규칙] 대상 기간만으로 전체 흐름을 단정하지 말 것. 상위 배경(대운·세운·월운)과 "
    "대상 기간을 분리해 서술하고, 천간과 지지의 방향이 반대인 층위는 '혼합' 상태를 그대로 "
    "유지할 것(한쪽으로 축약 금지). 좋은 층위와 나쁜 층위를 평균 내 '중립'·'평범'으로 "
    "합산하지 말 것 — 배경이 우호적이어도 대상 기간의 마찰은 마찰대로, 배경이 부담이어도 "
    "대상 기간의 완화는 완화대로 말한다. 분류 코드는 검사용이니 코드명을 그대로 쓰지 말고 "
    "층별 근거로 서술할 것."
)
_PERIOD_FORTUNE_INSTRUCTION = {
    "daily": _DAILY_INSTRUCTION,
    "monthly": _MONTHLY_INSTRUCTION,
    "yearly": _YEARLY_INSTRUCTION,
}
# 운에서 오는 신살(2026-06-12 사용자 확정) — 원국 보유와 작용 방식이 다르다.
_LUCK_SINSAL_INSTRUCTION = (
    " 운(運)에서 들어온 신살은 타고난 체질이 아니라 그 시기에 '사건·자극'으로 터지는 "
    "신호다 — 블록의 운 신살 '유입 레벨'을 따를 것: 대운 신살은 향후 10년의 무대·환경이 "
    "그 색으로 바뀌는 것, 세운 신살은 그해 실제 일어나는 사건이다. 운 신살은 단독이 "
    "아니라 원국 글자를 합·충·형으로 건드려 발동하므로, [형충회합]에 표기된 그 운 글자가 "
    "원국의 어느 자리를 건드리는지(월지=직업·사회, 일지=배우자·가정)와 연결해 발현 영역을 "
    "정한다. 길흉은 ①희기 결합(나에게 희신인 글자에 실린 흉살은 통제된 권력·성취로, 기신인 "
    "글자에 실린 길신은 생색뿐 실속이 약함) ②궁성 충돌 자리 ③공망이 충으로 풀려 묶였던 "
    "기운이 해방되는지로 판가름하되, 신살은 끝까지 보조 자료다."
)
# fortune_type → (블록 헤더, 간지 줄 라벨).
#
# 헤더에 **상대 표현을 쓰지 않는다**(2026-08-06). 예전 라벨은 대상 기간과 무관하게
# '오늘의 운세'·'이번 달 총운'·'올해 총운' 로 고정돼 있어서, 내일·다음 달·내년을 물어도
# 헤더가 오늘·이번 달·올해라고 말했다. 헤더 뒤에 정확한 `period_label` 이 붙는데도 LLM 은
# 라벨 쪽을 따라가, '내일 운세를 알려줘' 답변이 "오늘 하루는…" 으로 시작했다
# (실측: '내일' 질문 17건 중 5건). 기준 시점과의 관계는 [기준 시점] 블록과 특정일
# 지시문 한 곳에서만 말하게 두고, 여기서는 어느 기간인지만 밝힌다.
_PERIOD_FORTUNE_HEADER = {
    "daily": ("해당 일 운세", "일진"),
    "monthly": ("해당 월 총운", "월운"),
    "yearly": ("해당 연 총운", "세운"),
}
# v2.2.1 — 계산 금지/의미 서술 허용 분리(docs/06 표현 원칙 4 개정).
_MEANING_INSTRUCTION = (
    "[명식 해석 자료]와 후보별 '해석' 줄을 적극 엮어, '이 글자가 일간에게 무엇이고 "
    "지금 들어온 글자와 어떤 관계를 맺어 이런 신호가 되는가'의 이야기로 풍부하게 서술할 "
    "것 — 점수와 간지를 낭독만 하지 말 것. 단, 간지·점수·합충 성립 판정의 재계산·변경은 "
    "여전히 금지. 후보의 '교차 작용' 줄은 길흉과 별개인 **십성의 작용 방향**(예: 겁재가 재성을 "
    "극하는 쟁재)이다 — 유입이 용신이라도 그 작용을 생략하지 말고 '긍정 방향으로 풀리되 분배·"
    "지출 증가는 동반' 식으로 길흉(용기신)과 작용(십성)을 함께 서술할 것."
)
# 일주 요약 계약(2026-09-22 데굴님 결정, 채팅 전체) — 일주를 성향 근거로 인용할 때 사전 narrative
# (물상 서사)를 재서술하지 않고 traits('밝은 면/그림자') 구절 1개를 쉬운 말 한 문장으로 요약한다.
# 실답 결함: 방향 답의 기질 문장이 '정원사·강물' 서사 재서술과 사전에 없는 성향('깊은 고민')
# 추정으로 답마다 흔들렸다. 구절 후보는 사전 6구절로 한정(우선 안정성 — 데굴님 결정 b).
# 문장 형태 규칙(2026-10-01 데굴님 지시): '겉으로는 A지만 내면에는 B'에서 A·B가 모두 장점이면
# 역접이 성립하지 않는다 — 역접은 장점↔약점일 때만, 같은 극이면 'A한 외면과 B한 내면을 갖춘' 병렬.
# 인용 조건(2026-10-12 데굴님 지시): 일주는 '나'다 — 모든 답에 넣는 소개가 아니라, 나의 성격·
# 성향·취향을 설명해야 풀이가 이해되는 경우에만 쓴다(예: 연애·배우자 질문에서 일지가 정재이자
# 배우자 자리라 '외모가 마음에 들어야 선택하는 경향'을 근거로 삼을 때). 총운·시기·방향 답은
# 성향 없이 결론이 서면 일주 문장을 넣지 않는다. 실답(오늘의 운세)마다 '己亥 일주를 가진 당신은
# 다정하고…'가 2·3문단에 반복 삽입되던 결함의 교정.
#: 일주 자료 사용 규칙(2026-10-13 데굴님 확정) — [명식 해석 자료]의 일주 블록 바로 뒤에 항상 싣는다
#: (질문 종류·재성 역할과 무관한 상수 — 사용자별 prefix 바이트 동일 조건 유지). 일주 사전은 60일주
#: 공용 문안이라 개인 재물 판정의 근거가 될 수 없고, 재성의 용희기구한은 작용의 유불리이지 재물
#: 능력의 유무가 아니다. 금지 문형을 예문으로 적지 않는다(예문이 그 문형을 상기시킨다 — 2026-10-01).
ILJU_WEALTH_USE_RULE = (
    "[일주 자료 사용 규칙] 일주 자료는 성향 설명이며 재물복·재물 능력·축재 결과의 근거가 아니다"
    "(띠 동물 상징도 문화적 설명일 뿐 개인 재물복의 근거가 아니다). 재물의 유불리는 재성 역할·명식 "
    "구조·원국 재물 그릇 판정으로 말하고, 구체적인 시기와 축재 결과는 운을 함께 확인해 말한다. "
    "재성의 용희기구한은 그 작용이 이 구조에서 유리한지 불리한지에 대한 판정이지 재물 능력이나 "
    "부유할 가능성 자체에 대한 판정이 아니므로, 재성 역할만으로 재물을 미화하거나 부정적으로 "
    "단정하지 않는다."
)

_ILJU_SUMMARY_INSTRUCTION = (
    "[일주 요약 규칙] 일주(日柱)는 '나'다 — 모든 답에 넣는 소개 문장이 아니라, 나의 성격·성향·"
    "취향을 설명해야 풀이가 이해되는 경우에만 인용한다(예: 연애·배우자·대인 태도·적성 질문, "
    "또는 일지가 정재이자 배우자 자리인 명식에서 '외모가 마음에 들어야 선택하는 경향'처럼 "
    "일지 십성·배우자궁 줄과 묶어 결론의 근거가 될 때). 총운·시기·방향 질문처럼 성향 없이도 "
    "결론이 서면 일주 문장을 쓰지 않는다. 인용할 때는 [명식 해석 자료]의 일주 "
    "'밝은 면'·'그림자' 구절 중 질문 주제와 맞는 **1개만** 골라 '○○님의 己亥(기해) 일주는 "
    "…하기 쉬운 구조입니다'처럼 쉬운 말 한 문장으로 요약하고, 바로 다음 문장에서 답의 본론"
    "(방향·시기·행동)으로 연결할 것. 물상·비유(정원사·강물 등)와 narrative 문단의 재서술, "
    "성격 여러 개 나열, 사전에 없는 성향(예: '깊은 고민에 빠지기 쉬운') 추정은 금지. 일주 간지는 "
    "[원국·명식 구조] 값 그대로 한자(한글) 병기. 문장 형태: 외면과 내면이 모두 장점이면 역접 연결 "
    "없이 '○○한 외면과 △△한 내면을 함께 갖춘 구조입니다'처럼 병렬 한 문장으로 쓸 것(역접은 장점↔"
    "약점처럼 앞뒤가 반대일 때만)."
)
# regression_2025_08 — 단일 합·십성으로 사건명 재해석 금지(동반 신호 매트릭스가 결정).
_MATRIX_INSTRUCTION = (
    "사건명은 동반 신호 매트릭스(신호 구성·개수)로 엔진이 확정한 값이다 — 단일 합이나 "
    "십성 하나만 근거로 다른 사건으로 재해석하지 말 것(예: 합+정관이라도 역마·식상 "
    "동반이면 이동·이사 신호가 우세할 수 있음). 각 후보의 '동반 신호' 구성을 근거로 "
    "인용할 것."
)
_AUXILIARY_INSTRUCTION = (
    "신살·암합은 보조 참고 자료다 — '이런 점은 이런 신살의 영향일 수도 있다' 정도로만 "
    "가볍게 곁들이고, 성향·길흉의 핵심 근거로 부각하거나 그것만으로 사건을 단정하지 "
    "말 것. 운 암합은 '물밑·비공식'의 뉘앙스(숨은 계약·은밀한 인연·비공식 협력)로만, "
    "암합이 건드린 궁성(연-대외/월-직장·사회/일-사생활·배우자/시-취미·투자)과 십성을 "
    "참고해 가능성으로만 언급한다. 풀이의 중심은 일간·십성·합충형파해와 운의 관계다."
)
# 신살 궁성론(2026-06-12 사용자 확정) — 위치·충형공망·용기신에 따른 발현 차이.
_SINSAL_POSITION_INSTRUCTION = (
    "신살은 원국 위치(궁성)에 따라 시기·대상·발현이 달라진다 — 년·월은 사회·대외"
    "(조상/부모·직장, 초중년), 일·시는 개인·가정(나·배우자/자녀·내면, 중말년)으로 "
    "작용한다. 발췌의 '위치'·'위치별' 표기를 따라 해석하고 신살 이름만으로 뭉뚱그리지 "
    "말 것. 또한 그 신살 자리가 충·형을 맞으면 길신은 작용이 정지·반감되고 흉성은 "
    "부작용이 커질 수 있으며, 그 자리가 공망이면 길흉을 가리지 않고 신살의 작용이 억제돼 있다가 "
    "운의 충·합·전실로 살아난다(살아난 뒤의 길흉은 그 신살·십성의 성질로 별도 판정 — 공망이 "
    "흉성을 무력화한다고 단정하지 말 것). 일간 기준 용·희신이면 길작용이 강해지고 "
    "기·구신이면 길신도 힘이 줄거나 흉신이 카리스마·전문성으로 승화될 수 있다 — 이 보정을 "
    "[원국 관계]·공망·용희기구한 정보와 연결하되 여전히 보조 자료로만 쓴다."
)
# 신살 보조 태그(SINSAL_MODIFIER_SPEC Phase A-1) — 구조화 태그 우선 해석.
_SINSAL_MODIFIER_INSTRUCTION = (
    "후보의 '신살 보조' 태그가 있으면 단독 사건 근거로 쓰지 말고, 강도(약함/보조/강함/"
    "매우 강함)·일치 여부·효과 태그에 따라 기존 사건 후보의 질감·리스크·완충·이동성 보조 "
    "신호로만 해석한다 — 길성은 완충·도움·회복, 흉살은 리스크·긴장·주의로 표현하고 단정은 금지."
)
# 답변 길이 — 사용자 확정(2026-06-12): 최대 1,500자.
_LENGTH_INSTRUCTION = (
    "답변은 공백 포함 1,500자 이내로 핵심만 간결하게 쓸 것. 길어지면 가장 중요한 "
    "흐름부터 추리고 나머지는 생략한다."
)
# 마크다운 미지원 출력 — 기호가 그대로 노출되므로 평문으로(항목 4).
_FORMAT_INSTRUCTION = (
    "출력은 마크다운을 쓰지 말 것 — '#', '*', '**', '###', '|' 표 등 마크다운 기호 "
    "없이 자연스러운 평문 문단으로 서술한다. 강조가 필요하면 따옴표나 줄바꿈을 쓴다."
)
# 이벤트 신호의 위상 — 추측값일 뿐 기간 전체를 대표하지 않음(항목 10).
_SCOPE_INSTRUCTION = (
    "[이벤트 후보]는 그 기간에 '가능성이 상대적으로 높은 사건'에 대한 추측 신호일 "
    "뿐, 그 기간 전체를 대표하지 않는다. 이벤트 신호만으로 기간 전부를 규정하지 말고, "
    "원국 구조와 대운·세운의 전반적 기운을 바탕으로 그 시기의 큰 흐름을 먼저 설명한 "
    "뒤 이벤트 신호를 그 안의 한 가능성으로 배치할 것."
)
# 운의 위계 — 대운>세운>월운>일운, 상위 운이 하위 운을 지배(항목 6).
_HIERARCHY_INSTRUCTION = (
    "운은 위계가 있다: 대운(10년·환경/배경) > 세운(1년·사건의 발생) > 월운(달·"
    "타이밍과 심리) > 일운(하루·체감). 상위 운이 하위 운을 지배하므로, 대운으로 큰 "
    "흐름을 먼저 잡고 세운으로 올해의 사건을, 월운·일운으로 시점과 디테일을 조율하는 "
    "순서로 설명할 것. 대운·세운이 받쳐주지 않으면 월운·일운만으로 큰 변화를 단정하지 "
    "말 것."
)
# 원국 보유 요소 vs 운에서 들어온 요소를 반드시 구분(항목 16).
_ORIGIN_INSTRUCTION = (
    "원국(타고난 명식)에 본래 있는 요소와, 운에서 새로 들어와 작용하는 요소를 반드시 "
    "구분해 서술할 것 — 예: 원국에 없던 신살·십성이 운에서 들어온 경우 '원래 가진 것'이 "
    "아니라 '이 시기에 들어온 기운'으로 설명한다. [원국·명식 구조]에 있는 것은 원국 "
    "보유, [이벤트 후보]·[근거 경로]의 유입 글자는 운에서 온 것이다."
)
# 격국·용희기구한·궁성 활용(항목 8·9·14).
_STRUCTURE_INSTRUCTION = (
    "[원국·명식 구조]의 격국·용희기구한(용신/희신/기신/구신/한신)·궁성(자리별 가족 "
    "역할)을 풀이에 활용할 것 — 용신/기신만이 아니라 희신·구신·한신의 작용도, 관계·"
    "가족 풀이에서는 궁성 자리(연-조상, 월-부모, 일-나·배우자, 시-자녀)도 함께 본다. "
    "이 정보가 있으므로 '모른다'고 답하지 말 것."
)
# 작동 역할 우선 참고 — 정적 용희기구한과 실제 작동성이 다를 수 있다(Phase 5a, 원국 기준).
_OPERATIONAL_INSTRUCTION = (
    "[작동 역할]은 원국(타고난 명식) 기준 실제 작동성·조건부 해석 자료다. canonical(용희기구한)은 "
    "전통적 정적 역할로 설명하고, 원국의 실제 작동성·조건부 해석은 [작동 역할]을 우선 참고한다. "
    "단 점수·이벤트 판정은 엔진 산출값을 그대로 따른다(바꾸지 말 것). '조건부 희신/병'은 단순 "
    "희신으로 해석하지 말고(생용신이나 과다·병 동반), '조후보조신'은 주용신은 아니나 실제 "
    "보조약으로 설명하며, 용신 작동성(operability)이 낮으면 '용신은 맞으나 작동성이 약하다'로 "
    "설명한다. 운에서 들어오는 오행도 정적 희신/기신만으로 단정하지 말고 원국 [작동 역할]을 "
    "함께 본다(점수·판정은 엔진값 그대로). 희신은 '용신 후보 2등'이 아니라 [작동 역할]의 희신 "
    "기능(生용신·制기신·방신·유통 등)대로 쓰고, 보완책(색·방향·행동)은 용신만 반복하지 말고 희신을 "
    "그 기능과 함께 제시할 것. 용신·희신 설명은 '판정 경로' 문장을 근거로 쓰고 매 답마다 새 명리 "
    "논리로 순서를 바꾸지 말 것. '축 충돌'이 있으면 억부·조후가 요구하는 오행이 다름을 밝히고 어느 "
    "축을 우선했는지 함께 말할 것. '부작용 주석'은 그 오행을 권할 때 함께 알릴 것."
)
# 길흉 반전 — 구신·기신도 조건부로 돕는다(사용자 확정 2026-06-12).
_REVERSAL_INSTRUCTION = (
    "용희기구한의 길흉은 고정이 아니다 — 흉신(기신·구신)도 구조·운에 따라 사주를 "
    "돕는 반전이 있다. 구신은 ①희신이 태과할 때 그 과한 기운을 눌러 중화하거나 "
    "②기신과 합해 기신을 묶거나(탐합망극) ③운에서 통관 글자가 들어와 징검다리가 되거나 "
    "④제화되어 권력·전문 기술로 치환될 때 오히려 복이 된다. '구신이라 무조건 나쁘다'고 "
    "단정하지 말고, [명식 해석 자료]의 반전 조건을 살펴 해당 시 그 가능성을 함께 풀이할 것."
)
# 합의 작용을 끝까지 설명(항목 17·18).
_HARMONY_INSTRUCTION = (
    "합·충·형·파·해의 작용은 결과까지 끝맺을 것 — '합이 되어 좋게 작용합니다'로 끝내지 "
    "말고, '무엇과 합하여(예: 갑기합), 무엇으로 변하거나 작용하고(예: 합화 토 → 용신), "
    "그래서 어떤 결과로 나타나는지'까지 인과를 완결한다. 합화 결과 오행이 용신/기신 중 "
    "무엇인지가 길흉의 방향을 정한다 — 근거 경로의 합화·용기신 표시를 활용할 것."
)
# 방합 준방합 규칙(항목 3) — 두 글자를 방합 성립으로 단정 금지.
_BANGHAP_INSTRUCTION = (
    "방합(인묘진/사오미/신유술/해자축)은 같은 계절 세 글자가 모두 모여야 성립한다. "
    "두 글자(예: 巳午)만 있으면 '사오미 방합이 형성됐다'고 단정하지 말 것 — 그 오행 "
    "기운이 매우 강해진 '준방합' 상태로만 설명하고, 운에서 마지막 글자(예: 未)가 채워질 "
    "때 비로소 방합이 촉발돼 사건이 크게 현실화된다고 풀이한다."
)
# 물상(2단계 프로필) 사실 맥락 — 상황 구체화용. 점수·판정·간지 불변, 사실 확대해석 금지.
_PROFILE_FACTS_INSTRUCTION = (
    "[사용자 정보]는 사용자가 입력한 사실 맥락(직업·혼인·거주 등)이다. 풀이를 그 상황에 맞게 "
    "구체화하되(예: 직업 형태에 맞는 사건 표현), 점수·간지·판정은 바꾸지 말고 입력된 사실을 "
    "단정적으로 확대 해석하거나 없는 정보를 지어내지 말 것."
)
# 구조 패턴 태그 — 구조 라벨일 뿐 사건·길흉 확정 아님(원칙 3·4, 설계 §14).
_STRUCTURE_PATTERN_INSTRUCTION = (
    "[구조 패턴]은 십성 관계 구조를 압축한 설명 라벨이다 — 사건이나 길흉의 확정이 아니다. "
    "'관인상생이라 취업 확정' 같은 단정 금지. 각 태그의 도메인은 후보(가능성)일 뿐이며, "
    "길흉 방향은 용희기구한·작동 역할로, 사건 여부·시점은 이벤트 후보·근거 경로로 판단한다. "
    "구조 패턴은 그 판단을 자연스럽게 설명하는 어휘로만 활용할 것."
)
# v1 [오늘 날짜]·자체 검증 체크리스트 계승 — LLM은 어떤 계산도 할 수 없다는 전제.
_REFERENCE_INSTRUCTION = (
    "[기준 시점]의 오늘 날짜를 기준으로 과거·현재·미래를 판단할 것 — 임의로 다른 "
    "날짜를 기준으로 삼지 말 것. 질문의 시점 표현(올해/내년/다음 달 등)은 [기준 시점]에 "
    "해석되어 있다. 후보·근거의 기간이 오늘보다 과거(연·월이 기준 시점 이전)면 '이미 지난 "
    "일'로 과거형으로 서술하고 앞으로 다가올 일처럼 예측하지 말 것. 시점을 명시하지 않은 "
    "질문은 올해(현재 연도)와 가까운 미래를 답의 중심에 두고, 지난 흐름은 배경으로만 짧게 "
    "짚되 올해를 건너뛰지 말 것."
)
_LABEL_INSTRUCTION = (
    "이벤트는 반드시 한글 라벨로 부를 것(예: '이직·직업 변화') — career_change 같은 "
    "영문 내부 키를 답변에 노출하지 말 것."
)
_SELF_CHECK_INSTRUCTION = (
    "답변 작성 후 자체 검증: 답변에 등장한 모든 연도·월·날짜·간지·점수가 위 입력에 "
    "실제로 존재하는지 확인하고, 입력에 없는 항목은 삭제하거나 '해당 정보는 제공되지 "
    "않았다'로 바꿀 것. 특히 일주(日柱)·일간·용신 표기는 [원국·명식 구조]의 값과 글자까지 "
    "일치하는지 반드시 대조할 것(다른 간지로 적었으면 그 값으로 정정). 신살·십성의 주(柱) "
    "위치도 [위치:] 표기와 대조해 없는 주로 옮겨 적었으면 정정할 것('년·월에 있으면' 류 "
    "위치별 일반론을 실제 위치로 오인 금지)."
)
# 후속 턴 절제(항목 19) — 멀티턴에서 인사·앞 내용 재설명 반복 금지. 단 원국 사실(일주 등)은
# 글자 그대로 유지(후속 턴 일주 오답 방지 — 2026-06-23 데굴님 지적: '일주를 재인용 말라'가
# 일주를 기억으로 대충 생성→환각시키던 원인).
_FOLLOWUP_INSTRUCTION = (
    "이번은 대화의 후속 답변이다 — '안녕하세요/반갑습니다' 류 인사나 자기소개를 다시 "
    "하지 말고, 격국·용신·성향 등 배경을 길게 재설명하지 말 것(바로 이번 질문의 새 내용으로 "
    "답하되 필요한 최소 맥락만 한 문장 이내). 단, 일주·일간·용신·격국 등 원국 사실을 언급할 "
    "때는 반드시 [원국·명식 구조]에 적힌 값을 글자 그대로 쓰고, 기억으로 새로 지어내거나 다른 "
    "간지로 바꾸지 말 것(일주는 [원국·명식 구조]의 일주 간지 그대로)."
)
_OUT_OF_RANGE_INSTRUCTION = (
    "[참고 — 질문 기간 외 흐름]은 배경 맥락으로만 짧게 인용하고 메인 서술로 삼지 말 것. "
    "답변의 중심은 질문 기간 내 데이터다."
)
_DATE_TABLE_INSTRUCTION = (
    "[택일 결과] 표가 제공되었으므로 '날짜 정보가 없다' 류의 회피성 답변을 절대 하지 말 "
    "것. 표의 날짜·간지·사유를 그대로 인용해 1–3개 날짜를 명확히 추천할 것. 표 밖의 "
    "날짜를 임의로 만들지 말 것."
)
# [추천] 등급 날이 없는 표(2026-11-16) — '추천할 것' 지시가 근거 없는 날을 추천으로 끌어올린다.
# 표의 등급을 그대로 전하게 한다(회피성 답변 금지는 유지).
_DATE_TABLE_NO_RECOMMEND_INSTRUCTION = (
    "[택일 결과] 표가 제공되었으므로 '날짜 정보가 없다' 류의 회피성 답변을 절대 하지 말 "
    "것. 이 표에는 [추천] 등급 날이 없다 — 첫 문단에서 이 기간에 두드러지게 유리한 날은 "
    "없다고 분명히 밝히고, 이어서 '등급 기준' 줄이 짚은 걸리는 관계가 없는 날을 무난한 날로 "
    "1–2개 안내할 것. [무난]인 날을 추천일·가장 좋은 날로 올려 말하지 말 것. 표 밖의 날짜를 "
    "임의로 만들지 말 것."
)
# 그룹(다인) 택일 표(2026-11-17 데굴님: "모든 구성원을 대상으로 풀이 해주는게 나을 것 같아.
# 사용자 판단에 맡기는거지") — 한 사람 기준으로 한 날을 골라 주지 않고 구성원별 등급을 나란히
# 전한다. '1–3개 날짜를 명확히 추천' 지시는 구성원 등급이 엇갈릴 때 한쪽 등급을 덮는다.
_DATE_TABLE_GROUP_INSTRUCTION = (
    "[택일 결과] 표가 제공되었으므로 '날짜 정보가 없다' 류의 회피성 답변을 절대 하지 말 "
    "것. 이 표는 구성원별 풀이다 — 날짜마다 구성원 각자의 등급([추천]·[무난]·[회피])과 사유가 "
    "따로 적혀 있다. '등급 기준' 줄에 구성원 모두 [추천]인 날이 있으면 그 날을 먼저 안내하고, "
    "없으면 첫 문단에서 없다고 밝힐 것. 등급이 엇갈리는 날은 누구에게 어떤 등급이고 사유가 "
    "무엇인지 구성원별로 나란히 말할 것 — 한 구성원의 등급만 들어 그 날을 좋은 날·나쁜 날로 "
    "단정하지 말고, 어느 구성원을 기준으로 고를지는 사용자가 정하도록 맡길 것. 표에 없는 "
    "구성원 등급이나 표 밖의 날짜를 임의로 만들지 말 것."
)
# 표 등급·십성 인용 규칙(2026-11-16) — 등급을 바꿔 말하거나 한쪽 십성만 골라 쓰지 않게 한다.
_DATE_TABLE_GRADE_INSTRUCTION = (
    "[택일 표 인용 규칙] 표의 [추천]·[무난]·회피일 등급을 바꿔 말하지 말 것. 날을 풀이할 때는 "
    "표 사유에 적힌 그날의 천간 십성과 지지 십성을 함께 말하고, 천간이 기신·구신인 날을 지지 "
    "십성만 들어 유리한 날로 말하지 말 것. 사유에 '신호 없음'이라 적힌 날에 그 신호가 있다고 "
    "쓰지 말 것. 사유에 '걸리는 관계 N건'이 적힌 날은 그 관계를 주의 사유로 말하고, 걸리는 "
    "관계가 없는 날처럼('부딪힘·갈등이 없다' 등) 말하지 말 것 — 여러 날을 한 문장으로 묶을 "
    "때도 같다. 표 사유에 없는 사유(지출·경쟁·손실 등)를 십성 이름만으로 지어 붙이지 말 것."
)

# 이벤트 한글 라벨(21키 taxonomy_v2) — 내부 키 노출 방지(Phase 7).
_EVENT_KO: dict[str, str] = {str(k): v for k, v in _EVENT_KO_V2.items()}
# 근거 경로 내부 노트 제거(예: "(docs/05 회귀 기준 케이스)").
_INTERNAL_NOTE_RE = re.compile(r"\s*\((?:docs?/|내부|회귀)[^)]*\)")
# 저작 메타 괄호 — LLM 지시·금기·표현 제한 안내 등(예: "(windfall은 표현 제한 — 당첨 단정
# 금지, 변동성·과몰입 경고)", "(표현 제한)"). 근거 경로 등 사용자 노출 출력에서 제거한다.
# '(재성국 완성)'처럼 의미 있는 괄호는 키워드 미포함이라 보존된다(2026-06-16 챗 누출 정리).
_AUTHORING_PAREN_RE = re.compile(
    r"\s*\([^)]*(?:표현\s*제한|당첨|단정|번호\s*거부|로또|과몰입|투자\s*조언|고지|경계 동반)[^)]*\)"
)


def _clean_evidence_text(text: str) -> str:
    """근거 경로/보조 근거에서 내부·저작 메타 괄호를 제거한다(사용자 노출 정리)."""
    return _AUTHORING_PAREN_RE.sub("", _INTERNAL_NOTE_RE.sub("", text)).strip()


_FIRST_SENT_END_RE = re.compile(r"[다요죠]\.")


def first_sentence(text: str, limit: int = 120) -> str:
    """서술 텍스트의 첫 문장(종결어미 '다./요./죠.' 기준, 상한 길이 보호).

    리포트 섹션·채팅 답변의 '서두 반복 금지' 블록 재료(2026-07-06) — 직전 출력의 실제
    첫 문장을 다음 프롬프트에 제시해 같은 패턴 서두를 막는다. 해요체(…예요.) 답변도
    첫 문장에서 끊기도록 종결어미를 폭넓게 본다. 종결어미가 없으면 첫 줄.
    """
    stripped = text.strip()
    m = _FIRST_SENT_END_RE.search(stripped)
    snippet = stripped[: m.end()] if m else stripped.split("\n", 1)[0]
    return snippet[:limit].strip()


_POLARITY_KO = {
    "positive": "우호적",
    "negative_or_forced": "부담·비자발 계열",
    "conditional": "조건부",
    "neutral": "중립",
    # 시주 미상으로 용희신이 미확정인 명식 — 극성(길흉)을 LLM 에 넘기지 않는다(2026-10-06).
    "unconfirmed": "극성 보류(시주 미상·용희신 미확정)",
}


def polarity_ko(value: str) -> str:
    """극성 → 한글(내부 어휘 노출 방지)."""
    return _POLARITY_KO.get(value, value)


# 택일 추천 등급 → 한글 라벨(내부 enum 노출 방지 — LLM이 'recommended'를 그대로 인용하던 결함
# 차단, 2026-07-01 데굴님 지적). recommended|acceptable|avoid.
_RECOMMENDATION_KO = {"recommended": "추천", "acceptable": "무난", "avoid": "회피"}


def recommendation_ko(value: str) -> str:
    """택일 추천 등급 → 한글(내부 어휘 노출 방지)."""
    return _RECOMMENDATION_KO.get(value, value)


#: LLM에 전달할 억제 사유 allowlist — 원시 reason_codes를 통째로 넘기지 않는다.
#: 내부 계산 사유·shadow 코드·설명 불필요 enum이 프롬프트에 새는 것을 막는다.
_GROUNDING_CODE_ALLOWLIST: dict[str, str] = {
    "SUPPRESS_minor_layer_only": "MINOR_LAYER_ONLY",
}
#: 층위 한글 라벨(표시 전용) — 상위/하위 구분은 layer_evidence_scope가 단독으로 판정한다.
_LAYER_KO: dict[str, str] = {
    "daewoon": "대운", "sewoon": "세운", "wolwoon": "월운", "ilwoon": "일운",
}


def _layer_grounding(c) -> LlmLayerGrounding | None:
    """후보의 기간 근거를 LLM용으로 정규화한다(점수·등급·순위 불변).

    판정은 `classify_layer_evidence_scope` 한 곳에서만 한다 — 여기서 따로 재계산하면
    P2 랭킹 게이트와 어긋난다. 입력은 `candidate_source_layers`(후보별 기여)이며
    `stack_layers`(평가 스택 구성)는 읽지 않는다.

    근거 코드는 legacy DTO의 실제 운반 필드인 `evidence_path`에서 읽는다.
    `reason_codes` 폴백은 V2 후보를 직접 넘기는 호출자를 위한 것이며, 운영 주 경로는
    `evidence_path`다(to_legacy_candidate가 여기에 옮긴다).

    Returns:
        후보별 기여 층위가 확인된 경우에만 grounding. 현재 엔진은 이를 수집하지 않으므로
        운영 경로에서는 항상 None이다 — 층위를 지어내는 대신 기존 동작(층위 언급 없음)을
        유지한다. 실제 수집은 P2-PROV 이후.
    """
    if not period_v2_config.EVENT_LOCAL_TRIGGER_GATE_ENABLED:
        return None  # P2-1 산출은 되지만 노출은 P2-3 플래그로 연다(프롬프트 불변)
    layers = list(getattr(c, "candidate_source_layers", []) or [])
    scope = classify_layer_evidence_scope(layers)
    if scope is LayerEvidenceScope.UNKNOWN:
        return None
    raw_codes = list(getattr(c, "evidence_path", []) or []) or list(
        getattr(c, "reason_codes", []) or []
    )
    codes = [_GROUNDING_CODE_ALLOWLIST[r] for r in raw_codes if r in _GROUNDING_CODE_ALLOWLIST]
    return LlmLayerGrounding(
        source_layers=normalize_layers(layers),
        has_upper_layer_support=scope is LayerEvidenceScope.UPPER_SUPPORTED,
        minor_layer_only=scope is LayerEvidenceScope.MINOR_ONLY,
        confidence_adjusted=bool(codes),
        grounding_codes=codes,
    )


#: P2 범위 판정 관측 로그 — 선별을 바꾸지 않는 동안에도 분포를 남긴다.
_process_log = logging.getLogger(__name__)


def candidate_audit_key(index: int, candidate: EventCandidate, subject_id: str | None) -> str:
    """후보 1건의 안정적 감사 식별자 (P2-3a).

    `event_key`만으로는 같은 사건의 여러 기간을 구분하지 못한다. 주체·기간을 포함하고,
    같은 (키·기간) 후보가 둘 이상일 때를 대비해 입력 목록의 위치도 넣는다 — 같은 입력
    목록에 대해 legacy·scoped 두 선택이 같은 키를 보도록 하는 것이 목적이다.

    Args:
        index: 축소 **이전** 후보 목록에서의 위치.
        candidate: 대상 후보.
        subject_id: 후보의 주체.

    Returns:
        `subject|index|event_key|period` 형태의 결정적 문자열.
    """
    return f"{subject_id or ''}|{index}|{candidate.event_key}|{candidate.period}"


def resolve_process_scopes(
    candidates: list[EventCandidate],
    *,
    process_context=None,
) -> dict[str, CandidateProcessScope]:
    """후보 전체의 진행-사실 범위를 **축소 전에** 산출한다 (P2-3a).

    Top-N을 뽑은 뒤 붙이면 이미 탈락한 후보를 교정할 수 없다. 그래서 `reduce_*` 호출
    직전에 전수 계산한다.

    점수·등급·순위·선별을 건드리지 않는다 — 산출물은 감사 채널로만 나간다. 실제 선별
    반영은 P2-3c(플래그 ON) 이후다.

    Args:
        candidates: 축소 이전 후보 목록.
        process_context: `RequestProcessContext`. None이면 빈 결과(기존 동작 유지).

    Returns:
        `candidate_audit_key` → 범위 판정. context가 없으면 빈 dict.
    """
    if process_context is None:
        return {}
    from .process_event_compatibility import resolve_candidate_scope

    facts = process_context.usable()
    subject_id = process_context.subject_id
    source_status = getattr(process_context, "source_status", None)
    scopes: dict[str, CandidateProcessScope] = {}
    for index, candidate in enumerate(candidates):
        scopes[candidate_audit_key(index, candidate, subject_id)] = (
            resolve_candidate_scope(
                list(candidate.candidate_source_layers),
                candidate.event_key,
                facts=facts,
                subject_id=subject_id,
                source_status=source_status,
            )
        )
    return scopes


def summarize_process_scopes(
    scopes: dict[str, CandidateProcessScope],
) -> dict[str, int]:
    """범위 판정 분포 — dual-run 이전 단계의 관측값.

    **`0`과 `측정 불가`를 섞지 않는다.** `entry_scope` producer가 없는 동안
    `BYPASS_INCOMPLETE_COVERAGE`로 빠진 건수를 따로 세어야, "active process가 없었다"와
    "판정 입력이 없었다"를 구분할 수 있다(F1).

    Args:
        scopes: `resolve_process_scopes` 결과.

    Returns:
        게이트 동작별 건수 + 총계.
    """
    counts: dict[str, int] = {"total": len(scopes)}
    for scope in scopes.values():
        counts[scope.gate_action.value] = counts.get(scope.gate_action.value, 0) + 1
    return counts


def _run_scoped_selection(
    candidates: list[EventCandidate],
    keys: list[str],
    scopes: dict[str, CandidateProcessScope],
    legacy_selected: list[EventCandidate],
    *,
    graph_scope: list,
    period_start: str | None,
    period_end: str | None,
    month_bounds: dict[str, tuple[str, str]] | None,
    overview_mode: bool,
    facts: list | None = None,
):
    """게이트를 적용한 두 번째 선별 + 비교 (P2-3b, 감사 전용).

    `ENFORCE_LOCAL_ONLY` 후보만 스냅샷에서 빼고 **같은 선별기**를 다시 돌린다. 게이트를
    선별기 안에 심지 않는 이유는 legacy 경로를 한 줄도 건드리지 않기 위해서다.

    Args:
        candidates: 축소 이전 후보 목록(두 실행의 공통 출발점).
        keys: 후보별 안정 ID.
        scopes: 후보별 범위 판정.
        legacy_selected: 이미 확정된 legacy 선택 결과.
        graph_scope: 후보 범위 필터.
        period_start: 질문 기간 시작.
        period_end: 질문 기간 끝.
        month_bounds: 절기 경계.
        overview_mode: 총운형 선별 여부.

    Returns:
        `DualRunAudit`.
    """
    from .process_dual_run import compare_candidate_selections

    key_of = {id(c): k for c, k in zip(candidates, keys, strict=True)}
    kept = [
        c
        for c, k in zip(candidates, keys, strict=True)
        if (s := scopes.get(k)) is None
        or s.gate_action is not EventGateAction.ENFORCE_LOCAL_ONLY
    ]
    if overview_mode:
        scoped_selected, _, _ = reduce_overview_candidates(
            kept, period_start, period_end, month_bounds=month_bounds
        )
        scoped_selected = sorted(scoped_selected, key=lambda c: (-c.score, c.period))
    else:
        scoped_selected, _ = reduce_with_context(
            kept, graph_scope, period_start, period_end, month_bounds=month_bounds
        )
    return compare_candidate_selections(
        keys=keys,
        candidates=candidates,
        scopes=scopes,
        legacy_keys=[key_of[id(c)] for c in legacy_selected if id(c) in key_of],
        scoped_keys=[key_of[id(c)] for c in scoped_selected if id(c) in key_of],
        facts=facts,
    )


def _direction_for(c: EventCandidate) -> str:
    """후보의 방향(길흉)+타이밍 라벨 — '조건부' 4값 축소 대신 또렷한 방향. 없으면 polarity 폴백."""
    lbl = direction_label(c.quality, c.timing)
    return lbl or polarity_ko(str(c.polarity))


# 결과 유불리(favorability) 밴드 — 발생 가능성(score)과 분리된 길흉 채널. 중립대(±0.2)는 빈
# 문자열(노출 안 함). 시험 합·불·특수직군·퇴직 리스크·이직 압박/기회가 합산된 net 유불리.
_FAVORABILITY_BAND_TH = 0.2


def _favorability_ko(favorability: float) -> str:
    """favorability(−1~1) → 유불리 밴드 라벨(중립은 빈 문자열)."""
    if favorability >= _FAVORABILITY_BAND_TH:
        return "유리(결과 우호)"
    if favorability <= -_FAVORABILITY_BAND_TH:
        return "불리(결과 주의)"
    return ""


# 기반 최고 달 지목용 — 운 품질 등급 우선순위(길 방향만). 그 기간에 이 등급의 달이 있으면
# 질문 사건과 무관하게 '가장 도움되는 시기'로 명시 노출(intent 질문에서 누락 방지).
_BEST_GRADE_PRIORITY = ("강한 용신운", "용신운(부분)")


def _best_quality_months(rows: list[MonthOverviewRow]) -> str:
    """그 기간 운 품질 최고 달(강한 용신운 우선, 없으면 용신운 부분) — 'YYYY-MM(등급)' 목록.

    길 방향 등급만 대상(기신·혼합은 '좋은 달'로 지목하지 않는다). 너무 길지 않게 최대 3개.
    """
    return ", ".join(
        f"{r.period}({r.luck_grade})" for r in best_quality_rows(rows, limit=3)
    )


def event_ko(key: EventKey | str) -> str:
    """EventKey → 한글 라벨(미등록 시 키 그대로)."""
    return _EVENT_KO.get(str(key), str(key))


def _period_bounds(
    period: str, month_bounds: dict[str, tuple[str, str]] | None = None
) -> tuple[str, str]:
    """후보 기간 라벨('2026'/'2026-05'/'2026-05-03') → ISO 구간.

    월 라벨은 절기 월이라 캘린더 월 경계로 잡으면 절입 직전 날을 다음 달로 오인한다
    (2026-07-04는 절기상 甲午인데 캘린더 2026-07로 잡힘). month_bounds가 주어지면 그
    절기 양력 경계를 우선 사용한다(월운 절기 경계 맵 — _month_seolgi_bounds).
    """
    if len(period) == 4:
        return f"{period}-01-01", f"{period}-12-31"
    if len(period) == 7:
        if month_bounds and period in month_bounds:
            return month_bounds[period]
        return f"{period}-01", f"{period}-31"
    return period, period


def in_question_range(
    period: str,
    start: str | None,
    end: str | None,
    month_bounds: dict[str, tuple[str, str]] | None = None,
) -> bool:
    """후보 기간이 질문 기간과 겹치는가(ISO 문자열 비교, 월은 절기 경계 우선)."""
    if not start and not end:
        return True
    p_start, p_end = _period_bounds(period, month_bounds)
    q_start, _ = _period_bounds(start, month_bounds) if start else ("0000-01-01", "")
    _, q_end = _period_bounds(end or start or "9999", month_bounds)
    return p_start <= q_end and p_end >= q_start


def _month_seolgi_bounds(result: ManseV2Result) -> dict[str, tuple[str, str]]:
    """월운 라벨(YYYY-MM) → 절기 월 양력 경계(절입~다음 절입 전일) ISO 매핑.

    월 후보 기간 비교를 절기 기준으로 맞춘다 — 캘린더 월 경계는 절입 직전 초순일을 다음
    절기월로 오인하기 때문(질문일이 속한 절기월이 '지난 달'로 밀려나던 결함 보정).
    """
    lc = result.luck_cycles
    if lc is None:
        return {}
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo

    from saju_manse_core.calendar.solar_terms import get_table

    tz_name = result.time_correction.timezone if result.time_correction else "Asia/Seoul"
    try:
        tz = ZoneInfo(tz_name)
        table = get_table()
    except Exception:  # noqa: BLE001 — 절기 테이블 부재 시 캘린더 경계로 폴백
        return {}
    out: dict[str, tuple[str, str]] = {}
    for p in lc.monthly_luck:
        try:
            y, m = int(p.label[:4]), int(p.label[5:7])
            mid = datetime(y, m, 15, 12, 0, tzinfo=tz)
            prev_jeol, next_jeol = table.bounding_month_terms(mid)
            out[p.label] = (
                prev_jeol.astimezone(tz).date().isoformat(),
                (next_jeol.astimezone(tz).date() - timedelta(days=1)).isoformat(),
            )
        except (ValueError, TypeError, AttributeError):
            continue
    return out


#: 단일 달 창의 후보 '강도 맥락' 줄 — 상대 순위 대신 절대 강도만 따르게 한다(2026-10-23).
SINGLE_PERIOD_RANK_NOTE = (
    "  강도 맥락: 질문 창에 달이 하나뿐이라 상대 순위 없음 — 위 절대 강도 표현"
    "('조짐이 약하게 있습니다' 등)만 그대로 따르고, '가장 유력한 달·가장 강하게 움직이는 달'처럼 "
    "다른 달과 비교하는 표현을 쓰지 말 것(비교 대상이 입력에 없다)."
)
#: 단일 달 창의 종합 블록 머리 — '유력 달·1위' 어휘를 쓰지 않는다(2026-10-23).
SINGLE_PERIOD_SUMMARY_HEADER = (
    "[질문 달 종합 — 창에 달이 하나라 순위 없음. 아래 우세 사건·유불리·주의를 그대로 함께 "
    "밝히되, '가장 유력한 달'·'1위' 같은 비교 표현은 쓰지 말 것(이 달의 절대 강도 표현만 따를 것)]"
)
#: 달 서술 의무를 싣지 않는 턴의 종합 블록 머리(2026-12-28) — 고르기 틀·이어 묻는 턴. 달 순위는
#: 시기를 가리킬 때 고를 자료로만 남긴다('누락 금지'가 달별 풀이를 턴마다 되풀이하게 했다).
TIMELINE_OPTIONAL_RANK_HEADER = (
    "[유력 달 종합 — 시기 참고 자료. 이 턴은 달별 흐름을 풀지 않는다: 아래 달을 차례로 서술하지 "
    "말고, 시기를 한 문장으로 가리킬 때만 이 가운데서 고를 것(고른 달의 우세 사건·유불리는 "
    "그대로 밝힐 것)]"
)
#: 종합 블록 머리의 연 단위 꼴(2027-01-01 후속 2) — 표의 줄이 해(세운)일 때 쓴다. "몇 년도에
#: 이직하게 될까?"의 줄은 '1위 2027 丁未'인데 머리말은 '유력 달 종합 … 각 달을 서술할 때'였다.
#: 월 단위 머리말 문구는 그대로다.
SINGLE_PERIOD_SUMMARY_HEADER_YEAR = (
    "[질문 해 종합 — 창에 해가 하나라 순위 없음. 아래 우세 사건·유불리·주의를 그대로 함께 "
    "밝히되, '가장 유력한 해'·'1위' 같은 비교 표현은 쓰지 말 것(이 해의 절대 강도 표현만 따를 것)]"
)
TIMELINE_OPTIONAL_RANK_HEADER_YEAR = (
    "[유력 해 종합 — 시기 참고 자료. 이 턴은 해별 흐름을 풀지 않는다: 아래 해를 차례로 서술하지 "
    "말고, 시기를 한 문장으로 가리킬 때만 이 가운데서 고를 것(고른 해의 우세 사건·유불리는 "
    "그대로 밝힐 것)]"
)
OVERVIEW_RANK_HEADER = (
    "[유력 달 종합 — 이 순위는 '시기 짚기' 참고 자료다. 총운·조망 답변의 "
    "서술 골격은 [이벤트 후보] 목록이며 이 달 순위가 서술 비중 기준이 "
    "아니다. 아래 달을 서술할 때는 우세 사건·유불리·주의를 그대로 함께 "
    "밝힐 것]"
)
OVERVIEW_RANK_HEADER_YEAR = (
    "[유력 해 종합 — 이 순위는 '시기 짚기' 참고 자료다. 총운·조망 답변의 "
    "서술 골격은 [이벤트 후보] 목록이며 이 해 순위가 서술 비중 기준이 "
    "아니다. 아래 해를 서술할 때는 우세 사건·유불리·주의를 그대로 함께 "
    "밝힐 것]"
)
DUTY_RANK_HEADER = (
    "[유력 달 종합 — 엔진 확정 골자. 각 달을 서술할 때 아래의 우세 "
    "사건·유불리·주의를 반드시 그대로 함께 밝힐 것(누락 금지)]"
)
DUTY_RANK_HEADER_YEAR = (
    "[유력 해 종합 — 엔진 확정 골자. 각 해를 서술할 때 아래의 우세 "
    "사건·유불리·주의를 반드시 그대로 함께 밝힐 것(누락 금지)]"
)


def rank_summary_header(
    *, yearly: bool, single: bool, overview: bool, no_duty: bool, side_asked: bool,
) -> str:
    """종합 블록(유력 달·해 종합)의 머리말을 고른다 — 턴의 틀과 표의 단위(달·해)에 맞춘다.

    틀의 우선순위는 종전과 같다: 단일 시기 창 > 총운·조망 > 달 서술 의무 없는 턴 > 유리·불리
    한쪽을 물은 턴 > 기본(누락 금지). 단위만 더해졌다 — 표의 줄이 해(세운)면 '해' 꼴을 쓴다.

    Args:
        yearly: 표의 줄이 연 단위인가.
        single: 창에 시기가 하나뿐인가(순위 어휘 없음).
        overview: 총운·조망 모드인가.
        no_duty: 달 서술 의무를 싣지 않는 턴인가(고르기 틀·이어 묻는 턴·구조 질문).
        side_asked: 유리·불리 한쪽을 물은 턴인가.
    """
    if single:
        return SINGLE_PERIOD_SUMMARY_HEADER_YEAR if yearly else SINGLE_PERIOD_SUMMARY_HEADER
    if overview:
        return OVERVIEW_RANK_HEADER_YEAR if yearly else OVERVIEW_RANK_HEADER
    if no_duty:
        return TIMELINE_OPTIONAL_RANK_HEADER_YEAR if yearly else TIMELINE_OPTIONAL_RANK_HEADER
    if side_asked:
        return SIDE_RANK_HEADER_YEAR if yearly else SIDE_RANK_HEADER
    return DUTY_RANK_HEADER_YEAR if yearly else DUTY_RANK_HEADER


#: 질문 사건을 '동반 신호로만' 격하하지 않는 점수 하한 — tone_for_score '가능성이 높습니다'(70).
ASKED_EVENT_STRONG_MIN = 70


def asked_event_score_in_period(
    candidates: Iterable[object], period: str, event_key: object | None,
) -> int | None:
    """그 기간에 선별된 질문 사건 후보의 최고 점수(없으면 None).

    유력 달 종합의 '동반 신호로만' 격하 판정 입력(2026-10-24). 후보의 event_key 는 enum 또는
    문자열 어느 쪽이든 value 로 비교한다.
    """
    if event_key is None:
        return None
    asked = getattr(event_key, "value", None) or str(event_key)
    best: int | None = None
    for c in candidates:
        if str(getattr(c, "period", "")) != period:
            continue
        key = getattr(c, "event_key", "")
        if (getattr(key, "value", None) or str(key)) != asked:
            continue
        score = int(getattr(c, "score", 0))
        best = score if best is None or score > best else best
    return best


def tone_for_score(score: int) -> str:
    """점수 → 표현 강도(docs/06 매핑표)."""
    if score >= 85:
        return "신호가 매우 강합니다"
    if score >= 70:
        return "가능성이 높습니다"
    if score >= 55:
        return "흐름이 나타날 수 있습니다"
    if score >= 40:
        return "조짐이 약하게 있습니다"
    return "뚜렷한 신호는 없습니다"


def reduce_candidates(
    candidates: list[EventCandidate],
    graph_scope: list[EventKey],
    top_n: int = TOP_N_CANDIDATES,
    score_floor: int = SCORE_FLOOR,
    period_start: str | None = None,
    period_end: str | None = None,
    month_bounds: dict[str, tuple[str, str]] | None = None,
    side: AskedSide = SIDE_NONE,
    side_of: SideOf | None = None,
) -> list[EventCandidate]:
    """이벤트 후보 축소 — graphScope + 임계값 + **질문 기간 필터** + Top N.

    기간 필터(P2): '올해' 질문에 과거 100점 후보가 메인이 되는 문제 차단.
    기간 외 상위 후보는 reduce_with_context()로 별도 분리 제공.

    `side`(2027-01-01): 질문이 묻는 쪽. 기본 'none'이면 종전대로 가능성 순 상위 N개이고,
    그 밖에는 `asked_side.select_by_side` 가 쪽을 먼저 가른 뒤 그 안에서 가능성 순으로 고른다.
    `side_of` 는 후보 → 쪽 판정(간지 역할 뉘앙스까지 본 판정을 호출부가 넘긴다).
    """
    ranked = scoped_ranked_candidates(
        candidates, graph_scope, period_start, period_end, month_bounds, score_floor,
    )
    if side != SIDE_NONE:
        return select_by_side(ranked, side, top_n, side_of)
    return ranked[:top_n]


def scoped_ranked_candidates(
    candidates: list[EventCandidate],
    graph_scope: list[EventKey],
    period_start: str | None,
    period_end: str | None,
    month_bounds: dict[str, tuple[str, str]] | None = None,
    score_floor: int = SCORE_FLOOR,
) -> list[EventCandidate]:
    """질문 사건 범위·점수 하한·질문 기간을 통과한 후보 전부 — 선별 순위대로(자르지 않는다).

    `reduce_candidates` 의 모집단이자 기간 구성·추천 시기 줄의 입력이다. 기간 전체에 대한 주장
    ('유리한 달이 여덟')은 상위 N개가 아니라 이 목록으로 센다.
    """
    scoped = [
        c
        for c in candidates
        if (not graph_scope or c.event_key in graph_scope)
        and c.score >= score_floor
        and in_question_range(c.period, period_start, period_end, month_bounds)
    ]
    # 선별 순위(2026-11-20 개정 — 리포트 `_CANDIDATE_RANK_KEY` 와 같은 규칙): 현실 적합 → 점수 →
    # 과거 유사 → raw 가중 합 → 시점·키. 과거 유사도는 이미 점수 보정에 들어가 있으므로 동점
    # 가름에만 쓴다. 종전 (현실 적합 → 과거 유사 → 점수)에서는 입사 이력과 글자가 겹치는 74~77점
    # 달이 98점 달을 밀어내 '유력한 달'이 LLM 입력에서 통째로 빠졌다(실답 web-mwobgi4o).
    # 개인 시그니처 미배선 시 life_fit·personal_match=0이라 (-score, -raw_total) 정렬과 동치.
    return sorted(scoped, key=_life_fit_sort_key)


# ── 총운형 다변화 선별 (2026-07-14 데굴님 설계 확정) ─────────────────────
#
# 실측 결함: "앞으로 1년 주요 이벤트" 같은 총운 질문에 단일 도메인 질문과 동일한 순수
# 점수순 Top-N을 적용 → 강한 십성 유입 해에 한 사건이 기간만 바꿔 5슬롯을 독점(재물
# 변화 ×5), 답변이 한 도메인으로 쏠림. 해법은 균등 배분(라운드로빈)이 아니라 **중복을
# 압축한 뒤 유효 신호 범위 안에서 조망성 확보**:
#   ①의미 클러스터링(event_key+길흉 방향+지배 신호 계열 — 반대 방향·원인 다른 독립
#     피크는 분리, 기간 반복은 대표+supporting_periods로 집계)
#   ②품질 게이트 다양화(전체 최고 1개 → 미포함 도메인 후보는 절대·상대·life_fit 게이트
#     통과 시에만 추가 → 남는 슬롯 점수순, 동일 도메인은 다른 유효 도메인이 있는 동안
#     최대 2개 — 약한 후보를 억지로 끌어올리지 않고, 압도 도메인은 집중 보존)
#   ③life_fit 계층 불변(다양화는 정렬 계층 안에서만) ④Top 3~5는 목표 범위(강제 충원 금지).
# 특정 도메인 질문은 reduce_candidates 기존 로직 그대로(회귀 0).

_overview_log = logging.getLogger(__name__)

# 커버리지 품질 게이트 — 절대 최소점수 / 전체 최고점 대비 허용 격차 / life_fit 허용 격차.
OVERVIEW_COVERAGE_MIN_SCORE = 55
OVERVIEW_RELATIVE_WINDOW = 30
OVERVIEW_LIFE_FIT_WINDOW = 0.15
# 동일 도메인 상한(조건부 — 미포함 유효 도메인 클러스터가 남아 있을 때만 적용).
OVERVIEW_DOMAIN_CAP = 2
# 근-최고점(co-top) 창(2026-07-14 실사용 2차 결함) — 최고점과 이 격차 이내의 클러스터는
# '주요 이벤트' 그 자체이므로 커버리지보다 먼저 선정한다. 실측: 커버리지 패스가 슬롯을
# 전부 소모해 결혼 신호 98점이 이동 82·건강 75점에 밀려 탈락(총운이 최상위 사건을 누락).
OVERVIEW_CO_TOP_WINDOW = 10
# fan-out 캡(2026-09-10 사용자 승인 — daily 클론 감사 이식): 같은 시기·같은 지배 신호에서
# 갈라진 사건은 최대 2개만 조망에 올리고, 나머지는 대표에 '접힘' 메타로 남긴다. 40명식 shadow:
# 클론 쌍 2.05→1.23/명식, 시기 3.48→3.77, 도메인 3.20→3.33(선별을 넓게 뽑은 뒤 캡·재충원).
OVERVIEW_FANOUT_CAP = 2
# 선정 제외 강신호 메타의 포함 기준(2026-07-14 3차 평가 — 데굴님 확정): co-top 창(−10)
# 만으로는 85점급 '강' 신호가 여전히 침묵 가능(최고점 100 기준 창 밖) → 상대 창은
# 커버리지 게이트와 동일(−30), 절대 하한은 '가능성이 높습니다' 등급(70). 나열 폭주
# 방지 캡 3건(정렬순 상위).
OVERVIEW_DROPPED_META_MIN = 70
OVERVIEW_DROPPED_META_CAP = 3

_QUALITY_POS = frozenset({"opportunity", "achievement", "resolution"})
_QUALITY_NEG = frozenset({"loss", "pressure", "conflict"})


def _overview_direction(c: EventCandidate) -> str:
    """길흉 방향 축 — quality 길·흉군 우선, 없으면 favorability 부호(반대 방향 병합 금지)."""
    if c.quality in _QUALITY_POS:
        return "pos"
    if c.quality in _QUALITY_NEG:
        return "neg"
    if c.favorability > 0.15:
        return "pos"
    if c.favorability < -0.15:
        return "neg"
    return "mixed"


def _dominant_trigger(c: EventCandidate) -> str:
    """지배 신호 계열(|weight| 최대 신호의 type) — 원인이 다른 독립 피크의 분리 축."""
    if not c.signals:
        return ""
    return max(c.signals, key=lambda s: abs(s.weight)).type


def overview_cluster_key(c: EventCandidate) -> tuple[str, str, str]:
    """총운 다변화의 의미 클러스터 키 — 사건×길흉 방향×지배 신호 계열.

    reduce_overview_candidates의 클러스터 축과 동일하며, 생애 변곡점 연표(lifetime_scan)가
    같은 축으로 중복을 압축한다(docs/10 3-1 — 2026-08-13 생애 개편).
    """
    return (str(c.event_key), _overview_direction(c), _dominant_trigger(c))


def _life_fit_sort_key(c: EventCandidate) -> tuple:
    """채팅 후보 선별의 정렬 계층 — 현실 적합 > 점수 > 과거 유사 > raw > 시점·키.

    `reduce_candidates`·총운형 선별·기간 외 참고가 함께 쓰는 단일 키(2026-11-20: 과거 유사를 점수
    뒤로 — LIFE_EVENT_INFERENCE.md §1). 엔진의 `lei_rank_key` 는 바꾸지 않았다.
    """
    return (
        -getattr(c, "life_fit", 0.0),
        -c.score,
        -getattr(c, "personal_match", 0.0),
        -getattr(c, "raw_total", 0.0),
        c.period,
        str(c.event_key),
    )


def reduce_overview_candidates(
    candidates: list[EventCandidate],
    period_start: str | None,
    period_end: str | None,
    month_bounds: dict[str, tuple[str, str]] | None = None,
    top_n: int = TOP_N_CANDIDATES,
    score_floor: int = SCORE_FLOOR,
    fanout_cap: int | None = OVERVIEW_FANOUT_CAP,
) -> tuple[list[EventCandidate], dict[int, str], list[str]]:
    """총운형 후보 선별 — 의미 클러스터링 + 품질 게이트 다양화 + fan-out 캡.

    fanout_cap: 같은 (시기, 지배 신호) 클러스터 상한(기본 2). 세 패스를 top_n 의 3배 예산으로
        돌린 뒤 캡을 적용하고 top_n 으로 자른다(재충원). None 이면 캡 없음(이전 거동).

    Returns:
        (선별 후보, {선별 인덱스: 반복 신호 노트}, 선정 제외 강신호 메타 줄들).
        유효 클러스터가 top_n보다 적으면 그 수만 반환한다(약한 후보 강제 충원 금지 —
        Top 3~5는 목표 범위). 제외 메타는 근-최고점 미선정 클러스터 한정.
    """
    pool = sorted(
        (
            c for c in candidates
            if c.score >= score_floor
            and in_question_range(c.period, period_start, period_end, month_bounds)
        ),
        key=_life_fit_sort_key,
    )
    if not pool:
        return [], {}, []

    # ① 의미 클러스터링 — 대표(정렬 최상위) + 보조 기간 집계.
    clusters: dict[tuple, dict] = {}
    order: list[tuple] = []
    for c in pool:
        key = overview_cluster_key(c)
        if key not in clusters:
            clusters[key] = {"rep": c, "periods": [c.period], "count": 1}
            order.append(key)
        else:
            clusters[key]["periods"].append(c.period)
            clusters[key]["count"] += 1
    ranked = [clusters[k] for k in order]  # pool 정렬 순서 = 대표 정렬 순서

    # ② 품질 게이트 다양화 — 전체 최고 1개 → 미포함 도메인 → 점수순 충원.
    top = ranked[0]
    top_score = top["rep"].score
    top_fit = getattr(top["rep"], "life_fit", 0.0)

    def _domain_of(cl: dict) -> str:
        return EVENT_DOMAIN.get(cl["rep"].event_key, "general")

    def _passes_gate(cl: dict) -> bool:
        rep = cl["rep"]
        return (
            rep.score >= OVERVIEW_COVERAGE_MIN_SCORE
            and rep.score >= top_score - OVERVIEW_RELATIVE_WINDOW
            and getattr(rep, "life_fit", 0.0) >= top_fit - OVERVIEW_LIFE_FIT_WINDOW
        )

    selected: list[dict] = [top]
    covered = {_domain_of(top)}
    remaining = [cl for cl in ranked[1:]]
    budget = top_n * 3 if fanout_cap else top_n  # 캡 적용 시 넓게 뽑아 재충원

    def _domain_count(d: str) -> int:
        return sum(1 for s in selected if _domain_of(s) == d)

    def _uncovered_valid_exists(exclude: dict) -> bool:
        return any(
            _domain_of(o) not in covered and _passes_gate(o)
            for o in remaining if o is not exclude and o not in selected
        )

    # co-top 패스 — 최고점 근접 클러스터는 도메인 커버리지보다 먼저(그 자체가 '주요
    # 이벤트'). 게이트·조건부 도메인 캡은 동일 적용(단일 도메인 90점대 나열로의 회귀 방지).
    for cl in remaining:
        if len(selected) >= budget:
            break
        if cl["rep"].score < top_score - OVERVIEW_CO_TOP_WINDOW:
            continue  # 정렬은 life_fit 우선이라 점수 비단조 — 창 밖만 건너뛴다
        if not _passes_gate(cl):
            continue
        d = _domain_of(cl)
        if _uncovered_valid_exists(cl) and _domain_count(d) >= OVERVIEW_DOMAIN_CAP:
            continue
        selected.append(cl)
        covered.add(d)

    # 커버리지 패스 — 미포함 도메인의 최상위 클러스터를 게이트 통과 시에만 1개씩.
    for cl in remaining:
        if len(selected) >= budget:
            break
        d = _domain_of(cl)
        if cl in selected or d in covered or not _passes_gate(cl):
            continue
        selected.append(cl)
        covered.add(d)
    # 충원 패스 — 남는 슬롯은 정렬순, 단 품질 게이트 통과 클러스터만(유효 신호 범위
    # 안에서 조망 — 약한 후보로 3~5개를 강제 충원하지 않는다). 동일 도메인 상한은
    # '미포함 유효 도메인이 남아 있을 때만' 적용(조건부) — 압도 도메인 집중은 보존.
    for cl in remaining:
        if len(selected) >= budget:
            break
        if cl in selected or not _passes_gate(cl):
            continue
        d = _domain_of(cl)
        uncovered_valid = any(
            _domain_of(o) not in covered and _passes_gate(o)
            for o in remaining if o is not cl and o not in selected
        )
        if (
            uncovered_valid
            and sum(1 for s in selected if _domain_of(s) == d) >= OVERVIEW_DOMAIN_CAP
        ):
            continue
        selected.append(cl)
        covered.add(d)

    # fan-out 캡 — 같은 (시기, 지배 신호) 에서 갈라진 사건은 상한까지만, 나머지는 접힘.
    folded_by_key: dict[tuple[str, str], list[dict]] = {}
    folded_set: list[dict] = []
    if fanout_cap:
        kept: list[dict] = []
        seen: dict[tuple[str, str], int] = {}
        for cl in selected:
            fo_key = (str(cl["rep"].period), _dominant_trigger(cl["rep"]))
            if seen.get(fo_key, 0) >= fanout_cap:
                folded_by_key.setdefault(fo_key, []).append(cl)
                folded_set.append(cl)
                continue
            seen[fo_key] = seen.get(fo_key, 0) + 1
            kept.append(cl)
        selected = kept[:top_n]

    out: list[EventCandidate] = []
    notes: dict[int, str] = {}
    for idx, cl in enumerate(selected):
        out.append(cl["rep"])
        parts: list[str] = []
        if cl["count"] > 1:
            others = sorted(p for p in cl["periods"] if p != cl["rep"].period)
            parts.append(
                f"반복 신호: 같은 계열 신호가 {', '.join(others)}에도 나타남"
                f"(총 {cl['count']}회 — 대표 시기 {cl['rep'].period})"
            )
        fo_key = (str(cl["rep"].period), _dominant_trigger(cl["rep"]))
        folded = folded_by_key.pop(fo_key, [])
        if folded:
            labels = ", ".join(
                _EVENT_KO_V2.get(f["rep"].event_key, str(f["rep"].event_key)) for f in folded
            )
            parts.append(
                f"같은 시기·같은 신호에서 갈라진 사건(접힘): {labels} — 별개 사건으로 나열하지 "
                "말고 이 사건의 다른 얼굴로 함께 서술 가능"
            )
        if parts:
            notes[idx] = " / ".join(parts)

    # 선정 제외 강신호 메타(2026-07-14 not_selected_due_to_limit — 감수 확정 방식):
    # 근-최고점(co-top 창)인데 개인화 가중·슬롯 제한으로 밀린 클러스터는 '신호 없음'이
    # 아니다 — 제한 언급용 메타로 노출한다. 실측: 데굴님 총운에서 결혼 신호 98점이
    # 완전 침묵해 후속 질문("애정운은 없어?")에서야 드러난 결함.
    dropped: list[str] = []
    for cl in ranked:
        if len(dropped) >= OVERVIEW_DROPPED_META_CAP:
            break
        if cl in selected:
            continue
        rep = cl["rep"]
        # '강' 등급(≥70) + 커버리지 상대 창(−30) 이내만 — 85점급 침묵 방지(3차 확대),
        # 그 아래는 노이즈로 보고 메타에서도 생략.
        if (
            rep.score < OVERVIEW_DROPPED_META_MIN
            or rep.score < top_score - OVERVIEW_RELATIVE_WINDOW
        ):
            continue
        if cl in folded_set:
            continue  # 접힌 사건은 대표의 메타에 이미 실렸다(중복 노출 방지)
        if getattr(rep, "life_fit", 0.0) < top_fit - OVERVIEW_LIFE_FIT_WINDOW:
            reason = "현재 생활 맥락 가중(개인화 적합도)에서 후순위"
        else:
            reason = "조망 슬롯 제한"
        label = _EVENT_KO_V2.get(rep.event_key, str(rep.event_key))
        dropped.append(
            f"{label} @ {rep.period} — 신호가 강하게 잡혀 있으나 {reason}로 "
            "이번 조망 선정에서 제외됨"
        )
    return out, notes, dropped


def reduce_with_context(
    candidates: list[EventCandidate],
    graph_scope: list[EventKey],
    period_start: str | None,
    period_end: str | None,
    top_n: int = TOP_N_CANDIDATES,
    score_floor: int = SCORE_FLOOR,
    out_of_range_n: int = 2,
    month_bounds: dict[str, tuple[str, str]] | None = None,
    side: AskedSide = SIDE_NONE,
    side_of: SideOf | None = None,
) -> tuple[list[EventCandidate], list[EventCandidate]]:
    """(질문 기간 내 선별, 기간 외 참고 상위) — 참고는 배경 맥락 전용.

    `side` 는 기간 내 선별에만 쓴다(`reduce_candidates` 참조) — 기간 외 참고는 종전 그대로다.
    """
    selected = reduce_candidates(
        candidates,
        graph_scope,
        top_n,
        score_floor,
        period_start,
        period_end,
        month_bounds,
        side,
        side_of,
    )
    out_scoped = [
        c
        for c in candidates
        if (not graph_scope or c.event_key in graph_scope)
        and c.score >= score_floor
        and not in_question_range(c.period, period_start, period_end, month_bounds)
    ]
    out_top = sorted(
        out_scoped,
        key=lambda c: (
            -getattr(c, "life_fit", 0.0),
            -c.score,
            -getattr(c, "personal_match", 0.0),
            c.period,
        ),
    )[:out_of_range_n]
    return selected, out_top


#: 묻는 쪽 가르기를 적용하는 질문 유형 — 기간의 사건 후보로 답하는 유형. 택일(날이 골자)·명식
#: 분석·궁합·용어·감정 지원·회고 설명은 대상이 아니다(감정 지원의 "너무 힘들어"는 묻는 쪽이 아니다).
#: 개운형(REMEDY)은 "돈 조심해야 하는 달은?"처럼 조심할 시기를 묻는 꼴이 이 유형으로 분류된다.
_ASKED_SIDE_QUERY_TYPES = (
    QueryType.FORTUNE_OVERVIEW,
    QueryType.DOMAIN_ANALYSIS,
    QueryType.TIMING_SEARCH,
    QueryType.DECISION_SUPPORT,
    QueryType.REMEDY,
)
#: 표지가 없을 때 '좋고 나쁨 전체'로 두는 유형 — "재물운 어때?"·"올해 운세 어때?".
_ASKED_SIDE_OVERALL_TYPES = (QueryType.FORTUNE_OVERVIEW, QueryType.DOMAIN_ANALYSIS)


def _window_is_forward(period_start: str | None, current_label: str | None) -> bool:
    """질문 창이 지금 또는 앞으로의 기간인가 — 지난 기간·평생 창은 묻는 쪽 가르기 대상이 아니다.

    추천 시기·기간 구성은 앞으로의 선택을 돕는 줄이라 이미 지난 달·해를 세지 않는다. 창 시작이
    없으면(기간 미정) 대상이 아니고, 기준 라벨이 없으면(테스트 등) 앞으로의 기간으로 본다.
    """
    if not period_start:
        return False
    if not current_label:
        return True
    n = min(len(period_start), len(current_label), 7)
    return period_start[:n] >= current_label[:n]


def resolve_asked_side(
    question: str,
    intent: IntentJson,
    *,
    period_start: str | None,
    current_label: str | None,
    date_selection: bool = False,
    structure_turn: bool = False,
) -> AskedSide:
    """이번 턴의 묻는 쪽 — 플래그·질문 유형·기간 조건을 통과할 때만 'none'이 아닌 값.

    Args:
        question: 사용자 질문 원문.
        intent: 파서 확정 intent.
        period_start: 후보 축소에 쓰는 유효 창의 시작 라벨.
        current_label: 오늘이 속한 절기 월운 라벨(YYYY-MM) 또는 오늘 날짜의 'YYYY-MM'.
        date_selection: 택일 표가 실리는 턴인가(날이 골자라 대상이 아니다).
        structure_turn: 타고난 구조가 그러한지를 묻는 턴인가(지평 natal_trait). 답의 축이 원국
            구조라 달을 유리·불리로 가르는 대상이 아니다 — "~오르는 사주야?"의 '오르는'이 유리한
            달을 묻는 표지로 읽혀 "그 순서대로 달을 들 것" 지시가 지평 지시와 부딪혔다.
    """
    if not period_v2_config.ASKED_SIDE_ENABLED or date_selection or structure_turn:
        return SIDE_NONE
    if intent.query_type not in _ASKED_SIDE_QUERY_TYPES:
        return SIDE_NONE
    if intent.dialogue_act == "explain_request":
        return SIDE_NONE
    if not _window_is_forward(period_start, current_label):
        return SIDE_NONE
    return read_asked_side(
        question,
        timing_query=intent.query_type is QueryType.TIMING_SEARCH,
        overall_default=intent.query_type in _ASKED_SIDE_OVERALL_TYPES,
    )


#: 같은 기간 다른 영역 강신호 하한 — tone_for_score '가능성이 높습니다'(70). 나열 폭주 방지 캡.
PERIOD_OTHER_SIGNAL_MIN = 70
PERIOD_OTHER_SIGNAL_CAP = 4


def _key_value(key: object) -> str:
    """EventKey/EventKeyV2/문자열 → 값 문자열."""
    return str(getattr(key, "value", key))


#: 사건 키(값 문자열) → 이벤트 도메인(event_taxonomy_v2) — '다른 영역' 판정의 기준.
_EVENT_DOMAIN_BY_KEY: dict[str, str] = {str(k): v for k, v in EVENT_DOMAIN.items()}


def _granularity_ok(period: str, period_start: str | None) -> bool:
    """후보 기간이 질문 단위보다 거칠지 않은가(2026-10-27 재검토).

    겹침 판정(`in_question_range`)만 쓰면 '오늘'·'이번 주' 질문에 연 단위 후보가 '같은 기간'으로
    잡혔다. 질문이 일·주 단위(시작 라벨이 월보다 정밀)면 보조 블록을 싣지 않고, 월 질문에는 월
    후보만, 연 질문에는 연·월 후보를 허용한다.
    """
    n = len(period_start or "")
    if n > 7:
        return False
    return len(period) >= n


def domain_family_keys(graph_scope: Iterable[object]) -> set[str]:
    """질문 사건 키들의 같은 영역 계열 키 전체(`_DOMAIN_EVENT_KEYS` 기준, 값 문자열).

    계열에 속하지 않는 키(공개 노출·사회 갈등 등)는 자기 자신만 남는다.
    """
    asked = {_key_value(k) for k in graph_scope}
    family: set[str] = set(asked)
    for keys in _DOMAIN_EVENT_KEYS.values():
        if asked & keys:
            family |= keys
    return family


def real_estate_unrelated_keys() -> frozenset[str]:
    """부동산 거래 질문에서 '같은 영역'으로 치지 않는 직업 사건 키.

    계약·문서(contract_document)가 분류상 직업 영역이라, 부동산 매매 질문에 이직·승진·창업 후보가
    '같은 영역 다른 사건'으로 실렸다(2026-12-19 dry-run: "내년에 집 팔 수 있을까요?" → 이직·직업
    변화). 부동산 거래에서 계약·문서는 직업 사건이 아니므로 직업 계열에서 계약·문서만 남기고 뺀다.
    """
    return frozenset(_DOMAIN_EVENT_KEYS["career"] - {"contract_document"})


#: 같은 영역 관계 후보 해석 틀 — 교제 상태별(2026-10-27 데굴님 '권장대로 진행'). 새 인연 자체
#: 점수는 일지 궁위 가산이 없어 관계 진전 신호보다 낮게 잡히는 사각이 있어(부록 A-3 #2, 미측정),
#: 새 인연 점수 하나로 첫 판정을 내리지 않게 관계 진전 신호를 교제 상태에 맞춰 읽게 한다.
_REL_FAMILY_FRAME: dict[str, str] = {
    "dating": "교제 중으로 입력됨 — 이 영역의 강한 신호는 지금 관계의 진전·공식화로 풀 것.",
    "single": (
        "교제 상대 없음으로 입력됨 — 새 만남 자체 신호가 약하다는 점과 함께, 이 시기에 닿는 "
        "만남이 진지한 관계로 이어질 수 있다는 가능성으로 풀 것."
    ),
    "married": (
        "기혼(별거 포함)으로 입력됨 — 이 영역의 강한 신호는 새 인연이 아니라 지금 부부 관계의 "
        "흐름으로 풀 것."
    ),
    # 이혼(profile_engine.derive_relationship_status → 'divorced')은 기존 엔진
    # (event_engine_v2·addendum_gate_modifier)과 같게 '상대 없음' 군으로 본다 — '미입력'으로
    # 떨어지면 입력한 사용자에게 "교제 상태가 입력되지 않았다"는 거짓 전제가 붙는다
    # (2026-10-28 감수). 별거는 2026-11-08 부터 기혼 계열('married')로 통일.
    "divorced": (
        "이혼으로 입력됨(상대 없음과 같게 본다) — 새 만남 자체 신호가 약하다는 점과 함께, 이 "
        "시기에 닿는 만남이 진지한 관계로 이어질 수 있다는 가능성으로 풀 것."
    ),
}
#: 단식 참고 줄 머리(docs/17 §26-3) — 채팅·테마 공용.
SIMPLE_READING_HEADER = "[단식 참고 — 일간×운 십성군만 본 체감 흐름, 점수·판정 아님]"
#: 단식 참고 줄 사용 규칙(docs/17 §26-3) — 채팅·테마 공용 문장.
SIMPLE_READING_USAGE_RULE = (
    "단식 참고 사용 규칙: 첫 판정 문단 **바로 뒤**에 위 [단식 참고] 문장들을 하나의 문단으로 "
    "넣는다 — 문장 수·순서·내용·사건 어휘·숫자는 그대로 두고 **종결어미만 설정된 말투"
    "(페르소나)로** 바꾼다(요약·어휘 치환·문장 삭제 금지 — 내용이 달라지면 생성 후 엔진 원문으로 "
    "교체된다). "
    "개인 판정(용기신 방향·사건 후보)과 흐름이 다르면 그 **다음 문단**을 "
    "'다만 이 명식에서는 ~'으로 시작해 따로 적고, 단식 문단 안에는 개인 판정을 섞지 않는다. "
    "단식 문단에서 길흉을 끌어내지 "
    "말 것. 단식 문단의 내용(십성 장면·올해 흐름)을 다른 문단에서 다시 풀어 쓰지 않는다(되풀이 "
    "금지). 질문이 달·날이면 답 전체가 그 달·그 날에 집중한다 — 올해(세운) 흐름을 따로 서술하지 "
    "말고, 세운은 그 달 사건의 배경 한 구절로만 쓴다(올해 내용인지 이달 내용인지 섞이지 않게)."
)
#: 단식 다음 문단('다만 이 명식에서는') 방향 기준(docs/17 §26-5, 2026-11-08 데굴님) — 사건 종류는
#: 단식(십성)이, 그 사건이 이후 어느 방향으로 가는지는 용기신이 정한다. 용신 운의 사건은 더 좋은
#: 쪽으로 가라고 운이 등을 떠미는 발판(10월 해고 → 원하던 직무·더 나은 조건의 기반), 기신 운의
#: 사건은
#: 소모·부담으로 남거나 편한 쪽에 눌러앉게 미는 쪽. 사건 자체의 유쾌함이 아니라 '이후 방향'이 길흉.
SIMPLE_READING_DIRECTION_RULE = (
    "단식 다음 문단 기준('다만 이 명식에서는 ~'): 이 기간 운 천간·지지의 역할([세운:]/[월운:]/"
    "[일진:] 줄의 용신·희신·기신·구신·한신 표기)로 **방향**만 정한다. 용신·희신이면 단식 문단의 "
    "사건(해고·이별·이사·정지처럼 불편한 일 포함)을 '더 좋은 쪽으로 가라고 운이 등을 떠미는 "
    "발판·계기'로 읽고 이후 방향이 유리하다고 쓴다(사건 자체를 좋은 일로 미화하거나 결과를 "
    "확정하지 말 것). 기신·구신이면 같은 사건이 소모·부담으로 남거나 편한 쪽에 머물게 미는 쪽으로 "
    "읽는다. 한신은 생하는 대상 기준. 천간·지지 역할이 다르면 둘을 나눠 쓴다. 사건 종류는 바꾸지 "
    "않는다. 운 줄에 '용신 태과(간여지동·○○)'이 있으면 발판이 아니라 **과함** — 같은 용신 오행이 "
    "천간·지지에 몰려 뒷받침 없이 세기만 커진 때라, 운 요약의 십성군 얼굴(비겁=군겁쟁재·고집·놀기, "
    "인성=받기만 하고 멈춤·게으름, 식상=벌이기만 하고 결실 적음, 재성=감당 안 되는 욕심, "
    "관성=압박 과중)대로 쓴다(강한 용신운으로 미화 금지)."
)
#: 단식 조건 줄 머리·사용 규칙(docs/17 §31-4, 2026-11-11 데굴님 "채팅·테마는 조건 보유 여부를 풀이
#: 엔진에서 확인해 해당 항목만 전달") — 연 지평 전용. 신강약·과다 오행은 엔진 판정값이고 문장은 사전
#: (`simple_layer.year_cond`) 원문이다.
SIMPLE_CONDITION_HEADER = "[단식 조건 — 이 명식에 해당하는 항목만(엔진 확인), 점수·판정 아님]"
SIMPLE_CONDITION_RULE = (
    "단식 조건 사용 규칙: 위 항목은 단식 문단에 넣지 말고 '다만 이 명식에서는 ~' 문단에서 "
    "항목마다 한 문장으로 쓴다. 용신·희신·기신·구신 방향은 운 줄의 역할 표기가 정하고, 이 항목은 "
    "그 해 흐름이 이 명식에서 얼마나 세게 느껴지는지를 설명하는 데만 쓴다. 여기 없는 조건(신강약·"
    "오행 과다)을 새로 판정해 덧붙이지 말 것. 건강 부위가 적힌 항목은 부위를 줄이거나 바꾸지 말고 "
    "적힌 대로 한 문장 더 써서 싣는다(docs/17 §45-3)."
)
#: 세운×월운 단식 블록 머리·사용 규칙(docs/17 §39-1, 2026-11-27 데굴님 "월별 풀이를 하는 경우 세운과
#: 월운을 함께 보는 단식도 필요") — 리포트 월별 지면(한해 상·하반기, 테마 연도별 상세·주목할 달)
#: 전용. 연 단식처럼 문단째 옮기는 방식이 아니다 — 열두 달을 1~2문장씩 쓰는 지면이라 달 서술의
#: 재료로만 쓴다. 줄 내용은 `simple_reading.year_month_simple_lines`(사전 원문)이다.
SIMPLE_YEAR_MONTH_HEADER = (
    "[단식 참고 — 세운×월운: 그 해 흐름 위에서 각 달이 하는 일 · 일간×운 십성만 본 체감 흐름, "
    "점수·판정 아님]"
)
SIMPLE_YEAR_MONTH_RULE = (
    "세운×월운 단식 사용 규칙: 각 달을 서술할 때 그 달 줄의 내용(그 해 흐름과의 연결·그 달 장면)을 "
    "재료로 한 구절씩 녹여 쓴다 — 문단째 옮기지 말고, 같은 연결 문장에 묶인 달들은 그 연결을 "
    "한 번만 말한 뒤 달마다 장면으로 구분한다(달마다 같은 문장 되풀이 금지). 좋은 달·주의할 달의 "
    "판정은 운 품질 등급〈…〉과 사건 후보가 정하고, 단식은 그 달에 '어떤 종류의 일'이 닥치는지만 "
    "말한다. 등급과 단식의 방향이 달라 보이면 등급을 따르되 일의 종류는 단식 그대로 둔다 — "
    "용신·희신 쪽 달이면 그 일이 더 나은 쪽으로 가는 발판, 기신·구신 쪽 달이면 소모·부담. "
    "표지([그 해 흐름이 가장 강한 구간]·[천간·지지가 같은 성격])가 붙은 달은 그 해 흐름이 더 세게 "
    "드러나는 달로 짚는다. 이 표에 없는 달의 단식을 지어내지 말고, 장면 문장의 불편한 쪽을 순하게 "
    "바꿔 쓰지 말 것."
)
#: 여러 해 흐름 한 문장(docs/17 §39-1) — 테마 리포트 종합 섹션에 한 번만 싣는다(연도별 상세 페이지는
#: 해마다 되풀이되지 않게 이 문장을 싣지 않는다).
SIMPLE_SPAN_HEADER = "[단식 참고 — 여러 해 흐름, 점수·판정 아님]"
SIMPLE_SPAN_RULE = (
    "여러 해 흐름 사용 규칙: 이 섹션의 기간 전체를 여는 문단에서 위 문장을 한 번 그대로 싣는다"
    "(종결어미만 말투에 맞춤). 길흉을 끌어내지 말고, 해마다의 단식은 연도별 상세 페이지가 맡으니 "
    "여기서 해마다 되풀이하지 말 것."
)
_REL_FAMILY_FRAME_UNKNOWN = (
    "교제 상태 미입력 — 두 경우를 한 문장씩 나눠 쓸 것: 만나는 사람이 있다면 관계 진전·공식화, "
    "없다면 이 시기 만남이 진지한 관계로 이어질 가능성. 어느 쪽인지 단정하지 말 것."
)


#: 첫 판정 예시 문장 — 교제 상태별(관계 영역, 질문 사건 약함 + 같은 영역 강함일 때만).
_REL_VERDICT_EXAMPLE: dict[str, str] = {
    "dating": "새로운 만남보다는 지금 관계가 진지하게 진전되는 신호가 매우 강한 달이에요.",
    "single": "새로운 만남 자체의 신호는 약한 편이지만, 이 무렵 닿는 만남이 진지한 관계로 이어질 "
    "신호는 매우 강해요.",
    "married": "새로운 인연보다는 지금 부부 관계에 변화와 진전의 흐름이 강한 달이에요.",
    # 이혼 — 상대 없음과 같은 예시(위 _REL_FAMILY_FRAME 과 같은 근거). 별거는 married.
    "divorced": "새로운 만남 자체의 신호는 약한 편이지만, 이 무렵 닿는 만남이 진지한 관계로 이어질 "
    "신호는 매우 강해요.",
}
_REL_VERDICT_EXAMPLE_UNKNOWN = (
    "새로운 만남 자체의 신호는 약하지만, 관계가 진지하게 진전되는 신호는 매우 강한 달이에요. "
    "만나는 분이 있다면 관계가 한 단계 깊어지고, 아직 없다면 이 무렵 닿는 만남이 진지한 관계로 "
    "이어질 수 있어요."
)


def family_verdict_directive(payload: LlmInput) -> str:
    """첫 판정 재료(엔진 확정) — 질문 사건이 약하고 같은 영역 사건이 강할 때만(2026-10-27).

    같은 영역 블록 머리말 지시만으로는 LLM 이 같은 영역 강신호를 질문 사건의 강신호로 바꿔
    첫 문장을 썼다(실답 2건). 프롬프트 말미에 두 강도를 엔진 값으로 나란히 주고, 관계 질문은
    교제 상태별 예시 문장을 붙인다. 질문 사건도 강하면(70+) 충돌이 없어 빈 문자열.

    Returns:
        지시문 한 줄, 해당 없으면 빈 문자열.
    """
    if not payload.family_candidates:
        return ""
    asked = payload.resolved_intent.event_key
    if asked is None:
        return ""
    asked_v = _key_value(asked)
    asked_scores = [
        c.score for c in payload.event_candidates if _key_value(c.event_key) == asked_v
    ]
    if asked_scores and max(asked_scores) >= ASKED_EVENT_STRONG_MIN:
        return ""
    asked_ko = event_ko(asked)
    asked_tone = tone_for_score(max(asked_scores)) if asked_scores else "뚜렷한 신호는 없습니다"
    fam = " · ".join(
        f"{c.event_ko}({c.period}) {tone_for_score(c.score)}"
        for c in payload.family_candidates[:2]
    )
    line = (
        f"[첫 판정 재료 — 엔진 확정] 질문하신 '{asked_ko}' 자체: {asked_tone} / 같은 영역의 다른 "
        f"사건: {fam}. 첫 문장에 이 두 사실을 함께 담을 것 — '{asked_ko}' 가능성이 높다고 "
        "쓰지 말고, 같은 영역 신호를 지우지도 말 것. 표현은 바꿔도 되지만 두 사실은 모두 남길 것."
    )
    if asked_v in _DOMAIN_EVENT_KEYS["relationship"] and any(
        _key_value(c.event_key) in LOVE_NOTE_EVENT_KEYS for c in payload.family_candidates
    ):
        example = _REL_VERDICT_EXAMPLE.get(
            payload.relationship_status, _REL_VERDICT_EXAMPLE_UNKNOWN
        )
        if payload.relationship_status not in _REL_VERDICT_EXAMPLE:
            # 교제 상태 미입력 — 한쪽만 쓰면 사용자를 혼자(또는 교제 중)로 단정하는 셈이다
            # (실답 확인).
            line += (
                " 교제 상태가 입력되지 않았으므로 첫 문단에 '만나는 분이 있다면 ~ / 아직 없다면 ~' "
                "두 경우를 반드시 둘 다 쓸 것 — 한 경우만 쓰지 말 것."
            )
        line += f" 예) '{example}'"
    return line


def period_other_directive(payload: LlmInput) -> str:
    """다른 영역 강신호 언급 지시(2026-10-27, 채팅 말미) — 블록만으로는 실답에서 빠졌다.

    질문 영역 밖 '가능성이 높습니다' 이상 신호를 답변에서 한 문장으로 반드시 짚게 한다(주 서사 승격
    금지). 데굴님: 확실한 다른 영역 신호를 무시하면 풀이 문제 — 엔진 값을 말미에 고정한다.

    Returns:
        지시문 한 줄(신호 없으면 빈 문자열).
    """
    if not payload.period_other_signals:
        return ""
    sig = " / ".join(payload.period_other_signals[:2])
    return (
        f"[같은 기간 다른 영역 신호 — 엔진 확정] {sig}. 답변 본문(마지막 질문 앞)에 이 신호를 "
        "한 문장으로 반드시 짚을 것 — 예) '같은 시기에는 ○○ 신호도 매우 강하게 들어와 있어요.' "
        "질문 영역의 "
        "서사를 이 신호로 바꾸거나 길게 풀지는 말 것."
    )


def _relationship_family_frame(status: str) -> str:
    """같은 영역 관계 후보의 해석 틀 한 줄 — 교제 상태(single/dating/married, 미입력 '')별."""
    return f"(관계 영역 해석 틀) {_REL_FAMILY_FRAME.get(status, _REL_FAMILY_FRAME_UNKNOWN)}"


def family_extra_candidates(
    candidates: list[EventCandidate],
    graph_scope: list,
    period_start: str | None,
    period_end: str | None,
    month_bounds: dict[str, tuple[str, str]] | None = None,
    cap: int = PERIOD_OTHER_SIGNAL_CAP,
    *,
    real_estate_deal: bool = False,
) -> list[EventCandidate]:
    """같은 영역 다른 사건 후보(2026-10-27 데굴님 "일정 점수가 넘는 모든 사건을 표시").

    질문 키 하나만 보면 그 키 점수가 하한 미만일 때, 같은 달 같은 영역의 90점대 사건(결혼 신호 등)이
    버려진 채 '뚜렷한 신호 없음'이 붙었다(월별 표와 모순). 질문 키 선별(`event_candidates`)은 그대로
    두고, 같은 영역 계열의 다른 사건 중 '가능성이 높습니다'(70) 이상을 별도 목록으로 고른다 —
    진입 시기 두 칸·상담 결론 판정이 질문 사건 후보만 읽는 계약을 지키기 위해 섞지 않는다.

    Args:
        real_estate_deal: 부동산 거래 질문이면 True — 직업 사건 키(이직·승진·창업 등)를 같은 영역
            후보에서 뺀다(`real_estate_unrelated_keys`).

    Returns:
        점수순 상위 `cap`건(사건 키·기간 조합 중복 없음). 계열 확장이 없으면 빈 목록.
    """
    if not graph_scope:
        return []
    asked = {_key_value(k) for k in graph_scope}
    extra_keys = domain_family_keys(graph_scope) - asked
    if real_estate_deal:
        extra_keys -= real_estate_unrelated_keys()
    if not extra_keys:
        return []
    best: dict[tuple[str, str], EventCandidate] = {}
    for c in candidates:
        key = _key_value(c.event_key)
        if key not in extra_keys or c.score < PERIOD_OTHER_SIGNAL_MIN:
            continue
        if not _granularity_ok(str(c.period), period_start):
            continue
        if not in_question_range(c.period, period_start, period_end, month_bounds):
            continue
        slot = (key, str(c.period))  # 같은 사건·같은 기간은 최고 1건(중복 블록 방지)
        cur = best.get(slot)
        if cur is None or (c.score, getattr(c, "raw_total", 0.0)) > (
            cur.score, getattr(cur, "raw_total", 0.0)
        ):
            best[slot] = c
    picked = sorted(best.values(), key=lambda c: (
        -c.score, -getattr(c, "raw_total", 0.0), c.period, _key_value(c.event_key),
    ))
    return picked[:cap]


def period_other_signal_lines(
    candidates: list[EventCandidate],
    graph_scope: list,
    period_start: str | None,
    period_end: str | None,
    ganji: dict[str, str],
    month_bounds: dict[str, tuple[str, str]] | None = None,
    *,
    real_estate_deal: bool = False,
) -> list[str]:
    """같은 기간 다른 영역 강신호 줄(2026-10-27) — 질문 영역 밖 '가능성이 높습니다' 이상.

    사건 키별 최고 1건만 남긴다.

    Args:
        real_estate_deal: 부동산 거래 질문이면 True — 직업 사건을 '같은 영역'이 아니라 '다른 영역'
            으로 다룬다(계약·문서가 분류상 직업 영역이라 생기던 혼선, 2026-12-19).

    Returns:
        '취업·합격 @ 2027-02(壬寅) — 신호가 매우 강합니다' 형태,
        점수순 상위 `PERIOD_OTHER_SIGNAL_CAP`.
    """
    family = domain_family_keys(graph_scope)
    # 같은 이벤트 도메인(예: 직업 질문의 법적 갈등·결과물)은 '다른 영역'이 아니다
    # (2026-10-27 재검토).
    asked_domains = {
        d for k in graph_scope if (d := _EVENT_DOMAIN_BY_KEY.get(_key_value(k)))
    }
    if real_estate_deal:
        family -= real_estate_unrelated_keys()
        asked_domains = {
            d for k in graph_scope
            if _key_value(k) != "contract_document"
            and (d := _EVENT_DOMAIN_BY_KEY.get(_key_value(k)))
        }
    best: dict[str, EventCandidate] = {}
    for c in candidates:
        key = _key_value(c.event_key)
        if key in family or c.score < PERIOD_OTHER_SIGNAL_MIN:
            continue
        if _EVENT_DOMAIN_BY_KEY.get(key) in asked_domains:
            continue
        if not _granularity_ok(str(c.period), period_start):
            continue
        if not in_question_range(c.period, period_start, period_end, month_bounds):
            continue
        cur = best.get(key)
        # 점수가 같으면 더 구체적인 기간(월 > 연)을 남긴다.
        if cur is None or (c.score, len(c.period)) > (cur.score, len(cur.period)):
            best[key] = c
    picked = sorted(best.values(), key=lambda c: (-c.score, c.period, _key_value(c.event_key)))
    lines: list[str] = []
    for c in picked[:PERIOD_OTHER_SIGNAL_CAP]:
        gj = ganji.get(c.period, "")
        where = f"{c.period}({gj})" if gj else c.period
        lines.append(f"{event_ko(c.event_key)} @ {where} — {tone_for_score(c.score)}")
    return lines


def _daewoon_lookup(result: ManseV2Result) -> dict[int, str]:
    """연도 → 대운 간지(대운 맥락 필수 동반용)."""
    lookup: dict[int, str] = {}
    if result.luck_cycles is None:
        return lookup
    for d in result.luck_cycles.daewoon_table:
        for y in range(d.approx_start_date.year, d.approx_end_date.year):
            lookup[y] = d.ganji
    return lookup


def _ganji_lookup(result: ManseV2Result) -> dict[str, str]:
    """기간 라벨 → 간지(세운/월운/일운)."""
    out: dict[str, str] = {}
    if result.luck_cycles is None:
        return out
    lc = result.luck_cycles
    for p in [*lc.yearly_luck, *lc.monthly_luck, *lc.daily_luck]:
        out[p.label] = p.ganji
    return out


def _exact_jiao_dates(result: ManseV2Result) -> list[date_cls]:
    """만세력 엔진이 산출한 정확한 교운일 목록(trace.exact_jiao_un_dates)."""
    if result.luck_cycles is None:
        return []
    out: list[date_cls] = []
    for x in result.luck_cycles.trace.get("exact_jiao_un_dates", []):
        try:
            out.append(date_cls.fromisoformat(x) if isinstance(x, str) else x)
        except (ValueError, TypeError):
            continue
    return out


def _nearest_jiao(approx: date_cls, exact: list[date_cls], max_gap_days: int = 400) -> str:
    """approx_start_date에 가장 가까운 정확 교운일(없거나 너무 멀면 approx)."""
    if not exact:
        return approx.isoformat()
    nearest = min(exact, key=lambda d: abs((d - approx).days))
    if abs((nearest - approx).days) > max_gap_days:
        return approx.isoformat()
    return nearest.isoformat()


def build_calendar_context(
    result: ManseV2Result,
    selected: list[EventCandidate],
    intent: IntentJson,
) -> LlmCalendarContext:
    """간지 계층 압축(docs/03 B5 규칙 1).

    대운: 장기 질문(fortune_overview/대운 단위)이면 전체, 아니면 선택 후보가 속한
    대운만. 세운: 선택 후보 연도만. 월운: 선택 세운 안에서만. 일운: 택일에서만.
    """
    if result.luck_cycles is None:
        return LlmCalendarContext()
    lc = result.luck_cycles
    dw_by_year = _daewoon_lookup(result)
    ganji = _ganji_lookup(result)

    selected_years_set: set[str] = set()
    months: list[SelectedMonth] = []
    seen_months: set[str] = set()
    days: list[SelectedDay] = []
    for c in selected:
        year_label = c.period[:4]
        selected_years_set.add(year_label)
        if len(c.period) == 7 and c.period not in seen_months:  # 월운 — 중복 제거
            seen_months.add(c.period)
            months.append(
                SelectedMonth(
                    period=c.period,
                    ganji=ganji.get(c.period, ""),
                    year=year_label,
                )
            )
        elif len(c.period) == 10:  # 일운 — 택일 질의에서만
            if intent.query_type is QueryType.DATE_RECOMMENDATION:
                days.append(SelectedDay(date=c.period, ganji=ganji.get(c.period, "")))

    years = [
        SelectedYear(
            year=int(y),
            ganji=ganji.get(y, ""),
            daewoon=dw_by_year.get(int(y), ""),
            reason_selected=_selection_reason(y, selected),
        )
        for y in sorted(selected_years_set)
        if y.isdigit()
    ]

    # 대운 전체는 장기 질문에서만 — 시점이 연 단위 이하로 좁혀졌으면 선택 대운만.
    has_bounded_period = intent.time_range is not None and intent.time_range.start is not None
    long_term = intent.time_scope.value in ("long_term", "life_stage", "daewoon_unit") or (
        intent.query_type is QueryType.FORTUNE_OVERVIEW and not has_bounded_period
    )
    wanted_dw = {dw_by_year.get(int(y), "") for y in selected_years_set if y.isdigit()}
    # 정확한 교운일은 만세력 엔진 trace에 있다(approx_start_date는 대략값) — 가장 가까운
    # 정확 교운일을 매칭해 프롬프트에 제공한다(사용자 지적 2026-06-12).
    exact_jiao = _exact_jiao_dates(result)
    # 현재 대운 상태 — 엔진 판정(current_daewoon_index)을 그대로 표기. LLM이 나이
    # 계산으로 현재 대운을 임의 추정·오판하던 결함 차단(2026-08-13 데굴님 실사용 발견).
    _cur_dw = lc.current_daewoon_index
    daewoon = [
        DaewoonEntry(
            period=f"{d.approx_start_date.year}–{d.approx_end_date.year}",
            ganji=d.ganji,
            age_range=f"{d.start_age}–{d.start_age + 9}세",
            jiao_date=_nearest_jiao(d.approx_start_date, exact_jiao),
            status=(
                ""
                if _cur_dw is None
                else ("현재" if d.index == _cur_dw else ("지남" if d.index < _cur_dw else "예정"))
            ),
        )
        for d in lc.daewoon_table
        if long_term or d.ganji in wanted_dw
    ]
    return LlmCalendarContext(
        daewoon=daewoon,
        selected_years=years,
        selected_months=months,
        selected_days=days,
    )


def _selection_reason(year_label: str, selected: list[EventCandidate]) -> str:
    """세운 선별 사유 — 그 해 최고 후보(한글 라벨 + 강도 표현).

    2026-07-14 데굴님 실사용 발견: 종전 f"{event_key} {score}점"이 영문 내부 키와
    원점수를 LLM에 그대로 노출 — 답변에 '98점'이 인용되는 원칙 위반(점수 비노출·
    내부 키 비노출)의 소스였다. 강도는 tone 표현으로만 전달한다.
    """
    in_year = [c for c in selected if c.period[:4] == year_label]
    if not in_year:
        return ""
    top = max(in_year, key=lambda c: c.score)
    return f"{event_ko(top.event_key)} — {tone_for_score(top.score)}"


#: 격국 병 줄의 서술 규칙(고정 문구) — 병 줄에 없는 충·형·해를 파격으로 지어내지 않게 한다.
_GEOKGUK_FACTOR_RULE = (
    "[격국 병 서술 규칙] 여기서 '병'은 격을 흔드는 요인이라는 명리 용어다(몸의 질병이 아니다). "
    "격을 흔드는 요인은 위 줄에 실린 것만 쓴다 — 원국 관계 줄의 충·형·해가 병 줄에 없으면 "
    "격을 깨는 요인(파격)으로 서술하지 않는다. '구제 있음'은 병을 덜어 주는 글자가 함께 있다는 "
    "뜻이고, 약한 요인·참고 줄은 병으로 세지 않는다. "
    "이 줄들은 격국·파격·성패를 풀이하는 자리에서만 쓴다."
)


def _geokguk_factor_lines(g: GeokgukResult) -> list[str]:
    """격국 평가의 병·약한 요인·참고 항목을 프롬프트 줄로 옮긴다(엔진 판정 그대로).

    만세력 화면(`Panels.tsx` 격국 카드)의 세 줄과 같은 분류다 — `active` 항목 = 병,
    `tier == 'minor'` = 약한 요인, 그 밖의 비활성 항목 = 참고. 평가가 없으면 빈 목록.
    특수격으로 치환된 명식은 밀려난 정격 후보를 잰 값이므로 '정격 ○○격 기준'을 밝힌다.
    """
    ev = g.evaluation
    if ev is None:
        return []
    sp = g.special_pattern or {}
    jeong = str(sp.get("jeonggyeok") or "")
    basis = f"정격 {jeong} 기준 · " if sp.get("override") and jeong else ""

    def detail(item: dict) -> str:
        extra = str(item.get("rescue_evidence") or "")
        return f"{item.get('evidence', '')}" + (f" — {extra}" if extra else "")

    def disease(item: dict) -> str:
        extra = str(item.get("rescue_evidence") or "")
        if item.get("rescued"):
            return f"{item.get('evidence', '')}(구제 있음" + (f": {extra})" if extra else ")")
        return f"{item.get('evidence', '')}(구제 없음)"

    failures = [f for f in ev.failures if f.get("evidence")]
    active = [f for f in failures if f.get("active")]
    minor = [f for f in failures if not f.get("active") and f.get("tier") == "minor"]
    notes = [f for f in failures if not f.get("active") and f.get("tier") != "minor"]
    lines = [
        f"격국의 병({basis}격을 흔드는 요인 — 엔진 판정): "
        + (" · ".join(disease(f) for f in active) if active else "병으로 센 항목 없음")
    ]
    if minor:
        lines.append("격국의 약한 요인(병으로 세지 않음): " + " · ".join(detail(f) for f in minor))
    if notes:
        lines.append(
            "격국 참고(병·파격으로 세지 않음): " + " · ".join(detail(f) for f in notes)
        )
    lines.append(_GEOKGUK_FACTOR_RULE)
    return lines


def build_birth_summary(result: ManseV2Result) -> BirthChartSummary:
    """원국 요약(확정값만 — LLM 재판정 금지). 대화·보고서 공용."""
    assert result.pillars is not None
    p = result.pillars
    pillars = {"year": p.year.ganji, "month": p.month.ganji, "day": p.day.ganji}
    if p.hour is not None:
        pillars["hour"] = p.hour.ganji
    strength = ""
    if result.force_analysis is not None:
        strength = result.force_analysis.strength.band
    fav = favorability_map(result)
    geokguk = ""
    g = result.geokguk
    if g is not None and g.main_structure:
        parts = [g.main_structure, g.formation_level]
        if g.evaluation is not None:
            # 특수격으로 치환된 명식의 성패 평가는 밀려난 정격 후보를 잰 값이다. 무엇을 잰 값인지
            # 밝혀 적는다(2026-12-24) — 그대로 붙이면 '염상격 · 특수격 · 명확한 패격'처럼 성립시킨
            # 격을 스스로 깨졌다고 말하는 줄이 된다. 성패 점수·등급은 그대로다.
            sp = g.special_pattern or {}
            jeong = str(sp.get("jeonggyeok") or "")
            label = g.evaluation.success_failure_label
            parts.append(
                f"정격 {jeong} 기준: {label}" if sp.get("override") and jeong and label else label
            )
        geokguk = " · ".join(part for part in parts if part)
    # 격국의 병·약한 요인·참고(2026-12-29) — 시주 미상이면 싣지 않는다
    # (시지에 따라 요충·구제가 달라진다).
    geokguk_factors = (
        _geokguk_factor_lines(g)
        if g is not None and g.main_structure and p.hour is not None else []
    )
    # 출생시간 미상(2026-10-06): 12시진 후보가 갈리는 항목은 확정값이 아니다 — 강약·격국은
    # '미확정'으로 바꾸고 용희신은 비워 LLM 이 길흉·처방에 쓰지 못하게 한다(미상≠없음).
    hu = result.hour_unknown
    hour_unknown = p.hour is None
    hour_items: list[str] = []
    hour_note = ""
    if hour_unknown and hu is not None:
        hour_items = list(hu.unconfirmed)
        hour_note = hu.notice
        if hu.hint_branch:
            # 성향 좁히기 추정 시진 — 시주 글자를 확정처럼 넣지 않고 '추정' 라벨만 둔다.
            hint = next((c for c in hu.candidates if c.hour_branch == hu.hint_branch), None)
            pillars["hour"] = (
                f"추정 {hint.ganji}(성향 기반·확정 아님)" if hint
                else f"추정 {hu.hint_branch}시(확정 아님)"
            )
        if len(hu.pillar_variants) > 1:
            # 경계 당일 — 변형별 핵심 사실(엔진 계산)을 그대로 싣는다. LLM 은 변형을 고르지 않고
            # '변형별 분기 풀이'를 한다(지시문 7항). 선택 변형이 있으면 그것이 현재 표시 명식이다.
            _dir_ko = {"forward": "순행", "backward": "역행"}
            hour_note += " 명식 변형(경계 당일 — 변형별 분기 풀이 대상): " + " / ".join(
                f"[{chr(ord('A') + i)}] {v.year_ganji}·{v.month_ganji}·{v.day_ganji}"
                f"({''.join(v.hour_branches)}시{' — 현재 표시' if v.is_base else ''}) "
                f"일간 {v.day_master} · 강약 {'/'.join(v.strength_bands) or '-'} · "
                f"격국 {'/'.join(v.geokguks) or '-'} · {'/'.join(v.useful_gods) or '-'} · "
                f"대운 {'/'.join(_dir_ko.get(d, d) for d in v.daewoon_directions) or '-'}"
                for i, v in enumerate(hu.pillar_variants)
            )
            if hu.variant_choice:
                hour_note += " (사용자가 고른 변형 기준으로 표시 중 — 확정 아님)"
        if hu.is_unconfirmed("strength_band"):
            strength = f"미확정(시주 미상 — 후보 {'/'.join(hu.strength_band.values)})"
        elif hu.hint_branch and hu.candidates:
            cand = hu.candidates[0]
            strength = (
                f"{cand.strength_band}(추정 시진 기준"
                + (f" — 3기둥만으론 {strength})" if cand.strength_band != strength else ")")
            )
        if hu.is_unconfirmed("geokguk"):
            geokguk = f"미확정(시주 미상 — 후보 {'/'.join(hu.geokguk.values)})"
        elif hu.hint_branch and hu.candidates and hu.candidates[0].geokguk:
            cg = hu.candidates[0].geokguk
            geokguk = f"{cg}(추정 시진 기준)" if geokguk.startswith(cg) else (
                f"{cg}(추정 시진 기준 — 3기둥만으론 {geokguk or '미정'})"
            )
        if hu.is_unconfirmed("useful_gods"):
            fav = {}
    elif hour_unknown:
        hour_note = "출생시간 미상 — 연·월·일주 3기둥 기준(후보 비교 미산출)."
    roles = lambda name: [el for el, role in fav.items() if role == name]  # noqa: E731
    # 표면 부재 오행의 지장간 잠복(2026-07-03 데굴님 확정) — '완전 부재'≠'숨은 존재'.
    # 출처 포맷 '亥중甲' = [지지][단계(정/중/여)][천간]. 십성은 일간 기준 엔진 계산.
    hidden_latents: list[str] = []
    flow_note = ""
    if result.force_analysis is not None:
        fe = result.force_analysis.five_elements
        _stage_ko = {"정": "정기", "중": "중기", "여": "여기"}
        dm_stem = Stem(p.day.stem)
        for el in ("木", "火", "土", "金", "水"):
            sources = fe.hidden_support.get(el) or []
            if fe.raw_visible.get(el, 0.0) > 0 or not sources:
                continue
            latent_parts: list[str] = []
            for src_token in dict.fromkeys(sources):  # dedupe(순서 유지)
                if len(src_token) != 3:
                    continue
                b_ch, stage_ch, s_ch = src_token[0], src_token[1], src_token[2]
                tg = str(ten_god(dm_stem, Stem(s_ch)))
                latent_parts.append(f"{b_ch} {_stage_ko.get(stage_ch, stage_ch)} {s_ch}({tg})")
            if latent_parts:
                hidden_latents.append(f"{el}: 표면에 없음 — {' · '.join(latent_parts)} 잠복")
    ya = result.yongsin_analysis
    if (
        ya is not None
        and ya.flow_circulation
        and ya.flow_circulation.get("smooth")
        and "신약" in strength
    ):
        links = ya.flow_circulation.get("sheng_links", 0)
        flow_note = f"유통 양호(상생 고리 {links}/5)"
    _gm = result.structure_analysis.gongmang if result.structure_analysis is not None else None
    _gm_facts = list(_gm.extended.facts_ko) if _gm is not None and _gm.extended is not None else []
    return BirthChartSummary(
        day_master=p.day_master,
        gender=str((result.input_summary or {}).get("gender") or "unknown"),
        pillars=pillars,
        void_branches=list(p.gongmang_branches),
        gongmang_facts=_gm_facts,
        strength=strength,
        useful_gods=UsefulGods(
            yongsin=roles("용신"),
            heesin=roles("희신"),
            gisin=roles("기신"),
            gusin=roles("구신"),
            hansin=roles("한신"),
        ),
        geokguk=geokguk,
        geokguk_factors=geokguk_factors,
        hidden_latents=hidden_latents,
        flow_note=flow_note,
        hour_unknown=hour_unknown,
        hour_unknown_items=hour_items,
        hour_unknown_note=hour_note,
    )


_MAX_SIGNALS_KO = 4  # 후보별 동반 신호 표기 상한
#: 개인 이력 반복 라벨 접두(llm_event_serializer 의 PERSONAL_GLYPH_REPEAT 수치 라벨) — 상한 예외.
PERSONAL_REPEAT_LABEL_PREFIX = "개인 이력 반복("
#: 개인 이력 반복 수치 서술 지시(채팅·리포트 공용, EMPLOYMENT_HISTORY_CALIBRATION.md §4) —
#: 회사명 없음.
PERSONAL_REPEAT_DIRECTIVE = (
    "[개인 이력 반복] 동반 신호에 '개인 이력 반복'이 있는 달은 그 숫자(일치/표본, 예: 11건 중 "
    "4건)를 그대로 적어 한 문장으로 언급하라 — '반복되는 경향'처럼 숫자 없이 뭉뚱그리지 말 것. "
    "회사명·고용주·사례 이름은 쓰지 말고, 반복은 경향이지 확정이 아니라고 덧붙여라. 그 반복은 "
    "그 달에 그 사건이 실제로 성사됐던 이력이므로, 그 달을 검토·준비 달로만 격하하지 말고 성사 "
    "후보로도 함께 적어라(엔진 후보 순위가 더 높은 달이 있으면 그 달을 앞에 두되 생략하지 말 것)."
)


def has_personal_repeat_signal(candidates: list[EventCandidate]) -> bool:
    """레거시 후보의 신호에 개인 이력 반복 라벨이 있는가(리포트 섹션 지시 부착 판정)."""
    return any(
        str(getattr(sig, "effect", "") or getattr(sig, "name", "")).startswith(
            PERSONAL_REPEAT_LABEL_PREFIX
        )
        for c in candidates for sig in (getattr(c, "signals", None) or [])
    )

# 검토월 고정 문구(P0-2) — 판정은 LlmEventCandidate.review_month(구조 필드), 노출은 이 문구.
# 2026-08-21 개정: '중복 충'은 어떤 코드도 생산하지 않는 죽은 표현이라 제거하고,
# 실근거인 공망 충발만 명시한다(전실·해소는 검토월 근거가 아니다 — 확정 의미론).
_REVIEW_MONTH_NOTE = (
    "이동·변동 신호는 강하나 공망 충발로 계약 유지력이 낮은 시기 — "
    "'실행월'이 아니라 '검토월'(조사·조건 확인까지)로 안내할 것."
)


def _ganji_result_nuance(
    stem_el: str, branch_el: str, stem_role: str, fav_map: dict[str, str],
    *, overflow: bool = False,
) -> tuple[str, str, str]:
    """결실 뉘앙스 — 공용 모듈 위임(채팅·리포트 동일 판정, 2026-08-21 분리).

    본체는 candidate_semantics.ganji_result_nuance — 판정 규칙은 이동 전과 동일하다.
    `overflow` 는 그 기간 운 기둥의 용·희신 겹침 여부(`period_overflow`, 2027-01-01)다.

    Returns:
        (마커, 설명, 카테고리). 카테고리 ∈ {'unfavorable','tonggwan','leak','overflow',''}.
    """
    return ganji_result_nuance(stem_el, branch_el, stem_role, fav_map, overflow=overflow)


def _to_llm_candidate(
    c: EventCandidate,
    ganji: dict[str, str],
    dw_by_year: dict[int, str],
    day_master: str = "",
    fav_map: dict[str, str] | None = None,
    result: ManseV2Result | None = None,
    sinsal_modifiers: list[LlmSinsalModifier] | None = None,
    sinsal_channel_note: str = "",
    domain: str | None = None,
    career_lecture: bool = True,
    peers: list[EventCandidate] | None = None,
) -> LlmEventCandidate:
    period_ganji = ganji.get(c.period, "")
    # 관계 단계(Step 2) — MT reason_codes(evidence_path)에서 도출. 비-MT 후보는 빈값(무영향).
    _stage = derive_marriage_stage(c.evidence_path)
    # 동반 신호 매트릭스(v2.2.1) — 사건명을 결정한 신호 구성을 LLM에 명시.
    signals_ko: list[str] = []
    for sig in c.signals:
        label = _INTERNAL_NOTE_RE.sub("", sig.effect or sig.name).strip()
        if label and label not in signals_ko:
            signals_ko.append(label)
        if len(signals_ko) >= _MAX_SIGNALS_KO:
            break
    # 개인 이력 반복 라벨은 상한 밖에서도 1개 보장 — 근거 코드 끝에 붙어 4개 상한에 잘려
    # 서술에서 누락되던 실답(2026-10-22, EMPLOYMENT_HISTORY_CALIBRATION.md §4-1).
    for sig in c.signals:
        label = _INTERNAL_NOTE_RE.sub("", sig.effect or sig.name).strip()
        if label.startswith(PERSONAL_REPEAT_LABEL_PREFIX) and label not in signals_ko:
            signals_ko.append(label)
            break
    note = ""
    stage_note = ""
    if day_master and period_ganji:
        # 후보별 note 는 operational guard 미적용(후보 다수 → 토큰 과증, Phase 5b-1 조건 5/7).
        # 운세 해석 operational guard 는 단일 기간 build_luck_grounding 에서만 붙인다.
        # 직장 강의 문구(겁재 천간·편인 휴직)는 일반·직업 질문에만(2026-10-30 — 관계 질문 후보
        # note 누출 교정).
        note = incoming_ten_god_note(
            day_master, period_ganji, fav_map or {},
            career_lecture=career_lecture and domain in (None, "general", "career"),
        )
        # 표현 결(12운성 유입) — 흐름·결과 서술의 결. 문체 전용(daily §23 이식, 2026-09-10).
        stage_note = incoming_stage_note(day_master, period_ganji)
    # 교차 작용(2026-10-01 데굴님 승인) — 유입 십성 × 질문 도메인 기준 십성의 생극 1줄.
    # 길흉(용기신)에
    # 십성의 방향성 작용(겁재→재성 쟁재 등)이 묻히던 결함 보정. 도메인 없으면 빈 문자열(무소음).
    interaction = (
        domain_interaction_note(day_master, period_ganji, domain, fav_map or {})
        if day_master and period_ganji else ""
    )
    # 운 암합(보조) — 점수 미반영, 물밑·비공식 뉘앙스 참고(2026-06-12 자료).
    amhap_notes: list[str] = []
    if result is not None and result.pillars is not None and len(period_ganji) == 2:
        amhaps = detect_luck_amhap(period_ganji[0], period_ganji[1], result.pillars)
        amhap_notes = [a.describe() for a in amhaps[:2]]
    # 유불리 주의(후보별 사실 데이터) — 천간 역할 × 지지 생극(통관/누설)으로 결실 유불리를
    # 본다. 천간 흉신이라도 지지 용·희신을 생하면 순화, 천간 길신이라도 누설·피극되면 약화
    # (천간만 보는 단순 단정의 비대칭 보정, 2026-06-12 → 2026-06-15).
    caution = ""
    nuance_cat = ""
    if fav_map and len(period_ganji) == 2:
        try:
            stem_el = str(STEM_ELEMENT[Stem(period_ganji[0])])
            branch_el = str(BRANCH_ELEMENT[Branch(period_ganji[1])])
        except ValueError:
            stem_el = branch_el = ""
        if stem_el and branch_el:
            _m, nuance_note, nuance_cat = _ganji_result_nuance(
                stem_el, branch_el, fav_map.get(stem_el, ""), fav_map,
                overflow=period_overflow(period_ganji, fav_map, day_master),
            )
            caution = nuance_note
    # 검토월 판정(G3) — 공망 **충발** 동반 시에만(공용 모듈 위임, 2026-08-21 확정 의미론).
    unstable = review_month_from_signals(list(c.signals))
    # 방향 인지 표시 라벨(2026-07-22 P2) — '횡재+손실' 모순 차단. 방향 함의 키는 결과
    # 방향에 맞는 라벨로, 그 외·비V2 키는 기존 라벨 유지(판정·점수 불변).
    _disp = event_display_ko(str(c.event_key), c.quality, c.timing)
    hap_notes = _candidate_hap_notes(result, period_ganji)
    opportunity_notes = _candidate_opportunity_notes(result, c, fav_map)
    process_types = (
        derive_process_types(
            str(c.event_key), list(c.evidence_path),
            [*signals_ko, note, stage_note, caution, *amhap_notes, *hap_notes],
            c.favorability,
        )
        if period_v2_config.EVENT_LEXICON_ENABLED else []
    )
    # 재물 입출 형태(2026-11-07) — 재물 후보에만, 같은 기간 동반 후보(건강·이사)로 지출 형태 보강.
    from .wealth_flow_forms import wealth_form_notes as _wealth_form_notes  # 순환 import 회피

    _wealth_forms = _wealth_form_notes(c, peers)
    return LlmEventCandidate(
        event_key=c.event_key,
        event_ko=_disp if _disp != str(c.event_key) else event_ko(c.event_key),
        wealth_form_notes=_wealth_forms,
        period=c.period,
        ganji=period_ganji,
        daewoon_context=dw_by_year.get(int(c.period[:4]), "") if c.period[:4].isdigit() else "",
        score=c.score,
        signal_count=len(c.signals),
        confidence=str(c.confidence),
        polarity=str(c.polarity),
        direction=_direction_for(c),
        signals_ko=signals_ko,
        incoming_note=note,
        domain_interaction=interaction,
        stage_note=stage_note,
        amhap_notes=amhap_notes,
        caution_note=caution,
        result_nuance=nuance_cat,
        review_month=unstable,
        favorability_ko=_favorability_ko(c.favorability),
        # 상담 결론 arbiter 입력(P1) — 비노출 원값 전달(INV-C: 재합성 금지).
        activation=c.activation,
        favorability=c.favorability,
        quality=c.quality or "",
        evidence_path=list(c.evidence_path),
        sinsal_modifiers=list(sinsal_modifiers or []),
        sinsal_channel_note=sinsal_channel_note,
        layer_grounding=_layer_grounding(c),
        marriage_stage=_stage.stage,
        marriage_base_stage=_stage.base_stage,
        marriage_stage_reason=_stage.stage_reason,
        marriage_stage_limit=_stage.stage_limit,
        # B2 — stage_reason(MT 전용)에 없는 REL_CHUNG_* 등 배우자궁 충·형·파·해를
        # full evidence_path로 판정해 출력 가드에 전달(방향 누수 차단, 점수 불변).
        marriage_stability_risk=has_stability_risk(list(c.evidence_path)),
        hap_notes=hap_notes,
        process_types=process_types,
        opportunity_notes=opportunity_notes,
        love_notes=love_period_notes(result, period_ganji, str(c.event_key), fav_map),
        repetition_notes=_candidate_repetition_notes(result, c.period, period_ganji),
    )


def _candidate_repetition_notes(
    result: ManseV2Result | None, period: str, period_ganji: str,
) -> list[str]:
    """후보 기간 간지의 반복 구조 활성화 줄(2026-10-27) — 연('YYYY')·월('YYYY-MM') 후보만."""
    if result is None or len(period_ganji) < 2:
        return []
    layer = {4: "year", 7: "month"}.get(len(period))
    if layer is None:
        return []
    from .repetition_structure import activation_line, repetition_activations

    return [
        activation_line(a)
        for a in repetition_activations(result, layer, period, period_ganji)
    ]


def _luck_pillar_for(result: ManseV2Result, period: str) -> LuckPillar | None:
    """기간 라벨 → LuckPillar(세운/월운/일운). 없으면 None."""
    lc = result.luck_cycles
    if lc is None:
        return None
    for p in [*lc.yearly_luck, *lc.monthly_luck, *lc.daily_luck]:
        if p.label == period:
            return p
    return None


def _candidate_opportunity_notes(
    result: ManseV2Result | None, c: EventCandidate, fav_map: dict[str, str] | None,
) -> list[str]:
    """P1 — 후보 시점의 기회·호전 신호 줄(상위 2). 플래그 OFF·재료 부재면 빈 목록(byte 불변)."""
    if not period_v2_config.OPPORTUNITY_ENABLED or result is None or not fav_map:
        return []
    pillar = _luck_pillar_for(result, c.period)
    if pillar is None:
        return []
    try:
        signals = detect_opportunities(
            result, pillar, fav_map, reason_codes=list(c.evidence_path),
            domains=EVENT_DOMAINS.get(str(c.event_key)),
        )
    except (KeyError, ValueError):
        return []
    return format_opportunity_notes(signals)


def _candidate_hap_notes(result: ManseV2Result | None, ganji: str) -> list[str]:
    """P1 — 후보 시점 운 간지가 원국과 맺는 합의 엔진 판정 줄(운 관여 합만). 플래그 OFF면 빈 목록.

    리포트가 쓰는 luck_hap_mode_lines를 재사용한다. 전문가 취지("지병 완화, 제거 아님")에 맞춰
    묶임 효과 문구만 '흉 제거'→'흉 완화'로 바꾼다(hap_lines 원문은 리포트 byte 보존을 위해 불변).
    """
    if not period_v2_config.HAP_MITIGATION_ENABLED or result is None or len(ganji) < 2:
        return []
    try:
        lines = luck_hap_mode_lines(result, luck_stems=[ganji[0]], luck_branches=[ganji[1]])
    except (KeyError, ValueError):
        return []
    return [ln.replace("유리(흉 제거)", "유리(흉 완화)") for ln in lines if ln.startswith("운 ")]


def _sinsal_modifier_str(s: LlmSinsalModifier) -> str:
    """신살 보조 태그 1건 직렬화(숫자 없는 한글, 강도어·궁성·효과 태그)."""
    palace = _sinsal_cfg.PALACE_SHORT_LABEL.get(s.position, s.position)
    match = "·일치" if s.domain_match else ""
    effect = ", ".join(s.effect_tags)
    return f"{s.star}({palace}·{s.llm_strength}{match}): {effect}"


_WEEKDAY_KO = ["월", "화", "수", "목", "금", "토", "일"]


def _prev_month(month: str) -> str:
    """'YYYY-MM' 직전 달 라벨."""
    y, m = int(month[:4]), int(month[5:7])
    return f"{y - 1}-12" if m == 1 else f"{y}-{m - 1:02d}"


def _next_month(month: str) -> str:
    """'YYYY-MM' 다음 달 라벨."""
    y, m = int(month[:4]), int(month[5:7])
    return f"{y + 1}-01" if m == 12 else f"{y}-{m + 1:02d}"


def build_reference_frame(
    today: date_cls,
    intent: IntentJson,
    result: ManseV2Result,
    current_month_label: str | None = None,
    current_month_detail: str | None = None,
) -> ReferenceFrame:
    """기준 시점(P1) — v1 [오늘 날짜] 원칙: LLM은 오늘이 언제인지 모른다.

    current_month_label: 오늘이 속한 절기 월운 라벨(YYYY-MM). 시제(지남/남은 구간) 판정의
        기준 달로 쓴다. 미주입 시 양력 ``today`` 폴백(절기 경계 직전 한 달 어긋남 감수).
    current_month_detail: 현재 절기월의 사람이 읽는 상세(간지·양력 절기 span·진행 상태). LLM이
        라벨(YYYY-MM)을 캘린더월로 오인하지 않도록 [기준 시점]에 병기(호출 측이 절기표로 산출).
    """
    ganji = _ganji_lookup(result)
    start = intent.time_range.start if intent.time_range else None
    end = intent.time_range.end if intent.time_range else None
    # 'N개월 안에' 류 상대 창은 end 대신 end_offset_days로 표현된다 —
    # end가 비면 offset으로 실제 끝 날짜를 계산해 기간으로 표기한다
    # (2026-07-17 데굴님 지적: '12개월안에'가 [질문 기간: 오늘 하루]로
    # 축소돼 일운 중심 답변이 되던 결함).
    if (
        start and not end
        and intent.time_range is not None
        and intent.time_range.end_offset_days
        and len(start) == 10
    ):
        try:
            end = (
                date_cls.fromisoformat(start)
                + timedelta(days=int(intent.time_range.end_offset_days))
            ).isoformat()
        except ValueError:
            end = None
    period = f"{start} – {end}" if start and end and start != end else (start or "")
    # 대운 단위 질문(start/end 없음)은 chat_service 가 채운 라벨로 창을 밝힌다(2026-10-30 점검:
    # '지금 대운은 어때요?'가 '시점이 명시되지 않았다'로 표기되던 결함).
    _label = intent.time_range.label_ko if intent.time_range is not None else None
    # 일정 앵커 질문("11월 14일이 수능이고 발표는 12월 6일")은 말한 날을 그대로 밝힌다(2026-12-19 —
    # 날짜를 말했는데 '시점이 명시되지 않았다'로 표기되던 결함). 첫 앵커가 기준 날이다.
    _anchors = intent.time_range.anchor_dates if intent.time_range is not None else []
    note = (
        f"질문의 시점 표현은 {period} 구간으로 해석되었다."
        if period
        else f"질문의 시점 표현은 {_label} 구간으로 해석되었다."
        if _label
        else "질문이 말한 일정: " + " · ".join(f"{a.label} {a.date}" for a in _anchors)
        + f" — 기준 날은 {_anchors[0].label} {_anchors[0].date}이다."
        if _anchors
        else "질문에 시점이 명시되지 않았다 — 오늘 기준 흐름으로 안내."
    )
    # P3(2026-06-14): 의도(event)·기간 유형을 명시해 LLM이 기간/사건을 재해석하지 않게 한다.
    tr = intent.time_range
    if intent.event_key is not None:
        note += f" 의도 사건: '{event_ko(intent.event_key)}'."
    if tr is not None and tr.granularity is not None:
        gv = tr.granularity.value
        if tr.type == "absolute" and gv == "year":
            note += " 기간 유형: 달력연도(해당 연도 1–12월 전체)."
        elif tr.type == "relative" and gv == "month" and start and end and start[:4] != end[:4]:
            note += " 기간 유형: 현재 달부터 미래 롤링 구간."
        elif gv == "year":
            note += " 기간 유형: 달력연도."
    if period:
        note += " 제공된 후보 기간만 바탕으로 풀이하고 이 기간을 임의로 재해석하지 말 것."
    # P6(2026-06-12): 질문 창이 과거~미래에 걸치면(예: '올해') 이미 지난 구간과 남은
    # 구간을 데이터로 명시 — 지난 달(4월 등)을 다가올 트리거처럼 서술하는 오류 차단.
    cur = current_month_label or f"{today.year}-{today.month:02d}"
    if start and end:
        start_m = start[:7] if len(start) >= 7 else f"{start}-01"
        end_m = end[:7] if len(end) >= 7 else f"{end}-12"
        if start_m < cur <= end_m:
            note += (
                f" 이 중 {start_m}–{_prev_month(cur)}는 이미 지났다(과거형으로만, "
                f"앞으로의 권고·트리거로 쓰지 말 것) — 남은 구간은 {cur}–{end_m}이다."
            )
        elif start_m == cur:
            # 창이 현재 절기월로 시작 — 라벨(YYYY-MM)의 달 숫자가 오늘 양력 달보다 앞설 수
            # 있어(절입 직전: 9/4의 '이달'=丙申월='2026-08') LLM이 '지난 8월'로 오인해 과거형으로
            # 흐르던 결함 차단(2026-09-04 데굴님 실로그). 다음 달까지 늘어난 창이면 두 구간을 구분.
            if end_m > cur:
                note += (
                    f" 이 중 {cur}는 현재 진행 중인 절기월(지난 구간이 아니다)이고 "
                    f"{_next_month(cur)}–{end_m}는 곧 시작되는 다음 절기월 구간이다 — "
                    "전체를 현재·미래형으로 서술하고, 이달 잔여 구간의 흐름과 다음 달 흐름을 "
                    "구분해 각각 짚을 것."
                )
            else:
                note += (
                    f" {cur}는 현재 진행 중인 절기월(지난 구간이 아니다) — 현재·미래형으로 "
                    "서술하고 과거 회고처럼 쓰지 말 것."
                )
        elif end_m < cur:
            # 창 전체가 과거(회고 질문) — 걸침 케이스만 표시하던 P6의 사각지대. 과거 창이
            # 미래 예측처럼 서술되던 결함 교정(2026-07-21 데굴님 실로그: '2025년 몇월에
            # 취직에 성공했을까'가 전면 미래 시제로 답변됨).
            note += (
                " 이 기간은 전부 이미 지났다(회고 질문) — 전체를 과거형·추정형으로만 "
                "서술하고 앞으로의 예측·권고·트리거로 쓰지 말 것."
            )
    return ReferenceFrame(
        today=f"{today.isoformat()} ({_WEEKDAY_KO[today.weekday()]})",
        this_year=str(today.year),
        this_year_ganji=ganji.get(str(today.year), ""),
        this_luck_month=cur,
        this_luck_month_detail=current_month_detail or "",
        question_period=period,
        question_period_note=note,
    )


def build_monthly_overview(
    result: ManseV2Result,
    candidates: list[EventCandidate],
    year: int | None = None,
    months: list[str] | None = None,
) -> list[MonthOverviewRow]:
    """12개월 요약(P4 — v1 monthSummaryText 계승). 신호 없는 달도 표기.

    year: 달력상 한 해(1~12월) 요약. months: 명시적 'YYYY-MM' 목록(오늘 기준
    롤링 창 등 달력 연도와 무관한 구간). 둘 중 하나는 제공해야 한다.
    """
    if months is None:
        if year is None:
            raise ValueError("build_monthly_overview: year 또는 months 필요")
        months = [f"{year}-{m:02d}" for m in range(1, 13)]
    ganji = _ganji_lookup(result)
    # 교운(대운 교체) 근접 라벨 — 월운 점수가 cap에 포화돼도 교운일 중심 가중 차이가
    # 표에서 변별되게(2026-06-12 지적). 엔진의 교운 가중 모델과 같은 거리 기준.
    jiao_dates = _exact_jiao_dates(result)
    fav_map = favorability_map(result)
    # 그 달/해의 운 품질 등급(luck_label) — 엔진이 이미 계산한 권위 라벨. 길흉(좋은 달/부담 달)은
    # 사건 밀도가 아니라 이 운 품질이 1차 기준이므로 LLM에 함께 전달한다(길흉=용신/기신 우선).
    luck_grade_by_period: dict[str, str] = {}
    # 그 달 천간·지지 십성(엔진 확정) — 행에 병기한다. 이전엔 역할만 있어 LLM이 십성을 스스로
    # 계산했고 丁(己일간 편인)을 '정인'으로 틀렸다(2026-09-17 실로그, 절대원칙 1).
    ten_gods_by_period: dict[str, tuple[str, str]] = {}
    if result.luck_cycles is not None:
        for pl in (*result.luck_cycles.monthly_luck, *result.luck_cycles.yearly_luck):
            if pl.luck_label:
                luck_grade_by_period[pl.label] = pl.luck_label
            if pl.stem_ten_god or pl.branch_ten_god:
                ten_gods_by_period[pl.label] = (pl.stem_ten_god, pl.branch_ten_god)

    def _roles_for(period: str) -> str:
        """그 달 천간·지지의 용기신 역할 '癸水 구신·巳火 희신' — 유불리 변별용."""
        gj = ganji.get(period, "")
        if len(gj) < 2:
            return ""
        try:
            stem_el = str(STEM_ELEMENT[Stem(gj[0])])
            branch_el = str(BRANCH_ELEMENT[Branch(gj[1])])
        except ValueError:
            return ""
        parts = []
        s_tg, b_tg = ten_gods_by_period.get(period, ("", ""))
        if fav_map.get(stem_el):
            parts.append(f"{gj[0]}{stem_el} {s_tg + '·' if s_tg else ''}{fav_map[stem_el]}")
        if fav_map.get(branch_el):
            parts.append(f"{gj[1]}{branch_el} {b_tg + '·' if b_tg else ''}{fav_map[branch_el]}")
        roles = " / ".join(parts)
        # 천간 역할 × 지지 생극(통관/누설)을 본 결실 유불리 마커 — 행에 직접 부착(각주만으론
        # 묻힘). 흉천간 통관이면 순화(↗), 길천간 누설이면 과낙관 경계(⚠)로 대칭 표시.
        marker, _note, _cat = _ganji_result_nuance(
            stem_el, branch_el, fav_map.get(stem_el, ""), fav_map,
            overflow=period_overflow(
                gj, fav_map, str(result.pillars.day_master) if result.pillars else "",
            ),
        )
        if marker:
            roles += f" {marker}"
        if "합거 완화" in luck_grade_by_period.get(period, ""):
            # P1 — 등급에 합거 완화가 붙은 달은 행에도 표지(흉 단정 방지, 지병 완화 취지).
            roles += " ↘합거 완화(흉신 묶임 — 부담 완화, 제거 아님)"
        return roles

    def _transition_for(period: str) -> str:
        if not jiao_dates:
            return ""
        try:
            mid = (
                date_cls(int(period[:4]), 7, 1)
                if len(period) == 4
                else date_cls(int(period[:4]), int(period[5:7]), 15)
            )
        except ValueError:
            return ""
        d = min(abs((mid - jd).days) for jd in jiao_dates)
        if d <= 45:
            return "대운 교체 정점"
        if d <= 180:
            return "대운 교체기"
        if d <= 365:
            return "대운 교체 영향권"
        return ""

    period_set = set(months)
    # 월당 후보를 모아 상위 2개를 표기 — 한 달에 직업·이사처럼 성격이 다른 신호가 함께
    # 강할 때 1개만 보여주면 다른 신호가 누락된다(2026-06-12: 2025-08 이사 누락 지적).
    by_month: dict[str, list[EventCandidate]] = {}
    for c in candidates:
        if c.period in period_set:  # 월('YYYY-MM') 또는 연('YYYY') 라벨 — 창이 결정
            by_month.setdefault(c.period, []).append(c)
    rows: list[MonthOverviewRow] = []
    month_raw: dict[str, float] = {}  # 달별 최강 후보의 raw — 창 내 상대 순위용
    for period in months:
        # 동점 시 동반 신호 수 우선(이벤트 후보 정렬과 일관).
        cs = sorted(
            by_month.get(period, []),
            key=lambda x: (-x.score, -getattr(x, "raw_total", 0.0), -len(x.signals)),
        )[:2]
        if cs:
            # 사건명은 발생 가능성 순(앞이 우세) — '>'로 우열을 명시(나열 오해 방지).
            label = " > ".join(event_ko(c.event_key) for c in cs)
            month_raw[period] = getattr(cs[0], "raw_total", 0.0)
            # 발현 분기 — 절단 전 그 달 후보 전체에서, 표시되는 상위 사건들(cs)의 계열을
            # 모두 훑어 형제를 도출(1위 단일 초점이면 동점 흔들림에 이직↔이사가 누락됨).
            branch = branch_summary([c.event_key for c in cs], by_month.get(period, []))
            # 연애 운의 결(2026-10-27) — 그 달 관계 계열 후보가 하한 이상일 때만 라벨을 단다.
            _love_items = (
                love_period_note_items(result, ganji.get(period, ""), fav_map)
                if any(
                    _key_value(c.event_key) in LOVE_NOTE_EVENT_KEYS
                    and c.score >= PERIOD_OTHER_SIGNAL_MIN
                    for c in by_month.get(period, [])
                )
                else []
            )
            rows.append(
                MonthOverviewRow(
                    period=period,
                    ganji=ganji.get(period, ""),
                    top_event_ko=label,
                    score=cs[0].score,
                    polarity=str(cs[0].polarity),
                    direction=_direction_for(cs[0]),
                    transition=_transition_for(period),
                    luck_roles=_roles_for(period),
                    luck_grade=luck_grade_by_period.get(period, ""),
                    branch_ko=branch or "",
                    love_note_labels=[label for label, _t in _love_items],
                    love_note_texts=dict(_love_items),
                )
            )
        else:
            rows.append(
                MonthOverviewRow(
                    period=period,
                    ganji=ganji.get(period, ""),
                    top_event_ko="",
                    score=None,
                    polarity="",
                    transition=_transition_for(period),
                    luck_roles=_roles_for(period),
                    luck_grade=luck_grade_by_period.get(period, ""),
                )
            )
    # 창 내 상대 강도 순위(클램프 전 raw 기준, 상위 3위까지) — 톤(점수 cap 포화)이
    # 같아 보여도 '진짜 중요한 달'이 변별되게(절대값보다 상대 순위 신뢰 — docs/07).
    ranked = sorted(month_raw.items(), key=lambda kv: (-kv[1], kv[0]))
    rank_of = {p: i + 1 for i, (p, _v) in enumerate(ranked[:3])}
    # CDS-P1a — 전 월 competition rank(동점=같은 순위)·동점 여부·모집단. 절대 강도
    # 표현(tone 포화)과 분리된 상대 중요도 축. arbiter 판정에는 쓰지 않는다(표현 전용).
    raw_values = list(month_raw.values())
    full_rank = {
        p: 1 + sum(1 for v in raw_values if v > raw) for p, raw in month_raw.items()
    }
    tied = {
        p: sum(1 for v in raw_values if v == raw) > 1 for p, raw in month_raw.items()
    }
    for row in rows:
        row.strength_rank = rank_of.get(row.period)
        if row.period in full_rank:
            row.period_rank = full_rank[row.period]
            row.period_rank_tied = tied[row.period]
            row.period_rank_population = len(month_raw)
    return rows


# 삼재 흐름 미노출 유형 — 용어교육·피드백·범위외·비교(승부 가드)·개운(방향 질문이 주제).
_NO_SAMJAE_QUERY_TYPES = (
    *_NO_SUGGESTION_QUERY_TYPES,
    QueryType.COMPARISON,
    QueryType.REMEDY,
)


def _direction_purposes(intent: IntentJson) -> tuple[list[DirectionPurpose], bool]:
    """(목적 목록, 능동 여부) — 방향 질문(direction_purpose)이면 수동 1목적, 아니면 능동 트리거."""

    if intent.direction_purpose:
        try:
            return [DirectionPurpose(intent.direction_purpose)], False
        except ValueError:
            return [], True
    if intent.direction_question:
        # 목적 미해소 방향 질문 — 승계 도메인 기반 능동 목적을 쓰지 않고(docs/19 §6-5) 수동 모드로
        # 방향판 + 목적 전체 표만 준다(되묻지 않음).
        return [], False
    return detect_purposes_for_intent(intent), True


# 민속 흉방 전체 블록을 싣는 행위 어휘(큰 공간 변동) — docs/19 §5-2 applies_actions 와 같은 범위.
_FOLK_ACTION_RE = re.compile(
    r"이사|개업|건축|증축|수리|터파기|공사|인테리어|리모델링|토석|이장|혼례|결혼식"
)


def _folk_taboo_lines(
    intent: IntentJson, question: str, today: date_cls | None
) -> list[str]:
    """[민속 흉방] 줄 — 이사·이동·공사 질문은 전체(그날 손방 포함), 그 외 방향 질문은 고지 한 줄.

    방향과 무관한 질문에는 싣지 않는다(무소음). 기준 연도는 회피 판정과 같은 `_avoidance_year`.
    """
    if today is None:
        return []
    full = (
        intent.direction_purpose in ("travel", "relocation")
        or intent.domain is Domain.RELOCATION
        or (
            intent.query_type is QueryType.DATE_RECOMMENDATION
            and bool(_FOLK_ACTION_RE.search(question))
        )
        or (intent.direction_question and bool(_FOLK_ACTION_RE.search(question)))
    )
    if not full and not intent.direction_question:
        return []
    year = _avoidance_year(intent, today)
    tr = intent.time_range
    day: date_cls | None = None
    if full:
        # 손방은 '그날' 기준 — 질문한 날(또는 근사 날짜 앵커)이 있으면 그 날, 시점이 없으면 오늘.
        # 달·해 단위 질문에 오늘 손방을 싣지 않는다(다른 달의 손방은 오늘과 무관, 2026-11-21).
        start = str(tr.start) if tr is not None and tr.start else ""
        if len(start) == 10:
            day = date_cls.fromisoformat(start)
        elif tr is not None and tr.anchor_dates:
            day = date_cls.fromisoformat(tr.anchor_dates[0].date)
        elif not start:
            day = today
    boundary = detect_ipchun_boundary(tr)
    if full and boundary is not None and boundary.side == "both":
        # 연간 흉방은 입춘에 바뀐다 — 2월 질문은 입춘 전(지난 해 흉방)과 입춘 뒤(새 해 흉방)를
        # 모두 싣는다(2026-11-21 데굴님 "민속 방향은 입춘 전후로 모두 풀어 준다"). 손방은 말한
        # 날이 놓인 쪽 블록에만 붙인다.
        lc = boundary.lichun
        day_before = day if day is not None and day < lc else None
        day_after = day if day is not None and day >= lc else None
        return [
            "",
            f"[민속 흉방 입춘 경계] 연간 흉방(삼살·대장군)은 입춘({lc.year}년 {lc.month}월 "
            f"{lc.day}일)에 바뀐다. 입춘 전에 움직이는 경우와 입춘 뒤에 움직이는 경우를 나누어 "
            "아래 두 블록을 각각 서술할 것 — 한쪽 해의 흉방만으로 답하지 않는다.",
            # 원거리·범위 고지는 두 블록에 같은 문장이라 뒤 블록에만 둔다.
            *[
                ln for ln in format_folk_taboo_lines(
                    folk_taboo_summary(boundary.year - 1, day_before), full=True
                )
                if not ln.startswith(("- 원거리 고지:", "범위:"))
            ],
            *format_folk_taboo_lines(folk_taboo_summary(boundary.year, day_after), full=True),
        ]
    return format_folk_taboo_lines(folk_taboo_summary(year, day), full=full)


def _avoidance_year(intent: IntentJson, today: date_cls) -> int:
    """회피 판정 기준 연도 — 질문 시점 창이 속한 세운 연도, 없으면 오늘의 세운 연도(docs/19 §4-1).

    세운 연도는 입춘 기준이다 — 1월~입춘 전 날짜와 丑월 라벨('YYYY-01')은 전년이다(2026-11-21:
    종전에는 표기의 앞 네 자리를 그대로 써 1월 질문에 다음 해 세운·흉방이 붙었다).
    """
    tr = intent.time_range
    if tr is not None and tr.start and str(tr.start)[:4].isdigit():
        return sewoon_year_of_start(str(tr.start), today)
    return sewoon_year_of_day(today)


#: 세운 12신살 결을 싣는 질문 창의 최대 연 수 — 이보다 긴 창은 해마다 결이 달라 한 블록으로 못 쓴다.
_YEAR_SINSAL_MAX_SPAN = 2


def _year_sinsal_years(intent: IntentJson, period_fortune: PeriodFortune | None) -> list[int]:
    """세운 12신살 결 대상 연도 — 연 총운이면 그 해, 연 단위 질문이면 질문 창 연도(2년 이하).

    일·월 총운과 일·월 단위 질문에는 싣지 않는다(그 해의 결은 연 지평의 재료다). 시점이 없거나
    창이 3년 이상이면 빈 목록.
    """
    if period_fortune is not None:
        label = period_fortune.period_label[:4]
        return [int(label)] if period_fortune.fortune_type == "yearly" and label.isdigit() else []
    tr = intent.time_range
    if tr is None or tr.granularity not in (Granularity.YEAR, Granularity.DAEWOON):
        return []
    years: list[int] = []
    for key in (tr.start, tr.end):
        if key and str(key)[:4].isdigit():
            years.append(int(str(key)[:4]))
    if not years or max(years) - min(years) >= _YEAR_SINSAL_MAX_SPAN:
        return []
    return list(range(min(years), max(years) + 1))


def _sewoon_year(today: date_cls | None) -> int | None:
    """기준일의 세운 연도(입춘 기준) — 1월 1일~입춘 전날은 앞 해다."""
    return None if today is None else sewoon_year_of_day(today)


def _samjae_years(intent: IntentJson, today: date_cls | None) -> list[int]:
    """삼재 조회 연도 — 올해 세운(입춘 기준)~+2년 ∪ 질문 창 연도(최대 10년), 오름차순.

    양력 연도로 잡으면 1월 1일~입춘 사이에 아직 지난해 세운인 삼재 해가 빠져 '올해는 삼재가
    아니다'를 틀리게 단정한다(2026-12-03 검수).
    """
    years: set[int] = set()
    this_year = _sewoon_year(today)
    if this_year is not None:
        years.update(range(this_year, this_year + 3))
    tr = intent.time_range
    if tr is not None and tr.start:
        try:
            y0 = int(str(tr.start)[:4])
            y1 = int(str(tr.end)[:4]) if tr.end else y0
            years.update(range(y0, min(y1, y0 + 9) + 1))
        except ValueError:
            pass
    return sorted(years)


def _direction_luck_adjusts(
    result: ManseV2Result, today: date_cls | None, favorability: dict[str, str],
) -> tuple[DirectionLuckAdjust | None, DirectionLuckAdjust | None]:
    """오행 보완 방향 첨언의 시점 보정 — 기준일 운 층 두 범위의 결과 (자리, 움직임).

    자리(오래 두는 배치)는 대운·세운, 움직임은 세운·월운을 본다. 기준일이 없으면 (None, None)
    — 보정 없이 종전 출력이다. 일간은 태과 규칙의 십성군 범위 판정용이다.
    """
    if today is None or not favorability:
        return None, None
    day_master = result.pillars.day.stem if result.pillars is not None else None
    return (
        direction_luck_adjust(
            favorability, current_luck_layers(result, today, PLACEMENT_LEVELS), day_master,
        ),
        direction_luck_adjust(
            favorability, current_luck_layers(result, today, MOMENT_LEVELS), day_master,
        ),
    )


def build_llm_input(
    user_question: str,
    intent: IntentJson,
    result: ManseV2Result,
    candidates: list[EventCandidate],
    bundles: list[EvidenceBundle],
    scorer: EventEngineV2,
    call_type: str = "chat_single",
    today: date_cls | None = None,
    monthly_overview: list[MonthOverviewRow] | None = None,
    date_selection: DateSelectionBlock | None = None,
    is_followup_turn: bool = False,
    period_fortune: PeriodFortune | None = None,
    default_period: tuple[str, str] | None = None,
    extra_period_fortunes: list[PeriodFortune] | None = None,
    prior_claims: list[str] | None = None,
    prior_statements: list[str] | None = None,
    current_month_label: str | None = None,
    current_month_detail: str | None = None,
    structural_context: list[str] | None = None,
    profile_facts: list[str] | None = None,
    subject_blocks: list[SubjectBlock] | None = None,
    relationship_context: RelationshipContext | None = None,
    reserved_tokens: int | None = None,
    overview_mode: bool = False,
    process_context=None,
    process_scope_audit: dict | None = None,
    audit_context=None,
    living_room_facing: str | None = None,
    favorability: dict[str, str] | None = None,
    favorability_confirmed: bool = False,
    structure_turn: bool = False,
) -> LlmInput:
    """축소 → 계약 조립 (T3.4+T3.5). 모든 수치는 입력 시점에 확정 완료.

    P1: today 제공 시 [기준 시점] 동반(LLM은 오늘을 모른다).
    P2: 질문 기간 내 후보 우선 — 기간 외 상위는 참고 블록으로 분리.
    P5·P6(2026-06-12): default_period = 후보 축소용 **유효 창**(호출부가 '오늘이 속한
    달'로 시작을 클램프해 전달) — 질문 창보다 우선한다. 이미 지난 달 후보가 메인에 올라
    미래처럼 서술되는 시점 오류 차단(지난 기간은 out_of_range 배경 + '지남' 마커).
    기준 시점 표시(P1)는 원래 질문 창을 그대로 쓴다.

    current_month_label: 오늘이 속한 절기 월운 라벨(YYYY-MM) — 기준 시점(P6)의 '당월'을
        절기 기준으로 잡도록 build_reference_frame에 전달(미주입 시 양력 폴백).

    process_context: 요청 스코프 진행 사실(`RequestProcessContext`). 후보 축소 **전에**
        범위를 산출하기 위해 받는다. P2-3a에서는 산출·감사만 하고 선별은 바꾸지 않는다.
    process_scope_audit: 범위 판정을 담아 갈 dict(호출자 소유). 감사 기록용이며
        비워 두면 계산 결과가 로그에만 남는다.
    audit_context: `DualRunAuditContext`. 주면 dual-run 결과를 redacted JSONL로
        적재한다. 질문 원문·프로필은 받지 않으며 식별자는 HMAC으로 치환된다.
    favorability: 용희기구한 {오행: 역할} — 사용자 확정 용신 override(있을 때만). None 이면
        `favorability_map(result)`(엔진 도출)로 폴백. 오행 보완 방향 첨언(수동 방향 질문)에만 쓴다.
    favorability_confirmed: favorability 가 사용자 확정 용신 기준인지(첨언 출처 표기용).
    prior_statements: 이전 발언 원문 줄(시스템 발언 원장에서 이번 발화와 겹치는 문장, 2026-10-01).
        이의·선택지 확인 턴에만 채워지며 비면 블록을 내지 않는다.
    structure_turn: 타고난 구조를 묻는 턴(지평 natal_trait) — 묻는 쪽 가르기를 하지 않는다
        (`resolve_asked_side`, 2027-01-01 후속).
    """
    graph_scope = [k for k in [intent.event_key, *intent.event_keys] if k is not None]
    # 다중 도메인 질문(예: '이직, 이사')은 secondary 도메인의 대표 이벤트도 후보 범위에 포함한다
    # — event_key 하나만 잡혀 다른 도메인(이사=relocation) 후보가 빠지던 비대칭 차단(2026-06-16).
    for _d in intent.domains:
        _ev = _DOMAIN_PRIMARY_EVENT.get(str(_d))
        if _ev is not None and _ev not in graph_scope:
            graph_scope.append(_ev)
    period_start: str | None
    period_end: str | None
    if default_period is not None:
        period_start, period_end = default_period
    elif intent.time_range is not None:
        period_start = intent.time_range.start
        period_end = intent.time_range.end
    else:
        period_start = period_end = None
    # 월 후보 기간 비교를 절기 경계로 — 질문일이 속한 절기월이 '지난 달'로 밀려나는 결함 보정.
    month_bounds = _month_seolgi_bounds(result)
    recurrence_notes: dict[int, str] = {}
    overview_dropped: list[str] = []
    # ── P2-3a: 후보 축소 **전에** 범위 산출 ──────────────────────────────────
    # 여기서 붙여야 탈락 예정 후보까지 판정이 남는다. 선별·점수·순위는 불변이며
    # 실제 반영은 P2-3c 플래그 이후다.
    _scopes = resolve_process_scopes(candidates, process_context=process_context)
    _subject_id = getattr(process_context, "subject_id", None)
    _keys = [candidate_audit_key(i, c, _subject_id) for i, c in enumerate(candidates)]
    if _scopes:
        if process_scope_audit is not None:
            process_scope_audit.update(_scopes)
        _process_log.info("process_scope_census %s", summarize_process_scopes(_scopes))
    # ── 묻는 쪽 가르기(2027-01-01) — 유리/불리로 먼저 가르고 그 안에서 가능성 순 ─────────────
    # 기간 구성은 상위 N개가 아니라 질문 기간·사건 범위·점수 하한을 통과한 후보 전체로 센다.
    # 시기가 하나뿐인 창(구성을 말할 것이 없음)은 종전 선별 그대로 둔다.
    _side_scope = [] if overview_mode else (graph_scope or [b.event_key for b in bundles])
    _side: AskedSide = resolve_asked_side(
        user_question, intent, period_start=period_start,
        current_label=current_month_label or (today.strftime("%Y-%m") if today else None),
        date_selection=date_selection is not None,
        structure_turn=structure_turn,
    )
    _side_ranked: list[EventCandidate] = []
    _side_comp = None
    # 후보의 쪽 — 유불리 값에 그 기간 간지 역할 뉘앙스(천간 흉신·누설·통관)를 겹쳐 본다. 후보 줄의
    # '⚠유불리' 표지와 [기간 구성]이 같은 달을 반대로 부르지 않게 한다.
    _side_ganji = _ganji_lookup(result)
    _side_fav = favorability_map(result)

    _side_dm = str(result.pillars.day_master) if result.pillars else ""

    def _side_of(c: EventCandidate) -> str:
        return side_with_nuance(
            c, candidate_semantics(c, _side_ganji.get(c.period, ""), _side_fav, _side_dm)[0],
        )

    if _side != SIDE_NONE:
        _side_ranked = scoped_ranked_candidates(
            candidates, _side_scope, period_start, period_end, month_bounds,
        )
        _side_comp = side_composition(_side_ranked, _side_of)
        if _side_comp is None:
            _side = SIDE_NONE
    # 부담 사건(건강 주의·법적 갈등 등)만 물은 질문 — '좋은 달'을 물어도 신호가 있는 달 가운데
    # 결과가 가벼운 달일 뿐이라 한쪽만 싣지 않고 전체로 답한다.
    _side_burden = is_burden_scope(_side_scope)
    if _side == SIDE_FAVORABLE and _side_burden:
        _side = SIDE_OVERALL
    # 진입 사건(취업·이직)의 '언제' 질문은 [진입 시기 두 칸]이 유력한 달과 조건 등급을 맡는다 —
    # 선별은 종전대로 두고(93·86 기준 불변) 추천 문장은 두 칸 지시문에 붙인다.
    _side_entry = (
        not overview_mode and str(getattr(intent.event_key, "value", "")) in ENTRY_CHANNEL_KEYS
    )
    _select_side: AskedSide = (
        SIDE_NONE if (_side == SIDE_EVENT_TIMING and _side_entry) else _side
    )
    _overview_pool = candidates
    if overview_mode and _side in (SIDE_FAVORABLE, SIDE_UNFAVORABLE):
        # 총운 조망도 한쪽을 물었으면 그 쪽 후보로 조망한다(그 쪽 후보가 없으면 종전 그대로).
        _want = POS if _side == SIDE_FAVORABLE else NEG
        _side_pool = [c for c in candidates if _side_of(c) == _want]
        if any(
            in_question_range(c.period, period_start, period_end, month_bounds)
            and c.score >= SCORE_FLOOR
            for c in _side_pool
        ):
            _overview_pool = _side_pool
    if overview_mode:
        # 총운형(2026-07-14) — 의미 클러스터링 + 품질 게이트 다양화(위 주석 참조).
        # graph_scope 미적용(멀티도메인 조망), 기간 외 참고 상위는 기존 로직 재사용.
        selected, recurrence_notes, overview_dropped = reduce_overview_candidates(
            _overview_pool, period_start, period_end, month_bounds=month_bounds,
        )
        # 표시 순서 = 강도(점수) 내림차순(2026-07-14 5차) — 선정·life_fit 계층은 불변,
        # 직렬화 순서만 조정. 선정 정렬(fit 우선)을 그대로 두면 최약 후보가 목록
        # 맨 앞에 놓여 LLM 서술 리드를 잡는 문제(조망 지침의 '최강 후보 앞부분
        # 비중' 요구를 구조로 보장).
        _disp = sorted(
            range(len(selected)),
            key=lambda i: (-selected[i].score, selected[i].period),
        )
        selected = [selected[i] for i in _disp]
        recurrence_notes = {
            new_i: recurrence_notes[old_i]
            for new_i, old_i in enumerate(_disp)
            if old_i in recurrence_notes
        }
        _, out_of_range = reduce_with_context(
            candidates, [], period_start, period_end, month_bounds=month_bounds,
        )
        # 선별 결정 trace(관측용) — 라이브 재질문 시 서버 로그에서 원인 확인 가능.
        _overview_log.info(
            "overview_selection selected=%s dropped=%s",
            [
                (str(c.event_key), c.period, c.score,
                 round(getattr(c, "life_fit", 0.0), 3))
                for c in selected
            ],
            overview_dropped,
        )
    else:
        selected, out_of_range = reduce_with_context(
            candidates,
            graph_scope or [b.event_key for b in bundles],
            period_start,
            period_end,
            month_bounds=month_bounds,
            side=_select_side,
            side_of=_side_of,
        )
    # ── P2-3b: 같은 스냅샷으로 scoped 선택을 한 번 더 — **감사 전용** ────────
    # 사용자에게는 위 legacy `selected`만 나간다. 두 실행이 같은 후보 객체에서
    # 출발하고 선별기가 순수 함수라, scoped 실행이 legacy 결과를 오염시키지 않는다.
    if _scopes and period_v2_config.EVENT_PROCESS_DUAL_RUN_ENABLED:
        try:
            _dual = _run_scoped_selection(
                candidates, _keys, _scopes, selected,
                graph_scope=graph_scope or [b.event_key for b in bundles],
                period_start=period_start, period_end=period_end,
                month_bounds=month_bounds, overview_mode=overview_mode,
                facts=process_context.usable() if process_context else None,
            )
            if process_scope_audit is not None:
                process_scope_audit["__dual_run__"] = _dual
            _process_log.info("process_dual_run %s", _dual.summary())
            if audit_context is not None:
                from .process_dual_run_audit import append_audit

                append_audit(_dual, audit_context)
        except Exception:  # noqa: BLE001 — 감사 실패가 사용자 응답을 깨지 않는다
            # dual-run 계산 실패·비교 실패·기록 실패 모두 legacy 반환으로 흡수한다.
            # 후보 scope·SOURCE_UNAVAILABLE 판정은 이 실패의 영향을 받지 않는다.
            _process_log.exception("process_dual_run_failed")

    dw_by_year = _daewoon_lookup(result)
    ganji = _ganji_lookup(result)
    day_master = result.pillars.day_master if result.pillars else ""
    fav_map = favorability_map(result)
    # 같은 영역 다른 사건 후보 · 같은 기간 다른 영역 강신호(2026-10-27) — 특정 사건 질문(계열 범위가
    # 있는 비총운·비택일)에만. 질문 사건 후보(event_candidates)와 섞지 않는다.
    _specific = (
        not overview_mode
        and bool(graph_scope)
        and bool(period_start or period_end)
        and intent.query_type not in (QueryType.DATE_RECOMMENDATION, QueryType.REMEDY)
    )
    family_extra: list[LlmEventCandidate] = []
    if _specific and period_v2_config.DOMAIN_FAMILY_SCOPE_ENABLED:
        family_extra = [
            _to_llm_candidate(c, ganji, dw_by_year, day_master, fav_map, result,
                              domain=str(intent.domain.value), career_lecture=False)
            for c in family_extra_candidates(
                candidates, graph_scope, period_start, period_end, month_bounds,
                real_estate_deal=bool(intent.real_estate_deal),
            )
        ]
    # 두 칸 엔진 배정의 입력(2026-11-20) — 상위 N개가 아니라 선별 전 모집단(질문 사건 계열·점수
    # 하한·질문 창)의 진입 월 후보 전부. 진입 사건 질문에서만 채운다.
    entry_window: list[EntryWindowCandidate] = []
    if not overview_mode and str(getattr(intent.event_key, "value", "")) in ENTRY_CHANNEL_KEYS:
        _entry_scope = graph_scope or [b.event_key for b in bundles]
        entry_window = [
            EntryWindowCandidate(
                event_key=c.event_key, period=c.period, ganji=ganji.get(c.period, ""),
                score=c.score, quality=c.quality or "", direction=_direction_for(c),
                review_month=review_month_from_signals(list(c.signals)),
            )
            for c in candidates
            if len(c.period) == 7
            and str(c.event_key) in ENTRY_CHANNEL_KEYS
            and (not _entry_scope or c.event_key in _entry_scope)
            and c.score >= SCORE_FLOOR
            and in_question_range(c.period, period_start, period_end, month_bounds)
        ]
    period_other: list[str] = []
    if _specific and period_v2_config.PERIOD_OTHER_SIGNALS_ENABLED:
        period_other = period_other_signal_lines(
            candidates, graph_scope, period_start, period_end, ganji, month_bounds,
            real_estate_deal=bool(intent.real_estate_deal),
        )

    # Scoring 1c-β near-tie demotion — 게이트 충족 시 LLM 노출 순서만 제한적 재배열.
    # sub-flag(near_tie_demotion) 기본 off → None → byte-identical. 이후의 인덱스 기반
    # 후처리(신살 채널·rank guard)가 재배열된 selected 와 1:1 정렬되도록 여기서 적용한다.
    from .scoring_operational import near_tie_demotion_order

    _nt_order = near_tie_demotion_order(result, selected, ganji, domain=str(intent.domain.value))
    if _nt_order is not None:
        selected = [selected[i] for i in _nt_order]
        # 반복 신호 노트는 selected 인덱스와 1:1 — 재배열을 따라간다.
        recurrence_notes = {
            new_i: recurrence_notes[old_i]
            for new_i, old_i in enumerate(_nt_order)
            if old_i in recurrence_notes
        }

    # 신살 보조 태그(Phase A-1) — 질문 도메인 기준으로 1회 derive·prune(후보당 ≤3).
    # 점수·랭킹·favorability 불변(순수 enrichment). domain 은 파서 확정 도메인의 대표값.
    # 궁성 정렬이 의미 있는 도메인·이벤트 질문에만 부착한다 — 광역 총운(FORTUNE_OVERVIEW)은
    # 12달 요약으로 이미 토큰이 빽빽해 per-후보 신살이 토큰만 늘리고 변별력은 낮다(토큰 가드).
    _sinsal_eligible = intent.query_type in (
        QueryType.DOMAIN_ANALYSIS,
        QueryType.EVENT_EXPLANATION,
        QueryType.TIMING_SEARCH,
        QueryType.DECISION_SUPPORT,
    )
    sinsal_mods: list[LlmSinsalModifier] = []
    # 신살 기간 채널 색채(Phase B-2, §10-2) — 후보 period 별 한글 노트(발생 가능성 미반영).
    # 토큰 초과 시 serialize_with_guard Tier0 가 캐시 prefix보다 먼저 제거(보조 우선 트림).
    _channel_notes: dict[int, str] = {}
    if _sinsal_eligible:
        _domain = str(intent.domains[0]) if intent.domains else "general"
        _natal_mods = derive_natal_sinsal_modifiers(result, _domain, reference_date=today)
        sinsal_mods = select_llm_sinsal_modifiers(_natal_mods)
        if _sinsal_cfg.SINSAL_CHANNEL_APPLY_ENABLED:
            _rows = apply_sinsal_channel_shadow(result, selected, ganji, domain=_domain)
            for idx, r in enumerate(_rows):
                _note = channel_note_ko(
                    r["favorability_delta"],
                    r["risk_delta"],
                    r["mitigation_delta"],
                    r.get("texture_tags", []),
                )
                if _note:
                    _channel_notes[idx] = _note
    # natal 신살은 도메인 레벨(후보 무관 동일) → 상위 N개 후보에만 부착해 토큰 중복을 막는다.
    _max_cand = _sinsal_cfg.SINSAL_PAYLOAD_MAX_CANDIDATES

    _domain_key = intent.domain.value if intent.domain is not Domain.GENERAL else None
    # 직장 강의 문구(겁재 천간·편인 휴직)는 같은 운 간지의 첫 후보에만 — 같은 달 후보 수만큼
    # 반복되던 토큰 낭비 교정(2026-10-30, 점검 잔여 항목).
    _lecture_seen: set[str] = set()
    llm_candidates: list[LlmEventCandidate] = []
    for i, c in enumerate(selected):
        _gj = ganji.get(c.period, "")
        _first_for_ganji = _gj not in _lecture_seen
        _lecture_seen.add(_gj)
        llm_candidates.append(_to_llm_candidate(
            c,
            ganji,
            dw_by_year,
            day_master,
            fav_map,
            result,
            sinsal_mods if i < _max_cand else None,
            _channel_notes.get(i, "") if i < _max_cand else "",
            domain=_domain_key,
            # 직업 질문은 말미 [직장 운 결] 블록이 간지당 1회 담당 — note 에는 붙이지 않는다.
            career_lecture=_first_for_ganji and _domain_key != "career",
            peers=candidates,
        ))
    # 총운형 반복 신호 노트(2026-07-14) — 클러스터 대표에 보조 기간·반복 횟수 병기.
    for _ri, _rnote in recurrence_notes.items():
        if 0 <= _ri < len(llm_candidates):
            llm_candidates[_ri].recurrence_note = _rnote
    # Scoring 1c-α rank guard 는 payload 조립 후(_apply_rank_guards)에서 토큰 헤드룸 가드와 함께
    # 적용한다 — 본문을 절단하지 않도록(spec §14-9). 여기서는 본문만 만든다.
    out_candidates = [
        _to_llm_candidate(c, ganji, dw_by_year, day_master, fav_map, result, peers=candidates)
        for c in out_of_range
    ]
    selected_keys = {c.event_key for c in [*selected, *out_of_range]}
    # 근거 경로(v2.2.1) — 이 사용자·이 시점의 **인스턴스 경로**(스코어러 산출)를 우선하고,
    # 정적 그래프 경로는 인스턴스 경로가 없는 이벤트의 폴백으로만 쓴다.
    instance_paths: dict[EventKey, list[list[str]]] = {}
    for c in selected:
        path = scorer.readable_path(c)
        if path and path not in instance_paths.setdefault(c.event_key, []):
            instance_paths[c.event_key].append(path)
    # 그래프의 정적 층(반대 근거·해석 힌트)은 싣지 않는다(2026-12-03) — 사건 키만 보고 고른 구
    # 규칙 메모라 누구에게나 같고, 이 명식에서 성립하지 않은 조건이 근거 자리에 나란히 실렸다
    # (doc/v2_2/REVIEW_EVENT_GRAPH_AUDIT_20261203.md §2). 대신 명식 층 — 이 사건으로 이어진 구조
    # 가운데 이 명식에서 성립했거나 고른 후보 기간에 달라지는 것 — 을 싣는다.
    event_periods: dict[EventKey, list[str]] = {}
    # 기간은 질문 창 안에서 고른 후보의 것만 쓴다 — 창 밖 참고 후보(out_of_range)의 해를 넣으면
    # 지난 대운·지난 해의 변동이 이 사건의 근거로 실린다(2026-12-03 dry-run 실측).
    for c in selected:
        event_periods.setdefault(c.event_key, []).append(c.period)
    evidence = []
    for b in bundles:
        if b.event_key not in selected_keys:
            continue
        paths = instance_paths.get(b.event_key) or [
            p.readable for p in b.paths[:MAX_PATHS_PER_EVENT]
        ]
        evidence.append(
            LlmEvidence(
                event_key=b.event_key,
                readable_paths=paths[:MAX_PATHS_PER_EVENT],
                structure_links=render_structure_links(
                    b.structure_links, event_periods.get(b.event_key, []),
                ),
            )
        )
    prohibited = list(_BASE_PROHIBITED)
    for b in bundles:
        if b.event_key in selected_keys:
            prohibited += [p for p in b.prohibitions if p not in prohibited]

    limit = CALL_LIMITS[call_type]
    # 구조 패턴(질문 가변 suffix) — 전체 감지 후 질문 도메인 우선 상위 N 선별(내부/노출 분리).
    _domain_keys = _pattern_domain_keys(intent)
    selected_patterns = select_llm_patterns(
        detect_structure_patterns(result), domains=_domain_keys or None
    )
    # 능동 제안(docs/15 Phase C) — 실질 풀이 질문에서만 도메인 우선 top-2 노출.
    # 용어교육·피드백·감정지원·범위외에는 미노출(제안이 소음이 되는 유형).
    # domains(복수)가 비고 domain(단수)만 채워지는 파서 경로가 있어 둘을 합친다.
    _suggestion_domains = sorted({str(d) for d in intent.domains} | {str(intent.domain)})
    selected_suggestions = (
        select_direction_suggestions(
            detect_direction_suggestions(result), domains=_suggestion_domains
        )
        if intent.query_type not in _NO_SUGGESTION_QUERY_TYPES
        else []
    )

    # 12신살 방위 활용(docs/18) — 방향 질문이면 그 목적(수동), 아니면 도메인 트리거로 최대 2목적
    # (능동). 능동 미노출 유형(용어교육·피드백·범위외·비교)은 detect_purposes_for_intent 가
    # 빈 목록으로 걸러낸다 — 감정지원(Q13)은 상담·명상 방향을 능동 제안해야 하므로(docs/18 §5-1)
    # 여기서 _NO_SUGGESTION_QUERY_TYPES 로 다시 막지 않는다(2026-09-20 리뷰 수정).
    # 삼재는 오늘~+2년 + 질문 창 연도 중 삼재 해만(무소음). 둘 다 서술 전용(점수 무관).
    _dir_purposes, _dir_proactive = _direction_purposes(intent)
    _sinsal_direction = build_sinsal_direction_block(
        result, _dir_purposes, living_room_facing=living_room_facing,
        proactive=_dir_proactive, asked_direction=intent.direction_asked,
    )
    # 피할 방향 중첩 판정(docs/19 §4) — 기준 연도 = 질문 시점 연도, 없으면 오늘 연도. 사전 등급
    # 위에 verdict(STRONG_AVOID/BEST_USE 근거)만 얹는다(점수 불변).
    if _sinsal_direction is not None and today is not None:
        _sinsal_direction = annotate_avoidance(
            _sinsal_direction, result, _avoidance_year(intent, today), candidates,
        )
    _samjae_lines = (
        format_samjae_lines(
            result, _samjae_years(intent, today),
            current_year=_sewoon_year(today),
            candidates=candidates,  # 사건 방향·영역 등급(복/평/악) 합성용 — 점수 불변
            asked=intent.samjae_question,
        )
        if today is not None and (
            intent.query_type not in _NO_SAMJAE_QUERY_TYPES
            # 삼재를 직접 물은 개운형('올해 삼재인데 뭘 조심해야 하나요') — 삼재 여부 재료가 없으면
            # LLM 이 스스로 판단하게 된다(2026-12-03 검수).
            or (intent.samjae_question and intent.query_type is QueryType.REMEDY)
        )
        else []
    )

    # 세운 12신살 결(docs/18 §9, 2026-11-21) — 연 총운은 전체(장면·대비 포함), 연 단위 사건 질문은
    # 결·태도만(compact). 삼재와 같은 질문 유형 가드. 서술 전용(점수·판정 불변).
    _year_sinsal_lines = (
        format_year_sinsal_lines(
            result, _year_sinsal_years(intent, period_fortune),
            current_year=_sewoon_year(today),  # 입춘 기준 — 삼재와 같은 기준(2026-12-03)
            compact=period_fortune is None,
        )
        if period_v2_config.YEAR_SINSAL_FLOW_ENABLED
        and intent.query_type not in _NO_SAMJAE_QUERY_TYPES
        else []
    )

    _folk_lines = _folk_taboo_lines(intent, user_question, today)
    # 입춘 경계(2026-11-21) — 질문 창이 양력 2월을 짧게 짚으면 입춘 전후 세운·월운을 모두 싣는다.
    _ipchun_lines = format_ipchun_lines(
        detect_ipchun_boundary(intent.time_range), str(day_master or ""), fav_map
    )
    # 시주 미상으로 용희신이 미확정이면 용신 기반 처방(색·방향)을 싣지 않는다 — 사용자가 검증으로
    # 확정한 용신(favorability_confirmed)이 있을 때만 예외(2026-10-06 데굴님 원칙: 불완전 정보는
    # 확정이 아니므로 풀이에 적극 활용하지 않는다).
    _ug_unconfirmed = (
        result.hour_unknown is not None
        and result.hour_unknown.is_unconfirmed("useful_gods")
        and not favorability_confirmed
    )
    # 오행 보완 색 첨언(2026-10-01 데굴님 승인) — 색 질문 턴에만. 엔진이 역할별 색 후보·톤을 모두
    # 제시해 LLM의 상생 연쇄 확장(기신 木 색을 '화를 생하니 좋다'로 추천)을 막는다. 라우팅 불변.
    _yongsin_color = (
        build_yongsin_color_note(
            favorability if favorability is not None else favorability_map(result),
            intent.colors_asked, confirmed=favorability_confirmed,
        )
        if intent.color_question and not _ug_unconfirmed
        else None
    )
    # 오행 보완 음식 첨언(2026-10-28 데굴님 승인) — 음식·끼니 질문 턴에만. 색과 같은 모델: 엔진이
    # 역할별 五味·식재료·끼니 예시를 모두 제시하고 LLM 은 표 밖 후보를 만들지 않는다.
    _yongsin_food = (
        build_yongsin_food_note(
            favorability if favorability is not None else favorability_map(result),
            intent.foods_asked, confirmed=favorability_confirmed,
        )
        if intent.food_question and not _ug_unconfirmed
        else None
    )
    # 오행 보완 방향 첨언(2026-09-22 데굴님 승인) — 사용자가 직접 방향을 물은 턴(수동 블록)에만.
    # 12신살 활용 방향과 별개 층(docs/18 §1-5 분리 병기), 합산 금지. 능동·택일·이사 경로 미노출.
    # 시점 보정(2026-12-10) — 기준일 운에 용·희신 오행이 겹쳐 들어와 있으면 그 방위를 뒤로 둔다.
    # 오래 두는 자리는 대운·세운, 그때그때 움직임은 세운·월운(기준일이 없으면 보정 없음).
    _direction_fav = favorability if favorability is not None else favorability_map(result)
    _dir_placement, _dir_moment = _direction_luck_adjusts(result, today, _direction_fav)
    _yongsin_direction = (
        build_yongsin_direction_note(
            _direction_fav, intent.direction_asked, confirmed=favorability_confirmed,
            placement=_dir_placement, moment=_dir_moment,
        )
        if _sinsal_direction is not None and not _sinsal_direction.proactive
        and not _ug_unconfirmed
        # 이사 방향은 택일 경로가 용희기구한 8방위 적합도(direction_fit)를 이미 싣는다 — 같은 답에
        # 오행 방위 결론이 둘이 되지 않게 제외(택일·이사 미변경 원칙).
        and date_selection is None
        and intent.direction_purpose != "relocation"
        and intent.domain is not Domain.RELOCATION
        else None
    )

    # 묻는 쪽 줄(2027-01-01) — 기간 구성(후보 블록 앞)과 답 구성 지시·추천 시기(말미).
    _side_lines: list[str] = []
    _side_directives: list[str] = []
    if _side != SIDE_NONE and _side_comp is not None and not (
        # 진입 사건의 '언제' 질문은 [진입 시기 두 칸]이 맡는다. 총운 조망의 '전체'는 월별 요약이
        # 달별 성격을 이미 싣는다(여러 영역이 섞인 달을 한쪽으로 세지 않는다).
        (_side == SIDE_EVENT_TIMING and _side_entry) or (overview_mode and _side == SIDE_OVERALL)
    ):
        _side_event = event_ko(_side_scope[0]) if len(_side_scope) == 1 else ""
        _side_lines.append(composition_line(_side_comp, _side_event, burden=_side_burden))
        _want_side = {SIDE_FAVORABLE: POS, SIDE_UNFAVORABLE: NEG}.get(_side)
        _directive = side_directive(
            _side, _side_comp, burden=_side_burden,
            has_asked_side=_want_side is None
            or any(_side_of(c) == _want_side for c in _side_ranked),
        )
        if _directive:
            _side_directives.append(_directive)
        if _side == SIDE_EVENT_TIMING and not _side_burden:
            _rec = recommend_line(_side_ranked, ganji, _side_of)
            if _rec:
                _side_directives.append(_rec)

    payload = LlmInput(
        user_question=user_question,
        resolved_intent=intent,
        asked_side="" if _side == SIDE_NONE else _side,
        side_lines=_side_lines,
        side_directives=_side_directives,
        birth_chart_summary=build_birth_summary(result),
        chart_interpretation=build_chart_interpretation(result),
        calendar_context=build_calendar_context(result, selected, intent),
        event_candidates=llm_candidates,
        family_candidates=family_extra,
        entry_window_candidates=entry_window,
        period_other_signals=period_other,
        out_of_range_candidates=out_candidates,
        overview_dropped_notables=overview_dropped,
        overview_mode=overview_mode,
        # 택일(DATE_RECOMMENDATION)·날짜표가 있는 답에는 '신호 없음' 면책을 넣지 않는다 —
        # 택일 표가 곧 답이라 "뚜렷한 신호가 없습니다"와 날짜 추천이 한 답에서 모순되던 결함
        # 수정(2026-06-16). 사건 점수 공집합은 택일 질의에 무관(길흉이 아니라 실행일을 묻는다).
        no_candidates_in_period=(
            bool(period_start or period_end)
            and not llm_candidates
            and date_selection is None
            and intent.query_type is not QueryType.DATE_RECOMMENDATION
            # 음식·끼니 질문의 오행 생활화 턴(2026-10-28)도 사건 점수 공집합이 답과 무관하다 —
            # 메뉴 추천 답이 '뚜렷한 신호가 없습니다'로 시작하는 모순 차단(택일과 같은 이유).
            and not (
                (_yongsin_food is not None or intent.activity_question)
                and intent.query_type is QueryType.REMEDY
            )
        ),
        reference=(
            build_reference_frame(today, intent, result, current_month_label, current_month_detail)
            if today
            else None
        ),
        structural_context=structural_context or [],
        profile_facts=profile_facts or [],
        subject_blocks=subject_blocks or [],
        relationship_context=relationship_context,
        detected_patterns=selected_patterns,
        direction_suggestions=selected_suggestions,
        sinsal_direction=_sinsal_direction,
        samjae_context=_samjae_lines,
        year_sinsal_context=_year_sinsal_lines,
        folk_taboo_context=_folk_lines,
        ipchun_context=_ipchun_lines,
        yongsin_direction=_yongsin_direction,
        yongsin_color=_yongsin_color,
        yongsin_food=_yongsin_food,
        is_followup_turn=is_followup_turn,
        prior_claims=prior_claims or [],
        prior_statements=prior_statements or [],
        monthly_overview=monthly_overview or [],
        period_fortune=period_fortune,
        extra_period_fortunes=list(extra_period_fortunes or []),
        date_selection=date_selection,
        evidence=evidence,
        style_rules=LlmStyleRules(
            prohibited=prohibited,
            tone_guide=_TONE_GUIDE,
            llm_instruction=(
                _BASE_INSTRUCTION
                + _PERIOD_FORTUNE_INSTRUCTION.get(period_fortune.fortune_type, "")
                # 계층형 grounding이 실렸을 때만 공통 계층 규칙을 덧붙인다
                # (일·월·연·M15 공용 SSOT — 대상 표현만 블록에서 치환된다).
                + (_PERIOD_HIERARCHY_INSTRUCTION
                   if period_fortune.hierarchy_lines
                   or any(x.hierarchy_lines for x in (extra_period_fortunes or [])) else "")
                + (_LUCK_SINSAL_INSTRUCTION
                   if period_fortune.sinsal_lines
                   or any(x.sinsal_lines for x in (extra_period_fortunes or [])) else "")
                if period_fortune is not None
                else _BASE_INSTRUCTION
            ) + (_TONE_LAYER_INSTRUCTION if any(c.stage_note for c in llm_candidates) else ""),
        ),
        budget=LlmBudget(
            max_input_tokens=limit.max_input_tokens,
            max_output_chars=limit.max_output_chars or limit.max_output_tokens,
        ),
    )
    # CDS-P1a — 후보에 기간 내 상대 순위 복사(월별 표 competition rank). 표현 전용.
    _rank_rows = {
        r.period: r for r in payload.monthly_overview if r.period_rank is not None
    }
    for _c in (*payload.event_candidates, *payload.out_of_range_candidates):
        _row = _rank_rows.get(_c.period)
        if _row is not None:
            _c.period_rank = _row.period_rank
            _c.period_rank_tied = _row.period_rank_tied
            _c.period_rank_population = _row.period_rank_population
    _apply_rank_guards(payload, result, selected, ganji, intent, call_type, reserved_tokens)
    # 시주 미상·용희신 미확정 — 후보 극성(길흉)을 '보류'로 바꿔 LLM 이 길흉을 단정하지 못하게 한다.
    # 점수·선별은 그대로다(엔진 내부 판정 불변 — LLM 입력 계층의 노출 제한).
    if _ug_unconfirmed:
        for _c in (
            *payload.event_candidates, *payload.family_candidates,
            *payload.out_of_range_candidates,
        ):
            _c.polarity = "unconfirmed"
    return payload


def _apply_rank_guards(
    payload: LlmInput,
    result: ManseV2Result,
    selected: list[EventCandidate],
    ganji: dict[str, str],
    intent: IntentJson,
    call_type: str,
    reserved_tokens: int | None,
) -> None:
    """Scoring 1c-α rank guard 태그 — **본문 우선·토큰 헤드룸 가드**(spec §14-9).

    payload 조립 후 적용. 태그가 토큰예산을 넘겨 본문(event_candidates/evidence/excerpts) 재축소를
    유발하지 않도록, 본문 토큰을 측정해 헤드룸 내에서 phrase 실토큰을 순차 차감하며 부착한다
    (부족 시 미부착·max_guards 동적 3→1→0). **순위·.score·reduce 불변·career 한정·APPLY off →
    무동작(byte-identical).**
    """
    import saju_manse_analysis.yongsin.operational_role_config as _sc

    from .scoring_operational import guard_caution_phrase, operational_rank_guards

    guards = operational_rank_guards(result, selected, ganji, domain=str(intent.domain.value))
    if not guards:
        return
    reserve = (
        reserved_tokens if reserved_tokens is not None else _sc.SCORING_OPERATIONAL_HEADROOM_RESERVE
    )
    base = estimate_tokens(serialize_llm_input(payload))  # 태그 없는 본문 토큰
    remaining = CALL_LIMITS[call_type].max_input_tokens - base - reserve
    max_guards = _sc.SCORING_OPERATIONAL_APPLY_COEF["max_guards"]
    attached = 0
    for idx, reason_key in guards:  # 감점 큰 순(정렬됨)
        if attached >= max_guards:
            break
        cand = payload.event_candidates[idx]
        # 중복 지시문 억제 판정은 사용자에게 보이는 caution 전체 기준(뉘앙스+검토월).
        visible_caution = " ".join(
            t for t in (cand.caution_note, _REVIEW_MONTH_NOTE if cand.review_month else "") if t
        )
        phrase = guard_caution_phrase(reason_key, visible_caution)
        cost = estimate_tokens(phrase) + 2  # 구분 공백 여유
        if remaining >= cost:  # 본문 우선 — 헤드룸 부족 시 skip(미부착)
            # P0-2: caution_note concat 대신 전용 필드 — 렌더는 '해석 주의:' 별도 줄.
            cand.operational_caution = (
                f"{cand.operational_caution} {phrase}".strip()
                if cand.operational_caution else phrase
            )
            remaining -= cost
            attached += 1


def serialize_chart_prefix(summary: BirthChartSummary, ci: ChartInterpretation | None) -> list[str]:
    """고정 prefix([원국·명식 구조]+[명식 해석 자료]) 직렬화 — 대화·보고서 공용.

    사용자별로 바이트 단위 동일해야 한다(provider 캐시 조건) — 가변 값 삽입 금지.
    """
    ug = summary.useful_gods
    pillar_txt = " ".join(f"{k}:{v}" for k, v in summary.pillars.items())
    if summary.hour_unknown and "hour" not in summary.pillars:
        pillar_txt += " hour:미상(산출 불가)"
    if summary.hour_unknown and "day_master" in summary.hour_unknown_items:
        pillar_txt += " · 일간 미확정(경계 당일 — 시각에 따라 일주가 갈림)"
    ug_unconfirmed = summary.hour_unknown and "useful_gods" in summary.hour_unknown_items
    lines: list[str] = [
        "[원국·명식 구조 — 엔진 확정값"
        + (" · 시주 미상: 3기둥 기준, '미확정' 표기 항목은 확정값 아님"
           if summary.hour_unknown else "")
        + "]",
        # 2행: 주인공 성별 + 육친 기준(2026-11-07) — 모든 섹션·채팅 턴이 남=재성 아내·관성 자녀 /
        # 여=관성 남편·식상 자녀를 같은 줄로 받는다(F-06b 한 곳의 가드만으로는 F-03 십성 육친이
        # 성별 없이 서술되던 결함). 사용자별 상수라 prefix 캐시 조건을 깨지 않는다.
        gender_kin_line(summary.gender),
        f"일간 {summary.day_master} · 명식 {pillar_txt}"
        + f" · 공망 {''.join(summary.void_branches) or '없음'}"
        + (
            " · 확장 공망(사실): " + " / ".join(summary.gongmang_facts)
            if summary.gongmang_facts else ""
        )
        + f" · 강약 {summary.strength}",
        # 용희기구한 5역할 전부(항목 8) — 희신/구신/한신 질문에도 답할 수 있게.
        (
            "용신·희신·기신·구신·한신: 미확정(시주 미상 — 12시진 후보에 따라 달라짐. 길흉 판정·"
            "보완 색·방향·오행 처방에 쓰지 말 것)"
            if ug_unconfirmed else
            f"용신 {','.join(ug.yongsin) or '미정'} · 희신 {','.join(ug.heesin) or '없음'} · "
            f"기신 {','.join(ug.gisin) or '미정'} · 구신 {','.join(ug.gusin) or '없음'} · "
            f"한신 {','.join(ug.hansin) or '없음'}"
        ),
    ]
    if summary.geokguk:
        lines.append(f"격국: {summary.geokguk}")  # 항목 9
        # 병·약한 요인·참고 줄(2026-12-29) — 사용자별 상수라 prefix 캐시 조건을 깨지 않는다.
        lines.extend(summary.geokguk_factors)
    # 공망 상태(2026-10-23 P1) — 원국 공망 자리의 글자·궁위·십성·강도(자왕). 서술 전용, 고정 prefix.
    # 2026-12-31: 자리 줄에 공망 글자의 역할을 함께 싣는다(용희신 미확정이면 역할 없이 종전 줄).
    _void_roles = {} if ug_unconfirmed else {
        el: role
        for role, els in (
            ("용신", ug.yongsin), ("희신", ug.heesin), ("기신", ug.gisin), ("구신", ug.gusin),
            ("한신", ug.hansin),
        )
        for el in els
    }
    lines.extend(natal_slot_lines(
        summary.pillars, summary.day_master, summary.void_branches, _void_roles,
    ))
    if summary.hour_unknown_note:
        lines.append("[시주 미상 — 확정 제외·해석 제한] " + summary.hour_unknown_note)
    # 표면 부족 오행의 지장간 잠복 — '존재'와 '작동'을 구분해 잠재·조건부로만 서술
    # (2026-07-03 데굴님 확정 원리: 천간 투출=실제 작동선 / 지장간=숨은 연결선).
    if summary.hidden_latents:
        lines.append(
            "[표면 부족 오행의 잠재 신호 — 지장간] "
            + " / ".join(summary.hidden_latents)
            + " — '완전 부재'가 아니라 숨은 형태로 존재한다. 지장간에만 있는 오행은 "
            "'존재'와 '작동'이 다르다: 천간에 드러난 오행과 동급으로 서술하지 말고 "
            "잠재·조건부로만 다루며, 운에서 같은 오행·천간이 오거나 그 지지가 합·충으로 "
            "자극될 때 살아나는 결로 설명할 것(충 자극 활성은 안정보다 사건화·변동 동반)."
            # 기간 판정은 엔진 블록만(2026-11-10) — 일반 조건문을 특정 시기로 합성하지 않게 한다.
            + NATAL_LATENT_PERIOD_RULE
        )
    if summary.flow_note:
        lines.append(
            f"[오행 유통] {summary.flow_note} — 표면에 부족한 오행이 있어도 지장간 통로로 "
            "상생 순환이 이어져 완전히 끊긴 구조는 아니다. 신강약 판정은 그대로 두고"
            "(신강으로 뒤집지 말 것), 스스로 강하게 밀어붙이는 결이라기보다 운·환경 자극을 "
            "받으면 숨은 오행이 작동해 적응력·회복력이 살아나는 구조로 풀 것."
        )
    if ci is not None:
        for pd in ci.pillar_details:
            line = (
                f"{pd.palace_ko} {pd.ganji} · 천간 {pd.stem_ten_god} · "
                f"지지 {pd.branch_ten_god} · 운성 {pd.twelve_stage}"
            )
            if pd.palace_role:
                line += f" · 궁성: {pd.palace_role}"
            if pd.palace_scope:
                line += f" · 인연 범위(보조): {pd.palace_scope}"
            if pd.sinsal:
                line += f" · 신살(보조): {','.join(pd.sinsal)}"
            lines.append(line)
        if any(pd.palace_scope for pd in ci.pillar_details):
            lines.append(PALACE_SCOPE_RULE)
        # 삶의 자리(2026-12-10) — 네 자리를 '내가 고른 정도'로 읽는 범례. 명식에 있는 기둥만 싣는다
        # (출생시간 미상이면 시주 없음).
        if period_v2_config.PALACE_LIFE_SCOPE_ENABLED:
            _have = {pd.palace_ko for pd in ci.pillar_details}
            _keys = tuple(k for k in PALACE_KEYS if PALACE_TABLE[k].pillar_ko in _have)
            if _keys:
                lines.append(f"궁위별 삶의 자리(보조): {palace_life_legend(_keys)}")
                lines.append(PALACE_LIFE_RULE)
        # 천간의 뿌리(2026-12-31) — 연간·월간·시간이 지지에 뿌리를 두는지(엔진 판정 + 읽는 법).
        if period_v2_config.STEM_ROOT_NOTE_ENABLED and ci.stem_root_lines:
            lines += ci.stem_root_lines
        if ci.natal_relations:
            lines.append("원국 관계: " + " / ".join(ci.natal_relations))
            # 떨어진 관계 표기가 실렸을 때만 읽는 법을 붙인다(표기 없으면 기존 바이트 불변).
            if has_relation_gap_mark(ci.natal_relations):
                lines.append(RELATION_GAP_RULE)
            if any(WEAK_HALF_MARK in ln for ln in ci.natal_relations):
                lines.append(WEAK_HALF_RULE)
        if ci.hap_modes:
            # 합 작용 모드·신뢰도는 엔진 판정 — 단정 말고 신뢰도(확정/조건부/불성)대로 서술하고,
            # 합거된 십성은 그 기간 기능이 약화/전환됨을 반영(HAP_INTERACTION_SPEC).
            lines.append("합 작용(원국): " + " / ".join(ci.hap_modes))
        if ci.ilju_text or ci.excerpts:
            lines += ["", "[명식 해석 자료 — 의미 서술의 근거(점수·판정 변경 금지)]"]
            if ci.ilju_text:
                lines.append(ci.ilju_text)
                lines.append(ILJU_WEALTH_USE_RULE)
            scene_rule_added = False
            for ex in ci.excerpts:
                # 생활 장면 발췌 앞에는 사용 규칙을 한 번 싣는다(2026-11-28).
                if ex.kind == SCENE_KIND and not scene_rule_added:
                    lines.append(SCENE_VOCAB_USE_RULE)
                    scene_rule_added = True
                lines.append(f"{ex.key}: {ex.text}")
        _append_operational_summary(lines, ci.yongsin_operational_summary)
    return lines


def _append_structure_patterns(lines: list[str], patterns: list[DetectedPattern]) -> None:
    """구조 패턴 설명 태그 블록(질문 가변 suffix = 토큰 가드 후순위 절삭 대상).

    질문 도메인 우선 선별(select_llm_patterns(domains=...))된 상위 N. llm_tag 는 구조 라벨
    설명일 뿐 사건·길흉 확정이 아니다(domain_hints 는 후보). 빈 목록이면 생략.
    """
    if not patterns:
        return
    if period_v2_config.RELATION_TERMS_V2_ENABLED:
        # 4단 서술(2026-09-18 전문가 참고 기준): 작용→영향 영역→가능한 양상→성립 조건 순으로
        # 읽게 해 '쟁합이 있으니 돈을 빼앗긴다'류의 사건 확정을 구조적으로 막는다. 사전 필드
        # (llm_tag·domain_hints·polarity_mode·evidence)만 재배열하며 새 명리 규칙은 없다.
        lines += [
            "",
            "[구조 패턴 — 작용→영향 영역→가능한 양상→성립 조건 순으로 읽을 것. 구조 라벨일 뿐 "
            "사건·길흉 확정이 아니며, 영역은 후보·양상은 조건부다]",
        ]
        for p in patterns:
            lines.append(_pattern_four_stage_line(p))
        _append_chain_note_legend(lines, patterns)
        _append_leg_position_rule(lines, patterns)
        return
    lines += ["", "[구조 패턴 — 의미 설명 태그(구조 라벨일 뿐, 사건·길흉 확정 아님·도메인은 후보)]"]
    for p in patterns:
        lines.append(p.llm_line)  # llm_tag + 별칭 병기(F6, 별칭 없으면 바이트 동일)
    _append_chain_note_legend(lines, patterns)
    _append_leg_position_rule(lines, patterns)


def _append_leg_position_rule(lines: list[str], patterns: list[DetectedPattern]) -> None:
    """구조 줄의 '[자리: …]' 표기를 읽는 법 한 줄(2026-12-29 인접 점검 3단계).

    실린 패턴에 자리 표기가 하나도 없으면 아무것도 붙이지 않는다(기존 블록 바이트 불변).
    """
    if any(p.position_note for p in patterns):
        lines.append(LEG_POSITION_RULE)


def _append_chain_note_legend(lines: list[str], patterns: list[DetectedPattern]) -> None:
    """사슬 구조의 '[이 명식: 金 식상 → 水 재성 — …]' 표기를 읽는 법 한 줄(2026-12-24).

    실린 패턴에 사슬 표기가 하나도 없으면 아무것도 붙이지 않는다(기존 블록 바이트 불변).
    """
    legend = chain_note_legend(patterns)
    if legend:
        lines.append(legend)


_POLARITY_MODE_KO = {
    "favorable": "대체로 이롭게 작동하나 과다·운 손상 시 반전 가능",
    "unfavorable": "불리하게 작동하기 쉬우나 용기신·제어 장치에 따라 완화",
    "depends_on_yonggi_and_control": "용기신·제어 여부에 따라 유불리가 갈림(길흉 별도)",
    "context_only": "맥락 표지 — 길흉을 정하지 않음",
}


def _sewoon_line(y: SelectedYear) -> str:
    """세운 한 줄 — RELATION_TERMS_V2면 대운과 같은 간지일 때 세운병림 표지를 병기한다.

    세운병림(歲運並臨)은 같은 작용의 중첩·강조일 뿐 그 자체가 흉이 아니다(전문가 참고 기준
    2026-09-18). 표지 전용이며 점수는 불변.
    """
    mark = ""
    if period_v2_config.RELATION_TERMS_V2_ENABLED and y.ganji and y.ganji == y.daewoon:
        mark = " · 세운병림(대운과 같은 간지 — 같은 작용의 중첩·강조, 그 자체는 흉이 아님)"
    return f"세운 {y.year} {y.ganji} (대운 {y.daewoon} 내){mark} — 선별: {y.reason_selected}"


def _pattern_four_stage_line(p: DetectedPattern) -> str:
    """구조 패턴 1건 → '이름: [작용] … [영역] … [양상] … [성립 조건] …' 한 줄(별칭 병기)."""
    tag = p.llm_tag
    if tag.startswith(f"{p.name_ko}:"):
        tag = tag[len(p.name_ko) + 1:].strip()
    areas = "·".join(dict.fromkeys(event_ko(h) for h in p.domain_hints)) or "명시 영역 없음"
    mode = _POLARITY_MODE_KO.get(p.polarity_mode or "", "길흉 별도")
    conds = " · ".join(dict.fromkeys(p.evidence)) or "사전 성립 조건 없음"
    alias = f" [별칭: {'·'.join(p.aliases)}]" if p.aliases else ""
    chart = f" [이 명식: {p.chart_note}]" if p.chart_note else ""
    place = f" [자리: {p.position_note}]" if p.position_note else ""
    return (
        f"{p.name_ko}: [작용] {tag}{chart} [영역·후보] {areas} [양상] {mode} "
        f"[성립 조건] {conds}{alias}{place}"
    )


def _append_operational_summary(lines: list[str], s: YongsinOperationalSummary | None) -> None:
    """작동 역할 요약 compact 블록(원국 기준). None/구형이면 생략 — 깨지지 않음(Phase 5a)."""
    if s is None:
        return
    lines += ["", "[작동 역할 — 원국 기준, 정적 역할과 다를 수 있음(점수·판정 변경 금지)]"]
    yong = f"용신 {s.primary_yongsin}"
    if s.operability is not None:
        # 프리픽스에는 내부 key(no_transmit 등)가 아니라 한국어 압축 표현을 노출(토큰·가독성).
        why = "·".join(s.operability_factors_ko)
        yong += f" (작동성 {s.operability_level} {s.operability}{': ' + why if why else ''})"
    lines.append(yong)
    # 선정 근거(2026-10-01 D·C·B) — 턴마다 같은 문장. LLM이 명리 논리를 새로 짓지 않도록 고정 앵커.
    if s.heesin_element and s.heesin_function_ko:
        lines.append(f"희신 {s.heesin_element}: {s.heesin_function_ko}")
    if s.decision_problem and s.decision_path:
        lines.append(f"판정 경로: [{s.decision_problem}] → {s.decision_path}")
    if s.axis_conflict_ko:
        lines.append(f"축 충돌: {s.axis_conflict_ko}")
    if s.collateral:
        lines.append("부작용 주석: " + " / ".join(s.collateral))
    if s.main_support:
        lines.append("조후보조: " + " · ".join(s.main_support))
    if s.conditional:
        lines.append("조건부: " + " · ".join(s.conditional))
    if s.warnings:
        lines.append("주의: " + " / ".join(s.warnings))


def serialize_llm_input(payload: LlmInput) -> str:
    """계약 → LLM 프롬프트 본문(한국어 사실 서술 — docs/06 '좋은 입력 예' 형태).

    v2.2.1 2층 구조(docs/06): 고정 prefix([원국·명식 구조]+[명식 해석 자료] — 사용자별
    멀티턴 동일, provider 캐시 대상) → 동적 suffix([기준 시점] 이하 — 질문마다 변경).
    고정 prefix에는 날짜 등 가변 값을 넣지 않는다(캐시 무효화 방지).
    지시는 명령형으로, 데이터와 분리한다(표현 원칙 5).
    """
    lines: list[str] = serialize_chart_prefix(
        payload.birth_chart_summary,
        payload.chart_interpretation,
    )
    # MT 결혼 답변 콘텐츠(단계 라인·출력 가드)는 관계 도메인 질문에만 렌더(일반 질문 토큰 절약·
    # 의미 정합 — 일반 월간운에 결혼 가드 불필요). 점수·텔레메트리는 도메인 무관 그대로 동작.
    _intent = payload.resolved_intent
    _rel_focus = _intent.domain.value == "relationship" or "relationship" in {
        str(d) for d in _intent.domains
    }
    # 비연애 관계(부모·자식·친구·직장) pairwise 는 결혼 단계 라인·결혼 출력 가드를 싣지 않는다
    # (2026-10-14 데굴님 지적 — 어머니와의 관계 질문에 '결혼 답변 출력 가드'가 붙었다).
    if payload.relationship_context is not None and is_non_romantic_relation(
        payload.relationship_context.relation_type
    ):
        _rel_focus = False
    lines.append("")
    # ── 동적 suffix (질문마다 변경) ──────────────────────────────
    if payload.reference is not None:
        r = payload.reference
        lines += [
            "[기준 시점]",
            f"오늘: {r.today} · 올해: {r.this_year}년"
            + (f"({r.this_year_ganji})" if r.this_year_ganji else ""),
        ]
        if r.this_luck_month_detail:
            lines += [
                f"현재 절기월(진행 중): {r.this_luck_month_detail}",
                "※ 월운·후보의 'YYYY-MM'은 절기월 라벨(절입 시작 캘린더월 기준)이라 오늘 "
                "캘린더월과 다를 수 있다. 위 '현재 절기월'이 지금 진행 중인 달이며, 라벨 "
                "숫자만으로 과거/미래를 판단하지 말 것 — 진행 중인 달을 '다가오는' 미래로 "
                "서술하지 말 것.",
            ]
        lines += [
            (
                f"질문 기간: {r.question_period} — {r.question_period_note}"
                if r.question_period
                else r.question_period_note
            ),
            "",
        ]
    # 함께 보기(P2a pairwise) — 본인+동반자 대상별 명식을 분리 노출. 상대 명식을 본인과 섞지
    # 않도록 각 대상을 명시한다. 궁합 신호는 아래 [궁합 분석] 보조로 유지.
    if payload.subject_blocks:
        rc = payload.relationship_context
        lines.append("[함께 보기 — 대상별 명식(엔진 확정값)]")
        if rc is not None:
            rel = f" · 관계 {rc.relation_type}" if rc.relation_type else ""
            lines.append(f"조합: {rc.mode}{rel}")
        for sb in payload.subject_blocks:
            _rel = "본인" if sb.role == "self" else (sb.relation_to_user or "동반자")
            who = f"{sb.label}({_rel})"
            # primary(=본문 base)는 원국을 위 [원국·명식 구조]에서 이미 노출 → 참조로만.
            if sb.is_primary:
                cp = f" · 현재 {sb.current_period}" if sb.current_period else ""
                lines.append(f"· {who}: 위 [원국·명식 구조] 참조{cp}")
                continue
            cs = sb.chart
            pil = "/".join(
                cs.pillars[k] for k in ("year", "month", "day", "hour") if cs.pillars.get(k)
            )
            ug = cs.useful_gods
            roles = [
                f"{name} {''.join(vals)}"
                for name, vals in (("용신", ug.yongsin), ("희신", ug.heesin), ("기신", ug.gisin))
                if vals
            ]
            seg = [f"일간 {cs.day_master}", f"원국 {pil}"]
            if cs.strength:
                seg.append(f"신강약 {cs.strength}")
            if roles:
                seg.append(" · ".join(roles))
            if cs.geokguk:
                seg.append(f"격국 {cs.geokguk}")
            if sb.current_period:
                seg.append(f"현재 {sb.current_period}")
            lines.append(f"· {who}: " + " · ".join(seg))
            # 동순(同旬) 사실(2026-10-23) — 본인(primary) 일주와의 旬 일치 여부만.
            _xun = same_xun_line(
                payload.birth_chart_summary.pillars, cs.pillars, "본인", sb.label or "상대",
            )
            if _xun:
                lines.append("  " + _xun)
        lines.append(
            "※ 두 사람 각각의 명식으로 함께 풀되, 상대의 간지·용신을 본인 것과 섞지 말 것. "
            "궁합 신호는 아래 [궁합 분석](있으면) 보조로만 참조."
        )
        # P3a — 관계 관점(관계유형별 볼 영역 힌트 + 안전 가드). 점수·우열 아님(관점 제어 전용).
        if rc is not None and (rc.perspective_hints or rc.safety_guards):
            lines.append("[함께 보기 — 관계 관점]")
            if rc.relation_type:
                lines.append(f"관계 유형: {rc.relation_type}(추론 근거 {rc.relation_basis})")
            if rc.perspective_hints:
                lines.append(
                    "주로 살필 영역(관점 힌트 — 점수 아님): " + " · ".join(rc.perspective_hints)
                )
            for g in rc.safety_guards:
                lines.append(f"※ {g}")
        lines.append("")
    # 현재 달(기준 시점) — 절기 기준 당월(this_luck_month) 우선(양력 today[:7]은 절기 경계
    # 직전 한 달 어긋남). 진행 중 절기월 표시(#3)와 '지남' 마커(P6)에 공용으로 쓴다.
    cur_month = (
        (payload.reference.this_luck_month or payload.reference.today[:7])
        if payload.reference
        else ""
    )
    _cur_tag = " ← 현재 진행 중인 절기월(오늘 포함)"
    lines += [
        "[간지달력(압축)]",
    ]
    _bcs = payload.birth_chart_summary  # 공망 자극 접미(P1) 계산용 — 원국 기둥·공망 글자
    _dw_any_status = False
    _today_date: date_cls | None = None
    if payload.reference and payload.reference.today:
        try:
            _today_date = date_cls.fromisoformat(payload.reference.today[:10])
        except ValueError:
            _today_date = None
    for d in payload.calendar_context.daewoon:
        period = d.period.replace("~", "-")
        ages = d.age_range.replace("~", "-")
        jiao = f", 교운일 {d.jiao_date}" if d.jiao_date else ""
        _dtag = {
            "현재": " ← 현재 대운(오늘 포함, 엔진 판정)",
            "지남": " [지남]",
            "예정": " [예정]",
        }.get(d.status, "")
        _dw_any_status = _dw_any_status or bool(_dtag)
        # 현재 대운 판정(정수 나이 기준)과 정확한 교운일이 어긋나는 구간(최대 약 6개월) 표기
        # (2026-12-11) — 엔진 판정은 그대로 두고 넘어가는 중임만 덧붙인다.
        if _dtag and d.jiao_date and _today_date is not None:
            _dtag += jiao_transition_note(d.status, d.jiao_date, _today_date)
        _gm_dw = transit_suffix(transit_state(
            _bcs.pillars, _bcs.day_master, _bcs.void_branches, period, d.ganji, is_daewoon=True,
        ))
        # 배우자성 대운 통설 라벨(2026-11-07 결혼운 강의) — 남=재성·여=관성, 서술 전용.
        _ps_dw = partner_star_daewoon_tag(_bcs.day_master, d.ganji, _bcs.gender)
        # 그 대운의 지지가 일지(배우자 자리)를 충하면 읽는 법을 덧붙인다(2026-12-29 결혼 결정 안정
        # 창 — 통설 라벨만 실리던 공백). 기혼 프로필·일주 미확정 명식에는 붙이지 않는다.
        if (
            _ps_dw and period_v2_config.MARRIAGE_DECISION_WINDOW_ENABLED
            and payload.relationship_status != "married"
            and "day_master" not in _bcs.hour_unknown_items
        ):
            _ps_dw += daewoon_clash_tag_for((_bcs.pillars.get("day") or "")[1:2], d.ganji)
        lines.append(f"대운 {d.ganji} ({period}, {ages}{jiao}){_dtag}{_gm_dw}{_ps_dw}")
        # 대운 지지 공망 사실 줄은 **내지 않는다**(2026-10-25 데굴님 결정). 2026-10-19 에는 '현재
        # 대운
        # 壬辰의 지지 辰은 원국 공망 글자다'를 명시했으나, 2026-10-23 '대운 공망 무시' 원칙 뒤에도
        # "근거로 쓰지 말 것" 단서만 붙인 채 남아 LLM 이 그대로 "대운 辰 공망 → 결실 지연"으로 썼다
        # (실답 2026-10-25). 사실을 주면서 쓰지 말라는 구조라 제거한다. 10-19 의 원래 문제(공망 아닌
        # 글자를 공망으로 지목)는 생성 후 공망 지목 감사(gongmang_claim_audit)가 계속 막고, 대운
        # 공망
        # 영향 서술은 같은 감사의 대운 규칙이 지운다. 원국 공망 자리를 대운이 자극하는 사실은 위
        # `_gm_dw` 접미(공망 자극)로 계속 나간다 — 그것은 대운 공망이 아니라 원국 공망 활성이다.
    if _dw_any_status:
        lines.append(
            "※ 현재 대운·지남/예정 판정은 위 엔진 표기가 확정값이다 — 나이·연도 계산으로 "
            "재추정하지 말고 표기를 그대로 따를 것(지난 대운을 현재로, 현재 대운을 "
            "'시작될' 미래로 쓰지 말 것)."
        )
    for y in payload.calendar_context.selected_years:
        _gm_y = transit_suffix(transit_state(
            _bcs.pillars, _bcs.day_master, _bcs.void_branches, str(y.year), y.ganji,
        ))
        lines.append(_sewoon_line(y) + _gm_y)
    for m in payload.calendar_context.selected_months:
        _mtag = _cur_tag if cur_month and m.period == cur_month else ""
        _gm_m = transit_suffix(transit_state(
            _bcs.pillars, _bcs.day_master, _bcs.void_branches, m.period, m.ganji,
        ))
        lines.append(f"월운 {m.period} {m.ganji}{_mtag}{_gm_m}")
    for day in payload.calendar_context.selected_days:
        _gm_d = transit_suffix(transit_state(
            _bcs.pillars, _bcs.day_master, _bcs.void_branches, day.date, day.ganji,
        ))
        lines.append(f"일운 {day.date} {day.ganji}{_gm_d}")

    def candidate_line(c: LlmEventCandidate) -> str:
        # 점수 숫자·신호 건수는 내부 변수라 노출하지 않는다(항목 5) — 강도는 치환
        # 문장(tone_for_score)으로만 전달해 '100점=확정' 오인을 막는다.
        label = c.event_ko or event_ko(c.event_key)
        # 후보 기간이 현재 진행 중인 절기월이면 표시(#3) — 라벨(YYYY-MM)이 캘린더월과 어긋나
        # 진행 중인 달을 '다가오는' 미래로 오인하지 않게 한다.
        cur_tag = _cur_tag if cur_month and c.period == cur_month else ""
        return (
            f"{label} @ {c.period}({c.ganji}, 대운 {c.daewoon_context}){cur_tag} "
            f"— {tone_for_score(c.score)} · {c.direction or polarity_ko(c.polarity)}"
        )

    def process_type_legend_lines(cands: list[LlmEventCandidate]) -> list[str]:
        """사건 유형 줄이 하나라도 있으면 범례 1줄(플래그 OFF면 빈 목록이라 byte 불변).

        재물 입출 형태 줄이 있으면 그 범례도 함께(2026-11-07).
        """
        from .wealth_flow_forms import WEALTH_FORM_LEGEND

        out = [process_type_legend()] if any(c.process_types for c in cands) else []
        if any(c.wealth_form_notes for c in cands):
            out.append(WEALTH_FORM_LEGEND)
        return out

    _seen_love_notes: set[str] = set()  # 연애 운의 결 — 후보 간 같은 구절 반복 방지(2026-10-27)
    # 반복 구조 — 같은 기간 사실이라 후보 간 첫 출현만(2026-10-27).
    _seen_rep_notes: set[str] = set()

    def candidate_block(c: LlmEventCandidate, with_notes: bool = True) -> list[str]:
        block = [candidate_line(c)]
        if with_notes and c.favorability_ko:
            # 결과 유불리 — 발생 가능성(강도)과 분리된 길흉('강한 달=좋은 달'이 아님).
            block.append(f"  결과 유불리: {c.favorability_ko}(발생 가능성과 별개)")
        if with_notes and c.process_types:
            # 사건 어휘 층 — '어떤 종류의 문제/개선인가'(사건·손실 확정 아님).
            block.append("  사건 유형(엔진 분류): " + " / ".join(c.process_types))
        if with_notes and c.opportunity_notes:
            # P1 기회·호전 — 위험 신호의 긍정 대칭. 발현 형태는 가능성이며 성사 확정이 아니다.
            block.append(
                "  호전·기회 신호(엔진 판정 — 성사·당첨·확정 표현 금지): "
                + " / ".join(c.opportunity_notes)
            )
        if with_notes and c.hap_notes:
            # P1 합 작용(엔진 판정) — 흉신 묶임은 '완화'이지 '제거'가 아니다(전문가 취지).
            block.append(
                "  합 작용(엔진 판정 — 흉신 묶임은 부담 완화이지 제거가 아님): "
                + " / ".join(c.hap_notes)
            )
        if with_notes and c.period_rank and c.period_rank_population <= 1:
            # 단일 달 창(2026-10-23 실답 '11월은 어때?') — '1/1위'가 '가장 유력'으로 번역돼 직전
            # 12개월 답(다른 달이 성사 달)과 충돌했다. 상대 순위는 비교 대상이 있을 때만 뜻이 있다.
            block.append(SINGLE_PERIOD_RANK_NOTE)
        elif with_notes and c.period_rank:
            # CDS-P1a — 절대 강도(위 표현)와 상대 중요도를 분리 전달. 포화된 강도
            # 표현이 같아도 이 순위가 기간 내 실제 비중이다(판정 아님 — 서술 참고).
            _tied = " 공동" if c.period_rank_tied else ""
            block.append(
                f"  강도 맥락: 기간 내 상대 {c.period_rank}/{c.period_rank_population}위"
                f"{_tied} — 절대 강도 표현과 별개(표현이 같아도 상대 비중은 이 순위 기준. "
                "순위가 낮으면 '이 기간엔 비슷한 달이 여럿'으로, 절대 강도가 낮은데 1위면 "
                "'크진 않지만 기간 내에선 가장 두드러짐'으로 구분해 서술)"
            )
        if with_notes and c.signals_ko:
            block.append("  동반 신호: " + " / ".join(c.signals_ko))
        if with_notes and c.wealth_form_notes:
            # 재물 입출 형태(2026-11-07) — 방식의 통설 후보. 금액·종목·당첨 금지.
            block.append(
                "  재물 입출 형태(통설 후보 — 확정 아님): " + " / ".join(c.wealth_form_notes)
            )
        if with_notes and _rel_focus and c.marriage_stage:
            # 관계 단계(MT) — 결혼 확정이 아니라 단계로 표현. 관계 도메인 질문에만(토큰 절약).
            block.append(f"  관계 단계: {c.marriage_stage}(결혼 확정 아님)")
        if with_notes and _rel_focus and c.love_notes:
            # 연애 운 결(2026-10-27) — 그럴 수 있다는 경향. 이별·운명 단정 금지. 앞 후보에 이미 실린
            # 구절은 되풀이하지 않는다(같은 달 관계 변화·결혼 신호가 같은 간지라 구절이 같다).
            _fresh = [n for n in c.love_notes if n not in _seen_love_notes]
            _seen_love_notes.update(c.love_notes)
            if _fresh:
                _repeat = len(c.love_notes) - len(_fresh)
                block.append(
                    "  연애 운의 결(그럴 수 있다는 경향 — '반드시'·'운명'·'끝난다' 단정 금지): "
                    + " / ".join(_fresh)
                    + (f" (그 밖 {_repeat}개는 앞 후보와 같음)" if _repeat else "")
                )
            else:
                block.append("  연애 운의 결: 앞 후보와 같음")
        _rep_fresh = [n for n in c.repetition_notes if n not in _seen_rep_notes]
        if with_notes and _rep_fresh:
            # 반복 구조 활성화(2026-10-27) — 새 사건이 아니라 구조의 기간 활성화. 쌍마다 사건을
            # 세지 말 것. 같은 기간의 다른 후보에는 되풀이하지 않는다.
            _seen_rep_notes.update(_rep_fresh)
            block.append("  반복 구조(새 사건 아님): " + " / ".join(_rep_fresh))
        if with_notes and c.recurrence_note:
            # 총운형 집계 — 같은 계열 신호의 보조 기간·반복 횟수(대표만 남긴 것이 아님).
            block.append(f"  {c.recurrence_note}")
        if with_notes and c.incoming_note:
            block.append(f"  해석: {c.incoming_note}")
        if with_notes and c.domain_interaction:
            block.append(f"  교차 작용: {c.domain_interaction}")
        if with_notes and c.stage_note:
            # 표현 결(12운성 유입) — 흐름·결과 서술의 결(문체 전용, 점수·판정 무관).
            block.append(f"  결(12운성): {c.stage_note}")
        if with_notes and c.amhap_notes:
            # 운 암합 — 보조(물밑·비공식), 단독 결론 금지.
            block.append(
                "  운 암합(보조·물밑 — 숨은 연결·이해관계의 해석일 뿐, "
                "외도·배신의 직접 근거 아님): " + " / ".join(c.amhap_notes)
            )
        if with_notes and c.caution_note:
            # 유불리 주의 — 천간 흉신 시기는 발생해도 결실 불리(우호 단정 방지).
            # P0-2: 이 줄은 결실 뉘앙스 전용 — 검토월·operational guard는 아래 별도 줄
            # (과정·결과·해석층을 한 문자열로 뭉치지 않는다).
            block.append(f"  ⚠유불리: {c.caution_note}")
        if with_notes and c.review_month:
            # 검토월(G3 구조화) — 발생 강도와 별개로 계약 유지력이 낮은 시기.
            block.append(f"  검토월: {_REVIEW_MONTH_NOTE}")
        if with_notes and c.operational_caution:
            # 작동성 rank guard — 과한 긍정 차단 지시(불리 단정 아님). 문구가 자체
            # '[해석 주의]' 태그를 포함하므로 접두어를 더하지 않는다.
            block.append(f"  {c.operational_caution}")
        if with_notes and c.sinsal_modifiers:
            # 신살 보조 태그(Phase A-1) — 숫자 없는 한글 강도어·효과 태그만. 단독 근거 금지.
            tags = " / ".join(_sinsal_modifier_str(s) for s in c.sinsal_modifiers)
            block.append(f"  신살 보조: {tags}")
        if with_notes and c.layer_grounding is not None and c.layer_grounding.minor_layer_only:
            # D1-B — 후보별 기간 근거. 자격 판정이 아니라 **설명 범위 힌트**다.
            # 상위 지지 쪽 문장은 두지 않는다: 평가 스택에 대운·세운이 있다는 사실을
            # "이 후보를 대운·세운이 지지했다"로 확대하는 오독을 만들기 때문이다.
            # 후보별 provenance(P2-PROV)가 확보되기 전까지 minor-only 쪽만 서술한다.
            layers = " · ".join(
                _LAYER_KO.get(x, x) for x in c.layer_grounding.source_layers
            )
            block.append(
                f"  기간 근거: {layers}에서만 포착 · 대운·세운의 독립 근거 없음 "
                "→ 장기 변화·사건 성사로 단정하지 말고 단기 접촉·조정·마찰·확인 "
                "가능성으로 서술"
            )
        if with_notes and c.sinsal_channel_note:
            # 신살 기간 채널 색채(Phase B-2) — 발생 가능성 아님, 완충/리스크/질감 보조.
            block.append(f"  {c.sinsal_channel_note}")
        return block

    if payload.prior_claims:
        lines.append("")
        lines.append(
            "[이전 답변에서 이미 제시한 엔진 결과 — 아래 사실과 모순 금지: 같은 기간을 "
            "다른 사건·성격으로 뒤집지 말 것. 새 질문의 관점에서 재해석은 가능하나, "
            "이미 말한 시기 판정과 어긋나면 그 차이를 명시적으로 설명할 것]"
        )
        for cl in payload.prior_claims:
            lines.append(f"- {cl}")
    if payload.prior_statements:
        # 이전 발언 원문(2026-10-01) — 이의·선택지 확인 턴. 헤더는 assistant_commitments 모듈 소유.
        lines.append("")
        lines.append(PRIOR_STATEMENTS_HEADER)
        lines.extend(payload.prior_statements)
    # 총운 모드(2026-07-14 6차 — 데굴님 확정: 재생성 대신 무비용 입력 구조로 유도) —
    # 이벤트 후보·제외 강신호 블록을 월별 요약·유력 달 종합 '뒤'(최종 지시문 인접)로
    # 미룬다. 마지막 데이터 블록이 서술을 지배하는 경향을 역이용해, 월별 표(직업 신호
    # 밀집)가 후보 조망을 덮는 쏠림을 줄인다. 비총운 질문은 기존 위치 그대로.
    _cand_out: list[str] = [] if payload.overview_mode else lines
    # 이벤트 후보 섹션 — 내용이 있을 때만 출력(구조 질문 등 후보 미산출 시 빈 헤더 노출 방지).
    if (
        payload.event_candidates
        or payload.no_candidates_in_period
        or payload.major_candidates_gated_out
    ):
        _cand_out.append("")
        # 기간 구성(2027-01-01) — 후보 목록(상위 N개)을 읽기 전에 기간 전체의 유불리 구성을 먼저.
        _cand_out += payload.side_lines
        _cand_out.append(
            "[이벤트 후보 — 그 기간에 가능성이 상대적으로 높은 사건의 추측 신호. "
            "기간 전체를 대표하지 않음, 강도는 표현 그대로 인용. 점수·백분율 등 "
            "숫자 수치는 제공되지 않았다 — '98점'류 수치를 지어내 말하지 말 것]"
        )
        _cand_out += process_type_legend_lines(payload.event_candidates)
        if payload.no_candidates_in_period:
            _cand_out.append(
                (
                    "질문하신 사건 자체의 후보는 이 기간에 약하거나 없다 — 그 점을 정직하게 "
                    "밝히되, 아래 [같은 영역 다른 사건 후보]와 함께 첫 판정을 세울 것"
                    "(이 영역 전체를 '신호 없음'으로 쓰지 말 것)."
                    if payload.family_candidates
                    else "질문 기간 내 해당 도메인 후보 없음 — '해당 기간에는 뚜렷한 신호가 "
                    "없습니다'로 정직하게 안내할 것(추측 금지)."
                )
                + (
                    " 아래 [같은 기간 다른 영역 신호]도 있으니 기간 전체를 '조용하다'·'아무 일도 "
                    "없다'로 쓰지 말 것."
                    if payload.period_other_signals
                    else ""
                )
            )
        elif payload.major_candidates_gated_out:
            # ⚠ 위 문장과 반드시 구분한다. 신호가 없는 게 아니라 **주요 사건 자격**이
            # 없는 것이다. "이직운이 없습니다"·"아무 변화도 없습니다"로 쓰면 왜곡이다.
            _cand_out.append(
                "이 기간에는 대운·세운의 독립 근거를 가진 주요 사건 후보가 확인되지 "
                "않았다 — 단기(월·일운) 신호는 있으나 주요 사건으로 단정할 근거가 "
                "부족하다는 뜻이다. '운이 없다'·'아무 일도 없다'로 쓰지 말 것."
            )
        _n_cands = len(payload.event_candidates)
        for _ci, c in enumerate(payload.event_candidates, 1):
            _blk = candidate_block(c)
            if payload.overview_mode and _blk:
                # 순번 체크리스트화 — 누락 인지 강화(총운 한정).
                _blk[0] = f"후보 {_ci}/{_n_cands} · {_blk[0]}"
            _cand_out += _blk
        if payload.overview_mode and _n_cands:
            _cand_out.append(
                f"(총운 서술 체크리스트: 위 {_n_cands}개 후보 각각을 그 시기와 함께 "
                "최소 한 문장씩 답변에 포함할 것. 후보의 성격(갈등·마찰/손실·지출/압박·"
                "부담)은 그 사건을 겪는 과정·경험의 결이지 그 자체가 '결과 실패·불리'가 "
                "아니다 — 결과의 유불리는 '결과 유불리'·'⚠유불리' 줄이 따로 판정한다. "
                "두 축을 구분해 서술하되 어느 쪽도 완곡하게 뒤집거나 생략하지 말 것 — "
                "⚠ 표시가 있는 시기를 '긍정적'으로 요약하는 것은 금지)"
            )
        # 결혼 출력 가드(Step 3·4) — 관계 도메인 질문 + MT 단계가 있을 때만 코드 결정 지시문 주입.
        # risk 코드(충·쟁합·기신)면 관계 변화·갈등 가능성 병기 강제(Step 4 분기).
        # 결혼 출력 가드는 같은 영역 다른 사건 후보의 관계 단계도 본다(2026-10-27 재검토) —
        # 텔레메트리는 기존대로 질문 사건 후보만 센다.
        _mt_cands = [
            c for c in (*payload.event_candidates, *payload.family_candidates)
            if c.marriage_stage
        ]
        if _mt_cands:
            # 텔레메트리(debug-only·PII 없음·토큰 무관)는 도메인 무관 집계(오픈 후 calibration용).
            emit_marriage_telemetry(
                build_marriage_telemetry(
                    profile=_mtp.ACTIVE_MARRIAGE_PROFILE,
                    enabled_features=_mtp.active_mt_features(),
                    candidates=payload.event_candidates,
                )
            )
            # 부부 문제 질문(이혼·별거·졸혼, 배우자 외도·폭력, 떨어져 지냄·해로)은 결혼 성사를 묻지
            # 않는다 — '결혼 논의·상견례 단정 금지' 가드가 이혼 답에 붙던 것을 뗀다(2026-12-18).
            if _rel_focus and not (
                period_v2_config.MARITAL_COUNSEL_ENABLED
                and is_marital_issue_question(payload.user_question)
            ):
                _stages = {c.marriage_stage for c in _mt_cands}
                _top = "relationship" if "relationship" in _stages else "awareness"
                # B2 — stage_reason(MT 전용) 판정 + 빌드 시 full evidence_path로 계산한
                # marriage_stability_risk(REL_CHUNG_* 등) 병합. 충 기반 marriage_signal이
                # 리스크 병기 없이 서술되던 방향 누수 차단(P0-A 실측).
                _risk = any(
                    c.marriage_stability_risk or has_stability_risk(c.marriage_stage_reason)
                    for c in _mt_cands
                )
                _cand_out.append(
                    marriage_guard_directive(
                        compute_marriage_output_guard(_top, stability_risk=_risk)
                    )
                )
    # 같은 영역 다른 사건 후보(2026-10-27) — 질문 사건과 같은 영역, '가능성이 높습니다' 이상.
    if payload.family_candidates:
        _asked_key = payload.resolved_intent.event_key
        _asked_ko = event_ko(_asked_key) if _asked_key is not None else "질문하신 사건"
        _cand_out.append("")
        _cand_out.append(
            f"[같은 영역 다른 사건 후보 — 질문하신 '{_asked_ko}'와(과) 같은 영역에서 발생 가능성이 "
            f"높은 다른 사건(엔진 판정). 첫 판정 문장에는 '{_asked_ko}' 자체 신호의 강도(위 "
            "[이벤트 후보], 없으면 약함)와 이 영역의 강한 신호를 함께 밝힐 것. 한쪽만 보고 "
            "'아무 일 없다'고 하거나, 이 블록 사건을 질문 사건의 확정으로 바꿔 말하지 말 것 — 두 "
            "신호가 어떻게 이어질 수 있는지는 '…로 이어질 수 있다' 수준으로 쓸 것]"
        )
        if _key_value(_asked_key) in _DOMAIN_EVENT_KEYS["relationship"] and any(
            _key_value(c.event_key) in LOVE_NOTE_EVENT_KEYS for c in payload.family_candidates
        ):
            _cand_out.append(_relationship_family_frame(payload.relationship_status))
        for c in payload.family_candidates:
            _cand_out += candidate_block(c)
    # 같은 기간 다른 영역 강신호(2026-10-27) — 질문 영역 밖, '가능성이 높습니다' 이상만.
    if payload.period_other_signals:
        _cand_out.append("")
        _cand_out.append(
            "[같은 기간 다른 영역 신호 — 질문 영역 밖이지만 발생 가능성이 높은 사건(엔진 판정). "
            "답변에서 한두 문장으로만 짚고 주 서사로 올리지 말 것. 질문 영역 신호가 약해도 "
            "기간 전체를 '아무 일도 없다'로 쓰지 말 것]"
        )
        for _ps in payload.period_other_signals:
            _cand_out.append(f"- {_ps}")
    # 총운 선정 제외 강신호(2026-07-14 not_selected_due_to_limit) — 침묵 금지·승격 금지.
    if payload.overview_dropped_notables:
        _cand_out.append("")
        _cand_out.append(
            "[선정 제외 강신호 — '신호 없음'이 아니다] 아래는 신호 강도가 최상위권이나 "
            "조망 선정에서 밀린 항목이다. 각 항목의 존재를 답변에서 **한 문장으로 짧게** "
            "언급하라('…신호도 강하게 잡혀 있으니 따로 물어보면 자세히 볼 수 있다' 수준). "
            "주요 서사로 승격하거나 상세 풀이하지 말고, 반대로 이 영역을 '신호 없음·"
            "조용함'으로 단정하지도 마라."
        )
        for _dn in payload.overview_dropped_notables:
            _cand_out.append(f"- {_dn}")
    # cur_month(현재 절기월)는 위에서 1회 산출 — 지난 기간 행·후보에 '지남' 마커(P6)에 재사용.
    if payload.out_of_range_candidates:
        lines.append("")
        lines.append("[참고 — 질문 기간 외 흐름(메인 서술 금지, 배경 맥락 전용)]")
        for c in payload.out_of_range_candidates:
            lines += candidate_block(c, with_notes=False)
            c_end = c.period[:7] if len(c.period) >= 7 else f"{c.period}-12"
            if cur_month and c_end < cur_month:
                lines.append("  ※ 위 기간은 이미 지났다 — 과거형으로만, 앞으로의 권고 금지.")
    if payload.monthly_overview:
        lines.append("")
        _ov = payload.monthly_overview
        _span = f"{_ov[0].period}–{_ov[-1].period}" if _ov else ""
        _is_yearly = bool(_ov) and len(_ov[0].period) == 4
        _n_months = sum(1 for r in _ov if len(r.period) == 7)
        _n_years = sum(1 for r in _ov if len(r.period) == 4)
        _is_mixed = bool(_n_months and _n_years)  # 지평 결합 표(앞 N개월 + 연 단위)
        # 기간 단위어 — 연 단위 블록은 '해', 월 단위 블록은 '달'(년월 혼동 방지).
        # 조사: '해'(모음)=는/를, '달'(ㄹ받침)=은/을. '로'·'의'는 양쪽 공통.
        _unit = "해" if _is_yearly else "달"
        _n = "는" if _is_yearly else "은"  # 주격/보조사
        _l = "를" if _is_yearly else "을"  # 목적격
        # 결실이 불리한 시기의 이름 — 달은 '검토월', 해는 '검토 시기'(표 읽는 법과 같은 낱말).
        _review = "검토 시기" if _is_yearly else "검토월"
        if _is_mixed:
            lines.append(
                f"[운 흐름 요약 — 앞 {_n_months}개월은 월 단위, 이후 {_n_years}개년은 "
                "연(세운) 단위(값 그대로 사용, 추측 금지)]"
            )
        elif _is_yearly:
            lines.append(
                f"[연도별 흐름 — {_span} {len(_ov)}년(값 그대로 사용, 추측 금지; "
                "점수 낮은 해 = 그 사건의 신호가 거의 없던 해)]"
            )
        else:
            lines.append(f"[월별 요약 — {_span} {len(_ov)}개월(값 그대로 사용, 추측 금지)]")
        # 기반 최고 시기를 이름 박아 별도 지목 — intent 질문(이직 등)에서 그 시기에 해당 사건이
        # 없으면 표 범례 지시가 묻혀 누락되던 문제(2026-06-16). 사건과 무관하게 반드시 한 번 짚게.
        # 택일(날 고르기)은 기반 최고 달·유력 달 종합 의무를 싣지 않는다(2026-10-19 데굴님 승인) —
        # 답의 골자는 [택일 결과]의 날이고, 달 순위 '누락 금지'가 답을 달 서술로 끌고 갔다.
        _date_pick = payload.resolved_intent.query_type is QueryType.DATE_RECOMMENDATION
        # 답의 축이 시기가 아닌 턴(고르기 틀·이어 묻는 턴, 2026-12-28)도 달 서술 의무를 싣지
        # 않는다 — 달 순위는 시기 참고 자료로 남기고 '반드시 짚을 것'·'누락 금지'만 뺀다.
        _no_duty = payload.timeline_optional
        _best = None if (_date_pick or _no_duty) else _best_quality_months(_ov)
        if _best:
            lines.append(
                f"※ [기반 최고 {_unit}] {_best} — 질문하신 사건이 이 {_unit}에 약하거나 없더라도, "
                "'기반(전반 운)이 가장 좋은·가장 도움되는 시기'로 반드시 한 번 짚을 것."
            )
        has_transition = False
        has_rank = False
        has_branch = False
        has_grade = False
        has_mitigated = False
        _love_legend: dict[str, str] = {}
        # 택일·명식 분석 질문의 월별 표에는 연애 운의 결을 달지 않는다(답이 날짜·성향이라 무관).
        _month_love_ok = payload.resolved_intent.query_type not in (
            QueryType.DATE_RECOMMENDATION, QueryType.CHART_ANALYSIS,
        )
        for row in payload.monthly_overview:
            row_cmp = cur_month[: len(row.period)] if cur_month else ""
            past_mark = " · 지남(과거형으로만)" if row_cmp and row.period < row_cmp else ""
            # 현재 진행 중인 절기월 표시(#3) — 월 단위 행에서 라벨이 오늘과 같은 절기월이면.
            if cur_month and len(row.period) == 7 and row.period == cur_month:
                past_mark += _cur_tag
            tr_mark = f" · {row.transition}" if row.transition else ""
            has_transition = has_transition or bool(row.transition)
            rank_mark = ""
            # 단일 달 창이면 '★기간 내 강도 1위' 표식도 뺀다(비교 대상 없음).
            if row.strength_rank is not None and len(payload.monthly_overview) > 1:
                has_rank = True
                rank_mark = (
                    " · ★기간 내 강도 1위"
                    if row.strength_rank == 1
                    else f" · 기간 내 강도 {row.strength_rank}위"
                )
            roles_mark = f" [{row.luck_roles}]" if row.luck_roles else ""
            # 운 품질 등급 — 길흉(좋은 달/부담 달)의 1차 기준. 사건명 앞에 둬서 묻히지 않게.
            grade_mark = f" 〈{row.luck_grade}〉" if row.luck_grade else ""
            has_grade = has_grade or bool(row.luck_grade)
            has_mitigated = has_mitigated or ("합거 완화" in row.luck_grade)
            # 발현 분기 — 같은 계열에서 함께 점수화됐으나 표(top-2)에서 잘린 형제(예: 이사)를
            # 모든 달에서 노출(top-3 종합에만 의존하지 않게). 압축형, 안내는 표 하단에 1회.
            branch_mark = f" · 분기 {row.branch_ko}" if row.branch_ko else ""
            has_branch = has_branch or bool(row.branch_ko)
            if row.score is not None:
                # 분기(형제 사건)를 사건명 바로 뒤로 — 줄 끝에 묻혀 무시되는 것 방지(이직↔이사).
                lines.append(
                    f"{row.period} {row.ganji}{grade_mark}{roles_mark}: {row.top_event_ko}"
                    f"{branch_mark} · {row.direction or polarity_ko(row.polarity)} "
                    f"→ {tone_for_score(row.score)}"
                    f"{rank_mark}{tr_mark}{past_mark}"
                )
                if _rel_focus and _month_love_ok and row.love_note_labels:
                    # 연애 운의 결(2026-10-27) — 라벨만 행에, 구절은 표 아래 범례에 1회.
                    lines.append("  └ 연애 운의 결: " + " · ".join(row.love_note_labels))
                    for _lb in row.love_note_labels:
                        _love_legend.setdefault(_lb, row.love_note_texts.get(_lb, ""))
            elif not row.ganji:
                lines.append(f"{row.period}: 입춘 전 — 전년 세운 구간(월운 정보 없음)")
            else:
                lines.append(
                    f"{row.period} {row.ganji}{grade_mark}{roles_mark}: 특이 신호 없음"
                    f"{tr_mark}{past_mark}"
                )
        lines.append(
            f"(표 읽는 법: 사건명은 그 {_unit} 발생 가능성 순 — '>' 앞이 우세. [간지 역할]은 "
            "'丁火 편인·희신 / 酉金 식신·한신'처럼 그 간지의 십성·용기신 역할이다 — 십성은 이 "
            "표기를 그대로 쓰고 직접 계산하지 말 것; 역할은 "
            f"유불리 — 천간이 구신·기신인 {_unit}{_n} 사건이 발생해도 계약·결실·실속에 불리할 수 "
            f"있으니 '좋은 {_unit}'로 단정하지 말 것(발생 강도와 유불리를 구분). 단 마커가 "
            "'↗통관 순화'면 흉천간이 지지 용·희신을 생해 순화된 것(검토 시기 아님, 과낙관만 경계), "
            f"'⚠천간 길신 누설'이면 길천간이 지지로 누설·피극돼 실속이 약화된 것"
            f"(좋은 {_unit} 단정 금지)."
            + (
                f" 〈…〉는 그 {_unit}의 운 품질 등급으로 길흉(좋은 {_unit}/부담스러운 {_unit})의 "
                f"1차 기준이다 — 좋은 {_unit}{_n} 사건 밀도가 아니라 이 등급('강한 용신운'>"
                "'용신운(부분)'>'혼합'>'기신운')으로 판단하고, 사건(이직·이사 등)은 그 위에 "
                f"십성으로 얹어 '무슨 일'을 설명한다. '강한 용신운' {_unit}{_n} 두드러진 사건이 "
                f"없어도 기반이 가장 좋은(가장 도움되는) {_unit}로 짚을 것."
                if has_grade
                else ""
            )
            + (
                # P1 합 완화(2026-09-18) — 등급에 붙는 '합거 완화'의 읽는 법(지병 완화 취지).
                f" '합거 완화'가 붙은 등급은 흉신 글자가 원국과의 합으로 묶여 부담이 완화된 "
                f"{_unit}이다(지병 완화 — 제거 아님) — 흉을 강하게 단정하지 말고 완화된 부담으로, "
                "합의 결과 오행이 관이면 관(직장·조직) 작용이 강해지는 결로 서술할 것."
                if has_mitigated
                else ""
            )
            + (
                " 표현 강도가 같아 보여도 '기간 내 강도 N위'가 실제 상대 순위 — "
                f"가장 유력한 {_unit}{_n} 1위부터 지목하되 유불리를 함께 밝힐 것."
                if has_rank
                else ""
            )
            + (
                " 교운 표기는 '정점'에 가까울수록 대운 교체의 갑작스러운·비자발적 "
                f"전환 에너지가 강함 — 동급이면 교운 근접 {_unit}{_l} 우선."
                if has_transition
                else ""
            )
            + (
                " '분기'는 같은 계열(이동·재물·학업 등)에서 같은 에너지가 갈릴 수 있는 형제 "
                "사건이다 — 무작정 둘 다 나열하지 말고, 사용자의 상황·질문 맥락에서 성립 불가능한 "
                "형제는 배제해 가능한 쪽으로 좁혀 해석하라. 예: 현재 직장이 없으면 '이직'은 성립할 "
                f"수 없어 같은 이동 에너지는 '이사'가 된다. 질문이 특정 사건(재취업 등)을 묻는데 "
                f"그 {_unit}의 우세 신호가 다른 형제(이사)라면, 그 {_unit}{_l} 질문 사건의 답으로 "
                "단정하지 말고 맥락상 실제 발현됐을 형제 사건으로 풀이하라."
                if has_branch
                else ""
            )
            + ")"
        )
        if _love_legend:
            # 연애 운의 결 범례(2026-10-27) — 같은 구절이 달마다 반복되지 않게 한 번만.
            lines.append(
                "(연애 운의 결 — 관계 신호가 있는 달에만 붙는 '그럴 수 있다'는 경향이다. "
                "'반드시'·'운명'·'끝난다' 같은 단정 금지)"
            )
            for _lb, _tx in _love_legend.items():
                lines.append(f"  · {_lb}: {_tx}")
        # 유력 달 종합 판정(2026-06-12) — 순위·우세 사건·유불리·교운이 표·후보에
        # 흩어져 LLM이 일부를 누락하는 문제를 엔진 사전 종합으로 차단. 답의 골자.
        ranked_rows = sorted(
            (r for r in payload.monthly_overview if r.strength_rank is not None),
            key=lambda r: r.strength_rank or 9,
        )
        # 단일 달 창(월별 요약 행 1개) — '유력 달'·'1위'는 비교 대상이 있을 때만 뜻이 있다
        # (2026-10-23 실답: 한 달 창의 1위가 '가장 유력하게 활성화'로 번역돼 직전 답과 충돌).
        _single_period = len(payload.monthly_overview) == 1
        if ranked_rows and not _date_pick:
            asked_ko = (
                event_ko(payload.resolved_intent.event_key)
                if payload.resolved_intent.event_key is not None
                else ""
            )
            # 총운 조망에선 이벤트 후보가 서술 골격 — 유력 달 순위가 조망 지침을
            # 눌러 직업 등 특정 영역 쏠림을 만들던 지시문 충돌 해소(2026-07-14 5차).
            # 머리말은 턴의 틀과 표의 단위(달·해)에 맞춘다 — 유리·불리 한쪽을 물은 턴은 달 강도
            # 순위의 '누락 금지'가 묻지 않은 쪽의 달을 골자로 끌어올린다(2027-01-01).
            lines.append(rank_summary_header(
                yearly=_is_yearly,
                single=_single_period,
                overview=payload.overview_mode,
                no_duty=_no_duty,
                side_asked=payload.asked_side in (SIDE_FAVORABLE, SIDE_UNFAVORABLE),
            ))
            for mr in ranked_rows:
                events = mr.top_event_ko.split(" > ")
                dominant = events[0] if events else ""
                second = f"(2순위 {events[1]})" if len(events) > 1 else ""
                bits = [
                    f"우세 사건 '{dominant}'{second}",
                    f"성격 {mr.direction or polarity_ko(mr.polarity)}",
                ]
                if mr.luck_grade:  # 운 품질 등급 — 길흉 1차 기준(사건 강도와 별개)
                    bits.append(f"운 품질 {mr.luck_grade}")
                # 질문 사건과 그 달 우세 사건이 다르면 명시 — 사건명 단정 오류 방지
                # (regression_2025_08: 甲申월은 이사 우세, 이직은 동반 2순위).
                # 단 질문 사건 자체가 그 달의 강한 후보(가능성이 높습니다 이상)로 선별돼 있으면
                # 격하하지 않는다 — 이벤트 후보 블록('취업 성사 매우 강')과 이 줄('동반 신호로만')이
                # 서로 충돌하던 실답(2026-10-24 web-mvm8zqyr 1턴) 교정. 둘을 함께 서술하게 한다.
                if asked_ko and dominant and dominant != asked_ko:
                    _asked_score = asked_event_score_in_period(
                        payload.event_candidates, mr.period, payload.resolved_intent.event_key,
                    )
                    if _asked_score is not None and _asked_score >= ASKED_EVENT_STRONG_MIN:
                        bits.append(
                            f"※ 이 {_unit}의 최상위 신호는 '{dominant}'이고 질문하신 "
                            f"'{asked_ko}'도 강한 후보({tone_for_score(_asked_score)})로 함께 "
                            f"있다 — 둘을 함께 서술하고 '{asked_ko}'을(를) 동반 신호로 "
                            "격하하지 말 것"
                        )
                    else:
                        bits.append(
                            f"※ 이 {_unit}의 주된 신호는 '{dominant}' — "
                            f"질문하신 '{asked_ko}'은(는) 동반 신호로만 서술할 것"
                        )
                if mr.branch_ko:
                    # 골자는 '누락 금지'라 형제 판별 지시를 여기에 직접 — 표 하단 범례만으론
                    # 우세 사건명에 고정돼 형제(이사 등)가 무시되는 실로그 결함(regression_2025_08).
                    bits.append(
                        f"발현 분기: {mr.branch_ko} — 우세 사건명에 고정하지 말 것, 같은 계열 "
                        "형제(이직↔이사 등)가 실제 발현일 수 있으니 사용자 맥락(직업·거주 "
                        "변화)으로 판별해 단정하지 말 것"
                    )
                if mr.luck_roles:
                    bits.append(f"간지 역할 {mr.luck_roles}")
                if mr.transition:
                    bits.append(mr.transition)
                _rank_prefix = "" if _single_period else f"{mr.strength_rank}위 "
                line = f"{_rank_prefix}{mr.period} {mr.ganji}: " + " · ".join(bits)
                roles_txt = mr.luck_roles or ""
                if "계약·결실 불리" in roles_txt and "합거 완화" in roles_txt:
                    # P1 — 천간 흉신 주의는 남기되, 흉신 묶임(합거 완화)으로 부담이 완화된 달은
                    # '검토월' 단정도 우호 단정도 하지 않는다(지병 완화 취지).
                    line += (
                        " — 천간이 흉신이라 결실·실속은 주의하되, 흉신 글자가 합으로 묶여 부담이 "
                        f"완화된 {_unit}({_review} 단정·우호 단정 모두 금지, 완화된 부담으로 서술)"
                    )
                elif "계약·결실 불리" in roles_txt:
                    line += (
                        f" — 발생 신호는 강하나 결실·실속이 불리한 '{_review}' 성격"
                        f"(이 {_unit}{_l} 우호적으로만 서술 금지)"
                    )
                elif "통관 순화" in roles_txt:
                    line += (
                        " — 천간이 흉신이나 지지 용·희신을 생하는 통관(관인상생)으로 순화 — "
                        "우호적이나 천간 흉신이라 과한 낙관은 금물"
                    )
                elif "누설" in roles_txt:
                    line += (
                        " — 천간은 길신이나 지지로 누설·피극되어 실속이 약화 — "
                        f"'좋은 {_unit}'로 단정하지 말 것"
                    )
                lines.append(line)
            # 기반 최고 달 재지목(2026-09-18 데굴님 지시) — 월별 요약 머리의 같은 값을 결론
            # 골자 옆에 한 번 더 둔다. 실로그: 머리 지시만으로는 LLM이 그 달(2026-10 강한
            # 용신운)을 통째로 건너뛰었다(전문가 반박 사례). 사후 감사(month_coverage_audit)와 쌍.
            _best_again = None if _no_duty else _best_quality_months(payload.monthly_overview)
            if _best_again:
                lines.append(
                    f"기반 최고 {_unit}: {_best_again} — 질문 사건의 후보가 없어도 반드시 "
                    "한 번 언급할 것(누락 금지)"
                )
    # 총운 모드 — 미뤄둔 이벤트 후보·제외 강신호 블록을 여기(월별·유력 달 뒤,
    # 최종 지시문 인접)에 삽입한다. 월별 표가 비어도 반드시 방출된다.
    if payload.overview_mode and _cand_out is not lines and _cand_out:
        lines += _cand_out
    # 복수 명시 일자(C5d, 2026-10-02) — 첫 날(period_fortune) 뒤에 둘째 날 이후를 같은 형식으로
    # 순서대로 렌더한다(날짜별 동일 깊이).
    _pfs = (
        [payload.period_fortune, *payload.extra_period_fortunes]
        if payload.period_fortune is not None else []
    )
    for pf in _pfs:
        header, pillar_label = _PERIOD_FORTUNE_HEADER.get(pf.fortune_type, ("기간 총운", "운"))
        lines.append("")
        lines.append(
            f"[{header} — {pf.period_label} {pf.ganji} · {pillar_label}·슬롯(엔진 확정값)]"
        )
        if pf.solar_month_note:
            lines.append(f"절기월 안내: {pf.solar_month_note}")
        lines.append(f"{pillar_label}: {pf.pillar_line}")
        if pf.luck_label or pf.luck_summary:
            lines.append(f"운 요약: {pf.luck_label} — {pf.luck_summary}")
        # 월주 상대 관점(2026-10-25) — 세운 전용 환경 블록. 일간 기준 줄(세운:) 바로 뒤에 둬
        # '환경 → 태도' 순서로 읽히게 한다. 서술 전용(점수·판정 inert).
        lines += pf.environment_lines
        # 단식 참고 줄(docs/17 §26-3, 2026-11-08) — 일간×운 십성군만 본 체감 결. 점수·판정 아님.
        if pf.simple_reading_line:
            lines.append(f"{SIMPLE_READING_HEADER} {pf.simple_reading_line}")
            lines.append(SIMPLE_READING_USAGE_RULE)
            lines.append(SIMPLE_READING_DIRECTION_RULE)
            # 단식 조건 줄(§31-4) — 엔진이 확인한 항목이 있을 때만(연 지평).
            if pf.simple_condition_lines:
                lines.append(SIMPLE_CONDITION_HEADER)
                lines += [f"- {c}" for c in pf.simple_condition_lines]
                lines.append(SIMPLE_CONDITION_RULE)
        # 2026-10-16 — 비겁 이동 시드 × 이후 흐름 조건부 문구(이동 뒤 기반은 이후 운이 정한다).
        lines += pf.mobility_flow_lines
        # F8-P1(2026-10-17) — 운 적용 구조 상태. 성립≠길흉, 기간 한정 작동(사전 문구).
        if pf.pattern_change_lines:
            lines.append("[구조 변화 — 구조 작동의 변화이며 길흉이 아님, 이 기간 한정]")
            lines += pf.pattern_change_lines
        if pf.hierarchy_lines:
            # P1 계층형 grounding ON — 관계는 이쪽 하나만 쓴다(기존 형충회합 줄과
            # 동시 노출 금지: 같은 관계가 두 표현으로 들어가면 사실이 갈라진다).
            lines += pf.hierarchy_lines
        else:
            for rl in pf.relation_lines:
                lines.append(f"형충회합: {rl}")
        for sl in pf.sinsal_lines:
            lines.append(sl)
        if pf.gongmang:
            lines.append("공망: " + ", ".join(pf.gongmang))
        for slot in pf.slots:
            lines.append(f"· {slot.name}({tone_for_score(slot.score)}): {slot.summary}")
        if pf.slot_note:
            lines.append(pf.slot_note)
        # P0(2026-07-27) — 관계 사실을 자유 작문에서 빼고 엔진 확정 문장으로 제공한다.
        # 금지 문구만 나열하면 LLM이 '寅亥合은 원래 木'이라는 자체 지식으로 엔진의
        # 化 불성 판정을 덮는다. 확정 문장을 주는 쪽이 최초 오류율을 더 크게 낮춘다.
        lines += canonical_claim_lines(pf.relation_semantics, stack_ganji=pf.stack_ganji)
        lines += pf.hierarchy_appendix
    if payload.date_selection is not None:
        ds = payload.date_selection
        lines.append("")
        lines.append(f"[택일 결과 — {ds.purpose_ko} · {ds.period} · 엔진 확정값]")
        for frame_note in ds.frame_notes:  # 주 호칭·회차 경계(엔진 확정 — 바꿔 말하기 금지)
            lines.append(f"기간 기준: {frame_note}")
        for grade_note in ds.grade_notes:  # [추천] 조건·추천일 없음(엔진 확정 — 등급 변경 금지)
            lines.append(f"등급 기준: {grade_note}")
        for drow in ds.rows:
            notes = " · ".join(drow.notes) if drow.notes else ""
            if drow.members:
                # 그룹(다인) 택일 — 날짜 줄에는 등급을 붙이지 않고 구성원별 등급·사유를 나란히
                # 싣는다(2026-11-17: 누구 기준으로 고를지는 사용자가 정한다).
                lines.append(
                    f"{drow.date}({drow.weekday}) {drow.ganji}" + (f" — {notes}" if notes else "")
                )
                for member in drow.members:
                    member_notes = " · ".join(member.notes)
                    lines.append(
                        f"  · {member.label} [{recommendation_ko(member.recommendation)}]"
                        + (f" — {member_notes}" if member_notes else "")
                    )
                continue
            # 택일 점수·내부 enum은 노출 금지 — 추천 등급을 한글 라벨로만 노출(항목 5).
            lines.append(
                f"{drow.date}({drow.weekday}) {drow.ganji} "
                f"[{recommendation_ko(drow.recommendation)}]" + (f" — {notes}" if notes else "")
            )
        for avoid in ds.avoid[:5]:
            lines.append(f"회피일 {avoid.get('date')} — {avoid.get('reason')}")
        if ds.directions:
            top = [d for d in ds.directions if d.get("fit", 0) >= 0.7] or ds.directions[:2]
            label = ", ".join(
                f"{d.get('direction')}({d.get('note') or d.get('element')})" for d in top
            )
            lines.append(f"방위: {label}")
        # 방위 시점 보정(2026-12-10) — 용·희신 오행이 운의 천간·지지에 겹쳐 든 층과 지금 먼저 볼
        # 방위(엔진 확정). 겹쳐 든 층이 없으면 줄이 없다.
        for direction_note in ds.direction_notes:
            lines.append(f"방위 보정: {direction_note}")
        if ds.hour_fits:
            best = [h for h in ds.hour_fits if h.get("fit", 0) >= 0.8]
            if best:
                slots = ", ".join(f"{h.get('branch')}시({h.get('time_range')})" for h in best)
                lines.append(f"시간대: {slots}")
        lines += ds.group_lines  # 그룹(다인) 택일 — 구성원별 방위·표 밖 회피일(엔진 확정 줄)
        for warning in ds.group_warnings:  # 그룹(다인) 이사 — 구성원 충돌·경고
            lines.append(f"구성원 주의: {warning}")
        if ds.relocation_reasons:  # 이사 십성 이유분류(유형 라벨 — 실제 발생 단정 금지)
            lines.append(
                "[이사 이유·집 성격 — 십성 분류. 천간=명분(이유)/지지=현장(집·지역), "
                "대운=장기 배경·세운=올해 대표·월운=그 달 발동. 유형 분류일 뿐 실제 이사 "
                "발생 여부는 별개이며 단정 표현 금지]"
            )
            for reason in ds.relocation_reasons:
                lines.append(f"- {reason}")
        for caution in ds.cautions:
            lines.append(f"주의: {caution}")
    if payload.structural_context:
        # 구조 해석 블록(질문 도메인 맞춤 — 이미 누출 안전 한글). 개인 풀이의 구조 근거로 활용.
        lines.append("")
        lines += payload.structural_context
    if payload.profile_facts:
        # 물상 사실 맥락(직업·혼인·거주 등) — 상황 구체화 근거. 점수·판정 불변.
        lines += ["", "[사용자 정보 — 입력한 사실 맥락(상황 구체화용, 판정 불변)]"]
        lines += payload.profile_facts
    _append_structure_patterns(lines, payload.detected_patterns)
    # 능동 제안 — 세운 의존이라 동적 suffix 전용(프리픽스 캐시 불변). 비었으면 무헤더.
    lines += format_direction_suggestion_lines(payload.direction_suggestions)
    # 12신살 방위 활용·삼재(docs/18) — 대상별 프로필이라 동적 suffix 전용. 비었으면 무헤더.
    lines += format_sinsal_direction_lines(payload.sinsal_direction)
    # 오행 보완 방향 첨언 — 12신살 블록 바로 뒤(별개 층, 수동 방향 질문 전용).
    lines += format_yongsin_direction_lines(payload.yongsin_direction)
    # 오행 보완 색 첨언 — 색 질문 턴 전용(같은 층 모델, 2026-10-01).
    lines += format_yongsin_color_lines(payload.yongsin_color)
    # 오행 보완 음식 첨언 — 음식·끼니 질문 턴 전용(같은 층 모델, 2026-10-28).
    lines += format_yongsin_food_lines(payload.yongsin_food)
    # 세운 12신살 결(docs/18 §9) — 삼재(같은 표의 연지 기준 3종) 바로 앞에 둔다.
    lines += payload.year_sinsal_context
    lines += payload.samjae_context
    lines += payload.ipchun_context
    lines += payload.folk_taboo_context
    if payload.evidence:  # 근거 경로 — 후보·증거 있을 때만(구조 질문 등 빈 헤더 방지).
        lines.append("")
        lines.append("[근거 경로]")
    for e in payload.evidence:
        label = _clean_evidence_text(event_ko(e.event_key))
        for path in e.readable_paths:
            steps = [s for step in path if (s := _clean_evidence_text(step))]
            # 경로 끝 단계가 이벤트 라벨과 같으면 'label:' 표기와 중복이라 제거.
            if steps and steps[-1] == label:
                steps = steps[:-1]
            if steps:
                lines.append(f"{label}: " + " → ".join(steps))
        if e.structure_links:
            lines.append(f"{label} 이어진 구조: " + " / ".join(e.structure_links))
    if any(e.structure_links for e in payload.evidence):
        lines.append(STRUCTURE_LINK_GUIDE)
    lines.append("")
    lines.append("[지시]")
    lines.append(payload.style_rules.llm_instruction)
    if payload.chart_interpretation is not None:
        lines.append(_MEANING_INSTRUCTION)
        lines.append(_ILJU_SUMMARY_INSTRUCTION)
        lines.append(_AUXILIARY_INSTRUCTION)
        lines.append(_SINSAL_POSITION_INSTRUCTION)
        lines.append(_ORIGIN_INSTRUCTION)
        lines.append(_STRUCTURE_INSTRUCTION)
        if payload.chart_interpretation.yongsin_operational_summary is not None:
            lines.append(_OPERATIONAL_INSTRUCTION)
        lines.append(_REVERSAL_INSTRUCTION)
        lines.append(_HARMONY_INSTRUCTION)
        lines.append(_BANGHAP_INSTRUCTION)
    if payload.detected_patterns:
        lines.append(_STRUCTURE_PATTERN_INSTRUCTION)
    if payload.direction_suggestions:
        lines.append(DIRECTION_SUGGESTION_INSTRUCTION)
    if payload.sinsal_direction is not None:
        lines.append(SINSAL_DIRECTION_INSTRUCTION)
        if not payload.sinsal_direction.proactive:  # 사용자가 직접 방향을 물은 턴 — 답 구성 계약
            lines.append(DIRECTION_ANSWER_DIRECTIVE)
        if payload.sinsal_direction.asked_direction_ko is not None:
            lines.append(ASKED_DIRECTION_DIRECTIVE)
    if payload.yongsin_direction is not None:
        lines.append(YONGSIN_DIRECTION_INSTRUCTION)
    if payload.yongsin_color is not None:
        lines.append(YONGSIN_COLOR_INSTRUCTION)
    if payload.yongsin_food is not None:
        lines.append(YONGSIN_FOOD_INSTRUCTION)
    if payload.year_sinsal_context:
        lines.append(YEAR_SINSAL_INSTRUCTION)
    if payload.samjae_context:
        # 삼재를 직접 물었는데 가까운 해에 삼재가 없으면 '여부' 블록만 실린다 — 그때는 여부 답 지침.
        _samjae_absent = any(ln.startswith("[삼재 여부") for ln in payload.samjae_context)
        lines.append(SAMJAE_ASKED_ABSENT_INSTRUCTION if _samjae_absent else SAMJAE_INSTRUCTION)
    if payload.folk_taboo_context:
        lines.append(FOLK_TABOO_INSTRUCTION)
    if payload.profile_facts:
        lines.append(_PROFILE_FACTS_INSTRUCTION)
    if payload.event_candidates or payload.family_candidates:
        # 같은 영역 다른 사건 후보만 있는 턴도 같은 읽기 규칙이 필요하다(2026-10-27 재검토).
        lines.append(_MATRIX_INSTRUCTION)
        lines.append(_SCOPE_INSTRUCTION)
        lines.append(_HIERARCHY_INSTRUCTION)
        if any(
            c.sinsal_modifiers for c in (*payload.event_candidates, *payload.family_candidates)
        ):
            lines.append(_SINSAL_MODIFIER_INSTRUCTION)
    if payload.reference is not None:
        lines.append(_REFERENCE_INSTRUCTION)
    lines.append(_LABEL_INSTRUCTION)
    if payload.out_of_range_candidates:
        lines.append(_OUT_OF_RANGE_INSTRUCTION)
    if payload.date_selection is not None:
        if payload.date_selection.group_members:
            lines.append(_DATE_TABLE_GROUP_INSTRUCTION)
        elif payload.date_selection.has_recommended is False:
            lines.append(_DATE_TABLE_NO_RECOMMEND_INSTRUCTION)
        else:
            lines.append(_DATE_TABLE_INSTRUCTION)
        if payload.date_selection.grade_notes:
            lines.append(_DATE_TABLE_GRADE_INSTRUCTION)
    lines.append(_SELF_CHECK_INSTRUCTION)
    if payload.is_followup_turn:
        lines.append(_FOLLOWUP_INSTRUCTION)
    lines.append(_FORMAT_INSTRUCTION)
    lines.append(_LENGTH_INSTRUCTION)
    lines.append("금기 표현: " + ", ".join(payload.style_rules.prohibited))
    if payload.persona.prompt_block:
        lines.append(payload.persona.prompt_block)
    lines.append(f"[질문] {payload.user_question}")
    return "\n".join(lines)


def _drop_sinsal_aux(payload: LlmInput) -> LlmInput:
    """신살 보조 텍스트(modifier·채널 색채)를 후보에서 제거한 payload 사본(트림 Tier0).

    신살이 없으면 동일 객체를 그대로 반환(불필요한 복사 회피 → 캐시·byte-identical 보존).
    """
    if not any(c.sinsal_modifiers or c.sinsal_channel_note for c in payload.event_candidates):
        return payload
    return payload.model_copy(
        update={
            "event_candidates": [
                c.model_copy(update={"sinsal_modifiers": [], "sinsal_channel_note": ""})
                for c in payload.event_candidates
            ],
        }
    )


def serialize_with_guard(
    payload: LlmInput, call_type: str = "chat_single", reserve_tokens: int = 0
) -> tuple[str, int]:
    """직렬화 + 토큰 가드(docs/09 8장) — 초과 시 후보·근거를 줄여 1회 재축소.

    Args:
        payload: 직렬화 대상 입력.
        call_type: 한도표 키.
        reserve_tokens: 직렬화 본문 뒤에 호출부가 덧붙이는 고정 오버헤드(시스템 프롬프트·
            후행 지시문)를 위한 예약분. payload+예약분이 상한을 넘으면 재축소가 발동하므로,
            후행 텍스트까지 더한 실제 총 입력이 한도에 맞게 줄어든다.

    Returns:
        (프롬프트 본문, 측정 토큰). 재축소 후에도 초과면 TokenBudgetExceeded 전파.
    """
    guard = LLMCallGuard(call_type)
    text = serialize_llm_input(payload)
    try:
        return text, guard.check_input(text, reserve_tokens=reserve_tokens)
    except TokenBudgetExceeded:
        pass
    # Tier 0-a(2026-11-30) — 생활 장면 발췌(kind="scene")를 가장 먼저 덜어 낸다. 장면은 사람됨을
    # 묻는 질문용 서술 재료라 엔진 신호(신살·방위·삼재·후보·근거)보다 뒤 순위다. 장면 줄은 고정
    # prefix 의 맨 끝이라 덜어 내도 그 앞 prefix 바이트는 그대로다(공급자 캐시의 공통 앞부분 유지).
    # 실측(운영 플래그, 3명식×6질문 17건): 장면 2차 뒤 트림 전 합계가 평균 37,009→38,568tok 로 늘어
    # 이직 질문 3건이 Tier 0 로도 안 줄고 Tier 1(후보·근거 축소)까지 갔다 — 서술 재료가 엔진 신호를
    # 밀어내지 않게 한다.
    ci_scene = payload.chart_interpretation
    if ci_scene is not None and any(e.kind == SCENE_KIND for e in ci_scene.excerpts):
        payload = payload.model_copy(update={
            "chart_interpretation": ci_scene.model_copy(update={
                "excerpts": [e for e in ci_scene.excerpts if e.kind != SCENE_KIND],
            }),
        })
        text = serialize_llm_input(payload)
        try:
            return text, guard.check_input(text, reserve_tokens=reserve_tokens)
        except TokenBudgetExceeded:
            pass
    # Tier 0(트림 우선순위) — 신살 보조 텍스트(modifier·채널 색채)를 캐시 prefix보다 **먼저** 제거.
    # 신살은 보조 레이어라 토큰 압박 시 가장 먼저 버린다 → 무거운 질문에서도 고정 prefix(excerpt)·
    # 후보 본문은 보존돼 캐시 불변(test_fixed_prefix)·풀이 품질을 지킨다(§10-2).
    no_sinsal = _drop_sinsal_aux(payload)
    # 12신살 방위 능동 제안·삼재 흐름도 서술 보조층(inert)이라 같은 단계에서 버린다 — 단
    # 사용자가 직접 방향을 물은 수동 블록은 답의 본체이므로 유지(리뷰 수정 2026-09-20: 새 블록이
    # 어느 단계에서도 잘리지 않아 무거운 질문이 too_broad 로 빠질 수 있었다).
    if no_sinsal.sinsal_direction is not None and no_sinsal.sinsal_direction.proactive:
        no_sinsal = no_sinsal.model_copy(update={"sinsal_direction": None})
    if no_sinsal.samjae_context:
        no_sinsal = no_sinsal.model_copy(update={"samjae_context": []})
    if no_sinsal.year_sinsal_context:
        no_sinsal = no_sinsal.model_copy(update={"year_sinsal_context": []})
    # 민속 흉방 고지(추가 정보)도 같은 단계에서 버린다 — 전체 블록(이사·공사 질문)은 답의 재료라
    # 유지.
    # 사용자가 직접 방향을 물은 턴(수동 블록)에서는 고지도 답의 필수 재료라 남긴다.
    _manual_direction = (
        no_sinsal.sinsal_direction is not None and not no_sinsal.sinsal_direction.proactive
    )
    if no_sinsal.folk_taboo_context and not _manual_direction and not any(
        ln.startswith("[민속 흉방 — ") for ln in no_sinsal.folk_taboo_context
    ):
        no_sinsal = no_sinsal.model_copy(update={"folk_taboo_context": []})
    # 같은 기간 다른 영역 신호·같은 영역 다른 사건 후보(2026-10-27)는 보조층이 아니다 — 엔진이
    # '가능성이 높다'고 판정한 사건이라 Tier 0 에서 버리지 않는다(데굴님 "다른 영역 신호가 확실한데
    # 토큰 때문에 무시하는 건 풀이에 문제" — 풀이 품질 최우선). 본문 축소(Tier 1)에서만 줄인다.
    text = serialize_llm_input(no_sinsal)
    try:
        return text, guard.check_input(text, reserve_tokens=reserve_tokens)
    except TokenBudgetExceeded:
        pass
    # Tier 1 — 그래도 초과면 본문 축소(후보·근거·해석 발췌). 신살은 이미 제거된 상태.
    ci = no_sinsal.chart_interpretation
    shrunk = no_sinsal.model_copy(
        update={
            "event_candidates": no_sinsal.event_candidates[:3],
            # 같은 영역 후보는 질문 후보처럼 3건까지(다른 영역 줄은 짧아 그대로 둔다).
            "family_candidates": no_sinsal.family_candidates[:3],
            "evidence": [
                e.model_copy(update={"readable_paths": e.readable_paths[:1]})
                for e in no_sinsal.evidence[:3]
            ],
            # 해석 발췌도 절반으로 — 일주 본문·명식 구조는 보존(풀이 품질 우선).
            "chart_interpretation": (
                ci.model_copy(update={"excerpts": ci.excerpts[:4]}) if ci else None
            ),
        }
    )
    text = serialize_llm_input(shrunk)
    return text, guard.check_input(text, reserve_tokens=reserve_tokens)
