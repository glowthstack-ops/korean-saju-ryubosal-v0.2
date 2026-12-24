"""전왕(專旺) 신호의 공통 전제 — 압도 오행이 일간 쪽 세력인가.

격국(`structure.geokguk_eval.special_signal`)과 용신(`yongsin.special_cases.detect_special_cases`)이
같은 기준을 쓰도록 한곳에 둔다(종격의 `follow_check` 와 같은 자리).
"""

from __future__ import annotations

from saju_shared_types.constants import GENERATES
from saju_shared_types.enums import Element


def dominant_kind(day_master_element: Element, dominant_element: Element) -> str | None:
    """압도 오행이 일간에게 무엇인가 — 'peer'(같은 오행)·'resource'(일간을 생하는 인성)·None.

    전왕 신호는 일간 쪽 세력(비겁·인성)이 압도할 때만 선다. 식상·재성·관살이 60%를 넘으면서
    신강인 명식은 전왕도 종강도 아니므로 None 을 돌려준다(신호 없음).

    Args:
        day_master_element: 일간 오행.
        dominant_element: 월령 보정 세력이 가장 큰 오행.

    Returns:
        'peer'(일행득기 이름을 쓰는 경우)·'resource'(종강격)·None(전왕 신호 아님).
    """
    if dominant_element == day_master_element:
        return "peer"
    if GENERATES[dominant_element] == day_master_element:
        return "resource"
    return None
