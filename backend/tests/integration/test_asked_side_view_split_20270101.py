"""묻는 쪽 가르기 후속 — 리포트 대표 시점의 쪽별 배분 · 구조/연 단위 질문의 달 지시(2027-01-01).

배선 점검(실행 중인 서버 dry-run, 다섯 명식 × 여섯 상품)에서 나온 두 가지를 고정한다.

1. 테마 리포트의 named view 는 쪽을 가르기 전에 순위 상위 8시점으로 잘랐다. 화면이 보내는 6년
   창(72달)에서는 유리한 달이 34개인 기간에도 '주목할 달' 목록 8개가 모두 불리한 달이었고, 같은
   섹션의 [추천 시기] 줄이 든 달이 목록에 없었다(기존 테스트는 1년 창이라 드러나지 않았다).
2. 타고난 구조를 묻는 질문("이직할수록 연봉이 오르는 사주야?")의 입력에 지평 지시 "달별 흐름은
   풀지 말 것"과 달을 들라는 지시(진입 시기 두 칸 · 유력 달 종합 의무 · 답 구성)가 함께 실렸다.

반례가 있는 단언만 둔다(LLM 미호출 dry-run).
"""

from __future__ import annotations

import re
from datetime import date
from types import SimpleNamespace

import pytest

from saju_api.services import chat_service, report_service
from saju_engines import period_v2_config
from saju_engines.asked_side import (
    COMPOSITION_HEADER,
    NEG,
    POS,
    RECOMMEND_HEADER,
    SIDE_FAVORABLE,
    SIDE_NONE,
    keep_recommended,
)
from saju_engines.context_reducer import resolve_asked_side
from saju_engines.horizon import ENTRY_WINDOW_OFF_KINDS, HorizonPolicy
from saju_engines.job_move_gain import JOB_MOVE_GAIN_HEADER
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import IntentJson, SubjectKind, SubjectRef
from saju_shared_types.report import ReportPeriod, ReportSpec

_TODAY = date(2027, 1, 1)
# 庚申 丁亥 己亥 己巳 — 점검에서 목록 8개가 모두 불리한 달로 나온 명식.
_BIRTH = BirthInput(
    calendar_type="solar", birth_date=date(1980, 11, 22), birth_time="09:40",
    birth_place_name="서울", gender="male", reference_date=_TODAY,
)
# 辛亥 戊戌 — 월지 戌(기신)을 대운 辰이 충하는 명식(이직과 보수 블록이 실린다).
_MOVE_BIRTH = BirthInput(
    calendar_type="solar", birth_date=date(1971, 10, 12), birth_time="14:00",
    birth_place_name="서울", gender="male", reference_date=_TODAY,
)
_ENTRY_SLOT_BLOCK = "[진입 시기 두 칸 — 엔진 배정]"
_ENTRY_SLOT_DIRECTIVE = "[진입 시기 두 칸] "
_RANK_DUTY = "[유력 달 종합 — 엔진 확정 골자."
_NO_MONTH_FLOW = "달별 흐름은 풀지 말 것"


# ── 리포트: 대표 시점의 쪽별 배분 ────────────────────────────────────────────────────────
def _bodies(topic: str) -> dict[str, str]:
    """화면이 보내는 기간(이번 달 ~ 5년 뒤 12월)의 테마 리포트 섹션 본문."""
    spec = ReportSpec(
        product_code="RPT_FOCUS", subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start="2027-01", end="2032-12"),
    )
    return {c.section_id: c.body_prompt for c in report_service.plan_report(_BIRTH, spec, _TODAY)}


def _points(body: str) -> list[str]:
    """시점 목록 줄(named view 의 시점 줄)."""
    return [ln for ln in body.split("\n") if "(근거 관점 " in ln]


def _sides(body: str) -> tuple[int, int]:
    """시점 목록의 (결과 유리, 결과 불리) 줄 수."""
    pts = _points(body)
    return (
        sum(" · 결과 유리" in ln for ln in pts),
        sum(" · 결과 불리(주의)" in ln for ln in pts),
    )


def _line(text: str, head: str) -> str:
    """머리말로 시작하는 첫 줄(없으면 빈 문자열)."""
    return next((ln for ln in text.split("\n") if ln.startswith(head)), "")


def test_timing_section_list_follows_the_composition_in_the_six_year_window() -> None:
    w07 = _bodies("wealth")["W-07"]
    comp = _line(w07, COMPOSITION_HEADER)
    # 유리한 달 34 가운데 7달은 천간·지지가 같은 용·희신 오행으로 겹친 달이라 '섞인 달'로 넘어갔다
    # (용·희신 겹침, 2027-01-01 — 불리한 달 수는 그대로다).
    assert "결과가 유리한 달 27:" in comp and "결과가 불리한 달 28:" in comp
    fav, unfav = _sides(w07)
    # 종전에는 8시점이 모두 불리한 달이었다(0 / 8) — 구성 비율대로 유리한 달이 더 많이 실린다.
    assert len(_points(w07)) == 8 and fav > unfav >= 1


def test_recommended_months_are_in_the_timing_list() -> None:
    for topic, sid in (("wealth", "W-07"), ("relationship", "R-06")):
        body = _bodies(topic)[sid]
        rec = _line(body, RECOMMEND_HEADER).split("답은")[0]
        months = re.findall(r"(\d{4}-\d{2})\(", rec)
        shown = {ln[:7] for ln in _points(body)}
        # 종전에는 추천 줄의 달(금전 2032-05·2032-08, 애정 2027-05·2029-02)이 목록에 없었다.
        assert months and all(m in shown for m in months), (sid, months, sorted(shown))


