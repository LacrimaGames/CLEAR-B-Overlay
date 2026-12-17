"""Crashes written down (crashes.py). Reported 2026-12-03: the game crashed, then the app, and the
app went before anything could be saved. Real crashes here, in a child Python."""
import quiet  # noqa: F401  (first: no windows on screen, no sounds, a temporary data folder)
import faulthandler
import os
import subprocess
import sys
import tempfile
import textwrap
import threading
import unittest

from imagine_overlay import crashes as CR, debug

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CRASH = "import faulthandler; faulthandler._sigsegv()"     # a native crash (a bad read in C code)
# A game client ending by an access violation (its exit code; ctypes would catch a real one here)
GAME_CRASH = "import ctypes; ctypes.windll.kernel32.TerminateProcess(ctypes.c_void_p(-1), 0xC0000005)"


def child(code, folder=None):
    """Run `code` in a child Python with the app's package importable: (exit code, crash.log)."""
    env = dict(os.environ, PYTHONPATH=ROOT)
    run = subprocess.run([sys.executable, "-c", textwrap.dedent(code)], env=env, capture_output=True,
                         timeout=60)
    text = ""
    if folder and os.path.isfile(os.path.join(folder, CR.CRASH_NAME)):
        with open(os.path.join(folder, CR.CRASH_NAME), encoding="utf-8", errors="replace") as f:
            text = f.read()
    return run.returncode & 0xFFFFFFFF, text


class Runs(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        hooks = sys.excepthook, threading.excepthook
        self.addCleanup(self._restore, hooks)

    def _restore(self, hooks):
        faulthandler.disable()
        faulthandler.cancel_dump_traceback_later()
        if CR._state["file"]:
            CR._state["file"].close()
        CR._state.update(file=None, folder=None, previous=None)
        sys.excepthook, threading.excepthook = hooks

    def start(self):
        if CR._state["file"]:
            CR._state["file"].close()
        return CR.start(self.folder)

    def test_a_normal_quit_isnt_asked_about(self):
        self.assertIsNone(self.start())                      # (the first run)
        self.assertTrue(os.path.isfile(os.path.join(self.folder, CR.MARK_NAME)))
        CR.finish()
        self.assertFalse(os.path.isfile(os.path.join(self.folder, CR.MARK_NAME)))
        self.assertIsNone(self.start())

    def test_a_run_that_didnt_quit_is(self):
        self.start()
        CR.note("game client Hero crashed: an access violation (exit code 0xC0000005)")
        before = self.start()                                # (no finish: it died)
        self.assertIn("version", before["about"])
        self.assertIn("0xC0000005", before["crash_log"])
        self.assertIs(CR.previous(), before)
        CR.forget_previous()
        self.assertIsNone(CR.previous())
        with open(os.path.join(self.folder, CR.OLD_NAME), encoding="utf-8") as f:
            self.assertIn("0xC0000005", f.read())           # (the run before's log, kept)

    def test_errors_nothing_caught_are_written_down(self):
        self.start()
        with self.assertLogs("crashes", "CRITICAL"):
            t = threading.Thread(target=lambda: 1 / 0, name="reader")
            t.start()
            t.join()
        CR._state["file"].flush()
        with open(os.path.join(self.folder, CR.CRASH_NAME), encoding="utf-8") as f:
            text = f.read()
        self.assertIn("uncaught error in thread reader", text)
        self.assertIn("ZeroDivisionError", text)


class HardCrashes(unittest.TestCase):
    def test_a_native_crash_leaves_what_it_was_doing(self):
        folder = tempfile.mkdtemp()
        code, text = child(f"""
            from imagine_overlay import crashes as CR
            CR.start({folder!r})
            def reading_the_party():
                {CRASH}
            reading_the_party()
            """, folder)
        self.assertNotEqual(code, 0)
        self.assertIn("Segmentation fault", text)
        self.assertIn("reading_the_party", text)             # (where: the Python stack)
        code, _ = child(f"""
            from imagine_overlay import crashes as CR
            before = CR.start({folder!r})
            assert "reading_the_party" in before["crash_log"]     # (the next start has it)
            CR.finish()
            """)
        self.assertEqual(code, 0)
        self.assertFalse(os.path.isfile(os.path.join(folder, CR.MARK_NAME)))

    def test_a_hang_leaves_where_it_was_stuck(self):
        folder = tempfile.mkdtemp()
        code, text = child(f"""
            import time
            from imagine_overlay import crashes as CR
            CR.HANG = 1
            CR.start({folder!r})
            CR.still_alive()
            def stuck_in_a_read():
                time.sleep(2.5)
            stuck_in_a_read()
            CR.finish()
            """, folder)
        self.assertEqual(code, 0)
        self.assertIn("Timeout", text)
        self.assertIn("stuck_in_a_read", text)


class GameClients(unittest.TestCase):
    def ended(self, code):
        p = subprocess.Popen([sys.executable, "-c", code])
        handle = CR.open_process(p.pid)
        self.addCleanup(CR.close_process, handle)
        p.wait(timeout=60)
        return CR.how_it_ended(CR.exit_code(handle))

    def test_a_crash_is_told_from_a_close(self):
        crashed, how = self.ended(GAME_CRASH)
        self.assertTrue(crashed)
        self.assertEqual(how, "crashed: an access violation (exit code 0xC0000005)")
        self.assertEqual(self.ended("pass"), (False, "closed"))

    def test_the_words(self):
        self.assertEqual(CR.how_it_ended(None), (False, "closed"))
        self.assertEqual(CR.how_it_ended(1), (False, "closed (exit code 1)"))
        self.assertEqual(CR.how_it_ended(0xC0000409)[0], True)
        self.assertEqual(CR.how_it_ended(0xC0001234), (True, "crashed (exit code 0xC0001234)"))

    def test_still_running_isnt_an_end(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
        self.addCleanup(p.kill)
        handle = CR.open_process(p.pid)
        self.addCleanup(CR.close_process, handle)
        self.assertIsNone(CR.exit_code(handle, wait_ms=0))


class Report(unittest.TestCase):
    def test_the_debug_report_takes_the_crash_logs(self):
        self.assertEqual(debug.CRASH_NAMES, (CR.CRASH_NAME, CR.OLD_NAME))


if __name__ == "__main__":
    unittest.main()
