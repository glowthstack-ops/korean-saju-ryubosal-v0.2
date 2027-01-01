# 05. 사전(Dictionary) 데이터 스키마 & 유지관리

## 원칙

- 룰/사전 = JSON (사람이 수정하는 원본)
- 누적 사례 = JSONL
- 운영은 **검증·컴파일된 스냅샷**만 읽는다. 원본 JSON 직접 로드 금지.
- intent 중심 분할 로드: 이사 질문이면 `events/relocation.json` + `calendar/`만.

## 파일 레이아웃

```
src/dictionaries/
  common/
    stems.json              # 천간
    branches.json           # 지지/지장간
    ten_gods.json           # 십성 → 도메인 매핑
    elements.json           # 오행 생극
  relations.json            # 합충형파해/공망/병존/복음/간여지동
  interpretations/          # ★ 해석 사전 계층 (v2.2.1 신설) — "글자의 의미"를 LLM에 공급하는 원천
    ilju.json               # 60갑자 일주 — 물상/일주 동물/캐릭터 서사/빛·그림자 성향/배우자궁 함의
    ten_god_domain_interaction.json # 운 유입 십성 × 질문 도메인 기준 십성 생극 → '교차 작용' 1줄(2026-10-01, 서술 전용, 길흉=용기신 원칙 유지)
    ten_gods_text.json      # 십성 10종 — 의미/과다·부재·혼잡/용신·기신 발현 차이/일상 비유
    relations_text.json     # 합충형파해·원진·암합·병존·간여지동·복음·공망 작용 해석 (궁위별/원국 vs 운)
    twelve_stages_text.json # 십이운성 12종 — 에너지 단계 의미/일상 비유
    yearly_environment.json # 세운 환경(월주 상대 관점) — 십성 10 양방향·12운성 12 상태·관계·통근 어휘, 세운 전용 서술층(2026-10-25)
    sinsal_text.json        # 신살 — 의미/발현 영역/주의점 (공포 조장 금지 톤)
    love_types.json         # 연애 유형 5종(십성군) — 심리·중시·공략·주의·부재 결, 분류기 love_type.py 서술 재료(2026-10-25), 사랑에 빠졌을 때·미련(2026-10-27)
    strength_traits.json      # 신강·신약 쪽별 장면·대하는 법·놀림 소재·대비 한 줄(강약 등급 7단계 → weak/balanced/strong, 2026-11-28 생활 장면 어휘 층)
    contrast_scenes.json      # 같은 상황, 다른 반응 — 상황별 반응(when 문법 group:/god:, 2026-11-28 · element:/polarity:/side: 추가·상황 6종, 2026-11-30) · topics·상황 29종·when 문법을 말맛 사전과 공용으로, 2026-12-01)
    scene_bank.json           # 말맛 사전 — 대상별 직설 장면·놀림·대하는 법·권하는 행동 + 성립 조건(when)·생활 영역(topics), 질문 영역에 맞춰 곁들이는 재료(2026-12-01)
    marital_counsel_text.json # 부부·이혼 상담 영상 대조 — 부부 운 결(관성×겁재·배우자궁 충)·본인 대운 전환·일간 실행 결·만난 해의 운·두 사람 대운 방향·천간 합·일간 상생 다섯 쌍(20항목, 2026-12-18, 서술 전용)
    health_element_signs_text.json # 오행 상태별 몸의 신호 — 오행 5 × 과다·부족 문구 10 + 오행별 돌봄(음식·습관) 5(2026-12-18, 서술 전용)
    stage_motion_text.json    # 대운 활동 방향 — 12운성 높이(−1~+1)·쪽(밖/안)·쪽×흐름 네 칸·직전 대운 대비 변화 문구·블록 머리말(2026-12-17, 서술·그래프 전용)
    exam_caution_lens.json    # 시험운 주의 신호 — 세운 십성(상관·편재·비견)·12운성(목욕·병·절)·원국 지지와의 형·충·파 3항목 + 공통 문장(2026-12-19, 서술 전용)
    real_estate_deal_lens.json # 부동산 매매 결 — 인성 운 바탕 2·그 안에 드는 운 7·원국 쪽 4·원국 자리와의 만남 5·충 2, 20항목 + 명의자 안내·읽는 법·섞임 안내(2026-12-19, 서술 전용)
    study_structure.json      # 원국 공부 구조 — 월지 4(인성 투간·인성 미투간·편재/상관·비견)·연주 2(인성·약한 자리) 6항목(2026-12-19, 서술 전용)
    luck_phase_text.json      # 운의 단계 문구 — 대운과 나이대(공부·일자리·아이 기르기 × 인성·관성·식상 대운, 나이 구간은 데굴님 지정)·세운 천간이 넘어가는 해 세 쌍(2026-12-02)
    pair_bank.json            # 두 사람 사이 한마디 — 두 명식을 나란히 놓았을 때의 결(두 일간·음양·일지끼리·띠끼리·오행·십성군 조합), 궁합 블록 끝에 곁들이는 재료(2026-12-01 4차)
    pair_cross_text.json      # 두 사람 교차 작용표 문구 — 작용 9(천간 합·충·극, 지지 육합·충·원진·귀문·형·파)·극의 방향 2·둘이 모여 갖춰진 삼합 8·삼형 1·천을귀인 교차 1·같은 자리 건수 2, 23항목(2026-12-22, 서술 전용)
    element_traits.json       # 오행 5종 많음·표면에 없음 장면·권하는 행동·대하는 법·놀림 + 읽는 법(principle) — 타고난 치우침의 성향 서술(용신 보완 행동과 대상이 다름, 2026-11-30)
    element_ten_god_style.json # 오행 × 십성군 결 25칸 — text=성격이 드러나는 모습(십성군 '많음' 장면 줄에 병기, 2026-11-30) · mode=그 십성군이 일하는 방식(1.2.0, 2026-12-24 — 질문 주제의 십성군·운에서 온 십성군에 글자 수와 상관없이 병기, modeLabels=군별 칸 머리). mode 칸에는 직업·업종·자산 종류를 정하는 낱말(업종·직종·직업·천직·적성·종사·금융·부동산·주식·코인·무역)을 쓰지 않는다 — validate 가 막는다
    element_pair_flow.json    # 오행 쌍 결 10종(生 5·克 5, 2026-12-24) — 앞 오행이 뒤 오행에 하는 일 한 낱말(verb)·한 구절(text)·克 쌍의 지나칠 때 모습(over). 십성으로 적힌 구조 줄과 관계 줄에 이 명식의 오행 쌍을 붙일 때 쓴다(문구는 기존 오행 구조 사전의 뜻, basis 에 출처 구조 이름)
    relation_ten_god_pairs.json # 십성군 쌍 15종(같은 군 5·서로 낳는 군 5·서로 누르는 군 5, 2026-12-24) — 충·형·파·해·합이 두 글자 사이에 설 때 '무엇과 무엇 사이의 일인가'. 관계의 결(부딪힘·묶임)은 relations_text.json, 육친은 명식 머리의 육친 줄이 맡는다
    ten_god_position_text.json # 십성 자리 8칸(2026-12-25) — 같은 십성이 천간(연·월·시 천간, 일간 제외)에 있을 때 겉으로 드러나는 모습 4칸(정관·상관·겁재·정재/편재)과 지지(네 지지 본기)에 있을 때 안에서 작동하는 모습 4칸(정재/편재·정인·상관·정관/편관). 글에 적힌 십성만(정관 줄을 편관에, 상관 줄을 식신에, 겁재 줄을 비견에, 정인 줄을 편인에 넓히지 않는다 — validate 가 8칸을 고정). 원문의 '좋은/안 좋은' 표지는 싣지 않는다(금지 낱말: 좋다·좋은·나쁘·안 좋·팔자·길하·흉하) · 가능성형 어미만 · basis=원문 요지. 원국 전용·서술 전용. 초안
    water_dike_text.json      # 제방(制方) 흙 글자 5종(2026-12-25) — 넘치는 물(水)을 막는 구실: 戊(천간)·戌=둑(strong) · 未=약한 흙둑(partial) · 辰·丑=물을 품어 제방이 어렵다(none). 己 는 등급 없음(스키마가 받지 않는다). validate 가 글자별 자리·등급을 고정. label=물상 · text=블록 문구 · pairVerb=두 글자 관계 줄의 '土가 水를 누르는 관계' 구절 낱말 · header 는 {water} 자리표. 구조 패턴 성립·용신 판정 불변, 서술 전용. 초안
    execution_flow_text.json  # 실행 흐름 2칸(2026-12-26) — 일을 시작하고 이어 가고 맺는 속도에 닿는 원국 구조: owl_power(편인이 힘을 쥔 구조 — 월지 본기 편인, 또는 연·월·시 천간 편인 + 편인 세력 20% 이상. text=공통 문장 · useful=인성이 용·희신일 때 덧붙이는 문장 · burden=기·구신일 때 덧붙이는 문장 · action=챙길 것) · food_binds_helper(식신 천간이 용·희신 천간을 합으로 묶은 구조 — 일간이 낀 합 제외. useful·burden 없음). none=두 구조가 서지 않을 때의 한 줄(게으름을 직접 물은 질문에만) · luck={header, burden(기신운 대운·세운의 공통 문장), alone(원국 칸이 서지 않았을 때 덧붙임 — 타고난 성향보다 지금 운이 배경), overlap(원국 칸이 섰을 때 덧붙임 — 구조에 이 시기가 겹친다. '타고난' 낱말 금지), months(그 해 용신운 달), basis}. validate 가 2칸을 고정하고 낙인 낱말(게으른 사주·게으른 사람·나태·팔자·길하·흉하·한심)을 막는다 · 가능성형 어미만 · basis=원문 요지. 서술 전용(점수·시기·성립 판정 불변). 초안 — 대조 문서 `doc/v2_2/EXTERNAL_TEXT_GAP_EXECUTION_LECTURE.md`
    stem_phase_text.json      # 대운 천간 오행 구간·월간·시간 글자(2026-12-28) — phase={header, kind_names(set=큰 경계·element=작은 경계), window_mark([질문 기간에 닿음]), entry_label(대운 페이지 한 줄 머리), set(묶음 木火/土/金水가 바뀌는 때의 문장), element(같은 묶음 안에서 오행이 넘어가는 때의 문장), stay(같은 구간이 이어질 때), hard(지금 구간이 힘들 때), rule, basis} · glyph={header, tier_names(both=두 자리 모두·one=한 자리), turn_label, both, one, none(두 자리 모두 없을 때 — 부적합 판정이 아님을 밝힘), none_hour_unknown(월간에 없고 시간 미확정), action(챙길 것), turn(그 글자가 대운 천간으로 드는 때), turn_now(지금 대운이 그 글자), turn_luck_only(원국에 없고 운으로만 드는 때), hour_unknown, rule, basis}. 판정은 `saju_engines/stem_phase.py` 가 한다(구간·경계 = 대운표 천간만 / 글자 = 월간·시간의 甲·乙·壬·癸). validate(`_lint_stem_phase_text`): 금지 낱말(이혼·헤어지·이별·맞지 않는 사주·못 쓰는 사주·끝났·팔자·길하·흉하·공돌이) · 가능성형·관점형 어미 · 글자 문장은 '관점이 있다' 어투 · 없음 문장은 '판정이 아니다' 포함 · rule 은 '(사용 규칙:' 머리. 점수 차등 값은 따로 `event_engine/stem_set_transition.json`(`event_keys` = career_change·job_gain·business_start, `alpha` = set 1.5·element 1.25·same 1.0 — 교운 가중 α 를 가장 가까운 교운의 경계 종류로 바꾼다, `SAJU_STEM_SET_TRANSITION_ENABLED` 코드 기본 OFF). 대조 문서 `EXTERNAL_TEXT_GAP_STEM_PHASE_LECTURE.md`
    amjang_ten_god_text.json  # 암장 십성 10칸 + 배우자 줄 2줄(2026-12-29) — 십성군이 원국 천간(일간 제외)·지지 본기에 없고 지장간 중기·여기에만 숨은 경우(암재·암관·암인·암식·암비)의 원국 풀이. items=십성 단위 10칸(tenGod·group·text·basis — 정·편을 한 칸에 묶지 않는다, validate 가 10칸·십성↔십성군 일치를 고정) · partnerLines=male·재성('숨겨진 애인')과 female·관성('비밀 연애') 한 줄씩, '주의할 필요가 있다.'로 맺는 주의형(데굴님 결정 — 낱말은 돌려 말하지 않고 사실은 확정하지 않는다) · header · rule · askedFrame(암장을 물은 질문의 답의 틀) · hourUnknown(시주 미상인데 물은 질문) · termMeaning(물은 군이 이 명식에서 암장이 아닐 때의 낱말 뜻 줄 — 자리표 {name}·{hanja}·{group}·{texts}, '성립하지 않는다' 표지 필수). 금지 낱말: 좋다·좋은·나쁘·흉·반드시·팔자 등 길흉·낙인 어휘 · items 는 가능성형 어미만. 판정은 `hidden_latent_activation.natal_hidden_latents` 재사용(새 판정 없음). 원국 전용·서술 전용. 초안
    stem_pair_image.json  # 글자 물상 100칸(2026-12-29) — 일간 10 × 상대 글자 10, 일간이 원국의 다른 글자(연·월·시 천간, 지지의 본기 — 창고 지지 辰·戌·丑·未의 본기는 칸을 만들지 않는다)와 만나 이루는 그림의 이름(십간론: 기토탁임·독산고목 등). 1.1.0(2026-12-29 교정): tierLabel(exposed "천간에 드러남"·hidden "지지에 숨음" — 천간 자리가 하나라도 있는 칸과 지지 본기로만 선 칸을 줄에서 가른다, 두 표기는 달라야 한다)·운은 운 천간만(luckHeader·luckRule 에 '지지의 본기'를 칸의 근거로 적으면 lint 오류). 방향이 있다(己×壬 ≠ 壬×己 — 이름은 같아도 문장은 일간 쪽에서 쓴다). items=dayStem·other·name·hanja·text(그림 뜻, '모습이다.'로 맺음 — 길흉 없음) + 선택 coveredBy(같은 두 글자를 이미 판정하는 구조 패턴 id — 乙×甲 DEUNGRA_GYEGAP·丁×丙 BYEONGHWA_TALGWANG·丁×庚 JEONGHWA_YEONGEUM, 그 패턴이 원국에서 성립하면 이 층에서 다시 싣지 않는다)·nameNote(자료 표기와 다르게 적은 까닭·'확인 필요')·note(줄 끝에 덧붙이는 한 줄 — 庚×戊 토다금매는 오행 과다 판정이 아니라는 표기). header·rule·askedFrame·hourUnknown·noneLine·termMeaning({name}·{hanja}·{dayStem}·{other}·{text}, '성립하지 않는다' 표지 필수)·coveredLine({name}·{hanja}·{pattern}) = 원국 블록, luckHeader·luckRule·luckStatus(new 듦·strengthened 겹쳐 듦·weakened 약해짐·resolved 멈춤·unchanged 변동 없음)·luckLegend = 운 블록. validate: 100칸을 한 번씩 · 같은 이름은 두 글자가 맞바뀐 두 칸에만 · coveredBy 는 구조 패턴 사전의 id · 금지 낱말(좋다·좋은·나쁘·길하·흉하·반드시·성공·실패 등). 이름·한자의 출처와 교정 내역은 `doc/v2_2/STRUCTURE_TERMS_AUDIT_2026-12-29.md` §6. 서술 전용(점수·용신·사건 선발 불변). 초안(reviewed=false)
    marriage_decision_text.json # 결혼 결정 안정 창 21칸(2026-12-29) — 운의 지지가 일지(배우자 자리)를 충하는 세운 해·대운 기간의 읽는 법. id 21종 정확 커버리지(header · pair_water_fire·pair_wood_metal·pair_earth(충의 결 3) · struck(운이 일지를 극하는 방향) · grade_overlap·grade_sewoon·grade_daewoon·grade_none(등급 4) · cand_overlap(결혼·인연 후보가 세운 충 해와 겹칠 때) · advice_after·advice_rush·advice_virtue(함께 전할 말) · rule · reason(큰 결정 지시문에 더하는 불리 근거) · pair_header·pair_one·pair_both·pair_none·pair_rule(두 사람) · daewoon_tag(대운표 꼬리)). 자리표 {day}·{clash}·{luck_el}·{day_el}·{years}·{span}·{clear}·{next} 를 id 별로 validate 가 고정. 금지 낱말(사용 규칙 칸 제외): 깨진다·오래 못 간·하지 마라·절대·이혼하게·파탄·팔자. 대운 충은 10년 배경(권고 없음), 권고는 세운 충 해에만(데굴님 결정). 사건 점수·선별 불변, 서술 전용. 초안
    luck_stem_role.json       # 운 천간 역할 100칸(일간 10 × 운 천간 10, 2026-12-24) — 그 천간이 일간에게 하는 십성 역할(정·편 고정)을 그 글자의 방식으로 적은 해요체 두 문장. tenGod 는 검산용. 오늘의 운세 올해·이번 달 패널(첫 문장)·단식 인용 문단·오행 결 블록 공용(docs/17 §53). 초안
    ilju_luck_relation.json   # 일주 × 운 관계의 발현 263칸(2026-12-24) — 지지 관계 225칸(충·육합·형·파·해·같은 글자 × 내 자리 오행·운 지지 오행 × 일간 오행)·삼합 20칸(국 오행 × 일간 오행)·천간합 10·천간충 8칸. head({when}·{unit} 치환)+tail 두 문장, 군·십성 표기는 검산용. 오늘의 운세 올해·이번 달 패널 전용(docs/17 §53-7). 초안
    luck_pillar_pair.json     # 운 기둥 안의 쌍 125칸(2026-12-24) — 운의 천간 군과 지지 군(본기)이 그 일간 오행에게 이어지는 모양 한 문장(십성군 순서쌍 25 × 일간 오행 5). stemElement·branchElement 는 검산용. 오늘의 운세 올해·이번 달 패널(접힌 영역)·단식 인용 문단 공용(docs/17 §53-10). 초안
    spouse_palace_tendency.json # 배우자궁(일지) 성향 보조 — 4인자·계절(2026-07-07) + 일지 본기 십성별 바라는 상대 7건·읽는 법(1.1.0, 2026-11-30)
    ten_god_group_traits.json # 십성다자 5군 — 두 갈래 발현(faceA/faceB)·참기 어려운 상황·갈래 기울기 조건(1.1.0 leanAWhenAbsent/leanA, 2026-11-03), 원국 해석 발췌 서술 재료(2026-10-27)
    repetition_text.json    # 반복 구조 — 십성 10(1.2.0, 1차 결)·천간 반복 10(기본 방향·과할 때)·지지 반복 12·자형 4(辰午酉亥: 중심·살아나면·지나치면)·사용 원칙 6·궁위별 가능성 영역(1.1.0: 亥×연월일시, 2026-10-28)
    stems_branches_text.json# 천간 10·지지 12 물상 — 모든 비유의 원천 재료 + 지지 12 드러내는 방식(mode)·장면·대하는 법·놀림, 기둥 읽는 법(pillarReadingRule) (1.2.0, 2026-11-30). ilju.json 은 1.2.0 에서 일주별 장면 칸(scenes·howToTreat·tease) 추가, 1.3.0(2026-12-01)에서 오늘의 운세 카드 표시용 줄(dailyScenes·dailyHowToTreat — 해요체, docs/17 §41) 추가·서사 5건 교정
  favorability_rules.json   # 용신/희신/기신/구신/한신 보정
  daily_fortune/            # ★ 일주별 오늘의 운세 (docs/17, 챠트리스 휘발성 콘텐츠) — 2026-07-23 신설
    daily_event_catalog.json    # 생활 사건 28종(good12/caution10/support6) — 십성·관계 세분·오행 affinity, 동의어 그룹
    daily_phrase_templates.json # 조합형 문장 템플릿(사건당 fragment3·action3·result2) + generic fallback + 로또 3종
    daily_lucky_places.json     # 행운의 장소 20종(오행별 4) — 사건 영역 매핑
  events/
    taxonomy.json           # EventKey 표준 + progress/instant/hybrid 분류
    relocation.json         # 이벤트별 신호→이벤트 매핑
    career_change.json
    relationship.json
    wealth.json
    education.json
    health.json
  stage_mapping.json        # 신호 유형 → 타임라인 단계(awareness/action...) 매핑
  calendar/
    son_eomneun_nal.json    # 손없는 날 규칙 (음력 9·0일)
    direction_rules.json    # 방위 규칙
    color_rules.json        # 오행 정색·계열(木靑·火赤·土黃·金白·水黑 + 계열, 2026-10-01) — 오행 보완 색 첨언 전용. 보라·파랑은 배정 보류(검수 큐)
    food_rules.json         # 오행 × 五味(木酸·火苦·土甘·金辛·水鹹)·식재료·끼니 예시(통설 초안, 2026-10-28) — 오행 보완 음식 첨언 전용. 복합 요리(김치찌개 등)는 배정 보류(검수 큐)
    avoid_days.json         # 금기일/회피일
    holidays.json
  purpose_profiles.json     # 택일 목적별 가중치
  relation_profiles.json    # 궁합 관계 유형별 분석 축 (부부/부모자식/동업... — E13)
  remedy.json               # 개운/보완 6분기 (시기회피/주의행동/오행 생활화... — docs/08 D-3)
  terminology.json          # 명리 용어 교육용 사전 (Q11 — 실측 71건)
  time_expressions.json     # 시점 표현 어휘 (오늘/내일/모레/글피, 하반기, 인생단계... — docs/08 C)
  occupation_taxonomy.json  # 직업 상태 8종 + 분야 분류 O01~O20 물상 매핑 (docs/11 3-0·3-1, reviewed:false 시작)
  persona_lexicon.json      # 페르소나 종결어미/난이도 규칙/성별·연령 어휘 (docs/11 5-3)
  honorific_presets.json    # 호칭 프리셋 + 금칙어 필터 (docs/11)
  defaults.json             # 분야별 기본 기간 (연애 6개월 등)
  templates/
    interpretation.json     # 해석 템플릿 (이벤트×polarity별)
    prohibited_styles.json  # 금기 표현
    format_slots.json       # 일일/주간/연간 고정 슬롯
tests/fixtures/
  cases.jsonl               # 검증 사례 (Past Validation 피드백 포함)
compiled/
  event_graph_v1.0.0.json
  event_rules_v1.0.0.json
```

### career_fields.json (2026-09-10 신설 — 데굴님 제공 자료)

십성 → 직업 **기능**(생산·표현·거래·관리·통제·탐구·전승) 대응표. 직업명 고정이 아니라 "어떤 기능과 방식으로 일하는가"를 근거로 쓴다. 구성: `principles`(단정 금지 원칙 5) / `ten_gods`(10종: traits·job_groups·distinction·conditions·favorable_roles·caution) / `judgment_factors`(월령·격국·일간 강약·용희신·배합·위치) / `combinations`(식신생재 등 9 — 구조 패턴 id 또는 derived_rule) / `yongsin_modifiers`(용희신 조건 6) / `thresholds`(엔진 문턱 — 자료에 없는 기계 기본값, 감수 대상). 소비: `saju_engines/career_field.py` → 채팅 `[직업 분야 근거]` 블록(점수·판정 아님). reviewed=false.

## 핵심 스키마

### stems.json (항목 예)

```json
{
  "version": "1.0.0",
  "items": [
    {
      "stem": "甲",
      "element": "木",
      "yinYang": "양",
      "tenGodByDayMaster": { "己": "정관", "庚": "편재" },
      "domains": ["직업", "규칙", "책임", "압박"]
    }
  ]
}
```

### interpretations/ilju.json (항목 예 — v2.2.1 신설)

```json
{
  "ganji": "己亥",
  "animal": { "color": "노란", "name": "돼지", "derivation": "천간 己=토(황) + 지지 亥=돼지" },
  "imagery": "평화롭고 비옥한 들판(己) 아래로 맑고 깊은 강물(亥)이 유유히 흐르는 형상",
  "narrative": "부드럽고 다정한 정원사 같은 외면과, 바다 같은 지혜와 냉철한 판단력을 품은 내면을 함께 갖춘 사람…",
  "traits": {
    "light": ["온화·단정해 어디서나 환영받음", "실속을 차분히 챙기는 영리함"],
    "shadow": ["속내를 잘 드러내지 않아 답답하게 보일 수 있음"]
  },
  "spouse_palace_note": "일지 정재 — 배우자·재물 안정 지향, 가정에 충실한 경향",
  "computed": { "iljiTenGod": "정재", "twelveStage": "태", "hiddenStems": ["戊", "甲", "壬"] },
  "basis": "자평 통설: 己土가 亥 중 壬水 정재에 좌(坐) — 재성 좌는 실리·안정 지향. 물상은 전답 위 강물의 전통 비유.",
  "reviewed": false
}
```

