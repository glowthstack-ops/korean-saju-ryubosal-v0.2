"""일주 장면 한마디 — 오늘의 운세 카드 아래 '이 일주는 이런 사람' 줄(docs/17 §41, 2026-12-01).

데굴님 결정("일주 장면은 오늘의 운세에도 사용할께"): 채팅·테마사주에 싣던 일주 장면 어휘
(`interpretations/ilju.json` 의 scenes·howToTreat·tease)를 오늘의 운세 60일주 카드에도 보인다.

원칙
- **오늘의 흐름이 아니라 그 일주의 평소 모습이다.** 카드 문장(선발·문장·LLM 교정·날짜 계약)과
  섞지 않고 카드 아래 따로 둔다 — 카드 본문은 캐시된 그대로다.
- 화면 말투에 맞춰 사전의 **표시용 줄**(dailyScenes·dailyHowToTreat, 해요체)을 쓴다. 놀림 줄은
  원문 그대로다. 문장을 코드로 바꿔 쓰지 않는다(사전에 있는 문장만 보인다).
- 같은 줄이 매일 보이지 않게 장면 줄과 놀림 줄을 날짜 서수로 돌린다(결정론). 일주마다 시작
  위치를 하나씩 밀어, 같은 날 모든 카드가 놀림 줄만 보이지 않게 한다.
- 2026-12-01(§43): 말맛 사전(`scene_bank.json`)의 그 일주·일간·일지 놀림 줄을 같은 회전에 넣는다.
  줄이 열 개 안팎으로 늘어 '더 보기'는 회전 순서로 이어지는 다음 세 줄만 싣는다.
- 2026-12-14(§49, 데굴님 "일주별 성향을 정리했던 결과를 중심으로 천간 혹은 지지별 공통 내용을
  덧붙이는 게 맞다"): **오늘 한 줄은 그 일주 고유 줄**(표시용 장면·일주 놀림·말맛 사전의
  `ilju:` 줄)에서만 돌린다. 일간·일지 공통 줄은 '더 보기'에만 싣고, 그 일주의 정리된 성향과
  어긋나는 공통 줄은 사전의 `dailySkip` 으로 그 일주 카드에서 뺀다. 종전에는 고유 줄과 공통
  줄을 한 회전에 섞어, 고유 줄이 얼굴로 나오는 날이 넷 중 하나쯤이었고 일주 성향과 반대인
  공통 줄이 그 일주의 말처럼 보였다.
- 2026-12-14(§50): 표시용 장면은 일주마다 **혼자 읽히는 두 문장**이다(속과 겉을 한 문장에 +
  맞물린 결과). 한 줄씩 떼어 보이므로 사전 lint 가 앞 문장에 기대는 머리말로 시작하는 줄을 막는다.
- 패널 요약 칸(§40)과 같은 방식으로 서비스가 응답 직전에 **현재 사전**으로 만들어 덧붙인다 —
  dict 버전·날짜 경계·스냅샷·Redis 보드와 무관하게 배포 즉시 보인다.
- 문체 전용 — 점수·판정·사건 선별·채팅·리포트에 관여하지 않는다.
"""

from __future__ import annotations

import json
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from saju_shared_types.daily_fortune import DailyIljuScene

#: 카드에서 '더 보기'로 펼치는 줄 수 상한 — 오늘 한 줄 + 이만큼.
MAX_MORE_LINES = 3

_ILJU_PATH = (
    Path(__file__).resolve().parents[3] / "dictionaries" / "interpretations" / "ilju.json"
)


@lru_cache(maxsize=1)
def load_ilju_items() -> tuple[dict[str, Any], ...]:
    """일주 사전(`interpretations/ilju.json`) 60항목을 甲子→癸亥 순으로 읽는다(프로세스 캐시)."""
    data: dict[str, Any] = json.loads(_ILJU_PATH.read_text(encoding="utf-8"))
    return tuple(data["items"])


