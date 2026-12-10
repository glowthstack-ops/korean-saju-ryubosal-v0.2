"""두 사람 사이 한마디 — 궁합 서술에 곁들이는 말맛 재료(2026-12-01 생활 장면 어휘 층 4차).

데굴님 승인(2026-12-01): "두 사람 사이 한마디를 이번에 실제로 연결 — 채팅 궁합 블록과 리포트 궁합
섹션 끝에 최대 3줄, 조건은 엔진이 이미 아는 것(두 일간 조합, 일지끼리·띠끼리 합·충·원진·귀문)만.
궁합 점수는 그대로." (doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §13)

말맛 사전(`scene_bank`)이 한 사람의 성향을 다룬다면, 이 모듈은 두 명식을 나란히 놓았을 때의 결을
다룬다. 사전은 `interpretations/pair_bank.json`.

원칙
- 서술 전용이다. 궁합의 보완·마찰 수, 끌림 등급, 신호 목록을 바꾸지 않는다.
- `when` 은 글자의 조합과 엔진이 쓰는 관계 표(`constants` 의 육합·삼합·충, 신살 카탈로그의 원진·
  귀문)만 읽는다. 새 성립 판정을 만들지 않는다.
- 띠 관계는 나이 차이가 아니라 두 연지(입춘 기준 연주)의 실제 관계로 본다 — 나이 차이는 입춘
  경계에서 띠와 어긋날 수 있다.
- 어느 관계(연인·가족·친구·동료)에도 쓸 수 있게 쓰고, 한쪽을 탓하는 말로 쓰지 않는다.

10차(2026-12-10, doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §15 — 십성 속칭 '○○남·○○녀'
대조):
조건 `duo:<한쪽 조건>/<다른 쪽 조건>` 을 더했다. 양쪽 조건은 말맛 사전의 `when` 문법 그대로다
('+' 로 이으면 모두 성립). `mix:` 가 십성군의 많음·없음만 짝짓는다면 `duo:` 는 낱개 십성
(`god:편관`)과 성별(`sex:여`)까지 짝지을 수 있다 — "식상 많은 여성 × 인성 많은 남성"처럼 십성이
가리키는 사람이 성별로 달라지는 짝에 쓴다. 성별 미상이면 `sex:` 가 든 줄은 성립하지 않는다.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from saju_manse_analysis.sinsal.sinsal_catalog import GWIMUN, WONJIN

from saju_shared_types.constants import BRANCH_CLASHES, SIX_COMBINATIONS, THREE_HARMONY
from saju_shared_types.enums import Branch
from saju_shared_types.manse_result import ManseV2Result

from . import period_v2_config
from . import scene_bank as _sb

_INTERP_DIR = Path(__file__).resolve().parents[3] / "dictionaries" / "interpretations"

_STEMS = "甲乙丙丁戊己庚辛壬癸"
_ELEMENTS = "木火土金水"
_GROUPS = ("비겁", "식상", "재성", "관성", "인성")
#: 두 지지 사이의 관계 이름(전체 규격).
#: '삼합중심' = 삼합 관계이면서 한쪽이 그 삼합의 가운데 글자(왕지)인 경우.
BRANCH_RELATIONS: tuple[str, ...] = ("육합", "삼합", "삼합중심", "충", "원진", "귀문")
#: 한 번에 싣는 줄 수 상한.
MAX_PAIR_LINES = 3

_GROUP_STATE = rf"({'|'.join(_GROUPS)}):(excess|absent)"
#: `duo:` 의 한쪽 조건 — 말맛 사전 조건 낱개를 '+' 로 이은 것.
_ATOM = rf"(?:{'|'.join(_sb._ATOM_PATTERNS)})"
_SIDE = rf"{_ATOM}(?:\+{_ATOM})*"
_PAIR_PATTERNS: tuple[str, ...] = (
    rf"stems:[{_STEMS}]{{2}}",
    r"polar:(양양|음음|음양)",
    rf"day:({'|'.join(BRANCH_RELATIONS)})",
    rf"year:({'|'.join(BRANCH_RELATIONS)})",
    rf"elems:[{_ELEMENTS}]{{2}}",
    rf"mix:{_GROUP_STATE}/{_GROUP_STATE}",
    # 8차(2026-12-03, doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §6-2 C6)
    r"samepillar",
    r"mirror:(month|year)",
    r"fit:(채움|맞섬|같은쏠림)",
    rf"lackboth:[{_ELEMENTS}]",
    # 10차(2026-12-10) — 양쪽 조건을 말맛 사전 문법으로 적는 짝.
    rf"duo:{_SIDE}/{_SIDE}",
)
#: 두 사람 조건 문법 — 낱개 하나(조합 '+' 없음).
PAIR_WHEN_RE = re.compile(rf"^({'|'.join(_PAIR_PATTERNS)})$")
#: 블록에서 고르는 순서 — 구체적인 조건부터.
_KIND_ORDER: tuple[str, ...] = (
    "stems", "mirror", "samepillar", "day", "year", "duo", "fit", "lackboth", "mix", "elems",
    "polar",
)
#: 오행의 극(剋) — 앞 글자가 뒤 글자를 누른다(`fit:맞섬`).
_CONTROLS: frozenset[tuple[str, str]] = frozenset(
    {("木", "土"), ("土", "水"), ("水", "火"), ("火", "金"), ("金", "木")}
)
_MIRROR_KO = {"month": "월주", "year": "연주"}
_KIND_KO: dict[str, str] = {
    "scene": "직설", "tease": "놀림", "treat": "대하는 법", "advice": "권하는 행동",
}
_STATE_KO = {"excess": "많음", "absent": "표면에 없음"}


def canonical_pair(chars: str, order: str) -> str:
    """두 글자를 `order` 순서로 정렬한 표기 — 사전은 이 표기만 쓴다(lint 가 검사)."""
    return "".join(sorted(chars, key=order.index))


def branch_relations(a: str, b: str) -> frozenset[str]:
    """두 지지 사이에 성립하는 관계 이름 — 엔진 표 그대로(육합·삼합·충·원진·귀문).

    삼합은 같은 삼합 무리에 드는 서로 다른 두 글자이고, 그 가운데 한쪽이 왕지면 '삼합중심'도 함께
    싣는다.
    """
    try:
        ba, bb = Branch(a), Branch(b)
    except ValueError:
        return frozenset()
    pair = frozenset({ba, bb})
    out: set[str] = set()
    if pair in SIX_COMBINATIONS:
        out.add("육합")
    for members, _el, wang in THREE_HARMONY:
        if ba != bb and pair <= members:
            out.add("삼합")
            if wang in pair:
                out.add("삼합중심")
    if pair in BRANCH_CLASHES:
        out.add("충")
    if pair in WONJIN:
        out.add("원진")
    if pair in GWIMUN:
        out.add("귀문")
    return frozenset(out)


@dataclass(frozen=True)
class PairFacts:
    """두 명식을 나란히 놓았을 때의 사실 — 글자 조합과 엔진 표의 관계만 담는다."""

    stems: str  # 두 일간(정렬 표기)
    polar: str  # '양양'·'음음'·'음양'
    day_branches: tuple[str, str]
    year_branches: tuple[str, str]
    day_relations: frozenset[str]
    year_relations: frozenset[str]
    elems: str  # 두 일간 오행(정렬 표기)
    sides: tuple[_sb.ChartFacts, _sb.ChartFacts]
    #: 두 사람의 기둥 간지(자리 → 간지, 시주 미상이면 시주 없음) — `samepillar`·`mirror:` 의 사실.
    pillars: tuple[dict[str, str], dict[str, str]] = ({}, {})


def pair_facts(a: ManseV2Result, b: ManseV2Result) -> PairFacts | None:
    """두 명식의 조합 사실 — 한쪽이라도 원국이 없으면 None."""
    fa, fb = _sb.chart_facts(a), _sb.chart_facts(b)
    if fa is None or fb is None or a.pillars is None or b.pillars is None:
        return None
    ya, yb = str(a.pillars.year.branch), str(b.pillars.year.branch)
    pols = sorted((fa.polarity, fb.polarity), key="양음".index)
    polar = "음양" if pols[0] != pols[1] else pols[0] * 2
    elems = (
        canonical_pair(fa.day_element + fb.day_element, _ELEMENTS)
        if fa.day_element in _ELEMENTS and fb.day_element in _ELEMENTS else ""
    )
    return PairFacts(
        stems=canonical_pair(fa.day_stem + fb.day_stem, _STEMS),
        polar=polar,
        day_branches=(fa.day_branch, fb.day_branch),
        year_branches=(ya, yb),
        day_relations=branch_relations(fa.day_branch, fb.day_branch),
        year_relations=branch_relations(ya, yb),
        elems=elems,
        sides=(fa, fb),
        pillars=(_pillar_ganji(a), _pillar_ganji(b)),
    )


def _pillar_ganji(result: ManseV2Result) -> dict[str, str]:
    """자리(year·month·day·hour) → 간지. 원국이 없거나 시주 미상인 자리는 뺀다."""
    out: dict[str, str] = {}
    for name in ("year", "month", "day", "hour"):
        pil = getattr(result.pillars, name, None) if result.pillars is not None else None
        if pil is not None:
            out[name] = str(pil.ganji)
    return out


def _fit_kinds(fa: _sb.ChartFacts, fb: _sb.ChartFacts) -> frozenset[str]:
    """두 사람의 오행 분포가 만나는 방식 — 엔진의 과다·없음 판정만 읽는다(한 쌍에 여럿일 수 있다).

    - 채움: 한쪽에 없는 오행이 다른 쪽에 많다.
    - 맞섬: 한쪽에 많은 오행을 다른 쪽에 많은 오행이 누른다(극).
    - 같은쏠림: 두 사람이 같은 오행으로 쏠려 있다.
    """
    out: set[str] = set()
    if (fa.absent_elements & fb.excess_elements) or (fb.absent_elements & fa.excess_elements):
        out.add("채움")
    if fa.excess_elements & fb.excess_elements:
        out.add("같은쏠림")
    if any(
        (x, y) in _CONTROLS or (y, x) in _CONTROLS
        for x in fa.excess_elements for y in fb.excess_elements
    ):
        out.add("맞섬")
    return frozenset(out)


def pair_when_holds(when: str, f: PairFacts) -> bool:
    """두 사람 조건 1건의 성립 여부."""
    kind, _, rest = when.partition(":")
    if kind == "stems":
        return f.stems == rest
    if kind == "polar":
        return f.polar == rest
    if kind == "day":
        return rest in f.day_relations
    if kind == "year":
        return rest in f.year_relations
    if kind == "elems":
        return bool(f.elems) and f.elems == rest
    if kind == "mix":
        left, right = (f"group:{part}" for part in rest.split("/"))
        fa, fb = f.sides
        return (_sb.when_holds(left, fa) and _sb.when_holds(right, fb)) or (
            _sb.when_holds(left, fb) and _sb.when_holds(right, fa)
        )
    if kind == "duo":
        left, right = rest.split("/")
        fa, fb = f.sides
        return (_sb.when_holds(left, fa) and _sb.when_holds(right, fb)) or (
            _sb.when_holds(left, fb) and _sb.when_holds(right, fa)
        )
    pa, pb = f.pillars
    if kind == "samepillar":
        return bool(set(pa.values()) & set(pb.values()))
    if kind == "mirror":
        return (rest in pa and pa[rest] == pb.get("day")) or (
            rest in pb and pb[rest] == pa.get("day")
        )
    if kind == "fit":
        return rest in _fit_kinds(*f.sides)
    if kind == "lackboth":
        fa, fb = f.sides
        return rest in fa.absent_elements and rest in fb.absent_elements
    return False


def pair_when_label(when: str, f: PairFacts) -> str:
    """조건의 LLM 표기 — 어떤 글자끼리의 무슨 관계인지 밝힌다."""
    kind, _, rest = when.partition(":")
    if kind == "stems":
        return f"두 일간 {rest[0]}·{rest[1]}"
    if kind == "polar":
        return "두 일간이 모두 " + ("양간" if rest == "양양" else "음간") if rest != "음양" else (
            "한쪽은 양간·한쪽은 음간"
        )
    rel = "삼합 — 한쪽이 가운데 글자" if rest == "삼합중심" else rest
    if kind == "day":
        return f"일지끼리 {rel}({f.day_branches[0]}·{f.day_branches[1]})"
    if kind == "year":
        return f"띠끼리 {rel}({f.year_branches[0]}·{f.year_branches[1]})"
    if kind == "elems":
        return f"두 일간의 오행 {rest[0]}·{rest[1]}"
    if kind == "samepillar":
        shared = sorted(set(f.pillars[0].values()) & set(f.pillars[1].values()))
        return "두 사람이 같은 기둥을 가짐(" + "·".join(shared) + ")"
    if kind == "mirror":
        return f"한쪽의 {_MIRROR_KO[rest]}가 다른 쪽의 일주와 같음"
    if kind == "fit":
        return {
            "채움": "한쪽에 없는 오행이 다른 쪽에 많음",
            "맞섬": "한쪽에 많은 오행을 다른 쪽에 많은 오행이 누름",
            "같은쏠림": "두 사람이 같은 오행으로 쏠림",
        }[rest]
    if kind == "lackboth":
        return f"두 사람 모두 {rest} 없음"
    if kind == "duo":
        left, right = rest.split("/")
        return f"한쪽은 {_sb.when_label(left)} · 다른 쪽은 {_sb.when_label(right)}"
    left, right = rest.split("/")
    parts = []
    for part in (left, right):
        name, state = part.split(":")
        parts.append(f"한쪽은 {name} {_STATE_KO[state]}")
    return " · ".join(parts)


@cache
def load_pair_bank() -> tuple[dict, ...]:
    """두 사람 사이 한마디 사전 항목(프로세스 캐시). 스키마·lint 는 dictionaries.py 가 맡는다."""
    data = json.loads((_INTERP_DIR / "pair_bank.json").read_text("utf-8"))
    return tuple(data["items"])


def matched_pair_items(a: ManseV2Result, b: ManseV2Result) -> list[dict]:
    """두 명식 사이에서 성립하는 항목(사전 순서) — 끄면 빈 목록."""
    if not period_v2_config.SCENE_BANK_ENABLED:
        return []
    facts = pair_facts(a, b)
    if facts is None:
        return []
    return [it for it in load_pair_bank() if pair_when_holds(it["when"], facts)]


PAIR_HEADER = "[두 사람 사이 한마디 — 궁합 서술에 곁들이는 말맛 재료(판정·점수의 근거 아님)]"
PAIR_USE_RULE = (
    "쓰는 법: ①위 궁합 신호로 본론을 먼저 쓰고, 아래에서 한두 줄만 지나가는 말처럼 곁들인다 — 따로 "
    "단락이나 소제목을 세우지 않는다. ②궁합이 좋다·나쁘다의 판정으로 쓰지 않고, 어느 한쪽을 탓하는 "
    "말로 바꾸지 않는다. ③글자 이름(예: '庚 쪽')은 위 명식에서 그 글자를 가진 사람으로 바꿔 "
    "부른다. "
    "④문장을 그대로 옮기지 말고 두 사람의 관계(연인·가족·친구·동료)에 맞춰 풀어 쓴다. ⑤이별·다툼 "
    "직후처럼 무거운 질문이면 이 블록을 쓰지 않는다."
)


def pair_aside_block(
    a: ManseV2Result | None, b: ManseV2Result | None, *, seed: int = 0,
    limit: int = MAX_PAIR_LINES,
) -> list[str]:
    """두 명식 사이의 '두 사람 사이 한마디' 블록 — 머리말·쓰는 법·줄 목록(재료가 없으면 빈 목록).

    Args:
        a: 본인 만세력 결과.
        b: 상대 만세력 결과.
        seed: 같은 두 사람에서도 줄이 돌도록 하는 값(날짜 서수·섹션 번호 등, 결정론).
        limit: 싣는 줄 수 상한.
    """
    if a is None or b is None:
        return []
    items = matched_pair_items(a, b)
    if not items:
        return []
    facts = pair_facts(a, b)
    assert facts is not None  # matched_pair_items 가 이미 확인했다
    by_when: dict[str, list[dict]] = {}
    for it in items:
        by_when.setdefault(it["when"], []).append(it)
    whens = sorted(by_when, key=lambda w: _KIND_ORDER.index(w.partition(":")[0]))
    picked: list[dict] = []
    for round_no in range(2):
        for w in whens:
            pool = by_when[w]
            if round_no >= len(pool):
                continue
            picked.append(pool[(seed + round_no) % len(pool)])
            if len(picked) >= limit:
                break
        if len(picked) >= limit:
            break
    lines = [PAIR_HEADER, PAIR_USE_RULE]
    for it in picked:
        label = pair_when_label(it["when"], facts)
        lines.append(f"- {_KIND_KO[it['kind']]}({label}): {it['text']}")
    return lines


__all__ = [
    "BRANCH_RELATIONS",
    "MAX_PAIR_LINES",
    "PAIR_HEADER",
    "PAIR_USE_RULE",
    "PAIR_WHEN_RE",
    "PairFacts",
    "branch_relations",
    "canonical_pair",
    "load_pair_bank",
    "matched_pair_items",
    "pair_aside_block",
    "pair_facts",
    "pair_when_holds",
    "pair_when_label",
]
