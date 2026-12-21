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


def test_protocol_toolbars_wrap_without_squeezing_controls(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from ppigfinder.legacy_v29_14 import ppigFinderApp
    from ppigfinder.ui.wrapping_toolbar import WrappingToolbar
    from ppigfinder.ui.text_fallback import apply_text_fallback_to_window

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = ppigFinderApp()
    try:
        apply_text_fallback_to_window(window)
        window.show()
        labels = {"AlphaFold", "Interaction results", "Genomic PPI map", "PPI Analysis"}
        checked = set()
        for width, height in ((1500, 900), (1920, 1080)):
            window.resize(width, height)
            app.processEvents()
            for index in range(window._tabs.count()):
                label = window._right_view_label(index)
                if label not in labels:
                    continue
                window._tabs.setCurrentIndex(index)
                for _ in range(5):
                    app.processEvents()
                view = window._tabs.widget(index)
                toolbars = view.findChildren(WrappingToolbar)
                assert toolbars, label
                for toolbar in toolbars:
                    assert toolbar.isVisible(), label
                    positions = []
                    for j in range(toolbar.flow.count()):
                        item = toolbar.flow.itemAt(j)
                        if item.isEmpty():
                            continue
                        geometry = item.geometry()
                        assert toolbar.rect().contains(geometry), (label, geometry)
                        assert not any(geometry.intersects(old) for old in positions)
                        positions.append(geometry)
                    for button in toolbar.findChildren(QtWidgets.QPushButton):
                        if button.isVisible():
                            assert button.width() >= button.sizeHint().width(), button.text()
                checked.add(label)
        assert checked == labels
        header = window._af3a_table.horizontalHeader()
        for index in range(header.count()):
            assert header.sectionSize(index) >= header.sectionSizeHint(index)
    finally:
        window.deleteLater()
        app.processEvents()


def test_wrapping_preserves_widget_identity_and_reflows():
    from ppigfinder.ui.wrapping_toolbar import wrap_toolbar

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    row = QtWidgets.QHBoxLayout()
    buttons = [QtWidgets.QPushButton(f"Action {i}") for i in range(5)]
    for button in buttons:
        row.addWidget(button)
    toolbar = wrap_toolbar(row, (2, 1, 2))
    try:
        toolbar.resize(950, 120)
        toolbar.show()
        app.processEvents()
        wide_height = toolbar.flow.heightForWidth(toolbar.width())
        toolbar.resize(300, 120)
        for _ in range(3):
            app.processEvents()
        narrow_height = toolbar.flow.heightForWidth(toolbar.width())
        assert narrow_height > wide_height
        assert set(toolbar.findChildren(QtWidgets.QPushButton)) == set(buttons)
        assert all(button.width() >= button.sizeHint().width() for button in buttons)
        clicks = []
        buttons[2].clicked.connect(lambda: clicks.append(True))
        buttons[2].click()
        assert clicks == [True]
    finally:
        toolbar.deleteLater()
        app.processEvents()


def test_protocol_panel_reserves_room_for_wide_controls(monkeypatch, tmp_path):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    from ppigfinder.legacy_v29_14 import ppigFinderApp
    from ppigfinder.ui.wrapping_toolbar import WrappingToolbar

    app = QtWidgets.QApplication.instance() or QtWidgets.QApplication([])
    window = ppigFinderApp()
    try:
        window.resize(1500, 900)
        window.show()
        window._switch_right_view_by_label("Genomic PPI map")
        app.processEvents()

        window._ppi_arc_filter_combo.setMinimumWidth(720)

        for _ in range(8):
            app.processEvents()

        view = window._tabs.currentWidget()

        assert window._tabs.minimumWidth() >= view.minimumSizeHint().width()

        for toolbar in view.findChildren(WrappingToolbar):
            for index in range(toolbar.flow.count()):
                item = toolbar.flow.itemAt(index)
                if not item.isEmpty():
                    assert toolbar.rect().contains(item.geometry())

        window._switch_right_view_by_label("Genome")
        app.processEvents()

        assert window._tabs.minimumWidth() == 520

    finally:
        window.deleteLater()
        app.processEvents()
