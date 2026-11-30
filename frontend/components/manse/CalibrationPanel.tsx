"use client";

import { useEffect, useState } from "react";
import { InfoTooltip } from "@/components/layout/InfoTooltip";
import { submitCalibration, type FeedbackAnswer } from "@/lib/api";
import {
  CALIB_DOMAINS,
  DOMAIN_OPTIONS,
  EXPERIENCE_GUIDE,
  OVERALL_OPTIONS,
  STATIC_DEFICIENCY_OPTIONS,
  TRAIT_OPTIONS,
  TRANSIT_OPTIONS,
  YONGSIN_EVENT_OPTIONS,
  normalizeEventRating,
  type AnswerMap,
} from "@/lib/calibration";
import { elementLabel, elementStyle } from "@/lib/elements";
import type { CalibrationResult, ManseResult, Profile } from "@/lib/types";
import { ConsensusBadge, GhostOverlay, hourUnknownOf, isHourUnknown } from "./HourUnknown";

const ALL_ELEMENTS = ["木", "火", "土", "金", "水"];

// 이벤트 카테고리 표시 라벨(백엔드 EVENT_CATEGORY_LABEL 미러). affection은 혼인상태 정보가
// 없을 때의 기본값으로 "연애/부부"를 쓴다(이벤트 라벨 자체가 구체적이라 충분).
const CATEGORY_KO: Record<string, string> = {
  career: "직업",
  move: "이동",
  affection: "연애/부부",
  money: "금전",
  health: "건강",
  study: "학업",
};

// 화면에는 한글만 낸다 — 표에 없는 코드는 원값(영문 변수명) 대신 일반 라벨로 대체한다(2026-11-13).
const axisKo: Record<string, string> = {
  eokbu: "억부", johu: "조후", pattern: "격국", disease: "병약", special: "특수격", bridge: "통관",
};
const axisLabel = (axis: string | undefined): string => axisKo[axis ?? ""] ?? "기타";

// 모델 → 판단 축(백엔드 _AXIS_OF 미러). 검증 확정 축 라벨에 사용.
// 모델 키는 "disease_remedy:pyeonin_dosik"처럼 접미가 붙을 수 있어 ':' 앞부분으로 찾는다.
const axisOfModel: Record<string, string> = {
  support_day_master: "eokbu", resource_as_yongsin: "eokbu", output_as_yongsin: "eokbu",
  eokbu_normal: "eokbu", wealth_breaks_resource: "eokbu", officer_controls_peer: "eokbu",
  resource_curbs_output: "eokbu", resource_pattern_officer: "eokbu", food_rescue: "eokbu",
  johu: "johu", pattern_sangsin: "pattern",
  disease_remedy: "disease", dominant_one_element: "special", follow_structure: "special",
  transformation_structure: "special",
  bridge_tonggwan: "bridge",
};
const axisLabelOfModel = (model: string): string =>
  axisLabel(axisOfModel[model.split(":")[0]] ?? "eokbu");

const STATUS_KO: Record<string, string> = {
  calibrated: "확정", probable: "유력", uncertain: "불확실", candidate: "후보(검증 필요)",
};

