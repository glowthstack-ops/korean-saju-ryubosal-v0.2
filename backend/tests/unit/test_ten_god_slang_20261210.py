"""십성 속칭('○○남·○○녀') 층 — 속칭 인식·엔진 값 대조·성별 조건·지장간 받침 조건(2026-12-10).

SSOT: doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §15. 반례가 있는 단언만 둔다.
픽스처는 조건으로 탐색한 합성 명식이다(실제 인물의 생년월일이 아니다).
"""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path

import pytest

from saju_api.services import chat_service
from saju_api.services.manse_service import calculate
from saju_engines import pair_bank as pb
from saju_engines import period_v2_config
from saju_engines import scene_bank as sb
from saju_engines import ten_god_slang as slang
from saju_engines.dictionaries import (
    PairBankFile,
    SceneBankFile,
    _lint_pair_bank,
    _lint_scene_bank,
)
from saju_engines.query_parser import is_self_trait_question
from saju_engines.structural_context import gender_kin_line
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.palace_scope import (
    PALACE_KEYS,
    PALACE_LIFE_RULE,
    PALACE_TABLE,
    palace_life_legend,
)

_INTERP = Path(sb.__file__).resolve().parents[3] / "dictionaries" / "interpretations"


def _birth(d: str, hour: int | None, gender: str = "female") -> BirthInput:
    y, m, dd = (int(x) for x in d.split("-"))
    if hour is None:
        return BirthInput(
            birth_date=date(y, m, dd), birth_time_unknown=True, birth_place_name="서울",
            gender=gender,
        )
    return BirthInput(
        birth_date=date(y, m, dd), birth_time=time(hour, 30), birth_place_name="서울",
        gender=gender,
    )


# 己酉 丁丑 戊子 壬子 — 관성(木) 표면 0글자, 재성(水) 3글자.
_NO_GWAN = ("1970-01-08", 1)
# 己酉 丁丑 戊戌 丙辰 — 관성 0·재성 0, 비겁 4. 일주 戊戌(간여지동).
_NO_JAE = ("1970-01-18", 9)
# 己酉 丙子 癸未 丙辰 — 관성 3글자.
_MANY_GWAN = ("1970-01-03", 9)
# 己酉 丙子 癸未 庚申 — 인성 3글자.
_MANY_IN = ("1970-01-03", 17)
# 己酉 丁丑 戊子 庚申 — 식상 3글자.
_MANY_SIK = ("1970-01-08", 17)
# 己酉 丙子 癸未 壬子 — 비겁 3글자, 편관(己)이 연간·일지 본기.
_PYEONGWAN = ("1970-01-03", 1)
# 己酉 丁丑 癸丑 壬子 — 일주 癸丑(일지 지장간 癸·辛·己).
_HIDDEN = ("1970-02-02", 1)


def _result(spec: tuple[str, int | None], gender: str = "female"):
    return calculate(_birth(spec[0], spec[1], gender))


def _facts(spec: tuple[str, int | None], gender: str = "female") -> sb.ChartFacts:
    facts = sb.chart_facts(_result(spec, gender))
    assert facts is not None
    return facts


def _json(name: str) -> dict:
    return json.loads((_INTERP / name).read_text(encoding="utf-8"))


# ── 속칭 인식 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("나 무관녀인데 연애 어떻게 해야 해?", [("무관녀", "관성", "absent", "여")]),
        ("관다녀 특징 알려줘", [("관다녀", "관성", "excess", "여")]),
        ("남자친구가 무재남인데 잘 맞을까?", [("무재남", "재성", "absent", "남")]),
        ("식다녀랑 인다남 궁합 어때?", [
            ("식다녀", "식상", "excess", "여"), ("인다남", "인성", "excess", "남"),
        ]),
        ("비겁다자는 연애 못해?", [("비겁다자", "비겁", "excess", None)]),
        ("편관녀랑 재다남", [
            ("편관녀", "편관", "present", "여"), ("재다남", "재성", "excess", "남"),
        ]),
        ("무관성 여자는?", [("무관성여자", "관성", "absent", "여")]),
        ("무인성녀 특징", [("무인성녀", "인성", "absent", "여")]),
    ],
)
def test_find_slang_reads_three_values(text: str, expected: list[tuple]) -> None:
    got = [(t.surface, t.target, t.state, t.sex) for t in slang.find_slang(text)]
    assert got == expected


