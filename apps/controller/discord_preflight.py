"""Explicit one-shot, read-only metadata check for a dedicated Discord test Bot."""

import argparse
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
import http.client
import json
import os
import re
import ssl
import sys
import time

from packages.security.config import (
    CredentialError,
    DiscordToken,
    EnvironmentCredentialProvider,
    LocalConfig,
    resolve_discord_token,
)

_HOST = "discord.com"
_API_PREFIX = "/api/v10"
_USER_AGENT = "DiscordBot (https://github.com/shougayaki-1/local-ai-companion, 0.1.0)"
_MAX_RESPONSE = 64 * 1024
_TIMEOUT = 6.0
_CHANNEL_TYPES = {"text": 0, "voice": 2}
_SNOWFLAKE = re.compile(r"[1-9][0-9]{0,19}\Z")
Transport = Callable[[str, DiscordToken], tuple[int, bytes]]


class PreflightError(RuntimeError):
    """Fixed error codes only; do not echo API bodies or credentials."""


def _valid_id(value: object) -> bool:
    return (
        type(value) is str
        and _SNOWFLAKE.fullmatch(value) is not None
        and int(value) < 2**64
    )


@dataclass(frozen=True, slots=True)
class TestTarget:
    bot_id: str
    guild_id: str
    channel_id: str
    channel_kind: str

    def __post_init__(self) -> None:
        if not all(_valid_id(value) for value in (self.bot_id, self.guild_id, self.channel_id)):
            raise PreflightError("invalid_test_target")
        if self.channel_kind not in _CHANNEL_TYPES:
            raise PreflightError("invalid_test_target")


def _request(
    path: str, token: DiscordToken, *, post_body: bytes | None = None
) -> tuple[int, bytes]:
    path_pattern = r"/channels/([1-9][0-9]{0,19})"
    if post_body is not None:
        if re.fullmatch(path_pattern + r"/messages", path) is None or len(post_body) > 2048:
            raise PreflightError("invalid_discord_request")
    elif path != "/users/@me" and re.fullmatch(path_pattern, path) is None:
        raise PreflightError("invalid_discord_request")
    # TLS hostname/certificate verification stays on. Constructing this context
    # explicitly avoids enabling TLS key logging from the ambient environment.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    connection = http.client.HTTPSConnection(_HOST, timeout=_TIMEOUT, context=context)
    connection.set_debuglevel(0)
    deadline = time.monotonic() + _TIMEOUT
    response = None
    try:
        headers = {
            "Authorization": "Bot " + token.reveal_for_transport(),
            "User-Agent": _USER_AGENT,
            "Accept": "application/json",
            "Accept-Encoding": "identity",
            "Connection": "close",
        }
        if post_body is None:
            connection.request("GET", _API_PREFIX + path, headers=headers)
        else:
            headers["Content-Type"] = "application/json"
            connection.request("POST", _API_PREFIX + path, body=post_body, headers=headers)
        sock = connection.sock
        if sock is None:
            raise PreflightError("discord_connection_failed")

        def set_remaining_timeout() -> None:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PreflightError("discord_timeout")
            sock.settimeout(remaining)

        set_remaining_timeout()
        response = connection.getresponse()
        # No URL handlers, redirects, response bodies for errors or retries.
        if response.status != 200:
            return response.status, b""
        content = bytearray()
        while True:
            set_remaining_timeout()
            part = response.read1(min(8192, _MAX_RESPONSE + 1 - len(content)))
            if not part:
                return response.status, bytes(content)
            content.extend(part)
            if len(content) > _MAX_RESPONSE:
                raise PreflightError("discord_response_too_large")
    finally:
        if response is not None:
            response.close()
        connection.close()


def _metadata(path: str, token: DiscordToken, transport: Transport) -> dict:
    try:
        status, body = transport(path, token)
    except TimeoutError:
        raise PreflightError("discord_timeout") from None
    except (OSError, http.client.HTTPException):
        raise PreflightError("discord_connection_failed") from None
    if status == 401:
        raise PreflightError("discord_bot_authentication_failed")
    if status in (403, 404):
        raise PreflightError("discord_resource_not_visible")
    if status == 429:
        raise PreflightError("discord_rate_limited")
    if status != 200:
        raise PreflightError("unexpected_discord_status")
    if len(body) > _MAX_RESPONSE:
        raise PreflightError("discord_response_too_large")
    try:
        value = json.loads(body.decode("utf-8"))
    except (ValueError, RecursionError):
        raise PreflightError("invalid_discord_metadata") from None
    if type(value) is not dict:
        raise PreflightError("invalid_discord_metadata")
    return value


def verify_connection(
    target: TestTarget, token: DiscordToken, *, transport: Transport = _request
) -> None:
    bot = _metadata("/users/@me", token, transport)
    if bot.get("bot") is not True or bot.get("id") != target.bot_id:
        raise PreflightError("unexpected_discord_bot")

    channel = _metadata(f"/channels/{target.channel_id}", token, transport)
    kind = channel.get("type")
    if (
        channel.get("id") != target.channel_id
        or channel.get("guild_id") != target.guild_id
        or type(kind) is not int
        or kind != _CHANNEL_TYPES[target.channel_kind]
    ):
        raise PreflightError("unexpected_discord_test_channel")


class _Arguments(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # Avoid printing arbitrary argument values, including a pasted token.
        self.exit(2, "invalid_preflight_arguments (see --help)\n")


def main(
    argv: Sequence[str] | None = None,
    *,
    variables: Mapping[str, str] | None = None,
    transport: Transport = _request,
) -> int:
    parser = _Arguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--confirm-private-test", action="store_true")
    parser.add_argument("--bot-id", required=True)
    parser.add_argument("--guild-id", required=True)
    parser.add_argument("--channel-id", required=True)
    parser.add_argument("--channel-kind", required=True, choices=tuple(_CHANNEL_TYPES))
    args = parser.parse_args(argv)
    if not args.confirm_private_test:
        print("private_test_confirmation_required", file=sys.stderr)
        return 2
    try:
        target = TestTarget(args.bot_id, args.guild_id, args.channel_id, args.channel_kind)
        source = EnvironmentCredentialProvider(os.environ if variables is None else variables)
        token = resolve_discord_token(LocalConfig(credential_provider="environment"), environment=source)
        verify_connection(target, token, transport=transport)
    except CredentialError:
        print("discord_bot_credential_unavailable", file=sys.stderr)
        return 2
    except PreflightError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    print("discord_test_metadata_ok (read only)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
