# 09. 사전계산 파이프라인 & 동적 컨텍스트 (Precompute & Topic Context)

> **이 문서의 모든 목록(상호작용 유형, 레벨 조합, 토픽 모듈, 갱신 정책)은 예시가 아니라 전체 규격이다.**
> Claude Code는 목록의 항목을 임의로 추가·삭제·축약·순서변경하지 않는다. 변경이 필요하면 구현 전에 사용자 승인을 받는다.

## 0. 설계 원칙

```
[엔진 — 결정적 계산]
  운의 복합 조합·작용을 전부 사전계산해 저장
  → 주제별 Topic Context Builder가 필요한 부분만 참조
  → 이벤트 가능성 / 시기별 성향 변화 등 동적 컨텍스트를 수치로 산출

[LLM — 문체 전용]
  완성된 동적 컨텍스트를 받아
  페르소나 어투로 "전달"만 한다
```

목적: 이사처럼 시기 × 지역오행 × 주거타입 × n명 그룹 사주가 결합되는 질의를 LLM 추론에 맡기면 thinking token이 폭발해 원가 리스크가 된다. **조합·필터·점수화는 전부 코드에서 끝내고, LLM 입력은 결론 테이블 + 근거 요약으로 제한한다.**

### LLM 금지 작업 (전체 목록 — 시스템 프롬프트와 코드 가드 양쪽에 적용)

1. 간지 계산 (원국/대운/세운/월운/일운/시진)
2. 합충형파해·공망·신살의 성립 여부 판단
3. 이벤트 점수·순위·날짜 후보의 산출 또는 변경
4. 다중 대상(그룹) 점수의 합산·비교
5. 방위/지역/주거타입 적합도 계산
6. 제공되지 않은 기간·대상에 대한 추정 답변
7. 사전(JSON)에 없는 명리 규칙의 즉석 적용

LLM 허용 작업: 제공된 수치·근거의 자연어 서술, 페르소나 어투 적용, 우선순위에 따른 서술 분량 배분, 사용자 질문 표현과의 연결.

---

## 1. 3계층 사전계산 구조

| Tier | 이름 | 내용 | 갱신 트리거 (전체) |
|---|---|---|---|
| **T0** | Static Chart Layer | 원국 4주, 지장간, 십성 매핑, 12운성, 신살, 공망, **원국 내부 상호작용 전체**, 신강약/격국/용신, Self Profile 베이스, 평생 대운 리스트 | ① 대상 등록 시 ② 출생정보 수정 시 ③ 사전 버전 변경 시 |
| **T1** | Slow Luck Layer | 대운×원국 / 세운×(원국+대운) / 월운×(원국+대운+세운) 상호작용 + 레벨간 상호작용 | 대운: 교체일·등록 시 / 세운: 입춘 경계·등록 시 / 월운: 절입일 경계·등록 시 / 사전 버전 변경 시 |
| **T2** | Daily Luck Layer | 일운×(원국+대운+세운+월운) 상호작용, 당일 활성 신호 종합 | ① 매일 00:00 KST 배치(활성 대상) ② lazy 계산+캐시(비활성 대상) ③ 사전 버전 변경 시 |

활성 대상 정의: 최근 30일 내 대화 이력이 있거나 일일운세 구독 중인 self + 그 동반자 전원. 그 외는 첫 요청 시 lazy 계산 후 당일 TTL 캐시. (전 사용자 일일 배치는 낭비 — 비용 통제 목적)

무효화 규칙: 사전(`compiled/event_graph_vX`) 버전이 바뀌면 T0~T2 전체 무효화 후 재계산. 출생정보 수정 시 해당 대상의 T0~T2 무효화.

쌍둥이 변형(docs/11 2-2): LuckComposite 키에 chartVariant를 포함한다(`subjectId` → `subjectId#variant`). **active 변형만 T1/T2를 유지**하고 비활성 변형은 T0만 보관. 변형 전환 = 출생정보 수정과 동일한 무효화·재계산 경로.

---

## 2. 상호작용 탐지 — 전체 목록 (규격)

탐지기는 아래 관계를 **모두** 검사한다. 이 표가 `relations.json`의 필수 수록 범위다.

### 2-1. 천간 관계
| 유형 | 전체 조합 |
|---|---|
| 천간합 (5) | 甲己合(土) · 乙庚合(金) · 丙辛合(水) · 丁壬合(木) · 戊癸合(火) — 모드: 합화/합반/합래/합거 |
| 천간충 (4) | 甲庚沖 · 乙辛沖 · 丙壬沖 · 丁癸沖 |

