import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from ppigfinder.ui.menu_balloons import BALLOONS, normalize_label, lookup


class NormalizeTests(unittest.TestCase):
    def test_labels_ignore_emoji_shortcuts_and_punctuation(self):
        self.assertEqual(normalize_label("📷 Export Figure  (P+S / Ctrl+Shift+P)"), "export figure")
        self.assertEqual(normalize_label("Reset to &default size  (85% × 90%)"), "reset to default size")
        self.assertEqual(normalize_label("📚 References && methodology"), "references methodology")
        self.assertEqual(normalize_label("📂 Load AF3 results directory..."), "load af3 results directory")
        self.assertEqual(normalize_label("️ Parameters"), "parameters")

    def test_every_entry_has_title_and_text(self):
        for key, (title, text) in BALLOONS.items():
            self.assertEqual(key, normalize_label(key))
            self.assertTrue(title and len(text) > 20, key)
        self.assertIsNotNone(lookup("Export Project Snapshot v3"))


class WindowTests(unittest.TestCase):
    def test_every_menu_item_gets_a_balloon(self):
        try:
            from PyQt6.QtWidgets import QApplication
        except Exception:
            self.skipTest("PyQt6 not available")
        import ppigfinder.legacy_v29_14 as legacy
        from ppigfinder.ui.menu_installers import install_modular_gui_actions
        from ppigfinder.ui.recent_files import install_recent_files_menu
        from ppigfinder.ui.menu_balloons import apply_menu_balloons, unexplained_actions

        app = QApplication.instance() or QApplication([])
        window = legacy.ppigFinderApp()
        try:
            install_recent_files_menu(window, lambda path: None)
            install_modular_gui_actions(window)
            apply_menu_balloons(window)
            self.assertEqual(unexplained_actions(window), [])
            seen = 0
            for action in window.menuBar().actions():
                if action.menu() is None:
                    continue
                self.assertTrue(action.menu().toolTipsVisible())
                for item in action.menu().actions():
                    if item.isSeparator():
                        continue
                    seen += 1
                    self.assertIn("<b>", item.toolTip(), item.text())
            self.assertGreater(seen, 40)
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
