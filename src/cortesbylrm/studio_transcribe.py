"""Integração opcional com whisper.cpp para transcrição local sem assinatura.

Requer whisper-cli e modelo GGML previamente instalados pelo operador.
Não faz download de modelos nem usa serviços externos.
"""
from __future__ import annotations

import os
from pathlib import Path
import shutil
import subprocess


def configured_whisper() -> tuple[str, Path] | None:
    binary = os.environ.get("CORTESBYLRM_WHISPER_CLI", "whisper-cli")
    resolved = shutil.which(binary)
    model_raw = os.environ.get("CORTESBYLRM_WHISPER_MODEL", "").strip()
    if not resolved or not model_raw:
        return None
    model = Path(model_raw).expanduser().resolve()
    if not model.is_file():
        return None
    return resolved, model


def transcript_commands(
    ffmpeg: str, whisper_cli: str, model: Path, video: Path,
    workdir: Path, language: str = "pt",
) -> tuple[list[str], list[str], Path]:
    if language not in {"pt", "en", "auto"}:
        raise ValueError("Idioma não suportado.")
    wav = workdir / "audio-16k.wav"
    destination = workdir / "transcricao"
    extract = [
        ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-i", str(video), "-vn", "-ar", "16000", "-ac", "1",
        "-c:a", "pcm_s16le", str(wav),
    ]
    transcribe = [
        whisper_cli, "-m", str(model), "-f", str(wav),
        "-l", language, "-osrt", "-of", str(destination),
    ]
    return extract, transcribe, destination.with_suffix(".srt")


def run_transcription(
    video: Path, workdir: Path, language: str = "pt",
) -> Path:
    configured = configured_whisper()
    if not configured:
        raise RuntimeError(
            "Whisper não configurado. Defina CORTESBYLRM_WHISPER_CLI "
            "e CORTESBYLRM_WHISPER_MODEL para um arquivo GGML local."
        )
    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("FFmpeg não instalado.")
    binary, model = configured
    workdir.mkdir(parents=True, exist_ok=True)
    extract, transcribe, srt = transcript_commands(
        ffmpeg, binary, model, video, workdir, language
    )
    subprocess.run(extract, cwd=workdir, check=True, capture_output=True,
                   text=True, timeout=300)
    subprocess.run(transcribe, cwd=workdir, check=True, capture_output=True,
                   text=True, timeout=3600)
    if not srt.is_file() or srt.stat().st_size == 0:
        raise RuntimeError("Whisper terminou sem gerar arquivo SRT.")
    return srt
