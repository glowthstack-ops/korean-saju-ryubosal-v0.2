"""구조 해석 블록 — 리포트·챗 공용 (v2.2, 2026-06-16).

원국 횡재 그릇·결혼/자산 자원·건강 취약·부귀 지향·연운 시대 기운을 **누출 안전한 한글**로
직렬화하는 단일 소스다. **내부 변수명(영문 그룹·band 코드 등)·원시 점수·퍼센트를 본문에 노출하지
않는다**(LLM 누출 방지 — 사용자 확정 2026-06-16). 리포트(_ReportData)·챗(chat_service)이 동일
포맷터를 호출해 표면화 일관성을 유지한다.
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from saju_shared_types.daewoon_progression import DaewoonProgressionProfile
from saju_shared_types.dohwa import DohwaProfile
from saju_shared_types.external_impression import ExternalImpressionProfile
from saju_shared_types.health_vulnerability import HealthVulnerabilityProfile
from saju_shared_types.intent import Domain, IntentJson, QueryType
from saju_shared_types.manse_result import ManseV2Result
from saju_shared_types.marriage_resource import MarriageResourceProfile
from saju_shared_types.preparation_context import PreparationContext
from saju_shared_types.wealth_capacity import WealthCapacity
from saju_shared_types.wealth_status_lean import WealthStatusLean

from .era_energy import era_curated_note, era_energy_profile
from .health_vulnerability import (
    health_percentile_thresholds,
    health_risk_windows,
    health_window_evidence,
    lifetime_health_scores,
    load_severe_codes,
    percentile_level,
    severe_event_code,
    severe_event_sentence,
)
from .love_type import LoveTypeResult, absent_group_note, love_type_lines
from .marriage_age_prior import analyze_marriage_age_prior
from .marriage_timing_profile import active_marriage_aux
from .notation import canonical_sinsal_name
from .relationship_relation_labels import relation_summary_ko

# MT6 혼기 band → 한글 경향(static prior·특정 시기 아님).
_MARRIAGE_AGE_BAND_KO = {
    "early": "이른 인연 경향", "normal": "사회 초·중반(적령) 경향",
    "spouse_palace_direct": "배우자궁 직접(본인 주도) 구조", "late": "만혼 경향",
}

_CAPACITY_BAND_KO = {"strong": "강", "moderate": "중", "weak": "약"}
_GENDER_KO = {"female": "여성", "male": "남성"}
# 배우자성 프레이밍 — 성별 기준(남=재성=배우자, 여=관성=배우자). 헤더가 '관성=배우자'(여성 고정)로
# 하드코딩돼 남성 명식에 여성 기준이 들어가던 오역 교정(2026-06-22 데굴님 지적).
_SPOUSE_FRAME_KO = {
    "female": "관성=배우자(남편)·재성=시댁·물질 환경",
    "male": "재성=배우자(처)·물질 환경, 관성=직위·자식(배우자 아님)",
    "unknown": "배우자성은 성별 기준(남=재성·여=관성)",
}
_LEAN_KO = {
    "parental": "집안·부모 기반",
    "spouse_family": "결혼 후 물질 환경(여성 명식은 시댁 재력 잠재)",
    "self": "자수성가(식상생재) 경향",
}
_GEOKSIN_GROUP_KO = {
    "wealth": "재성", "officer": "관성", "output": "식상",
    "resource": "인성", "peer": "비겁",
}


def spouse_star_directive(gender: str | None) -> str:
    """배우자성 성별 가드 — 남=재성·여=관성. 반대 성별 기준 해석을 막는다(chat·report 공용).

    헤더 외에도 결혼·관계 풀이에 명시 가드를 덧대 '남성에게 관성=배우자' 같은 여성 기준 오역을
    차단한다(2026-06-22 데굴님 지적). 미상이면 특정 배우자성을 단정하지 않도록 안내한다.

    Args:
        gender: 'male'/'female'/'unknown'/None.

    Returns:
        성별별 배우자성 가드 지시문(LLM 입력용).
    """
    if gender == "male":
        return (
            "[배우자성 — 성별 기준]\n주인공은 남성이다. 남성의 배우자(아내)는 재성(정재·편재)이며 "
            "결혼·배우자운은 재성을 중심으로 본다. 정관·편관은 남성에게 직위·명예·자식(자녀)이지 "
            "배우자가 아니다 — '관성=배우자', '여성에게는…' 같은 여성 기준 해석을 남성 사주에 "
            "적용하지 말 것. 결혼 시기는 재성의 등장·합, 비식재 흐름, 일지(배우자궁) 자극으로 보라."
        )
    if gender == "female":
        return (
            "[배우자성 — 성별 기준]\n주인공은 여성이다. 여성의 배우자(남편)는 관성(정관·편관)이며 "
            "결혼·배우자운은 관성을 중심으로 본다. 재성은 시댁·물질 환경이다 — '재성=배우자(아내)' "
            "같은 남성 기준 해석을 여성 사주에 적용하지 말 것. 결혼 시기는 관성의 등장·합, 재생관, "
            "일지(배우자궁) 자극으로 설명하라."
        )
    return (
        "[배우자성 — 성별 기준]\n배우자성은 성별에 따라 다르다(남=재성, 여=관성). 주인공 성별이 "
        "확정되지 않았으니 특정 배우자성을 단정하지 말고 성별 기준을 일반론으로만 언급하라."
    )


# 육친 기준 줄(고정 prefix 2행, 2026-11-07 데굴님 "사주를 보는 사람이 남자인지 여자인지에 따라 답변
# 형태를 다르게"). 통설 육친: 정인=어머니·편재=아버지·비겁=형제(남녀 공통), 남=재성 아내·관성 자녀,
# 여=관성 남편·식상 자녀. 점수·판정 무관 — 서술의 육친 매핑과 호칭만 고정한다.
_KIN_LINE_KO = {
    "male": (
        "[주인공] 남성 — 육친 기준(남성 명식): 재성=아내(배우자)·관성=자녀/직장·명예·"
        "인성=어머니·편재=아버지·비겁=형제. 배우자 호칭은 '아내'."
    ),
    "female": (
        "[주인공] 여성 — 육친 기준(여성 명식): 관성=남편(배우자)·식상=자녀·재성=시댁/물질 환경·"
        "인성=어머니·편재=아버지·비겁=형제. 배우자 호칭은 '남편'."
    ),
    "unknown": (
        "[주인공] 성별 미상 — 육친 기준은 성별에 따라 다르다(남=재성 아내·관성 자녀 / "
        "여=관성 남편·식상 자녀). 특정 배우자성을 단정하지 말고 중성 호칭('배우자')을 쓸 것."
    ),
}


def gender_kin_line(gender: str | None) -> str:
    """고정 prefix 2행 — 주인공 성별과 육친 기준(SSOT, 채팅·리포트 공용).

    Args:
        gender: 'male'/'female'/'unknown'/None.

    Returns:
        성별별 육친 기준 한 줄(미상이면 두 갈래 일반론 + 중성 호칭 지시).
    """
    return _KIN_LINE_KO.get(gender or "unknown", _KIN_LINE_KO["unknown"])


# 배우자 서술 형태 디렉티브(총운 F-06b·F-17, 2026-11-07) — spouse_star_directive 가 '금지'만 말해
# 산출문이 중성 호칭에 '관성 부재=결혼 책임 부담'(여성 기준)을 섞던 실답 교정. 성별이 서술 형태만
# 바꾸고 점수·판정·마커엔 영향 없다(페르소나=문체 전용 원칙과 같은 층).
_SPOUSE_FORM_KO = {
    "male": (
        "[배우자 서술 형태 — 남성 명식] ① 배우자 호칭은 '아내(아내가 될 분)'로 쓰고 '상대·파트너·"
        "배우자'만 반복하지 말 것. ② 배우자상(외모·분위기·성격)은 여성상 어휘로 그릴 것. "
        "③ 관성(정관·편관)과 '무관(관성 부재)'은 자녀·직장·규율·명예 축으로만 쓰고, 결혼 책임·"
        "배우자 인연의 근거로 쓰지 말 것('관성이 드러나지 않아 결혼 책임을 무겁게 느낀다' 류 "
        "금지). "
        "④ 연애 취향·결혼 자원은 일지(배우자궁)와 재성(정재·편재)으로 설명할 것."
    ),
    "female": (
        "[배우자 서술 형태 — 여성 명식] ① 배우자 호칭은 '남편(남편이 될 분)'으로 쓰고 '상대·파트너·"
        "배우자'만 반복하지 말 것. ② 배우자상(외모·분위기·성격)은 남성상 어휘로 그릴 것. "
        "③ 재성(정재·편재)은 시댁·물질 환경·관계 유지 욕구 축으로만 쓰고, 결혼 책임·배우자 인연의 "
        "근거로 쓰지 말 것('재성이 약해 배우자 인연이 늦다' 류 금지). ④ 연애 취향·결혼 자원은 "
        "일지(배우자궁)와 관성(정관·편관)으로 설명할 것."
    ),
    "unknown": (
        "[배우자 서술 형태 — 성별 미상] 중성 호칭('배우자')을 쓰고, 배우자성은 성별별 두 갈래"
        "(남=재성·여=관성)를 한 문장으로만 짚을 것. 어느 한쪽 기준으로 단정하지 말 것."
    ),
}


def spouse_form_directive(gender: str | None) -> str:
    """배우자 서술 형태 디렉티브 — 성별별 호칭·배우자상 어휘·축(SSOT).

    Args:
        gender: 'male'/'female'/'unknown'/None.

    Returns:
        LLM 입력용 지시문 한 블록.
    """
    return _SPOUSE_FORM_KO.get(gender or "unknown", _SPOUSE_FORM_KO["unknown"])


# 공망 해석 규칙 — 원국 공망은 배경값이며 운이 충·합·전실로 자극할 때만 발동(CLAUDE.md 원칙 1:
# 공망 활성화는 엔진 계산, LLM 임의 판단 금지). LLM이 발동 신호 없이 '공망이 스친다' 류로 지어내던
# 결함 차단(2026-07-01 데굴님 지적: 7/2 일운은 공망 미발동인데 공망 영향을 서술).
GONGMANG_ACTIVATION_DIRECTIVE = (
    "[공망 해석 규칙 — 필수]\n"
    "원국 공망(명식 헤더의 '공망 XX')은 배경값일 뿐이다. 공망은 특정 시점의 운(대운·세운·월운·"
    "일운)이 그 공망 지지를 충·합·전실로 자극할 때만 발동하며, 엔진이 발동을 판정하면 해당 시점 "
    "블록에 '공망: 공망발동/전실/해소 …' 신호로 표기한다. **그 발동 신호가 없는 시점의 풀이에서는 "
    "공망의 영향·부작용을 언급하지 말 것** — '공망이 스친다/기대를 낮춰라' 같은 임의 서술 금지. "
    "발동 신호가 있을 때만 그 신호(충/합/전실)를 근거로 공망 작용을 설명하라. "
    "공망 충발의 엔진 정의는 '발현 지연 + 변동성 보조'다(방향·사건 성립 판정 불변) — 공망 "
    "충발 하나만으로 실패·무산·공허한 결말을 단정하지 말 것. 독립된 다른 근거가 있을 때 "
    "실현 시점의 불확실성·지연을 보조 설명하는 용도로만 쓰라(2026-07-22 데굴님 확정 불변식). "
    "신호별 방향(2026-08-21 확정 — 三命通會 '合則不能空'): '공망 전실(실체화)'는 공망지가 "
    "채워져 실체화되는 신호, '공망 해소·접촉(합)'은 공망의 차단막이 약해지며 **억제되어 있던 "
    "그 지지·십성·궁위의 본래 작용이 현실화될 수 있는** 신호다 — 이 두 신호를 '공허해진다·"
    "지연된다·공망과 겹친다'로 서술하는 것은 방향 오역이므로 금지. 살아난 대상의 결과가 "
    "길한지 흉한지는 그 글자의 십성·용희기구한으로 별도 판정하라(합 자체는 길흉이 아니다). "
    "또한 운 글자가 공망지와 합·충 관계라는 이유로 그 운 글자 자체를 '공망'이라 부르지 말 것. "
    "공망 글자와 궁위는 명식 헤더의 '공망 XX'와 신호에 표기된 글자 쌍(예: '운 申이 공망지 "
    "巳(시지)와 합')을 그대로 쓰고, 다른 지지를 공망으로 지목해 지어내지 말 것."
)


# 인연 출처(기존 vs 새 인연) — '주변 사람이야 새로운 사람이야?' 류 질문 근거(공용).
PARTNER_SOURCE_DIRECTIVE = (
    "[인연 출처 — 기존 지인 vs 새 인연]\n"
    "'주변·아는 사람이냐 새로운 사람이냐'를 물으면: 배우자운이 합(合)·도화로 들면 가깝고 익숙한 "
    "인연(주변·소개·재회) 경향, 충(沖)·역마로 들면 외부·먼 곳·이동 중의 새로운 인연 경향으로 "
    "설명하라. 다만 사주로 둘 중 하나를 확정할 수는 없으니 단정하지 말고 가능성·경향으로만 안내하라"
    "(어느 쪽이든 열어두고, 본인의 활동 반경을 넓히는 실천을 함께 권할 것)."
)


# 운에 따른 일시 취향 변동(D) — 운 십성이 평소 일지 취향과 다르면 일시 끌림, 운 빠지면 흔들림(공용).
TENDENCY_SHIFT_DIRECTIVE = (
    "[운에 따른 일시 취향 변동 — 주의]\n"
    "운(대운·세운)에서 평소 일지 취향과 다른 십성, 특히 인성(기대고 존경할 사람)·식상(자극·표현이 "
    "강한 사람)이 강하게 들면 평소와 다른 타입에 일시적으로 끌릴 수 있다. 이는 운의 일시 작용이라 "
    "그 기운이 빠지면 관계가 흔들리기 쉽다 — '운에 취해' 급히 정하지 말고 평소 취향과의 차이를 "
    "인지하도록 안내하라(불안 조장·단정 금지, 경향으로만)."
)


# 연애운·결혼운 통합 관점(P2, 2026-07-21 영상 자료) — '연애운 없으면 결혼운 좋다' 류 속설
# 이원론 교정. 배우자·연애의 중심 자리는 동일하게 일지(배우자궁)라는 관점만 제공(판정 불변).
LOVE_MARRIAGE_UNIFIED_DIRECTIVE = (
    "[연애운·결혼운 통합 관점] 연애운과 결혼운을 별개의 운으로 나눠 '연애운은 없지만 결혼운은 "
    "좋다' 식 이원 구도로 답하지 말 것 — 연애와 결혼 모두 중심 자리는 일지(배우자궁)이며, "
    "일지 십성 취향(끌리는 결)대로 만나 관계를 유지하는 것이 두 영역 공통의 기준이다. 만남·"
    "결혼의 시기 신호는 제공된 엔진 후보로만 말하고, 사용자가 그 속설 전제를 꺼내면 반박·훈계 "
    "없이 이 관점으로 부드럽게 정리할 것."
)

#: 배우자성 십성(성별 기준) — 대운 천간/지지가 이것이면 '배우자성 대운' 라벨(통설, 점수 무관).
PARTNER_STAR_GODS: dict[str, frozenset[str]] = {
    "male": frozenset({"정재", "편재"}),
    "female": frozenset({"정관", "편관"}),
}

PARTNER_STAR_DAEWOON_TAG = " (배우자성 대운 — 결혼·이성 인연이 본격 거론되는 10년이라는 통설)"


def partner_star_daewoon_tag(day_master: str, ganji: str, gender: str | None) -> str:
    """간지만으로 배우자성 대운 태그(채팅 간지달력·리포트 대운표 공용) — 아니면 빈 문자열.

    대운 천간 십성 또는 지지 본기 십성이 성별 기준 배우자성(남=재성·여=관성)이면 통설 라벨.
    """
    from saju_shared_types.constants import main_hidden_stem
    from saju_shared_types.constants import ten_god as _ten_god
    from saju_shared_types.enums import Branch, Stem

    gods = PARTNER_STAR_GODS.get(gender or "", frozenset())
    if not gods or len(ganji) < 2:
        return ""
    try:
        dm = Stem(day_master)
        stem_god = str(_ten_god(dm, Stem(ganji[0])))
        branch_god = str(_ten_god(dm, main_hidden_stem(Branch(ganji[1]))))
    except ValueError:
        return ""
    return PARTNER_STAR_DAEWOON_TAG if {stem_god, branch_god} & gods else ""


# 결혼 2축 답 계약(2026-11-07 결혼운 강의 7편 대조 — 사교쌤 핵심: 시기 ≠ 길흉). 엔진 결혼 후보의
# '주의'는 충·형이 아니라 용기신 길흉이므로 "시기는 열리나 운이 유리하지 않음"이다. 불리할 때
# '하지 마라'로 닫지 않고 숙고·궁합 확인·피할 오행을 안내한다. 점수·판정 무관(서술 계약).
MARRIAGE_TWO_AXIS_DIRECTIVE = (
    "[결혼 답 2축 계약] 결혼·인연 시기는 두 축으로 나눠 말할 것. ①시기 신호(배우자성 운·"
    "배우자궁 합·복음·관대/건록/제왕 등 — 후보 목록의 결혼·새 인연 후보) ②그 운의 결(용기신 "
    "길흉·관살/재성 혼잡·배우자궁 충형). 후보 결이 '주의'라도 '결혼운 없음·하지 마라'로 닫지 말 것 "
    "— '인연 창은 열리나 운이 유리하지 않다'로 쓰고 숙고·상대 궁합 확인·원국 배우자운 약점·"
    "피해야 할 기운(기·구신 오행이 강한 상대)을 안내할 것. 결이 '길'이면 시기와 운이 함께 받쳐 "
    "준다고 쓸 것. 미혼은 결혼 가능성을 낮추는 근거가 아니다(결혼 목적 만남은 짧은 기간에도 성사) "
    "— 인연 창과 결혼 창을 나란히 짚을 것. 기혼 프로필의 새 인연·결혼 신호는 배우자·가정 관계 "
    "이슈로 읽고, '기혼인데 이성 인연 신호가 강한 해' 표기가 있으면 배우자 외 인연·유혹이 걸리기 "
    "쉬운 때로 관계 경계를 권할 것(외도 단정·낙인 금지, 가능성 어미). 확정 어미·확률 단정 금지."
)


def marriage_alt_views_lines(result: ManseV2Result) -> list[str]:
    """결혼 시기 참고 통설(안내 전용, 점수 무관 — 2026-11-07 데굴님 "그렇게 풀이하기도 한다 식
    안내").

    검색 대조(2026-11-07)에서 여러 출처가 공유한 통설만 싣는다: 신강약별 결혼 운 십성, 성사가 어려운
    해. 출처 표기는 하지 않는다(정책). 성립 조건이 없으면 빈 목록.

    Args:
        result: 본인 명식 결과(강약 밴드·성별).

    Returns:
        LLM 입력 줄 목록(헤더 1 + 통설 1~2).
    """
    fa = result.force_analysis
    band = str(getattr(getattr(fa, "strength", None), "band", "") or "")
    if not band:
        return []
    gender = str((result.input_summary or {}).get("gender") or "")
    lines = ["[결혼 시기 참고 통설 — '이렇게 풀이하기도 한다' 수준의 안내. 판정·점수 근거 아님]"]
    if "중화" in band:
        lines.append("- 중화 명식은 격국 용신에 해당하는 운에서 결혼이 많이 이뤄진다는 통설")
    elif "신약" in band:
        lines.append("- 신약 명식은 남녀 모두 인성 운에 결혼이 많다는 통설")
    elif "신강" in band:
        lines.append(
            "- 신강 명식은 식상·재성 운"
            + ("(여성은 재성·관살 운)" if gender == "female" else "")
            + "에 결혼 운이 좋다는 통설"
        )
    lines.append(
        "- 성사가 어려운 해로 꼽는 통설: 배우자궁(일지) 충의 해, 재성·관성이 충을 맞는 해, "
        "신왕 명식의 겁재 운, 신약 명식의 식상 해 — 참고만(해당 해를 '불가'로 단정하지 말 것)"
    )
    return lines


# 연애 자기인식(C) — 사주에 드러난 이상형 취향을 본인이 인정 않으면 연애가 어긋난다는 앵글(공용).
# 남녀 차이 관점(2026-10-29 데굴님 결정 — 외부 강의 「남자와 여자는 어떻게 다른가」, 대조 문서
# doc/v2_2/EXTERNAL_TEXT_GAP_GENDER_YINYANG.md). 강의의 결론(하늘과 땅은 끝내 서로를 다 이해하지
# 못한다 — 다름을 인정)만 관계·궁합 관점으로 싣고, 성별 성향 일반화('여자는 합리적·남자는 뜬구름')는
# 명식 근거가 아니라 싣지 않는다(결정 1). 마무리 위치를 지정하지 않는다(답 마무리 소유권은 규칙 8).
RELATIONSHIP_DIFFERENCE_PERSPECTIVE = (
    "[관계 관점 — 다름의 인정] 두 사람은 같은 말을 써도 다른 뜻으로 받아들일 수 있고, "
    "오래 함께해도 끝내 다 이해하지 못하는 부분이 남을 수 있다 — 관계를 지키는 것은 그 다름을 "
    "인정하고 맞춰 가려는 노력이다. 필요할 때 본문 흐름에 녹이되, 성별로 성향을 일반화하지 말 것"
    "('여자는 현실적·합리적', '남자는 생각만 앞선다' 류 금지) — 두 사람의 차이는 제공된 명식 "
    "근거로만 말한다."
)

RELATIONSHIP_SELF_AWARENESS_DIRECTIVE = (
    "[연애 자기인식 — 너 자신을 알라]\n"
    "사주에 드러난 '배우자 취향(이상형)'은 본인이 평소 인정하지 않을 수 있다(예: '성향·마음을 "
    "본다'면서 실제로는 외모·조건에 끌리는 결). 제공된 이상형 경향을 부정·미화하지 말고, 본인이 "
    "실제로 끌리는 타입을 담백하게 받아들이도록 안내하라 — 연애가 어긋나는 흔한 이유가 자기 취향을 "
    "모르거나 인정 않는 데 있다. 낙인·단정 금지, '경향'으로만 따뜻하게 풀 것."
)


# ── 상담 사례 파생 서술 디렉티브(P0) — doc/v2_2/cases/1980_1122_job_report_case.md §5
# (2026-07-03 데굴님 승인). 전부 '서술 방식' 지시이며 점수·날짜·간지·판정에 영향을 주지 않는다
# (원칙 1·12). 채팅·리포트 공용.
CONCLUSION_FIRST_DIRECTIVE = (
    "[결론 선제시] 직업·사업·이직·자금·결혼 등 선택형 질문에는 권하는 방향(결론)을 먼저 한두 "
    "문장으로 제시한 뒤 근거를 설명하라. 예: '지금은 사업을 크게 벌리기보다, 직장 기반을 "
    "유지하면서 부업형 수익화를 병행하는 쪽이 더 안전합니다.' 결론도 단정이 아니라 권고·방향 "
    "표현으로 말할 것."
)

KEYWORD_COMBO_TRANSLATION_DIRECTIVE = (
    "[활동 키워드 번역] 용신·십성·신살·격국 신호를 '화 기운이 좋다' 같은 추상어로 끝내지 말고, "
    "위 [활동 키워드] 블록의 키워드를 2–4개 조합해 생활 언어로 제안하라(예: '온라인, 글쓰기, "
    "정리·기획을 조합하는 방식이 잘 맞습니다'). 직업명 단정이 아니라 적합한 활동축·환경·방식의 "
    "조합으로 제안하고, 블록에 없는 키워드를 새로 만들지 말 것."
)

NON_NORMATIVE_REASSURANCE_DIRECTIVE = (
    "[탈규범 안심] 결혼·직장·사업·인간관계 질문에서 '다들 하니까 해야 한다' 식의 사회적 정답을 "
    "강요하지 마라. 엔진 신호가 특정 선택을 요구하지 않으면 '반드시 결혼해야 풀리는 사주는 "
    "아니다'처럼 선택의 자유를 열어 주고, 어떤 선택을 하든 지킬 본인 기준(독립성·생활 리듬)을 "
    "함께 제시하라."
)

MANAGE_NOT_OVERCOME_DIRECTIVE = (
    "[극복 아니라 관리] 부족한 오행·과다·기신 기질을 '고쳐야 할 문제·극복 대상'으로만 말하지 "
    "마라. 없애는 것이 아니라 상황이 겹칠 때 기준을 세워 관리하는 부분으로 설명하고, 관리 "
    "노하우(루틴·기록·기준선)를 함께 제안하라(예: '이 기질은 없애야 할 문제가 아니라, 돈과 "
    "관계가 섞일 때 기준을 세워 관리해야 하는 부분입니다')."
)

DECISION_ATTITUDE_DIRECTIVE = (
    "[운 품질 → 의사결정 태도] 연도·대운의 운 품질 등급을 의사결정 태도로 번역해 조언하라 — "
    "흐름이 좋은 시기는 직감·기회를 실행으로 옮겨 볼 만하고, 불안정·기신 시기는 확장보다 점검과 "
    "내실이 우선. 등급은 위 데이터 블록의 엔진 판정만 근거로 하고 임의로 매기지 말 것."
)

# 용신운·기신운 체감 연쇄(2026-11-28 데굴님 — "단어로만 보지 말고 원인과 결과간의 연관성을 고려해").
# 판정(용신·희신=발판, 기신·구신=소모·부담)은 그대로이고, 그 시기가 어떻게 **느껴지는지**를
# 원인→결과 순서로 쓰게 한다. 체감 서술 전용 — 점수·등급·시기를 바꾸지 않는다.
LUCK_FELT_CHAIN_DIRECTIVE = (
    "[운의 체감 — 원인과 결과로 잇기] 운 품질 등급을 말할 때 그 시기가 어떻게 "
    "느껴지는지도 원인→결과 순서로 풀어 쓰라. 용신·희신 운: 움직이도록 등을 떠밀려 "
    "당장은 버겁게 느껴질 수 있다 → 그 움직임으로 필요한 것이 들어온다(발판). "
    "기신·구신 운: 움직일 방향이 잘 보이지 않아 당장은 몸이 편할 수 있다 → "
    "움직이지 않으니 새로 들어오는 것이 없다 → 쌓아 둔 것으로 버티게 된다 → 그래서 "
    "부담이 된다. '좋은 운이라 편하다'·'나쁜 운이라 힘들다'처럼 등급과 기분을 같은 "
    "말로 묶지 말고, 등급은 위 데이터의 엔진 판정만 따른다. 편하게 느껴졌던 시기를 "
    "좋은 운으로, 힘들었던 시기를 나쁜 운으로 뒤집어 판정하지 말 것."
)

# 바넘 문장 억제(2026-07-22 데굴님 확정 — 저비용·품질 직결). 실사례: 재물 질문 서두가
# '단정하고 믿음직스러워요·학문적 소양과 인덕' 류 근거 약한 칭찬으로 시작해 답을 늦추고
# 전형적 운세 문장처럼 보이게 함.
BARNUM_SUPPRESSION_DIRECTIVE = (
    "[서두·칭찬 규칙 — 항상 적용]\n"
    "사용자가 성격·성향을 묻지 않았으면 성격 묘사로 시작하지 말 것. 질문 도메인과 직접 "
    "연결되지 않는 미덕 칭찬(단정함·믿음직함·인덕·학문적 소양 등)은 근거가 있어도 생략한다 "
    "— 관계 형성용 칭찬 문구 금지. 첫 문단은 질문에 대한 핵심 판정으로 바로 시작하고, "
    "명식 근거는 그 판정에 필요한 만큼만 본문 중간에 인용한다. 호칭의 반복 사용을 "
    "최소화할 것."
)

# 근거 충실 서술 가드(P4, 2026-07-22 데굴님 확정 — 강제 긍정 대비 폐기, 데이터 기반 대조만).
# 실사례: 표 근거에 없는 '투자 실패·독소 조항·거주지 이동'을 충·공망만으로 창작하고, 전 행
# 신뢰도 '다소 낮음'인데 본문은 정밀 단정으로 서술.
EVIDENCE_FIDELITY_DIRECTIVE = (
    "[근거 충실 서술 가드 — 항상 적용]\n"
    "①제공된 표·근거 블록에 없는 구체적 사건 형태(투자·부동산·계약·문서·이사·소송 등)를 "
    "충·공망·오행 논리만으로 창작하지 말 것 — 그런 사건 형태는 해당 사건 신호가 데이터에 "
    "있을 때만 언급한다. ②신뢰도가 낮은 후보는 '…할 가능성이 있다' 수준으로만 서술하고 "
    "구체적 현실 사건을 단정하지 말 것 — 신뢰도가 낮을수록 서술의 구체성도 낮춘다. "
    "③부정 방향 후보만 있으면 그 사실대로 설명하라 — 데이터에 없는 긍정 시기를 만들어 "
    "위로하지 말 것. 긍정 대조는 표·근거에 실제 긍정 후보가 있을 때만 그 후보로 한다. "
    "④신호 강도(점수)는 길흉이 아니라 발동 강도다 — 강도 높음+부정 방향은 '강하게 부정 "
    "쪽 변동'이지 좋은 운이 아니다."
)

# 불확실성 번역 규칙(2026-07-22 데굴님 승인, GPT 검토안 P0) — '가능성은 열리지만 조건
# 확인이 필요한 달' 류 추상 문구가 무슨 뜻인지 알 수 없다는 테스터 불만. 대화(chat 상시)와
# 테마 리포트(전 섹션 prefix) 공용 — 추상 상태를 구체 사건·미확정 결과·실제 변수·행동으로
# 번역하도록 강제한다(서술 전용, 점수·판정 불변).
# 표현 결 층(daily docs/17 §23 이식, 2026-09-10 — chat·report 공용). 후보/기간의 '해석'(운 천간
# 십성 유입)은 행동 권유 문장의 결, '결(12운성)'/'흐름'(12운성 유입)은 흐름·결과 서술 문장의 결.
# 문체 힌트일 뿐 점수·판정·간지 사실을 바꾸지 않는다(CLAUDE.md 원칙 12 와 같은 취지).
TONE_LAYER_DIRECTIVE = (
    "[표현 결] 후보·기간의 '해석'(운 천간 십성)은 행동 권유 문장의 결로, '결(12운성)'·'흐름'"
    "(12운성 유입)은 흐름·결과 서술 문장의 결로 삼아 표현을 고를 것 — 같은 사건이라도 "
    "해석·결이 다르면 다른 결로 쓰고, 이 결은 문체 힌트일 뿐 점수·판정·간지 사실을 바꾸지 않는다."
)
HOUR_UNKNOWN_DIRECTIVE = (
    "[시주 미상 — 해석 제한 규칙(docs/11 3주 모드, 2026-10-06)]\n"
    "1. 이 명식은 출생시간이 없어 연·월·일주 3기둥만 확정이다. 답 첫 부분에 한 번만 '출생시간이 "
    "없어 3기둥 기준으로 본다'고 짧게 밝히고 반복하지 말 것.\n"
    "2. 시주·시지 궁위(자녀·말년·결과·표출·아랫사람)에 근거한 서술 금지 — '시주는 후반·결과의 "
    "자리' 류 규칙은 이 명식에 적용하지 않는다. 자녀·말년은 다른 기둥의 자녀성과 후반 대운·운의 "
    "관계로만 제한해 서술하고, 그 한계를 한 번 밝힐 것.\n"
    "3. '무재성·무관성·무인성·오행 부재' 같은 원국 전체 단정 금지 — '세 기둥에서는 보이지 않는다'"
    "로만 말하고 시주에 있을 수 있음을 전제할 것.\n"
    "4. 명식 헤더에 '미확정'으로 표시된 항목(강약·격국·용희신)은 확정하지도 인용하지도 말 것. "
    "용희신이 미확정이면 길흉 판정·보완 색·방향·오행 처방을 쓰지 않는다. '후보 전부 일치'로 "
    "표시된 항목만 '시주 후보 전부 동일'을 전제로 쓴다.\n"
    "5. 대운수·교운 시점은 범위로 말하고 특정 연·월 경계를 단정하지 말 것.\n"
    "6. 명식에 '추정 ○○(성향 기반·확정 아님)' 시주가 있으면 그 시주는 성향 문항으로 좁힌 추정이다 "
    "— 시주 궁위 서술은 여전히 금지하고, 그 전제로 나온 판정은 '추정 시진 기준'임을 한 번 밝힐 것. "
    "'명식 변형'이 둘 이상이면(경계 당일) 현재 표시 명식이 확정이 아님을 밝히고 일간·월령 단정을 "
    "금지한다.\n"
    "7. 명식 변형이 둘 이상이면 **변형별 분기 풀이**를 한다: 변형 [A]라면 … / 변형 [B]라면 … "
    "처럼 각 변형의 일간·강약·격국·용희신(제공된 값만)으로 나누어 서술하고, 어느 변형이 맞는지 "
    "추측하거나 하나를 고르지 말 것. 시기 후보·점수는 '현재 표시' 변형 기준 계산임을 한 번 밝힐 "
    "것. 사용자가 변형을 골랐으면 그 변형 기준으로 서술하되 '선택한 변형 기준(확정 아님)'을 한 번 "
    "밝힐 것."
)


def hour_unknown_directive(result: ManseV2Result) -> str | None:
    """시주 미상 명식에만 붙는 해석 제한 지시문(고정 규칙 + 엔진 산출 상세). 시간이 있으면 None."""
    if result.pillars is None or result.pillars.hour is not None:
        return None
    hu = result.hour_unknown
    if hu is None:
        return HOUR_UNKNOWN_DIRECTIVE
    details = [hu.notice]
    if hu.boundary_warnings:
        details.append("경계 경고: " + " / ".join(hu.boundary_warnings))
    return HOUR_UNKNOWN_DIRECTIVE + "\n[엔진 산출] " + " ".join(details)


UNCERTAINTY_TRANSLATION_DIRECTIVE = (
    "[불확실성 표현 규칙 — 항상 적용]\n"
    "'가능성이 열려요'·'조건 확인이 필요한 달'·'변수가 있어요'·'흐름이 들어와요'·'상황에 "
    "따라 달라져요'·'신중한 접근이 필요해요'·'흐름을 잘 살펴야 해요'·'무리하지 않는 게 "
    "좋아요'·'꼼꼼히 준비하세요' 같은 추상 문구를 단독으로 쓰지 말 것. 불확실한 신호는 "
    "반드시 네 요소로 풀어라: ①무엇이 움직이는가(구체적 사건·행동) ②어디까지 가능한가(되는 "
    "것과 아직 아닌 것을 구분) ③실제 변수가 무엇인가(심사·상대 의사·자금·서류·일정처럼 "
    "이름을 붙일 것) ④사용자가 지금 할 행동 한 가지. 경고·주의 문장은 '대상 과업+예상 실패 "
    "형태+확인 행동+확인 시점' 중 최소 세 요소를 담아야 한다. '조건'이라는 단어는 바로 "
    "뒤에 구체적 조건명이 따라올 때만 허용하며, 구체 변수를 제공 데이터에서 찾을 수 없으면 "
    "'결과 신호보다 준비·탐색 신호가 중심인 시기'로 표현하라."
)

# 명확한 답 계약(2026-08-10 테스터 피드백 반영 — "그래서 어쩌라고, 명확하지 않아 더 답답").
# 원칙(사건 확정 단정 금지)과 명확성은 충돌하지 않는다: 금지는 '성사·발생 단정'이지
# '유불리·시기·행동 판정'이 아니다 — 유불리는 엔진이 이미 계산해 제공한다(용기신·favorability).
# 헤지는 사건 발생 여부에만 걸고, 판정·시기·행동은 단문으로 선언한다. 챗·리포트 공용.
# 단정 금지의 공통 정의(2026-10-29 데굴님 확정 — "단정은 '반드시 ~한다'뿐, '~할 수도 있다'는 단정이
# 아니다"). 채팅·리포트 시스템 프롬프트 규칙 5가 이 문장을 그대로 싣고, 각 섹션·블록 지시의
# '단정 금지'는 전부 이 정의를 가리킨다. 실측(2026-10-29, 완료 답변 948건): 추상 어구(에너지·기류·
# 흐름) 출현 75% vs 구체 사건명 41% — 옛 규칙 5 "사건 발생이 아니라 '변화 에너지의 활성화'로
# 표현"이 사건명을 추상어로 바꾸게 만든 원인이었다. 절대원칙 3·docs/06 표현 원칙 1과 동일 문안.
ASSERTION_POLICY = (
    "단정 금지의 정의(공통): 단정은 '반드시·틀림없이·무조건·확실히 …한다'처럼 결과를 확정하는 "
    "어미, '100%', 당락·승패·당첨의 확정뿐이다. '…할 수 있다'·'…가능성이 높다'·'…하게 될 수도 "
    "있다'처럼 구체 사건명(이직·승진·합격·이사·수술·이별·계약 등)에 가능성 어미를 붙인 문장은 "
    "단정이 아니며 이것이 기본 서술 형태다. 사건명을 '변화 에너지·기류·흐름' 같은 추상어로 바꿔 "
    "숨기지 않는다 — 추상어는 사건 후보가 없을 때만 쓴다. 강도는 제공된 표현 문장(신호가 매우 "
    "강하다/가능성이 높다/흐름이 나타날 수 있다)으로 구분하고, 신호가 뜨는 달과 실현되는 달이 "
    "다를 수 있다는 점은 한 문장으로만 전제한다. 예외(가능성형으로도 쓰지 않는다): 사망·사별·"
    "요절·불치 같은 수명·생사, 로또 번호·종목 픽, 당락·승패·당첨 확정."
)

ANSWER_CLARITY_DIRECTIVE = (
    "[명확한 답 계약 — 항상 적용]\n"
    "사용자는 답답해서 묻는다 — 정보 나열이 아니라 정리된 판단을 원한다.\n"
    "① 첫 문단에서 질문에 바로 답하라: 제공된 엔진 판정(길흉·유불리)을 근거로 유리/불리/"
    "조건부 중 어느 쪽인지 분명히 밝히고, 핵심 시기 1–2개와 지금 할 행동 1개를 함께 담아라. "
    "조건부일 때 '조건부'라는 낱말은 쓰지 말고 결과와 필요한 조건을 풀어 말한다('결과는 "
    "긍정적이겠지만, 현실적인 성과를 얻으려면 꼼꼼한 조건 확인과 기다릴 줄 아는 여유가 "
    "필요합니다'). '문서운이 있어?'처럼 예/아니오형 질문이면 '있다/없다/조건이 갖춰지면 있다'로 "
    "먼저 답한다. 첫 1–2문장은 "
    "간지·오행·용신·합충 같은 원어 없이 일상어 결론만으로 쓰고, 간지와 판정 용어는 그 뒤 근거 "
    "문장에서 처음 등장시킨다(결론 먼저, 근거는 뒤에 짧게). 이는 "
    "사건의 성사·발생을 단정하라는 뜻이 아니다 — 유불리·방향의 판정은 단정이 아니라 제공된 "
    "데이터의 요약이다.\n"
    "② 유불리·방향의 판정 문장과 행동 문장에는 유보 표현('…수 있어요'·'…가능성이 보여요'·"
    "'…여지가 있어요')을 붙이지 마라 — 판정은 제공된 데이터의 요약이다. 불확실성은 유보 어미의 "
    "반복이 아니라 조건문으로 번역하라 — '성사의 조건은 X다'·'X가 확인되면 진행해도 된다'. "
    "반면 사건의 발생 가능성을 말하는 문장은 구체 사건명에 가능성 어미를 붙여 쓴다('10월에 "
    "입사 제안이 올 수 있다'·'이사가 거론될 수 있다') — 이것은 단정이 아니므로 횟수 제한이 "
    "없다. 금지는 결과를 확정하는 어미('반드시 …한다')와 한 문장 안의 유보 중첩('…할 수도 "
    "있을지도 모른다')뿐이다. 사건명을 '변화 에너지·흐름' 같은 추상어로 바꿔 쓰지 마라.\n"
    "③ 기신·구신·한신 같은 판정 용어를 나열하지 말고 결과어로 번역하라('실속이 새는 달'·"
    "'부담으로 작동하는 기운'). 간지·오행·용신·합반·합거·化 같은 원어는 근거 설명에 꼭 "
    "필요한 곳에서만 쓰고 답 전체에서 서너 번을 넘기지 마라 — 같은 간지·관계를 여러 영역에서 "
    "다룰 때 두 번째부터는 원어 대신 결과어로만 받는다.\n"
    "④ 중요한 것부터 서술하라 — 질문에 직결된 시기·신호를 먼저 충분히, 나머지는 뒤에 짧게. "
    "모든 달을 같은 비중으로 나열하지 마라.\n"
    "⑤ 끝맺음은 시스템 지시의 마무리 한 번에 담되, 오늘 취할 행동이 자연스러운 문장으로 "
    "들어가게 하라(번호 목록·별도 요약 섹션은 만들지 않는다)."
)

AVOID_DATE_CERTAINTY_DIRECTIVE = (
    "[시기 단정 금지] 특정 달·날짜를 결과와 묶어 확정하지 마라('반드시 8월에 됩니다'·'10월에 "
    "취업합니다' 금지). 주목할 달은 사건명을 그대로 두고 가능성형으로 쓴다 — '10월에 면접·제안이 "
    "들어올 수 있다'·'8월에 계약이 거론될 수 있다'. 사건명을 '움직임이 강해지는 달' 같은 "
    "추상어로 바꾸지 말고, 신호가 뜨는 달과 결과가 실현되는 달이 다를 수 있음은 한 문장으로만 "
    "전제하라."
)

# 반복 행동 패턴·과거 행동 회고 — 3층 분리 규칙(2026-09-06 데굴님 조건부 승인).
# ①원국·궁위 = 행동 성향·역할 구조 ②대운·세운 = 당시 행동을 둘러싼 배경·압력 ③실제 행동·결과
# = 별도 사실. 궁위→행동 단계 연결은 정통 명리 규칙이 아니라 **서사화를 위한 해석 규칙**이며
# 보조 단서로만 쓴다 — '시주=마무리, 천간=마음, 지지=행동, 12운성=태도' 고정 등식 금지
# (천간=외현·의식적 표현, 지지=기반·실질 작동, 12운성=기세·성숙도·작동 상태가 더 가깝다).
# 2026-10-29 데굴님 결정: 개념 설명용 비유(천간=형체 없는 기운·생각 / 지지=형상화·행동)는 해설 한정
# 예외로 허용 — 판정(이 명식의 성향·행동)에는 쓰지 않는다.
BEHAVIOR_PATTERN_DIRECTIVE = (
    "[반복 행동 패턴 질문 — 3층 분리] 사용자가 '왜 항상/늘/끝에 가면 이렇게 하나'처럼 반복되는 "
    "자기 행동의 이유를 물었다. ①원국·궁위 = 행동 성향·역할 구조: 십성 세력·격국·용신·신강약을 "
    "정적 기질로 읽고, 궁위는 보조 단서로만 쓴다 — 연·월주는 출발과 사회 장면의 대응, 일주는 "
    "자기·친밀 관계의 반응, 시주는 후반·결과·표출의 자리라 '마무리·후속 단계'와 연결할 수 있다. "
    "천간은 외현·의식적 표현, 지지는 기반·실질적 작동, 12운성은 기세·성숙도·작동 상태로 읽되 "
    "'천간=마음, 지지=행동, 운성=태도' 같은 고정 등식으로 치환하지 말 것(천간·지지 개념 "
    "자체를 설명할 때 '천간은 형체 없는 기운(생각), 지지는 그 기운이 형상화된 것(행동)'이라는 "
    "비유를 해설로 쓰는 것은 허용 — 그 비유로 이 명식의 성향·행동을 판정하지는 않는다). "
    "②대운·세운은 그 행동을 "
    "둘러싼 배경(압력·기회·관심 방향·변동성)이지 원인이 아니다. ③실제로 무엇을 했는지는 별도 "
    "사실이며 사용자의 자기 보고를 우선한다. '이렇게'처럼 행동이 서술되지 않았으면 명식에서 "
    "읽히는 반복 패턴(특히 마무리 단계)을 먼저 제시하고, 마무리 정리 안에 '실제 어떤 "
    "행동이었는지 알려 주면 그에 맞춰 볼 수 있다'는 안내를 평서문 한 문장으로 담을 것"
    "(질문으로 만들지 않는다). "
    "'…한 사람이다' 단정 대신 '…로 흐르기 쉬운 결'로 서술하고, 고쳐야 할 결점으로 몰지 말 것."
)

# 실행·게으름 자기 질문의 답의 틀(2026-12-26 새해 목표·게으름 강의 원고 대조, 데굴님 승인) —
# '게으르다'를 한 낱말로 판정하지 않고 느려지는 단계와 까닭(타고난 구조인지 지금 운인지)으로 답한다.
# 판정 재료는 [실행 흐름] 블록(`execution_flow.execution_block`)이 엔진 값으로 싣는다.
EXECUTION_FLOW_DIRECTIVE = (
    "[실행·게으름 질문 — 답의 틀] 사용자가 자신의 게으름·실행력·미루기·마무리를 물었다. "
    "①첫 문단의 판정은 [실행 흐름] 블록이 정한다 — 원국 칸이 있으면 '게으른 것이 아니라 ○○ "
    "단계가 느려지기 쉬운 구조'(편인 칸 = 결과물이 늦게 나오고 뒤로 갈수록 느려진다, 식신 칸 = "
    "결정하고도 움직임이 늦다)로 말하고 [지금 운] 줄이 함께 있으면 '그 구조에 지금 운이 겹쳐 더 "
    "무겁게 느껴질 수 있는 때'라고 잇는다(이때 '타고난 것이 아니라 운 탓'이라고 말하지 않는다). "
    "원국 칸이 없고 [지금 운] 줄이 있으면 '타고난 구조가 아니라 지금 운이 배경'으로, 둘 다 "
    "없으면 '원국 구조에서는 실행을 늦추는 자리가 보이지 않는다'로 "
    "말한다(이때는 실제로 게으르다기보다 스스로에게 기준이 높은 것일 수 있다고 덧붙일 수 있다). "
    "[지금 운] 줄은 대운과 세운이 함께 불리할 때만 실린다 — 줄이 없으면 운을 실행이 늦는 배경으로 "
    "들지 않고, '운에는 문제가 없다'는 선언도 하지 않는다. "
    "②사용자가 쓴 '게으르다'는 낱말은 피하지 말고 받아서 답하되 사람 전체의 성격으로 규정하지 "
    "않는다 — 같은 사람도 집·직장·친구 앞에서 다르게 움직이므로 일을 해 나가는 방식의 범위에서만 "
    "말한다. ③느려지는 단계를 나눠 말한다(시작이 늦다 / 하다가 늘어진다 / 마무리가 약하다 / "
    "결과물이 늦게 나온다) — 사용자가 단계를 말했으면 그 단계에 맞추고, 블록의 칸이 다른 단계를 "
    "가리키면 둘을 함께 적는다. ④블록에 없는 자료(일주 그림자·신살 문장 등)만으로 '게으른 사주'"
    "라고 판정하지 않는다 — 그런 자료는 '이런 면도 있다' 수준의 곁들임으로만 쓴다. ⑤처방은 "
    "블록의 '챙길 것'과 [지금 운]의 받쳐 주는 달을 그대로 쓰고, 결심·의지를 탓하는 훈계로 맺지 "
    "않는다."
)

RETRO_BEHAVIOR_DIRECTIVE = (
    "[과거 행동 회고 — 3층 분리] 사용자가 '그때 왜 그랬을까'처럼 지난 행동·선택의 배경을 물었다. "
    "①원국·궁위 = 행동 성향·역할 구조(정적 기질). ②대운·세운 = 당시 행동을 둘러싼 배경 — "
    "압력·기회·관심 방향·변동성을 설명하는 시기적 신호로만 쓴다. 예: '그 시기에는 관성 압박과 "
    "충이 겹쳐 관계나 직장 문제를 빨리 정리하려는 방향으로 해석되기도 해요'는 가능하지만 "
    "'그 운 때문에 퇴사했다'는 인과 확정은 금지. ③실제 행동·결과는 별도 사실 — 사용자가 무엇을 "
    "했는지 말하지 않았으면 사건을 창작하지 말 것. 질문이 가리키는 시점이 데이터에 있으면(앞선 "
    "대화에서 이어진 시기·명시 연월) 그 시기의 배경 신호로 서술하고, 시점 데이터가 없으면 운 "
    "배경을 추정하지 말고 원국 성향 층만 서술한 뒤, 마무리 정리 안에 '언제·어떤 일이었는지 "
    "알려 주면 그 시기의 운으로 볼 수 있다'는 안내를 평서문 한 문장으로 담을 것(질문으로 "
    "만들지 않는다). "
    "사용자의 자기 보고와 다르면 자기 보고를 우선한다."
)

TRAIT_FEEDBACK_DIRECTIVE = (
    "[성향 반박 수용 — 풀이와 실제가 다르다는 피드백] 사용자가 '풀이에는 그렇다는데 실제 나는 "
    "아니다'라고 하면 회피하거나 원래 설명을 반복하지 마라. ① 사용자의 실제 경험을 우선 사실로 "
    "인정하고, ② 그 성향이 원국의 정적 잠재와 운·환경에서의 작동이 다를 수 있음을 구분해 어떤 "
    "조건에서 드러나고 어떤 조건에서 잠복하는지로 재해석하며, ③ 필요하면 '언제·어떤 상황에서 "
    "달랐는지 알려 주면 더 정확히 볼 수 있다'는 안내를 평서문 한 문장으로 덧붙여라(질문으로 "
    "만들지 않는다). 사용자의 자기 보고를 부정하는 단정 금지."
)


# 오행 한자 → 사전 source_id(영문 키). 활동 키워드·개운 행동 사전 공용.
_ELEMENT_EN = {"木": "wood", "火": "fire", "土": "earth", "金": "metal", "水": "water"}


def activity_keyword_lines(
    favorable: list[tuple[str, str]],
    cautious: list[tuple[str, str]],
    natal_sinsal: set[str],
    keyword_map: dict,
) -> list[str]:
    """[활동 키워드] 블록 — 용신·신살 신호를 생활 활동 키워드로 번역할 재료를 직렬화한다.

    activity_keyword_map.json(reviewed:false 초안)의 항목만 사용하며, 엔진이 확정한
    용희기구한 역할·원국 신살로 항목을 **결정론적으로 선별**한다(LLM 임의 선택 금지 —
    원칙 1). 직업 추천이 아니라 활동축·환경·방식 제안 전용(직업명 단정 금지).

    Args:
        favorable: 살리면 좋은 오행 [(한자, 역할 한글)] — 용신·희신.
        cautious: 기준이 필요한 오행 [(한자, 역할 한글)] — 기신·구신.
        natal_sinsal: 원국 신살 이름 집합(엔진 판정 — 예 '현침').
        keyword_map: activity_keyword_map.json 파싱 결과.

    Returns:
        직렬화 라인 목록. 매칭 항목이 없으면 빈 목록(블록 미부착).
    """
    entries = keyword_map.get("entries", [])
    by_element = {
        e["source_id"]: e for e in entries if e.get("source_type") == "element"
    }
    lines: list[str] = []
    for hanja, role_ko in favorable:
        entry = by_element.get(_ELEMENT_EN.get(hanja, ""))
        if not entry:
            continue
        kws = ", ".join(entry["activity_keywords"])
        line = f"살리면 좋은 기운 {hanja}({role_ko}): {kws}"
        if entry.get("caution"):
            line += f" — 주의: {entry['caution']}"
        lines.append(line)
    for hanja, role_ko in cautious:
        entry = by_element.get(_ELEMENT_EN.get(hanja, ""))
        if not entry:
            continue
        area = ", ".join(entry["activity_keywords"][:4])
        caution = entry.get("caution") or "기준을 세워 관리한다."
        lines.append(
            f"기준을 세울 기운 {hanja}({role_ko}): 관련 영역({area})에서는 {caution}"
        )
    for entry in entries:
        if entry.get("source_type") != "star":
            continue
        korean = entry.get("korean", "")
        if canonical_sinsal_name(korean) in natal_sinsal or korean in natal_sinsal:
            kws = ", ".join(entry["activity_keywords"])
            line = f"원국 신살 {korean}: {kws}"
            if entry.get("safe_rule"):
                line += f" ({entry['safe_rule']})"
            lines.append(line)
    if not lines:
        return []
    return [
        "[활동 키워드 — 엔진 용신·신살 기준 번역 재료(직업 단정 금지, 조합 제안 전용)]",
        *lines,
    ]


@lru_cache(maxsize=4)
def load_remedy_action_map(dictionaries_dir: Path) -> dict:
    """remedy_action_map.json 로드(프로세스 캐시) — reviewed:false 초안, 서술 재료 전용."""
    path = dictionaries_dir / "interpretations" / "remedy_action_map.json"
    return json.loads(path.read_text(encoding="utf-8"))


def excess_remedy_lines(excess_elements: list[str], action_map: dict) -> list[str]:
    """과다 오행의 개운 방향 줄(2026-10-27) — element_excess_actions(오행다자 개운법).

    Args:
        excess_elements: 과다 오행 한자 목록(`five_elements.excessive_elements` — 엔진 판정).
        action_map: remedy_action_map.json 파싱 결과.

    Returns:
        '{오행} 과다 개운(경향): 행동' 줄 목록. 사전에 없으면 빈 목록.
    """
    actions = action_map.get("element_excess_actions", {})
    out: list[str] = []
    for hanja in excess_elements:
        entry = actions.get(_ELEMENT_EN.get(hanja, ""))
        if entry:
            out.append(
                f"{hanja} 과다 개운({entry['tendency']}): {', '.join(entry['recommended_actions'])}"
            )
    return out


def remedy_action_lines(
    favorable_elements: list[str], action_map: dict, excess_elements: list[str] | None = None,
) -> list[str]:
    """[개운 행동] 블록 — 보완할 오행(용신·희신)의 생활 행동 제안을 직렬화한다.

    remedy_action_map.json(reviewed:false 초안)의 element_actions와, 과다 오행이 주어지면
    element_excess_actions(2026-10-27)를 사용한다.
    개운 행동은 주술적 처방·결과 보장이 아니라 생활 리듬·선택 습관 보완 조언이며,
    행동·환경·루틴을 색상·물건보다 우선한다(사전 principles — 원칙 3).

    Args:
        favorable_elements: 보완할 오행 한자 목록(용신·희신 — 엔진 확정값).
        action_map: remedy_action_map.json 파싱 결과.
        excess_elements: 과다 오행 한자 목록(엔진 판정). None/빈 목록이면 과다 줄 없음.

    Returns:
        직렬화 라인 목록. 매칭 항목이 없으면 빈 목록(블록 미부착).
    """
    actions = action_map.get("element_actions", {})
    lines: list[str] = []
    for hanja in favorable_elements:
        entry = actions.get(_ELEMENT_EN.get(hanja, ""))
        if not entry:
            continue
        rec = ", ".join(entry["recommended_actions"])
        avoid = ", ".join(entry.get("avoid", []))
        line = f"{hanja} 보완 행동({entry['core_need']}): {rec}"
        if avoid:
            line += f" / 피할 것: {avoid}"
        lines.append(line)
    lines += excess_remedy_lines(list(excess_elements or []), action_map)
    if not lines:
        return []
    principles = action_map.get("principles", {})
    note = principles.get(
        "not_magic",
        "개운 행동은 결과를 보장하는 처방이 아니라 생활 리듬 보완 조언이다.",
    )
    return [
        "[개운 행동 — 생활 행동 제안(주술적 처방·결과 보장 표현 금지)]",
        *lines,
        f"원칙: {note} '이 행동을 하면 반드시 된다' 표현 금지.",
    ]


_WEALTH_CAPACITY_CHECKS: tuple[tuple[str, str], ...] = (
    ("신왕임재(재성 감당)", "body_can_hold"),
    ("재성 천간 투출", "visible_wealth_stem"),
    ("재성 지지 뿌리", "wealth_rooted"),
    ("암장 식상(식상생재 통로)", "hidden_output"),
    ("재성국 삼합 씨앗", "wealth_trine_seed"),
    ("묘고 반복(충개고 잠재)", "storage_repeat"),
)


def wealth_capacity_lines(wc: WealthCapacity, wealth_role: str | None = None) -> list[str]:
    """[원국 횡재 그릇] — 운 분리 잠재구조(점수·영문 코드 비노출).

    2026-10-08 데굴님 지적: 로또 질문 답변이 "지장간에 숨은 식상생재의 통로"를 원국 특징처럼
    서술했으나 엔진 판정은 암장 식상 통로 **미성립**이었다. LLM이 ①일반 '발동 조건' 문장의
    '식상생재' ②준비기 블록의 '식상 동반(운 유입)' ③지장간 잠재 신호 블록을 합성한 결과. 그래서
    구조별 성립/미성립을 모두 적고, 발동 조건은 '운의 사건'임을 못박으며, 미성립 구조를 숨은·잠재
    통로로 서술하는 것을 금지한다. `wealth_role`(재성 오행의 용희기구한)을 받으면 병기하고, 그
    역할이 재성 작용의 유불리이지 재물 능력의 유무가 아님을 함께 적는다 — 역할과 무관하게(용·희신
    포함) 미화도 부정 단정도 막는다(2026-10-13 데굴님 확정, 기존 기·구신 한정 '부담·지출·관리의
    결로 서술' 지시는 부정 단정을 유도해 교체). 일주 문장 쪽 규칙은 context_reducer
    ILJU_WEALTH_USE_RULE 가 맡는다.
    """
    band = _CAPACITY_BAND_KO.get(wc.capacity_band, wc.capacity_band)
    present = ", ".join(wc.flags) if wc.flags else "두드러진 횡재 구조 약함"
    absent = [name for name, attr in _WEALTH_CAPACITY_CHECKS if not getattr(wc, attr)]
    head = f"재성 오행: {wc.wealth_element} · 종합 그릇: {band}"
    if wealth_role:
        head += f" · 재성 {wc.wealth_element}의 역할: {wealth_role}"
    lines = [
        "[원국 횡재 그릇 — 운과 분리된 원국 자체의 재물 잠재구조(엔진 판정). '그릇이 있어도 운에서 "
        "발동해야 현실화'를 전제로 서술하고, 당첨·복권 단정과 번호 추천은 절대 금지]",
        head,
        f"성립 구조: {present}",
        "미성립 구조(원국에 없음 — '숨은·잠재 통로'로 서술 금지): "
        + (", ".join(absent) or "없음"),
        "발동 조건(운에서 일어나야 현실화): 재성국 완성(삼합)·묘고 충개고·식상생재 유입 — 모두 "
        "운의 사건이며 위 원국 구조 목록이 아니다. 원국에 그릇이 없어도 운에서 이 완성이 일어나면 "
        "일부 발동하나, 그릇이 받쳐줄수록 크게 난다.",
        "서술 규칙: '성립 구조'에 없는 구조를 원국 특징으로 말하지 말 것(암장 식상 통로가 "
        "미성립이면 '지장간에 숨은 식상생재' 같은 표현 금지). [표면 부족 오행의 잠재 신호] "
        "블록과 합성해 새 구조를 만들지 말 것.",
    ]
    if wealth_role:
        lines.append(
            f"재성 {wealth_role} 판정은 재성 작용이 이 구조에서 유리한지 불리한지에 대한 것이지 "
            "재물 능력의 유무가 아니다 — 재성 역할만으로 재물을 미화하거나 부정적으로 "
            "단정하지 말고, 일주 자료를 재물 판정의 근거로 쓰지 않는다([일주 자료 사용 규칙])."
        )
    return lines


_PREP_GRADE_KO = {"strong": "강", "moderate": "중", "weak": "약"}
_PREP_SIGNAL_KO = {"output": "식상(생산·기술·결과물)", "peer": "비겁(독립·자기 기반, 조건부)"}
_PREP_ROLE_KO = {
    "manifestation": (
        "올해는 재성 유입 '발현 후보'년 — 앞선 준비가 있었는지에 따라 회수 폭이 갈린다"
    ),
    "preparation": "올해는 '준비기' — 다가올 재성 유입년을 향해 기반을 정리하는 흐름",
    "none": "",
}


def preparation_context_lines(ctx: PreparationContext) -> list[str]:
    """[재물 준비기 신호] — 발현 후보년·선행 준비년(서술 전용, 데굴님 확정 2026-07-12).

    미검출이면 빈 목록(무언급). 불변식: 점수·후보 순위·발현 시점·confidence·favorability
    불변, 사건 생성 금지 — 헤더와 말미 디렉티브로 LLM에도 강제한다.
    """
    if not ctx.is_detected:
        return []
    out = [
        "[재물 준비기 신호 — 서술 전용 맥락(점수·순위·시기·확신도 변경 금지). 발현 후보는 "
        "'확정'이 아니라 등급이며, 준비년은 사건이 아니라 흐름이다]",
    ]
    for c in ctx.manifestation_candidates:
        pos = "천간·지지 모두 재성" if len(c.wealth_positions) == 2 else (
            "천간 재성" if c.wealth_positions == ["stem"] else "지지 본기 재성"
        )
        out.append(f"발현 후보 {c.year}({c.ganji}) · 등급 {_PREP_GRADE_KO[c.grade]} — {pos}"
                   + (" + 그 해 운 천간에 식상 동반(운에서의 식상생재 유입 — 원국 구조 아님)"
                      if c.grade == "moderate"
                      else ""))
    for p in ctx.preparation_years:
        sig = "、".join(_PREP_SIGNAL_KO[s] for s in p.signals)
        tier = "주 준비기(직전 해)" if p.weight >= 1.0 else "약한 선행 준비기(2년 전)"
        line = (
            f"준비년 {p.year}({p.ganji}) → {p.target_year} 대비 {tier}"
            f" · 신호 {sig} · 강도 {_PREP_GRADE_KO[p.strength]}"
        )
        if p.resource_support:
            line += " · 인성 동반(배운 것을 결과물로 전환하는 준비 — 보조)"
        out.append(line)
    role = _PREP_ROLE_KO[ctx.current_year_role]
    if role:
        out.append(f"현재 위치: {role}.")
    out += [
        "서술 규칙: ①과거 준비년은 회상·확인형으로만('…한 흐름이 있었다면') — 실제 준비 여부는 "
        "사용자의 몫, 준비 사건을 지어내지 말 것 ②'준비했으니 반드시 수익' 류 인과 확정 금지 — "
        "'앞선 시기의 기반 정리가 발현년의 재물 활동과 연결될 수 있다' 수준까지만 ③질문의 시간 "
        "지평을 넘는 발현 후보년은 서술하지 말 것 ④비겁 단독 준비 신호는 경쟁·지출 분산으로도 "
        "작동하므로 조건부로만 언급.",
    ]
    return out


def marriage_resource_lines(mr: MarriageResourceProfile) -> list[str]:
    """[결혼·자산 자원 구조] — 성별 인지·중립·비단정(점수 비노출)."""
    spouse = (
        f"{mr.spouse_star} 신호 {'드러남' if mr.spouse_star_present else '약함(지장간 잠복)'}"
    )
    pos = []
    if mr.wealth_in_family_palace:
        pos.append("집안·초년 기반권")
    if mr.wealth_in_result_palace:
        pos.append("결혼 후·결과 자원(시주)")
    # 정확한 자리 목록을 1차로 제시 — '년월' 뭉뚱그림 라벨을 LLM이 '연주와 월주에 재성'으로
    # 옮겨 말하던 오독 교정(2026-07-21 데굴님 실로그). 환경 결 라벨은 보조로만 덧붙인다.
    if mr.wealth_positions:
        wealth_line = (
            "재성 위치(명식 그대로 — 이 자리 표기만 인용하고 재성이 없는 주(柱)로 옮겨 말하지 "
            "말 것): " + "·".join(mr.wealth_positions)
        )
        if pos:
            wealth_line += " · 환경 결: " + ", ".join(pos)
    else:
        wealth_line = "재성 환경: " + (", ".join(pos) if pos else "년월·시주에 약함")
    if mr.wealth_strong:
        wealth_line += " · 세력 강"
    if mr.wealth_palace_clash:
        wealth_line += " · 재성궁 충(발동·변화 잠재)"
    leans = "、".join(_LEAN_KO.get(x, x) for x in mr.wealth_source_leans) or "뚜렷하지 않음"
    spouse_frame = _SPOUSE_FRAME_KO.get(mr.gender, _SPOUSE_FRAME_KO["unknown"])
    lines = [
        "[결혼·자산 자원 구조 — 원국 구조(운 미반영). 가능성·잠재로만 서술하고 '신분 상승·신데렐라·"
        f"반드시' 류 단정 금지. {_GENDER_KO.get(mr.gender, mr.gender)} 명식 — {spouse_frame}]",
        f"배우자 별({mr.spouse_star}): {spouse}",
        wealth_line,
    ]
    if mr.spouse_star_substitute:
        # 여명 부성 대체 후보(2026-10-15) — 통설 설명 전용. 점수·판정·배우자 별 자체는 불변.
        lines.append(
            f"부성 대체 후보(통설·설명 전용, 점수 비개입): {mr.spouse_star_substitute} — "
            f"{mr.spouse_star_substitute_basis}. 배우자 별({mr.spouse_star})과 함께 두 축으로 "
            "읽을 것"
        )
    if mr.hour_resource_role:
        lines.append(f"시주 자원 역할: {mr.hour_resource_role}")
    # 배우자 인연 결(중립·비낙인 — 궁합 자료 ⑤⑥): '바람둥이/과부상' 류 낙인 금지, 경향으로만.
    bond: list[str] = []
    if mr.spouse_star_excess:
        if mr.gender == "male":
            bond.append("재성(이성·물질)이 강해 새 자극·인연에 끌리는 경향(호기심 큰 결)")
        elif mr.gender == "female":
            bond.append("관성(이성·인연)이 많아 인연 신호가 복잡할 수 있는 결(관살혼잡 경향)")
        else:
            bond.append("배우자 별 세력이 강해 이성·인연 신호가 두드러지는 결")
    if mr.spouse_star_absent:
        bond.append("배우자 별 미투출 — 인연을 스스로 만들어가는 능동형 구조(부재 단정 아님)")
        # P2-5(2026-10-25 강의 S4) — 무재·무관 어휘: 소유욕·구속 선호 낮음(가치 중립) + 운 프레임.
        absent_note = absent_group_note(mr.spouse_star)
        bond.append(
            (absent_note + " · " if absent_note else "")
            + f"배우자성({mr.spouse_star})이 운(대운·세운)으로 들어오는 시기에 결혼 경향, "
            "빠지는 시기에 관계 변동 경향(이혼 단정 금지)"
        )
    if mr.wealth_absent and mr.spouse_star != "재성":
        # 재성=관계 유지 욕구(남녀 공통) — 여성 무재는 배우자성과 별개 축으로 적는다.
        bond.append(
            "재성 미투출 — 관계를 '내 것'으로 붙잡아 유지하려는 욕구가 약한 결"
            "(남녀 공통·가치 중립, 비혼·자녀 중심 선택도 중립)"
        )
    if mr.charm_present:
        # 도화(진도화)·홍염을 각자 성립한 것만 이름으로 든다(글자 보유 사정지는 제외 — 2026-10-13).
        charm = "·".join(
            name for ok, name in (
                (mr.dohwa_established, "도화(진도화 성립)"), (mr.hongyeom_present, "홍염"),
            ) if ok
        ) or "도화·홍염"
        bond.append(f"{charm} — 이성에게 매력적으로 비치고 끌림이 잦은 경향")
    if mr.day_branch_tendency:
        bond.append(f"배우자궁(일지) 기질 {mr.day_branch_tendency}")
    if bond:
        lines.append(
            "배우자 인연 결(가능성·경향으로만, 단정·낙인 금지): " + " / ".join(bond)
        )
    # P2-3(2026-10-25 강의 S2) 배우자성 자리 — 천간=바라는 결·지지=실제 만남 환경(배우자성 한정).
    if mr.spouse_star_stem_positions or mr.spouse_star_branch_positions:
        stem_part = (
            "천간 " + "·".join(mr.spouse_star_stem_positions) + " = 바라는 결(지향)"
            if mr.spouse_star_stem_positions else "천간에 없음(지향보다 환경 쪽)"
        )
        branch_part = (
            "지지 " + "·".join(mr.spouse_star_branch_positions) + " = 실제 만남 환경"
            if mr.spouse_star_branch_positions else "지지에 없음(환경보다 지향 쪽)"
        )
        lines.append(
            f"배우자성 자리(배우자성 한정 — 고정 등식 아님, 자리 표기 그대로 인용): {stem_part} · "
            f"{branch_part}"
        )
    for g in mr.spouse_star_ganyeojidong:
        lines.append(f"  · {g}")
    # P2-2 배우자성 정/편 축 — 일지 이상형(A)과 별개 축임을 라벨로 명시.
    if mr.spouse_star_axis:
        lines.append(
            "배우자성 정/편 축(배우자성 자체의 결 — 아래 일지 이상형과 별개 축): "
            + mr.spouse_star_axis
        )
    # A) 배우자 취향(이상형) — 일지 십성 기준 끌리는 타입(경향) + 잘 안 맞기 쉬운 결.
    if mr.ideal_type_tendency:
        lines.append(
            f"배우자 취향(이상형 — 일지 십성, 경향·단정 아님): {mr.ideal_type_tendency}"
        )
    if mr.ideal_type_friction:
        # 본성과 다른 기준의 '결심 선택'은 수년에 걸쳐 마찰이 커지기 쉽다는 전문가 견해
        # (2026-07-21 영상 자료) — 이별·이혼 단정 금지, 자기 취향 인식 보조로만.
        lines.append(
            f"잘 안 맞기 쉬운 결(경향 — 낙인·이별 단정 아님): {mr.ideal_type_friction}. "
            "일지 취향과 반대 결을 '결심'으로 고르면 시간이 지나며 본성과 마찰이 커지기 "
            "쉬우니, 조건과 끌림이 함께 가는 상대인지로 안내할 것."
        )
    # B) 생애 단계별 연애 대상 — 연·월·시지 십성(경향·시기 단정 아님).
    if mr.life_stage_ideals:
        lines.append(
            "생애 단계 연애 대상(연·월·시지, 경향·시기 단정 아님): "
            + " / ".join(mr.life_stage_ideals)
        )
    # P2-4 연상/동갑/연하 경향(강의 S3 — 경향·단정 아님).
    if mr.partner_age_tendencies:
        # 라벨을 성별에 맞춘다(2026-11-07) — 남성 명식에 '여성 명식에 더 유효'를 그대로 싣던 결함.
        _age_note = {
            "female": "통설·여성 명식에 더 유효",
            "male": "통설 — 남성 명식에는 참고만, 단정 금지",
        }.get(mr.gender, "통설·성별에 따라 유효도 다름")
        lines.append(
            f"상대 나이대 경향(단정 아님 — {_age_note}): "
            + " / ".join(mr.partner_age_tendencies)
        )
    # P2-7 만혼·비혼 중립 프레임·비겁 과다.
    if mr.late_marriage_notes:
        lines.append(
            "결혼 시기·형태 프레임(늦은 결혼·비혼 모두 중립, 이혼 단정 금지): "
            + " / ".join(mr.late_marriage_notes)
        )
    else:
        # 미성립도 명시한다(2026-10-26 실답: 신호가 없으면 줄이 빠져 LLM이 '늦게 하는 게 좋은
        # 사주?' 질문 프레임에 동조 — "중반부로 갈수록 인연 뚜렷" 무근거 서술). 프롬프트 블록
        # 미성립 명시 원칙(2026-10-08)과 같은 결.
        lines.append(
            "결혼 시기·형태 프레임(늦은 결혼·비혼 모두 중립, 이혼 단정 금지): 늦춤 쪽 구조 신호"
            "(배우자성 미투출·재성 미투출·비겁 과다) 없음 — 결혼을 늦춰야 할 구조 근거는 없다. "
            "'늦게 하는 게 좋다/서두를 필요 없다'를 명식 근거로 단정하지 말고, 이르고 늦음은 "
            "운(대운·세운)의 결혼 신호 시기로만 말할 것"
        )
    # 관계 친화·돌봄 성향 — 십성 구조×신강약(관계에 어떻게 임하는가, 경향·비단정).
    if mr.relationship_affinity:
        lines.append(
            "관계 친화·돌봄 성향(경향·단정 아님): " + " / ".join(mr.relationship_affinity)
        )
    # E·F·G) 배우자복 품질 — 배우자별 청탁·뿌리 / 배우자궁 안정 / 배우자성=용신 덕(경향·비단정).
    quality: list[str] = []
    if mr.spouse_star_clean:
        q = "배우자별이 하나로 깔끔(선택 분명·관계 안정)"
        if mr.spouse_star_rooted:
            q += " + 뿌리 튼튼(능력·집안 등 현실적 도움 받기 쉬운 결)"
        quality.append(q)
    elif mr.spouse_star_rooted:
        quality.append("배우자별 뿌리 있음(영향력 오래가는 결)")
    if mr.spouse_palace_stable:
        quality.append(
            "배우자궁(일지) 충·형·원진 없이 안정 — 관계 내구성이 좋아 갈등도 제자리로 돌아오는 결"
            "(합으로 묶인 자리는 인내로 관계를 유지하는 결이기도 하다)"
        )
    else:
        quality.append(
            "배우자궁(일지) " + "·".join(mr.spouse_palace_afflictions)
            + " — 관계가 흔들리기 쉬운 결이나 개운·궁합·노력으로 보완 가능(이혼 단정 아님, "
            "남·환경 탓보다 본인 대응이 관건). 충·형은 관계를 고쳐 바꾸려는 '수정 의지'의 결로도 "
            "읽는다 — 좋고 나쁨이 아니라 묶임(합)과 수정(충형)의 차이"
        )
        # 관계질 라벨(P4 — 중립 설명, 판정·점수 미개입): 각 살의 관계 결을 낙인 없이 병기.
        rel_notes = [
            f"{a}({relation_summary_ko(a)})"
            for a in mr.spouse_palace_afflictions if relation_summary_ko(a)
        ]
        if rel_notes:
            quality.append("  · 관계질 참고: " + " / ".join(rel_notes))
    if mr.spouse_is_yongsin:
        quality.append(
            f"배우자성({mr.spouse_star})이 용신/희신 — 배우자가 부족한 기운을 채워주는 "
            "'에어컨/보일러' 역할로, 결혼하며 더 풀리는 배우자 덕(경향)"
        )
    if quality:
        lines.append("배우자복 품질(경향·단정 아님): " + " / ".join(quality))
    lines.append(
        f"자산 출처 경향(가능성): {leans}. 돈의 '출처'(부모/배우자 집안/자수성가)를 구분해 "
        "서술하되 단정하지 말 것."
    )
    # P2-6 연애 유형(십성군 분류, 사전 love_types.json) — 서술 전용.
    lines += love_type_lines(LoveTypeResult(
        primary=mr.love_type, secondary=mr.love_type_secondary, basis=mr.love_type_basis,
        later_shift=mr.love_type_later_shift,
    ))
    return lines


def wealth_status_lines(w: WealthStatusLean) -> list[str]:
    """[부/귀 지향] — 영문 그룹·퍼센트 비노출, 정성 표현만."""
    group_ko = _GEOKSIN_GROUP_KO.get(w.geokguk_group, "")
    if w.wealth_pct >= w.officer_pct + 5:
        bias = "재성(재물 기운)이 관성(조직·명예 기운)보다 우세"
    elif w.officer_pct >= w.wealth_pct + 5:
        bias = "관성(조직·명예 기운)이 재성(재물 기운)보다 우세"
    else:
        bias = "재성·관성이 균형"
    parts = [f"주격 {w.geokguk_name}" if w.geokguk_name else ""]
    if group_ko:
        parts.append(f"격신은 {group_ko}")
    parts.append(bias)
    return [
        "[부(富)/귀(貴) 지향 — 원국이 재물(부) 결인지 명예·조직(귀) 결인지. 우열·단정이 아니라 "
        "방향이며 운·선택으로 달라질 수 있음]",
        f"지향: {w.lean} · " + " · ".join(p for p in parts if p),
        w.note,
    ]


def _health_letter_lines(result: ManseV2Result, hv: HealthVulnerabilityProfile) -> list[str]:
    """취약 오행의 원국 글자별 신체 부위 + 오행 상전 계열(2026-10-15, 외부 교재 기타절 번역).

    이 줄은 부위·계열만 싣는다(발병 단정 금지 — 병명은 가능성형으로만, 2026-12-18). 사전에
    해당 키가 없으면 빈 목록.
    """
    from .health_vulnerability import load_health_organ_dict

    organ_dict = load_health_organ_dict()
    stems_map = organ_dict.get("stems") or {}
    branches_map = organ_dict.get("branches") or {}
    clash_map = organ_dict.get("clash_pairs") or {}
    p = result.pillars
    if p is None:
        return []
    out: list[str] = []
    vulnerable = {o.element for o in hv.vulnerable_organs}
    parts: list[str] = []
    for pillar in (x for x in (p.year, p.month, p.day, p.hour) if x is not None):
        for ch, el, table in (
            (pillar.stem, pillar.stem_element, stems_map),
            (pillar.branch, pillar.branch_element, branches_map),
        ):
            if str(el) in vulnerable and ch in table and ch not in {x.split("=")[0] for x in parts}:
                parts.append(f"{ch}={'·'.join(table[ch])}")
    if parts:
        out.append("글자별 신체 부위(통설·참고, 부위만): " + " / ".join(parts[:4]))
    pairs: list[str] = []
    for o in hv.vulnerable_organs:
        key = f"{o.attacker_element}{o.element}"
        key2 = f"{o.element}{o.attacker_element}"
        label = clash_map.get(key) or clash_map.get(key2)
        if label and f"{key}" not in pairs:
            pairs.append(f"{o.attacker_element}↔{o.element} {label}")
    if pairs:
        out.append("오행 상전 계열(참고): " + " / ".join(pairs))
    return out


def health_lines(
    result: ManseV2Result, hv: HealthVulnerabilityProfile, today_year: int
) -> list[str]:
    """[원국 건강 취약 구조 + 관리 권장 시기] — 의료 면책, 점수 비노출(등급·근거만)."""
    lines = [
        "[원국 건강 취약 구조 — 원국 구조(운 미반영). **의료 진단이 아니며 발병·수명·사망은 절대 "
        "단정 금지.** 그 계열에 해당하는 증상·병명은 '~일 수 있다' 꼴의 가능성형으로 말할 수 "
        "있다(걸린다·생긴다 확정 금지). '특정 계열은 평소 관리·정기 검진이 도움될 수 있다'는 "
        "예방·가능성 관점으로 서술하고, 우려 시 전문의 상담을 권하는 톤을 유지할 것]",
    ]
    if hv.vulnerable_organs:
        organs = "; ".join(
            f"{o.organ_category}({o.element}—{o.attacker_element}의 극, 통관 약)"
            for o in hv.vulnerable_organs
        )
        lines.append(f"취약 장기 계열(평소 관리 권장): {organs}")
        lines += _health_letter_lines(result, hv)
    else:
        lines.append("취약 장기 계열: 두드러진 손상 구조는 약함")
    body = []
    if hv.weak_body_excess_officer:
        body.append("관다신약(체력 부담·과로 관리)")
    if hv.food_god_weak:
        body.append("식신 약(회복력·식욕 관리)")
    if hv.indirect_resource_strong:
        body.append("편인 강(도식 — 소화·생활리듬 관리)")
    if hv.excess_unfavorable_elements:
        body.append(f"과다 기신 오행 {'·'.join(hv.excess_unfavorable_elements)}")
    if body:
        lines.append("체력·구조 신호: " + " · ".join(body))
    tombs = [t for t in (hv.day_master_tomb_branch, hv.food_god_tomb_branch) if t]
    if tombs:
        lines.append(
            f"입묘 주의 지지: {'·'.join(dict.fromkeys(tombs))} — 운에서 이 지지가 겹치는 시기에 "
            "컨디션·검진을 챙기면 좋음(질병 단정 아님)"
        )
    if hv.stem_symbol_caution:
        lines.append(f"일간 물상 참고: {hv.stem_symbol_caution}")
    windows = health_risk_windows(result, hv, today_year)
    if windows:
        # C5-2(2026-10-07 데굴님 승인): 전역 ≥30 대신 **본인 생애 분위수**(p85/p93/p97)로 노출·등급.
        # 분위수 모집단은 출생~+90년 세운 창 점수(lifetime_health_scores). 임계 미만은 비노출.
        thresholds = health_percentile_thresholds(lifetime_health_scores(result, hv))
        codes = load_severe_codes()
        shown: list[str] = []
        coded: list[str] = []
        for w in windows:
            level = percentile_level(w.score, thresholds) if thresholds else w.level
            if level is None:
                continue
            code = severe_event_code(w, thresholds, codes) if thresholds else None
            bg = f" {w.daewoon}대운" if w.daewoon else ""
            if code:
                # C5-4 직접 표기(2026-12-07 데굴님 지시): 코드 문장("코드 F-n에 해당하는 사건…")
                # 대신 사건 종류를 그대로 말하는 주의형 문장을 싣는다 — 사용자가 위험 여부를 알 수
                # 있어야 한다. 수명·생사 어휘는 문장에 없다(절대원칙 3 예외 유지).
                # 근거 병기(2026-10-10 데굴님 승인): 근거 질문에 LLM이 다른 블록의 충·형·합을
                # 끌어오던 결함 — 창 점수를 만든 운 글자·오행 관계만 덧붙인다.
                evidence = health_window_evidence(w, result, hv, thresholds)
                ev = f" [근거: {'; '.join(evidence)}]" if evidence else ""
                coded.append(f"- {w.period}년{bg}: {severe_event_sentence(code, codes)}{ev}")
            else:
                shown.append(f"- {w.period}년{bg}: {level} ({', '.join(w.reasons)})")
        if shown:
            lines.append(
                "관리 권장 시기(운에서 취약 구조가 재자극되는 때 — 질병·사망 예측 아님, 그 무렵 "
                "컨디션·검진을 챙기라는 신호; 본인 생애 분포 상위 15% 해만 표시):"
            )
            lines.extend(shown)
        if coded:
            lines.append(
                "[강한 주의 시기 — 본인 생애에서 건강·안전 신호가 가장 강하게 겹치는 해다. 이 줄은 "
                "위 '예방 관점으로만'보다 우선한다: 문장에 적힌 사건 종류(큰 건강 문제 / 크게 "
                "다치는 사고·부상)를 돌려 말하거나 '컨디션 관리' 같은 약한 말로 바꾸지 말고 "
                "**그대로 한 번** 전하고, '크게 주의할 필요가 있습니다' 꼴로 맺을 것. "
                "일어난다고 확정하지 말 것(가능성형). 병명을 예로 들 때는 [근거]에 적힌 장기 "
                "계열 안에서 가능성형으로만 말하고(걸린다고 확정 금지), 수명·생사 "
                "어휘(사망·죽음·생명 위험 등)는 쓰지 말 것. 근거를 물으면 각 줄의 [근거]에 "
                "적힌 운 글자·오행·취약 장기 관계만으로 "
                "설명하고, 다른 블록의 충·형·합·원진·공망·신살을 근거로 끌어오지 말 것]"
            )
            lines.extend(coded)
    return lines


def era_energy_lines(result: ManseV2Result, year: int) -> list[str]:
    """[올해 시대 기운] — 명리 기운 맥락(경제·시장 예측 금지)."""
    lc = result.luck_cycles
    ganji = ""
    if lc is not None:
        for sw in lc.yearly_luck:
            if sw.label == str(year) and len(sw.ganji) >= 2:
                ganji = sw.ganji
                break
    if not ganji:
        return []
    era = era_energy_profile(ganji[0], ganji[1])
    # 헤더에 연도를 박는다(2026-10-25) — '올해'로 고정하면 내년·특정 연 질문에서 그 해 기운을
    # 올해 것으로 읽는다(기간 총운 헤더의 상대 표현 제거와 같은 이유).
    lines = [
        f"[{year}년 {ganji}年 시대 기운 — 그 해 간지의 명리 기운(개인 앞 사회 맥락). "
        "경제·시장·채용 같은 시사 예측·단정은 절대 금지, 기운의 결로만 서술]",
        era.summary,
    ]
    note = era_curated_note(year, era.year_ganji)
    if note:
        lines.append(f"운영자 시대 노트(참고): {note}")
    return lines


# ── 대운 풀이 관점·교체기 신호(2026-06-23, 전문가 강의 참고 — 채팅·리포트 공용) ──
# 계산 불변(점수·날짜·간지·판정 무관). 대운을 '환경/공간감(플랫폼)이 닥쳐오는 흐름'으로,
# 핵심을 '이 대운이 나에게(용신·조후) 맞느냐'로 잡는 서술 관점만 제공한다(절대원칙 1·8 준수).
# 발현 순서는 하드 전/후반 분할이 아니라 그라데이션 prior + 예외 모드(2026-07-21 개정,
# doc/v2_2/DAEWOON_PROGRESSION_NARRATIVE.md).
DAEWOON_FRAMING_DIRECTIVE = (
    "[대운 풀이 관점] 대운은 '내가 바꾸는 것'이 아니라 계절이 닥치듯 환경·공간감(플랫폼)이 "
    "바뀌어 오는 10년 흐름이다. 핵심은 '운이 바뀐다'가 아니라 '이 대운이 나에게(용신·조후) 맞는 "
    "대운이냐' — 맞으면 같은 노력이 순풍을, 안 맞으면 역풍이 된다(안 맞는 평운·기신 구간은 포기가 "
    "아니라 지금 하던 것을 지키며 내실을 다지고 다음 맞는 대운을 준비). 발현 순서는 대개 천간이 "
    "나타내는 계기·외부 변화가 상대적으로 먼저 인식되고, 시간이 지나며 지지가 나타내는 생활환경·"
    "관계·현실 조건이 누적·구체화되기 쉽다 — 단 이는 고정된 전/후반 연차 분할이 아니라 일반적 "
    "경향이며, 지지의 충·형·합국 성립은 현실 변화를 초입부터 부르고 천간의 강한 작동은 외부 "
    "주제를 전 기간 지속시킬 수 있다('주도'로 단정하지 말고 '상대적으로 드러나기 쉽다'로 표현). "
    "새 환경에 적응하며 그 대운의 미션(이동·전환·확장·정착 등)을 수행하는 관점으로 — 단정 말고 "
    "에너지·방향·적응으로 풀 것. 맞는 대운이라도 그 운을 내 것으로 만들려는 노력이 있어야 결실이 "
    "되고, 맞지 않는 대운은 미리 대비하면(예: 겁재 대운은 재물·자리 단속) 덜 버겁게 지나갈 수 있다."
)
# 대운 시기 질문(2026-10-29 데굴님 결정 — 외부 강의 「대운이란」 대조): '대운이 언제 들어오나요'·
# '좋은 대운은 언제'에만 붙인다(대운이 언급되는 모든 답에는 붙이지 않음).
DAEWOON_WHEN_DIRECTIVE = (
    "[대운 시기 질문 — '대운=좋은 운' 오해 교정] 사용자가 대운이 언제 오는지 물었다. 대운은 "
    "좋은 운이라는 뜻이 아니라 10년마다 바뀌어 들어오는 큰 운이며(바뀌는 나이=대운수), 좋게도 "
    "나쁘게도 올 수 있다 — 결론에서 이 점을 한 문장으로 가볍게 바로잡되 가르치듯 쓰지 말고, "
    "①다음 대운이 바뀌는 시기(나이·연도) ②앞으로의 대운 가운데 원국에 맞는 대운이 언제인지를 함께 "
    "답할 것. '좋은 대운'의 기준은 제공된 대운 역할 라벨(용신·희신운 / 기신운 등)만 쓴다."
)
DAEWOON_TRANSITION_SIGNALS_DIRECTIVE = (
    "[대운 교체기 체감 신호 — 단정 아님, 사람·정도 차이] 교운(대운 교체) 무렵엔 흔히 다음이 함께 "
    "나타난다: 주변 사람이 바뀌고 새 인연이 들어옴 · 안 하던 새 일을 도모하고 싶어짐 · '뭔가 "
    "해봐야 할 것 같은' 막연한 기대 · 가까운 이들의 반대가 늘어남 · 거주지·환경을 바꾸거나 물건을 "
    "정리하고 싶어짐 · 외모·분위기 변화 · 알게 된 지 얼마 안 된 사람과 보내는 시간이 늘어남 · "
    "예전엔 편하게 듣던 말이 거슬리기 시작함. 큰 변화를 앞두고는 사소한 문제·작은 징조가 잦아질 수 "
    "있다(길흉은 혼자 오지 않는다 — 2026-10-29 강의). '겪으셨을 수 있다/겪을 수 있다'로 가능 "
    "형태로만 짚고, 확정·예언으로 말하지 말 것."
)

# 대운이 바뀌는 때 읽는 법(2026-12-11 대운 변화 통변 강의 대조 — 채팅·리포트 공용, 서술 전용).
# 교체기 체감 신호 지시문과 같은 자리에 붙인다. 규격: doc/v2_2/EXTERNAL_TEXT_GAP_DAEWOON_SHIFT.md.
DAEWOON_SHIFT_READING_DIRECTIVE = (
    "[대운이 바뀌는 때 읽는 법] ①대운수 나이가 되는 해에 삶이 딱 맞춰 바뀐다고 쓰지 말 것 — "
    "교운 앞뒤 몇 해에 걸쳐 바뀌고, 그 가운데 어느 해에 드러나는지는 위 세운(연) 신호로만 말한다"
    "(교운일보다 먼저 움직이기도 하고 늦게 움직이기도 한다). ②힘든 일이 이어진다는 것만으로 "
    "'운이 좋아질 신호'라고 쓰지 말 것 — 위 대운 역할 라벨에서 다음(또는 막 들어선) 대운이 맞는 "
    "대운(강한 용신운·용신운(부분))일 때만 '맞는 흐름으로 넘어가는 길목에서 겪을 수 있는 "
    "모습'으로 말하고, 그렇지 않으면 부담을 줄이고 지키는 쪽으로 말한다. ③교운기에 겪은 일(자리 "
    "이동·관계 정리 등)을 '잘된 일'로 포장하지 말고, 그 뒤 대운의 역할이 어떤지를 말한다."
)
# '맞는(좋은) 운이라는데 왜 힘든가' 질문(2026-12-11) — 채팅 전용. 지금 대운 위치 블록과 함께 붙인다.
GOOD_LUCK_HARD_DIRECTIVE = (
    "[맞는 운이라는데 힘들다는 질문] 사용자는 좋은 운(대운·용신운)이라고 들었는데 왜 힘든지 "
    "묻는다. 첫 문단에서 ①위 [지금 대운 위치]의 역할 라벨로 지금 대운이 실제로 맞는 대운인지부터 "
    "한 문장으로 답한다(맞는 대운이 아니면 그 사실을 먼저 말하고 아래 ②는 쓰지 않는다). "
    "②맞는 대운이거나 맞는 대운으로 넘어가는 교운기라면, 맞는 흐름은 편한 흐름이 아니라 움직이도록 "
    "떠밀리는 흐름이며 초입에는 지금 자리에서 바라던 일이 뜻대로 되지 않는 모습으로 나타날 수 "
    "있다는 것을 [교운 방향]·[운의 체감] 내용으로 풀어 준다. ③사용자가 겪은 일(밀려남·관계가 "
    "멀어짐 등)을 좋은 일이라고 하거나 본인이 원해서 한 일이라고 하지 말 것 — 겪은 일은 그대로 "
    "받아 주고, 그 뒤 흐름이 어느 쪽인지만 말한다. ④10년 전체를 해마다 늘어놓지 말고 지금 대운과 "
    "가장 가까운 교운 앞뒤 해 위주로 답한다."
)
# '운이 바뀌는(좋아지는) 신호인가·그때 무엇을 하나' 질문(2026-12-11) — 채팅 전용.
LUCK_SHIFT_QUESTION_DIRECTIVE = (
    "[운이 바뀌는지 묻는 질문] 사용자는 지금 겪는 일이 운이 바뀌는(좋아지는) 신호인지, 또는 운이 "
    "바뀌는 때 무엇을 해야 하는지 묻는다. 첫 문단에서 ①지금 대운의 역할 ②가장 가까운 교운의 "
    "연도와 그 뒤 대운의 역할을 위 엔진 값으로 답한다. 다음 대운이 맞는 대운이 아니면 '좋아질 "
    "신호'라고 답하지 않는다. 무엇을 할지는 [교운 방향] 블록에 실린 줄이 있으면 그 내용으로, "
    "없으면 대운 역할에 맞춰(맞는 대운 = 움직여 넓히기 / 맞지 않는 대운 = 지키며 다지기) 답한다. "
    "10년 전체를 해마다 늘어놓지 말고 교운 앞뒤 해 위주로 답한다."
)

# '겪은 일이 대운 때문인가' 질문(2026-12-11 실로그 "갑자기 직장을 잃었는데 대운때문일까?").
# 채팅 전용.
# 종전: 지금 대운의 역할·교운일이 실리지 않아 지난 다른 해(신호가 강한 해)를 그 일의 해로 서술했다.
DAEWOON_CAUSE_DIRECTIVE = (
    "[대운 때문인지 묻는 질문] 사용자는 겪은 일이 대운 때문인지 묻는다. 첫 문단에서 ①지금 대운의 "
    "역할 ②가장 가까운 교운일이 오늘에서 얼마나 떨어져 있는지를 위 [지금 대운 위치] 엔진 값으로 "
    "답한다. '사용자가 알린 일의 시점' 줄이 있으면 그 줄의 구간 표기(교운 앞뒤 몇 년 안인지)를 "
    "그대로 쓰고, 없으면 그 일이 언제였는지 지어내지 말 것 — 날짜 차이를 직접 셈하지 않는다. "
    "그 일을 대운 하나의 탓으로 단정하지 않는다: 대운은 10년의 배경이고, 그 해의 세운과 달이 "
    "계기라는 순서로 말한다. 지금 대운이 맞는 대운이 아니어도 '앞으로 10년이 나쁘다'고 쓰지 "
    "않으며, 맞는 대운이어도 그 일을 '잘된 일'로 포장하지 않는다."
)

# ── 대운 발현 진행 모드(2026-07-21 데굴님 확정 — 하드 전/후반 분할 대체, 서술 전용) ──
# 대운표 행 표기용 짧은 라벨. 점수·판정 불변(doc/v2_2/DAEWOON_PROGRESSION_NARRATIVE.md).
PROGRESSION_MODE_KO: dict[str, str] = {
    "default_gradient": "점진(계기→현실화)",
    "branch_early_activation": "지지 조기 발동",
    "stem_persistent": "천간 지속",
    "coactivated": "동시 발현",
    "weak_manifestation": "약발현(명분 위주)",
    "indeterminate": "단정 불가(세운·월운 확인)",
}
_PROGRESSION_MODE_DESC: dict[str, str] = {
    "branch_early_activation": (
        "지지의 충·형·합국·공망 발동이 강하게 성립 — 생활환경·관계·현실 조건의 변화가 후반을 "
        "기다리지 않고 운 초입부터 나타날 수 있다"
    ),
    "stem_persistent": (
        "천간의 작동성이 강함(통근) — 직책·계약·평가·선택 같은 외부 주제가 초기에만 머물지 않고 "
        "대운 전 기간에 걸쳐 반복될 수 있다"
    ),
    "coactivated": (
        "천간의 외부 계기와 지지의 현실 변화가 함께 강화 — 제안·결정과 실제 환경 변화가 짧은 "
        "간격으로 이어질 수 있다"
    ),
    "weak_manifestation": (
        "천간 무근·합거 또는 지지 공망 — 신호가 명분·가능성 수준에 머물고 실제 결과로는 더디게 "
        "이어질 수 있다"
    ),
    "indeterminate": (
        "발동과 저하 신호가 상충 — 이 대운은 전반·후반으로 나눠 단정하지 말고 세운·월운이 어느 "
        "글자를 활성화하는지로 시점을 좁힐 것"
    ),
}


def daewoon_progression_lines(profiles: list[DaewoonProgressionProfile]) -> list[str]:
    """[대운 발현 진행 신호] — 기본 그라데이션 prior를 뒤집는 예외 대운만 표기(서술 전용).

    전 대운이 default_gradient면 빈 목록(디렉티브의 기본 prior 문구로 충분 — 무언급).
    불변식: 점수·순위·시기·확신도 불변, 사건 생성 금지 — 헤더로 LLM에도 강제한다.
    """
    exceptional = [p for p in profiles if p.mode != "default_gradient"]
    if not exceptional:
        return []
    out = [
        "[대운 발현 진행 신호 — 서술 전용(점수·순위·시기·확신도 변경 금지). 기본 경향은 '계기 "
        "선인식 → 현실화 누적'이지만, 아래 대운은 엔진 판정 예외 모드가 그 순서보다 우선한다]",
    ]
    for p in exceptional:
        desc = _PROGRESSION_MODE_DESC.get(p.mode, "")
        out.append(
            f"{p.ganji} 대운({p.start_age}세–): {PROGRESSION_MODE_KO.get(p.mode, p.mode)}"
            + (f" — {desc}" if desc else "")
        )
    out.append(
        "서술 규칙: ①위 모드는 발현 '순서·양상'의 경향이지 사건·길흉 확정이 아님 ②'전반에는 "
        "천간 사건, 후반에는 지지 사건'처럼 연차로 나눠 단정하지 말 것 ③구체 발동 시점은 세운·"
        "월운 활성화가 결정한다고 안내할 것."
    )
    return out


# 미혼 배우자상(F-17 — docs/10 3-3, 2026-08-13 사용자 확정: 재미요소로 외모 추측 허용). 리포트와
# 채팅(상대 외모 지시 대상 턴, 2026-10-26)이 같은 문장을 쓴다. 실존 상대(궁합 RP-03)의 외모 추측
# 금지는 별개 정책.
SPOUSE_IMAGE_DIRECTIVE = (
    "[미혼 배우자상 — 재미요소] 원국 배우자궁(일지)·배우자성 글자의 물상을 근거로, 인연이 "
    "닿기 쉬운 배우자상의 외모 인상·체형 결·스타일·분위기와 성격·성향을 적극적으로 그려줄 것 "
    "— '…한 결/인상일 가능성'으로 쓰되 구체 수치(키 몇 cm 등)·확정 단정만 금지. 서두나 "
    "말미에 '겉모습은 재미로 보는 참고' 단서를 1회 넣을 것."
)
SPOUSE_MARRIED_DIRECTIVE = (
    "[배우자 서술 — 기혼] 프로필상 기혼이므로 새 배우자상 묘사 대신 배우자와의 관계 흐름·"
    "서로 돌볼 포인트 중심으로 서술할 것."
)
# 채팅 후속 턴 '외모는 어떨까?'가 직전 턴의 상대(만날 사람·배우자)를 가리킬 때 — 본인 인상 블록을
# 빼고 지시 대상을 고정한다(2026-10-26 실답: 같은 입력에서 상대 외모 창작 / 본인 외모 답 두 오답).
PARTNER_APPEARANCE_REFERENT_DIRECTIVE = (
    "[지시 대상 — 상대(필수)] 이 외모·인상 질문은 본인이 아니라 직전 대화의 '만날 사람·배우자상'에 "
    "대한 것이다. 첫 문장을 '만나게 될 상대는 …' 또는 '인연이 닿기 쉬운 배우자상은 …'으로 "
    "시작하고, "
    "답 전체에서 본인의 외모·인상·매력·스타일('당신의 매력', '○○ 일주의 특성상 겉으로는 …', "
    "'본인의 인상')을 한 문장도 서술하지 말 것. 일주 소개 문장·[외적 인상] 류 본인 매력 서술·"
    "[방위 활용](본인 매력 돋보이는 방향) 안내도 이 턴에는 쓰지 않는다. 근거는 [미혼 배우자상] "
    "지시 + 배우자궁(일지)·배우자성 글자의 물상 + '배우자 취향(이상형)' 줄만 쓰고, 본인 명식의 "
    "일주 물상은 '어떤 상대에게 끌리는가'의 근거로만 1회 인용한다."
)

_PILLAR_POSITION_KO: dict[str, str] = {
    "year": "연주", "month": "월주", "day": "일주", "hour": "시주",
}


def marriage_age_prior_lines(result: ManseV2Result) -> list[str]:
    """[혼기 경향 — static prior] MT6 배우자성 위치 기반 광역 혼기 경향(특정 시기 아님).

    활성 프로파일 aux(mt6_age_prior)가 켜졌을 때만 산출한다 — default 프로파일은 빈 목록(출력 불변).
    event trigger가 아니므로 특정 연·월을 말하지 않고, 실제 시점은 운이 결정함을 명시한다.

    Args:
        result: 만세 결과(pillars·gender).

    Returns:
        혼기 경향 1~2줄(미상·미산출·프로파일 off면 빈 목록).
    """
    if not active_marriage_aux().get("mt6_age_prior"):
        return []
    prior = analyze_marriage_age_prior(result)
    if prior.band == "unknown" or not prior.positions:
        return []
    band_ko = _MARRIAGE_AGE_BAND_KO.get(prior.band, prior.band)
    # 축 라벨은 한글 기둥명으로(2026-10-26 실답: year·month·hour 영문 노출 — LLM 입력 계약의
    # 한글 라벨 규칙과 어긋남).
    positions_ko = "·".join(_PILLAR_POSITION_KO.get(pos, pos) for pos in prior.positions)
    note = (
        f"[혼기 경향(static prior·특정 시기 아님)] 배우자성이 {positions_ko}에 "
        f"드러나 {band_ko}. 실제 결혼 시점은 운(대운·세운)이 결정하며, 넓은 경향으로만 참고."
    )
    lines = [note]
    if "spouse_palace_direct" in prior.structural_flags and prior.band != "spouse_palace_direct":
        lines.append(
            "  (일지=배우자궁에 배우자성 직접 — 결혼이 본인 현실·배우자궁 문제로 직접 들어오는 결)"
        )
    if prior.confidence == "low":
        lines.append("  ※ 성별 미상 — 약한 참고(혼기 보정 미사용)")
    return lines


# ── 외적 인상·매력 신호 표면화 (SSOT: doc/v2_2/EXTERNAL_IMPRESSION_SIGNAL.md) ──
# 노출은 intent allowlist·gender·band로 게이트한다. '이직운/건강운'에 매력 신호가 튀어나오지 않게
# 관계·총운·명식분석·외모 직접질문에서만 표면화한다. 미해당 시 완전 무언급(빈 목록).
_IMPRESSION_ALLOW_DOMAINS = frozenset({Domain.RELATIONSHIP, Domain.GENERAL})
_IMPRESSION_SUPPRESS_DOMAINS = frozenset(
    {Domain.CAREER, Domain.WEALTH, Domain.HEALTH, Domain.EDUCATION, Domain.RELOCATION}
)
# 사용자가 직접 외모·매력·인상을 물으면 suppress를 무시하고 노출한다.
_IMPRESSION_DIRECT_KEYWORDS = (
    "외모", "매력", "첫인상", "생김새", "인상이", "이성에게", "끌림", "끌리는", "호감형",
    "도화", "분위기 있", "예쁘", "잘생", "이쁘", "얼굴",
)


def is_appearance_question(question: str) -> bool:
    """외모·매력·인상·도화를 직접 묻는 질문인가 — 다른 모듈의 도화 관련 질문 판정용 공개 이름."""
    return _is_appearance_question(question)


def _is_appearance_question(question: str) -> bool:
    """질문이 외모·매력·인상을 직접 묻는가 — suppress 도메인에서도 노출 허용하는 예외 판정."""
    q = question or ""
    return any(kw in q for kw in _IMPRESSION_DIRECT_KEYWORDS)


_DOHWA_SLOT_KO = {"year": "연지", "month": "월지", "day": "일지", "hour": "시지"}

#: 도화 사용 규칙 — 데굴님 확정 정비 기준(2026-10-13)이라 사전 문구가 아니라 코드 정책이다.
_DOHWA_RULE_JIN = (
    "도화가 성립했다고 말할 근거는 진도화뿐이며, 기준 지지와 성립 자리를 함께 근거로 든다."
)
_DOHWA_RULE_WOLLDAM = "진도화의 시지 하위 유형이므로 별도의 추가 매력으로 세지 않는다."
_DOHWA_RULE_SAJEONG = (
    "子午卯酉 보유 표지일 뿐이다. 개성·자기주장 성향으로만 설명하고 도화 성립이나 이성적 매력의 "
    "직접 근거로 쓰지 않는다."
)
_DOHWA_RULE_NAKED = (
    "진도화와 별도 유형이다 — 진도화 매력과 합쳐 키우거나 점수처럼 더하지 말 것."
)
#: 나체도화 천충지충 동반 상태 → 어느 견해에서 성립하는지.
#: 일주 정의(甲子·丁卯·庚午·癸酉 — 2026-11-13 현대 한국 자료 기준) + 포스텔러 소개 견해(천충지충
#: 추가 요건) 결합(2026-10-13 데굴님 지시).
_NAKED_CLASH_KO = {
    "present": "천충지충 동반({where}) — 해당 일주만으로 성립한다는 견해와 천충지충을 추가 "
               "요건으로 보는 견해 모두에서 성립",
    "absent": "천충지충 미동반 — 해당 일주만으로 성립한다는 견해에 해당(천충지충을 요건으로 보는 "
              "견해에서는 미성립)",
    "undetermined": "천충지충 동반 여부 미확정(시주 미상 — 알려진 기둥에는 없음)",
}
_PILLAR_KO = {"year": "연주", "month": "월주", "day": "일주", "hour": "시주"}
_DOHWA_NONE_LINE = (
    "진도화 미확인 — 현재 분석 대상 원국에서 진도화가 확인되지 않음. 원국 진도화를 근거로 "
    "매력을 말하지 말되, 운에서 들어오는 도화나 이 블록이 판정하지 않는 다른 도화 유형까지 "
    "부정하지는 말 것."
)


def dohwa_structure_lines(
    profile: DohwaProfile | None, intent: IntentJson, question: str = "",
) -> tuple[list[str], list[str]]:
    """[도화 구조] — 진도화(자리·기준·십성군)·월담도화·사정지(가도화)를 보조 자료로 싣는다.

    정비 기준(2026-10-13 데굴님 확정): 글자 보유(사정지)와 도화 성립(진도화)을 구분하고 판정된
    사실만 풀이에 연결한다. 엔진 판정(유형·자리·기준·십성군)과 해석 문구(dohwa_text.json
    특징·핵심·발현)를 **기본으로 함께 싣는다** — 검수는 실제 사용 결과(풀이)를 보고 판단하므로
    reviewed 는 검토 상태 기록용일 뿐 노출 조건이 아니다(2026-10-13 데굴님 정정). 호출자는
    돌려받은 문구 키를 노출 로그로 남겨 실답 검수 경로를 만든다. 월담도화는 진도화의 시지 하위
    유형이라 별도 가산하지 않는다.

    노출 게이트(외적 인상 블록과 같은 결): 도화·매력·인상 직접 질문, 관계 도메인, 명식 분석 질문만.
    원국 판정만 다룬다(운 도화 판정은 기존 신살 경로 유지, 운의 십성 조합은 후속).

    Args:
        profile: analyze_dohwa 결과(명식 없으면 None).
        intent: 확정 intent.
        question: 원문 질문(직접 질문 예외 판정).

    Returns:
        (LLM 입력 줄 목록, 실제로 실린 해석 문구 키 목록). 미노출이면 ([], []).
    """
    if profile is None or not (
        profile.established or profile.sajeong_markers or profile.naked
    ):
        return [], []
    allow = (
        _is_appearance_question(question)
        or intent.domain is Domain.RELATIONSHIP
        or intent.query_type is QueryType.CHART_ANALYSIS
    )
    if not allow:
        return [], []
    from .dohwa import load_dohwa_texts

    texts = load_dohwa_texts()
    keys: list[str] = []
    lines = [
        "[도화 구조 — 원국 기준(운 미반영)·보조 자료. 결론의 근거로 쓰지 말고, 매력이 드러나는 "
        "방식을 덧붙이는 데만 쓸 것]"
    ]
    if profile.established:
        for e in profile.established:
            bases = "·".join(
                f"{_DOHWA_SLOT_KO[b.slot]} {b.branch} 기준({b.trine}국)" for b in e.bases
            )
            line = (
                f"진도화 성립: {_DOHWA_SLOT_KO[e.position]} {e.branch} [{bases}] — "
                f"{e.group_label}(본기 {e.ten_god})"
            )
            combo = texts[f"combo:{e.group.value}"]
            keys.append(f"combo:{e.group.value}")
            line += f" · 매력의 핵심: {combo['core']} · 발현 방식: {combo['manifestation']}"
            lines.append(line)
        lines.append(f"진도화 사용 규칙: {_DOHWA_RULE_JIN}")
    else:
        lines.append(_DOHWA_NONE_LINE)
    if profile.wolldam_status == "established":
        wd = texts["type:wolldam"]
        keys.append("type:wolldam")
        lines.append(f"월담도화: 성립(시지 진도화) — {wd['feature']}. {_DOHWA_RULE_WOLLDAM}")
    elif profile.wolldam_status == "undetermined":
        lines.append(
            "월담도화: 미확정(시주 미상) — 시지 도화 여부를 알 수 없으니 있다·없다로 말하지 말 것."
        )
    if profile.naked is not None:
        nk = texts["type:naked"]
        keys.append("type:naked")
        clash = _NAKED_CLASH_KO[profile.naked.clash_status].format(
            where="·".join(_PILLAR_KO[s] for s in profile.naked.clash_positions)
        )
        lines.append(
            f"나체도화: 성립({profile.naked.day_ganji} 일주 — 일지가 도화 글자) · {clash} · 성향: "
            f"{nk['feature']}. {_DOHWA_RULE_NAKED}"
        )
    if profile.sajeong_markers:
        sj = texts["type:sajeong"]
        where = "·".join(
            f"{_DOHWA_SLOT_KO[m.position]} {m.branch}" for m in profile.sajeong_markers
        )
        keys.append("type:sajeong")
        lines.append(f"가도화(사정지): {where} — {_DOHWA_RULE_SAJEONG} 성향: {sj['feature']}.")
    lines.append(
        "서술 규칙: 자리가 여럿이면 자리별로 구분해 말하고 같은 매력을 겹쳐 키우지 말 것. 제공된 "
        "판정·문구 범위를 넘어 매력의 크기나 이성 관계의 결과를 단정하지 말 것."
    )
    return lines, list(dict.fromkeys(keys))


def external_impression_lines(
    profile: ExternalImpressionProfile, intent: IntentJson, question: str = "",
) -> list[str]:
    """[외적 인상·분위기 구조] — 인상·표현매력·관계적 끌림 보조 신호(미모 단정 아님).

    노출 게이트: ①band(none이면 무언급, weak는 직접질문에만) ②intent allowlist(관계·총운·명식분석·
    외모 직접질문만, 커리어·재물·건강 등은 억제) ③성별 미상(confidence=low)이면 직접질문·strong일
    때만. 하드 가드(용모 우열·성적 매력·성별 고정 표현 금지)를 지시문에 명시하되, 재미 위주 정보라
    과잉 면책 없이 가벼운 톤으로 서술하도록 안내한다.

    Args:
        profile: analyze_external_impression 결과.
        intent: 확정 intent(도메인·질문유형).
        question: 원문 질문(외모 직접질문 예외 판정용).

    Returns:
        LLM 입력 지시문 목록. 노출 조건 미충족 시 빈 목록(완전 무언급).
    """
    if profile.band == "none":
        return []
    direct = _is_appearance_question(question)
    domain = intent.domain
    allow = (
        direct
        or domain in _IMPRESSION_ALLOW_DOMAINS
        or intent.query_type is QueryType.CHART_ANALYSIS
    )
    suppressed = domain in _IMPRESSION_SUPPRESS_DOMAINS and not direct

    if profile.band in ("notable", "strong"):
        if suppressed or not allow:
            return []
        if profile.confidence == "low" and not (direct or profile.band == "strong"):
            return []
    elif profile.band == "weak":
        if not direct:  # 약한 신호는 사용자가 직접 물을 때만, 매우 조심스럽게.
            return []
    else:
        return []

    scored = [s for s in profile.signals if s.tier != "note"]
    notes = [s for s in profile.signals if s.tier == "note"]
    lines = [
        "[외적 인상·분위기 구조 — 원국 구조(운 미반영). 외모를 '단정'하지 말고 첫인상·분위기·"
        "표현 매력·관계적 끌림의 방향으로만 서술하라. 용모의 우열이나 선정적·성별 고정 표현은 쓰지 "
        "말 것. 재미 위주의 가벼운 정보이니 과한 면책·경고 반복 없이 긍정적으로 녹여 풀되, 강도는 "
        "단정하지 말 것]",
    ]
    for s in scored:
        line = f"- {s.modern_ko}"
        if s.note:
            line += f" (참고: {s.note})"
        lines.append(line)
    for s in notes:
        lines.append(f"- (참고) {s.modern_ko}")
    return lines


# ── 문서·계약 주의점(2026-08-10 승인 P2) — 대중 콘텐츠형 자기점검을 엔진 판정으로 번역 ──
# 조건 성립 시에만 블록 생성(미성립=None → 기존 프롬프트 byte 불변). 서술 전용(inert) —
# 점수·후보·간지·판정에 영향 없음. 약세 임계 12%는 relation_target_ten_god_rules의
# weak_group_power_lt와 동일 기준(계층 간 정합), 과다 임계 30%는 십성군 세력 강 관례 재사용.
_RESOURCE_EXCESS_PCT = 30.0
_RESOURCE_WEAK_PCT = 12.0
# 일간 오행을 생(生)하는 오행 = 인성 오행(生我者印).
_RESOURCE_ELEMENT_OF: dict[str, str] = {"木": "水", "火": "木", "土": "火", "金": "土", "水": "金"}
_UNFAVORABLE_ROLES = frozenset({"기신", "구신"})


def document_caution_block(result: ManseV2Result) -> str | None:
    """문서·계약형 질문용 개인화 주의점 블록. 조건 미성립이면 None(무주입).

    스크립트형 대중 콘텐츠가 "네 사주가 인성 과다인지/뿌리가 있는지 스스로 봐라"로
    시청자에게 맡기는 두 자기점검을, 엔진이 이미 계산한 값(십성군 세력·용기신 역할)으로
    확정해 주입한다 — ①인성 과다(+기신/구신이면 강조)=계약이 나를 묶는 문서가 될 수 있음
    ②인성 약세=성사보다 동요·지연 배경. 원시 퍼센트·내부 코드는 본문에 노출하지 않는다
    (모듈 누출 계약). 마무리 계약 준수 — 위치 고정('말미에' 류) 없이 본문에 녹여 쓰게 한다.

    Args:
        result: 만세 결과(force_analysis·pillars·yongsin_analysis 사용, 전부 optional 안전).

    Returns:
        주의점 블록 문자열, 또는 조건 미성립 시 None.
    """
    fa = result.force_analysis
    if fa is None:
        return None
    resource_pct = float(fa.ten_gods.groups.get("resource", 0.0))

    unfavorable = False
    if result.pillars is not None and result.pillars.day.stem:
        from saju_shared_types.constants import STEM_ELEMENT, Stem

        from .event_scoring import favorability_map

        try:
            day_el = str(STEM_ELEMENT[Stem(result.pillars.day.stem)])
        except (KeyError, ValueError):
            day_el = ""
        resource_el = _RESOURCE_ELEMENT_OF.get(day_el, "")
        role = favorability_map(result).get(resource_el, "")
        unfavorable = role in _UNFAVORABLE_ROLES

    lines: list[str] = []
    if resource_pct >= _RESOURCE_EXCESS_PCT:
        line = (
            "- 이 명식은 문서·자격·후견의 기운(인성)이 두텁게 자리한 구조다. 새 계약·문서가 "
            "기회이면서 동시에 나를 묶는 의무가 될 수 있으니, 도장을 찍기 전 조항·기간·해지 "
            "조건을 점검하는 태도를 함께 권하라."
        )
        if unfavorable:
            line += (
                " 특히 이 기운은 이 명식에서 부담으로 작동하기 쉬운 축이라, 계약의 실속"
                "(비용·의무·구속 기간)을 따져보도록 안내하라."
            )
        lines.append(line)
    elif resource_pct < _RESOURCE_WEAK_PCT:
        lines.append(
            "- 이 명식은 문서·자격·후견의 기운(인성)이 얇게 자리한 구조다. 문서·계약 신호가 "
            "와도 단번의 성사보다 흔들림·지연을 거치기 쉬우니, 확정 전에 보완 장치(재검토 "
            "시간·믿을 만한 검토자)를 두는 태도를 권하라."
        )
    if not lines:
        return None
    return (
        "[문서·계약 주의점 — 엔진 판정]\n"
        + "\n".join(lines)
        + "\n서술 지침: 이 주의점은 별도 경고 섹션이나 고정 마무리 문구로 만들지 말고, "
        "계약·문서를 다루는 대목의 본문 흐름에 자연스럽게 한 번만 녹여 서술하라."
    )


# 문서운 물상 어휘(2026-08-10 P4) — 서술 전용. 물상·서사 풍부화 정책(풀이 품질 정책)의
# 문서 도메인 적용. 은유는 장식이며 근거가 아니다 — 신호 없는 대목에서 은유로 사건을
# 만들어내는 것을 지시문 자체가 차단한다. 감수 대상(어휘 추가·삭제는 감수에서).
DOCUMENT_IMAGERY_DIRECTIVE = (
    "[문서운 물상 어휘 — 서술 전용]\n"
    "계약·문서·자격 신호를 서술할 때 추상어로 끝내지 말고 물상 은유를 한두 번 활용하라 — "
    "'도장을 쥐는 흐름', '멈춰 있던 문서가 움직이기 시작한다', '기존 판을 갈아끼우는 교체' 등. "
    "은유는 엔진 신호가 있는 대목에서만 쓰고, 은유를 근거 삼아 데이터에 없는 사건·시기를 "
    "만들어내지 말 것(성사·당첨 단정 금지 규칙은 그대로 적용)."
)

_FAVORABLE_ROLES = frozenset({"용신", "희신"})


def document_contrast_block(result: ManseV2Result) -> str | None:
    """문서·계약형 질문용 대비(contrast) 블록 — 인성이 이롭게 작동하는 명식 한정(P3).

    주의점(document_caution_block)의 보완 서사다: 같은 계약·문서 신호가 명식에 따라
    '묶는 의무'가 되기도 '기회·결실'이 되기도 한다는 대비를, 이 명식의 계산된 역할
    (인성 오행=용신/희신)과 알맞은 세력(과다·약세 아님)을 근거로 한 문장 짚게 한다.
    주의점 조건(과다/약세)이 성립하면 None — 두 블록은 상호 배타(중복 서술 방지).
    서술 전용(inert), 원시 퍼센트·내부 코드 미노출, 위치 고정 문구 없음.

    Args:
        result: 만세 결과(force_analysis·pillars·yongsin_analysis 사용, optional 안전).

    Returns:
        대비 블록 문자열, 또는 조건 미성립 시 None.
    """
    fa = result.force_analysis
    if fa is None or result.pillars is None or not result.pillars.day.stem:
        return None
    resource_pct = float(fa.ten_gods.groups.get("resource", 0.0))
    if not (_RESOURCE_WEAK_PCT <= resource_pct < _RESOURCE_EXCESS_PCT):
        return None

    from saju_shared_types.constants import STEM_ELEMENT, Stem

    from .event_scoring import favorability_map

    try:
        day_el = str(STEM_ELEMENT[Stem(result.pillars.day.stem)])
    except (KeyError, ValueError):
        return None
    role = favorability_map(result).get(_RESOURCE_ELEMENT_OF.get(day_el, ""), "")
    if role not in _FAVORABLE_ROLES:
        return None
    return (
        "[문서·계약 대비 관점 — 엔진 판정]\n"
        "- 이 명식은 문서·자격·후견의 기운(인성)이 이롭게 작동하는 축이며 세력도 알맞게 "
        "자리한다. 같은 계약·문서 신호가 어떤 명식에서는 나를 묶는 의무가 되기 쉽지만, 이 "
        "명식에서는 기회·결실 쪽으로 발현되기 쉽다 — 계약을 다룰 때 이 대비를 근거와 함께 "
        "한 문장으로 짚어 주라(당첨·성사 단정은 금지, 발현되기 쉬운 방향으로만).\n"
        "서술 지침: 별도 섹션·고정 마무리 문구로 만들지 말고 관련 대목의 본문 흐름에 "
        "자연스럽게 한 번만 녹여 서술하라."
    )
