// 사용자 프로필(로컬 암호화 저장) + 백엔드 응답 타입(렌더에 쓰는 부분만).

export interface SajuLocation {
  name: string;
  region: string;
  lat: number;
  lon: number;
  tz: string;
}

export interface Profile {
  gender: "male" | "female";
  calendarType: "solar" | "lunar";
  isLeapMonth: boolean;
  birthDate: string; // YYYY-MM-DD
  birthTime: string | null; // HH:MM
  timeUnknown: boolean;
  // 시간 모름 보조(2026-10-06): 대략 시간대·성향 문항으로 좁힌 추정 시진(확정 아님 — 미상 모드 유지)
  timeApprox?: ApproxBand | null;
  hourHint?: string | null; // 子~亥
  hourCandidates?: string[] | null; // 경계 당일 명식 변형 선택(그 변형의 시진들) — 보기 선택, 확정 아님
  place: SajuLocation;
}

export type ApproxBand = "새벽" | "아침" | "낮" | "저녁" | "밤";
export const APPROX_BANDS: ApproxBand[] = ["새벽", "아침", "낮", "저녁", "밤"];
export const APPROX_BAND_HOURS: Record<ApproxBand, string> = {
  새벽: "03~07시", 아침: "07~11시", 낮: "11~15시", 저녁: "15~19시", 밤: "19~03시",
};

// ── 백엔드 DTO (snake_case, /api/v2 응답·요청과 1:1) ─────────────

// 백엔드 BirthInput 직렬화의 부분집합(사주 저장·조회에 쓰는 필드).
export interface BirthInputDTO {
  calendar_type: "solar" | "lunar";
  is_leap_month?: boolean | null;
  birth_date: string; // YYYY-MM-DD
  birth_time?: string | null; // HH:MM[:SS]
  birth_time_unknown?: boolean;
  birth_time_approx?: ApproxBand | null;
  hour_branch_hint?: string | null;
  hour_branch_candidates?: string[] | null;
  birth_place_name: string;
  latitude?: number | null;
  longitude?: number | null;
  timezone?: string | null;
  gender?: "male" | "female" | "unknown" | null;
  // 시간 보정 옵션(부분 지정) — 미지정 필드는 백엔드 기본값(모두 적용)을 따른다.
  // 저장된 사주는 챗·리포트 풀이가 이 값을 그대로 쓰므로, 등록 시점의 균시차·자시 규칙이 영속된다.
  time_options?: Record<string, unknown> | null;
}

/** 자시(子時) 처리 규칙 — 백엔드 TimeCalculationOptions.ja_hour_rule 중 UI에 노출하는 값.
  - standard_zi: 정자시. 23시부터 다음 날 일주(자시 전체를 익일로). 백엔드·스펙 기본값.
  - early_late_zi: 야자시·조자시 구분. 23시대(야자시)는 당일 일주 유지, 0시대(조자시)는 그날 일주.
    시주 천간은 두 규칙 모두 일주 천간 기준 둔시법(2026-09-15 데굴님 확정).
  백엔드의 "none"은 standard_zi와 동작이 완전히 같아 UI에 노출하지 않는다. */
export type JaHourRule = "standard_zi" | "early_late_zi";
export const DEFAULT_JA_HOUR_RULE: JaHourRule = "standard_zi";
/** 자시 규칙 표시 라벨 — 진태양시 카드 체크박스와 명식 카드 배지가 같은 문구를 쓴다. */
export const JA_HOUR_RULE_LABEL: Record<JaHourRule, string> = {
  standard_zi: "정자시",
  early_late_zi: "야자시·조자시 구분",
};
export const JA_HOUR_RULE_DESC: Record<JaHourRule, string> = {
  standard_zi: "23시부터 다음 날 일주",
  early_late_zi: "자정까지 당일 일주",
};

// 계정(ID+PIN) 인증
export interface AuthToken {
  token: string;
  owner_id: string;
  login_id: string;
}

export interface AccountRecord {
  owner_id: string;
  login_id: string;
  created_at?: string | null;
}

// 페르소나 5축(계정 전역) — docs/11 5장. 백엔드 PersonaConfig와 동일 직렬화.
export interface PersonaConfig {
  counselor_gender: "female" | "male" | "neutral";
  counselor_age_band: "20s" | "30s" | "40s" | "50s" | "60s_plus";
  speech: { politeness: "jondae" | "banmal"; style: "haeyo" | "hapsyo" | "hagae" | "banmal_chae" };
  difficulty: "easy" | "standard" | "expert";
  user_honorific: {
    type: "preset" | "custom";
    preset_id?:
      | "name_nim"
      | "nim_only"
      | "name_only"
      | "neo"
      | "jane"
      | "gogaeknim"
      | "seonsaengnim"
      | null;
    custom_text?: string | null;
  };
}

