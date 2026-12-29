# 13. 구조 패턴(Structure Pattern) 계층 설계 — P0 초안

> 상태: **초안(draft) — 미승인**. 이 문서는 코드/사전 생성 전 사용자 확정을 위한 설계안이다.
> 근거 자료: 사용자 제공 "명리 구조 용어 카탈로그"(§1~15). 개발 순서는 `07_ROADMAP_TASKS.md`에 편입 예정.

## 0. 목적과 위치

십성 간 **관계 구조 라벨**(식신생재·상관견관·재극인·관인상생 등)을 **일관된 Pattern 객체로 감지·명명하고, 압축 설명 태그로 LLM에 공급**하는 얇은 계층을 신설한다.

- **새 판정 엔진이 아니다.** 감지의 원재료(파격 8종, 합화 판정, 용신·operability, 십성 분포, 관계 그래프)는 이미 `manse_analysis`/`saju_engines`에 존재한다. 이 계층은 그 결과를 **표준 pattern_id로 재라벨링(어댑터)** 하고, 부족한 관계만 신규 감지한다.
- **왜 필요한가**: 현재 관계 라벨이 `exam_outcome_patterns.json`(시험 도메인) 등에 파편적으로 갇혀 있어 재사용·일관성이 없다. 도메인 무관한 단일 사전으로 승격한다.

### 준수 원칙 (CLAUDE.md)

- **원칙 1·4**: 패턴 성립·강도·길흉은 코드가 계산한다. LLM은 압축 설명만 자연어화(`llm_usage: "explanation_tag_only"`).
- **원칙 2**: 전체 사전 투입 금지. 감지된 패턴만 발췌해 LLM 입력에 넣는다.
- **원칙 3·8**: 패턴은 사건·승부 확정어가 아니다. 도메인 후보(`domain_hints`)와 방향 모드(`polarity_mode`)로만 표현.
- **자료 §14 핵심**: 패턴 ≠ 사건 확정. `관인상생 ≠ 취업 확정`. 도메인 힌트로만.

## 1. 아키텍처 (3단계)

```
[감지 원재료] (기존)                     [신규 계층]                    [출력]
GeokgukEvaluation.failures[]  ──┐
StructureAnalysis(합화)         ──┤
AggregatedYongsinResult         ──┼──► pattern_detector  ──► DetectedPattern[]  ──► LLM 입력
십성 분포 / TenGodPair          ──┤    (순수 함수, 어댑터)      + structure_patterns.json     (chartInterpretation
관계 그래프(합충형파해)         ──┘                              (압축 설명·domain_hints)        .detected_patterns[])
```

1. **`structure_patterns.json`** (신규 사전) — 패턴 정의 + 압축 설명. families 9종.
2. **`pattern_detector`** (신규 순수 함수) — `(구조분석, 격국, 용신, 십성분포, 관계그래프) → List[DetectedPattern]`.
3. **LLM 입력 계약 확장** — `chartInterpretation.detected_patterns[]` (docs/06 §12).

## 2. families (자료 §15)

| family | 의미 | 대표 |
|---|---|---|
| `generation_flow` | 기운이 한 방향으로 이어짐 | 식신생재, 관인상생 |
| `mediation` | 극·충을 중간 오행/십성이 통관 | 살인상생, 관인상생 |
| `control` | 흉·강한 압박을 제어 | 식신제살, 관살유제 |
| `conflict` | 한 십성이 다른 십성을 깸 | 상관견관, 재극인 |
| `overload` | 특정 십성 과다/혼잡 | 재다신약, 관살혼잡 |
| `combination_clash` | 운에서 사건 발동 방식 | 합거, 충개, 입묘 |
| `geguk` | 사주 전체 구조명 | 정관격, 종재격 |
| `element_image` | 오행 조합 물상·조후 | (P1) 목화통명 |
| `mixed_structure` | 정·편 혼재 | 관살혼잡(중복 소속 허용) |

## 3. 사전 스키마 — `dictionaries/structure_patterns.json`

기존 `exam_outcome_patterns.json` 헤더 관례(`schema`/`reviewed`/`purpose`)와 십성 로마자 enum(`ZHENGGUAN`, `QISHA` 등)을 따른다.

```jsonc
{
  "schema": "structure_patterns.v1",
  "reviewed": false,
  "purpose": "십성 관계 구조 라벨을 도메인 무관 단일 사전으로 정의. 감지 강도는 엔진이 계산하고, 여기서는 정의·압축설명·도메인힌트·방향모드만 둔다. 사건·길흉 확정 금지(자료 §14, 절대원칙 1·3·4).",
  "polarity_modes": ["favorable", "unfavorable", "depends_on_yonggi_and_control", "context_only"],
  "patterns": [
    {
      "pattern_id": "GWAN_IN_SANGSAENG",
      "name_ko": "관인상생",
      "name_hanja": "官印相生",
      "family": ["generation_flow", "mediation"],
      "structure": "authority -> resource -> day_master",
      "ten_god_chain": ["ZHENGGUAN", "ZHENGYIN"],
      "evidence": ["관성 존재", "인성 존재", "관→인 상생 접촉(천간/지지)", "인→일간 연결", "월령/투간/통근 중 1+ 활성"],
      "domain_hints": ["career_stability", "license_exam", "promotion", "contract_support"],
      "polarity_mode": "depends_on_yonggi_and_control",
      "severity_inputs": ["신강약", "용기신", "월령", "투간", "통근", "합충", "공망", "operability"],
      "detector_source": "adapter:yongsin.resource_model + relation_graph",
      "llm_usage": "explanation_tag_only",
      "llm_tag": "관인상생: 직장·제도·직책이 자격·문서·후견을 통해 나를 돕는 통관 구조"
    }
    // ... P0 전체 (아래 §5 목록)
  ]
}
```

