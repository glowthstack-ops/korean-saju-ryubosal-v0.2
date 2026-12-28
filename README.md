# 류보살 v2 (Ryubosal v2)

LLM에 의존하지 않는 **결정론적 만세력 엔진**을 기반으로 한 사주 서비스 v2. v1 리팩터링이
아니라 별도 도메인·별도 계산 엔진으로 구축하는 Greenfield 시스템이다. 구현 기준은
[`doc/v2_1/`](doc/) 의 v2.1 명세이며, 권장 순서는
[`saju_v2_engine_document_index.md`](doc/v2_1/saju_v2_engine_document_index.md) 를 따른다.
작업 이력은 [`doc/WORKLOG.md`](doc/WORKLOG.md) 에 단계별로 기록한다.

## 서비스 구성 (모노레포)

```
saju_v2/
  backend/      # ✅ 결정론적 만세력 계산 엔진 + API (Python/FastAPI)
  frontend/     # ✅ 서비스 #1: 만세력 + 간지달력 페이지뷰 웹 (Next.js/TS)
  doc/          # v2.1 명세 번들 + 작업 이력 (전체 서비스 공통 기준)
```

> 서비스 #1 = 페이지뷰/광고 수익형(만세력·대운/세운/월운·간지달력)이 구현되어 있다.
> 서비스 #2(대화형 LLM 사주), 어드민 등은 후속 마일스톤이다.

## 개발 서버 (한 번에)

```bash
./scripts/dev.sh   # 백엔드(:8000) + 프론트(:3000) 동시 기동 → http://localhost:3000
```

수동 실행은 아래 백엔드/프론트 섹션 참고. 프론트 API 주소는 `frontend/.env.local`
(`NEXT_PUBLIC_API_BASE`, 예시는 `frontend/.env.example`)로 바꿀 수 있다.

인프라(DB·캐시)는 `docker compose up -d` 로 기동한다:

- `saju-v2-db`(:15432) — PostgreSQL. `.env`의 `SAJU_V2_DATABASE_URL` 필요.
- `saju-v2-redis`(:16379) — 일주별 오늘의 운세 휘발성 TTL 캐시. `.env`의
  `SAJU_V2_REDIS_URL=redis://localhost:16379/0` 필요(미설정 시 해당 기능만 503).
  Redis 없이 로컬 단일 워커로 볼 때는 `SAJU_DAILY_FORTUNE_MEMORY_CACHE=1` 로 대체 가능.
  운영에서 익일 선생성·LLM 교정을 켜려면 `SAJU_DAILY_FORTUNE_PREGEN=1`(기본 off).

## 프론트엔드 (서비스 #1)

Next.js App Router. 만세력은 클라이언트 렌더(개인정보는 IndexedDB에 Web Crypto로 암호화 저장,
서버 미저장), 간지달력은 SSR(SEO). 계산은 모두 백엔드 API 호출.

```bash
cd frontend
npm install
NEXT_PUBLIC_API_BASE=http://localhost:8000 npm run dev   # 백엔드와 함께 기동
npm test && npm run build
```

## 백엔드

만세력 계산 엔진(시간보정·원국·세력분석·구조작용·격국·용신·운·신살·검증 루프)과
FastAPI 서버. 상세는 [`backend/README.md`](backend/README.md) 참고.

```bash
cd backend
pip install -e ".[dev]"
python scripts/generate_solar_terms.py     # 절기 테이블 생성 (1회)
pytest                                      # 단위·회귀·통합 테스트
uvicorn saju_api.main:app --reload         # API 기동
```

### (선택) Intent 유사도 보조 분류기

규칙 파서가 모호할 때 의도(domain/event)를 보조 추정하는 contextual 임베딩 분류기(CPU·무API,
torch-free 런타임). **미설치/모델 부재여도 서버는 정상 기동**하며 분류기만 비활성된다(규칙 파서만 동작).
fresh clone에는 모델(110MB, git 미추적)이 없으므로 활성화하려면 아래 1회 빌드가 필요하다.

```bash
# 런타임 의존성(추론 전용 — onnxruntime + tokenizers)
pip install -e ".[intent]"
# 모델 (재)생성: 빌드타임 전용 의존성(torch/optimum) 설치 후 ONNX export·int8 양자화 (1회, 인터넷 필요)
pip install -e ".[intent-build]"
python scripts/build_intent_onnx.py        # → compiled/intent_onnx/model_quantized.onnx (110MB)
```

생성물 무결성은 `compiled/intent_onnx/model_quantized.onnx.sha256` 로 검증한다. 배포 시 이 모델
아티팩트를 함께 배치(또는 빌드 단계에서 생성)하면 분류기가 자동 활성화된다.

### (선택) 질문 이해 층 로컬 소형 모델 — Ollama

채팅 질문의 의도를 읽어 룰 파서가 Q1 총운으로 흘려보낸 생활 질문(색·방향·음식·장소·행동 가부)을 보정하는
층(docs/03 B6). 로컬 Ollama 의 소형 모델(`backend/config/llm_config.json` → `question_frame.model`,
현재 `gemma4:e2b`)을 1회 호출한다. **Ollama 가 없어도 서버는 정상 기동**하며 이 보정만 비활성된다(룰만 동작).

`./scripts/dev.sh` 와 `./scripts/restart_backend.sh` 는 백엔드를 띄우기 전에 `./scripts/ensure_ollama.sh` 를
호출해 서버 응답·모델 존재를 확인하고, 없으면 사용자 레벨 `ollama serve` 기동과 `ollama pull` 까지 한다(실패해도
백엔드 기동은 계속). 처음 한 번은 바이너리를 설치해 둔다.

```bash
curl -fsSL https://ollama.com/install.sh | sh        # 1회
# .env
SAJU_OLLAMA_BASE_URL=http://127.0.0.1:11500           # WSL2: 11434 는 Windows 예약 포트 범위일 수 있다 → 다른 포트
SAJU_QUESTION_FRAME_SHADOW=1                          # 관측 로그(var/question_frame_shadow.jsonl)
SAJU_QUESTION_FRAME_GATE=1                            # Q1 폴백 턴 보정 ON
SAJU_QUESTION_FRAME_DOMAIN_GATE=1                     # 되묻기 직전 턴의 분야 읽기 ON(2026-12-28)
```

재부팅 후에도 자동으로 뜨게 하려면 systemd 유닛 포트를 맞춘다(sudo):
`sudo systemctl edit ollama` → `[Service]` 아래 `Environment=OLLAMA_HOST=127.0.0.1:11500`.
측정 재현은 `cd backend && python scripts/measure_question_frame.py --db`.

## 핵심 원칙

1. LLM은 사주를 계산하지 않는다 — 모든 계산은 결정론적 엔진에서.
2. 동일 입력 → 항상 동일 JSON. 결과에 버전·trace 기록.
3. 월주는 절기 기준, 진태양시 시주 변화 표시, 용신은 후보→검증→확정 흐름.
