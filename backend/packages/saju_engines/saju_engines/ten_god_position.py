"""십성 자리 층 — 같은 십성도 천간에 있느냐 지지에 있느냐로 나타나는 모습이 다르다(2026-12-25).

배경(데굴님 제공 글 '천간·지지에 있으면 좋은/안 좋은 십성' 대조, doc/WORKLOG.md 2026-12-25): 천간의
글자는 겉으로 드러나 남에게 보이고, 지지의 글자는 안에 놓여 속에서 작동한다. 종전에는 이 구분이
간지론 직업 층의 관성 위치 3종과 '연·월 천간 겁재'에만 있었다. 이 모듈은 글에 적힌 8칸을 원국의
글자에 붙여 싣는다.

| 자리 | 십성 | 모습 |
|---|---|---|
| 천간 | 정관 | 직업·명예가 겉으로 보인다 |
| 천간 | 상관 | 말솜씨·재주가 겉에 나와 주목받는다 |
| 천간 | 겁재 | 경쟁심이 얼굴에 드러난다(주의형) |
| 천간 | 정재·편재 | 남에게 보이는 재물 |
| 지지 | 정재·편재 | 보이지 않는 안쪽 재물 |
| 지지 | 정인 | 아래에서 일간을 받친다 |
| 지지 | 상관 | 들이받고 싶은 마음이 안에 깔린다 |
| 지지 | 정관·편관 | 직접 일해야 하는 환경이 깔린다 |

원칙:
- 자리 기준은 기존 '드러난 글자'와 같다 — 천간 = 연·월·시 천간(일간 제외), 지지 = 네 지지의 본기
  (지장간 중기·여기 제외). 새 임계·새 판정은 없다.
- 원국 전용이다 — 운으로 든 글자에는 붙이지 않는다(글이 원국을 말한다).
- 글에 적힌 십성만 쓴다 — 정관 줄을 편관에, 상관 줄을 식신에, 겁재 줄을 비견에, 정인 줄을 편인에
  넓히지 않는다.
- 원문의 '좋은/안 좋은' 표지는 싣지 않는다 — 길흉은 용신·기신 역할이 정한다(판정 우선순위 원칙).
  명식의 99.6%가 한 줄 이상 해당하는 흔한 조건이라(표본 2,000명식, 평균 3.1줄 — 지지 관성 59%·
  지지 재성 54%·천간 재성 49%) 결과로 확정하지 않는다.
- 같은 십성이 천간과 지지에 다 있으면 두 줄을 각 글자의 것으로 따로 싣는다(재성 약 27%).
- 있는 글자만 싣는다 — 줄이 없는 십성·자리를 '없다'고 선언하지 않는다. 시주를 모르면 확인된
  기둥의 글자만 본다.
- 서술 전용이다 — 점수·순위·시기·성립 판정에 개입하지 않는다.
"""

from __future__ import annotations

import json
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from saju_shared_types.manse_result import ManseV2Result

from .ten_god_element import GROUP_NAMES, topic_groups

_DICT_PATH = (
    Path(__file__).resolve().parents[3]
    / "dictionaries" / "interpretations" / "ten_god_position_text.json"
)

_PILLAR_KO: dict[str, str] = {"year": "연", "month": "월", "day": "일", "hour": "시"}
_SUFFIX: dict[str, str] = {"stem": "간", "branch": "지"}


@dataclass(frozen=True)
class PositionFact:
    """원국에서 성립한 십성 자리 1칸.

    Attributes:
        position: 'stem'(천간) 또는 'branch'(지지 본기).
        group: 그 십성의 십성군 이름(재성·관성·식상·인성·비겁).
        label: 줄 머리("천간에 드러난 재성").
        spots: 해당 글자 자리 — "월간 丙(정재)" 꼴, 연 → 월 → 일 → 시 순.
        text: 사전 문구.
    """

    position: str
    group: str
    label: str
    spots: tuple[str, ...]
    text: str

    @property
    def line(self) -> str:
        """프롬프트 한 줄 — "- 월간 丙(정재) — 천간에 드러난 재성: …"."""
        return f"- {'·'.join(self.spots)} — {self.label}: {self.text}"


@lru_cache(maxsize=1)
def _dictionary() -> dict:
    """십성 자리 사전(프로세스 캐시)."""
    data: dict = json.loads(_DICT_PATH.read_text(encoding="utf-8"))
    return data


def position_facts(result: ManseV2Result) -> list[PositionFact]:
    """원국에서 성립한 십성 자리 칸 — 사전 순서(천간 4칸 → 지지 4칸). 성립한 칸이 없으면 빈 목록.

    Args:
        result: 대상 명식. 시주가 없으면 확인된 세 기둥의 글자만 본다.

    Returns:
        성립한 칸 목록. 한 칸에 글자가 여럿이면 `spots` 에 모두 싣는다.
    """
    pillars = result.pillars
    if pillars is None:
        return []
    out: list[PositionFact] = []
    for item in _dictionary()["items"]:
        position = str(item["position"])
        gods = set(item["tenGods"])
        spots: list[str] = []
        for name in ("year", "month", "day", "hour"):
            pillar = getattr(pillars, name)
            if pillar is None or (position == "stem" and name == "day"):
                continue  # 일간은 십성이 아니다
            if position == "stem":
                glyph, god = str(pillar.stem), str(pillar.stem_ten_god)
            else:
                glyph, god = str(pillar.branch), str(pillar.branch_main_ten_god)
            if god in gods:
                spots.append(f"{_PILLAR_KO[name]}{_SUFFIX[position]} {glyph}({god})")
        if spots:
            out.append(PositionFact(
                position=position, group=str(item["group"]), label=str(item["label"]),
                spots=tuple(spots), text=str(item["text"]),
            ))
    return out


def position_block(
    result: ManseV2Result,
    domain: str | None,
    *,
    event_key: str | None = None,
    groups: Sequence[str] | None = None,
    all_groups: bool = False,
) -> list[str]:
    """십성 자리 블록(채팅 말미·리포트 성향 섹션 공용) — 실을 줄이 없으면 빈 목록.

    대상 군은 십성의 오행 결 블록과 같은 표를 쓴다(`ten_god_element.topic_groups` — 재물 = 재성,
    직업 = 관성·식상, 사업 = 재성·식상, 학업 = 인성). 관계·건강·이사 질문과 종합 질문은 주제 군이
    없어 블록을 내지 않는다. 성향을 묻는 질문은 `all_groups` 로 해당 줄 전부를 싣는다.

    Args:
        result: 대상 명식.
        domain: 질문·섹션 도메인 값.
        event_key: 의도 사건 키(없으면 None) — 사업 사건이면 재성·식상.
        groups: 주제 십성군(한글 이름)을 직접 정한다(총운 F-06c = 관성·식상·재성). 주면
            domain·event_key 는 보지 않는다. 모르는 이름이 섞이면 빈 목록.
        all_groups: 참이면 다섯 군 모두(성향 질문). groups 보다 앞선다.

    Returns:
        머리말 + 칸별 줄 + 사용 규칙. 칸별 줄이 없으면 빈 목록.
    """
    topics: tuple[str, ...] | None
    if all_groups:
        topics = GROUP_NAMES
    elif groups is not None:
        topics = tuple(groups) if all(g in GROUP_NAMES for g in groups) else None
    else:
        topics = topic_groups(domain, event_key)
    if not topics:
        return []
    facts = [f for f in position_facts(result) if f.group in topics]
    if not facts:
        return []
    data = _dictionary()
    return [str(data["header"]), *(f.line for f in facts), str(data["rule"])]


__all__ = ["PositionFact", "position_block", "position_facts"]
