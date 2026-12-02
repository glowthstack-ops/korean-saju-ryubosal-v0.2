"""일주 행동·생각 패턴 — 성향을 묻는 질문의 쉬운 설명 재료(2026-12-02).

데굴님: "이번 추가 데이터를 바탕으로 일주 문장들을 전체적으로 다시 정리해줘. 상황비유는 AI채팅상담
이나 테마사주에서 나는 어떤사람?,성향? 등과 같은 유형의 질문을 할때 활용하는게 좋겠네." → "상황에
대한 예시는 저작권이 있는 자료이기 때문에 우리는 일주별 성향 중심으로 행동이나 사고 패턴을 가져와서
활용하려는 거야." (doc/v2_2/EXTERNAL_TEXT_GAP_CHOI_LIVE.md §16)

- 패턴 문장은 `ilju.json` 의 `patterns`(crisis·group·bond)에 있고, 명식 해석 자료의 일주 블록에
  함께 실린다(`chart_interpretation._serialize_ilju`). 채팅·테마사주 공용이다.
- 이 모듈은 '나는 어떤 사람?'·'성향?' 유형 질문 표지와, 그 질문에서 패턴을 일상 장면에 빗대어
  쉽게 풀게 하는 지시문을 낸다. 특정 작품·세계관의 인물과 설정에 빗대지 못하게 문안에 적는다.

서술 전용 — 점수·판정·사건 선별에 관여하지 않는다.
"""

from __future__ import annotations

import re

#: 패턴 세 칸의 표기(프롬프트 줄머리).
PATTERN_LABELS: tuple[tuple[str, str], ...] = (
    ("crisis", "급하거나 어수선할 때"), ("group", "무리 안에서"), ("bond", "가까운 사람에게"),
)
#: 사람됨·성향을 묻는 말 — 문자열 표지로 판정한다(도메인 분류는 환경에 따라 달라질 수 있다).
_SELF_PORTRAIT_RE = re.compile(
    r"어떤\s*사람|무슨\s*사람|나란\s*사람|성향|성격|기질|성미|캐릭터|스타일|타입|장단점"
    r"|(?:나|저|내|제)(?:는|를|가)?\s*한\s*마디로|(?:나|저)\s*(?:는|를)?\s*비유"
    r"|(?:사주|명식|팔자)[^.?!\n]{0,12}?(?:분석|풀이|풀어|해석)"
)

SELF_PORTRAIT_DIRECTIVE = (
    "[성향 질문 — 쉬운 설명] 사람됨·성향을 묻는 질문이다. 명리 용어를 늘어놓지 말고, [명식 해석 "
    "자료] 일주 블록의 '행동·생각 패턴'(급하거나 어수선할 때 · 무리 안에서 · 가까운 사람에게)과 "
    "장면 줄을 써서 '이럴 때 이렇게 하는 사람'으로 풀어 말한다. 패턴 한두 가지는 누구나 겪는 일상 "
    "장면(회식 자리, 단체 여행, 급한 마감, 이사하는 날 같은)에 빗대어 한 번씩만 그려 준다 — 장면은 "
    "패턴 문장의 뜻 안에서만 짓고, 패턴에 없는 성향을 지어내지 말 것. 영화·소설·게임 같은 특정 "
    "작품의 인물이나 설정에 빗대지 말 것. 일주만 본 성향이므로 원국의 다른 자료(강약·많은 글자·"
    "없는 글자)와 어긋나면 원국 자료를 따르고, 좋은 면과 조심할 면을 한쪽으로 몰지 않는다."
)


def is_self_portrait_question(text: str | None) -> bool:
    """'나는 어떤 사람?'·'성향?' 유형 질문인가(문자열 표지)."""
    return bool(_SELF_PORTRAIT_RE.search(text or ""))


def pattern_lines(entry: dict) -> list[str]:
    """일주 엔트리의 패턴 세 칸 → 프롬프트 줄 목록(패턴이 없으면 빈 목록)."""
    patterns = entry.get("patterns") or {}
    out = [f"{label}: {patterns[key]}" for key, label in PATTERN_LABELS if patterns.get(key)]
    if not out:
        return []
    return ["행동·생각 패턴(성향을 묻는 질문에서 쉬운 설명의 재료): " + " / ".join(out)]


__all__ = [
    "PATTERN_LABELS", "SELF_PORTRAIT_DIRECTIVE", "is_self_portrait_question", "pattern_lines",
]
