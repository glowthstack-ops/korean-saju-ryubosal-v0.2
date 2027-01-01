"""묻는 쪽 가르기 후속 2 — 지난 후속에서 고치지 않고 남긴 네 자리와 날 고르기 분류(2027-01-01).

1. 택일("이력서 넣기 좋은 날 알려줘")·구조 결정형("퇴사하고 이직해도 될까?") 질문에 진입 시기 두
   칸이 다시 붙어, 지평의 첫 문단 지시("추천일을 먼저"·"원국 기준 적합성을 먼저")와 두 칸 배정의
   "첫 문단은 '유력한 달을 찾아보니 ○월…'로 시작"이 같은 입력에 실렸다.
2. 요약형 섹션(첫 장 결론·기간 종합)의 근거 블록이 가장 이른 두 시점 것이었다.
3. 연 단위 표("몇 년도에 이직하게 될까?")의 종합 머리말·줄 설명이 '달'이었다.
4. 총운·한해풀이의 전역 후보 8시점이 순위 상위라 한쪽으로 몰렸다(유리한 달이 40개인 6년 창에서
   8시점이 모두 불리한 달).
5. "이직하기 좋은 날 잡아줘"·"면접 보기 좋은 날 골라줘"가 택일이 아니라 분야 개요로 분류됐다.

반례가 있는 단언만 둔다(LLM 미호출 dry-run).
"""

from __future__ import annotations

from datetime import date

import pytest

from saju_api.services import chat_service, report_service
from saju_engines import period_v2_config
from saju_engines.asked_side import NEG, POS, SIDE_RANK_HEADER, SIDE_RANK_HEADER_YEAR
from saju_engines.context_reducer import (
    DUTY_RANK_HEADER,
    SINGLE_PERIOD_SUMMARY_HEADER,
    TIMELINE_OPTIONAL_RANK_HEADER,
    rank_summary_header,
)
from saju_engines.horizon import ENTRY_WINDOW_OFF_KINDS, HorizonPolicy
from saju_engines.query_parser import parse_message
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.events import EventKey
from saju_shared_types.intent import IntentJson, SubjectKind, SubjectRef
from saju_shared_types.report import ReportPeriod, ReportSpec

_TODAY = date(2027, 1, 1)
# 庚申 丁亥 己亥 己巳 — 점검에서 전역 후보 8시점이 모두 불리한 달로 나온 명식.
_BIRTH = BirthInput(
    calendar_type="solar", birth_date=date(1980, 11, 22), birth_time="09:40",
    birth_place_name="서울", gender="male", reference_date=_TODAY,
)
_CHAT_BIRTH = BirthInput(
    calendar_type="solar", birth_date=date(1971, 10, 12), birth_time="14:00",
    birth_place_name="서울", gender="male", reference_date=_TODAY,
)
_ENTRY_SLOT_BLOCK = "[진입 시기 두 칸 — 엔진 배정]"
_ENTRY_SLOT_DIRECTIVE = "[진입 시기 두 칸] "
_RANK_ROW_HEADS = ("1위 ", "2위 ", "3위 ", "4위 ", "5위 ")


def _prompt(question: str) -> str:
    """질문 하나의 dry-run 프롬프트 전문."""
    res = chat_service.chat(_CHAT_BIRTH, question, today=_TODAY, dry_run=True)
    return res.prompt_preview or ""


def _line(text: str, head: str) -> str:
    """머리말로 시작하는 첫 줄(없으면 빈 문자열)."""
    return next((ln for ln in text.split("\n") if ln.startswith(head)), "")


# ── 1. 진입 시기 두 칸 — 지평이 끈 종류에는 다시 붙이지 않는다 ───────────────────────────
def _intent(**over: object) -> IntentJson:
    return IntentJson.model_validate(
        {"intent_id": "t-left", "query_type": "domain_analysis", "domain": "career", **over}
    )


def _policy(kind: str, *, entry_window: bool = False) -> HorizonPolicy:
    return HorizonPolicy(
        kind=kind, months_detail=3, years_span=5, natal_fit=False, label="x",
        entry_window=entry_window,
    )


def test_entry_slots_are_not_reattached_where_the_horizon_turned_them_off() -> None:
    needed = chat_service._entry_window_directive_needed
    job = _intent(event_key="job_gain")
    assert ENTRY_WINDOW_OFF_KINDS == {"structural", "natal_trait", "date_window", "year_when"}
    for kind in sorted(ENTRY_WINDOW_OFF_KINDS):
        assert not needed(job, _policy(kind), is_retro=False, is_structural=False), kind
    # 지평이 없는 진입 질문(시점 명시)과, 두 칸을 끄지 않는 지평인데 지평 지시에 두 칸이 없는
    # 경우는 종전대로 붙인다. 지평 지시에 이미 들어 있으면 중복으로 붙이지 않는다.
    assert needed(job, None, is_retro=False, is_structural=False)
    assert needed(job, _policy("domain_default"), is_retro=False, is_structural=False)
    assert not needed(
        job, _policy("domain_default", entry_window=True), is_retro=False, is_structural=False,
    )


