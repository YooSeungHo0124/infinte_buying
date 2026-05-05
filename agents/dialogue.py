"""라오어 ↔ 제자 GAN-식 반복 대화 + 기록자 룰북 합성

사용:
    python -m agents.dialogue --rounds 6 --out config/rulebook.json
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

import ollama

# 같은 패키지의 prompts 모듈을 항상 임포트할 수 있도록 경로 보정
sys.path.insert(0, str(Path(__file__).resolve().parent))

from prompts import (  # noqa: E402
    LAOER_PROMPT,
    DISCIPLE_PROMPT,
    KEEPER_PROMPT,
    LAOER_OPENING,
    DISCIPLE_FOLLOWUP_TEMPLATE,
    LAOER_ANSWER_TEMPLATE,
    KEEPER_SYNTHESIS_TEMPLATE,
)

MODEL = os.environ.get("INFINITY_MODEL", os.environ.get("FIN_MODEL", "gemma4:e4b"))
OLLAMA_HOST = os.environ.get("OLLAMA_HOST", "http://localhost:11434")


@dataclass
class Agent:
    name: str
    system_prompt: str
    history: list[dict] = field(default_factory=list)
    keep_turns: int = 8

    def __post_init__(self):
        self.client = ollama.Client(host=OLLAMA_HOST)

    def chat(self, user_message: str) -> str:
        messages = [{"role": "system", "content": self.system_prompt}]
        messages.extend(self.history)
        messages.append({"role": "user", "content": user_message})

        resp = self.client.chat(model=MODEL, messages=messages)
        text = resp["message"]["content"]

        self.history.append({"role": "user", "content": user_message})
        self.history.append({"role": "assistant", "content": text})
        # 컨텍스트 관리
        if len(self.history) > self.keep_turns * 2:
            self.history = self.history[-self.keep_turns * 2 :]
        return text


def banner(msg: str) -> None:
    line = "=" * 70
    print(f"\n{line}\n  {msg}\n{line}")


def step(label: str) -> None:
    print(f"\n--- {label} ---")


def run_dialogue(rounds: int, transcript_path: Path) -> list[dict]:
    """라오어 ↔ 제자 N라운드 대화. transcript JSONL을 함께 기록."""
    laoer = Agent("라오어", LAOER_PROMPT)
    disciple = Agent("제자", DISCIPLE_PROMPT)

    transcript: list[dict] = []
    transcript_path.parent.mkdir(parents=True, exist_ok=True)
    f = transcript_path.open("w", encoding="utf-8")

    def record(speaker: str, content: str, rd: int) -> None:
        item = {
            "ts": datetime.now().isoformat(timespec="seconds"),
            "round": rd,
            "speaker": speaker,
            "content": content,
        }
        transcript.append(item)
        f.write(json.dumps(item, ensure_ascii=False) + "\n")
        f.flush()

    banner(f"라오어 ↔ 제자 대화 시작 (모델={MODEL}, {rounds}라운드)")

    # 라운드 0: 제자가 먼저 모든 핵심을 묻고 라오어가 답변
    step("Round 0: 제자 오프닝 → 라오어 답변")
    record("제자", LAOER_OPENING, 0)
    laoer_answer = laoer.chat(LAOER_OPENING)
    print(f"[라오어]\n{laoer_answer}\n")
    record("라오어", laoer_answer, 0)

    last_laoer = laoer_answer
    for rd in range(1, rounds + 1):
        step(f"Round {rd}: 제자 추가 질문")
        disciple_prompt = DISCIPLE_FOLLOWUP_TEMPLATE.format(laoer_answer=last_laoer)
        disciple_q = disciple.chat(disciple_prompt)
        print(f"[제자 R{rd}]\n{disciple_q}\n")
        record("제자", disciple_q, rd)

        step(f"Round {rd}: 라오어 답변")
        laoer_prompt = LAOER_ANSWER_TEMPLATE.format(disciple_question=disciple_q)
        laoer_a = laoer.chat(laoer_prompt)
        print(f"[라오어 R{rd}]\n{laoer_a}\n")
        record("라오어", laoer_a, rd)

        last_laoer = laoer_a

    f.close()
    return transcript


def synthesize_rulebook(transcript: list[dict], out_path: Path) -> dict:
    """기록자 에이전트가 대화 기록에서 단일 JSON 룰북을 추출."""
    banner("기록자: 룰북(JSON) 합성")
    keeper = Agent("기록자", KEEPER_PROMPT, keep_turns=4)

    transcript_text = "\n\n".join(
        f"[R{item['round']} {item['speaker']}]\n{item['content']}" for item in transcript
    )
    rounds = max((it["round"] for it in transcript), default=0)
    user = KEEPER_SYNTHESIS_TEMPLATE.format(rounds=rounds, transcript=transcript_text)
    raw = keeper.chat(user)
    print(f"[기록자 원본 출력]\n{raw}\n")

    rulebook = _extract_json(raw)
    if rulebook is None:
        # 한 번 더 자가 교정
        retry = keeper.chat(
            "방금 출력에 JSON 외 다른 텍스트가 섞여 있습니다. "
            "스키마에 맞는 단일 JSON 객체만 다시 출력하세요."
        )
        rulebook = _extract_json(retry)

    if rulebook is None:
        raise SystemExit("[ERROR] 기록자가 유효한 JSON 룰북을 생성하지 못했습니다.")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8") as f:
        json.dump(rulebook, f, ensure_ascii=False, indent=2)
    print(f"[OK] 룰북 저장: {out_path}")
    return rulebook


def _extract_json(text: str) -> dict | None:
    """모델 응답에서 첫 번째 JSON 객체를 안전하게 추출."""
    # 코드 펜스 제거
    text = re.sub(r"```(?:json)?", "", text).strip("` \n")
    # 첫 { ... 마지막 } 구간을 잘라내며 가능한 파싱 시도
    starts = [i for i, c in enumerate(text) if c == "{"]
    ends = [i for i, c in enumerate(text) if c == "}"]
    for s in starts:
        for e in reversed(ends):
            if e <= s:
                continue
            blob = text[s : e + 1]
            try:
                return json.loads(blob)
            except json.JSONDecodeError:
                continue
    return None


def main():
    ap = argparse.ArgumentParser(description="라오어 ↔ 제자 무한매수법 대화 시스템")
    ap.add_argument("--rounds", type=int, default=int(os.environ.get("INFINITY_ROUNDS", 6)))
    base = Path(__file__).resolve().parents[1]
    ap.add_argument("--transcript", default=str(base / "reports" / "dialogue_latest.jsonl"))
    ap.add_argument("--out", default=str(base / "config" / "rulebook.json"))
    args = ap.parse_args()

    t0 = time.time()
    transcript = run_dialogue(args.rounds, Path(args.transcript))
    rulebook = synthesize_rulebook(transcript, Path(args.out))
    dt = time.time() - t0

    banner("완료")
    print(f"  총 소요: {dt:.0f}초 / 모델: {MODEL}")
    print(f"  대화 로그: {args.transcript}")
    print(f"  룰북: {args.out}")
    print(f"  룰북 키: {list(rulebook.keys())}")


if __name__ == "__main__":
    main()
