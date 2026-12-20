"""Explicitly send one canned message to one verified Discord test text channel."""

import argparse
from collections.abc import Callable, Mapping, Sequence
import http.client
import json
import os
import sys

from packages.security.config import (
    CredentialError,
    DiscordToken,
    EnvironmentCredentialProvider,
    LocalConfig,
    resolve_discord_token,
)

from .discord_preflight import (
    _MAX_RESPONSE,
    _request,
    _valid_id,
    PreflightError,
    TestTarget,
    Transport,
    verify_connection,
)

_TEST_MESSAGE = "Local AI Companion 接続確認（テスト）"
_MUSE_MESSAGE = "Local AI Companion 接続確認（Muse Glimmer 1.5）：7×8＝56"
SendTransport = Callable[[str, DiscordToken, bytes], tuple[int, bytes]]


class _Arguments(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.exit(2, "invalid_send_once_arguments (see --help)\n")


def _post(path: str, token: DiscordToken, body: bytes) -> tuple[int, bytes]:
    return _request(path, token, post_body=body)


def send_once(
    target: TestTarget,
    token: DiscordToken,
    *,
    muse_smoke_content: bool = False,
    transport: Transport = _request,
    send_transport: SendTransport = _post,
) -> None:
    """No retries. An ambiguous send may already have posted the message."""
    if target.channel_kind != "text":
        raise PreflightError("discord_test_text_channel_required")
    verify_connection(target, token, transport=transport)
    body = json.dumps({
        "content": _MUSE_MESSAGE if muse_smoke_content is True else _TEST_MESSAGE,
        "allowed_mentions": {"parse": [], "users": [], "roles": [], "replied_user": False},
        "tts": False,
    }, ensure_ascii=False).encode("utf-8")
    try:
        status, payload = send_transport(f"/channels/{target.channel_id}/messages", token, body)
    except (OSError, http.client.HTTPException, PreflightError):
        raise PreflightError("discord_send_unconfirmed_not_retried") from None
    if status in (401, 403, 404):
        raise PreflightError("discord_send_not_authorized")
    if status == 429:
        raise PreflightError("discord_send_rate_limited_not_retried")
    if status != 200 or len(payload) > _MAX_RESPONSE:
        raise PreflightError("discord_send_unconfirmed_not_retried")
    try:
        result = json.loads(payload.decode("utf-8"))
    except (ValueError, RecursionError):
        raise PreflightError("discord_send_unconfirmed_not_retried") from None
    author = result.get("author") if type(result) is dict else None
    if (
        type(author) is not dict
        or author.get("id") != target.bot_id
        or result.get("channel_id") != target.channel_id
        or not _valid_id(result.get("id"))
    ):
        raise PreflightError("discord_send_unconfirmed_not_retried")


def main(
    argv: Sequence[str] | None = None,
    *,
    variables: Mapping[str, str] | None = None,
    transport: Transport = _request,
    send_transport: SendTransport = _post,
) -> int:
    parser = _Arguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--confirm-private-test-send", action="store_true")
    parser.add_argument("--bot-id", required=True)
    parser.add_argument("--guild-id", required=True)
    parser.add_argument("--channel-id", required=True)
    parser.add_argument(
        "--muse-smoke-content", action="store_true",
        help="use the fixed Muse wording, only after independently confirming the local answer",
    )
    args = parser.parse_args(argv)
    if not args.confirm_private_test_send:
        print("private_test_send_confirmation_required", file=sys.stderr)
        return 2
    try:
        target = TestTarget(args.bot_id, args.guild_id, args.channel_id, "text")
        source = EnvironmentCredentialProvider(os.environ if variables is None else variables)
        token = resolve_discord_token(LocalConfig(credential_provider="environment"), environment=source)
        send_once(
            target, token, muse_smoke_content=args.muse_smoke_content,
            transport=transport, send_transport=send_transport,
        )
    except CredentialError:
        print("discord_bot_credential_unavailable", file=sys.stderr)
        return 2
    except PreflightError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("discord_test_message_confirmed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
