"""일주 × 운 관계의 발현(docs/17 §53 2층, 2026-12-24) — 같은 충도 일간·자리마다 다르다.

데굴님 "오행별로 십성의 역할이 다를 것이라는 이론과, 그렇다면 이에 따른 합충형파해의 발현 형태도
달라질 것이다 라는 전제" · "파, 해도 이제는 포함하는게 낫겠어". 종전 일주 줄은 관계 종류 하나로만
골라 충이면 어느 일주에나 같은 문장이었다. 칸 = 관계 종류 × (내 자리 오행, 운 지지 오행) × 일간 오행
(삼합은 국 오행 × 일간 오행, 천간합·충은 일간 × 운 천간). 오늘의 운세 올해·이번 달 패널 전용이며
서술 전용이다(점수·판정 불변).

반례가 있는 단언만 둔다.
"""

from __future__ import annotations

import copy
import json
from collections import Counter
from datetime import date
from pathlib import Path

import pytest
from pydantic import ValidationError

from saju_engines import daily_flow_brief as fb
from saju_engines import daily_ilju_fortune as v1
from saju_engines import daily_month_layer as ml
from saju_engines import ilju_luck_relation as R
from saju_engines import period_v2_config
from saju_engines import simple_reading as sr
from saju_engines.dictionaries import IljuLuckRelationFile, _lint_ilju_luck_relation
from saju_manse_core.calendar.sexagenary_cycle import ganzi_from_index
from saju_shared_types.constants import STEM_KO
from saju_shared_types.enums import Branch, Stem

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
_PATH = _DICTS / "interpretations" / "ilju_luck_relation.json"
_TEMPLATES = _DICTS / "daily_fortune" / "daily_phrase_templates.json"
_DAY = date(2026, 11, 28)  # 丙午년 己亥월


def _raw() -> dict:
    data: dict = json.loads(_PATH.read_text("utf-8"))
    return data


def _lint(doc: dict) -> list[str]:
    return _lint_ilju_luck_relation(IljuLuckRelationFile.model_validate(doc))


@pytest.fixture(scope="module")
def templates() -> dict:
    data: dict = json.loads(_TEMPLATES.read_text("utf-8"))
    return data


def _panels(d: date, templates: dict) -> dict:
    return fb.build_current_panels(v1.build_day_context(d), templates, fb.load_flow_brief())


def _row(rows: list, day: str):  # type: ignore[no-untyped-def]
    return next(r for r in rows if r.day_stem_ko == STEM_KO[Stem(day)])


def _note(row, ilju: str) -> str:  # type: ignore[no-untyped-def]
    return str(next(n.note for n in row.ilju_notes if n.ilju == ilju))


# ── 사전 검사 ───────────────────────────────────────────────────────


def test_dictionary_passes_and_lint_catches_counterexamples() -> None:
    """현재 사전은 위반이 없고, 칸·표기·문장 규칙을 하나씩 어기면 그 위반만 잡힌다."""
    doc = _raw()
    assert _lint(doc) == []
    assert (len(doc["branch"]), len(doc["samhap"]), len(doc["stem"])) == (225, 20, 18)

    # 반례 1: 칸 하나의 열쇠를 다른 칸과 겹치게 바꾸면 전수 계산과 달라진다(빠짐 + 중복).
    bad = copy.deepcopy(doc)
    bad["branch"][0]["day"] = bad["branch"][1]["day"]
    assert any("전수 계산과 다르다" in e for e in _lint(bad))

    # 반례 2: 군 표기가 계산값과 다르면 잡힌다(충 木←金 木 일간 = 비겁←관성).
    bad = copy.deepcopy(doc)
    cell = next(
        c for c in bad["branch"]
        if (c["kind"], c["seat"], c["luck"], c["day"]) == ("chung", "木", "金", "木")
    )
    assert (cell["seatGroup"], cell["luckGroup"]) == ("비겁", "관성")
    cell["luckGroup"] = "재성"
    assert any("군 표기는 비겁←관성" in e for e in _lint(bad))

    # 반례 3: 같은 문장이 두 칸에 나가면 잡힌다 — 칸을 가른 뜻이 없어진다.
    bad = copy.deepcopy(doc)
    bad["branch"][5]["head"] = bad["branch"][4]["head"]
    assert any("칸과 같다" in e for e in _lint(bad))

    # 반례 4: 화면 문장에 명리 용어·오행 이름이 들면 잡힌다.
    for word in ("재성", "金"):
        bad = copy.deepcopy(doc)
        bad["samhap"][0]["tail"] = f"{word} 쪽 일은 미루지 말고 날짜를 먼저 정해 두세요."
        assert any(f"쓰지 않는 낱말 '{word}'" in e for e in _lint(bad))

    # 반례 5: head 에 치환 자리가 빠지면 잡힌다(지평 낱말을 못 바꾼다).
    bad = copy.deepcopy(doc)
    bad["stem"][0]["head"] = "올해는 들어온 살림에 마음이 먼저 가서 눌러앉는 해예요."
    assert any("head 는" in e for e in _lint(bad))

    # 반례 6: 천간 칸의 십성 표기가 계산값과 다르면 잡힌다(甲←己 = 정재).
    bad = copy.deepcopy(doc)
    cell = next(c for c in bad["stem"] if (c["day"], c["stem"]) == ("甲", "己"))
    cell["tenGod"] = "편재"
    assert any("tenGod 는 정재" in e for e in _lint(bad))

    # 반례 7: 칸 수가 모자라면 스키마에서 막힌다.
    bad = copy.deepcopy(doc)
    bad["stem"].pop()
    with pytest.raises(ValidationError):
        IljuLuckRelationFile.model_validate(bad)


