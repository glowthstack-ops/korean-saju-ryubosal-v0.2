"""일간×세운 합격운 강의 대조 — 합격 기류 사전 교정·합격 형태 층·배선 검증 (2026-12-05).

데굴님이 제공한 강의(2027 丁未년을 열 일간으로 본 합격운)를 대조해 ① 합격 기류 사전의 식신+편재
쌍을 빼고 편관+편인 쌍을 올렸고 ② 그 해 세운 글자와 결이 맞는 전형의 형태를 말하는 서술층
(`saju_engines.exam_form_lens`)을 더했다. 형태 층은 엔진 값(세운 한 기둥의 십성·12운성·천을귀인)만
읽고 문구는 사전에서 고른다 — 점수·합격 기류 표지·판정 불변, 당락·시기 확정 금지.
대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_EXAM_YEAR_LECTURE.md.
"""

from __future__ import annotations

import copy
import inspect
import json
from datetime import date, time
from pathlib import Path
from types import SimpleNamespace

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import exam_form_lens as F
from saju_engines import period_v2_config
from saju_engines.dictionaries import (
    EXAM_FORM_LENS_IDS,
    ExamFormLensFile,
    _lint_exam_form_lens,
    validate_dictionaries,
)
from saju_engines.exam_outcome_modifier import ExamOutcomeModifier
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.enums import Stem
from saju_shared_types.event_engine import EventCandidateV2, TenGod

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
_T = date(2026, 12, 5)
_HEADER = "[합격 형태 — 그 해 세운 글자와 결이 맞는 전형"

# 己 일간 — 2027 丁未 = 편인·비견, 未 = 관대.
_GI = BirthInput(
    birth_date=date(1980, 11, 22), birth_time=time(9, 40), birth_place_name="서울", gender="male",
)
# 壬 일간 — 2027 丁未 = 정재·정관(형태 줄 없음).
_IM = BirthInput(
    birth_date=date(1969, 12, 13), birth_time=time(2, 30), birth_place_name="서울", gender="male",
)
# 甲 일간 — 2027 丁未 = 상관·정재, 未 = 천을귀인.
_GAP = BirthInput(
    birth_date=date(1993, 8, 1), birth_time=time(14, 30), birth_place_name="서울", gender="female",
)
# 辛 일간 — 2027 丁未 = 편관·편인.
_SIN = BirthInput(
    birth_date=date(1981, 2, 12), birth_time=time(6, 30), birth_place_name="서울", gender="male",
)


def _text(lines: list[str]) -> str:
    return "\n".join(lines)


def _cand(event: str) -> EventCandidateV2:
    return EventCandidateV2(event_key=event, period="2027", score=60)


# ── 합격 기류 사전 교정 ──────────────────────────────────────────────────────


def test_food_with_indirect_wealth_is_no_longer_a_pass_pattern() -> None:
    """식신+편재는 합격 기류 표지를 붙이지 않는다 — 식신+정재는 그대로 붙는다."""
    eng = ExamOutcomeModifier(_DICTS)
    cand = _cand("education_admission")
    assert eng.apply([cand], {TenGod.SHISHEN, TenGod.PIANCAI})[0] is cand
    kept = eng.apply([_cand("education_admission")], {TenGod.SHISHEN, TenGod.ZHENGCAI})[0]
    assert "EXAM_PASS_식신생재" in kept.reason_codes
    # 불합격 패턴으로 옮기지도 않았다 — 다른 합격 패턴을 깎지 않는다.
    both = eng.apply(
        [_cand("job_gain")],
        {TenGod.SHISHEN, TenGod.PIANCAI, TenGod.ZHENGGUAN, TenGod.ZHENGCAI},
    )[0]
    assert abs(both.contributions["fav_adj"] - (0.2 + 0.15)) < 1e-9


def test_seven_killings_with_indirect_seal_matches_direct_seal_weight() -> None:
    """편관+편인은 편관+정인과 같은 값(0.25)이고 정관+정인(0.30)보다는 낮다."""
    eng = ExamOutcomeModifier(_DICTS)
    pyeon = eng.apply([_cand("job_gain")], {TenGod.QISHA, TenGod.PIANYIN})[0]
    jeong = eng.apply([_cand("job_gain")], {TenGod.QISHA, TenGod.ZHENGYIN})[0]
    top = eng.apply([_cand("job_gain")], {TenGod.ZHENGGUAN, TenGod.ZHENGYIN})[0]
    assert abs(pyeon.contributions["fav_adj"] - 0.25) < 1e-9
    assert pyeon.contributions["fav_adj"] == jeong.contributions["fav_adj"]
    assert pyeon.contributions["fav_adj"] < top.contributions["fav_adj"]
    assert pyeon.score == 60  # 사건 점수는 그대로


