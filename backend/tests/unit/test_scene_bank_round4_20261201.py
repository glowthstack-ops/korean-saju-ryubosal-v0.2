"""말맛 사전 4차 — 먹는 버릇 영역·새 조건·두 사람 사이 한마디(2026-12-01).

데굴님: "다음 스크립트야. 앞선 방식과 같이 진행해줘" → 정리안 6건 결정에 "제안대로 진행할께"
(doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §13).

성공 조건
- 사전 세 파일(말맛 사전·나란히 보기·두 사람 사이)이 스키마·lint 를 통과하고, 나쁜 줄은 lint 가
  잡는다.
- 새 조건(seat·many·season·lean·anyclash)이 글자와 엔진 값만으로 성립·불성립을 가른다 — 반례 포함.
- 먹는 버릇 줄은 성향 질문과 음식 질문에만 실리고 건강 질문에는 실리지 않는다. 병명·약물은 쓰지
  않는다.
- 두 사람 사이 한마디는 엔진 표의 관계만 읽고(띠는 나이 차이가 아니라 두 연지), 궁합 신호를 바꾸지
  않으며, 채팅·리포트 궁합 블록 끝에 최대 3줄로 실린다. 끄면 사라진다.
- 반응이 많은 나란히 보기는 이 명식의 반응을 지키면서 상한까지만 싣는다.
"""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import pair_bank as pb
from saju_engines import period_v2_config
from saju_engines import scene_bank as sb
from saju_engines.compatibility_engine import analyze_compatibility, compatibility_lines
from saju_engines.context_reducer import build_birth_summary
from saju_engines.daily_ilju_scene import bank_teases
from saju_engines.dictionaries import (
    PairBankFile,
    SceneBankFile,
    _lint_pair_bank,
    _lint_scene_bank,
    validate_dictionaries,
)
from saju_shared_types.birth_input import BirthInput

_DICT = Path(__file__).resolve().parents[2] / "dictionaries"
_INTERP = _DICT / "interpretations"

#: 쓰지 않기로 한 말 — 병명과 약물(데굴님 결정 1·2).
_DISEASE_AND_DRUG_WORDS = (
    "변비", "치질", "과민성", "아토피", "디스크", "탈모", "위산", "장염", "당뇨", "심근",
    "마약", "약물", "대마",
)


def _json(name: str) -> dict:
    return json.loads((_INTERP / name).read_text(encoding="utf-8"))


def _chart(d: date, t: str, gender: str = "female"):
    return calculate(BirthInput(
        birth_date=d, birth_time=t, birth_place_name="서울", gender=gender,
    ))


@pytest.fixture(scope="module")
def chart():
    """1988-07-20 10시 — 丙子 일주, 월지 未(여름), 연지·시지 辰."""
    return _chart(date(1988, 7, 20), "10:00:00")


@pytest.fixture(scope="module")
def partner():
    """1990-01-15 22시 — 본인과 다른 명식(두 사람 사이 조건 검사용)."""
    return _chart(date(1990, 1, 15), "22:00:00", "male")


@pytest.fixture(scope="module")
def facts(chart):
    f = sb.chart_facts(chart)
    assert f is not None
    return f


# ── 사전 ─────────────────────────────────────────────────────────────


def test_all_dictionaries_validate() -> None:
    assert validate_dictionaries(_DICT) == []


def test_bank_grew_and_uses_new_topic_and_atoms() -> None:
    bank = _json("scene_bank.json")
    assert bank["version"] >= "1.1.0" and len(bank["items"]) >= 827
    eat = [it for it in bank["items"] if "eat" in it["topics"]]
    assert len(eat) >= 50
    heads = {a.partition(":")[0] for it in bank["items"] for a in it["when"].split("+")}
    assert {"seat", "many", "season", "lean", "anyclash"} <= heads
    # 12지지마다 먹는 버릇 줄이 있다.
    for b in "子丑寅卯辰巳午未申酉戌亥":
        assert any(it["when"] == f"branch:{b}" for it in eat), b


