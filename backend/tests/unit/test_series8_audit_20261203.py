"""8차 작업 전체 검수 반례(2026-12-03 — 데굴님 "게이트가 돌아가는 동안 지금까지 작업한 내용중 오류가
없는지 검수해" → 검수 결과 doc/v2_2/series8_20261203/AUDIT_20261203.md → "그래 모두 진행해").

성공 조건(검수 결함 번호 = AUDIT §3-1)
- A2·A3: 본인 질문에 관계 낱말이 들어 있어도 본인 성향 질문이고, 조사 없이 남을 말한 질문은 남의
  성향 질문이다(대상 혼동 — 절대 원칙 7).
- A4: '연하'는 낱말 경계에서만 연애 표지다('출연하게'·'금연'·'막연하게'는 아니다).
- A5: 삼재를 '조심' 꼴로 물어도 삼재 재료가 실리는 길로 간다.
- A7: 시점어 없는 대운 질문은 성향 꼴이어도 '지금 대운' 규칙을 따른다.
- A8: 삼재 표지는 삼재를 말하지 않은 후속 턴에 남지 않는다(삼재만 물은 턴의 후속은 잇는다).
- A10: 삼재의 '올해'는 세운(입춘 기준) 연도다.
- A11: 앞 답에 대한 되물음·남을 가리키는 말·운영 질문은 본인 성향 질문이 아니다.
- A1: 등록 동반자 명식이 실린 턴에는 '그분 명식이 있어야' 지시문이 붙지 않는다.
- A6: 근거 그래프 운 층은 질문 창 안의 해를 먼저 계산한다(가장 이른 여섯 해가 아니다).
- B1: `luck:<군>+luckrole:<역할>` 은 그 군의 오행이 그 역할일 때만 성립한다.
- B2: 출생시간 미상(용신 미확정)·사용자 확정 용신에서 `yongkind:`·`luckrole:` 이 엔진 값을 그대로
  쓰지 않는다.
- B3: '한눈에 반한'은 바람기 질문이 아니다.
- B4: 조건 표기의 조사가 받침을 따른다.
- B5: 오늘의 운세 줄은 일주 하나로 정해지는 한 조건만 쓸 수 있다(린트).
- 새 조건(검수 결정 D1·D4·D9): `daybranch:`·`monthbranch:`·`side:verystrong|veryweak`·
  `even:perfect`·`sinsal:<이름>:many`·`hwagae:`·`bothgod:`·`lucktwin` 이 각자의 사실에서만 성립한다.
- 삼존 빈칸: 네 기둥 연속 같은 지지·천간 삼존.

테스트 명식은 가상 생년월일이다(실제 생년월일은 저장소에 두지 않는다).
"""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path
from types import SimpleNamespace

import pytest

