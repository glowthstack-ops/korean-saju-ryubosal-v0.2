"""강한 주의 시기 근거 병기 + 코드(F-n) 뜻·근거 질문 라우팅 (2026-10-10 데굴님 승인).

2026-12-07 데굴님 지시(직접 표기): 새 답에는 '코드 F-n' 문장이 나가지 않고 사건 종류를 직접 말하는
주의형 문장이 나간다. 예전 답의 코드를 묻는 질문에는 지시문이 코드 풀이를 싣는다.

실로그(데굴 1980-11-22 09:40 서울 구로구): '2031년에 F-2 코드의 위험이 있다고 알려준 근거를 알고
싶어'가 총운(Q1/general)으로 라우팅되고, 코드 줄에 근거가 없어 LLM 이 巳亥충·亥亥형·원진·공망을
근거처럼 끌어왔다. 실제 근거는 취약 장기(심·혈관 火) 재공격(세운 亥·대운 壬 水) + 대운·세운 중첩,
본인 p93 이상.
"""

from __future__ import annotations

from datetime import date

import saju_api.services.chat_service as cs
from saju_api.services.manse_service import calculate
from saju_engines.event_scoring import favorability_map
from saju_engines.health_vulnerability import (
    analyze_health_vulnerability,
    health_percentile_thresholds,
    health_window_evidence,
    lifetime_health_scores,
    percentile_top_label,
    severe_code_legend,
    severe_event_code,
    severe_event_sentence,
)
from saju_engines.query_parser import SEVERE_CODE_QUESTION_RE, parse_message
from saju_engines.structural_context import health_lines
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import Domain, QueryType

_TODAY = date(2026, 10, 10)
_Q = "2031년에 F-2 코드의 위험이 있다고 알려준 근거를 알고 싶어"
_BIRTH = BirthInput(
    calendar_type="solar", birth_date="1980-11-22", birth_time="09:40",
    birth_place_name="서울 구로구", latitude=37.4944, longitude=126.8563, timezone="Asia/Seoul",
    gender="male", reference_date="2026-10-10",
)


def _degul():
    return calculate(_BIRTH)


def test_regex_matches_code_mentions_only() -> None:
    assert SEVERE_CODE_QUESTION_RE.search("코드 F-2 근거")
    assert SEVERE_CODE_QUESTION_RE.search("f-1 이 뭐야")
    assert not SEVERE_CODE_QUESTION_RE.search("2031년 건강운 어때")
    assert not SEVERE_CODE_QUESTION_RE.search("F1 경기")
    # 조사가 바로 붙은 꼴(2026-12-07) — 예전 답의 코드를 본 사용자가 실제로 묻는 형태.
    assert SEVERE_CODE_QUESTION_RE.search("F-2가 무슨 뜻이야?")
    assert SEVERE_CODE_QUESTION_RE.search("코드 F-1이 뭐야?")
    # 반례 — 두 자리 숫자·체류 자격 표기는 코드 질문이 아니다.
    assert not SEVERE_CODE_QUESTION_RE.search("F-16 전투기")
    assert not SEVERE_CODE_QUESTION_RE.search("F-4 비자 언제 나올까")
    assert not SEVERE_CODE_QUESTION_RE.search("F-2비자 받을 수 있을까")


def test_yearless_code_meaning_question_gets_legend_not_too_broad() -> None:
    """'F-2가 뭐야'처럼 연도 없이 뜻만 물어도 범위 안내로 빠지지 않고 코드 풀이가 실린다."""
    for q in ("코드 F-1이 뭐야?", "F-2가 무슨 뜻이야?"):
        res = cs.chat(_BIRTH, q, _TODAY, dry_run=True, owner_id="t")
        assert res.status == "dry_run", (q, res.answer)
        pv = res.prompt_preview or ""
        assert "[강한 주의 시기 근거 질문]" in pv and "코드 F-2 = 크게 다치는 사고·부상" in pv


def test_code_question_routes_to_health_domain_analysis() -> None:
    it = parse_message(_Q, _TODAY).intents[0]
    assert it.query_type is QueryType.DOMAIN_ANALYSIS
    assert it.domain is Domain.HEALTH and it.domains == []
    assert it.time_range is not None and it.time_range.start == "2031"


