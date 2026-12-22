"""두 사람 교차 작용표 — 두 명식의 네 기둥을 자리별로 맞대어 본 합·충·극·육합·원진·귀문·형·파.

데굴님 승인(2026-12-22, doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_SERIES_20261203.md §16): "제안대로 진행" —
궁합 엔진(`compatibility_engine`)은 일주끼리만 본다. 이 모듈은 연·월·일·시 네 기둥을 서로 엇갈려
작용을 계산해 궁합 블록에 싣는다.

원칙
- 서술 전용이다. 궁합의 보완·마찰 수, 끌림 등급, 신호 목록을 바꾸지 않는다.
- 성립 판정은 엔진 표만 읽는다 — `constants` 의 천간합·천간충·오행 극·육합·충·형·파·삼합, 신살
  카탈로그의 원진·귀문·천을귀인. 새 표를 만들지 않는다(해·자형·방합은 싣지 않는다).
- 같은 자리끼리(연주↔연주 …)의 작용이 본 재료다. 다른 자리끼리의 작용은 건수만 싣는다.
- 육합 쌍에 함께 걸린 파·형(寅亥의 파, 巳申의 형·파)은 육합의 겹침으로만 적는다(합 체계 P0 관례).
- 작용 건수·삼합 성립으로 인연이 있다·없다를 정하지 않는다. 같은 자리 작용 건수 줄은 양 끝
  (여덟 자리 중 0곳·4곳 이상)에만, 두 사람 모두 네 기둥이 있을 때만 싣는다. 건수는 글자 쌍
  (자리 × 천간/지지) 단위로 센다 — 한 글자 쌍에 원진·귀문이 함께 걸려도 한 곳이다.
- 형은 두 갈래로 적는다 — 두 글자 형(삼형 가운데 두 글자·子卯)은 표의 한 행, 두 사람의 글자를 모아
  삼형 세 글자가 갖춰진 경우는 따로 한 줄. '떠나지 못하고 붙든다'는 풀이는 뒤쪽에만 단다.

문구는 `interpretations/pair_cross_text.json` 에서 고르기만 한다(스키마·lint 는 dictionaries.py).
"""

from __future__ import annotations

import json
import re
from collections import Counter
from functools import lru_cache
from pathlib import Path

from saju_manse_analysis.sinsal.sinsal_catalog import CHEONEUL, GWIMUN, WONJIN

from saju_shared_types.constants import (
    BRANCH_BREAKS,
    BRANCH_CLASHES,
    CONTROLS,
    PUNISHMENT_MUTUAL,
    PUNISHMENT_TRIPLES,
    SIX_COMBINATIONS,
    STEM_CLASHES,
    STEM_COMBINATIONS,
    STEM_ELEMENT,
    THREE_HARMONY,
)
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.pair_cross import (
    CrossKind,
    CrossRelation,
    NobleCross,
    PairCrossTable,
    PairSide,
    TrineCompletion,
    TriplePunishment,
)
from saju_shared_types.palace_scope import PALACE_KEYS, PALACE_TABLE, PalaceKey, palace_life_legend

from . import period_v2_config

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"

#: 종류의 한글 이름(LLM 표기).
KIND_KO: dict[CrossKind, str] = {
    CrossKind.STEM_HAP: "천간합",
    CrossKind.STEM_CLASH: "천간충",
    CrossKind.STEM_CTRL: "천간극",
    CrossKind.BRANCH_SIX: "육합",
    CrossKind.BRANCH_CLASH: "지지충",
    CrossKind.BRANCH_WONJIN: "원진",
    CrossKind.BRANCH_GWIMUN: "귀문",
    CrossKind.BRANCH_PUNISH: "형",
    CrossKind.BRANCH_BREAK: "파",
}
#: 같은 자리 작용 건수에 세는 종류 — 극·파는 세지 않는다. 건수는 이 종류가 하나라도 걸린
#: 글자 쌍(연·월·일·시 × 천간/지지 = 여덟 자리)의 수다.
CORE_KINDS: frozenset[CrossKind] = frozenset({
    CrossKind.STEM_HAP, CrossKind.STEM_CLASH, CrossKind.BRANCH_SIX, CrossKind.BRANCH_CLASH,
    CrossKind.BRANCH_WONJIN, CrossKind.BRANCH_GWIMUN, CrossKind.BRANCH_PUNISH,
})
#: 건수 줄을 싣는 문턱 — 여덟 자리 중 이 수 이상에서 맞물리면 '얽힌 데가 많은 사이'.
#: 가상 명식 4,000쌍 측정: 0곳 8.2% · 4곳 이상 12.0% · 5곳 이상 3.0%(대조 문서 §16).
SAME_COUNT_MANY = 4
_STEM_KINDS = (CrossKind.STEM_HAP, CrossKind.STEM_CLASH, CrossKind.STEM_CTRL)
_KIND_ORDER: tuple[CrossKind, ...] = tuple(KIND_KO)
#: 삼합의 가운데 글자 → (세 글자 이름, 문구 id).
_TRINE_NAME: dict[Branch, tuple[str, str]] = {
    Branch.JA: ("申子辰", "trine_center_ja"),
    Branch.O: ("寅午戌", "trine_center_o"),
    Branch.MYO: ("亥卯未", "trine_center_myo"),
    Branch.YU: ("巳酉丑", "trine_center_yu"),
}
#: 삼형 세 글자 이름(엔진 표 `PUNISHMENT_TRIPLES` 순서).
_TRIPLE_NAMES: tuple[str, ...] = ("寅巳申", "丑戌未")
_STEM_POS_KO: dict[PalaceKey, str] = {
    "year": "연간", "month": "월간", "day": "일간", "hour": "시간",
}
_BRANCH_POS_KO: dict[PalaceKey, str] = {
    "year": "연지", "month": "월지", "day": "일지", "hour": "시지",
}


