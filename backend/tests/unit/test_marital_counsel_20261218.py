"""부부·이혼 상담 영상 대조층 회귀 고정 (2026-12-18 데굴님 승인·확장 지시).

대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_DIVORCE_COUNSEL.md. 질문 표지(정·반례)·파서 영역 교정·
답의 형태 지시문·서술 줄(부부 운 결·본인 대운 전환·일간 실행 결·만난 해)·두 사람 줄(대운 방향·
천간 합·일간 상생)·궁합의 계절 보완 신호·사전 검사·채팅과 리포트 배선·플래그 OFF 동작을 함께
고정한다.

픽스처는 모두 가상 생년월일이다(방송에 나온 상담자의 생년월일은 쓰지 않는다). 조건이 성립하는
날짜는 2026-12-18 기준으로 날짜 격자를 훑어 잡았다.
"""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path
from types import SimpleNamespace

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import marital_counsel as mc
from saju_engines import period_v2_config
from saju_engines.compatibility_engine import (
    _element_season_signals,
    analyze_compatibility,
)
from saju_engines.context_reducer import build_birth_summary
from saju_engines.dictionaries import MaritalCounselTextFile, _lint_marital_counsel_text
from saju_engines.pattern_transit import daewoon_ganji_by_year
from saju_engines.query_parser import parse_message
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.compatibility import (
    CompatDirection,
    CompatSignal,
    CompatSignalKind,
)
from saju_shared_types.constants import BRANCH_CLASHES
from saju_shared_types.enums import Branch
from saju_shared_types.intent import Domain, SubjectKind, SubjectRef
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.report import ReportPeriod, ReportSpec

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
_TODAY = date(2026, 12, 18)


def _birth(d: str, g: str) -> BirthInput:
    return BirthInput(
        birth_date=date.fromisoformat(d), birth_time=time(10, 30),
        birth_place_name="서울특별시", gender=g,
    )


def _result(d: str, g: str) -> ManseV2Result:
    birth = _birth(d, g).model_copy(update={"reference_date": _TODAY})
    return calculate(birth)


def _with_codes(result: ManseV2Result, code: str) -> ManseV2Result:
    """대운 역할 코드를 한 값으로 덮은 사본 — 두 사람 방향 상태를 정해 놓고 줄을 본다."""
    out = result.model_copy(deep=True)
    assert out.luck_cycles is not None
    for item in out.luck_cycles.daewoon_table:
        item.luck_label_code = code
    return out


# ── ① 질문 표지 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("남편이 바람을 피우는 것 같은데 제 사주에 나오나요?", True),
        ("남편 외도가 언제부터였는지 보이나요?", True),
        ("남자친구가 한눈 팔 시기가 있나요?", True),
        ("제가 바람기가 있나요?", False),  # 상대를 가리키는 말이 없다 — 본인 성향 질문
        ("올해 바람이 있다면 이직이에요", False),  # 소망의 '바람'
    ],
)
def test_spouse_infidelity_question(question: str, expected: bool) -> None:
    assert mc.is_spouse_infidelity_question(question) is expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("남편이 때려요. 참고 살아야 하나요?", True),
        ("남편한테 맞고 사는데 이혼해야 할까요?", True),
        ("가정폭력 때문에 힘들어요", True),
        ("아이가 친구를 때려요", False),
        ("남편이 일을 때려치웠어요", False),
    ],
)
def test_partner_violence(question: str, expected: bool) -> None:
    assert mc.is_partner_violence(question) is expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("주말부부로 지내고 있는데 계속 이렇게 살아도 될까요?", True),
        ("주말부부를 그만하고 싶은데 언제 합칠 수 있을까요?", False),  # 합가 = 거주 이동
        ("남편과 평생 같이 살 수 있을까요?", True),
        ("이 사람이랑 평생 함께할 수 있을까?", True),
        ("평생 함께할 직업이 뭘까?", False),
        ("남편 건강에 해로운 음식이 있나요?", False),
    ],
)
def test_marriage_keep_position(question: str, expected: bool) -> None:
    assert (mc.marriage_keep_position(question) >= 0) is expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("남편과 말이 안 통해요. 각방 쓴 지 오래됐어요.", True),
        ("이번 달 남편이랑 왜 이렇게 싸울까요?", True),
        ("남자친구랑 자주 싸우는데 헤어져야 할까요?", True),
        ("아내와 대화가 없어요", True),
        ("팀장과 말이 안 통해요", False),
        ("남편이 직장에서 싸웠대요", False),
    ],
)
def test_marital_talk_question(question: str, expected: bool) -> None:
    assert mc.is_marital_talk_question(question) is expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("남편이랑 생활비만 반반 내고 각자 관리하는데 괜찮을까요?", True),
        ("남자친구가 결혼해도 돈을 안 합치겠대요", True),
        ("생활비만 겨우 버는데 재물운 어때요?", False),
        ("각자 통장 관리하는 게 맞을까요?", False),  # 상대를 가리키는 말이 없다
    ],
)
def test_split_money_question(question: str, expected: bool) -> None:
    assert mc.is_split_money_question(question) is expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("언제쯤 인연을 만날 수 있을까요?", True),
        ("결혼운이 언제 들어오나요?", True),
        ("언제 이혼하는 게 좋을까요?", False),
        ("남편이 언제 바람을 피웠나요? 결혼한 지 3년이에요", False),  # 부부 문제 질문
        ("올해 재물운 어때?", False),
    ],
)
def test_meeting_when_question(question: str, expected: bool) -> None:
    assert mc.is_meeting_when_question(question) is expected


