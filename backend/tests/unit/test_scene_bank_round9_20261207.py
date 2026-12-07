"""말맛 사전 9차 — 己 일간 여섯 일주의 돈 쓰는 습관 (2026-12-07 데굴님 지시).

원문은 己 일간 여섯 일주를 돈 모으는 방식·쓰는 방식으로 견준 강의 한 편이다. 머리말이 "같은
기토라도 돈을 모으는 방식, 쓰는 방식이 전부 다르다"고 일주별로 말하므로 조건은 `ilju:己X` 하나,
일간 공통 대목만 `stem:己` 다(대조 문서 EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §14).

성공 조건
- 여섯 일주 모두 재물 질문의 곁들임 블록에 그 일주의 돈 쓰는 습관 줄이 실린다.
- 오늘의 운세용 놀림은 일주 카드에 돈다(화면 문장 규칙은 사전 린트가 본다).
- 싣지 않기로 한 것: 순위, 일주 하나로 재물 결과·능력을 말하는 문장, 특정 작품·옛이야기 비유.
- 반례: 다른 일간의 명식·다른 영역(연애) 질문에는 이 줄이 실리지 않는다.

테스트 명식은 가상 생년월일이다.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from saju_api.services.manse_service import calculate
from saju_engines import scene_bank as sb
from saju_engines.daily_ilju_scene import bank_teases, stem_quips
from saju_shared_types.birth_input import BirthInput

_BANK = (
    Path(__file__).resolve().parents[2]
    / "dictionaries" / "interpretations" / "scene_bank.json"
)

#: 일주 → (그 일주가 일주인 가상 생일, 재물 블록에 실려야 하는 줄의 조각, 오늘의 운세 놀림 조각)
_PILLARS: dict[str, tuple[date, str, str]] = {
    "己卯": (date(1991, 5, 9), "하기 싫은 일을 안 하고 살 수 있는지", "이 돈 벌어서 뭐 하려고"),
    "己巳": (date(1991, 4, 29), "그 돈만 안 썼어도", "놓친 500원 할인"),
    "己酉": (date(1991, 4, 9), "좋은 것 하나를 사서 오래 쓴다", "야무지게 산다는 말"),
    "己未": (date(1991, 4, 19), "가족과 내 사람을 지키려고 모은다", "나는 괜찮아"),
    "己亥": (date(1991, 5, 29), "이번 달에 들어온 돈 안에서만 산다", "평소만큼만 쓰는"),
    "己丑": (date(1991, 5, 19), "굳이 사야 하나", "좀처럼 다시 꺼내지 않는"),
}


def _chart(birth: date):
    """가상 생일 10시 서울 여성 명식."""
    return calculate(BirthInput(
        birth_date=birth, birth_time="10:00:00", birth_place_name="서울", gender="female",
    ))


def _round9_items() -> list[dict]:
    """9차에 넣은 줄 — 己 일주의 재물·소비 영역 줄과 己 일간 공통 소비 줄."""
    items = json.loads(_BANK.read_text(encoding="utf-8"))["items"]
    return [
        it for it in items
        if (it["when"] in {f"ilju:{k}" for k in _PILLARS} or it["when"] == "stem:己")
        and it["topics"][0] in ("spend", "money")
        or (it["when"] == "ilju:己丑" and "한번 해 보지 뭐" in it["text"])
    ]


def _wealth_block(chart, seeds: range = range(8)) -> str:
    """재물 질문의 곁들임 블록 — 줄이 날짜·섹션에 따라 돌므로 여러 seed 를 모아 본다."""
    topics = sb.topics_for_domain("wealth")
    return "\n".join(
        ln for seed in seeds for ln in sb.scene_aside_block(chart, topics, seed=seed)
    )


def test_round9_line_counts() -> None:
    items = _round9_items()
    by_when: dict[str, int] = {}
    for it in items:
        by_when[it["when"]] = by_when.get(it["when"], 0) + 1
    assert by_when == {
        "stem:己": 2, "ilju:己卯": 4, "ilju:己巳": 4, "ilju:己酉": 5,
        "ilju:己未": 4, "ilju:己亥": 4, "ilju:己丑": 5,
    }
    assert sum(1 for it in items if it.get("daily")) == 13


@pytest.mark.parametrize("pillar", sorted(_PILLARS))
def test_wealth_block_carries_the_pillar_habit(pillar: str) -> None:
    birth, fragment, _ = _PILLARS[pillar]
    chart = _chart(birth)
    assert sb.chart_facts(chart).ilju == pillar
    block = _wealth_block(chart)
    assert f"일주 {pillar}" in block and fragment in block, block[:400]


@pytest.mark.parametrize("pillar", sorted(_PILLARS))
def test_daily_card_rotates_the_pillar_tease(pillar: str) -> None:
    _, _, tease = _PILLARS[pillar]
    teases = bank_teases(pillar)
    assert any(tease in t for t in teases), teases
    # 일간 공통 놀림은 일주 카드와 일간 탭 한마디 둘 다에 돈다.
    common = "본전은 뽑는지 다 따져 보고 사는 사람."
    assert any(common in t for t in teases) and any(common in t for t in stem_quips("己"))


def test_counterexamples_other_stem_and_other_topic() -> None:
    # 다른 일간(戊) 명식의 재물 블록에는 己 일주 줄이 없다.
    other = _chart(date(1991, 4, 8))  # 己酉 전날 — 戊申
    assert sb.chart_facts(other).ilju == "戊申"
    block = _wealth_block(other)
    assert "일주 己" not in block and "본전을 뽑을 수 있는지" not in block
    # 다른 일간의 오늘의 운세 놀림에도 섞이지 않는다.
    assert not any("본전" in t or "통장에 한번" in t for t in bank_teases("戊申"))
    # 같은 己丑 명식이라도 연애 질문에는 소비 전용 줄이 실리지 않는다.
    chart = _chart(_PILLARS["己丑"][0])
    love = "\n".join(
        ln for seed in range(8)
        for ln in sb.scene_aside_block(chart, sb.topics_for_domain("relationship"), seed=seed)
    )
    assert "굳이 사야 하나" not in love and "통장에 한번" not in love


def test_left_out_material_is_not_in_the_lines() -> None:
    """순위·작품 비유·일주 하나로 재물 결과·능력을 말하는 문장은 싣지 않는다."""
    banned = (
        "1위", "꼴찌", "순위", "스크루지", "며느리", "한정판",   # 순위·비유·일화의 소품
        "재물운", "부자가 된다", "돈이 모인다", "잘 번다", "잘 모은다", "잘 모읍니다",
    )
    for it in _round9_items():
        for word in banned:
            assert word not in it["text"], (it["when"], word, it["text"])
    # 己亥 줄의 '부자가 되는 것보다'는 결과 단정이 아니라 마음 쓰는 방향이다 — 그대로 둔다.
    assert any("부자가 되는 것보다" in it["text"] for it in _round9_items())
