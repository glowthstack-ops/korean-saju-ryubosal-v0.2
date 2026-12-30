"""두 명식 궁합(宮合) 엔진 — 관계운 상대(궁합) 모드.

확정 신호 세트(2026-06-14 사용자 승인): **일주 상호작용**(일간 천간합 / 일지 육합·충·형·파·해·
복음), **십성 관계**(본인↔상대 일간 십성), **용신 상호보완**(상대 오행이 본인 용·희신을 채우는가
vs 기·구신을 강화하는가). 모두 엔진이 계산한 사실이며 LLM은 서술만 한다(CLAUDE.md 1조).

방향(보완/마찰/중립) 배정과 전반 톤은 reviewed:false 초안 — 전문가 감수 전 가중·판정 미보장
(CLAUDE.md 9·10). 관계 신살 교차(도화·홍염·원진·귀문)는 **보조 신호**로만 더한다(2026-06-14
사용자 확정 — auxiliary=True·direction=NEUTRAL, 보완/마찰 카운트·전반 톤에 미반영, 분위기 정도로만).
"""

from __future__ import annotations

from saju_manse_analysis.sinsal.sinsal_catalog import GWIMUN, HONGYEOM, WONJIN

from saju_shared_types.compatibility import (
    CompatDirection,
    CompatibilityReport,
    CompatSignal,
    CompatSignalKind,
)
from saju_shared_types.constants import (
    BRANCH_BREAKS,
    BRANCH_CLASHES,
    BRANCH_HARMS,
    CONTROLS,
    GENERATES,
    PUNISHMENT_MUTUAL,
    PUNISHMENT_TRIPLES,
    SELF_PUNISHMENT,
    SIX_COMBINATIONS,
    STEM_COMBINATIONS,
    STEM_ELEMENT,
    group_elements,
    ten_god,
)
from saju_shared_types.dohwa import DohwaProfile
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.llm_input import UsefulGods
from saju_shared_types.manse_result import ManseV2Result

from .dohwa import analyze_dohwa
from .relationship_relation_labels import relation_summary_ko

_SLOT_KO = {"year": "연지", "month": "월지", "day": "일지", "hour": "시지"}

# 궁합 신호 종류 → 관계질 라벨 키(P4 설명 문구용, 점수 미개입). 합충형파해·원진만 매핑한다.
_KIND_TO_RELATION: dict[CompatSignalKind, str] = {
    CompatSignalKind.DAY_BRANCH_SIX: "hap",
    CompatSignalKind.DAY_BRANCH_CLASH: "chung",
    CompatSignalKind.DAY_BRANCH_PUNISH: "hyeong",
    CompatSignalKind.DAY_BRANCH_BREAK: "pa",
    CompatSignalKind.DAY_BRANCH_HARM: "hae",
    CompatSignalKind.SINSAL_FRICTION: "wonjin",
}


def _relation_note(kind: CompatSignalKind) -> str:
    """신호 종류에 대응하는 관계질 중립 요약(없으면 빈 문자열) — P4 설명 태그."""
    key = _KIND_TO_RELATION.get(kind)
    return relation_summary_ko(key) if key else ""


# 십성별 관계 작용 방향(reviewed:false). 2026-11-18 데굴님 "새 규칙대로 가자": 식상·관성은 정·편을
# 가르지 않고 오행 단위로 본다 — 내가 생해 주는 쪽(식신·상관)=보완, 나를 극하는 쪽(정관·편관)=
# 마찰(종전: 상관=마찰·정관=보완). 정재·정인=보완, 겁재=마찰, 비견·편재·편인=중립은 그대로.
_TEN_GOD_DIRECTION: dict[str, CompatDirection] = {
    "정관": CompatDirection.FRICTION,
    "정재": CompatDirection.HARMONY,
    "정인": CompatDirection.HARMONY,
    "식신": CompatDirection.HARMONY,
    "편관": CompatDirection.FRICTION,
    "상관": CompatDirection.HARMONY,
    "겁재": CompatDirection.FRICTION,
    "비견": CompatDirection.NEUTRAL,
    "편재": CompatDirection.NEUTRAL,
    "편인": CompatDirection.NEUTRAL,
}

#: 일간 오행 관계 신호가 방향을 싣는 십성 — 그 신호가 켜져 있으면 십성 신호는 사실만 싣고
#: (중립) 같은 생·극 관계를 보완/마찰로 두 번 세지 않는다.
_ELEMENT_AFFINITY_TEN_GODS = frozenset({"식신", "상관", "정관", "편관"})

# 십성군(force_analysis.ten_gods.groups 키) → 한글 의미. 보완 끌림 서술용.
_GROUP_KO: dict[str, str] = {
    "peer": "비겁(경쟁·자립력)",
    "output": "식상(표현·활동력)",
    "wealth": "재성(재물·현실 기반)",
    "officer": "관성(절제·울타리)",
    "resource": "인성(지원·안정)",
}
_OUTPUT_WEALTH = {"output", "wealth"}  # 식재 — 부재 시 상대 보완이 결혼·생활 기반에 보탬(영상 자료)
# 십성군 보완 끌림 임계 — 한쪽이 '약/부재'(<10%)인데 상대가 '뚜렷이 보유'(>=20%)일 때.
_TG_DEFICIT_PCT = 10.0
_TG_STRONG_PCT = 20.0


