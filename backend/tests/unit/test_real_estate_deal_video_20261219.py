"""부동산 매매운 영상 대조 — 거래 방향·배경 시점·같은 영역 후보·매매 결 층 검증 (2026-12-19).

데굴님이 제공한 영상 스크립트를 대조해 ① 부동산 거래 질문의 방향 칸(매도·매수·둘 다)과 '파는 게'
꼴 인식 ② '올해 집이 안 팔리는데 언제 팔릴까요?'의 배경 시점 제거 ③ 같은 영역 후보에서 직업 사건
제외 ④ 문서·계약 블록 연결 ⑤ 거래 방향·명의자 안내 지시문 ⑥ 인성 운을 바탕으로 본 [부동산 매매 결]
블록을 반영했다. ⑤·⑥은 서술 전용이다 — 점수·사건 후보 선별 불변, 성사·시세 확정 금지.
대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_REAL_ESTATE_DEAL_VIDEO.md.
"""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services import chat_service
from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config
from saju_engines import real_estate_deal_lens as R
from saju_engines.context_reducer import (
    family_extra_candidates,
    period_other_signal_lines,
    real_estate_unrelated_keys,
)
from saju_engines.dictionaries import (
    REAL_ESTATE_DEAL_LENS_IDS,
    RealEstateDealLensFile,
    _lint_real_estate_deal_lens,
    lint_dictionaries,
    validate_dictionaries,
)
from saju_engines.exam_caution_lens import with_particle
from saju_engines.query_parser import is_real_estate_trade, parse_message, real_estate_deal_side
from saju_engines.time_parser import parse_time_with_constraints, strip_background_negative_time
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.enums import Branch
from saju_shared_types.event_engine import EventCandidateV2

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
_BLOCK = "[부동산 매매 결 — 인성 운을 바탕으로 본 그 해·그 달"
_DIRECTIVE = "[부동산 거래 질문 — 답 형태]"
_TODAY = date(2026, 12, 19)

# 辛 일간(戊午·癸亥·辛巳·癸巳) — 대운 戊辰 2025–2035(정인), 인성·비겁 오행이 용·희신.
_SEAL_LUCK = BirthInput(
    birth_date=date(1978, 11, 15), birth_time=time(10, 30), birth_place_name="서울", gender="male",
)
# 乙 일간(庚申·壬午·乙丑·癸未) — 대운 丁丑 2025–2035(식신·편재), 2027~2030 세운에도 인성이 없다.
_NO_SEAL = BirthInput(
    birth_date=date(1980, 6, 21), birth_time=time(14, 30), birth_place_name="서울", gender="female",
)


def _text(lines: list[str]) -> str:
    return "\n".join(lines)


# ── ① 거래 방향 ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("question", "side"),
    [
        ("내년에 집 팔 수 있을까요?", "sell"),
        ("가게는 언제 넘기는 게 좋을까", "sell"),
        ("집을 파는 게 좋을까요?", "sell"),
        ("아파트는 언제쯤 살 수 있을까", "buy"),
        ("아파트 매수 언제가 좋을까요?", "buy"),
        ("부동산 매매운 어때요", "both"),
        ("집을 팔고 새 아파트를 사려는데", "both"),
        ("내년에 집을 사는 게 좋을까요 파는 게 좋을까요?", "both"),
        ("집에서 살 수 있을까", None),             # 거주
        ("집 앞에서 파는 떡볶이 맛있을까", None),  # 장사하는 '파는'
        ("땅을 파는 꿈을 꿨어요", None),           # 땅을 파다
        ("이직 언제 할까", None),
    ],
)
def test_real_estate_deal_side(question: str, side: str | None) -> None:
    assert real_estate_deal_side(question) == side
    assert is_real_estate_trade(question) is (side is not None)


def test_parser_fills_deal_side_only_for_real_estate_questions() -> None:
    sell = parse_message("내년에 집 팔 수 있을까요?", _TODAY).intents[0]
    assert sell.real_estate_deal == "sell"
    assert sell.event_key is not None and sell.event_key.value == "contract_document"
    move = parse_message("이사는 언제가 좋아요?", _TODAY).intents[0]
    assert move.real_estate_deal is None
    job = parse_message("내년에 이직할 수 있을까요?", _TODAY).intents[0]
    assert job.real_estate_deal is None