def test_evidence_names_luck_chars_and_organ() -> None:
    r = _degul()
    hv = analyze_health_vulnerability(r, favorability_map(r))
    life = lifetime_health_scores(r, hv)
    th = health_percentile_thresholds(life)
    w = life[2031]
    assert severe_event_code(w, th) == "F-2"
    ev = health_window_evidence(w, r, hv, th)
    joined = " / ".join(ev)
    assert "심·혈관 계열(火)" in joined
    assert "세운 亥(水)" in joined and "대운 壬(水)" in joined
    assert "대운 壬辰이 같은 근거로 겹침" in joined
    assert percentile_top_label(w.score, th) == "상위 7%"
    assert "상위 7%" in joined
    # 근거 줄은 글자·오행 관계만 — 사건 종류 어휘는 문장(severe_event_sentence) 쪽에만 있다.
    for banned in ("사고", "질병", "사망", "부상"):
        assert banned not in joined


def test_health_lines_warning_row_states_event_kind_with_evidence() -> None:
    r = _degul()
    hv = analyze_health_vulnerability(r, favorability_map(r))
    lines = health_lines(r, hv, 2026)
    row = next(ln for ln in lines if ln.startswith("- 2031년") and "[근거:" in ln)
    # 사건 종류를 직접 말하고 주의형으로 맺는다 — 코드 표기는 나가지 않는다.
    assert "크게 다치는 사고·부상이 생길 수 있는 해입니다" in row
    assert "크게 주의할 필요가 있습니다" in row
    assert "코드 F-" not in row and "F-2" not in row
    assert "재공격" in row
    guard = next(ln for ln in lines if ln.startswith("[강한 주의 시기"))
    assert "[근거]" in guard and "끌어오지 말 것" in guard
    assert "그대로 한 번" in guard and "확정하지 말 것" in guard
    assert not any(ln.startswith("[관리자 코드 표기") for ln in lines)


def test_legend_explains_old_codes_without_life_death_words() -> None:
    legend = severe_code_legend()
    assert legend == [
        "코드 F-1 = 몸 안에서 생기는 큰 건강 문제(수술·입원이 필요한 수준)",
        "코드 F-2 = 크게 다치는 사고·부상",
    ]
    # 관리자 메모(admin_meaning)의 어휘는 사용자 문장·풀이로 새지 않는다.
    for code in ("F-1", "F-2"):
        text = severe_event_sentence(code) + " ".join(legend)
        for banned in ("사망", "죽", "생명", "급변", "수명", "자해"):
            assert banned not in text
    # 문장 없는 코드(F-3)·모르는 코드는 일반 주의 문장으로 — 뜻을 지어내지 않는다.
    assert severe_event_sentence("F-3") == "건강과 안전에 크게 주의할 필요가 있는 해입니다."
    assert severe_event_sentence("F-9", {}) == "건강과 안전에 크게 주의할 필요가 있는 해입니다."


def test_dry_run_prompt_has_warning_row_and_directive_not_yearly_overview() -> None:
    res = cs.chat(_BIRTH, _Q, _TODAY, dry_run=True, owner_id="t")
    assert res.status == "dry_run", res.answer
    pv = res.prompt_preview or ""
    assert "크게 다치는 사고·부상이 생길 수 있는 해입니다" in pv and "[근거:" in pv
    assert "코드 F-2에 해당하는 사건" not in pv
    # 예전 답의 코드를 묻는 질문이므로 지시문이 코드 풀이를 싣는다.
    assert "[강한 주의 시기 근거 질문]" in pv
    assert "코드 F-2 = 크게 다치는 사고·부상" in pv
    assert "한 해(특정 연)의 총운" not in pv


def test_plain_health_question_has_no_code_legend() -> None:
    """반례 — 코드를 묻지 않는 건강 질문에는 코드 풀이 지시문이 붙지 않는다(문장만 나간다)."""
    res = cs.chat(_BIRTH, "2031년 건강운 어때?", _TODAY, dry_run=True, owner_id="t")
    assert res.status == "dry_run", res.answer
    pv = res.prompt_preview or ""
    assert "크게 다치는 사고·부상이 생길 수 있는 해입니다" in pv
    assert "[강한 주의 시기 근거 질문]" not in pv and "코드 F-" not in pv