def test_no_disease_or_drug_words_in_three_dictionaries() -> None:
    """병명·약물은 쓰지 않는다 — 화장실·속이 탈 나는 것까지만."""
    texts = [it["text"] for it in _json("scene_bank.json")["items"]]
    texts += [it["text"] for it in _json("pair_bank.json")["items"]]
    for item in _json("contrast_scenes.json")["items"]:
        texts += [item["situation"], *(r["text"] for r in item["reactions"])]
    hits = [(w, t) for t in texts for w in _DISEASE_AND_DRUG_WORDS if w in t]
    assert hits == []


def test_no_source_or_real_names() -> None:
    """출처·실존 이름은 싣지 않는다."""
    blob = "".join(
        (_INTERP / n).read_text("utf-8")
        for n in ("scene_bank.json", "pair_bank.json", "contrast_scenes.json")
    )
    for word in ("푸바오", "포스텔러", "금사빠", "초이", "유튜브", "치이카와"):
        assert word not in blob, word


def test_pair_bank_schema_and_lint() -> None:
    data = _json("pair_bank.json")
    file = PairBankFile.model_validate(data)
    assert _lint_pair_bank(file) == []
    assert len(data["items"]) >= 40
    heads = {it["when"].partition(":")[0] for it in data["items"]}
    # 8차(2026-12-03): samepillar·mirror·fit·lackboth 추가. 10차(2026-12-10): duo 추가.
    # 11차(2026-12-22): 교차 작용표 조건 daystem·daybreak·daypair·trine·samhyeong·sameday 추가.
    assert heads == {
        "stems", "polar", "day", "year", "elems", "mix", "samepillar", "mirror", "fit", "lackboth",
        "duo", "daystem", "daybreak", "daypair", "trine", "samhyeong", "sameday",
    }


@pytest.mark.parametrize(("mutate", "needle"), [
    (lambda it: it.__setitem__("when", "stems:己甲"), "정해진 순서"),
    (lambda it: it.__setitem__("when", "day:형"), "when 문법 오류"),
    (lambda it: it.__setitem__("when", "stems:甲己+polar:음양"), "when 문법 오류"),
    (lambda it: it.__setitem__("text", "둘은 반드시 다투게 되는 사이다."), "단정 어휘"),
])
def test_pair_lint_catches_bad_lines(mutate, needle: str) -> None:
    data = copy.deepcopy(_json("pair_bank.json"))
    assert data["items"][0]["when"] == "stems:甲己"
    mutate(data["items"][0])
    errors = _lint_pair_bank(PairBankFile.model_validate(data))
    assert any(needle in e for e in errors), errors


def test_pair_lint_catches_duplicates() -> None:
    data = copy.deepcopy(_json("pair_bank.json"))
    data["items"].append(copy.deepcopy(data["items"][0]))
    assert any("중복" in e for e in _lint_pair_bank(PairBankFile.model_validate(data)))


def test_scene_bank_lint_rejects_unknown_new_atoms() -> None:
    data = copy.deepcopy(_json("scene_bank.json"))
    data["items"][0]["when"] = "season:장마"
    errors = _lint_scene_bank(SceneBankFile.model_validate(data), _DICT)
    assert any("when 문법 오류" in e for e in errors)


# ── 새 조건 ───────────────────────────────────────────────────────────


def test_seat_reads_day_branch_only(facts) -> None:
    assert facts.day_branch == "子"
    assert sb.when_holds("seat:왕지", facts)
    assert not sb.when_holds("seat:생지", facts) and not sb.when_holds("seat:고지", facts)
    moved = replace(facts, day_branch="戌")
    assert sb.when_holds("seat:고지", moved) and not sb.when_holds("seat:왕지", moved)


