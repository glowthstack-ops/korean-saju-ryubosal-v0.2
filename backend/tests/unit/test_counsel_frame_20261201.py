"""전화 상담 대조 — 답의 틀·상담 화법·한 글자·지금 운(2026-12-01).

데굴님: "다음은 … 실제 전화를 통한 사주 상담이야. 우리의 풀이 방식을 확인해보고 개선하거나 활용할 수
있는 풀이 스킬이나 어투 및 엔진 개선 요소가 있는지 확인해서 적용해보자." → 정리안에 "제안대로
진행할께" (doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §14).

성공 조건
- 고르기·해낼 수 있나 질문은 문자열 표지로 선다. '언제'를 묻거나 선택지가 때이면 서지 않는다(반례).
- 그 질문(일·공부 도메인)의 채팅 입력에는 '첫 문단은 달 이름으로' 요구가 남지 않고, 달 목록·강도
  지시는 그대로 남는다. 적성 근거 블록이 실린다. 끄면 종전과 같다.
- 화법 지시문은 표지가 있는 질문에만 붙고, 건강 질문에는 붙지 않는다.
- `group:<군>:single` 은 표면 글자가 딱 하나이고 시주를 알 때만, `luck:<군>` 은 기준일의 대운·세운에
  그 십성군이 있을 때만 성립한다(기준일을 넘기지 않으면 불성립).
- 합격 준비 성향은 식신이 앞서는 식상 다자와 그 밖을 가르고, 재성이 표면에 없으면 한 줄을 더한다.

테스트 명식은 조건을 맞춰 찾은 가상 생년월일이다(상담에 나온 실제 생년월일은 저장소에 두지 않는다).
"""

from __future__ import annotations

import copy
import json
import re
from datetime import date
from pathlib import Path

import pytest

from saju_api.services import chat_service
from saju_api.services.manse_service import calculate
from saju_engines import counsel_frame as cf
from saju_engines import period_v2_config
from saju_engines import scene_bank as sb
from saju_engines.dictionaries import (
    SceneBankFile,
    _lint_scene_bank,
    lint_dictionaries,
    validate_dictionaries,
)
from saju_engines.entry_slots import ENTRY_SLOT_HEADER
from saju_engines.exam_stage_traits import exam_stage_trait_lines
from saju_engines.horizon import ENTRY_WINDOW_DIRECTIVE
from saju_engines.query_parser import parse_message
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import Domain, QueryType

_DICT = Path(__file__).resolve().parents[2] / "dictionaries"
_TODAY = date(2026, 6, 1)


def _birth(d: date, *, unknown_hour: bool = False) -> BirthInput:
    if unknown_hour:
        return BirthInput(
            birth_date=d, birth_time_unknown=True, birth_place_name="서울", gender="female",
        )
    return BirthInput(
        birth_date=d, birth_time="10:00:00", birth_place_name="서울", gender="female",
    )


def _chart(d: date, **kw):
    return calculate(_birth(d, **kw))


#: 관성 한 글자 · 식상 셋(상관이 식신 이상) · 재성 없음.
_GWAN_SINGLE = date(1985, 3, 18)
#: 식상 한 글자.
_SIK_SINGLE = date(1985, 4, 24)
#: 재성 없음 — 2023년부터 재성 대운.
_NO_WEALTH = date(1985, 2, 9)
#: 인성 많음 · 재성·관성 없음 — 2018년 7월부터 재성 대운.
_RESOURCE_MANY = date(1986, 7, 12)
#: 관성 없음 — 2024년 7월부터 대운 지지가 관성.
_NO_GWAN = date(1987, 7, 17)
#: 식상 셋(식신이 상관보다 많음) · 재성 없음.
_FOOD_LED = date(1988, 4, 1)


