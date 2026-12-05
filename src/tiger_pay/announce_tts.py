"""Platform TTS helpers for the cloud QR announce worker."""

from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
import tempfile
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Any

logger = logging.getLogger("kcw.tiger_pay.announce_tts")

# Natural Thai neural voice used when Windows has no th-TH SAPI voice.
# Prefer female PremwadeeNeural. Needs edge-tts >= 7.4.1 so early WebSocket
# closes retry instead of raising NoAudioReceived (Niwat was the prior fallback).
DEFAULT_EDGE_VOICE = "th-TH-PremwadeeNeural"


_THAI_DIGITS = (
    "ศูนย์",
    "หนึ่ง",
    "สอง",
    "สาม",
    "สี่",
    "ห้า",
    "หก",
    "เจ็ด",
    "แปด",
    "เก้า",
)


def thai_number_words(value: int) -> str:
    """Spelled-out Thai for an integer, e.g. 1100 -> 'หนึ่งพันหนึ่งร้อย'."""
    n = int(value)
    if n == 0:
        return "ศูนย์"
    if n < 0:
        return "ลบ" + thai_number_words(-n)
    if n >= 1_000_000:
        high, low = divmod(n, 1_000_000)
        words = thai_number_words(high) + "ล้าน"
        if low:
            words += thai_number_words(low)
        return words
    words = ""
    remaining = n
    for place, unit in (
        (100_000, "แสน"),
        (10_000, "หมื่น"),
        (1_000, "พัน"),
        (100, "ร้อย"),
        (10, "สิบ"),
    ):
        digit, remaining = divmod(remaining, place)
        if digit == 0:
            continue
        if place == 10:
            if digit == 1:
                words += "สิบ"
            elif digit == 2:
                words += "ยี่สิบ"
            else:
                words += _THAI_DIGITS[digit] + "สิบ"
        else:
            words += _THAI_DIGITS[digit] + unit
    if remaining:
        # 1 is เอ็ด only right after a non-zero tens digit
        # (สิบเอ็ด / ยี่สิบเอ็ด), otherwise หนึ่ง (หนึ่งร้อยหนึ่ง).
        if remaining == 1 and (n // 10) % 10:
            words += "เอ็ด"
        else:
            words += _THAI_DIGITS[remaining]
    return words


def format_amount_for_speech(amount: Any) -> str:
    """Speech-ready Thai amount, e.g. 1100 -> 'หนึ่งพันหนึ่งร้อยบาท'.

    Never return bare digits: the cashbox voices (edge-tts th-TH, Windows
    SAPI, espeak-th) read a bare '1100' as digit chunks ('eleven ten')
    instead of the whole amount, so spell the amount out in Thai words.
    Total satang is quantized HALF_UP to match money rounding; the return
    already carries its บาท/สตางค์ unit, so callers must not append บาท.
    """
    if amount is None or (isinstance(amount, str) and not amount.strip()):
        return ""
    try:
        value = Decimal(str(amount).strip())
        quantized = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        total_satang = int(quantized * 100)
    except Exception:
        return str(amount or "")
    negative = total_satang < 0
    baht, satang = divmod(abs(total_satang), 100)
    prefix = "ลบ" if negative else ""
    if satang == 0:
        return f"{prefix}{thai_number_words(baht)}บาท"
    if baht == 0:
        return f"{prefix}{thai_number_words(satang)}สตางค์"
    return (
        f"{prefix}{thai_number_words(baht)}บาท"
        f"{thai_number_words(satang)}สตางค์"
    )


def cloud_qr_success_phrase(row: dict[str, Any]) -> str:
    amount = row.get("paid_amount")
    if amount is None or amount == "":
        amount = row.get("amount")
    spoken = format_amount_for_speech(amount)
    if not spoken:
        return "ชำระเงินผ่าน QR สำเร็จ"
    return f"ชำระเงินผ่าน QR สำเร็จ จำนวน {spoken}"


def speak_thai(text: str, *, dry_run: bool = False) -> None:
    cleaned = str(text or "").strip()
    if not cleaned:
        return
    if dry_run:
        logger.info("announce dry-run: %s", cleaned)
        print(f"[announce dry-run] {cleaned}", flush=True)
        return

    if sys.platform.startswith("win"):
        if _windows_has_thai_sapi():
            _speak_windows_sapi(cleaned)
            return
        # Cashbox currently ships English SAPI only; edge-tts speaks Thai well.
        _speak_windows_edge_tts(cleaned)
        return

    if _speak_linux_espeak(cleaned):
        return
    raise RuntimeError(
        "No TTS backend available (Windows SAPI/edge-tts or espeak-ng required)"
    )


_thai_sapi_cached: bool | None = None


def _creationflags() -> int:
    # Hide console windows for powershell/python child processes on Windows.
    flags = 0
    if hasattr(subprocess, "CREATE_NO_WINDOW"):
        flags |= subprocess.CREATE_NO_WINDOW  # type: ignore[attr-defined]
    return flags


def _run_hidden_powershell(
    command: str,
    *,
    input_text: str | None = None,
    timeout: int = 60,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-WindowStyle",
            "Hidden",
            "-ExecutionPolicy",
            "Bypass",
            "-Command",
            command,
        ],
        input=input_text,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        timeout=timeout,
        check=False,
        creationflags=_creationflags(),
    )


