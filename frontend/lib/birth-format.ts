// 생년월일시 한 줄 표기 — 사주 카드(목록·선택)와 테마사주 확인 팝업이 같은 표기를 쓴다.

import type { InlineBirthDTO, SubjectSummary } from "./types";

/** 등록 사주 → "1990-03-03 14:30 · 양력 · 남". 시간 미상은 "시간모름". */
export function formatSubjectBirth(s: Pick<SubjectSummary, "birth" | "gender">): string {
  const b = s.birth;
  const cal = b.calendar_type === "lunar" ? "음력" : "양력";
  const time = b.birth_time_unknown ? "시간모름" : (b.birth_time?.slice(0, 5) ?? "시간모름");
  const g = b.gender === "female" || s.gender === "female" ? "여" : "남";
  return `${b.birth_date} ${time} · ${cal} · ${g}`;
}

/** 즉석 입력 상대 → 같은 표기. 성별을 입력하지 않았으면 성별 칸을 적지 않는다. */
export function formatInlineBirth(b: InlineBirthDTO): string {
  const cal = b.calendar_type === "lunar" ? "음력" : "양력";
  const time = b.time ? b.time.slice(0, 5) : "시간모름";
  const parts = [`${b.date} ${time}`, cal];
  if (b.gender === "F") parts.push("여");
  else if (b.gender === "M") parts.push("남");
  return parts.join(" · ");
}
