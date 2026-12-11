"""교운 방향 조언 — 외부 강의 「길흉은 혼자 오지 않는다」 번역층(2026-10-29 데굴님 결정).

대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_DAEWOON_TURN.md.

- 방향: 앞 대운 역할 좋음(강한·부분 용신운) → 다음 나쁨(강한·부분 기신운) = 과열·무리한 확장 경계,
  나쁨 → 좋음 = 마지막 고비는 길지 않으니 준비. 혼합·평운·트리거운은 방향 판정에서 뺀다(결정 3).
- 나쁨 → 좋음 교운 줄 뒤에는 넘어갈 무렵의 징조 한 줄(`bad_to_good_signs`, 2026-12-03 8차)을 붙인다.
- 범위: 엔진 교운 가중(`event_scoring.daewoon_transition_weight`, 교운일 기준 라플라스형
  스케일 365일)으로 가중 ≥ e^-1(앞뒤 1년) = 교운기 핵심, ≥ e^-2(앞뒤 2년) = 교운기 여파
  (결정 2: 엔진 기준).
- 교운일은 엔진 점수와 같은 출처(만세력 trace 의 정확 교운일, 없으면 대운 시작 근사일).

2026-12-11 대운 변화 통변 강의 대조(doc/v2_2/EXTERNAL_TEXT_GAP_DAEWOON_SHIFT.md, 데굴님 결정):

- 맞는 대운으로 들어서는 교운은 앞 대운이 나쁨일 때만이 아니라 좋음이 아닌 모든 경우(혼합·평운·
  트리거운·용신 태과 → 좋음, `other_to_good`)로 넓힌다. 그런 교운이 창에 있으면 블록 끝에
  들어서는 초입의 모습·움직임의 순서·제안하는 쪽 세 줄을 한 번만 싣는다.
- `shift_year_lines`: 교운 가중이 닿는 해(가중 `DAEWOON_TRANSITION_MIN_WEIGHT` 이상 — 앞뒤 약 3년)
  가운데 엔진 연 단위 전환성 사건 신호가 가장 강한 해를 한 줄로 짚는다. 어느 세운이 전환을
  일으키는지의 글자 규칙은 만들지 않는다(기존 사건 점수만 읽는다).
- `jiao_transition_note`·`daewoon_position_lines`: 현재 대운 판정(정수 나이 기준)과 정확한 교운일이
  어긋나는 구간(최대 약 6개월)을 표기로 알린다 — 엔진 인덱스는 바꾸지 않는다.

서술 전용 — 점수·판정 불변. 문구는 사전 `interpretations/daewoon_turn_text.json` 에서 고르기만 한다.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from saju_shared_types.manse_result import ManseV2Result

from .event_scoring import (
    DAEWOON_TRANSITION_MIN_WEIGHT,
    TRANSITIONAL_EVENT_KEYS,
    daewoon_transition_weight,
)

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"
GOOD_CODES = frozenset({"pure_yongsin_luck", "partial_yongsin"})
BAD_CODES = frozenset({"pure_gisin_luck", "partial_gisin"})
CORE_WEIGHT = math.exp(-1.0)  # 앞뒤 1년(스케일 365일)
EXTENDED_WEIGHT = math.exp(-2.0)  # 앞뒤 2년
_MAX_GAP_DAYS = 400  # 근사 시작일 ↔ 정확 교운일 매칭 허용(context_reducer 와 같은 값)
#: 전환이 드러나기 쉬운 해 줄을 싣는 창 길이 상한(연) — 평생·단계 창은 연표가 강한 해를 이미 고른다.
SHIFT_YEAR_MAX_WINDOW_YEARS = 12
_TRANSITIONAL_KEYS = frozenset(str(k.value) for k in TRANSITIONAL_EVENT_KEYS)


@dataclass(frozen=True)
class YearSignal:
    """엔진 연 단위 사건 후보 한 건 — 전환이 드러나기 쉬운 해 줄의 입력.

    Attributes:
        year: 세운 연도.
        ganji: 그 해 간지(엔진 값, 없으면 빈 문자열).
        event_key: 사건 키(전환성 사건만 쓰인다).
        event_label: 사용자에게 보일 한글 사건명.
        strength: 비교용 강도(같은 척도끼리 — 엔진 raw 합 또는 점수).
    """

    year: int
    ganji: str
    event_key: str
    event_label: str
    strength: float


def turn_key(prev_code: str, next_code: str) -> str | None:
    """이웃 대운 역할 코드 쌍 → 교운 방향 키(없으면 None).

    좋음 → 나쁨 = ``good_to_bad``, 나쁨 → 좋음 = ``bad_to_good``, 그 밖(혼합·평운·트리거운·용신
    태과) → 좋음 = ``other_to_good``. 좋음 → 좋음과 좋음이 아닌 쪽으로 가는 나머지 쌍은 방향을
    말하지 않는다.
    """
    if prev_code in GOOD_CODES and next_code in BAD_CODES:
        return "good_to_bad"
    if prev_code in BAD_CODES and next_code in GOOD_CODES:
        return "bad_to_good"
    if prev_code not in GOOD_CODES and next_code in GOOD_CODES:
        return "other_to_good"
    return None


@lru_cache(maxsize=4)
def _texts(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, str]:
    path = dictionaries_dir / "interpretations" / "daewoon_turn_text.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {it["id"]: it["text"] for it in data["items"]}


def _jiao_date(result: ManseV2Result, approx: date) -> date:
    """대운 시작 근사일에 가장 가까운 정확 교운일(없거나 멀면 근사일)."""
    lc = result.luck_cycles
    exact: list[date] = []
    for x in (lc.trace.get("exact_jiao_un_dates", []) if lc is not None and lc.trace else []):
        try:
            exact.append(date.fromisoformat(x) if isinstance(x, str) else x)
        except (ValueError, TypeError):
            continue
    if not exact:
        return approx
    nearest = min(exact, key=lambda d: abs((d - approx).days))
    return nearest if abs((nearest - approx).days) <= _MAX_GAP_DAYS else approx


def jiao_date_of(result: ManseV2Result, approx: date) -> date:
    """대운 시작 근사일에 대응하는 교운일(공개 이름) — 다른 서술층이 같은 교운일을 쓰도록 연다."""
    return _jiao_date(result, approx)


def daewoon_turn_lines(result: ManseV2Result, start_year: int, end_year: int) -> list[str]:
    """[start_year, end_year] 창이 방향이 분명한 교운의 교운기(앞뒤 2년)에 걸리면 1블록.

    Args:
        result: 대운표가 있는 만세 결과.
        start_year, end_year: 질문·페이지 창(연, 양끝 포함).

    Returns:
        머리말 + 교운마다 1줄(없으면 빈 목록).
    """
    lc = result.luck_cycles
    if lc is None or len(lc.daewoon_table) < 2:
        return []
    t = _texts()
    lo, hi = date(start_year, 1, 1), date(end_year, 12, 31)
    lines: list[str] = []
    entering_years: list[int] = []
    table = lc.daewoon_table
    for prev, nxt in zip(table, table[1:], strict=False):
        key = turn_key(prev.luck_label_code, nxt.luck_label_code)
        if key is None:
            continue
        jiao = _jiao_date(result, nxt.approx_start_date)
        nearest = min(max(jiao, lo), hi)  # 창 안이면 교운일 자체, 밖이면 가장 가까운 창 끝
        weight = daewoon_transition_weight(nearest, [jiao])
        if weight >= CORE_WEIGHT:
            span = t["core_label"]
        elif weight >= EXTENDED_WEIGHT:
            span = t["extended_label"]
        else:
            continue
        lines.append(
            f"- {jiao.year}년 무렵 교운({prev.ganji} {prev.luck_label} → {nxt.ganji} "
            f"{nxt.luck_label}) [{span}]: {t[key]}"
        )
        if key == "bad_to_good" and "bad_to_good_signs" in t:
            # 8차(2026-12-03): 맞는 흐름으로 넘어갈 무렵의 징조 — 같은 교운에만 붙인다.
            lines.append(f"  · 넘어갈 무렵의 징조: {t['bad_to_good_signs']}")
        if key in ("bad_to_good", "other_to_good"):
            entering_years.append(jiao.year)
    if not lines:
        return []
    if entering_years:
        # 2026-12-11 대운 변화 강의 — 맞는 흐름으로 들어서는 교운에 함께 읽을 세 줄(한 번만).
        years = "·".join(f"{y}년" for y in entering_years)
        lines += [
            f"※ 맞는 흐름으로 들어서는 교운({years} 무렵)에 함께 읽을 것 — 배우자·가족과의 "
            "관계를 끊으라는 뜻으로 쓰지 말 것",
            f"  · 들어서는 초입의 모습: {t['entering_good_first_scene']}",
            f"  · 이 무렵의 움직임: {t['entering_good_steps']}",
            f"  · 제안하는 쪽: {t['propose_first']}",
        ]
    return [
        "[교운 방향 — 맞는 흐름↔맞지 않는 흐름의 경계(엔진 대운 역할·교운 가중), 서술 전용 — "
        "사건을 단정하지 말 것]",
        *lines,
    ]


def _span_text(days: int) -> str:
    """교운일까지(부터)의 거리 표기 — 달 단위, 두 해를 넘으면 해 단위."""
    months = round(abs(days) / 30.44)
    if months < 1:
        return "한 달 안"
    if months < 24:
        return f"약 {months}개월"
    return f"약 {round(months / 12)}년"


def jiao_transition_note(status: str, jiao_iso: str, today: date) -> str:
    """현재 대운 표기와 정확한 교운일이 어긋나는 구간의 보조 표기(어긋나지 않으면 빈 문자열).

    현재 대운은 정수 나이(생일 기준)로 정하고 교운일은 절기 거리로 정밀 계산하므로 둘 사이에 최대
    약 6개월의 틈이 생긴다. 그 틈에서는 '현재' 대운의 교운일이 아직 오지 않았거나, '예정' 대운의
    교운일이 이미 지났다 — 엔진 판정은 그대로 두고 넘어가는 중임을 덧붙인다.

    Args:
        status: 대운 줄 상태('현재'·'지남'·'예정'·빈 문자열).
        jiao_iso: 그 대운의 교운일(ISO 날짜 문자열).
        today: 기준일.

    Returns:
        대운 줄 꼬리에 붙일 문구(앞에 ' · ' 포함) 또는 빈 문자열.
    """
    try:
        jiao = date.fromisoformat(jiao_iso)
    except (ValueError, TypeError):
        return ""
    if status == "현재" and jiao > today:
        return f" · 정확한 교운일 {jiao.isoformat()} 전 — 앞 대운에서 넘어오는 중"
    if status == "예정" and jiao <= today:
        return f" · 정확한 교운일 {jiao.isoformat()} 지남 — 이 대운으로 넘어가는 중"
    return ""


def daewoon_position_lines(result: ManseV2Result, today: date) -> list[str]:
    """지금 대운의 역할과 앞·다음 교운까지의 거리 — '맞는 운인데 왜 힘든가' 류 질문의 사실 블록.

    Args:
        result: 대운표와 현재 대운 판정이 있는 만세 결과.
        today: 기준일.

    Returns:
        머리말 + 지금·앞·다음 대운 줄(현재 대운 판정이 없으면 빈 목록).
    """
    lc = result.luck_cycles
    if lc is None or not lc.daewoon_table or lc.current_daewoon_index is None:
        return []
    table = lc.daewoon_table
    idx = lc.current_daewoon_index
    if not 0 <= idx < len(table):
        return []
    cur = table[idx]
    cur_jiao = _jiao_date(result, cur.approx_start_date)
    note = jiao_transition_note("현재", cur_jiao.isoformat(), today)
    lines = [
        "[지금 대운 위치 — 엔진 값(대운 역할·정확한 교운일). '맞는 대운인가'는 아래 역할 라벨로만 "
        "말할 것]",
        f"- 지금 대운 {cur.ganji}({cur.approx_start_date.year}–{cur.approx_end_date.year}, "
        f"{cur.luck_label}){note}",
    ]
    if idx > 0:
        prev = table[idx - 1]
        gap = (today - cur_jiao).days
        verb = "넘어온" if gap >= 0 else "넘어오는"
        when = f"{_span_text(gap)} {'전' if gap >= 0 else '뒤'}"
        lines.append(
            f"- 앞 대운 {prev.ganji}({prev.luck_label}) → 지금 대운으로 {verb} 교운일 "
            f"{cur_jiao.isoformat()}({when})"
        )
    if idx + 1 < len(table):
        nxt = table[idx + 1]
        nxt_jiao = _jiao_date(result, nxt.approx_start_date)
        gap = (nxt_jiao - today).days
        when = f"{_span_text(gap)} 뒤" if gap > 0 else f"{_span_text(gap)} 전"
        note_n = jiao_transition_note("예정", nxt_jiao.isoformat(), today)
        lines.append(
            f"- 다음 대운 {nxt.ganji}({nxt.approx_start_date.year}–{nxt.approx_end_date.year}, "
            f"{nxt.luck_label}) · 교운일 {nxt_jiao.isoformat()}({when}){note_n}"
        )
    return lines


def reported_event_distance_line(result: ManseV2Result, stated: str) -> str | None:
    """사용자가 알린 일의 시점과 가장 가까운 교운일 사이의 거리 한 줄('대운 때문인가' 질문용).

    거리와 구간은 엔진 교운 가중(교운일 기준, 스케일 365일)으로 정한다 — 핵심(앞뒤 1년)·여파
    (앞뒤 2년)·옅은 여파(가중 `DAEWOON_TRANSITION_MIN_WEIGHT` 이상, 앞뒤 약 3년)·그 밖. LLM 이
    날짜 차이를 셈하지 않게 값으로 준다(절대원칙 1). 달만 말한 시점은 그 달 15일을 기준일로 쓴다.

    Args:
        result: 대운표가 있는 만세 결과.
        stated: 사실 원장의 달력 환산값('YYYY-MM-DD' 또는 'YYYY-MM').

    Returns:
        블록에 붙일 한 줄. 대운표가 없거나 시점을 읽지 못하면 None.
    """
    lc = result.luck_cycles
    if lc is None or len(lc.daewoon_table) < 2:
        return None
    parts = (stated or "").split("-")
    try:
        day = date(int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) >= 3 else 15)
    except (ValueError, IndexError):
        return None
    table = lc.daewoon_table
    best: tuple[int, int, date] | None = None  # (거리 일수, 뒤 대운 인덱스, 교운일)
    for i in range(1, len(table)):
        jiao = _jiao_date(result, table[i].approx_start_date)
        gap = abs((day - jiao).days)
        if best is None or gap < best[0]:
            best = (gap, i, jiao)
    if best is None:
        return None
    _gap, i, jiao = best
    weight = daewoon_transition_weight(day, [jiao])
    if weight >= CORE_WEIGHT:
        zone = "교운 앞뒤 1년 안(환경이 가장 크게 바뀌는 구간)"
    elif weight >= EXTENDED_WEIGHT:
        zone = "교운 앞뒤 2년 안(바뀐 환경이 자리 잡는 구간)"
    elif weight >= DAEWOON_TRANSITION_MIN_WEIGHT:
        zone = "교운 앞뒤 3년 안(교운의 여파가 옅게 남는 구간)"
    else:
        zone = "교운 앞뒤 구간 밖(대운이 바뀌는 때와 떨어져 있음)"
    days = (day - jiao).days
    side = "뒤" if days >= 0 else "앞"
    when = f"{parts[0]}년 {int(parts[1])}월" + (f" {int(parts[2])}일" if len(parts) >= 3 else "")
    return (
        f"- 사용자가 알린 일의 시점 {when} — 가장 가까운 교운일 {jiao.isoformat()}"
        f"({table[i - 1].ganji} → {table[i].ganji})의 {_span_text(days)} {side} · {zone}"
    )


def shift_year_lines(
    result: ManseV2Result, start_year: int, end_year: int, signals: Sequence[YearSignal],
) -> list[str]:
    """창에 걸린 교운마다 전환이 드러나기 쉬운 해 한 줄 — 엔진 연 단위 전환성 사건 신호만 읽는다.

    교운 가중이 닿는 해(그 해에서 교운일에 가장 가까운 날의 가중이 `DAEWOON_TRANSITION_MIN_WEIGHT`
    이상 — 앞뒤 약 3년) 가운데 전환성 사건(`TRANSITIONAL_EVENT_KEYS`) 신호가 가장 강한 해를 고른다.
    강도가 같으면 교운일에 가까운 해. 신호가 없는 교운에는 아무 줄도 만들지 않는다.

    Args:
        result: 대운표가 있는 만세 결과.
        start_year, end_year: 질문·페이지 창(연, 양끝 포함). 창이
            `SHIFT_YEAR_MAX_WINDOW_YEARS` 보다 길면 빈 목록.
        signals: 엔진 연 단위 사건 후보(호출부가 같은 척도의 강도로 넘긴다).

    Returns:
        머리말 + 교운마다 1줄(없으면 빈 목록).
    """
    lc = result.luck_cycles
    if lc is None or len(lc.daewoon_table) < 2 or not signals:
        return []
    if end_year - start_year + 1 > SHIFT_YEAR_MAX_WINDOW_YEARS:
        return []
    t = _texts()
    lo, hi = date(start_year, 1, 1), date(end_year, 12, 31)
    usable = [x for x in signals if x.event_key in _TRANSITIONAL_KEYS and x.ganji]
    lines: list[str] = []
    table = lc.daewoon_table
    for prev, nxt in zip(table, table[1:], strict=False):
        jiao = _jiao_date(result, nxt.approx_start_date)
        nearest = min(max(jiao, lo), hi)
        if daewoon_transition_weight(nearest, [jiao]) < EXTENDED_WEIGHT:
            continue  # 교운 방향 층과 같은 창 기준(앞뒤 2년 안에 창이 닿을 때만)
        best: YearSignal | None = None
        for x in usable:
            day = min(max(jiao, date(x.year, 1, 1)), date(x.year, 12, 31))
            if daewoon_transition_weight(day, [jiao]) < DAEWOON_TRANSITION_MIN_WEIGHT:
                continue
            if best is None or (x.strength, -abs(x.year - jiao.year)) > (
                best.strength, -abs(best.year - jiao.year),
            ):
                best = x
        if best is None:
            continue
        note = t["shift_year_note"].format(
            year=best.year, ganji=best.ganji, event=best.event_label,
        )
        lines.append(f"- {jiao.year}년 무렵 교운({prev.ganji} → {nxt.ganji}): {note}")
    if not lines:
        return []
    return [
        "[전환이 드러나기 쉬운 해 — 엔진 교운 가중이 닿는 해(앞뒤 약 3년)의 연 단위 사건 신호, "
        "서술 전용 — 그 해에 일어난다고 단정하지 말 것]",
        *lines,
    ]
