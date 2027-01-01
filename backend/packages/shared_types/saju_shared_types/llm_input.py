"""LLM 입력 계약 schema (v2.2 Phase 3 T3.5, docs/06 — 표준 스키마 전체).

LLM에 전달되는 데이터의 표준 포맷 — **이 계약을 벗어난 정보는 LLM에 넣지 않는다.**
4요소 필수: ① 압축 간지달력(LLM은 간지 계산 불가) ② 이벤트 후보+점수 ③ 근거 경로
④ 해석 제한 규칙. 전체 간지달력/전체 사전/원시 그래프 투입 금지.

persona(docs/11 5장)는 Phase 8.5 전까지 기본 빈 블록으로 둔다(문체 전용 — 사실 불변).
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from .direction_suggestions import DirectionSuggestion
from .events import EventKey
from .intent import IntentJson
from .luck_hierarchy import LuckHierarchy
from .relation_semantics import RelationSemantics
from .sinsal import LlmSinsalModifier
from .sinsal_direction import (
    SinsalDirectionBlock,
    YongsinColorNote,
    YongsinDirectionNote,
    YongsinFoodNote,
)
from .structure_patterns import DetectedPattern


class UsefulGods(BaseModel):
    """용희기구한 요약(LLM 판정 금지 — 확정값 전달). v2.2.1: 5역할 전부 제공.

    희신/구신/한신까지 제공해야 사용자가 물었을 때 환각·'모름' 없이 답한다(항목 8).
    """

    yongsin: list[str] = Field(default_factory=list)
    heesin: list[str] = Field(default_factory=list)  # 용신을 돕는 기운
    gisin: list[str] = Field(default_factory=list)
    gusin: list[str] = Field(default_factory=list)  # 기신을 돕는 기운
    hansin: list[str] = Field(default_factory=list)  # 조건부 작용


class BirthChartSummary(BaseModel):
    """원국 요약 (docs/06 birthChartSummary)."""

    day_master: str
    # 주인공 성별('male'|'female'|'unknown') — 고정 prefix 2행 [주인공] 육친 기준 줄의 원천
    # (2026-11-07 데굴님 "남자인지 여자인지에 따라 답변 형태를 다르게"). 사용자별 상수라 캐시 안전.
    gender: str = "unknown"
    pillars: dict[str, str]  # {'year': '庚申', ...} — 시주 미상이면 hour 생략
    void_branches: list[str] = Field(default_factory=list)
    # 확장 공망 사실(2026-10-23) — '일주 甲子旬'·'절로공망(시간 壬)'·'호환공망 연↔일' 등.
    # 산출 사실만.
    gongmang_facts: list[str] = Field(default_factory=list)
    strength: str = ""  # '중화신강'
    useful_gods: UsefulGods = Field(default_factory=UsefulGods)
    geokguk: str = ""  # '정재격 · 중성 · 반성반패'(항목 9 — 격국 정보)
    # 격국의 병·약한 요인·참고 줄(2026-12-29 데굴님 "격국 줄에 병·약한 요인도 싣고") — 만세력 화면의
    # 세 줄과 같은 엔진 판정을 격국 줄 바로 아래에 싣는다. 시주 미상이면 비운다(시지에 따라 달라짐).
    geokguk_factors: list[str] = Field(default_factory=list)
    # 표면(천간·지지) 부재 오행의 지장간 잠복(2026-07-03 — '완전 부재'와 '숨은 존재' 구분).
    # 예: '木: 표면에 없음 — 亥 중기 甲(정관) 잠복'. 없으면 빈 목록(라인 미부착).
    hidden_latents: list[str] = Field(default_factory=list)
    # 오행 유통 완화 메모(신약 + 상생 순환 원활일 때만) — 예: '유통 양호(상생 고리 5/5)'.
    flow_note: str = ""
    # 출생시간 미상(2026-10-06): 3기둥 기준. 상이 항목은 strength/geokguk 에 '미확정' 표기,
    # useful_gods 는 비운다(용희신 미확정 — 풀이에 적극 활용 금지). hour_unknown_note = 1회 고지.
    hour_unknown: bool = False
    hour_unknown_items: list[str] = Field(default_factory=list)  # 'strength_band' 등 상이 키
    hour_unknown_note: str = ""


class PillarDetail(BaseModel):
    """주(柱) 1개의 구조 — 엔진 계산값(LLM 재판정 금지). v2.2.1 ⑤."""

    palace: str  # 'year' | 'month' | 'day' | 'hour'
    palace_ko: str = ""  # '연주' 등
    ganji: str
    stem_ten_god: str  # 일간 주는 '일원'
    branch_ten_god: str
    twelve_stage: str
    sinsal: list[str] = Field(default_factory=list)  # 보조 자료 — 단독 결론 금지
    palace_role: str = ""  # 궁성 자리역할(항목 14): '천간 부친 · 지지 모친' 등
    # 궁위 인연 범위(2026-11-21, palace_scope 표) — 그 자리가 가리키기 쉬운 사람의 범위(보조 단서).
    palace_scope: str = ""


class InterpretationExcerpt(BaseModel):
    """해석 사전 발췌 1건 — Planner dictionaryScope 선별 결과만(전체 투입 금지)."""

    # 'ten_god' | 'relation' | 'sinsal' | 'twelve_stage' | 'ilju' | 'spouse_palace_tendency'
    kind: str
    key: str  # '정관' | '갑기합' | ...
    text: str


class YongsinOperationalSummary(BaseModel):
    """원국(natal) 기준 작동 역할 요약 — 정적 用喜忌仇閑과 다를 수 있는 실제 작동성/조건부 해석.

    YONGSIN_OPERATIONAL_ROLE_SPEC §10. **원국 전용**(운·세운·월운 무관 → 캐시 고정 prefix 적격).
    LLM 입력용 compact 요약(operational_roles 전체 dump 아님). 점수·이벤트 판정은 불변 — 이 요약은
    '실제 작동성·조건부 해석 우선 참고' 자료일 뿐 길흉 점수를 바꾸지 않는다.
    """

    primary_yongsin: str  # 용신 오행(한자)
    operability: float | None = None  # 용신 작동성 0~1
    operability_level: str = ""  # 표시용 작동성 밴드(높음/보통/낮음) — 확정 등급 아님
    operability_factors: list[str] = Field(default_factory=list)  # stable key(내부)
    operability_factors_ko: list[str] = Field(default_factory=list)  # 프리픽스용 한국어 압축
    main_support: list[str] = Field(default_factory=list)  # 조후보조신 등 보조약
    conditional: list[str] = Field(default_factory=list)  # 조건부 라벨(mapper=conditional)
    warnings: list[str] = Field(default_factory=list)  # 핵심 경고(≤3, deterministic 우선순위)
    # 선정 근거 추적(2026-10-01 D·C·B) — 같은 명식이면 턴마다 같은 문장(고정 prefix 적격).
    heesin_element: str | None = None  # 희신 오행(한자)
    heesin_function_ko: str | None = None  # 희신 기능("制기신(과다·병 오행 제어)" 등)
    decision_problem: str | None = None  # 명국의 핵심 문제
    decision_path: str | None = None  # 채택 경로(모델 라벨 — 핵심 사유)
    axis_conflict_ko: str | None = None  # "억부 水 / 조후 火 — 억부 우선"
    collateral: list[str] = Field(default_factory=list)  # 용·희신 부작용 주석(A1)


class ChartInterpretation(BaseModel):
    """⑤ 명식 구조 + 해석 자료 (docs/06 v2.2.1 — 캐시되는 고정 prefix에 직렬화).

    사용자별로 멀티턴·전 섹션에서 동일해야 한다(가변 값 금지 — 캐시 무효화 방지).
    """

    pillar_details: list[PillarDetail] = Field(default_factory=list)
    natal_relations: list[str] = Field(default_factory=list)  # 원국 내 합충·병존·간여지동
    # 원국 천간(연·월·시)의 뿌리 판정 줄 + 읽는 법(2026-12-31, stem_root) — 서술 전용.
    stem_root_lines: list[str] = Field(default_factory=list)
    # 원국 천간합의 작용 모드(합화/합반/합거/본신지합)+신뢰도 — 엔진 판정(HAP_INTERACTION_SPEC).
    hap_modes: list[str] = Field(default_factory=list)
    ilju_text: str = ""  # interpretations/ilju.json 해당 엔트리 직렬화
    excerpts: list[InterpretationExcerpt] = Field(default_factory=list)
    # 원국 기준 작동 역할 요약(Phase 5a) — 없으면 None(구형/부분 결과 안전 fallback).
    yongsin_operational_summary: YongsinOperationalSummary | None = None


class DaewoonEntry(BaseModel):
    """대운 한 줄 — 장기 질문이면 전체 제공."""

    period: str  # '2025~2035'
    ganji: str
    age_range: str  # '45~54세'
    jiao_date: str = ""  # 교운일(대운 시작) — 교운기 영향 판단용(항목 1)
    # 현재 대운 기준 상태(엔진 current_daewoon_index 판정): '지남'/'현재'/'예정'.
    # 빈 문자열=판정 불가(reference 없음) — 렌더에서 생략(하위호환). LLM이 현재 대운을
    # 나이 계산으로 임의 추정하던 결함 차단(2026-08-13 데굴님 실사용 발견).
    status: str = ""


class SelectedYear(BaseModel):
    """선택된 세운 — 이벤트 점수 상위만(전체 투입 금지)."""

    year: int
    ganji: str
    daewoon: str  # 대운 맥락
    reason_selected: str  # 'career_change 100점' 등 선별 사유


class SelectedMonth(BaseModel):
    """선택 세운 안의 월운만."""

    period: str  # '2026-06'
    ganji: str
    year: str


class SelectedDay(BaseModel):
    """택일 질의에서만 제공."""

    date: str
    ganji: str


class LlmCalendarContext(BaseModel):
    """압축 간지달력 (docs/06 calendarContext — 계층형 압축 규칙의 산출)."""

    daewoon: list[DaewoonEntry] = Field(default_factory=list)
    selected_years: list[SelectedYear] = Field(default_factory=list)
    selected_months: list[SelectedMonth] = Field(default_factory=list)
    selected_days: list[SelectedDay] = Field(default_factory=list)


class LlmLayerGrounding(BaseModel):
    """사건 후보의 기간 근거 — 어느 층위에서 포착됐는가 (D1-B, 2026-07-27).

    엔진은 `source_layers`와 억제 사유(SUPPRESS_minor_layer_only)를 이미 알고 있지만
    LLM에는 `confidence` 문자열 하나만 전달돼, "왜 신뢰도가 낮은지"를 모른 채 서술했다.
    원시 reason_codes를 통째로 넘기지 않고 **allowlist로 정규화한 값만** 전달한다
    (내부 계산 사유·shadow 코드·토큰만 늘리는 enum 배제).

    이 구조는 **설명 범위 힌트 전용**이다. 후보 자격 판정(Top-N 제외·LOCAL_TRIGGER_ONLY)은
    엔진이 P2에서 결정하며 LLM에 맡기지 않는다.
    """

    source_layers: list[str] = Field(default_factory=list)
    #: 대운·세운에 **실제 기여**가 있었는가. stack_for가 관할 상위 운을 자동으로 붙이므로
    #: '스택에 상위 운이 있다'와 '상위 운이 이 후보에 기여했다'를 혼동하면 안 된다.
    has_upper_layer_support: bool = False
    minor_layer_only: bool = False  # 월·일운에서만 포착
    confidence_adjusted: bool = False
    grounding_codes: list[str] = Field(default_factory=list)


class EntryWindowCandidate(BaseModel):
    """질문 창 전체의 진입(입사·이직) 월 후보 요약 — 두 칸 엔진 배정 전용(2026-11-20).

    `event_candidates` 는 상위 N개만 싣는다. 두 칸 배정이 그 N개만 보면 '창 안에 유력한 달이 없다'
    같은 **창 전체에 대한 주장**이 선별 순서에 좌우된다(실답 web-mwobgi4o: 98점 달 누락). 그래서
    선별 전 모집단(질문 사건 계열·점수 하한·질문 창)을 배정에 필요한 필드만 추려 따로 운반한다.
    프롬프트 본문에는 직렬화하지 않는다 — 배정 결과만 지시문으로 나간다.
    """

    event_key: EventKey
    period: str
    ganji: str = ""
    score: int = Field(ge=0, le=100)
    quality: str = ""
    direction: str = ""
    review_month: bool = False


class LlmEventCandidate(BaseModel):
    """이벤트 후보 — 간지·대운 맥락 **반드시 포함**(LLM 간지 계산 불가 보완)."""

    event_key: EventKey
    event_ko: str = ""  # 한글 라벨(taxonomy) — 답변 노출용, 내부 키 노출 방지
    period: str
    ganji: str
    daewoon_context: str
    score: int = Field(ge=0, le=100)
    signal_count: int = 0  # 동점 변별용(점수 포화 완화)
    confidence: str
    polarity: str
    # 사건 방향(길흉)+타이밍 라벨('기회·유입 · 지연' 등) — 모호한 polarity 4값 대신 또렷한 방향.
    direction: str = ""
    # v2.2.1 — 동반 신호 매트릭스: 사건명은 단일 합·십성이 아니라 신호 구성이 결정
    # (regression_2025_08: 갑기합만 보고 취업 단정 금지 — 역마+식상이면 이동 우세).
    signals_ko: list[str] = Field(default_factory=list)
    # v2.2.1 — 운 유입 글자의 일간 기준 십성 해석(해석 사전 발췌, 엔진 계산).
    incoming_note: str = ""
    # 교차 작용(2026-10-01) — 유입 십성 × 질문 도메인 기준 십성의 생극 관계 1줄(길흉과 별개의 작용
    # 방향).
    domain_interaction: str = ""
    # 표현 결(12운성 유입, 2026-09-10 daily §23 이식) — 흐름·결과 서술의 결. 문체 전용·점수 무관.
    stage_note: str = ""
    # 연애 운 결(2026-10-27) — 관계 사건 후보 기간의 일지 충·운 역할·약한 오행·십성 구절.
    # '그럴 수 있다' 수준의 서술 전용(점수·판정 비개입). 관계 도메인 질문에만 렌더.
    love_notes: list[str] = Field(default_factory=list)
    # 반복 구조 활성화(2026-10-27) — 후보 기간 간지가 원국 반복 그룹을 건드린 기록. 새 사건이 아니라
    # 구조의 기간 활성화(서술 전용, 점수·판정 비개입).
    repetition_notes: list[str] = Field(default_factory=list)
    # 운 암합(보조 자료) — 점수 미반영, 물밑·비공식 뉘앙스 참고용(2026-06-12 자료).
    amhap_notes: list[str] = Field(default_factory=list)
    # 재물 입출 형태(2026-11-07) — 재물 후보의 '들어오거나 나가는 방식' 통설 후보(서술 전용).
    wealth_form_notes: list[str] = Field(default_factory=list)
    # 유불리 주의(후보별 사실) — 천간 흉신 시기: 발생해도 계약·결실 불리(우호 단정 방지).
    # P0-2(2026-08-21) 이후 이 필드는 결실 뉘앙스 설명문 전용이다 — 검토월 문구는
    # review_month로, operational guard 문구는 operational_caution으로 분리(3중 concat 해체).
    caution_note: str = ""
    # 결실 뉘앙스 카테고리(구조화) — _ganji_result_nuance 산출값 그대로.
    # '' | 'unfavorable'(천간 흉신) | 'tonggwan'(통관 순화) | 'leak'(길신 누설) |
    # 'overflow'(용·희신 겹침 — 과함).
    # 상담 결론 의미론의 outcome 축 원천 — 텍스트 파싱 없이 판정에 쓸 수 있게 승격(P0-2).
    result_nuance: str = ""
    # 검토월 판정(G3 구조화) — True면 이동·변동 신호는 강하나 계약 유지력이 낮아
    # '실행월'이 아니라 '검토월'. 렌더 계층이 고정 문구로 노출한다(P0-2).
    review_month: bool = False
    # scoring operational rank guard 문구 — caution_note와 분리 보존(P0-2 concat 해체).
    operational_caution: str = ""
    # ── 상담 결론 arbiter 입력(P1) — 직렬화(프롬프트 텍스트)에는 노출하지 않는다 ──
    # activation/favorability: EventCandidate 이중 채널 원값(INV-C: 재합성 금지).
    activation: float = 0.0
    favorability: float = 0.0
    # quality: 사건 방향·경험 품질 원값('pressure' 등 — direction 라벨의 원천).
    quality: str = ""
    # evidence_path: reason_codes 전달(HOLD 차단 근거·결과축 코드 판별용 provenance).
    evidence_path: list[str] = Field(default_factory=list)
    # CDS-P1a — 후보 기간의 기간 내 상대 순위(monthly_overview에서 복사). 절대 강도
    # (tone_for_score)와 분리된 표현 전용 축 — arbiter의 PROCEED/HOLD 판정에 쓰지 않는다.
    period_rank: int | None = None
    period_rank_tied: bool = False
    period_rank_population: int = 0
    # 결과 유불리 밴드(유리/불리, 중립이면 빈 문자열) — 발생 가능성(score)과 분리된 길흉 채널.
    # 시험 합·불, 특수직군 길화, 퇴직 리스크, 이직 압박/기회 등이 합산된 net 유불리.
    favorability_ko: str = ""
    timeline: dict | None = None  # EventTimeline (Phase 5 E4)
    realization_score: int | None = None  # Manifestation (Phase 5 E6)
    likely_forms: list[str] = Field(default_factory=list)
    # 신살 보조 태그(SINSAL_MODIFIER_SPEC §9-2, Phase A-1) — 점수 미반영, 보조 해석 전용.
    # 후보당 ≤3(pruning). 숫자 weight 미노출(한글 강도어만). 단독 사건 근거 금지.
    sinsal_modifiers: list[LlmSinsalModifier] = Field(default_factory=list)
    # 신살 기간 채널 색채(§10-2, Phase B-2) — 숫자 없는 한글(완충/리스크/색채/질감). 발생 가능성
    # 미반영. 토큰 초과 시 캐시 prefix보다 먼저 트림되는 보조 텍스트(serialize_with_guard Tier0).
    sinsal_channel_note: str = ""
    # 총운형 반복 신호 집계(2026-07-14 총운 다변화) — 의미 클러스터 대표 후보에 보조 기간·
    # 반복 횟수를 보존한다('반복적으로 강한 신호' 정보 유실 방지). 비총운·단일 후보는 빈값.
    recurrence_note: str = ""
    # 관계 단계(MARRIAGE_TIMING_ENHANCEMENT — Production Readiness v1 Step 2). MT 신호 기반.
    # 빈값이면 MT 미발동(비-관계 후보·default 프로파일) — 렌더 시 미노출(출력 불변).
    marriage_stage: str = ""  # awareness | relationship | ""
    marriage_base_stage: str = ""  # base E4 환원
    marriage_stage_reason: list[str] = Field(default_factory=list)  # 단계 유발 MT 코드
    marriage_stage_limit: str = ""  # 승급 상한 사유(commitment_marker_absent 등)
    # B2(RELATIONSHIP_EVENT_SYSTEM 부록 B) — full evidence_path 기준 안정성 위험.
    # stage_reason은 MT 코드 전용이라 REL_CHUNG_* 등 배우자궁 충·형·파·해가 빠져
    # 출력 가드가 방향 누수를 못 보던 결함의 보완. 렌더 미노출(출력 가드 판정 전용).
    marriage_stability_risk: bool = False
    # D1-B — 기간 근거(층위). 점수·등급·순위는 이 값에 영향받지 않는다.
    layer_grounding: LlmLayerGrounding | None = None
    # P1 합 완화(2026-09-18) — 그 시점 운 간지가 원국과 맺는 합의 엔진 판정 줄(서술 전용,
    # 점수 불변). 플래그 OFF면 빈 목록(프롬프트 byte 불변).
    hap_notes: list[str] = Field(default_factory=list)
    # 사건 어휘 층(2026-09-18) — 공통 사건 유형(경쟁·경합/지연·보류/기회 유입 …) 결정론 분류.
    # 사건명·길흉 확정 아님, 서술 참고. 플래그 OFF면 빈 목록(프롬프트 byte 불변).
    process_types: list[str] = Field(default_factory=list)
    # 기회·호전 신호(P1, 2026-09-18) — 경량 기회 엔진 판정 줄(서술 참고, 성사 확정 아님).
    # 플래그 OFF면 빈 목록(프롬프트 byte 불변).
    opportunity_notes: list[str] = Field(default_factory=list)


class LlmEvidence(BaseModel):
    """근거 묶음 — 반대 근거(contradicts) 동반(단정 방지, docs/04 Retrieval 3)."""

    event_key: EventKey
    readable_paths: list[list[str]] = Field(default_factory=list)
    contradicts: list[str] = Field(default_factory=list)
    # graph rag 실효화(항목 15) — 보조 근거·해석 규칙 힌트도 프롬프트에 전달.
    supports: list[str] = Field(default_factory=list)
    interpretation_hints: list[str] = Field(default_factory=list)
    #: 이 사건에 이어진 구조(이 명식·이 기간에 성립·변동한 것만) — 렌더된 문구(2026-12-03).
    structure_links: list[str] = Field(default_factory=list)


class LlmStyleRules(BaseModel):
    """해석 제한 규칙 (docs/06 styleRules)."""

    prohibited: list[str] = Field(default_factory=list)
    templates: list[str] = Field(default_factory=list)
    tone_guide: str = ""
    llm_instruction: str = ""


class ReferenceFrame(BaseModel):
    """기준 시점 — LLM은 오늘이 언제인지 모른다(v1 [오늘 날짜] 원칙 계승)."""

    today: str  # '2026-06-11 (목)'
    this_year: str  # '2026'
    this_year_ganji: str = ""  # '丙午'
    # 오늘이 속한 절기 월운 라벨(YYYY-MM) — 양력 달과 다를 수 있다(절기 경계 직전 구간).
    # '지남' 마커 등 시제 판정의 기준 달(기계 비교용 — 반드시 bare 'YYYY-MM' 유지).
    # 미설정 시 today[:7] 양력 폴백.
    this_luck_month: str = ""  # '2026-06'
    # 현재 절기월의 사람이 읽는 상세 — 간지·양력 절기 span·진행 상태. LLM이 절기월 라벨(YYYY-MM)을
    # 캘린더월로 오인해 진행 중인 달을 '다가오는 미래'로 서술하는 것을 차단(2026-07-02 데굴님 지적).
    this_luck_month_detail: str = ""  # '2026-06 甲午월(양력 6/6~7/6 진행 중, 오늘 7/2·남은 5일)'
    question_period: str = ""  # '2026-01-01 ~ 2026-12-31'
    question_period_note: str = ""  # "질문의 '올해'는 2026년을 의미한다"


class MonthOverviewRow(BaseModel):
    """월별 요약 한 칸 — '올해운을 월별로' 류 대응(v1 monthSummaryText 계승)."""

    period: str  # '2026-03'
    ganji: str
    top_event_ko: str = ""  # 그 달 최고 신호(없으면 빈 값)
    score: int | None = None
    polarity: str = ""
    # 사건 방향(길흉)+타이밍 사용자 라벨('기회·유입 · 지연' 등) — 모호한 polarity 4값 대체.
    direction: str = ""
    # 교운(대운 교체) 근접 라벨 — 점수 cap 포화로 사라지는 교운일 가중 차이를 표면화.
    transition: str = ""
    # 창 내 상대 강도 순위(1=최강, 클램프 전 raw 가중 합 기준) — 톤이 포화돼도
    # '진짜 중요한 달'이 변별되게(절대값보다 상대 순위 신뢰 — docs/07 리스크 1).
    strength_rank: int | None = None
    # CDS-P1a(2026-08-21) — 기간 내 상대 순위 전량(competition rank). strength_rank가
    # 상위 3위 표기 전용인 것과 달리 전 월을 대상으로 하며, 동점·모집단을 함께 보존해
    # '절대 강도(tone) ≠ 상대 중요도(rank)'를 분리 표현한다. arbiter 판정 미사용(표현 전용).
    period_rank: int | None = None
    period_rank_tied: bool = False
    period_rank_population: int = 0
    # 그 달 간지의 용기신 역할 '癸水 구신·巳火 희신' — 발생 강도와 별개로 유불리
    # (구신 천간 달=계약·결실 불리)가 표에서 변별되게(2026-06-12 사용자 도메인 지식).
    luck_roles: str = ""
    # 그 달의 운 품질 등급(luck_label: '강한 용신운'/'용신운(부분)'/'혼합'/'기신운' 등) —
    # 길흉(좋은 달/부담스러운 달)은 사건 밀도가 아니라 이 운 품질이 1차 기준(길흉=용신/기신).
    # 신약 사주에 천간·지지 모두 용신인 '강한 용신운' 달은 사건이 적어도 가장 도움되는 달.
    luck_grade: str = ""
    # 발현 분기 — 그 달 우세 사건과 같은 계열(EVENT_CATEGORY)에서 같은 시점에 점수화된
    # 형제 사건(예: 이직↔이사)을 강도순으로. 한 사건으로 단정하지 않게 한다(2026-06-14).
    branch_ko: str = ""
    # 연애 운의 결 라벨(2026-10-27) — 그 달 관계 계열 후보가 하한 이상일 때만. 구절 본문은 표 아래
    # 범례에 한 번만 싣는다(같은 구절 반복 방지). 관계 도메인 질문에서만 렌더.
    love_note_labels: list[str] = Field(default_factory=list)
    love_note_texts: dict[str, str] = Field(default_factory=dict)


class PeriodFortuneSlot(BaseModel):
    """종합운 고정 슬롯 1칸 (docs/02 E9 — 엔진 확정값, LLM은 문장화만)."""

    name: str  # '돈·소비' | '재물'
    score: int = Field(ge=0, le=100)
    summary: str  # 엔진 산출 재료(수치/간지) — LLM은 이 범위로만 서술


class PeriodFortune(BaseModel):
    """특정 기간 총운 — E9 Lifestyle 슬롯 + 해당 기간 간지 grounding(엔진 확정값).

    fortune_type별로 일/월/연 총운을 담는다. 운 위계(대운>세운>월>일)에서 상위가
    형성한 기운이 하위 기간에서 사건화되며, 점수는 위계 가중 합산이다. 출력은 해당
    기간 단위 사건·조짐으로 한정하고 인생 사건의 실행·확정은 단정하지 않는다(절대원칙 3·4).
    """

    fortune_type: str  # 'daily' | 'monthly' | 'yearly'
    period_label: str  # '2026-06-12 (금)' | '2026-07' | '2026'
    ganji: str  # 해당 기간 간지(일진/월운/세운) '丁巳'
    # 절기월 안내 — 월운은 절기 경계라 양력 달과 어긋난다(예: 未월=7/7~8/6). '7월=을미월' 혼동을
    # 막으려 절기월 간지와 양력 날짜 범위를 함께 준다(2026-06-22 데굴님 제안). 비어 있으면 미표기.
    solar_month_note: str = ""
    # 같은 절기월 사실의 **사용자 노출용** 문장. solar_month_note는 LLM 지시('…혼동하지 말 것')가
    # 붙은 프롬프트 전용 문자열이라 안전 템플릿 등 사용자 직접 출력에는 이 필드만 쓴다(2026-10-13).
    solar_month_user_note: str = ""
    pillar_line: str  # 십성·십이운성·용신정렬 요약 1줄(grounding)
    luck_label: str = ""  # '강한 용신운'
    luck_summary: str = ""  # 엔진 운 요약 그대로
    relation_lines: list[str] = Field(default_factory=list)  # 형충회합(운 성립 시 의미)
    sinsal_lines: list[str] = Field(default_factory=list)  # 신살 보조·양면
    gongmang: list[str] = Field(default_factory=list)  # 공망 활성
    slots: list[PeriodFortuneSlot] = Field(default_factory=list)  # 고정 슬롯(기간별)
    # 2026-10-16 — 슬롯 점수=활성 강도 고지 + 비겁 이동 시드 × 이후 흐름 조건부 문구(서술 전용).
    slot_note: str = ""
    mobility_flow_lines: list[str] = Field(default_factory=list)
    # F8-P1(2026-10-17) — 이 기간 운 스택의 구조 배합 상태(신규 성립/강화/완화/해소) 최대 3줄,
    # 사전 문구.
    # 성립≠길흉. 사전계산 composite 의 pattern_states 를 읽기만 한다(절대원칙 9).
    pattern_change_lines: list[str] = Field(default_factory=list)
    # P0(2026-07-27) — 운 스택이 관여한 합의 구조화 의미. LLM 입력에는 '해석 고정' 줄로
    # 나가고, 생성 후 감사(relation_claim_audit)가 이 구조로 역전 서술을 판정한다.
    # 엔진 판정의 재표현일 뿐이며 여기서 계산하지 않는다(절대원칙 1).
    relation_semantics: list[RelationSemantics] = Field(default_factory=list)
    # P1(2026-07-27) — 계층형 grounding 3단 뷰. hierarchy_lines가 비어 있지 않으면
    # relation_lines 대신 **이쪽만** 렌더한다(중복 삽입 금지 — 같은 관계가 두 표현으로
    # 들어가면 LLM이 서로 다른 사실로 오인한다). luck_hierarchy는 감사 SSOT다.
    hierarchy_lines: list[str] = Field(default_factory=list)
    hierarchy_appendix: list[str] = Field(default_factory=list)
    luck_hierarchy: LuckHierarchy | None = None
    # 월주 상대 관점(2026-10-25 데굴님 승인, 별의당 강의 번역층) — 세운 전용. 월주↔세운 상대 기운
    # (월간 기준·세운 천간 기준 십성/12운성·지지/천간 관계·통근 비교)으로 '시절이 만드는 환경'을,
    # [세운:] 줄의 일간 기준 십성·운성으로 '태도'를 세워 합치라는 서술 전용 블록(점수·판정 inert).
    environment_lines: list[str] = Field(default_factory=list)
    # 단식 참고 줄(docs/17 §26-3, 2026-11-08) — "간단히 봤을 때, …" 일간×운 십성군 체감 결 1문장.
    # 점수·판정 아님, 첫 판정 뒤 한 문장 인용만 허용(개인 판정 우선). 사전 없으면 빈 문자열.
    simple_reading_line: str = ""
    # 단식 조건 줄(docs/17 §31-4, 2026-11-11) — 연 지평 전용. 엔진이 이 명식에서 확인한 조건(신강약·
    # 과다 오행)에 해당하는 문장만. '다만 이 명식에서는' 문단의 재료이며 점수·판정 아님.
    simple_condition_lines: list[str] = Field(default_factory=list)
    # 이번 기간 운 스택 간지(2026-10-25) — {'대운': '壬辰', '세운': '丙午', '월운': …, '일진': …}.
    # 관계 확정 문장의 참여 글자 층위 라벨([원국 월간 丁 + 대운 壬])과 생성 후 층위 라벨 감사가
    # 쓴다.
    stack_ganji: dict[str, str] = Field(default_factory=dict)
    # 운 도화 × 십성군 문구가 실렸으면 그 키(2026-10-13) — 노출 로그(실답 검수 경로)용.
    dohwa_text_keys: list[str] = Field(default_factory=list)


class DateMemberLine(BaseModel):
    """그룹(다인) 택일 표의 구성원 1줄(2026-11-17 데굴님 결정) — 그 구성원 명식 기준 등급·사유.

    날짜 하나에 그룹 등급을 엔진이 하나로 정하지 않고, 구성원마다 단일 택일 엔진의 등급을
    나란히 싣는다. 어느 구성원을 기준으로 고를지는 사용자가 정한다.
    """

    label: str
    recommendation: str  # recommended | acceptable | avoid
    notes: list[str] = Field(default_factory=list)
    stem_ten_god: str = ""
    branch_ten_god: str = ""
    stem_role: str = ""


class DateChoiceRow(BaseModel):
    """택일 추천 1행(E10 산출 — LLM은 그대로 인용만)."""

    date: str
    weekday: str  # '토'
    ganji: str
    score: int
    recommendation: str  # recommended | acceptable
    notes: list[str] = Field(default_factory=list)  # 손없는 날·공휴일·사유
    # 일진 천간·지지 십성과 천간 역할(2026-11-16) — 생성 후 감사(date_table_audit)가 '천간 누락'을
    # 대조하는 엔진 값. 빈 값 = 미제공(감사 건너뜀).
    stem_ten_god: str = ""
    branch_ten_god: str = ""
    stem_role: str = ""
    # 그룹(다인) 택일 — 구성원별 등급·사유 줄. 비어 있지 않으면 행 등급 대신 이 줄들을 싣는다
    # (행의 recommendation 은 '구성원 모두 추천'일 때만 recommended).
    members: list[DateMemberLine] = Field(default_factory=list)


class DateSelectionBlock(BaseModel):
    """택일 결과 블록 — 표가 있으면 회피성 답변 금지(v1 이사일 원칙 계승)."""

    purpose_ko: str
    period: str  # '2026-07-01 ~ 2026-07-31'
    # 기간 기준 안내(2026-10-04) — 사용자가 쓴 주 호칭과 실제 구간, 로또 판매 회차(일~토) 사실.
    # 엔진이 확정한 문장이며 LLM은 주 호칭·회차 경계를 바꿔 말하지 않는다. 빈 = 미사용.
    frame_notes: list[str] = Field(default_factory=list)
    # 등급 기준 안내(2026-11-16) — [추천]이 붙는 조건과, 추천 등급 날이 없을 때의 답 형태.
    # 엔진이 확정한 문장이며 LLM은 등급을 올리거나 내려 말하지 않는다. 빈 = 미사용.
    grade_notes: list[str] = Field(default_factory=list)
    # 이 표에 [추천] 등급 날이 있는가 — False 면 '추천할 것' 지시 대신 '무난한 날 안내' 지시를
    # 싣는다.
    # None = 등급 기준을 쓰지 않는 목적(종전 지시 유지).
    has_recommended: bool | None = None
    rows: list[DateChoiceRow] = Field(default_factory=list)
    avoid: list[dict] = Field(default_factory=list)  # {'date','reason'}
    cautions: list[str] = Field(default_factory=list)
    # 방위·시진(횡재·재물 택일 — 참고용, 당첨 보장 아님). {'direction','element','fit','note'} 등.
    directions: list[dict] = Field(default_factory=list)
    # 방위 시점 보정 근거 줄(2026-12-10) — 엔진 확정 문장. 빈 = 겹쳐 든 층 없음(종전 방위 그대로).
    direction_notes: list[str] = Field(default_factory=list)
    hour_fits: list[dict] = Field(default_factory=list)  # {'branch','time_range','fit','note'}
    # 그룹(다인) 이사 — 구성원 이동운 충돌·경고(M10 group_summary·member_warnings). 빈 = 단일.
    group_warnings: list[str] = Field(default_factory=list)
    # 그룹(다인) 택일의 구성원 라벨(표 순서) — 비어 있지 않으면 구성원별 풀이 표다(말미 지시 분기).
    group_members: list[str] = Field(default_factory=list)
    # 그룹(다인) 택일의 엔진 확정 보조 줄(구성원별 방위·표 밖 회피일) — 그대로 싣는다.
    group_lines: list[str] = Field(default_factory=list)
    # 이사 — 십성 이유분류 라벨 줄(천간=명분/지지=현장, 대운=장기 배경·세운=대표·월운=발동). R2.
    relocation_reasons: list[str] = Field(default_factory=list)


class PersonaBlock(BaseModel):
    """페르소나 — 문체 전용(docs/11). Phase 8.5 전까지 빈 블록."""

    config: dict = Field(default_factory=dict)
    prompt_block: str = ""
    resolved_honorific: str = ""


class PastValidationSummary(BaseModel):
    """과거 검증 요약(신뢰 형성 — 미래 예측보다 먼저)."""

    summary: str
    calibrated_confidence: float | None = None


class OutputFormatSpec(BaseModel):
    """출력 형식 지정(B14/슬롯형)."""

    type: str  # 'report' | 'ranked_dates' | 'timeline' | 'slots'
    slots: list[str] = Field(default_factory=list)


class SectionMode(BaseModel):
    """보고서 섹션 생성 모드(docs/10 — Phase 9)."""

    product_code: str  # 'RPT_FULL' | 'RPT_FOCUS'
    section_id: str
    section_title: str
    target_chars: dict[str, int] = Field(default_factory=dict)  # {'min':, 'max':}
    fixed_facts: list[str] = Field(default_factory=list)  # 선행 섹션 확정 사실 — 모순 금지


class LlmBudget(BaseModel):
    """입출력 예산 (docs/09 8장 한도와 연동)."""

    max_input_tokens: int
    max_output_chars: int


class SubjectBlock(BaseModel):
    """동반자 공동 풀이(P2a)의 대상 1명 명식 블록 — 본인/동반자 각각 compact 요약.

    본인 기준 birth_chart_summary(단일 대상 계약)와 별개로, 여러 대상을 분리 주입할 때 쓴다.
    P2a는 pairwise만(본인+동반자 1명) — 원국 구조 요약(BirthChartSummary 재사용) + 현재 운
    한 줄. 대상별 event 후보 등 정밀 산출은 후속(companion_only/P2b)로 확장한다.
    """

    subject_id: str
    role: str  # 'self' | 'companion'
    label: str
    is_primary: bool = False
    relation_to_user: str | None = None
    chart: BirthChartSummary
    current_period: str = ""  # '대운 壬辰 · 세운 丙午(2026)' 등 compact


class RelationshipContext(BaseModel):
    """공동 풀이 관계 맥락(P2a/P3a) — 어떤 조합·관계로 함께 보는지 + 관계유형별 관점 힌트.

    perspective_hints/safety_guards는 LLM '관점 제어'용이며 엔진 판단값이 아니다 —
    관계의 좋음/나쁨·우열·승패를 여기서 만들지 않는다(점수·날짜·간지 불변).
    """

    mode: str  # CompanionReadMode 값
    relation_type: str | None = None  # spouse/romance/parent_child/family/friend/coworker/…
    relation_basis: str = "unknown"  # explicit_keyword | relation_to_user | intent_domain | unknown
    perspective_hints: list[str] = Field(default_factory=list)  # 관계유형별 관점(점수 아님)
    safety_guards: list[str] = Field(default_factory=list)  # 우열·승패 단정 금지 등
    primary_subject_id: str | None = None
    companion_subject_ids: list[str] = Field(default_factory=list)
    compatibility_overlay_available: bool = False  # _compat_prompt_block 보조 존재 여부


class LlmInput(BaseModel):
    """LLM 입력 계약 전체 (docs/06 LlmInput)."""

    user_question: str
    resolved_intent: IntentJson

    birth_chart_summary: BirthChartSummary
    # ⑤ 명식 구조+해석 자료(v2.2.1) — 고정 prefix(캐시 대상)에 직렬화.
    chart_interpretation: ChartInterpretation | None = None
    calendar_context: LlmCalendarContext = Field(default_factory=LlmCalendarContext)
    event_candidates: list[LlmEventCandidate] = Field(default_factory=list)
    # 질문 기간 밖 상위 후보 — 참고 맥락 전용(메인 서술 금지 지시 동반).
    out_of_range_candidates: list[LlmEventCandidate] = Field(default_factory=list)
    no_candidates_in_period: bool = False
    #: 같은 영역 다른 사건 후보(2026-10-27) — 질문 사건 키가 아닌 같은 영역 계열 사건 중 70점 이상.
    #: 진입 시기·상담 결론 판정이 읽는 `event_candidates` 와 분리한다(별도 블록 렌더).
    family_candidates: list[LlmEventCandidate] = Field(default_factory=list)
    #: 질문 창 전체의 진입(입사·이직) 월 후보 요약(2026-11-20) — 두 칸 엔진 배정의 입력. 상위 N개
    #: 선별과 무관하게 창 전체를 담는다. 진입 사건 질문이 아니면 빈 목록(직렬화 대상 아님).
    entry_window_candidates: list[EntryWindowCandidate] = Field(default_factory=list)
    #: 대상의 교제 상태(2단계 프로필 marital → single|dating|married, 미입력 "").
    #: 같은 영역 관계 후보의 해석 분기 전용(2026-10-27) — 점수·선별 비개입, 미입력이어도
    #: 기능을 막지 않는다(원칙 11).
    relationship_status: str = ""
    #: 같은 기간 다른 영역 강신호(2026-10-27) — 질문 영역 밖 '가능성이 높습니다' 이상 후보 요약 줄.
    #: 질문 영역 후보가 없을 때 '아무 일도 없다'로 덮는 것을 막는다(주 서사 승격 금지).
    period_other_signals: list[str] = Field(default_factory=list)
    #: P2 — 후보는 있었으나 상위 근거가 없어 주요 사건 자격에서 제외된 경우.
    #: `no_candidates_in_period`와 의미가 다르다: 신호가 없는 게 아니라 자격이 없다.
    #: 둘을 섞으면 "이직운이 없습니다"로 왜곡된다.
    major_candidates_gated_out: bool = False  # 기간 내 후보 없음 → 정직한 '신호 없음' 유도
    # 총운형 선정 제외 강신호 메타(2026-07-14 not_selected_due_to_limit) — 근-최고점인데
    # 슬롯·개인화 가중에서 밀린 클러스터의 제한 언급용 한 줄들. '신호 없음' 표현 금지의
    # 근거 채널(엔진이 메타를 제공한 경우에만 제한적으로 언급 가능 — 감수 확정 방식).
    overview_dropped_notables: list[str] = Field(default_factory=list)
    # 총운 조망 모드(2026-07-14 5차) — 직렬화가 [유력 달 종합] 헤더의 우선순위 문구를
    # 분기하는 근거(총운에선 이벤트 후보 조망이 서술 골격, 달 순위는 시기 참고).
    overview_mode: bool = False
    # 달 서술 의무 면제(2026-12-28) — 무엇을 고를지 묻는 턴·앞의 이야기를 이어 묻는 턴처럼 답의
    # 축이 시기가 아닌 턴. 직렬화가 [기반 최고 달]의 '반드시 한 번 짚을 것'과 [유력 달 종합]의
    # '누락 금지'를 싣지 않고 달 순위를 시기 참고 자료로만 싣는다(실답: 이 의무가 '달별 흐름은 풀지
    # 않는다'는 지시를 눌러 같은 달 풀이가 턴마다 되풀이됐다). 달 목록·값은 그대로다.
    timeline_optional: bool = False
    # 묻는 쪽(2027-01-01) — 'favorable'|'unfavorable'|'overall'|'event_timing'|''(가르지 않음).
    # 선별이 이 쪽을 먼저 가른 뒤 그 안에서 가능성 순으로 골랐다는 표지이고, 직렬화가 [유력 달
    # 종합]의 머리말을 고르는 근거다(유리·불리 턴은 달 강도 순위를 서술 골격으로 쓰지 않는다).
    asked_side: str = ""
    # 기간 구성 줄(엔진 확정 — 질문 기간 후보 전체로 센 유리·불리 시기) — [이벤트 후보] 블록 바로
    # 앞에 싣는다.
    side_lines: list[str] = Field(default_factory=list)
    # 답 구성 지시·추천 시기 줄(엔진 확정) — 호출부가 최종 지시문 가까이(말미)에 싣는다.
    side_directives: list[str] = Field(default_factory=list)
    reference: ReferenceFrame | None = None  # 기준 시점(필수 주입 — chat 경로)
    is_followup_turn: bool = False  # 멀티턴 2턴째 이상 — 인사·재인용 절제 지시(항목 19)
    # 이전 턴에서 시스템이 이미 제시한 엔진 결과(한글화) — 턴 간 모순 방지(2026-06-12:
    # 같은 기간을 1턴 '재취업 성공'↔2턴 '공백기'로 뒤집던 결함).
    prior_claims: list[str] = Field(default_factory=list)
    # 이전 발언 원문(2026-10-01) — 이의·선택지 확인 턴에서 사용자 발화와 겹치는 시스템 답변 문장
    # (턴·극성·상태 라벨 포함). "네가 추천했잖아"에 자기 발언을 확인·정정할 근거. 비면 무헤더.
    prior_statements: list[str] = Field(default_factory=list)
    monthly_overview: list[MonthOverviewRow] = Field(default_factory=list)
    period_fortune: PeriodFortune | None = None  # 기간 총운(E9) — 일/월/연 경로
    # 복수 명시 일자(C5d, 2026-10-02) — 둘째 날 이후의 일 총운(같은 블록 형식으로 순서대로 렌더).
    # 첫 날은 period_fortune. 관계 감사는 전체 relation_semantics 합집합을 쓴다.
    extra_period_fortunes: list[PeriodFortune] = Field(default_factory=list)
    date_selection: DateSelectionBlock | None = None
    # 구조 해석 블록(질문 도메인에 맞는 원국 횡재 그릇·결혼/자산·건강 취약·부귀·시대 기운 등).
    # 이미 누출 안전 한글로 직렬화된 줄들(영문 변수·점수 비노출). 도메인 관련 시에만 채운다.
    structural_context: list[str] = Field(default_factory=list)
    # 물상(2단계 프로필) 사실 맥락 — 직업·혼인·거주·자녀 중 질문 도메인 관련 항목만(사실 서술).
    # 점수·판정 불변, 페르소나 아님. LLM이 상황에 맞게 구체화하는 근거.
    profile_facts: list[str] = Field(default_factory=list)
    # 구조 패턴 압축 태그(Step ④) — 질문 가변 suffix에 직렬화, 질문 도메인 우선 선별(top-6).
    # 길흉 미확정(polarity_mode·domain_hints만). 전체 감지는 내부 보존(비직렬화).
    detected_patterns: list[DetectedPattern] = Field(default_factory=list)
    # 능동 제안(docs/15) — 세운 의존이라 질문 가변 suffix 전용(캐시 프리픽스 금지),
    # 도메인 우선 top-2. LLM은 '고려' 수준 재서술만(판정·점수 불변).
    direction_suggestions: list[DirectionSuggestion] = Field(default_factory=list)
    # 12신살 방위 활용(docs/18) — 연지 고정 프로필 + 목적별 추천. 수동(방향 질문) 또는 능동(도메인
    # 트리거). 동적 suffix 전용(프로필·랜드마크가 대상별로 달라 프리픽스 캐시에 넣지 않는다).
    sinsal_direction: SinsalDirectionBlock | None = None
    # 삼재 흐름(docs/18 §4) — 질문 창 안의 삼재 해만(없으면 빈 목록). 맥락 신호, 점수 아님.
    samjae_context: list[str] = Field(default_factory=list)
    # 세운 12신살 결(docs/18 §9, 2026-11-21) — 띠(연지)·일지 삼합국 기준 그 해의 결. 연 총운이면
    # 그 해, 연 단위 질문이면 질문 창 연도(2년 이하). 서술 전용 보조(점수·판정 아님).
    year_sinsal_context: list[str] = Field(default_factory=list)
    # 민속 흉방(docs/19 §5) — 이사·이동·공사 질문은 전체 블록, 그 외 방향 질문은 고지 한 줄(추가
    # 정보). 개인 12신살과 별개 층. 없으면 빈 목록(무소음).
    folk_taboo_context: list[str] = Field(default_factory=list)
    # 입춘 경계(2026-11-21) — 질문 창이 양력 2월을 짧게 짚으면 입춘 날짜와 전후 세운·월운 간지·십성.
    # 세운과 연간 민속 흉방은 입춘에 바뀐다. 서술 전용(점수·판정 아님). 없으면 빈 목록.
    ipchun_context: list[str] = Field(default_factory=list)
    # 오행 보완 방향 첨언(용희기구한 × 정오행 방위, 2026-09-22) — 수동 방향 질문에만. 12신살
    # 활용 방향과 별개 층(합산 금지), 서술 전용. 능동·택일·이사 경로에는 싣지 않는다.
    yongsin_direction: YongsinDirectionNote | None = None
    # 오행 보완 색 첨언(용희기구한 × 오행 정색, 2026-10-01) — 색 질문 턴에만. 방향 첨언과 같은 모델:
    # 엔진이 허용·보류 후보를 주고 LLM은 상생 연쇄로 후보를 늘리지 않는다. 서술 전용.
    yongsin_color: YongsinColorNote | None = None
    # 오행 보완 음식 첨언(용희기구한 × 五味·식재료, 2026-10-28) — 음식·끼니 질문 턴에만. 색 첨언과
    # 같은 모델(엔진이 후보·보류를 주고 LLM은 상생 연쇄로 늘리지 않는다). 서술 전용.
    yongsin_food: YongsinFoodNote | None = None
    evidence: list[LlmEvidence] = Field(default_factory=list)
    past_validation: PastValidationSummary | None = None
    style_rules: LlmStyleRules = Field(default_factory=LlmStyleRules)
    output_format: OutputFormatSpec | None = None
    persona: PersonaBlock = Field(default_factory=PersonaBlock)
    user_profile_context: dict | None = None  # 해당 질문에 필요한 필드만(전체 주입 금지)
    section_mode: SectionMode | None = None
    # 동반자 공동 풀이(P2a) — 본인+동반자 대상별 명식 블록 분리 주입. 비면 단일 대상(기존).
    subject_blocks: list[SubjectBlock] = Field(default_factory=list)
    relationship_context: RelationshipContext | None = None
    budget: LlmBudget