**해석 사전(interpretations/) 공통 규칙:**

1. **`basis` 필드 의무** — 모든 서술의 명리적 근거(자평 통설 기준)를 명시한다. 전문가 감수는 이 필드를 기준으로 수행하며, `scripts/export_review_sheet.py`로 감수 시트를 추출한다.
2. **`computed` 블록은 만세력 엔진과 전수 교차검증** — validate 단계에서 십성·십이운성·지장간·오행색·띠 동물이 엔진 계산과 하나라도 어긋나면 컴파일 실패. (서술의 기술적 오류를 기계적으로 차단)
3. **`narrative`·`imagery`는 `basis`에서 도출 가능한 범위로만 집필** — 근거 없는 단정(수명·재앙·확정 길흉)은 `templates/prohibited_styles.json`과 동일 기준으로 사전 콘텐츠에서도 금지. 일상 속 비유와 서사를 적극 사용한다(사용자 이해도 우선 — 2026-06-12 사용자 확정).
   - **역접 연결 기준(2026-10-01 데굴님 지시)**: '~지만/~보여도/~ㄴ데/~면서도'는 앞뒤가 반대 성질(장점↔약점, 긍정↔부정)일 때만 쓴다. "겉으로는 다정하지만 내면에는 영리함"처럼 둘 다 장점이면 역접이 성립하지 않으므로 "다정한 외면과 영리한 내면을 함께 갖춘"처럼 병렬로 쓴다. ilju.json 1.0.1에서 60갑자 전수 교정(24건), `tests/unit/test_interpretations_dict.py::test_no_false_contrast_between_surface_and_inner`가 겉/속 대조 역접 구문을 lint 한다.
   - **재물 주장 태그(`wealth_claims`, ilju.json 1.1.0 — 2026-10-13 데굴님 확정)**: 일주 사전은 60일주 공용 문안이라 개인의 재물 판정 근거가 될 수 없다. 재물 관련 문장을 문장 단위로 `type` 태그한다 — `fortune_assertion`(재물복 단정) · `interest`(관심·성향) · `ability`(능력 평가, `ability_kind`=business/wealth_sense/preservation/practical_gain 필수) · `accumulation`(축재 결과) · `cultural_symbol`(띠 동물 등 문화적 상징). 복합 문장은 `clauses`에 절별 의미(재물 무관 장점은 `other`)를 기록하고, 무관한 장점이 함께 빠지면 `split_review: true`로 분리 감수 대상임을 표시한다(명리적 부정 판정이 아니다). 서술 블록(`chart_interpretation._serialize_ilju`)은 **재성 역할과 무관하게 문장 유형으로** fortune_assertion·accumulation·ability를 생략하고 고쳐 쓰지 않는다 — ability는 능력 종류별로 필요한 근거(수익 구조 ≠ 사업 판단력, 수익 창출 ≠ 보존·관리)를 현재 엔진이 구분하지 못해 근거 부족으로 생략한다. interest·cultural_symbol은 유지하되 상징은 개인 재물복의 근거로 쓰지 않는다(`context_reducer.ILJU_WEALTH_USE_RULE`가 일주 블록 바로 뒤에 항상 실림: 재성 용희기구한은 작용의 유불리이지 재물 능력의 유무가 아니며, 시기·축재 결과는 운을 함께 확인). validate 단계가 태그 원문 존재·`ability_kind` 정합·`split_review` 절 기록을 교차검증한다. 회귀: `tests/unit/test_ilju_wealth_claims.py`(60일주 전수·재성 역할 5종).
   - **감수 대기(2026-10-13 등록)**: ① 戊子 — 물상·서사 대부분이 재물 내용이라 생략 후 남은 문장만 쓰는 상태(물상 줄 없음, "샘을 너무 깊이 감추면"의 '샘'이 앞 문장 생략으로 지시 대상을 잃음). ② `split_review` 복합 문장 — 아래 표의 재물 무관 장점이 함께 빠져 있어 절 분리 문안이 필요하다. ③ ability 문장 전체 — 능력 종류별 검증 근거(엔진 신호) 정의 후 복원 여부 결정. 이번에 자체 생성 오류 감사기(생성 후 결정론 교정)는 보류했으며, LLM 자체 생성 빈도가 낮다는 것은 확인되지 않은 가정이다.

| 일주 | 위치 | 문장 | 함께 빠진 재물 무관 내용 |
|---|---|---|---|
| 乙丑 | narrative | 푸른 소가 묵묵히 밭을 갈듯, 화려하게 떠벌리지 않으면서 실속은 야무… | 화려하게 떠벌리지 않음 · 알고 보면 제일 단단한 사람이라는 평판 |
| 甲戌 | narrative | 재물을 다루는 수완이 통이 커서 푼돈보다 목돈의 흐름을 읽고, 일을 … | 일을 맡으면 자기 일처럼 끌고 가는 주인의식 |
| 丁丑 | narrative | 무언가를 깊이 파고들어 연구하는 끈기가 있어 전문 분야에서 실력자가 … | 연구하는 끈기·전문 분야 실력자 |
| 壬午 | narrative | 사람을 끌어당기는 친화력이 있고, 일에서는 손에 잡히는 실속을 야무지… | 사람을 끌어당기는 친화력 |
| 壬午 | narrative | 성실하게 흐르는 강물처럼 꾸준해서 재물도 차곡차곡 모이는 구조예요.… | 성실하고 꾸준함 |
| 戊子 | imagery | 큰 산속 깊은 곳에 숨은 옹달샘 — 묵직한 산의 겉과 맑은 재물의 샘… | 묵직한 산의 겉 |
| 戊子 | narrative | 이 일주는 산속의 옹달샘이라, 듬직하고 과묵한 외면과 반짝이는 재물 … | 듬직하고 과묵한 외면 |
| 戊子 | narrative | 차분히 관찰하다 좋은 기회를 조용히 잡아내는 눈썰미가 있고, 돈이든 … | 차분히 관찰하는 눈썰미 |
| 己丑 | narrative | 손에 잡히는 것을 차곡차곡 쌓는 저축형 기질이라 시간이 갈수록 단단해… | 시간이 갈수록 단단해짐 |
| 庚寅 | narrative | 이 일주는 숲에 길을 내는 도끼라, 생각이 서면 곧장 몸이 움직이는 … | 생각이 서면 곧장 움직이는 행동파·개척자 |
| 辛卯 | narrative | 일과 재물을 다루는 감각도 꼼꼼해서 허투루 새는 것이 없어요.… | 일을 다루는 꼼꼼함 |
| 癸巳 | narrative | 이 일주는 아침 햇살 속의 물안개라, 부드럽고 사근사근한 분위기 뒤에… | 부드럽고 사근사근한 분위기 |
| 癸巳 | narrative | 눈치가 빠르고 상황 파악이 정확해서 어디서든 제 자리를 빨리 찾고, … | 눈치·상황 파악이 정확함 |
| 乙未 | narrative | 재물을 다루는 손끝이 야무지고 부지런해서 살림이든 사업이든 알차게 키… | 부지런함 |
| 丙申 | narrative | 사교성이 좋고 화통해서 처음 보는 사람과도 금세 친해지고, 동시에 여… | 사교성·화통함 · 여러 일을 굴리는 멀티 능력 |
| 己亥 | narrative | 예의가 바르고 단정해서 어디를 가나 환영받고, 자신의 실속을 차분하게… | 예의 바르고 단정해 환영받음 |
| 己亥 | narrative | 노란 돼지는 예로부터 복을 불러오는 풍요로운 존재로 여겨져서, 타고난… | 노란 돼지는 복을 불러오는 존재 · 성실함 |
| 己亥 | traits.light | 타고난 재물 감각과 성실함… | 성실함 |
| 辛丑 | narrative | 손끝이 야무져 허투루 쓰는 것이 없어요.… | 손끝이 야무짐 |
| 甲辰 | narrative | 이 일주는 옥토에 뿌리내린 거목이라, 자기 분야에서 큰 그릇을 키워 … | 자기 분야에서 그릇을 키워 가는 뚝심 |
| 甲辰 | traits.light | 기회를 크게 키우는 사업 감각과 뚝심… | 뚝심 |
| 己酉 | narrative | 이 일주는 추수의 들녘이라, 심은 만큼 거두는 정직한 생산성과 꼼꼼한… | 정직한 생산성·꼼꼼한 마무리 솜씨 |
| 己酉 | narrative | 손끝에서 결과물이 차곡차곡 나오는 구조라 시간이 갈수록 곳간이 차요.… | 결과물이 차곡차곡 나옴 |
| 甲寅 | narrative | 옳다고 믿는 길은 손해를 보더라도 가는 대쪽 기질이 있어 시간이 갈수… | 손해를 보더라도 옳은 길을 가는 대쪽 기질 · 믿을 수 있는 사람으로 섬 |

4. **운영 로드는 발췌만** — 전체 사전 투입 금지(절대 원칙 2). Planner의 dictionaryScope가 질문 주제와 관련된 엔트리만 선별하고, 사용자별 고정분(일주·원국 활성 십성/신살/관계)은 캐시되는 프롬프트 prefix에 배치한다(docs/06).
5. **일간 중심·상황 의존 해석** — 십성·십이운성·관계 해석은 고정 키워드가 아니라 "일간 기준으로 원국 보유 시 / 운에서 들어올 때 / 용신·기신일 때"를 구분해 집필한다. 정교한 구분이 풀이 정확도를 결정한다(2026-06-12 사용자 확정).
6. **신살·암합 = 보조 자료(auxiliary)** — 풀이의 색채를 더하는 참고일 뿐 결론의 근거가 될 수 없다. `sinsal_text.json`·암합 엔트리는 `role:"auxiliary"`를 의무 표기하고, 신살/암합 단독으로 길흉·이벤트를 판정하는 서술을 금지한다(2026-06-12 사용자 확정).

### interpretations/dohwa_text.json (2026-10-13 신설 — 도화 정비)

**정비 기준(데굴님 확정)**: 글자 보유와 도화 성립을 구분하고, 판정된 사실만 '도화'로 풀이에 연결한다. 판정은 엔진 `saju_engines.dohwa.analyze_dohwa`(원국·운 미반영)가 하고 이 사전은 서술 재료만 준다.

| 유형 | 판정 | 풀이 사용 |
|---|---|---|
| 가도화 | 子午卯酉 보유 — 내부 명칭 **사정지** 유지 | 개성·자기주장 성향으로만. 도화 성립·이성적 매력의 직접 근거 금지 |
| 진도화 | 연지·일지 삼합국 기준 년살 지지가 원국 자리에 있음(기존 신살 판정과 동일) | 기준 지지·성립 자리를 함께 기록. '도화가 있다'의 유일한 근거 |
| 월담도화 | 시지에 진도화 성립 | 진도화의 위치 하위 유형 — 별도 매력 가산 금지. 시주 미상이면 미확정 |
| 나체도화 | **도입(2026-10-13 데굴님 지시)** — 일지가 일간의 12운성 목욕인 일주(甲子·乙巳·庚午·辛亥, 엔진 `twelve_unseong` 값 기준). 포스텔러 소개 견해를 결합해 일주와 **천충지충**(天干四沖 + 지지충)인 원국 기둥 동반 여부를 함께 기록: 동반=두 견해 모두 성립 / 미동반=일지 목욕만으로 성립한다는 견해에 해당 / 시주 미상이고 알려진 기둥에 없으면 미확정 | 성향 "가식 없는 솔직함·꾸미지 않은 매력"(데굴님 제시 표). 진도화와 별도 유형 — 매력 점수 가산 없음 |
| 십성 조합 | 도화 성립 지지의 본기를 일간 기준 십성으로 계산해 비겁·식상·재성·관성·인성으로 분류(자리마다 기록). 편관·정관=관성도화, 편인·정인=인성도화 | 매력의 핵심·발현 방식(데굴님 제시 표 그대로) |

- 구조: `types`(sajeong·jin·wolldam·naked: condition·feature·basis·reviewed) + `combos`(5군: label·tenGods·core·manifestation·basis·reviewed). **사전 항목 9개(유형 4·십성군 5), 풀이에 실리는 해석 문구 8개**(가도화·월담도화·나체도화 특징 3 + 십성군 5 — 진도화 항목은 정의 전용이라 풀이 문구로 쓰지 않는다). validate가 유형 4종·십성군 5종 정확 커버리지, 라벨 `{군}도화`, 소속 십성 정합을 검사한다.
- **해석 문구 노출(2026-10-13 정정)**: 엔진 판정(유형·자리·기준·십성군)·사용 규칙(코드 상수 — 진도화만 '도화', 월담 가산 금지, 사정지 성향 전용)·해석 문구(특징·핵심·발현)를 **기본으로 함께 싣는다**. `reviewed`는 검토 상태 기록용이며 노출 조건이 아니다 — 검수는 실제 사용 결과(풀이)를 보고 판단한다. 노출 로그 `dohwa_text_exposed surface=chat thread=… turn=… keys=[…]` / `surface=report section=… keys=[…]`로 실답을 찾아 검토한다. 경위: 붙여 넣은 외부 검토 의견의 '검수 후 연결'을 지침으로 오인해 승인분만 싣는 게이트와 검수용 플래그(`SAJU_DOHWA_TEXT_REVIEW_EXPOSE`)를 넣었다가(ab49a5d), 데굴님이 실행 불가능한 지침이며 준 적 없다고 정정해 제거했다.
- **'도화 없음' 표현 한정**: 진도화가 없으면 "현재 분석 대상 원국에서 진도화가 확인되지 않음"으로만 쓰고, 운에서 들어오는 도화나 이 블록이 판정하지 않는 유형까지 부정하지 않는다.
- 풀이 블록 `structural_context.dohwa_structure_lines`: 노출 게이트 = 도화·매력·인상 직접 질문 / 관계 도메인 / 명식 분석(외적 인상 블록과 같은 결, 리포트는 결혼 자원 섹션). 보조 자료 표기·자리별 구분·중복 가산 금지·문구 범위 밖 단정 금지 규칙을 함께 싣는다.
- 소비처 정비: 결혼 자원(`charm_present`)·궁합은 글자 보유 조건을 제거했다(도화=진도화, 홍염=일간 기준 홍염 지지 — 각자 조건). 궁합의 개인 도화는 `SINSAL_DOHWA` 보조 신호로 분리해 두 사람의 끌림 점수에 넣지 않는다(한쪽 도화로 상호 끌림 단정 금지). 결혼 자원 일지 왕지 기질은 '도화형'과 "이성 인연이 잦고 끌림이 빠르나…" 서술을 빼고 "개성·자기주장이 뚜렷해 관계에서도 '내 페이스'를 지키려는 결"로 바꿨다. 외적 인상은 후보 비교 후 **D안 확정**(일지 진도화 1.2 · 일지 외 진도화·홍염 1.0 · 같은 진도화 중복 가산 없음 · 글자 보유 신호 제거). 기존 수치를 재사용했다는 사실만으로 가중 타당성이 확보되지는 않는다. 궁합 끌림 감소는 잘못된 가산 제거로 수용하며 기존 '강' 비율 복원 보정은 하지 않는다(7.7%는 이번 표본 결과일 뿐 정확도 검증이 아니다).
- **후속 항목 상태(2026-10-13 종료)**:
  - **질문 기간 운 도화(주제별 기간 질문) — 구현 완료.** '10월 5일 연애운'처럼 기간이 있고 도화가 관련된 질문(관계 도메인 또는 도화·매력 직접 질문)에 `chat_service._luck_dohwa_context`가 그 기간(일 14일·월 12개·연 3개 이내)의 운 기둥에서 운 도화를 뽑아 "[질문 기간 운 도화 — 원국 도화와 별개 층 … 질문한 기간에만 적용]" 블록으로 싣는다. 줄은 기간 총운과 같은 공용 빌더(`chart_interpretation.luck_dohwa_sinsal_line`)라 판정·십성군·기간 규칙이 같고, 기간 총운에 이미 실린 기간은 건너뛴다(중복 삽입 금지). 무관한 주제(직업·재물 등, 매력 직접 질문 제외)에는 붙이지 않는다. 로그 `dohwa_text_exposed surface=chat_luck_range`.
  - **운 도화 × 십성군 — 구현 완료.** 기존 운 진도화 판정(`sinsal_for_luck` '도화')을 그대로 쓰고, `saju_engines.dohwa.analyze_luck_dohwa`가 기준 지지(연지·일지 삼합국)와 운 지지 본기 십성(`LuckPillar.branch_ten_god` — 원국 일간 기준)으로 십성군을 붙인다. 기간 총운의 운 신살 줄(`chart_interpretation.build_luck_grounding`)에 운 종류·기간·운 간지·기준·십성군·십성군 문구('운에 적용된 설명')·사용 규칙(그 기간의 매력 노출·인연 기회로만, 타고난 성향·평생 매력 금지, 원국 도화와 구분)을 1줄로 싣는다. 두 기준이 같은 운 지지를 가리켜도 1건·1줄(가산 없음). 문구 키는 `PeriodFortune.dohwa_text_keys` → 로그 `dohwa_text_exposed surface=chat_period thread=… turn=… period=… keys=[luck_combo:…]`. 별도 승인 게이트 없음.
  - **역마형·화개형 — 구현 완료.** 소비처 검색(풀이·리포트·궁합·인상·적성) 결과 글자 기준으로 신살 이름을 붙이던 곳은 결혼 자원 일지 기질 한 곳이었다 — 생지 '역마형'·이동 지향, 고지 '화개형'을 빼고 글자 성향만 남겼다(신살 이름은 상대 12신살 성립 시에만). 구조 패턴 '역마형(驛馬刑, YEOKMA_PUNISHMENT_ACTIVE)'은 이미 상대 역마 성립+형 기준이고, '이동지 충돌(MOVEMENT_BRANCH_CLASH)'은 충·형 관계가 있어야 하며 '역마 아님·보조 전용'으로 분리돼 있어 유지. 신살 사전의 이동지·사고지 표지 문구도 이미 '보유만으로 역마·화개를 뜻하지 않는다'로 분리돼 있다. 새 명리 규칙·가중치는 추가하지 않았다.
  - **나체도화 — 구현 완료(데굴님 지시).** 아래 조사 기록 끝의 결정 참조. `analyze_dohwa` 의 `DohwaProfile.naked`(일주·천충지충 기둥·동반 상태), 원국 도화 블록 1줄(견해 구분·성향 문구·별도 유형 규칙), 노출 키 `type:naked`. 외적 인상·결혼 자원·궁합 점수에는 넣지 않는다.
- **십성 오기 검사(2026-10-13)**: 원국 지지 자리어(연지·월지·일지·시지) 바로 뒤의 십성·십성군을 엔진값과 대조해 명확한 불일치만 재호출 없이 교정하고 조사를 받침에 맞춘다(`saju_engines.ten_god_label_audit`, 채팅 `finalize_answer_full`·리포트 섹션 후처리). 자리어 나열·십성 나열·다른 간지 글자·운 표현 직후·다인 답변(동반자 공동 풀이·궁합)은 건너뛰고, 시주 미상이면 **시지만** 건너뛴다(연지·월지·일지는 그대로 검사). 실답 계기: 프롬프트 '월주 丙子 · 지지 편관'인데 답변 "월지에 자리한 정관".
- 전후 비교(2026-10-13, `scripts/compare_dohwa_consumers.py`, 1950~2009 7일 간격 3,131명·60일주 전부, 결과 `var/compare_dohwa_20261013.txt`): 결혼 자원 도화 표기 70.1%→28.4%, 도화·홍염 끌림 문장 77.9%→49.8%. 궁합 끌림 밴드(1,565쌍) 강 51.5%→7.7%(강→중 43.8%, 중→약 16.1%). 외적 인상 notable 이상 — 현행 A 55.9%, B(성립 기준) 47.7%, C(B+글자 0.3 통합) 48.8%, D(글자 신호 제거) 43.1% → D안 적용. 1차 실행은 9일 간격이라 일지가 辰戌丑未만 표집돼 무효였다 — 스크립트가 60과 서로소 간격·60일주 커버리지를 검사한다.

#### 나체도화 조사 기록 (2026-10-13 — 조사 경위, 같은 날 도입 결정)

제시 목록(甲子·乙巳·丁亥·庚午·辛亥·戊午 일주)의 정의·출처·성립 조건을 확인했다. 정비 기준은 "목욕 일주라는 사실만으로 나체도화와 동일시하지 않고, 출처별 정의를 확인한다"였다(목욕 기준 사용 자체를 금지한 것은 아니다). 확인한 자료들 사이에 정의가 달랐고 제시 목록 전체를 뒷받침하는 근거를 확보하지 못해, 목록을 임의로 합치지 않고 **일단 미도입으로 종료**했다(이후 같은 날 데굴님 지시로 아래 '결정'대로 도입 — 현재 상태는 도입).

| 자료 | 정의·성립 조건 | 해당 일주 |
|---|---|---|
| 포스텔러 X 게시물(un7qi3) | 일지가 12운성 목욕지(목욕=도화 대응). 일주만으로 성립한다는 입장과 **천충지충까지 있어야** 한다는 입장이 함께 소개됨 | 甲子·庚午·辛亥·乙巳 |
| 网易号 "甲子家"(2020-04-24) | 확인한 해당 자료에서는 '裸形桃花'를 甲子일에 월주·시주 庚午(또는 庚午에 甲子)인 경우로 정의 — 두 천간이 모두 목욕을 만나고 지지가 충. 별도 항목으로 '日主自坐沐浴'(甲子·乙巳·辛亥)·'日主桃花'(甲子·乙巳·庚午·辛亥·甲午·庚子·癸亥)를 따로 듦 | 甲子·庚午의 기둥 조합 |
| 무신 정리 글(moooshin) | "일주 자체가 도화의 왕지나 목욕지에 앉아 있는 구조" — 본문 목록과 표 목록이 서로 다름(정화/정유) | 甲子·乙巳·庚午·辛亥 + 불일치 1 |
| 사주클래스 | 일지 자체가 도화이면서 목욕지와 함께 읽는다는 설명뿐 — 성립 규칙·목록 없음 | 없음 |

- 결론: ①확인한 자료 다수는 '일지 목욕'(甲子·乙巳·庚午·辛亥)으로 정의했다. ②포스텔러 게시물은 천충지충을 추가 요건으로 보는 입장도 함께 소개했고, 확인한 网易号 자료에서는 특정 기둥 조합(甲子+庚午)으로 정의해 자료 간 정의가 달랐다. ③확인한 자료에서는 제시 목록의 丁亥(12운성 태)·戊午(제왕)를 포함하는 근거를 찾지 못했다. 정의 차이와 근거 미확보로 당시에는 미도입으로 두었다(추가 조사는 완료 조건이 아니다) — 이후 결정은 아래.
- 도입 조건: 정의·성립 조건이 하나로 확정된 출처(원전 또는 데굴님 확정 기준)가 주어지면 진도화와 별도 유형으로 기록하고, 기존 매력 점수에 자동 가산하지 않는 형태로 구현한다.
- **결정(2026-10-13 데굴님 지시)**: '일지 목욕'(甲子·乙巳·庚午·辛亥) 정의와 포스텔러 게시물이 소개한 견해(일주만으로 성립 / 천충지충까지 있어야 성립)를 합쳐 적용한다 — 일지 목욕이면 성립으로 보고, 천충지충 동반 여부를 함께 기록해 어느 견해에서 성립하는지 구분한다. 제시 목록의 丁亥·戊午는 이 정의에 해당하지 않아 포함하지 않는다. 운 기둥과의 천충지충(운에서 들어오는 경우)은 이번 범위 밖.

### relations.json (항목 예)

```json
{
  "id": "rel_甲己合",
  "type": "stem_combination",
  "name": "갑기합",
  "participants": ["甲", "己"],
  "resultElement": "土",
  "possibleModes": ["합화", "합반", "합래", "합거"],
  "eventDomains": ["career_change", "contract", "relocation"],
  "baseScore": 0.6
}
```

### favorability_rules.json (항목 예)

```json
{
  "ruleId": "unfavorable_ten_god_activation",
  "condition": { "favorability": "기신", "tenGod": "정관" },
  "effect": {
    "polarity": "negative_or_forced",
    "scoreModifier": -0.25,
    "interpretation": "책임, 압박, 강제성 증가"
  }
}
```

