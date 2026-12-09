"""올해 단식 검수 — 같은 군 5문장·쏠림 달·누르는/키우는 기운 조건 줄 (docs/17 §45, dict.v1.26).

2026-12-08 데굴님 "일간 단식 풀이와 관련해 … 풀이 결과를 정리할 필요가 있어. 아래 내용을 바탕으로
검수하고, 개선해" → "건강 부위는 모두 적어. 토 일간의 10월의 경우 어떤 형태의 풀이로 12개월중 10월만
그런 결과가 나오는지 점검하고 … 응용해서 개선할 수 있는 부분이 있다면 확장해서 개선에 반영" →
"12월 9일 보드부터 적용".

지키는 것: ① 버전 경계(12/8 보드는 종전 계약) ② 쏠림 달 판정(네 글자 모두 인성·비겁 — 2026년은 戊·己
일간 10월과 丙·丁 일간 6월뿐) ③ 고친 문장의 원문 대조·텍스트 정책 ④ 패널·요약·이번 달 공통 줄·채팅
문단·세운×월운 연결이 같은 판정을 쓴다 ⑤ 조건 줄(건강 부위는 火→金 조합에만, 전부) ⑥ 문체 전용
(카드 판정 불변).
"""

from __future__ import annotations

import datetime as dt
import re

import pytest

from saju_api.services import daily_fortune_polish as polish
from saju_engines import daily_flow_brief as F
from saju_engines import daily_ilju_fortune as M
from saju_engines import daily_month_layer as L
from saju_engines import simple_reading as S
from saju_engines.daily_fortune_v2 import compute_board_v2
from saju_manse_core.calendar.sexagenary_cycle import ganzi_from_index
from saju_shared_types.daily_fortune import (
    DICT_VERSION,
    DICT_VERSION_BEFORE_SURGE_MONTH,
    SURGE_MONTH_EFFECTIVE_FROM,
    DailyYearStemFlow,
    active_dict_version,
)
from saju_shared_types.enums import Branch, Stem

_FROM = SURGE_MONTH_EFFECTIVE_FROM  # 2026-12-09 — 丙午년 庚子월(쏠림 달 6월·10월은 이미 지남)
_BEFORE = _FROM - dt.timedelta(days=1)
_OCT = dt.date(2026, 10, 20)  # 丙午년 戊戌월
_BYEONGO = (Stem("丙"), Branch("午"))  # 2026
_JEONGMI = (Stem("丁"), Branch("未"))  # 2027
_HANJA = re.compile(r"[一-鿿]")
#: 원문이 적은 건강 부위 — 화면 문장에 전부 있어야 한다(데굴님 "건강 부위는 모두 적어").
_HEALTH_PARTS = (
    "과로", "허리", "관절", "뼈", "치아", "호르몬", "갑상선", "자궁", "방광", "유방", "심혈관",
    "정신 건강",
)
_SAME_PAIRS = ("인성+인성", "식상+식상", "관성+관성", "비겁+비겁", "재성+재성")


def _layers(d: dt.date) -> tuple[dict, dict]:
    t = M.load_daily_dicts_for(d).templates
    return t["simple_layer"], t["month_layer"]


def _year_flow(d: dt.date, stem_ko: str) -> DailyYearStemFlow:
    simple, layer = _layers(d)
    flows = L.year_flow(M.build_day_context(d), simple, layer)
    return next(f for f in flows if f.day_stem_ko == stem_ko)


# ── 버전 경계 ───────────────────────────────────────────────────────────────


