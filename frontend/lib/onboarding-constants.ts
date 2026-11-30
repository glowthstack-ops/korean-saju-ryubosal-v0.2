// 온보딩 입력용 닫힌 분류(docs/11 3장). 라벨은 사용자 표시용, id는 백엔드 저장값.
// SSOT 는 backend/dictionaries/occupation_taxonomy.json — tests/occupation.test.ts 가 대조한다.

import type { ExtendedProfile, OccupationStatus } from "@/lib/types";

type Occupation = NonNullable<ExtendedProfile["occupation"]>;
type EmploymentForm = NonNullable<Occupation["employment_form"]>;

// 직업 상태(docs/11 3-0, 2026-11-30) — 사건 종류 분기(재직자 취업→승진·이직, 구직자 이직→취업 등)의 입력.
export const OCCUPATION_STATUSES: { key: OccupationStatus; label: string }[] = [
  { key: "employee", label: "직장인" },
  { key: "public_official", label: "공무원·군인·경찰" },
  { key: "business_owner", label: "사업·자영업" },
  { key: "freelancer", label: "프리랜서" },
  { key: "student", label: "학생·수험생" },
  { key: "unemployed", label: "구직 중" },
  { key: "homemaker", label: "주부" },
  { key: "retired", label: "은퇴" },
];

// 분야 — 일하는 상태의 보조 정보(선택). O17(학생)·O18(주부/무직/구직/은퇴)은 상태로 옮겨 빠졌다.
// 고르는 기준은 회사 업종이 아니라 본인이 하는 일이다(IT 회사의 디자이너 → 디자인). 화면 안내 문구와 같이 본다.
export const OCCUPATIONS: { id: string; label: string }[] = [
  { id: "O01", label: "사무/행정/경영기획" },
  { id: "O02", label: "공무원/군인/경찰/소방" },
  { id: "O03", label: "경영/임원/관리직" },
  { id: "O04", label: "영업/판매/유통" },
  { id: "O05", label: "금융/회계/세무/투자" },
  { id: "O06", label: "교육/강의/연구" },
  { id: "O07", label: "의료/보건/약무" },
  { id: "O08", label: "법률/특허/감사" },
  { id: "O09", label: "IT/개발/서비스기획" },
  { id: "O10", label: "제조/생산/기술직" },
  { id: "O11", label: "예술/창작/디자인/콘텐츠" },
  { id: "O12", label: "방송/연예/스포츠" },
  { id: "O13", label: "서비스/요식/미용/접객" },
  { id: "O14", label: "운송/물류/배달/항공/여행" },
  { id: "O15", label: "건설/부동산" },
  { id: "O19", label: "농림/축산/수산" },
  { id: "O16", label: "종교/상담/복지/활인업" },
  { id: "O20", label: "시설관리/경비/청소/단순노무" },
];

// 분야·고용형태를 묻는 상태(일하는 상태). 그 외 상태는 분야·고용형태를 비운다.
// 직업 상세(자유 기술) 글자 수 상한 — 백엔드 Occupation.detail 과 같다(docs/11 3장).
export const OCCUPATION_DETAIL_MAX = 30;

export const WORKING_STATUSES: readonly OccupationStatus[] = [
  "employee",
  "public_official",
  "business_owner",
  "freelancer",
];

// 상태별 고용형태 선택지(값은 docs/11 의 6종 그대로). 프리랜서는 상태가 곧 형태라 묻지 않는다.
export const EMPLOYMENT_FORMS_BY_STATUS: Partial<Record<OccupationStatus, readonly EmploymentForm[]>> = {
  employee: ["정규직", "계약직"],
  public_official: ["정규직", "계약직"],
  business_owner: ["자영업", "법인대표", "무급가족종사"],
};

export const EMPLOYMENT_FORMS = [
  "정규직",
  "계약직",
  "프리랜서",
  "자영업",
  "법인대표",
  "무급가족종사",
] as const;

// 상태 필드 도입 전 저장분(분야·고용형태만 있음)을 화면에 보여 줄 때의 상태 — 백엔드
// profile_engine.derive_occupation_status 의 종전 규칙과 같다. O18(주부/무직/구직/은퇴 묶음)은
// 어느 상태인지 알 수 없어 고르지 않은 것으로 보여 주고 다시 고르게 한다(엔진은 종전대로 구직으로 읽는다).
const LEGACY_FORM_STATUS: Record<EmploymentForm, OccupationStatus> = {
  정규직: "employee",
  계약직: "employee",
  무급가족종사: "employee",
  프리랜서: "freelancer",
  자영업: "business_owner",
  법인대표: "business_owner",
};

/** 화면에 선택된 것으로 보여 줄 직업 상태(없으면 null). 저장값을 바꾸지 않는 표시용 파생이다. */
export function displayOccupationStatus(
  occ: ExtendedProfile["occupation"],
): OccupationStatus | null {
  if (!occ) return null;
  if (occ.status) return occ.status;
  if (occ.category_id === "O02") return "public_official";
  if (occ.category_id === "O17") return "student";
  if (occ.category_id === "O18") return null;
  return occ.employment_form ? LEGACY_FORM_STATUS[occ.employment_form] : null;
}

/** 종전 묶음 분류(O18)로만 저장돼 상태를 다시 골라야 하는 입력인지. */
export function needsStatusReselect(occ: ExtendedProfile["occupation"]): boolean {
  return !!occ && !occ.status && occ.category_id === "O18";
}

/**
 * 상태 칩을 눌렀을 때의 새 직업 값. 같은 칩을 다시 누르면 직업 입력 전체를 지운다(null).
 * 일하지 않는 상태로 바꾸면 분야·고용형태를 비우고, 일하는 상태끼리 바꾸면 분야는 두되
 * 새 상태에 없는 고용형태만 비운다. 상태로 옮겨진 종전 분야(O17·O18)는 남기지 않는다.
 */
export function withOccupationStatus(
  occ: ExtendedProfile["occupation"],
  status: OccupationStatus,
): Occupation | null {
  if (displayOccupationStatus(occ) === status) return null;
  if (!WORKING_STATUSES.includes(status)) return { status };
  const keepCategory =
    occ?.category_id && OCCUPATIONS.some((o) => o.id === occ.category_id) ? occ.category_id : null;
  const forms = EMPLOYMENT_FORMS_BY_STATUS[status] ?? [];
  const keepForm = occ?.employment_form && forms.includes(occ.employment_form) ? occ.employment_form : null;
  return {
    status,
    category_id: keepCategory,
    employment_form: keepForm,
    ...(occ?.detail ? { detail: occ.detail } : {}),
  };
}

export const MARITAL_STATUSES = [
  "미혼",
  "연애중",
  "기혼",
  "재혼",
  "별거",
  "이혼",
  "사별",
] as const;
