"""재물 창고 — 원국 갖춤·그 해의 작용·이어지는 기간 (서술 전용, 2026-12-10 데굴님 승인).

배경: 창고(입고·개고) 층(`storage_gates`)은 창고 지지마다 작용을 하나씩 적을 뿐, "이 명식의 재물
창고가 얼마나 갖춰졌나 → 그 해의 운이 그것을 건드리나 → 그 재성 기운이 몇 해 이어지나 → 그때
무엇을 치르고 어떻게 쓰나"를 한 묶음으로 말하지 않았다. 외부 강의 대조
(`doc/v2_2/EXTERNAL_TEXT_GAP_WEALTH_STORAGE_YEAR.md`)에서 그 틀을 옮긴 층이다.

확정 규칙:
- **재물 창고 글자는 둘**: 재성 오행의 고(庫 — 삼합의 끝 글자, `storage_gates.STORE` 와 같다)와
  지장간 여기(餘氣)에 재성을 품은 土 글자(방합의 끝 글자). 둘 다 '창고'라 부른다(데굴님 "창고라고
  지칭하는 게 업계 공통 약속"). 木=未·辰, 火=戌·未, 水=辰·丑, 金=丑·戌. 재성이 土인 甲·乙 일간은
  지지의 土 글자 전체를 보고, 고는 戌(오행 기준 창고표)이다.
- **갖춤(P1)**: ① 천간 재성 ② 창고 글자 ③ 재성의 뿌리(왕지 — 재성이 土면 월지 寅·卯: 일간이
  힘을 얻는 계절). 셋 = full, ①② = base, ②만 = store_only, ①만 = stem_only. ①②가 모두 없으면
  판정하지 않는다(줄을 내지 않는다).
- **그 해의 작용(P2)**: 고를 충·형 = 열릴 계기(형은 약하게)·육합 = 묶임·운 천간 재성 = 투출·
  운에서 고가 옴 = 거두어 넣음(열린 채 오면 열릴 계기) — 여기까지는 `storage_gates` 와 같은 규칙.
  새 판정은 하나다: **여기에 재성을 품은 창고가 충·형을 받으면 안의 재성이 드러날 계기**(형은
  약하게). 모두 '계기'이며 수익·횡재의 확정이 아니다.
- **이어지는 기간(P3)**: 기준 해부터 여섯 해의 세운 가운데 천간이 재성 오행이거나 지지가 재성의
  방합 세 글자·고인 해를 센다(재성이 土면 천간 戊·己 또는 지지 辰戌丑未). 기준 해에 걸친 흐름은
  앞으로 3년까지 거슬러 시작 해를 찾는다.
- **치르는 것·쓰는 법(P4)**: 충·형·파(戌未 — 형과 겹칠 때만)·거두어 넣는 해·土 재성별 사전 문구.
- **덧붙는 줄(P5)**: 창고가 움직이는 해 + 원국 재생살 = 건강·압박 주의 / 재성 흐름 바로 다음 해가
  인성 세운 = 벌이의 형태를 바꾸는 때.
- 채택하지 않은 것: 辰–未의 '파·자형'(표준 관계표에 없다), 여기 창고의 육합 묶임, 고가 아닌 土
  지지끼리의 충을 창고 작용으로 읽는 것.

순수 함수다. 점수·사건 선발·택일·길흉 판정에 관여하지 않는다. 시주 미상이면 판정하지 않는다.
문구는 사전 `interpretations/wealth_storage_text.json` 에서 고르기만 한다.
"""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping, Sequence
from functools import lru_cache
from pathlib import Path
from typing import Literal

from saju_shared_types.constants import (
    BRANCH_ELEMENT,
    BRANCH_KO,
    CONTROLS,
    GENERATES,
    STEM_ELEMENT,
    STEM_KO,
    hidden_stems_for,
)
from saju_shared_types.enums import Branch, HiddenStemType, Stem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.wealth_storage import (
    WealthFlowSpan,
    WealthFlowYear,
    WealthStorageAction,
    WealthStorageActionKind,
    WealthStorageGrade,
    WealthStorageNatal,
)

