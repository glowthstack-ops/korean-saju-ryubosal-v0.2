"""합격의 길 층 — 운 천간과 원국 천간 사이의 생·극으로 합격 쪽 결을 읽는다(2027-01-02).

배경(데굴님 제공 합격 당락 강의 문답, doc/v2_2/EXTERNAL_TEXT_GAP_PASS_PATH_LECTURE.md):
2027-01-01 '면접 보기 좋은 날'을 택일로 받으면서 기준이 없어 계약일 십성 표를 빌렸다. 데굴님
"면접날 관련은 다음 내용을 참고해" → 제안 승인 "그래 제안대로 진행해 / 3개이상이어야지 당연히 /
본래자리도 동일 규칙으로 잡아서 진행하자".

강의의 요지: 합격은 "생(生)이 되나 안 되나"로 본다. 그 해에 관성이 세지거나 생이 이어지면 되고,
천간에 드러난 글자가 운에서 온 글자에 꺼지면(막아 줄 글자가 천간에 없을 때) 안 된다. 지지에만 있는
글자는 꺼질 일이 없다. 관성이 없고 비겁이 많은 명식은 비겁이 식상을 생하는 길로 들어가고, 재성이
크고 관성이 약한 명식에 재성이 더 오면 붙더라도 일이 많은 자리다.

규칙(일진 천간·세운 천간·대운 천간에 같은 판정 — `judge_stem`):

| 운 천간 | 기본 | 명식 조건에 따른 갈래 |
|---|---|---|
| 관성 | 유리 | 원국 천간에 식상이 드러나 있고 인성 천간이 없으면 유리로 세지 않음(온 관성이 깨짐) |
| 식상 | 중립 | 원국 천간에 관성이 드러나 있고 인성 천간이 없으면 주의(드러난 관성이 꺼짐) |
| 식상 | 중립 | 관성 가시 글자 0 + 비겁 가시 글자 3 이상이면 유리(비겁 → 식상으로 생) |
| 재성 | 유리 | 재성 가시 글자 3 이상 + 관성 가시 글자 1 이하이면 유리로 세지 않음(일이 많은 자리) |
| 인성 | 유리 | — (질문자가 인용한 "관인을 보라"에서 온 것이라 근거가 가장 약하다) |
| 비겁 | 중립 | 강의에 없어 지어내지 않는다 |

- '천간에 드러남' = 연간·월간·시간(일간 제외). '가시 글자' = 천간 + 지지 본기(일간 제외) —
  십성다자 판정과 같은 셈(`love_type.group_visible_counts`).
- 꺼짐·깨짐은 천간끼리만 본다(강의: "밑에 있는 불은 상관이 없어요").
- 강의는 세운·대운 이야기다. 일진에 옮긴 것은 번역이다(`interview_day_fit`).
- 강의의 "떨어진다"는 옮기지 않는다 — 주의는 '더 챙겨야 하는 날·해'까지만 말한다(절대원칙 3·8).
- 서술·택일 전용이다. 사건 점수·합격 기류 표지·순위·당락 판정에 개입하지 않는다.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from saju_shared_types.constants import ten_god
from saju_shared_types.enums import Stem
from saju_shared_types.manse_result import ManseV2Result

from .hidden_latent_activation import luck_units
from .love_type import TEN_GOD_GROUP_KO, group_visible_counts

#: 비겁이 '많다'의 하한(가시 글자 수) — 데굴님 결정 2027-01-02 "3개이상이어야지 당연히".
PEER_RICH_MIN = 3
#: 재성이 '많다'의 하한과 관성이 '약하다'의 상한(가시 글자 수) — 십성다자 판정과 같은 3.
WEALTH_RICH_MIN = 3
OFFICER_WEAK_MAX = 1
#: 세운 줄 상한 — 넘으면 블록을 내지 않는다(합격 형태·시험운 주의 신호 층과 같은 값).
MAX_YEARS = 6

#: 면접 날 적합도의 천간 점수(±30 이 0~100 의 양 끝) — 유리는 계약일 표의 정관 값, 주의는 그 표의
#: 가장 큰 회피 값과 같게 두었다. 문헌 값이 아니라 설계값이다.
INTERVIEW_FAVOR_POINTS = 25.0
INTERVIEW_CAUTION_POINTS = -25.0
#: 면접 날 적합도의 가중 — 계약일 표의 천간 십성 0.45 : 지지 관계 0.35 를 합 1 로 맞춘 값(계약
#: 전용인 천간 오행 가점 0.2 는 쓰지 않는다).
INTERVIEW_STEM_WEIGHT = 0.5625
INTERVIEW_BRANCH_WEIGHT = 0.4375
_FIT_SCALE = 30.0

#: 판정 종류 → 쪽. favor = 유리, caution = 주의, flat = 유리로 세지 않음(사유는 남긴다).
_SIDE_OF: dict[str, str] = {
    "officer": "favor", "seal": "favor", "wealth": "favor", "peer_output": "favor",
    "officer_broken": "flat", "wealth_heavy": "flat", "output_quench": "caution",
}
_SIDE_KO: dict[str, str] = {"favor": "유리", "flat": "유리로 세지 않음", "caution": "주의"}

PASS_PATH_HEADER = (
    "[합격의 길 — 운 천간과 원국 천간의 생·극(엔진 판정 · 서술 전용 · 당락 판정 아님)] "
    "그 해의 운 천간이 이 명식에서 생(生)으로 이어지는지, 원국 천간에 드러난 글자를 극하는지로 "
    "본다. 지지에만 있는 글자는 이 판정에 넣지 않는다."
)
PASS_PATH_RULE = (
    "(위 줄은 합격·채용을 묻는 답에서 그 해의 결을 말하는 재료다. '유리' 줄은 '합격 쪽으로 글자가 "
    "이어지는 해'로, '주의' 줄은 '드러난 자리 글자가 눌리는 해라 평소보다 더 챙겨야 한다'로 말할 "
    "것 — 합격·불합격을 확정하지 말 것. '유리로 세지 않음' 줄은 적힌 까닭을 그대로 말할 것(재성이 "
    "많은 명식의 재성 해는 '붙더라도 일이 많은 자리이기 쉽다'). 대운 줄은 그 10년의 바탕이고 세운 "
    "줄은 그 해의 일이다. 줄이 실리지 않은 해를 두고 합격이 어렵다거나 걱정할 것이 없다고 말하지 "
    "말 것. 후보 줄의 점수·'합격 기류 있음' 표지와는 다른 층이니 이 줄로 점수를 바꿔 말하지 말 것. "
    "표기된 해·글자만 쓰고, 답에는 해마다 1~2문장으로 말할 것.)"
)
INTERVIEW_GRADE_NOTE = (
    "면접 날의 [추천]은 위 조건에 더해, 일진 천간이 원국 천간에 드러난 관성을 극하는 날(막아 줄 "
    "인성 천간이 없을 때)에는 붙지 않는다. 사유의 '면접 관점'은 일진 천간이 이 명식에서 생으로 "
    "이어지는지를 적은 것이다 — '유리'인 날을 먼저 권하고, '주의'인 날은 피하도록 말하되 그날 "
    "면접을 보면 떨어진다고 말하지 말 것."
)
INTERVIEW_ORDER_DIRECTIVE = (
    "(면접 날 고르기 답의 순서: 첫 문장은 표에서 권하는 날이다. 바로 이어서 [합격의 길] 줄이나 "
    "직업 후보 줄에 실린 그 해·그 달의 흐름을 1~2문장으로 말할 것 — 합격은 날보다 그 해·그 달의 "
    "흐름이 크고, 날은 그 흐름 안에서 조금 더 나은 날을 고르는 보조 기준이다. [합격의 길] 줄에 "
    "'주의'나 '유리로 세지 않음'이 있으면 빼놓지 말고 그 까닭과 더 챙길 것을 한 문장으로 알릴 것"
    "(떨어진다고 말하지 않는다).)"
)


@dataclass(frozen=True)
class PassPathChart:
    """명식의 합격의 길 조건 — 원국 천간에 드러난 글자와 십성군 가시 글자 수.

    Attributes:
        day_master: 일간.
        officer_stems: 연간·월간·시간 가운데 관성인 글자('丙(정관)' 꼴).
        output_stems: 같은 자리의 식상 글자.
        seal_stems: 같은 자리의 인성 글자.
        counts: 십성군(비겁·식상·재성·관성·인성) → 가시 글자 수(천간 + 지지 본기, 일간 제외).
    """

    day_master: str
    officer_stems: tuple[str, ...]
    output_stems: tuple[str, ...]
    seal_stems: tuple[str, ...]
    counts: Mapping[str, int]

    @property
    def officer_unguarded(self) -> bool:
        """관성이 천간에 드러나 있고 막아 줄 인성 천간이 없다."""
        return bool(self.officer_stems) and not self.seal_stems

    @property
    def output_unguarded(self) -> bool:
        """식상이 천간에 드러나 있고 그것을 누를 인성 천간이 없다."""
        return bool(self.output_stems) and not self.seal_stems

    @property
    def peer_path(self) -> bool:
        """관성 가시 글자가 없고 비겁이 많다 — 비겁이 식상을 생하는 길을 쓰는 명식."""
        return self.counts.get("관성", 0) == 0 and self.counts.get("비겁", 0) >= PEER_RICH_MIN

    @property
    def wealth_heavy(self) -> bool:
        """재성이 많고 관성이 약하다."""
        return (
            self.counts.get("재성", 0) >= WEALTH_RICH_MIN
            and self.counts.get("관성", 0) <= OFFICER_WEAK_MAX
        )


@dataclass(frozen=True)
class PassPathVerdict:
    """운 천간 하나의 판정.

    Attributes:
        stem: 운 천간.
        god: 일간 기준 십성.
        group: 십성군.
        kind: 판정 종류(`_SIDE_OF` 의 키) 또는 'neutral'.
        reason: 까닭 한 줄(글자·십성 표기 포함).
    """

    stem: str
    god: str
    group: str
    kind: str
    reason: str

    @property
    def side(self) -> str:
        """쪽 — favor(유리)·flat(유리로 세지 않음)·caution(주의)·neutral(줄 없음)."""
        return _SIDE_OF.get(self.kind, "neutral")

    @property
    def side_ko(self) -> str:
        """쪽의 한글 표기(neutral 은 빈 문자열)."""
        return _SIDE_KO.get(self.side, "")


def pass_path_chart(result: ManseV2Result) -> PassPathChart | None:
    """명식에서 합격의 길 조건을 읽는다(기둥이 없으면 None).

    시주 미상이면 시간을 뺀 연간·월간만 본다 — 가시 글자 수도 있는 기둥만 센다.
    """
    pil = result.pillars
    if pil is None or pil.day is None:
        return None
    exposed: dict[str, list[str]] = {"관성": [], "식상": [], "인성": []}
    for pos in ("year", "month", "hour"):
        pillar = getattr(pil, pos, None)
        if pillar is None:
            continue
        god = str(getattr(pillar, "stem_ten_god", "") or "")
        group = TEN_GOD_GROUP_KO.get(god, "")
        if group in exposed:
            exposed[group].append(f"{pillar.stem}({god})")
    return PassPathChart(
        day_master=str(pil.day_master),
        officer_stems=tuple(exposed["관성"]),
        output_stems=tuple(exposed["식상"]),
        seal_stems=tuple(exposed["인성"]),
        counts=dict(group_visible_counts(result)),
    )


def judge_stem(chart: PassPathChart, stem: str) -> PassPathVerdict | None:
    """운 천간 하나(일진·세운·대운)가 이 명식에서 어느 쪽인지 판정한다.

    Args:
        chart: 명식 조건(`pass_path_chart`).
        stem: 운 천간 한 글자.

    Returns:
        판정. 천간·일간을 읽지 못하면 None.
    """
    try:
        god = str(ten_god(Stem(chart.day_master), Stem(stem)))
    except ValueError:
        return None
    group = TEN_GOD_GROUP_KO.get(god, "")
    mark = f"{stem}({god})"
    kind, reason = "neutral", ""
    if group == "관성":
        if chart.output_unguarded:
            kind = "officer_broken"
            reason = (
                f"{mark}이 들지만 원국 천간의 {'·'.join(chart.output_stems)}이 그 글자를 극하고 "
                "막아 줄 인성 천간이 없다"
            )
        else:
            kind, reason = "officer", f"{mark} — 자리를 뜻하는 관성 글자가 세진다"
    elif group == "식상":
        if chart.officer_unguarded:
            kind = "output_quench"
            reason = (
                f"{mark}이 원국 천간에 드러난 {'·'.join(chart.officer_stems)}을 극하고 막아 줄 "
                "인성 천간이 없다"
            )
        elif chart.peer_path:
            kind = "peer_output"
            reason = (
                f"{mark} — 관성이 없고 비겁이 많은 명식(비겁 {chart.counts.get('비겁', 0)}개)이라 "
                "비겁이 식상을 생하는 길이 열린다"
            )
    elif group == "재성":
        if chart.wealth_heavy:
            kind = "wealth_heavy"
            reason = (
                f"{mark} — 재성이 많고 관성이 약한 명식(재성 {chart.counts.get('재성', 0)}개 · "
                f"관성 {chart.counts.get('관성', 0)}개)에 재성이 더 든다. 붙더라도 일이 많은 "
                "자리이기 쉽다"
            )
        elif chart.counts.get("관성", 0) > 0:
            kind, reason = "wealth", f"{mark} — 재성이 관성을 생한다"
        else:
            kind, reason = "wealth", f"{mark} — 재성 글자로 생이 이어진다"
    elif group == "인성":
        kind = "seal"
        reason = (
            f"{mark} — 인성이 관성과 이어진다" if chart.counts.get("관성", 0) > 0
            else f"{mark} — 인성 글자가 든다(원국에 관성 글자는 없다)"
        )
    return PassPathVerdict(stem=stem, god=god, group=group, kind=kind, reason=reason)


def _component(points: float) -> float:
    """점수(±) → 0~100(50 중립) 부분 점수 — 택일 십성 적합표와 같은 눈금."""
    return max(0.0, min(100.0, 50.0 + points * (50.0 / _FIT_SCALE)))


def interview_day_fit(verdict: PassPathVerdict | None, branch_relation_points: float) -> int:
    """면접 날 적합도(0~100) — 일진 천간의 쪽과 일지·월지의 합·충.

    Args:
        verdict: 일진 천간의 판정(None 이면 천간은 중립).
        branch_relation_points: 일진 지지와 원국 일지·월지의 합·충 점수 합(계약일 표의
            `branchRelations` 값 — 충 회피는 계약일과 같게 둔다).
    """
    side = verdict.side if verdict is not None else "neutral"
    stem_points = (
        INTERVIEW_FAVOR_POINTS if side == "favor"
        else INTERVIEW_CAUTION_POINTS if side == "caution" else 0.0
    )
    fit = (
        INTERVIEW_STEM_WEIGHT * _component(stem_points)
        + INTERVIEW_BRANCH_WEIGHT * _component(branch_relation_points)
    )
    return max(0, min(100, round(fit)))


def interview_day_note(verdict: PassPathVerdict | None) -> str | None:
    """면접 날 표 사유 한 줄('면접 관점(유리): …'). 중립이면 None."""
    if verdict is None or verdict.side == "neutral":
        return None
    return f"면접 관점({verdict.side_ko}): {verdict.reason}"


def _chart_line(chart: PassPathChart) -> str:
    """명식 조건 줄 — 원국 천간에 드러난 글자와 해당하는 갈래."""
    def _show(stems: Sequence[str]) -> str:
        return "·".join(stems) if stems else "없음"

    parts = [
        f"원국 천간(일간 {chart.day_master} 제외): 관성 {_show(chart.officer_stems)} / "
        f"식상 {_show(chart.output_stems)} / 인성 {_show(chart.seal_stems)}"
    ]
    if chart.peer_path:
        parts.append(
            f"관성 글자가 없고 비겁이 {chart.counts.get('비겁', 0)}개 — 비겁이 식상을 생하는 "
            "길을 쓰는 명식"
        )
    if chart.wealth_heavy:
        parts.append(
            f"재성 {chart.counts.get('재성', 0)}개 · 관성 {chart.counts.get('관성', 0)}개 — "
            "재성이 많고 관성이 약한 명식"
        )
    return " · ".join(parts)


def pass_path_block(
    result: ManseV2Result, periods: Sequence[tuple[str, str]],
) -> list[str]:
    """합격의 길 블록(채팅 말미·리포트 기간 섹션 공용) — 실을 줄이 없으면 빈 목록.

    Args:
        result: 본인 명식.
        periods: (기간 라벨, 운 간지) — `hidden_latent_activation.luck_units` 와 같은 약속. 그
            기간이 속한 대운과 세운의 천간만 본다(월운은 보지 않는다).

    Returns:
        머리말 + 명식 조건 줄 + 대운 줄·세운 줄(중립이 아닌 것만, 대운 먼저·시점 순) + 사용 규칙.
        세운 해가 `MAX_YEARS` 를 넘거나 실을 운 줄이 없으면 빈 목록.
    """
    chart = pass_path_chart(result)
    if chart is None or not periods:
        return []
    units = luck_units(result, list(periods))
    years = sorted((u for u in units if u.layer == "sewoon"), key=lambda u: u.label)
    if not years or len(years) > MAX_YEARS:
        return []
    lines: list[str] = []
    daewoon = sorted((u for u in units if u.layer == "daewoon"), key=lambda u: u.label)
    for name, group in (("대운", daewoon), ("세운", years)):
        for u in group:
            verdict = judge_stem(chart, u.ganji[:1]) if len(u.ganji) >= 2 else None
            if verdict is None or verdict.side == "neutral":
                continue
            lines.append(f"{name} {u.label} {u.ganji} [{verdict.side_ko}]: {verdict.reason}")
    if not lines:
        return []
    return [PASS_PATH_HEADER, _chart_line(chart), *lines, PASS_PATH_RULE]


__all__ = [
    "INTERVIEW_GRADE_NOTE", "INTERVIEW_ORDER_DIRECTIVE", "MAX_YEARS", "PASS_PATH_HEADER",
    "PASS_PATH_RULE", "PEER_RICH_MIN", "PassPathChart", "PassPathVerdict", "interview_day_fit",
    "interview_day_note", "judge_stem", "pass_path_block", "pass_path_chart",
]
