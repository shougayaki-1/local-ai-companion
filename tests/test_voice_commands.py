import unittest

from apps.controller.voice_commands import VoiceCommand, VoiceCommands


class FakeVoicePort:
    def __init__(self):
        self.calls = []
        self.join_available = True

    def join(self, channel_id):
        self.calls.append(("join", channel_id))
        return self.join_available

    def leave(self):
        self.calls.append(("leave",))

    def pause(self):
        self.calls.append(("pause",))

    def resume(self):
        self.calls.append(("resume",))


def request(action, *, actor="operator", guild="guild-a", channel="voice-a"):
    return VoiceCommand(action, guild, actor, channel)


class VoiceCommandsTests(unittest.TestCase):
    def test_no_implicit_join_and_default_deny(self):
        port = FakeVoicePort()
        commands = VoiceCommands(port)
        self.assertEqual(commands.dispatch(request("join")), "denied")
        self.assertEqual(port.calls, [])

    def test_explicit_lifecycle_and_present_resume(self):
        port = FakeVoicePort()
        commands = VoiceCommands(port, is_allowed=lambda r: r.actor_id == "operator")
        self.assertEqual(commands.dispatch(request("join", actor="guest")), "denied")
        self.assertEqual(commands.dispatch(request("join", channel=None)), "voice-channel-required")
        self.assertEqual(commands.dispatch(request("join")), "joined")
        self.assertEqual(commands.dispatch(request("join")), "busy")
        self.assertEqual(commands.dispatch(request("pause", channel=None)), "paused")
        self.assertEqual(commands.dispatch(request("pause")), "already-paused")
        self.assertEqual(commands.dispatch(request("resume", channel="voice-b")), "active-voice-channel-required")
        self.assertEqual(commands.dispatch(request("resume")), "resumed")
        self.assertEqual(commands.dispatch(request("leave", channel=None)), "left")
        self.assertEqual(commands.dispatch(request("resume")), "inactive")
        self.assertEqual(port.calls, [("join", "voice-a"), ("pause",), ("resume",), ("leave",)])

    def test_scope_is_unchanged_by_other_guild_or_unavailable_port(self):
        port = FakeVoicePort()
        commands = VoiceCommands(port, is_allowed=lambda r: r.actor_id == "operator")
        port.join_available = False
        self.assertEqual(commands.dispatch(request("join")), "join-unavailable")
        self.assertEqual(commands.dispatch(request("leave")), "inactive")
        port.join_available = True
        self.assertEqual(commands.dispatch(request("join")), "joined")
        self.assertEqual(commands.dispatch(request("leave", guild="guild-b")), "denied")
        self.assertEqual(commands.dispatch(request("leave")), "left")
        self.assertEqual(port.calls, [("join", "voice-a"), ("join", "voice-a"), ("leave",)])


if __name__ == "__main__":
    unittest.main()