@pytest.mark.parametrize(
    "text",
    [
        "도서관다녀왔어", "관 다녀왔어", "관다녀왔어요 좋았나요?", "무관 남편인데", "무관남편",
        "상관 없는 남자", "준비다녀와", "식다 남자", "간 재다 남자가", "방이 비다 자고 싶다",
        "보인다남들이", "정관 남편", "무관 사주인데 결혼 늦게 해야 해?",
    ],
)
def test_find_slang_rejects_everyday_words(text: str) -> None:
    assert slang.find_slang(text) == ()


def test_slang_group_table_matches_scene_bank() -> None:
    assert slang._GROUP_OF_GOD == sb._GROUP_OF
    assert set(slang.GROUP_OF_SHORT.values()) == set(sb._GROUPS)


def test_kin_table_matches_fixed_prefix_line() -> None:
    """성별별 육친 기준은 고정 머리말 줄(`gender_kin_line`)과 같은 내용이어야 한다."""
    male, female = gender_kin_line("male"), gender_kin_line("female")
    assert "재성=아내" in male and "아내" in slang.KIN_OF[("남", "재성")]
    assert "관성=자녀" in male and "자녀" in slang.KIN_OF[("남", "관성")]
    assert "관성=남편" in female and "남편" in slang.KIN_OF[("여", "관성")]
    assert "식상=자녀" in female and slang.KIN_OF[("여", "식상")] == "자녀"
    assert slang.SPOUSE_GROUP == {"여": "관성", "남": "재성"}
    # 남성 명식의 식상은 자녀 글자가 아니다(자녀는 관성).
    assert "자녀 글자는 관성" in slang.KIN_OF[("남", "식상")]


def test_parser_routes_slang_question_to_trait() -> None:
    assert is_self_trait_question("관다녀 특징 알려줘")
    assert is_self_trait_question("내가 인다남이야?")
    # 속칭이 아닌 말은 종전대로다.
    assert not is_self_trait_question("관다녀왔어요 좋았나요?")
    # 남을 주어로 한 말은 본인 성향 질문으로 올리지 않는다.
    assert not is_self_trait_question("남자친구가 무재남인데 잘 맞을까?")


# ── 엔진 값 대조 ─────────────────────────────────────────────────────────────


def _check(spec: tuple[str, int | None], gender: str, question: str) -> str:
    lines = slang.slang_check_lines(_result(spec, gender), slang.find_slang(question))
    assert lines[:2] == [slang.HEADER, slang.USE_RULE]
    return "\n".join(lines[2:])


def test_absent_slang_same_sex_is_confirmed() -> None:
    body = _check(_NO_GWAN, "female", "나 무관녀야?")
    assert "관성 표면 0글자 → 해당(표면에 없음)" in body
    assert "이 성별(여성)에서 관성이 가리키는 사람: 남편(배우자 글자)" in body
    assert "성별이 다름" not in body


def test_absent_slang_other_sex_says_kin_differs() -> None:
    """같은 '관성 없음'이라도 남성 명식에서는 가리키는 사람이 다르다."""
    body = _check(_NO_GWAN, "male", "나 무관녀야?")
    assert "관성 표면 0글자 → 해당(표면에 없음)" in body
    assert "성별이 다름 — 이 말은 여성 명식에 쓰는 말이다" in body
    assert "이 명식(남성)에서 관성이 가리키는 사람은 자녀·직장·명예" in body
    assert "배우자 글자는 재성" in body


def test_slang_not_matching_chart_reports_real_count() -> None:
    # 관성이 3글자인 명식이 '무관녀'를 물으면 해당 아님 — 실제 글자 수와 자리를 말한다.
    body = _check(_MANY_GWAN, "female", "제가 무관녀인가요?")
    assert "관성 표면 3글자" in body and "해당 아님(표면에 있음)" in body
    assert "연주 천간(편관)" in body
    # 같은 명식은 '관다녀'에는 해당한다.
    assert "→ 해당(많음)" in _check(_MANY_GWAN, "female", "관다녀 특징 알려줘")
    # 재성이 3글자 미만이면 '재다'는 해당 아님.
    assert "해당 아님(엔진 기준은 표면 3글자 이상)" in _check(_MANY_GWAN, "male", "재다남 특징")


def test_absent_slang_without_birth_time_is_not_confirmed() -> None:
    body = _check((_NO_GWAN[0], None), "female", "나 무관녀야?")
    assert "세 기둥에서는 보이지 않음" in body and "확정하지 않는다" in body
    assert "해당(표면에 없음)" not in body