export const DEFAULT_PERSONA: PersonaConfig = {
  counselor_gender: "female",
  counselor_age_band: "40s",
  speech: { politeness: "jondae", style: "haeyo" },
  difficulty: "standard",
  user_honorific: { type: "preset", preset_id: "name_nim" },
};

// 직업 상태(docs/11 3-0, 2026-11-30) — 닫힌 8종. 백엔드 게이트 입력(occupation_status)과 같은 값.
export type OccupationStatus =
  | "employee"
  | "public_official"
  | "business_owner"
  | "freelancer"
  | "student"
  | "unemployed"
  | "homemaker"
  | "retired";

// 물상해석(2단계 프로필) — docs/11 3장. 전 필드 선택.
export interface ExtendedProfile {
  occupation?: {
    // 상태(1차)·분야(선택) 중 하나는 있어야 한다(둘 다 없으면 occupation 자체를 null 로 보낸다).
    status?: OccupationStatus | null;
    category_id?: string | null; // 분야 O01~O20(O17·O18 은 종전 저장분에만 남는다)
    detail?: string | null;
    employment_form?:
      | "정규직"
      | "계약직"
      | "프리랜서"
      | "자영업"
      | "법인대표"
      | "무급가족종사"
      | null;
  } | null;
  residence?: {
    region: string;
    living_room_facing?:
      | "N"
      | "NE"
      | "E"
      | "SE"
      | "S"
      | "SW"
      | "W"
      | "NW"
      | "unknown"
      | null;
  } | null;
  marital_status?: "미혼" | "연애중" | "기혼" | "재혼" | "별거" | "이혼" | "사별" | null;
  children?: {
    count: number;
    items: Array<{
      label: string;
      gender?: "M" | "F" | null;
      birth_date?: string | null;
      registered_companion_id?: string | null;
    }>;
  } | null;
}

// 1단계 프로필(필수) — docs/11 2장.
export interface BasicProfile {
  birth_date: string;
  calendar_type: "solar" | "lunar";
  is_leap_month?: boolean;
  birth_time?: string | null;
  birth_time_unknown?: boolean;
  birth_time_approx?: "새벽" | "아침" | "낮" | "저녁" | "밤" | null;
  birth_place: { country?: string; city: string; longitude?: number | null };
  gender: "M" | "F";
  display_name: string;
}

// 사주(대상) 목록/단건 응답 — subjects 라우터.
export interface SubjectSummary {
  subject_id: string;
  owner_id: string;
  kind: "self" | "companion";
  label: string;
  aliases: string[];
  relation_to_user: string | null;
  birth: BirthInputDTO;
  gender: string | null;
  is_minor: boolean;
  subscribed: boolean;
  yongsin_registered: boolean;
  mulsang_registered: boolean;
}

// 사주 생성/수정 입력 — subjects 라우터.
export interface SubjectUpsert {
  kind?: "self" | "companion";
  label: string;
  birth: BirthInputDTO;
  gender?: string | null;
  relation_to_user?: string | null;
  aliases?: string[];
  is_minor?: boolean;
  subscribed?: boolean;
}

// 사주별 프로필(물상·용신) 응답/입력 — profile 라우터.
export interface ProfileResponse {
  subject_id: string;
  basic: BasicProfile | null;
  extended: ExtendedProfile | null;
  extended_completed_at: string | null;
  confirmed_yongsin: string | null;
}

export interface ProfileUpsert {
  basic: BasicProfile;
  extended?: ExtendedProfile | null;
  extended_completed_at?: string | null;
  confirmed_yongsin?: string | null;
}

// 미등록 즉석 상대 출생정보(intent.InlineBirth). 등록 없이 궁합 1회 분석에 쓴다.
// 좌표·timezone: 지역 피커 선택 시 함께 전송 — 백엔드 지명 시드와 무관하게 경도 보정 정확.
export interface InlineBirthDTO {
  date: string; // YYYY-MM-DD
  time?: string | null; // HH:MM, 없으면 시주 제외
  calendar_type?: "solar" | "lunar";
  gender?: "M" | "F" | null;
  birthplace?: string | null;
  latitude?: number | null;
  longitude?: number | null;
  timezone?: string | null; // IANA tz
}

// 채팅 궁합 상대(첨부) — 등록 동반자 또는 즉석 입력.
// relationType: 기준(본인)과의 관계 — RELATION_OPTIONS 값. 연인·배우자 등 대인 관계면
// 발화에 '나'가 없어도 두 사람을 함께 본다(궁합). 미지정이면 발화의 상호 술어로만 판단.
export type ChatPartner =
  | { mode: "registered"; subjectId: string; label: string; relationType?: string | null }
  | {
      mode: "inline";
      label: string;
      birth: InlineBirthDTO;
      relationType?: string | null;
    };

