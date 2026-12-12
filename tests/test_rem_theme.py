"""Character assets keep their colours and transparency in every theme."""
import unittest

from PIL import ImageChops

import rem_theme


class RemArtTests(unittest.TestCase):
    def test_system_theme_is_default_and_rem_remains_available(self):
        from i18n import I18n, SUPPORTED_LANGS, T
        from styles import STYLES, DEFAULT_STYLE

        self.assertIn("Rem", STYLES)
        self.assertEqual(DEFAULT_STYLE, "System")
        self.assertEqual(SUPPORTED_LANGS, ["zh"])
        self.assertEqual(I18n("en").t("app.title"), "PC 系统自动脚本")
        self.assertTrue(all(set(entry) == {"zh"} for entry in T.values()))

    def test_style_switching_is_wired(self):
        """The UI exposes a picker for the available themes."""
        import inspect
        from main import App
        from desktop_ui.controls import WidgetFactory
        from desktop_ui.settings_page import SettingsView

        self.assertTrue(callable(App._switch_style))
        self.assertTrue(callable(App._build_settings_page))
        self.assertIs(App._switch_style, WidgetFactory._switch_style)
        self.assertIs(App._build_settings_page, SettingsView._build_settings_page)
        settings = inspect.getsource(App._build_settings_page)
        self.assertIn("_style_dropdown", settings)
        self.assertIn("self._switch_style(choices[choice])", settings)

    def test_theme_does_not_recolour_character(self):
        original = rem_theme.draw_rem(128)
        tinted = rem_theme.draw_rem(128, {"hair": "#ff0000", "skin": "#00ff00"})
        self.assertIsNone(ImageChops.difference(original, tinted).getbbox(alpha_only=False))

    def test_backdrop_preserves_transparent_character_edges(self):
        from unittest.mock import patch
        from PIL import Image

        transparent = Image.new("RGBA", (128, 128), (255, 0, 0, 0))
        with patch.object(rem_theme, "rem_sprite", return_value=transparent):
            rem_theme._backdrop.cache_clear()
            result = rem_theme.backdrop(400, 300, {**rem_theme.CHAR_DEFAULTS, "hair_l": "#101820"},
                                        "#101820", "#101820")
        self.assertEqual(result.getpixel((399, 150)), (16, 24, 32, 255))
        rem_theme._backdrop.cache_clear()
