import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import web_app
from src.analyze_channel import analyze_channel, build_stats


class WebAppTest(unittest.TestCase):
    def test_collection_and_codex_handoff(self):
        entries = [
            {"id": "abcdefghijk", "title": "Vídeo A", "view_count": 100, "upload_date": "20260101"},
            {"id": "lmnopqrstuv", "title": "Vídeo B", "view_count": 400, "upload_date": "20260102"},
        ]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            phases = []
            with patch("src.analyze_channel.fetch_channel", return_value={"title": "Canal", "entries": entries}):
                path, stats, videos = analyze_channel("https://www.youtube.com/@canal", root, on_status=lambda phase, detail: phases.append(phase))
            self.assertEqual(stats["median_views"], 250)
            self.assertEqual(len(videos), 2)
            self.assertEqual(phases, ["connect", "prepare", "save"])
            self.assertEqual(len(json.loads((path / "channel_analysis.json").read_text())["videos"]), 2)
            self.assertIn("Distingue datos observados de hipótesis", (path / "prompt_analysis.txt").read_text())

            def fake_codex(command, **kwargs):
                self.assertIn("read-only", command)
                self.assertIn("Vídeo A", kwargs["input"])
                Path(command[command.index("-o") + 1]).write_text("# Informe\n\nHallazgo.")
                return type("Result", (), {"returncode": 0})()

            phases = []
            with patch.object(web_app, "OUTPUT_ROOT", root), patch.object(web_app.subprocess, "run", side_effect=fake_codex):
                self.assertEqual(web_app.analyze_with_codex(path.name, lambda phase, detail: phases.append(phase)), path.name)
            self.assertEqual(phases, ["prepare", "generate", "save"])
            self.assertTrue((path / "codex_analysis.md").is_file())

    def test_rejects_non_channel_urls(self):
        for value in ("https://example.com/@canal", "https://www.youtube.com/watch?v=abcdefghijk"):
            with self.assertRaises(ValueError):
                web_app.channel_url(value)

    def test_stats_keep_exact_median_and_all_weak_videos(self):
        videos = [
            {"title": str(index), "url": "https://www.youtube.com/watch?v=abcdefghijk", "views": views, "date": None, "duration": None}
            for index, views in enumerate([100] * 11 + [1001] * 11)
        ]
        stats = build_stats(videos)
        self.assertEqual(stats["median_views"], 550.5)
        self.assertEqual(len(stats["weak_videos"]), 11)

    def test_job_reports_phase_and_completion(self):
        started = threading.Event()
        finish = threading.Event()

        def task(progress):
            progress("fetch", "Leyendo vídeos")
            started.set()
            finish.wait(2)
            return "canal_1"

        job_id = web_app.submit("collect", task)
        self.assertTrue(started.wait(2))
        with web_app.LOCK:
            self.assertEqual(web_app.JOBS[job_id]["phase"], "fetch")
        finish.set()
        web_app.WORKERS.submit(lambda: None).result(timeout=2)
        with web_app.LOCK:
            self.assertEqual(web_app.JOBS[job_id]["status"], "done")
            self.assertEqual(web_app.JOBS[job_id]["run"], "canal_1")


if __name__ == "__main__":
    unittest.main()
