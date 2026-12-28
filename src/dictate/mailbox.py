from queue import Queue


class Mailbox(Queue):
    """A queue that calls notify after each item, so its reader can sleep instead of polling."""

    def __init__(self, notify):
        super().__init__()
        self._notify = notify

    def put(self, item, block=True, timeout=None):
        super().put(item, block, timeout)
        self._notify()