# ── ② 배경 절의 시점어 ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "question",
    [
        "올해 집이 안 팔리는데 언제 팔릴까요?",
        "올해 집이 안 팔려서 걱정인데 언제쯤 팔릴까요",
        "올해는 취업이 안되는데 언제 될까요",
        "올해 가게가 안 나가네요 언제 나갈까요",
    ],
)
def test_background_negative_clause_time_is_not_the_question_time(question: str) -> None:
    assert "올해" not in strip_background_negative_time(question)
    assert len(strip_background_negative_time(question)) == len(question)  # 자릿수 보존
    tr, _scope, _items = parse_time_with_constraints(question, _TODAY)
    assert tr is not None and tr.type == "open_when"


@pytest.mark.parametrize(
    ("question", "start"),
    [
        ("올해 안에 언제 팔릴까요?", "2026"),                 # '안'이 범위
        ("올해 안으로 집 언제 팔릴까", "2026"),
        ("올해 이직하려는데 언제가 좋을까요", "2026"),        # 부정 없음
        ("올해 직장이 안정되는데 언제 이직하면 좋을까", "2026"),  # '안정'은 부정이 아니다
        ("올해 집 팔 수 있을까요?", "2026"),                  # '언제' 없음
        ("올해 안 팔리면 내년 언제 팔릴까요", "2027"),        # 남은 시점이 질문 시점
    ],
)
def test_background_clause_guard_keeps_real_time_words(question: str, start: str) -> None:
    tr, _scope, _items = parse_time_with_constraints(question, _TODAY)
    assert tr is not None and tr.start == start


# ── ③ 같은 영역 후보 ─────────────────────────────────────────────────────────────


def _cand(event_key: str, period: str, score: int) -> EventCandidateV2:
    return EventCandidateV2.model_construct(
        event_key=event_key, period=period, score=score, raw_total=float(score),
        quality=None, signals=[],
    )


def test_career_events_leave_the_same_domain_list_for_real_estate_deals() -> None:
    scope = ["contract_document", "wealth_change"]
    cands = [
        _cand("career_change", "2027", 90), _cand("promotion", "2027", 88),
        _cand("windfall", "2027", 85),
    ]
    plain = {str(c.event_key) for c in family_extra_candidates(cands, scope, "2027", "2027")}
    assert {"career_change", "promotion", "windfall"} <= plain
    deal = {
        str(c.event_key)
        for c in family_extra_candidates(cands, scope, "2027", "2027", real_estate_deal=True)
    }
    assert deal == {"windfall"}
    assert "contract_document" not in real_estate_unrelated_keys()
    # 뺀 직업 사건은 '다른 영역' 줄로 간다(한 문장으로만 짚는 자리).
    other = _text(period_other_signal_lines(
        cands, scope, "2027", "2027", {}, real_estate_deal=True,
    ))
    assert "이직" in other
    assert period_other_signal_lines(cands, scope, "2027", "2027", {}) == []


# ── ⑥ 매매 결 판정 ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("luck", "natal", "kind"),
    [
        ("子", "午", "충"), ("申", "巳", "형"),  # 巳申은 육합이기도 하지만 형으로 낸다
        ("未", "午", "합"), ("午", "午", "형"), ("子", "子", None), ("寅", "卯", None),
        ("亥", "寅", "합"), ("子", "卯", "형"),
    ],
)
def test_branch_meet_kind(luck: str, natal: str, kind: str | None) -> None:
    assert R.branch_meet_kind(Branch(luck), Branch(natal)) == kind


def test_particle_follows_the_reading_of_the_branch() -> None:
    assert with_particle("申") == "申과"
    assert with_particle("午") == "午와"
    assert with_particle("丑") == "丑과"
    assert with_particle("亥") == "亥와"


def test_deal_years_on_seal_daewoon_chart() -> None:
    result = calculate(_SEAL_LUCK)
    got = {y.year: y for y in R.deal_years(result, range(2025, 2035))}
    assert 2025 not in got  # 대운 丁卯·세운 乙巳 — 바탕 없음
    y26 = got[2026]  # 대운 戊辰(정인) · 세운 丙午(정관/편관)
    assert (y26.daewoon, y26.daewoon_seal, y26.sewoon_seal) == ("戊辰", True, False)
    assert y26.unit.unit_ids == ("unit_officer",)
    assert y26.relations == ("연지 午와 형",)
    assert y26.relation_ids == ("palace_year",)  # 형 주의 줄은 월지·일지에서만
    y27 = got[2027]  # 세운 丁未(편관/편인) — 지지 쪽(인성)이 먼저
    assert y27.sewoon_seal and y27.unit.unit_ids == ("unit_seal", "unit_officer")
    y28 = got[2028]  # 세운 戊申 — 일지 巳와 형
    assert y28.unit.unit_ids == ("unit_peer_ok", "unit_seal")
    assert "palace_hyeong" in y28.relation_ids and "palace_day" in y28.relation_ids
    y31 = got[2031]  # 세운 辛亥(비견/상관) — 일지 巳와 충이지만 지지가 재성·인성이 아니다
    assert y31.unit.unit_ids == ("unit_hurt", "unit_peer_ok")
    assert not {"wealth_clash", "seal_clash"} & set(y31.relation_ids)
    assert all(not y.months for y in got.values())  # 해가 셋 이상이면 달 줄 없음


