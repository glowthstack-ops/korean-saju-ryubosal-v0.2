import { describe, expect, it } from "vitest";
import { buildReportSpec, THEMES, themeBySlug } from "@/lib/themes";
import type { SubjectSummary } from "@/lib/types";

function subject(id: string, label: string, birth = "1988-09-09"): SubjectSummary {
  return {
    subject_id: id,
    owner_id: "u",
    kind: "self",
    label,
    aliases: [],
    relation_to_user: null,
    birth: { calendar_type: "solar", birth_date: birth, birth_place_name: "서울", gender: "male" },
    gender: "male",
    is_minor: false,
    subscribed: false,
    yongsin_registered: false,
    mulsang_registered: false,
  };
}

describe("themes", () => {
  it("exposes the five themes", () => {
    expect(THEMES.map((t) => t.slug)).toEqual([
      "full",
      "year",
      "relationship",
      "career",
      "wealth",
    ]);
    expect(themeBySlug("career")?.productCode).toBe("RPT_FOCUS");
    expect(themeBySlug("full")?.productCode).toBe("RPT_FULL");
    expect(themeBySlug("nope")).toBeUndefined();
  });

  it("full → RPT_FULL with no topic, lifetime period from birth year", () => {
    const spec = buildReportSpec(themeBySlug("full")!, subject("a", "본인", "1990-03-03"));
    expect(spec.product_code).toBe("RPT_FULL");
    expect(spec.topic).toBeNull();
    expect(spec.period).toEqual({ start: "1990-01", end: "2080-12" });
    expect(spec.subjects).toHaveLength(1);
  });

  it("career → RPT_FOCUS topic career, period = 현재월~+5년(인생 전반 아님)", () => {
    const spec = buildReportSpec(themeBySlug("career")!, subject("a", "본인"));
    expect(spec.product_code).toBe("RPT_FOCUS");
    expect(spec.topic).toBe("career");
    // 집중(intent) 풀이는 현재 달부터 향후 5년 — 출생년 기반 인생 전반과 무관.
    const now = new Date();
    const m = String(now.getMonth() + 1).padStart(2, "0");
    expect(spec.period).toEqual({
      start: `${now.getFullYear()}-${m}`,
      end: `${now.getFullYear() + 5}-12`,
    });
  });

  it("relationship(optional) includes registered companion ref when given", () => {
    const spec = buildReportSpec(themeBySlug("relationship")!, subject("a", "본인"), {
      mode: "registered",
      subject: subject("b", "상대"),
    });
    expect(spec.topic).toBe("relationship");
    expect(spec.subjects).toHaveLength(2);
    expect(spec.subjects[1]).toMatchObject({ kind: "companion", companion_id: "b" });
  });

  it("relationship with inline partner emits inline_temp + inline_birth", () => {
    const spec = buildReportSpec(themeBySlug("relationship")!, subject("a", "본인"), {
      mode: "inline",
      label: "상대",
      birth: { date: "1990-05-05", time: "10:30", calendar_type: "solar", gender: "F" },
    });
    expect(spec.subjects).toHaveLength(2);
    expect(spec.subjects[1]).toMatchObject({
      kind: "inline_temp",
      label: "상대",
      inline_birth: { date: "1990-05-05", gender: "F" },
    });
  });

  it("relationship without companion omits the second ref (단독 모드)", () => {
    const spec = buildReportSpec(themeBySlug("relationship")!, subject("a", "본인"));
    expect(spec.subjects).toHaveLength(1);
  });
});

// 상대와의 관계 → ReportSpec 전달(2026-07-03) — 명시 선택 > 등록 저장값 > 미지정(null).
import { RELATION_OPTIONS } from "@/lib/themes";

describe("relation type in report spec", () => {
  const theme = themeBySlug("relationship")!;
  const primary = subject("s1", "본인");
  it("explicit relation flows into companion subject", () => {
    const spec = buildReportSpec(theme, primary, {
      mode: "inline", label: "상대",
      birth: { date: "1985-03-08" }, relationType: "boss",
    });
    expect(spec.subjects[1].relation_type).toBe("boss");
  });
  it("falls back to registered relation_to_user when not chosen", () => {
    const comp = { ...subject("s2", "짝꿍"), relation_to_user: "spouse" };
    const spec = buildReportSpec(theme, primary, { mode: "registered", subject: comp });
    expect(spec.subjects[1].relation_type).toBe("spouse");
  });
  it("stays null when nothing provided (neutral tone)", () => {
    const spec = buildReportSpec(theme, primary, {
      mode: "inline", label: "상대", birth: { date: "1985-03-08" },
    });
    expect(spec.subjects[1].relation_type ?? null).toBeNull();
  });
  it("relation options mirror backend relation types", () => {
    expect(RELATION_OPTIONS.map((r) => r.value)).toEqual([
      "crush", "romance", "fiance", "spouse", "divorcing", "affair",
      "friend", "parent_child", "family", "coworker", "boss",
      "subordinate", "business_partner",
    ]);
  });
});

