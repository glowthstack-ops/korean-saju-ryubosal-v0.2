"""묻는 쪽 가르기의 배선 — 채팅 입력과 리포트 섹션 본문(2027-01-01 데굴님 확정).

실답: 2026-12-31 에 물은 "27년 재물운"의 후보가 점수 순 상위 다섯이라, 유리한 달이 더 많은
해인데 불리한 달 넷이 목록을 채웠다. 이제 쪽을 먼저 가르고 그 안에서 가능성 순으로 고른다.
반례가 있는 단언만 둔다(LLM 미호출 dry-run).
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from saju_api.services import chat_service, report_service
from saju_engines import period_v2_config
from saju_engines.asked_side import (
    COMPOSITION_HEADER,
    RECOMMEND_HEADER,
    SIDE_RANK_HEADER,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import SubjectKind, SubjectRef
from saju_shared_types.report import ReportPeriod, ReportSpec

_TODAY = date(2026, 12, 31)
# 庚申 丁亥 己亥 己巳 — 실답이 나온 명식.
_BIRTH = BirthInput(
    calendar_type="solar", birth_date=date(1980, 11, 22), birth_time="09:40",
    birth_place_name="서울", gender="male", reference_date=_TODAY,
)
_CAND_RE = re.compile(
    r"^재물 변화 @ (\d{4}-\d{2})\([^\n]*\n  결과 유불리: (유리|불리)", re.MULTILINE
)
_RANK_DUTY = "[유력 달 종합 — 엔진 확정 골자."


def _prompt(question: str) -> str:
    """질문 하나의 dry-run 프롬프트 전문."""
    return chat_service.chat(_BIRTH, question, today=_TODAY, dry_run=True).prompt_preview or ""


def _line(text: str, head: str) -> str:
    """머리말로 시작하는 첫 줄(없으면 빈 문자열)."""
    return next((ln for ln in text.split("\n") if ln.startswith(head)), "")


def test_overall_question_carries_composition_and_mixed_candidates() -> None:
    text = _prompt("27년 재물운은 어때?")
    comp = _line(text, COMPOSITION_HEADER)
    assert "'재물 변화' 기준" in comp
    assert "결과가 불리한 달 4: 2027년 2·3·11·12월" in comp
    # 4월은 유불리 값은 유리인데 천간이 기신이라 '섞인 달'로 따로 센다. 6월(丙午)은 천간·지지가
    # 같은 희신 오행으로 겹친 달이라 '유리'로 세지 않는다(용·희신 겹침, 2027-01-01).
    assert "유불리가 섞인 달 2: 2027년 4·6월" in comp
    sides = [side for _m, side in _CAND_RE.findall(text)]
    # 종전에는 다섯 가운데 넷이 불리였다 — 구성 비율대로 유리한 달이 더 많이, 먼저 실린다.
    assert sides.count("유리") > sides.count("불리") >= 1 and sides[0] == "유리"
    assert "[답 구성 — 좋고 나쁨 전체를 묻는 질문]" in text
    # 구성 줄은 후보 목록 앞에 있다.
    assert text.index(COMPOSITION_HEADER) < text.index("[이벤트 후보 —")


def test_unfavorable_question_lists_unfavorable_months_by_probability() -> None:
    text = _prompt("27년에 돈 조심해야 하는 달은?")
    found = _CAND_RE.findall(text)
    assert found and all(side == "불리" for _m, side in found)
    assert [m for m, _s in found][0] == "2027-12"  # 그 쪽 안에서 가능성이 가장 높은 달이 맨 앞
    assert "[답 구성 — 결과가 불리한 쪽을 묻는 질문]" in text
    # 달 강도 순위의 '누락 금지' 의무를 싣지 않는다(묻지 않은 쪽의 달이 골자로 오른다).
    assert SIDE_RANK_HEADER in text and _RANK_DUTY not in text


def test_favorable_question_lists_only_favorable_months() -> None:
    text = _prompt("27년에 돈 들어오는 달은 언제야?")
    found = _CAND_RE.findall(text)
    assert found and all(side == "유리" for _m, side in found)
    assert "2027-04" not in [m for m, _s in found]  # 섞인 달은 유리한 쪽으로 싣지 않는다


def test_event_timing_question_gets_the_recommend_line() -> None:
    text = _prompt("언제 결혼할 수 있을까?")
    assert _line(text, COMPOSITION_HEADER) and _line(text, RECOMMEND_HEADER)
    assert _RANK_DUTY in text  # 사건 시기 질문은 달 강도 순위 의무를 그대로 둔다


def test_entry_event_timing_uses_the_entry_slot_recommendation() -> None:
    text = _prompt("언제 이직하게 될까?")
    # 진입 사건은 [진입 시기 두 칸]이 맡는다 — 일반 구성·추천 줄을 겹쳐 싣지 않는다.
    assert not _line(text, COMPOSITION_HEADER) and not _line(text, RECOMMEND_HEADER)
    assert (
        "조건이 나은 달(신호는 더 약하지만 조건이 순조인 달): 2027-05(乙巳)·2027-08(戊申)" in text
    )


def test_decision_question_keeps_the_legacy_selection() -> None:
    text = _prompt("이직하는 게 좋을까?")
    assert not _line(text, COMPOSITION_HEADER) and "[답 구성 —" not in text


def test_flag_off_restores_the_score_order(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "ASKED_SIDE_ENABLED", False)
    text = _prompt("27년 재물운은 어때?")
    assert not _line(text, COMPOSITION_HEADER) and "[답 구성 —" not in text
    months = [m for m, _s in _CAND_RE.findall(text)]
    assert months[0] == "2027-12"  # 점수 순 — 가장 높은 달이 맨 앞


# ── 리포트 ───────────────────────────────────────────────────────────────────
def _bodies(topic: str) -> dict[str, str]:
    spec = ReportSpec(
        product_code="RPT_FOCUS", subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start="2027-01-01", end="2027-12-31"),
    )
    return {c.section_id: c.body_prompt for c in report_service.plan_report(_BIRTH, spec, _TODAY)}


def test_report_timing_section_carries_composition_and_recommendation() -> None:
    body = _bodies("wealth")
    w07 = body["W-07"]
    assert "결과가 불리한 달 4: 2027년 2·3·11·12월" in _line(w07, COMPOSITION_HEADER)
    assert "2027-01(辛丑) · 2027-08(戊申)" in _line(w07, RECOMMEND_HEADER)
    assert " · 결과 유리" in w07 and " · 결과 불리(주의)" in w07
    # 핵심 두 시점 섹션 — 종전에는 가장 이른 두 달(1·2월)이었다. 순위 상위에서 쪽별로 하나씩.
    w04 = [ln for ln in body["W-04"].split("\n") if "(근거 관점 " in ln]
    assert [ln[:7] for ln in w04] == ["2027-01", "2027-12"]
    assert "결과 유리" in w04[0] and "결과 불리(주의)" in w04[1]


def test_report_entry_section_recommends_through_the_entry_slots() -> None:
    j06 = _bodies("career")["J-06"]
    assert _line(j06, COMPOSITION_HEADER)
    # 진입 시기 두 칸이 붙는 섹션은 일반 추천 줄 대신 두 칸 지시문의 추천 문장을 쓴다.
    assert not _line(j06, RECOMMEND_HEADER)
    assert (
        "추천하는 달(" in j06
        or "조건이 나은 달(" in j06
        or "'추천할 달이 없다'고 쓰지 말고" in j06
    )


def test_report_does_not_touch_the_cached_chart() -> None:
    # 종전에는 리포트 준비가 캐시된 계산 결과의 월운 목록을 예측 창 전체로 늘려, 같은 명식의 이후
    # 채팅 입력에 그 해의 달 후보가 섞였다.
    from saju_api.services.manse_service import calculate

    def _labels() -> list[str]:
        cycles = calculate(_BIRTH).luck_cycles
        assert cycles is not None
        return [p.label for p in cycles.monthly_luck]

    before = _labels()
    _bodies("wealth")
    after = _labels()
    assert before == after and len(before) == 12


def test_report_flag_off_has_no_side_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "ASKED_SIDE_ENABLED", False)
    body = _bodies("wealth")
    assert not _line(body["W-07"], COMPOSITION_HEADER) and " · 결과 유리" not in body["W-07"]
    w04 = [ln[:7] for ln in body["W-04"].split("\n") if "(근거 관점 " in ln]
    assert w04 == ["2027-01", "2027-02"]  # 종전: 가장 이른 두 시점
