"""재물 창고 갖춤·작용·기간 판정의 입출력 모델 (2026-12-10).

엔진 `saju_engines.wealth_storage` 가 채운다. 서술 전용 — 사건 점수·택일·후보 선별에 쓰지 않는다.
규칙 SSOT: `doc/v2_2/EXTERNAL_TEXT_GAP_WEALTH_STORAGE_YEAR.md`.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

#: 원국 갖춤 등급 — full(드러난 재성·창고·뿌리) / base(드러난 재성·창고) /
#: store_only(창고만) / stem_only(드러난 재성만).
WealthStorageGrade = Literal["full", "base", "store_only", "stem_only"]

#: 운 기둥이 재물 창고에 일으키는 작용의 종류.
#: - open_clash / open_punish: 원국 고(庫)를 충·형 → 열릴 계기(형은 약하게)
#: - bound: 원국 고와 육합 → 묶임(닫힘)
#: - reveal_clash / reveal_punish: 여기에 재성을 품은 창고를 충·형 → 안의 재성이 드러날 계기
#: - enter: 운에서 고가 옴 → 원국에 드러난 재성을 거두어 넣음
#: - arrive_open: 운에서 온 고가 원국·상위 운과 충 → 열린 채 들어옴
#: - tougan: 운 천간이 원국 고 속 재성을 드러냄
#: - peak_daewoon: 원국에 없는 재성 왕지를 대운 지지가 보탬(창고의 움직임은 아니다)
WealthStorageActionKind = Literal[
    "open_clash", "open_punish", "bound", "reveal_clash", "reveal_punish",
    "enter", "arrive_open", "tougan", "peak_daewoon",
]

#: 재성 흐름의 상태 — last(기준 해가 흐름의 마지막 해) / running(기준 해부터 이어짐) /
#: ahead(몇 해 뒤부터 옴).
WealthFlowStatus = Literal["last", "running", "ahead"]


class WealthStorageNatal(BaseModel):
    """원국의 재물 창고 갖춤 — 드러난 재성·창고 글자·재성의 뿌리."""

    wealth_element: str  # 재성 오행(한자)
    element_tag: str  # '木(재성·희신)' 식 표기
    role_class: Literal["good", "bad", "neutral"] = "neutral"  # 용·희신 / 기·구신 / 한신·미정
    stems: list[str] = Field(default_factory=list)  # 천간 재성 — '월간 甲'
    vaults: list[str] = Field(default_factory=list)  # 고(삼합의 끝 글자)가 놓인 자리 — '일지'
    residues: list[str] = Field(default_factory=list)  # 여기에 재성을 품은 창고의 자리
    earth_branches: list[str] = Field(default_factory=list)  # 재성이 土일 때 — '丑(월지)'
    peaks: list[str] = Field(default_factory=list)  # 재성의 뿌리 — '연지 卯'·'월지 寅'
    grade: WealthStorageGrade

    @property
    def has_store(self) -> bool:
        """창고 글자(고·여기 창고·재성이 土일 때 지지 土)가 하나라도 있는가."""
        return bool(self.vaults or self.residues or self.earth_branches)


class WealthStorageAction(BaseModel):
    """운 기둥 하나가 재물 창고에 일으킨 작용 1건."""

    level: Literal["daewoon", "year"]
    kind: WealthStorageActionKind
    target: str  # 작용을 받은 창고 지지(peak_daewoon 은 왕지)
    by: str  # 작용을 일으킨 운 글자
    text: str  # 프롬프트 줄에 싣는 문장 조각


class WealthFlowYear(BaseModel):
    """재성 기운이 드는 세운 1건."""

    year: int
    ganji: str
    reasons: list[str]  # '천간 丁'·'지지 未(火 계절)'·'지지 戌(火 창고)'


class WealthFlowSpan(BaseModel):
    """기준 해부터 여섯 해 동안 재성 기운이 드는 세운과 그 이어짐."""

    wealth_element: str
    base_year: int
    hits: list[WealthFlowYear]  # 창(기준 해 ~ +5년) 안의 해
    status: WealthFlowStatus
    run_start: int  # 기준 해에 걸친(또는 처음 오는) 이어진 흐름의 첫 해 — 기준 해 이전일 수 있다
    run_end: int  # 그 흐름의 마지막 해 — 창 밖일 수 있다
    harvest: bool = False  # 흐름의 마지막 해가 창고·계절 끝 글자의 해인가(거두어 넣는 해)
    later: list[WealthFlowYear] = Field(default_factory=list)  # 그 흐름 뒤 창 안에 다시 오는 해
    shift_year: WealthFlowYear | None = None  # 흐름 바로 다음 해가 인성 세운이면 그 해
