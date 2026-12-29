import unittest
from unittest.mock import Mock, patch

from dictate.engine import Worker
from dictate.mailbox import Mailbox
from dictate.memory import MAX_GROWTH_BYTES, footprint_bytes


class MailboxTests(unittest.TestCase):
    def test_reader_is_notified_after_the_item_is_readable(self):
        seen = []
        mailbox = Mailbox(lambda: seen.append(mailbox.get_nowait()))
        mailbox.put("press")
        self.assertEqual(seen, ["press"])


class WorkerMemoryTests(unittest.TestCase):
    def run_commands(self, *commands):
        worker = Worker()
        worker.pipeline = Mock()
        worker.recorder = Mock()
        for command in (*commands, ("quit", None)):
            worker.commands.put(command)
        with patch("dictate.engine.release_inference_memory") as release:
            worker.run()
        return worker, release

    def test_memory_is_released_after_a_dictation(self):
        worker, release = self.run_commands(("stop", (1, 0.0, 100.0)))
        self.assertEqual(worker.events.get_nowait()[0], "result")
        release.assert_called_once_with()

    def test_memory_is_released_when_transcription_fails(self):
        worker = Worker()
        worker.pipeline = Mock()
        worker.pipeline.transcribe.side_effect = RuntimeError("model failed")
        worker.recorder = Mock()
        worker.commands.put(("stop", (1, 0.0, 100.0)))
        worker.commands.put(("quit", None))
        with patch("dictate.engine.release_inference_memory") as release, self.assertLogs(level="ERROR"):
            worker.run()
        release.assert_called_once_with()
        self.assertEqual(worker.events.get_nowait()[0], "error")

    def test_cancelling_does_not_touch_the_model(self):
        _, release = self.run_commands(("cancel", 1))
        release.assert_not_called()

    def growth_events(self, loaded, after_dictation):
        worker = Worker()
        with patch("dictate.engine.footprint_bytes", side_effect=[loaded, after_dictation]):
            worker.check_growth("load")
            worker.check_growth("stop")
        return list(worker.events.queue)

    def test_memory_that_does_not_come_back_is_reported(self):
        grown = 1 + MAX_GROWTH_BYTES + 1
        self.assertEqual(self.growth_events(1, grown), [("bloated", grown)])

    def test_a_large_model_is_not_reported_as_growth(self):
        self.assertEqual(self.growth_events(20_000_000_000, 21_000_000_000), [])

    def test_footprint_reads_this_process(self):
        self.assertGreater(footprint_bytes(), 1_000_000)


if __name__ == "__main__":
    unittest.main()
