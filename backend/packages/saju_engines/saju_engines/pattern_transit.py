"""운 적용 구조 상태(F8-P1, 2026-10-17 데굴님 승인) — 원국 구조 배합이 운에서 어떻게 변하는가.

SSOT: `doc/v2_2/PATTERN_TRANSIT_STATES.md` §2. 외부 검토 글 2편(재다신약 운 변화·4조합 운 변화)을
계산 가능한 규칙으로 번역한 층이다.

원칙(불변):
- **성립 ≠ 길흉.** 상태(신규 성립·강화·완화·해소)는 구조 작동의 변화일 뿐 유불리가 아니다.
  `favorability` 를 만들지 않고 점수·용신·신강약에 관여하지 않는다(inert).
- **구조 성립과 현재 작동을 분리한다.** `natal_established` 는 원국 감지(P0 포함)로 고정하고,
  `operating` 은 운 스택(원국+대운 → +세운 → +월운)을 누적 적용한 세력으로 층마다 판정한다.
- **월운 층은 '해소'를 쓰지 않는다**(최대 '완화' = 일시 차단). 해소는 대운·세운 층에서만.
- **변화는 원국 구조를 바탕으로만 진행한다**(2026-10-17 데굴님 검수). 신규 성립은 패턴별
  **원국 전제**(`_natal_prereq`: 신강·격국·과다·파격 파생 전제, 또는 두 다리 중 하나의 원국
  존재)를 통과한 패턴만, 해소는 원국 성립 패턴만. 운만으로 생겼던 상태의 소멸은 줄을 내지 않는다.
- **시주 미상은 계산하지 않는다**(HOUR_UNKNOWN_POLICY §8). 일운은 범위 밖.
- 운 적용 세력은 신강약 재판정이 아니다. 원국 `effective_percent`(지장간·월령·투간·공망 반영)를
  기준으로 운 글자를 **표시 분포와 같은 자리 가중치의 평균**(천간 10·지지 17.5 단위, 원국 합 100)
  으로 더하고, 합반(×0.5)·합거(제거)·합화(化 오행 전환)·충(원국 지지 ×0.7)을 반영해 재정규화한다.
  운 기둥 1개의 단위 무게는 층(대운·세운·월운)에 관계없이 같다 — 층 차이는 '누적 범위'로만 드러난다.
- 임계는 전부 기존 값 재사용: 억부 6종은 P0(`_p0_effective_ok`), T1/T2 10%·20%, 세력 변화 ±5%p,
  T4 수화기제·미제는 원국 감지와 같은 함수(`evaluate_suhwa`: 15%·차 15/30·결핍 9%), T5 金 15%·水<火.
  문구는 사전(`pattern_transit_text.json`) 치환만.

2026-11-13 데굴님 검수("재생관과 재생살이 관과는 무관한 대운에 의해 모두 성립") 교정 — SSOT §6:
- **化 세력은 그룹에만.** 合化로 넘어간 세력은 化 오행의 십성 **그룹** 세력에만 더한다. 정·편을
  반씩 나누면 글자 없는 정관·편관이 생긴다(化神의 음양을 정하는 근거가 없다).
- **신규 성립은 직접 기여가 있을 때만**(`_contributes`). 운 천간·운 지지 본기가 다리를 정·편까지
  맞게 공급하거나, 확정 化·局이 그룹 전체 다리를 공급하거나, 운 글자가 원국의 차단자를 합·충으로
  덜어낸 층에서만 '신규'다. 재정규화·여기 지장간 같은 부수 효과로 임계를 넘은 것은 신규가 아니다.
  한번 선 운 생성 상태는 하위 층에서 조건이 유지되는 동안 이어진다.
- 제살태과: 원국 편관 실재(5%+)가 전제, 편관을 보태는 운에서는 신규 성립하지 않는다.

2026-11-13 (2) 데굴님 검수("식상생재는 일간의 힘이 필요 … 내 경우에는 신약 사주") — SSOT §7:
- 일간이 힘을 쓰는 구조(`DM_SPENDING_IDS`)는 원국이 신약·태신약이면 운에서 **신규 성립하지 않는다**
  (그 운은 재다신약·설기태과·관다신약 줄이 설명한다).
- 신약·태신약 원국에서 비겁·인성 글자가 합·충으로 덜어진 것은 생극·제어 구조의 '차단자를 덜어냄'
  기여가 아니다(일간 받침이 빠진 것). 억부·수화는 대상이 아니다(일간 쪽 손실이 곧 그 구조의 재료).
- 신약·태신약 원국에 성립한 일간이 힘을 쓰는 구조는, 비겁·인성만 오는 층(幫身 운)에서 해소·완화를
  내지 않고 표지 `supported` 를 단다("身輕則喜幫身").

2026-11-13 (3) 같은 계열 추가 교정(데굴님 "제안대로 진행 … C 는 신강계에서 미성립") — SSOT §8:
- **원국에서 이미 조건을 채운 구조는 신규가 아니다.** 운 모델 기준으로 원국 세력만으로 조건이
  충족되는데 원국 감지기가 성립으로 보지 않은 구조는, 운 글자가 스쳐도 '신규 성립'으로 내지 않는다.
- 신왕 전제 구조(`STRONG_PREMISE_IDS`: 군겁쟁재·비겁탈재·관살제겁)는 신약·태신약 원국에서
  운 신규가 없다.
- 같은 작용을 두 이름으로 부르지 않는다(`YIELDS_TO`): 득비이재가 서면 군겁쟁재·비겁탈재를,
  재자약살이 서면 재생살을, 인다용재가 서면 재극인·탐재괴인을 그 층에서 끈다.
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from saju_manse_analysis._chart import DIST_BRANCH_WEIGHT, DIST_STEM_WEIGHT
from saju_manse_analysis.distribution.ten_god_distribution import GROUPS as _TG_GROUPS

from saju_shared_types.constants import (
    BRANCH_CLASHES,
    CONTROLS,
    GENERATES,
    STEM_ELEMENT,
    group_elements,
    hidden_stems_for,
    season_state,
    ten_god,
)
from saju_shared_types.enums import Branch, Element, Stem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.relation_semantics import (
    BindingState,
    RelationSemantics,
    TransformationState,
)
from saju_shared_types.structure_patterns import (
    DetectedPattern,
    PatternState,
    PatternTimeline,
    PatternTimelineCell,
    PatternTimelineRow,
    PatternTransitStatus,
    PatternTransitType,
)

from . import period_v2_config
from .pattern_conditions import (
    DM_SPENDING_IDS,
    FRAIL_BANDS,
    SELF_SIDE_GROUPS,
    STRONG_PREMISE_IDS,
    SUHWA_DEFICIENT,
    T1_PATHS,
    T2_CONTROLS,
    WEAK_KILLING,
    YIELDS_TO,
    ConditionInput,
    ContributionSpec,
    contribution_spec,
    dm_overfed_by_seal,
    evaluate_condition,
    evaluate_suhwa,
    full_group_of,
)
from .relation_semantics import collect_luck_relation_semantics
from .structure_patterns import (
    _P0_MAIN_GROUP,
    _STRONG_BANDS,
    _p0_effective_ok,
    load_structure_patterns,
)

#: 층 이름(스택 순서). 일운은 범위 밖(T2 플래그만 — SSOT §0).
LAYERS: tuple[str, ...] = ("daewoon", "year", "month")
WEAK_BANDS_FOR_TEST = frozenset({"신약", "태신약", "중화신약"})

# ── 임계(전부 기존 값 재사용) ───────────────────────────────────────────────
_MIN_PRESENCE = 10.0  # T1 경로 양단 최소 세력(%) — 구조 패턴 사전 '존재' 임계와 동일
_MIN_CONTROLLED = 20.0  # T2 피제어자 최소 세력(%)
_DELTA = 5.0  # 강화·완화 판정 세력 변화(%p)
_BALANCE_LO = 8.0  # T4 조후 need/lack 임계·수화 신규 전제(%)
_BALANCE_RATIO = 2.0  # 역전 플래그 비율(일간 측 ≥ 압력×2)
_T5_STRENGTH = 15.0  # T5 제련 대상 오행 최소 세력(%)
#: 재다신약 감당 능력에서 인성을 제외하는 재극인 비율 — 용신 모듈 `_jaeda_sinyak`(재 > 인×3) 재사용.
_JAEDA_RESOURCE_RATIO = 3.0
#: 감당 능력 모델을 쓰는 억부 패턴(압력 그룹 > 일간 측 유효 세력일 때만 '작동'). 인다신약·군겁쟁재·
#: 비겁탈재는 '과다 자체'가 구조라 비율 규칙(P0) 그대로.
_T3_CAPACITY: dict[str, str] = {
    "JAEDA_SINYAK": "wealth", "GWANDA_SINYAK": "officer", "SEOLGI_TAEGWA": "output",
}
_LUCK_STEM_UNITS = sum(DIST_STEM_WEIGHT.values()) / len(DIST_STEM_WEIGHT)  # 10
_LUCK_BRANCH_UNITS = sum(DIST_BRANCH_WEIGHT.values()) / len(DIST_BRANCH_WEIGHT)  # 17.5
#: 운 기둥 하나(천간 + 지지)의 기준 단위 — 원국 합 100 기준 27.5. 층별 배수가 여기에 곱해진다.
LUCK_PILLAR_UNITS = _LUCK_STEM_UNITS + _LUCK_BRANCH_UNITS
#: 층별 배수 묶음(2027-01-01 데굴님 결정 — 본 무게는 balance).
#: balance = 원국 67 : 대운 15 : 세운 10 : 월운 6 — 원국 합 100 기준 대운 22.4 · 세운 14.9 ·
#: 월운 9.0 단위. equal = 종전(층과 무관하게 27.5 단위, `SAJU_TRANSIT_LAYER_WEIGHT_MODE=equal`).
LAYER_WEIGHT_SETS: dict[str, dict[str, float]] = {
    "equal": {"daewoon": 1.0, "year": 1.0, "month": 1.0},
    "balance": {
        "daewoon": 15 / 67 * 100 / LUCK_PILLAR_UNITS,
        "year": 10 / 67 * 100 / LUCK_PILLAR_UNITS,
        "month": 6 / 67 * 100 / LUCK_PILLAR_UNITS,
    },
}


def default_layer_weights() -> Mapping[str, float]:
    """본 무게 — 설정(`period_v2_config.TRANSIT_LAYER_WEIGHT_MODE`)이 고른 층별 배수.

    모르는 이름이면 balance 로 본다(설정 오타가 종전 무게로 조용히 돌아가지 않게).
    """
    return LAYER_WEIGHT_SETS.get(
        period_v2_config.TRANSIT_LAYER_WEIGHT_MODE, LAYER_WEIGHT_SETS["balance"],
    )
_BOUND_FACTOR = 0.5
_CLASH_FACTOR = 0.7

#: 십성 그룹을 극하는 그룹(비겁剋재·재剋인·인剋식상·식상剋관·관剋비겁).
_CONTROLLER_OF: dict[str, str] = {
    "wealth": "peer",
    "resource": "wealth",
    "output": "resource",
    "officer": "output",
    "peer": "officer",
}
_GROUP_OF: dict[str, str] = {tg: g for g, members in _TG_GROUPS.items() for tg in members}
_PEER = list(_TG_GROUPS["peer"])
_RESOURCE = list(_TG_GROUPS["resource"])
_OUTPUT = list(_TG_GROUPS["output"])
_WEALTH = list(_TG_GROUPS["wealth"])
_OFFICER = list(_TG_GROUPS["officer"])

# ── 패턴 카탈로그(판정 유형별 역할) — 사전 family 와 1:1 ─────────────────────
#: T1 생극 경로·T2 제어 배합의 역할 표는 성립 조건 SSOT(pattern_conditions)에서 가져온다.
_T1_PATHS: dict[str, tuple[list[str], list[str], str | None]] = {
    pid: (a, b, None) for pid, (a, b, _gate) in T1_PATHS.items()
}
_T2_CONTROLS: dict[str, tuple[list[str], list[str]]] = dict(T2_CONTROLS)
#: T3 억부 6종(P0 임계 재사용, 신규 성립 허용 — 밴드 조건은 `_p0_effective_ok` 안에 있다).
_T3_P0: tuple[str, ...] = (
    "JAEDA_SINYAK",
    "GWANDA_SINYAK",
    "INDA_SINYAK",
    "SEOLGI_TAEGWA",
    "GUNGEOP_JAENGJAE",
    "BIGEOP_TALJAE",
)
#: T3 변화 전용(원국 성립 고정, 강화·완화만): pid → 압력 지표 계산 키.
#: 'group:<g>' = 그룹 세력, 'element:<E>' = 오행 세력, 'neg_group_sum' = 식재관 합의 음수,
#: 'neg_abs_officer_peer' = 관·비겁 차의 음수.
_T3_DELTA_ONLY: dict[str, str] = {
    "JAEDA_SAENGSAL": "group:wealth",
    "GWANSAL_HONJAP": "group:officer",
    "SINWANG_JAEWANG": "group:wealth",
    "SINWANG_JAEYAK": "group:wealth",
    "INWANG_SINWANG": "group:resource",
    "SINWANG_MUUI": "neg_group_sum",
    "SINSAL_YANGJEONG": "neg_abs_officer_peer",
}
#: 오행 과다 물상 20종: pid → 강한 오행(변화 전용 지표 = 그 오행 세력).
_T3_ELEMENT_OVERLOAD: dict[str, str] = {
    "TODA_GEUMMAE": "土",
    "SUDA_MOKBU": "水",
    "MOKDA_TOBUNG": "木",
    "HWADA_GEUMSAK": "火",
    "GEUMDA_MOKJEOL": "金",
    "TODA_SUTAK": "土",
    "SUDA_HWAMYEOL": "水",
    "MOKDA_HWASIK": "木",
    "HWADA_TOCHO": "火",
    "GEUMDA_SUTAK": "金",
    "MOKDA_SUCHUK": "木",
    "HWADA_MOKBUN": "火",
    "TODA_HWAHOE": "土",
    "GEUMDA_TOBYEON": "金",
    "SUDA_GEUMCHIM": "水",
    "MOKGYEON_GEUMGYEOL": "木",
    "TOJUNG_MOKJEOL": "土",
    "SUDA_TORYU": "水",
    "HWAYEOM_SUYEOL": "火",
    "GEUMDA_HWASIK": "金",
}
#: T4 오행 균형·조후: pid → 모드.
#: 'balance'(水火 균형) / 'imbalance' / ('need', 오행) / ('lack', 오행).
_T4_RULES: dict[str, tuple[str, str]] = {
    "SUHWA_GIJE": ("balance", "水火"),
    "SUHWA_MIJE": ("imbalance", "水火"),
    "HANMOK_HYANGYANG": ("need", "火"),
    "GEUMHAN_SURAENG": ("lack", "火"),
    "HWAYEOM_TOJO": ("lack", "水"),
    "CHEONHAN_JIDONG": ("lack", "火"),
}
#: T4 중 운에서 신규 성립을 허용하는 것(계절 조건이 원국 고정인 조후 4종은 제외).
_T4_NEW_ALLOWED = frozenset({"SUHWA_GIJE", "SUHWA_MIJE"})
#: T5 천간 배합: pid → 조건 평가 함수 키(아래 `_t5_conditions`).
_T5_IDS: tuple[str, ...] = (
    "JEONGHWA_YEONGEUM",
    "BYEOKGAP_INJEONG",
    "DEUNGRA_GYEGAP",
    "BYEONGHWA_TALGWANG",
    "GAPMOK_SOTO",
    "MUTO_JESU",
    "SUTANG_GIHO",
    "HWACHI_SEUNGRYONG",
)
#: T5 중 '과다' 전제(원국 excessive 고정)라 변화 전용으로 보는 것.
_T5_DELTA_ONLY: dict[str, str] = {"SUTANG_GIHO": "水", "HWACHI_SEUNGRYONG": "火"}

_TYPE_OF: dict[str, PatternTransitType] = {}
for _pid in _T1_PATHS:
    _TYPE_OF[_pid] = "T1"
for _pid in _T2_CONTROLS:
    _TYPE_OF[_pid] = "T2"
for _pid in ("SALJUNG_JEGYEONG", "JESAL_TAEGWA", "GWANSAL_MUJE"):
    _TYPE_OF[_pid] = "T2"
for _pid in (*_T3_P0, *_T3_DELTA_ONLY, *_T3_ELEMENT_OVERLOAD):
    _TYPE_OF[_pid] = "T3"
for _pid in _T4_RULES:
    _TYPE_OF[_pid] = "T4"
for _pid in _T5_IDS:
    _TYPE_OF[_pid] = "T5"

#: 표시용 상태 우선순위(신규 > 해소 > 강화 > 완화 > 변동 없음).
_STATUS_RANK: dict[str, int] = {
    "new": 0,
    "resolved": 1,
    "strengthened": 2,
    "weakened": 3,
    "unchanged": 4,
}


def transit_type_of(pattern_id: str) -> PatternTransitType | None:
    """패턴 ID 의 판정 유형(T1~T5). 범위 밖(격국·합충·내부 신호 등)이면 None."""
    return _TYPE_OF.get(pattern_id)


# ── 운 적용 세력 ────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class LuckGlyph:
    """운 스택의 글자 1개."""

    layer: str
    stem: str
    branch: str


@dataclass
class AdjustedStrength:
    """운 적용 세력 — 원국 `effective_percent` 기준, 합 100 으로 재정규화."""

    ten_gods: dict[str, float]
    groups: dict[str, float]
    elements: dict[str, float]
    damaged_groups: set[str] = field(default_factory=set)
    rooted_elements: set[str] = field(default_factory=set)
    stems: set[str] = field(default_factory=set)  # 원국 천간(일간 포함) + 운 천간
    branches: set[str] = field(default_factory=set)  # 원국 지지 + 운 지지
    element_of_group: dict[str, str] = field(default_factory=dict)  # 그룹 → 오행(한자)
    #: 化 세력(그룹별, %). `groups` 에는 들어 있고 `ten_gods` 에는 없다(정·편 미배분).
    transformed_groups: dict[str, float] = field(default_factory=dict)
    #: 원국 글자가 합·충·化로 잃은 단위(그룹별) — 층 간 차이로 '차단자를 덜어냄'을 판정한다.
    natal_lost: dict[str, float] = field(default_factory=dict)
    #: 운 글자별 직접 공급(스택 순서): (십성 집합 — 천간·지지 본기, 化 그룹 집합).
    #: 化 그룹은 구조 기여가 인정되는 化(지지 合化·局, 천간은 진합화)만 담는다(2026-11-21).
    luck_supply: list[tuple[frozenset[str], frozenset[str]]] = field(default_factory=list)
    #: 작용 중인 원국 글자(천간·지지 본기): (글자, 주 십성). 합거·化로 빠진 글자는 없다.
    natal_main: list[tuple[str, frozenset[str]]] = field(default_factory=list)
    #: 운 층별 작용 중인 글자(스택 순서): [(글자, 주 십성), …]. 化한 글자는 없다.
    luck_glyphs: list[list[tuple[str, frozenset[str]]]] = field(default_factory=list)
    #: 구조 기여가 인정되는 化의 표기(그룹별) — '丁壬合 化木'. 진합화가 아닌 천간 합화는 없다.
    hwa_labels: dict[str, list[str]] = field(default_factory=dict)

    def group(self, tgs: Sequence[str]) -> float:
        """십성 목록의 세력 합(%). 그룹 전체 목록이면 化 세력을 포함한 그룹 세력."""
        grp = full_group_of(tgs)
        if grp is not None and grp in self.groups:
            return float(self.groups[grp])
        return float(sum(self.ten_gods.get(t, 0.0) for t in tgs))

    def group_element(self, grp: str) -> str:
        """그룹의 오행(한자)."""
        return self.element_of_group.get(grp, "")


@dataclass
class _Glyph:
    key: tuple[str, str, str]  # (kind, position, char)
    contrib: dict[str, float]  # 십성 → 단위
    main_tgs: set[str]  # 손상 판정에 쓰는 주 십성(천간/본기)
    factor: float = 1.0
    transform_to: str | None = None  # 化 오행(한자)
    #: 이 글자의 化가 구조 기여로 인정되는가 — 천간 합화는 진합화일 때만(`_true_stem_transform`).
    transform_true: bool = True
    #: 운 글자가 이 원국 글자를 묶거나 옮기거나 깎는 양에 곱하는 몫(0~1) — 걸린 운 글자의 층 배수
    #: 가운데 가장 큰 값(`_assign_bind_shares`). 1.0 이면 규칙대로 통째.
    bind_share: float = 1.0


def _natal_glyphs(result: ManseV2Result) -> list[_Glyph]:
    pillars = result.pillars
    assert pillars is not None
    dm = Stem(pillars.day.stem)
    out: list[_Glyph] = []
    for pos in ("year", "month", "hour"):
        p = getattr(pillars, pos)
        if p is None:
            continue
        tg = str(ten_god(dm, Stem(p.stem)))
        out.append(_Glyph(("stem", pos, p.stem), {tg: float(DIST_STEM_WEIGHT[pos])}, {tg}))
    for pos in ("year", "month", "day", "hour"):
        p = getattr(pillars, pos)
        if p is None:
            continue
        contrib: dict[str, float] = {}
        main: set[str] = set()
        for hs, kind, budget in hidden_stems_for(Branch(p.branch)):
            tg = str(ten_god(dm, hs))
            contrib[tg] = contrib.get(tg, 0.0) + DIST_BRANCH_WEIGHT[pos] * budget
            if kind.value == "main":
                main.add(tg)
        out.append(_Glyph(("branch", pos, p.branch), contrib, main))
    return out


def _luck_glyphs(
    dm: Stem, stack: Sequence[LuckGlyph], layer_weights: Mapping[str, float] | None = None,
) -> list[_Glyph]:
    """운 스택의 글자별 단위 — 층별 배수(`layer_weights`, 없으면 본 무게)를 그 층 단위에 곱한다."""
    weights = default_layer_weights() if layer_weights is None else layer_weights
    out: list[_Glyph] = []
    for g in stack:
        w = float(weights.get(g.layer, 1.0))
        tg = str(ten_god(dm, Stem(g.stem)))
        out.append(_Glyph(("stem", "luck", g.stem), {tg: _LUCK_STEM_UNITS * w}, {tg}))
        contrib: dict[str, float] = {}
        main: set[str] = set()
        for hs, kind, budget in hidden_stems_for(Branch(g.branch)):
            t = str(ten_god(dm, hs))
            contrib[t] = contrib.get(t, 0.0) + _LUCK_BRANCH_UNITS * w * budget
            if kind.value == "main":
                main.add(t)
        out.append(_Glyph(("branch", "luck", g.branch), contrib, main))
    return out


# ── 진합화(眞合化) — 천간 합화의 구조 기여 전제(2026-11-21 데굴님 제공 조건) ─────────────
# 실답 결함: 己 일간 명식(庚申 丁亥 己亥 己巳)에서 壬辰 대운의 壬이 월간 丁과 합화해 木(관성)
# 세력이 생기자, 관성 글자가 하나도 없는 달(丙申·庚子·辛丑월 — 인성·식상·재성 운)에 '재관인상생
# 신규 성립'이 떴다. 천간이 합했다고 모두 化하여 구조에 기여하는 것은 아니다 — 아래 조건을 채운
# 진합화만 다리 공급·직접 기여로 인정한다. 세력 계산(化 세력의 그룹 편입)은 그대로 둔다.
#   ① 득령: 化 오행이 월지에서 旺·相.
#   ② 인접: 운 천간 + 원국 천간의 합(데굴님 결정 — 운 글자끼리의 합화는 원국 글자가 변한 것이
#      아니라 구조 기여로 보지 않는다).
#   ③ 방해 세력 없음 — 방해 = 化 오행을 극하는 오행이 다음 중 하나:
#      (1) 월지 장악(월령 旺·相) (2) 천간에 드러나고(투간) 지지에 뿌리를 둠(통근)
#      (3) 합하는 원국 천간 바로 옆 자리에 있음, 또는 월지가 옆 지지·운 지지와 충
#      (4) 원국 여덟 글자에서 化 오행을 극·설하는 글자가 돕는 글자(같은 오행·생하는 오행)보다
#          압도적으로 많음.
_PILLAR_ORDER: tuple[str, ...] = ("year", "month", "day", "hour")
#: ③-(4) '압도적으로 많다'의 기준 — 극·설 글자 수가 돕는 글자 수의 이 배수 이상이고 이 개수 이상
#: 많을 때. 데굴님 제공 문구에 수치가 없어 둔 값이다(바꾸려면 이 두 상수만).
_HWA_MAJORITY_RATIO = 2
_HWA_MAJORITY_GAP = 2


def _branch_main_element(branch: str) -> Element:
    """지지 본기의 오행."""
    main = next(hs for hs, kind, _w in hidden_stems_for(Branch(branch)) if kind.value == "main")
    return STEM_ELEMENT[main]


def _hwa_obstructed(
    target: Element, natal_pos: str, luck_char: str,
    result: ManseV2Result, stack: Sequence[LuckGlyph],
) -> bool:
    """化 오행(target)을 극하는 세력이 합화를 방해하는가(진합화 조건 ③).

    Args:
        target: 化 오행.
        natal_pos: 합하는 원국 천간의 자리('year'|'month'|'day'|'hour').
        luck_char: 합하는 운 천간 글자.
        result: 만세 결과(원국 4주).
        stack: 이 층까지의 운 글자.
    """
    pillars = result.pillars
    assert pillars is not None
    killer = next(k for k, v in CONTROLS.items() if v == target)
    present = [
        (pos, getattr(pillars, pos)) for pos in _PILLAR_ORDER
        if getattr(pillars, pos) is not None
    ]
    month_branch = Branch(pillars.month.branch)
    # (1) 월지 장악
    if season_state(killer, month_branch) in ("wang", "xiang"):
        return True
    # (2) 투간 + 통근 — 합 당사자 두 글자는 뺀다(甲己合土의 甲처럼 당사자가 극 오행일 수 있다).
    natal_stems = [(pos, Stem(pl.stem)) for pos, pl in present if pos != natal_pos]
    luck_stems = [Stem(g.stem) for g in stack]
    if Stem(luck_char) in luck_stems:
        luck_stems.remove(Stem(luck_char))
    revealed = any(STEM_ELEMENT[st] == killer for _p, st in natal_stems) or any(
        STEM_ELEMENT[st] == killer for st in luck_stems
    )
    branches = [pl.branch for _p, pl in present] + [g.branch for g in stack]
    rooted = any(
        STEM_ELEMENT[hs] == killer for b in branches for hs, _k, _w in hidden_stems_for(Branch(b))
    )
    if revealed and rooted:
        return True
    # (3) 합하는 원국 천간 바로 옆의 극 글자 / 월지 충(옆 지지·운 지지)
    if natal_pos in _PILLAR_ORDER:
        i = _PILLAR_ORDER.index(natal_pos)
        for pos, st in natal_stems:
            if abs(_PILLAR_ORDER.index(pos) - i) == 1 and STEM_ELEMENT[st] == killer:
                return True
    beside_month = [pl.branch for pos, pl in present if pos in ("year", "day")]
    if any(
        frozenset({month_branch, Branch(b)}) in BRANCH_CLASHES
        for b in (*beside_month, *(g.branch for g in stack))
    ):
        return True
    # (4) 글자 수 우세 — 원국 여덟 글자(지지는 본기). 합하는 원국 천간은 化 오행 편으로 센다.
    drained = GENERATES[target]  # 化 오행이 생하는 오행(설기)
    helpers, opposers = 1, 0
    elements = [STEM_ELEMENT[st] for _p, st in natal_stems] + [
        _branch_main_element(pl.branch) for _p, pl in present
    ]
    for el in elements:
        if el == target or GENERATES[el] == target:
            helpers += 1
        elif el in (killer, drained):
            opposers += 1
    return (
        opposers >= helpers * _HWA_MAJORITY_RATIO and opposers - helpers >= _HWA_MAJORITY_GAP
    )


def _true_stem_transform(
    sem: RelationSemantics, result: ManseV2Result, stack: Sequence[LuckGlyph]
) -> bool:
    """천간 합화 1건이 진합화인가 — 운+원국 합 ∧ 化 오행 득령 ∧ 방해 세력 없음."""
    pillars = result.pillars
    if pillars is None or not sem.transform_element:
        return False
    natal_occ = [o for o in sem.occurrences if o.position != "luck"]
    luck_occ = [o for o in sem.occurrences if o.position == "luck"]
    if len(natal_occ) != 1 or len(luck_occ) != 1:
        return False  # 운 글자끼리의 합화(또는 자리 정보 없음)
    target = Element(sem.transform_element)
    if season_state(target, Branch(pillars.month.branch)) not in ("wang", "xiang"):
        return False
    return not _hwa_obstructed(
        target, natal_occ[0].position, luck_occ[0].char, result, stack
    )


def _assign_bind_shares(
    natal: list[_Glyph],
    luck: list[_Glyph],
    stack: Sequence[LuckGlyph],
    sems: Sequence[RelationSemantics],
    layer_weights: Mapping[str, float] | None,
) -> None:
    """운 글자에 걸린 원국 글자마다 잃는 양의 몫(`bind_share`)을 매긴다.

    몫 = 그 원국 글자에 걸린 운 글자(합 상대·충 상대)의 층 배수 가운데 가장 큰 값(1.0 상한).
    운 글자 하나의 단위는 층에 따라 줄어드는데(`_luck_glyphs`), 그 글자가 원국 글자를 묶거나 옮기는
    양은 줄지 않아 월운 글자 하나가 원국 월지를 통째로 지우던 것을 같은 배수로 맞춘다. 글자의
    factor·transform(= '작용 중' 판정의 재료)은 건드리지 않는다.

    Args:
        natal: 원국 글자(factor·transform 이 이미 매겨진 상태).
        luck: 운 글자 — `stack` 순서대로 (천간, 지지) 쌍.
        stack: 운 글자의 층 정보.
        sems: 이 스택의 운 합 의미화 결과.
        layer_weights: 층 이름 → 배수. 없으면 본 무게.
    """
    weights = default_layer_weights() if layer_weights is None else layer_weights
    weight_of: dict[int, float] = {}
    for i, lg in enumerate(stack):
        w = float(weights.get(lg.layer, 1.0))
        weight_of[id(luck[2 * i])] = w
        weight_of[id(luck[2 * i + 1])] = w
    luck_by_key: dict[tuple[str, str, str], list[_Glyph]] = {}
    for g in luck:
        luck_by_key.setdefault(g.key, []).append(g)
    natal_by_key: dict[tuple[str, str, str], list[_Glyph]] = {}
    for g in natal:
        natal_by_key.setdefault(g.key, []).append(g)
    partner_weight: dict[int, float] = {}

    def _note(target: _Glyph, partners: Sequence[_Glyph]) -> None:
        for p in partners:
            w = weight_of.get(id(p), 1.0)
            if w > partner_weight.get(id(target), 0.0):
                partner_weight[id(target)] = w

    for sem in sems:
        kind = "stem" if sem.kind == "stem_combination" else "branch"
        partners = [
            lg for occ in sem.occurrences if occ.position == "luck"
            for lg in luck_by_key.get((kind, "luck", occ.char), [])
        ]
        for occ in sem.occurrences:
            if occ.position == "luck":
                continue
            for g in natal_by_key.get((kind, occ.position, occ.char), []):
                _note(g, partners)
    luck_branch_glyphs = [g for g in luck if g.key[0] == "branch"]
    for g in natal:
        if g.key[0] != "branch":
            continue
        b = Branch(g.key[2])
        _note(g, [
            lg for lg in luck_branch_glyphs
            if frozenset({b, Branch(lg.key[2])}) in BRANCH_CLASHES
        ])
    for g in natal:
        if g.factor >= 1.0 and g.transform_to is None:
            continue
        heaviest = partner_weight.get(id(g))
        if heaviest is not None:
            g.bind_share = min(1.0, heaviest)


def _apply_relation_modifiers(
    result: ManseV2Result,
    natal: list[_Glyph],
    luck: list[_Glyph],
    stack: Sequence[LuckGlyph],
    layer_weights: Mapping[str, float] | None = None,
) -> dict[str, list[str]]:
    """합반·합거·합화·충을 글자 factor/transform 으로 옮긴다.

    기존 운 합 의미화 결과를 읽기만 한다(재판정 없음). 원국 글자가 잃는 양의 몫(`bind_share`)도
    여기서 매긴다(`period_v2_config.TRANSIT_BIND_LAYER_WEIGHT`, `layer_weights` 없으면 본 무게).

    Returns:
        구조 기여가 인정되는 化의 표기(化 오행 → ['丁壬合 化木', …]). 진합화가 아닌 천간 합화는
        세력에는 그대로 반영되지만 여기에 들지 않고 글자의 `transform_true` 가 False 가 된다.
    """
    labels: dict[str, list[str]] = {}
    if not stack:
        return labels
    sems = collect_luck_relation_semantics(
        result,
        luck_stems=[g.stem for g in stack],
        luck_branches=[g.branch for g in stack],
    )
    by_key: dict[tuple[str, str, str], list[_Glyph]] = {}
    for g in (*natal, *luck):
        by_key.setdefault(g.key, []).append(g)
    for sem in sems:
        kind = "stem" if sem.kind == "stem_combination" else "branch"
        # 지지 合化·局은 글자가 그 오행으로 바뀐 것이라 그대로 인정, 천간 합화는 진합화만.
        true_hwa = kind == "branch" or _true_stem_transform(sem, result, stack)
        for occ in sem.occurrences:
            for g in by_key.get((kind, occ.position, occ.char), []):
                if sem.binding_state == BindingState.BOUND:
                    g.factor = min(g.factor, _BOUND_FACTOR)
                elif sem.binding_state == BindingState.REMOVED and occ.position != "luck":
                    g.factor = 0.0  # 합거 — 운이 원국 글자를 끌어가 작용 제거
                if (
                    sem.transformation_state == TransformationState.TRANSFORMED
                    and sem.transform_element
                ):
                    g.transform_to = sem.transform_element
                    g.transform_true = true_hwa
        if (
            true_hwa and sem.transformation_state == TransformationState.TRANSFORMED
            and sem.transform_element
        ):
            label = f"{sem.relation_label} 化{sem.transform_element}"
            bucket = labels.setdefault(sem.transform_element, [])
            if label not in bucket:
                bucket.append(label)
    luck_branches = {Branch(g.branch) for g in stack}
    for g in natal:
        if g.key[0] != "branch":
            continue
        b = Branch(g.key[2])
        if any(frozenset({b, lb}) in BRANCH_CLASHES for lb in luck_branches):
            g.factor = min(g.factor, _CLASH_FACTOR)
    if period_v2_config.TRANSIT_BIND_LAYER_WEIGHT:
        _assign_bind_shares(natal, luck, stack, sems, layer_weights)
    return labels


def compute_adjusted_strength(
    result: ManseV2Result,
    stack: Sequence[LuckGlyph],
    *,
    layer_weights: Mapping[str, float] | None = None,
) -> AdjustedStrength:
    """원국 effective_percent 에 운 스택을 더하고 합·충 보정 후 재정규화한 세력.

    Args:
        result: 만세 결과(pillars·force_analysis 필수, 시주 있음).
        stack: 운 글자(대운→세운→월운 순 누적). 비어 있으면 원국 세력 그대로.
        layer_weights: 층 이름('daewoon'·'year'·'month') → 운 글자 단위와, 그 글자가 원국 글자를
            묶거나 옮기거나 깎는 양에 곱하는 배수. 없으면 본 무게(`default_layer_weights`) —
            구조 상태 판정이 쓰는 값이다. 값을 직접 넘기는 곳은 층별 무게를 나란히 재는 운 시점
            균형 기록(`fortune_balance_shadow`)뿐이다(2027-01-01).

    Returns:
        십성·그룹·오행 세력(%)과 손상 그룹·통근 오행·출현 천간/지지.
    """
    pillars = result.pillars
    force = result.force_analysis
    assert pillars is not None and force is not None
    dm = Stem(pillars.day.stem)
    base = {tg: float(v) for tg, v in (force.ten_gods.effective_percent or {}).items()}
    natal = _natal_glyphs(result)
    luck = _luck_glyphs(dm, stack, layer_weights)
    hwa_by_element = _apply_relation_modifiers(result, natal, luck, stack, layer_weights)

    ge = group_elements(STEM_ELEMENT[dm])
    el_of_group = {g: str(e) for g, e in ge.items()}
    group_of_el = {v: k for k, v in el_of_group.items()}
    tg_units: dict[str, float] = {}
    for g in natal:
        for tg, u in g.contrib.items():
            tg_units[tg] = tg_units.get(tg, 0.0) + u
    adj = dict(base)
    # 손상 집계는 그룹 단위다: 손상된 글자의 단위가 그 그룹 원국 단위의 절반 이상일 때만
    # '손상 그룹'.
    # 충 하나가 글자 하나를 깎았다고 그 그룹의 모든 경로를 끄면 과잉이다(2026-10-17 실측: 丑未충 →
    # 재성 경로 6종 일괄 해소). 글자 단위 감산 자체는 세력에 이미 반영된다.
    group_units: dict[str, float] = {}
    damaged_units: dict[str, float] = {}
    for g in natal:
        for t in g.main_tgs:
            grp = _GROUP_OF.get(t)
            if grp is not None:
                group_units[grp] = group_units.get(grp, 0.0) + sum(g.contrib.values())
    damaged: set[str] = set()

    # 化 세력은 그룹 단위로만 쌓는다(2026-11-13). 종전에는 化 오행 그룹의 正·偏에 반씩 나눠
    # 글자 없는 십성(예: 丁壬化木 → 편관)이 생겼고, 재생관·재생살이 함께 '신규 성립'했다.
    group_extra: dict[str, float] = {}

    def _add_transformed(amount: float, element: str) -> None:
        grp = group_of_el.get(element)
        if grp is None or amount <= 0:
            return
        group_extra[grp] = group_extra.get(grp, 0.0) + amount

    for g in natal:
        if g.factor >= 1.0 and g.transform_to is None:
            continue
        for tg, u in g.contrib.items():
            share = u / tg_units[tg] if tg_units.get(tg) else 0.0
            amount = base.get(tg, 0.0) * share * g.bind_share
            if g.transform_to is not None:
                adj[tg] = adj.get(tg, 0.0) - amount
                _add_transformed(amount * g.factor, g.transform_to)
            else:
                adj[tg] = adj.get(tg, 0.0) - amount * (1.0 - g.factor)
        # 손상 = 묶임·제거·충, 또는 다른 그룹 오행으로의 合化. 자기 그룹과 같은 오행으로 化하는 것
        # (예: 庚일간 亥卯未 木局 → 재성 그대로)은 강화이지 손상이 아니다.
        for t in g.main_tgs:
            grp = _GROUP_OF.get(t)
            if grp is None:
                continue
            same_el = g.transform_to is not None and group_of_el.get(g.transform_to) == grp
            if g.transform_to is not None and not same_el:
                lost = sum(g.contrib.values()) * g.bind_share
            elif g.factor < 1.0:
                lost = sum(g.contrib.values()) * (1.0 - g.factor) * g.bind_share
            else:
                continue
            damaged_units[grp] = damaged_units.get(grp, 0.0) + lost
    for grp, total_u in group_units.items():
        if total_u > 0 and damaged_units.get(grp, 0.0) >= 0.5 * total_u:
            damaged.add(grp)
    for g in luck:
        for tg, u in g.contrib.items():
            if g.transform_to is not None:
                _add_transformed(u * g.factor, g.transform_to)
            else:
                adj[tg] = adj.get(tg, 0.0) + u * g.factor
    total = (sum(max(v, 0.0) for v in adj.values()) + sum(group_extra.values())) or 1.0
    ten_gods = {tg: round(max(v, 0.0) / total * 100.0, 3) for tg, v in adj.items()}
    transformed = {grp: round(v / total * 100.0, 3) for grp, v in group_extra.items()}
    groups = {
        grp: round(sum(ten_gods.get(t, 0.0) for t in m) + transformed.get(grp, 0.0), 3)
        for grp, m in _TG_GROUPS.items()
    }
    elements = {el_of_group[grp]: v for grp, v in groups.items()}
    # 운 글자별 직접 공급: 化하지 않은 천간·지지 본기의 십성, 化한 글자는 化 오행 그룹.
    luck_supply: list[tuple[frozenset[str], frozenset[str]]] = []
    luck_glyphs: list[list[tuple[str, frozenset[str]]]] = []
    for i in range(len(stack)):
        tgs: set[str] = set()
        grps: set[str] = set()
        acting: list[tuple[str, frozenset[str]]] = []
        for g in luck[2 * i : 2 * i + 2]:  # (천간, 지지)
            if g.transform_to is not None:
                grp = group_of_el.get(g.transform_to)
                if grp is not None and g.transform_true:
                    grps.add(grp)
            elif g.factor > 0:
                tgs |= g.main_tgs
                acting.append((g.key[2], frozenset(g.main_tgs)))
        luck_supply.append((frozenset(tgs), frozenset(grps)))
        luck_glyphs.append(acting)
    natal_main = [
        (g.key[2], frozenset(g.main_tgs)) for g in natal
        if g.factor > 0 and g.transform_to is None
    ]
    hwa_labels = {
        group_of_el[el]: list(v) for el, v in hwa_by_element.items() if el in group_of_el
    }

    rooted: set[str] = set()
    branches: set[str] = set()
    for pos in ("year", "month", "day", "hour"):
        p = getattr(pillars, pos)
        if p is not None:
            branches.add(p.branch)
    branches |= {g.branch for g in stack}
    for b in branches:
        rooted |= {str(STEM_ELEMENT[hs]) for hs, _k, _w in hidden_stems_for(Branch(b))}
    stems = {pillars.day.stem}
    for pos in ("year", "month", "hour"):
        p = getattr(pillars, pos)
        if p is not None:
            stems.add(p.stem)
    stems |= {g.stem for g in stack}
    return AdjustedStrength(
        ten_gods, groups, elements, damaged, rooted, stems, branches, el_of_group,
        transformed_groups=transformed, natal_lost=dict(damaged_units), luck_supply=luck_supply,
        natal_main=natal_main, luck_glyphs=luck_glyphs, hwa_labels=hwa_labels,
    )


@dataclass(frozen=True)
class GlyphAction:
    """운 스택을 적용한 뒤 글자 하나의 작용 상태 — 합·충 판정을 다른 서술층이 읽는 창구.

    Attributes:
        kind: 'stem' | 'branch'.
        position: 원국 글자는 기둥(year·month·day·hour), 운 글자는 'luck'.
        char: 글자(한자).
        layer: 원국 글자는 'natal', 운 글자는 그 층 이름(daewoon·year·month).
        layer_index: 운 글자의 스택 순번(0부터). 원국 글자는 -1.
        factor: 작용 비율 — 1.0 온전 / 0.7 충 / 0.5 합으로 묶임 / 0.0 합거.
        transformed: 合化로 다른 오행이 되었는가.
    """

    kind: str
    position: str
    char: str
    layer: str
    layer_index: int
    factor: float
    transformed: bool


def glyph_actions(result: ManseV2Result, stack: Sequence[LuckGlyph]) -> list[GlyphAction]:
    """원국 글자(일간 제외)와 운 글자의 작용 상태 목록 — 구조 상태 판정과 같은 합·충 결과다.

    `compute_adjusted_strength` 가 세력을 깎을 때 쓰는 것과 같은 함수(`_apply_relation_modifiers`)
    를 거친 값이라, 구조 상태(완화·해소)와 이 목록을 읽는 서술층(글자 물상의 운 적용)이 서로 다른
    합·충 판정을 하지 않는다(재판정 없음).

    Args:
        result: 만세 결과(pillars 필수).
        stack: 운 글자(대운→세운→월운 순 누적). 비어 있으면 원국 글자만(전부 온전).

    Returns:
        원국 천간(연·월·시) → 원국 지지(연·월·일·시) → 운 글자(층마다 천간·지지) 순.
    """
    pillars = result.pillars
    assert pillars is not None
    natal = _natal_glyphs(result)
    luck = _luck_glyphs(Stem(pillars.day.stem), stack)
    _apply_relation_modifiers(result, natal, luck, stack)
    out = [
        GlyphAction(g.key[0], g.key[1], g.key[2], "natal", -1, g.factor, g.transform_to is not None)
        for g in natal
    ]
    for i, g in enumerate(luck):
        out.append(GlyphAction(
            g.key[0], g.key[1], g.key[2], stack[i // 2].layer, i // 2, g.factor,
            g.transform_to is not None,
        ))
    return out


# ── 유형별 작동 판정 ────────────────────────────────────────────────────────


@dataclass
class _Eval:
    operating: bool
    metric: float
    evidence: list[str]
    flags: list[str]


def _cond_input(s: AdjustedStrength, band: str) -> ConditionInput:
    """운 적용 세력 → 성립 조건 입력(원국 밴드 고정)."""
    return ConditionInput(
        groups=s.groups, ten_gods=s.ten_gods, band=band,
        element_of_group=s.element_of_group, damaged_groups=s.damaged_groups,
        rooted_elements=s.rooted_elements,
    )


def _eval_t1(pid: str, s: AdjustedStrength, band: str) -> _Eval:
    """T1 생극 경로 — 성립 조건 SSOT 위임(원국 감지와 같은 함수)."""
    r = evaluate_condition(pid, _cond_input(s, band))
    assert r is not None
    return _Eval(r.ok, r.metric, list(r.evidence), list(r.flags))


def _eval_t2(pid: str, s: AdjustedStrength, band: str) -> _Eval:
    """T2 제어·배합 — 성립 조건 SSOT 위임."""
    r = evaluate_condition(pid, _cond_input(s, band))
    assert r is not None
    return _Eval(r.ok, r.metric, list(r.evidence), list(r.flags))


def _group_element_rooted(s: AdjustedStrength, grp: str) -> bool:
    """그룹 오행이 원국·운 지지 지장간에 통근(유근)하는가."""
    return s.group_element(grp) in s.rooted_elements


def _eval_t3(pid: str, s: AdjustedStrength, band: str, natal_established: bool) -> _Eval:
    if pid in _T3_CAPACITY:
        # 감당 능력 모델(2026-10-17): 재성 개수가 그대로여도 일간 측이 충분히 강해지면
        # '일시적 해소'.
        # 작동 = 기존 비율 임계(P0, 원국 밴드) ∧ 압력 > 일간 측 유효 세력(비겁+인성). 재다신약은
        # 재 > 인×3 이면 인성이 재에 깨져(재극인) 감당에 못 쓴다 — 용신 모듈 규칙 재사용.
        main = _T3_CAPACITY[pid]
        pressure = s.groups[main]
        peer, resource = s.groups["peer"], s.groups["resource"]
        resource_broken = pid == "JAEDA_SINYAK" and pressure > resource * _JAEDA_RESOURCE_RATIO
        capacity = peer + (0.0 if resource_broken else resource)
        ok = _p0_effective_ok(pid, s.groups, band) and pressure > capacity
        flags: list[str] = []
        if natal_established and not ok and capacity >= pressure * _BALANCE_RATIO:
            flags.append("reversal")  # 역전 — 해소를 넘어 일간 쪽이 과해짐(반대 불균형 가능)
        ev = [
            f"{main} {pressure:.0f}%·일간측 {capacity:.0f}%"
            + ("(인성 제외·재극인)" if resource_broken else "") + f"·{band}"
        ]
        return _Eval(ok, pressure - capacity, ev, flags)
    if pid in _T3_P0:
        ok = _p0_effective_ok(pid, s.groups, band)
        main = {"INDA_SINYAK": "resource", "GUNGEOP_JAENGJAE": "peer", "BIGEOP_TALJAE": "peer"}[pid]
        self_side = s.groups["peer"] + s.groups["resource"]
        ev = [f"{main} {s.groups[main]:.0f}%·일간측 {self_side:.0f}%·{band}"]
        return _Eval(ok, s.groups[main], ev, [])
    if pid in _T3_ELEMENT_OVERLOAD:
        el = _T3_ELEMENT_OVERLOAD[pid]
        return _Eval(
            natal_established, s.elements.get(el, 0.0), [f"{el} {s.elements.get(el, 0.0):.0f}%"], []
        )
    key = _T3_DELTA_ONLY[pid]
    if key.startswith("group:"):
        g = key.split(":", 1)[1]
        return _Eval(natal_established, s.groups[g], [f"{g} {s.groups[g]:.0f}%"], [])
    if key == "neg_group_sum":
        v = s.groups["output"] + s.groups["wealth"] + s.groups["officer"]
        return _Eval(natal_established, 100.0 - v, [f"식재관 {v:.0f}%"], [])
    v = abs(s.groups["officer"] - s.groups["peer"])
    return _Eval(
        natal_established,
        100.0 - v,
        [f"관 {s.groups['officer']:.0f}%·비겁 {s.groups['peer']:.0f}%"],
        [],
    )


def _eval_t4(pid: str, s: AdjustedStrength, natal_established: bool) -> _Eval:
    mode, arg = _T4_RULES[pid]
    if mode in ("balance", "imbalance"):
        # 원국 감지와 같은 조건 함수(2026-11-13). 종전 운 판정은 8~40%·비율 0.5~2 를 따로 썼고
        # 미제를 '기제가 아닌 전부'로 보아 대운의 39%에서 수화미제가 신규 성립했다.
        su, hwa = s.elements.get("水", 0.0), s.elements.get("火", 0.0)
        deficient = {el for el, v in (("水", su), ("火", hwa)) if v < SUHWA_DEFICIENT}
        gije, mije = evaluate_suhwa(su, hwa, deficient)
        damaged = bool({"水", "火"} & _damaged_elements(s))
        gap = abs(su - hwa)
        ev = [f"水 {su:.0f}%·火 {hwa:.0f}%"]
        if mode == "balance":
            # 지표 = 100 − 차(%p): 차가 줄면 강화, 벌어지면 약화.
            return _Eval(gije and not damaged, 100.0 - gap, ev, ["broken"] if damaged else [])
        return _Eval(mije, gap, ev, [])
    el = arg
    v = s.elements.get(el, 0.0)
    if mode == "need":
        return _Eval(natal_established and v >= _BALANCE_LO, v, [f"{el} {v:.0f}%"], [])
    return _Eval(natal_established and v < _BALANCE_LO, _BALANCE_LO - v, [f"{el} {v:.0f}%"], [])


def _damaged_elements(s: AdjustedStrength) -> set[str]:
    return {s.group_element(g) for g in s.damaged_groups}


def _eval_t5(pid: str, s: AdjustedStrength, dm_stem: str, natal_established: bool) -> _Eval:
    e = s.elements
    stems = s.stems
    conds: list[tuple[str, bool]]
    if pid == "JEONGHWA_YEONGEUM":
        conds = [
            ("丁·庚 동시", {"丁", "庚"} <= stems),
            (f"金 {e.get('金', 0):.0f}%≥15", e.get("金", 0) >= _T5_STRENGTH),
            ("丁 유근 또는 甲", "火" in s.rooted_elements or "甲" in stems),
            ("水<火", e.get("水", 0) < e.get("火", 0)),
        ]
    elif pid == "BYEOKGAP_INJEONG":
        conds = [
            ("丁·甲·庚 동시", {"丁", "甲", "庚"} <= stems),
            ("水<火", e.get("水", 0) < e.get("火", 0)),
        ]
    elif pid == "DEUNGRA_GYEGAP":
        conds = [
            ("乙일간·甲", dm_stem == "乙" and "甲" in stems),
            ("金<木", e.get("金", 0) < e.get("木", 0)),
        ]
    elif pid == "BYEONGHWA_TALGWANG":
        conds = [
            ("丁일간·丙", dm_stem == "丁" and "丙" in stems),
            (f"火 {e.get('火', 0):.0f}%≥15", e.get("火", 0) >= _T5_STRENGTH),
        ]
    elif pid == "GAPMOK_SOTO":
        conds = [
            ("甲", "甲" in stems),
            (f"土 {e.get('土', 0):.0f}%≥15", e.get("土", 0) >= _T5_STRENGTH),
            ("金<木", e.get("金", 0) < e.get("木", 0)),
        ]
    elif pid == "MUTO_JESU":
        conds = [
            ("戊", "戊" in stems),
            (f"水 {e.get('水', 0):.0f}%≥15", e.get("水", 0) >= _T5_STRENGTH),
            ("木<土", e.get("木", 0) < e.get("土", 0)),
        ]
    else:  # 과다 전제(원국 고정) — 변화 전용
        el = _T5_DELTA_ONLY[pid]
        return _Eval(natal_established, e.get(el, 0.0), [f"{el} {e.get(el, 0.0):.0f}%"], [])
    ok = all(c for _, c in conds)
    metric = 100.0 * sum(1 for _, c in conds if c) / len(conds)
    ev = [("✓ " if c else "✗ ") + name for name, c in conds]
    return _Eval(ok, metric, ev, [])


def _evaluate(
    pid: str,
    s: AdjustedStrength,
    *,
    band: str,
    dm_stem: str,
    natal_established: bool,
    natal_weak: bool,
) -> _Eval | None:
    t = _TYPE_OF.get(pid)
    if t == "T1":
        return _eval_t1(pid, s, band)
    if t == "T2":
        return _eval_t2(pid, s, band)
    if t == "T3":
        return _eval_t3(pid, s, band, natal_established)
    if t == "T4":
        return _eval_t4(pid, s, natal_established)
    if t == "T5":
        return _eval_t5(pid, s, dm_stem, natal_established)
    return None


def _natal_prereq(
    pid: str, s0: AdjustedStrength, *, natal_ids: set[str], band: str, dm_stem: str,
    geok_main: str, excessive: set[str],
) -> bool:
    """운에서 '신규 성립'을 허용하는 **원국 전제**.

    원국 감지기의 성립 조건에서 그대로 가져온 고정값이다.

    원국 전제가 없으면 운 글자끼리 다리를 만들어도 성립으로 보지 않는다(변화는 원국 구조 바탕).
    - 생극 경로: 두 다리 중 하나가 원국에 10%+ 존재(운은 나머지 한쪽만 보충).
    - 신강 전제(재자약살·식상설수), 과다 전제(탐재괴인), 파생 전제(득비이재=재다신약,
      살중용인/용식=관다신약, 인다용재=인다신약, 관살제겁=쟁재, 재제효인=편인도식,
      양인합살=양인격)는 원국 성립 여부로.
    - 억부 6종: 주 그룹 원국 10%+(밴드 조건은 `_p0_effective_ok` 안의 원국 밴드).
    - 수화기제/미제: 원국에 水·火 둘 다 8%+. 천간 배합: 필요 천간 중 하나 이상 원국 출현.
    - 제살태과: 원국 편관 5%+(실제 글자) ∧ 식상 존재.
    """
    g, e, stems = s0.groups, s0.elements, s0.stems
    strong = band in _STRONG_BANDS
    if pid in DM_SPENDING_IDS and band in FRAIL_BANDS:
        return False  # 일간이 감당하지 못하는 원국 — 식상·재·관이 더 와도 '성립'이 아니다
    if pid in STRONG_PREMISE_IDS and band in FRAIL_BANDS:
        return False  # 신왕 전제 구조 — 신약 원국의 비겁은 재를 다투는 쪽이 아니라 받침이다

    def has(grp: str) -> bool:
        return g.get(grp, 0.0) >= _MIN_PRESENCE

    if pid in _T1_PATHS:
        a_tgs, b_tgs, _extra = _T1_PATHS[pid]
        if pid == "JAEJA_YAKSAL":
            return strong and has("wealth")
        if pid == "SIKSANG_SEOLSU":
            return strong
        if pid == "TAMJAE_GOEIN":
            return s0.group_element("wealth") in excessive and has("resource")
        if pid == "JAEGWANIN_SANGSAENG":
            return sum(1 for x in ("wealth", "officer", "resource") if has(x)) >= 2
        return s0.group(a_tgs) >= _MIN_PRESENCE or s0.group(b_tgs) >= _MIN_PRESENCE
    if pid in ("SANGGWAN_PAEIN", "SANGGWAN_YONGIN"):
        return s0.group(["상관"]) >= _MIN_PRESENCE
    if pid in ("SALJUNG_YONGIN", "SALJUNG_YONGSIK"):
        return "GWANDA_SINYAK" in natal_ids
    if pid == "DEUKBI_IJAE":
        return "JAEDA_SINYAK" in natal_ids
    if pid == "INDA_YONGJAE":
        return "INDA_SINYAK" in natal_ids
    if pid == "GWANSAL_JEGEOP":
        return bool({"GUNGEOP_JAENGJAE", "BIGEOP_TALJAE"} & natal_ids)
    if pid == "JAEJE_HYOIN":
        return "PYEONIN_DOSIK" in natal_ids
    if pid == "YANGIN_HAPSAL":
        return geok_main == "양인격" or "YANGIN_HAPSAL" in natal_ids
    if pid in ("SALJUNG_JEGYEONG", "GWANSAL_MUJE"):
        return g.get("officer", 0.0) >= _MIN_CONTROLLED
    if pid == "JESAL_TAEGWA":
        # 제살태과는 약한 칠살이 원국에 실재해야 한다(운이 살을 데려와 생기는 구조가 아니다).
        return s0.group(["편관"]) >= WEAK_KILLING and has("output")
    if pid in _T2_CONTROLS:
        controlled, controller = _T2_CONTROLS[pid]
        return s0.group(controlled) >= _MIN_PRESENCE or s0.group(controller) >= _MIN_PRESENCE
    if pid in _T3_P0:
        return has(_P0_MAIN_GROUP[pid])
    if pid in _T4_NEW_ALLOWED:
        return e.get("水", 0.0) >= _BALANCE_LO and e.get("火", 0.0) >= _BALANCE_LO
    if pid == "JEONGHWA_YEONGEUM":
        return bool({"丁", "庚"} & stems)
    if pid == "BYEOKGAP_INJEONG":
        return len({"丁", "甲", "庚"} & stems) >= 2
    if pid == "DEUNGRA_GYEGAP":
        return dm_stem == "乙"
    if pid == "BYEONGHWA_TALGWANG":
        return dm_stem == "丁"
    if pid == "GAPMOK_SOTO":
        return "甲" in stems or e.get("土", 0.0) >= _T5_STRENGTH
    if pid == "MUTO_JESU":
        return "戊" in stems or e.get("水", 0.0) >= _T5_STRENGTH
    return False


#: 감당 능력 모델 억부(압력 > 일간 측)에서 '일간 측이 덜어짐'도 기여다.
_T3_P0_LEGS: dict[str, tuple[str, ...]] = {
    "JAEDA_SINYAK": ("wealth",),
    "GWANDA_SINYAK": ("officer",),
    "INDA_SINYAK": ("resource",),
    "SEOLGI_TAEGWA": ("output",),
    "GUNGEOP_JAENGJAE": ("peer", "wealth"),
    "BIGEOP_TALJAE": ("peer", "wealth"),
}


def _transit_contribution_spec(pid: str, element_groups: dict[str, str]) -> ContributionSpec | None:
    """패턴의 직접 기여 조건 — T1·T2 는 성립 조건 SSOT, T3 억부·T4 수화는 여기서 정의.

    None 이면 기여 게이트를 적용하지 않는다(T5 천간 배합처럼 글자 출현 자체가 조건인 유형).

    Args:
        element_groups: 오행(한자) → 십성 그룹(일간 기준).
    """
    spec = contribution_spec(pid)
    if spec is not None:
        return spec
    if pid in _T3_P0_LEGS:
        legs = tuple(tuple(_TG_GROUPS[g]) for g in _T3_P0_LEGS[pid])
        blockers = frozenset({"peer", "resource"}) if pid in _T3_CAPACITY else frozenset()
        return ContributionSpec(legs, blockers)
    if pid in _T4_NEW_ALLOWED:
        grps = [element_groups[el] for el in ("水", "火") if el in element_groups]
        return ContributionSpec(tuple(tuple(_TG_GROUPS[g]) for g in grps), frozenset(grps))
    return None


def _contributes(
    spec: ContributionSpec | None,
    now: AdjustedStrength,
    prev: AdjustedStrength | None,
    *,
    frail: bool = False,
) -> bool:
    """이 층의 운 글자가 패턴에 직접 기여하는가(신규 성립 조건, 2026-11-13).

    기여 = ①운 천간·지지 본기의 십성이 다리에 든다 ②확정 化·局의 그룹이 그룹 전체 다리와 같다
    ③이 층에서 원국의 차단자 그룹이 합·충·化로 새로 덜어졌다. 금지 십성(veto)을 공급하면 불가.

    Args:
        spec: 직접 기여 조건. None 이면 게이트 미적용(True).
        now: 이 층까지 누적한 세력. prev: 직전 층까지의 세력(대운 층이면 None).
        frail: 원국이 신약·태신약이고 생극·제어 구조인가. True 면 비겁·인성 글자가 덜어진 것은
            ③ 기여로 보지 않는다 — 일간 받침이 빠진 것이지 길이 열린 것이 아니다.
    """
    if spec is None:
        return True
    if not now.luck_supply:
        return False
    tgs, grps = now.luck_supply[-1]
    if tgs & spec.veto:
        return False
    blockers = spec.blockers - SELF_SIDE_GROUPS if frail else spec.blockers
    for leg in spec.legs:
        if tgs & set(leg):
            return True
        leg_grp = full_group_of(leg)
        if leg_grp is not None and leg_grp in grps:
            return True
    before = prev.natal_lost if prev is not None else {}
    return any(now.natal_lost.get(b, 0.0) > before.get(b, 0.0) + 1e-9 for b in blockers)


#: 맞수 구조 — 같은 재료를 반대로 부르는 이름이라 한 층에서 함께 켜지지 않는다. 조건 함수가 이미
#: 배타이지만, 운과 맞닿지 않아 이어진 상태(희석 무시)와 새로 선 상태가 겹치는 경우를 막는다.
_RIVALS: dict[str, frozenset[str]] = {
    "JAE_SAENGGWAN": frozenset({"JAE_SAENGSAL"}),
    "JAE_SAENGSAL": frozenset({"JAE_SAENGGWAN"}),
    "SUHWA_GIJE": frozenset({"SUHWA_MIJE"}),
    "SUHWA_MIJE": frozenset({"SUHWA_GIJE"}),
    "JESAL_TAEGWA": frozenset({"SIKSIN_JESAL", "SANGGWAN_JESAL", "GWANSAL_YUJE"}),
    "SIKSIN_JESAL": frozenset({"JESAL_TAEGWA"}),
    "SANGGWAN_JESAL": frozenset({"JESAL_TAEGWA"}),
    "GWANSAL_YUJE": frozenset({"JESAL_TAEGWA", "SALJUNG_JEGYEONG"}),
    "SALJUNG_JEGYEONG": frozenset({"GWANSAL_YUJE"}),
}


def _related_groups(pid: str, element_groups: dict[str, str]) -> frozenset[str] | None:
    """패턴과 맞닿는 십성 그룹(다리·차단자·주 세력과 그 극제자). None 이면 접촉 게이트 미적용.

    운 글자가 이 그룹을 공급하지도, 원국의 이 그룹 글자를 덜어내지도 않으면 그 층에서 패턴 상태는
    바뀌지 않는다(`_touches`). T5 천간 배합은 글자 출현이 조건이라 게이트를 두지 않는다.
    """
    spec = _transit_contribution_spec(pid, element_groups)
    if spec is not None:
        groups = {_GROUP_OF[t] for leg in spec.legs for t in leg} | set(spec.blockers)
        groups |= {_GROUP_OF[t] for t in spec.veto}
        if pid in _T3_P0_LEGS and pid not in _T3_CAPACITY:
            groups |= {_CONTROLLER_OF[g] for g in _T3_P0_LEGS[pid]}
        return frozenset(groups)
    if pid in _T3_ELEMENT_OVERLOAD:
        grp = element_groups.get(_T3_ELEMENT_OVERLOAD[pid])
        return frozenset({grp, _CONTROLLER_OF[grp]}) if grp is not None else None
    key = _T3_DELTA_ONLY.get(pid)
    if key is not None:
        if key.startswith("group:"):
            grp = key.split(":", 1)[1]
            return frozenset({grp, _CONTROLLER_OF[grp]})
        if key == "neg_group_sum":
            return frozenset({"output", "wealth", "officer"})
        return frozenset({"officer", "peer"})
    if pid in _T4_RULES:
        grp = element_groups.get(_T4_RULES[pid][1])
        return frozenset({grp, _CONTROLLER_OF[grp]}) if grp is not None else None
    return None


def _touches(
    related: frozenset[str] | None, now: AdjustedStrength, prev: AdjustedStrength | None
) -> bool:
    """이 층의 운 글자가 패턴과 맞닿는가(상태 변화의 전제, 2026-11-13).

    맞닿음 = 운 천간·지지 본기의 십성 그룹 또는 化 그룹이 관련 그룹에 든다, 또는 이 층에서 원국의
    관련 그룹 글자가 합·충·化로 새로 덜어졌다. 맞닿지 않으면 세력 몫이 줄어도(희석) 그 구조는
    그대로다 — 종전에는 운과 무관한 원국 구조가 재정규화만으로 '완화·해소'로 찍혔다.
    """
    if related is None:
        return True
    if not now.luck_supply:
        return False
    tgs, grps = now.luck_supply[-1]
    if ({_GROUP_OF[t] for t in tgs if t in _GROUP_OF} | set(grps)) & related:
        return True
    before = prev.natal_lost if prev is not None else {}
    return any(now.natal_lost.get(g, 0.0) > before.get(g, 0.0) + 1e-9 for g in related)


def _is_support_layer(pid: str, now: AdjustedStrength) -> bool:
    """이 층이 幫身 운인가 — 운 글자가 비겁·인성만 공급하고 패턴의 다리 그룹이 손상되지 않았다.

    신약·태신약 원국에 성립한 '일간이 힘을 쓰는 구조'에만 쓴다. 이 층에서는 구조가 꺼진 것이
    아니라 일간이 받쳐진 것이라 해소·완화를 내지 않는다. 다리 그룹이 합·충·化로 절반 이상
    깎였으면(`damaged_groups`) 실제 손상이므로 幫身 층으로 보지 않는다 — 글자 하나가 충을 받은
    정도는 손상이 아니다.
    """
    if not now.luck_supply:
        return False
    tgs, grps = now.luck_supply[-1]
    supplied = {_GROUP_OF[t] for t in tgs if t in _GROUP_OF} | set(grps)
    if not supplied or not supplied <= SELF_SIDE_GROUPS:
        return False
    spec = contribution_spec(pid)
    legs = {_GROUP_OF[t] for leg in spec.legs for t in leg} if spec is not None else set()
    return not (legs & now.damaged_groups)


# ── 다리별 근거 글자(2026-11-21) ─────────────────────────────────────────────
_LEG_GROUP_KO: dict[str, str] = {
    "peer": "비겁", "output": "식상", "wealth": "재성", "officer": "관성", "resource": "인성",
}
_LAYER_KO: dict[str, str] = {"daewoon": "대운", "year": "세운", "month": "월운", "day": "일운"}
_LEG_MAX_CHARS = 3


def _leg_has_glyph(leg: Sequence[str], s: AdjustedStrength) -> bool:
    """다리의 십성 글자(원국 천간·지지 본기 또는 운 글자)가 이 층까지의 스택에 있는가."""
    want = set(leg)
    if any(tgs & want for _c, tgs in s.natal_main):
        return True
    return any(tgs & want for layer in s.luck_glyphs for _c, tgs in layer)


def _legs_grounded(pid: str, s_natal: AdjustedStrength, now: AdjustedStrength) -> bool:
    """원국에 빠진 다리가 글자(또는 인정되는 化)로 채워졌는가 — 운 생성 패턴의 성립 전제.

    근거: 《子平真詮》 論行運成格變格 "成而未全，從而就之" — 운의 成格은 빠진 부분이 채워질 때다.
    종전 직접 기여 게이트(`_contributes`)는 '이 층 글자가 아무 다리나 공급했는가'만 보아, 빠진
    다리(예: 관성)의 글자가 원국·운 어디에도 없어도 이미 있는 다리(재성·인성)를 보탠 달에 신규
    성립이 떴다(2026-11-21 데굴님 실답 — 식상 운 달의 '재관인상생').

    빠진 다리 = 원국 세력 10% 미만인 다리. 그 다리는 ①십성 글자가 원국 본기·운 글자에 있거나
    ②구조 기여가 인정되는 化(지지 合化·局, 천간 진합화)로 그룹 세력이 서야 한다. 생극·제어
    구조(T1·T2)에만 적용한다 — 억부·수화 유형의 '다리'는 세력 축이라 글자 조건이 아니다.
    """
    spec = contribution_spec(pid)
    if spec is None:
        return True
    for leg in spec.legs:
        if s_natal.group(list(leg)) >= _MIN_PRESENCE:
            continue
        if _leg_has_glyph(leg, now):
            continue
        grp = full_group_of(leg)
        if grp is not None and now.hwa_labels.get(grp):
            continue
        return False
    return True


def _leg_notes(pid: str, now: AdjustedStrength, stack: Sequence[LuckGlyph]) -> list[str]:
    """다리별 근거 글자 줄 — '재성 亥(원국)·子(월운)'. 조건 미정의 패턴은 빈 목록.

    글자가 없는 다리는 인정되는 化 표기('丁壬合 化木(글자 없음)') 또는 '지장간(드러난 글자
    없음)'으로 적는다 — 그 달 운 글자의 십성을 다른 다리로 읽지 않게 하는 엔진 값이다.
    """
    spec = contribution_spec(pid)
    if spec is None:
        return []
    out: list[str] = []
    for leg in spec.legs:
        want = set(leg)
        grp = full_group_of(leg)
        name = _LEG_GROUP_KO.get(grp or "", "·".join(leg))
        parts: list[str] = []
        natal_chars = [c for c, tgs in now.natal_main if tgs & want][:_LEG_MAX_CHARS]
        if natal_chars:
            parts.append("·".join(natal_chars) + "(원국)")
        for g, layer in zip(stack, now.luck_glyphs, strict=False):
            chars = [c for c, tgs in layer if tgs & want]
            if chars:
                parts.append("·".join(chars) + f"({_LAYER_KO.get(g.layer, g.layer)})")
        if not parts:
            hwa = now.hwa_labels.get(grp or "", [])
            parts.append(
                f"{hwa[0]}(글자 없음)" if hwa else "지장간(드러난 글자 없음)"
            )
        out.append(f"{name} " + "·".join(parts))
    return out


def _new_allowed(pid: str) -> bool:
    t = _TYPE_OF.get(pid)
    if t in ("T1", "T2"):
        return True
    if t == "T3":
        return pid in _T3_P0
    if t == "T4":
        return pid in _T4_NEW_ALLOWED
    return pid not in _T5_DELTA_ONLY


def _status(
    prev_on: bool,
    now_on: bool,
    prev_metric: float,
    now_metric: float,
    *,
    layer: str,
    new_allowed: bool,
    natal_on: bool = False,
) -> PatternTransitStatus:
    """상태 전이.

    원국 성립 패턴이 상위 층에서 꺼졌다가 다시 켜지면 '신규'가 아니라 '강화'(재작동)다.
    """
    if not prev_on and now_on:
        if natal_on:
            return "strengthened"
        return "new" if new_allowed else "unchanged"
    if prev_on and not now_on:
        if not natal_on:
            return "unchanged"  # 운만으로 생겼던 상태의 소멸은 '해소'가 아니다(원국 바탕 아님)
        return "weakened" if layer == "month" else "resolved"  # 월운 층은 해소 금지(일시 차단)
    if prev_on and now_on:
        if now_metric - prev_metric >= _DELTA:
            return "strengthened"
        if prev_metric - now_metric >= _DELTA:
            return "weakened"
    return "unchanged"


# ── 공개 API ────────────────────────────────────────────────────────────────


def evaluate_pattern_states(
    result: ManseV2Result,
    natal_patterns: Sequence[DetectedPattern],
    stack: Sequence[LuckGlyph],
) -> list[PatternState]:
    """운 스택의 **마지막 층**에 대한 패턴 상태 목록.

    Args:
        result: 만세 결과(시주 미상이면 빈 목록 — 정책).
        natal_patterns: 원국 감지(P0 포함) 전체. 성립 고정(`natal_established`).
        stack: 대운→세운→월운 순 누적 운 글자. 빈 스택은 허용하지 않는다(원국 자체는 상태가 아님).

    Returns:
        `natal_established` 이거나 이 층·상위 층에서 작동한 패턴만.
        강도순(신규 > 해소 > 강화 > 완화).
    """
    pillars = result.pillars
    force = result.force_analysis
    if not stack or pillars is None or pillars.hour is None or force is None:
        return []
    band = force.strength.band
    dm_stem = pillars.day.stem
    natal_weak = band in {"신약", "태신약", "중화신약"}
    natal_ids = {d.pattern_id: d for d in natal_patterns}
    s_natal = compute_adjusted_strength(result, [])
    geok_main = (result.geokguk.main_structure if result.geokguk is not None else None) or ""
    excessive = set(force.five_elements.excessive_elements or [])
    def _already_met_in_natal(pid: str) -> bool:
        """운 모델 기준으로 원국 세력만으로 이미 조건이 충족되는가(원국 감지기는 미성립).

        이런 구조는 운이 만든 것이 아니다 — 운 글자가 스쳐도 '신규 성립'이 아니다(2026-11-13 3차).
        """
        ev = _evaluate(
            pid, s_natal, band=band, dm_stem=dm_stem, natal_established=False,
            natal_weak=natal_weak,
        )
        return ev is not None and ev.operating

    # 신규 성립 후보 = 원국 전제를 통과했고 원국에서 아직 조건이 충족되지 않은 패턴.
    # 원국 성립 패턴은 항상 후보(강화·완화·해소 판정).
    candidates = [
        pid for pid in _TYPE_OF
        if pid in natal_ids or (
            _new_allowed(pid) and _natal_prereq(
                pid, s_natal, natal_ids=set(natal_ids), band=band, dm_stem=dm_stem,
                geok_main=geok_main, excessive=excessive,
            ) and not _already_met_in_natal(pid)
        )
    ]
    layers = [compute_adjusted_strength(result, stack[: i + 1]) for i in range(len(stack))]
    layer_name = stack[-1].layer

    def _eval_all(s: AdjustedStrength) -> dict[str, _Eval]:
        out: dict[str, _Eval] = {}
        for pid in candidates:
            ev = _evaluate(
                pid,
                s,
                band=band,
                dm_stem=dm_stem,
                natal_established=pid in natal_ids,
                natal_weak=natal_weak,
            )
            if ev is not None:
                out[pid] = ev
        return out

    base_eval = _eval_all(s_natal)
    layer_evals = [_eval_all(s) for s in layers]
    now = layer_evals[-1]

    # 층별 유효 상태(2026-11-13) — (작동, 지표)를 대운 층부터 차례로 잇는다.
    # ① 운 글자가 패턴과 맞닿지 않는 층은 직전 층 상태를 그대로 잇는다(희석만으로 완화·해소·강화
    #    없음). ② 운 생성 패턴이 새로 켜지려면 그 층의 운 글자가 직접 기여해야 한다.
    # ③ 원국 감지기는 성립으로 보지만 운 모델의 작동 조건이 원국에서부터 미충족인 패턴(예: 관인상생
    #    인데 원국 식상 > 관)은 '해소'를 낼 수 없다 — 성립을 고정으로 두고 세력 변화만 본다.
    # ④ 맞수 구조(`_RIVALS`)는 한 층에서 함께 켜지지 않는다.
    element_groups = {el: grp for grp, el in s_natal.element_of_group.items()}
    specs = {pid: _transit_contribution_spec(pid, element_groups) for pid in candidates}
    related = {pid: _related_groups(pid, element_groups) for pid in candidates}
    fixed = {
        pid for pid in candidates
        if pid in natal_ids and pid in base_eval and not base_eval[pid].operating  # ③
    }
    cur: dict[str, tuple[bool, float]] = {
        pid: (pid in natal_ids, base_eval[pid].metric if pid in base_eval else 0.0)
        for pid in candidates
    }
    chains: dict[str, list[tuple[bool, float]]] = {pid: [] for pid in candidates}
    frail = band in FRAIL_BANDS
    # ⑤ 幫身 층: 신약·태신약 원국에 성립한 '일간이 힘을 쓰는 구조'는 비겁·인성만 오는 층에서
    #    직전 상태를 잇고(해소·완화 없음) 표지 `supported` 를 단다.
    supported: set[str] = set()
    for i, evs in enumerate(layer_evals):
        prev_layer = layers[i - 1] if i else None
        fresh: set[str] = set()  # 이 층에서 새로 켜진 운 생성 패턴
        nxt: dict[str, tuple[bool, float]] = {}
        for pid in candidates:
            on, metric = cur[pid]
            ev_i = evs.get(pid)
            if (
                frail and pid in natal_ids and pid in DM_SPENDING_IDS
                and _is_support_layer(pid, layers[i])
            ):
                if i == len(layer_evals) - 1:
                    supported.add(pid)
                nxt[pid] = (on, metric)
                continue
            if ev_i is not None and _touches(related[pid], layers[i], prev_layer):
                if pid in natal_ids:
                    now_ok = True if pid in fixed else ev_i.operating
                else:
                    # 빠진 다리가 글자(또는 인정되는 化)로 채워져 있어야 운에서 선다(2026-11-21).
                    now_ok = (
                        ev_i.operating
                        and _legs_grounded(pid, s_natal, layers[i])
                        and (
                            on or _contributes(
                                specs[pid], layers[i], prev_layer,
                                frail=frail and contribution_spec(pid) is not None,
                            )
                        )
                    )
                    if now_ok and not on:
                        fresh.add(pid)
                on, metric = now_ok, ev_i.metric
            nxt[pid] = (on, metric)
        for pid in candidates:  # ④ 맞수 정리
            if not nxt[pid][0]:
                continue
            for rival in _RIVALS.get(pid, ()):
                if rival not in nxt or not nxt[rival][0]:
                    continue
                # 성립 고정(③) 원국 패턴은 운에서 실제로 선 맞수에게 자리를 내주고, 그 밖에는
                # 먼저 서 있던 쪽(원국 성립·직전 층 작동)이 남고 이 층에서 새로 켜진 쪽이 꺼진다.
                loser: str | None = None
                if rival in fixed and pid not in natal_ids:
                    loser = rival
                elif pid in fixed and rival not in natal_ids:
                    loser = pid
                elif pid in fresh:
                    loser = pid
                elif rival in fresh:
                    loser = rival
                if loser is not None:
                    nxt[loser] = (False, nxt[loser][1])
                if loser == pid:
                    break
        for pid in candidates:  # ⑥ 같은 작용의 다른 이름 — 양보(`YIELDS_TO`)
            if not nxt[pid][0]:
                continue
            for winner in YIELDS_TO.get(pid, ()):
                w_ev = evs.get(winner)
                # 성립 고정(③) 원국 패턴은 운 모델에서 실제로 작동할 때만 이긴다.
                if winner in nxt and nxt[winner][0] and (
                    winner not in fixed or (w_ev is not None and w_ev.operating)
                ):
                    nxt[pid] = (False, nxt[pid][1])
                    break
        for pid in candidates:
            chains[pid].append(nxt[pid])
        cur = nxt

    states: list[PatternState] = []
    for pid, ev in now.items():
        natal_on = pid in natal_ids  # 원국 성립은 감지기 결과로 고정(P0 포함)
        chain = chains[pid]
        now_on, now_metric = chain[-1]
        prev_on, parent_metric = chain[-2] if len(chain) >= 2 else (
            natal_on, base_eval[pid].metric if pid in base_eval else 0.0
        )
        # 운만으로 생긴 패턴은 지금 작동 중일 때만 상태를 낸다(꺼진 뒤 '해소'·'완화'를 쓰지 않는다).
        if not natal_on and not now_on:
            continue
        base_metric = base_eval[pid].metric if pid in base_eval else 0.0
        flags = list(ev.flags)
        # 운 생성 패턴의 다리에 化 세력이 들어 있으면 표지 — 운 글자의 십성과 다른 그룹이 선
        # 까닭을 읽게 한다. 원국 성립 패턴에는 달지 않는다(월별 局 변화까지 행 표지로 번진다).
        spec = specs[pid]
        if spec is not None and not natal_on and now_on and any(
            layers[-1].transformed_groups.get(grp, 0.0) > 0
            for leg in spec.legs
            if (grp := full_group_of(leg)) is not None
        ):
            flags.append("via_transform")
        if pid in supported and now_on:
            flags.append("supported")
        # 살인상생이 신강·인성 강 원국에서 작동하면 표지 — 살이 인성을 거쳐 이미 강한 일간을 더
        # 키운다(子平眞詮 "身强印旺，透煞孤貧", 2026-12-30). 인성 세력은 원국 값(밴드와 같은 기준).
        if now_on and dm_overfed_by_seal(pid, band, float(s_natal.groups.get("resource", 0.0))):
            flags.append("strong_dm_seal")
        # 성립 고정(③) 패턴의 `operating` 은 운 모델의 실제 조건 충족 여부를 그대로 둔다.
        operating = (now_on and ev.operating) if pid in fixed else now_on
        ev = _Eval(operating, now_metric, ev.evidence, flags)
        prev_for_status = prev_on
        st_parent = _status(
            prev_for_status,
            now_on,
            parent_metric,
            ev.metric,
            layer=layer_name,
            new_allowed=_new_allowed(pid),
            natal_on=natal_on,
        )
        st_natal = _status(
            natal_on,
            now_on,
            base_metric,
            ev.metric,
            layer=layer_name,
            new_allowed=_new_allowed(pid),
            natal_on=natal_on,
        )
        if st_parent == "unchanged" and st_natal == "unchanged" and not ev.operating:
            continue
        sources = (
            [g.layer for g in stack]
            if (ev.operating and not natal_on)
            else ([layer_name] if st_parent != "unchanged" else [])
        )
        states.append(
            PatternState(
                pattern_id=pid,
                name_ko=natal_ids[pid].name_ko if pid in natal_ids else _name_ko(pid),
                transit_type=_TYPE_OF[pid],
                natal_established=natal_on,
                operating=ev.operating,
                status_vs_natal=st_natal,
                status_vs_parent=st_parent,
                strength_natal=round(natal_ids[pid].strength, 3) if pid in natal_ids else 0.0,
                strength_operating=round(min(max(ev.metric / 60.0, 0.0), 1.0), 3),
                activation_sources=sources,
                evidence=ev.evidence,
                flags=list(ev.flags),
                # 운에서 선(원국 미성립·작동 중) 생극·제어 구조에만 — 어느 글자로 섰는지 밝힌다.
                leg_notes=(
                    _leg_notes(pid, layers[-1], stack) if ev.operating and not natal_on else []
                ),
            )
        )
    _mark_competition(states)
    states.sort(
        key=lambda x: (_STATUS_RANK[x.status_vs_parent], -x.strength_operating, x.pattern_id)
    )
    return states


def _name_ko(pid: str) -> str:
    """사전 한글명(운에서 신규 성립한 패턴은 원국 감지 객체가 없어 사전에서 읽는다)."""
    for e in load_structure_patterns().patterns:
        if e.pattern_id == pid:
            return e.name_ko
    return pid


def _mark_competition(states: list[PatternState]) -> None:
    """T1 경로와 그 A 를 누르는 T2 배합이 함께 작동하면 양쪽에 competition(경쟁) 플래그."""
    on = {st.pattern_id: st for st in states if st.operating}
    for pid, st in on.items():
        if pid not in _T1_PATHS:
            continue
        a_grp = _GROUP_OF[_T1_PATHS[pid][0][0]]
        for pid2, st2 in on.items():
            if pid2 not in _T2_CONTROLS:
                continue
            controlled, controller = _T2_CONTROLS[pid2]
            if (
                _GROUP_OF[controlled[0]] == a_grp
                and _GROUP_OF[controller[0]] == _CONTROLLER_OF[a_grp]
            ):
                for x in (st, st2):
                    if "competition" not in x.flags:
                        x.flags.append("competition")


# ── 문구(사전 치환) ────────────────────────────────────────────────────────

_TEXT_PATH = (
    Path(__file__).resolve().parents[3]
    / "dictionaries"
    / "interpretations"
    / "pattern_transit_text.json"
)


@lru_cache(maxsize=2)
def load_pattern_transit_text(path: Path = _TEXT_PATH) -> dict:
    """`interpretations/pattern_transit_text.json` 로드(캐시).

    스키마·린트는 dictionaries.py 가 담당한다.
    """
    return json.loads(path.read_text("utf-8"))


def status_label_ko(transit_type: str, status: str, layer: str | None = None) -> str:
    """상태 이름 — 대운 층은 유형별 어휘(신규 성립/활성/충족 …), 세운·월운 층은 발동·차단.

    구조가 '서고 풀린다'는 말은 대운 층에만 쓴다(2026-12-29 문헌 정리 — 成格·變格의 주체는 대운,
    세운·월운은 원국과 대운을 누르고 돕는다). 세운·월운 층의 new·resolved 는 사전 `layer_label`
    의 이름('발동'·'차단')으로 적는다. 강화·완화는 층에 관계없이 같다. 상태 판정은 바꾸지 않는다.

    Args:
        transit_type: 'T1'~'T5'.
        status: new | strengthened | weakened | resolved | unchanged.
        layer: 'daewoon' | 'year' | 'month'. None 이면 대운 층 어휘.
    """
    text = load_pattern_transit_text()
    override = (text.get("layer_label") or {}).get(layer or "", {}).get(status)
    if override:
        return str(override)
    for it in text["items"]:
        if it["type"] == transit_type and it["status"] == status:
            return str(it["label"])
    return status


def pattern_change_lines(
    states: Sequence[PatternState],
    layer: str,
    *,
    max_count: int = 3,
    include_unchanged: bool = False,
) -> list[str]:
    """화면·LLM 공용 '구조 변화' 줄(최대 N, 상태 우선순위·강도순). 즉석 작문 없음 — 사전 문구 치환.

    Args:
        states: `evaluate_pattern_states` 결과.
        layer: 'daewoon' | 'year' | 'month' — 문구의 {layer} 치환.
        max_count: 줄 수 상한(채팅·리포트 3, 화면 3).
        include_unchanged: 변동 없음도 포함할지(기본 제외).
    """
    text = load_pattern_transit_text()
    layer_ko = text["layer_ko"].get(layer, layer)
    by_cell = {(it["type"], it["status"]): it for it in text["items"]}
    # 세운·월운 층은 구조가 '선다'는 문장을 쓰지 않는다 — 사전이 덮어쓴 칸만 그 문장으로 바꾼다.
    lower_text: dict[str, dict[str, str]] = (
        text.get("lower_layer_text", {}) if layer in ("year", "month") else {}
    )
    out: list[str] = []
    used_flags: set[str] = set()  # 같은 기간 안에서 플래그 문구는 한 번만(줄마다 반복 금지)
    for st in states:
        if st.status_vs_parent == "unchanged" and not include_unchanged:
            continue
        cell = by_cell.get((st.transit_type, st.status_vs_parent))
        if cell is None:
            continue
        label = status_label_ko(st.transit_type, st.status_vs_parent, layer)
        sentence = lower_text.get(st.transit_type, {}).get(st.status_vs_parent) or cell["text"]
        line = f"[{label}] " + str(sentence).format(name=st.name_ko, layer=layer_ko)
        flags = [text["flag_text"][f] for f in st.flags
                 if f in text["flag_text"] and f not in used_flags]
        used_flags |= set(st.flags)
        if flags:
            line += " — " + " · ".join(flags)
        if st.status_vs_parent == "new" and st.leg_notes:
            line += " (근거 글자: " + " · ".join(st.leg_notes) + ")"
        out.append(line)
        if len(out) >= max_count:
            break
    return out


#: '강한 용신운' 요약과 군겁쟁재의 발동·강화가 한 기간에 함께 설 때 요약 끝에 붙이는 꼬리.
#: 요약은 "기회와 실제 기반이 함께 좋아지는 운"이라 하고 구조 줄은 재물 다툼이 강해진다고 해
#: 두 줄이 맞서던 것을 한 줄에서 함께 읽게 한다(2026-12-30, 점수·라벨 불변).
CONTESTED_WEALTH_SUMMARY_NOTE = (
    "군겁쟁재가 강해지는 때라 들어오는 재물을 두고 나눔·다툼이 함께 올 수 있음"
)
_CONTESTED_WEALTH_PATTERN_ID = "GUNGEOP_JAENGJAE"
_STRONG_YONGSIN_CODE = "pure_yongsin_luck"


def contested_wealth_summary_note(states: Sequence[PatternState], luck_label_code: str) -> str:
    """강한 용신운 요약에 덧붙일 군겁쟁재 꼬리 — 해당 없으면 빈 문자열.

    Args:
        states: 그 기간의 `evaluate_pattern_states` 결과.
        luck_label_code: 그 운 기둥의 세분 라벨 코드.

    Returns:
        라벨이 '강한 용신운'(`pure_yongsin_luck`)이고 군겁쟁재가 그 층에서 발동·강화돼 작동 중이면
        `CONTESTED_WEALTH_SUMMARY_NOTE`, 아니면 "". 다른 라벨의 요약은 이미 부담을 함께 적고 있어
        붙이지 않는다.
    """
    if luck_label_code != _STRONG_YONGSIN_CODE:
        return ""
    hit = any(
        st.pattern_id == _CONTESTED_WEALTH_PATTERN_ID and st.operating
        and st.status_vs_parent in ("new", "strengthened")
        for st in states
    )
    return CONTESTED_WEALTH_SUMMARY_NOTE if hit else ""


def daewoon_ganji_by_year(result: ManseV2Result) -> dict[int, str]:
    """연도 → 그 해가 속한 대운 간지(근사 교운일, 시작 포함·끝 제외 — 사전계산 빌더와 같은 규칙)."""
    out: dict[int, str] = {}
    lc = result.luck_cycles
    if lc is None:
        return out
    for d in lc.daewoon_table:
        for y in range(d.approx_start_date.year, d.approx_end_date.year):
            out.setdefault(y, d.ganji)
    return out


# ── 종합 타임라인(원국 → 대운 → 세운 → 월) ───────────────────────────────────

_MONTH_SYMBOL_ORDER: dict[str, int] = {"new": 0, "resolved": 1, "strengthened": 2, "weakened": 3}


def _cell(st: PatternState, layer: str) -> PatternTimelineCell:
    return PatternTimelineCell(
        status=st.status_vs_parent, operating=st.operating,
        label=status_label_ko(st.transit_type, st.status_vs_parent, layer),
        legs=" · ".join(st.leg_notes) if st.status_vs_parent == "new" else "",
    )


def build_pattern_timeline(
    result: ManseV2Result,
    natal_patterns: Sequence[DetectedPattern],
    *,
    year: int,
    daewoon_ganji: str | None,
    year_ganji: str | None,
    months: Sequence[tuple[str, str, str]],
) -> PatternTimeline:
    """선택 연도의 구조 배합 흐름 — 대운 층·세운 층·월운 12층 상태를 패턴별 한 줄로 종합한다.

    각 층의 상태는 **직전 층 대비**(`status_vs_parent`)다. 대운에서 선 구조가 세운에서 꺼지고
    월운에서 다시 켜지는 흐름을 한 줄에서 읽게 한다(2026-10-17 데굴님 제안). 시주 미상이면
    `hour_unknown=True`·빈 행(정책). 점수·길흉 무관.

    Args:
        months: (label 'YYYY-MM', stem, branch) 12개(절기월 순).
    """
    tl = PatternTimeline(
        year=year, daewoon_ganji=daewoon_ganji, year_ganji=year_ganji,
        month_labels=[m[0] for m in months], month_ganji=[m[1] + m[2] for m in months],
    )
    if result.pillars is None or result.pillars.hour is None:
        tl.hour_unknown = True
        tl.note = "시주 미상 — 세력 기반 구조 상태는 산출하지 않는다(후보 시진에 따라 달라짐)."
        return tl
    base: list[LuckGlyph] = []
    dw_states: list[PatternState] = []
    if daewoon_ganji:
        base.append(LuckGlyph("daewoon", daewoon_ganji[0], daewoon_ganji[1]))
        dw_states = evaluate_pattern_states(result, natal_patterns, base)
    yr_states: list[PatternState] = []
    if year_ganji:
        base.append(LuckGlyph("year", year_ganji[0], year_ganji[1]))
        yr_states = evaluate_pattern_states(result, natal_patterns, base)
    month_states: list[list[PatternState]] = [
        evaluate_pattern_states(result, natal_patterns, [*base, LuckGlyph("month", st, br)])
        for _label, st, br in months
    ]
    by_dw = {x.pattern_id: x for x in dw_states}
    by_yr = {x.pattern_id: x for x in yr_states}
    by_mo = [{x.pattern_id: x for x in ms} for ms in month_states]
    natal_ids = {d.pattern_id: d for d in natal_patterns}
    ids: list[str] = []
    for src in (by_dw, by_yr, *by_mo):
        for pid in src:
            if pid not in ids:
                ids.append(pid)
    # 원국 성립 패턴(판정 유형 범위 안)은 변동이 없어도 행을 만든다(원국 기록 유지).
    for pid in natal_ids:
        if pid in _TYPE_OF and pid not in ids:
            ids.append(pid)
    dic = {e.pattern_id: e for e in load_structure_patterns().patterns}
    rows: list[PatternTimelineRow] = []
    for pid in ids:
        ttype = _TYPE_OF.get(pid)
        if ttype is None:
            continue
        dcell = _cell(by_dw[pid], "daewoon") if pid in by_dw else None
        ycell = _cell(by_yr[pid], "year") if pid in by_yr else None
        mcells = [(_cell(bm[pid], "month") if pid in bm else None) for bm in by_mo]
        flags: list[str] = []
        for st in (by_dw.get(pid), by_yr.get(pid), *(bm.get(pid) for bm in by_mo)):
            if st is not None:
                for f in st.flags:
                    if f not in flags:
                        flags.append(f)
        natal_on = pid in natal_ids
        # 요약: 원국 → 대운 → 세운 → 월(상태별 묶음). 변동 없음은 생략, 전부 없으면 '변동 없음'.
        parts = ["원국 성립" if natal_on else "원국 미성립"]
        if dcell is not None and dcell.status != "unchanged":
            parts.append(f"대운 {dcell.label}")
        # 세운·월 칸의 이름은 층별 어휘다(2026-12-29) — 그 해·그 달에 조건이 갖춰지는 것은 '발동',
        # 그 해에 막히는 것은 '차단'. 대운 칸과 같은 낱말('6월 신규 성립')로 적으면 구조가 새로 선
        # 것처럼 읽힌다(`status_label_ko`).
        if ycell is not None and ycell.status != "unchanged":
            parts.append(f"세운 {ycell.label}")
        # 월 번호는 순번이 아니라 절기월 라벨(YYYY-MM)에서 읽는다 — 월운 목록은 입춘월(2월)부터
        # 시작하므로 순번+1 로 세면 한 달씩 밀린다(2026-10-17 데굴님 지적).
        grouped: dict[str, list[int]] = {}
        for i, c in enumerate(mcells):
            if c is not None and c.status != "unchanged":
                label = months[i][0]
                month_no = int(label[5:7]) if len(label) >= 7 and label[5:7].isdigit() else i + 1
                grouped.setdefault(c.label, []).append(month_no)
        for label, idxs in grouped.items():
            parts.append("·".join(f"{i}" for i in idxs) + f"월 {label}")
        summary = " → ".join(parts) if len(parts) > 1 else parts[0] + " · 이 해 변동 없음"
        entry = dic.get(pid)
        rows.append(PatternTimelineRow(
            pattern_id=pid,
            name_ko=natal_ids[pid].name_ko if natal_on else (entry.name_ko if entry else pid),
            name_hanja=entry.name_hanja if entry else "",
            transit_type=ttype, natal_established=natal_on,
            daewoon=dcell, year=ycell, months=mcells, flags=flags, summary=summary,
        ))
    # 정렬: 원국 성립 먼저, 그다음 변동이 큰 순(신규·해소 > 강화·완화), 이름순.
    def _rank(r: PatternTimelineRow) -> tuple:
        cells = [c for c in (r.daewoon, r.year, *r.months) if c is not None]
        best = min((_MONTH_SYMBOL_ORDER.get(c.status, 9) for c in cells), default=9)
        return (0 if r.natal_established else 1, best, r.name_ko)
    rows.sort(key=_rank)
    tl.rows = rows
    tl.note = (
        "각 칸은 직전 층 대비 상태(대운=원국 대비, 세운=대운 대비, 월=세운 대비). "
        "대운 칸은 그 10년 동안 원국처럼 깔리는 판의 변화이고, 세운·월 칸은 그 해·그 달에만 "
        "나타나는 작동이다 — 그 해·그 달에 조건이 갖춰지면 '발동', 막히면 '차단'으로 적는다"
        "(원국 구조가 바뀌는 것은 아니다). 구조 작동의 변화이지 길흉이 아니다."
    )
    return tl


# ── 기간 창 구조 줄(채팅·리포트 입력용, 2026-11-13) ─────────────────────────────


def window_structure_lines(
    timelines: Sequence[PatternTimeline], labels: Sequence[str]
) -> list[str]:
    """질문 기간(월·연 라벨 목록)에 운에서 서거나 달라지는 구조를 층별 한 줄씩으로 옮긴다.

    만세력 '구조 배합 흐름'과 같은 타임라인을 읽기만 한다(재판정 없음). 여러 달·여러 해 기간
    질문에는 기간 운세 블록이 없어 운 적용 구조 상태가 LLM 입력에 실리지 않던 공백을 메운다 —
    데굴님 "운에서 들어와 성립되는 구조 정도는 풀이에 반영되어야", "여러 해를 묻는 질문에는 세운
    단위로". 길흉이 아니라 구조 작동의 변화다(도움이 되는 것만 고르지 않는다 — 변동은 전부 싣는다).

    Args:
        timelines: 기간이 걸친 절기 연도의 타임라인(연도 오름차순 권장).
        labels: 질문 기간 라벨 — 월(YYYY-MM, 절기월)은 월운 줄, 연(YYYY)은 세운 줄로 낸다.

    Returns:
        대운 줄(대운 간지마다 한 번)·세운 줄(해마다 한 번)·월운 줄. 해당 달·해가 어느 타임라인에도
        없으면 건너뛴다. 변동이 없으면 '변동 없음'으로 적는다(없다는 사실도 답의 재료).
        대운 줄에는 그 대운이 이 기간에서 덮는 해를 '큰 배경'으로 밝힌다 — 여러 해 흐름에서는
        대운이 가장 큰 배경이고 세운·월운은 그 위의 변화다(데굴님 2026-11-13).
    """
    wanted = list(dict.fromkeys(labels))
    year_labels = {lb for lb in wanted if len(lb) == 4}
    out: list[str] = []
    seen_daewoon: set[str] = set()
    seen_year: set[int] = set()
    # 대운 간지 → 이 기간에서 그 대운이 덮는 해(타임라인 연도).
    covered: dict[str, list[int]] = {}
    for tl in timelines:
        if tl.hour_unknown or not tl.daewoon_ganji:
            continue
        if any(lb in tl.month_labels for lb in wanted) or str(tl.year) in year_labels:
            covered.setdefault(tl.daewoon_ganji, []).append(tl.year)

    def _backdrop(ganji: str) -> str:
        years = sorted(set(covered.get(ganji, [])))
        if len(years) >= 2:
            return f"{years[0]}~{years[-1]}년의 큰 배경"
        return "이 기간의 큰 배경"

    def _changes(cells: Sequence[tuple[str, PatternTimelineCell | None]]) -> str:
        # 신규 성립 칸은 다리별 근거 글자를 괄호로 붙인다 — 어느 글자가 어느 다리인지 엔진이
        # 밝혀, 그 달 운 글자의 십성을 다른 다리로 읽지 않게 한다(2026-11-21).
        parts = [
            f"{name} {c.label}" + (f"({c.legs})" if c.legs else "") for name, c in cells
            if c is not None and c.status != "unchanged"
        ]
        return " · ".join(parts) if parts else "변동 없음"

    for tl in timelines:
        if tl.hour_unknown:
            continue
        idx = {label: i for i, label in enumerate(tl.month_labels)}
        hit = [label for label in wanted if label in idx]
        if not hit and str(tl.year) not in year_labels:
            continue
        if tl.daewoon_ganji and tl.daewoon_ganji not in seen_daewoon:
            seen_daewoon.add(tl.daewoon_ganji)
            out.append(
                f"대운 {tl.daewoon_ganji}(원국 대비 — {_backdrop(tl.daewoon_ganji)}): "
                + _changes([(r.name_ko, r.daewoon) for r in tl.rows])
            )
        if tl.year_ganji and tl.year not in seen_year:
            seen_year.add(tl.year)
            out.append(
                f"세운 {tl.year_ganji} {tl.year}년(대운 대비): "
                + _changes([(r.name_ko, r.year) for r in tl.rows])
            )
        for label in hit:
            i = idx[label]
            ganji = tl.month_ganji[i] if i < len(tl.month_ganji) else ""
            # 줄 머리는 '월운' — 월 라벨로 시작하면 월별 요약 표의 행과 모양이 같아진다.
            out.append(
                f"월운 {label} {ganji}(세운 대비): "
                + _changes([(r.name_ko, r.months[i] if i < len(r.months) else None)
                            for r in tl.rows])
            )
    return out