@pytest.mark.parametrize(
    ("question", "expected"),
    [
        ("2019년에 만난 남편인데 이혼해야 할까요?", 2019),
        ("3년 전에 만난 남자친구와 결혼해도 될까요?", 2023),
        ("작년에 만난 여자친구랑 잘 될까요?", 2025),
        ("올해 사귀기 시작한 사람이 있어요", 2026),
        ("2030년에 만날 사람이 궁금해요", None),  # 앞날
        ("오래 만난 남자친구가 있어요", None),  # 해가 없다
    ],
)
def test_met_year_of(question: str, expected: int | None) -> None:
    assert mc.met_year_of(question, _TODAY) == expected


def test_marital_issue_and_context() -> None:
    assert mc.is_marital_issue_question("아이 크면 졸혼하고 싶은데 괜찮을까요?")
    assert mc.is_marital_issue_question("남편과 말이 안 통해요")
    assert not mc.is_marital_issue_question("언제쯤 인연을 만날 수 있을까요?")
    assert mc.is_marital_context("언제 연애할 수 있을까요?", "married")
    assert mc.is_marital_context("남편이랑 요즘 어때요?", None)
    assert not mc.is_marital_context("언제 연애할 수 있을까요?", None)


# ── 파서 영역 교정(분류 모델 없이 문자열 규칙만으로 잡혀야 한다) ────────────


@pytest.mark.parametrize(
    ("question", "domain"),
    [
        ("남편이 바람을 피우는 것 같은데 제 사주에 나오나요?", Domain.RELATIONSHIP),
        ("남편이 때려요. 참고 살아야 하나요?", Domain.RELATIONSHIP),
        ("주말부부로 지내고 있는데 계속 이렇게 살아도 될까요?", Domain.RELATIONSHIP),
        ("남편과 평생 같이 살 수 있을까요?", Domain.RELATIONSHIP),
        ("아이 크면 졸혼하고 싶은데 괜찮을까요?", Domain.RELATIONSHIP),
        ("남편과 말이 안 통해요. 각방 쓴 지 오래됐어요.", Domain.RELATIONSHIP),
        ("남편이랑 생활비만 반반 내고 각자 관리하는데 이대로 괜찮을까요?", Domain.RELATIONSHIP),
        ("작년에 만난 여자친구랑 잘 될까요?", Domain.RELATIONSHIP),
        # 반례 — 종전 영역 유지
        ("주말부부를 그만하고 싶은데 언제 합칠 수 있을까요?", Domain.RELOCATION),
        ("생활비만 겨우 버는데 재물운 어때요?", Domain.WEALTH),
        ("남편이 직장에서 싸웠대요", Domain.CAREER),
    ],
)
def test_parser_domain(question: str, domain: Domain) -> None:
    parsed = parse_message(question, today=_TODAY)
    assert parsed.intents[0].domain is domain, question


