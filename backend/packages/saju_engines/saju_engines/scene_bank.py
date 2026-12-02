"""말맛 사전 — 질문 영역에 맞춰 곁들이는 직설·놀림 한마디(2026-12-01 생활 장면 어휘 층 3차).

데굴님: "사용자들은 다소 직설적이고 원색적인 내용이나 성격적인부분에서 단정지어 놀리는 콘텐츠를
좋아하는 경향이 있어. 그리고 스크립트 내에서도 하나의 주제를 집중 설명하는 것이 아니라 대화
중간중간 불쑥 튀어나오는 경우가 많네." (doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §12)

1·2차 장면 층(`scene_vocab`)은 명식 해석 자료 끝에 고정 순서로 붙고 사람됨을 묻는 질문에서만 쓰였다.
이 모듈은
- 대상별 여러 줄의 직설 장면·놀림·대하는 법·권하는 행동을 **한 사전**
  (`interpretations/scene_bank.json`)에 두고,
- 줄마다 성립 조건(`when`)과 생활 영역(`topics`)을 붙여,
- 질문 영역에 맞는 줄만 골라 '곁들임 한마디' 블록으로 낸다(채팅 말미 블록·리포트 도메인 섹션).
오늘의 운세 일주 카드 한마디·일간 탭 한마디도 같은 사전에서 `daily` 표지가 붙은 놀림 줄을 돌려 쓴다.

원칙
- 서술 전용이다. 점수·판정·간지·날짜·사건 선별에 관여하지 않는다.
- `when` 은 엔진이 이미 판정한 값(일간·지지·십성군 가시 글자 수·강약 등급·신살·공망·원국 관계)과
  글자의 있고 없음만 읽는다. 새 성립 판정을 만들지 않는다.
- 미성년 세션에는 `intimacy` 영역 줄을 내지 않는다(docs/08 G2 보호 규칙).

4차(2026-12-01, 같은 문서 §13): 영역 `eat`(먹는 버릇 — 성향 질문·음식 질문에만, 건강 질문 제외)와
조건 `seat`·`many`(지지의 세 단계)·`season`(월지의 계절)·`lean`(편·정 계열 쏠림)·`anyclash` 를
더했다.
두 사람 사이의 결은 `pair_bank` 가 맡는다.

5차(2026-12-01, 같은 문서 §14 — 전화 상담 대조): 조건 `group:<군>:single`(표면 글자 딱 하나 —
"없으면 고민도 없고, 한 글자 있으면 괴롭다")과 `luck:<군>`(기준일의 대운·세운에 그 십성군이 있음 —
"왜 지금 그 마음이 드는가")을 더했다. `luck:` 은 호출자가 기준일을 넘길 때만 성립한다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import date
from functools import cache
from pathlib import Path

from saju_manse_core.calendar.sexagenary_cycle import year_ganzi
from saju_shared_types.constants import main_hidden_stem, ten_god
from saju_shared_types.enums import Stem
from saju_shared_types.manse_result import ManseV2Result

from . import period_v2_config
from . import scene_vocab as _sv
from .ipchun_boundary import sewoon_year_of_day

_INTERP_DIR = Path(__file__).resolve().parents[3] / "dictionaries" / "interpretations"

#: 생활 영역 태그(전체 규격 — 사전 lint 가 이 집합만 허용한다).
TOPICS: tuple[str, ...] = (
    "self", "money", "work", "love", "family", "rest", "fight", "study", "spend", "talk", "luck",
    "intimacy", "eat",
)
#: 줄 종류 — 직설 장면·놀림·대하는 법·권하는 행동.
KINDS: tuple[str, ...] = ("scene", "tease", "treat", "advice")
_KIND_KO: dict[str, str] = {
    "scene": "직설", "tease": "놀림", "treat": "대하는 법", "advice": "권하는 행동",
}
#: 미성년 세션에 내지 않는 영역.
MINOR_BLOCKED_TOPIC = "intimacy"
#: 곁들임 블록 한 번에 싣는 줄 수 상한 — 놀림 / 그 밖(직설·대하는 법·권하는 행동) / 나란히 보기.
MAX_ASIDE_TEASES = 4
MAX_ASIDE_OTHERS = 4
MAX_ASIDE_CONTRASTS = 1
#: 나란히 보기 한 상황에서 싣는 반응 수 상한 — 이 명식의 반응은 모두 싣고, 견줄 다른 반응으로
#: 채운다(12지지처럼 반응이 많은 상황이 블록을 덮지 않게 한다).
MAX_CONTRAST_REACTIONS = 5
#: 한 대상(같은 when)에서 한 번에 고르는 줄 수 상한 — 한 대상이 블록을 다 차지하지 않게 한다.
MAX_PER_SUBJECT = 2

_STEMS = "甲乙丙丁戊己庚辛壬癸"
_BRANCHES = "子丑寅卯辰巳午未申酉戌亥"
_GROUPS = ("비겁", "식상", "재성", "관성", "인성")
_GODS = ("비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인")
_GROUP_OF: dict[str, str] = {
    "비견": "비겁", "겁재": "비겁", "식신": "식상", "상관": "식상", "편재": "재성",
    "정재": "재성", "편관": "관성", "정관": "관성", "편인": "인성", "정인": "인성",
}
#: 천간충 네 쌍(天干四沖) — 엔진의 용신 작동 판정(`yongsin/candidates._STEM_CLASH_PAIRS`)과 같은 표.
_STEM_CLASH_PAIRS: frozenset[frozenset[str]] = frozenset(
    frozenset(p) for p in ("甲庚", "乙辛", "丙壬", "丁癸")
)
#: 삼합의 왕지 → 나머지 두 글자(생지·묘지).
_TRIAD_OF_WANG: dict[str, tuple[str, str]] = {
    "子": ("申", "辰"), "午": ("寅", "戌"), "卯": ("亥", "未"), "酉": ("巳", "丑"),
}
_COMBINE_TYPES = frozenset({"six_combination", "half_harmony", "three_harmony", "stem_combination"})
#: `hapmany` 기준 — 원국에 성립한 합(육합·반합·삼합·천간합)이 이 수 이상.
HAP_MANY_MIN = 3
#: 지지의 세 단계(2026-12-01 4차) — 일을 벌이는 글자(생지)·가운데서 받는 글자(왕지)·매듭짓는
#: 글자(고지). 형(刑) 판정과 별개로 글자의 있고 없음만 센다.
_PHASE_BRANCHES: dict[str, str] = {"생지": "寅申巳亥", "왕지": "子午卯酉", "고지": "辰戌丑未"}
#: `many:` 기준 — 원국 지지 가운데 같은 단계 글자가 이 수 이상(중복 포함).
PHASE_MANY_MIN = 3
#: 월지 → 태어난 계절.
_SEASON_BRANCHES: dict[str, str] = {
    "봄": "寅卯辰", "여름": "巳午未", "가을": "申酉戌", "겨울": "亥子丑",
}
#: `lean:` 의 두 갈래 — 편 계열(치우친 쪽)·정 계열(반듯한 쪽) 십성.
_LEAN_GODS: dict[str, frozenset[str]] = {
    "편": frozenset({"편인", "편관", "편재", "겁재", "상관"}),
    "정": frozenset({"정인", "정관", "정재", "비견", "식신"}),
}
#: `lean:` 기준 — 일간을 뺀 드러난 십성(천간 3 + 지지 본기 4 = 7개, 시주 미상이면 5개) 가운데 한
#: 갈래가 이 수 이상. 2026-12-01 데굴님 승인 기준(7개 중 5개 · 5개 중 4개).
LEAN_MIN_FULL = 5
LEAN_MIN_NO_HOUR = 4
#: `yinyang:` 기준 — 드러난 글자 가운데 한쪽 음양이 이 비율 이상(8글자면 6개, 시주 미상 6글자면
#: 5개).
YINYANG_LEAN_RATIO = 0.75

#: 기둥 음양 값(한자) → 조건 표기(한글).
_YINYANG_KO: dict[str, str] = {"陰": "음", "陽": "양"}

_ATOM_PATTERNS: tuple[str, ...] = (
    rf"stem:[{_STEMS}]",
    rf"branch:[{_BRANCHES}]",
    rf"ilju:[{_STEMS}][{_BRANCHES}]",
    rf"group:({'|'.join(_GROUPS)}):(excess|absent|single)",
    rf"luck:({'|'.join(_GROUPS)})",
    rf"god:({'|'.join(_GODS)})",
    rf"(daygod|monthgod|hourgod):({'|'.join((*_GROUPS, *_GODS))})",
    r"element:[木火土金水]:(excess|absent)",
    rf"elgroup:[木火土金水]:({'|'.join(_GROUPS)})",
    r"polarity:(양|음)",
    r"side:(weak|strong)",
    r"yinyang:(양|음)",
    r"inout:(yin_yang|yang_yin)",
    rf"(clash|wonjin|gwimun):[{_BRANCHES}]{{2}}",
    r"anyclash",
    r"stemclash",
    r"punish(:인사신|:자묘)?",
    rf"stemhap:[{_STEMS}]{{2}}",
    r"harmony:full",
    r"want:[子午卯酉]",
    r"hapmany",
    r"sinsal:[가-힣]+",
    r"void:(year|month|hour)",
    r"even",
    r"pillarflow(:split)?",
    r"seat:(생지|왕지|고지)",
    r"many:(생지|왕지|고지)",
    r"season:(봄|여름|가을|겨울)",
    r"lean:(편|정)",
)
#: `when` 문법 — 조건 낱개를 '+' 로 이으면 모두 성립해야 한다. 말맛 사전과 나란히 보기가 같이 쓴다.
WHEN_RE = re.compile(rf"^({'|'.join(_ATOM_PATTERNS)})(\+({'|'.join(_ATOM_PATTERNS)}))*$")


@dataclass(frozen=True)
class ChartFacts:
    """`when` 판정에 쓰는 명식 사실 — 엔진 판정 값과 글자의 있고 없음만 담는다."""

    day_stem: str
    ilju: str
    branches: tuple[str, ...]  # 연·월·일·시 지지(시주 미상이면 3개)
    day_branch: str
    month_branch: str
    hour_known: bool
    polarity: str
    side: str | None
    day_element: str
    counts: dict[str, int]  # 십성군 가시 글자 수
    visible: tuple[tuple[str, str], ...]  # (자리, 십성)
    day_god: str
    month_god: str
    hour_gods: tuple[str, ...]
    excess_elements: frozenset[str]
    absent_elements: frozenset[str]
    sinsal: frozenset[str]
    void: frozenset[str]
    clash_pairs: frozenset[frozenset[str]]
    stem_clash: bool
    punish_sets: tuple[frozenset[str], ...]
    full_harmony: bool
    combine_count: int
    yinyang_lean: str | None
    inout: str | None
    even: bool
    lean: str | None = None  # 편 계열·정 계열 쏠림('편'/'정')
    #: 원국 천간합(엔진 판정 `stem_combination`)의 두 글자 묶음 — `stemhap:<두 글자>` 조건의 사실.
    stem_combines: frozenset[frozenset[str]] = frozenset()
    #: 기준일의 대운·세운(천간·지지 본기)에 든 십성군 — 호출자가 기준일을 넘기지 않으면 빈 집합.
    luck_groups: frozenset[str] = frozenset()


def current_luck_groups(result: ManseV2Result | None, today: date | None) -> frozenset[str]:
    """기준일의 대운·세운에 든 십성군(천간 + 지지 본기) — `luck:<군>` 조건의 사실.

    대운은 `daewoon_table` 에서 기준일이 드는 줄의 십성(엔진 값)을 읽고, 세운은 입춘 기준 연도
    (`sewoon_year_of_day`)의 간지를 달력 계산으로 얻어 일간 기준 십성으로 옮긴다. 월운·일운은 보지
    않는다 — 고민이 드는 까닭을 말하는 층이라 10년·1년의 판만 본다.

    Args:
        result: 만세력 계산 결과(원국이 없으면 빈 집합).
        today: 기준일(없으면 빈 집합 — `luck:` 조건은 성립하지 않는다).
    """
    if result is None or today is None or result.pillars is None:
        return frozenset()
    gods: list[str] = []
    if result.luck_cycles is not None:
        for d in result.luck_cycles.daewoon_table:
            if d.approx_start_date <= today < d.approx_end_date:
                gods += [d.stem_ten_god, d.branch_ten_god]
                break
    try:
        day_master = Stem(result.pillars.day.stem)
        stem, branch = year_ganzi(sewoon_year_of_day(today))
        gods.append(_luck_ten_god(day_master, stem))
        gods.append(_luck_ten_god(day_master, main_hidden_stem(branch)))
    except (ValueError, KeyError):  # 달력·글자 변환 실패 — 세운 없이 대운만 본다
        pass
    return frozenset(g for g in (_GROUP_OF.get(str(x)) for x in gods) if g)


def _luck_ten_god(day_master: Stem, target: Stem) -> str:
    """일간 기준 십성 이름 — 같은 글자는 비견."""
    return "비견" if day_master == target else str(ten_god(day_master, target).value)


def chart_facts(
    result: ManseV2Result, *, luck_groups: frozenset[str] = frozenset(),
) -> ChartFacts | None:
    """명식에서 `when` 판정용 사실을 모은다 — 원국이 없으면 None.

    Args:
        result: 만세력 계산 결과.
        luck_groups: 기준일의 대운·세운에 든 십성군(`current_luck_groups`) — 넘기지 않으면
            `luck:` 조건은 모두 불성립이다.
    """
    from .love_type import group_visible_counts  # 지역 import — 순환 의존 회피

    pillars = result.pillars
    if pillars is None:
        return None
    pils = [
        (name, getattr(pillars, name, None)) for name in ("year", "month", "day", "hour")
    ]
    present = [(name, p) for name, p in pils if p is not None]
    hour = pillars.hour
    excess, absent = _sv._element_states(result)
    interactions = (
        list(result.structure_analysis.interactions) if result.structure_analysis else []
    )
    stems = [p.stem for _n, p in present]
    stem_clash = any(
        frozenset({a, b}) in _STEM_CLASH_PAIRS for a, b in zip(stems, stems[1:], strict=False)
    )
    # 기둥의 음양 값은 한자('陰'·'陽')로 온다 — 조건 표기('음'·'양')로 옮겨서 센다. 2026-12-02
    # 이전에는 한자 그대로 한글과 견줘 `yinyang:`·`inout:` 조건이 실제 명식에서 한 번도
    # 성립하지 않았다(테스트가 사실 값을 직접 바꿔 넣어 드러나지 않았다).
    marks = [
        _YINYANG_KO.get(str(yy), str(yy))
        for _n, p in present for yy in (p.stem_yinyang, p.branch_yinyang)
    ]
    lean: str | None = None
    for side in ("양", "음"):
        if marks and sum(1 for m in marks if m == side) / len(marks) >= YINYANG_LEAN_RATIO:
            lean = side
    polarity = _sv._polarity(pillars.day.stem)
    outer = [
        _YINYANG_KO.get(str(yy), str(yy)) for name, p in present if name in ("year", "month")
        for yy in (p.stem_yinyang, p.branch_yinyang)
    ]
    other = "음" if polarity == "양" else "양"
    inout: str | None = None
    if len(outer) == 4 and sum(1 for m in outer if m == other) >= 3:
        inout = "yin_yang" if polarity == "음" else "yang_yin"
    visible = tuple(_sv._visible_ten_gods(result))
    lean_min = LEAN_MIN_FULL if hour is not None else LEAN_MIN_NO_HOUR
    god_lean: str | None = None
    for side, gods in _LEAN_GODS.items():
        if sum(1 for _pos, tg in visible if tg in gods) >= lean_min:
            god_lean = side
    force = result.force_analysis
    even = bool(
        hour is not None and force is not None and force.strength.has_all_elements and not excess
    )
    return ChartFacts(
        day_stem=pillars.day.stem,
        ilju=pillars.day.ganji,
        branches=tuple(p.branch for _n, p in present),
        day_branch=pillars.day.branch,
        month_branch=pillars.month.branch if pillars.month is not None else "",
        hour_known=hour is not None,
        polarity=polarity,
        side=_sv._strength_side(result),
        day_element=pillars.day.stem_element,
        counts=dict(group_visible_counts(result)),
        visible=visible,
        day_god=pillars.day.branch_main_ten_god or "",
        month_god=(pillars.month.branch_main_ten_god or "") if pillars.month is not None else "",
        hour_gods=tuple(
            g for g in ((hour.stem_ten_god, hour.branch_main_ten_god) if hour else ()) if g
        ),
        excess_elements=frozenset(excess),
        absent_elements=frozenset(absent),
        sinsal=frozenset(_sv._sinsal_names(result)),
        void=frozenset(name for name, p in present if name != "day" and p.gongmang_hit),
        clash_pairs=frozenset(
            frozenset(i.members) for i in interactions
            if i.relation_type == "clash" and len(i.members) == 2
        ),
        stem_clash=stem_clash,
        punish_sets=tuple(
            frozenset(i.members) for i in interactions if i.relation_type == "punishment"
        ),
        full_harmony=any(i.relation_type == "three_harmony" for i in interactions),
        combine_count=sum(1 for i in interactions if i.relation_type in _COMBINE_TYPES),
        yinyang_lean=lean,
        inout=inout,
        even=even,
        lean=god_lean,
        stem_combines=frozenset(
            frozenset(i.members) for i in interactions
            if i.relation_type == "stem_combination" and len(set(i.members)) == 2  # noqa: PLR2004
        ),
        luck_groups=luck_groups,
    )


def _god_matches(name: str, actual: str) -> bool:
    """`name` 이 십성 이름이면 같을 때, 십성군 이름이면 그 군에 속할 때."""
    return bool(actual) and (name == actual or _GROUP_OF.get(actual) == name)


def _atom_holds(atom: str, f: ChartFacts) -> bool:  # noqa: PLR0911, PLR0912 — 조건 종류별 분기
    """조건 낱개 1건의 성립 여부."""
    from .love_type import LOVE_TYPE_COUNT_THRESHOLD  # 지역 import

    kind, _, rest = atom.partition(":")
    if kind == "stem":
        return f.day_stem == rest
    if kind == "branch":
        return rest in (f.day_branch, f.month_branch) or f.branches.count(rest) >= 2
    if kind == "ilju":
        return f.ilju == rest
    if kind == "group":
        name, state = rest.split(":")
        if state == "excess":
            return f.counts.get(name, 0) >= LOVE_TYPE_COUNT_THRESHOLD
        # 없음·한 글자는 시주를 알아야 말할 수 있다(시주에 그 군이 더 있을 수 있다).
        return f.hour_known and f.counts.get(name, 0) == (1 if state == "single" else 0)
    if kind == "luck":
        return rest in f.luck_groups
    if kind == "god":
        count = sum(1 for _pos, tg in f.visible if tg == rest)
        seated = any(
            pos in ("month_branch", "day_branch") and tg == rest for pos, tg in f.visible
        )
        return seated or count >= _sv.INDIVIDUAL_TEN_GOD_MIN_COUNT
    if kind == "daygod":
        return _god_matches(rest, f.day_god)
    if kind == "monthgod":
        return _god_matches(rest, f.month_god)
    if kind == "hourgod":
        return any(_god_matches(rest, g) for g in f.hour_gods)
    if kind == "element":
        name, state = rest.split(":")
        return name in (f.excess_elements if state == "excess" else f.absent_elements)
    if kind == "elgroup":
        element, group = rest.split(":")
        if f.day_element not in _sv._ELEMENTS or f.counts.get(group, 0) < 1:
            return False
        return _sv._group_element(f.day_element, group) == element
    if kind == "polarity":
        return f.polarity == rest
    if kind == "side":
        return f.side == rest
    if kind == "yinyang":
        return f.yinyang_lean == rest
    if kind == "inout":
        return f.inout == rest
    if kind == "clash":
        return frozenset(rest) in f.clash_pairs
    if kind == "anyclash":
        return bool(f.clash_pairs)
    if kind in ("wonjin", "gwimun"):
        name = "원진" if kind == "wonjin" else "귀문관살"
        return name in f.sinsal and all(ch in f.branches for ch in rest)
    if kind == "stemclash":
        return f.stem_clash
    if kind == "punish":
        if rest == "인사신":
            return any(s <= frozenset("寅巳申") for s in f.punish_sets)
        if rest == "자묘":
            return any(s == frozenset("子卯") for s in f.punish_sets)
        return bool(f.punish_sets)
    if kind == "stemhap":
        return frozenset(rest) in f.stem_combines
    if kind == "harmony":
        return f.full_harmony
    if kind == "want":
        a, b = _TRIAD_OF_WANG[rest]
        return a in f.branches and b in f.branches and rest not in f.branches
    if kind == "hapmany":
        return f.combine_count >= HAP_MANY_MIN
    if kind == "sinsal":
        return rest in f.sinsal
    if kind == "void":
        return rest in f.void
    if kind == "even":
        return f.even
    if kind == "pillarflow":
        if rest != "split":
            return True
        mg, dg = _GROUP_OF.get(f.month_god), _GROUP_OF.get(f.day_god)
        return bool(mg and dg and mg != dg)
    if kind == "seat":
        return f.day_branch in _PHASE_BRANCHES[rest]
    if kind == "many":
        return sum(1 for b in f.branches if b in _PHASE_BRANCHES[rest]) >= PHASE_MANY_MIN
    if kind == "season":
        return bool(f.month_branch) and f.month_branch in _SEASON_BRANCHES[rest]
    if kind == "lean":
        return f.lean == rest
    return False


def when_holds(when: str, facts: ChartFacts) -> bool:
    """`when`(조건 낱개를 '+' 로 이은 것)이 이 명식에서 성립하는가."""
    return all(_atom_holds(atom, facts) for atom in when.split("+"))


_ATOM_LABELS: dict[str, str] = {
    "stemclash": "천간충", "anyclash": "지지충", "punish": "형", "punish:인사신": "寅巳申 형",
    "punish:자묘": "子卯 형",
    "harmony:full": "삼합 완성",
    "hapmany": "합이 여럿", "even": "오행이 고른 명식", "pillarflow": "기둥의 흐름",
    "pillarflow:split": "월지·일지의 결이 다름", "side:weak": "신약 쪽", "side:strong": "신강 쪽",
    "inout:yin_yang": "일간은 음·바깥 기둥은 양", "inout:yang_yin": "일간은 양·바깥 기둥은 음",
    "void:year": "연주 공망", "void:month": "월주 공망", "void:hour": "시주 공망",
    "seat:생지": "일지가 寅申巳亥", "seat:왕지": "일지가 子午卯酉", "seat:고지": "일지가 辰戌丑未",
    "many:생지": "寅申巳亥가 셋 이상", "many:왕지": "子午卯酉가 셋 이상",
    "many:고지": "辰戌丑未가 셋 이상",
    "lean:편": "편 계열 십성이 대부분", "lean:정": "정 계열 십성이 대부분",
}
_STATE_KO = {"excess": "많음", "absent": "표면에 없음", "single": "표면에 한 글자"}
_HEAD_KO = {
    "stem": "일간", "branch": "일지·월지", "ilju": "일주", "god": "", "daygod": "일지",
    "monthgod": "월지", "hourgod": "시주", "polarity": "", "yinyang": "", "clash": "",
    "wonjin": "원진", "gwimun": "귀문", "want": "삼합에서 빠진 글자", "sinsal": "",
}


def atom_label(atom: str) -> str:
    """조건 낱개의 사용자·LLM 표기."""
    if atom in _ATOM_LABELS:
        return _ATOM_LABELS[atom]
    kind, _, rest = atom.partition(":")
    if kind in ("group", "element"):
        name, state = rest.split(":")
        return f"{name} {_STATE_KO[state]}"
    if kind == "elgroup":
        element, group = rest.split(":")
        return f"{element} {group}"
    if kind == "polarity":
        return f"{rest}간"
    if kind == "luck":
        return f"지금 대운·세운에 {rest}"
    if kind == "yinyang":
        return f"{rest}의 글자가 많음"
    if kind == "clash":
        return f"{rest[0]}{rest[1]}충"
    if kind == "season":
        return f"{rest}에 태어남"
    if kind == "stemhap":
        return f"{rest[0]}{rest[1]} 천간합"
    head = _HEAD_KO.get(kind, "")
    return f"{head} {rest}".strip()


def when_label(when: str) -> str:
    """`when` 전체의 표기 — 낱개 표기를 ' + ' 로 잇는다."""
    return " + ".join(atom_label(a) for a in when.split("+"))


@cache
def load_bank() -> tuple[dict, ...]:
    """말맛 사전 항목(프로세스 캐시). 스키마·lint 는 dictionaries.py 가 맡는다."""
    data = json.loads((_INTERP_DIR / "scene_bank.json").read_text("utf-8"))
    return tuple(data["items"])


def _specificity(when: str) -> tuple[int, int]:
    """대상 우선순위 — 조합 조건, 일주, 일간·지지, 그 밖 순. 작을수록 먼저."""
    atoms = when.split("+")
    head = atoms[0].partition(":")[0]
    rank = {"ilju": 1, "stem": 2, "branch": 2, "daygod": 3, "elgroup": 3}.get(head, 4)
    return (0 if len(atoms) > 1 else rank, 0)


def matched_items(
    result: ManseV2Result, topics: set[str] | frozenset[str], *, minor: bool = False,
    today: date | None = None,
) -> list[dict]:
    """이 명식에서 성립하고 주어진 영역에 걸치는 말맛 사전 항목(사전 순서).

    `today` 를 넘기면 그 날의 대운·세운으로 `luck:` 조건을 판정한다(없으면 `luck:` 줄은 빠진다).
    """
    if not period_v2_config.SCENE_BANK_ENABLED:
        return []
    facts = chart_facts(result, luck_groups=current_luck_groups(result, today))
    if facts is None:
        return []
    out: list[dict] = []
    for item in load_bank():
        item_topics = set(item["topics"])
        if not item_topics & topics:
            continue
        if minor and MINOR_BLOCKED_TOPIC in item_topics:
            continue
        if when_holds(item["when"], facts):
            out.append(item)
    return out


def _pick(items: list[dict], limit: int, seed: int) -> list[dict]:
    """대상(when)별로 돌아가며 고른다 — 같은 대상은 `MAX_PER_SUBJECT` 줄까지, 줄은 seed 로 돈다."""
    by_subject: dict[str, list[dict]] = {}
    for it in items:
        by_subject.setdefault(it["when"], []).append(it)
    subjects = sorted(by_subject, key=_specificity)
    if subjects:
        shift = seed % len(subjects)
        # 가장 구체적인 묶음(조합·일주)은 앞에 두고, 같은 급 안에서만 날짜로 돌린다.
        head = [s for s in subjects if _specificity(s)[0] <= 1]
        tail = [s for s in subjects if _specificity(s)[0] > 1]
        if tail:
            shift %= len(tail)
            tail = tail[shift:] + tail[:shift]
        subjects = head + tail
    picked: list[dict] = []
    for round_no in range(MAX_PER_SUBJECT):
        for s in subjects:
            pool = by_subject[s]
            if round_no >= len(pool):
                continue
            picked.append(pool[(seed + round_no) % len(pool)])
            if len(picked) >= limit:
                return picked
    return picked


def contrast_lines(
    result: ManseV2Result, topics: set[str] | frozenset[str], *, seed: int = 0,
    limit: int = MAX_ASIDE_CONTRASTS, lead: str | None = None,
) -> list[str]:
    """영역에 맞는 '나란히 보기' 상황 — 이 명식이 해당하는 반응이 있는 상황만.

    중심 영역(`lead`)을 첫 태그로 둔 상황을 먼저 고르고, 같은 급 안에서 seed 로 돌린다.
    """
    facts = chart_facts(result)
    if facts is None:
        return []
    hits: list[tuple[int, dict, set[str]]] = []
    for item in _sv._load("contrast_scenes.json")["items"]:
        if not set(item.get("topics") or ()) & topics:
            continue
        mine = {r["when"] for r in item["reactions"] if when_holds(r["when"], facts)}
        if mine:
            hits.append((len(mine), item, mine))
    if not hits:
        return []
    ordered: list[tuple[int, dict, set[str]]] = []
    for tier in (
        [h for h in hits if h[1]["topics"][0] == lead],
        [h for h in hits if h[1]["topics"][0] != lead],
    ):
        if tier:
            shift = seed % len(tier)
            ordered += tier[shift:] + tier[:shift]
    out: list[str] = []
    for _n, item, mine in ordered[:limit]:
        reactions = item["reactions"]
        if len(reactions) > MAX_CONTRAST_REACTIONS:
            others = [r for r in reactions if r["when"] not in mine]
            room = max(MAX_CONTRAST_REACTIONS - len(mine), 1)
            start = seed % len(others) if others else 0
            keep = {r["when"] for r in (others[start:] + others[:start])[:room]} | mine
            reactions = [r for r in reactions if r["when"] in keep]
        parts = [
            f"{'이 명식(' + r['label'] + ')' if r['when'] in mine else r['label']} → {r['text']}"
            for r in reactions
        ]
        out.append(f"- 나란히 보기 — {item['situation']}: " + " / ".join(parts))
    return out


ASIDE_HEADER = "[곁들임 한마디 — 이 질문 영역에 맞춰 고른 이 명식의 말맛 재료]"
ASIDE_USE_RULE = (
    "쓰는 법: ①답의 본론(결론과 근거)을 먼저 쓰고, 그 사이나 끝에 아래 줄에서 한두 개(가벼운 "
    "질문이면 세 개까지)를 골라 지나가는 말처럼 곁들인다 — 따로 단락이나 소제목을 세우지 않는다. "
    "②'직설' 줄은 "
    "돌려 말하지 말고 '~해요'로 곧게 말한다. 성향과 습관에 한한 것이고, 사건·시기·길흉은 종전대로 "
    "가능성 어미로 쓴다. ③'놀림' 줄은 편을 드는 마음으로 놀린다 — 흉보는 말투나 훈계로 바꾸지 "
    "않고, "
    "놀린 뒤에 그 기질의 쓸모를 한마디 붙인다. ④건강·사고·상실·이별 통보처럼 무거운 질문이면 이 "
    "블록을 쓰지 않는다. ⑤'~의 운이 들어오면'으로 시작하는 줄은 위 자료에 그 운이 들어왔다고 적힌 "
    "기간에만 쓴다 — 운이 왔는지를 스스로 판단하지 않는다. 다만 조건에 '지금 대운·세운에 ○○'이 "
    "붙은 줄은 엔진이 기준일의 대운·세운을 확인한 줄이라 '요즘 그 마음이 드는 까닭'으로 그대로 "
    "쓴다. "
    "⑥'나란히 보기'의 다른 쪽 반응으로 남의 "
    "명식을 추정하지 않는다. ⑦이 줄들은 판정·점수의 근거가 아니다 — 문장을 그대로 옮기지 말고 질문 "
    "상황에 맞춰 풀어 쓴다."
)


def scene_aside_block(
    result: ManseV2Result | None, topics: set[str] | frozenset[str], *,
    minor: bool = False, seed: int = 0, lead: str | None = None, today: date | None = None,
) -> list[str]:
    """질문 영역에 맞춘 '곁들임 한마디' 블록 — 머리말·쓰는 법·줄 목록. 재료가 없으면 빈 목록.

    Args:
        result: 만세력 계산 결과.
        topics: 질문 영역 태그(`TOPICS` 의 부분집합).
        minor: 미성년 세션 여부 — 참이면 `intimacy` 줄을 내지 않는다.
        seed: 같은 명식·같은 영역에서도 줄이 돌도록 하는 값(날짜 서수·섹션 번호 등, 결정론).
        lead: 질문의 중심 영역(예: 재물 질문의 'money') — 이 영역을 겨냥해 쓴 줄을 가장 먼저 고른다.
            생략하면 `DOMAIN_LEAD` 에서 영역 집합에 맞는 값을 찾는다.
        today: 기준일 — 넘기면 그 날의 대운·세운으로 `luck:` 조건 줄을 판정한다.
    """
    if result is None or not topics:
        return []
    items = matched_items(result, topics, minor=minor, today=today)

    center = lead or next((v for v in DOMAIN_LEAD.values() if v in topics), None)
    if center is None and len(topics) == 1:
        center = next(iter(topics))

    def choose(pool: list[dict], limit: int) -> list[dict]:
        # 첫 영역 태그가 질문의 중심 영역인 줄(그 영역을 겨냥해 쓴 줄)을 가장 먼저, 이어서 질문
        # 영역 집합에 드는 줄, 모자라면 걸친 줄로 채운다.
        tiers = (
            [it for it in pool if it["topics"][0] == center],
            [it for it in pool if it["topics"][0] != center and it["topics"][0] in topics],
            [it for it in pool if it["topics"][0] not in topics],
        )
        chosen: list[dict] = []
        for tier in tiers:
            if len(chosen) < limit:
                chosen += _pick(tier, limit - len(chosen), seed)
        return chosen

    teases = choose([it for it in items if it["kind"] == "tease"], MAX_ASIDE_TEASES)
    others = choose([it for it in items if it["kind"] != "tease"], MAX_ASIDE_OTHERS)
    contrasts = contrast_lines(result, topics, seed=seed, lead=center) if items else []
    if not teases and not others and not contrasts:
        return []
    lines = [ASIDE_HEADER, ASIDE_USE_RULE]
    for it in (*others, *teases):
        lines.append(f"- {_KIND_KO[it['kind']]}({when_label(it['when'])}): {it['text']}")
    lines.extend(contrasts)
    return lines


#: 질문·섹션 도메인 → 생활 영역. 건강은 무거운 주제라 블록을 내지 않고, 이사는 맞는 영역이 없다.
DOMAIN_TOPICS: dict[str, frozenset[str]] = {
    "wealth": frozenset({"money", "spend"}),
    "career": frozenset({"work", "study"}),
    "relationship": frozenset({"love", "family", "fight"}),
    "education": frozenset({"study"}),
    "general": frozenset({"self", "talk", "rest", "family", "eat"}),
}


#: 도메인별 중심 영역 — 곁들임 블록이 이 영역을 겨냥해 쓴 줄을 가장 먼저 고른다.
DOMAIN_LEAD: dict[str, str] = {
    "wealth": "money", "career": "work", "relationship": "love", "education": "study",
    "general": "self",
}


#: 몸이 불편하다는 말의 표지 — 이 말이 든 질문에는 먹는 버릇 줄을 싣지 않는다(무거운 주제).
#: 도메인 분류가 환경(로컬 분류 모델 유무)에 따라 달라질 수 있어 문자열로 한 번 더 막는다.
BODY_COMPLAINT_CUES: tuple[str, ...] = (
    "아프", "아파", "아픈", "안 좋", "안좋", "체했", "체한", "소화", "배탈", "설사", "더부룩",
    "속이 ", "위가 ", "장이 ", "병원", "약을", "약 먹", "수술", "증상", "진단", "치료", "통증",
)


def is_body_complaint(question: str | None) -> bool:
    """질문에 몸이 불편하다는 말이 들었는가 — 먹는 버릇 줄을 뺄지 정하는 데만 쓴다."""
    text = question or ""
    return any(cue in text for cue in BODY_COMPLAINT_CUES)


def topics_for_domain(
    domain: str | None, *, with_luck: bool = False, food: bool = False,
    body_complaint: bool = False,
) -> frozenset[str]:
    """도메인 값(`Domain` 의 문자열)에 맞는 영역 집합 — 대상이 아니면 빈 집합.

    Args:
        domain: 'wealth'·'career'·'relationship'·'education'·'general' 등.
        with_luck: 운의 시기를 묻는 질문이면 참 — '~의 운이 들어오면' 줄(luck)을 함께 고른다.
        food: 음식·끼니를 고르는 질문이면 참 — 먹는 버릇 줄(eat)만 고른다(도메인이 무엇이든).
            건강 질문에는 먹는 버릇 줄을 싣지 않는다(무거운 주제).
        body_complaint: 질문에 몸이 불편하다는 말이 들었으면 참(`is_body_complaint`) — 먹는 버릇
            줄을 뺀다. 음식 질문이면 블록 자체가 나가지 않는다.
    """
    if food:
        blocked = body_complaint or str(domain or "") == "health"
        return frozenset() if blocked else frozenset({"eat"})
    base = DOMAIN_TOPICS.get(str(domain or ""), frozenset())
    if body_complaint:
        base = base - {"eat"}
    return base | {"luck"} if base and with_luck else base


# ── 오늘의 운세 ──────────────────────────────────────────────────────────────


def daily_lines_for(prefix: str, key: str) -> list[str]:
    """오늘의 운세에 쓰는 놀림 줄 — `when` 이 `<prefix>:<key>` 하나인 `daily` 표지 줄(사전 순서)."""
    if not period_v2_config.SCENE_BANK_ENABLED:
        return []
    when = f"{prefix}:{key}"
    return [
        str(it["text"]) for it in load_bank()
        if it.get("daily") and it["kind"] == "tease" and it["when"] == when
    ]


__all__ = [
    "ASIDE_HEADER",
    "ASIDE_USE_RULE",
    "BODY_COMPLAINT_CUES",
    "DOMAIN_LEAD",
    "DOMAIN_TOPICS",
    "KINDS",
    "TOPICS",
    "WHEN_RE",
    "ChartFacts",
    "chart_facts",
    "contrast_lines",
    "current_luck_groups",
    "daily_lines_for",
    "is_body_complaint",
    "load_bank",
    "matched_items",
    "scene_aside_block",
    "topics_for_domain",
    "when_holds",
    "when_label",
]
