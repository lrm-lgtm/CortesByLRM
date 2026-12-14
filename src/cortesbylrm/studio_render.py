"""Renderizador isolado do CortesByLRM Studio.

Não executa shell e nunca recebe URLs remotas. Todo arquivo é local e previamente
selecionado e validado pelo servidor. Os textos de legenda são tratados como dados.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import math
import re
import subprocess
import textwrap


@dataclass(frozen=True)
class Caption:
    start: float
    end: float
    text: str


def ensure_interval(start: float, end: float, duration: float) -> None:
    if not all(math.isfinite(x) for x in (start, end, duration)):
        raise ValueError("Intervalo não finito.")
    if start < 0 or end <= start or duration <= 0 or end > duration + .05:
        raise ValueError("Intervalo fora da duração da mídia.")
    if end - start > 180:
        raise ValueError("Nesta versão cada corte pode ter até 180 segundos.")


def ffprobe_video(source: Path) -> dict:
    output = subprocess.run(
        ["ffprobe", "-v", "error", "-show_format", "-show_streams", "-of", "json", str(source)],
        capture_output=True, text=True, timeout=30, check=True,
    )
    import json
    raw = json.loads(output.stdout)
    video = next((stream for stream in raw.get("streams", [])
                  if stream.get("codec_type") == "video"), None)
    if video is None:
        raise ValueError("Arquivo não contém faixa de vídeo.")
    duration = float(raw.get("format", {}).get("duration") or video.get("duration") or 0)
    if not math.isfinite(duration) or duration <= 0 or duration > 4 * 3600:
        raise ValueError("Vídeo com duração inválida ou superior a quatro horas.")
    return {
        "duration": round(duration, 3),
        "width": int(video.get("width") or 0),
        "height": int(video.get("height") or 0),
        "has_audio": any(s.get("codec_type") == "audio" for s in raw.get("streams", [])),
    }


def ass_time(seconds: float) -> str:
    cs = max(0, int(round(seconds * 100)))
    hours, rest = divmod(cs, 360000)
    minutes, rest = divmod(rest, 6000)
    sec, hundredths = divmod(rest, 100)
    return f"{hours}:{minutes:02}:{sec:02}.{hundredths:02}"


def safe_ass_text(text: str) -> str:
    # Previne ASS inline tags / override blocks e quebras inesperadas.
    clean = re.sub(r"[\x00-\x08\x0b-\x1f{}\\]", "", text)
    clean = " ".join(clean.split())[:240]
    return r"\N".join(textwrap.wrap(clean, 32, break_long_words=False, break_on_hyphens=False)[:3])


def ass_content(cues: list[Caption], start: float, end: float, canvas: tuple[int, int] = (1080, 1920)) -> str:
    width, height = canvas
    header = (
        "[Script Info]\nScriptType: v4.00+\nWrapStyle: 2\n"
        f"PlayResX: {width}\nPlayResY: {height}\nScaledBorderAndShadow: yes\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour,"
        " Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle,"
        " Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        f"Style: Legenda,DejaVu Sans,{max(16,round(width*.055))},&H00FFFFFF,&H0000FFFF,&H00000000,"
        "&H99000000,-1,0,0,0,100,100,0,0,1,3,1,2,45,45,145,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
    )
    lines = []
    for cue in cues:
        left, right = max(start, cue.start), min(end, cue.end)
        if right <= left:
            continue
        text = safe_ass_text(cue.text)
        if not text:
            continue
        lines.append(
            f"Dialogue: 0,{ass_time(left-start)},{ass_time(right-start)},Legenda,,0,0,0,,{text}"
        )
    return header + "\n".join(lines) + "\n"


def make_command(
    source: Path,
    output: Path,
    start: float,
    end: float,
    fit: str = "fit",
    focus_x: int = 50,
    captions_file: bool = False,
    canvas: tuple[int, int] = (1080, 1920),
) -> list[str]:
    if fit not in {"fit", "fill"} or not 0 <= focus_x <= 100:
        raise ValueError("Enquadramento inválido.")
    width, height = canvas
    if width <= 0 or height <= 0 or width % 2 or height % 2:
        raise ValueError("Resolução precisa ser positiva e par.")
    if fit == "fit":
        filter_graph = (
            f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1"
        )
    else:
        position = focus_x / 100
        filter_graph = (
            f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height}:(iw-{width})*{position:.3f}:(ih-{height})/2,setsar=1"
        )
    # A execução acontece com cwd dentro da pasta controlada do trabalho.
    # Portanto a string abaixo não contém caminhos externos ou dados de usuário.
    if captions_file:
        filter_graph += ",ass=captions.ass"
    return [
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin", "-y",
        "-ss", f"{start:.3f}", "-i", str(source), "-t", f"{end-start:.3f}",
        "-map", "0:v:0", "-map", "0:a?", "-vf", filter_graph,
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "24",
        "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart",
        str(output),
    ]