**필드 규격**
- `pattern_id`: 로마자 대문자 스네이크. `exam_outcome_patterns`의 한글 `pattern` 키와 매핑 테이블 유지(중복 정의 방지).
- `structure`: 십성 그룹(peer/output/wealth/authority/resource) 기준 정규화 관계식. `->` 상생, `X` 극.
- `polarity_mode`: **길흉을 사전이 확정하지 않는다.** 엔진이 용신/operability로 최종 방향 부여.
- `detector_source`: `adapter:<기존 감지기>` 또는 `new:<신규 규칙>`. 재사용 여부를 명시해 중복 구현 차단.
- `llm_tag`: 자료 §14-5의 1:1 압축 설명 문자열. LLM에 그대로 전달.

## 4. 감지기 — `pattern_detector` (신규 순수 함수)

```python
def detect_structure_patterns(
    structure: StructureAnalysis,       # 합충형파해 + 합화 판정
    geokguk: GeokgukResult,             # failures[](파격 8종) + special_pattern
    yongsin: AggregatedYongsinResult,   # 용기신 역할 + operability
    ten_god_dist: TenGodDistribution,   # 십성 분포/과다
    relations: list[RelationEdge],      # 원국+운 관계 그래프
    patterns_dict: StructurePatternDict,
) -> list[DetectedPattern]:
    """구조 패턴 감지. 순수 함수 (input, dict) -> output. 길흉 미확정."""
```

`DetectedPattern` (shared_types 신규):

```python
class DetectedPattern(BaseModel):
    pattern_id: str
    name_ko: str
    strength: float          # 0~1 성립 강도(월령·투간·통근·위치·합충·공망·운반복)
    polarity: EventPolarity  # 엔진이 용기신/operability 참조해 부여 (사전 아님)
    scope: Literal["natal", "luck", "natal_luck"]
    evidence_refs: list[str] # 근거 글자/관계 id (Graph RAG 경로와 연결)
    llm_tag: str             # 사전에서 승계
```

**어댑터 매핑 (기존 감지기 재사용 — 신규 구현 최소화)**

| pattern_id | detector_source | 기존 감지 위치 |
|---|---|---|
| SANGGWAN_GYEONGWAN(상관견관) | adapter | `geokguk_eval._detect_failures` → `shangguan_attacks_officer` |
| GWANSAL_HONJAP(관살혼잡) | adapter | 동 → `mixed_officer_killing` |
| GWANDA_SINYAK(관다신약) | adapter | 동 → `killing_overwhelms_weak` |
| JAEDA_SINYAK(재다신약) | adapter | 동 → `wealth_overwhelms_weak` + `yongsin._jaeda_sinyak` |
| PYEONIN_DOSIK(편인도식) | adapter | 동 → `pyeonin_dosik` |
| GUNGEOP_JAENGJAE(군겁쟁재) | adapter | 동 → `bigyeob_jaengjae` |
| SIKSIN_JESAL(식신제살) | adapter | `yongsin._DAMAGE_REPAIR` → output remedy |
| 합거/합반/충동/충개/입묘/개고 | adapter | `hap_lines`, `relations.py`, `wealth_capacity`(충개고), `structural_context`(입묘) |
| 격국 P0 8종 | adapter | `GeokgukResult.main_structure` / `special_pattern` |
| 식신생재/상관생재/식상생재/재생관/관인상생/살인상생/재생살 | **일부 new** | 관계그래프에서 십성 상생 접촉 신규 감지(exam 사전 로직 일반화) |
| 관살유제/관살무제/인다신약/비겁탈재 | **일부 new** | 제어 성립 여부·인성 과다·비겁의 재 탈취 신규 규칙 |

## 5. P0 패턴 카탈로그 (자료 §13 P0 전체)

성립 조건은 §4 severity_inputs로 강도화한다. 방향은 전부 엔진 판정(사전 확정 금지).

- **생흐름(generation_flow)**: 식신생재(SIKSIN_SAENGJAE), 상관생재(SANGGWAN_SAENGJAE), 식상생재(SIKSANG_SAENGJAE), 재생관(JAE_SAENGGWAN), 관인상생(GWAN_IN_SANGSAENG), 살인상생(SAL_IN_SANGSAENG)
- **제어(control)**: 식신제살(SIKSIN_JESAL), 상관제살(SANGGWAN_JESAL), 관살유제(GWANSAL_YUJE), 관살무제(GWANSAL_MUJE)
- **충돌(conflict)**: 상관견관(SANGGWAN_GYEONGWAN), 재극인(JAE_GEUGIN), 편인도식(PYEONIN_DOSIK), 군겁쟁재(GUNGEOP_JAENGJAE), 비겁탈재(BIGEOP_TALJAE), 재생살(JAE_SAENGSAL)
- **과다(overload)**: 재다신약(JAEDA_SINYAK), 관다신약(GWANDA_SINYAK), 인다신약(INDA_SINYAK), 관살혼잡(GWANSAL_HONJAP)
- **합충(combination_clash)**: 합래(HAPRAE), 합거(HAPGEO), 합반(HAPBAN), 충동(CHUNGDONG), 충개(CHUNGGAE), 입묘(IPMYO), 개고(GAEGO)
- **격국(geguk)**: 정관격, 칠살격, 식신격, 상관격, 정인격, 편인격, 종재격, 종살격

> 재생살은 자료 §4에서 흉 계열이나 "돈 때문에 망한다"가 아니라 **목표·금전 부담을 감당할 보조성 부족**으로 안전 표현(자료 §4 주). polarity_mode=`depends_on_yonggi_and_control`.

## 6. LLM 입력 계약 확장 (docs/06 §12) — 구현 반영

`ChartInterpretation.detected_patterns: list[DetectedPattern]` 추가(전체 사전 금지, 감지분만).