# ── 질문 표지 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("question", [
    "대학원생인데 계속 연구 쪽으로 가도 될까요, 이제라도 취업을 할까요?",
    "퇴사했는데 사업을 할까요 다시 직장에 들어갈까요?",
    "음악이랑 미술 중에 어떤 게 저한테 더 맞을까요?",
    "공무원 시험 준비할까요 아니면 취업할까요",
    "지금 회사 계속 다녀도 될까요?",
    "이직할까 말까 고민이에요",
])
def test_choice_question_cues(question: str) -> None:
    assert cf.is_choice_question(question)
    assert not cf.is_capability_question(question)


@pytest.mark.parametrize("question", [
    "올해 4학년인데 취업 준비를 잘 해낼 수 있을까요?",
    "벼락치기만 하는데 꾸준히 공부할 수 있을까요?",
    "일본에서 잘 적응할 수 있을까요?",
    "이 일을 끝까지 할 수 있을까요",
])
def test_capability_question_cues(question: str) -> None:
    assert cf.is_capability_question(question)
    assert not cf.is_choice_question(question)


@pytest.mark.parametrize("question", [
    "올해 이직할까요 내년에 할까요?",        # 선택지가 때 — 시기 질문
    "3월에 이사 갈까 5월에 갈까",
    "봄에 창업할까 가을에 할까",
    "언제 이직할까요? 아니면 그냥 있을까요",   # '언제'가 있으면 시기 질문
    "회사 생활이 힘든데 언제까지 다녀야 할까요?",
    "이직할 수 있을까요?",                  # 사건이 일어날지를 묻는 말 — 해낼 수 있나가 아니다
    "내년에 합격할 수 있을까요?",
    "이번 달 재물운 어때?",
    "오늘 점심 뭐 먹을까",
    "",
])
def test_frame_cues_counter_examples(question: str) -> None:
    assert not cf.is_choice_question(question)
    assert not cf.is_capability_question(question)


def test_parser_sets_flags_and_promotes_fieldless_choice_to_career() -> None:
    today = date(2026, 2, 23)
    pick = parse_message("연구 쪽으로 계속 가도 될까요, 이제라도 취업을 할까요?", today).intents[0]
    assert pick.choice_question and not pick.capability_question
    can = parse_message("취업 준비를 잘 해낼 수 있을까요?", today).intents[0]
    assert can.capability_question and not can.choice_question
    # 도메인어가 없어도 일·공부 쪽 낱말이 있는 고르기 질문은 직업 분석으로 본다.
    arts = parse_message("음악이랑 미술 중에 어떤 게 저한테 더 맞을까요?", today).intents[0]
    assert arts.choice_question
    assert arts.domain is Domain.CAREER and arts.query_type is QueryType.DOMAIN_ANALYSIS
    # 반례 — 일·공부 낱말이 없으면 도메인을 바꾸지 않는다.
    color = parse_message("빨간색이랑 파란색 중에 어떤 게 더 맞을까요?", today).intents[0]
    assert color.domain is not Domain.CAREER
    # 반례 — 시기 질문은 표지가 서지 않는다.
    when = parse_message("올해 이직할까요 내년에 할까요?", today).intents[0]
    assert not when.choice_question and not when.capability_question


def test_frame_kind_only_for_work_and_study_domains() -> None:
    assert cf.frame_kind(choice=True, capability=False, domain="career") == "choice"
    assert cf.frame_kind(choice=False, capability=True, domain="education") == "capability"
    assert cf.frame_kind(choice=True, capability=True, domain="career") == "choice"
    assert cf.frame_kind(choice=True, capability=False, domain="relationship") is None
    assert cf.frame_kind(choice=False, capability=False, domain="career") is None
    assert cf.frame_directive("choice") == cf.CHOICE_FRAME_DIRECTIVE
    assert cf.frame_directive("capability") == cf.CAPABILITY_FRAME_DIRECTIVE
    assert cf.frame_directive(None) is None


# ── 진입 시기 지시문의 순서 ──────────────────────────────────────────────────


