import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import web_app
from src.analyze_channel import analyze_channel


class WebAppTest(unittest.TestCase):
    def test_collection_and_codex_handoff(self):
        entries = [
            {"id": "abcdefghijk", "title": "Vídeo A", "view_count": 100, "upload_date": "20260101"},
            {"id": "lmnopqrstuv", "title": "Vídeo B", "view_count": 400, "upload_date": "20260102"},
        ]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with patch("src.analyze_channel.fetch_channel", return_value={"title": "Canal", "entries": entries}):
                path, stats, videos = analyze_channel("https://www.youtube.com/@canal", root)
            self.assertEqual(stats["median_views"], 250)
            self.assertEqual(len(videos), 2)
            self.assertEqual(len(json.loads((path / "channel_analysis.json").read_text())["videos"]), 2)
            self.assertIn("Distingue datos observados de hipótesis", (path / "prompt_analysis.txt").read_text())

            def fake_codex(command, **kwargs):
                self.assertIn("read-only", command)
                self.assertIn("Vídeo A", kwargs["input"])
                Path(command[command.index("-o") + 1]).write_text("# Informe\n\nHallazgo.")
                return type("Result", (), {"returncode": 0})()

            with patch.object(web_app, "OUTPUT_ROOT", root), patch.object(web_app.subprocess, "run", side_effect=fake_codex):
                self.assertEqual(web_app.analyze_with_codex(path.name), path.name)
            self.assertTrue((path / "codex_analysis.md").is_file())

    def test_rejects_non_channel_urls(self):
        for value in ("https://example.com/@canal", "https://www.youtube.com/watch?v=abcdefghijk"):
            with self.assertRaises(ValueError):
                web_app.channel_url(value)


if __name__ == "__main__":
    unittest.main()