**배치(F1 개정)**: `ChartInterpretation`은 바이트 단위 동일해야 하는 **캐시 프리픽스**라 질문 도메인 필터를 넣을 수 없다. 따라서 detected_patterns는 `LlmInput.detected_patterns`(**질문 가변 필드**)로 두고 `serialize_llm_input`의 **suffix**([기준 시점] 이하, [근거 경로] 직전)에 직렬화한다. 이로써 도메인 필터가 실제로 동작하며 프리픽스 캐시는 그대로 보존된다.

- `select_llm_patterns(all, domains=None, max_count=6)`: `domains`(질문 도메인의 EventKeyV2 집합)가 겹치는 패턴을 앞으로 정렬(soft filter — 매칭이 6개 미만이면 strength 순으로 채워 빈 목록 방지). `domains=None`(일반 질문)이면 strength desc.
- 도메인 매핑: `context_reducer._DOMAIN_EVENT_KEYS` (Domain enum career/wealth/… → EventKeyV2 집합). `build_llm_input`이 `intent.domains`에서 집합을 만들어 선별.
- 내부 전체 감지(`detect_structure_patterns`)는 보존, LLM 노출은 상위 6개만(내부/노출 분리).
- 직렬화: `_append_structure_patterns`가 suffix에 `[구조 패턴 — 설명 태그]` 블록(토큰 가드 후순위). llm_tag만 노출.
- 지시: `_STRUCTURE_PATTERN_INSTRUCTION`(감지분 있을 때만) — "구조 라벨일 뿐 사건·길흉 확정 아님".

**소비 경로(2곳 모두 배선)**:
- **AI 채팅 상담**(`chat_service`→`build_llm_input`): 질문 도메인으로 필터한 상위 6개를 suffix에.
- **테마 사주/리포트 상품**(`report_service.build_section_context`): 섹션별 주입 — 원국 섹션은 도메인 무관 상위 N, 도메인 섹션(`_SECTION_DOMAIN`)은 해당 도메인 우선 선별. 과거·메타 섹션은 생략(반복 방지). `_ReportData.detected_patterns`에 1회 감지 후 섹션마다 `select_llm_patterns`. (주의: F1에서 프리픽스→suffix 이전 시 리포트가 `serialize_chart_prefix`만 써 누락됐던 것을 이때 배선.)

## 7. 파이프라인·검증 (CLAUDE.md 원칙 5)

1. `structure_patterns.json` 작성 → `scripts/validate_dictionaries` 스키마·중복 pattern_id·enum 검증.
2. `compile` 스냅샷(`compiled/structure_patterns_v1.0.0.json`).
3. 회귀 픽스처: `tests/fixtures`의 명식에서 예상 pattern_id 집합 검증. 2025-08 회귀 케이스(정관합 단독 단정 금지) 포함.
4. `pytest` + `ruff` + `mypy` clean.

## 8. 확정 결정 (2026-07-02 사용자 승인)

1. **패턴 저장 위치** = `dictionaries/structure_patterns.json` (루트, 도메인 무관 공용 사전).
2. **exam_outcome_patterns.json 통합** = 관계/구조 패턴 정의는 structure_patterns로 **이관(중복 정의 금지)**. exam 사전에는 `pattern_id` 참조 + 시험 도메인 전용 `fav_delta`/`domain_usage`/`exam_specific_notes`만 남긴다.
3. **strength 공식** = 격국 `score_candidate`의 7인자 재사용. **단 strength는 "패턴 성립 강도"로만 사용** — favorability/confidence/길흉을 직접 바꾸지 않는다. 길흉은 기존 용신/기신/operability 계층에서만 부여.
4. **detected_patterns 상한** = 기본 6개 + 질문 도메인 필터. **내부 전체(`all_detected_patterns`)와 LLM 노출(`chartInterpretation.detected_patterns[]` 최대 6개)을 분리** — 회귀 검증(전체 보존)과 토큰 가드(6개) 동시 충족.

## 9. 불변 가드 (이번 작업 = explanation 강화용 inert 확장)

- `structure_patterns.json`은 **구조 사전이지 길흉 사전이 아니다**. `polarity_mode`는 두되 최종 길흉값을 사전에 고정하지 않는다.
- **기존 감지기 재사용 우선.** 신규 구현은 P0에서 정말 없는 패턴만 최소 구현(§4 "일부 new" 항목).
- **패턴 감지는 event label을 생성하지 않는다.** `domain_hints`(후보 힌트)만 제공. 예: `상관견관 → career_change 확정 금지`, `[career_change, contract_document, legal_conflict]` 후보만. `domain_hints` 값은 EventKeyV2(21종)에 정렬.
- `llm_tag`는 **120자 내외**. 토큰 가드에서 본문을 밀어내지 않도록 **후순위**로 처리(초과 시 우선 절삭 대상).
- **회귀 우선순위**: 기존 score/confidence/favorability/event_count **불변** 확인이 1순위. 본 작업은 새 설명 필드 추가일 뿐 기존 수치 파이프라인을 건드리지 않는다.

## 10. 진행 상태 (각 단계 독립 커밋) — 2026-07-02 완료

- [x] ① `structure_patterns.json` P0 35종 + 설계 문서.
- [x] ② `DetectedPattern` 타입 + `detect_structure_patterns()` 어댑터(+`select_llm_patterns`). 충개/입묘/개고는 묘고 신호 배선 필요 → 후속.
- [x] ③ validate(SCHEMA_BY_PATH+lint)/compile(compiled/structure_patterns_v1.0.0.json, 스냅샷 우선 로드) + 회귀 픽스처(3차트 감지 집합 고정).
- [x] ④ LLM 입력 배선: 최초 `ChartInterpretation.detected_patterns`(캐시 프리픽스)로 구현.
- [x] **F1(도메인 필터 실동작)**: `LlmInput.detected_patterns`(질문 가변)로 이전 + suffix 직렬화 + `_DOMAIN_EVENT_KEYS` 도메인 우선 선별. 프리픽스 캐시 보존, 재물↔직업 질문에서 노출/순서 상이(통합 테스트 검증). inert — 전체 green.