def _is_punishment(a: Branch, b: Branch) -> bool:
    """두 지지가 형(刑) 관계인지 — 삼형 부분쌍 또는 무례지형(子卯)."""
    if frozenset({a, b}) in PUNISHMENT_MUTUAL:
        return True
    return any({a, b} <= triple for triple in PUNISHMENT_TRIPLES if a != b)


def _day_branch_signal(a: Branch, b: Branch) -> CompatSignal | None:
    """본인·상대 일지 사이의 합충형파해·복음 신호(우선순위: 합>충>형>파>해)."""
    pair = frozenset({a, b})
    elem = SIX_COMBINATIONS.get(pair)
    if elem is not None:
        return CompatSignal(
            kind=CompatSignalKind.DAY_BRANCH_SIX, label="일지 육합",
            detail=f"본인 일지 {a.value} ↔ 상대 일지 {b.value} 육합(化{elem.value})",
            direction=CompatDirection.HARMONY,
        )
    if pair in BRANCH_CLASHES:
        return CompatSignal(
            kind=CompatSignalKind.DAY_BRANCH_CLASH, label="일지 충",
            detail=f"본인 일지 {a.value} ↔ 상대 일지 {b.value} 충(沖)",
            direction=CompatDirection.FRICTION,
        )
    if a == b:
        return CompatSignal(
            kind=CompatSignalKind.DAY_BRANCH_DUPLICATE, label="일지 복음",
            detail=f"본인·상대 일지가 같은 {a.value}(복음) — 닮음과 동시에 자기투영",
            direction=(
                CompatDirection.FRICTION if a in SELF_PUNISHMENT
                else CompatDirection.NEUTRAL
            ),
        )
    if _is_punishment(a, b):
        return CompatSignal(
            kind=CompatSignalKind.DAY_BRANCH_PUNISH, label="일지 형",
            detail=f"본인 일지 {a.value} ↔ 상대 일지 {b.value} 형(刑)",
            direction=CompatDirection.FRICTION,
        )
    if pair in BRANCH_BREAKS:
        return CompatSignal(
            kind=CompatSignalKind.DAY_BRANCH_BREAK, label="일지 파",
            detail=f"본인 일지 {a.value} ↔ 상대 일지 {b.value} 파(破)",
            direction=CompatDirection.FRICTION,
        )
    if pair in BRANCH_HARMS:
        return CompatSignal(
            kind=CompatSignalKind.DAY_BRANCH_HARM, label="일지 해",
            detail=f"본인 일지 {a.value} ↔ 상대 일지 {b.value} 해(害)",
            direction=CompatDirection.FRICTION,
        )
    return None


def _yongsin_signals(
    self_dm: Stem, partner_dm: Stem,
    self_useful: UsefulGods, partner_useful: UsefulGods,
) -> list[CompatSignal]:
    """상대 일간 오행이 본인 용·희신/기·구신에 해당하는지(양방향)."""
    out: list[CompatSignal] = []
    pairs = [
        (partner_dm, self_useful, "상대", "본인"),
        (self_dm, partner_useful, "본인", "상대"),
    ]
    for dm, useful, giver, taker in pairs:
        elem = STEM_ELEMENT[dm].value
        if elem in set(useful.yongsin) | set(useful.heesin):
            out.append(CompatSignal(
                kind=CompatSignalKind.YONGSIN_SUPPORT, label="용신 보완",
                detail=f"{giver} 일간 오행 {elem}이(가) {taker}의 용·희신을 채워줌",
                direction=CompatDirection.HARMONY,
            ))
        elif elem in set(useful.gisin) | set(useful.gusin):
            out.append(CompatSignal(
                kind=CompatSignalKind.YONGSIN_BURDEN, label="기신 강화",
                detail=f"{giver} 일간 오행 {elem}이(가) {taker}의 기·구신을 키움",
                direction=CompatDirection.FRICTION,
            ))
    return out


#: 신약 밴드(7단계 strength band, structure_patterns._WEAK_BANDS 와 동일 — 중화신약 제외).
_WEAK_BANDS = frozenset({"신약", "태신약"})
_RESOURCE_TEN_GODS = frozenset({"정인", "편인"})


def _weak_resource_signals(
    self_result: ManseV2Result, partner_result: ManseV2Result,
    *, self_label: str, partner_label: str,
) -> list[CompatSignal]:
    """신약한 쪽에게 상대 일간이 인성(나를 생하는 일간)인지(양방향, 2026-10-27 데굴님 승인).

    신약할수록 나를 생해 주는 일간의 상대가 기운을 받쳐 준다는 궁합 해석. 성별 조건은 두지 않는다.
    """
    out: list[CompatSignal] = []
    pairs = [
        (self_result, partner_result, self_label, partner_label),
        (partner_result, self_result, partner_label, self_label),
    ]
    for taker, giver, taker_label, giver_label in pairs:
        if taker.pillars is None or giver.pillars is None or taker.force_analysis is None:
            continue
        # 시주 미상으로 신강약 밴드가 후보마다 갈리면(미확정) 신약 전제를 쓰지 않는다
        # (2026-10-27 재검토).
        hu = taker.hour_unknown
        if hu is not None and hu.is_unconfirmed("strength_band"):
            continue
        band = taker.force_analysis.strength.band
        if band not in _WEAK_BANDS:
            continue
        taker_dm = Stem(taker.pillars.day_master)
        giver_dm = Stem(giver.pillars.day_master)
        tg = ten_god(taker_dm, giver_dm).value
        if tg in _RESOURCE_TEN_GODS:
            out.append(CompatSignal(
                kind=CompatSignalKind.WEAK_RESOURCE_PARTNER, label="신약 보완(인성 일간)",
                detail=(
                    f"{taker_label}({band})에게 {giver_label} 일간 {giver_dm.value}이(가) "
                    f"인성({tg}) — 약한 기운을 생해 받쳐 주는 결"
                ),
                direction=CompatDirection.HARMONY,
            ))
    return out