def test_clash_lines_follow_the_ten_god_of_the_year_branch() -> None:
    result = calculate(_NO_SEAL)
    got = {y.year: y for y in R.deal_years(result, range(2027, 2036))}
    assert not {2027, 2028, 2029, 2030} & set(got)  # 바탕 없는 해
    assert "seal_clash" in got[2032].relation_ids     # 壬子(정인/편인) — 월지 午와 충
    assert "wealth_clash" in got[2033].relation_ids   # 癸丑(편인/편재) — 시지 未와 충
    assert got[2033].daewoon_seal is False and got[2033].sewoon_seal is True


def test_block_lines_for_one_year_question() -> None:
    result = calculate(_SEAL_LUCK)
    body = _text(R.real_estate_deal_block(result, [2027]))
    assert body.startswith(_BLOCK)
    assert (
        "대운 戊辰 · 세운 2027 丁未: 천간 丁 = 편관 / 지지 未 = 편인 — "
        "바탕: 인성 대운 + 인성 세운 · 원국 연지 午와 합"
    ) in body
    assert "2027년 월운(천간/지지 십성): 2027-02 壬寅(상관/정재)" in body
    assert "2028-01 癸丑(식신/편인)" in body  # 절기년의 마지막 달
    assert "- [2027] 인성 대운 —" in body and "- [2027] 인성 세운 —" in body
    assert "- [2027-02·2027-03·2027-04·2027-05] 재성이 드는 때 —" in body
    assert "- [2027-02·2027-11·2027-12] 상관이 드는 때 —" in body
    assert "- [원국] 인성이 용신·희신인 명식" in body
    assert "지지 쪽에 비중을 더 둔다" in body
    assert body.rstrip().endswith(R.REAL_ESTATE_DEAL_RULE)
    # 달을 짚은 질문은 그 달만.
    one = _text(R.real_estate_deal_block(result, [2027], month_labels=["2027-04"]))
    assert "2027-04 甲辰(정재/정인)" in one and "2027-05" not in one


def test_block_is_empty_without_seal_base_or_over_the_year_cap(monkeypatch) -> None:
    assert R.real_estate_deal_block(calculate(_NO_SEAL), [2027, 2028]) == []
    result = calculate(_SEAL_LUCK)
    assert R.real_estate_deal_block(result, []) == []
    assert R.real_estate_deal_block(result, list(range(2026, 2026 + R.MAX_YEARS + 1))) == []
    assert R.real_estate_deal_block(result, list(range(2026, 2026 + R.MAX_YEARS)))
    monkeypatch.setattr(period_v2_config, "REAL_ESTATE_DEAL_LENS_ENABLED", False)
    assert R.real_estate_deal_block(result, [2027]) == []
    assert R.real_estate_deal_directive("sell", "집 팔 수 있을까요") is None


def test_rule_keeps_boundaries() -> None:
    rule = R.REAL_ESTATE_DEAL_RULE
    assert "계약이 된다·안 된다를 정하는 줄이 아니다" in rule
    assert "'매매운이 없다'·'팔리지 않는다'고 말하지 말 것" in rule
    assert "성사 근거로 쓰지 말 것" in rule
    assert "'하지 말라'로 단정하지 말고" in rule


# ── ⑤ 지시문 ────────────────────────────────────────────────────────────────────


def test_directive_carries_side_owner_and_reading_notes() -> None:
    sell = R.real_estate_deal_directive("sell", "내년에 집 팔 수 있을까요?") or ""
    assert sell.startswith(_DIRECTIVE) and "파는 쪽(매도·양도)" in sell
    assert "명의자" in sell and "결과가 정해진 때가 아니" in sell
    assert "명식 주인이 계약하는 사람(명의자)이라고 보고" in sell
    buy = R.real_estate_deal_directive("buy", "아파트 매수 언제가 좋을까요?") or ""
    assert "사는 쪽(매수·장만)" in buy
    both = R.real_estate_deal_directive("both", "부동산 매매운 어때요") or ""
    assert "파는 일과 사는 일을 나눠서" in both
    assert R.real_estate_deal_directive(None, "이사는 언제가 좋아요?") is None


