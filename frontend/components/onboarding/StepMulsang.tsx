"use client";

// [물상해석] 직업(상태 8종 + 분야 O01~O20)·거주 지역·혼인상태. 전 필드 선택(스킵 가능, 설정에서 편집).
// docs/11 3장 닫힌 분류만 사용. 부재로 기능을 차단하지 않는다.
// 혼인·직업 입력 블록(MaritalField·OccupationField)은 등록 화면의 '선택 입력'과 함께 쓴다.

import {
  EMPLOYMENT_FORMS_BY_STATUS,
  MARITAL_STATUSES,
  OCCUPATIONS,
  OCCUPATION_DETAIL_MAX,
  OCCUPATION_STATUSES,
  WORKING_STATUSES,
  displayOccupationStatus,
  needsStatusReselect,
  withOccupationStatus,
} from "@/lib/onboarding-constants";
import type { ExtendedProfile } from "@/lib/types";

interface Props {
  value: ExtendedProfile;
  onChange: (v: ExtendedProfile) => void;
}

/**
 * 현재 하는 일 — 상태 칩 8종(1차). 일하는 상태(직장인·공무원·사업·프리랜서)를 고르면 분야와
 * 한 줄 직무(자유 기술 30자)·고용형태를 이어서 묻는다(모두 선택). 등록 화면·물상 해석·설정이 같은 입력을 쓴다.
 * 상태는 사건 종류 분기(재직자 취업→승진·이직, 구직자 이직→취업 등)에, 분야는 서술 맥락에 쓰인다.
 */
export function OccupationField({ value, onChange }: Props) {
  const occ = value.occupation ?? null;
  const status = displayOccupationStatus(occ);
  const working = status !== null && WORKING_STATUSES.includes(status);
  // 상태 필드 도입 전 저장분: 상태를 못 읽어도 분야가 있으면 분야 칸은 보여 준다.
  const legacyCategoryOnly = status === null && !!occ?.category_id && !needsStatusReselect(occ);
  const forms = status ? (EMPLOYMENT_FORMS_BY_STATUS[status] ?? []) : [];

  return (
    <div>
      <span className="mb-1 block font-medium">현재 하는 일</span>
      <div className="flex flex-wrap gap-2">
        {OCCUPATION_STATUSES.map((o) => {
          const active = status === o.key;
          return (
            <button
              key={o.key}
              type="button"
              aria-pressed={active}
              onClick={() => onChange({ ...value, occupation: withOccupationStatus(occ, o.key) })}
              className={`rounded-full border px-3 py-1 ${
                active ? "border-gray-800 bg-gray-800 text-white" : "bg-white text-gray-600"
              }`}
            >
              {o.label}
            </button>
          );
        })}
      </div>
      {needsStatusReselect(occ) && (
        <p className="mt-1.5 text-xs text-amber-600">
          예전 분류(주부/무직/구직/은퇴)로 저장돼 있어요. 지금 상태를 하나 골라 주세요.
        </p>
      )}

      {(working || legacyCategoryOnly) && occ && (
        <div className="mt-2 space-y-2">
          <select
            aria-label="분야"
            value={occ.category_id ?? ""}
            onChange={(e) => {
              const next = { ...occ, category_id: e.target.value || null };
              // 상태도 분야도 없으면 직업 입력이 아니다 — 서버 규격대로 null 로 보낸다.
              onChange({ ...value, occupation: next.status || next.category_id ? next : null });
            }}
            className="w-full rounded border bg-white px-2 py-1.5"
          >
            <option value="">분야(선택)</option>
            {OCCUPATIONS.map((o) => (
              <option key={o.id} value={o.id}>
                {o.label}
              </option>
            ))}
          </select>
          <p className="text-xs text-gray-400">
            회사 업종이 아니라 본인이 하는 일 기준으로 골라 주세요. (예: IT 회사의 디자이너 → 디자인)
          </p>
          <input
            aria-label="하는 일 한 줄"
            value={occ.detail ?? ""}
            onChange={(e) =>
              onChange({ ...value, occupation: { ...occ, detail: e.target.value || null } })
            }
            // 등록 화면에서는 이 칸이 사주 입력 폼 안에 있다 — Enter 가 폼 제출(첫 이동 버튼)로
            // 이어지지 않게 막는다.
            onKeyDown={(e) => {
              if (e.key === "Enter") e.preventDefault();
            }}
            maxLength={OCCUPATION_DETAIL_MAX}
            placeholder="하는 일을 한 줄로(선택) 예: AI 서비스 PO, 백엔드 개발자"
            className="w-full rounded border bg-white px-2 py-1.5"
          />
          {forms.length > 0 && (
            <select
              aria-label="고용형태"
              value={occ.employment_form ?? ""}
              onChange={(e) =>
                onChange({
                  ...value,
                  occupation: {
                    ...occ,
                    employment_form: (e.target.value || null) as typeof occ.employment_form,
                  },
                })
              }
              className="w-full rounded border bg-white px-2 py-1.5"
            >
              <option value="">고용형태(선택)</option>
              {forms.map((f) => (
                <option key={f} value={f}>
                  {f}
                </option>
              ))}
            </select>
          )}
        </div>
      )}
    </div>
  );
}

/** 현재 혼인 상태(7종 칩). 선택된 칩을 다시 누르면 해제(null). */
export function MaritalField({ value, onChange }: Props) {
  return (
    <div>
      <span className="mb-1 block font-medium">현재 혼인 상태</span>
      <div className="flex flex-wrap gap-2">
        {MARITAL_STATUSES.map((m) => {
          const active = value.marital_status === m;
          return (
            <button
              key={m}
              type="button"
              aria-pressed={active}
              onClick={() => onChange({ ...value, marital_status: active ? null : m })}
              className={`rounded-full border px-3 py-1 ${
                active ? "border-gray-800 bg-gray-800 text-white" : "bg-white text-gray-600"
              }`}
            >
              {m}
            </button>
          );
        })}
      </div>
    </div>
  );
}

export function StepMulsang({ value, onChange }: Props) {
  const res = value.residence ?? null;

  return (
    <div className="space-y-5 text-sm">
      <OccupationField value={value} onChange={onChange} />

      <div>
        <span className="mb-1 block font-medium">현재 거주 지역</span>
        <input
          value={res?.region ?? ""}
          onChange={(e) =>
            onChange({
              ...value,
              residence: e.target.value ? { region: e.target.value } : null,
            })
          }
          placeholder="예: 서울특별시 강남구 (택일·방위 질문에 사용)"
          className="w-full rounded border px-2 py-1.5"
        />
      </div>

      <MaritalField value={value} onChange={onChange} />

      <p className="text-xs text-gray-400">
        입력하지 않아도 모든 기능을 이용할 수 있어요. 하는 일·혼인 상태는 테마사주와 AI 채팅상담에서
        사건을 지금 상황에 맞게 읽는 데 쓰이고, 거주 지역은 택일·방위 질문에 쓰여요.
      </p>
    </div>
  );
}
