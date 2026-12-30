"""단식 문장 원문 재대조 — 10월 구절을 해 전체에서 분리 · 다섯 묶음 원문 장면.

docs/17 §46, dict.v1.27.

2026-12-09 데굴님 "특히 토일간의 경우 10월에만 단절 멘트가 있었는데 해 전체에 적용해 버렸더라고?" →
"모든 내용에 대해 검수해." → "모두 진행하고 3번도 그렇게 해."(카드 조언 줄은 12/10 보드부터) →
"나머지 네 묶음의 십성 장면도 맞춰줘야지 당연히. 천간합이 걸린 일주도 반영해서 개선해줘."

원문 토 일간 줄은 두 부분이다 — 해 전체(게으르게 쉬기만 하며 허송세월, 또는 사람 때문에 힘듦)와
10월(아팠거나 게으름 최고조, 하던 일이 갑자기 정지). 12/8 검수는 11/27 톤 개정 문장('단절이나 중단이
찾아오는 해')을 기간 구분 없이 남겼고, 같은 낱말이 강조·연결·전환·여러 해 흐름·십성 장면으로
퍼져 있었다.

지키는 것: ① 버전 경계(12/9 보드는 종전 계약) ② 정지·단절 낱말은 쏠림 달 문장에만 ③ 다섯 묶음의 같은
군 문장이 원문 장면을 말한다 ④ 같은 군 날의 조언 줄(강조 + 일 장면)이 이어 읽힌다 ⑤ 쏠림 달이 있는
해는 '가장 강한 때' 를 쓰지 않는다 ⑥ 고친 범위·텍스트 정책 ⑦ 문체 전용(카드 판정 불변) ⑧ 네 묶음의
십성 장면이 원문 장면을 말한다 ⑨ 강조 문장이 붙는 날의 천간합·내 일주 문장이 이어 읽힌다.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterator

import pytest

from saju_api.services import daily_fortune_polish as polish
from saju_engines import daily_flow_brief as F
from saju_engines import daily_ilju_fortune as M
from saju_engines import daily_month_layer as L
from saju_engines import simple_reading as S
from saju_engines.daily_fortune_v2 import compute_board_v2
from saju_shared_types.daily_fortune import (
    DICT_VERSION,
    DICT_VERSION_BEFORE_SOURCE_RECHECK,
    SOURCE_RECHECK_EFFECTIVE_FROM,
    DailyYearStemFlow,
    active_dict_version,
)
from saju_shared_types.enums import Branch, Stem

_FROM = SOURCE_RECHECK_EFFECTIVE_FROM  # 2026-12-10 — 丙午년 庚子월
_BEFORE = _FROM - dt.timedelta(days=1)
_HANJA = re.compile(r"[一-鿿]")
_LEAD = "천간과 지지가 같은 성격의 글자라"
#: 하던 일이 서는 쪽 낱말 — 원문에서는 10월(쏠림 달)에만 나온다.
_STOP = re.compile(r"멈추|멈춰|멈춤|멈출|멈춘|끊기|끊겨|끊긴|끊어|중단|단절|정지")
_GROUPS = ("비겁", "식상", "재성", "관성", "인성")
_RESOURCE_GODS = ("편인", "정인")


def _layers(d: dt.date) -> tuple[dict, dict]:
    t = M.load_daily_dicts_for(d).templates
    return t["simple_layer"], t["month_layer"]


def _walk(value: object, path: str = "") -> Iterator[tuple[str, str]]:
    """사전의 문장 전부 — (경로, 문장). 주석 키(note·decision_ref)는 건너뛴다."""
    if isinstance(value, dict):
        for key, child in value.items():
            if key in ("note", "decision_ref", "since"):
                continue
            yield from _walk(child, f"{path}/{key}")
    elif isinstance(value, list):
        for i, child in enumerate(value):
            yield from _walk(child, f"{path}[{i}]")
    elif isinstance(value, str):
        yield path, value


def _year_flow(d: dt.date, stem_ko: str) -> DailyYearStemFlow:
    simple, layer = _layers(d)
    flows = L.year_flow(M.build_day_context(d), simple, layer)
    return next(f for f in flows if f.day_stem_ko == stem_ko)


# ── 버전 경계 ───────────────────────────────────────────────────────────────


def test_version_boundary_starts_on_dec_10_board() -> None:
    assert DICT_VERSION == "dict.v1.29" and DICT_VERSION_BEFORE_SOURCE_RECHECK == "dict.v1.26"
    assert _FROM == dt.date(2026, 12, 10)
    assert active_dict_version(_FROM) == "dict.v1.27"
    assert active_dict_version(_BEFORE) == "dict.v1.26"  # 12/9 보드는 이미 생성됐다
    new_s, old_s = _layers(_FROM)[0], _layers(_BEFORE)[0]
    assert "year_phase_peak_soft" in new_s and "year_phase_peak_soft" not in old_s
    # 반례: 이전 계약은 종전 문장 그대로다.
    assert "단절이나 중단" in old_s["year_tone"]["인성+인성"]
    assert "끊기거나 멈춰 서기" in old_s["day_same_group"]["인성"]


def test_changed_scope_is_pinned() -> None:
    """고친 문장 수를 고정한다 — 다른 문장이 함께 바뀌면 여기서 걸린다."""
    (new_s, new_m), (old_s, old_m) = _layers(_FROM), _layers(_BEFORE)
    new = dict(_walk({"simple_layer": new_s, "month_layer": new_m}))
    old = dict(_walk({"simple_layer": old_s, "month_layer": old_m}))
    added = set(new) - set(old)
    assert "/simple_layer/year_phase_peak_soft" in added
    rest = added - {"/simple_layer/year_phase_peak_soft"}
    assert len(rest) == 9 and all(
        p.startswith(("/month_layer/stem_hap_same/", "/month_layer/own_pillar_same[")) for p in rest
    )
    assert not set(old) - set(new)
    changed = sorted(p for p in old if new[p] != old[p])
    by_table: dict[str, int] = {}
    for path in changed:
        table = "/".join(path.split("/")[1:3])
        by_table[table] = by_table.get(table, 0) + 1
    assert by_table == {
        "simple_layer/year_tone": 8,
        "simple_layer/year_same_group": 5,
        "simple_layer/month_same_group": 5,
        "simple_layer/day_same_group": 5,
        "simple_layer/strong_month": 5,
        "simple_layer/season_tone": 5,
        "simple_layer/year_phase_turn": 5,
        "simple_layer/god_scene": 25,
        "simple_layer/ilju_seat": 16,
        "month_layer/year_surge": 2,
        "month_layer/year_link": 15,
        "month_layer/day_scene": 11,
    }
    # 반례: 쏠림 달 문장(원문의 10월)과 손대지 않기로 한 표는 그대로다.
    for name in ("year_surge", "year_surge_brief", "year_cond", "year_ilju", "luck_sinsal"):
        assert new_s[name] == old_s[name], name
    kept = ("month_tone", "month_action", "year_overlap", "stem_stage", "stem_hap", "own_pillar")
    for name in kept:
        assert new_m[name] == old_m[name], name


def test_changed_sentences_pass_text_policy() -> None:
    (new_s, new_m), (old_s, old_m) = _layers(_FROM), _layers(_BEFORE)
    new = dict(_walk({"simple_layer": new_s, "month_layer": new_m}))
    old = dict(_walk({"simple_layer": old_s, "month_layer": old_m}))
    for path, sentence in new.items():
        if old.get(path) == sentence:
            continue
        assert not _HANJA.search(sentence), (path, sentence)
        assert not any(word in sentence for word in polish._FORBIDDEN), (path, sentence)
        assert not any(g in sentence for g in S.GROUPS), (path, sentence)  # 용어 비노출(§3)


# ── 정지·단절은 쏠림 달(원문의 10월) 문장에만 ───────────────────────────────


def test_stop_words_only_in_surge_month_sentences() -> None:
    simple, month = _layers(_FROM)
    year_wide: list[tuple[str, str]] = [
        ("year_tone", simple["year_tone"]["인성+인성"]),
        *((f"{h}_same_group", simple[f"{h}_same_group"]["인성"]) for h in S.HORIZONS),
        ("strong_month", simple["strong_month"]["인성"]),
        ("season_tone", simple["season_tone"]["인성"]),
        *((f"year_link/{k}", v) for k, v in month["year_link"].items() if "인성" in k),
        *((f"year_phase_turn/{k}", v) for k, v in simple["year_phase_turn"].items() if "인성" in k),
        *(
            (f"god_scene/{god}/{axis}", text)
            for god in _RESOURCE_GODS for axis, text in simple["god_scene"][god].items()
        ),
        *(
            (f"ilju_seat/{seat}/{god}", simple["ilju_seat"][seat][god])
            for seat in _GROUPS for god in _RESOURCE_GODS
        ),
        *((f"day_scene[{i}]", s) for i, s in enumerate(month["day_scene"]["인성+인성"])),
    ]
    for where, sentence in year_wide:
        assert not _STOP.search(sentence), (where, sentence)
    # 이번 달 쏠림 문장: 올해를 가리키는 앞 구절에는 없고, 그 달을 말하는 뒤 구절에만 있다.
    lead, _sep, body = month["year_surge"]["인성"].partition(" 위에 ")
    assert lead == "올해 늘어지는 흐름" and not _STOP.search(lead)
    assert "하던 일이 갑자기 멈추기" in body and "몸이 아프거나" in body
    # 반례: 원문의 10월 문장은 정지·아픔을 그대로 말한다.
    assert "하던 일이 갑자기 멈출 수 있어요" in simple["year_surge"]["인성"]
    assert "몸이 아프거나 의욕이 바닥나고" in simple["year_surge"]["인성"]


def test_earth_year_panel_no_longer_says_cutoff() -> None:
    """토 일간 올해 패널 — 결론·강조·여러 해 흐름·전환 줄에 정지가 없고 10월 줄에만 있다."""
    simple, layer = _layers(_FROM)
    for stem_ko in ("무", "기"):
        flow = _year_flow(_FROM, stem_ko)
        assert flow.tone.startswith("의욕이 꺼져 쉬기만 하다 시간을 흘려보내기 쉬운 해예요.")
        assert "사람 때문에 힘든 일" in flow.tone
        assert flow.emphasis is not None and flow.phase is not None and flow.span is not None
        for text in (flow.tone, flow.emphasis, flow.span, *flow.points, *flow.phase[:-1]):
            assert not _STOP.search(text), (stem_ko, text)
        assert "10월은" in flow.phase[-1] and _STOP.search(flow.phase[-1])
    ctx = M.build_day_context(_FROM)
    brief = F.year_brief(Stem("己"), ctx, simple, layer, F.load_flow_brief())
    assert brief.headline == "의욕이 꺼져 쉬기만 하다 시간을 흘려보내기 쉬운 해예요."
    # 요약 칩 사전은 날짜로 갈리지 않는다. 1.0.3(docs/17 §54)의 편인·사람 칩 "말없이 끊어
    # 사람이 줄어요"는 내가 연락을 끊는 쪽(관계)이라, 이 절이 막는 '하던 일의 정지'가 아니다.
    for chip in brief.chips:
        watch = chip.watch.replace("말없이 끊어", "") if chip.axis == "사람" else chip.watch
        assert not _STOP.search(chip.good) and not _STOP.search(watch), chip
    assert any(c.axis == "사람" and "말없이 끊어" in c.watch for c in brief.chips)


def test_month_link_for_earth_stem_says_slack_not_cutoff() -> None:
    simple, layer = _layers(_FROM)
    ctx = M.build_day_context(_FROM)  # 丙午년 庚子월 — 己 일간에게 식상 달
    line = L._stem_common_line(Stem("己"), ctx, layer, simple)
    assert layer["year_link"]["인성>식상"] in line
    assert "의욕이 꺼지고 늘어지는 흐름이라" in line and not _STOP.search(
        layer["year_link"]["인성>식상"]
    )


# ── 다섯 묶음: 원문 장면 ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("pair", "must", "must_not"),
    [
        # 무·기(해 전체): 쉬기만 하며 허송세월 / 사람 때문에 힘듦 — 정지·아픔은 10월
        (
            "인성+인성",
            ("쉬기만 하다 시간을 흘려보내", "사람 때문에"),
            ("단절", "중단", "몸이 아파"),
        ),
        ("식상+식상", ("후회", "갈피", "내 말과 행동", "오해"), ("박차고",)),
        # 경·신: 첫머리는 일 몰림·구설 — '내 뜻과 무관하게 … 통제'는 원문에 없다
        (
            "관성+관성",
            ("구설", "일이 몰리", "몸이 아플", "남자 문제", "연애·결혼", "법적 문제"),
            ("통제", "내 뜻과 무관"),
        ),
        ("비겁+비겁", ("사람 때문에 고달프", "빠져나가", "성과"), ()),
        ("재성+재성", ("돈 욕심", "몰리", "놀고 어울리는"), ("들어오는 돈이 커지",)),
    ],
)
def test_same_group_year_tone_matches_source(
    pair: str, must: tuple[str, ...], must_not: tuple[str, ...],
) -> None:
    sentence = _layers(_FROM)[0]["year_tone"][pair]
    for word in must:
        assert word in sentence, (pair, word)
    for word in must_not:
        assert word not in sentence, (pair, word)


def test_metal_year_headline_is_work_and_gossip() -> None:
    simple, layer = _layers(_FROM)
    ctx = M.build_day_context(_FROM)
    brief = F.year_brief(Stem("庚"), ctx, simple, layer, F.load_flow_brief())
    assert brief.headline == "직장에서 일이 몰리고 구설에 오르기 쉬운 해예요."


@pytest.mark.parametrize(
    ("group", "must"),
    [
        ("비겁", ("사람 때문에",)),
        ("식상", ("갈피를 못 잡",)),
        ("재성", ("돈이 나가",)),
        ("관성", ("일이 몰리",)),
        ("인성", ("의욕이 꺼",)),
    ],
)
def test_same_group_emphasis_matches_source(group: str, must: tuple[str, ...]) -> None:
    simple = _layers(_FROM)[0]
    for horizon in S.HORIZONS:
        sentence = simple[f"{horizon}_same_group"][group]
        assert _LEAD in sentence, (horizon, group)
        for word in must:
            assert word in sentence, (horizon, group, word)
        # 원문에 없던 말 — 돈이 는다·다툼과 경쟁·틀을 깬다·통제
        for word in ("불어나", "다툼", "경쟁", "틀을 깨", "통제", "세게 와"):
            assert word not in sentence, (horizon, group, word)


def test_year_wide_tables_drop_words_the_source_never_said() -> None:
    simple, month = _layers(_FROM)
    banned = (
        "불어난", "불어나요", "사람과 부딪치는", "사람과 부딪치며", "사람과 부딪친",
        "몫을 두고 부딪", "사람과 겨루", "통제", "틀을 깨",
    )
    tables = {
        "year_link": month["year_link"],
        "year_surge": month["year_surge"],
        "season_tone": simple["season_tone"],
        "strong_month": simple["strong_month"],
        "year_phase_turn": simple["year_phase_turn"],
    }
    for name, table in tables.items():
        for key, sentence in table.items():
            for word in banned:
                assert word not in sentence, (name, key, word)
    # 원문 방향과 반대이던 연결 문장('멈춰 선 동안 채운 것이 … 돌아와요')이 바뀌었다.
    assert "채운 것" not in month["year_link"]["인성>비겁"]
    assert "사람 때문에 지치기 쉬워요" in month["year_link"]["인성>비겁"]
    # 반례: 달끼리 부딪치는 관계를 말하는 문장의 '부딪치기'는 그대로다(해 전체 묘사가 아니다).
    assert "정면으로 부딪치기 쉬워요" in month["year_link"]["식상>관성"]


def test_span_line_reads_naturally_with_new_season_tones() -> None:
    flow = _year_flow(_FROM, "기")
    assert flow.span == (
        "2022년부터 3년은 일과 책임에 눌리는 흐름이었고, 올해는 2025년부터 이어진 의욕이 꺼지고 "
        "늘어지는 흐름의 두 번째 해예요."
    )


# ── 네 묶음의 십성 장면 ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("god", "axis", "must"),
    [
        # 병·정: 사람 때문에 고달픔 / 돈 까먹음 / 애써도 성과 없음
        ("비견", "사람", ("사람 때문에 고달파",)),
        ("비견", "일", ("성과가 잡히지 않",)),
        ("겁재", "사람", ("사람 때문에 지치",)),
        ("겁재", "돈", ("내 몫부터 떼어 두면", "돌아오기 어려워")),
        ("겁재", "일", ("성과 없이",)),
        # 갑·을: 벌이고 후회 / 갈피를 못 잡음 / 내 말과 행동 때문에 오해
        ("식신", "일", ("갈피를 못 잡",)),
        ("식신", "사람", ("말과 행동", "오해")),
        ("상관", "일", ("벌여 놓으면", "후회")),
        ("상관", "사람", ("말과 행동", "오해")),
        # 임·계: 돈 욕심에 일 벌여 돈 나감 / 일이 몰림 / 놀러 나가 쓰는 돈
        ("편재", "돈", ("돈 욕심", "돈이 크게 나가")),
        ("편재", "일", ("일이 한꺼번에 몰려",)),
        ("편재", "사람", ("놀고 어울리는",)),
        ("정재", "돈", ("나가는 돈이 커져",)),
        ("정재", "일", ("일에 깔려",)),
        # 경·신: 직장 구설 / 일 많음 / 몸 아픔 / 연애·결혼
        ("편관", "일", ("한꺼번에 몰려", "구설")),
        ("편관", "몸", ("몸이 아프기 쉬워",)),
        ("편관", "사람", ("입에 오르내리",)),
        ("정관", "일", ("구설",)),
        ("정관", "사람", ("구설",)),
        ("정관", "연애", ("결혼",)),
    ],
)
def test_god_scene_carries_source_scenes(god: str, axis: str, must: tuple[str, ...]) -> None:
    sentence = _layers(_FROM)[0]["god_scene"][god][axis]
    for word in must:
        assert word in sentence, (god, axis, word)


def test_god_scene_and_chips_drop_words_the_source_never_said() -> None:
    simple = _layers(_FROM)[0]
    brief = F.load_flow_brief()
    banned = ("불어나", "경쟁자", "틀을 깨", "통제", "제지", "승부의 기회")
    for god, cells in simple["god_scene"].items():
        for axis, sentence in cells.items():
            for word in banned:
                assert word not in sentence, (god, axis, word)
    for god, cells in brief["chips"].items():
        for axis, chip in cells.items():
            for word in banned:
                assert word not in chip["good"] and word not in chip["watch"], (god, axis, word)
    # 반례: 이전 계약의 돈 칸은 '불어난다'고 했다(원문은 돈이 나가는 해).
    assert "불어나" in _layers(_BEFORE)[0]["god_scene"]["편재"]["돈"]


def test_water_year_panel_chips_no_longer_say_money_grows() -> None:
    simple, layer = _layers(_FROM)
    ctx = M.build_day_context(_FROM)
    chips = F.year_brief(Stem("壬"), ctx, simple, layer, F.load_flow_brief()).chips
    money = next(c for c in chips if c.axis == "돈")
    assert (money.good, money.watch) == ("한도 정하면 남아요", "욕심대로 벌이면 나가요")


# ── 같은 군 날의 조언 줄 ────────────────────────────────────────────────────


@pytest.mark.parametrize("group", _GROUPS)
def test_same_group_day_scene_follows_the_emphasis(group: str) -> None:
    simple, month = _layers(_FROM)
    lead = simple["day_same_group"][group]
    scenes = month["day_scene"][f"{group}+{group}"]
    assert len(scenes) == 3 and lead.endswith("날이에요.")
    for scene in scenes:
        # 강조 문장이 '… 날이에요.'로 끝나므로 뒤 문장이 다시 '날이에요'로 시작하지 않는다.
        assert "날이에요" not in scene, (group, scene)


def test_resource_day_scene_does_not_tell_to_put_things_off() -> None:
    """원문은 미루는 것이 문제다 — 뒤 문장이 '미뤄도 돼요'라고 권하지 않는다."""
    simple, month = _layers(_FROM)
    assert "할 일을 미루기 쉬운 날이에요." in simple["day_same_group"]["인성"]
    for scene in month["day_scene"]["인성+인성"]:
        assert "미뤄도" not in scene and "산책" not in scene, scene
        assert scene.endswith("세요."), scene
    # 반례: 이전 계약은 '미뤄도' 를 권했다.
    old = _layers(_BEFORE)[1]["day_scene"]["인성+인성"]
    assert any("미뤄도" in scene for scene in old)


def test_board_advice_on_a_same_group_day() -> None:
    """천간·지지가 같은 성격인 날의 실제 보드 — 己 일주 조언 줄이 새 문장으로 이어진다."""
    day = next(
        d for d in (_FROM + dt.timedelta(days=i) for i in range(61))
        if (c := M.build_day_context(d)).day_stem + c.day_branch in ("丙午", "丁巳")
    )
    dicts = M.load_daily_dicts_for(day)
    simple, month = dicts.templates["simple_layer"], dicts.templates["month_layer"]
    lead = simple["day_same_group"]["인성"]
    board = compute_board_v2(M.build_day_context(day), dicts)
    cards = [f for f in board.fortunes if f.ilju.startswith("己")]
    assert len(cards) == 6
    for card in cards:
        assert card.advice is not None and card.advice.startswith(lead + " "), card.advice
        rest = card.advice[len(lead) + 1:]
        assert any(rest.startswith(s) for s in month["day_scene"]["인성+인성"]), card.advice
        assert "끊기" not in card.advice and "산책" not in card.advice


def _first_day(ganji: str) -> dt.date:
    """경계일부터 60일 안에서 일진이 그 간지인 첫 날."""
    return next(
        d for d in (_FROM + dt.timedelta(days=i) for i in range(61))
        if (c := M.build_day_context(d)).day_stem + c.day_branch == ganji
    )


def _advice(ilju: str, day: dt.date, layers: tuple[dict, dict] | None = None) -> str:
    simple, layer = layers or _layers(day)
    return L.day_advice(
        Stem(ilju[0]), Branch(ilju[1]), M.build_day_context(day), layer, None, "", None, simple,
    )


def test_stem_combination_line_follows_the_emphasis() -> None:
    """강조 문장이 붙는 날의 천간합 일주 — 이음 문장을 쓰고 '날이에요' 가 두 번 나오지 않는다."""
    day = _first_day("己未")  # 甲 일간에게 천간·지지 모두 재성, 甲己 합
    simple, layer = _layers(day)
    lead = simple["day_same_group"]["재성"]
    for branch in ("子", "寅", "辰", "午", "申", "戌"):
        advice = _advice(f"甲{branch}", day)
        assert advice.startswith(lead + " ")
        assert advice[len(lead) + 1:] in layer["stem_hap_same"]["재성"], advice
        assert advice.count("날이에요") == 1
    # 己 일간에게 甲寅일은 천간·지지 모두 관성, 甲己 합 — 관성 이음 문장.
    wood = _first_day("甲寅")
    officer = _advice("己巳", wood)
    # 강조 문장은 그 날의 사전에서 읽는다 — 12/12 부터 머리 구절이 빠진 v1.28 이다(docs/17 §48).
    wood_simple, wood_layer = _layers(wood)
    assert officer.startswith(wood_simple["day_same_group"]["관성"] + " ")
    assert officer.split("날이에요. ", 1)[1] in wood_layer["stem_hap_same"]["관성"]
    # 반례: 강조 문장이 없는 날의 천간합은 종전 문장이다(甲午일 — 己 일간에게 관성 + 인성).
    plain = _advice("己巳", _first_day("甲午"))
    assert plain in layer["stem_hap"]
    # 반례: 이전 계약 사전에는 이음 문장이 없어 종전 문장이 강조 뒤에 온다.
    old = _advice("甲子", day, _layers(_BEFORE))
    assert old.split("날이에요. ", 1)[1] in _layers(_BEFORE)[1]["stem_hap"]


def test_own_pillar_line_follows_the_emphasis() -> None:
    day = _first_day("己未")
    simple, layer = _layers(day)
    advice = _advice("己未", day)
    assert advice.startswith(simple["day_same_group"]["비겁"] + " ")
    assert advice[len(simple["day_same_group"]["비겁"]) + 1:] in layer["own_pillar_same"]
    assert "내 일주의 날이기도 해요." in advice and "오늘은 60일 만에" not in advice
    # 반례: 강조 문장이 없는 내 일주 날(甲子 — 천간 비겁, 지지 인성)은 종전 문장이다.
    plain_day = _first_day("甲子")
    assert _advice("甲子", plain_day) in _layers(plain_day)[1]["own_pillar"]


# ── 쏠림 달이 있는 해의 '강한 때' ───────────────────────────────────────────


def test_peak_line_drops_superlative_when_year_has_surge_month() -> None:
    earth = _year_flow(_FROM, "기").phase
    assert earth is not None and earth[0] == "올해 흐름이 강한 때는 5~7월이었어요."
    fire = _year_flow(_FROM, "병").phase  # 丙 일간도 6월이 쏠림 달이다
    assert fire is not None and fire[0] == "올해 흐름이 강한 때는 5~7월이었어요."
    # 반례: 쏠림 달이 없는 일간은 종전 문장.
    wood = _year_flow(_FROM, "갑").phase
    assert wood is not None and wood[0] == "올해 흐름이 가장 강한 때는 5~7월이었어요."
    # 반례: 이전 계약 사전에는 새 키가 없어 종전 문장이 나온다.
    old = _year_flow(_BEFORE, "기").phase
    assert old is not None and old[0] == "올해 흐름이 가장 강한 때는 5~7월이었어요."


def test_brief_timeline_has_one_superlative_for_earth_stem() -> None:
    simple, layer = _layers(_FROM)
    ctx = M.build_day_context(_FROM)
    timeline = F.year_brief(Stem("己"), ctx, simple, layer, F.load_flow_brief()).timeline
    assert timeline[0] == "센 때는 5~7월이었어요."
    assert timeline[-1] == "10월은 몸과 의욕이 가장 처지기 쉬운 달이었어요."
    assert " ".join(timeline).count("가장") == 1
    # 반례: 쏠림 달이 없는 일간.
    metal = F.year_brief(Stem("庚"), ctx, simple, layer, F.load_flow_brief()).timeline
    assert metal[0] == "가장 센 때는 5~7월이었어요."


def test_chat_year_paragraph_uses_the_same_rule() -> None:
    simple, layer = _layers(_FROM)
    earth = S.simple_reference_line("己", "丙午", "year", simple, layer, year=2026, today=_FROM)
    assert "이 해 흐름이 강한 때는 5~7월이었어요." in earth and "가장 강한 때" not in earth
    assert "의욕이 꺼져 쉬기만 하다" in earth and "단절이나 중단" not in earth
    wood = S.simple_reference_line("甲", "丙午", "year", simple, layer, year=2026, today=_FROM)
    assert "이 해 흐름이 가장 강한 때는 5~7월이었어요." in wood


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
