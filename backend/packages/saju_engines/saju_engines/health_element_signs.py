"""오행 상태별 몸의 신호 층 (2026-12-18 데굴님 승인 — 오행별 몸의 신호 강의 대조).

대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_HEALTH_ELEMENT_SIGNS.md.

세 가지를 나눠 싣는다(데굴님 해석 기준):

1. **오행별 장부 대응** — `health_element_organs.json` items(전통 대응표).
2. **오행의 상태** — 엔진이 판정한 과다(`five_elements.excessive_elements`)·부족
   (`deficient_elements`) 오행에 해당하는 몸의 신호 문구(`health_element_signs_text.json`).
3. **운에서의 자극** — 지금 대운과 앞으로 몇 해 세운에 과다 오행이 더 들어오거나 부족 오행을
   누르는 오행이 들어오는 해(간지의 오행만 본다).

서술 전용이다 — 점수·사건 선별·위험 등급([원국 건강 취약 구조]의 관리 권장 시기)에 관여하지 않는다.
판정은 전부 엔진 값이고 이 모듈은 문구를 고르기만 한다(LLM 계산 금지). 오행이 많거나 적다는
것만으로 그 장부가 나쁘다고 판정하지 않으며, 증상·병명은 가능성형으로만 싣는다(수명·생사 어휘
금지는 그대로다). 돌봄의 음식은 부족 오행에만 싣고 그 오행의 용희기구한 역할을 함께 적는다 —
음식 기준은 용신이고(`yongsin_food`), 여기 음식은 건강 질문의 몸 관리 참고다.
"""

from __future__ import annotations

import json
import re
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Any

from saju_shared_types.constants import STEM_ELEMENT, main_hidden_stem
from saju_shared_types.enums import Branch, Stem
from saju_shared_types.manse_result import ManseV2Result

from .health_vulnerability import load_health_organ_dict

_DICTS_DEFAULT = Path(__file__).resolve().parents[3] / "dictionaries"

#: 운에서의 자극을 훑는 세운 햇수(올해 포함).
STIMULUS_YEARS = 3

_ELEMENTS = ("木", "火", "土", "金", "水")
_ELEMENT_KEY = {"木": "wood", "火": "fire", "土": "earth", "金": "metal", "水": "water"}
#: 오행 → 그 오행을 누르는(극하는) 오행.
_CONTROLLED_BY = {"木": "金", "火": "水", "土": "木", "金": "火", "水": "土"}
_UNFAVORABLE_ROLES = ("기신", "구신")

#: 병명 정책 한 줄(2026-12-18 데굴님 결정) — 건강 블록 머리말·지시문이 같은 문장을 싣는다.
DISEASE_NAME_POLICY = (
    "증상·병명은 '~일 수 있다'·'~을 살펴볼 만하다' 같은 가능성형으로 말할 수 있다 — '걸린다'·"
    "'생긴다'처럼 확정하지 말 것. 수명·생사 어휘(사망·죽음·생명 위험 등)는 쓰지 말 것"
)

# ── 질문 표지 ────────────────────────────────────────────────────────────────