def ilju_scene(item: dict[str, Any], index: int, the_date: date) -> DailyIljuScene | None:
    """일주 1개의 오늘 한마디 — 표시용 줄이 없는 항목은 None.

    Args:
        item: 일주 사전 항목(`ganji`·`dailyScenes`·`tease`·`dailyHowToTreat`).
        index: 60갑자 순번(0=甲子) — 일주마다 회전 시작 위치를 하나씩 민다.
        the_date: 보드 날짜 — 서수로 줄을 고른다(같은 날짜면 늘 같은 줄).

    Returns:
        오늘 보일 한 줄(그 일주 고유 줄 — 장면 줄 먼저, 놀림 줄 뒤 순서로 돈다)과 펼치면 보일 줄
        (일간·일지 공통 줄을 날짜로 돌린 `MAX_MORE_LINES` 줄. 공통 줄이 모자라면 이어지는 고유 줄).
    """
    scenes = [str(line) for line in item.get("dailyScenes") or []]
    if not scenes:
        return None
    tease = item.get("tease")
    ganji = str(item["ganji"])
    own: list[tuple[str, str]] = [("scene", line) for line in scenes]
    if tease:
        own.append(("tease", str(tease)))
    seen = {text for _kind, text in own}
    # 말맛 사전의 그 일주 줄(`ilju:`)은 고유 줄이다(§43) — 같은 회전에 넣는다.
    for extra in own_teases(ganji):
        if extra not in seen:
            seen.add(extra)
            own.append(("tease", extra))
    # 일간·일지 공통 줄은 덧붙임이다(§49) — 오늘 한 줄로는 쓰지 않는다.
    common = [text for text in common_teases(ganji) if text not in seen]
    turn = the_date.toordinal() + index
    pick = turn % len(own)
    kind, line = own[pick]
    more = [common[(turn + step) % len(common)] for step in range(min(MAX_MORE_LINES, len(common)))]
    # 공통 줄이 모자라면(말맛 사전을 껐을 때 등) 회전 순서로 이어지는 고유 줄로 채운다.
    for step in range(1, len(own)):
        if len(more) >= MAX_MORE_LINES:
            break
        more.append(own[(pick + step) % len(own)][1])
    treat = item.get("dailyHowToTreat")
    return DailyIljuScene(
        ilju=ganji,
        line=line,
        kind="tease" if kind == "tease" else "scene",
        more=more,
        how_to_treat=str(treat) if treat else None,
    )


def own_teases(ganji: str) -> list[str]:
    """말맛 사전에서 그 일주만의 오늘의 운세용 놀림(`ilju:<일주>` 줄, 사전 순서)."""
    from .scene_bank import daily_lines_for  # 지역 import — 순환 의존 회피

    return daily_lines_for("ilju", ganji)


def common_teases(ganji: str) -> list[str]:
    """말맛 사전에서 그 일주 카드에 덧붙이는 일간·일지 공통 놀림 — 일간 → 일지 순(중복 없이).

    그 일주의 정리된 성향과 어긋나 `dailySkip` 에 그 일주를 적은 줄은 빠진다(§49).
    일지 줄은 `branch:`(일지·월지 공통)와 `daybranch:`(일지 전용, 2026-12-03 검수) 둘 다 쓴다.
    """
    from .scene_bank import daily_lines_for  # 지역 import — 순환 의존 회피

    out: list[str] = []
    for prefix, key in (("stem", ganji[0]), ("branch", ganji[1]), ("daybranch", ganji[1])):
        for text in daily_lines_for(prefix, key, ilju=ganji):
            if text not in out:
                out.append(text)
    return out


def bank_teases(ganji: str) -> list[str]:
    """말맛 사전에서 그 일주 카드에 실릴 수 있는 놀림 전부 — 일주 → 일간 → 일지 순(중복 없이)."""
    own = own_teases(ganji)
    return [*own, *(text for text in common_teases(ganji) if text not in own)]


def stem_quips(stem: str) -> list[str]:
    """일간 탭 한마디 후보 — 말맛 사전의 그 일간 놀림 줄(사전 순서).

    일간 탭은 일주를 모르는 자리라 `dailySkip`(일주 카드 전용)을 적용하지 않는다.
    """
    from .scene_bank import daily_lines_for  # 지역 import

    return daily_lines_for("stem", stem)


def build_ilju_scenes(
    the_date: date, items: tuple[dict[str, Any], ...] | None = None,
) -> list[DailyIljuScene]:
    """그 날짜의 60일주 한마디 목록 — 표시용 줄이 있는 일주만(사전 순).

    Args:
        the_date: 보드 날짜.
        items: 일주 사전 항목(테스트 주입용). 생략하면 현재 사전을 읽는다.
    """
    source = load_ilju_items() if items is None else items
    out: list[DailyIljuScene] = []
    for index, item in enumerate(source):
        scene = ilju_scene(item, index, the_date)
        if scene is not None:
            out.append(scene)
    return out
