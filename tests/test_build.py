"""The installed app must start without unpacking itself into TEMP."""
import ctypes
import io
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import build


class BuildTests(unittest.TestCase):
    def test_directory_build_keeps_executable_path_and_user_config(self):
        self.assertIn("--onedir", build.CMD)
        self.assertNotIn("--onefile", build.CMD)
        with tempfile.TemporaryDirectory(dir=build.BASE_DIR) as tmp:
            root = Path(tmp)
            dist = root / "dist"
            dist.mkdir()
            (dist / "config.json").write_text("user settings")
            (dist / "startup_backups").mkdir()
            (dist / "startup_backups" / "pending.json").write_bytes(b"backup")
            (dist / "pc_auto_scripts.log").write_bytes(b"log")
            (dist / f"{build.NAME}.exe").write_bytes(b"old exe")
            work = root / "build"
            work.mkdir()
            (work / "old-artifact").write_bytes(b"old build")
            package = root / "package" / build.NAME
            (package / "_internal").mkdir(parents=True)
            (package / f"{build.NAME}.exe").write_bytes(b"exe")
            (package / "_internal" / "runtime.dll").write_bytes(b"runtime")
            with mock.patch.object(build, "DIST_DIR", dist), \
                 mock.patch.object(build, "BUILD_DIR", work), \
                 mock.patch.object(build, "PACKAGE_DIR", package.parent), \
                 mock.patch.object(build.subprocess, "run", return_value=mock.Mock(returncode=0)) as run, \
                 mock.patch.object(build, "finalize_executable", wraps=build.finalize_executable) as finalize, \
                 mock.patch.object(ctypes.windll.advapi32, "SetNamedSecurityInfoW", return_value=0) as security, \
                 mock.patch.object(build.sys, "argv", ["build.py"]):
                build.main()
                run.assert_called_once_with(build.CMD, cwd=str(build.BASE_DIR))
                finalize.assert_called_once_with(dist / f"{build.NAME}.exe")
                security.assert_called_once_with(str(dist / f"{build.NAME}.exe"), 1, 0x10,
                                                 None, None, None, None)
            self.assertEqual((dist / f"{build.NAME}.exe").read_bytes(), b"exe")
            self.assertTrue((dist / "_internal" / "runtime.dll").is_file())
            self.assertEqual((dist / "config.json").read_text(), "user settings")
            self.assertEqual((dist / "startup_backups" / "pending.json").read_bytes(), b"backup")
            self.assertEqual((dist / "pc_auto_scripts.log").read_bytes(), b"log")
            self.assertFalse(work.exists())

    def test_finalize_only_touches_named_executable_without_building(self):
        with tempfile.TemporaryDirectory(dir=build.BASE_DIR) as tmp:
            root = Path(tmp)
            exe = root / "preview.exe"
            exe.write_bytes(b"existing exe")
            (root / "config.json").write_bytes(b"settings")
            (root / "startup_backups").mkdir()
            (root / "startup_backups" / "pending.json").write_bytes(b"backup")
            (root / "pc_auto_scripts.log").write_bytes(b"log")
            before = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            with mock.patch.object(build, "DIST_DIR", root / "unused-dist"), \
                 mock.patch.object(build, "_remove_build_artifacts") as remove, \
                 mock.patch.object(build.subprocess, "run") as run, \
                 mock.patch.object(build.shutil, "copytree") as copytree, \
                 mock.patch.object(build.shutil, "copy2") as copy2, \
                 mock.patch.object(ctypes.windll.advapi32, "SetNamedSecurityInfoW", return_value=0) as security, \
                 mock.patch.object(build.sys, "argv", ["build.py", "--finalize-only", str(exe)]):
                build.main()
                security.assert_called_once_with(str(exe), 1, 0x10, None, None, None, None)
                run.assert_not_called()
                remove.assert_not_called()
                copytree.assert_not_called()
                copy2.assert_not_called()
            after = {p.relative_to(root): p.read_bytes() for p in root.rglob("*") if p.is_file()}
            self.assertEqual(after, before)
            self.assertFalse((root / "unused-dist").exists())

    def test_finalize_only_propagates_native_error_without_success_message(self):
        output = io.StringIO()
        with mock.patch.object(ctypes.windll.advapi32, "SetNamedSecurityInfoW", return_value=5), \
             mock.patch.object(build.subprocess, "run") as run, \
             mock.patch.object(build.sys, "argv", ["build.py", "--finalize-only", "preview.exe"]), \
             mock.patch("sys.stdout", output):
            with self.assertRaises(OSError) as raised:
                build.main()
            self.assertEqual(raised.exception.winerror, 5)
            run.assert_not_called()
        self.assertEqual(output.getvalue(), "")

    def test_finalize_executable_propagates_native_error(self):
        with mock.patch.object(ctypes.windll.advapi32, "SetNamedSecurityInfoW", return_value=5) as security:
            with self.assertRaises(OSError) as raised:
                build.finalize_executable(Path("preview.exe"))
            self.assertEqual(raised.exception.winerror, 5)
            security.assert_called_once_with("preview.exe", 1, 0x10, None, None, None, None)