from . import period_v2_config
from .storage_gates import (
    _CLASH,
    _HALF_HAP_PEAK,
    _HAP6,
    _POS_BRANCH_KO,
    _PUNISH,
    _Chart,
    load_storage_gate_text,
)

_TEXT_PATH = (
    Path(__file__).resolve().parents[3]
    / "dictionaries"
    / "interpretations"
    / "wealth_storage_text.json"
)

#: 재성 오행 → 고(庫 — 삼합의 끝 글자). `storage_gates.STORE` 의 역이다(土는 戌).
VAULT: dict[str, str] = {"木": "未", "火": "戌", "水": "辰", "金": "丑", "土": "戌"}
#: 재성 오행 → 지장간 여기에 그 오행을 품은 土 글자(방합의 끝 글자). 土 재성은 해당 없음.
RESIDUE: dict[str, str] = {"木": "辰", "火": "未", "水": "丑", "金": "戌"}
#: 재성 오행 → 왕지(재성의 뿌리).
PEAK: dict[str, str] = {"木": "卯", "火": "午", "水": "子", "金": "酉"}
#: 재성 오행 → 방합 세 글자(그 오행의 계절).
SEASON: dict[str, str] = {"木": "寅卯辰", "火": "巳午未", "金": "申酉戌", "水": "亥子丑"}
_EARTH_BRANCHES = "辰戌丑未"
#: 재성이 土인 甲·乙 일간이 힘을 얻는 계절의 월지(건록·양인).
_SPRING = "寅卯"
#: 재성 흐름을 세는 창(기준 해 포함 여섯 해).
SPAN_YEARS = 6
#: 기준 해에 걸친 흐름의 시작을 거슬러 찾는 한도(해).
_RUN_LOOKBACK = 3
#: 창 끝을 넘어 이어지는 흐름을 따라가는 한도(해).
_RUN_LOOKAHEAD = 12
#: 작용 줄을 내는 해의 상한.
MAX_ACTION_YEARS = 6
#: 블록 머리말·원국 갖춤 줄의 표지 — 같은 줄이 이미 실렸는지 호출부가 판별하는 데 쓴다.
HEADER_MARK = "[재물 창고 —"
NATAL_MARK = "원국 재물 창고 갖춤"
#: 구조 패턴 사전의 재생살 id.
_WEALTH_FEEDS_KILLING_ID = "JAE_SAENGSAL"

_CLASH_KINDS: frozenset[str] = frozenset({"open_clash", "reveal_clash", "arrive_open"})
_PUNISH_KINDS: frozenset[str] = frozenset({"open_punish", "reveal_punish"})
_BREAK_PAIR: frozenset[str] = frozenset({"戌", "未"})


@lru_cache(maxsize=2)
def load_wealth_storage_text(path: Path = _TEXT_PATH) -> dict[str, str]:
    """`interpretations/wealth_storage_text.json` → id → 문구(캐시). 스키마는 dictionaries.py."""
    doc = json.loads(path.read_text("utf-8"))
    return {str(it["id"]): str(it["text"]) for it in doc["items"]}


def _josa(reading: str, with_final: str, without: str) -> str:
    """한글 읽기의 받침 유무로 조사를 고른다('축' → 을, '미' → 를)."""
    code = ord(reading[-1]) - 0xAC00
    return with_final if 0 <= code < 11172 and code % 28 else without


def _stem_josa(stem: str, with_final: str, without: str) -> str:
    return _josa(STEM_KO[Stem(stem)], with_final, without)


def _branch_josa(branch: str, with_final: str, without: str) -> str:
    return _josa(BRANCH_KO[Branch(branch)], with_final, without)


