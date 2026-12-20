"""Controller-side text output for the existing Discord TTS bot PoC.

There is no Discord client here. The caller owns the manually selected channel
and enable state; the injected sink in this PoC is local only.
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
import re
import unicodedata

MAX_REPLY_CHARS = 100

_MARKUP = re.compile(r"<(?:@!?|@&|#|a?:|t:|/)[^<>]*>")
_WIDE_PING = re.compile(r"@(?:everyone|here)\b", flags=re.IGNORECASE)
_PLAIN_TEXT = str.maketrans("", "", "@<>`*_~|")


def format_discord_text(text: str) -> str:
    """Return a plain, single-line reply; do not interpret model markup."""
    text = unicodedata.normalize("NFC", text)
    text = "".join(
        " " if char.isspace() else char
        for char in text
        if char.isspace() or unicodedata.category(char) not in {"Cc", "Cf", "Cs"}
    )
    text = _MARKUP.sub(" ", text)
    text = _WIDE_PING.sub(" ", text)
    return " ".join(text.translate(_PLAIN_TEXT).split())[:MAX_REPLY_CHARS].rstrip()


@dataclass(frozen=True, slots=True)
class TextPost:
    channel_id: str
    content: str

    def message_body(self) -> dict[str, object]:
        """Build a payload with all mentions disabled, also at the API level."""
        return {
            "content": self.content,
            "allowed_mentions": {
                "parse": [],
                "users": [],
                "roles": [],
                "replied_user": False,
            },
        }


class PostStatus(StrEnum):
    DISABLED = "disabled"
    INVALID_CHANNEL = "invalid_channel"
    EMPTY = "empty"
    ACKNOWLEDGED = "acknowledged"
    UNCONFIRMED = "unconfirmed"


class DiscordTextOutput:
    """Check each request before invoking the local dry-run sink once."""

    def __init__(self, sink: Callable[[TextPost], bool]) -> None:
        self._sink = sink

    def post(
        self, channel_id: str, text: str, *, enabled: bool = False
    ) -> PostStatus:
        if enabled is not True:
            return PostStatus.DISABLED
        if not re.fullmatch(r"[0-9]{1,20}", channel_id):
            return PostStatus.INVALID_CHANNEL
        content = format_discord_text(text)
        if not content:
            return PostStatus.EMPTY
        try:
            confirmed = self._sink(TextPost(channel_id, content))
        except Exception:
            # An error does not say whether the sink received the request.
            # Do not leak exception details or send a duplicate.
            return PostStatus.UNCONFIRMED
        return PostStatus.ACKNOWLEDGED if confirmed is True else PostStatus.UNCONFIRMED
