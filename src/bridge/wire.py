"""Lines of JSON to and from the front end."""
from __future__ import annotations

import json
import queue
import threading
from typing import Any, TextIO

LONGEST = 200_000                            # characters in one line; anything longer is no order of ours
GONE = {"do": "quit", "args": []}


class Wire:
    def __init__(self, source: TextIO, sink: TextIO):
        self._source, self._sink, self._lock = source, sink, threading.Lock()
        self.orders: queue.Queue[dict] = queue.Queue()
        self._last: dict[str, str] = {}

    def listen(self) -> None:
        threading.Thread(target=self._read, daemon=True, name="wire").start()

    def _read(self) -> None:
        """Ends with an order to quit when the front end closes its side, however it ended."""
        try:
            for line in self._source:
                order = parse(line)
                if order:
                    self.orders.put(order)
        except (OSError, ValueError):
            pass
        self.orders.put(GONE)

    def send(self, event: str, **data: Any) -> None:
        line = json.dumps({"event": event, **data}, ensure_ascii=False)
        with self._lock:
            try:
                self._sink.write(line + "\n")
                self._sink.flush()
            except (OSError, ValueError):
                self.orders.put(GONE)

    def tell(self, event: str, **data: Any) -> None:
        """Like send, but only if something is different from the last time."""
        now = json.dumps(data, ensure_ascii=False, sort_keys=True)
        if self._last.get(event) != now:
            self._last[event] = now
            self.send(event, **data)


def parse(line: str) -> dict | None:
    if len(line) > LONGEST:
        return None
    try:
        order = json.loads(line)
    except ValueError:
        return None
    if not isinstance(order, dict) or not isinstance(order.get("do"), str) or not isinstance(order.get("args", []), list):
        return None
    return {"do": order["do"], "args": order.get("args", [])}