# ── 형태 판정 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "day_stem, stem_god, branch_god, forms",
    [
        ("甲", "상관", "정재", ("output_wealth", "noble_cheoneul")),
        ("乙", "식신", "편재", ("output_wealth",)),
        ("丙", "겁재", "상관", ()),
        ("丁", "비견", "식신", ("stage_gwandae",)),
        ("戊", "정인", "겁재", ("noble_cheoneul",)),
        ("己", "편인", "비견", ("stage_gwandae",)),
        ("庚", "정관", "정인", ("officer_seal_jeong", "stage_gwandae", "noble_cheoneul")),
        ("辛", "편관", "편인", ("officer_seal_pyeon",)),
        ("壬", "정재", "정관", ()),
        ("癸", "편재", "편관", ()),
    ],
)
def test_year_2027_forms_per_day_stem(day_stem, stem_god, branch_god, forms) -> None:
    """2027 丁未 세운을 열 일간으로 — 십성은 엔진 값, 형태는 강의가 말한 조합만."""
    judged = F.judge_year(Stem(day_stem), "2027", "丁未")
    assert judged is not None
    assert (judged.stem_god, judged.branch_god) == (stem_god, branch_god)
    assert judged.forms == forms


@pytest.mark.parametrize(
    "ganji, why",
    [
        ("己巳", "식신+정재 — 강의가 합격 쪽으로 꼽은 쌍이라 '필기보다 작품' 줄을 싣지 않는다"),
        ("戊午", "상관+편재 — 강의에 없는 조합"),
        ("丁卯", "제왕지 — 강의에 형태 설명이 없다"),
    ],
)
def test_combinations_the_lecture_did_not_describe_carry_no_form(ganji, why) -> None:
    judged = F.judge_year(Stem("甲"), "2030", ganji)
    assert judged is not None
    assert judged.forms == (), why


def test_judge_year_rejects_broken_ganji() -> None:
    assert F.judge_year(Stem("甲"), "2027", "") is None
    assert F.judge_year(Stem("甲"), "2027", "가나") is None


# ── 블록 ─────────────────────────────────────────────────────────────────────


def test_block_names_year_glyphs_and_form() -> None:
    text = _text(F.exam_form_block(calculate(_GI), [("2027", "")]))
    assert text.startswith(_HEADER)
    assert "세운 2027 丁未: 천간 丁 = 편인 / 지지 未 = 비견 · 12운성 관대" in text
    assert "- [2027] 세운 지지가 관대지인 해" in text
    assert text.endswith(F.EXAM_FORM_RULE)
    # 반례 — 성립하지 않은 형태의 문구는 싣지 않는다.
    assert "천을귀인" not in text.replace(F.EXAM_FORM_HEADER, "")
    assert "정관과 정인이" not in text


def test_block_reads_noble_and_pair_forms() -> None:
    gap = _text(F.exam_form_block(calculate(_GAP), [("2027", "")]))
    assert "지지 未 = 정재 · 천을귀인" in gap
    assert "- [2027] 식상과 재성이 한 해에 함께 드는 모양" in gap
    assert "- [2027] 세운 지지가 천을귀인인 해" in gap
    sin = _text(F.exam_form_block(calculate(_SIN), [("2027", "")]))
    assert "- [2027] 편관과 편인이 한 해에 함께 드는 모양" in sin


def test_block_is_empty_when_no_form_holds_or_inputs_missing() -> None:
    # 壬 일간 × 丁未 = 정재·정관 — 형태 줄이 없으면 블록 자체를 내지 않는다(부재 선언 금지).
    assert F.exam_form_block(calculate(_IM), [("2027", "")]) == []
    assert F.exam_form_block(calculate(_GI), []) == []


def test_month_labels_reduce_to_their_year_and_years_are_grouped_in_order() -> None:
    chart = calculate(_GI)
    # 달 라벨은 그 달이 속한 해의 세운으로 본다. 己 일간: 2027 丁未 관대, 2029 己酉(비견·식신)는
    # 형태 없음 — 세운 줄은 형태가 성립한 해만 싣는다.
    lines = F.exam_form_block(chart, [("2029", ""), ("2027-06", "丙午")])
    text = _text(lines)
    assert "세운 2027 丁未" in text
    assert "세운 2029" not in text
    years = F.exam_form_years(chart, [("2029", ""), ("2027-06", "丙午")])
    assert [y.year for y in years] == ["2027", "2029"]


def test_block_is_dropped_past_year_cap() -> None:
    chart = calculate(_GI)
    within = [(str(y), "") for y in range(2027, 2027 + F.MAX_YEARS)]
    assert F.exam_form_block(chart, within)
    # 상한을 넘으면 일부 해만 싣지 않고 블록을 통째로 내지 않는다.
    assert F.exam_form_block(chart, [*within, (str(2027 + F.MAX_YEARS), "")]) == []


