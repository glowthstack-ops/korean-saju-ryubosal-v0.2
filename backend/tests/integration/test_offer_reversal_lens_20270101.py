"""성사 뒤 번복 주의 층 — 세운 천간 상관이 월운 천간 정관을 극하는 달(2027-01-01).

실사례 대조에서 나온 층이다(doc/WORKLOG.md 2027-01-01 '실사례 대조'). 합격한 달 말일에 합격 취소
통보를 받은 명식에서, 엔진은 그 달의 상관견관(세운 丙 × 월운 庚)을 계산하고도 합격 후보에는 잇지
않았다. 후보 줄 표지·점수는 그대로 두고 서술 블록으로만 알린다.

반례가 있는 단언만 둔다(LLM 미호출 dry-run).
"""

from __future__ import annotations

from datetime import date

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config
from saju_engines.offer_reversal_lens import (
    OFFER_REVERSAL_HEADER,
    OFFER_REVERSAL_RULE,
    offer_reversal_block,
    offer_reversal_months,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import SubjectKind, SubjectRef
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.report import ReportPeriod, ReportSpec

_TODAY = date(2026, 11, 25)
# 庚申 己卯 乙酉 丙戌 — 乙 일간(상관 = 丙, 정관 = 庚). 2026 丙午년의 庚寅월·庚子월이 해당한다.
_WOOD = BirthInput(
    calendar_type="solar", birth_date=date(1980, 3, 13), birth_time="20:10",
    birth_place_name="서울", gender="male", reference_date=_TODAY,
)
# 癸亥 戊午 壬辰 癸卯 — 壬 일간(상관 = 乙, 정관 = 己). 절기월 2026-01(己丑)은 2025 乙巳년에 속한다.
_WATER = BirthInput(
    calendar_type="solar", birth_date=date(1983, 7, 3), birth_time="07:10",
    birth_place_name="서울", gender="male", reference_date=_TODAY,
)
_LINE_MARK = "(상관)이 월운 천간"


@pytest.fixture(scope="module")
def wood() -> ManseV2Result:
    return calculate(_WOOD)


@pytest.fixture(scope="module")
def water() -> ManseV2Result:
    return calculate(_WATER)


# ── 판정 ────────────────────────────────────────────────────────────────────────────────
def test_months_need_both_hurting_year_stem_and_officer_month_stem(wood: ManseV2Result) -> None:
    """세운 천간 상관 + 월운 천간 정관이 함께일 때만 선다."""
    assert wood.pillars is not None and wood.pillars.day_master == "乙"
    periods = [
        ("2026-12", "庚子"), ("2026-02", "庚寅"),  # 丙午년의 정관 달 둘
        ("2026-04", "壬辰"),                        # 상관 세운이지만 정인 달
        ("2027-10", "庚戌"),                        # 정관 달이지만 丁未년(식신 세운)
        ("2026", ""), ("2026-12", "庚子"),          # 연 라벨·중복 라벨
        ("2026-11", ""),                            # 간지 없는 달
    ]
    months = offer_reversal_months(wood, periods)
    assert [(m.label, m.month_ganji, m.year, m.year_ganji) for m in months] == [
        ("2026-02", "庚寅", 2026, "丙午"), ("2026-12", "庚子", 2026, "丙午"),
    ]
    block = offer_reversal_block(wood, periods)
    assert block[0] == OFFER_REVERSAL_HEADER and block[-1] == OFFER_REVERSAL_RULE
    assert block[1].startswith(
        "월운 2026-02 庚寅 ↔ 세운 丙午 2026년: 세운 천간 丙(상관)이 월운 천간 庚(정관)을 극한다 — "
    )
    assert len(block) == 4
    # 확정 표현을 싣지 않는다 — '뒤집힐 수 있어 더 챙겨야 하는 달'까지만.
    assert all("뒤집힐 수 있어" in ln for ln in block[1:-1])
    assert "불합격·탈락·취소가 일어난다고 말하지 말 것" in OFFER_REVERSAL_RULE


def test_no_block_when_no_month_qualifies(wood: ManseV2Result) -> None:
    """성립한 달이 없으면 머리말도 싣지 않는다."""
    periods = [("2026-04", "壬辰"), ("2027-10", "庚戌"), ("2026", "")]
    assert offer_reversal_block(wood, periods) == []


def test_january_month_belongs_to_the_previous_year(water: ManseV2Result) -> None:
    """절기월 1월(丑월)은 앞 해의 세운을 본다 — 2026-01 己丑은 2025 乙巳년(상관 세운)에 속한다."""
    assert water.pillars is not None and water.pillars.day_master == "壬"
    months = offer_reversal_months(water, [("2026-01", "己丑")])
    assert [(m.label, m.year, m.year_ganji) for m in months] == [("2026-01", 2025, "乙巳")]
    # 반례 — 같은 정관 달 글자라도 2026 丙午년(편재 세운)에 속한 달이면 서지 않는다.
    assert offer_reversal_months(water, [("2026-07", "乙未"), ("2026-06", "甲午")]) == []
    assert offer_reversal_months(water, [("2027-01", "辛丑")]) == []


# ── 채팅 ────────────────────────────────────────────────────────────────────────────────
def _prompt(question: str) -> str:
    """질문 하나의 dry-run 프롬프트 전문."""
    res = chat_service.chat(_WOOD, question, today=_TODAY, dry_run=True)
    return res.prompt_preview or ""


def _marked(text: str) -> list[str]:
    return [ln for ln in text.split("\n") if ln.startswith("월운 ") and _LINE_MARK in ln]


def test_job_question_about_the_month_carries_the_block() -> None:
    """직업 질문의 후보 달에 그 달이 있으면 블록이 실린다."""
    text = _prompt("2026년 12월 취업운 어때?")
    assert OFFER_REVERSAL_HEADER in text
    # 사용 규칙도 함께 실린다(프롬프트가 '1~2'의 물결표를 바꿔 적으므로 가운데 구절로 확인한다).
    assert "불합격·탈락·취소가 일어난다고 말하지 말 것" in text
    assert [ln[:27] for ln in _marked(text)] == ["월운 2026-12 庚子 ↔ 세운 丙午 2026년"]


@pytest.mark.parametrize(
    "question", ["2026년 11월 취업운 어때?", "2026년 12월 연애운 어때?"],
)
def test_other_months_and_other_domains_carry_no_block(question: str) -> None:
    """성립하지 않는 달의 직업 질문, 성립하는 달의 다른 분야 질문에는 싣지 않는다."""
    text = _prompt(question)
    assert OFFER_REVERSAL_HEADER not in text and not _marked(text)


def test_flag_off_removes_the_block(monkeypatch: pytest.MonkeyPatch) -> None:
    """`SAJU_OFFER_REVERSAL_LENS_ENABLED=false` 면 싣지 않는다."""
    monkeypatch.setattr(period_v2_config, "OFFER_REVERSAL_LENS_ENABLED", False)
    assert OFFER_REVERSAL_HEADER not in _prompt("2026년 12월 취업운 어때?")


# ── 리포트 ──────────────────────────────────────────────────────────────────────────────
def _bodies(topic: str) -> dict[str, str]:
    today = date(2026, 1, 1)
    spec = ReportSpec(
        product_code="RPT_FOCUS", subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start="2026-01", end="2031-12"),
    )
    birth = _WOOD.model_copy(update={"reference_date": today})
    return {c.section_id: c.body_prompt for c in report_service.plan_report(birth, spec, today)}


@pytest.mark.parametrize(("topic", "section"), [("career", "J-06"), ("education", "C-04")])
def test_theme_report_month_section_carries_the_block_once(topic: str, section: str) -> None:
    """직업·학업 테마의 주목할 달 섹션 한 곳에만 실린다 — 후보로 뽑히지 않은 달도 본다."""
    bodies = _bodies(topic)
    carrying = [sid for sid, body in bodies.items() if OFFER_REVERSAL_HEADER in body]
    assert carrying == [section]
    heads = [ln[:13] for ln in _marked(bodies[section])]
    assert heads == ["월운 2026-02 庚寅", "월운 2026-12 庚子"]


def test_wealth_theme_report_carries_no_block() -> None:
    """반례 — 재물 테마에는 싣지 않는다."""
    assert not any(OFFER_REVERSAL_HEADER in body for body in _bodies("wealth").values())