// 리포트(테마사주) — report 라우터.
export interface SubjectRef {
  kind: "self" | "companion" | "inline_temp" | "partial_info";
  label: string;
  companion_id?: string | null;
  inline_birth?: InlineBirthDTO | null;
  // 기준(self)과의 관계 — RELATION_OPTIONS 값. 궁합(RP) 풀이 방향에 반영(미지정=중립 톤).
  relation_type?: string | null;
  // 주 대상(self) 자신의 등록 관계 키(relation_to_user 17종) — 풀이 내역 목록 라벨용.
  // 주 대상은 계정 본인이 아닐 수 있어 kind 로 '본인'을 추정하지 않는다. ""=관계 미설정.
  relation_to_user?: string | null;
}

export interface ReportSpec {
  product_code: "RPT_FULL" | "RPT_FOCUS" | "RPT_YEAR";
  subjects: SubjectRef[];
  topic?: string | null; // FOCUS: 'career' | 'wealth' | 'compatibility' | ...
  period: { start: string; end: string };
  persona?: PersonaConfig;
  language?: "ko";
}

// 내 풀이 내역 1건(목록) — report 라우터 GET /jobs.
export interface ReportJobSubject {
  label: string;
  kind: string;
  relation_type: string | null;
  relation_label: string; // '본인' | 관계 한글 | '동반자'
}

export interface ReportJobSummary {
  job_id: string;
  status: "queued" | "running" | "completed" | "on_hold" | "failed";
  product_code: "RPT_FULL" | "RPT_FOCUS" | "RPT_YEAR";
  topic: string | null;
  subject_labels: string[];
  // 2026-10-08: 내역에서 연도·대상·관계를 구분할 수 있도록 선택값을 함께 싣는다.
  subjects?: ReportJobSubject[];
  period_start?: string | null; // 'YYYY-MM'
  period_end?: string | null;
  sections_done: number;
  sections_total: number;
  created_at: string | null;
}

export interface ReportJobStatus {
  job_id: string;
  status: "queued" | "running" | "completed" | "on_hold" | "failed";
  sections_done: number;
  sections_total: number;
  result?: unknown | null;
  error?: string | null;
  /** 작성 시점(ISO) — PDF 저장 파일명 등 내용 식별용. */
  created_at?: string | null;
}

export interface HiddenStem {
  stem: string;
  element: string;
  type: string;
  weight: number;
  ten_god: string;
}

export interface Pillar {
  stem: string;
  branch: string;
  ganji: string;
  stem_element: string;
  branch_element: string;
  stem_yinyang: string;
  branch_yinyang: string;
  stem_ten_god: string;
  branch_main_ten_god: string;
  twelve_unseong: string;
  hidden_stems: HiddenStem[];
  naeum: string | null;
  gongmang_hit: boolean;
  palace: string | null;
}

export interface StrengthResult {
  score: number;
  band: string;
  borderline: boolean;
  confidence: number;
  requires_validation: boolean;
  components: Record<string, number>;
  basis: Record<string, boolean>;
  rootedness: Record<string, unknown>;
  strong_chart_gate: Record<string, boolean>;
  has_all_elements?: boolean;
  element_presence_label?: string;
  imbalance_ratio?: number;
  element_balance_status?: string;
  band_note?: string;
  reason?: string[];
  warnings?: string[];
}

export interface ElementCandidate {
  element: string;
  score: number;
  model: string | null;
  reason: string | null;
}

export interface YongsinModel {
  model_type: string;
  label: string;
  yongsin: string | null;
  heesin: string | null;
  gisin: string | null;
  gusin: string | null;
  hansin: string | null;
  confidence: number;
  reasons: string[];
  is_auxiliary: boolean;
}

export interface YongsinAnalysis {
  status: string;
  candidate_models: YongsinModel[];
  useful_candidates: ElementCandidate[];
  unfavorable_candidates: ElementCandidate[];
  axis_weights: Record<string, number>;
  axes: Array<{ axis: string; weight: number; top_element: string; score: number }>;
  final: Record<string, string | number | null>;
  requires_validation: boolean;
  warnings: string[];
  decision_trace?: {
    problem: string;
    chosen_path: string;
    heesin_function?: string | null;
    heesin_function_ko?: string | null;
    // reason 은 기계용 코드, 화면에는 reason_ko(한글)만 쓴다.
    rejected: Array<{ element: string; model: string; score: number; reason: string; reason_ko?: string }>;
    axis_conflict?: { eokbu: string; johu: string; resolution: string } | null;
    collateral: string[];
  } | null;
}

