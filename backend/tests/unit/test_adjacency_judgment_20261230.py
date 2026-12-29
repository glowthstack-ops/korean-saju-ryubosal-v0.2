"""인접 점검 4단계(2026-12-30) — 떨어진 합의 판정 교정.

근거: doc/v2_2/ADJACENCY_AUDIT_2026-12-29.md §11~13. 채택한 것만 지킨다.

- 合化 확정의 자리 조건: 떨어진 천간합·육합은 化 확정으로 올리지 않는다(월간–시간 천간합은 붙은 것).
- 격국의 월지 합거: 월지에 붙은 육합만.
- 연간–시간 천간합: 합반·거관유살·기신합거·탐합망극, 용신 합반 감산, 정관격의 정관 합거에서 뺀다.
- 떨어져 있고 그 오행이 천간에 없는 반합: 판정에서 빼고 표시 전용 목록으로 싣는다.

미채택(반례로 지킨다): 월간–시간 천간합의 약화 해제, 충의 통근 감산에 거리 조건.
"""

from __future__ import annotations

from datetime import date, time

from saju_manse_analysis.relations.hap_modes import (
    HAP_EXPERIMENTS,
    SIX_GAP_NOTE,
    WEAK_HALF_NOTE,
    BranchHapResolution,
    natal_stem_pair_gate,
    resolve_branch_hap,
    resolve_stem_hap,
)
from saju_manse_analysis.structure import geokguk_eval
from saju_manse_analysis.structure.structure_analysis import WEAK_HALF_HARMONY_NOTE

from saju_api.services import chat_service
from saju_api.services.manse_service import calculate
from saju_engines.chart_interpretation import WEAK_HALF_MARK, WEAK_HALF_RULE
from saju_engines.hap_lines import natal_hap_mode_lines
from saju_engines.structure_patterns import detect_structure_patterns
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.pillar_gap import is_adjacent

_TODAY = date(2026, 12, 30)


def _chart(d: date, t: time, gender: str) -> ManseV2Result:
    return calculate(
        BirthInput(birth_date=d, birth_time=t, birth_place_name="서울", gender=gender)
    )


def _ganji(r: ManseV2Result) -> str:
    p = r.pillars
    assert p is not None and p.hour is not None
    return " ".join(x.ganji for x in (p.year, p.month, p.day, p.hour))


def _transform(r: ManseV2Result, members: str):
    sa = r.structure_analysis
    assert sa is not None
    hits = [t for t in sa.transformed_candidates if "".join(t.members) == members]
    assert len(hits) == 1, [("".join(t.members), t.confirmed) for t in sa.transformed_candidates]
    return hits[0]


def _pattern_ids(r: ManseV2Result) -> set[str]:
    return {p.pattern_id for p in detect_structure_patterns(r)}


# ── 合化 확정의 자리 조건 ──────────────────────────────────────────────────────
def test_separated_six_combination_is_not_confirmed() -> None:
    # 辛未 丁酉 乙未 庚辰 — 월지 酉·시지 辰 육합(한 칸 건넘). 化 金 확정으로 올리지 않는다.
    r = _chart(date(1991, 9, 22), time(8, 14), "male")
    assert _ganji(r) == "辛未 丁酉 乙未 庚辰"
    t = _transform(r, "酉辰")
    assert not t.confirmed and "자리:격위" in t.blockers
    assert t.possible  # 가합(possible)과 점수는 건드리지 않는다
    # 반례 — 戊寅 辛酉 戊辰 癸丑: 월지 酉·일지 辰이 붙어 있다. 확정 그대로.
    adj = _chart(date(1998, 9, 18), time(1, 52), "male")
    assert _ganji(adj) == "戊寅 辛酉 戊辰 癸丑"
    t_adj = _transform(adj, "酉辰")
    assert t_adj.confirmed and not any(b.startswith("자리:") for b in t_adj.blockers)


def test_separated_stem_combination_is_not_confirmed() -> None:
    # 己酉 丁丑 甲寅 甲戌 — 연간 己와 일간 甲(한 칸 건넘)·시간 甲(멀리). 둘 다 확정 아님.
    r = _chart(date(1970, 2, 3), time(20, 19), "male")
    assert _ganji(r) == "己酉 丁丑 甲寅 甲戌"
    sa = r.structure_analysis
    assert sa is not None
    stem_checks = [
        t for t in sa.transformed_candidates if set(t.members) == {"己", "甲"}
    ]
    assert stem_checks and all(not t.confirmed for t in stem_checks)
    assert any("자리:격위" in t.blockers for t in stem_checks)
    # 사이 글자가 합 글자를 극하면 '간격극' — 戊午 庚申 庚午 乙酉: 월간 庚·시간 乙 사이의 일간 庚.
    blocked = _chart(date(1978, 9, 5), time(18, 26), "male")
    assert _ganji(blocked) == "戊午 庚申 庚午 乙酉"
    b_sa = blocked.structure_analysis
    assert b_sa is not None
    assert any(
        "자리:간격극" in t.blockers and not t.confirmed for t in b_sa.transformed_candidates
    )