@lru_cache(maxsize=4)
def _texts(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, str]:
    """문구 사전(id → 문구, 프로세스 캐시)."""
    path = dictionaries_dir / "interpretations" / "pair_cross_text.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    return {it["id"]: it["text"] for it in data["items"]}


def _glyphs(result: ManseV2Result) -> dict[PalaceKey, tuple[Stem, Branch]]:
    """자리 → (천간, 지지). 원국이 없으면 빈 dict, 시주 미상이면 시주가 빠진다."""
    out: dict[PalaceKey, tuple[Stem, Branch]] = {}
    if result.pillars is None:
        return out
    for key in PALACE_KEYS:
        pil = getattr(result.pillars, key, None)
        if pil is None:
            continue
        try:
            out[key] = (Stem(str(pil.stem)), Branch(str(pil.branch)))
        except ValueError:
            continue
    return out


def stem_cross_kind(a: Stem, b: Stem) -> tuple[CrossKind, PairSide | None] | None:
    """두 천간 사이의 작용 — 합 > 충 > 극 순서로 하나만(없으면 None).

    Returns:
        (종류, 극하는 쪽). 극하는 쪽은 천간극에만 있고 'a' = 앞 글자 쪽, 'b' = 뒤 글자 쪽.
    """
    if a != b and frozenset({a, b}) in STEM_COMBINATIONS:
        return CrossKind.STEM_HAP, None
    if frozenset({a.value, b.value}) in STEM_CLASHES:
        return CrossKind.STEM_CLASH, None
    ea, eb = STEM_ELEMENT[a], STEM_ELEMENT[b]
    if CONTROLS[ea] == eb:
        return CrossKind.STEM_CTRL, "a"
    if CONTROLS[eb] == ea:
        return CrossKind.STEM_CTRL, "b"
    return None


def branch_cross_kinds(a: Branch, b: Branch) -> list[tuple[CrossKind, bool]]:
    """두 지지 사이의 작용 목록 — (종류, 육합의 겹침인가).

    순서는 육합·충·원진·귀문·형·파. 육합 쌍에 함께 걸린 형·파는 겹침으로 표시한다.
    형은 삼형 가운데 서로 다른 두 글자 또는 子卯(자형은 싣지 않는다).
    """
    pair = frozenset({a, b})
    six = pair in SIX_COMBINATIONS
    out: list[tuple[CrossKind, bool]] = []
    if six:
        out.append((CrossKind.BRANCH_SIX, False))
    if pair in BRANCH_CLASHES:
        out.append((CrossKind.BRANCH_CLASH, False))
    if pair in WONJIN:
        out.append((CrossKind.BRANCH_WONJIN, False))
    if pair in GWIMUN:
        out.append((CrossKind.BRANCH_GWIMUN, False))
    if pair in PUNISHMENT_MUTUAL or (
        a != b and any(pair <= triple for triple in PUNISHMENT_TRIPLES)
    ):
        out.append((CrossKind.BRANCH_PUNISH, six))
    if pair in BRANCH_BREAKS:
        out.append((CrossKind.BRANCH_BREAK, six))
    return out


def _ordered(members: frozenset[Branch], name: str, have: set[Branch]) -> list[str]:
    """`have` 가운데 `members` 에 드는 글자를 `name`(세 글자 이름) 순서로."""
    return [g for g in name if Branch(g) in members and Branch(g) in have]