def test_lifelong_together_is_not_lifetime_scan() -> None:
    """'평생 같이 살 수'의 평생은 인생 단계 창(출생~100세)이 아니다."""
    parsed = parse_message("남편과 평생 같이 살 수 있을까요?", today=_TODAY)
    tr = parsed.intents[0].time_range
    assert tr is None or tr.raw_expression != "평생"
    kept = parse_message("평생 재물운이 어때?", today=_TODAY)
    assert kept.intents[0].time_range is not None  # 인생 단계 창은 그대로


# ── ② 지시문 ────────────────────────────────────────────────────────────────


def test_marital_directives_order_and_scope() -> None:
    out = mc.marital_directives("남편한테 맞고 사는데 이혼해야 할까요?")
    assert out[0] is mc.PARTNER_VIOLENCE_SAFETY_DIRECTIVE  # 안전 안내가 맨 앞
    assert mc.DIVORCE_TWO_AXIS_DIRECTIVE in out
    assert mc.DIVORCE_REASON_READINESS_DIRECTIVE in out
    assert "112" in out[0] and "1366" in out[0]
    assert mc.marital_directives("남편 외도가 의심돼요") == [mc.SPOUSE_INFIDELITY_DIRECTIVE]
    assert mc.marital_directives("남편과 말이 안 통해요") == [mc.MARITAL_TALK_DIRECTIVE]
    assert mc.marital_directives("남편이랑 생활비만 나눠 내요") == [
        mc.MARITAL_MONEY_PLAN_DIRECTIVE
    ]
    assert mc.marital_directives("올해 재물운 어때?") == []


def test_talk_directive_is_dropped_when_violence_is_mentioned() -> None:
    """폭력이 언급되면 대화 방식 조언을 싣지 않는다(견디고 맞추라는 말로 읽힌다)."""
    out = mc.marital_directives("남편이랑 자주 싸우는데 남편이 때려요")
    assert mc.PARTNER_VIOLENCE_SAFETY_DIRECTIVE in out
    assert mc.MARITAL_TALK_DIRECTIVE not in out


def test_directives_carry_no_gender_rule_or_verdict() -> None:
    assert "성별로 정하지 말 것" in mc.MARITAL_TALK_DIRECTIVE
    assert "옳다 그르다 가리지 말" in mc.MARITAL_MONEY_PLAN_DIRECTIVE
    assert "권고로 쓰지 말 것" in mc.DIVORCE_TWO_AXIS_DIRECTIVE
    assert "확정할 수 없다" in mc.SPOUSE_INFIDELITY_DIRECTIVE


# ── ③ 서술 줄 ───────────────────────────────────────────────────────────────


def test_strain_block_female_officer_jiecai_and_palace_clash() -> None:
    """1980-01-05 여 — 대운 辛巳·세운 2026 丙午 겁재, 세운 2027 丁未 배우자궁 충."""
    r = _result("1980-01-05", "female")
    block = mc.marital_strain_block(r, [2026, 2027, 2028], daewoon_ganji_by_year(r))
    assert block[0].startswith("[부부 운 결")
    body = "\n".join(block)
    assert "- 대운 辛巳 / 세운 2026년 丙午: 원국의 관성(배우자성)을 운의 겁재가" in body
    assert "- 세운 2027년 丁未: 배우자궁(일지)이 운의 지지와 충하는 기간" in body
    assert "외도가 실제로 있었다고 볼 수는 없다" in body
    assert "다시 가까워지는 경우가 많다" in body


def test_strain_block_single_items() -> None:
    jiecai = _result("1980-02-08", "female")
    only_jiecai = "\n".join(
        mc.marital_strain_block(jiecai, [2028], daewoon_ganji_by_year(jiecai))
    )
    assert "세운 2028년 戊申: 원국의 관성" in only_jiecai
    clash = _result("1980-03-30", "female")
    only_clash = "\n".join(mc.marital_strain_block(clash, [2028], daewoon_ganji_by_year(clash)))
    assert "세운 2028년 戊申: 배우자궁" in only_clash
    assert "원국의 관성" not in only_clash


def test_strain_block_male_has_no_jiecai_line() -> None:
    """관성 × 겁재 줄은 여성 명식 전용 — 같은 생년월일의 남성 명식에는 없다."""
    r = _result("1980-01-05", "male")
    assert "female_officer_jiecai" not in mc.marital_strain_ids("丙午", r)
    assert mc.marital_strain_block(r, [], None) == []