def wealth_element_of(day_master: str) -> str:
    """일간의 재성 오행(한자) — 일간이 극하는 오행."""
    return str(CONTROLS[STEM_ELEMENT[Stem(day_master)]].value)


def residue_stem(branch: str) -> str:
    """지지의 여기(餘氣) 천간 — 辰=乙·未=丁·丑=癸·戌=辛."""
    return next(
        str(st.value) for st, kind, _w in hidden_stems_for(Branch(branch))
        if kind is HiddenStemType.RESIDUAL
    )


def _year_ganji(year: int) -> tuple[Stem, Branch]:
    """그 해 세운 간지(입춘 뒤 기준) — 서기 4년이 甲子년(`simple_reading.year_stem_of` 와 같다)."""
    return list(Stem)[(year - 4) % 10], list(Branch)[(year - 4) % 12]


def wealth_storage_years(labels: Iterable[str]) -> list[int]:
    """기간 라벨('YYYY'·'YYYY-MM'·'YYYY-MM-DD')이 걸친 세운 연도(오름차순, 중복 없음).

    달 라벨은 그 달을 관할하는 세운으로 옮긴다 — 丑월(01)은 앞 해 세운의 마지막 달이다
    (`simple_reading.governing_year` 와 같은 기준). 일 라벨의 2월 초(입춘 전)는 가르지 않는다.
    """
    years: set[int] = set()
    for label in labels:
        if len(label) < 4 or not label[:4].isdigit():
            continue
        year = int(label[:4])
        if len(label) >= 7 and label[5:7] == "01":
            year -= 1
        years.add(year)
    return sorted(years)


def wealth_storage_natal(result: ManseV2Result) -> WealthStorageNatal | None:
    """원국의 재물 창고 갖춤(P1).

    Returns:
        드러난 재성도 창고 글자도 없으면 None(판정하지 않는다). 시주 미상이면 None.
    """
    if result.pillars is None or result.pillars.hour is None:
        return None
    chart = _Chart(result)
    el = wealth_element_of(str(result.pillars.day.stem))
    stems = chart.revealed_stems(el)
    vaults: list[str] = []
    residues: list[str] = []
    earth: list[str] = []
    peaks: list[str] = []
    if el == "土":
        earth = [
            f"{br}({_POS_BRANCH_KO[pos]})" for pos, br in chart.branches if br in _EARTH_BRANCHES
        ]
        month = next(br for pos, br in chart.branches if pos == "month")
        if month in _SPRING:
            peaks = [f"월지 {month}"]
    else:
        vaults = [_POS_BRANCH_KO[pos] for pos, br in chart.branches if br == VAULT[el]]
        residues = [_POS_BRANCH_KO[pos] for pos, br in chart.branches if br == RESIDUE[el]]
        peaks = [f"{_POS_BRANCH_KO[pos]} {br}" for pos, br in chart.branches if br == PEAK[el]]
    has_store = bool(vaults or residues or earth)
    if not stems and not has_store:
        return None
    rc = chart.role_class(el)
    role: Literal["good", "bad", "neutral"] = (
        "good" if rc == "good" else "bad" if rc == "bad" else "neutral"
    )
    grade: WealthStorageGrade
    if stems and has_store:
        grade = "full" if peaks else "base"
    else:
        grade = "store_only" if has_store else "stem_only"
    return WealthStorageNatal(
        wealth_element=el, element_tag=chart.element_tag(el), role_class=role, stems=stems,
        vaults=vaults,
        residues=residues, earth_branches=earth, peaks=peaks, grade=grade,
    )


def _grade_key(natal: WealthStorageNatal) -> str:
    """등급 문구 id — 재성이 土인 명식의 full·base 는 따로 둔다(뿌리 대신 일간이 힘을 얻는 계절)."""
    if natal.wealth_element == "土" and natal.grade in ("full", "base"):
        return f"grade_earth_{natal.grade}"
    return f"grade_{natal.grade}"