def test_verdict_first_rewrites_only_entry_first_paragraph_clause() -> None:
    out = cf.verdict_first(ENTRY_WINDOW_DIRECTIVE)
    assert "첫 문단은 엔진 배정 블록" not in out and cf.VERDICT_FIRST_LEAD in out
    # 나머지 지시(달 목록 틀·'달이 없다' 금지·연도 표기)는 그대로다.
    assert "'달이 없다'는 선언으로 시작하지 말 것" in out and "유력한 달을 찾아보니" in out
    slot = f"{ENTRY_SLOT_HEADER} 유력한 달: 2026-03. 첫 문단은 '유력한 달을 찾아보니 ○월…'처럼"
    assert "첫 문단은 '" not in cf.verdict_first(slot)
    # 반례 — 진입 시기와 무관한 '첫 문단' 지시는 건드리지 않는다.
    other = "첫 문단에서 질문에 바로 답하라. 첫 문단은 질문에 대한 핵심 판정으로 바로 시작한다."
    assert cf.verdict_first(other) == other


_FIRST_PARA_MONTH_RE = re.compile(r"첫 문단은 (?:'[^']*찾아보니|엔진 배정 블록이 정한 틀)")


def test_chat_choice_question_opens_with_verdict_and_keeps_month_list(monkeypatch) -> None:
    birth = _birth(_GWAN_SINGLE)
    question = "퇴사했는데 사업을 할까요 다시 직장에 들어갈까요?"
    on = chat_service.chat(birth, question, today=_TODAY, dry_run=True).prompt_preview
    assert cf.CHOICE_FRAME_DIRECTIVE in on
    assert not _FIRST_PARA_MONTH_RE.search(on)
    assert "[직업 분야 근거" in on
    # 달 배정 블록이 있으면 그대로 남고, 순서만 판단 다음 문단으로 내려간다.
    if ENTRY_SLOT_HEADER in on:
        assert cf.VERDICT_FIRST_LEAD in on
    monkeypatch.setattr(period_v2_config, "COUNSEL_FRAME_ENABLED", False)
    off = chat_service.chat(birth, question, today=_TODAY, dry_run=True).prompt_preview
    assert cf.CHOICE_FRAME_DIRECTIVE not in off and cf.VERDICT_FIRST_LEAD not in off
    assert "[화법 —" not in off


def test_chat_capability_question_gets_frame_and_timing_question_does_not() -> None:
    birth = _birth(_FOOD_LED)
    can = chat_service.chat(
        birth, "취업 준비를 잘 해낼 수 있을까요?", today=_TODAY, dry_run=True,
    ).prompt_preview
    assert cf.CAPABILITY_FRAME_DIRECTIVE in can and not _FIRST_PARA_MONTH_RE.search(can)
    # 반례 — '언제'를 묻는 취업 질문은 종전 그대로 달 이름으로 답을 연다.
    when = chat_service.chat(
        birth, "취업은 언제쯤 될까요?", today=_TODAY, dry_run=True,
    ).prompt_preview
    assert cf.CAPABILITY_FRAME_DIRECTIVE not in when and cf.CHOICE_FRAME_DIRECTIVE not in when
    assert cf.VERDICT_FIRST_LEAD not in when


# ── 상담 화법 ────────────────────────────────────────────────────────────────


def test_counsel_style_directives_follow_cues() -> None:
    wish = cf.counsel_style_directives("회사 다니기 싫은데 계속 다녀야 할까요", domain="career")
    assert wish == [cf.UNWELCOME_ANSWER_DIRECTIVE, cf.ADJACENT_ROLE_DIRECTIVE]
    fight = cf.counsel_style_directives("상사랑 싸우고 나왔어요", domain="career")
    assert fight == [cf.COUNTERPART_DIRECTIVE]
    framed = cf.counsel_style_directives("사업이 맞을까요", domain="career", frame="choice")
    assert framed == [cf.ADJACENT_ROLE_DIRECTIVE]
    # 옆자리 화법은 일·공부 질문에만 붙는다.
    love = cf.counsel_style_directives("헤어지고 싶은데 어떡하죠", domain="relationship")
    assert love == [cf.UNWELCOME_ANSWER_DIRECTIVE]
    # 반례 — 표지가 없으면 없고, 건강 질문에는 표지가 있어도 붙이지 않는다.
    assert cf.counsel_style_directives("올해 재물운 어때요", domain="wealth") == []
    assert cf.counsel_style_directives("너무 힘들어 그만두고 싶어요", domain="health") == []
    assert cf.counsel_style_directives("", domain="career") == []