def test_many_counts_same_phase_branches(facts) -> None:
    # 辰·未·子·辰 — 고지 글자가 셋(辰 둘 + 未)이다.
    assert sb.when_holds("many:고지", facts)
    assert not sb.when_holds("many:왕지", facts) and not sb.when_holds("many:생지", facts)
    two = replace(facts, branches=("辰", "未", "子", "寅"))
    assert not sb.when_holds("many:고지", two)  # 반례 — 둘이면 성립하지 않는다
    assert sb.PHASE_MANY_MIN == 3


def test_season_reads_month_branch(facts) -> None:
    assert facts.month_branch == "未"
    assert sb.when_holds("season:여름", facts) and not sb.when_holds("season:겨울", facts)
    assert sb.when_holds("season:겨울", replace(facts, month_branch="子"))
    assert not sb.when_holds("season:여름", replace(facts, month_branch=""))  # 월주가 없으면 불성립


def test_lean_threshold_and_counter_examples(chart, facts) -> None:
    """일간을 뺀 드러난 십성 7개 중 5개(시주 미상 5개 중 4개) 이상이 한 갈래일 때만 성립."""
    assert (sb.LEAN_MIN_FULL, sb.LEAN_MIN_NO_HOUR) == (5, 4)
    assert sb.when_holds("lean:편", replace(facts, lean="편"))
    assert not sb.when_holds("lean:정", replace(facts, lean="편"))
    assert not sb.when_holds("lean:편", replace(facts, lean=None))
    # 실제 계산 — 이 명식의 드러난 십성을 세어 chart_facts 의 판정과 대조한다.
    gods = [tg for _pos, tg in facts.visible]
    assert len(gods) == 7
    for side, members in sb._LEAN_GODS.items():
        expected = sum(1 for g in gods if g in members) >= sb.LEAN_MIN_FULL
        assert (facts.lean == side) == expected, side


def test_lean_without_hour_uses_lower_threshold() -> None:
    no_hour = calculate(BirthInput(
        birth_date=date(1988, 7, 20), birth_time=None, birth_place_name="서울", gender="female",
    ))
    f = sb.chart_facts(no_hour)
    assert f is not None and not f.hour_known and len(f.visible) == 5
    for side, members in sb._LEAN_GODS.items():
        expected = sum(1 for _p, g in f.visible if g in members) >= sb.LEAN_MIN_NO_HOUR
        assert (f.lean == side) == expected, side


def test_anyclash_needs_an_engine_judged_clash(facts) -> None:
    assert sb.when_holds("anyclash", replace(facts, clash_pairs=frozenset({frozenset("子午")})))
    assert not sb.when_holds("anyclash", replace(facts, clash_pairs=frozenset()))


def test_new_atom_labels_are_plain(facts) -> None:
    assert sb.when_label("seat:왕지") == "일지가 子午卯酉"
    assert sb.when_label("season:여름") == "여름에 태어남"
    assert sb.when_label("lean:편") == "편 계열 십성이 대부분"
    assert sb.when_label("many:고지") == "辰戌丑未가 셋 이상"


# ── 먹는 버릇 영역 ─────────────────────────────────────────────────────


def test_topics_for_domain_food_rules() -> None:
    assert "eat" in sb.topics_for_domain("general")
    assert sb.topics_for_domain("general", food=True) == frozenset({"eat"})
    assert sb.topics_for_domain("wealth", food=True) == frozenset({"eat"})
    assert sb.topics_for_domain("health", food=True) == frozenset()  # 건강 질문에는 싣지 않는다
    assert sb.topics_for_domain("health") == frozenset()
    assert "eat" not in sb.topics_for_domain("wealth")
    # 몸이 불편하다는 말이 든 질문 — 도메인이 무엇으로 분류되든 먹는 버릇 줄은 빠진다.
    assert sb.topics_for_domain("general", food=True, body_complaint=True) == frozenset()
    general = sb.topics_for_domain("general", body_complaint=True)
    assert "eat" not in general and "self" in general