def _windows_has_thai_sapi() -> bool:
    global _thai_sapi_cached
    if _thai_sapi_cached is not None:
        return _thai_sapi_cached
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "$hit = $false; "
        "foreach ($v in $s.GetInstalledVoices()) { "
        "  if ($v.VoiceInfo.Culture.Name -like 'th*') { $hit = $true } "
        "}; "
        "$s.Dispose(); "
        "if ($hit) { exit 0 } else { exit 1 }"
    )
    proc = _run_hidden_powershell(ps, timeout=20)
    _thai_sapi_cached = proc.returncode == 0
    return _thai_sapi_cached


def _speak_windows_sapi(text: str) -> None:
    # Built-in System.Speech; Thai voice must be installed on the till PC.
    ps = (
        "Add-Type -AssemblyName System.Speech; "
        "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
        "try { "
        "$s.SelectVoiceByHints("
        "[System.Speech.Synthesis.VoiceGender]::NotSet, "
        "[System.Speech.Synthesis.VoiceAge]::NotSet, 0, "
        "[Globalization.CultureInfo]::GetCultureInfo('th-TH')"
        ") "
        "} catch { }; "
        "$s.Rate = 0; "
        "$s.Speak([Console]::In.ReadToEnd()); "
        "$s.Dispose()"
    )
    proc = _run_hidden_powershell(ps, input_text=text, timeout=60)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip() or f"exit {proc.returncode}"
        raise RuntimeError(f"Windows SAPI speak failed: {err}")


def _speak_windows_edge_tts(text: str) -> None:
    try:
        import edge_tts  # type: ignore
    except ImportError as exc:
        raise RuntimeError(
            "edge-tts is required for Thai speech when no th-TH SAPI voice is installed"
        ) from exc

    import asyncio

    voice = (
        os.getenv("ANNOUNCE_EDGE_VOICE", "").strip() or DEFAULT_EDGE_VOICE
    )
    tmp = tempfile.NamedTemporaryFile(prefix="kcw-announce-", suffix=".mp3", delete=False)
    path = Path(tmp.name)
    tmp.close()
    try:

        async def _synth() -> None:
            communicate = edge_tts.Communicate(text, voice)
            await communicate.save(str(path))

        asyncio.run(_synth())
        _play_mp3_windows(path)
    finally:
        try:
            path.unlink(missing_ok=True)
        except Exception:
            logger.debug("temp mp3 cleanup failed", exc_info=True)


def _play_mp3_windows(path: Path) -> None:
    # WMPlayer on the cashbox stays stuck in Transitioning (state 9) and never
    # audibly plays. WPF MediaPlayer opens the file and waits on duration.
    resolved = str(path.resolve())
    escaped = resolved.replace("'", "''")
    ps = (
        "Add-Type -AssemblyName PresentationCore; "
        f"$path = '{escaped}'; "
        "$mp = New-Object System.Windows.Media.MediaPlayer; "
        "$mp.Volume = 1.0; "
        "$mp.Open([Uri]::new((Resolve-Path -LiteralPath $path).Path)); "
        "$opened = $false; "
        "for ($i = 0; $i -lt 50; $i++) { "
        "  Start-Sleep -Milliseconds 100; "
        "  if ($mp.NaturalDuration.HasTimeSpan) { $opened = $true; break } "
        "}; "
        "if (-not $opened) { throw 'MediaPlayer failed to open mp3' }; "
        "$mp.Play(); "
        "$wait = [Math]::Max(500, [int]($mp.NaturalDuration.TimeSpan.TotalMilliseconds + 400)); "
        "Start-Sleep -Milliseconds $wait; "
        "$mp.Stop(); "
        "$mp.Close()"
    )
    proc = _run_hidden_powershell(ps, timeout=90)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or "").strip() or f"exit {proc.returncode}"
        raise RuntimeError(f"Windows mp3 playback failed: {err}")


def _speak_linux_espeak(text: str) -> bool:
    for binary, args in (
        ("espeak-ng", ["-v", "th", "--", text]),
        ("espeak", ["-v", "th", "--", text]),
    ):
        path = shutil.which(binary)
        if not path:
            continue
        proc = subprocess.run(
            [path, *args],
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        if proc.returncode == 0:
            return True
        logger.warning(
            "%s failed rc=%s err=%s",
            binary,
            proc.returncode,
            (proc.stderr or "").strip(),
        )
    return False


def env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return str(raw).strip().lower() in {"1", "true", "yes", "on"}


def env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return float(str(raw).strip())
    except ValueError:
        return default


def amount_as_decimal(value: Any) -> Decimal | None:
    if value is None or value == "":
        return None
    try:
        return Decimal(str(value))
    except Exception:
        return None