### 후속
- [x] **F12(2026-12-24, 종강격 항목 — 데굴님 "그래 진행하고, 앞서 찾았던 오류 등도 모두 함께 진행해줘")**: 사전 158종, 스냅샷 v1.4.3. `JONGGANG_GYEOK`(從强格, family geguk) — 전왕 신호(`special_pattern` type dominant) 가운데 압도하는 오행이 일간을 생하는 인성일 때(`dominant_kind` resource)의 이름이다. 종전에는 압도 오행의 이름을 그대로 써서 癸 일간·金 압도 명식이 '종혁격'으로 나갔다(일행득기 5종은 일간과 같은 오행이 압도할 때의 이름). 일간과 같은 오행이 압도하면(`dominant_kind` peer) 종전 5종 이름 그대로다. 식상·재성·관살이 압도하는 명식은 전왕 신호를 내지 않는다 (일간 쪽 세력이 아니므로 종격 검사로 넘어간다 — 전제 함수 `strength/dominant_check.dominant_kind`, 격국·용신 공용). 판정(신강약·정격·용희기구한·성패 점수·운 구조 표지가 서는 운)은 그대로이고 이름·문구·모델 라벨만 바뀐다. 성립 조건표(`pattern_conditions`)·운 상태 판정(`pattern_transit`)에는 넣지 않았다(전왕 5종과 같은 취급).
- [x] **F13(2026-12-24, 오행 구조의 십성 표기 — 데굴님 "그래 제안대로 진행할께")**: 오행과 십성은 별개 축이다 — 같은 화다금삭도 丁 일간에게는 비겁(火)이 재성(金)을 녹이는 구조이고 庚 일간에게는 관성(火)이 일간(金)을 녹이는 구조다. ① 사전: 오행 과다 7종(토다금매·수다목부·목다토붕·화다금삭·금다목절·토다수탁·수다화멸)의 `llm_tag` 에 한 일간에서만 맞는 십성 낱말('관살·열기 과다로', '인성·현실 과다로', '일간 기반이')이 고정돼 있던 것을 오행 낱말로 바꿨다(뜻은 그대로, 스냅샷 v1.4.3 에 함께 실음 — 표본 600명식 가운데 채팅 기본 선별 기준 22.5% 가 이 명식과 다른 십성 낱말을 받고 있었다). ② 엔진: `DetectedPattern.chart_note` 신설 — `structure_patterns.element_chart_note` 가 사전 관계식(`structure`)에 적힌 오행을 일간 오행 기준 십성군으로 옮겨 `火=비겁 · 金=재성` 꼴로 채운다. 대상은 family 에 `element_image` 가 있고 관계식에 오행 글자가 둘 이상인 구조(몸의 부담 `health_burden` 과 천간 글자로만 적힌 구조는 제외). `llm_line`·4단 서술 줄은 `[이 명식: …]` 으로, 만세력 화면 구조 배합 줄은 `(이 명식: …)` 으로 싣는다. 일간 오행에서 바로 나오는 계산값이며 성립·세기·길흉 판정은 그대로다. 검사: `tests/unit/test_relation_labels_20261224.py`(오행 과다 20종 문구에 십성 낱말 없음 · 일간별 표기).
- [x] **F14(2026-12-24, 십성 사슬 구조의 오행 쌍 표기 — 데굴님 "모두 제안대로 진행해")**: F13 의 반대 방향이다 — 십성으로 적힌 구조(식상생재·재극인 등)에는 오행이 없어, 같은 식상생재가 己 일간에게는 金 식상 → 水 재성이고 甲 일간에게는 火 식상 → 土 재성이라는 점이 전해지지 않았다. `ten_god_element.chain_chart_note` 가 사전 관계식(`structure`)에서 `->`(낳음)·` X `(누름)로 이어진 십성군 마디를 읽어, 일간 오행에서 각 군의 오행을 구하고 이웃한 두 마디의 오행 生·克을 `interpretations/element_pair_flow.json` 의 낱말로 적는다 — `金 식상 → 水 재성 — 흘러 쓰인다`, 누르는 쌍은 `火 비겁 → 金 재성 — 달군다(지나치면 녹는다)`, 마디가 셋이면 ` · ` 로 잇고 일간은 `일간` 으로 적는다(`木 관성 → 火 인성 — 드러난다 · 火 인성 → 土 일간 — 자리 잡는다`). 방향은 오행이 정한다(관계식에 `resource(excess) X by wealth` 처럼 눌리는 쪽이 먼저 적혀도 누르는 쪽이 앞). 대상은 관계식에 `->`·` X ` 가 있고 마디마다 십성군 낱말이 하나씩 있는 구조 26종이며, 오행 구조(`element_image` — F13 표기)와 이어지는 마디가 없는 구조(재다신약·격 계열 등)는 붙이지 않는다. `DetectedPattern.chart_note` 에 같은 칸으로 실려 `[이 명식: …]`(프롬프트)·`(이 명식: …)`(만세력 화면)로 나간다. 구조 패턴 블록(채팅 `_append_structure_patterns` · 리포트 섹션) 끝에는 실린 사슬 표기에 나온 오행 쌍의 뜻만 모은 읽는 법 한 줄이 붙는다(`chain_note_legend` — `火→金 달군다 = 단단한 것을 달궈 쓸모 있는 모양으로 만든다`. 사슬 표기가 없으면 미주입). 사전 변경이 아니라 감지 결과의 계산값이므로 스냅샷은 그대로이고, 성립·세기·길흉 판정도 그대로다. 검사: `tests/unit/test_ten_god_element_20261224.py`(일간 오행별 다른 표기 · 26종 × 일간 5종 전수에서 적힌 방향이 실제 生·克 방향 · 붙이지 않는 구조 · 읽는 법 줄).
- [x] **F15(2026-12-29, 격국 병 교정이 구조 패턴에 닿는 자리 — 데굴님 "제안대로 고치고 … 언급하지 않은 부분도 제대로 챙겨서 작업하도록 해")**: 격국 평가의 병 목록(`GeokgukEvaluation.failures`)이 바뀌었다 — 월지 충·형은 붙은 자리(연지·일지)만 병이고 구제 판정이 붙으며, 시지와의 요충·자형·해는 병 개수에 넣지 않는 `tier`(`minor`·`note`) 항목이다. 드러난 글자 개수로는 서지 않는 재다신약도 재성 보정 세력 30% 이상·신약이면 `basis: force` 로 병 목록에 실린다. ① 격국 병 어댑터(`structure_patterns` 의 P0 2중 판정)는 `basis: force` 항목을 건너뛴다 — 개수 기준과 세력 기준을 따로 세는 2026-10-17 단계(둘 다 0.8 / 한쪽만 0.5)는 그대로다. ② 성중유패·패중유성(F6)은 평가의 `total_active`·`total_rescued` 를 그대로 읽으므로 병 목록을 따라 바뀐다 — 기준 명식(1980-11-22 09:08)은 병이 '월지 충(구제 없음)'에서 '세력 기준 재다신약(구제 있음)'으로 바뀌어 성중유패가 빠졌다(`structure_patterns_cases.jsonl` 골든 갱신). ③ 운 구조 표지 두 가지 추가(길흉 가감 없음) — `格_월지요충발동_{월지}{운 지지}`(운 지지가 시지와 같은 글자이고 월지가 붙은 자리와는 충하지 않을 때) · `格_월지자형풀림_{월지}{운 지지}`(월지 자형 명식에서 운 지지가 자형 글자와 육합·왕지 낀 반합이고 원국에 이미 묶는 합이 없을 때). 사전 변경이 없어 스냅샷은 그대로다. 대조·측정 기록: `doc/v2_2/EXTERNAL_TEXT_GAP_GEOK_JUDGMENT_20261229.md`. 검사: `tests/unit/test_geokguk_month_damage_20261229.py`.
- [x] **F15(2026-12-25, 제방 층 — 흙 글자별 둑 구실. 데굴님 "그래 제안대로 진행할께")**: '제방'은 무토제수(戊 천간 + 水 과다) 한 곳에만 있었고, 토수지소("흙이 물을 가둔다")와 두 글자 관계 줄의 "土가 水를 누르는 관계(가둔다)"는 그 흙이 어느 글자인지 가리지 않았다. 데굴님 제공 정리(戊 = 큰 산·둑 / 戌 = 마르고 단단한 둑 / 未 = 다스리기는 하나 강한 제방은 아님 / 辰·丑 = 물을 품어 제방이 어렵고 물을 보탠다)를 `interpretations/water_dike_text.json`(5종, 己 는 등급 없음)에 두고 `saju_engines/water_dike.py` 가 ①水 세력이 큰 원국(오행 과다 판정 또는 표면 세력 30% 이상 — `_THICK_VIS` 와 같은 값, 단위 테스트가 두 값의 일치를 지킨다)에 흙 글자마다 한 줄을 구조 패턴 블록이 실리는 자리에 싣고 ②관계 줄 오행 구절의 土→水 쌍에 그 흙 글자의 구실을 적는다. **구조 패턴의 성립 조건은 바꾸지 않았다** — 무토제수는 여전히 戊 천간으로만 서고, 토수지소는 辰·丑 뿐이어도 선다(성립 조건 변경은 스냅샷·회귀 픽스처가 바뀌는 일이라 이번 범위 밖, 데굴님 결정). 그래서 戌 만 있는 水 과다 명식(무토제수 미성립)에도 제방 줄은 실린다. 용신 판정(水 과다에 土 를 쓸 때의 조토·습토 품질)은 85사례 측정 전이라 손대지 않았다. 플래그 `SAJU_WATER_DIKE_LAYER_ENABLED`(기본 ON). 검사: `tests/unit/test_water_dike_20261225.py`.
- [x] **F2**: 충개(沖開)·입묘(入墓)·개고(開庫) 감지 — natal 구조 어댑터. 입묘=일간/식신 묘지 지지 존재(health_vulnerability), 충개=묘고 충 지지쌍(辰戌/丑未), 개고=동일 묘고 병존(wealth_capacity.storage_repeat). 운 activation 은 EventEngine 소관. **2026-11-13 개정: 개고=충 쌍 없이 형 쌍(丑戌·戌未) 보유 — 동일 묘고 병존은 근거가 없어 폐기(STORAGE_GATES.md §7-1). 운의 개고·입고는 창고 층(`storage_gates`) 소관.**
- [x] **F3**: P1/P2 패턴 확장 25종(사전 60종). 감지 어댑터/규칙:
  - 십성특화: 상관패인(상관+정인), 득비이재(재다신약+비겁), 살중용인/용식(killing 구제 파생), 탐재괴인(재과다+인 훼손)
  - 상태: 신왕재왕/재약(band 신강계 × 재성 강/약), 양인합살(양인격+편관)
  - 오행물상: 목화통명(木일간+火), 금수상관(金일간+水), 오행극제 7종(토다금매·수다목부·목다토붕·화다금삭·금다목절·토다수탁·수다화멸 — five_elements 과다/존재)
  - 합충: 쟁합·투합(resolve_stem_hap contend)
  - 격국: 전왕 5종(곡직·염상·가색·종혁·윤하 — special_pattern dominant), 종아격·종세격(follow)
  - JAE_GEUGIN(재극인) 감지 규칙도 이때 배선(P0 미방출 갭 해소). inert — 1308 passed.