def _trines(ba: set[Branch], bb: set[Branch]) -> list[TrineCompletion]:
    """두 사람의 지지를 모아 갖춰진 삼합 — 둘이 모여 갖춰짐 / 한쪽이 혼자 갖춤."""
    out: list[TrineCompletion] = []
    for members, element, center in THREE_HARMONY:
        a_full, b_full = members <= ba, members <= bb
        name = _TRINE_NAME[center][0]
        a_g, b_g = _ordered(members, name, ba), _ordered(members, name, bb)
        holders: list[PairSide] = []
        if center in ba:
            holders.append("a")
        if center in bb:
            holders.append("b")
        if not a_full and not b_full and members <= (ba | bb):
            felt: PairSide | None = None
            if holders == ["a"]:
                felt = "b"
            elif holders == ["b"]:
                felt = "a"
            out.append(TrineCompletion(
                name=name, element=str(element), center=str(center), mode="joint",
                a_glyphs=a_g, b_glyphs=b_g, center_holders=holders, felt_more=felt,
            ))
        elif a_full != b_full and (b_g if a_full else a_g):
            whole: PairSide = "a" if a_full else "b"
            out.append(TrineCompletion(
                name=name, element=str(element), center=str(center), mode="one_side",
                a_glyphs=a_g, b_glyphs=b_g, center_holders=holders,
                felt_more="b" if a_full else "a", whole_side=whole,
            ))
    return out


def _triple_punishments(ba: set[Branch], bb: set[Branch]) -> list[TriplePunishment]:
    """두 사람의 지지를 모아 갖춰진 삼형 — 어느 쪽도 혼자서는 못 갖춘 경우만."""
    out: list[TriplePunishment] = []
    for triple, name in zip(PUNISHMENT_TRIPLES, _TRIPLE_NAMES, strict=True):
        if triple <= ba or triple <= bb or not triple <= (ba | bb):
            continue
        out.append(TriplePunishment(
            name=name, a_glyphs=_ordered(triple, name, ba), b_glyphs=_ordered(triple, name, bb),
        ))
    return out


def _noble(
    owner: PairSide, owner_glyphs: dict[PalaceKey, tuple[Stem, Branch]],
    holder_glyphs: dict[PalaceKey, tuple[Stem, Branch]],
) -> NobleCross | None:
    """owner 일간의 천을귀인 글자를 다른 쪽이 지지에 가졌는가(없으면 None)."""
    if "day" not in owner_glyphs:
        return None
    day_stem = owner_glyphs["day"][0]
    targets = set(CHEONEUL.get(day_stem, []))
    positions = [k for k in PALACE_KEYS if k in holder_glyphs and holder_glyphs[k][1] in targets]
    if not positions:
        return None
    return NobleCross(
        owner=owner, day_stem=str(day_stem), holder_positions=positions,
        holder_glyphs=[str(holder_glyphs[k][1]) for k in positions],
    )


def analyze_pair_cross(
    a: ManseV2Result | None, b: ManseV2Result | None, *,
    a_label: str = "본인", b_label: str = "상대",
) -> PairCrossTable | None:
    """두 명식의 교차 작용표를 계산한다 — 한쪽이라도 원국이 없으면 None.

    Args:
        a: 본인(기준) 만세력 결과.
        b: 상대 만세력 결과.
        a_label: 본인 호칭.
        b_label: 상대 호칭.
    """
    if a is None or b is None:
        return None
    ga, gb = _glyphs(a), _glyphs(b)
    if "day" not in ga or "day" not in gb:
        return None
    same: list[CrossRelation] = []
    other: list[CrossRelation] = []
    for pa in PALACE_KEYS:
        for pb in PALACE_KEYS:
            if pa not in ga or pb not in gb:
                continue
            bucket = same if pa == pb else other
            (sa, bra), (sb, brb) = ga[pa], gb[pb]
            stem = stem_cross_kind(sa, sb)
            if stem is not None:
                bucket.append(CrossRelation(
                    kind=stem[0], a_pos=pa, b_pos=pb, a_glyph=str(sa), b_glyph=str(sb),
                    same_position=pa == pb, controller=stem[1],
                ))
            for kind, overlap in branch_cross_kinds(bra, brb):
                bucket.append(CrossRelation(
                    kind=kind, a_pos=pa, b_pos=pb, a_glyph=str(bra), b_glyph=str(brb),
                    same_position=pa == pb, overlap=overlap,
                ))
    ba, bb = {v[1] for v in ga.values()}, {v[1] for v in gb.values()}
    nobles = [n for n in (_noble("a", ga, gb), _noble("b", gb, ga)) if n is not None]
    return PairCrossTable(
        a_label=a_label, b_label=b_label,
        positions=[k for k in PALACE_KEYS if k in ga and k in gb],
        same=same, other=other,
        trines=_trines(ba, bb),
        triple_punishments=_triple_punishments(ba, bb),
        nobles=nobles,
        core_same_count=len({
            (r.a_pos, r.kind in _STEM_KINDS)
            for r in same if r.kind in CORE_KINDS and not r.overlap
        }),
        full_pillars=len(ga) == 4 and len(gb) == 4,
    )


# ── 렌더 ─────────────────────────────────────────────────────────────────────

