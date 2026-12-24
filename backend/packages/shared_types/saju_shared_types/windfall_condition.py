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
    # 12신살 관점의 달 표지(2026-12-24) — 천살 대운 안의 망신 달. 등급·순서와 무관한 표지다.
    sinsal_mark: bool = False


#: 12신살 관점 — 질문이 다루는 해가 천살 대운 안인가('in'), 그 대운이 앞으로 오는가('ahead').
WindfallSinsalState = Literal["in", "ahead"]


class WindfallSinsalView(BaseModel):
    """12신살 관점의 로또 풀이 판정(일지 삼합 기준, 서술 전용 — 2026-12-24 데굴님 제공 풀이).

    풀이: 천살에 해당하는 대운에, 반안살 방향에서 꾸준히 사면, 망신살에 해당하는 달에 당첨
    가능성이 높다. 엔진 `saju_engines.windfall_sinsal` 이 채운다. 사건 점수·달 등급·택일·후보
    선별에 쓰지 않는다. 규격: doc/v2_2/WINDFALL_SIGNAL_REVIEW.md §12.
    """

    day_branch: str  # 기준 일지(한자)
    trine: str  # 일지가 속한 삼합국('亥卯未')
    daewoon_branch: str  # 천살에 해당하는 지지 — 대운 지지와 맞춘다
    direction_branch: str  # 반안살에 해당하는 지지 — 구입 방향
    direction_ko: str  # 그 지지의 방위 이름('동남동')
    month_branch: str  # 망신살에 해당하는 지지 — 월운 지지와 맞춘다
    month_no: int = Field(ge=1, le=12)  # 그 월운이 시작하는 양력 달(寅 = 2)
    state: WindfallSinsalState
    daewoon_ganji: str  # 천살 대운의 간지
    daewoon_span: str  # '2035–2045년'
    daewoon_start_age: int
    # 질문 기간의 망신 달 라벨('YYYY-MM') — 천살 대운인 해의 달만. 달을 묻지 않았으면 빈 목록.
    months: list[str] = Field(default_factory=list)
    months_asked: bool = False  # 달별 대조를 요청한 질문인가(월운 간지를 받았는가)
