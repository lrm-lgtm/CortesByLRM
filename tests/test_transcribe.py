"""Verifica a integração local whisper.cpp com um executável falso controlado.

A execução do modelo real não é simulada como se comprovasse precisão de IA;
o teste cobre apenas a integração com o processo e a atualização do projeto.
"""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest
from unittest.mock import patch

from cortesbylrm.studio_transcribe import configured_whisper, transcript_commands


class WhisperUnitTests(unittest.TestCase):
    def test_unconfigured_returns_none(self):
        with patch.dict(os.environ, {"CORTESBYLRM_WHISPER_MODEL":""}):
            self.assertIsNone(configured_whisper())

    def test_commands_are_argument_arrays(self):
        extract, command, output = transcript_commands(
            "ffmpeg", "whisper-cli", Path("modelo.bin"), Path("video.mp4"),
            Path("work"), "pt",
        )
        self.assertEqual(command[0], "whisper-cli")
        self.assertIn("-osrt", command)
        self.assertEqual(output.suffix, ".srt")
        self.assertIn("pcm_s16le", extract)
        with self.assertRaises(ValueError):
            transcript_commands("ffmpeg", "x", Path("m"), Path("v"), Path("work"), "xx")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg não disponível")
class WhisperHttpTests(unittest.TestCase):
    def test_offline_transcription_workflow_with_stub(self):
        from fastapi.testclient import TestClient
        from cortesbylrm.studio import create_app

        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            video = folder / "test.mp4"
            subprocess.run([
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=black:s=160x90:r=5:d=4",
                "-f", "lavfi", "-i", "sine=frequency=410:duration=4",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(video),
            ], check=True, capture_output=True, timeout=30)

            model = folder / "ggml-test.bin"
            model.write_text("dummy model (not a real speech model)")
            binary = folder / "whisper-cli-stub"
            binary.write_text(
                "#!/usr/bin/env python3\n"
                "import sys\nfrom pathlib import Path\n"
                "out = sys.argv[sys.argv.index('-of') + 1]\n"
                "Path(out + '.srt').write_text("
                "'1\\n00:00:00,000 --> 00:00:02,000\\nFala reconhecida no teste.\\n',"
                "encoding='utf-8')\n",
                encoding="utf-8",
            )
            binary.chmod(0o755)
            with patch.dict(os.environ, {
                "CORTESBYLRM_WHISPER_CLI": str(binary),
                "CORTESBYLRM_WHISPER_MODEL": str(model),
            }):
                with TestClient(create_app(folder / "workspace")) as client:
                    self.assertTrue(client.get("/api/health").json()["whisper_available"])
                    with video.open("rb") as media:
                        upload = client.post(
                            "/api/projects",
                            data={
                                "rights_basis": "proprio",
                                "rights_evidence": "Vídeo sintético de teste",
                            },
                            files={"video": ("test.mp4", media, "video/mp4")},
                        )
                    self.assertEqual(upload.status_code, 201, upload.text)
                    pid = upload.json()["id"]
                    result = client.post(
                        f"/api/projects/{pid}/transcriptions",
                        json={"language": "pt"},
                    )
                    self.assertEqual(result.status_code, 202, result.text)
                    jobid = result.json()["id"]
                    deadline = time.monotonic() + 30
                    while time.monotonic() < deadline:
                        state = client.get(f"/api/projects/{pid}/jobs/{jobid}").json()
                        if state["status"] in {"ready", "failed"}:
                            break
                        time.sleep(.1)
                    else:
                        self.fail("Job de transcrição não terminou.")
                    self.assertEqual(state["status"], "ready", state)
                    project = client.get(f"/api/projects/{pid}").json()
                    self.assertEqual(project["edit"]["cues"][0]["text"],
                                     "Fala reconhecida no teste.")
                    duplicate = client.post(
                        f"/api/projects/{pid}/transcriptions",
                        json={"language":"pt", "replace_existing": False},
                    )
                    self.assertEqual(duplicate.status_code, 409)
                    wrong = client.post(
                        f"/api/projects/{pid}/transcriptions",
                        json={"language":"xx", "replace_existing": True},
                    )
                    self.assertEqual(wrong.status_code, 422)


if __name__ == "__main__":
    unittest.main()