def test_counsel_style_directives_do_not_bend_judgment_or_invent() -> None:
    assert "판정을 굽히거나 흐리지 않는다" in cf.UNWELCOME_ANSWER_DIRECTIVE
    assert "자료에 없는 시기·가능성을 지어내지 말 것" in cf.UNWELCOME_ANSWER_DIRECTIVE
    assert "재료에서만 고르고" in cf.ADJACENT_ROLE_DIRECTIVE
    assert "추정하지 말고" in cf.COUNTERPART_DIRECTIVE
    # 답 끝 질문·답 말미 고정 문구를 요구하지 않는다(답 마무리 계약).
    for text in (
        cf.UNWELCOME_ANSWER_DIRECTIVE, cf.ADJACENT_ROLE_DIRECTIVE, cf.COUNTERPART_DIRECTIVE,
        cf.CHOICE_FRAME_DIRECTIVE, cf.CAPABILITY_FRAME_DIRECTIVE,
    ):
        assert "답 말미" not in text and "되물" not in text and "질문으로 맺" not in text


# ── 한 글자·지금 운 ──────────────────────────────────────────────────────────


def test_single_atom_needs_exactly_one_visible_and_known_hour() -> None:
    facts = sb.chart_facts(_chart(_GWAN_SINGLE))
    assert facts is not None and facts.counts["관성"] == 1
    assert sb.when_holds("group:관성:single", facts)
    assert not sb.when_holds("group:관성:absent", facts)
    assert not sb.when_holds("group:관성:excess", facts)
    # 반례 — 셋 있는 군·없는 군은 한 글자가 아니다.
    assert facts.counts["식상"] >= 3 and not sb.when_holds("group:식상:single", facts)
    assert facts.counts["재성"] == 0 and not sb.when_holds("group:재성:single", facts)
    # 반례 — 시주를 모르면 한 글자라고 말하지 않는다(시주에 더 있을 수 있다).
    no_hour = sb.chart_facts(_chart(_GWAN_SINGLE, unknown_hour=True))
    assert no_hour is not None and not no_hour.hour_known
    for group in ("관성", "식상", "재성", "비겁", "인성"):
        assert not sb.when_holds(f"group:{group}:single", no_hour)
    assert sb.when_label("group:식상:single") == "식상 표면에 한 글자"


def test_current_luck_groups_reads_daewoon_and_ipchun_year() -> None:
    chart = _chart(_NO_GWAN)
    # 2024-07 부터 대운 辛亥(편재·정관) — 관성이 들어와 있다.
    assert "관성" in sb.current_luck_groups(chart, date(2026, 6, 1))
    # 반례 — 앞 대운(庚戌 정재·상관)의 2021년(辛丑 세운)에는 관성이 없다.
    assert "관성" not in sb.current_luck_groups(chart, date(2021, 6, 1))
    # 세운은 입춘 기준 — 2026-01-15 는 아직 乙巳년이라 인성(乙)이 든다.
    assert "인성" in sb.current_luck_groups(chart, date(2026, 1, 15))
    assert "인성" not in sb.current_luck_groups(chart, date(2026, 6, 1))
    # 기준일이 없으면 빈 집합.
    assert sb.current_luck_groups(chart, None) == frozenset()
    assert sb.current_luck_groups(None, date(2026, 6, 1)) == frozenset()


