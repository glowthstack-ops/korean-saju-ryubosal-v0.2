"""⑤ 명식 구조 + 해석 자료 빌더 (v2.2.1, docs/06 chart_interpretation).

해석 사전(interpretations/)에서 사용자 명식과 관련된 텍스트만 발췌해
LLM 입력의 **고정 prefix**(캐시 대상)를 만든다. 규칙:

- 사용자별로 멀티턴·전 섹션에서 바이트 단위 동일해야 한다(가변 값 금지).
- 전체 사전 투입 금지(절대 원칙 2) — 일주 엔트리 + 원국 활성 십성·관계·운성 발췌만.
- 신살·암합은 보조 자료 — 목록만 제공하고 단독 결론 금지(2026-06-12 사용자 확정).
- 판정은 엔진 계산값(Pillar/StructureAnalysis)만 사용 — 본 모듈은 텍스트 결합만 한다.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any

# TODO(Phase 5a): operational 라벨 class·밴드 mapper를 manse_analysis 에서 직접 import.
#   순환참조 없음(manse_analysis 는 saju_engines 미참조), config 상수만 사용.
#   shadow scoring/API 공용화 전 shared_types(또는 shared_config)로 이전할 것.
import saju_manse_analysis.yongsin.operational_role_config as _op_config
from saju_manse_analysis.yongsin.operational_role_config import (
    LUCK_OPERATIONAL_GUARD,
    OPERABILITY_FACTOR_SHORT,
    OPERABILITY_LEVEL_BANDS,
    OPERATIONAL_ROLE_CLASS,
    is_unfavorable_role,
)

from saju_manse_core.pillars.twelve_unseong import twelve_unseong
from saju_shared_types.constants import (
    BRANCH_ELEMENT,
    BRANCH_KO,
    STEM_CLASHES,
    STEM_ELEMENT,
    STEM_KO,
    main_hidden_stem,
    ten_god,
)
from saju_shared_types.dohwa import LuckDohwa
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.llm_input import (
    ChartInterpretation,
    InterpretationExcerpt,
    PillarDetail,
    YongsinOperationalSummary,
)
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.palace_scope import palace_column
from saju_shared_types.pillar_gap import GAP_LABEL_KO, gap_label_ko, relation_gap
from saju_shared_types.twelve_sinsal import TWELVE_SINSAL_POSITIONAL

from . import period_v2_config
from .clash_relief import natal_clash_relief_by_name
from .dohwa import analyze_luck_dohwa
from .stem_root import stem_root_lines
from .ten_god_element import PAIR_PHRASE_RELATIONS, relation_pair_phrase
from .void_reading import void_slot_readings

_DICT_DIR = Path(__file__).resolve().parents[3] / "dictionaries"
_PALACE_KO = {"year": "연주", "month": "월주", "day": "일주", "hour": "시주"}
# 궁성 자리역할(항목 14) — 천간/지지 가족 궁. 자녀 유무·성별은 통설 기준 일반 배치.
# 문구 원천은 궁위 표(`saju_shared_types.palace_scope`, 2026-11-21 한 표로 모음).
_PALACE_ROLE = palace_column("kin_role")
# 궁위 인연 범위(2026-11-21) — 그 자리가 가리키기 쉬운 사람의 범위(서술 보조 단서).
_PALACE_SCOPE = palace_column("relation_scope")
# 원국 관계 중 명식 구조에 표기할 가시 관계 — 지장간 암합류는 보조라 제외(다이어그램 정책 동일).
_HIDDEN_RELATION_PREFIX = "hidden_"
_BRANCH_VALUES: frozenset[str] = frozenset(b.value for b in Branch)
_STEM_VALUES: frozenset[str] = frozenset(s.value for s in Stem)
# relations.json에 participants가 없는 패턴형 관계의 표시명.
_PATTERN_RELATION_KO = {
    "gan_yeo_ji_dong": "간여지동", "ganyeojidong": "간여지동",
    "byeongjon": "병존", "bokeum": "복음",
    # 엔진(manse_core)이 내보내는 병존 종류(2026-12-24 — 영문 종류명이 그대로 나가던 것 교정).
    "stem_duplication": "천간 병존", "branch_duplication": "지지 병존",
}
_MAX_RELATION_LINES = 8  # 원국 관계 표기 상한(고정 prefix 토큰 절제)
_MAX_RELATION_EXCERPTS = 4
_PATTERN_RELATION_TEXT_ID = {
    "gan_yeo_ji_dong": "rel_간여지동", "ganyeojidong": "rel_간여지동",
    "byeongjon": "rel_병존", "bokeum": "rel_복음",
    "stem_duplication": "rel_병존", "branch_duplication": "rel_병존",
}
#: 엔진(manse_core) 관계 종류 → relations.json 의 type 후보(2026-12-24).
#: 두 쪽의 종류 이름이 다르다(`clash` ↔ `branch_clash`, `punishment` ↔ `punishment_triple`).
#: 글자 쌍만으로 항목을 고르면, 같은 두 글자에 충·파·해와 형이 함께 서는 명식에서 형이 충·파·해
#: 이름으로 한 번 더 표시되고 형이라는 사실은 프롬프트에서 사라진다(丑未·未戌·寅申·寅巳).
#: 여기 있는 종류는 type 이 맞는 항목만 고르고, 맞는 항목이 없으면 한글 이름 조립으로 넘긴다.
_ENGINE_RELATION_DICT_TYPES: dict[str, tuple[str, ...]] = {
    "clash": ("branch_clash", "stem_clash"),
    "break": ("branch_break",),
    "harm": ("harm",),
    "punishment": ("punishment_triple", "punishment_mutual"),
    "self_punishment": ("self_punishment",),
    "six_combination": ("six_combination",),
    "three_harmony": ("three_harmony",),
    "directional": ("directional",),
    "stem_combination": ("stem_combination",),
    # 반합·병존은 relations.json 에 글자 쌍 항목이 없다 — 같은 글자 쌍의 다른 이름을 빌리지 않는다.
    "half_harmony": (),
    "stem_duplication": (),
    "branch_duplication": (),
}


def _load(name: str) -> dict:
    return json.loads((_DICT_DIR / "interpretations" / name).read_text(encoding="utf-8"))


@lru_cache(maxsize=1)
def _ilju_by_ganji() -> dict[str, dict]:
    return {item["ganji"]: item for item in _load("ilju.json")["items"]}


@lru_cache(maxsize=1)
def _peer_mobility_text() -> dict[str, str]:
    """운 간여지동·비겁 용신 이동 문구(id → text) — transit_peer_mobility_text.json."""
    return {it["id"]: it["text"] for it in _load("transit_peer_mobility_text.json")["items"]}


@lru_cache(maxsize=1)
def _role_event_text() -> dict[tuple[str, str], str]:
    """역할별 사건 전환 문구((십성, 역할) → text) — transit_role_event_text.json(2026-10-16)."""
    return {
        (it["ten_god"], it["role"]): it["text"]
        for it in _load("transit_role_event_text.json")["items"]
    }


def _natal_gender(result: ManseV2Result) -> str:
    """명식 성별('male'/'female'/'unknown') — 결혼 흐름 분석기와 같은 출처(지역 import)."""
    from .marriage_flow_modifier import analyze_marriage_flow_natal

    return analyze_marriage_flow_natal(result).gender


def _career_exit_text() -> dict[str, str]:
    """외부 강의 번역 문구(id → text) — career_exit_lecture_text.json(2026-10-29)."""
    return {it["id"]: it["text"] for it in _load("career_exit_lecture_text.json")["items"]}


@lru_cache(maxsize=1)
def _ten_god_by_name() -> dict[str, dict]:
    return {item["tenGod"]: item for item in _load("ten_gods_text.json")["items"]}


@lru_cache(maxsize=1)
def _group_traits_by_group() -> dict[str, dict]:
    """십성다자 성향(군 → 항목) — ten_god_group_traits.json(2026-10-27)."""
    return {item["group"]: item for item in _load("ten_god_group_traits.json")["items"]}


@lru_cache(maxsize=1)
def _stage_by_name() -> dict[str, dict]:
    return {item["stage"]: item for item in _load("twelve_stages_text.json")["items"]}


@lru_cache(maxsize=1)
def _domain_interaction_dict() -> dict:
    return _load("ten_god_domain_interaction.json")


# 십성 → 십성군 / 군 순환(生 방향). 두 칸 앞이 克 대상:
# 비겁克재성·식상克관살·재성克인성·관살克비겁·인성克식상.
_TEN_GOD_GROUP: dict[str, str] = {
    "비견": "peer", "겁재": "peer", "식신": "output", "상관": "output",
    "편재": "wealth", "정재": "wealth", "편관": "officer", "정관": "officer",
    "편인": "resource", "정인": "resource",
}
_GROUP_CYCLE: tuple[str, ...] = ("peer", "output", "wealth", "officer", "resource")


def _group_relation(incoming: str, base: str) -> str:
    """유입 십성군이 기준 십성군에 대해 갖는 생극 관계.

    same / generates / generated_by / controls / controlled_by 중 하나.
    """
    i = _GROUP_CYCLE.index(incoming)
    b = _GROUP_CYCLE.index(base)
    d = (b - i) % 5
    return ("same", "generates", "controls", "controlled_by", "generated_by")[d]


def domain_interaction_note(
    day_master: str,
    ganji: str,
    domain: str | None,
    fav_map: dict[str, str],
) -> str:
    """운 유입 십성 × 질문 도메인 기준 십성의 생극 '교차 작용' 1줄(2026-10-01 데굴님 승인).

    길흉은 용기신이 정한다는 원칙(2026-06-16)은 그대로 두고, 십성의 **작용 방향**(겁재가
    재성을 극하는
    쟁재 등)이 길흉 서술에 묻히지 않게 별도 줄로 준다. 톤(용·희/기·구/한)은 작용의 결과 방향만
    바꾼다.
    천간 십성을 1차로, 지지 십성이 다른 군이면 두 번째 절을 덧붙인다(최대 2절). 도메인이 사전에
    없거나
    GENERAL 이면 빈 문자열(무소음). 점수·판정 불변(서술 전용).
    """
    if not day_master or len(ganji) < 2 or not domain:
        return ""
    d = _domain_interaction_dict()
    bases = d["domain_base_groups"].get(domain)
    if not bases:
        return ""
    try:
        dm = Stem(day_master)
        stem_tg = str(ten_god(dm, Stem(ganji[0])))
        branch_tg = str(ten_god(dm, Stem(main_hidden_stem(Branch(ganji[1])).value)))
    except ValueError:
        return ""
    group_ko = d["group_ko"]
    domain_ko = d["domain_ko"].get(domain, domain)
    clauses: list[str] = []
    seen_groups: set[str] = set()
    for tg in (stem_tg, branch_tg):
        grp = _TEN_GOD_GROUP.get(tg)
        if grp is None or grp in seen_groups:
            continue
        seen_groups.add(grp)
        for base in bases:
            rel = _group_relation(grp, base)
            label = d["control_labels"].get(f"{grp}>{base}", "") if rel == "controls" else ""
            text = d["relation_phrases"][rel].format(
                incoming=f"{tg}({group_ko[grp]})", base=group_ko[base], domain=domain_ko,
                label=label,
            )
            clauses.append(text)
        if len(clauses) >= 2:
            break
    if not clauses:
        return ""
    stem_el = str(STEM_ELEMENT[Stem(ganji[0])])
    role = fav_map.get(stem_el)
    tone_key = (
        "favorable" if role in ("용신", "희신")
        else "unfavorable" if role in ("기신", "구신")
        else "neutral"
    )
    return " / ".join(clauses[:2]) + f" — {d['tone'][tone_key]}"


@lru_cache(maxsize=1)
def _relation_text_by_id() -> dict[str, dict]:
    return {item["id"]: item for item in _load("relations_text.json")["items"]}


@lru_cache(maxsize=1)
def _sinsal_text_by_name() -> dict[str, dict]:
    return {item["name"]: item for item in _load("sinsal_text.json")["items"]}


@lru_cache(maxsize=1)
def canonical_sinsal_names() -> frozenset[str]:
    """사전에 실재하는 신살 표기 전체 — 출력 계층의 훼손 탐지 기준(SSOT).

    LLM 이 엔진이 준 신살명의 글자를 바꿔 쓰는 사례가 있어(2026-08-06 실측: 대화 이력
    570건 중 '격격살' 1건 — 격각살의 훼손), 출력 정리 단계가 "사전에 있는 이름인가"를
    물을 수 있어야 한다. 이름의 출처를 그 이름이 정의된 이 모듈에 두어, 표기 목록이
    두 곳으로 갈라지지 않게 한다.

    해석 문구 사전(sinsal_text.json)과 엔진 판정 카탈로그(CATALOG_META) 이름을 합친다 — 판정은
    되지만 문구가 아직 없는 이름(급각살 등)이 '격각살의 훼손'으로 오탐되지 않게(2026-11-12).
    """
    from saju_manse_analysis.sinsal.sinsal_catalog import CATALOG_META

    return frozenset(_sinsal_text_by_name()) | frozenset(CATALOG_META)


@lru_cache(maxsize=1)
def _favorability_by_role() -> dict[str, dict]:
    return {item["role"]: item for item in _load("favorability_text.json")["items"]}


@lru_cache(maxsize=1)
def _spouse_palace_tendency() -> dict:
    return _load("spouse_palace_tendency.json")


@lru_cache(maxsize=1)
def _relation_items_by_members() -> dict[frozenset[str], list[dict]]:
    """relations.json participants → 항목 역색인(이름·id 매칭용)."""
    data = json.loads((_DICT_DIR / "relations.json").read_text(encoding="utf-8"))
    index: dict[frozenset[str], list[dict]] = {}
    for item in data["items"]:
        if item.get("participants"):
            index.setdefault(frozenset(item["participants"]), []).append(item)
    return index


# relations_text.json id의 관계명 한자(간지 글자가 아님) — 역색인 키에서 제외.
_REL_NAME_CHARS = set("合沖冲破害刑怨嗔會会方三自六")


@lru_cache(maxsize=1)
def _luck_rel_text_index() -> dict[frozenset[str], list[dict]]:
    """relations_text.json을 '간지 글자 집합 → 항목'으로 역색인(운 형충회합 fromLuck 조회).

    일운의 relations_to_chart('육합:巳-申' 등)는 글자쌍으로 들어오므로, 항목 id에서
    관계명 한자(合·沖·破 등)를 뺀 간지 글자 집합으로 매칭해 fromLuck(운 성립 시
    의미)을 가져온다.
    """
    index: dict[frozenset[str], list[dict]] = {}
    for item in _load("relations_text.json")["items"]:
        chars = frozenset(
            c for c in item["id"]
            if "一" <= c <= "鿿" and c not in _REL_NAME_CHARS
        )
        if chars:
            index.setdefault(chars, []).append(item)
    return index


# 운 신살이 들어온 레벨 → 시기·작용력 라벨(운 위계 — 대운>세운>월>일).
_LUCK_LEVEL_KO = {
    "daewoon": "대운(10년·장기 배경)",
    "year": "세운(올해)",
    "month": "월운(이 달)",
    "day": "일운(이 날)",
}
# 일운 relations_to_chart 접두(한글) → relations_text.json type 후보.
_LUCK_REL_TYPE: dict[str, tuple[str, ...]] = {
    "육합": ("six_combination",),
    "삼합": ("three_harmony",),
    "방합": ("directional",),
    "충": ("branch_clash", "stem_clash"),
    "파": ("branch_break",),
    "해": ("harm",),
    "원진": ("wonjin",),
    "형": ("punishment_triple", "punishment_mutual", "self_punishment"),
    "자형": ("self_punishment",),
    "합": ("stem_combination", "six_combination"),
}


def build_luck_grounding(
    result: ManseV2Result, luck_pillar: object, domain_key: str | None = None
) -> dict:
    """기간 운(일운/월운/세운) grounding — 그 간지의 십성·십이운성·형충회합(운 의미)·신살·공망.

    기간 총운의 사실 근거(LLM은 간지를 계산할 수 없으므로 반드시 동반). 운에서
    들어온 간지가 원국과 맺는 관계를 의미와 함께 제공하되, 인생 사건의 실행이
    아니라 그 기간의 기운·조짐으로 읽는다. 신살·암합은 보조 자료로만(단독 결론 금지).

    Args:
        result: 일간 십성·용기신 판정을 위한 만세 결과.
        luck_pillar: 해당 기간 LuckPillar(ganji·십성·운성·relations_to_chart 등).
        domain_key: 표현 제한 도메인 키(career/wealth/...). None/미매핑은 base guidance
            (Phase 5b-2b — parser Domain enum 비종속·str만 받음). 후보 경로는 미전달.

    Returns:
        pillar_line / relation_lines / sinsal_lines / gongmang 키를 가진 dict.
    """
    from .event_scoring import favorability_map

    fav = favorability_map(result)
    day_master = result.pillars.day_master if result.pillars else ""
    ganji = getattr(luck_pillar, "ganji", "")
    # 직장 강의 문구는 일반(총운)·직업 도메인에만 — 관계·건강 등 다른 도메인의 단일 기간
    # 근거엔 붙이지 않는다(2026-10-30 점검).
    note = incoming_ten_god_note(
        day_master, ganji, fav, natal_operational_role_map(result), natal=result,
        career_lecture=domain_key in (None, "career"),
    )
    # 교차 작용(2026-10-01) — 질문 도메인이 있으면 유입 십성 × 기준 십성 생극 1줄을 덧붙인다.
    _inter = domain_interaction_note(day_master, ganji, domain_key, fav)
    if _inter:
        note = f"{note} · 교차 작용: {_inter}"
    stage_name = getattr(luck_pillar, "twelve_unseong", "")
    stage = _stage_by_name().get(stage_name)
    # 운 기둥은 '운 유입' 문장(incoming)을 쓴다 — 2026-09-10 이전에는 원국용 natal 을 잘못
    # 붙였고 incoming 은 한 번도 읽히지 않았다(사문 감사). 일주 해설(natal)은 그대로.
    stage_txt = _first_sentence(stage.get("incoming") or stage["natal"], 110) if stage else ""
    pillar_line = (
        f"{note} · 십이운성 {stage_name}"
        + (f"({stage_txt})" if stage_txt else "")
        + f" · {getattr(luck_pillar, 'yongsin_alignment', '')}"
    )
    _first = first_arrival_note(result, ganji, getattr(luck_pillar, "period_type", ""), fav)
    if _first:
        pillar_line += f" · {_first}"

    rel_index = _luck_rel_text_index()
    rel_lines: list[str] = []
    seen: set[str] = set()
    for raw in getattr(luck_pillar, "relations_to_chart", []) or []:
        if ":" not in raw or raw in seen:
            continue
        seen.add(raw)
        prefix, rest = raw.split(":", 1)
        if prefix.endswith("기여"):  # 삼합/방합 부분 가세(미약) — 글자쌍이 아니라 오행
            rel_lines.append(f"{prefix}: {rest} 기운에 부분 가세(미약)")
        else:
            members = frozenset(m for m in rest.replace("·", "-").split("-") if m)
            item = next(
                (it for it in rel_index.get(members, [])
                 if it["type"] in _LUCK_REL_TYPE.get(prefix, ())),
                None,
            )
            if item is not None:
                rel_lines.append(
                    f"{item['name']}({rest}): {_first_sentence(item['fromLuck'], 150)}"
                )
            else:
                rel_lines.append(f"{prefix}: {rest}")
        if len(rel_lines) >= 5:
            break

    # 운(運) 천간이 원국과 맺는 천간합의 작용 모드(합화/합반/합거)+신뢰도 — 엔진 판정.
    from .hap_lines import luck_hap_mode_lines  # 지역 import — 순환 의존 회피
    luck_stem = ganji[0] if len(ganji) >= 1 else ""
    luck_branch = ganji[1] if len(ganji) >= 2 else ""
    rel_lines.extend(luck_hap_mode_lines(
        result,
        [luck_stem] if luck_stem else None,
        [luck_branch] if luck_branch else None,
    ))
    # 반복 구조 활성화(2026-10-27) — 같은 글자 유입·반복 그룹 충. 새 사건이 아니라 구조의
    # 기간 활성화.
    from .repetition_structure import activation_line, repetition_activations

    for _act in repetition_activations(
        result, getattr(luck_pillar, "period_type", ""), str(getattr(luck_pillar, "label", "")),
        ganji,
    ):
        rel_lines.append(f"반복 구조(서술 전용): {activation_line(_act)}")

    # 운 신살은 들어온 운 레벨이 곧 시기·작용력 — 대운=장기 배경, 세운=올해, 월/일=단기.
    level_ko = _LUCK_LEVEL_KO.get(getattr(luck_pillar, "period_type", ""), "운")
    sinsal_lines: list[str] = []
    dohwa_text_keys: list[str] = []
    texts = _sinsal_text_by_name()
    # 상위 3개 절단은 사전 문구가 있는 신살만 센다(문구 없는 이름이 슬롯을 먹지 않게). 도화는
    # 운 도화 줄(십성군·사용 규칙)의 유일한 근거라 3개 밖으로 밀리면 마지막 슬롯을 내준다
    # (2026-10-14 검수: 길신 2개+사정지가 앞서면 도화가 4번째가 되어 연애운 줄과 달라졌다).
    named: list[tuple[str, dict]] = []
    for s in getattr(luck_pillar, "luck_sinsal", []) or []:
        name = getattr(s, "name", None) or (s.get("name") if isinstance(s, dict) else None)
        item = texts.get(name) if name else None
        hidden = getattr(s, "hidden", False) or (isinstance(s, dict) and s.get("hidden", False))
        if item is not None and name is not None and not hidden:
            named.append((name, item))
    # 자리별 12신살 9종(2026-11-12 판정 복원)은 모든 운 지지에 하나씩 붙는 일반 표지라,
    # 특정 조건으로 성립한 신살 뒤로 보낸다(안정 정렬) — 3개 슬롯이 남을 때만 실린다.
    named.sort(key=lambda e: e[0] in TWELVE_SINSAL_POSITIONAL)
    selected = named[:3]
    dohwa_entry = next((e for e in named if e[0] == "도화"), None)
    if dohwa_entry is not None and dohwa_entry not in selected:
        selected = named[:2] + [dohwa_entry]
    for name, item in selected:
        # 운 신살은 '체질'이 아니라 그 시기에 터지는 '사건' — fromLuck 우선(없으면 manifestation).
        body = item.get("fromLuck") or item["manifestation"]
        line = (
            f"(보조·{level_ko} 유입) {name}: {_first_sentence(body, 110)} "
            f"양면 {_first_sentence(item['flipSide'], 80)}"
        ) + _sinsal_branch_advice_note(item, [str(getattr(luck_pillar, "branch", ""))])
        if name == "도화":
            # 운 도화 × 십성군(2026-10-13) — 기존 운 진도화 판정에 기준 지지·운 지지 본기 십성군과
            # 십성군 문구(운에 적용된 설명)를 붙인다. 한 줄 1건 — 두 기준이 겹쳐도 가산 없음.
            dohwa = luck_dohwa_sinsal_line(result, luck_pillar)
            if dohwa is not None:
                line, key = dohwa
                dohwa_text_keys.append(key)
        sinsal_lines.append(line)

    # 길흉 표현 제한(Phase 5b-2a) — 점수·순위 불변, 문장 강도만 clamp(단일 기간 블록만).
    # rollback: EXPRESSION_CLAMP_ENABLED=False 면 라인 미노출(즉시 off — 계산·shadow 무관).
    # 5b-2b: domain_key 있으면 등급을 도메인 언어로 번역(미상/미매핑은 base guidance).
    from .shadow_scoring import (  # 지역 import — 순환 의존 회피
        domain_expression_phrase,
        luck_expression_clamp,
    )
    clamp = (
        luck_expression_clamp(result, ganji)
        if _op_config.EXPRESSION_CLAMP_ENABLED else None
    )
    if clamp is not None:
        phrase = domain_expression_phrase(
            domain_key, clamp["expression_class"], clamp["guidance"]
        )
        limit = f"[표현 제한] {clamp['expression_class']} — {phrase}"
        if clamp["low_operability"] is not None:
            limit += f"; 용신운이나 작동성 낮아({clamp['low_operability']}) 강한 길운 단정 금지"
        pillar_line += f" · {limit}(점수·순위 불변)"

    gongmang = list(getattr(luck_pillar, "gongmang_activation", []) or [])
    return {
        "pillar_line": pillar_line,
        "relation_lines": rel_lines,
        "sinsal_lines": sinsal_lines,
        "gongmang": gongmang,
        "dohwa_text_keys": dohwa_text_keys,
    }


#: 처음 들어오는 용·희신 기운 — 세운만(월·일운은 짧아 적응 서술이 맞지 않고, 대운 기둥은
#: `build_luck_grounding` 호출 경로가 없다 — 2026-10-27 재검토에서 대운 분기는 사문이라 뺐다).
_FIRST_ARRIVAL_LEVELS = frozenset({"year"})
_FIRST_ARRIVAL_ROLES = ("용신", "희신")


def first_arrival_note(
    result: ManseV2Result, ganji: str, period_type: str, fav: dict[str, str],
) -> str:
    """원국 표면에 없던 용·희신 오행이 세운으로 들어올 때의 체감 서술 1구절(2026-10-27).

    필요한 기운이라도 처음 들어올 때는 바로 편해지기보다 낯섦·내면의 조정이 먼저 올 수 있다는
    서술 전용 줄이다. 용신 판정(부재해도 필요는 유지 — 결정 D)과 점수는 바꾸지 않는다.

    Args:
        result: 원국 결과(`force_analysis.five_elements.visible_percent` 사용).
        ganji: 운 간지 2글자.
        period_type: LuckPillar.period_type(year 만 대상 — daewoon/month/day 는 빈 문자열).
        fav: {오행 한자: 역할} — `event_scoring.favorability_map`.

    Returns:
        서술 구절. 해당 없으면 빈 문자열.
    """
    if period_type not in _FIRST_ARRIVAL_LEVELS or len(ganji) < 2 or result.force_analysis is None:
        return ""
    vis = result.force_analysis.five_elements.visible_percent or {}
    try:
        els = [str(STEM_ELEMENT[Stem(ganji[0])]), str(BRANCH_ELEMENT[Branch(ganji[1])])]
    except ValueError:
        return ""
    hits: list[str] = []
    for el in els:
        role = fav.get(el, "")
        if role in _FIRST_ARRIVAL_ROLES and vis.get(el, 0.0) <= 0 and f"{el}({role})" not in hits:
            hits.append(f"{el}({role})")
    if not hits:
        return ""
    return (
        f"처음 들어오는 기운: 원국 겉에 없던 {'·'.join(hits)}이(가) 들어오는 운 — "
        "필요한 기운이어도 바로 편해지기보다 낯섦·내면의 조정이 먼저 올 수 있고, "
        "들어온 기운을 직접 써 보는 행동이 체감을 앞당길 수 있다(서술 전용 — 점수·판정 불변)"
    )


#: 운 도화 사용 규칙 — 원국 도화와 구분(2026-10-13 데굴님 지시).
_DOHWA_BASE_FRAME = {
    "year": "연주=타인 시선: 사회적 이미지·첫인상에 매력이 실리는 결",
    "day": "일지=배우자궁: 사생활·가까운 인연 쪽 끌림",
}
_LUCK_DOHWA_RULE = (
    "사용 규칙: 이 기간에 들어온 도화다 — 타고난 성향이나 평생의 매력으로 설명하지 말고 원국 "
    "도화와 구분해 그 기간의 매력 노출·인연 기회로만 말할 것. 기준이 둘이어도 한 번만 다룰 것."
)


def luck_dohwa_sinsal_line(result: ManseV2Result, luck_pillar: object) -> tuple[str, str] | None:
    """운 기둥 1개의 운 도화 줄 — 기간 총운 운 신살 줄과 주제별 기간 질문 블록이 공유한다.

    두 경로가 같은 판정(sinsal_for_luck '도화')·같은 십성군·같은 기간 제한 규칙을 쓰도록 한 곳에서
    만든다(2026-10-13). 운 도화가 아니면 None.

    Returns:
        (줄, 노출 문구 키 'luck_combo:{군}') 또는 None.
    """
    level_ko = _LUCK_LEVEL_KO.get(getattr(luck_pillar, "period_type", ""), "운")
    ld = analyze_luck_dohwa(result, luck_pillar, level_ko.split("(")[0])
    item = _sinsal_text_by_name().get("도화")
    if ld is None or item is None:
        return None
    body = item.get("fromLuck") or item["manifestation"]
    base = (
        f"(보조·{level_ko} 유입) 도화: {_first_sentence(body, 110)} "
        f"양면 {_first_sentence(item['flipSide'], 80)}"
    )
    return _luck_dohwa_line(ld, base)


def _luck_dohwa_line(ld: LuckDohwa, base_line: str) -> tuple[str, str]:
    """운 도화 줄 — 기간·운 지지·기준·십성군·십성군 문구(운에 적용된 설명)·사용 규칙.

    해석 문구는 reviewed 와 무관하게 기본으로 싣는다(검수는 실제 사용 결과로 판단).

    Returns:
        (줄, 노출 문구 키 'luck_combo:{군}').
    """
    from .dohwa import load_dohwa_texts

    slot_ko = {"year": "연지", "day": "일지"}
    # P2-1(2026-10-25 강의 T2): 연지 기준=연주(타인 시선·사회적 이미지·첫인상)에 매력 / 일지 기준=
    # 사생활·가까운 인연 쪽 끌림 — 기준별 의미를 나눠 적는다(점수 없음).
    bases = "·".join(
        f"{slot_ko[b.slot]} {b.branch} 기준({b.trine}국 — {_DOHWA_BASE_FRAME[b.slot]})"
        for b in ld.bases
    )
    combo = load_dohwa_texts()[f"combo:{ld.group.value}"]
    head = base_line.split(":", 1)[0]  # '(보조·세운(올해) 유입) 도화'
    rest = base_line.split(":", 1)[1].strip()
    line = (
        f"{head}(운 진도화): {ld.period_label} {ld.ganji}의 지지 {ld.branch} [{bases}] — "
        f"{ld.group_label}(운 지지 본기 {ld.ten_god}, 원국 일간 기준) · 운에 적용된 설명 — "
        f"매력의 핵심: {combo['core']} · 발현 방식: {combo['manifestation']} · {rest} · "
        f"{_LUCK_DOHWA_RULE}"
    )
    return line, f"luck_combo:{ld.group.value}"


def _first_sentence(text: str, limit: int = 160) -> str:
    """해석 텍스트의 첫 문장(토큰 절제) — '다.' 기준, 상한 길이 보호."""
    idx = text.find("다.")
    snippet = text[: idx + 2] if idx != -1 else text
    return snippet[:limit].strip()


def _match_relation_item(relation_type: str, members: list[str]) -> dict | None:
    """원국 상호작용 → relations.json 항목 매칭(같은 글자 쌍의 여러 관계는 type 으로 가린다).

    엔진 종류가 `_ENGINE_RELATION_DICT_TYPES` 에 있으면 그 type 후보에 맞는 항목만 돌려준다 —
    맞는 것이 없으면 None(같은 글자 쌍의 다른 관계 이름을 빌리지 않는다). 표에 없는 종류는 종전대로
    type 이 같은 항목, 없으면 글자 쌍의 유일한 항목을 돌려준다.
    """
    candidates = _relation_items_by_members().get(frozenset(members), [])
    if not candidates:
        return None
    allowed = _ENGINE_RELATION_DICT_TYPES.get(relation_type)
    if allowed is not None:
        return next((item for item in candidates if item["type"] in allowed), None)
    for item in candidates:
        if item["type"] == relation_type:
            return item
    return candidates[0] if len(candidates) == 1 else None


def _glyph_reading(glyphs: list[str]) -> str:
    """간지 글자 목록의 한글 읽기 — 관계 이름 조립용.

    겹친 글자는 한 번만 쓰고 순서는 子丑寅…·甲乙丙… 정의 순으로 맞춘다(relations.json 의 이름이
    `축미충`·`축사유삼합` 처럼 이 순서를 쓰므로 조립한 이름도 같은 순서여야 같은 글자 쌍이 같은
    읽기로 보인다).
    """
    branches = sorted(
        {Branch(g) for g in glyphs if g in _BRANCH_VALUES}, key=list(Branch).index,
    )
    stems = sorted({Stem(g) for g in glyphs if g in _STEM_VALUES}, key=list(Stem).index)
    return "".join([*(STEM_KO[s] for s in stems), *(BRANCH_KO[b] for b in branches)])


def _composed_relation_label(relation_type: str, members: list[str]) -> str | None:
    """relations.json 에 글자 쌍 항목이 없는 관계의 한글 이름(없으면 None).

    - 반합: `유축반합` 처럼 두 글자 읽기 + 반합.
    - 삼형의 두 글자: `축미형(축술미삼형 중 두 글자)` — 세 글자가 다 모인 삼형과 구분해 적는다.
      엔진은 삼형 세 글자 중 둘이 있으면 형으로 본다(manse_core relations — 판정은 그대로).
    """
    reading = _glyph_reading(members)
    if not reading:
        return None
    if relation_type == "half_harmony":
        return f"{reading}반합"
    if relation_type == "punishment":
        have = frozenset(members)
        for participants, items in _relation_items_by_members().items():
            triple = next((it for it in items if it["type"] == "punishment_triple"), None)
            if triple is not None and have < participants:
                return f"{reading}형({triple['name']} 중 두 글자)"
        return f"{reading}형"
    return None


#: 서술 블록에서 생략하는 재물 주장 유형(2026-10-13 데굴님 확정 — ilju.json wealth_claims).
#: 기준은 **문장 유형**이며 재성의 용희기구한과 무관하다(재성이 용·희신이어도 같은 규칙).
#:   fortune_assertion — 일주만으로 재물복을 단정할 수 없다.
#:   accumulation      — 축재 결과는 원국 전체와 운을 함께 봐야 해서 일주 블록이 말할 수 없다
#:                       (재물 그릇·준비기 블록이 맡는다).
#:   ability           — 능력 종류별로 필요한 근거가 다르다(수익 구조 ≠ 사업 판단력,
#:                       수익 창출 ≠ 보존·관리). 현재 엔진은 그 수준까지 구분하지 못하므로
#:                       근거 부족으로 생략한다.
#: 유지: interest(관심·성향), cultural_symbol(띠 동물 상징 — 개인 재물복 근거로 쓰지 않는다는
#: 규칙은 context_reducer 의 일주 자료 사용 규칙이 함께 싣는다).
#: 생략은 문장 단위이며 고쳐 쓰지 않는다(새 문안 금지 — 원칙 10). 복합 문장은 무관한 장점도 함께
#: 빠지므로 사전에 split_review 로 표시해 분리 감수 대상으로 남긴다.
_ILJU_OMIT_CLAIM_TYPES: frozenset[str] = frozenset({"fortune_assertion", "accumulation", "ability"})


def _ilju_omitted(entry: dict) -> dict[str, set[str]]:
    """field → 생략할 원문 집합."""
    out: dict[str, set[str]] = {}
    for claim in entry.get("wealth_claims", []):
        if claim["type"] in _ILJU_OMIT_CLAIM_TYPES:
            out.setdefault(claim["field"], set()).add(claim["text"])
    return out


def _strip_sentences(text: str, sentences: set[str]) -> str:
    """서사에서 태그된 문장을 통째로 걷어낸다(앞뒤 공백 정리, 나머지 문장은 그대로)."""
    for sent in sentences:
        text = text.replace(sent, "")
    return re.sub(r"\s{2,}", " ", text).strip()


def _serialize_ilju(entry: dict) -> str:
    """일주 엔트리 → 프롬프트 텍스트(basis·wealth_claims는 내부 근거라 제외).

    재물 주장 태그 중 `_ILJU_OMIT_CLAIM_TYPES` 문장은 싣지 않는다 — LLM이 일주 일반 문장을
    이 사람의 재물복·재물 능력으로 옮겨 쓰는 것을 막는다(2026-10-13 실답: 재성 구신 명식에
    '타고난 재물 감각이 있는 명식'). 비워진 줄(밝은 면이 모두 생략 등)은 줄째 생략한다.
    """
    animal = f"{entry['animal']['color']} {entry['animal']['name']}"
    traits = entry["traits"]
    omit = _ilju_omitted(entry)
    header = f"일주 {entry['ganji']} ({animal})"
    if entry["imagery"] not in omit.get("imagery", set()):
        header += f" — {entry['imagery']}"
    light = [t for t in traits["light"] if t not in omit.get("traits.light", set())]
    shadow = [t for t in traits["shadow"] if t not in omit.get("traits.shadow", set())]
    lines = [header, _strip_sentences(entry["narrative"], omit.get("narrative", set()))]
    if light:
        lines.append("밝은 면: " + " / ".join(light))
    if shadow:
        lines.append("그림자: " + " / ".join(shadow))
    lines.append(f"배우자궁: {entry['spouse_palace_note']}")
    # 행동·생각 패턴(2026-12-02) — 성향을 묻는 질문에서 쉬운 설명의 재료. 쓰는 때는 일주 자료 사용
    # 규칙과 성향 질문 지시문이 정한다.
    from .ilju_patterns import pattern_lines  # 지역 import — 순환 의존 회피

    lines.extend(pattern_lines(entry))
    return "\n".join(lines)


# 작동 역할 요약 token 절제(Phase 5a). warnings 최대 개수 + 누적 char 예산(토큰 proxy):
# 우선순위 순으로 예산 내까지만 채택(초과 시 하위 warning부터 드롭).
_MAX_WARNINGS = 3
_WARNINGS_CHAR_BUDGET = 120


def _trim_warnings(warnings: list[str]) -> list[str]:
    """우선순위 보존하며 개수·char 예산 내로 자른다(초과 시 하위 warning 드롭)."""
    out: list[str] = []
    used = 0
    for w in warnings[:_MAX_WARNINGS]:
        if used + len(w) > _WARNINGS_CHAR_BUDGET:
            break
        out.append(w)
        used += len(w)
    return out


def _operability_level(operability: float | None) -> str:
    """operability 수치 → 표시용 밴드(높음/보통/낮음). None 이면 빈 문자열."""
    if operability is None:
        return ""
    if operability < OPERABILITY_LEVEL_BANDS["low"]:
        return "낮음"
    if operability < OPERABILITY_LEVEL_BANDS["mid"]:
        return "보통"
    return "높음"


def build_yongsin_operational_summary(
    result: ManseV2Result,
) -> YongsinOperationalSummary | None:
    """원국 기준 작동 역할 compact 요약(Phase 5a). 구형/부분 결과면 None(안전 fallback).

    operational_role 해석은 OPERATIONAL_ROLE_CLASS mapper 만 사용(문자열 substring 파싱 금지).
    warnings 는 deterministic 우선순위로 ≤3: ①조건부 희신/병 ②용신 operability 저하 ③조후/합/혼잡.
    점수·이벤트 판정 불변 — 이 요약은 작동성·조건부 해석 참고 자료일 뿐이다.
    """
    ya = result.yongsin_analysis
    if ya is None or not ya.operational_roles:
        return None
    primary = ya.final.get("yongsin") or ""
    yong_role = next((r for r in ya.operational_roles if r.element == primary), None)
    operability = yong_role.operability if yong_role else None

    main_support = [
        f"{r.element}: {r.operational_role}"
        for r in ya.operational_roles if r.operational_role == "조후보조신"
    ]
    conditional = [
        f"{r.element}: {r.operational_role}"
        for r in ya.operational_roles
        if OPERATIONAL_ROLE_CLASS.get(r.operational_role) == "conditional"
    ]

    # warnings — deterministic 우선순위(①조건부 희신/병 ②용신 작동성 ③구조), 간결 명령형.
    # 상세 수치·factor 는 위 블록 라인에 이미 있으므로 warning 은 imperative 만(토큰 절약).
    level = _operability_level(operability)
    warnings: list[str] = []
    cond_byung = [
        r.element for r in ya.operational_roles
        if r.operational_role in ("조건부 희신/병", "조건부 한신/병")
    ]
    if cond_byung:
        warnings.append(
            f"{'·'.join(cond_byung)}: 자동 길신 처리 금지(원국 과다·병 — 중첩 유입 시 기신성)"
        )
    if level == "낮음":
        warnings.append(f"{primary}: 용신이나 작동성 약함")
    has_structure = any(
        r.note and ("officer_hap" in r.note or "관살혼잡" in r.note)
        for r in ya.operational_roles
    ) or bool(main_support)
    if has_structure:
        warnings.append("관살혼잡·합·조후 맥락 — 작용 단순치 않음")

    factors = list(yong_role.operability_factors) if yong_role else []
    # 선정 근거 추적(2026-10-01) — 결정론 문자열만 그대로 전달(구형 결과면 None).
    trace = ya.decision_trace
    conflict_ko = None
    if trace is not None and trace.axis_conflict and trace.axis_conflict.get("significant"):
        c = trace.axis_conflict
        conflict_ko = f"억부 {c.get('eokbu')} / 조후 {c.get('johu')} — {c.get('resolution')}"
    # 프리픽스 토큰 절약 — 희신 기능은 괄호 앞 핵심어만, 부작용 주석은 첫 1건만.
    heesin_fn_short = (
        trace.heesin_function_ko.split("(", 1)[0] if trace is not None and trace.heesin_function_ko
        else None
    )
    return YongsinOperationalSummary(
        primary_yongsin=primary,
        operability=operability,
        operability_level=level,
        operability_factors=factors,
        operability_factors_ko=[OPERABILITY_FACTOR_SHORT.get(f, f) for f in factors],
        main_support=main_support,
        conditional=conditional,
        warnings=_trim_warnings(warnings),
        heesin_element=ya.final.get("heesin") or None,
        heesin_function_ko=heesin_fn_short,
        decision_problem=trace.problem if trace is not None else None,
        decision_path=(
            trace.chosen_path.split(" — ", 1)[0] if trace is not None else None  # 모델 라벨만
        ),
        axis_conflict_ko=conflict_ko,
        collateral=list(trace.collateral[:1]) if trace is not None else [],
    )


def build_chart_interpretation(result: ManseV2Result) -> ChartInterpretation | None:
    """ManseV2Result → ⑤ 명식 구조+해석 자료(고정 prefix 콘텐츠).

    Args:
        result: 만세력 계산 결과(원국·구조분석·신살 포함).

    Returns:
        ChartInterpretation — pillars가 없으면 None.
    """
    if result.pillars is None:
        return None
    from .hap_lines import natal_hap_mode_lines  # 지역 import — 순환 의존 회피
    pillars = result.pillars
    by_pillar_sinsal: dict[str, list[str]] = {}
    if result.traditional_extras is not None and result.traditional_extras.sinsal is not None:
        by_pillar_sinsal = result.traditional_extras.sinsal.by_pillar

    details: list[PillarDetail] = []
    ten_god_names: list[str] = []
    for palace in ("year", "month", "day", "hour"):
        pillar = getattr(pillars, palace)
        if pillar is None:
            continue
        details.append(PillarDetail(
            palace=palace,
            palace_ko=_PALACE_KO[palace],
            ganji=pillar.ganji,
            stem_ten_god=pillar.stem_ten_god,
            branch_ten_god=pillar.branch_main_ten_god,
            twelve_stage=pillar.twelve_unseong,
            sinsal=by_pillar_sinsal.get(palace, []),
            palace_role=_PALACE_ROLE.get(palace, ""),
            palace_scope=_PALACE_SCOPE.get(palace, ""),
        ))
        for name in (pillar.stem_ten_god, pillar.branch_main_ten_god):
            if name and name != "일간" and name not in ten_god_names:
                ten_god_names.append(name)

    natal_relations, relation_ids = _natal_relations(result)
    excerpts = _build_excerpts(
        pillars.day, ten_god_names, relation_ids, pillars=pillars,
        palace_pairs=_relation_palace_pairs(result), void_readings=void_slot_readings(result),
    )
    # 충 완화 글자(2026-11-07) — 원국 충 발췌 끝에 '완화 글자: …' 병기(용·희신 글자만, 서술 전용).
    relief = natal_clash_relief_by_name(result)
    if relief:
        excerpts = [
            e.model_copy(update={"text": f"{e.text} {relief[e.key]}"})
            if e.kind == "relation" and e.key in relief else e
            for e in excerpts
        ]
    excerpts += _repetition_excerpts(result)
    excerpts += _sinsal_excerpts(result)
    excerpts += _favorability_excerpts(result)
    excerpts += _spouse_palace_excerpts(pillars.day.branch)
    # 생활 장면 발췌(2026-11-28)는 맨 뒤 — 토큰 가드가 발췌를 줄일 때 가장 먼저 빠진다.
    from .scene_vocab import scene_excerpts  # 지역 import — 순환 의존 회피
    excerpts += scene_excerpts(result)
    ilju_entry = _ilju_by_ganji().get(pillars.day.ganji)
    return ChartInterpretation(
        pillar_details=details,
        natal_relations=natal_relations,
        stem_root_lines=stem_root_lines(pillars),
        hap_modes=natal_hap_mode_lines(result),
        ilju_text=_serialize_ilju(ilju_entry) if ilju_entry else "",
        excerpts=excerpts,
        yongsin_operational_summary=build_yongsin_operational_summary(result),
    )


def _repetition_excerpts(result: ManseV2Result) -> list[InterpretationExcerpt]:
    """원국 반복 구조 발췌(2026-10-27) — 천간·지지 반복·자형·같은 간지 기둥, 그룹당 1줄.

    판정·문구는 `repetition_structure` 가 맡고 여기서는 싣기만 한다. 첫 줄에 사용 원칙(사건·흉살
    단정 금지, 유불리는 십성·역할, 그룹 단위)을 붙인다. 점수·오행 세력 비개입.
    """
    from .event_scoring import favorability_map
    from .repetition_structure import (  # 지역 import — 순환 회피
        detect_repetition_groups,
        group_line,
        load_repetition_text,
    )

    groups = detect_repetition_groups(result, favorability_map(result))
    if not groups:
        return []
    pr = load_repetition_text()["principles"]
    rule = (
        f" ※ {pr['no_event']} {pr['no_fixed_fortune']} {pr['group_not_pairs']}"
        + (f" {pr['ten_god_first']}" if pr.get("ten_god_first") else "")
    )
    out: list[InterpretationExcerpt] = []
    for i, g in enumerate(groups):
        out.append(InterpretationExcerpt(
            kind="repetition", key=f"반복 구조 {g.char}",
            text=group_line(g) + (rule if i == 0 else ""),
        ))
    return out


_MAX_AMHAP_LINES = 3  # 원국 암합 보조 표기 상한(항목 9)


def relation_label(relation_type: str, members: list[str]) -> tuple[str, str | None]:
    """원국 관계 1건의 표시 이름과 해석 사전 id.

    이름은 ① relations.json 의 같은 종류 항목 ② 글자 읽기로 조립한 이름(반합·삼형의 두 글자)
    ③ 병존·간여지동 같은 패턴 이름 순으로 고른다. 삼형의 두 글자와 반합은 그 글자 쌍만의 해석
    문장이 사전에 없어 id 를 주지 않는다(세 글자가 다 모인 삼형·삼합의 문장을 빌리지 않는다).

    Args:
        relation_type: 엔진(manse_core)의 관계 종류.
        members: 관계에 든 간지 글자.

    Returns:
        (표시 이름, relations_text.json id 또는 None).
    """
    item = _match_relation_item(relation_type, members)
    if item is not None:
        return item["name"], item["id"]
    label = (
        _composed_relation_label(relation_type, members)
        or _PATTERN_RELATION_KO.get(relation_type, relation_type)
    )
    return label, _PATTERN_RELATION_TEXT_ID.get(relation_type)


#: 원국 천간충 줄 상한 — 지지 관계 줄 상한(`_MAX_RELATION_LINES`)과 따로 센다(글자 쌍당 1줄).
_MAX_STEM_CLASH_LINES = 2
#: 기둥 → 궁 라벨(구조 분석 interactions 의 palaces 와 같은 낱말).
_PILLAR_PALACE_LABEL: dict[str, str] = {
    "year": "뿌리·가족궁", "month": "직업·환경궁", "day": "배우자궁", "hour": "자녀·결과궁",
}


#: 원국 관계 줄의 거리 표기를 읽는 법(2026-12-29 인접 점검 2단계) — 표기가 실린 프롬프트에만 붙는다.
#: 근거: 任鐵樵 "紧冲为克，遥冲为动"(붙은 충은 깨고 떨어진 충은 움직인다), 子平眞詮 "隔位太远…
#: 得十之二三"(멀리 떨어진 합은 2~3할). 판정·점수는 바꾸지 않는 서술 지시다.
RELATION_GAP_RULE = (
    "원국 관계 줄의 [한 칸 건넘]·[멀리 떨어짐]은 두 글자가 붙어 있지 않다는 표기다(엔진 판정) — "
    "붙은 관계보다 가볍게 서술한다. 떨어진 충은 부딪쳐 깨지는 것으로 말하지 않고 흔들려 움직이는 "
    "정도로, 떨어진 합은 묶는 힘이 느슨한 것으로 말한다. 표기가 없는 줄에는 거리 이야기를 덧붙이지 "
    "말 것."
)
_GAP_RANK: dict[str, int] = {"adjacent": 0, "skip": 1, "far": 2}
# 판정에 쓰지 않는 반합(떨어져 있고 그 오행이 천간에 없음, 2026-12-30)의 표기와 읽는 법.
WEAK_HALF_MARK = "[힘 약함]"
WEAK_HALF_RULE = (
    f"원국 관계 줄의 {WEAK_HALF_MARK}은 두 글자가 떨어져 있고 그 오행이 천간에도 없어 엔진이 "
    "합의 작용으로 세지 않은 반합이다 — 그 오행의 세력을 이룬다거나 충을 풀어 준다고 "
    "서술하지 말고, 두 글자가 같은 쪽을 본다는 정도까지만 말한다."
)


def relation_gap_mark(kind: str | None) -> str:
    """원국 관계 줄 끝의 거리 표기 — " [한 칸 건넘]" 꼴. 붙은 관계·등급 없음·꺼짐은 빈 문자열."""
    if not period_v2_config.RELATION_GAP_MARK_ENABLED:
        return ""
    label = gap_label_ko(kind)
    return f" [{label}]" if label else ""


def has_relation_gap_mark(lines: list[str]) -> bool:
    """원국 관계 줄에 거리 표기가 하나라도 실렸는가(사용 규칙 줄을 붙일지 정한다)."""
    return any(f"[{label}]" in ln for ln in lines for label in GAP_LABEL_KO.values())


def _stem_clash_gap(result: ManseV2Result, stems: list[str]) -> str | None:
    """원국 천간충 한 쌍의 거리 등급 — 같은 글자 쌍이 여러 자리에 있으면 가장 가까운 것."""
    pillars = result.pillars
    if pillars is None or len(stems) != 2:
        return None
    spots = [
        (name, str(getattr(pillars, name).stem))
        for name in ("year", "month", "day", "hour")
        if getattr(pillars, name) is not None
    ]
    kinds = [
        relation_gap("stem", [pa, pb])
        for i, (pa, sa) in enumerate(spots) for pb, sb in spots[i + 1:]
        if {sa, sb} == set(stems)
    ]
    ranked = sorted((k for k in kinds if k is not None), key=lambda k: _GAP_RANK[k])
    return ranked[0] if ranked else None


def natal_stem_clashes(result: ManseV2Result) -> list[tuple[list[str], list[str], int | None]]:
    """원국 네 천간 사이의 천간충(甲庚·乙辛·丙壬·丁癸) — (두 글자, 궁 라벨, 일간 글자의 위치) 목록.

    만세력 코어의 원국 관계 목록은 천간충을 내보내지 않아(운 쪽만 판정) 원국 관계 줄에 빠져 있었다
    (2026-12-24 점검 — 글자 쌍 보유 38.3%). 천간합과 같은 자리 규칙(네 천간의 모든 쌍, 이웃 조건
    없음)으로 여기서 찾는다. 표기 전용 어댑터다 — 구조 점수·안정도·판정에는 쓰지 않는다.

    같은 글자 쌍은 한 번만 싣고 궁 라벨을 모은다. 일간이 낀 쌍은 일간 글자의 위치(0 또는 1)를
    함께 준다(십성 구절이 그 글자를 '일간'으로 적는다).
    """
    pillars = result.pillars
    if pillars is None:
        return []
    stems = [
        (name, str(getattr(pillars, name).stem))
        for name in ("year", "month", "day", "hour")
        if getattr(pillars, name) is not None
    ]
    found: dict[frozenset[str], tuple[list[str], list[str], int | None]] = {}
    for i, (pa, sa) in enumerate(stems):
        for pb, sb in stems[i + 1:]:
            key = frozenset((sa, sb))
            if key not in STEM_CLASHES:
                continue
            members, palaces, self_index = found.get(key, ([sa, sb], [], None))
            for pos in (pa, pb):
                label = _PILLAR_PALACE_LABEL[pos]
                if label not in palaces:
                    palaces.append(label)
            if "day" in (pa, pb):
                self_index = members.index(sa if pa == "day" else sb)
            found[key] = (members, palaces, self_index)
    order = list(_PILLAR_PALACE_LABEL.values())  # 궁 라벨은 연 → 월 → 일 → 시 순으로 싣는다
    return [
        (members, sorted(palaces, key=order.index), self_index)
        for members, palaces, self_index in found.values()
    ]


def _natal_relations(result: ManseV2Result) -> tuple[list[str], list[str]]:
    """원국 내 가시 관계 + 병존/간여지동/복음 + 천간충 + 암합(보조) → (표시 줄, 해석 사전 id).

    서로 다른 두 글자 사이의 관계(충·형·파·해·육합·천간합·천간충)에는 그 두 글자가 이 명식에서
    무슨 십성·오행인지와 '무엇과 무엇 사이의 일인가'를 한 번 덧붙인다(2026-12-24 십성×오행 풀이
    층, `TEN_GOD_ELEMENT_LAYER_ENABLED`). 같은 글자 쌍이 다른 자리·다른 관계로 다시 나오면
    되풀이하지 않는다.
    """
    lines: list[str] = []
    amhap: list[str] = []  # 암합류 — 보조 라벨로 분리 수집(항목 9)
    ids: list[str] = []
    if result.structure_analysis is None:
        return lines, ids
    sa = result.structure_analysis
    layer_on = period_v2_config.TEN_GOD_ELEMENT_LAYER_ENABLED and result.pillars is not None
    day_master = str(result.pillars.day.stem) if result.pillars is not None else ""
    phrased: set[frozenset[str]] = set()

    def _phrase(relation_type: str, members: list[str], self_index: int | None) -> str:
        """두 글자 관계의 십성·오행 구절(글자 쌍당 1회). 붙일 것이 없으면 빈 문자열."""
        if not layer_on or relation_type not in PAIR_PHRASE_RELATIONS or len(members) != 2:
            return ""
        key = frozenset(members)
        if key in phrased:
            return ""
        phrase = relation_pair_phrase(day_master, members, self_index=self_index)
        if phrase:
            phrased.add(key)
        return f" — {phrase}" if phrase else ""

    for inter in [*sa.interactions, *sa.amplifiers]:
        if inter.relation_type.startswith(_HIDDEN_RELATION_PREFIX):
            # 암합(천간-지장간/지장간-지장간) — 보조 자료로만, 단독 결론 금지.
            if len(amhap) < _MAX_AMHAP_LINES:
                members = "·".join(inter.members)
                palaces = "·".join(dict.fromkeys(inter.palaces)) if inter.palaces else ""
                amhap.append(f"{members}" + (f" ({palaces})" if palaces else ""))
            continue
        label, text_id = relation_label(inter.relation_type, inter.members)
        palaces = "·".join(dict.fromkeys(inter.palaces)) if inter.palaces else ""
        members = "·".join(inter.members)
        line = (
            f"{label}: {members}" + (f" ({palaces})" if palaces else "")
            + relation_gap_mark(inter.gap)  # 떨어진 관계만 표기(붙은 관계는 그대로)
        )
        if line in lines:  # 같은 관계가 같은 자리로 두 번 실리지 않게
            continue
        # 천간 관계에서 일간이 낀 글자는 '일간'으로 적는다(positions 는 members 와 같은 순서).
        self_index = (
            inter.positions.index("day")
            if inter.scope == "stem" and "day" in inter.positions
            and len(inter.positions) == len(inter.members) else None
        )
        lines.append(line + _phrase(inter.relation_type, list(inter.members), self_index))
        if text_id and text_id not in ids:
            ids.append(text_id)
        if len(lines) >= _MAX_RELATION_LINES:
            break
    # 판정에 쓰지 않는 반합 — 표시 전용 목록에서 가져와 표기를 붙인다.
    # 십성·오행 구절은 붙이지 않는다.
    for inter in sa.weak_interactions:
        if len(lines) >= _MAX_RELATION_LINES:
            break
        label, _text_id = relation_label(inter.relation_type, inter.members)
        palaces = "·".join(dict.fromkeys(inter.palaces)) if inter.palaces else ""
        line = (
            f"{label}: {'·'.join(inter.members)}" + (f" ({palaces})" if palaces else "")
            + relation_gap_mark(inter.gap) + f" {WEAK_HALF_MARK}"
        )
        if line not in lines:
            lines.append(line)
    if layer_on:
        for stems, palace_labels, self_index in natal_stem_clashes(result)[:_MAX_STEM_CLASH_LINES]:
            label, text_id = relation_label("clash", stems)
            line = (
                f"{label}: {'·'.join(stems)} ({'·'.join(palace_labels)})"
                + relation_gap_mark(_stem_clash_gap(result, stems))
            )
            lines.append(line + _phrase("stem_clash", stems, self_index))
            if text_id and text_id not in ids:
                ids.append(text_id)
    if amhap:
        lines.append("암합(보조·단독 판정 금지): " + " / ".join(amhap))
    return lines, ids


# 구조 분석 interactions 의 궁 라벨 → 궁위 키(관계 위치 쌍 서사용, 2026-10-15).
_INTERACTION_PALACE_KEY = {
    "뿌리·가족궁": "year", "직업·환경궁": "month", "배우자궁": "day", "자녀·결과궁": "hour",
}
_PALACE_ORDER = {"year": 0, "month": 1, "day": 2, "hour": 3}
_PAIR_KIND_KO = {"clash": "충", "break": "파", "harm": "해"}


def _relation_palace_pair_text() -> dict[tuple[str, str], dict]:
    return {
        (it["kind"], it["pair"]): it
        for it in _load("relation_palace_pairs_text.json")["items"]
    }


def _void_ten_god_text() -> dict[str, str]:
    """십성 → 공망 서사(본문 + 생극 연쇄 가설, 2026-10-23 P3). 출처 등급을 꼬리에 붙인다.

    `utilization`(대체 경로)은 채팅 발췌에 싣지 않는다 — 단건 입력 상한 20k 안에서 10년 창 질문이
    넘치지 않게(e2e 결혼 시기 질문 19,983) 조언층은 remedy·리포트가 담당한다.
    """
    out: dict[str, str] = {}
    for it in _load("void_ten_god_text.json")["items"]:
        parts = [it["text"]]
        if it.get("indirect"):
            parts.append(it["indirect"])
        tag = it.get("evidence_status")
        out[it["ten_god"]] = " ".join(parts) + (f"(출처: {tag}·단정 금지)" if tag else "")
    return out


def _relation_palace_pairs(result: ManseV2Result) -> list[tuple[str, str, str]]:
    """원국 충·파·해 중 서로 다른 두 궁위 사이의 것 → (kind, pair, members) 목록(중복 제거)."""
    sa = result.structure_analysis
    if sa is None:
        return []
    out: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str]] = set()
    for inter in sa.interactions:
        if inter.relation_type not in _PAIR_KIND_KO or len(inter.palaces) != 2:
            continue
        keys = [_INTERACTION_PALACE_KEY.get(p) for p in inter.palaces]
        if None in keys or keys[0] == keys[1]:
            continue
        a, b = sorted((str(keys[0]), str(keys[1])), key=lambda k: _PALACE_ORDER[k])
        pair = f"{a}-{b}"
        if (inter.relation_type, pair) in seen:
            continue
        seen.add((inter.relation_type, pair))
        out.append((inter.relation_type, pair, "·".join(inter.members)))
    return out


def _build_excerpts(
    day_pillar, ten_god_names: list[str], relation_ids: list[str], *, pillars=None,
    palace_pairs: list[tuple[str, str, str]] | None = None,
    void_readings: list[tuple[str, str]] | None = None,
) -> list[InterpretationExcerpt]:
    """원국 활성 십성·일지 운성·궁위별 운성·원국 관계의 해석 발췌(전체 사전 투입 금지).

    `void_readings`(2026-12-31): 공망 자리별 (key, 본문) — 공망 글자의 역할(용·희·기·구·한)에 따라
    `void_reading.void_slot_readings` 가 고른 문장이다. None 이면 종전처럼 십성별 문장만 싣는다.

    궁위별 운성(2026-10-15): 연·월·일·시 각 기둥의 12운성을 `natal_by_palace`(연주=조상·초년,
    월주=부모·형제·청년기, 일주=나·배우자·중년, 시주=자녀·말년)로 한 줄씩 싣는다 — 문체·서사 전용,
    점수 비개입. 시주 미상이면 시주 줄은 없다.
    """
    excerpts: list[InterpretationExcerpt] = []
    ten_gods = _ten_god_by_name()
    for name in ten_god_names:
        item = ten_gods.get(name)
        if item is None:
            continue
        excerpts.append(InterpretationExcerpt(
            kind="ten_god", key=name,
            text=f"{item['core']} 원국: {_first_sentence(item['natal'], 200)}",
        ))
    # 십성다자 성향(2026-10-27) — 십성 발췌 뒤(예산 축소 시 앞 4개 보존 순서 유지).
    excerpts += _group_trait_excerpts(pillars)
    stage_item = _stage_by_name().get(day_pillar.twelve_unseong)
    if stage_item is not None:
        excerpts.append(InterpretationExcerpt(
            kind="twelve_stage", key=day_pillar.twelve_unseong,
            text=f"{stage_item['core']} {_first_sentence(stage_item['natal'], 200)}",
        ))
    if pillars is not None:
        stages = _stage_by_name()
        for palace in ("year", "month", "day", "hour"):
            pillar = getattr(pillars, palace, None)
            if pillar is None:
                continue
            stage_name = str(getattr(pillar, "twelve_unseong", "") or "")
            item = stages.get(stage_name)
            text = (item or {}).get("natal_by_palace", {}).get(palace)
            if text:
                excerpts.append(InterpretationExcerpt(
                    kind="twelve_stage_palace",
                    key=f"{_PALACE_KO.get(palace, palace)} 운성 {stage_name}",
                    text=text,
                ))
        # 공망 글자의 본기 십성별 서사(2026-10-15) — 공망 활성(충발·전실·합) 의미론은 별도.
        # 2026-12-31: 호출부가 역할별로 고른 문장을 넘기면 그것을 쓴다(용·희신=십성군 칸,
        # 기·구신=공통 한 줄, 한신·미확정=종전 문장).
        void_texts = _void_ten_god_text() if void_readings is None else {}
        for key, text in void_readings or []:
            excerpts.append(InterpretationExcerpt(kind="void_ten_god", key=key, text=text))
        for palace in ("year", "month", "hour") if void_readings is None else ():
            pillar = getattr(pillars, palace, None)
            if pillar is None or not getattr(pillar, "gongmang_hit", False):
                continue
            tg = str(getattr(pillar, "branch_main_ten_god", "") or "")
            text = void_texts.get(tg)
            if text:
                excerpts.append(InterpretationExcerpt(
                    kind="void_ten_god",
                    key=f"공망 {pillar.branch}({_PALACE_KO.get(palace, palace)} {tg})",
                    text=text,
                ))
    # 원국 충·파·해의 궁위 쌍 서사(2026-10-15) — 관계 자체의 서술과 별개로 '어느 자리끼리'를 싣는다.
    pair_texts = _relation_palace_pair_text()
    for kind, pair, members in palace_pairs or []:
        item = pair_texts.get((kind, pair))
        if item:
            excerpts.append(InterpretationExcerpt(
                kind="relation_palace",
                key=f"{_PAIR_KIND_KO[kind]} {item['pair_ko']}({members})",
                text=item["text"],
            ))
    relation_texts = _relation_text_by_id()
    for rel_id in relation_ids[:_MAX_RELATION_EXCERPTS]:
        item = relation_texts.get(rel_id)
        if item is None:
            continue
        text = _first_sentence(item["natal"], 200)
        if item.get("natalTrait"):
            # 충 성향 한 문장(2026-10-27) — 그럴 수 있는 경향. 질환어는 참고용 표기 동반(사전 린트).
            text += f" 성향: {item['natalTrait']}"
        excerpts.append(InterpretationExcerpt(kind="relation", key=item["name"], text=text))
    return excerpts


def _group_trait_excerpts(pillars: object) -> list[InterpretationExcerpt]:
    """십성다자 성향 발췌(2026-10-27) — 같은 군 가시 글자 ≥3 인 군만, 두 갈래 발현을 함께.

    판정은 `love_type.group_visible_counts_from_pillars`(연애 유형 1단계와 같은 셈)로만 하고 문구는
    ten_god_group_traits.json 에서 고르기만 한다. 어느 갈래로 드러날지는 명식이 정하지 않으므로
    한쪽으로 단정하지 않게 지시를 함께 붙인다(점수·판정 비개입).
    """
    if pillars is None:
        return []
    from .love_type import (  # 지역 import — 순환 회피
        LOVE_TYPE_COUNT_THRESHOLD,
        group_visible_counts_from_pillars,
    )
    order = ("관성", "재성", "비겁", "식상", "인성")  # love_type 동률 순서와 동일
    counts = group_visible_counts_from_pillars(pillars)
    traits = _group_traits_by_group()
    out: list[InterpretationExcerpt] = []
    ranked = sorted(
        (g for g in order if counts[g] >= LOVE_TYPE_COUNT_THRESHOLD),
        key=lambda g: (-counts[g], order.index(g)),
    )
    for g in ranked:
        item = traits.get(g)
        if item is None:
            continue
        # 갈래 기울기 조건(1.1.0, 2026-11-03 데굴님 승인) — 사전이 지정한 군이 모두 표면 0
        # 이면 ① 쪽 경향 문구를 덧붙인다(예: 비겁 다자 + 인성·관성 부재 → 순응 쪽).
        # 경향 서술·판정 비개입.
        absent = item.get("leanAWhenAbsent") or []
        lean = (
            f" 이 명식: {item['leanA']}"
            if item.get("leanA") and absent and all(counts.get(a, 0) == 0 for a in absent)
            else ""
        )
        out.append(InterpretationExcerpt(
            kind="ten_god_group",
            key=f"{g} 다자({counts[g]}글자)",
            text=(
                f"같은 군이 많아도 두 갈래로 드러날 수 있다 — ①{item['faceA']} ②{item['faceB']}. "
                "어느 쪽으로 드러나는지는 사람·환경에 따라 달라 명식만으로 한쪽을 단정하지 말 것. "
                f"참기 어려워하기 쉬운 상황: {item['trigger']}" + lean
            ),
        ))
    return out


_MAX_SINSAL_EXCERPTS = 5
# 궁성론(2026-06-12 사용자 확정) — 같은 신살도 자리에 따라 시기·대상·작용이 갈린다.
# 문구 원천은 궁위 표(`saju_shared_types.palace_scope`).
_SINSAL_PALACE_LABEL = palace_column("sinsal_label")
_SOCIAL_PALACES = {"year", "month"}  # 年月 = 사회·대외 발현
_PERSONAL_PALACES = {"day", "hour"}  # 日時 = 개인·가정 발현


def _sinsal_positions(analysis: object) -> dict[str, list[str]]:
    """신살 이름 → 위치 목록(year/month/day/hour) 역색인 — 위치별 해석용."""
    out: dict[str, list[str]] = {}
    by_pillar = getattr(analysis, "by_pillar", {}) or {}
    for palace in ("year", "month", "day", "hour"):
        for name in by_pillar.get(palace, []):
            out.setdefault(name, []).append(palace)
    return out


def _sinsal_branch_advice_note(item: dict, branches: list[str]) -> str:
    """신살 글자별 결(byBranch)·조언(advice) 꼬리 — 둘 다 없으면 빈 문자열(2026-10-29 역마살 강의).

    Args:
        item: sinsal_text.json 항목.
        branches: 그 신살이 성립한 자리의 지지 글자(원국 자리 또는 운 지지).
    """
    by_branch = item.get("byBranch") or {}
    seen: list[str] = []
    for b in branches:
        if b in by_branch and by_branch[b] not in seen:
            seen.append(by_branch[b])
    note = (" 글자별 결: " + " / ".join(seen)) if seen else ""
    if item.get("advice"):
        note += f" 조언: {item['advice']}"
    return note


_YEOKMA = "역마살"
#: 연지·일지 삼합국 기준으로 성립하는 상대 신살의 집계기 표시명(년살=도화).
_RELATIVE_BASE_SINSAL: tuple[str, ...] = ("역마살", "도화", "화개살")
#: 운 역마 블록 줄 상한 — 긴 창(5년 이상)에서 월·연 역마 줄이 불어나지 않게.
_YEOKMA_PERIOD_MAX = 6


_MOBILITY_MARKER = "이동지"


def mobility_marker_flip_lines(result: ManseV2Result) -> list[str]:
    """이동지(寅申巳亥 보유 표지) 양면 1줄 — 보유 글자가 있으면 **항상** 싣는다(2026-11-03 데굴님).

    "같은 계절 글자와 묶이면 오히려 한자리에 머무는 결로 나타나기도 한다"는 양면 서술이 반드시
    함께 표시되도록 한다. 계기: 亥×4 여성·申亥亥巳 남성 모두 한 곳에 오래 살았고, 계절 묶임 측정
    (var/season_bound_measure_20261103)에서 묶임이 머묾·이사 어느 쪽도 가르지 못해 규칙 승격 대신
    양면 서술 동반으로 결정. 역마 성립 여부와 무관하며 서술 전용(점수·판정 비개입).
    """
    sinsal = result.traditional_extras.sinsal if result.traditional_extras else None
    item = _sinsal_text_by_name().get(_MOBILITY_MARKER)
    if sinsal is None or item is None or result.pillars is None:
        return []
    pos = [
        p for p in ("year", "month", "day", "hour")
        if _MOBILITY_MARKER in sinsal.by_pillar.get(p, [])
    ]
    if not pos:
        return []
    return [
        "[이동지 양면 — 寅申巳亥 보유 표지(역마 성립 아님), 서술 전용] "
        f"{_mobility_marker_facts(result, pos)} — {item['meaning']} 양면: {item['flipSide']} "
        "보유만으로 이동을 단정하지 말 것 — 같은 글자 반복은 이동 횟수 가산이 아니라 기운의 "
        "집중·반복이며, 충은 촉발 후보이지 거주 이동 확정이 아니다."
        + _mobility_role_note(result, pos)
    ]


#: 용·희신인 이동지에 붙이는 한 문장(2026-12-31). 기·구신 쪽을 뒤집은 문장은 두지 않는다.
MOBILITY_USEFUL_NOTE = (
    " 용·희신인 이동지({where}): 움직임의 재료가 나에게 도움이 되는 글자라, 자리를 옮기는 일이 "
    "조건을 올리는 방식으로 맞을 수 있다 — 가능성으로만 말하고, 역할이 다른 이동지를 '옮기면 "
    "손해'로 뒤집어 말하지 말 것."
)


def _mobility_roles(result: ManseV2Result, pos: list[str]) -> dict[str, str]:
    """이동지 보유 자리 → 그 글자의 역할(용신·희신·기신·구신·한신). 역할 미확정이면 빈 dict."""
    from .event_scoring import favorability_map

    if not period_v2_config.JOB_MOVE_GAIN_ENABLED:
        return {}
    fav = favorability_map(result)
    pil = result.pillars
    if not fav or pil is None:
        return {}
    out: dict[str, str] = {}
    for p in pos:
        pillar = getattr(pil, p, None)
        if pillar is None:
            continue
        role = fav.get(str(BRANCH_ELEMENT[Branch(pillar.branch)]))
        if role:
            out[p] = role
    return out


def _mobility_role_note(result: ManseV2Result, pos: list[str]) -> str:
    """용·희신인 이동지가 있으면 한 문장(없으면 빈 문자열) — 서술 전용, 점수·판정 비개입.

    근거: 三命通會 論驛馬 "小運及行年合驛馬並主遷官得祿"·"有氣即主財"(역마가 힘이 있으면 재물·
    녹봉으로 이어진다). 고전의 조건은 역마의 왕쇠·식재 동반·합이고 '용신'은 현대 통설의 표현이라
    가능성으로만 적는다. 2,000명식에서 이동지가 용·희신인 명식은 35.4%.
    """
    roles = _mobility_roles(result, pos)
    pil = result.pillars
    good = [p for p in pos if roles.get(p) in ("용신", "희신")]
    if not good or pil is None:
        return ""
    where = "·".join(
        f"{_SINSAL_PALACE_LABEL[p].split('(')[0]} {getattr(pil, p).branch}" for p in good
    )
    return MOBILITY_USEFUL_NOTE.format(where=where)


_MOBILITY_GLYPHS = "寅申巳亥"
#: 계절(방합) 세 글자 — 이동지가 속한 계절의 방합 완성 여부를 사실로만 적는다(정착 판정 아님).
_SEASON_OF: dict[str, str] = {"寅": "寅卯辰", "巳": "巳午未", "申": "申酉戌", "亥": "亥子丑"}


def _mobility_marker_facts(result: ManseV2Result, pos: list[str]) -> str:
    """이동지 양면 줄의 엔진 사실 병기(2026-11-03 데굴님 "예외 사례라면 거기까지 보여주는 게 맞지").

    값만 적는다 — 보유 자리(십성·12운성), 같은 글자 반복(자형 여부), 역마 성립(일지 삼합 기준,
    미성립이면 그 글자의 12신살 이름), 이동지 충·형, 방합 완성 여부. 점수·판정 비개입.
    계기: 亥×4(전부 지살·제왕) 여성이 출생지에 계속 거주 — '역마 다수 정착'이 아니라 '지살 극단
    중첩'
    사례라 구조 사실이 함께 보여야 LLM 이 통설(多馬=분주)로 단정하지 않는다.
    """
    from collections import Counter

    from saju_shared_types.enums import Branch
    from saju_shared_types.twelve_sinsal import (
        branch_of_sinsal,
        relative_twelve_sinsal,
        self_sinsal_bases,
    )

    pil = result.pillars
    assert pil is not None
    label = {p: _SINSAL_PALACE_LABEL[p].split("(")[0] for p in ("year", "month", "day", "hour")}
    held = [(p, getattr(pil, p)) for p in pos if getattr(pil, p, None) is not None]
    natal = [
        getattr(pil, p).branch for p in ("year", "month", "day", "hour") if getattr(pil, p, None)
    ]
    parts: list[str] = []
    # 글자의 역할(용·희·기·구·한)을 함께 적는다(2026-12-31) — 역할 미확정이면 종전 표기 그대로.
    roles = _mobility_roles(result, pos)
    parts.append("보유: " + "·".join(
        f"{label[p]} {x.branch}({x.branch_main_ten_god}·{x.twelve_unseong}"
        + (f"·{roles[p]}" if p in roles else "") + ")"
        for p, x in held
    ))
    rep = [(g, n) for g, n in Counter(x.branch for _p, x in held).items() if n >= 2]
    if rep:
        parts.append("같은 글자 반복: " + "·".join(
            f"{g}×{n}" + ("(자형 1그룹)" if g == "亥" else "(1그룹)") for g, n in rep
        ))
    # 역마 성립 — 기준 자리(SELF_SINSAL_BASE_SLOTS, 2026-11-21 부터 연지·일지). 미성립이면 보유
    # 글자의 12신살 이름(예: 亥=지살)을 밝힌다.
    refs = self_sinsal_bases(pil.year.branch, pil.day.branch)
    est: list[str] = []
    for _slot, ref_ko, ref in refs:
        ym = branch_of_sinsal(ref, "역마살").value
        for p, x in held:
            if x.branch == ym:
                est.append(f"{label[p]} {ym}({ref_ko} {ref.value} 기준)")
    if est:
        parts.append("역마 성립: " + "·".join(dict.fromkeys(est)))
    else:
        # 기준 자리마다(연지·일지) 보유 글자가 어느 12신살 자리인지 밝힌다. 두 기준의 이름이 같으면
        # (같은 삼합국) 기준 라벨을 묶어 한 번만 쓴다.
        by_names: dict[str, list[str]] = {}
        for _slot0, ref_ko0, ref0 in refs:
            names: list[str] = []
            for g in dict.fromkeys(x.branch for _p, x in held):
                try:
                    names.append(f"{g}={relative_twelve_sinsal(ref0, Branch(g))}")
                except (ValueError, KeyError):
                    continue
            by_names.setdefault("·".join(names), []).append(f"{ref_ko0} {ref0.value}")
        parts.append("역마 성립: 없음(" + " / ".join(
            f"{'·'.join(labels)} 기준 {names_txt}" for names_txt, labels in by_names.items()
        ) + ")")
    # 이동지 충·형(원국 관계 목록) — 자형은 반복 항목이 담당.
    sa = result.structure_analysis
    hits: list[str] = []
    seen_dir: list[str] = []
    for it in (sa.interactions if sa is not None else []):
        mem = list(it.members)
        if it.relation_type in ("clash", "punishment") and any(m in _MOBILITY_GLYPHS for m in mem):
            tag = "충" if it.relation_type == "clash" else "형"
            key = "".join(sorted(mem)) + " " + tag
            if key not in hits:
                hits.append(key)
        if it.relation_type == "directional":
            seen_dir.append("".join(mem))
    parts.append("이동지 충·형: " + ("·".join(hits) if hits else "없음"))
    if seen_dir:
        parts.append("방합: 완성 " + "·".join(seen_dir))
    else:
        miss: list[str] = []
        for g in dict.fromkeys(x.branch for _p, x in held):
            season = _SEASON_OF[g]
            absent = "".join(c for c in season if c not in natal)
            miss.append(f"{g}: {absent} 부재" if absent else f"{g}: 글자는 있으나 미성립")
        parts.append("방합: 미완성(" + " / ".join(miss) + ")")
    return " · ".join(parts)


def yeokma_natal_lines(result: ManseV2Result) -> list[str]:
    """원국 역마 성립(일지 삼합 기준 12신살) 1블록 — 이사·직업 질문 전용(2026-10-29).

    원국 신살 발췌(`_sinsal_excerpts`)는 고정 prefix 라 질문과 무관하게 같아야 하고, 중립 신살인
    역마는 5개 상한에 자주 밀린다(표본 96명식: 시주 43·연주 9·일주 6 성립, 발췌 노출은 드묾). 그래서
    이동이 주제인 질문에서만 이 블록으로 따로 싣는다. 이동지(寅申巳亥 보유) 표지는 역마로 쓰지 않되,
    그 양면 줄(`mobility_marker_flip_lines`)은 보유 글자가 있으면 항상 뒤에 붙인다(2026-11-03).
    """
    sinsal = result.traditional_extras.sinsal if result.traditional_extras else None
    item = _sinsal_text_by_name().get(_YEOKMA)
    if sinsal is None or item is None or result.pillars is None:
        return []
    pos = [p for p in ("year", "month", "day", "hour") if _YEOKMA in sinsal.by_pillar.get(p, [])]
    if not pos:
        return mobility_marker_flip_lines(result)
    where = ", ".join(
        f"{_SINSAL_PALACE_LABEL[p].split('(')[0]}({getattr(result.pillars, p).branch})"
        for p in pos if getattr(result.pillars, p, None) is not None
    )
    bypos = item.get("byPosition") or {}
    pos_texts: list[str] = []
    if bypos and any(p in _SOCIAL_PALACES for p in pos):
        pos_texts.append(bypos["social"])
    if bypos and any(p in _PERSONAL_PALACES for p in pos):
        pos_texts.append(bypos["personal"])
    branches = [getattr(getattr(result.pillars, p, None), "branch", "") for p in pos]
    return [
        "[역마 — 원국 성립(일지 삼합 기준 12신살), 서술 전용 — 성립만으로 이사·이직을 "
        "단정하지 말고 운의 이동 신호와 함께 볼 것]",
        f"위치: {where} — {item['meaning']}"
        + (" 위치별: " + " / ".join(pos_texts) if pos_texts else "")
        + _sinsal_branch_advice_note(item, branches),
        *mobility_marker_flip_lines(result),
    ]


def yeokma_period_lines(pillars: list[Any], periods: list[str]) -> list[str]:
    """후보 기간 가운데 운으로 역마가 들어오는 기간 1블록 — 이사·직업 질문 전용(2026-10-29).

    사건 후보로 답하는 경로에는 운 신살 줄이 없어(연·월 총운의 `build_luck_grounding` 에만 있음)
    글자별 결이 실리지 않던 공백을 메운다. 운 기둥의 `luck_sinsal` 판정(엔진)을 그대로 쓴다.

    Args:
        pillars: 운 기둥(세운·월운) 후보 — 라벨로 기간을 찾는다(중복은 첫 것).
        periods: 후보 기간 라벨('YYYY'·'YYYY-MM') — 순서 유지, 같은 기간은 한 번.
    """
    item = _sinsal_text_by_name().get(_YEOKMA)
    if item is None:
        return []
    by_label: dict[str, Any] = {}
    for pl in pillars:
        by_label.setdefault(str(getattr(pl, "label", "")), pl)
    lines: list[str] = []
    seen: set[str] = set()
    # 월 후보('YYYY-MM')는 그 해 세운('YYYY')도 함께 본다 — 역마는 세운 지지로 들어오는 경우가
    # 많은데 이사·이직 질문 후보는 대개 월 단위라 세운 역마가 빠지던 공백(2026-10-29, 2028 戊申).
    expanded: list[str] = []
    for period in periods:
        expanded.append(period)
        if len(period) == 7:
            expanded.append(period[:4])
    for period in expanded:
        pl = by_label.get(period)
        if pl is None or period in seen:
            continue
        seen.add(period)
        names = [getattr(x, "name", None) for x in (getattr(pl, "luck_sinsal", None) or [])]
        if _YEOKMA not in names:
            continue
        body = item.get("fromLuck") or item["manifestation"]
        note = _sinsal_branch_advice_note(
            {**item, "advice": None}, [str(getattr(pl, "branch", ""))],
        )
        lines.append(f"- {period} {getattr(pl, 'ganji', '')}: {_first_sentence(body, 150)}{note}")
        if len(lines) >= _YEOKMA_PERIOD_MAX:
            break
    if not lines:
        return []
    block = [
        "[운 역마 — 후보 기간에 역마가 들어오는 시기(엔진 판정), 서술 전용 — 성립만으로 이동을 "
        "단정하지 말 것]",
        *lines,
    ]
    if item.get("advice"):
        block.append(f"조언: {item['advice']}")  # 조언은 블록 끝에 한 번만
    return block


def _sinsal_excerpts(result: ManseV2Result) -> list[InterpretationExcerpt]:
    """주요 신살의 해석 발췌 — 보조 자료 표기 의무(단독 결론 금지).

    summary의 주요 길신/주의 신살을 우선하고, 없으면 일주 신살로 보충한다. 각 신살은
    원국 위치(궁성)를 표기하고, 자리에 따른 발현 차이(年月=사회 / 日時=개인)를 함께
    제공한다 — 같은 신살도 시기·대상·작용이 달라지기 때문(궁성론).
    """
    if result.traditional_extras is None or result.traditional_extras.sinsal is None:
        return []
    analysis = result.traditional_extras.sinsal
    positions = _sinsal_positions(analysis)
    # 상대 신살(역마살·도화·화개살)은 어느 자리에 서든 '기준 자리(연지·일지)에서 본 판정'이라
    # 일주 신살 보충분 앞에 둔다. 일지 기준 역마·도화는 일주 자리에 서는 일이 없어, 일주 목록만 보면
    # 성립한 역마·도화가 발췌 후보에서 빠질 수 있다(2026-11-12 보정, 병용 복원 뒤에도 유지).
    established_relative = [
        name for name in _RELATIVE_BASE_SINSAL
        if any(name in analysis.by_pillar.get(p, []) for p in ("year", "month", "day", "hour"))
    ]
    names: list[str] = []
    for name in [
        *analysis.summary.major_positive,
        *analysis.summary.major_caution,
        *established_relative,
        *analysis.by_pillar.get("day", []),
    ]:
        if name not in names:
            names.append(name)
    # 역마 성립(상대 12신살)이 있으면 같은 글자 보유 표지(이동지)는 뺀다 — 성립이 보유를 포함하고,
    # 표지가 발췌 슬롯을 먼저 차지해 성립한 역마가 밀리던 결함(2026-10-29 역마살 강의 대조).
    carry_marker_flip = False
    if "역마살" in names and "이동지" in names:
        names.remove("이동지")
        carry_marker_flip = True  # 양면 문장은 역마살 줄에 실어 보존(2026-11-03 데굴님)
    texts = _sinsal_text_by_name()
    excerpts: list[InterpretationExcerpt] = []
    for name in names:
        item = texts.get(name)
        if item is None:
            continue
        pos = positions.get(name, [])
        palace_note = (
            " [위치: " + ", ".join(_SINSAL_PALACE_LABEL[p] for p in pos) + "]"
            if pos else ""
        )
        # 위치별 발현(궁성론) — 자리에 사회궁(年月)/개인궁(日時)이 걸린 쪽만 덧붙인다.
        bypos = item.get("byPosition")
        pos_texts: list[str] = []
        if bypos and pos:
            if any(p in _SOCIAL_PALACES for p in pos):
                pos_texts.append(bypos["social"])
            if any(p in _PERSONAL_PALACES for p in pos):
                pos_texts.append(bypos["personal"])
        bypos_note = (" 위치별: " + " / ".join(pos_texts)) if pos_texts else ""
        # 실위치 앵커 — '위치별: 년·월에 있으면 …' 일반론을 실제 위치로 오인해 신살을
        # 다른 주로 옮겨 말하던 오독 차단(2026-07-21 데굴님 실로그: 연주 천을귀인을
        # '월주에 있는 천을귀인'으로 서술). 일반론 문구가 붙는 경우에만 덧붙인다.
        if bypos_note and pos:
            labels = "·".join(_SINSAL_PALACE_LABEL[p].split("(")[0] for p in pos)
            bypos_note += f" ※ 실제 위치 {labels} 한정(다른 주로 옮겨 말하지 말 것)."
        # 글자별 결·조언(2026-10-29 역마살 강의) — 성립한 자리의 지지 글자 기준.
        bypos_note += _sinsal_branch_advice_note(item, [
            getattr(getattr(result.pillars, p, None), "branch", "") for p in pos
        ] if result.pillars is not None else [])
        # 이동지 표지를 역마살에 흡수할 때도 "같은 계절 글자와 묶이면 한자리에 머무는 결" 양면은
        # 반드시 함께 보이게 한다(2026-11-03 데굴님 — 계절 묶임 측정 후 규칙 대신 서술 동반 결정).
        if name == "역마살" and carry_marker_flip and (texts.get("이동지") or {}).get("flipSide"):
            bypos_note += f" · 이동지 양면: {texts['이동지']['flipSide']}"
        # 양면 해석 동반(2026-06-12 사용자 확정) — 길신의 그림자·흉성의 빛을 함께.
        excerpts.append(InterpretationExcerpt(
            kind="sinsal", key=name,
            text=(
                f"(보조 — 단독 판정 금지){palace_note} {item['meaning']} "
                f"{_first_sentence(item['manifestation'])} "
                f"양면: {_first_sentence(item['flipSide'], 200)}{bypos_note}"
            ),
        ))
        if len(excerpts) >= _MAX_SINSAL_EXCERPTS:
            break
    return excerpts


def _favorability_excerpts(result: ManseV2Result) -> list[InterpretationExcerpt]:
    """구신·기신의 반전 해석 발췌 — 길흉 고정 금지, 조건부로 돕는 경우 포함(항목: 구신 반전).

    구신/기신은 흉신이지만 태과 제어·탐합망극·통관·제화로 사주를 돕는 반전이 있어,
    이 반전 조건을 LLM에 제공해 '무조건 나쁘다'는 단정을 막는다.
    """
    from .event_scoring import favorability_map

    fav = favorability_map(result)  # {오행 한자: 역할}
    texts = _favorability_by_role()
    excerpts: list[InterpretationExcerpt] = []
    # 용신·기신 운의 다른 얼굴(2026-10-27) — 역할별 1회. 용신 운의 정리·조기 발견을 미화하지 않고,
    # 기신 운의 생활 리듬 신호를 불행 단정 없이 싣는다(사전 otherFace).
    for role in ("용신", "기신"):
        elements = [el for el, r in fav.items() if r == role]
        face = (texts.get(role) or {}).get("otherFace", "")
        if elements and face:
            excerpts.append(InterpretationExcerpt(
                kind="favorability_face", key=f"{'·'.join(elements)} {role} 운의 다른 얼굴",
                text=face,
            ))
    for element, role in fav.items():
        if not is_unfavorable_role(role):
            continue
        item = texts.get(role)
        if item is None:
            continue
        excerpts.append(InterpretationExcerpt(
            kind="favorability", key=f"{element} {role}",
            text=f"{item['core']} 반전: {_first_sentence(item['reversal'], 260)}",
        ))
    return excerpts


# 배우자궁 성향 발췌 말미 공통 마킹 — 경험칙 사전(reviewed:false)임을 LLM에 명시.
_SPOUSE_PALACE_MARKER = " (경험칙·감수 전 — 성향 묘사에만 보조 인용, 판정·시기 인용 금지)"


def _spouse_palace_excerpts(day_branch: str) -> list[InterpretationExcerpt]:
    """배우자궁(일지) 성향 보조 발췌 — 경험칙 사전(spouse_palace_tendency, reviewed:false).

    4인자(子亥巳午)와 계절(봄여름/가을겨울) 두 레이어가 함께 걸릴 수 있다(상보적 —
    최대 2건). 점수·판정·시기 산출에 개입하지 않는 순수 텍스트이며, excerpts 말미에
    붙어 토큰 압박 시 우선 절삭된다(보조 자료 우선순위). 출처는 상담가 강의 경험칙
    (고전 무근)이라 마킹으로 성향 묘사 보조 인용임을 강제한다(2026-07-07 데굴님 승인).
    """
    data = _spouse_palace_tendency()
    excerpts: list[InterpretationExcerpt] = []
    four = data["four_factor"]
    if day_branch in four["branches"]:
        excerpts.append(InterpretationExcerpt(
            kind="spouse_palace_tendency", key=four["label"],
            text=four["text"] + _SPOUSE_PALACE_MARKER,
        ))
    for season in data["season"]:
        if day_branch in season["branches"]:
            excerpts.append(InterpretationExcerpt(
                kind="spouse_palace_tendency", key=season["label"],
                text=season["text"] + _SPOUSE_PALACE_MARKER,
            ))
    return excerpts


def natal_operational_role_map(result: ManseV2Result) -> dict[str, str]:
    """원국(natal) 기준 {오행: operational_role}. operational_roles 없으면 빈 dict(구형 fallback).

    운 입자 해석 guard 용 — 운에서 들어온 오행이 원국에서 어떤 작동 역할인지(조건부 희신/병 등).
    """
    ya = result.yongsin_analysis
    if ya is None or not getattr(ya, "operational_roles", None):
        return {}
    return {r.element: r.operational_role for r in ya.operational_roles}


def _operational_tag(element: str, canonical_role: str | None, oper_role: str | None) -> str:
    """운 입자 오행 인라인 태그 — operational 이 guard 대상이면 '원국 작동' 표기(Phase 5b-1)."""
    base = f"{element} {canonical_role}" if canonical_role else element
    if oper_role and oper_role in LUCK_OPERATIONAL_GUARD:
        return f"({base} → 원국 작동: {oper_role})"
    return f"({base})"


def _operational_guard_suffix(elements: list[str], operational_map: dict[str, str]) -> str:
    """운 입자 오행별 guard suffix(오행별 1회 dedupe). 라벨별 문구는 config."""
    lines: list[str] = []
    seen: set[str] = set()
    for el in elements:
        role = operational_map.get(el)
        if role in LUCK_OPERATIONAL_GUARD and el not in seen:
            seen.add(el)
            lines.append(f"※ 운 {el}: {LUCK_OPERATIONAL_GUARD[role]}")
    return " ".join(lines)


def incoming_stage_note(day_master: str, ganji: str) -> str:
    """운 유입 간지의 일간 기준 12운성 해석 1줄 — **표현 결 전용**(점수·판정 무관).

    daily 결 층(docs/17 §23)의 이식(2026-09-10): 채팅·리포트에는 운의 성질이 문체로
    이어지는 통로가 점수 밴드 어조뿐이었다. `twelve_stages_text.json[incoming]`(운에서
    X를 만나면 — …)의 첫 문장을 후보/기간 옆에 붙여 LLM 이 흐름·결과 서술의 결을 고르게
    한다. 십성 유입 노트(`incoming_ten_god_note`)가 행동 권유의 결이라면 이것은 흐름의
    결이다.

    Args:
        day_master: 일간(한자 1자).
        ganji: 운 간지(한자 2자).

    Returns:
        ``"운에서 장생을 만나면 — 새로운 시작·배움·인연의 에너지가 켜진다."`` 꼴.
        계산 불가·사전 미비면 빈 문자열.
    """
    if not day_master or len(ganji) != 2:
        return ""
    try:
        stage_name = twelve_unseong(Stem(day_master), Branch(ganji[1]))
    except ValueError:
        return ""
    item = _stage_by_name().get(stage_name)
    if not item or not item.get("incoming"):
        return ""
    return _first_sentence(item["incoming"], 90)


def luck_has_pianyin(day_master: str, ganji: str) -> bool:
    """운 간지의 천간 또는 지지 본기가 편인인가 — 도식 문구를 블록당 1회만 붙일 때 쓴다.

    2026-10-30 점검(편인 간지마다 같은 도식 문장 반복) 후속.
    """
    if not day_master or len(ganji) < 2:
        return False
    try:
        dm = Stem(day_master)
        stem_tg = str(ten_god(dm, Stem(ganji[0])))
        branch_tg = str(ten_god(dm, Stem(main_hidden_stem(Branch(ganji[1])).value)))
    except ValueError:
        return False
    return "편인" in (stem_tg, branch_tg)


def career_exit_lecture_texts(
    day_master: str, ganji: str, fav_map: dict[str, str], natal: ManseV2Result | None = None,
    *, include_dosik: bool = True,
) -> list[str]:
    """운 간지 1개에 붙는 외부 강의 번역 문구(조건 성립분만, 사전 id 순).

    - 겁재 천간(비겁 역할이 용신·기신이 아님)·편인(천간 또는 지지 본기)은 natal 없이도 붙는다.
    - 원국 천간 정관×운 상관(환경형)·원국 천간 상관×운 정관(자기형)·정인 완화·여성 분기는 natal 이
      있을 때만. 일간은 원국 천간 조건에서 제외된다(2026-10-29 데굴님 결정: 천간만).
    - ``include_dosik=False`` 면 편인 도식 문구(원국 식신 기준 상수 문구)를 빼고 돌려준다 — 간지
      단위 블록이 간지마다 같은 문장을 되풀이하지 않도록 블록 끝에 1회만 붙인다(2026-10-30 점검).
    """
    if not day_master or len(ganji) < 2:
        return []
    try:
        dm = Stem(day_master)
        stem = Stem(ganji[0])
        branch = Branch(ganji[1])
    except ValueError:
        return []
    stem_tg = str(ten_god(dm, stem))
    branch_tg = str(ten_god(dm, Stem(main_hidden_stem(branch).value)))
    peer_role = fav_map.get(str(STEM_ELEMENT[dm]))
    cxl = _career_exit_text()
    out: list[str] = []
    if stem_tg == "겁재" and peer_role not in ("용신", "기신"):
        out.append(cxl["peer_neutral_mobility"])
    if "편인" in (stem_tg, branch_tg):
        leave = cxl["pianyin_leave"]
        if natal is not None and _natal_gender(natal) == "female":
            leave += " " + cxl["pianyin_leave_female"]
        out.append(leave)
        if natal is not None and include_dosik:
            out.extend(dosik_texts(natal))
    if natal is None or natal.pillars is None:
        return out
    _np = natal.pillars
    natal_stems = {x.stem_ten_god for x in (_np.year, _np.month, _np.hour) if x is not None}
    natal_all = natal_stems | {
        x.branch_main_ten_god for x in (_np.year, _np.month, _np.day, _np.hour) if x is not None
    }
    hits: list[str] = []
    if "정관" in natal_stems and "상관" in (stem_tg, branch_tg):
        hits.append("natal_officer_luck_output")
    if "상관" in natal_stems and "정관" in (stem_tg, branch_tg):
        hits.append("natal_output_luck_officer")
    if hits and "정인" in natal_all:
        hits.append("resource_rescue")
    out.extend(cxl[h] for h in hits)
    return out


def natal_siksin_count(result: ManseV2Result) -> int:
    """원국 식신 가시 글자 수 — 천간(연·월·시)과 지지 본기(연·월·일·시). 일간 제외."""
    p = result.pillars
    if p is None:
        return 0
    n = sum(1 for x in (p.year, p.month, p.hour) if x is not None and x.stem_ten_god == "식신")
    return n + sum(
        1 for x in (p.year, p.month, p.day, p.hour)
        if x is not None and x.branch_main_ten_god == "식신"
    )


def dosik_texts(natal: ManseV2Result) -> list[str]:
    """편인 운이 들어온 기간의 도식 문구(외부 강의 「편인 도식」, 2026-10-29 데굴님 승인).

    원국 식신 1개 → 도식이 정확히 걸림(경제 활동 제약·조심성 상실·큰 결정은 조언), 2개 이상 → 깊게
    걸리지 않음 + 식신 몰입 상담(데굴님 결정: 스스로 문제를 파악·교정하는 카운슬링으로 넣는다).
    원국 식신이 없으면 빈 목록(편인 운 기본 문구만 남는다). 호출자가 편인 유입을 확인한다.
    """
    n = natal_siksin_count(natal)
    if n == 0:
        return []
    cxl = _career_exit_text()
    if n == 1:
        return [cxl["pianyin_dosik_single"]]
    return [cxl["pianyin_dosik_ample"], cxl["siksin_immersion"]]


def career_exit_lecture_block(result: ManseV2Result, periods: list[tuple[str, str]]) -> list[str]:
    """직업 질문용 블록 — 후보 기간의 운 간지마다 강의 번역 문구를 **간지당 1회** 묶는다.

    후보별 note 에 붙이면 같은 달의 후보 수만큼 반복돼 토큰이 늘어나므로(실측 4회 반복) 기간·간지
    단위로 한 번만 낸다. 조건이 하나도 없으면 빈 목록(블록 없음).

    Args:
        result: 본인 명식(원국 천간 조건·성별).
        periods: (기간 라벨, 운 간지) 목록 — 후보 순서를 유지하고 같은 간지는 한 번만.
    """
    from .event_scoring import favorability_map

    if result.pillars is None:
        return []
    fav = favorability_map(result)
    seen: set[str] = set()
    lines: list[str] = []
    pianyin_seen = False
    for period, ganji in periods:
        if not ganji or ganji in seen:
            continue
        seen.add(ganji)
        texts = career_exit_lecture_texts(
            result.pillars.day_master, ganji, fav, result, include_dosik=False,
        )
        if texts:
            lines.append(f"- {period} {ganji}: " + " ".join(texts))
        pianyin_seen = pianyin_seen or luck_has_pianyin(result.pillars.day_master, ganji)
    # 편인 도식 문구는 원국 식신 수만 보는 상수 문구라 간지마다 되풀이하지 않고 블록 끝에 1회
    # (2026-10-30 점검: 편인 간지 3개 → 같은 문장 3회 반복).
    if pianyin_seen:
        dosik = dosik_texts(result)
        if dosik:
            lines.append(
                "- 편인 운 공통(원국 식신 기준, 위 편인 기간 전체에 1회): " + " ".join(dosik)
            )
    if not lines:
        return []
    return [
        "[직장 운 결 — 강의 번역층(원국 글자 × 운 글자)] 아래는 해당 기간 운 글자와 원국 천간의 "
        "관계가 직장 생활에 주는 결이다. 사건명은 그대로 두되 가능성형으로만 쓰고, 휴직과 퇴사를 "
        "섞어 쓰지 말 것.",
        *lines,
    ]


def incoming_ten_god_note(
    day_master: str,
    ganji: str,
    fav_map: dict[str, str],
    operational_map: dict[str, str] | None = None,
    natal: ManseV2Result | None = None,
    *,
    career_lecture: bool = True,
    include_dosik: bool = True,
) -> str:
    """운 유입 간지의 일간 기준 십성 해석 1줄(동적 suffix — 후보별 동반).

    career_lecture(2026-10-30): 직장 강의 번역 문구(환경형·자기형·정인 완화·겁재 역할 무관·편인
    휴직·도식)는 직업 전용이라 호출자가 섹션·질문 도메인으로 켜고 끈다 — 관계·건강·방위 섹션과
    관계 질문 후보 note 에 '휴직·이직' 문구가 실리던 결함(2026-10-30 점검). 일반(총운)·직업은
    True. include_dosik 은 같은 호출 묶음(클러스터 목록) 안에서 도식 문구를 1회로 제한할 때 False.

    natal(2026-10-29)이 주어지면 외부 강의 번역 문구(원국 천간 정관×운 상관 환경형 / 원국 천간
    상관×운 정관 자기형 / 정인 완화 / 편인 휴직 여성 분기)를 조건에 맞게 붙인다 — 단일 기간
    근거(build_luck_grounding·리포트 운 결)에서만 넘기고 후보별 note 는 넘기지 않는다(토큰).
    겁재 역할 무관 문구·편인 휴직 기본 문구는 natal 없이도 붙는다.

    천간·지지 십성을 함께 표기한다 — 단일 천간 십성만 보고 사건을 단정하는
    오류 방지(regression_2025_08: 甲申월 = 정관(甲)+상관(申) 복합). operational_map(원국 기준)이
    주어지면 운 오행의 원국 작동 역할(조건부 희신/병 등)을 함께 표기 + guard suffix(Phase 5b-1).
    operational_map=None/빈 dict 이면 기존 canonical 동작과 완전히 동일하다(explanation only).
    """
    if not day_master or len(ganji) < 2:
        return ""
    try:
        dm = Stem(day_master)
        stem = Stem(ganji[0])
        branch = Branch(ganji[1])
    except ValueError:
        return ""
    op = operational_map or {}
    stem_tg = str(ten_god(dm, stem))
    branch_tg = str(ten_god(dm, Stem(main_hidden_stem(branch).value)))
    # 운 천간/지지 오행의 용기신 역할도 명시 — '계수=구신' 같은 길흉을 LLM이 인지하게.
    stem_el = str(STEM_ELEMENT[stem])
    branch_el = str(BRANCH_ELEMENT[branch])
    stem_tag = _operational_tag(stem_el, fav_map.get(stem_el), op.get(stem_el))
    branch_tag = _operational_tag(branch_el, fav_map.get(branch_el), op.get(branch_el))
    head = (
        f"{ganji} 유입 = 천간 {ganji[0]} {stem_tg}{stem_tag} · "
        f"지지 {ganji[1]} {branch_tg}{branch_tag}"
    )
    item = _ten_god_by_name().get(stem_tg)
    if item is None:
        body = head
    else:
        parts = [head, "—", _first_sentence(item["incoming"])]
        fav = fav_map.get(stem_el)
        if fav == "용신":
            parts.append(_first_sentence(item["asYongsin"]))
        elif fav == "기신":
            parts.append(_first_sentence(item["asGisin"]))
        body = " ".join(parts)
    # 운 간여지동·비겁 용신 이동(2026-10-14 데굴님 확정) — 문구는 사전에서 고르기만 한다.
    texts = _peer_mobility_text()
    if stem_tg == branch_tg:
        body += f" · 운 간여지동(천간·지지 모두 {stem_tg}): {texts['same_pillar']}"
    peer_el = str(STEM_ELEMENT[dm])
    peer_inflow = stem_el == peer_el or branch_el == peer_el
    peer_role = fav_map.get(peer_el)
    if peer_inflow and peer_role in ("용신", "기신"):
        # 기신 대칭(2026-10-15 데굴님 확정) — 이동 뒤 흐름이 나쁜 쪽. 문구는 사전에서 고르기만 한다.
        key = "peer_yongsin_mobility" if peer_role == "용신" else "peer_gisin_mobility"
        body += f" · {texts[key]}"
        if not (stem_el == peer_el and branch_el == peer_el):
            body += f" {texts['weak_inflow']}"
    # 역할별 사건 전환(2026-10-16 데굴님 확정 6규칙) — 사흉신 용신 운·사길신 기신 운. 문구층은
    # 시드 플래그와 무관하게 항상 노출(문구는 사전에서 고르기만 한다). 천간·지지 같은 십성이면 1회.
    role_texts = _role_event_text()
    seen: set[tuple[str, str]] = set()
    for tg, el in ((stem_tg, stem_el), (branch_tg, branch_el)):
        role_key = (tg, fav_map.get(el, ""))
        if role_key in role_texts and role_key not in seen:
            seen.add(role_key)
            body += f" · {role_texts[role_key]}"
    # 외부 강의 번역층(2026-10-29 데굴님 결정) — 문구는 사전에서 고르기만 한다(시드 플래그 무관).
    if career_lecture:
        for text in career_exit_lecture_texts(
            day_master, ganji, fav_map, natal, include_dosik=include_dosik,
        ):
            body += f" · {text}"
    guard = _operational_guard_suffix([stem_el, branch_el], op)
    return f"{body} {guard}".strip() if guard else body