- [x] **F4**: 미배선 P1/P2 7종 추가(사전 67종) + 버그 수정.
  - 상관용인(상관격+인성)·상관상진(상관격+관무)·제살태과(식상≫편관)·수화기제/미제(五行 水火 균형/불균형)
  - 합충병견(합+충 공존)·충중봉합(충·합 지지 공유) — `interactions.relation_type`
  - **버그 수정**: `relation_type`이 한글이 아니라 영문 enum(`clash`/`six_combination`/`three_harmony`/`stem_combination`/`directional`/…)임을 반영. 기존 P0 CHUNGDONG이 `"충" in rt`로 매칭 실패해 미발동하던 결함까지 해소.

- [x] **F5**: 잡기재관격(雜氣財官格) 추가(사전 68종). 월지 사고(辰戌丑未) 지장간에 재/관이 있으면 감지, 투간 시 강도 상향(미투간=개고 대기). `hidden_stems_for`+`ten_god`+투간 검사로 결정적 감지. context_only.

- [x] **F6(2026-09-17, 용어 감사 반영 — `doc/v2_2/STRUCTURE_TERMS_AUDIT_2026-09-17.md`)**: 신규 63종 + 별칭 19건(사전 154종, 스냅샷 v1.2.0). 데굴님 승인 "적용 조건을 정확히 정의해 풀이에 활용".
  - **별칭 필드** `aliases`(entry·DetectedPattern) + `DetectedPattern.llm_line`(= llm_tag + `[별칭: …]`, 별칭 없으면 바이트 동일). report_service·context_reducer 배선 교체. 린트: 별칭이 다른 패턴 정식 명칭과 충돌 금지.
  - **두 오행 배합 8종**(화토성자·토금육수·금백수청·수목청화·금목동량·목토소통·토수지소·화금주인): 일간 오행 × 상대 오행 존재(결핍 아님) + **일간 비신약**(약한 일간의 生은 설기) + 대응 과다 물상 미성립. 금백수청은 金/土/火 과다 없음(탁수·열조 배제), 목토소통·토수지소는 일간 오행 과다 또는 표면 30%+.
  - **과다 물상 13종**(목다화식·화다토초·금다수탁 / 목다수축·화다목분·토다화회·금다토변·수다금침 / 목견금결·토중목절·수다토류·화염수열·금다화식): 과다 오행 + 상대 '존재하되 약'(결핍 또는 표면 12% 미만). 기존 7종(존재만)과 임계가 다름. 목다화식 성립 시 목화통명 억제.
  - **조후 명칭 4종**: 한목향양(木일간·亥子丑월·火 존재, 투간 시 강도↑), 금한수랭(金/水일간·겨울·火 결핍), 화염토조(火/土일간·巳午未월·水 결핍), 천한지동(한습 부담+겨울+천간 火 부재).
  - **천간 비유 8종**(context_only, 강도 0.45): 등라계갑(乙일간+甲), 벽갑인정(丁·甲·庚 동시), 정화련금(丁·庚, 벽갑 미성립 시), 병화탈광(丁일간+丙), 갑목소토(甲+土 과다/25%+), 무토제수(戊+水 과다), 수탕기호(甲일간+水 과다+寅), 화치승룡(甲일간+火 과다+辰).
  - **십성 배합·균형 14종**: 관살제겁·재제효인(파격 구제 근거 파생), 재관인상생(재·관·인 병존+재극인 없음), 식상설수/인다용재/기식취인(용신 `final.selected_model` 어댑터 — 점수 불변), 거살유관/거관유살(관살 병존+편관/정관 합거), 재자약살(신강+편관 약+재), 신살양정(중화~신강, 관 세력/일간 세력 0.8~1.25, 제·화 존재), 재다생살(편관+재 30%+·신약), 인왕신왕(신강+인성 35%+), 신왕무의(신강+식재관 ≤15%), 살중제경(관살≥2, 1≤제·화<관살), 설기태과(신약+식상 35%+).
  - **작용 2종**: 기신합거(합에 묶인 천간의 정적 역할 기신/구신 — 원국 합반·운 합거 공통), 탐합망극(합반+묶인 천간이 합 밖 천간을 극하는 오행).
  - **버그 수정(F6 2차)**: 합 루프가 `canonical_roles`(역할→오행 키)를 오행→역할로 뒤집어 써서 `affected.role`이 항상 빈 문자열이었다 → `favorability_map(result)`로 교체. 원국 천간합은 direction 없이 bind로만 판정되므로 거살유관/거관유살/기신합거는 bind·away 공통 조건. 용신 유력/무력은 `canonical_roles["yongsin"]`을 읽는다.
  - **300명식 무작위 스캔 후 조정**: 재관인상생은 병존(45%)이 아니라 재생관+관인/살인상생 연쇄+재극인·탐재괴인 없음+인성 표면 12%+(29%). 갑목소토는 土 과다 또는 30%+(24%→10%). 성중유패는 격 신뢰 A/B+active 파격+구제 없음(18%, 성격 등급은 파격 0일 때만 나와 원안대로면 0건). 천한지동은 한습 부담+丙丁 천간 부재+(겨울 월지 또는 火 표면 0). 용신 유력 0.4/무력 0.5(거의 전 명식 해당 → 상위 6 잠식 방지).
  - **격국 6종**: 잡기인수격(사고 월지 지장간 인성+투간), 화토·화금·화수·화목·화화격(`chart_transform` 化神 매핑, 진화 0.6/가화 0.45).
  - **특수 배치 3종**(context_only): 일록귀시(시지 12운성 건록), 시상편재(시간 편재+통근), 천원일기(4천간 동일).
  - **평가 4종**: 성중유패(성격 등급+active 파격), 패중유성(failure_with_rescue), 용신 유력/무력(정적 용신 오행 통근·표면 12%·결핍).
  - **B 등급(미구현, 사용자 결정 대기)**: 양신성상·~~조토불생금/습토회화~~(2026-10-27 확정·구현, 아래 F9)·재인불애/재인상전·관다위살·재관쌍미·탐생망극·청기유통/거탁유청·종왕격/종강격·천지동류·유정/무정·변격. 결정 항목은 감사 문서 §4.
  - 회귀: 픽스처 5차트 감지 집합 갱신(제거 0·추가 12: 정화련금·성중유패·기식취인·신왕무의·살중제경·패중유성·잡기인수격·용신 유력×3·용신 무력×2). 단위 `tests/unit/test_structure_patterns_f6_terms.py`.