def _output_yongsin_signals(
    self_dm: Stem, partner_dm: Stem,
    self_useful: UsefulGods, partner_useful: UsefulGods,
    *, self_label: str, partner_label: str,
) -> list[CompatSignal]:
    """상대 일간의 식상 오행(상대가 생해 내놓는 기운)이 내 용·희신인지(양방향, 2026-10-27).

    상대 오행이 많다는 사실보다 상대가 내어놓는 기운이 나를 채우는지를 본다. 일간 오행 자체가
    용·희신인 경우는 `_yongsin_signals` 가 따로 잡는다.
    """
    out: list[CompatSignal] = []
    pairs = [
        (partner_dm, self_useful, partner_label, self_label),
        (self_dm, partner_useful, self_label, partner_label),
    ]
    for giver_dm, taker_useful, giver_label, taker_label in pairs:
        output_el = group_elements(STEM_ELEMENT[giver_dm])["output"].value
        if output_el in set(taker_useful.yongsin) | set(taker_useful.heesin):
            out.append(CompatSignal(
                kind=CompatSignalKind.OUTPUT_YONGSIN_SUPPORT, label="식상 오행 용신 보완",
                detail=(
                    f"{giver_label} 일간 {giver_dm.value}의 식상 오행 {output_el}이(가) "
                    f"{taker_label}의 용·희신 — 상대가 내어놓는 기운이 나를 채워 주는 결"
                ),
                direction=CompatDirection.HARMONY,
            ))
    return out


_SEASON_OF = {
    "寅": "봄", "卯": "봄", "辰": "봄", "巳": "여름", "午": "여름", "未": "여름",
    "申": "가을", "酉": "가을", "戌": "가을", "亥": "겨울", "子": "겨울", "丑": "겨울",
}
_ELEMENT_MISSING_PCT = 5.0
_ELEMENT_STRONG_PCT = 20.0


def _element_season_signals(
    self_result: ManseV2Result, partner_result: ManseV2Result,
) -> list[CompatSignal]:
    """결핍 오행 보완·계절(조후) 보완(2026-10-15, 외부 교재 기타절 — '없는 오행을 가진 상대',
    '여름생은 겨울생과'). 설명층 신호 — 점수는 보완 카운트·끌림 가중만.

    2026-12-18: 가을생 × 봄·여름생, 봄생 × 여름생을 한 방향 보완 신호로 더했다(데굴님 결정).
    """
    out: list[CompatSignal] = []
    pairs = [
        (self_result, partner_result, "본인", "상대"),
        (partner_result, self_result, "상대", "본인"),
    ]
    for taker, giver, taker_lb, giver_lb in pairs:
        if taker.force_analysis is None or giver.force_analysis is None:
            continue
        tp = taker.force_analysis.five_elements.effective_percent
        gp = giver.force_analysis.five_elements.effective_percent
        for el in ("木", "火", "土", "金", "水"):
            t_pct, g_pct = float(tp.get(el, 0.0)), float(gp.get(el, 0.0))
            if t_pct < _ELEMENT_MISSING_PCT and g_pct >= _ELEMENT_STRONG_PCT:
                out.append(CompatSignal(
                    kind=CompatSignalKind.ELEMENT_COMPLEMENT, label="결핍 오행 보완",
                    detail=(
                        f"{taker_lb}에게 약한 {el}({t_pct:.0f}%)을 {giver_lb}이(가) "
                        f"강하게({g_pct:.0f}%) 가짐 — 없는 오행을 채워 주는 결"
                    ),
                    direction=CompatDirection.HARMONY,
                ))
    if self_result.pillars is None or partner_result.pillars is None:
        return out
    s_season = _SEASON_OF.get(self_result.pillars.month.branch, "")
    p_season = _SEASON_OF.get(partner_result.pillars.month.branch, "")
    if {s_season, p_season} == {"여름", "겨울"}:
        out.append(CompatSignal(
            kind=CompatSignalKind.SEASON_COMPLEMENT, label="계절(조후) 보완",
            detail=(
                f"본인 {s_season}생 ↔ 상대 {p_season}생 — 한난이 서로를 식히고 덥혀 주는 결(통설)"
            ),
            direction=CompatDirection.HARMONY,
        ))
    elif s_season == p_season and s_season in ("여름", "겨울"):
        out.append(CompatSignal(
            kind=CompatSignalKind.SEASON_COMPLEMENT, label="조후 쏠림",
            detail=f"둘 다 {s_season}생 — 같은 한난에 치우쳐 조후 보완은 약한 편(참고)",
            direction=CompatDirection.NEUTRAL, auxiliary=True,
        ))
    else:
        # 가을생 × 봄·여름생, 봄생 × 여름생(2026-12-18 데굴님 결정 — 배우자 덕 강의의 경험칙을
        # 궁합 신호로). 강의가 한쪽에서만 말한 관계라 누구 쪽에서 본 것인지 밝힌다. 한 쌍에
        # 많아야 1건이다(두 방향이 함께 성립하는 계절 조합이 없다).
        sides = (("본인", s_season, "상대", p_season), ("상대", p_season, "본인", s_season))
        for taker_lb, taker_season, giver_lb, giver_season in sides:
            if taker_season == "가을" and giver_season in ("봄", "여름"):
                why = "서늘한 기운을 타고난 가을생 쪽에 따뜻한 기운을 채워 주는 결"
            elif taker_season == "봄" and giver_season == "여름":
                why = "봄생 쪽의 모자란 부분을 여름생이 돕는 결"
            else:
                continue
            out.append(CompatSignal(
                kind=CompatSignalKind.SEASON_COMPLEMENT, label="계절 보완",
                detail=(
                    f"{taker_lb} {taker_season}생 ↔ {giver_lb} {giver_season}생 — {why}"
                    f"({taker_lb} 쪽에서 본 한 방향 관계, 경험칙)"
                ),
                direction=CompatDirection.HARMONY,
            ))
            break
    return out


