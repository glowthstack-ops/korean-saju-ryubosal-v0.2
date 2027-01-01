"""용·희신 겹침 표지와 균형·역할 기록의 배선 — 채팅 입력·리포트 섹션·로그(2027-01-01).

판정 자체는 tests/unit/test_overflow_nuance_20270101.py · test_fortune_balance_shadow.py 가 본다.
여기서는 같은 판정이 채팅 후보 줄·기간 표·리포트 대표 시점 줄에 실리는지, 기록이 로그에만
남는지를 본다(LLM 미호출 dry-run). 명식은 합성 명식이다.
"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from datetime import date

import pytest
from saju_manse_analysis.luck import luck_cycles

from saju_api.services import chat_service, report_service
from saju_engines import period_v2_config
from saju_engines.candidate_semantics import OVERFLOW_MARKER, OVERFLOW_NOTE
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import SubjectKind, SubjectRef
from saju_shared_types.report import ReportPeriod, ReportSpec

_TODAY = date(2026, 9, 25)
# 庚 일간 · 용신 金 · 희신 土. 2026 丙午년 戊戌월(2026-10)이 희신 겹침, 己亥월(2026-11)은 아니다.
_METAL = BirthInput(
    calendar_type="solar", birth_date=date(1991, 5, 20), birth_time="09:30",
    birth_place_name="서울", gender="female", reference_date=_TODAY,
)
_LOG_KEY = "fortune_balance_shadow "


@pytest.fixture(autouse=True)
def _defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    """로컬 `.env` 값과 무관하게 기본값에서 본다."""
    monkeypatch.setattr(period_v2_config, "OVERFLOW_NUANCE_ENABLED", True)
    monkeypatch.setattr(period_v2_config, "FORTUNE_BALANCE_SHADOW_ENABLED", True)
    monkeypatch.setattr(luck_cycles, "YONGSIN_OVERFLOW_MODE", "flip")
    monkeypatch.setattr(luck_cycles, "YONGSIN_OVERFLOW_GROUPS", frozenset({"all"}))


class _Rows(logging.Handler):
    """앱 로거는 상위로 전파하지 않으므로(caplog 이 비어 보인다) 로거에 직접 붙여 모은다."""

    def __init__(self) -> None:
        super().__init__(level=logging.INFO)
        self.rows: list[str] = []

    def emit(self, record: logging.LogRecord) -> None:
        self.rows.append(record.getMessage())


@pytest.fixture
def rows() -> Iterator[list[str]]:
    handler = _Rows()
    logger = chat_service._logger
    before = logger.level
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        yield handler.rows
    finally:
        logger.removeHandler(handler)
        logger.setLevel(before)


def _prompt(question: str) -> str:
    res = chat_service.chat(_METAL, question, today=_TODAY, dry_run=True)
    return res.prompt_preview or ""


# ── 채팅 입력 ───────────────────────────────────────────────────────────────────────────
def test_overflow_month_carries_the_marker_and_the_note() -> None:
    text = _prompt("2026년 10월 취업운 어때?")
    table = [ln for ln in text.split("\n") if ln.lstrip().startswith("2026-10 戊戌")]
    assert any(OVERFLOW_MARKER in ln for ln in table)
    assert OVERFLOW_NOTE in text


def test_other_month_carries_no_marker() -> None:
    """반례 — 겹침이 아닌 달의 질문에는 싣지 않는다."""
    text = _prompt("2026년 11월 취업운 어때?")
    assert OVERFLOW_MARKER not in text and OVERFLOW_NOTE not in text


def test_flag_off_removes_the_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "OVERFLOW_NUANCE_ENABLED", False)
    text = _prompt("2026년 10월 취업운 어때?")
    assert OVERFLOW_MARKER not in text and OVERFLOW_NOTE not in text


# ── 기록 로그 ───────────────────────────────────────────────────────────────────────────
def test_balance_record_goes_to_the_log_only(rows: list[str]) -> None:
    text = _prompt("2026년 10월 취업운 어때?")
    logged = [r for r in rows if r.startswith(_LOG_KEY)]
    # 달마다 무게 묶음 두 가지를 나란히 남긴다.
    assert [r.split(" w=")[1].split(" ")[0] for r in logged if "period=2026-10 " in r] == [
        "balance", "equal",
    ]
    assert all("rule=土 over=土" in r for r in logged if "period=2026-10 " in r)
    # 한난·조습 두 축도 같은 줄에 남긴다(2027-01-01).
    assert logged and all(" temp=" in r and " moist=" in r and " lost=" in r for r in logged)
    # LLM 입력에는 싣지 않는다.
    assert "fortune_balance" not in text and "over_supported" not in text
    assert "w=balance" not in text and " moist=" not in text


def test_flag_off_writes_no_record(rows: list[str], monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "FORTUNE_BALANCE_SHADOW_ENABLED", False)
    _prompt("2026년 10월 취업운 어때?")
    assert not [r for r in rows if r.startswith(_LOG_KEY)]


# ── 리포트 ──────────────────────────────────────────────────────────────────────────────
def _bodies() -> dict[str, str]:
    today = date(2026, 1, 1)
    spec = ReportSpec(
        product_code="RPT_FOCUS", subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic="career", period=ReportPeriod(start="2026-01", end="2031-12"),
    )
    birth = _METAL.model_copy(update={"reference_date": today})
    return {c.section_id: c.body_prompt for c in report_service.plan_report(birth, spec, today)}


def test_report_period_line_never_calls_the_overflow_month_favorable() -> None:
    """대표 시점 줄 — 겹침 달에는 표지가 붙고 '결과 유리'로 적히지 않는다.

    유리 쪽이던 달이 '섞임'으로 넘어가는 수는 test_asked_side_view_split_20270101 의 기간 구성
    단언(유리한 달 34 → 27)이 지킨다.
    """
    lines = [
        ln for body in _bodies().values() for ln in body.split("\n")
        if ln.lstrip().startswith("2026-10:") and OVERFLOW_MARKER in ln
    ]
    assert lines and all(" · 결과 유리" not in ln for ln in lines)


def test_report_flag_off_drops_the_marker(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "OVERFLOW_NUANCE_ENABLED", False)
    assert not any(OVERFLOW_MARKER in body for body in _bodies().values())
