import pytest

QtWidgets = pytest.importorskip("PyQt6.QtWidgets")


def test_classic_navigation_and_job_builder(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from ppigfinder.legacy_v29_14 import ppigFinderApp
    from ppigfinder.ui.menu_installers import install_modular_gui_actions
    from ppigfinder.ui.tab_compactor import compact_tab_labels

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = ppigFinderApp()
    try:
        install_modular_gui_actions(window)
        compact_tab_labels(window)
        actions = window._top_right_panel_actions
        captions = [action.text() for action in actions]
        for caption in ("Genome", "DNA", "Protein", "HMM",
                        "AlphaFold", "Submit AF3", "AF3 table results",
                        "PPI Map", "PPI Analysis"):
            assert any(caption in name for name in captions), captions
        assert "Submit AF3 via Server" in [
            window._right_view_label(i) for i in range(window._tabs.count())
        ]
        assert not window._af3_mode_desc_label.isHidden()
        assert "Customize new sequence" in window._af3_custom_btn.text()
        alpha_menus = [
            action for action in window.menuBar().actions()
            if action.text() == "AlphaFold" and action.menu() is not None
        ]
        assert not alpha_menus
        system_menu = next(
            action.menu() for action in window.menuBar().actions()
            if action.text() == "System"
        )
        assert "Import AF3 Results Folder" in [
            action.text() for action in system_menu.actions()
        ]
    finally:
        window.deleteLater()
        app.processEvents()