export interface LuckPolarity {
  element: string;
  type: string; // 용신 / 기신 / 한신
  score: number;
  detail?: string;
  base_score?: number | null;
  is_void?: boolean;
  has_clash?: boolean;
  branch_label?: string;
  event_trigger?: number;
  volatility?: number;
  reliability?: number;
}

export interface LuckSinsal {
  name: string;
  polarity: string; // positive(길신) / caution(흉성) / neutral(신살)
  hidden?: boolean; // 화면 비표시(현대 자료 미사용 — 백엔드 HIDDEN_NAMES)
}

/** 삼재 단계(세운 전용) — 연지 삼합 기준 역마/육해/화개 세운. 흉운 점수가 아니라 3년 흐름 라벨. */
export interface SamjaeEvidence {
  signal: string;
  effect: "positive" | "negative" | "neutral";
  note: string;
}

export interface SamjaeInfo {
  stage: "enter" | "stay" | "exit";
  label_ko: string; // 들삼재 / 눌삼재 / 날삼재
  sinsal: string;
  sequence_index: number;
  theme_ko: string;
  basis: string;
  // quality(복/평/악) — 원국·대운·세운 작용 판정(docs/18 §4-2). 미평가면 null.
  quality?: "bok" | "normal" | "ak" | null;
  quality_label?: string | null; // 복삼재 / 평삼재 / 악삼재
  strength_label?: string | null; // 약 / 중 / 강
  stage_quality_phrase?: string | null;
  evidence?: SamjaeEvidence[];
  overlap_label?: string | null; // 대운 겹삼재 · 일지 겹삼재
}

// 민속 흉방(docs/19 §5) — 그해 지지 기준(개인 사주 무관한 공통 금기, 삼재와 별개).
// 2026-09-22: 세운 카드 배지는 이사 판정층(MOVE: 삼살·대장군)만 받는다 — 태세·세파는 동토·좌향 참고층.
// 2026-11-24: 8·24방위 범위(docs/19 §5-6) — 판정 묶음은 4방(direction) 그대로, 표기는 direction8·range_ko.
export type Direction8 = "북" | "북동" | "동" | "남동" | "남" | "남서" | "서" | "북서";
export interface FolkSpan8 {
  direction: Direction8;
  coverage: "full" | "partial"; // 그 8방위 세 칸을 모두 차지하면 full
  mountains: string[];
}
export interface FolkTabooHit {
  key: string; // samsal | daejanggun | taese | sepa | son
  name_ko: string;
  direction: "동" | "남" | "서" | "북"; // 판정 묶음용 4방
  branches: string[]; // 삼살=3지지, 대장군=왕지 1, 태세·세파=1
  direction8?: Direction8 | null; // 중심 8방위(未 태세 = 남서)
  center_mountain?: string;
  mountains?: string[]; // 차지하는 24방위 칸(시계 방향, 한 칸 15°)
  spans8?: FolkSpan8[];
  degree_from?: number | null; // 정북 0°·시계 방향
  degree_to?: number | null;
  range_ko?: string; // 엔진이 사전 템플릿으로 만든 범위 문구
  reason_ko: string;
  period: "year" | "year3" | "day";
  basis_ko: string;
  tier?: "MOVE" | "GROUND";
  mitigation_ko?: string; // 좌향 완화 문구(三煞可向不可坐 등)
  span_ko?: string; // 대장군방 3년 고정 구간('2025~2027')
}

export interface DaewoonItem {
  index: number;
  start_age: number;
  approx_start_date: string;
  approx_end_date: string;
  ganji: string;
  stem: string;
  branch: string;
  stem_ten_god: string;
  branch_ten_god: string;
  twelve_unseong: string;
  yongsin_relation: string;
  stem_effect?: LuckPolarity | null;
  branch_effect?: LuckPolarity | null;
  luck_score?: number;
  luck_label?: string;
  luck_label_code?: string;
  luck_summary?: string;
  volatility_score: number;
  pattern_changes?: string[]; // 대운 층 구조 변화(F8-P1, 성립≠길흉) — 화면 미표시, 구조 배합 흐름 종합 뷰로 대체(2026-10-19)
  relations_to_chart: string[];
  luck_sinsal?: LuckSinsal[];
  sewoon?: LuckPillar[];
}