def test_month_hour_stem_combination_stays_confirmed() -> None:
    # 반례 — 壬寅 甲辰 丁亥 己酉: 월간 甲·시간 己는 일간만 사이에 둔 자리라 붙은 것으로 본다.
    r = _chart(date(1962, 4, 19), time(17, 40), "female")
    assert _ganji(r) == "壬寅 甲辰 丁亥 己酉"
    t = _transform(r, "甲己")
    assert t.confirmed and not any(b.startswith("자리:") for b in t.blockers)


def test_natal_stem_pair_gate() -> None:
    r = _chart(date(1978, 9, 5), time(18, 26), "male")  # 戊午 庚申 庚午 乙酉
    assert r.pillars is not None
    assert natal_stem_pair_gate(r.pillars, "month", "hour") == (True, False)  # 간격극
    assert natal_stem_pair_gate(r.pillars, "day", "hour") == (False, False)  # 붙음
    assert natal_stem_pair_gate(r.pillars, "year", "luck") == (False, False)  # 원국 자리 아님
    far = _chart(date(2003, 9, 9), time(23, 41), "female")  # 癸未 辛酉 丙戌 戊子
    assert far.pillars is not None
    assert natal_stem_pair_gate(far.pillars, "year", "hour") == (False, True)  # 격위 약화


# ── 격국의 월지 합거 ──────────────────────────────────────────────────────────
def test_month_combined_away_needs_adjacent_six_combination() -> None:
    # 丙午 辛卯 辛未 戊戌 — 월지 卯·시지 戌 육합(한 칸 건넘)은 월지 합거로 세지 않는다.
    r = _chart(date(1966, 3, 13), time(21, 24), "female")
    assert _ganji(r) == "丙午 辛卯 辛未 戊戌"
    sa = r.structure_analysis
    assert sa is not None
    assert any(
        i.relation_type == "six_combination" and set(i.positions) == {"month", "hour"}
        for i in sa.interactions
    )
    assert not geokguk_eval._geoksin_combined_away(sa)
    # 반례 — 戊寅 辛酉 戊辰 癸丑: 월지 酉·일지 辰은 붙은 육합이다.
    adj = _chart(date(1998, 9, 18), time(1, 52), "male").structure_analysis
    assert adj is not None and geokguk_eval._geoksin_combined_away(adj)


# ── 연간–시간 천간합 ──────────────────────────────────────────────────────────
def test_year_hour_stem_combination_is_not_bind() -> None:
    # 癸未 辛酉 丙戌 戊子 — 연간 癸·시간 戊 합. 합반·기신합거·탐합망극이 서지 않는다.
    r = _chart(date(2003, 9, 9), time(23, 41), "female")
    assert _ganji(r) == "癸未 辛酉 丙戌 戊子"
    assert r.pillars is not None
    far = [x for x in resolve_stem_hap(r.pillars, {}) if x.far_weakened]
    assert [("".join(x.pair), x.hap_mode) for x in far] == [("癸戊", "bind")]
    assert not {"HAPBAN", "GISIN_HAPGEO", "TAMHAP_MANGGEUK"} & _pattern_ids(r)
    # 반례 — 辛亥 丙申 庚寅 辛巳: 월간 丙·시간 辛 합은 지금처럼 합반으로 센다(약화 표기는 그대로).
    mh = _chart(date(1971, 9, 2), time(10, 40), "female")
    assert _ganji(mh) == "辛亥 丙申 庚寅 辛巳"
    assert mh.pillars is not None
    month_hour = [
        x for x in resolve_stem_hap(mh.pillars, {}) if set(x.positions) == {"month", "hour"}
    ]
    assert month_hour and all(x.weakened and not x.far_weakened for x in month_hour)
    assert "HAPBAN" in _pattern_ids(mh)


def test_year_hour_stem_combination_does_not_bind_yongsin() -> None:
    # 辛酉 己亥 己酉 丙寅 — 용신 火(시간 丙)와 연간 辛의 합. 용신 합반 감산을 넣지 않는다.
    r = _chart(date(1981, 11, 27), time(4, 58), "male")
    assert _ganji(r) == "辛酉 己亥 己酉 丙寅"
    y = r.yongsin_analysis
    assert y is not None
    yong = next(er for er in y.operational_roles if er.canonical_role == "용신")
    assert "yongsin_bound" not in yong.operability_factors
    assert yong.operability == 0.8


