"""라이브·전화 상담 7건·영상 4편 대조(6차) — 라우팅 교정·화법·말맛 줄·운의 단계 문구(2026-12-02).

데굴님: "다음 주어진 자료를 바탕으로 우리 풀이엔진을 개선하는데 기여할 수 있는 요소들을 찾아서
적용해보자." → 정리안에 "3. 공부할 나이는 대운 시작 나이부터 30세까지고(대학원 때문에), 취직나이는
20세부터 65세까지, 아이키울 나이는 빠르면 20세부터긴한데 요샌 많이들 늦어서 30대 중반부터 시작되기도
해. 나머지는 제안대로 진행할께" (doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §15).

성공 조건
- 상담에서 실제로 나온 질문이 제 주제로 간다 — 일터로서의 병원은 직업, 일·조직과 '안 맞다'는 직업,
  명식 풀이 요청·오행 세력 질문은 원국 풀이, 시점어 없는 대운 질문은 지금 대운, 퇴직·지역 이동은
  사건으로 잡힌다. 건강·궁합·시점 있는 질문은 종전 그대로다(반례).
- 분야 질문에 사건이 함께 잡혀도 '첫 문단은 달 이름으로' 요구가 남지 않는다.
- 이미 마음을 정하고 온 질문에만 그 화법 지시문이 붙는다.
- 새 조건 `punish:자묘`·`stemhap:<두 천간>` 은 엔진이 판정한 관계가 있을 때만 성립하고, 음양 조건
  (`inout:`·`yinyang:`)은 실제 명식에서 성립한다(한자 음양 값을 한글 조건과 견주던 결함).
- 대운과 나이대 줄은 데굴님이 정한 나이 구간과 겹칠 때만 나가고, 세운 천간이 넘어가는 해 문장은
  문장이 있는 세 쌍에만 나간다. 끄면 둘 다 빠진다.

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
from saju_engines import luck_phase as lp
from saju_engines import period_v2_config
from saju_engines import scene_bank as sb
from saju_engines.dictionaries import (
    LuckPhaseTextFile,
    _lint_luck_phase_text,
    lint_dictionaries,
    validate_dictionaries,
)
from saju_engines.entry_slots import ENTRY_SLOT_HEADER
from saju_engines.query_parser import (
    is_workplace_hospital,
    parse_message,
    work_misfit_domain,
)
from saju_engines.simple_reading import simple_reference_line, year_span_reference_line
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import Domain, EventKey, QueryType, TimeScope

_DICT = Path(__file__).resolve().parents[2] / "dictionaries"
_TODAY = date(2026, 6, 1)


def _birth(d: date, gender: str = "female") -> BirthInput:
    return BirthInput(
        birth_date=d, birth_time="10:00:00", birth_place_name="서울", gender=gender,
    )


def _chart(d: date, gender: str = "female"):
    return calculate(_birth(d, gender))


def _intent(question: str):
    return parse_message(question, _TODAY, birth_year=1990).intents[0]


#: 甲戌 일주 — 丙子 대운(21–30세)이 천간 식신·지지 정인, 51세·61세 대운이 지지 관성.
_STAGES = date(1990, 3, 10)
#: 원국 천간에 丁壬 합(엔진 판정).
_DING_REN = date(1985, 6, 18)
#: 원국 지지에 子卯 형 · 관성이 표면에 없음.
_ZI_MAO = date(1985, 3, 26)
#: 일간 음·연월 기둥 양 / 일간 양·연월 기둥 음 / 어느 쪽도 아님.
_YIN_IN_YANG = date(1966, 7, 1)
_YANG_IN_YIN = date(1965, 3, 15)
_NO_INOUT = date(1989, 1, 19)


# ── 라우팅 교정 ──────────────────────────────────────────────────────────────


def test_workplace_hospital_goes_to_career_not_health() -> None:
    it = _intent(
        "병원에서 일하는데 너무 하기 싫어서 미디 작곡으로 직종을 바꾸고 싶어요. 제 사주에 맞을까요?"
    )
    assert it.domain is Domain.CAREER and it.event_key is EventKey.CAREER_CHANGE
    assert it.query_type is QueryType.DOMAIN_ANALYSIS and it.capability_question
    it2 = _intent("병원에서 간호사로 일하는데 이직하고 싶어요")
    assert it2.domain is Domain.CAREER and it2.event_key is EventKey.CAREER_CHANGE


@pytest.mark.parametrize("question", [
    "병원 가야 할까요?",
    "내년에 병원에 입원할 일이 있을까요",
    "요즘 몸이 안 좋아서 병원에서 일하는 게 힘든데 건강 괜찮을까요",  # 건강 낱말이 함께 있다
    "병원 다니고 있는데 잘 안 낫네요",                                # 환자로 다니는 말
])
def test_hospital_as_health_stays_health(question: str) -> None:
    assert not is_workplace_hospital(question)
    it = _intent(question)
    assert it.domain is Domain.HEALTH and it.event_key is EventKey.HEALTH_ATTENTION


@pytest.mark.parametrize(("question", "domain"), [
    (
        "조직이 안 맞는 것 같아서 프리랜서로 나왔는데 다시 직장에 들어가는 게 나을까요?",
        Domain.CAREER,
    ),
    ("조직이 안 맞는 것 같아요. 회사 생활이 저한테 맞을까요?", Domain.CAREER),
    ("이 일이 저랑 잘 맞을까요?", Domain.CAREER),
    ("전공이 저랑 안 맞는 것 같아요", Domain.EDUCATION),
])
def test_work_misfit_is_not_a_relationship_question(question: str, domain: Domain) -> None:
    it = _intent(question)
    assert it.domain is domain and Domain.RELATIONSHIP not in it.domains
    assert it.query_type is QueryType.DOMAIN_ANALYSIS


@pytest.mark.parametrize("question", [
    "남자친구랑 안 맞는 것 같아요",
    "지민이랑 민수는 잘 맞아?",
    "내일은 그 사람이랑 잘 맞을까",          # '내일'의 '일'은 낱말이 아니다
    "팀장이랑 안 맞아요",                    # 주어가 사람
])
def test_fit_words_about_people_stay_relationship(question: str) -> None:
    assert work_misfit_domain(question) is None
    assert _intent(question).domain is Domain.RELATIONSHIP


@pytest.mark.parametrize("question", [
    "제 사주를 처음부터 쉽게 분석해 주세요",
    "제 사주 좀 풀어 주세요",
    "사주 봐 주세요",
    "저는 어떤 기운이 제일 센 사람이에요?",
    "제 사주에서 어떤 오행이 제일 강해요?",
])
def test_chart_reading_request_is_chart_analysis(question: str) -> None:
    it = _intent(question)
    assert it.query_type is QueryType.CHART_ANALYSIS and it.time_range is None


def test_chart_request_with_time_or_domain_keeps_old_route() -> None:
    # 시점이 있으면 그 해 총운, 분야가 있으면 분야 분석 — 종전 그대로다.
    year = _intent("올해 제 사주 좀 봐 주세요")
    assert year.query_type is QueryType.FORTUNE_OVERVIEW and year.time_range is not None
    job = _intent("제 사주에 올해 이직운 있나요")
    assert job.query_type is QueryType.DOMAIN_ANALYSIS and job.domain is Domain.CAREER


@pytest.mark.parametrize("question", ["대운도 해석해 주실 수 있나요?", "제 대운 좀 봐 주세요"])
def test_daewoon_without_time_word_means_current_daewoon(question: str) -> None:
    it = _intent(question)
    assert it.time_scope is TimeScope.DAEWOON_UNIT and it.daewoon_default


@pytest.mark.parametrize(("question", "scope"), [
    ("다음 대운은 어때요?", TimeScope.DAEWOON_UNIT),     # 사용자가 대운을 짚었다
    ("지금 대운 어때?", TimeScope.DAEWOON_UNIT),
    ("대운이 언제 들어오나요?", TimeScope.LIFE_STAGE),   # 평생 스캔
    ("역마대운이 들어오면 어떻게 돼요?", TimeScope.TIMELESS),  # 낱말 '대운'이 아니다
])
def test_daewoon_default_counter_examples(question: str, scope: TimeScope) -> None:
    it = _intent(question)
    assert it.time_scope is scope and not it.daewoon_default
    assert _intent("대운이 뭐야?").query_type is QueryType.TERMINOLOGY_EDUCATION


def test_retire_and_region_move_are_events() -> None:
    it = _intent("내년에 퇴직하고 서울로 올라가려는데 시기적으로 맞을까요?")
    assert it.event_key is EventKey.CAREER_CHANGE and EventKey.RELOCATION in it.event_keys
    assert it.domain is Domain.CAREER and Domain.RELOCATION in it.domains
    home = _intent("내년에 고향으로 내려가려는데 괜찮을까요")
    assert home.event_key is EventKey.RELOCATION and home.domain is Domain.RELOCATION
    # 반례 — 퇴직금은 직업 변화 사건이 아니다.
    assert _intent("퇴직금으로 뭘 하면 좋을까요").event_key is None
    assert _intent("직종을 바꿔도 될까요?").event_key is EventKey.CAREER_CHANGE


def test_field_and_wealth_vocabulary() -> None:
    field = _intent("직장에 간다면 어느 계열이 저한테 맞을까요?")
    assert field.career_field and field.domain is Domain.CAREER
    assert _intent("50대에 부자가 될까요?").domain is Domain.WEALTH
    # 반례 — '부자연스럽다'는 재물 질문이 아니다.
    assert _intent("말투가 부자연스럽다는데 고칠 수 있을까요").domain is Domain.GENERAL


# ── 답의 순서·화법 ───────────────────────────────────────────────────────────

_FIRST_PARA_MONTH_RE = re.compile(r"첫 문단은 (?:'[^']*찾아보니|엔진 배정 블록이 정한 틀)")


def test_chat_field_question_with_event_does_not_open_with_month_name(monkeypatch) -> None:
    birth = _birth(_STAGES)
    question = "내년에 퇴사를 하는데 어떤 쪽으로 나가야 제 사주를 잘 펼칠 수 있을까요?"
    on = chat_service.chat(birth, question, today=_TODAY, dry_run=True).prompt_preview
    assert "[직업 분야 근거" in on
    assert not _FIRST_PARA_MONTH_RE.search(on)
    if ENTRY_SLOT_HEADER in on:
        assert cf.VERDICT_FIRST_LEAD in on
    monkeypatch.setattr(period_v2_config, "COUNSEL_FRAME_ENABLED", False)
    off = chat_service.chat(birth, question, today=_TODAY, dry_run=True).prompt_preview
    assert cf.VERDICT_FIRST_LEAD not in off


def test_chat_daewoon_default_adds_next_daewoon_sentence_only_then() -> None:
    birth = _birth(_STAGES)
    plain = chat_service.chat(birth, "대운도 해석해 주실 수 있나요?", today=_TODAY, dry_run=True)
    assert plain.status == "dry_run"
    text = plain.prompt_preview or ""
    assert "[응답 형식 — 대운 단위]" in text and "[대운 질문 — 시점을 말하지 않았다]" in text
    table = calculate(birth).luck_cycles.daewoon_table
    cur = next(
        i for i, d in enumerate(table) if d.approx_start_date <= _TODAY < d.approx_end_date
    )
    nxt = table[cur + 1]
    assert f"다음 대운이 {nxt.ganji}({nxt.approx_start_date.year}–" in text
    # 반례 — 사용자가 대운을 짚은 질문에는 붙지 않는다.
    named = chat_service.chat(birth, "지금 대운 어때?", today=_TODAY, dry_run=True)
    assert "[대운 질문 — 시점을 말하지 않았다]" not in (named.prompt_preview or "")


def test_chart_reading_request_runs_instead_of_narrowing_menu() -> None:
    res = chat_service.chat(
        _birth(_STAGES), "제 사주를 처음부터 쉽게 분석해 주세요", today=_TODAY, dry_run=True,
    )
    assert res.status == "dry_run"


@pytest.mark.parametrize("question", [
    "내년에 퇴직하고 서울로 올라가려는데 시기적으로 맞을까요?",
    "회사를 그만두기로 했는데 괜찮을까요",
    "다음 달에 가게를 차릴 생각인데 어떨까요",
])
def test_decided_question_cues(question: str) -> None:
    assert cf.is_decided_question(question)
    assert cf.DECIDED_MIND_DIRECTIVE in cf.counsel_style_directives(question, domain="career")


@pytest.mark.parametrize("question", [
    "이직은 언제쯤 될까요?",                  # 정한 일이 없다
    "회사를 그만두려고요",                    # 확인을 구하지 않는다
    "좋은 생각인데 괜찮을까요",               # '~ㄹ 생각'이 아니다
    "올해 이직운 어때?",
])
def test_decided_question_counter_examples(question: str) -> None:
    assert not cf.is_decided_question(question)
    assert cf.DECIDED_MIND_DIRECTIVE not in cf.counsel_style_directives(question, domain="career")


def test_decided_directive_keeps_judgment_and_skips_health() -> None:
    q = "수술을 받기로 했는데 괜찮을까요"
    assert cf.counsel_style_directives(q, domain="health") == []
    for must in ("엔진 판정", "지어내지 말 것", "하지 마라'로 닫지 말고"):
        assert must in cf.DECIDED_MIND_DIRECTIVE


def test_fit_phrase_counts_as_capability_question() -> None:
    assert cf.is_capability_question("미디 작곡이 제 사주에 맞을까요?")
    # 반례 — 궁합 구문은 어미가 달라 서지 않는다.
    assert not cf.is_capability_question("둘 중 내 사주와 더 잘 맞는 사람이 누구야")


# ── 말맛 사전 — 새 조건과 음양 조건 ──────────────────────────────────────────


def test_new_atoms_follow_engine_relations() -> None:
    ding_ren = sb.chart_facts(_chart(_DING_REN, "male"))
    zi_mao = sb.chart_facts(_chart(_ZI_MAO))
    assert sb.when_holds("stemhap:丁壬", ding_ren) and not sb.when_holds("stemhap:丁壬", zi_mao)
    assert sb.when_holds("punish:자묘", zi_mao) and not sb.when_holds("punish:자묘", ding_ren)
    assert sb.WHEN_RE.match("stemhap:丁壬") and sb.WHEN_RE.match("punish:자묘")
    assert not sb.WHEN_RE.match("stemhap:丁") and not sb.WHEN_RE.match("punish:축술")
    assert sb.when_label("stemhap:丁壬") == "丁壬 천간합"
    assert sb.when_label("punish:자묘") == "子卯 형"


def test_inout_and_yinyang_hold_on_real_charts() -> None:
    # 종전에는 한자 음양 값('陰'·'陽')을 한글 조건과 견줘 실제 명식에서 한 번도 성립하지 않았다.
    assert sb.chart_facts(_chart(_YIN_IN_YANG)).inout == "yin_yang"
    assert sb.chart_facts(_chart(_YANG_IN_YIN)).inout == "yang_yin"
    none = sb.chart_facts(_chart(_NO_INOUT))
    assert none.inout is None and none.yinyang_lean == "음"
    texts = [it["text"] for it in sb.matched_items(_chart(_YIN_IN_YANG), {"work", "self"})]
    assert any("일이 자꾸 나를 찾아온다" in t or "어느새 그 일을 맡고" in t for t in texts)


def test_round6_lines_present_and_lint_clean() -> None:
    raw = json.loads((_DICT / "interpretations" / "scene_bank.json").read_text("utf-8"))
    # 1.3.0 에서 943줄. 8차(2026-12-03, 1.4.0)부터 줄이 더해져 하한으로만 본다.
    assert tuple(int(x) for x in raw["version"].split(".")) >= (1, 3, 0)
    assert len(raw["items"]) >= 943
    whens = {it["when"] for it in raw["items"]}
    for when in (
        "punish:자묘", "stemhap:丁壬", "stem:壬+group:인성:excess", "stem:壬+group:재성:excess",
        "group:비겁:excess+group:식상:absent+luck:식상", "group:관성:absent+group:재성:absent",
        "monthgod:정관", "hourgod:식신", "luck:인성", "luck:재성",
    ):
        assert when in whens
    # 싣지 않기로 한 것 — 물건으로 하는 개운을 부정하는 줄, 외국인과의 결혼을 권하는 줄.
    for it in raw["items"]:
        assert "팔찌를 찬다고" not in it["text"] and "외국인" not in it["text"]
    assert validate_dictionaries(_DICT) == []
    assert lint_dictionaries(_DICT) == []


# ── 운의 단계 — 대운과 나이대 ────────────────────────────────────────────────


def test_daewoon_life_stage_lines_use_given_age_windows() -> None:
    lines = lp.daewoon_life_stage_lines(_chart(_STAGES), 1900, 2100)
    assert lines[0].startswith("[대운과 나이대")
    body = "\n".join(lines[1:])
    # 공부(첫 대운 시작 나이~30세) × 인성 대운, 아이 기르기(20~55세) × 식상 대운 — 같은 丙子 대운.
    assert "공부할 나이의 인성 대운 — 대운 丙子(" in body
    assert "지지 정인 · 겹치는 나이 21–30세" in body
    assert "식상 대운 — 대운 丙子(" in body and "천간 식신" in body
    # 일자리(20~65세) × 관성 대운 — 61세 대운은 65세까지 5년이 겹쳐 들어간다.
    assert "대운 癸酉(" in body and "겹치는 나이 61–65세" in body
    # 공부할 나이(8~30세) × 식상·재성·비겁 대운(2026-12-19) — 인성이 함께 든 丙子 대운과 취학 전
    # 戊寅 대운(1–10세)은 빠지고 丁丑 대운만 실린다.
    outside = next(ln for ln in lines if "식상·재성·비겁 대운" in ln)
    assert "대운 丁丑(" in outside and "천간 상관·지지 정재" in outside
    assert "丙子" not in outside and "戊寅" not in outside
    # 같은 문장을 대운마다 되풀이하지 않는다(항목마다 한 줄).
    assert len(lines) == 5


def test_daewoon_life_stage_respects_window_overlap_and_flag(monkeypatch) -> None:
    chart = _chart(_STAGES)
    # 창 밖 대운은 싣지 않는다 — 2011–2021 대운만 걸리는 창.
    only = "\n".join(lp.daewoon_life_stage_lines(chart, 2015, 2015))
    assert "丙子" in only and "癸酉" not in only
    # 맞물리는 대운이 없는 창 — 아무 줄도 내지 않는다(어긋남을 말하지 않는다).
    assert lp.daewoon_life_stage_lines(chart, 2025, 2030) == []
    # 겹침이 5년 미만이면 내지 않는다 — 71세 이후 관성 대운은 일할 나이(~65세)와 겹치지 않는다.
    assert "겹치는 나이 7" not in "\n".join(lp.daewoon_life_stage_lines(chart, 1900, 2100))
    monkeypatch.setattr(period_v2_config, "LUCK_PHASE_ENABLED", False)
    assert lp.daewoon_life_stage_lines(chart, 1900, 2100) == []


def test_officer_absent_chart_gets_extra_sentence_only_with_known_hour() -> None:
    absent = "\n".join(lp.daewoon_life_stage_lines(_chart(_ZI_MAO), 1900, 2100))
    assert "원국에 관성이 드러나 있지 않아" in absent
    present = "\n".join(lp.daewoon_life_stage_lines(_chart(_STAGES), 1900, 2100))
    assert "원국에 관성이 드러나 있지 않아" not in present
    no_hour = calculate(BirthInput(
        birth_date=_ZI_MAO, birth_time_unknown=True, birth_place_name="서울", gender="female",
    ))
    assert "원국에 관성이 드러나 있지 않아" not in "\n".join(
        lp.daewoon_life_stage_lines(no_hour, 1900, 2100)
    )


def test_chat_daewoon_question_carries_life_stage_block() -> None:
    # 2015년 기준 丙子 대운(공부·아이 기르기 나이와 겹침) 안 — 대운 질문에 줄이 실린다.
    text = chat_service.chat(
        _birth(_STAGES), "지금 대운 어때?", today=date(2015, 6, 1), dry_run=True,
    ).prompt_preview or ""
    assert "[대운과 나이대" in text and "공부할 나이의 인성 대운" in text


# ── 운의 단계 — 세운 천간이 넘어가는 해 ──────────────────────────────────────


@pytest.mark.parametrize(("stem", "year", "needle"), [
    ("甲", 2026, "이 해는 비겁에서 식상으로 넘어온 첫 해예요."),     # 丙 — 木 일간의 식상 첫 해
    ("壬", 2026, "이 해는 식상에서 재성으로 넘어온 첫 해예요."),
    ("庚", 2026, "이 해는 재성에서 관성으로 넘어온 첫 해예요."),
    ("丙", 2027, "2028년부터는 비겁에서 식상으로 넘어가요."),        # 丁 — 둘째 해
    ("壬", 2027, "2028년부터는 재성에서 관성으로 넘어가요."),
])
def test_year_stem_shift_line_for_authored_pairs(stem: str, year: int, needle: str) -> None:
    assert needle in lp.year_stem_shift_line(stem, year)


@pytest.mark.parametrize(("stem", "year"), [
    ("戊", 2026),   # 관성 → 인성 — 문장이 없는 쌍
    ("丙", 2026),   # 인성 → 비겁
    ("庚", 2027),   # 다음 해가 관성 → 인성
    ("", 2026),
    ("가", 2026),
])
def test_year_stem_shift_line_is_empty_without_authored_pair(stem: str, year: int) -> None:
    assert lp.year_stem_shift_line(stem, year) == ""


def test_reference_paragraph_carries_shift_once_and_not_for_past(monkeypatch) -> None:
    line = simple_reference_line("甲", "丙午", "year", year=2026)
    assert line.count("세운 천간으로 보면") == 1
    # 지난 해를 묻는 문단·연도 없는 호출·여러 해 문장을 뺀 지면에는 싣지 않는다.
    assert "세운 천간으로 보면" not in simple_reference_line(
        "甲", "丙午", "year", year=2026, past=True,
    )
    assert "세운 천간으로 보면" not in simple_reference_line("甲", "丙午", "year")
    assert "세운 천간으로 보면" not in simple_reference_line(
        "甲", "丙午", "year", year=2026, span=False,
    )
    assert "올해는 비겁에서 식상으로" in year_span_reference_line("甲", 2026)
    monkeypatch.setattr(period_v2_config, "LUCK_PHASE_ENABLED", False)
    assert "세운 천간으로 보면" not in simple_reference_line("甲", "丙午", "year", year=2026)
    assert "세운 천간으로 보면" not in year_span_reference_line("甲", 2026)


# ── 사전 lint ────────────────────────────────────────────────────────────────


def _luck_phase_raw() -> dict:
    return json.loads((_DICT / "interpretations" / "luck_phase_text.json").read_text("utf-8"))


def test_luck_phase_dictionary_matches_given_ages() -> None:
    raw = _luck_phase_raw()
    items = {it["id"]: it for it in raw["daewoonLifeStage"]["items"]}
    assert items["study"]["ageFrom"] is None and items["study"]["ageTo"] == 30
    assert (items["job"]["ageFrom"], items["job"]["ageTo"]) == (20, 65)
    assert items["child"]["ageFrom"] == 20
    assert [(p["from"], p["to"]) for p in raw["yearStemShift"]["pairs"]] == [
        ("비겁", "식상"), ("식상", "재성"), ("재성", "관성"),
    ]
    assert _lint_luck_phase_text(LuckPhaseTextFile.model_validate(raw)) == []


def test_luck_phase_lint_catches_broken_entries() -> None:
    bad = copy.deepcopy(_luck_phase_raw())
    bad["yearStemShift"]["pairs"][0]["to"] = "관성"          # 상생 순서의 이웃이 아니다
    bad["yearStemShift"]["pairs"][1]["enter"] = "벌여 놓은 일에서 이때는 반드시 결과가 나와요."
    bad["yearStemShift"]["enter"] = "세운 천간으로 보면 {this}는 넘어온 첫 해예요. {body}"
    bad["daewoonLifeStage"]["items"][1]["ageFrom"] = 70      # 구간이 뒤집힌다
    bad["daewoonLifeStage"]["items"][2]["text"] = (
        "이 대운에는 임신 소식이 있는 자리다 — 준비해 둔다."
    )
    errors = "\n".join(_lint_luck_phase_text(LuckPhaseTextFile.model_validate(bad)))
    for needle in (
        "이웃이 아님", "금지 어휘 '반드시'", "틀에 {prev} 없음", "뒤집힘", "금지 어휘 '임신'",
    ):
        assert needle in errors