@pytest.mark.parametrize(("question", "expected"), [
    ("요즘 위가 안 좋은데 어떤 음식이 좋을까", True),
    ("속이 더부룩한데 뭘 먹을까", True),
    ("배탈이 났는데 죽 먹어도 돼?", True),
    ("오늘 점심 뭐 먹는게 좋을까", False),
    ("나한테 맞는 음식이 뭐야", False),
    ("", False),
])
def test_body_complaint_cue_is_string_based(question: str, expected: bool) -> None:
    """도메인 분류(환경에 따라 달라질 수 있음)와 무관하게 문자열만으로 가른다."""
    assert sb.is_body_complaint(question) is expected
    assert sb.is_body_complaint(None) is False


def test_food_block_carries_only_eat_lines(chart) -> None:
    block = sb.scene_aside_block(chart, sb.topics_for_domain("general", food=True), seed=1)
    assert block and block[0] == sb.ASIDE_HEADER
    bank = {it["text"]: it for it in sb.load_bank()}
    body = [ln for ln in block[2:] if not ln.startswith("- 나란히 보기")]
    assert body
    for ln in body:
        text = ln.split("): ", 1)[1]
        assert "eat" in bank[text]["topics"], ln


def test_chat_prompt_food_question_gets_eat_block_and_health_does_not() -> None:
    birth = BirthInput(
        birth_date=date(1988, 7, 20), birth_time="10:00:00", birth_place_name="서울",
        gender="female",
    )
    food = chat_service.chat(
        birth, "오늘 점심 뭐 먹는게 좋을까", today=date(2026, 12, 1), dry_run=True,
    ).prompt_preview
    assert sb.ASIDE_HEADER in food
    tail = food[food.index(sb.ASIDE_HEADER):]
    assert "생수를 숙제처럼" in tail or "국이 나오면" in tail or "식단 관리를 하면" in tail
    sick = chat_service.chat(
        birth, "요즘 위가 안 좋은데 어떤 음식이 좋을까", today=date(2026, 12, 1), dry_run=True,
    ).prompt_preview
    assert sb.ASIDE_HEADER not in sick


def test_daily_cards_pick_up_new_branch_lines() -> None:
    teases = bank_teases("甲戌")
    assert "쉬는 날만 되면 꼭 아픈데, 사실은 평소 생활 패턴이 깨져서 그런 사람." in teases
    # 2026-12-02: 일화를 모르면 성향이 읽히지 않는 줄을 풀어 썼다(§16-5).
    assert (
        "손해를 보고도 누구를 의심하기보다 어떻게 된 일인지 신기해하는, 사람을 잘 믿는 사람."
        in teases
    )
    assert all(len(t) <= 80 for t in teases)


# ── 나란히 보기 상한 ────────────────────────────────────────────────────


def test_long_contrast_is_capped_but_keeps_own_reactions(chart, monkeypatch) -> None:
    lines = sb.contrast_lines(chart, {"eat"}, seed=0, limit=5, lead="eat")
    meal = next(ln for ln in lines if "식사를 챙기는 방식" in ln)
    parts = meal.split(": ", 1)[1].split(" / ")
    assert len(parts) <= sb.MAX_CONTRAST_REACTIONS
    mine = [p for p in parts if p.startswith("이 명식(")]
    assert len(mine) == 3  # 子(일지)·未(월지)·辰(둘) — 이 명식의 반응은 빠지지 않는다
    # 반례 — 상한을 크게 잡으면 12개가 다 나온다.
    monkeypatch.setattr(sb, "MAX_CONTRAST_REACTIONS", 99)
    full = next(
        ln for ln in sb.contrast_lines(chart, {"eat"}, seed=0, limit=5, lead="eat")
        if "식사를 챙기는 방식" in ln
    )
    assert len(full.split(": ", 1)[1].split(" / ")) == 12


# ── 두 사람 사이 ────────────────────────────────────────────────────────