# ── 사전 ─────────────────────────────────────────────────────────────────────


def test_dictionary_passes_schema_and_lint() -> None:
    assert not [e for e in validate_dictionaries(_DICTS) if "exam_form_lens" in e]
    assert not [e for e in validate_dictionaries(_DICTS) if "exam_outcome_patterns" in e]
    raw = json.loads((_DICTS / "interpretations" / "exam_form_lens.json").read_text("utf-8"))
    parsed = ExamFormLensFile.model_validate(raw)
    assert _lint_exam_form_lens(parsed) == []
    assert tuple(it.id for it in parsed.items) == EXAM_FORM_LENS_IDS
    assert not any(it.reviewed for it in parsed.items)  # 실답 감수 전


def test_dictionary_lint_catches_counterexamples() -> None:
    raw = json.loads((_DICTS / "interpretations" / "exam_form_lens.json").read_text("utf-8"))

    def _errors(mutate) -> list[str]:
        data = copy.deepcopy(raw)
        mutate(data)
        return _lint_exam_form_lens(ExamFormLensFile.model_validate(data))

    def _state_fail(d) -> None:
        d["items"][2]["text"] += " 필기는 불합격 쪽이다."

    def _state_certain(d) -> None:
        d["items"][0]["text"] += " 이 해에는 반드시 된다."

    def _rename(d) -> None:
        d["items"][3]["id"] = "stage_jewang"

    def _reorder(d) -> None:
        d["items"][0], d["items"][1] = d["items"][1], d["items"][0]

    for mutate in (_state_fail, _state_certain, _rename, _reorder):
        assert _errors(mutate), mutate.__name__


# ── 배선 ─────────────────────────────────────────────────────────────────────


def test_chat_carries_block_for_exam_questions_only(monkeypatch) -> None:
    exam_q = "내년에 자격증 시험 합격할 수 있을까?"
    exam = chat_service.chat(_GI, exam_q, _T, dry_run=True)
    preview = exam.prompt_preview or ""
    assert _HEADER in preview
    assert "세운 2027 丁未: 천간 丁 = 편인 / 지지 未 = 비견 · 12운성 관대" in preview
    # 반례 — 형태가 성립하지 않는 명식(壬 일간)에는 같은 질문에도 싣지 않는다.
    none = chat_service.chat(_IM, exam_q, _T, dry_run=True)
    assert _HEADER not in (none.prompt_preview or "")
    # 반례 — 승진·이직·건강 질문에는 싣지 않는다.
    for q in ("내년에 승진할 수 있을까?", "내년에 이직하는 게 좋을까?", "내년 건강운은 어때?"):
        res = chat_service.chat(_GI, q, _T, dry_run=True)
        assert _HEADER not in (res.prompt_preview or ""), q
    # 끄면 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "EXAM_FORM_LENS_ENABLED", False)
    off = chat_service.chat(_GI, exam_q, _T, dry_run=True)
    assert _HEADER not in (off.prompt_preview or "")


def test_block_is_wired_to_chat_trailing_and_report() -> None:
    """채팅 말미와 리포트(직업 강의 블록의 취업 후보 기간 + 학업 기간 섹션)에 같이 배선한다."""
    assert "exam_form_block(result, _ef_periods)" in inspect.getsource(chat_service)
    lecture = inspect.getsource(report_service._ReportData.lecture_block)
    assert "self.exam_form_lines(" in lecture
    assert "data.exam_form_lines(_role_labels)" in inspect.getsource(report_service)


def test_report_lecture_block_adds_form_only_for_job_gain_periods(monkeypatch) -> None:
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code="RPT_FOCUS",
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="회원")],
        topic="career", period=ReportPeriod(start="2026-12", end="2031-12"),
    )
    data = report_service._ReportData(_GI, spec, _T)

    def _c(event_key: str, period: str) -> SimpleNamespace:
        return SimpleNamespace(event_key=event_key, period=period, score=70)

    job = _text(data.lecture_block("career", [_c("job_gain", "2027")]))
    assert _HEADER in job
    # 반례 — 같은 해라도 이직·승진 후보뿐이면 전형의 형태를 말하지 않는다.
    for key in ("career_change", "promotion"):
        other = _text(data.lecture_block("career", [_c(key, "2027")]))
        assert _HEADER not in other, key
    # 학업 기간 섹션이 쓰는 함수 — 플래그를 끄면 빈 목록.
    assert data.exam_form_lines(["2027"])
    monkeypatch.setattr(period_v2_config, "EXAM_FORM_LENS_ENABLED", False)
    assert data.exam_form_lines(["2027"]) == []