PAIR_CROSS_HEADER = (
    "[두 사람 교차 작용표 — 엔진 계산값(서술 전용 · 보완/마찰 수와 끌림 등급의 근거 아님)]"
)
PAIR_CROSS_RULE = (
    "읽는 법: ①같은 자리끼리(연주↔연주 …) 맞물린 작용이 본 재료다 — 다른 자리끼리의 작용은 건수만 "
    "싣고, 약한 연결이 있다는 정도로만 말한다. ②합·충·극은 좋고 나쁨이 아니라 두 사람이 얽히는 "
    "모양이다 — 작용의 건수나 삼합으로 인연이 있다·없다, 궁합이 좋다·나쁘다를 정하지 않는다. "
    "③사용자가 두 사람 사이에 합·충·극·삼합·원진·귀인이 있는지 물으면 이 표의 값으로 답한다 — "
    "표에 없는 작용을 만들어 내지 않는다. ④작용이 어느 삶의 영역에서 드러나기 쉬운지는 아래 자리 "
    "범례로만 풀고, 길흉·시기는 이 표로 정하지 않는다. ⑤아래 결 풀이는 그대로 옮기지 말고 두 "
    "사람의 관계(연인·부부·가족·친구·동료)에 맞춰 풀어 쓴다."
)


def _side_label(table: PairCrossTable, side: PairSide) -> str:
    return table.a_label if side == "a" else table.b_label


def _row_text(table: PairCrossTable, rels: list[CrossRelation]) -> str:
    """같은 글자 쌍에 걸린 작용들을 한 행으로 — 종류 이름, 극이면 방향, 겹침 표기."""
    main = [r for r in rels if not r.overlap]
    overlap = [KIND_KO[r.kind] for r in rels if r.overlap]
    parts: list[str] = []
    for r in main:
        if r.kind is CrossKind.STEM_CTRL and r.controller is not None:
            taker = _side_label(table, r.controller)
            giver = _side_label(table, "b" if r.controller == "a" else "a")
            hit, target = (
                (r.a_glyph, r.b_glyph) if r.controller == "a" else (r.b_glyph, r.a_glyph)
            )
            parts.append(
                f"천간극({taker} 쪽 {hit}이 {giver} 쪽 {target}을 극 — 얻어 가는 쪽 {taker}, "
                f"내주는 쪽 {giver})"
            )
        else:
            parts.append(KIND_KO[r.kind])
    text = "·".join(parts)
    if overlap:
        text += f"({'·'.join(overlap)} 겹침)"
    return text


def _same_rows(table: PairCrossTable) -> list[str]:
    """같은 자리 작용 행 — 자리(연→시) × 천간/지지 순서."""
    rows: list[str] = []
    for pos in PALACE_KEYS:
        for stem_layer in (True, False):
            rels = [
                r for r in table.same
                if r.a_pos == pos and (r.kind in _STEM_KINDS) is stem_layer
            ]
            if not rels:
                continue
            layer = "천간" if stem_layer else "지지"
            first = rels[0]
            rows.append(
                f"- {PALACE_TABLE[pos].pillar_ko} {layer}: {table.a_label} {first.a_glyph} · "
                f"{table.b_label} {first.b_glyph} — {_row_text(table, rels)}"
            )
    return rows


def _ctrl_balance(table: PairCrossTable) -> str | None:
    """같은 자리 천간극의 방향 균형 한 줄 — 서로 하나씩 / 한 방향으로만 2건 이상(그 밖은 None)."""
    ctrl = Counter(
        r.controller for r in table.same if r.kind is CrossKind.STEM_CTRL and r.controller
    )
    texts = _texts()
    if ctrl["a"] and ctrl["b"]:
        return texts["ctrl_balance_mutual"]
    directions: tuple[tuple[PairSide, PairSide], ...] = (("a", "b"), ("b", "a"))
    for side, other in directions:
        if ctrl[side] >= 2 and not ctrl[other]:
            return texts["ctrl_balance_one_sided"].format(
                taker=_side_label(table, side), giver=_side_label(table, other),
            )
    return None


def _other_counts(table: PairCrossTable) -> str:
    """다른 자리끼리의 작용 건수 — '천간합 2 · 육합 1'(겹침 제외, 없으면 빈 문자열)."""
    cnt = Counter(r.kind for r in table.other if not r.overlap)
    return " · ".join(f"{KIND_KO[k]} {cnt[k]}" for k in _KIND_ORDER if cnt[k])


