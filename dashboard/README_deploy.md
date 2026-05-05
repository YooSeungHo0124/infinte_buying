# Infinity 대시보드 배포 가이드

## 1. Google Cloud — Service Account 설정

1. **Google Cloud Console** → 프로젝트 생성 또는 선택
2. **API 및 서비스** → **사용 설정된 API** → Google Sheets API + Google Drive API 활성화
3. **IAM 및 관리자** → **서비스 계정** → **서비스 계정 만들기**
   - 이름: `infinity-sheets` (임의)
   - 역할: 불필요 (Sheets 공유로 권한 부여)
4. 서비스 계정 선택 → **키** 탭 → **키 추가** → JSON 다운로드

## 2. Google Sheets 설정

1. Google Sheets에서 새 스프레드시트 생성
2. 시트 이름을 `config`, `history` 두 개로 설정
   - 첫 행 헤더는 SheetsClient.ensure_headers()가 자동 생성
3. 스프레드시트 공유 → 서비스 계정 이메일 추가 (편집자 권한)
4. URL에서 스프레드시트 ID 복사: `https://docs.google.com/spreadsheets/d/<ID>/edit`

## 3. config 시트에 슬롯 추가

첫 행 헤더 뒤에 슬롯 데이터 입력:

| slot_id | ticker | seed_usd | split | status | cycle_id | progress_units | avg_price | qty | last_et_date | started_at | notes |
|---------|--------|----------|-------|--------|----------|----------------|-----------|-----|--------------|------------|-------|
| TQQQ-1  | TQQQ   | 5000     | 40    | active | 1        | 0              | 0         | 0   |              | 2026-04-20T00:00:00 | |

`status` 가능값: `active` / `paused` / `completed`

## 4. 로컬 테스트

```bash
# .streamlit/secrets.toml 작성 후
cd /data/ollama/Infinity
streamlit run dashboard/app.py
```

## 5. GitHub Private 레포 생성

```bash
# GitHub에서 private 레포 생성 후
cd /data/ollama/Infinity
git init
git remote add origin https://github.com/<your-username>/infinity.git
git add .
git commit -m "initial"
git push -u origin main
```

## 6. Streamlit Cloud 배포

1. https://share.streamlit.io → **New app**
2. Repository: 위에서 만든 private 레포 선택
3. Branch: `main`
4. Main file path: `dashboard/app.py`
5. **Advanced settings** → **Secrets** → `secrets.toml` 내용 전체 붙여넣기
6. **Deploy**

## 7. 서버 데몬 가동

```bash
# KIS credentials.json 작성 후
export GSHEET_ID="스프레드시트_ID"
export GOOGLE_SERVICE_ACCOUNT_JSON='{"type":"service_account",...}'

# 실매매
bash start.sh --broker kis

# 또는 페이퍼 테스트
bash start.sh --broker paper --dry-run

# 로그 확인
tail -f reports/daemon.log
```

## 8. 중지

```bash
bash stop.sh
```
