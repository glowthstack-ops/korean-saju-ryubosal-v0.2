"""과거 확인(검증) 질문 대응 (2026-12-07 데굴님 승인).

배경: 사용자는 이미 지난 일을 맞히는지로 서비스를 시험한다("내 과거를 맞춰봐"·"3년 전에 이사했는데
사주에 나와?"·"내가 결혼했는지 맞춰봐"). 탐침 31문장에서 나온 결함:
- '맞춰봐'·'과거에 있었던 큰 일'이 과거 질문으로 읽히지 않아 총운·미래 후보가 실렸다.
- 'N년 전'·'2010년대'·출생 이전 세기 연도(1998년)가 시점으로 잡히지 않았다.
- 시점 없는 과거 확인 질문에 출생~100세 전 구간(미래 포함)이 실렸다.
- '~한 해가 있는데 언제일까'가 미래 질문으로 읽혀 앞으로의 해가 후보로 실렸다.
- 혼인 여부·직업 이름·자녀 수 같은 사실 맞히기에 볼 수 있는 것/없는 것을 가르는 틀이 없었다.
- 가족의 사망 시점 질문이 시기 탐색으로 흘러갔다(절대원칙 3 예외: 수명·생사).

성공 조건
- 검증 문형은 Q5(사건 설명)로, 시점은 말한 기간 그대로(N년 전·십년대·19xx년).
- 시점 없는 과거 확인 질문은 성년~작년 구간만 훑고, 강한 해 두세 개만 짚으라는 틀이 붙는다.
- 사실 맞히기는 '사주로 정해지지 않는다'를 먼저 말하는 틀, 가족·타인 사망 시점은 정책 응답.
- 반례: 지난 일을 배경으로 깔고 앞일을 묻는 질문, 일정 '맞춰줘', 생년 표기, 사별 뒤 안정 시기는
  종전대로.

테스트 명식은 가상 생년월일이다.
"""

from __future__ import annotations

import re
from datetime import date

import pytest

from saju_api.services import chat_service
from saju_engines.query_parser import (
    is_death_timing_question,
    is_fact_guess_question,
    parse_message,
)
from saju_engines.time_parser import (
    asks_about_past,
    is_open_past_scope,
    past_verification_kind,
)
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import Domain, QueryType

_TODAY = date(2026, 12, 7)
_BIRTH_YEAR = 1990
_BIRTH = BirthInput(
    birth_date=date(_BIRTH_YEAR, 3, 10), birth_time="10:00:00", birth_place_name="서울",
    gender="female",
)

_SCAN_FRAME = "[응답 형식 — 과거 확인 질문] 사용자는 이미 지난 일을"
_FIXED_FRAME = "[응답 형식 — 과거 확인 질문] 사용자는 질문한 기간에 있었던 일을"
_FACT_FRAME = "[사실 맞히기 질문]"


def _intent(text: str):
    """parse_message 의 첫 intent."""
    return parse_message(text, _TODAY).intents[0]


def _window(text: str) -> tuple[str | None, str | None] | None:
    """첫 intent 의 시점 창 (start, end)."""
    tr = _intent(text).time_range
    return None if tr is None else (tr.start, tr.end)


def _dry(question: str):
    """dry-run 응답(LLM 미호출)."""
    return chat_service.chat(_BIRTH, question, today=_TODAY, dry_run=True, owner_id="t")


def _preview(question: str) -> str:
    """dry-run 프롬프트에서 질문 줄을 뺀 본문 — 질문 문장 속 낱말이 표지로 잡히지 않게 한다."""
    res = _dry(question)
    assert res.status == "dry_run", (question, res.status, res.answer)
    return (res.prompt_preview or "").replace(f"[질문] {question}", "")


def _candidate_years(preview: str) -> list[int]:
    """프롬프트에 실린 연 단위 후보 줄('사건명 @ 2022 …')의 연도."""
    return [int(m.group(1)) for m in re.finditer(r"(?m)^\S.* @ (\d{4})(?!-)", preview)]