이 사전이 없으면 모든 합·충이 무차별 이벤트가 된다. 용신=긍정 강화 / 희신=완만한 긍정 / 기신=부담·강제성 / 구신=손실·왜곡 / 한신=조건부.

### interpretations/transit_peer_mobility_text.json + event_engine/transit_ten_god_branching.json `peer_yongsin_mobility_rules` (2026-10-14 데굴님 확정)

- 규칙: **비겁(비견·겁재)이 용신인 명식에 세운·월운으로 비겁이 들어오면 직장·역할 이동(career_change) 후보를 생성**한다. 이동은 자의(독립·이직)·타의(권고사직·배치 전환) 양방이라 polarity 는 조건부. 간여지동(천간·지지 같은 십성)은 그 기운이 **강하게** 들어온 경우로 기준점이 가장 높고, 약하게(한쪽) 들어와도 관성과의 충 등 다른 작용으로 풀이가 바뀔 수 있어 후보는 항상 만들고 유입 강도만 나눈다(same_god 68 · same_group 58 · stem_only 50 · branch_only 44). 상위 층(대운·세운)에 비겁 뿌리가 있으면 근거 층(`candidate_source_layers`)과 reason `PEER_UPPER_SUPPORT_{layer}`에 적는다. 구현 `saju_engines.peer_mobility_seed`(브랜처 직후 합류 → 6계층 보정 공통), 플래그 `SAJU_PEER_YONGSIN_MOBILITY_ENABLED`(기본 ON).
- 근거: 실사례 `life_event_cases.jsonl` 20261013_career_1 — 1980-11-22 09:40 서울 남(용신 土), 2026-10 戊戌월(겁재 간여지동) 권고사직. 수정 전 엔진은 그 달 career_change 후보가 없었고 '강한 용신운 · 재물 변화 우세'로 읽었다.
- 해석 문구 사전 `transit_peer_mobility_text.json`(항목 3: same_pillar·peer_yongsin_mobility·weak_inflow): `chart_interpretation.incoming_ten_god_note`가 운 간여지동(천간·지지 같은 십성)과 비겁 용신 유입 조건에 맞는 문구를 고르기만 한다(작문 금지). validate가 3 id 정확 커버리지·단정 어휘(반드시·확실히·틀림없이·무조건)를 검사한다. 사건 유형 사전 `event_process_types.json` '이동·교체·재편'의 reason_prefixes 에 `PEER_YONGSIN_MOBILITY` 등록.
- 개인 캘리브레이션: 같은 사건을 `subject_life_events`에 confirmed(delayed_outcome) 1행으로 적재(데굴님 승인) — 개인 시그니처 past_event_match 에 쓰인다.

### event_engine/transit_ten_god_branching.json `favorable_role_tiering` · `transit_clash_mobility_support` (2026-10-15 데굴님 승인)

- 배경: `YongiQualityEngine`이 같은 극성(용신·희신·강한 용신)의 **모든** 후보에 `polarity_rules` 배율을 곱해, 상관 용신의 충돌·이탈(career_change 41)·편관 용신의 압박·편인 용신의 보류가 용신이라는 이유로 더 강해지고 발표·취업·입학 같은 유익형은 뒤에 남았다(외부 검토 지적, 2026-10-15). 사건 '종류'는 십성이 정하고 용·기신은 유불리라는 원칙은 유지하되, **역할에 따른 후보 순위 조정**을 허용한다.
- `favorable_role_tiering`: 용신 역할(`roles`)일 때 **유입 십성별 유익형 사건 목록**(`favorable_events_by_ten_god`, 10십성)에 든 후보에만 모드 배율(`modes`: a=1.10 / b=1.20)을 곱하고 그 외는 1.00. 기존 `polarity_rules` 배율은 이 모드에서 쓰지 않는다(한 곳에서만 곱한다 — 중복 곱 금지). 기신 쪽(quality_flip)은 불변. 기존 단일 운 규칙에 없는 유익형은 `extra_base_events`(편관→promotion 26·편인→creative_output 26)로 모드가 켜졌을 때만 브랜처 기본 후보에 더한다. 출산은 현실 게이트 대상이라 유익형에 넣지 않고, '자립·협력·문제 해결·책임 수행·전문성 활용'은 사건 키가 아니라 작용이라 `yonggi_quality_matrix.json` 용신 문구가 담는다. 용신이라는 이유만으로 취업·승진·입학을 자동 우선하지 않는다(기본점·관계 근거 유지). reason `YONG_TIER_FAVORABLE`(한글 "용신 유익형 가중") / `YONG_TIER_FLAT`(감사용). 구현 `saju_engines.favorable_role_tiering` + `YongiQualityEngine(tiering, tier_mode)` + `TenGodEventBrancher(extra_base_events)`. 플래그 `SAJU_YONG_TIERED_MULTIPLIER_MODE`(off 기본 / a / b — `validate_flags`가 그 외 값을 거부). 비겁 용신 이동 시드(`peer_yongsin_mobility_rules`)와 기준점은 불변 — 그 후보는 유익형 목록 밖이라 모드에서 FLAT(1.00).
- `transit_clash_mobility_support`: 거버닝 스택의 **서로 다른 운 층 사이 지지 충**(대운 壬辰↔월운 戊戌 辰戌충 등)을 이동형 후보(`events`: career_change·relocation)의 **보조 근거**로 `bonus`(4)만큼 후보당 1회 가산한다. 운↔운 충은 층간 충(계층형 grounding)·재물 충개고·합화 상태에서는 이미 계산되지만 사건 점수의 관계 보정(`RelationPalaceEngine`)은 운↔원국 궁위 충만 다뤄 직장·소속 변화 후보에 닿지 않았다. 그 충만으로 '무엇이 변하는가'를 특정하지 않으며, 같은 충을 같은 사건 안에서 여러 이름으로 반복 가산하지 않는다(쌍 전부를 reason 1건 `TRANSIT_CLASH_{층}{지지}-{층}{지지}`에 기록, 한글 "운끼리 충(변화 보조 근거)"). 궁위 관계 보정과 같은 raw 단계(용신 배율 앞)에 둔다. 구현 `saju_engines.transit_clash_support`, 플래그 `SAJU_TRANSIT_CLASH_SUPPORT_ENABLED`(기본 OFF).
- 값은 명리의 확정 수치가 아니라 초기 설계값이다. `scripts/casebook_replay.py --yong-tier-mode {off,a,b} [--transit-clash-support]`로 85사례를 같은 셸에서 재생해 비교하고(시점이 있는 outcome 의 상위 3 적중·방향 오탐, 미기록은 확인 불가로 제외), 적중이 늘면서 오탐이 늘지 않는 안을 택하되 같으면 배율이 작은 a안. 측정 결과는 WORKLOG 2026-10-15 참조. 두 사전 절 모두 reviewed:false.

### interpretations/twelve_stages_text.json `natal_by_palace` — 원국 12운성 궁위별 서사 (2026-10-15 데굴님 지시 '적용 후 감수')

- 외부 교재(wahnjaesky 4장) 대조에서 우리 사전은 단계별 natal 1문장뿐이고 교재는 연·월·일·시 궁위별 해석을 둔 것이 차이였다(`doc/v2_2/EXTERNAL_TEXT_GAP_WAHNJAESKY.md` P1-1). 12단계 × 4궁위 = 48문장을 완화 어휘로 번역해 추가(연주=조상·초년, 월주=부모·형제·청년기·사회 진입, 일주=나·배우자·중년, 시주=자녀·말년). 교재의 단정·흉 어휘('부모 인연 없음', '처를 극함')는 '연이 옅다·거리가 벌어지기 쉽다'로 옮겼다.
- 노출: `chart_interpretation._build_excerpts`가 기둥마다 `kind=twelve_stage_palace`, key "연주 운성 장생" 형식으로 한 줄씩 명식 해석 자료에 싣는다(채팅 구조 블록·리포트 명식 prefix 공용, 시주 미상이면 시주 줄 없음). 문체·서사 전용 — 점수·후보 비개입. 토큰 축소 경로(excerpts[:4])에서는 뒤 순서라 먼저 잘린다.
- lint: 4칸 필수·15자 이상·단정 어휘 금지(`_lint_twelve_stages_text`), 단정 표현 테스트(`test_interpretations_dict`)에 포함. reviewed:false — 실답 노출 로그로 감수.
- 1.1.0(2026-12-03, EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §13-6): 건록 natal·metaphor 를 '막 홀로 서서 의욕과 힘은 크나 아직 손에 익지 않아 부딪치며 배우는 때'로 고쳤다(원문 12운성 네 구간 흐름 — 통설의 자립과 이어짐). core·basis·incoming·궁위별 문장은 그대로.

### interpretations/sinsal_text.json `천사` + sinsal_catalog `CHEONSA` (2026-10-15 데굴님 승인 — evidence 전용 길성)

- 외부 교재 3장 신살 36종 대조(gap 문서 §9)에서 후속 후보로 남긴 둘 중 천사만 추가(삼기는 성립 기준 이견·'귀기' 단정 우려로 보류). 성립: 월지 계절 寅卯辰→戊寅日, 巳午未→甲午日, 申酉戌→戊申日, 亥子丑→甲子日 — 일주 한 자리에만. 카테고리 noble_stars·positive, 신살은 evidence 전용(게이트·점수 비개입, daily 신살 채널 8종 밖). 운 신살로는 들어오지 않는다.
- 문구: 길신·auxiliary·flipSide(안일) 의무, 교재 '모친이 어질고 깨끗' 류 가족 단정은 싣지 않음. reviewed:false.

### 외부 교재 대조 P2 — 궁합 보완 2신호·여명 부성 대체 설명층·이중 충 표지·사생지 충 보조 (2026-10-15 데굴님 '권고대로')

- 궁합(`compatibility_engine._element_season_signals`): ①결핍 오행 보완 — 한쪽 오행 비중 <5% 를 상대가 ≥20% 로 가지면 `ELEMENT_COMPLEMENT`(보완, 끌림 가중 1) ②계절(조후) 보완 — 월지 계절이 여름↔겨울이면 `SEASON_COMPLEMENT`(보완), 둘 다 여름/겨울이면 '조후 쏠림' 보조(중립). 교재 기타절 '없는 오행을 가진 상대', '여름생은 겨울생과'. 궁합 정답 데이터가 없어 실답 감수로만 검증.
- 여명 부성 대체(`MarriageResourceProfile.spouse_star_substitute/_basis`): 관성 ≥30% → 인성 / 관성 미투출·<8% → 재성 / 비겁 ≥30%·인성 없음 → 식상 / 신왕·인성 ≥30%·식상 <5% → 재성. **설명 전용** — 배우자 별(여=관성)·점수·판정 불변, 배우자 블록에 "부성 대체 후보(통설·설명 전용)" 한 줄. 점수 반영 여부는 감수 후 별도 결정.
- 이중 충 표지(`event_engine_v2._apply_double_clash_flag`, 플래그 `SAJU_DOUBLE_CLASH_FLAG_ENABLED` 기본 ON): 원국 충 쌍에 든 지지를 운 지지가 다시 충하면 전 후보 fav_adj −STRUCTURE_PILLAR_PENALTY/2(=−0.05), reason `沖_이중충_{운지}→{원국지}`, 기록 키 `contributions.double_clash`. 점수·순위·사건 종류 불변(85사례 방향 오탐으로 측정 — 결과는 WORKLOG).
- 사생지 충 보조(`risk_auxiliary` 구조 플래그 `life_branch_clash` + `risk_auxiliary_amplifiers.json` `AUX_HLT_LIFE_BRANCH_CLASH` strength 0.2): 운 지지가 원국 지지와 寅申·巳亥 충이면 건강·사고 family 후보(흉 극성)에만 보조 증폭. 교재 '사생지 충=병·사망' 은 단정 금지로 번역.
- 합성 감사(용신 9규칙·격국 조건, 보고서만): `var/audit_textbook_rules_20261015.md`, 요약은 `EXTERNAL_TEXT_GAP_WAHNJAESKY.md` §8.
- 테스트 `test_textbook_p2_20261015.py` 5건, `test_risk_auxiliary_amplifiers` 16항목.

### event_engine/transit_ten_god_branching.json `yearly_ten_god_signal_rules` — 세운 육신별 사건 신호 5계열 (2026-10-15, 외부 교재 6장 대조)

- 교재 6장 '세운 육신별 사건표'(비겁·재성·관성·인성·식상년)를 브랜처 단일 운 규칙 10종·조합 규칙과 대조한 결과 대부분은 이미 대응(겁재=손재·분쟁, 재성=재물·계약·혼인, 관성=취업·승진·소송, 인성=문서·학업, 식상=표현·직업 전환). 우리 규칙에 없던 5계열만 보조 규칙으로 — 값은 초기 설계값·감수 대상.
  ① `JIECAI_RESTRAINED_BY_OFFICER`: 겁재 운(세운·월운)인데 원국 천간·지지 본기 또는 대운에 관살이 있으면 겁재 단독 규칙(SINGLE_JIECAI)에서 나온 분쟁·손재 후보 ×0.85(제거 아님). ② `SAME_GOD_HAP_{PEER|AUTHORITY|WEALTH}`: 운 천간이 원국 천간과 천간합을 이루면 비겁=관계 변화·분쟁 +2, 관성=결혼 신호·관계 변화 +2(부정 주의·성사 양면), 재성=결혼 신호 +2(초안 +4 → 85사례 재생에서 결혼 신호 1위 150→347 급증이라 +2로 하향: 271, 적중 동일). ③ `RESOURCE_WEALTH_HAP_SPECULATION`: 인성 운 천간이 원국 재성 천간과 합 → windfall +6(없으면 30 시드; 횡재 가드 유지). ④ `OFFICER_YEAR_RELOCATION`: 관성 세운에 relocation 후보가 없으면 26 시드. ⑤ `OUTPUT_YEAR_RELATIONSHIP_CHANGE`: 식상 세운에 relationship_change 후보가 없으면 30 시드. 시드 극성은 뒤 계층 `_period_role` 이 덮어쓴다.
- 구현 `saju_engines.yearly_ten_god_signals`(브랜처·시드 합류 직후, 성별 가중 앞), `EventEngineV2(enable_yearly_ten_god_signals)`, 플래그 `SAJU_YEARLY_TEN_GOD_SIGNALS_ENABLED`(기본 ON). 한글 라벨 5종(`llm_event_serializer`). `scripts/casebook_replay.py --no-yearly-signals`로 OFF 재생.
- ON/OFF 는 점수 규칙이므로 **85사례·실사례 적중률**로 정한다(데굴님 2026-10-15 정정): 재생 결과는 WORKLOG. 테스트 `test_yearly_ten_god_signals.py` 6건(규칙 로드·세운 전용 시드 / OFF 불변 / 관살 유무별 겁재 완화 / 관합 가중 / 세운 시드 '없을 때만' / 한글 라벨).

### 외부 교재 대조 P1 문구층 4종 + 육친표·유익형 근거 (2026-10-15 데굴님 '적용 후 감수' — 전부 노출)

- `interpretations/relation_palace_pairs_text.json`(신규): 원국 **충·파·해**가 서로 다른 두 궁위 사이에 성립할 때 '어느 자리끼리'의 육친 서사 — kind 3 × pair 6(연-월·연-일·연-시·월-일·월-시·일-시) = 18문장(교재 2장 위치별 해석을 '긴장·거리·과제' 어휘로 번역). `chart_interpretation._relation_palace_pairs` → 발췌 `kind=relation_palace`, key "충 월주-시주(亥·巳)". 같은 (kind, pair)는 1회. lint: 18칸 정확 커버리지·단정 금지.
- `interpretations/void_ten_god_text.json`(신규): 원국 공망 글자(연·월·시지)의 **본기 십성별** 서사 10문장(교재 4장 공망 육신 해석 번역). 발췌 `kind=void_ten_god`, key "공망 巳(시주 정인)". 공망 활성(충발·전실·합) 의미론은 기존 그대로(`GONGMANG_HAP_SEMANTICS`). lint: 10십성 커버리지·단정 금지.
- `health_element_organs.json`: `stems`(10)·`branches`(12) 신체 **부위**와 `clash_pairs`(오행 상전 5쌍 **계열**) 추가 — 질병명은 싣지 않는다(교재의 암·중풍 등은 번역 시 제외, 테스트로 금지어 고정). `structural_context._health_letter_lines`가 취약 오행에 속한 원국 글자의 부위(최대 4)와 상전 계열을 [원국 건강 취약 구조] 블록에 덧붙인다(취약 장기가 없으면 침묵).
- `career_fields.json` `conditions`(11종): 격국·신살 조건층(의약=현침 희용신, 법조=寅巳申·丑戌未 형 희용신, 교육=丙/火, 역술·종교=丙丁·寅午戌·辰戌巳亥, 언론=丁/비겁 강, 기계=金, 중개=土·水, 군경=戊庚壬·형·辰戌巳亥, 운수=희용신 충, 의류=木+辰戌 충, 해운·요식=水+식상 강). `career_field._evaluate_conditions`가 원국 사실(글자·상호작용·용기신 역할·십성군 %)로 판정해 근거 문자열과 함께 `facts.conditions` 로 싣고, 블록에 "[격국·신살 조건 — 보조 신호(단독 확정 금지)]"로 렌더. `ConditionRule`/`ConditionHit` 타입.
- `interpretations/ten_god_relations.json` 1.0.2: 교재 4장 육친표 누락 칸 — 여명 재성=시어머니, 남명 식신=장인·장모, 남명 편관=조부(자녀와 병기), 남명 정인=장모(어머니와 병기). 가족 칸은 관계 질문에서만 쓰는 정책 불변.
- `favorable_role_tiering.literature_basis`: 교재 사길신/사흉신/중성 분류를 유익형 목록의 문헌 근거로 기록(중성 비견·편재는 유익형 최소).
- 테스트 `test_text_layers_20261015.py`(위치 쌍 실사례 월-시 충·중복 없음 / 공망 시지 巳 발췌·무공망 명식 침묵 / 질병 부위 사전·금지어·취약 오행 정합 / 직업 조건 사전·판정·렌더·실사례 土 중개), `test_agent_relations` 갱신.

### event_engine/transit_ten_god_branching.json `peer_gisin_mobility_rules` + 유익형 근거 코드 (2026-10-15 데굴님 확정)

- 유익·불익의 기준(데굴님): 이동이 자발인가 타의인가가 아니라 **이동 뒤 흐름이 좋은가**. 떠밀려 나가도 그 덕에 맞는 자리로 가면 복이 될 수 있고, 스스로 택해도 화가 될 수 있다. 주체는 미상(`[이동 주체 미상]` 지시문)으로 두고, 흐름은 용신·기신이 정한다.
- 유익형 편입: `favorable_role_tiering.favorable_reason_prefixes = ["PEER_YONGSIN_MOBILITY"]` — 비겁 용신 이동 시드는 사건 키(career_change)로는 흉형과 구분되지 않아 **근거 코드**로 유익형을 인정한다(`FavorableTieringRule.is_favorable(..., reason_codes)`). 모드 a 에서 실사례 2026-10 이동 후보 66→73(순위 2위 유지). 품질은 '기회 가능성'이지 결과 확정이 아니며 문구도 "나쁘지 않게 흐를 수 있다"까지만.
- 기신 대칭 시드 `peer_gisin_mobility_rules`(id `PEER_GISIN_MOBILITY`, `favorability_any: ["기신"]`, 그 외 용신 절과 동일 — 층 세운·월운, 기준점 same_god 68·same_group 58·stem_only 50·branch_only 44): 비겁이 기신인 명식에 비겁 운이 들어오면 경쟁·분탈 압박 속의 이동(불익) 후보. 극성 자리표시 GI, 길흉은 뒤 계층 기신 품질 반전(압박·손실·충돌). 해석 문구 `transit_peer_mobility_text.json` `peer_gisin_mobility`(4 id 정확 커버리지로 lint 갱신), `event_process_types.json` '이동·교체·재편' reason_prefixes 에 등록. 구현 `peer_mobility_seed.load_peer_mobility_rule(dicts, GISIN_SECTION)` + `EventEngineV2(enable_peer_gisin_mobility)`, 플래그 `SAJU_PEER_GISIN_MOBILITY_ENABLED`(기본 ON). 실사례 없음 — 85사례 재생에서 시점 있는 outcome 적중 23/오탐 8 불변, 연도 top-1 career_change 3957→4050·social_conflict 107→95(분포만 이동).
- 검증 픽스처: 1985-05-20 10:00 서울 남(己未 일주, 土=기신) — 2026-10 戊戌(겁재·겁재)에 PEER_GISIN_MOBILITY·PEER_INFLOW_SAME_GOD 후보, 용신 실사례(1980-11-22)에는 기신 시드 없음, 한신·희신·구신 비겁은 문구 침묵.

### event_engine/transit_ten_god_branching.json `role_event_seed_rules` + interpretations/transit_role_event_text.json — 역할별 사건 전환 (2026-10-16 데굴님 확정 6규칙)

- 배경: 사건 종류는 십성 단일 운 규칙이 정하고 용·기신은 배율·품질만 바꾼다(2026-06-16 분리 원칙). 그래서 사흉신(상관·편관·편인)이 **용신**인 명식의 그 십성 운은 흉성 기본 가지(충돌·이탈 / 압박 / 보류)에 용신 배율만 붙고, 사길신(정관·정인·식신)이 **기신**인 명식의 그 운은 길성 기본 가지(취업 / 문서 / 성과)에 압박 품질만 붙어 사건 종류가 현실과 어긋났다. 비겁 이동 시드에 이은 **두 번째 예외**이며, 브랜처 기본 가지는 바꾸지 않고(브랜처는 favorability 를 모르는 채 유지) 같은 자리(브랜처 직후 합류)에서 역할별 사건 후보를 시드로 더해 **순위로** 전환한다.
- 규칙 6종(`rules[]`, 규칙별 `enabled`): 상관 용신 → creative_output·public_exposure / 편관 용신 → job_gain·promotion / 편인 용신 → education_admission·creative_output / 정관 기신 → career_change / 정인 기신 → preparation_delay / 식신 기신 → health_attention·wealth_change. 역할 판정은 **유입 십성의 오행**(일간 기준 십성군 → 오행, `role_event_seed.incoming_element`)이 fav_map 에서 용신/기신인가로 한다 — 상관·식신은 같은 오행이라 "상관 용신"은 식상 오행이 용신이고 들어온 십성이 상관인 경우다.
- 기준점·강도: 비겁 시드와 같은 유입 4단계(`base_by_inflow` same_god 68·same_group 58·stem_only 50·branch_only 44), 둘째 사건은 `secondary_ratio`(0.85). 근거 코드 `ROLE_SEED_<십성>_<YONG|GI>` + `ROLE_INFLOW_*` + `ROLE_UPPER_SUPPORT_<layer>`(상위 층 같은 십성 뿌리), 기여 키 `role_event_seed`(비겁 시드 기여와 별도 보존). 극성 자리표시는 용신 규칙 YONG·기신 규칙 GI(뒤 계층 `_period_role` 이 덮어쓴다). 용신 규칙 3종의 사건은 `favorable_role_tiering` 유익형 목록에 이미 있어 품질군 차등 모드에서도 유익형이다.
- 문구층(항상 노출): `transit_role_event_text.json` 6항목((십성, 역할) → text, `RoleEventTextFile` 6 id 정확 커버리지·id↔십성×역할 일치·단정 어휘 lint). `incoming_ten_god_note` 가 운 천간·지지 십성 각각의 (십성, 역할)이 사전에 있으면 1회 부착 — 채팅·리포트 공용 직렬화라 두 입구에 같이 나간다. 사길신 용신·사흉신 기신은 대상이 아니다(기본 가지가 맞다).
- 점수층: `saju_engines.role_event_seed`(`load_role_event_seed_config`·`produce_role_event_seeds`·`merge_role_event_seeds`), `EventEngineV2(enable_role_event_seed, role_event_seed_rule_ids)`, 플래그 `SAJU_ROLE_EVENT_SEED_ENABLED`(코드 기본 OFF — 회귀 기준선, 운영은 `.env.beta` 로 ON), health `role_event_seed_enabled`, `casebook_replay --role-event-seed [--role-seed-only RULE_ID]`, 한글 라벨 11종.
- 측정(2026-10-16, 85사례 180명식 같은 셸 off/on, 시점 있는 outcome 44건 상위 노출 적중·방향 오탐 |fav|≥0.1): **적중 23/오탐 8 → 23/8 불변**, 재물 '-' 2건의 fav 가 실제 방향으로 이동(CASE-023 R −0.0→−0.05, CASE-042 L −0.04→−0.11). 연도 top-1 분포: career_change 4197→4149·contract 2429→2384 감소, creative_output 2068→2112·education_admission 226→256·health_attention 197→235·preparation_delay 898→913 증가. 적중 하락 없음 → 데굴님 기준(점수 규칙은 적중률)상 ON 가능해 운영 노출·실답 감수. 규칙별 분리 측정은 합산이 무손실이라 85사례로는 변별이 없어 생략(`--role-seed-only` 로 재현 가능). 현대 실사례(`life_event_cases.jsonl`)는 아직 0건 — 규칙당 1건 등록이 후속.
- 검증 픽스처(전부 2026-10 戊戌 = 土 간여지동): 1978-09-02 남 丁(상관 용신) / 1978-10-27 남 壬(편관 용신) / 1978-06-17 남 庚(편인 용신) / 1979-02-25 남 癸(정관 기신) / 1978-10-16 남 辛(정인 기신) / 1978-01-14 14:30 여 丙(식신 기신). 두 사전 절 모두 reviewed:false.

