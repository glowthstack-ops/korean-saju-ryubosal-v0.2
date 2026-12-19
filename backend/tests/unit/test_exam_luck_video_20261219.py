"""합격운(시험운) 영상 대조 — 시험 날 기준·공부 구조·주의 신호·사전 교정·배선 검증 (2026-12-19).

데굴님이 제공한 영상 스크립트(수능 사례 명식 甲申·己巳·丙申·癸巳)를 대조해 ① 시험 날과 발표 날이
함께 있는 질문의 기준 날과 날짜 지시문 ② 시점 없는 '공부 사주인가' 질문의 원국 풀이 라우팅과
[원국 공부 구조] 블록 ③ 합격 형태 층의 寅巳申 줄 ④ [합격 기류 읽는 법]의 준비 전제 ⑤ 식신+편관
합격 쌍 ⑥ 입학·시험 사건의 도식 상쇄 제외 ⑦ [시험운 주의 신호] 블록 ⑧ 공부할 나이의 식상·재성·
비겁 대운 문구를 반영했다. ⑦·⑧과 공부 구조는 서술 전용이다 — 점수·합격 기류 표지·판정 불변,
불합격 확정 금지. 대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_EXAM_LUCK_VIDEO.md.
"""

from __future__ import annotations

import inspect
import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import exam_caution_lens as C
from saju_engines import exam_form_lens as F
from saju_engines import luck_phase as lp
from saju_engines import period_v2_config
from saju_engines import study_structure as S
from saju_engines.dictionaries import (
    EXAM_CAUTION_LENS_IDS,
    EXAM_FORM_LENS_IDS,
    STUDY_STRUCTURE_IDS,
    ExamCautionLensFile,
    StudyStructureFile,
    _lint_exam_caution_lens,
    _lint_study_structure,
    lint_dictionaries,
    validate_dictionaries,
)
from saju_engines.exam_outcome_modifier import ExamOutcomeModifier
from saju_engines.llm_event_serializer import EXAM_CURRENT_RULE
from saju_engines.query_parser import is_study_structure_question
from saju_engines.time_parser import parse_time
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.event_engine import EventCandidateV2, TenGod

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
_CAUTION = "[시험운 주의 신호 — 그 해 세운 글자"
_STUDY = "[원국 공부 구조 — 월지·연주로 보는 공부와의 거리"
_STAGE = "공부할 나이의 식상·재성·비겁 대운"

# 강의 사례 — 甲申·己巳·丙申·癸巳(丙 일간, 월지 巳 비견, 연주 甲申 = 편인·편재·12운성 병),
# 대운 辛未 2020–2030(16–25세, 정재·상관).
_CASE = BirthInput(
    birth_date=date(2004, 5, 17), birth_time=time(10, 30), birth_place_name="서울", gender="male",
)


def _text(lines: list[str]) -> str:
    return "\n".join(lines)


def _cand(event: str) -> EventCandidateV2:
    return EventCandidateV2(event_key=event, period="2024", score=60)


# ── 합격 기류 사전 교정(⑤·⑥) ────────────────────────────────────────────────


def test_food_with_seven_killings_is_a_pass_pattern() -> None:
    """식신+편관(식신제살)은 합격 기류 표지를 붙인다 — 상관+편관은 붙이지 않는다."""
    eng = ExamOutcomeModifier(_DICTS)
    hit = eng.apply([_cand("education_admission")], {TenGod.SHISHEN, TenGod.QISHA})[0]
    assert "EXAM_PASS_식신제살" in hit.reason_codes
    assert hit.contributions["fav_adj"] == pytest.approx(0.15)
    cand = _cand("education_admission")
    assert eng.apply([cand], {TenGod.SHANGGUAN, TenGod.QISHA})[0] is cand


