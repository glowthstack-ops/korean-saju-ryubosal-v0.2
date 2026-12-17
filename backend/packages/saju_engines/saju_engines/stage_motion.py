"""대운 활동 방향 — 일간 기준 12운성을 운 흐름과 활동 방식에 싣는 공용 층(2026-12-17 데굴님 결정).

규격: doc/v2_2/TWELVE_STAGE_MOTION.md.

데굴님: "인생 그래프에 태어난 계절에 맞춰 넣었던 운의 가중치는 사실 대운에서의 12운성의 운동성
에너지였다." · 같은 날 정정 "기존 조후+억부는 그대로 유지하고, 인생 전체를 4계절로 두고 그 점수를 운
흐름에 반영했던 그걸 12운성으로 바꾸자." — 용신으로 본 운 점수(`luck_score`, 억부·조후 용신 판정)는
그대로 두고, 인생 그래프 흐름에 평균으로 더하던 운 지지 사계절 온도 점수(`luck/climate.py`) 자리에
12운성 높이를 넣는다.

함께 받은 글의 요지는 12운성이 **활동하는 방식**도 말한다는 것이다 — 태에서 제왕까지는 밖으로·사람들
속에서·몸으로 하는 활동이 늘고, 쇠에서 절까지는 안으로·혼자·정신으로 하는 활동이 는다.

이 모듈이 정하는 것:

- 높이(−1~+1)와 쪽(밖 `out` / 안 `in`) — 엔진이 이미 쓰는 12운성 이름(양간 순행·음간 역행,
  `twelve_unseong`)에 사전 `interpretations/stage_motion_text.json` 의 값을 붙인다. 12운성을 다시
  계산하지 않는다.
- 운 흐름 값(`blend_score`) — 운 점수와 12운성 높이의 평균. 그 부호가 흐름 두 패턴(좋은 흐름/힘든
  흐름)이고 인생 그래프의 대운 칸 배경색·굵은 선과 서술 블록이 같은 값을 쓴다.
- 직전 구간 대비 활동 방식 변화(`shift_key`) — 단계 이름의 순서가 아니라 **실제 높이 차이**로
  정한다. 12운성을 시간 순으로 거꾸로 밟는 명식이 절반이라(음간·순행 대운, 양간·역행 대운) 이름
  순서로 말하면 그림과 반대로 말하게 된다.
- 쪽 × 흐름 네 칸 문구(`quadrant_text`).

서술·그래프 전용 — 사건 점수(`twelve_stage_modifier`)·후보 선별·용신 판정에 관여하지 않는다. 문구는
사전에서 고르기만 한다. 블록 플래그 `SAJU_STAGE_MOTION_ENABLED`.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any

from saju_shared_types.manse_result import ManseV2Result

from . import period_v2_config

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"
#: 직전 구간 대비 높이 차이가 이 값 이하이면 '비슷하다'(인생 그래프 추세 라벨과 같은 값).
SHIFT_EPS = 0.1
#: 블록에 세운 줄을 싣는 창 길이 상한(해) — 테마 기간 섹션·채팅 평생 창의 기본값.
MOTION_BLOCK_MAX_YEARS = 6
#: 총운 대운별 페이지의 세운 줄 상한(한 대운의 십 년).
MOTION_BLOCK_DECADE_YEARS = 10
#: 채팅의 시점 질문·십 년 흐름 창의 세운 줄 상한 — '앞으로 10년'은 올해를 포함해 11해다.
MOTION_BLOCK_DIGEST_YEARS = 12
_SIDE_SHORT: dict[str, str] = {"out": "밖", "in": "안"}


@dataclass(frozen=True)
class StageMotion:
    """12운성 한 단계의 활동 방향 값.

    Attributes:
        stage: 12운성 한글 이름(엔진 값).
        height: 높이(−1~+1) — 위일수록 밖에서 움직이는 활동, 아래일수록 안에서 다지는 활동.
        side: 쪽 — ``out``(밖에서 움직이는 때) 또는 ``in``(안에서 다지는 때).
    """

    stage: str
    height: float
    side: str


@lru_cache(maxsize=4)
def _texts(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, Any]:
    """사전 원문(캐시)."""
    path = dictionaries_dir / "interpretations" / "stage_motion_text.json"
    data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
    return data


@lru_cache(maxsize=4)
def _stage_table(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, StageMotion]:
    """12운성 이름 → 활동 방향 값(캐시)."""
    return {
        str(it["stage"]): StageMotion(str(it["stage"]), float(it["height"]), str(it["side"]))
        for it in _texts(dictionaries_dir)["stages"]
    }


def stage_motion(stage: str | None) -> StageMotion | None:
    """12운성 이름 → 활동 방향 값. 이름이 비었거나 사전에 없으면 None."""
    return _stage_table().get(str(stage or ""))


def shift_key(prev_height: float | None, height: float) -> str | None:
    """직전 구간 대비 변화 키 — ``up``·``down``·``flat``. 직전 구간이 없으면 None.

    Args:
        prev_height: 직전 구간의 높이(없으면 None).
        height: 이 구간의 높이.
    """
    if prev_height is None:
        return None
    delta = height - prev_height
    if delta > SHIFT_EPS:
        return "up"
    if delta < -SHIFT_EPS:
        return "down"
    return "flat"


#: 흐름 두 패턴의 화면·프롬프트 표기.
FLOW_KO: dict[str, str] = {"good": "좋은 흐름", "hard": "힘든 흐름"}


def blend_score(score: float, height: float | None) -> float:
    """운 흐름 값 — 용신으로 본 운 점수와 12운성 높이의 평균. 12운성 미상이면 운 점수 그대로.

    종전(2026-11-08)에는 같은 자리에 운 지지 사계절 온도 점수를 평균했다. 설명용 산술이며 운 점수
    자체(`luck_score`)는 바꾸지 않는다.

    Args:
        score: 구간의 운 점수(`luck_score`).
        height: 그 구간 12운성의 높이(−1~+1). 미상이면 None.
    """
    return round(score, 3) if height is None else round((score + height) / 2.0, 3)


def flow_key(flow: float) -> str:
    """흐름 두 패턴 — 운 흐름 값(`blend_score`) 0 이상 ``good`` / 미만 ``hard``."""
    return "good" if flow >= 0 else "hard"


def side_label(side: str) -> str:
    """쪽 라벨(사전 값) — '밖에서 움직이는 때' / '안에서 다지는 때'."""
    return str(_texts()["sides"][side]["label"])


def quadrant_text(side: str, flow: float) -> str:
    """쪽 × 흐름 네 칸 문구(사전 값). ``flow`` 는 운 흐름 값(`blend_score`)."""
    return str(_texts()["quadrants"][f"{side}_{flow_key(flow)}"])


def shift_text(key: str) -> str:
    """직전 대운 대비 변화 문구(사전 값)."""
    return str(_texts()["shifts"][key])


def graph_header() -> str:
    """인생 그래프 해설 블록의 머리말(사전 값)."""
    return str(_texts()["graphHeader"])


def _pre_daewoon_stage(result: ManseV2Result) -> tuple[str, StageMotion] | None:
    """첫 대운 전 유년(월주)의 (간지, 활동 방향) — 일간 기준 월지 12운성. 산출 불가면 None."""
    from saju_manse_core.pillars.twelve_unseong import twelve_unseong  # 지역 import
    from saju_shared_types.enums import Branch, Stem

    p = result.pillars
    if p is None:
        return None
    try:
        name = twelve_unseong(Stem(str(p.day.stem)), Branch(str(p.month.branch)))
    except ValueError:
        return None
    motion = stage_motion(name)
    if motion is None:
        return None
    return f"{p.month.stem}{p.month.branch}", motion


def daewoon_motion_lines(
    result: ManseV2Result,
    start_year: int,
    end_year: int,
    *,
    max_years: int = MOTION_BLOCK_MAX_YEARS,
) -> list[str]:
    """[start_year, end_year] 창을 지나는 대운의 활동 방향 블록 — 대운 줄 + (짧은 창이면) 세운 줄.

    대운마다 12운성·쪽·흐름 라벨(운 점수와 12운성 높이를 합친 값의 부호 — 인생 그래프의 대운 칸
    배경색과 같은 값)·네 칸 문구·직전 대운 대비 변화와 그 단계의 방식 한 줄(기존 12운성 사전의 운
    유입 문장)을 싣는다. 창이 ``max_years`` 해 이하이면 그 해들의 세운 12운성도 대운 줄 아래에
    한 줄로 붙인다 — 대운이 배경이고 세운은 그 위의 오르내림이다.

    Args:
        result: 대운표가 있는 만세 결과.
        start_year, end_year: 질문·페이지 창(연, 양끝 포함).
        max_years: 세운 줄을 싣는 창 길이 상한(해). 넘으면 대운 줄만 싣는다.

    Returns:
        머리말 + 줄 목록. 플래그 OFF·대운표 없음·창과 겹치는 대운 없음이면 빈 목록.
    """
    if not period_v2_config.STAGE_MOTION_ENABLED:
        return []
    lc = result.luck_cycles
    if lc is None or not lc.daewoon_table or end_year < start_year:
        return []
    from .chart_interpretation import incoming_stage_note  # 지역 import — 순환 의존 회피

    day_master = str(result.pillars.day.stem) if result.pillars is not None else ""
    cur = lc.current_daewoon_index
    with_years = end_year - start_year + 1 <= max_years
    pre = _pre_daewoon_stage(result) if lc.daewoon_table[0].start_age > 0 else None
    prev: tuple[str, StageMotion] | None = pre
    prev_is_pre = pre is not None
    lines: list[str] = []
    for dw in lc.daewoon_table:
        motion = stage_motion(dw.twelve_unseong)
        if motion is None:
            prev, prev_is_pre = None, False
            continue
        y0, y1 = dw.approx_start_date.year, dw.approx_end_date.year - 1
        if y1 >= start_year and y0 <= end_year:
            tag = (
                "" if cur is None
                else " [현재]" if dw.index == cur
                else " [지남]" if dw.index < cur
                else " [예정]"
            )
            flow = blend_score(float(dw.luck_score), motion.height)
            parts = [
                f"{motion.stage} — {side_label(motion.side)}",
                f"[{FLOW_KO[flow_key(flow)]}] {quadrant_text(motion.side, flow)}",
            ]
            key = shift_key(prev[1].height, motion.height) if prev is not None else None
            if key is not None and prev is not None:
                # '직전 대운보다 …' 문구의 비교 대상을 밝힌다(첫 대운은 월주를 운처럼 본 유년).
                ref = (
                    f"대운 전 유년 월주 {prev[0]} {prev[1].stage}" if prev_is_pre
                    else f"직전 대운 {prev[0]} {prev[1].stage}"
                )
                parts.append(f"{shift_text(key)}({ref})")
            lines.append(
                f"- 대운 {dw.ganji}({y0}–{y1}년, {dw.start_age}–{dw.start_age + 9}세){tag} "
                f"〈{dw.luck_label or '역할 미상'}〉: " + " · ".join(parts)
            )
            note = incoming_stage_note(day_master, dw.ganji)
            if note:
                lines.append(f"  · 이 단계의 방식: {note}")
            if with_years:
                cells = []
                for p in dw.sewoon:
                    if not p.label[:4].isdigit():
                        continue
                    y = int(p.label[:4])
                    ym = stage_motion(p.twelve_unseong)
                    if ym is None or not (max(start_year, y0) <= y <= min(end_year, y1)):
                        continue
                    other = "·대운과 다른 쪽" if ym.side != motion.side else ""
                    cells.append(f"{y}년 {p.ganji} {ym.stage}({_SIDE_SHORT[ym.side]}{other})")
                if cells:
                    lines.append("  · 이 대운 위의 세운: " + " / ".join(cells))
        prev, prev_is_pre = (dw.ganji, motion), False
    if not lines:
        return []
    return [str(_texts()["blockHeader"]), *lines]


__all__ = [
    "FLOW_KO",
    "MOTION_BLOCK_DECADE_YEARS",
    "MOTION_BLOCK_DIGEST_YEARS",
    "MOTION_BLOCK_MAX_YEARS",
    "SHIFT_EPS",
    "StageMotion",
    "blend_score",
    "daewoon_motion_lines",
    "flow_key",
    "graph_header",
    "quadrant_text",
    "shift_key",
    "shift_text",
    "side_label",
    "stage_motion",
]