def _ten_god_complement_signals(
    self_result: ManseV2Result, partner_result: ManseV2Result,
    *, self_label: str, partner_label: str,
) -> list[CompatSignal]:
    """한쪽에 약한(부재) 십성군을 상대가 뚜렷이 보유하면 '보완 끌림'(양방향, 각 최대 1건).

    영상 자료: "나한테 없는 것·필요한 것을 가진 사람에게 끌린다." 십성군 분포(force_analysis)
    기준으로 taker가 약/부재(<10%)인 군을 giver가 뚜렷이 보유(>=20%)할 때, 격차가 가장 큰 군
    1개만 보완 끌림으로 잡는다(노이즈 억제). 식재(식상·재성) 부재 보완은 결혼·생활 기반 보탬의
    결로 덧붙인다(비단정·경향). direction=HARMONY(보완 카운트 반영).

    Args:
        self_result / partner_result: 두 명식 만세 결과(force_analysis·input_summary 사용).
        self_label / partner_label: 표시용 라벨.

    Returns:
        보완 끌림 CompatSignal 목록(force_analysis 부재 시 빈 목록).
    """
    out: list[CompatSignal] = []
    self_fa = self_result.force_analysis
    partner_fa = partner_result.force_analysis
    if self_fa is None or partner_fa is None:
        return out
    self_g = self_fa.ten_gods.groups
    partner_g = partner_fa.ten_gods.groups
    self_gender = str(self_result.input_summary.get("gender", "unknown"))
    partner_gender = str(partner_result.input_summary.get("gender", "unknown"))
    # (taker_groups, giver_groups, taker_label, giver_label, taker_gender)
    pairs = [
        (self_g, partner_g, self_label, partner_label, self_gender),
        (partner_g, self_g, partner_label, self_label, partner_gender),
    ]
    for taker_g, giver_g, taker, giver, taker_gender in pairs:
        best_key = ""
        best_gap = 0.0
        for key in _GROUP_KO:
            t = float(taker_g.get(key, 0.0))
            v = float(giver_g.get(key, 0.0))
            if t < _TG_DEFICIT_PCT and v >= _TG_STRONG_PCT and (v - t) > best_gap:
                best_gap, best_key = v - t, key
        if not best_key:
            continue
        detail = (
            f"{taker}에게 약한 {_GROUP_KO[best_key]}을(를) {giver}이(가) 뚜렷이 갖춤 "
            "— 없는 것을 채워주는 보완 끌림(경향)"
        )
        if best_key in _OUTPUT_WEALTH:
            nuance = (
                "결혼·생활 기반에 보탬이 되는 결" if taker_gender == "female"
                else "활동·재물에 보탬이 되는 결"
            )
            detail += f" · {nuance}"
        out.append(CompatSignal(
            kind=CompatSignalKind.TEN_GOD_COMPLEMENT, label="보완 끌림",
            detail=detail, direction=CompatDirection.HARMONY,
        ))
    return out


#: 군겁쟁재 구조 패턴 id(`structure_patterns.json`) — 성립 판정은 구조 패턴 엔진 그대로 읽는다.
_CONTESTED_WEALTH_PATTERN_ID = "GUNGEOP_JAENGJAE"
_MALE_GENDERS = ("m", "male")