def wealth_storage_natal_line(natal: WealthStorageNatal) -> str:
    """갖춤 한 줄 — 갖춘 것과 빠진 것을 그대로 적고 등급 문구를 붙인다."""
    text = load_wealth_storage_text()
    el = natal.wealth_element
    stem = f"① 천간 재성 {'·'.join(natal.stems) if natal.stems else '없음'}"
    if el == "土":
        store = (
            f"② 지지 土 {len(natal.earth_branches)}개({'·'.join(natal.earth_branches)})"
            if natal.earth_branches else "② 지지 土 없음"
        )
        root = f"③ 일간이 힘을 얻는 계절(월지 寅·卯) {natal.peaks[0] if natal.peaks else '아님'}"
    else:
        k, y = VAULT[el], RESIDUE[el]
        hs = residue_stem(y)
        parts: list[str] = []
        if natal.vaults:
            parts.append(f"{k}({'·'.join(natal.vaults)} — {el}의 고)")
        if natal.residues:
            eul = _stem_josa(hs, "을", "를")
            parts.append(f"{y}({'·'.join(natal.residues)} — 여기에 {hs}{eul} 품은 창고)")
        store = f"② 창고 글자 {'·'.join(parts) if parts else '없음'}"
        root = f"③ 재성의 뿌리(왕지 {PEAK[el]}) {'·'.join(natal.peaks) if natal.peaks else '없음'}"
    line = (
        f"{NATAL_MARK}(재성을 담는 土 글자 — 서술 전용) — 재성 {natal.element_tag}: "
        f"{stem} {store} {root} → {text[_grade_key(natal)]}"
    )
    # 득실은 재성 오행의 역할로 가른다(길흉 = 용신·기신 층) — 한신·미정이면 덧붙이지 않는다.
    return f"{line} {text['role_' + natal.role_class]}" if natal.role_class != "neutral" else line


def wealth_storage_natal_lines(result: ManseV2Result) -> list[str]:
    """원국 해설용 갖춤 줄(0~1줄) — 재물 그릇 해설(`wealth_vessel_lines`)이 싣는다."""
    if not period_v2_config.WEALTH_STORAGE_ENABLED:
        return []
    natal = wealth_storage_natal(result)
    return [wealth_storage_natal_line(natal)] if natal is not None else []


