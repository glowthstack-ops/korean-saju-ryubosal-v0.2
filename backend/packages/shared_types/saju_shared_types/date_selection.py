"""택일(Date Selection) schemas (v2.2 Phase 7, docs/02 E10).

택일 = 날짜 후보 **랭킹** 문제 — 상위 흐름(대운/세운)이 허용하는 기간 안에서 실행일을
최적화한다. "좋은 날"이 아니라 **가능한 날 중 가장 좋은 날**(Reality Constraint).
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from .events import EventKey


class DateScores(BaseModel):
    """5단계 부분점수 + 최종 (docs/02 E10 DateCandidate.scores)."""

    macro_flow: int = Field(ge=0, le=100)
    month_fit: int = Field(ge=0, le=100)
    day_execution: int = Field(ge=0, le=100)
    calendar_rule: int = Field(ge=0, le=100)
    reality_fit: int = Field(ge=0, le=100)
    final: int = Field(ge=0, le=100)


class HourFit(BaseModel):
    """시진(時辰) 적합도 1칸 (T7.7 — docs/08 C17 '로또 사러 가기 좋은 시간대')."""

    branch: str  # 子~亥
    time_range: str  # '23:00~01:00'
    fit: float = Field(ge=0.0, le=1.0)
    note: str = ""


class DirectionFit(BaseModel):
    """방위(方位) 적합도 1칸 (Phase 3 — docs/08 D2-5 '어느 방향으로 가서 사야').

    정오행 방위(木동·火남·土중앙·金서·水북) 기준의 **참고용** 방향이다. 횡재(로또)에서는
    재성/식상(생재)/용신 방위를 우선한다. 당첨을 보장하지 않으며 번호 생성은 거부한다.
    용·희신 오행이 그 시점 운의 천간·지지에 겹쳐 들어와 있으면 그 방위는 한신 수준으로 낮추고
    note 에 '이미 채워짐(세운 丙午)' 표지를 붙인다(2026-12-10 방위 시점 보정).
    """

    direction: str  # 동/서/남/북/중앙
    element: str  # 그 방위의 오행
    fit: float = Field(ge=0.0, le=1.0)
    note: str = ""


class DateCandidate(BaseModel):
    """택일 후보 1건 (docs/02 E10)."""

    date: str
    purpose: EventKey
    ganji: str = ""
    scores: DateScores
    risk_score: int = Field(ge=0, le=100, default=0)
    reasons: list[str] = Field(default_factory=list)
    cautions: list[str] = Field(default_factory=list)
    recommendation: str = "acceptable"  # recommended | acceptable | avoid
    is_holiday: bool = False
    is_weekend: bool = False
    son_eomneun_nal: bool = False
    # 민속 흉방 근거 줄(docs/19 §5-3) — 이사·개업·혼례 목적에서 그날 손방 + 그해 연간 흉방
    # (추가 정보, 점수·등급 불변). 그 외 목적은 None.
    folk_direction_note: str | None = None
    # 그날 방위 줄(2026-12-10 방위 시점 보정) — 횡재 목적에서 그날 운(세운·월운·일운)에 겹쳐 든
    # 용·희신 오행이 기간 공통 방위와 다를 때만 싣는다(점수·등급 불변). 같으면 None.
    direction_note: str | None = None
    hour_fits: list[HourFit] = Field(default_factory=list)  # 시진 요청 시에만
    # 그날 판정 근거(2026-11-16) — 표 사유를 엔진 값으로 싣기 위한 사실 필드(점수 불변).
    # 실답: 재물 신호가 0건인 날에도 '재물 신호 기반'이라고만 실려 LLM이 십성으로 이유를 지었다.
    stem_ten_god: str = ""  # 일진 천간 십성
    branch_ten_god: str = ""  # 일진 지지(본기) 십성
    stem_role: str = ""  # 일진 천간 오행의 역할(용신/희신/한신/기신/구신)
    # 목적 도메인 신호의 방향 — positive(유리) | negative(불리) | none(신호 0건).
    day_signal: str = "none"
    signal_relations: list[str] = Field(default_factory=list)  # 신호를 만든 관계('巳申 파')
    risk_relations: list[str] = Field(default_factory=list)  # 위험도에 든 관계('丙庚 충')
    lens_notes: list[str] = Field(default_factory=list)  # 횡재 관점 라벨(횡재 목적 전용)


class DateSelectionResult(BaseModel):
    """택일 결과 — 랭킹 + 회피일."""

    purpose: EventKey
    candidates: list[DateCandidate] = Field(default_factory=list)
    avoid_dates: list[dict] = Field(default_factory=list)  # {'date','reason'}
    cautions: list[str] = Field(default_factory=list)  # 목적 공통 경고(변동성 등)
    directions: list[DirectionFit] = Field(default_factory=list)  # 방위 적합도(요청·재물 목적 시)
    # 방위 시점 보정 근거 줄(2026-12-10) — 용·희신 오행이 운의 천간·지지에 겹쳐 든 층과 지금
    # 먼저 볼 방위. 겹쳐 든 층이 없으면 빈 목록(종전 방위 그대로).
    direction_notes: list[str] = Field(default_factory=list)