def test_version_boundary_starts_on_dec_9_board() -> None:
    assert DICT_VERSION == "dict.v1.27" and DICT_VERSION_BEFORE_SURGE_MONTH == "dict.v1.25"
    assert _FROM == dt.date(2026, 12, 9)
    assert active_dict_version(_FROM) == "dict.v1.26"
    assert active_dict_version(_BEFORE) == "dict.v1.25"  # 12/8 보드는 이미 생성됐다
    (new_s, new_m), (old_s, old_m) = _layers(_FROM), _layers(_BEFORE)
    assert "year_surge" in new_s and "year_surge_brief" in new_s and "year_surge" in new_m
    assert "overcome" in new_s["year_cond"] and "feed" in new_s["year_cond"]
    # 반례: 이전 계약에는 새 키가 없고 같은 군 문장도 종전 그대로다.
    assert "year_surge" not in old_s and "year_surge" not in old_m
    assert "overcome" not in old_s["year_cond"]
    assert "자리를 박차고" in old_s["year_tone"]["식상+식상"]


def test_only_same_group_year_tones_changed() -> None:
    new, old = _layers(_FROM)[0]["year_tone"], _layers(_BEFORE)[0]["year_tone"]
    assert set(new) == set(old) and len(new) == 25
    changed = {k for k in new if new[k] != old[k]}
    assert changed == set(_SAME_PAIRS)
    # 손대지 않은 표는 그대로다.
    (new_s, new_m), (old_s, old_m) = _layers(_FROM), _layers(_BEFORE)
    for name in ("god_scene", "year_phase_turn", "year_ilju", "strong_month", "luck_sinsal"):
        assert new_s[name] == old_s[name], name
    for name in ("year_link", "year_overlap", "month_action", "month_tone", "day_scene"):
        assert new_m[name] == old_m[name], name
    for key in ("strength", "need", "clash", "excess_lead", "excess"):
        assert new_s["year_cond"][key] == old_s["year_cond"][key], key


# ── 같은 군 5문장: 원문 대조·텍스트 정책 ────────────────────────────────────


@pytest.mark.parametrize(
    ("pair", "must", "must_not"),
    [
        # 무·기: 쉬기만 하며 허송세월 / 사람 때문에 힘듦 / 하던 일이 갑자기 정지
        ("인성+인성", ("시간을 흘려보내", "사람 때문에", "갑자기 멈추"), ()),
        # 갑·을: 일 벌이고 후회 / 갈피를 못 잡음 / 내 말과 행동 때문에 오해 — '박차고'는 원문에 없다
        ("식상+식상", ("후회", "갈피", "내 말과 행동", "오해"), ("박차고",)),
        # 경·신: 직장 구설 / 일 많음 / 몸 아픔 / 남자 문제·연애·결혼 / 법적 다툼
        (
            "관성+관성",
            ("구설", "일이 몰리", "몸이 아플", "남자 문제", "연애·결혼", "법적 문제"),
            (),
        ),
        # 병·정: 사람 때문에 고달픔 / 돈이 샘 / 애쓰는데 성과 없음
        ("비겁+비겁", ("사람 때문에 고달프", "빠져나가", "성과"), ()),
        # 임·계: 돈 욕심에 일 벌여 돈 나감 / 일 많음 / 놀러 나가 돈 씀
        # — '들어오는 돈이 커진다'는 원문에 없다
        ("재성+재성", ("돈 욕심", "몰리", "놀고 어울리는"), ("들어오는 돈이 커지",)),
    ],
)
def test_same_group_tone_carries_source_scenes(
    pair: str, must: tuple[str, ...], must_not: tuple[str, ...],
) -> None:
    sentence = _layers(_FROM)[0]["year_tone"][pair]
    for word in must:
        assert word in sentence, (pair, word)
    for word in must_not:
        assert word not in sentence, (pair, word)


