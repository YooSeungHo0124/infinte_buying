# Infinity — 라오어 무한매수법 자동매매

라오어/마법의 분할매수법(개정판 v2.1)을 한국투자증권(KIS) Open API로 자동 실행하는 봇.

## 구성

```
Infinity/
├── docs/principle.md          # 무한매수법 원리 정리 (사람이 정리한 자료)
├── agents/                    # 라오어 ↔ 제자 ↔ 기록자 GAN-식 대화 시스템
│   ├── prompts.py             #   시스템 프롬프트
│   └── dialogue.py            #   대화 러너 + 룰북(JSON) 합성
├── config/
│   ├── rulebook.json          # 트레이딩 엔진이 사용하는 규칙(에이전트가 덮어씀)
│   └── credentials.json       # KIS 인증정보 (직접 수기 입력)
├── broker/
│   ├── kis.py                 # python-kis 래퍼 (실/모의)
│   ├── paper.py               # 키 없이 동작하는 페이퍼 브로커
│   └── credentials.py
├── engine/
│   ├── formula.py             # avg/prev_close 등을 안전하게 평가
│   ├── state.py               # 사이클/회차 영속화
│   ├── tick.py                # 1-tick 의사결정 + 주문 발주
│   └── cli.py                 # 단발 실행
├── daemon/runner.py           # 매시간 자동 실행
├── reports/                   # tick 결과 + 데몬 로그
└── state/                     # state.json, paper_book.json, daemon.pid
```

## 설치

```bash
bash /data/ollama/Infinity/setup.sh
```

가상환경 `/data/venv/infinity` 에 `python-kis`, `ollama` 설치.
`config/credentials.json` 템플릿 자동 생성.

## 1) 라오어 ↔ 제자 대화로 룰북 강화 (선택)

```bash
bash /data/ollama/Infinity/run_dialogue.sh --rounds 6
```

- Ollama 서버 필요 (`OLLAMA_HOST` 기본 `http://localhost:11434`)
- 모델은 `INFINITY_MODEL` 환경변수로 지정 (기본 `gemma4:e4b`)
- 결과는 `config/rulebook.json` 에 덮어쓰여 트레이딩 엔진이 즉시 사용

대화 없이도 `config/rulebook.json` 기본값(v2.1)이 들어 있어 바로 트레이딩 가능.

## 2) KIS 자격증명 입력

`config/credentials.json` 편집:

```json
{
  "env": "virtual",
  "hts_id": "본인HTS_ID",
  "account": "12345678-01",
  "appkey": "실계좌_조회용_AppKey",
  "secretkey": "실계좌_SecretKey",
  "virtual_account": "50012345-01",
  "virtual_appkey": "모의계좌_AppKey",
  "virtual_secretkey": "모의계좌_SecretKey"
}
```

> 키 발급: https://apiportal.koreainvestment.com/ → KIS Developers
> 모의투자 계좌 신청 + 모의용 AppKey/Secret 발급 필수.

## 3) 단발 점검

```bash
# 키 없이 페이퍼 브로커
bash run_tick.sh --broker paper --seed 5000 --price 50 --prev 51

# KIS 모의 (KIS_ENV=virtual 기본)
bash run_tick.sh --broker kis --seed 5000 --dry-run    # 주문 미발주
bash run_tick.sh --broker kis --seed 5000              # 실제 발주
```

## 4) 매시간 데몬 시작

```bash
bash start.sh --broker kis --seed 5000           # 기본은 KIS 모의
bash stop.sh
tail -f reports/daemon.log
```

- 미국 정규장(ET 09:30~16:00) 매시간 tick 실행
- 같은 영업일 재발주 시 **회차는 진행되지 않고** 주문만 갱신 (LOC 가격 트래킹)
- 사이클 100% 도달 + 익절 미발생 → 보유의 1/4 쿼터 손절 + 사이클 리셋

## 실전 전환

```json
"env": "real"
```
로 바꾸고 `start.sh` 재기동. **반드시 모의에서 1~2주 검증 후** 실전 전환.

## 안전 가드

- 모든 주문은 LOC(장마감 지정가) 또는 다음날 지정가 → 실시간 시세 슬리피지 최소화
- `--dry-run` 옵션으로 의사결정만 로깅 가능
- 사이클/회차/평단/수량은 `state/state.json`에 영속, 재기동 안전
- 시드, 분할 수, 익절 비율은 `config/rulebook.json`에서 즉시 조정

## 알려진 제약

- python-kis 의 `buy(price=...)` 는 일반 지정가. 미국주식 LOC 정확 호환을 위해
  raw KIS API의 `OVRS_ORD_DVSN` 코드를 직접 사용하도록 추후 확장 필요.
- 평단/보유수량은 KIS 잔고 조회를 진실로 사용. 동시에 다른 매매 금지.
- RSI 진입 가드는 룰북에 자리만 있고 현재는 비활성. 활성화 시 외부 시세 소스 필요.