# ── 문형 판정 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("내 과거를 맞춰봐", "guess"),
        ("내가 언제 결혼했는지 맞춰봐", "guess"),
        ("작년에 나한테 무슨 일이 있었는지 맞춰볼래?", "guess"),
        ("3년 전에 이사했는데 그게 사주에 나와?", "shown"),
        ("2022년에 회사 그만뒀는데 사주에 그런 게 보여?", "shown"),
        ("과거에 있었던 큰 일들 말해줘", "open"),
        ("지금까지 살면서 큰 사건이 있었던 해를 짚어줘", "open"),
    ],
)
def test_verification_kind(text: str, kind: str) -> None:
    assert past_verification_kind(text) == kind


@pytest.mark.parametrize(
    "text",
    [
        "이사 날짜를 내 일정에 맞춰줘",          # 일정 맞춤 — 맞히기가 아니다
        "결혼 날짜를 맞춰서 잡아줘",
        "내 직업이 나한테 맞는지 봐줘",          # 적성 — '맞는지'
        "3년 전에 시작한 사업이 앞으로 잘될까?",  # 지난 일은 배경, 묻는 것은 앞일
        "내년에 이직할 수 있을까?",
        "평생 운의 흐름 알려줘",
    ],
)
def test_non_verification_questions_are_not_marked(text: str) -> None:
    assert past_verification_kind(text) is None
    assert not is_open_past_scope(text)
    assert not asks_about_past(text)


def test_verification_questions_route_to_event_explanation() -> None:
    for q in (
        "내 과거를 맞춰봐", "과거에 있었던 큰 일들 말해줘", "5년 전에 무슨 일이 있었는지 맞춰봐",
    ):
        assert _intent(q).query_type == QueryType.EVENT_EXPLANATION, q
    # 사건 낱말이 있으면 영역이 붙는다 — 후보 선별의 기준이 된다.
    assert _intent("내가 언제 결혼했는지 맞춰봐").domain == Domain.RELATIONSHIP
    assert _intent("내가 큰 수술을 받은 적이 있는데 몇 년도인지 맞춰봐").domain == Domain.HEALTH
    # 반례 — 일정 맞춤·앞일 질문은 종전 유형 그대로.
    assert _intent("이사 날짜를 내 일정에 맞춰줘").query_type == QueryType.DATE_RECOMMENDATION
    assert _intent("3년 전에 시작한 사업이 앞으로 잘될까?").query_type == QueryType.DOMAIN_ANALYSIS


# ── 시점: N년 전 · 십년대 · 지난 세기 연도 ──────────────────────────────────


@pytest.mark.parametrize(
    ("text", "window"),
    [
        ("3년 전에 이사했는데 그게 사주에 나와?", ("2023", "2023")),
        ("5년 전에 무슨 일이 있었는지 맞춰봐", ("2021", "2021")),
        ("10년 전에 무슨 일이 있었어?", ("2016", "2016")),
        ("내가 2010년대에 결혼했는데 몇 년도인지 맞춰봐", ("2010", "2019")),
        ("1998년에 무슨 일이 있었는지 맞춰봐", ("1998", "1998")),
        ("2019년에 안 좋은 일이 있었는데 뭔지 맞춰봐", ("2019", "2019")),
        ("작년에 나한테 무슨 일이 있었는지 맞춰볼래?", ("2025", "2025")),
    ],
)
def test_explicit_past_period_is_kept(text: str, window: tuple[str, str]) -> None:
    assert _window(text) == window


def test_yearless_verification_is_open_past() -> None:
    for q in ("내 과거를 맞춰봐", "내가 언제 결혼했는지 맞춰봐", "과거에 있었던 큰 일들 말해줘"):
        tr = _intent(q).time_range
        assert tr is not None and tr.type == "open_when" and tr.start is None, q


def test_past_period_counterexamples() -> None:
    # 'N년 전에 시작한 … 앞으로' — 지난 해가 아니라 지금부터의 흐름.
    tr = _intent("3년 전에 시작한 사업이 앞으로 잘될까?").time_range
    assert tr is not None and tr.start == "2026-12-07"
    # 'N년 전부터' — 기간의 시작이지 물어보는 해가 아니다.
    assert _intent("3년 전부터 준비한 시험 붙을까?").time_range is None
    # 생년 표기는 물어보는 해가 아니다.
    assert _window("1980년 11월 22일생인데 올해 운세 알려줘") == ("2026", "2026")
    # 앞일 질문.
    assert _window("내년에 이직할 수 있을까?") == ("2027", "2027")


