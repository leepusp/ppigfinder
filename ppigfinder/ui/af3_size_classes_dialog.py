"""Editable table of AF3 size classes (cluster independent)."""

from __future__ import annotations

try:
    from PyQt6.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
        QTableWidget, QTableWidgetItem, QMessageBox, QSpinBox,
    )
except ImportError:  # pragma: no cover
    from PyQt5.QtWidgets import (
        QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QComboBox,
        QTableWidget, QTableWidgetItem, QMessageBox, QSpinBox,
    )

from ppigfinder.integrations.remote.af3_slurm_classes import (
    PRESETS,
    build_classes,
    custom_classes_path,
    load_custom_classes,
    save_classes,
    size_summary,
    suggest_classes,
    SizeClass,
)

COLUMNS = [
    "Up to tokens\n(blank = no limit)",
    "Partition\n(optional)",
    "CPUs",
    "Memory\n(e.g. 128G)",
    "Walltime\n(e.g. 04:00:00)",
    "GPU / GRES\n(e.g. gpu:1)",
    "Extra command arguments\n(optional)",
]

HELP = (
    "Predictions are sorted from smallest to largest (tokens: about one per "
    "residue, times the chain copies) and each class is sent as its own "
    "submission, smallest first, with the resources on its row. Order the "
    "rows by increasing limit; only the last row may have no limit. "
    "Partition empty = use the Partition field of the Submit jobs tab. "
    "Extra arguments are appended to the Custom command (for example a GPU "
    "memory option of your AF3 wrapper). Saved in "
    "~/.ppigfinder/af3-size-classes.json."
)


class SizeClassesDialog(QDialog):

    def __init__(self, parent=None, jobs=None, defaults=None):
        super().__init__(parent)
        self.jobs = list(jobs or [])
        self.defaults = defaults
        self.setWindowTitle("AF3 size classes")
        self.resize(980, 380)

        layout = QVBoxLayout(self)
        note = QLabel(HELP)
        note.setWordWrap(True)
        layout.addWidget(note)

        self.table = QTableWidget(0, len(COLUMNS))
        self.table.setHorizontalHeaderLabels(COLUMNS)
        self.table.horizontalHeader().setStretchLastSection(True)
        layout.addWidget(self.table, 1)

        if self.jobs:
            suggest_row = QHBoxLayout()
            suggest_row.addWidget(QLabel(size_summary(self.jobs)))
            suggest_row.addStretch(1)
            suggest_row.addWidget(QLabel("Classes:"))
            self.suggest_count = QSpinBox()
            self.suggest_count.setRange(1, 8)
            self.suggest_count.setValue(3)
            suggest_row.addWidget(self.suggest_count)
            suggest = QPushButton("Suggest from my predictions")
            suggest.setToolTip(
                "Sets the token limits from the real size distribution of the "
                "loaded predictions (equal-sized groups) and, if a reference is "
                "chosen below, the resources of each class. Otherwise every "
                "class starts with the Submit jobs form values. Always "
                "review the table."
            )
            suggest.clicked.connect(self.suggest)
            suggest_row.addWidget(suggest)
            layout.addLayout(suggest_row)

            reference_row = QHBoxLayout()
            reference_row.addStretch(1)
            reference_row.addWidget(QLabel("Resources for each class from:"))
            self.reference = QComboBox()
            self.reference.addItem("Submit jobs form (same for all)", "")
            for name in PRESETS:
                self.reference.addItem(f"Reference: {name}", name)
            self.reference.setToolTip(
                "The reference table sets CPUs, memory, walltime and GPU/GRES "
                "of each suggested class from the largest prediction in it. "
                "Presets are examples: check them against your cluster."
            )
            reference_row.addWidget(self.reference)
            layout.addLayout(reference_row)

        row = QHBoxLayout()
        add = QPushButton("Add class")
        add.clicked.connect(lambda: self.add_row())
        remove = QPushButton("Remove selected")
        remove.clicked.connect(self.remove_selected)
        self.preset = QComboBox()
        self.preset.addItems(list(PRESETS))
        load = QPushButton("Load preset")
        load.setToolTip(
            "Replaces the table with a starting point. Presets are only "
            "examples: check them against your cluster's limits."
        )
        load.clicked.connect(self.load_preset)
        row.addWidget(add)
        row.addWidget(remove)
        row.addStretch(1)
        row.addWidget(self.preset)
        row.addWidget(load)
        layout.addLayout(row)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        save = QPushButton("Save and close")
        save.clicked.connect(self.save_and_close)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        buttons.addWidget(save)
        buttons.addWidget(cancel)
        layout.addLayout(buttons)

        existing = ()

        try:
            existing = load_custom_classes()
        except ValueError:
            pass

        if existing:
            self.set_classes(existing)
        elif self.jobs and hasattr(self, "suggest_count"):
            self.suggest()
        else:
            self.set_classes(next(iter(PRESETS.values())))

    def add_row(self, values=("", "", "8", "128G", "12:00:00", "gpu:1", "")):
        index = self.table.rowCount()
        self.table.insertRow(index)

        for column, value in enumerate(values):
            self.table.setItem(index, column, QTableWidgetItem(str(value)))

    def remove_selected(self):
        rows = sorted(
            {i.row() for i in self.table.selectedIndexes()}, reverse=True
        )

        for index in rows:
            self.table.removeRow(index)

    def set_classes(self, classes):
        self.table.setRowCount(0)

        for item in classes:
            self.add_row((
                "" if item.max_tokens is None else item.max_tokens,
                item.partition, item.cpus, item.memory, item.walltime,
                item.gres, item.extra_args,
            ))

    def suggest(self):
        base = self.defaults or SizeClass(
            "", None, 8, "128G", "12:00:00", "gpu:1"
        )
        name = self.reference.currentData() if hasattr(self, "reference") else ""
        self.set_classes(
            suggest_classes(
                self.jobs, self.suggest_count.value(), base,
                PRESETS.get(name) if name else None,
            )
        )

    def load_preset(self):
        self.set_classes(PRESETS[self.preset.currentText()])

    def rows(self):
        return [
            [
                (self.table.item(r, c).text() if self.table.item(r, c) else "")
                for c in range(len(COLUMNS))
            ]
            for r in range(self.table.rowCount())
        ]

    def classes(self):
        return build_classes(self.rows())

    def save_and_close(self):
        try:
            save_classes(self.classes())
        except (ValueError, OSError) as exc:
            QMessageBox.warning(self, "AF3 size classes", str(exc))
            return

        self.accept()

    @staticmethod
    def path():
        return custom_classes_path()