def test_strain_block_month_clash_line() -> None:
    r = _result("1980-01-05", "female")
    assert r.pillars is not None
    day_branch = Branch(str(r.pillars.day.branch))
    clash = next(
        b for pair in BRANCH_CLASHES if day_branch in pair for b in pair if b != day_branch
    )
    other = next(b for b in Branch if frozenset({b, day_branch}) not in BRANCH_CLASHES)
    months = [
        ("2027-03", f"甲{clash.value}"), ("2027-04", f"甲{other.value}"),
        ("2027", f"甲{clash.value}"),  # 달 라벨이 아니면 보지 않는다
    ]
    block = mc.marital_strain_block(r, [], None, month_periods=months)
    assert len(block) == 2
    assert block[1].startswith(f"- 월운 2027-03 甲{clash.value}: 월운 지지가 배우자궁")
    many = [(f"2027-{m:02d}", f"甲{clash.value}") for m in range(1, 8)]
    capped = mc.marital_strain_block(r, [], None, month_periods=many)[1]
    assert capped.count("2027-") == mc.MAX_STRAIN_MONTHS


def test_own_turn_lines_window() -> None:
    """1980-01-05 여 — 교운 2020·2030. 올해 앞뒤 두 해 안일 때만 싣는다."""
    r = _result("1980-01-05", "female")
    assert mc.own_turn_lines(r, _TODAY) == []  # 2026: 2030 교운까지 네 해
    near = mc.own_turn_lines(r, date(2029, 6, 1))
    assert near[0].startswith("[본인 대운 전환")
    assert "2030년 무렵 대운 辛巳" in near[1] and "→ 壬午" in near[1]
    assert "내 운이 바뀌어" in near[1]
    assert mc.own_turn_lines(r, date(2021, 6, 1))[1].startswith("- 2020년 무렵")


@pytest.mark.parametrize(
    ("birth_date", "marker"),
    [
        ("1981-03-01", "戊土 일간"),  # 戊 — 실행이 더딘 쪽
        ("1981-03-07", "甲木·庚金 일간"),  # 甲
        ("1981-03-03", "甲木·庚金 일간"),  # 庚
    ],
)
def test_decision_style_lines(birth_date: str, marker: str) -> None:
    lines = mc.decision_style_lines(_result(birth_date, "female"))
    assert lines[0].startswith("[이혼 결정 — 일간의 실행 결")
    assert marker in lines[1]


def test_decision_style_lines_other_day_masters_are_empty() -> None:
    assert mc.decision_style_lines(_result("1981-03-10", "female")) == []  # 丁


def test_met_year_lines() -> None:
    """1980-01-05 여 — 2012 壬辰(천간 용신)·2019 己亥(천간 기신)·2015(한신, 줄 없음)."""
    r = _result("1980-01-05", "female")
    clear = mc.met_year_lines(r, "2012년에 만난 남편인데 요즘 어때요?", _TODAY)
    assert "2012년 세운 壬辰(천간 壬: 용신)" in clear[0]
    assert "또렷한 때에 맺은 인연" in clear[1]
    blur = mc.met_year_lines(r, "2019년에 만난 남편인데 이혼해야 할까요?", _TODAY)
    assert "2019년 세운 己亥(천간 己: 기신)" in blur[0] and "그때 대운 庚辰" in blur[0]
    assert "상대가 나쁜 사람이라는 뜻이 아니라" in blur[1]
    assert mc.met_year_lines(r, "2015년에 만난 남편", _TODAY) == []
    assert mc.met_year_lines(r, "남편과 요즘 어때요?", _TODAY) == []


# ── 두 사람 줄 ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("code_a", "code_b", "state"),
    [
        ("pure_yongsin_luck", "partial_yongsin", "both_good"),
        ("pure_gisin_luck", "partial_gisin", "both_bad"),
        ("partial_yongsin", "pure_gisin_luck", "split"),
        ("pure_gisin_luck", "pure_yongsin_luck", "split"),
        ("mixed_yongsin_surface", "pure_yongsin_luck", "unclear"),
        ("", "pure_gisin_luck", "unclear"),
    ],
)
def test_pair_direction_state(code_a: str, code_b: str, state: str) -> None:
    assert mc.pair_direction_state(code_a, code_b) == state


