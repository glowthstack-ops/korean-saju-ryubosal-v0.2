// 오늘의 운세 일주 성향 카드(docs/17 §41·§51) — 카드 아래 '이 일주는 이런 사람'.
// 2026-12-16(§51, 데굴님 "일주별 특징이 고정되지 않고 돌려쓰는 것 같은 느낌"): 그 일주만의 성향 세 문장이
// 늘 보이고, 상황별 줄·놀림·대하는 법은 '더 보기'로 접는다. 날짜로 돌리는 한 줄은 없다.
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import { DailyFortuneCard } from "@/components/daily/DailyFortuneCard";
import type { DailyIljuFortune, DailyIljuScene } from "@/lib/daily-fortune";

const fortune: DailyIljuFortune = {
  ilju: "己亥",
  ilju_ko: "기해",
  day_stem_ko: "기",
  headline: "오늘의 제안 문장이에요.",
  headline_event_key: "k1",
  events: [
    { slot: "good", event_key: "k1", domain: "work", probability: 70, phrase: "사건 하나예요." },
    { slot: "caution", event_key: "k2", domain: "money", probability: 40, phrase: "사건 둘이에요." },
    { slot: "support", event_key: "k3", domain: "people", probability: 55, phrase: "사건 셋이에요." },
  ],
  lucky_place: { place_key: "p", name: "동네 서점", phrase: "장소 문장이에요." },
  lotto_phrase: null,
  love_line: null,
  advice: null,
  polished: false,
};
const scene: DailyIljuScene = {
  ilju: "己亥",
  traits: [
    "해낸 일을 말하고 싶어도 참고 공을 남에게 돌려요.",
    "느긋하게 지내다가 꼭 해야 할 때는 실속 있게 해내요.",
    "많이 번 달에도 평소만큼만 써요.",
  ],
  situations: [
    { kind: "crisis", text: "적당히 일하고 적당히 숨어서 끝까지 남아요." },
    { kind: "group", text: "따르는 사람이 많아서 손잡는 편이 빠른 상대예요." },
    { kind: "bond", text: "틀어박혀 지내는 때와 어울리는 때가 번갈아 와요." },
  ],
  teases: ["덕분이라는 말을 누구보다 자연스럽게 하는 사람."],
  how_to_treat: "해 둔 일을 알아봐 주면 좋아요.",
};
const card = (s: DailyIljuScene | null | undefined) =>
  renderToStaticMarkup(createElement(DailyFortuneCard, { fortune, scene: s }));
/** '더 보기' 앞(늘 보이는 영역)과 뒤(접힌 영역)로 나눈다. */
const parts = (html: string) => {
  const at = html.indexOf("더 보기");
  return { top: at < 0 ? html : html.slice(0, at), folded: at < 0 ? "" : html.slice(at) };
};

describe("일주 성향 카드", () => {
  it("성향 세 문장이 순서대로 늘 보이고, 상황별 줄·놀림·대하는 법은 접힌 영역에 있다", () => {
    const { top, folded } = parts(card(scene));
    expect(top).toContain("이 일주는 이런 사람");
    const at = scene.traits.map((line) => top.indexOf(line));
    expect(at.every((n) => n >= 0)).toBe(true);
    expect(at).toEqual([...at].sort((a, b) => a - b));
    for (const row of scene.situations) {
      expect(top).not.toContain(row.text);
      expect(folded).toContain(row.text);
    }
    expect(top).not.toContain(scene.teases[0]);
    expect(folded).toContain(scene.teases[0]);
    expect(folded).toContain("이렇게 대해 주세요");
    expect(folded).toContain(scene.how_to_treat as string);
    expect(folded).not.toContain("open"); // 기본 닫힘
  });

  it("상황별 줄은 급할 때 → 무리 안에서 → 가까운 사람에게 머리말을 붙여 보인다", () => {
    const { folded } = parts(card(scene));
    const at = ["급할 때", "무리 안에서", "가까운 사람에게"].map((label) => folded.indexOf(label));
    expect(at.every((n) => n >= 0)).toBe(true);
    expect(at).toEqual([...at].sort((a, b) => a - b));
    expect(folded.indexOf("급할 때")).toBeLessThan(folded.indexOf(scene.situations[0].text));
    expect(folded.indexOf("한마디로")).toBeGreaterThan(folded.indexOf(scene.situations[2].text));
  });

  it("오늘의 제안·사건 뒤, 카드 맨 아래에 온다", () => {
    const html = card(scene);
    expect(html.indexOf("오늘의 제안")).toBeLessThan(html.indexOf("이 일주는 이런 사람"));
    expect(html.indexOf("행운의 장소")).toBeLessThan(html.indexOf("이 일주는 이런 사람"));
  });

  it("반례 — 성향 카드가 없는 응답(구 서버)은 그 영역을 그리지 않는다", () => {
    for (const s of [null, undefined]) {
      const html = card(s);
      expect(html).not.toContain("이 일주는 이런 사람");
      expect(html).not.toContain("더 보기");
      expect(html).toContain("오늘의 제안 문장이에요.");
    }
  });

  it("반례 — 성향 문장 칸이 없는 옛 모양 응답이 와도 멈추지 않고 그 영역만 뺀다", () => {
    const old = { ilju: "己亥", line: "옛 한 줄이에요.", kind: "scene", more: ["옛 줄."] };
    const html = card(old as unknown as DailyIljuScene);
    expect(html).not.toContain("이 일주는 이런 사람");
    expect(html).not.toContain("옛 한 줄이에요.");
    expect(html).toContain("오늘의 제안 문장이에요.");
  });

  it("반례 — 접을 내용이 하나도 없으면 '더 보기'를 두지 않는다", () => {
    const html = card({ ...scene, situations: [], teases: [], how_to_treat: null });
    expect(html).toContain(scene.traits[0]);
    expect(html).not.toContain("더 보기");
  });

  it("놀림 줄이 없는 일주는 '한마디로' 머리말을 두지 않고, 대하는 법이 없으면 그 줄도 없다", () => {
    const { folded } = parts(card({ ...scene, teases: [], how_to_treat: null }));
    expect(folded).toContain(scene.situations[0].text);
    expect(folded).not.toContain("한마디로");
    expect(folded).not.toContain("이렇게 대해 주세요");
  });
});
