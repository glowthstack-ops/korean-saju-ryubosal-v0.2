"""말맛 사전 — 질문 영역에 맞춰 곁들이는 직설·놀림 한마디(2026-12-01 생활 장면 어휘 층 3차).

데굴님: "사용자들은 다소 직설적이고 원색적인 내용이나 성격적인부분에서 단정지어 놀리는 콘텐츠를
좋아하는 경향이 있어. 그리고 스크립트 내에서도 하나의 주제를 집중 설명하는 것이 아니라 대화
중간중간 불쑥 튀어나오는 경우가 많네." (doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §12)

성공 조건
- 사전이 스키마·lint 를 통과하고, 나쁜 줄(문법·영역·화면 문장 규칙·중복)은 lint 가 잡는다.
- `when` 은 엔진 판정 값과 글자의 있고 없음만 읽는다 — 조건 낱개별 성립·불성립 반례.
- 질문 영역에 맞는 줄만 곁들임 블록에 실리고(재물 질문에 재물 줄, 건강·이사 질문에는 없음), 미성년
  세션에는 친밀한 자리 줄이 빠지며, 끄면 블록이 사라진다.
- 채팅 프롬프트 말미에 블록이 실제로 실린다.
- 오늘의 운세 일간 탭 한마디가 날짜로 돌고, 어긋나던 기존 문구 다섯 곳이 고쳐졌다.
"""

from __future__ import annotations

import copy
import json
from dataclasses import replace
from datetime import date
from pathlib import Path

import pytest

from saju_api.services import daily_fortune_service as svc
from saju_api.services.manse_service import calculate
from saju_engines import period_v2_config
from saju_engines import scene_bank as sb
from saju_engines.dictionaries import (
    ContrastScenesFile,
    SceneBankFile,
    _lint_contrast_scenes,
    _lint_scene_bank,
)
from saju_shared_types.birth_input import BirthInput

_DICT = Path(__file__).resolve().parents[2] / "dictionaries"
_INTERP = _DICT / "interpretations"