def _trine_lines(table: PairCrossTable) -> list[str]:
    """둘이 모여 갖춰진 삼합 줄 — 사실 한 줄 + 가운데 글자 체감 + 체감이 큰 쪽."""
    texts = _texts()
    out: list[str] = []
    for t in table.trines:
        a_part = f"{table.a_label} {'·'.join(t.a_glyphs) or '없음'}"
        b_part = f"{table.b_label} {'·'.join(t.b_glyphs) or '없음'}"
        center_id = _TRINE_NAME[Branch(t.center)][1]
        holders = [_side_label(table, s) for s in t.center_holders]
        if t.mode == "joint":
            head = (
                f"- 삼합 {t.name}({t.element}) — 둘이 모여 갖춰짐: {a_part} + {b_part}. "
                f"가운데 글자 {t.center} 보유: {'·'.join(holders)}."
            )
            notes = [texts[center_id]]
            if t.felt_more is not None:
                absent = _side_label(table, t.felt_more)
                holder = _side_label(table, "b" if t.felt_more == "a" else "a")
                notes.append(texts["trine_felt_absent"].format(who=f"{absent} 쪽"))
                notes.append(texts["trine_felt_holder"].format(who=f"{holder} 쪽"))
            else:
                notes.append(texts["trine_felt_holder"].format(who="두 사람 양쪽"))
        else:
            assert t.whole_side is not None and t.felt_more is not None
            whole, part = _side_label(table, t.whole_side), _side_label(table, t.felt_more)
            head = (
                f"- 삼합 {t.name}({t.element}) — {whole} 혼자 이미 갖춤: {a_part} · {b_part}."
            )
            notes = [
                texts["trine_one_side_complete"].format(whole=whole, part=part), texts[center_id],
            ]
        out.append(head)
        out.extend(f"  · {n}" for n in notes)
    if out:
        out.append(f"  · {texts['trine_note']}")
    return out


def _noble_lines(table: PairCrossTable) -> list[str]:
    """천을귀인 교차 보조 줄 — 방향별 한 줄."""
    texts = _texts()
    out: list[str] = []
    for n in table.nobles:
        owner = _side_label(table, n.owner)
        holder = _side_label(table, "b" if n.owner == "a" else "a")
        where = "·".join(
            f"{_BRANCH_POS_KO[p]} {g}"
            for p, g in zip(n.holder_positions, n.holder_glyphs, strict=True)
        )
        out.append("- 천을귀인 교차(보조): " + texts["noble_cross"].format(
            owner=owner, holder=holder, stem=n.day_stem, where=where,
        ))
    return out


def pair_cross_lines(table: PairCrossTable | None) -> list[str]:
    """교차 작용표의 LLM 블록 줄 — 표가 없으면 빈 목록.

    머리말·읽는 법·자리 범례 → 같은 자리 작용 행과 결 풀이 → 다른 자리 건수 → 삼합·삼형·천을귀인
    교차 → 같은 자리 건수 줄(양 끝만) 순서다.
    """
    if table is None:
        return []
    texts = _texts()
    lines = [
        PAIR_CROSS_HEADER, PAIR_CROSS_RULE,
        "자리 범례(그 자리의 작용이 드러나기 쉬운 삶의 영역 — 보조 단서): "
        + palace_life_legend(tuple(table.positions)),
    ]
    if not table.full_pillars:
        lines.append(
            "출생시간을 모르는 쪽이 있어 시주는 비교하지 않았다 — 시주에 있을 작용은 알 수 없다."
        )
    rows = _same_rows(table)
    lines.append("같은 자리 작용:" if rows else "같은 자리 작용: 없음")
    lines.extend(rows)
    shown = [k for k in _KIND_ORDER if any(r.kind is k and not r.overlap for r in table.same)]
    if shown:
        lines.append("결 풀이(위에 나타난 작용만):")
        lines.extend(f"- {KIND_KO[k]}: {texts[k.value]}" for k in shown)
    balance = _ctrl_balance(table)
    if balance:
        lines.append(f"- 극의 방향: {balance}")
    others = _other_counts(table)
    lines.append(
        f"다른 자리끼리의 작용(약한 연결 — 건수만): {others}" if others
        else "다른 자리끼리의 작용: 없음"
    )
    lines.extend(_trine_lines(table))
    for tp in table.triple_punishments:
        lines.append(
            f"- 삼형 {tp.name} — 둘이 모여 갖춰짐: {table.a_label} {'·'.join(tp.a_glyphs)} + "
            f"{table.b_label} {'·'.join(tp.b_glyphs)}. " + texts["samhyeong"].format(name=tp.name)
        )
    lines.extend(_noble_lines(table))
    if table.full_pillars and table.core_same_count == 0:
        lines.append(f"- 같은 자리 작용 건수: {texts['same_count_none']}")
    elif table.full_pillars and table.core_same_count >= SAME_COUNT_MANY:
        lines.append(
            "- 같은 자리 작용 건수: "
            + texts["same_count_many"].format(count=table.core_same_count)
        )
    return lines


# ── 두 사람 구조 질문 — 감지와 '물은 작용' 판정 줄 ───────────────────────────

