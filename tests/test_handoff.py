"""Isolated regression checks for installations, handoff retries and user interrupts."""
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

SOURCE = Path(__file__).resolve().parents[1] / "skills/mattskills-enhanced/scripts/handoff.py"
spec = importlib.util.spec_from_file_location("handoff", SOURCE)
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


class HandoffTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        patches = [patch.object(h, "ROOT", self.root), patch.object(h, "DATABASE", self.root/"ledger.db"),
                   patch.object(h, "HANDLER", self.root/"mattskills_handoff.py"),
                   patch.dict(os.environ, {"CODEX_HOME":str(self.root/"codex")})]
        for item in patches:
            item.start()
            self.addCleanup(item.stop)

    def cli(self, *args):
        with patch.object(sys, "argv", ["handoff", *args]):
            return h.main()

    def event(self, name, session):
        return h.event({"session_id":session, "cwd":str(self.root), "hook_event_name":name})

    @unittest.skipUnless(os.name == "nt", "Windows hook installation")
    def test_preserve_repair_skip(self):
        cfg = self.root/"codex"/"hooks.json"
        cfg.parent.mkdir()
        other = {"hooks":[{"type":"command","command":"notify"}]}
        cfg.write_text(json.dumps({"hooks":{"Stop":[other]}}))
        self.assertEqual(h.ensure("codex")["action"], "installed/repaired")
        self.assertEqual(h.ensure("codex")["action"], "skipped")
        h.HANDLER.unlink()
        self.assertEqual(h.ensure("codex")["action"], "installed/repaired")
        self.assertEqual(json.loads(cfg.read_text())["hooks"]["Stop"][0], other)
        self.assertEqual(h.ensure("claude")["mode"], "manual")
        self.assertEqual(h.ensure("deepseek")["mode"], "manual")

    def test_scoped_delayed_check_and_interrupt(self):
        for sid in ["leader", "recipient"]:
            self.cli("register", sid, str(self.root), "batch", str(self.root))
        self.assertIsNone(self.event("Stop", "outsider"))
        self.assertEqual(self.event("Stop", "leader")["decision"], "block")
        self.event("UserPromptSubmit", "recipient")
        keys = ("leader","recipient","ticket-1:repair-1")
        with patch.object(h, "worker"), patch.object(h.time, "time", return_value=100):
            self.cli("delivered", *keys, "v1")
            self.cli("delivered", *keys, "v1")
        with patch.object(h, "notice") as notify, patch.object(h.time, "time", return_value=401):
            con = h.db()
            h.check_due(con, *keys)
            notify.assert_not_called()
            self.cli("state", "recipient", "done", "receipt")
            with patch.object(h, "worker") as wake:
                self.event("Stop", "recipient")
                wake.assert_called_once_with(*keys)
            h.check_due(con, *keys)
            h.check_due(con, *keys)
            notify.assert_called_once()
            self.cli("started", *keys, "v1")
            self.assertEqual(self.cli("status", "leader")["deliveries"][0]["state"], "started")
            self.event("Interrupt", "leader")
            self.assertIsNone(self.event("Stop", "leader"))
            with self.assertRaises(ValueError):
                self.cli("delivered", "leader", "recipient", "repair-2", "v2")
            con.close()


if __name__ == "__main__":
    unittest.main()