def test_dosik_offset_is_skipped_for_admission_only() -> None:
    """편인+식신 상쇄는 입학·시험 사건에서만 뺀다 — 취업·승진 사건에서는 그대로 상쇄한다."""
    eng = ExamOutcomeModifier(_DICTS)
    gods = {TenGod.PIANYIN, TenGod.SHISHEN, TenGod.ZHENGCAI}  # 식신생재 +0.15 / 도식 −0.2
    exam = eng.apply([_cand("education_admission")], gods)[0]
    assert "EXAM_PASS_식신생재" in exam.reason_codes
    assert exam.contributions["fav_adj"] == pytest.approx(0.15)
    for key in ("job_gain", "promotion"):
        cand = _cand(key)
        assert eng.apply([cand], gods)[0] is cand, key


# ── 합격 형태 층의 寅巳申 줄(③) ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("day_branch", "ganji", "expected"),
    [
        ("申", "壬寅", True), ("申", "乙巳", True), ("申", "戊申", True),  # 같은 글자 포함
        ("寅", "乙巳", True),
        ("申", "甲辰", False),  # 세운 지지가 寅巳申이 아님
        ("午", "壬寅", False),  # 일지가 寅巳申이 아님
        (None, "壬寅", False),  # 일지를 넘기지 않으면 보지 않는다
    ],
)
def test_insashin_line_needs_day_branch_and_year_branch(
    day_branch: str | None, ganji: str, expected: bool,
) -> None:
    judged = F.judge_year(
        Stem("丙"), "2022", ganji,
        day_branch=Branch(day_branch) if day_branch else None,
    )
    assert judged is not None
    assert ("natal_insashin" in judged.forms) is expected
    assert judged.insashin_day_branch == (day_branch if expected else "")


def test_insashin_line_is_carried_with_both_letters() -> None:
    assert "natal_insashin" in EXAM_FORM_LENS_IDS and len(EXAM_FORM_LENS_IDS) == 10
    body = _text(F.exam_form_block(calculate(_CASE), [("2022", "")]))
    assert "일지 申 × 세운 지지 寅(寅巳申)" in body
    assert "국가고시나 국가 자격시험처럼 문턱이 높은 시험과 결이 맞는 해" in body


@pytest.mark.parametrize(
    ("day_master", "ganji", "expected"),
    [
        ("丙", "壬寅", True),   # 장생 · 편관·편인
        ("己", "丁巳", True),   # 제왕 · 편인·정인
        ("丙", "丙午", False),  # 제왕이지만 천간이 비견
        ("戊", "乙巳", True),   # 건록 · 정관·편인
        ("丙", "乙巳", False),  # 건록이지만 지지 본기가 비견 — 십성을 먼저 본다
        ("丁", "己酉", False),  # 장생이지만 지지 본기가 편재
        ("丙", "甲辰", False),  # 관대 — 면접 줄이 맡는다
        ("丙", "癸卯", False),  # 목욕
    ],
)
def test_strong_stage_line_yields_to_unfavorable_gods(
    day_master: str, ganji: str, expected: bool,
) -> None:
    """건록·제왕·장생 줄 — 그 해 세운에 상관·편재·비견이 들면 싣지 않는다."""
    judged = F.judge_year(Stem(day_master), "2030", ganji)
    assert judged is not None
    assert ("stage_strong" in judged.forms) is expected


# ── 시험운 주의 신호(⑦) ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("luck", "natal", "kind"),
    [
        ("寅", "申", "충"),
        ("巳", "申", "형"),   # 육합이 함께 서는 쌍 — 파로 세지 않고 형으로 남는다
        ("寅", "亥", None),   # 육합 쌍의 파는 세지 않는다
        ("午", "午", "형"),   # 자형
        ("巳", "巳", None),   # 자형이 아닌 같은 글자
        ("子", "酉", "파"),
        ("辰", "未", None),   # 강의가 '파'라 했으나 육파가 아니다
        ("卯", "申", None),
    ],
)
def test_branch_hit_kind(luck: str, natal: str, kind: str | None) -> None:
    assert C.branch_hit_kind(Branch(luck), Branch(natal)) == kind


