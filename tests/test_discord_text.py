import unittest

from packages.conversation.discord_text import DiscordTextOutput, PostStatus, TextPost


class DiscordTextSmokeTests(unittest.TestCase):
    def test_default_off_empty_or_invalid_never_reaches_sink(self):
        calls: list[TextPost] = []
        output = DiscordTextOutput(lambda post: calls.append(post) is None)
        self.assertEqual(output.post("123", "こんにちは"), PostStatus.DISABLED)
        self.assertEqual(output.post("１２３", "こんにちは", enabled=True), PostStatus.INVALID_CHANNEL)
        self.assertEqual(output.post("123", "@here", enabled=True), PostStatus.EMPTY)
        self.assertEqual(calls, [])

    def test_enabled_sends_once_with_plain_short_text_and_no_pings(self):
        calls: list[TextPost] = []
        output = DiscordTextOutput(lambda post: calls.append(post) is None)
        reply = "**こんばんは**\n <@123> @everyone " + "ね" * 130
        self.assertEqual(output.post("123", reply, enabled=True), PostStatus.ACKNOWLEDGED)

        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0].channel_id, "123")
        body = calls[0].message_body()
        self.assertEqual(body["content"], "こんばんは " + "ね" * 94)
        self.assertEqual(
            body["allowed_mentions"],
            {"parse": [], "users": [], "roles": [], "replied_user": False},
        )

    def test_rejection_or_exception_is_unconfirmed_without_retry(self):
        for response in (False, RuntimeError("dry sink unavailable")):
            with self.subTest(response=type(response)):
                calls: list[TextPost] = []

                def sink(post: TextPost) -> bool:
                    calls.append(post)
                    if isinstance(response, Exception):
                        raise response
                    return response

                output = DiscordTextOutput(sink)
                self.assertEqual(
                    output.post("123", "こんにちは", enabled=True), PostStatus.UNCONFIRMED
                )
                self.assertEqual(len(calls), 1)


if __name__ == "__main__":
    unittest.main()
