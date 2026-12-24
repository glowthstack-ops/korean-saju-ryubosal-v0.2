// 오늘의 운세 올해·이번 달 패널 요약 구조(docs/17 §39, 2026-11-28 데굴님 "한눈에 들어오지 않게
// 무리하게 글자수만 늘려둔 느낌") — 위쪽은 결론·한마디·세 칸, 종전 문장은 '자세히 보기'로 접는다.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { splitSentences } from "@/components/daily/FlowBrief";
import { MonthFlowPanel } from "@/components/daily/MonthFlowPanel";
import { YearFlowPanel } from "@/components/daily/YearFlowPanel";
import type { DailyFlowBrief, DailyMonthStemFlow, DailyYearStemFlow } from "@/lib/daily-fortune";

const chips = [
  { axis: "일", good: "자격·계약이 풀려요", watch: "기대면 결정권 넘어가요" },
  { axis: "몸", good: "쉬면 채워져요", watch: "버티면 더 길게 누워요" },
  { axis: "사람", good: "거리 두면 정리돼요", watch: "의심 커지면 끊겨요" },
];
const yearBrief: DailyFlowBrief = {
  headline: "하던 일이 멈춰 서는 해예요.",
  quip: "쉬는 것도 준비예요.",
  chips,
  timeline: ["가장 센 때는 5~7월이었어요.", "8월부터는 다시 움직이는 흐름이에요."],
  ilju_notes: [{ ilju: "己未", ilju_ko: "기미", note: "올해는 내 자리에 사람이 붙는 해예요." }],
};
const yearFlow = (brief: DailyFlowBrief | null): DailyYearStemFlow => ({
  day_stem_ko: "기",
  tone: "하던 일이 멈춰 서는 해예요. 긴 본문 둘째 문장이에요.",
  emphasis: "강조 문장이에요.",
  points: ["포인트 하나예요."],
  phase: ["연내 구간 문장이에요."],
  span: "여러 해 흐름 문장이에요.",
  ilju_notes: [
    { ilju: "己未", ilju_ko: "기미", note: "기미 전체 줄이에요." },
    { ilju: "己亥", ilju_ko: "기해", note: "해당 없음 줄이에요." },
  ],
  conditions: ["조건 줄이에요."],
  brief,
});
const monthFlow = (brief: DailyFlowBrief | null): DailyMonthStemFlow => ({
  day_stem_ko: "기",
  common: "첫 문장이에요. 둘째 문장이에요. 셋째 문장이에요.",
  ilju_notes: [{ ilju: "己亥", ilju_ko: "기해", note: "내 일주 이번 달 줄이에요." }],
  next_preview: null,
  same_group_note: null,
  brief,
});
const year = (brief: DailyFlowBrief | null, myIlju: string | null) =>
  renderToStaticMarkup(
    createElement(YearFlowPanel, { flow: yearFlow(brief), myIlju, yearLabel: "병오년" }),
  );
const month = (brief: DailyFlowBrief | null, myIlju: string | null) =>
  renderToStaticMarkup(createElement(MonthFlowPanel, { flow: monthFlow(brief), myIlju }));
/** '자세히 보기' 앞(늘 보이는 영역)과 뒤(접힌 영역)로 나눈다. */
const parts = (html: string) => {
  const at = html.indexOf("자세히 보기");
  return { top: at < 0 ? html : html.slice(0, at), folded: at < 0 ? "" : html.slice(at) };
};

describe("올해의 흐름 패널", () => {
  it("위쪽에는 결론·한마디·세 칸·시기만, 종전 문장은 접힌 영역에 있다", () => {
    const { top, folded } = parts(year(yearBrief, null));
    expect(top).toContain("하던 일이 멈춰 서는 해예요.");
    expect(top).toContain("쉬는 것도 준비예요.");
    for (const c of chips) expect(top).toContain(c.good);
    expect(top).toContain("가장 센 때는 5~7월이었어요.");
    for (const hidden of ["긴 본문 둘째 문장", "강조 문장", "여러 해 흐름 문장", "조건 줄"]) {
      expect(top).not.toContain(hidden);
      expect(folded).toContain(hidden);
    }
    // 접힌 영역은 기본으로 닫혀 있다(자세히 보기 details 에 open 이 없다).
    expect(year(yearBrief, null)).toMatch(/<details class="mt-3 border-t pt-3"><summary/);
  });

  it("내 일주 줄은 올해와 걸리는 일주에만 위쪽에 나온다", () => {
    expect(parts(year(yearBrief, "己未")).top).toContain("올해는 내 자리에 사람이 붙는 해예요.");
    // 반례: 걸리는 것이 없는 일주는 위쪽에 줄이 없다('해당 없음' 문구가 자리만 차지했다).
    const none = parts(year(yearBrief, "己亥"));
    expect(none.top).not.toContain("내 일주");
    expect(none.folded).toContain("해당 없음 줄이에요.");
  });

  it("요약이 없는 보드는 종전처럼 펼쳐 그린다", () => {
    const html = year(null, null);
    expect(html).not.toContain("자세히 보기");
    expect(html).toContain("긴 본문 둘째 문장");
  });
});

