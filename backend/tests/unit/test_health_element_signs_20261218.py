"""오행 상태별 몸의 신호 층 회귀 고정 (2026-12-18 데굴님 승인 — 오행별 몸의 신호 강의 대조).

대조 문서: doc/v2_2/EXTERNAL_TEXT_GAP_HEALTH_ELEMENT_SIGNS.md. 장부 대응표(데굴님 제공)·몸의 신호
사전(스키마·lint)·블록 줄(과다·부족·돌봄·운에서의 자극)·질문 표지와 파서 영역(정·반례)·병명 정책
문구·도라지 金 이동·채팅과 리포트 배선·플래그 OFF 동작을 함께 고정한다.

픽스처는 모두 가상 생년월일이다. 조건이 성립하는 날짜는 2026-12-18 기준으로 날짜 격자를 훑어
잡았다.
"""

from __future__ import annotations

import json
from datetime import date, time
from pathlib import Path
from types import SimpleNamespace

import pytest

from saju_api.services import chat_service, report_service
from saju_api.services.manse_service import calculate
from saju_engines import health_element_signs as hs
from saju_engines import period_v2_config
from saju_engines.dictionaries import HealthElementSignsFile, _lint_health_element_signs
from saju_engines.event_scoring import favorability_map
from saju_engines.health_vulnerability import analyze_health_vulnerability
from saju_engines.query_parser import parse_message
from saju_engines.structural_context import health_lines
from saju_engines.yongsin_food import food_element_of
from saju_shared_types.birth_input import BirthInput
from saju_shared_types.intent import Domain
from saju_shared_types.manse_result import ManseV2Result

_DICTS = Path(__file__).resolve().parents[2] / "dictionaries"
_TODAY = date(2026, 12, 18)

#: 가상 명식 — (생년월일, 성별): 엔진 판정(2026-12-18 기준).
_LACK_METAL = ("1980-01-05", "female")  # 부족 金(용신), 대운 辛巳·세운 丙午·丁未의 火가 金을 누름
_WATER_EXCESS = ("1981-01-03", "male")  # 과다 水 · 부족 木(희신)
_EARTH_EXCESS = ("1981-01-20", "male")  # 과다 土 · 부족 木·水
_LACK_UNFAVORABLE = ("1981-05-19", "male")  # 과다 金 · 부족 木(구신)·土(용신)
_BALANCED = ("1981-06-05", "male")  # 과다·부족 없음
_NO_STIMULUS = ("1981-12-26", "male")  # 부족 土, 대운·3년 세운에 자극 없음


def _birth(d: str, g: str) -> BirthInput:
    return BirthInput(
        birth_date=date.fromisoformat(d), birth_time=time(10, 30),
        birth_place_name="서울특별시", gender=g,
    )


def _result(case: tuple[str, str]) -> ManseV2Result:
    birth = _birth(*case).model_copy(update={"reference_date": _TODAY})
    return calculate(birth)


def _block(case: tuple[str, str]) -> list[str]:
    result = _result(case)
    return hs.element_sign_lines(result, _TODAY, favorability_map(result))


# ── ① 사전 ──────────────────────────────────────────────────────────────────

def test_organ_table_follows_provided_mapping() -> None:
    """장부 대응표는 데굴님 제공 표 — 장부(organs)와 세부 신체 대응(body)을 나눠 싣는다."""
    items = json.loads((_DICTS / "health_element_organs.json").read_text("utf-8"))["items"]
    assert items["木"]["organs"] == ["간", "담(쓸개)"]
    assert items["火"]["organs"] == ["심장", "소장"]
    assert items["土"]["organs"] == ["비장", "위장"]
    assert items["金"]["organs"] == ["폐", "대장"]
    assert items["水"]["organs"] == ["신장", "방광"]
    assert "눈·시력" in items["木"]["body"] and "힘줄" in items["木"]["body"]
    assert "눈" not in "".join(items["火"]["body"]) and "혀" in items["火"]["body"]
    assert "입·입술" in items["土"]["body"]
    assert {"코", "피부", "모발"} <= set(items["金"]["body"])
    assert {"귀", "뼈·골수", "치아"} <= set(items["水"]["body"])
    # 취약 장기 줄이 쓰는 계열 라벨은 그대로다.
    assert [items[el]["category"] for el in "木火土金水"] == [
        "간·담 계열", "심·혈관 계열", "소화기 계열", "호흡기·대장 계열", "신장·비뇨 계열",
    ]


