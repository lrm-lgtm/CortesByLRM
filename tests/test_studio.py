"""Testes do renderizador e integração real HTTP -> FFmpeg -> MP4."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import time
import unittest

from cortesbylrm.studio_render import (
    Caption, ass_content, ensure_interval, ffprobe_video, make_command, safe_ass_text,
)


class RenderUnitTests(unittest.TestCase):
    def test_intervals(self):
        ensure_interval(1, 2, 5)
        for start, end, duration in ((-1, 2, 5), (2, 1, 5), (0, 6, 5), (0, 300, 300)):
            with self.assertRaises(ValueError):
                ensure_interval(start, end, duration)

    def test_ass_escapes_user_input(self):
        clean = safe_ass_text(r"{\pos(1,2)} teste \N e mais")
        self.assertNotIn("{", clean)
        self.assertNotIn("}", clean)
        self.assertNotIn(r"\pos", clean)
        ass = ass_content(
            [Caption(start=2, end=9, text="Teste de legenda!")], start=4, end=7
        )
        self.assertIn("Dialogue: 0,0:00:00.00,0:00:03.00", ass)

    def test_crop_command(self):
        cmd = make_command(Path("source.mp4"), Path("export.mp4"), 0, 2,
                           fit="fill", focus_x=0, captions_file=True, canvas=(180, 320))
        self.assertIn("crop=180:320", " ".join(cmd))
        self.assertIn("ass=captions.ass", " ".join(cmd))
        self.assertNotIn("sh", cmd)
        with self.assertRaises(ValueError):
            make_command(Path("x"), Path("y"), 0, 1, fit="invalid")


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg não instalado")
class StudioHttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from fastapi.testclient import TestClient
        from cortesbylrm.studio import create_app
        cls.tmp = tempfile.TemporaryDirectory()
        cls.root = Path(cls.tmp.name)
        cls.source = cls.root / "sample.mp4"
        subprocess.run(
            [
                "ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
                "-f", "lavfi", "-i", "color=c=blue:s=160x90:r=4:d=21",
                "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=8000:duration=21",
                "-shortest", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                "-c:a", "aac", str(cls.source),
            ],
            check=True, capture_output=True, timeout=45,
        )
        cls.client = TestClient(create_app(cls.root / "workspace"))
        cls.srt = (
            "1\n00:00:00,000 --> 00:00:05,000\n"
            "Como podemos contar uma história com um bom começo?\n\n"
            "2\n00:00:05,000 --> 00:00:10,000\n"
            "Primeiro organizamos a mensagem e verificamos todos os fatos.\n\n"
            "3\n00:00:10,000 --> 00:00:15,000\n"
            "Depois explicamos os pontos principais de maneira bem clara.\n\n"
            "4\n00:00:15,000 --> 00:00:20,000\n"
            "E concluímos mostrando um exemplo com sentido completo.\n"
        )

    @classmethod
    def tearDownClass(cls):
        cls.client.close()
        cls.tmp.cleanup()

    def _upload(self):
        with self.source.open("rb") as video:
            result = self.client.post(
                "/api/projects",
                data={
                    "title": "Corte de demonstração",
                    "rights_basis": "proprio",
                    "rights_evidence": "Vídeo gerado sinteticamente pelo teste",
                },
                files={
                    "video": ("sample.mp4", video, "video/mp4"),
                    "subtitles": ("captions.srt", self.srt.encode(), "text/plain"),
                },
            )
        self.assertEqual(result.status_code, 201, result.text)
        return result.json()

    def test_home_and_health(self):
        page = self.client.get("/")
        self.assertEqual(page.status_code, 200)
        self.assertIn("CortesByLRM", page.text)
        self.assertEqual(self.client.get("/api/health").json()["status"], "ok")

    def test_rejects_invalid_basis_and_missing_project(self):
        with self.source.open("rb") as video:
            r = self.client.post(
                "/api/projects",
                files={"video": ("sample.mp4", video, "video/mp4")},
                data={"rights_basis": "sem_direito", "rights_evidence": "x"},
            )
        self.assertEqual(r.status_code, 422)
        self.assertEqual(self.client.get("/api/projects/" + "e" * 32).status_code, 404)

    def test_project_editor_and_real_mp4_export(self):
        project = self._upload()
        project_id = project["id"]
        self.assertAlmostEqual(project["duration"], 21, delta=.2)
        self.assertEqual(len(project["edit"]["cues"]), 4)
        self.assertFalse(project["rights"]["verified"])
        self.assertTrue(any(x["id"] == project_id for x in self.client.get("/api/projects").json()))
        response = self.client.get("/api/projects/" + project_id + "/suggestions")
        self.assertEqual(response.status_code, 200)
        self.assertGreaterEqual(len(response.json()["suggestions"]), 1)
        media = self.client.get(
            "/api/projects/" + project_id + "/media", headers={"Range": "bytes=0-255"}
        )
        self.assertIn(media.status_code, (200, 206))

        edited = dict(project["edit"])
        edited.update({
            "start": 1.0, "end": 3.0, "fit": "fill", "focus_x": 40,
            "cues": [{"start": 0.5, "end": 2.5, "text": "Teste de legenda embutida"}],
            "approved": False,
        })
        saved = self.client.put("/api/projects/" + project_id + "/edit", json=edited)
        self.assertEqual(saved.status_code, 200, saved.text)
        self.assertEqual(saved.json()["edit"]["fit"], "fill")
        invalid = self.client.put(
            "/api/projects/" + project_id + "/edit",
            json={**edited, "end": 500},
        )
        self.assertEqual(invalid.status_code, 422)

        denied = self.client.post(
            "/api/projects/" + project_id + "/exports", json={"acknowledge_review": False}
        )
        self.assertEqual(denied.status_code, 422)
        allowed = self.client.post(
            "/api/projects/" + project_id + "/exports", json={"acknowledge_review": True}
        )
        self.assertEqual(allowed.status_code, 202, allowed.text)
        job = allowed.json()
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            current = self.client.get(
                "/api/projects/" + project_id + "/exports/" + job["id"]
            ).json()
            if current["status"] in ("ready", "failed"):
                break
            time.sleep(.25)
        else:
            self.fail("Exportação FFmpeg não terminou em 120 segundos.")
        self.assertEqual(current["status"], "ready", current)
        download = self.client.get(
            "/api/projects/" + project_id + "/exports/" + job["id"] + "/download"
        )
        self.assertEqual(download.status_code, 200)
        self.assertGreater(len(download.content), 1000)
        path = self.root / "export-verified.mp4"
        path.write_bytes(download.content)
        details = ffprobe_video(path)
        self.assertEqual(details["width"], 1080)
        self.assertEqual(details["height"], 1920)
        self.assertAlmostEqual(details["duration"], 2, delta=.5)


if __name__ == "__main__":
    unittest.main()