def _actions(
    chart: _Chart, el: str, has_peak: bool, level: str, stem: str, branch: str,
    upper: Sequence[tuple[str, str]],
) -> list[WealthStorageAction]:
    """운 기둥 하나(천간·지지)가 이 명식의 재물 창고에 일으키는 작용(P2).

    Args:
        el: 재성 오행. has_peak: 원국에 재성의 뿌리(왕지)가 있는가.
        level: 'daewoon' 또는 'year'. upper: 이 층보다 위의 운 지지 — (층 이름, 지지).
    """
    text = load_wealth_storage_text()
    have = chart.branch_set()
    out: list[WealthStorageAction] = []

    def add(kind: WealthStorageActionKind, target: str, by: str, phrase: str) -> None:
        out.append(WealthStorageAction(
            level="daewoon" if level == "daewoon" else "year",
            kind=kind, target=target, by=by, text=phrase,
        ))

    k = VAULT[el]
    y = RESIDUE.get(el)
    if k in have:
        name = f"원국 {k}({el} 창고)"
        eul = _branch_josa(k, "을", "를")
        if _CLASH[k] == branch:
            add("open_clash", k, branch, f"{name}{eul} 충 → {text['act_open_clash']}")
        elif frozenset({k, branch}) in _PUNISH:
            add("open_punish", k, branch, f"{name}{eul} 형 → {text['act_open_punish']}")
        elif _HAP6[k] == branch:
            gwa = _branch_josa(k, "과", "와")
            add("bound", k, branch, f"{name}{gwa} 육합 → {text['act_bound']}")
        if str(STEM_ELEMENT[Stem(stem)]) == el:
            add(
                "tougan", k, stem,
                f"운 천간 {stem}{_stem_josa(stem, '이', '가')} {name} 속 재성을 드러냄 → "
                f"{text['act_tougan']}",
            )
    if y is not None and y in have:
        hs = residue_stem(y)
        name = f"원국 {y}(여기에 {hs}{_stem_josa(hs, '을', '를')} 품은 창고)"
        eul = _branch_josa(y, "을", "를")
        if _CLASH[y] == branch:
            add("reveal_clash", y, branch, f"{name}{eul} 충 → {text['act_reveal_clash']}")
        elif frozenset({y, branch}) in _PUNISH:
            add("reveal_punish", y, branch, f"{name}{eul} 형 → {text['act_reveal_punish']}")
    if branch == k:
        i_ga = _branch_josa(k, "이", "가")
        openers = [f"원국 {_CLASH[k]}"] if _CLASH[k] in have else []
        openers += [f"{layer} {b}" for layer, b in upper if b == _CLASH[k]]
        if openers:
            add(
                "arrive_open", k, branch,
                f"운에서 온 {k}({el} 창고){i_ga} {'·'.join(openers)}"
                f"{_branch_josa(_CLASH[k], '과', '와')} 충 → {text['act_arrive_open']}",
            )
        else:
            # 그 창고의 왕지는 반합이라 입고로 세지 않는다(`storage_gates` 와 같은 기준).
            wang = _HALF_HAP_PEAK[k]
            shown = [w for w in chart.visible(el) if not w.endswith(f" {wang}")]
            if shown:
                gate = load_storage_gate_text()
                weight = gate[f"enter_{chart.strength_class(el)}_{chart.role_class(el)}"]
                add(
                    "enter", k, branch,
                    f"운에서 {k}({el} 창고){i_ga} 옴 → 원국에 드러난 재성[{'·'.join(shown)}]을 "
                    f"{text['act_enter']} · {weight}",
                )
    if level == "daewoon" and el != "土" and not has_peak and branch == PEAK[el]:
        add(
            "peak_daewoon", branch, branch,
            f"대운 지지 {branch} = 재성 왕지 → {text['act_peak_daewoon']}",
        )
    return out


def wealth_storage_actions(
    result: ManseV2Result, level: str, ganji: str,
    upper: Sequence[tuple[str, str]] = (),
) -> list[WealthStorageAction]:
    """운 기둥 하나가 이 명식의 재물 창고에 일으키는 작용(P2) — 갖춤 판정이 없으면 빈 목록.

    Args:
        level: 'daewoon' 또는 'year'. ganji: 운 간지(두 글자).
        upper: 이 층보다 위의 운 지지 — (층 이름, 지지). 세운이면 [('대운', 지지)].
    """
    natal = wealth_storage_natal(result)
    if natal is None or len(ganji) != 2:
        return []
    return _actions(
        _Chart(result), natal.wealth_element, bool(natal.peaks), level, ganji[0], ganji[1], upper,
    )


def _flow_year(el: str, year: int) -> WealthFlowYear | None:
    """그 해 세운에 재성 기운이 드는가 — 천간이 재성 오행이거나 지지가 재성의 계절·고."""
    st, br = _year_ganji(year)
    reasons: list[str] = []
    if str(STEM_ELEMENT[st]) == el:
        reasons.append(f"천간 {st.value}")
    if el == "土":
        if br.value in _EARTH_BRANCHES:
            reasons.append(f"지지 {br.value}(土)")
    elif br.value in SEASON[el]:
        reasons.append(f"지지 {br.value}({el} 계절)")
    elif br.value == VAULT[el]:
        reasons.append(f"지지 {br.value}({el} 창고)")
    if not reasons:
        return None
    return WealthFlowYear(year=year, ganji=f"{st.value}{br.value}", reasons=reasons)