def test_luck_atom_holds_only_with_reference_date() -> None:
    chart = _chart(_NO_GWAN)
    when = "group:관성:absent+luck:관성"
    now = sb.chart_facts(chart, luck_groups=sb.current_luck_groups(chart, date(2026, 6, 1)))
    past = sb.chart_facts(chart, luck_groups=sb.current_luck_groups(chart, date(2021, 6, 1)))
    bare = sb.chart_facts(chart)
    assert now is not None and past is not None and bare is not None
    assert sb.when_holds(when, now)
    assert not sb.when_holds(when, past) and not sb.when_holds(when, bare)
    assert sb.when_label(when) == "관성 표면에 없음 + 지금 대운·세운에 관성"


def test_matched_items_luck_lines_depend_on_today() -> None:
    chart = _chart(_NO_GWAN)
    topics = sb.topics_for_domain("career")

    def luck_lines(today: date | None, atom: str = "luck:") -> list[str]:
        return [
            it["text"] for it in sb.matched_items(chart, topics, today=today)
            if atom in it["when"]
        ]

    assert any("맞춰 살 수 있겠다" in t for t in luck_lines(date(2026, 6, 1), "luck:관성"))
    # 반례 — 관성 운이 아니던 2021년에는 관성 운 줄이 없고, 기준일이 없으면 지금 운 줄이 없다.
    assert luck_lines(date(2021, 6, 1), "luck:관성") == [] and luck_lines(None) == []
    # 인성 많음 + 재성 운 — 고민이 드는 까닭 줄.
    study = _chart(_RESOURCE_MANY)
    got = [
        it["text"] for it in sb.matched_items(study, topics, today=date(2026, 6, 1))
        if it["when"] == "group:인성:excess+luck:재성"
    ]
    assert got and "이제라도 벌어야 하나" in got[0]
    assert not [
        it for it in sb.matched_items(study, topics, today=date(2014, 6, 1))
        if it["when"] == "group:인성:excess+luck:재성"
    ]


def test_scene_bank_round5_lines_and_lint() -> None:
    raw = json.loads((_DICT / "interpretations" / "scene_bank.json").read_text("utf-8"))
    assert raw["version"] >= "1.2.0" and len(raw["items"]) >= 873
    whens = [it["when"] for it in raw["items"]]
    assert sum(1 for w in whens if ":single" in w) >= 6
    assert sum(1 for w in whens if "luck:" in w) >= 10
    # '운이 들어오면' 일반 줄은 십성군 조건에서 지금 운 조건으로 옮겨 갔다(용신운 두 줄만 남는다).
    # 8차(2026-12-03)부터는 지금 운 조건(luck:·luckel:·luckrole:·luckclash) 줄도 영역 luck 을 쓴다 —
    # 시점 없는 luck 줄은 용신운 두 줄에 운 일반을 말하는 8차 줄(화개살·합 많음+충·고른 명식)이
    # 더해졌다 — 모두 '운'을 밝힌다.
    now_heads = ("luck", "luckel", "luckrole", "luckclash")
    general = [
        it for it in raw["items"]
        if "luck" in it["topics"]
        and not any(a.split(":")[0] in now_heads for a in it["when"].split("+"))
    ]
    assert {"side:weak", "side:strong"} <= {it["when"] for it in general}
    assert all("운" in it["text"] for it in general), [it["text"] for it in general]
    for it in raw["items"]:
        if "luck:" in it["when"]:
            assert "지금" in it["text"] or "요즘" in it["text"], it["text"]
            assert not it.get("daily")
        if it["kind"] == "tease" and (":single" in it["when"] or "luck:" in it["when"]):
            assert it["text"].endswith("사람."), it["text"]
    assert _lint_scene_bank(SceneBankFile.model_validate(raw), _DICT) == []
    assert validate_dictionaries(_DICT) == [] and lint_dictionaries(_DICT) == []
    # 반례 — 때를 밝히지 않은 지금 운 줄, 오늘의 운세로 돌린 지금 운 줄은 lint 가 잡는다.
    timeless = copy.deepcopy(raw)
    timeless["items"].append({
        "when": "group:재성:absent+luck:재성", "topics": ["money"], "kind": "scene",
        "text": "갖고 싶은 것이 생기고 마음이 급해진다.",
    })
    assert any(
        "때를 밝힌다" in e for e in _lint_scene_bank(SceneBankFile.model_validate(timeless), _DICT)
    )
    daily = copy.deepcopy(raw)
    daily["items"].append({
        "when": "luck:재성", "topics": ["money"], "kind": "tease",
        "text": "요즘 들어 갖고 싶은 것이 부쩍 늘어난 사람.", "daily": True,
    })
    assert any(
        "daily" in e and "luck:" in e
        for e in _lint_scene_bank(SceneBankFile.model_validate(daily), _DICT)
    )
    # 반례 — 문법에 없는 상태는 lint 가 잡는다.
    bad = copy.deepcopy(raw)
    bad["items"][0]["when"] = "group:관성:few"
    bad_errors = _lint_scene_bank(SceneBankFile.model_validate(bad), _DICT)
    assert any("when 문법 오류" in e for e in bad_errors)


