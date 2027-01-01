"""묻는 쪽 가르기 — 유리/불리로 먼저 가르고 그 안에서 가능성 순으로 고른다(2027-01-01 데굴님 확정).

배경: 사건 후보의 점수(`score`)는 그 시점에 그 사건이 일어날 가능성의 세기이고, 결과가 유리한지
불리한지는 따로 있는 값(`favorability`, −1~+1)이다. 종전 선별은 어느 질문이든 점수 순 상위 N개라
유불리가 고르는 데 쓰이지 않았다 — 유리한 달이 여덟인 해에 불리한 달 넷이 상위 다섯을 채우는
쏠림이 생겼다(무작위 300명식·2027년: 재물 변화에서 다수 방향이 상위 다섯에서 뒤집히는 명식
20.9%).

확정 규칙:
- **두 값은 합치지 않는다**(INV-C). 점수는 건드리지 않고, 고르는 순서만 바꾼다.
- **묻는 쪽 네 갈래** — 유리한 쪽("언제 돈이 들어와?") / 불리한 쪽("돈 조심해야 하는 달") /
  좋고 나쁨 전체("재물운 어때?") / 사건이 일어날 시기("언제 이직하게 될까?").
- 유리·불리 쪽은 그 쪽 후보만 가능성 순으로. 전체는 기간의 구성 비율대로 칸을 나눠 각 쪽 안에서
  가능성 순으로. 사건 시기는 가능성 순으로 두되 '가능성이 높고 결과도 유리한 시기'를 엔진이
  추천 시기로 정해 싣는다.
- **기간 구성 줄** — 유리한 달·불리한 달의 개수와 이름. 선별된 상위 N개가 아니라 질문 기간의
  후보 전체로 센다(창 전체에 대한 주장을 부분집합으로 계산하지 않는다).
- 표지로 못 가르면 한쪽을 고르지 않는다(반대쪽을 통째로 빼는 것보다 안전하다).

순수 함수다. 점수·유불리 값·사건 판정을 바꾸지 않는다. 문자열 표지만 읽는다.
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from typing import Any, Literal

from saju_shared_types.event_taxonomy_v2 import result_direction

AskedSide = Literal["favorable", "unfavorable", "overall", "event_timing", "none"]

SIDE_FAVORABLE: AskedSide = "favorable"
SIDE_UNFAVORABLE: AskedSide = "unfavorable"
SIDE_OVERALL: AskedSide = "overall"
SIDE_EVENT_TIMING: AskedSide = "event_timing"
SIDE_NONE: AskedSide = "none"

#: 후보의 쪽 — 유리·불리·유불리가 섞임(또는 어느 쪽도 아님).
POS = "pos"
NEG = "neg"
NEUTRAL = "neutral"
#: 후보 → 쪽 판정 함수. 호출부가 간지 역할 뉘앙스까지 넣은 판정(`side_with_nuance`)을 넘긴다.
SideOf = Callable[[Any], str]

#: 유불리 밴드 — LLM 입력의 '결과 유불리' 줄과 같은 값(`context_reducer._FAVORABILITY_BAND_TH`).
#: 두 값이 같은지는 단위 테스트가 지킨다(구성 줄과 후보 줄의 유불리가 어긋나지 않게).
FAVORABILITY_BAND = 0.2
#: 추천 시기의 가능성 하한 — 표현 표의 '가능성이 높습니다'(70).
RECOMMEND_MIN_SCORE = 70
#: 추천 시기로 싣는 시기의 상한.
RECOMMEND_CAP = 2

#: 부담 사건 — 일어나는 것 자체가 부담이라 '때를 골라 맞이하는' 사건이 아닌 것. 이 사건을 물은
#: 질문에는 추천 시기 줄을 싣지 않고, 기간 구성의 낱말도 '부담이 가벼운·큰'으로 바꾼다(건강
#: 주의 신호가 있고 결과가 우호인 달을 '건강이 좋은 달'로 부르지 않게).
BURDEN_EVENT_KEYS: frozenset[str] = frozenset({
    "health_attention", "legal_conflict", "social_conflict", "preparation_delay",
    "career_leave", "relationship_change", "public_exposure",
})


def is_burden_scope(event_keys: Iterable[object]) -> bool:
    """질문 사건 범위가 모두 부담 사건인가(범위가 비면 False)."""
    keys = [str(getattr(k, "value", k)) for k in event_keys]
    return bool(keys) and all(k in BURDEN_EVENT_KEYS for k in keys)


# 유리한 쪽을 묻는 표지 — 사건 이름(합격·승진·결혼)은 넣지 않는다. 그 낱말은 사건이 일어날
# 시기를 묻는 말이지 좋은 쪽만 묻는 말이 아니다.
_FAVORABLE_RE = re.compile(
    r"좋은|좋을|좋아질|좋아지|좋아져|유리|잘\s*풀|풀리|풀릴|풀려|트이|트일|피는|필\s*때|"
    r"들어오|들어올|들어와|모이|모일|벌\s*수|벌게|벌리|늘어|불어|나아지|나아질|나아져|"
    r"기회|호재|대박|잘\s*될|잘\s*되|잘\s*나가|상승|오르는|오를|전성기|황금기|"
    r"끝나|끝날|벗어나|벗어날|지나가"
)
# 불리한 쪽을 묻는 표지.
_UNFAVORABLE_RE = re.compile(
    r"조심|주의|위험|손해|손실|잃|나가는|나갈|새는|샐|새어|힘들|힘든|나쁜|나쁠|나빠|"
    r"불리|피해야|피할|막히|막힐|꼬이|꼬일|사기|떼이|떼일|망하|악재|흉한|고비|위기|하락|"
    r"줄어|떨어지|떨어질|바닥|최악"
)
# 좋은 쪽 낱말을 부정한 꼴("안 좋은 달"·"좋지 않은")은 불리 표지다 — 유리 표지로 세지 않는다.
_NEGATED_GOOD_RE = re.compile(
    r"안\s*좋[가-힣]*|좋지\s*(?:않|못)[가-힣]*|안\s*풀[가-힣]*|풀리지\s*않[가-힣]*|"
    r"안\s*들어[가-힣]*|잘\s*안\s*[가-힣]*|안\s*(?:되|될|돼)[가-힣]*"
)
# 불리 쪽 낱말을 부정한 꼴("나쁘지 않은")은 불리 표지가 아니다.
_NEGATED_BAD_RE = re.compile(r"나쁘지\s*(?:않|는\s*않)[가-힣]*")
# 할지 말지를 묻는 '좋다'("이직하는 게 좋을까"·"해도 좋을까")는 쪽을 묻는 말이 아니다 — 시기
# 표지가 함께 있을 때("언제 하는 게 좋을까")만 유리한 쪽으로 읽는다.
_DECISION_GOOD_RE = re.compile(
    r"(?:게|것이|편이|쪽이|[가-힣]도|[가-힣]면)\s*(?:더\s*)?좋[가-힣]*"
)
# 할지 말지·어떻게 할지를 묻는 꼴 — 쪽 표지가 없으면 '좋고 나쁨 전체'로도 두지 않는다(답의 첫
# 판단이 기간 구성이 아니라 해도 되는지다).
_DECISION_FORM_RE = re.compile(
    r"(?:게|것이|편이|쪽이|[가-힣]도|[가-힣]면)\s*(?:더\s*)?(?:좋|괜찮|될|되|돼|나을|낫)|"
    r"말까|해야\s*(?:할|하|되|돼)|어떻게\s*(?:해야|하면)"
)
# 사건이 일어날 시기를 묻는 표지.
_TIMING_RE = re.compile(
    r"언제|몇\s*월|몇\s*년|몇\s*살|어느\s*(?:달|해|시기|때)|무슨\s*달|시기는|시기가|시점"
)
# 묻는 절 가르기 — 상황을 말한 앞 절("요즘 회사가 너무 힘든데")이 아니라 맨 끝의 묻는 절에서
# 표지를 읽는다. 문장 끝과 이음 어미(…는데·…지만·…니까·…서) 뒤에서 가른다.
_SENTENCE_END_RE = re.compile(r"[.?!\n…]+")
_CLAUSE_LINK_RE = re.compile(
    r"(?:는데|은데|인데|던데|[가-힣]데|지만|니까|(?:해|라|어|아|워|와|려)서|더니)(?:요)?[\s,]+|,\s*"
)


def asking_clause(question: str) -> str:
    """질문에서 맨 끝의 묻는 절 — 앞 절의 상황 설명을 떼어 낸다.

    "요즘 회사가 너무 힘든데 올해 직장운 어때?" → "올해 직장운 어때". 끝 절이 없으면 원문.
    """
    text = (question or "").strip()
    sentences = [x.strip() for x in _SENTENCE_END_RE.split(text) if x.strip()]
    if not sentences:
        return text
    clauses = [x.strip() for x in _CLAUSE_LINK_RE.split(sentences[-1]) if x and x.strip()]
    return clauses[-1] if clauses else sentences[-1]


def read_asked_side(
    question: str, *, timing_query: bool = False, overall_default: bool = False
) -> AskedSide:
    """질문이 묻는 쪽을 문자열 표지로 가른다.

    표지는 맨 끝의 묻는 절(`asking_clause`)에서만 읽는다 — 앞 절의 상황 설명("너무 힘든데")이
    묻는 쪽으로 읽히지 않게 한다. 시기 표지는 질문 전체에서 읽는다.

    Args:
        question: 사용자 질문 원문.
        timing_query: 파서가 시기 탐색으로 분류했는가(표지가 없어도 사건 시기로 본다).
        overall_default: 표지로 못 가를 때 '전체'로 둘 질문 종류인가(영역 분석·총운). 아니면
            'none'(종전 선별 그대로 — 결정·설명 질문). 할지 말지를 묻는 꼴("이직하는 게
            좋을까")은 이 값이 참이어도 'none'이다.

    Returns:
        유리·불리 표지가 함께 있으면 전체. 어느 쪽 표지도 없고 시기 표지가 있으면 사건 시기.
    """
    text = question or ""
    timing = timing_query or bool(_TIMING_RE.search(text))
    clause = asking_clause(text)
    unfav = bool(_UNFAVORABLE_RE.search(_NEGATED_BAD_RE.sub(" ", clause))) or bool(
        _NEGATED_GOOD_RE.search(clause)
    )
    fav_text = _NEGATED_GOOD_RE.sub(" ", clause)
    if not timing:
        fav_text = _DECISION_GOOD_RE.sub(" ", fav_text)
    fav = bool(_FAVORABLE_RE.search(fav_text))
    if fav and unfav:
        return SIDE_OVERALL
    if fav:
        return SIDE_FAVORABLE
    if unfav:
        return SIDE_UNFAVORABLE
    if timing:
        return SIDE_EVENT_TIMING
    if _DECISION_FORM_RE.search(clause):
        return SIDE_NONE
    return SIDE_OVERALL if overall_default else SIDE_NONE


def candidate_side(c: Any) -> str:
    """후보 한 건의 쪽 — 유불리 값이 밴드를 넘으면 그 부호, 중립대면 성격 라벨의 결과 방향.

    유불리 값이 앞선다. 성격(`quality`)은 겪는 과정의 결이 섞인 값이라(압박·부담은 결과 실패가
    아니다) 유불리 값이 중립대일 때만 본다 — 그때도 손실·갈등만 불리로, 압박·지연·혼합은 어느
    쪽도 아님으로 둔다.
    """
    fav = float(getattr(c, "favorability", 0.0) or 0.0)
    if fav >= FAVORABILITY_BAND:
        return POS
    if fav <= -FAVORABILITY_BAND:
        return NEG
    quality = getattr(c, "quality", None)
    q = (getattr(quality, "value", None) or str(quality)) if quality else None
    direction = result_direction(q, "active")
    if direction == "positive":
        return POS
    if direction == "negative":
        return NEG
    return NEUTRAL


def side_with_nuance(c: Any, nuance: str) -> str:
    """간지 역할 뉘앙스까지 본 후보의 쪽 — 두 엔진 값이 맞설 때는 '섞임'으로 둔다.

    후보의 유불리 값이 유리인데 그 기간 천간이 흉신('unfavorable' — 계약·결실 불리)이거나 길신이
    누설('leak')되면, 한 달을 '결과가 유리한 달'이라 부르는 줄과 '우호 단정 금지' 표지가 같은
    입력에 나란히 실린다. 유불리 값이 불리인데 통관으로 순화('tonggwan')된 달도 같다. 이런
    후보는 유리·불리 어느 쪽으로도 세지 않는다. 천간·지지가 같은 용·희신 오행으로 겹친 달
    ('overflow' — 운 등급이 '과함'으로 읽는 기둥, 2027-01-01)도 유리로 세지 않는다.

    Args:
        c: 후보.
        nuance: `candidate_semantics` 의 카테고리('unfavorable'·'leak'·'tonggwan'·'overflow'·'').
    """
    base = candidate_side(c)
    if base == POS and nuance in ("unfavorable", "leak", "overflow"):
        return NEUTRAL
    if base == NEG and nuance == "tonggwan":
        return NEUTRAL
    return base


def _allocate(
    sizes: dict[str, int], slots: int, guaranteed: Sequence[str] = (POS, NEG),
) -> dict[str, int]:
    """칸을 무리 크기 비율대로 나눈다(최대 잉여 방식).

    유리·불리 무리(`guaranteed`)는 후보가 있으면 한 칸 이상을 받는다 — 한쪽이 통째로 빠지지
    않게 한다. 섞인 무리는 비율만큼만 받는다(한 달뿐인 섞인 달이 유리·불리의 칸을 밀어내지 않게).
    """
    groups = [g for g, n in sizes.items() if n > 0]
    if not groups or slots <= 0:
        return {g: 0 for g in sizes}
    must = [g for g in groups if g in guaranteed]
    if slots < len(must):
        # 칸이 보장 무리 수보다 적으면 큰 무리부터 한 칸씩.
        order = sorted(must, key=lambda g: (-sizes[g], g))
        return {g: (1 if g in order[:slots] else 0) for g in sizes}
    total = sum(sizes[g] for g in groups)
    alloc = {g: (1 if g in must else 0) for g in groups}
    rest = slots - len(must)
    quota = {g: sizes[g] * rest / total for g in groups}
    for g in groups:
        alloc[g] += int(quota[g])
    left = slots - sum(alloc.values())
    for g in sorted(groups, key=lambda g: (-(quota[g] - int(quota[g])), -sizes[g], g))[:left]:
        alloc[g] += 1
    # 무리의 후보 수보다 많이 받은 칸은 다른 무리로 넘긴다.
    spare = 0
    for g in groups:
        if alloc[g] > sizes[g]:
            spare += alloc[g] - sizes[g]
            alloc[g] = sizes[g]
    for g in sorted(groups, key=lambda g: (-sizes[g], g)):
        if spare <= 0:
            break
        take = min(spare, sizes[g] - alloc[g])
        alloc[g] += take
        spare -= take
    return {g: alloc.get(g, 0) for g in sizes}


def select_by_side(
    ranked: Sequence[Any], side: AskedSide, top_n: int, side_of: SideOf | None = None,
) -> list[Any]:
    """가능성 순으로 정렬된 후보에서 묻는 쪽에 맞게 고른다.

    Args:
        ranked: 질문 기간·사건 범위·점수 하한을 통과하고 **이미 가능성 순으로 정렬된** 후보.
        side: 묻는 쪽.
        top_n: 싣는 후보의 상한.
        side_of: 후보 → 쪽 판정(기본 `candidate_side`).

    Returns:
        - 유리/불리: 그 쪽 후보만 가능성 순 — 시기의 최고 후보가 그 쪽인 것을 먼저 둔다(그 쪽
          후보가 하나도 없으면 종전대로 상위 `top_n`).
        - 전체: 유리·불리·어느 쪽도 아님을 구성 비율대로 나눠, 많은 쪽부터·각 쪽 안에서 가능성 순.
        - 사건 시기: 가능성 순 상위 `top_n` — 추천 시기 후보가 빠졌으면 끝자리와 바꿔 넣는다.
        - none: 종전대로 상위 `top_n`.
    """
    items = list(ranked)
    of = side_of or candidate_side
    if side in (SIDE_FAVORABLE, SIDE_UNFAVORABLE):
        want = POS if side == SIDE_FAVORABLE else NEG
        picked = [c for c in items if of(c) == want]
        if not picked:
            return items[:top_n]
        # 그 쪽으로 판정된 시기(시기의 최고 후보가 그 쪽)의 후보를 먼저, 그 뒤에 같은 쪽의 나머지.
        best: dict[str, Any] = {}
        for c in items:
            best.setdefault(str(getattr(c, "period", "")), c)
        lead = [c for c in picked if best[str(getattr(c, "period", ""))] is c]
        rest = [c for c in picked if not any(c is x for x in lead)]
        return [*lead, *rest][:top_n]
    if side == SIDE_OVERALL:
        groups: dict[str, list[Any]] = {POS: [], NEG: [], NEUTRAL: []}
        for c in items:
            groups[of(c)].append(c)
        alloc = _allocate({g: len(v) for g, v in groups.items()}, top_n)
        order = sorted(groups, key=lambda g: (-len(groups[g]), (POS, NEG, NEUTRAL).index(g)))
        out: list[Any] = []
        for g in order:
            out += groups[g][: alloc[g]]
        return out
    if side == SIDE_EVENT_TIMING:
        picked = items[:top_n]
        recs = recommended_candidates(items, of)
        for rec in recs:
            if any(rec is c for c in picked):
                continue
            # 끝자리부터 바꾼다 — 추천 후보 자신은 밀어내지 않는다.
            for i in range(len(picked) - 1, -1, -1):
                if not any(picked[i] is r for r in recs):
                    picked[i] = rec
                    break
        return picked
    return items[:top_n]


def recommended_candidates(ranked: Sequence[Any], side_of: SideOf | None = None) -> list[Any]:
    """추천 시기 후보 — 가능성이 높고 결과가 유리한 후보(시기당 한 건).

    가능성 하한은 `RECOMMEND_MIN_SCORE`, 건수 상한은 `RECOMMEND_CAP` 이다.
    """
    of = side_of or candidate_side
    out: list[Any] = []
    seen: set[str] = set()
    for c in ranked:
        period = str(getattr(c, "period", ""))
        if (
            int(getattr(c, "score", 0)) >= RECOMMEND_MIN_SCORE
            and of(c) == POS
            and period not in seen
        ):
            seen.add(period)
            out.append(c)
            if len(out) >= RECOMMEND_CAP:
                break
    return out


def keep_recommended(
    picked: Sequence[Any], ranked: Sequence[Any], side_of: SideOf | None = None,
) -> list[Any]:
    """고른 후보에 추천 시기 후보가 빠졌으면 유리 쪽의 끝자리와 바꿔 넣는다.

    쪽별 배분(`select_by_side` 의 전체)은 각 쪽 안에서 순위 순으로 고르는데, 순위의 첫 축은
    가능성 점수가 아닐 수 있어 추천 시기(가능성 하한 이상·유리 쪽)가 유리 쪽 칸에서 밀릴 수 있다.
    같은 화면의 추천 시기 줄이 가리키는 시기가 시점 목록에 없으면 두 줄이 어긋난다.

    Args:
        picked: 쪽별로 고른 후보.
        ranked: 추천 시기를 고를 모집단(가능성 순, 부담 사건은 호출자가 뺀다).
        side_of: 후보 → 쪽 판정(기본 `candidate_side`).

    Returns:
        유리 쪽 칸 수를 그대로 둔 채 추천 후보를 넣은 목록. 유리 쪽 칸이 추천 후보보다 적으면
        넣을 수 있는 만큼만 넣는다(다른 쪽 칸은 건드리지 않는다).
    """
    of = side_of or candidate_side
    out = list(picked)
    recs = recommended_candidates(ranked, of)
    for rec in recs:
        if any(rec is c for c in out):
            continue
        for i in range(len(out) - 1, -1, -1):
            if of(out[i]) == POS and not any(out[i] is r for r in recs):
                out[i] = rec
                break
    return out


@dataclass(frozen=True)
class SideComposition:
    """질문 기간의 유불리 구성 — 시기(달 또는 해)마다 한 쪽.

    Attributes:
        unit: 'month' | 'year'.
        favorable: 유리한 시기 라벨(시점순).
        unfavorable: 불리한 시기 라벨(시점순).
        neutral: 유불리가 섞인(또는 어느 쪽도 아닌) 시기 라벨(시점순).
    """

    unit: str
    favorable: tuple[str, ...]
    unfavorable: tuple[str, ...]
    neutral: tuple[str, ...]

    @property
    def total(self) -> int:
        """구성에 든 시기의 수."""
        return len(self.favorable) + len(self.unfavorable) + len(self.neutral)


def side_composition(
    ranked: Sequence[Any], side_of: SideOf | None = None,
) -> SideComposition | None:
    """질문 기간 후보 전체로 시기별 쪽을 센다 — 시기마다 가능성이 가장 높은 후보의 쪽.

    달 후보가 둘 이상의 달에 걸쳐 있으면 달 단위로, 아니면 해 단위로 센다. 시기가 하나뿐이면
    구성을 말할 것이 없어 None.
    """
    best: dict[str, Any] = {}
    for c in ranked:  # 가능성 순 — 시기마다 처음 만나는 후보가 최고 후보다
        best.setdefault(str(getattr(c, "period", "")), c)
    months = sorted(p for p in best if len(p) == 7)
    years = sorted(p for p in best if len(p) == 4)
    if len(months) >= 2:
        unit, labels = "month", months
    elif len(years) >= 2:
        unit, labels = "year", years
    else:
        return None
    by_side: dict[str, list[str]] = {POS: [], NEG: [], NEUTRAL: []}
    of = side_of or candidate_side
    for p in labels:
        by_side[of(best[p])].append(p)
    return SideComposition(
        unit=unit,
        favorable=tuple(by_side[POS]),
        unfavorable=tuple(by_side[NEG]),
        neutral=tuple(by_side[NEUTRAL]),
    )


def _fmt_periods(periods: Iterable[str], unit: str) -> str:
    """시기 목록 표기 — 달은 해마다 묶어 '2027년 1·4·5월', 여러 해면 ' · '로 잇는다."""
    items = list(periods)
    if not items:
        return ""
    if unit == "year":
        return "·".join(items) + "년"
    by_year: dict[str, list[str]] = {}
    for p in items:
        by_year.setdefault(p[:4], []).append(str(int(p[5:7])))
    return " · ".join(f"{y}년 {'·'.join(ms)}월" for y, ms in by_year.items())


COMPOSITION_HEADER = "[기간 구성 — 엔진 확정]"
RECOMMEND_HEADER = "[추천 시기 — 엔진 확정]"

_UNIT_KO = {"month": "달", "year": "해"}
#: 단위어 뒤 조사 — '달'(받침)은 은/이/을, '해'(모음)는 는/가/를.
_JOSA = {"달": ("은", "이", "을"), "해": ("는", "가", "를")}


def _side_words(burden: bool) -> tuple[str, str]:
    """(유리 쪽 낱말, 불리 쪽 낱말) — 부담 사건은 '부담이 가벼운·큰'."""
    return ("부담이 가벼운", "부담이 큰") if burden else ("결과가 유리한", "결과가 불리한")


def composition_line(comp: SideComposition, event_ko: str = "", *, burden: bool = False) -> str:
    """기간 구성 한 줄 — 유리한 시기·불리한 시기의 개수와 이름.

    Args:
        comp: `side_composition` 결과.
        event_ko: 질문 사건의 한글 이름(사건이 하나일 때만 — 여럿이면 빈 값).
        burden: 부담 사건 범위인가(`is_burden_scope`) — 낱말을 '부담이 가벼운·큰'으로 쓴다.
    """
    unit = _UNIT_KO[comp.unit]
    good, bad = _side_words(burden)
    head = f"{COMPOSITION_HEADER} " + (f"'{event_ko}' 기준 — " if event_ko else "")
    parts: list[str] = []
    if comp.favorable:
        parts.append(
            f"{good} {unit} {len(comp.favorable)}: {_fmt_periods(comp.favorable, comp.unit)}"
        )
    if comp.unfavorable:
        parts.append(
            f"{bad} {unit} {len(comp.unfavorable)}: {_fmt_periods(comp.unfavorable, comp.unit)}"
        )
    if comp.neutral:
        parts.append(
            f"유불리가 섞인 {unit} {len(comp.neutral)}: {_fmt_periods(comp.neutral, comp.unit)}"
            "(유리·불리 어느 쪽으로도 단정하지 말 것)"
        )
    _eun, _i, eul = _JOSA[unit]
    note = (
        f"신호가 있는 {unit}{eul} 결과의 무게로 나눈 것이다 — '{good} {unit}'{eul} '그 영역이 좋은 "
        f"{unit}'로 옮기지 말 것."
        if burden
        else "이 구분은 결과의 유불리이고, 사건이 일어날 가능성(강도 표현)과는 다른 값이다 — "
        "'신호가 강하다'를 '좋다'로 옮기지 말 것."
    )
    return head + " / ".join(parts) + f". {note} 후보가 없는 {unit}{_eun} 여기에 들지 않는다."


def side_directive(
    side: AskedSide, comp: SideComposition, *, has_asked_side: bool = True, burden: bool = False,
) -> str:
    """묻는 쪽에 맞춘 답 구성 지시 — 최종 지시문 가까이에 싣는다.

    Args:
        side: 묻는 쪽.
        comp: 기간 구성.
        has_asked_side: 유리·불리 쪽 질문에서 그 쪽으로 판정된 후보가 있는가.
        burden: 부담 사건 범위인가.
    """
    unit = _UNIT_KO[comp.unit]
    good, bad = _side_words(burden)
    eun, i, eul = _JOSA[unit]
    wa = "과" if unit == "달" else "와"
    if side == SIDE_OVERALL:
        return (
            "[답 구성 — 좋고 나쁨 전체를 묻는 질문] 첫 판단은 [기간 구성]으로 말한다("
            f"{good} {unit}{i} 더 많은 기간인지, {bad} {unit}{i} 더 많은 기간인지). 이어서 "
            f"{good} {unit}{wa} 조심할 {unit}{eul} 나눠 말할 것. [이벤트 후보]는 두 쪽에서 구성 "
            f"비율대로, 각 쪽 안에서 가능성이 높은 순으로 고른 것이다 — 후보에 실린 {unit}만 보고 "
            "기간 전체를 한쪽으로 판단하지 말 것."
        )
    if side in (SIDE_FAVORABLE, SIDE_UNFAVORABLE):
        fav = side == SIDE_FAVORABLE
        asked, other = (good, bad) if fav else (bad, good)
        if not has_asked_side:
            return (
                f"[답 구성 — {asked} 쪽을 묻는 질문] 이 기간 후보 가운데 {asked} 쪽으로 판정된 "
                f"{unit}{eun} 보이지 않는다 — 그 사실을 한 번만 말하고('기회가 없다'·'전혀 없다'로 "
                "쓰지 말 것), [이벤트 후보]를 가능성이 높은 순으로 말하되 각 "
                f"{unit}의 유불리를 그대로 밝힐 것."
            )
        detail = (
            "무엇이 어떤 형태로 들어오는지" if fav else "무엇을 조심해야 하는지(빌려주는 돈인지, "
            "투자·지출인지, 사람 사이의 마찰인지 등)"
        )
        return (
            f"[답 구성 — {asked} 쪽을 묻는 질문] [이벤트 후보]는 {asked} 쪽으로 판정된 후보를 "
            f"가능성이 높은 순으로 실은 것이다. 그 순서대로 {unit}{eul} 들고, {unit}마다 후보의 "
            f"'형태'·'해석'·'동반 신호' 줄에 있는 내용으로 {detail}를 구체적으로 말할 것(줄에 "
            f"없는 형태를 지어내지 말 것). {other} {unit}{eun} [기간 구성]의 이름으로 한 번만 짚고 "
            f"길게 풀지 말 것. 후보의 {unit}{i} [기간 구성]에서 다른 쪽에 있으면, 그 {unit}{eun} "
            "더 강한 신호가 반대쪽이라는 뜻이니 그 사실을 함께 말할 것."
        )
    if side == SIDE_EVENT_TIMING and burden:
        return (
            "[답 구성 — 일어날 시기를 묻는 질문] 가능성이 높은 순으로 시기를 들고, 시기마다 "
            f"[기간 구성]의 쪽({good}·{bad})을 함께 밝힐 것. 피하고 싶은 사건이므로 '추천하는 "
            "시기'로 맺지 말고, 조심할 시기와 가볍게 지나갈 시기를 나눠 맺을 것."
        )
    return ""


def recommend_line(
    ranked: Sequence[Any], ganji_by_period: dict[str, str] | None = None,
    side_of: SideOf | None = None,
) -> str:
    """사건 시기 질문의 추천 시기 줄 — 가능성이 높고 결과도 유리한 시기(엔진 확정).

    가능성 높은 시기가 모두 불리 쪽이면 두 가지(가능성이 높은 시기 / 결과가 유리한 시기 가운데
    가능성이 가장 높은 시기)를 나눠 적는다. 적을 시기가 없으면 빈 문자열. 부담 사건
    (`BURDEN_EVENT_KEYS`)에는 호출자가 이 줄을 싣지 않는다.
    """
    gj = ganji_by_period or {}

    def fmt(c: Any) -> str:
        period = str(getattr(c, "period", ""))
        return f"{period}({gj[period]})" if gj.get(period) else period

    tail = (
        " 답은 ① 사건이 일어날 가능성이 높은 시기(가능성 순) ② 그 시기마다 결과가 유리한지 "
        "부담인지 ③ '그래서 추천하는 시기는 ○○'의 순서로 맺을 것. 추천은 두 값을 함께 본 "
        "결과이지 성사·결과의 확정이 아니다."
    )
    of = side_of or candidate_side
    recs = recommended_candidates(ranked, of)
    if recs:
        return (
            f"{RECOMMEND_HEADER} 가능성이 높고 결과도 유리한 시기: "
            + " · ".join(fmt(c) for c in recs) + "." + tail
        )
    likely = [c for c in ranked if int(getattr(c, "score", 0)) >= RECOMMEND_MIN_SCORE]
    best_pos = next((c for c in ranked if of(c) == POS), None)
    if likely and best_pos is not None:
        return (
            f"{RECOMMEND_HEADER} 가능성이 높은 시기는 결과 쪽이 유리로 판정되지 않았다. 결과가 "
            f"유리한 시기 가운데 가능성이 가장 높은 것은 {fmt(best_pos)}(가능성은 더 낮다)."
            " 답은 ① 가능성이 높은 시기와 그 결과 쪽의 부담 ② 조건이 나은 시기를 나눠 말하고, "
            "'추천할 시기가 없다'고 쓰지 말 것. 추천은 성사·결과의 확정이 아니다."
        )
    return ""


#: 유리·불리 쪽을 물은 턴의 달 순위 머리말 — 순위는 사건 강도 순이라 묻는 쪽과 다른 달이 섞인다.
#: '누락 금지' 의무를 싣지 않는다(그 의무가 묻지 않은 쪽의 달을 답의 골자로 끌어올린다).
SIDE_RANK_HEADER = (
    "[유력 달 종합 — 시기 참고 자료. 이 순위는 사건의 강도 순이라 묻는 쪽과 다른 달이 섞여 "
    "있다: 답의 골자는 [기간 구성]과 [이벤트 후보]이며, 아래 달을 차례로 서술하지 말 것. "
    "달을 들 때는 아래의 우세 사건·유불리·주의를 그대로 함께 밝힐 것]"
)
#: 위 머리말의 연 단위 꼴 — 표의 줄이 해(세운)일 때("몇 년도에 돈이 들어올까?"). 줄은 해인데
#: 머리말이 '달'이라 적던 어긋남 교정(2027-01-01 후속 2).
SIDE_RANK_HEADER_YEAR = (
    "[유력 해 종합 — 시기 참고 자료. 이 순위는 사건의 강도 순이라 묻는 쪽과 다른 해가 섞여 "
    "있다: 답의 골자는 [기간 구성]과 [이벤트 후보]이며, 아래 해를 차례로 서술하지 말 것. "
    "해를 들 때는 아래의 우세 사건·유불리·주의를 그대로 함께 밝힐 것]"
)


__all__ = [
    "BURDEN_EVENT_KEYS",
    "COMPOSITION_HEADER",
    "FAVORABILITY_BAND",
    "NEG",
    "NEUTRAL",
    "POS",
    "RECOMMEND_CAP",
    "RECOMMEND_HEADER",
    "RECOMMEND_MIN_SCORE",
    "SIDE_EVENT_TIMING",
    "SIDE_FAVORABLE",
    "SIDE_NONE",
    "SIDE_OVERALL",
    "SIDE_RANK_HEADER",
    "SIDE_RANK_HEADER_YEAR",
    "SIDE_UNFAVORABLE",
    "AskedSide",
    "SideComposition",
    "SideOf",
    "asking_clause",
    "candidate_side",
    "composition_line",
    "is_burden_scope",
    "keep_recommended",
    "read_asked_side",
    "recommend_line",
    "recommended_candidates",
    "select_by_side",
    "side_composition",
    "side_directive",
    "side_with_nuance",
]