def wealth_flow_span(
    day_master: str, base_year: int, years: int = SPAN_YEARS
) -> WealthFlowSpan | None:
    """기준 해부터 `years` 해 동안 재성 기운이 드는 세운과 그 이어짐(P3).

    원국과 무관하게 일간과 연도만으로 정해진다. 창 안에 그런 해가 없으면 None(줄을 내지 않는다).
    """
    el = wealth_element_of(day_master)
    hits = [h for y in range(base_year, base_year + years) if (h := _flow_year(el, y)) is not None]
    if not hits:
        return None
    first = hits[0].year
    run_end = first
    while run_end - first < _RUN_LOOKAHEAD and _flow_year(el, run_end + 1) is not None:
        run_end += 1
    run_start = first
    if first == base_year:
        while base_year - run_start < _RUN_LOOKBACK and _flow_year(el, run_start - 1) is not None:
            run_start -= 1
    end_branch = _year_ganji(run_end)[1].value
    harvest = el != "土" and end_branch in (VAULT[el], RESIDUE[el])
    # 흐름 바로 다음 해가 인성 세운인가 — 천간 또는 지지 본기 오행이 일간을 생하는 오행.
    dm_el = STEM_ELEMENT[Stem(day_master)]
    nst, nbr = _year_ganji(run_end + 1)
    shift: WealthFlowYear | None = None
    if run_end + 1 <= base_year + years:
        reasons = [
            label for label, src in ((f"천간 {nst.value}", STEM_ELEMENT[nst]),
                                     (f"지지 {nbr.value}", BRANCH_ELEMENT[nbr]))
            if GENERATES[src] == dm_el
        ]
        if reasons:
            shift = WealthFlowYear(
                year=run_end + 1, ganji=f"{nst.value}{nbr.value}", reasons=reasons,
            )
    return WealthFlowSpan(
        wealth_element=el, base_year=base_year, hits=hits,
        status="ahead" if first > base_year else ("last" if run_end == base_year else "running"),
        run_start=run_start, run_end=run_end, harvest=harvest,
        later=[h for h in hits if h.year > run_end], shift_year=shift,
    )


def wealth_flow_span_line(span: WealthFlowSpan, years: int = SPAN_YEARS) -> str:
    """기간 한 줄 — 창 안의 해와, 엔진이 정한 이어짐(마지막 해 / n년 이어짐 / n년 뒤부터)."""
    text = load_wealth_storage_text()
    el, base = span.wealth_element, span.base_year
    listed = " · ".join(f"{h.year} {h.ganji}({', '.join(h.reasons)})" for h in span.hits)
    if span.status == "last":
        state = (
            f"{base}년은 {span.run_start}년부터 이어진 {el} 흐름의 마지막 해다"
            if span.run_start < base else f"{base}년 한 해에 든다"
        )
        if span.harvest:
            state += f" — {text['span_harvest']}"
    elif span.status == "running":
        n = span.run_end - base + 1
        state = f"{base}년부터 {span.run_end}년까지 {n}년 이어진다"
        if span.run_start < base:
            state += f"({span.run_start}년에 시작된 흐름)"
        if span.harvest:
            state += f" · 마지막 {span.run_end}년이 {text['span_harvest']}"
    else:
        gap = span.run_start - base
        n = span.run_end - span.run_start + 1
        state = (
            f"{gap}년 뒤 {span.run_start}년 한 해에 든다" if n == 1
            else f"{gap}년 뒤 {span.run_start}년부터 {span.run_end}년까지 {n}년 이어진다"
        )
    if span.later:
        state += " · 그 뒤 " + "·".join(f"{h.year} {h.ganji}" for h in span.later) + "에 다시 든다"
    return (
        f"재성 흐름(세운 {base}–{base + years - 1}년, 재성 {el}): {listed} → {state}. "
        f"{text['span_note']}"
    )