def _contested_wealth_signals(
    self_result: ManseV2Result, partner_result: ManseV2Result,
    *, self_label: str, partner_label: str,
) -> list[CompatSignal]:
    """남성 명식에 군겁쟁재가 성립하면 주의 표지 1줄(보조·중립 — 카운트·톤·끌림 미반영).

    2026-12-30 외부 단식 풀이 대조: 원문은 "남자 사주가 군겁쟁재면 궁합보다 그것이 먼저"라고
    말한다. 남성 명식에서 재성은 배우자와 돈이라, 재성을 비겁이 다투는 구조가 관계의 부담으로
    이어질 수 있다는 점만 옮긴다 — 관계를 끊으라는 권유는 옮기지 않는다(무작위 1,000명식에서 남성의
    12.4%에 성립한다). 여성 명식은 배우자성이 관성이라 이 표지를 달지 않는다(재물 쪽 주의는 구조
    패턴 줄이 맡는다). 성립 판정은 `ManseV2Result.structure_patterns`(구조 패턴 엔진) 그대로이며
    여기서 다시 판정하지 않는다. 성별을 모르거나 구조 패턴이 없으면 빈 목록.
    """
    out: list[CompatSignal] = []
    for res, label in ((self_result, self_label), (partner_result, partner_label)):
        gender = str((res.input_summary or {}).get("gender", "")).lower()
        if gender not in _MALE_GENDERS:
            continue
        if not any(
            p.pattern_id == _CONTESTED_WEALTH_PATTERN_ID for p in (res.structure_patterns or [])
        ):
            continue
        out.append(CompatSignal(
            kind=CompatSignalKind.CONTESTED_WEALTH_MALE, label="군겁쟁재(남성 명식·주의)",
            detail=(
                f"{label} 명식에 군겁쟁재 성립 — 남성 명식에서 재성은 배우자와 돈인데, 이를 비겁이 "
                "다투는 구조다. 보증·동업·지인 금전 문제와 배우자 몫이 뒤로 밀리는 일이 관계의 "
                "부담이 될 수 있으니 다른 궁합 신호와 따로 먼저 짚을 것(주의형으로 말하고, "
                "헤어지라는 권유·이혼·불화 단정 금지)"
            ),
            direction=CompatDirection.NEUTRAL, auxiliary=True,
        ))
    return out


_PEER_EXCESS_PCT = 35.0
_PEER_EXCESS_VISIBLE = 3


def _peer_excess_signals(
    self_result: ManseV2Result, partner_result: ManseV2Result,
    *, self_label: str, partner_label: str,
) -> list[CompatSignal]:
    """한쪽 비겁 과다(분포 ≥35% 또는 가시 ≥3) → '가족·자기 우선 가능성' 참고 1줄(보조·중립).

    강의(결혼운): 배우자 사주를 볼 때 비겁 과다는 자기 우선 경향이며, 두 사람의 합·보완이 그 성향을
    완화한다. 카운트·톤에 넣지 않고(auxiliary) 이혼·불화 단정 어휘를 쓰지 않는다.
    """
    out: list[CompatSignal] = []
    for res, label in ((self_result, self_label), (partner_result, partner_label)):
        fa = res.force_analysis
        p = res.pillars
        if fa is None or p is None:
            continue
        pct = float(fa.ten_gods.groups.get("peer", 0.0))
        visible = sum(
            1 for pil in (p.year, p.month, p.day, p.hour) if pil is not None
            for tg in (pil.stem_ten_god, pil.branch_main_ten_god) if tg in ("비견", "겁재")
        )
        if pct >= _PEER_EXCESS_PCT or visible >= _PEER_EXCESS_VISIBLE:
            out.append(CompatSignal(
                kind=CompatSignalKind.PEER_EXCESS, label="비겁 과다(참고)",
                detail=(
                    f"{label} 비겁 과다(분포 {pct:.0f}%·가시 {visible}자) — 자기·가족 우선 "
                    "가능성(경향), 두 사람의 합·보완 신호가 이 성향을 완화하는 쪽으로 읽을 것"
                    "(이혼·불화 단정 금지)"
                ),
                direction=CompatDirection.NEUTRAL, auxiliary=True,
            ))
    return out


def _sinsal_cross_signals(
    self_dm: Stem, partner_dm: Stem, a: Branch, b: Branch,
    *,
    self_dohwa: DohwaProfile | None = None,
    partner_dohwa: DohwaProfile | None = None,
    self_label: str = "본인",
    partner_label: str = "상대",
) -> list[CompatSignal]:
    """관계 신살 교차(보조 — 가볍게). 끌림(홍염 교차)·개인 도화·미묘한 거슬림(원진·귀문).

    모두 direction=NEUTRAL·auxiliary=True — 보완/마찰 카운트와 전반 톤에는 반영하지 않는다.
    도화(2026-10-13 정비): 일지가 子午卯酉라는 글자 보유만으로 '서로 끌리는 매력'을 붙이던
    조건을 없앴다. 각자의 원국에 진도화가 성립했을 때만 그 사람의 개인 신호로 적고, 한쪽의
    도화로 두 사람의 상호 끌림을 단정하지 않도록 끌림 점수(SINSAL_CHARM)와 분리한다.
    """
    out: list[CompatSignal] = []
    pair = frozenset({a, b})
    names: list[str] = []
    if pair in WONJIN:
        names.append("원진")
    if pair in GWIMUN:
        names.append("귀문")
    if names:
        out.append(CompatSignal(
            kind=CompatSignalKind.SINSAL_FRICTION, label="·".join(names) + "(보조)",
            detail=f"일지 {a.value}·{b.value} {'·'.join(names)} — 가까울수록 예민해질 수 있는 결",
            direction=CompatDirection.NEUTRAL, auxiliary=True,
        ))
    for label, prof in ((self_label, self_dohwa), (partner_label, partner_dohwa)):
        if prof is None or not prof.established:
            continue
        where = "·".join(f"{_SLOT_KO[e.position]} {e.branch}" for e in prof.established)
        out.append(CompatSignal(
            kind=CompatSignalKind.SINSAL_DOHWA, label=f"{label} 도화 성립(개인·보조)",
            detail=f"{label} 원국 진도화({where}) — {label}이(가) 매력적으로 비치기 쉬운 결이며 "
                   "두 사람의 상호 끌림 판정이 아니다",
            direction=CompatDirection.NEUTRAL, auxiliary=True,
        ))
    charm: list[str] = []
    if HONGYEOM.get(self_dm) == b or HONGYEOM.get(partner_dm) == a:
        charm.append("홍염(매력적으로 비치는 신호)")
    if charm:
        out.append(CompatSignal(
            kind=CompatSignalKind.SINSAL_CHARM, label="끌림 신호(보조)",
            detail=" · ".join(charm), direction=CompatDirection.NEUTRAL, auxiliary=True,
        ))
    return out


