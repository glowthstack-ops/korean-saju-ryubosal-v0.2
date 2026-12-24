// 일주별 오늘의 운세 — API 타입·클라이언트/서버 래퍼.
// 표시 날짜·요일은 반드시 API 응답 값(fortune_date·weekday_ko)을 쓴다(클라이언트 재계산 금지).

import { getJSON } from "./api";

export interface DailyEventForecast {
  slot: "good" | "caution" | "support";
  event_key: string;
  domain: string;
  probability: number;
  phrase: string;
}

export interface LuckyPlace {
  place_key: string;
  name: string;
  phrase: string;
}

export interface DailyIljuFortune {
  ilju: string; // 한자 2자 "甲子"
  ilju_ko: string; // "갑자"
  day_stem_ko: string; // 일간 탭 그룹핑용 "갑"
  headline: string;
  headline_event_key: string;
  events: DailyEventForecast[];
  lucky_place: LuckyPlace;
  lotto_phrase: string | null;
  love_line: string | null; // 강한 love 전용 신호일 때만(게이트) — 없으면 미표시
  advice: string | null; // 조언 줄 — 과거 계약 보드는 null
  polished: boolean;
}

export interface DailyMonthIljuFlow {
  ilju: string;
  ilju_ko: string;
  note: string;
}

/** 요약 칸의 세 칸 중 하나(docs/17 §39) — 한 축의 좋은 쪽 / 조심할 쪽 짧은 구. */
export interface DailyFlowChip {
  axis: string; // 일·돈·사람·몸·연애
  good: string;
  watch: string;
}

/**
 * 올해의 흐름·이번 달 흐름 패널의 요약 칸(docs/17 §39, 2026-11-28).
 * 패널 위쪽에 이것만 보이고 종전 문장은 '자세히 보기'로 접힌다. 서버가 현재 사전으로 채운다 —
 * 요약이 없는 보드(구 서버)는 종전 구조로 그린다.
 */
export interface DailyFlowBrief {
  headline: string; // 결론 한 줄
  /** 운 천간 역할 한 줄(docs/17 §53) — 세운·월운 천간이 이 일간에게 오는 모양. 구 서버 응답은 없음. */
  stem_role?: string | null;
  quip?: string | null; // 한마디(놀림·응원) — 날짜로 바뀐다
  chips: DailyFlowChip[];
  action?: string | null; // 월: 이번 달 할 일
  timeline?: string[]; // 연: 가장 센 때 + 전환
  ilju_notes?: DailyMonthIljuFlow[]; // 연: 올해 지지와 걸리는 일주만
}

export interface DailyMonthStemFlow {
  day_stem_ko: string;
  common: string; // 천간 공통 흐름(십성 쌍 + 행동 + 12운성 + 다음 달·내년)
  ilju_notes: DailyMonthIljuFlow[]; // 일주별 흐름 — 일지↔월운 지지 관계가 있는 일주만(없으면 빈 배열)
  next_preview?: string | null; // 다음 달 미리보기 — 월운 전환 7일 전부터, 그 밖은 null
  same_group_note?: string | null; // 단식 같은 결 강조(docs/17 §26) — 같은 군인 달에만, 과거 계약은 null
  brief?: DailyFlowBrief | null; // 요약 칸(docs/17 §39)
  conditions?: string[] | null; // 조건 줄(docs/17 §52) — 12신살 관점의 로또 풀이, 구 서버 응답은 없음
  /** 천간 줄(docs/17 §53 2층) — 이 일간이 월운 천간과 합하거나 충하는 달에만. 구 서버 응답은 없음. */
  stem_relation?: string | null;
  /** 운 기둥 안의 쌍(docs/17 §53 3층) — 월운 천간과 지지가 이 일간에게 이어지는 모양. 구 서버 응답은 없음. */
  pair_shape?: string | null;
}

/** 올해의 결(단식, docs/17 §26) — 일간 1개. 길흉 없음(양면 어휘). */
export interface DailyYearStemFlow {
  day_stem_ko: string;
  tone: string;
  emphasis?: string | null;
  points: string[];
  /** 간여지동 달 문단 — 2026-11-10 패널에서 제거(docs/17 §30). 새 보드는 null, 표시하지 않는다. */
  peak_months?: string | null;
  // 단식 연 지평 확장(docs/17 §31, dict.v1.21~) — 과거 계약 보드는 null·빈 배열·필드 없음.
  /** 연내 구간 — 가장 강한 때 1문장 + 전환 뒤 흐름·조언. 같은 계절이 없는 해는 null. */
  phase?: string[] | null;
  /** 여러 해 흐름 — 지지 계절 3년 묶음(직전 3년 → 지금 3년 중 몇 번째 해 → 다음 3년). */
  span?: string | null;
  /** 일주별 올해 한 줄 — 그 일간의 6일주 전부. */
  ilju_notes?: DailyMonthIljuFlow[];
  /** 조건 줄 — 신강약·필요한 기운·지지 충형 글자·과다 기운(조건 보유는 사용자 판단). */
  conditions?: string[];
  /** 요약 칸(docs/17 §39). */
  brief?: DailyFlowBrief | null;
  /** 천간 줄(docs/17 §53 2층) — 이 일간이 세운 천간과 합하거나 충하는 해에만. 구 서버 응답은 없음. */
  stem_relation?: string | null;
  /** 운 기둥 안의 쌍(docs/17 §53 3층) — 세운 천간과 지지가 이 일간에게 이어지는 모양. 구 서버 응답은 없음. */
  pair_shape?: string | null;
}