export function YongsinPanel({
  result,
  calibration,
  confirmedYongsin = null,
  onRedo,
}: {
  result: ManseResult;
  calibration: CalibrationResult | null;
  confirmedYongsin?: string | null;
  onRedo?: () => void;
}) {
  const y = result.yongsin_analysis;
  const statusKo = STATUS_KO;
  // 표시 용신: 이 기기의 검증(calibration) > DB 등록 확정 용신 > 계산 후보.
  // confirmedYongsin은 다른 기기/Wizard로 등록한 경우 교차 복원(검증 없어도 등록값 노출).
  const registered = !calibration && !!confirmedYongsin;
  const yongsin = (calibration?.final_yongsin ?? confirmedYongsin ?? y.final.yongsin) as
    | string
    | null;
  const heesin = (calibration?.final_heesin ?? y.final.heesin) as string | null;
  const gisin = (calibration?.final_gisin ?? y.final.gisin) as string | null;
  const gusin = (calibration?.final_gusin ?? y.final.gusin) as string | null;
  // 한신 = 용/희/기/구에 배정되지 않은 나머지 한 오행.
  const assigned = [yongsin, heesin, gisin, gusin].filter(Boolean) as string[];
  const hansin = ALL_ELEMENTS.find((e) => !assigned.includes(e)) ?? null;
  // 시주 미상 — 12시진 후보에 따라 용희신이 갈리면 '미확정'으로 가린다(사용자가 검증·등록으로
  // 확정한 용신이 있으면 그 값은 유지). 전부 일치하면 뱃지만 붙인다.
  const hu = hourUnknownOf(result);
  const ugUnconfirmed = (hu?.unconfirmed.includes("useful_gods") ?? false) && !calibration && !registered;
  const boxes = (
    <div className="mt-2 grid grid-cols-5 gap-1.5 text-xs">
      <Box label="용신" v={yongsin} />
      <Box label="희신" v={heesin} />
      <Box label="기신" v={gisin} />
      <Box label="구신" v={gusin} />
      <Box label="한신" v={hansin} />
    </div>
  );
  return (
    <section className="rounded-lg border bg-white p-4">
      <h2 className="mb-2 flex items-center text-sm font-semibold">
        용신 후보
        <InfoTooltip text="사주의 균형을 잡아 주는, 가장 필요한 핵심 기운입니다. 먼저 후보로 제시하고 과거 경험과 맞춰 본 뒤 확정합니다. 부족한 오행이 곧 용신은 아닙니다." />
      </h2>
      <p className="flex flex-wrap items-center gap-2 text-sm">
        <span>
          상태:{" "}
          <b>
            {ugUnconfirmed
              ? "미확정(시주 미상)"
              : registered ? "확정(등록됨)" : (statusKo[calibration?.status ?? y.status] ?? "후보(검증 필요)")}
          </b>
        </span>
        {!calibration && !registered && <ConsensusBadge hu={hu} item="useful_gods" />}
      </p>
      {ugUnconfirmed ? (
        <GhostOverlay
          label="미확정 · 시주 미상"
          sub="출생시각에 따라 용희신이 달라져요. 풀이에서는 길흉·보완 색·방향 판단에 쓰지 않아요."
        >
          {boxes}
        </GhostOverlay>
      ) : (
        boxes
      )}
      <p className="mt-2 text-[11px] text-gray-500">
        후보 모델: {y.candidate_models.map((m) => `${m.label}${m.is_auxiliary ? "(보조)" : ""}`).join(" · ")}
      </p>
      {(y.axes ?? []).length > 0 && (
        <p className="mt-1 text-[11px] text-gray-500">
          판단 축(가중치): {y.axes.map((a) => `${axisLabel(a.axis)} ${a.weight}→${a.top_element}`).join(" · ")}
        </p>
      )}
      {calibration?.user_summary && calibration.user_summary.length > 0 && (
        <ul className="mt-2 space-y-1 rounded bg-emerald-50 px-3 py-2 text-[12px] text-emerald-900">
          {calibration.user_summary.map((line, i) => (
            <li key={i}>{line}</li>
          ))}
        </ul>
      )}
      {y.decision_trace && (
        <details className="mt-1 text-[11px] text-gray-600">
          <summary className="cursor-pointer">선정 경로(엔진 근거)</summary>
          <ul className="mt-1 space-y-0.5">
            <li>문제: {y.decision_trace.problem}</li>
            <li>채택: {y.decision_trace.chosen_path}</li>
            {y.decision_trace.heesin_function_ko && (
              <li>희신 기능: {y.decision_trace.heesin_function_ko}</li>
            )}
            {y.decision_trace.axis_conflict && (
              <li>
                축 충돌: 억부 {y.decision_trace.axis_conflict.eokbu} / 조후 {y.decision_trace.axis_conflict.johu}
                {" — "}{y.decision_trace.axis_conflict.resolution}
              </li>
            )}
            {y.decision_trace.rejected.length > 0 && (
              <li>
                기각·강등: {y.decision_trace.rejected.map((r) => `${r.element}(${r.reason_ko ?? "사유 기록 없음"})`).join(" · ")}
              </li>
            )}
            {y.decision_trace.collateral.map((c, i) => (
              <li key={i}>부작용: {c}</li>
            ))}
          </ul>
        </details>
      )}
      {calibration?.selected_model && (
        <details className="mt-1 text-[11px] text-gray-500">
          <summary className="cursor-pointer">판정 근거(자세히)</summary>
          검증 확정 축: {axisLabelOfModel(calibration.selected_model)}
          {calibration.final_yongsin ? `[${elementLabel(calibration.final_yongsin)}]` : ""}
          {" · 피드백 일치율 "}{Math.round(calibration.match_rate * 100)}%
        </details>
      )}
      {calibration && (
        <div className="mt-3 flex items-center justify-between rounded border border-emerald-300 bg-emerald-50 px-3 py-2 text-xs">
          <span className="font-semibold text-emerald-800">답변 반영 완료</span>
          {/* 시주 미상이면 검증 질문을 열지 않으므로 다시 진행 버튼도 내지 않는다. */}
          {onRedo && !isHourUnknown(result) && (
            <button type="button" onClick={onRedo}
              className="rounded border border-gray-300 bg-white px-2.5 py-1 text-gray-700 hover:bg-gray-50">
              검증 다시 진행
            </button>
          )}
        </div>
      )}
    </section>
  );
}

