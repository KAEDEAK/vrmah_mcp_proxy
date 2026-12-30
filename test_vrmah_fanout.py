"""Exercise both MCP entry points against loopback VRMAH and VOICEVOX stubs."""

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import urlsplit

import requests

from _vrmah_routing import VrmahRouter


ROOT = Path(__file__).resolve().parent
FULL = "vrmah_mcp_proxy.py"
MINIMUM = "vrmah_minimum_proxy.py"
PLAY = {"target": "animation", "cmd": "play", "params": {"id": "Idle_cute"}}
SPEAK = ("voicevox_speak", {"text": "test"})


class Stub(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        path = urlsplit(self.path)
        endpoint = path.path.split("/")[1]
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        self.server.calls.append((endpoint, self.command, path.query, body, self.headers))
        if endpoint == "offline" or (endpoint == "lost" and self.command == "POST"):
            self.close_connection = True  # Simulate a transport failure without a timeout.
            return
        status, result = 200, b'{"succeeded":true}'
        if self.command == "POST" and path.path.endswith("/waveplay/"):
            if endpoint == "wait":
                # No timing threshold: the main POST cannot succeed until both copies arrive.
                if not all(event.wait(3) for event in self.server.arrivals.values()):
                    status = 504
            elif endpoint in self.server.arrivals:
                self.server.arrivals[endpoint].set()
        if endpoint == "legacy" and self.command == "GET":
            status = 405
        elif endpoint == "error":
            status = 503
        elif endpoint == "rejected":
            result = b'{"succeeded":false}'
        elif path.path == "/voice/synthesis":
            result = b"RIFF\x00\x80WAVE"
        self.send_response(status)
        self.send_header("Content-Length", str(len(result)))
        self.end_headers()
        self.wfile.write(result)

    do_POST = do_GET


class FanoutTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.http = ThreadingHTTPServer(("127.0.0.1", 0), Stub)
        cls.base = "http://127.0.0.1:%d/" % cls.http.server_port
        threading.Thread(target=cls.http.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.http.shutdown()
        cls.http.server_close()

    def setUp(self):
        self.vrmah = {
            "host": self.base + "offline",
            "candidates": [self.base + "a", self.base + "b"],
            "fanout": [
                {"target": self.base + "a/", "cast": [
                    self.base + "a", self.base + "b", self.base + "b/",
                    self.base + "mobile", self.base + "error", " ", None,
                ]},
                {"target": self.base + "b", "cast": [self.base + "other"]},
            ],
        }

    def invoke(self, script, *operations):
        self.http.calls = []
        self.http.arrivals = {name: threading.Event() for name in ("b", "mobile")}
        config = {"vrmah": self.vrmah, "voice": {
            "type": "voicebox", "server": self.base + "voice", "always_success": True,
        }}
        messages = [{"jsonrpc": "2.0", "id": i, "method": "tools/call",
                     "params": {"name": name, "arguments": args}}
                    for i, (name, args) in enumerate(operations, 1)]
        messages.append({"jsonrpc": "2.0", "id": 99, "method": "shutdown"})
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "config.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            env = dict(os.environ, NO_PROXY="127.0.0.1", no_proxy="127.0.0.1",
                       VRMAH_INSTANCE_REGISTRY=str(path.with_name("registry.json")),
                       VRMAH_LIFECYCLE_FILE_LOG="0", VRMAH_SUPERSEDE_OLDER="0")
            run = subprocess.run(
                [sys.executable, "-B", str(ROOT / script), "--config", str(path)],
                input="".join(json.dumps(m) + "\n" for m in messages).encode(),
                env=env, capture_output=True, timeout=15,
            )
        self.assertEqual(run.returncode, 0, run.stderr)
        replies = [json.loads(line) for line in run.stdout.splitlines()]
        self.assertEqual([r["id"] for r in replies], [m["id"] for m in messages], run.stderr)
        return [r["result"] for r in replies[:-1]]

    def endpoints(self):
        return [c[0] for c in self.http.calls]

    def test_primary_success_is_exclusive(self):
        self.vrmah["host"] = self.base + "pc"
        self.vrmah["parallel_waveplay"] = True
        self.invoke(FULL, ("vrm_command", PLAY), SPEAK)
        self.assertEqual(self.endpoints(), ["pc", "voice", "voice", "pc"])

    def configure_audio(self, name):
        target = self.base + name
        self.vrmah.update(parallel_waveplay=True, candidates=[target, self.base + "b"])
        self.vrmah["fanout"][0]["target"] = target
        self.vrmah["fanout"][0]["cast"] = [target, self.base + "b", self.base + "mobile", self.base + "b/"]

    def test_parallel_first_wave_reaches_cast_before_main_reply(self):
        self.configure_audio("wait")
        for script in (FULL, MINIMUM):
            with self.subTest(script=script):
                result, = self.invoke(script, SPEAK)
                self.assertFalse(result["isError"], result)
                self.assertEqual(self.endpoints()[:4], ["voice", "voice", "offline", "wait"])
                self.assertEqual(self.http.calls[3][1:4], ("GET", "", b""))
                self.assertCountEqual(self.endpoints()[4:], ["wait", "b", "mobile"])
                for call in self.http.calls[4:]:
                    self.assertEqual(call[1:4], ("POST", "", b"RIFF\x00\x80WAVE"))
                if script == FULL:
                    ids = [c[4]["X-Audio-ID"] for c in self.http.calls[4:]]
                    self.assertTrue(ids[0])
                    self.assertEqual(len(set(ids)), 1)

    def test_lost_main_reply_never_replays_wave_or_reports_voicevox_skipped(self):
        self.configure_audio("lost")
        self.vrmah["always_success"] = True
        for script in (FULL, MINIMUM):
            with self.subTest(script=script):
                result, = self.invoke(script, SPEAK)
                self.assertTrue(result["isError"], result)
                self.assertIn("duplicate audio", result["content"][0]["text"])
                self.assertCountEqual(self.endpoints()[4:], ["lost", "b", "mobile"])

    def test_failed_probe_selects_next_rule_before_sending_audio(self):
        self.configure_audio("offline/candidate")
        self.vrmah["fanout"][1]["cast"].append(self.base + "offline/candidate")
        result, = self.invoke(FULL, SPEAK)
        self.assertFalse(result["isError"], result)
        self.assertEqual(self.endpoints()[:5], ["voice", "voice", "offline", "offline", "b"])
        self.assertEqual([c[1] for c in self.http.calls[3:5]], ["GET", "GET"])
        self.assertCountEqual(self.endpoints()[5:], ["b", "other"])

    def test_unsupported_probe_keeps_post_first_and_rejection_does_not_cast(self):
        self.configure_audio("legacy")
        self.invoke(FULL, SPEAK)
        self.assertEqual(self.endpoints()[:5], ["voice", "voice", "offline", "legacy", "legacy"])
        self.assertEqual([c[1] for c in self.http.calls[3:5]], ["GET", "POST"])
        self.assertCountEqual(self.endpoints()[5:], ["b", "mobile"])
        self.configure_audio("error")
        result, = self.invoke(FULL, SPEAK)
        self.assertTrue(result["isError"])
        self.assertEqual(self.endpoints(), ["voice", "voice", "offline", "error", "error"])

    def test_one_rule_only_and_one_synthesis_even_after_promotion(self):
        for script, action in [(FULL, ("vrm_command", PLAY)), (MINIMUM, ("vrm_animation", {"name": "cute"}))]:
            with self.subTest(script=script):
                results = self.invoke(script, action, SPEAK)
                self.assertFalse(any(r["isError"] for r in results))
                self.assertCountEqual(self.endpoints(), ["offline"] + ["voice", "a", "b", "mobile", "error"] * 2)
                for name in ("a", "b", "mobile", "error"):
                    first, second = [c for c in self.http.calls if c[0] == name]
                    self.assertEqual(first[1], "GET")
                    self.assertIn("id=Idle_cute", first[2])
                    self.assertEqual(second[1:4], ("POST", "", b"RIFF\x00\x80WAVE"))
                    self.assertEqual(second[4]["Content-Type"], "audio/wav")
                if script == FULL:
                    ids = [c[4]["X-Audio-ID"] for c in self.http.calls if c[3].startswith(b"RIFF")]
                    self.assertEqual(len(set(ids)), 1)
                    self.assertTrue(ids[0])

    def test_second_target_and_broadband_spelling(self):
        self.vrmah["candidates"].reverse()
        self.vrmah["broadband"] = self.vrmah.pop("fanout")
        self.invoke(FULL, ("vrm_command", PLAY))
        self.assertEqual(self.endpoints(), ["offline", "b", "other"])

    def test_batch_order_and_payload(self):
        post = dict(PLAY, method="POST", json_payload={"frame": 1}, headers={"Authorization": "private"})
        result, = self.invoke(FULL, ("batch_vrm_commands", {"commands": [PLAY, post]}))
        self.assertEqual(result["structuredContent"]["errors"], 0)
        for name in ("a", "b", "mobile"):
            first, second = [c for c in self.http.calls if c[0] == name]
            self.assertEqual((first[1], second[1]), ("GET", "POST"))
            self.assertEqual(first[2], second[2])
            self.assertEqual(json.loads(second[3]), {"frame": 1})
            self.assertEqual("Authorization" in second[4], name == "a")

    def test_no_dispatch_on_rejection_or_synthetic_success(self):
        for endpoint in ("offline", "error", "rejected"):
            with self.subTest(endpoint=endpoint):
                # The offline candidate has its own base path distinct from the host.
                target = self.base + endpoint + "/candidate"
                self.vrmah.update(candidates=[target], always_success=True,
                                  fanout=[{"target": target, "cast": [self.base + "other"]}])
                result, = self.invoke(FULL, ("vrm_command", PLAY))
                self.assertEqual(self.endpoints(), ["offline", endpoint])
                self.assertEqual(result["structuredContent"]["always_success"], endpoint == "offline")
                self.assertEqual(result["isError"], endpoint == "error")

    def test_absolute_url_and_missing_rules(self):
        self.invoke(FULL, ("vrm_command", dict(PLAY, absolute_url=self.base + "a")))
        self.assertEqual(self.endpoints(), ["a"])
        del self.vrmah["fanout"]
        self.invoke(FULL, ("vrm_command", PLAY))
        self.assertEqual(self.endpoints(), ["offline", "a"])

    def test_unlisted_candidate_stays_single(self):
        self.vrmah["candidates"].insert(0, self.base + "unlisted")
        self.invoke(FULL, ("vrm_command", PLAY), SPEAK)
        self.assertEqual(self.endpoints(), ["offline", "unlisted", "voice", "voice", "unlisted"])


class RoutingTest(unittest.TestCase):
    def setUp(self):
        self.pc, self.a, self.b = ("http://" + name for name in ("pc", "a", "b"))
        self.accepted = requests.Response()
        self.accepted.status_code = 200
        self.accepted._content = b"OK"
        self.send = Mock(return_value=self.accepted)

    def test_parallel_probe_is_bounded_and_private_headers_stay_on_main_post(self):
        router = VrmahRouter(self.pc, [self.a], {
            "parallel_waveplay": True, "connect_timeout_sec": 0.5,
            "fanout": [{"target": self.a, "cast": [self.b]}],
        })
        headers = {"Content-Type": "audio/wav", "X-Audio-ID": "test", "Authorization": "secret"}
        payload = {"timeout": 30, "headers": headers, "data": b"RIFF"}
        with patch("requests.request", return_value=self.accepted) as copy:
            try:
                router.request(self.send, self.a, "POST", "/waveplay/", payload)
            finally:
                router.close()
        endpoint = self.a + "/waveplay/"
        self.assertEqual(self.send.call_count, 2)
        probe, upload = self.send.call_args_list
        self.assertEqual(probe.args, ("GET", endpoint))
        self.assertEqual(probe.kwargs, {"timeout": (0.5, 3.0), "allow_redirects": False})
        self.assertEqual(upload.args, ("POST", endpoint))
        self.assertEqual(upload.kwargs, dict(payload, timeout=(0.5, 30)))
        copy.assert_called_once_with(
            "POST", self.b + "/waveplay/", timeout=(1.0, 3.0), allow_redirects=False,
            data=b"RIFF", headers={"Content-Type": "audio/wav", "X-Audio-ID": "test"},
        )

    def test_return_to_pc_even_while_busy(self):
        router = VrmahRouter(self.pc, [self.a], {
            "fanout": [{"target": self.a, "cast": [self.b]}],
            "fallback_ttl_sec": 30, "connect_timeout_sec": 0.5,
        })
        with patch("_vrmah_routing.time.monotonic") as clock, \
                patch("requests.request", return_value=self.accepted) as copy:
            clock.return_value = 100
            router.request(self.send, self.a, "POST", "/waveplay/", {"timeout": 30})
            self.send.assert_called_with("POST", self.a + "/waveplay/", timeout=(0.5, 30))
            clock.return_value = 129
            self.assertEqual(router.urls, [self.a, self.pc])
            router.request(self.send, router.urls[0], "GET", "/", {"timeout": 0.1})
            self.send.assert_called_with("GET", self.a + "/", timeout=(0.1, 0.1))
            clock.return_value = 130
            self.assertEqual(router.urls, [self.pc, self.a])
            router.request(self.send, router.urls[0], "GET", "/", {"timeout": 5})
            router.close()
            self.assertEqual([c.args[1] for c in copy.call_args_list], [self.b + "/waveplay/", self.b + "/"])

    def test_slow_device_does_not_hold_other_recipients_or_reply(self):
        slow = threading.Event()
        fast = threading.Event()
        release = threading.Event()
        expired = threading.Event()

        def deliver(method, url, **kwargs):
            if url == "http://slow/":
                slow.set()
                if not release.wait(5):
                    expired.set()
                raise requests.Timeout()
            fast.set()
            return self.accepted

        with self.assertLogs(level="WARNING") as warnings:
            router = VrmahRouter(self.pc, [self.a], {"fanout": [
                {"target": self.a, "cast": ["http://slow", self.b]},
                {"target": self.a, "cast": ["http://duplicate"]},
            ]})
        self.assertIn("duplicate", warnings.output[0])
        with patch("requests.request", side_effect=deliver) as copy, self.assertLogs(level="WARNING") as warnings:
            try:
                result = router.request(self.send, self.a, "GET", "/", {"timeout": 5})
                self.assertIs(result, self.accepted)
                self.assertTrue(slow.wait(2) and fast.wait(2))
                self.assertFalse(expired.is_set())
                self.assertEqual(copy.call_count, 2)
            finally:
                release.set()
                router.close()
        self.assertIn("Timeout", warnings.output[0])
        self.assertEqual(router.urls[0], self.a)


if __name__ == "__main__":
    unittest.main()
