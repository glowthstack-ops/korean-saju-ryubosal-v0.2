"""대운 변화 통변 강의 대조 반영 고정 (2026-12-11 데굴님 결정 — "제안대로 진행").

규격: doc/v2_2/EXTERNAL_TEXT_GAP_DAEWOON_SHIFT.md.

- 결함 교정: '좋은 대운이라는데 왜 힘들까요'가 대운 시기 질문으로 분류되던 것, '운이 바뀌는
  신호인가요'·'운이 좋아지는 시기에 뭘 해야 하나요'가 범위 좁힘 안내로 반려되던 것, 꾸미는 말의
  과거형 때문에 회고로 뒤집히던 것, 현재 대운 표기와 정확한 교운일의 어긋남, '지금 대운' 창의 배경
  줄이 막 넘어온 교운을 빼던 것.
- 서술층: 맞는 대운으로 들어서는 교운(앞 대운이 좋음이 아닌 모든 경우)의 초입 모습·움직임 순서·
  제안하는 쪽, 전환이 드러나기 쉬운 해, 대운이 바뀌는 때 읽는 법.
- 점수·판정 불변.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

import pytest

from saju_api.services import chat_service
from saju_api.services.manse_service import calculate
from saju_engines.daewoon_turn import (
    SHIFT_YEAR_MAX_WINDOW_YEARS,
    YearSignal,
    daewoon_position_lines,
    daewoon_turn_lines,
    jiao_transition_note,
    shift_year_lines,
    turn_key,
)
from saju_engines.dictionaries import DaewoonTurnTextFile, _lint_daewoon_turn_text
from saju_engines.structural_context import (
    DAEWOON_SHIFT_READING_DIRECTIVE,
    DAEWOON_TRANSITION_SIGNALS_DIRECTIVE,
    GOOD_LUCK_HARD_DIRECTIVE,
    LUCK_SHIFT_QUESTION_DIRECTIVE,
)
from saju_engines.time_parser import (
    is_daewoon_when_question,
    is_good_luck_hard_question,
    is_luck_shift_question,
    parse_time,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import TimeScope

_T = date(2026, 12, 11)
_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"


def _birth(d: str = "1970-11-27", t: str = "08:30", gender: str = "female") -> BirthInput:
    """합성 명식 — 1970-11-27 08:30 여: 壬午(혼합) → 辛巳(강한 용신운), 정확 교운일 2027-04-12."""
    return BirthInput(
        calendar_type="solar", birth_date=d, birth_time=t, birth_place_name="서울",
        gender=gender, reference_date=_T.isoformat(),
    )


def _chart(d: str = "1970-11-27", t: str = "08:30", gender: str = "female"):
    return calculate(_birth(d, t, gender))


# ── 사전 ──────────────────────────────────────────────────────────────────────


def _dict_file() -> DaewoonTurnTextFile:
    path = _DICTS / "interpretations" / "daewoon_turn_text.json"
    return DaewoonTurnTextFile.model_validate(json.loads(path.read_text("utf-8")))


def test_dictionary_has_ten_items_and_passes_lint() -> None:
    parsed = _dict_file()
    assert len(parsed.items) == 10
    assert _lint_daewoon_turn_text(parsed) == []


@pytest.mark.parametrize(("item_id", "text", "needle"), [
    ("entering_good_steps", "새로 익힐 한 가지에 500만 원을 들인다.", "만 원"),
    ("entering_good_first_scene", "이혼하고 나서야 일이 풀릴 수 있다.", "이혼"),
    ("propose_first", "{year}년에 먼저 제안하는 쪽에 선다.", "자리표시"),
    ("shift_year_note", "신호가 가장 강한 해는 {year}년이다.", "자리표시 누락"),
])
def test_lint_rejects_amount_breakup_and_placeholder_misuse(
    item_id: str, text: str, needle: str,
) -> None:
    """금액 숫자·관계를 끊으라는 낱말·자리표시 오용은 lint 가 막는다(데굴님 결정 1·쓰지 않을 것)."""
    parsed = _dict_file()
    for it in parsed.items:
        if it.id == item_id:
            it.text = text
    errors = _lint_daewoon_turn_text(parsed)
    assert errors and any(needle in e for e in errors)


# ── 교운 방향 키·문구 ────────────────────────────────────────────────────────


@pytest.mark.parametrize(("prev", "nxt", "key"), [
    ("pure_yongsin_luck", "pure_gisin_luck", "good_to_bad"),
    ("partial_gisin", "partial_yongsin", "bad_to_good"),
    ("mixed_gisin_surface", "pure_yongsin_luck", "other_to_good"),
    ("neutral_luck", "partial_yongsin", "other_to_good"),
    ("yongsin_overflow_luck", "pure_yongsin_luck", "other_to_good"),
    # 반례 — 좋음 → 좋음, 맞는 대운이 아닌 쪽으로 가는 쌍은 방향을 말하지 않는다.
    ("pure_yongsin_luck", "partial_yongsin", None),
    ("mixed_gisin_surface", "pure_gisin_luck", None),
    ("pure_gisin_luck", "mixed_yongsin_surface", None),
    ("partial_yongsin", "yongsin_overflow_luck", None),
])
def test_turn_key(prev: str, nxt: str, key: str | None) -> None:
    assert turn_key(prev, nxt) == key


def test_other_to_good_turn_carries_entering_lines_once() -> None:
    lines = daewoon_turn_lines(_chart(), 2026, 2036)
    assert lines and lines[0].startswith("[교운 방향")
    turn = next(x for x in lines if x.startswith("- 2027년 무렵 교운"))
    assert "지금보다 맞는 흐름으로 넘어가는 교운기" in turn and "교운기 핵심" in turn
    assert sum(x.startswith("  · 들어서는 초입의 모습:") for x in lines) == 1
    assert sum(x.startswith("  · 이 무렵의 움직임:") for x in lines) == 1
    assert sum(x.startswith("  · 제안하는 쪽:") for x in lines) == 1
    head = next(x for x in lines if x.startswith("※ 맞는 흐름으로 들어서는 교운"))
    assert "2027년" in head and "관계를 끊으라는 뜻으로 쓰지 말 것" in head
    scene = next(x for x in lines if "들어서는 초입의 모습" in x)
    assert "뜻대로 되지 않는 모습으로 먼저" in scene
    assert "그 일 자체가 좋은 일이라는 뜻이 아니라" in scene


def test_bad_to_good_keeps_signs_and_adds_entering_lines() -> None:
    lines = daewoon_turn_lines(_chart("1966-01-12", "10:00", "male"), 2026, 2030)
    idx = next(i for i, x in enumerate(lines) if "맞지 않는 흐름에서 맞는" in x)
    assert lines[idx + 1].startswith("  · 넘어갈 무렵의 징조:")
    assert any(x.startswith("  · 들어서는 초입의 모습:") for x in lines)


def test_good_to_bad_turn_has_no_entering_lines() -> None:
    """반례 — 맞지 않는 쪽으로 가는 교운에는 초입 모습·움직임 줄을 붙이지 않는다."""
    lines = daewoon_turn_lines(_chart("1977-09-12", "10:00", "male"), 2026, 2030)
    assert lines and any("맞는 흐름에서 맞지 않는" in x for x in lines)
    assert not any("들어서는 초입" in x or "제안하는 쪽" in x for x in lines)


# ── 현재 대운 표기와 교운일 ──────────────────────────────────────────────────


def test_jiao_transition_note_both_directions() -> None:
    assert "넘어오는 중" in jiao_transition_note("현재", "2027-04-12", _T)
    assert "넘어가는 중" in jiao_transition_note("예정", "2026-10-01", _T)
    # 반례 — 어긋나지 않으면 덧붙이지 않는다.
    assert jiao_transition_note("현재", "2026-04-12", _T) == ""
    assert jiao_transition_note("예정", "2036-04-12", _T) == ""
    assert jiao_transition_note("지남", "2016-04-12", _T) == ""
    assert jiao_transition_note("현재", "", _T) == ""


def test_position_lines_use_exact_jiao_date() -> None:
    lines = daewoon_position_lines(_chart(), _T)
    assert lines[0].startswith("[지금 대운 위치")
    assert "지금 대운 辛巳" in lines[1] and "강한 용신운" in lines[1]
    assert "정확한 교운일 2027-04-12 전 — 앞 대운에서 넘어오는 중" in lines[1]
    assert "넘어오는 교운일 2027-04-12(약 4개월 뒤)" in lines[2]
    assert "다음 대운 庚辰" in lines[3]
    # 교운일이 지난 뒤에는 '넘어온 … 전'으로 적는다.
    later = daewoon_position_lines(_chart(), date(2028, 4, 12))
    assert "넘어온 교운일 2027-04-12(약 12개월 전)" in later[2]
    assert "넘어오는 중" not in later[1]


# ── 전환이 드러나기 쉬운 해 ──────────────────────────────────────────────────


def _sig(year: int, key: str, strength: float, ganji: str = "丁未") -> YearSignal:
    return YearSignal(year=year, ganji=ganji, event_key=key, event_label=key, strength=strength)


def test_shift_year_picks_strongest_transitional_year_near_jiao() -> None:
    chart = _chart()  # 교운일 2027-04-12, 2037-04-12
    signals = [
        _sig(2025, "career_change", 120.0),
        _sig(2027, "relocation", 180.0),
        _sig(2029, "career_change", 150.0),
        _sig(2028, "health_caution", 999.0),  # 전환성 사건이 아니라 쓰지 않는다
        _sig(2031, "career_change", 500.0),  # 2027 교운의 가중이 닿지 않는 해
    ]
    lines = shift_year_lines(chart, 2026, 2030, signals)
    assert lines[0].startswith("[전환이 드러나기 쉬운 해")
    assert len(lines) == 2
    assert "2027년 무렵 교운(壬午 → 辛巳)" in lines[1]
    assert "2027년(丁未, relocation)" in lines[1]
    assert "다른 해에 드러날 수도 있다" in lines[1]


def test_shift_year_tie_prefers_year_closer_to_jiao() -> None:
    lines = shift_year_lines(_chart(), 2026, 2030, [
        _sig(2025, "career_change", 100.0), _sig(2028, "career_change", 100.0),
    ])
    assert "2028년(" in lines[1]


def test_shift_year_empty_cases() -> None:
    chart = _chart()
    one = [_sig(2027, "career_change", 100.0)]
    # 신호가 없으면 줄을 만들지 않는다(없다고 적지도 않는다).
    assert shift_year_lines(chart, 2026, 2030, []) == []
    assert shift_year_lines(chart, 2026, 2030, [_sig(2027, "health_caution", 100.0)]) == []
    # 간지가 없는 해는 쓰지 않는다.
    assert shift_year_lines(chart, 2026, 2030, [_sig(2027, "career_change", 9.0, "")]) == []
    # 평생·단계 창처럼 긴 창에는 싣지 않는다.
    assert shift_year_lines(chart, 2026, 2026 + SHIFT_YEAR_MAX_WINDOW_YEARS, one) == []
    # 교운 앞뒤 2년 안에 닿지 않는 창.
    assert shift_year_lines(chart, 2031, 2033, [_sig(2032, "career_change", 9.0)]) == []


# ── 라우팅 ───────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("q", "scope", "when", "hard", "shift"), [
    ("좋은 대운이라는데 왜 이렇게 힘들까요?", TimeScope.DAEWOON_UNIT, False, True, False),
    ("지금 좋은 대운인데 왜 일이 안 풀리죠", TimeScope.DAEWOON_UNIT, False, True, False),
    ("용신운이라는데 회사에서 밀려났어요. 왜 그런 거죠?", TimeScope.TIMELESS, False, True, False),
    ("희신운이라고 들었는데 사업이 막혀요", TimeScope.TIMELESS, False, True, False),
    ("요즘 친했던 사람들과 멀어지는데 운이 바뀌는 건가요?",
     TimeScope.DAEWOON_UNIT, False, False, True),
    ("나쁜 일이 계속 생기는데 운이 좋아지려는 신호인가요?",
     TimeScope.DAEWOON_UNIT, False, False, True),
    ("운이 좋아지는 시기에 뭘 해야 하나요?", TimeScope.DAEWOON_UNIT, False, False, True),
    ("운이 바뀔 때 뭘 준비해야 하나요?", TimeScope.DAEWOON_UNIT, False, False, True),
    # 종전 동작 유지 — 대운 시기 질문.
    ("좋은 대운 언제 와?", TimeScope.LIFE_STAGE, True, False, False),
    ("제 인생에 좋은 대운은 언제 와요?", TimeScope.LIFE_STAGE, True, False, False),
    ("선생님 저는 언제쯤 대운이 들어오나요?", TimeScope.LIFE_STAGE, True, False, False),
])
def test_routing(q: str, scope: TimeScope, when: bool, hard: bool, shift: bool) -> None:
    _tr, sc = parse_time(q, _T, birth_year=1973)
    assert sc is scope
    assert is_daewoon_when_question(q) is when
    assert is_good_luck_hard_question(q) is hard
    assert is_luck_shift_question(q) is shift


@pytest.mark.parametrize("q", [
    "운이 언제 좋아질까요?",  # '언제' = 시기 질문
    "운이 좋아지려면 뭘 해야 하나요?",  # 개운 질문
    "재물운이 좋아지는 신호인가요?",  # 한글 뒤의 '운'(분야 운)
    "행운이 바뀌는 건가요",
    "역마대운이 들어오는 시기에 뭘 준비해야 하나요",
    "운이 좋은 날에 계약하면 안 되나요?",  # 택일
    "운이 좋아서 합격한 걸까요?",
    "올해 운세 어때?",
])
def test_routing_counterexamples(q: str) -> None:
    """반례 — 새 두 꼴에 걸리지 않고, 시점 없는 대운 단위로 바뀌지도 않는다."""
    assert not is_luck_shift_question(q)
    assert not is_good_luck_hard_question(q)
    assert parse_time(q, _T, birth_year=1973)[1] is not TimeScope.DAEWOON_UNIT


def test_explicit_time_still_wins_over_luck_shift() -> None:
    tr, sc = parse_time("내년에 운이 바뀌는 건가요?", _T, birth_year=1973)
    assert sc is TimeScope.MID_TERM and tr is not None and tr.start == "2027"
    tr, sc = parse_time("올해 운이 좋다는데 왜 힘들죠?", _T, birth_year=1973)
    assert sc is TimeScope.MID_TERM and tr is not None and tr.start == "2026"


# ── 지시문 ───────────────────────────────────────────────────────────────────


def test_directive_sentences() -> None:
    d = DAEWOON_SHIFT_READING_DIRECTIVE
    assert "대운수 나이가 되는 해에 삶이 딱 맞춰 바뀐다고 쓰지 말 것" in d
    assert "'운이 좋아질 신호'라고 쓰지 말 것" in d and "'잘된 일'로 포장하지 말고" in d
    assert "실제로 맞는 대운인지부터" in GOOD_LUCK_HARD_DIRECTIVE
    assert "본인이 원해서 한 일이라고 하지 말 것" in GOOD_LUCK_HARD_DIRECTIVE
    assert "'좋아질 신호'라고 답하지 않는다" in LUCK_SHIFT_QUESTION_DIRECTIVE
    s = DAEWOON_TRANSITION_SIGNALS_DIRECTIVE
    assert "알게 된 지 얼마 안 된 사람과 보내는 시간이 늘어남" in s
    assert "예전엔 편하게 듣던 말이 거슬리기 시작함" in s


# ── 채팅 dry-run ─────────────────────────────────────────────────────────────


def _preview(q: str, birth: BirthInput | None = None) -> tuple[str, str]:
    r = chat_service.chat(birth or _birth(), q, _T, dry_run=True)
    return r.status, r.prompt_preview or ""


def test_chat_good_luck_hard_question() -> None:
    status, p = _preview("좋은 대운이라는데 왜 이렇게 힘들까요?")
    assert status == "dry_run"
    assert "[대운 시기 질문" not in p  # 종전 결함: 대운이 언제 오는지 묻는 질문으로 분류
    assert "[지금 대운 위치" in p and "[맞는 운이라는데 힘들다는 질문]" in p
    assert "[대운이 바뀌는 때 읽는 법]" in p
    assert "· 들어서는 초입의 모습:" in p
    assert p.count("[교운 방향 —") == 1  # 구조 블록에 실렸으면 말미에 다시 싣지 않는다


def test_chat_good_luck_hard_without_daewoon_word_gets_position_block() -> None:
    """대운이라는 낱말·시점이 없는 직업 질문에도 지금 대운 위치와 교운 방향을 싣는다."""
    status, p = _preview("용신운이라는데 회사에서 밀려났어요. 왜 그런 거죠?")
    assert status == "dry_run"
    assert "[지금 대운 위치" in p and "[맞는 운이라는데 힘들다는 질문]" in p
    assert p.count("[교운 방향 —") == 1


@pytest.mark.parametrize("q", [
    "나쁜 일이 계속 생기는데 운이 좋아지려는 신호인가요?",
    "운이 좋아지는 시기에 뭘 해야 하나요?",
    "요즘 친했던 사람들과 멀어지는데 운이 바뀌는 건가요?",
])
def test_chat_luck_shift_question_not_rejected(q: str) -> None:
    status, p = _preview(q)
    assert status == "dry_run"  # 종전: 앞의 둘은 범위 좁힘 안내로 반려
    assert "[운이 바뀌는지 묻는 질문]" in p and "[지금 대운 위치" in p
    assert "[회고 모드" not in p  # 종전: '친했던' 때문에 회고로 뒤집힘


def test_chat_current_daewoon_window_shows_entered_turn_and_note() -> None:
    status, p = _preview("지금 대운은 어때요?")
    assert status == "dry_run"
    assert "구간 첫머리가 대운 교운기(2027년 무렵 교운)의 앞뒤 1년 안" in p
    assert "← 현재 대운(오늘 포함, 엔진 판정) · 정확한 교운일 2027-04-12 전" in p
    assert "[전환이 드러나기 쉬운 해" in p
    assert "[맞는 운이라는데" not in p and "[운이 바뀌는지" not in p


@pytest.mark.parametrize("q", ["올해 이직운 어때요?", "내년에 운이 바뀌는 건가요?"])
def test_chat_unrelated_questions_carry_no_shift_directives(q: str) -> None:
    """반례 — 시점이 있는 질문에는 새 질문 지시문·위치 블록이 붙지 않는다."""
    _status, p = _preview(q)
    assert "[맞는 운이라는데" not in p and "[운이 바뀌는지" not in p
    assert "[지금 대운 위치" not in p


def test_luck_shift_question_is_not_retro() -> None:
    q = "요즘 친했던 사람들과 멀어지는데 운이 바뀌는 건가요?"
    intent = chat_service.chat(_birth(), q, _T, dry_run=True).intents[0]
    assert chat_service._question_time_direction_reason(q, intent, None, _T) == (
        False, "luck_shift",
    )
