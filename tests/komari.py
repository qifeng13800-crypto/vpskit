"""Run with python3 tests/komari.py. No VPS, network or systemd required."""
import contextlib
import io
import os
from pathlib import Path
import sqlite3
import tempfile
import types
import unittest
from unittest.mock import patch
import zipfile

shell = (Path(__file__).resolve().parents[1] / "vk.sh").read_text(encoding="utf8")
code = shell.split("<<'VK_KOMARI_PY'\n", 1)[1].split("\nVK_KOMARI_PY\n", 1)[0]


class Komari(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.k = k = types.ModuleType("komari_test")
        exec(compile(code, "vk.sh", "exec"), vars(k))
        self.online = False
        self.machine("old")
        k.active = lambda: self.online
        k.ctl = self.ctl
        k.api = lambda *_: {}
        k.install_unit(25774)
        k.CONF.write_text("PANEL=sui\nKOMARI_PASS=not-for-export\n")
        (k.HOME / "komari").write_bytes(b"test executable")
        (k.HOME / "komari").chmod(0o755)
        data = k.HOME / "data"
        (data / "backup").mkdir(parents=True)
        (data / "backup/old.zip").write_text("legacy")
        (data / "theme").write_bytes(b"theme")
        for name in ("komari.db", "metrics.db"):
            db = sqlite3.connect(data / name)
            db.execute("CREATE TABLE clients (id integer)")
            db.executemany("INSERT INTO clients VALUES (?)", [(i,) for i in range(6)])
            db.commit()
            db.close()
        self.online = True
        for item in (patch.object(k.subprocess, "run", return_value=types.SimpleNamespace(stdout="not-found")),
                     patch.object(k.socket, "socket"), patch.object(k.time, "sleep"),
                     contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO())):
            item.__enter__()
            self.addCleanup(item.__exit__, None, None, None)

    def ctl(self, *args, **kwargs):
        if args[0] in ("start", "stop"):
            self.online = args[0] == "start"
        return True

    def machine(self, name):
        k = self.k
        root = self.base / name
        k.HOME, k.STORE = root / "komari", root / "backups"
        k.UNIT, k.CONF = root / "komari.service", root / "vpskit.conf"
        k.HOME.mkdir(parents=True)
        k.STORE.mkdir()
        (k.HOME / "agent").write_text(name)
        k.CONF.write_text("PANEL=xui\n")
        self.online = False

    def test_round_trip(self):
        k = self.k
        path, sha = k.backup()
        self.assertTrue(self.online)
        with zipfile.ZipFile(path) as z:
            self.assertNotIn("agent", z.namelist())
            self.assertNotIn("vpskit.conf", z.namelist())
            self.assertNotIn("data/backup/old.zip", z.namelist())
        self.machine("new")
        k.restore(path, sha, "3030")
        k.verify()
        self.assertTrue(self.online)
        self.assertEqual(k.database(k.HOME)["clients"], 6)
        self.assertEqual(k.local_port(), 3030)
        self.assertEqual((k.HOME / "agent").read_text(), "new")
        self.assertIn("PANEL=xui", k.CONF.read_text())
        self.assertEqual((k.HOME / "data/theme").read_bytes(), b"theme")
        with self.assertRaises(ValueError):
            k.restore(path, sha, "3030")

    def test_reject_corrupt_and_unsafe(self):
        k = self.k
        path, sha = k.backup()
        self.machine("new")
        with self.assertRaises(ValueError):
            k.restore(path, "0"*64, "")
        with zipfile.ZipFile(path, "a") as z:
            z.writestr("data/../../escape", "bad")
        with self.assertRaises(ValueError):
            k.restore(path, k.digest(path), "")
        self.assertFalse(k.UNIT.exists())
        self.assertFalse((k.HOME / "data").exists())

    def test_restore_rollback(self):
        k = self.k
        archive, sha = k.backup()
        (k.HOME / "data/theme").write_bytes(b"updated")
        with patch.object(k, "health", side_effect=ValueError("unhealthy")):
            with self.assertRaises(RuntimeError):
                k.restore(archive, sha, "", True)
        self.assertTrue(self.online)
        self.assertEqual((k.HOME / "data/theme").read_bytes(), b"updated")
        self.assertEqual((k.HOME / "data/backup/old.zip").read_text(), "legacy")
        self.assertTrue(list(k.STORE.glob("before-restore-*.zip")))
        k.restore(archive, sha, "", True)
        self.assertEqual((k.HOME / "data/theme").read_bytes(), b"theme")
        self.assertEqual((k.HOME / "data/backup/old.zip").read_text(), "legacy")

    def test_fresh_rollback(self):
        k = self.k
        path, sha = k.backup()
        self.machine("new")
        with patch.object(k, "health", side_effect=ValueError("unhealthy")):
            with self.assertRaises(RuntimeError):
                k.restore(path, sha, "")
        self.assertFalse(k.UNIT.exists())
        self.assertFalse(self.online)
        self.assertEqual(k.CONF.read_text(), "PANEL=xui\n")
        self.assertEqual(list(k.HOME.iterdir()), [k.HOME / "agent"])

    def test_daily_limits(self):
        k = self.k
        manual, _ = k.backup()
        for i in range(9):
            (k.STORE / ("daily-20000101-00000%d-old.zip" % i)).touch()
        k.backup("daily")
        self.assertTrue(manual.exists())
        self.assertEqual(len(list(k.STORE.glob("daily-*.zip"))), 7)
        self.assertTrue(self.online)

    def test_snapshot_failure(self):
        with patch.object(self.k.shutil, "copytree", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                self.k.backup()
        self.assertTrue(self.online)

    def test_transfer(self):
        k = self.k
        with patch.dict(os.environ, VK_ENGINE=code), patch.object(k.subprocess, "run") as ssh:
            ssh.side_effect = [None, OSError("transfer failed")]
            with self.assertRaises(OSError):
                k.migrate("example.org", "22", "")
            self.assertTrue(self.online)
            ssh.side_effect = None
            k.migrate("example.org", "22", "")
            self.assertFalse(self.online)
            self.assertIn("root@example.org", ssh.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