# ── 판정 ────────────────────────────────────────────────────────────


def test_relation_kind_priority_and_counts() -> None:
    """충 > 육합 > 삼합 > 형 > 파 > 해 > 같은 글자 — 겹치는 쌍은 앞 관계 하나만, 720칸 분포 고정."""
    kind = R.relation_kind
    assert kind(Branch("巳"), Branch("申")) == "yukhap"  # 육합이자 형·파 — 육합만
    assert kind(Branch("寅"), Branch("巳")) == "hyeong"  # 형이자 해 — 형만
    assert kind(Branch("寅"), Branch("亥")) == "yukhap"  # 육합이자 파 — 육합만
    assert kind(Branch("子"), Branch("酉")) == "pa"
    assert kind(Branch("子"), Branch("未")) == "hae"
    assert kind(Branch("午"), Branch("午")) == "hyeong"  # 자형은 같은 글자보다 앞
    assert kind(Branch("子"), Branch("子")) == "same"
    assert kind(Branch("子"), Branch("寅")) == "none"
    # 파·해를 뺀 종전 판정(§31-3)과는 파·해 칸에서만 갈린다.
    for a in Branch:
        for b in Branch:
            new, old = kind(a, b), sr.year_ilju_kind(a, b)
            assert new == old or (old == "none" and new in ("pa", "hae")), (a, b)
    counts = Counter(
        kind(branch, luck)
        for _stem, branch in map(ganzi_from_index, range(60)) for luck in Branch
    )
    assert counts == {
        "chung": 60, "yukhap": 60, "samhap": 120, "hyeong": 60,
        "hae": 50, "pa": 30, "same": 40, "none": 300,
    }


def test_every_related_cell_has_a_line_and_unrelated_has_none() -> None:
    """관계가 있는 420칸(일주 60 × 운 지지 12 가운데)은 전부 문장이 있고, 없는 300칸은 None."""
    for stem, branch in map(ganzi_from_index, range(60)):
        for luck in Branch:
            line = R.relation_line(stem, branch, luck, "year", with_tail=True)
            if R.relation_kind(branch, luck) == "none":
                assert line is None
                continue
            assert line is not None and line.startswith("올해는 ") and "{" not in line
            assert line.count("요.") == 2  # 벌어지는 일 + 조언
            head = R.relation_line(stem, branch, luck, "month", with_tail=False)
            assert head is not None and head.startswith("이번 달은 ")
            assert head.endswith("달이에요.") and head.count(".") == 1


def test_same_clash_differs_by_day_master_and_seat() -> None:
    """같은 子午충이라도 일간(자리·들어오는 군)과 방향(누가 내 자리인가)에 따라 문장이 다르다."""
    year = Branch("午")
    lines = {
        stem.value: R.relation_line(stem, Branch("子"), year, "year", with_tail=False)
        for stem in (Stem("甲"), Stem("丙"), Stem("戊"), Stem("庚"), Stem("壬"))
    }
    assert len(set(lines.values())) == 5 and None not in lines.values()
    assert lines["戊"] == "올해는 내 돈과 살림 자리가 들어오는 문서와 도움을 식혀 밀어내는 해예요."
    assert lines["庚"] == (
        "올해는 내 말과 재주 자리가 들어오는 규칙과 윗사람에게 찬물을 끼얹는 해예요."
    )
    # 방향: 내 자리가 午이고 子가 들어오면 같은 일간이라도 다른 칸이다(戊午 ← 子년).
    reverse = R.relation_line(Stem("戊"), Branch("午"), Branch("子"), "year", with_tail=False)
    assert reverse is not None and reverse != lines["戊"]
    # 반례(설계): 칸은 오행으로 갈리므로 같은 일간 오행의 양·음 일간은 같은 칸을 쓴다
    # (甲子·乙亥 ← 火).
    assert R.relation_cell(Stem("甲"), Branch("子"), Branch("午")) == R.relation_cell(
        Stem("乙"), Branch("亥"), Branch("巳"),
    )


