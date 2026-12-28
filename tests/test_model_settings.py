"""Loopback-only settings tests using a fabricated factory configuration."""

import copy
import http.client
import json
import runpy
import sys
import tempfile
import threading
import unittest
from pathlib import Path

FACTORY = Path(__file__).resolve().parents[1] / "factory"
sys.path.insert(0, str(FACTORY / "bin"))
SERVER = runpy.run_path(str(FACTORY / "bin" / "model-settings"))["SettingsServer"]


class ModelSettingsTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.factory = Path(temporary.name)
        (self.factory / "model-settings.html").write_bytes((FACTORY / "model-settings.html").read_bytes())
        self.config = self.factory / "config.json"
        self.original = {
            "concurrency": 1, "max_rounds": 2, "auto_merge": False, "merge_method": "merge",
            "base_branch": "main", "single_issue_model": "fake-legacy",
            "models": dict.fromkeys(("intake", "spec-writer", "builder", "approver"), "fake-worker"),
            "routing": {risk: {"code": "fake-code"} for risk in ("low", "medium", "high")},
            "surface_reviewers": {"ui": {"ux": "fake-ux", "ui": "fake-ui"},
                                  "security": {"security": "fake-security"}},
            "labels": {"queue": "eligible", "needs_info": "question", "needs_human": "manual"},
            "protected_paths": ["factory/bin/*"], "ports": {"base": 7000, "step": 3},
            "unrelated": "fabricated-not-for-browser",
        }
        self.config.write_text(json.dumps(self.original))
        self.start()
        self.addCleanup(self.stop)

    def start(self):
        self.server = SERVER(self.factory, port=0)
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01})
        self.thread.start()

    def stop(self):
        self.server.shutdown()
        self.thread.join()
        self.server.server_close()

    def request(self, method="GET", path="/api/models", data=None, **headers):
        body = json.dumps(data).encode() if data is not None else None
        if body is not None:
            headers.setdefault("Origin", f"http://{self.server.authority}")
            headers.setdefault("Content-Type", "application/json")
        connection = http.client.HTTPConnection(*self.server.server_address, timeout=2)
        try:
            connection.request(method, path, body, headers)
            reply = connection.getresponse()
            raw = reply.read()
            return reply.status, json.loads(raw) if reply.headers.get_content_type() == "application/json" else raw
        finally:
            connection.close()

    def test_save_reloads_after_restart_without_changing_unrelated_config(self):
        status, page = self.request(path="/")
        self.assertEqual(status, 200)
        self.assertIn(b"Save settings", page)
        _, first = self.request()
        self.assertEqual(set(first["settings"]["nominated_models"].values()), {"fake-legacy"})
        self.assertNotIn("fabricated-not-for-browser", json.dumps(first))
        self.assertNotIn("single_issue_model", first["settings"])
        first["settings"]["nominated_models"]["builder"] = "fake-build"
        first["settings"]["routing"]["high"]["code"] = "fake-high"
        self.config.chmod(0o600)
        status, saved = self.request("POST", data=first)
        self.assertEqual(status, 200)
        self.assertNotEqual(saved["revision"], first["revision"])
        self.stop()
        self.start()
        self.assertEqual(self.request(), (200, saved))
        expected = {**self.original, **first["settings"]}
        self.assertEqual(json.loads(self.config.read_text()), expected)
        self.assertEqual(self.config.stat().st_mode & 0o777, 0o600)

    def test_refuses_stale_invalid_and_non_model_writes_without_saving(self):
        _, first = self.request()
        self.config.write_text(json.dumps({**self.original, "max_rounds": 5}))
        before = self.config.read_bytes()
        self.assertEqual(self.request("POST", data=first)[0], 409)
        _, current = self.request()
        disallowed = [
            {"routing": {"low": {"code": "fake-other"}}},
            {"nominated_models": {"builder": "fake-build"}},
            {"models": {**current["settings"]["models"], "builder": "Auto"}},
            {"base_branch": "example"},
        ]
        for updates in disallowed:
            with self.subTest(fields=tuple(updates)):
                payload = {**current, "settings": {**current["settings"], **updates}}
                self.assertEqual(self.request("POST", data=payload)[0], 400)
                self.assertEqual(self.config.read_bytes(), before)

    def test_rejects_untrusted_host_origin_content_type_and_paths(self):
        _, current = self.request()
        before = self.config.read_bytes()
        for headers, status in [
            ({"Host": "elsewhere.invalid"}, 403),
            ({"Origin": "http://elsewhere.invalid"}, 403),
            ({"Origin": "null"}, 403),
            ({"Content-Type": "text/plain"}, 400),
        ]:
            with self.subTest(headers=headers):
                self.assertEqual(self.request("POST", data=copy.deepcopy(current), **headers)[0], status)
        self.assertEqual(self.request("POST", data=current, path="/")[0], 404)
        for path in ("/config.json", "/jobs/", "/../config.json"):
            self.assertEqual(self.request(path=path)[0], 404)
        self.assertEqual(self.config.read_bytes(), before)
