"""암장 십성 층(2026-12-29) — 암재·암관·암인·암식·암비의 원국 풀이.

십성군이 원국 천간(일간 제외)·지지 본기에 없고 지장간 중기·여기에만 숨은 경우를 암장으로 본다
(데굴님 결정 "좁게 잡아"). 남성 암재·여성 암관에는 '숨겨진 애인'·'비밀 연애'를 낱말 그대로 싣는
주의형 줄이 붙는다(데굴님 결정). 문구는 사전에서 고른다(점수·판정 불변).

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

import copy
import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import amjang_ten_god as A
from saju_engines import period_v2_config
from saju_engines.dictionaries import AmjangTenGodTextFile, _lint_amjang_ten_god_text
from saju_engines.hidden_latent_activation import natal_hidden_latents
from saju_engines.query_parser import parse_message
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import Domain, QueryType
from saju_shared_types.manse_result import ManseV2Result

_DICT = (
    Path(__file__).resolve().parents[2]
    / "dictionaries" / "interpretations" / "amjang_ten_god_text.json"
)
_TODAY = date(2026, 12, 29)
_HEAD = "[암장 십성 — 엔진 판정(원국 전용·서술 전용)]"
_STATE = "[십성군 상태]"
_FRAME = "[답의 틀 — 암장 십성을 물은 질문]"
_LOVER = "숨겨진 애인이 생길 수 있는 구조이니 주의할 필요가 있다."
_SECRET = "비밀 연애를 하게 될 수 있는 구조이니 주의할 필요가 있다."

# 甲寅 丁丑 丁卯 甲辰(남) — 재성은 월지 丑 중기 辛(편재)에만 = 암재, 관성은 丑 여기·辰 중기 癸(편관)
# 에만 = 암관. 인성(甲·寅·卯)·식상(丑·辰 본기)·비겁(월간 丁)은 드러나 있다.
_M = BirthInput(
    birth_date=date(1975, 1, 21), birth_time=time(9, 30), birth_place_name="서울", gender="male",
)
# 戊辰 甲寅 甲辰 己巳(여) — 관성은 시지 巳 중기 庚(편관)에만 = 암관, 인성은 연지·일지 辰 중기 癸
# (정인)에만 = 암인.
_W = BirthInput(
    birth_date=date(1988, 2, 19), birth_time=time(10, 30), birth_place_name="서울", gender="female",
)
# 壬申 癸卯 己丑 辛未(여) — 관성이 월지 卯 본기(편관)에 있어 암관이 아니다.
_W_OPEN = BirthInput(
    birth_date=date(1992, 3, 14), birth_time=time(14, 20), birth_place_name="서울", gender="female",
)
_M_UNKNOWN_HOUR = BirthInput(
    birth_date=date(1975, 1, 21), birth_time=None, birth_place_name="서울", gender="male",
)


def _raw() -> dict:
    data: dict = json.loads(_DICT.read_text("utf-8"))
    return data


@pytest.fixture(scope="module")
def chart_m() -> ManseV2Result:
    return calculate(_M)


@pytest.fixture(scope="module")
def chart_w() -> ManseV2Result:
    return calculate(_W)


@pytest.fixture(scope="module")
def chart_w_open() -> ManseV2Result:
    return calculate(_W_OPEN)


# ── 사전 ──────────────────────────────────────────────────────────────────────


def test_dictionary_passes_lint_and_covers_ten_cells() -> None:
    file = AmjangTenGodTextFile.model_validate(_raw())
    assert _lint_amjang_ten_god_text(file) == []
    assert sorted(it.ten_god for it in file.items) == sorted(
        ["정재", "편재", "정관", "편관", "정인", "편인", "식신", "상관", "비견", "겁재"]
    )
    assert sorted((pl.sex, pl.group) for pl in file.partner_lines) == [
        ("female", "관성"), ("male", "재성"),
    ]


@pytest.mark.parametrize(
    ("path", "value", "needle"),
    [
        # 정·편을 한 칸에 묶으면 10칸이 어긋난다.
        (("items", 0, "tenGod"), "편재", "10칸을 한 번씩"),
        (("items", 0, "group"), "관성", "group '관성' 에 속하지 않는다"),
        # 흔한 조건(군마다 약 17%)이라 결과로 확정하지 않는다.
        (("items", 1, "text"), "남들이 모르는 부수입이 반드시 생긴다.", "가능성형 어미"),
        # 배우자 줄은 주의형으로 맺는다(사실 확정 금지).
        (("partnerLines", 0, "text"), "남성 명식의 암재는 숨겨진 애인이 있다는 뜻이다.", "주의형"),
        # 남성 관성·여성 재성에 배우자 줄을 붙이면 성별이 뒤집힌다.
        (("partnerLines", 0, "group"), "관성", "male·재성, female·관성"),
        # 해당 없는 명식에 싣는 낱말 뜻 줄은 '성립하지 않는다'를 줄 안에 가져야 한다.
        (("termMeaning",), "- {name}({hanja})의 뜻: {group}이 지장간에만 숨은 경우다. {texts}",
         "성립하지 않는다"),
    ],
)
def test_lint_rejects_merged_cells_assertions_and_wrong_partner_rows(
    path: tuple, value: object, needle: str,
) -> None:
    raw = copy.deepcopy(_raw())
    node = raw
    for key in path[:-1]:
        node = node[key]
    node[path[-1]] = value
    errors = _lint_amjang_ten_god_text(AmjangTenGodTextFile.model_validate(raw))
    assert any(needle in e for e in errors), errors


# ── 판정 ──────────────────────────────────────────────────────────────────────


def test_facts_reuse_hidden_latent_judgement(
    chart_m: ManseV2Result, chart_w: ManseV2Result, chart_w_open: ManseV2Result,
) -> None:
    facts = A.amjang_facts(chart_m)
    assert [(f.name, f.stem, f.ten_god, f.hosts) for f in facts] == [
        ("암재", "辛", "편재", (("month", "丑", "middle"),)),
        ("암관", "癸", "편관", (("month", "丑", "residual"), ("hour", "辰", "middle"))),
    ]
    assert facts[0].spot == "丑(월지) 중기 辛(편재)"
    # 새 판정을 만들지 않는다 — 지장간 잠복 십성 층과 같은 글자다.
    for chart in (chart_m, chart_w, chart_w_open):
        assert sorted((f.group, f.stem) for f in A.amjang_facts(chart)) == sorted(
            (lt.group, lt.stem) for lt in natal_hidden_latents(chart)
        )
    # 반례 — 관성이 지지 본기에 있으면 지장간에 같은 군이 더 있어도 암관이 아니다.
    assert "관성" not in {f.group for f in A.amjang_facts(chart_w_open)}
    assert {f.group for f in A.amjang_facts(chart_w)} >= {"관성"}


def test_group_states_tell_where_each_group_stands(
    chart_m: ManseV2Result, chart_w_open: ManseV2Result,
) -> None:
    states = A.group_states(chart_m)
    assert states is not None
    assert states["재성"] == "지장간 중기·여기에만 숨음 = 암재"
    assert states["관성"] == "지장간 중기·여기에만 숨음 = 암관"
    assert states["인성"] == "천간과 지지 본기에 드러남"
    assert states["식상"] == "지지 본기에 있음"
    assert states["비겁"] == "천간에 드러남"
    assert (A.group_states(chart_w_open) or {})["관성"] == "지지 본기에 있음"


def test_unknown_hour_is_not_judged() -> None:
    chart = calculate(_M_UNKNOWN_HOUR)
    assert A.amjang_facts(chart) == [] and A.group_states(chart) is None
    assert A.amjang_display(chart) == []
    # 주제 질문에는 아무것도 싣지 않고, 물은 질문에만 '확정하지 않는다' 줄을 싣는다(미상 ≠ 없음).
    assert A.amjang_block(chart, "wealth") == []
    asked = A.amjang_block(chart, "general", ask=A.amjang_ask("내 사주에 암재 있어?"))
    assert len(asked) == 1 and "시주 미상이라 암장 여부를 확정하지 않는다" in asked[0]


# ── 질문 표지 ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("question", "groups", "partner"),
    [
        ("내 사주에 암재 있어?", ("재성",), False),
        ("암관이 있다는데 무슨 뜻이야?", ("관성",), False),
        ("암인이 있어?", ("인성",), False),
        ("암식 있어?", ("식상",), False),
        ("내 사주에 암비가 있다던데", ("비겁",), False),
        ("나 숨은 재물복 있어?", ("재성",), False),
        ("지장간에 숨은 재능이 뭐야?", ("식상",), False),
        ("숨겨진 귀인이 있을까?", ("인성",), False),
        ("숨겨진 애인이 있을 사주야?", (), True),
        ("나 비밀 연애 할 팔자야?", (), True),
        ("지장간에 숨어 있는 게 뭐야?", ("재성", "관성", "인성", "식상", "비겁"), False),
    ],
)
def test_ask_detects_named_and_content_questions(
    question: str, groups: tuple[str, ...], partner: bool,
) -> None:
    ask = A.amjang_ask(question)
    assert ask is not None and ask.groups == groups and ask.partner is partner


@pytest.mark.parametrize(
    "question",
    [
        # '암'이 병을 가리키는 말 — 영역 분류에 기대지 않고 표지에서 걸러 낸다.
        "위암인가요?", "암 재발할까 걱정돼", "암인 것 같아 무서워", "암이 있어?",
        "암재발 가능성 있어?", "암관련 보험 들까", "암비용이 걱정이야", "암식이요법 어때",
        "항암 치료 잘 될까",
        # 숨은 것을 묻지 않은 말.
        "올해 재물운 어때?", "애인이 생길까?", "지장간이 뭐야?",
    ],
)
def test_ask_ignores_illness_words_and_plain_questions(question: str) -> None:
    assert A.amjang_ask(question) is None


def test_parser_routes_amjang_questions_to_chart_reading() -> None:
    for q in ("암재가 뭐야?", "암관이 있다는데 무슨 뜻이야?", "지장간에 숨은 재능이 뭐야?"):
        intent = parse_message(q, _TODAY).intents[0]
        assert intent.query_type is QueryType.CHART_ANALYSIS, q
    # 반례 — 암장을 묻지 않은 용어 질문은 용어 경로 그대로다.
    for q in ("지장간이 뭐야?", "공망이 무슨 뜻이야?"):
        assert parse_message(q, _TODAY).intents[0].query_type is QueryType.TERMINOLOGY_EDUCATION
    # 분야가 있는 질문은 그 분야 그대로(블록만 덧붙는다).
    assert parse_message("나 숨은 재물복 있어?", _TODAY).intents[0].domain is Domain.WEALTH


# ── 블록 ──────────────────────────────────────────────────────────────────────


def test_block_follows_topic_and_keeps_partner_line_out_of_other_topics(
    chart_m: ManseV2Result,
) -> None:
    wealth = A.amjang_block(chart_m, "wealth")
    assert wealth[0].startswith(_HEAD)
    assert [ln[:8] for ln in wealth if ln.startswith("- ")] == ["- 암재(暗財)"]
    assert not any(_LOVER in ln for ln in wealth)  # 재물 질문에는 배우자 줄이 없다
    career = A.amjang_block(chart_m, "career")
    assert [ln[:8] for ln in career if ln.startswith("- ")] == ["- 암관(暗官)"]
    # 주제 군이 드러나 있으면 블록이 없다(학업 = 인성, 이 명식은 인성이 천간·본기에 있다).
    assert A.amjang_block(chart_m, "education") == []
    assert A.amjang_block(chart_m, "health") == []
    everything = A.amjang_block(chart_m, "general", all_groups=True)
    assert [ln[:8] for ln in everything if ln.startswith("- ")] == ["- 암재(暗財)", "- 암관(暗官)"]
    assert not any(_LOVER in ln for ln in everything)
    # 총운 F-06c 꼴 — 군을 직접 정한다. 모르는 이름이 섞이면 빈 목록.
    assert [ln[:4] for ln in A.amjang_block(chart_m, None, groups=("관성", "식상", "재성"))
            if ln.startswith("- ")] == ["- 암재", "- 암관"]
    assert A.amjang_block(chart_m, None, groups=("재성", "없는군")) == []


def test_relationship_block_carries_only_the_partner_line_by_sex(
    chart_m: ManseV2Result, chart_w: ManseV2Result, chart_w_open: ManseV2Result,
) -> None:
    man = A.amjang_block(chart_m, "relationship")
    rows = [ln for ln in man if ln.startswith("- ")]
    assert len(rows) == 1 and rows[0].startswith("- 암재(暗財) — 丑(월지) 중기 辛(편재): ")
    assert rows[0].endswith(_LOVER)
    assert "부수입" not in rows[0]  # 연애 질문에 재물 문장이 섞이지 않는다
    assert not any("암관" in ln for ln in rows)  # 남성의 관성은 배우자성이 아니다
    woman = A.amjang_block(chart_w, "relationship")
    rows_w = [ln for ln in woman if ln.startswith("- ")]
    assert len(rows_w) == 1 and rows_w[0].startswith("- 암관(暗官)") and rows_w[0].endswith(_SECRET)
    assert not any(_LOVER in ln for ln in woman)
    # 반례 — 배우자성이 드러나 있는 명식, 성별을 모르는 명식에는 블록이 없다.
    assert A.amjang_block(chart_w_open, "relationship") == []
    unknown = chart_m.model_copy(
        update={"input_summary": {**(chart_m.input_summary or {}), "gender": None}},
    )
    assert A.amjang_block(unknown, "relationship") == []


def test_asked_block_states_absence_and_marks_term_meaning_as_not_holding(
    chart_m: ManseV2Result, chart_w_open: ManseV2Result,
) -> None:
    held = A.amjang_block(chart_m, "general", ask=A.amjang_ask("내 사주에 암재 있어?"))
    assert held[1] == f"{_STATE} 재성 = 지장간 중기·여기에만 숨음 = 암재"
    assert any(ln.startswith("- 암재(暗財) — 丑(월지) 중기 辛(편재):") for ln in held)
    assert any(_LOVER in ln for ln in held)  # 이름으로 물으면 배우자 줄을 함께 싣는다
    assert held[-1].startswith(_FRAME)
    # 없는 군을 물으면 없다는 상태 줄 + 낱말 뜻 줄(이 명식의 사실이 아님을 줄 안에 적는다).
    absent = A.amjang_block(chart_m, "general", ask=A.amjang_ask("암인이 있어?"))
    assert absent[1] == f"{_STATE} 인성 = 천간과 지지 본기에 드러남"
    meaning = [ln for ln in absent if ln.startswith("- 암인(暗印)의 낱말 뜻")]
    assert len(meaning) == 1 and "이 명식에는 성립하지 않는다" in meaning[0]
    assert not any(ln.startswith("- 암인(暗印) — ") for ln in absent)
    # 숨은 이성 인연만 물은 질문 — 성별의 배우자성 군으로 풀고 재물·명예 문장은 싣지 않는다.
    lover = A.amjang_block(chart_m, "general", ask=A.amjang_ask("숨겨진 애인이 있을 사주야?"))
    rows = [ln for ln in lover if ln.startswith("- ")]
    assert len(rows) == 1 and rows[0].endswith(_LOVER) and "부수입" not in rows[0]
    none = A.amjang_block(chart_w_open, "general", ask=A.amjang_ask("나 비밀 연애 할 팔자야?"))
    assert none[1] == f"{_STATE} 관성 = 지지 본기에 있음"
    assert any("암관(暗官)의 낱말 뜻(이 명식에는 성립하지 않는다" in ln for ln in none)
    assert not any(ln.startswith("- 암관(暗官) — ") for ln in none)


def test_lines_carry_no_verdict_marks(chart_m: ManseV2Result, chart_w: ManseV2Result) -> None:
    for chart in (chart_m, chart_w):
        for fact in A.amjang_facts(chart):
            assert not any(bad in fact.text for bad in ("좋은", "나쁜", "흉", "반드시", "팔자"))
            assert fact.text.rstrip().endswith("수 있다.")


def test_display_matches_block_and_carries_partner_text_once(
    chart_m: ManseV2Result, chart_w: ManseV2Result,
) -> None:
    shown = A.amjang_display(chart_m)
    assert [(s.name, s.hanja, s.stem, s.ten_god) for s in shown] == [
        ("암재", "暗財", "辛", "편재"), ("암관", "暗官", "癸", "편관"),
    ]
    assert [(h.pillar, h.branch, h.stage) for h in shown[1].hosts] == [
        ("month", "丑", "residual"), ("hour", "辰", "middle"),
    ]
    assert shown[0].partner_text is not None and shown[0].partner_text.endswith(_LOVER)
    assert shown[1].partner_text is None  # 남성의 암관에는 배우자 줄이 없다
    hidden_officer = [s for s in A.amjang_display(chart_w) if s.group == "관성"]
    assert [bool(s.partner_text and s.partner_text.endswith(_SECRET)) for s in hidden_officer] == [
        True,
    ]
    # 만세력 계산 결과에 실린다.
    assert [s.name for s in (calculate(_M).amjang_ten_gods or [])] == ["암재", "암관"]


# ── 채팅 배선 ──────────────────────────────────────────────────────────────────


def _preview(birth: BirthInput, question: str) -> str:
    return chat_service.chat(birth, question, _TODAY, dry_run=True).prompt_preview or ""


def test_chat_carries_topic_block_and_asked_frame(monkeypatch: pytest.MonkeyPatch) -> None:
    wealth = _preview(_M, "내년 재물운 어때?")
    assert wealth.count(_HEAD) == 1 and "- 암재(暗財) — 丑(월지) 중기 辛(편재):" in wealth
    assert _LOVER not in wealth and _FRAME not in wealth and "암관(暗官)" not in wealth
    asked = _preview(_M, "내 사주에 암재 있어?")
    assert f"{_STATE} 재성 = 지장간 중기·여기에만 숨음 = 암재" in asked
    assert _LOVER in asked and _FRAME in asked
    # '암' 때문에 건강 분야로 옮겨지지 않는다(임베딩 보강 제외) — 물은 군의 상태가 실린다.
    absent = _preview(_M, "암인이 있어?")
    assert f"{_STATE} 인성 = 천간과 지지 본기에 드러남" in absent
    # 반례 — 병을 묻는 말에는 블록이 없다.
    assert _HEAD not in _preview(_M, "위암인가요?")
    # 끄면 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "AMJANG_TEN_GOD_LAYER_ENABLED", False)
    assert _HEAD not in _preview(_M, "내 사주에 암재 있어?")


def test_chat_relationship_question_carries_partner_line_only() -> None:
    love = _preview(_M, "올해 연애운 어때?")
    assert love.count(_HEAD) == 1 and _LOVER in love
    assert "남들이 모르는 부수입" not in love
    # 반례 — 배우자성이 드러난 명식의 연애 질문에는 블록이 없다.
    assert _HEAD not in _preview(_W_OPEN, "올해 연애운 어때?")


# ── 리포트 배선 ────────────────────────────────────────────────────────────────


def _bodies(birth: BirthInput, product: str, topic: str | None) -> dict[str, str]:
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code=product,
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start="2026-12-01", end="2031-12-31"),
    )
    return {c.section_id: c.body_prompt for c in report_service.plan_report(birth, spec, _TODAY)}


def _sections(bodies: dict[str, str], needle: str) -> list[str]:
    return sorted(sid for sid, body in bodies.items() if needle in body)


def test_theme_reports_carry_block_only_in_trait_sections(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    wealth = _bodies(_M, "RPT_FOCUS", "wealth")
    assert _sections(wealth, _HEAD) == ["W-02"]
    assert "- 암재(暗財) — 丑(월지) 중기 辛(편재):" in wealth["W-02"]
    assert _sections(wealth, _LOVER) == []  # 재물 테마에는 배우자 줄이 없다
    career = _bodies(_M, "RPT_FOCUS", "career")
    assert _sections(career, _HEAD) == ["J-02"]
    assert "- 암관(暗官)" in career["J-02"] and "암재(暗財)" not in career["J-02"]
    love = _bodies(_M, "RPT_FOCUS", "relationship")
    assert _sections(love, _HEAD) == ["R-03"] and _sections(love, _LOVER) == ["R-03"]
    assert "남들이 모르는 부수입" not in love["R-03"]
    # 반례 — 배우자성이 드러난 명식의 애정 테마에는 어느 섹션에도 없다.
    assert _sections(_bodies(_W_OPEN, "RPT_FOCUS", "relationship"), _HEAD) == []
    # 끄면 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "AMJANG_TEN_GOD_LAYER_ENABLED", False)
    assert _sections(_bodies(_M, "RPT_FOCUS", "wealth"), _HEAD) == []


def test_full_report_carries_block_in_aptitude_and_relationship_trait_sections() -> None:
    bodies = _bodies(_M, "RPT_FULL", None)
    assert _sections(bodies, _HEAD) == ["F-06b", "F-06c"]
    assert _sections(bodies, _LOVER) == ["F-06b"]
    assert "- 암재(暗財) — 丑(월지) 중기 辛(편재): 드러나지 않는 돈줄" in bodies["F-06c"]
    assert "- 암관(暗官)" in bodies["F-06c"]
    assert bodies["F-06b"].count(_HEAD) == 1 and "암관(暗官)" not in bodies["F-06b"]