- [x] **F9(2026-10-27, 조토/습토 규칙 확정 — 데굴님 "묶어서 함께 진행하자")**: 사전 156종, 스냅샷 v1.4.0.
  - 판정은 **지지 글자만**: 戌·未=조토(지장간 丁火), 辰·丑=습토(지장간 癸水). 천간 戊·己 의 월령 의존 판정은 근거 범위 밖이라 넣지 않았다.
  - `JOTO_BULSAENGGEUM`(조토불생금, 별칭 조토취금): 원국 지지 戌·未 ≥1 + 辰·丑 없음 + 金 표면 >0 + 水 결핍 또는 표면 12% 미만. 성립하면 `TOGEUM_YUKSU`(토금육수)는 서지 않는다(마른 흙은 금을 기르지 못한다).
  - `SEUPTO_HOEHWA`(습토회화): 원국 지지 辰·丑 ≥2 + 火 표면 >0 이면서 결핍 또는 12% 미만.
  - 둘 다 `context_only`·inert. 표본 600명식 발생률 조토불생금 10.3%·습토회화 6.3%.
  - 같은 날 상생 배합 5종 llm_tag 에 기능어 보강(목화통명=표현력, 화토성자=현실화, 토금육수=전문화, 금백수청=활용력, 수목청화=성장력).
  - 회귀 `tests/unit/test_gap_layer_20261027.py`(성립 3·반례 2: 습토 동반 시 조토 미성립·습토 1개면 습토회화 미성립).
