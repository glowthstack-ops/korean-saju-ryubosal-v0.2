"""성사 뒤 번복 주의 층 — 세운 천간 상관이 월운 천간 정관을 극하는 달을 알린다(2027-01-01).

배경(데굴님 제공 실사례 대조, doc/WORKLOG.md 2027-01-01 '실사례 대조' 항목): 2026 丙午년 庚子월에
합격한 乙 일간 명식이 같은 달 말일에 합격 취소 통보를 받았다. 엔진은 그 달의 취업·합격 후보를
유리 쪽으로 내고 '지연·보류' 표지까지 붙였지만, 세운 상관(丙)이 월운 정관(庚)을 극하는 관계는
법적 갈등 후보의 근거로만 쓰이고 합격 후보에는 이어지지 않았다. 데굴님 "E도 진행해줘".

- 판정은 간지 둘뿐이다 — 그 달이 속한 절기년의 세운 천간이 일간 기준 상관이고, 그 달의 월운
  천간이 정관일 때 선다. 자리·합격을 뜻하는 글자(정관)가 들어오는 달에 그것을 치는 글자(상관)가
  그 해의 천간으로 걸려 있는 모양이다(통설 "傷官見官 為禍百端" — 관을 보는 때에 상관이 함께 서면
  자리에 탈이 난다). 상관 세운은 열 해에 한 번이고 그 해마다 정관 달이 1~2달 있다 — 60년 × 일간
  10개에서 7,200달 중 72달(1.0%).
- 대운·원국의 상관, 지지의 상관·정관은 보지 않는다(잰 것은 세운 천간 × 월운 천간뿐이다).
  시험운 주의 신호 층의 상관 예외(원국에 정인이 드러나면 세지 않음)도 넣지 않았다 — 근거가 된
  명식이 원국에 정인이 드러나 있는데도 일이 났다.
- 후보 줄 표지·점수에 넣지 않고 서술 블록으로만 싣는다 — "합격 기류는 '있다'만 표지한다, 불리
  쪽은 서술 블록으로 따로 싣는다"는 기존 결정(2026-11-11·2026-12-19)을 따른다. 무작위 150명식
  × 6년에서 이 달에 취업·합격 후보가 유리 쪽으로 선 비율(24.8%)은 전체 달(24.2%)과 같았다 —
  지금 점수는 이 관계를 합격 후보에 어느 쪽으로도 반영하지 않는다.
- 번복을 기록한 사례가 없어 적중률은 재지 못했다. 그래서 '뒤집힌다'가 아니라 '확정 절차가 끝날
  때까지 더 챙길 달'로만 말한다(절대원칙 3 — 당락·합격 취소를 확정하지 않는다).
- 서술 전용이다 — 점수·순위·시기·합격 기류 표지·당락 판정에 개입하지 않는다.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from saju_manse_analysis.luck.luck_calendar import sewoon_year_of

from saju_manse_core.calendar.sexagenary_cycle import year_ganzi
from saju_shared_types.constants import ten_god
from saju_shared_types.enums import Stem
from saju_shared_types.manse_result import ManseV2Result

_HURT = "상관"
_OFFICER = "정관"

OFFER_REVERSAL_HEADER = (
    "[성사 뒤 번복 주의 — 세운 상관 × 월운 정관(엔진 판정 · 서술 전용 · 불합격 판정 아님)] "
    "자리·합격을 뜻하는 글자(정관)가 월운 천간으로 드는 달에, 그 글자를 치는 글자(상관)가 그 해 "
    "세운 천간으로 걸려 있는 달이다."
)
OFFER_REVERSAL_RULE = (
    "(위 줄이 실린 달에 합격·채용·승진·자리 제안 쪽 후보가 함께 있으면, 그 소식을 먼저 말하고 "
    "이어서 '확정 절차(서류·계약·입사일)가 끝날 때까지 마음을 놓지 말고, 말·기록·평판 문제로 일이 "
    "뒤집히지 않게 더 챙겨야 하는 달'이라고 분명히 덧붙일 것. 불합격·탈락·취소가 일어난다고 말하지 "
    "말 것 — "
    "뒤집힐 수 있어 더 챙겨야 한다는 뜻이다. 그 달에 그런 후보가 없으면 이 줄을 근거로 합격·제안 "
    "소식을 지어내지 말 것. 줄이 실리지 않은 달을 두고 '뒤집힐 일이 없다'고 말하지 말 것. 표기된 "
    "달·글자만 쓰고, 답에는 달마다 1~2문장으로 말할 것.)"
)


@dataclass(frozen=True)
class OfferReversalMonth:
    """세운 천간 상관이 월운 천간 정관을 극하는 달 한 건.

    Attributes:
        label: 절기월 라벨('YYYY-MM').
        month_ganji: 월운 간지.
        year: 그 달이 속한 절기년.
        year_ganji: 그 해의 세운 간지.
    """

    label: str
    month_ganji: str
    year: int
    year_ganji: str

    @property
    def line(self) -> str:
        """블록에 싣는 줄 — 관계 사실과 그 달에 챙길 것."""
        return (
            f"월운 {self.label} {self.month_ganji} ↔ 세운 {self.year_ganji} {self.year}년: "
            f"세운 천간 {self.year_ganji[0]}(상관)이 월운 천간 {self.month_ganji[0]}(정관)을 "
            "극한다 — 합격·채용·승진 소식이 오더라도 확정되기 전에 조건이 바뀌거나 뒤집힐 수 "
            "있어, 확정 절차가 끝날 때까지 더 챙겨야 하는 달이다."
        )


def offer_reversal_months(
    result: ManseV2Result, periods: Sequence[tuple[str, str]],
) -> list[OfferReversalMonth]:
    """기간 라벨 가운데 세운 상관 × 월운 정관이 서는 달(라벨 순, 중복 제거).

    Args:
        result: 본인 명식(일간).
        periods: (기간 라벨, 운 간지). 'YYYY-MM' 라벨과 그 월운 간지만 본다 — 연 라벨과 간지가
            빈 달은 건너뛴다. 절기월 1월은 앞 해의 세운을 본다(`sewoon_year_of`).

    Returns:
        성립한 달 목록. 명식의 기둥이 없으면 빈 목록.
    """
    if result.pillars is None:
        return []
    day_master = Stem(result.pillars.day_master)
    seen: set[str] = set()
    out: list[OfferReversalMonth] = []
    for label, ganji in sorted(periods):
        if len(label) != 7 or len(ganji) < 2 or label in seen:
            continue
        seen.add(label)
        year = sewoon_year_of(label)
        if year is None:
            continue
        try:
            month_god = str(ten_god(day_master, Stem(ganji[0])))
        except ValueError:
            continue
        if month_god != _OFFICER:
            continue
        year_stem, year_branch = year_ganzi(year)
        if str(ten_god(day_master, year_stem)) != _HURT:
            continue
        out.append(OfferReversalMonth(
            label=label, month_ganji=ganji[:2], year=year,
            year_ganji=f"{year_stem.value}{year_branch.value}",
        ))
    return out


def offer_reversal_block(
    result: ManseV2Result, periods: Sequence[tuple[str, str]],
) -> list[str]:
    """성사 뒤 번복 주의 블록(채팅 말미·리포트 기간 섹션 공용) — 실을 달이 없으면 빈 목록.

    Args:
        result: 본인 명식.
        periods: (기간 라벨, 운 간지). 달 라벨만 본다.

    Returns:
        머리말 + 달 줄 + 사용 규칙.
    """
    months = offer_reversal_months(result, periods)
    if not months:
        return []
    return [OFFER_REVERSAL_HEADER, *(m.line for m in months), OFFER_REVERSAL_RULE]


__all__ = [
    "OFFER_REVERSAL_HEADER", "OFFER_REVERSAL_RULE", "OfferReversalMonth",
    "offer_reversal_block", "offer_reversal_months",
]
