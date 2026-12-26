#!/usr/bin/env python3
"""Grant python_writer PVMAS/PIMAS/BPDET rights on HQ PARTS9 via WinRM (Windows login, sqlcmd -E)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import winrm
from dotenv import load_dotenv

REPO = Path(__file__).resolve().parents[1]
SQL_PATH = REPO / "scripts" / "sql" / "grant_pay_notes_writer.sql"
load_dotenv(REPO / ".env")
load_dotenv(REPO.parent / "kcw-analytic" / ".env", override=False)

KSS_HOST = os.getenv("KSS_SMB_HOST", "192.168.1.99").split(",")[-1].strip()
KSS_USER = os.getenv("KSS_SMB_USER", "Administrator")
KSS_PASS = os.getenv("KSS_SMB_PASSWORD", "")


def _grant_sql() -> str:
    """SQL file without comment lines (they hold Thai text; keep the WinRM payload ASCII)."""
    lines = SQL_PATH.read_text(encoding="utf-8").splitlines()
    sql = "\n".join(ln for ln in lines if ln.strip() and not ln.lstrip().startswith("--"))
    if "GRANT UPDATE ON dbo.BPDET" not in sql:
        raise SystemExit(f"unexpected SQL file: {SQL_PATH}")
    return sql


def main() -> int:
    if not KSS_PASS:
        raise SystemExit("KSS_SMB_PASSWORD not set (load kcw-analytic/.env)")

    ps = f"""
$ErrorActionPreference = 'Stop'
$sql = @'
{_grant_sql()}
'@
$sql | sqlcmd -S localhost -d PARTS9 -E -b
if ($LASTEXITCODE -ne 0) {{ throw "sqlcmd exit $LASTEXITCODE" }}
$check = @'
SET NOCOUNT ON;
EXECUTE AS USER = 'python_writer';
IF HAS_PERMS_BY_NAME('dbo.BPDET','OBJECT','UPDATE') = 1
  PRINT 'BPDET UPDATE granted';
ELSE
  THROW 50000, 'python_writer still lacks UPDATE on BPDET', 1;
REVERT;
'@
$check | sqlcmd -S localhost -d PARTS9 -E -b
if ($LASTEXITCODE -ne 0) {{ throw "verify exit $LASTEXITCODE" }}
"""
    session = winrm.Session(
        f"http://{KSS_HOST}:5985/wsman",
        auth=(KSS_USER, KSS_PASS),
        transport="ntlm",
    )
    result = session.run_ps(ps)
    print(result.std_out.decode("utf-8", errors="replace"))
    err = result.std_err.decode("utf-8", errors="replace")
    if err.strip():
        print(err, file=sys.stderr)
    if result.status_code != 0:
        raise SystemExit(f"KSS grant failed ({result.status_code})")
    print("OK: pay-notes writer grants on PARTS9")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
