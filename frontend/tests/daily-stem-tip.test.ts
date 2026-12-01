// 오늘의 운세 일간별 고정 팁(docs/17 §42, 2026-12-01 데굴님 "일간별 고정 팁정도로도 충분할 것 같네") —
// 일간 탭 아래 '재물을 키우는 습관' 한 줄. 팁이 없는 응답은 아무것도 그리지 않는다.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { StemWealthTip } from "@/components/daily/StemWealthTip";

const html = (
  tip: { day_stem_ko: string; wealth_tip: string; quip?: string | null } | null | undefined,
) =>
  renderToStaticMarkup(createElement(StemWealthTip, { tip }));

describe("일간별 고정 팁", () => {
  it("라벨과 팁 문장을 한 줄로 보여 준다", () => {
    const out = html({ day_stem_ko: "정", wealth_tip: "주변 사람들과 관계를 잘 가꾸는 일이 재물을 키워요." });
    expect(out).toContain("재물을 키우는 습관");
    expect(out).toContain("주변 사람들과 관계를 잘 가꾸는 일이 재물을 키워요.");
  });

  it("일간 한마디가 있으면 재물 팁 위에 '○ 일간은 이런 사람'으로 보여 준다(docs/17 §43)", () => {
    const out = html({
      day_stem_ko: "을", wealth_tip: "주변 사람들과 관계를 잘 가꾸는 일이 재물을 키워요.",
      quip: "걱정은 산더미인데 뽑아도 뽑아도 다시 나는 쪽.",
    });
    expect(out).toContain("을 일간은 이런 사람");
    expect(out).toContain("뽑아도 뽑아도 다시 나는 쪽.");
    expect(out.indexOf("이런 사람")).toBeLessThan(out.indexOf("재물을 키우는 습관"));
  });

  it("반례 — 한마디가 없는 응답(구 서버)은 재물 팁만 그린다", () => {
    const out = html({ day_stem_ko: "을", wealth_tip: "관계를 가꾸는 일이 재물을 키워요.", quip: null });
    expect(out).not.toContain("이런 사람");
    expect(out).toContain("재물을 키우는 습관");
  });

  it("반례 — 팁이 없거나 빈 문장이면 그리지 않는다", () => {
    expect(html(null)).toBe("");
    expect(html(undefined)).toBe("");
    expect(html({ day_stem_ko: "정", wealth_tip: "" })).toBe("");
  });
});
