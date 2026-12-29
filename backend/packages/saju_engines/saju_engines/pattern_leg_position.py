"""십성 구조의 자리 표기 — 구조를 이루는 두 십성 글자가 원국 어디에 놓였는가(2026-12-29, 서술 전용).

배경(doc/v2_2/ADJACENCY_AUDIT_2026-12-29.md §3·§7·§9 3단계): 식신생재·관인상생·식신제살 같은 생극·
제어 구조는 세력 비율로만 성립을 판정해, 두 글자가 한 기둥에 붙어 있든 연간과 시지로 갈려 있든
같은 줄로 나갔다. 문헌은 거리를 성립 조건으로 두지 않고 작용 여부와 격의 높낮이를 가르는 것으로
다룬다(子平眞詮 "位置妥贴", 任鐵樵 "财与官贴，官与印贴，印与日主贴，则财生官，官生印，印生身",
滴天髓 通關 原注 "或隔一物，皆谓之关"). 그래서 성립 조건은 그대로 두고 자리만 적는다.

- 다리 = `pattern_conditions.contribution_spec(pid).legs`(구조마다의 십성 묶음). 다리가 둘 이상인
  구조만 대상이다.
- 글자 = 연·월·시 천간과 네 지지의 본기(구조 패턴이 '드러난 글자'로 보는 범위와 같다). 비겁 다리는
  일간도 센다.
- 이웃한 두 다리마다 가장 가까운 글자 쌍을 골라 등급을 적는다.
  · **붙어 있음**: 같은 기둥의 천간과 지지, 같은 층의 옆자리. 천간의 월간–시간은 사이에 일간만 있어
    붙은 것으로 보고 '일간 양옆'으로 적는다(`pillar_gap.relation_gap`).
  · **한 칸 건너 있음**: 같은 층에서 한 자리를 사이에 둠(사이 글자와 그 십성을 함께 적는다).
  · **천간과 지지로 갈려 있음**: 서로 다른 기둥의 천간과 지지.
  · **멀리 떨어져 있음**: 같은 층의 연–시.
- 어느 다리든 드러난 글자가 없으면(지장간 세력만으로 선 구조) 자리를 적지 않는다 — 그 사실은
  `structure_patterns._hidden_only_leg_notes` 가 근거 줄에 따로 밝힌다.
- 시주 미상은 적지 않는다(출생시간에 따라 자리가 달라진다).

성립·강도·점수·길흉에 관여하지 않는다. 사이 글자가 흐름을 돕는지 막는지도 판정하지 않는다.
"""

from __future__ import annotations

from dataclasses import dataclass

from saju_shared_types.constants import main_hidden_stem, ten_god
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.pillar_gap import PILLAR_ORDER, pillar_gap, relation_gap

from .pattern_conditions import contribution_spec

_POS_KO: dict[str, str] = {"year": "연", "month": "월", "day": "일", "hour": "시"}
_PEERS: frozenset[str] = frozenset({"비견", "겁재"})

#: [구조 패턴] 블록에서 자리 표기를 읽는 법 — 표기가 실린 블록에만 붙는다.
LEG_POSITION_RULE = (
    "구조 줄의 [자리: …]는 그 구조를 이루는 두 십성 글자가 원국에 놓인 자리다(엔진 판정). "
    "'붙어 있음'이면 두 글자가 맞닿아 그 작용(낳거나 누르는 일)이 직접 일어나는 구조로, "
    "'한 칸 건너 있음'·'천간과 지지로 갈려 있음'·'멀리 떨어져 있음'이면 구조는 서 있으되 그 작용이 "
    "한 다리 건너 느슨하게 일어나는 것으로 서술한다 — 떨어져 있다고 구조가 없다고 말하지 말 것. "
    "사이 글자가 적혀 있으면 그 글자가 사이에 있다는 사실까지만 "
    "말한다(돕는지 막는지는 판정하지 않았다). 자리는 좋고 나쁨이 아니며, 표기 없는 구조에는 자리 "
    "이야기를 붙이지 말 것."
)


@dataclass(frozen=True)
class LegGlyph:
    """다리에 드는 원국 글자 하나.

    Attributes:
        pillar: 기둥 이름.
        layer: 'stem'(천간) | 'branch'(지지 본기).
        char: 자리의 글자(천간 글자 또는 지지 글자).
        stem: 십성을 매긴 천간 글자(지지면 본기).
        ten_god: 십성(일간 기준). 일간 자신은 '비견'.
    """

    pillar: str
    layer: str
    char: str
    stem: str
    ten_god: str

    @property
    def label(self) -> str:
        """자리 표기 — "월간 丙(식신)" · "일지 申의 본기 庚(편재)" · "일간 甲"."""
        pos = _POS_KO[self.pillar]
        if self.layer == "stem":
            if self.pillar == "day":
                return f"일간 {self.char}"
            return f"{pos}간 {self.char}({self.ten_god})"
        return f"{pos}지 {self.char}의 본기 {self.stem}({self.ten_god})"


