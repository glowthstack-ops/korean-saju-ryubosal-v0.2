"""격국 평가 — 신뢰도/성패/파격구제/명확도/최종가중치 (v1 geokguk_master_v2 v2 이식).

용신 후보 우선순위 '보정 레이어'이며 단독 확정자가 아니다. 격국 신뢰도는 '성공 크기'가 아니라
'삶의 무대(직업성·역할)의 선명도'를 뜻한다.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

from saju_shared_types.constants import (
    BRANCH_ELEMENT,
    GENERATES,
    STEM_ELEMENT,
    season_state,
    ten_god,
)
from saju_shared_types.enums import Branch, Element, Stem, TenGod
from saju_shared_types.pillars import FourPillarsResult
from saju_shared_types.structure import (
    GeokgukEvaluation,
    StructuralInteraction,
    StructureAnalysis,
)

# 종격 전제 점수 임계는 strength_score 가 SSOT(C1-c C안 2026-10-08: 사본 상수 제거, 판정 임계
# 자체는 불변).
from ..relations.hap_modes import detect_hwagi, natal_stem_pair_gate
from ..strength.dominant_check import dominant_kind
from ..strength.follow_check import detect_follow

# 십성 → 그룹(family) key.
_GROUP_OF: dict[str, str] = {
    TenGod.BIGYEON.value: "peer", TenGod.GEOMJAE.value: "peer",
    TenGod.JEONGIN.value: "resource", TenGod.PYEONIN.value: "resource",
    TenGod.SIKSIN.value: "output", TenGod.SANGGWAN.value: "output",
    TenGod.JEONGJAE.value: "wealth", TenGod.PYEONJAE.value: "wealth",
    TenGod.JEONGGWAN.value: "officer", TenGod.PYEONGWAN.value: "officer",
}
# 격국명 → 격신 그룹.
_GEOK_GROUP: dict[str, str] = {
    "정관격": "officer", "편관격": "officer",
    "정재격": "wealth", "편재격": "wealth",
    "식신격": "output", "상관격": "output",
    "정인격": "resource", "편인격": "resource",
    "건록격": "peer", "양인격": "peer", "월겁격": "peer",
}
# 격국명 → 상신 그룹(들). (v1 §6 success_condition)
# 정재격(2026-12-29 데굴님 승인): 식상(생재)·관성(재를 지킴). 비겁은 재를 빼앗는 쪽이라 상신에서
# 뺐다 — 운 쪽 표(luck_geok_break: 정재격의 파격 십성 = 비견·겁재, 구응 = 관성·식상)와 같은 기준.
# 용신 후보 쪽 사본(yongsin.candidates._GEOK_SANGSIN_GROUPS)은 용신 산정 표라 그대로 둔다.
_GEOK_SANGSIN: dict[str, list[str]] = {
    "정관격": ["wealth", "resource"],
    "편관격": ["output", "resource"],
    "정재격": ["output", "officer"],
    "편재격": ["output", "peer", "officer"],
    "식신격": ["wealth"],
    "상관격": ["resource", "wealth"],
    "정인격": ["officer"],
    "편인격": ["wealth", "output"],
    "건록격": ["wealth", "officer"],
    "양인격": ["officer", "output"],
    "월겁격": ["officer", "output"],
}

_WEAK = {"태신약", "신약", "중화신약"}  # 7단계(2026-10-07): 극 밴드 제거
_STRONG = {"중화신강", "신강", "태신강"}
#: 옛 9단계 태신약 상한 — 종격 신호 전제를 밴드 이름 대신 점수로 보존(탐지 모집단 불변).
_GROUP_KO = {"peer": "비겁", "resource": "인성", "output": "식상",
             "wealth": "재성", "officer": "관성"}

# ── 격 후보(월지 지장간 정기/중기/여기) ──────────────────────────────────────
_STAGE_BASE = {"main": 30, "middle": 20, "residual": 15}  # 위계별 격 성립 기본점
_STAGE_RANK = {"main": 3, "middle": 2, "residual": 1}
_STAGE_KO = {"main": "정기", "middle": "중기", "residual": "여기"}
# 양인(羊刃) 지지 — 양간만 성립. 일간 → 월지가 이 지지일 때만 양인격(음간엔 양인 없음).
_YANGIN = {
    Stem.GAP: Branch.MYO, Stem.BYEONG: Branch.O, Stem.MU: Branch.O,
    Stem.GYEONG: Branch.YU, Stem.IM: Branch.JA,
}


def pattern_name(
    tg: TenGod, day_master: Stem | None = None, month_branch: Branch | None = None,
) -> str:
    """십성 → 격국명. 비견=건록격, 겁재=양인격(양간+양인지지)/월겁격(그 외)."""
    if tg == TenGod.BIGYEON:
        return "건록격"
    if tg == TenGod.GEOMJAE:
        if day_master is not None and _YANGIN.get(day_master) == month_branch:
            return "양인격"
        return "월겁격"
    return f"{tg.value}격"


@dataclass
class GeokCandidate:
    name: str
    stem: Stem
    ten_god: TenGod
    hidden_type: str  # main/middle/residual
    ratio: float
    revealed_position: str | None  # 천간 투간 위치(month 우선) / None

    @property
    def revealed(self) -> bool:
        return self.revealed_position is not None


def build_candidates(pillars: FourPillarsResult, day_master: Stem) -> list[GeokCandidate]:
    """월지 지장간(정기/중기/여기)을 격 후보로 산출. 투간 위치 포함.

    비견·겁재는 월지 정기일 때만 후보다(2026-12-29 데굴님 결정) — 건록격·양인격·월겁격은 월지
    정기가 일간과 같은 오행일 때만 성립하므로, 중기·여기의 비겁은 후보에서 뺀다. 그래서 戊 일간
    巳·午월, 己 일간 午월(정기가 火)은 건록·양인격이 아니라 정기 火의 격으로 잡힌다.
    """
    month_branch = Branch(pillars.month.branch)
    chart_stems = {
        pos: Stem(getattr(pillars, pos).stem)
        for pos in ("year", "month", "hour")
        if getattr(pillars, pos) is not None
    }
    cands: list[GeokCandidate] = []
    for h in pillars.month.hidden_stems:
        stem = Stem(h.stem)
        tg = ten_god(day_master, stem)
        if h.type != "main" and tg in (TenGod.BIGYEON, TenGod.GEOMJAE):
            continue
        name = pattern_name(tg, day_master, month_branch)
        rev_pos = None
        for pos in ("month", "year", "hour"):  # 월간 투간 우선
            if chart_stems.get(pos) == stem:
                rev_pos = pos
                break
        cands.append(GeokCandidate(name, stem, tg, h.type, float(h.weight), rev_pos))
    return cands


def _clamp(x: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, x))


def _tg_counts(pillars: FourPillarsResult) -> Counter[str]:
    """개별 십성 카운트 — 천간(일간 제외) + 지지 본기."""
    c: Counter[str] = Counter()
    for pos in ("year", "month", "hour"):
        p = getattr(pillars, pos)
        if p is not None:
            c[p.stem_ten_god] += 1
    for pos in ("year", "month", "day", "hour"):
        p = getattr(pillars, pos)
        if p is not None:
            c[p.branch_main_ten_god] += 1
    return c


def _group_counts(counts: Counter[str]) -> dict[str, int]:
    g = {k: 0 for k in ("peer", "resource", "output", "wealth", "officer")}
    for tg, n in counts.items():
        grp = _GROUP_OF.get(tg)
        if grp:
            g[grp] += n
    return g


def _geoksin_rooted(pillars: FourPillarsResult, geoksin: Stem) -> bool:
    """격신(월지 정기) 오행이 지지 지장간에 ≥2회 통근."""
    el = STEM_ELEMENT[geoksin]
    cnt = 0
    for pos in ("year", "month", "day", "hour"):
        p = getattr(pillars, pos)
        if p is None:
            continue
        if any(STEM_ELEMENT[Stem(h.stem)] == el for h in p.hidden_stems):
            cnt += 1
    return cnt >= 2


# ── 월지 접촉(충·형·자형·해) — 자리와 구제를 가려 읽는다(2026-12-29 데굴님 결정) ──────────
# 종전에는 월지가 낀 충·형·자형이 하나라도 있으면 자리를 가리지 않고 병으로 세고 구제는 항상
# '없음'이었다(무작위 1,500명식의 38.2%). 아래처럼 나눈다.
#   - 붙은 자리(연지·일지) 충: 병. 충을 푸는 합이 있거나 격신이 투간하고 충 밖에 뿌리가 있으면 구제.
#   - 붙은 자리 형: 병(충보다 약한 감점). 구제 기준은 충과 같다.
#   - 떨어진 자리(시지) 충 = 요충(遙沖): 병으로 세지 않는다. 운에서 시지와 같은 글자가 올 때
#     드러난다(luck_structure_flags.month_remote_clash).
#   - 붙은 자리 자형: 격의 기틀은 그대로이나 같은 글자가 겹쳐 탁해진다 — 병이 아니라 청탁 요소.
#     자형 글자가 합으로 묶이거나 그 오행이 천간으로 나와 다음 오행으로 흘러가면 풀린 것으로 본다.
#   - 붙은 자리 해: 격을 무너뜨리지는 않고 힘이 새는 약한 요인(격신 점수 소폭 감점). 중기·여기로
#     잡은 격이면 청탁도 탁으로 본다. 충을 푸는 합에 제3의 글자가 해를 걸면 그 합은 구제가 아니다.
#   - 떨어진 자리의 형·자형: 참고 표지. 떨어진 자리의 해와 파는 싣지 않는다.
# 감점 크기(충 50·형 30·해 10, 구제 시 절반)는 문헌에 수치가 없어 '충 > 형 > 파·해' 순서만
# 지킨 설계값이다.
_ADJACENT_TO_MONTH = frozenset({"year", "day"})
_BRANCH_POS_KO = {"year": "연지", "day": "일지", "hour": "시지"}
_MONTH_CONTACT_TYPES = ("clash", "punishment", "self_punishment", "harm")
#: 충·형을 푸는 합(완성된 삼합·방합과 육합). 반합은 충을 푸는 합으로 세지 않는다.
_DISSOLVING_COMBINATIONS = ("six_combination", "three_harmony", "directional")
#: 자형의 겹침을 푸는 합 — 반합 포함(午午 자형에 寅·未).
_SELF_PUNISH_RELEASING = ("six_combination", "half_harmony", "three_harmony", "directional")
_F1_CLASH = 50.0
_F1_PUNISH = 30.0
_F1_HARM = 10.0


@dataclass(frozen=True)
class MonthDamage:
    """월지 접촉 판정 — 병 1건(붙은 충 또는 형) + 약한 요인 + 참고 표지."""

    kind: str | None = None  # 'clash' | 'punishment' | None(붙은 자리의 병 없음)
    evidence: str = ""
    rescued: bool = False
    rescue_evidence: str = ""
    harm_adjacent: bool = False  # 붙은 자리 해
    self_punish_unresolved: bool = False  # 붙은 자리 자형이 풀리지 않음
    minor: tuple[dict, ...] = ()  # 약한 요인(병 개수에 넣지 않음)
    notes: tuple[dict, ...] = ()  # 참고 표지(점수 무관)


def _branch_at(pillars: FourPillarsResult, pos: str) -> str:
    p = getattr(pillars, pos, None)
    return str(p.branch) if p is not None else ""


def _spots(pillars: FourPillarsResult, positions: list[str]) -> str:
    """월지 쪽을 뺀 상대 자리 표기 — '일지 巳'."""
    return "·".join(
        f"{_BRANCH_POS_KO.get(pos, pos)} {_branch_at(pillars, pos)}"
        for pos in positions if pos != "month"
    )


def _is_adjacent(positions: list[str]) -> bool:
    return bool(_ADJACENT_TO_MONTH & set(positions))


def _month_clashed(structure: StructureAnalysis) -> bool:
    """월지가 붙은 자리(연지·일지)와 충하는가. 떨어진 자리(시지)의 요충은 세지 않는다."""
    return any(
        "month" in i.positions and i.relation_type == "clash" and _is_adjacent(i.positions)
        for i in structure.interactions
    )


def _dissolving_combination(
    pillars: FourPillarsResult, structure: StructureAnalysis, damaged: set[str],
) -> tuple[str, str]:
    """충·형 자리(damaged)를 묶는 합 — (합 표기, 방해 표기). 둘 다 없으면 빈 문자열.

    합은 충·형 당사자 밖의 자리를 하나 이상 포함해야 한다(巳申처럼 형이면서 합인 같은 쌍은
    제외). 육합은 化神이 월령에서 囚·死면 충을 붙잡을 힘이 없다고 본다(운 쪽 탐합망충과 같은
    기준, HAP_INTERACTION_SPEC D-1). 합의 구성 자리에 당사자 밖 글자가 해를 걸면 그 합은
    구제로 세지 않는다 — 충 당사자가 거는 해는 같은 충을 달리 본 것이라 세지 않는다.
    """
    month_branch = Branch(pillars.month.branch)
    blocked = ""
    for i in structure.interactions:
        if i.relation_type not in _DISSOLVING_COMBINATIONS:
            continue
        hap_pos = set(i.positions)
        if not (hap_pos & damaged) or hap_pos <= damaged:
            continue
        label = "".join(_branch_at(pillars, pos) for pos in i.positions) + "合"
        if i.relation_type == "six_combination" and i.transform_element:
            if season_state(Element(i.transform_element), month_branch) in ("qiu", "si"):
                continue
        harm = next(
            (
                h for h in structure.interactions
                if h.relation_type == "harm" and set(h.positions) & hap_pos
                and not (set(h.positions) - hap_pos) <= damaged
                and (set(h.positions) - hap_pos)
            ),
            None,
        )
        if harm is not None:
            harm_txt = "".join(_branch_at(pillars, pos) for pos in harm.positions)
            blocked = blocked or f"{label}이 해({harm_txt})로 방해받음"
            continue
        return label, ""
    return "", blocked


def _month_damage_rescue(
    pillars: FourPillarsResult, structure: StructureAnalysis,
    cand: GeokCandidate | None, relations: list[StructuralInteraction],
) -> tuple[bool, str]:
    """붙은 충·형의 구제 — ①당사자를 묶는 합(모든 충·형이 풀려야 함) ②격신 투간 + 충 밖 통근."""
    haps: list[str] = []
    blocked_txt = ""
    for rel in relations:
        label, blocked = _dissolving_combination(pillars, structure, set(rel.positions))
        if not label:
            haps = []
            blocked_txt = blocked_txt or blocked
            break
        haps.append(label)
    if haps:
        return True, f"합으로 풀림({'·'.join(dict.fromkeys(haps))})"
    if cand is not None and cand.revealed:
        damaged = set().union(*(set(rel.positions) for rel in relations))
        el = STEM_ELEMENT[cand.stem]
        for pos in ("year", "day", "hour"):
            p = getattr(pillars, pos, None)
            if p is None or pos in damaged:
                continue
            if any(STEM_ELEMENT[Stem(h.stem)] == el for h in p.hidden_stems):
                return True, f"격신 {cand.stem} 투간·통근({p.branch})"
    return False, blocked_txt or "충을 푸는 합·격신 투간 없음"


def _self_punish_released(
    pillars: FourPillarsResult, structure: StructureAnalysis, positions: list[str],
) -> str:
    """붙은 자형이 풀리는 근거 — 합(자형 밖 자리 포함) 또는 천간 설기. 없으면 빈 문자열."""
    pair = set(positions)
    for i in structure.interactions:
        if i.relation_type in _SELF_PUNISH_RELEASING and set(i.positions) & pair \
                and not set(i.positions) <= pair:
            return "".join(_branch_at(pillars, pos) for pos in i.positions) + "合으로 풀림"
    el = BRANCH_ELEMENT[Branch(pillars.month.branch)]
    stems = {
        STEM_ELEMENT[Stem(getattr(pillars, pos).stem)]
        for pos in ("year", "month", "day", "hour") if getattr(pillars, pos, None) is not None
    }
    if el in stems and GENERATES[el] in stems:
        return f"천간 {el.value}→{GENERATES[el].value} 흐름으로 풀림"
    return ""


def month_damage(
    pillars: FourPillarsResult, structure: StructureAnalysis, cand: GeokCandidate | None = None,
) -> MonthDamage:
    """월지가 낀 충·형·자형·해를 자리별로 나눠 병·약한 요인·참고 표지로 읽는다.

    Args:
        pillars: 원국.
        structure: 원국 관계 분석(충·형·해·합의 성립은 여기 값이 기준).
        cand: 평가 대상 격 후보. None 이면 투간·통근 구제와 중기·여기 격 판정을 하지 않는다.
    """
    contacts = [
        i for i in structure.interactions
        if "month" in i.positions and i.relation_type in _MONTH_CONTACT_TYPES
    ]
    adj_clash = [i for i in contacts if i.relation_type == "clash" and _is_adjacent(i.positions)]
    adj_punish = [
        i for i in contacts if i.relation_type == "punishment" and _is_adjacent(i.positions)
    ]
    minor: list[dict] = []
    notes: list[dict] = []

    def entry(dtype: str, tier: str, evidence: str, detail: str) -> dict:
        return {"type": dtype, "active": False, "evidence": evidence, "rescued": False,
                "rescue_evidence": detail, "tier": tier}

    kind: str | None = None
    evidence = ""
    rescued, rescue_ev = False, ""
    if adj_clash or adj_punish:
        kind = "clash" if adj_clash else "punishment"
        parts = [f"충({_spots(pillars, i.positions)})" for i in adj_clash]
        parts += [f"형({_spots(pillars, i.positions)})" for i in adj_punish]
        evidence = "월지 " + "·".join(dict.fromkeys(parts))
        rescued, rescue_ev = _month_damage_rescue(
            pillars, structure, cand, [*adj_clash, *adj_punish],
        )

    for i in contacts:
        adjacent = _is_adjacent(i.positions)
        spot = _spots(pillars, i.positions)
        if i.relation_type == "clash" and not adjacent:
            hit = "·".join(_branch_at(pillars, pos) for pos in i.positions if pos != "month")
            notes.append(entry(
                "remote_chung_month_branch", "note", f"월지 요충({spot} — 떨어진 자리)",
                f"운에 {hit} 글자가 올 때 드러날 수 있음",
            ))
        elif i.relation_type == "punishment" and not adjacent:
            notes.append(entry("remote_punish_month_branch", "note",
                               f"월지 형({spot} — 떨어진 자리)", ""))
    harm_adjacent = False
    for i in contacts:
        if i.relation_type == "harm" and _is_adjacent(i.positions):
            harm_adjacent = True
            minor.append(entry(
                "harm_month_branch", "minor", f"월지 해({_spots(pillars, i.positions)})",
                "격의 힘이 새는 약한 요인",
            ))
    self_unresolved = False
    for i in contacts:
        if i.relation_type != "self_punishment":
            continue
        spot = _spots(pillars, i.positions)
        if not _is_adjacent(i.positions):
            notes.append(entry("remote_self_punish_month_branch", "note",
                               f"월지 자형({spot} — 떨어진 자리)", ""))
            continue
        released = _self_punish_released(pillars, structure, list(i.positions))
        if released:
            notes.append(entry("self_punish_month_branch", "note", f"월지 자형({spot})", released))
        else:
            self_unresolved = True
            minor.append(entry(
                "self_punish_month_branch", "minor", f"월지 자형({spot})",
                "격의 기틀은 그대로이나 같은 글자가 겹쳐 탁해짐",
            ))
    return MonthDamage(
        kind=kind, evidence=evidence, rescued=rescued, rescue_evidence=rescue_ev,
        harm_adjacent=harm_adjacent, self_punish_unresolved=self_unresolved,
        minor=tuple(minor), notes=tuple(notes),
    )


def _far_weak_stem_combination(
    interaction: StructuralInteraction, pillars: FourPillarsResult | None,
) -> bool:
    """연간–시간의 떨어져 약해진 천간합인가(`StemHapResolution.far_weakened` 와 같은 기준).

    간격극으로 막힌 합은 여기 들지 않는다 — 그쪽은 이번 교정 범위가 아니라 종전대로 센다.
    """
    if pillars is None or set(interaction.positions) != {"year", "hour"}:
        return False
    _blocked, weakened = natal_stem_pair_gate(pillars, "year", "hour")
    return weakened


def _geoksin_combined_away(structure: StructureAnalysis) -> bool:
    """월지가 합으로 변질(합거 근사) — 월지 멤버가 confirmed 변환에 포함되거나 육합·삼합에 묶임.

    2026-12-29: 종전 문자열 '삼합'·'combine' 은 실제 관계 이름에 없어 육합만 잡혔다 — 완성된
    삼합(three_harmony)으로 바로잡았다. 반합·방합은 종전에도 세지 않았으므로 넣지 않는다.
    2026-12-30(데굴님 승인): 육합은 월지에 붙은 자리(연지·일지)와의 합만 센다 — 월지–시지처럼
    떨어진 육합은 命理約言 支合論 "皆须二字紧贴方取…间以闲字即无力" 에 따라 합거로 보지 않는다
    (월지의 충·형을 붙은 자리만 병으로 세는 것과 같은 기준).
    """
    for t in structure.transformed_candidates:
        if t.confirmed and any("month" in str(m) for m in t.members):
            return True
    return any(
        "month" in i.positions and (
            i.relation_type == "three_harmony"
            or (i.relation_type == "six_combination" and _is_adjacent(i.positions))
        )
        for i in structure.interactions
    )


# ── confidence (0~100, A~E) — 후보별 7요소(위계/투간/통근/상신/파격/청정) ──

def score_candidate(
    pillars: FourPillarsResult, cand: GeokCandidate,
    groups: dict[str, int], has_failures: bool, clean: bool,
) -> tuple[int, list[dict]]:
    """격 후보 신뢰도(0~100). 위계 base + 이 후보의 투간 + 통근 + 상신 + 무파격 + 청정."""
    factors: list[dict] = []
    score = 0

    def add(label: str, got: int, mx: int, note: str) -> None:
        nonlocal score
        score += got
        factors.append({"factor": label, "score": got, "max": mx, "note": note})

    add("월지 위계 격 성립", _STAGE_BASE.get(cand.hidden_type, 0), 30,
        _STAGE_KO.get(cand.hidden_type, "?"))
    rev = 25 if cand.revealed_position == "month" else 15 if cand.revealed else 0
    add("격신 투간", rev, 25, cand.revealed_position or "없음")
    add("격신 통근", 15 if _geoksin_rooted(pillars, cand.stem) else 0, 15, str(cand.stem))
    sangsin = _GEOK_SANGSIN.get(cand.name, [])
    add("상신 존재", 15 if any(groups.get(g, 0) >= 1 for g in sangsin) else 0, 15,
        "·".join(_GROUP_KO[g] for g in sangsin) or "매핑없음")
    add("명확한 파격 없음", 0 if has_failures else 10, 10, "파격" if has_failures else "없음")
    add("청정 구조", 5 if clean else 0, 5, "청" if clean else "혼잡")
    return score, factors


def _confidence_grade(c: int) -> str:
    return "A" if c >= 80 else "B" if c >= 60 else "C" if c >= 40 else "D" if c >= 20 else "E"


# ── 파격 / 구제 ───────────────────────────────────────────────────────────

def _detect_failures(
    counts: Counter[str], groups: dict[str, int], band: str,
    month_clashed: bool, month_void: bool, pattern_name: str | None = None,
    structure: StructureAnalysis | None = None, day_master: Stem | None = None,
    *, month: MonthDamage | None = None, wealth_effective: float | None = None,
    pillars: FourPillarsResult | None = None,
) -> list[dict]:
    """원국의 병(격을 흔드는 요인)과 구제 여부 목록.

    Args:
        pillars: 원국 기둥. 주어지면 정관 합거에서 연간–시간의 떨어진 합을 뺀다(간격극으로 막힌
            합인지 가리려면 사이 천간을 봐야 한다). None 이면 자리를 가리지 않는다.
        month: 월지 접촉 판정(`month_damage`). 주어지면 `month_clashed` 대신 이 값으로 월지의 병·
            약한 요인·참고 표지를 싣는다. None 이면 `month_clashed`(붙은 충 여부)만 본다.
        wealth_effective: 재성의 보정 세력(%). 개수 기준 재다신약이 아니어도 이 값이 30 이상이고
            신약 계열이면 재다신약을 병으로 싣는다(`basis='force'`). 구조 패턴 층의 개수·세력
            2중 판정(2026-10-17)은 그대로다 — 그쪽 어댑터는 basis='force' 항목을 건너뛴다.

    Returns:
        항목 dict 목록. `active=True` 가 병, `active=False` 는 병으로 세지 않는 항목이다
        (`tier`: 'minor' 약한 요인 / 'note' 참고 표지).
    """
    total = sum(groups.values()) or 1
    weak = band in _WEAK
    out: list[dict] = []

    def add(
        dtype: str, active: bool, evidence: str, rescued: bool, rescue_ev: str,
        basis: str | None = None,
    ) -> None:
        item = {"type": dtype, "active": active, "evidence": evidence,
                "rescued": rescued, "rescue_evidence": rescue_ev, "tier": "disease"}
        if basis is not None:
            item["basis"] = basis
        out.append(item)

    g = groups
    sg = counts  # 개별

    # 상관견관
    if sg.get("상관", 0) >= 1 and sg.get("정관", 0) >= 1:
        resc = g["resource"] >= 1 or g["wealth"] >= 1
        add("shangguan_attacks_officer", True, "상관+정관",
            resc, "인성/재성 통관" if resc else "통관 없음")
    # 관살혼잡
    if sg.get("편관", 0) >= 1 and sg.get("정관", 0) >= 1:
        resc = sg.get("식신", 0) >= 1 or g["resource"] >= 1
        add("mixed_officer_killing", True, "정관+편관",
            resc, "식신제살/인성화살" if resc else "제·화 없음")
    # 살중신약
    if g["officer"] >= 2 and weak:
        resc = sg.get("식신", 0) >= 1 or g["resource"] >= 1 or g["peer"] >= 2
        add("killing_overwhelms_weak", True, f"관성{g['officer']}+{band}",
            resc, "식신/인성/비겁 보강" if resc else "제·화·부조 없음")
    # 재다신약
    if g["wealth"] / total >= 0.30 and weak:
        resc = g["peer"] >= 2 or g["resource"] >= 1
        add("wealth_overwhelms_weak", True, f"재성{int(g['wealth'] / total * 100)}%+{band}",
            resc, "비겁/인성 보강" if resc else "부조 없음")
    elif wealth_effective is not None and wealth_effective >= 30.0 and weak:
        # 글자 개수로는 30%에 못 미쳐도 지장간·자리·월령을 반영한 세력이 30% 이상인 경우
        # (2026-12-29 데굴님 승인). 구제 기준은 개수 기준과 같다.
        resc = g["peer"] >= 2 or g["resource"] >= 1
        add("wealth_overwhelms_weak", True, f"재성 세력 {int(wealth_effective)}%+{band}",
            resc, "비겁/인성 보강" if resc else "부조 없음", basis="force")
    # 편인도식
    # 정관격에서는 세지 않는다(2026-12-08 데굴님 결정) — 정관격의 식신은 격신 정관을 치는 글자라,
    # 편인이 식신을 누르는 것은 병이 아니라 정관을 지키는 구응이다. 같은 글자 배치를 격에 따라
    # 반대로 읽어야 하므로 격이 정해진 호출(pattern_name)에서만 가른다. 대신 아래 '식신견관'이
    # 식신을 병으로, 인성·재성을 구응으로 잡는다.
    if sg.get("편인", 0) >= 1 and sg.get("식신", 0) >= 1 and pattern_name != "정관격":
        resc = g["wealth"] >= 1
        add("pyeonin_dosik", True, "편인+식신",
            resc, "재성 제인" if resc else "재성 없음")
    # 비겁쟁재
    if g["peer"] / total >= 0.35 and g["wealth"] / total >= 0.10:
        resc = g["officer"] >= 1 or g["output"] >= 1
        add("bigyeob_jaengjae", True,
            f"비겁{int(g['peer'] / total * 100)}%+재성{int(g['wealth'] / total * 100)}%",
            resc, "관성 제겁/식상 화겁" if resc else "관·식 없음")
    # 월지 충·형 — 붙은 자리만 병으로 세고 구제를 따진다(month_damage).
    if month is not None:
        if month.kind is not None:
            add(
                "chung_month_branch" if month.kind == "clash" else "punish_month_branch",
                True, month.evidence, month.rescued, month.rescue_evidence,
            )
    elif month_clashed:
        add("chung_month_branch", True, "월지 충", False, "충을 푸는 합·격신 투간 없음")
    # 월지 공망
    if month_void:
        add("void_month_branch", True, "월지 공망", False, "운 충·합 자극 시 활성")

    # ── 격별 맞춤 위험 (선택 격이 주어질 때만) ──
    # 칠살격 무제: 편관격인데 제살(식신)·화살(인성)·합살(양인) 모두 없음.
    if pattern_name == "편관격" and sg.get("식신", 0) == 0 and g["resource"] == 0 and g["peer"] < 2:
        add("killing_uncontrolled", True, "편관격 제·화·합살 부재",
            False, "식신제살/인성화살/양인합살 필요")
    # 인성과다: 인격인데 인성이 과다(≥40%)로 식상이 막힘.
    if pattern_name in ("정인격", "편인격") and g["resource"] / total >= 0.40:
        resc = g["wealth"] >= 1
        add("resource_overload", True, f"인성{int(g['resource'] / total * 100)}%",
            resc, "재성 제인(설인)" if resc else "재성 없음")
    # 상관 무로: 상관격인데 패인(인성)·생재(재성)가 모두 없어 상관이 방치됨.
    if pattern_name == "상관격" and g["resource"] == 0 and g["wealth"] == 0:
        add("shanggwan_unguided", True, "상관격 패인·생재 부재",
            False, "인성 패인/재성 생재 필요")
    # 정관 합거: 정관격인데 정관(격신)이 천간합으로 묶임 → 격신 변질.
    # 일간이 한쪽인 합(本身之合)은 합거가 아니다 — 음간은 정관이 늘 일간과 합하는 짝이라, 넣으면
    # 정관이 투출한 음간 정관격이 모두 파격으로 잡힌다. hap_modes 의 combine_self 와 같은 기준이다
    # (2026-12-08 데굴님 승인). 비견·식신처럼 일간이 아닌 글자와의 합만 합거로 본다.
    if pattern_name == "정관격" and structure is not None and day_master is not None:
        # 연간–시간 합은 멀리 떨어져 2~3할만 듣는 합이라 합거(병)로 세지 않는다(子平眞詮
        # "隔位太远…其为祸福得十之二三而已", 2026-12-30 데굴님 승인). 월간–시간은 그대로 센다.
        officer_combined = any(
            ten_god(day_master, Stem(m)) == TenGod.JEONGGWAN
            for i in structure.interactions
            if i.relation_type == "stem_combination" and "day" not in i.positions
            and not _far_weak_stem_combination(i, pillars)
            for m in i.members
        )
        if officer_combined:
            resc = sg.get("정관", 0) >= 2  # 쟁합(정관 2개+)이면 합거 완화
            add("officer_combined_away", True, "정관 천간합 합거",
                resc, "쟁합 완화" if resc else "합거 손상")
    # 식신견관: 정관격인데 식신이 격신 정관을 손상(음간은 극, 양간은 합으로 묶음). 구응은
    # 상관견관과 같이 인성(식신 제어)·재성(식신을 설해 관을 생함). 운 쪽 표
    # (luck_geok_break._BREAK_RULES)와 같은 규칙이다. 정관이 이미 다른 글자와 합거로 잡혔으면
    # 같은 손상을 두 번 세지 않는다(2026-12-08 데굴님 결정).
    if (
        pattern_name == "정관격"
        and sg.get("식신", 0) >= 1 and sg.get("정관", 0) >= 1
        and not any(f["type"] == "officer_combined_away" for f in out)
    ):
        resc = g["resource"] >= 1 or g["wealth"] >= 1
        add("shiksin_attacks_officer", True, "식신+정관",
            resc, "인성/재성 통관" if resc else "통관 없음")

    # 병으로 세지 않는 월지 항목(약한 요인·참고 표지) — 목록 끝에 싣는다.
    if month is not None:
        out.extend(dict(item) for item in (*month.minor, *month.notes))
    return out


# ── 성패 score (-100~100) — geokguk_master_v2 success_failure_factors 6요소 ──

# 성패 등급 경계(분위수 기반, 2026-10-07): 완전 성격 ≥p92, 성격 ≥p75, 패격 ≤p15, 심한 혼탁 ≤p3.
# 2026-12-29 재설정(데굴님 승인): 월지 충·형을 자리로 나누고(붙은 자리만 병) 세력 기준 재다신약·
# 해·자형을 넣으면서 점수 분포가 올라가, 같은 분위수로 경계를 다시 잡았다 — 무작위 2,000명식
# p3/p15/p75/p92 = −10.5/−0.5/24.5/36.5(종전 그리드 −15/−5.5/22.5/36.5). 기준 사주 1980-11-22 는
# 8.5(반성반패)로, 종전처럼 경계에 걸리지 않는다.
_SF_COMPLETE = 37.0
_SF_PARTIAL = 24.0
_SF_FAILURE = -0.5
_SF_SEVERE = -10.5

# 일간 감당력(factor 2) band별 raw.
_DM_CAPABILITY = {
    "태신약": -45, "신약": -40, "중화신약": -10,
    "중화": 20, "중화신강": 40, "신강": 50, "태신강": 30,
}


def _success_failure(
    pillars: FourPillarsResult, cand: GeokCandidate, band: str,
    sangsin_groups: list[str], groups: dict[str, int],
    failures: list[dict], structure: StructureAnalysis, clean: bool,
    month: MonthDamage | None = None,
) -> tuple[float, str, str]:
    md = month if month is not None else month_damage(pillars, structure, cand)
    # 1) 격신 성형 (0.20)
    f1 = 20.0  # 월령(격이 월지 기반)
    if _geoksin_rooted(pillars, cand.stem):
        f1 += 40
    if cand.revealed:  # 선택 격신의 투간
        f1 += 30
    # 월지 손상: 붙은 충 > 붙은 형 > 붙은 해. 구제되면 절반만 깎는다(요충·자형은 깎지 않는다).
    if md.kind is not None:
        full = _F1_CLASH if md.kind == "clash" else _F1_PUNISH
        f1 -= full / 2 if md.rescued else full
    if md.harm_adjacent:
        f1 -= _F1_HARM
    if _geoksin_combined_away(structure):
        f1 -= 30
    # 격별 가중: 식신격 도식(편인이 격신 식신을 직접 극)은 격을 직접 깬다 → 추가 감점.
    if cand.name == "식신격" and any(
        f["type"] == "pyeonin_dosik" and f["active"] and not f["rescued"] for f in failures
    ):
        f1 -= 25
    f1 = _clamp(f1, -100, 100)
    # 2) 일간 감당력 (0.20)
    f2 = _DM_CAPABILITY.get(band, 0)
    # 3) 상신 존재 (0.20)
    f3 = 40 if any(groups.get(g, 0) >= 1 for g in sangsin_groups) else -30
    # 4) 파격 없음 (0.20, 역)
    active = [f for f in failures if f["active"]]
    f4 = 50 if not active else -25 * min(len(active), 3)
    # 5) 구제 존재 (0.15)
    f5 = 0.0
    if active:
        rescued = sum(1 for f in active if f["rescued"])
        f5 = rescued / len(active) * 60 - 30
    # 6) 청탁 (0.05) — 붙은 자형이 풀리지 않았거나, 중기·여기로 잡은 격에 붙은 해가 있으면 탁.
    muddied = md.self_punish_unresolved or (md.harm_adjacent and cand.hidden_type != "main")
    f6 = 50 if clean and not muddied else -20

    score = _clamp(
        f1 * 0.20 + f2 * 0.20 + f3 * 0.20 + f4 * 0.20 + f5 * 0.15 + f6 * 0.05, -100, 100
    )
    # 등급 경계(2026-10-07 데굴님 승인, C4): 6요소 가중합이 −10~40 에 몰려 88%가 '반성반패'였다
    # (그리드 2,000명식 p8/p15/p75/p92 = −9.5/−5.5/22.5/36.5). 경계를 분위수로 재설정하고, 패격의
    # 구제 유무는 점수 2단이 아니라 실제 구제 여부(failures.rescued)로 나눈다. 점수식은 불변 —
    # 라벨 분포 교정이지 변별력 개선이 아니다.
    active_f = [f for f in failures if f["active"]]
    rescued_any = any(f["rescued"] for f in active_f)
    if score >= _SF_COMPLETE:
        grade, label = "complete_success", "완전 성격"
    elif score >= _SF_PARTIAL:
        grade, label = "partial_success", "성격이나 약간 혼잡"
    elif score > _SF_FAILURE:
        grade, label = "mixed", "반성반패"
    elif score > _SF_SEVERE and rescued_any:
        grade, label = "failure_with_rescue", "패격이나 구제 있음"
    elif score > _SF_SEVERE:
        grade, label = "clear_failure", "명확한 패격"
    else:
        grade, label = "severe_muddiness", "심한 혼탁"
    return round(score, 1), grade, label


# ── clarity + final_weight ────────────────────────────────────────────────

_CLARITY_MULT = {
    "very_clear": 1.60, "clear_but_mixed": 1.20, "unclear": 0.80,
    "weak_gukguk_priority": 0.60, "special_pattern_uncertain": 1.30,
    "special_pattern_confirmed": 1.30,  # 가중은 uncertain 과 동일(새 가중 구간을 만들지 않음)
}
_CLARITY_POLICY = {
    "very_clear": "격국 중심으로 해석한다.",
    "clear_but_mixed": "격국을 중심으로 보되 억부용신으로 보완한다.",
    "unclear": "격국 단정보다 억부·조후 용신 중심으로 해석한다.",
    "weak_gukguk_priority": "격국은 보조 설명으로만 사용한다.",
    "special_pattern_uncertain": "정격·종격 양쪽 가능성을 함께 비교한다.",
    "special_pattern_confirmed": "종격(특수격)이 주격 — 정격은 병기 참고로만 본다.",
}
_BASE_WEIGHT = 0.25


def _clarity_level(
    confidence: int, sf_score: float, band: str, follow_kind: str | None,
) -> str:
    # 종격 명확도(2026-10-08 데굴님 결정): 독자적 `태신약 ∧ root<8` 판정을 버리고 공통 판정기
    # (follow_check.detect_follow)의 진종/가종/비종과 표현을 일치시킨다. **표시 전용** — 가중은
    # _final_weight 가 따로 정한다(표시와 가중 분리, 데굴님 지시).
    if follow_kind == "real":
        return "special_pattern_confirmed"   # 진종 — 격국도 특수격으로 치환됨
    if follow_kind == "pseudo":
        return "special_pattern_uncertain"   # 가종 — 정격·종격 양쪽 비교
    return _base_clarity_level(confidence, sf_score, band)


def _base_clarity_level(confidence: int, sf_score: float, band: str) -> str:
    """정격 평가 신뢰도·성패만으로 정한 일반 명확도(가중 산정의 기준)."""
    if confidence >= 80 and sf_score >= 40:
        return "very_clear"
    if confidence >= 60 and sf_score >= -10:
        return "clear_but_mixed"
    if confidence >= 40:
        return "unclear"
    if band in _WEAK:
        return "weak_gukguk_priority"
    return "unclear"


def _final_weight(level: str, base_level: str | None = None) -> tuple[float, str]:
    # geokguk_master_v2 final_gukguk_application_formula 해석 구간.
    # 표시와 가중 분리(2026-10-08 데굴님 지시): 가종(uncertain)은 종격 가능성을 **표시만** 하고
    # 가중은 정격 평가(base_level)대로 둔다 — 라벨 변경이 해석 비중을 자동으로 올리지 않는다.
    # 진종(confirmed)은 격국이 특수격으로 치환되므로 옛 종격 의심 가중(1.30)을 그대로 쓴다(기존
    # 8건과 동일).
    mult_level = base_level if (level == "special_pattern_uncertain" and base_level) else level
    raw = _BASE_WEIGHT * _CLARITY_MULT.get(mult_level, 1.0)
    final = round(_clamp(raw, 0.10, 0.60), 3)
    if final >= 0.46:
        interp = "격국 또는 특수격의 핵심 기준으로 사용"
    elif final >= 0.36:
        interp = "격국 중심 해석 가능"
    elif final >= 0.21:
        interp = "격국을 주요 참고 축으로 사용"
    else:
        interp = "격국은 보조 참고"
    return final, interp


# ── 후보 랭킹 / 출력 / 특수격 신호 ────────────────────────────────────────────

def score_all_candidates(
    pillars: FourPillarsResult, cands: list[GeokCandidate],
    force, structure: StructureAnalysis, gongmang_branches: list[str],
) -> list[tuple[GeokCandidate, int, list[dict]]]:
    """후보별 confidence 산출 후 주격 순으로 정렬. force=None이면 위계/투간만.

    순서(2026-12-29 데굴님 결정): ①월지 정기가 투간했으면 정기가 주격 ②그 밖에는 confidence 가
    높은 쪽, 동점이면 투간한 쪽, 그다음 위계(정기 > 중기 > 여기). 정기가 투간하지 않고 중기·여기만
    투간한 명식에서 투간한 글자로 격을 잡는 통설을 따른 것이다.
    """
    if force is not None:
        counts = _tg_counts(pillars)
        groups = _group_counts(counts)
        band = force.strength.band
        month_void = pillars.month.branch in set(gongmang_branches)
        failures = _detect_failures(
            counts, groups, band, _month_clashed(structure), month_void,
            month=month_damage(pillars, structure),
            wealth_effective=_wealth_effective(force, pillars),
        )
        has_failures = any(f["active"] for f in failures)
        total = sum(groups.values()) or 1
        clean = all(v / total < 0.50 for v in groups.values())
    else:
        groups = {k: 0 for k in ("peer", "resource", "output", "wealth", "officer")}
        has_failures, clean = False, True
    scored = [(c, *score_candidate(pillars, c, groups, has_failures, clean)) for c in cands]
    scored.sort(
        key=lambda t: (t[1], int(t[0].revealed), _STAGE_RANK.get(t[0].hidden_type, 0)),
        reverse=True,
    )
    main_revealed = next(
        (t for t in scored if t[0].hidden_type == "main" and t[0].revealed), None,
    )
    if main_revealed is not None and scored[0] is not main_revealed:
        scored.remove(main_revealed)
        scored.insert(0, main_revealed)
    return scored


def _wealth_effective(force, pillars: FourPillarsResult) -> float | None:
    """재성의 보정 세력(%) — 시주 미상이면 None(구조 패턴 층의 2중 판정과 같은 기준)."""
    if pillars.hour is None:
        return None
    eff = getattr(force.ten_gods, "effective_percent", None) or {}
    return float(
        eff.get(TenGod.JEONGJAE.value, 0.0) + eff.get(TenGod.PYEONJAE.value, 0.0)
    )


def candidate_dict(cand: GeokCandidate, confidence: int, status: str) -> dict:
    """격 후보를 화면/디버그용 dict로 직렬화(이름·출처·위계·투간·신뢰도·상태)."""
    stage = _STAGE_KO.get(cand.hidden_type, "?")
    return {
        "name": cand.name,
        "ten_god": cand.ten_god.value,
        "hidden_stem": str(cand.stem),
        "hidden_type": cand.hidden_type,
        "hidden_stage": stage,
        "hidden_ratio": round(cand.ratio, 3),
        "source": f"월지 {stage} {cand.stem}",
        "revealed": cand.revealed,
        "revealed_position": cand.revealed_position,
        "confidence": confidence,
        "status": status,
    }


# 일행득기(一行得氣) 이름 — 일간 오행이 압도 오행과 같을 때만 쓴다.
_DOMINANT_NAME = {"木": "곡직격", "火": "염상격", "土": "가색격", "金": "종혁격", "水": "윤하격"}
# 인성이 압도해 일간이 그 세력을 따르는 구조의 이름(2026-12-24 데굴님 승인). 일행득기 이름은
# 일간이 그 오행일 때의 이름이라, 癸 일간에 金이 압도한 명식을 '종혁격'이라 부르면 틀린다.
_RESOURCE_DOMINANT_NAME = "종강격"

_FOLLOW_NAME = {"wealth": "종재격", "officer": "종살격", "output": "종아격"}


def special_signal(force, pillars: FourPillarsResult) -> dict | None:
    """특수격 신호(정격과 병행 검토용). 확정 아님 — 화면/용신 보조 가중치.

    우선순위 화기격(진화) → 전왕 → 종격은 **엔진 채택 규칙**(리포 설계 codex_spec 10.6 검사 순서,
    2026-10-08 데굴님 결정)이지 고전의 확정 규칙이 아니다. 진화 성립 조건 자체는 고전(滴天髓
    從化論) 근거. 화기격 가화는 신호를 내지 않는다(격국 치환 보류 — 경고만).
    """
    hwagi = detect_hwagi(pillars)
    if hwagi is not None and hwagi.kind == "real":
        return {
            "name": hwagi.name,
            "type": "transform",
            "confidence": 0.85,
            "reason": (
                f"일간 {''.join(hwagi.pair)}합 化{hwagi.target_element} 진화(眞化) — "
                + "; ".join(hwagi.reasons[1:])
            ),
            "transform_element": hwagi.target_element,
        }
    band = force.strength.band
    fe = force.five_elements
    pct = fe.season_adjusted_element_strength or fe.distribution_environment
    if pct:
        strongest = max(pct, key=lambda e: pct[e])
        maxp = pct[strongest]
        # 이름은 일간 기준으로 가른다(2026-12-24): 일간 오행 = 압도 오행이면 일행득기 이름,
        # 인성이 압도하면 종강격. 문턱(60%·신강 계열)과 신뢰도 식은 그대로다.
        kind = (
            dominant_kind(STEM_ELEMENT[Stem(pillars.day.stem)], Element(strongest))
            if maxp >= 60.0 and band in ("신강", "태신강") else None
        )
        if kind is not None:
            return {
                "name": (
                    _DOMINANT_NAME.get(strongest, "전왕격") if kind == "peer"
                    else _RESOURCE_DOMINANT_NAME
                ),
                "type": "dominant",
                "confidence": round(min((maxp - 50) / 50, 0.95), 3),
                "reason": (
                    f"{strongest} {maxp}% 압도 + {band} → 전왕/일행득기 가능" if kind == "peer"
                    else f"인성 {strongest} {maxp}% 압도 + {band} → 종강(從强) 가능"
                ),
                # 이름과 무관하게 압도 오행을 읽을 수 있게 한다(운의 특수격 역행 판정 등).
                "dominant_element": str(strongest),
                "dominant_kind": kind,
            }
    # 종격(2026-10-08 데굴님 결정): 격국·용신 공통 판정기. 진종 → conf 0.85(override 게이트 0.70
    # 통과, 주격 치환), 가종 → conf 0.5(신호만). 옛 root_score<8·십성 개수 명칭 기준은 폐기(세력
    # 기준 명칭).
    fc = detect_follow(force)
    if fc is not None:
        return {
            "name": fc.name,
            "type": "follow",
            "confidence": fc.confidence,
            "reason": " / ".join(fc.reasons),
            "follow_kind": fc.kind,
        }
    return None


def evaluate_geokguk(
    pillars: FourPillarsResult,
    cand: GeokCandidate,
    force,  # ForceAnalysis (avoid import cycle)
    structure: StructureAnalysis,
    gongmang_branches: list[str],
) -> GeokgukEvaluation:
    """선택 격 후보 기준 전체 평가 — 신뢰도(7요소)·성패(6요소)·파격/구제·명확도·최종가중치."""
    name = cand.name
    counts = _tg_counts(pillars)
    groups = _group_counts(counts)
    month_void = pillars.month.branch in set(gongmang_branches)
    band = force.strength.band

    md = month_damage(pillars, structure, cand)
    failures = _detect_failures(
        counts, groups, band, _month_clashed(structure), month_void,
        cand.name, structure, Stem(pillars.day.stem),
        month=md, wealth_effective=_wealth_effective(force, pillars), pillars=pillars,
    )
    damage_types = [f["type"] for f in failures if f["active"]]
    total_active = len(damage_types)
    total_rescued = sum(1 for f in failures if f["active"] and f["rescued"])
    total = sum(groups.values()) or 1
    clean = all(v / total < 0.50 for v in groups.values())  # 청정(한 그룹 50% 미만)

    confidence, conf_factors = score_candidate(
        pillars, cand, groups, total_active > 0, clean
    )
    grade = _confidence_grade(confidence)

    sangsin_groups = _GEOK_SANGSIN.get(name, [])
    sf_score, sf_grade, sf_label = _success_failure(
        pillars, cand, band, sangsin_groups, groups, failures, structure, clean, md
    )

    _fc = detect_follow(force)
    level = _clarity_level(confidence, sf_score, band, _fc.kind if _fc else None)
    final_weight, fw_interp = _final_weight(
        level, _base_clarity_level(confidence, sf_score, band),
    )

    expr = (
        "격국 무대(직업성·역할)가 매우 선명" if confidence >= 80 else
        "격국 무대가 비교적 선명" if confidence >= 60 else
        "격국 무대가 혼재" if confidence >= 40 else "격국 무대가 흐릿"
    )

    return GeokgukEvaluation(
        confidence_score=confidence,
        pattern_confidence=round(confidence / 100, 3),
        confidence_grade=grade,
        confidence_factors=conf_factors,
        success_failure_score=sf_score,
        success_failure_grade=sf_grade,
        success_failure_label=sf_label,
        damage_types=damage_types,
        failures=failures,
        total_active=total_active,
        total_rescued=total_rescued,
        clarity_level=level,
        clarity_policy=_CLARITY_POLICY.get(level, ""),
        final_weight=final_weight,
        final_weight_interpretation=fw_interp,
        social_expression=expr,
    )