def test_god_slang_uses_seated_rule() -> None:
    assert "편관" in _check(_PYEONGWAN, "female", "편관녀 특징")
    assert "→ 해당(월지·일지 자리 또는 두 글자 이상)" in _check(_PYEONGWAN, "female", "편관녀 특징")
    # 편관이 없는 명식은 해당 아님.
    assert "편관 표면에 없음 → 해당 아님" in _check(_NO_GWAN, "female", "편관녀 특징")


def test_unknown_sex_does_not_assign_kin() -> None:
    body = _check(_NO_GWAN, "unknown", "나 무관녀야?")
    assert "명식의 성별 미상" in body and "남편(배우자 글자)" not in body
    # 성별 없는 '다자'는 성별을 따지지 않는다.
    neutral = _check(_PYEONGWAN, "female", "비겁다자는 연애 못해?")
    assert "비겁 표면 3글자" in neutral and "성별이 다름" not in neutral


def test_slang_block_off_by_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "TEN_GOD_SLANG_ENABLED", False)
    assert slang.slang_check_lines(_result(_NO_GWAN), slang.find_slang("나 무관녀야?")) == []


# ── 말맛 사전: 성별 조건·지장간 받침 조건 ────────────────────────────────────


def test_sex_atom_reads_chart_gender() -> None:
    assert sb.when_holds("sex:여", _facts(_NO_GWAN, "female"))
    assert not sb.when_holds("sex:남", _facts(_NO_GWAN, "female"))
    assert sb.when_holds("sex:남", _facts(_NO_GWAN, "male"))
    unknown = _facts(_NO_GWAN, "unknown")
    assert unknown.sex is None
    assert not sb.when_holds("sex:여", unknown) and not sb.when_holds("sex:남", unknown)


def test_hidden_root_is_exactly_six_day_pillars() -> None:
    stems, branches = list(Stem), list(Branch)
    hits = {
        stems[i % 10].value + branches[i % 12].value
        for i in range(60)
        if sb._hidden_root(stems[i % 10].value, branches[i % 12].value)
    }
    assert hits == {"癸丑", "辛丑", "丁未", "丙寅", "壬申", "戊寅"}
    # 간여지동(일지 오행이 일간과 같음)과 받쳐 주는 글자가 없는 일주는 아니다.
    for ganji in ("戊戌", "甲寅", "乙未", "戊申"):
        assert not sb._hidden_root(ganji[0], ganji[1])


def test_hidden_root_atom_on_chart() -> None:
    assert sb.when_holds("hiddenroot", _facts(_HIDDEN))
    assert not sb.when_holds("hiddenroot", _facts(_NO_JAE))  # 戊戌 — 간여지동 쪽
    assert sb.when_holds("ganyeo:土", _facts(_NO_JAE))


def _texts(spec: tuple[str, int | None], gender: str, topics: set[str]) -> set[str]:
    return {it["text"] for it in sb.matched_items(_result(spec, gender), topics)}


def test_sex_lines_follow_chart_gender() -> None:
    late = "'결혼은 늦게 하라'는 말을 듣기 쉽다."
    women = _texts(_NO_GWAN, "female", {"love", "family"})
    men = _texts(_NO_GWAN, "male", {"love", "family"})
    assert any(t.startswith(late) for t in women)
    assert not any(t.startswith(late) for t in men)
    # 성향 줄은 성별과 무관하게 나간다.
    shared = "번호표 뽑는 곳인 줄 모르고 창구로 곧장 가서 물어보는 사람."
    assert shared in _texts(_NO_GWAN, "female", {"talk"})
    assert shared in _texts(_NO_GWAN, "male", {"talk"})
    # 여성의 식상 많음 줄은 남성 명식에 나가지 않는다.
    care = "친구 집에 놀러 가서 시키지도 않은 화장실 청소를 해 놓고 오는 사람."
    assert care in _texts(_MANY_SIK, "female", {"family"})
    assert care not in _texts(_MANY_SIK, "male", {"family"})
    # 남성의 재성 없음 줄.
    calm = "상대가 늦게까지 밖에 있어도 '조심히 들어와' 한마디 하고 잠이 든다."
    assert any(t.startswith(calm) for t in _texts(_NO_JAE, "male", {"love"}))
    assert not any(t.startswith(calm) for t in _texts(_NO_JAE, "female", {"love"}))