def test_new_sentences_pass_text_policy() -> None:
    simple, month = _layers(_FROM)
    tones = [simple["year_tone"][k] for k in _SAME_PAIRS]
    surge = [*simple["year_surge"].values(), *simple["year_surge_brief"].values()]
    link = list(month["year_surge"].values())
    for sentence in [*tones, *surge, *link]:
        assert not _HANJA.search(sentence), sentence
        assert not any(word in sentence for word in polish._FORBIDDEN), sentence
        assert not any(g in sentence for g in S.GROUPS), sentence  # 용어 비노출(§3)
        assert sentence.endswith("."), sentence
    for sentence in tones:  # 조언은 '~하세요'로 끊는다(§38 톤 기준)
        assert sentence.endswith("세요.") and "보세요" not in sentence, sentence
    assert set(simple["year_surge"]) == set(month["year_surge"]) == {"인성", "비겁"}
    for sentence in link:  # 월 연결 문장 계약 — 한 문장·두 층 병기·숫자 없음
        assert sentence.count(".") == 1 and "올해" in sentence and "이번 달" in sentence
        assert not re.search(r"[0-9]", sentence), sentence


# ── 쏠림 달 판정 ────────────────────────────────────────────────────────────


def test_surge_months_of_2026_and_2027() -> None:
    got = {dm.value: S.surge_months(dm, *_BYEONGO) for dm in Stem}
    assert got["戊"] == got["己"] == [(10, Branch("戌"))]  # 원문 '10월'
    assert got["丙"] == got["丁"] == [(6, Branch("午"))]  # 같은 구조의 응용
    # 반례: 나머지 여섯 일간은 2026년에 쏠림 달이 없다.
    assert all(not got[s] for s in "甲乙庚辛壬癸")
    nxt = {dm.value: S.surge_months(dm, *_JEONGMI) for dm in Stem}
    assert nxt["戊"] == [(6, Branch("午")), (7, Branch("未"))]
    assert all(not nxt[s] for s in "甲乙丙丁庚辛壬癸")


def test_surge_month_needs_all_four_letters() -> None:
    dm = Stem("戊")
    assert S.is_surge_month(dm, *_BYEONGO, Stem("戊"), Branch("戌"))
    # 반례: 己亥월 — 월운 천간은 비겁이지만 지지가 재성이라 빠져나갈 곳이 있다.
    assert not S.is_surge_month(dm, *_BYEONGO, Stem("己"), Branch("亥"))
    # 반례: 甲午월 — 지지는 인성이지만 천간이 관성이다.
    assert not S.is_surge_month(dm, *_BYEONGO, Stem("甲"), Branch("午"))
    # 반례: 같은 戊戌월이라도 세운이 인성·비겁이 아니면 아니다(庚子년 — 식상·재성).
    assert not S.is_surge_month(dm, Stem("庚"), Branch("子"), Stem("戊"), Branch("戌"))


def test_surge_month_frequency_is_measured() -> None:
    """60갑자 × 10일간 × 12달 전수 — 190/7,200(2.64%). 규칙이 바뀌면 이 수가 바뀐다."""
    total = sum(
        len(S.surge_months(dm, *ganzi_from_index(i))) for i in range(60) for dm in Stem
    )
    assert total == 190


def test_surge_passed_uses_solar_term_order() -> None:
    months = S.surge_months(Stem("戊"), *_BYEONGO)
    assert not S.surge_passed(Branch("酉"), months) and not S.surge_passed(Branch("戌"), months)
    assert S.surge_passed(Branch("亥"), months) and S.surge_passed(Branch("丑"), months)
    assert not S.surge_passed(Branch("子"), [])  # 쏠림 달이 없는 해
    # 두 달인 해는 마지막 달까지 지나야 지난 것이다.
    two = S.surge_months(Stem("戊"), *_JEONGMI)
    assert not S.surge_passed(Branch("未"), two) and S.surge_passed(Branch("申"), two)


# ── 올해 패널·요약 ──────────────────────────────────────────────────────────


def test_year_panel_carries_surge_line_in_past_form_after_the_month() -> None:
    flow = _year_flow(_FROM, "무")
    assert flow.phase is not None
    line = flow.phase[-1]
    assert line.startswith("올해 가운데 10월은 ") and "달이었어요." in line  # 12월 — 이미 지났다
    assert "몸이 아프거나 의욕이 바닥나고" in line
    fire = _year_flow(_FROM, "병").phase
    assert fire is not None and fire[-1].startswith("올해 가운데 6월은 ")
    assert "고집과 사람 문제" in fire[-1]
    # 반례: 쏠림 달이 없는 일간은 줄이 늘지 않는다(가장 강한 때 + 전환 두 줄).
    wood = _year_flow(_FROM, "갑").phase
    assert wood is not None and len(wood) == 2 and "가운데" not in " ".join(wood)