@pytest.mark.parametrize(
    ("year", "ganji", "factors"),
    [
        ("2022", "壬寅", ("branch_hit",)),                # 편관·편인 — 申과 충·巳와 형
        ("2023", "癸卯", ("stage_low",)),                 # 정관·정인 — 卯는 丙의 목욕지
        ("2024", "甲辰", ()),                             # 편인·식신·관대 — 신호 없음
        ("2025", "乙巳", ("scatter_gods", "branch_hit")),  # 지지 비견 · 申과 형
        ("2027", "丁未", ("scatter_gods",)),              # 지지 상관(천간 겁재는 꼽지 않는다)
        ("2028", "戊申", ("scatter_gods", "stage_low", "branch_hit")),  # 지지 편재 · 병 · 巳와 형
    ],
)
def test_caution_factors_on_lecture_case(year: str, ganji: str, factors: tuple[str, ...]) -> None:
    judged = C.judge_year(calculate(_CASE), year, ganji)
    assert judged is not None and judged.factors == factors


def test_caution_block_lines_and_limits() -> None:
    result = calculate(_CASE)
    lines = C.exam_caution_block(result, [("2028", ""), ("2027", ""), ("2025", "")])
    body = _text(lines)
    assert lines[0] == C.EXAM_CAUTION_HEADER and lines[-1] == C.EXAM_CAUTION_RULE
    assert "세운 2025 乙巳: 천간 乙 = 정인 / 지지 巳 = 비견 — 지지 비견 · 원국 연지 申과 형" in body
    assert "- [2025·2028] 세운에 상관·편재·비견이 드는 해" in body
    # 신호가 하나뿐인 해(2027 — 지지 상관)는 싣지 않는다(둘 이상 겹친 해만).
    assert C.MIN_FACTORS == 2 and "2027" not in body
    # 병지 덧말은 병인 해에만 붙는다.
    assert "(2028년) " in body and "(2025년) " not in body
    # 공통 문장 — 더 노력이 필요하다는 고지와 '불리 ≠ 떨어짐'.
    assert "준비는 평소보다 더 해야 한다" in body and "떨어진다는 뜻이 아니다" in body
    # 반례 — 신호가 없거나 하나뿐인 해만 있으면 블록이 없다(걱정 없다는 말도 싣지 않는다).
    # 영상이 유리하게 푼 2022(충 하나)·2023(목욕 하나)·2024(없음)가 여기에 든다.
    for year in ("2022", "2023", "2024", "2027"):
        assert C.exam_caution_block(result, [(year, "")]) == [], year
    # 반례 — 세운 해가 상한을 넘으면 블록이 없다.
    many = [(str(y), "") for y in range(2022, 2022 + C.MAX_YEARS + 1)]
    assert C.exam_caution_block(result, many) == []


def test_caution_rule_keeps_pass_policy_boundaries() -> None:
    """불합격 확정 금지·유리 먼저·겹친 수만큼 무게 — 규칙 문장에 못박는다."""
    rule = C.EXAM_CAUTION_RULE
    for part in (
        "불합격·탈락으로 말하지 말 것", "유리한 쪽을 먼저", "신호가 둘 이상 겹친 해만 실었다",
    ):
        assert part in rule, part
    assert "준비 없이 운만으로 붙는다고 말하지 말 것" in EXAM_CURRENT_RULE
    assert "[시험운 주의 신호] 블록에 실린 해에만" in EXAM_CURRENT_RULE
    # 종전 정책 문장은 그대로다 — 표지가 없는 기간은 관련 신호 없음.
    assert "신호가 없다는 뜻이지 불리하다는 뜻이 아니다" in EXAM_CURRENT_RULE


# ── 원국 공부 구조(②) ───────────────────────────────────────────────────────


