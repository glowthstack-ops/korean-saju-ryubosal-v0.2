"""사용자 프로필 & 페르소나 schemas (v2.2 Phase 8.5, docs/11 — 전체 규격).

docs/11의 필드·enum·분류는 예시가 아니라 전체 규격 — 임의 추가·삭제·재해석 금지.
원칙: 2단계 미입력은 어떤 기능도 차단하지 않는다(정밀도만 차이, 4장 영향표).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Direction8 = Literal["N", "NE", "E", "SE", "S", "SW", "W", "NW"]


class BirthPlace(BaseModel):
    """출생지 — 진태양시(경도) 보정 입력. 좌표 변환은 시스템이 수행."""

    country: str = "KR"
    city: str
    longitude: float | None = None


class MultipleBirth(BaseModel):
    """쌍둥이/다태아 (docs/11 2-2). 미입력 = 해당 없음."""

    total: int = Field(ge=2)
    order: int = Field(ge=1)

    @model_validator(mode="after")
    def _order_in_range(self) -> MultipleBirth:
        if self.order > self.total:
            raise ValueError("order는 1~total 범위")
        return self


class BasicProfile(BaseModel):
    """1단계 — 사주 계산 필수(미완료 시 서비스 진입 불가)."""

    birth_date: str  # 'YYYY-MM-DD'
    calendar_type: Literal["solar", "lunar"] = "solar"
    is_leap_month: bool = False
    birth_time: str | None = None  # 'HH:mm', null = 시간 모름
    birth_time_unknown: bool = False
    birth_time_approx: Literal["새벽", "아침", "낮", "저녁", "밤"] | None = None
    birth_place: BirthPlace
    gender: Literal["M", "F"]
    multiple_birth: MultipleBirth | None = None
    display_name: str = Field(min_length=2, max_length=10)


# 직업 상태(docs/11 3-0, 2026-11-30) — 닫힌 8종. 값은 user_profile_event_gate 의
# occupation_status 와 같은 문자열이다(파생 없이 그대로 게이트 입력). 한글 라벨은
# occupation_taxonomy.json 의 statuses 가 소유한다.
OccupationStatus = Literal[
    "employee", "public_official", "business_owner", "freelancer",
    "student", "unemployed", "homemaker", "retired",
]


class Occupation(BaseModel):
    """직업 — 상태(1차, 닫힌 8종) + 분야(닫힌 분류 O01~O20, 자유 텍스트 아님).

    2026-11-30 개정: 사건 종류 분기(프로필 게이트)가 쓰는 값은 '상태'인데 종전에는 분야·고용형태에서
    간접 파생해 분야만 고른 입력은 분기가 적용되지 않았다. `status` 를 직접 받는다. 분야
    (`category_id`)는 일하는 상태의 보조 정보라 선택이다. 종전 저장분(분야만 있음)은 그대로
    유효하며 `profile_engine.derive_occupation_status` 가 종전 규칙으로 읽는다.
    O17(학생)·O18(주부/무직/구직/은퇴)은 상태로 옮겨 신규 선택지에서 빠졌지만 저장분 호환을 위해
    패턴에는 남긴다.
    """

    status: OccupationStatus | None = None
    category_id: str | None = Field(default=None, pattern=r"^O(0[1-9]|1[0-9]|20)$")
    detail: str | None = Field(default=None, max_length=30)
    employment_form: (
        Literal["정규직", "계약직", "프리랜서", "자영업", "법인대표", "무급가족종사"] | None
    ) = None

    @field_validator("detail", mode="before")
    @classmethod
    def _single_line_detail(cls, value: object) -> object:
        """자유 기술을 한 줄로 정리한다 — 줄바꿈·제어 문자 제거, 공백 한 칸, 빈 값은 None.

        detail 은 LLM 입력의 [사용자 정보] 사실 줄에 그대로 실린다. 줄바꿈이 들어가면 한 줄짜리
        사실이 여러 줄로 갈라져 다른 블록처럼 읽힐 수 있어 저장 전에 막는다. 길이 상한(30자)은
        정리 뒤에 본다.
        """
        if not isinstance(value, str):
            return value
        cleaned = " ".join("".join(ch if ch.isprintable() else " " for ch in value).split())
        return cleaned or None

    @model_validator(mode="after")
    def _status_or_category(self) -> Occupation:
        """상태·분야가 모두 비면 직업 정보가 아니다 — 미입력은 occupation=None 으로 보낸다."""
        if self.status is None and self.category_id is None:
            raise ValueError("occupation은 status 또는 category_id 중 하나가 필요")
        return self


class Residence(BaseModel):
    """거주 — region은 M10 방위 기준점, livingRoomFacing은 풍수 질문 전용(혼용 금지)."""

    region: str
    living_room_facing: Direction8 | Literal["unknown"] | None = None


class ChildItem(BaseModel):
    """자녀 1명 — 출생 정보 입력 시 동반자 등록 제안(강제 아님)."""

    label: str
    gender: Literal["M", "F"] | None = None
    birth_date: str | None = None
    registered_companion_id: str | None = None


class Children(BaseModel):
    """자녀 정보."""

    count: int = Field(ge=0)
    items: list[ChildItem] = Field(default_factory=list)


MaritalStatus = Literal["미혼", "연애중", "기혼", "재혼", "별거", "이혼", "사별"]


class ExtendedProfile(BaseModel):
    """2단계 — 전 필드 스킵 가능. 부재로 오류/기능 숨김 금지(구현 가드)."""

    occupation: Occupation | None = None
    residence: Residence | None = None
    marital_status: MaritalStatus | None = None
    children: Children | None = None


# ── 페르소나 (5장 — 조합형) ─────────────────────────────────────

Politeness = Literal["jondae", "banmal"]
SpeechStyle = Literal["haeyo", "hapsyo", "hagae", "banmal_chae"]
# 유효 조합(전체 규격): jondae→haeyo|hapsyo, banmal→banmal_chae|hagae.
VALID_SPEECH: dict[str, set[str]] = {
    "jondae": {"haeyo", "hapsyo"},
    "banmal": {"banmal_chae", "hagae"},
}


class SpeechConfig(BaseModel):
    """말투 — politeness×style 유효 조합 강제."""

    politeness: Politeness = "jondae"
    style: SpeechStyle = "haeyo"

    @model_validator(mode="after")
    def _valid_combo(self) -> SpeechConfig:
        if self.style not in VALID_SPEECH[self.politeness]:
            raise ValueError(f"무효 조합: {self.politeness}+{self.style}")
        return self


HonorificPresetId = Literal[
    "name_nim", "nim_only", "name_only", "neo", "jane", "gogaeknim", "seonsaengnim",
]


class UserHonorific(BaseModel):
    """호칭 — preset 또는 custom(금칙어 필터 통과 필수, 검증은 persona 엔진)."""

    type: Literal["preset", "custom"] = "preset"
    preset_id: HonorificPresetId | None = "name_nim"
    custom_text: str | None = Field(default=None, max_length=10)


class PersonaConfig(BaseModel):
    """페르소나 5축 (docs/11 5-1). 기본값: female·40s·jondae+haeyo·standard·name_nim."""

    counselor_gender: Literal["female", "male", "neutral"] = "female"
    counselor_age_band: Literal["20s", "30s", "40s", "50s", "60s_plus"] = "40s"
    speech: SpeechConfig = Field(default_factory=SpeechConfig)
    difficulty: Literal["easy", "standard", "expert"] = "standard"
    user_honorific: UserHonorific = Field(default_factory=UserHonorific)


# ── 쌍둥이 차트 변형 (2-2) ──────────────────────────────────────

ChartVariant = Literal["original", "twin_adjusted"]


class ChartVariantState(BaseModel):
    """차트 변형 관리 — order≥2는 두 변형 보관, active로만 사전계산·풀이."""

    available: list[ChartVariant]
    active: ChartVariant
    twin_shift: int = Field(ge=0)  # order - 1


class UserProfile(BaseModel):
    """user_profiles 행 (docs/11 6장)."""

    user_id: str
    basic: BasicProfile
    extended: ExtendedProfile | None = None
    persona: PersonaConfig = Field(default_factory=PersonaConfig)
    extended_completed_at: str | None = None  # null = 2단계 스킵 상태