def test_year_panel_surge_line_is_present_tense_before_and_during_the_month() -> None:
    # 10/20(戊戌월)은 단식 층이 없던 계약 날짜라 현재 사전을 직접 넣어 본다.
    simple, layer = _layers(_FROM)
    flows = L.year_flow(M.build_day_context(_OCT), simple, layer)
    now = next(f for f in flows if f.day_stem_ko == "기").phase
    assert now is not None and "10월은" in now[-1] and "달이에요." in now[-1]
    assert "달이었어요." not in now[-1]  # 반례: 그 달 안에서는 과거형이 아니다
    # 丙·丁 일간의 6월은 10월 시점에 이미 지났다 — 일간마다 따로 판정한다.
    fire = next(f for f in flows if f.day_stem_ko == "정").phase
    assert fire is not None and "6월은" in fire[-1] and "달이었어요." in fire[-1]


def test_past_contract_panel_is_unchanged() -> None:
    old = _year_flow(_BEFORE, "무")
    assert old.phase is not None and len(old.phase) == 2
    assert not any("많은 명식이면" in c and "눌러요" in c for c in old.conditions)


def test_year_brief_timeline_gets_short_surge_sentence() -> None:
    simple, layer = _layers(_FROM)
    brief = F.load_flow_brief()
    ctx = M.build_day_context(_FROM)
    earth = F.year_brief(Stem("戊"), ctx, simple, layer, brief).timeline
    assert earth[-1] == "10월은 몸과 의욕이 가장 처지기 쉬운 달이었어요."
    fire = F.year_brief(Stem("丁"), ctx, simple, layer, brief).timeline
    assert fire[-1] == "6월은 사람 문제로 가장 헛돌기 쉬운 달이었어요."
    # 반례: 쏠림 달이 없는 일간은 종전 두 줄.
    metal = F.year_brief(Stem("庚"), ctx, simple, layer, brief).timeline
    assert len(metal) == 2 and "처지기" not in " ".join(metal)


# ── 이번 달 공통 줄·세운×월운 연결 ──────────────────────────────────────────


def test_month_panel_uses_surge_sentence_instead_of_link() -> None:
    simple, layer = _layers(_FROM)
    ctx = M.build_day_context(_OCT)
    assert (ctx.year_stem, ctx.year_branch, ctx.month_stem, ctx.month_branch) == (
        "丙", "午", "戊", "戌",
    )
    earth = L._stem_common_line(Stem("戊"), ctx, layer, simple)
    assert layer["year_surge"]["인성"] in earth
    assert layer["year_link"]["인성>비겁"] not in earth  # 원문과 반대 방향이던 문장
    # 반례: 같은 달이라도 다른 일간은 종전 규칙(겹침 또는 연결 문장).
    metal = L._stem_common_line(Stem("庚"), ctx, layer, simple)
    assert layer["year_surge"]["인성"] not in metal and layer["year_surge"]["비겁"] not in metal
    # 반례: 이전 계약 사전으로는 종전 연결 문장이 나온다.
    old_s, old_m = _layers(_BEFORE)
    assert old_m["year_link"]["인성>비겁"] in L._stem_common_line(Stem("戊"), ctx, old_m, old_s)