def test_year_hour_officer_combination_is_not_combined_away() -> None:
    # 丙申 庚寅 辛未 辛卯 — 정관 丙(연간)과 시간 辛의 합. 정관 합거(병)로 세지 않는다.
    r = _chart(date(1956, 3, 5), time(5, 42), "male")
    assert _ganji(r) == "丙申 庚寅 辛未 辛卯"
    assert r.geokguk is not None and r.geokguk.main_structure == "정관격"
    assert r.geokguk.evaluation is not None
    assert "officer_combined_away" not in r.geokguk.evaluation.damage_types
    # 반례 — 乙亥 庚辰 戊子 庚申: 정관 乙(연간)과 월간 庚은 붙은 합이다. 합거 그대로.
    adj = _chart(date(1995, 4, 27), time(15, 59), "male")
    assert _ganji(adj) == "乙亥 庚辰 戊子 庚申"
    assert adj.geokguk is not None and adj.geokguk.evaluation is not None
    assert "officer_combined_away" in adj.geokguk.evaluation.damage_types


# ── 떨어진 반합 ───────────────────────────────────────────────────────────────
def test_separated_half_harmony_without_stem_is_display_only() -> None:
    # 己卯 甲戌 庚子 壬午 — 월지 戌·시지 午 반합(火)인데 천간에 火가 없다.
    r = _chart(date(1999, 10, 15), time(12, 27), "male")
    assert _ganji(r) == "己卯 甲戌 庚子 壬午"
    sa = r.structure_analysis
    assert sa is not None
    assert [("".join(i.members), i.gap) for i in sa.weak_interactions] == [("戌午", "skip")]
    weak = sa.weak_interactions[0]
    assert weak.stability_effect == 0.0 and WEAK_HALF_HARMONY_NOTE in weak.notes
    assert not any(i.relation_type == "half_harmony" for i in sa.interactions)
    assert "CHUNGJUNG_BONGHAP" not in _pattern_ids(r)  # 충을 풀어 주는 합으로 세지 않는다


def test_separated_half_harmony_with_stem_is_kept() -> None:
    # 반례 — 丙午 丁酉 乙未 丙戌: 연지 午·시지 戌 반합(火)이 떨어져 있어도 천간에 丙·丁이 있다.
    r = _chart(date(1966, 10, 3), time(21, 30), "male")
    assert _ganji(r) == "丙午 丁酉 乙未 丙戌"
    sa = r.structure_analysis
    assert sa is not None
    assert not sa.weak_interactions
    kept = [i for i in sa.interactions if i.relation_type == "half_harmony"]
    assert any(set(i.positions) == {"year", "hour"} for i in kept)


def test_weak_half_harmony_never_adjacent() -> None:
    # 붙은 반합은 어떤 명식에서도 표시 전용으로 빠지지 않는다.
    for d, t, g in (
        (date(2007, 6, 26), time(2, 22), "female"),   # 丁亥 丙午 辛卯 己丑 — 亥卯 연–일
        (date(1990, 3, 10), time(19, 45), "female"),  # 庚午 己卯 甲戌 甲戌 — 午戌 연–일·연–시
        (date(1980, 11, 22), time(9, 40), "male"),
    ):
        r = _chart(d, t, g)
        sa, p = r.structure_analysis, r.pillars
        assert sa is not None and p is not None
        for i in sa.weak_interactions:
            assert i.relation_type == "half_harmony"
            for a in i.positions:
                for b in i.positions:
                    same = str(getattr(p, a).branch) == str(getattr(p, b).branch)
                    assert same or not is_adjacent(a, b)


def test_prompt_marks_weak_half_harmony() -> None:
    weak = BirthInput(
        birth_date=date(1999, 10, 15), birth_time=time(12, 27),
        birth_place_name="서울", gender="male",
    )
    out = chat_service.chat(weak, "내 사주에 있는 합은 어떤 영향을 줘?", _TODAY, dry_run=True)
    prompt = out.prompt_preview or ""
    relation_line = next(ln for ln in prompt.splitlines() if ln.startswith("원국 관계: "))
    assert f"[한 칸 건넘] {WEAK_HALF_MARK}" in relation_line
    assert WEAK_HALF_RULE in prompt
    # 반례 — 떨어진 반합이 없는 명식에는 표기도 읽는 법도 실리지 않는다.
    plain = BirthInput(
        birth_date=date(1980, 11, 22), birth_time=time(9, 40),
        birth_place_name="서울", gender="male",
    )
    plain_prompt = chat_service.chat(
        plain, "내 사주에 있는 합은 어떤 영향을 줘?", _TODAY, dry_run=True
    ).prompt_preview or ""
    assert WEAK_HALF_MARK not in plain_prompt and WEAK_HALF_RULE not in plain_prompt