def test_pair_lines_stem_hap_and_unclear_direction() -> None:
    """1980-01-05 여(丁) × 1975-02-05 남(壬) — 천간 합, 대운은 둘 다 혼합이라 가르지 않는다."""
    a, b = _result("1980-01-05", "female"), _result("1975-02-05", "male")
    text = "\n".join(mc.pair_marital_lines(a, b, _TODAY, "본인", "상대"))
    assert "[두 사람 일간 천간 합 — 丁·壬(서술 전용)]" in text
    assert "방향을 가르지 않음" in text
    assert "읽는 법" not in text  # 가르지 않는 구간에는 읽는 법 문구가 없다
    assert "- 앞으로 30년 대운 흐름: 본인 辛巳(2020–2030" in text
    assert "헤어짐·이혼을 확정하지 말 것" in text


def test_pair_lines_stem_feed_pair() -> None:
    """1980-01-05 여(丁) × 1981-03-01 남(戊) — 일간 상생(丁 → 戊)."""
    a, b = _result("1980-01-05", "female"), _result("1981-03-01", "male")
    text = "\n".join(mc.pair_marital_lines(a, b, _TODAY, "본인", "상대"))
    assert "[두 사람 일간 상생 — 본인 丁 → 상대 戊(서술 전용)]" in text
    assert "불이 흙을 구워" in text
    assert "지나친 간섭을 삼가고" in text
    assert "보완 신호가 하나 더 있는 것처럼 세지 말 것" in text
    swapped = "\n".join(mc.pair_marital_lines(b, a, _TODAY, "본인", "상대"))
    assert "[두 사람 일간 상생 — 상대 丁 → 본인 戊(서술 전용)]" in swapped


def test_season_pairs_are_compat_signals_not_pair_lines() -> None:
    """가을생 × 봄·여름생, 봄생 × 여름생은 궁합 신호 '계절 보완'(한 방향) — 서술 줄이 아니다."""
    autumn = _result("1982-09-20", "male")  # 酉월
    spring = _result("1984-04-20", "female")  # 辰월
    summer = _result("1983-06-20", "male")  # 午월
    winter = _result("1980-01-05", "female")  # 子월

    def season(a: ManseV2Result, b: ManseV2Result) -> list[CompatSignal]:
        return [
            x for x in _element_season_signals(a, b)
            if x.kind is CompatSignalKind.SEASON_COMPLEMENT
        ]

    one = season(spring, autumn)
    assert len(one) == 1 and one[0].label == "계절 보완" and not one[0].auxiliary
    assert one[0].direction is CompatDirection.HARMONY
    assert "상대 가을생 ↔ 본인 봄생" in one[0].detail and "상대 쪽에서 본" in one[0].detail
    two = season(spring, summer)
    assert len(two) == 1 and "본인 봄생 ↔ 상대 여름생" in two[0].detail
    assert "본인 쪽에서 본" in two[0].detail
    assert "본인 가을생 ↔ 상대 여름생" in season(autumn, summer)[0].detail
    # 여름 ↔ 겨울은 종전 신호 그대로, 그 밖의 조합에는 신호가 없다.
    assert season(winter, summer)[0].label == "계절(조후) 보완"
    assert season(spring, spring) == []
    assert season(autumn, winter) == []
    assert season(summer, spring)[0].detail.startswith("상대 봄생 ↔ 본인 여름생")
    lines = "\n".join(mc.pair_marital_lines(spring, autumn, _TODAY, "본인", "상대"))
    assert "태어난 계절" not in lines


def test_stem_feed_lines_apply_to_non_romantic_pairs() -> None:
    """일간 상생 다섯 쌍은 관계 종류와 무관 — 비연애 관계 궁합 블록에는 상생 줄만 싣는다."""
    a, b = _result("1980-01-05", "female"), _result("1981-03-01", "male")
    feed = mc.pair_stem_feed_lines(a, b, "본인", "어머니")
    assert feed[0].startswith("[두 사람 일간 상생 — 본인 丁 → 어머니 戊")
    assert mc.pair_stem_feed_lines(a, _result("1975-02-05", "male"), "본인", "상대") == []
    su, pu = build_birth_summary(a).useful_gods, build_birth_summary(b).useful_gods
    data = SimpleNamespace(
        compatibility=analyze_compatibility(a, b, su, pu), result=a, partner_result=b,
        today=_TODAY, hour_unknown=False, non_romantic_pair=True, partner_label="어머니",
    )
    block = "\n".join(report_service._ReportData.compatibility_block(data))
    assert "[두 사람 일간 상생 — 본인 丁 → 어머니 戊" in block
    assert "[두 사람 대운 방향" not in block
    data.non_romantic_pair = False
    romantic = "\n".join(report_service._ReportData.compatibility_block(data))
    assert "[두 사람 일간 상생" in romantic and "[두 사람 대운 방향" in romantic