@pytest.mark.parametrize(
    ("question", "first_paragraph_rule"),
    [
        ("이력서 넣기 좋은 날 알려줘", "추천일을 먼저 제시"),
        ("퇴사하고 이직해도 될까?", "원국 기준 적합성"),
    ],
)
def test_date_pick_and_structural_turns_carry_no_entry_slots(
    question: str, first_paragraph_rule: str,
) -> None:
    text = _prompt(question)
    assert first_paragraph_rule in text
    # 종전에는 두 칸 배정의 "첫 문단은 '유력한 달을 찾아보니 ○월…'로 시작"이 함께 실렸다.
    assert _ENTRY_SLOT_BLOCK not in text and _ENTRY_SLOT_DIRECTIVE not in text


def test_explicit_month_question_keeps_the_entry_slots() -> None:
    text = _prompt("이번 3월에 이직할 수 있을까?")
    assert _ENTRY_SLOT_BLOCK in text and _ENTRY_SLOT_DIRECTIVE in text


# ── 3. 연 단위 표의 머리말·줄 설명 ──────────────────────────────────────────────────────
def test_rank_header_follows_the_table_unit() -> None:
    flags = {"single": False, "overview": False, "no_duty": False, "side_asked": False}
    # 월 단위 머리말은 종전 문구 그대로다.
    assert rank_summary_header(yearly=False, **flags) == DUTY_RANK_HEADER
    assert rank_summary_header(yearly=False, **{**flags, "side_asked": True}) == SIDE_RANK_HEADER
    assert (
        rank_summary_header(yearly=False, **{**flags, "no_duty": True})
        == TIMELINE_OPTIONAL_RANK_HEADER
    )
    assert (
        rank_summary_header(yearly=False, **{**flags, "single": True})
        == SINGLE_PERIOD_SUMMARY_HEADER
    )
    assert (
        rank_summary_header(yearly=True, **{**flags, "side_asked": True})
        == SIDE_RANK_HEADER_YEAR
    )
    # 연 단위 머리말에는 '달'이 남지 않는다(다섯 틀 모두).
    for key in (None, *flags):
        header = rank_summary_header(yearly=True, **{**flags, **({key: True} if key else {})})
        assert "달" not in header and "해" in header, (key, header)


def test_year_question_summary_speaks_in_years() -> None:
    text = _prompt("몇 년도에 이직하게 될까?")
    assert "[유력 해 종합 — 엔진 확정 골자." in text and "[유력 달 종합" not in text
    rows = [ln for ln in text.split("\n") if ln.startswith(_RANK_ROW_HEADS)]
    # 종전에는 '1위 2027 丁未' 줄에 "이 달의 주된 신호는"이 붙었다.
    assert rows and not any("이 달의" in ln for ln in rows)
    assert any("이 해의" in ln for ln in rows)


def test_month_question_summary_still_speaks_in_months() -> None:
    text = _prompt("언제 이직하게 될까?")
    assert "[유력 달 종합 — 엔진 확정 골자." in text and "[유력 해 종합" not in text


# ── 5. 날 고르기 분류(이직·면접) ────────────────────────────────────────────────────────
@pytest.mark.parametrize(
    ("question", "event_key"),
    [
        ("이직하기 좋은 날 잡아줘", EventKey.CAREER_CHANGE),
        ("이직하기 좋은 날짜 알려줘", EventKey.CAREER_CHANGE),
        ("면접 보기 좋은 날 골라줘", EventKey.JOB_GAIN),
        ("면접 보기 괜찮은 날은 없어?", EventKey.JOB_GAIN),
    ],
)
def test_job_move_and_interview_day_questions_are_date_picks(
    question: str, event_key: EventKey,
) -> None:
    intent = parse_message(question, _TODAY).intents[0]
    assert str(intent.query_type) == "date_recommendation"
    assert intent.event_key is event_key


@pytest.mark.parametrize(
    "question",
    [
        "이직하면 좋은 날이 올까?",      # 형편이 풀리는 때를 묻는 관용 표현
        "면접 날짜가 잡혔는데 붙을까?",  # 결과 질문
        "오늘 면접 봤는데 붙을까?",
        "이직하는 게 좋을까?",
        "면접 잘 볼 수 있을까?",
    ],
)
def test_other_job_move_and_interview_questions_are_not_date_picks(question: str) -> None:
    intent = parse_message(question, _TODAY).intents[0]
    assert str(intent.query_type) != "date_recommendation"


def test_interview_word_alone_is_not_a_job_gain_event() -> None:
    # 면접을 취업 사건으로 보는 것은 날을 고르는 질문에서만이다.
    assert parse_message("면접 잘 볼 수 있을까?", _TODAY).intents[0].event_key is None