from saju_api.services import chat_service
from saju_api.services.manse_service import calculate
from saju_engines import scene_bank as sb
from saju_engines.companion_alias import build_companion_alias_index
from saju_engines.context_reducer import _sewoon_year
from saju_engines.counsel_frame import OTHER_PERSON_TRAIT_DIRECTIVE
from saju_engines.dictionaries import _SCENE_DAILY_WHEN_RE
from saju_engines.query_parser import (
    is_other_person_trait_question,
    is_self_trait_question,
    parse_message,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import Domain, Granularity, QueryType
from saju_shared_types.subject import SubjectRecord

_TODAY = date(2026, 12, 3)
_DICT = Path(__file__).resolve().parents[2] / "dictionaries" / "interpretations"


def _first(question: str, prev=None):
    return parse_message(
        question, _TODAY, prev_intent=prev, birth_year=1990, current_month_label="2026-11",
    ).intents[0]


def _birth(d: date, t: time | None = time(10, 0), gender: str = "female", **kw) -> BirthInput:
    return BirthInput(birth_date=d, birth_time=t, birth_place_name="서울", gender=gender, **kw)


def _facts(d: date, t: time | None = time(10, 0), today: date | None = None, **kw) -> sb.ChartFacts:
    r = calculate(_birth(d, t))
    f = sb.chart_facts(
        r, luck_groups=sb.current_luck_groups(r, today),
        luck_elements=sb.current_luck_elements(r, today),
        luck_branches=sb.current_luck_branches(r, today),
        luck_glyphs=sb.current_luck_glyphs(r, today), **kw,
    )
    assert f is not None
    return f


# ── 질문 라우팅(A2·A3·A4·A5·A7·A8·A11) ───────────────────────────────────────


@pytest.mark.parametrize("q", [
    "저는 친구가 많은 편인가요?", "저는 남편이 있는 사주인가요?", "저는 사장이 될 사주인가요?",
])
def test_self_question_with_relation_word_stays_self(q: str) -> None:
    """A2 — 관계 낱말(친구·남편·사장)이 있어도 '저는'이 주어면 본인 원국 풀이다."""
    assert is_self_trait_question(q) and not is_other_person_trait_question(q)
    assert _first(q).query_type is QueryType.CHART_ANALYSIS


@pytest.mark.parametrize("q", [
    "남편 왜 이렇게 화를 낼까요?", "남편의 장점이 뭔가요?", "그 사람 장점이 뭘까요?",
])
def test_bare_other_person_goes_to_relationship(q: str) -> None:
    """A3 — 조사 없이 남을 말해도 남의 성향 질문이다(본인 원국 풀이로 가면 대상 혼동)."""
    assert is_other_person_trait_question(q) and not is_self_trait_question(q)
    it = _first(q)
    assert it.query_type is QueryType.RELATIONSHIP_ANALYSIS and it.domain is Domain.RELATIONSHIP


@pytest.mark.parametrize("q", [
    "방송에 출연하게 됐는데 어떨까요?", "금연하려는데 잘 될까요?", "막연하게 불안한데 왜 그럴까요?",
])
def test_yeonha_inside_other_words_is_not_love(q: str) -> None:
    """A4 — '연하'가 낱말 일부일 때는 연애 영역으로 끌려가지 않는다."""
    assert _first(q).domain is not Domain.RELATIONSHIP


def test_yeonha_as_word_still_routes_to_love() -> None:
    assert _first("연하를 만나는 사주인가요?").domain is Domain.RELATIONSHIP


def test_samjae_caution_questions_carry_samjae() -> None:
    """A5 — '조심' 꼴 삼재 질문: 시점 없으면 원국 풀이, 시점 있으면 개운이어도 삼재 표지가 선다."""
    bare = _first("삼재 때 뭘 조심해야 하나요?")
    assert bare.query_type is QueryType.CHART_ANALYSIS and bare.samjae_question
    timed = _first("올해 삼재인데 뭘 조심해야 하나요?")
    assert timed.samjae_question and timed.time_range is not None


@pytest.mark.parametrize("q", ["제 대운이 좋은 편인가요?", "대운에 재성이 있나요?"])
def test_bare_daewoon_trait_question_uses_current_daewoon(q: str) -> None:
    """A7 — 성향 분기보다 '시점어 없는 대운 → 지금 대운' 규칙이 먼저다."""
    it = _first(q)
    assert it.daewoon_default is True
    assert it.time_range is not None and it.time_range.granularity is Granularity.DAEWOON


def test_samjae_flag_does_not_leak_into_followups() -> None:
    """A8 — 삼재를 곁들인 이직 질문의 후속('5월은 어때?')에는 삼재 표지가 없다."""
    head = _first("올해 삼재라는데 이직운 어때요?")
    assert head.samjae_question
    assert _first("5월은 어때?", prev=head).samjae_question is False
    # 반례 — 삼재만 물은 턴의 후속, 이번 말에 '삼재'가 있는 후속은 잇는다.
    only = _first("저 지금 삼재인가요?")
    assert only.samjae_question and only.event_key is None
    assert _first("내년은?", prev=only).samjae_question is True
    assert _first("그럼 삼재 끝나는 해는?", prev=head).samjae_question is True


@pytest.mark.parametrize("q", [
    "그 정도면 좋은 편인가요?", "이 사람이 제 편인가요?", "왜 이렇게 답이 다르죠?",
    "태어난 시간을 몰라도 상관 있나요?", "저한테도 행복이 있을까요?",
])
def test_followups_and_meta_questions_are_not_trait_questions(q: str) -> None:
    """A11 — 앞 답에 대한 되물음·남을 가리키는 말·서비스 질문은 본인 성향 질문이 아니다."""
    assert not is_self_trait_question(q)
    assert _first(q).query_type is not QueryType.CHART_ANALYSIS


def test_approach_word_needs_a_person() -> None:
    """A11 — '다가가'는 사람에게 다가갈 때만 연애 표지다."""
    assert _first("목표에 다가가고 있는 걸까요?").domain is not Domain.RELATIONSHIP


def test_samjae_year_is_sewoon_year() -> None:
    """A10 — 1월 1일~입춘 전날은 세운이 아직 앞 해다."""
    assert _sewoon_year(date(2028, 1, 15)) == 2027
    assert _sewoon_year(date(2028, 2, 10)) == 2028
    assert _sewoon_year(None) is None


# ── 채팅·그래프(A1·A6) ────────────────────────────────────────────────────────


class _Store:
    """대화 저장소 대역 — 스레드 상태만 메모리에 둔다."""

    def __init__(self) -> None:
        self.saved: dict = {}

    def migrate(self) -> None:
        return None

    def load(self, thread_id: str):
        return self.saved.get(thread_id)

    def save(self, state, owner_id: str = "default") -> None:
        self.saved[state.thread_id] = state


def test_other_person_directive_absent_when_companion_chart_attached() -> None:
    """A1 — 남편을 등록한 사용자의 남편 질문은 남편 명식이 실리므로 '명식이 있어야' 화법이 없다.

    종전에는 조건이 `partner_birth is None` 뿐이라 등록 동반자 턴에도 붙었다.
    """
    me = _birth(date(1990, 4, 17), time(9, 30))
    husband = _birth(date(1988, 9, 9), time(9, 30), gender="male")
    records = [
        SubjectRecord(subject_id="me", owner_id="o", kind="self", label="나",
                      relation_to_user="self", birth=me),
        SubjectRecord(subject_id="hb", owner_id="o", kind="companion", label="남편",
                      relation_to_user="husband", birth=husband),
    ]
    index = build_companion_alias_index(records, base_subject_id="me")
    for q in ("남편은 왜 그럴까요?", "남편이 바람을 피울 사주인가요?"):
        resp = chat_service.chat(
            me, q, _TODAY, True, thread_id="t-a1", store=_Store(), subject_label="나",
            owner_id="o", subject_id="me", companion_alias_index=index,
            companion_births={"hb": husband},
        )
        assert resp.status == "dry_run"
        assert OTHER_PERSON_TRAIT_DIRECTIVE not in (resp.prompt_preview or ""), q
    # 반례 — 등록 명식이 없으면 붙는다.
    alone = chat_service.chat(me, "남편이 바람을 피울 사주인가요?", _TODAY, True)
    assert OTHER_PERSON_TRAIT_DIRECTIVE in (alone.prompt_preview or "")


def test_graph_years_prefer_question_window() -> None:
    """A6 — 후보가 2021~2030에 고루 있어도 '내년(2027)' 질문은 2027을 먼저 계산한다."""
    cands = [SimpleNamespace(period=str(y), score=60 + (y % 3)) for y in range(2021, 2031)]
    cands.append(SimpleNamespace(period="2027-05", score=70))
    years, month_years = chat_service._graph_fact_years(cands, (2027, 2027))
    assert years[0] == 2027 and len(years) == chat_service._GRAPH_FACT_MAX_YEARS
    assert month_years == {2027}
    # 창이 없으면 점수 높은 순 → 이른 해(2027 은 월 후보 70 으로 가장 높다).
    free, _ = chat_service._graph_fact_years(cands, None)
    assert free[0] == 2027


# ── 말맛 사전 조건(B1·B2·B3·B4·B5·새 조건) ───────────────────────────────────

#: 가상 명식 1990-05-17 10:00(壬午일) — 일지 午·월지 巳, 태신약, 水 용신·火 구신·土 한신,
#: 2026-12-03 운 글자 丙丁午丑.
_CHART = date(1990, 5, 17)


def test_new_atoms_parse_and_label() -> None:
    for when in (
        "daybranch:午", "monthbranch:巳", "side:verystrong", "side:veryweak", "even:perfect",
        "sinsal:현침:many", "hwagae:open", "hwagae:sealed", "bothgod:month:식상",
        "lucktwin", "lucktwin:午", "lucktwin:deep", "luck:재성+luckrole:기신",
    ):
        assert sb.WHEN_RE.match(when), when
    for bad in ("daybranch:甲", "side:veryhigh", "hwagae:half", "bothgod:day:식상", "lucktwin:木"):
        assert not sb.WHEN_RE.match(bad), bad
    assert sb.atom_label("sinsal:현침:many") == "현침 두 기둥 이상"
    # B4 — 받침에 맞춘 조사
    assert sb.atom_label("yongkind:통관") == "통관으로 잡은 용신"
    assert sb.atom_label("yongkind:종") == "종으로 잡은 용신"
    assert sb.atom_label("onlyhour:식상") == "식상이 시주에만 있음"
    assert sb.atom_label("onlyhour:관성") == "관성이 시주에만 있음"


def test_position_and_band_atoms_on_real_chart() -> None:
    f = _facts(_CHART, today=_TODAY)
    assert f.day_branch == "午" and f.month_branch == "巳"
    assert sb.when_holds("daybranch:午", f) and sb.when_holds("monthbranch:巳", f)
    # 반례 — 자리를 바꾸면 성립하지 않는다(`branch:` 는 둘 다 성립).
    assert not sb.when_holds("daybranch:巳", f) and not sb.when_holds("monthbranch:午", f)
    assert sb.when_holds("branch:巳", f) and sb.when_holds("branch:午", f)
    assert f.strength_band == "태신약"
    assert sb.when_holds("side:veryweak", f) and sb.when_holds("side:weak", f)
    assert not sb.when_holds("side:verystrong", f)


def test_luck_group_binds_to_its_role() -> None:
    """B1 — 이 명식의 재성은 火(구신)라 '재성 운 + 기신'은 성립하지 않는다."""
    f = _facts(_CHART, today=_TODAY)
    roles = dict(f.element_roles)
    assert roles["水"] == "용신" and roles["火"] == "구신"
    assert "재성" in f.luck_groups
    # 운 글자 丙丁午(火 구신)·丑(土 한신) — 한신은 따로 서지만 재성(火)의 역할이 아니다.
    assert sb.when_holds("luckrole:한신", f) and sb.when_holds("luck:재성", f)
    assert not sb.when_holds("luck:재성+luckrole:한신", f)
    assert not sb.when_holds("luck:재성+luckrole:기신", f)
    assert sb.when_holds("luck:재성+luckrole:구신", f)


def test_lucktwin_and_borrowed_bingjon_lines() -> None:
    """D9 — 운의 午가 일지 午와 같다.

    원국에 午午 병존이 없어 그 병존 줄을 '지금 운' 조건으로 빌린다.
    """
    f = _facts(_CHART, today=_TODAY)
    assert "午" in f.twin_glyphs and "午" not in f.bingjon_chars
    assert sb.when_holds("lucktwin", f) and sb.when_holds("lucktwin:午", f)
    assert not sb.when_holds("lucktwin:子", f)
    r = calculate(_birth(_CHART))
    picked = sb.matched_items(r, set(sb.TOPICS), today=_TODAY)
    borrowed = [it for it in picked if it["when"] == "lucktwin:午"]
    assert borrowed and all(it["text"] for it in borrowed)
    # 반례 — 기준일이 없으면 운 글자가 없어 빌리지 않는다.
    no_day = sb.matched_items(r, set(sb.TOPICS))
    assert not [it for it in no_day if it["when"].startswith("lucktwin")]
    # 운 없이 만든 사실에서는 lucktwin 이 성립하지 않는다.
    assert not sb.when_holds("lucktwin", _facts(_CHART))


def test_unknown_hour_and_confirmed_role_override() -> None:
    """B2 — 출생시간 미상이면 용신 역할·잡은 방식이 비고, 확정 용신이 엔진과 다르면 방식이 빈다."""
    base = _facts(_CHART, today=_TODAY)
    assert base.element_roles and base.yong_kind is not None
    unknown = _facts(_CHART, None, today=_TODAY)
    assert not unknown.hour_known
    assert unknown.element_roles == () and unknown.yong_kind is None
    assert not sb.when_holds("luckrole:구신", unknown)
    same = {el: role for el, role in base.element_roles}
    assert _facts(_CHART, today=_TODAY, role_override=same).yong_kind == base.yong_kind
    flipped = dict(same, 水="기신", 火="용신")
    over = _facts(_CHART, today=_TODAY, role_override=flipped)
    assert over.yong_kind is None and dict(over.element_roles)["火"] == "용신"


def test_infidelity_cue_needs_the_actual_phrase() -> None:
    """B3 — '한눈에 반한'은 바람기 질문이 아니다."""
    assert sb.focus_words_for("한눈에 반한 사람이 있는데 잘될까요?") == ()
    assert sb.focus_words_for("남편이 한눈을 팔까요?") == sb.INFIDELITY_FOCUS
    assert sb.focus_words_for("저 바람기 있나요?") == sb.INFIDELITY_FOCUS


def test_daily_lines_use_one_ilju_condition() -> None:
    """B5 — 오늘의 운세 줄은 일주 하나로 정해지는 한 조건만(사전 전체가 지킨다)."""
    for ok in ("stem:甲", "branch:子", "daybranch:丑", "ilju:甲子"):
        assert _SCENE_DAILY_WHEN_RE.match(ok), ok
    for bad in (
        "monthbranch:丑", "daybranch:丑+side:weak", "group:식상:excess", "stem:甲+branch:子",
    ):
        assert not _SCENE_DAILY_WHEN_RE.match(bad), bad
    items = json.loads((_DICT / "scene_bank.json").read_text("utf-8"))["items"]
    assert all(_SCENE_DAILY_WHEN_RE.match(it["when"]) for it in items if it.get("daily"))


def test_position_lectures_use_position_conditions() -> None:
    """D1 — 월지 강의 줄은 월지 조건, 일지·띠 강의 줄은 일지 조건으로 옮겼다(대표 줄로 확인)."""
    items = json.loads((_DICT / "scene_bank.json").read_text("utf-8"))["items"]
    by_text = {it["text"]: it["when"] for it in items}
    assert by_text["윗사람으로 두기 좋다. 아랫사람이 덜 피곤하다."] == "monthbranch:亥"
    assert by_text["포부가 크고 눈이 높으며 말과 행동에 품이 있다."] == "daybranch:寅"
    ox = "한번 우기기 시작하면 중간에 틀린 줄 알아도 끝까지 물러서지 않는 사람."
    assert by_text[ox] == "daybranch:丑"
    # 辰 — 원문이 "용띠 혹은 지지가 진토"라 자리를 가리지 않는 줄은 `branch:` 그대로.
    dragon = "마음에 걸리는 일은 귀신같이 알고, 잘못하면 시원하게 사과하고 뒤끝이 없다."
    assert by_text[dragon] == "branch:辰"
    # 월지 강의·3월 회차에서 온 일주 칸 맞춤 줄은 뺐다.
    assert not [it for it in items if it["when"] in ("ilju:己丑", "ilju:己酉") and it.get("daily")
                and ("그때그때" in it["text"] or "좀 더 보자" in it["text"])]


def test_rare_shape_atoms_need_their_facts() -> None:
    """D4 — 넓은 조건(`even`·`sinsal:현침`)이 서도 좁은 조건은 제 사실에서만 선다."""
    f = _facts(_CHART, today=_TODAY)
    counts = dict(f.sinsal_counts)
    assert sb.when_holds("sinsal:현침:many", f) is (counts.get("현침", 0) >= sb.SINSAL_MANY_MIN)
    assert sb.when_holds("even:perfect", f) is f.even_perfect
    if not f.even:
        assert not f.even_perfect


# ── 삼존 빈칸(네 기둥 연속·천간 삼존) ────────────────────────────────────────


def test_four_in_a_row_branch_is_samjon_with_day_center() -> None:
    # 庚午년 壬午월 戊午일 戊午시 — 지지 午 네 기둥 연속.
    f = _facts(date(1990, 6, 22), time(12, 0))
    assert f.samjon and f.samjon_day
    assert sb.when_holds("samjon", f) and sb.when_holds("samjon:day", f)
    assert sb.when_holds("bingjon:午", f) and sb.when_holds("bingjon:day", f)


def test_stem_triple_is_samjon_without_day_branch_triple() -> None:
    # 甲戌년 甲戌월 甲申일 — 천간 甲 세 기둥 연속, 지지는 연·월 戌戌 한 쌍뿐.
    f = _facts(date(1994, 10, 25), time(12, 0))
    assert f.day_branch != "戌"
    assert f.samjon and not f.samjon_day
    assert sb.when_holds("bingjon:甲", f)


def test_samjae_asked_with_only_past_hits_says_it_ended() -> None:
    """A10 후속 — 창 안의 삼재 해가 모두 지난 해면 '아래 해부터'가 아니라 '끝났다'로 잇는다."""
    from saju_engines.sinsal_direction import format_samjae_lines

    # 가상 명식 1984-11-02 — 연지 子, 삼재 寅卯辰 = 2022~2024·2034~2036.
    chart = calculate(_birth(date(1984, 11, 2), time(9, 30), gender="male"))
    past = "\n".join(
        format_samjae_lines(chart, [2023, 2024, 2025, 2026], current_year=2026, asked=True)
    )
    assert "2026년은 삼재 해가 아니다" in past
    assert "가장 가까운 삼재는 2024년에 끝났다고 이을 것." in past and "부터라고" not in past
    ahead = "\n".join(format_samjae_lines(chart, [2025, 2026, 2034], current_year=2026, asked=True))
    assert "다음 삼재는 2034년부터라고 이을 것." in ahead and "끝났다고" not in ahead