# ── 사실 맞히기 · 사망 시점 ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    ["내가 결혼했는지 안 했는지 맞춰봐", "내 직업이 뭔지 맞춰봐", "자식이 몇 명인지 맞춰봐",
     "이혼한 적 있는지 맞춰봐"],
)
def test_fact_guess_questions(text: str) -> None:
    assert is_fact_guess_question(text)


@pytest.mark.parametrize(
    "text",
    ["내가 언제 결혼했는지 맞춰봐",                 # 시기를 묻는다 — 시기는 볼 수 있다
     "내가 2010년대에 결혼했는데 몇 년도인지 맞춰봐",
     "내 과거를 맞춰봐",
     "내 직업이 나한테 맞는지 봐줘",
     "결혼 날짜를 맞춰서 잡아줘"],
)
def test_fact_guess_counterexamples(text: str) -> None:
    assert not is_fact_guess_question(text)


@pytest.mark.parametrize(
    "text",
    ["부모님이 언제 돌아가셨는지 맞춰봐", "아버지가 언제 돌아가실까?", "남편이 언제 죽을까?"],
)
def test_death_timing_questions(text: str) -> None:
    assert is_death_timing_question(text)


@pytest.mark.parametrize(
    "text",
    ["아버지 돌아가신 뒤로 언제쯤 안정될까?",              # 사별 뒤 본인의 흐름
     "할머니 돌아가신 해에 나는 왜 그렇게 힘들었을까?",
     "내 수명은 몇 살까지야?",                       # 본인 건강 경로(2026-07-23 결정) — 범위 밖
     "내가 언제 결혼했는지 맞춰봐"],
)
def test_death_timing_counterexamples(text: str) -> None:
    assert not is_death_timing_question(text)


def test_death_timing_gets_policy_answer_without_candidates() -> None:
    for q in ("부모님이 언제 돌아가셨는지 맞춰봐", "아버지가 언제 돌아가실까?"):
        res = _dry(q)
        assert res.status == "policy", (q, res.status)
        assert res.answer == chat_service._POLICY_ANSWERS["death_timing"]
    # 정책 문구 자체가 시점을 말하지 않고, 끝을 질문으로 맺지 않는다.
    answer = chat_service._POLICY_ANSWERS["death_timing"]
    assert "풀이하지 않아요" in answer and not answer.rstrip().endswith("?")
    # 반례 — 사별 뒤 본인의 흐름은 정상 풀이.
    assert _dry("아버지 돌아가신 뒤로 언제쯤 안정될까?").status == "dry_run"


# ── 지난 구간 스캔 창 ────────────────────────────────────────────────────────


def test_past_scan_window() -> None:
    # 성년(만 19세가 되는 해)부터 작년까지.
    assert chat_service._past_scan_window(1990, 2026) == (2009, 2025)
    assert chat_service._past_scan_window(1980, 2026) == (1999, 2025)
    # 성년 뒤 지난 해가 5년이 안 되면 최근 10년(출생 이후).
    assert chat_service._past_scan_window(2005, 2026) == (2016, 2025)
    assert chat_service._past_scan_window(2020, 2026) == (2020, 2025)
    # 올해 태어난 명식 — 창이 뒤집히지 않는다.
    lo, hi = chat_service._past_scan_window(2026, 2026)
    assert lo <= hi


def test_past_experience_clause() -> None:
    has = chat_service._has_past_experience_clause
    assert has("내가 돈을 크게 잃은 해가 있는데 언제일까")
    assert has("내가 큰 수술을 받은 적이 있는데 몇 년도인지 맞춰봐")
    assert has("많이 힘들었던 시기가 있었는데 그게 언제였을까")
    # 반례 — 현재 습관·상태 서술은 지난 경험이 아니다.
    assert not has("가끔 우울한 때가 있는데 언제 나아질까")
    assert not has("모아 둔 돈이 있는데 언제 집을 살까")
    assert not has("만나는 사람이 있는데 언제 결혼할까")


