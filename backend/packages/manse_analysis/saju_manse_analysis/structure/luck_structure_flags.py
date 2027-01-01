"""운(運) 구조 배경 플래그 — 충근·개두·절각·통관 부재·구응 손상·특수격 역행 (A2, 2026-09-18 승인).

전문가 참고 기준 보완 자료의 '지지 기반과 기운의 흐름이 약해지는 구조'·'제어 장치가 망가지는
경우'를 운 유입 관점으로 판정한다. 판정만 하고 가중치는 소비처(event_engine_v2 favorability,
luck_cycles 월 등급)가 적용한다. 점수·사건 종류·순위는 바꾸지 않는다.

적용 범위(데굴님 결정 2026-09-18): 개두·절각의 원국 기둥 적용은 고전(옥조정진경 사례·역학동 고전
고찰)에 근거가 있으나 '적중률이 더 높다'는 실증 자료는 없었다. 그래서 **판정(감쇠·감점)은 적천수
기준인 운 기둥에만** 걸고, 원국 기둥의 개두·절각은 표지(서술)로만 낸다.

판정 조건:
- 개두(蓋頭): 운 기둥의 천간 오행이 지지 오행을 극 — 지지의 작용이 천간 간섭으로 덜 발휘된다.
- 절각(截脚): 운 기둥의 지지 오행이 천간 오행을 극 — 드러난 역할을 기반이 받쳐 주지 못한다.
  두 경우 모두 '억제되는 쪽'이 용·희신이면 불리, 기·구신이면 오히려 유리(필요 없는 기운의 억제)로
  본다 — 참고 기준 "필요한 기운을 억제하는지, 불필요한 기운을 억제하는지에 따라 평가가 달라진다".
- 충근(沖根): 운 지지가 원국 지지를 충하고, 그 원국 지지의 본기 오행이 원국 천간의 뿌리이면 그
  천간의 기반이 흔들린다. 용·희신 천간이면 '기반 손상', 기·구신 천간이면 '흉 정리'.
  "충이 있다고 뿌리가 무조건 뽑히는 것은 아니다" — 그래서 본기(정기)만 보고, 다른 뿌리가 남아
  있으면(같은 오행의 다른 원국 지지 본기) 손상으로 보지 않는다.
  두 가지 제외(2027-01-01, 데굴님 "그래 제안대로 진행해"): ① 土끼리의 충(辰戌·丑未)은 충근으로
  보지 않는다 — 두 지지의 본기가 같은 土라 뿌리가 뽑히지 않고(붕충), 창고가 열려 안의 글자가
  드러나는 쪽이다(창고 층 `storage_gates` 가 맡는다). 강충 방향 규칙(`event_engine_v2`)의 "土끼리는
  붕충이라 제외"와 같은 기준이다. ② '흉 정리'는 충하는 운 지지가 용·희신일 때만 선다 — 기·구신
  글자가 기·구신 뿌리를 치는 것은 정리가 아니라 부딪힘이다(월 등급의 '기신 충거'
  `luck_cycles._branch_dynamics`, 이직과 보수 층 `job_move_gain` 과 같은 기준). 이때 표지 문구
  ('… 뿌리 … 충')는 사실로 남기고 정리 판정만 하지 않는다. '기반 손상' 쪽은 충하는 글자의 역할을
  가리지 않는다(종전대로). 85사례 재생 지표는 전후 같았다(doc/WORKLOG.md 같은 날짜 항목).
- 통관 부재: 운 천간 오행과 일간 오행이 극 관계인데, 둘을 잇는 통관 오행이 원국 표면(천간·지지
  본기)에 없으면 '대립을 중재할 기운 부재'.
- 구응 손상: 運破格(luck_geok_break)에서 구응이 있다고 본 원국 십성 글자를 운 지지가 충하거나 운
  천간이 합거로 묶으면, 그 구응은 작동하지 않는 것으로 본다(→ 소비처가 '경향'을 '파격'으로 격상).
- 원국 구응 묶임(2026-12-08, 서술 표지): 원국 천간에 격의 병(파격 십성)과 약(구응 십성)이 이미
  함께 드러나 있을 때, 운 천간이 천간의 약을 전부 합으로 묶는 경우. 운이 병을 들고 오지 않아도
  원국의 병이 드러나기 쉬운 기간이다. 점수 규칙이 아니다 — 근거 코드와 문구만 남긴다.
- 월지 요충 발동(2026-12-29, 서술 표지): 원국 월지가 떨어진 자리(시지)와만 충하면(요충) 평소에는
  격을 깰 힘이 없다. 운 지지가 시지와 같은 글자로 들어와 월지를 직접 충하는 기간에 그 잠복한 충이
  드러난다. 월지가 이미 붙은 자리(연지·일지)와 충하는 명식은 잠복이 아니라 해당하지 않는다.
- 월지 자형 풀림(2026-12-29, 서술 표지): 원국 월지가 붙은 자리와 자형(辰辰·午午·酉酉·亥亥)이고
  원국에 그 글자를 묶는 합이 없을 때, 운 지지가 그 글자와 육합·반합을 이루면 겹침이 풀리는 기간.
  두 표지 모두 점수 규칙이 아니다 — 근거 코드와 문구만 남긴다.
- 특수격 역행: 원국이 특수격(전왕/종격, override)일 때 그 흐름을 거스르는 오행이 운으로 들어오면
  '성립 조건 파괴 경향'. 전왕격은 전왕 오행을 극하는 운, 종격은 일간을 돕는 운(비겁·인성).
  화기격(化氣格)은 化神 정보가 별도 경로라 이번 범위에서 제외한다.
"""