function Box({ label, v }: { label: string; v: string | null }) {
  return (
    <div className="text-center">
      <div className="mb-1 text-[11px] text-gray-400">{label}</div>
      <div className={`rounded border p-2 text-sm font-bold leading-tight ${v ? elementStyle(v) : "border-dashed text-gray-300"}`}>
        {v ? elementLabel(v) : "-"}
      </div>
    </div>
  );
}

export function CalibrationPanel({
  result,
  profile,
  referenceDate,
  timeOptions,
  onResult,
  initialAnswers,
  submitted = false,
  registered = false,
}: {
  result: ManseResult;
  profile: Profile;
  referenceDate: string;
  // 화면에 표시 중인 차트와 같은 시간옵션(균시차 토글 상태)으로 채점하기 위한 전달값.
  timeOptions?: Record<string, unknown>;
  onResult: (r: CalibrationResult, answers: AnswerMap) => void;
  initialAnswers?: AnswerMap;
  submitted?: boolean;
  // DB에 이미 확정 용신이 등록된 상태(이 기기 검증 기록은 없음) — 질문 대신 '등록 완료'를 표시한다.
  registered?: boolean;
}) {
  const questions = result.calibration?.questions ?? [];
  // CAL-P3: 판별 문항(용신 확정에 반영)과 참고 문항(교운·평소·해당 시기·성향 — 채점 비반영)을
  // 나눠, 참고 문항은 접어 둔다(응답 부담·혼동 완화).
  const PROBE_TYPES = new Set([
    "transition_probe", "trait_probe", "static_deficiency_probe", "transit_activation_probe",
  ]);
  const baseQuestions = questions.filter((q) => !PROBE_TYPES.has(q.question_type));
  const probeQuestions = questions.filter((q) => PROBE_TYPES.has(q.question_type));
  const [answers, setAnswers] = useState<AnswerMap>(initialAnswers ?? {});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reverify, setReverify] = useState(false);

  // 저장된 답변이 비동기로 도착하면 1회 복원(사용자 입력 전 복원되므로 안전).
  useEffect(() => {
    if (initialAnswers && Object.keys(initialAnswers).length > 0) {
      setAnswers(initialAnswers);
    }
  }, [initialAnswers]);

  // 제출 완료 시 문항을 접는다(완료 표시·재시도는 위 '용신 후보' 패널에서 처리).
  if (submitted) return null;

  // 시주 미상 — 검증 질문을 열지 않는다(2026-11-28 데굴님 "불필요한 용신 질문도 노출"). 세 기둥만으로
  // 만든 후보를 과거 경험으로 가르는 문항이라, 출생시간이 정해지기 전에는 답을 받아도 확정 근거가
  // 되지 못한다. 이미 등록된 확정 용신은 그대로 두고(표시만), 다시 검증 버튼은 내지 않는다.
  if (isHourUnknown(result)) {
    return (
      <section className="rounded-lg border bg-white p-4">
        <h2 className="mb-1 text-sm font-semibold">용신 검증 질문</h2>
        <p className="text-xs leading-relaxed text-gray-500">
          {registered
            ? "등록된 용신이 있어요. 출생시간이 없는 동안에는 검증 질문을 다시 열지 않아요."
            : "출생시간이 없으면 용신 검증 질문을 열지 않아요. 시간에 따라 용신 후보가 달라질 수 있어, 출생시간을 입력한 뒤에 검증할 수 있어요."}
        </p>
      </section>
    );
  }

  // 이미 DB에 등록된 용신이 있으면 질문 대신 '등록 완료'를 보여준다 — 원하면 다시 검증 가능.
  if (registered && !reverify) {
    return (
      <section className="flex items-center justify-between rounded-lg border border-emerald-300 bg-emerald-50 p-4">
        <span className="text-sm font-semibold text-emerald-800">용신 등록 완료</span>
        <button
          type="button"
          onClick={() => setReverify(true)}
          className="rounded border border-gray-300 bg-white px-2.5 py-1 text-xs text-gray-700 hover:bg-gray-50"
        >
          다시 검증
        </button>
      </section>
    );
  }

  // 문항이 없으면(예: 어린 나이로 과거 운 이력이 부족) 빈 화면 대신 사유를 안내한다.
  if (questions.length === 0) {
    return (
      <section className="rounded-lg border bg-white p-4">
        <h2 className="mb-1 text-sm font-semibold">용신 검증 질문</h2>
        <p className="text-xs text-gray-500">
          검증할 과거 운(運) 기간이 충분하지 않거나 후보 모델이 부족해 용신 검증 질문을
          생성할 수 없습니다.
        </p>
      </section>
    );
  }

  // 응답 수 — 전체 체감·영역·사건 중 하나라도 유의미하게 고르면 응답으로 본다.
  // probe 유형(CAL-P0): trait는 선택지 응답, transition은 영역 칩 선택을 응답으로 본다.
  const isAnswered = (q: (typeof questions)[number]): boolean => {
    const a = answers[q.id];
    if (!a) return false;
    if (q.question_type === "trait_probe") return !!a.trait_response;
    if (q.question_type === "static_deficiency_probe") return !!a.static_response;
    if (q.question_type === "transit_activation_probe") return !!a.transit_response;
    if (q.question_type === "transition_probe") return (a.events ?? []).length > 0;
    if (a.rating && a.rating !== "unknown") return true;
    if (Object.values(a.domain_ratings ?? {}).some((v) => v && v !== "unknown")) return true;
    return Object.values(a.event_ratings ?? {}).some(
      (v) => normalizeEventRating(v) && normalizeEventRating(v) !== "unknown",
    );
  };
  const answeredCount = questions.filter(isAnswered).length;
  const answeredBase = baseQuestions.filter(isAnswered).length;

  const patch = (id: string, next: Partial<AnswerMap[string]>) =>
    setAnswers((a) => {
      const base = a[id] ?? { rating: "unknown", events: [] };
      return { ...a, [id]: { ...base, ...next } };
    });
  const setRating = (id: string, rating: string) => patch(id, { rating });
  const toggleEvent = (id: string, ev: string) => {
    const cur = answers[id]?.events ?? [];
    patch(id, { events: cur.includes(ev) ? cur.filter((e) => e !== ev) : [...cur, ev] });
  };
  const setDomainRating = (id: string, domain: string, rating: string) =>
    patch(id, { domain_ratings: { ...(answers[id]?.domain_ratings ?? {}), [domain]: rating } });
  const setEventRating = (id: string, eventKey: string, rating: string) =>
    patch(id, { event_ratings: { ...(answers[id]?.event_ratings ?? {}), [eventKey]: rating } });
  const setTraitResponse = (id: string, v: string) => patch(id, { trait_response: v });
  const setTraitStatement = (id: string, v: string) => patch(id, { trait_statement: v });
  const setStaticResponse = (id: string, v: string) => patch(id, { static_response: v });
  const setTransitResponse = (id: string, v: string) => patch(id, { transit_response: v });

  const submit = async () => {
    setBusy(true);
    setError(null);
    try {
      const payload: FeedbackAnswer[] = questions.map((q) => ({
        question_id: q.id,
        overall_rating: answers[q.id]?.rating ?? "unknown",
        selected_events: answers[q.id]?.events ?? [],
        event_ratings: answers[q.id]?.event_ratings ?? {},
        domain_ratings: answers[q.id]?.domain_ratings ?? {},
        event_intensity: answers[q.id]?.event_intensity ?? {},
        // trait_probe(CAL-P0)·pair(CAL-P1) — 채점 비반영, 표현 보정용으로만 서버에 전달.
        trait_response: answers[q.id]?.trait_response ?? null,
        trait_statement: answers[q.id]?.trait_statement?.trim() || null,
        static_response: answers[q.id]?.static_response ?? null,
        transit_response: answers[q.id]?.transit_response ?? null,
      }));
      onResult(await submitCalibration(profile, payload, referenceDate, timeOptions), answers);
    } catch (e) {
      setError(e instanceof Error ? e.message : "검증 제출 실패");
    } finally {
      setBusy(false);
    }
  };

  return (
    <section className="rounded-lg border-2 border-gray-300 bg-white p-4">
      <h2 className="mb-1 text-sm font-semibold">용신 검증 질문</h2>
      <p className="mb-3 text-xs text-gray-500">
        아래 해에 실제로 어땠는지 답하면 용신 후보 중 맞는 해석을 확정합니다. 각 문항의
        &lsquo;실제 사건 · 결과&rsquo;만 골라도 충분해요. 기억나지 않으면 &lsquo;잘 모르겠다&rsquo;를
        고르세요(점수에서 제외).
      </p>
      {/* 체감과 결과가 어긋나는 해의 판단 기준(docs/14 §10) — 문항 위에 한 번. */}
      <p className="mb-3 rounded bg-indigo-50 px-2.5 py-2 text-[11px] leading-relaxed text-indigo-800">
        {EXPERIENCE_GUIDE}
      </p>
      <ol className="space-y-4">
        {[...baseQuestions, ...probeQuestions].map((q) => {
          const a = answers[q.id];

          const probeBadge = PROBE_TYPES.has(q.question_type) ? (
            <span className="mb-1 inline-block rounded bg-gray-100 px-1.5 py-0.5 text-[10px] font-medium text-gray-500">
              참고 질문 · 용신 확정에 반영되지 않아요
            </span>
          ) : null;

          // trait_probe(CAL-P0) — 성향 확인: 선택형 고정. 정답 확인이 아니라 표현 보정용이며
          // 용신·점수를 바꾸지 않는다(백엔드 채점 비반영 고정).
          if (q.question_type === "trait_probe") {
            return (
              <li key={q.id} className="rounded border border-dashed p-2.5">
                {probeBadge}
                <p className="text-sm font-medium">{q.question_text}</p>
                <p className="mt-0.5 text-[11px] text-gray-400">
                  답변 스타일을 더 잘 맞추기 위한 확인 질문이에요. 용신이나 운세 점수는
                  바뀌지 않아요.
                </p>
                <div className="mt-2 flex flex-wrap gap-1">
                  {TRAIT_OPTIONS.map((o) => (
                    <button key={o.value} type="button"
                      onClick={() => setTraitResponse(q.id, o.value)}
                      className={`rounded border px-2 py-1 text-[11px] ${
                        a?.trait_response === o.value
                          ? "border-gray-800 bg-gray-800 text-white"
                          : "text-gray-600"
                      }`}>
                      {o.label}
                    </button>
                  ))}
                </div>
                <input type="text" maxLength={80}
                  value={a?.trait_statement ?? ""}
                  onChange={(e) => setTraitStatement(q.id, e.target.value)}
                  placeholder="실제로는 어떤지 한 줄로 남겨 주셔도 좋아요 (선택)"
                  className="mt-2 w-full rounded border px-2 py-1 text-[11px] placeholder:text-gray-300"
                />
              </li>
            );
          }

          // static_deficiency_probe(CAL-P1 A) — 평소 체감: 선택형 고정, 채점 비반영.
          if (q.question_type === "static_deficiency_probe") {
            return (
              <li key={q.id} className="rounded border border-dashed p-2.5">
                {probeBadge}
                <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-700">
                  평소 체감
                </span>
                <p className="mt-1 text-sm font-medium">{q.question_text}</p>
                <p className="mt-0.5 text-[11px] text-gray-400">
                  평소 체감에 가까운 답을 골라주세요. 이 답변은 해석 표현을 더 정확히
                  맞추기 위한 참고용이에요.
                </p>
                <div className="mt-2 flex flex-wrap gap-1">
                  {STATIC_DEFICIENCY_OPTIONS.map((o) => (
                    <button key={o.value} type="button"
                      onClick={() => setStaticResponse(q.id, o.value)}
                      className={`rounded border px-2 py-1 text-[11px] ${
                        a?.static_response === o.value
                          ? "border-gray-800 bg-gray-800 text-white"
                          : "text-gray-600"
                      }`}>
                      {o.label}
                    </button>
                  ))}
                </div>
              </li>
            );
          }

          // transit_activation_probe(CAL-P1 B) — 해당 시기 체감: 연도 앵커형, 채점 비반영.
          if (q.question_type === "transit_activation_probe") {
            return (
              <li key={q.id} className="rounded border border-dashed p-2.5">
                {probeBadge}
                <span className="rounded bg-amber-50 px-1.5 py-0.5 text-[10px] font-medium text-amber-700">
                  해당 시기 체감
                </span>
                <p className="mt-1 text-sm font-medium">{q.question_text}</p>
                {q.period_range && (
                  <p className="mt-0.5 text-[11px] text-gray-400">{q.period_range}</p>
                )}
                <p className="mt-0.5 text-[11px] text-gray-400">
                  해당 해에 실제로 체감된 변화가 있었는지 확인하는 질문이에요. 답변이
                  용신이나 운세 점수를 바꾸지는 않아요.
                </p>
                <div className="mt-2 flex flex-wrap gap-1">
                  {TRANSIT_OPTIONS.map((o) => (
                    <button key={o.value} type="button"
                      onClick={() => setTransitResponse(q.id, o.value)}
                      className={`rounded border px-2 py-1 text-[11px] ${
                        a?.transit_response === o.value
                          ? "border-gray-800 bg-gray-800 text-white"
                          : "text-gray-600"
                      }`}>
                      {o.label}
                    </button>
                  ))}
                </div>
              </li>
            );
          }

          // transition_probe(CAL-P0) — 교운기 회상: 사건 단정 없이 변화 체감만 확인.
          // 응답은 영향 영역 칩(복수)으로 받는다(채점 비반영 — 질문 품질·회상 보조용).
          if (q.question_type === "transition_probe") {
            return (
              <li key={q.id} className="rounded border border-dashed p-2.5">
                {probeBadge}
                <p className="text-sm font-medium">{q.question_text}</p>
                {q.hint && <p className="mt-0.5 text-[11px] text-gray-500">{q.hint}</p>}
                {q.period_range && (
                  <p className="mt-0.5 text-[11px] text-gray-400">{q.period_range}</p>
                )}
                <p className="mt-2 text-[10px] font-medium text-gray-400">
                  변화가 있었던 영역(복수)
                </p>
                <div className="mt-0.5 flex flex-wrap gap-1">
                  {q.options.map((opt) => (
                    <button key={opt} type="button" onClick={() => toggleEvent(q.id, opt)}
                      className={`rounded-full border px-2 py-0.5 text-[10px] ${
                        a?.events?.includes(opt)
                          ? "border-emerald-600 bg-emerald-50"
                          : "text-gray-500"
                      }`}>
                      {opt}
                    </button>
                  ))}
                </div>
              </li>
            );
          }

          return (
            <li key={q.id} className="rounded border p-2.5">
              <p className="text-sm font-medium">{q.question_text}</p>
              {q.hint && <p className="mt-0.5 text-[11px] text-indigo-600">{q.hint}</p>}
              {q.period_range && (
                <p className="mt-0.5 text-[11px] text-gray-400">{q.period_range}</p>
              )}

              {/* ③ 사건별 결과 — 판별 주축이라 맨 앞(CAL-P3). 라벨은 한 줄, 버튼은 아래 줄바꿈 */}
              {q.events && q.events.length ? (
                <>
                  <p className="mt-2 text-[10px] font-medium text-gray-400">그 해 실제 사건 · 결과</p>
                  <p className="text-[10px] text-gray-400">
                    결과 기준으로 골라 주세요 · 힘들었지만 얻은 게 있었다 = 과정은 힘들어도 남은 게 있음 · 그런 일
                    없었다 = 사건 자체가 없었음 · 아직 판단 어렵다 = 기억이 흐림
                  </p>
                  <ul className="mt-0.5 space-y-2">
                    {q.events.map((ev) => {
                      const cur = normalizeEventRating(a?.event_ratings?.[ev.event_key]);
                      return (
                        <li key={ev.event_key}>
                          <div className="text-[13px]">
                            {ev.label}
                            <span className="ml-1 rounded bg-gray-100 px-1 py-0.5 text-[10px] text-gray-400">
                              {CATEGORY_KO[ev.category] ?? "기타"}
                            </span>
                          </div>
                          <div className="mt-0.5 flex flex-wrap gap-1">
                            {YONGSIN_EVENT_OPTIONS.map((o) => (
                              <button key={o.value} type="button"
                                onClick={() => setEventRating(q.id, ev.event_key, o.value)}
                                className={`rounded border px-2 py-1 text-[11px] ${
                                  cur === o.value ? "border-gray-800 bg-gray-800 text-white" : "text-gray-500"
                                }`}>
                                {o.label}
                              </button>
                            ))}
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                </>
              ) : (
                <>
                  <p className="mt-2 text-[10px] font-medium text-gray-400">영향 영역(복수)</p>
                  <div className="mt-0.5 flex flex-wrap gap-1">
                    {q.options.map((opt) => (
                      <button key={opt} type="button" onClick={() => toggleEvent(q.id, opt)}
                        className={`rounded-full border px-2 py-0.5 text-[10px] ${
                          a?.events?.includes(opt) ? "border-emerald-600 bg-emerald-50" : "text-gray-500"
                        }`}>
                        {opt}
                      </button>
                    ))}
                  </div>
                </>
              )}

              {/* ① 그 해 전체 체감(7상태) */}
              <p className="mt-2 text-[10px] font-medium text-gray-400">그 해 전체 체감</p>
              <div className="mt-0.5 flex flex-wrap gap-1">
                {OVERALL_OPTIONS.map((r) => (
                  <button key={r.value} type="button" onClick={() => setRating(q.id, r.value)}
                    className={`rounded border px-2 py-0.5 text-[11px] ${
                      a?.rating === r.value ? "border-gray-800 bg-gray-800 text-white" : "text-gray-600"
                    }`}>
                    {r.label}
                  </button>
                ))}
              </div>

              {/* ② 영역별 체감(5상태) — 선택 입력(접힘, CAL-P3): 답하면 판별에 더 반영된다 */}
              <details className="mt-2">
                <summary className="cursor-pointer text-[11px] text-gray-500">
                  더 자세히 답하기 — 영역별 체감(선택)
                </summary>
                <div className="mt-1 space-y-2">
                  {CALIB_DOMAINS.map((dom) => {
                    const cur = a?.domain_ratings?.[dom.key];
                    return (
                      <div key={dom.key}>
                        <span className="text-[12px] text-gray-600">{dom.label}</span>
                        <div className="mt-0.5 flex flex-wrap gap-1">
                          {DOMAIN_OPTIONS.map((o) => (
                            <button key={o.value} type="button"
                              onClick={() => setDomainRating(q.id, dom.key, o.value)}
                              className={`rounded border px-2 py-1 text-[11px] ${
                                cur === o.value ? "border-indigo-600 bg-indigo-600 text-white" : "text-gray-500"
                              }`}>
                              {o.label}
                            </button>
                          ))}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </details>
            </li>
          );
        })}
      </ol>
      {error && <p className="mt-2 text-xs text-red-600">{error}</p>}
      <button type="button" onClick={submit} disabled={busy}
        className="mt-3 w-full rounded bg-gray-900 py-2 text-white disabled:bg-gray-400">
        {busy ? "검증 중…" : "검증 제출"}
      </button>
      <p className="mt-1 text-center text-[11px] text-gray-400">
        판별 문항 {answeredBase}/{baseQuestions.length}개 응답
        {probeQuestions.length > 0 && ` · 참고 질문 ${answeredCount - answeredBase}/${probeQuestions.length}`}
        {answeredBase === 0 && " · 판별 문항을 하나도 답하지 않으면 확정되지 않아요"}
      </p>
    </section>
  );
}