#: 사람을 가리키는 말(관계어·지시 표현).
_PERSON = (
    r"(?:남편|아내|신랑|신부|와이프|집사람|배우자|남자\s*친구|여자\s*친구|남친|여친|애인|연인"
    r"|엄마|아빠|어머니|아버지|부모님?|아들|딸|자식|자녀|친구|언니|오빠|누나|형님?|동생"
    r"|시어머니|시아버지|장모님?|장인|상사|동료|동업자"
    r"|[이그저]\s*(?:사람|분|남자|여자|친구)|상대방?|걔|그\s*애)"
)
_SELF = r"(?<![가-힣])(?:저|나|제|내|우리|저희)"
_PERSON_RE = re.compile(_PERSON)
#: 두 사람을 함께 놓는 말 — '우리 둘'·'둘이'·'서로'·'남편이랑'·'엄마와 저'·'부모를 극하고'.
PAIR_FRAME_RE = re.compile(
    r"우리\s*(?:둘|두|사이|는|가|사주|궁합|부부|커플|관계)|저희\s*(?:둘|두|사이|는|가|부부|커플)"
    r"|둘이|둘은|둘의|둘\s*사이|둘\s*다|두\s*사람|서로|끼리"
    rf"|(?:{_PERSON}|{_SELF})\s*(?:이랑|랑|하고|와|과)(?=\s|$)"
    rf"|{_PERSON}\s*(?:을|를)\s*(?:극|충|합)"
)
#: 한 사람의 명식 안을 묻는 말 — '제 사주에'·'남편 명식에는'.
_SINGLE_CHART_RE = re.compile(
    rf"(?:{_SELF}|본인|{_PERSON})(?:의)?\s*(?:사주|명식|원국|팔자)(?:\s*(?:안|속))?"
    r"(?:에|엔|에는|에서|는|은|가|이)(?![가-힣])"
)
#: 나를 향한 귀인 — '저한테 귀인'·'제 귀인'.
_SELF_NOBLE_RE = re.compile(
    r"(?<![가-힣])(?:(?:저|나)\s*(?:한테|에게)|제|내)\s*(?:천을\s*)?귀인"
)
#: 운의 시점을 놓는 말 — '올해 충이 드나요'는 두 명식의 구조가 아니라 운을 묻는 질문이다.
_LUCK_FRAME_RE = re.compile(
    r"올해|내년|후년|작년|재작년|이번\s*(?:달|해|주)|다음\s*(?:달|해|주)|이달|요즘|대운|세운|월운"
    r"|일운|언제|시기|\d{4}\s*년|\d{1,2}\s*월"
)
#: 홑글자 합·충·극 — 앞이 한글이 아니고('궁합'·'종합' 제외) 뒤가 조사·'하다' 활용·문장 끝.
_WEAK = (
    r"(?<![가-힣])(?:{g})(?=\s*(?:이|은|는|을|를|과|와|도(?![로록])|만|하[고는면나며지]|이라|이랑"
    r"|인데|인가|일까|이에요|예요|나[는면서])|\s*[?!.,]|\s*$)"
)
_TERM_RES: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("삼합", re.compile(r"삼합|반합")),
    ("육합", re.compile(r"육합|지지\s*합")),
    ("천간합", re.compile(r"천간\s*합")),
    ("천간충", re.compile(r"천간\s*충")),
    ("지지충", re.compile(r"지지\s*충")),
    ("합", re.compile(r"합충|충합|" + _WEAK.format(g="합"))),
    ("충", re.compile(r"합충|충합|상충|" + _WEAK.format(g="충"))),
    ("극", re.compile(r"상극|" + _WEAK.format(g="극"))),
    ("원진", re.compile(r"원진")),
    ("귀문", re.compile(r"귀문")),
    ("형", re.compile(r"삼형|형살|형충")),
    ("귀인", re.compile(r"귀인")),
)
#: 두 사람 사이의 느낌을 묻는 말 — '남편이 저 만나서 편안하다는데 왜'.
_FEEL_WHY_RE = re.compile(
    rf"{_PERSON}\s*(?:이|가|은|는|도)?\s*(?:저|나|절|날)\s*(?:를|을|랑|와|하고)?\s*"
    r"만나(?:서|고|면|니|더니)[^?]*왜"
    rf"|(?<![가-힣])(?:저|나|제가|내가)\s*(?:는|은)?\s*{_PERSON}\s*(?:을|를|이랑|랑|와|과|하고)?\s*"
    r"만나(?:서|고|면|니)[^?]*왜"
)


def asked_structures(question: str) -> tuple[str, ...]:
    """질문에 든 작용 낱말 — '삼합'·'육합'·'천간합'·'천간충'·'지지충'·'합'·'충'·'극'·'원진'·'귀문'·
    '형'·'귀인' 가운데 나타난 것(정해진 순서).

    구체 낱말(삼합·육합·천간합·천간충·지지충)이 있으면 그 글자가 든 홑글자(합·충)는 싣지 않는다.
    """
    found = [name for name, rx in _TERM_RES if rx.search(question)]
    if any(n in found for n in ("삼합", "육합", "천간합")) and not re.search(
        r"합충|충합|" + _WEAK.format(g="합"),
        re.sub(r"삼합|반합|육합|천간\s*합|지지\s*합", "", question),
    ):
        found = [n for n in found if n != "합"]
    if any(n in found for n in ("천간충", "지지충")) and not re.search(
        r"합충|충합|상충|" + _WEAK.format(g="충"), re.sub(r"천간\s*충|지지\s*충", "", question)
    ):
        found = [n for n in found if n != "충"]
    return tuple(found)


