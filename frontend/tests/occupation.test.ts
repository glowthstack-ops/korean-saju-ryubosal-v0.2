// 직업 상태·분야 입력 규칙(docs/11 3-0·3-1, 2026-11-30) — 화면 상수와 백엔드 사전의 일치,
// 상태 필드 도입 전 저장분의 표시, 상태 칩을 눌렀을 때의 값 정리.

import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";
import {
  EMPLOYMENT_FORMS,
  EMPLOYMENT_FORMS_BY_STATUS,
  OCCUPATIONS,
  OCCUPATION_STATUSES,
  displayOccupationStatus,
  needsStatusReselect,
  withOccupationStatus,
} from "@/lib/onboarding-constants";

const taxonomy = JSON.parse(
  readFileSync(resolve(__dirname, "../../backend/dictionaries/occupation_taxonomy.json"), "utf-8"),
) as {
  statuses: { key: string; ko: string }[];
  items: { id: string; ko: string; selectable?: boolean }[];
};

describe("화면 상수 = 백엔드 사전", () => {
  it("상태 8종의 키·라벨·순서가 같다", () => {
    expect(OCCUPATION_STATUSES.map((s) => [s.key, s.label])).toEqual(
      taxonomy.statuses.map((s) => [s.key, s.ko]),
    );
  });

  it("분야는 사전의 선택 가능 항목과 id·라벨이 같다(O17·O18 제외)", () => {
    const selectable = taxonomy.items.filter((i) => i.selectable !== false);
    const byId = new Map(selectable.map((i) => [i.id, i.ko]));
    expect(new Set(OCCUPATIONS.map((o) => o.id))).toEqual(new Set(byId.keys()));
    for (const o of OCCUPATIONS) expect(o.label).toBe(byId.get(o.id));
    expect(OCCUPATIONS.some((o) => o.id === "O17" || o.id === "O18")).toBe(false);
  });

  it("상태별 고용형태는 규격 6종 안에서만 고른다", () => {
    for (const forms of Object.values(EMPLOYMENT_FORMS_BY_STATUS)) {
      for (const f of forms ?? []) expect(EMPLOYMENT_FORMS).toContain(f);
    }
  });
});

describe("상태 필드 도입 전 저장분의 표시", () => {
  it("고른 상태가 있으면 그 값", () => {
    expect(displayOccupationStatus({ status: "retired", category_id: "O01" })).toBe("retired");
  });

  it("종전 규칙: 공직·학생은 분야에서, 그 외는 고용형태에서 읽는다", () => {
    expect(displayOccupationStatus({ category_id: "O02", employment_form: "정규직" })).toBe(
      "public_official",
    );
    expect(displayOccupationStatus({ category_id: "O17" })).toBe("student");
    expect(displayOccupationStatus({ category_id: "O09", employment_form: "계약직" })).toBe("employee");
    expect(displayOccupationStatus({ category_id: "O15", employment_form: "자영업" })).toBe(
      "business_owner",
    );
  });

  it("분야만 있으면 상태는 고르지 않은 것으로 보인다", () => {
    expect(displayOccupationStatus({ category_id: "O09" })).toBeNull();
    expect(displayOccupationStatus(null)).toBeNull();
  });

  it("묶음 분류 O18 은 상태를 추정하지 않고 다시 고르게 한다", () => {
    expect(displayOccupationStatus({ category_id: "O18", employment_form: "무급가족종사" })).toBeNull();
    expect(needsStatusReselect({ category_id: "O18" })).toBe(true);
    expect(needsStatusReselect({ status: "homemaker", category_id: "O18" })).toBe(false);
    expect(needsStatusReselect({ category_id: "O09" })).toBe(false);
  });
});

describe("상태 칩을 눌렀을 때", () => {
  it("빈 입력에서 고르면 상태만 담긴다", () => {
    expect(withOccupationStatus(null, "homemaker")).toEqual({ status: "homemaker" });
    expect(withOccupationStatus(null, "employee")).toEqual({
      status: "employee", category_id: null, employment_form: null,
    });
  });

  it("같은 칩을 다시 누르면 직업 입력을 지운다(종전 저장분의 표시 상태도 같다)", () => {
    expect(withOccupationStatus({ status: "student" }, "student")).toBeNull();
    expect(withOccupationStatus({ category_id: "O09", employment_form: "정규직" }, "employee")).toBeNull();
  });

  it("일하지 않는 상태로 바꾸면 분야·고용형태를 비운다", () => {
    expect(
      withOccupationStatus({ status: "employee", category_id: "O09", employment_form: "정규직" }, "retired"),
    ).toEqual({ status: "retired" });
  });

  it("일하는 상태끼리 바꾸면 분야는 두고 맞지 않는 고용형태만 비운다", () => {
    expect(
      withOccupationStatus({ status: "employee", category_id: "O09", employment_form: "정규직" }, "business_owner"),
    ).toEqual({ status: "business_owner", category_id: "O09", employment_form: null });
    expect(
      withOccupationStatus({ status: "employee", category_id: "O09", employment_form: "계약직" }, "public_official"),
    ).toEqual({ status: "public_official", category_id: "O09", employment_form: "계약직" });
  });

  it("한 줄 직무는 일하는 상태끼리 바꿀 때만 따라간다", () => {
    const occ = { status: "employee" as const, category_id: "O09", detail: "AI 서비스 PO" };
    expect(withOccupationStatus(occ, "freelancer")).toEqual({
      status: "freelancer", category_id: "O09", employment_form: null, detail: "AI 서비스 PO",
    });
    expect(withOccupationStatus(occ, "homemaker")).toEqual({ status: "homemaker" });
  });

  it("상태로 옮겨진 종전 분야(O17·O18)는 남기지 않는다", () => {
    expect(withOccupationStatus({ category_id: "O18", employment_form: "무급가족종사" }, "employee")).toEqual({
      status: "employee", category_id: null, employment_form: null,
    });
    expect(withOccupationStatus({ category_id: "O18" }, "homemaker")).toEqual({ status: "homemaker" });
  });
});