export interface LuckPillar {
  label: string;
  period_type?: string;
  ganji: string;
  stem: string;
  branch: string;
  stem_ten_god: string;
  branch_ten_god: string;
  twelve_unseong?: string;
  yongsin_alignment: string;
  stem_effect?: LuckPolarity | null;
  branch_effect?: LuckPolarity | null;
  luck_score?: number;
  luck_label?: string;
  luck_label_code?: string;
  luck_summary?: string;
  solar_term_range?: string | null;
  luck_sinsal?: LuckSinsal[];
  samjae?: SamjaeInfo | null; // 세운(period_type=year)에만 채워진다
  pattern_changes?: string[]; // 세운·월운 — 운 적용 구조 상태 줄(F8-P1, 성립≠길흉) — 화면 미표시, 종합 뷰로 대체(2026-10-19)
  folk_taboos?: FolkTabooHit[]; // 세운 전용 — 그해 이사 판정층 흉방(삼살·대장군, 추가 정보, 점수 무관)
  folk_ground_taboos?: FolkTabooHit[]; // 세운 전용 — 참고층(태세·세파, 동토·좌향 참고 · 배지 미표시)
}

export interface LuckCycles {
  direction: string;
  start_age: number;
  current_age: number | null;
  current_daewoon_index: number | null;
  current_year?: number | null;
  current_month?: number | null;
  daewoon_table: DaewoonItem[];
  yearly_luck: LuckPillar[];
  monthly_luck: LuckPillar[];
  daily_luck: LuckPillar[];
  trace?: Record<string, unknown>;
}

export interface SinsalItem {
  name: string;
  category: string;
  position: string;
  basis: string;
  palace: string | null;
  ten_god_context: string | null;
  element_context: string | null;
  intensity: string;
  repeated: boolean;
  interpretation_tags: string[];
  hidden?: boolean; // 화면 비표시(현대 자료 미사용 — 백엔드 HIDDEN_NAMES)
}

export type CalibrationEventRating = "positive" | "negative" | "na";

export interface CalibrationEventItem {
  event_key: string;
  category: string; // career/move/affection/money/health/study
  label: string;
  expected_by_model: Record<string, string>;
}

export interface CalibrationQuestion {
  id: string;
  // ... | "event_list" | "transition_probe"(교운기 회상, CAL-P0) | "trait_probe"(성향 확인)
  question_type: string;
  year: number;
  period_label: string;
  period_range?: string;
  question_text: string;
  hint?: string; // 이 해를 묻는 이유(사용자용 부제, CAL-P3)
  ask_domains: string[];
  options: string[];
  events?: CalibrationEventItem[];
  // trait_probe 전용(CAL-P0) — 성향 대상 축·엔진 근거. 그 외 유형은 비어 있음.
  trait_target?: string | null;
  engine_basis?: string[];
  // CAL-P1 pair 전용 — A/B 두 질문이 pair_id·축을 공유한다.
  pair_id?: string | null;
  axis_type?: string | null;
  axis_id?: string | null;
  axis_element?: string | null;
}

export interface CalibrationResult {
  status: string;
  final_yongsin: string | null;
  final_heesin: string | null;
  final_gisin: string | null;
  final_gusin: string | null;
  confidence: number;
  evidence_count: number;
  match_rate: number;
  selected_model: string | null;
  explanation: string[]; // 내부 진단(개발·감수용) — 화면에는 user_summary를 쓴다
  user_summary?: string[]; // 사용자용 결과 설명(근거 한 줄·역할 의미·다음 행동, CAL-P3)
}

// 출생시간 미상 분석(12시진 후보 비교) — 시간이 있으면 null/미포함(2026-10-06).
export interface HourUnknownConsensus {
  status: "agree" | "differ";
  base: string;
  values: string[];
}

export interface HourPillarVariant {
  year_ganji: string;
  month_ganji: string;
  day_ganji: string;
  hour_branches: string[];
  is_base: boolean;
  day_master: string;
  strength_bands: string[];
  geokguks: string[];
  useful_gods: string[];
  daewoon_directions: string[];
}

export interface HourUnknownAnalysis {
  basis: string; // 'all12' | 'band:아침' | 'variant:酉戌亥' | 'hint:子'
  approx_band: string | null;
  hint_branch: string | null;
  variant_choice: string[] | null;
  pillar_variants: HourPillarVariant[];
  candidates: Array<{
    hour_branch: string;
    ganji: string;
    strength_band: string;
    geokguk: string;
    useful_gods: string;
    yongsin: string;
    daewoon_start_exact: number | null;
    structure_pattern_ids?: string[];
  }>;
  strength_band: HourUnknownConsensus;
  geokguk: HourUnknownConsensus;
  useful_gods: HourUnknownConsensus;
  // 구조 배합 후보 비교 — values = 후보에 따라 갈리는 배합 이름(구버전 응답에는 없음).
  structure_patterns?: HourUnknownConsensus | null;
  unconfirmed: string[];
  daewoon_start_range: [number, number] | null;
  boundary_warnings: string[];
  notice: string;
}