from __future__ import annotations

from dataclasses import dataclass

from saju_shared_types.constants import (
    BRANCH_CLASHES,
    BRANCH_ELEMENT,
    CONTROLS,
    GENERATES,
    SELF_PUNISHMENT,
    SIX_COMBINATIONS,
    STEM_ELEMENT,
    THREE_HARMONY,
    main_hidden_stem,
    ten_god,
)
from saju_shared_types.enums import Branch, Element, Stem
from saju_shared_types.pillars import FourPillarsResult

from ..relations.hap_modes import resolve_stem_hap
from .luck_geok_break import LuckGeokBreak, break_rules_for, geok_break

_USEFUL = {"용신", "희신"}
_UNFAVORABLE = {"기신", "구신"}
_DOMINANT_ELEMENT = {"곡직격": "木", "염상격": "火", "가색격": "土", "종혁격": "金", "윤하격": "水"}
_POS_KO = {"year": "연주", "month": "월주", "day": "일주", "hour": "시주"}


@dataclass(frozen=True)
class LuckStructureFlags:
    """운 간지 1건의 구조 배경 판정."""

    luck_gaedu: bool = False  # 운 기둥 개두(천간이 지지를 극)
    luck_jeolgak: bool = False  # 운 기둥 절각(지지가 천간을 극)
    suppressed_role: str = ""  # 개두·절각으로 억제되는 쪽의 역할('용신'…), 없으면 빈 값
    natal_gaedu_jeolgak: tuple[str, ...] = ()  # 원국 기둥 표지('월주 개두' 등) — 서술 전용
    chunggeun: tuple[str, ...] = ()  # 충근 표지('丁(희신) 뿌리 亥 충' 등)
    chunggeun_useful: bool = False  # 용·희신 천간의 뿌리가 충 → 기반 손상
    # 용·희신 운 지지가 기·구신 천간의 뿌리를 충 → 흉 정리(길)
    chunggeun_unfavorable: bool = False
    tonggwan_absent: str = ""  # '運木↔일간土 통관 火 부재'
    rescue_damaged: tuple[str, ...] = ()  # 구응이 손상된 運破格 구조 이름('비겁쟁재' 등)
    # 원국에 병·약이 함께 드러나 있는데 운 천간이 천간의 약(구응)을 합으로 묶는 구조 이름 —
    # **서술 표지 전용**(2026-12-08 데굴님 결정). 점수·감점·위험 증폭에 쓰는 rescue_damaged 와
    # 섞지 않는다(실사건 대조 표본이 대상 2명뿐이라 점수 규칙으로 올리지 않았다).
    natal_rescue_bound: tuple[str, ...] = ()
    # 원국 월지의 요충(시지와의 떨어진 충)이 운에서 드러남 — '亥巳'(월지·운 지지). 서술 표지 전용.
    month_remote_clash: str = ""
    # 원국 월지의 붙은 자형이 운의 합으로 풀림 — '亥寅'(자형 글자·운 지지). 서술 표지 전용.
    month_self_punish_released: str = ""
    special_breach: str = ""  # '종재격 역행(비겁 土 유입)'
    notes: tuple[str, ...] = ()

    @property
    def any(self) -> bool:
        """판정이 하나라도 있으면 True."""
        return bool(
            self.luck_gaedu or self.luck_jeolgak or self.chunggeun or self.tonggwan_absent
            or self.rescue_damaged or self.special_breach or self.natal_gaedu_jeolgak
            or self.natal_rescue_bound or self.month_remote_clash
            or self.month_self_punish_released
        )


