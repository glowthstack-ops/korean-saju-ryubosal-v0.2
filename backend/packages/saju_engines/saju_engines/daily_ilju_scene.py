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
        오늘 보일 한 줄과 펼치면 보일 나머지 줄. 장면 줄이 먼저, 놀림 줄이 마지막 순서다.
    """
    scenes = [str(line) for line in item.get("dailyScenes") or []]
    if not scenes:
        return None
    tease = item.get("tease")
    lines: list[tuple[str, str]] = [("scene", line) for line in scenes]
    if tease:
        lines.append(("tease", str(tease)))
    pick = (the_date.toordinal() + index) % len(lines)
    kind, line = lines[pick]
    treat = item.get("dailyHowToTreat")
    return DailyIljuScene(
        ilju=str(item["ganji"]),
        line=line,
        kind="tease" if kind == "tease" else "scene",
        more=[text for i, (_kind, text) in enumerate(lines) if i != pick],
        how_to_treat=str(treat) if treat else None,
    )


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
