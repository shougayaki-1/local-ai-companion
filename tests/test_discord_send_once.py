"""Synthetic-only Discord send-once tests."""

from contextlib import redirect_stderr, redirect_stdout
import io
import json
import unittest
from unittest.mock import Mock, patch

from apps.controller.discord_send_once import main


_ARGS = ["--bot-id", "11", "--guild-id", "22", "--channel-id", "33"]
_CONFIRM = "--confirm-private-test-send"
_ENV = {"LOCAL_AI_COMPANION_DISCORD_BOT_TOKEN": "synthetic-placeholder"}
_RESPONSE = b'{"id":"44","channel_id":"33","author":{"id":"11"}}'


def run(args, getters, poster, env=None):
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        status = main(
            args, variables=_ENV if env is None else env,
            transport=getters, send_transport=poster,
        )
    return status, stdout.getvalue(), stderr.getvalue()


def metadata(channel_type=0):
    return Mock(side_effect=[
        (200, b'{"id":"11","bot":true}'),
        (200, json.dumps({"id": "33", "guild_id": "22", "type": channel_type}).encode()),
    ])


class DiscordSendOnceTests(unittest.TestCase):
    def test_success_confirms_two_gets_before_one_canned_post(self):
        for flag, expected in (
            ([], "Local AI Companion 接続確認（テスト）"),
            (["--muse-smoke-content"], "Local AI Companion 接続確認（Muse Glimmer 1.5）：7×8＝56"),
        ):
            with self.subTest(flag=flag):
                getter, poster = metadata(), Mock(return_value=(200, _RESPONSE))
                calls = Mock()
                calls.attach_mock(getter, "GET")
                calls.attach_mock(poster, "POST")
                self.assertEqual(
                    run([*_ARGS, _CONFIRM, *flag], getter, poster),
                    (0, "discord_test_message_confirmed\n", ""),
                )
                self.assertEqual([(c[0], c.args[0]) for c in calls.mock_calls], [
                    ("GET", "/users/@me"), ("GET", "/channels/33"), ("POST", "/channels/33/messages"),
                ])
                body = json.loads(poster.call_args.args[2])
                self.assertEqual(body, {
                    "content": expected,
                    "allowed_mentions": {"parse": [], "users": [], "roles": [], "replied_user": False},
                    "tts": False,
                })

    def test_user_opt_in_and_text_type_are_required(self):
        getter, poster = metadata(channel_type=2), Mock()
        self.assertEqual(run(_ARGS, getter, poster, {})[2], "private_test_send_confirmation_required\n")
        getter.assert_not_called()
        self.assertEqual(run([*_ARGS, _CONFIRM], getter, poster)[2], "unexpected_discord_test_channel\n")
        poster.assert_not_called()

    def test_response_loss_or_wrong_confirmation_never_retries(self):
        for result in (TimeoutError("no reply"), (200, b"{}"), (503, b"unexpected")):
            with self.subTest(result=result):
                poster = Mock(side_effect=[result])
                self.assertEqual(
                    run([*_ARGS, _CONFIRM], metadata(), poster),
                    (1, "", "discord_send_unconfirmed_not_retried\n"),
                )
                poster.assert_called_once()

    def test_default_post_transport_is_fixed_https_and_ignores_redirect(self):
        connection = Mock()
        connection.getresponse.return_value.status = 302
        with patch("apps.controller.discord_preflight.http.client.HTTPSConnection", return_value=connection) as ctor:
            stdout, stderr = io.StringIO(), io.StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                status = main([*_ARGS, _CONFIRM], variables=_ENV, transport=metadata())
        self.assertEqual((status, stdout.getvalue(), stderr.getvalue()),
                         (1, "", "discord_send_unconfirmed_not_retried\n"))
        self.assertEqual(ctor.call_args.args, ("discord.com",))
        self.assertEqual(connection.request.call_args.args, ("POST", "/api/v10/channels/33/messages"))
        self.assertEqual(connection.request.call_args.kwargs["headers"]["Content-Type"], "application/json")
        connection.request.assert_called_once()
        connection.getresponse.return_value.read1.assert_not_called()


if __name__ == "__main__":
    unittest.main()