def test_sex_lines_never_daily_and_new_lines_lint_clean() -> None:
    data = _json("scene_bank.json")
    # 1.5.0 에서 성별 조건 줄 도입, 1.6.0(2026-12-14)은 일주 카드 제외 목록(dailySkip)만 더했다.
    # 1.7.0(2026-12-22)은 본인 명식 줄 4줄(합이 여럿·충이 있는 명식)을 더했다.
    assert data["version"] in ("1.5.0", "1.6.0", "1.7.0")
    assert _lint_scene_bank(SceneBankFile.model_validate(data), _INTERP.parent) == []
    sexed = [it for it in data["items"] if "sex:" in it["when"]]
    assert len(sexed) >= 8
    assert not any(it.get("daily") for it in sexed)
    # 성별 조건은 다른 조건과 함께만 쓴다(성별 하나로 성향을 말하지 않는다).
    assert all("+" in it["when"] for it in sexed)
    # 고친 줄 — 두 원문을 인과로 이었다.
    texts = {it["text"] for it in data["items"]}
    assert "위아래 질서에 맞서고, 있는 곳을 실력 위주의 수평적인 자리로 만들어 간다." not in texts
    assert any(t.startswith("위아래 질서가 눈에 잘 들어오지 않아") for t in texts)


def test_daily_lines_for_quiet_strong_day_pillars() -> None:
    line = "고개는 끄덕이는데 듣고 있지는 않고, 결국 자기가 하려던 대로 하는 사람."
    for ilju in ("癸丑", "丁未", "辛丑"):
        assert line in sb.daily_lines_for("ilju", ilju)
    # 원문이 '의외가 아니다'라고 한 일주에는 달지 않았다.
    for ilju in ("丙寅", "壬申", "戊寅"):
        assert line not in sb.daily_lines_for("ilju", ilju)


def test_focus_when_puts_called_group_first() -> None:
    result = _result(_NO_GWAN, "female")
    topics = {"self", "talk", "love", "work"}
    plain = sb.scene_aside_block(result, topics, seed=3)
    focused = sb.scene_aside_block(result, topics, seed=3, focus_when=("group:관성:absent",))
    label = "(관성 표면에 없음"
    assert sum(label in ln for ln in focused) > sum(label in ln for ln in plain)
    # 놀림 줄과 그 밖의 줄 모두 부른 조건의 줄로 채워진다.
    body = [ln for ln in focused if ln.startswith("- ")]
    assert sum(label in ln for ln in body) >= sb.MAX_PER_SUBJECT * 2


# ── 두 사람 사이 한마디: duo ─────────────────────────────────────────────────


def _pair_texts(a: tuple, ga: str, b: tuple, gb: str) -> set[str]:
    return {it["text"] for it in pb.matched_pair_items(_result(a, ga), _result(b, gb))}


def test_duo_grammar_and_lint() -> None:
    data = _json("pair_bank.json")
    # 1.2.0 에서 duo 조건 도입, 1.3.0(2026-12-22)은 교차 작용표 조건 여섯과 29줄을 더했다.
    assert data["version"] in ("1.2.0", "1.3.0")
    assert _lint_pair_bank(PairBankFile.model_validate(data)) == []
    assert pb.PAIR_WHEN_RE.match("duo:sex:여+group:식상:excess/sex:남+group:인성:excess")
    assert pb.PAIR_WHEN_RE.match("duo:god:편관/group:재성:excess")
    assert not pb.PAIR_WHEN_RE.match("duo:god:편관")
    assert not pb.PAIR_WHEN_RE.match("duo:없는조건/group:재성:excess")


def test_duo_lines_depend_on_which_side_is_which_sex() -> None:
    feed = (
        "한쪽은 챙겨 줘야 직성이 풀리고 다른 쪽은 주는 대로 잘 받는다. 보는 사람은 답답해도 둘은 "
        "편하다."
    )
    # 식상 많은 여성 × 인성 많은 남성 — 순서를 바꿔 넣어도 성립한다.
    assert feed in _pair_texts(_MANY_SIK, "female", _MANY_IN, "male")
    assert feed in _pair_texts(_MANY_IN, "male", _MANY_SIK, "female")
    # 성별을 뒤집으면(식상 많은 남성 × 인성 많은 여성) 이 줄은 나가지 않는다.
    assert feed not in _pair_texts(_MANY_SIK, "male", _MANY_IN, "female")
    # 성별 미상이면 성별 조건 줄은 나가지 않는다.
    assert feed not in _pair_texts(_MANY_SIK, "unknown", _MANY_IN, "male")
    # 인성 많은 여성 곁에는 관성 많은 남성 줄이 맡는다.
    control = "한쪽은 자기 방식대로 하자고 하고 다른 쪽은 그게 편하다."
    assert any(
        t.startswith(control) for t in _pair_texts(_MANY_GWAN, "male", _MANY_IN, "female")
    )
    assert not any(
        t.startswith(control) for t in _pair_texts(_MANY_GWAN, "female", _MANY_IN, "male")
    )


