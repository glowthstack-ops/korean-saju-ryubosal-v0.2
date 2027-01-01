"""사전(JSON) 스키마·로더·충돌 검사 (v2.2 Phase 1 T1.6, docs/05).

설계 문서의 zod 스키마 역할을 pydantic으로 수행한다. JSON 데이터 키는 문서 예시의
camelCase를 그대로 따르고(절대 원칙 10), Python 모델은 snake_case 필드 + alias로 받는다.

- `validate_dictionaries()`: 필수 필드·EventKey 유효성·score 범위 등 스키마 검증(dict:validate).
- `lint_dictionaries()`: 충돌 검사(dict:lint) — relation id 중복 / 기신·구신인데
  polarity=positive(또는 용신·희신인데 negative) / 같은 신호가 상반 이벤트를 동시에
  강하게 유발.

운영 코드는 원본 JSON을 직접 로드하지 않는다 — compile(snapshot) 단계는 Phase 2(T2.1).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from saju_shared_types.constants import (
    BRANCH_ELEMENT,
    BRANCH_INDEX,
    JANGSAENG_BRANCH,
    STEM_CLASHES,
    STEM_COMBINATIONS,
    STEM_ELEMENT,
    STEM_YINYANG,
    TWELVE_STAGES,
    hidden_stems_for,
    ten_god,
)
from saju_shared_types.direction_suggestions import (
    DirectionRule,
    DirectionSuggestionDict,
    SuggestionCondition,
)
from saju_shared_types.enums import Branch, Stem, StrengthBand, YinYang
from saju_shared_types.event_engine import EventKeyV2, TenGodGroup
from saju_shared_types.event_engine import TenGod as _TenGodRoman
from saju_shared_types.event_taxonomy_v2 import LEGACY_EVENT_KEY_MAP
from saju_shared_types.events import EventKey, EventPolarity, EventType
from saju_shared_types.folk_direction import RANGE_TEMPLATE_KEYS, FolkTabooDict
from saju_shared_types.marriage_timing import MarriageStage
from saju_shared_types.region_element import RegionGeoFeature
from saju_shared_types.sinsal_direction import SinsalDirectionDict
from saju_shared_types.structure_patterns import StructurePatternDict
from saju_shared_types.twelve_sinsal import TWELVE_SINSAL_ORDER

_FAVORABILITY = ("용신", "희신", "기신", "구신", "한신")
_POSITIVE_FAVORABILITY = ("용신", "희신")
_NEGATIVE_FAVORABILITY = ("기신", "구신")
# 십성군 — SignalSpec.tenGodGroupStrong 유효값(엔진 groups 키와 매핑은 스코어러 담당).
_TEN_GOD_GROUPS = ("인성", "비겁", "식상", "재성", "관성")
# 배우자성/자녀성 추상화 십성군 — SignalSpec.tenGodGroup·branchHiddenTenGods 유효값
# (MARRIAGE_TIMING_ENHANCEMENT §2). partner_star/child_star는 성별로 환원(resolve_partner_star).
_PARTNER_STAR_GROUPS = ("partner_star", "child_star", "wealth", "officer_killing", "output")
# stageHint 유효값 — MarriageStage enum(임의 stage 문자열 거부, §1 base 미확장 보장).
_MARRIAGE_STAGES = frozenset(s.value for s in MarriageStage)
# '상반 이벤트 동시 강유발' 판정 임계값 — 같은 신호에서 양/부정 후보가 모두 이 점수
# 이상이면 충돌로 본다(초안 기준, 사전 검수와 함께 조정).
_STRONG_CONFLICT_SCORE = 0.7


class _AliasModel(BaseModel):
    """camelCase(JSON) ↔ snake_case(Python) 공용 베이스."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")


# ── common/ ──────────────────────────────────────────────────────


class StemItem(_AliasModel):
    """천간 항목 (common/stems.json)."""

    stem: str
    element: str
    yin_yang: str = Field(alias="yinYang")
    ten_god_by_day_master: dict[str, str] = Field(alias="tenGodByDayMaster")
    domains: list[str]
    reviewed: bool


class HiddenStemEntry(_AliasModel):
    """지장간 한 항목."""

    stem: str
    type: Literal["main", "middle", "residual"]
    weight: float = Field(ge=0.0, le=1.0)


class BranchItem(_AliasModel):
    """지지 항목 (common/branches.json)."""

    branch: str
    element: str
    yin_yang: str = Field(alias="yinYang")
    zodiac: str
    hidden_stems: list[HiddenStemEntry] = Field(alias="hiddenStems", min_length=1)
    reviewed: bool


class TenGodItem(_AliasModel):
    """십성 → 도메인 매핑 항목 (common/ten_gods.json)."""

    ten_god: str = Field(alias="tenGod")
    group: str
    domains: list[str]
    reviewed: bool


class ElementItem(_AliasModel):
    """오행 생극 항목 (common/elements.json)."""

    element: str
    ko: str
    generates: str
    controls: str
    generated_by: str = Field(alias="generatedBy")
    controlled_by: str = Field(alias="controlledBy")
    reviewed: bool


# ── relations.json ───────────────────────────────────────────────


class RelationItem(_AliasModel):
    """합충형파해/공망/복음/병존/간여지동 항목 (relations.json).

    글자 고정형은 participants에 간지를, 패턴형(공망·복음 등)은 participants=[] +
    pattern 설명을 갖는다.
    """

    id: str
    type: str
    name: str
    participants: list[str]
    result_element: str | None = Field(alias="resultElement")
    possible_modes: list[str] = Field(alias="possibleModes", min_length=1)
    pattern: str | None = None
    event_domains: list[str] = Field(alias="eventDomains")  # 구키 허용 — graph_builder 21키 리맵
    base_score: float = Field(alias="baseScore", ge=0.0, le=1.0)
    # 유파 차이가 큰 관계(암합 등)는 기본 비활성 — 사전 플래그로만 켠다(docs/09 2-2).
    enabled: bool = True
    reviewed: bool

    @model_validator(mode="after")
    def _fixed_or_pattern(self) -> RelationItem:
        if not self.participants and self.pattern is None:
            raise ValueError(f"{self.id}: participants가 비면 pattern 설명이 필요함")
        return self


# ── interpretations/ (v2.2.1 해석 사전, docs/05) ─────────────────


class IljuAnimal(_AliasModel):
    """일주 동물 표기 — 천간 오행색 + 지지 띠 동물."""

    color: str
    name: str
    derivation: str


class IljuTraits(_AliasModel):
    """일주 성향 — 빛(light)/그림자(shadow). 단정 표현 금지 콘텐츠."""

    light: list[str] = Field(min_length=1)
    shadow: list[str] = Field(min_length=1)


class IljuComputed(_AliasModel):
    """엔진 교차검증 대상 계산값 — lint 단계에서 만세력 계산과 전수 대조."""

    ilji_ten_god: str = Field(alias="iljiTenGod")
    twelve_stage: str = Field(alias="twelveStage")
    hidden_stems: list[str] = Field(alias="hiddenStems", min_length=1)


#: 재물 주장 유형(2026-10-13 데굴님 확정) — 재성 역할이 아니라 **문장 유형**으로 서술 사용
#: 여부를 정한다. fortune_assertion=재물복 단정 · interest=관심·성향 · ability=능력 평가 ·
#: accumulation=축재 결과 · cultural_symbol=띠 동물 등 문화적 상징(개인 재물복 근거로 쓰지 않음).
#: 절(clause)에는 other(재물 무관 장점)도 쓴다.
IljuWealthClaimType = Literal[
    "fortune_assertion", "interest", "ability", "accumulation", "cultural_symbol"
]
#: 능력 평가의 종류 — 사업 감각·수완 / 재물 감각(의미 광범위) / 보존·관리 / 실속 챙김(행동).
#: 같은 '능력'이라도 필요한 근거가 다르다(수익 구조 ≠ 사업 판단력, 수익 창출 ≠ 보존·관리).
IljuAbilityKind = Literal["business", "wealth_sense", "preservation", "practical_gain"]


class IljuClaimClause(_AliasModel):
    """복합 문장의 절 하나 — 절별 의미 기록(분리 감수용)."""

    text: str = Field(min_length=2)
    type: Literal[
        "fortune_assertion", "interest", "ability", "accumulation", "cultural_symbol", "other"
    ]


class _SceneVocabMixin(_AliasModel):
    """생활 장면 어휘 필드(선택, 2026-11-28 — doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §7).

    서술 전용이며 점수·판정에 관여하지 않는다. scenes=본인이 자기 일로 확인할 생활 장면,
    mechanism=성립 조건에서 참인 원리 한 줄(일반 규칙이 서지 않으면 비운다), how_to_treat=주변
    사람이 대하는 법, tease=놀림 소재 한 줄(판정·조언 아님 — 말투는 페르소나가 입힌다).
    """

    scenes: list[Annotated[str, Field(min_length=15)]] | None = Field(
        default=None, min_length=1, max_length=3,
    )
    mechanism: str | None = Field(default=None, min_length=15)
    how_to_treat: str | None = Field(default=None, alias="howToTreat", min_length=15)
    tease: str | None = Field(default=None, min_length=10)


class IljuWealthClaim(_AliasModel):
    """일주 문장 1개의 재물 주장 태그 (ilju.json 1.1.0 — 2026-10-13)."""

    field: Literal["imagery", "narrative", "traits.light", "traits.shadow"]
    # 원문 그대로 — imagery·traits 는 전문 일치, narrative 는 문장 포함.
    text: str = Field(min_length=4)
    type: IljuWealthClaimType
    ability_kind: IljuAbilityKind | None = None
    clauses: list[IljuClaimClause] = Field(default_factory=list)
    # 무관한 장점이 함께 빠지는 복합 문장 — 분리 감수 필요 표시(명리적 부정 판정이 아니다).
    split_review: bool = False


class IljuPatterns(_AliasModel):
    """일주 행동·생각 패턴(ilju.json 1.4.0, 2026-12-02) — 성향을 묻는 질문의 쉬운 설명 재료.

    crisis=급하거나 어수선할 때, group=무리 안에서, bond=가까운 사람에게. 성향에서 나온 행동만 적고
    특정 작품·세계관의 상황 예시는 싣지 않는다.
    """

    crisis: str = Field(min_length=12)
    group: str = Field(min_length=12)
    bond: str = Field(min_length=12)


class IljuDailyPatterns(_AliasModel):
    """일주 상황별 표시용 줄(ilju.json 1.7.0, 2026-12-16, docs/17 §51) — 오늘의 운세 카드 '더 보기'.

    crisis=급할 때, group=무리 안에서, bond=가까운 사람에게. `patterns`(평서체, 채팅·리포트 재료)와
    같은 갈래의 해요체 문장이되 그대로 옮긴 것은 아니다 — 카드에 함께 보이는 성향 세 문장과 같은
    말이 되는 칸은 그 일주의 다른 행동으로 바꿔 적었다.
    """

    crisis: str = Field(min_length=12)
    group: str = Field(min_length=12)
    bond: str = Field(min_length=12)


class IljuItem(_SceneVocabMixin):
    """60갑자 일주 해석 항목 (interpretations/ilju.json).

    장면 칸(scenes·howToTreat·tease — 1.2.0, 2026-11-30)은 서술 전용이며 narrative·traits 와 별개다.
    표시용 줄(dailyScenes·dailyHowToTreat — 1.3.0, 2026-12-01)은 오늘의 운세 카드에 그대로 보이는
    해요체 문장이다(docs/17 §41). 채팅·리포트 프롬프트는 평서체 칸(scenes·howToTreat)을 쓴다.
    1.6.0(2026-12-14, docs/17 §50)부터 dailyScenes 는 장면 세 줄을 옮긴 것이 아니라 **혼자 읽히는 두
    문장**이다 — 카드가 한 줄씩 떼어 보여 주므로 앞 문장에 기대는 머리말('겉으로는'·'그래서')로
    시작하지 않는다. 첫 문장 = 속과 겉을 한 문장에, 둘째 문장 = 둘이 맞물린 결과.
    1.7.0(2026-12-16, docs/17 §51)부터 dailyScenes 는 **그 일주만의 성향 세 문장**이다 — 첫 문장은
    원문이 그 일주를 직접 말한 판단이고, 천간 뜻·지지 방식을 조합한 절(같은 일간·일지의 다른 일주와
    겹친다)은 쓰지 않는다. 카드는 이 세 문장을 날짜와 무관하게 늘 보여 준다. dailyPatterns 는 상황별
    표시용 줄, dailyTeases 는 카드에 싣는 놀림 줄(tease·말맛 사전 `ilju:` 줄 가운데 고른 것)이다.
    """

    ganji: str = Field(min_length=2, max_length=2)
    animal: IljuAnimal
    imagery: str = Field(min_length=10)
    narrative: str = Field(min_length=100)
    traits: IljuTraits
    spouse_palace_note: str = Field(min_length=10)
    computed: IljuComputed
    basis: str = Field(min_length=10)
    wealth_claims: list[IljuWealthClaim] = Field(default_factory=list)
    daily_scenes: list[Annotated[str, Field(min_length=15)]] | None = Field(
        default=None, alias="dailyScenes", min_length=1, max_length=3,
    )
    daily_how_to_treat: str | None = Field(default=None, alias="dailyHowToTreat", min_length=15)
    patterns: IljuPatterns | None = None
    daily_patterns: IljuDailyPatterns | None = Field(default=None, alias="dailyPatterns")
    daily_teases: list[Annotated[str, Field(min_length=8)]] | None = Field(
        default=None, alias="dailyTeases", min_length=1, max_length=3,
    )
    reviewed: bool


class TenGodTextItem(_SceneVocabMixin):
    """십성 해석 항목 (interpretations/ten_gods_text.json) — 일간 중심·상황 의존."""

    ten_god: str = Field(alias="tenGod")
    group: str
    core: str
    metaphor: str
    natal: str
    excess: str
    absence: str
    incoming: str
    as_yongsin: str = Field(alias="asYongsin")
    as_gisin: str = Field(alias="asGisin")
    basis: str
    reviewed: bool


class TwelveStageTextItem(_AliasModel):
    """십이운성 해석 항목 (interpretations/twelve_stages_text.json)."""

    stage: str
    hanja: str
    core: str
    metaphor: str
    natal: str
    incoming: str
    basis: str
    reviewed: bool
    # 궁위별 원국 서사(2026-10-15, 외부 교재 4장 번역) — year/month/day/hour 4칸 필수.
    natal_by_palace: dict[str, str]


class RelationTextItem(_SceneVocabMixin):
    """관계 해석 항목 (interpretations/relations_text.json) — relations.json id와 1:1.

    role=auxiliary는 보조 자료 — 단독으로 결론을 단정할 수 없다(암합·신살,
    2026-06-12 사용자 확정).
    """

    id: str
    name: str
    type: str
    role: Literal["core", "auxiliary"]
    meaning: str
    natal: str
    # 원국 성향 한 문장(충 성향, 2026-10-27) — natal 은 첫 문장만 렌더되므로 별도 필드. 질환어는
    # '참고용 경향 — 의학적 판단 아님' 표기와 함께만 싣는다(데굴님 결정).
    natal_trait: str = Field("", alias="natalTrait")
    from_luck: str = Field(alias="fromLuck")
    basis: str
    reviewed: bool


class SinsalByPosition(_AliasModel):
    """신살 위치별 발현(궁성론, 2026-06-12 사용자 확정) — 같은 신살도 자리에 따라 시기·
    대상·작용이 갈린다. social=년·월(사회·대외·조상/부모·초중년), personal=일·시(개인·
    가정·나/배우자/자녀·내면·중말년). 보조 자료 — 단독 결론 금지 원칙은 그대로.
    """

    social: str = Field(min_length=10)
    personal: str = Field(min_length=10)


class SinsalTextItem(_SceneVocabMixin):
    """신살 해석 항목 (interpretations/sinsal_text.json) — 전 항목 보조 자료 강제.

    flip_side 의무(2026-06-12 사용자 확정): 길신의 그림자(예: 천을귀인 과다=나태)와
    흉성·주의 신살의 빛(예: 고신살=일 몰두형 성공·자발적 만혼)을 함께 서술한다.
    by_position(선택): 위치 발현이 통설로 뚜렷한 신살에만 저작(궁성론). 미저작 신살은
    공통 궁성 축(年月=사회 / 日時=개인)으로 해석한다.
    """

    name: str
    polarity: Literal["길신", "흉성", "중립", "주의"]
    meaning: str
    manifestation: str
    flip_side: str = Field(alias="flipSide", min_length=20)  # 양면 해석 의무
    caution: str
    role: Literal["auxiliary"]  # 신살은 보조 — 단독 결론 금지(2026-06-12 사용자 확정)
    basis: str
    reviewed: bool
    by_position: SinsalByPosition | None = Field(default=None, alias="byPosition")
    # from_luck(선택, 2026-06-12 사용자 확정): 운(대운·세운 등)에서 도래 시 현실 징후 —
    # 원국 보유(체질)와 달리 그 시기에 '사건'으로 터진다. 미저작 신살은 manifestation 폴백.
    from_luck: str | None = Field(default=None, alias="fromLuck")
    # by_branch·advice(선택, 2026-10-29 역마살 강의): 성립한 신살 글자별 결과 조언 1줄. 역마살만
    # 저작 — 성립(상대 12신살) 글자에만 붙고 이동지(寅申巳亥 보유) 표지에는 쓰지 않는다.
    by_branch: dict[Literal[
        "子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥",
    ], str] | None = Field(default=None, alias="byBranch")
    advice: str | None = None
    # 장면 어휘 필드(scenes·mechanism·howToTreat·tease)는 `_SceneVocabMixin` 에서 온다.


class StemTextItem(_SceneVocabMixin):
    """천간 물상 항목 (interpretations/stems_branches_text.json)."""

    char: str = Field(min_length=1, max_length=1)
    element: str
    yin_yang: str = Field(alias="yinYang")
    imagery: str
    keywords: list[str] = Field(min_length=1)
    narrative: str
    reviewed: bool


class BranchTextItem(_SceneVocabMixin):
    """지지 물상 항목 (interpretations/stems_branches_text.json)."""

    char: str = Field(min_length=1, max_length=1)
    element: str
    yin_yang: str = Field(alias="yinYang")
    zodiac: str
    imagery: str
    keywords: list[str] = Field(min_length=1)
    reviewed: bool
    # 1.2.0(2026-11-30) — 그 지지가 뜻을 세상에 내놓는 방식 한 구절("…(으)로 편다"에 들어갈 부사구).
    mode: str | None = Field(default=None, min_length=4, max_length=40)


class FavorabilityTextItem(_AliasModel):
    """용희기구한 역할 해석 항목 (interpretations/favorability_text.json).

    reversal(반전 조건) 의무 — 길흉이 고정이 아니라 생극제화로 반전됨을 담는다
    (구신·기신도 조건부로 사주를 돕는다, 2026-06-12 사용자 확정).
    """

    role: Literal["용신", "희신", "기신", "구신", "한신"]
    core: str
    manifestation: str
    reversal: str = Field(min_length=10)
    # 그 역할 운의 다른 얼굴(2026-10-27) — 용신 운의 정리·조기 발견, 기신 운의 생활 리듬 신호.
    # 사건 미화·결과 단정 금지(정리 뒤 결과는 이후 운이 정한다). 없으면 빈 문자열.
    other_face: str = Field("", alias="otherFace")
    basis: str
    reviewed: bool


class TerminologyItem(_AliasModel):
    """명리 용어 항목 (terminology.json — docs/08 B12 용어 질문 대응)."""

    term: str
    hanja: str | None = None
    definition: str
    reviewed: bool


class InterpretationTemplateItem(_AliasModel):
    """이벤트×극성 해석 템플릿 항목 (templates/interpretation.json)."""

    event: str  # EventKey 또는 'generic'(폴백)
    polarity: str
    template: str
    reviewed: bool


class ProhibitedStyleItem(_AliasModel):
    """금기 표현 항목 (templates/prohibited_styles.json)."""

    pattern: str
    category: str  # 단정/승부단정/공포조장/의료단정/정책거부
    replacement_hint: str = Field(alias="replacementHint")
    reviewed: bool


class IljuFile(_AliasModel):
    version: str
    note: str | None = None
    items: list[IljuItem] = Field(min_length=60, max_length=60)


class DohwaTypeText(_AliasModel):
    """도화 유형 해석 1건 (interpretations/dohwa_text.json — 2026-10-13)."""

    key: Literal["sajeong", "jin", "wolldam", "naked"]
    name: str
    condition: str
    feature: str
    basis: str = Field(min_length=10)
    reviewed: bool


class DohwaComboText(_AliasModel):
    """도화 × 십성군 조합 해석 1건 — 도화 성립 지지 본기의 십성(일간 기준)."""

    group: Literal["비겁", "식상", "재성", "관성", "인성"]
    label: str
    ten_gods: list[str] = Field(alias="tenGods", min_length=2, max_length=2)
    core: str
    manifestation: str
    basis: str = Field(min_length=10)
    reviewed: bool


class DohwaTextFile(_AliasModel):
    """도화 유형·십성 조합 해석 사전 — 기본으로 풀이에 연결한다.

    reviewed 는 검토 상태 기록용이며 노출 조건이 아니다(검수는 실제 사용 결과로 판단, 2026-10-13).
    """

    version: str
    note: str | None = None
    types: list[DohwaTypeText] = Field(min_length=4, max_length=4)
    combos: list[DohwaComboText] = Field(min_length=5, max_length=5)
    # 1.2.0(2026-11-28) — 도화가 성립하지 않는 명식에 붙이는 한 줄("없다=끄는 힘이 없다"가 아님).
    absent_note: str | None = Field(default=None, alias="absentNote", min_length=15)


class PeerMobilityTextItem(_AliasModel):
    """운 간여지동·비겁 용신 이동 해석 문구 1건 (transit_peer_mobility_text.json)."""

    id: Literal["same_pillar", "peer_yongsin_mobility", "peer_gisin_mobility", "weak_inflow"]
    condition: str
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class PeerMobilityTextFile(_AliasModel):
    """운 간여지동·비겁 용신/기신 이동 문구 사전 — 네 항목 정확 커버리지(2026-10-14, 기신 대칭
    2026-10-15)."""

    version: str
    note: str | None = None
    items: list[PeerMobilityTextItem] = Field(min_length=4, max_length=4)


class MobilityFlowTextItem(_AliasModel):
    """이동 뒤 흐름 문구 1칸(시드 역할 × 이후 흐름) — mobility_flow_text.json(2026-10-16)."""

    id: str
    role: Literal["용신", "기신"]
    verdict: Literal["positive", "negative", "mixed"]
    text: str = Field(min_length=20)
    reviewed: bool


class MobilityFlowTextFile(_AliasModel):
    """이동 뒤 흐름 문구 사전 — 2역할 × 3판정 = 6칸 정확 커버리지, 가중·임계·지평 포함."""

    version: str
    note: str | None = None
    role_weights: dict[str, float]
    thresholds: dict[str, float]
    horizon: dict[str, int]
    verdict_ko: dict[str, str]
    items: list[MobilityFlowTextItem] = Field(min_length=6, max_length=6)


class PatternTransitTextItem(_AliasModel):
    """운 적용 구조 상태 문구 1칸(유형 × 상태) — pattern_transit_text.json(F8-P1, 2026-10-17)."""

    type: Literal["T1", "T2", "T3", "T4", "T5"]
    status: Literal["new", "strengthened", "weakened", "resolved", "unchanged"]
    label: str = Field(min_length=2)
    text: str = Field(min_length=10)


class PatternTransitTextFile(_AliasModel):
    """운 적용 구조 상태 문구 사전 — 5유형 × 5상태 = 25칸 정확 커버리지 + 층 이름 + 플래그 문구."""

    version: str
    note: str | None = None
    layer_ko: dict[str, str]
    #: 층별 상태 이름 덮어쓰기(2026-12-29) — 세운·월운 층의 new·resolved 를 '발동'·'차단'으로
    #: 적는다.
    layer_label: dict[str, dict[str, str]] = Field(default_factory=dict)
    #: 세운·월운 층의 문장 덮어쓰기(유형 → 상태 → 문장, 2026-12-29) — 대운 층 문장이 '새로
    #: 성립'으로 적는 칸을 그 기간에 한한 작동으로 적는다. 없는 칸은 `items` 의 문장을 그대로 쓴다.
    lower_layer_text: dict[str, dict[str, str]] = Field(default_factory=dict)
    flag_text: dict[str, str]
    items: list[PatternTransitTextItem] = Field(min_length=25, max_length=25)


class RoleEventTextItem(_AliasModel):
    """역할별 사건 전환 해석 문구 1건 (transit_role_event_text.json, 2026-10-16)."""

    id: Literal[
        "shangguan_yongsin", "qisha_yongsin", "pianyin_yongsin",
        "zhengguan_gisin", "zhengyin_gisin", "shishen_gisin",
    ]
    ten_god: Literal["상관", "편관", "편인", "정관", "정인", "식신"]
    role: Literal["용신", "기신"]
    condition: str
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class RoleEventTextFile(_AliasModel):
    """역할별 사건 전환 문구 사전 — 6항목 정확 커버리지(사흉신 용신 3 + 사길신 기신 3)."""

    version: str
    note: str | None = None
    items: list[RoleEventTextItem] = Field(min_length=6, max_length=6)


class CareerExitTextItem(_AliasModel):
    """외부 강의 「직장을 그만두거나 이직해야 할 때」 번역 문구 1건 (career_exit_lecture_text.json,
    2026-10-29)."""

    id: Literal[
        "natal_officer_luck_output", "natal_output_luck_officer", "resource_rescue",
        "peer_neutral_mobility", "pianyin_leave", "pianyin_leave_female",
        "pianyin_dosik_single", "pianyin_dosik_ample", "siksin_immersion",
    ]
    condition: str
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class CareerExitTextFile(_AliasModel):
    """강의 번역 문구 사전 — 6항목 정확 커버리지(환경형·자기형·정인 완화·겁재 역할 무관·편인 휴직·
    여성 분기)."""

    version: str
    note: str | None = None
    items: list[CareerExitTextItem] = Field(min_length=9, max_length=9)


class LoveSeparationTextItem(_AliasModel):
    """외부 강의 「남녀의 이별운」 번역 문구 1건 (love_separation_lecture_text.json, 2026-10-29)."""

    id: Literal[
        "officer_output", "palace_jiecai", "resource_inflow", "zhengcai_peer",
        "no_resource_classification", "weak_resource_classification",
    ]
    condition: str
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class LoveSeparationTextFile(_AliasModel):
    """이별운 강의 문구 사전 — 6항목 정확 커버리지(운 4 + 원국 분류 해설 2)."""

    version: str
    note: str | None = None
    items: list[LoveSeparationTextItem] = Field(min_length=6, max_length=6)


class MaritalCounselTextItem(_AliasModel):
    """부부·이혼 상담 영상 대조 문구 1건 (marital_counsel_text.json, 2026-12-18)."""

    id: Literal[
        "female_officer_jiecai", "palace_clash_apart", "pair_daewoon_split",
        "pair_daewoon_split_long", "pair_daewoon_both_good", "pair_daewoon_both_bad",
        "pair_daewoon_shift", "pair_stem_hap",
        "palace_clash_month", "own_daewoon_turn_view", "dm_decide_slow", "dm_decide_fast",
        "pair_feed_gui_jia", "pair_feed_yi_bing", "pair_feed_ding_wu", "pair_feed_ji_geng",
        "pair_feed_xin_ren", "pair_feed_advice", "met_year_clear", "met_year_blur",
    ]
    condition: str
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class MaritalCounselTextFile(_AliasModel):
    """부부·이혼 상담 문구 사전 — 20항목 정확 커버리지.

    부부 운 결 3(관성×겁재·배우자궁 충 대운/세운·월운) + 본인 3(대운 전환 1·일간 실행 결 2) +
    두 사람 12(대운 방향 5·천간 합 1·일간 상생 다섯 쌍과 조언 6) + 만난 해 2. 태어난 계절은
    궁합 신호로 올려 사전에 없다(1.2.0).
    """

    version: str
    note: str | None = None
    items: list[MaritalCounselTextItem] = Field(min_length=20, max_length=20)


class PairCrossTextItem(_AliasModel):
    """두 사람 교차 작용표 문구 1건 (pair_cross_text.json, 2026-12-22)."""

    id: Literal[
        "stem_hap", "stem_clash", "stem_ctrl", "branch_six", "branch_clash", "branch_wonjin",
        "branch_gwimun", "branch_punish", "branch_break", "ctrl_balance_mutual",
        "ctrl_balance_one_sided", "trine_center_ja", "trine_center_o", "trine_center_myo",
        "trine_center_yu", "trine_felt_absent", "trine_felt_holder", "trine_one_side_complete",
        "trine_note", "samhyeong", "noble_cross", "same_count_none", "same_count_many",
    ]
    condition: str
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class PairCrossTextFile(_AliasModel):
    """두 사람 교차 작용표 문구 사전 — 23항목 정확 커버리지.

    작용 종류 9(천간합·천간충·천간극·육합·지지충·원진·귀문·형·파 — `CrossKind` 값과 같은 id) +
    극의 방향 균형 2 + 삼합 8(가운데 글자 4·체감 2·한쪽이 혼자 갖춤 1·공통 1) + 삼형 1 +
    천을귀인 교차 1 + 같은 자리 건수 2.
    """

    version: str
    note: str | None = None
    items: list[PairCrossTextItem] = Field(min_length=23, max_length=23)


class HealthElementSignItem(_AliasModel):
    """오행 과다·부족의 몸 신호·돌봄 문구 1건 (health_element_signs_text.json, 2026-12-18)."""

    id: Literal[
        "wood_excess", "wood_lack", "wood_care", "fire_excess", "fire_lack", "fire_care",
        "earth_excess", "earth_lack", "earth_care", "metal_excess", "metal_lack", "metal_care",
        "water_excess", "water_lack", "water_care",
    ]
    element: Literal["木", "火", "土", "金", "水"]
    kind: Literal["excess", "lack", "care"]
    condition: str
    text: str = Field(min_length=20)
    #: 돌봄 음식(care 전용) — 부족 오행에만 싣는다.
    foods: list[str] = Field(default_factory=list)
    #: 과다일 때도 쓰는 풀어 주는 습관(care 전용, 강의가 '조화·균형'으로 말한 木·火·土만).
    ease: str | None = None
    basis: str = Field(min_length=10)
    reviewed: bool


class HealthElementSignsFile(_AliasModel):
    """오행 상태별 몸의 신호 사전 — 오행 5 × (과다·부족·돌봄) 15항목 정확 커버리지."""

    version: str
    note: str | None = None
    items: list[HealthElementSignItem] = Field(min_length=15, max_length=15)


class ClashReliefTextItem(_AliasModel):
    """지지충 완화 글자 1건 (clash_relief_text.json, 2026-11-07 충 강의 대조) — 서술 전용.

    pair 의 target 글자를 glyph 가 묶거나(육합·방합) 살린다(상생). co_relation 은 그 글자가 형·해도
    함께 이룰 때의 병기 메모(2026-11-07 데굴님 결정: 단일 우위 논리가 없는 항목은 병기).
    """

    pair: str = Field(min_length=2, max_length=2)
    target: str = Field(min_length=1, max_length=1)
    glyph: str = Field(min_length=1, max_length=1)
    mechanism: Literal["육합", "방합", "상생"]
    text: str = Field(min_length=10)
    co_relation: str = Field("", alias="coRelation")


class ClashReliefTextFile(_AliasModel):
    """충 완화 글자 사전 — 12지지 각 1회 정확 커버리지(6쌍 × 2글자)."""

    version: str
    note: str | None = None
    principles: dict[str, str]
    items: list[ClashReliefTextItem] = Field(min_length=12, max_length=12)


#: wealth_lecture_text.json id 정확 커버리지(2026-10-29 재물 강의 3편).
WEALTH_LECTURE_TEXT_IDS: tuple[str, ...] = (
    "vessel_strong_firm",
    "vessel_strong_weak",
    "vessel_weak_firm",
    "vessel_weak_weak",
    "no_output_wealth_resource",
    "no_output_wealth_resource_officer",
    "complement_output_natal",
    "complement_wealth_natal",
    "satisfaction_big_low",
    "satisfaction_small_high",
    "satisfaction_big_high",
    "satisfaction_small_low",
    "peer_wealth_caution",
    "peer_wealth_caution_officer",
    "peer_wealth_caution_weak",
    "daewoon_wealth_ready",
    "daewoon_wealth_no_spoon",
    "natal_wealth_only",
    "natal_output_only",
    "natal_wealth_unseen",
    "bond_support",
    "output_blocked",
    "perspective",
)


class WealthLectureTextItem(_AliasModel):
    """외부 강의 재물 3편 번역 문구 1건 (wealth_lecture_text.json, 2026-10-29)."""

    id: str
    condition: str
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class WealthLectureTextFile(_AliasModel):
    """재물 강의 문구 사전 — 23항목 정확 커버리지(그릇·부재·보완·만족도·경계·대운·원국·관점)."""

    version: str
    note: str | None = None
    items: list[WealthLectureTextItem] = Field(min_length=23, max_length=23)


class WealthGrowthGodItem(_AliasModel):
    """재물을 키우는 행동 1건(십성 하나) — wealth_growth_text.json gods."""

    group: Literal["officer", "resource", "peer", "output"]
    short: str = Field(min_length=5, max_length=30)  # 운 도래 문장에 넣는 짧은 구
    action: str = Field(min_length=30)
    guard: str = Field(min_length=30)  # 그 십성군이 넘치거나 그 오행이 기신·구신일 때
    daily: str = Field(min_length=15)  # 오늘의 운세 화면 문장(해요체)


class WealthGrowthNatalText(_AliasModel):
    """정재를 길러 내는 글자의 원국 자리 문구 — 일지 / 그 밖의 자리 / 원국에 없음."""

    day: str = Field(min_length=20)
    other: str = Field(min_length=20)
    absent: str = Field(min_length=20)


class WealthGrowthArrivalText(_AliasModel):
    """정재를 길러 내는 글자의 운 도래 문구 — 층별 4종 + 부담 오행일 때 덧붙이는 문장."""

    daewoon: str = Field(min_length=20)
    year: str = Field(min_length=20)
    month: str = Field(min_length=20)
    day: str = Field(min_length=20)
    burden: str = Field(min_length=20)


class WealthGrowthTextFile(_AliasModel):
    """재물을 키우는 행동 층 문구 사전 (interpretations/wealth_growth_text.json, 2026-12-01).

    정재 천간의 장생지가 일간에게 갖는 십성(정관·정인·겁재·상관)별 행동 문장. 서술 전용이며
    어느 일간이 어느 십성인지는 엔진 상수로 계산한다(사전에 표를 두지 않는다).
    """

    version: str
    note: str | None = None
    principle: str = Field(min_length=30)
    gods: dict[str, WealthGrowthGodItem]
    natal: WealthGrowthNatalText
    arrival: WealthGrowthArrivalText
    reviewed: bool


class StageMotionStageItem(_AliasModel):
    """12운성 한 단계의 높이·쪽 — stage_motion_text.json stages(2026-12-17)."""

    stage: str
    height: float = Field(ge=-1.0, le=1.0)
    side: Literal["out", "in"]


class StageMotionSideItem(_AliasModel):
    """쪽(밖·안) 한 건 — 라벨과 활동 방식 한 줄."""

    label: str = Field(min_length=2)
    text: str = Field(min_length=5)


class StageMotionTextFile(_AliasModel):
    """대운 활동 방향 사전 (interpretations/stage_motion_text.json, 2026-12-17) — 서술·그래프 전용.

    일간 기준 12운성을 활동 방식의 축으로 읽는다(좋고 나쁨이 아니다). 높이는 데굴님 제공 그림에서
    읽은 값이고 코드는 고르기만 한다. 규격 = doc/v2_2/TWELVE_STAGE_MOTION.md.
    """

    version: str
    note: str | None = None
    reviewed: bool
    stages: list[StageMotionStageItem] = Field(min_length=12, max_length=12)
    sides: dict[str, StageMotionSideItem]
    quadrants: dict[str, str]
    shifts: dict[str, str]
    block_header: str = Field(alias="blockHeader", min_length=20)
    graph_header: str = Field(alias="graphHeader", min_length=20)


class LuckPhaseLifeStageItem(_AliasModel):
    """대운과 나이대 1건 — luck_phase_text.json daewoonLifeStage.items.

    age_from 이 없으면 첫 대운의 시작 나이를 쓴다(공부할 나이).
    """

    id: Literal["study", "study_outside", "job", "child"]
    group: Literal["인성", "관성", "식상"]
    #: 같은 문장을 쓰는 다른 십성군(2026-12-19 — 공부할 나이의 식상·재성·비겁 대운).
    extra_groups: list[Literal["재성", "비겁"]] = Field(default_factory=list, alias="extraGroups")
    #: 대운에 이 십성군이 함께 있으면 줄을 내지 않는다(공부 밖 줄 × 인성 대운).
    unless_group: Literal["인성"] | None = Field(default=None, alias="unlessGroup")
    age_from: int | None = Field(default=None, alias="ageFrom", ge=0, le=100)
    age_to: int = Field(alias="ageTo", ge=1, le=100)
    label: str = Field(min_length=5)
    text: str = Field(min_length=20)
    text_absent: str | None = Field(default=None, alias="textAbsent", min_length=20)
    basis: str = Field(min_length=10)


class LuckPhaseLifeStage(_AliasModel):
    """대운과 나이대 묶음 — 머리말·겹침 하한(년)·4항목(공부 밖 대운 2026-12-19 추가)."""

    header: str = Field(min_length=20)
    min_overlap_years: int = Field(alias="minOverlapYears", ge=1, le=10)
    items: list[LuckPhaseLifeStageItem] = Field(min_length=4, max_length=4)


class LuckPhaseStemShiftPair(_AliasModel):
    """세운 천간이 넘어가는 해 1쌍 — enter=넘어온 첫 해, ahead=넘어가기 전 해."""

    from_group: str = Field(alias="from")
    to_group: str = Field(alias="to")
    enter: str = Field(min_length=20)
    ahead: str = Field(min_length=20)
    basis: str = Field(min_length=10)


class LuckPhaseStemShift(_AliasModel):
    """세운 천간이 넘어가는 해 묶음 — 틀 2종 + 쌍."""

    enter: str = Field(min_length=20)
    ahead: str = Field(min_length=20)
    pairs: list[LuckPhaseStemShiftPair] = Field(min_length=1, max_length=5)


class LuckPhaseTextFile(_AliasModel):
    """운의 단계 문구 사전 (interpretations/luck_phase_text.json, 2026-12-02) — 서술 전용.

    ①대운과 나이대(공부·일자리·아이 기르기 × 인성·관성·식상 대운) ②세운 천간이 넘어가는 해.
    나이 구간은 데굴님 지정 값이며 코드는 겹침만 판정한다.
    """

    version: str
    note: str | None = None
    reviewed: bool
    daewoon_life_stage: LuckPhaseLifeStage = Field(alias="daewoonLifeStage")
    year_stem_shift: LuckPhaseStemShift = Field(alias="yearStemShift")


#: hidden_latent_text.json id 정확 커버리지(2026-11-10 지장간 잠복 십성 발현 층).
HIDDEN_LATENT_TEXT_IDS: tuple[str, ...] = (
    "group_wealth",
    "group_resource",
    "group_officer",
    "group_output",
    "group_peer",
    "group_partner",
    "grade_clear",
    "grade_emerge",
    "grade_stir",
    "caution",
)


class HiddenLatentTextItem(_AliasModel):
    """지장간 잠복 십성 발현 문구 1건 (hidden_latent_text.json, 2026-11-10) — 서술 전용."""

    id: str
    condition: str
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class HiddenLatentTextFile(_AliasModel):
    """잠복 십성 발현 문구 사전 — 10항목 정확 커버리지(십성군 5·배우자성·등급 3·주의)."""

    version: str
    note: str | None = None
    items: list[HiddenLatentTextItem] = Field(min_length=10, max_length=10)


#: marriage_decision_text.json id 정확 커버리지(2026-12-29 결혼 결정 안정 창) — 엔진
#: `marriage_decision_window.MARRIAGE_DECISION_TEXT_IDS` 와 같다(단위 테스트가 대조한다).
MARRIAGE_DECISION_TEXT_IDS: tuple[str, ...] = (
    "header", "pair_water_fire", "pair_wood_metal", "pair_earth", "struck",
    "grade_overlap", "grade_sewoon", "grade_daewoon", "grade_none", "cand_overlap",
    "advice_after", "advice_rush", "advice_virtue", "rule", "reason",
    "pair_header", "pair_one", "pair_both", "pair_none", "pair_rule", "daewoon_tag",
)


class MarriageDecisionTextItem(_AliasModel):
    """결혼 결정 안정 창 문구 1건 (marriage_decision_text.json, 2026-12-29) — 서술 전용."""

    id: str
    condition: str = Field(min_length=4)
    text: str = Field(min_length=10)
    basis: str = Field(min_length=10)


class MarriageDecisionTextFile(_AliasModel):
    """결혼 결정 안정 창 문구 사전 — id 21종 정확 커버리지(머리말·충의 결 3·방향·등급 4·후보 대조·
    함께 전할 말 3·사용 규칙·지시문 근거·두 사람 5·대운표 꼬리)."""

    version: str
    note: str | None = None
    reviewed: bool
    items: list[MarriageDecisionTextItem] = Field(min_length=21, max_length=21)


#: storage_gate_text.json id 정확 커버리지(2026-11-13 창고 입고·개고 서술층).
STORAGE_GATE_TEXT_IDS: tuple[str, ...] = (
    "header", "rule", "open_good", "open_bad", "open_neutral",
    "enter_strong_good", "enter_strong_bad", "enter_strong_neutral",
    "enter_weak_good", "enter_weak_bad", "enter_weak_neutral",
    "enter_mid_good", "enter_mid_bad", "enter_mid_neutral",
    "bound", "tougan", "none",
    "layer_daewoon", "layer_year", "layer_month", "class_natal", "class_luck",
)


class StorageGateTextItem(_AliasModel):
    """창고(입고·개고) 서술 문구 1건 (storage_gate_text.json, 2026-11-13) — 서술 전용."""

    id: str
    condition: str
    text: str = Field(min_length=8)
    basis: str = Field(min_length=10)
    reviewed: bool


class StorageGateTextFile(_AliasModel):
    """창고(입고·개고) 문구 사전 — 22항목 정확 커버리지(개고 3·입고 9·읽는 법 5·기타 5)."""

    version: str
    note: str | None = None
    items: list[StorageGateTextItem] = Field(min_length=22, max_length=22)


#: wealth_storage_text.json id 정확 커버리지(2026-12-10 재물 창고 서술층).
WEALTH_STORAGE_TEXT_IDS: tuple[str, ...] = (
    "header", "rule",
    "grade_full", "grade_base", "grade_store_only", "grade_stem_only",
    "grade_earth_full", "grade_earth_base", "role_good", "role_bad",
    "act_open_clash", "act_open_punish", "act_bound", "act_reveal_clash", "act_reveal_punish",
    "act_enter", "act_arrive_open", "act_tougan", "act_peak_daewoon",
    "cost_clash", "cost_punish", "cost_break", "cost_enter", "cost_earth", "cost_misuse",
    "span_harvest", "span_note", "caution_wealth_feeds_killing", "shift_resource",
    "daily_open_clash", "daily_reveal_clash", "daily_enter", "daily_open_punish",
    "daily_reveal_punish", "daily_earth",
)
#: 오늘의 운세 조건 줄(daily_*)에 들어 있어야 하는 자리표.
WEALTH_STORAGE_DAILY_SLOTS: dict[str, tuple[str, ...]] = {
    "daily_open_clash": ("{this}", "{stems}", "{branch}"),
    "daily_reveal_clash": ("{this}", "{stems}", "{branch}"),
    "daily_open_punish": ("{this}", "{stems}", "{branch}"),
    "daily_reveal_punish": ("{this}", "{stems}", "{branch}"),
    "daily_enter": ("{this}", "{stems}"),
    "daily_earth": ("{this}", "{stems}"),
}


class WealthStorageTextFile(_AliasModel):
    """재물 창고 문구 사전 (interpretations/wealth_storage_text.json, 2026-12-10) — 서술 전용.

    항목 형식은 창고(입고·개고) 사전과 같다. id 집합의 정확 커버리지는 lint 가 본다.
    """

    version: str
    note: str | None = None
    items: list[StorageGateTextItem] = Field(min_length=1)


#: windfall_condition_text.json id 정확 커버리지(2026-12-20 횡재 조건 대조 서술층).
WINDFALL_CONDITION_TEXT_IDS: tuple[str, ...] = (
    "header", "rule",
    "body_strong", "body_weak", "body_neutral",
    "pj_surface", "pj_hidden", "pj_jeongjae_only", "pj_none", "role_good", "role_bad",
    "pi_surface", "pi_hidden", "pi_none_jeongin", "pi_none", "natal_clash",
    "dw_support_both", "dw_support_stem", "dw_support_branch", "dw_support_none", "dw_next",
    "inflow_pyeonjae", "inflow_siksin", "trigger_trine", "trigger_resource_hap",
    "caution", "caution_earth",
    # 달별 대조(2026-12-20 실답 교정 — 달을 묻는 횡재 질문)
    "month_header", "month_rule", "month_support_both", "month_support_stem",
    "month_support_branch", "month_inflow_bad", "month_stem_bad", "month_pick_none",
    # 세운 받침(2026-12-31 보수 — 받침 표기가 대운·달에는 있고 세운 줄에만 없었다)
    "yr_support_both",
    # 12신살 관점의 로또 풀이(2026-12-24 데굴님 제공 풀이 — 일지 기준 천살 대운·반안살 방향·망신 달)
    "sinsal_header", "sinsal_rule", "sinsal_in", "sinsal_ahead", "sinsal_direction",
    "sinsal_month", "sinsal_month_outside", "sinsal_daily_month",
)
#: 지시문 항목 — '확정이 아니다'·'안 된다고 말하지 말 것'처럼 부정문으로 쓰므로 금지 어휘 검사 제외.
_WINDFALL_CONDITION_RULE_IDS: frozenset[str] = frozenset({"rule", "month_rule", "sinsal_rule"})
#: 오늘의 운세 조건 줄(sinsal_daily_month)이 가져야 하는 자리표.
_WINDFALL_SINSAL_DAILY_SLOTS: tuple[str, ...] = ("{iljus}", "{daewoon}", "{direction}")


class WindfallConditionTextFile(_AliasModel):
    """횡재 조건 대조 문구 사전 (windfall_condition_text.json, 2026-12-20) — 서술 전용.

    항목 형식은 창고(입고·개고) 사전과 같다. id 집합의 정확 커버리지는 lint 가 본다.
    """

    version: str
    note: str | None = None
    items: list[StorageGateTextItem] = Field(min_length=1)


#: year_sinsal_text.json 기준 자리 id 정확 커버리지(2026-11-21 세운 12신살 결 층).
YEAR_SINSAL_SCOPE_IDS: tuple[str, ...] = ("year", "day", "both")


class YearSinsalScope(_AliasModel):
    """세운 12신살 기준 자리 읽는 법 1건 (year_sinsal_text.json `scopes`)."""

    id: Literal["year", "day", "both"]
    label: str = Field(min_length=6)
    text: str = Field(min_length=15)
    basis: str = Field(min_length=10)
    reviewed: bool


class YearSinsalTextItem(_AliasModel):
    """세운 12신살 결 문구 1건 (year_sinsal_text.json `items`) — 서술 전용.

    core=그 해의 결 한 문장, scenes=일상 장면(가능성 어미), stance=권하는 태도,
    contrast=다른 살과의 대비(선택), cycle=삼합 주기 서술(선택, 엔진이 연도를 붙인다),
    who=바깥 주체 읽는 법(선택, 엔진이 십성·귀인 사실을 붙인다).
    """

    name: str
    core: str = Field(min_length=20)
    scenes: list[str] = Field(min_length=2, max_length=6)
    stance: str = Field(min_length=20)
    contrast: str | None = None
    cycle: str | None = None
    who: str | None = None
    basis: str = Field(min_length=10)
    reviewed: bool


class YearSinsalTextFile(_AliasModel):
    """세운 12신살 결 층 사전 — 기준 자리 3종 + 12신살 문구(1~12건, 이름 중복 금지)."""

    version: str
    note: str | None = None
    scopes: list[YearSinsalScope] = Field(min_length=3, max_length=3)
    items: list[YearSinsalTextItem] = Field(min_length=1, max_length=12)


#: exam_stage_traits.json id → 십성군 정확 커버리지(2026-11-11 합격 준비 성향 서술층).
EXAM_STAGE_TRAIT_GROUPS: dict[str, str] = {
    "output_many": "식상", "output_many_steady": "식상", "wealth_many": "재성",
    "resource_many": "인성", "wealth_absent": "재성",
}


class ExamStageTraitItem(_AliasModel):
    """합격 준비 성향 문구 1건 (exam_stage_traits.json, 2026-11-11) — 서술 전용."""

    id: str
    group: str
    condition: str
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class ExamStageTraitsFile(_AliasModel):
    """합격 준비 성향 사전 — 식상 다자 2(식신 앞섬·그 밖)·재성 다자·인성 다자·재성 없음 5항목 정확
    커버리지(인성 2026-11-20, 식신 앞섬·재성 없음 2026-12-01 추가)."""

    version: str
    note: str | None = None
    items: list[ExamStageTraitItem] = Field(min_length=5, max_length=5)


#: exam_form_lens.json id 정확 커버리지(2026-12-05 합격 형태 층) — 블록에 싣는 순서이기도 하다.
EXAM_FORM_LENS_IDS: tuple[str, ...] = (
    "officer_seal_jeong", "officer_seal_pyeon", "output_wealth", "stage_gwandae",
    "stage_strong", "noble_cheoneul", "natal_insashin",
    "natal_seal_hurt", "natal_killseal_food", "root_weak",
)


class ExamFormLensItem(_AliasModel):
    """합격 형태 문구 1건 (exam_form_lens.json, 2026-12-05) — 서술 전용."""

    id: str
    condition: str = Field(min_length=10)
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class ExamFormLensFile(_AliasModel):
    """합격 형태 사전 — 세운 한 기둥의 십성 쌍 3·관대지·건록/제왕/장생·천을귀인·일지 寅巳申·원국
    글자와 세운 글자의 만남 2·일간 뿌리 덧말, 10항목 정확 커버리지(건록/제왕/장생·寅巳申·원국 만남·
    뿌리 덧말 2026-12-19 추가)."""

    version: str
    note: str | None = None
    items: list[ExamFormLensItem] = Field(min_length=10, max_length=10)


#: exam_caution_lens.json id 정확 커버리지(2026-12-19 시험운 주의 신호 층) — 블록에 싣는 순서다.
EXAM_CAUTION_LENS_IDS: tuple[str, ...] = ("scatter_gods", "stage_low", "branch_hit")


class ExamCautionLensItem(_AliasModel):
    """시험운 주의 신호 문구 1건 (exam_caution_lens.json, 2026-12-19) — 서술 전용."""

    id: str
    condition: str = Field(min_length=10)
    text: str = Field(min_length=20)
    text_byeong: str | None = Field(default=None, alias="textByeong", min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class ExamCautionLensFile(_AliasModel):
    """시험운 주의 신호 사전 — 세운 십성(상관·편재·비견)·12운성(목욕·병·절)·원국 지지와의 형·충·파
    3항목 정확 커버리지 + 공통 문장."""

    version: str
    note: str | None = None
    common: str = Field(min_length=20)
    items: list[ExamCautionLensItem] = Field(min_length=3, max_length=3)


#: study_structure.json id 정확 커버리지(2026-12-19 원국 공부 구조 층) — 블록에 싣는 순서다.
STUDY_STRUCTURE_IDS: tuple[str, ...] = (
    "month_seal_tougan", "month_seal_plain", "month_wealth_output", "month_peer",
    "year_seal", "year_weak",
)


class StudyStructureItem(_AliasModel):
    """원국 공부 구조 문구 1건 (study_structure.json, 2026-12-19) — 서술 전용."""

    id: str
    condition: str = Field(min_length=10)
    text: str = Field(min_length=20)
    text_byeong: str | None = Field(default=None, alias="textByeong", min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class StudyStructureFile(_AliasModel):
    """원국 공부 구조 사전 — 월지 4(인성 투간·인성 미투간·편재/상관·비견)·연주 2(인성·약한 자리)
    6항목 정확 커버리지."""

    version: str
    note: str | None = None
    items: list[StudyStructureItem] = Field(min_length=6, max_length=6)


#: real_estate_deal_lens.json id 정확 커버리지(2026-12-19 부동산 매매 결 층) — 사전 순서다.
REAL_ESTATE_DEAL_LENS_IDS: tuple[str, ...] = (
    "base_daewoon_seal", "base_sewoon_seal",
    "unit_seal", "unit_wealth", "unit_food", "unit_hurt", "unit_officer",
    "unit_peer_ok", "unit_peer_hold", "peer_excess", "seal_excess",
    "seal_role_good", "seal_role_bad",
    "palace_month", "palace_day", "palace_year", "palace_hour", "palace_hyeong",
    "wealth_clash", "seal_clash",
)


class RealEstateDealLensItem(_AliasModel):
    """부동산 매매 결 문구 1건 (real_estate_deal_lens.json, 2026-12-19) — 서술 전용."""

    id: str
    condition: str = Field(min_length=10)
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class RealEstateDealLensFile(_AliasModel):
    """부동산 매매 결 사전 — 바탕 2(인성 대운·인성 세운)·그 안에 드는 운 7·원국 쪽 4·원국 자리와의
    만남 5·충 2, 20항목 정확 커버리지 + 명의자 안내·읽는 법·섞임 안내 문장."""

    version: str
    note: str | None = None
    owner_note: str = Field(alias="ownerNote", min_length=20)
    reading_note: str = Field(alias="readingNote", min_length=20)
    mixed_note: str = Field(alias="mixedNote", min_length=20)
    items: list[RealEstateDealLensItem] = Field(min_length=20, max_length=20)


#: axis_arrival_lens.json 렌즈 키 정확 커버리지(2026-11-20 축 글자 도래 층).
AXIS_LENS_KEYS: tuple[str, ...] = (
    "position_seal", "business", "wealth", "children_female", "children_male",
)
_AxisGroup = Literal["peer", "output", "wealth", "officer", "resource"]


class AxisLensAxis(_AliasModel):
    """렌즈의 축 십성군 하나 (axis_arrival_lens.json)."""

    group: _AxisGroup
    label: str = Field(min_length=4)


class AxisLensTextItem(_AliasModel):
    """축 글자 도래 문구 1건 — id 는 `absent_arrive.<군>`·`bridge`·`decade.<군>`·`chain_move`·
    `chain_long`·`aspect.<군>.<stem|branch>`·`care.<군>`·`turn_care` 가운데 하나."""

    id: str
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class AxisLens(_AliasModel):
    """주제 렌즈 1건 — 축 십성군(1~2)과 문구."""

    key: str
    title: str = Field(min_length=2)
    intro: str = Field(min_length=20)
    axes: list[AxisLensAxis] = Field(min_length=1, max_length=2)
    chain_patterns: list[str] = Field(default_factory=list, alias="chainPatterns")
    bridge_excess: _AxisGroup | None = Field(default=None, alias="bridgeExcess")
    bridge_group: _AxisGroup | None = Field(default=None, alias="bridgeGroup")
    next_arrival: bool = Field(default=False, alias="nextArrival")
    items: list[AxisLensTextItem] = Field(min_length=1)


class AxisArrivalLensFile(_AliasModel):
    """축 글자 도래 층 사전 — 렌즈 5종 정확 커버리지(서술 전용)."""

    version: str
    note: str | None = None
    lenses: list[AxisLens] = Field(min_length=5, max_length=5)


class RelationshipTendencyTextItem(_AliasModel):
    """관계에서 나타나기 쉬운 결 문구 1건 (relationship_tendency_text.json, 2026-10-29)."""

    id: Literal[
        "header", "sanggwan_gyeongwan", "sanggwan_gyeongwan_weak", "officer_heavy_weak",
        "no_officer_male", "no_officer_female", "no_officer_output_strong",
    ]
    condition: str
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)
    reviewed: bool


class RelationshipTendencyTextFile(_AliasModel):
    """관계 결 사전 — 7항목 정확 커버리지·낙인 어휘 금지(lint)."""

    version: str
    note: str | None = None
    items: list[RelationshipTendencyTextItem] = Field(min_length=7, max_length=7)


class DaewoonTurnTextItem(_AliasModel):
    """교운 방향 조언 문구 1건 (daewoon_turn_text.json, 2026-10-29)."""

    id: Literal[
        "good_to_bad", "bad_to_good", "bad_to_good_signs", "other_to_good",
        "entering_good_first_scene", "entering_good_steps", "propose_first", "shift_year_note",
        "core_label", "extended_label",
    ]
    condition: str
    text: str = Field(min_length=5)
    basis: str = Field(min_length=10)
    reviewed: bool


class DaewoonTurnTextFile(_AliasModel):
    """교운 방향 사전 — 10항목 정확 커버리지·단정 어휘 금지(lint).

    2026-12-03 8차: bad_to_good 줄 뒤에 붙는 징조 문구 bad_to_good_signs 를 더해 5항목.
    2026-12-11 대운 변화 강의 대조: 맞는 대운으로 들어서는 교운 문구 4종과 전환이 드러나기 쉬운 해
    틀(shift_year_note)을 더해 10항목.
    """

    version: str
    note: str | None = None
    items: list[DaewoonTurnTextItem] = Field(min_length=10, max_length=10)


class YearlyEnvTenGodItem(_AliasModel):
    """세운 환경 십성 어휘 1건 (yearly_environment.json `tenGodEnv`).

    forward = 월간 기준 세운 글자의 십성(시절이 환경에 들여오는 것),
    reverse = 세운 천간 기준 월주 글자의 십성(환경이 시절에게 어떤 자리인가).
    """

    ten_god: str = Field(alias="tenGod")
    forward: str = Field(min_length=15)
    reverse: str = Field(min_length=15)


class YearlyEnvStageItem(_AliasModel):
    """세운 환경 12운성 상태 어휘 1건 (yearly_environment.json `stageEnv`)."""

    stage: str
    hanja: str
    text: str = Field(min_length=10)


class YearlyEnvironmentFile(_AliasModel):
    """세운 환경 사전 — 월주 상대 관점 번역층(2026-10-25 데굴님 승인, 별의당 강의).

    십성 10 × 양방향 + 12운성 12 + 관계 어휘 + 통근 4상태 + 합성 지시. 서술 전용(inert).
    """

    version: str
    note: str | None = None
    label: str = Field(min_length=2)
    narration: str = Field(min_length=5)
    ten_god_env: list[YearlyEnvTenGodItem] = Field(alias="tenGodEnv", min_length=10, max_length=10)
    stage_env: list[YearlyEnvStageItem] = Field(alias="stageEnv", min_length=12, max_length=12)
    relation_env: dict[str, str] = Field(alias="relationEnv")
    rooting_env: dict[str, str] = Field(alias="rootingEnv")
    synthesis: str = Field(min_length=30)
    reviewed: bool


class TenGodRelationFamily(_AliasModel):
    """가족 관계 항목 — 성별·특정 십성 조건(없으면 모두)."""

    label: str
    gender: Literal["male", "female"] | None = None
    ten_gods: list[str] = Field(default_factory=list, alias="tenGods")


class TenGodRelationItem(_AliasModel):
    """십성군 → 나와의 관계 대상 1건 (interpretations/ten_god_relations.json — 2026-10-13)."""

    group: Literal["비겁", "식상", "재성", "관성", "인성"]
    ten_gods: list[str] = Field(alias="tenGods", min_length=2, max_length=2)
    social: str
    social_note: dict[str, str] = Field(default_factory=dict, alias="socialNote")
    family: list[TenGodRelationFamily] = Field(default_factory=list)
    basis: str = Field(min_length=10)
    reviewed: bool


class TenGodRelationsFile(_AliasModel):
    """십성군 → 관계 대상 근거표. 사회적 관계는 직업·일반, 가족 관계는 가족·연애 질문에서만."""

    version: str
    note: str | None = None
    items: list[TenGodRelationItem] = Field(min_length=5, max_length=5)


class SinsalTextFile(_AliasModel):
    version: str
    note: str | None = None
    items: list[SinsalTextItem] = Field(min_length=20)


class LoveTypeItem(_AliasModel):
    """연애 유형 1건 (interpretations/love_types.json — 2026-10-25 강의 셀프 리딩 2탄 번역층)."""

    group: Literal["비겁", "식상", "재성", "관성", "인성"]
    ten_gods: list[str] = Field(alias="tenGods", min_length=2, max_length=2)
    meaning: str = Field(min_length=5)
    psychology: str = Field(min_length=20)
    wants: str = Field(min_length=5)
    approach: str = Field(min_length=20)
    caution: str = Field(min_length=10)
    absent: str = ""  # 해당 군 미투출 시 결(없으면 빈 문자열)
    # 사랑에 빠졌을 때 · 이별 후 미련(2026-10-27) — 자료에 없는 군은 빈 문자열(지어 채우지 않음).
    in_love: str = Field("", alias="inLove")
    lingering: str = ""
    basis: str = Field(min_length=10)
    reviewed: bool


class LoveTypesFile(_AliasModel):
    """연애 유형 5종 사전 — 판정은 saju_engines.love_type, 문구는 기본 노출(검수는 실답으로)."""

    version: str
    note: str | None = None
    items: list[LoveTypeItem] = Field(min_length=5, max_length=5)


class RepetitionStemItem(_AliasModel):
    """천간 반복 해석 후보 1건(interpretations/repetition_text.json, 2026-10-27)."""

    char: Literal["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]
    base: str = Field(min_length=4)
    excess: str = Field(min_length=4)
    reviewed: bool


class RepetitionBranchItem(_AliasModel):
    """지지 반복 해석 후보 1건."""

    char: Literal["子", "丑", "寅", "卯", "辰", "巳", "午", "未", "申", "酉", "戌", "亥"]
    base: str = Field(min_length=4)
    reviewed: bool


class RepetitionTenGodItem(_AliasModel):
    """십성 반복 해석 후보 1건(1.2.0, 2026-11-03) — 반복 글자의 일간 기준 십성(지지는 본기) 문구.

    글자(오행) 문구보다 먼저 쓰는 1차 결이다(데굴님 '십성 문구를 우선').
    """

    char: Literal["비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인"]
    base: str = Field(min_length=4)
    excess: str = Field(min_length=4)
    reviewed: bool


class SelfPunishmentItem(_AliasModel):
    """자형 1건 — 辰·午·酉·亥 만. activation 은 운 활성화 공통 결(가능성 서술, 2026-10-28)."""

    char: Literal["辰", "午", "酉", "亥"]
    center: str = Field(min_length=4)
    positive: str = Field(min_length=4)
    negative: str = Field(min_length=4)
    activation: str | None = Field(default=None, min_length=10)
    reviewed: bool


class RepetitionPalaceItem(_AliasModel):
    """자형 글자 × 원국 궁위별 가능성 영역 1건(2026-10-28) — 어느 기둥의 글자와 자형을 이루느냐."""

    char: Literal["辰", "午", "酉", "亥"]
    palace: Literal["year", "month", "day", "hour"]
    palace_ko: str = Field(alias="palace_ko", min_length=2)
    text: str = Field(min_length=10)
    reviewed: bool


class RepetitionTextFile(_AliasModel):
    """반복 구조 해석 사전 — 판정은 saju_engines.repetition_structure, 문구는 서술 전용."""

    version: str
    note: str | None = None
    principles: dict[str, str]
    # 십성 10종 — 글자 문구보다 먼저 읽는 1차 결(1.2.0).
    ten_gods: list[RepetitionTenGodItem] = Field(min_length=10, max_length=10)
    stems: list[RepetitionStemItem] = Field(min_length=10, max_length=10)
    branches: list[RepetitionBranchItem] = Field(min_length=12, max_length=12)
    self_punishment: list[SelfPunishmentItem] = Field(min_length=4, max_length=4)
    # 궁위별 가능성 영역(선택) — 감수 전 글자는 비워 두고 공통 문구로 폴백한다.
    palace: list[RepetitionPalaceItem] = Field(default_factory=list)


class TenGodGroupTraitItem(_SceneVocabMixin):
    """십성다자 성향 1건 (interpretations/ten_god_group_traits.json, 2026-10-27).

    같은 십성군이 많아도 두 갈래(face_a/face_b)로 상반되게 드러날 수 있어 둘을 함께 싣는다.
    """

    group: Literal["비겁", "식상", "재성", "관성", "인성"]
    face_a: str = Field(alias="faceA", min_length=5)
    face_b: str = Field(alias="faceB", min_length=5)
    trigger: str = Field(min_length=10)
    # 갈래 기울기 조건(1.1.0, 2026-11-03) — 나열한 십성군이 모두 표면(가시 글자) 0 이면
    # ① 쪽 경향 문구를 덧붙인다.
    lean_a_when_absent: list[Literal["비겁", "식상", "재성", "관성", "인성"]] = Field(
        default_factory=list, alias="leanAWhenAbsent",
    )
    lean_a: str | None = Field(default=None, alias="leanA", min_length=10)
    reviewed: bool
    # 1.2.0(2026-11-28 생활 장면 어휘 층 P1-2) — 서술 전용 선택 칸. scenes(믹스인)=그 군이 많을 때의
    # 장면, scenes_absent=그 군이 표면에 없을 때의 장면, study=배우고 익히는 방식과 권하는 방법,
    # parting=다툼·이별에서 드러나는 방식, tease_absent·advice_absent=부재 쪽 놀림 소재·권하는 행동.
    scenes_absent: list[Annotated[str, Field(min_length=15)]] | None = Field(
        default=None, alias="scenesAbsent", min_length=1, max_length=3,
    )
    study: str | None = Field(default=None, min_length=15)
    parting: str | None = Field(default=None, min_length=15)
    tease_absent: str | None = Field(default=None, alias="teaseAbsent", min_length=10)
    advice_absent: str | None = Field(default=None, alias="adviceAbsent", min_length=10)
    # 1.3.0(2026-11-30) — enabled_by=그 군을 세상에서 쓰이게 받쳐 주는 군(극하는 관계를 쓰임으로
    # 읽음), share_out=그 군이 넘칠 때 덜어서 밖에 내놓는 법. 서술 전용.
    enabled_by: str | None = Field(default=None, alias="enabledBy", min_length=15)
    share_out: str | None = Field(default=None, alias="shareOut", min_length=15)


class TenGodGroupTraitsFile(_AliasModel):
    """십성다자 성향 사전 — 판정은 love_type.group_visible_counts(≥3), 문구는 서술 전용."""

    version: str
    note: str | None = None
    items: list[TenGodGroupTraitItem] = Field(min_length=5, max_length=5)


class StemsBranchesTextFile(_AliasModel):
    version: str
    note: str | None = None
    stems: list[StemTextItem] = Field(min_length=10, max_length=10)
    branches: list[BranchTextItem] = Field(min_length=12, max_length=12)
    # 1.2.0(2026-11-30) — 기둥 읽는 법 한 줄(천간=품은 뜻, 지지=내놓는 방식). 오행 놀림은
    # element_traits.json 으로 옮겼다.
    pillar_reading_rule: str | None = Field(
        default=None, alias="pillarReadingRule", min_length=20,
    )


_ElementChar = Literal["木", "火", "土", "金", "水"]
_GroupName = Literal["비겁", "식상", "재성", "관성", "인성"]


class ElementTraitItem(_AliasModel):
    """오행 1개의 많음·표면에 없음 성향 서술 (interpretations/element_traits.json, 2026-11-30).

    많음 = 그 오행에 해당하는 십성군의 가시 글자 3개 이상, 표면에 없음 = 천간·지지에 그 오행이
    0개(시주가 있을 때만). 판정은 엔진 값이며 이 사전은 문장만 준다 — 점수·용신에 관여하지 않는다.
    """

    element: _ElementChar
    scenes_excess: list[Annotated[str, Field(min_length=15)]] = Field(
        alias="scenesExcess", min_length=1, max_length=3,
    )
    advice_excess: str = Field(alias="adviceExcess", min_length=15)
    how_to_treat_excess: str | None = Field(
        default=None, alias="howToTreatExcess", min_length=15,
    )
    tease_excess: str = Field(alias="teaseExcess", min_length=10)
    scenes_absent: list[Annotated[str, Field(min_length=15)]] = Field(
        alias="scenesAbsent", min_length=1, max_length=3,
    )
    advice_absent: str = Field(alias="adviceAbsent", min_length=15)
    how_to_treat_absent: str | None = Field(
        default=None, alias="howToTreatAbsent", min_length=15,
    )
    tease_absent: str = Field(alias="teaseAbsent", min_length=10)
    reviewed: bool


class ElementTraitsFile(_AliasModel):
    version: str
    note: str | None = None
    # 읽는 법 — 없는 기운은 하기 싫은 일에 가깝고, 손볼 곳은 넘치는 쪽이라는 원칙 한 줄.
    principle: str = Field(min_length=20)
    items: list[ElementTraitItem] = Field(min_length=5, max_length=5)


class ElementTenGodStyleItem(_AliasModel):
    """십성군이 어떤 오행으로 서 있느냐에 따른 결 1건(오행=성향, 십성=드러나는 방식).

    text = 성격이 드러나는 모습(십성군 글자가 많을 때 장면 발췌에 붙는다), mode = 그 십성군이 맡은
    일을 하는 방식(1.2.0, 2026-12-24 — 글자 수와 상관없이 질문 주제의 십성군·운에서 온 십성군에
    붙는다). 둘 다 서술 전용이며 직업·업종·자산 종류를 정하지 않는다.
    """

    element: _ElementChar
    group: _GroupName
    text: str = Field(min_length=20)
    mode: str = Field(min_length=20)


class ElementTenGodStyleFile(_AliasModel):
    """오행 × 십성군 결 사전 (interpretations/element_ten_god_style.json, 2026-11-30) — 25칸.

    mode_labels(1.2.0) = 십성군별 mode 칸 머리("벌고 관리하는 방식" 등) — 5군을 빠짐없이.
    """

    version: str
    note: str | None = None
    reviewed: bool
    mode_labels: dict[_GroupName, Annotated[str, Field(min_length=4)]] = Field(alias="modeLabels")
    items: list[ElementTenGodStyleItem] = Field(min_length=25, max_length=25)


class ElementPairFlowItem(_AliasModel):
    """오행 쌍 1건 — 앞 오행이 뒤 오행에 하는 일(生=generate, 克=control).

    verb = 한 낱말("흘러 쓰인다"·"식힌다"), text = 풀이 한 구절, over = 克 쌍에서 누르는 쪽이
    지나칠 때의 모습(克 쌍만), basis = 뜻을 가져온 오행 구조 이름(structure_patterns.json).
    """

    from_element: _ElementChar = Field(alias="from")
    to_element: _ElementChar = Field(alias="to")
    kind: Literal["generate", "control"]
    verb: str = Field(min_length=2, max_length=12)
    text: str = Field(min_length=10)
    over: str | None = Field(default=None, min_length=2)
    basis: str = Field(min_length=2)


class ElementPairFlowFile(_AliasModel):
    """오행 쌍 결 사전 (interpretations/element_pair_flow.json, 2026-12-24) — 生 5쌍·克 5쌍."""

    version: str
    note: str | None = None
    reviewed: bool
    items: list[ElementPairFlowItem] = Field(min_length=10, max_length=10)


class RelationTenGodPairItem(_AliasModel):
    """십성군 쌍 1건 — 두 글자 사이 관계가 '무엇과 무엇 사이의 일인가'(순서 없는 쌍).

    kind: same=같은 군, generate=서로 낳는 군, control=서로 누르는 군. 관계의 결(부딪힘·묶임)은
    relations_text.json 이 맡고 여기서는 두 영역의 이름만 준다.
    """

    groups: list[_GroupName] = Field(min_length=2, max_length=2)
    kind: Literal["same", "generate", "control"]
    text: str = Field(min_length=8)


class RelationTenGodPairsFile(_AliasModel):
    """십성군 쌍 사전 (interpretations/relation_ten_god_pairs.json, 2026-12-24) — 15쌍."""

    version: str
    note: str | None = None
    reviewed: bool
    items: list[RelationTenGodPairItem] = Field(min_length=15, max_length=15)


_StemChar = Literal["甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸"]
_TenGodName = Literal[
    "비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인",
]


class TenGodPositionItem(_AliasModel):
    """십성 자리 1칸 — 그 십성이 천간(stem)·지지(branch)에 있을 때 나타나는 모습.

    ten_gods = 이 칸이 맡는 십성(글에 적힌 것만 — 정·편을 함께 적은 칸은 둘, 한쪽만 적은 칸은
    하나), group = 그 십성의 십성군(질문 주제와 맞출 때 쓴다), label = 줄 머리("천간에 드러난
    재성"), basis = 원문 요지(옮긴 문장이 원문의 인과를 벗어나지 않았는지 감수할 때 본다).
    """

    position: Literal["stem", "branch"]
    ten_gods: list[_TenGodName] = Field(alias="tenGods", min_length=1, max_length=2)
    group: _GroupName
    label: str = Field(min_length=4)
    text: str = Field(min_length=15)
    basis: str = Field(min_length=6)


class TenGodPositionTextFile(_AliasModel):
    """십성 자리 사전 (interpretations/ten_god_position_text.json, 2026-12-25) — 8칸.

    header = 블록 머리말, rule = 블록 끝 사용 규칙(좋고 나쁨은 용신·기신 역할이 정한다).
    """

    version: str
    note: str | None = None
    reviewed: bool
    header: str = Field(min_length=10)
    rule: str = Field(min_length=20)
    items: list[TenGodPositionItem] = Field(min_length=8, max_length=8)


class AmjangTenGodItem(_AliasModel):
    """암장 십성 1칸 — 그 십성이 지장간 중기·여기에만 숨어 있을 때의 모습(십성 단위).

    ten_god = 이 칸의 십성(정·편을 한 칸에 묶지 않는다), group = 그 십성의 십성군(암재·암관·암인·
    암식·암비 이름은 군 단위), basis = 근거(데굴님 제공 표의 해당 구절·고전 원문·조사에서 근거를
    찾지 못한 경우 그 사실).
    """

    ten_god: _TenGodName = Field(alias="tenGod")
    group: _GroupName
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)


class AmjangPartnerLine(_AliasModel):
    """암장 십성의 배우자 줄 — 남성 암재(숨겨진 애인)·여성 암관(비밀 연애) 주의형."""

    sex: Literal["male", "female"]
    group: _GroupName
    text: str = Field(min_length=20)
    basis: str = Field(min_length=10)


class AmjangTenGodTextFile(_AliasModel):
    """암장 십성 사전 (interpretations/amjang_ten_god_text.json, 2026-12-29) — 십성 10칸.

    header = 블록 머리말, rule = 블록 끝 사용 규칙, asked_frame = 암장 십성을 물은 질문의 답의 틀,
    hour_unknown = 시주 미상인데 물은 질문에 싣는 줄, term_meaning = 물은 십성군이 이 명식에서
    암장이 아닐 때 싣는 낱말 뜻 줄(자리표 {name}·{hanja}·{group}·{texts}).
    """

    version: str
    note: str | None = None
    reviewed: bool
    header: str = Field(min_length=10)
    rule: str = Field(min_length=20)
    asked_frame: str = Field(alias="askedFrame", min_length=20)
    hour_unknown: str = Field(alias="hourUnknown", min_length=20)
    term_meaning: str = Field(alias="termMeaning", min_length=20)
    items: list[AmjangTenGodItem] = Field(min_length=10, max_length=10)
    partner_lines: list[AmjangPartnerLine] = Field(alias="partnerLines", min_length=2, max_length=2)


class StemPairImageItem(_AliasModel):
    """글자 물상 1칸 — 일간이 상대 글자를 만나 이루는 그림의 이름(십간론).

    day_stem·other = 일간과 상대 글자(한자 천간), name·hanja = 이름, text = 그림 뜻(길흉 없음),
    covered_by = 같은 두 글자를 이미 판정하는 구조 패턴 id(그 패턴이 원국에서 성립하면 이 층에서
    다시 싣지 않는다), name_note = 자료 표기와 다르게 적은 까닭·확인 필요 표시, note = 블록 줄
    끝에 덧붙이는 한 줄(이름이 다른 판정과 헷갈릴 때).
    """

    day_stem: str = Field(alias="dayStem", min_length=1, max_length=1)
    other: str = Field(min_length=1, max_length=1)
    name: str = Field(min_length=4, max_length=4)
    hanja: str = Field(min_length=4, max_length=4)
    text: str = Field(min_length=10)
    covered_by: str | None = Field(default=None, alias="coveredBy")
    name_note: str | None = Field(default=None, alias="nameNote")
    note: str | None = None


class StemPairImageFile(_AliasModel):
    """글자 물상 사전 (interpretations/stem_pair_image.json, 2026-12-29) — 일간 10 × 상대 글자 10.

    header·rule = 원국 블록 머리말·사용 규칙, asked_frame = 글자 물상을 물은 질문의 답의 틀,
    hour_unknown = 시주 미상일 때 블록에 덧붙이는 줄, tier_label = 천간에 드러난 칸(exposed)과
    지지 본기로만 선 칸(hidden)의 표기, term_meaning = 물은 이름이 이 명식에 없을
    때의 낱말 뜻 줄, covered_line = 구조 패턴이 이미 판정한 칸을 물었을 때의 안내 줄,
    luck_header·luck_rule = 운 블록 머리말·사용 규칙, luck_status = 운 층 상태 어휘,
    luck_legend = 운 블록의 이름 뜻 줄.
    """

    version: str
    note: str | None = None
    reviewed: bool
    header: str = Field(min_length=10)
    rule: str = Field(min_length=20)
    asked_frame: str = Field(alias="askedFrame", min_length=20)
    hour_unknown: str = Field(alias="hourUnknown", min_length=20)
    none_line: str = Field(alias="noneLine", min_length=5)
    tier_label: dict[str, str] = Field(alias="tierLabel")
    term_meaning: str = Field(alias="termMeaning", min_length=20)
    covered_line: str = Field(alias="coveredLine", min_length=20)
    luck_header: str = Field(alias="luckHeader", min_length=10)
    luck_rule: str = Field(alias="luckRule", min_length=20)
    luck_status: dict[str, str] = Field(alias="luckStatus")
    luck_legend: str = Field(alias="luckLegend", min_length=10)
    items: list[StemPairImageItem] = Field(min_length=100, max_length=100)


class WaterDikeItem(_AliasModel):
    """제방 글자 1종 — 넘치는 물(水)을 막는 흙 글자의 둑 구실.

    grade: strong=둑이 된다 · partial=다스리기는 하나 강한 제방은 아니다 · none=물을 품어 제방이
    어렵다. pair_verb = 두 글자 관계 줄의 '土가 水를 누르는 관계' 구절에 쓰는 한 낱말.
    """

    glyph: Literal["戊", "戌", "未", "辰", "丑"]
    position: Literal["stem", "branch"]
    grade: Literal["strong", "partial", "none"]
    label: str = Field(min_length=4)
    text: str = Field(min_length=10)
    pair_verb: str = Field(alias="pairVerb", min_length=4, max_length=16)
    basis: str = Field(min_length=6)


class WaterDikeTextFile(_AliasModel):
    """제방 사전 (interpretations/water_dike_text.json, 2026-12-25) — 흙 글자 5종.

    header 는 水 세력 표기 자리표 `{water}` 를 가진다. rule = 블록 끝 사용 규칙.
    """

    version: str
    note: str | None = None
    reviewed: bool
    header: str = Field(min_length=10)
    rule: str = Field(min_length=20)
    items: list[WaterDikeItem] = Field(min_length=5, max_length=5)


class ExecutionFlowItem(_AliasModel):
    """실행 흐름 1칸 — 일을 시작하고 이어 가고 맺는 속도에 닿는 원국 구조.

    key: owl_power = 편인 권세(월지 본기 편인, 또는 천간 편인이면서 편인 세력 20% 이상) ·
    food_binds_helper = 식신 천간이 용신·희신 천간을 합으로 묶음. text = 공통 문장, useful·burden =
    그 구조의 십성 오행이 용·희신 / 기·구신일 때 덧붙이는 문장(편인 칸 전용), action = 챙길 것,
    basis = 원문 요지(옮긴 문장이 원문의 인과를 벗어나지 않았는지 감수할 때 본다).
    """

    key: Literal["owl_power", "food_binds_helper"]
    label: str = Field(min_length=4)
    text: str = Field(min_length=30)
    useful: str | None = None
    burden: str | None = None
    action: str = Field(min_length=10)
    basis: str = Field(min_length=10)


class ExecutionFlowLuck(_AliasModel):
    """실행 흐름의 운 문장 — 대운·세운이 기신운일 때의 문장과 그 해 용신운 달 머리말.

    burden = 공통 문장. alone = 원국 칸이 서지 않았을 때 덧붙이는 문장(타고난 성향보다 지금 운),
    overlap = 원국 칸이 섰을 때 덧붙이는 문장(구조에 시기가 겹친다) — 원국 칸이 선 명식에
    '타고난 것이 아니라 운 탓'이라고 말하면 원국 칸 줄과 어긋난다.
    """

    header: str = Field(min_length=6)
    burden: str = Field(min_length=30)
    alone: str = Field(min_length=20)
    overlap: str = Field(min_length=20)
    months: str = Field(min_length=10)
    basis: str = Field(min_length=10)


class ExecutionFlowTextFile(_AliasModel):
    """실행 흐름 사전 (interpretations/execution_flow_text.json, 2026-12-26) — 원국 2칸 + 운 문장.

    header = 블록 머리말, rule = 블록 끝 사용 규칙, none = 실행 질문에서 두 칸 모두 미성립일 때의
    줄.
    """

    version: str
    note: str | None = None
    reviewed: bool
    header: str = Field(min_length=10)
    rule: str = Field(min_length=20)
    items: list[ExecutionFlowItem] = Field(min_length=2, max_length=2)
    none: str = Field(min_length=20)
    luck: ExecutionFlowLuck


class StemPhaseSection(_AliasModel):
    """대운 천간 오행 구간 문구 — 큰 경계(set)·작은 경계(element)·같은 구간(stay)·힘든 구간(hard).

    kind_names = 경계 종류의 표시 이름, window_mark = 질문 기간에 닿는 경계의 표지, entry_label =
    대운 한 페이지용 한 줄의 머리, basis = 원문 요지.
    """

    header: str = Field(min_length=10)
    kind_names: dict[Literal["set", "element"], str]
    window_mark: str = Field(min_length=4)
    entry_label: str = Field(min_length=4)
    set: str = Field(min_length=30)
    element: str = Field(min_length=30)
    stay: str = Field(min_length=20)
    hard: str = Field(min_length=20)
    rule: str = Field(min_length=20)
    basis: str = Field(min_length=10)


class StemPhaseGlyph(_AliasModel):
    """월간·시간 글자 문구 — 두 자리 모두(both)·한 자리(one)·없음(none)과 그 글자가 드는 대운.

    turn = 다가오는 대운, turn_now = 지금 대운이 그 글자일 때, turn_luck_only = 원국 두 자리에는
    없고 대운으로만 들 때, hour_unknown = 출생시간 미확정 안내, none_hour_unknown = 월간에 없고
    시간은 미확정일 때의 줄, basis = 원문 요지.
    """

    header: str = Field(min_length=10)
    tier_names: dict[Literal["both", "one"], str]
    turn_label: str = Field(min_length=6)
    both: str = Field(min_length=30)
    one: str = Field(min_length=30)
    none: str = Field(min_length=30)
    none_hour_unknown: str = Field(min_length=30)
    action: str = Field(min_length=10)
    turn: str = Field(min_length=10)
    turn_now: str = Field(min_length=10)
    turn_luck_only: str = Field(min_length=10)
    hour_unknown: str = Field(min_length=10)
    rule: str = Field(min_length=20)
    basis: str = Field(min_length=10)


class StemPhaseTextFile(_AliasModel):
    """대운 천간 오행 구간·월간·시간 글자 사전(interpretations/stem_phase_text.json, 2026-12-28)."""

    version: str
    note: str | None = None
    reviewed: bool
    phase: StemPhaseSection
    glyph: StemPhaseGlyph


class LuckStemRoleItem(_AliasModel):
    """운 천간 역할 1칸 — 일간(day)에게 운의 천간(stem)이 하는 십성 역할을 그 글자의 방식으로
    적은 화면 문장. tenGod 는 검산용(일간·천간으로 계산한 값과 같아야 한다)."""

    day: _StemChar
    stem: _StemChar
    ten_god: _TenGodName = Field(alias="tenGod")
    text: str = Field(min_length=20, max_length=80)


class LuckStemRoleFile(_AliasModel):
    """운 천간 역할 사전 (interpretations/luck_stem_role.json, 2026-12-24) — 일간 10 × 천간 10."""

    version: str
    note: str | None = None
    reviewed: bool
    items: list[LuckStemRoleItem] = Field(min_length=100, max_length=100)


class LuckPillarPairItem(_AliasModel):
    """운 기둥 안의 쌍 1칸 — 일간 오행(day)에게 운의 천간 군(stemGroup)과 지지 군(branchGroup)이
    이어지는 모양을 적은 화면 문장. stemElement·branchElement 는 검산용."""

    day: _ElementChar
    stem_group: _GroupName = Field(alias="stemGroup")
    branch_group: _GroupName = Field(alias="branchGroup")
    stem_element: _ElementChar = Field(alias="stemElement")
    branch_element: _ElementChar = Field(alias="branchElement")
    text: str = Field(min_length=15, max_length=45)


class LuckPillarPairFile(_AliasModel):
    """운 기둥 안의 쌍 사전 (interpretations/luck_pillar_pair.json, 2026-12-24) — 십성군 순서쌍
    25 × 일간 오행 5."""

    version: str
    note: str | None = None
    reviewed: bool
    items: list[LuckPillarPairItem] = Field(min_length=125, max_length=125)


class IljuLuckRelationBranchItem(_AliasModel):
    """일주 × 운 지지 관계 1칸 — 관계 종류 × (내 자리 오행, 운 지지 오행) × 일간 오행.

    head 는 무슨 일이 벌어지는가(`{when}`·`{unit}` 치환 자리), tail 은 조언 한 문장.
    seatGroup·luckGroup 은 검산용(일간 오행과 두 오행으로 계산한 군과 같아야 한다)."""

    kind: Literal["chung", "yukhap", "hyeong", "pa", "hae", "same"]
    seat: _ElementChar
    luck: _ElementChar
    day: _ElementChar
    seat_group: _GroupName = Field(alias="seatGroup")
    luck_group: _GroupName = Field(alias="luckGroup")
    head: str = Field(min_length=20, max_length=70)
    tail: str = Field(min_length=20, max_length=60)


class IljuLuckRelationSamhapItem(_AliasModel):
    """삼합·반합 1칸 — 국의 오행 × 일간 오행. group 은 그 국이 일간에게 서는 군(검산용)."""

    frame: _ElementChar
    day: _ElementChar
    group: _GroupName
    head: str = Field(min_length=20, max_length=70)
    tail: str = Field(min_length=20, max_length=60)


class IljuLuckRelationStemItem(_AliasModel):
    """일간 × 운 천간의 합·충 1칸 — tenGod 는 운 천간의 십성(검산용)."""

    kind: Literal["hap", "chung"]
    day: _StemChar
    stem: _StemChar
    ten_god: _TenGodName = Field(alias="tenGod")
    head: str = Field(min_length=20, max_length=70)
    tail: str = Field(min_length=20, max_length=60)


class IljuLuckRelationFile(_AliasModel):
    """일주 × 운 관계의 발현 사전 (interpretations/ilju_luck_relation.json, 2026-12-24) —
    지지 관계 225칸 · 삼합 20칸 · 천간합·충 18칸."""

    version: str
    note: str | None = None
    reviewed: bool
    branch: list[IljuLuckRelationBranchItem] = Field(min_length=225, max_length=225)
    samhap: list[IljuLuckRelationSamhapItem] = Field(min_length=20, max_length=20)
    stem: list[IljuLuckRelationStemItem] = Field(min_length=18, max_length=18)


class SpousePalaceFourFactor(_AliasModel):
    branches: list[str] = Field(min_length=1)
    label: str
    text: str = Field(min_length=20)


class SpousePalaceSeason(_AliasModel):
    key: str
    branches: list[str] = Field(min_length=1)
    label: str
    text: str = Field(min_length=20)


class SpousePalaceTenGodItem(_AliasModel):
    """일지 본기 십성별 '바라는 상대' 서술 1건(2026-11-30) — 성별 구분 없이 쓴다."""

    ten_gods: list[
        Literal["비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인"]
    ] = Field(alias="tenGods", min_length=1)
    label: str = Field(min_length=5)
    text: str = Field(min_length=30)
    reviewed: bool


class SpousePalaceTendencyFile(_AliasModel):
    """배우자궁(일지) 성향 보조 사전 (interpretations/spouse_palace_tendency.json)."""

    version: str
    reviewed: bool
    note: str | None = None
    four_factor: SpousePalaceFourFactor
    season: list[SpousePalaceSeason] = Field(min_length=2, max_length=2)
    # 1.1.0(2026-11-30) — 일지 본기 십성별 바라는 상대와 그 읽는 법 한 줄.
    ten_god_principle: str | None = Field(default=None, min_length=20)
    ten_god: list[SpousePalaceTenGodItem] | None = None


class FavorabilityTextFile(_AliasModel):
    version: str
    note: str | None = None
    items: list[FavorabilityTextItem] = Field(min_length=5, max_length=5)


class ActivityKeywordEntry(_AliasModel):
    """활동 키워드 번역 항목 (interpretations/activity_keyword_map.json).

    오행·신살 등 엔진 신호를 조언용 활동 키워드로 번역한다 — 직업 추천이 아니라
    활동축·환경·방식 제안 전용(상담 사례 파생 P1, doc/v2_2/cases/1980_1122_job_report_case.md).
    """

    source_type: Literal["element", "ten_god", "star", "structure"]
    source_id: str
    korean: str
    domains: list[str] = Field(min_length=1)
    activity_keywords: list[str] = Field(min_length=1)
    caution: str | None = None
    safe_rule: str | None = None
    reviewed: bool


class ActivityKeywordMapFile(_AliasModel):
    version: str
    purpose: str
    note: str | None = None
    entries: list[ActivityKeywordEntry] = Field(min_length=6)


class RemedyElementActions(_AliasModel):
    """오행 하나의 개운 행동 제안 (interpretations/remedy_action_map.json)."""

    core_need: str
    recommended_actions: list[str] = Field(min_length=1)
    avoid: list[str] = Field(default_factory=list)
    reviewed: bool


class RemedyExcessActions(_AliasModel):
    """오행 하나가 과다할 때의 개운 방향 (remedy_action_map.json element_excess_actions)."""

    tendency: str = Field(min_length=5)
    recommended_actions: list[str] = Field(min_length=1)
    reviewed: bool


class TenGodDomainInteractionFile(_AliasModel):
    """운 십성 × 도메인 교차 작용 사전(interpretations/ten_god_domain_interaction.json, 2026-10-01).

    관계 5종(same/generates/generated_by/controls/controlled_by) 문구와 도메인 기준 십성군이 전부
    있어야 한다 — 비면 서술 줄이 조용히 사라진다.
    """

    version: str
    note: str
    domain_base_groups: dict[str, list[str]]
    group_ko: dict[str, str]
    domain_ko: dict[str, str]
    relation_phrases: dict[str, str]
    control_labels: dict[str, str]
    tone: dict[str, str]
    reviewed: bool = False


class RemedyActionMapFile(_AliasModel):
    """개운 행동 사전 — 오행 보완 행동 전용(remedy.json D-3 상황 6분기와 별개 축).

    principles(not_magic/behavior_first/avoid_certainty)는 주술적 확언 차단 원칙으로
    5오행 행동과 함께 고정 필수(상담 사례 파생 P2).
    """

    version: str
    purpose: str
    note: str | None = None
    principles: dict[str, str]
    element_actions: dict[str, RemedyElementActions]
    # 오행 과다 개운(2026-10-27) — 보완(용·희신) 행동과 별개 축. 있으면 5오행 고정.
    element_excess_actions: dict[str, RemedyExcessActions] = Field(default_factory=dict)

    @model_validator(mode="after")
    def _check_required_keys(self) -> RemedyActionMapFile:
        required_principles = {"not_magic", "behavior_first", "avoid_certainty"}
        if not required_principles <= set(self.principles):
            raise ValueError(f"principles에 {required_principles} 필수")
        required_elements = {"wood", "fire", "earth", "metal", "water"}
        if set(self.element_actions) != required_elements:
            raise ValueError(f"element_actions는 {required_elements} 5오행 고정")
        if self.element_excess_actions and set(self.element_excess_actions) != required_elements:
            raise ValueError(f"element_excess_actions는 {required_elements} 5오행 고정")
        return self


class DeficiencyPairQuestionEntry(_AliasModel):
    """CAL-P1 이원 질문 쌍 항목 (interpretations/deficiency_pair_questions.json).

    A(static_question)=평소 결핍 체감, B(transit_question)=운 작동 확인 본문(앵커 연도
    프리픽스는 질문 생성기가 부착). 길흉 단정 어휘 금지·채점 비반영(§5).
    """

    axis_type: Literal["element", "ten_god_group"]
    axis_id: str
    korean: str
    static_question: str = Field(min_length=10)
    transit_question: str = Field(min_length=10)
    basis_label: str
    reviewed: bool


class DeficiencyPairQuestionsFile(_AliasModel):
    version: str
    purpose: str
    note: str | None = None
    entries: list[DeficiencyPairQuestionEntry] = Field(min_length=10)

    @model_validator(mode="after")
    def _check_axis_coverage(self) -> DeficiencyPairQuestionsFile:
        elements = {e.axis_id for e in self.entries if e.axis_type == "element"}
        groups = {e.axis_id for e in self.entries if e.axis_type == "ten_god_group"}
        if elements != {"wood", "fire", "earth", "metal", "water"}:
            raise ValueError("element 축은 5오행 전체 필수")
        if groups != {"officer", "wealth", "output", "resource", "peer"}:
            raise ValueError("ten_god_group 축은 5그룹 전체 필수")
        return self


class TerminologyFile(_AliasModel):
    version: str
    note: str | None = None
    items: list[TerminologyItem] = Field(min_length=30)


class InterpretationTemplatesFile(_AliasModel):
    version: str
    note: str | None = None
    items: list[InterpretationTemplateItem] = Field(min_length=10)


class ProhibitedStylesFile(_AliasModel):
    version: str
    note: str | None = None
    items: list[ProhibitedStyleItem] = Field(min_length=10)


class AiTellFix(_AliasModel):
    """AI 티 자동 교정 규칙 1건 — 의미 무손실이 확실한 표층 치환만.

    출처: templates/ai_tell_patterns.json.
    """

    pattern: str
    repl: str


class AiTellPatternItem(_AliasModel):
    """한글 AI 티 패턴 항목(templates/ai_tell_patterns.json) — im-not-ai 분류 체계 번안."""

    id: str
    severity: Literal["S1", "S2"]
    category: str  # A 번역투 / C 구조 / D 관용구 / E 리듬 / F 수식 / G 완곡 / H 접속사 / I 형식명사
    label: str
    patterns: list[str]
    threshold: int = Field(ge=1)
    region: Literal["all", "tail"] = "all"
    directive: str
    scopes: list[Literal["chat", "report", "daily"]] = Field(min_length=1)
    fix: list[AiTellFix] | None = None
    reviewed: bool
    note: str | None = None

    @model_validator(mode="after")
    def _validate_regex(self) -> AiTellPatternItem:
        import re

        for pat in self.patterns:
            re.compile(pat)
        for fx in self.fix or []:
            re.compile(fx.pattern)
        if not self.patterns and self.id != "E-2":
            raise ValueError(f"{self.id}: 패턴 없는 항목은 엔진 전용(E-2)만 허용")
        return self


class AiTellDirectiveText(_AliasModel):
    header: str
    preamble: dict[Literal["chat", "report", "daily"], str]
    s1_label: str
    s2_label: str
    postamble: dict[Literal["chat", "report", "daily"], str]


class AiTellSource(_AliasModel):
    name: str
    url: str
    license: str
    copyright: str
    excluded: str | None = None


class AiTellPatternsFile(_AliasModel):
    version: str
    note: str | None = None
    source: AiTellSource
    directive: AiTellDirectiveText
    items: list[AiTellPatternItem] = Field(min_length=20)

    @model_validator(mode="after")
    def _unique_ids(self) -> AiTellPatternsFile:
        ids = [it.id for it in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("ai_tell_patterns: id 중복")
        return self


class TenGodsTextFile(_AliasModel):
    version: str
    note: str | None = None
    items: list[TenGodTextItem] = Field(min_length=10, max_length=10)


class TwelveStagesTextFile(_AliasModel):
    version: str
    note: str | None = None
    items: list[TwelveStageTextItem] = Field(min_length=12, max_length=12)


class RelationPalacePairItem(_AliasModel):
    """원국 충·파·해의 궁위 쌍 서사 1건 (relation_palace_pairs_text.json, 2026-10-15)."""

    kind: Literal["clash", "break", "harm"]
    pair: Literal["year-month", "year-day", "year-hour", "month-day", "month-hour", "day-hour"]
    pair_ko: str
    text: str = Field(min_length=15)
    reviewed: bool


class RelationPalacePairsFile(_AliasModel):
    version: str
    reviewed: bool
    note: str | None = None
    items: list[RelationPalacePairItem] = Field(min_length=18, max_length=18)


class VoidTenGodItem(_AliasModel):
    """원국 공망 글자의 본기 십성별 서사 1건 (void_ten_god_text.json, 2026-10-15).

    2026-10-23 확장: `indirect`(생극 연쇄 가설 — 공망 십성이 제어하던 십성의 상대적 발현),
    `utilization`(대체 경로·활용 방식), `evidence_status`(강의 주장/비교 가설/사례 검증).
    전부 서술 전용.
    """

    ten_god: str
    text: str = Field(min_length=15)
    reviewed: bool
    indirect: str | None = None
    utilization: str | None = None
    evidence_status: str | None = None
    # 성별에 따라 가리키는 사람이 갈리는 구절(2026-12-31) — 정재=남성의 배우자·편관=여성의 배우자.
    # 명식 성별이 키와 같을 때만 본문 뒤에 붙인다(성별 미상이면 내지 않는다).
    by_sex: dict[Literal["male", "female"], Annotated[str, Field(min_length=10)]] | None = Field(
        default=None, alias="bySex",
    )


class StrengthTraitItem(_SceneVocabMixin):
    """신강·신약 쪽별 성향 서술 1건 (interpretations/strength_traits.json, 2026-11-28).

    bands=그 쪽에 속하는 강약 등급(7단계), contrast=반대쪽과 나란히 놓고 보는 한 줄. 서술 전용이며
    강약 판정·용신에 관여하지 않는다. 시주 미상으로 등급이 미확정이면 쓰지 않는다(배선 쪽 가드).
    """

    side: Literal["weak", "balanced", "strong"]
    bands: list[str] = Field(min_length=1)
    contrast: str | None = Field(default=None, min_length=15)
    # 1.1.0(2026-11-30) — 겉으로 보이는 모습과 속이 어긋나는 지점 한 줄.
    facade: str | None = Field(default=None, min_length=15)
    reviewed: bool


class PolarityTraitItem(_SceneVocabMixin):
    """양간·음간 쪽 성향 서술 1건(2026-11-30) — 일간의 음양만으로 고른다(강약과 별개)."""

    polarity: Literal["양", "음"]
    reviewed: bool


class StrengthTraitsFile(_AliasModel):
    version: str
    note: str | None = None
    # 양간·음간에 따른 기울기 한 줄(경향 서술).
    yin_yang_lean: str | None = Field(default=None, alias="yinYangLean", min_length=15)
    items: list[StrengthTraitItem] = Field(min_length=3, max_length=3)
    polarity: list[PolarityTraitItem] | None = Field(default=None, min_length=2, max_length=2)


class ContrastReaction(_AliasModel):
    """같은 상황에서의 반응 1건 — when 은 엔진 판정 조건(문법은 `_CONTRAST_WHEN_RE`)."""

    when: str
    label: str = Field(min_length=2)
    text: str = Field(min_length=10)


class ContrastSceneItem(_AliasModel):
    """같은 상황, 다른 반응 1건 (interpretations/contrast_scenes.json, 2026-11-28).

    topics(2026-12-01) = 생활 영역 태그 — 질문 영역에 맞는 상황만 '곁들임 한마디' 블록에 싣는다.
    """

    id: str
    situation: str = Field(min_length=5)
    topics: list[str] = Field(min_length=1)
    reactions: list[ContrastReaction] = Field(min_length=2)
    reviewed: bool


class ContrastScenesFile(_AliasModel):
    version: str
    note: str | None = None
    items: list[ContrastSceneItem] = Field(min_length=1)


class SceneBankItem(_AliasModel):
    """말맛 사전 1줄 (interpretations/scene_bank.json, 2026-12-01).

    when = 성립 조건(`scene_bank.WHEN_RE`), topics = 생활 영역, kind = 직설 장면·놀림·대하는 법·
    권하는 행동, daily = 오늘의 운세 화면에도 쓰는 놀림 줄. dailySkip = 이 줄을 싣지 않는 일주 카드
    (2026-12-14, docs/17 §49) — 일간·일지 공통 줄이 그 일주의 정리된 성향과 어긋날 때 그 일주만
    뺀다.
    오늘의 운세 일주 카드에만 작용하고 일간 탭 한마디·채팅·리포트에는 작용하지 않는다.
    """

    when: str
    topics: list[str] = Field(min_length=1)
    kind: Literal["scene", "tease", "treat", "advice"]
    text: str = Field(min_length=10)
    daily: bool = False
    daily_skip: list[str] = Field(default_factory=list, alias="dailySkip")


class SceneBankFile(_AliasModel):
    version: str
    note: str | None = None
    reviewed: bool
    items: list[SceneBankItem] = Field(min_length=1)


class PairBankItem(_AliasModel):
    """두 사람 사이 한마디 1줄 (interpretations/pair_bank.json, 2026-12-01 4차).

    when = 두 명식 사이의 조건(`pair_bank.PAIR_WHEN_RE` — 낱개 하나), kind = 직설·놀림·대하는 법·
    권하는 행동.
    """

    when: str
    kind: Literal["scene", "tease", "treat", "advice"]
    text: str = Field(min_length=10)


class PairBankFile(_AliasModel):
    version: str
    note: str | None = None
    reviewed: bool
    items: list[PairBankItem] = Field(min_length=1)


class FlowBriefChip(_AliasModel):
    """요약 칸 한 축의 짧은 구 — 잘 풀리는 쪽(good)·조심할 쪽(watch)."""

    # 15자 상한 — 2026-12-30 편인·사람 칩 "말없이 멀어져 사람이 줄어요"(15자, 데굴님 지정
    # 문구)에 맞춰 14 → 15. 칩은 줄바꿈되는 칸이라 화면은 그대로다(docs/17 §54-1).
    good: str = Field(min_length=3, max_length=15)
    watch: str = Field(min_length=3, max_length=15)


class FlowBriefQuips(_AliasModel):
    """한마디 — tease(성향 놀림, 없을 수 있음)·cheer(응원, 1개 이상)."""

    tease: list[str] = Field(default_factory=list, max_length=4)
    cheer: list[str] = Field(min_length=1, max_length=4)


class FlowBriefFile(_AliasModel):
    """오늘의 운세 패널 요약 칸 사전(interpretations/flow_brief_text.json, docs/17 §39).

    chips=십성 → 축 → 짧은 구(축 구성은 문구 사전 `god_axes` 와 같아야 한다), quips=십성 → 한마디.
    화면 전용 문체 층이라 판정·점수에 관여하지 않는다.
    """

    schema_name: str | None = Field(default=None, alias="schema")
    version: str
    reviewed: bool
    note: str | None = None
    chips: dict[str, dict[str, FlowBriefChip]]
    quips: dict[str, FlowBriefQuips]


class VoidGeneralText(_AliasModel):
    """원국 공망 총론(2026-11-28 생활 장면 어휘 층 P1-4) — 성향 서술 전용.

    공망의 활성·완화 판정(충발·전실·합)은 기존 의미론 그대로이며 이 문구는 관여하지 않는다.
    """

    text: str = Field(min_length=15)
    scenes: list[Annotated[str, Field(min_length=15)]] = Field(min_length=1, max_length=3)
    advice: str = Field(min_length=10)
    reviewed: bool
    # 내려놓기 조언(2026-12-31) — 공망 글자가 용·희신인 자리의 첫 발췌에 한 번 붙는다.
    let_go: str | None = Field(default=None, alias="letGo", min_length=15)
    # 풀릴 때의 단서(2027-01-01) — 공망이 풀려도 쥐는 방식이 그대로면 다시 허전해진다는 한 줄.
    # 내려놓기 조언과 같은 자리(용·희신 공망의 첫 발췌)에 한 번 붙는다.
    release_caution: str | None = Field(default=None, alias="releaseCaution", min_length=15)


class VoidPalaceItem(_SceneVocabMixin):
    """공망 궁위별 성향 서술 1건(year/month/hour) — 일주는 공망 기준이라 항목이 없다."""

    palace: Literal["year", "month", "hour"]
    reviewed: bool


class VoidGroupCondition(_AliasModel):
    """십성군 칸의 조건부 한 줄 — `when` 문법은 `VOID_CONDITION_RE`(emerges·role·god·side·sex)."""

    when: str
    text: str = Field(min_length=10)


class VoidGroupItem(_AliasModel):
    """공망 십성군 한 칸(2026-12-31 공망 게시물 대조) — 공망 글자가 **용·희신**일 때만 쓴다.

    emerges=공망 십성군이 누르던(극하던) 군, favorable=발현 방향·성향·태도, caution=그 영역에서
    스스로 그르치기 쉬운 모습(주의형 한 줄, 2027-01-01 — 원문에 있는 칸만), conditions=명식 조건에
    따라 덧붙는 줄, release=형·충으로 공망이 풀릴 때의 계기(원문에 있는 칸만). 서술 전용.
    """

    group: Literal["비겁", "식상", "재성", "관성", "인성"]
    emerges: Literal["비겁", "식상", "재성", "관성", "인성"]
    favorable: str = Field(min_length=30)
    caution: str | None = Field(default=None, min_length=15)
    conditions: list[VoidGroupCondition] = Field(default_factory=list)
    release: str | None = Field(default=None, min_length=15)
    evidence_status: str | None = None
    reviewed: bool


class VoidUnfavorableText(_AliasModel):
    """공망 글자가 기·구신일 때 십성별 손실 문장 대신 내는 공통 한 줄(2026-12-31)."""

    text: str = Field(min_length=30)
    reviewed: bool


class VoidXunLine(_AliasModel):
    """순별 성향 한 줄 — skipFor=일주 사전과 맞서 그 줄을 내지 않는 일주.

    skipWhenMany / onlyWhenMany=그 십성군의 가시 글자가 많을 때(십성다자 기준) 빼거나 그때만 낸다.
    """

    text: str = Field(min_length=6)
    skip_for: list[str] = Field(default_factory=list, alias="skipFor")
    skip_when_many: Literal["비겁", "식상", "재성", "관성", "인성"] | None = Field(
        default=None, alias="skipWhenMany",
    )
    only_when_many: Literal["비겁", "식상", "재성", "관성", "인성"] | None = Field(
        default=None, alias="onlyWhenMany",
    )


class VoidXunItem(_AliasModel):
    """일주가 속한 순(旬) 한 칸의 성향 줄(2026-12-31) — 일주 성향의 보조 재료."""

    xun: str = Field(pattern=r"^甲[子戌申午辰寅]旬$")
    void: str = Field(min_length=2, max_length=2)
    name: str = Field(min_length=4)
    lines: list[VoidXunLine] = Field(min_length=3, max_length=8)
    reviewed: bool


class VoidXunPair(_AliasModel):
    """두 순 사이의 끌림 한 줄 — 궁합 블록의 동순 사실 줄 뒤에 보조로 붙는다."""

    pair: list[str] = Field(min_length=2, max_length=2)
    text: str = Field(min_length=15)
    reviewed: bool


class VoidTenGodTextFile(_AliasModel):
    version: str
    reviewed: bool
    note: str | None = None
    items: list[VoidTenGodItem] = Field(min_length=10, max_length=10)
    general: VoidGeneralText | None = None
    palaces: list[VoidPalaceItem] | None = None
    groups: list[VoidGroupItem] | None = None
    unfavorable: VoidUnfavorableText | None = None
    xun: list[VoidXunItem] | None = None
    xun_pairs: list[VoidXunPair] | None = Field(default=None, alias="xunPairs")


class RelationsTextFile(_AliasModel):
    version: str
    note: str | None = None
    items: list[RelationTextItem] = Field(min_length=1)


# ── events/ ──────────────────────────────────────────────────────


class TaxonomyItem(_AliasModel):
    """이벤트 분류 항목 (events/taxonomy.json)."""

    event_key: str = Field(alias="eventKey")  # 구키 허용(레거시 taxonomy.json)
    ko: str
    event_type: EventType = Field(alias="eventType")
    reviewed: bool


class SignalSpec(_AliasModel):
    """신호 조건 (events/<domain>.json). 키 중 최소 1개는 지정해야 한다.

    branchTenGod(v2.2.1): 운 지지 본기의 일간 기준 십성 조건 — 동반 신호 매트릭스에서
    지지 신호(예: 甲申월의 申 상관 이동성)를 표현한다(regression_2025_08).
    """

    ten_god: str | None = Field(default=None, alias="tenGod")
    branch_ten_god: str | None = Field(default=None, alias="branchTenGod")
    relation: str | None = None
    # relationAlso(v2.2.1 감점): 같은 기간에 동시 성립해야 하는 추가 관계 — 탐합망충
    # (충이 합으로 묶여 발동 약화) 같은 복합 조건 표현용.
    relation_also: str | None = Field(default=None, alias="relationAlso")
    favorability: str | None = None
    # 운 천간 오행의 용기신 역할 단독 조건(v2.2.1) — '천간 구신 달=계약 불리' 등
    # 십성과 무관한 천간 자체의 유불리 조건(2026-06-12 사용자 도메인 지식).
    stem_favorability: str | None = Field(default=None, alias="stemFavorability")
    shinsal: str | None = None
    daewoon_transition: bool | None = Field(default=None, alias="daewoonTransition")
    # 대운 지지가 원국 공망 글자(v2.2.1 G2 — 계사월 케이스 일반화): 그 대운 하의
    # 기간 전체에 새 계약·환경 진입의 실속 부족·지연 배경 제약.
    daewoon_branch_void: bool | None = Field(default=None, alias="daewoonBranchVoid")
    # ── 십이운성 조건(v2.2.1, 2026-06-12 사용자 스펙) — modifier 전용, 합충형파해·공망·
    # 용기신보다 낮은 우선순위(가중 자체를 낮게 저작해 자연 보장).
    unseong: str | None = None  # 운 유입 글자의 십이운성 일치(예: '건록', '절')
    natal_unseong: str | None = Field(default=None, alias="natalUnseong")  # 원국 월·일주 운성
    # 십성군 세력 강(groups percent >= 30) 조건 — '인성'/'비겁'/'식상'/'재성'/'관성'.
    ten_god_group_strong: str | None = Field(default=None, alias="tenGodGroupStrong")
    # 원국 횡재 그릇 조건(v2.2 Phase 1) — wealth_capacity.capacity_band(strong/moderate)
    # 이상일 때만 성립. 운 발동 신호(삼합·충 등)와 결합해 횡재(windfall) 신호를 게이트한다
    # (재성 그릇이 받쳐줄 때만 가산 — 2026-06-16 사용자 확정 Phase 1).
    natal_wealth_capacity: str | None = Field(default=None, alias="natalWealthCapacity")
    # does_not_apply_when: 같은 기간에 이 관계들이 성립하면 룰 미적용(외부 강트리거 우선).
    absent_relations: list[str] | None = Field(default=None, alias="absentRelations")
    # ── 연애·결혼 도메인 신규 게이트(MARRIAGE_TIMING_ENHANCEMENT §6·§8·§10) ──
    # tenGodGroup(MT1): 운 천간 십성을 배우자성/자녀성 추상화군으로 게이트(성별 환원은 매칭기 담당).
    ten_god_group: str | None = Field(default=None, alias="tenGodGroup")
    # spousePalace(MT3): 관계(합/회귀)가 일지(배우자궁)를 포함할 때만 성립. 게이트 미구현 동안은
    # 매칭기가 일지 포함을 강제해야 하며, 강제 전에는 directional 엔트리를 활성화하지 않는다.
    spouse_palace: bool | None = Field(default=None, alias="spousePalace")
    # branchHiddenTenGods(MT5): 운 지지 지장간 십성군이 나열값을 모두 포함
    # (예: partner_star+child_star = 배우자성·자녀성 동시 운반).
    branch_hidden_ten_gods: list[str] | None = Field(
        default=None, alias="branchHiddenTenGods"
    )

    @model_validator(mode="after")
    def _non_empty(self) -> SignalSpec:
        if not any(
            v is not None
            for v in (
                self.ten_god, self.branch_ten_god, self.relation, self.favorability,
                self.stem_favorability, self.shinsal, self.daewoon_transition,
                self.unseong, self.natal_unseong, self.ten_god_group_strong,
                self.daewoon_branch_void, self.natal_wealth_capacity,
                self.ten_god_group, self.spouse_palace, self.branch_hidden_ten_gods,
            )
        ):
            raise ValueError("signal은 최소 1개 조건을 가져야 함")
        if (
            self.natal_wealth_capacity is not None
            and self.natal_wealth_capacity not in ("strong", "moderate")
        ):
            raise ValueError(
                f"natalWealthCapacity 값 오류: {self.natal_wealth_capacity} (strong/moderate)"
            )
        if self.relation_also is not None and self.relation is None:
            raise ValueError("relationAlso는 relation과 함께 지정해야 함")
        if (
            self.ten_god_group_strong is not None
            and self.ten_god_group_strong not in _TEN_GOD_GROUPS
        ):
            raise ValueError(f"tenGodGroupStrong 값 오류: {self.ten_god_group_strong}")
        if self.favorability is not None and self.favorability not in _FAVORABILITY:
            raise ValueError(f"favorability 값 오류: {self.favorability}")
        if (
            self.stem_favorability is not None
            and self.stem_favorability not in _FAVORABILITY
        ):
            raise ValueError(f"stemFavorability 값 오류: {self.stem_favorability}")
        if self.ten_god_group is not None and self.ten_god_group not in _PARTNER_STAR_GROUPS:
            raise ValueError(
                f"tenGodGroup 값 오류: {self.ten_god_group} ({_PARTNER_STAR_GROUPS})"
            )
        if self.branch_hidden_ten_gods is not None:
            bad = [g for g in self.branch_hidden_ten_gods if g not in _PARTNER_STAR_GROUPS]
            if bad:
                raise ValueError(
                    f"branchHiddenTenGods 값 오류: {bad} ({_PARTNER_STAR_GROUPS})"
                )
        return self

    def key(self) -> str:
        """신호 동일성 비교용 안정 키."""
        return json.dumps(self.model_dump(by_alias=True), ensure_ascii=False, sort_keys=True)


class EventCandidateSpec(_AliasModel):
    """신호가 유발(+) 또는 억제(−)하는 이벤트 후보.

    음수 score = 감점 룰(v2.2.1, docs/02 Signal.weight '양/음수 가능' 명시 — 예: 공망
    활성 −8). 합산 단계에서 해당 이벤트 총점을 깎는다. 감점 룰의 polarity는 극성 집계
    왜곡을 막기 위해 neutral로 저작한다.
    """

    event: str  # 구키 허용 — graph_builder 21키 리맵
    score: float = Field(ge=-1.0, le=1.0)
    polarity: EventPolarity
    # ── 연애·결혼 도메인 신규(MARRIAGE_TIMING_ENHANCEMENT §6·§8·§10) ──
    # stageHint: 단독 발동 시 marriage_stage(MarriageStage enum 값만 허용 — 임의 stage 거부).
    stage_hint: str | None = Field(default=None, alias="stageHint")
    # partnerStarBonus(MT1): 배우자성 동반 시 가산폭(상한 게이트, 매칭기가 적용).
    partner_star_bonus: float | None = Field(default=None, alias="partnerStarBonus")
    # topicHint(MT5): 가정 형성 등 토픽 라우팅 힌트(stage 아님 — family_formation 등).
    topic_hint: str | None = Field(default=None, alias="topicHint")

    @model_validator(mode="after")
    def _validate_stage_hint(self) -> EventCandidateSpec:
        if self.stage_hint is not None and self.stage_hint not in _MARRIAGE_STAGES:
            raise ValueError(
                f"stageHint 값 오류: {self.stage_hint} (MarriageStage: {sorted(_MARRIAGE_STAGES)})"
            )
        return self


class EventMappingItem(_AliasModel):
    """신호→이벤트 매핑 한 건."""

    signal: SignalSpec
    event_candidates: list[EventCandidateSpec] = Field(alias="eventCandidates", min_length=1)
    note: str | None = None
    reviewed: bool


# ── favorability_rules.json ──────────────────────────────────────


class FavorabilityCondition(_AliasModel):
    """보정 규칙 조건."""

    favorability: Literal["용신", "희신", "기신", "구신", "한신"]
    ten_god: str | None = Field(default=None, alias="tenGod")


class FavorabilityEffect(_AliasModel):
    """보정 규칙 효과."""

    polarity: EventPolarity
    score_modifier: float = Field(alias="scoreModifier", ge=-1.0, le=1.0)
    interpretation: str


class FavorabilityRule(_AliasModel):
    """용신/희신/기신/구신/한신 보정 규칙 (favorability_rules.json)."""

    rule_id: str = Field(alias="ruleId")
    condition: FavorabilityCondition
    effect: FavorabilityEffect
    reviewed: bool


# ── 파일 단위 래퍼 ────────────────────────────────────────────────


class StemsFile(_AliasModel):
    version: str
    items: list[StemItem]


class BranchesFile(_AliasModel):
    version: str
    items: list[BranchItem]


class TenGodsFile(_AliasModel):
    version: str
    items: list[TenGodItem]


class ElementsFile(_AliasModel):
    version: str
    items: list[ElementItem]


class RelationsFile(_AliasModel):
    version: str
    items: list[RelationItem]


class TaxonomyFile(_AliasModel):
    version: str
    items: list[TaxonomyItem]


class EventMappingFile(_AliasModel):
    version: str
    domain: str
    items: list[EventMappingItem]


# ── risks/<domain>.json — 위험 이벤트 사전 (RISK_ENGINE.md §R0-C) ────────────
# 기존 SignalSpec(긍정 사건 생성 중심)을 재사용하지 않는다 — 위험 전용 룰은 발생(trigger)/
# 증폭(amplifier)/완화(mitigator)/차단(blocker) 역할을 분리하고, minimum_evidence로 신호
# 1개 후보 범람을 막는다. 조건은 원시 신호 사실(RawPeriodFacts) 대상 AND 결합이다.

# 위험 룰 조건 유효값 — RawPeriodFacts가 제공하는 사실 축과 1:1.
_RISK_RELATIONS = ("HAP", "CHUNG", "HYEONG", "PA", "HAE", "BOKEUM")
_RISK_PALACES = ("year_pillar", "month_pillar", "day_pillar", "hour_pillar")
_RISK_POLARITY_ROLES = (
    "YONG", "HEE", "NEUTRAL", "GI", "HAN_GOOD", "HAN_BAD", "YONG_STRONG", "GI_STRONG",
)
_RISK_TEN_GOD_GROUPS = ("peer", "output", "wealth", "authority", "resource")
_RISK_TWELVE_STAGES = (
    "JANGSAENG", "MOKYOK", "GWANDAE", "GEONROK", "JEWANG", "SOE",
    "BYEONG", "SA", "MYO", "JEOL", "TAE", "YANG",
)
# 도메인 → risk_id 접두 — 파일 간 risk_id 충돌을 접두 규약으로 차단한다.
_RISK_ID_PREFIX = {
    "finance": "FIN_", "career": "CAR_", "contract_legal": "LEG_",
    "health_safety": "HLT_", "relationship": "REL_", "relocation": "MOV_",
    "selection": "SEL_",
}
# 신호 역할 그룹(RISK_ENGINE.md §신호 역할 매트릭스, 2026-07-15 감수) — 룰 group 유효값.
# event_shape=사건 형태 결정 / target_activation=발현 영역(대상) 활성 / activation=잠재
# 구조의 기간 발동 / targeted_event_shape=사건 형태와 피자극 대상이 하나의 구조화된
# 사실에 함께 담김(배우자궁 직접 피격 등 — 형식적 중복 룰 방지) / generic=미분류(초안 전용).
_RISK_SOURCE_GROUPS = (
    "event_shape", "target_activation", "activation", "targeted_event_shape",
    "structural_weakness", "generic",
)
# requiredGroups·evidenceContract 유효값 — generic은 필수 그룹이 될 수 없다.
# structural_weakness(감수 8차): 사건 형태가 아니라 충격 흡수·검토력 등 방어 능력의
# 약화 — vulnerability 전용(R1에서 event_shape=occurrence와 달리 impact·protection에
# 기여).
_RISK_REQUIRED_GROUPS = (
    "event_shape", "target_activation", "activation", "targeted_event_shape",
    "structural_weakness",
)
# claimCeiling 유효값 — 표현 상한(허용 범위 화이트리스트 allowedClaimScope와 병용).
_RISK_CLAIM_CEILINGS = ("advisory", "watch", "conditional_warning", "warning")
# reviewScope 유효값 — reviewed:true의 의미 범위(감수 4차): shadow_structure=사전 구조·
# shadow 감수 완료(사용자 노출 승인 아님). scoring/selection/exposure는 R1/R2/R3 감수.
_RISK_REVIEW_SCOPES = (
    "shadow_structure", "shadow_scoring", "shadow_temporal",
    "shadow_selection", "shadow_presentation", "scoring", "selection",
    "exposure",
)
# reality episode 유형(감수 37차) — alias 오부여로 전혀 다른 현실 건이 합쳐지는
# 것을 데이터 모델에서 감지하기 위한 최소 대상 정보: 같은 reality_episode_id라도
# type이 비호환이면 CONFLICT(병합 금지·fallback 재진입 금지).
_REALITY_EPISODE_TYPES = (
    "housing_contract", "employment_selection", "legal_proceeding",
    "relationship", "treatment_recovery", "travel_mobility", "financial_claim",
)
# normalized effect role 어휘(감수 31차 — R1-c2 SSOT 편입): compound의 '서로 다른
# 현실 효과' 판정·교차 도메인 dedup에 직접 쓰는 감수 필드. kind(위험 표현 성격)와
# 다른 축이며 riskFamily(대부분 도메인 내부 키)를 대체하지 않는다(family는 기존
# 분류 유지). 값 변경은 shadow_scoring scope만 자동 강등(shadow_structure 유지).
# 감수 32→33차 taxonomy: ①result_wait_delay 병합 **승인**(채용·시험·대기명단의
# 결과 대기 지연 — 3항목 통합. '3번째 병합'은 별도 어휘가 아니라 SEL_WAITLIST의
# 동일 계열 흡수였음. 소유권은 episode·domain에 그대로 — role 병합≠소유권 통합)
# ②liability_obligation 병합 **기각·분리**(감수 33차): 준법 의무(기한·요건 이행
# 관리)와 보증 책임(금전·계약상 책임 부담)은 같은 cause에서 병존 시 compound로
# 계산돼야 하는 서로 다른 현실 효과다 — compliance_obligation /
# guarantee_or_contractual_liability로 분리. singleton 심사 표는 survey 출력.
_RISK_EFFECT_ROLES = (
    "contract_termination", "contract_setback", "document_defect",
    "administrative_delay", "legal_dispute",
    "litigation_process_burden", "review_capacity",
    "cashflow_pressure", "financial_outflow", "payment_recovery",
    "compliance_obligation", "guarantee_or_contractual_liability",
    "financial_buffer",
    "hiring_outcome", "evaluation_setback", "reassignment",
    "workload_strain", "exit_pressure", "workplace_conflict",
    "selection_eligibility", "selection_outcome", "result_wait_delay",
    "selection_competition",
    "schedule_disruption", "housing_defect", "commute_burden",
    "relocation_pressure", "vehicle_transport",
    "vitality_load", "condition_strain", "treatment_management",
    "recovery_adjustment", "physical_strain", "recovery_capacity",
    "health_management", "mobility_safety",
    "relationship_conflict", "relationship_stability", "relationship_distance",
    "partner_readjustment", "family_care_burden", "peer_financial_entanglement",
)
# targeted_event_shape에 허용되는 관계 유형 — 관계 의미 계층(감수 5차):
# disruptive_strong(충·형)만 단독 targeted 가능. disruptive_weak(파·해)는 약한 신호라
# 대상 특정만으로 사건 형태가 되지 못한다(target_activation로 저작 — 단독 발화 불가).
# conditional_binding(합거·묶임 등 특수 합)·recurrence(복음)는 relationEffect 축이 필요해
# R1 백로그(우호 합·복음은 계속 거부). 파·해를 충·형과 동일 강도로 기계 적용 금지.
_RISK_TARGETED_RELATIONS = ("CHUNG", "HYEONG")

# 상대 신살 매칭 기준 지지(2026-07-23 사고수 확장 — 승인 조건 1).
_RISK_STAR_REFERENCES = ("day_branch", "year_branch")


class RiskRelativeStarMatch(_AliasModel):
    """상대 신살 매칭 조건 — 글자살(寅申巳亥 보유) 판정 금지(2026-07-23 승인 조건 1).

    기준 지지(연지·일지)의 삼합국으로 산출한 **실제 신살 글자**와 관계 발동의 피자극
    글자를 대조한다. 일반적인 사생지 충돌 필터는 branchSetIn을 쓴다(역마 아님).
    현재 star는 YEOKMA만 지원한다.
    """

    star: str  # 'YEOKMA'
    reference: list[str] = Field(default_factory=lambda: list(_RISK_STAR_REFERENCES))

    @model_validator(mode="after")
    def _validate_star(self) -> RiskRelativeStarMatch:
        if self.star != "YEOKMA":
            raise ValueError(f"relativeStarMatch star 미지원: {self.star}")
        if not self.reference:
            raise ValueError("relativeStarMatch reference 비어 있음")
        for ref in self.reference:
            if ref not in _RISK_STAR_REFERENCES:
                raise ValueError(f"relativeStarMatch reference 값 오류: {ref}")
        return self


class RiskRuleSpec(_AliasModel):
    """위험 룰 1건 — 조건은 전부 AND. 최소 1개 조건 필수(무조건 룰 금지).

    group은 신호 역할 그룹 — trigger 룰에서 requiredGroups 판정에 쓴다. 감수 원칙
    (2026-07-15): 기신·공망·12운성은 원칙적으로 독립 사건 트리거가 아니라 증폭·취약
    신호다 — 극성·공망·운성 조건 **만**으로 구성된 룰에는 event_shape/target_activation
    그룹을 붙일 수 없다(스키마 강제).
    """

    id: str
    strength: float = Field(default=0.5, ge=0.0, le=1.0)
    group: str = "generic"  # 신호 역할 그룹(_RISK_SOURCE_GROUPS)
    ten_god: str | None = Field(default=None, alias="tenGod")  # TenGod 로마자 키
    ten_god_group: str | None = Field(default=None, alias="tenGodGroup")  # peer/output/...
    relation: str | None = None  # HAP/CHUNG/HYEONG/PA/HAE/BOKEUM
    relation_palace: str | None = Field(default=None, alias="relationPalace")
    # 관계의 '대상'(무엇을 충·형했는가) — 원국 피자극 글자의 십성/십성군. 충·형·공망은
    # 존재만으로 도메인을 못 정한다(재성 충≠배우자궁 충≠사회궁 충) — 대상 조건으로 구분.
    relation_target_ten_god: str | None = Field(default=None, alias="relationTargetTenGod")
    relation_target_ten_god_group: str | None = Field(
        default=None, alias="relationTargetTenGodGroup",
    )
    # 정확한 피자극 글자(천간/지지 한자) — 매칭 우선순위: 궁위·자리 > 글자 > 십성 >
    # 십성군 > 도메인 일반 활성(RISK_ENGINE.md §3-2).
    relation_target_letter: str | None = Field(default=None, alias="relationTargetLetter")
    polarity_role_in: list[str] | None = Field(default=None, alias="polarityRoleIn")
    void_active: bool | None = Field(default=None, alias="voidActive")
    twelve_stage_in: list[str] | None = Field(default=None, alias="twelveStageIn")
    # 사고수 확장(2026-07-23) — 관계 발동의 피자극 글자 정밀 필터 2종. 둘 다 relation과
    # 함께만 쓴다(관계 hit 필터). 역마 정밀 판정은 relativeStarMatch(상대 계산)가 담당하고,
    # branchSetIn은 일반 이동성 지지(사생지) 필터 전용이다 — branchSetIn만으로 역마를
    # 판정하지 않는다(승인 조건 1). relationTypeIn은 스키마 침습을 피해 관계별 룰 분리
    # (CHUNG 룰+HYEONG 룰, evidenceContract anyOf)로 동등 표현한다.
    branch_set_in: list[str] | None = Field(default=None, alias="branchSetIn")
    relative_star_match: RiskRelativeStarMatch | None = Field(
        default=None, alias="relativeStarMatch",
    )

    @model_validator(mode="after")
    def _validate_rule(self) -> RiskRuleSpec:
        conditions = (
            self.ten_god, self.ten_god_group, self.relation,
            self.polarity_role_in, self.void_active, self.twelve_stage_in,
        )
        if all(c is None for c in conditions):
            raise ValueError(f"위험 룰 조건 없음(무조건 룰 금지): {self.id}")
        if self.group not in _RISK_SOURCE_GROUPS:
            raise ValueError(f"group 값 오류: {self.group} ({self.id})")
        # 감수 원칙 — 극성·공망·운성 단독 룰은 사건 형태/대상 활성 그룹 불가(증폭·취약).
        has_substantive = any(
            c is not None for c in (self.ten_god, self.ten_god_group, self.relation)
        )
        if self.group in (
            "event_shape", "target_activation", "structural_weakness",
        ) and not has_substantive:
            raise ValueError(
                f"기신·공망·12운성 단독 룰은 {self.group} 그룹 불가(증폭·취약 신호): {self.id}"
            )
        # targeted_event_shape — 사건 형태와 피자극 대상이 한 사실에 담긴 룰만 허용.
        # '대상이 특정된 일반 관계'(targeted_relation — target_activation으로 저작)와
        # 구분한다(2026-07-15 감수 3차): 관계+십성(군) 대상만으로는 부족하고,
        # ①궁위가 사건 형태를 정의(배우자궁 충 등 relationPalace 지정)하거나
        # ②사건 구조 십성 동반 조건(tenGod/tenGodGroup — 겁재-재성 경쟁이 재성을
        # 직접 대상으로 함 등)이 함께 있어야 한다.
        if self.group == "targeted_event_shape":
            has_target = any(c is not None for c in (
                self.relation_target_ten_god, self.relation_target_ten_god_group,
                self.relation_target_letter, self.relation_palace,
            ))
            if self.relation is None or not has_target:
                raise ValueError(
                    f"targeted_event_shape는 관계+대상(십성/글자/궁위) 필수: {self.id}"
                )
            shape_bearing = self.relation_palace is not None or any(
                c is not None for c in (self.ten_god, self.ten_god_group)
            )
            if not shape_bearing:
                raise ValueError(
                    f"targeted_event_shape는 궁위 지정 또는 사건 구조 십성 동반 필수"
                    f"(대상 특정 일반 관계는 target_activation): {self.id}"
                )
            if self.relation not in _RISK_TARGETED_RELATIONS:
                raise ValueError(
                    f"targeted_event_shape 관계 유형 오류({self.relation}) — 충·형만"
                    f" 단독 targeted 허용(파·해는 target_activation, 합·복음은 사건"
                    f" 형태 아님): {self.id}"
                )
        if self.ten_god is not None and self.ten_god not in {str(g) for g in _TenGodRoman}:
            raise ValueError(f"tenGod 값 오류: {self.ten_god} ({self.id})")
        if self.ten_god_group is not None and self.ten_god_group not in _RISK_TEN_GOD_GROUPS:
            raise ValueError(f"tenGodGroup 값 오류: {self.ten_god_group} ({self.id})")
        if self.relation is not None and self.relation not in _RISK_RELATIONS:
            raise ValueError(f"relation 값 오류: {self.relation} ({self.id})")
        if self.relation_palace is not None:
            if self.relation is None:
                raise ValueError(f"relationPalace는 relation과 함께만 쓴다: {self.id}")
            if self.relation_palace not in _RISK_PALACES:
                raise ValueError(f"relationPalace 값 오류: {self.relation_palace} ({self.id})")
        if (
            self.relation_target_ten_god is not None
            or self.relation_target_ten_god_group is not None
            or self.relation_target_letter is not None
        ) and self.relation is None:
            raise ValueError(f"relationTarget*은 relation과 함께만 쓴다: {self.id}")
        # 사고수 확장 필터(2026-07-23) — 관계 hit 필터라 relation 없이 단독 사용 금지.
        if (self.branch_set_in is not None or self.relative_star_match is not None) and (
            self.relation is None
        ):
            raise ValueError(
                f"branchSetIn/relativeStarMatch는 relation과 함께만 쓴다: {self.id}"
            )
        for b in self.branch_set_in or []:
            if b not in {br.value for br in Branch}:
                raise ValueError(f"branchSetIn 값 오류(지지 한자 아님): {b} ({self.id})")
        if self.relation_target_letter is not None and self.relation_target_letter not in (
            {s.value for s in Stem} | {b.value for b in Branch}
        ):
            raise ValueError(
                f"relationTargetLetter 값 오류: {self.relation_target_letter} ({self.id})"
            )
        if self.relation_target_ten_god is not None and (
            self.relation_target_ten_god not in {str(g) for g in _TenGodRoman}
        ):
            raise ValueError(
                f"relationTargetTenGod 값 오류: {self.relation_target_ten_god} ({self.id})"
            )
        if self.relation_target_ten_god_group is not None and (
            self.relation_target_ten_god_group not in _RISK_TEN_GOD_GROUPS
        ):
            raise ValueError(
                f"relationTargetTenGodGroup 값 오류: "
                f"{self.relation_target_ten_god_group} ({self.id})"
            )
        for role in self.polarity_role_in or []:
            if role not in _RISK_POLARITY_ROLES:
                raise ValueError(f"polarityRoleIn 값 오류: {role} ({self.id})")
        for stage in self.twelve_stage_in or []:
            if stage not in _RISK_TWELVE_STAGES:
                raise ValueError(f"twelveStageIn 값 오류: {stage} ({self.id})")
        return self


class RiskMinimumEvidence(_AliasModel):
    """후보 생성 최소 근거 — 신호 1개로 모든 위험 후보가 생성되는 범람을 막는다.

    required_groups: 개수 조건과 별개의 **필수 신호 그룹** — '약한 범용 신호 2개'와
    '사건 형태 1 + 대상 활성 1'을 구분한다(2026-07-15 감수). incident_risk는 감수 승격
    (reviewed:true) 시 event_shape·target_activation 포함이 lint로 강제된다.
    """

    trigger_count: int = Field(alias="triggerCount", ge=1)
    independent_source_count: int = Field(alias="independentSourceCount", ge=1)
    required_groups: list[str] = Field(alias="requiredGroups", default_factory=list)

    @model_validator(mode="after")
    def _validate_groups(self) -> RiskMinimumEvidence:
        for g in self.required_groups:
            if g not in _RISK_REQUIRED_GROUPS:
                raise ValueError(f"requiredGroups 값 오류: {g}")
        if len(set(self.required_groups)) != len(self.required_groups):
            raise ValueError("requiredGroups 중복")
        return self


class RiskGroupClause(_AliasModel):
    """증거 계약의 대안 절 1개 — 나열된 그룹 전부의 trigger 근거가 있어야 충족."""

    all_of_groups: list[str] = Field(alias="allOfGroups", min_length=1)

    @model_validator(mode="after")
    def _validate_clause(self) -> RiskGroupClause:
        for g in self.all_of_groups:
            if g not in _RISK_REQUIRED_GROUPS:
                raise ValueError(f"allOfGroups 값 오류: {g}")
        return self


class RiskEvidenceContract(_AliasModel):
    """증거 계약 대안 구조(2026-07-15 감수) — requiredGroups의 상위 표현.

    anyOf 중 한 절이라도 충족하면 그룹 조건 통과. targeted_event_shape(사건 형태+대상이
    한 사실)를 별도 절로 허용해 형식적 중복 룰을 없앤다. 단 하나의 사실이 두 의미를
    충족해도 **독립 원인은 1개**로 계산한다(원인 서명 중복 방지 원칙 유지).

    **후보 생성 조건 ≠ 높은 경고 등급 조건(감수 4차 재확인)**: 독립 원인 1개도 구조가
    충족되면 후보는 생성되고(R1 등급 watch 상한), 독립 원인 2개 강제는 전체 저작
    원칙이 아니라 **예외적인 위험별 정책**이다 — minIndependentCauses ≥ 2는
    candidatePolicy="multi_cause_only" + rationale 명시가 있어야 한다(검증 강제).
    """

    any_of: list[RiskGroupClause] = Field(alias="anyOf", min_length=1)
    min_independent_causes: int = Field(alias="minIndependentCauses", ge=1, default=1)
    candidate_policy: str | None = Field(default=None, alias="candidatePolicy")
    rationale: str | None = None
    # 대상 연결 요구(감수 11차) — shape 계열과 활성 계열 trigger가 원인 원자를 공유하거나
    # 십성군 대상이 겹쳐야 적격. 서로 무관한 신호(편관=사회궁·식상=가족궁)의 느슨한
    # 조합으로 부담·경쟁 후보가 만들어지는 것을 차단한다.
    requires_linked_targets: bool = Field(default=False, alias="requiresLinkedTargets")

    @model_validator(mode="after")
    def _validate_policy(self) -> RiskEvidenceContract:
        if self.candidate_policy is not None and self.candidate_policy != "multi_cause_only":
            raise ValueError(f"candidatePolicy 값 오류: {self.candidate_policy}")
        if self.min_independent_causes >= 2 and (
            self.candidate_policy != "multi_cause_only" or not self.rationale
        ):
            raise ValueError(
                "minIndependentCauses ≥ 2는 예외 정책 — candidatePolicy="
                "'multi_cause_only' + rationale 명시 필수(생성/등급 분리 원칙)"
            )
        return self


class RiskManifestationSpec(_AliasModel):
    """가능한 발현 형태 1건 — 노출 미확인 시 조건부 제시(2~3개)의 원천."""

    id: str
    ko: str


# 선발 방식(감수 10차) — 경쟁 평가/추첨/자격 심사/배치는 서로 다른 위험 구조다.
# 항목이 적용 가능한 방식을 명시해 추첨형에 '실력 경쟁' 표현이 확산되는 것을 막는다.
_RISK_SELECTION_MODES = (
    "competitive_assessment", "lottery_draw", "eligibility_screening",
    "placement_allocation", "mixed",
)
# 선발 단계(감수 13차) — mode와 독립 축(상호 자동 추론 금지: stage=draw여도 mode를
# lottery로 가정하지 않는다). MATCHED/UNKNOWN/MISMATCHED 3상태는 R3 노출 판정 소비
# (UNKNOWN=구조 보존·특정 표현 금지, MISMATCHED=NOT_APPLICABLE·임의 fallback 금지).
# r0.5.6부터 엔진 적격성이 실제 소비(3상태 → mismatched=BLOCKED).
# final_decision(감수 16차): 내부 승인·최종 판단이 **실제 진행 중**인 단계에만 부여 —
# 사용자가 결과를 궁금해한다는 이유만으로 추론 금지(데굴님 제한). result_wait와 함께
# HIRING_OUTCOME_SETBACK류 '결과 단계' 항목의 게이트로 쓴다(지원·면접 단계 오적용 차단).
_RISK_SELECTION_STAGES = (
    "application_document", "eligibility_check", "assessment", "draw",
    "result_wait", "final_decision", "waitlist", "placement_allocation",
)
# 선발 대상 유형(감수 14차) — CAR·SEL 소유권 라우팅: 채용=CAR primary, 그 외=SEL.
_RISK_TARGET_TYPES = (
    "employment_hiring", "examination", "public_selection", "lottery_allocation",
    "placement", "procurement_bid",
)
# 이동·주거 대상 유형/단계(감수 18차 — MOV 차수) — 운 신호만으로 이사 계획·계약·
# 차량·통근의 존재를 만들지 않는다: 항목이 적용 가능한 이동 대상·단계를 명시하고
# 현실 축은 MobilityContext(프로필·질문)가 공급한다. 3상태는 selection 축과 동일
# (UNKNOWN=하드 비노출 — 이사·차량 특정 표현은 계획 확인 없이 불가).
_RISK_MOBILITY_TARGET_TYPES = (
    "residential_move", "housing_search", "housing_contract", "workplace_relocation",
    "temporary_stay", "commute_change", "travel_transport", "vehicle_use",
)
_RISK_MOBILITY_STAGES = (
    "no_plan", "considering", "searching", "negotiating", "contracted",
    "preparing", "moving", "settled",
)
# 법적 절차 컨텍스트(감수 23차 — LEG 재검토 차수) — Selection 어휘를 재사용하지
# 않는다(선발 심사·행정 처리·계약 협의·분쟁·소송이 섞이는 것 방지): 공통 3상태
# 판정기만 공유하고 어휘·현실 의미는 LEG 전용. 문서·지연·계약·분쟁 신호만으로 모든
# 절차가 법적 위험으로 복제되지 않게, 실제 진행 중인 process episode에 연결한다.
_RISK_LEGAL_TARGET_TYPES = (
    "contract", "administrative_application", "permit_registration",
    "settlement_recovery", "rights_obligation", "dispute", "litigation",
    "claim_compensation",
)
_RISK_LEGAL_STAGES = (
    "drafting", "negotiating", "active_contract", "submission", "review",
    "supplement_request", "decision_wait", "response_required", "settlement",
    "dispute_active", "litigation_active", "closed",
)
# stage 의미 확정(감수 23차 커밋 조건): active_contract=성립·이행 중 계약(협상 중
# 미성립 negotiating과 상호 대체 불가 — 계약 종료 위험은 이 stage 없이 노출 금지).
# closed=종결 절차 — 어떤 항목의 stage 목록에도 명시되지 않으면 신규 LEG 후보를
# 만들지 못한다(엔진 _resolve_legal_all의 명시 opt-in 규칙 — 사후 정산·청구는 별도
# episode·별도 stage 컨텍스트로 병존).
# 건강 컨텍스트 유형(감수 21차 — HLT 차수) — 질병명·진단·부위는 저장·식별자 사용
# 금지: 항목이 적용 가능한 건강 맥락 유형을 명시하고, 기존 질환·치료·회복·신체 부담의
# 실재는 HealthContext(프로필·질문 — 익명 상태값)가 공급한다. 건강 질문이라는 사실이
# 질환·치료 존재를 자동 확인하지 않는다.
_RISK_HEALTH_CONTEXT_TYPES = (
    "general_wellness", "existing_condition", "current_symptom", "treatment_process",
    "recovery_process", "physical_workload", "sleep_schedule_load",
)
# 관계 역할 유형(감수 16차 — REL 차수) — 관계 위험은 십성·궁위만으로 현실의 상대를
# 만들어내지 않는다: 항목이 적용 가능한 관계 역할을 명시하고, 현실 역할·노출은
# RelationshipContext(프로필·동반자 등록·궁합/함께보기 질문 대상)가 공급한다.
# 테마사주·AI채팅 궁합 풀이에서는 동반자 관계힌트가 이 역할 어휘로 매핑된다.
_RISK_RELATIONSHIP_ROLES = (
    "current_partner", "spouse", "dating_partner", "family_member",
    "friend_peer", "business_partner", "colleague", "broader_social",
)
# 흡수 역할 힌트 어휘(감수 16차) — 항목이 대표 후보에 흡수될 때 갖는 역할을 사전에서
# 지정(kind 기반 기본값 대체). possible_trajectory: 대표 위험이 진행될 경우의 궤적
# (거리감 증가 등) — 독립 발현이 아니라 전개 방향 서술 전용.
_RISK_ABSORBED_ROLES = (
    "supporting_manifestation", "impact_amplifier", "background_vulnerability",
    "secondary_domain_effect", "possible_trajectory",
)

# exposurePolicy 유효값(감수 6차) — 현실 노출 정책을 note가 아닌 기계 판독 필드로.
_RISK_EXPOSURE_REQUIREMENTS = (
    "not_required", "required_for_warning", "required_for_exposure", "confirmed_required",
)
_RISK_UNKNOWN_ACTIONS = ("retain_structural_candidate", "downgrade")
_RISK_BLOCK_ACTIONS = ("block", "downgrade")


class RiskExposurePolicy(_AliasModel):
    """현실 노출 정책 — R1 노출 판정·등급 상한이 이 필드를 소비한다(R0.5는 저작만).

    requirement: not_required(운 신호만으로 유지) / required_for_warning(경고 승격에
    노출 필요) / required_for_exposure(사용자 노출에 노출 확인 필요 — UNKNOWN은 조건부
    표현) / confirmed_required(노출 CONFIRMED 없이는 사건 적용 불가 — 운 구조만으로
    보증·투자 등을 추론 금지).
    """

    requirement: str = "not_required"
    unknown_action: str = Field(default="retain_structural_candidate", alias="unknownAction")
    denied_action: str = Field(default="block", alias="deniedAction")
    not_applicable_action: str = Field(default="block", alias="notApplicableAction")
    claim_ceiling_when_unknown: str | None = Field(
        default=None, alias="claimCeilingWhenUnknown",
    )
    # UNKNOWN 노출 가부(감수 14차) — false면 노출 확인 전 사용자 노출 절대 불가
    # (구조 후보만 보존, "~일 수 있다면" 표현도 금지). 기계 판독 — is_exposable이 소비.
    unknown_exposable: bool = Field(default=True, alias="unknownExposable")
    fallback_risk_id: str | None = Field(default=None, alias="fallbackRiskId")
    # 관계 노출 실질 조건(감수 16차 — REL 차수): 관계 역할 존재만으로는 부족한 항목의
    # 추가 노출 요건. requiresFinancialTie=실제 금전 거래·공동 비용·대여·보증·정산 관계
    # (대인 금전 사건은 이것 없이 구체 사건 노출 금지). requiresSharedResponsibility=
    # 돌봄·가족 재정·동거/주거·가족 의사결정 중 1개 이상의 실제 책임(가족 부담 항목).
    # 엔진 유도: 조건 True인데 컨텍스트 값 False→해당 관계에 대해 DENIED, None(미확인)
    # →CONFIRMED여도 UNKNOWN으로 강등(존재 추론 금지).
    requires_financial_tie: bool = Field(default=False, alias="requiresFinancialTie")
    requires_shared_responsibility: bool = Field(
        default=False, alias="requiresSharedResponsibility",
    )
    # 이동·주거 노출 실질 조건(감수 18차 — MOV 차수): 수리 책임(하자 비용 위험),
    # 통근 의존(통근 부담), 차량 노출(차량·운송 사건 — 대중교통 사용자에게 차량 경고
    # 금지). 유도 규칙은 관계 조건과 동일: False→DENIED, None→CONFIRMED여도 UNKNOWN.
    requires_repair_responsibility: bool = Field(
        default=False, alias="requiresRepairResponsibility",
    )
    requires_commute_dependency: bool = Field(
        default=False, alias="requiresCommuteDependency",
    )
    requires_vehicle_exposure: bool = Field(
        default=False, alias="requiresVehicleExposure",
    )
    # 건강 노출 실질 조건(감수 21차 — HLT 차수): 기존 질환/치료 과정/회복 과정/신체적
    # 업무 부담이 실제 확인된 경우에만 해당 맥락 위험을 설명한다. 유도: 상태 'none'
    # (명시 부재)→DENIED, None(미확인)→CONFIRMED여도 UNKNOWN 강등, physical_demand는
    # none·low→DENIED(직업 존재만으로 신체 부하 추론 금지).
    # 법적 절차 실질 조건(감수 23차): 기존 분쟁/소송이 실제 확인된 경우에만 해당
    # 맥락 위험을 설명한다(False=DENIED, None=미확인 강등 — 분쟁·소송 존재 추론 금지).
    requires_existing_dispute: bool = Field(
        default=False, alias="requiresExistingDispute",
    )
    requires_existing_litigation: bool = Field(
        default=False, alias="requiresExistingLitigation",
    )
    requires_existing_condition: bool = Field(
        default=False, alias="requiresExistingCondition",
    )
    requires_treatment_process: bool = Field(
        default=False, alias="requiresTreatmentProcess",
    )
    requires_recovery_process: bool = Field(
        default=False, alias="requiresRecoveryProcess",
    )
    requires_physical_demand: bool = Field(
        default=False, alias="requiresPhysicalDemand",
    )

    @model_validator(mode="after")
    def _validate_policy(self) -> RiskExposurePolicy:
        if self.requirement not in _RISK_EXPOSURE_REQUIREMENTS:
            raise ValueError(f"exposurePolicy.requirement 값 오류: {self.requirement}")
        if self.unknown_action not in _RISK_UNKNOWN_ACTIONS:
            raise ValueError(f"unknownAction 값 오류: {self.unknown_action}")
        if self.denied_action not in _RISK_BLOCK_ACTIONS:
            raise ValueError(f"deniedAction 값 오류: {self.denied_action}")
        if self.not_applicable_action not in _RISK_BLOCK_ACTIONS:
            raise ValueError(f"notApplicableAction 값 오류: {self.not_applicable_action}")
        if (
            self.claim_ceiling_when_unknown is not None
            and self.claim_ceiling_when_unknown not in _RISK_CLAIM_CEILINGS
        ):
            raise ValueError(
                f"claimCeilingWhenUnknown 값 오류: {self.claim_ceiling_when_unknown}"
            )
        if self.unknown_action == "downgrade" and self.fallback_risk_id is None:
            raise ValueError("unknownAction=downgrade는 fallbackRiskId 필수")
        return self


_OWNERSHIP_AXES = (
    "selection", "mobility", "health", "legal", "relationship", "none",
)


class RiskPrimaryOwnership(_AliasModel):
    """primary ownership 사전 계약(감수 39차 — R2-c: proxy → SSOT 편입).

    axis: 이 항목의 primary ownership을 입증하는 **컨텍스트 축**(도메인과
    동일시 금지 — 채용 항목은 career 도메인이지만 selection 축이 소유).
    none = 축 episode가 존재하지 않는 항목(역할·구조 기반 — ownership 미적용).
    targetTypes/stages는 선택 제약(축 매칭 자체는 applicable* 필드가 이미
    강제하므로 대부분 생략) — 저작 시 항목의 applicable* 목록의 부분집합 lint.
    복수 소유(primary/fallback)는 현 저작에 불요 — 필요 시 별도 감수로 확장.
    """

    axis: str
    target_types: list[str] | None = Field(default=None, alias="targetTypes")
    stages: list[str] | None = None


class RiskItem(_AliasModel):
    """위험 이벤트 정의 1건."""

    risk_id: str = Field(alias="riskId")
    domain: str  # RiskDomain 값 — 파일 domain과 일치(lint)
    kind: str  # pressure | vulnerability | incident_risk
    # 도메인 교차 중복 관리(2026-07-15 감수) — 같은 현실 사건(예: 임대차 하자)이 여러
    # 도메인 risk_id로 갈라질 때 주 위험 1건 + 파생 설명으로 통합하기 위한 통합 키.
    risk_family: str | None = Field(default=None, alias="riskFamily")
    related_domains: list[str] = Field(alias="relatedDomains", default_factory=list)
    # 특이도(2026-07-15 감수) — 동일 원인·family·기간에서 대표 후보 결정에 쓴다:
    # 구체 대상 사건 3 > 도메인 일반 사건 2 > 취약성 1 > 전반 압박 0. 미지정 시 kind로
    # 유도(incident=2, vulnerability=1, pressure=0 — 구체 대상 사건은 명시 3 권장).
    specificity_rank: int | None = Field(default=None, alias="specificityRank", ge=0, le=3)
    base_impact: float = Field(alias="baseImpact", ge=0.0, le=1.0)
    trigger_rules: list[RiskRuleSpec] = Field(alias="triggerRules", min_length=1)
    amplifier_rules: list[RiskRuleSpec] = Field(alias="amplifierRules", default_factory=list)
    mitigator_rules: list[RiskRuleSpec] = Field(alias="mitigatorRules", default_factory=list)
    blocker_rules: list[RiskRuleSpec] = Field(alias="blockerRules", default_factory=list)
    minimum_evidence: RiskMinimumEvidence = Field(alias="minimumEvidence")
    # 증거 계약 대안 구조 — 있으면 requiredGroups 대신 이 계약으로 그룹·독립 원인 판정.
    evidence_contract: RiskEvidenceContract | None = Field(
        default=None, alias="evidenceContract",
    )
    manifestations: list[RiskManifestationSpec] = Field(min_length=1)
    # 표현 정책 — 블랙리스트(prohibited)만으로는 건강·법률 빈틈이 생긴다: 허용 범위
    # 화이트리스트(allowedClaimScope) + 표현 상한(claimCeiling)을 병용한다.
    prohibited_claims: list[str] = Field(alias="prohibitedClaims", default_factory=list)
    allowed_claim_scope: list[str] = Field(alias="allowedClaimScope", default_factory=list)
    claim_ceiling: str | None = Field(default=None, alias="claimCeiling")
    note: str | None = None
    # 사고수 확장(2026-07-23 승인) — 3층 출력(전통 해석/판정 근거/현실 확인) 재료.
    # classicalInterpretation: '~해석하기도 합니다' 형 전통 해석(단정·질병명 금지 — lint).
    # modernApplication: 전통 신호의 현대적 적용 설명(계정 보안 등 — 전통이 그 사건을
    # 직접 의미하지 않음을 명시). bodyAreaHint: 전통 오행-신체 대응 힌트(진단 아님).
    # exposureContext: 현실 노출 예시 목록(R3 확인 질문·조건부 표현 재료).
    classical_interpretation: str | None = Field(
        default=None, alias="classicalInterpretation",
    )
    modern_application: str | None = Field(default=None, alias="modernApplication")
    body_area_hint: str | None = Field(default=None, alias="bodyAreaHint")
    exposure_context: list[str] = Field(alias="exposureContext", default_factory=list)
    reviewed: bool
    # 감수 범위 메타데이터(감수 5차 — 누적 구조): 항목은 여러 단계 감수를 순차 통과한다.
    # shadow_structure는 사전 구조·shadow 감수 완료를 뜻하며 사용자 노출 승인이 아니다
    # (노출은 exposure 감수). reviewVersions는 scope→감수 차수 기록.
    review_scopes: list[str] = Field(alias="reviewScopes", default_factory=list)
    review_versions: dict[str, str] = Field(alias="reviewVersions", default_factory=dict)
    # 감수 무효화 가드(감수 6차 — 범위별 해시): scope→감수 당시 해당 범위 본문 해시.
    # 현재 해시와 다르면 lint 실패(본문을 고치면 그 범위 감수가 자동 무효 — 재스탬프).
    review_hashes: dict[str, str] = Field(alias="reviewHashes", default_factory=dict)
    # 감수 당시 엔진 의미론 버전(감수 9차) — RISK_REVIEW_ENVIRONMENT_VERSION과 대조.
    review_environment_version: str | None = Field(
        default=None, alias="reviewEnvironmentVersion",
    )
    # 현실 노출 정책(감수 6차) — note가 아니라 기계 판독 필드. R1이 소비한다.
    exposure_policy: RiskExposurePolicy | None = Field(default=None, alias="exposurePolicy")
    # 교차 도메인 파생 효과 — 후보 복제 대신 주 도메인 후보에 부착(예: contract_review_needed).
    cross_domain_effects: list[str] = Field(alias="crossDomainEffects", default_factory=list)
    # 적용 가능한 선발 방식(감수 10차, selection 도메인 전용) — 미지정=방식 무관.
    # 방식 UNKNOWN이면 claim은 '선발 조건 부담' 일반 수준으로 제한(R3).
    applicable_selection_modes: list[str] = Field(
        alias="applicableSelectionModes", default_factory=list,
    )
    applicable_selection_stages: list[str] = Field(
        alias="applicableSelectionStages", default_factory=list,
    )
    # 적용 가능한 선발 대상 유형(감수 14차) — CAR·SEL 소유권: 명시 목록 밖의
    # target_type이 확인되면 MISMATCHED(차단). 미지정=유형 무관.
    applicable_target_types: list[str] = Field(
        alias="applicableTargetTypes", default_factory=list,
    )
    # 적용 가능한 관계 역할(감수 16차 — REL 차수): 미지정=역할 무관(일반 대인).
    # 지정 항목은 RelationshipContext의 역할·노출로 유효 노출을 유도하며, 질문 직접
    # 대상(궁합·함께보기)의 역할이 목록 밖이면 MISMATCHED(차단, fallback 금지).
    applicable_relationship_roles: list[str] = Field(
        alias="applicableRelationshipRoles", default_factory=list,
    )
    # 적용 가능한 이동 대상 유형·단계(감수 18차 — MOV 차수): 미지정=무관. 소유권
    # 라우팅 포함(발령·보직=CAR primary — workplace_relocation을 목록에서 제외하면
    # 해당 질문 대상에서 MISMATCHED 차단).
    applicable_mobility_target_types: list[str] = Field(
        alias="applicableMobilityTargetTypes", default_factory=list,
    )
    applicable_mobility_stages: list[str] = Field(
        alias="applicableMobilityStages", default_factory=list,
    )
    # 적용 가능한 건강 컨텍스트 유형(감수 21차 — HLT 차수): 미지정=유형 무관.
    applicable_health_context_types: list[str] = Field(
        alias="applicableHealthContextTypes", default_factory=list,
    )
    # 적용 가능한 법적 절차 유형·단계(감수 23차 — LEG 차수): 미지정=무관.
    applicable_legal_target_types: list[str] = Field(
        alias="applicableLegalTargetTypes", default_factory=list,
    )
    applicable_legal_stages: list[str] = Field(
        alias="applicableLegalStages", default_factory=list,
    )
    # 흡수 시 역할 힌트(감수 16차) — 대표 후보에 흡수될 때 kind 기본값 대신 쓸 역할
    # (감정 충돌=supporting_manifestation, 거리감=possible_trajectory 등).
    absorbed_role_hint: str | None = Field(default=None, alias="absorbedRoleHint")
    # 재감수 대기 차수(감수 19차 — 절차 가드): 구조가 변경된 reviewed 항목은 자동
    # 강등(reviewed:false)되고 이 필드에 대기 차수를 기록한다. 감수 승인 시 재승격하며
    # 이 필드를 지운다. reviewed:true와 동시 존재 금지(lint).
    review_pending: str | None = Field(default=None, alias="reviewPending")
    # scope별 재감수 대기(감수 31차) — 항목 전체 강등 없이 특정 scope만 대기 표시
    # (예: role 변경 → shadow_scoring만 강등, shadow_structure 감수는 유지).
    review_pending_scopes: list[str] = Field(
        alias="reviewPendingScopes", default_factory=list,
    )
    # 현실 효과 role(감수 31차 — compound·교차 도메인 dedup의 SSOT).
    # 문맥별 분화가 필요한 항목은 ByContext(스키마 지원 — 저작·소비는 감수 질문).
    normalized_effect_role: str | None = Field(
        default=None, alias="normalizedEffectRole",
    )
    normalized_effect_role_by_context: dict[str, str] = Field(
        alias="normalizedEffectRoleByContext", default_factory=dict,
    )
    # 대운 교운기 민감도(감수 36차 — R1-T): 교운기는 새 원인·노출·persistence가
    # 아니라 **이미 성립한 사건 구조의 시점 활성도 modifier**다. 전환성(직업·주거·
    # 관계·계약/선발 결과·역할 기반 변화)=medium·high, 잠재 취약성·문서 점검·구조
    # 배경=none·low. vulnerability는 none 강제(lint).
    transition_sensitivity: str = Field(
        default="none", alias="transitionSensitivity",
    )
    # 민감도 판정 근거 메모(감수 38차 — 상태 전환성 기준의 개별 판정 기록.
    # 해시 비대상 주석: high 유지·조정의 근거를 사전에 남겨 감수 추적).
    transition_sensitivity_note: str | None = Field(
        default=None, alias="transitionSensitivityNote",
    )
    # primary ownership 사전 계약(감수 39차 — R2-c). 전 항목 필수(lint) —
    # _DOMAIN_AXIS_EPISODE proxy를 대체하는 SSOT. selection scope 해시 편입:
    # 변경 시 shadow_selection만 자동 pending(structure·scoring·temporal 유지).
    primary_ownership: RiskPrimaryOwnership | None = Field(
        default=None, alias="primaryOwnership",
    )

    @model_validator(mode="after")
    def _validate_item(self) -> RiskItem:
        if self.kind not in ("pressure", "vulnerability", "incident_risk"):
            raise ValueError(f"kind 값 오류: {self.kind} ({self.risk_id})")
        if len(set(self.review_scopes)) != len(self.review_scopes):
            raise ValueError(f"reviewScopes 중복: {self.risk_id}")
        for scope in self.review_scopes:
            if scope not in _RISK_REVIEW_SCOPES:
                raise ValueError(f"reviewScopes 값 오류: {scope} ({self.risk_id})")
        for scope in (*self.review_versions, *self.review_hashes):
            if scope not in self.review_scopes:
                raise ValueError(
                    f"review 메타에 미감수 scope 기록: {scope} ({self.risk_id})"
                )
        if self.domain not in _RISK_ID_PREFIX:
            raise ValueError(f"domain 값 오류: {self.domain} ({self.risk_id})")
        for d in self.related_domains:
            if d not in _RISK_ID_PREFIX:
                raise ValueError(f"relatedDomains 값 오류: {d} ({self.risk_id})")
            if d == self.domain:
                raise ValueError(f"relatedDomains에 자기 도메인 포함: {self.risk_id}")
        if self.claim_ceiling is not None and self.claim_ceiling not in _RISK_CLAIM_CEILINGS:
            raise ValueError(f"claimCeiling 값 오류: {self.claim_ceiling} ({self.risk_id})")
        for mode in self.applicable_selection_modes:
            if mode not in _RISK_SELECTION_MODES:
                raise ValueError(
                    f"applicableSelectionModes 값 오류: {mode} ({self.risk_id})"
                )
        for stage in self.applicable_selection_stages:
            if stage not in _RISK_SELECTION_STAGES:
                raise ValueError(
                    f"applicableSelectionStages 값 오류: {stage} ({self.risk_id})"
                )
        for tt in self.applicable_target_types:
            if tt not in _RISK_TARGET_TYPES:
                raise ValueError(
                    f"applicableTargetTypes 값 오류: {tt} ({self.risk_id})"
                )
        for mt in self.applicable_mobility_target_types:
            if mt not in _RISK_MOBILITY_TARGET_TYPES:
                raise ValueError(
                    f"applicableMobilityTargetTypes 값 오류: {mt} ({self.risk_id})"
                )
        for ms in self.applicable_mobility_stages:
            if ms not in _RISK_MOBILITY_STAGES:
                raise ValueError(
                    f"applicableMobilityStages 값 오류: {ms} ({self.risk_id})"
                )
        for lt in self.applicable_legal_target_types:
            if lt not in _RISK_LEGAL_TARGET_TYPES:
                raise ValueError(
                    f"applicableLegalTargetTypes 값 오류: {lt} ({self.risk_id})"
                )
        for ls in self.applicable_legal_stages:
            if ls not in _RISK_LEGAL_STAGES:
                raise ValueError(
                    f"applicableLegalStages 값 오류: {ls} ({self.risk_id})"
                )
        for ht in self.applicable_health_context_types:
            if ht not in _RISK_HEALTH_CONTEXT_TYPES:
                raise ValueError(
                    f"applicableHealthContextTypes 값 오류: {ht} ({self.risk_id})"
                )
        for role in self.applicable_relationship_roles:
            if role not in _RISK_RELATIONSHIP_ROLES:
                raise ValueError(
                    f"applicableRelationshipRoles 값 오류: {role} ({self.risk_id})"
                )
        if (
            self.absorbed_role_hint is not None
            and self.absorbed_role_hint not in _RISK_ABSORBED_ROLES
        ):
            raise ValueError(
                f"absorbedRoleHint 값 오류: {self.absorbed_role_hint} ({self.risk_id})"
            )
        for scope in self.review_pending_scopes:
            if scope not in _RISK_REVIEW_SCOPES:
                raise ValueError(
                    f"reviewPendingScopes 값 오류: {scope} ({self.risk_id})"
                )
        # normalized effect role(감수 31차): enum 외 금지 + kind 값과 혼동 금지
        # (pressure/vulnerability/incident_risk는 효과가 아니라 표현 성격).
        roles: list[str | None] = [
            self.normalized_effect_role,
            *self.normalized_effect_role_by_context.values(),
        ]
        if self.normalized_effect_role_by_context:
            if self.normalized_effect_role is None:
                raise ValueError(
                    f"normalizedEffectRoleByContext는 base role 필수(항상 해소 "
                    f"보장): {self.risk_id}"
                )
            for ctx_key in self.normalized_effect_role_by_context:
                # 현 소비 축은 건강 컨텍스트뿐(감수 32차 — 타 축 확장 시 갱신).
                if ctx_key not in _RISK_HEALTH_CONTEXT_TYPES:
                    raise ValueError(
                        f"normalizedEffectRoleByContext key 오류: {ctx_key} "
                        f"({self.risk_id})"
                    )
        if self.transition_sensitivity not in ("none", "low", "medium", "high"):
            raise ValueError(
                f"transitionSensitivity 값 오류: {self.transition_sensitivity} "
                f"({self.risk_id})"
            )
        # 감수 39차 lint: **reviewed 항목 전원** ownership 계약 존재(감수 문구
        # 그대로 — 합성/미감수 항목은 저작 단계라 강제하지 않음).
        if self.reviewed and self.primary_ownership is None:
            raise ValueError(f"primaryOwnership 누락(감수 39차 — reviewed"
                             f" 항목 필수): {self.risk_id}")
        own = self.primary_ownership
        if own is not None:
            if own.axis not in _OWNERSHIP_AXES:
                raise ValueError(f"primaryOwnership.axis 값 오류: {own.axis}"
                                 f" ({self.risk_id})")
            if own.axis == "none" and (own.target_types or own.stages):
                raise ValueError(
                    f"axis=none에 targetTypes/stages 불가: {self.risk_id}")
            _own_applicable = {
                "selection": (self.applicable_target_types,
                              self.applicable_selection_stages),
                "mobility": (self.applicable_mobility_target_types,
                             self.applicable_mobility_stages),
                "legal": (self.applicable_legal_target_types,
                          self.applicable_legal_stages),
            }
            if own.axis in _own_applicable:
                types_all, stages_all = _own_applicable[own.axis]
                if own.target_types and types_all and not (
                        set(own.target_types) <= set(types_all)):
                    raise ValueError(f"primaryOwnership.targetTypes가"
                                     f" applicable 목록 밖: {self.risk_id}")
                if own.stages and stages_all and not (
                        set(own.stages) <= set(stages_all)):
                    raise ValueError(f"primaryOwnership.stages가 applicable"
                                     f" 목록 밖: {self.risk_id}")
        if self.kind == "vulnerability" and self.transition_sensitivity != "none":
            raise ValueError(
                f"vulnerability는 transitionSensitivity=none 필수(교운기가 잠재 "
                f"취약성을 증폭 금지): {self.risk_id}"
            )
        for effect_role in roles:
            if effect_role is None:
                continue
            if effect_role in ("pressure", "vulnerability", "incident_risk"):
                raise ValueError(
                    f"normalizedEffectRole에 kind 값 사용 금지: {effect_role} "
                    f"({self.risk_id})"
                )
            if effect_role not in _RISK_EFFECT_ROLES:
                raise ValueError(
                    f"normalizedEffectRole 값 오류: {effect_role} ({self.risk_id})"
                )
        return self


# 해시 스키마 버전 — 해시 대상 구성이 바뀌면 올린다(공백·키 순서 무관 canonical 직렬화).
# v3(감수 7차): specificityRank를 scoring에서 제거 — 대표·흡수 우선순위는 selection 소관,
# scoring은 위험도 prior(baseImpact)만. 매처 의미론 변경 감지(reviewEnvironmentVersion/
# reviewDependencyHash)는 R1 전 도입 예정.
# v4(감수 8차): 후보 상태를 바꾸는 exposurePolicy 필드(requirement·unknown/denied/
# notApplicable action·fallbackRiskId)를 structure 해시에 편입 — deniedAction 변경으로
# active 밀도가 변하는데 구조 감수 해시가 유지되는 구멍 차단. claimCeilingWhenUnknown은
# 표현 정책이라 exposure 해시 유지.
# v5(감수 16차): ①적용 가능성 축(applicableSelectionModes/Stages/TargetTypes/
# RelationshipRoles)을 structure 해시에 편입 — 축이 MISMATCHED→BLOCKED를 만드는 구조적
# 상태 재료인데 어느 해시에도 없던 구멍 차단(v4의 exposurePolicy와 같은 원칙).
# ②requiresFinancialTie/SharedResponsibility(노출 유도 상태 재료)를 structure 해시에,
# ③absorbedRoleHint(흡수 역할 — 대표·흡수 소관)를 selection 해시에 편입.
# v6(감수 18차): 이동 축(applicableMobilityTargetTypes/Stages)·이동 실질 조건
# (requiresRepairResponsibility/CommuteDependency/VehicleExposure)을 structure 해시에
# 편입 — v5와 같은 원칙(BLOCKED·노출 상태 재료는 구조 감수 대상).
# v7(감수 21차): 건강 축(applicableHealthContextTypes)·건강 실질 조건(requiresExisting
# Condition/TreatmentProcess/RecoveryProcess/PhysicalDemand)을 structure 해시에 편입.
# v8(감수 23차): 법적 절차 축(applicableLegalTargetTypes/Stages)·법적 실질 조건
# (requiresExistingDispute/Litigation)을 structure 해시에 편입.
# v10(감수 36→37차 — R1-T 절차 교정): transitionSensitivity는 **shadow_temporal
# scope**(신설) 본문 — 미확정 temporal 설정이 기 감수된 shadow_scoring을 오염하지
# 않는다(값 변경=shadow_temporal만 강등, scoring·structure 불변).
# v9(감수 31차 — R1-c2): shadow_scoring scope 신설 — normalizedEffectRole(+ByContext)
# ·baseImpact를 그 해시 본문으로. role은 compound·교차 도메인 dedup의 감수 필드라
# 값 변경 시 shadow_scoring만 자동 강등된다(shadow_structure는 유지 — 후보 생성·
# 적격성 본문은 불변). 스탬프에는 scoring_config_hash·cause_semantics_hash도
# 별도 키로 병기(risk_scoring 소관 — 가중·registry 변경 감지).
_RISK_HASH_SCHEMA_VERSION = 10
# 매처·억제 의미론 버전(감수 9차 도입) — matcher/eligibility/cause atom/suppression의
# 의미가 바뀔 때 올린다. reviewed 항목은 감수 당시 이 값을 스탬프하며, 불일치 시 lint
# 실패(사전 JSON이 그대로여도 엔진 의미가 바뀌면 재감수 대상).
# r0.5.4: 흡수 대표 우선순위에 노출 적격성 추가 + 관계 대상 서명 정규화(궁위·자리·글자·십성).
# r0.5.5: 증거 계약 requiresLinkedTargets — 역할 활성과 부담 shape가 같은 대상/연결된
# 원인에 속해야 적격(무관 신호의 느슨한 조합 차단, 감수 11차).
# r0.5.6: SelectionContext(mode/stage/target_type) 3상태(MATCHED/UNKNOWN/MISMATCHED)를
# 엔진 적격성에 실제 소비 + stage-aware suppression + 소유권 차단(감수 14차 C3-d).
# r0.5.7(감수 16·17차 — REL 차수): RelationshipContext(역할·target_id·관계별 노출·실질
# 조건)를 적격성에 소비 — 관계 항목의 유효 노출은 전역 파라미터가 아니라 매칭 컨텍스트
# 에서 유도. 억제는 relationship 도메인에서 family를 넘어 '같은 상대(target_id·역할)'
# 기준으로 확장(감정충돌·오해·신뢰·거리감의 동일 원인 확산을 대표 1건+보조 역할로 수렴).
# 17차 확정: ①대표 선택은 사전 순서 무관 결정적 비교자(노출 적격→구체 상대→역할 특정→
# 특이도→risk_id) ②REL cross-family 흡수는 absorbedRoleHint 명시 항목 + 같은 target_id
# 또는 관계 사실(relation 원자) 공유 필수(십성 유입 공유만으로 다른 상대 수렴 금지)
# ③역할 특정 항목의 UNKNOWN 조건부 노출은 alignment=matched(관계 확인·질문 대상)에서만.
# r0.5.8(감수 18차 — MOV 차수): MobilityContext(target_type·stage 축, 이동 실질 조건)를
# 적격성에 소비 — UNKNOWN 축은 selection과 동일한 하드 비노출. 현실 대상 수렴 도메인을
# relationship→{relationship, relocation}으로 확장(같은 이동 episode의 일정 차질·적응
# 부담을 대표 1건+보조 역할로 수렴 — relation 원자 공유+absorbedRoleHint 게이트 동일).
# r0.5.9(감수 21차 — HLT 차수): HealthContext(context_type 축·건강 실질 조건 4종·
# health_episode_id)를 적격성에 소비 — 건강 질문·명리 신호만으로 질병·치료·신체 부위를
# 만들지 않는다. 수렴 도메인에 health_safety 추가(같은 건강 episode 수렴 — relation
# 원자·hint 게이트 동일). 이동과 동일한 UNKNOWN 차등(구체 항목 비노출/일반 조건부).
# r0.5.10(감수 23차 — LEG 재검토): LegalProcessContext(target·stage 축·process
# episode·기존 분쟁/소송 조건)를 적격성에 소비. 수렴 도메인에 contract_legal 추가
# (같은 process episode의 문서·지연·검토 취약을 대표 1건+보조로 수렴).
# r0.5.11(감수 23차 커밋 조건 — 데굴님 검토 반영): ①vulnerability 대표 금지 일반화 —
# 단독 노출 없음(r0.5.10)에 더해 어느 도메인에서도 다른 후보를 흡수하는 대표가 될 수
# 없다(RCW 역할 보장 목록의 기계 강제 — 배경 근거 전용) ②legal stage 'closed' 명시
# opt-in — 항목 stage 목록에 없으면 종결 절차 컨텍스트로 신규 후보 생성 불가
# ③legal stage 'active_contract' 신설(협상 중 미성립≠진행 중 계약).
# r0.5.12(감수 25차 — SEL-e): SelectionContext 단수→복수 episode(selection_episode_
# id·exposure·is_question_target 기본 True=단수 시절 질문 대상 의미 보존). 후보
# identity에 selection episode 편입, episode별 CAR-SEL 소유권(mismatch의 episode 간
# 전파 금지 — 호환 episode 우선), 같은 유형 복수 episode 병존(examination_1/2),
# 결정적 병합+보완(축별 명시 값 1개) vs 명시 충돌=CONTEXT_CONFLICT(구조 보존·비노출·
# 위생 로그), 서로 다른 선발 episode 간 자동 흡수 금지. 단수 selection_context와
# [ctx]는 결과 동일(하위 호환 어댑터).
RISK_REVIEW_ENVIRONMENT_VERSION = "risk-engine-r0.5.12"


def risk_scope_hash(item: RiskItem, scope: str) -> str:
    """감수 범위별 본문 해시 — 범위별 감수 무효화 가드(감수 6차).

    범위별 해시 대상: shadow_structure=kind·룰 4종·minimumEvidence·evidenceContract·
    상태 변경 exposure 조건·적용 가능성 축(v5) / scoring=baseImpact(등급·가중 재료) /
    selection=riskFamily·relatedDomains·crossDomainEffects·specificityRank·
    absorbedRoleHint(흡수·소유권) / exposure=manifestations·claim 정책·exposurePolicy.
    결정적이며 키 순서·공백에 무관하다.
    """
    if scope == "shadow_structure":
        body: dict = {
            "kind": item.kind,
            "triggerRules": [r.model_dump(by_alias=True, exclude_none=True)
                             for r in item.trigger_rules],
            "amplifierRules": [r.model_dump(by_alias=True, exclude_none=True)
                               for r in item.amplifier_rules],
            "mitigatorRules": [r.model_dump(by_alias=True, exclude_none=True)
                               for r in item.mitigator_rules],
            "blockerRules": [r.model_dump(by_alias=True, exclude_none=True)
                             for r in item.blocker_rules],
            "minimumEvidence": item.minimum_evidence.model_dump(by_alias=True),
            "evidenceContract": (
                item.evidence_contract.model_dump(by_alias=True, exclude_none=True)
                if item.evidence_contract is not None else None
            ),
            # 상태 변경 exposurePolicy 필드 — 구조적 적격성(BLOCKED 등)을 바꾸므로
            # structure 감수 대상(v4). 관계 실질 조건(v5)도 유효 노출 상태를 바꾼다.
            "exposureEligibility": (
                {
                    "requirement": item.exposure_policy.requirement,
                    "unknownAction": item.exposure_policy.unknown_action,
                    "deniedAction": item.exposure_policy.denied_action,
                    "notApplicableAction": item.exposure_policy.not_applicable_action,
                    "fallbackRiskId": item.exposure_policy.fallback_risk_id,
                    "requiresFinancialTie": item.exposure_policy.requires_financial_tie,
                    "requiresSharedResponsibility": (
                        item.exposure_policy.requires_shared_responsibility
                    ),
                    "requiresRepairResponsibility": (
                        item.exposure_policy.requires_repair_responsibility
                    ),
                    "requiresCommuteDependency": (
                        item.exposure_policy.requires_commute_dependency
                    ),
                    "requiresVehicleExposure": (
                        item.exposure_policy.requires_vehicle_exposure
                    ),
                    "requiresExistingDispute": (
                        item.exposure_policy.requires_existing_dispute
                    ),
                    "requiresExistingLitigation": (
                        item.exposure_policy.requires_existing_litigation
                    ),
                    "requiresExistingCondition": (
                        item.exposure_policy.requires_existing_condition
                    ),
                    "requiresTreatmentProcess": (
                        item.exposure_policy.requires_treatment_process
                    ),
                    "requiresRecoveryProcess": (
                        item.exposure_policy.requires_recovery_process
                    ),
                    "requiresPhysicalDemand": (
                        item.exposure_policy.requires_physical_demand
                    ),
                }
                if item.exposure_policy is not None else None
            ),
            # 적용 가능성 축(v5·v6) — MISMATCHED→BLOCKED의 재료(축 변경=구조 재감수).
            "applicability": {
                "selectionModes": sorted(item.applicable_selection_modes),
                "selectionStages": sorted(item.applicable_selection_stages),
                "targetTypes": sorted(item.applicable_target_types),
                "relationshipRoles": sorted(item.applicable_relationship_roles),
                "mobilityTargetTypes": sorted(item.applicable_mobility_target_types),
                "mobilityStages": sorted(item.applicable_mobility_stages),
                "healthContextTypes": sorted(item.applicable_health_context_types),
                "legalTargetTypes": sorted(item.applicable_legal_target_types),
                "legalStages": sorted(item.applicable_legal_stages),
            },
        }
    elif scope == "shadow_scoring":
        # 점수 의미 감수(감수 31차) — 효과 role SSOT + 점수 prior. 공식·가중은
        # scoring_config_hash/cause_semantics_hash가 스탬프에 병기된다.
        body = {
            "normalizedEffectRole": item.normalized_effect_role,
            "normalizedEffectRoleByContext": dict(sorted(
                item.normalized_effect_role_by_context.items())),
            "baseImpact": item.base_impact,
        }
    elif scope == "shadow_temporal":
        # 교운기 감수(감수 37차 — scope 분리): 민감도는 temporal 정책 감수
        # 대상이며 transition_policy_hash(계수·MAX_BONUS·커널 참조)와 병기된다.
        body = {"transitionSensitivity": item.transition_sensitivity}
    elif scope == "scoring":
        body = {"baseImpact": item.base_impact}
    elif scope in ("selection", "shadow_selection"):
        # shadow_selection(감수 40차 스탬프 명칭)과 legacy "selection"은 같은
        # 본문 — scope 문자열이 canonical에 들어가므로 해시는 서로 다르다.
        body = {
            "riskFamily": item.risk_family,
            "relatedDomains": sorted(item.related_domains),
            "crossDomainEffects": sorted(item.cross_domain_effects),
            "specificityRank": item.specificity_rank,
            "absorbedRoleHint": item.absorbed_role_hint,  # 흡수 역할(v5)
            # primary ownership 계약(감수 39차 — R2-c): 변경=shadow_selection
            # 자동 pending. 미스탬프 scope 확장이라 스키마 v10 유지.
            "primaryOwnership": (item.primary_ownership.model_dump(
                by_alias=True, exclude_none=True)
                if item.primary_ownership is not None else None),
        }
    elif scope in ("exposure", "shadow_presentation"):
        # shadow_presentation(감수 41차 — R3 감수 명칭)과 legacy "exposure"는
        # 같은 본문(표현 계약: manifestations·claim 정책·상한·노출 정책).
        body = {
            "manifestations": [m.model_dump(by_alias=True) for m in item.manifestations],
            "prohibitedClaims": sorted(item.prohibited_claims),
            "allowedClaimScope": sorted(item.allowed_claim_scope),
            "claimCeiling": item.claim_ceiling,
            "exposurePolicy": (
                item.exposure_policy.model_dump(by_alias=True, exclude_none=True)
                if item.exposure_policy is not None else None
            ),
        }
    else:
        raise ValueError(f"미지원 감수 범위: {scope}")
    canonical = json.dumps(
        {"hashSchemaVersion": _RISK_HASH_SCHEMA_VERSION, "scope": scope, "body": body},
        ensure_ascii=False, sort_keys=True,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]


def risk_rule_hash(item: RiskItem) -> str:
    """shadow_structure 범위 해시(하위 호환 별칭)."""
    return risk_scope_hash(item, "shadow_structure")


class OpportunityRuleSpec(_AliasModel):
    """opportunities/<domain>.json 룰 1건 — 조건 전부 AND(opportunity_engine 규칙 문법)."""

    model_config = ConfigDict(populate_by_name=True, extra="forbid")

    id: str
    strength: float | None = None
    polarity_role_in: list[str] | None = Field(default=None, alias="polarityRoleIn")
    ten_god: str | None = Field(default=None, alias="tenGod")
    ten_god_group: str | None = Field(default=None, alias="tenGodGroup")
    ten_god_group2: str | None = Field(default=None, alias="tenGodGroup2")
    rooted: bool | None = None
    relation: str | None = None
    relation_palace: str | None = Field(default=None, alias="relationPalace")
    relation_target_ten_god_group: str | None = Field(
        default=None, alias="relationTargetTenGodGroup",
    )
    void_state: str | None = Field(default=None, alias="voidState")
    hap_mitigation: str | None = Field(default=None, alias="hapMitigation")
    structure: str | None = None
    twelve_stage_in: list[str] | None = Field(default=None, alias="twelveStageIn")
    luck_grade_in: list[str] | None = Field(default=None, alias="luckGradeIn")
    yeokma: bool | None = None
    reason_prefix: str | None = Field(default=None, alias="reasonPrefix")


class OpportunityManifestation(_AliasModel):
    id: str
    ko: str


class OpportunityItem(_AliasModel):
    """기회·호전 사전 항목 — 위험 사전의 긍정 대칭(P1, 2026-09-18)."""

    opportunity_id: str = Field(alias="opportunityId")
    domain: str
    kind: Literal["opportunity", "achievement", "maintenance", "relief"]
    family: str
    base_value: float = Field(alias="baseValue", ge=0.0, le=1.0)
    trigger_rules: list[OpportunityRuleSpec] = Field(alias="triggerRules", min_length=1)
    amplifier_rules: list[OpportunityRuleSpec] = Field(default_factory=list, alias="amplifierRules")
    dampener_rules: list[OpportunityRuleSpec] = Field(default_factory=list, alias="dampenerRules")
    minimum_triggers: int = Field(default=1, alias="minimumTriggers", ge=1)
    manifestations: list[OpportunityManifestation] = Field(min_length=1)
    allowed_claim_scope: list[str] = Field(default_factory=list, alias="allowedClaimScope")
    prohibited_claims: list[str] = Field(default_factory=list, alias="prohibitedClaims")
    note: str = ""
    reviewed: bool = False


class OpportunityMappingFile(_AliasModel):
    version: str
    domain: str
    reviewed: bool = False
    purpose: str = ""
    items: list[OpportunityItem]


class RiskMappingFile(_AliasModel):
    version: str
    domain: str
    items: list[RiskItem]


# family 단위 보조 증폭 층(P2, 2026-09-18 데굴님 결정) — 위험 사전 항목(reviewHashes로 잠김)을
# 건드리지 않고, 흉 극성과 동반된 신살·구조·합 배경을 family/risk_id 단위 AMPLIFIER 근거로
# 덧붙인다. 신살 단독 트리거 금지(polarityRoleIn 필수 — 흉 극성 GI/GI_STRONG/HAN_BAD만).
AUX_ADVERSE_POLARITY_ROLES: frozenset[str] = frozenset({"GI", "GI_STRONG", "HAN_BAD"})
AUX_STRUCTURE_FLAGS: frozenset[str] = frozenset({
    "luck_gaedu", "luck_jeolgak", "chunggeun_useful", "tonggwan_absent",
    "rescue_damaged", "special_breach",
    "life_branch_clash",  # 사생지(寅申巳亥) 충(2026-10-15, 교재 기타절)
})
AUX_HAP_FLAGS: frozenset[str] = frozenset({
    "stem_harmed", "branch_harmed", "stem_mitigated", "branch_mitigated",
})


class RiskAuxiliaryAmplifierItem(_AliasModel):
    """보조 증폭 항목 1건 — 조건 종류 사이 AND, 목록 안 OR. 극성 조건은 필수."""

    id: str
    risk_family_in: list[str] = Field(default_factory=list, alias="riskFamilyIn")
    risk_id_in: list[str] = Field(default_factory=list, alias="riskIdIn")
    polarity_role_in: list[str] = Field(alias="polarityRoleIn")
    natal_sinsal_in: list[str] = Field(default_factory=list, alias="natalSinsalIn")
    luck_sinsal_in: list[str] = Field(default_factory=list, alias="luckSinsalIn")
    structure_in: list[str] = Field(default_factory=list, alias="structureIn")
    hap_in: list[str] = Field(default_factory=list, alias="hapIn")
    strength: float = Field(ge=0.0, le=1.0)
    label_ko: str = Field(alias="labelKo")  # LLM 노출 라벨(완곡 — 신살 단정 금지)
    note: str = ""
    reviewed: bool = False


class RiskAuxiliaryAmplifierFile(_AliasModel):
    version: str
    purpose: str = ""
    items: list[RiskAuxiliaryAmplifierItem]


class FavorabilityRulesFile(_AliasModel):
    version: str
    items: list[FavorabilityRule]


class EventFormSpec(_AliasModel):
    """event_forms.json 발현 형태 1건."""

    name: str
    prob: float = Field(ge=0.0, le=1.0)


class EventFormsItem(_AliasModel):
    """event_forms.json 사건 키 1건 — prob 합 ≤ 1.0(초과분은 로더가 정규화하나 사전은 ≤1로 유지)."""

    event_key: str = Field(alias="eventKey")
    forms: list[EventFormSpec] = Field(min_length=1)
    reviewed: bool = False


class EventFormsFile(_AliasModel):
    version: str
    note: str = ""
    items: list[EventFormsItem]


class ProcessTypeMatch(_AliasModel):
    """공통 사건 유형 결정론 분류 규칙(event_process_types.json)."""

    reason_prefixes: list[str] = Field(default_factory=list)
    signal_keywords: list[str] = Field(default_factory=list)
    event_keys: list[str] = Field(default_factory=list)
    favorability: str = "any"  # any | adverse | favorable


class ProcessTypeSpec(_AliasModel):
    """공통 사건 유형 1건 — 사건 라벨·길흉 확정이 아니라 '어떤 종류의 문제/개선'인지."""

    id: str
    name_ko: str
    valence: str  # negative | positive | neutral
    description: str
    examples: list[str] = Field(default_factory=list)
    linked_actions: list[str] = Field(default_factory=list)
    match: ProcessTypeMatch = Field(default_factory=ProcessTypeMatch)
    loss_is_conclusion: bool = False
    reviewed: bool = False


class EventProcessTypesFile(_AliasModel):
    schema_: str = Field(alias="schema")
    version: str
    reviewed: bool = False
    purpose: str = ""
    match_rules: str = ""
    stage_model: dict = Field(default_factory=dict)
    items: list[ProcessTypeSpec]


class LifeEventArea(_AliasModel):
    id: str
    name_ko: str
    negative_events: list[str] = Field(default_factory=list)
    positive_events: list[str] = Field(default_factory=list)


class PerceivedToObservable(_AliasModel):
    perceived: str
    observable: str


class LifeEventLexiconFile(_AliasModel):
    """life_event_lexicon.json — 관찰 가능 사건 어휘·체감 번역 표·단계 사례(서술 어휘 SSOT)."""

    schema_: str = Field(alias="schema")
    version: str
    reviewed: bool = False
    purpose: str = ""
    areas: list[LifeEventArea]
    perceived_to_observable: list[PerceivedToObservable] = Field(default_factory=list)
    stage_examples: dict = Field(default_factory=dict)
    improvement_to_positive: list[dict] = Field(default_factory=list)
    daily_domain_to_area: dict[str, str] = Field(default_factory=dict)
    separation_rules: list[str] = Field(default_factory=list)


class UnseongStageSpec(_AliasModel):
    """십이운성 한 단계의 성향 계수 (common/twelve_unseong_groups.json).

    수치는 modifier 전용(주 트리거 금지 — 2026-06-12 사용자 스펙 scoring_policy).
    """

    group: str  # '성장기'/'왕성기'/'쇠퇴기'/'재생기'
    phase_type: str = Field(alias="phaseType")
    keywords: list[str] = Field(min_length=1)
    stability: float = Field(ge=0.0, le=1.0)
    change_drive: float = Field(alias="changeDrive", ge=0.0, le=1.0)
    career_change_bias: float = Field(alias="careerChangeBias", ge=-1.0, le=1.0)
    relocation_bias: float = Field(alias="relocationBias", ge=-1.0, le=1.0)
    relationship_bias: float = Field(alias="relationshipBias", ge=-1.0, le=1.0)


class UnseongGroupSpec(_AliasModel):
    """십이운성 그룹(생애 주기 4단계) 정의."""

    members: list[str] = Field(min_length=1)
    meaning: str
    default_change_modifier: float = Field(alias="defaultChangeModifier", ge=-1.0, le=1.0)


class TwelveUnseongGroupsFile(_AliasModel):
    version: str
    stages: dict[str, UnseongStageSpec]
    groups: dict[str, UnseongGroupSpec]
    reviewed: bool


class TenGodEventItem(_AliasModel):
    """미발동 글자 기본 가감의 십성별 대표 이벤트 (common/ten_god_events.json).

    2026-06-12 사용자 원칙: 관계(합충형파해 등)·룰에 기여하지 않은 운 글자도
    용희기구한 역할에 따라 그 십성의 대표 이벤트에 가감한다(가중은 favorability_rules
    modifier 재사용 — 발동 신호보다 항상 작음).
    """

    ten_god: str = Field(alias="tenGod")
    event: str  # 구키 허용(레거시 ten_god_events.json)
    reviewed: bool


class TenGodEventsFile(_AliasModel):
    version: str
    reviewed: bool
    note: str = ""
    items: list[TenGodEventItem]


# ── 이사 고도화(Phase R1, docs/02·09) ────────────────────────────

_RISK_LEVELS = ("low", "medium_low", "medium", "high")


class RelocationTenGodItem(_AliasModel):
    """십성별 이사 분류 항목 (interpretations/relocation_ten_gods.json).

    이사 발생은 합·충·역마·재관 자극이 보고(events/relocation.json), 십성은 이사의
    이유·집 성격·리스크를 분류한다(절대원칙 1·12 — 점수·날짜 미개입, 해석 라벨 전용).
    """

    ten_god: str = Field(alias="tenGod")
    group: str
    type: str
    move_reason: list[str] = Field(alias="moveReason", min_length=1)
    property_tendency: list[str] = Field(alias="propertyTendency", min_length=1)
    risk: list[str] = Field(min_length=1)
    required_checks: list[str] = Field(alias="requiredChecks", min_length=1)
    risk_level: str = Field(alias="riskLevel")
    main_question: str = Field(alias="mainQuestion")
    basis: str
    reviewed: bool

    @model_validator(mode="after")
    def _check_enums(self) -> RelocationTenGodItem:
        if self.risk_level not in _RISK_LEVELS:
            raise ValueError(f"riskLevel 값 오류: {self.risk_level} ({_RISK_LEVELS})")
        if self.group not in _TEN_GOD_GROUPS:
            raise ValueError(f"group 값 오류: {self.group} ({_TEN_GOD_GROUPS})")
        return self


class RelocationTenGodsFile(_AliasModel):
    version: str
    note: str | None = None
    items: list[RelocationTenGodItem] = Field(min_length=10, max_length=10)


class ContractDaySpec(_AliasModel):
    """계약일 점수표 (사용자 스펙 9·11장) — 천간 십성 비중 우세."""

    ko: str
    preferred_ten_gods: dict[str, int] = Field(alias="preferredTenGods")
    preferred_elements: dict[str, int] = Field(alias="preferredElements")
    avoid_ten_gods: dict[str, int] = Field(alias="avoidTenGods")
    branch_relations: dict[str, int] = Field(alias="branchRelations")
    weights: dict[str, float]


class MoveDaySpec(_AliasModel):
    """이삿날 점수표 (사용자 스펙 10·11장) — 지지 관계 비중 우세."""

    ko: str
    preferred_ten_gods: dict[str, int] = Field(alias="preferredTenGods")
    preferred_combinations: dict[str, int] = Field(alias="preferredCombinations")
    avoid_ten_gods: dict[str, int] = Field(alias="avoidTenGods")
    branch_relations: dict[str, int] = Field(alias="branchRelations")
    weights: dict[str, float]


class OfficeMoveSpec(_AliasModel):
    """사무실 이전 궁(월주 중심) 규격 (사용자 스펙 12장) — 데이터만, 엔진 배선 R4."""

    ko: str
    primary_palace: list[str] = Field(alias="primaryPalace", min_length=1)
    preferred_relations: list[str] = Field(alias="preferredRelations")
    avoid_relations: list[str] = Field(alias="avoidRelations")
    preferred_ten_gods: list[str] = Field(alias="preferredTenGods")
    avoid_ten_gods: list[str] = Field(alias="avoidTenGods")


class ChungPolicySpec(_AliasModel):
    """충 이중성 정책 (사용자 스펙 10장) — 탐지 긍정 / 택일 감점."""

    event_detection: str = Field(alias="eventDetection")
    date_selection: str = Field(alias="dateSelection")


class DateSelectionTenGodsFile(_AliasModel):
    """계약일·이삿날 분리 택일 점수표 (calendar/date_selection_ten_gods.json)."""

    version: str
    note: str | None = None
    contract_day: ContractDaySpec = Field(alias="contractDay")
    move_day: MoveDaySpec = Field(alias="moveDay")
    office_move: OfficeMoveSpec = Field(alias="officeMove")
    chung_policy: ChungPolicySpec = Field(alias="chungPolicy")
    reviewed: bool


# ── 지역 오행 엔진 사전(Phase P1, docs/12) ───────────────────────

_REGION_ELEMENTS_SET = {"木", "火", "土", "金", "水"}
_REGION_ROLE_KEYS = {"용신", "희신", "보완", "한신", "구신", "기신"}
# §5 기본 레이어. 의도별 가중(§7)은 P3 GIS 활성 레이어를 추가로 가질 수 있다.
_BASE_LAYER_KEYS = {
    "physical_geography", "landcover_hydro_forest", "hanja_place_name",
    "relative_direction", "fengshui_form", "phonetic_reading",
}
_INTENT_LAYER_KEYS = _BASE_LAYER_KEYS | {"modern_activity", "transport_access", "forest_water"}


class RegionHanjaToken(_AliasModel):
    """지명 한자 1자 → 오행 매핑 (region/region_hanja_tokens.json tokens)."""

    char: str = Field(min_length=1, max_length=1)
    element: str
    weight: float = Field(ge=0.0, le=1.0)


class RegionHanjaAlt(_AliasModel):
    """문맥 의존 글자의 보조 오행 — when 조건은 P3 GIS 신호로만 활성(docs/12 §4-2)."""

    element: str
    weight: float = Field(ge=0.0, le=1.0)
    when: str = Field(min_length=1)


class RegionHanjaContextRule(_AliasModel):
    """문맥 의존 글자(山/石/谷/田/浦/津) 규칙 — default_element만 P1 사용."""

    char: str = Field(min_length=1, max_length=1)
    default_element: str
    default_weight: float = Field(ge=0.0, le=1.0)
    alt: list[RegionHanjaAlt] = Field(default_factory=list)
    note: str = ""


class RegionHanjaTokensFile(_AliasModel):
    version: str
    reviewed: bool
    note: str | None = None
    tokens: list[RegionHanjaToken] = Field(min_length=1)
    context_rules: list[RegionHanjaContextRule] = Field(default_factory=list)


class RegionPhoneticInitial(_AliasModel):
    """초성 그룹 → 오행 (region/region_phonetic.json initials)."""

    initials: list[str] = Field(min_length=1)
    element: str


class RegionPhoneticFile(_AliasModel):
    version: str
    reviewed: bool
    note: str | None = None
    weight_cap: float = Field(gt=0.0, le=1.0)  # 음운 레이어 유효가중 절대 상한(D1)
    initials: list[RegionPhoneticInitial] = Field(min_length=1)


class RegionLayerWeightsFile(_AliasModel):
    version: str
    reviewed: bool
    note: str | None = None
    base: dict[str, float]
    intents: dict[str, dict[str, float]]


class RegionConfidenceBands(_AliasModel):
    unknown_below: float = Field(ge=0.0, le=1.0)
    weak_below: float = Field(ge=0.0, le=1.0)


class RegionDominanceSingle(_AliasModel):
    max_element_min: float = Field(ge=0.0, le=1.0)
    gap_min: float = Field(ge=0.0, le=1.0)
    confidence_min: float = Field(ge=0.0, le=1.0)


class RegionDominanceComposite(_AliasModel):
    top2_sum_min: float = Field(ge=0.0, le=1.0)
    gap_max: float = Field(ge=0.0, le=1.0)
    confidence_min: float = Field(ge=0.0, le=1.0)


class RegionMatchPenalty(_AliasModel):
    gisin_factor: float
    gusin_factor: float
    score_penalty_scale: float
    gisin_strong_threshold: float = Field(ge=0.0, le=1.0)
    gusin_strong_threshold: float = Field(ge=0.0, le=1.0)


class RegionConfidenceAdjust(_AliasModel):
    base: float = Field(ge=0.0, le=1.0)
    scale: float = Field(ge=0.0, le=1.0)


class RegionScoreCap(_AliasModel):
    confidence_below: float = Field(ge=0.0, le=1.0)
    max_score: int = Field(ge=0, le=100)


class RegionUserMatch(_AliasModel):
    role_scores: dict[str, float]
    penalty: RegionMatchPenalty
    confidence_adjust: RegionConfidenceAdjust
    score_caps: list[RegionScoreCap] = Field(min_length=1)


class RegionDominanceRulesFile(_AliasModel):
    version: str
    reviewed: bool
    note: str | None = None
    confidence_bands: RegionConfidenceBands
    single: RegionDominanceSingle
    composite: RegionDominanceComposite
    user_match: RegionUserMatch


# ── 지형 신호 규칙·feature(Phase P3, docs/12 §3-C·§4-1) ───────────

_GEO_LAYER_KEYS = {"physical_geography", "landcover_hydro_forest"}


class RegionGeoSignal(_AliasModel):
    """지형 feature 필드 → 오행 신호 1건 (region_geo_signal_rules.json signals)."""

    field: str
    layer: str
    element: str
    scale: float = Field(ge=0.0)
    alt_element: str | None = None
    alt_scale: float | None = Field(default=None, ge=0.0)
    norm: float | None = Field(default=None, gt=0.0)  # density·고도 정규화 제수
    is_bool: bool = False


class RegionGeoContextWhen(_AliasModel):
    """한자 문맥규칙 alt.when 조건 평가 기준(docs/12 §4-2)."""

    field: str
    min: float
    require_coast: bool = False


class RegionGeoLayerConfidence(_AliasModel):
    base: float = Field(ge=0.0, le=1.0)
    per_active_signal: float = Field(ge=0.0, le=1.0)
    max: float = Field(ge=0.0, le=1.0)
    active_min_value: float = Field(ge=0.0, le=1.0)


class RegionGeoSignalRulesFile(_AliasModel):
    version: str
    reviewed: bool
    note: str | None = None
    layer_confidence: RegionGeoLayerConfidence
    signals: list[RegionGeoSignal] = Field(min_length=1)
    context_when: dict[str, RegionGeoContextWhen] = Field(default_factory=dict)


class RegionGeoFeatureFile(_AliasModel):
    version: str
    reviewed: bool
    note: str | None = None
    items: list[RegionGeoFeature] = Field(default_factory=list)


_REGION_INTENT_KEYS = {"relocation", "career", "healing", "general"}


class RegionIntentWeightsFile(_AliasModel):
    """질문 의도별 레이어 가중 preset (region_intent_weights.json, P4-1)."""

    version: str
    reviewed: bool
    note: str | None = None
    phonetic_cap: float = Field(gt=0.0, le=1.0)
    intents: dict[str, dict[str, float]]


_GEO_FEATURE_TYPES = {
    "mountain_peak", "mountain_pass", "ridge_anchor", "valley_anchor", "river_anchor",
    "stream_anchor", "lake_centroid", "lake_boundary_anchor", "wetland_centroid",
    "coast_anchor", "port", "forest_patch", "park_green",
}


class RegionGeoDistanceBucket(_AliasModel):
    bucket: str
    max_m: float = Field(gt=0.0)
    influence: float = Field(ge=0.0, le=1.0)


class RegionGeoFeatureElementsFile(_AliasModel):
    """외부 지형 feature_type → 오행 + 거리 버킷 (region_geo_feature_elements.json, P4-Data)."""

    version: str
    reviewed: bool
    note: str | None = None
    elements: list[str]
    feature_type_rules: dict[str, dict[str, float]]
    distance_buckets: list[RegionGeoDistanceBucket] = Field(min_length=1)
    line_anchor_interval_m: dict[str, float] = Field(default_factory=dict)


# 상대 경로 → 스키마. 새 사전 추가 시 여기 등록해야 검증된다(미등록은 generic 검사만).
SCHEMA_BY_PATH: dict[str, type[BaseModel]] = {
    "common/stems.json": StemsFile,
    "common/branches.json": BranchesFile,
    "common/ten_gods.json": TenGodsFile,
    "common/elements.json": ElementsFile,
    "common/twelve_unseong_groups.json": TwelveUnseongGroupsFile,
    "common/ten_god_events.json": TenGodEventsFile,
    "relations.json": RelationsFile,
    "structure_patterns.json": StructurePatternDict,
    "direction_suggestions.json": DirectionSuggestionDict,
    "sinsal_direction.json": SinsalDirectionDict,
    "folk_taboo_direction.json": FolkTabooDict,
    "events/taxonomy.json": TaxonomyFile,
    "favorability_rules.json": FavorabilityRulesFile,
    "event_forms.json": EventFormsFile,
    "event_process_types.json": EventProcessTypesFile,
    "life_event_lexicon.json": LifeEventLexiconFile,
    "risk_auxiliary_amplifiers.json": RiskAuxiliaryAmplifierFile,
    "interpretations/ilju.json": IljuFile,
    "interpretations/ten_gods_text.json": TenGodsTextFile,
    "interpretations/twelve_stages_text.json": TwelveStagesTextFile,
    "interpretations/relation_palace_pairs_text.json": RelationPalacePairsFile,
    "interpretations/void_ten_god_text.json": VoidTenGodTextFile,
    "interpretations/strength_traits.json": StrengthTraitsFile,
    "interpretations/element_traits.json": ElementTraitsFile,
    "interpretations/element_ten_god_style.json": ElementTenGodStyleFile,
    "interpretations/element_pair_flow.json": ElementPairFlowFile,
    "interpretations/relation_ten_god_pairs.json": RelationTenGodPairsFile,
    "interpretations/ten_god_position_text.json": TenGodPositionTextFile,
    "interpretations/amjang_ten_god_text.json": AmjangTenGodTextFile,
    "interpretations/stem_pair_image.json": StemPairImageFile,
    "interpretations/marriage_decision_text.json": MarriageDecisionTextFile,
    "interpretations/water_dike_text.json": WaterDikeTextFile,
    "interpretations/execution_flow_text.json": ExecutionFlowTextFile,
    "interpretations/stem_phase_text.json": StemPhaseTextFile,
    "interpretations/luck_stem_role.json": LuckStemRoleFile,
    "interpretations/ilju_luck_relation.json": IljuLuckRelationFile,
    "interpretations/luck_pillar_pair.json": LuckPillarPairFile,
    "interpretations/spouse_palace_tendency.json": SpousePalaceTendencyFile,
    "interpretations/contrast_scenes.json": ContrastScenesFile,
    "interpretations/scene_bank.json": SceneBankFile,
    "interpretations/pair_bank.json": PairBankFile,
    "interpretations/flow_brief_text.json": FlowBriefFile,
    "interpretations/relations_text.json": RelationsTextFile,
    "interpretations/sinsal_text.json": SinsalTextFile,
    "interpretations/dohwa_text.json": DohwaTextFile,
    "interpretations/transit_peer_mobility_text.json": PeerMobilityTextFile,
    "interpretations/transit_role_event_text.json": RoleEventTextFile,
    "interpretations/career_exit_lecture_text.json": CareerExitTextFile,
    "interpretations/love_separation_lecture_text.json": LoveSeparationTextFile,
    "interpretations/marital_counsel_text.json": MaritalCounselTextFile,
    "interpretations/pair_cross_text.json": PairCrossTextFile,
    "interpretations/health_element_signs_text.json": HealthElementSignsFile,
    "interpretations/clash_relief_text.json": ClashReliefTextFile,
    "interpretations/wealth_lecture_text.json": WealthLectureTextFile,
    "interpretations/wealth_growth_text.json": WealthGrowthTextFile,
    "interpretations/luck_phase_text.json": LuckPhaseTextFile,
    "interpretations/stage_motion_text.json": StageMotionTextFile,
    "interpretations/hidden_latent_text.json": HiddenLatentTextFile,
    "interpretations/storage_gate_text.json": StorageGateTextFile,
    "interpretations/wealth_storage_text.json": WealthStorageTextFile,
    "interpretations/windfall_condition_text.json": WindfallConditionTextFile,
    "interpretations/exam_stage_traits.json": ExamStageTraitsFile,
    "interpretations/exam_form_lens.json": ExamFormLensFile,
    "interpretations/exam_caution_lens.json": ExamCautionLensFile,
    "interpretations/real_estate_deal_lens.json": RealEstateDealLensFile,
    "interpretations/study_structure.json": StudyStructureFile,
    "interpretations/axis_arrival_lens.json": AxisArrivalLensFile,
    "interpretations/year_sinsal_text.json": YearSinsalTextFile,
    "interpretations/relationship_tendency_text.json": RelationshipTendencyTextFile,
    "interpretations/daewoon_turn_text.json": DaewoonTurnTextFile,
    "interpretations/yearly_environment.json": YearlyEnvironmentFile,
    "interpretations/mobility_flow_text.json": MobilityFlowTextFile,
    "interpretations/pattern_transit_text.json": PatternTransitTextFile,
    "interpretations/ten_god_relations.json": TenGodRelationsFile,
    "interpretations/love_types.json": LoveTypesFile,
    "interpretations/ten_god_group_traits.json": TenGodGroupTraitsFile,
    "interpretations/repetition_text.json": RepetitionTextFile,
    "interpretations/stems_branches_text.json": StemsBranchesTextFile,
    "interpretations/favorability_text.json": FavorabilityTextFile,
    "interpretations/relocation_ten_gods.json": RelocationTenGodsFile,
    "interpretations/activity_keyword_map.json": ActivityKeywordMapFile,
    "interpretations/remedy_action_map.json": RemedyActionMapFile,
    "interpretations/ten_god_domain_interaction.json": TenGodDomainInteractionFile,
    "interpretations/deficiency_pair_questions.json": DeficiencyPairQuestionsFile,
    "calendar/date_selection_ten_gods.json": DateSelectionTenGodsFile,
    "terminology.json": TerminologyFile,
    "templates/interpretation.json": InterpretationTemplatesFile,
    "templates/prohibited_styles.json": ProhibitedStylesFile,
    "templates/ai_tell_patterns.json": AiTellPatternsFile,
    "region/region_hanja_tokens.json": RegionHanjaTokensFile,
    "region/region_phonetic.json": RegionPhoneticFile,
    "region/region_layer_weights.json": RegionLayerWeightsFile,
    "region/region_dominance_rules.json": RegionDominanceRulesFile,
    "region/region_geo_signal_rules.json": RegionGeoSignalRulesFile,
    "region/region_intent_weights.json": RegionIntentWeightsFile,
    "region/region_geo_feature_elements.json": RegionGeoFeatureElementsFile,
    "region/geo/region_geo_feature.sample.json": RegionGeoFeatureFile,
}
# events/<domain>.json (taxonomy 제외)은 신호→이벤트 매핑 스키마.
_EVENT_MAPPING_DIR = "events"
# risks/<domain>.json — 위험 이벤트 사전(RISK_ENGINE.md, EventKeyV2와 별도 risk_id 네임스페이스).
_RISK_MAPPING_DIR = "risks"
_OPPORTUNITY_MAPPING_DIR = "opportunities"


def schema_for(rel_path: str) -> type[BaseModel] | None:
    """상대 경로에 해당하는 스키마를 찾는다. 미등록 경로는 None."""
    if rel_path in SCHEMA_BY_PATH:
        return SCHEMA_BY_PATH[rel_path]
    parent = str(Path(rel_path).parent)
    if parent == _EVENT_MAPPING_DIR:
        return EventMappingFile
    if parent == _RISK_MAPPING_DIR:
        return RiskMappingFile
    if parent == _OPPORTUNITY_MAPPING_DIR:
        return OpportunityMappingFile
    return None


def validate_dictionaries(directory: Path) -> list[str]:
    """디렉토리 하위 사전을 스키마 검증하고 위반 메시지 목록을 반환한다(dict:validate)."""
    errors: list[str] = []
    # event_key 필드는 레거시 호환을 위해 str로 완화됐으므로, 유효성은 여기서 명시 검사한다
    # (21키 + 리맵 가능한 레거시 키 허용, 그 외 미등록은 위반).
    valid_keys = {str(k) for k in EventKey} | set(LEGACY_EVENT_KEY_MAP)
    for path in sorted(directory.rglob("*.json")):
        rel = str(path.relative_to(directory))
        schema = schema_for(rel)
        if schema is None:
            continue  # 미등록 사전은 generic 검사(스크립트)만 적용
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            schema.model_validate(data)
        except (json.JSONDecodeError, ValidationError) as exc:
            errors.append(f"{rel}: 스키마 위반 — {exc}")
            continue
        if rel == "events/taxonomy.json":
            for item in data.get("items", []):
                if item.get("eventKey") not in valid_keys:
                    errors.append(f"{rel}: 미등록 이벤트 키 — {item.get('eventKey')}")
        if rel == "event_forms.json":
            seen_keys: set[str] = set()
            for item in data.get("items", []):
                key = item.get("eventKey")
                if key not in valid_keys:
                    errors.append(f"{rel}: 미등록 이벤트 키 — {key}")
                if key in seen_keys:
                    errors.append(f"{rel}: 사건 키 중복 — {key}")
                seen_keys.add(key)
                if sum(f.get("prob", 0.0) for f in item.get("forms", [])) > 1.0 + 1e-9:
                    errors.append(f"{rel}: {key} prob 합 > 1.0")
        if rel == "risk_auxiliary_amplifiers.json":
            errors.extend(_lint_risk_auxiliary(directory, data))
        if rel == "event_process_types.json":
            ids = [item.get("id") for item in data.get("items", [])]
            dupes = sorted({i for i in ids if ids.count(i) > 1})
            if dupes:
                errors.append(f"{rel}: 유형 id 중복 — {dupes}")
            for item in data.get("items", []):
                for key in item.get("match", {}).get("event_keys", []):
                    if key not in valid_keys:
                        errors.append(f"{rel}: {item.get('id')} 미등록 이벤트 키 — {key}")
    return errors


def _lint_risk_auxiliary(directory: Path, data: dict) -> list[str]:
    """risk_auxiliary_amplifiers.json 충돌 — id 중복·흉 극성 필수·대상/배경 조건 필수·미등록 값."""
    rel = "risk_auxiliary_amplifiers.json"
    errors: list[str] = []
    families: set[str] = set()
    risk_ids: set[str] = set()
    for path in sorted((directory / _RISK_MAPPING_DIR).glob("*.json")):
        try:
            risk_data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for item in risk_data.get("items", []):
            risk_ids.add(str(item.get("riskId")))
            if item.get("riskFamily"):
                families.add(str(item["riskFamily"]))
    seen: set[str] = set()
    for item in data.get("items", []):
        iid = str(item.get("id"))
        if iid in seen:
            errors.append(f"{rel}: id 중복 — {iid}")
        seen.add(iid)
        roles = set(item.get("polarityRoleIn", []))
        if not roles or not roles <= AUX_ADVERSE_POLARITY_ROLES:
            errors.append(
                f"{rel}: {iid} polarityRoleIn은 흉 극성만 허용(비어 있으면 안 됨) — {sorted(roles)}"
            )
        if not item.get("riskFamilyIn") and not item.get("riskIdIn"):
            errors.append(f"{rel}: {iid} riskFamilyIn/riskIdIn 중 하나 필수")
        for fam in item.get("riskFamilyIn", []):
            if fam not in families:
                errors.append(f"{rel}: {iid} 미등록 riskFamily — {fam}")
        for rid in item.get("riskIdIn", []):
            if rid not in risk_ids:
                errors.append(f"{rel}: {iid} 미등록 riskId — {rid}")
        if not any(item.get(k) for k in ("natalSinsalIn", "luckSinsalIn", "structureIn", "hapIn")):
            errors.append(
                f"{rel}: {iid} 배경 조건(신살·구조·합) 중 하나 필수 — 극성 단독 증폭 금지"
            )
        bad_structure = set(item.get("structureIn", [])) - AUX_STRUCTURE_FLAGS
        if bad_structure:
            errors.append(f"{rel}: {iid} 미등록 structureIn — {sorted(bad_structure)}")
        bad_hap = set(item.get("hapIn", [])) - AUX_HAP_FLAGS
        if bad_hap:
            errors.append(f"{rel}: {iid} 미등록 hapIn — {sorted(bad_hap)}")
    return errors


def _lint_relations(file: RelationsFile) -> list[str]:
    """relations.json 충돌: id 중복."""
    errors: list[str] = []
    seen: set[str] = set()
    for item in file.items:
        if item.id in seen:
            errors.append(f"relations.json: relation id 중복 — {item.id}")
        seen.add(item.id)
    return errors


def _lint_event_mapping(rel: str, file: EventMappingFile) -> list[str]:
    """events/<domain>.json 충돌 검사.

    - 기신·구신 신호인데 polarity=positive / 용신·희신 신호인데 negative_or_forced.
    - 같은 신호 항목 안에서 상반 polarity 후보가 모두 강(score>=임계값).
    - 동일 신호 키가 같은 파일에 중복 정의.
    """
    errors: list[str] = []
    seen_signals: set[str] = set()
    for item in file.items:
        sig = item.signal
        key = sig.key()
        if key in seen_signals:
            errors.append(f"{rel}: 동일 신호 중복 정의 — {key}")
        seen_signals.add(key)

        for cand in item.event_candidates:
            if (
                sig.favorability in _NEGATIVE_FAVORABILITY
                and cand.polarity is EventPolarity.POSITIVE
            ):
                errors.append(
                    f"{rel}: {sig.favorability} 신호인데 polarity=positive — {cand.event}"
                )
            if (
                sig.favorability in _POSITIVE_FAVORABILITY
                and cand.polarity is EventPolarity.NEGATIVE_OR_FORCED
            ):
                errors.append(
                    f"{rel}: {sig.favorability} 신호인데 polarity=negative — {cand.event}"
                )

        strong_pos = [
            c for c in item.event_candidates
            if c.polarity is EventPolarity.POSITIVE and c.score >= _STRONG_CONFLICT_SCORE
        ]
        strong_neg = [
            c for c in item.event_candidates
            if c.polarity is EventPolarity.NEGATIVE_OR_FORCED
            and c.score >= _STRONG_CONFLICT_SCORE
        ]
        if strong_pos and strong_neg:
            errors.append(
                f"{rel}: 같은 신호가 상반 이벤트를 동시에 강하게 유발 — "
                f"{[c.event for c in strong_pos]} vs {[c.event for c in strong_neg]}"
            )
    return errors


def _lint_risk_mapping(rel: str, file: RiskMappingFile) -> list[str]:
    """risks/<domain>.json 충돌 검사.

    - 파일 domain과 항목 domain 불일치 / risk_id 접두 규약 위반(파일 간 충돌 차단).
    - 같은 파일 안 risk_id 중복, 항목 안 룰 id 중복(역할 전체 통합).
    - incident_risk인데(evidenceContract 부재 시) independent_source_count < 2 — 신호
      1개 사건 위험 범람 방지. evidenceContract가 있으면 그 계약이 개수 조건을 대신한다.
    - requiredGroups/evidenceContract 절이 trigger 룰 group에 없으면 충족 불가능 항목.
    - 감수 승격(reviewed:true) 게이트 — kind별 최소 계약(2026-07-15 감수 2차):
      incident_risk = (event_shape+target_activation) 또는 targeted_event_shape 경로 +
      generic trigger 금지 / pressure = 비generic trigger 1개 이상 / vulnerability =
      target_activation·targeted_event_shape 또는 event_shape 1개 이상.
    - manifestation 문구가 prohibitedClaims와 충돌하면 실패. 건강·법률 incident_risk는
      승격 시 claimCeiling + allowedClaimScope 필수(건강은 conditional_warning 이하).
    """
    errors: list[str] = []
    prefix = _RISK_ID_PREFIX.get(file.domain)
    if prefix is None:
        errors.append(f"{rel}: 파일 domain 값 오류 — {file.domain}")
        return errors
    seen_ids: set[str] = set()
    for item in file.items:
        if item.domain != file.domain:
            errors.append(f"{rel}: 항목 domain({item.domain}) ≠ 파일 domain — {item.risk_id}")
        if not item.risk_id.startswith(prefix):
            errors.append(f"{rel}: risk_id 접두 규약 위반({prefix}*) — {item.risk_id}")
        if item.risk_id in seen_ids:
            errors.append(f"{rel}: risk_id 중복 — {item.risk_id}")
        seen_ids.add(item.risk_id)
        rule_ids = [
            r.id
            for rules in (
                item.trigger_rules, item.amplifier_rules,
                item.mitigator_rules, item.blocker_rules,
            )
            for r in rules
        ]
        if len(rule_ids) != len(set(rule_ids)):
            errors.append(f"{rel}: 룰 id 중복 — {item.risk_id}")
        # 사고수 확장(2026-07-23) — 전통 해석 3층 재료의 비단정 프레임 강제.
        if item.classical_interpretation is not None:
            if "해석" not in item.classical_interpretation:
                errors.append(
                    f"{rel}: classicalInterpretation 비단정 프레임('해석하기도') 누락 — "
                    f"{item.risk_id}"
                )
            if len(item.classical_interpretation) > 300:
                errors.append(
                    f"{rel}: classicalInterpretation 300자 초과 — {item.risk_id}"
                )
        if item.modern_application is not None and len(item.modern_application) > 300:
            errors.append(f"{rel}: modernApplication 300자 초과 — {item.risk_id}")
        if (
            item.kind == "incident_risk"
            and item.evidence_contract is None
            and item.minimum_evidence.independent_source_count < 2
        ):
            errors.append(
                f"{rel}: incident_risk는 독립 출처 2개 이상 필요"
                f"(또는 evidenceContract 저작) — {item.risk_id}"
            )
        trigger_groups = {r.group for r in item.trigger_rules}
        for g in item.minimum_evidence.required_groups:
            if g not in trigger_groups:
                errors.append(
                    f"{rel}: requiredGroups({g})를 만족할 trigger 룰 없음(충족 불가) — "
                    f"{item.risk_id}"
                )
        if item.evidence_contract is not None and not any(
            set(clause.all_of_groups) <= trigger_groups
            for clause in item.evidence_contract.any_of
        ):
            errors.append(
                f"{rel}: evidenceContract의 어떤 절도 trigger 룰 group으로 충족 불가 — "
                f"{item.risk_id}"
            )
        # manifestation ↔ prohibitedClaims 충돌(기계 검사 가능한 substring 수준).
        for m in item.manifestations:
            for banned in item.prohibited_claims:
                if banned and banned in m.ko:
                    errors.append(
                        f"{rel}: manifestation({m.id})이 prohibitedClaims와 충돌 — "
                        f"{item.risk_id}"
                    )
        if item.reviewed:
            errors.extend(_lint_reviewed_risk_item(rel, item, trigger_groups))
        elif item.review_scopes:
            errors.append(
                f"{rel}: reviewed:false인데 reviewScopes 기록 존재(불일치) — {item.risk_id}"
            )
    return errors


def _lint_reviewed_risk_item(
    rel: str, item: RiskItem, trigger_groups: set[str]
) -> list[str]:
    """감수 승격(reviewed:true) 항목의 kind별 최소 계약 게이트(2026-07-15 감수 2차).

    기신·공망·운성·불리 극성만으로는 pressure의 증폭, vulnerability의 보조 근거는 될 수
    있어도 incident_risk의 직접 trigger는 될 수 없다 — 승격 시점에 강제한다.
    """
    errors: list[str] = []
    if not item.review_scopes:
        errors.append(
            f"{rel}: reviewed:true는 reviewScopes 명시 필수(shadow_structure 등 — "
            f"사용자 노출 승인과 구분) — {item.risk_id}"
        )
    if item.review_pending is not None:
        errors.append(
            f"{rel}: reviewed:true와 reviewPending 동시 존재 금지(재감수 대기 항목은 "
            f"강등 상태여야 함) — {item.risk_id}"
        )
    if item.review_environment_version != RISK_REVIEW_ENVIRONMENT_VERSION:
        errors.append(
            f"{rel}: 엔진 의미론 버전 불일치(감수 당시 "
            f"{item.review_environment_version} ≠ 현재 "
            f"{RISK_REVIEW_ENVIRONMENT_VERSION}) — 재감수 필요 — {item.risk_id}"
        )
    for scope in item.review_scopes:
        if scope not in item.review_versions:
            errors.append(
                f"{rel}: reviewScope({scope})에 reviewVersion 누락 — {item.risk_id}"
            )
        stamped = item.review_hashes.get(scope)
        if stamped is None:
            errors.append(
                f"{rel}: reviewScope({scope})에 reviewHash 누락(감수 무효화 가드) — "
                f"{item.risk_id}"
            )
        elif stamped != risk_scope_hash(item, scope):
            errors.append(
                f"{rel}: {scope} 본문이 감수 이후 변경됨(해시 불일치 — 재감수 후 "
                f"재스탬프 필요) — {item.risk_id}"
            )
    non_generic = trigger_groups - {"generic"}
    if item.kind == "incident_risk":
        required = set(item.minimum_evidence.required_groups)
        contract_ok = item.evidence_contract is not None and all(
            ("targeted_event_shape" in set(clause.all_of_groups))
            or ({"event_shape", "target_activation"} <= set(clause.all_of_groups))
            for clause in item.evidence_contract.any_of
        )
        groups_ok = {"event_shape", "target_activation"} <= required
        if not (contract_ok or groups_ok):
            errors.append(
                f"{rel}: 감수 승격 incident_risk는 (event_shape+target_activation) 또는 "
                f"targeted_event_shape 증거 계약 필수 — {item.risk_id}"
            )
        if "generic" in trigger_groups:
            errors.append(
                f"{rel}: 감수 승격 incident_risk에 generic 그룹 trigger 금지 — "
                f"{item.risk_id}"
            )
        if item.domain in ("health_safety", "contract_legal"):
            if item.claim_ceiling is None or not item.allowed_claim_scope:
                errors.append(
                    f"{rel}: 감수 승격 건강·법률 incident_risk는 claimCeiling·"
                    f"allowedClaimScope 필수 — {item.risk_id}"
                )
            if item.domain == "health_safety" and item.claim_ceiling == "warning":
                errors.append(
                    f"{rel}: 건강 incident_risk의 claimCeiling은 conditional_warning "
                    f"이하 — {item.risk_id}"
                )
    elif item.kind == "pressure":
        if not non_generic:
            errors.append(
                f"{rel}: 감수 승격 pressure는 비generic trigger(도메인 관련 activation "
                f"등) 1개 이상 필요 — {item.risk_id}"
            )
    elif item.kind == "vulnerability":
        if not non_generic & {"target_activation", "targeted_event_shape",
                              "structural_weakness"}:
            errors.append(
                f"{rel}: 감수 승격 vulnerability는 구체적 대상 활성(target_activation) "
                f"또는 구조적 약화(structural_weakness) trigger 필요 — {item.risk_id}"
            )
    return errors


def _lint_favorability(file: FavorabilityRulesFile) -> list[str]:
    """favorability_rules.json 충돌: 조건과 효과 극성의 모순."""
    errors: list[str] = []
    for rule in file.items:
        fav = rule.condition.favorability
        pol = rule.effect.polarity
        if fav in _NEGATIVE_FAVORABILITY and pol is EventPolarity.POSITIVE:
            errors.append(f"favorability_rules.json: {fav}인데 polarity=positive — {rule.rule_id}")
        if fav in _POSITIVE_FAVORABILITY and pol is EventPolarity.NEGATIVE_OR_FORCED:
            errors.append(f"favorability_rules.json: {fav}인데 polarity=negative — {rule.rule_id}")
    return errors


# ── interpretations/ 교차검증 (v2.2.1) ───────────────────────────

# 천간 오행 → 일주 동물 색 (오방색 통설: 목청/화적/토황/금백/수흑).
_ELEMENT_COLOR = {"木": "푸른", "火": "붉은", "土": "노란", "金": "흰", "水": "검은"}
# 지지 → 띠 동물 (common/branches.json zodiac과 동일 기준).
_BRANCH_ZODIAC = {
    "子": "쥐", "丑": "소", "寅": "호랑이", "卯": "토끼", "辰": "용", "巳": "뱀",
    "午": "말", "未": "양", "申": "원숭이", "酉": "닭", "戌": "개", "亥": "돼지",
}
_STEMS_ORDER = "甲乙丙丁戊己庚辛壬癸"
_BRANCHES_ORDER = "子丑寅卯辰巳午未申酉戌亥"
_TEN_GOD_NAMES = ("비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인")


def _expected_twelve_stage(stem: Stem, branch: Branch) -> str:
    """십이운성 기대값 — saju_manse_core.twelve_unseong과 동일 공식(공유 상수 기반).

    공식이 갈라지면 회귀 테스트(엔진 함수 직접 대조)에서 잡힌다.
    """
    jangsaeng = JANGSAENG_BRANCH[stem]
    direction = 1 if STEM_YINYANG[stem] is YinYang.YANG else -1
    steps = (BRANCH_INDEX[branch] - BRANCH_INDEX[jangsaeng]) * direction % 12
    return TWELVE_STAGES[steps]


#: 도화 십성군 → 소속 십성(엔진 saju_engines.dohwa 와 같은 묶음).
_DOHWA_GROUP_TEN_GODS: dict[str, set[str]] = {
    "비겁": {"비견", "겁재"}, "식상": {"식신", "상관"}, "재성": {"편재", "정재"},
    "관성": {"편관", "정관"}, "인성": {"편인", "정인"},
}


def _lint_peer_mobility_text(file: PeerMobilityTextFile) -> list[str]:
    """transit_peer_mobility_text.json — 네 id 정확 커버리지·단정 어휘 금지(기신 대칭 2026-10-15).
    """
    head = "interpretations/transit_peer_mobility_text.json"
    ids = [it.id for it in file.items]
    errors: list[str] = []
    expected = ["peer_gisin_mobility", "peer_yongsin_mobility", "same_pillar", "weak_inflow"]
    if sorted(ids) != expected:
        errors.append(f"{head}: id 집합이 4종과 다름 — {ids}")
    for it in file.items:
        for bad in ("반드시", "확실히", "틀림없이", "무조건"):
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 단정 어휘 '{bad}'")
    return errors


_ROLE_EVENT_TEXT_EXPECTED: dict[str, tuple[str, str]] = {
    "shangguan_yongsin": ("상관", "용신"), "qisha_yongsin": ("편관", "용신"),
    "pianyin_yongsin": ("편인", "용신"), "zhengguan_gisin": ("정관", "기신"),
    "zhengyin_gisin": ("정인", "기신"), "shishen_gisin": ("식신", "기신"),
}


def _lint_mobility_flow_text(file: MobilityFlowTextFile) -> list[str]:
    """mobility_flow_text.json — 6칸(용신/기신 × positive/negative/mixed) 정확 커버리지·임계 부호·
    '나쁘지 않' 표현은 용신_positive 에만·단정 어휘 금지."""
    head = "interpretations/mobility_flow_text.json"
    errors: list[str] = []
    cells = {(it.role, it.verdict) for it in file.items}
    expected = {(r, v) for r in ("용신", "기신") for v in ("positive", "negative", "mixed")}
    if cells != expected:
        errors.append(f"{head}: 역할×판정 6칸과 다름 — {sorted(cells)}")
    if file.thresholds.get("positive", 0) <= 0 or file.thresholds.get("negative", 0) >= 0:
        errors.append(f"{head}: thresholds 부호 — positive>0, negative<0 이어야 함")
    for it in file.items:
        if "나쁘지 않" in it.text and (it.role, it.verdict) != ("용신", "positive"):
            errors.append(f"{head}: {it.id} — '나쁘지 않다'는 용신×긍정 칸에만 허용")
        for bad in ("반드시", "확실히", "틀림없이", "무조건"):
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 단정 어휘 '{bad}'")
    return errors


def _lint_pattern_transit_text(file: PatternTransitTextFile) -> list[str]:
    """pattern_transit_text.json — 25칸 정확 커버리지·{name}/{layer} 치환자·층 3종·
    길흉/단정 어휘 금지."""
    head = "interpretations/pattern_transit_text.json"
    errors: list[str] = []
    cells = {(it.type, it.status) for it in file.items}
    expected = {(t, s) for t in ("T1", "T2", "T3", "T4", "T5")
                for s in ("new", "strengthened", "weakened", "resolved", "unchanged")}
    if cells != expected:
        errors.append(
            f"{head}: 유형×상태 25칸과 다름 — 누락 {sorted(expected - cells)}"
            f" / 초과 {sorted(cells - expected)}"
        )
    if set(file.layer_ko) != {"daewoon", "year", "month"}:
        errors.append(f"{head}: layer_ko 는 daewoon/year/month 3종이어야 함")
    # 층별 상태 이름 — 세운·월운 층만, 서고 풀리는 두 상태만 덮어쓴다(대운 층은 유형별 이름 그대로).
    if set(file.layer_label) != {"year", "month"}:
        errors.append(f"{head}: layer_label 은 year/month 2종이어야 함(대운 층은 덮어쓰지 않는다)")
    type_labels = {it.label for it in file.items}
    for layer, labels in file.layer_label.items():
        if set(labels) != {"new", "resolved"}:
            errors.append(f"{head}: layer_label.{layer} 는 new/resolved 2칸이어야 함")
        for status, label in labels.items():
            if len(label) < 2 or label in type_labels:
                errors.append(
                    f"{head}: layer_label.{layer}.{status} '{label}' — 대운 층의 이름과 달라야 함"
                )
    # 세운·월운 층의 문장 덮어쓰기 — 유형 5종 안, 서고 풀리는 두 상태만, 치환자 필수.
    for ttype, texts in file.lower_layer_text.items():
        if ttype not in ("T1", "T2", "T3", "T4", "T5"):
            errors.append(f"{head}: lower_layer_text 의 유형 '{ttype}' 는 T1~T5 가 아님")
        for status, sentence in texts.items():
            if status not in ("new", "resolved"):
                errors.append(
                    f"{head}: lower_layer_text.{ttype}.{status} — new/resolved 만 덮어쓸 수 있음"
                )
            if "{name}" not in sentence or "{layer}" not in sentence:
                errors.append(
                    f"{head}: lower_layer_text.{ttype}.{status} 문구에 "
                    "{name}·{layer} 치환자 필요"
                )
            if "성립해요" in sentence:
                errors.append(
                    f"{head}: lower_layer_text.{ttype}.{status} — 세운·월운 층 문장은 구조가 "
                    "선다고 적지 않는다"
                )
    for it in file.items:
        if "{name}" not in it.text or "{layer}" not in it.text:
            errors.append(
                f"{head}: {it.type}/{it.status} 문구에 {{name}}·{{layer}} 치환자 필요"
            )
        for bad in ("반드시", "확실히", "틀림없이", "무조건", "길하", "흉하", "재물운 상승",
                    "대길", "대흉"):
            if bad in it.text:
                errors.append(f"{head}: {it.type}/{it.status} 문구에 금지 어휘 '{bad}'(성립≠길흉)")
    return errors


def _lint_role_event_text(file: RoleEventTextFile) -> list[str]:
    """transit_role_event_text.json — 6 id 정확 커버리지·id↔십성×역할 일치·단정 어휘 금지."""
    head = "interpretations/transit_role_event_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if sorted(ids) != sorted(_ROLE_EVENT_TEXT_EXPECTED):
        errors.append(f"{head}: id 집합이 6종과 다름 — {ids}")
    for it in file.items:
        exp = _ROLE_EVENT_TEXT_EXPECTED.get(it.id)
        if exp is not None and (it.ten_god, it.role) != exp:
            errors.append(f"{head}: {it.id} 의 십성×역할 {it.ten_god}×{it.role} ≠ {exp}")
        for bad in ("반드시", "확실히", "틀림없이", "무조건"):
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 단정 어휘 '{bad}'")
    return errors


_CAREER_EXIT_TEXT_IDS = (
    "natal_officer_luck_output", "natal_output_luck_officer", "resource_rescue",
    "peer_neutral_mobility", "pianyin_leave", "pianyin_leave_female",
    "pianyin_dosik_single", "pianyin_dosik_ample", "siksin_immersion",
)


def _lint_career_exit_text(file: CareerExitTextFile) -> list[str]:
    """career_exit_lecture_text.json — 9 id 정확 커버리지·단정 어휘 금지·휴직≠퇴사 문구 보존."""
    head = "interpretations/career_exit_lecture_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if sorted(ids) != sorted(_CAREER_EXIT_TEXT_IDS):
        errors.append(f"{head}: id 집합이 9종과 다름 — {ids}")
    for it in file.items:
        for bad in ("반드시", "확실히", "틀림없이", "무조건"):
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 단정 어휘 '{bad}'")
        if it.id == "pianyin_leave" and "복귀" not in it.text:
            errors.append(f"{head}: pianyin_leave 문구에 '복귀'(휴직≠퇴사 구분) 누락")
    return errors


_LOVE_SEPARATION_TEXT_IDS = (
    "officer_output", "palace_jiecai", "resource_inflow", "zhengcai_peer",
    "no_resource_classification", "weak_resource_classification",
)


def _lint_love_separation_text(file: LoveSeparationTextFile) -> list[str]:
    """love_separation_lecture_text.json — 6 id 정확 커버리지·단정 어휘 금지."""
    head = "interpretations/love_separation_lecture_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if sorted(ids) != sorted(_LOVE_SEPARATION_TEXT_IDS):
        errors.append(f"{head}: id 집합이 6종과 다름 — {ids}")
    for it in file.items:
        for bad in ("반드시", "확실히", "틀림없이", "무조건", "헤어진다", "이혼한다"):
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 단정 어휘 '{bad}'")
    return errors


_MARITAL_COUNSEL_TEXT_IDS = (
    "female_officer_jiecai", "palace_clash_apart", "pair_daewoon_split",
    "pair_daewoon_split_long", "pair_daewoon_both_good", "pair_daewoon_both_bad",
    "pair_daewoon_shift", "pair_stem_hap",
    "palace_clash_month", "own_daewoon_turn_view", "dm_decide_slow", "dm_decide_fast",
    "pair_feed_gui_jia", "pair_feed_yi_bing", "pair_feed_ding_wu", "pair_feed_ji_geng",
    "pair_feed_xin_ren", "pair_feed_advice", "met_year_clear", "met_year_blur",
)
#: 결과 확정·낙인·겁주는 어휘 — 외도·이혼 낱말 자체는 허용한다(주의형, 2026-12-03 데굴님 결정).
_MARITAL_COUNSEL_BANNED = (
    "반드시", "확실히", "틀림없이", "무조건", "100%", "헤어진다", "이혼한다", "바람둥이",
    "바람을 피운다", "외도한다", "끝난다", "팔자",
)


def _lint_marital_counsel_text(file: MaritalCounselTextFile) -> list[str]:
    """marital_counsel_text.json — 20 id 정확 커버리지·결과 확정/낙인 어휘 금지."""
    head = "interpretations/marital_counsel_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if sorted(ids) != sorted(_MARITAL_COUNSEL_TEXT_IDS):
        errors.append(f"{head}: id 집합이 20종과 다름 — {ids}")
    for it in file.items:
        for bad in _MARITAL_COUNSEL_BANNED:
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 금지 어휘 '{bad}'")
    return errors


#: 교차 작용표 문구 id → 허용 자리표시자(엔진이 채운다). 없는 id 는 자리표시자를 쓰지 않는다.
_PAIR_CROSS_PLACEHOLDERS: dict[str, frozenset[str]] = {
    "ctrl_balance_one_sided": frozenset({"giver", "taker"}),
    "trine_felt_absent": frozenset({"who"}),
    "trine_felt_holder": frozenset({"who"}),
    "trine_one_side_complete": frozenset({"whole", "part"}),
    "samhyeong": frozenset({"name"}),
    "noble_cross": frozenset({"owner", "holder", "stem", "where"}),
    "same_count_many": frozenset({"count"}),
}
_PAIR_CROSS_TEXT_IDS: tuple[str, ...] = (
    "stem_hap", "stem_clash", "stem_ctrl", "branch_six", "branch_clash", "branch_wonjin",
    "branch_gwimun", "branch_punish", "branch_break", "ctrl_balance_mutual",
    "ctrl_balance_one_sided", "trine_center_ja", "trine_center_o", "trine_center_myo",
    "trine_center_yu", "trine_felt_absent", "trine_felt_holder", "trine_one_side_complete",
    "trine_note", "samhyeong", "noble_cross", "same_count_none", "same_count_many",
)
#: 결과 확정·인연 판정·낙인 어휘 — 작용의 건수나 삼합으로 궁합의 좋고 나쁨을 정하지 않는다.
_PAIR_CROSS_BANNED = (
    "반드시", "확실히", "틀림없이", "무조건", "100%", "절대", "천생연분", "악연", "전생",
    "인연이 있다", "인연이 없다", "궁합이 좋다", "궁합이 나쁘다", "헤어진다", "이혼한다", "팔자",
)


def _lint_pair_cross_text(file: PairCrossTextFile) -> list[str]:
    """pair_cross_text.json — 23 id 정확 커버리지·허용 자리표시자만 사용·확정/판정 어휘 금지."""
    head = "interpretations/pair_cross_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if sorted(ids) != sorted(_PAIR_CROSS_TEXT_IDS):
        errors.append(f"{head}: id 집합이 23종과 다름 — {ids}")
    for it in file.items:
        for bad in _PAIR_CROSS_BANNED:
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 금지 어휘 '{bad}'")
        used = set(re.findall(r"\{([^{}]*)\}", it.text))
        allowed = _PAIR_CROSS_PLACEHOLDERS.get(it.id, frozenset())
        if used != set(allowed):
            errors.append(
                f"{head}: {it.id} 자리표시자 {sorted(used)} ≠ 허용 {sorted(allowed)}"
            )
    return errors


_HEALTH_SIGN_ELEMENT_KEYS = {
    "木": "wood", "火": "fire", "土": "earth", "金": "metal", "水": "water",
}
#: 확정 어미·수명/생사 어휘 — 증상·병명 낱말 자체는 허용한다(가능성형, 2026-12-18 데굴님 결정).
_HEALTH_SIGN_BANNED = (
    "반드시", "확실히", "틀림없이", "무조건", "100%", "걸린다", "생긴다", "앓는다", "나빠진다",
    "사망", "죽음", "죽을", "죽는", "수명", "단명", "요절", "불치", "생명",
)


def _lint_health_element_signs(file: HealthElementSignsFile) -> list[str]:
    """health_element_signs_text.json — 오행 × 종류 15칸 정확 커버리지·id 규칙·확정/생사 어휘 금지.

    과다·부족 문구는 가능성 어미('~수 있다'·'~쉽다')를 한 번 이상 써야 하고, 음식은 돌봄(care)
    항목에만 있어야 한다.
    """
    head = "interpretations/health_element_signs_text.json"
    errors: list[str] = []
    cells = sorted((it.element, it.kind) for it in file.items)
    want = sorted(
        (el, kind) for el in _HEALTH_SIGN_ELEMENT_KEYS for kind in ("excess", "lack", "care")
    )
    if cells != want:
        errors.append(f"{head}: 오행 × 종류 15칸과 다름 — {cells}")
    for it in file.items:
        if it.id != f"{_HEALTH_SIGN_ELEMENT_KEYS[it.element]}_{it.kind}":
            errors.append(f"{head}: {it.id} 가 오행·종류({it.element}·{it.kind})와 맞지 않음")
        texts = [it.text, it.ease or "", *it.foods]
        for bad in _HEALTH_SIGN_BANNED:
            if any(bad in t for t in texts):
                errors.append(f"{head}: {it.id} 문구에 금지 어휘 '{bad}'")
        if it.kind == "care":
            if not it.foods:
                errors.append(f"{head}: {it.id} 돌봄 항목에 음식이 없음")
        else:
            if it.foods or it.ease:
                errors.append(f"{head}: {it.id} 몸의 신호 항목에는 음식·습관을 두지 않음")
            if "수 있" not in it.text and "쉽" not in it.text:
                errors.append(f"{head}: {it.id} 문구에 가능성 어미가 없음")
    return errors


#: 지지충 6쌍 — clash_relief_text 린트용(사전 pair 표기와 같은 글자 순서).
_CLASH_PAIRS = ("子午", "丑未", "寅申", "卯酉", "辰戌", "巳亥")
_SIX_COMBINATION_PAIRS = frozenset(
    frozenset(p) for p in ("子丑", "寅亥", "卯戌", "辰酉", "巳申", "午未")
)
_DIRECTIONAL_TRIPLES = (
    frozenset("寅卯辰"), frozenset("巳午未"), frozenset("申酉戌"), frozenset("亥子丑"),
)
_GENERATES_BRANCH = {"木": "火", "火": "土", "土": "金", "金": "水", "水": "木"}
_BRANCH_EL = {
    "寅": "木", "卯": "木", "巳": "火", "午": "火", "辰": "土", "戌": "土", "丑": "土", "未": "土",
    "申": "金", "酉": "金", "子": "水", "亥": "水",
}


def _lint_clash_relief_text(file: ClashReliefTextFile) -> list[str]:
    """clash_relief_text.json — 12지지 1회씩·쌍/기제 정합·단정 어휘 금지."""
    head = "interpretations/clash_relief_text.json"
    errors: list[str] = []
    targets = sorted(it.target for it in file.items)
    if targets != sorted(_BRANCH_EL):
        errors.append(f"{head}: target 이 12지지 각 1회가 아님 — {targets}")
    for it in file.items:
        if it.pair not in _CLASH_PAIRS:
            errors.append(f"{head}: {it.pair} 는 지지충 쌍이 아님")
        if it.target not in it.pair:
            errors.append(f"{head}: target {it.target} 이 pair {it.pair} 에 없음")
        pair = frozenset({it.target, it.glyph})
        if it.mechanism == "육합" and pair not in _SIX_COMBINATION_PAIRS:
            errors.append(f"{head}: {it.target}{it.glyph} 는 육합이 아님")
        if it.mechanism == "방합" and not any(pair <= t for t in _DIRECTIONAL_TRIPLES):
            errors.append(f"{head}: {it.target}{it.glyph} 는 방합 짝이 아님")
        if it.mechanism == "상생":
            if _GENERATES_BRANCH[_BRANCH_EL[it.glyph]] != _BRANCH_EL[it.target]:
                errors.append(f"{head}: {it.glyph} 는 {it.target} 을 생하지 않음")
            if not it.co_relation:
                errors.append(f"{head}: 상생 항목 {it.target}←{it.glyph} 은 형·해 병기 필요")
        for bad in ("반드시", "확실히", "틀림없이", "무조건", "해소된다", "없어진다", "사라진다"):
            if bad in it.text:
                errors.append(f"{head}: {it.target}←{it.glyph} 문구에 단정 어휘 '{bad}'")
    return errors


def _lint_wealth_lecture_text(file: WealthLectureTextFile) -> list[str]:
    """wealth_lecture_text.json — 23 id 정확 커버리지·수익/당첨 확정 어휘 금지."""
    head = "interpretations/wealth_lecture_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if sorted(ids) != sorted(WEALTH_LECTURE_TEXT_IDS):
        errors.append(f"{head}: id 집합이 23종과 다름 — {ids}")
    for it in file.items:
        for bad in ("반드시", "확실히", "틀림없이", "무조건", "당첨된다", "부자가 된다"):
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 단정 어휘 '{bad}'")
    return errors


#: 십성군 키 → 그 군에 드는 십성(재물을 키우는 행동 사전의 group 정합 검사용).
_WEALTH_GROWTH_GROUP_GODS: dict[str, tuple[str, str]] = {
    "officer": ("정관", "편관"), "resource": ("정인", "편인"),
    "peer": ("비견", "겁재"), "output": ("식신", "상관"),
}


def _wealth_growth_expected_gods() -> set[str]:
    """일간 10종에서 '정재 천간의 장생지 본기 십성'으로 나오는 십성 집합(엔진 상수로 계산)."""
    out: set[str] = set()
    for dm in Stem:
        wealth_stem = next(t for t in Stem if str(ten_god(dm, t)) == "정재")
        branch = JANGSAENG_BRANCH[wealth_stem]
        main = next(e[0] for e in hidden_stems_for(branch) if e[1].value == "main")
        out.add(str(ten_god(dm, Stem(main.value))))
    return out


def _lint_wealth_growth_text(file: WealthGrowthTextFile) -> list[str]:
    """wealth_growth_text.json — 십성 커버리지가 엔진 계산과 일치, group 정합, 단정·수익 확정 어휘
    금지, 화면 문장(daily)은 해요체·명리 용어 없음·길이 상한."""
    head = "interpretations/wealth_growth_text.json"
    errors: list[str] = []
    expected = _wealth_growth_expected_gods()
    if set(file.gods) != expected:
        errors.append(
            f"{head}: gods 커버리지가 엔진 계산과 다름 — {sorted(set(file.gods) ^ expected)}"
        )
    texts: list[tuple[str, str]] = [
        ("principle", file.principle),
        *((f"natal.{k}", v) for k, v in file.natal.model_dump().items()),
        *((f"arrival.{k}", v) for k, v in file.arrival.model_dump().items()),
    ]
    for god, item in file.gods.items():
        if god not in _WEALTH_GROWTH_GROUP_GODS.get(item.group, ()):
            errors.append(f"{head}: gods {god} 의 group '{item.group}' 이 그 십성의 군이 아님")
        texts += [
            (f"{god}.short", item.short), (f"{god}.action", item.action),
            (f"{god}.guard", item.guard), (f"{god}.daily", item.daily),
        ]
        if not item.daily.endswith("요."):
            errors.append(f"{head}: gods {god} daily 가 해요체('요.')로 끝나지 않음")
        if len(item.daily) > _ILJU_DAILY_LINE_MAX:
            errors.append(f"{head}: gods {god} daily {len(item.daily)}자 > {_ILJU_DAILY_LINE_MAX}")
        for term in _FLOW_BRIEF_TERMS:
            if term in item.daily:
                errors.append(f"{head}: gods {god} daily 에 명리 용어 '{term}'")
    for name, text in texts:
        for bad in ("반드시", "확실히", "틀림없이", "무조건", "당첨", "부자가 된다", "대박"):
            if bad in text:
                errors.append(f"{head}: {name} 문구에 단정 어휘 '{bad}'")
    return errors


def _lint_hidden_latent_text(file: HiddenLatentTextFile) -> list[str]:
    """hidden_latent_text.json — 10 id 정확 커버리지·단정/횡재 확정 어휘 금지(서술 전용 층)."""
    head = "interpretations/hidden_latent_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if sorted(ids) != sorted(HIDDEN_LATENT_TEXT_IDS):
        errors.append(f"{head}: id 집합이 10종과 다름 — {ids}")
    for it in file.items:
        for bad in ("반드시", "확실히", "틀림없이", "무조건", "당첨", "대박", "횡재한다"):
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 단정 어휘 '{bad}'")
    return errors


def _lint_storage_gate_text(file: StorageGateTextFile) -> list[str]:
    """storage_gate_text.json — 22 id 정확 커버리지·성사/횡재 확정 어휘 금지(서술 전용 층)."""
    head = "interpretations/storage_gate_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if sorted(ids) != sorted(STORAGE_GATE_TEXT_IDS):
        errors.append(f"{head}: id 집합이 22종과 다름 — {ids}")
    for it in file.items:
        if it.id == "rule":
            continue  # 규칙 문장은 '확정이 아니다'처럼 금지어를 부정문으로 쓴다
        for bad in ("반드시", "확실히", "틀림없이", "무조건", "당첨", "대박", "횡재한다"):
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 단정 어휘 '{bad}'")
    return errors


#: 재물 창고 문구 금지 어휘 — 수익·횡재 확정과 금액의 크기(창고의 움직임은 계기일 뿐이다).
_WEALTH_STORAGE_BANNED: tuple[str, ...] = (
    "반드시", "확실히", "틀림없이", "무조건", "당첨", "대박", "횡재한다", "큰돈",
)
#: 횡재 조건 문구에 쓰지 않는 부재 선언 — 조건을 갖추지 않았다는 사실과 '운이 없다'는 다르다.
_WINDFALL_CONDITION_ABSENCE: tuple[str, ...] = (
    "횡재운이 없", "횡재수가 없", "논하기 어렵", "안 된다", "안 됩니다", "기회가 없",
)


def _lint_wealth_storage_text(file: WealthStorageTextFile) -> list[str]:
    """wealth_storage_text.json — id 정확 커버리지·수익/횡재 확정 어휘 금지·화면 문장(daily_*)은
    해요체와 자리표."""
    head = "interpretations/wealth_storage_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if sorted(ids) != sorted(WEALTH_STORAGE_TEXT_IDS):
        errors.append(
            f"{head}: id 집합이 {len(WEALTH_STORAGE_TEXT_IDS)}종과 다름 — "
            f"{sorted(set(ids) ^ set(WEALTH_STORAGE_TEXT_IDS))}"
        )
    for it in file.items:
        if it.id != "rule":  # 규칙 문장은 '확정이 아니다'처럼 금지어를 부정문으로 쓴다
            for bad in _WEALTH_STORAGE_BANNED:
                if bad in it.text:
                    errors.append(f"{head}: {it.id} 문구에 단정 어휘 '{bad}'")
        slots = WEALTH_STORAGE_DAILY_SLOTS.get(it.id)
        if slots is None:
            continue
        if not it.text.endswith("요."):
            errors.append(f"{head}: {it.id} 가 해요체('요.')로 끝나지 않음")
        for slot in slots:
            if slot not in it.text:
                errors.append(f"{head}: {it.id} 에 자리표 {slot} 없음")
    return errors


def _lint_windfall_condition_text(file: WindfallConditionTextFile) -> list[str]:
    """windfall_condition_text.json — id 정확 커버리지·수익/횡재 확정 어휘 금지·부재 선언 금지.

    12신살 풀이 항목(`sinsal_*`, 2026-12-24)은 '당첨'을 '당첨 가능성' 꼴로만 쓰고, 오늘의 운세
    조건 줄은 자리표 셋과 해요체를 본다.

    금지 어휘는 재물 창고 사전과 같다(`rule` 은 '확정이 아니다'처럼 부정문으로 쓰므로 제외).
    갖추지 않은 조건을 '기회가 없다'로 읽히게 쓰는 낱말도 막는다(부재 선언 금지 — 2026-11-20).
    """
    head = "interpretations/windfall_condition_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if sorted(ids) != sorted(WINDFALL_CONDITION_TEXT_IDS):
        errors.append(
            f"{head}: id 집합이 {len(WINDFALL_CONDITION_TEXT_IDS)}종과 다름 — "
            f"{sorted(set(ids) ^ set(WINDFALL_CONDITION_TEXT_IDS))}"
        )
    for it in file.items:
        if it.id in _WINDFALL_CONDITION_RULE_IDS:
            continue
        # 12신살 풀이 항목은 풀이의 말('당첨 가능성이 높다')을 옮기므로 '당첨'을 쓰되 가능성형만.
        sinsal = it.id.startswith("sinsal_")
        for bad in (*_WEALTH_STORAGE_BANNED, *_WINDFALL_CONDITION_ABSENCE):
            if sinsal and bad == "당첨":
                continue
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 금지 어휘 '{bad}'")
        if sinsal and it.text.count("당첨") != it.text.count("당첨 가능성"):
            errors.append(f"{head}: {it.id} — '당첨'은 '당첨 가능성' 꼴로만 쓴다")
        if it.id == "sinsal_daily_month":
            missing = [slot for slot in _WINDFALL_SINSAL_DAILY_SLOTS if slot not in it.text]
            if missing:
                errors.append(f"{head}: {it.id} 자리표 누락 {missing}")
            if not it.text.rstrip().endswith("요."):
                errors.append(f"{head}: {it.id} 는 화면 문장이라 해요체로 맺는다")
    return errors


#: 세운 12신살 결 문구 금지 어휘 — 결과 확정·공포 조장(신살은 보조, 가능성 어미만).
_YEAR_SINSAL_BANNED = (
    "반드시", "확실히", "틀림없이", "무조건", "망한다", "망합니다", "사고가 난다", "큰일",
    "합격한다", "불합격", "당첨", "죽", "이혼한다", "파산",
)


#: 장면 어휘 필드에 쓰지 않는 단정 어휘(doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §7).
_SCENE_ASSERTIVE_WORDS: tuple[str, ...] = ("반드시", "무조건", "틀림없이", "확실히", "100%")
#: 장면·놀림 칸에 쓰지 않는 진단명(2026-11-28 데굴님 확인) — 건강·신체 소재는 "잠이 보약인 쪽"
#: 같은 일상어 놀림으로만 쓴다.
_SCENE_DIAGNOSIS_WORDS: tuple[str, ...] = (
    "ADHD", "우울증", "조울", "공황", "불면증", "수면장애", "성격장애", "강박증", "증후군",
    "과잉행동", "회피형", "불안형",
)


def _scene_text_errors(head: str, name: str, fields: list[tuple[str, str | None]]) -> list[str]:
    """장면 어휘 칸 공용 검사 — 단정 어휘·진단명 금지. fields=(칸 이름, 문장) 목록."""
    errors: list[str] = []
    for field, text in fields:
        if not text:
            continue
        for bad in _SCENE_ASSERTIVE_WORDS:
            if bad in text:
                errors.append(f"{head}: {name} {field} 에 단정 어휘 '{bad}'")
        for bad in _SCENE_DIAGNOSIS_WORDS:
            if bad in text:
                errors.append(f"{head}: {name} {field} 에 진단명 '{bad}'")
    return errors


def _scene_mixin_fields(item: _SceneVocabMixin) -> list[tuple[str, str | None]]:
    """믹스인 네 칸을 (칸 이름, 문장) 목록으로 편다."""
    return [
        *(("scenes", s) for s in (item.scenes or [])), ("mechanism", item.mechanism),
        ("howToTreat", item.how_to_treat), ("tease", item.tease),
    ]


def _lint_sinsal_text(file: SinsalTextFile) -> list[str]:
    """sinsal_text.json — 이름 중복 금지, 장면 어휘 필드(scenes·mechanism·howToTreat·tease)의
    단정 어휘·진단명 금지·장면 중복 금지."""
    head = "interpretations/sinsal_text.json"
    errors: list[str] = []
    names = [it.name for it in file.items]
    for name in sorted({n for n in names if names.count(n) > 1}):
        errors.append(f"{head}: 이름 중복 — {name}")
    for it in file.items:
        scenes = it.scenes or []
        if len(set(scenes)) != len(scenes):
            errors.append(f"{head}: {it.name} scenes 에 같은 문장이 중복")
        errors.extend(_scene_text_errors(head, it.name, _scene_mixin_fields(it)))
    return errors


def _lint_year_sinsal_text(file: YearSinsalTextFile) -> list[str]:
    """year_sinsal_text.json — 기준 자리 3종 정확 커버리지, 12신살 이름 유효·중복 금지,
    결과 확정·공포 어휘 금지(서술 전용 층)."""
    head = "interpretations/year_sinsal_text.json"
    errors: list[str] = []
    scope_ids = [sc.id for sc in file.scopes]
    if sorted(scope_ids) != sorted(YEAR_SINSAL_SCOPE_IDS):
        errors.append(f"{head}: 기준 자리 id 가 정의와 다름 — {scope_ids}")
    names = [it.name for it in file.items]
    if len(set(names)) != len(names):
        errors.append(f"{head}: 12신살 이름 중복 — {names}")
    for it in file.items:
        if it.name not in TWELVE_SINSAL_ORDER:
            errors.append(f"{head}: 알 수 없는 12신살명 '{it.name}'")
        texts = [it.core, it.stance, *it.scenes, it.contrast or "", it.cycle or "", it.who or ""]
        for bad in _YEAR_SINSAL_BANNED:
            if any(bad in t for t in texts):
                errors.append(f"{head}: {it.name} 문구에 금지 어휘 '{bad}'")
    for sc in file.scopes:
        for bad in _YEAR_SINSAL_BANNED:
            if bad in sc.text or bad in sc.label:
                errors.append(f"{head}: scope {sc.id} 문구에 금지 어휘 '{bad}'")
    return errors


#: 축 글자 도래 문구 금지 어휘 — 당락·성사 확정, 부재 선언(2026-11-20 '없다' 선언 금지 원칙).
_AXIS_LENS_BANNED = (
    "반드시", "확실히", "틀림없이", "무조건", "합격한다", "합격합니다", "불합격", "떨어진다",
    "붙는다", "당락", "성사된다", "기회가 없", "글자가 없는 해", "임신한다", "임신합니다",
    "출산한다", "출산합니다", "아이가 생긴다", "난임", "불임",
)


def _lint_axis_arrival_lens(file: AxisArrivalLensFile, pattern_ids: set[str]) -> list[str]:
    """axis_arrival_lens.json — 렌즈 키 정확 커버리지, 문구 id 형식·축 군 정합, 구조 패턴 id 실재,
    다리(bridge) 설정 정합, 당락·단정·부재 선언 어휘 금지(서술 전용)."""
    head = "interpretations/axis_arrival_lens.json"
    errors: list[str] = []
    keys = [ln.key for ln in file.lenses]
    if sorted(keys) != sorted(AXIS_LENS_KEYS):
        errors.append(f"{head}: 렌즈 키가 정의와 다름 — {keys}")
    for ln in file.lenses:
        groups = [a.group for a in ln.axes]
        if len(set(groups)) != len(groups):
            errors.append(f"{head}: {ln.key} 축 군 중복 — {groups}")
        ids = [it.id for it in ln.items]
        if len(set(ids)) != len(ids):
            errors.append(f"{head}: {ln.key} 문구 id 중복")
        for it in ln.items:
            parts = it.id.split(".")
            ok = (
                (parts[0] in ("absent_arrive", "decade", "care") and len(parts) == 2
                 and parts[1] in groups)
                or (parts[0] == "aspect" and len(parts) == 3 and parts[1] in groups
                    and parts[2] in ("stem", "branch"))
                or it.id in ("bridge", "chain_move", "chain_long", "turn_care")
            )
            if not ok:
                errors.append(f"{head}: {ln.key} 문구 id '{it.id}' 형식 오류 또는 축 밖의 군")
            for bad in _AXIS_LENS_BANNED:
                if bad in it.text:
                    errors.append(f"{head}: {ln.key}/{it.id} 문구에 금지 어휘 '{bad}'")
        has_bridge = "bridge" in ids
        if has_bridge != (ln.bridge_excess is not None and ln.bridge_group is not None):
            errors.append(f"{head}: {ln.key} bridge 문구와 bridgeExcess·bridgeGroup 설정이 어긋남")
        if ln.bridge_group is not None and ln.bridge_group not in groups:
            errors.append(f"{head}: {ln.key} bridgeGroup 이 축 군이 아님")
        if ("chain_move" in ids or "chain_long" in ids) != bool(ln.chain_patterns):
            errors.append(f"{head}: {ln.key} chain 문구와 chainPatterns 설정이 어긋남")
        if "chain_long" in ids and "chain_move" not in ids:
            errors.append(f"{head}: {ln.key} chain_long 은 chain_move 와 함께 있어야 함")
        for pid in ln.chain_patterns:
            if pattern_ids and pid not in pattern_ids:
                errors.append(f"{head}: {ln.key} chainPatterns '{pid}' 가 구조 패턴 사전에 없음")
    return errors


def _lint_exam_stage_traits(file: ExamStageTraitsFile) -> list[str]:
    """exam_stage_traits.json — 5 id·십성군 정합, 당락·단정 어휘 금지(준비 방식 해설 전용)."""
    head = "interpretations/exam_stage_traits.json"
    errors: list[str] = []
    got = {it.id: it.group for it in file.items}
    if got != EXAM_STAGE_TRAIT_GROUPS:
        errors.append(f"{head}: id·십성군이 정의와 다름 — {got}")
    for it in file.items:
        for bad in (
            "반드시", "확실히", "틀림없이", "무조건", "합격한다", "합격합니다", "불합격",
            "떨어진다", "붙는다", "당락",
        ):
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 당락·단정 어휘 '{bad}'")
    return errors


def _lint_exam_form_lens(file: ExamFormLensFile) -> list[str]:
    """exam_form_lens.json — 10 id 정확 커버리지(순서 포함), 당락·단정·부재 선언 어휘 금지."""
    head = "interpretations/exam_form_lens.json"
    errors: list[str] = []
    got = tuple(it.id for it in file.items)
    if got != EXAM_FORM_LENS_IDS:
        errors.append(f"{head}: id 가 정의와 다름 — {got}")
    for it in file.items:
        for bad in _AXIS_LENS_BANNED:
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 금지 어휘 '{bad}'")
    return errors


#: 시험운 주의·원국 공부 구조 문구에 싣지 않는 낱말 — 당락을 확정하거나 사람을 낙인찍는 말.
#: '불리'·'어렵다'는 위험을 알리는 말이라 허용한다(2026-12-19 데굴님: 위험은 고지한다).
_EXAM_RISK_BANNED = (
    "반드시", "확실히", "틀림없이", "무조건", "합격한다", "합격합니다", "불합격", "탈락",
    "떨어질 것", "당락", "머리가 나쁘", "공부를 못", "인연이 없",
)


def _lint_exam_caution_lens(file: ExamCautionLensFile) -> list[str]:
    """exam_caution_lens.json — 3 id 정확 커버리지(순서 포함), 당락 확정·낙인 어휘 금지, 공통 문장이
    '불리 ≠ 떨어짐'을 밝히는지."""
    head = "interpretations/exam_caution_lens.json"
    errors: list[str] = []
    got = tuple(it.id for it in file.items)
    if got != EXAM_CAUTION_LENS_IDS:
        errors.append(f"{head}: id 가 정의와 다름 — {got}")
    for name, text in (
        ("common", file.common),
        *((it.id, f"{it.text} {it.text_byeong or ''}") for it in file.items),
    ):
        for bad in _EXAM_RISK_BANNED:
            if bad in text:
                errors.append(f"{head}: {name} 문구에 금지 어휘 '{bad}'")
    if "뜻이 아니다" not in file.common:
        errors.append(f"{head}: common 은 불리가 떨어진다는 뜻이 아님을 밝혀야 함")
    return errors


#: 부동산 매매 결 문구 금지 어휘 — 성사·불발·시세를 확정하는 말, 투자 권유.
_REAL_ESTATE_DEAL_BANNED = (
    "반드시", "확실히", "틀림없이", "무조건", "팔린다", "팔립니다", "안 팔린다", "팔리지 않는다",
    "오른다", "떨어진다", "하지 마", "절대", "투기",
)


def _lint_real_estate_deal_lens(file: RealEstateDealLensFile) -> list[str]:
    """real_estate_deal_lens.json — 20 id 정확 커버리지(순서 포함), 성사·시세 확정 어휘 금지,
    명의자 안내가 '명의자'를, 읽는 법이 '결과가 정해진 때가 아니'를 밝히는지."""
    head = "interpretations/real_estate_deal_lens.json"
    errors: list[str] = []
    got = tuple(it.id for it in file.items)
    if got != REAL_ESTATE_DEAL_LENS_IDS:
        errors.append(f"{head}: id 가 정의와 다름 — {got}")
    for name, text in (
        ("ownerNote", file.owner_note), ("readingNote", file.reading_note),
        ("mixedNote", file.mixed_note), *((it.id, it.text) for it in file.items),
    ):
        for bad in _REAL_ESTATE_DEAL_BANNED:
            if bad in text:
                errors.append(f"{head}: {name} 문구에 금지 어휘 '{bad}'")
    if "명의자" not in file.owner_note:
        errors.append(f"{head}: ownerNote 는 명의자 기준임을 밝혀야 함")
    if "결과가 정해진 때가 아니" not in file.reading_note:
        errors.append(f"{head}: readingNote 는 운이 결과가 정해진 때가 아님을 밝혀야 함")
    return errors


def _lint_study_structure(file: StudyStructureFile) -> list[str]:
    """study_structure.json — 6 id 정확 커버리지(순서 포함), 당락 확정·낙인 어휘 금지."""
    head = "interpretations/study_structure.json"
    errors: list[str] = []
    got = tuple(it.id for it in file.items)
    if got != STUDY_STRUCTURE_IDS:
        errors.append(f"{head}: id 가 정의와 다름 — {got}")
    for it in file.items:
        for bad in _EXAM_RISK_BANNED:
            if bad in f"{it.text} {it.text_byeong or ''}":
                errors.append(f"{head}: {it.id} 문구에 금지 어휘 '{bad}'")
    return errors


#: 관계 결 문구 낙인·단정 어휘(2026-10-29 — 강의의 '조심해야 할 사주'·마마보이·무속인 프레임 차단).
_RELATIONSHIP_TENDENCY_BANNED = (
    "마마보이", "무속", "팔자가 드세", "피해야", "2% 부족", "반드시", "무조건",
)


def _lint_relationship_tendency_text(file: RelationshipTendencyTextFile) -> list[str]:
    """relationship_tendency_text.json — 7 id 정확 커버리지·낙인/단정 어휘 금지."""
    head = "interpretations/relationship_tendency_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if len(set(ids)) != 7:
        errors.append(f"{head}: id 중복 또는 7종 아님 — {ids}")
    for it in file.items:
        for bad in _RELATIONSHIP_TENDENCY_BANNED:
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 금지 어휘 '{bad}'")
    return errors


#: 십성군 상생 순서 — 세운 천간이 두 해씩 넘어가는 순서(비겁→식상→재성→관성→인성→비겁).
_LUCK_PHASE_NEXT_GROUP: dict[str, str] = {
    "비겁": "식상", "식상": "재성", "재성": "관성", "관성": "인성", "인성": "비겁",
}


def _lint_luck_phase_text(file: LuckPhaseTextFile) -> list[str]:
    """luck_phase_text.json — 항목 4종 정확 커버리지·나이 구간 정합·쌍이 상생 순서의 이웃인지·
    틀의 자리표시자·단정 어휘 금지."""
    head = "interpretations/luck_phase_text.json"
    errors: list[str] = []
    banned = ("반드시", "확실히", "틀림없이", "무조건", "합격한다", "취업한다", "임신")
    stage = file.daewoon_life_stage
    ids = sorted(it.id for it in stage.items)
    if ids != ["child", "job", "study", "study_outside"]:
        errors.append(
            f"{head}: daewoonLifeStage id 는 study·study_outside·job·child 4종이어야 함 — {ids}"
        )
    expected_group = {"study": "인성", "study_outside": "식상", "job": "관성", "child": "식상"}
    for it in stage.items:
        if expected_group.get(it.id) != it.group:
            errors.append(f"{head}: {it.id} 의 group 이 {expected_group.get(it.id)} 가 아님")
        outside = it.id == "study_outside"
        if sorted(it.extra_groups) != (["비겁", "재성"] if outside else []):
            errors.append(f"{head}: {it.id} 의 extraGroups 가 정의와 다름 — {it.extra_groups}")
        if it.unless_group != ("인성" if outside else None):
            errors.append(f"{head}: {it.id} 의 unlessGroup 이 정의와 다름 — {it.unless_group}")
        if it.age_from is not None and it.age_from >= it.age_to:
            errors.append(f"{head}: {it.id} 나이 구간이 뒤집힘({it.age_from}~{it.age_to})")
        for field, text in (("text", it.text), ("textAbsent", it.text_absent)):
            for bad in banned:
                if text and bad in text:
                    errors.append(f"{head}: {it.id} {field} 에 금지 어휘 '{bad}'")
    shift = file.year_stem_shift
    for name, tmpl, keys in (
        ("enter", shift.enter, ("{this}", "{prev}", "{cur}", "{body}")),
        ("ahead", shift.ahead, ("{next_year}", "{cur}", "{next}", "{body}")),
    ):
        for key in keys:
            if key not in tmpl:
                errors.append(f"{head}: yearStemShift.{name} 틀에 {key} 없음")
    seen: set[str] = set()
    for pair in shift.pairs:
        name = f"{pair.from_group}>{pair.to_group}"
        if _LUCK_PHASE_NEXT_GROUP.get(pair.from_group) != pair.to_group:
            errors.append(f"{head}: {name} 은 세운 천간이 넘어가는 순서(상생)의 이웃이 아님")
        if name in seen:
            errors.append(f"{head}: {name} 쌍 중복")
        seen.add(name)
        for field, text in (("enter", pair.enter), ("ahead", pair.ahead)):
            for bad in banned:
                if bad in text:
                    errors.append(f"{head}: {name} {field} 에 금지 어휘 '{bad}'")
            if not text.rstrip().endswith(("요.", "세요.")):
                errors.append(f"{head}: {name} {field} 는 해요체로 끝낸다")
    return errors


#: stage_motion_text.json — 오르는 순서(절→제왕)와 내리는 순서(제왕→절). 같은 글의 규칙.
_STAGE_MOTION_RISING = ("절", "태", "양", "장생", "목욕", "관대", "건록", "제왕")
_STAGE_MOTION_FALLING = ("제왕", "쇠", "병", "사", "묘", "절")


def _lint_stage_motion_text(file: StageMotionTextFile) -> list[str]:
    """stage_motion_text.json — 12운성 정확 커버리지·높이 순서·키 집합·금지 어휘.

    높이는 절→제왕으로 단계마다 오르고 제왕→절로 단계마다 내려야 한다(양 에너지가 태부터 제왕까지
    늘고 음 에너지가 쇠부터 절까지 는다는 글의 규칙). '안'을 덜 하는 때로 읽히게 하는 낱말(소극·
    움츠러)과 결과를 확정하는 낱말은 문구에 싣지 않는다 — 머리말은 그 낱말을 금지 예시로 들므로
    검사에서 뺀다.
    """
    head = "interpretations/stage_motion_text.json"
    errors: list[str] = []
    height = {it.stage: it.height for it in file.stages}
    if set(height) != set(TWELVE_STAGES) or len(file.stages) != 12:
        errors.append(f"{head}: 12운성 커버리지 불일치 — {sorted(height)}")
        return errors
    for order, label in ((_STAGE_MOTION_RISING, "오르는"), (_STAGE_MOTION_FALLING, "내리는")):
        seq = [height[name] for name in order]
        rising = label == "오르는"
        if any((b <= a) if rising else (b >= a) for a, b in zip(seq, seq[1:], strict=False)):
            pairs = dict(zip(order, seq, strict=True))
            errors.append(f"{head}: {label} 순서의 높이가 단조롭지 않다 — {pairs}")
    if set(file.sides) != {"out", "in"}:
        errors.append(f"{head}: sides 키 집합 불일치 — {sorted(file.sides)}")
    if set(file.quadrants) != {"out_good", "out_hard", "in_good", "in_hard"}:
        errors.append(f"{head}: quadrants 키 집합 불일치 — {sorted(file.quadrants)}")
    if set(file.shifts) != {"up", "down", "flat"}:
        errors.append(f"{head}: shifts 키 집합 불일치 — {sorted(file.shifts)}")
    texts = {
        **{f"sides.{k}": f"{v.label} {v.text}" for k, v in file.sides.items()},
        **{f"quadrants.{k}": v for k, v in file.quadrants.items()},
        **{f"shifts.{k}": v for k, v in file.shifts.items()},
    }
    for key, text in texts.items():
        for bad in ("반드시", "확실히", "틀림없이", "무조건", "소극", "움츠러", "{", "}"):
            if bad in text:
                errors.append(f"{head}: {key} 문구에 금지 어휘 '{bad}'")
    return errors


def _lint_daewoon_turn_text(file: DaewoonTurnTextFile) -> list[str]:
    """daewoon_turn_text.json — 10 id 정확 커버리지·단정 어휘 금지·틀 자리표시 점검.

    2026-12-11: 금액 숫자('만 원')와 관계를 끊으라는 낱말(이혼·헤어지)은 싣지 않는다(데굴님 결정).
    `shift_year_note` 는 엔진 값 자리표시 {year}·{ganji}·{event} 를 모두 가져야 하고, 다른 항목은
    자리표시를 갖지 않는다.
    """
    head = "interpretations/daewoon_turn_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if len(set(ids)) != 10 or len(ids) != 10:
        errors.append(f"{head}: id 중복 또는 10종 아님 — {ids}")
    for it in file.items:
        for bad in ("반드시", "확실히", "틀림없이", "무조건", "나락", "만 원", "이혼", "헤어지"):
            if bad in it.text:
                errors.append(f"{head}: {it.id} 문구에 금지 어휘 '{bad}'")
        slots = [slot for slot in ("{year}", "{ganji}", "{event}") if slot in it.text]
        if it.id == "shift_year_note" and len(slots) != 3:
            errors.append(f"{head}: shift_year_note 자리표시 누락 — {slots}")
        if it.id != "shift_year_note" and ("{" in it.text or "}" in it.text):
            errors.append(f"{head}: {it.id} 문구에 자리표시가 있다")
    return errors


#: yearly_environment.json 관계 어휘 키 — 모듈 `yearly_environment` 가 쓰는 키와 1:1.
_YEARLY_ENV_RELATION_KEYS = frozenset({
    "stem_clash", "stem_combination", "branch_clash", "branch_six_combination",
    "branch_half_harmony", "branch_harmony_partial", "branch_directional_partial",
    "branch_punishment", "branch_self_punishment", "branch_break", "branch_harm", "none",
})
_YEARLY_ENV_ROOTING_KEYS = frozenset({"luck_only", "both", "month_only", "neither"})


def _lint_yearly_environment(file: YearlyEnvironmentFile) -> list[str]:
    """yearly_environment.json — 십성 10·운성 12 정확 커버리지·관계/통근 키 집합·단정 어휘 금지."""
    head = "interpretations/yearly_environment.json"
    errors: list[str] = []
    got_tg = {it.ten_god for it in file.ten_god_env}
    if got_tg != set(_TEN_GOD_NAMES):
        errors.append(f"{head}: 십성 커버리지 불일치 — {sorted(got_tg)}")
    got_st = {it.stage for it in file.stage_env}
    if got_st != set(TWELVE_STAGES):
        errors.append(f"{head}: 운성 커버리지 불일치 — {sorted(got_st)}")
    if set(file.relation_env) != _YEARLY_ENV_RELATION_KEYS:
        errors.append(f"{head}: relationEnv 키 집합 불일치 — {sorted(file.relation_env)}")
    if set(file.rooting_env) != _YEARLY_ENV_ROOTING_KEYS:
        errors.append(f"{head}: rootingEnv 키 집합 불일치 — {sorted(file.rooting_env)}")
    texts = (
        [(f"tenGodEnv/{it.ten_god}", it.forward) for it in file.ten_god_env]
        + [(f"tenGodEnv/{it.ten_god}/reverse", it.reverse) for it in file.ten_god_env]
        + [(f"stageEnv/{it.stage}", it.text) for it in file.stage_env]
        + [(f"relationEnv/{k}", v) for k, v in file.relation_env.items()]
        + [(f"rootingEnv/{k}", v) for k, v in file.rooting_env.items()]
        + [("synthesis", file.synthesis)]
    )
    for where, text in texts:
        for bad in _ASSERTIVE_WORDS:
            if bad in text and not (where == "synthesis" and bad == "무조건"):
                errors.append(f"{head}: {where} 문구에 단정 어휘 '{bad}'")
    return errors


def _lint_dohwa_text(file: DohwaTextFile) -> list[str]:
    """dohwa_text.json — 유형 4종·십성군 5종 정확 커버리지, 라벨·소속 십성 정합."""
    errors: list[str] = []
    head = "interpretations/dohwa_text.json"
    if sorted(t.key for t in file.types) != ["jin", "naked", "sajeong", "wolldam"]:
        errors.append(f"{head}: 유형은 sajeong·jin·wolldam·naked 각 1건이어야 한다")
    if sorted(c.group for c in file.combos) != sorted(_DOHWA_GROUP_TEN_GODS):
        errors.append(f"{head}: 십성군 5종(비겁·식상·재성·관성·인성) 각 1건이어야 한다")
    for c in file.combos:
        if c.label != f"{c.group}도화":
            errors.append(f"{head}: {c.group} 라벨은 '{c.group}도화'여야 한다(현재 {c.label})")
        if set(c.ten_gods) != _DOHWA_GROUP_TEN_GODS.get(c.group, set()):
            errors.append(f"{head}: {c.group} 소속 십성 불일치 — {c.ten_gods}")
    errors.extend(_scene_text_errors(head, "absentNote", [("absentNote", file.absent_note)]))
    return errors


#: 2026-12-03 데굴님 결정(8차 결정 4): 바람기는 돌려 말하지 않고 낱말 그대로 '이 명식 또는 상대에게
#: 그런 면이 있으니 주의하라' 꼴로 싣는다 — '외도'·'바람'은 금지 목록에서 뺐다. 사람에게 붙이는
#: 낙인 이름('바람둥이')과 결과 확정 어휘는 그대로 막는다.
_LOVE_TYPE_BANNED = ("바람둥이", "과부", "반드시", "확정")


def _lint_love_types(file: LoveTypesFile) -> list[str]:
    """love_types.json — 십성군 5종 정확 커버리지·소속 십성 정합·낙인/단정 어휘 금지."""
    errors: list[str] = []
    head = "interpretations/love_types.json"
    if sorted(i.group for i in file.items) != sorted(_DOHWA_GROUP_TEN_GODS):
        errors.append(f"{head}: 십성군 5종(비겁·식상·재성·관성·인성) 각 1건이어야 한다")
    for i in file.items:
        if set(i.ten_gods) != _DOHWA_GROUP_TEN_GODS.get(i.group, set()):
            errors.append(f"{head}: {i.group} 소속 십성 불일치 — {i.ten_gods}")
        text = " ".join((
            i.meaning, i.psychology, i.wants, i.approach, i.caution, i.absent, i.in_love,
            i.lingering,
        ))
        for w in _LOVE_TYPE_BANNED:
            if w in text:
                errors.append(f"{head}: {i.group} 문구에 금지 어휘 '{w}'")
    return errors


_REPETITION_TEN_GODS = (
    "비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인",
)


def _lint_repetition_text(file: RepetitionTextFile) -> list[str]:
    """repetition_text.json — 글자 정확 커버리지·필수 원칙·단정 어휘 금지."""
    errors: list[str] = []
    head = "interpretations/repetition_text.json"
    if sorted(i.char for i in file.stems) != sorted(_STEMS_ORDER):
        errors.append(f"{head}: 천간 10종 각 1건이어야 한다")
    if sorted(i.char for i in file.branches) != sorted(_BRANCHES_ORDER):
        errors.append(f"{head}: 지지 12종 각 1건이어야 한다")
    if sorted(i.char for i in file.self_punishment) != sorted("辰午酉亥"):
        errors.append(f"{head}: 자형은 辰·午·酉·亥 4종이어야 한다")
    if sorted(i.char for i in file.ten_gods) != sorted(_REPETITION_TEN_GODS):
        errors.append(f"{head}: 십성 10종(비견~정인) 각 1건이어야 한다")
    for key in (
        "no_event", "no_fixed_fortune", "group_not_pairs", "luck_activation", "ten_god_first",
    ):
        if key not in file.principles:
            errors.append(f"{head}: principles.{key} 필수")
    texts = [i.base for i in file.stems] + [i.excess for i in file.stems]
    texts += [i.base for i in file.ten_gods] + [i.excess for i in file.ten_gods]
    texts += [i.base for i in file.branches]
    texts += [t for i in file.self_punishment for t in (i.center, i.positive, i.negative)]
    texts += [i.activation for i in file.self_punishment if i.activation]
    texts += [i.text for i in file.palace]
    for w in _LOVE_TYPE_BANNED:
        if any(w in t for t in texts):
            errors.append(f"{head}: 금지 어휘 '{w}'")
    # 궁위 항목: (글자, 궁위) 중복 금지, 있으면 원칙 palace_possibility 필수(가능성≠단정 규약).
    seen: set[tuple[str, str]] = set()
    for i in file.palace:
        pk = (str(i.char), str(i.palace))
        if pk in seen:
            errors.append(f"{head}: 궁위 항목 중복 {pk}")
        seen.add(pk)
    if file.palace and "palace_possibility" not in file.principles:
        errors.append(f"{head}: palace 항목이 있으면 principles.palace_possibility 필수")
    return errors


def _lint_ten_god_group_traits(file: TenGodGroupTraitsFile) -> list[str]:
    """ten_god_group_traits.json — 십성군 5종 정확 커버리지·낙인/단정 어휘 금지."""
    errors: list[str] = []
    head = "interpretations/ten_god_group_traits.json"
    if sorted(i.group for i in file.items) != sorted(_DOHWA_GROUP_TEN_GODS):
        errors.append(f"{head}: 십성군 5종(비겁·식상·재성·관성·인성) 각 1건이어야 한다")
    for i in file.items:
        text = " ".join((i.face_a, i.face_b, i.trigger, i.lean_a or ""))
        if (i.lean_a is None) != (not i.lean_a_when_absent):
            errors.append(f"{head}: {i.group} leanA 와 leanAWhenAbsent 는 함께 있어야 한다")
        for w in _LOVE_TYPE_BANNED:
            if w in text:
                errors.append(f"{head}: {i.group} 문구에 금지 어휘 '{w}'")
        # 1.2.0 장면 칸 — 단정 어휘·진단명·낙인 어휘 금지, 있음/부재 장면 중복 금지.
        scene_fields = [
            *_scene_mixin_fields(i), *(("scenesAbsent", s) for s in (i.scenes_absent or [])),
            ("study", i.study), ("parting", i.parting),
            ("teaseAbsent", i.tease_absent), ("adviceAbsent", i.advice_absent),
            ("enabledBy", i.enabled_by), ("shareOut", i.share_out),
        ]
        errors.extend(_scene_text_errors(head, i.group, scene_fields))
        for field, scene in scene_fields:
            for w in _LOVE_TYPE_BANNED:
                if scene and w in scene:
                    errors.append(f"{head}: {i.group} {field} 에 금지 어휘 '{w}'")
        every = [*(i.scenes or []), *(i.scenes_absent or [])]
        if len(set(every)) != len(every):
            errors.append(f"{head}: {i.group} 장면 문장이 중복")
    return errors


def _lint_ten_god_relations(file: TenGodRelationsFile) -> list[str]:
    """ten_god_relations.json — 십성군 5종 정확 커버리지·소속 십성·조건 십성 정합."""
    errors: list[str] = []
    head = "interpretations/ten_god_relations.json"
    if sorted(i.group for i in file.items) != sorted(_DOHWA_GROUP_TEN_GODS):
        errors.append(f"{head}: 십성군 5종(비겁·식상·재성·관성·인성) 각 1건이어야 한다")
    for i in file.items:
        members = _DOHWA_GROUP_TEN_GODS.get(i.group, set())
        if set(i.ten_gods) != members:
            errors.append(f"{head}: {i.group} 소속 십성 불일치 — {i.ten_gods}")
        if not set(i.social_note) <= members:
            errors.append(f"{head}: {i.group} socialNote 키가 소속 십성이 아니다")
        for f in i.family:
            if not set(f.ten_gods) <= members:
                errors.append(f"{head}: {i.group} 가족 '{f.label}' 조건 십성이 소속 밖")
    return errors


def _lint_ilju(file: IljuFile) -> list[str]:
    """ilju.json 교차검증 — 60갑자 커버리지 + computed 블록 ↔ 만세력 계산 전수 대조."""
    errors: list[str] = []
    expected_order = [_STEMS_ORDER[i % 10] + _BRANCHES_ORDER[i % 12] for i in range(60)]
    got = [item.ganji for item in file.items]
    if got != expected_order:
        errors.append("interpretations/ilju.json: 60갑자 순서/커버리지 불일치 (甲子→癸亥 순)")
        return errors
    for item in file.items:
        stem, branch = Stem(item.ganji[0]), Branch(item.ganji[1])
        hidden = [entry[0].value for entry in hidden_stems_for(branch)]
        main = next(entry[0] for entry in hidden_stems_for(branch) if entry[1].value == "main")
        expected_ten_god = str(ten_god(stem, Stem(main.value)))
        if item.computed.ilji_ten_god != expected_ten_god:
            errors.append(
                f"interpretations/ilju.json: {item.ganji} iljiTenGod="
                f"{item.computed.ilji_ten_god} ≠ 엔진 {expected_ten_god}"
            )
        expected_stage = _expected_twelve_stage(stem, branch)
        if item.computed.twelve_stage != expected_stage:
            errors.append(
                f"interpretations/ilju.json: {item.ganji} twelveStage="
                f"{item.computed.twelve_stage} ≠ 엔진 {expected_stage}"
            )
        if item.computed.hidden_stems != hidden:
            errors.append(
                f"interpretations/ilju.json: {item.ganji} hiddenStems 불일치 — 엔진 {hidden}"
            )
        element = STEM_ELEMENT[stem]
        expected_color = _ELEMENT_COLOR[str(getattr(element, "value", element))]
        if item.animal.color != expected_color:
            errors.append(
                f"interpretations/ilju.json: {item.ganji} 동물 색 {item.animal.color}"
                f" ≠ 오행색 {expected_color}"
            )
        if item.animal.name != _BRANCH_ZODIAC[item.ganji[1]]:
            errors.append(
                f"interpretations/ilju.json: {item.ganji} 띠 동물 {item.animal.name}"
                f" ≠ {_BRANCH_ZODIAC[item.ganji[1]]}"
            )
        errors += _lint_ilju_wealth_claims(item)
        scene_fields = _scene_mixin_fields(item)
        errors.extend(_scene_text_errors("interpretations/ilju.json", item.ganji, scene_fields))
        errors.extend(_stigma_errors("interpretations/ilju.json", item.ganji, scene_fields))
        scenes = item.scenes or []
        if len(set(scenes)) != len(scenes):
            errors.append(f"interpretations/ilju.json: {item.ganji} scenes 에 같은 문장이 중복")
        errors += _lint_ilju_daily_lines(item)
    errors += _lint_ilju_daily_unique(file)
    return errors


#: 일주 문장에 쓰지 않는 낱말 — 특정 작품·세계관의 상황 예시를 끌어오지 않는다(2026-12-02 데굴님:
#: "상황에 대한 예시는 저작권이 있는 자료 … 일주별 성향 중심으로 행동이나 사고 패턴을 가져와서").
_ILJU_SOURCE_SCENE_WORDS: tuple[str, ...] = (
    "좀비", "백신", "로판", "판타지", "왕자", "공주", "영애", "대공", "황태자", "마왕", "기사단",
    "기숙사", "마법", "신화", "올림포스", "저승", "제우스", "하데스", "헤라", "아폴론", "아테나",
)


def _lint_ilju_patterns(item: IljuItem) -> list[str]:
    """일주 행동·생각 패턴·장면 줄 검사 — 패턴 세 칸이 있고 평서체이며, 특정 작품·세계관 낱말과
    단정 어휘·진단명·낙인 어휘가 없다."""
    head = "interpretations/ilju.json"
    errors: list[str] = []
    if item.patterns is None:
        return [f"{head}: {item.ganji} patterns 없음"]
    fields: list[tuple[str, str | None]] = [
        ("patterns.crisis", item.patterns.crisis), ("patterns.group", item.patterns.group),
        ("patterns.bond", item.patterns.bond),
    ]
    for field, text in fields:
        if text and not text.endswith("다."):
            errors.append(f"{head}: {item.ganji} {field} 가 평서체('다.')로 끝나지 않음")
    errors.extend(_scene_text_errors(head, item.ganji, fields))
    errors.extend(_stigma_errors(head, item.ganji, fields))
    # 장면 세 줄의 틀(2026-12-02) — 속으로는(천간에서 온 뜻) / 둘째 줄(지지에서 온 드러내는
    # 방식) / 그래서(둘이 맞물린 결과). 둘째 줄 머리는 뜻으로 고른다(2026-12-14, docs/17 §50) —
    # 속과 겉이 맞서면 '겉으로는', 같은 오행이라 보이는 그대로면 '겉으로도', 그 밖에는 '평소에는'.
    # 세 줄은 프롬프트에 늘 함께 실린다. 한 줄씩 떼어 보이는 표시용 줄은 `_lint_ilju_daily_lines`.
    lines = item.scenes or []
    if len(lines) != len(_ILJU_SCENE_HEADS) or not all(
        line.startswith(heads) for line, heads in zip(lines, _ILJU_SCENE_HEADS, strict=False)
    ):
        errors.append(
            f"{head}: {item.ganji} scenes 는 "
            "'속으로는 / 겉으로는(겉으로도·평소에는) / 그래서' 세 줄이어야 함"
        )
    every = [*fields, *(("scenes", s) for s in (item.scenes or [])), ("tease", item.tease)]
    for field, text in every:
        for bad in _ILJU_SOURCE_SCENE_WORDS:
            if text and bad in text:
                errors.append(f"{head}: {item.ganji} {field} 에 특정 작품·세계관 낱말 '{bad}'")
    return errors


#: 오늘의 운세 카드에 그대로 보이는 일주 표시용 줄의 길이 상한(docs/17 §41).
_ILJU_DAILY_LINE_MAX = 80

#: 일주 장면 세 줄(scenes)의 줄별 머리말 — 둘째 줄은 뜻으로 고른다(docs/17 §50).
_ILJU_SCENE_HEADS: tuple[tuple[str, ...], ...] = (
    ("속으로는 ",), ("겉으로는 ", "겉으로도 ", "평소에는 "), ("그래서 ",),
)

#: 일주 표시용 줄(dailyScenes) 수 — 그 일주만의 성향 세 문장(docs/17 §51, 2026-12-16).
#: 1.6.0(§50)에서는 두 문장(속과 겉 한 문장 + 맞물린 결과 한 문장)이었다.
_ILJU_DAILY_SCENE_COUNT = 3

#: 표시용 줄이 시작할 수 없는 말 — 카드는 한 줄만 떼어 보여 주므로 앞 문장에 기대는 머리말과
#: 이음말로 시작하면 조각 문장이 된다(2026-12-14 데굴님 지적, docs/17 §50).
_ILJU_DAILY_DANGLING_HEADS: tuple[str, ...] = (
    "속으로는 ", "겉으로도 ", "평소에는 ", "그래서 ", "그런데 ", "하지만 ", "그러나 ", "그리고 ",
    "그러면서 ", "그러니 ", "그 마음", "그것", "또 ", "대신 ",
)


def _lint_ilju_daily_lines(item: IljuItem) -> list[str]:
    """일주 표시용 칸(dailyScenes·dailyPatterns·dailyTeases·dailyHowToTreat) 검사 — 오늘의 운세
    카드 노출 문장(docs/17 §41·§51).

    성향 문장은 혼자 읽히는 세 문장이어야 하고(앞 문장에 기대는 머리말·이음말로 시작하지 않음,
    docs/17 §50), 성향 문장이 있는 일주는 상황별 줄 세 칸을 갖추며, 대하는 법 유무가 장면 칸과
    같고, 해요체로 끝나고, 화면 문장 규칙(명리 용어·단정 어휘·진단명·낙인 어휘·특정 작품 낱말
    금지, 길이 상한)을 지킨다. 한 카드 안에 같은 문장이 두 번 나오지 않는다. 카드에 싣는 놀림 줄
    (dailyTeases)은 '~사람.' 꼴이고 닥치는 일을 놀리지 않는다 — 그 줄이 일주 사전 `tease` 나 말맛
    사전의 그 일주 줄인지는 말맛 사전 검사(`_lint_scene_bank`)가 본다.
    """
    head = "interpretations/ilju.json"
    errors: list[str] = []
    daily = item.daily_scenes or []
    if item.scenes and len(daily) != _ILJU_DAILY_SCENE_COUNT:
        errors.append(
            f"{head}: {item.ganji} dailyScenes {len(daily)}줄 ≠ {_ILJU_DAILY_SCENE_COUNT}줄"
        )
    if daily and item.daily_patterns is None:
        errors.append(
            f"{head}: {item.ganji} dailyPatterns 없음(성향 문장이 있으면 상황별 줄도 둔다)"
        )
    situations: list[tuple[str, str | None]] = []
    if item.daily_patterns is not None:
        situations = [
            ("dailyPatterns.crisis", item.daily_patterns.crisis),
            ("dailyPatterns.group", item.daily_patterns.group),
            ("dailyPatterns.bond", item.daily_patterns.bond),
        ]
    sentences: list[tuple[str, str | None]] = [
        *(("dailyScenes", line) for line in daily), *situations,
    ]
    for field, line in sentences:
        if not line:
            continue
        # '겉으로는 …'은 같은 문장 안에 맞서는 절이 있을 때만 머리에 올 수 있다. 짝 없이
        # '겉으로는 …요.'로 끝나면 앞 문장이 빠진 조각이다.
        bare_outer = line.startswith("겉으로는 ") and "," not in line
        if bare_outer or line.startswith(_ILJU_DAILY_DANGLING_HEADS):
            errors.append(
                f"{head}: {item.ganji} {field} 가 앞 문장에 기대는 말로 시작 — {line}"
            )
    if (item.daily_how_to_treat is None) != (item.how_to_treat is None):
        errors.append(f"{head}: {item.ganji} dailyHowToTreat 유무가 howToTreat 와 다름")
    texts = [line for _field, line in sentences if line]
    if len(set(texts)) != len(texts):
        errors.append(
            f"{head}: {item.ganji} 표시용 줄(dailyScenes·dailyPatterns)에 같은 문장이 중복"
        )
    shown: list[tuple[str, str | None]] = [
        *sentences, ("dailyHowToTreat", item.daily_how_to_treat),
    ]
    for field, text in shown:
        if not text:
            continue
        if not text.endswith("요."):
            errors.append(f"{head}: {item.ganji} {field} 가 해요체('요.')로 끝나지 않음 — {text}")
    teases = item.daily_teases or []
    if len(set(teases)) != len(teases):
        errors.append(f"{head}: {item.ganji} dailyTeases 에 같은 줄이 중복")
    if teases and not daily:
        errors.append(
            f"{head}: {item.ganji} dailyTeases 는 성향 문장(dailyScenes)이 있을 때만 둔다"
        )
    for tease in teases:
        shown.append(("dailyTeases", tease))
        if not tease.endswith("사람."):
            errors.append(f"{head}: {item.ganji} dailyTeases 가 '~사람.' 꼴이 아님 — {tease}")
        for bad in _FLOW_BRIEF_TEASE_BANNED:
            if bad in tease:
                errors.append(f"{head}: {item.ganji} dailyTeases 가 닥치는 일 '{bad}' 을 놀림")
    if daily:  # 놀림 줄(tease)은 채팅·리포트 재료이자 카드 후보다 — 화면 규칙을 같이 지킨다
        shown.append(("tease", item.tease))
        for bad in _FLOW_BRIEF_TEASE_BANNED:
            if item.tease and bad in item.tease:
                errors.append(f"{head}: {item.ganji} tease 가 닥치는 일 '{bad}' 을 놀림")
    for field, text in shown:
        if not text:
            continue
        if len(text) > _ILJU_DAILY_LINE_MAX:
            errors.append(
                f"{head}: {item.ganji} {field} {len(text)}자 > {_ILJU_DAILY_LINE_MAX}"
            )
        for term in _FLOW_BRIEF_TERMS:
            if term in text:
                errors.append(f"{head}: {item.ganji} {field} 에 명리 용어 '{term}'")
    for field, text in [*situations, *(("dailyScenes", line) for line in daily)]:
        for bad in _ILJU_SOURCE_SCENE_WORDS:
            if text and bad in text:
                errors.append(f"{head}: {item.ganji} {field} 에 특정 작품·세계관 낱말 '{bad}'")
    daily_fields = [f for f in shown if f[0] not in ("tease", "dailyTeases")]
    errors.extend(_scene_text_errors(head, item.ganji, daily_fields))
    errors.extend(_stigma_errors(head, item.ganji, daily_fields))
    errors.extend(_lint_ilju_patterns(item))
    return errors


def _lint_ilju_daily_unique(file: IljuFile) -> list[str]:
    """일주 카드 표시용 줄이 일주마다 고유한지 — 같은 문장·같은 놀림 줄이 두 일주에 실리지 않는다.

    2026-12-16(docs/17 §51): 카드를 일주마다 고정하면서, 같은 일간·일지의 다른 일주와 같은 줄을
    돌려 쓰던 문제를 사전 단계에서 막는다. 구절 단위로 닮은 정도는 회귀 테스트가 잰다.
    """
    head = "interpretations/ilju.json"
    errors: list[str] = []
    owner: dict[str, str] = {}
    for item in file.items:
        lines = list(item.daily_scenes or [])
        if item.daily_patterns is not None:
            lines += [
                item.daily_patterns.crisis, item.daily_patterns.group, item.daily_patterns.bond,
            ]
        lines += list(item.daily_teases or [])
        for line in lines:
            first = owner.setdefault(line, item.ganji)
            if first != item.ganji:
                errors.append(f"{head}: {item.ganji} 표시용 줄이 {first} 와 같음 — {line}")
    return errors


def _lint_ilju_wealth_claims(item: IljuItem) -> list[str]:
    """재물 주장 태그 교차검증 — 원문 존재·유형 정합·복합 문장 절 기록.

    태그 원문이 사전 본문과 어긋나면 생략 규칙이 조용히 무력화되므로 lint 단계에서 막는다.
    """
    errors: list[str] = []
    head = f"interpretations/ilju.json: {item.ganji} wealth_claims"
    seen: set[tuple[str, str]] = set()
    for claim in item.wealth_claims:
        key = (claim.field, claim.text)
        if key in seen:
            errors.append(f"{head} 중복 태그 — {claim.text}")
        seen.add(key)
        if claim.field == "imagery":
            found = claim.text == item.imagery
        elif claim.field == "narrative":
            found = claim.text in item.narrative
        else:
            found = claim.text in getattr(item.traits, claim.field.split(".", 1)[1])
        if not found:
            errors.append(f"{head} 원문 없음({claim.field}) — {claim.text}")
        if (claim.type == "ability") != (claim.ability_kind is not None):
            errors.append(f"{head} ability_kind 는 type=ability 에만(필수) — {claim.text}")
        if claim.split_review and not any(
            c.type in ("other", "cultural_symbol", "interest") for c in claim.clauses
        ):
            errors.append(f"{head} split_review 인데 재물 무관 절 기록 없음 — {claim.text}")
    return errors


def _lint_ten_gods_text(file: TenGodsTextFile) -> list[str]:
    """ten_gods_text.json — 십성 10종 정확 커버리지."""
    head = "interpretations/ten_gods_text.json"
    got = {item.ten_god for item in file.items}
    if got != set(_TEN_GOD_NAMES):
        return [f"{head}: 십성 커버리지 불일치 — {sorted(got)}"]
    errors: list[str] = []
    for item in file.items:
        errors.extend(_scene_text_errors(head, item.ten_god, _scene_mixin_fields(item)))
    return errors


def _lint_twelve_stages_text(file: TwelveStagesTextFile) -> list[str]:
    """twelve_stages_text.json — 12종 정확 커버리지(엔진 상수 기준) + 궁위별 4칸·단정 금지."""
    head = "interpretations/twelve_stages_text.json"
    got = {item.stage for item in file.items}
    if got != set(TWELVE_STAGES):
        return [f"{head}: 운성 커버리지 불일치 — {sorted(got)}"]
    errors: list[str] = []
    for item in file.items:
        if set(item.natal_by_palace) != {"year", "month", "day", "hour"}:
            errors.append(f"{head}: {item.stage} natal_by_palace 키는 year/month/day/hour 4칸")
        for palace, text in item.natal_by_palace.items():
            if len(text.strip()) < 15:
                errors.append(f"{head}: {item.stage}/{palace} 문장이 너무 짧다")
            for bad in ("반드시", "확실히", "틀림없이", "무조건"):
                if bad in text:
                    errors.append(f"{head}: {item.stage}/{palace} 단정 어휘 '{bad}'")
    return errors


_ASSERTIVE_WORDS = ("반드시", "확실히", "틀림없이", "무조건")


def _lint_relation_palace_pairs(file: RelationPalacePairsFile) -> list[str]:
    """relation_palace_pairs_text.json — 3종 × 6쌍 정확 커버리지·단정 어휘 금지."""
    head = "interpretations/relation_palace_pairs_text.json"
    errors: list[str] = []
    got = {(it.kind, it.pair) for it in file.items}
    kinds = ("clash", "break", "harm")
    pairs = ("year-month", "year-day", "year-hour", "month-day", "month-hour", "day-hour")
    want = {(k, p) for k in kinds for p in pairs}
    if got != want:
        errors.append(f"{head}: kind×pair 커버리지 불일치 — 누락 {sorted(want - got)}")
    for it in file.items:
        for bad in _ASSERTIVE_WORDS:
            if bad in it.text:
                errors.append(f"{head}: {it.kind}/{it.pair} 단정 어휘 '{bad}'")
    return errors


def _lint_void_ten_god_text(file: VoidTenGodTextFile) -> list[str]:
    """void_ten_god_text.json — 10십성 정확 커버리지·단정 어휘 금지."""
    head = "interpretations/void_ten_god_text.json"
    errors: list[str] = []
    got = {it.ten_god for it in file.items}
    want = {"비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인"}
    if got != want:
        errors.append(f"{head}: 십성 커버리지 불일치 — {sorted(got ^ want)}")
    for it in file.items:
        for bad in _ASSERTIVE_WORDS:
            for fld in ("text", "indirect", "utilization"):
                val = getattr(it, fld) or ""
                if bad in val:
                    errors.append(f"{head}: {it.ten_god}.{fld} 단정 어휘 '{bad}'")
        if it.evidence_status not in (None, *_VOID_EVIDENCE):
            errors.append(f"{head}: {it.ten_god} evidence_status 값 오류 '{it.evidence_status}'")
        errors.extend(_scene_text_errors(
            head, it.ten_god, [(f"bySex.{k}", v) for k, v in (it.by_sex or {}).items()],
        ))
    if file.general is not None:
        errors.extend(_scene_text_errors(head, "general", [
            ("text", file.general.text), ("advice", file.general.advice),
            ("letGo", file.general.let_go),
            ("releaseCaution", file.general.release_caution),
            *(("scenes", sc) for sc in file.general.scenes),
        ]))
    if file.palaces is not None:
        if sorted(pl.palace for pl in file.palaces) != ["hour", "month", "year"]:
            errors.append(f"{head}: palaces 는 year·month·hour 각 1건이어야 한다(일주는 공망 기준)")
        for pl in file.palaces:
            errors.extend(_scene_text_errors(head, f"palace:{pl.palace}", _scene_mixin_fields(pl)))
    if file.unfavorable is not None:
        errors.extend(_void_wording_errors(head, "unfavorable", [("text", file.unfavorable.text)]))
    if file.groups is not None:
        errors.extend(_lint_void_groups(head, file.groups))
    if file.xun is not None:
        errors.extend(_lint_void_xun(head, file.xun, file.xun_pairs or []))
    elif file.xun_pairs:
        errors.append(f"{head}: xunPairs 는 xun 이 있을 때만 쓴다")
    return errors


#: 공망 사전의 근거 등급 — '게시물 주장'은 2026-12-31 공망 게시물 대조에서 추가.
_VOID_EVIDENCE: tuple[str, ...] = ("강의 주장", "비교 가설", "사례 검증", "게시물 주장")
#: 십성군 칸 조건 문법 — 발현 군 글자 수·공망 글자 역할·공망 글자 십성·강약 쪽·성별.
VOID_CONDITION_RE = re.compile(
    r"^(?:emerges:(?:many|few)|role:(?:용신|희신)|god:(?:비견|겁재|식신|상관|편재|정재|편관|정관|편인|정인)"
    r"|side:(?:weak|strong)|sex:(?:male|female))$"
)
#: 십성군 → 그 군이 누르는(극하는) 군 — 공망 발현 방향의 정답표.
_VOID_GROUP_CONTROLS: dict[str, str] = {
    "인성": "식상", "식상": "관성", "관성": "비겁", "비겁": "재성", "재성": "인성",
}
_VOID_GROUP_GODS: dict[str, tuple[str, str]] = {
    "비겁": ("비견", "겁재"), "식상": ("식신", "상관"), "재성": ("편재", "정재"),
    "관성": ("편관", "정관"), "인성": ("편인", "정인"),
}
#: 공망 서술에 쓰지 않는 낱말 — 결과 확정·부재 선언·낙인(원문의 '단념·포기·어차피 얻을 수 없다'·
#: '찐따·바람둥이' 등을 그대로 옮기지 않는다).
_VOID_BANNED_WORDS: tuple[str, ...] = (
    "단념", "포기", "어차피", "얻을 수 없", "인연이 없", "절대", "찐따", "지랄", "바람둥이", "나르",
    "못생", "넙대대", "팜므파탈", "옴므파탈",
)


def _void_wording_errors(head: str, name: str, fields: list[tuple[str, str | None]]) -> list[str]:
    """공망 서술 공용 검사 — 장면 칸 검사(단정 어휘·진단명) + 공망 전용 금지 낱말."""
    errors = _scene_text_errors(head, name, fields)
    for field, text in fields:
        for bad in _VOID_BANNED_WORDS:
            if text and bad in text:
                errors.append(f"{head}: {name} {field} 에 쓰지 않는 낱말 '{bad}'")
    return errors


def _lint_void_groups(head: str, groups: list[VoidGroupItem]) -> list[str]:
    """groups — 다섯 군 정확 커버리지·발현 방향(극 관계)·조건 문법·문구 검사."""
    errors: list[str] = []
    if sorted(g.group for g in groups) != sorted(_VOID_GROUP_CONTROLS):
        errors.append(f"{head}: groups 는 십성군 다섯 칸이 한 번씩 있어야 한다")
    for g in groups:
        name = f"group:{g.group}"
        if _VOID_GROUP_CONTROLS.get(g.group) != g.emerges:
            errors.append(
                f"{head}: {name} emerges 는 그 군이 극하는 군이어야 한다 — "
                f"{_VOID_GROUP_CONTROLS.get(g.group)}"
            )
        if g.evidence_status not in (None, *_VOID_EVIDENCE):
            errors.append(f"{head}: {name} evidence_status 값 오류 '{g.evidence_status}'")
        errors.extend(_void_wording_errors(head, name, [
            ("favorable", g.favorable), ("caution", g.caution), ("release", g.release),
            *((f"conditions[{c.when}]", c.text) for c in g.conditions),
        ]))
        whens = [c.when for c in g.conditions]
        if len(set(whens)) != len(whens):
            errors.append(f"{head}: {name} conditions 에 같은 when 이 중복")
        for c in g.conditions:
            if not VOID_CONDITION_RE.match(c.when):
                errors.append(f"{head}: {name} when 문법 오류 — {c.when}")
            elif c.when.startswith("god:") and c.when[4:] not in _VOID_GROUP_GODS[g.group]:
                errors.append(f"{head}: {name} when 의 십성 '{c.when[4:]}' 은 이 군이 아니다")
    return errors


def _lint_void_xun(head: str, xun: list[VoidXunItem], pairs: list[VoidXunPair]) -> list[str]:
    """xun — 여섯 순 정확 커버리지·공망 글자 정합·skipFor 가 그 순의 일주인지·문구 검사."""
    stems, branches = "甲乙丙丁戊己庚辛壬癸", "子丑寅卯辰巳午未申酉戌亥"
    members: dict[str, set[str]] = {}
    voids: dict[str, str] = {}
    for i in range(60):
        head_branch = branches[(i // 10 * 10) % 12]
        key = f"甲{head_branch}旬"
        members.setdefault(key, set()).add(stems[i % 10] + branches[i % 12])
        start = (i // 10 * 10) % 12
        voids[key] = branches[(start + 10) % 12] + branches[(start + 11) % 12]
    errors: list[str] = []
    if sorted(x.xun for x in xun) != sorted(members):
        errors.append(f"{head}: xun 은 여섯 순이 한 번씩 있어야 한다")
    for x in xun:
        name = f"xun:{x.xun}"
        if voids.get(x.xun) != x.void:
            errors.append(f"{head}: {name} void 는 {voids.get(x.xun)} 이어야 한다")
        texts = [ln.text for ln in x.lines]
        if len(set(texts)) != len(texts):
            errors.append(f"{head}: {name} lines 에 같은 문장이 중복")
        errors.extend(_void_wording_errors(head, name, [("lines", t) for t in texts]))
        for ln in x.lines:
            for ganji in ln.skip_for:
                if ganji not in members.get(x.xun, set()):
                    errors.append(f"{head}: {name} skipFor 의 '{ganji}' 는 이 순의 일주가 아니다")
            if len(set(ln.skip_for)) != len(ln.skip_for):
                errors.append(f"{head}: {name} skipFor 중복 — {ln.text}")
            if len(ln.skip_for) > 5:
                errors.append(
                    f"{head}: {name} 줄 '{ln.text}' 은 열 일주 가운데 절반 넘게 빠진다 — "
                    "싣지 않는다"
                )
            if ln.skip_when_many and ln.only_when_many:
                errors.append(
                    f"{head}: {name} skipWhenMany 와 onlyWhenMany 를 한 줄에 같이 쓰지 않는다"
                )
    for p in pairs:
        if any(h not in members for h in p.pair) or p.pair[0] == p.pair[1]:
            errors.append(f"{head}: xunPairs 의 순 표기 오류 — {p.pair}")
        errors.extend(
            _void_wording_errors(head, f"xunPairs:{'·'.join(p.pair)}", [("text", p.text)])
        )
    return errors


#: 강약 등급 7단계 — strength_traits.json 의 bands 가 빠짐없이 한 번씩 덮어야 한다.
_STRENGTH_BANDS: tuple[str, ...] = (
    "태신약", "신약", "중화신약", "중화", "중화신강", "신강", "태신강",
)


#: contrast_scenes.json 반응 조건 문법 — 십성군 많음/표면에 없음, 개별 십성, 오행 많음/표면에 없음,
#: 일간 음양(polarity), 강약 쪽(side — 중화는 대상이 아니다).
#: 2026-12-01: 말맛 사전과 같은 문법(`scene_bank.WHEN_RE`)으로 넓혔다 — 일간·지지·일주·일지 십성·
#: 오행×십성군·신살·조합('+').


def _scene_when_errors(head: str, name: str, when: str, sinsal_names: set[str]) -> list[str]:
    """`when` 검사 — 공용 문법, `sinsal:` 이름이 신살 사전에 있는지, 일주가 60갑자에 있는지."""
    from .scene_bank import WHEN_RE  # 지역 import — 순환 의존 회피

    if not WHEN_RE.match(when):
        return [f"{head}: {name} when 문법 오류 — {when}"]
    errors: list[str] = []
    for atom in when.split("+"):
        kind, _, rest = atom.partition(":")
        if kind == "sinsal" and sinsal_names and rest.removesuffix(":many") not in sinsal_names:
            errors.append(f"{head}: {name} when 의 신살 '{rest}' 이 sinsal_text.json 에 없음")
        if kind == "ilju" and "甲乙丙丁戊己庚辛壬癸".index(rest[0]) % 2 != (
            "子丑寅卯辰巳午未申酉戌亥".index(rest[1]) % 2
        ):
            errors.append(f"{head}: {name} when 의 일주 '{rest}' 는 60갑자에 없음")
    return errors


def _sinsal_text_names(directory: Path) -> set[str]:
    """신살 문구 사전의 신살 이름 집합 — 파일이 없으면 빈 집합(교차 검사 생략)."""
    path = directory / "interpretations" / "sinsal_text.json"
    if not path.exists():
        return set()
    return {str(it["name"]) for it in json.loads(path.read_text(encoding="utf-8"))["items"]}


def _ilju_card_tease_errors(file: SceneBankFile, directory: Path) -> list[str]:
    """일주 사전의 카드 놀림 줄(dailyTeases)이 그 일주의 놀림 줄인지 — 파일이 없으면 생략.

    카드에 싣는 놀림은 새로 쓰지 않고 고른다(docs/17 §51): 일주 사전의 `tease` 이거나 말맛 사전의
    `ilju:<그 일주>` 한 조건짜리 daily 놀림 줄이어야 한다. 문장이 한쪽에서만 고쳐져 어긋나는
    일을 막는다.
    """
    path = directory / "interpretations" / "ilju.json"
    if not path.exists():
        return []
    own: dict[str, set[str]] = {}
    for it in file.items:
        if it.daily and it.kind == "tease" and it.when.startswith("ilju:"):
            own.setdefault(it.when.removeprefix("ilju:"), set()).add(it.text)
    errors: list[str] = []
    for item in json.loads(path.read_text(encoding="utf-8"))["items"]:
        ganji = str(item["ganji"])
        allowed = own.get(ganji, set()) | {str(item.get("tease") or "")}
        for line in item.get("dailyTeases") or []:
            if line not in allowed:
                errors.append(
                    f"interpretations/ilju.json: {ganji} dailyTeases 가 그 일주의 놀림 줄"
                    f"(tease·말맛 사전 ilju:{ganji})이 아님 — {line}"
                )
    return errors


def _lint_contrast_scenes(file: ContrastScenesFile, directory: Path | None = None) -> list[str]:
    """contrast_scenes.json — id 중복 금지, when 문법, 한 상황 안 when 중복 금지, 영역 태그,
    단정 어휘·진단명·낙인 어휘 금지."""
    from .scene_bank import TOPICS  # 지역 import

    head = "interpretations/contrast_scenes.json"
    errors: list[str] = []
    sinsal_names = _sinsal_text_names(directory) if directory is not None else set()
    ids = [it.id for it in file.items]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"{head}: id 중복 — {dup}")
    for it in file.items:
        whens = [r.when for r in it.reactions]
        if len(set(whens)) != len(whens):
            errors.append(f"{head}: {it.id} 에 같은 when 이 중복")
        for r in it.reactions:
            errors.extend(_scene_when_errors(head, it.id, r.when, sinsal_names))
        for t in it.topics:
            if t not in TOPICS:
                errors.append(f"{head}: {it.id} topics 에 없는 영역 '{t}'")
        fields: list[tuple[str, str | None]] = [
            ("situation", it.situation), *((f"reaction[{r.when}]", r.text) for r in it.reactions),
        ]
        errors.extend(_scene_text_errors(head, it.id, fields))
        for field, text in fields:
            for w in _LOVE_TYPE_BANNED:
                if text and w in text:
                    errors.append(f"{head}: {it.id} {field} 에 금지 어휘 '{w}'")
    return errors


#: 요약 칸 문구에 쓰지 않는 명리 용어 — 오늘의 운세 노출 문장 원칙(docs/17 §26: 십성군 이름도 금지).
#: 앞 10개가 십성 이름이다(커버리지 검사에 쓴다).
_FLOW_BRIEF_TERMS: tuple[str, ...] = (
    "비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인",
    "비겁", "식상", "재성", "관성", "인성", "용신", "희신", "기신", "구신", "한신",
    "천간", "지지", "십성", "일간", "세운", "월운", "대운",
)
#: 놀림(tease)이 건드리면 안 되는 닥치는 일 — 놀림은 성향만 대상으로 한다(docs/17 §39).
_FLOW_BRIEF_TEASE_BANNED: tuple[str, ...] = (
    "손실", "해고", "이별", "단절", "중단", "사고", "통증", "빚", "소송", "문책", "징계",
)
#: 무게가 큰 십성 — 놀림을 두지 않는다(응원만).
_FLOW_BRIEF_NO_TEASE: frozenset[str] = frozenset({"겁재", "편관", "정관"})
_FLOW_BRIEF_QUIP_MAX = 40


#: 말맛 사전의 오늘의 운세 줄 길이 상한(일주 표시용 줄과 같다).
_SCENE_BANK_DAILY_MAX = 80
#: 오늘의 운세가 대상별로 돌려 쓰려면 필요한 최소 줄 수 — 일간 10·지지 12 각각.
_SCENE_BANK_DAILY_MIN_PER_KEY = 2


#: 기준일의 대운·세운을 읽는 조건 머리 — `luck:`·`luckel:`·`luckrole:`·`luckclash`(2026-12-03 8차).
_NOW_LUCK_HEADS: frozenset[str] = frozenset(
    {"luck", "luckel", "luckrole", "luckclash", "lucktwin"}
)


def _is_now_luck_when(when: str) -> bool:
    """`when` 에 기준일의 운을 읽는 조건이 들었는가."""
    return any(atom.partition(":")[0] in _NOW_LUCK_HEADS for atom in when.split("+"))


#: 오늘의 운세(daily) 줄이 쓸 수 있는 조건 — 일주 하나로 정해지는 한 조건.
_SCENE_DAILY_WHEN_RE = re.compile(
    r"^(?:stem:[甲乙丙丁戊己庚辛壬癸]|(?:day)?branch:[子丑寅卯辰巳午未申酉戌亥]"
    r"|ilju:[甲乙丙丁戊己庚辛壬癸][子丑寅卯辰巳午未申酉戌亥])$"
)


def _ilju_of(glyph: str) -> list[str]:
    """그 천간(또는 지지)이 든 60갑자 일주 — 천간이면 여섯, 지지면 다섯."""
    if glyph in _STEMS_ORDER:
        parity = _STEMS_ORDER.index(glyph) % 2
        return [glyph + b for n, b in enumerate(_BRANCHES_ORDER) if n % 2 == parity]
    parity = _BRANCHES_ORDER.index(glyph) % 2
    return [s + glyph for n, s in enumerate(_STEMS_ORDER) if n % 2 == parity]


def _daily_skip_errors(head: str, name: str, it: SceneBankItem) -> list[str]:
    """`dailySkip` 검사 — 일간·일지 공통 daily 줄에만, 그 글자가 든 일주만, 중복 없이.

    전부 빼야 하는 줄은 제외 목록이 아니라 daily 표지를 떼는 것이 맞다(어느 카드에도 안 나가므로).
    """
    if not it.daily_skip:
        return []
    kind, _, glyph = it.when.partition(":")
    if not it.daily or kind not in ("stem", "branch", "daybranch") or "+" in it.when:
        return [f"{head}: {name} dailySkip 은 일간·일지 한 조건짜리 daily 줄에만 둔다"]
    errors: list[str] = []
    allowed = _ilju_of(glyph)
    for ilju in it.daily_skip:
        if ilju not in allowed:
            errors.append(f"{head}: {name} dailySkip 의 '{ilju}' 는 {glyph} 이 든 일주가 아님")
    if len(set(it.daily_skip)) != len(it.daily_skip):
        errors.append(f"{head}: {name} dailySkip 에 같은 일주가 중복")
    if set(allowed) <= set(it.daily_skip):
        errors.append(f"{head}: {name} dailySkip 이 그 글자의 일주 전부 — daily 를 뗀다")
    return errors


def _lint_scene_bank(file: SceneBankFile, directory: Path | None = None) -> list[str]:
    """scene_bank.json — when 문법·영역 태그·단정 어휘·진단명·낙인 어휘, 같은 줄 중복 금지,
    오늘의 운세 줄(daily)의 화면 문장 규칙, 일간 10·지지 12 의 오늘의 운세 줄 커버리지,
    `luck:` 조건 줄(기준일의 대운·세운)은 '지금·요즘'으로 때를 밝히고 daily 로 쓰지 않는다.
    `dailySkip`(이 일주 카드에서는 제외)은 글자·중복·전부 제외를 보고, 빼고 난 뒤에도 60일주
    카드마다 일간 줄·일지 줄이 최소 개수만큼 남는지 센다(2026-12-14). 일주 사전의 카드 놀림 줄
    (dailyTeases)이 그 일주의 놀림 줄에서 고른 것인지도 여기서 본다(2026-12-16, docs/17 §51)."""
    from .scene_bank import TOPICS  # 지역 import

    head = "interpretations/scene_bank.json"
    errors: list[str] = []
    sinsal_names = _sinsal_text_names(directory) if directory is not None else set()
    seen: set[tuple[str, str]] = set()
    daily_count: dict[str, int] = {}
    skipped: dict[tuple[str, str], int] = {}  # (일간·일지 키, 일주) → 그 카드에서 빠지는 줄 수
    for n, it in enumerate(file.items):
        name = f"[{n}] {it.when}"
        errors.extend(_scene_when_errors(head, name, it.when, sinsal_names))
        for t in it.topics:
            if t not in TOPICS:
                errors.append(f"{head}: {name} topics 에 없는 영역 '{t}'")
        if "intimacy" in it.topics and "love" not in it.topics:
            errors.append(f"{head}: {name} intimacy 줄은 love 영역과 함께 둔다")
        if "luck" in it.topics and "운" not in it.text[:16]:
            errors.append(f"{head}: {name} luck 줄은 '~의 운…'으로 시작해 조건을 밝힌다")
        now_luck = _is_now_luck_when(it.when)
        if now_luck and not any(w in it.text for w in ("지금", "요즘")):
            errors.append(f"{head}: {name} 지금 운 조건 줄은 '지금·요즘'으로 때를 밝힌다")
        if now_luck and it.daily:
            errors.append(f"{head}: {name} 지금 운 조건 줄은 오늘의 운세(daily)에 쓰지 않는다")
        if (it.when, it.text) in seen:
            errors.append(f"{head}: {name} 같은 줄이 중복")
        seen.add((it.when, it.text))
        fields: list[tuple[str, str | None]] = [(it.kind, it.text)]
        errors.extend(_scene_text_errors(head, name, fields))
        errors.extend(_stigma_errors(head, name, fields))
        errors.extend(_daily_skip_errors(head, name, it))
        if not it.daily:
            continue
        # 오늘의 운세는 일주 하나만 안다 — 일간·일지·일주 한 조건짜리 줄만 쓸 수 있다
        # (2026-12-03 검수 전에는 테스트만 첫 조건을 봤다). 일지는 `branch:`·`daybranch:` 둘 다
        # 일지 커버리지로 센다.
        if not _SCENE_DAILY_WHEN_RE.match(it.when):
            errors.append(f"{head}: {name} daily 줄은 일간·일지·일주 한 조건만 된다")
        key = it.when.replace("daybranch:", "branch:", 1)
        daily_count[key] = daily_count.get(key, 0) + 1
        for ilju in set(it.daily_skip):
            skipped[(key, ilju)] = skipped.get((key, ilju), 0) + 1
        if it.kind != "tease":
            errors.append(f"{head}: {name} daily 줄은 놀림(tease)만 된다")
        if len(it.text) > _SCENE_BANK_DAILY_MAX:
            errors.append(f"{head}: {name} daily 줄 {len(it.text)}자 > {_SCENE_BANK_DAILY_MAX}")
        if not it.text.endswith("사람."):
            errors.append(f"{head}: {name} daily 줄이 '~사람.' 꼴이 아님 — {it.text}")
        for term in _FLOW_BRIEF_TERMS:
            if term in it.text:
                errors.append(f"{head}: {name} daily 줄에 명리 용어 '{term}'")
        for bad in _FLOW_BRIEF_TEASE_BANNED:
            if bad in it.text:
                errors.append(f"{head}: {name} daily 줄이 닥치는 일 '{bad}' 을 놀림")
    keys = [f"stem:{c}" for c in "甲乙丙丁戊己庚辛壬癸"] + [
        f"branch:{c}" for c in "子丑寅卯辰巳午未申酉戌亥"
    ]
    for key in keys:
        if daily_count.get(key, 0) < _SCENE_BANK_DAILY_MIN_PER_KEY:
            errors.append(
                f"{head}: {key} 의 daily 줄 {daily_count.get(key, 0)}개 < "
                f"{_SCENE_BANK_DAILY_MIN_PER_KEY}"
            )
    # 제외 목록을 뺀 뒤에도 일주 카드마다 일간 줄·일지 줄이 최소 개수만큼 남아야 한다.
    for (key, ilju), count in sorted(skipped.items()):
        left = daily_count.get(key, 0) - count
        if left < _SCENE_BANK_DAILY_MIN_PER_KEY:
            errors.append(
                f"{head}: {ilju} 카드에 남는 {key} daily 줄 {left}개 < "
                f"{_SCENE_BANK_DAILY_MIN_PER_KEY}"
            )
    if directory is not None:
        errors.extend(_ilju_card_tease_errors(file, directory))
    return errors


def _lint_pair_bank(file: PairBankFile) -> list[str]:
    """pair_bank.json — when 문법, 두 글자 조건의 정렬 표기(같은 조합을 두 표기로 두지 않는다),
    같은 줄 중복 금지, 단정 어휘·진단명·낙인 어휘 금지."""
    from .pair_bank import PAIR_WHEN_RE, canonical_pair  # 지역 import — 순환 의존 회피

    head = "interpretations/pair_bank.json"
    orders = {
        "stems": "甲乙丙丁戊己庚辛壬癸", "elems": "木火土金水",
        "daypair": "子丑寅卯辰巳午未申酉戌亥",
    }
    errors: list[str] = []
    seen: set[tuple[str, str]] = set()
    for n, it in enumerate(file.items):
        name = f"[{n}] {it.when}"
        if not PAIR_WHEN_RE.match(it.when):
            errors.append(f"{head}: {name} when 문법 오류")
            continue
        kind, _, rest = it.when.partition(":")
        if kind in orders and canonical_pair(rest, orders[kind]) != rest:
            errors.append(f"{head}: {name} 두 글자는 정해진 순서로 적는다 — {rest}")
        if (it.when, it.text) in seen:
            errors.append(f"{head}: {name} 같은 줄이 중복")
        seen.add((it.when, it.text))
        fields: list[tuple[str, str | None]] = [(it.kind, it.text)]
        errors.extend(_scene_text_errors(head, name, fields))
        errors.extend(_stigma_errors(head, name, fields))
    return errors


def _lint_flow_brief(file: FlowBriefFile, directory: Path) -> list[str]:
    """flow_brief_text.json — 십성 10 커버리지, 축 구성이 문구 사전 `god_axes` 와 일치, 명리 용어·
    단정 어휘·진단명 금지, 한마디 길이 상한, `{when}` 외 자리표시자 금지, 놀림 제한."""
    head = "interpretations/flow_brief_text.json"
    errors: list[str] = []
    gods = set(_FLOW_BRIEF_TERMS[:10])
    if set(file.chips) != gods:
        errors.append(f"{head}: chips 십성 10 커버리지 불일치 — {sorted(set(file.chips) ^ gods)}")
    if set(file.quips) != gods:
        errors.append(f"{head}: quips 십성 10 커버리지 불일치 — {sorted(set(file.quips) ^ gods)}")
    templates = directory / "daily_fortune" / "daily_phrase_templates.json"
    if templates.exists():
        axes = json.loads(templates.read_text(encoding="utf-8"))["simple_layer"]["god_axes"]
        for god, cells in file.chips.items():
            if god in axes and list(cells) != list(axes[god]):
                errors.append(
                    f"{head}: chips {god} 축 {list(cells)} ≠ god_axes {list(axes[god])}"
                )
    texts: list[tuple[str, str, str]] = []  # (이름, 칸, 문장)
    for god, cells in file.chips.items():
        for axis, chip in cells.items():
            texts += [(f"{god}/{axis}", "good", chip.good), (f"{god}/{axis}", "watch", chip.watch)]
    for god, pool in file.quips.items():
        if god in _FLOW_BRIEF_NO_TEASE and pool.tease:
            errors.append(f"{head}: quips {god} 는 놀림을 두지 않는다(응원만)")
        for kind, lines in (("tease", pool.tease), ("cheer", pool.cheer)):
            for line in lines:
                texts.append((god, kind, line))
                if len(line) > _FLOW_BRIEF_QUIP_MAX:
                    errors.append(
                        f"{head}: quips {god} {kind} {len(line)}자 > {_FLOW_BRIEF_QUIP_MAX}"
                    )
                leftover = line.replace("{when}", "")
                if "{" in leftover or "}" in leftover:
                    errors.append(f"{head}: quips {god} {kind} 에 {{when}} 외 자리표시자")
                if kind == "tease":
                    for bad in _FLOW_BRIEF_TEASE_BANNED:
                        if bad in line:
                            errors.append(f"{head}: quips {god} tease 가 닥치는 일 '{bad}' 을 놀림")
    for name, field, text in texts:
        for term in _FLOW_BRIEF_TERMS:
            if term in text:
                errors.append(f"{head}: {name} {field} 에 명리 용어 '{term}'")
        errors.extend(_scene_text_errors(head, name, [(field, text)]))
    return errors


def _lint_strength_traits(file: StrengthTraitsFile) -> list[str]:
    """strength_traits.json — 세 쪽(weak·balanced·strong) 각 1건, 등급 7단계 정확 커버리지,
    장면 칸 단정 어휘·진단명 금지."""
    head = "interpretations/strength_traits.json"
    errors: list[str] = []
    if sorted(it.side for it in file.items) != ["balanced", "strong", "weak"]:
        errors.append(f"{head}: side 는 weak·balanced·strong 각 1건이어야 한다")
    bands = [b for it in file.items for b in it.bands]
    if sorted(bands) != sorted(_STRENGTH_BANDS):
        errors.append(f"{head}: bands 가 강약 등급 7단계를 한 번씩 덮지 않음 — {bands}")
    for it in file.items:
        errors.extend(_scene_text_errors(
            head, it.side,
            [*_scene_mixin_fields(it), ("contrast", it.contrast), ("facade", it.facade)],
        ))
    errors.extend(_scene_text_errors(head, "file", [("yinYangLean", file.yin_yang_lean)]))
    if file.polarity is not None:
        if sorted(p.polarity for p in file.polarity) != ["양", "음"]:
            errors.append(f"{head}: polarity 는 양·음 각 1건이어야 한다")
        for pol in file.polarity:
            errors.extend(
                _scene_text_errors(head, f"polarity:{pol.polarity}", _scene_mixin_fields(pol))
            )
    return errors


#: 장면 층 새 사전에 공통으로 쓰지 않는 낙인·성별 어휘(2026-11-30) — 성별 구분 없이 쓴다.
_SCENE_STIGMA_WORDS: tuple[str, ...] = (
    *_LOVE_TYPE_BANNED, "남자", "여자", "남성", "여성", "남편", "아내", "시집", "장가",
)
_ELEMENT_ORDER: tuple[str, ...] = ("木", "火", "土", "金", "水")
#: 오행 × 십성군 mode 칸에 쓰지 않는 낱말(2026-12-24) — "金 재성이니 금융업"처럼 오행으로 직업·
#: 업종·자산 종류를 정하는 문장을 막는다. mode 는 '어떤 방식으로'만 말한다.
_ELEMENT_MODE_FIXED_WORDS: tuple[str, ...] = (
    "업종", "직종", "직업", "천직", "적성", "종사", "금융", "부동산", "주식", "코인", "무역",
)


#: '아내'는 "찾아내다"·"깎아내리다"처럼 다른 낱말 속에 흔히 들어 있어, 낱말 첫머리일 때만 잡는다.
_SCENE_STIGMA_WORD_START: frozenset[str] = frozenset({"아내"})


def _stigma_errors(head: str, name: str, fields: list[tuple[str, str | None]]) -> list[str]:
    """낙인·성별 어휘 검사 — fields=(칸 이름, 문장) 목록."""
    errors: list[str] = []
    for field, text in fields:
        if not text:
            continue
        for w in _SCENE_STIGMA_WORDS:
            hit = (
                re.search(rf"(?<![가-힣]){w}", text) is not None
                if w in _SCENE_STIGMA_WORD_START else w in text
            )
            if hit:
                errors.append(f"{head}: {name} {field} 에 금지 어휘 '{w}'")
    return errors


def _lint_element_traits(file: ElementTraitsFile) -> list[str]:
    """element_traits.json — 오행 5종 각 1건, 많음/없음 장면 중복 금지, 단정·진단명·낙인 어휘
    금지."""
    head = "interpretations/element_traits.json"
    errors: list[str] = []
    if sorted(it.element for it in file.items) != sorted(_ELEMENT_ORDER):
        errors.append(f"{head}: 오행 5종(木·火·土·金·水) 각 1건이어야 한다")
    errors.extend(_scene_text_errors(head, "file", [("principle", file.principle)]))
    for it in file.items:
        fields: list[tuple[str, str | None]] = [
            *(("scenesExcess", s) for s in it.scenes_excess), ("adviceExcess", it.advice_excess),
            ("howToTreatExcess", it.how_to_treat_excess), ("teaseExcess", it.tease_excess),
            *(("scenesAbsent", s) for s in it.scenes_absent), ("adviceAbsent", it.advice_absent),
            ("howToTreatAbsent", it.how_to_treat_absent), ("teaseAbsent", it.tease_absent),
        ]
        errors.extend(_scene_text_errors(head, it.element, fields))
        errors.extend(_stigma_errors(head, it.element, fields))
        every = [*it.scenes_excess, *it.scenes_absent]
        if len(set(every)) != len(every):
            errors.append(f"{head}: {it.element} 장면 문장이 중복")
    return errors


def _lint_element_ten_god_style(file: ElementTenGodStyleFile) -> list[str]:
    """element_ten_god_style.json — (오행, 십성군) 25칸을 빠짐없이 한 번씩, 금지 어휘 검사."""
    head = "interpretations/element_ten_god_style.json"
    errors: list[str] = []
    keys = [(it.element, it.group) for it in file.items]
    expected = {(e, g) for e in _ELEMENT_ORDER for g in _DOHWA_GROUP_TEN_GODS}
    if set(keys) != expected or len(keys) != len(set(keys)):
        errors.append(f"{head}: (오행, 십성군) 25칸을 한 번씩 덮어야 한다")
    if set(file.mode_labels) != set(_DOHWA_GROUP_TEN_GODS):
        errors.append(f"{head}: modeLabels 가 십성군 5종을 한 번씩 덮어야 한다")
    for it in file.items:
        fields: list[tuple[str, str | None]] = [("text", it.text), ("mode", it.mode)]
        errors.extend(_scene_text_errors(head, f"{it.element}·{it.group}", fields))
        errors.extend(_stigma_errors(head, f"{it.element}·{it.group}", fields))
        # mode 는 '어떤 방식으로'만 말한다 — 오행으로 직업·업종·자산 종류를 정하지 않는다.
        for bad in _ELEMENT_MODE_FIXED_WORDS:
            if bad in it.mode:
                errors.append(
                    f"{head}: {it.element}·{it.group} mode 에 직업·자산 확정 낱말 '{bad}'"
                )
    return errors


#: 오행 생(生)·극(克) 쌍 — 앞 오행이 뒤 오행을 낳는다/누른다(상생 순 木火土金水 기준 +1/+2칸).
_ELEMENT_GENERATE_PAIRS: frozenset[tuple[str, str]] = frozenset(
    (_ELEMENT_ORDER[i], _ELEMENT_ORDER[(i + 1) % 5]) for i in range(5)
)
_ELEMENT_CONTROL_PAIRS: frozenset[tuple[str, str]] = frozenset(
    (_ELEMENT_ORDER[i], _ELEMENT_ORDER[(i + 2) % 5]) for i in range(5)
)
#: 십성군 순서(상생 순) — 이웃한 군은 서로 낳고, 한 칸 건넌 군은 서로 누른다.
_GROUP_CYCLE: tuple[str, ...] = ("비겁", "식상", "재성", "관성", "인성")


def _lint_element_pair_flow(file: ElementPairFlowFile) -> list[str]:
    """element_pair_flow.json — 生 5쌍·克 5쌍을 한 번씩, kind 와 방향 일치, over 는 克 쌍만,
    단정·진단명 어휘 금지."""
    head = "interpretations/element_pair_flow.json"
    errors: list[str] = []
    keys = [(it.from_element, it.to_element) for it in file.items]
    if set(keys) != _ELEMENT_GENERATE_PAIRS | _ELEMENT_CONTROL_PAIRS or len(keys) != len(set(keys)):
        errors.append(f"{head}: 生 5쌍·克 5쌍을 한 번씩 덮어야 한다")
    for it in file.items:
        name = f"{it.from_element}→{it.to_element}"
        pair = (it.from_element, it.to_element)
        expected = (
            "generate" if pair in _ELEMENT_GENERATE_PAIRS
            else "control" if pair in _ELEMENT_CONTROL_PAIRS else None
        )
        if expected is not None and it.kind != expected:
            errors.append(f"{head}: {name} kind 는 {expected} 여야 한다")
        if (it.over is not None) != (it.kind == "control"):
            errors.append(f"{head}: {name} over 는 克(control) 쌍에만 적는다")
        errors.extend(_scene_text_errors(
            head, name, [("verb", it.verb), ("text", it.text), ("over", it.over)],
        ))
    return errors


def _lint_relation_ten_god_pairs(file: RelationTenGodPairsFile) -> list[str]:
    """relation_ten_god_pairs.json — 순서 없는 십성군 쌍 15종을 한 번씩, kind 와 두 군의 거리
    일치, 단정·낙인·성별 어휘 금지(육친은 명식 머리의 육친 줄이 맡는다)."""
    head = "interpretations/relation_ten_god_pairs.json"
    errors: list[str] = []
    keys = [frozenset(it.groups) for it in file.items]
    expected = {
        frozenset((a, b)) for i, a in enumerate(_GROUP_CYCLE) for b in _GROUP_CYCLE[i:]
    }
    if set(keys) != expected or len(keys) != len(set(keys)):
        errors.append(f"{head}: 십성군 쌍 15종을 한 번씩 덮어야 한다")
    for it in file.items:
        a, b = it.groups
        name = f"{a}–{b}"
        gap = (_GROUP_CYCLE.index(b) - _GROUP_CYCLE.index(a)) % 5
        want = "same" if gap == 0 else "generate" if gap in (1, 4) else "control"
        if it.kind != want:
            errors.append(f"{head}: {name} kind 는 {want} 여야 한다")
        fields: list[tuple[str, str | None]] = [("text", it.text)]
        errors.extend(_scene_text_errors(head, name, fields))
        errors.extend(_stigma_errors(head, name, fields))
    return errors


#: 십성 자리 사전이 덮어야 하는 8칸(2026-12-25) — (자리, 십성 묶음). 글에 적힌 십성만 쓴다:
#: 정관 줄을 편관에, 상관 줄을 식신에, 겁재 줄을 비견에, 정인 줄을 편인에 넓히지 않는다.
_TEN_GOD_POSITION_CELLS: frozenset[tuple[str, frozenset[str]]] = frozenset({
    ("stem", frozenset({"정관"})), ("stem", frozenset({"상관"})), ("stem", frozenset({"겁재"})),
    ("stem", frozenset({"정재", "편재"})),
    ("branch", frozenset({"정재", "편재"})), ("branch", frozenset({"정인"})),
    ("branch", frozenset({"상관"})), ("branch", frozenset({"정관", "편관"})),
})
#: 십성 자리 문구에 쓰지 않는 낱말 — 원문의 '좋은/안 좋은' 표지와 결과 확정 낱말. 길흉은 용신·기신
#: 역할이 정하고(판정 우선순위), 절반 가까운 명식이 해당하는 조건이라 결과로 적지 않는다.
_TEN_GOD_POSITION_BANNED: tuple[str, ...] = (
    "좋다", "좋은", "나쁘", "안 좋", "팔자", "길하", "흉하",
)


def _lint_ten_god_position_text(file: TenGodPositionTextFile) -> list[str]:
    """ten_god_position_text.json — 8칸을 한 번씩, 십성과 십성군 일치, 길흉 표지·단정 어휘 금지,
    가능성형 어미."""
    head = "interpretations/ten_god_position_text.json"
    errors: list[str] = []
    keys = [(it.position, frozenset(it.ten_gods)) for it in file.items]
    if set(keys) != _TEN_GOD_POSITION_CELLS or len(keys) != len(set(keys)):
        errors.append(f"{head}: (자리, 십성) 8칸을 한 번씩 덮어야 한다")
    for it in file.items:
        name = f"{it.position}·{'·'.join(it.ten_gods)}"
        if not set(it.ten_gods) <= _DOHWA_GROUP_TEN_GODS[it.group]:
            errors.append(f"{head}: {name} 의 십성이 group '{it.group}' 에 속하지 않는다")
        fields: list[tuple[str, str | None]] = [("label", it.label), ("text", it.text)]
        errors.extend(_scene_text_errors(head, name, fields))
        for bad in _TEN_GOD_POSITION_BANNED:
            if bad in it.text or bad in it.label:
                errors.append(f"{head}: {name} 에 길흉·결과 확정 낱말 '{bad}'")
        if not it.text.rstrip().endswith(("쉽다.", "수 있다.", "편이다.", "필요가 있다.")):
            errors.append(f"{head}: {name} text 는 가능성형 어미로 맺는다")
    return errors


#: 글자 물상 문구에 쓰지 않는 낱말 — 길흉 표지와 결과 확정 낱말(그림 뜻만 싣는다).
_STEM_PAIR_BANNED: tuple[str, ...] = (
    "좋다", "좋은", "나쁘", "안 좋", "팔자", "길하", "흉하", "길격", "흉격", "반드시", "틀림없",
    "성공", "실패", "망한", "망하",
)
_STEM_PAIR_STEMS: tuple[str, ...] = ("甲", "乙", "丙", "丁", "戊", "己", "庚", "辛", "壬", "癸")
_STEM_PAIR_STATUSES: frozenset[str] = frozenset(
    {"new", "strengthened", "weakened", "resolved", "unchanged"}
)


def _lint_stem_pair_image(file: StemPairImageFile, pattern_ids: set[str]) -> list[str]:
    """stem_pair_image.json — (일간, 상대 글자) 100칸을 한 번씩, 그림 뜻은 '모습이다.'로 맺고 길흉·
    결과 확정 낱말 금지, coveredBy 는 구조 패턴 사전의 id, 같은 이름은 두 글자가 맞바뀐 칸에만,
    자리표·운 상태 어휘 완비."""
    head = "interpretations/stem_pair_image.json"
    errors: list[str] = []
    keys = [(it.day_stem, it.other) for it in file.items]
    want = {(a, b) for a in _STEM_PAIR_STEMS for b in _STEM_PAIR_STEMS}
    if set(keys) != want or len(keys) != len(set(keys)):
        errors.append(f"{head}: (일간, 상대 글자) 100칸을 한 번씩 덮어야 한다")
    by_name: dict[str, list[tuple[str, str]]] = {}
    for it in file.items:
        name = f"{it.day_stem}×{it.other} {it.name}"
        by_name.setdefault(it.name, []).append((it.day_stem, it.other))
        fields: list[tuple[str, str | None]] = [("text", it.text), ("note", it.note)]
        errors.extend(_scene_text_errors(head, name, fields))
        for bad in _STEM_PAIR_BANNED:
            if bad in it.text or bad in (it.note or ""):
                errors.append(f"{head}: {name} 에 길흉·결과 확정 낱말 '{bad}'")
        if not it.text.rstrip().endswith("모습이다."):
            errors.append(f"{head}: {name} text 는 '모습이다.'로 맺는다")
        if it.covered_by is not None and it.covered_by not in pattern_ids:
            errors.append(f"{head}: {name} coveredBy '{it.covered_by}' 가 구조 패턴 사전에 없다")
    for nm, cells in by_name.items():
        if len(cells) > 2 or (len(cells) == 2 and cells[0] != (cells[1][1], cells[1][0])):
            errors.append(f"{head}: 이름 '{nm}' 이 서로 맞바뀐 두 칸이 아닌 여러 칸에 쓰였다")
    for field, text in (
        ("header", file.header), ("rule", file.rule), ("askedFrame", file.asked_frame),
        ("hourUnknown", file.hour_unknown), ("noneLine", file.none_line),
        ("termMeaning", file.term_meaning), ("coveredLine", file.covered_line),
        ("luckHeader", file.luck_header), ("luckRule", file.luck_rule),
        ("luckLegend", file.luck_legend),
    ):
        errors.extend(_scene_text_errors(head, field, [(field, text)]))
    for field, text, slots in (
        ("termMeaning", file.term_meaning, ("{name}", "{hanja}", "{dayStem}", "{other}", "{text}")),
        ("coveredLine", file.covered_line, ("{name}", "{hanja}", "{pattern}")),
        ("luckLegend", file.luck_legend, ("{name}", "{hanja}", "{dayStem}", "{other}", "{text}")),
    ):
        for slot in slots:
            if slot not in text:
                errors.append(f"{head}: {field} 에 자리표 {slot} 가 있어야 한다")
    if "성립하지 않는다" not in file.term_meaning:
        errors.append(f"{head}: termMeaning 은 이 명식에 '성립하지 않는다'는 표지를 가져야 한다")
    if set(file.luck_status) != _STEM_PAIR_STATUSES:
        errors.append(f"{head}: luckStatus 는 new·strengthened·weakened·resolved·unchanged 5칸")
    if set(file.tier_label) != {"exposed", "hidden"} or not all(
        v.strip() for v in file.tier_label.values()
    ):
        errors.append(f"{head}: tierLabel 은 exposed·hidden 2칸(빈 문구 금지)")
    elif file.tier_label["exposed"] == file.tier_label["hidden"]:
        errors.append(f"{head}: tierLabel 의 두 표기가 같으면 드러남·숨음을 가를 수 없다")
    for field, text in (("luckHeader", file.luck_header), ("luckRule", file.luck_rule)):
        if "지지의 본기" in text:
            errors.append(
                f"{head}: {field} 는 운 지지의 본기를 칸의 근거로 적지 않는다(운은 천간만)"
            )
    return errors


#: 암장 십성 문구에 쓰지 않는 낱말 — 길흉 표지와 사람에게 붙이는 낙인 이름. '숨겨진 애인'·'비밀
#: 연애'는 데굴님 결정(2026-12-29)으로 직접 쓴다 — 막지 않는다.
_AMJANG_BANNED: tuple[str, ...] = (
    "좋다", "좋은", "나쁘", "안 좋", "팔자", "길하", "흉하", "바람둥이", "불륜",
)
#: 배우자 줄의 성별 → 십성군(남 재성·여 관성) — 엔진의 배우자성 정의와 같다.
_AMJANG_PARTNER_GROUP: dict[str, str] = {"male": "재성", "female": "관성"}
_AMJANG_ENDINGS: tuple[str, ...] = ("쉽다.", "수 있다.", "편이다.", "필요가 있다.")


def _lint_amjang_ten_god_text(file: AmjangTenGodTextFile) -> list[str]:
    """amjang_ten_god_text.json — 십성 10칸을 한 번씩, 십성과 십성군 일치, 배우자 줄은 남 재성·
    여 관성 한 줄씩·주의형 어미, 길흉 표지·단정 어휘 금지, 가능성형 어미."""
    head = "interpretations/amjang_ten_god_text.json"
    errors: list[str] = []
    gods = [it.ten_god for it in file.items]
    all_gods = set().union(*_DOHWA_GROUP_TEN_GODS.values())
    if set(gods) != all_gods or len(gods) != len(set(gods)):
        errors.append(f"{head}: 십성 10칸을 한 번씩 덮어야 한다")
    for it in file.items:
        if it.ten_god not in _DOHWA_GROUP_TEN_GODS[it.group]:
            errors.append(f"{head}: {it.ten_god} 이 group '{it.group}' 에 속하지 않는다")
        errors.extend(_scene_text_errors(head, it.ten_god, [("text", it.text)]))
        for bad in _AMJANG_BANNED:
            if bad in it.text:
                errors.append(f"{head}: {it.ten_god} 에 길흉·낙인 낱말 '{bad}'")
        if not it.text.rstrip().endswith(_AMJANG_ENDINGS):
            errors.append(f"{head}: {it.ten_god} text 는 가능성형 어미로 맺는다")
    pairs = sorted((pl.sex, pl.group) for pl in file.partner_lines)
    if pairs != sorted(_AMJANG_PARTNER_GROUP.items()):
        errors.append(f"{head}: partnerLines 는 male·재성, female·관성 한 줄씩이어야 한다")
    for pl in file.partner_lines:
        name = f"partnerLines·{pl.sex}"
        errors.extend(_scene_text_errors(head, name, [("text", pl.text)]))
        for bad in _AMJANG_BANNED:
            if bad in pl.text:
                errors.append(f"{head}: {name} 에 길흉·낙인 낱말 '{bad}'")
        if not pl.text.rstrip().endswith("주의할 필요가 있다."):
            errors.append(f"{head}: {name} 는 주의형('주의할 필요가 있다.')으로 맺는다")
    for field, text in (("header", file.header), ("rule", file.rule),
                        ("askedFrame", file.asked_frame), ("hourUnknown", file.hour_unknown),
                        ("termMeaning", file.term_meaning)):
        errors.extend(_scene_text_errors(head, field, [(field, text)]))
    for slot in ("{name}", "{hanja}", "{group}", "{texts}"):
        if slot not in file.term_meaning:
            errors.append(f"{head}: termMeaning 에 자리표 {slot} 가 있어야 한다")
    if "성립하지 않는다" not in file.term_meaning:
        errors.append(f"{head}: termMeaning 은 이 명식에 '성립하지 않는다'는 표지를 가져야 한다")
    return errors


#: 결혼 결정 안정 창 문구에 쓰지 않는 낱말 — 결과 확정·금지·공포 어휘. 사용 규칙 칸(rule)은 이
#: 낱말들을 '쓰지 말 것'으로 인용하므로 검사에서 뺀다.
_MARRIAGE_DECISION_BANNED: tuple[str, ...] = (
    "깨진다", "깨집니다", "오래 못 간", "하지 마라", "하지 마세요", "절대", "이혼하게", "파탄",
    "팔자",
)
#: 문구가 가져야 하는 자리표(id → 자리표 목록).
_MARRIAGE_DECISION_SLOTS: dict[str, tuple[str, ...]] = {
    "header": ("{day}", "{clash}"), "struck": ("{luck_el}", "{day_el}"),
    "grade_overlap": ("{years}",), "grade_sewoon": ("{years}",),
    "grade_daewoon": ("{span}", "{clear}"), "grade_none": ("{next}",),
    "cand_overlap": ("{years}",), "reason": ("{years}",),
    "pair_one": ("{years}",), "pair_both": ("{years}",),
}


def _lint_marriage_decision_text(file: MarriageDecisionTextFile) -> list[str]:
    """marriage_decision_text.json — id 21종을 한 번씩, 자리표 보유, 결과 확정·금지 어휘 금지
    (사용 규칙 칸 제외), 단정 어휘 금지."""
    head = "interpretations/marriage_decision_text.json"
    errors: list[str] = []
    ids = [it.id for it in file.items]
    if sorted(ids) != sorted(MARRIAGE_DECISION_TEXT_IDS):
        errors.append(f"{head}: id 는 {len(MARRIAGE_DECISION_TEXT_IDS)}종을 한 번씩 덮어야 한다")
    for it in file.items:
        for slot in _MARRIAGE_DECISION_SLOTS.get(it.id, ()):
            if slot not in it.text:
                errors.append(f"{head}: {it.id} 에 자리표 {slot} 가 있어야 한다")
        errors.extend(_scene_text_errors(head, it.id, [("text", it.text)]))
        if it.id in ("rule", "pair_rule"):
            continue
        for bad in _MARRIAGE_DECISION_BANNED:
            if bad in it.text:
                errors.append(f"{head}: {it.id} 에 결과 확정·금지 낱말 '{bad}'")
    return errors


#: 제방 글자 → 둑 구실 등급(2026-12-25 데굴님 제공 정리) — 戊·戌 은 둑, 未 는 약한 흙둑, 辰·丑 은
#: 물을 품어 둑이 되기 어렵다. 己 는 정리에 없어 등급을 두지 않는다. 천간은 戊 하나, 나머지는 지지.
_WATER_DIKE_GRADES: dict[str, tuple[str, str]] = {
    "戊": ("stem", "strong"), "戌": ("branch", "strong"), "未": ("branch", "partial"),
    "辰": ("branch", "none"), "丑": ("branch", "none"),
}


def _lint_water_dike_text(file: WaterDikeTextFile) -> list[str]:
    """water_dike_text.json — 흙 글자 5종을 한 번씩, 글자별 자리·등급 고정, header 자리표,
    단정 어휘 금지."""
    head = "interpretations/water_dike_text.json"
    errors: list[str] = []
    glyphs = [it.glyph for it in file.items]
    if set(glyphs) != set(_WATER_DIKE_GRADES) or len(glyphs) != len(set(glyphs)):
        errors.append(f"{head}: 흙 글자 5종(戊·戌·未·辰·丑)을 한 번씩 덮어야 한다")
    if "{water}" not in file.header:
        errors.append(f"{head}: header 에 자리표 {{water}} 가 있어야 한다")
    for it in file.items:
        want = _WATER_DIKE_GRADES.get(it.glyph)
        if want is not None and (it.position, it.grade) != want:
            errors.append(f"{head}: {it.glyph} 의 자리·등급은 {want[0]}·{want[1]} 이어야 한다")
        errors.extend(_scene_text_errors(
            head, it.glyph, [("label", it.label), ("text", it.text), ("pairVerb", it.pair_verb)],
        ))
    return errors


#: 실행 흐름 문구에 쓰지 않는 낱말(2026-12-26) — 사람을 통째로 규정하는 판정 낱말과 길흉 표지.
#: '게으른 것이 아니라'처럼 뒤집어 받는 자리는 원문 그대로라 '게으른 사주'·'게으른 사람' 꼴만
#: 막는다.
_EXECUTION_FLOW_BANNED: tuple[str, ...] = (
    "게으른 사주", "게으른 사람", "게으른 성격", "나태", "팔자", "길하", "흉하", "한심",
)
_EXECUTION_FLOW_ENDINGS: tuple[str, ...] = (
    "쉽다.", "수 있다.", "필요가 있다.", "맞다.", "일이다.", "반이다.",
)


def _lint_execution_flow_text(file: ExecutionFlowTextFile) -> list[str]:
    """execution_flow_text.json — 두 칸을 한 번씩, 편인 칸만 역할별 문장, 판정 낱말·단정 어휘 금지,
    가능성형 어미."""
    head = "interpretations/execution_flow_text.json"
    errors: list[str] = []
    keys = [it.key for it in file.items]
    if sorted(keys) != ["food_binds_helper", "owl_power"]:
        errors.append(f"{head}: owl_power·food_binds_helper 두 칸을 한 번씩 덮어야 한다")
    texts: list[tuple[str, str, str | None]] = [
        ("none", "none", file.none), ("luck", "burden", file.luck.burden),
        ("luck", "alone", file.luck.alone), ("luck", "overlap", file.luck.overlap),
        ("luck", "months", file.luck.months),
    ]
    for it in file.items:
        role_lines = (it.useful, it.burden)
        if it.key == "owl_power" and not all(role_lines):
            errors.append(f"{head}: owl_power 는 useful·burden 문장이 모두 있어야 한다")
        if it.key == "food_binds_helper" and any(role_lines):
            errors.append(
                f"{head}: food_binds_helper 는 용·희신 천간을 묶을 때만 서므로 역할별 문장을 "
                "두지 않는다"
            )
        texts += [
            (it.key, "label", it.label), (it.key, "text", it.text), (it.key, "useful", it.useful),
            (it.key, "burden", it.burden), (it.key, "action", it.action),
        ]
        for field, sentence in (
            ("text", it.text), ("useful", it.useful), ("burden", it.burden), ("action", it.action),
        ):
            if sentence and not sentence.rstrip().endswith(_EXECUTION_FLOW_ENDINGS):
                errors.append(f"{head}: {it.key} {field} 는 가능성형·권유형 어미로 맺는다")
    for name, field, sentence in texts:
        errors.extend(_scene_text_errors(head, name, [(field, sentence)]))
        for bad in _EXECUTION_FLOW_BANNED:
            if sentence and bad in sentence:
                errors.append(f"{head}: {name} {field} 에 판정·길흉 낱말 '{bad}'")
    for field, sentence in (
        ("burden", file.luck.burden), ("alone", file.luck.alone), ("overlap", file.luck.overlap),
    ):
        if not sentence.rstrip().endswith("수 있다."):
            errors.append(f"{head}: luck {field} 은 가능성형 어미로 맺는다")
    if "타고난" in file.luck.overlap:
        errors.append(
            f"{head}: luck overlap 은 원국 칸이 선 명식의 문장이다 — '타고난 성향보다' 꼴로 "
            "원국 구조를 부정하지 않는다"
        )
    return errors


#: 구간·글자 층 문장에 쓰지 않는 낱말 — 관계 단절·적성 단정·길흉 판정.
_STEM_PHASE_BANNED: tuple[str, ...] = (
    "이혼", "헤어지", "이별", "맞지 않는 사주", "못 쓰는 사주", "끝났", "팔자", "길하", "흉하",
    "공돌이",
)
_STEM_PHASE_ENDINGS: tuple[str, ...] = (
    "수 있다.", "쉽다.", "맞다.", "본다.", "답한다.", "관점이 있다.", "덜 뚜렷하다.",
)


def _lint_stem_phase_text(file: StemPhaseTextFile) -> list[str]:
    """stem_phase_text.json — 단정 어휘·관계 단절·적성 단정 낱말 금지, 가능성형·관점형 어미,
    글자 층 문장은 '관점' 어투, 없음 줄은 부적합 판정이 아님을 밝힌다."""
    head = "interpretations/stem_phase_text.json"
    errors: list[str] = []
    ph, gl = file.phase, file.glyph
    sentences: list[tuple[str, str, str]] = [
        ("phase", "set", ph.set), ("phase", "element", ph.element), ("phase", "stay", ph.stay),
        ("phase", "hard", ph.hard), ("glyph", "both", gl.both), ("glyph", "one", gl.one),
        ("glyph", "none", gl.none), ("glyph", "none_hour_unknown", gl.none_hour_unknown),
        ("glyph", "action", gl.action), ("glyph", "turn", gl.turn),
        ("glyph", "turn_now", gl.turn_now), ("glyph", "turn_luck_only", gl.turn_luck_only),
    ]
    for name, field, sentence in sentences:
        errors.extend(_scene_text_errors(head, name, [(field, sentence)]))
        for bad in _STEM_PHASE_BANNED:
            if bad in sentence:
                errors.append(f"{head}: {name} {field} 에 쓰지 않는 낱말 '{bad}'")
        if not sentence.rstrip().endswith(_STEM_PHASE_ENDINGS):
            errors.append(f"{head}: {name} {field} 는 가능성형·관점형 어미로 맺는다")
    for field, sentence in (("both", gl.both), ("one", gl.one)):
        if "관점이 있다" not in sentence:
            errors.append(f"{head}: glyph {field} 는 '~로 보는 관점이 있다' 어투로 쓴다")
    for field, sentence in (("none", gl.none), ("none_hour_unknown", gl.none_hour_unknown)):
        if "판정이 아니다" not in sentence:
            errors.append(f"{head}: glyph {field} 은 부적합 판정이 아님을 밝혀야 한다")
    for field, rule in (("phase", ph.rule), ("glyph", gl.rule)):
        if not rule.startswith("(사용 규칙:"):
            errors.append(f"{head}: {field} rule 은 '(사용 규칙:'으로 시작한다")
    return errors


#: 운 천간 역할 문장에 쓰지 않는 낱말 — 화면에 그대로 나가는 문장이라 오행 이름·근거 구절을 막는다
#: (십성·운 이름은 `_FLOW_BRIEF_TERMS` 가 막는다).
_LUCK_STEM_ROLE_BANNED: tuple[str, ...] = (
    "木", "火", "土", "金", "水", "오행", "음양", "양간", "음간", "글자라", "기운이라",
)


#: 첫 문장 길이 상한 — 오늘의 운세 요약 칸에는 첫 문장만 실린다(요약 칸 분량 상한, docs/17 §40).
_LUCK_STEM_ROLE_HEAD_MAX = 30


def _lint_luck_stem_role(file: LuckStemRoleFile) -> list[str]:
    """luck_stem_role.json — 일간 10 × 운 천간 10 을 한 번씩, tenGod 가 계산값과 일치, 문장과 첫
    문장 중복 금지(같은 글자의 정·편 두 칸이 같은 문장으로 나가는 것을 막는다 — 패널은 첫 문장만
    싣는다), 해요체 두 문장·첫 문장 30자 이내, 명리 용어·오행 이름·근거 구절·단정 어휘 금지."""
    head = "interpretations/luck_stem_role.json"
    errors: list[str] = []
    keys = [(it.day, it.stem) for it in file.items]
    expected = {(d.value, t.value) for d in Stem for t in Stem}
    if set(keys) != expected or len(keys) != len(set(keys)):
        errors.append(f"{head}: 일간 10 × 운 천간 10 을 한 번씩 덮어야 한다")
    seen: dict[str, str] = {}
    for it in file.items:
        name = f"{it.day}←{it.stem}"
        day, stem = Stem(it.day), Stem(it.stem)
        want = "비견" if day == stem else ten_god(day, stem).value
        if it.ten_god != want:
            errors.append(f"{head}: {name} tenGod 는 {want} 여야 한다(적힌 값 {it.ten_god})")
        # 오늘의 운세 패널은 첫 문장만 싣는다 — 첫 문장끼리도 겹치면 안 되고 두 문장이어야 한다.
        sentences = [x for x in re.split(r"(?<=[.!?])\s+", it.text.strip()) if x]
        if len(sentences) != 2 or not all(x.endswith("요.") for x in sentences):
            errors.append(f"{head}: {name} 문장은 해요체 두 문장이어야 한다")
        if len(sentences[0]) > _LUCK_STEM_ROLE_HEAD_MAX:
            errors.append(
                f"{head}: {name} 첫 문장 {len(sentences[0])}자 > {_LUCK_STEM_ROLE_HEAD_MAX}"
            )
        for key in (it.text, sentences[0]):
            if key in seen:
                errors.append(f"{head}: {name} 문장(또는 첫 문장)이 {seen[key]} 칸과 같다")
            seen.setdefault(key, name)
        for term in (*_FLOW_BRIEF_TERMS, *_LUCK_STEM_ROLE_BANNED):
            if term in it.text:
                errors.append(f"{head}: {name} 문장에 쓰지 않는 낱말 '{term}'")
        errors.extend(_scene_text_errors(head, name, [("text", it.text)]))
    return errors


#: 관계 발현 문장의 길이 상한 — head 는 "이번 달은 … 달이에요." 로 치환한 길이로 잰다(이번 달
#: 패널 요약 칸에 그대로 나간다, docs/17 §40).
_ILJU_LUCK_RELATION_HEAD_MAX = 60
_ILJU_LUCK_RELATION_GROUPS: tuple[str, ...] = ("비겁", "식상", "재성", "관성", "인성")
_ILJU_LUCK_RELATION_CYCLE = "木火土金水"


def _ilju_luck_group(day_element: str, target_element: str) -> str:
    """일간 오행 기준으로 그 오행이 서는 십성군 이름."""
    step = _ILJU_LUCK_RELATION_CYCLE.index(target_element) - _ILJU_LUCK_RELATION_CYCLE.index(
        day_element
    )
    return _ILJU_LUCK_RELATION_GROUPS[step % 5]


def _lint_ilju_luck_relation(file: IljuLuckRelationFile) -> list[str]:
    """ilju_luck_relation.json — 칸이 60일주 × 12지지 전수 계산과 **정확히** 일치(빠짐·남음·중복
    없음), 군·십성 표기가 계산값과 일치, 천간합은 정재·정관·천간충은 편관·편재, head 는
    `{when} … {unit}.` 한 문장·tail 은 해요체 한 문장, head·tail 중복 금지(같은 문장이 다른 칸에
    나가면 칸을 가른 뜻이 없다), 명리 용어·오행 이름·근거 구절·단정 어휘 금지."""
    from .ilju_luck_relation import relation_kind, samhap_frame  # 지연 import — 순환 회피

    head = "interpretations/ilju_luck_relation.json"
    errors: list[str] = []

    def el(value: object) -> str:
        return str(getattr(value, "value", value))

    # ── 계산값: 60일주 × 운 지지 12 ──
    want_branch: set[tuple[str, str, str, str]] = set()
    want_samhap: set[tuple[str, str]] = set()
    stems = list(Stem)
    for day_stem in stems:
        for ilju_branch in Branch:
            if stems.index(day_stem) % 2 != BRANCH_INDEX[ilju_branch] % 2:
                continue  # 60갑자는 순서의 홀짝이 같은 천간·지지만 짝이 된다
            day = el(STEM_ELEMENT[day_stem])
            for luck_branch in Branch:
                kind = relation_kind(ilju_branch, luck_branch)
                if kind == "none":
                    continue
                if kind == "samhap":
                    frame = samhap_frame(ilju_branch, luck_branch)
                    if frame is not None:
                        want_samhap.add((frame, day))
                    continue
                want_branch.add((
                    kind, el(BRANCH_ELEMENT[ilju_branch]), el(BRANCH_ELEMENT[luck_branch]), day,
                ))
    got_branch = [(it.kind, it.seat, it.luck, it.day) for it in file.branch]
    if set(got_branch) != want_branch or len(got_branch) != len(set(got_branch)):
        missing = sorted(want_branch - set(got_branch))[:5]
        extra = sorted(set(got_branch) - want_branch)[:5]
        errors.append(f"{head}: branch 칸이 전수 계산과 다르다 — 빠짐 {missing} · 남음 {extra}")
    got_samhap = [(it.frame, it.day) for it in file.samhap]
    if set(got_samhap) != want_samhap or len(got_samhap) != len(set(got_samhap)):
        errors.append(f"{head}: samhap 칸이 전수 계산(국 4 × 일간 오행 5)과 다르다")
    want_stem: dict[tuple[str, str], str] = {}
    for kind, pairs in (("hap", STEM_COMBINATIONS), ("chung", STEM_CLASHES)):
        for pair in pairs:
            a, b = (el(x) for x in pair)
            want_stem[(a, b)] = kind
            want_stem[(b, a)] = kind
    got_stem = {(it.day, it.stem): it.kind for it in file.stem}
    if got_stem != want_stem or len(file.stem) != len(got_stem):
        errors.append(f"{head}: stem 칸이 천간합 10 · 천간충 8 과 다르다")

    # ── 표기 검산 ──
    texts: list[tuple[str, str, str]] = []
    for cell in file.branch:
        name = f"{cell.kind} {cell.seat}←{cell.luck} {cell.day}일간"
        want = (_ilju_luck_group(cell.day, cell.seat), _ilju_luck_group(cell.day, cell.luck))
        if (cell.seat_group, cell.luck_group) != want:
            errors.append(f"{head}: {name} 군 표기는 {want[0]}←{want[1]} 여야 한다")
        texts.append((name, cell.head, cell.tail))
    for frame_cell in file.samhap:
        name = f"samhap {frame_cell.frame}국 {frame_cell.day}일간"
        want_group = _ilju_luck_group(frame_cell.day, frame_cell.frame)
        if frame_cell.group != want_group:
            errors.append(f"{head}: {name} group 은 {want_group} 여야 한다")
        texts.append((name, frame_cell.head, frame_cell.tail))
    for stem_cell in file.stem:
        name = f"stem {stem_cell.kind} {stem_cell.day}←{stem_cell.stem}"
        want_god = ten_god(Stem(stem_cell.day), Stem(stem_cell.stem)).value
        if stem_cell.ten_god != want_god:
            errors.append(
                f"{head}: {name} tenGod 는 {want_god} 여야 한다(적힌 값 {stem_cell.ten_god})"
            )
        allowed = ("정재", "정관") if stem_cell.kind == "hap" else ("편관", "편재")
        if want_god not in allowed:
            errors.append(f"{head}: {name} 은 {'·'.join(allowed)} 칸이어야 한다")
        texts.append((name, stem_cell.head, stem_cell.tail))

    # ── 문장 ──
    seen: dict[str, str] = {}
    for name, head_text, tail_text in texts:
        if (
            not head_text.startswith("{when} ") or not head_text.endswith(" {unit}.")
            or head_text.count("{") != 2 or head_text.count(".") != 1
        ):
            errors.append(f"{head}: {name} head 는 '{{when}} … {{unit}}.' 한 문장이어야 한다")
        else:
            rendered = head_text.format(when="이번 달은", unit="달이에요")
            if len(rendered) > _ILJU_LUCK_RELATION_HEAD_MAX:
                errors.append(
                    f"{head}: {name} head {len(rendered)}자 > {_ILJU_LUCK_RELATION_HEAD_MAX}"
                )
        if "{" in tail_text or not tail_text.endswith("요.") or tail_text.count(".") != 1:
            errors.append(f"{head}: {name} tail 은 해요체 한 문장이어야 한다")
        for key in (head_text, tail_text):
            if key in seen:
                errors.append(f"{head}: {name} 문장이 {seen[key]} 칸과 같다")
            seen.setdefault(key, name)
        for term in (*_FLOW_BRIEF_TERMS, *_LUCK_STEM_ROLE_BANNED):
            if term in head_text or term in tail_text:
                errors.append(f"{head}: {name} 문장에 쓰지 않는 낱말 '{term}'")
        errors.extend(_scene_text_errors(head, name, [("head", head_text), ("tail", tail_text)]))
    return errors


def _lint_luck_pillar_pair(file: LuckPillarPairFile) -> list[str]:
    """luck_pillar_pair.json — 일간 오행 5 × 십성군 순서쌍 25 를 한 번씩, 두 군이 서는 오행 표기가
    계산값과 일치, 해요체 한 문장, 문장 중복 금지(같은 문장이 다른 일간 오행·다른 쌍에 나가면 칸을
    가른 뜻이 없다), 명리 용어·오행 이름·근거 구절·단정 어휘 금지."""
    head = "interpretations/luck_pillar_pair.json"
    errors: list[str] = []
    keys = [(it.day, it.stem_group, it.branch_group) for it in file.items]
    expected = {
        (day, sg, bg)
        for day in _ILJU_LUCK_RELATION_CYCLE
        for sg in _ILJU_LUCK_RELATION_GROUPS
        for bg in _ILJU_LUCK_RELATION_GROUPS
    }
    if set(keys) != expected or len(keys) != len(set(keys)):
        errors.append(f"{head}: 일간 오행 5 × 십성군 순서쌍 25 를 한 번씩 덮어야 한다")
    seen: dict[str, str] = {}
    for it in file.items:
        name = f"{it.day}일간 {it.stem_group}+{it.branch_group}"
        want = tuple(
            _ILJU_LUCK_RELATION_CYCLE[
                (
                    _ILJU_LUCK_RELATION_CYCLE.index(it.day)
                    + _ILJU_LUCK_RELATION_GROUPS.index(group)
                ) % 5
            ]
            for group in (it.stem_group, it.branch_group)
        )
        if (it.stem_element, it.branch_element) != want:
            errors.append(f"{head}: {name} 오행 표기는 {want[0]}·{want[1]} 여야 한다")
        if not it.text.endswith("요.") or it.text.count(".") != 1:
            errors.append(f"{head}: {name} 문장은 해요체 한 문장이어야 한다")
        if it.text in seen:
            errors.append(f"{head}: {name} 문장이 {seen[it.text]} 칸과 같다")
        seen.setdefault(it.text, name)
        for term in (*_FLOW_BRIEF_TERMS, *_LUCK_STEM_ROLE_BANNED):
            if term in it.text:
                errors.append(f"{head}: {name} 문장에 쓰지 않는 낱말 '{term}'")
        errors.extend(_scene_text_errors(head, name, [("text", it.text)]))
    return errors


def _lint_spouse_palace_tendency(file: SpousePalaceTendencyFile) -> list[str]:
    """spouse_palace_tendency.json — 십성 절은 10십성을 빠짐없이 한 번씩, 금지 어휘 검사."""
    head = "interpretations/spouse_palace_tendency.json"
    errors: list[str] = []
    if file.ten_god is None:
        return errors
    gods = [g for it in file.ten_god for g in it.ten_gods]
    all_gods = {g for members in _DOHWA_GROUP_TEN_GODS.values() for g in members}
    if set(gods) != all_gods or len(gods) != len(set(gods)):
        errors.append(f"{head}: ten_god 절이 10십성을 한 번씩 덮지 않음 — {gods}")
    errors.extend(
        _scene_text_errors(head, "file", [("ten_god_principle", file.ten_god_principle)])
    )
    for it in file.ten_god:
        fields: list[tuple[str, str | None]] = [("label", it.label), ("text", it.text)]
        errors.extend(_scene_text_errors(head, it.label, fields))
        errors.extend(_stigma_errors(head, it.label, fields))
    return errors


def _lint_stems_branches_text(file: StemsBranchesTextFile) -> list[str]:
    """stems_branches_text.json — 10천간/12지지 커버리지 + 오행·띠 엔진 상수 교차검증."""
    errors: list[str] = []
    if {s.char for s in file.stems} != set(_STEMS_ORDER):
        errors.append("interpretations/stems_branches_text.json: 천간 10 커버리지 불일치")
    if {b.char for b in file.branches} != set(_BRANCHES_ORDER):
        errors.append("interpretations/stems_branches_text.json: 지지 12 커버리지 불일치")
    for s in file.stems:
        try:
            element = STEM_ELEMENT[Stem(s.char)]
        except ValueError:
            continue
        if s.element != str(getattr(element, "value", element)):
            errors.append(
                f"interpretations/stems_branches_text.json: {s.char} 오행 {s.element} 불일치"
            )
    for b in file.branches:
        expected = _BRANCH_ZODIAC.get(b.char)
        if expected and b.zodiac != expected:
            errors.append(
                f"interpretations/stems_branches_text.json: {b.char} 띠 {b.zodiac} ≠ {expected}"
            )
    head = "interpretations/stems_branches_text.json"
    for stem_item in file.stems:
        errors.extend(_scene_text_errors(head, stem_item.char, _scene_mixin_fields(stem_item)))
    for branch_item in file.branches:
        errors.extend(
            _scene_text_errors(head, branch_item.char, _scene_mixin_fields(branch_item))
        )
        errors.extend(_scene_text_errors(head, branch_item.char, [("mode", branch_item.mode)]))
    errors.extend(
        _scene_text_errors(head, "file", [("pillarReadingRule", file.pillar_reading_rule)])
    )
    return errors


def _lint_templates(file: InterpretationTemplatesFile) -> list[str]:
    """templates/interpretation.json — event 키 유효성('generic' 폴백 허용)·중복 검사."""
    errors: list[str] = []
    # 21키 + 리맵 가능한 레거시 키(그래프 빌더가 21키로 변환) + 'generic' 폴백.
    valid_events = {str(k) for k in EventKey} | set(LEGACY_EVENT_KEY_MAP) | {"generic"}
    seen: set[tuple[str, str]] = set()
    for item in file.items:
        if item.event not in valid_events:
            errors.append(f"templates/interpretation.json: 미등록 이벤트 — {item.event}")
        key = (item.event, item.polarity)
        if key in seen:
            errors.append(f"templates/interpretation.json: 이벤트×극성 중복 — {key}")
        seen.add(key)
    return errors


def _lint_relations_text(directory: Path, file: RelationsTextFile) -> list[str]:
    """relations_text.json — relations.json id와 1:1 정합 + 암합 auxiliary 강제."""
    errors: list[str] = []
    relations_path = directory / "relations.json"
    try:
        relations = RelationsFile.model_validate(
            json.loads(relations_path.read_text(encoding="utf-8"))
        )
    except (OSError, json.JSONDecodeError, ValidationError):
        return ["interpretations/relations_text.json: relations.json 로드 실패로 정합 검사 불가"]
    base_ids = {item.id for item in relations.items}
    text_ids = {item.id for item in file.items}
    for missing in sorted(base_ids - text_ids):
        errors.append(f"interpretations/relations_text.json: 해석 누락 — {missing}")
    for orphan in sorted(text_ids - base_ids):
        errors.append(f"interpretations/relations_text.json: relations.json에 없는 id — {orphan}")
    for item in file.items:
        # 암합은 보조 자료 — 단독 결론 금지(2026-06-12 사용자 확정).
        if item.type == "amhap" and item.role != "auxiliary":
            errors.append(f"interpretations/relations_text.json: {item.id}는 role=auxiliary여야 함")
        # 충 성향 질환어는 참고용 표기와 함께만(2026-10-27 데굴님 결정).
        if any(w in item.natal_trait for w in _ILLNESS_TERMS) and (
            _ILLNESS_NOTE not in item.natal_trait
        ):
            errors.append(
                f"interpretations/relations_text.json: {item.id} natalTrait 질환어에 "
                f"'{_ILLNESS_NOTE}' 표기 필요"
            )
    for item in file.items:
        errors.extend(_scene_text_errors(
            "interpretations/relations_text.json", item.id, _scene_mixin_fields(item),
        ))
    return errors


#: 성향 문구에 들어갈 수 있는 질환어 — 참고용 표기 강제 대상(relations_text natalTrait).
_ILLNESS_TERMS = ("두통", "화병", "중독", "강박")
_ILLNESS_NOTE = "의학적 판단 아님"


def _lint_relocation_ten_gods(file: RelocationTenGodsFile) -> list[str]:
    """relocation_ten_gods.json — 십성 10종 정확 커버리지."""
    got = {item.ten_god for item in file.items}
    if got != set(_TEN_GOD_NAMES):
        return [f"interpretations/relocation_ten_gods.json: 십성 커버리지 불일치 — {sorted(got)}"]
    return []


def _lint_date_selection_ten_gods(file: DateSelectionTenGodsFile) -> list[str]:
    """date_selection_ten_gods.json — 십성/오행 유효성 + 작업별 가중 합 ≈ 1.0.

    충 이중성 보존 검사: 충은 탐지엔 긍정이나 택일엔 감점이어야 한다(사용자 스펙 10장).
    """
    errors: list[str] = []
    valid_tg = set(_TEN_GOD_NAMES)
    valid_elem = {"木", "火", "土", "金", "水"}

    def _check_tg(label: str, keys: Iterable[str]) -> None:
        for k in keys:
            if k not in valid_tg:
                errors.append(f"date_selection_ten_gods.json: {label} 십성 오류 — {k}")

    for label, spec in (("contractDay", file.contract_day), ("moveDay", file.move_day)):
        _check_tg(label, spec.preferred_ten_gods)
        _check_tg(label, spec.avoid_ten_gods)
        total = round(sum(spec.weights.values()), 6)
        if total != 1.0:
            errors.append(f"date_selection_ten_gods.json: {label} weights 합 {total} ≠ 1.0")
    for elem in file.contract_day.preferred_elements:
        if elem not in valid_elem:
            errors.append(f"date_selection_ten_gods.json: contractDay 오행 오류 — {elem}")
    _check_tg("officeMove", file.office_move.preferred_ten_gods)
    _check_tg("officeMove", file.office_move.avoid_ten_gods)
    # 충 이중성: 이삿날 점수표는 충을 감점으로 다뤄야 한다(탐지 긍정과 분리).
    for rel, val in file.move_day.branch_relations.items():
        if "충" in rel and val >= 0:
            errors.append(
                f"date_selection_ten_gods.json: moveDay 충 관계는 감점이어야 함 — {rel}={val}"
            )
    if file.chung_policy.date_selection != "negative_for_move_day":
        errors.append(
            "date_selection_ten_gods.json: chungPolicy.dateSelection은 감점 정책이어야 함"
        )
    return errors


def _lint_region_hanja_tokens(file: RegionHanjaTokensFile) -> list[str]:
    """region_hanja_tokens.json — 오행 유효성 + char 중복 검사."""
    errors: list[str] = []
    seen: set[str] = set()
    for t in file.tokens:
        if t.element not in _REGION_ELEMENTS_SET:
            errors.append(f"region/region_hanja_tokens.json: 오행 오류 — {t.char}={t.element}")
        if t.char in seen:
            errors.append(f"region/region_hanja_tokens.json: token char 중복 — {t.char}")
        seen.add(t.char)
    for r in file.context_rules:
        if r.default_element not in _REGION_ELEMENTS_SET:
            errors.append(
                f"region/region_hanja_tokens.json: context default 오행 오류 — {r.char}"
            )
        for a in r.alt:
            if a.element not in _REGION_ELEMENTS_SET:
                errors.append(
                    f"region/region_hanja_tokens.json: context alt 오행 오류 — {r.char}"
                )
    return errors


def _lint_region_phonetic(file: RegionPhoneticFile) -> list[str]:
    """region_phonetic.json — 오행 유효성 + cap 보조 신호 범위(≤0.1) 강제(D1)."""
    errors: list[str] = []
    for it in file.initials:
        if it.element not in _REGION_ELEMENTS_SET:
            errors.append(f"region/region_phonetic.json: 오행 오류 — {it.initials}={it.element}")
    if file.weight_cap > 0.1:
        errors.append(
            f"region/region_phonetic.json: weight_cap {file.weight_cap} 과대 — 음운은 보조(≤0.1)"
        )
    return errors


def _lint_region_layer_weights(file: RegionLayerWeightsFile) -> list[str]:
    """region_layer_weights.json — base/intents 가중 합 ≈ 1.0 + 레이어 키 유효성."""
    errors: list[str] = []
    base_total = round(sum(file.base.values()), 6)
    if base_total != 1.0:
        errors.append(f"region/region_layer_weights.json: base 가중 합 {base_total} ≠ 1.0")
    for k in file.base:
        if k not in _BASE_LAYER_KEYS:
            errors.append(f"region/region_layer_weights.json: base 미지원 레이어 — {k}")
    for intent, weights in file.intents.items():
        total = round(sum(weights.values()), 6)
        if total != 1.0:
            errors.append(
                f"region/region_layer_weights.json: intents.{intent} 가중 합 {total} ≠ 1.0"
            )
        for k in weights:
            if k not in _INTENT_LAYER_KEYS:
                errors.append(
                    f"region/region_layer_weights.json: intents.{intent} 미지원 레이어 — {k}"
                )
    return errors


def _lint_region_dominance_rules(file: RegionDominanceRulesFile) -> list[str]:
    """region_dominance_rules.json — confidence 밴드 단조성 + 역할 키 유효성 + cap 정렬."""
    errors: list[str] = []
    cb = file.confidence_bands
    if not 0.0 <= cb.unknown_below < cb.weak_below <= 1.0:
        errors.append(
            f"region/region_dominance_rules.json: confidence_bands 단조성 위반 — "
            f"unknown<{cb.unknown_below} weak<{cb.weak_below}"
        )
    for role in file.user_match.role_scores:
        if role not in _REGION_ROLE_KEYS:
            errors.append(f"region/region_dominance_rules.json: 미등록 역할 — {role}")
    caps = file.user_match.score_caps
    for lower, higher in zip(caps, caps[1:], strict=False):
        if lower.confidence_below > higher.confidence_below:
            errors.append(
                "region/region_dominance_rules.json: score_caps는 confidence 오름차순이어야 함"
            )
            break
    return errors


def _lint_region_geo_signal_rules(file: RegionGeoSignalRulesFile) -> list[str]:
    """region_geo_signal_rules.json — layer/오행 유효성 + context_when 신뢰도 단조성."""
    errors: list[str] = []
    valid_fields = set(RegionGeoFeature.model_fields)
    rel = "region/region_geo_signal_rules.json"
    for sig in file.signals:
        if sig.layer not in _GEO_LAYER_KEYS:
            errors.append(f"{rel}: 미지원 layer — {sig.layer}")
        if sig.element not in _REGION_ELEMENTS_SET:
            errors.append(f"{rel}: 오행 오류 — {sig.field}={sig.element}")
        if sig.alt_element is not None and sig.alt_element not in _REGION_ELEMENTS_SET:
            errors.append(f"{rel}: alt 오행 오류 — {sig.field}")
        if sig.field not in valid_fields:
            errors.append(f"{rel}: 미정의 feature 필드 — {sig.field}")
    lc = file.layer_confidence
    if not lc.base <= lc.max:
        errors.append(f"{rel}: layer_confidence base>max")
    for name, cond in file.context_when.items():
        if cond.field not in valid_fields:
            errors.append(f"{rel}: context_when[{name}] 미정의 필드 — {cond.field}")
    return errors


def _lint_region_geo_feature_elements(file: RegionGeoFeatureElementsFile) -> list[str]:
    """region_geo_feature_elements.json — feature_type/오행 유효성 + 버킷 단조성."""
    errors: list[str] = []
    rel = "region/region_geo_feature_elements.json"
    for ftype, weights in file.feature_type_rules.items():
        if ftype not in _GEO_FEATURE_TYPES:
            errors.append(f"{rel}: 미지원 feature_type — {ftype}")
        for el in weights:
            if el not in _REGION_ELEMENTS_SET:
                errors.append(f"{rel}: 오행 오류 — {ftype}.{el}")
    buckets = file.distance_buckets
    for lower, higher in zip(buckets, buckets[1:], strict=False):
        if lower.max_m > higher.max_m:
            errors.append(f"{rel}: distance_buckets는 max_m 오름차순이어야 함")
            break
    return errors


def _lint_region_intent_weights(file: RegionIntentWeightsFile) -> list[str]:
    """region_intent_weights.json — intent 키·레이어 키 유효성 + preset 합 ≈ 1.0."""
    errors: list[str] = []
    rel = "region/region_intent_weights.json"
    for intent, weights in file.intents.items():
        if intent not in _REGION_INTENT_KEYS:
            errors.append(f"{rel}: 미지원 intent — {intent}")
        total = round(sum(weights.values()), 6)
        if total != 1.0:
            errors.append(f"{rel}: intents.{intent} 가중 합 {total} ≠ 1.0")
        for layer in weights:
            if layer not in _INTENT_LAYER_KEYS:
                errors.append(f"{rel}: intents.{intent} 미지원 레이어 — {layer}")
    return errors


def _lint_structure_patterns(file: StructurePatternDict) -> list[str]:
    """structure_patterns.json — 중복 id·domain_hints·ten_god_chain·llm_tag 길이 검사."""
    errors: list[str] = []
    rel = "structure_patterns.json"
    event_keys = {e.value for e in EventKeyV2}
    ten_gods = {t.value for t in _TenGodRoman}
    seen: set[str] = set()
    names = {p.name_ko for p in file.patterns}
    for p in file.patterns:
        if p.pattern_id in seen:
            errors.append(f"{rel}: 중복 pattern_id — {p.pattern_id}")
        seen.add(p.pattern_id)
        # 별칭(F6): 다른 패턴의 정식 명칭과 겹치면 두 라벨이 같은 이름을 다투므로 금지.
        for al in p.aliases:
            if al.split("(")[0] in names:
                errors.append(f"{rel}: {p.pattern_id} 별칭 '{al}'이 다른 패턴 정식 명칭과 충돌")
        for h in p.domain_hints:
            if h not in event_keys:
                errors.append(f"{rel}: {p.pattern_id} domain_hints 미정렬(EventKeyV2 아님) — {h}")
        for t in p.ten_god_chain:
            if t not in ten_gods:
                errors.append(f"{rel}: {p.pattern_id} ten_god_chain 미지원 십성 — {t}")
        if len(p.llm_tag) > 120:
            errors.append(f"{rel}: {p.pattern_id} llm_tag {len(p.llm_tag)}자(>120)")
        # 전통 해석 문구(사고수 확장, 2026-07-23) — 길이·비단정 프레임('해석') 강제.
        if p.classical_note is not None:
            if len(p.classical_note) > 220:
                errors.append(
                    f"{rel}: {p.pattern_id} classical_note {len(p.classical_note)}자(>220)"
                )
            if "해석" not in p.classical_note:
                errors.append(
                    f"{rel}: {p.pattern_id} classical_note 비단정 프레임('해석하기도') 누락"
                )
    return errors


_CONFLICT_KINDS = ("충", "형", "파", "해")


def _lint_suggestion_condition(
    where: str, cond: SuggestionCondition, valid_patterns: set[str] | None
) -> list[str]:
    """direction_suggestions 조건 1건의 enum·교차참조 유효성 검사."""
    errors: list[str] = []
    rel = "direction_suggestions.json"
    groups = {g.value for g in TenGodGroup}
    ten_gods = {t.value for t in _TenGodRoman}
    bands = {b.value for b in StrengthBand}
    if cond.group is not None and cond.group not in groups:
        errors.append(f"{rel}: {where} 미지원 십성군 — {cond.group}")
    for t in cond.ten_gods:
        if t not in ten_gods:
            errors.append(f"{rel}: {where} 미지원 십성 — {t}")
    if cond.target is not None and cond.target not in ten_gods | groups:
        errors.append(f"{rel}: {where} yongsin_role target 미지원 — {cond.target}")
    for r in cond.roles:
        if r not in _FAVORABILITY:
            errors.append(f"{rel}: {where} 미지원 용신 역할 — {r}")
    for b in cond.bands:
        if b not in bands:
            errors.append(f"{rel}: {where} 미지원 신강약 밴드 — {b}")
    for c in cond.conflict_kinds:
        if c not in _CONFLICT_KINDS:
            errors.append(f"{rel}: {where} 미지원 충파 종류 — {c}")
    if valid_patterns is not None:
        for pid in cond.pattern_ids:
            if pid not in valid_patterns:
                errors.append(f"{rel}: {where} 미등록 구조패턴 — {pid}")
    return errors


def _lint_direction_rule(
    rule: DirectionRule, valid_patterns: set[str] | None
) -> list[str]:
    """direction_suggestions 룰 1건 — 내부 id 중복·다요소 축·guard/caution 짝 검사."""
    errors: list[str] = []
    rel = "direction_suggestions.json"
    rid = rule.suggestion_id
    if rule.group not in {g.value for g in TenGodGroup}:
        errors.append(f"{rel}: {rid} 미지원 십성군 — {rule.group}")
    conditions: list[tuple[str, SuggestionCondition]] = [
        (f"{rid}.trigger", c) for c in rule.trigger
    ]
    seen_channels: set[str] = set()
    trigger_kinds = {c.kind for c in rule.trigger}
    for ch in rule.channels:
        if ch.channel_id in seen_channels:
            errors.append(f"{rel}: {rid} 중복 channel_id — {ch.channel_id}")
        seen_channels.add(ch.channel_id)
        conditions.extend((f"{rid}.{ch.channel_id}", c) for c in ch.conditions)
        # 다요소 원칙(설계 §4): trigger+channel 조건 축(kind) 2종 이상 — 십성 단독 판정 금지.
        if len(trigger_kinds | {c.kind for c in ch.conditions}) < 2:
            errors.append(f"{rel}: {rid}.{ch.channel_id} 조건 축 1종 — 다요소 원칙 위반")
    seen_guards: set[str] = set()
    for g in rule.guards:
        if g.guard_id in seen_guards:
            errors.append(f"{rel}: {rid} 중복 guard_id — {g.guard_id}")
        seen_guards.add(g.guard_id)
        conditions.extend((f"{rid}.guard.{g.guard_id}", c) for c in g.conditions)
    conditions.extend((f"{rid}.support", s.condition) for s in rule.supports)
    if rule.guards and not rule.caution_headline:
        errors.append(f"{rel}: {rid} guards 존재하나 caution_headline 비어 있음")
    if len(rule.llm_tag) > 120:
        errors.append(f"{rel}: {rid} llm_tag {len(rule.llm_tag)}자(>120)")
    for where, cond in conditions:
        errors.extend(_lint_suggestion_condition(where, cond, valid_patterns))
    return errors


def _lint_direction_suggestions(
    directory: Path, file: DirectionSuggestionDict
) -> list[str]:
    """direction_suggestions.json — 중복 id·enum 유효성·구조패턴 교차참조 검사."""
    errors: list[str] = []
    rel = "direction_suggestions.json"
    valid_patterns: set[str] | None = None
    sp_path = directory / "structure_patterns.json"
    if sp_path.exists():
        try:
            sp = StructurePatternDict.model_validate(
                json.loads(sp_path.read_text(encoding="utf-8"))
            )
            valid_patterns = {p.pattern_id for p in sp.patterns}
        except (json.JSONDecodeError, ValidationError):
            valid_patterns = None  # structure_patterns 자체 위반은 별도 보고
    seen: set[str] = set()
    for rule in file.rules:
        if rule.suggestion_id in seen:
            errors.append(f"{rel}: 중복 suggestion_id — {rule.suggestion_id}")
        seen.add(rule.suggestion_id)
        errors.extend(_lint_direction_rule(rule, valid_patterns))
    return errors


def _lint_sinsal_direction(file: SinsalDirectionDict) -> list[str]:
    """sinsal_direction.json — 12신살 전수·4구간 3개씩 순서·목적 primary 등급·삼재 대응 검사."""
    errors: list[str] = []
    rel = "sinsal_direction.json"
    names = [e.name for e in file.sinsals]
    if sorted(names) != sorted(TWELVE_SINSAL_ORDER):
        errors.append(f"{rel}: 12신살 목록 불일치 — {names}")
    if any(n == "연살" for n in names):
        errors.append(f"{rel}: '연살' 표기 금지 — 년살로 정규화")
    by_name = {e.name: e for e in file.sinsals}
    for entry in file.sinsals:  # docs/19 §2 — 회피/활용 맥락 전수
        if not entry.avoid_contexts or not entry.use_contexts:
            errors.append(f"{rel}: {entry.name} avoid_contexts/use_contexts 비어 있음")
    for g in file.groups:
        for idx, n in enumerate(g.sinsals, start=1):
            e = by_name.get(n)
            if e is None:
                errors.append(f"{rel}: 구간 {g.key}의 미등록 신살 — {n}")
            elif e.group is not g.key or e.sequence_index != idx:
                errors.append(f"{rel}: {n} 구간/순서 불일치 — 기대 {g.key}#{idx}")
    seen: set[str] = set()
    for p in file.purposes:
        if p.purpose in seen:
            errors.append(f"{rel}: 중복 purpose — {p.purpose}")
        seen.add(p.purpose)
        if p.grades[p.primary_sinsals[0]] != "fit":
            errors.append(f"{rel}: {p.purpose} 1순위 신살 {p.primary_sinsals[0]} 등급이 fit 아님")
        for n in p.primary_sinsals:
            if p.grades[n] == "caution":
                errors.append(f"{rel}: {p.purpose} primary 신살 {n} 이 caution 등급")
    q = file.samjae_quality
    if q.thresholds.bok <= 0 or q.thresholds.ak >= 0:
        errors.append(f"{rel}: samjae_quality 임계 부호 오류(bok>0, ak<0)")
    if sum(v for v in q.weights.model_dump().values()) <= 0:
        errors.append(f"{rel}: samjae_quality 가중치 합이 0")
    expected = {"enter": "역마살", "stay": "육해살", "exit": "화개살"}
    for st in file.samjae_stages:
        if expected.get(st.stage) != st.sinsal:
            errors.append(
                f"{rel}: 삼재 {st.stage} ↔ {st.sinsal} 대응 오류(기대 {expected.get(st.stage)})"
            )
    # 해별 태도(2026-12-03 8차) — 셋 다 있거나 셋 다 없다. 결과 확정 어휘는 막는다.
    attitudes = [st.attitude for st in file.samjae_stages]
    if any(attitudes) and not all(attitudes):
        errors.append(f"{rel}: 삼재 해별 태도가 일부 단계에만 있다 — 셋 다 두거나 셋 다 뺀다")
    for text in [*(a for a in attitudes if a), file.samjae_common_attitude or ""]:
        for bad in ("반드시", "틀림없이", "무조건", "확정"):
            if bad in text:
                errors.append(f"{rel}: 삼재 태도 문구에 금지 어휘 '{bad}'")
    return errors


def _lint_folk_taboo(file: FolkTabooDict) -> list[str]:
    """folk_taboo_direction.json — 5종 키·문구 템플릿 치환자·금지 문형·적용 행위·범위 규칙 검사."""
    errors: list[str] = []
    rel = "folk_taboo_direction.json"
    keys = [t.key for t in file.taboos]
    if sorted(keys) != sorted(["samsal", "daejanggun", "taese", "sepa", "son"]):
        errors.append(f"{rel}: 흉방 5종 키 불일치 — {keys}")
    for ph in ("{direction}", "{reasons}", "{names}"):
        if ph not in file.phrase_template:
            errors.append(f"{rel}: phrase_template 에 {ph} 치환자 없음")
    if "FOLK_TABOO" not in file.grades or "STRONG_FOLK_TABOO" not in file.grades:
        errors.append(f"{rel}: grades 에 FOLK_TABOO/STRONG_FOLK_TABOO 라벨 필요")
    actions = set(file.applies_actions)
    for t in file.taboos:
        if not t.reason_ko.endswith("라"):
            errors.append(f"{rel}: {t.key} reason_ko 는 '…라'(이유 구)로 끝나야 한다")
        for a in t.avoid_actions:
            if a not in actions and not any(a.startswith(x) or x.startswith(a) for x in actions):
                errors.append(f"{rel}: {t.key} avoid_actions '{a}' 가 applies_actions 에 없음")
    if not any("무조건" in f or "흉방" in f for f in file.forbidden_framings):
        errors.append(f"{rel}: forbidden_framings 에 절대흉방 문형이 있어야 한다")
    # 계층(2026-09-22): 태세·세파는 GROUND(이사 판정 제외), 삼살·대장군·손방은 MOVE.
    # 원거리 고지(120보) 필수.
    expected_tier = {
        "samsal": "MOVE", "daejanggun": "MOVE", "son": "MOVE", "taese": "GROUND", "sepa": "GROUND",
    }
    for t in file.taboos:
        if expected_tier.get(t.key) != t.tier:
            errors.append(f"{rel}: {t.key} tier 는 {expected_tier.get(t.key)} 여야 한다 — {t.tier}")
        if t.tier == "GROUND" and any(a in ("이사", "이동", "큰 변동") for a in t.avoid_actions):
            errors.append(f"{rel}: {t.key}(GROUND) avoid_actions 에 이사·이동이 있으면 안 된다")
    if "120보" not in file.distance_note:
        errors.append(f"{rel}: distance_note 는 120보 근거리 규칙을 담아야 한다")
    # 24방위 범위(2026-11-24, docs/19 §5-6): 흉방별 범위 규칙 고정 + 문구 템플릿 치환자.
    expected_extent = {
        "samsal": "branch_arc", "daejanggun": "cardinal_palace", "taese": "single_branch",
        "sepa": "single_branch", "son": "none",
    }
    for t in file.taboos:
        if expected_extent.get(t.key) != t.extent:
            errors.append(
                f"{rel}: {t.key} extent 는 {expected_extent.get(t.key)} 여야 한다 — {t.extent}"
            )
    range_placeholders = {
        "branch_arc": ("{center8}", "{full}", "{from8}", "{from_m}", "{to8}", "{to_m}"),
        "cardinal_palace": ("{center8}", "{full}", "{center_m}"),
        "single_branch_cardinal": ("{center8}", "{center_m}"),
        "single_branch_inter": ("{center8}", "{center_m}", "{adjacent8}"),
    }
    if sorted(file.range_templates) != sorted(RANGE_TEMPLATE_KEYS):
        errors.append(f"{rel}: range_templates 키 불일치 — {sorted(file.range_templates)}")
    for key, placeholders in range_placeholders.items():
        template = file.range_templates.get(key, "")
        for ph in placeholders:
            if ph not in template:
                errors.append(f"{rel}: range_templates.{key} 에 {ph} 치환자 없음")
    return errors


def _structure_pattern_ids(directory: Path) -> set[str]:
    """구조 패턴 사전의 pattern_id 집합(파일이 없거나 읽지 못하면 빈 집합 — 교차 검사 생략)."""
    path = directory / "structure_patterns.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return set()
    return {str(p.get("pattern_id")) for p in data.get("patterns", []) if isinstance(p, dict)}


def lint_dictionaries(directory: Path) -> list[str]:
    """충돌 검사(dict:lint). 스키마 위반 파일은 여기서 건너뛴다(validate가 보고)."""
    errors: list[str] = []
    for path in sorted(directory.rglob("*.json")):
        rel = str(path.relative_to(directory))
        schema = schema_for(rel)
        if schema is None:
            continue
        try:
            parsed = schema.model_validate(json.loads(path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, ValidationError):
            continue
        if isinstance(parsed, RelationsFile):
            errors.extend(_lint_relations(parsed))
        elif isinstance(parsed, StructurePatternDict):
            errors.extend(_lint_structure_patterns(parsed))
        elif isinstance(parsed, DirectionSuggestionDict):
            errors.extend(_lint_direction_suggestions(directory, parsed))
        elif isinstance(parsed, SinsalDirectionDict):
            errors.extend(_lint_sinsal_direction(parsed))
        elif isinstance(parsed, FolkTabooDict):
            errors.extend(_lint_folk_taboo(parsed))
        elif isinstance(parsed, EventMappingFile):
            errors.extend(_lint_event_mapping(rel, parsed))
        elif isinstance(parsed, RiskMappingFile):
            errors.extend(_lint_risk_mapping(rel, parsed))
        elif isinstance(parsed, FavorabilityRulesFile):
            errors.extend(_lint_favorability(parsed))
        elif isinstance(parsed, IljuFile):
            errors.extend(_lint_ilju(parsed))
        elif isinstance(parsed, DohwaTextFile):
            errors.extend(_lint_dohwa_text(parsed))
        if isinstance(parsed, PeerMobilityTextFile):
            errors.extend(_lint_peer_mobility_text(parsed))
        elif isinstance(parsed, RoleEventTextFile):
            errors.extend(_lint_role_event_text(parsed))
        elif isinstance(parsed, CareerExitTextFile):
            errors.extend(_lint_career_exit_text(parsed))
        elif isinstance(parsed, LoveSeparationTextFile):
            errors.extend(_lint_love_separation_text(parsed))
        elif isinstance(parsed, MaritalCounselTextFile):
            errors.extend(_lint_marital_counsel_text(parsed))
        elif isinstance(parsed, PairCrossTextFile):
            errors.extend(_lint_pair_cross_text(parsed))
        elif isinstance(parsed, HealthElementSignsFile):
            errors.extend(_lint_health_element_signs(parsed))
        elif isinstance(parsed, ClashReliefTextFile):
            errors.extend(_lint_clash_relief_text(parsed))
        elif isinstance(parsed, WealthLectureTextFile):
            errors.extend(_lint_wealth_lecture_text(parsed))
        elif isinstance(parsed, WealthGrowthTextFile):
            errors.extend(_lint_wealth_growth_text(parsed))
        elif isinstance(parsed, HiddenLatentTextFile):
            errors.extend(_lint_hidden_latent_text(parsed))
        elif isinstance(parsed, StorageGateTextFile):
            errors.extend(_lint_storage_gate_text(parsed))
        elif isinstance(parsed, WealthStorageTextFile):
            errors.extend(_lint_wealth_storage_text(parsed))
        elif isinstance(parsed, WindfallConditionTextFile):
            errors.extend(_lint_windfall_condition_text(parsed))
        elif isinstance(parsed, ExamStageTraitsFile):
            errors.extend(_lint_exam_stage_traits(parsed))
        elif isinstance(parsed, ExamFormLensFile):
            errors.extend(_lint_exam_form_lens(parsed))
        elif isinstance(parsed, ExamCautionLensFile):
            errors.extend(_lint_exam_caution_lens(parsed))
        elif isinstance(parsed, StudyStructureFile):
            errors.extend(_lint_study_structure(parsed))
        elif isinstance(parsed, RealEstateDealLensFile):
            errors.extend(_lint_real_estate_deal_lens(parsed))
        elif isinstance(parsed, AxisArrivalLensFile):
            errors.extend(_lint_axis_arrival_lens(parsed, _structure_pattern_ids(directory)))
        elif isinstance(parsed, SinsalTextFile):
            errors.extend(_lint_sinsal_text(parsed))
        elif isinstance(parsed, StrengthTraitsFile):
            errors.extend(_lint_strength_traits(parsed))
        elif isinstance(parsed, ContrastScenesFile):
            errors.extend(_lint_contrast_scenes(parsed, directory))
        elif isinstance(parsed, SceneBankFile):
            errors.extend(_lint_scene_bank(parsed, directory))
        elif isinstance(parsed, PairBankFile):
            errors.extend(_lint_pair_bank(parsed))
        elif isinstance(parsed, ElementTraitsFile):
            errors.extend(_lint_element_traits(parsed))
        elif isinstance(parsed, ElementTenGodStyleFile):
            errors.extend(_lint_element_ten_god_style(parsed))
        elif isinstance(parsed, ElementPairFlowFile):
            errors.extend(_lint_element_pair_flow(parsed))
        elif isinstance(parsed, RelationTenGodPairsFile):
            errors.extend(_lint_relation_ten_god_pairs(parsed))
        elif isinstance(parsed, TenGodPositionTextFile):
            errors.extend(_lint_ten_god_position_text(parsed))
        elif isinstance(parsed, AmjangTenGodTextFile):
            errors.extend(_lint_amjang_ten_god_text(parsed))
        elif isinstance(parsed, StemPairImageFile):
            errors.extend(_lint_stem_pair_image(parsed, _structure_pattern_ids(directory)))
        elif isinstance(parsed, MarriageDecisionTextFile):
            errors.extend(_lint_marriage_decision_text(parsed))
        elif isinstance(parsed, WaterDikeTextFile):
            errors.extend(_lint_water_dike_text(parsed))
        elif isinstance(parsed, ExecutionFlowTextFile):
            errors.extend(_lint_execution_flow_text(parsed))
        elif isinstance(parsed, StemPhaseTextFile):
            errors.extend(_lint_stem_phase_text(parsed))
        elif isinstance(parsed, LuckStemRoleFile):
            errors.extend(_lint_luck_stem_role(parsed))
        elif isinstance(parsed, IljuLuckRelationFile):
            errors.extend(_lint_ilju_luck_relation(parsed))
        elif isinstance(parsed, LuckPillarPairFile):
            errors.extend(_lint_luck_pillar_pair(parsed))
        elif isinstance(parsed, SpousePalaceTendencyFile):
            errors.extend(_lint_spouse_palace_tendency(parsed))
        elif isinstance(parsed, FlowBriefFile):
            errors.extend(_lint_flow_brief(parsed, directory))
        elif isinstance(parsed, YearSinsalTextFile):
            errors.extend(_lint_year_sinsal_text(parsed))
        elif isinstance(parsed, RelationshipTendencyTextFile):
            errors.extend(_lint_relationship_tendency_text(parsed))
        elif isinstance(parsed, DaewoonTurnTextFile):
            errors.extend(_lint_daewoon_turn_text(parsed))
        elif isinstance(parsed, LuckPhaseTextFile):
            errors.extend(_lint_luck_phase_text(parsed))
        elif isinstance(parsed, StageMotionTextFile):
            errors.extend(_lint_stage_motion_text(parsed))
        elif isinstance(parsed, YearlyEnvironmentFile):
            errors.extend(_lint_yearly_environment(parsed))
        elif isinstance(parsed, MobilityFlowTextFile):
            errors.extend(_lint_mobility_flow_text(parsed))
        elif isinstance(parsed, PatternTransitTextFile):
            errors.extend(_lint_pattern_transit_text(parsed))
        elif isinstance(parsed, TenGodRelationsFile):
            errors.extend(_lint_ten_god_relations(parsed))
        elif isinstance(parsed, LoveTypesFile):
            errors.extend(_lint_love_types(parsed))
        elif isinstance(parsed, TenGodGroupTraitsFile):
            errors.extend(_lint_ten_god_group_traits(parsed))
        elif isinstance(parsed, RepetitionTextFile):
            errors.extend(_lint_repetition_text(parsed))
        elif isinstance(parsed, TenGodsTextFile):
            errors.extend(_lint_ten_gods_text(parsed))
        elif isinstance(parsed, TwelveStagesTextFile):
            errors.extend(_lint_twelve_stages_text(parsed))
        elif isinstance(parsed, RelationPalacePairsFile):
            errors.extend(_lint_relation_palace_pairs(parsed))
        elif isinstance(parsed, VoidTenGodTextFile):
            errors.extend(_lint_void_ten_god_text(parsed))
        elif isinstance(parsed, RelationsTextFile):
            errors.extend(_lint_relations_text(directory, parsed))
        elif isinstance(parsed, StemsBranchesTextFile):
            errors.extend(_lint_stems_branches_text(parsed))
        elif isinstance(parsed, InterpretationTemplatesFile):
            errors.extend(_lint_templates(parsed))
        elif isinstance(parsed, RelocationTenGodsFile):
            errors.extend(_lint_relocation_ten_gods(parsed))
        elif isinstance(parsed, DateSelectionTenGodsFile):
            errors.extend(_lint_date_selection_ten_gods(parsed))
        elif isinstance(parsed, RegionHanjaTokensFile):
            errors.extend(_lint_region_hanja_tokens(parsed))
        elif isinstance(parsed, RegionPhoneticFile):
            errors.extend(_lint_region_phonetic(parsed))
        elif isinstance(parsed, RegionLayerWeightsFile):
            errors.extend(_lint_region_layer_weights(parsed))
        elif isinstance(parsed, RegionDominanceRulesFile):
            errors.extend(_lint_region_dominance_rules(parsed))
        elif isinstance(parsed, RegionGeoSignalRulesFile):
            errors.extend(_lint_region_geo_signal_rules(parsed))
        elif isinstance(parsed, RegionIntentWeightsFile):
            errors.extend(_lint_region_intent_weights(parsed))
        elif isinstance(parsed, RegionGeoFeatureElementsFile):
            errors.extend(_lint_region_geo_feature_elements(parsed))
    return errors
