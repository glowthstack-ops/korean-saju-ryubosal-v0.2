"""횡재 조건 대조(2026-12-20) — 원국이 갖춘 조건의 판정 결과(서술 전용).

엔진 `saju_engines.windfall_condition` 이 채운다. 사건 점수·택일·후보 선별에 쓰지 않는다.
규격: doc/v2_2/EXTERNAL_TEXT_GAP_LOTTO_LECTURE.md.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

WindfallBody = Literal["strong", "weak", "neutral"]
WindfallRoleClass = Literal["good", "bad", "neutral"]
#: 달 등급 — 추천 / 무난 / 주의 / 표시 없음.
WindfallMonthGrade = Literal["recommended", "fair", "caution", "plain"]
#: 월운에서 인성·비겁이 든 자리.
WindfallSupport = Literal["both", "stem", "branch", "none"]


class WindfallConditionNatal(BaseModel):
    """원국의 횡재 조건 갖춤 — 일간의 감당·편재·편인·원국 안의 재성 충·형.

    자리 표기는 '시간 壬'·'연지 亥'·'연지 子 지장간 壬' 꼴의 한글 병기 문자열이다.
    """

    band: str  # 신강약 7단계 밴드(엔진 값 그대로)
    body: WindfallBody  # 횡재 관점 일간 쪽(`windfall_lens.body_side`)
    wealth_element: str  # 재성 오행(한자)
    wealth_tag: str  # '水(재성·용신)' 꼴 표기
    wealth_role_class: WindfallRoleClass  # 재성 오행의 역할 — 용·희신 / 기·구신 / 그 밖
    pyeonjae_surface: list[str] = Field(default_factory=list)  # 편재 — 천간·지지 본기
    pyeonjae_hidden: list[str] = Field(default_factory=list)  # 편재 — 지장간(본기 제외)
    jeongjae_seats: list[str] = Field(default_factory=list)  # 정재 — 천간·지지 본기·지장간
    pyeonin_surface: list[str] = Field(default_factory=list)  # 편인 — 천간·지지 본기
    pyeonin_hidden: list[str] = Field(default_factory=list)  # 편인 — 지장간(본기 제외)
    jeongin_seats: list[str] = Field(default_factory=list)  # 정인 — 천간·지지 본기·지장간
    natal_conflicts: list[str] = Field(default_factory=list)  # 원국 안의 재성 충·형('A × B 충')
    natal_earth_clash: bool = False  # 재성이 土인 명식의 辰戌·丑未 충(창고 충과 같은 쌍)

    @property
    def has_pyeonjae(self) -> bool:
        """원국 어딘가(지장간 포함)에 편재가 있는가."""
        return bool(self.pyeonjae_surface or self.pyeonjae_hidden)

    @property
    def has_pyeonin(self) -> bool:
        """원국 어딘가(지장간 포함)에 편인이 있는가."""
        return bool(self.pyeonin_surface or self.pyeonin_hidden)


class WindfallMonthLine(BaseModel):
    """달별 대조 한 줄 — 월운 간지의 십성·천간 역할과 엔진이 매긴 달 등급(서술 전용).

    등급 규칙은 `saju_engines.windfall_condition.windfall_condition_months` 에 있다. 사건 점수·
    월별 요약의 순위와 무관하다.
    """

    label: str  # 'YYYY-MM'
    ganji: str  # 월운 간지
    stem_god: str  # 월운 천간 십성
    branch_god: str  # 월운 지지(본기) 십성
    stem_role: str = ""  # 월운 천간 오행의 역할(용신·희신·한신·기신·구신, 모르면 빈 값)
    grade: WindfallMonthGrade
    support: WindfallSupport = "none"  # 인성·비겁이 든 자리
    notes: list[str] = Field(default_factory=list)  # 그 달의 이유(유입·받침·주의)