def test_samhap_cell_follows_the_frame_not_the_seat() -> None:
    """삼합·반합은 국의 오행이 문장을 가른다 — 같은 일주라도 어느 국으로 묶이느냐에 따라 다르다."""
    # 甲戌: 寅년·午년은 火국(식상으로 모임), 卯년은 육합이라 삼합 칸이 아니다.
    fire_a = R.relation_cell(Stem("甲"), Branch("戌"), Branch("寅"))
    fire_b = R.relation_cell(Stem("甲"), Branch("戌"), Branch("午"))
    assert fire_a is not None and fire_a == fire_b and fire_a.kind == "samhap"
    assert "내 재주와 말이 밖으로 환히 드러나는" in fire_a.head
    assert R.samhap_frame(Branch("戌"), Branch("寅")) == "火"
    assert R.samhap_frame(Branch("戌"), Branch("卯")) is None  # 같은 국이 아니다
    # 같은 火국도 일간 오행이 다르면 모이는 군이 달라 문장이 다르다(庚戌 ← 午년 = 관성).
    metal = R.relation_cell(Stem("庚"), Branch("戌"), Branch("午"))
    assert metal is not None and metal.head != fire_a.head and "평가" in metal.head


def test_stem_relation_only_for_combination_and_clash() -> None:
    """천간 줄 — 일간과 운 천간이 합(10칸)·충(8칸)일 때만. 그 밖의 82칸은 None."""
    hits = {
        (d.value, s.value): R.stem_relation_cell(d, s)
        for d in Stem for s in Stem if R.stem_relation_cell(d, s) is not None
    }
    assert Counter(c.kind for c in hits.values()) == {"hap": 10, "chung": 8}
    assert R.stem_relation_cell(Stem("戊"), Stem("甲")) is None  # 극이지만 충이 아니다
    assert R.stem_relation_cell(Stem("甲"), Stem("甲")) is None
    line = R.stem_relation_line(Stem("甲"), Stem("庚"), "month")
    assert line is not None and line.startswith("이번 달은 ") and line.count("요.") == 2
    # 합과 충은 같은 일간에게 다른 문장이다(甲: 己와 합 · 庚과 충).
    assert R.stem_relation_line(Stem("甲"), Stem("己"), "month") != line


# ── 패널 ────────────────────────────────────────────────────────────


def test_year_panel_lines_use_cells_including_pa_and_hae(templates: dict) -> None:
    """丙午년 기 일간 — 己卯(卯午 파)·己丑(丑午 해)·己未(午未 육합)가 칸 문장, 나머지는 종전."""
    simple = templates["simple_layer"]
    row = _row(_panels(_DAY, templates)["year_flow"], "己")
    year = Branch("午")
    for ilju in ("己卯", "己丑", "己未"):
        branch = Branch(ilju[1])
        full = R.relation_line(Stem("己"), branch, year, "year", with_tail=True)
        head = R.relation_line(Stem("己"), branch, year, "year", with_tail=False)
        assert full is not None and head is not None
        assert _note(row, ilju).startswith(full)
        brief_note = next(n.note for n in row.brief.ilju_notes if n.ilju == ilju)
        assert brief_note == head  # 요약 칸은 첫 문장만
    assert _note(row, "己卯").startswith(
        "올해는 내 일터 자리에서 받쳐 주던 문서와 약속이 어긋나는 해예요."
    )
    # 종전 관계 종류 문장은 더 쓰이지 않는다(육합이면 어느 일주에나 같던 문장).
    assert str(simple["year_ilju"]["yukhap"]) not in _note(row, "己未")
    # 반례: 관계가 없는 일주는 종전 '없음' 문장 그대로이고 요약 칸에는 싣지 않는다.
    for ilju in ("己巳", "己酉", "己亥"):
        assert _note(row, ilju).startswith(str(simple["year_ilju"]["none"]))
    assert [n.ilju for n in row.brief.ilju_notes] == ["己卯", "己丑", "己未"]


