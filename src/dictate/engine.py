from pathlib import Path
from queue import Queue
import logging
from threading import Thread
from time import perf_counter

from .memory import MAX_GROWTH_BYTES, footprint_bytes, limit_inference_cache, release_inference_memory

INFERENCE_COMMANDS = {"load", "stop", "benchmark"}


class Worker(Thread):
    def __init__(self, events=None):
        super().__init__(name="typeflo-inference", daemon=True)
        self.commands = Queue()
        self.events = events if events is not None else Queue()
        self.recorder = None
        self.pipeline = None
        self.loaded_bytes = None

    def run(self):
        from .app import Pipeline
        from .audio import Recorder, read_wav

        limit_inference_cache()
        microphone = None
        while True:
            command, payload = self.commands.get()
            try:
                if command == "quit":
                    if self.recorder:
                        self.recorder.close()
                    return
                if command == "load":
                    self.pipeline = Pipeline(payload, self.pipeline)
                    import mlx.core as mx

                    self.events.put(("ready", {"config": payload, "startup": self.pipeline.startup,
                                               "memory_gb": round(mx.get_active_memory() / 1e9, 2)}))
                elif command == "start":
                    session, pressed_at, config = payload
                    device = None if config.microphone == "default" else config.microphone
                    if self.recorder is not None and microphone != config.microphone:
                        self.recorder.close()
                        self.recorder = None
                    try:
                        if self.recorder is None:
                            self.recorder = Recorder(device)
                            microphone = config.microphone
                        self.recorder.start()
                    except Exception:
                        logging.exception("Microphone start failed; reopening it")
                        if self.recorder:
                            self.recorder.close()
                        self.recorder = None
                        self.recorder = Recorder(device)
                        microphone = config.microphone
                        self.recorder.start()
                    self.events.put(("started", (session, (perf_counter() - pressed_at) * 1000)))
                elif command == "stop":
                    session, released_at, held_ms = payload
                    # Transcribe what is already captured while the tail is still being recorded;
                    # the result is reused when the tail adds nothing.
                    early = self.pipeline.transcribe(self.recorder.snapshot())
                    samples = self.recorder.finish(released_at)
                    stopped = perf_counter()
                    result = self.pipeline.process(samples, early)
                    result.timings.update(capture_stop_ms=round((stopped - released_at) * 1000, 2),
                                          capture_hold_ms=round(held_ms, 2))
                    self.events.put(("result", (session, result, released_at, perf_counter())))
                elif command == "cancel":
                    if self.recorder:
                        self.recorder.stop()
                    self.events.put(("cancelled", payload))
                elif command == "benchmark":
                    samples = read_wav(Path(payload))
                    results = [self.pipeline.process(samples) for _ in range(3)]
                    self.events.put(("benchmark", results))
            except Exception as error:
                logging.exception("%s failed", command)
                self.events.put(("error", (command, str(error))))
            finally:
                if command in INFERENCE_COMMANDS:
                    release_inference_memory()
                    self.check_growth(command)

    def check_growth(self, command):
        """Report memory that a finished command failed to give back, measured from the loaded model."""
        try:
            footprint = footprint_bytes()
        except OSError:
            logging.exception("Memory check failed")
            return
        if command == "load" or self.loaded_bytes is None:
            self.loaded_bytes = footprint
        elif footprint - self.loaded_bytes > MAX_GROWTH_BYTES:
            self.events.put(("bloated", footprint))