def _summary(harmony: int, friction: int) -> str:
    """보완/마찰 카운트 기반 전반 톤(reviewed:false 휴리스틱)."""
    if harmony >= friction + 2:
        return "상호 보완이 우세한 조합 — 서로를 채워주는 신호가 더 많습니다."
    if friction >= harmony + 2:
        return "마찰 요소가 더 두드러지는 조합 — 함께 다듬어갈 노력이 필요합니다."
    return "보완과 마찰이 함께 있는 조합 — 강점은 살리고 마찰점은 대화로 관리할 영역입니다."


# 끌림(자극) 가중 — 충·형·홍염 교차·천간합은 '스파크/매력'을 키운다. 안정(보완/마찰)과 별개 축.
# 개인 도화(SINSAL_DOHWA)는 한 사람의 신호라 두 사람의 끌림 점수에 넣지 않는다(2026-10-13).
# 궁합 자료: "충·살이 많아도 확 끌릴 수 있다"(끌림 ≠ 좋은 궁합). reviewed:false 초안.
_ATTRACTION_WEIGHT: dict[CompatSignalKind, int] = {
    CompatSignalKind.DAY_STEM_COMBINE: 2,   # 천간합 — 강하게 끌어당김(안정도 동반)
    CompatSignalKind.DAY_BRANCH_CLASH: 2,   # 충 — 강한 스파크(불안정)
    CompatSignalKind.DAY_BRANCH_PUNISH: 1,  # 형 — 자극
    CompatSignalKind.DAY_BRANCH_SIX: 1,     # 육합 — 잔잔한 끌림(안정형)
    CompatSignalKind.TEN_GOD_COMPLEMENT: 1,  # 없는 십성 채움 — 보완형 끌림(잔잔)
    CompatSignalKind.DAY_PILLAR_SAME: 1,     # 같은 일주 — 편안한 동질감(2026-11-07)
    CompatSignalKind.ELEMENT_COMPLEMENT: 1,  # 없는 오행 채움 — 보완형 끌림(2026-10-15)
    CompatSignalKind.WEAK_RESOURCE_PARTNER: 1,  # 신약에게 인성 일간 — 받쳐 주는 끌림(2026-10-27)
    CompatSignalKind.OUTPUT_YONGSIN_SUPPORT: 1,  # 상대 식상 오행=내 용·희신(2026-10-27)
    CompatSignalKind.SINSAL_CHARM: 2,       # 홍염 교차 — 매력·끌림(개인 도화 SINSAL_DOHWA는 0)
    CompatSignalKind.SINSAL_FRICTION: 1,    # 원진·귀문 — 애증(끌리며 거슬림)
}


def _attraction_band(score: int) -> str:
    """끌림 점수 → 강/중/약 밴드."""
    if score >= 4:
        return "강"
    if score >= 2:
        return "중"
    return "약"


def _attraction_line(band: str, harmony: int, friction: int) -> str:
    """끌림(자극) vs 안정(보완)을 분리해 LLM에 전달하는 한 줄(끌림≠좋은 궁합)."""
    stable = harmony >= friction + 1
    if band == "강" and not stable:
        return (
            "끌림(스파크)은 강하지만 안정은 약한 조합 — '확 끌림'을 좋은 궁합으로 단정하지 말 것. "
            "강한 끌림은 충·살의 자극일 수 있고, 오래 편안한지는 별개다."
        )
    if band == "강" and stable:
        return "끌림과 안정이 함께 있는 조합 — 자극도 있고 곁에 있을 때 편안함도 있다."
    if band == "약" and stable:
        return "요란한 끌림보다 잔잔한 안정이 우세한 조합 — 오래 함께해도 거슬리지 않는 결."
    return "끌림·안정 모두 중간 — 자극과 편안함이 함께 작용한다."