def test_key_two_periods_take_one_from_each_side() -> None:
    bodies = _bodies("wealth")
    # 핵심 두 시점 — 종전에는 잘린 8시점이 모두 불리라 둘 다 불리한 달이었다.
    assert _sides(bodies["W-04"]) == (1, 1)


def test_flag_off_restores_the_rank_top_eight(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "ASKED_SIDE_ENABLED", False)
    w07 = _bodies("wealth")["W-07"]
    assert len(_points(w07)) == 8 and " · 결과 유리" not in w07


def _stub(period: str, score: int, side: str) -> SimpleNamespace:
    """쪽·점수만 가진 후보 대역."""
    return SimpleNamespace(period=period, score=score, side=side)


def _stub_side(c: SimpleNamespace) -> str:
    return str(c.side)


def test_keep_recommended_swaps_only_within_the_favorable_slots() -> None:
    # 순위 순(첫 축이 점수가 아닐 수 있다) — 유리 쪽 앞의 둘은 가능성 하한(70) 아래다.
    low1, low2 = _stub("2027-01", 40, POS), _stub("2027-02", 50, POS)
    rec1, rec2 = _stub("2027-05", 90, POS), _stub("2027-08", 80, POS)
    bad1, bad2 = _stub("2027-03", 95, NEG), _stub("2027-11", 85, NEG)
    ranked = [low1, bad1, low2, bad2, rec1, rec2]
    out = keep_recommended([low1, low2, bad1, bad2], ranked, _stub_side)
    assert [c.period for c in out] == ["2027-08", "2027-05", "2027-03", "2027-11"]
    # 유리 쪽 칸이 하나뿐이면 하나만 바꾼다 — 불리 쪽 칸은 건드리지 않는다.
    one = keep_recommended([low1, bad1, bad2], ranked, _stub_side)
    assert [c.period for c in one] == ["2027-05", "2027-03", "2027-11"]
    # 추천 후보가 이미 들어 있으면 그대로다.
    same = [rec1, rec2, bad1]
    assert keep_recommended(same, ranked, _stub_side) == same


# ── 채팅: 구조·연 단위 질문의 달 지시 ────────────────────────────────────────────────────
def _intent(**over: object) -> IntentJson:
    return IntentJson.model_validate(
        {"intent_id": "t-trait", "query_type": "domain_analysis", "domain": "career", **over}
    )


def _policy(kind: str) -> HorizonPolicy:
    return HorizonPolicy(kind=kind, months_detail=3, years_span=5, natal_fit=False, label="x")


def test_entry_slot_directive_is_not_reattached_on_year_unit_horizons() -> None:
    needed = chat_service._entry_window_directive_needed
    job = _intent(event_key="career_change")
    assert {"natal_trait", "year_when"} <= ENTRY_WINDOW_OFF_KINDS
    for kind in ("natal_trait", "year_when"):
        assert not needed(job, _policy(kind), is_retro=False, is_structural=False), kind
    # 지평이 없는 진입 질문(시점 명시)은 종전대로 붙인다(택일·구조 결정형은 후속 2 에서 같이 막았다
    # — test_asked_side_leftovers_20270101).
    assert needed(job, None, is_retro=False, is_structural=False)


def test_structure_turn_has_no_asked_side() -> None:
    q = "나는 이직할수록 연봉이 오르는 사주야?"
    kw = {"period_start": "2027-01", "current_label": "2026-12"}
    # '오르는'이 유리한 쪽 표지로 읽힌다 — 구조를 묻는 턴에서는 쪽을 가르지 않는다.
    assert resolve_asked_side(q, _intent(), **kw) == SIDE_FAVORABLE
    assert resolve_asked_side(q, _intent(), structure_turn=True, **kw) == SIDE_NONE


def _prompt(question: str) -> str:
    """질문 하나의 dry-run 프롬프트 전문."""
    return chat_service.chat(_MOVE_BIRTH, question, today=_TODAY, dry_run=True).prompt_preview or ""


@pytest.mark.parametrize(
    "question", ["나는 이직할수록 연봉이 오르는 사주야?", "이직을 자주 하는 게 나한테 맞아?"],
)
def test_trait_question_carries_no_month_duty(question: str) -> None:
    text = _prompt(question)
    assert _NO_MONTH_FLOW in text
    # 종전에는 아래 넷이 모두 실려 "달을 풀지 말 것"과 "달을 빠뜨리지 말 것"이 부딪혔다.
    assert _ENTRY_SLOT_BLOCK not in text and _ENTRY_SLOT_DIRECTIVE not in text
    assert _RANK_DUTY not in text
    assert not _line(text, COMPOSITION_HEADER) and "[답 구성 —" not in text
    # 구조 재료는 그대로 실린다.
    assert JOB_MOVE_GAIN_HEADER in text


def test_year_question_carries_no_entry_slots() -> None:
    text = _prompt("몇 년도에 이직하게 될까?")
    assert "월별 나열은 하지 말고" in text
    assert _ENTRY_SLOT_BLOCK not in text and _ENTRY_SLOT_DIRECTIVE not in text


def test_month_timing_question_keeps_the_entry_slots() -> None:
    text = _prompt("언제 이직하게 될까?")
    assert _ENTRY_SLOT_BLOCK in text and _ENTRY_SLOT_DIRECTIVE in text
