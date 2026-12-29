from pathlib import Path
import subprocess
import tempfile
import unittest

from dictate.native import WATCHER_SCRIPT


class WatcherTests(unittest.TestCase):
    """Runs the real shell script with a stand-in for macOS's open command."""

    def reopened(self, minimum_uptime, marker_exists=True):
        with tempfile.TemporaryDirectory() as folder:
            marker, opened, command = (Path(folder) / name for name in ("running", "opened", "open"))
            if marker_exists:
                marker.touch()
            command.write_text(f'#!/bin/sh\ntouch "{opened}"\n')
            command.chmod(0o755)
            app = subprocess.Popen(["/bin/sleep", "30"])
            app.kill()
            app.wait()
            subprocess.run(["/bin/sh", "-c", WATCHER_SCRIPT, "watcher", str(app.pid), str(marker), "Typeflo.app",
                            str(minimum_uptime)], env={"PATH": f"{folder}:/usr/bin:/bin"}, timeout=10)
            return opened.exists()

    def test_reopens_after_a_crash(self):
        self.assertTrue(self.reopened(minimum_uptime=0))

    def test_stays_closed_when_it_dies_during_startup(self):
        self.assertFalse(self.reopened(minimum_uptime=60))

    def test_stays_closed_after_a_clean_quit(self):
        self.assertFalse(self.reopened(minimum_uptime=0, marker_exists=False))


if __name__ == "__main__":
    unittest.main()