// 생성 전 확인 팝업 줄(2026-12-11) — 선택한 내용이 맞는지 점검하는 단계. 기간·상대·관계는
// 실제로 보낼 spec 에서 읽으므로, spec 과 표시가 같은지를 테마·상대 유무별로 확인한다.
import { buildConfirmRows } from "@/lib/themes";

describe("confirm rows before report start", () => {
  const primary = { ...subject("s1", "길동", "1990-03-03"), relation_to_user: "self" };

  function rowsFor(slug: string, companion?: Parameters<typeof buildReportSpec>[2], year?: number) {
    const theme = themeBySlug(slug)!;
    const spec = buildReportSpec(theme, primary, companion, year);
    return { spec, rows: buildConfirmRows(theme, primary, companion, spec) };
  }

  it("총운 — 테마·인생 전반 범위·기준 사주(관계·생년월일시), 상대 줄 없음", () => {
    const { rows } = rowsFor("full");
    expect(rows).toEqual([
      { label: "테마", value: "총운" },
      { label: "풀이 범위", value: "인생 전반 (1990년 ~ 2080년)" },
      { label: "기준 사주", value: "길동 (본인)", sub: "1990-03-03 시간모름 · 양력 · 남" },
    ]);
  });

  it("한해풀이 — 고른 해를 보여 준다(올해가 아닌 해)", () => {
    const { rows, spec } = rowsFor("year", undefined, 2028);
    expect(spec.period).toEqual({ start: "2028-01", end: "2028-12" });
    expect(rows[1]).toEqual({ label: "풀이할 해", value: "2028년" });
    expect(rows.map((r) => r.label)).toEqual(["테마", "풀이할 해", "기준 사주"]);
  });

  it("직장운 — 범위는 spec 기간 그대로(지금 달 ~ 5년 뒤 12월)", () => {
    const { rows, spec } = rowsFor("career");
    const [sy, sm] = spec.period.start.split("-");
    const [ey] = spec.period.end.split("-");
    expect(rows[1]).toEqual({
      label: "풀이 범위",
      value: `${sy}년 ${Number(sm)}월 ~ ${ey}년 12월`,
    });
  });

  it("관계 미설정 명식은 괄호 없이 별명만", () => {
    const theme = themeBySlug("wealth")!;
    const plain = subject("s9", "민수");
    const spec = buildReportSpec(theme, plain);
    const rows = buildConfirmRows(theme, plain, undefined, spec);
    expect(rows[2].value).toBe("민수");
  });

  it("애정·관계운, 상대 없음 — '상대 없이 내 명식만' 한 줄, 관계 줄 없음", () => {
    const { rows } = rowsFor("relationship");
    expect(rows.slice(3)).toEqual([{ label: "상대", value: "상대 없이 내 명식만" }]);
  });

  it("애정·관계운, 등록 상대 — 상대 생년월일시와 고른 관계", () => {
    const comp = {
      ...subject("s2", "영희", "1992-07-01"),
      gender: "female",
      birth: {
        calendar_type: "lunar" as const, birth_date: "1992-07-01", birth_time: "14:30:00",
        birth_place_name: "부산", gender: "female" as const,
      },
    };
    const { rows } = rowsFor("relationship", {
      mode: "registered", subject: comp, relationType: "romance",
    });
    expect(rows.slice(3)).toEqual([
      { label: "상대", value: "영희", sub: "1992-07-01 14:30 · 음력 · 여" },
      { label: "관계", value: "연인" },
    ]);
  });

  it("등록 관계가 있으면 고르지 않아도 그 관계로 보여 준다(spec 과 같은 값)", () => {
    const comp = { ...subject("s2", "짝꿍"), relation_to_user: "wife" };
    const { rows, spec } = rowsFor("relationship", { mode: "registered", subject: comp });
    expect(spec.subjects[1].relation_type).toBe("spouse");
    expect(rows[4]).toEqual({ label: "관계", value: "배우자(기혼)" });
  });

  it("즉석 입력 상대 — 시간·성별 미입력은 '시간모름'·성별 칸 생략, 관계 미선택은 '일반 궁합'", () => {
    const { rows } = rowsFor("relationship", {
      mode: "inline", label: "그 사람", birth: { date: "1985-03-08" },
    });
    expect(rows.slice(3)).toEqual([
      { label: "상대", value: "그 사람", sub: "1985-03-08 시간모름 · 양력" },
      { label: "관계", value: "일반 궁합" },
    ]);
  });
});