def test_study_structure_on_lecture_case(monkeypatch) -> None:
    result = calculate(_CASE)
    judged = S.judge(result)
    assert judged is not None
    assert judged.items == ("month_peer", "year_seal", "year_weak")
    assert judged.month_god == "비견" and judged.year_stage == "병"
    lines = S.study_structure_block(result)
    body = _text(lines)
    assert lines[0] == S.STUDY_STRUCTURE_HEADER and lines[-1] == S.STUDY_STRUCTURE_RULE
    assert "월지 巳 = 비견" in body and "연주 甲申: 천간 甲 = 편인" in body
    assert "인성 — 연간 편인" in body
    # 병지 덧말 — 연지가 병일 때만.
    assert "병은 왔다 갔다 하는 기운이라" in body
    assert "'공부를 못한다'·'공부와 인연이 없다'로 말하지 말 것" in S.STUDY_STRUCTURE_RULE
    monkeypatch.setattr(period_v2_config, "STUDY_STRUCTURE_ENABLED", False)
    assert S.study_structure_block(result) == []


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("저는 공부 사주인가요? 공부로 풀릴까요?", True),
        ("우리 아이는 공부 머리가 있나요?", True),
        ("제가 공부랑 맞나요?", True),
        ("공부로 성공할 수 있을까요?", True),
        ("공부 쪽으로 가야 할까요 기술을 배워야 할까요", True),
        ("올해 공부운 어때요", False),
        ("내년에 시험 붙을까요", False),
        ("공부 계획 어떻게 세울까요", False),
        ("공부로 스트레스 받는데 어쩌죠", False),
        ("공부 사주예요.", False),  # 평서문
    ],
)
def test_study_structure_question_form(question: str, expected: bool) -> None:
    assert is_study_structure_question(question) is expected


def test_timeless_study_question_goes_to_chart_reading() -> None:
    today = date(2024, 3, 10)
    res = chat_service.chat(_CASE, "저는 공부 사주인가요? 공부로 풀릴까요?", today, dry_run=True)
    intent = res.intents[0]
    assert intent.query_type.value == "chart_analysis" and intent.domain.value == "education"
    preview = res.prompt_preview or ""
    assert _STUDY in preview and _STAGE in preview
    assert "[답변 지평] 이 질문의 답변 지평은 '향후 12개월'" not in preview
    # 반례 — 시점이 있으면 종전대로 학업 분야 운이다(공부 구조 블록은 학업 질문이라 함께 실린다).
    timed = chat_service.chat(_CASE, "올해 공부운 어때요?", today, dry_run=True)
    assert timed.intents[0].query_type.value == "domain_analysis"
    assert _STUDY in (timed.prompt_preview or "")


# ── 시험 날 기준·날짜 지시문(①) ─────────────────────────────────────────────


@pytest.mark.parametrize(
    ("question", "today", "anchors"),
    [
        (
            "11월 14일이 수능이고 발표는 12월 6일인데 합격할 수 있을까?", date(2024, 9, 10),
            [("수능", "2024-11-14"), ("발표", "2024-12-06")],
        ),
        (
            "발표는 12월 6일이고 수능은 11월 14일이야", date(2024, 9, 10),
            [("수능", "2024-11-14"), ("발표", "2024-12-06")],
        ),
        (
            "면접 3월 5일 보고 발표는 3월 12일이래", date(2027, 2, 1),
            [("면접", "2027-03-05"), ("발표", "2027-03-12")],
        ),
        ("발표는 12월 6일인데 붙을까", date(2024, 9, 10), [("발표", "2024-12-06")]),
        ("투표일이 6월 3일인데 어때", date(2026, 5, 1), [("투표일", "2026-06-03")]),
    ],
)
def test_exam_day_anchor_comes_first(
    question: str, today: date, anchors: list[tuple[str, str]],
) -> None:
    tr, _scope = parse_time(question, today)
    assert tr is not None and tr.type == "anchor_based"
    assert [(a.label, a.date) for a in tr.anchor_dates] == anchors


