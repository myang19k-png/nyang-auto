# 냥냥냥 자동화 (`nyang-auto`)

Antigravity(두뇌 · 기획/가사/이미지/스케줄) + 로컬 오픈소스 엔진(근육 · RTX 5050 GPU + `ffmpeg`) 기반 **9:16 제휴마케팅 리릭 비디오 자동화 파이프라인**입니다.

## 아키텍처 (API 키 0개 · 월 0원 기반)

```text
[Antigravity 에이전트]
  상품 정보 -> en-US / ko-KR 30초 후크 가사 + 메타 + 필수 고지 -> jobs/<id>/plan.json
       │
       ▼
[로컬 오픈소스 Python 엔진]
  1) 음원: ACE-Step 1.5 (RTX 5050 GPU 보컬+반주, ko-KR은 0.6B 5Hz LM 자동 활성)
  2) 싱크: stable-ts 강제 단어 정렬 -> WordTiming 기반 카라오케 ASS
  3) 합성: ffmpeg 9:16 (1080x1920) 배경/제품 + 네온 파형 + 동적 카라오케 자막 -> .mp4
  4) 배포 패키지: 플랫폼별 캡션 + FTC/쿠팡 파트너스 법적 고지 -> publish_pack.json
  5) 무료 바이오 허브 & 업로드: site/ 정적 허브 빌드 + YouTube Data API v3 자동 업로드
```

## 빠른 실행

```bash
# 1. plan.json 검증
PYTHONPATH=src python3 -m nyang_auto validate jobs/sample_ko_cat_fountain/plan.json

# 2. 전체 원클릭 파이프라인 (RTX 5050 ACE-Step 1.5 보컬 -> stable-ts 강제 싱크 -> ffmpeg 9:16 렌더링)
PYTHONPATH=src python3 -m nyang_auto produce jobs/sample_en_desk_lamp/plan.json --seed 2027
PYTHONPATH=src python3 -m nyang_auto produce jobs/sample_ko_cat_fountain/plan.json --seed 2027

# 3. 실전 상품큐 자동화 + 일괄 배치 처리 + 무료 바이오 링크 허브 자동 빌드
PYTHONPATH=src python3 -m nyang_auto inbox-status jobs/affiliate_inbox.csv
PYTHONPATH=src python3 -m nyang_auto inbox-stage jobs/affiliate_inbox.csv --limit 2
./scripts/run_batch.sh jobs --skip-existing --max-retries 1
./scripts/run_batch.sh jobs --locale ko-KR --limit 3
./scripts/deploy_hub.sh build        # site/ 빌드만
./scripts/deploy_hub.sh preview      # http://127.0.0.1:8788 로컬 미리보기
./scripts/deploy_hub.sh cloudflare nyang-auto-hub  # Cloudflare Pages 무료 배포

# 4. YouTube Shorts 자동 업로드 (무료 일일 쿼터 ~5~6개, 표준 라이브러리 전용)
# 4-1) 드라이런 검증 (OAuth 없이 publish_pack.json + MP4 페이로드 확인)
PYTHONPATH=src python3 -m nyang_auto upload-youtube outputs --dry-run

# 4-2) 최초 1회 Google OAuth 인증 (secrets/youtube_client_secret.json 배치 후 실행)
PYTHONPATH=src python3 -m nyang_auto youtube-auth

# 4-3) 안전 기본값(unlisted)으로 업로드 (upload_receipt.json 기록으로 중복 방지)
PYTHONPATH=src python3 -m nyang_auto upload-youtube outputs --privacy unlisted --limit 5

# 5. 테스트 & 린트
ruff check src tests scripts
pytest -q
```

## YouTube Data API v3 무료 연동 준비 (최초 1회)

1. Google Cloud Console에서 무료 프로젝트 생성 → **YouTube Data API v3** 활성화
2. OAuth 동의 화면(테스트 사용자에 본인 Google 계정 추가) 설정 후 **데스크톱 앱(Desktop App)** OAuth 클라이언트 JSON 다운로드
3. 다운로드한 파일을 `secrets/youtube_client_secret.json`에 저장 (`secrets/`는 `.gitignore` 처리됨)
4. `PYTHONPATH=src python3 -m nyang_auto youtube-auth` 실행 → 브라우저 승인 후 `secrets/youtube_token.json` 자동 저장 (`0600`)
5. 매일 9시 배치에서 업로드까지 자동 연결하려면 `NYANG_AUTO_UPLOAD_YOUTUBE=1 ./scripts/run_batch.sh jobs --skip-existing` 사용 (기본값은 영상 생성 + 허브 빌드만 수행)

## 정기 자동화 (`/schedule` 연동)

Antigravity 자동화 **`냥냥냥 자동화 매일 9시 배치`**(`CRON_TZ=Asia/Seoul 0 9 * * *`)가 매일 오전 9시에 `jobs/`의 신규 상품을 감지해 영상 렌더링과 `site/` 바이오 허브 빌드를 자동 실행합니다. `--skip-existing`과 `upload_receipt.json` 덕분에 재실행해도 중복 렌더링/중복 업로드가 발생하지 않습니다.

## 로드맵

- **Step 1 (완료):** `plan.json` SSOT 스키마, 다국어(`en-US`/`ko-KR`) 법적 고지 자동화, 9:16 카라오케 ASS + `ffmpeg` 로컬 렌더러 + `image-generator` 비주얼 업그레이드
- **Step 2 (완료):** RTX 5050 로컬 **ACE-Step 1.5 (`0.6B LM` 자동 연동)** 보컬 음원 생성 + **`stable-ts`** 강제 가사 싱크 + 누락 자동 감지(`alignment_warnings`)
- **Step 3 (완료):** 일괄 배치 실행기(`nyang-auto batch`, 시드 자동 재시도, `batch_report.json` / `run_history.jsonl`, 매일 9시 Antigravity 정기 자동화 활성)
- **Step 4 (완료):** 무료 정적 바이오 링크 허브(`site/` — Cloudflare Pages `_redirects` + GitHub Pages `/p/<slug>/` + 배포 스크립트/워크플로)
- **Step 5 (완료):** 표준 라이브러리 전용 YouTube Data API v3 OAuth2 + Resumable Shorts 업로더 (`youtube-auth`, `upload-youtube`, 드라이런, 중복 방지 영수증)