@pytest.mark.parametrize(
    ("code_a", "code_b", "label", "marker"),
    [
        ("pure_yongsin_luck", "partial_yongsin", "두 사람 모두 맞는 흐름", "함께 계획을 세우고"),
        ("pure_gisin_luck", "partial_gisin", "두 사람 모두 맞지 않는 흐름", "받쳐 줄 여력이"),
        ("pure_yongsin_luck", "pure_gisin_luck", "방향이 엇갈림", "맞는 흐름에 든 쪽에서 먼저"),
    ],
)
def test_pair_lines_direction_states(code_a: str, code_b: str, label: str, marker: str) -> None:
    a = _with_codes(_result("1980-01-05", "female"), code_a)
    b = _with_codes(_result("1975-02-05", "male"), code_b)
    text = "\n".join(mc.pair_marital_lines(a, b, _TODAY, "본인", "상대"))
    assert f"→ {label}" in text
    assert marker in text
    assert "다음 변화" not in text  # 대운표 전체가 같은 코드라 변화가 없다


def test_pair_lines_long_split_and_next_change() -> None:
    a = _with_codes(_result("1980-01-05", "female"), "pure_yongsin_luck")
    b = _with_codes(_result("1975-02-05", "male"), "pure_gisin_luck")
    long_split = "\n".join(mc.pair_marital_lines(a, b, _TODAY, "본인", "상대"))
    assert "길게 이어지는 엇갈림" in long_split
    assert "배경:" not in long_split
    # 상대의 다음 대운부터 용신운으로 바꾸면 → '다음 변화' + 배경 문구, 길게 이어지는 엇갈림 없음.
    assert b.luck_cycles is not None
    for item in b.luck_cycles.daewoon_table:
        if item.approx_start_date > _TODAY:
            item.luck_label_code = "pure_yongsin_luck"
    changed = "\n".join(mc.pair_marital_lines(a, b, _TODAY, "본인", "상대"))
    assert "- 다음 변화:" in changed and "→ 두 사람 모두 맞는 흐름" in changed
    assert "배경: 대운은 세 개(약 30년)" in changed
    assert "길게 이어지는 엇갈림" not in changed


# ── 사전 ────────────────────────────────────────────────────────────────────


def test_dictionary_schema_and_lint() -> None:
    raw = json.loads(
        (_DICTS / "interpretations" / "marital_counsel_text.json").read_text(encoding="utf-8")
    )
    parsed = MaritalCounselTextFile.model_validate(raw)
    assert len(parsed.items) == 20
    assert _lint_marital_counsel_text(parsed) == []
    assert all(it.reviewed is False for it in parsed.items)


def test_dictionary_lint_rejects_verdict_words() -> None:
    raw = json.loads(
        (_DICTS / "interpretations" / "marital_counsel_text.json").read_text(encoding="utf-8")
    )
    raw["items"][0]["text"] += " 이 시기에는 반드시 이혼한다."
    errors = _lint_marital_counsel_text(MaritalCounselTextFile.model_validate(raw))
    assert any("반드시" in e for e in errors) and any("이혼한다" in e for e in errors)


# ── 채팅 배선(dry-run — 질문은 파서 단독으로 영역이 잡히는 문장만) ──────────


def _preview(question: str, d: str = "1980-01-05", status: str | None = "married") -> str:
    resp = chat_service.chat(
        _birth(d, "female"), question, today=_TODAY, dry_run=True, relationship_status=status,
    )
    assert resp.status == "dry_run", (question, resp.status)
    return resp.prompt_preview or ""


def test_chat_divorce_question_blocks() -> None:
    body = _preview("2019년에 만난 남편인데 이혼해야 할까요?")
    assert "[이혼 답 2축 계약]" in body
    assert "[이혼 상담 — 사유와 준비]" in body
    assert "[부부 운 결" in body
    assert "[만난 해의 운 — 2019년 세운 己亥" in body
    assert "[인연 시기 — 행동]" not in body
    assert "가장 유리한 시기 하나" not in body  # 만남 시기 지시문은 붙지 않는다