def _pillar_gaedu_jeolgak(stem: str, branch: str) -> tuple[bool, bool]:
    """(개두, 절각) — 한 기둥의 천간·지지 오행 극 관계."""
    se = STEM_ELEMENT[Stem(stem)]
    be = BRANCH_ELEMENT[Branch(branch)]
    return CONTROLS[se] == be, CONTROLS[be] == se


def _natal_surface_elements(pillars: FourPillarsResult) -> set[str]:
    out: set[str] = set()
    for pil in (pillars.year, pillars.month, pillars.day, pillars.hour):
        if pil is None:
            continue
        out.add(str(STEM_ELEMENT[Stem(pil.stem)]))
        out.add(str(BRANCH_ELEMENT[Branch(pil.branch)]))
    return out


def _mediator(x: Element, y: Element) -> Element | None:
    """x가 y를 극할 때 x生m生y인 통관 오행 m(없으면 None)."""
    for m in Element:
        if GENERATES[x] == m and GENERATES[m] == y:
            return m
    return None


def _binds(a: Branch, b: Branch) -> bool:
    """두 지지가 육합 또는 반합(삼합의 왕지를 낀 두 글자)인가."""
    pair = frozenset({a, b})
    if pair in SIX_COMBINATIONS:
        return True
    return any(pair <= members and royal in pair for members, _el, royal in THREE_HARMONY)


def _month_remote_clash(pillars: FourPillarsResult, lb: Branch) -> str:
    """원국 월지의 요충(시지와만 충)이 운 지지로 드러나는가 — '월지·운 지지' 또는 빈 문자열."""
    if pillars.hour is None:
        return ""
    mb, hb = Branch(pillars.month.branch), Branch(pillars.hour.branch)
    if lb != hb or frozenset({mb, hb}) not in BRANCH_CLASHES:
        return ""
    adjacent = [Branch(p.branch) for p in (pillars.year, pillars.day) if p is not None]
    if any(frozenset({mb, b}) in BRANCH_CLASHES for b in adjacent):
        return ""  # 이미 붙은 자리와 충 — 잠복한 충이 아니다
    return f"{mb.value}{lb.value}"


def _month_self_punish_released(pillars: FourPillarsResult, lb: Branch) -> str:
    """원국 월지의 붙은 자형이 운 지지의 합으로 풀리는가 — '자형 글자·운 지지' 또는 빈 문자열."""
    mb = Branch(pillars.month.branch)
    if mb not in SELF_PUNISHMENT:
        return ""
    adjacent = [Branch(p.branch) for p in (pillars.year, pillars.day) if p is not None]
    if mb not in adjacent or not _binds(mb, lb):
        return ""
    natal = [
        Branch(p.branch)
        for p in (pillars.year, pillars.month, pillars.day, pillars.hour) if p is not None
    ]
    if any(b != mb and _binds(mb, b) for b in natal):
        return ""  # 원국에서 이미 합으로 풀려 있다
    return f"{mb.value}{lb.value}"


