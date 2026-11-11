import contextlib
import importlib.util
import io
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"


def load_script(name):
    spec = importlib.util.spec_from_file_location(name, SCRIPTS / f"{name}.py")
    if spec is None or spec.loader is None:
        raise RuntimeError(f"cannot load {name}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fetch_xiaoyuzhou = load_script("fetch_xiaoyuzhou")
transcribe = load_script("transcribe")
FETCH = SCRIPTS / "fetch_episode.sh"


class EpisodeUrlTests(unittest.TestCase):
    def test_valid_episode_urls(self):
        for url, expected in (
            ("https://xiaoyuzhoufm.com/episode/abc_123", "abc_123"),
            ("http://www.xiaoyuzhoufm.com/episode/A-z/", "A-z"),
        ):
            with self.subTest(url=url):
                self.assertEqual(fetch_xiaoyuzhou.episode_id(url), expected)

    def test_invalid_episode_urls(self):
        for url in (
            "https://example.com/episode/abc",
            "ftp://xiaoyuzhoufm.com/episode/abc",
            "https://xiaoyuzhoufm.com/podcast/abc",
            "https://xiaoyuzhoufm.com/episode/",
            "https://xiaoyuzhoufm.com/episode/a.b",
        ):
            with self.subTest(url=url), self.assertRaises(ValueError):
                fetch_xiaoyuzhou.episode_id(url)


class TranscriptionTests(unittest.TestCase):
    def invoke(self, audio, output):
        with patch.object(sys, "argv", ["transcribe.py", str(audio), str(output)]):
            return transcribe.main()

    def test_missing_input_does_not_create_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "transcript.txt"
            with patch("builtins.print") as printed:
                self.assertEqual(self.invoke(Path(tmp) / "missing.m4a", output), 1)
            self.assertFalse(output.exists())
            self.assertIn("missing or unreadable", " ".join(str(c) for c in printed.call_args_list))

    def test_missing_dependency_does_not_create_transcript(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio, output = Path(tmp) / "audio.m4a", Path(tmp) / "transcript.txt"
            audio.write_bytes(b"fixture audio")
            captured = io.StringIO()
            with patch.object(transcribe.importlib, "import_module", side_effect=ModuleNotFoundError("missing", name="faster_whisper")), contextlib.redirect_stdout(captured):
                self.assertEqual(self.invoke(audio, output), 1)
            self.assertFalse(output.exists())
            self.assertIn("dependency is missing", captured.getvalue())

    def test_empty_transcript_does_not_create_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio, output = Path(tmp) / "audio.m4a", Path(tmp) / "transcript.txt"
            audio.write_bytes(b"fixture audio")
            model = types.SimpleNamespace(transcribe=lambda *a, **k: ([], types.SimpleNamespace(language="zh", duration=1)))
            whisper = types.SimpleNamespace(WhisperModel=lambda *a, **k: model)
            captured = io.StringIO()
            with patch.object(transcribe.importlib, "import_module", return_value=whisper), contextlib.redirect_stdout(captured):
                self.assertEqual(self.invoke(audio, output), 1)
            self.assertFalse(output.exists())
            self.assertIn("no transcript text", captured.getvalue().lower())

    def test_existing_transcript_is_preserved_before_transcription(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio, output = Path(tmp) / "audio.m4a", Path(tmp) / "transcript.txt"
            audio.write_bytes(b"fixture audio")
            output.write_bytes(b"keep existing transcript")
            with patch.object(transcribe.importlib, "import_module") as load_whisper:
                self.assertEqual(self.invoke(audio, output), 1)
            load_whisper.assert_not_called()
            self.assertEqual(output.read_bytes(), b"keep existing transcript")

    def test_transcription_refuses_output_created_during_processing(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio, output = Path(tmp) / "audio.m4a", Path(tmp) / "transcript.txt"
            audio.write_bytes(b"fixture audio")
            segments = [types.SimpleNamespace(start=0, end=1.25, text="合成文本")]
            def transcribe_audio(*args, **kwargs):
                output.write_bytes(b"concurrent writer")
                return segments, types.SimpleNamespace(language="zh", duration=1.25)
            model = types.SimpleNamespace(transcribe=transcribe_audio)
            whisper = types.SimpleNamespace(WhisperModel=lambda *a, **k: model)
            with patch.object(transcribe.importlib, "import_module", return_value=whisper):
                self.assertEqual(self.invoke(audio, output), 1)
            self.assertEqual(output.read_bytes(), b"concurrent writer")

    def test_mocked_transcription_writes_only_returned_text(self):
        with tempfile.TemporaryDirectory() as tmp:
            audio, output = Path(tmp) / "audio.m4a", Path(tmp) / "transcript.txt"
            audio.write_bytes(b"fixture audio")
            segments = [types.SimpleNamespace(start=0, end=1.25, text="  合成测试文本  ")]
            model = types.SimpleNamespace(transcribe=lambda *a, **k: (segments, types.SimpleNamespace(language="zh", duration=1.25)))
            whisper = types.SimpleNamespace(WhisperModel=lambda *a, **k: model)
            with patch.object(transcribe.importlib, "import_module", return_value=whisper):
                self.assertEqual(self.invoke(audio, output), 0)
            self.assertEqual(output.read_text(encoding="utf-8"), "[0.0s-1.2s] 合成测试文本\n")


class FetchEpisodeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.fakebin = self.root / "bin"
        self.fakebin.mkdir()
        self.log = self.root / "curl.jsonl"
        curl = self.fakebin / "curl"
        curl.write_text('''#!/usr/bin/env python3
import json, os, pathlib, sys
args = sys.argv[1:]
with open(os.environ["CURL_LOG"], "a") as log: log.write(json.dumps(args) + "\\n")
url = next((arg for arg in args if (arg.startswith("http://") or arg.startswith("https://")) and arg != os.environ.get("FAKE_PROXY")), "")
out = args[args.index("-o") + 1]
mode = os.environ.get("CURL_MODE", "success")
if "itunes.apple.com/search" in url:
    data = {"results": [{"feedUrl": "https://feed.invalid/rss"}]}
    if mode == "bad-search": data = {"results": "bad"}
    pathlib.Path(out).write_text(json.dumps(data))
elif url == "https://feed.invalid/rss":
    feeds = {
    "success": '<rss><channel><item><title>Fixture episode</title><enclosure url="https://audio.invalid/ep.m4a"/></item></channel></rss>',
        "malformed-rss": '<rss><channel>',
        "empty-rss": '<rss><channel /></rss>',
        "missing-enclosure": '<rss><channel><item><title>Fixture episode</title></item></channel></rss>',
        "invalid-enclosure": '<rss><channel><item><title>Fixture episode</title><enclosure url="file:///tmp/no"/></item></channel></rss>',
        "episode-match": '<rss><channel><item><guid>latest</guid><title>Latest episode</title><enclosure url="https://audio.invalid/ep.m4a"/></item><item><link>https://xiaoyuzhoufm.com/episode/episode-42</link><title>Requested episode</title><enclosure url="https://audio.invalid/episode-42.m4a"/></item></channel></rss>',
        "episode-no-match": '<rss><channel><item><guid>latest</guid><title>Latest episode</title><enclosure url="https://audio.invalid/ep.m4a"/></item></channel></rss>',
    }
    pathlib.Path(out).write_text(feeds.get(mode, feeds["success"]))
elif url in ("https://audio.invalid/ep.m4a", "https://audio.invalid/episode-42.m4a"):
    pathlib.Path(out).write_bytes(url.encode())
else:
    sys.exit("unexpected URL: " + url)
''', encoding="utf-8")
        curl.chmod(0o755)

    def tearDown(self):
        self.temp.cleanup()

    def run_fetch(self, *args, mode="success", output_dir=None):
        env = os.environ.copy()
        env.update({"PATH": f"{self.fakebin}:{env['PATH']}", "CURL_LOG": str(self.log), "CURL_MODE": mode})
        for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
            env.pop(key, None)
        if output_dir is not None:
            env["HTTPS_PROXY"] = "http://proxy.invalid:8080"
            env["FAKE_PROXY"] = env["HTTPS_PROXY"]
            args += ("--output-dir", str(output_dir))
        return subprocess.run(["bash", str(FETCH), *args], text=True, capture_output=True, env=env)

    def calls(self):
        if not self.log.exists():
            return []
        return [__import__("json").loads(line) for line in self.log.read_text().splitlines()]

    def test_output_isolation_encoding_proxy_redirects_and_fake_responses(self):
        out1, out2 = self.root / "first", self.root / "second"
        out1.mkdir()
        out2.mkdir()
        protected = out2 / "podcast_episode.m4a"
        protected.write_bytes(b"keep existing file")
        result = self.run_fetch("名字 with space", output_dir=out1)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((out1 / "podcast_episode.m4a").exists())
        self.assertEqual(protected.read_bytes(), b"keep existing file")
        self.assertTrue((out1 / "podcast_feed.xml").exists())
        self.assertTrue((out1 / "podcast_episode_info.txt").exists())
        self.assertFalse((out1 / ".podcast_search.json").exists())
        calls = self.calls()
        self.assertEqual(len(calls), 3)
        for call in calls:
            self.assertIn("-L", call)
        self.assertEqual(calls[0][calls[0].index("-x") + 1], "http://proxy.invalid:8080")
        search_url = next(arg for arg in calls[0] if "itunes.apple.com" in arg)
        self.assertIn("term=%E5%90%8D%E5%AD%97%20with%20space", search_url)

    def test_default_temp_output_directories_are_unique(self):
        env = os.environ.copy()
        env.update({"PATH": f"{self.fakebin}:{env['PATH']}", "CURL_LOG": str(self.log), "CURL_MODE": "success", "TMPDIR": str(self.root)})
        for key in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
            env.pop(key, None)
        results = [subprocess.run(["bash", str(FETCH), "Show"], text=True, capture_output=True, env=env) for _ in range(2)]
        self.assertTrue(all(r.returncode == 0 for r in results), [r.stderr for r in results])
        dirs = [next(line.split(": ", 1)[1] for line in r.stdout.splitlines() if line.startswith("Output directory:")) for r in results]
        self.assertEqual(len(set(dirs)), 2)
        self.assertTrue(all((Path(d) / "podcast_episode.m4a").exists() for d in dirs))

    def test_malformed_empty_and_invalid_rss_fail_actionably(self):
        cases = (("malformed-rss", "could not parse RSS"), ("empty-rss", "contains no episodes"), ("missing-enclosure", "no valid HTTP(S) enclosure"), ("invalid-enclosure", "no valid HTTP(S) enclosure"))
        for mode, message in cases:
            with self.subTest(mode=mode):
                out = self.root / mode
                result = self.run_fetch("Show", mode=mode, output_dir=out)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)
                self.assertFalse((out / "podcast_episode.m4a").exists())

    def test_invalid_search_response_fails_actionably(self):
        result = self.run_fetch("Show", mode="bad-search", output_dir=self.root / "bad-search")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no results list", result.stderr)
        self.assertFalse((self.root / "bad-search" / "podcast_episode.m4a").exists())

    def test_requested_episode_matches_rss_link_instead_of_latest(self):
        out = self.root / "exact-episode"
        result = self.run_fetch("Show", "--episode-id", "episode-42", mode="episode-match", output_dir=out)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("Requested episode", result.stdout)
        self.assertEqual((out / "podcast_episode.m4a").read_bytes(), b"https://audio.invalid/episode-42.m4a")

    def test_requested_episode_no_match_fails_without_downloading_latest(self):
        out = self.root / "no-episode"
        result = self.run_fetch("Show", "--episode-id", "episode-42", mode="episode-no-match", output_dir=out)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requested episode ID", result.stderr)
        self.assertFalse((out / "podcast_episode.m4a").exists())
        self.assertEqual(len(self.calls()), 2)

    def test_existing_output_files_are_preserved_and_refused_before_network(self):
        for filename in ("podcast_feed.xml", "podcast_episode.m4a", "podcast_episode_info.txt", ".podcast_search.json", ".podcast_audio_url"):
            with self.subTest(filename=filename):
                out = self.root / filename.replace(".", "_")
                out.mkdir()
                existing = out / filename
                existing.write_bytes(b"do not overwrite")
                result = self.run_fetch("Show", output_dir=out)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("already exists", result.stderr)
                self.assertEqual(existing.read_bytes(), b"do not overwrite")
                self.assertEqual(self.calls(), [])
                self.log.unlink(missing_ok=True)


if __name__ == "__main__":
    unittest.main()