def test_date_table_label_follows_the_asked_act() -> None:
    label = chat_service._date_purpose_label
    job, move = "취업 서류 제출", "이직 서류 제출"
    assert label(EventKey.JOB_GAIN, job, "이력서 넣기 좋은 날 알려줘") == job
    assert label(EventKey.JOB_GAIN, job, "면접 보기 좋은 날 골라줘") == "면접"
    assert label(EventKey.JOB_GAIN, job, "입사 날짜 언제로 잡는 게 좋을까?") == "입사일"
    assert label(EventKey.CAREER_CHANGE, move, "이직하기 좋은 날 잡아줘") == "이직 일정"
    # 서류를 내는 말이 있으면 기본 라벨이다.
    assert label(EventKey.JOB_GAIN, job, "입사 지원서 내기 좋은 날") == job
    assert label(EventKey.CAREER_CHANGE, move, "이직 지원서 넣기 좋은 날") == move
    assert label(EventKey.JOB_GAIN, job, "") == job


@pytest.mark.parametrize(
    ("question", "label"),
    [("면접 보기 좋은 날 골라줘", "면접"), ("이직하기 좋은 날 잡아줘", "이직 일정")],
)
def test_job_move_and_interview_day_turns_get_the_date_table(question: str, label: str) -> None:
    text = _prompt(question)
    # 종전에는 추천일 표 없이 12개월 표와 두 칸 배정이 실렸다.
    assert _line(text, "[택일 결과 — ").startswith(f"[택일 결과 — {label} · ")
    assert "택일 탐색 창" in text
    assert _ENTRY_SLOT_BLOCK not in text


# ── 2·4. 리포트: 요약형 섹션의 근거 범위 · 전역 후보의 쪽별 배분 ─────────────────────────
def _report(
    monkeypatch: pytest.MonkeyPatch, product: str, topic: str | None, start: str, end: str,
) -> tuple[dict[str, str], report_service._ReportData]:
    """리포트 섹션 본문과 그 리포트의 데이터 객체."""
    held: list[report_service._ReportData] = []
    init = report_service._ReportData.__init__

    def _capture(self: report_service._ReportData, *args: object, **kwargs: object) -> None:
        init(self, *args, **kwargs)  # type: ignore[arg-type]
        held.append(self)

    monkeypatch.setattr(report_service._ReportData, "__init__", _capture)
    spec = ReportSpec(
        product_code=product, subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start=start, end=end),
    )
    bodies = {c.section_id: c.body_prompt for c in report_service.plan_report(_BIRTH, spec, _TODAY)}
    return bodies, held[-1]


def _summary_support_sides(data: report_service._ReportData, section_id: str) -> list[str]:
    policy = report_service._SECTION_EVIDENCE_POLICY[section_id]
    assert policy.mode == report_service.MODE_SUMMARY
    res = report_service._policy_evidence(data, policy, section_id)
    return sorted(data.side_of(c) for c in res.support_candidates)


def test_summary_sections_take_support_from_both_sides(monkeypatch: pytest.MonkeyPatch) -> None:
    _, data = _report(monkeypatch, "RPT_FOCUS", "wealth", "2027-01", "2032-12")
    for sid in ("W-01", "W-06"):
        assert _summary_support_sides(data, sid) == sorted([NEG, POS]), sid


def test_flag_off_restores_the_earliest_two_as_summary_support(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(period_v2_config, "ASKED_SIDE_ENABLED", False)
    _, data = _report(monkeypatch, "RPT_FOCUS", "wealth", "2027-01", "2032-12")
    policy = report_service._SECTION_EVIDENCE_POLICY["W-06"]
    res = report_service._policy_evidence(data, policy, "W-06")
    views = tuple(data.evidence_bundle.view(v) for v in policy.view_ids)  # type: ignore[union-attr]
    clusters = report_service._section_period_clusters(tuple(v for v in views if v is not None))
    assert [c.period for c in res.support_candidates] == [cl.period for cl in clusters[:2]]


def _global_sides(data: report_service._ReportData) -> list[str]:
    return [data.side_of(c) for c in data.candidates]


def test_full_report_global_candidates_are_split_by_side(monkeypatch: pytest.MonkeyPatch) -> None:
    bodies, data = _report(monkeypatch, "RPT_FULL", None, "1980-01", "2070-12")
    sides = _global_sides(data)
    # 종전에는 8시점이 모두 불리한 달이었다(유리 40 · 불리 32 · 섞임 10 인 기간).
    assert len(sides) == 8 and sides.count(POS) >= 3 and sides.count(NEG) >= 3
    # 행동 전략 섹션의 후보 블록이 그 8시점을 싣는다.
    f19 = bodies["F-19"]
    assert all(f"[{c.period} " in f19 for c in data.candidates)
    assert {c.period for c in data.candidates} == set(data.period_groups)


def test_flag_off_restores_the_rank_top_global_candidates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(period_v2_config, "ASKED_SIDE_ENABLED", False)
    _, data = _report(monkeypatch, "RPT_FULL", None, "1980-01", "2070-12")
    sides = _global_sides(data)
    assert len(sides) == 8 and sides.count(POS) == 0