def test_duo_free_pair_and_front_pair() -> None:
    free = "둘은 아무렇지 않은데 양쪽 집안 어른들만 애가 타는 사이."
    assert free in _pair_texts(_NO_GWAN, "female", _NO_JAE, "male")
    # 원문에 없는 뒤집은 짝(관성 없는 남성 × 재성 없는 여성)에는 달지 않았다.
    assert free not in _pair_texts(_NO_GWAN, "male", _NO_JAE, "female")
    front = "한쪽은 정면으로 맞서고 다른 쪽은 판을 짠다."
    assert any(t.startswith(front) for t in _pair_texts(_PYEONGWAN, "female", _NO_GWAN, "male"))
    # 원문이 '비슷하다'고 한 뒤집은 짝에는 같은 줄 하나만 둔다.
    flipped = _pair_texts(_PYEONGWAN, "male", _NO_GWAN, "female")
    assert any(t.startswith(front) for t in flipped)
    assert not any("내가 골랐다" in t for t in flipped)


def test_duo_label_names_both_sides() -> None:
    a, b = _result(_MANY_SIK, "female"), _result(_MANY_IN, "male")
    facts = pb.pair_facts(a, b)
    assert facts is not None
    label = pb.pair_when_label("duo:sex:여+group:식상:excess/sex:남+group:인성:excess", facts)
    assert label == "한쪽은 여성 명식 + 식상 많음 · 다른 쪽은 남성 명식 + 인성 많음"


# ── 궁위 삶의 자리 ───────────────────────────────────────────────────────────


def test_palace_life_legend_and_rule() -> None:
    legend = palace_life_legend()
    assert [seg.split("=")[0] for seg in legend.split(" / ")] == ["연주", "월주", "일주", "시주"]
    assert all(PALACE_TABLE[k].life_scope for k in PALACE_KEYS)
    assert "시주" not in palace_life_legend(("year", "month", "day"))
    # 나이로 자리를 배정하지 않는다는 규칙이 함께 실린다.
    assert "나이로 자리를 배정" in PALACE_LIFE_RULE and "시주" not in PALACE_LIFE_RULE


# ── 채팅 배선 ────────────────────────────────────────────────────────────────


def test_chat_prompt_carries_slang_check_and_life_scope() -> None:
    today = date(2026, 12, 10)
    asked = chat_service.chat(
        _birth(*_NO_GWAN, "female"), "나 무관녀인데 어떤 사람이야?", today=today, dry_run=True,
    )
    text = asked.prompt_preview or ""
    assert slang.HEADER in text
    assert "'무관녀' = 여성 명식에서 관성이 표면에 없는 경우를 이르는 말" in text
    assert "관성 표면 0글자 → 해당(표면에 없음)" in text
    assert "(관성 표면에 없음" in text  # 곁들임 한마디가 그 조건의 줄을 싣는다
    assert "궁위별 삶의 자리(보조): 연주=" in text and PALACE_LIFE_RULE in text
    # 남성 명식이 같은 말을 쓰면 성별이 다르다는 것을 판정 줄이 밝힌다.
    other = chat_service.chat(
        _birth(*_NO_GWAN, "male"), "나 무관녀인데 어떤 사람이야?", today=today, dry_run=True,
    )
    assert "성별이 다름 — 이 말은 여성 명식에 쓰는 말이다" in (other.prompt_preview or "")
    # 속칭이 없는 질문에는 블록이 없다.
    plain = chat_service.chat(
        _birth(*_NO_GWAN, "female"), "나는 어떤 사람이야?", today=today, dry_run=True,
    )
    assert slang.HEADER not in (plain.prompt_preview or "")


def test_chat_prompt_without_birth_time_drops_hour_palace() -> None:
    asked = chat_service.chat(
        _birth(_NO_GWAN[0], None, "female"), "나 무관녀인데 어떤 사람이야?",
        today=date(2026, 12, 10), dry_run=True,
    )
    text = asked.prompt_preview or ""
    assert "세 기둥에서는 보이지 않음" in text
    life = next(ln for ln in text.splitlines() if ln.startswith("궁위별 삶의 자리(보조)"))
    assert "시주=" not in life and "일주=" in life