### event_engine/transit_ten_god_branching.json `career_exit_lecture_rules` + interpretations/career_exit_lecture_text.json + career_fields.json `peer_stem` + 사건 키 `career_leave` — 외부 강의 「직장을 그만두거나 이직해야 할 때」 번역층 (2026-10-29 데굴님 결정)

- 배경(대조 문서 `doc/v2_2/EXTERNAL_TEXT_GAP_CAREER_EXIT_LECTURE.md`): 브랜처는 운 신호만 조합해 **원국 천간 정관 × 운 상관(환경형)·원국 천간 상관 × 운 정관(자기형)** 이 사건 시드로 서지 않았고(정관격일 때 運破格 감점만), 겁재 이동 시드는 비겁이 용신·기신일 때만 있었으며, 편인 운의 휴직(복귀 전제의 긴 휴가 — 완전 이탈 아님)은 사건 키가 없었다.
- 사건 키 `career_leave`(휴직·휴가, 복귀 전제) 신설 — `EventKeyV2` 22종. 레지스트리 전수 반영: taxonomy_v2(라벨 "휴직·휴가(복귀 전제)"·progress·career·질의어 휴직/육아휴직/병가/안식년/휴가), `events/taxonomy.json`, `event_forms.json`(휴직·장기 휴가·병가·출산 육아·'쉬고 싶은 마음' 5형), `intent_event_filter.json`(career·health include), `yonggi_quality_matrix.json`(용신=계획된 쉼 / 기신=밀려서 쉼), `twelve_stage_modifier.json` event_channel_evidence(stamina_down·pace_down·disengage 중심), `relationship_event_vocab.json`, `process_event_compatibility`(NOT_PROCESS_GATED), `opportunity_engine`(career·health_safety), 리포트 `career_risk` view. 원장에는 휴직 행이 없어 적중률 측정 불가 — shadow 관측만. **2026-10-30 보완(점검에서 누락 발견)**: `context_reducer._DOMAIN_EVENT_KEYS["career"]`·`planner._DOMAIN_GRAPH_SCOPE`(CAREER·HEALTH — 직업 질문에서 `graph_scope` 필터로 career_leave 후보가 빠지던 공백), `conflict_resolver_duration.json` progressive(휴직은 몇 달~1년 단위 — 2024년 육아휴직 평균 8.8개월, 고용노동부 통계), `transit_ten_god_branching_addendum.json` volition(self_initiated·externally_forced — 용신=계획된 쉼/기신=밀려서 쉼과 정합)·delayed_or_blocked(편인)·`CAREER_LEAVE_VS_CAREER_CHANGE` 구분 규칙(휴직≠퇴사), `event_process_types.json` separation(분리·중단, adverse)·relief(부담 경감, favorable). 질의어 '휴직' → career_leave 는 `EVENT_WORDS` 에 이미 있었다(점검 보고의 '매핑 없음'은 오인).
- 점수층 `career_exit_lecture_rules`(규칙 4종, 규칙별 `enabled`): `CXL_NATAL_OFFICER_LUCK_OUTPUT`(원국 천간 정관 + 운 상관 → career_change, cause=environment) / `CXL_NATAL_OUTPUT_LUCK_OFFICER`(원국 천간 상관 + 운 정관 → career_change, cause=self) / `CXL_PEER_NEUTRAL_MOBILITY`(겁재 운, 비겁 역할 희신·한신·구신 → career_change, 기준점 58·50·44·38 — 용신·기신 시드보다 한 단계 낮음, 비견 제외) / `CXL_PIANYIN_LEAVE`(편인 운 → career_leave, 58·50·44·38). 원국 쪽은 **천간만**(연·월·시, 일간 제외 — 데굴님 결정). 구응 `rescue_by`(정인)는 원국 천간·지지 본기에서 찾아 `resource_rescue_ratio`(0.8)를 곱한다(제거 아님). 원인 축은 점수에 관여하지 않고 reason `CXL_CAUSE_ENVIRONMENT`/`CXL_CAUSE_SELF` 로만. 근거 코드 `CXL_INFLOW_*`·`CXL_RESCUE_<십성>`·`CXL_UPPER_SUPPORT_<layer>`. 구현 `saju_engines.career_exit_seed`(`load_career_exit_config`·`produce_career_exit_seeds`, 병합은 `merge_role_event_seeds` 공용), `EventEngineV2(enable_career_exit_seed, career_exit_rule_ids)`, 합류 자리는 역할 시드 다음. 플래그 `SAJU_CAREER_EXIT_SEED_ENABLED`(기본 OFF), health `career_exit_seed_enabled`, `casebook_replay --career-exit-seed [--career-exit-only RULE]`, 원장 측정 `scripts/measure_career_exit_seed.py`(off/on/규칙별 연·월 정밀도).
- 문구층(항상 노출) `career_exit_lecture_text.json` 6항목(`CareerExitTextFile`, id 정확 커버리지·단정 어휘·휴직≠퇴사 '복귀' 보존 lint): natal_officer_luck_output(환경형) / natal_output_luck_officer(자기형) / resource_rescue(정인 완화) / peer_neutral_mobility(겁재 천간, 용신·기신 아님) / pianyin_leave(편인 — 쉬어가는 운·휴직) / pianyin_leave_female(여성 분기 — 출산·육아 휴직 형태). `incoming_ten_god_note(natal=…)` 가 단일 기간 근거(`build_luck_grounding`·리포트 운 결)에서만 원국을 받아 붙인다 — 후보별 note 에는 넘기지 않는다(토큰).
- career_fields.json `peer_stem`(3칸): 연·월 천간 겁재 → 이동·겸업 성향 문구 + 정관 유무 분기. `career_field._peer_stem_lines` → `CareerFieldFacts.peer_lines` → 간지론 블록 "- 비겁 천간(이동·겸업 성향)". 서술 전용.
- 검증 픽스처(2026-10-29 탐색): 1978-03-02 남(원국 천간 정관, 정인 없음 — 2026-06 甲午 상관) / 1979-01-02 남(정관 + 정인 — 2026-02 庚寅, 구응 감쇠) / 1978-01-02 남(원국 천간 상관 — 2026-03 辛卯 정관 자기형, 2026-07 乙未 겁재 구신, 2026-04 壬辰 편인 휴직) / 1976-01-03 여·1977-01-13 여(연·월 천간 겁재, 정관 無/有). 두 사전 절 모두 reviewed:false.
- 측정(2026-10-29, 원장 11명·연 72/양성 26·월 27): off·on·규칙별 전부 **동일**(t95 연 정밀도 0.413, top3 월 0.145) — 발동 달(208건)에 브랜처 career_change 기본점 59~61이 이미 있어 시드(50~68)가 최댓값 병합에서 넘지 못함(inert). career_leave 후보 160건은 shadow(원장에 휴직 행 없음). 권고 = 점수층 OFF 유지·문구층 ON 실답 감수. 상세·85사례 재생은 대조 문서 §7.

### interpretations/wealth_lecture_text.json + 횡재 발동 '식상생재(원국 보완)' — 외부 강의 재물 3편 번역층 (2026-10-29 데굴님 결정)

> **1.1.0(2026-12-30):** 23항목. `natal_wealth_unseen`(재성이 겉에 없는 원국 — 조용히 모아 두는 쪽으로 나타나기도 한다, '돈이 없는 사주'로 말하지 말 것) 추가. 대조 문서 `EXTERNAL_TEXT_GAP_SIMPLE_RESOURCE_RELATION_20261230.md` §3. 같은 날 `daily_fortune/daily_phrase_templates.json` dict.v1.29(인성운의 사람 쪽 체감·겹치는 달·부담 쪽 조건 줄 — docs/17 §54), `interpretations/flow_brief_text.json` 1.0.3(편인·사람 칩, 정인 칩의 영역 일·사람·몸).

- 대조 문서 `doc/v2_2/EXTERNAL_TEXT_GAP_WEALTH_VESSEL.md`. 결정: 재성 튼튼 = 재성 세력 강(비중 22%+ 또는 3자리+, 결혼 자원 블록 기준) 그리고 식상 10%+, 신강약 = `wealth_capacity._is_strong`. 시기 재물 유입 = 그 기간 재물 변화·횡재 후보 최고점 ≥70 많음 / <55 적음. 노출 = 채팅 재물 질문 + 리포트 재물 섹션.
- 서술층(항상 노출) `saju_engines.wealth_lecture`: `wealth_vessel_lines`(재물 그릇 4분류 — 원국 분류 해설·판정 아님, 식상·재성 모두 10% 미만이면 인성·관성 경로, 관점 1줄 — 채팅 재물 구조 블록·리포트 `wealth_capacity_block`), `wealth_period_block`(채팅 재물 질문 말미, 간지당 1회 — 식상·재성 보완 2종·그릇×유입 4칸·재성×겁재 경계 3변형 중 하나). 문구 16항목 `WealthLectureTextFile`(id 정확 커버리지·확정 어휘 lint).
- 점수층(실험 OFF): `detect_wealth_activations(natal_complement=True)` → '식상생재(원국 보완)'(원국 식상/재성 10%+ 한쪽 + 운 천간 다른 한쪽, 가중 0.10·기존 식상생재 중복 감쇠 공유). 엔진 `enable_wealth_natal_complement`, 플래그 `SAJU_WEALTH_NATAL_COMPLEMENT_ENABLED`, `casebook_replay --wealth-natal-complement`, `scripts/measure_wealth_complement.py`.
- 측정(2026-10-29): 85사례 전 지표 불변(재물 행 1건 맞는 방향 이동), 원장 13명 — 월 t85 정밀도 0.087→0.071·t95 0.250→0.143(후보 달만 증가), top-k 불변 → 점수층 OFF, 서술층 ON.
- 검증 픽스처: 1973-01-12 남(신왕재왕) · 1972-01-12 남(신약재약) · 1972-07-12 남(신약재왕) · 1973-04-12 남(원국 재성만) · 1973-10-12 남(원국 식상만) · 1975-01-12 남(식상·재성 부재, 인성·관성) · 1970-01-12/1971-01-12 남(경계 문구 관성·신약 변형). 사전 reviewed:false.

### interpretations/scene_bank.json — 말맛 사전 (2026-12-01 생활 장면 어휘 층 3차)

- 근거·결정: doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §12. 엔진 `saju_engines/scene_bank.py`.
- 항목 = `when`(성립 조건) · `topics`(생활 영역 1개 이상 — self·money·work·love·family·rest·fight·study·spend·talk·luck·intimacy) ·
  `kind`(scene 직설 장면 / tease 놀림 / treat 대하는 법 / advice 권하는 행동) · `text` · `daily`(오늘의 운세에도 쓰는 놀림).
- `when` 문법(`scene_bank.WHEN_RE`, 나란히 보기와 공용 — '+' 로 이으면 모두 성립): `stem:`(일간) · `branch:`(일지·월지에 있거나
  원국 지지에 둘 이상) · `ilju:` · `group:<군>:excess|absent` · `god:<십성>` · `daygod:`/`monthgod:`/`hourgod:`(일지·월지 본기·시주의
  십성 또는 군) · `element:<오행>:excess|absent` · `elgroup:<오행>:<군>`(그 군이 선 오행, 군의 가시 글자 1개 이상) · `polarity:` ·
  `side:` · `yinyang:`(드러난 글자의 75% 이상이 한쪽 음양) · `inout:`(일간 음양과 연·월 기둥 음양이 반대) · `clash:`(원국 충 쌍) ·
  `stemclash`(이웃 천간의 충 — 엔진 용신 작동 판정과 같은 표) · `wonjin:`/`gwimun:`(엔진이 그 신살을 판정했고 두 글자가 원국에
  있음) · `punish` · `harmony:full`(삼합 성립) · `want:<왕지>`(삼합의 두 글자만 있고 왕지가 없음) · `hapmany`(성립한 합 3개 이상) ·
  `sinsal:<이름>` · `void:<자리>` · `even`(오행구족이고 많은 오행이 없음) · `pillarflow`. 판정 값은 엔진 결과와 글자의 있고 없음만
  읽는다 — 새 성립 판정을 만들지 않는다.
- 배선: 질문 영역에 맞는 줄만 '곁들임 한마디' 블록으로(채팅 말미·리포트 도메인 섹션). 재물=money·spend, 직업=work·study,
  관계=love·family·fight, 학업=study, 일반=self·talk·rest·family. 건강·이사 질문에는 내지 않는다. 미성년 세션에는 `intimacy` 줄을
  내지 않는다. 한 블록 상한 = 놀림 4 · 그 밖 4 · 나란히 보기 1.
- lint `_lint_scene_bank`: when 문법·신살 이름·60갑자 / 영역 태그 / intimacy 는 love 와 함께 / luck 줄은 '~의 운…'으로 조건을 밝힘 /
  단정 어휘·진단명·낙인·성별 어휘 금지 / 같은 줄 중복 금지 / daily 줄의 화면 문장 규칙(docs/17 §43-2 — '~사람.' 꼴, 2026-12-01 §43-6 개정) / 일간 10·지지 12 의 daily 줄
  2개 이상.
- 플래그 `SAJU_SCENE_BANK_ENABLED`(기본 true). 서술 전용 — 점수·판정·간지·날짜·사건 선별 불관여. 전 항목 초안(reviewed:false).
- **`dailySkip`(1.6.0, 2026-12-14, docs/17 §49):** 선택 필드 — 이 줄을 싣지 않는 일주 카드 목록. `stem:`·`branch:`·`daybranch:`
  한 조건짜리 daily 줄에만 둔다. 오늘의 운세 **일주 카드**에만 작용하고(`scene_bank.daily_lines_for(…, ilju=)`), 일간 탭 한마디와
  채팅·리포트 곁들임에는 쓰지 않는다. lint: 목록의 일주는 그 글자가 든 60갑자 / 중복 금지 / 그 글자의 일주 전부면 오류(daily 를
  뗀다) / 제외 뒤에도 일주 카드마다 일간·일지 daily 줄이 각각 2줄 이상. 1.6.0 = 35줄 57쌍 + `branch:未` 한 줄 daily 해제(daily 300줄).
- **4차 추가(2026-12-01, EXTERNAL_TEXT_GAP_CHOI_LIVE.md §13) — 1.1.0, 827줄.** 영역 `eat`(먹는 버릇 — 화장실·속이 탈 나는 것까지,
  병명·약물은 쓰지 않는다)를 더했다. 일반 질문의 영역 집합에 들고, 음식·끼니를 고르는 질문(`intent.food_question`)이면 `eat`
  줄만 고른다(건강 도메인이면 싣지 않음). 조건 5종: `seat:생지|왕지|고지`(일지의 단계) · `many:생지|왕지|고지`(원국 지지에 같은
  단계 글자 3자 이상) · `season:봄|여름|가을|겨울`(월지) · `lean:편|정`(일간을 뺀 드러난 십성 7개 중 5개 이상, 시주 미상이면 5개
  중 4개 이상이 한 갈래) · `anyclash`(엔진이 판정한 지지충 1개 이상). `seat`·`many` 는 형 판정과 별개로 글자 수만 센다.
  나란히 보기는 반응이 5개를 넘으면 이 명식의 반응을 지키고 5개까지만 싣는다(`MAX_CONTRAST_REACTIONS`).
- **5차 추가(2026-12-01, EXTERNAL_TEXT_GAP_CHOI_LIVE.md §14 — 전화 상담 대조) — 1.2.0, 873줄.** 조건 2종: `group:<군>:single`
  (그 십성군의 드러난 글자가 딱 하나, 시주를 알 때 — "없으면 고민도 없고, 한 글자 있으면 괴롭다") · `luck:<군>`(기준일의
  대운 천간·지지 + 입춘 기준 세운 천간·지지 본기의 십성에 그 군이 있음 — `scene_bank.current_luck_groups`, 호출자가 기준일을
  넘길 때만 성립). 십성군 조건의 '○○의 운이 들어오면' 6줄은 `…+luck:<군>` 조건의 "지금은 … 들어와 있어" 줄로 바꿨다(영역
  `luck` 에 묶이지 않아 시점 없는 질문에도 나간다). 영역 `luck` 줄은 용신운 두 줄(`side:`)만 남는다. lint 추가 — `luck:` 조건
  줄은 '지금·요즘'으로 때를 밝히고 `daily` 로 쓰지 않는다. 새 줄 46(한 글자 6 · 지금 운 4 · 상담에서 나온 줄 36).
- **6차(2026-12-02, §15):** 1.3.0, 943줄. 조건 `punish:자묘`(엔진이 판정한 형의 두 글자가 子·卯) · `stemhap:<두 천간>`(엔진이 판정한 원국 천간합)을 더했다. `yinyang:`·`inout:` 은 기둥의 음양 값(한자)을 한글 조건으로 옮겨 센다 — 종전에는 실제 명식에서 성립하지 않았다.
- **8차(2026-12-03, EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §10·§13 — 영상 101편 대조):** 1.4.0, 1,907줄(+964, 오늘의 운세용
  daily 284줄 — +19). 조건 10종: `daymonth:same|gen|ctrl`(일간과 월지 본기 오행의 관계) · `yeargod:<십성>`(연주 천간) ·
  `ganyeo:<오행>|many`(간여지동 기둥) · `stage:성장기|왕성기|쇠퇴기|재생기`(일간의 일지 12운성 묶음) · `hourband:밤|새벽|낮|저녁`(시지) ·
  `yongkind:억부|조후|통관|종`(엔진 용신 종류) · `onlyhour:<군>`(그 군이 시주에만) · `luckel:<오행>`(기준일 대운·세운 글자의 오행) ·
  `luckrole:용신|희신|기신|구신|한신`(기준일 대운·세운 글자 오행이 엔진 `yongsin_analysis.final` 의 그 역할) · `luckclash`(기준일 대운·
  세운 지지가 일지와 충, `BRANCH_CLASHES`). 지금 운 조건(`luck:`·`luckel:`·`luckrole:`·`luckclash`)은 lint 가 '지금·요즘' 표기와
  daily 금지를 함께 본다(`_NOW_LUCK_HEADS`). 낙인 목록(`_LOVE_TYPE_BANNED`)에서 '외도'·'바람'을 뺐다 — 바람기는 낱말 그대로 '이런
  면이 있으니 이런 때 조심한다' 주의형으로 쓴다(데굴님 결정 4, 결과 확정 어미는 계속 금지). 채팅 곁들임 블록은 바람기를 콕 집어
  물은 질문(`scene_bank.focus_words_for` — '바람기'·'바람 피'·'외도'·'한눈' 등 붙은 말만, '바람이 있다'는 제외)이면 본문에
  '바람기'·'한눈을 팔'이 든 줄을 가장 먼저 고른다. 무작위 명식 400개×기준일 2개에서 조건 358종 중 355종이 한 번 이상 성립 —
  남은 3종은 한 명식에 서로 극하는 두 오행이 함께 많은 조합(`element:火:excess+element:金:excess` 등, 일간을 뺀 7글자 중 6글자가
  필요해 드물다).
- **8차 2회(2026-12-03, 같은 문서 §13-6 — 데굴님 "4번은 그래 만들어"):** 2,060줄(+152). 조건 `bingjon`(병존 — 같은 천간 또는
  같은 지지가 바로 옆 기둥에 붙어 있음, 떨어져 있으면 아님) · `bingjon:<천간|지지>`(그 글자의 병존) · `bingjon:day`(일지가 낀 지지
  병존 — 월지·일지 또는 일지·시지). 만세력 핵심의 인접 쌍 판정 `stem_duplication`·`branch_duplication`(구조 분석 `amplifiers`)을 그대로
  읽는다(같은 글자 수를 세는 `branch:X`·`many:` 와 다르다). 일주 하나로 정해지지 않아 daily 로 쓰지 않는다. 무작위 260명식에서
  `bingjon` 106·`bingjon:day` 35, 22글자 각 2~12회 성립.
- **8차 3회(2026-12-03, 같은 문서 §13-7 — 데굴님 "의외로 흔해. 함부로 판단하지마."):** 2,067줄(+7). 조건 `samjon`(삼존 — 같은 글자가
  세 기둥 이상 연달아 붙음. 같은 글자의 인접 쌍 둘이 가운데 기둥을 함께 쓰면 성립) · `samjon:day`(월지·일지·시지가 같은 글자). 삼존 명식에서는
  `bingjon` 계열도 함께 성립한다. 1940~2025 전 명식(날 × 12시진) 376,944개 가운데 3.18%가 삼존(병존 42.12%). daily 금지. 같은 회차에
  원문 논리 재대조로 병존 6줄·읽히게 고친 줄 8줄을 다시 고쳤다(§13-7 표).
- **8차 검수(2026-12-03, 같은 문서 §13-8 · doc/v2_2/series8_20261203/AUDIT_20261203.md — 데굴님 "그래 모두 진행해"):** 2,065줄(−2).
  강의 머리말이 정한 자리대로 조건을 옮겼다 — 새 조건 `daybranch:<지지>`(일지만)·`monthbranch:<지지>`(월지만). 월지로 보라는 강의 49줄 →
  `monthbranch:`, 일지 강의·띠 강의('일주 동물로 봐도 어느 정도 맞다') 59줄 → `daybranch:`(오늘의 운세 줄 하나 포함 — daily 는 `daybranch:`
  도 쓸 수 있다). 원문 조건이 더 좁은 줄에 새 조건 — `side:verystrong|veryweak`(엔진 강약 단계 태신강·태신약) · `even:perfect`(오행 고름 +
  정 계열 + 천간충·지지충·흉살(괴강·백호·양인·고신·과숙) 없음) · `sinsal:<이름>:many`(그 신살이 두 기둥 이상) · `hwagae:open|sealed`(辰戌丑未
  가 원국에서 삼합 짝을 만났나) · `bothgod:<month|hour>:<군>`(그 기둥 천간·지지 본기가 모두 그 군) · `lucktwin`·`lucktwin:<글자>`·`lucktwin:deep`
  (기준일 대운·세운이 일간·일지와 같은 글자 / 원국 병존 글자를 가져옴 — `lucktwin:<글자>` 면 그 글자의 `bingjon:` 줄을 조건만 바꿔 빌린다).
  `luck:<군>+luckrole:<역할>` 은 한 줄에 함께 있으면 그 군의 오행이 그 역할일 때만 성립한다. 출생시간 미상(용신 미확정)이면 `yongkind:`·
  `luckrole:` 이 서지 않고, 사용자가 확정한 용신이 있으면 `luckrole:` 이 그 역할표를 쓰며 엔진과 다르면 `yongkind:` 가 서지 않는다.
  lint: daily 줄은 `stem:`·`branch:`·`daybranch:`·`ilju:` 한 조건만. 문구는 원문과 원인·조건·대상·평가 방향이 어긋난 줄을 고쳤다(§13-8 표).
