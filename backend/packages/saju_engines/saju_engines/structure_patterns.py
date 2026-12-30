"""구조 패턴 감지기 — 기존 분석 결과를 표준 pattern_id 로 재라벨링하는 어댑터.

설계: `doc/v2_2/docs/13_STRUCTURE_PATTERNS.md` (Step ②).

핵심 원칙(설계 §9, inert 확장):
- **기존 감지기 재사용 우선**. 격국 파격(`geokguk_eval._detect_failures`), 격국명,
  종격, 합 작용(`resolve_stem_hap`)을 그대로 읽어 pattern_id 로 매핑한다.
- 신규 감지(`new:`)는 P0 미보유 패턴만 최소 구현(생·순환/제어의 십성 병존 감지).
- **길흉·confidence·favorability 를 만들지 않는다.** `strength` 는 성립 강도(0~1)뿐.
- 이 감지기는 사건 라벨을 생성하지 않는다 — 사전의 `domain_hints`(후보)만 승계.

반환은 감지된 **전체** 목록(내부 보존·회귀 검증용). LLM 노출용 상위 N 선별은
`select_llm_patterns()` 가 담당한다(Step ④에서 배선).
만세력 결과 화면('원국 구조 상세') 노출용 선별은 `select_manse_display_patterns()` 가 담당한다
(family 허용 목록 + 내부 신호 ID 제외, 상한 없음 — 2026-10-17).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from saju_manse_analysis.distribution.ten_god_distribution import GROUPS as _TG_GROUPS
from saju_manse_analysis.relations.hap_modes import resolve_stem_hap
from saju_manse_analysis.sinsal.sinsal_catalog import SASAENG
from saju_manse_analysis.structure.geokguk_eval import _WEAK as _GEOK_WEAK
from saju_manse_analysis.structure.geokguk_eval import _group_counts, _tg_counts

from saju_shared_types.constants import (
    BRANCH_ELEMENT,
    CONTROLS,
    STEM_ELEMENT,
    group_elements,
    hidden_stems_for,
    ten_god,
)
from saju_shared_types.enums import Branch, Stem, TenGod
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.structure_patterns import (
    DetectedPattern,
    StructurePatternDict,
    StructurePatternEntry,
)
from saju_shared_types.twelve_sinsal import self_sinsal_bases

from . import period_v2_config
from .event_scoring import favorability_map
from .health_vulnerability import analyze_health_vulnerability
from .pattern_conditions import (
    CONDITION_IDS,
    NATAL_CONDITION_IDS,
    STRONG_DM_SEAL_BASIS_NOTE,
    WEAK_DM_BASIS_NOTE,
    YIELDS_TO,
    contribution_spec,
    dm_cannot_carry,
    dm_overfed_by_seal,
    evaluate_condition,
    evaluate_suhwa,
    full_group_of,
    natal_condition_input,
)
from .pattern_leg_position import leg_position_note
from .relationship_relative_sinsal import get_relative_sinsal
from .ten_god_element import chain_chart_note

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"
_LEG_GROUP_KO: dict[str, str] = {
    "peer": "비겁", "output": "식상", "wealth": "재성", "officer": "관성", "resource": "인성",
}


def _natal_main_ten_gods(result: ManseV2Result) -> frozenset[str] | None:
    """원국에 드러난 글자의 십성 — 천간(연·월·시)과 지지 본기. 일간은 뺀다. 원국 없으면 None."""
    pillars = result.pillars
    if pillars is None:
        return None
    dm = Stem(pillars.day.stem)
    out: set[str] = set()
    for pos in ("year", "month", "day", "hour"):
        pl = getattr(pillars, pos)
        if pl is None:
            continue
        if pos != "day":
            out.add(str(ten_god(dm, Stem(pl.stem))))
        for hs, kind, _w in hidden_stems_for(Branch(pl.branch)):
            if kind.value == "main":
                out.add(str(ten_god(dm, hs)))
    return frozenset(out)


def _hidden_only_leg_notes(pid: str, main_tgs: frozenset[str] | None) -> list[str]:
    """생극·제어 구조의 다리 가운데 드러난 글자 없이 지장간 세력만으로 선 것의 표기 줄."""
    spec = contribution_spec(pid)
    if spec is None or main_tgs is None:
        return []
    names = [
        _LEG_GROUP_KO.get(full_group_of(leg) or "", "·".join(leg))
        for leg in spec.legs if not (main_tgs & set(leg))
    ]
    if not names:
        return []
    return ["·".join(names) + "은(는) 지장간에만 있음(천간·지지 본기에 드러난 글자 없음)"]
_STORAGE_CLASH_PAIRS = (("辰", "戌"), ("丑", "未"))  # 묘고 충 지지쌍(충개고)
_STORAGE_PUNISH_PAIRS = (("丑", "戌"), ("戌", "未"))  # 묘고 형 지지쌍(충이 아닌 쌍 — 약한 개고)
_COMPILED_DEFAULT = Path(__file__).resolve().parents[3] / "compiled"
STRUCTURE_PATTERNS_VERSION = "1.4.3"  # 1.4.3: 종강격(인성 압도) 항목(2026-12-24)
#: 살중(殺重) 계열 — 관살 전체의 압력으로 서는 패턴(드러난 편관이 없을 수 있다).
_SALJUNG_IDS: frozenset[str] = frozenset({"SALJUNG_YONGIN", "SALJUNG_YONGSIK"})
#: 살중 계열이 편관 없이 섰을 때 근거 줄에 붙는 문구(화면 근거 — 판정·세기 불변).
NO_REVEALED_KILLING_NOTE = "드러난 편관(칠살) 없음 — 정관이 겹쳐 생긴 압박"


#: 오행 순서(상생 순) — 일간 오행에서 몇 칸 뒤인지가 십성군을 정한다.
_ELEMENT_CYCLE: tuple[str, ...] = ("木", "火", "土", "金", "水")
_GROUP_BY_STEP: tuple[str, ...] = ("비겁", "식상", "재성", "관성", "인성")
#: 몸의 부담을 말하는 구조(열조·한습 등)는 십성으로 옮기지 않는다 — 십성 풀이의 재료가 아니다.
_CHART_NOTE_SKIP_FAMILY = "health_burden"


def element_group(day_element: str, element: str) -> str | None:
    """일간 오행 기준으로 그 오행이 어느 십성군인지(비겁·식상·재성·관성·인성). 모르면 None."""
    if day_element not in _ELEMENT_CYCLE or element not in _ELEMENT_CYCLE:
        return None
    step = (_ELEMENT_CYCLE.index(element) - _ELEMENT_CYCLE.index(day_element)) % 5
    return _GROUP_BY_STEP[step]


def element_chart_note(entry: StructurePatternEntry, day_element: str) -> str:
    """오행으로 적힌 구조의 오행을 이 명식의 십성군으로 옮긴 표기 — "火=비겁 · 金=재성".

    사전의 정규화 관계식(`structure`)에 오행 글자가 둘 이상 적힌 오행 구조(family 에
    `element_image`)에만 붙인다. 천간 글자로 적힌 구조(丁·庚 등)와 몸의 부담 구조는 붙이지 않는다.
    일간 오행에서 바로 나오는 계산값이며 성립·강도·길흉 판정에는 쓰지 않는다.

    Args:
        entry: 사전 항목.
        day_element: 일간 오행 글자(木·火·土·金·水). 그 밖의 값이면 빈 문자열.

    Returns:
        "火=비겁 · 金=재성" 꼴 문자열(관계식에 나온 순서). 붙일 것이 없으면 빈 문자열.
    """
    if "element_image" not in entry.family or _CHART_NOTE_SKIP_FAMILY in entry.family:
        return ""
    elements = list(dict.fromkeys(ch for ch in entry.structure if ch in _ELEMENT_CYCLE))
    if len(elements) < 2:
        return ""
    groups = [(e, element_group(day_element, e)) for e in elements]
    if any(g is None for _, g in groups):
        return ""
    return " · ".join(f"{e}={g}" for e, g in groups)


@lru_cache(maxsize=8)
def load_structure_patterns(
    dictionaries_dir: Path = _DICTS_DEFAULT, compiled_dir: Path = _COMPILED_DEFAULT
) -> StructurePatternDict:
    """구조 패턴 사전 로드(캐시). 컴파일 스냅샷 우선, 없으면 원본 폴백(CLAUDE.md 원칙 5)."""
    snapshot = compiled_dir / f"structure_patterns_v{STRUCTURE_PATTERNS_VERSION}.json"
    if snapshot.exists():
        return StructurePatternDict.model_validate(json.loads(snapshot.read_text("utf-8")))
    raw = json.loads((dictionaries_dir / "structure_patterns.json").read_text("utf-8"))
    return StructurePatternDict.model_validate(raw)


# ── 어댑터 매핑 테이블 (기존 감지기 → pattern_id) ──────────────────────────

# 격국 파격 type(geokguk_eval._detect_failures) → pattern_id.
_FAILURE_TO_PID: dict[str, str] = {
    "shangguan_attacks_officer": "SANGGWAN_GYEONGWAN",
    "mixed_officer_killing": "GWANSAL_HONJAP",
    "killing_overwhelms_weak": "GWANDA_SINYAK",
    "wealth_overwhelms_weak": "JAEDA_SINYAK",
    "pyeonin_dosik": "PYEONIN_DOSIK",
    "bigyeob_jaengjae": "GUNGEOP_JAENGJAE",
    "killing_uncontrolled": "GWANSAL_MUJE",
    "resource_overload": "INDA_SINYAK",
    "officer_combined_away": "HAPGEO",
    # 정관격 전용(2026-12-08) — 운 쪽은 운파격 규칙표(格_운파격_식신견관)가 맡으므로 성립 조건표
    # (pattern_conditions)·운 상태 판정에는 넣지 않는다(다른 격의 식신+정관은 파격이 아니다).
    "shiksin_attacks_officer": "SIKSIN_GYEONGWAN",
}

# 파격이 '구제(rescued)'되면 파생되는 제어/통관 패턴 (rescue_evidence 부분일치, ""=무조건).
_RESCUE_DERIVED: dict[str, list[tuple[str, str]]] = {
    "mixed_officer_killing": [("SIKSIN_JESAL", "식신"), ("GWANSAL_YUJE", "")],
    "killing_overwhelms_weak": [
        ("SAL_IN_SANGSAENG", "인성"), ("SIKSIN_JESAL", "식신"),
        ("SALJUNG_YONGIN", "인성"), ("SALJUNG_YONGSIK", "식신"),  # P1 살중용인/용식(F3)
    ],
    # F6(2026-09-17 용어 감사): 파격 구제 근거를 그대로 라벨화 — 관살제겁/재제효인.
    "bigyeob_jaengjae": [("GWANSAL_JEGEOP", "관성")],
    "pyeonin_dosik": [("JAEJE_HYOIN", "재성")],
}

# 전왕(일행득기) special_pattern.name(dominant) → pattern_id (P2, F3).
_DOMINANT_NAME_TO_PID: dict[str, str] = {
    "곡직격": "GOKJIK_GYEOK", "염상격": "YEOMSANG_GYEOK", "가색격": "GASAEK_GYEOK",
    "종혁격": "JONGHYEOK_GYEOK", "윤하격": "YUNHA_GYEOK",
    # 인성이 압도해 일간이 그 세력을 따르는 구조(일간 오행 ≠ 압도 오행, 2026-12-24).
    "종강격": "JONGGANG_GYEOK",
}

# 오행 극제 물상(A多B): (과다 원소, 극/설 당하는 원소, pattern_id) (P1, F3).
_ELEMENT_OVERWHELM: list[tuple[str, str, str]] = [
    ("土", "金", "TODA_GEUMMAE"), ("水", "木", "SUDA_MOKBU"), ("木", "土", "MOKDA_TOBUNG"),
    ("火", "金", "HWADA_GEUMSAK"), ("金", "木", "GEUMDA_MOKJEOL"), ("土", "水", "TODA_SUTAK"),
    ("水", "火", "SUDA_HWAMYEOL"),
]
# F6(2026-09-17): 과다 물상 확장 13종 — 기존 7종과 달리 '약한 쪽'에 세력 하한을 둔다
# (존재하되 결핍 또는 표면 세력 12% 미만). 생자 과다 3 · 설기 과다 5 · 반극 5.
_ELEMENT_OVERWHELM_WEAK: list[tuple[str, str, str]] = [
    ("木", "火", "MOKDA_HWASIK"), ("火", "土", "HWADA_TOCHO"), ("金", "水", "GEUMDA_SUTAK"),
    ("木", "水", "MOKDA_SUCHUK"), ("火", "木", "HWADA_MOKBUN"), ("土", "火", "TODA_HWAHOE"),
    ("金", "土", "GEUMDA_TOBYEON"), ("水", "金", "SUDA_GEUMCHIM"),
    ("木", "金", "MOKGYEON_GEUMGYEOL"), ("土", "木", "TOJUNG_MOKJEOL"),
    ("水", "土", "SUDA_TORYU"), ("火", "水", "HWAYEOM_SUYEOL"), ("金", "火", "GEUMDA_HWASIK"),
]
_WEAK_VIS = 12.0  # '존재하되 약' 표면 세력 상한(%)
_THICK_VIS = 30.0  # '두터움/왕' 표면 세력 하한(%) — 목토소통·토수지소
# 두 오행 배합(F6): (일간 오행, 상대 오행, pattern_id, 배제 과다 패턴, 일간 비신약 요구).
# 상생 3종은 일간이 신약이 아니고(약한 일간의 生은 설기) 상대 오행이 결핍이 아니며 대응
# 과다 물상이 미성립일 때, 상극 2종은 극당하는 쪽 일간이 버틸 때(비신약·상대 비과다) 성립.
# 글자 존재 ≠ 작용 성립 → depends 모드. 마지막 원소 = 상대 오행 과다 시 배제 여부.
_ELEMENT_HARMONY: list[tuple[str, str, str, str, bool]] = [
    ("火", "土", "HWATO_SEONGJA", "HWADA_TOCHO", False),
    ("土", "金", "TOGEUM_YUKSU", "TODA_GEUMMAE", False),
    ("水", "木", "SUMOK_CHEONGHWA", "SUDA_MOKBU", False),
    ("木", "金", "GEUMMOK_DONGRYANG", "GEUMDA_MOKJEOL", True),
    ("金", "火", "HWAGEUM_JUIN", "HWADA_GEUMSAK", True),
]
# 조토·습토(2026-10-27 데굴님 승인 — 용어 감사 B 등급 '조토/습토 규칙' 확정): 지지 글자로만
# 판정한다. 戌·未 는 지장간에 丁火를 품은 마른 흙, 辰·丑 은 癸水를 품은 젖은 흙. 천간 戊·己 의
# 월령 의존 판정은 근거 범위 밖이라 넣지 않는다.
_DRY_EARTH_BRANCHES = {"戌", "未"}
_WET_EARTH_BRANCHES = {"辰", "丑"}
_WET_EARTH_MIN = 2  # 습토회화 — 젖은 흙 지지 2개 이상
_WINTER_BRANCHES = {"亥", "子", "丑"}
_SUMMER_BRANCHES = {"巳", "午", "未"}
_TRANSFORM_GEOK: dict[str, str] = {  # 化神 오행 → 화기격 pattern_id (F6)
    "土": "HWATO_GYEOK", "金": "HWAGEUM_GYEOK", "水": "HWASU_GYEOK",
    "木": "HWAMOK_GYEOK", "火": "HWAHWA_GYEOK",
}
_RESOURCE_MODEL_TYPES = {"resource_as_yongsin", "resource_curbs_output", "resource_pattern_officer"}
_OUTPUT_MODEL_TYPES = {"eokbu_normal", "output_as_yongsin"}
_RESOURCE_TG = {TenGod.JEONGIN, TenGod.PYEONIN}
_STRONG_BANDS = {"신강", "태신강"}  # 7단계 밴드(strength_score, 2026-10-07) 강측
_WEAK_BANDS = {"신약", "태신약"}  # 7단계 밴드(strength_score) 약측

# ── P0 원국 세력 보정 2중 판정(2026-10-17 데굴님 승인 "기존 임계로 충분") ──
# 억부 6종은 개수 기준(천간 3+지지 본기 4 = 7칸, 기존 발동)과 보정 세력 기준
# (`effective_percent` 그룹 합: 지장간 비율·자리 가중·월령 본기·투간·공망 반영)을 **같은 임계**로
# 둘 다 평가한다. 절대 칸수 규칙은 7칸 비율로 환산(2칸→28.5%, 1칸→14.3%). 신약 조건은 각 패턴의
# 개수 규칙이 쓰는 밴드 집합을 그대로 따른다(격국 파격 어댑터=중화신약 포함, 엔진 규칙=신약·태신약).
# 둘 다 성립=뚜렷한 성립(0.8) / 하나만=약한 성립(0.5). 재다(개수)와 재왕(세력)을 가르는 장치이며
# 점수·용신·신강약에는 관여하지 않는다. SSOT: doc/v2_2/PATTERN_TRANSIT_STATES.md §1.
_P0_STRONG = 0.8
_P0_WEAK = 0.5
_P0_SEVEN_SLOTS = 7.0
#: pid → (표면·보정 비교에 쓰는 대표 그룹)
_P0_MAIN_GROUP: dict[str, str] = {
    "JAEDA_SINYAK": "wealth", "GWANDA_SINYAK": "officer", "INDA_SINYAK": "resource",
    "SEOLGI_TAEGWA": "output", "GUNGEOP_JAENGJAE": "peer", "BIGEOP_TALJAE": "peer",
}
_PUNISHMENT_TRIPLES = (frozenset({"寅", "巳", "申"}), frozenset({"丑", "戌", "未"}))
_SASAENG_STR = {str(b.value) for b in SASAENG}  # 사생지(寅申巳亥) 한자
_STORAGE_BRANCHES = {"辰", "戌", "丑", "未"}  # 사고(잡기) 지지
_WEALTH_OFFICER_TG = {TenGod.JEONGJAE, TenGod.PYEONJAE, TenGod.JEONGGWAN, TenGod.PYEONGWAN}

# 격국 주격명 → pattern_id (P0 미보유 격은 매핑 생략).
_GEOK_NAME_TO_PID: dict[str, str] = {
    "정관격": "JEONGGWAN_GYEOK",
    "편관격": "CHILSAL_GYEOK",
    "식신격": "SIKSIN_GYEOK",
    "상관격": "SANGGWAN_GYEOK",
    "정인격": "JEONGIN_GYEOK",
    "편인격": "PYEONIN_GYEOK",
}

# 종격(special_pattern.name) → pattern_id.
_FOLLOW_NAME_TO_PID: dict[str, str] = {
    "종재격": "JONGJAE_GYEOK",
    "종살격": "JONGSAL_GYEOK",
    "종아격": "JONGA_GYEOK",  # P2, F3
    "종세격": "JONGSE_GYEOK",  # P2, F3
}

# 생·순환/제어 병존 규칙: pattern_id → (필수 개별 십성, 필수 그룹). 둘 다 충족 시 감지.
# exam_outcome_patterns 의 '패턴 쌍이 모두 있으면 적용'을 원국 구조로 일반화(detector_source: new).
# 2026-10-17 폐기(참고용 보존): 공존 규칙은 pattern_conditions 의 성립 조건으로 대체됐다.
_PRESENCE_RULES: list[tuple[str, tuple[str, ...], tuple[str, ...]]] = [
    ("SIKSIN_SAENGJAE", ("식신",), ("wealth",)),
    ("SANGGWAN_SAENGJAE", ("상관",), ("wealth",)),
    ("SIKSANG_SAENGJAE", ("식신", "상관"), ("wealth",)),
    ("JAE_SAENGGWAN", ("정관",), ("wealth",)),
    ("GWAN_IN_SANGSAENG", ("정관",), ("resource",)),
    ("SAL_IN_SANGSAENG", ("편관",), ("resource",)),
    ("JAE_SAENGSAL", ("편관",), ("wealth",)),
    ("SIKSIN_JESAL", ("식신", "편관"), ()),
    ("SANGGWAN_JESAL", ("상관", "편관"), ()),
    ("SANGGWAN_PAEIN", ("상관", "정인"), ()),  # P1, F3 — 상관패인
]


_MAX_LLM_PATTERNS = 6  # LLM 노출 상한(설계 §8, 토큰 가드).


def select_llm_patterns(
    patterns: list[DetectedPattern],
    *,
    domains: set[str] | None = None,
    max_count: int = _MAX_LLM_PATTERNS,
) -> list[DetectedPattern]:
    """LLM 노출용 상위 N 선별. 전체 감지는 호출측이 별도 보존한다(내부/LLM 분리, 설계 §8).

    `domains`(질문 도메인의 EventKeyV2 집합)가 주어지면 domain_hints 가 겹치는 패턴을 앞으로
    정렬(도메인 우선)한 뒤 상위 N 을 취한다 — 매칭이 6개 미만이면 나머지는 strength 순으로
    채워 빈 목록을 만들지 않는다(soft filter). `domains=None`(일반 질문)이면 strength desc 결정적.
    질문 가변 경로 전용이며, 캐시 프리픽스에는 넣지 않는다(질문마다 값이 달라짐).
    """
    ranked = sorted(patterns, key=lambda d: d.strength, reverse=True)
    if domains:
        ranked = sorted(ranked, key=lambda d: bool(set(d.domain_hints) & domains), reverse=True)
    return ranked[:max_count]


# ── 만세력 화면 노출 선별(2026-10-17 데굴님 승인) ─────────────────────────────
# 만세력 결과 페이지 '원국 구조 상세'에 보여줄 구조 배합. 격국·합충·형·이동·건강 부담 family 는
# 격국/형충회합/분포 섹션이 이미 다루므로 제외하고, 십성 배합·오행 배합 family 만 남긴다.
_MANSE_DISPLAY_FAMILIES: frozenset[str] = frozenset({
    "generation_flow", "mediation", "control", "overload", "conflict",
    "mixed_structure", "element_image",
})
# 위 family 에 속하지만 전통 용어가 아닌 내부 신호 라벨(과다·결핍·용신 유력 등 다른 섹션과
# 중복되거나 집계 신호인 것)과, 형충회합 섹션이 이미 표기하는 삼형은 ID 로 제외한다.
_MANSE_DISPLAY_EXCLUDED_IDS: frozenset[str] = frozenset({
    "YONGSIN_YURYEOK", "YONGSIN_MURYEOK",
    "RESOURCE_SUPPORT_WEAK", "MULTI_RELATION_STRESS", "ACTION_PRESSURE_EXCESS",
    "CONTROL_RESOURCE_DEFICIT", "SHARP_INJURY_AUXILIARY",
    "WEALTH_EXPOSURE_WITH_WEAK_CONTROL", "DOCUMENT_AUTHORITY_CONFLICT",
    "IDENTITY_AUTHORIZATION_STRESS",
    "ELEMENT_EXCESS_ACTIVE", "ELEMENT_DEFICIENCY_ACTIVE", "CLIMATE_IMBALANCE_ACTIVE",
    "HEAT_DRYNESS_BURDEN", "COLD_DAMP_BURDEN", "RECOVERY_RESOURCE_WEAK",
    "SAME_AREA_REPEATED_STRESS", "FLOW_STAGNATION_BURDEN",
    "THREE_PUNISHMENT_COMPLETE", "THREE_PUNISHMENT_PARTIAL",
})


def select_manse_display_patterns(patterns: list[DetectedPattern]) -> list[DetectedPattern]:
    """만세력 화면 '원국 구조 상세' 노출용 선별(상한 없음, 입력 순서 보존).

    `detect_structure_patterns()` 전체 결과에서 ①노출 family(`_MANSE_DISPLAY_FAMILIES`)와
    하나라도 겹치고 ②내부 신호 ID(`_MANSE_DISPLAY_EXCLUDED_IDS`)가 아닌 것만 남긴다.
    LLM 노출(`select_llm_patterns`)과 독립이며 점수·길흉에 영향을 주지 않는다(inert).

    Args:
        patterns: 감지 전체 목록(strength desc 정렬 상태를 그대로 보존한다).

    Returns:
        화면 노출 대상 `DetectedPattern` 목록.
    """
    return [
        d for d in patterns
        if d.pattern_id not in _MANSE_DISPLAY_EXCLUDED_IDS
        and bool(set(d.family) & _MANSE_DISPLAY_FAMILIES)
    ]


def hour_unknown_confirmed_ids(result: ManseV2Result) -> set[str] | None:
    """시주 미상 명식에서 '후보 전부 일치'로 확정 가능한 패턴 ID 집합. 시간이 있으면 None.

    시주 미상 정책(doc/v2_2/HOUR_UNKNOWN_POLICY.md): 불완전 정보는 확정이 아니다. 후보 시진
    (추정 시진·시간대·변형으로 좁힌 범위) **전부**에서 감지된 패턴만 확정으로 쓰고, 일부에서만
    성립하는 패턴은 화면·LLM 입력에서 뺀다. 후보 비교 자료가 없으면(구버전 결과) 빈 집합을
    돌려 3기둥 감지를 확정으로 쓰지 않는다.
    """
    if result.pillars is None or result.pillars.hour is not None:
        return None
    hu = result.hour_unknown
    if hu is None or not hu.candidates:
        return set()
    sets = [set(c.structure_pattern_ids) for c in hu.candidates]
    return set.intersection(*sets) if sets else set()


def _p0_effective_ok(pid: str, eg: dict[str, float], band: str) -> bool:
    """보정 세력 기준 성립 여부.

    각 패턴의 개수 규칙과 같은 임계를 `effective_percent` 그룹 합(%)에 적용한다.
    """
    two = 2.0 / _P0_SEVEN_SLOTS * 100.0  # 28.57
    one = 1.0 / _P0_SEVEN_SLOTS * 100.0  # 14.29
    if pid == "JAEDA_SINYAK":
        return eg["wealth"] >= 30.0 and band in _GEOK_WEAK
    if pid == "GWANDA_SINYAK":
        return eg["officer"] >= two and band in _GEOK_WEAK
    if pid == "INDA_SINYAK":
        # 신강·태신강이면 '신약'이 아니다 — 인성 과다로 강한 일간은 인왕신왕이 담당(2026-11-13).
        return (
            band not in _STRONG_BANDS
            and eg["resource"] >= 40.0
            and (eg["output"] + eg["wealth"]) <= 20.0
        )
    if pid == "SEOLGI_TAEGWA":
        return band in _WEAK_BANDS and eg["output"] >= 35.0
    if pid == "GUNGEOP_JAENGJAE":
        return eg["peer"] >= 35.0 and eg["wealth"] >= 10.0
    if pid == "BIGEOP_TALJAE":
        return (eg["peer"] >= two and eg["wealth"] >= one
                and not _p0_effective_ok("GUNGEOP_JAENGJAE", eg, band))
    return False


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def detect_structure_patterns(
    result: ManseV2Result,
    *,
    dictionaries_dir: Path = _DICTS_DEFAULT,
    apply_hour_unknown_policy: bool = True,
) -> list[DetectedPattern]:
    """원국 결과에서 구조 패턴을 감지한다(strength desc 정렬, 전체 반환).

    Args:
        result: 만세력 통합 결과. `pillars`/`geokguk`/`structure_analysis`/
            `yongsin_analysis` 를 읽는다(없으면 해당 감지 생략).
        dictionaries_dir: 사전 디렉토리(테스트 오버라이드용).
        apply_hour_unknown_policy: 시주 미상이면 '후보 전부 일치' 패턴만 남긴다(기본). False 는
            3기둥 감지 원본이 필요한 감사·테스트 전용 — 운영 경로에서 끄지 않는다.

    Returns:
        감지된 `DetectedPattern` 전체(중복 pattern_id 없음). 길흉 미확정.
    """
    dic = load_structure_patterns(dictionaries_dir)
    by_id: dict[str, StructurePatternEntry] = {p.pattern_id: p for p in dic.patterns}
    out: list[DetectedPattern] = []
    seen: set[str] = set()
    # 성립 조건 SSOT(pattern_conditions) — 조건이 정의된 패턴은 어떤 경로(격국 구제 어댑터 등)로
    # 발동하더라도 원국 세력 조건을 통과해야 성립한다(원국 감지 ↔ 운 판정 일치, 2026-10-17 검수).
    cond_in = natal_condition_input(result)
    hour_known = result.pillars is not None and result.pillars.hour is not None
    main_tgs = _natal_main_ten_gods(result)
    day_element = str(result.pillars.day.stem_element) if result.pillars is not None else ""

    def emit(pid: str, strength: float, scope: str, extra: tuple[str, ...] = ()) -> None:
        if pid in seen:
            return
        entry = by_id.get(pid)
        if entry is None:
            return
        # 인다신약은 어떤 경로(격국 파격 어댑터·표면 개수·보정 세력)로 와도 신강·태신강 원국에서는
        # 서지 않는다 — 인왕신왕과 함께 서던 모순 제거(2026-11-13 데굴님 결정).
        if pid == "INDA_SINYAK" and cond_in is not None and cond_in.band in _STRONG_BANDS:
            return
        if pid in CONDITION_IDS and cond_in is not None:
            cond = evaluate_condition(pid, cond_in)
            if cond is None or not cond.ok:
                return
        seen.add(pid)
        ev = list(entry.evidence) + [e for e in extra if e]
        # 다리 세력이 지장간(중기·여기)에서만 온 성립은 그 사실을 근거 줄에 밝힌다(2026-11-21 —
        # 판정은 그대로, 드러난 글자가 없는 십성을 있는 글자처럼 서술하지 않게).
        ev += _hidden_only_leg_notes(pid, main_tgs)
        # 살중(殺重)은 관살 전체의 압력으로 선다(pattern_conditions). 드러난 편관이 없는 원국은
        # 정관이 겹친 경우라 그 사실을 근거 줄에 밝힌다(2026-12-08 — 없는 편관을 있는 글자처럼
        # 서술하지 않게. 판정은 그대로).
        if pid in _SALJUNG_IDS and main_tgs is not None and "편관" not in main_tgs:
            ev.append(NO_REVEALED_KILLING_NOTE)
        out.append(
            DetectedPattern(
                pattern_id=entry.pattern_id,
                name_ko=entry.name_ko,
                name_hanja=entry.name_hanja,
                family=list(entry.family),
                strength=round(_clamp(strength, 0.0, 1.0), 3),
                scope=scope,
                polarity_mode=entry.polarity_mode,
                favorability=None,
                domain_hints=list(entry.domain_hints),
                evidence=ev,
                llm_tag=entry.llm_tag,
                chart_note=(
                    element_chart_note(entry, day_element)
                    or chain_chart_note(entry.structure, entry.family, day_element)
                ),
                classical_note=entry.classical_note,
                aliases=list(entry.aliases),
                # 일간이 힘을 쓰는 구조가 신약·태신약 원국에 서면 근거 줄에 신약형을 밝힌다
                # (2026-11-13 — 성립은 두되 감당 부족을 항상 표기). 시주 미상은 신강약이 미확정이라
                # 붙이지 않는다(HOUR_UNKNOWN_POLICY — 세력 판정 미계산).
                # 살인상생이 신강·인성 강 원국에 서면 그 사실을 밝힌다(2026-12-30 — 子平眞詮
                # "身强印旺，透煞孤貧"). 두 근거는 밴드가 달라 함께 붙지 않는다.
                basis_note=(
                    WEAK_DM_BASIS_NOTE
                    if cond_in is not None and hour_known and dm_cannot_carry(pid, cond_in.band)
                    else STRONG_DM_SEAL_BASIS_NOTE
                    if cond_in is not None and hour_known
                    and dm_overfed_by_seal(pid, cond_in.band, cond_in.g("resource"))
                    else ""
                ),
                # 구조를 이루는 두 십성 글자의 자리(2026-12-29) — 성립은 위에서 이미 정해졌고
                # 여기서는 표기만 붙인다. 시주 미상·드러난 글자 없는 다리는 빈 문자열.
                position_note=(
                    leg_position_note(result, pid)
                    if period_v2_config.STRUCTURE_LEG_POSITION_NOTE_ENABLED else ""
                ),
            )
        )

    pillars = result.pillars
    if pillars is None:
        return out

    counts = _tg_counts(pillars)
    groups = _group_counts(counts)
    total = sum(groups.values()) or 1

    # ── A. 격국 (adapter: GeokgukResult) ──
    geok = result.geokguk
    if geok is not None:
        conf = geok.evaluation.pattern_confidence if geok.evaluation is not None else 0.5
        main_pid = _GEOK_NAME_TO_PID.get(geok.main_structure or "")
        if main_pid:
            emit(main_pid, conf, "natal", (f"주격 {geok.main_structure}",))
        sp = geok.special_pattern
        if sp is not None and sp.get("type") == "follow":
            fpid = _FOLLOW_NAME_TO_PID.get(str(sp.get("name", "")))
            if fpid:
                emit(fpid, float(sp.get("confidence", 0.5)), "natal", (str(sp.get("name", "")),))
        if sp is not None and sp.get("type") == "dominant":  # 전왕(일행득기) — P2, F3
            dpid = _DOMINANT_NAME_TO_PID.get(str(sp.get("name", "")))
            if dpid:
                emit(dpid, float(sp.get("confidence", 0.5)), "natal", (str(sp.get("name", "")),))

        # ── B. 파격 어댑터 (conflict/overload/control) ──
        if geok.evaluation is not None:
            for f in geok.evaluation.failures:
                if not f.get("active"):
                    continue
                # 세력 기준만으로 잡힌 병(2026-12-29 재다신약)은 여기서 건너뛴다 — 이 어댑터가
                # 2중 판정(H절)의 '개수 기준' 다리라, 실으면 '약한 성립(보정 세력만)' 구분이
                # 사라진다.
                if f.get("basis") == "force":
                    continue
                ftype = str(f.get("type", ""))
                rescued = bool(f.get("rescued"))
                pid = _FAILURE_TO_PID.get(ftype)
                if pid:
                    emit(pid, 0.5 if rescued else 0.75, "natal", (str(f.get("evidence", "")),))
                for dpid, needle in _RESCUE_DERIVED.get(ftype, []):
                    if rescued and (needle == "" or needle in str(f.get("rescue_evidence", ""))):
                        emit(dpid, 0.55, "natal", (str(f.get("rescue_evidence", "")),))

    # ── C. 생극·제어 성립 조건(SSOT: pattern_conditions — 2026-10-17 데굴님 검수) ──
    # 종전 공존 규칙(_PRESENCE_RULES: 식신+편관 존재=식신제살)을 폐기하고, 고전 전제(살왕·
    # 인극식 방해·재불괴인·식상상관 등)를 담은 조건 함수를 원국 세력(effective_percent)으로
    # 평가한다. 운 적용 판정도
    # 같은 함수를 쓰므로 "원국 성립인데 운 모델로는 원국부터 미작동"이 생기지 않는다.
    if cond_in is not None:
        for pid in NATAL_CONDITION_IDS:
            res = evaluate_condition(pid, cond_in)
            if res is not None and res.ok:
                emit(pid, _clamp(0.4 + res.metric / 100.0, 0.4, 0.85), "natal", tuple(res.evidence))

    # 비겁탈재(new): 비겁 2+ & 재성 존재 & 군겁쟁재(강)까지는 아닌 경증(과발화 방지).
    if (
        "BIGEOP_TALJAE" not in seen
        and "GUNGEOP_JAENGJAE" not in seen
        and groups["peer"] >= 2
        and groups["wealth"] >= 1
    ):
        emit("BIGEOP_TALJAE", _clamp(0.35 + 0.1 * groups["peer"], 0.35, 0.7), "natal")

    # 인다신약 병존 폴백(new): 인성 과다(≥40%) + 실행 축(식상+재) 미약.
    if "INDA_SINYAK" not in seen and groups["resource"] / total >= 0.40 and (
        groups["output"] + groups["wealth"]
    ) / total <= 0.20:
        emit("INDA_SINYAK", _clamp(0.4 + groups["resource"] / total, 0.4, 0.8), "natal")

    # ── D. 합 작용 (adapter: resolve_stem_hap) — 합래/합거/합반 ──
    # 오행→역할 맵(favorability_map). canonical_roles 는 역할→오행 키라 뒤집어 쓰면 빈 맵이 된다
    # (F6 에서 발견·수정 — 이전엔 affected.role 이 항상 '' 이었다).
    fav = favorability_map(result)
    gwansal_mixed = counts.get("정관", 0) >= 1 and counts.get("편관", 0) >= 1
    for r in resolve_stem_hap(pillars, fav):
        scope = "luck" if r.luck_origin else "natal"
        pair = f"{r.pair[0]}{r.pair[1]}합"
        if r.chart_transform and r.transform_element and not r.luck_origin:  # 화기격 5종(F6)
            tpid = _TRANSFORM_GEOK.get(r.transform_element)
            if tpid:
                real = any("진화" in n for n in r.notes)
                emit(tpid, 0.6 if real else 0.45, "natal",
                     (pair, "진화(일간 무근)" if real else "가화(일간 유근)"))
        if r.hap_mode == "transform":
            continue  # 합화(化)는 P0 combination_clash 밖 — 합화격/용신 계층 소관
        affected_tg = {a.ten_god for a in r.affected}
        # 연간–시간 합은 멀리 떨어져 2~3할만 듣는 합이라 묶임(합반)으로 세지 않는다 — 합반·
        # 거살유관·거관유살·기신합거·탐합망극이 서지 않는다(2026-12-30 데굴님 승인, 쟁합은 그대로).
        bind = r.hap_mode == "bind" and not r.far_weakened
        # 원국 합은 direction 없이 bind(합반)로만 판정되므로 거살/거관/기신합거는 bind·away 공통.
        bound_or_away = bind or r.direction == "away"
        if bound_or_away and gwansal_mixed:  # 거살유관/거관유살(F6): 관살 병존 + 편관/정관 묶임
            if "편관" in affected_tg and "정관" not in affected_tg:
                emit("GEOSAL_YUGWAN", 0.55, scope, (pair, "편관 합반·정관 잔류"))
            elif "정관" in affected_tg and "편관" not in affected_tg:
                emit("GEOGWAN_YUSAL", 0.55, scope, (pair, "정관 합반·편관 잔류"))
        if bound_or_away and any(a.role in ("기신", "구신") for a in r.affected):
            emit("GISIN_HAPGEO", 0.55, scope, (pair, "기·구신 합에 묶임"))  # 기신합거(F6)
        if r.direction == "away":
            emit("HAPGEO", 0.6, scope, (pair,))
        # 합래(HAPRAE)는 내지 않는다(2026-10-25 사문 정리) — 엔진이 direction='toward' 를
        # 할당한 적이 없어 도달 불가였다. 운 글자가 원국 글자를 데려오는 뜻은 bind·away 의
        # notes("운 글자 합래")로 서술만 남긴다. 사전 항목은 보존(detector_source 에 미도달 표기).
        if bind:
            emit("HAPBAN", 0.55, scope, (pair,))
            # 탐합망극(F6): 묶인 천간이 원국의 다른 천간(합 밖)을 극하는 오행이면 그 극이 약해진다.
            bound_pos = set(r.positions)
            other_els = {
                STEM_ELEMENT[Stem(p.stem)]
                for pos in ("year", "month", "day", "hour")
                if pos not in bound_pos and (p := getattr(pillars, pos)) is not None
            }
            if any(CONTROLS[STEM_ELEMENT[Stem(a.stem)]] in other_els for a in r.affected):
                emit("TAMHAP_MANGGEUK", 0.5, scope, (pair, "극하는 천간이 합에 묶임"))
        if r.contend:  # 쟁합·투합 — P1, F3
            emit("JAENGHAP", 0.55, scope, (pair,))

    # ── E. 충동 / 합충병견 / 충중봉합 (adapter: StructureAnalysis.interactions) ──
    # relation_type 은 영문 enum 값(clash / six_combination / three_harmony / stem_combination /
    # directional / half_harmony / ...). 한글이 아님에 주의.
    sa = result.structure_analysis
    if sa is not None:
        has_hap = False
        hap_members: set[str] = set()
        chung_member_sets: list[set[str]] = []
        for it in sa.interactions:
            rt = it.relation_type
            if "combination" in rt or "harmony" in rt or rt == "directional":  # 합류(천간합~방합)
                has_hap = True
                hap_members |= set(it.members)
            if rt == "clash":  # 지지충
                if not chung_member_sets:
                    emit("CHUNGDONG", 0.6, "natal", ("".join(it.members),))
                chung_member_sets.append(set(it.members))
        if has_hap and chung_member_sets:  # 합충병견 — P1(F4)
            emit("HAPCHUNG_BYEONGGYEON", 0.55, "natal", ("합·충 공존",))
            if any(cm & hap_members for cm in chung_member_sets):  # 충중봉합
                emit("CHUNGJUNG_BONGHAP", 0.5, "natal", ("충-합 지지 공유",))
        # 제살태과는 섹션 C(조건 SSOT)에서 판정한다(2026-10-17 — 종전 개수 규칙 폐기).

    # ── F. 묘고(墓庫) 구조 (adapter: health_vulnerability 입묘 / wealth_capacity 개고) ──
    # 원국 구조 존재만 감지한다(운 activation 은 EventEngine 소관). 셋 다 natal 판정 가능.
    natal_branches = {
        p.branch
        for pos in ("year", "month", "day", "hour")
        if (p := getattr(pillars, pos)) is not None
    }
    hv = analyze_health_vulnerability(result)
    if hv.day_master_tomb_branch in natal_branches or hv.food_god_tomb_branch in natal_branches:
        emit("IPMYO", 0.55, "natal", ("일간/식신 묘지 지지 존재",))
    if any(a in natal_branches and b in natal_branches for a, b in _STORAGE_CLASH_PAIRS):
        emit("CHUNGGAE", 0.6, "natal", ("묘고 충 지지쌍 존재",))
    else:
        # 개고(開庫) — 창고가 충 없이 형으로 열려 있는 원국(2026-11-13). 종전 조건은 '같은 창고
        # 지지 중복'이었는데 그것이 창고를 연다는 근거를 찾지 못했다(검색). 충으로 열린 경우는
        # 위 충개가 말하므로, 여기서는 형(丑戌·戌未)으로 열린 경우만 낸다 — 창고 층
        # (`storage_gates`)의 '약하게 열려 있음'과 같은 기준.
        opened_by_punish = sorted(
            f"{a}{b}" for a, b in _STORAGE_PUNISH_PAIRS
            if a in natal_branches and b in natal_branches
        )
        if opened_by_punish:
            emit("GAEGO", 0.5, "natal", (f"묘고 형({'·'.join(opened_by_punish)})으로 열림",))

    # 득비이재(new, P1): 재다신약을 비겁으로 운용.
    if "DEUKBI_IJAE" not in seen and "JAEDA_SINYAK" in seen and groups["peer"] >= 1:
        emit("DEUKBI_IJAE", 0.5, "natal", ("재다신약+비겁 운용",))

    # ── G. 오행 물상 · 신강약×재성 (F3, adapter: force_analysis) ──
    force = result.force_analysis
    if force is not None:
        fe = force.five_elements
        exc = set(fe.excessive_elements)
        defi = set(fe.deficient_elements)
        vis = fe.visible_percent
        band = force.strength.band
        ge = group_elements(STEM_ELEMENT[Stem(pillars.day.stem)])
        dm_el, wealth_el, resource_el = str(ge["peer"]), str(ge["wealth"]), str(ge["resource"])

        for strong_el, weak_el, pid in _ELEMENT_OVERWHELM:  # 오행 극제 물상
            if strong_el in exc and vis.get(weak_el, 0.0) > 0 and weak_el not in exc:
                emit(pid, 0.55, "natal", (f"{strong_el}과다·{weak_el} 존재",))
        # 과다 물상 확장 13종(F6): 과다 + 상대 오행 '존재하되 약'(결핍 또는 12% 미만).
        for strong_el, weak_el, pid in _ELEMENT_OVERWHELM_WEAK:
            wv = vis.get(weak_el, 0.0)
            if strong_el in exc and wv > 0 and (weak_el in defi or wv < _WEAK_VIS):
                emit(pid, 0.5, "natal", (f"{strong_el}과다·{weak_el} 약({wv:.0f}%)",))
        if (
            dm_el == "木" and vis.get("火", 0.0) > 0 and "火" not in defi
            and "MOKDA_HWASIK" not in seen  # F6: 목다화식이면 '통명' 아님
        ):
            emit("MOKHWA_TONGMYEONG", 0.55, "natal", ("木일간·火 통명",))
        # 조토불생금·습토회화(2026-10-27) — 토생금·화생토가 글자 존재만으로 성립하지 않는 예외.
        _natal_brs = [
            p.branch for pos in ("year", "month", "day", "hour")
            if (p := getattr(pillars, pos)) is not None
        ]
        _dry = [b for b in _natal_brs if b in _DRY_EARTH_BRANCHES]
        _wet = [b for b in _natal_brs if b in _WET_EARTH_BRANCHES]
        _water_v = vis.get("水", 0.0)
        if (
            _dry and not _wet and vis.get("金", 0.0) > 0
            and ("水" in defi or _water_v < _WEAK_VIS)
        ):
            emit("JOTO_BULSAENGGEUM", 0.5, "natal",
                 (f"조토 {'·'.join(_dry)}·습토 없음·水 약({_water_v:.0f}%)",))
        _fire_v = vis.get("火", 0.0)
        if len(_wet) >= _WET_EARTH_MIN and _fire_v > 0 and ("火" in defi or _fire_v < _WEAK_VIS):
            emit("SEUPTO_HOEHWA", 0.5, "natal",
                 (f"습토 {'·'.join(_wet)}·火 약({_fire_v:.0f}%)",))
        # 두 오행 배합(F6): 일간 오행 × 상대 오행. 대응 과다 물상 미성립이 전제.
        for base_el, other_el, pid, excl_pid, excl_other_exc in _ELEMENT_HARMONY:
            if dm_el != base_el or vis.get(other_el, 0.0) <= 0 or other_el in defi:
                continue
            if excl_pid in seen or band in _WEAK_BANDS:
                continue
            # 마른 흙이 금을 기르지 못하면 토금육수(土生金 배합)는 성립하지 않는다(2026-10-27).
            if pid == "TOGEUM_YUKSU" and "JOTO_BULSAENGGEUM" in seen:
                continue
            if excl_other_exc and other_el in exc:
                continue
            emit(pid, 0.5, "natal", (f"{base_el}일간({band})·{other_el} 존재",))
        if (  # 금백수청(F6): 금수상관 조건 + 일간 비신약 + 탁수·열조 배제(金/土/火 과다 없음).
            dm_el == "金" and vis.get("水", 0.0) > 0 and "水" not in defi
            and band not in _WEAK_BANDS and not ({"金", "土", "火"} & exc)
        ):
            emit("GEUMBAEK_SUCHEONG", 0.5, "natal", ("金일간·水 청",))
        if (  # 목토소통(F6): 土 일간 두터움 + 木 존재, 목다토붕 미성립.
            dm_el == "土" and vis.get("木", 0.0) > 0 and "木" not in defi
            and ("土" in exc or vis.get("土", 0.0) >= _THICK_VIS) and "MOKDA_TOBUNG" not in seen
        ):
            emit("MOKTO_SOTONG", 0.5, "natal", (f"土 두터움({vis.get('土', 0.0):.0f}%)·木 존재",))
        if (  # 토수지소(F6): 水 일간 왕 + 土 존재, 토다수탁 미성립.
            dm_el == "水" and vis.get("土", 0.0) > 0 and "土" not in defi
            and ("水" in exc or vis.get("水", 0.0) >= _THICK_VIS) and "TODA_SUTAK" not in seen
        ):
            emit("TOSU_JISO", 0.5, "natal", (f"水 왕({vis.get('水', 0.0):.0f}%)·土 존재",))
        # 조후 명칭(F6): 월지 계절 × 일간 오행 × 火/水 유무.
        natal_stem_els = {
            str(STEM_ELEMENT[Stem(p.stem)])
            for pos in ("year", "month", "day", "hour")
            if (p := getattr(pillars, pos)) is not None
        }
        mb = pillars.month.branch if pillars.month is not None else ""
        if dm_el == "木" and mb in _WINTER_BRANCHES and vis.get("火", 0.0) > 0:
            revealed = "火" in natal_stem_els
            emit("HANMOK_HYANGYANG", 0.55 if revealed else 0.45, "natal",
                 (f"겨울({mb})·火 " + ("투간" if revealed else "지장"),))
        fire_lack = "火" in defi or vis.get("火", 0.0) == 0
        water_lack = "水" in defi or vis.get("水", 0.0) == 0
        if dm_el in ("金", "水") and mb in _WINTER_BRANCHES and fire_lack:
            emit("GEUMHAN_SURAENG", 0.5, "natal", (f"겨울({mb})·火 결핍",))
        if dm_el in ("火", "土") and mb in _SUMMER_BRANCHES and water_lack:
            emit("HWAYEOM_TOJO", 0.5, "natal", (f"여름({mb})·水 결핍",))
        # 천간·지지 비유(F6): 글자 존재 기반, context_only(작용 성립은 별도).
        dm_stem = pillars.day.stem
        other_stems = [
            p.stem for pos in ("year", "month", "hour")
            if (p := getattr(pillars, pos)) is not None
        ]
        all_stems = set(other_stems) | {dm_stem}
        natal_branch_set = {
            p.branch for pos in ("year", "month", "day", "hour")
            if (p := getattr(pillars, pos)) is not None
        }
        if dm_stem == "乙" and "甲" in other_stems:
            emit("DEUNGRA_GYEGAP", 0.45, "natal", ("乙일간·甲 투출",))
        if {"丁", "甲", "庚"} <= all_stems:
            emit("BYEOKGAP_INJEONG", 0.5 if dm_stem == "丁" else 0.45, "natal",
                 ("丁·甲·庚 천간 동시",))
        elif {"丁", "庚"} <= all_stems:
            emit("JEONGHWA_YEONGEUM", 0.45, "natal", ("丁·庚 천간",))
        if dm_stem == "丁" and "丙" in other_stems:
            emit("BYEONGHWA_TALGWANG", 0.45, "natal", ("丁일간·丙 투출",))
        if "甲" in all_stems and ("土" in exc or vis.get("土", 0.0) >= _THICK_VIS):
            emit("GAPMOK_SOTO", 0.45, "natal", (f"甲·土 강({vis.get('土', 0.0):.0f}%)",))
        if "戊" in all_stems and "水" in exc:
            emit("MUTO_JESU", 0.45, "natal", ("戊·水 과다",))
        if dm_stem == "甲" and "水" in exc and "寅" in natal_branch_set:
            emit("SUTANG_GIHO", 0.45, "natal", ("甲일간·水 과다·寅",))
        if dm_stem == "甲" and "火" in exc and "辰" in natal_branch_set:
            emit("HWACHI_SEUNGRYONG", 0.45, "natal", ("甲일간·火 과다·辰",))
        # 십성 강약·균형(F6).
        officer_el = str(ge["officer"])
        off_vis, dm_vis = vis.get(officer_el, 0.0), vis.get(dm_el, 0.0)
        if (
            counts.get("편관", 0) >= 1 and band in ("중화", "중화신강", "신강")
            and dm_vis > 0 and 0.8 <= off_vis / dm_vis <= 1.25
            and (groups["output"] >= 1 or groups["resource"] >= 1)
        ):
            emit("SINSAL_YANGJEONG", 0.5, "natal", (f"관 {off_vis:.0f}%≈일간 {dm_vis:.0f}%",))
        if counts.get("편관", 0) >= 1 and groups["wealth"] >= 1 and band in _STRONG_BANDS and (
            officer_el in defi or off_vis < _WEAK_VIS
        ):
            emit("JAEJA_YAKSAL", 0.5, "natal", (f"{band}·편관 약({off_vis:.0f}%)·재성",))
        if counts.get("편관", 0) >= 1 and groups["wealth"] / total >= 0.30 and band in _WEAK_BANDS:
            emit("JAEDA_SAENGSAL", 0.55, "natal", (f"재성 {groups['wealth'] / total:.0%}·{band}",))
        if band in _STRONG_BANDS and groups["resource"] / total >= 0.35 and groups["peer"] >= 1:
            emit("INWANG_SINWANG", 0.5, "natal", (f"{band}·인성 {groups['resource'] / total:.0%}",))
        if band in _STRONG_BANDS and (
            groups["output"] + groups["wealth"] + groups["officer"]
        ) / total <= 0.15:
            emit("SINWANG_MUUI", 0.55, "natal", (f"{band}·식재관 통로 부재",))
        if band in _WEAK_BANDS and groups["output"] / total >= 0.35:
            emit("SEOLGI_TAEGWA", 0.5, "natal", (f"{band}·식상 {groups['output'] / total:.0%}",))
        if dm_el == "金" and vis.get("水", 0.0) > 0 and "水" not in defi:
            emit("GEUMSU_SANGGWAN", 0.55, "natal", ("金일간·水 식상",))
        if wealth_el in exc and vis.get(resource_el, 0.0) > 0:  # 재극인/탐재괴인(재 과다)
            emit("JAE_GEUGIN", 0.6, "natal", (f"재({wealth_el})과다·인({resource_el})",))
            if resource_el in defi:
                emit("TAMJAE_GOEIN", 0.6, "natal", (f"재과다·인({resource_el}) 훼손",))
        if band in _STRONG_BANDS:  # 신왕재왕/재약
            if wealth_el in exc or vis.get(wealth_el, 0.0) >= 20:
                emit("SINWANG_JAEWANG", 0.55, "natal", (f"{band}·재({wealth_el}) 왕",))
            elif wealth_el in defi or vis.get(wealth_el, 0.0) < 8:
                emit("SINWANG_JAEYAK", 0.5, "natal", (f"{band}·재({wealth_el}) 약",))
        # 수화기제/미제 — P1(F4). 조건은 운 판정과 같은 함수(pattern_conditions.evaluate_suhwa).
        gije, mije = evaluate_suhwa(vis.get("水", 0.0), vis.get("火", 0.0), defi)
        if gije:
            emit("SUHWA_GIJE", 0.5, "natal", ("水火 균형",))
        elif mije:
            emit("SUHWA_MIJE", 0.5, "natal", ("水火 불균형",))

    # 살중제경(F6): 관살 2+ 이고 제(식상)·화(인성)가 있으나 관살 수에 못 미침.
    if groups["officer"] >= 2 and 1 <= groups["output"] + groups["resource"] < groups["officer"]:
        emit("SALJUNG_JEGYEONG", 0.5, "natal",
             (f"관살 {groups['officer']}·제화 {groups['output'] + groups['resource']}",))
    # 재관인상생(F6): 재·관·인 병존 + 재극인 미성립(관성이 통관).
    # 재→정관 다리는 배타 적용 전 조건으로 본다 — 편관이 더 강해 이름이 재생살로 서더라도
    # (재생관·재생살 배타, 2026-11-13) 재·관·인 연쇄 자체는 그대로다.
    jae_gwan_leg = cond_in is not None and bool(
        (leg := evaluate_condition("JAE_SAENGGWAN", cond_in, exclusive=False)) and leg.ok
    )
    if (
        jae_gwan_leg
        and ("GWAN_IN_SANGSAENG" in seen or "SAL_IN_SANGSAENG" in seen)
        and "JAE_GEUGIN" not in seen and "TAMJAE_GOEIN" not in seen
        and force is not None
        and force.five_elements.visible_percent.get(
            str(group_elements(STEM_ELEMENT[Stem(pillars.day.stem)])["resource"]), 0.0
        ) >= _WEAK_VIS
    ):
        emit("JAEGWANIN_SANGSAENG", 0.5, "natal", ("재생관·관인상생 연쇄·재극인 없음·인성 유력",))
    # 용신 선택 모델 어댑터(F6): 식상설수/인다용재/기식취인 — 점수 불변, 라벨만.
    ya = result.yongsin_analysis
    selected_model = str(ya.final.get("selected_model") or "") if ya is not None else ""
    if force is not None:
        band_y = force.strength.band
        if (
            selected_model in _OUTPUT_MODEL_TYPES and band_y in _STRONG_BANDS
            and groups["output"] >= 1
        ):
            emit("SIKSANG_SEOLSU", 0.55, "natal", (f"{band_y}·모델 {selected_model}",))
    if selected_model == "wealth_breaks_resource" and groups["wealth"] >= 1:
        emit("INDA_YONGJAE", 0.55, "natal", ("모델 재성용신형(인성과다)",))
    if selected_model in _RESOURCE_MODEL_TYPES and counts.get("식신", 0) >= 1:
        emit("GISIK_CHWIIN", 0.5, "natal", (f"식신 존재·모델 {selected_model}",))
    # 용신 유력/무력(F6): 정적 용신 오행의 통근·표면 세력.
    if ya is not None and force is not None:
        yong_el = ya.canonical_roles.get("yongsin") or None  # 역할→오행 키
        if yong_el:
            rooted = any(
                hs.element == yong_el
                for pos in ("year", "month", "day", "hour")
                if (p := getattr(pillars, pos)) is not None
                for hs in p.hidden_stems
            )
            yv = force.five_elements.visible_percent.get(yong_el, 0.0)
            deficient = yong_el in force.five_elements.deficient_elements
            if rooted and yv >= _WEAK_VIS and not deficient:
                # 거의 모든 명식이 유력/무력 중 하나에 해당 → 상위 6 잠식 방지로 강도 낮춤.
                emit("YONGSIN_YURYEOK", 0.4, "natal", (f"용신 {yong_el} 통근·{yv:.0f}%",))
            elif not rooted or deficient:
                emit("YONGSIN_MURYEOK", 0.5, "natal",
                     (f"용신 {yong_el} " + ("무근" if not rooted else "결핍"),))
    # 성중유패/패중유성(F6): 격국 성패 등급 어댑터.
    if geok is not None and geok.evaluation is not None:
        ev = geok.evaluation
        if (
            ev.confidence_grade in ("A", "B") and ev.total_active >= 1
            and ev.total_rescued == 0 and ev.success_failure_grade != "failure_with_rescue"
        ):
            emit("SEONGJUNG_YUPAE", 0.5, "natal",
                 (f"격 신뢰 {ev.confidence_grade}·파격 {ev.total_active}·구제 없음",))
        elif ev.success_failure_grade == "failure_with_rescue":
            emit("PAEJUNG_YUSEONG", 0.5, "natal", (f"구제 {ev.total_rescued}/{ev.total_active}",))
    # 특수 배치(F6, 설명 태그 전용): 일록귀시·시상편재·천원일기.
    hour = pillars.hour
    if hour is not None:
        if hour.twelve_unseong == "건록":
            emit("ILROK_GWISI", 0.4, "natal", (f"시지 {hour.branch} 건록",))
        if hour.stem_ten_god == "편재" and any(
            hs.element == hour.stem_element
            for pos in ("year", "month", "day", "hour")
            if (p := getattr(pillars, pos)) is not None
            for hs in p.hidden_stems
        ):
            emit("SISANG_PYEONJAE", 0.45, "natal", (f"시간 {hour.stem} 편재 통근",))
        if len({p.stem for p in (pillars.year, pillars.month, pillars.day, hour)}) == 1:
            emit("CHEONWON_ILGI", 0.5, "natal", (f"4천간 {pillars.day.stem}",))

    # 양인합살(adapter, P1): 양인격 + 편관.
    if geok is not None and geok.main_structure == "양인격" and counts.get("편관", 0) >= 1:
        emit("YANGIN_HAPSAL", 0.6, "natal", ("양인격+편관",))

    # 상관용인/상관상진(adapter, P1/F4): 상관격 기반.
    if geok is not None and geok.main_structure == "상관격":
        if groups["resource"] >= 1:
            emit("SANGGWAN_YONGIN", 0.55, "natal", ("상관격+인성",))
        if groups["officer"] == 0:
            emit("SANGGWAN_SANGJIN", 0.55, "natal", ("상관격·관성 부재",))

    # 잡기재관격(P2, F5): 월지 사고(辰戌丑未) 지장간에 재/관 → 투간 여부로 강도.
    month = pillars.month
    if month is not None and month.branch in _STORAGE_BRANCHES:
        dm = Stem(pillars.day.stem)
        natal_stems = {
            p.stem for pos in ("year", "month", "day", "hour")
            if (p := getattr(pillars, pos)) is not None
        }
        found: TenGod | None = None
        revealed = False
        for hs, _kind, _w in hidden_stems_for(Branch(month.branch)):
            if ten_god(dm, hs) in _WEALTH_OFFICER_TG:
                found = ten_god(dm, hs)
                if str(hs) in natal_stems:  # 투간
                    revealed = True
        if found is not None:
            note = f"월지 잡기 {found.value}" + ("(투간)" if revealed else "(미투간·개고 대기)")
            emit("JAPGI_JAEGWAN_GYEOK", 0.6 if revealed else 0.45, "natal", (note,))
        # 잡기인수격(F6): 같은 규칙을 인성으로 — 월지 사고 지장간 인성 + 투간 여부.
        found_in: TenGod | None = None
        revealed_in = False
        for hs, _kind, _w in hidden_stems_for(Branch(month.branch)):
            if ten_god(dm, hs) in _RESOURCE_TG:
                found_in = ten_god(dm, hs)
                if str(hs) in natal_stems:
                    revealed_in = True
        if found_in is not None:
            note_in = f"월지 잡기 {found_in.value}" + ("(투간)" if revealed_in else "(미투간)")
            emit("JAPGI_INSU_GYEOK", 0.55 if revealed_in else 0.4, "natal", (note_in,))

    # ── H. 사고수 확장 — 역마·형 세분·행동/제어·건강 부담 (2026-07-23 승인안 A) ──
    # 역마는 글자살(寅申巳亥 보유)이 아니라 기준 자리 삼합국의 상대 12신살로 산출한다(데굴님 정정).
    # 기준 자리는 공용 상수(SELF_SINSAL_BASE_SLOTS — 2026-11-21 부터 연지·일지 병용 복원).
    # 사생지 충돌은 MOVEMENT_BRANCH_CLASH 보조 라벨로만.
    yeokma_refs: dict[str, list[str]] = {}  # 역마 지지(한자) → 기준 라벨
    for _slot, ref_name, base_branch in self_sinsal_bases(
        pillars.year.branch if pillars.year is not None else None,
        pillars.day.branch if pillars.day is not None else None,
    ):
        for nb in natal_branches:
            if get_relative_sinsal(base_branch, Branch(nb)).sinsal == "역마살":
                yeokma_refs.setdefault(nb, []).append(ref_name)

    rel_kinds_by_branch: dict[str, set[str]] = {}  # 지지별 충·형·파·해 종류 집계
    if sa is not None:
        for it in sa.interactions:
            rt = it.relation_type
            mem = set(it.members)
            if rt in ("clash", "punishment", "self_punishment", "break", "harm"):
                kind = "punishment" if rt == "self_punishment" else rt
                for m in mem:
                    rel_kinds_by_branch.setdefault(m, set()).add(kind)
            ym = sorted(mem & set(yeokma_refs))
            mark = "".join(sorted(mem))
            if rt == "clash":
                if ym:
                    refs = "·".join(sorted(set(yeokma_refs[ym[0]])))
                    emit("YEOKMA_CLASH_ACTIVE", 0.65, "natal",
                         (f"{refs} 기준 역마 {ym[0]} 충({mark})",))
                elif mem & _SASAENG_STR:
                    emit("MOVEMENT_BRANCH_CLASH", 0.45, "natal", (f"이동지 충 {mark}",))
            if rt in ("punishment", "self_punishment"):
                if ym:
                    refs = "·".join(sorted(set(yeokma_refs[ym[0]])))
                    emit("YEOKMA_PUNISHMENT_ACTIVE", 0.6, "natal",
                         (f"{refs} 기준 역마 {ym[0]} 형({mark})",))
                elif mem & _SASAENG_STR:
                    emit("MOVEMENT_BRANCH_CLASH", 0.45, "natal", (f"이동지 형 {mark}",))
            if rt == "punishment" and "삼형" in it.notes:
                triple = next((t for t in _PUNISHMENT_TRIPLES if mem <= t), None)
                if triple is not None and len(mem) >= 3:
                    emit("THREE_PUNISHMENT_COMPLETE", 0.7, "natal", (f"삼형 완성 {mark}",))
                elif triple is not None:
                    missing = "".join(sorted(triple - mem))
                    emit("THREE_PUNISHMENT_PARTIAL", 0.5, "natal",
                         (f"부분 삼형 {mark}(미완 {missing} — 운 유입 시 완성)",))
            if rt == "punishment" and "무례지형" in it.notes:
                emit("ZI_MAO_PUNISHMENT", 0.5, "natal", (f"자묘형 {mark}",))
            if rt == "self_punishment":
                emit("SELF_PUNISHMENT", 0.5, "natal", (f"자형 {mark} 병존",))

    # 다중 관계 압박 — 동일 지지에 충·형·파·해 2종 이상.
    multi = sorted(
        (b for b, ks in rel_kinds_by_branch.items() if len(ks) >= 2),
        key=lambda b: -len(rel_kinds_by_branch[b]),
    )
    if multi:
        kinds = "·".join(sorted(rel_kinds_by_branch[multi[0]]))
        emit("MULTI_RELATION_STRESS", 0.55, "natal", (f"{multi[0]}: {kinds} 중첩",))

    # 동일 영역(오행) 반복 압박 — 같은 오행 지지가 충·형에 2회 이상 피격.
    elem_hits: dict[str, int] = {}
    for b, ks in rel_kinds_by_branch.items():
        if ks & {"clash", "punishment"}:
            el = str(BRANCH_ELEMENT[Branch(b)])
            elem_hits[el] = elem_hits.get(el, 0) + len(ks & {"clash", "punishment"})
    repeated = sorted((e for e, n in elem_hits.items() if n >= 2), key=lambda e: -elem_hits[e])
    if repeated:
        emit("SAME_AREA_REPEATED_STRESS", 0.5, "natal",
             (f"{repeated[0]} 축 반복 피격({elem_hits[repeated[0]]}회)",))

    # 행동 압력·제어·회복·조후 — force_analysis 기반(질병명 생성 금지, 힌트 전용).
    if force is not None:
        fe2 = force.five_elements
        exc2, defi2, vis2 = set(fe2.excessive_elements), set(fe2.deficient_elements), (
            fe2.visible_percent
        )
        band2 = force.strength.band
        act_ratio = (groups["output"] + groups["peer"]) / total
        ctrl_ratio = (groups["officer"] + groups["resource"]) / total
        if act_ratio >= 0.55 and band2 in _STRONG_BANDS:
            emit("ACTION_PRESSURE_EXCESS", _clamp(0.35 + act_ratio * 0.4, 0.4, 0.7), "natal",
                 (f"식상·비겁 {act_ratio:.0%}·{band2}",))
            if ctrl_ratio <= 0.20:
                emit("CONTROL_RESOURCE_DEFICIT", 0.6, "natal",
                     (f"제어 축(관·인) {ctrl_ratio:.0%}",))
        if band2 in _WEAK_BANDS and groups["resource"] / total <= 0.10:
            emit("RECOVERY_RESOURCE_WEAK", 0.55, "natal", (f"{band2}·인성 미약",))
        if band2 in _STRONG_BANDS and groups["output"] == 0:
            emit("FLOW_STAGNATION_BURDEN", 0.5, "natal", (f"{band2}·식상 부재",))
        if exc2:
            emit("ELEMENT_EXCESS_ACTIVE", _clamp(0.4 + 0.1 * len(exc2), 0.4, 0.7), "natal",
                 ("·".join(sorted(exc2)) + " 과다",))
        if defi2:
            emit("ELEMENT_DEFICIENCY_ACTIVE", _clamp(0.4 + 0.1 * len(defi2), 0.4, 0.7),
                 "natal", ("·".join(sorted(defi2)) + " 결핍",))
        heat = "火" in exc2 and ("水" in defi2 or vis2.get("水", 0.0) == 0)
        cold = "水" in exc2 and ("火" in defi2 or vis2.get("火", 0.0) == 0)
        if heat:
            emit("HEAT_DRYNESS_BURDEN", 0.55, "natal", ("火 과다·水 약",))
        if cold:
            emit("COLD_DAMP_BURDEN", 0.55, "natal", ("水 과다·火 약",))
        if heat or cold:
            emit("CLIMATE_IMBALANCE_ACTIVE", 0.5, "natal",
                 ("열조 부담" if heat else "한습 부담",))
        # 천한지동(F6): 한습 부담 + 천간에 火(丙丁) 부재 + (겨울 월지 또는 火 표면 0).
        if cold and not ({"丙", "丁"} & {
            p.stem for pos in ("year", "month", "day", "hour")
            if (p := getattr(pillars, pos)) is not None
        }):
            mb2 = pillars.month.branch
            if mb2 in _WINTER_BRANCHES or vis2.get("火", 0.0) == 0:
                emit("CHEONHAN_JIDONG", 0.55, "natal", (f"한습·火 천간 부재·월지 {mb2}",))

        # 인성 지원 약화 — 부재/잠복/약/피극 세분(단독 사건 판정 금지, 보조 라벨).
        ge2 = group_elements(STEM_ELEMENT[Stem(pillars.day.stem)])
        res_el2, wealth_el2 = str(ge2["resource"]), str(ge2["wealth"])
        dm2 = Stem(pillars.day.stem)
        res_state: str | None = None
        res_strength = 0.5
        if groups["resource"] == 0:
            latent = any(
                ten_god(dm2, hs) in (TenGod.JEONGIN, TenGod.PYEONIN)
                for nb in natal_branches
                for hs, _k, _w in hidden_stems_for(Branch(nb))
            )
            res_state, res_strength = ("LATENT_ONLY", 0.5) if latent else ("ABSENT", 0.6)
        elif res_el2 in defi2 or vis2.get(res_el2, 0.0) < 8:
            res_state = "WEAK"
        elif wealth_el2 in exc2:
            res_state, res_strength = "SUPPRESSED", 0.55
        if res_state is not None:
            emit("RESOURCE_SUPPORT_WEAK", res_strength, "natal", (f"상태: {res_state}",))

        # 재성 노출·보호 약 — 재성 투간 + 관성 부재/미약.
        revealed_wealth = any(
            ten_god(dm2, Stem(p2.stem)) in (TenGod.JEONGJAE, TenGod.PYEONJAE)
            for pos in ("year", "month", "hour")
            if (p2 := getattr(pillars, pos)) is not None
        )
        if revealed_wealth and (groups["officer"] == 0 or ctrl_ratio <= 0.08):
            emit("WEALTH_EXPOSURE_WITH_WEAK_CONTROL", 0.5, "natal",
                 ("재성 투간·관성 " + ("부재" if groups["officer"] == 0 else "미약"),))

    # 문서·권한 충돌 — 인·관·식상 병존 + 견제 우세(상관견관·제살태과 동반 등).
    if (
        groups["resource"] >= 1 and groups["officer"] >= 1 and groups["output"] >= 1
        and ("SANGGWAN_GYEONGWAN" in seen or "JESAL_TAEGWA" in seen
             or groups["output"] >= 2 * groups["officer"])
    ):
        emit("DOCUMENT_AUTHORITY_CONFLICT", 0.5, "natal", ("인·관·식상 견제 우세",))

    # 명의·권한 보조 — 비겁 경쟁 구조 동반 시에만(문맥 전용, secondaryEvidenceOnly).
    if ("GUNGEOP_JAENGJAE" in seen or "BIGEOP_TALJAE" in seen) and (
        groups["resource"] >= 1 or groups["officer"] >= 1
    ):
        emit("IDENTITY_AUTHORIZATION_STRESS", 0.35, "natal", ("비겁 경쟁+문서·권한 축",))

    # 예기 보조 신호 — 양인·백호·괴강·편관 중첩 2종+(단독 해석 금지).
    aux: set[str] = set()
    te = result.traditional_extras
    if te is not None and te.sinsal is not None:
        for s_item in te.sinsal.full_list:
            if s_item.name in ("양인", "백호", "괴강"):
                aux.add(s_item.name)
    if counts.get("편관", 0) >= 2:
        aux.add("편관 중첩")
    if len(aux) >= 2:
        emit("SHARP_INJURY_AUXILIARY", 0.45, "natal", ("·".join(sorted(aux)),))

    # ── H. P0 원국 세력 보정 2중 판정(억부 6종) — 시주 미상이면 건너뜀(HOUR_UNKNOWN_POLICY §8) ──
    if force is not None and pillars.hour is not None:
        eff_pct = force.ten_gods.effective_percent or {}
        eg = {
            g: float(sum(eff_pct.get(tg, 0.0) for tg in members))
            for g, members in _TG_GROUPS.items()
        }
        by_pid = {d.pattern_id: d for d in out}
        for pid, grp in _P0_MAIN_GROUP.items():
            count_ok = pid in seen
            eff_ok = _p0_effective_ok(pid, eg, band)
            if not (count_ok or eff_ok):
                continue
            if count_ok and eff_ok:
                tier, strength = "뚜렷한 성립", _P0_STRONG
            elif count_ok:
                tier, strength = "약한 성립(표면 개수만)", _P0_WEAK
            else:
                tier, strength = "약한 성립(보정 세력만)", _P0_WEAK
            note = (f"표면 {groups[grp] / total * 100:.0f}%·보정 세력 {eg[grp]:.0f}%·{band}"
                    f" — {tier}")
            if count_ok:
                d = by_pid[pid]
                d.strength = strength
                d.basis_note = note
            else:
                emit(pid, strength, "natal", (note,))
                out[-1].basis_note = note
                # 보정 세력으로 새로 선 재다신약도 비겁이 있으면 득비이재 파생(기존 규칙과 동일).
                if pid == "JAEDA_SINYAK" and "DEUKBI_IJAE" not in seen and groups["peer"] >= 1:
                    emit("DEUKBI_IJAE", 0.5, "natal", ("재다신약+비겁 운용",))

    out.sort(key=lambda d: d.strength, reverse=True)
    # 시주 미상: 후보 전부 일치 패턴만 남긴다(시간이 있으면 None → 무필터).
    out = _drop_yielding_patterns(out)
    confirmed = hour_unknown_confirmed_ids(result) if apply_hour_unknown_policy else None
    if confirmed is not None:
        out = [d for d in out if d.pattern_id in confirmed]
    return out


def _drop_yielding_patterns(out: list[DetectedPattern]) -> list[DetectedPattern]:
    """같은 작용을 두 이름으로 부르는 원국 감지를 정리한다(`pattern_conditions.YIELDS_TO`).

    득비이재가 서면 군겁쟁재·비겁탈재를, 재자약살이 서면 재생살을, 인다용재가 서면 재극인·
    탐재괴인을 뺀다. 감지 순서에 기대지 않도록 감지가 끝난 뒤 한 번에 적용한다.
    """
    ids = {d.pattern_id for d in out}
    kept = [d for d in out if not (YIELDS_TO.get(d.pattern_id, frozenset()) & ids)]
    # 빠진 구조에만 기대던 파생 신호도 함께 뺀다(전제가 사라진 고아 신호 방지).
    left = {d.pattern_id for d in kept}
    return [
        d for d in kept
        if not ((needs := _DERIVED_FROM_ANY.get(d.pattern_id)) and not (needs & left))
    ]


#: 파생 신호 → 그 전제가 되는 구조(하나라도 남아 있어야 한다).
_DERIVED_FROM_ANY: dict[str, frozenset[str]] = {
    "IDENTITY_AUTHORIZATION_STRESS": frozenset({"GUNGEOP_JAENGJAE", "BIGEOP_TALJAE"}),
}