def analyze_compatibility(
    self_result: ManseV2Result,
    partner_result: ManseV2Result,
    self_useful: UsefulGods,
    partner_useful: UsefulGods,
    *,
    self_label: str = "본인",
    partner_label: str = "상대",
) -> CompatibilityReport | None:
    """원국A↔원국B 궁합 신호(일주·십성·용신)를 계산한다.

    Args:
        self_result: 상담자(본인) 만세 결과.
        partner_result: 상대 만세 결과.
        self_useful / partner_useful: 각자의 용희기구한(BirthChartSummary.useful_gods).
        self_label / partner_label: 표시용 라벨.

    Returns:
        CompatibilityReport. 어느 한쪽 명식(pillars)이 없으면 None.
    """
    if self_result.pillars is None or partner_result.pillars is None:
        return None
    self_dm = Stem(self_result.pillars.day_master)
    partner_dm = Stem(partner_result.pillars.day_master)
    self_branch = Branch(self_result.pillars.day.branch)
    partner_branch = Branch(partner_result.pillars.day.branch)

    signals: list[CompatSignal] = []

    # 1) 일간 천간합.
    stem_elem = STEM_COMBINATIONS.get(frozenset({self_dm, partner_dm}))
    if stem_elem is not None and self_dm != partner_dm:
        signals.append(CompatSignal(
            kind=CompatSignalKind.DAY_STEM_COMBINE, label="일간 천간합",
            detail=f"본인 일간 {self_dm.value} ↔ 상대 일간 "
                   f"{partner_dm.value} 천간합(化{stem_elem.value})",
            direction=CompatDirection.HARMONY,
        ))

    # 2) 일지 상호작용.
    branch_sig = _day_branch_signal(self_branch, partner_branch)
    if branch_sig is not None:
        signals.append(branch_sig)
    # 2b) 일주 전체 동일(2026-11-07 결혼운 강의 — 같은 일주=동질감·편안함, 틀어지면 서로의 급소를
    # 아는 결). 중립 신호·가볍게. 일지 복음 신호와 별개로 천간까지 같을 때만.
    if self_result.pillars.day.ganji == partner_result.pillars.day.ganji:
        signals.append(CompatSignal(
            kind=CompatSignalKind.DAY_PILLAR_SAME, label="일주 동일",
            detail=(
                f"본인·상대 일주가 같은 {self_result.pillars.day.ganji} — 닮아서 편안하고 "
                "동질감이 크지만(친구 같은 결), 틀어질 때는 서로의 급소를 알아 날카로워질 수 "
                "있는 결(가볍게)"
            ),
            direction=CompatDirection.NEUTRAL,
        ))

    # 3) 십성 관계(양방향).
    from . import period_v2_config  # 지역 import — 모듈 로드 순서(테스트 monkeypatch) 유지

    affinity_on = period_v2_config.COMPAT_ELEMENT_AFFINITY_ENABLED

    def tg_direction(name: str) -> CompatDirection:
        # 식상·관성의 방향은 일간 오행 관계 신호(3b)가 싣는다 — 같은 관계를 두 번 세지 않는다.
        if affinity_on and name in _ELEMENT_AFFINITY_TEN_GODS:
            return CompatDirection.NEUTRAL
        return _TEN_GOD_DIRECTION.get(name, CompatDirection.NEUTRAL)

    tg_to_partner = ten_god(self_dm, partner_dm).value
    tg_to_self = ten_god(partner_dm, self_dm).value
    signals.append(CompatSignal(
        kind=CompatSignalKind.TEN_GOD_TO_PARTNER, label="상대의 십성",
        detail=f"{self_label} 일간 기준 {partner_label}은(는) {tg_to_partner}",
        direction=tg_direction(tg_to_partner),
    ))
    signals.append(CompatSignal(
        kind=CompatSignalKind.TEN_GOD_TO_SELF, label="나의 십성",
        detail=f"{partner_label} 일간 기준 {self_label}은(는) {tg_to_self}",
        direction=tg_direction(tg_to_self),
    ))

    # 3b) 일간 오행 관계(2026-11-18 데굴님 제공 규칙) — 내가 생해 주는 오행의 사람은 함께하면
    # 좋은 사람, 나를 극하는 오행의 사람은 함께할 때 운이 깎일 수 있는 사람. 양쪽 시점 모두 본다.
    if affinity_on:
        signals += _element_affinity_signals(
            self_dm, partner_dm, self_label=self_label, partner_label=partner_label,
        )

    # 4) 용신 상호보완.
    signals += _yongsin_signals(self_dm, partner_dm, self_useful, partner_useful)
    # 결핍 오행·계절 보완(2026-10-15, 외부 교재 기타절 궁합 규칙 2종).
    signals += _element_season_signals(self_result, partner_result)
    # 신약 보완(인성 일간)·상대 식상 오행 용신 보완(2026-10-27 데굴님 '끌림 점수에 넣자').
    signals += _weak_resource_signals(
        self_result, partner_result, self_label=self_label, partner_label=partner_label,
    )
    signals += _output_yongsin_signals(
        self_dm, partner_dm, self_useful, partner_useful,
        self_label=self_label, partner_label=partner_label,
    )

    # 4b) 십성군 상호보완(없는 십성을 상대가 채움 — 보완 끌림).
    signals += _ten_god_complement_signals(
        self_result, partner_result,
        self_label=self_label, partner_label=partner_label,
    )

    # 4c) 비겁 과다(2026-10-25 강의 S6 — 보조·중립): 가족·자기 우선 가능성, 합·보완이 성향 완화.
    signals += _peer_excess_signals(
        self_result, partner_result, self_label=self_label, partner_label=partner_label,
    )
    # 4d) 남성 명식의 군겁쟁재(2026-12-30 — 보조·중립 표지): 재성을 비겁이 다투는 구조 주의.
    signals += _contested_wealth_signals(
        self_result, partner_result, self_label=self_label, partner_label=partner_label,
    )

    # 5) 관계 신살 교차(보조 — 카운트·톤 미반영, 가볍게만).
    signals += _sinsal_cross_signals(
        self_dm, partner_dm, self_branch, partner_branch,
        self_dohwa=analyze_dohwa(self_result), partner_dohwa=analyze_dohwa(partner_result),
        self_label=self_label, partner_label=partner_label,
    )

    # 카운트·톤은 본 신호(auxiliary 아님)만 — 보조 신살이 전반 판정을 좌우하지 않게.
    harmony = sum(
        1 for s in signals
        if s.direction is CompatDirection.HARMONY and not s.auxiliary
    )
    friction = sum(
        1 for s in signals
        if s.direction is CompatDirection.FRICTION and not s.auxiliary
    )
    # 끌림(자극) — 보조 신살 포함 전체 신호에서 집계(안정 카운트와 별개 축).
    attraction = sum(_ATTRACTION_WEIGHT.get(s.kind, 0) for s in signals)
    return CompatibilityReport(
        self_label=self_label,
        partner_label=partner_label,
        self_day=self_result.pillars.day.ganji,
        partner_day=partner_result.pillars.day.ganji,
        signals=signals,
        harmony_count=harmony,
        friction_count=friction,
        summary=_summary(harmony, friction),
        attraction_score=attraction,
        attraction_band=_attraction_band(attraction),
    )