- **9차(2026-12-07, 같은 문서 §14 — 己 일간 여섯 일주의 돈 쓰는 습관 한 편):** 1.4.1, 2,093줄(+28). `ilju:己卯·己巳·己酉·己未·己亥·己丑` 26줄과 `stem:己` 2줄, 영역 `spend`·`money`. 오늘의 운세용 놀림 13줄. 새 조건 없음. 순위와, 일주 하나로 재물 결과·능력을 말하는 문장(잘 번다·돈이 모인다·재물운이 좋다)은 싣지 않았다(일주 재물 문장 정책과 같은 기준).
- **10차(2026-12-10, 같은 문서 §15 — 십성 속칭 '○○남·○○녀' 한 편):** 1.5.0, 2,158줄(+65). 조건 2종: `sex:<남|여>`(명식 주인의 성별 — 십성이 가리키는 사람이 성별로 달라지는 줄에만 쓴다. 성별 미상이면 성립하지 않는다. 종전 줄은 성별 조건 없이 그대로) · `hiddenroot`(일지 지장간에 일간과 같은 글자와 일간을 생하는 글자가 함께 있고 일지 오행은 일간과 다름 — 癸丑·辛丑·丁未·丙寅·壬申·戊寅). 십성군 많음·없음의 생활 장면, 정관·편관, 간여지동, 세 일주(癸丑·丁未·辛丑)의 오늘의 운세용 놀림 6줄. `scene_aside_block(focus_when=)` — 질문이 가리킨 조건의 줄을 먼저 고른다(속칭 질문, `saju_engines/ten_god_slang.py`·플래그 `SAJU_TEN_GOD_SLANG_ENABLED`). 관성 없음 줄 1건을 인과로 이어 고쳤다. 본문의 '성별 어휘 금지' 검사는 그대로다.
- **11차(2026-12-22, 같은 문서 §16 — 궁합 체크리스트 한 편):** 1.7.0, 2,162줄(+4). 새 조건은 없다. 본인 명식 줄 — 합이 여럿인 명식(`hapmany`)의 권하는 행동 1(혼자 다 정하려 애쓰지 않고 남이 정하거나 분위기가 기울 때까지 미뤄 두었다 따라가기)·놀림 1·연애 장면 1, 충이 있는 명식(`anyclash`)의 권하는 행동 1(가까운 사람에게 물어 남이 본 나를 모으기). 원진의 직업 줄은 같은 뜻의 줄이 이미 있어 넣지 않았다.

### interpretations/pair_bank.json — 두 사람 사이 한마디 (2026-12-01 생활 장면 어휘 층 4차)

- 근거·결정: doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §13. 엔진 `saju_engines/pair_bank.py`.
- 항목 = `when`(두 명식 사이의 조건, 낱개 하나) · `kind`(scene·tease·treat·advice) · `text`.
- `when` 문법(`pair_bank.PAIR_WHEN_RE`): `stems:XY`(두 일간, 甲→癸 순서) · `polar:양양|음음|음양` · `day:<관계>`(일지끼리) ·
  `year:<관계>`(띠끼리 — 입춘 기준 연지, 나이 차이로 보지 않는다) · `elems:XY`(두 일간의 오행, 木→水 순서) ·
  `mix:<군>:<excess|absent>/<군>:<excess|absent>`(한쪽과 다른 쪽, 순서 무관). 관계 = 육합·삼합·삼합중심·충·원진·귀문 — 엔진 표
  (`constants.SIX_COMBINATIONS`·`THREE_HARMONY`·`BRANCH_CLASHES`, `sinsal_catalog.WONJIN`·`GWIMUN`)를 그대로 읽는다. 삼합중심 =
  삼합이면서 한쪽이 그 삼합의 가운데 글자.
- 배선: 채팅 궁합 블록(`chat_service._compat_prompt_block`)과 리포트 궁합 블록(`_ReportData.compatibility_block`) 끝에 '두 사람
  사이 한마디'로 최대 3줄(`MAX_PAIR_LINES`). 구체적인 조건부터 조건마다 한 줄씩, 날짜 값으로 돈다.
- lint `_lint_pair_bank`: when 문법 / 두 글자 조건의 정렬 표기 / 같은 줄 중복 금지 / 단정 어휘·진단명·낙인·성별 어휘 금지.
- 서술 전용 — 궁합의 보완·마찰 수, 끌림 등급, 신호 목록을 바꾸지 않는다. 플래그는 말맛 사전과 같은
  `SAJU_SCENE_BANK_ENABLED`. 전 항목 초안(reviewed:false).
- **8차(2026-12-03, EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §13):** 1.1.0, 115줄(+68). 조건 `samepillar`(두 사람의 기둥 간지가 하나라도 같음) ·
  `mirror:month|year`(한쪽의 월주·연주가 다른 쪽 일주와 같음) · `fit:채움|맞섬|같은쏠림`(한쪽에 없는 오행이 다른 쪽에 많음 /
  한쪽에 많은 오행을 다른 쪽에 많은 오행이 누름(극) / 두 사람이 같은 오행으로 쏠림) · `lackboth:<오행>`(둘 다 그 오행이 없음). 일간 끌림 쌍 甲辛·丁庚·戊癸를 새로
  넣고 乙庚(주도권 방향)·戊壬(壬 쪽이 戊 쪽을 건드린다)을 원문 방향으로 고쳤다.
- **8차 검수(2026-12-03, §13-8):** 114줄(−1). `polar:음양` '음양이 달라 끌리는 힘이 큰 짝' 줄을 뺐다(원문은 극하는 오행 사이 + 음양 다름, 한쪽이 다가감). `fit:채움`·`elems:火水`(둘 다 비겁 발달일 때의 둘째 문장 삭제)·`day:충`(빈도 '많다'→'있다', 놀림을 충 대목 문장으로) 고침. `samepillar` 는 원문 '다른 위치에서도 상관없어요'대로 연주 포함(같은 해 출생 쌍도 성립).
- **10차(2026-12-10, EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §15):** 1.2.0, 124줄(+10). 조건 `duo:<한쪽 조건>/<다른 쪽 조건>` — 양쪽 모두 말맛 사전의 조건 낱개를 `+` 로 이은 것(`sex:여+group:식상:excess/sex:남+group:인성:excess`). `mix:` 와 달리 성별·낱개 십성까지 걸 수 있고, 두 사람의 순서를 바꿔도 성립한다. 여섯 짝(여성 식상 많음×남성 인성 많음, 남성 관성·비겁 많음×여성 인성 많음, 여성 관성 없음×남성 재성 없음, 편관×재성 많음 두 방향).
- **11차(2026-12-22, EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §16):** 1.3.0, 153줄(+29). 새 조건 여섯 — `daystem:<합|충|극>`(두 일간의 천간합·천간충·오행의 극, 합 > 충 > 극 순서로 하나만) · `daybreak`(일지끼리 파 — 육합 쌍 寅亥·巳申의 파는 겹침이라 제외) · `daypair:XY`(두 일지의 글자, 子→亥 순서 정렬 표기 — 육합 네 쌍 子丑·午未·寅亥·巳申의 쌍별 결) · `trine`(두 사람의 지지를 모으면 삼합 세 글자가 갖춰짐 — 한쪽이 혼자 갖춘 경우 제외) · `samhyeong`(두 사람의 지지를 모으면 삼형 寅巳申·丑戌未가 갖춰짐 — 어느 쪽도 혼자는 못 갖춤) · `sameday`(일주가 같음). 판정은 교차 작용표 엔진(`pair_cross.stem_cross_kind`·`analyze_pair_cross`)의 값을 `pair_bank._cross_facts` 가 읽는다. `day:<관계>` 는 그대로다(파를 관계 목록에 넣지 않고 `daybreak` 로 나눴다). 줄: 일간 합 4 · 충 3 · 극 3 · 삼형 2 · 파 2 · 육합 쌍 4 · `day:육합` 3 · 삼합 3 · `day:원진` 1 · `day:충` 1 · `samepillar` 1 · `sameday` 2. 조건 순서(`_KIND_ORDER`)는 `stems`·`daystem`·`daypair`·`mirror`·`sameday`·`samepillar`·`trine`·`samhyeong`·`day`·`daybreak`·… 순이다. 새 조건 여섯의 줄은 플래그 `SAJU_PAIR_CROSS_ENABLED` 가 꺼지면 빠진다(`pair_bank.CROSS_KINDS`).

### interpretations/pair_cross_text.json — 두 사람 교차 작용표 문구 (2026-12-22 데굴님 승인)

- 대조·측정·결정·불채택 기록: doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §16. 엔진 `saju_engines/pair_cross.py`, 타입 `saju_shared_types/pair_cross.py`.
- 구조 `PairCrossTextFile`(v1.0.0): `items` 23건 정확 커버리지 — `id`·`condition`·`text`·`basis`·`reviewed`.
  - 작용 9(id = `CrossKind` 값): `stem_hap`·`stem_clash`·`stem_ctrl`·`branch_six`·`branch_clash`·`branch_wonjin`·`branch_gwimun`·`branch_punish`·`branch_break`.
  - 극의 방향 2: `ctrl_balance_mutual`(같은 자리 천간극이 양쪽 방향으로 각 1건 이상) · `ctrl_balance_one_sided`(한 방향으로만 2건 이상 — `{taker}`·`{giver}`).
  - 삼합 8: `trine_center_ja`·`trine_center_o`·`trine_center_myo`·`trine_center_yu`(가운데 글자별 결) · `trine_felt_absent`·`trine_felt_holder`(`{who}`) · `trine_one_side_complete`(`{whole}`·`{part}`) · `trine_note`.
  - 삼형 1: `samhyeong`(`{name}`). 천을귀인 교차 1: `noble_cross`(`{owner}`·`{stem}`·`{holder}`·`{where}`). 건수 2: `same_count_none` · `same_count_many`(`{count}`).
- 코드는 엔진 표로 성립을 판정하고 문구를 고르기만 한다. 표: `constants.STEM_COMBINATIONS`·`STEM_CLASHES`·`CONTROLS`·`SIX_COMBINATIONS`·`BRANCH_CLASHES`·`PUNISHMENT_TRIPLES`·`PUNISHMENT_MUTUAL`·`BRANCH_BREAKS`·`THREE_HARMONY`, `sinsal_catalog.CHEONEUL`·`WONJIN`·`GWIMUN`. 육합 쌍에 함께 걸린 형·파는 '겹침'으로만 적는다. 자형·해·방합·반합은 싣지 않는다.
- 블록 `[두 사람 교차 작용표 — 엔진 계산값(서술 전용 · 보완/마찰 수와 끌림 등급의 근거 아님)]`: 읽는 법·자리 범례 → 같은 자리 작용 행(극은 방향까지) → 결 풀이(나타난 작용만) → 극의 방향 → 다른 자리 건수 → 삼합 → 삼형 → 천을귀인 교차(보조) → 같은 자리 작용 건수. 출생시간을 모르는 쪽이 있으면 시주를 빼고 그 사실을 밝힌다.
- 같은 자리 작용 건수 줄은 두 사람 모두 네 기둥이 있을 때, 양 끝에만 싣는다 — 여덟 자리(연·월·일·시 × 천간/지지) 가운데 천간합·천간충·육합·지지충·원진·귀문·형이 걸린 글자 쌍이 0곳이거나 4곳 이상(`pair_cross.SAME_COUNT_MANY`). 극·파·겹침은 세지 않고, 한 글자 쌍의 원진·귀문은 한 곳이다. 가상 명식 4,000쌍에서 0곳 8.2% · 4곳 이상 12.0%.
- `[물은 작용 — 엔진 판정]`(채팅 전용): 질문이 두 사람 사이의 합·충·극·삼합·육합·원진·귀문·형·파·귀인을 물으면 그 작용의 있다·없다와 자리를 작용표에서 뽑아 싣고, 답 첫 문장에서 그 판정부터 말하게 한다. 맞댈 명식이 없는 턴에는 `PAIR_CROSS_ABSENT_DIRECTIVE`(`[두 사람 작용 — 엔진 계산값 없음]`)를 싣는다 — 지시문 두 종은 사전이 아니라 코드 상수다.
- lint `_lint_pair_cross_text`: id 23종 정확 커버리지 / 자리표시자 정확 일치(항목별 허용 집합) / 금지 어휘(반드시·확실히·틀림없이·무조건·100%·절대·천생연분·악연·전생·인연이 있다·인연이 없다·궁합이 좋다·궁합이 나쁘다·헤어진다·이혼한다·팔자).
- 쓰는 곳: 채팅 궁합 블록(`chat_service._compat_prompt_block` — 관계 성향 줄 뒤·두 사람 사이 한마디 앞)과 이름으로 지목한 등록 동반자 쌍의 두 사람 구조 질문, 리포트 궁합 블록(`_ReportData.compatibility_block`). 오늘의 운세에는 자리가 없다.
- 질문 분류: `pair_cross.is_pair_structure_question`·`is_pair_feel_why_question` → `query_parser.is_pair_question` — 두 사람 구조 질문을 COMPARISON·관계 영역으로 보낸다(한 사람의 명식 안·운의 시점 질문은 제외). 상대 명식이 첨부된 턴은 채팅 서비스가 한 번 더 본다(`partner_attached=True`).
- 서술 전용 — 궁합 신호·보완/마찰 수·끌림 등급·사건 점수 불변. 플래그 `SAJU_PAIR_CROSS_ENABLED`(기본 true). 전 항목 초안(reviewed:false, 실답 검수 대상).

### interpretations/ilju.json 1.4.0 — 장면 세 줄·행동 패턴 (2026-12-02)

- 근거·결정: doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §16.
- `scenes`·`dailyScenes` 가 일주마다 세 줄 — ①`속으로는 …`(천간에서 온 뜻) ②`겉으로는 …`·`겉으로도 …`(지지에서 온 드러내는 방식, 속과 겉이 같은 오행이면 '겉으로도') ③`그래서 …`(둘이 맞물린 결과). 같은 뜻·같은 순서이고 표시용 줄은 해요체·80자 이내·명리 용어 없음. 근거 `doc/v2_2/ILJU_TRAIT_SOURCE_ANALYSIS_20261202.md`.
- `patterns`(60일주 필수): `crisis`(급하거나 어수선할 때)·`group`(무리 안에서)·`bond`(가까운 사람에게) — 프롬프트용 평서체. 명식 해석 자료의 일주 블록에 한 줄로 실리고, 성향 질문에서 쉬운 설명의 재료로 쓴다(`saju_engines/ilju_patterns.py`).
- lint `_lint_ilju_patterns`: 패턴 세 칸 필수·평서체 / 장면·패턴·놀림에 특정 작품·세계관 낱말 금지 / 단정·진단명·낙인 어휘 금지.
- **1.6.0(2026-12-14, docs/17 §50) — 위 세 줄 규칙의 개정.** ①`scenes` 둘째 줄 머리는 오행이 아니라 **뜻으로** 고른다: 속과 겉이 실제로 맞서는 14일주만 `겉으로는`, 같은 오행 12일주는 `겉으로도`, 나머지 34일주는 `평소에는`(맞서지 않는 내용을 맞세운 것처럼 읽히던 문제 — 규칙 3 의 역접 연결 기준과 같은 계열). ②`dailyScenes` 는 세 줄이 아니라 **혼자 읽히는 두 문장**이다 — 카드가 한 줄씩 떼어 보여 주므로 앞 문장에 기대는 머리말로 시작하지 않는다. 첫 문장 = 속과 겉을 한 문장에(맞설 때만 "~은데, 겉으로는"), 둘째 문장 = 맞물린 결과('그래서' 없이). lint: `scenes` 머리 세 종 / `dailyScenes` 두 줄·'속으로는'·'겉으로도'·'평소에는'·'그래서'·이음말로 시작 금지·짝 없는 '겉으로는 …' 금지.
- **1.7.0(2026-12-16, docs/17 §51) — 오늘의 운세 카드 고정.** ①`dailyScenes` 는 **세 줄**이고 속/겉 틀을 옮긴 것이 아니라 **그 일주만의 성향 세 문장**이다(첫 문장 = 원문이 그 일주를 직접 말한 판단, 己 일간 다섯은 네 편 종합 판단. 천간 뜻·지지 방식 조합 절은 같은 일간·일지의 다른 일주와 겹쳐 쓰지 않는다). ②`dailyPatterns`(신설, 성향 문장이 있으면 필수): `crisis`·`group`·`bond` 의 해요체 표시용 줄 — `patterns` 와 같은 갈래이되 성향 문장과 같은 말이 되는 칸은 그 일주의 다른 행동으로 적는다. ③`dailyTeases`(신설, 0~3줄): 카드에 싣는 놀림 — 그 일주의 `tease` 나 말맛 사전 `ilju:<그 일주>` daily 줄 가운데 고른 것만(말맛 사전 검사가 대조). ④일주 간 같은 표시용 줄 금지(`_lint_ilju_daily_unique`). `scenes`·`patterns`(채팅·리포트용)는 그대로다.

### 범주 값의 표기 (2026-12-02 점검 — `saju_engines/notation.py`)

| 범주 | 엔진이 내보내는 표기 | 사전·조건에서 쓰는 표기 | 잇는 곳 |
|---|---|---|---|
| 음양 | 한자(陰·陽) | 한글(음·양) | `notation.yinyang_ko` |
| 오행 | 한자(木…水) | 한자, 일부 사전은 영어 키(wood…) | `structural_context._ELEMENT_EN` |
| 십성·12운성·역할 | 한글 | 한글 | — |
| 자리 | 영어(year·month·day·hour) | 영어 | — |
| 신살 이름 | 한글('살' 유무가 섞임) | 통용 이름이 섞여 들어온다 | `notation.canonical_sinsal_name` |

- 사전에 신살 이름을 적을 때는 엔진이 내보내는 이름을 쓴다(통용 이름은 `SINSAL_ALIASES` 가 옮기지만 새로 적는 쪽은 엔진 이름으로).
- 새 조건 종류를 만들면 실제 명식에서 성립하는지 `test_condition_kinds_hold_on_real_charts` 가 확인한다.

### interpretations/marital_counsel_text.json — 부부·이혼 상담 영상 대조층 (2026-12-18 데굴님 승인)

- 대조·결정·불채택 기록: doc/v2_2/EXTERNAL_TEXT_GAP_DIVORCE_COUNSEL.md. 엔진 `saju_engines/marital_counsel.py`.
- 구조 `MaritalCounselTextFile`(v1.2.0): `items` 20건 정확 커버리지 — `id`·`condition`·`text`·`basis`·`reviewed`.
  - 부부 운 결 3: `female_officer_jiecai`(여성·원국 관성 × 대운·세운 겁재) · `palace_clash_apart`(대운·세운 지지가 일지와 충) · `palace_clash_month`(월운 지지가 일지와 충, 앞에서 세 달).
  - 본인 3: `own_daewoon_turn_view`(교운 해가 올해 앞뒤 두 해 안) · `dm_decide_slow`(이혼 질문 × 일간 戊) · `dm_decide_fast`(일간 甲·庚).
  - 만난 해 2: `met_year_clear`·`met_year_blur`(질문에 적힌 만난 해의 세운 천간 엔진 역할이 용신·기신. 한신은 줄 없음).
  - 두 사람 12: `pair_daewoon_both_good`·`pair_daewoon_both_bad`·`pair_daewoon_split`·`pair_daewoon_split_long`·`pair_daewoon_shift`(대운 방향) · `pair_stem_hap`(일간 천간 합) · `pair_feed_gui_jia`·`pair_feed_yi_bing`·`pair_feed_ding_wu`·`pair_feed_ji_geng`·`pair_feed_xin_ren`·`pair_feed_advice`(일간 상생 다섯 쌍과 조언).
- 코드는 조건에 맞는 문구를 고르기만 한다. 대운 방향은 각자의 엔진 대운 역할 코드(`daewoon_turn.GOOD_CODES`·`BAD_CODES`)로만 가르고, 혼합·평운은 '가르지 않음'(읽는 법 문구 없음).
- 일간 상생 다섯 쌍은 기존 궁합 신호 '일간 오행 관계'(2026-11-18)와 같은 생(生) 관계의 물상 설명이다 — 신호 수를 늘리지 않으며 머리말이 "보완 신호가 하나 더 있는 것처럼 세지 말 것"을 싣는다. 일간 상생 줄은 관계 종류와 무관해 비연애 관계(부모·자녀·친구·직장) 궁합 블록에도 싣는다(`pair_stem_feed_lines`, 대운 방향·천간 합 줄은 로맨스 관계만).
- 태어난 계절(가을생 × 봄·여름생, 봄생 × 여름생)은 1.2.0 에서 사전에서 빼고 **궁합 신호**로 올렸다(2026-12-18 데굴님 결정) — `compatibility_engine._element_season_signals` 의 '계절 보완'(조화 방향 본 신호, 누구 쪽에서 본 한 방향 관계인지 표기, 한 쌍에 많아야 1건). 여름생 ↔ 겨울생은 종전 '계절(조후) 보완' 그대로다.
- 외도·이혼 낱말은 돌려 말하지 않고 가능성형으로만 쓴다(2026-12-03 민감 성향 표기 결정). 관성 × 겁재 문구는 "이 글자만으로 외도가 실제로 있었다고 볼 수는 없다"로 맺는다 — 가상 여성 명식 300개에서 2026~2028 세운 가운데 한 해 이상 성립이 41.3%다.
- lint `_lint_marital_counsel_text`: id 20종 정확 커버리지 / 금지 어휘(반드시·확실히·틀림없이·무조건·100%·헤어진다·이혼한다·바람둥이·바람을 피운다·외도한다·끝난다·팔자).
- 쓰는 곳: 채팅 — 부부 맥락 관계 질문의 `[부부 운 결]`·`[본인 대운 전환]`·`[이혼 결정 — 일간의 실행 결]`, 만난 해가 적힌 관계 질문의 `[만난 해의 운]`, 로맨스 궁합 블록의 두 사람 줄·비연애 궁합 블록의 일간 상생 줄. 리포트 — 기혼 프로필의 관계 섹션(`ReportData.lecture_block`)·궁합 블록(`compatibility_block`). 폭력이 언급된 질문에는 부부 운 결을 싣지 않는다.
- 같은 모듈의 답 형태 지시문 7종(이혼 답 2축 계약·배우자 외도 질문·안전 우선·사유와 준비·부부 소통 고민·돈을 따로 관리하는 고민·인연 시기 행동)은 사전이 아니라 코드 상수다(지시문은 LLM 에 주는 규칙이라 문구 사전과 나눈다).
- 서술 전용 — 사건 후보 점수·선별·궁합 신호·끌림 등급·상담 결론 판정 불변(계절 신호는 이 사전이 아니라 궁합 엔진 쪽 변경이다). 플래그 `SAJU_MARITAL_COUNSEL_ENABLED`(기본 true). 전 항목 초안(reviewed:false, 실답 검수 대상).

### interpretations/health_element_signs_text.json — 오행 상태별 몸의 신호 (2026-12-18 데굴님 승인)

- 대조·결정·불채택 기록: doc/v2_2/EXTERNAL_TEXT_GAP_HEALTH_ELEMENT_SIGNS.md. 엔진 `saju_engines/health_element_signs.py`.
- 구조 `HealthElementSignsFile`(v1.0.0): `items` 15건 정확 커버리지 — `id`·`element`(木火土金水)·`kind`(excess·lack·care)·`condition`·`text`·`foods`·`ease`·`basis`·`reviewed`. id 는 `{wood|fire|earth|metal|water}_{excess|lack|care}`.
  - 몸의 신호 10: 오행 5 × 과다·부족 — 그 상태에서 나타나기 쉬운 증상·병명을 가능성형으로 싣는다(불면·부종·비염·알레르기·변비·야간뇨·이명·소화불량 등).
  - 돌봄 5: `foods`(부족 오행에만 싣는 음식)·`text`(습관·옷 색)·`ease`(과다일 때도 쓰는 풀어 주는 습관 — 강의가 '조화·균형'으로 말한 木·火·土만, 金·水는 null).
