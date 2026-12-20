import json
import pickle
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from packages.security.config import (
    ConfigurationError,
    CredentialError,
    EnvironmentCredentialProvider,
    load_config,
    parse_config,
    resolve_discord_token,
)


class ConfigTests(unittest.TestCase):
    def test_defaults_and_explicit_local_overrides(self):
        config = parse_config({})
        self.assertTrue(config.manual_join)
        self.assertTrue(config.long_term_memory_requires_individual_consent)
        self.assertFalse(config.external_api_enabled)
        self.assertFalse(config.auto_leave_when_empty)
        self.assertEqual((config.proactive_level, config.short_term_turns, config.temperature), (50, 40, 0.8))
        with TemporaryDirectory() as folder:
            path = Path(folder) / "settings.json"
            path.write_text(json.dumps({"bind_host": "::1", "max_reply_chars": 90}), encoding="utf-8")
            self.assertEqual(load_config(path).bind_host, "::1")
            path.write_text('{"temperature":1,"temperature":2}', encoding="utf-8")
            with self.assertRaisesRegex(ConfigurationError, "duplicate"):
                load_config(path)

    def test_invalid_input_never_appears_in_settings_errors(self):
        for value in (
            {"token": "synthetic-nonsecret"},
            {"bind_host": "synthetic-nonsecret"},
            {"manual_join": False},
            {"external_api_enabled": True},
            {"proactive_level": True},
            {"decision_wait_min_seconds": 300},
        ):
            with self.subTest(value=value):
                with self.assertRaises(ConfigurationError) as caught:
                    parse_config(value)
                self.assertNotIn("synthetic-nonsecret", str(caught.exception))

    def test_provider_opt_in_and_redaction(self):
        sample = "synthetic-nonsecret"
        provider = EnvironmentCredentialProvider({"LOCAL_AI_COMPANION_DISCORD_BOT_TOKEN": sample})
        with self.assertRaises(CredentialError):
            resolve_discord_token(parse_config({}), environment=provider)
        token = resolve_discord_token(parse_config({"credential_provider": "environment"}), environment=provider)
        self.assertNotIn(sample, f"{token} {token!r}")
        self.assertEqual(token.reveal_for_transport(), sample)
        with self.assertRaises(TypeError):
            pickle.dumps(token)

        class BrokenProvider:
            def read(self, identifier):
                raise RuntimeError(sample)

        with self.assertRaises(CredentialError) as caught:
            resolve_discord_token(parse_config({}), os_store=BrokenProvider())
        self.assertNotIn(sample, str(caught.exception))