### 2-2. 지지 관계
| 유형 | 전체 조합 |
|---|---|
| 육합 (6) | 子丑(土) · 寅亥(木) · 卯戌(火) · 辰酉(金) · 巳申(水) · 午未(火) |
| 삼합 (4) | 申子辰(水) · 亥卯未(木) · 寅午戌(火) · 巳酉丑(金) — **반합(2자) 탐지 포함, 왕지 포함 여부 플래그** |
| 방합 (4) | 寅卯辰(木·東) · 巳午未(火·南) · 申酉戌(金·西) · 亥子丑(水·北) — 반합 포함 |
| 충 (6) | 子午 · 丑未 · 寅申 · 卯酉 · 辰戌 · 巳亥 |
| 형 | 寅巳申(삼형) · 丑戌未(삼형) — 부분형(2자) 탐지 포함 / 子卯(상형) / 자형: 辰辰 · 午午 · 酉酉 · 亥亥 |
| 파 (6) | 子酉 · 午卯 · 巳申 · 寅亥 · 辰丑 · 戌未 |
| 해 (6) | 子未 · 丑午 · 寅巳 · 卯辰 · 申亥 · 酉戌 |
| 원진 (6) | 子未 · 丑午 · 寅酉 · 卯申 · 辰亥 · 巳戌 — 기본 활성 |
| 암합 | 유파 차이가 큼 → **기본 비활성**, `relations.json`의 `enabled` 플래그로만 활성화. 임의 구현 금지 |

### 2-3. 구조 플래그
공망 활성(운 지지가 공망지에 해당/공망지 충발), 복음(동주 반복), 반음(충 구조의 운 재현), 병존, 간여지동, 백호/괴강 등 신살 활성 — 신살 목록은 기존 만세력 엔진의 신살 산출 결과를 그대로 사용 (재정의 금지).

### 2-4. 레벨 조합 — 전체 11종 (규격)

탐지 대상 소스 = { 원국(4주), 대운, 세운, 월운, 일운 }

```
P01 원국 내부 (주간: 년-월, 년-일, 년-시, 월-일, 월-시, 일-시)   [T0]
P02 원국 × 대운                                                  [T1]
P03 원국 × 세운                                                  [T1]
P04 원국 × 월운                                                  [T1]
P05 원국 × 일운                                                  [T2]
P06 대운 × 세운                                                  [T1]
P07 대운 × 월운                                                  [T1]
P08 대운 × 일운                                                  [T2]
P09 세운 × 월운                                                  [T1]
P10 세운 × 일운                                                  [T2]
P11 월운 × 일운                                                  [T2]
```

다자(3자 이상) 관계 — 삼합·방합·삼형은 **소스 혼합 성립을 허용**한다 (예: 원국 申 + 세운 子 + 일운 辰 = 申子辰 삼합). 탐지기는 모든 소스의 지지를 풀(pool)로 모아 3자 조합을 검사하고, 성립 시 참여 소스를 기록한다. 이것이 "운의 복합적인 조합"의 핵심이며 누락 금지.

---

## 3. LuckComposite 스키마 (저장 단위)

```typescript
/** (subjectId, level, periodKey)당 1레코드. 다운스트림 전체의 단일 참조원(SSOT). */
interface LuckComposite {
  subjectId: string;
  level: 'natal' | 'daewoon' | 'year' | 'month' | 'day';
  periodKey: string;            // 'natal' | 'DW:壬辰' | '2026' | '2026-06' | '2026-06-10'
  ganji: { stem: Stem; branch: Branch };
  parentContext: {              // 상위 레벨 간지 — LLM 입력 시 함께 전달 (계산 불가 보완)
    daewoon?: string; year?: string; month?: string;
  };
  tenGod: { stem: TenGod; branchMain: TenGod };   // 일간 기준
  twelveStage: TwelveStage;
  favorability: '용신' | '희신' | '한신' | '기신' | '구신';   // 오행 기준 판정
  interactions: InteractionHit[];                  // 2장 전체 목록 기준 탐지 결과
  structureFlags: string[];                        // 공망활성/복음/반음/병존...
  shinsalActive: string[];
  domainSignals: DomainSignal[];                   // 사전 매핑 통과 후의 도메인별 신호 합산
  dictVersion: string;
  computedAt: string;
}

interface InteractionHit {
  relationId: string;           // 'rel_甲己合'
  kind: 'stem_combine' | 'stem_clash' | 'branch_six_combine' | 'branch_three_combine'
      | 'branch_directional' | 'branch_clash' | 'branch_punish' | 'branch_break'
      | 'branch_harm' | 'wonjin' | 'self_punish' | 'structure';
  participants: { source: 'natal_year'|'natal_month'|'natal_day'|'natal_hour'
                        |'daewoon'|'year'|'month'|'day'; ganji: string }[];
  partial: boolean;             // 반합/부분형 여부
  modeCandidates: string[];     // 합화/합반/합래/합거
  baseWeight: number;
}

interface DomainSignal {        // Topic Builder가 소비하는 최소 단위
  domain: Domain;
  eventKey?: EventKey;
  weight: number;               // 보정 완료된 가중치 (favorability 반영)
  sourceInteraction: string;    // relationId 역추적용
}
```

