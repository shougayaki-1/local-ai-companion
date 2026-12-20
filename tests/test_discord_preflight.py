"""Read-only connection tests; no network sockets or actual credentials."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest
from unittest.mock import Mock, patch

from apps.controller.discord_preflight import main


_ENV = {"LOCAL_AI_COMPANION_DISCORD_BOT_TOKEN": "synthetic-placeholder"}
_TARGET = ["--bot-id", "11", "--guild-id", "22", "--channel-id", "33", "--channel-kind", "voice"]


def run(argv, transport, env=None):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        status = main(argv, variables=_ENV if env is None else env, transport=transport)
    return status, stdout.getvalue(), stderr.getvalue()


def response(payload):
    return 200, json.dumps(payload).encode("utf-8")


class DiscordPreflightTests(unittest.TestCase):
    def test_explicit_metadata_only_success(self):
        transport = Mock(side_effect=[
            response({"id": "11", "bot": True, "username": "fixture-bot"}),
            response({"id": "33", "guild_id": "22", "type": 2, "name": "fixture-channel"}),
        ])
        status, stdout, stderr = run([*_TARGET, "--confirm-private-test"], transport)
        self.assertEqual((status, stdout, stderr), (0, "discord_test_metadata_ok (read only)\n", ""))
        self.assertEqual([call.args[0] for call in transport.call_args_list], [
            "/users/@me", "/channels/33",
        ])

    def test_confirmation_and_credential_are_required_before_transport(self):
        transport = Mock(side_effect=AssertionError("no transport expected"))
        self.assertEqual(run(_TARGET, transport, {})[2], "private_test_confirmation_required\n")
        self.assertEqual(
            run([*_TARGET, "--confirm-private-test"], transport, {})[2],
            "discord_bot_credential_unavailable\n",
        )
        transport.assert_not_called()

    def test_wrong_bot_or_limited_response_stops_before_the_channel(self):
        for first, error in (
            (response({"id": "12", "bot": True}), "unexpected_discord_bot"),
            ((429, b"fixture-only error detail"), "discord_rate_limited"),
        ):
            with self.subTest(error=error):
                transport = Mock(return_value=first)
                self.assertEqual(run([*_TARGET, "--confirm-private-test"], transport), (1, "", error + "\n"))
                transport.assert_called_once()

    def test_guild_and_channel_type_are_both_checked(self):
        for guild, kind in (("23", 2), ("22", 0)):
            with self.subTest(guild=guild, kind=kind):
                transport = Mock(side_effect=[
                    response({"id": "11", "bot": True}),
                    response({"id": "33", "guild_id": guild, "type": kind}),
                ])
                self.assertEqual(
                    run([*_TARGET, "--confirm-private-test"], transport),
                    (1, "", "unexpected_discord_test_channel\n"),
                )

    def test_default_transport_uses_fixed_https_get_and_does_not_follow_redirects(self):
        # Use the real CLI and transport policy, replacing only the socket/HTTP library.
        connection = Mock()
        connection.getresponse.return_value.status = 302
        with patch("apps.controller.discord_preflight.http.client.HTTPSConnection", return_value=connection) as ctor:
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                status = main([*_TARGET, "--confirm-private-test"], variables=_ENV)
        self.assertEqual((status, stdout.getvalue(), stderr.getvalue()), (1, "", "unexpected_discord_status\n"))
        self.assertEqual(ctor.call_args.args, ("discord.com",))
        self.assertGreater(ctor.call_args.kwargs["timeout"], 0)
        self.assertTrue(ctor.call_args.kwargs["context"].check_hostname)
        self.assertEqual(connection.request.call_args.args, ("GET", "/api/v10/users/@me"))
        self.assertEqual(
            connection.request.call_args.kwargs["headers"]["Authorization"], "Bot synthetic-placeholder"
        )
        connection.request.assert_called_once()
        connection.getresponse.return_value.read1.assert_not_called()


if __name__ == "__main__":
    unittest.main()