def test_dictionary_schema_and_lint() -> None:
    raw = json.loads(
        (_DICTS / "interpretations" / "health_element_signs_text.json").read_text("utf-8")
    )
    parsed = HealthElementSignsFile.model_validate(raw)
    assert len(parsed.items) == 15
    assert _lint_health_element_signs(parsed) == []
    by_id = {it.id: it for it in parsed.items}
    # 증상·병명 낱말은 가능성형 문장 안에 실린다(2026-12-18 결정 d).
    assert "불면" in by_id["fire_excess"].text and "수 있" in by_id["fire_excess"].text
    assert "비염" in by_id["metal_lack"].text and "이명" in by_id["water_lack"].text
    assert "도라지" in by_id["metal_care"].foods
    # 과다일 때도 쓰는 습관은 강의가 '조화·균형'으로 말한 木·火·土만.
    assert [k for k, it in by_id.items() if it.ease] == ["wood_care", "fire_care", "earth_care"]


@pytest.mark.parametrize(
    ("index", "change", "needle"),
    [
        (0, {"text": "간·담에 열이 쌓이기 쉽다. 반드시 간염에 걸린다."}, "금지 어휘"),
        (0, {"text": "간·담 계열이 약한 명식이며 관리가 필요한 구조다."}, "가능성"),
        (0, {"foods": ["부추"]}, "음식·습관을 두지"),
        (0, {"id": "fire_excess"}, "맞지 않음"),
        (2, {"text": "밤에 잠이 잘 오지 않을 수 있다. 수명이 짧다."}, "금지 어휘"),
    ],
)
def test_lint_rejects_bad_items(index: int, change: dict[str, object], needle: str) -> None:
    raw = json.loads(
        (_DICTS / "interpretations" / "health_element_signs_text.json").read_text("utf-8")
    )
    raw["items"][index].update(change)
    errors = _lint_health_element_signs(HealthElementSignsFile.model_validate(raw))
    assert any(needle in e for e in errors), errors


def test_doraji_moved_to_metal() -> None:
    """도라지(길경)는 金·폐 — 음식 사전에서 火가 아니라 金으로 읽힌다."""
    assert food_element_of("도라지") == "金"
    rules = json.loads((_DICTS / "calendar" / "food_rules.json").read_text("utf-8"))
    by_el = {it["element"]: it["foods"] for it in rules["items"]}
    assert "도라지" in by_el["金"] and "도라지" not in by_el["火"]


# ── ② 블록 줄 ────────────────────────────────────────────────────────────────

def test_lack_block_three_parts_and_care_with_role() -> None:
    lines = _block(_LACK_METAL)
    assert lines[0].startswith("[오행 상태와 몸의 신호 — 엔진 오행 세력 판정(부족 金)")
    assert "셋을 나눠 말할 것" in lines[1] and "나쁘다고 판정하지 말 것" in lines[1]
    assert hs.DISEASE_NAME_POLICY in lines[1]
    sign = next(ln for ln in lines if ln.startswith("- 金 부족(세력 "))
    assert "장부 대응: 폐·대장 / 호흡기·코·피부·모발·배변" in sign and "비염" in sign
    care = lines[lines.index(sign) + 1]
    assert care.startswith("  · 돌봄(金 = 이 명식의 용신): 음식 배·무·도라지·생강청·생강차")
    stim = lines[-1]
    assert stim.startswith("- 운에서의 자극(지금 대운·2026~2028년 세운의 오행): 지금 대운 辛巳")
    assert "2026년 세운 丙午(火 유입 — 부족 오행 金 쪽을 누름)" in stim
    assert "2027년 세운 丁未" in stim and "2028년" not in stim.split("세운의 오행): ")[1]
    assert "거듭 드는 구간" in stim and "확정하지 말 것" in stim


