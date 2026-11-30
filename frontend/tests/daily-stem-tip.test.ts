// 오늘의 운세 일간별 고정 팁(docs/17 §42, 2026-12-01 데굴님 "일간별 고정 팁정도로도 충분할 것 같네") —
// 일간 탭 아래 '재물을 키우는 습관' 한 줄. 팁이 없는 응답은 아무것도 그리지 않는다.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { StemWealthTip } from "@/components/daily/StemWealthTip";

const html = (tip: { day_stem_ko: string; wealth_tip: string } | null | undefined) =>
  renderToStaticMarkup(createElement(StemWealthTip, { tip }));

describe("일간별 고정 팁", () => {
  it("라벨과 팁 문장을 한 줄로 보여 준다", () => {
    const out = html({ day_stem_ko: "정", wealth_tip: "주변 사람들과 관계를 잘 가꾸는 일이 재물을 키워요." });
    expect(out).toContain("재물을 키우는 습관");
    expect(out).toContain("주변 사람들과 관계를 잘 가꾸는 일이 재물을 키워요.");
  });

  it("반례 — 팁이 없거나 빈 문장이면 그리지 않는다", () => {
    expect(html(null)).toBe("");
    expect(html(undefined)).toBe("");
    expect(html({ day_stem_ko: "정", wealth_tip: "" })).toBe("");
  });
});