def is_pair_structure_question(question: str, *, partner_attached: bool = False) -> bool:
    """두 사람 사이의 합·충·극·삼합·원진·귀인을 묻는 질문인가.

    작용 낱말이 있고, 두 사람을 함께 놓는 말('우리 둘'·'남편이랑'·'엄마와 저')이 있어야 한다.
    상대 명식이 첨부된 턴(`partner_attached`)은 두 사람을 놓는 말이 없어도 성립하되, 한 사람의
    명식 안을 묻는 말('제 사주에 합이 많은데')이면 성립하지 않는다. '귀인'만 있는 질문은 사람을
    가리키는 말이 함께 있어야 한다('이 사람이 저한테 귀인인가요'). 운의 시점을 놓는 말(올해·
    내년·대운·언제 …)이 있으면 두 명식의 구조가 아니라 운을 묻는 질문이라 성립하지 않는다.
    """
    terms = asked_structures(question)
    if not terms or _LUCK_FRAME_RE.search(question):
        return False
    if terms == ("귀인",):
        return bool(_PERSON_RE.search(question)) or (
            partner_attached and bool(_SELF_NOBLE_RE.search(question))
        )
    if PAIR_FRAME_RE.search(question):
        return True
    return partner_attached and not _SINGLE_CHART_RE.search(question)


def is_pair_feel_why_question(question: str) -> bool:
    """두 사람 사이에서 왜 그렇게 느끼는지 묻는 질문인가 — '남편이 저 만나서 편안하다는데 왜'."""
    return bool(_FEEL_WHY_RE.search(question))


#: 물은 낱말 → 판정에 쓰는 표의 종류.
_ASK_KINDS: dict[str, tuple[CrossKind, ...]] = {
    "천간합": (CrossKind.STEM_HAP,),
    "육합": (CrossKind.BRANCH_SIX,),
    "천간충": (CrossKind.STEM_CLASH,),
    "지지충": (CrossKind.BRANCH_CLASH,),
    "합": (CrossKind.STEM_HAP, CrossKind.BRANCH_SIX),
    "충": (CrossKind.STEM_CLASH, CrossKind.BRANCH_CLASH),
    "극": (CrossKind.STEM_CTRL,),
    "원진": (CrossKind.BRANCH_WONJIN,),
    "귀문": (CrossKind.BRANCH_GWIMUN,),
    "형": (CrossKind.BRANCH_PUNISH,),
}
#: '물은 작용' 줄에서 다른 자리 작용을 글자까지 적는 건수 상한.
_ASK_DETAIL_MAX = 4
ASKED_HEADER = (
    "[물은 작용 — 엔진 판정] 사용자가 두 사람 사이의 작용({terms})을 물었다. 답 첫 문장에서 "
    "아래 판정(있다·없다, 어느 자리)부터 말하고, 이어서 그 작용의 결을 교차 작용표로 푼다. "
    "아래에 없는 작용을 있다고 하지 않는다. 같은 자리 작용이 없으면 없다고 말하되, 그것을 "
    "인연이 없다는 뜻으로 풀지 않는다."
)


def _rel_phrase(table: PairCrossTable, r: CrossRelation) -> str:
    """작용 1건의 글자·자리 표기 — '본인 월지 卯 ↔ 상대 시지 申 원진'."""
    pos = _STEM_POS_KO if r.kind in _STEM_KINDS else _BRANCH_POS_KO
    text = (
        f"{table.a_label} {pos[r.a_pos]} {r.a_glyph} ↔ {table.b_label} {pos[r.b_pos]} {r.b_glyph} "
        f"{KIND_KO[r.kind]}"
    )
    if r.kind is CrossKind.STEM_CTRL and r.controller is not None:
        text += f"(극하는 쪽: {_side_label(table, r.controller)})"
    return text


def _asked_kind_line(table: PairCrossTable, term: str) -> str:
    """합·충·극·원진·귀문·형 낱말 하나의 판정 줄."""
    kinds = _ASK_KINDS[term]
    same = [r for r in table.same if r.kind in kinds and not r.overlap]
    other = [r for r in table.other if r.kind in kinds and not r.overlap]
    parts: list[str] = []
    parts.append(
        "같은 자리 — " + " / ".join(_rel_phrase(table, r) for r in same)
        if same else "같은 자리 없음"
    )
    if other:
        shown = " / ".join(_rel_phrase(table, r) for r in other[:_ASK_DETAIL_MAX])
        more = f" 외 {len(other) - _ASK_DETAIL_MAX}건" if len(other) > _ASK_DETAIL_MAX else ""
        parts.append(f"다른 자리 {len(other)}건(약한 연결) — {shown}{more}")
    else:
        parts.append("다른 자리 없음")
    if term == "형" and table.triple_punishments:
        parts.append("삼형 — " + "·".join(tp.name for tp in table.triple_punishments) + " 갖춰짐")
    return f"- {term}: " + " · ".join(parts)


