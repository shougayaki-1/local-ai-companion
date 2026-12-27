import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from packages.conversation.personality import (
    Personality,
    Preset,
    Scene,
    load_custom_profile,
    preset_profile,
    save_custom_profile,
)


class PersonalitySmokeTests(unittest.TestCase):
    def test_all_presets_and_controller_selected_adaptation(self):
        self.assertEqual([preset_profile(p).name for p in Preset], ["友達", "助手", "ユーモア", "状況適応"])
        self.assertEqual(preset_profile(Preset.FRIEND, scene=Scene.HELP), preset_profile(Preset.FRIEND))
        quiet = preset_profile(scene=Scene.QUIET)
        playful = preset_profile(scene=Scene.PLAYFUL)
        self.assertLess(quiet.energy, playful.energy)
        self.assertGreater(preset_profile(scene=Scene.HELP).courtesy, playful.courtesy)

    def test_custom_profile_round_trip_uses_style_fields_only(self):
        profile = Personality("自作", "さん", 60, 40, 55, 50, "ゆっくり、\n自然な口調で")
        with TemporaryDirectory() as root:
            path = Path(root) / "profile.json"
            save_custom_profile(path, profile)
            self.assertEqual(load_custom_profile(path), profile)
            payload = json.loads(path.read_text(encoding="utf-8"))
            payload["permissions"] = {"post": True}
            path.write_text(json.dumps(payload), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_custom_profile(path)

    def test_invalid_styles_fail_without_coercion(self):
        for humor in (-1, 101, True, "42"):
            with self.subTest(humor=humor), self.assertRaises(ValueError):
                Personality("自作", "", humor, 50, 50, 50)
        with self.assertRaises(ValueError):
            Personality("\n", "", 50, 50, 50, 50)


if __name__ == "__main__":
    unittest.main()
