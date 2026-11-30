// 오늘의 운세 일주 장면 한마디(docs/17 §41, 2026-12-01 데굴님 "일주 장면은 오늘의 운세에도 사용할께") —
// 카드 아래 '이 일주는 이런 사람' 한 줄만 늘 보이고, 나머지 줄·대하는 법은 '더 보기'로 접는다.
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
  line: "일을 조용히 해 놓고 공은 주변에 돌려요.",
  kind: "scene",
  more: ["제 몫을 말하고 싶은 마음을 눌러 두는 일이 많아요.", "'다 팀장님 덕분이죠'를 자연스럽게 하는 쪽."],
  how_to_treat: "해 둔 일을 알아봐 주면 좋아요.",
};
const card = (s: DailyIljuScene | null | undefined) =>
  renderToStaticMarkup(createElement(DailyFortuneCard, { fortune, scene: s }));
/** '더 보기' 앞(늘 보이는 영역)과 뒤(접힌 영역)로 나눈다. */
const parts = (html: string) => {
  const at = html.indexOf("더 보기");
  return { top: at < 0 ? html : html.slice(0, at), folded: at < 0 ? "" : html.slice(at) };
};

describe("일주 장면 한마디", () => {
  it("한 줄만 늘 보이고 나머지 줄과 대하는 법은 접힌 영역에 있다", () => {
    const { top, folded } = parts(card(scene));
    expect(top).toContain("이 일주는 이런 사람");
    expect(top).toContain(scene.line);
    expect(top).not.toContain(scene.more[0]);
    expect(folded).toContain(scene.more[0]);
    expect(folded).toContain("를 자연스럽게 하는 쪽."); // 따옴표는 HTML 로 바뀌어 나온다
    expect(folded).toContain("이렇게 대해 주세요");
    expect(folded).toContain(scene.how_to_treat as string);
    expect(folded).not.toContain("open"); // 기본 닫힘
  });

  it("오늘의 제안·사건 뒤, 카드 맨 아래에 온다", () => {
    const html = card(scene);
    expect(html.indexOf("오늘의 제안")).toBeLessThan(html.indexOf("이 일주는 이런 사람"));
    expect(html.indexOf("행운의 장소")).toBeLessThan(html.indexOf("이 일주는 이런 사람"));
  });

  it("반례 — 한마디가 없는 응답(구 서버)은 그 영역을 그리지 않는다", () => {
    for (const s of [null, undefined]) {
      const html = card(s);
      expect(html).not.toContain("이 일주는 이런 사람");
      expect(html).not.toContain("더 보기");
      expect(html).toContain("오늘의 제안 문장이에요.");
    }
  });

  it("반례 — 나머지 줄도 대하는 법도 없으면 '더 보기'를 두지 않는다", () => {
    const html = card({ ...scene, more: [], how_to_treat: null });
    expect(html).toContain(scene.line);
    expect(html).not.toContain("더 보기");
  });

  it("대하는 법이 없는 일주는 나머지 줄만 접어 둔다", () => {
    const { folded } = parts(card({ ...scene, how_to_treat: null }));
    expect(folded).toContain(scene.more[0]);
    expect(folded).not.toContain("이렇게 대해 주세요");
  });
});