#: 몸의 증상을 말하는 문형 — 건강 영역으로 잡는다. 비유로 흔히 쓰는 '머리가 아프다'·'배가 아프다'·
#: '마음이 아프다'는 넣지 않는다(일·관계 고민에 붙는 말이라 건강 영역으로 끌면 오분류가 된다).
_SYMPTOM_RE = re.compile(
    r"(?:검진|건강\s*검진|검사|병원)[^.?!\n]{0,20}?(?:이상|문제)(?:이|은|는|도)?\s*없"
    r"|(?:몸|어깨|허리|무릎|관절|위장|눈|손발|온몸)(?:이|가|은|는|도)?\s*"
    r"(?:자꾸|계속|항상|늘|맨날|자주|너무|많이)?\s*(?:아프|아파|아픈|뻐근|결리|결려|쑤시|쑤셔|시리|시려)"
    r"|잠(?:을|이|도)?\s*(?:잘\s*|깊게\s*|통\s*)?(?:못\s*자|안\s*와|안\s*오|설치|설쳐)"
    r"|소화(?:가|도|는)?\s*(?:잘\s*)?(?:안\s*되|안\s*돼|안\s*됩|안\s*됨)"
    r"|속(?:이|도)?\s*(?:자꾸|계속|늘|항상|자주)?\s*(?:더부룩|쓰리|쓰려|안\s*좋)"
    r"|(?:늘|항상|계속|자꾸|맨날|요즘|매일)\s*(?:너무\s*)?피곤"
    r"|손발(?:이|은|도)?\s*(?:차|찬|차가)"
    r"|불면|두통|이명|비염|알레르기|알러지|소화\s*불량|변비|부종|만성\s*피로|야간뇨"
)
#: 검진에서는 이상이 없다는데 불편한 질문.
_UNEXPLAINED_RE = re.compile(
    r"(?:검진|건강\s*검진|검사|병원)[^.?!\n]{0,20}?(?:이상|문제)(?:이|은|는|도)?\s*없"
)


def health_symptom_position(text: str) -> int:
    """몸의 증상을 말하는 문형의 위치(없으면 -1) — 파서가 건강 영역 낱말 위치로 쓴다."""
    m = _SYMPTOM_RE.search(text)
    return m.start() if m else -1


def is_unexplained_symptom_question(text: str) -> bool:
    """'검진은 이상 없다는데 아파요' 꼴 — 검진 결과와 체감이 어긋난다고 말하는 질문인가."""
    return _UNEXPLAINED_RE.search(text) is not None


#: 검진은 이상이 없는데 불편한 질문의 답 형태.
HEALTH_UNEXPLAINED_DIRECTIVE = (
    "[검진은 이상 없는데 불편한 질문] 사용자는 검진·검사에서는 이상이 없다는데 몸이 불편하다고 "
    "말한다. ① 검진을 받았다는 말은 그대로 받아들이고, 불편이 이어지면 진료를 다시 받아 보는 "
    "것이 먼저라는 점을 한 문장으로 둘 것. ② 사주로는 [오행 상태와 몸의 신호] 블록에서 사용자가 "
    "말한 증상과 겹치는 오행 줄을 골라 '이 명식에서는 이쪽 신호가 되풀이되기 쉬운 편'이라고 "
    "설명할 것. 겹치는 줄이 없으면 겹친다고 꾸미지 말고 블록에 있는 줄만 전할 것. ③ '운에서의 "
    "자극' 줄에 해당하는 해가 있으면 그 시기와 이어 말하고, 그 구간이 지나면 누그러질 수 있다고 "
    "덧붙일 것(가능성형). ④ 불편의 원인이 사주라고 확정하지 말 것 — 사주는 생활 관리의 방향을 "
    "잡는 참고다. ⑤ 맺음은 블록의 돌봄 줄(음식·습관)에서 한두 가지를 골라 오늘부터 해 볼 수 있는 "
    "말로."
)


# ── 서술 줄 ──────────────────────────────────────────────────────────────────

@lru_cache(maxsize=4)
def _texts(dictionaries_dir: Path = _DICTS_DEFAULT) -> dict[str, dict[str, Any]]:
    """`health_element_signs_text.json` → {id: 항목}."""
    path = dictionaries_dir / "interpretations" / "health_element_signs_text.json"
    data = json.loads(path.read_text("utf-8"))
    return {str(it["id"]): it for it in data["items"]}


def _ganji_elements(ganji: str) -> list[str]:
    """간지 두 글자의 오행 — 천간 오행 + 지지 본기 오행(중복 제거, 천간 먼저). 못 읽으면 빈 목록."""
    if len(ganji) < 2:
        return []
    try:
        stem, branch = Stem(ganji[0]), Branch(ganji[1])
    except ValueError:
        return []
    out = [str(STEM_ELEMENT[stem].value)]
    branch_element = str(STEM_ELEMENT[Stem(main_hidden_stem(branch))].value)
    if branch_element not in out:
        out.append(branch_element)
    return out