// 시주 후보 성향 문항(POST /manse/hour-traits) · 좁히기(POST /manse/hour-narrow) — 2026-10-06
export interface HourTraitStatement {
  id: string;
  source: "stem" | "branch" | "stage";
  label: string;
  text: string;
}
export interface HourTraitCandidate {
  hour_branch: string;
  ganji: string;
  time_range: string;
  stem_ten_god: string;
  branch_ten_god: string;
  twelve_stage: string;
  statements: HourTraitStatement[];
}
export interface HourTraitsResponse {
  basis: string;
  candidates: HourTraitCandidate[];
  note: string;
}
export interface HourNarrowResponse {
  ranking: Array<{
    hour_branch: string; ganji: string; time_range: string; matched: number; total: number; share: number;
  }>;
  recommended: string | null;
  confidence: "none" | "low" | "medium";
  note: string;
}

export interface ManseResult {
  chart_id: string;
  input_summary: Record<string, unknown>;
  time_correction: Record<string, unknown> | null;
  solar_term_basis: Record<string, unknown> | null;
  pillars: {
    year: Pillar;
    month: Pillar;
    day: Pillar;
    hour: Pillar | null;
    day_master: string;
    gongmang_branches: string[];
  };
  force_analysis: {
    five_elements: {
      effective_percent: Record<string, number>;
      distribution_total: Record<string, number>;
      distribution_environment: Record<string, number>;
      season_adjusted_element_strength: Record<string, number>;
      visible_percent: Record<string, number>;
      visible_percent_without_day_master: Record<string, number>;
      raw_visible: Record<string, number>;
      strongest_element: string;
      weakest_element: string;
      excessive_elements: string[];
      deficient_elements: string[];
      hidden_only_elements: Array<{
        element: string;
        sources: Array<{
          position: string;
          branch: string;
          stage: string;
          stem: string;
          element: string;
          ten_god: string;
        }>;
        label: string;
        operability: string;
      }>;
      hidden_support: Record<string, string[]>;
      display_summary: {
        deficient_visible_elements?: string[];
        warnings?: string[];
      };
    };
    ten_gods: {
      effective_percent: Record<string, number>;
      distribution: Record<string, number>;
      season_adjusted_ten_god_strength: Record<string, number>;
      visible_percent: Record<string, number>;
      visible_absent: string[];
      groups: Record<string, number>;
    };
    rooting: Record<string, unknown>;
    strength: StrengthResult;
  };
  structure_analysis: {
    interactions: Array<Record<string, unknown>>;
    amplifiers?: Array<Record<string, unknown>>;
    // 표시 전용 — 떨어져 있고 그 오행이 천간에 없어 판정에 쓰지 않는 반합(2026-12-30).
    weak_interactions?: Array<Record<string, unknown>>;
    gongmang: Record<string, unknown> | null;
  };
  geokguk: Record<string, unknown>;
  yongsin_analysis: YongsinAnalysis;
  luck_cycles: LuckCycles | null;
  calibration: { status: string; questions: CalibrationQuestion[]; note?: string } | null;
  hour_unknown?: HourUnknownAnalysis | null;
  traditional_extras: {
    sinsal: {
      full_list: SinsalItem[];
      // 천을귀인 대상 지지(일간 기준). 구버전 응답에는 없을 수 있어 optional.
      cheoneul_targets?: string[];
    } | null;
  } | null;
  // 원국 구조 배합(상관생재·재다신약·재극인 등) — 백엔드 선별본, 구버전 응답에는 없을 수 있어 optional.
  structure_patterns?: StructurePatternItem[] | null;
  // 암장 십성(암재·암관·암인·암식·암비) — 십성군이 천간·지지 본기에 없고 지장간 중기·여기에만 숨은
  // 경우. 시주 미상·해당 없음이면 빈 목록, 구버전 응답에는 없을 수 있어 optional.
  amjang_ten_gods?: AmjangTenGodItem[] | null;
  // 글자 물상(일간 × 상대 글자, 십간론 100칸) — 일간이 연·월·시 천간과 네 지지의 본기를 만나 이루는
  // 그림의 이름. 길흉 판정이 아니다. 구버전 응답에는 없을 수 있어 optional.
  stem_pair_images?: StemPairImageItem[] | null;
}

// 글자 물상 1칸(백엔드 StemPairImage).
export interface StemPairImageItem {
  name: string; // 기토탁임·독산고목 등
  hanja: string;
  day_stem: string;
  other: string; // 상대 글자(한자)
  ten_god: string;
  // 상대 글자가 놓인 자리 — kind 'stem' = 그 기둥의 천간, 'main' = 그 기둥 지지의 본기.
  spots: Array<{ pillar: string; kind: "stem" | "main"; branch?: string | null }>;
  text: string;
  note?: string | null;
  // 천간 자리가 하나라도 있으면 true(지지 본기로만 서면 false). tier_label = "천간에 드러남"·"지지에 숨음".
  exposed?: boolean;
  tier_label?: string;
}