def test_excess_block_has_ease_habit_but_no_food() -> None:
    lines = _block(_EARTH_EXCESS)
    assert "과다 土, 부족 木·水" in lines[0]
    excess = next(ln for ln in lines if ln.startswith("- 土 과다(세력 "))
    assert "장부 대응: 비장·위장" in excess and "부종" in excess
    ease = lines[lines.index(excess) + 1]
    assert ease.startswith("  · 풀어 주는 습관: 너무 달고 찬 음식을 줄이고")
    assert "단호박죽" not in ease  # 과다 오행의 음식은 권하지 않는다
    assert "土 유입 — 과다 오행이 더 들어옴" in lines[-1]
    # 水 과다는 풀어 주는 습관 줄이 없다(강의가 보충으로만 말한 오행).
    water = _block(_WATER_EXCESS)
    idx = next(i for i, ln in enumerate(water) if ln.startswith("- 水 과다(세력 "))
    assert not water[idx + 1].startswith("  · 풀어 주는 습관")


def test_unfavorable_lack_element_care_is_toned_down() -> None:
    """부족 오행이 기신·구신이면 돌봄 줄에 '운 보완 대상 아님'을 붙인다(음식 기준은 용신)."""
    lines = _block(_LACK_UNFAVORABLE)
    wood = next(ln for ln in lines if ln.startswith("  · 돌봄(木 = 이 명식의 구신"))
    assert "운 보완의 대상은 아니므로" in wood and "많이 먹으라고 권하지 말 것" in wood
    earth = next(ln for ln in lines if ln.startswith("  · 돌봄(土 = 이 명식의 용신)"))
    assert "운 보완의 대상" not in earth


def test_balanced_chart_and_no_stimulus_are_stated() -> None:
    balanced = _block(_BALANCED)
    assert "과다·부족 판정 없음" in balanced[0]
    assert balanced[-1].startswith("- 오행 상태: 과다·부족으로 판정된 오행이 없다")
    assert not any("운에서의 자극" in ln for ln in balanced[2:])
    quiet = _block(_NO_STIMULUS)
    assert quiet[-1].startswith("- 운에서의 자극: 지금 대운과 2026~2028년 세운에는")
    assert "지어내지 말 것" in quiet[-1]


def test_roles_missing_and_no_force_analysis_do_not_block() -> None:
    result = _result(_LACK_METAL)
    lines = hs.element_sign_lines(result, _TODAY, None)
    assert any(ln.startswith("  · 돌봄(金의 역할 미확정)") for ln in lines)
    bare = result.model_copy(update={"force_analysis": None})
    assert hs.element_sign_lines(bare, _TODAY, None) == []


def test_block_carries_no_life_death_or_assertive_words() -> None:
    for case in (_LACK_METAL, _WATER_EXCESS, _EARTH_EXCESS, _LACK_UNFAVORABLE, _BALANCED):
        body = "\n".join(_block(case)).replace(hs.DISEASE_NAME_POLICY, "")
        for banned in ("사망", "죽음", "수명", "반드시", "틀림없이", "걸린다"):
            assert banned not in body, (case, banned)


# ── ③ 병명 정책 ──────────────────────────────────────────────────────────────

def test_health_block_header_allows_disease_names_in_possibility_form() -> None:
    result = _result(_LACK_METAL)
    head = health_lines(result, analyze_health_vulnerability(result), _TODAY.year)[0]
    assert "가능성형으로 말할 수" in head and "걸린다·생긴다 확정 금지" in head
    assert "발병·수명·사망은 절대 단정 금지" in head
    assert "질병명·수명·사망" not in head


# ── ④ 질문 표지·파서 ─────────────────────────────────────────────────────────

@pytest.mark.parametrize(
    "question",
    [
        "검진은 이상 없다는데 계속 피곤하고 아파요. 사주로 보면 왜 그런가요?",
        "요즘 잠을 못 자고 불안한데 사주 때문인가요?",
        "허리가 자꾸 아픈데 사주에 나오나요?",
        "환절기마다 비염이 심한데 사주랑 관련 있나요?",
        "소화가 잘 안 되는데 왜 그럴까요?",
        "손발이 찬데 사주 때문인가요?",
    ],
)
def test_symptom_questions_route_to_health(question: str) -> None:
    assert hs.health_symptom_position(question) >= 0
    parsed = parse_message(question, today=_TODAY)
    assert parsed.intents[0].domain is Domain.HEALTH


