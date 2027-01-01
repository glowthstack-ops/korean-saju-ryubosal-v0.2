"""공망 풀이 서술층 — 공망 글자의 역할(용·희·기·구·한)에 따라 문장을 고른다 (2026-12-31).

SSOT: doc/v2_2/GONGMANG_HAP_SEMANTICS.md §8.
대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_GONGMANG_POST_20261231.md.

- **용·희신 글자가 공망**: 십성별 문장 + 십성군 칸(공망 십성이 누르던 십성의 발현·성향·태도) +
  그 영역에서 스스로 그르치기 쉬운 모습(주의형 한 줄, 2027-01-01 — 원문에 있는 칸) +
  명식 조건에 맞는 줄(발현 군 글자 수·십성·강약 쪽·성별) + 형·충으로 풀릴 때의 계기(원문에 있는 칸)
  + 내려놓기 조언과 풀릴 때의 단서(첫 자리에 한 번).
- **기·구신 글자가 공망**: 십성별 손실 문장을 내지 않고 '비어 있는 편이 덜 부담' 공통 한 줄만 낸다
  (게시물에 기신 쪽 칸별 풀이가 없어 지어내지 않는다).
- **한신·역할 미확정**(시주 미상으로 용희신이 갈리는 명식 포함): 종전 문장 그대로.
- **순별 성향**: 일주가 속한 순(旬)의 성향 줄. 일주 사전과 맞서는 일주는 사전의 `skipFor` 로 그 줄을
  내지 않는다 — 일주 성향의 보조 재료다.

판정(공망 글자·십성·역할·강약·글자 수·성별)은 전부 기존 엔진 값을 읽기만 한다. 이 모듈은 사전
문장을 **고르기만** 하며 점수·게이트·선별·간지·날짜에 관여하지 않는다.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from saju_shared_types.constants import BRANCH_ELEMENT
from saju_shared_types.enums import Branch
from saju_shared_types.manse_result import ManseV2Result

from .gongmang_state import xun_head_of

_DICT_PATH = (
    Path(__file__).resolve().parents[3] / "dictionaries" / "interpretations"
    / "void_ten_god_text.json"
)
_PALACE_KO = {"year": "연주", "month": "월주", "hour": "시주"}
_GROUP_OF: dict[str, str] = {
    "비견": "비겁", "겁재": "비겁", "식신": "식상", "상관": "식상", "편재": "재성", "정재": "재성",
    "편관": "관성", "정관": "관성", "편인": "인성", "정인": "인성",
}
#: 공망 글자가 이 역할이면 십성군 칸(발현·태도)을 쓴다.
FAVORABLE_ROLES: frozenset[str] = frozenset({"용신", "희신"})
#: 공망 글자가 이 역할이면 '비어 있는 편이 덜 부담' 공통 줄만 쓴다.
UNFAVORABLE_ROLES: frozenset[str] = frozenset({"기신", "구신"})
#: 발현 군이 '많다'·'약하다'의 글자 수 기준(천간 + 지지 본기, 일간 제외). 많음은 십성다자와 같은 3개
#: 이상, 약함은 1개 이하다 — '약함'은 시주가 있어야 판정한다(미상≠없음).
EMERGES_MANY_MIN = 3
EMERGES_FEW_MAX = 1


@cache
def _dict() -> dict:
    return json.loads(_DICT_PATH.read_text(encoding="utf-8"))


def void_branch_role(branch: str, fav: dict[str, str]) -> str:
    """공망 글자(지지)의 오행 역할 — 용신/희신/기신/구신/한신, 미배정·미확정이면 빈 문자열."""
    try:
        return fav.get(BRANCH_ELEMENT[Branch(branch)].value, "")
    except ValueError:
        return ""


def _gender(result: ManseV2Result) -> str:
    """명식 성별('male'/'female'/그 밖) — 입력 요약의 값을 그대로 읽는다."""
    return str((result.input_summary or {}).get("gender") or "unknown")


def _strength_side(result: ManseV2Result) -> str | None:
    """강약 쪽(weak·balanced·strong) — 생활 장면 어휘 층과 같은 판정(지역 import)."""
    from .scene_vocab import _strength_side as side  # 순환 의존 회피

    return side(result)


def _condition_holds(
    when: str, *, result: ManseV2Result, ten_god: str, role: str, emerges: str,
    counts: dict[str, int],
) -> bool:
    """십성군 칸 조건 한 건의 성립 여부 — 문법은 사전 검사 `VOID_CONDITION_RE` 와 같다."""
    kind, _, value = when.partition(":")
    if kind == "emerges":
        n = counts.get(emerges, 0)
        if value == "many":
            return n >= EMERGES_MANY_MIN
        # 약함 — 시주 미상이면 가려진 글자가 있을 수 있어 판정하지 않는다.
        return result.pillars is not None and result.pillars.hour is not None and (
            n <= EMERGES_FEW_MAX
        )
    if kind == "role":
        return role == value
    if kind == "god":
        return ten_god == value
    if kind == "side":
        return _strength_side(result) == value
    if kind == "sex":
        return _gender(result) == value
    return False


def void_slot_readings(result: ManseV2Result) -> list[tuple[str, str]]:
    """원국 공망 자리(연·월·시)별 (발췌 key, 본문) — 공망 글자의 역할에 따라 문장을 고른다.

    Args:
        result: 만세력 계산 결과.

    Returns:
        자리 순서(연 → 월 → 시)의 (key, text) 목록. 공망 자리가 없으면 빈 목록. key 는
        '공망 巳(시주 정인 · 희신 火)' 꼴이며 역할이 없으면 역할 부분을 뺀다.
    """
    from .event_scoring import favorability_map  # 지역 import — 순환 회피
    from .love_type import group_visible_counts

    pillars = result.pillars
    if pillars is None:
        return []
    data = _dict()
    items = {it["ten_god"]: it for it in data["items"]}
    groups = {g["group"]: g for g in data.get("groups") or []}
    unfavorable = (data.get("unfavorable") or {}).get("text")
    let_go = (data.get("general") or {}).get("letGo")
    release_caution = (data.get("general") or {}).get("releaseCaution")
    fav = favorability_map(result)
    counts = group_visible_counts(result)
    gender = _gender(result)
    out: list[tuple[str, str]] = []
    let_go_used = False
    for palace in ("year", "month", "hour"):
        pillar = getattr(pillars, palace, None)
        if pillar is None or not getattr(pillar, "gongmang_hit", False):
            continue
        tg = str(getattr(pillar, "branch_main_ten_god", "") or "")
        item = items.get(tg)
        if item is None:
            continue
        branch = str(pillar.branch)
        role = void_branch_role(branch, fav)
        element = BRANCH_ELEMENT[Branch(branch)].value
        role_part = f" · {role} {element}" if role else ""
        key = f"공망 {branch}({_PALACE_KO[palace]} {tg}{role_part})"
        group = groups.get(_GROUP_OF.get(tg, ""))
        if role in UNFAVORABLE_ROLES and unfavorable:
            out.append((key, f"{unfavorable}(출처: 게시물 주장·단정 금지)"))
            continue
        parts = [item["text"]]
        sex_line = (item.get("bySex") or {}).get(gender)
        if sex_line:
            parts.append(sex_line)
        tag = item.get("evidence_status")
        if role in FAVORABLE_ROLES and group is not None:
            parts.append(group["favorable"])
            if group.get("caution"):
                parts.append(group["caution"])
            parts += [
                c["text"] for c in group.get("conditions") or []
                if _condition_holds(
                    c["when"], result=result, ten_god=tg, role=role, emerges=group["emerges"],
                    counts=counts,
                )
            ]
            if group.get("release"):
                parts.append(group["release"])
            if not let_go_used:
                # 내려놓기 조언과 풀릴 때의 단서는 첫 용·희신 공망 자리에 한 번만 붙는다.
                parts += [t for t in (let_go, release_caution) if t]
                let_go_used = True
            tag = group.get("evidence_status") or tag
        elif item.get("indirect"):
            parts.append(item["indirect"])
        out.append((key, " ".join(parts) + (f"(출처: {tag}·단정 금지)" if tag else "")))
    return out


def xun_trait_reading(result: ManseV2Result) -> tuple[str, str] | None:
    """일주가 속한 순의 성향 줄 (발췌 key, 본문) — 사전에 순 칸이 없으면 None.

    그 일주에서 일주 사전과 맞서는 줄(`skipFor`)과 십성군 글자 수 조건에 걸리는 줄은 뺀다.
    남는 줄이 없으면 None.
    """
    from .love_type import group_visible_counts  # 지역 import — 순환 회피

    pillars = result.pillars
    if pillars is None:
        return None
    day = str(pillars.day.ganji)
    head = xun_head_of(day)
    item = next((x for x in _dict().get("xun") or [] if x["xun"] == head), None)
    if item is None:
        return None
    counts = group_visible_counts(result)
    many = {g for g, n in counts.items() if n >= EMERGES_MANY_MIN}
    lines = [
        ln["text"] for ln in item["lines"]
        if day not in (ln.get("skipFor") or [])
        and ln.get("skipWhenMany") not in many
        and (ln.get("onlyWhenMany") is None or ln["onlyWhenMany"] in many)
    ]
    if not lines:
        return None
    return (
        f"{item['name']}({head}) 성향 장면(보조)",
        " / ".join(lines) + " (일주 성향과 어긋나면 일주 쪽을 따른다)",
    )


def xun_pair_note(xun_a: str | None, xun_b: str | None) -> str:
    """두 순 사이의 끌림 한 줄 — 사전 `xunPairs` 에 그 짝이 있을 때만(없으면 빈 문자열)."""
    if not xun_a or not xun_b or xun_a == xun_b:
        return ""
    want = {xun_a, xun_b}
    for p in _dict().get("xunPairs") or []:
        if set(p["pair"]) == want:
            return str(p["text"])
    return ""