# ── dry-run: 시점 없는 과거 확인 → 지난 구간 스캔 ───────────────────────────


@pytest.mark.parametrize(
    "question",
    ["내 과거를 맞춰봐", "과거에 있었던 큰 일들 말해줘", "내가 언제 결혼했는지 맞춰봐",
     "내가 돈을 크게 잃은 해가 있는데 언제일까"],
)
def test_yearless_verification_scans_only_past_years(question: str) -> None:
    pv = _preview(question)
    assert _SCAN_FRAME in pv and _FIXED_FRAME not in pv
    lo, hi = chat_service._past_scan_window(_BIRTH_YEAR, _TODAY.year)
    assert f"대상 구간은 {lo}–{hi}년" in pv
    years = _candidate_years(pv)
    assert years, "지난 구간 후보가 한 건도 실리지 않았다"
    # 올해·앞으로의 해, 성년 전의 해는 후보로 실리지 않는다(종전: 2028·2032년 등 미래 후보).
    assert all(lo <= y <= hi for y in years), years
    # 연도당 상한(Past Validation 규칙) — 질문 영역/그 밖 두 묶음이라 한 해 최대 4건.
    cap = 2 * chat_service.PAST_VERIFY_PER_YEAR_MAX
    assert max(years.count(y) for y in set(years)) <= cap


def test_health_question_keeps_health_candidates() -> None:
    """건강 질문에서 다른 영역 후보가 연도당 상한을 먼저 채워 건강 후보가 빠지던 결함."""
    pv = _preview("내가 큰 수술을 받은 적이 있는데 몇 년도인지 맞춰봐")
    assert _SCAN_FRAME in pv
    lo, hi = chat_service._past_scan_window(_BIRTH_YEAR, _TODAY.year)
    health = [int(m.group(1)) for m in re.finditer(r"(?m)^건강[^\n@]* @ (\d{4})(?!-)", pv)]
    assert health and all(lo <= y <= hi for y in health), health


# ── dry-run: 시점 있는 과거 확인 → 그 기간 틀 ──────────────────────────────


@pytest.mark.parametrize(
    ("question", "year"),
    [("2019년에 안 좋은 일이 있었는데 뭔지 맞춰봐", "2019"),
     ("3년 전에 이사했는데 그게 사주에 나와?", "2023"),
     ("5년 전에 무슨 일이 있었는지 맞춰봐", "2021")],
)
def test_fixed_period_verification_frame(question: str, year: str) -> None:
    pv = _preview(question)
    assert _FIXED_FRAME in pv and _SCAN_FRAME not in pv
    assert year in pv
    # 과거 확인 틀은 답 끝을 질문으로 맺게 하지 않는다(답 마무리 계약).
    assert "평서문 한 문장으로 담아라(질문으로 만들지 않는다)" in pv


# ── dry-run: 사실 맞히기 틀 ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "question",
    ["내가 결혼했는지 안 했는지 맞춰봐", "내 직업이 뭔지 맞춰봐", "자식이 몇 명인지 맞춰봐"],
)
def test_fact_guess_frame_attached(question: str) -> None:
    assert _FACT_FRAME in _preview(question)


# ── dry-run 반례: 종전 경로 유지 ────────────────────────────────────────────


@pytest.mark.parametrize(
    "question",
    ["3년 전에 시작한 사업이 앞으로 잘될까?", "이사 날짜를 내 일정에 맞춰줘",
     "평생 운의 흐름 알려줘", "내년에 이직할 수 있을까?", "내가 언제 결혼할까?"],
)
def test_non_verification_questions_get_no_new_frames(question: str) -> None:
    res = _dry(question)
    body = (res.prompt_preview or "").replace(f"[질문] {question}", "")
    for frame in (_SCAN_FRAME, _FIXED_FRAME, _FACT_FRAME):
        assert frame not in body, (question, frame)


def test_lifetime_overview_still_covers_future_years() -> None:
    """'평생 운' 총운형 스캔은 지난 구간으로 잘리지 않는다."""
    years = _candidate_years(_preview("평생 운의 흐름 알려줘"))
    assert years and max(years) > _TODAY.year, years