def test_year_month_link_surge_and_fallback() -> None:
    _simple, layer = _layers(_FROM)
    dm, (y_stem, y_branch) = Stem("戊"), _BYEONGO
    got = S.year_month_link(dm, y_stem, Stem("戊"), Branch("戌"), layer, year_branch=y_branch)
    assert got == S.link_scoped(layer["year_surge"]["인성"])
    assert got is not None and "이 해" in got and "이 달" in got and "올해" not in got
    # 세운 지지를 모르는 호출은 종전 문장(관계를 지어내지 않는다).
    assert S.year_month_link(dm, y_stem, Stem("戊"), Branch("戌"), layer) == S.link_scoped(
        layer["year_link"]["인성>비겁"]
    )
    # 반례: 己亥월은 쏠림 달이 아니라 종전 연결 문장이다.
    assert S.year_month_link(
        dm, y_stem, Stem("己"), Branch("亥"), layer, year_branch=y_branch,
    ) == S.link_scoped(layer["year_link"]["인성>비겁"])


def test_report_month_lines_carry_surge_sentence_once() -> None:
    lines = S.year_month_simple_lines(
        "戊", [("2026-09", "丁酉"), ("2026-10", "戊戌"), ("2026-11", "己亥")],
        past_before="2026-12",
    )
    surge = [ln for ln in lines if ln.startswith("- 2026-10:")]
    assert len(surge) == 1 and "가장 쉬운 달이었어요" in surge[0]


# ── 채팅·테마 연 문단 ───────────────────────────────────────────────────────


def test_chat_year_paragraph_mentions_surge_month() -> None:
    simple, layer = _layers(_FROM)
    after = S.simple_reference_line(
        "戊", "丙午", "year", simple, layer, year=2026, today=dt.date(2026, 12, 9),
    )
    assert "이 해 가운데 10월은" in after and "없는 달이었어요." in after
    before = S.simple_reference_line(
        "戊", "丙午", "year", simple, layer, year=2026, today=dt.date(2026, 9, 1),
    )
    assert "이 해 가운데 10월은" in before and "없는 달이에요." in before
    nxt = S.simple_reference_line(
        "己", "丁未", "year", simple, layer, year=2027, today=dt.date(2026, 12, 9),
    )
    assert "이 해 가운데 6·7월은" in nxt and "없는 달이에요." in nxt
    # 반례: 쏠림 달이 없는 일간·해에는 문장이 없다.
    none = S.simple_reference_line(
        "甲", "丙午", "year", simple, layer, year=2026, today=dt.date(2026, 12, 9),
    )
    assert "가운데" not in none
    # 지난 해 전체를 묻는 문단은 문단 전체가 과거형이다(현재형 잔류 없음).
    past = S.simple_reference_line("戊", "丙午", "year", simple, layer, past=True, year=2026)
    assert "없는 달이었어요." in past and "없는 달이에요." not in past


# ── 조건 줄 ─────────────────────────────────────────────────────────────────


def test_panel_condition_lists_every_health_part_for_fire_over_metal() -> None:
    simple = _layers(_FROM)[0]
    lines = S.year_condition_lines(Stem("甲"), *_BYEONGO, simple)
    over = next(ln for ln in lines if "눌러요" in ln)
    assert over.startswith("금(쇠) 기운이 많은 명식이면 올해 들어오는 화(불) 기운이")
    # 필요한 기운이어도 과하게 누르면 — 원문 '화용신인데 왜 이래요'
    assert "용신·희신이어도" in over
    for part in _HEALTH_PARTS:
        assert part in over, part
    assert "일간은" not in over  # 반례: 木 일간에는 강조 문장이 없다
    feed = next(ln for ln in lines if "더 키워요" in ln)
    assert feed.startswith("토(흙) 기운이 많은 명식이면 올해 들어오는 화(불) 기운이")
    assert not any(part in feed for part in ("허리", "갑상선", "심혈관"))


@pytest.mark.parametrize("stem", ["戊", "己", "庚", "辛"])
def test_earth_and_metal_day_masters_get_focus_sentence(stem: str) -> None:
    simple = _layers(_FROM)[0]
    over = next(
        ln for ln in S.year_condition_lines(Stem(stem), *_BYEONGO, simple) if "눌러요" in ln
    )
    assert f"({stem}) 일간은 이 부위들과 정신 건강을 특히 더 살피세요." in over