@pytest.mark.parametrize(
    ("question", "owner"),
    [
        ("남편 명의 집을 팔려는데 매매운 어때요?", "남편"),
        ("명의는 아내인데 집 팔 수 있을까요", "아내"),
        ("부모님 명의의 땅을 처분하려고 해요", "부모님"),
        ("내 명의 집을 팔려는데", None),
        ("집 팔 수 있을까요", None),
    ],
)
def test_owner_mention(question: str, owner: str | None) -> None:
    assert R.owner_mention(question) == owner
    directive = R.real_estate_deal_directive("sell", question) or ""
    if owner:
        assert f"'{owner} 명의'라고 말했다" in directive
        assert f"{owner}의 사주로 보면 더 정확하다" in directive
    else:
        assert "명의'라고 말했다" not in directive


# ── 채팅 배선 ───────────────────────────────────────────────────────────────────


def test_chat_carries_deal_blocks_for_real_estate_questions_only(monkeypatch) -> None:
    res = chat_service.chat(_SEAL_LUCK, "내년에 집 팔 수 있을까요?", _TODAY, dry_run=True)
    preview = res.prompt_preview or ""
    assert res.intents[0].real_estate_deal == "sell"
    assert _DIRECTIVE in preview and _BLOCK in preview
    assert "[문서·계약" in preview                      # ④ 문서 블록 연결
    assert "[같은 영역 다른 사건 후보" not in preview or "이직·직업 변화" not in (
        preview.split("[같은 영역 다른 사건 후보", 1)[1].split("\n\n", 1)[0]
    )
    # 바탕 없는 명식 — 지시문만, 블록 없음.
    no_base = chat_service.chat(
        _NO_SEAL, "내년에 집 팔 수 있을까요?", _TODAY, dry_run=True,
    ).prompt_preview or ""
    assert _DIRECTIVE in no_base and _BLOCK not in no_base
    # 부동산 거래가 아닌 질문에는 둘 다 없다.
    for q in ("이사는 언제가 좋아요?", "내년에 이직할 수 있을까요?", "내년 재물운 어때요?"):
        other = chat_service.chat(_SEAL_LUCK, q, _TODAY, dry_run=True).prompt_preview or ""
        assert _DIRECTIVE not in other and _BLOCK not in other, q
    monkeypatch.setattr(period_v2_config, "REAL_ESTATE_DEAL_LENS_ENABLED", False)
    off = chat_service.chat(
        _SEAL_LUCK, "내년에 집 팔 수 있을까요?", _TODAY, dry_run=True,
    ).prompt_preview or ""
    assert _DIRECTIVE not in off and _BLOCK not in off


def test_background_year_question_is_open_when_in_chat() -> None:
    res = chat_service.chat(
        _SEAL_LUCK, "올해 집이 안 팔리는데 언제 팔릴까요?", _TODAY, dry_run=True,
    )
    intent = res.intents[0]
    assert intent.real_estate_deal == "sell"
    assert intent.time_range is not None and intent.time_range.type == "open_when"


# ── 사전 ────────────────────────────────────────────────────────────────────────


def test_dictionary_validates_and_lint_rejects_bad_copies() -> None:
    assert validate_dictionaries(_DICTS) == []
    assert lint_dictionaries(_DICTS) == []
    raw = json.loads(
        (_DICTS / "interpretations" / "real_estate_deal_lens.json").read_text(encoding="utf-8")
    )
    assert tuple(it["id"] for it in raw["items"]) == REAL_ESTATE_DEAL_LENS_IDS
    assert _lint_real_estate_deal_lens(RealEstateDealLensFile.model_validate(raw)) == []

    banned = json.loads(json.dumps(raw))
    banned["items"][2]["text"] = "인성이 드는 때 — 이 해에는 집이 반드시 팔린다고 읽는다."
    errors = _lint_real_estate_deal_lens(RealEstateDealLensFile.model_validate(banned))
    assert any("금지 어휘" in e for e in errors)

    swapped = json.loads(json.dumps(raw))
    swapped["items"][0], swapped["items"][1] = swapped["items"][1], swapped["items"][0]
    assert any(
        "id 가 정의와 다름" in e
        for e in _lint_real_estate_deal_lens(RealEstateDealLensFile.model_validate(swapped))
    )

    no_owner = json.loads(json.dumps(raw))
    no_owner["ownerNote"] = "매매운은 계약하는 사람의 사주로 보는 것이 맞다고 강의는 말한다."
    assert any(
        "ownerNote" in e
        for e in _lint_real_estate_deal_lens(RealEstateDealLensFile.model_validate(no_owner))
    )