// 암장 십성 1건 — 숨은 글자 하나(백엔드 AmjangTenGod).
export interface AmjangTenGodItem {
  group: string; // 십성군(재성·관성·인성·식상·비겁)
  name: string; // 암재·암관·암인·암식·암비
  hanja: string;
  stem: string;
  ten_god: string;
  hosts: Array<{ pillar: string; branch: string; stage: string }>;
  text: string;
  // 배우자성 군일 때만(남성 암재·여성 암관) — 같은 군의 첫 글자에 한 번.
  partner_text?: string | null;
}

// 원국 구조 배합 1건 — 길흉 미확정 구조 라벨(DetectedPattern 의 화면 노출 부분집합).
export interface StructurePatternItem {
  pattern_id: string;
  name_ko: string;
  name_hanja: string;
  family: string[];
  strength: number;
  scope: string;
  llm_tag: string;
  aliases: string[];
  evidence: string[];
  // P0 세력 보정 근거(억부 6종만, 구버전 응답에는 없음) — "표면 29%·보정 세력 37%·신약 — 뚜렷한 성립".
  basis_note?: string;
  // 구조를 이루는 두 십성 글자의 자리(생극·제어 구조만) — "월간 丙(식신) ↔ 월지 申의 본기 庚(편재): 붙어 있음(같은 기둥)".
  position_note?: string;
  // 오행으로 적힌 구조의 오행이 이 명식에서 어느 십성군인지(구버전 응답에는 없음) — "火=비겁 · 金=재성".
  chart_note?: string;
}

// 구조 배합 흐름(원국→대운→세운→월) 종합 — POST /manse/luck/pattern-timeline (F8-P1, 2026-10-17)
export interface PatternTimelineCell {
  status: "new" | "strengthened" | "weakened" | "resolved" | "unchanged";
  operating: boolean;
  label: string;
  /** 신규 성립 칸의 다리별 근거 글자 한 줄(엔진 값, 없으면 빈 문자열). */
  legs?: string;
}
export interface PatternTimelineRow {
  pattern_id: string;
  name_ko: string;
  name_hanja: string;
  transit_type: "T1" | "T2" | "T3" | "T4" | "T5";
  natal_established: boolean;
  daewoon: PatternTimelineCell | null;
  year: PatternTimelineCell | null;
  months: Array<PatternTimelineCell | null>;
  flags: string[];
  summary: string;
}
export interface PatternTimeline {
  year: number;
  hour_unknown: boolean;
  daewoon_ganji: string | null;
  year_ganji: string | null;
  month_labels: string[];
  month_ganji: string[];
  rows: PatternTimelineRow[];
  // 글자 물상(일간 × 운 글자)의 같은 해 흐름 — 구버전 응답에는 없을 수 있어 optional.
  stem_pair_rows?: StemPairTimelineRow[];
  note: string;
}
// 글자 물상 한 칸의 원국 → 대운 → 세운 → 월 흐름(백엔드 StemPairTimelineRow). 칸 label = 듦·겹쳐 듦·약해짐·멈춤.
// 운에서 칸을 세우는 글자는 운 천간뿐이다(운 지지의 본기는 세지 않는다).
export interface StemPairTimelineRow {
  other: string;
  name_ko: string;
  name_hanja: string;
  natal_established: boolean;
  daewoon: PatternTimelineCell | null;
  year: PatternTimelineCell | null;
  months: (PatternTimelineCell | null)[];
  text: string;
}

// 간지달력
export interface CalendarDay {
  date: string;
  weekday: number;
  day_ganji: string;
  day_ganji_ko: string;
  month_ganji: string;
  month_ganji_ko: string;
  year_ganji: string;
  year_ganji_ko: string;
  solar_term: string | null;
  lunar_date: string;
  is_leap_month: boolean;
  naeum: string | null;
  year_zodiac: string;
}

export interface CalendarMonth {
  year: number;
  month: number;
  days: CalendarDay[];
  solar_terms: Array<{ date: string; name: string }>;
}

// 저장된 대화 스레드(목록)
export interface ChatThreadSummary {
  thread_id: string;
  subject_label: string | null;
  subject_id?: string | null; // 바인딩 명식 — 이어보기 시 선택 명식을 이 값으로 복원(보안 점검 S4)
  title: string | null;
  updated_at: string | null;
  message_count: number;
  has_unseen?: boolean; // 미열람 완료 답변(이탈 후 복구 뱃지)
  pending?: boolean; // 생성 중인 답변 존재
}

// LLM 서비스 상태(비용 소진 일시 중단) — GET /api/v2/service/status
export interface LlmServiceStatus {
  state: "active" | "suspended";
  reason: string | null;
  suspended_at: string | null;
}