- [x] **F7(2026-10-17, 만세력 화면 노출 — 데굴님 승인 '권고대로')**: 원국 구조 배합(상관생재·재다신약·재극인 등)을 만세력 결과 페이지 '원국 구조 상세'에 표기.
  - 선별 함수 `select_manse_display_patterns()`: family 허용(generation_flow·mediation·control·overload·conflict·mixed_structure·element_image) + 내부 신호 ID 제외(용신 유력/무력·오행 과다/결핍·조후 불균형·열조/한습 부담·유통 정체·예기 보조·인성 지원 약화·제어 자원 부족·회복 자원 약·행동 압력 과다·다중 관계 압박·동일 영역 반복 압박·재성 노출·보호 약·문서·권한 충돌·명의·권한 보조·삼형 완성/부분). geguk·combination_clash·movement·punishment·health_burden 전용은 격국/형충회합/분포 섹션이 이미 다루므로 제외. **상한 없음·strength desc**(LLM 노출 6개 상한과 독립).
  - 응답: `ManseV2Result.structure_patterns: list[DetectedPattern] | None`(선별본, `manse_service._calculate` 끝에서 1회 감지). `DetectedPattern.name_hanja` 추가(사전 승계, 한글·한자 병기용). 점수·용신·이벤트 불변(inert), 골든 결정성 테스트 통과.
  - 프론트: `StructurePanel` 접이식 '원국 구조 상세' 안 **구조 배합** 블록 — `이름(漢字) — 설명 (별칭: …)`, 설명은 `llm_tag`의 "이름: " 접두 제거(사전 문구 SSOT, 즉석 작문 없음), 강도 숫자·길흉 미표기, 툴팁 "구조 이름이지 길흉 판정 아님".
  - 샘플: 1985-03-12 14:30 남 7건(상관패인·상관생재·재극인·토다금매·토다수탁·금수상관·목견금결), 2001-01-19 10:00 여 18건. 테스트 `test_structure_patterns.py` +4.
  - **시주 미상(같은 날 데굴님 지적)**: 3기둥 감지를 확정으로 쓰지 않는다(HOUR_UNKNOWN_POLICY §8). `HourCandidate.structure_pattern_ids`(후보별 전체 감지) → `hour_unknown_confirmed_ids()` 교집합만 `detect_structure_patterns()` 가 남긴다(LLM·화면 공통, `apply_hour_unknown_policy=False` 는 감사 전용). `HourUnknownAnalysis.structure_patterns` ConsensusItem(base=일치 배합, values=갈리는 배합 — 화면 선별 규칙 적용) + `unconfirmed` 'structure_patterns' + notice 반영. 화면은 일치 배합 + '시주 후보 전부 일치' 뱃지, 갈리는 배합은 고스트 레이어(앞 6종 + 외 N종), 전부 미성립이면 '산출 불가'. 실측 1992-11-02 미상: 일치 살인상생·재생살 / 갈림 27종. 테스트 +1(반례 보장: 3기둥 감지 중 후보 일부에서 사라지는 패턴 존재 단언).