def test_chat_aside_block_carries_single_and_luck_lines() -> None:
    preview = chat_service.chat(
        _birth(_NO_GWAN), "지금 회사 계속 다녀도 될까요?", today=_TODAY, dry_run=True,
    ).prompt_preview
    assert sb.ASIDE_HEADER in preview
    assert "지금 대운·세운에 ○○" in sb.ASIDE_USE_RULE
    tail = preview[preview.index(sb.ASIDE_HEADER):]
    labels = re.findall(r"^- [^(]+\(([^)]*)\)", tail, flags=re.M)
    # 지금 운 줄은 엔진이 판정해 실은 것만 나간다 — 관성 없음 명식에 관성 운이 든 때.
    for label in labels:
        if "지금 대운·세운에" in label:
            assert label.endswith("관성") or label.endswith("재성") or label.endswith("비겁")


# ── 합격 준비 성향 ───────────────────────────────────────────────────────────


def test_exam_stage_splits_output_many_and_adds_wealth_absent() -> None:
    steady = exam_stage_trait_lines(_chart(_FOOD_LED))
    assert any("식신이 앞서는 명식" in ln and "꾸준함" in ln for ln in steady)
    assert not any("면접·발표·실기" in ln for ln in steady)
    assert any("재성이 표면에 없는 명식" in ln and "(원국 재성 표면에 없음)" in ln for ln in steady)
    # 상관이 식신 이상이면 종전 문구(말하고 보여 주는 쪽)다.
    spoken = exam_stage_trait_lines(_chart(_GWAN_SINGLE))
    assert any("면접·발표·실기" in ln for ln in spoken)
    assert not any("식신이 앞서는" in ln for ln in spoken)
    # 반례 — 시주를 모르면 재성 없음 줄을 싣지 않는다.
    no_hour = exam_stage_trait_lines(_chart(_FOOD_LED, unknown_hour=True))
    assert not any("재성이 표면에 없는" in ln for ln in no_hour)
    # 반례 — 재성이 있는 명식에는 재성 없음 줄이 없다.
    assert not any("재성이 표면에 없는" in ln for ln in exam_stage_trait_lines(_chart(_SIK_SINGLE)))
    for ln in (*steady, *spoken):
        for bad in ("반드시", "무조건", "합격한다", "불합격", "떨어진다", "붙는다", "당락"):
            assert bad not in ln or ln.startswith("(")  # 규칙 줄의 '합격·불합격' 언급만 예외


def test_direction_suggestion_resource_excess_note_keeps_learning_open() -> None:
    raw = json.loads((_DICT / "direction_suggestions.json").read_text("utf-8"))
    rule = next(r for r in raw["rules"] if r["suggestion_id"] == "RESOURCE_EXCESS")
    assert "가장 잘 쓰는 도구" in rule["reality_note"]
    assert "'무기한 준비'에 들지 않는다" in rule["reality_note"]
    # 종전 전제 문장은 그대로 남는다(본문 불변, 한 줄 추가).
    assert rule["reality_note"].startswith("인성 과다는 생각·검토·명분이 과다해")