def _sewoon_ganji(result: ManseV2Result, year: int) -> str:
    """그 해 세운 간지 — 세운 목록에 없으면 대운표의 세운에서 찾는다. 없으면 빈 문자열."""
    lc = result.luck_cycles
    if lc is None:
        return ""
    label = str(year)
    for sw in lc.yearly_luck:
        if sw.label == label:
            return str(sw.ganji)
    for item in lc.daewoon_table:
        for sw in item.sewoon:
            if sw.label == label:
                return str(sw.ganji)
    return ""


def _daewoon_ganji(result: ManseV2Result, year: int) -> str:
    """그 해가 속한 대운 간지(시작 포함·끝 제외). 없으면 빈 문자열."""
    lc = result.luck_cycles
    if lc is None:
        return ""
    for item in lc.daewoon_table:
        if item.approx_start_date.year <= year < item.approx_end_date.year:
            return str(item.ganji)
    return ""


def _stimulus_notes(ganji: str, excessive: list[str], deficient: list[str]) -> list[str]:
    """간지 하나가 오행 상태를 건드리는 방식 — 과다 오행이 더 들어옴 / 부족 오행을 누르는 오행."""
    notes: list[str] = []
    for el in _ganji_elements(ganji):
        if el in excessive:
            notes.append(f"{el} 유입 — 과다 오행이 더 들어옴")
        notes += [
            f"{el} 유입 — 부족 오행 {weak} 쪽을 누름"
            for weak in deficient if _CONTROLLED_BY[weak] == el
        ]
    return notes


def stimulus_lines(
    result: ManseV2Result, today: date, excessive: list[str], deficient: list[str],
    *, years: int = STIMULUS_YEARS,
) -> list[str]:
    """[운에서의 자극] 줄 — 지금 대운과 올해부터 `years` 해 세운의 오행이 상태를 건드리는 해.

    간지의 오행(천간 + 지지 본기)만 본다. 과다 오행이 더 들어오는 해와 부족 오행을 누르는 오행이
    들어오는 해를 적고, 대운·세운을 합쳐 둘 이상이면 거듭 드는 구간이라고 밝힌다. 해당 해가
    없으면 없다고 적어 운 자극을 지어내지 않게 한다.
    """
    if not excessive and not deficient:
        return []
    span = f"{today.year}~{today.year + years - 1}년"
    parts: list[str] = []
    daewoon = _daewoon_ganji(result, today.year)
    if daewoon and (notes := _stimulus_notes(daewoon, excessive, deficient)):
        parts.append(f"지금 대운 {daewoon}({' · '.join(notes)})")
    for year in range(today.year, today.year + years):
        ganji = _sewoon_ganji(result, year)
        notes = _stimulus_notes(ganji, excessive, deficient)
        if notes:
            parts.append(f"{year}년 세운 {ganji}({' · '.join(notes)})")
    if not parts:
        return [
            f"- 운에서의 자극: 지금 대운과 {span} 세운에는 과다 오행이 더 들어오거나 부족 오행을 "
            "누르는 오행이 들어오는 해가 없다 — 운의 자극을 지어내지 말 것."
        ]
    line = f"- 운에서의 자극(지금 대운·{span} 세운의 오행): " + " / ".join(parts)
    line += " — 그 무렵 위 신호가 두드러지기 쉬운 때로 읽는다(생긴다고 확정하지 말 것)."
    if len(parts) >= 2:
        line += " 같은 자극이 거듭 드는 구간이라 쌓이기 쉽다고 본다."
    return [line]


