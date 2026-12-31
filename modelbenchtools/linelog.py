"""A file that only grows, a JSON object a line: replay's records, the relay's log and an attempt's log. What follows the last line's
end was cut short as it was written, and does not count."""

from __future__ import annotations

import json
import os


class Lines:
    """read is called with each object there is, and raises when it is not one that was written here; refused(number) is what is
    raised for that line. An unended last line that cannot be the start of an object is refused too: it is somebody's file, not a cut."""

    def __init__(self, path, read, refused):
        self.path = path
        data = b""
        if os.path.exists(path):
            with open(path, "rb") as handle:
                data = handle.read()
        self.end = data.rfind(b"\n") + 1
        lines = data[:self.end].split(b"\n")[:-1]
        if data[self.end:] and not data[self.end:].startswith(b"{"):
            raise refused(len(lines) + 1)
        for number, line in enumerate(lines, start=1):
            if not line.strip():
                continue
            try:
                read(json.loads(line))
            except (ValueError, KeyError, TypeError, AttributeError):
                raise refused(number) from None

    def mend(self):
        """A cut last line is taken off, so that what is added next is not joined to it."""
        if os.path.exists(self.path) and os.path.getsize(self.path) > self.end:
            os.truncate(self.path, self.end)

    def add(self, found):
        """The line is on the disk once this returns."""
        line = json.dumps(found, ensure_ascii=False) + "\n"
        with open(self.path, "r+b" if os.path.exists(self.path) else "xb") as handle:
            handle.seek(self.end)
            handle.truncate()
            handle.write(line.encode())
            handle.flush()
            os.fsync(handle.fileno())
            self.end = handle.tell()