def _asked_trine_line(table: PairCrossTable) -> str:
    """삼합 판정 줄."""
    if not table.trines:
        return "- 삼합: 두 사람의 지지를 모아도 갖춰지는 삼합이 없다"
    items = [
        f"{t.name}({t.element}) "
        + (
            "둘이 모여 갖춰짐" if t.mode == "joint"
            else f"{_side_label(table, t.whole_side or 'a')} 혼자 이미 갖춤"
        )
        for t in table.trines
    ]
    return "- 삼합: " + " / ".join(items)


def _asked_noble_line(table: PairCrossTable) -> str:
    """천을귀인 교차 판정 줄."""
    if not table.nobles:
        return "- 귀인(천을귀인 교차): 어느 방향으로도 없다"
    items = []
    for n in table.nobles:
        owner = _side_label(table, n.owner)
        holder = _side_label(table, "b" if n.owner == "a" else "a")
        where = "·".join(
            f"{_BRANCH_POS_KO[p]} {g}"
            for p, g in zip(n.holder_positions, n.holder_glyphs, strict=True)
        )
        items.append(f"{owner} 일간 {n.day_stem}의 천을귀인 글자가 {holder} 쪽 {where}에 있음")
    return "- 귀인(천을귀인 교차): " + " / ".join(items)


def asked_cross_lines(table: PairCrossTable | None, question: str) -> list[str]:
    """질문이 물은 작용의 성립 여부 줄 — 물은 낱말이 없거나 표가 없으면 빈 목록.

    Args:
        table: 교차 작용표.
        question: 사용자 질문 원문.
    """
    if table is None:
        return []
    terms = asked_structures(question)
    if not terms:
        return []
    lines = [ASKED_HEADER.format(terms="·".join(terms))]
    for term in terms:
        if term == "삼합":
            lines.append(_asked_trine_line(table))
        elif term == "귀인":
            lines.append(_asked_noble_line(table))
        else:
            lines.append(_asked_kind_line(table, term))
            if term == "합":  # 홑글자 '합'은 삼합까지 묻는 말이다
                lines.append(_asked_trine_line(table))
    return list(dict.fromkeys(lines))


#: 두 사람 구조 질문인데 교차 작용표를 실을 수 없는 턴의 지시문 — LLM 이 합·충을 스스로 계산하지
#: 않게 한다(CLAUDE.md 1조).
PAIR_CROSS_ABSENT_DIRECTIVE = (
    "[두 사람 작용 — 엔진 계산값 없음] 사용자가 두 사람 사이의 합·충·극·삼합·원진·귀인을 물었지만 "
    "이 턴에는 두 명식을 자리별로 맞댄 교차 작용표가 실리지 않았다. 두 사람 사이에 그 작용이 "
    "있는지 스스로 계산하거나 짐작해 말하지 않는다. 답 첫 문장에서 상대를 채팅에 첨부해(생년월일·"
    "시) 본인과의 궁합으로 물으면 어느 자리에 어떤 작용이 있는지 볼 수 있다고 안내하고, 지금은 "
    "실려 있는 명식으로 말할 수 있는 관계 성향만 짧게 답한다."
)


def pair_cross_block(
    a: ManseV2Result | None, b: ManseV2Result | None, *,
    a_label: str = "본인", b_label: str = "상대", question: str = "",
) -> list[str]:
    """궁합 블록에 싣는 교차 작용표 줄 — 끄거나 원국이 없으면 빈 목록.

    Args:
        a: 본인 만세력 결과.
        b: 상대 만세력 결과.
        a_label: 본인 호칭.
        b_label: 상대 호칭.
        question: 사용자 질문(채팅 전용) — 합·충·극·삼합·원진·귀인을 물었으면 [물은 작용] 줄을
            덧붙인다.
            리포트는 빈 문자열.
    """
    if not period_v2_config.PAIR_CROSS_ENABLED:
        return []
    table = analyze_pair_cross(a, b, a_label=a_label, b_label=b_label)
    lines = pair_cross_lines(table)
    if lines and question:
        lines.extend(asked_cross_lines(table, question))
    return lines


__all__ = [
    "ASKED_HEADER",
    "PAIR_CROSS_ABSENT_DIRECTIVE",
    "CORE_KINDS",
    "KIND_KO",
    "PAIR_CROSS_HEADER",
    "PAIR_CROSS_RULE",
    "PAIR_FRAME_RE",
    "SAME_COUNT_MANY",
    "analyze_pair_cross",
    "asked_cross_lines",
    "asked_structures",
    "branch_cross_kinds",
    "is_pair_feel_why_question",
    "is_pair_structure_question",
    "pair_cross_block",
    "pair_cross_lines",
    "stem_cross_kind",
]
