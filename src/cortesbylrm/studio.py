"""Servidor local do CortesByLRM Studio V0.2.

Vinculado somente a 127.0.0.1 por padrão. Sem autenticação remota nem ingestão
por URL. Não exponha este servidor diretamente à internet.
"""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import threading
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .core import check_rights, parse_srt, suggest_cuts
from .studio_render import Caption, ass_content, ensure_interval, ffprobe_video, make_command
from .studio_transcribe import configured_whisper, run_transcription
from .studio_finance import PublicationLedger

MAX_VIDEO_BYTES = 512 * 1024 * 1024
MAX_CAPTION_BYTES = 2 * 1024 * 1024
VIDEO_SUFFIXES = {".mp4", ".mov", ".mkv", ".webm"}
ID_PATTERN = re.compile(r"^[a-f0-9]{32}$")


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def dump_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".partial")
    temp.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temp.replace(path)


def load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


class CaptionEdit(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    text: str = Field(max_length=240)


class EditPayload(BaseModel):
    start: float = Field(ge=0)
    end: float = Field(gt=0)
    fit: str = "fit"
    focus_x: int = Field(default=50, ge=0, le=100)
    cues: list[CaptionEdit] = Field(default_factory=list, max_length=1500)
    approved: bool = False


class ExportRequest(BaseModel):
    acknowledge_review: bool = False


class TranscribeRequest(BaseModel):
    language: str = "pt"
    replace_existing: bool = False


class PublicationCreate(BaseModel):
    platform: str
    url: str
    campaign: str = ""
    title: str = ""
    views_total: int = Field(default=0, ge=0)
    views_eligible: int = Field(default=0, ge=0)
    amount_brl: str = "0"
    status: str = "estimated"
    payment_reference: str = ""


class PublicationUpdate(BaseModel):
    status: str
    views_total: int = Field(ge=0)
    views_eligible: int = Field(ge=0)
    amount_brl: str
    payment_reference: str = ""


def create_app(data_dir: str | Path | None = None) -> FastAPI:
    root = Path(data_dir or os.environ.get("CORTESBYLRM_DATA")
                or (Path.home() / ".cortesbylrm")).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    projects_root = root / "projects"
    projects_root.mkdir(exist_ok=True)
    finance = PublicationLedger(root / "finance.sqlite3")
    lock = threading.RLock()
    executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="cortes-render")
    api = FastAPI(title="CortesByLRM Studio", version="0.2.0")
    api.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", "testserver"]
    )
    assets = Path(__file__).resolve().parent / "web"
    api.mount("/static", StaticFiles(directory=assets), name="static")

    @api.middleware("http")
    async def protect_local_mutations(request, call_next):
        """Bloqueia páginas de outros domínios tentando alterar dados no localhost."""
        if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
            origin = request.headers.get("origin")
            expected = f"{request.url.scheme}://{request.headers.get('host', '')}"
            site = request.headers.get("sec-fetch-site")
            if (origin is not None and origin != expected) or site == "cross-site":
                return JSONResponse({"detail": "Origem não autorizada."}, status_code=403)
        return await call_next(request)

    def directory(project_id: str) -> Path:
        if not ID_PATTERN.fullmatch(project_id):
            raise HTTPException(404, "Projeto não encontrado.")
        folder = projects_root / project_id
        if not (folder / "project.json").is_file():
            raise HTTPException(404, "Projeto não encontrado.")
        return folder

    def read_project(project_id: str) -> dict:
        return load_json(directory(project_id) / "project.json")

    def public_project(project: dict) -> dict:
        return {
            **project,
            "media_url": f"/api/projects/{project['id']}/media",
        }

    def save_project(project: dict) -> None:
        with lock:
            dump_json(directory(project["id"]) / "project.json", project)

    @api.get("/")
    def home():
        return FileResponse(assets / "index.html")

    @api.get("/api/health")
    def health():
        return {
            "status": "ok",
            "version": "0.2.0",
            "ffmpeg": bool(shutil.which("ffmpeg")),
            "ffprobe": bool(shutil.which("ffprobe")),
            "mode": "local-only",
            "whisper_available": bool(configured_whisper()),
            "transcription_limit_seconds": 900,
        }

    @api.get("/api/revenue")
    def revenue_summary():
        return finance.summary()

    @api.get("/api/publications")
    def publications():
        return finance.list()

    @api.post("/api/publications", status_code=201)
    def create_publication(record: PublicationCreate):
        try:
            return finance.create(**record.model_dump())
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @api.put("/api/publications/{publication_id}")
    def update_publication(publication_id: str, record: PublicationUpdate):
        if not ID_PATTERN.fullmatch(publication_id):
            raise HTTPException(404, "Publicação não encontrada.")
        try:
            return finance.update(publication_id, **record.model_dump())
        except KeyError as exc:
            raise HTTPException(404, "Publicação não encontrada.") from exc
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc

    @api.get("/api/projects")
    def list_projects():
        found = []
        for file in projects_root.glob("*/project.json"):
            try:
                project = load_json(file)
                found.append({
                    "id": project["id"], "title": project["title"],
                    "created_at": project["created_at"], "duration": project["duration"],
                    "source_name": project["source_name"],
                })
            except (OSError, ValueError, KeyError):
                continue
        return sorted(found, key=lambda row: row["created_at"], reverse=True)

    @api.post("/api/projects", status_code=201)
    async def upload_project(
        video: UploadFile = File(...),
        title: str = Form(""),
        rights_basis: str = Form(...),
        rights_evidence: str = Form(...),
        subtitles: UploadFile | None = File(default=None),
    ):
        try:
            check_rights(rights_basis, rights_evidence)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        suffix = Path(video.filename or "").suffix.lower()
        if suffix not in VIDEO_SUFFIXES:
            raise HTTPException(422, "Envie um arquivo MP4, MOV, MKV ou WEBM.")
        if not shutil.which("ffprobe"):
            raise HTTPException(503, "FFprobe não encontrado no computador.")
        project_id = uuid4().hex
        folder = projects_root / project_id
        folder.mkdir()
        source = folder / f"source{suffix}"
        try:
            count = 0
            with source.open("wb") as target:
                while chunk := await video.read(1024 * 1024):
                    count += len(chunk)
                    if count > MAX_VIDEO_BYTES:
                        raise HTTPException(413, "Vídeo ultrapassa 512 MiB nesta versão.")
                    target.write(chunk)
            if count == 0:
                raise HTTPException(422, "Vídeo vazio.")
            try:
                details = ffprobe_video(source)
            except (subprocess.SubprocessError, ValueError, json.JSONDecodeError) as exc:
                raise HTTPException(422, f"Vídeo inválido: {exc}") from exc

            cues = []
            if subtitles and subtitles.filename:
                raw = await subtitles.read(MAX_CAPTION_BYTES + 1)
                if len(raw) > MAX_CAPTION_BYTES:
                    raise HTTPException(413, "SRT maior que 2 MiB.")
                try:
                    text = raw.decode("utf-8-sig")
                except UnicodeDecodeError as exc:
                    raise HTTPException(422, "SRT deve estar em UTF-8.") from exc
                parsed = parse_srt(text)
                cues = [
                    {"start": cue.start, "end": cue.end, "text": cue.text}
                    for cue in parsed if cue.start < details["duration"]
                    and cue.end > cue.start
                ][:1500]
                (folder / "captions.srt").write_text(text, encoding="utf-8")

            clip_end = min(details["duration"], 45.0)
            project = {
                "id": project_id,
                "title": (title.strip() or Path(video.filename or "Vídeo").stem)[:100],
                "source_name": Path(video.filename or "Vídeo").name[:160],
                "source_suffix": suffix,
                "created_at": now(),
                "updated_at": now(),
                "duration": details["duration"],
                "width": details["width"],
                "height": details["height"],
                "has_audio": details["has_audio"],
                "rights": {
                    "basis": rights_basis,
                    "evidence": rights_evidence.strip()[:1000],
                    "verified": False,
                },
                "edit": {
                    "start": 0,
                    "end": clip_end,
                    "fit": "fit",
                    "focus_x": 50,
                    "cues": cues,
                    "approved": False,
                },
            }
            dump_json(folder / "project.json", project)
            return public_project(project)
        except Exception:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        finally:
            await video.close()
            if subtitles:
                await subtitles.close()

    @api.get("/api/projects/{project_id}")
    def get_project(project_id: str):
        return public_project(read_project(project_id))

    @api.get("/api/projects/{project_id}/media")
    def get_media(project_id: str):
        project = read_project(project_id)
        return FileResponse(directory(project_id) / f"source{project['source_suffix']}")

    @api.put("/api/projects/{project_id}/edit")
    def update_edit(project_id: str, edit: EditPayload):
        with lock:
            project = read_project(project_id)
            try:
                ensure_interval(edit.start, edit.end, project["duration"])
                if edit.fit not in {"fit", "fill"}:
                    raise ValueError("Modo deve ser fit ou fill.")
                for cue in edit.cues:
                    if not math.isfinite(cue.start) or not math.isfinite(cue.end):
                        raise ValueError("Legenda tem tempos inválidos.")
                    if cue.start >= cue.end or cue.end > project["duration"] + .05:
                        raise ValueError("Legenda fora do vídeo.")
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            project["edit"] = edit.model_dump()
            project["updated_at"] = now()
            save_project(project)
        return public_project(project)

    @api.get("/api/projects/{project_id}/suggestions")
    def suggest(project_id: str, limit: int = 5):
        project = read_project(project_id)
        cues = [Caption(**x) for x in project["edit"]["cues"]]
        if not cues:
            return {"suggestions": [], "message": "Importe legendas SRT para receber sugestões."}
        from .core import Cue
        suggestions = suggest_cuts(
            [Cue(x.start, x.end, x.text) for x in cues],
            limit=max(1, min(limit, 15)),
        )
        return {"suggestions": [vars(x) for x in suggestions]}

    def job_file(folder: Path, job_id: str) -> Path:
        if not ID_PATTERN.fullmatch(job_id):
            raise HTTPException(404, "Exportação não encontrada.")
        path = folder / "jobs" / f"{job_id}.json"
        if not path.is_file():
            raise HTTPException(404, "Exportação não encontrada.")
        return path

    def render_worker(project: dict, job_id: str) -> None:
        folder = projects_root / project["id"]
        file = folder / "jobs" / f"{job_id}.json"
        job = load_json(file)
        job["status"] = "running"
        job["updated_at"] = now()
        dump_json(file, job)
        workdir = folder / "exports" / job_id
        workdir.mkdir(parents=True, exist_ok=True)
        final = workdir / "corte.mp4"
        partial = workdir / "render.mp4"
        try:
            edit = project["edit"]
            source = folder / f"source{project['source_suffix']}"
            cues = [Caption(**x) for x in edit["cues"]]
            content = ass_content(cues, edit["start"], edit["end"])
            has_caption = "Dialogue:" in content
            if has_caption:
                (workdir / "captions.ass").write_text(content, encoding="utf-8")
            command = make_command(
                source, partial, edit["start"], edit["end"],
                fit=edit["fit"], focus_x=edit["focus_x"],
                captions_file=has_caption,
            )
            subprocess.run(
                command, cwd=workdir, capture_output=True, text=True,
                timeout=900, check=True,
            )
            partial.replace(final)
            job["status"] = "ready"
            job["download_url"] = f"/api/projects/{project['id']}/exports/{job_id}/download"
            job["bytes"] = final.stat().st_size
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            job["status"] = "failed"
            job["error"] = str(exc)[-500:]
        finally:
            job["updated_at"] = now()
            dump_json(file, job)

    @api.post("/api/projects/{project_id}/exports", status_code=202)
    def create_export(project_id: str, request: ExportRequest):
        if not request.acknowledge_review:
            raise HTTPException(422, "Confirme revisão editorial e dos direitos antes de exportar.")
        if not shutil.which("ffmpeg"):
            raise HTTPException(503, "FFmpeg não encontrado.")
        with lock:
            project = read_project(project_id)
            edit = project["edit"]
            try:
                ensure_interval(edit["start"], edit["end"], project["duration"])
                check_rights(project["rights"]["basis"], project["rights"]["evidence"])
            except ValueError as exc:
                raise HTTPException(422, str(exc)) from exc
            job_id = uuid4().hex
            folder = directory(project_id)
            record = {
                "id": job_id, "project_id": project_id, "status": "queued",
                "created_at": now(), "updated_at": now(),
            }
            dump_json(folder / "jobs" / f"{job_id}.json", record)
            executor.submit(render_worker, json.loads(json.dumps(project)), job_id)
            return record

    def transcription_worker(
        project_id: str, job_id: str, language: str, replace_existing: bool
    ) -> None:
        folder = projects_root / project_id
        file = folder / "jobs" / f"{job_id}.json"
        job = load_json(file)
        job["status"] = "running"
        job["updated_at"] = now()
        dump_json(file, job)
        try:
            project = read_project(project_id)
            source = folder / f"source{project['source_suffix']}"
            srt_file = run_transcription(
                source, folder / "transcriptions" / job_id, language
            )
            text = srt_file.read_text(encoding="utf-8-sig")
            cues = [
                {"start": x.start, "end": x.end, "text": x.text}
                for x in parse_srt(text)
                if x.start < project["duration"] and x.end > x.start
            ][:1500]
            if not cues:
                raise ValueError("Nenhuma fala reconhecida em formato SRT.")
            with lock:
                current = read_project(project_id)
                if current["edit"]["cues"] and not replace_existing:
                    raise ValueError(
                        "O projeto já recebeu legendas; reexecute com confirmação para substituir."
                    )
                current["edit"]["cues"] = cues
                current["updated_at"] = now()
                save_project(current)
            job["status"] = "ready"
            job["captions"] = len(cues)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            job["status"] = "failed"
            job["error"] = str(exc)[-500:]
        finally:
            job["updated_at"] = now()
            dump_json(file, job)

    @api.post("/api/projects/{project_id}/transcriptions", status_code=202)
    def create_transcription(project_id: str, request: TranscribeRequest):
        if request.language not in {"pt", "en", "auto"}:
            raise HTTPException(422, "Idioma inválido.")
        if configured_whisper() is None:
            raise HTTPException(
                503, "Whisper local não configurado. Instale whisper-cli e defina o modelo GGML."
            )
        with lock:
            project = read_project(project_id)
            if project["duration"] > 900:
                raise HTTPException(422, "Beta: transcrição limitada a 15 minutos de vídeo.")
            if not project["has_audio"]:
                raise HTTPException(422, "Vídeo sem faixa de áudio.")
            if project["edit"]["cues"] and not request.replace_existing:
                raise HTTPException(409, "Projeto já tem legendas. Confirme substituição.")
            job_id = uuid4().hex
            record = {
                "id": job_id, "project_id": project_id, "type": "transcription",
                "status": "queued", "created_at": now(), "updated_at": now(),
            }
            dump_json(directory(project_id) / "jobs" / f"{job_id}.json", record)
            executor.submit(
                transcription_worker, project_id, job_id,
                request.language, request.replace_existing,
            )
            return record

    @api.get("/api/projects/{project_id}/jobs/{job_id}")
    def generic_job_status(project_id: str, job_id: str):
        return load_json(job_file(directory(project_id), job_id))

    @api.get("/api/projects/{project_id}/exports/{job_id}")
    def export_status(project_id: str, job_id: str):
        return load_json(job_file(directory(project_id), job_id))

    @api.get("/api/projects/{project_id}/exports/{job_id}/download")
    def export_download(project_id: str, job_id: str):
        folder = directory(project_id)
        job = load_json(job_file(folder, job_id))
        if job["status"] != "ready":
            raise HTTPException(409, "Exportação ainda não terminou.")
        final = folder / "exports" / job_id / "corte.mp4"
        if not final.is_file():
            raise HTTPException(404, "Arquivo exportado não encontrado.")
        return FileResponse(final, filename=f"cortesbylrm-{project_id[:8]}.mp4",
                            media_type="video/mp4")

    return api


app = create_app()


def main() -> None:
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=int(os.environ.get("CORTESBYLRM_PORT", "8788")))


if __name__ == "__main__":
    main()