def test_health_parts_only_for_the_source_pair() -> None:
    """원문은 火→金 조합만 말했다 — 다른 조합에는 부위를 적지 않는다."""
    simple = _layers(_FROM)[0]
    lines = S.year_condition_lines(Stem("庚"), Stem("甲"), Branch("子"), simple)  # 木·水 해
    over = next(ln for ln in lines if "눌러요" in ln)
    assert over.startswith(
        "토(흙)·화(불) 기운이 많은 명식이면 올해 들어오는 목(나무)·수(물) 기운이"
    )
    assert not any(part in over for part in _HEALTH_PARTS)
    # 丁未(火·土): 누르는 쪽 금·수(부위 문장 있음), 키우는 쪽은 土→金 만 — 火→土 는 그 해에 함께
    # 들어오는 기운이라 '이미 많은 기운' 줄이 다룬다.
    lines = S.year_condition_lines(Stem("甲"), *_JEONGMI, simple)
    over = next(ln for ln in lines if "눌러요" in ln)
    assert over.startswith("금(쇠)·수(물) 기운이 많은 명식이면") and "갑상선" in over
    feed = next(ln for ln in lines if "더 키워요" in ln)
    assert feed.startswith("금(쇠) 기운이 많은 명식이면 올해 들어오는 토(흙) 기운이")


def test_chat_hits_only_for_engine_confirmed_excess() -> None:
    hit = S.year_condition_hits(Stem("庚"), *_BYEONGO, excessive_elements=["金"])
    assert len(hit) == 1
    assert hit[0].startswith("이 명식은 금(쇠) 기운이 많아, 이 해 들어오는 화(불) 기운이")
    for part in _HEALTH_PARTS:
        assert part in hit[0], part
    assert "경(庚) 일간은" in hit[0]
    male = S.year_condition_hits(Stem("庚"), *_BYEONGO, excessive_elements=["金"], male=True)
    assert "자궁" not in male[0] and "유방" not in male[0] and "여성 질환" not in male[0]
    assert "방광" in male[0] and "갑상선" in male[0] and "정신 건강" in male[0]
    fed = S.year_condition_hits(Stem("戊"), *_BYEONGO, excessive_elements=["土"])
    assert len(fed) == 1 and "더 키워요" in fed[0]
    assert fed[0].startswith("이 명식은 토(흙) 기운이 많아,")
    # 반례: 그 해 기운과 무관한 과다(木)·과다 없음은 줄이 없다.
    assert S.year_condition_hits(Stem("庚"), *_BYEONGO, excessive_elements=["木"]) == []
    assert S.year_condition_hits(Stem("庚"), *_BYEONGO) == []
    # 반례: 그 해에 함께 들어오는 기운(火)의 과다는 종전 '이미 많아' 줄 하나뿐이다.
    same = S.year_condition_hits(Stem("庚"), *_BYEONGO, excessive_elements=["火"])
    assert len(same) == 1 and "이미 많아" in same[0]


# ── 문체 전용 ───────────────────────────────────────────────────────────────


def test_board_cards_unchanged_by_this_revision() -> None:
    """같은 날을 이전 사전으로 계산해도 카드의 사건·확률·로또·장소·헤드라인이 같다."""
    ctx = M.build_day_context(_FROM)
    new = compute_board_v2(ctx, M.load_daily_dicts_for(_FROM))
    old = compute_board_v2(ctx, M.load_daily_dicts_for(_BEFORE))
    for a, b in zip(new.fortunes, old.fortunes, strict=True):
        assert a.headline == b.headline
        assert [(e.event_key, e.probability) for e in a.events] == [
            (e.event_key, e.probability) for e in b.events
        ]
        assert a.lotto_phrase == b.lotto_phrase and a.lucky_place == b.lucky_place
    assert new.year_flow != old.year_flow  # 반례: 패널 문장은 실제로 달라졌다