- 판정은 엔진 값이다: 과다 = `five_elements.excessive_elements`(세력 35% 초과), 부족 = `deficient_elements`(9% 미만). 코드는 문구를 고르기만 한다.
- 블록 `[오행 상태와 몸의 신호]`는 세 가지를 나눠 싣는다(데굴님 해석 기준): ① 오행별 장부 대응(`health_element_organs.json` items) ② 오행 상태(과다·부족 문구) ③ 운에서의 자극 — 지금 대운과 올해부터 세 해 세운의 오행(천간 + 지지 본기)이 과다 오행과 같거나 부족 오행을 극하는 해. 해당 해가 없으면 없다고 적는다. 둘 이상이면 '거듭 드는 구간'이라고 밝힌다.
- 머리말이 싣는 규칙: 오행이 많거나 적다는 것만으로 그 장부가 나쁘다고 판정하지 말 것 / 같은 구조여도 누구에게나 드러나지는 않는다(자극이 거듭되거나 치우친 식습관이 겹칠 때) / 병명 정책 한 줄(`DISEASE_NAME_POLICY`).
- 돌봄 음식은 부족 오행에만 싣고 그 오행의 용희기구한 역할을 함께 적는다. 음식 기준은 용신(`yongsin_food`)이므로 부족 오행이 기신·구신이면 '운 보완의 대상은 아니므로 몸 관리 참고로만'을 붙인다.
- **병명 정책(2026-12-18 데굴님 결정)**: 증상·병명은 가능성형으로 말할 수 있고 확정 어미만 금지한다. 수명·생사 어휘 금지(CLAUDE.md 원칙 3 예외)는 그대로다. [원국 건강 취약 구조] 머리말·강한 주의 시기 줄·코드 근거 지시문의 '질병명 금지' 문구를 이 정책으로 바꿨다. 사용자 건강 사실 저장 금지(위험 엔진 HLT)·말맛 사전의 병명·약물 미사용·구조 패턴 사전 lint 는 별개 결정이라 그대로다.
- lint `_lint_health_element_signs`: 오행 × 종류 15칸 정확 커버리지 / id 규칙 / 금지 어휘(반드시·확실히·틀림없이·무조건·100%·걸린다·생긴다·앓는다·나빠진다·사망·죽음·죽을·죽는·수명·단명·요절·불치·생명) / 과다·부족 문구에 가능성 어미('수 있'·'쉽') 필수 / 음식·습관은 돌봄 항목에만.
- 쓰는 곳: 채팅 — 건강 영역 질문(총운에는 싣지 않는다), '검진은 이상 없는데 아파요' 꼴이면 답 형태 지시문 `HEALTH_UNEXPLAINED_DIRECTIVE`(코드 상수)를 함께. 리포트 — 건강 블록(`ReportData.health_vulnerability_block`) 뒤.
- 파서: 몸의 증상 문형(`health_symptom_position` — '잠을 못 자요'·'허리가 자꾸 아파요'·'검진은 이상 없다는데'·비염·불면 등)은 **다른 영역 낱말이 하나도 없을 때만** 건강 영역으로 잡는다('피곤한데 이직해도 될까요'는 직업 영역 그대로). '머리가 아프다'·'배가 아프다'·'마음이 아프다'는 비유로 흔해 넣지 않았다.
- 서술 전용 — 사건 후보 점수·선별·건강 위험 창(관리 권장 시기·강한 주의 시기) 불변. 플래그 `SAJU_HEALTH_ELEMENT_SIGNS_ENABLED`(기본 true) — 끄면 블록과 지시문만 빠진다. 전 항목 초안(reviewed:false, 실답 검수 대상).
- 함께 바뀐 사전: `health_element_organs.json` 1.1.0 — `items` 를 데굴님 제공 대응표로 교체(`organs` = 장부 2개, `body` = 세부 신체 대응 신설. 木의 '신경'·火의 '눈'·水의 '내분비' 제거, 木에 눈·힘줄·손발톱, 火에 혀·얼굴·정신 활동, 土에 입·입술·살, 金에 코·모발·배변, 水에 귀·뼈·골수·치아). `stems`·`branches`·`clash_pairs` 는 그대로. `calendar/food_rules.json` 1.0.1 — 도라지(길경)를 火 → 金(귀경 폐경·선폐·거담 기준).

### interpretations/stage_motion_text.json — 대운 활동 방향 (2026-12-17 데굴님 결정)

- 근거·측정·결정: doc/v2_2/TWELVE_STAGE_MOTION.md. 엔진 `saju_engines/stage_motion.py`.
- 구조 `StageMotionTextFile`: `stages`(12운성 12개 — `stage`·`height`(−1~+1)·`side`(out/in)) · `sides`(out·in 각 `label`·`text`) · `quadrants`(out_good·out_hard·in_good·in_hard — 쪽 × 흐름. 흐름 = 용신 운 점수와 12운성 높이의 평균의 부호, v1.1.0) · `shifts`(up·down·flat — 직전 대운 대비 높이 변화) · `blockHeader`(서술 블록 머리말) · `graphHeader`(인생 그래프 해설 블록 머리말).
- 높이는 데굴님 제공 첫 그림(장생·사가 0, 제왕 꼭대기, 절 바닥)에서 읽은 값. 높이 0인 두 단계는 뜻으로 가른다(장생 out, 사 in). 12운성 이름은 엔진 값(양간 순행·음간 역행)을 그대로 쓴다.
- 쪽 라벨·네 칸 문구에는 '벌이다·뻗다'처럼 넓혀 간다는 낱말을 쓰지 않는다 — 쇠·병은 밖이지만 기존 12운성 문장은 '확장보다 정리·관리'다. 쪽은 일이 이루어지는 자리만 말하고 방식은 `twelve_stages_text.json` 의 운 유입 문장이 맡는다.
- 내려가는 쪽을 '소극적'으로 쓰지 않는다(활동이 줄어드는 것이 아니라 방식이 바뀌는 것) — 양쪽 모두 '늘어난다'.
- lint `_lint_stage_motion_text`: 12운성 정확 커버리지 / 절→제왕 단계마다 오름·제왕→절 단계마다 내림 / `sides`·`quadrants`·`shifts` 키 집합 / 문구에 단정 어휘·'소극'·'움츠러'·자리표시 금지(머리말은 금지 예시를 들므로 제외).
- 쓰는 곳: 인생 그래프의 굵은 선·대운 칸 배경색(`life_graph._attach_trend` — 운 점수와 높이의 평균)·`[운 흐름과 활동 방향]` 블록, `[대운 활동 방향]` 블록(채팅 시점 질문·대운 질문·십 년 흐름·평생 창, 총운 대운별 페이지, 테마·한해 기간 섹션).
- 머리말은 본문에서 '띠'라는 낱말을 쓰지 말라고 지시한다(대운 칸 배경색을 가리키는 말로 쓰면 태어난 해의 띠로 읽힌다).
- 서술·그래프 전용 — 운 점수(`luck_score`)·사건 점수(`twelve_stage_modifier`)·후보 선별·용신 판정 불변. 블록 플래그 `SAJU_STAGE_MOTION_ENABLED`(기본 true). 전 항목 초안(reviewed:false).

### interpretations/luck_phase_text.json — 운의 단계 문구 (2026-12-02 라이브·전화 상담 대조)

- 근거·결정: doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §15. 엔진 `saju_engines/luck_phase.py`.
- 구조 `LuckPhaseTextFile`: `daewoonLifeStage`(`header`·`minOverlapYears`·`items` 3종 — study·job·child, 각 `group`(인성·관성·식상)·`ageFrom`(없으면 첫 대운 시작 나이)·`ageTo`·`label`·`text`·`textAbsent`(그 군이 표면에 없는 명식에 덧붙이는 문장)·`basis`) / `yearStemShift`(`enter`·`ahead` 틀 + `pairs` — `from`·`to`·`enter`·`ahead`·`basis`).
- 나이 구간은 데굴님 지정(공부 = 첫 대운 시작 나이~30세, 일자리 = 20~65세, 아이 기르기 = 20세~). 아이 기르기의 끝 55세와 겹침 하한 5년은 구현 값이다.
- lint `_lint_luck_phase_text`: 항목 3종 정확 커버리지·`group` 정합·나이 구간이 뒤집히지 않음 / 쌍이 세운 천간이 넘어가는 순서(비겁→식상→재성→관성→인성)의 이웃 / 틀의 자리표시자 / 단정 어휘 금지 / 쌍 문장은 해요체.
- `daewoon_life_stage_lines(result, 시작 연, 끝 연)` — 대운 받을 준비 줄과 같은 자리(채팅 여러 해 흐름·대운 단위 질문·전 생애 스캔, 리포트 십년 페이지). `year_stem_shift_line(일간, 연도)` — 단식 참고 문단의 연 지평과 테마 리포트 종합 섹션의 여러 해 흐름 문장 뒤. 문장이 없는 쌍·맞물리지 않는 대운에는 아무것도 내지 않는다.
- 서술 전용 — 점수·판정·사건 선별 불변. 플래그 `SAJU_LUCK_PHASE_ENABLED`(기본 true). 전 항목 초안(reviewed:false).

### interpretations/wealth_growth_text.json — 재물을 키우는 행동 층 (2026-12-01 데굴님 제공 규칙)

- 규격 `doc/v2_2/EXPERT_RULES_20261201.md`. 정재 천간의 장생지(양순음역, `JANGSAENG_BRANCH`)가 일간에게 갖는 십성으로 재물을 키우는 행동을 고른다 — 어느 일간이 어느 십성인지는 엔진이 계산하고 사전에는 표가 없다.
- 구조 `WealthGrowthTextFile`: `principle` / `gods`(정관·정인·겁재·상관 — `group`·`short`·`action`·`guard`·`daily`) / `natal`(day·other·absent) / `arrival`(daewoon·year·month·day·burden). `daily` 는 오늘의 운세 화면 문장(해요체, docs/17 §42).
- lint `_lint_wealth_growth_text`: 십성 커버리지가 엔진 계산과 일치 / `group` 이 그 십성의 군 / 단정·수익 확정 어휘 금지 / `daily` 해요체·명리 용어 없음·80자 이내.
- `saju_engines.wealth_growth`: `wealth_growth`(계산) · `wealth_growth_lines`(원국 두 줄 — `wealth_vessel_lines` 가 관점 줄 앞에 실음) · `arrival_text`·`wealth_growth_period_lines`(대운→세운→월운→일운 기간 블록) · `wealth_growth_daewoon_lines` · `daily_wealth_tip`. 플래그 `SAJU_WEALTH_GROWTH_ENABLED`(기본 ON, 서술 전용).
- 검증 픽스처(2026-12-01 탐색, 10시·서울·남): 1980-01-01(癸·寅 상관·자리 없음) · 1980-01-03(乙·寅 겁재·구신) · 1980-01-04(丙·子 정관·월지·일지·관성 50%) · 1980-02-06(己·申 상관·연지) · 1980-02-10(癸·寅·월지) · 1980-02-14(丁巳 일주) · 1977-03-06(壬·酉 정인·丁酉 대운 2027–2037).

### interpretations/wealth_storage_text.json — 재물 창고 층 (2026-12-10 외부 강의 대조)

- 규격 `doc/v2_2/EXTERNAL_TEXT_GAP_WEALTH_STORAGE_YEAR.md` §7. 재성의 고(삼합의 끝 글자)와 여기에 재성을 품은 土 글자를 함께 '창고'라 부른다. 원국 갖춤 → 그 해의 작용 → 재성 기운이 드는 세운의 이어짐 → 치르는 것·쓰는 법. 서술 전용(점수·택일·후보 선별 불변), 플래그 `SAJU_WEALTH_STORAGE_ENABLED`(기본 ON).
- 구조 `WealthStorageTextFile`: `items` 35건(`id`·`condition`·`text`·`basis`·`reviewed` — 창고 사전과 같은 항목 형식). id = `header`·`rule` / `grade_*` 6(재성 土 2 포함) · `role_*` 2(재성의 역할에 따른 득실) / `act_*` 9 / `cost_*` 6 / `span_*` 2 / `caution_wealth_feeds_killing` / `shift_resource` / `daily_*` 6(오늘의 운세 올해 패널 조건 줄 — 해요체, 자리표 `{this}`·`{stems}`·`{branch}`).
- lint `_lint_wealth_storage_text`: id 정확 커버리지 / 단정·수익 확정 어휘 금지(`rule` 제외) / `daily_*` 는 해요체로 끝나고 자리표를 모두 가짐.
- `saju_engines.wealth_storage`: `wealth_storage_natal`(갖춤 판정) · `wealth_storage_natal_lines`(원국 한 줄 — `wealth_vessel_lines` 가 실음) · `wealth_storage_actions`(운 기둥 하나의 작용) · `wealth_flow_span`(기간) · `wealth_storage_block`(채팅 말미·리포트 재물 섹션) · `wealth_storage_daewoon_lines`(총운 대운별 페이지) · `wealth_storage_condition_lines`(오늘의 운세).
- 검증 픽스처(2026-12-10 탐색, 서울·남, 시각은 시진 중간): 1965-03-18 09시(辛·木 full) · 1966-03-25 21시(癸·火 full·재생살) · 1965-01-14 01시(戊·水 full) · 1965-09-20 21시(丁·金 full) · 1965-02-19 21시(甲·土 full) · 1965-02-04 17시(己 base) · 1966-05-12 01시(辛 store_only) · 1965-01-09 01시(癸 stem_only) · 1965-02-13 05시(戊 판정 없음).

### interpretations/windfall_condition_text.json — 횡재 조건 대조 층 (2026-12-20 외부 강의 대조)

- 규격 `doc/v2_2/EXTERNAL_TEXT_GAP_LOTTO_LECTURE.md` §5. 통설이 드는 횡재 조건(일간의 감당 · 원국 편재 · 원국 편인 · 운의 편재/식신 · 재성의 합과 충·형)을 이 명식이 갖췄는지와 그 조건이 서는 대운·세운을 적는다. 서술 전용(점수·택일·후보 선별 불변), 플래그 `SAJU_WINDFALL_CONDITION_ENABLED`(기본 ON).
- 구조 `WindfallConditionTextFile`: `items` 35건(1.1.0 — `id`·`condition`·`text`·`basis`·`reviewed`, 창고 사전과 같은 항목 형식). id = `header`·`rule` / `body_*` 3(일간의 감당) / `pj_*` 4(편재 — 드러남·지장간·정재만·재성 없음) · `role_*` 2(재성의 역할) / `pi_*` 4(편인 — 드러남·지장간·정인만·없음) / `natal_clash` / `dw_*` 5(대운의 받침 4 + 다음 대운 알림) / `inflow_*` 2 / `trigger_*` 2 / `caution`·`caution_earth` / **`month_*` 8**(1.1.0, 달별 대조 — `month_header`·`month_support_both|stem|branch`·`month_inflow_bad`·`month_stem_bad`·`month_pick_none`·`month_rule`. 규격 `doc/v2_2/WINDFALL_SIGNAL_REVIEW.md` §10-4).
- **1.2.0(2026-12-24, 데굴님 제공 풀이)**: `items` 43건 — **`sinsal_*` 8**(12신살 관점의 로또 풀이: `sinsal_header`·`sinsal_rule`·`sinsal_in`·`sinsal_ahead`·`sinsal_direction`·`sinsal_month`·`sinsal_month_outside` + 오늘의 운세 이번 달 패널 조건 줄 `sinsal_daily_month`(자리표 `{iljus}`·`{daewoon}`·`{direction}`)). 일지 기준 천살 대운·반안살 방향·망신 달. 엔진 `saju_engines.windfall_sinsal`(`windfall_sinsal_view` → `WindfallSinsalView` · `windfall_sinsal_lines` · `daily_month_condition_lines`), 플래그 `SAJU_WINDFALL_SINSAL_ENABLED`. lint 추가: `sinsal_*` 는 '당첨'을 '당첨 가능성' 꼴로만 쓰고(다른 금지 어휘는 그대로), `sinsal_rule` 은 지시문이라 금지 어휘 검사 제외, `sinsal_daily_month` 는 자리표 셋·해요체. 규격 `doc/v2_2/WINDFALL_SIGNAL_REVIEW.md` §12.
- **1.3.0(2026-12-31, 세운 받침 보수)**: `items` 44건 — **`yr_support_both` 1**(신약 쪽 명식에서 세운 천간·지지 본기가 모두 인성·비겁이고 그 해에 재성의 충·형이 없을 때 세운 줄 앞에 붙는 `받침: …` 조각). `header` ①을 "인성·비겁이 드는 대운과 해"로, `rule` 에 "받침만 적힌 해를 '횡재가 드는 해'로 쓰지 말 것"을 더했다. 규격 `doc/v2_2/WINDFALL_SIGNAL_REVIEW.md` §13.
- lint `_lint_windfall_condition_text`: id 정확 커버리지 / 단정·수익 확정 어휘 금지 + **부재 선언 금지**('횡재운이 없'·'횡재수가 없'·'논하기 어렵'·'안 된다'·'안 됩니다'·'기회가 없' — `rule`·`month_rule` 제외. 두 줄은 그 말을 쓰지 말라고 적는 줄이라 낱말이 들어간다).
- `saju_engines.windfall_condition`: `windfall_condition_natal`(원국 판정 → `WindfallConditionNatal`) · `windfall_condition_natal_line`(원국 조건 한 줄) · `windfall_condition_block`(머리말 + 원국 조건 줄 + 대운·세운 줄 + 달별 대조 줄 + 규칙 줄 — 채팅 말미·리포트 재물 섹션, `period=False` 면 원국 줄만, `months`(월운 라벨 → 간지)를 주면 달별 대조를 싣는다) · `windfall_condition_months`(달 등급 → `WindfallMonthLine`) · `windfall_month_lines`(달 줄 + '달 고르기(엔진 확정)' 줄 + 지시 줄). 해 상한 `MAX_YEARS` 6 · 달 상한 `MAX_MONTHS` 13. 시주 미상이면 판정하지 않는다.
- 검증 픽스처(2026-12-20 탐색, 서울·남, 따로 적지 않으면): 1980-01-03 10:00(신강·편재 연간·연지·편인 월지 — 셋 다 갖춤) · 1984-10-31 20:00(신강·편재 투출·편인 없음·정인 지장간) · 1965-02-19 21:00(甲·재성 土·원국 辰戌 충) · 1990-07-15 06:30 여(재성국 삼합 완성 해) · 1977-03-06 10:00(신약 — 받침 대운) · 1988-11-22 14:00 여(신약 — 천간·지지 모두 받침) · 1970-04-02 17:30(정재만) · 1970-01-01 00:30(재성 글자 없음) · 1970-02-26 16:30(중화) · 1970-02-12 06:30(신약 밴드 + 강신 게이트 통과 — 교정 대상) · 1970-07-02 10:30(일간이 재성 천간을 극 — 충으로 세지 않음) · 1980-11-22 09:40(신약·재성이 구신 — 달 등급에 추천 없음, 받침 달이 무난).

### interpretations/hidden_latent_text.json — 지장간 잠복 십성의 기간별 발현 판정 서술층 (2026-11-10 데굴님 결정)

- 대조 문서 `doc/v2_2/EXTERNAL_TEXT_GAP_JIJANGGAN_LECTURE.md`. 결정: 다섯 십성군 모두 / 투출 = 대운·세운·월운 천간 같은 글자 / 자극 = 대운·세운 지지의 충·육합·삼합(월운 제외) / 서술 전용(점수·판정 불변).
- `saju_engines.hidden_latent_activation`: `natal_hidden_latents`(천간(일간 제외)·본기에 없고 중기·여기에만 있는 십성군의 글자, 시주 미상은 빈 목록) · `luck_units`(후보 기간 → 대운·세운·월운 기둥, 월 라벨 01은 전년도 세운) · `judge`(뚜렷/성립/약함/None) · `domain_groups`(도메인→싣는 십성군) · `hidden_latent_block`(채팅 말미 + 리포트 `lecture_block` 공용, 어느 글자도 안 걸리면 빈 목록).
- 문구 10항목 `HiddenLatentTextFile`(id 정확 커버리지: `group_wealth·resource·officer·output·peer·partner` 6 + `grade_clear·emerge·stir` 3 + `caution`). lint: 단정·횡재 확정 어휘(반드시·무조건·당첨·대박 …) 금지. 전부 reviewed:false.
- 원국 요약 잠재 신호 줄 꼬리 `NATAL_LATENT_PERIOD_RULE`(`context_reducer`): 발현 기간은 엔진 블록에 적힌 것만.
- 기저율(20만 명식 모의 계산, 세운 연간): 투출 12.4% · 자극 43.8% · 둘 다 5.8% — 자극 단독은 '약함(참고)'.
- 실사례 측정(2026-11-10, `scripts/measure_hidden_latent_activation.py`): 원장 표본 84행·대상 5명(직업·학업뿐, 재물·관계 0) — 세운 투출은 독립 표본 1해, 자극은 lift 1.5 안팎이 한두 대상에 몰림. 사례집 표본 2~5건. **표본 부족으로 점수 반영 보류**(대조 문서 §3-1).
- 검증 픽스처: 1975-01-21 09:30 남(丑 중기 辛 편재·癸 편관 잠복) · 1980-11-22 09:08 남(재성 본기 — 재물 블록 없음). 테스트 `test_hidden_latent_activation_20261110`.

### interpretations/axis_arrival_lens.json — 축 글자 도래 층(주제별 중심 십성군 × 운 도래) (2026-11-20 데굴님 결정)

- 대조 문서 `doc/v2_2/EXTERNAL_TEXT_GAP_POSITION_SEAL_VIDEO.md`. 결정: "제안대로 진행해. 그리고 비슷한 형태의 풀이로 다른 intent에 대한 풀이를 고도화할 수 있는지를 검토해서 추가 진행해줘." 서술 전용(점수·판정 불변).
- 렌즈 5종 `AxisArrivalLensFile`(키 정확 커버리지): `position_seal`(시험·자격·취업·승진·공모 — 관성·인성) · `business`(창업·사업 — 재성·식상) · `wealth`(재물 — 재성의 천간/지지 양상만) · `children_female`·`children_male`(출산·자녀 — 여성 식상·남성 관성, 같은 날 데굴님 "출산은 가능성 여부를 궁금해하는 부분이라 민감영역은 아니야").
- 렌즈 필드: `axes`(축 십성군 1~2, 첫 군이 '줄이 움직임'의 기준) · `chainPatterns`(원국에 이어지는 구조로 보는 구조 패턴 id) · `bridgeExcess`/`bridgeGroup`(많은 군 + 들어오는 군 = 다리) · `nextArrival`(다음에 드는 해 줄 여부) · `items`.
- 문구 id: `absent_arrive.<군>` · `bridge` · `decade.<군>` · `chain_move` · `chain_long` · `aspect.<군>.<stem|branch>` · `care.<군>` · `turn_care`. 렌즈에 없는 id 의 뜻 줄은 나오지 않는다(재물 렌즈는 `aspect` 2문장뿐).
- `saju_engines.axis_arrival_lens`: `lens_for`(사건 키 → 도메인 순, 심사형 선발은 자리·자격) · `is_judged_selection`(공모·지원사업·선정만, 추첨·배정형 제외) · `axis_arrivals` · `daewoon_turn_near`(교운 가중 앞뒤 1년) · `next_arrival_years`(뒤 12년 안 군마다 2해) · `axis_arrival_block`(채팅 말미 + 리포트 `lecture_block`·학업 기간 섹션 공용). 판정은 `luck_structure_tags.natal_structure_profile`·구조 패턴·`hidden_latent_activation.luck_units` 를 그대로 읽는다.
- lint: 렌즈 키·문구 id 형식·축 군 정합, `bridge` 문구와 설정 정합, `chainPatterns` 가 구조 패턴 사전에 실재, 당락·단정·부재 선언 어휘(반드시·무조건·합격한다·붙는다·당락·기회가 없 …)와 임신·출산 확정 어휘·난임·불임 금지. 전부 reviewed:false.
- 함께 바뀐 사전: `interpretations/exam_stage_traits.json` 1.1.0 — 인성 다자 항목 추가(2 → 3항목, `ExamStageTraitsFile` 정확 커버리지 3) · `event_engine/exam_outcome_patterns.json` — `target_events` 에 `promotion` 추가(데굴님 결정, 승진 후보에도 합격 기류 표지·결과 유불리 가산, 점수·순위 불변).
- 2026-12-01(EXTERNAL_TEXT_GAP_CHOI_LIVE.md §14): `interpretations/exam_stage_traits.json` 1.2.0 — 3 → 5항목(`ExamStageTraitsFile` 정확 커버리지 5). 식상 다자를 식신이 상관보다 많을 때(`output_many_steady`)와 그 밖(`output_many`, 종전 문구)으로 가르고 재성이 표면에 없는 명식(시주를 알 때) `wealth_absent` 추가. · `direction_suggestions.json` `RESOURCE_EXCESS.reality_note` 끝에 한 문장 추가(많은 글자는 가장 잘 쓰는 도구 — 끝과 산출물이 있는 형태로), `compiled/direction_suggestions_v1.0.0.json` 재생성.
- 검증 픽스처: 1980-11-22 09:40 남(관성 드러난 글자 없음) · 1969-12-13 02:30 남(관인상생 원국·庚 대운) · 1993-08-01 14:30 여(癸亥 대운) · 1981-02-12 06:30 남(관성·인성 모두 없음). 테스트 `test_axis_arrival_lens_20261120`.

### interpretations/exam_form_lens.json — 합격 형태 층(세운 글자와 결이 맞는 전형) (2026-12-05 데굴님 결정)