def _glyphs(result: ManseV2Result) -> list[LegGlyph]:
    """원국의 드러난 글자 — 네 천간(일간 포함)과 네 지지의 본기."""
    pillars = result.pillars
    if pillars is None:
        return []
    dm = Stem(pillars.day.stem)
    out: list[LegGlyph] = []
    for pos in PILLAR_ORDER:
        pil = getattr(pillars, pos)
        if pil is None:
            continue
        god = "비견" if pos == "day" else str(ten_god(dm, Stem(pil.stem)))
        out.append(LegGlyph(pos, "stem", str(pil.stem), str(pil.stem), god))
        main = main_hidden_stem(Branch(pil.branch))
        out.append(LegGlyph(pos, "branch", str(pil.branch), str(main), str(ten_god(dm, main))))
    return out


def _leg_glyphs(glyphs: list[LegGlyph], leg: tuple[str, ...]) -> list[LegGlyph]:
    """다리에 드는 글자 — 일간은 비겁 다리에만 든다."""
    names = set(leg)
    with_day_master = bool(names & _PEERS)
    return [
        g for g in glyphs
        if g.ten_god in names
        and (with_day_master or not (g.pillar == "day" and g.layer == "stem"))
    ]


def _between(glyphs: list[LegGlyph], a: LegGlyph, b: LegGlyph) -> LegGlyph | None:
    """같은 층에서 한 칸을 사이에 둔 두 글자의 사이 글자."""
    idx = sorted((PILLAR_ORDER.index(a.pillar), PILLAR_ORDER.index(b.pillar)))
    mid = PILLAR_ORDER[idx[0] + 1]
    return next((g for g in glyphs if g.pillar == mid and g.layer == a.layer), None)


def _grade(glyphs: list[LegGlyph], a: LegGlyph, b: LegGlyph) -> tuple[int, str]:
    """두 글자의 자리 등급 — (가까운 순위, 표기). 순위가 낮을수록 가깝다."""
    gap = pillar_gap(a.pillar, b.pillar) or 0
    if a.layer != b.layer:
        if gap == 0:
            return 0, "붙어 있음(같은 기둥)"
        return (2 if gap == 1 else 3), "천간과 지지로 갈려 있음"
    kind = relation_gap(a.layer, [a.pillar, b.pillar])
    if kind == "adjacent":
        if gap == 2:  # 천간의 월간–시간 — 사이에 일간만 있다
            return 0, "붙어 있음(일간 양옆)"
        return 0, "붙어 있음(옆자리)"
    if kind == "skip":
        mid = _between(glyphs, a, b)
        tail = f" — 사이에 {mid.label}" if mid is not None else ""
        return 1, f"한 칸 건너 있음{tail}"
    return 3, "멀리 떨어져 있음(연–시)"


def _closest(
    glyphs: list[LegGlyph], left: list[LegGlyph], right: list[LegGlyph],
) -> tuple[LegGlyph, LegGlyph, str] | None:
    """두 다리에서 가장 가까운 글자 쌍과 그 표기. 같은 순위면 천간끼리 → 자리 순."""
    best: tuple[tuple[int, int, int, int], LegGlyph, LegGlyph, str] | None = None
    for a in left:
        for b in right:
            if a is b:
                continue
            rank, text = _grade(glyphs, a, b)
            key = (
                rank, (a.layer != "stem") + (b.layer != "stem"),
                PILLAR_ORDER.index(a.pillar), PILLAR_ORDER.index(b.pillar),
            )
            if best is None or key < best[0]:
                best = (key, a, b, text)
    return (best[1], best[2], best[3]) if best is not None else None


def leg_position_note(result: ManseV2Result, pattern_id: str) -> str:
    """구조 패턴 한 건의 자리 표기 — "월간 丙(식신) ↔ 월지 申의 본기 庚(편재): 붙어 있음(…)".

    Args:
        result: 대상 명식.
        pattern_id: 구조 패턴 id.

    Returns:
        자리 표기(다리가 셋이면 이웃한 두 다리마다 ' / '로 이음). 대상이 아닌 구조(다리가 둘 미만),
        드러난 글자가 없는 다리가 있는 구조, 시주 미상 명식은 빈 문자열.
    """
    pillars = result.pillars
    if pillars is None or pillars.hour is None:
        return ""
    spec = contribution_spec(pattern_id)
    if spec is None or len(spec.legs) < 2:
        return ""
    glyphs = _glyphs(result)
    legs = [_leg_glyphs(glyphs, leg) for leg in spec.legs]
    if any(not leg for leg in legs):
        return ""
    parts: list[str] = []
    for left, right in zip(legs, legs[1:], strict=False):
        found = _closest(glyphs, left, right)
        if found is None:
            return ""
        a, b, text = found
        parts.append(f"{a.label} ↔ {b.label}: {text}")
    return " / ".join(parts)


__all__ = ["LEG_POSITION_RULE", "LegGlyph", "leg_position_note"]