def element_sign_lines(
    result: ManseV2Result,
    today: date,
    roles: dict[str, str] | None = None,
    dictionaries_dir: Path = _DICTS_DEFAULT,
) -> list[str]:
    """[오행 상태와 몸의 신호] 블록 — 장부 대응·오행 상태·운에서의 자극을 나눠 싣는다.

    Args:
        result: 만세 계산 결과(`force_analysis.five_elements` 필수 — 없으면 빈 목록).
        today: 기준일(운에서의 자극 줄의 시작 해).
        roles: 오행 → 용희기구한(`favorability_map`). 없으면 돌봄 줄에 역할을 적지 않는다.
        dictionaries_dir: 사전 위치.

    Returns:
        블록 줄 목록. 과다·부족으로 판정된 오행이 없으면 그 사실을 한 줄로 알린다.
    """
    fa = result.force_analysis
    if fa is None:
        return []
    fe = fa.five_elements
    excessive = [el for el in _ELEMENTS if el in fe.excessive_elements]
    deficient = [el for el in _ELEMENTS if el in fe.deficient_elements]
    pct = {el: float(fe.effective_percent.get(el, 0.0)) for el in _ELEMENTS}
    organs = load_health_organ_dict(dictionaries_dir)["items"]
    texts = _texts(dictionaries_dir)
    fav = roles or {}

    def state_label() -> str:
        bits = []
        if excessive:
            bits.append("과다 " + "·".join(excessive))
        if deficient:
            bits.append("부족 " + "·".join(deficient))
        return ", ".join(bits) if bits else "과다·부족 판정 없음"

    lines = [
        f"[오행 상태와 몸의 신호 — 엔진 오행 세력 판정({state_label()}) × 오행별 장부 대응"
        "(서술 전용 · 의료 진단 아님 · 현대 의학의 인과를 뜻하지 않음)]",
        "읽는 법: ① 오행별 장부 대응(전통 대응표) ② 이 명식의 오행 상태(과다·부족) ③ 운에서의 "
        "자극, 이 셋을 나눠 말할 것. 오행이 많거나 적다는 것만으로 그 장부가 나쁘다고 판정하지 말 "
        "것 — 그 계열의 신호가 나타나기 쉬운 경향이며, 같은 구조여도 누구에게나 드러나지는 않는다"
        "(같은 자극이 여러 해 거듭되거나 한쪽으로 치우친 식습관이 겹칠 때 드러나기 쉽다고 본다). "
        f"{DISEASE_NAME_POLICY}. 불편이 이어지면 진료·검진을 먼저 권할 것.",
    ]
    if getattr(result, "hour_unknown", None) is not None:
        lines.append(
            "출생시간 미상 — 오행 세력은 시주를 뺀 판정이라 과다·부족은 참고로만 전할 것."
        )
    if not excessive and not deficient:
        lines.append(
            "- 오행 상태: 과다·부족으로 판정된 오행이 없다 — 한쪽으로 크게 치우치지 않은 명식이라 "
            "오행 치우침에서 오는 몸의 신호는 두드러지지 않는 편으로 읽는다(세력: "
            + ", ".join(f"{el} {pct[el]:.0f}%" for el in _ELEMENTS) + ")."
        )
        return lines
    for el, kind, word in (
        [(el, "excess", "과다") for el in excessive] + [(el, "lack", "부족") for el in deficient]
    ):
        info = organs.get(el, {})
        organ = "·".join(info.get("organs", []))
        body = "·".join(info.get("body", []))
        sign = texts[f"{_ELEMENT_KEY[el]}_{kind}"]["text"]
        lines.append(
            f"- {el} {word}(세력 {pct[el]:.0f}%) — 장부 대응: {organ} / {body}. 몸의 신호: {sign}"
        )
        care = texts[f"{_ELEMENT_KEY[el]}_care"]
        if kind == "lack":
            role = fav.get(el, "")
            role_note = f"{el} = 이 명식의 {role}" if role else f"{el}의 역할 미확정"
            caution = (
                " — 운 보완의 대상은 아니므로 몸 관리 참고로만 가볍게 전하고 많이 먹으라고 권하지 "
                "말 것"
                if role in _UNFAVORABLE_ROLES else ""
            )
            lines.append(
                f"  · 돌봄({role_note}{caution}): 음식 {'·'.join(care['foods'])} / 습관 "
                f"{care['text']}"
            )
        elif care.get("ease"):
            lines.append(f"  · 풀어 주는 습관: {care['ease']}")
    lines += stimulus_lines(result, today, excessive, deficient)
    return lines