PostgreSQL 저장 (전체 정의):

```sql
CREATE TABLE luck_composites (
  subject_id   TEXT NOT NULL,
  level        TEXT NOT NULL CHECK (level IN ('natal','daewoon','year','month','day')),
  period_key   TEXT NOT NULL,
  dict_version TEXT NOT NULL,
  payload      JSONB NOT NULL,          -- LuckComposite 직렬화
  computed_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
  PRIMARY KEY (subject_id, level, period_key, dict_version)
);
CREATE INDEX idx_lc_subject_level ON luck_composites (subject_id, level);
-- day 레벨 보존 기간: 과거 90일 / 미래 400일 외 삭제 배치 (스토리지 통제)
```

---

## 4. Topic Context Builder — 모듈 전체 목록 (규격 15종)

각 모듈은 `(subjects, period, LuckComposite[], dictionaries) => TopicContext`인 순수 함수다.
**아래 15종이 전체이며, 새 주제는 모듈 추가로만 대응한다 (기존 모듈에 분기 추가 금지).**

| # | moduleId | 담당 질의 | 참조 Composite | 전용 사전 | 산출 핵심 |
|---|---|---|---|---|---|
| M01 | love_timing | 연애+시기, 재회 | natal + year/month (대상 기간) | events/relationship | 연애 이벤트 후보 시계열 + 상대 유형 신호 |
| M02 | marriage | 결혼/이혼/재혼 | natal + daewoon + year | events/relationship | 결혼 적합 연/월 + 배우자궁 상태 |
| M03 | personality_traits | 성격/취향 + **시기별 변화** | natal + daewoon + year | trait_mapping | 기본 성향 + 기간별 활성 십성 시프트 (5장) |
| M04 | parents_fortune | 부모님운, 부모 관계 | natal 십성 축(인성=모친·편재=부친, C7 D1) + 부모 등록 시 그 사주. 궁위(년월주)는 점수 입력이 아니라 서술 보조(`_PALACE_ROLE`, C7 D4) | relation_profiles | 육친 구조 + 기간 리스크/기회 |
| M05 | children | 자녀운, 자녀 사주 | natal 십성 축(남명=관살, 여명=식상, 성별 미상=식상은 호환용 기본값·확정 해석 아님, C7 D2) + 자녀 subject. 시주는 서술 보조 | relation_profiles, events/education | 자녀 이벤트 + 부모-자녀 축 |
| M06 | workplace_relations | 직장 내 관계(상사/동료) | natal(관성·비겁) + month | relation_profiles | 갈등/협력 신호 시계열 |
| M07 | career | 취업/이직/승진/퇴사 | natal + daewoon + year + month | events/career_change | 이벤트 후보 + 타임라인 단계 |
| M08 | business | 창업/사업/동업 | natal + daewoon + year | events/wealth, relation_profiles | 사업 적합 구조 + 시기 — 선택 기준: 사건 키가 business_start/business_expansion 일 때(2026-11-03 배선 전엔 어떤 경로에서도 선택되지 않았음) |
| M09 | wealth | 재물/유산/횡재/투기 | natal + year + month (+day: 횡재) | events/wealth | 재물 흐름 + windfall 제한 신호 |
| M10 | relocation_composite | **이사 (복합)** | 그룹 전원의 month + day | events/relocation, calendar/*, region_elements, housing_rules | 7장 전체 사양 참조 |
| M11 | health | 건강/수술 시기 | natal + year + month + day(수술일) | events/health | 리스크 시기 + 회피일 |
| M12 | education_exam | 학업/시험/합격 | natal + year + month (+anchor일) | events/education | 학습 적기 + 시험일 적합 |
| M13 | bond_compare | 궁합/경쟁/랭킹 | 대상별 natal (+판정일 day) | relation_profiles | E12/E13 입력 생성 |
| M14 | past_validation | 과거 검증 | natal + 과거 daewoon/year | events/* 전체 | 과거 이벤트 후보 (역방향) |
| M15 | lifestyle | 일일/주간/연간 종합 | day/month/year composite | templates/format_slots | 고정 슬롯 점수 |

오케스트레이터 업무 분장 (재확정):

```
Conversation Layer  : 대상·맥락 확정 (docs/03 A0~A3)
Query Parser        : ParsedMessage(intents[]) 생성
Execution Planner   : intent → 호출할 모듈(M01~M15) + 기간 + 레벨 결정
Precompute Store    : LuckComposite 제공 (없으면 lazy 계산)
Topic Builder       : 동적 컨텍스트(TopicContext) 산출 — 모든 수치 확정
Context Reduction   : TopicContext를 LLM 입력 계약(docs/06)으로 압축
LLM                 : 페르소나 어투 서술만
```

---

## 5. TopicContext 표준 스키마

```typescript
interface TopicContext {
  moduleId: string;                       // 'M10'
  subjects: SubjectRef[];
  period: { start: string; end: string; granularity: string };
  calendarContext: CompressedCalendar;    // docs/06과 동일 — 간지는 항상 동반
  findings: Finding[];                    // 모듈별 핵심 산출 (점수 확정 완료)
  timeSeries?: { periodKey: string; ganji: string; score: number; signals: string[] }[];
  rankedResults?: RankedItem[];           // 택일/랭킹형
  traitShifts?: TraitShift[];             // M03 전용 (8장)
  groupAggregation?: GroupAggReport;      // 다중 대상
  evidence: EvidenceBundle[];             // Graph RAG readable path
  styleRules: StyleRules;                 // 금기/톤/단정금지
  budget: { maxInputTokens: number; maxOutputChars: number };  // 9장 거버넌스
}
```

`findings`, `rankedResults`의 모든 수치는 Topic Builder에서 확정된다. LLM 입력 이후 어떤 수치도 변하지 않는다 (정합성 검사로 검증 — docs/10 7장).

---

## 6. 시기별 성격/취향 변화 계산 (M03 사양)

원국 성향은 고정이지만, 대운·세운이 십성 분포를 일시적으로 가산해 "그 시기의 나"가 달라진다. 계산식 (전체):

```
effectiveTenGodDist(period) =
    natalDist                  × W_natal
  + daewoonContribution        × W_daewoon
  + yearContribution           × W_year

기본 가중치 (trait_mapping.json, reviewed:false — 도메인 검수 필수):
  W_natal = 1.0, W_daewoon = 0.45, W_year = 0.25
contribution = 해당 운 간지의 십성(천간 1.0 + 지지 본기 0.7) × favorability 보정(용신 +20% / 기신 -20%는 '발현 질' 플래그로만, 분포 자체는 미조정)
```

산출:

```typescript
interface TraitShift {
  periodKey: string;            // 'DW:壬辰' | '2026'
  dominantTenGods: TenGod[];    // 상위 2~3
  risingTraits: string[];       // trait_mapping 사전의 십성→성향 어휘
  fadingTraits: string[];
  qualityFlag: 'favorable' | 'pressured' | 'mixed';  // 기신 활성 시 pressured
  evidence: string[];
}
```

용도: "요즘 왜 이런 게 끌리지?", 시기별 취향 변화, 대운 교체기 성향 전환 서술. MBTI식 고정 유형화 금지 원칙(docs/02 E5)은 동일 적용.

---

## 7. 이사 Composite Resolver (M10) — 전체 사양

입력 (전체 필드):

```typescript
interface RelocationQuery {
  groupSubjects: SubjectRef[];            // 1~n명
  aggregationRule: 'householder_primary' | 'balanced' | 'protect_weakest';
  weights?: Record<string, number>;       // 구성원별 가중 (기본: 호주 0.5 / 배우자 0.3 / 기타 균등)
  period: { start: string; end: string }; // 데드라인 역산(C9) 결과 반영
  currentLocation: string;                // 방위 기준점 (필수 — 없으면 확인 질문)
  candidateDirections?: Direction[];      // 미지정 시 8방위 전부
  candidateRegions?: string[];
  housingType?: 'buy' | 'jeonse' | 'monthly' | 'new_build' | 'old_build';
  realityConstraints: string[];           // 주말만/업체 가능일 등
  chainedSchedule?: ChainStep[];          // 계약→이사 체인
}
```

처리 단계 (전체 — 순서 고정, 전부 코드 계산):

```
S1  구성원별 이동운 시계열 추출: month-level LuckComposite에서 relocation DomainSignal
S2  그룹 집계: aggregationRule + weights → groupMonthScore. 구성원별 경고(이동운 충돌) 별도 기록
S3  월 후보 확정: groupMonthScore 상위 + macro flow(대운/세운 허용) 통과 월만
S4  일 후보 생성: 후보 월 내 day-level Composite → dayExecutionScore
S5  방위 적합: direction_rules(개인 용신 오행→방위) × region_elements(후보 지역 오행)
    → 방위 미정이면 방위별 분리 산출 (단일 답 강제 금지)
S6  주거 타입 보정: housing_rules.json — buy: 문서운+재물운 가중 / jeonse·monthly: 문서운 가중
    / new_build·old_build: 보정 없음(명리 근거 부족 — 임의 규칙 발명 금지, 사전에 정의된 것만)
S7  Calendar Rule: 손없는 날, 공휴일/주말, 금기일 필터
S8  Reality Constraint 필터
S9  체인 스케줄: 데드라인 역산 → 이사 창 확정 → 계약 창 배치 (각각 S4~S8 반복)
S10 최종 랭킹 — 산출 형식:
```

```typescript
interface RelocationResult {
  recommendedPlan: {
    contractWindow?: RankedItem[];        // 체인 모드 시 — 계약일은 정관·정인 점수표로 배치(R3)
    moveDates: RankedItem[];              // 날짜별: date, ganji, finalScore,
                                          //   부분점수 5종(macro/month/day/calendar/reality),
                                          //   directionFit: Record<Direction, number>,
                                          //   memberWarnings: { subjectLabel, signal }[]
  };
  reasonProfiles: RelocationReasonProfile[];  // R2 — 십성 이유분류(해석 라벨 전용, 점수 미개입)
  groupSummary: { monthlyScores: ...; conflicts: ... };
  avoidDates: { date: string; reason: string }[];
  evidence: EvidenceBundle[];
}
```

LLM에는 `RelocationResult` + 압축 간지만 전달한다. **LLM이 받는 것은 "계산할 문제"가 아니라 "설명할 결론"이다.** 예상 입력: 2,500~4,500 토큰 (그룹 4인 기준) — 전체 간지달력 투입 대비 1/20 이하.

> **2026-11-17 개정(채팅 다인 이사 택일)**: 채팅의 다인 이사 택일 표는 S4~S10 의 그룹 일 랭킹을 쓰지 않는다 — 일 단위 실행 점수·회피일이 첫 구성원의 일진만으로 계산돼 다른 구성원의 기신 천간·충이 반영되지 않았다. 표는 구성원별 단일 택일 엔진(docs/02 E10) 결과를 날짜별로 나란히 싣고, 이 리졸버는 월 단위 구성원 이동운 엇갈림 경고(S2 `conflicts`·구성원 경고)에만 쓴다. 리졸버 자체와 리포트 경로는 그대로다. 상세 = `doc/v2_2/WINDFALL_SIGNAL_REVIEW.md` §8-2.

**이사운 고도화(R1~R4)**: 십성 이유분류(reasonProfiles — 천간=명분/지지=현장), 계약일/이삿날 분리
택일 점수표, 집/사무실 궁 분기는 `doc/v2_2/RELOCATION_ENHANCEMENT.md` 전체 사양 참조. S9 계약창은
계약일 십성 점수표(정관·정인 우대, 충 회피)로 배치한다.

---

## 8. 토큰 예산 거버넌스 (전체 한도표)

> **v2.2.1 개정 (2026-06-12, 사용자 승인)**: 해석 사전(docs/05 interpretations/) 직렬화 도입에 따라
> 입력 상한을 상향하고 thinking을 low 이하로 허용한다. **토큰 절감을 위해 풀이 품질을 희생하지 않는다.**
> 입력 증가분의 대부분은 사용자별 고정 prefix(원국·명식 해석 자료)이며 provider 프롬프트 캐시로 흡수한다
> (Gemini implicit/explicit caching, OpenAI 자동 prompt caching — 직렬화 순서 고정이 조건, docs/06).

> **출력 상한 주의(2026-06-12)**: Gemini는 `maxOutputTokens`에 **thinking 토큰 + 가시
> 출력**이 합산된다. thinking(LOW도 ~1.2k 소모)이 가시 답변을 잠식해 답변이 잘리지
> 않도록 출력 토큰 상한을 thinking+출력 합산 기준으로 잡는다. 실제 가시 답변 길이는
> 별도 `출력 글자수` + 프롬프트 길이 지시가 강제한다.

| 호출 유형 | LLM 입력 상한 | LLM 출력 상한(thinking+가시) | 가시 답변 길이 | thinking |
|---|---|---|---|---|
| 대화형 단건 응답 | 50,000 tok (고정 prefix 포함) | 5,000 tok | 1,500자 | **low 이하** |
| 대화형 — 동반자 비교·함께보기·동반자 단독 | 제한 없음(공급자 컨텍스트 한도 1,000,000) | 5,500 tok | 2,400자 | low 이하 |
| Query Parser (경량 모델) | 2,000 tok | 300 tok | — | **비활성** (분류 작업) |
| 집중 풀이 섹션 1개 | 50,000 tok | 8,000 tok | 4,500자 | low 이하 |
| 집중 풀이 섹션 — 궁합 상대 운 표 동반(RP-06·RP-07·RP-06-Y*) | 100,000 tok(집중 섹션의 두 배) | 8,000 tok | 4,500자 | low 이하 |
| 총운 풀이 섹션 1개 | 50,000 tok | 8,000 tok | 4,500자 | low 이하 |

> **대화형·풀이 섹션 50,000 상향 (2026-11-30, 데굴님 결정 — "인풋 토큰 한도는 50,000까지 증량해. 이건 AI채팅상담과 테마사주 모두 적용해줘")**: 생활 장면 어휘 2차(지지 12·60일주·오행·바라는 상대)를 고정 prefix 에 넣으면서 운영 플래그로 채팅 dry-run 17건(3명식×6질문)의 트림 전 합계(본문+예약)를 변경 전후로 쟀다. 변경 전에도 9건이 38,000 을 넘어(평균 37,009·최대 44,470tok) Tier 0 에서 신살·방위·삼재 보조층이 빠졌고 '10년 흐름' 2건은 Tier 1(후보·근거 축소)까지 갔다. 변경 뒤 평균 38,568·최대 46,199tok. 선례대로 재료 대신 상한을 올린다 — 대화형 38,000→50,000, 집중·총운 섹션 36,000→50,000, 궁합 상대 운 표 동반 섹션은 두 배 불변식으로 72,000→100,000(출력 상한·thinking 불변). e2e 회귀 예산은 '가드 − 3,000' 규칙대로 35,000→47,000. 한도를 넘는 입력에서는 생활 장면 발췌가 가장 먼저 빠진다(Tier 0-a, 같은 날).
>
> **풀이 섹션 36,000 상향 (2026-11-19, 데굴님 결정 — "상한을 증가하는 쪽으로 정리해")**: 한해 리포트(2027) Y-04 가 26,818tok 로 상한(26,000)을 넘어 생성 실패했다(job c5450c8d). 11-18 에 테마·한해 기간 섹션 전부에 붙은 '원국 구조 × 운에서 온 글자'·계절 구간·재직 기간 줄의 재현 측정을 **본문만**으로 재어(최대 24.4k) 시스템 프롬프트+페르소나(약 3.3k)를 빠뜨린 것이 원인이다 — 가드는 본문+시스템을 함께 센다. 재측정(dry-run, 운영 플래그 동일 셸, 4명식×전 상품, 본문+시스템+페르소나): 최대 29,545tok(RPT_YEAR Y-08), 26,000 초과 섹션 = Y-04·Y-08·J-06·W-07·RL-06·F-20b. 실행 시 앞 섹션 이어쓰기 문맥 약 260tok + 여유 20% → 36,000, 궁합 짝 섹션 두 배 불변식 72,000. 재료는 잘라내지 않았고 출력 상한·thinking 은 불변. 회귀 테스트 `test_report_section_token_budget_20261119.py`(본문+시스템+페르소나 기준, 기본 플래그에서 구 상한이면 Y-08 26,218tok 로 실패). **섹션 토큰 재현은 반드시 시스템+페르소나를 포함해 잰다.**

> **대화형 38,000·풀이 섹션 26,000 상향 (2026-10-27, 데굴님 결정 — "토큰 상향이 필요하다면 그렇게 진행하고, 풀이 품질을 올리는 쪽을 최우선으로")**: 실측(dry-run, 운영 플래그 동일 셸, 3명식×6질문): 채팅 트림 전 합계(본문+예약) 최대 33,096tok — 연애·이직 질문 6건 전부와 '올해 운세' 2건이 28k를 넘어 Tier 0 에서 신살 보조·방위·삼재·민속 고지와 같은 기간 다른 영역 신호가 잘리고 있었다(실답에서 2027-02 취업 신호 누락 확인). 위험 예약 2,000 + 여유 10% → 38,000. 같은 날 같은 영역 후보·다른 영역 신호는 Tier 0 트림 대상에서 뺐다(Tier 1 에서만 같은 영역 후보 3건). 리포트(3명식×6상품, 본문+시스템+페르소나 여유) 최대 21,635tok(F-20b, 한도 98%) → 26,000, 궁합 짝 섹션 두 배 불변식 52,000. 출력 상한·thinking 불변.
| 정합성 검사 LLM 패스(선택) | 8,000 tok | 500 tok | — | 비활성 |

> **풀이 섹션 상한 15,000 상향 (2026-06-27, 사용자 승인)**: 다년 테마풀이(예: 직업운 5.5년)에서 '월별 흐름' 섹션이 예측 창 전체(7개 해×12개월)를 담으면 10,000을 초과해 실패하던 문제. 월별 흐름을 축소 없이 보존하기 위해 집중·총운 섹션 입력 상한을 15,000으로 올린다. 15,000마저 넘는 극단 입력은 report 경로 Context Reduction(월별→★주목 달, 연도별→★주목 해, `report_service`)이 단계적으로 흡수한다.

> **대화형 입력 상한 20,000 상향 (2026-06-30, 사용자 승인)**: Marriage Production Readiness v1 — 관계 도메인 질문에 MT 결혼 단계 라인·출력 가드 directive가 더해지면서 대화형 단건(12,000)·동반자 비교(14,000)가 일부 초과. 두 호출을 20,000으로 올린다(MT 답변 콘텐츠는 관계 도메인 질문에만 렌더해 일반 질문은 영향 없음). 초과분은 기존대로 Context Reduction이 흡수.

가드 구현: LLM 호출 래퍼가 입력 토큰을 측정해 상한 초과 시 **호출 전 예외** → Context Reduction 재실행. 상한을 늘리는 코드 수정은 금지(사용자 승인 필요 — 본 v2.2.1 상향 및 2026-06-27 풀이 섹션 상향은 승인 완료). 모든 호출의 입출력 토큰을 로깅해 상품별 원가 대시보드에 집계하며, **캐시 적중 토큰을 별도 집계**해 실비용을 추적한다.

> **풀이 섹션 입력 상한 18,000 상향 (2026-10-08, 데굴님 승인 — "제한 토큰 상한을 통해 해결")**: 집중 풀이에서 `report_focus_section` 입력이
> 15,156tok 으로 상한(15,000)을 156tok 넘어 Context Reduction 재실행 후에도 실패했다. 같은 날 반영된 격국 정합 표기(`follow_consistency`)·화기격
> 가화 경고·용신 작동성 #6c 사유가 명식 블록에 더해진 영향이다. 재료를 잘라내지 않고 상한을 15,000→18,000 으로 올린다(출력 상한 8,000·thinking low 불변).
> **2차 상향 18,000→20,000 (같은 날, 데굴님 승인)**: 총운 `report_full_section`(1978년생, job 4540fd5b)이 18,247tok 으로 다시 초과했다.
> 같은 원칙으로 재료는 유지하고 상한만 20,000 으로 올린다(출력 상한·thinking 불변). 세 번째 초과가 나오면 상한이 아니라 명식 블록
> 압축(정합 표기·#6c 사유의 요약 표기)을 검토할 시점이다.
> **3차 상향 20,000→22,000 (2026-10-25, 데굴님 승인 — "필요하다면 토큰 상한을 증량해")**: F-11·Y-04 에 채팅 '해당 연 총운'과
> 같은 세운 grounding(`build_luck_grounding`) + 월주 상대 관점 환경 블록(`yearly_environment`, 세운 전용)을 붙였다. 신규 블록은
> 보수 추정 1,456~1,884tok(3명식)이고 직전 초과 사례(18,247tok)에 얹히면 20,000 을 넘을 수 있어, 이번은 새 재료를 **의도적으로**
> 더한 경우라 선례대로 상한을 올린다(출력 상한·thinking 불변). 측정값: F-11 본문 13.2~13.8k / Y-04 12.8~14.6k. 2026-10-08 의
> "세 번째 초과면 명식 블록 압축" 원칙은 **초과 실패**가 날 때의 기준이므로 그대로 유지한다. 궁합 상대 운 표 동반 섹션은 '집중 섹션의 두 배' 불변식(2026-10-15)에 따라 40,000→44,000.

> **e2e 회귀 예산 25,000 → 35,000 (2026-10-27)**: 가드 38,000 상향(같은 날 데굴님 결정)에 '가드 − 3,000' 규칙을 그대로 적용. 같은 영역 후보·다른 영역 신호·반복 구조 블록으로 timing_search 질문이 25,769 까지 붙었다.

> **e2e 회귀 예산 20,000 → 25,000 (2026-10-23, 데굴님 결정)**: 코드 가드(chat_single 28,000)는 그대로 두고, e2e
> `test_e2e_q1_q9`의 단건 입력 단언만 25,000으로 올린다. 공망 서술층(2026-10-23) 추가 뒤 10년 창 질문이 19,948까지
> 붙어 재료를 더 잘라내는 대신 기준선을 올린 것. 가드와 기준선의 간격 3,000은 후행 지시문·시스템 예약분이다.

> **대화형 입력 상한 28,000 상향 (2026-09-21, 데굴님 승인)**: 22,000(2026-07-22 사실 원장 상향분) 기준에서 방향 질문
> (12신살 방위 수동 블록 + 목적 16종 표 + 피할 방향 + 민속 흉방 고지, docs/19)이 시스템 프롬프트·후행 지시문 예약분과 합쳐
> 상한을 넘어 Tier 0 트림에서 민속 고지가 빠졌다(실측 payload 20.6k + 예약 ~4k). 재료를 잘라내지 않고 상한을 올린다.
> 불필요 항목 점검 결과(같은 날 데굴님 승인): 방향 질문(Q10+direction_question)은 구조 질문과 같이 사건 후보·월별 요약·유력 달·상담 계약·답변 지평·근거 경로와 도메인 토픽·건강 취약 블록을 싣지 않는다(약 8.8k 절감, docs/19 §6).

> **궁합 상대 운 표 섹션 두 배 상한 + 동반자 대화 제한 해제 (2026-10-15, 데굴님 결정)**: 애정·관계운 궁합 모드가 상대 명식의
> 운도 점수화해 RP-06·RP-07·연도별 상세 페이지에 본인·상대 표를 나란히 붙이게 되면서, 그 섹션만 `report_focus_section_pair`
> (입력 40,000 — 두 배)를 쓴다. 다른 RP 섹션·다른 테마는 20,000 그대로. 동반자가 들어간 대화(`chat_compare` — 비교·함께보기·
> 동반자 단독 질문)는 입력 제한을 두지 않는다: 가드는 원칙 9 대로 남기되 상한을 공급자 컨텍스트 한도(`llm_config` primary
> `context_limit` 1,000,000)로 맞춰 Tier 트림이 발동하지 않는다. 폴백 모델은 `context_limit` 미등록이라 실제 창이 작으면 폴백 호출에서
> 거절될 수 있다(2026-10-16 데굴님 결정: 폴백 전용 한도·추가 제한을 두지 않는다 — 수용).

> **입력 상한 = 실제 총 입력 기준 (2026-06-18 회계 보정)**: 상한은 직렬화 payload뿐 아니라 그 뒤에 덧붙는 **시스템 프롬프트 + 후행 지시문(범위·이사·취업 등)** 까지 합산한 총 입력에 적용한다. 축소(`serialize_with_guard`)는 이 오버헤드를 `reserve_tokens`로 예약받아 payload를 줄이므로, 직렬화 통과 후 지시문·시스템이 더해져 `generate_reading` 재검사에서 초과하는 회계 불일치가 없다(과거 결함: 10년 이사 질문이 payload 단독 검사만 통과 후 총 12,098tok로 초과 → 일반 오류로 마감). 상한 상수(12,000 등)는 불변.

---

## 9. 리스크 / 도메인 검수 필요 항목 (정직 기록)

1. **region_elements.json (지역오행)**: 명리학에 표준 규격이 없다. 자체 기준(지명 한자 오행/지형/방위)을 세워야 하며 전 항목 `reviewed:false`로 시작 — 사용자 검수 전 출시 금지.
2. **housing_rules.json**: 주거 타입별 보정은 학술 근거가 약하다. 문서운/재물운 연결 등 사전에 정의된 최소 규칙만 사용하고, 근거 없는 타입 보정(신축/구축 등)은 0 보정으로 둔다.
3. **암합·귀문**: 유파 차이로 기본 비활성. 활성화는 사전 플래그 + 사용자 결정.
4. **T2 일일 배치 비용**: 활성 대상 수 × 동반자 수에 비례. 초기에는 lazy 우선, 구독 기능 도입 시 배치 전환을 측정 후 결정.
5. **가중치 전반** (W_daewoon=0.45 등): 추정 초기값. cases.jsonl 누적 전까지 절대값 신뢰 금지, 상대 비교만 사용.
