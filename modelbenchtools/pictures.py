"""Pictures as Claude takes them: the kind, by a file's first bytes, and the most a picture may be
(PLAN.md, "mark", pictures; "yardstick")."""

import base64

_PICTURES = ((b"\x89PNG\r\n\x1a\n", "image/png"), (b"\xff\xd8\xff", "image/jpeg"),
             (b"GIF87a", "image/gif"), (b"GIF89a", "image/gif"))
LARGEST = 5 * 1024 * 1024


def media(data):
    """The picture's media type, or None when the bytes are not a PNG, JPEG, GIF or WebP."""
    for start, kind in _PICTURES:
        if data.startswith(start):
            return kind
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def block(data, kind):
    """A base64 image block, as claude's stream-json input takes it."""
    return {"type": "image", "source": {"type": "base64", "media_type": kind,
                                        "data": base64.b64encode(data).decode("ascii")}}