- [x] **F8-P0(2026-10-17, 원국 세력 보정 2중 판정 — 데굴님 '기존 임계로 충분')**: 억부 6종(재다신약·관다신약·인다신약·설기태과·군겁쟁재·비겁탈재)을 개수 기준(기존)과 보정 세력 기준(`effective_percent`, 같은 임계·절대 칸수는 7칸 비율 환산)으로 2중 판정. 둘 다=뚜렷한 성립 0.8 / 하나만=약한 성립 0.5, `DetectedPattern.basis_note`("표면 29%·보정 세력 35%·신약 — 약한 성립(보정 세력만)")를 화면 줄·`llm_line` `[근거: …]`에 병기. 시주 미상 건너뜀. 점수·용신·신강약 불변. **B 등급 '변격(운 재평가)' 항목은 F8-P1(운 적용 구조 상태)로 갈음** — SSOT `doc/v2_2/PATTERN_TRANSIT_STATES.md`(유형 5종·상태 머신·경쟁 규칙·임계 전부 수록). 회귀 픽스처 2명식 갱신(추가만, 제거 0).
- [x] **F8-P1(2026-10-17 구현 완료)**: 운 적용 구조 상태 — `saju_engines/pattern_transit.py`, `LuckComposite.pattern_states`(대운·세운·월운, dict_version 1.1.0), 유형 T1~T5(52 패턴), 신규/강화/완화/해소(월운 층 해소 금지·재작동=강화), 조합 간 경쟁 플래그, 세운·월운 카드 배지 + 채팅·리포트 최대 3줄, 문구 사전 25칸. 일운 제외, 시주 미상 미계산. **같은 날 접지 교정**: 신규 성립은 패턴별 원국 전제(`_natal_prereq`) 통과 시만, 해소는 원국 성립 패턴만(데굴님 검수 — 신왕 아닌 사주의 신왕 배합 차단). 같은 날 감당 능력 모델(억부 3종: 압력 > 일간 측·재극인 인성 제외·역전 플래그)·그룹 단위 손상·원국 미작동 성립 패턴 해소 금지, 만세력 종합 뷰 `luck/pattern-timeline`(원국→대운→세운→월 한 영역). 상세·실측·보류 목록: `PATTERN_TRANSIT_STATES.md` §4. **성립 조건 SSOT**(`pattern_conditions.py`, 2026-10-17 검수): 생극·제어 계열은 공존 규칙 대신 고전 전제 조건으로 원국·운 공용 판정(§5) — `_PRESENCE_RULES` 폐기. **판정 교정(2026-11-13 데굴님 검수)**: 化 세력은 그룹에만(정·편 미배분)·신규 성립은 운 글자의 직접 기여·재생관↔재생살 배타(관살혼잡 표지)·제살태과 전제와 배타·수화기제/미제 원국 감지와 한 함수·무관한 운은 상태 불변·관살유제 재정의(制 = 식상), dict_version 1.2.0 — `PATTERN_TRANSIT_STATES.md` §6.
- [x] **F10(2026-12-08, 살중 계열 문구 — 데굴님 승인)**: 사전 1.4.1. 살중용인·살중용식은 관살 전체(정관·편관)의 압력으로 서므로(`pattern_conditions` `_OFFICER`) 문구를 '압박(관살)'·'관살(정관·편관) 과중'으로 고쳤다. 드러난 편관이 없는 원국에서 서면 근거 줄에 "드러난 편관(칠살) 없음 — 정관이 겹쳐 생긴 압박"을 붙인다(`NO_REVEALED_KILLING_NOTE`, 판정·세기·basis_note 불변). 같은 날 격국 쪽: 정관 합거에서 일간이 한쪽인 합 제외, 운파격 규칙표 정관격에 식신견관, 정관격 원국은 편인도식 대신 식신견관(`shiksin_attacks_officer`)으로 판정 — 그래서 정관격에서는 `PYEONIN_DOSIK`·`JAEJE_HYOIN` 패턴이 서지 않는다(식신견관 항목은 F11). 대조·측정 기록 `doc/v2_2/EXTERNAL_TEXT_GAP_GEOK_CONTEXT_20261208.md`.
- [x] **F11(2026-12-08, 식신견관 항목 — 데굴님 "2번은 넣자")**: 사전 157종, 스냅샷 v1.4.2. `SIKSIN_GYEONGWAN`(食神見官, family conflict) — 격국 파격 `shiksin_attacks_officer` 어댑터로만 선다(정관격 전용, 세기 구제 0.5·미구제 0.75). 다른 격의 식신+정관은 파격이 아니므로 성립 조건표(`pattern_conditions`)와 운 상태 판정(`pattern_transit`)에는 넣지 않았다 — 운 쪽은 운파격 규칙표(`格_운파격_식신견관`)와 원국 구응 묶임 표지(`格_원국구응묶임_식신견관`)가 맡는다. 도메인 힌트·방향 모드는 상관견관과 같다.

### 미배선(deferred, 자료 §13)
- **암충격·도충격(비천록마 계열)**: 지지 허충으로 재/관을 불러오는 특수격. 학파차가 크고 적용 일주 제한이 강하며 geokguk 미산출 → 근거 없는 추정 구현 회피(원칙 9·10). 재개 조건: ①doc/v2_2 정식 규칙 ②적용 일주 whitelist ③동일 지지 3+·허자 충출·실제 관성 부재·신강 조건 확정 ④golden sample 10건+ ⑤shadow-only 회귀 관측 후 오탐 검수. 설명 태그로도 노출하지 않는다(해석 확장 리스크). **2026-12-24 조사(보류 유지 — 데굴님 승인):** 三命通會 卷六 기준 일주(庚子·壬子·辛亥·癸亥·丙午·丁巳)로 1950~2009년 × 12시진 262,980명식을 전수 계산 — 일주+같은 지지 2개 이상 6,014(2.29%) · 재관 천간 없음·填實 없음·絆 없음까지 924(0.35%) · 계절 조건까지 355(0.135%) · 그중 같은 지지 3개 이상 79(0.030%). 엄격 조건 355건에서 충출 오행(끌어온다는 재·관)이 현행 용·희신인 것은 175건(49%), 填實 대운 703건 가운데 운 점수가 플러스인 것은 377건(54%) — 격으로 넣으면 그 명식의 약 절반에서 현행 용신·운 부호와 엇갈린다(어느 쪽이 맞는지 가를 이력 사례는 아직 2건뿐). 사례집에서 시점이 확인되는 2건(CASE-055 왼쪽 丙午 대운·CASE-044 오른쪽 甲辰 대운)은 현행 엔진의 운 부호가 이력과 맞는다. 滴天髓闡微(任鐵樵)는 이 격을 인정하지 않는다. 재개 조건 ①~⑤는 그대로다.
- 고전 성별 단정어(여명상관다극부 등): 자료 §13 주의 — 서비스 미노출(비단정 표현 변환 대상).