- 대조 문서 `doc/v2_2/EXTERNAL_TEXT_GAP_EXAM_YEAR_LECTURE.md`. 결정: "모두 제안대로 진행할께". 서술 전용(점수·합격 기류 표지·판정 불변).
- 5항목 `ExamFormLensFile`(id 정확 커버리지·순서 포함 — `dictionaries.EXAM_FORM_LENS_IDS`): `officer_seal_jeong`(세운 한 기둥에 정관+정인 — 조직·공공 기관·자격증·학위) · `officer_seal_pyeon`(편관+편인 — 특수 직렬) · `output_wealth`(상관+정재 또는 식신+편재 — 필기보다 작품 심사) · `stage_gwandae`(세운 지지가 일간의 관대 — 면접) · `noble_cheoneul`(세운 지지가 일간의 천을귀인 — 사람이 정하는 전형).
- 항목 필드: `id` · `condition` · `text` · `basis` · `reviewed`. 조건은 강의가 직접 말한 조합만이다 — 식신+정재(강의가 합격 쪽으로 따로 꼽음)·상관+편재·제왕지는 싣지 않는다.
- `saju_engines.exam_form_lens`: `judge_year`(세운 한 기둥의 십성·12운성·천을귀인 → 성립한 id) · `exam_form_years`(기간 → 세운 해, 달 라벨은 그 해 세운으로) · `exam_form_block`(채팅 말미 + 리포트 직업 `lecture_block` 의 취업 후보 기간·학업 기간 섹션 공용). 세운 해가 6개를 넘거나 성립한 형태가 없으면 블록 없음. 플래그 `SAJU_EXAM_FORM_LENS_ENABLED`(기본 true).
- lint: 5 id 정확 커버리지(순서 포함), 당락·단정·부재 선언 어휘 금지(`_AXIS_LENS_BANNED` 공용). 전부 reviewed:false.
- 함께 바뀐 사전: `event_engine/exam_outcome_patterns.json` — 식신+편재 합격 쌍(`EXAM_PASS_식신생재_편`) 삭제(불합격 패턴으로 옮기지 않음) · 편관+편인 쌍(`EXAM_PASS_살인상생_편`) 0.15 → 0.25. 결과 유불리·'합격 기류 있음' 표지에만 닿고 사건 점수·순위는 불변.
- 검증 픽스처: 1980-11-22 09:40 남(己 일간 — 2027 관대지) · 1993-08-01 14:30 여(甲 일간 — 상관+정재·천을귀인) · 1981-02-12 06:30 남(辛 일간 — 편관+편인) · 1969-12-13 02:30 남(壬 일간 — 형태 없음). 테스트 `test_exam_year_lecture_20261205`.
- 2026-12-19(EXTERNAL_TEXT_GAP_EXAM_LUCK_VIDEO.md): 1.1.0 — 5 → 6항목. `natal_insashin`(일지가 寅·巳·申이고 세운 지지가 寅·巳·申 — 국가고시처럼 문턱이 높은 시험) 추가. `judge_year(..., day_branch=)` 가 일지를 받을 때만 본다.
- 2026-12-19 후속(데굴님 "3번의 유리 12운성은 검토후 채택하는게 맞을 것 같네"): 1.2.0 — 6 → 7항목. `stage_strong`(세운 지지가 일간의 건록·제왕·장생이고 세운 천간·지지 본기에 상관·편재·비견이 없음) 추가. 검토 결과(연 단위 확정 22·미발생 51: 관대·건록·제왕·장생 32% vs 31%로 가르는 힘 없음, 건록지는 열 일간 중 여덟에서 지지 본기 비견 — 불리 십성과 겹침)에 따라 표지·점수에는 쓰지 않고 서술 줄로만 싣는다. 항목 순서: `officer_seal_jeong` · `officer_seal_pyeon` · `output_wealth` · `stage_gwandae` · `stage_strong` · `noble_cheoneul` · `natal_insashin`.
- 2026-12-19 두 번째 합격운 강의 대조(`EXTERNAL_TEXT_GAP_EXAM_GEOK_LECTURE.md`, 데굴님 "그래 진행해"): 1.3.0 — 7 → 10항목. `natal_seal_hurt`(원국에 정인·정관이 모두 드러남 × 세운 상관) · `natal_killseal_food`(원국에 편인·편관이 모두 드러남 × 세운 식신) · `root_weak`(편관 계열 줄 `officer_seal_pyeon`·`natal_killseal_food` 가 선 해 + 일간의 뿌리 없음 — 붙은 뒤의 부담). `judge_year(..., natal_gods=, rooted=)` · `natal_visible_gods`(천간 + 지지 본기, 일간 제외) · `day_master_rooted`(기존 통근 판정 — 원국 지지 본기·중기에 일간과 같은 오행). 발화율: 5.1% · 4.5% · 1.7%(뿌리 없는 명식 17.0%). 격별 상신 운·원국 글자 + 운 글자 짝은 측정에서 가르는 힘이 없어 표지·점수 미반영.

### interpretations/real_estate_deal_lens.json — 부동산 매매 결 층 (2026-12-19 데굴님 결정)

- 대조 문서 `doc/v2_2/EXTERNAL_TEXT_GAP_REAL_ESTATE_DEAL_VIDEO.md`. 결정: "그래 제안대로 진행할께". 서술 전용(점수·순위·시기·사건 후보 선별 불변).
- `RealEstateDealLensFile`: `ownerNote`(명의자 기준 안내) · `readingNote`(운은 끌림이지 결과가 정해진 때가 아님) · `mixedNote`(천간·지지가 다르면 지지에 비중) + 20항목(id 정확 커버리지·순서 포함 — `dictionaries.REAL_ESTATE_DEAL_LENS_IDS`): 바탕 `base_daewoon_seal` · `base_sewoon_seal` / 그 안에 드는 운 `unit_seal` · `unit_wealth` · `unit_food` · `unit_hurt` · `unit_officer` · `unit_peer_ok` · `unit_peer_hold` / 원국 쪽 `peer_excess` · `seal_excess` · `seal_role_good` · `seal_role_bad` / 원국 자리와의 만남 `palace_month` · `palace_day` · `palace_year` · `palace_hour` · `palace_hyeong` / 충 `wealth_clash` · `seal_clash`.
- 항목 필드: `id` · `condition` · `text` · `basis` · `reviewed`.
- `saju_engines.real_estate_deal_lens`: `deal_years`(해마다 바탕·세운 결·원국 자리와의 만남·월운) · `real_estate_deal_block`(채팅 말미) · `real_estate_deal_directive`(거래 방향·명의자 안내·읽는 법 — `owner_mention` 이 '○○ 명의'를 읽음) · `branch_meet_kind`(충 → 형 → 육합). 바탕(인성 대운·인성 세운)이 없는 해는 싣지 않고, 세운 해가 10개를 넘거나 바탕 있는 해가 없으면 블록 없음. 월운 줄은 질문이 한두 해일 때만(달·날을 짚었으면 그 달만). 형 주의 줄은 월지·일지에서만. 플래그 `SAJU_REAL_ESTATE_DEAL_LENS_ENABLED`(기본 true).
- 입력 칸: `IntentJson.real_estate_deal`('sell'·'buy'·'both'·None — `query_parser.real_estate_deal_side`, 후속 턴 승계). 같은 칸으로 `context_reducer` 가 같은 영역 후보에서 직업 사건(계약·문서 제외)을 뺀다.
- lint(`_lint_real_estate_deal_lens`): 20 id 정확 커버리지(순서 포함), 성사·시세 확정 어휘 금지(`_REAL_ESTATE_DEAL_BANNED` — 반드시·팔린다·안 팔린다·오른다·떨어진다·하지 마·절대·투기 …), `ownerNote` 에 '명의자', `readingNote` 에 '결과가 정해진 때가 아니'. 전부 reviewed:false.
- 발화율(무작위 명식 400개 × 12해): 바탕 있는 해 59.5% · 그 가운데 원국 자리와 만나는 해 68.3% · 형 주의 줄 18.8% · 인성 충 10.0% · 재성 충 3.7%.
- 리포트 미배선(부동산 거래 주제 섹션 없음). 테스트 `test_real_estate_deal_video_20261219`.
- 1.0.1(같은 날): `base_sewoon_seal` 문구를 "대운과 상관없이 그 해에 문서 쪽 운이 드는 해"로 — 인성 대운 안의 인성 세운 해에도 '인성 대운이 아니어도'가 나오던 문장 교정.

### interpretations/exam_caution_lens.json · study_structure.json — 시험운 주의 신호·원국 공부 구조 (2026-12-19 데굴님 결정)

- 대조 문서 `doc/v2_2/EXTERNAL_TEXT_GAP_EXAM_LUCK_VIDEO.md`. 결정: "해당 위험을 고지하는게 맞을 것 같아. 위험하니 더 노력이 필요하다 식으로"·"나머지는 제안대로 진행할께". 둘 다 서술 전용(점수·합격 기류 표지·판정 불변).
- `exam_caution_lens.json` — `ExamCautionLensFile`: `common`(불리 ≠ 떨어짐을 밝히는 공통 문장) + 3항목(id 정확 커버리지·순서 포함 — `dictionaries.EXAM_CAUTION_LENS_IDS`): `scatter_gods`(세운 천간·지지 본기에 상관·편재·비견) · `stage_low`(세운 지지 12운성 목욕·병·절, `textByeong` 덧말) · `branch_hit`(세운 지지 × 원국 지지 충·형·파 — 육합 쌍의 파 제외). 운의 공망은 싣지 않는다(공망 의미론과 충돌 — 데굴님 결정 2026-12-19). 1.0.2 — 상관은 원국에 정인이 드러나 있거나 같은 세운 기둥에 정인이 함께 들면 세지 않는다(두 번째 합격운 강의 대조, 엔진의 상관패인 패턴과 같은 조합).
- `saju_engines.exam_caution_lens`: `branch_hit_kind` · `judge_year`(세운 한 기둥 → 성립한 id) · `exam_caution_years` · `exam_caution_block`(채팅 말미 — 학업 영역·`education_admission` + 학업 리포트 기간 섹션). 블록에는 **신호가 둘 이상 겹친 해만** 싣는다(`MIN_FACTORS = 2`, 데굴님 결정 2026-12-19 — 신호가 하나라도 선 해가 87.5%라 가르는 힘이 없다: 하나 39.7% · 둘 40.0% · 셋 7.8%, 둘 이상 47.8% — 상관 예외를 넣은 뒤에는 둘 이상 43.0%). 세운 해가 6개를 넘거나 그런 해가 없으면 블록 없음. 플래그 `SAJU_EXAM_CAUTION_LENS_ENABLED`(기본 true). 표기 조사는 지지의 읽는 소리를 따른다(`with_particle` — 申과·午와).
- `study_structure.json` — `StudyStructureFile` 6항목(`dictionaries.STUDY_STRUCTURE_IDS`): `month_seal_tougan` · `month_seal_plain` · `month_wealth_output` · `month_peer` · `year_seal` · `year_weak`(`textByeong` 덧말). 투간은 격국 관례(월지 지장간 글자가 연·월·시 천간에 있음, 일간 제외).
- `saju_engines.study_structure`: `judge` · `study_structure_block`(채팅 구조 블록 — 학업 영역·`education_admission` + 학업 리포트 C-02). 플래그 `SAJU_STUDY_STRUCTURE_ENABLED`(기본 true).
- lint(`_lint_exam_caution_lens`·`_lint_study_structure`): id 정확 커버리지(순서 포함), 당락 확정·낙인 어휘 금지(`_EXAM_RISK_BANNED` — 반드시·불합격·탈락·떨어질 것·당락·공부를 못 …), 주의 신호 공통 문장이 "뜻이 아니다"를 밝히는지. 전부 reviewed:false.
- 함께 바뀐 사전: `event_engine/exam_outcome_patterns.json` — `EXAM_PASS_식신제살`(식신+편관, +0.15) 추가 · `EXAM_FAIL_도식` 에 `exclude_events: ["education_admission"]`(패턴별 제외 사건 필드 신설 — 입학·시험 사건에서만 쓰지 않음) / `interpretations/luck_phase_text.json` 1.1.0 — `daewoonLifeStage` 3 → 4항목(`study_outside`: 공부할 나이 8~30세 × 식상·재성·비겁 대운, `extraGroups`·`unlessGroup` 필드 신설).
- 검증 픽스처: 2004-05-17 10:30 남(甲申·己巳·丙申·癸巳 — 영상 사례). 테스트 `test_exam_luck_video_20261219`.

### interpretations/year_sinsal_text.json — 세운 12신살 결 층 (2026-11-21 데굴님 결정)

- 설계 `docs/18_SINSAL_DIRECTION.md` §8(12신살 기준 자리 연지·일지 병용 복원 + 측정)·§9(결 층). 결정: 범위 "권고대로 진행할게"(12종 전체) · 방식 "후자를 우선적으로 측정해서 시도하고, 안 되면 권고대로 진행해" · 궁위 표 "그래".
- `YearSinsalTextFile`: `scopes` 3종 정확 커버리지(year·day·both — 띠 기준 = 바깥·사회 쪽 / 일지 기준 = 가까운 관계·생활 쪽 / 두 기준 일치) + `items` 1~12건(12신살명 유효·중복 금지). 항목 필드 `core`(그 해의 결) · `scenes`(일상 장면 2~6, 가능성 어미) · `stance`(권하는 태도) · `contrast`(다른 살과의 대비, 선택) · `cycle`(삼합 주기 서술, 선택 — 연도는 엔진이 붙임) · `who`(바깥 주체 읽는 법, 선택 — 십성·귀인 사실은 엔진이 붙임).
- 현재 문구: 辰戌丑未 해의 4종(화개살·월살·천살·반안살), 전부 reviewed:false. 나머지 8종은 `sinsal_text.json` 의 뜻 한 문장 폴백 — 문구는 승인 개정으로만 추가.
- `saju_engines.year_sinsal_flow`: `build_year_sinsal`(두 기준 이름·띠 기준 3년 흐름·삼재 병기·세운 십성·천을귀인 동반) · `format_year_sinsal_lines`(전체 / compact). 서술 전용(점수·판정 불변), 플래그 `SAJU_YEAR_SINSAL_FLOW_ENABLED`(기본 true).
- lint: 기준 자리 id 집합, 이름 유효·중복, 결과 확정·공포 어휘(반드시·무조건·망한다·큰일 등) 금지.
- 함께 바뀐 사전: `interpretations/sinsal_text.json` 1.4.0 — 역마·화개 기준 표현을 '연지·일지 삼합국 기준'으로, 월살·천살·반안살 `fromLuck` 추가 · `daily_fortune/daily_phrase_templates.json` dict.v1.24 — `simple_layer.luck_sinsal`(docs/17 §37).
- 궁위 의미 표는 사전이 아니라 코드 상수다 — `saju_shared_types/palace_scope.py`(`PALACE_TABLE`, 열: 육친 자리역할·신살 자리 라벨·관계망 라벨·반복 구조 라벨·인연 범위·삶의 자리(2026-12-10)).
- 검증 픽스처: 1983-05-05 10:00 남(연지 亥·일지 巳 — 2027 띠 기준 화개살·일지 기준 월살) · 1988-03-03 남(연지 辰 — 2027 천살) · 1995-07-07 남(연지·일지 亥 — 두 기준 일치). 테스트 `test_year_sinsal_flow_20261121`.

### interpretations/love_separation_lecture_text.json + 연애 실험 키 `separation_*` — 외부 강의 「남녀의 이별운」 번역층 (2026-10-29 데굴님 결정)

- 대조 문서 `doc/v2_2/EXTERNAL_TEXT_GAP_LOVE_SEPARATION.md`. 강의 4축: ① 여·원국 관성 매우 약(십성군 officer <10% — 구조 패턴 존재 임계와 같음) × 운 식신·상관 ② 남·일지 본기 정재 × 운 겁재(배우자궁 쟁재) ③ 여·원국 정인 없음(`missing_ten_gods`)·지장간에만(`hidden_only_ten_gods`) × 운 정인 ④ 원국 정재(천간 연·월·시 또는 지지 본기) × 운 비견·겁재(겁재 > 비견).
- 점수층(실험, 기본 OFF): `saju_engines.love_separation.produce_love_separation_seeds` → relationship_change 시드(같은 시점 최고점 1건, 근거 `LOVE_SEP_*`). 키 `separation_officer_output`(44/40)·`separation_palace_jiecai`(52/46)·`separation_resource_inflow`(36/32)·`separation_zhengcai_peer`(겁재 49/44·비견 41/37)·`separation_peer_branch_weight`(②④ 천간/지지 기준점 맞바꿈 — 데굴님 결정 ①: 케이스로 판단). (천간, 지지) 순, 기존 관계 조합 규칙(49·41)과 같은 급. `love_timing.LOVE_EXPERIMENT_KEYS` 등재 → env `SAJU_LOVE_EXPERIMENTS`, `casebook_replay --love-experiment`. 합류 자리는 여성 편관 시드 다음(병합은 `merge_role_event_seeds`).
- 서술층(관계 질문 전용 — 결정 ③): 문구 6항목(`LoveSeparationTextFile`, id 정확 커버리지·단정 어휘 lint). 운 문구 4종은 `love_separation_block`(간지당 1회, `[연애·관계 운 결 — 이별운 강의 번역층]`)으로 채팅 관계 도메인 말미에. 원국 분류 해설 2종(무인성·정인 약함)은 `love_separation_natal_lines` 로 채팅 관계 블록·리포트 결혼 자원 블록에 — **분류 해설이지 단정 판정 대상이 아님**(결정 ②). 시주 미상 명식은 시주에 정인이 있을 수 있어 분류하지 않는다(`zhengyin_state='unknown'`, HOUR_UNKNOWN 규칙 3 유지).
- 측정(2026-10-29): 85사례 9모드 — 적중·pair·세운/대운 전 모드 불변, 방향 오탐 7→8(④ zhengcai_peer, 지지 가중 무관), ①②③ 불변. 원장 10명 — 지지 우위는 정밀도 소폭 하락(t85 0.094→0.088). → 점수층 전부 OFF·천간 우위 기본, 서술층 ON. 상세 대조 문서 §5, 측정 `scripts/measure_love_separation.py`.
- 검증 픽스처(2026-10-29 탐색): 1980-05-24 여(관성 3% — 2026-10 戊戌 상관) / 1980-07-14 남(일지 정재 — 2026-11 己亥 겁재 천간·2026-07 乙未 겁재 지지) / 1980-03-04 여(정인 missing — 2026-07 乙未 정인) / 1980-01-04 여(정인 hidden_only) / 1980-05-04 여(원국 정재 — 2026-08 丙申 겁재 천간·2026-05 癸巳 겁재 지지). 사전 reviewed:false.
- 부수: 사건 키 `career_leave` 추가로 `risk_exposure.event_key_enum_hash` 가 바뀌어 `doc/v2_2/RISK_REVIEW_MANIFEST.json`(expose_policy_hash)·`compiled/event_graph_v1.1.0.json`(노드 199→200)을 정해진 스크립트로 재생성했다(휴직은 사건형이라 allowlist 불요 — `risk_question_mapping` 주석 22종).

### career_fields.json 간지론 번역층 7절 + sinsal_direction.json `entrance_customer_group` (2026-10-16 데굴님 승인 — 외부 강의 「제2강 직업선택」)

- 출처: 간지론 기반 외부 강의. 전부 **학파 서술층**(서술 전용·inert)이며 렌더는 '[간지론 관점]' 머리말 + "간지론에서는 ~로 본다" 어투를 강제한다(데굴님 2026-10-16: 이번 내용 전체가 간지론 기반이라 학파 표기로 서술). 억부·조후 용신 판정과 합산·상쇄하지 않고 나란히 둔다. 선택 절이라 없으면 층이 꺼진다(`CareerFieldDict` 필드 전부 `None` 허용).
- `ganji_school`(라벨·어투) / `orientation`(직업 유형 축: 관·인=직장형 vs 식·재=상업형, 월지 2·월간 1·년주 0.5·일지 0.5·시주 0.25 가중, 분포 10%p 차 +1, 월지 충 −1, 여유폭 1.5 — 교재에 수치가 없어 초기 설계값) / `palace_priority`(월지→월간→년주→일지, 근묘화실 사용 시기) / `officer_position`(관성 천간 통근·무근·지지만, 정관·편관, 관인 인접=책임자형, 관 유 인 무, 대운 인성 대체, 관성 多 — '서울/지방'은 지역 단정이라 '조직 격·규모'로 번역) / `workplace_notes`(인성 과다) / `business_types`(식신 천간·지지, 상관, 정재, 편재, 정인, 편인, 겁재·양인 — 유흥주점·사채·전당포·기획부동산 제외, 상위 3칸만 렌더) / `business_rules`(식상·재성 인접/떨어짐, 재성만, 정관 강+재성, 비겁 多+관성, 비겁 지지 無, 인성 無=임대, 재성 오행) / `business_timing`(인성 대운이 식상을 누르면 운영·위임형, 식·재 대운, 대운>세운).
- 구현 `career_field._apply_ganji_school`(기준일 `today`로 현재 대운 사용 — 채팅·리포트가 전달) → `CareerFieldFacts.orientation/palace_lines/officer_lines/workplace_lines/business_lines/timing_lines` → `_render_ganji_school`. 업종·사업 시기는 상업형·혼합형에만, 관성 위치는 관성이 있을 때만. 지시문(`_CAREER_FIELD_DIRECTIVE`·`_CAREER_FIELD_REPORT_DIRECTIVE`)에 학파 서술·합산 금지·프로필 우선 규칙 추가. 2단계 프로필 직업이 있으면 그것이 사실(원칙 11).
- `sinsal_direction.json` `entrance_customer_group`: 출입구 제2기준(간지론) — 연지 삼합의 '앞 그룹'(각 지지 +3: 申子辰→亥卯未·寅午戌→巳酉丑·巳酉丑→申子辰·亥卯未→寅午戌)을 손님으로 보고 그 국 왕지 방위(동/서/북/남)로 출입문. 목적 `sales` 에만 `SinsalDirectionRecommendation.second_basis` 로 붙고 12신살 picks 와 합산하지 않는다(쥐띠: 12신살 지살=서 vs 간지론=동 — 학파별 병기). 조상·단골 쪽문 해석 불채택. 스냅샷 `compiled/sinsal_direction_v1.2.0.json` in-place 재빌드(선택 절 추가, 기존 항목 불변).
- 테스트 `test_career_ganji_layer.py`(사전 7절·어휘 정책·선택 절 부재·유형 축 5픽스처·월지 가중/충 간섭·대운 축·궁위·관성 위치 3형·업종 상한·사업 시기 2형·정관 규칙·렌더·지시문) / `test_entrance_second_basis.py`(사전·4삼합 표·12신살 불변·sales 전용·렌더 1회). 픽스처 1976-01-05(직장형·천간 통근·관인 인접) / 1976-01-19(직장형·지지만) / 1976-03-22(혼합형) / 1976-01-26(상업형·인성 대운) / 1980-11-22(상업형·월지 충).

### interpretations/love_types.json — 연애 유형 5종 (2026-10-25 데굴님 승인 — 외부 강의 「연애운 셀프 리딩 2탄」, doc/v2_2/EXTERNAL_TEXT_GAP_LOVE_TIMING.md P2-6)

- 구조: `items` 5건(group 비겁·식상·재성·관성·인성 × tenGods·meaning·psychology·wants·approach·caution·absent·basis·reviewed). `absent` 는 해당 군 미투출 시 결(관성·재성·식상만, 비겁·인성은 빈 문자열 — 강의에 없음).
- 판정은 엔진 `saju_engines.love_type.classify_love_type`: ① 같은 군 가시(천간+지지 본기) ≥3(둘이면 많은 쪽 주·다음 부) → ② 간여지동 기둥(월·일·시·연 순, ①과 다른 군이면 부 유형) → ③ 월지 본기(만 50세 이하) / 일지 본기(51세+) — 강의의 20~37/38+ 는 **100세 밴드**(`time_parser.LIFE_STAGE_AGE_RANGES`, 2026-08-07 확정)로 번역, 나이 미상이면 월지 + 일지 전환 안내. 나이는 호출처(채팅 `_structural_context`·리포트 `ReportData`)가 `age_from_result(result, today)`로 넘긴다.
- 노출: `structural_context.marriage_resource_lines` 끝 `[연애 유형 — …]` 블록(채팅 관계·총운 도메인, 리포트 결혼 자원 블록 R-02/RP-02 등 공용). 문구는 기본 노출(reviewed 는 노출 조건 아님, 검수는 실답으로).
- 린트(`_lint_love_types`): 5군 정확 커버리지·소속 십성 정합·금지 어휘(외도·바람·바람둥이·과부·반드시·확정). 강의 원문의 외도·성욕 어휘는 신뢰·욕구 어휘로 바꿨다.
- 같은 날 결혼 자원(`MarriageResourceProfile`)에 추가된 서술 필드(P2-2~P2-7: 정/편 축·혼재, 배우자성 자리 천간=지향·지지=환경, 간여지동 배우자성, 연상/동갑/연하 경향, 무재·무관 어휘, 만혼·비혼 중립·비겁 과다)와 궁합 `PEER_EXCESS` 보조 신호는 사전 없이 코드 라벨이다.