@pytest.mark.parametrize(("a", "b", "expected"), [
    ("子", "午", {"충"}),
    ("子", "丑", {"육합"}),
    ("辰", "申", {"삼합"}),
    ("子", "申", {"삼합", "삼합중심"}),
    ("丑", "午", {"원진", "귀문"}),
    ("子", "未", {"원진"}),
    ("子", "酉", {"귀문"}),
    ("子", "子", set()),
    ("子", "寅", set()),
])
def test_branch_relations_follow_engine_tables(a: str, b: str, expected: set[str]) -> None:
    assert pb.branch_relations(a, b) == frozenset(expected)
    assert pb.branch_relations(b, a) == frozenset(expected)


def test_pair_facts_use_year_branch_not_age_gap(chart, partner) -> None:
    f = pb.pair_facts(chart, partner)
    assert f is not None
    assert f.year_branches == (chart.pillars.year.branch, partner.pillars.year.branch)
    # 1990-01-15 는 입춘 전이라 연지가 己巳년의 巳다 — 달력 나이 차이(2살)로는 알 수 없는 관계다.
    assert f.year_branches == ("辰", "巳")
    assert f.year_relations == pb.branch_relations("辰", "巳")
    both = chart.pillars.day.stem + partner.pillars.day.stem
    assert f.stems == pb.canonical_pair(both, "甲乙丙丁戊己庚辛壬癸")


def test_pair_when_holds_each_kind_with_counter_examples(chart, partner) -> None:
    base = pb.pair_facts(chart, partner)
    assert base is not None
    f = replace(
        base, stems="乙庚", polar="음양", elems="木金",
        day_relations=frozenset({"충"}), year_relations=frozenset({"삼합", "삼합중심"}),
    )
    assert pb.pair_when_holds("stems:乙庚", f) and not pb.pair_when_holds("stems:甲己", f)
    assert pb.pair_when_holds("polar:음양", f) and not pb.pair_when_holds("polar:음음", f)
    assert pb.pair_when_holds("day:충", f) and not pb.pair_when_holds("day:육합", f)
    assert pb.pair_when_holds("year:삼합중심", f) and not pb.pair_when_holds("year:충", f)
    assert pb.pair_when_holds("elems:木金", f) and not pb.pair_when_holds("elems:火水", f)
    # mix — 한쪽이 앞 조건, 다른 쪽이 뒤 조건(순서 무관). 같은 사람이 둘 다 채우는 것으로는 안 된다.
    fa, fb = base.sides
    rich = replace(fa, counts={**fa.counts, "재성": 4}, hour_known=True)
    none = replace(fb, counts={**fb.counts, "재성": 0}, hour_known=True)
    assert pb.pair_when_holds("mix:재성:excess/재성:absent", replace(base, sides=(rich, none)))
    assert pb.pair_when_holds("mix:재성:excess/재성:absent", replace(base, sides=(none, rich)))
    assert not pb.pair_when_holds("mix:재성:excess/재성:absent", replace(base, sides=(rich, rich)))
    assert not pb.pair_when_holds("mix:재성:excess/재성:absent", replace(base, sides=(none, none)))


def test_pair_block_shape_limit_and_flag(chart, partner, monkeypatch) -> None:
    block = pb.pair_aside_block(chart, partner, seed=3)
    assert block[0] == pb.PAIR_HEADER and block[1] == pb.PAIR_USE_RULE
    body = block[2:]
    assert 1 <= len(body) <= pb.MAX_PAIR_LINES
    texts = {it["text"] for it in pb.load_pair_bank()}
    for ln in body:
        assert ln.startswith("- ") and ln.split("): ", 1)[1] in texts
    assert pb.pair_aside_block(chart, None) == []
    assert pb.pair_aside_block(None, partner) == []
    monkeypatch.setattr(period_v2_config, "SCENE_BANK_ENABLED", False)
    assert pb.pair_aside_block(chart, partner, seed=3) == []