def _json(name: str) -> dict:
    return json.loads((_INTERP / name).read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def bank() -> dict:
    return _json("scene_bank.json")


@pytest.fixture(scope="module")
def chart():
    """1988-07-20 10시 — 丙子 일주, 신약 쪽, 식상 5글자, 재성·인성·비겁이 표면에 없음, 土 많음."""
    return calculate(BirthInput(
        birth_date=date(1988, 7, 20), birth_time="10:00:00", birth_place_name="서울",
        gender="female",
    ))


# ── 사전 ─────────────────────────────────────────────────────────────


def test_bank_passes_schema_and_lint(bank) -> None:
    file = SceneBankFile.model_validate(bank)
    assert _lint_scene_bank(file, _DICT) == []
    kinds = {it["kind"] for it in bank["items"]}
    assert kinds == set(sb.KINDS)
    used = {t for it in bank["items"] for t in it["topics"]}
    assert used == set(sb.TOPICS)  # 영역이 모두 쓰인다(4차에서 eat 추가 — 13종)
    assert all(sb.WHEN_RE.match(it["when"]) for it in bank["items"])


@pytest.mark.parametrize(("mutate", "needle"), [
    (lambda it: it.__setitem__("when", "stem:가"), "when 문법 오류"),
    (lambda it: it.__setitem__("when", "sinsal:없는신살"), "sinsal_text.json 에 없음"),
    (lambda it: it.__setitem__("when", "ilju:甲丑"), "60갑자에 없음"),
    (lambda it: it.__setitem__("topics", ["money", "돈"]), "없는 영역"),
    (lambda it: it.__setitem__("topics", ["intimacy"]), "love 영역과 함께"),
    (lambda it: it.__setitem__("topics", ["luck"]), "luck 줄은"),
    (lambda it: it.__setitem__("text", "반드시 먼저 연락하는 사람."), "단정 어휘"),
    (lambda it: it.__setitem__("text", "일간이 강해서 먼저 연락을 안 하는 사람."), "명리 용어"),
    (lambda it: it.__setitem__("text", "해고 통보를 받고도 연락은 안 하는 사람."), "닥치는 일"),
    (lambda it: it.__setitem__("text", "가" * 78 + "사람."), "자 > 80"),
    (lambda it: it.__setitem__("text", "외롭다면서 먼저 연락은 하지 않는다."), "'~사람.' 꼴"),
    (lambda it: it.__setitem__("kind", "scene"), "놀림(tease)만"),
])
def test_lint_catches_bad_lines(bank, mutate, needle: str) -> None:
    """반례 — 첫 줄(일간 甲의 오늘의 운세용 놀림)을 망가뜨리면 lint 가 잡는다."""
    data = copy.deepcopy(bank)
    assert data["items"][0]["daily"] and data["items"][0]["when"] == "stem:甲"
    mutate(data["items"][0])
    errors = _lint_scene_bank(SceneBankFile.model_validate(data), _DICT)
    assert any(needle in e for e in errors), errors


def test_lint_catches_duplicates_and_missing_daily_coverage(bank) -> None:
    data = copy.deepcopy(bank)
    data["items"].append(copy.deepcopy(data["items"][0]))
    assert any("중복" in e for e in _lint_scene_bank(SceneBankFile.model_validate(data), _DICT))
    data = copy.deepcopy(bank)
    data["items"] = [
        it for it in data["items"] if not (it["when"] == "branch:亥" and it.get("daily"))
    ]
    errors = _lint_scene_bank(SceneBankFile.model_validate(data), _DICT)
    assert any("branch:亥 의 daily 줄 0개" in e for e in errors), errors


def test_appearance_lines_use_tendency_form(bank) -> None:
    """생김새는 '~인 경우가 많다'는 경향형으로만 쓴다(데굴님 결정 2).

    2026-12-03 8차: 土 많음의 몸집 줄을 대표 문장 16(자기 관리·유행)으로 바꾸고 일간·지지
    생김새 줄(눈빛·눈매·인상)을 더해, 검사 낱말을 그 줄들까지 넓혔다.
    """
    looks = [
        it["text"] for it in bank["items"]
        if any(w in it["text"] for w in (
            "눈이 작", "얼굴이 곱", "몸집이", "인상이 시원", "눈빛이", "눈매", "인상인",
        ))
    ]
    assert len(looks) >= 4
    assert all("경우가 많" in t for t in looks), looks


def test_contrast_scenes_have_topics_and_extended_whens() -> None:
    data = _json("contrast_scenes.json")
    file = ContrastScenesFile.model_validate(data)
    assert _lint_contrast_scenes(file, _DICT) == []
    assert len(data["items"]) >= 29  # 4차(2026-12-01)에서 15종이 더해졌다
    whens = {r["when"] for it in data["items"] for r in it["reactions"]}
    assert {"stem:壬", "branch:亥", "elgroup:土:재성", "sinsal:암록"} <= whens
    bad = copy.deepcopy(data)
    bad["items"][0]["topics"] = ["없는영역"]
    assert any("없는 영역" in e for e in _lint_contrast_scenes(
        ContrastScenesFile.model_validate(bad), _DICT,
    ))


# ── 조건 판정 ────────────────────────────────────────────────────────


def test_facts_of_the_fixture_chart(chart) -> None:
    f = sb.chart_facts(chart)
    assert f is not None
    assert (f.ilju, f.side, f.polarity, f.day_god) == ("丙子", "weak", "양", "정관")
    assert f.counts["식상"] >= 3 and f.counts["재성"] == 0 and f.counts["인성"] == 0
    assert "土" in f.excess_elements and {"木", "金"} <= f.absent_elements
    assert "원진" in f.sinsal


@pytest.mark.parametrize(("when", "expected"), [
    ("stem:丙", True), ("stem:丁", False),
    ("ilju:丙子", True), ("ilju:丙午", False),
    ("branch:子", True),   # 일지
    ("branch:未", True),   # 월지
    ("branch:辰", True),   # 연지·시지에 둘
    ("branch:亥", False),
    ("group:식상:excess", True), ("group:재성:absent", True), ("group:관성:absent", False),
    ("daygod:관성", True), ("daygod:정관", True), ("daygod:편관", False),
    ("monthgod:식상", True), ("hourgod:편관", True), ("hourgod:정재", False),
    ("element:土:excess", True), ("element:金:absent", True), ("element:水:absent", False),
    ("elgroup:土:식상", True),   # 일간 火의 식상은 土
    ("elgroup:金:재성", False),  # 재성 군이 표면에 없다
    ("polarity:양", True), ("side:weak", True), ("side:strong", False),
    ("sinsal:원진", True), ("wonjin:子未", True), ("wonjin:丑午", False),
    ("pillarflow", True), ("pillarflow:split", True),
    ("group:식상:excess+group:재성:absent", True),
    ("group:식상:excess+side:strong", False),  # 조합은 모두 성립해야 한다
])
def test_when_atoms_on_the_fixture_chart(chart, when: str, expected: bool) -> None:
    facts = sb.chart_facts(chart)
    assert facts is not None
    assert sb.WHEN_RE.match(when)
    assert sb.when_holds(when, facts) is expected


def test_when_atoms_with_synthetic_facts(chart) -> None:
    """글자의 있고 없음으로만 정하는 조건 — 반례를 한 글자씩 바꿔 본다."""
    base = sb.chart_facts(chart)
    assert base is not None
    # 삼합에서 빠진 왕지 — 두 글자가 있고 가운데가 없을 때만
    f = replace(base, branches=("申", "未", "辰", "戌"), day_branch="辰", month_branch="未")
    assert sb.when_holds("want:子", f)
    assert not sb.when_holds("want:子", replace(f, branches=("申", "子", "辰", "戌")))
    assert not sb.when_holds("want:子", replace(f, branches=("申", "未", "午", "戌")))
    # 지지 조건 — 연지 한 글자만으로는 성립하지 않는다
    one = replace(base, branches=("亥", "未", "子", "辰"))
    assert not sb.when_holds("branch:亥", one)
    # '표면에 없음'은 시주가 있을 때만(미상≠없음)
    assert not sb.when_holds("group:재성:absent", replace(base, hour_known=False))
    # 원진 쌍은 엔진이 원진을 판정했을 때만
    assert not sb.when_holds("wonjin:子未", replace(base, sinsal=frozenset()))
    # 천간충·삼합·합 여럿·음양 쏠림·안팎·고른 분포는 사실 값 그대로
    assert sb.when_holds("stemclash", replace(base, stem_clash=True))
    assert not sb.when_holds("stemclash", replace(base, stem_clash=False))
    assert sb.when_holds("harmony:full", replace(base, full_harmony=True))
    assert sb.when_holds("hapmany", replace(base, combine_count=sb.HAP_MANY_MIN))
    assert not sb.when_holds("hapmany", replace(base, combine_count=sb.HAP_MANY_MIN - 1))
    assert sb.when_holds("yinyang:음", replace(base, yinyang_lean="음"))
    assert sb.when_holds("inout:yin_yang", replace(base, inout="yin_yang"))
    assert sb.when_holds("even", replace(base, even=True)) and not sb.when_holds("even", base)
    assert sb.when_holds(
        "punish:인사신", replace(base, punish_sets=(frozenset("寅巳"),)),
    )
    assert not sb.when_holds(
        "punish:인사신", replace(base, punish_sets=(frozenset("丑戌未"),)),
    )


def test_stem_clash_fact_uses_adjacent_stems() -> None:
    """천간충은 이웃한 기둥의 천간끼리만 본다(엔진의 용신 작동 판정과 같은 기준)."""
    hit = calculate(BirthInput(  # 1990-03-10: 庚午 己卯 … 이웃 천간에 충이 있는지 사실 값으로 확인
        birth_date=date(1990, 3, 10), birth_time="10:00:00", birth_place_name="서울",
        gender="male",
    ))
    f = sb.chart_facts(hit)
    assert f is not None and hit.pillars is not None
    stems = [
        p.stem for p in (hit.pillars.year, hit.pillars.month, hit.pillars.day, hit.pillars.hour)
        if p is not None
    ]
    expected = any(
        frozenset({a, b}) in sb._STEM_CLASH_PAIRS for a, b in zip(stems, stems[1:], strict=False)
    )
    assert f.stem_clash is expected


def test_labels_are_readable() -> None:
    assert sb.when_label("stem:乙") == "일간 乙"
    assert sb.when_label("group:재성:absent") == "재성 표면에 없음"
    assert sb.when_label("elgroup:水:재성") == "水 재성"
    assert sb.when_label("group:식상:excess+side:weak") == "식상 많음 + 신약 쪽"
    assert sb.when_label("clash:子午") == "子午충"
    assert sb.when_label("want:酉") == "삼합에서 빠진 글자 酉"


# ── 곁들임 블록 ──────────────────────────────────────────────────────


def test_aside_block_picks_lines_for_the_topic(chart) -> None:
    money = sb.scene_aside_block(chart, sb.topics_for_domain("wealth"), seed=1)
    assert money[0] == sb.ASIDE_HEADER and money[1] == sb.ASIDE_USE_RULE
    body = "\n".join(money[2:])
    assert "재성 표면에 없음" in body  # 이 명식의 재물 재료
    assert "돈을 못 버는 것이 아니다" in body or "쿠폰" in body or "카트" in body
    love = "\n".join(sb.scene_aside_block(chart, sb.topics_for_domain("relationship"), seed=1))
    assert "일지 관성" in love and "쿠폰" not in love
    # 줄 수 상한
    lines = money[2:]
    teases = [ln for ln in lines if ln.startswith("- 놀림(")]
    contrasts = [ln for ln in lines if ln.startswith("- 나란히 보기")]
    others = [ln for ln in lines if ln not in teases and ln not in contrasts]
    assert len(teases) <= sb.MAX_ASIDE_TEASES and len(others) <= sb.MAX_ASIDE_OTHERS
    assert len(contrasts) <= sb.MAX_ASIDE_CONTRASTS


def test_aside_block_prefers_lines_written_for_the_topic(chart) -> None:
    """질문의 중심 영역을 겨냥해 쓴 줄(첫 태그가 그 영역)을 걸친 줄보다 먼저 고른다."""
    topics = sb.topics_for_domain("wealth")
    assert sb.DOMAIN_LEAD["wealth"] == "money"
    items = sb.matched_items(chart, topics)
    lead = {it["text"] for it in items if it["topics"][0] == "money" and it["kind"] != "tease"}
    assert lead
    for seed in range(4):
        block = sb.scene_aside_block(chart, topics, seed=seed)
        first = next(ln for ln in block[2:] if not ln.startswith(("- 놀림(", "- 나란히")))
        assert any(text in first for text in lead), first
        contrast = next(ln for ln in block if ln.startswith("- 나란히 보기"))
        assert "모으자는 말" in contrast  # 재물을 첫 태그로 둔 상황이 먼저
    # 반례 — 중심 영역을 소비로 바꾸면 소비를 겨냥한 놀림이 먼저 온다
    spend = {it["text"] for it in items if it["topics"][0] == "spend" and it["kind"] == "tease"}
    block = sb.scene_aside_block(chart, topics, seed=0, lead="spend")
    first_tease = next(ln for ln in block if ln.startswith("- 놀림("))
    assert any(text in first_tease for text in spend), first_tease


def test_no_block_for_health_relocation_or_none(chart) -> None:
    """반례 — 건강·이사 질문과 명식이 없을 때는 블록이 없다."""
    assert sb.topics_for_domain("health") == frozenset()
    assert sb.topics_for_domain("relocation") == frozenset()
    assert sb.scene_aside_block(chart, sb.topics_for_domain("health")) == []
    assert sb.scene_aside_block(None, sb.topics_for_domain("wealth")) == []
    assert "luck" in sb.topics_for_domain("career", with_luck=True)
    assert "luck" not in sb.topics_for_domain("career")


def test_minor_session_drops_intimacy_lines(chart) -> None:
    topics = sb.topics_for_domain("relationship")
    adult = sb.matched_items(chart, topics)
    minor = sb.matched_items(chart, topics, minor=True)
    assert any("intimacy" in it["topics"] for it in adult)
    assert not any("intimacy" in it["topics"] for it in minor)
    assert len(minor) < len(adult)


def test_seed_rotates_lines_and_flag_turns_it_off(chart, monkeypatch) -> None:
    topics = sb.topics_for_domain("general")
    blocks = {tuple(sb.scene_aside_block(chart, topics, seed=n)) for n in range(6)}
    assert len(blocks) >= 3  # 날짜가 바뀌면 다른 줄이 온다
    assert sb.scene_aside_block(chart, topics, seed=2) == sb.scene_aside_block(
        chart, topics, seed=2,
    )
    monkeypatch.setattr(period_v2_config, "SCENE_BANK_ENABLED", False)
    assert sb.scene_aside_block(chart, topics, seed=2) == []
    assert sb.daily_lines_for("stem", "乙") == []


def test_chat_prompt_carries_the_aside_block() -> None:
    """채팅 말미 — 재물 질문에는 블록이 실리고 건강 질문에는 실리지 않는다."""
    from saju_api.services import chat_service

    birth = BirthInput(
        birth_date=date(1988, 7, 20), birth_time="10:00:00", birth_place_name="서울",
        gender="female",
    )
    today = date(2026, 12, 1)
    wealth = chat_service.chat(birth, "저는 돈을 어떻게 모아야 해요?", today=today, dry_run=True)
    text = wealth.prompt_preview or ""
    assert text.count(sb.ASIDE_HEADER) == 1
    assert "재성 표면에 없음" in text
    health = chat_service.chat(birth, "요즘 건강은 어떤가요?", today=today, dry_run=True)
    assert sb.ASIDE_HEADER not in (health.prompt_preview or "")


# ── 오늘의 운세 ──────────────────────────────────────────────────────


def test_stem_quip_rotates_by_date() -> None:
    d = date(2026, 12, 1)
    tips = svc._current_stem_tips(d)
    assert len(tips) == 10 and all(t.quip and t.wealth_tip for t in tips)
    assert all(t.quip in sb.daily_lines_for("stem", "甲乙丙丁戊己庚辛壬癸"[n])
               for n, t in enumerate(tips))
    nxt = svc._current_stem_tips(date(2026, 12, 2))
    assert any(a.quip != b.quip for a, b in zip(tips, nxt, strict=True))
    assert tips == svc._current_stem_tips(d)  # 결정론
    assert all(t.quip is None for t in svc._current_stem_tips())  # 날짜가 없으면 한마디 없음


# ── 어긋나던 기존 문구(§12-4) ────────────────────────────────────────


def test_wealth_style_cells_join_motive_method_and_grain() -> None:
    """재성의 오행 5칸 — 동기·실행 형태·성향이 한 칸에 이어진다(결정 6: 교체가 아니라 통합)."""
    cells = {
        it["element"]: it["text"]
        for it in _json("element_ten_god_style.json")["items"] if it["group"] == "재성"
    }
    assert "수단" in cells["木"] and "기다리는" in cells["木"]
    assert "하고 싶은 것이 있어야" in cells["火"] and "몸에 남는 것" in cells["火"]
    assert "손에 잡히는" in cells["土"]
    assert "맡겨" in cells["金"] and "차곡차곡" in cells["金"]
    assert "흐르게" in cells["水"] and "몸에 붙는" in cells["水"]


def test_other_mismatches_are_fixed() -> None:
    relations = {it["name"]: it for it in _json("relations_text.json")["items"]}
    for name in ("갑경충", "을신충", "병임충", "정계충"):
        assert "하나만" in relations[name]["scenes"][0], name
    sinsal = {it["name"]: it for it in _json("sinsal_text.json")["items"]}
    assert "되풀이하지 않는다" in sinsal["천을귀인"]["scenes"][0]
    assert sinsal["천을귀인"]["flipSide"]  # 종전 면은 그대로(두 면 병기)
    assert all(sinsal[n].get("scenes") and sinsal[n].get("tease")
               for n in ("화개살", "원진", "귀문관살"))
    year = next(p for p in _json("void_ten_god_text.json")["palaces"] if p["palace"] == "year")
    assert "옛날에 봤는데" in year["tease"] and "3년쯤 지나서" not in year["tease"]