def _element_affinity_signals(
    self_dm: Stem, partner_dm: Stem, *, self_label: str, partner_label: str,
) -> list[CompatSignal]:
    """일간 오행 관계 신호 — 한 쌍에 많아야 1건(생·극은 한 방향만 성립).

    보는 사람(나)의 일간이 생해 주는 오행이 상대 일간이면 상대는 '함께하면 좋은 사람'(보완),
    상대 일간이 나의 일간을 극하면 상대는 '함께할 때 운이 깎일 수 있는 사람'(마찰)이다. 본인
    시점과 상대 시점을 각각 본다. 십성 신호(정·편 구분)와 따로 세는 본 신호다 — 식상·관성을
    정·편으로 가르지 않고 오행 단위로 본다(2026-11-18 데굴님 제공 규칙).
    """
    out: list[CompatSignal] = []
    pairs = ((self_dm, partner_dm, self_label, partner_label),
             (partner_dm, self_dm, partner_label, self_label))
    for me, other, me_label, other_label in pairs:
        me_el, other_el = STEM_ELEMENT[me], STEM_ELEMENT[other]
        if GENERATES[me_el] == other_el:
            out.append(CompatSignal(
                kind=CompatSignalKind.ELEMENT_AFFINITY_GOOD, label="일간 오행 관계",
                detail=(
                    f"{me_label} 일간 {me_el.value}이(가) 생해 주는 오행 {other_el.value}이(가) "
                    f"{other_label}의 일간 — {me_label}에게 {other_label}은(는) 함께하면 좋은 "
                    "사람 쪽"
                ),
                direction=CompatDirection.HARMONY,
            ))
        elif CONTROLS[other_el] == me_el:
            out.append(CompatSignal(
                kind=CompatSignalKind.ELEMENT_AFFINITY_DRAIN, label="일간 오행 관계",
                detail=(
                    f"{other_label} 일간 {other_el.value}이(가) {me_label} 일간 "
                    f"{me_el.value}을(를) 극함 — {me_label}에게 {other_label}은(는) "
                    "함께할 때 운이 깎일 수 있는 사람 "
                    "쪽(관계를 끊으라는 뜻이 아니라 어디서 소모되는지 살필 지점)"
                ),
                direction=CompatDirection.FRICTION,
            ))
    return out


#: 궁합 블록에서 보완·마찰 신호보다 먼저 제 블록으로 싣는 주의 표지.
_CAUTION_FIRST_KINDS: frozenset[CompatSignalKind] = frozenset(
    {CompatSignalKind.CONTESTED_WEALTH_MALE}
)
CAUTION_FIRST_HEADER = (
    "[따로 먼저 짚을 구조 — 엔진 판정(보완·마찰 수와 끌림에 넣지 않은 주의 표지, "
    "주의형으로만 말할 것)]"
)


def compatibility_lines(report: CompatibilityReport) -> list[str]:
    """궁합 리포트를 LLM 입력 블록으로 직렬화(방향 태그 포함, 사실만).

    본 신호와 보조 신호(신살 교차)를 구분해 출력 — 보조는 가볍게만 언급하도록 안내한다.
    """
    # 따로 먼저 짚을 구조(2026-12-30) — 보완·마찰 수와 끌림에 들지 않는 주의 표지. '가볍게만
    # 언급'하는 보조 신살 블록에 섞이면 뜻이 반대가 되므로 머리 줄 바로 아래 제 블록으로 싣는다.
    caution = [s for s in report.signals if s.kind in _CAUTION_FIRST_KINDS]
    main = [s for s in report.signals if not s.auxiliary]
    aux = [s for s in report.signals if s.auxiliary and s.kind not in _CAUTION_FIRST_KINDS]
    out = [
        f"[궁합 신호 — 엔진 계산값, {report.self_label} {report.self_day} ↔ "
        f"{report.partner_label} {report.partner_day}]",
        f"안정: 보완 {report.harmony_count} · 마찰 {report.friction_count} · {report.summary}",
        f"끌림(자극) {report.attraction_band} · "
        f"{_attraction_line(report.attraction_band, report.harmony_count, report.friction_count)}",
    ]
    if caution:
        out.append(CAUTION_FIRST_HEADER)
        out += [f"  - {s.label}: {s.detail}" for s in caution]
    for s in main:
        note = _relation_note(s.kind)
        tail = f" — {note}" if note else ""
        out.append(f"  - [{s.direction.value}] {s.label}: {s.detail}{tail}")
    if aux:
        out.append("[참고 — 보조 신살(분위기 정도로 가볍게만 언급, 판정 근거 아님)]")
        for s in aux:
            note = _relation_note(s.kind)
            tail = f" — {note}" if note else ""
            out.append(f"  - {s.label}: {s.detail}{tail}")
    return out