@pytest.mark.parametrize(
    "question",
    [
        "11월 14일이 수능인데 잘 볼까",
        "수능 11월 14일인데 잘 볼까",
        "11월 14일에 시험 보는데 합격할까",
    ],
)
def test_single_exam_date_keeps_date_question_path(question: str) -> None:
    """날짜 하나뿐인 질문은 종전처럼 그 날짜 질문이다(일정 앵커로 바꾸지 않는다)."""
    tr, _scope = parse_time(question, date(2024, 9, 10))
    assert tr is not None and tr.type == "absolute" and tr.start == "2024-11-14"


def test_pass_question_with_exam_and_result_dates() -> None:
    q = "11월 14일이 수능이고 발표는 12월 6일인데 합격할 수 있을까?"
    res = chat_service.chat(_CASE, q, date(2024, 9, 10), dry_run=True)
    preview = res.prompt_preview or ""
    assert (
        "질문이 말한 일정: 수능 2024-11-14 · 발표 2024-12-06 — 기준 날은 수능 2024-11-14이다."
        in preview
    )
    assert "질문에 시점이 명시되지 않았다" not in preview
    assert "(수능 날) 2024-11-14: 일운(日運) 壬午" in preview
    assert "(발표 날) 2024-12-06:" in preview
    assert preview.index("(수능 날)") < preview.index("(발표 날)")
    assert chat_service._PASS_DATE_DIRECTIVE in preview
    assert "특정 날짜를 물었으므로 그 날의 일운(日干支)을 중심으로" not in preview
    # 시험이 든 해(2024 甲辰)에는 주의 신호가 없다 — 후보 기간이 넘어간 2025년의 신호를 이 시험에
    # 붙이지 않는다.
    assert _CAUTION not in preview


def test_interview_pass_question_without_event_key_gets_pass_directive() -> None:
    q = "3월 5일 면접 보고 발표는 3월 12일인데 붙을까요?"
    preview = chat_service.chat(_CASE, q, date(2027, 2, 1), dry_run=True).prompt_preview or ""
    assert "(면접 날) 2027-03-05:" in preview and chat_service._PASS_DATE_DIRECTIVE in preview


def test_plain_date_question_keeps_day_centered_directive() -> None:
    """반례 — 합격을 묻지 않는 날짜 질문은 종전처럼 그 날 일운이 중심이다."""
    preview = chat_service.chat(
        _CASE, "11월 14일 운세 어때?", date(2024, 9, 10), dry_run=True,
    ).prompt_preview or ""
    assert "특정 날짜를 물었으므로 그 날의 일운(日干支)을 중심으로" in preview
    assert chat_service._PASS_DATE_DIRECTIVE not in preview


# ── 배선(⑦·⑧) ──────────────────────────────────────────────────────────────


def test_chat_carries_caution_and_study_age_luck_for_exam_questions_only(monkeypatch) -> None:
    today = date(2026, 12, 19)
    exam_q = "2028년에 공무원 시험 준비하려는데 시험운 어때요?"
    preview = chat_service.chat(_CASE, exam_q, today, dry_run=True).prompt_preview or ""
    assert _CAUTION in preview
    assert "세운 2028 戊申: 천간 戊 = 식신 / 지지 申 = 편재 — 지지 편재 · 12운성 병" in preview
    assert _STAGE in preview and "대운 辛未(2020–2030, 16–25세" in preview
    assert _STUDY in preview
    # 반례 — 신호가 하나뿐인 해(2027 丁未)를 물으면 주의 신호 블록이 없다.
    one = chat_service.chat(
        _CASE, "내년에 공무원 시험 준비하려는데 시험운 어때요?", today, dry_run=True,
    ).prompt_preview or ""
    assert _CAUTION not in one and _STUDY in one
    # 반례 — 취업·승진·건강 질문에는 주의 신호·공부 구조·공부 나이 대운 줄을 싣지 않는다.
    for q in ("2028년에 취업할 수 있을까?", "2028년에 승진할 수 있을까?", "2028년 건강운은 어때?"):
        other = chat_service.chat(_CASE, q, today, dry_run=True).prompt_preview or ""
        assert _CAUTION not in other and _STUDY not in other and _STAGE not in other, q
    # 끄면 주의 신호만 빠진다.
    monkeypatch.setattr(period_v2_config, "EXAM_CAUTION_LENS_ENABLED", False)
    off = chat_service.chat(_CASE, exam_q, today, dry_run=True).prompt_preview or ""
    assert _CAUTION not in off and _STUDY in off