# ── 합 작용 줄(지지합 판정기)의 같은 기준 ─────────────────────────────────────
def _branch_hap(r: ManseV2Result, kind: str, members: set[str]) -> BranchHapResolution:
    assert r.pillars is not None
    hits = [
        h for h in resolve_branch_hap(r.pillars, {})
        if h.kind == kind and set(h.members) == members
    ]
    assert len(hits) == 1, [(h.kind, h.members) for h in resolve_branch_hap(r.pillars, {})]
    return hits[0]


def test_branch_hap_separated_six_is_not_confirmed_in_hap_line() -> None:
    # 辛未 丁酉 乙未 庚辰 — 구조 분석이 '자리:격위'로 막는 酉辰 육합.
    # 합 작용 줄도 확정으로 적지 않는다.
    r = _chart(date(1991, 9, 22), time(8, 14), "male")
    h = _branch_hap(r, "six", {"酉", "辰"})
    assert h.transform_tier == "conditional" and h.hap_mode == "bind"
    assert SIX_GAP_NOTE in h.notes
    line = next(ln for ln in natal_hap_mode_lines(r) if ln.startswith("酉辰合"))
    assert "化 확정" not in line and line.endswith("隔位 약화")


def test_branch_hap_adjacent_six_stays_confirmed() -> None:
    # 반례 — 戊寅 辛酉 戊辰 癸丑 의 월지 酉·일지 辰 육합은 붙어 있어 종전대로 化 확정이다.
    r = _chart(date(1998, 9, 18), time(1, 52), "male")
    h = _branch_hap(r, "six", {"酉", "辰"})
    assert h.transform_tier == "confirmed" and h.hap_mode == "transform"
    assert SIX_GAP_NOTE not in h.notes
    line = next(ln for ln in natal_hap_mode_lines(r) if ln.startswith("酉辰合"))
    assert "化 확정" in line and "隔位" not in line


def test_branch_hap_gap_rule_can_be_switched_off(monkeypatch) -> None:
    # 반례 — 스위치를 끄면 종전 등급(떨어진 육합도 化 확정)으로 돌아간다.
    monkeypatch.setitem(HAP_EXPERIMENTS, "natal_gap_tier", False)
    r = _chart(date(1991, 9, 22), time(8, 14), "male")
    assert _branch_hap(r, "six", {"酉", "辰"}).transform_tier == "confirmed"


def test_branch_hap_weak_half_is_marked() -> None:
    # 己卯 甲戌 庚子 壬午 — 구조 분석이 '힘 약함'으로 뺀 午戌 반합.
    # 합 작용 줄도 불성·힘 약함으로 적는다.
    r = _chart(date(1999, 10, 15), time(12, 27), "male")
    h = _branch_hap(r, "half", {"午", "戌"})
    assert h.transform_tier == "none" and WEAK_HALF_NOTE in h.notes
    line = next(ln for ln in natal_hap_mode_lines(r) if "반합" in ln and "午" in ln and "戌" in ln)
    assert line.endswith("힘 약함")


def test_branch_hap_half_with_stem_is_not_marked() -> None:
    # 반례 — 丙午 丁酉 乙未 丙戌 은 火가 천간에 나와 있어 떨어진 午戌 반합도 표기하지 않는다.
    r = _chart(date(1966, 10, 3), time(21, 30), "male")
    h = _branch_hap(r, "half", {"午", "戌"})
    assert WEAK_HALF_NOTE not in h.notes
    assert not any(ln.endswith("힘 약함") for ln in natal_hap_mode_lines(r))


def test_branch_hap_luck_combination_ignores_gap_rule() -> None:
    # 반례 — 운이 낀 합에는 자리 조건을 쓰지 않는다(운 글자에는 자리가 없다).
    r = _chart(date(1991, 9, 22), time(8, 14), "male")
    assert r.pillars is not None
    luck = [h for h in resolve_branch_hap(r.pillars, {}, luck_branches=["辰"]) if h.luck_origin]
    assert luck and all(SIX_GAP_NOTE not in h.notes and WEAK_HALF_NOTE not in h.notes for h in luck)


# ── 미채택 항목은 그대로 ──────────────────────────────────────────────────────
def test_clash_root_reduction_ignores_distance() -> None:
    # 통근의 충 감산은 거리와 무관하게 그대로다(붙은 충만 세는 안은 문헌 실례와 어긋나 미채택).
    r = _chart(date(1980, 11, 22), time(9, 40), "male")  # 庚申 丁亥 己亥 己巳 — 亥巳 충
    fa = r.force_analysis
    assert fa is not None
    by_pos = {(x.position, x.branch): x.reliability for x in fa.rooting.roots}
    clashed = {rel for (pos, br), rel in by_pos.items() if br in ("亥", "巳")}
    assert clashed and all(v <= 0.75 for v in clashed)  # 월지 亥(시지와 한 칸 건넌 충)도 감산