@pytest.mark.parametrize(
    ("question", "domain"),
    [
        ("요즘 너무 피곤한데 이직해도 될까요?", Domain.CAREER),
        ("걱정돼서 잠을 못 자요. 시험 붙을까요?", Domain.EDUCATION),
        ("남편 때문에 잠을 못 자요. 이혼해야 할까요?", Domain.RELATIONSHIP),
        ("회사 일로 머리가 아파요. 언제 풀릴까요?", Domain.CAREER),
    ],
)
def test_symptom_as_background_keeps_the_asked_domain(question: str, domain: Domain) -> None:
    """증상이 사정 설명이고 질문은 다른 영역이면 그 영역을 지킨다."""
    parsed = parse_message(question, today=_TODAY)
    assert parsed.intents[0].domain is domain


@pytest.mark.parametrize(
    "question",
    [
        "회사 일로 머리가 아파요", "마음이 아파요", "남이 잘되면 배가 아파요",
        "눈이 높아서 연애를 못 해요",
    ],
)
def test_figurative_pain_is_not_a_symptom(question: str) -> None:
    assert hs.health_symptom_position(question) == -1


def test_unexplained_symptom_marker() -> None:
    assert hs.is_unexplained_symptom_question("검진 받으면 이상이 없다는데 어깨는 맨날 뻐근해요")
    assert hs.is_unexplained_symptom_question("병원에서는 문제 없다는데 계속 아파요")
    assert not hs.is_unexplained_symptom_question("건강 검진을 언제 받으면 좋을까요?")
    assert not hs.is_unexplained_symptom_question("허리가 자꾸 아픈데 사주에 나오나요?")


# ── ⑤ 채팅·리포트 배선 ───────────────────────────────────────────────────────

def _preview(question: str) -> str:
    r = chat_service.chat(_birth(*_LACK_METAL), question, today=_TODAY, dry_run=True)
    return r.prompt_preview or ""


def test_chat_health_question_carries_block_and_directive() -> None:
    body = _preview("검진은 이상 없다는데 계속 피곤하고 아파요. 사주로 보면 왜 그런가요?")
    assert "[오행 상태와 몸의 신호 — 엔진 오행 세력 판정(부족 金)" in body
    assert "[검진은 이상 없는데 불편한 질문]" in body
    plain = _preview("건강운이 궁금해요. 몸 어디를 조심해야 하나요?")
    assert "[오행 상태와 몸의 신호" in plain
    assert "[검진은 이상 없는데 불편한 질문]" not in plain


def test_chat_non_health_question_has_no_block() -> None:
    body = _preview("올해 이직해도 될까요?")
    assert "[오행 상태와 몸의 신호" not in body


def test_chat_flag_off_drops_block_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(period_v2_config, "HEALTH_ELEMENT_SIGNS_ENABLED", False)
    body = _preview("검진은 이상 없다는데 계속 피곤하고 아파요. 사주로 보면 왜 그런가요?")
    assert "[오행 상태와 몸의 신호" not in body
    assert "[검진은 이상 없는데 불편한 질문]" not in body
    assert "[원국 건강 취약 구조" in body


def test_report_health_block_appends_signs(monkeypatch: pytest.MonkeyPatch) -> None:
    result = _result(_LACK_METAL)
    data = SimpleNamespace(
        result=result, today=_TODAY, fav_map=favorability_map(result),
        health_vulnerability=analyze_health_vulnerability(result, favorability_map(result)),
    )
    lines = report_service._ReportData.health_vulnerability_block(data)
    assert lines[0].startswith("[원국 건강 취약 구조")
    assert any(ln.startswith("[오행 상태와 몸의 신호") for ln in lines)
    assert any(ln.startswith("  · 돌봄(金 = 이 명식의 용신)") for ln in lines)
    monkeypatch.setattr(period_v2_config, "HEALTH_ELEMENT_SIGNS_ENABLED", False)
    off = report_service._ReportData.health_vulnerability_block(data)
    assert not any("오행 상태와 몸의 신호" in ln for ln in off)
    assert off == health_lines(result, data.health_vulnerability, _TODAY.year)