def test_blocks_are_wired_to_chat_and_report(monkeypatch) -> None:
    chat_src = inspect.getsource(chat_service)
    assert "exam_caution_block(result, _ec_periods)" in chat_src
    assert "only=STUDY_STAGE_IDS" in chat_src and "study_structure_block(result)" in chat_src
    report_src = inspect.getsource(report_service)
    assert "data.exam_caution_lines(_role_labels)" in report_src
    assert "study_structure_block(data.result)" in report_src

    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code="RPT_FOCUS",
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="회원")],
        topic="education", period=ReportPeriod(start="2026-12", end="2031-12"),
    )
    data = report_service._ReportData(_CASE, spec, date(2026, 12, 19))
    assert _CAUTION in _text(data.exam_caution_lines(["2028"]))
    monkeypatch.setattr(period_v2_config, "EXAM_CAUTION_LENS_ENABLED", False)
    assert data.exam_caution_lines(["2028"]) == []


def test_study_outside_stage_line_rules() -> None:
    result = calculate(_CASE)
    lines = lp.daewoon_life_stage_lines(result, 2024, 2024, only=lp.STUDY_STAGE_IDS)
    body = _text(lines)
    assert _STAGE in body and "천간 정재·지지 상관" in body
    assert "평소보다 더 노력해야 한다" in body
    assert "이 대운 안에서도 공부와 맞물리는 해는 따로 올 수 있다" in body
    # 공부 항목만 — 일자리·아이 기르기 줄은 싣지 않는다.
    assert "일자리를 잡고 다닐 나이" not in body and "아이를 낳아 기르는" not in body
    raw = json.loads((_DICTS / "interpretations" / "luck_phase_text.json").read_text("utf-8"))
    item = next(it for it in raw["daewoonLifeStage"]["items"] if it["id"] == "study_outside")
    assert item["extraGroups"] == ["재성", "비겁"] and item["unlessGroup"] == "인성"
    assert (item["ageFrom"], item["ageTo"]) == (8, 30)


# ── 사전 ─────────────────────────────────────────────────────────────────────


def test_dictionaries_validate_and_lint() -> None:
    assert validate_dictionaries(_DICTS) == []
    assert lint_dictionaries(_DICTS) == []
    caution = json.loads((_DICTS / "interpretations" / "exam_caution_lens.json").read_text("utf-8"))
    study = json.loads((_DICTS / "interpretations" / "study_structure.json").read_text("utf-8"))
    assert tuple(it["id"] for it in caution["items"]) == EXAM_CAUTION_LENS_IDS
    assert tuple(it["id"] for it in study["items"]) == STUDY_STRUCTURE_IDS
    # 반례 — 당락을 확정하는 낱말·낙인은 린트가 막는다.
    bad_c = json.loads(json.dumps(caution))
    bad_c["items"][0]["text"] += " 이런 해에는 불합격한다고 본다."
    assert any("불합격" in e for e in _lint_exam_caution_lens(ExamCautionLensFile(**bad_c)))
    bad_c2 = json.loads(json.dumps(caution))
    bad_c2["common"] = "위 해는 시험운이 불리한 쪽이라 준비를 평소보다 더 해야 한다."
    assert any("뜻이 아님" in e for e in _lint_exam_caution_lens(ExamCautionLensFile(**bad_c2)))
    bad_s = json.loads(json.dumps(study))
    bad_s["items"][0]["text"] += " 그래서 공부를 못하는 사람이다."
    assert any("공부를 못" in e for e in _lint_study_structure(StudyStructureFile(**bad_s)))