// 저장된 대화 메시지(열람·이어가기)
export interface ChatMessageDTO {
  id?: number; // 서버 메시지 id — 평가·후속 확인(delayed outcome) 키
  role: "user" | "assistant";
  text: string;
  meta?: Record<string, unknown> | null;
  created_at?: string | null;
  status?: "done" | "pending" | "error";
  seen?: boolean;
}

// 대화형 통변 (v2.2 — /api/v2/chat)
export interface ChatApiResponse {
  // 'suspended' = LLM 비용 소진 일시 중단(즉시 안내, 2026-10-06)
  status: "answered" | "pending" | "dry_run" | "policy" | "too_broad" | "need_subject" | "suspended";
  answer: string | null;
  // 'pending' 응답 — 백그라운드 생성 중인 답변 메시지 id(폴링 키)
  message_id?: number | null;
  candidate_count: number;
  input_tokens: number | null;
  thread_id: string | null;
  turn_no: number | null;
  repeated: boolean;
  product_suggestion: {
    products: string[];
    reason: string;
    note: string;
  } | null;
}

// ── 채팅 평가·후속 확인(LIFE_EVENT_INFERENCE §4.1 ②③, 2026-10-24) ──
export interface FollowupCandidate {
  event_key: string;
  event_ko: string;
  period: string; // 'YYYY' | 'YYYY-MM'(절기월)
  score?: number;
}
export interface FollowupPrompt {
  message_id: number | null;
  thread_id: string | null;
  asked_at: string | null;
  title: string | null;
  question: string;
  candidates: FollowupCandidate[];
}
export type FollowupOutcome = "confirmed" | "not_happened" | "unknown";
export interface CalibrationStatus {
  has_events: boolean;
  confirmed: number;
  not_happened: number;
  last_submitted_at: string | null;
  stale: boolean;
  suggested_mode: "initial" | "refresh" | null;
}

// ── 현실 신호 캘리브레이션 (Life Event Inference §5) ─────────────
export interface RealityCalibrationEvent {
  event_key: string;
  label: string;
}
export interface RealityCalibrationYear {
  year: number;
  ganji: string;
  salience: number;
  daewoon_transition: boolean;
  events: RealityCalibrationEvent[];
  age?: number | null; // 만 나이(CAL-R1)
  band_ko?: string; // 생애 구간 라벨(사회초년기 등)
  hint?: string; // 이 해를 묻는 이유
}
export interface RealityCalibrationSubmitResult {
  stored: number;
  confirmed: number;
  not_happened: number;
  years_answered: number;
  summary: string[]; // 사용자용 요약(템플릿 문장)
}
export interface RealityCalibrationQuestionSet {
  subject_id: string | null;
  years: RealityCalibrationYear[];
  note: string;
  prior?: RealityCalibrationYearAnswer[]; // 이전 제출 답변(수정 모드 프리필) — 없으면 신규
}
export interface OccurredEventInput {
  event_key: string;
  month?: number | null; // 발생 월(기억나는 경우만)
  experience?: string | null; // 그 일이 어땠나(ExperienceRating) — 선택(docs/14)
  intensity?: number | null; // 강도 1~3 — 선택
}
export interface RealityCalibrationYearAnswer {
  year: number;
  occurred: OccurredEventInput[];
  none_of_them: boolean;
  overall_rating?: string; // 그 해 전체 체감(ExperienceRating 7상태) — 선택
  domain_ratings?: Record<string, string>; // 영역별 체감(domain → ExperienceRating) — 선택
}

// ── 직장 이력(EMPLOYMENT_HISTORY_CALIBRATION.md §4) — 자격득실 수준 입퇴사 월일, 전부 선택 ──
export type EmploymentNature = "regular" | "dispatch" | "intern" | "military" | "conversion";
export type EmploymentChannel = "direct" | "offer" | "referral" | "conversion";
export type EmploymentExitReason = "voluntary" | "involuntary" | "contract_end";
export interface EmploymentHistoryEntry {
  date: string; // 'YYYY-MM-DD' 또는 'YYYY-MM'(일 미상)
  kind: "entry" | "exit" | "conversion";
  org?: string | null; // 표시용 이름(선택) — 풀이 문장에는 쓰이지 않는다
  nature: EmploymentNature;
  channel?: EmploymentChannel | null; // 입사 통로(입사 행만)
  exit_reason?: EmploymentExitReason | null; // 퇴사 사유(퇴사 행만)
  group?: string | null; // 같은 직장 묶기(파견→전환 등)
  note?: string | null;
}
export interface EmploymentHistoryView {
  subject_id: string;
  entries: EmploymentHistoryEntry[];
}
export interface EmploymentHistorySubmitResult {
  stored: number;
  entries: number;
  superseded: number;
  summary: string[];
}
