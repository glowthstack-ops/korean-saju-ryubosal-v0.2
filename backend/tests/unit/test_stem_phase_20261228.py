"""대운 천간 오행 구간 층·월간·시간 글자 층(2026-12-28) — 직업 변동 시기와 새 도구(AI) 활용의 결.

강의 원고 대조(doc/v2_2/EXTERNAL_TEXT_GAP_STEM_PHASE_LECTURE.md). 대운 천간을 木火 / 土 / 金水 세
묶음으로 나눈 구간과 경계(큰 경계·작은 경계)를 엔진 값으로 싣고, 직업 전환 사건 키의 교운 가중을
경계 종류별로 차등하며(플래그), 월간·시간의 木·水 천간을 '관점' 어투의 서술 줄로 싣는다. AI를 붙여
해 보려는 일·직업 변동 고민을 물은 질문을 직업 영역 풀이로 보낸다.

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
from saju_engines import period_v2_config
from saju_engines import stem_phase as S
from saju_engines.conversation import ConversationEngine
from saju_engines.dictionaries import StemPhaseTextFile, _lint_stem_phase_text
from saju_engines.event_engine_config import build_event_engine_v2
from saju_engines.llm_event_serializer import reason_codes_ko
from saju_engines.query_parser import (
    is_ai_fit_question,
    is_ai_tool_question,
    is_ai_venture_question,
    is_career_phase_question,
    is_venture_question,
    parse_message,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.conversation import ConversationState
from saju_shared_types.intent import Domain, EventKey, QueryType
from saju_shared_types.manse_result import ManseV2Result

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
_DICT = _DICTS / "interpretations" / "stem_phase_text.json"
_TODAY = date(2026, 12, 28)
_GLYPH_HEAD = "[월간·시간 글자 관점 — 새 도구(AI)를 일에 끌어다 쓰는 결"
_PHASE_HEAD = "[대운 천간 오행 구간 — 일·직업의 큰 구간과 경계(엔진 판정)]"
_ENTRY_HEAD = "- 대운 천간 오행 구간:"
_AI_DIRECTIVE = "[AI 활용·AI로 해 보려는 일 질문 — 답의 틀]"
_PHASE_DIRECTIVE = "[직업 변동 고민 질문 — 답의 틀]"
_VENTURE_DIRECTIVE = "[해 보려는 일 질문 — 답의 틀]"
_FIELD_HEAD = "[직업 분야 근거"
_SCORE_KEYS = {"career_change", "job_gain", "business_start"}


def _birth(d: date, t: time | None, gender: str) -> BirthInput:
    return BirthInput(
        birth_date=d, birth_time=t, birth_place_name="서울", gender=gender,
        birth_time_unknown=t is None, reference_date=_TODAY,
    )


# 壬子 甲辰 癸巳 戊午 — 강의 예시 명식. 대운 乙巳·丙午·丁未(木火) → 戊申·己酉(土) → 庚戌·辛亥·壬子·
# 癸丑(金水). 큰 경계 31세(2003)·51세(2023), 작은 경계 11세(1983)·71세(2043). 월간 甲 한 자리.
_ONE = _birth(date(1972, 5, 2), time(12, 0), "male")
# 같은 날 출생시간 미상 — 월간 甲 은 보이고 시간 자리는 미확정.
_ONE_UNKNOWN = _birth(date(1972, 5, 2), None, "male")
# 戊辰 甲寅 癸巳 癸丑 — 월간 甲·시간 癸 두 자리 모두. 남은 대운 천간(庚·己·戊·丁…)에 木·水 가 없다.
_BOTH = _birth(date(1988, 2, 8), time(2, 30), "female")
# 乙丑 己卯 辛亥 戊戌 — 월간 己·시간 戊 로 두 자리 모두 없다. 지금 대운 乙亥(2018–2028)가 木 천간.
_NONE = _birth(date(1985, 3, 13), time(20, 30), "male")
# 같은 날 출생시간 미상 — 월간에 없고 시간 자리는 미확정.
_NONE_UNKNOWN = _birth(date(1985, 3, 13), None, "male")


def _raw() -> dict:
    data: dict = json.loads(_DICT.read_text("utf-8"))
    return data


@pytest.fixture(scope="module")
def one() -> ManseV2Result:
    return calculate(_ONE)


@pytest.fixture(scope="module")
def both() -> ManseV2Result:
    return calculate(_BOTH)


@pytest.fixture(scope="module")
def none_chart() -> ManseV2Result:
    return calculate(_NONE)


# ── 사전 ──────────────────────────────────────────────────────────────────────


def test_dictionary_passes_lint() -> None:
    assert _lint_stem_phase_text(StemPhaseTextFile.model_validate(_raw())) == []


@pytest.mark.parametrize(
    ("mutate", "expected"),
    [
        (lambda d: d["phase"].update(set=d["phase"]["set"] + " 이 무렵에는 직업을 반드시 바꾼다."),
         "어미로 맺는다"),
        (lambda d: d["phase"].update(hard=d["phase"]["hard"][:-1] + ", 이혼도 거론될 수 있다."),
         "쓰지 않는 낱말 '이혼'"),
        (lambda d: d["glyph"].update(both=d["glyph"]["both"].replace("관점이 있다", "편이 맞다")),
         "'~로 보는 관점이 있다' 어투"),
        (lambda d: d["glyph"].update(none=d["glyph"]["none"].replace("판정이 아니다", "뜻이다")),
         "부적합 판정이 아님"),
        (lambda d: d["glyph"].update(one=d["glyph"]["one"] + " AI와 맞지 않는 사주일 수 있다."),
         "쓰지 않는 낱말 '맞지 않는 사주'"),
        (lambda d: d["glyph"].update(rule=d["glyph"]["rule"][1:]), "glyph rule 은"),
    ],
)
def test_lint_rejects_assertions_relationship_words_and_verdicts(mutate, expected) -> None:
    data = copy.deepcopy(_raw())
    mutate(data)
    errors = _lint_stem_phase_text(StemPhaseTextFile.model_validate(data))
    assert any(expected in e for e in errors), errors


# ── 구간·경계 ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("prev", "nxt", "kind"),
    [
        ("丁", "戊", S.KIND_SET), ("己", "庚", S.KIND_SET), ("癸", "甲", S.KIND_SET),
        ("乙", "丙", S.KIND_ELEMENT), ("辛", "壬", S.KIND_ELEMENT), ("壬", "辛", S.KIND_ELEMENT),
        ("甲", "乙", S.KIND_SAME), ("戊", "己", S.KIND_SAME), ("庚", "辛", S.KIND_SAME),
    ],
)
def test_jiao_kind_splits_set_element_and_same(prev: str, nxt: str, kind: str) -> None:
    assert S.jiao_kind(prev, nxt) == kind


def test_lecture_example_boundaries_and_segments(one: ManseV2Result) -> None:
    bounds = [(b.kind, b.age, b.jiao.year, b.shift) for b in S.stem_boundaries(one)]
    assert bounds == [
        ("element", 11, 1983, "木→火"), ("set", 31, 2003, "木火→土"), ("set", 51, 2023, "土→金水"),
        ("element", 71, 2043, "金→水"), ("set", 91, 2063, "金水→木火"),
    ]
    assert [s.label for s in S.stem_segments(one)] == [
        "1~30세 木火(乙巳·丙午·丁未)", "31~50세 土(戊申·己酉)",
        "51~90세 金水(庚戌·辛亥·壬子·癸丑)", "91세~ 木火(甲寅)",
    ]
    # 같은 오행이 이어지는 교운(丙午→丁未·戊申→己酉·庚戌→辛亥)은 경계가 아니다.
    kinds = {d.year: k for d, k in S.jiao_kinds(one).items()}
    assert (kinds[1993], kinds[2013], kinds[2033]) == ("same", "same", "same")
    assert (kinds[2003], kinds[2023], kinds[2043]) == ("set", "set", "element")


def test_block_lists_past_and_upcoming_boundaries_within_age_range(one: ManseV2Result) -> None:
    lines = S.stem_phase_lines(one, _TODAY, 2027, 2027)
    assert lines[0] == _PHASE_HEAD
    assert "- 지금: 51~90세 金水(庚戌·辛亥·壬子·癸丑) 구간" in lines
    past = next(line for line in lines if line.startswith("- 지난 경계:"))
    ahead = next(line for line in lines if line.startswith("- 다가오는 경계:"))
    # 11세 경계는 일·직업을 말하기 이른 나이라 빼고, 91세 경계는 나이 상한 밖이라 뺀다.
    assert "11세 무렵" not in past and "31세 무렵(2003년" in past and "51세 무렵(2023년" in past
    assert "71세 무렵(2043년, 대운 辛亥→壬子, 金→水 · 작은 경계)" in ahead
    assert "91세 무렵" not in ahead
    # 큰 경계와 작은 경계가 모두 보이므로 두 설명 줄이 다 실린다.
    assert any(line.startswith("- 큰 경계:") for line in lines)
    assert any(line.startswith("- 작은 경계:") for line in lines)
    assert lines[-1].startswith("(사용 규칙:")


def test_window_mark_follows_transition_weight_range(one: ManseV2Result) -> None:
    mark = "[질문 기간에 닿음]"
    # 2023년 경계의 교운 가중은 앞뒤 약 3년 — 2026년 창에는 닿고 2030년 창에는 닿지 않는다.
    near = " ".join(S.stem_phase_lines(one, _TODAY, 2026, 2026))
    assert f"土→金水 · 큰 경계) {mark}" in near and near.count(mark) == 1
    assert mark not in " ".join(S.stem_phase_lines(one, _TODAY, 2030, 2031))
    assert [b.age for b in S.touching_boundaries(one, 2026, 2027)] == [51]
    assert S.touching_boundaries(one, 2030, 2031) == []
    assert [b.age for b in S.touching_boundaries(one, 2040, 2040)] == [71]


def test_entry_line_only_for_daewoon_that_crosses_a_boundary(one: ManseV2Result) -> None:
    big = S.stem_phase_entry_line(one, "庚戌")
    assert big is not None and big.startswith(f"{_ENTRY_HEAD} 51세 무렵(2023년, 대운 己酉→庚戌")
    assert "큰 경계" in big and "직업이나 업종을 바꾸는 일이 거론될 수 있다" in big
    small = S.stem_phase_entry_line(one, "壬子")
    assert small is not None and "작은 경계" in small and "일의 큰 방향은 이어지면서" in small
    # 같은 오행으로 이어진 대운(辛亥)과 어린 나이의 경계(丙午, 11세)는 줄이 없다.
    assert S.stem_phase_entry_line(one, "辛亥") is None
    assert S.stem_phase_entry_line(one, "丙午") is None


# ── 점수 — 교운 가중의 경계 종류별 차등 ───────────────────────────────────────


def test_transition_alpha_applies_only_to_listed_keys() -> None:
    cfg = S.load_transition_config(_DICTS)
    assert cfg is not None and cfg.event_keys == _SCORE_KEYS
    assert cfg.alpha["set"] > cfg.alpha["element"] > cfg.alpha["same"] == 1.0
    assert S.transition_alpha(cfg, "career_change", S.KIND_SET) == cfg.alpha["set"]
    assert S.transition_alpha(cfg, "relocation", S.KIND_SET) is None
    assert S.transition_alpha(cfg, "career_change", None) is None
    assert S.transition_alpha(None, "career_change", S.KIND_SET) is None


def test_scoring_raises_only_career_keys_near_a_boundary(one: ManseV2Result) -> None:
    years = list(range(2015, 2032))

    def scored(flag: bool) -> dict:
        engine = build_event_engine_v2(_DICTS, enable_stem_set_transition=flag)
        return {
            (str(c.period), c.event_key.value): c
            for c in engine.score_years(one, years, today=_TODAY)
        }

    off, on = scored(False), scored(True)
    assert set(off) == set(on)
    changed = {k for k in on if on[k].raw_score != off[k].raw_score}
    # 바뀌는 것은 직업 전환 사건 키뿐이고, 2023년 큰 경계의 교운 가중이 닿는 해(2020–2025)뿐이다.
    assert changed and {key for _, key in changed} <= _SCORE_KEYS
    assert {int(period) for period, _ in changed} == set(range(2020, 2026))
    for k in changed:
        assert on[k].raw_score > off[k].raw_score
        assert "STEM_PHASE_BOUNDARY_SET" in on[k].reason_codes
        # 표시 점수는 그대로다 — 순위 축(raw)만 달라진다.
        assert on[k].score == off[k].score
    # 같은 오행으로 이어진 교운(2013·2033년) 둘레의 해는 직업 사건 키도 그대로다.
    for year in ("2015", "2031"):
        assert on[(year, "career_change")].raw_score == off[(year, "career_change")].raw_score
    # 끈 엔진에는 근거 코드가 실리지 않는다.
    assert not any("STEM_PHASE" in code for c in off.values() for code in c.reason_codes)
    # 근거 코드는 한글 라벨로 풀린다(코드 문자열이 프롬프트에 그대로 나가지 않는다).
    labels = " ".join(reason_codes_ko(["STEM_PHASE_BOUNDARY_SET", "STEM_PHASE_BOUNDARY_ELEMENT"]))
    assert "STEM_PHASE" not in labels and "큰 경계" in labels and "작은 경계" in labels


def test_scoring_flag_defaults_off_in_code() -> None:
    source = inspect.getsource(period_v2_config)
    assert 'STEM_SET_TRANSITION_ENABLED: bool = _env_flag("SAJU_STEM_SET_TRANSITION_ENABLED")' in (
        source
    )


# ── 월간·시간 글자 ────────────────────────────────────────────────────────────


def test_glyph_tiers_follow_month_and_hour_stems(
    one: ManseV2Result, both: ManseV2Result, none_chart: ManseV2Result,
) -> None:
    f_one, f_both, f_none = (S.tool_glyph_facts(r, _TODAY) for r in (one, both, none_chart))
    assert f_one is not None and (f_one.tier, f_one.spots) == ("one", ("월간 甲",))
    assert f_both is not None and (f_both.tier, f_both.spots) == ("both", ("월간 甲", "시간 癸"))
    assert f_none is not None and (f_none.tier, f_none.spots) == ("none", ())
    # 그 글자가 대운 천간으로 드는 때 — 지금 대운이면 '지금' 표지, 남은 대운에 없으면 비어 있다.
    assert [w.label for w in f_one.windows] == ["대운 壬子(71세~, 2043–2053년)"]
    assert f_both.windows == () and not f_both.current
    assert f_none.current and f_none.windows[0].label == "지금 대운 乙亥(33세~, 2018–2028년)"


def test_glyph_block_scope_follows_whether_ai_was_asked(
    one: ManseV2Result, both: ManseV2Result, none_chart: ManseV2Result,
) -> None:
    # 묻지 않은 자리(일반 직업 분야 질문·리포트)에는 두 자리 모두일 때만 싣는다.
    assert S.tool_glyph_lines(one, _TODAY, asked=False) == []
    assert S.tool_glyph_lines(none_chart, _TODAY, asked=False) == []
    quiet = S.tool_glyph_lines(both, _TODAY, asked=False)
    assert quiet[0].startswith(_GLYPH_HEAD) and "- 월간 甲 · 시간 癸 — 두 자리 모두:" in quiet[1]
    # AI를 직접 물으면 한 자리·없음까지 답한다.
    asked_one = " ".join(S.tool_glyph_lines(one, _TODAY, asked=True))
    assert "- 월간 甲 — 한 자리:" in asked_one and "덜 뚜렷하다" in asked_one
    assert "대운 壬子(71세~, 2043–2053년)" in asked_one
    asked_none = " ".join(S.tool_glyph_lines(none_chart, _TODAY, asked=True))
    assert "월간과 시간에는" in asked_none and "판정이 아니다" in asked_none
    assert "챙길 것:" not in asked_none and "지금 대운 乙亥" in asked_none
    # 원국 전용 섹션(period=False)에는 대운 줄을 싣지 않는다.
    natal = " ".join(S.tool_glyph_lines(one, _TODAY, asked=True, period=False))
    assert "한 자리" in natal and "대운 壬子" not in natal


def test_unknown_birth_time_marks_hour_slot_as_unconfirmed() -> None:
    one_unknown = S.tool_glyph_lines(calculate(_ONE_UNKNOWN), _TODAY, asked=True)
    assert "- 월간 甲 — 한 자리:" in one_unknown[1]
    assert any("시간이 확정되지 않아 시간 자리는 보지 못했다" in line for line in one_unknown)
    none_unknown = " ".join(S.tool_glyph_lines(calculate(_NONE_UNKNOWN), _TODAY, asked=True))
    # 시간 자리를 보지 못했으므로 '월간과 시간에는 없다'고 말하지 않는다.
    assert "월간에는" in none_unknown and "월간과 시간에는" not in none_unknown
    # 시간을 아는 명식에는 미확정 줄이 없다.
    known = " ".join(S.tool_glyph_lines(calculate(_ONE), _TODAY, asked=True))
    assert "태어난 시간이 확정되지 않아" not in known


# ── 질문 표지·라우팅 ──────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "question",
    [
        "AI를 이용해서 유튜브를 해보려해, 앱을 만들어보려하는데 잘될까?",
        "챗GPT로 부업 시작해도 될까요?",
        "AI로 그림 그려서 팔아보려고 하는데 돈이 될까요?",
    ],
)
def test_ai_venture_questions_anchor_on_new_work_and_output(question: str) -> None:
    assert is_ai_tool_question(question) and is_ai_venture_question(question)
    intent = parse_message(question, _TODAY).intents[0]
    assert (intent.query_type, intent.domain) == (QueryType.DOMAIN_ANALYSIS, Domain.CAREER)
    assert intent.event_key is EventKey.BUSINESS_START
    assert EventKey.CREATIVE_OUTPUT in intent.event_keys


def test_ai_fit_question_goes_to_career_field_and_named_event_is_kept() -> None:
    fit = "AI를 잘 활용할 수 있는 사주인가요?"
    assert is_ai_fit_question(fit) and not is_ai_venture_question(fit)
    intent = parse_message(fit, _TODAY).intents[0]
    assert intent.domain is Domain.CAREER and intent.career_field and intent.event_key is None
    # 사건이 이미 드러난 질문은 그 사건을 지킨다(새 일 시작으로 바꾸지 않는다).
    move = parse_message("AI 쪽으로 이직하려는데 잘될까요?", _TODAY).intents[0]
    assert move.event_key is EventKey.CAREER_CHANGE and not move.career_field


def test_ai_fit_wording_is_not_read_as_compatibility() -> None:
    # '~랑 잘 맞는' 때문에 궁합(비교·관계)으로 가던 꼴 — 상대가 없으면 직업 분야 질문이다.
    fit = parse_message("저는 AI랑 잘 맞는 사주인가요?", _TODAY).intents[0]
    assert (fit.query_type, fit.domain) == (QueryType.DOMAIN_ANALYSIS, Domain.CAREER)
    assert fit.career_field
    # 반례 — 사람을 상대로 세운 궁합 질문은 그대로 궁합이다(AI 낱말이 끼어 있어도).
    for question in ("남자친구랑 잘 맞는 사주인가요?", "저랑 남자친구 중에 누가 AI랑 더 잘 맞나요"):
        pair = parse_message(question, _TODAY).intents[0]
        assert (pair.query_type, pair.domain) == (QueryType.COMPARISON, Domain.RELATIONSHIP)


@pytest.mark.parametrize(
    "question",
    [
        "AI가 틀렸어", "너 AI야?", "AI 풀이가 이상해요", "AI가 발전하면 세상이 어떻게 될까",
        "AI가 준비하라고 했는데 맞아?",
    ],
)
def test_service_references_and_general_ai_talk_are_not_tool_questions(question: str) -> None:
    assert not is_ai_tool_question(question)
    assert parse_message(question, _TODAY).intents[0].domain is not Domain.CAREER


def test_ai_question_about_someone_else_is_not_marked() -> None:
    # 글자 줄은 질문한 사람의 명식으로 싣는 줄이라 남을 주어로 세운 말에는 붙이지 않는다.
    assert not is_ai_tool_question("남편이 AI로 사업한다는데 괜찮을까요?")
    # 반례 — 전해 들은 말이라도 본인이 할 일을 물으면 표지가 선다.
    assert is_ai_tool_question("AI가 대세라고 하던데 저도 배워야 할까요?")


@pytest.mark.parametrize(
    "question",
    [
        "직업이 몇 번 바뀌는 사주인가요?",
        "요즘 갑자기 새로운 일을 해 보고 싶은데 왜 그럴까요?",
        "지금 하는 일을 언제까지 할 수 있을까요?",
    ],
)
def test_career_phase_questions_are_marked_and_routed_to_career(question: str) -> None:
    assert is_career_phase_question(question)
    assert parse_message(question, _TODAY).intents[0].domain is Domain.CAREER


@pytest.mark.parametrize(
    "question",
    [
        "남편이 직업을 자주 바꿔요", "이사 날짜를 바꿔도 될까요", "일정이 바뀌었어요",
        "올해 이직운 어때요?",
    ],
)
def test_lookalike_questions_are_not_career_phase_questions(question: str) -> None:
    assert not is_career_phase_question(question)


# ── 해 보려는 일 질문·이어 묻는 대화(2026-12-28 실답 대조) ────────────────────────


@pytest.mark.parametrize(
    "question",
    [
        "유튜브도 가능성있을까?", "유튜브 시작하면 잘될까요?", "블로그로 돈 벌 수 있을까요?",
        "인스타로 옷 팔아보려는데 어떨까요?", "유튜버는 어때?",
    ],
)
def test_venture_questions_are_routed_to_career_with_new_work_anchor(question: str) -> None:
    assert is_venture_question(question)
    intent = parse_message(question, _TODAY).intents[0]
    assert (intent.query_type, intent.domain) == (QueryType.DOMAIN_ANALYSIS, Domain.CAREER)
    assert intent.event_key is EventKey.BUSINESS_START


@pytest.mark.parametrize(
    "question",
    [
        "유튜브에서 봤는데 제 사주가 안 좋대요", "유튜브 보다가 궁금해졌는데 올해 운 어때요?",
        "남편이 유튜브 한다는데 괜찮을까요?", "유튜브 해석 영상 봤어요", "유튜브로 뭘 배울까요?",
    ],
)
def test_mentions_of_a_platform_are_not_venture_questions(question: str) -> None:
    assert not is_venture_question(question)
    assert parse_message(question, _TODAY).intents[0].event_key is not EventKey.BUSINESS_START


def test_ai_job_question_is_a_field_question_and_ai_stock_is_not() -> None:
    job = "AI 관련 직무는 어때?"
    assert is_ai_tool_question(job) and is_ai_fit_question(job)
    intent = parse_message(job, _TODAY).intents[0]
    assert intent.domain is Domain.CAREER and intent.career_field
    # 반례 — 투자 대상으로 물은 말은 본인의 일을 묻는 말이 아니다.
    for question in ("AI 관련주 어때?", "AI 분야 주식 사도 될까요?"):
        assert not is_ai_tool_question(question)
        assert parse_message(question, _TODAY).intents[0].domain is not Domain.CAREER


def test_three_turn_thread_keeps_answering_instead_of_asking_back() -> None:
    # 실제 대화 — 셋째 턴이 종합운으로 떨어져 범위를 되묻던 흐름.
    engine, state = ConversationEngine(), ConversationState(thread_id="t")
    seen: list[tuple[QueryType, Domain]] = []
    for turn in ("앞으로 어떤일을 해야할까", "AI 관련 직무는 어때?", "유튜브도 가능성있을까?"):
        parsed, state, _res, _link = engine.process_turn(state, turn, _TODAY)
        seen.append((parsed.intents[0].query_type, parsed.intents[0].domain))
    assert [domain for _, domain in seen] == [Domain.CAREER] * 3
    assert seen[1][0] is QueryType.DOMAIN_ANALYSIS and seen[2][0] is QueryType.DOMAIN_ANALYSIS


# ── 배선 — 채팅 ───────────────────────────────────────────────────────────────


def _preview(birth: BirthInput, question: str) -> str:
    return chat_service.chat(birth, question, _TODAY, dry_run=True).prompt_preview or ""


def test_chat_answers_ai_venture_question_with_field_glyph_and_directive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    question = "AI를 이용해서 유튜브를 해보려해, 앱을 만들어보려하는데 잘될까?"
    text = _preview(_ONE, question)
    assert text.count(_GLYPH_HEAD) == 1 and "- 월간 甲 — 한 자리:" in text
    assert _FIELD_HEAD in text and _AI_DIRECTIVE in text
    assert "사업 시작·개업 @" in text
    # 글자가 없는 명식에도 답한다 — '없다'는 줄과 지금 대운 줄.
    none_text = _preview(_NONE, question)
    assert "판정이 아니다" in none_text and "지금 대운 乙亥" in none_text
    # 반례 — AI를 묻지 않은 직업 질문에는 지시문이 없고, 한 자리 명식에는 글자 줄도 없다.
    plain = _preview(_ONE, "어떤 직업이 맞을까요?")
    assert _FIELD_HEAD in plain and _GLYPH_HEAD not in plain and _AI_DIRECTIVE not in plain
    # 두 자리 모두인 명식은 일반 직업 분야 질문에도 글자 줄이 실린다(지시문은 없다).
    both_plain = _preview(_BOTH, "어떤 직업이 맞을까요?")
    assert both_plain.count(_GLYPH_HEAD) == 1 and _AI_DIRECTIVE not in both_plain
    # 남의 일을 물은 질문에는 내 명식의 글자 줄·구간 블록을 붙이지 않는다.
    other = _preview(_ONE, "남편이 AI로 사업한다는데 괜찮을까요?")
    assert _GLYPH_HEAD not in other and _AI_DIRECTIVE not in other and _PHASE_HEAD not in other
    # 끄면 블록·지시문 모두 실리지 않는다.
    monkeypatch.setattr(period_v2_config, "STEM_PHASE_LAYER_ENABLED", False)
    off = _preview(_ONE, question)
    assert _GLYPH_HEAD not in off and _AI_DIRECTIVE not in off and _PHASE_HEAD not in off


def test_chat_carries_phase_block_for_career_phase_and_boundary_years(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    asked = _preview(_ONE, "직업이 몇 번 바뀌는 사주인가요?")
    assert asked.count(_PHASE_HEAD) == 1 and _PHASE_DIRECTIVE in asked
    assert "51세 무렵(2023년, 대운 己酉→庚戌, 土→金水 · 큰 경계)" in asked
    # 그 밖의 직업 질문 — 질문 기간이 경계의 교운 가중 범위에 닿는 명식에만 싣고 지시문은 없다.
    near = _preview(_ONE, "올해 이직운 어때요?")
    assert near.count(_PHASE_HEAD) == 1 and _PHASE_DIRECTIVE not in near
    # 乙丑생 명식은 2017·2037년 경계 모두 2026년에 닿지 않는다.
    assert _PHASE_HEAD not in _preview(_NONE, "올해 이직운 어때요?")
    # 반례 — 직업 밖의 질문, 적성 질문(답의 축이 원국), 사건이 드러나지 않은 직업 질문에는 없다.
    assert _PHASE_HEAD not in _preview(_ONE, "올해 재물운 어때요?")
    assert _PHASE_HEAD not in _preview(_ONE, "어떤 직업이 맞을까요?")
    assert _PHASE_HEAD not in _preview(_ONE, "제 직업운 전반적으로 어때요?")
    monkeypatch.setattr(period_v2_config, "STEM_PHASE_LAYER_ENABLED", False)
    off = _preview(_ONE, "직업이 몇 번 바뀌는 사주인가요?")
    assert _PHASE_HEAD not in off and _PHASE_DIRECTIVE not in off


def test_chat_answers_venture_question_with_field_basis_and_directive() -> None:
    text = _preview(_ONE, "유튜브도 가능성있을까?")
    assert _FIELD_HEAD in text and _VENTURE_DIRECTIVE in text and "사업 시작·개업 @" in text
    # AI 를 붙여 물은 꼴은 AI 지시문이 맡는다(두 지시문을 함께 싣지 않는다).
    ai = _preview(_ONE, "AI를 이용해서 유튜브를 해보려해, 앱을 만들어보려하는데 잘될까?")
    assert _AI_DIRECTIVE in ai and _VENTURE_DIRECTIVE not in ai
    # 반례 — 본 곳으로 말한 질문과 일반 직업 질문에는 지시문이 없다.
    assert _VENTURE_DIRECTIVE not in _preview(_ONE, "유튜브 보다가 궁금해졌는데 올해 운 어때요?")
    assert _VENTURE_DIRECTIVE not in _preview(_ONE, "올해 이직운 어때요?")
    # 'AI 관련 직무는 어때?' — 직업 분야 근거와 글자 줄, AI 지시문이 실린다.
    job = _preview(_ONE, "AI 관련 직무는 어때?")
    assert _FIELD_HEAD in job and job.count(_GLYPH_HEAD) == 1 and _AI_DIRECTIVE in job


# ── 배선 — 리포트 ─────────────────────────────────────────────────────────────


def _bodies(birth: BirthInput, product: str, topic: str | None) -> dict[str, str]:
    from saju_shared_types.intent import SubjectKind, SubjectRef
    from saju_shared_types.report import ReportPeriod, ReportSpec

    spec = ReportSpec(
        product_code=product,
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic=topic, period=ReportPeriod(start="2026-12-01", end="2031-12-31"),
    )
    return {c.section_id: c.body_prompt for c in report_service.plan_report(birth, spec, _TODAY)}


def _with(bodies: dict[str, str], head: str) -> list[str]:
    return [sid for sid, body in bodies.items() if head in body]


def test_full_report_carries_glyph_in_job_section_and_entry_on_daewoon_pages(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full = _bodies(_BOTH, "RPT_FULL", None)
    # 직업 추천(F-06c)에는 두 자리 모두인 명식의 글자 줄 — 원국 전용 섹션이라 대운 줄은 없다.
    assert _with(full, _GLYPH_HEAD) == ["F-06c"]
    assert "두 자리 모두" in full["F-06c"] and "대운 천간으로 드는 때" not in full["F-06c"]
    # 대운별 페이지에는 경계로 들어서는 대운(辛亥 21세·己酉 41세)에만 한 줄.
    assert _with(full, _ENTRY_HEAD) == ["F-14-D3", "F-14-D5"]
    assert "41세 무렵(2029년, 대운 庚戌→己酉, 金水→土 · 큰 경계)" in full["F-14-D5"]
    # 구간 블록 전체는 총운에 싣지 않는다(대운별 페이지의 한 줄이 그 자리다).
    assert _with(full, _PHASE_HEAD) == []
    # 한 자리·없음 명식의 총운에는 글자 줄이 없다.
    assert _with(_bodies(_ONE, "RPT_FULL", None), _GLYPH_HEAD) == []
    assert _with(_bodies(_NONE, "RPT_FULL", None), _GLYPH_HEAD) == []
    monkeypatch.setattr(period_v2_config, "STEM_PHASE_LAYER_ENABLED", False)
    off = _bodies(_BOTH, "RPT_FULL", None)
    assert _with(off, _GLYPH_HEAD) == [] and _with(off, _ENTRY_HEAD) == []


def test_career_report_carries_phase_block_and_other_topics_do_not() -> None:
    career = _bodies(_BOTH, "RPT_FOCUS", "career")
    assert _with(career, _GLYPH_HEAD) == ["J-04", "J-07"]
    # 2029년 큰 경계가 리포트 기간(2026–2031)에 닿아 흐름 섹션(J-05)에도 실린다.
    assert _with(career, _PHASE_HEAD) == ["J-04", "J-05"]
    assert "대운 庚戌→己酉, 金水→土 · 큰 경계) [질문 기간에 닿음]" in career["J-05"]
    # 기간에 닿는 경계가 없는 명식은 J-04 에만 싣는다.
    assert _with(_bodies(_NONE, "RPT_FOCUS", "career"), _PHASE_HEAD) == ["J-04"]
    # 반례 — 재물 주제에는 어느 블록도 없다.
    wealth = _bodies(_BOTH, "RPT_FOCUS", "wealth")
    assert _with(wealth, _GLYPH_HEAD) == [] and _with(wealth, _PHASE_HEAD) == []


def test_layer_is_wired_to_chat_and_report_sources() -> None:
    chat_source = inspect.getsource(chat_service)
    assert "tool_glyph_lines(" in chat_source and "stem_phase_lines(" in chat_source
    assert "AI_TOOL_DIRECTIVE" in chat_source and "CAREER_PHASE_DIRECTIVE" in chat_source
    assert report_service._STEM_PHASE_SECTIONS == {"J-04", "J-05"}
    assert report_service._STEM_PHASE_WINDOW_ONLY_SECTIONS == {"J-05"}
    assert "stem_phase_entry_line(" in inspect.getsource(report_service)