def test_month_panel_lines_are_head_only_and_keep_seat_lines(templates: dict) -> None:
    """己亥월 — 관계가 있는 일주는 칸의 첫 문장만, 없는 일주는 종전 자리 문장 그대로."""
    panels = _panels(_DAY, templates)
    ctx = v1.build_day_context(_DAY)
    month = Branch(ctx.month_branch)
    assert month == Branch("亥")
    base = ml.month_flow(ctx, templates["month_layer"], None, templates["simple_layer"])
    changed = 0
    for stem, row, base_row in zip(Stem, panels["month_flow"], base, strict=True):
        for note, base_note in zip(row.ilju_notes, base_row.ilju_notes, strict=True):
            branch = Branch(note.ilju[1])
            head = R.relation_line(stem, branch, month, "month", with_tail=False)
            if head is None:
                assert note.note == base_note.note  # 자리 문장 그대로
                continue
            changed += 1
            assert note.note.startswith(head)
            cell = R.relation_cell(stem, branch, month)
            # 이번 달은 조언 문장을 싣지 않는다.
            assert cell is not None and cell.tail not in note.note
    # 亥월: 충(巳)·육합(寅)·삼합(卯·未)·형(亥)·해(申) = 지지 6개 × 일간 5 = 30일주.
    assert changed == 30
    # 종전에는 관계가 없다고 보던 자형(亥亥)·해(申亥) 일주도 이제 칸 문장을 받는다.
    assert _note(_row(panels["month_flow"], "己"), "己亥").startswith(
        "이번 달은 내 돈과 살림 자리에서 돈 걱정이 꼬리를 무는 달이에요."
    )


def test_sinsal_note_is_kept_after_relation_line(templates: dict) -> None:
    """일주 줄 뒤의 12신살 흐름 문장(§37)은 칸 문장 뒤에 그대로 붙는다."""
    simple = templates["simple_layer"]
    day = date(2027, 6, 15)  # 丁未년 — 세운 지지 未
    ctx = v1.build_day_context(day)
    year = Branch(ctx.year_branch)
    assert year == Branch("未")
    panels = _panels(day, templates)
    with_note = 0
    for stem, row in zip(Stem, panels["year_flow"], strict=True):
        for note in row.ilju_notes:
            branch = Branch(note.ilju[1])
            line = R.relation_line(stem, branch, year, "year", with_tail=True)
            sinsal = sr.luck_sinsal_note(branch, year, simple, "year")
            if line is None:
                continue
            assert note.note == (f"{line} {sinsal}" if sinsal else line)
            with_note += bool(sinsal)
    assert with_note > 0  # 실제로 두 문장이 함께 붙는 일주가 있어야 이 단언이 뜻이 있다


def test_stem_relation_field_on_panels(templates: dict) -> None:
    """丙午년 己亥월 — 올해는 辛(합)·壬(충) 탭만, 이번 달은 甲(합) 탭만 천간 줄이 있다."""
    panels = _panels(_DAY, templates)
    year_hits = {
        s.value: r.stem_relation
        for s, r in zip(Stem, panels["year_flow"], strict=True) if r.stem_relation
    }
    month_hits = {
        s.value: r.stem_relation
        for s, r in zip(Stem, panels["month_flow"], strict=True) if r.stem_relation
    }
    assert set(year_hits) == {"辛", "壬"} and set(month_hits) == {"甲"}
    assert year_hits["辛"].startswith("올해는 나를 드러내 주는 자리에 마음이 묶이는 해예요.")
    assert year_hits["壬"].startswith("올해는 눈에 띄는 큰 판에 내가 뛰어들어 맞붙는 해예요.")
    assert month_hits["甲"].startswith("이번 달은 ") and month_hits["甲"].count("요.") == 2


def test_flag_off_restores_previous_panels(
    templates: dict, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """층 플래그를 끄면 일주 줄·천간 줄이 전부 종전으로 돌아간다."""
    on = _panels(_DAY, templates)
    monkeypatch.setattr(period_v2_config, "TEN_GOD_ELEMENT_LAYER_ENABLED", False)
    off = _panels(_DAY, templates)
    ctx = v1.build_day_context(_DAY)
    simple, layer = templates["simple_layer"], templates["month_layer"]
    base_month = ml.month_flow(ctx, layer, None, simple)
    base_year = ml.year_flow(ctx, simple, layer)
    for key, base in (("month_flow", base_month), ("year_flow", base_year)):
        for row, base_row in zip(off[key], base, strict=True):
            assert [n.note for n in row.ilju_notes] == [n.note for n in base_row.ilju_notes]
            assert row.stem_relation is None
    # 요약 칸의 걸리는 일주 목록도 종전(파·해 제외)으로 — 기 일간은 己未(육합)만.
    off_brief = _row(off["year_flow"], "己").brief.ilju_notes
    assert [(n.ilju, n.note) for n in off_brief] == [
        ("己未", fb.first_sentence(str(simple["year_ilju"]["yukhap"]))),
    ]
    # 반례: 켜져 있을 때는 같은 자리가 달라져 있다.
    on_notes = [n.note for n in _row(on["year_flow"], "己").ilju_notes]
    off_notes = [n.note for n in _row(off["year_flow"], "己").ilju_notes]
    assert on_notes != off_notes
    assert R.relation_line(Stem("己"), Branch("未"), Branch("午"), "year", with_tail=True) is None