def test_chat_divorce_question_decision_style_for_wu_day_master() -> None:
    body = _preview("남편이랑 이혼하려고 하는데 언제쯤 정리가 될까요?", d="1981-03-01")
    assert "[이혼 결정 — 일간의 실행 결" in body and "戊土 일간" in body


def test_chat_violence_question_puts_safety_first_and_drops_strain_block() -> None:
    body = _preview("남편이 때려요. 참고 살아야 하나요?")
    assert "[안전 우선 — 다른 지시보다 먼저 적용]" in body
    assert "[부부 운 결" not in body  # '지나가는 시기' 문구가 견디라는 말로 읽히지 않게


def test_chat_talk_and_money_questions() -> None:
    talk = _preview("남편과 말이 안 통해요. 각방 쓴 지 오래됐어요.")
    assert "[부부 소통 고민 — 조언의 형태]" in talk
    assert "가장 유리한 시기 하나" not in talk
    money = _preview("남편이랑 생활비만 반반 내고 각자 관리하는데 이대로 괜찮을까요?")
    assert "[돈을 따로 관리하는 고민 — 조언의 형태]" in money


def test_chat_meeting_question_active_directive_only_for_unmarried() -> None:
    question = "언제쯤 인연을 만날 수 있을까요?"
    assert "[인연 시기 — 행동]" in _preview(question, status=None)
    married = _preview(question, status="married")
    assert "[인연 시기 — 행동]" not in married


def test_chat_infidelity_question_blocks() -> None:
    body = _preview("남편이 바람을 피우는 것 같은데 제 사주에 나오나요?")
    assert "[배우자 외도 질문 — 답의 형태]" in body
    assert "[부부 운 결" in body


def test_chat_flag_off_drops_blocks(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "MARITAL_COUNSEL_ENABLED", False)
    body = _preview("2019년에 만난 남편인데 이혼해야 할까요?")
    markers = ("[이혼 답 2축 계약]", "[부부 운 결", "[만난 해의 운", "[이혼 상담 — 사유와 준비]")
    for marker in markers:
        assert marker not in body, marker
    single = _preview("언제쯤 인연을 만날 수 있을까요?", status=None)
    assert "[인연 시기 — 행동]" not in single


def test_chat_pair_block_carries_pair_lines() -> None:
    resp = chat_service.chat(
        _birth("1980-01-05", "female"), "남편과 궁합이 어떤가요?", today=_TODAY, dry_run=True,
        relationship_status="married", partner_birth=_birth("1975-02-05", "male"),
    )
    body = resp.prompt_preview or ""
    assert "[두 사람 일간 천간 합 — 丁·壬(서술 전용)]" in body
    assert "[두 사람 대운 방향" in body
    assert "앞으로 30년 대운 흐름" in body


# ── 리포트 배선 ─────────────────────────────────────────────────────────────


def _report_bodies(
    monkeypatch: pytest.MonkeyPatch, status: str | None, today: date = _TODAY,
) -> dict[str, str]:
    monkeypatch.setattr(
        report_service, "profile_event_signals", lambda *_a, **_k: (None, None, status, None),
    )
    year = today.year
    spec = ReportSpec(
        product_code="RPT_FOCUS",
        subjects=[SubjectRef(kind=SubjectKind.SELF, label="본인")],
        topic="relationship",
        period=ReportPeriod(start=f"{year}-01-01", end=f"{year}-12-31"),
    )
    ctxs = report_service.plan_report(_birth("1980-01-05", "female"), spec, today)
    return {c.section_id: c.body_prompt for c in ctxs}


def test_report_relationship_sections_carry_strain_block_for_married(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    bodies = _report_bodies(monkeypatch, "married")
    assert any("[부부 운 결" in body for body in bodies.values())
    single = _report_bodies(monkeypatch, None)
    assert all("[부부 운 결" not in body for body in single.values())


def test_report_flag_off(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "MARITAL_COUNSEL_ENABLED", False)
    bodies = _report_bodies(monkeypatch, "married")
    assert all("[부부 운 결" not in body for body in bodies.values())