def _cost_lines(el: str, actions: Sequence[WealthStorageAction], earth_flow: bool) -> list[str]:
    """치르는 것·쓰는 법(P4) — 실린 작용의 종류에 해당하는 문구만."""
    text = load_wealth_storage_text()
    kinds = {a.kind for a in actions}
    out: list[str] = []
    if kinds & _CLASH_KINDS:
        out.append(text["cost_clash"])
    if kinds & _PUNISH_KINDS:
        out.append(text["cost_punish"])
        if any(
            a.kind in _PUNISH_KINDS and frozenset({a.target, a.by}) == _BREAK_PAIR for a in actions
        ):
            out.append(text["cost_break"])
    if "enter" in kinds:
        out.append(text["cost_enter"])
    if el == "土" and (kinds or earth_flow):
        out.append(text["cost_earth"])
    if kinds & (_CLASH_KINDS | _PUNISH_KINDS):
        out.append(text["cost_misuse"])
    return [f"치르는 것·쓰는 법: {' '.join(out)}"] if out else []


def _wealth_feeds_killing(result: ManseV2Result) -> bool:
    """원국에 재생살 구조가 성립하는가 — 구조 패턴 감지 결과를 그대로 읽는다(재판정 없음)."""
    from .structure_patterns import detect_structure_patterns

    try:
        found = detect_structure_patterns(result)
        return any(p.pattern_id == _WEALTH_FEEDS_KILLING_ID for p in found)
    except Exception:  # noqa: BLE001 — 구조 감지 실패가 서술 줄을 막지 않는다
        return False


def wealth_storage_block(
    result: ManseV2Result,
    years: Sequence[int],
    daewoon_by_year: Mapping[int, str] | None = None,
    *,
    span: bool = True,
    natal: bool = True,
) -> list[str]:
    """LLM 입력 블록 — 머리말 + 원국 갖춤 + 해마다의 작용 + 치르는 것 + 이어지는 기간 + 규칙.

    채팅 말미 블록과 리포트 재물 섹션이 같은 함수를 쓴다.

    Args:
        years: 질문·섹션이 다루는 세운 연도(입춘 기준). 앞에서부터 `MAX_ACTION_YEARS` 해만 본다.
        daewoon_by_year: 연도 → 대운 간지(`pattern_transit.daewoon_ganji_by_year`). 없으면 대운
            줄과 '열린 채 옴' 판정의 대운 몫을 생략한다.
        span: 이어지는 기간 줄(P3)을 싣는가 — 기준 해는 `years` 의 첫 해.
        natal: 원국 갖춤 줄을 싣는가(같은 줄이 원국 해설에 이미 실렸으면 False).

    Returns:
        갖춤 판정이 없거나(드러난 재성·창고 글자 모두 없음, 시주 미상) 실을 줄이 없으면 빈 목록.
    """
    if not period_v2_config.WEALTH_STORAGE_ENABLED:
        return []
    info = wealth_storage_natal(result)
    if info is None or result.pillars is None:
        return []
    chart = _Chart(result)
    text = load_wealth_storage_text()
    el = info.wealth_element
    picked = sorted(set(years))[:MAX_ACTION_YEARS]
    period: list[str] = []
    actions: list[WealthStorageAction] = []
    seen_daewoon: set[str] = set()
    for year in picked:
        upper: list[tuple[str, str]] = []
        dw = (daewoon_by_year or {}).get(year) or ""
        if len(dw) == 2:
            if dw not in seen_daewoon:
                seen_daewoon.add(dw)
                acts = _actions(chart, el, bool(info.peaks), "daewoon", dw[0], dw[1], [])
                if acts:
                    period.append(f"대운 {dw}: " + " / ".join(a.text for a in acts))
                    actions += acts
            upper.append(("대운", dw[1]))
        st, br = _year_ganji(year)
        acts = _actions(chart, el, bool(info.peaks), "year", st.value, br.value, upper)
        if acts:
            joined = " / ".join(a.text for a in acts)
            period.append(f"세운 {st.value}{br.value} {year}년: {joined}")
            actions += acts
    flow = wealth_flow_span(str(result.pillars.day.stem), picked[0]) if span and picked else None
    body: list[str] = list(period)
    body += _cost_lines(el, actions, flow is not None and flow.status != "ahead")
    if flow is not None:
        body.append(wealth_flow_span_line(flow))
        if flow.shift_year is not None:
            sy = flow.shift_year
            why = ", ".join(sy.reasons)
            body.append(f"{sy.year} {sy.ganji}({why} = 인성): {text['shift_resource']}")
    moving = [a for a in actions if a.kind not in ("bound", "peak_daewoon")]
    if moving and _wealth_feeds_killing(result):
        body.append(f"주의: {text['caution_wealth_feeds_killing']}")
    if not body and not natal:
        return []
    head = [text["header"]]
    if natal:
        head.append(wealth_storage_natal_line(info))
    return [*head, *body, text["rule"]]


