"""KIS API 인증 정보 로딩

환경변수 우선, 없으면 Infinity/config/credentials.json 파일에서 로딩.
실투자/모의투자는 KIS_ENV=real|virtual 로 토글.
"""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path

CRED_PATH = Path(__file__).resolve().parents[1] / "config" / "credentials.json"


@dataclass(frozen=True)
class KisCreds:
    env: str  # "virtual" | "real"
    hts_id: str
    account: str  # "00000000-01" 형식
    appkey: str
    secretkey: str
    virtual_appkey: str | None = None
    virtual_secretkey: str | None = None
    virtual_account: str | None = None


def _from_file() -> dict:
    if not CRED_PATH.exists():
        return {}
    with CRED_PATH.open("r", encoding="utf-8") as f:
        return json.load(f)


def load_credentials() -> KisCreds:
    f = _from_file()

    def pick(key: str, default: str | None = None) -> str | None:
        return os.environ.get(f"KIS_{key.upper()}") or f.get(key) or default

    env = (pick("env") or "virtual").lower()
    if env not in ("virtual", "real"):
        raise ValueError(f"KIS_ENV invalid: {env!r} (virtual|real)")

    hts_id = pick("hts_id")
    account = pick("account")
    appkey = pick("appkey")
    secretkey = pick("secretkey")

    missing = [k for k, v in {
        "hts_id": hts_id,
        "account": account,
        "appkey": appkey,
        "secretkey": secretkey,
    }.items() if not v]
    if missing:
        raise RuntimeError(
            "KIS 인증 정보 누락: " + ", ".join(missing)
            + f" — 환경변수(KIS_*) 또는 {CRED_PATH} 를 채우세요."
        )

    return KisCreds(
        env=env,
        hts_id=hts_id,
        account=account,
        appkey=appkey,
        secretkey=secretkey,
        virtual_appkey=pick("virtual_appkey"),
        virtual_secretkey=pick("virtual_secretkey"),
        virtual_account=pick("virtual_account"),
    )


CRED_TEMPLATE = """\
{
  "env": "virtual",
  "hts_id": "your_hts_login_id",
  "account": "12345678-01",
  "appkey": "real_app_key_for_account_lookup",
  "secretkey": "real_secret_key",
  "virtual_account": "50012345-01",
  "virtual_appkey": "virtual_app_key",
  "virtual_secretkey": "virtual_secret_key"
}
"""


def write_template_if_missing() -> Path:
    if not CRED_PATH.exists():
        CRED_PATH.parent.mkdir(parents=True, exist_ok=True)
        CRED_PATH.write_text(CRED_TEMPLATE, encoding="utf-8")
    return CRED_PATH