describe("이번 달 흐름 패널", () => {
  const brief: DailyFlowBrief = {
    headline: "좋은 기회가 와도 경쟁자가 함께 생길 수 있어요.",
    quip: "이번 달의 나: '내가 할게'를 하루에 세 번쯤 말해요.",
    chips,
    action: "함께하는 일은 역할과 몫부터 정하고 시작하세요.",
  };

  it("위쪽에는 결론·한마디·세 칸·할 일·내 일주, 종전 문단은 문장 단위로 접힌다", () => {
    const { top, folded } = parts(month(brief, "己亥"));
    expect(top).toContain(brief.headline);
    expect(top).toContain("함께하는 일은 역할과 몫부터 정하고 시작하세요.");
    expect(top).toContain("내 일주 이번 달 줄이에요.");
    expect(top).not.toContain("둘째 문장이에요.");
    // 한 문단이던 공통 흐름이 문장마다 한 줄이 된다.
    expect(folded.match(/· (첫|둘째|셋째) 문장이에요\./g)?.length).toBe(3);
  });

  it("요약이 없는 보드는 종전 한 문단 그대로다", () => {
    const html = month(null, "己亥");
    expect(html).not.toContain("자세히 보기");
    expect(html).toContain("첫 문장이에요. 둘째 문장이에요. 셋째 문장이에요.");
  });
});

describe("문장 나누기", () => {
  it("마침표 뒤 공백에서만 나눈다", () => {
    expect(splitSentences("가요. 나요! 다요? 라요.")).toEqual(["가요.", "나요!", "다요?", "라요."]);
    expect(splitSentences("5~7월이에요.")).toEqual(["5~7월이에요."]);
    expect(splitSentences("")).toEqual([]);
  });
});

// 운 천간 역할 한 줄(docs/17 §53, 2026-12-24) — 같은 정재도 戊 일간에게는 癸, 己 일간에게는 壬이라
// 결론 줄 아래 한 줄이 일간마다 다르다. 구 서버 응답(필드 없음)은 종전 그대로다.
describe("운 천간 역할 줄", () => {
  const ROLE = "정해진 수입이 굵은 줄기로 들어와요.";
  it("결론 줄과 한마디 사이, 늘 보이는 영역에 나온다", () => {
    for (const html of [
      year({ ...yearBrief, stem_role: ROLE }, null),
      month({ ...yearBrief, stem_role: ROLE, action: "할 일이에요." }, null),
    ]) {
      const { top, folded } = parts(html);
      expect(top).toContain(ROLE);
      expect(folded).not.toContain(ROLE);
      expect(top.indexOf(yearBrief.headline)).toBeLessThan(top.indexOf(ROLE));
      expect(top.indexOf(ROLE)).toBeLessThan(top.indexOf(yearBrief.quip as string));
    }
  });
  it("필드가 없거나 비면 줄을 만들지 않는다", () => {
    const base = year(yearBrief, null);
    expect(year({ ...yearBrief, stem_role: null }, null)).toBe(base);
    expect(year({ ...yearBrief, stem_role: "" }, null)).toBe(base);
    expect(year({ ...yearBrief, stem_role: ROLE }, null)).not.toBe(base);
  });
});

// 천간 줄(docs/17 §53 2층, 2026-12-24) — 일간이 운 천간과 합하거나 충하는 기간에만 접힌 영역에
// 두 문장이 나온다. 구 서버 응답(필드 없음)은 종전 그대로다.
describe("천간 줄", () => {
  const LINE = "올해는 밖에서 오는 압박이 내 뜻과 정면으로 부딪치는 해예요. 지킬 한 가지만 지키세요.";
  it("올해·이번 달 패널 모두 접힌 영역에만 나온다", () => {
    for (const html of [
      renderToStaticMarkup(
        createElement(YearFlowPanel, {
          flow: { ...yearFlow(yearBrief), stem_relation: LINE },
          myIlju: null,
        }),
      ),
      renderToStaticMarkup(
        createElement(MonthFlowPanel, {
          flow: { ...monthFlow(yearBrief), stem_relation: LINE },
          myIlju: null,
        }),
      ),
    ]) {
      const { top, folded } = parts(html);
      expect(top).not.toContain(LINE);
      expect(folded).toContain(LINE);
    }
  });
  it("필드가 없거나 비면 줄을 만들지 않는다", () => {
    const base = month(yearBrief, null);
    for (const value of [null, "", undefined]) {
      const html = renderToStaticMarkup(
        createElement(MonthFlowPanel, {
          flow: { ...monthFlow(yearBrief), stem_relation: value },
          myIlju: null,
        }),
      );
      expect(html).toBe(base);
    }
  });
});

// 운 기둥 안의 쌍(docs/17 §53 3층, 2026-12-24) — 같은 결론 줄을 받는 일간이라도 천간과 지지가
// 이어지는 모양은 일간 오행마다 다르다. 접힌 영역에 한 줄, 구 서버 응답(필드 없음)은 종전 그대로다.
describe("운 기둥 안의 쌍 줄", () => {
  const SHAPE = "다듬어 낸 결과물이 여러 곳으로 흘러 돈이 돼요.";
  it("올해·이번 달 패널 모두 접힌 영역에만 나온다", () => {
    for (const html of [
      renderToStaticMarkup(
        createElement(YearFlowPanel, {
          flow: { ...yearFlow(yearBrief), pair_shape: SHAPE },
          myIlju: null,
        }),
      ),
      renderToStaticMarkup(
        createElement(MonthFlowPanel, {
          flow: { ...monthFlow(yearBrief), pair_shape: SHAPE },
          myIlju: null,
        }),
      ),
    ]) {
      const { top, folded } = parts(html);
      expect(top).not.toContain(SHAPE);
      expect(folded).toContain(SHAPE);
    }
  });
  it("필드가 없거나 비면 줄을 만들지 않는다", () => {
    const base = year(yearBrief, null);
    for (const value of [null, "", undefined]) {
      const html = renderToStaticMarkup(
        createElement(YearFlowPanel, {
          flow: { ...yearFlow(yearBrief), pair_shape: value },
          myIlju: null,
          yearLabel: "병오년",
        }),
      );
      expect(html).toBe(base);
    }
  });
});