def test_pair_block_is_deterministic_and_rotates_within_a_condition(chart, partner) -> None:
    first = pb.pair_aside_block(chart, partner, seed=5)
    assert first == pb.pair_aside_block(chart, partner, seed=5)
    # 줄이 둘 이상인 조건이 성립하는 두 사람이면 seed 에 따라 그 조건의 첫 줄이 바뀐다.
    by_when: dict[str, list[str]] = {}
    for it in pb.matched_pair_items(chart, partner):
        by_when.setdefault(it["when"], []).append(it["text"])
    multi = [w for w, texts in by_when.items() if len(texts) >= 2]
    if multi:
        assert pb.pair_aside_block(chart, partner, seed=0) != pb.pair_aside_block(
            chart, partner, seed=1,
        )


def test_pair_block_does_not_change_compat_signals(chart, partner) -> None:
    """두 사람 사이 한마디는 궁합 신호·보완/마찰 수·끌림 등급을 건드리지 않는다."""
    su, pu = build_birth_summary(chart).useful_gods, build_birth_summary(partner).useful_gods
    before = compatibility_lines(analyze_compatibility(chart, partner, su, pu))
    pb.pair_aside_block(chart, partner, seed=1)
    after = compatibility_lines(analyze_compatibility(chart, partner, su, pu))
    assert before == after


def test_chat_compat_block_ends_with_pair_lines(chart, partner, monkeypatch) -> None:
    partner_birth = BirthInput(
        birth_date=date(1990, 1, 15), birth_time="22:00:00", birth_place_name="서울", gender="male",
    )
    block = chat_service._compat_prompt_block(chart, partner_birth, date(2026, 12, 1), "상대")
    assert block is not None and pb.PAIR_HEADER in block
    assert block.index("[궁합 신호") < block.index(pb.PAIR_HEADER)
    monkeypatch.setattr(period_v2_config, "SCENE_BANK_ENABLED", False)
    off = chat_service._compat_prompt_block(chart, partner_birth, date(2026, 12, 1), "상대")
    assert off is not None and pb.PAIR_HEADER not in off


def test_report_compat_block_carries_pair_lines(chart, partner) -> None:
    su, pu = build_birth_summary(chart).useful_gods, build_birth_summary(partner).useful_gods
    data = SimpleNamespace(
        compatibility=analyze_compatibility(chart, partner, su, pu),
        result=chart, partner_result=partner, today=date(2026, 12, 1), hour_unknown=False,
    )
    lines = report_service._ReportData.compatibility_block(data)
    assert pb.PAIR_HEADER in lines
    data.compatibility = None
    assert pb.PAIR_HEADER not in report_service._ReportData.compatibility_block(data)


# ── 어긋나던 문구 ───────────────────────────────────────────────────────


def test_geumyeo_text_joins_cause_and_shadow() -> None:
    items = {it["name"]: it for it in _json("sinsal_text.json")["items"]}
    geumyeo = items["금여"]
    assert "가꾸" in geumyeo["flipSide"] and "닳" in geumyeo["flipSide"]
    assert "의존" not in geumyeo["flipSide"]
    assert len(geumyeo["scenes"]) == 2 and geumyeo["tease"].endswith("사람.")
    # 양인의 '사실을 알고 싶어 하는' 줄은 말맛 사전에 나란히 둔다 — 고정 장면 발췌는 그대로 2줄.
    assert len(items["양인"]["scenes"]) == 2
    assert any(
        it["when"] == "sinsal:양인" and "무엇이 맞느냐" in it["text"] for it in sb.load_bank()
    )


def test_dohwa_and_seat_lines_are_kept_apart() -> None:
    """도화(진도화) 줄과 子午卯酉 자리 줄을 섞지 않는다 — 엔진의 도화 판정은 그대로다."""
    bank = sb.load_bank()
    seat = [it["text"] for it in bank if it["when"] == "seat:왕지"]
    dohwa = [it["text"] for it in bank if it["when"] == "sinsal:도화"]
    assert any("손잡고 데려가면" in t for t in seat)
    assert not any("손잡고 데려가면" in t for t in dohwa)
    assert any("사람 보는 눈" in t for t in dohwa)
