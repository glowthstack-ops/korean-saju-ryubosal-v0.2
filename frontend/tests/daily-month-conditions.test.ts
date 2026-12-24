// 이번 달 패널 조건 줄(docs/17 §52, 2026-12-24) — 12신살 관점의 로또 풀이 한 줄. 대운처럼 일주만으로
// 알 수 없는 조건이 붙는 줄이라 '이런 명식이라면' 칸으로 접힌 영역에만 둔다(요약 칸은 그대로).
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { MonthFlowPanel } from "@/components/daily/MonthFlowPanel";
import type { DailyFlowBrief, DailyMonthStemFlow } from "@/lib/daily-fortune";

const LINE =
  "을해·을묘·을미 일주이고 지금 대운의 지지가 술(戌)인 분이라면, 12신살 풀이에서는 이번 달을 복권 당첨 가능성이 높은 달로 봐요.";
const brief: DailyFlowBrief = {
  headline: "이번 달 결론이에요.",
  quip: null,
  chips: [],
  action: "할 일 한 줄이에요.",
  timeline: [],
  ilju_notes: [],
};
const flow = (conditions: string[] | null | undefined, withBrief = true): DailyMonthStemFlow => ({
  day_stem_ko: "을",
  common: "첫 문장이에요. 둘째 문장이에요.",
  ilju_notes: [{ ilju: "乙亥", ilju_ko: "을해", note: "내 일주 이번 달 줄이에요." }],
  next_preview: null,
  same_group_note: null,
  brief: withBrief ? brief : null,
  conditions,
});
const render = (f: DailyMonthStemFlow) =>
  renderToStaticMarkup(createElement(MonthFlowPanel, { flow: f, myIlju: "乙亥" }));

describe("이번 달 패널 조건 줄", () => {
  it("조건 줄이 있으면 접힌 영역에 '이런 명식이라면' 칸으로 보인다", () => {
    const html = render(flow([LINE]));
    const at = html.indexOf("자세히 보기");
    expect(at).toBeGreaterThan(0);
    expect(html.slice(0, at)).not.toContain("이런 명식이라면"); // 요약 칸에는 없다
    expect(html.slice(at)).toContain("이런 명식이라면");
    expect(html.slice(at)).toContain(LINE);
  });

  it("조건 줄이 없으면(빈 목록·옛 서버 응답) 칸 자체가 없다", () => {
    for (const conditions of [[], null, undefined]) {
      expect(render(flow(conditions))).not.toContain("이런 명식이라면");
    }
  });

  it("요약 칸이 없는 보드에서도 조건 줄은 보인다", () => {
    const html = render(flow([LINE], false));
    expect(html).toContain("이런 명식이라면");
    expect(html).toContain(LINE);
  });
});