/** 일주 성향의 상황 갈래 — 급할 때 / 무리 안에서 / 가까운 사람에게. */
export type DailyIljuSituationKind = "crisis" | "group" | "bond";

/** 상황별 한 줄(docs/17 §51) — 머리말은 화면이 kind 로 붙인다. */
export interface DailyIljuSituation {
  kind: DailyIljuSituationKind;
  text: string;
}

/**
 * 일주 성향 카드(docs/17 §41·§51) — 카드 아래 '이 일주는 이런 사람' 영역.
 * 오늘의 흐름이 아니라 그 일주의 평소 모습이다. 서버가 현재 일주 사전으로 채운다.
 * 2026-12-16(§51): 날짜로 돌리지 않는다 — 일주마다 늘 같은 내용이고 일간·일지 공통 줄은 없다.
 */
export interface DailyIljuScene {
  ilju: string; // 한자 2자
  traits: string[]; // 늘 보이는 줄 — 그 일주만의 성향 세 문장
  situations: DailyIljuSituation[]; // 펼치면 보이는 상황별 줄
  teases: string[]; // 펼치면 보이는 놀림 줄 — 그 일주 고유 줄(없을 수 있다)
  how_to_treat?: string | null; // 주변 사람이 대하는 법 — 없는 일주는 null
}

/** 일간별 고정 팁(docs/17 §42) — 일간 탭 아래 '재물을 키우는 습관' 한 줄. 날짜와 무관하게 고정. */
export interface DailyStemTip {
  day_stem_ko: string;
  wealth_tip: string;
  quip?: string | null; // 일간 한마디(docs/17 §43) — 날짜로 도는 놀림 한 줄. 구 서버 응답은 없음
}

export interface DailyTop5 {
  money: string[];
  love: string[];
  news: string[];
}

export interface DailyFortuneBoard {
  fortune_date: string;
  weekday: number;
  weekday_ko: string;
  content_version: string;
  polish_status: string;
  top5: DailyTop5;
  fortunes: DailyIljuFortune[];
  season_band: string | null; // 12절기 입절일에만
  month_label?: string | null; // "기해월(己亥) 11월 8일~12월 6일" — 과거 계약은 null
  next_month_label?: string | null; // "기해월(己亥) 11월 8일부터" — 전환 7일 전부터
  month_flow: DailyMonthStemFlow[] | null; // 과거 계약 보드는 null
  year_flow?: DailyYearStemFlow[] | null; // 올해의 결(dict.v1.19~) — 과거 계약은 null
  year_label?: string | null; // "병오년(丙午) 2026년 2월 4일~2027년 2월 3일"
  year_direction_note?: string | null; // 발판/소모 기준 안내(docs/17 §26-5) — 과거 계약은 null
  ilju_scenes?: DailyIljuScene[] | null; // 일주 성향 카드(docs/17 §41·§51) — 구 서버 응답은 없음
  stem_tips?: DailyStemTip[] | null; // 일간별 고정 팁(docs/17 §42) — 구 서버 응답은 없음
}

export interface DailyFortuneSingle {
  fortune_date: string;
  weekday: number;
  weekday_ko: string;
  fortune: DailyIljuFortune;
}

/** 오늘의 60일주 보드(클라이언트). */
export async function getDailyBoard(): Promise<DailyFortuneBoard> {
  return getJSON<DailyFortuneBoard>("/api/v2/daily-fortune/today");
}

/** 일주 단건(메인 카드) — 한자·한글 표기 모두 허용. */
export async function getDailyFortune(ilju: string): Promise<DailyFortuneSingle> {
  return getJSON<DailyFortuneSingle>(
    `/api/v2/daily-fortune/today/${encodeURIComponent(ilju)}`,
  );
}

/** 서버 컴포넌트용 보드 프리페치 — 프레임워크 캐시 잔존 방지(no-store). */
export async function getDailyBoardServer(): Promise<DailyFortuneBoard | null> {
  const base = process.env.SAJU_BACKEND_URL || "http://localhost:8000";
  try {
    const res = await fetch(`${base}/api/v2/daily-fortune/today`, { cache: "no-store" });
    if (!res.ok) return null;
    return (await res.json()) as DailyFortuneBoard;
  } catch {
    return null;
  }
}

/** "2026-07-23" + "수요일" → "7월 23일 수요일" (API 값 그대로 조합). */
export function formatFortuneDate(iso: string, weekdayKo: string): string {
  const [, m, d] = iso.split("-");
  return `${Number(m)}월 ${Number(d)}일 ${weekdayKo}`;
}
