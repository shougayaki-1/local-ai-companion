"""One-shot, silent join and verified leave for an explicitly approved private VC."""

from __future__ import annotations

import argparse
import asyncio
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from importlib.metadata import PackageNotFoundError, version
import os
import sys
from typing import Protocol

from apps.controller.discord_preflight import PreflightError, TestTarget
from packages.security.config import (
    CredentialError, DiscordToken, EnvironmentCredentialProvider, LocalConfig, resolve_discord_token,
)

JOIN_TIMEOUT = 15.0
OBSERVE_TIMEOUT = 5.0


class SmokeError(RuntimeError):
    """Only fixed error codes may leave the command."""


@dataclass(frozen=True, slots=True)
class VoiceState:
    channel_id: str | None
    self_muted: bool = False
    self_deafened: bool = False


class Adapter(Protocol):
    async def open(self) -> None: ...
    def state(self) -> VoiceState: ...
    async def join_silent(self) -> None: ...
    async def leave(self) -> None: ...
    async def close(self) -> None: ...


async def _observe(adapter: Adapter, condition: Callable[[VoiceState], bool], failure: str) -> None:
    try:
        async with asyncio.timeout(OBSERVE_TIMEOUT):
            while not condition(adapter.state()):
                await asyncio.sleep(0.05)
    except TimeoutError:
        raise SmokeError(failure) from None


async def run_smoke(adapter: Adapter, target: TestTarget) -> None:
    if target.channel_kind != "voice":
        raise SmokeError("ordinary_voice_channel_required")
    attempted = False
    try:
        await asyncio.wait_for(adapter.open(), JOIN_TIMEOUT)
        if adapter.state().channel_id is not None:
            raise SmokeError("bot_already_in_voice")
        attempted = True
        await asyncio.wait_for(adapter.join_silent(), JOIN_TIMEOUT)
        await _observe(adapter, lambda state: (
            state.channel_id == target.channel_id and state.self_muted and state.self_deafened
        ), "silent_join_unverified")
    finally:
        try:
            if attempted:
                try:
                    await asyncio.wait_for(adapter.leave(), OBSERVE_TIMEOUT)
                    await _observe(adapter, lambda state: state.channel_id is None, "voice_leave_unverified")
                except (TimeoutError, SmokeError):
                    raise SmokeError("voice_leave_unverified") from None
                except Exception:
                    raise SmokeError("voice_leave_unverified") from None
        finally:
            try:
                await asyncio.wait_for(adapter.close(), OBSERVE_TIMEOUT)
            except Exception:
                raise SmokeError("discord_client_close_unverified") from None


class _DiscordPyAdapter:
    def __init__(self, target: TestTarget, token: DiscordToken) -> None:
        self.target = target
        self.token = token
        try:
            if version("discord.py") != "2.7.1" or version("davey") != "0.1.6":
                raise SmokeError("pinned_voice_dependencies_required")
            import discord
            import nacl  # noqa: F401 -- require the released library's voice extra
        except (ImportError, PackageNotFoundError):
            raise SmokeError("pinned_voice_dependencies_required") from None
        self.discord = discord
        self.client = discord.Client(
            intents=discord.Intents(guilds=True, voice_states=True),
            max_messages=None,
        )
        self.gateway = None
        self.channel = None
        self.member = None
        self.voice_client = None

    def _dedicated_guild(self):
        # discord.py populates Client.guilds from Gateway READY, including
        # unavailable guilds. Never filter those out before checking scope.
        if self.gateway is None or self.gateway.done() or not self.client.is_ready():
            raise SmokeError("test_guild_membership_unverified")
        guilds = self.client.guilds
        if len(guilds) != 1 or str(guilds[0].id) != self.target.guild_id:
            raise SmokeError("test_guild_membership_mismatch")
        if guilds[0].unavailable is not False:
            raise SmokeError("test_guild_membership_unverified")
        return guilds[0]

    async def open(self) -> None:
        await self.client.login(self.token.reveal_for_transport())
        user = self.client.user
        if user is None or user.bot is not True or str(user.id) != self.target.bot_id:
            raise SmokeError("unexpected_discord_bot")
        self.gateway = asyncio.create_task(self.client.connect(reconnect=False))
        await self.client.wait_until_ready()
        guild = self._dedicated_guild()
        channel = guild.get_channel(int(self.target.channel_id))
        if not isinstance(channel, self.discord.VoiceChannel) or str(channel.guild.id) != self.target.guild_id:
            raise SmokeError("unexpected_discord_test_channel")
        member = guild.me
        if member is None:
            raise SmokeError("test_bot_presence_unavailable")
        permissions = channel.permissions_for(member)
        if permissions.administrator or not permissions.view_channel or not permissions.connect:
            raise SmokeError("test_voice_permissions_mismatch")
        self.channel, self.member = channel, member

    def state(self) -> VoiceState:
        if self.gateway is None or self.gateway.done() or not self.client.is_ready() or self.member is None:
            raise SmokeError("test_bot_presence_unavailable")
        voice = self.member.voice
        if voice is None or voice.channel is None:
            return VoiceState(None)
        return VoiceState(str(voice.channel.id), voice.self_mute, voice.self_deaf)

    async def join_silent(self) -> None:
        self._dedicated_guild()
        if self.channel is None or self.state().channel_id is not None:
            raise SmokeError("bot_already_in_voice")
        self.voice_client = await self.channel.connect(
            timeout=JOIN_TIMEOUT, reconnect=False, self_deaf=True, self_mute=True,
        )

    async def leave(self) -> None:
        if self.voice_client is not None:
            await self.voice_client.disconnect(force=True)
            return
        state = self.state()
        if state.channel_id == self.target.channel_id:
            # A failed handshake may still have moved this bot into the approved channel.
            if self.channel is None:
                raise SmokeError("voice_leave_unverified")
            await self.channel.guild.change_voice_state(channel=None)
        elif state.channel_id is not None:
            raise SmokeError("unexpected_discord_test_channel")

    async def close(self) -> None:
        try:
            await self.client.close()
        finally:
            if self.gateway is not None:
                self.gateway.cancel()
                await asyncio.gather(self.gateway, return_exceptions=True)


class _Arguments(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        self.exit(2, "invalid_voice_smoke_arguments (see --help)\n")


def main(
    argv: Sequence[str] | None = None, *, variables: Mapping[str, str] | None = None,
    adapter_factory: Callable[[TestTarget, DiscordToken], Adapter] = _DiscordPyAdapter,
) -> int:
    parser = _Arguments(description=__doc__, allow_abbrev=False)
    parser.add_argument("--confirm-private-voice-test", action="store_true")
    for field in ("bot", "guild", "channel"):
        parser.add_argument(f"--{field}-id", required=True)
    args = parser.parse_args(argv)
    if not args.confirm_private_voice_test:
        print("private_voice_confirmation_required", file=sys.stderr)
        return 2
    try:
        target = TestTarget(args.bot_id, args.guild_id, args.channel_id, "voice")
        source = EnvironmentCredentialProvider(os.environ if variables is None else variables)
        token = resolve_discord_token(LocalConfig(credential_provider="environment"), environment=source)

        async def execute() -> None:
            await run_smoke(adapter_factory(target, token), target)

        asyncio.run(execute())
    except CredentialError:
        print("discord_bot_credential_unavailable", file=sys.stderr)
        return 2
    except (PreflightError, SmokeError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except TimeoutError:
        print("discord_voice_smoke_timeout", file=sys.stderr)
        return 1
    except Exception:
        print("discord_voice_smoke_failed", file=sys.stderr)
        return 1
    print("discord_silent_join_and_leave_verified")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