def wealth_storage_daewoon_lines(result: ManseV2Result, ganji: str) -> list[str]:
    """총운 대운별 페이지용 — 그 대운이 재물 창고에 일으키는 작용(기간 줄 없음).

    Returns:
        작용이 없으면 빈 목록(페이지마다 갖춤 줄을 되풀이하지 않는다).
    """
    if not period_v2_config.WEALTH_STORAGE_ENABLED:
        return []
    info = wealth_storage_natal(result)
    if info is None or len(ganji) != 2:
        return []
    acts = _actions(
        _Chart(result), info.wealth_element, bool(info.peaks), "daewoon", ganji[0], ganji[1], [],
    )
    if not acts:
        return []
    text = load_wealth_storage_text()
    return [
        text["header"], wealth_storage_natal_line(info),
        f"대운 {ganji}: " + " / ".join(a.text for a in acts),
        *_cost_lines(info.wealth_element, acts, False), text["rule"],
    ]


def _stems_label(el: str) -> str:
    """재성 오행의 천간 두 글자 — '갑(甲)·을(乙)'."""
    return "·".join(f"{STEM_KO[s]}({s.value})" for s in Stem if str(STEM_ELEMENT[s]) == el)


def wealth_storage_condition_lines(
    day_master: Stem, year_branch: Branch, *, scope: str
) -> list[str]:
    """오늘의 운세 올해 패널 조건 줄 — "사주에 ○○가 있으면" 꼴(0~2줄).

    일주만 아는 화면이라 갖춤을 판정하지 않고, 그 해 지지가 이 일간의 재물 창고를 건드리는 경우에
    조건문만 적는다. 그 해 지지가 辰戌丑未가 아니면 빈 목록이다.

    Args:
        scope: 문장 속 그 해 지칭('올해').
    """
    if not period_v2_config.WEALTH_STORAGE_ENABLED:
        return []
    text = load_wealth_storage_text()
    el = wealth_element_of(day_master.value)
    k, y, b = VAULT[el], RESIDUE.get(el), year_branch.value
    stems = _stems_label(el)

    def br(glyph: str) -> str:
        return f"{BRANCH_KO[Branch(glyph)]}({glyph})"

    found: list[str] = []
    if _CLASH[k] == b:
        found.append(text["daily_open_clash"].format(this=scope, stems=stems, branch=br(k)))
    if y is not None and _CLASH[y] == b:
        found.append(text["daily_reveal_clash"].format(this=scope, stems=stems, branch=br(y)))
    if b == k:
        found.append(text["daily_enter"].format(this=scope, stems=stems))
    if frozenset({k, b}) in _PUNISH:
        found.append(text["daily_open_punish"].format(this=scope, stems=stems, branch=br(k)))
    if y is not None and frozenset({y, b}) in _PUNISH:
        found.append(text["daily_reveal_punish"].format(this=scope, stems=stems, branch=br(y)))
    if el == "土" and b in _EARTH_BRANCHES:
        found.append(text["daily_earth"].format(this=scope, stems=stems))
    return found[:2]
