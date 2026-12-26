"""실행 흐름 층(2026-12-26) — 일을 시작하고 이어 가고 맺는 속도에 닿는 구조.

새해 목표·게으름 강의 원고 대조(doc/v2_2/EXTERNAL_TEXT_GAP_EXECUTION_LECTURE.md). 원국 두 칸(편인이
월지를 잡았거나 천간에서 왕성함 / 식신 천간이 용·희신 천간을 합으로 묶음)과 지금 운 줄을 엔진 값으로
싣고, 게으름·실행력을 물은 질문을 원국 풀이로 보낸다(점수·판정 불변).

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

import copy
import inspect
import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import execution_flow as E
from saju_engines import period_v2_config
from saju_engines.dictionaries import ExecutionFlowTextFile, _lint_execution_flow_text
from saju_engines.query_parser import is_execution_question, parse_message
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import Domain, QueryType
from saju_shared_types.manse_result import ManseV2Result

_DICT = (
    Path(__file__).resolve().parents[2]
    / "dictionaries" / "interpretations" / "execution_flow_text.json"
)
_TODAY = date(2026, 12, 26)
_HEAD = "[실행 흐름 — 일을 시작하고 이어 가고 맺는 속도에 닿는 구조"
_LUCK_HEAD = "[지금 운 — 실행에 닿는 배경"
_DIRECTIVE_HEAD = "[실행·게으름 질문 — 답의 틀]"
_NONE_MARK = "원국에는 실행을 늦추는 두 구조"


def _birth(d: date, t: time, gender: str) -> BirthInput:
    return BirthInput(birth_date=d, birth_time=t, birth_place_name="서울", gender=gender)


# 辛卯 己亥 甲戌 丁卯 — 월지 亥 가 편인(水 기신). 월지가 잡았으므로 세력 임계와 무관하게 선다.
_OWL_MONTH = _birth(date(1951, 11, 30), time(7, 17), "male")
# 乙亥 己丑 丁卯 庚戌 — 월지는 식신(丑), 연간 乙 이 편인이고 편인 세력 24%(木 용신).
_OWL_STEM = _birth(date(1996, 1, 31), time(19, 58), "male")
# 丙午 辛卯 甲午 庚午 — 연간 丙(식신)이 월간 辛(정관·희신)을 丙辛합으로 묶는다(원문 예시와 같은 꼴).
_FOOD = _birth(date(1966, 4, 5), time(12, 55), "female")
# 丙寅 辛丑 甲子 庚午 — 같은 丙辛합이지만 辛 이 기신이라 식신 칸이 서지 않는다. 편인 칸도 없다.
# 2026·2027년 세운은 기신운이지만 대운 乙巳 는 혼합이라 지금 운 줄은 서지 않는다.
_NONE = _birth(date(1987, 1, 15), time(12, 0), "male")
# 癸酉 辛酉 甲午 壬申 — 원국 칸은 없고, 대운 丁巳(2024–2033)와 2026·2027년 세운이 함께 기신운이다
# (2023년 세운은 용신운).
_BOTH = _birth(date(1993, 9, 10), time(17, 11), "male")
# 癸卯 辛酉 癸未 戊午 — 편인 권세(월지 酉)이면서 대운 戊辰 과 2026·2027년 세운이 함께 기신운이다.
_OWL_BOTH = _birth(date(1963, 10, 7), time(13, 20), "female")
# 乙巳 己卯 癸未 壬戌 — 2026·2027년 세운이 모두 기신운인데, 대운이 2027년에 乙酉(혼합)에서
# 丙戌(기신운)로 바뀐다. 2026년은 서지 않고 2027년만 선다.
_TURN = _birth(date(1965, 3, 30), time(20, 31), "female")
# 丙午 庚子 庚戌 甲申 — 일지 戌 만 편인(월지·천간에는 없다).
_DAY_ONLY = _birth(date(1966, 12, 17), time(15, 35), "male")
# 甲辰 己巳 辛酉 戊戌 — 월간 己 가 편인이지만 편인 세력 11%(임계 20% 미만), 월지는 정관.
_STEM_WEAK = _birth(date(1964, 5, 12), time(20, 45), "male")


def _raw() -> dict:
    data: dict = json.loads(_DICT.read_text("utf-8"))
    return data


@pytest.fixture(scope="module")
def owl_month() -> ManseV2Result:
    return calculate(_OWL_MONTH)


@pytest.fixture(scope="module")
def owl_stem() -> ManseV2Result:
    return calculate(_OWL_STEM)


@pytest.fixture(scope="module")
def food() -> ManseV2Result:
    return calculate(_FOOD)


@pytest.fixture(scope="module")
def none_chart() -> ManseV2Result:
    return calculate(_NONE)


@pytest.fixture(scope="module")
def both_chart() -> ManseV2Result:
    return calculate(_BOTH)


def _keys(result: ManseV2Result) -> list[str]:
    return [f.key for f in E.execution_facts(result)]


# ── 사전 ──────────────────────────────────────────────────────────────────────


def test_dictionary_passes_lint() -> None:
    assert _lint_execution_flow_text(ExecutionFlowTextFile.model_validate(_raw())) == []


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda d: d["items"][0].update(useful=None), "useful·burden 문장이 모두"),
        (lambda d: d["items"][1].update(burden="느려질 수 있다."), "역할별 문장을"),
        (lambda d: d["items"][0].update(text=d["items"][0]["text"] + " 게으른 사주일 수 있다."),
         "판정·길흉 낱말 '게으른 사주'"),
        (lambda d: d["items"][1].update(action="결정했으면 반드시 그날 움직인다."),
         "어미로 맺는다"),
        (lambda d: d["luck"].update(alone=d["luck"]["alone"][:-6] + "배경이다."), "luck alone"),
        (lambda d: d["luck"].update(overlap="타고난 성향보다 이 시기가 배경일 수 있다."),
         "원국 구조를 부정하지"),
    ],
)
def test_lint_rejects_role_lines_verdict_words_and_assertive_endings(mutate, expected) -> None:
    data = copy.deepcopy(_raw())
    mutate(data)
    errors = _lint_execution_flow_text(ExecutionFlowTextFile.model_validate(data))
    assert any(expected in e for e in errors), errors


# ── 편인 권세 ─────────────────────────────────────────────────────────────────


def test_month_branch_owl_stands_with_burden_sentence(owl_month: ManseV2Result) -> None:
    (fact,) = E.execution_facts(owl_month)
    item = _raw()["items"][0]
    assert (fact.key, fact.spots, fact.role) == ("owl_power", ("월지 亥(편인)",), "기신")
    assert item["burden"] in fact.text and item["useful"] not in fact.text
    assert fact.line.startswith("- 월지 亥(편인) — 편인이 힘을 쥔 구조: ")
    assert fact.line.endswith(f"챙길 것: {item['action']}")


def test_revealed_owl_needs_force_and_takes_useful_sentence(
    owl_stem: ManseV2Result, monkeypatch: pytest.MonkeyPatch,
) -> None:
    (fact,) = E.execution_facts(owl_stem)
    item = _raw()["items"][0]
    assert fact.spots == ("연간 乙(편인)", "편인 세력 24%") and fact.role == "용신"
    assert item["useful"] in fact.text and item["burden"] not in fact.text
    # 반례 — 같은 명식도 세력 임계에 못 미치면 서지 않는다.
    monkeypatch.setattr(E, "OWL_POWER_MIN_PERCENT", 25.0)
    assert _keys(owl_stem) == []


def test_day_branch_owl_alone_and_weak_revealed_owl_do_not_stand(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    day_only, stem_weak = calculate(_DAY_ONLY), calculate(_STEM_WEAK)
    assert str(day_only.pillars.day.branch_main_ten_god) == "편인"
    assert str(stem_weak.pillars.month.stem_ten_god) == "편인"
    assert _keys(day_only) == [] and _keys(stem_weak) == []
    # 임계가 가르는 것임을 확인한다 — 임계를 낮추면 천간 편인 명식만 서고 일지 편인 명식은 그대로다.
    monkeypatch.setattr(E, "OWL_POWER_MIN_PERCENT", 10.0)
    assert _keys(stem_weak) == ["owl_power"] and _keys(day_only) == []


# ── 식신이 도움 되는 글자를 묶음 ──────────────────────────────────────────────


def test_food_binding_stands_only_when_partner_is_useful(
    food: ManseV2Result, none_chart: ManseV2Result,
) -> None:
    (fact,) = E.execution_facts(food)
    assert fact.key == "food_binds_helper" and fact.role is None
    assert fact.spots == ("연간 丙(식신) ↔ 월간 辛(정관·희신) 丙辛합",)
    # 반례 — 같은 丙辛합이어도 묶인 辛 이 기신이면 서지 않는다(식신이 있다는 것만으로는 아니다).
    assert str(none_chart.pillars.year.stem_ten_god) == "식신"
    assert _keys(none_chart) == []


def test_unconfirmed_roles_drop_food_cell_and_role_sentences(
    food: ManseV2Result, owl_month: ManseV2Result, monkeypatch: pytest.MonkeyPatch,
) -> None:
    # 출생시간 미상으로 용·희신이 갈리면 역할 매핑이 빈다 — 식신 칸은 서지 않고 편인 칸은
    # 공통 문장만 싣는다.
    monkeypatch.setattr(E, "favorability_map", lambda _result: {})
    assert _keys(food) == []
    (fact,) = E.execution_facts(owl_month)
    item = _raw()["items"][0]
    assert fact.role is None and fact.text == item["text"]


# ── 블록·지금 운 ──────────────────────────────────────────────────────────────


def test_block_without_question_carries_standing_cells_only(
    owl_month: ManseV2Result, none_chart: ManseV2Result,
) -> None:
    block = E.execution_block(owl_month, asked=False, today=_TODAY)
    assert block[0].startswith(_HEAD) and block[-1].startswith("(사용 규칙:")
    assert len(block) == 3 and not any(_LUCK_HEAD in ln for ln in block)
    # 성립한 칸이 없으면 블록 자체가 없다('해당 없음'을 묻지 않은 자리에 싣지 않는다).
    assert E.execution_block(none_chart, asked=False, today=_TODAY) == []


def test_asked_block_states_absence_and_unfavourable_luck(both_chart: ManseV2Result) -> None:
    block = E.execution_block(both_chart, asked=True, today=_TODAY)
    text = "\n".join(block)
    assert _NONE_MARK in block[1]
    assert (
        "- 대운과 세운이 함께 불리하게 드는 때: 대운 丁巳(2024–2033년) 〈강한 기신운〉 · "
        "2026년 세운 丙午 〈강한 기신운〉 · 2027년 세운 丁未 〈강한 기신운〉"
    ) in text
    assert "2027-02(월운 壬寅) · 2027-03(월운 癸卯) · 2027-11(월운 辛亥)" in text
    # 올해의 지난 달은 싣지 않는다 — 오늘이 드는 달(2026-12)부터다.
    assert "2026년 안에서 운이 받쳐 주는 달" in text and "2026-11(" not in text
    # 반례 — 용신운인 해를 물으면 운 줄을 만들지 않는다(불리한 운이 없다는 선언도 없다).
    good = E.execution_block(both_chart, asked=True, today=_TODAY, years=[2023])
    assert _NONE_MARK in good[1] and not any(_LUCK_HEAD in ln for ln in good)
    assert len(good) == 3


def test_luck_line_needs_daewoon_and_sewoon_both_unfavourable(
    none_chart: ManseV2Result, food: ManseV2Result,
) -> None:
    # 데굴님 결정(2026-12-26): 대운과 세운이 함께 기신운일 때만 싣는다. 세운만 기신운인 명식에는
    # 운 줄이 없다 — 丙寅 명식은 대운 乙巳 가 혼합, 丙午 명식은 대운 乙酉 가 용신운이다.
    for chart in (none_chart, food):
        sewoon = E._year_pillars(chart)
        assert {str(sewoon[y].luck_label_code) for y in (2026, 2027)} <= E.BAD_CODES
        assert E.luck_lines(chart, _TODAY) == []
        block = E.execution_block(chart, asked=True, today=_TODAY)
        assert not any(_LUCK_HEAD in ln for ln in block)
    # 한 해가 드는 대운은 그 해 기준으로 본다 — 2027년에 기신운 대운으로 바뀌는 명식은 2026년
    # 세운이 기신운이어도 2027년만 선다.
    turn = calculate(_TURN)
    cell = E.luck_lines(turn, _TODAY)[1]
    assert cell == (
        "- 대운과 세운이 함께 불리하게 드는 때: 대운 丙戌(2027–2036년) 〈기신운(부분)〉 · "
        "2027년 세운 丁未 〈강한 기신운〉"
    )
    assert E.luck_lines(turn, _TODAY, [2026]) == []


def test_luck_sentence_follows_whether_a_natal_cell_stands(both_chart: ManseV2Result) -> None:
    # 원국 칸이 없으면 '타고난 성향보다 지금 운', 원국 칸이 서면 '구조에 이 시기가 겹친다' —
    # 칸이 선 명식에 '타고난 것이 아니라 운 탓'을 실으면 원국 칸 줄과 어긋난다(실답 2026-12-26).
    alone = "\n".join(E.execution_block(both_chart, asked=True, today=_TODAY))
    assert "타고난 성향보다 지금 운이 그 배경일 수 있다." in alone
    assert "위 원국 구조에 이 시기가 겹쳐" not in alone
    overlap = "\n".join(E.execution_block(calculate(_OWL_BOTH), asked=True, today=_TODAY))
    assert _LUCK_HEAD in overlap and "위 원국 구조에 이 시기가 겹쳐" in overlap
    assert "타고난 성향보다" not in overlap


def test_good_months_skip_months_already_past(both_chart: ManseV2Result) -> None:
    lines = "\n".join(E.luck_lines(both_chart, date(2027, 3, 20), [2027]))
    assert "2027-03(월운 癸卯)" in lines and "2027-02(월운 壬寅)" not in lines


# ── 질문 분류 ─────────────────────────────────────────────────────────────────

_EXECUTION_QUESTIONS = [
    "저는 왜 이렇게 게으를까요? 사주 때문인가요?",
    "제가 게으른 사주인가요?",
    "뭘 해야 하는데 몸이 안 움직여요. 사주에 그런 게 드러나나요?",
    "시작은 잘 하는데 마무리가 약해요. 왜 그럴까요?",
    "계획은 다 세워 놓고 시작하는데 어느 정도 되면 늘어져요",
    "작심삼일인데 실행력이 약한 사주인가요?",
    "배우는 건 많은데 진도가 안 나가는 느낌이에요",
    "새해 목표를 세웠는데 끝까지 해낼 수 있을까요?",
]
_NOT_EXECUTION_QUESTIONS = [
    "이직을 미루는 게 좋을까요?",  # 결정 시기
    "결혼을 미뤄도 될까요?",
    "남편이 너무 게을러요. 왜 그럴까요?",  # 남의 성향
    "아들이 게으른 사주인가요?",
    "허리가 아파서 몸이 안 움직여요",  # 건강 문맥
    "피곤해서 해야 하는데 못 하겠어요",
    "공사가 자꾸 늘어지는데 언제 끝날까요?",  # 일정
    "올해 목표를 이룰 수 있을까요?",  # 결과를 묻는 운 질문
    "사업 계획을 달성할 수 있을까요?",
    "저는 어떤 사람이에요?",
]


@pytest.mark.parametrize("question", _EXECUTION_QUESTIONS)
def test_execution_questions_are_marked_and_routed_to_chart_reading(question: str) -> None:
    assert is_execution_question(question)
    intent = parse_message(question, _TODAY).intents[0]
    assert (intent.query_type, intent.domain) == (QueryType.CHART_ANALYSIS, Domain.GENERAL)


@pytest.mark.parametrize("question", _NOT_EXECUTION_QUESTIONS)
def test_lookalike_questions_are_not_marked(question: str) -> None:
    assert not is_execution_question(question)


def test_health_and_decision_questions_keep_their_route() -> None:
    health = parse_message("허리가 아파서 몸이 안 움직여요", _TODAY).intents[0]
    assert health.domain is Domain.HEALTH
    delay = parse_message("이직을 미루는 게 좋을까요?", _TODAY).intents[0]
    assert (delay.query_type, delay.domain) != (QueryType.CHART_ANALYSIS, Domain.GENERAL)


# ── 배선 ──────────────────────────────────────────────────────────────────────


def _preview(birth: BirthInput, question: str) -> str:
    return chat_service.chat(birth, question, _TODAY, dry_run=True).prompt_preview or ""


def test_chat_carries_block_luck_and_directive_for_execution_questions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    question = "제가 게으른 사주인가요?"
    asked = _preview(_BOTH, question)
    assert asked.count(_HEAD) == 1 and _NONE_MARK in asked
    assert _LUCK_HEAD in asked and _DIRECTIVE_HEAD in asked
    # 세운만 기신운인 명식 — '해당 없음' 줄과 지시문은 실리고 지금 운 줄은 없다.
    sewoon_only = _preview(_NONE, question)
    assert _NONE_MARK in sewoon_only and _DIRECTIVE_HEAD in sewoon_only
    assert _LUCK_HEAD not in sewoon_only
    owl = _preview(_OWL_MONTH, question)
    assert "- 월지 亥(편인) — 편인이 힘을 쥔 구조:" in owl and _NONE_MARK not in owl
    # 일반 성향 질문 — 성립한 칸만 싣고, 운 줄·지시문·'해당 없음'은 붙이지 않는다.
    trait_q = "저는 어떤 사람이에요?"
    trait = _preview(_OWL_MONTH, trait_q)
    assert trait.count(_HEAD) == 1 and "편인이 힘을 쥔 구조" in trait
    assert _LUCK_HEAD not in trait and _DIRECTIVE_HEAD not in trait
    assert _HEAD not in _preview(_NONE, trait_q)
    # 반례 — 시점만 있는 운 질문과 남의 성향 질문에는 없다.
    assert _HEAD not in _preview(_OWL_MONTH, "내년 재물운 어때?")
    assert _HEAD not in _preview(_OWL_MONTH, "남편이 너무 게을러요. 왜 그럴까요?")
    # 끄면 블록·지시문 모두 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "EXECUTION_FLOW_LAYER_ENABLED", False)
    off = _preview(_NONE, question)
    assert _HEAD not in off and _DIRECTIVE_HEAD not in off and _LUCK_HEAD not in off


def test_chat_luck_line_follows_question_year() -> None:
    # 2027년을 물으면 2027년 세운만 본다(2026년 세운 줄이 끼지 않는다).
    text = _preview(_BOTH, "내년에 실행력이 떨어지는 시기가 있나요?")
    assert "〈강한 기신운〉 · 2027년 세운 丁未" in text and "2026년 세운 丙午" not in text


def test_block_is_wired_to_chat_trailing_and_report_trait_sections() -> None:
    chat_source = inspect.getsource(chat_service)
    assert "execution_block(" in chat_source and "EXECUTION_FLOW_DIRECTIVE" in chat_source
    source = inspect.getsource(report_service)
    assert "data.execution_flow_lines()" in source
    assert report_service._EXECUTION_FLOW_SECTIONS == {
        "F-06": None, "J-02": "career", "C-02": "education",
    }
    # 원국 글자만 보는 줄이라 기간 섹션(lecture_block)에는 싣지 않는다.
    assert "execution_flow_lines" not in inspect.getsource(
        report_service._ReportData.lecture_block
    )


def _bodies(birth: BirthInput, product: str, topic: str | None) -> dict[str, str]:
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code=product,
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start="2026-12-01", end="2031-12-31"),
    )
    return {c.section_id: c.body_prompt for c in report_service.plan_report(birth, spec, _TODAY)}


def test_reports_carry_block_only_in_trait_sections(monkeypatch: pytest.MonkeyPatch) -> None:
    full = _bodies(_OWL_MONTH, "RPT_FULL", None)
    assert [sid for sid, body in full.items() if _HEAD in body] == ["F-06"]
    assert _NONE_MARK not in full["F-06"] and _LUCK_HEAD not in full["F-06"]
    career = _bodies(_FOOD, "RPT_FOCUS", "career")
    assert [sid for sid, body in career.items() if _HEAD in body] == ["J-02"]
    assert "식신이 도움 되는 글자를 묶은 구조" in career["J-02"]
    # 학업 테마는 명식 속 주제 구조(C-02)에만 — 공부를 이어 가고 맺는 속도.
    study = _bodies(_OWL_MONTH, "RPT_FOCUS", "education")
    assert [sid for sid, body in study.items() if _HEAD in body] == ["C-02"]
    assert "편인이 힘을 쥔 구조" in study["C-02"]
    # 반례 — C-02 를 함께 쓰는 다른 주제(건강)와 재물 주제에는 없고, 성립한 칸이 없는 명식에는
    # 어느 섹션에도 없다.
    assert not any(_HEAD in body for body in _bodies(_OWL_MONTH, "RPT_FOCUS", "health").values())
    assert not any(_HEAD in body for body in _bodies(_FOOD, "RPT_FOCUS", "wealth").values())
    assert not any(_HEAD in body for body in _bodies(_NONE, "RPT_FULL", None).values())
    # 끄면 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "EXECUTION_FLOW_LAYER_ENABLED", False)
    assert not any(_HEAD in body for body in _bodies(_OWL_MONTH, "RPT_FULL", None).values())


# ── 오늘의 운세 — 편인이 드는 달·해의 한마디 ────────────────────────────────────

_OWL_TEASE = "배운 건 많은데 내놓은 건 손에 꼽아요."
_OWL_CHEER = "다 다듬기 전에 절반이라도 먼저 내놓아 보세요."


def test_daily_panel_quips_carry_owl_lines_only_for_owl_luck() -> None:
    from datetime import timedelta

    from saju_engines import daily_flow_brief as fb

    brief = fb.load_flow_brief()
    days = [_TODAY + timedelta(days=i) for i in range(6)]
    month = {fb.pick_quip("편인", "month", d, brief) for d in days}
    year = {fb.pick_quip("편인", "year", d, brief) for d in days}
    # 이번 달 패널은 놀림과 응원을 돌려 쓰고, 올해 패널은 응원만 쓴다(§40-3).
    assert f"이번 달의 나: {_OWL_TEASE}" in month and _OWL_CHEER in month
    assert _OWL_CHEER in year and not any(_OWL_TEASE in (line or "") for line in year)
    # 반례 — 원문은 편인을 말한다. 정인·식신 한마디에는 넣지 않는다.
    for god in ("정인", "식신"):
        pool = brief["quips"][god]
        assert not any(_OWL_TEASE in ln or _OWL_CHEER in ln for ln in pool["tease"] + pool["cheer"])
