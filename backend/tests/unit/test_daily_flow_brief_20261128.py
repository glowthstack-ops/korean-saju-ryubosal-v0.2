"""오늘의 운세 올해·이번 달 패널 요약 칸(docs/17 §39, 2026-11-28).

데굴님 지적: "연운과 세운이 … 한눈에 들어오지 않게 무리하게 글자수만 늘려둔 느낌" → 한 줄 결론 ·
세 칸 · 한마디만 위에 두고 나머지는 접기, "바로 적용"(연운·월운은 날짜마다 바뀌지 않는다).

성공 조건: 요약 칸이 기존 문장에서만 나온다(새 판정 없음 — 결론 줄=기존 문장, 세 칸=체감 포인트와
같은 칸) · 요약이 종전 패널보다 뚜렷이 짧다 · 놀림은 성향만(무게가 큰 십성·올해 패널은 응원만) ·
서비스가 캐시된 보드에 현재 사전의 패널을 덮되 카드는 건드리지 않는다.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

import pytest

from saju_api.services import daily_fortune_service as svc
from saju_engines import daily_flow_brief as fb
from saju_engines import daily_ilju_fortune as v1
from saju_engines import ilju_luck_relation as relation
from saju_engines import simple_reading as simple_mod
from saju_engines.dictionaries import FlowBriefFile, _lint_flow_brief
from saju_shared_types.daily_fortune import DailyFortuneBoard
from saju_shared_types.enums import Branch, Stem

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
_TODAY = date(2026, 11, 28)  # 丙午년 己亥월 — 연내 가장 센 구간(5~7월)이 지난 때
_GODS = ("비견", "겁재", "식신", "상관", "편재", "정재", "편관", "정관", "편인", "정인")


@pytest.fixture(scope="module")
def templates() -> dict:
    return v1.load_daily_dicts().templates


@pytest.fixture(scope="module")
def brief() -> dict:
    return fb.load_flow_brief()


@pytest.fixture(scope="module")
def panels(templates, brief) -> dict:
    return fb.build_current_panels(v1.build_day_context(_TODAY), templates, brief)


def _row(panels: dict, key: str, stem_ko: str):
    return next(r for r in panels[key] if r.day_stem_ko == stem_ko)


def _text_len(obj) -> int:
    """모델·목록·문자열에 든 글자 수 합(패널 분량 비교용)."""
    if isinstance(obj, str):
        return len(obj)
    if isinstance(obj, list | tuple):
        return sum(_text_len(x) for x in obj)
    if hasattr(obj, "model_dump"):
        return _text_len(list(obj.model_dump().values()))
    if isinstance(obj, dict):
        return _text_len(list(obj.values()))
    return 0


# ── 사전 검사 ────────────────────────────────────────────────────────


def _lint(data: dict) -> list[str]:
    return _lint_flow_brief(FlowBriefFile.model_validate(data), _DICTS)


def test_dictionary_passes_lint_and_covers_ten_gods(brief) -> None:
    """사전이 검사를 통과하고 십성 10 × 축 3 = 30칸, 한마디는 십성마다 응원 1개 이상."""
    assert _lint(brief) == []
    assert set(brief["chips"]) == set(_GODS) == set(brief["quips"])
    assert sum(len(cells) for cells in brief["chips"].values()) == 30
    assert all(pool["cheer"] for pool in brief["quips"].values())


@pytest.mark.parametrize(("mutate", "needle"), [
    (lambda d: d["chips"]["비견"]["일"].__setitem__("good", "비견이 힘을 줘요"), "명리 용어"),
    (lambda d: d["chips"].__setitem__("비견", {"돈": d["chips"]["비견"]["돈"],
                                              "일": d["chips"]["비견"]["일"],
                                              "사람": d["chips"]["비견"]["사람"]}), "god_axes"),
    (lambda d: d["quips"]["편관"]["tease"].append("버거운 척하는 중이에요."), "놀림을 두지 않는다"),
    (lambda d: d["quips"]["식신"]["tease"].append("해고쯤이야 하고 웃어요."), "닥치는 일"),
    (lambda d: d["quips"]["식신"]["cheer"].append("가" * 41), "자 >"),
    (lambda d: d["quips"]["식신"]["cheer"].append("{name}님은 잘해요."), "자리표시자"),
    (lambda d: d["quips"]["식신"]["cheer"].append("반드시 잘 풀려요."), "단정 어휘"),
    (lambda d: d["chips"].pop("정인"), "커버리지"),
])
def test_lint_catches_bad_entries(brief, mutate, needle: str) -> None:
    """반례 — 용어 노출·축 순서 불일치·무거운 십성 놀림·닥치는 일 놀림·길이·자리표시자·단정·누락."""
    data = json.loads(json.dumps(brief))
    mutate(data)
    errors = _lint(data)
    assert any(needle in e for e in errors), errors


# ── 요약 칸은 기존 문장에서만 나온다 ─────────────────────────────────


def test_chips_read_same_cells_as_points(templates, brief) -> None:
    """세 칸은 체감 포인트 3줄과 같은 칸(십성×축)이다 — 60간지 × 10일간 전수."""
    simple = templates["simple_layer"]
    scene = simple["god_scene"]
    for day_master in Stem:
        for stem in Stem:
            for branch in list(Branch)[list(Stem).index(stem) % 2::2]:
                sg = simple_mod.ten_god_name(day_master, stem)
                bg = simple_mod.branch_god_name(day_master, branch)
                cells = simple_mod.god_point_cells(sg, bg, simple)
                assert len({axis for _g, axis in cells}) == 3  # 같은 축이 두 번 나오지 않는다
                # 칸 선택을 함수로 꺼낸 뒤에도 체감 포인트 문장은 그대로다.
                assert simple_mod.god_points(sg, bg, simple) == tuple(scene[g][a] for g, a in cells)
                chips = fb.brief_chips(sg, bg, simple, brief)
                assert [c.axis for c in chips] == [a for _g, a in cells]
                assert [(c.good, c.watch) for c in chips] == [
                    (brief["chips"][g][a]["good"], brief["chips"][g][a]["watch"]) for g, a in cells
                ]


def test_year_brief_uses_existing_sentences(panels, templates) -> None:
    """올해 결론 줄=단식 연 문장의 첫 문장, 시기 줄=가장 센 때 + 전환 문장의 첫 문장."""
    simple = templates["simple_layer"]
    row = _row(panels, "year_flow", "기")
    b = row.brief
    assert b is not None
    assert row.tone.startswith(b.headline) and b.headline.endswith(".")
    assert b.headline == fb.first_sentence(simple["year_tone"]["인성+인성"])
    # 丙午년 己亥월 — 센 구간(5~7월)은 지났고 8월 전환. 기 일간은 그 해에 쏠림 달(10월)이 있어
    # '가장' 을 뺀다(docs/17 §46-3, dict.v1.27) — 쏠림 달이 없는 갑 일간은 '가장 센 때' 그대로다.
    assert b.timeline[0] == "센 때는 5~7월이었어요."
    assert _row(panels, "year_flow", "갑").brief.timeline[0] == "가장 센 때는 5~7월이었어요."
    turn = simple["year_phase_turn"]["인성>식상"].format(month=8)
    assert b.timeline[1] == fb.first_sentence(turn) and turn.startswith(b.timeline[1])
    assert b.action is None
    # 걸리는 것이 있는 일주만 싣고 '해당 없음' 일주는 싣지 않는다. 관계의 발현(§53 2층, 2026-12-24)
    # 부터 파·해도 걸리는 것으로 치고 문장은 칸의 첫 문장이다 — 己卯(卯午 파)·己丑(丑午 해)·
    # 己未(午未 육합).
    assert [(n.ilju, n.note) for n in b.ilju_notes] == [
        (ilju, relation.relation_line(
            Stem("己"), Branch(ilju[1]), Branch("午"), "year", with_tail=False,
        ))
        for ilju in ("己卯", "己丑", "己未")
    ]
    assert all(n.note.startswith("올해는 ") and n.note.count(".") == 1 for n in b.ilju_notes)
    assert len(row.ilju_notes) == 6  # 접힌 영역에는 종전대로 6일주 전부


def test_year_timeline_tense_follows_season(templates, brief) -> None:
    """반례 — 가장 센 구간이 아직 지나지 않은 달에는 현재형이다."""
    early = fb.build_current_panels(v1.build_day_context(date(2026, 3, 20)), templates, brief)
    assert _row(early, "year_flow", "기").brief.timeline[0] == "센 때는 5~7월이에요."
    assert _row(early, "year_flow", "갑").brief.timeline[0] == "가장 센 때는 5~7월이에요."


def test_month_brief_uses_existing_sentences(panels, templates) -> None:
    """이번 달 결론 줄=쌍 결 문장, 할 일=십성별 행동 문장 — 빠졌던 월 결 문장을 다시 쓴다."""
    layer = templates["month_layer"]
    row = _row(panels, "month_flow", "기")  # 己亥월: 천간 비견 · 지지 정재
    b = row.brief
    assert b is not None
    assert b.headline == layer["month_tone"]["비겁+재성"]
    assert b.action == layer["month_action"]["비견"]
    assert b.action in row.common  # 할 일은 종전 문단에도 있던 문장
    assert [c.axis for c in b.chips] == ["사람", "일", "돈"]
    assert b.timeline == [] and b.ilju_notes == []


def test_headlines_stay_short(templates) -> None:
    """결론 줄이 한두 줄에 들어온다 — 연 첫 문장 45자·월 결 문장 30자 이내, 마침표로 끝난다."""
    simple, layer = templates["simple_layer"], templates["month_layer"]
    for key, tone in simple["year_tone"].items():
        head = fb.first_sentence(tone)
        assert head.endswith(".") and len(head) <= 45, (key, head)
        assert head != tone  # 뒤 문장은 접힌 영역에만
    for key, tone in layer["month_tone"].items():
        assert tone.endswith(".") and len(tone) <= 30, (key, tone)


def test_brief_is_much_shorter_than_full_panel(panels) -> None:
    """요약은 종전 패널 분량의 절반에 못 미친다(10일간 전부) — 한눈에 들어오는 분량."""
    # 올해 상한 260 → 265(2026-12-30): §54 의 인성 문장 보강 뒤 戊 탭이 260자에 닿아 있었고, 편인·
    # 사람 칩을 데굴님 지정 문구(15자)로 바꾸며 261자가 됐다. 절반 미만 조건은 그대로 지킨다.
    for key, cap in (("year_flow", 265), ("month_flow", 230)):
        for row in panels[key]:
            b = row.brief
            # 화면에 보이는 분량 — 일주 줄은 내 일주 한 줄만 나오므로 가장 긴 한 줄로 센다.
            brief_len = _text_len(b.model_copy(update={"ilju_notes": []})) + max(
                (len(n.note) for n in b.ilju_notes), default=0,
            )
            if key == "month_flow":  # 이번 달은 종전 일주 줄(내 일주)을 그대로 보여 준다
                brief_len += max(len(n.note) for n in row.ilju_notes)
            full_len = _text_len(row) - _text_len(b)
            # 운 천간 역할 줄(§53, 2026-12-24)은 30자 이내 한 문장 — 상한은 그만큼만 늘린다.
            role_len = len(b.stem_role or "")
            assert role_len <= 30, (key, row.day_stem_ko, b.stem_role)
            assert brief_len <= cap + role_len, (key, row.day_stem_ko, brief_len)
            assert brief_len < full_len * 0.5, (key, row.day_stem_ko, brief_len, full_len)


# ── 한마디 ───────────────────────────────────────────────────────────


def test_year_quip_is_cheer_only_and_month_rotates(templates, brief) -> None:
    """올해 패널은 응원만, 이번 달은 놀림·응원을 날짜로 돌려 쓴다 — `{when}` 은 남지 않는다."""
    seen_month: set[str] = set()
    for offset in range(8):
        day = _TODAY + timedelta(days=offset)
        for god in _GODS:
            pool = brief["quips"][god]
            year_line = fb.pick_quip(god, "year", day, brief)
            assert year_line in pool["cheer"]  # 연 문장은 무게가 커 놀림을 쓰지 않는다
            month_line = fb.pick_quip(god, "month", day, brief)
            assert month_line is not None and "{when}" not in month_line
            if god == "비견":
                seen_month.add(month_line)
    assert len(seen_month) == 4  # 놀림 2 + 응원 2 가 돌아가며 나온다
    assert any(line.startswith("이번 달의 나") for line in seen_month)
    # 반례: 무게가 큰 십성은 이번 달에도 응원만.
    for god in ("겁재", "편관", "정관"):
        assert fb.pick_quip(god, "month", _TODAY, brief) in brief["quips"][god]["cheer"]
    assert fb.pick_quip("없는십성", "month", _TODAY, brief) is None


def test_first_sentence() -> None:
    assert fb.first_sentence("첫 문장이에요. 둘째예요.") == "첫 문장이에요."
    assert fb.first_sentence("5~7월이에요.") == "5~7월이에요."
    assert fb.first_sentence("마침표 없음") == "마침표 없음"


# ── 서비스: 캐시된 보드에 현재 패널을 덮는다 ──────────────────────────


@pytest.fixture(scope="module")
def old_board() -> DailyFortuneBoard:
    """날짜 계약(dict.v1.24)으로 만든 오늘 보드 — 운영(v2 채점)이 캐시에 넣는 보드와 같은 경로.

    `svc._generate` 는 v2 플래그가 꺼진 테스트 환경에서 패널 없는 v1 보드를 만들므로 쓰지 않는다.
    """
    from saju_engines.daily_fortune_v2 import compute_board_v2

    return compute_board_v2(v1.build_day_context(_TODAY), v1.load_daily_dicts_for(_TODAY))


def test_overlay_applies_current_panels_without_touching_cards(old_board) -> None:
    """패널만 현재 사전으로 바뀌고(요약 칸 포함) 카드 60장은 그대로다 — 재생성·교정 없음."""
    assert all(r.brief is None for r in old_board.year_flow or [])  # 엔진 보드에는 요약이 없다
    out = svc._with_current_panels(old_board)
    assert out is not old_board
    assert out.fortunes == old_board.fortunes and out.top5 == old_board.top5
    assert out.content_version == old_board.content_version
    row = next(r for r in out.year_flow or [] if r.day_stem_ko == "기")
    assert row.brief is not None and len(row.brief.chips) == 3
    current = v1.load_daily_dicts().templates["simple_layer"]["year_tone"]["인성+인성"]
    assert row.tone == current  # 패널 문장도 현재 사전(요약 결론 줄과 접힌 본문이 어긋나지 않는다)
    assert all(m.brief is not None for m in out.month_flow or [])
    assert out.year_label == old_board.year_label and out.month_label == old_board.month_label


def test_overlay_returns_copies_not_cache(old_board) -> None:
    """응답 쪽 수정이 프로세스 캐시를 오염시키지 않는다."""
    first = svc._with_current_panels(old_board)
    assert first.year_flow is not None and first.year_flow[0].brief is not None
    first.year_flow[0].brief.headline = "바뀐 문장"
    second = svc._with_current_panels(old_board)
    assert second.year_flow is not None and second.year_flow[0].brief is not None
    assert second.year_flow[0].brief.headline != "바뀐 문장"


def test_overlay_skips_boards_without_panels(old_board) -> None:
    """반례 — 패널이 없던 과거 계약 보드는 그대로, 월 패널만 있던 보드는 연 패널을 만들지 않는다."""
    bare = old_board.model_copy(update={"month_flow": None, "year_flow": None})
    assert svc._with_current_panels(bare) is bare
    month_only = old_board.model_copy(update={"year_flow": None, "year_label": None})
    out = svc._with_current_panels(month_only)
    assert out.year_flow is None and out.year_label is None
    assert out.month_flow is not None and out.month_flow[0].brief is not None


def test_overlay_failure_keeps_cached_panels(old_board, monkeypatch) -> None:
    """패널 조립이 실패해도 오늘의 운세 응답은 캐시된 보드 그대로 나간다."""

    def boom(d: date) -> dict:
        raise RuntimeError("사전 없음")

    monkeypatch.setattr(svc, "_current_panel_fields", boom)
    assert svc._with_current_panels(old_board) is old_board