### 십성다자·연애 행동·운의 다른 얼굴·충 성향·오행 과다 개운 (2026-10-27 데굴님 승인 — 대조 기록 doc/v2_2/EXTERNAL_TEXT_GAP_TAESAN.md)

- **출처 표기 금지**(데굴님 결정): 이번 문구는 `basis`·`note` 를 포함한 사전 어디에도 출처를 적지 않는다. 회귀 테스트가 문자열로 검사한다.
- `interpretations/ten_god_group_traits.json`(신규, `TenGodGroupTraitsFile`): 5군 × `faceA`·`faceB`(같은 군이 많아도 상반되게 드러나는 두 갈래)·`trigger`(참기 어려운 상황). 판정은 `love_type.group_visible_counts_from_pillars` — 연애 유형 1단계와 같은 셈(천간+지지 본기 ≥3). 발췌 `kind=ten_god_group`, key "관성 다자(3글자)", 문장에 '한쪽으로 단정하지 말 것' 지시 포함. 원국 해석 발췌(고정 prefix)에 십성 발췌 뒤로 들어간다. 린트 `_lint_ten_god_group_traits`(5군 커버리지·금지 어휘).
- **1.1.0 갈래 기울기 조건(2026-11-03 데굴님 "인성 부재·관성 부재면 ① 쪽으로 기울 수 있다 같은 조건도 추가")** — 항목에 선택 필드 `leanAWhenAbsent`(십성군 목록)·`leanA`(문구). 나열한 군이 모두 표면(가시 글자) 0 이면 발췌 끝에 " 이 명식: {leanA}" 를 덧붙인다. 현재 비겁만 등재(인성·관성 부재 → ①순응 쪽, 여럿이 정할 일은 다수에 맞추고 혼자 일은 ②처럼 즉결). 경향 서술·판정 비개입. 린트: 두 필드는 함께 있어야 한다. 실사례 亥×4·癸 여성(비겁 5·인성 0·관성 0).
- `love_types.json` `inLove`·`lingering`(선택 필드): 5군 모두 채움. 관성 연애 행동·재성 미련·관성 미련 3칸은 같은 날 2차로 보완 해석(각 군의 기존 성향에서 확장한 해석)을 넣었다. 빈 칸이면 렌더에서 생략한다. `love_type_lines` 가 '(그럴 수 있는 결)' 표기로 싣는다.
- `favorability_text.json` `otherFace`(선택): 용신 = 좋은 운에도 오는 정리·조기 발견·숨은 사실·큰 지출 + 흐름이 좋아질 때의 행동 변화·귀인(도움을 주고받는 관계), 기신 = 미루기·습관·생활 리듬 신호. 사건을 미화하지 않도록 "정리 뒤 결과는 이후 운이 정한다"를 문장에 둔다. 발췌 `kind=favorability_face`, 원국에 해당 역할 오행이 있을 때 역할별 1회.
- `relations_text.json` `natalTrait`(선택): 충 10종 중 寅申·巳亥·卯酉·子午·4천간충 원국 성향 한 문장. `natal` 은 첫 문장만 렌더되므로 별도 필드로 두고 원국 관계 발췌에 '성향:'으로 붙인다. 질환어(두통·화병·중독·강박)는 "(참고용 경향 — 의학적 판단 아님)" 표기 동반을 린트가 강제한다.
- `remedy_action_map.json` `element_excess_actions`(선택, 있으면 5오행 고정): 오행 과다 시 `tendency`·`recommended_actions`. 과다 판정은 엔진 `five_elements.excessive_elements`. 배선은 리포트 J-07 개운 블록(보완 행동 뒤)과 채팅 개운·명식 주의점 질문(과다 줄만 — 용신 보완 행동 블록은 기존 결정대로 리포트 전용). `remedy.json` `temperament` 는 어떤 경로도 렌더하지 않는 사문이라 쓰지 않았다.
- 문구 보강: `sinsal_text` 천문성 manifestation·flipSide(긍정 4·부정 4 발현), 역마 flipSide(콘텐츠·온라인·유통 확산도 역마 활용, 평생 떠돌아야 한다는 뜻 아님), `ten_gods_text` 편인 incoming 첫 문장(불안을 달래는 학습 지출·한 분야 깊게 — 첫 문장만 렌더). 천문성 판정 범위(일지 戌·亥)는 그대로.

### interpretations/repetition_text.json — 반복 구조(천간·지지 반복·자형·같은 간지 기둥) (2026-10-27 데굴님 "그래 진행하자")

- 판정은 `saju_engines.repetition_structure`(만세력 핵심은 인접 쌍만 병존으로 기록하고 수정 금지라 어댑터). 존재 = 같은 글자 여부만(지장간 제외) / 그룹 = 같은 글자 n개를 1그룹으로, 관계 쌍 nC2 보존 / 설명용 구조 강도 = max(위치 가중) + min(0.25, 0.10·(n−2)), 위치 가중은 기둥 간격 1·2·3 → 1.00·0.70·0.50(검증 전 가설값 — 점수·사건 판정 미사용) / 십성(지지는 본기)·오행 역할을 붙이기만 한다.
- 용어: 기존 사전의 '병존'(같은 간지 기둥 나란히)·'복음'(운×원국 간지 중첩)은 그대로 두고, 새 층은 '천간 반복'·'지지 반복'·'같은 간지 기둥 반복'으로 부른다. 자형은 지지 반복 중 辰·午·酉·亥 4종만이고, 천간 반복을 형살로 부르지 않는다.
- 운 활성화(`repetition_activations`, 대운·세운·월운만): 원국 그룹 글자 유입 = 기존 그룹의 기간 활성화 / 원국 1개 + 같은 자형 글자 유입 = 기간 한정 자형(자형 글자만 기록) / 원국 0개 + 상위 운(세운↔대운, 월운↔대운·세운)과 겹침 = 운끼리 기간 한정 반복 / 운 지지가 원국 반복 그룹(같은 지지 2+)을 충 = 충 활성화 그룹 1건(관계 쌍 수는 강도 설명으로만, 사건 수로 세지 않음).
- 노출: 원국 해석 발췌 `kind=repetition`(그룹당 1줄, 첫 줄에 사용 원칙), 기간 운 grounding 형충회합 줄 '반복 구조(서술 전용)', 사건 후보 블록 '반복 구조(새 사건 아님)'(같은 기간 첫 후보에만). 점수·사건 후보·오행 세력 비개입(회귀가 세력 불변을 검사).
- 사전: `RepetitionTextFile` + `_lint_repetition_text`(천간 10·지지 12·자형 4 정확 커버리지, 원칙 4개 필수, 금지 어휘).
- **1.1.0 궁위별 가능성 영역(2026-10-28 데굴님 "진행하자")** — 월운 己亥 × 원국 亥 강의 대조: 운 글자가 원국의 어느 기둥 글자와 자형을 이루느냐로 영역이 갈린다(연=조상·사회 배경 / 월=사회·직장 / 일=배우자·몸 / 시=자녀·지향·투자). `self_punishment[].activation`(공통 활성화 결)·`palace[]`(`char`×`palace` 1건, `palace_ko`·`text`) 추가, 렌더는 `repetition_structure._palace_suffix` 가 활성화 줄 뒤에 '활성화 결: …' + '궁위 가능성 영역 — 일지(배우자·몸): …' + '(가능성 안내 — 사건 확정 아님, 같은 영역 사건 후보가 있으면 그 판정 우선)'을 붙인다(same 관계·지지·사전 항목 있을 때만, 辰·午·酉는 감수 전 비워 둠 → 공통 문구 폴백). **가능성 서술('~할 수 있다·거론될 수 있다')은 단정이 아니다** — 단정은 '반드시 일어난다'만(데굴님 정정). 원칙 `palace_possibility` 추가, 린트는 (글자,궁위) 중복·금지 어휘·원칙 필수. 점수·사건 후보·오행 세력 불변. 운 지지의 12신살 의미(지살·망신 등 9종) 병기는 docs/18 에 운 적용 의미가 삼재 3종뿐이라 보류(의미표 결정 필요).
- **1.2.0 십성 문구 우선(2026-11-03 데굴님 "십성 문구를 우선하는게 나을 것 같아")** — `ten_gods[10]`(비견~정인 × `base`/`excess`) 절과 원칙 `ten_god_first` 추가. `group_line` 은 반복 글자의 일간 기준 십성(지지는 본기) 문구를 "기본 방향(십성 겁재): … / 과할 때: …" 로 먼저 쓰고, 기존 글자 문구는 "· 글자 결(보조)"(자형은 "· 자형 결(보조): 중심/살아나면/지나치면") 로 뒤에 붙인다. 십성 항목이 없을 때만 현행 형식. 원국 해석 발췌 첫 줄 사용 원칙에 `ten_god_first` 가 함께 실린다. 계기: 乙亥·丁亥·癸亥·癸亥 여성 실사례 — 水 글자 문구(숙고·결정 지연·우유부단)가 실제(즉결·즉행)와 반대였고 겁재·비견 십성 결이 맞았다. 린트 십성 10종 정확 커버리지·금지 어휘.

### interpretations/yearly_environment.json — 세운 환경 '월주 상대 관점' (2026-10-25 데굴님 승인 — 외부 강의 별의당 「운명의 병오년」)

- 출처·대조: `doc/v2_2/EXTERNAL_TEXT_GAP_BYEOLUIDANG_YEARLY_ENV.md`. 세운을 두 방향으로 읽는다 — ①**환경** = 월주(명주가 살아가는 환경) ↔ 세운의 상대 기운, ②**태도** = 일간 기준 세운 십성·12운성(기존 `[세운:]` 줄). 이 사전은 ①의 어휘만 담는 **학파 서술층**(서술 전용·inert)이며 렌더는 '[월주 상대 관점]' 머리말 + "월주와 세운의 상대 기운으로 보면 ~" 어투를 강제한다(간지론 층과 같은 규약). 길흉·유불리는 일간 기준 용희기구한 판정이 정하고 이 층은 점수·후보·역할에 관여하지 않는다. **세운 전용**(대운·월운 미적용 — 데굴님 결정).
- 사실 계산(`saju_engines.yearly_environment.build_yearly_environment`, 신규 명리 규칙 없음 — 기존 순수 함수 재사용): 월간 기준 세운 천간·지지(본기) 십성 + 세운 지지 12운성(`twelve_unseong(월간, 세운지지)`) / 세운 천간 기준 월간·월지(본기) 십성 + 월지 12운성 / 세운 지지 ↔ 월지 두 글자 관계(충·육합·반합(왕지 포함)·삼합 부분·방합 부분·형·자형·파·해 — 원국 다른 자리까지 끄는 삼합 완성·삼형은 기존 grounding 담당) / 세운 천간 ↔ 월간 천간합·천간충 / 통근 비교(세운 천간·월간이 {월지, 세운 지지} 지장간(본기·중기·여기)에 동오행 뿌리). 강의 사례 재현: 壬寅 월주 × 丙午 → 壬에게 丙 편재·午 정재·胎 / 丙에게 壬 편관·寅 편인·長生 / 寅午 반합 / 丙壬충 / 丙 寅○午○·壬 寅×午×.
- 사전 절: `label`·`narration` / `tenGodEnv[10]`(forward=시절이 환경에 들여오는 것, reverse=환경이 시절에게 어떤 자리인가) / `stageEnv[12]`(hanja 포함 상태 어휘 — 목욕=호기심·의외성, 건록=존재감 확립, 사=집중·몰입) / `relationEnv`(12키: stem_clash=긴장·관문(소멸 아님)…none) / `rootingEnv`(4상태 luck_only·both·month_only·neither) / `synthesis`(환경 한 문장 → 태도 한 문장 → 한 해 주제 합성 지시 + "비겁 운 = 무조건 극재 아님"). `YearlyEnvironmentFile` + `_lint_yearly_environment`(십성 10·운성 12 정확 커버리지, 관계/통근 키 집합, 단정 어휘). reviewed:false.
- 배선: 채팅 '해당 연 총운'(`PeriodFortune.environment_lines`, `[세운:]`·운 요약 줄 뒤) + 리포트 F-11·Y-04(`_ReportData.yearly_sewoon_block` — 채팅 패리티로 `build_luck_grounding` 세운 줄·형충회합·신살·공망까지 함께 신설). `_YEARLY_INSTRUCTION` 에 환경→태도→주제 순서 지시. 같은 날 어휘 보강: 겁재 `incoming`/`asYongsin`(존재감 확립·영역 개척 결), 목욕 `incoming`(호기심·의외성), 건록 `incoming`(존재감 확립). 회귀 `tests/unit/test_yearly_environment.py`.

### 지지충 쌍별 결·완화 글자 (2026-11-07 데굴님 "바로 진행하자" — 대조 기록 doc/v2_2/EXTERNAL_TEXT_GAP_CLASH_LECTURE.md)

- `relations_text.json` `natalTrait`: 지지충 **6쌍 전부**(丑未·辰戌 신설) + 4천간충. `fromLuck` 는 첫 문장(≤200자)만 렌더되므로 쌍 결(水火충=심리·결판 속도 / 木金충=현실 사건·극 방향 / 土충=속의 동요)을 첫 문장에 둔다. 질환어 린트는 그대로.
- `interpretations/clash_relief_text.json`(신규, `ClashReliefTextFile`): `principles`(adjacent_first·remote_weak·trine_revives·co_relation·no_score) + `items` 12건(6쌍 × 2글자) — `pair`·`target`·`glyph`·`mechanism`(육합|방합|상생)·`text`·`coRelation`(선택). 린트 `_lint_clash_relief_text`: target 12지지 각 1회, pair 는 6충, 기제 정합(육합 짝/방합 3자 안/상생), 상생 항목은 coRelation 필수, 단정 어휘(반드시·확실히·틀림없이·무조건·해소된다·없어진다·사라진다) 금지. 서술 전용 — 점수·사건 판정 비개입. 완화 서술은 맞는 글자가 용·희신일 때만.
- `event_engine/relation_palace_modifier.json` `branch_relation_pairs` 삭제 — Python 소비자 없는 사문(쌍별 테마는 `relations_text` 가 담당).

### events/*.json (신호→이벤트 매핑 예)

```json
{
  "signal": { "tenGod": "정관", "relation": "stem_combination", "favorability": "기신" },
  "eventCandidates": [
    { "event": "career_change", "score": 0.75, "polarity": "forced_or_burdensome" },
    { "event": "contract", "score": 0.62, "polarity": "conditional" }
  ]
}
```

signal 키(v2.2.1): `tenGod`(운 천간 십성) / **`branchTenGod`(운 지지 본기 십성 — 신설)** /
`relation` / `favorability` / `shinsal` / `daewoonTransition` / `tenGodGroupStrong` /
**`natalWealthCapacity`(원국 횡재 그릇 strong/moderate — Phase 1 신설)**. 모든 키는 AND 조건이다.

> **partner_star 추상화 (관계/결혼 도메인, MARRIAGE_TIMING_ENHANCEMENT §2)**: 전통 기준
> 여=관살(officer_killing)·남=재성(wealth)은 **내부 규칙으로 유지**하되, relationship/marriage
> 도메인의 signal·reason_code·LLM 입력은 `partner_star`(배우자성)·`child_star`(자녀성)로 추상화
> 표기한다. 매핑은 `partnerStarRule`(traditional) 설정으로 관리하며, gender 미상 시 차단하지
> 않고 양 기준 병기 + confidence 하향(원칙 11). 안정성 평가에서 정관/편관을 분기한다(정관=공식·안정,
> 편관=강한 끌림·불안정, 관살혼잡=`mixed_partner_star` risk_flag).

> **원국 횡재 그릇(natalWealthCapacity, Phase 1, 2026-06-16)**: `wealth_capacity` 분석(身強임재·
> 재성 투간·재성 뿌리·암장 식상·재성국 삼합 씨앗·묘고 반복)이 산출하는 원국 그릇 강도. windfall(횡재)
> 해석 규칙은 이 그릇이 받쳐줄 때만 가산한다(그릇 + 운 발동 = 현실화). 그래프 컴파일 시 `wealth_capacity_*`
> 노드 → 규칙 `supports` 엣지로 표현된다(event_graph **v1.1.0**). **로또 1등 당첨 사주 1건에서 도출한
> 가설**이므로 reviewed:false로 두고, 같은 구조가 비당첨자에게도 흔함(확증편향)을 전제로 점수는
> 캘리브레이션 후 확정한다(절대원칙 5). **당첨 단정·로또 번호 생성은 어떤 형태로도 금지**(prohibit_windfall).

> **횡재 발동(Phase 2, 2026-06-16)**: 그릇은 '담을 잠재'일 뿐, **운에서 발동해야 현실화**한다.
> `detect_wealth_activations`가 거버닝 스택(원국+대운+세운+월)에서 ① 재성국 완성(삼합) ② 묘고 충개고
> (辰戌·丑未충) ③ 식상생재(운 천간 식상+재성 동시 투간)를 판정하고, `WealthActivationModifier`가
> windfall/wealth_change 후보 점수를 **그릇 배율(strong 1.0 / moderate 0.7 / weak 0.5) × 발동 가중**으로
> 보수 가산한다. **원국에 씨앗이 없어도 운에서 완성되는 경로**를 포함한다(그릇은 하드 게이트가 아니라
> 배율 — 사용자 보완). 단순 '재성 투간(운)'은 평범한 재물 운(base가 이미 wealth_change 생성)이라 횡재
> 발동에서 제외한다. 가중치는 잠정(Phase 4 캘리브레이션). events/wealth.json에는 그릇 게이트 없는
> '운 완성' windfall 후보(편재+삼합, 재성 지지 충)도 추가돼 그래프가 두 경로를 모두 표현한다.

> **동반 신호 매트릭스 원칙 (regression_2025_08)**: 합·정관 신호는 "사건 후보"만 만든다.
> 최종 사건명은 동반 신호 매트릭스(일치 신호의 구성·개수 합산)가 결정한다.
> 예: 甲申월 = 甲己合+정관(직장 후보)이라도 역마+申 상관(식상 이동성)이 동반하면
> 이동·이사 신호가 우세 — "정관합=직장운" 단정은 금지 회귀(cases.jsonl 기준 사례).

### templates/interpretation.json (예)

```json
{
  "event": "career_change",
  "polarity": "forced_or_burdensome",
  "template": "{timeScope}에는 {trigger} 때문에 {domain} 변화 신호가 있습니다. 다만 {unfavorableReason}이므로 자발적 확장보다는 외부 조건에 의한 변화로 보는 편이 자연스럽습니다."
}
```

### cases.jsonl (행 예)

```json
{"caseId":"case_001","signals":["甲己合","정관","기신","대운교체기"],"predictedEvent":"career_change","actualEvent":"unwanted_relocation","time":"2026-06","matched":true,"notes":"정관합이 이직보다 이동/배치 변경으로 발현"}
```

## 유지관리 파이프라인 (필수)

```
JSON 사전 수정
  ↓
npm run dict:validate     # zod 스키마 검증: 필수 필드, EventKey 유효성, score 범위
                          # + interpretations/ computed 블록 ↔ 만세력 엔진 전수 교차검증
  ↓
npm run dict:lint         # 충돌 검사:
                          #  - 같은 신호가 상반 이벤트를 동시에 강하게 유발
                          #  - 기신인데 polarity=positive / 용신인데 무조건 negative
                          #  - relation id 중복
  ↓
npm run graph:build       # compiled/event_graph_vX.Y.Z.json 생성 (semver + updated_at)
  ↓
npm run test:regression   # cases.jsonl 재실행 — 기존에 맞춘 사례가 깨지는지 비교
  ↓
배포 (스냅샷 버전 교체)
```

회귀 테스트 기준 예: "갑기합+정관+기신 → 원치 않는 이동/직업변화"가 여전히 상위권인지.

## MVP 구축 우선순위

```
1순위: common/ (천간/지지/십성/오행)
2순위: relations.json (합충형파해)
3순위: events/taxonomy.json + 십성→이벤트 매핑 (career, relocation 먼저)
4순위: favorability_rules.json
5순위: templates/
6순위: cases.jsonl (운영하며 누적)
7순위(v2.2.1 — 풀이 품질 보완): interpretations/ilju + ten_gods_text + relations_text
8순위(v2.2.1): interpretations/twelve_stages_text + sinsal_text + stems_branches_text,
              terminology.json, templates/interpretation·prohibited_styles, events/ 누락 4종
```

가장 먼저 만들 것은 **"십성·관계·용기신이 어떤 이벤트로 이어지는가" 매핑 테이블**. 이것이 Event Graph RAG의 뼈대다.

### interpretations/void_ten_god_text.json 1.3.0 — 공망 글자의 역할별 풀이 · 순별 성향 (2026-12-31 데굴님 결정)

대조 문서 `EXTERNAL_TEXT_GAP_GONGMANG_POST_20261231.md`, 규격 `GONGMANG_HAP_SEMANTICS.md` §8. 서술 전용.

- `items[].bySex` — 성별에 따라 가리키는 사람이 갈리는 구절. 정재 `male`·편관 `female`(배우자).
  본문(`text`)에서 그 구절을 떼어 냈다. 성별 미상이면 내지 않는다.
- `groups`(5) — 십성군 칸. `group`·`emerges`(그 군이 극하는 군 — lint 가 정답표와 대조)·`favorable`
  (공망 글자가 용·희신일 때의 발현·성향·태도)·`conditions[{when, text}]`·`release`(선택)·
  `evidence_status`. `when` 문법: `emerges:many|few` · `role:용신|희신` · `god:<십성>`(그 군의 십성만) ·
  `side:weak|strong` · `sex:male|female`.
- `unfavorable.text` — 공망 글자가 기·구신일 때 십성별 문장 대신 내는 공통 한 줄.
- `general.letGo` — 내려놓기 조언. 용·희신 공망 자리의 첫 발췌에 한 번.
- `xun`(6) — 순별 성향. `xun`(甲子旬 …)·`void`(lint 가 계산값과 대조)·`name`(술해공망 …)·
  `lines[{text, skipFor?, skipWhenMany?, onlyWhenMany?}]`. `skipFor` 는 그 순의 일주여야 하고 한 줄에
  다섯을 넘기지 못한다.
- `xunPairs` — 두 순 사이의 끌림 한 줄(궁합 블록의 동순 사실 줄 뒤 보조).
- `evidence_status` 값에 "게시물 주장" 추가. 식신·편관·정관·비견·겁재 칸을 "비교 가설" → "게시물 주장".
- lint(`_lint_void_ten_god_text`): 다섯 군·여섯 순 정확 커버리지, 발현 방향, 조건 문법, 공망 글자 정합,
  단정 어휘·진단명, 공망 전용 금지 낱말(`_VOID_BANNED_WORDS` — 단념·포기·어차피·낙인 낱말 등).
- `terminology.json` — 공망 정의에 "천중살이라고도 불러요"를 넣었다(항목 수 불변).

### interpretations/void_ten_god_text.json 1.4.0 — 스스로 그르치기 쉬운 모습 · 풀릴 때의 단서 (2027-01-01 데굴님 승인)

대조 문서 `EXTERNAL_TEXT_GAP_GONGMANG_POST2_20270101.md`, 규격 `GONGMANG_HAP_SEMANTICS.md` §9. 서술 전용.

- `groups[].caution`(선택, 15자 이상) — 그 영역에서 스스로 그르치기 쉬운 모습(주의형 한 줄). 재성·관성·
  비겁 세 칸에 있다. 공망 글자가 용·희신일 때 `favorable` 바로 뒤에 붙는다.
- `groups[식상].favorable` — 끝맺지 못하는 까닭을 '완성도 욕심'으로 교체. `groups[인성].conditions
  [god:편인]` — 문장 보강.
- `general.releaseCaution`(선택, 15자 이상) — 공망이 풀려도 쥐는 방식이 그대로면 다시 허전해진다는 한 줄.
  `letGo` 와 같은 자리에 한 번.
- lint: 두 필드 모두 공망 서술 공용 검사(단정 어휘·진단명·`_VOID_BANNED_WORDS`)를 받는다.