def resolve_luck_structure_flags(
    pillars: FourPillarsResult,
    favorability: dict[str, str],
    *,
    luck_stem: str,
    luck_branch: str,
    geok_name: str | None = None,
    luck_ten_gods: tuple[str, str] | None = None,
    special_pattern: dict | None = None,
) -> LuckStructureFlags:
    """운 간지 1건의 구조 배경 판정(순수 함수).

    Args:
        pillars: 원국.
        favorability: 오행(한자) → 역할.
        luck_stem / luck_branch: 운 천간·지지(한자).
        geok_name: 원국 주격 이름(구응 손상 판정용, None이면 생략).
        luck_ten_gods: 운 천간·지지(본기) 십성(구응 손상 판정용).
        special_pattern: GeokgukResult.special_pattern(특수격 역행 판정용).
    """
    if pillars.month is None or pillars.day is None:
        return LuckStructureFlags()
    try:
        ls, lb = Stem(luck_stem), Branch(luck_branch)
    except ValueError:
        return LuckStructureFlags()
    dm = Stem(pillars.day_master)
    dm_el = STEM_ELEMENT[dm]
    notes: list[str] = []

    # ── 개두·절각(운 기둥 판정 + 원국 기둥 표지) ──────────────────────────
    gaedu, jeolgak = _pillar_gaedu_jeolgak(luck_stem, luck_branch)
    suppressed = ""
    if gaedu:
        suppressed = favorability.get(str(BRANCH_ELEMENT[lb]), "")
        role_txt = suppressed or "역할 미상"
        notes.append(f"운 기둥 개두({luck_stem}이 {luck_branch}을 극) — 지지 작용 억제({role_txt})")
    elif jeolgak:
        suppressed = favorability.get(str(STEM_ELEMENT[ls]), "")
        role_txt = suppressed or "역할 미상"
        notes.append(f"운 기둥 절각({luck_branch}이 {luck_stem}을 극) — 천간 작용 억제({role_txt})")
    natal_marks: list[str] = []
    pillar_items = (
        ("year", pillars.year), ("month", pillars.month),
        ("day", pillars.day), ("hour", pillars.hour),
    )
    for pos, pil in pillar_items:
        if pil is None:
            continue
        g, j = _pillar_gaedu_jeolgak(pil.stem, pil.branch)
        if g:
            natal_marks.append(f"{_POS_KO[pos]} 개두")
        elif j:
            natal_marks.append(f"{_POS_KO[pos]} 절각")

    # ── 충근 ──────────────────────────────────────────────────────────────
    chung_marks: list[str] = []
    ch_useful = ch_unfav = False
    striker_role = favorability.get(str(BRANCH_ELEMENT[lb]), "")
    natal_pillars = [p for _pos, p in pillar_items if p is not None]
    for hit in natal_pillars:
        nb = Branch(hit.branch)
        if frozenset({lb, nb}) not in BRANCH_CLASHES:
            continue
        # 土끼리의 충(辰戌·丑未) — 본기가 같은 오행이라 뿌리가 뽑히는 충이 아니다(붕충).
        if BRANCH_ELEMENT[lb] == BRANCH_ELEMENT[nb]:
            continue
        root_el = STEM_ELEMENT[main_hidden_stem(nb)]
        # 같은 오행의 다른 뿌리(본기)가 남아 있으면 '뿌리가 뽑힌 것'이 아니다.
        other_roots = [
            p for p in natal_pillars
            if p is not hit and STEM_ELEMENT[main_hidden_stem(Branch(p.branch))] == root_el
        ]
        if other_roots:
            continue
        for _pos, pil in (("year", pillars.year), ("month", pillars.month), ("hour", pillars.hour)):
            if pil is None or STEM_ELEMENT[Stem(pil.stem)] != root_el:
                continue
            role = favorability.get(str(root_el), "")
            chung_marks.append(f"{pil.stem}({role or '역할 미상'}) 뿌리 {nb} 충")
            if role in _USEFUL:
                ch_useful = True
            elif role in _UNFAVORABLE and striker_role in _USEFUL:
                # '흉 정리'는 충하는 운 글자가 용·희신일 때만 — 그 밖에는 표지(사실)만 남긴다.
                ch_unfav = True
    if chung_marks:
        notes.append("충근 — " + " · ".join(chung_marks))

    # ── 통관 부재 ─────────────────────────────────────────────────────────
    tonggwan = ""
    luck_el = STEM_ELEMENT[ls]
    if luck_el != dm_el:
        pair = None
        if CONTROLS[luck_el] == dm_el:
            pair = (luck_el, dm_el)
        elif CONTROLS[dm_el] == luck_el:
            pair = (dm_el, luck_el)
        if pair is not None:
            med = _mediator(*pair)
            if med is not None and str(med) not in _natal_surface_elements(pillars):
                tonggwan = f"運{luck_el}↔일간{dm_el} 통관 {med} 부재"
                notes.append(f"통관 부재 — {tonggwan}(대립을 중재할 기운이 원국 표면에 없음)")

    # ── 구응 손상 ─────────────────────────────────────────────────────────
    damaged: list[str] = []
    if geok_name and luck_ten_gods:
        natal_tg: list[tuple[str, str, str]] = []  # (십성, 글자, 종류 stem|branch)
        for pos, pil in pillar_items:
            if pil is None:
                continue
            if pos != "day":
                natal_tg.append((str(ten_god(dm, Stem(pil.stem))), pil.stem, "stem"))
            hidden = main_hidden_stem(Branch(pil.branch))
            natal_tg.append((str(ten_god(dm, hidden)), pil.branch, "branch"))
        bound_stems: set[str] = set()
        try:
            for r in resolve_stem_hap(pillars, favorability, luck_stems=[luck_stem]):
                if r.luck_origin and r.hap_mode == "bind" and r.direction == "away":
                    bound_stems.update(a.stem for a in r.affected if a.stem != luck_stem)
        except (KeyError, ValueError):
            pass
        clashed = {
            p.branch for p in natal_pillars if frozenset({lb, Branch(p.branch)}) in BRANCH_CLASHES
        }
        b: LuckGeokBreak
        for b in geok_break(geok_name, list(luck_ten_gods), [t for t, _, _ in natal_tg]):
            if not b.rescued:
                continue
            rescuers = set(b.rescue_evidence.split("·"))
            alive = [
                (tg, ch, kind) for tg, ch, kind in natal_tg
                if tg in rescuers and not (
                    (kind == "stem" and ch in bound_stems) or (kind == "branch" and ch in clashed)
                )
            ]
            if not alive:
                damaged.append(b.pattern)
                notes.append(
                    f"구응 손상 — {b.pattern}의 구응({b.rescue_evidence})이 운 충·합거로 작동 불가"
                )

    # ── 원국 구응 묶임(서술 표지) ─────────────────────────────────────────
    # 위 '구응 손상'은 운이 파격 십성을 들고 올 때만 본다. 여기서는 원국 천간에 병(파격 십성)과
    # 약(구응 십성)이 이미 함께 드러나 있고, 운 천간이 그 천간 구응을 **전부** 합으로 묶는 경우를
    # 표지로만 남긴다 — 예: 정관격에서 식신을 누르던 편인이 운 천간과 합으로 묶이면 식신이 정관을
    # 치기 쉬워진다. 천간 기준이며 지지 본기에 남은 구응은 근거 문구에 함께 적는다.
    rescue_bound: list[str] = []
    if geok_name:
        stem_tg: list[tuple[str, str]] = []  # 원국 천간(일간 제외) (십성, 글자)
        branch_tg: list[tuple[str, str]] = []  # 원국 지지 본기 (십성, 글자)
        for pos, pil in pillar_items:
            if pil is None:
                continue
            if pos != "day":
                stem_tg.append((str(ten_god(dm, Stem(pil.stem))), pil.stem))
            hidden = main_hidden_stem(Branch(pil.branch))
            branch_tg.append((str(ten_god(dm, hidden)), pil.branch))
        luck_bound: set[str] = set()
        try:
            for r in resolve_stem_hap(pillars, favorability, luck_stems=[luck_stem]):
                if r.luck_origin and r.hap_mode == "bind" and r.direction == "away":
                    luck_bound.update(a.stem for a in r.affected if a.stem != luck_stem)
        except (KeyError, ValueError):
            pass
        for break_tgs, rescue_tgs, pattern in break_rules_for(geok_name) if luck_bound else ():
            if pattern in damaged or pattern in rescue_bound:
                continue
            if not any(tg in break_tgs for tg, _ch in stem_tg):
                continue
            stem_rescuers = [(tg, ch) for tg, ch in stem_tg if tg in rescue_tgs]
            if not stem_rescuers or any(ch not in luck_bound for _tg, ch in stem_rescuers):
                continue
            rescue_bound.append(pattern)
            bound_txt = "·".join(dict.fromkeys(f"{ch}({tg})" for tg, ch in stem_rescuers))
            left = "·".join(
                dict.fromkeys(f"{ch}({tg})" for tg, ch in branch_tg if tg in rescue_tgs)
            )
            notes.append(
                f"원국 구응 묶임 — {pattern}을 막던 천간 {bound_txt}이 운 {luck_stem}과 합으로 묶임"
                + (f"(지지 본기 구응 {left} 남음)" if left else "(지지 본기 구응 없음)")
            )

    # ── 월지 요충 발동 · 월지 자형 풀림(서술 표지, 2026-12-29) ─────────────
    remote_clash = _month_remote_clash(pillars, lb)
    if remote_clash:
        notes.append(
            f"월지 요충 발동 — 원국 월지 {pillars.month.branch}와 시지 "
            f"{pillars.hour.branch if pillars.hour else ''}의 떨어진 충이 운 {luck_branch}로 "
            "직접 부딪침(잠복해 있던 월지 충이 드러나는 기간)"
        )
    self_released = _month_self_punish_released(pillars, lb)
    if self_released:
        notes.append(
            f"월지 자형 풀림 — 원국 {pillars.month.branch}{pillars.month.branch} 자형의 한 글자를 "
            f"운 {luck_branch}가 합으로 묶음(겹친 기운이 풀리는 기간)"
        )

    # ── 특수격 역행 ───────────────────────────────────────────────────────
    breach = ""
    if special_pattern and special_pattern.get("override"):
        name = str(special_pattern.get("name", ""))
        kind = str(special_pattern.get("type", ""))
        # 압도 오행은 신호가 직접 싣는 값을 먼저 읽는다(종강격처럼 이름에 오행이 없는 격 —
        # 2026-12-24). 값이 없는 옛 신호는 이름표로 읽는다.
        dom = str(special_pattern.get("dominant_element") or _DOMINANT_ELEMENT.get(name, ""))
        if kind == "dominant" and dom:
            if str(CONTROLS[luck_el]) == dom:
                head = (
                    f"압도하는 인성 {dom}" if special_pattern.get("dominant_kind") == "resource"
                    else f"전왕 {dom}"
                )
                breach = f"{name} 역행({head}을 극하는 {luck_el} 유입)"
        elif kind == "follow":
            if luck_el == dm_el or GENERATES[luck_el] == dm_el:
                breach = f"{name} 역행(일간을 돕는 {luck_el} 유입 — 종(從)의 흐름 이탈)"
        if breach:
            notes.append(f"특수격 성립 조건 파괴 경향 — {breach}")

    return LuckStructureFlags(
        luck_gaedu=gaedu,
        luck_jeolgak=jeolgak,
        suppressed_role=suppressed,
        natal_gaedu_jeolgak=tuple(natal_marks),
        chunggeun=tuple(chung_marks),
        chunggeun_useful=ch_useful,
        chunggeun_unfavorable=ch_unfav,
        tonggwan_absent=tonggwan,
        rescue_damaged=tuple(dict.fromkeys(damaged)),
        natal_rescue_bound=tuple(rescue_bound),
        month_remote_clash=remote_clash,
        month_self_punish_released=self_released,
        special_breach=breach,
        notes=tuple(notes),
    )
