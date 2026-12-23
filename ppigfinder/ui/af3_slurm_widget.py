"""Cluster-independent AF3/Slurm submission interface."""

from __future__ import annotations

from copy import deepcopy
from pathlib import Path
from dataclasses import asdict
from datetime import datetime, timezone

import json
import posixpath

try:
    from PyQt6.QtCore import QThread, QTimer, pyqtSignal
    from PyQt6.QtGui import QBrush, QColor
    from PyQt6.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
        QFormLayout, QGroupBox, QScrollArea,
        QLineEdit, QComboBox, QSpinBox,
        QLabel, QPushButton, QPlainTextEdit, QCheckBox,
        QFileDialog, QMessageBox, QTabWidget,
        QTableWidget, QTableWidgetItem, QAbstractItemView,
    )
except ImportError:
    from PyQt5.QtCore import QThread, QTimer, pyqtSignal
    from PyQt5.QtGui import QBrush, QColor
    from PyQt5.QtWidgets import (
        QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
        QFormLayout, QGroupBox, QScrollArea,
        QLineEdit, QComboBox, QSpinBox,
        QLabel, QPushButton, QPlainTextEdit, QCheckBox,
        QFileDialog, QMessageBox, QTabWidget,
        QTableWidget, QTableWidgetItem, QAbstractItemView,
    )

from ppigfinder.integrations.af3.runner import AF3RunnerConfig
from ppigfinder.integrations.remote.af3_slurm_split import (
    DEFAULT_MAX_ARRAY_TASKS,
    merge_status,
    parse_job_ids,
    part_name,
    split_jobs,
    submit_in_parts,
    task_count,
)
from ppigfinder.integrations.remote.af3_slurm_status import (
    status_rows,
    summary_text,
)
from ppigfinder.integrations.remote import af3_slurm_history as history
from ppigfinder.integrations.remote import af3_job_order
from ppigfinder.integrations.remote import af3_slurm_retry as af3_retry
from ppigfinder.integrations.remote.af3_slurm_classes import (
    custom_classes_path,
    describe_plans,
    load_custom_classes,
    plan_by_size,
    plan_sorted,
    size_summary,
)
from ppigfinder.integrations.af3.job_adapter import (
    normalize_protein_jobs,
)

from ppigfinder.integrations.remote import (
    RemoteProfile,
    OpenSSHTransport,
    SSHTransport,
)

from ppigfinder.integrations.remote.af3_slurm_remote import (
    RemoteAF3Slurm,
)

from ppigfinder.structure_prediction.af3_slurm_bundle import (
    AF3SlurmConfig,
    write_af3_slurm_bundle,
)


from ppigfinder.integrations.remote.af3_slurm_local import (
    LocalWorkspace,
    LocalAF3Slurm,
    require_slurm,
)


BUTTON_HELP = {
    "Load jobs from current session": (
        "Loads every prediction job built in this ppigfinder session "
        "(it can be thousands). To test with a single prediction use "
        "'Load JSON file(s) from disk'."
    ),
    "Connect to Server": "Opens the SSH session with the host, user and password or key above. The password is typed here, never stored.",
    "Discover Slurm resources": "Asks the cluster which partitions, GPUs and limits exist, to help fill the resource fields.",
    "Load JSON file(s) from disk": "Loads AF3 input files from disk. Use one file to test with a single prediction.",
    "Load selected submission": "Brings back the Slurm job IDs of the submission chosen above (one ID per part).",
    "Recover IDs from server": "Asks the server for the job ID of each part of the selected submission. Use it if the local history lacks them.",
    "Download all parts": "Downloads the results and logs of every part of the selected submission, each into its own new folder.",
    "Recover experiment": "After opening an existing bundle: finds it on the server and recovers its Slurm job ID, if it was submitted.",
    "Load failed predictions": "Puts the predictions of tasks that failed back in Submit jobs, to send them again as a new experiment (after Refresh array status). Uses the local copy of the submission; nothing is sent.",
    "Refresh array status": "Updates the table with the state of each task. Accepts several comma-separated job IDs, one per submission.",
    "Cancel array": "Cancels every Slurm job listed in the job ID field. Finished tasks keep their results.",
    "Download results and logs": "Copies the results and log files of the experiment from the server to a local folder.",
    "Import local AF3 results": "Loads the downloaded folder into the AF3 table results. Downloading alone does not import.",
    "Upload + Submit all": "Prepares the bundle, uploads it, verifies it and submits it to Slurm. Large lists are split into several submissions after you confirm.",
    "Export bundle": "Writes the job files and Slurm scripts to a local folder without connecting.",
    "Open existing bundle": "Reuses a bundle that was exported earlier.",
    "Upload bundle (no submission)": "Sends the bundle to the cluster and verifies it, but starts no job.",
    "Validate Slurm": "Checks the uploaded bundle and its Slurm script without submitting it.",
    "Submit to Slurm": "Submits the bundle that was already uploaded and verified.",
}


class OperationWorker(QThread):

    def __init__(self, operation, parent=None):
        super().__init__(parent)
        self.operation = operation
        self.result = None
        self.error = None

    def run(self):
        try:
            self.result = self.operation()
        except Exception as exc:
            self.error = f"{type(exc).__name__}: {exc}"


class AF3SlurmWidget(QWidget):

    # Lets worker threads append to the log safely.
    message_signal = pyqtSignal(str)

    def __init__(
        self,
        session_jobs,
        import_results=None,
        parent=None,
    ):
        super().__init__(parent)

        self.session_jobs = session_jobs
        self.import_results = import_results

        self.transport = None
        self.controller = None
        self.bundle = None
        self.receipt = None
        self.jobs = []
        self._order_files = {}
        self._project_groups = set()

        self.worker = None
        self.callback = None

        self.fields = {}
        self._field_forms = {}

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)

        # Keep the classic four-tab workflow from the published protocol.
        # Every control below still calls the v2.10.0 execution backend.
        self.panel = QWidget()
        outer.addWidget(self.panel)
        layout = QVBoxLayout(self.panel)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        top_bar = QHBoxLayout()
        self.connection_status = QLabel("Not connected")
        top_bar.addWidget(self.connection_status, 1)
        disconnect_button = QPushButton("Disconnect")
        disconnect_button.clicked.connect(self.disconnect_remote)
        top_bar.addWidget(disconnect_button)
        layout.addLayout(top_bar)

        self.workflow_tabs = QTabWidget()
        layout.addWidget(self.workflow_tabs, 1)

        def page(title):
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            content = QWidget()
            scroll.setWidget(content)
            form_layout = QVBoxLayout(content)
            form_layout.setContentsMargins(4, 4, 4, 4)
            form_layout.setSpacing(4)
            tab = QWidget()
            tab_layout = QVBoxLayout(tab)
            tab_layout.setContentsMargins(0, 0, 0, 0)
            tab_layout.addWidget(scroll, 1)
            self.workflow_tabs.addTab(tab, title)
            return form_layout, tab_layout

        connect_layout, _ = page("Connect")
        submit_layout, submit_page = page("Submit jobs")
        monitor_layout, _ = page("Monitor")
        results_layout, _ = page("Results")

        self.operation_status = QLabel("")
        self.operation_status.setWordWrap(True)
        self.operation_status.setToolTip("Detailed operation logs are in the Monitor tab.")
        layout.addWidget(self.operation_status)

        local_button = QPushButton("Local / standalone execution (no Slurm)")
        local_button.clicked.connect(self.open_standalone_runner)

        def group(title, page_layout):
            box = QGroupBox(title)
            form = QFormLayout(box)

            wrap_policy = getattr(
                QFormLayout, "RowWrapPolicy", QFormLayout
            )

            growth_policy = getattr(
                QFormLayout, "FieldGrowthPolicy", QFormLayout
            )

            form.setRowWrapPolicy(
                wrap_policy.WrapLongRows
            )

            form.setFieldGrowthPolicy(
                growth_policy.AllNonFixedFieldsGrow
            )

            form.setHorizontalSpacing(10)
            form.setVerticalSpacing(6)

            page_layout.addWidget(box)
            return form

        def text_field(form, key, label, placeholder=""):
            field = QLineEdit()
            field.setPlaceholderText(placeholder)
            self.fields[key] = field
            self._field_forms[key] = form
            form.addRow(label, field)
            return field

        def number_field(form, key, label, value, maximum):
            field = QSpinBox()
            field.setRange(1, maximum)
            field.setValue(value)
            self.fields[key] = field
            form.addRow(label, field)
            return field

        def buttons(form, actions):

            grid = QGridLayout()
            grid.setSpacing(5)

            grid.setColumnStretch(0, 1)
            grid.setColumnStretch(1, 1)

            for index, (title, action) in enumerate(actions):

                button = QPushButton(title)
                button.setToolTip(BUTTON_HELP.get(title, title))
                button.clicked.connect(action)

                row = index // 2
                column = index % 2

                span = (
                    2 if index == len(actions) - 1
                    and column == 0 else 1
                )

                grid.addWidget(
                    button, row, column, 1, span
                )

            form.addRow(grid)

            return [
                grid.itemAt(i).widget()
                for i in range(grid.count())
            ]

        conn = group("SSH connection / execution target", connect_layout)
        self._connection_form = conn

        self.target = QComboBox()

        self.target.addItem(
            "Remote HPC (SSH)", "remote"
        )

        self.target.addItem(
            "Current HPC (no SSH)", "current"
        )

        conn.addRow("Target", self.target)

        text_field(conn, "username", "User (optional)", "e.g. my username")
        text_field(conn, "host", "Server / SSH alias", "e.g. research-hpc")

        port = text_field(
            conn, "port", "Port (0 = SSH config / default 22)"
        )
        port.setText("0")
        port.setToolTip("0 uses SSH configuration or the standard SSH port 22.")

        subdir = text_field(
            conn, "subdir", "HPC workspace inside home directory"
        )
        subdir.setText("ppigfinder-runs")

        self.auth = QComboBox()

        self.auth.addItem("SSH keys / agent", "keys")
        self.auth.addItem("Password", "password")

        conn.addRow("Authentication", self.auth)

        password = text_field(conn, "password", "Password")

        password.setEchoMode(
            QLineEdit.EchoMode.Password
            if hasattr(QLineEdit, "EchoMode")
            else QLineEdit.Password
        )

        password.setEnabled(False)

        def update_auth_fields(*_):

            enabled = (
                self.auth.currentData() == "password"
            )

            password.setEnabled(enabled)

            self._set_field_row_visible(
                "password", enabled
            )

        self.auth.currentIndexChanged.connect(
            update_auth_fields
        )

        update_auth_fields()

        connection_buttons = buttons(conn, [
            ("Connect to Server", self.connect_remote),
            ("Discover Slurm resources", self.discover_resources),
        ])

        self._connect_button = connection_buttons[0]

        conn.addRow(local_button)

        inputs = group("JSON source", submit_layout)

        input_buttons = buttons(inputs, [
            ("Load jobs from current session", self.load_session),
            ("Load JSON file(s) from disk", self.load_files),
        ])
        input_buttons[1].setToolTip(
            "Load individual JSON objects or files containing grouped JSON arrays."
        )

        self.jobs_label = QLabel("0 jobs loaded")
        inputs.addRow(self.jobs_label)

        number_field(
            inputs, "seeds", "Model seeds", 1, 100
        )

        self.template_mode = QComboBox()

        self.template_mode.addItem(
            "Preserve input / default", "preserve"
        )
        self.template_mode.addItem(
            "Disable templates", "disable"
        )

        inputs.addRow("Templates", self.template_mode)

        execution = group("Job naming", submit_layout)

        name = text_field(
            execution, "experiment", "Experiment name"
        )

        name.setText(
            "af3_" + datetime.now(timezone.utc).strftime(
                "%Y%m%d_%H%M%S"
            )
        )

        text_field(
            execution, "remote_root",
            "HPC experiment path",
            "Automatic after initialization; manual for offline export"
        )

        # Read-only preview of normalized inputs, not scheduler job status.
        self.jobs_table = QTableWidget(0, 5)
        self.jobs_table.setHorizontalHeaderLabels(
            ["JSON / Name", "Chains", "Residues", "Size (KiB)", "Input"]
        )
        no_edit = getattr(QAbstractItemView, "EditTrigger", QAbstractItemView)
        self.jobs_table.setEditTriggers(no_edit.NoEditTriggers)
        self.jobs_table.horizontalHeader().setStretchLastSection(True)
        self.jobs_table.setMinimumHeight(140)
        submit_layout.addWidget(self.jobs_table, 1)

        af3 = group("AF3 environment / backend", connect_layout)

        self.backend = QComboBox()

        self.backend.addItem(
            "Official Python", "official"
        )
        self.backend.addItem(
            "Apptainer / Singularity", "apptainer"
        )
        self.backend.addItem(
            "Docker", "docker"
        )

        af3.addRow("Backend", self.backend)

        text_field(
            af3, "python", "AF3 Python executable",
            "/path/to/python"
        )

        text_field(
            af3, "script", "Official AF3 script",
            "/path/to/run_alphafold.py"
        )

        text_field(
            af3, "model_dir", "Model parameters directory"
        )

        text_field(
            af3, "db_dir", "Database directory"
        )

        text_field(
            af3, "activation", "Activation script (optional)",
            "/path/to/setup.sh"
        )

        text_field(
            af3, "apptainer_command", "Container executable",
            "apptainer or singularity"
        )

        text_field(
            af3, "apptainer_image", "Container image (.sif)"
        )

        text_field(
            af3, "container_python", "Python inside container",
            "python"
        )

        text_field(
            af3, "container_script", "AF3 script inside container",
            "/path/to/run_alphafold.py"
        )

        text_field(
            af3, "docker_image", "Docker image"
        )

        text_field(
            af3, "docker_gpu_request", "Docker GPU request",
            "Explicit allocation-specific GPU selection"
        )

        self.backend.addItem(
            "Custom command", "custom"
        )

        text_field(
            af3, "custom_command", "AF3 command",
            "af3"
        )

        custom_help = QLabel(
            "An executable name uses official AF3 arguments "
            "and requires model/database paths. "
            "For an existing custom wrapper, enter its complete "
            "command template with {json_path} and {output_dir}. "
            "Optional placeholders: {job_name}, {model_dir}, {db_dir}. "
            "All AF3 paths refer to the HPC environment. "
            "Do not submit nested Slurm jobs."
        )

        custom_help.setWordWrap(True)

        self._custom_help = custom_help
        af3.addRow(custom_help)

        preview_button = QPushButton(
            "Preview AF3 command"
        )

        preview_button.clicked.connect(
            self.preview_runner_command
        )

        af3.addRow(preview_button)

        self.backend.currentIndexChanged.connect(
            self.update_backend_fields
        )

        self.update_backend_fields()

        slurm = group("Slurm resources", submit_layout)

        self.partition = QComboBox()
        self.partition.setEditable(True)
        self.partition.addItem("")

        self.partition.lineEdit().setPlaceholderText("e.g. max50")

        slurm.addRow("Partition / queue", self.partition)

        text_field(slurm, "account", "Account (optional)", "optional, e.g. chucklab")
        text_field(slurm, "qos", "QoS (optional)", "optional, usually empty")
        text_field(slurm, "memory", "Memory", "e.g. 128G")
        text_field(slurm, "walltime", "Walltime", "e.g. 04:00:00  (HH:MM:SS)")
        text_field(slurm, "gres", "GPU / GRES", "e.g. shard:10  (or gpu:1)")

        example = QLabel(
            "Example (davinci, one prediction): partition max50 \u00b7 memory 128G "
            "\u00b7 walltime 04:00:00 \u00b7 GRES shard:10 \u00b7 CPUs 8. "
            "For thousands of predictions raise 'Predictions per task' so the "
            "array has at most 1000 tasks."
        )
        example.setWordWrap(True)
        example.setStyleSheet("color: #555;")
        slurm.addRow(example)

        number_field(
            slurm, "cpus", "CPUs per task", 1, 4096
        )

        batch_size = number_field(
            slurm, "jobs_per_task", "Predictions per task (batch size)",
            1, 10000
        )
        batch_size.setToolTip(
            "Number of predictions processed sequentially by each Slurm array task. "
            "This groups scheduler work, not native AF3 JSON objects."
        )

        number_field(
            slurm, "max_concurrent", "Maximum concurrent tasks",
            1, 10000
        )

        number_field(
            slurm, "max_array_tasks", "Max tasks per submission",
            DEFAULT_MAX_ARRAY_TASKS, 100000
        )

        retries = QSpinBox()
        retries.setRange(0, 50)
        retries.setValue(3)
        self.fields["gpu_retries"] = retries
        slurm.addRow("Retries if GPU memory is busy", retries)

        retry_wait = QSpinBox()
        retry_wait.setRange(5, 3600)
        retry_wait.setValue(120)
        retry_wait.setSuffix(" s")
        self.fields["gpu_retry_wait"] = retry_wait
        slurm.addRow("Wait between retries", retry_wait)

        self.size_classes = QComboBox()
        self.size_classes.addItem(
            "Off - same resources for every prediction", "off")
        self.size_classes.addItem(
            "Sort by size, smallest first (same resources)", "sort")
        self.size_classes.addItem(
            "Size classes (own resources per size)", "table")
        self.size_classes.setToolTip(
            "Optional. Off: keeps the loaded order. Sort by size: smallest predictions "
            "(tokens, about one per residue) go first, with the resources "
            "above. Size classes: also gives each size range its own CPUs, "
            "memory, walltime, GPU and extra arguments (table, button on "
            "the right); the CPUs, Memory, Walltime and GRES fields above "
            "are then ignored."
        )
        self.edit_size_classes_button = QPushButton("Edit size classes...")
        self.edit_size_classes_button.setToolTip(
            "Define the size classes for your cluster: limit in tokens, "
            "partition, CPUs, memory, walltime, GPU and extra arguments. "
            "Presets are only starting points."
        )
        self.edit_size_classes_button.clicked.connect(
            self.edit_size_classes
        )
        size_row = QHBoxLayout()
        size_row.addWidget(self.size_classes, 1)
        size_row.addWidget(self.edit_size_classes_button)
        slurm.addRow("Group by size", size_row)
        self.size_classes.currentIndexChanged.connect(
            self._size_classes_changed
        )

        quick_submit = QPushButton("Upload + Submit all")
        quick_submit.setToolTip(BUTTON_HELP["Upload + Submit all"])
        self._quick_submit_button = quick_submit

        quick_submit.clicked.connect(
            self.prepare_and_submit
        )

        # Keep the preview and main submission action visible while resource
        # fields scroll. Both reuse the existing execution-controller methods.
        self._preview_submit_button = QPushButton("Preview AF3 command")
        self._preview_submit_button.clicked.connect(self.preview_runner_command)
        self._preview_submit_button.setToolTip(
            "Inspect the first prediction command; this does not activate "
            "the environment or submit a job."
        )
        self._prepare_only_button = QPushButton("Upload only (SFTP)")
        self._prepare_only_button.clicked.connect(self.prepare_and_upload_only)
        self._prepare_only_button.setToolTip(
            "Prepare and verify a new experiment bundle without submitting to Slurm."
        )
        footer = QHBoxLayout()
        footer.addWidget(self._preview_submit_button)
        footer.addWidget(self._prepare_only_button)
        footer.addWidget(quick_submit, 1)
        from ppigfinder.ui.wrapping_toolbar import wrap_toolbar
        submit_page.addWidget(wrap_toolbar(footer))

        execution = group("Advanced submission / staging", submit_layout)

        advanced_help = QLabel(
            "Advanced controls: export, stage, validate "
            "or recover individual experiments."
        )

        advanced_help.setWordWrap(True)
        execution.addRow(advanced_help)

        staging_buttons = buttons(execution, [
            ("Export bundle", self.export_bundle),
            ("Open existing bundle", self.open_bundle),
            ("Upload bundle (no submission)", self.upload_bundle),
        ])

        self._stage_button = staging_buttons[2]
        self._stage_button.setToolTip(
            "Stage an exported bundle and verify its transfer, without submitting."
        )

        buttons(execution, [
            ("Validate Slurm", self.validate_bundle),
            ("Submit to Slurm", self.submit_bundle),
        ])

        monitor = group("Slurm job monitoring", monitor_layout)

        text_field(monitor, "job_id", "Slurm job ID")

        self.history_combo = QComboBox()
        self.history_combo.setToolTip(
            "Submissions made from this computer (kept in "
            "~/.ppigfinder/af3-submissions.json, no passwords). "
            "Select one to bring back its Slurm job IDs."
        )
        monitor.addRow("Previous submissions", self.history_combo)

        buttons(monitor, [
            ("Load selected submission", self.load_selected_submission),
            ("Recover IDs from server", self.recover_group_ids),
            ("Refresh array status", self.refresh_status),
            ("Cancel array", self.cancel_array),
            ("Load failed predictions", self.load_failed_predictions),
            ("Download all parts", self.download_all_parts),
            ("Recover experiment", self.recover_experiment),
        ])

        self.auto_refresh = QCheckBox("Auto-refresh status every")
        self.auto_refresh_minutes = QSpinBox()
        self.auto_refresh_minutes.setRange(1, 240)
        self.auto_refresh_minutes.setValue(5)
        self.auto_refresh_minutes.setSuffix(" min")
        auto_row = QHBoxLayout()
        auto_row.addWidget(self.auto_refresh)
        auto_row.addWidget(self.auto_refresh_minutes)
        auto_row.addStretch(1)
        monitor.addRow(auto_row)
        self._auto_timer = QTimer(self)
        self._auto_timer.timeout.connect(self._auto_refresh_tick)
        self.auto_refresh.toggled.connect(self._toggle_auto_refresh)
        self.auto_refresh_minutes.valueChanged.connect(
            lambda *_: self._toggle_auto_refresh(self.auto_refresh.isChecked())
        )

        results = group("Download / import results", results_layout)
        buttons(results, [
            ("Download results and logs", self.download_results)
        ])

        if self.import_results:
            import_button = buttons(results, [
                ("Import local AF3 results", self.import_results)
            ])[0]
            import_button.setToolTip(
                "Select the downloaded local results directory to import it. "
                "Downloading alone does not automatically import predictions."
            )

        self.status_table = QTableWidget(0, 5)
        self.status_table.setHorizontalHeaderLabels(
            ["Job / task ID", "State", "Exit code", "Elapsed", "Outcome"]
        )
        self.status_table.setEditTriggers(no_edit.NoEditTriggers)
        self.status_table.horizontalHeader().setStretchLastSection(True)
        self.status_table.setMinimumHeight(360)
        self.status_summary = QLabel("No status loaded yet.")

        # Large arrays: show only the tasks you care about.
        self.status_filter = QComboBox()
        for label, key in (
            ("All tasks", "all"),
            ("Waiting and running", "active"),
            ("Running", "running"),
            ("Waiting (pending)", "pending"),
            ("Completed", "completed"),
            ("Not successful", "failed"),
        ):
            self.status_filter.addItem(label, key)
        self.status_filter.setToolTip(
            "Show only some of the tasks in the table. The summary line "
            "above always counts all tasks."
        )
        self.status_filter.currentIndexChanged.connect(self._apply_status_filter)

        self.raw_output = QCheckBox("Show raw Slurm output in the log")
        self.raw_output.setToolTip(
            "Writes the full scheduler answer (JSON) to the log after each "
            "refresh. Off by default: the table already shows it."
        )

        summary_row = QHBoxLayout()
        summary_row.addWidget(self.status_summary, 1)
        summary_row.addWidget(QLabel("Show"))
        summary_row.addWidget(self.status_filter)
        monitor_layout.addLayout(summary_row)
        monitor_layout.addWidget(self.status_table, 3)
        monitor_layout.addWidget(self.raw_output)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(90)
        self.log.setMaximumHeight(150)
        self.log.setMaximumBlockCount(2000)
        self._history_groups = []
        self.refresh_history()

        monitor_layout.addWidget(self.log)
        connect_layout.addStretch()
        results_layout.addStretch()

        # Any execution-configuration change requires a new bundle.
        excluded = {
            "host", "username", "port",
            "subdir", "password", "job_id",
        }

        for key, field in self.fields.items():

            if key in excluded:
                continue

            if isinstance(field, QLineEdit):
                field.textChanged.connect(
                    self.invalidate_bundle
                )

            elif isinstance(field, QSpinBox):
                field.valueChanged.connect(
                    self.invalidate_bundle
                )

        self.backend.currentIndexChanged.connect(
            self.invalidate_bundle
        )

        self.template_mode.currentIndexChanged.connect(
            self.invalidate_bundle
        )

        self.partition.currentTextChanged.connect(
            self.invalidate_bundle
        )

        self.target.currentIndexChanged.connect(
            self.target_changed
        )

        self.auth.currentIndexChanged.connect(
            self.update_target_fields
        )

        self.fields["experiment"].textChanged.connect(
            self.update_experiment_path
        )

        self.fields["custom_command"].textChanged.connect(
            self.update_backend_fields
        )

        self.message_signal.connect(self.report)
        self.update_target_fields()
        self._apply_help_tips()

    # Short, task-oriented help shown when the mouse rests on a field.
    # Examples match the davinci setup validated for ppigfinder.
    HELP_TIPS = {
        "host": "Cluster address, for example davinci.icb.usp.br.",
        "username": "Your login on the cluster.",
        "port": "0 uses your SSH configuration or the standard port 22.",
        "remote_root": "Folder inside your home on the cluster where experiments are stored.",
        "password": "Typed only here; it is never saved or sent to anyone else.",
        "custom_command": (
            "Full AF3 command template. Example for davinci:\n"
            "af3 --json-path {json_path} --job-name {job_name} "
            "--workdir {output_dir} --stage all --executor local\n"
            "Keep --executor local: ppigfinder already submits the Slurm job."
        ),
        "activation": "Optional. Absolute path of a script that loads the AF3 module. Leave empty if 'af3' already works over ssh.",
        "partition": "Slurm partition, written without spaces (example: max50).",
        "memory": "Required. Memory per task (example: 128G).",
        "walltime": "Required. Time limit per task as HH:MM:SS or D-HH:MM:SS (example: 04:00:00).",
        "gres": "Required. GPU request exactly as Slurm expects it (example: shard:10).",
        "cpus": "CPUs per task (example: 8).",
        "jobs_per_task": (
            "How many predictions each Slurm array task runs one after the other. "
            "Raise it for many jobs: 4302 predictions with 10 per task make 431 tasks. "
            "Walltime must cover all predictions in one task."
        ),
        "max_concurrent": "How many array tasks may run at the same time (the %N of --array).",
        "max_array_tasks": (
            "Largest Slurm array to submit at once (the cluster's MaxArraySize, "
            "1001 on davinci). When your jobs need more tasks they are split "
            "into several submissions of at most this many tasks."
        ),
        "gpu_retries": (
            "If a prediction fails because the GPU memory is taken by another "
            "process (RESOURCE_EXHAUSTED or out of memory in its log), wait and "
            "try again this many times. 0 turns it off. Other failures are not "
            "retried. The waiting time counts against the walltime."
        ),
        "gpu_retry_wait": "Seconds to wait before each retry (a few seconds are added at random).",
        "experiment": "Name of this experiment; it becomes a folder on the cluster.",
    }

    def _apply_help_tips(self):

        for key, text in self.HELP_TIPS.items():

            widget = (
                self.partition if key == "partition"
                else self.fields.get(key)
            )

            if widget is not None:
                widget.setToolTip(text)

    def update_experiment_path(self, *_):

        if self.controller is None:
            return

        try:
            path = self.controller.bundle_path(
                self.value("experiment")
            )
        except ValueError:
            path = ""

        self.fields["remote_root"].setText(path)

    def open_standalone_runner(self):

        from ppigfinder.ui.af3_runner_dialog import (
            show_af3_runner_dialog,
        )

        show_af3_runner_dialog(self)

    def update_target_fields(self, *_):

        current = self.target.currentData() == "current"

        for key in ("host", "username", "port"):
            self._set_field_row_visible(
                key, not current
            )

        form = self._connection_form

        if hasattr(form, "setRowVisible"):
            form.setRowVisible(self.auth, not current)
        else:
            label = form.labelForField(self.auth)
            if label is not None:
                label.setVisible(not current)
            self.auth.setVisible(not current)

        self._set_field_row_visible(
            "password",
            not current
            and self.auth.currentData() == "password"
        )

        self._connect_button.setText(
            "Initialize HPC workspace"
            if current else "Connect to Server"
        )

        self._quick_submit_button.setText(
            "Stage + Submit all" if current else "Upload + Submit all"
        )

        self._stage_button.setText(
            "Stage bundle (no submission)"
            if current else "Upload bundle (no submission)"
        )
        self._prepare_only_button.setText(
            "Stage only (no submission)"
            if current else "Upload only (SFTP)"
        )

    def target_changed(self, *_):

        self.update_target_fields()
        self.invalidate_bundle()

        self.fields["remote_root"].clear()
        self.fields["job_id"].clear()
        self.fields["password"].clear()

    def value(self, key):
        return self.fields[key].text().strip()

    @property
    def busy(self):
        return self.worker is not None

    def _set_field_row_visible(self, key, visible):

        field = self.fields[key]
        form = self._field_forms[key]

        if hasattr(form, "setRowVisible"):

            form.setRowVisible(field, visible)

        else:

            label = form.labelForField(field)

            if label is not None:
                label.setVisible(visible)

            field.setVisible(visible)

    def required_data_fields(self):

        import shlex

        if self.backend.currentData() != "custom":
            return {"model_dir", "db_dir"}

        command = self.value("custom_command")

        try:
            tokens = shlex.split(command)
        except ValueError:
            tokens = []

        if len(tokens) == 1:
            # Bare executable uses official AF3 arguments.
            return {"model_dir", "db_dir"}

        return {
            key for key in ("model_dir", "db_dir")
            if "{" + key + "}" in command
        }

    def update_backend_fields(self, *_):

        mode = self.backend.currentData()

        groups = {
            "official": ("python", "script"),
            "custom": ("custom_command",),
            "apptainer": (
                "apptainer_command", "apptainer_image",
            ),
            "container": (
                "container_python", "container_script",
            ),
            "docker": (
                "docker_image", "docker_gpu_request",
            ),
        }

        for group, keys in groups.items():

            enabled = (
                mode == group
                or group == "container"
                and mode in ("docker", "apptainer")
            )

            for key in keys:

                self.fields[key].setEnabled(enabled)

                self._set_field_row_visible(
                    key, enabled
                )

        required = self.required_data_fields()

        for key in ("model_dir", "db_dir"):

            visible = key in required

            self.fields[key].setEnabled(visible)

            self._set_field_row_visible(
                key, visible
            )

        self._custom_help.setVisible(
            mode == "custom"
        )

    def report(self, message):
        self.log.appendPlainText(str(message))

    def report_threadsafe(self, message):
        self.message_signal.emit(str(message))

    def fail(self, message):

        self.operation_status.setText(
            "Error: " + str(message)
        )

        self.report(f"ERROR: {message}")

    def ask(self, title, message):

        yes = (
            QMessageBox.StandardButton.Yes
            if hasattr(QMessageBox, "StandardButton")
            else QMessageBox.Yes
        )

        no = (
            QMessageBox.StandardButton.No
            if hasattr(QMessageBox, "StandardButton")
            else QMessageBox.No
        )

        return QMessageBox.question(
            self, title, message, yes | no, no
        ) == yes

    def launch(self, operation, callback):

        if self.busy:
            return

        self.callback = callback
        self.worker = OperationWorker(operation, self)

        self.operation_status.setText("Working...")

        self.panel.setEnabled(False)

        self.worker.finished.connect(self.finished)

        self.worker.start()

    def finished(self):

        worker = self.worker
        callback = self.callback

        self.worker = None
        self.callback = None

        self.panel.setEnabled(True)

        try:
            if worker.error:
                self.fail(worker.error)
            else:
                self.operation_status.setText(
                    "Operation completed."
                )
                callback(worker.result)
        except Exception as exc:
            self.fail(str(exc))
        finally:
            worker.deleteLater()

    def connect_remote(self):

        if self.transport is not None:
            self.fail("Disconnect the current session first.")
            return

        if self.target.currentData() == "current":

            subdir = self.value("subdir")

            def operation():

                require_slurm()

                workspace = LocalWorkspace(subdir)

                LocalAF3Slurm(workspace).resources()

                return workspace

            self.launch(operation, self.connected)

            return

        try:
            profile = RemoteProfile(
                name="interactive",
                host=self.value("host"),
                username=self.value("username"),
                port=int(self.value("port") or "0"),
                remote_subdir=self.value("subdir"),
            )

            password = None

            if self.auth.currentData() == "password":
                password = self.fields["password"].text()

                if not password:
                    raise ValueError("Enter an SSH password")

            self.fields["password"].clear()

        except Exception as exc:
            self.fail(str(exc))
            return

        transport_type = (
            OpenSSHTransport
            if OpenSSHTransport.is_available()
            else SSHTransport
        )

        def operation():

            transport = transport_type(
                profile, password=password
            )

            try:
                transport.connect()
                return transport
            except Exception:
                transport.close()
                raise

        self.launch(operation, self.connected)

    def connected(self, transport):

        self.transport = transport
        current = isinstance(transport, LocalWorkspace)

        self.controller = (
            LocalAF3Slurm(transport)
            if current
            else RemoteAF3Slurm(transport)
        )

        self.receipt = None

        self.connection_status.setText(
            f"Current HPC: {transport.profile.host}"
            if current
            else f"Connected: {transport.profile.host}"
        )

        self.fields["remote_root"].setText(
            self.controller.bundle_path(
                self.value("experiment")
            )
        )

        for key in (
            "host", "username", "port", "subdir", "password"
        ):
            self.fields[key].setEnabled(False)

        self.auth.setEnabled(False)

        self.target.setEnabled(False)

        self.fields["remote_root"].setReadOnly(True)

        self.report(
            "CURRENT_HPC_READY"
            if current
            else "SSH/SFTP_CONNECTED"
        )

        self.refresh_history(autofill=True)

    def disconnect_remote(self):

        if self.busy:
            return

        if self.transport is not None:
            self.transport.close()

        self.transport = None
        self.controller = None
        self.receipt = None

        self.connection_status.setText("Not connected")
        self.fields["job_id"].clear()

        for key in ("host", "username", "port", "subdir"):
            self.fields[key].setEnabled(True)

        self.auth.setEnabled(True)
        self.target.setEnabled(True)

        self.fields["remote_root"].setReadOnly(False)

        self.fields["password"].setEnabled(
            self.auth.currentData() == "password"
        )

    def require_controller(self):

        if self.controller is None:
            self.fail("Connect to an HPC first.")
            return None

        return self.controller

    def discover_resources(self):

        controller = self.require_controller()

        if controller is None:
            return

        self.launch(
            controller.resources,
            self.resources_received,
        )

    def resources_received(self, rows):

        current = self.partition.currentText()

        self.partition.clear()
        self.partition.addItem("")

        for name in sorted({r.partition for r in rows}):
            self.partition.addItem(name)

        self.partition.setCurrentText(current)

        for row in rows:
            self.report(
                json.dumps(
                    asdict(row), ensure_ascii=False
                )
            )

    def set_jobs(self, jobs):

        payloads = normalize_protein_jobs(jobs)

        self.jobs = payloads
        self.bundle = None
        self.receipt = None

        # Bound the preview so very large interactomes remain responsive.
        # All normalized inputs are retained in self.jobs for submission.
        preview = payloads[:1000]
        self.jobs_table.setRowCount(len(preview))
        for row, payload in enumerate(preview):
            chains = 0
            residues = 0
            for entity in payload["sequences"]:
                protein = entity["protein"]
                ids = protein["id"]
                count = len(ids) if isinstance(ids, list) else 1
                chains += count
                residues += count * len(protein["sequence"])
            size = len(json.dumps(payload, ensure_ascii=False).encode("utf-8")) / 1024
            for column, value in enumerate((
                payload["name"], str(chains), str(residues), f"{size:.1f}", "Loaded"
            )):
                self.jobs_table.setItem(row, column, QTableWidgetItem(value))
        suffix = (
            f" (first {len(preview):,} shown)" if len(preview) < len(payloads) else ""
        )
        self.jobs_label.setText(
            f"{len(payloads):,} native AF3 jobs loaded{suffix}"
        )

        self.report(
            f"NATIVE_AF3_JOBS={len(payloads)}"
        )

    def load_session(self):

        try:
            self.set_jobs(
                deepcopy(self.session_jobs())
            )
        except Exception as exc:
            self.fail(str(exc))

    def load_files(self):

        files, _ = QFileDialog.getOpenFileNames(
            self,
            "Load AF3 JSON files",
            "",
            "JSON files (*.json)",
        )

        if not files:
            return

        try:
            jobs = []

            for file in files:

                data = json.loads(
                    Path(file).read_text(encoding="utf-8")
                )

                jobs.extend(
                    data if isinstance(data, list)
                    else [data]
                )

            self.set_jobs(jobs)

        except Exception as exc:
            self.fail(str(exc))



    def command_preview(self):

        from pathlib import PurePosixPath

        from ppigfinder.integrations.af3.runner import (
            build_hpc_af3_command,
        )

        name = self.value("experiment")

        if self.controller is not None:
            remote = self.controller.bundle_path(name)
        else:
            remote = self.value("remote_root")

        example = not remote or not self.jobs

        root = PurePosixPath(
            remote or "/path/to/experiment"
        )

        job_name = (
            self.jobs[0]["name"]
            if self.jobs
            else "protein_A_B"
        )

        argv = build_hpc_af3_command(
            self.runner_config(),
            str(root / "inputs/job_000001.json"),
            str(root / "results/job_000001"),
            job_name=job_name,
        )

        return argv, example

    def preview_runner_command(self):

        import shlex

        try:
            argv, example = self.command_preview()

            heading = (
                "Illustrative command preview"
                if example
                else "First prediction command preview"
            )

            message = heading + "\n\n" + shlex.join(argv)

            self.report(message)

            QMessageBox.information(
                self,
                "AF3 command preview",
                message,
            )

        except Exception as exc:
            self.fail(str(exc))

    def runner_config(self):

        return AF3RunnerConfig(
            mode=self.backend.currentData(),
            python=self.value("python"),
            script=self.value("script"),
            model_dir=(
                self.value("model_dir")
                if "model_dir" in self.required_data_fields()
                else ""
            ),
            db_dir=(
                self.value("db_dir")
                if "db_dir" in self.required_data_fields()
                else ""
            ),
            apptainer_command=(
                self.value("apptainer_command")
                or "apptainer"
            ),
            apptainer_image=self.value("apptainer_image"),
            container_python=(
                self.value("container_python")
                or "python"
            ),
            container_script=self.value("container_script"),
            docker_image=self.value("docker_image"),
            docker_gpu_request=self.value("docker_gpu_request"),
            custom_command=self.value("custom_command"),
        )

    def resource_config(self):

        return AF3SlurmConfig(
            cpus=self.fields["cpus"].value(),
            memory=self.value("memory"),
            walltime=self.value("walltime"),
            gres=self.value("gres"),
            partition=self.partition.currentText().strip(),
            account=self.value("account"),
            qos=self.value("qos"),
            jobs_per_task=self.fields["jobs_per_task"].value(),
            max_concurrent=self.fields["max_concurrent"].value(),
            activation_script=self.value("activation"),
            gpu_retries=self.fields["gpu_retries"].value(),
            gpu_retry_wait=self.fields["gpu_retry_wait"].value(),
        )

    def prepare_and_submit(self):
        self._prepare_and_stage(submit_after=True)

    def prepare_and_upload_only(self):
        """Prepare and stage a verified bundle; never call controller.submit."""
        self._prepare_and_stage(submit_after=False)

    def _prepare_and_stage(self, *, submit_after):

        import shlex
        import tempfile

        if self.busy:
            return

        controller = self.require_controller()

        if controller is None:
            return

        if self.bundle is not None or self.receipt is not None:

            self.fail(
                "An experiment is already prepared. "
                "Use the advanced controls to continue it, "
                "or change the experiment name for a new run."
            )

            return

        try:

            if not self.jobs:
                raise ValueError(
                    "Load prediction jobs first."
                )

            name = self.value("experiment")

            remote_root = controller.bundle_path(name)

            runner = self.runner_config()
            resources = self.resource_config()

            argv, _ = self.command_preview()

            jobs = deepcopy(self.jobs)

            # Remember the order of the list as loaded: sorting by size must
            # not change the order of the results table later.
            try:
                order_file = af3_job_order.save_order(jobs, name)
            except Exception as exc:
                order_file = ""
                self.report(f"JOB_ORDER_NOT_SAVED: {exc}")

            self._order_files[remote_root] = order_file

            n_seeds = self.fields["seeds"].value()

            seeds = (
                list(range(1, n_seeds + 1))
                if n_seeds > 1 else None
            )

            templates = (
                False
                if self.template_mode.currentData() == "disable"
                else None
            )

            max_tasks = self.fields["max_array_tasks"].value()
            parts = split_jobs(
                jobs, resources.jobs_per_task, max_tasks
            )

            plans = None

            if self.size_classes.currentData() == "sort":
                plans = plan_sorted(jobs, resources, runner, max_tasks)
                parts = plans

                if len(plans) == 1:
                    # One submission: keep the normal single-run path, just
                    # with the predictions already sorted.
                    jobs = plans[0].jobs
                    parts = [jobs]
                    plans = None

            elif self.size_classes.currentData() == "table":
                classes = self._size_classes()

                if any(c.extra_args for c in classes) \
                        and runner.mode != "custom":
                    raise ValueError(
                        "Extra command arguments in the size classes are "
                        "appended to the Custom command: choose the Custom "
                        "command backend or clear that column."
                    )

                plans = plan_by_size(
                    jobs, classes, resources, runner, max_tasks
                )
                parts = plans

            if plans is not None or len(parts) > 1:
                # One Slurm array cannot hold this many tasks: send several
                # independent submissions, one after another.
                total_tasks = (
                    sum(
                        task_count(len(p.jobs), resources.jobs_per_task)
                        for p in plans
                    )
                    if plans is not None
                    else task_count(len(jobs), resources.jobs_per_task)
                )

                if not self.ask(
                    "Confirm split AF3 submission" if submit_after
                    else "Confirm split AF3 transfer only",
                    f"Predictions: {len(jobs)}\n"
                    f"Array tasks needed: {total_tasks} "
                    f"(limit per submission: {max_tasks})\n"
                    f"Split into {len(parts)} submissions named "
                    f"{part_name(name, 1, len(parts))} ... "
                    f"{part_name(name, len(parts), len(parts))}\n"
                    f"Partition: {resources.partition or 'default'}\n"
                    + (
                        (
                            "Sorted by size, smallest first ("
                            + size_summary(jobs) + "), same resources:\n"
                            + describe_plans(plans) + "\n"
                            if self.size_classes.currentData() == "sort"
                            else "Grouped by size, smallest first:\n"
                            + describe_plans(plans) + "\n"
                        )
                        if plans is not None
                        else
                        f"CPUs: {resources.cpus}  Memory: {resources.memory}  "
                        f"Walltime: {resources.walltime}  GRES: {resources.gres}\n"
                    )
                    + f"Predictions per task: {resources.jobs_per_task}  "
                    f"Maximum concurrent tasks: {resources.max_concurrent}\n\n"
                    + ("Prepare, verify and submit all parts?" if submit_after
                       else "Prepare and verify all parts? No Slurm job will be submitted."),
                ):
                    return

                def finished_parts(records):

                    ids = [r["job_id"] for r in records if r["job_id"]]

                    if ids:
                        self.fields["job_id"].setText(",".join(ids))
                        self.report("SLURM_JOB_IDS=" + ",".join(ids))
                        self.operation_status.setText(
                            f"Submitted {len(ids)} Slurm arrays. "
                            "See the Monitor tab."
                        )
                    else:
                        self.operation_status.setText(
                            f"{len(records)} parts uploaded and verified; "
                            "no job submitted."
                        )

                self.launch(
                    lambda: submit_in_parts(
                        controller,
                        parts,
                        name,
                        runner,
                        resources,
                        seeds=seeds,
                        use_templates=templates,
                        submit=submit_after,
                        report=self.report_threadsafe,
                        on_record=lambda r: self._remember(
                            dict(r, order_file=order_file)
                        ),
                    ),
                    finished_parts,
                )

                return

            if not self.ask(
                "Confirm AF3 submission" if submit_after else "Confirm AF3 transfer only",
                f"Predictions: {len(jobs)}\n"
                f"HPC directory: {remote_root}\n"
                f"Partition: {resources.partition or 'default'}\n"
                f"CPUs: {resources.cpus}\n"
                f"Memory: {resources.memory}\n"
                f"Walltime: {resources.walltime}\n"
                f"GRES: {resources.gres}\n\n"
                f"First AF3 command:\n{shlex.join(argv)}\n\n"
                + ("Prepare, verify and submit these jobs?" if submit_after
                   else "Prepare and verify transfer only? No Slurm job will be submitted."),
            ):
                return

            self.fields["remote_root"].setText(
                remote_root
            )

            def prepare():

                parent = (
                    Path.home()
                    / ".ppigfinder"
                    / "af3-bundles"
                )

                parent.mkdir(
                    parents=True,
                    exist_ok=True,
                    mode=0o700,
                )

                directory = Path(
                    tempfile.mkdtemp(
                        prefix="experiment-",
                        dir=parent,
                    )
                )

                return write_af3_slurm_bundle(
                    jobs,
                    directory / name,
                    remote_root,
                    runner,
                    resources,
                    seeds=seeds,
                    use_templates=templates,
                )

            def prepared(bundle):

                self.bundle_created(bundle)

                self.launch(
                    lambda: controller.upload_bundle(
                        bundle.root, name
                    ),
                    staged,
                )

            def staged(receipt):

                self.bundle_uploaded(receipt)

                if not submit_after:
                    self.operation_status.setText(
                        "Bundle verified; no job submitted. "
                        "Use Submit to Slurm in Advanced submission when ready."
                    )
                    return

                # submit() validates the bundle, checks Slurm
                # and acquires the existing submission lock.

                self.launch(
                    lambda: controller.submit(
                        receipt,
                        confirm=True,
                    ),
                    self.submitted,
                )

            self.launch(prepare, prepared)

        except Exception as exc:
            self.fail(str(exc))

    def export_bundle(self):

        try:
            if not self.jobs:
                raise ValueError("Load prediction jobs first")

            name = self.value("experiment")

            from ppigfinder.integrations.remote.profiles import (
                safe_relative_path,
            )

            safe_relative_path(name)

            if "/" in name:
                raise ValueError("Use one experiment name")

            runner = self.runner_config()
            resources = self.resource_config()

            remote_root = (
                self.controller.bundle_path(name)
                if self.controller is not None
                else self.value("remote_root")
            )

            if posixpath.basename(remote_root) != name:
                raise ValueError(
                    "Remote path must end with the experiment name"
                )

            self.fields["remote_root"].setText(remote_root)

            destination = QFileDialog.getExistingDirectory(
                self, "Select local parent directory"
            )

            if not destination:
                return

            target = Path(destination) / name

            jobs = deepcopy(self.jobs)

            n_seeds = self.fields["seeds"].value()

            seeds = (
                list(range(1, n_seeds + 1))
                if n_seeds > 1 else None
            )

            templates = (
                False
                if self.template_mode.currentData() == "disable"
                else None
            )

            self.launch(
                lambda: write_af3_slurm_bundle(
                    jobs, target, remote_root,
                    runner, resources,
                    seeds=seeds,
                    use_templates=templates,
                ),
                self.bundle_created,
            )

        except Exception as exc:
            self.fail(str(exc))

    def bundle_created(self, bundle):

        self.fields["job_id"].clear()

        self.bundle = bundle
        self.receipt = None

        self.report(f"BUNDLE={bundle.root}")
        self.report(f"JOBS={bundle.job_count}")
        self.report(f"ARRAY_TASKS={bundle.task_count}")

    def upload_bundle(self):

        controller = self.require_controller()

        if controller is None:
            return

        if self.bundle is None:
            self.fail("Export a bundle first.")
            return

        bundle = self.bundle

        name = posixpath.basename(
            bundle.remote_root
        )

        if not self.ask(
            "Upload AF3 bundle",
            f"Transfer {bundle.job_count} jobs to "
            f"{bundle.remote_root}?",
        ):
            return

        self.launch(
            lambda: controller.upload_bundle(
                bundle.root, name
            ),
            self.bundle_uploaded,
        )

    def bundle_uploaded(self, receipt):

        self.receipt = receipt

        self._remember_receipt(receipt)

        self.report(
            f"UPLOAD_VERIFIED={receipt.remote_root}"
        )

    def validate_bundle(self):

        controller = self.require_controller()
        receipt = self.receipt

        if controller is None:
            return

        if receipt is None:
            self.fail("Upload the bundle first.")
            return

        self.launch(
            lambda: controller.validate(receipt),
            lambda result: self.report(
                f"SLURM_VALIDATION=PASS\n{result}"
            ),
        )

    def submit_bundle(self):

        controller = self.require_controller()
        receipt = self.receipt

        if controller is None:
            return

        if receipt is None:
            self.fail("Upload the bundle first.")
            return

        if not self.ask(
            "Confirm Slurm submission",
            f"Submit {receipt.job_count} predictions "
            f"as {receipt.task_count} Slurm tasks?",
        ):
            return

        self.launch(
            lambda: controller.submit(
                receipt, confirm=True
            ),
            self.submitted,
        )

    def submitted(self, job_id):

        self.fields["job_id"].setText(job_id)

        if self.receipt is not None:
            self._remember_receipt(self.receipt, job_id)

        self.report(f"SLURM_JOB_ID={job_id}")

        self.operation_status.setText(
            f"Submitted to Slurm: job {job_id}"
        )

    def refresh_status(self):

        controller = self.require_controller()

        if controller is None:
            return

        try:
            job_ids = parse_job_ids(self.value("job_id"))
        except ValueError as exc:
            self.fail(str(exc))
            return

        self.launch(
            lambda: merge_status(
                [controller.array_status(item) for item in job_ids]
            ),
            self.show_status,
        )

    def load_failed_predictions(self):
        """Put the predictions of failed tasks back in the Submit jobs list.

        Uses the last status shown and the local bundles; it contacts
        nothing. The failed predictions go in a new experiment, so the
        output folders of the failed attempt do not block them.
        """

        rows = getattr(self, "_last_status_rows", None)

        if not rows:
            self.fail("Click Refresh array status first.")
            return

        try:
            ids = parse_job_ids(self.value("job_id"))
        except ValueError as exc:
            self.fail(str(exc))
            return

        host, user = self._identity()
        records = {
            str(item.get("job_id")): item
            for item in history.load_records(
                host=host or None, user=user or None
            )
        }

        payloads = []
        missing = []
        tasks_total = 0

        for job_id in ids:
            tasks = af3_retry.failed_tasks(rows, job_id)
            tasks_total += len(tasks)

            if not tasks:
                continue

            bundle = (records.get(str(job_id)) or {}).get("local_bundle", "")

            try:
                payloads.extend(af3_retry.load_failed_jobs(bundle, tasks))
            except (OSError, ValueError, KeyError, TypeError):
                missing.append(str(job_id))

        if missing:
            self.report(
                "FAILED_PREDICTIONS_NOT_LOADED_FOR=" + ",".join(missing)
                + " (local bundle not found on this computer)"
            )

        if not payloads:
            self.fail(
                "No failed predictions to load."
                if not missing else
                "The local bundle of the failed tasks was not found on "
                "this computer, so their predictions cannot be loaded."
            )
            return

        self.set_jobs(payloads)
        self.workflow_tabs.setCurrentIndex(1)
        self.report(
            f"FAILED_PREDICTIONS_LOADED={len(payloads)} from "
            f"{tasks_total} failed task(s). Check the resources (and Group "
            "by size) and submit as a new experiment."
        )

    _STATE_COLORS = {
        "pending": "#a15c00",
        "running": "#0b57d0",
        "completed": "#1b5e20",
        "failed": "#b3261e",
    }

    @staticmethod
    def _state_kind(row):
        state = row.get("state", "")

        if state == "PENDING":
            return "pending"

        if row.get("outcome") == "In progress":
            return "running"

        if row.get("outcome") == "Success":
            return "completed"

        return "failed"

    def _apply_status_filter(self, *_):
        """Hide the table rows that the "Show" menu leaves out."""

        wanted = self.status_filter.currentData()
        rows = getattr(self, "_last_status_rows", None) or []

        for index, row in enumerate(rows):
            kind = self._state_kind(row)
            visible = (
                wanted in (None, "all")
                or wanted == kind
                or (wanted == "active" and kind in ("pending", "running"))
            )
            self.status_table.setRowHidden(index, not visible)

    def show_status(self, result):

        rows = status_rows(result)
        self._last_status_rows = rows
        self.status_table.setRowCount(len(rows))

        for index, row in enumerate(rows):
            color = self._STATE_COLORS.get(self._state_kind(row))

            for column, key in enumerate(
                ("job_id", "state", "exit_code", "elapsed", "outcome")
            ):
                item = QTableWidgetItem(row[key])

                if color and key in ("state", "outcome"):
                    item.setForeground(QBrush(QColor(color)))

                self.status_table.setItem(index, column, item)

        self.status_table.resizeColumnsToContents()
        self.status_summary.setText(summary_text(rows))
        self._apply_status_filter()

        if self.raw_output.isChecked():
            self.report(json.dumps(result, indent=2))
        else:
            self.report("STATUS_REFRESHED: " + summary_text(rows))

    # ── History of submissions (survives closing the program) ──────

    def _identity(self):

        profile = getattr(self.transport, "profile", None)

        return (
            getattr(profile, "host", "") or "",
            getattr(profile, "username", "") or "",
        )

    def _size_classes(self):

        classes = load_custom_classes()

        if not classes:
            raise ValueError(
                "Define the size classes first: click Edit size classes... "
                f"(saved in {custom_classes_path()})"
            )

        return classes

    def edit_size_classes(self):

        from ppigfinder.ui.af3_size_classes_dialog import SizeClassesDialog

        from ppigfinder.integrations.remote.af3_slurm_classes import SizeClass

        try:
            defaults = SizeClass(
                "", None, self.fields["cpus"].value(),
                self.value("memory") or "128G",
                self.value("walltime") or "12:00:00",
                self.value("gres") or "gpu:1",
                "", self.partition.currentText().strip(),
            )
        except Exception:
            defaults = None

        dialog = SizeClassesDialog(
            self, jobs=list(getattr(self, "jobs", []) or []),
            defaults=defaults,
        )
        accepted = (
            dialog.exec() if hasattr(dialog, "exec") else dialog.exec_()
        )

        return bool(accepted)

    def _size_classes_changed(self, *_):

        if self.size_classes.currentData() != "table":
            return

        try:
            if load_custom_classes():
                return
        except ValueError:
            pass

        # First use: let the user define the classes right away.
        if not self.edit_size_classes():
            self.size_classes.setCurrentIndex(0)

    def _remember(self, record):

        host, user = self._identity()

        if not host:
            return

        if record.get("group"):
            self._project_groups.add(record["group"])

        entry = dict(record)
        entry["host"] = host
        entry["user"] = user

        history.add_record(entry)

    def _remember_safely(self, record):

        try:
            self._remember(record)
        except Exception as exc:
            self.report(f"HISTORY_NOT_SAVED: {exc}")

    def _remember_receipt(self, receipt, job_id=None):

        try:
            remote = receipt.remote_root
            name = posixpath.basename(remote)
            bundle = self.bundle

            self._remember({
                "group": name,
                "experiment": name,
                "part": 1,
                "parts": 1,
                "jobs": getattr(receipt, "job_count", 0),
                "tasks": getattr(receipt, "task_count", 0),
                "remote_root": remote,
                "job_id": job_id or "",
                "local_bundle": (
                    str(bundle.root) if bundle is not None else ""
                ),
                "order_file": self._order_files.get(remote, ""),
            })

            self.refresh_history()

        except Exception as exc:
            self.report(f"HISTORY_NOT_SAVED: {exc}")

    def refresh_history(self, autofill=False, select=None):

        host, user = self._identity()

        self._history_groups = history.group_submissions(
            history.load_records(host=host or None, user=user or None)
        )

        self.history_combo.clear()

        for item in self._history_groups:
            self.history_combo.addItem(item["label"])

        if select:
            for index, item in enumerate(self._history_groups):
                if item["group"] == select:
                    self.history_combo.setCurrentIndex(index)

        if autofill and self._history_groups and not self.value("job_id"):
            ids = self._history_groups[0]["job_ids"]

            if ids:
                self.fields["job_id"].setText(",".join(ids))
                self.report(
                    "LOADED_LAST_SUBMISSION="
                    + self._history_groups[0]["group"]
                    + " SLURM_JOB_IDS=" + ",".join(ids)
                )

    def _selected_group(self):

        index = self.history_combo.currentIndex()

        if index < 0 or index >= len(self._history_groups):
            self.fail("No previous submission selected.")
            return None

        return self._history_groups[index]

    def load_selected_submission(self):

        item = self._selected_group()

        if item is None:
            return

        if not item["job_ids"]:
            self.fail(
                "No Slurm job IDs recorded for this submission "
                "(upload only?). Try Recover IDs from server."
            )
            return

        self._project_groups.add(item["group"])
        self.fields["job_id"].setText(",".join(item["job_ids"]))
        self.report(
            f"SLURM_JOB_IDS={','.join(item['job_ids'])}"
        )

    def recover_group_ids(self):

        controller = self.require_controller()

        if controller is None:
            return

        item = self._selected_group()

        if item is None:
            return

        records = list(item["records"])
        group = item["group"]

        def operation():

            found = []

            for number, record in enumerate(records, start=1):

                local = record.get("local_bundle") or ""
                outcome = dict(record)

                self.report_threadsafe(
                    f"RECOVER {number}/{len(records)}: "
                    f"{record.get('experiment')}"
                )

                if not local or not Path(local).is_dir():
                    outcome["error"] = "local bundle folder not found"
                else:
                    try:
                        _, job_id, _ = controller.recover_bundle(local)
                        if job_id:
                            outcome["job_id"] = job_id
                    except Exception as exc:
                        outcome["error"] = str(exc)

                found.append(outcome)

            return found

        def done(found):

            for record in found:
                if record.get("job_id") and not record.get("error"):
                    self._remember_safely({
                        "remote_root": record.get("remote_root", ""),
                        "job_id": record["job_id"],
                    })

            ids = [
                str(r["job_id"]) for r in found
                if r.get("job_id") and not r.get("error")
            ]

            for record in found:
                if record.get("error"):
                    self.report(
                        f"RECOVER_FAILED {record.get('experiment')}: "
                        f"{record['error']}"
                    )

            if ids:
                self.fields["job_id"].setText(",".join(ids))
                self.report("SLURM_JOB_IDS=" + ",".join(ids))

            self.refresh_history(select=group)

        self.launch(operation, done)

    def _order_file_for(self, remote_root):

        known = self._order_files.get(remote_root)

        if known:
            return known

        for item in history.load_records():
            if item.get("remote_root") == remote_root \
                    and item.get("order_file"):
                return item["order_file"]

        return ""

    def _download_and_order(self, controller, receipt, target):

        result = controller.download_results(receipt, target)

        try:
            if af3_job_order.copy_order(
                self._order_file_for(receipt.remote_root), target
            ):
                self.report_threadsafe(
                    "JOB_ORDER saved with the results: the AF3 table "
                    "will follow the order of your list"
                )
        except Exception as exc:
            self.report_threadsafe(f"JOB_ORDER_NOT_COPIED: {exc}")

        return result

    def download_all_parts(self):

        controller = self.require_controller()

        if controller is None:
            return

        item = self._selected_group()

        if item is None:
            return

        directory = QFileDialog.getExistingDirectory(
            self, "Select local download parent directory"
        )

        if not directory:
            return

        records = list(item["records"])

        if not self.ask(
            "Download all parts",
            f"Download the currently available results and logs of "
            f"{len(records)} submission(s) into separate folders under "
            f"{directory}? Running jobs may produce more files later.",
        ):
            return

        stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

        def operation():

            outcomes = []

            for number, record in enumerate(records, start=1):

                name = record.get("experiment", f"part{number}")
                local = record.get("local_bundle") or ""
                target = Path(directory) / f"{name}_results_{stamp}"

                self.report_threadsafe(
                    f"DOWNLOAD {number}/{len(records)}: {name}"
                )

                try:
                    if not local or not Path(local).is_dir():
                        raise FileNotFoundError(
                            "local bundle folder not found: " + (local or "?")
                        )

                    receipt, _, _ = controller.recover_bundle(local)
                    self._download_and_order(controller, receipt, target)
                    outcomes.append((name, str(target), ""))

                except Exception as exc:
                    outcomes.append((name, str(target), str(exc)))

            return outcomes

        def done(outcomes):

            good = [o for o in outcomes if not o[2]]

            for name, target, error in outcomes:
                self.report(
                    f"DOWNLOADED {name} -> {target}" if not error
                    else f"DOWNLOAD_FAILED {name}: {error}"
                )

            self.operation_status.setText(
                f"Downloaded {len(good)} of {len(outcomes)} parts "
                f"into {directory}. Use Import local AF3 results "
                "(Results tab) for each folder."
            )

        self.launch(operation, done)

    def _toggle_auto_refresh(self, enabled):

        if enabled:
            self._auto_timer.start(
                self.auto_refresh_minutes.value() * 60000
            )
        else:
            self._auto_timer.stop()

    def _auto_refresh_tick(self):

        if self.busy or self.controller is None:
            return

        try:
            if not parse_job_ids(self.value("job_id")):
                return
        except ValueError:
            return

        self.refresh_status()

    def cancel_array(self):

        controller = self.require_controller()

        if controller is None:
            return

        try:
            job_ids = parse_job_ids(self.value("job_id"))
        except ValueError as exc:
            self.fail(str(exc))
            return

        listing = ", ".join(job_ids)

        if not self.ask(
            "Cancel Slurm array",
            f"Cancel Slurm job {listing}?",
        ):
            return

        def cancel_all():
            for item in job_ids:
                controller.cancel(item, confirm=True)
            return listing

        self.launch(
            cancel_all,
            lambda ids: self.report(
                f"CANCEL_REQUESTED={ids}"
            ),
        )

    def _connection_project_state(self):

        return {
            "host": self.value("host"),
            "user": self.value("username"),
            "port": int(self.value("port") or "0"),
            "remote_subdir": self.value("subdir"),
        }

    def _restore_connection_project_state(self, state):

        if self.transport is not None:
            self.report(
                "Disconnect before restoring another HPC connection."
            )
            return

        for key, target in (
            ("host", "host"),
            ("user", "username"),
            ("port", "port"),
            ("remote_subdir", "subdir"),
        ):
            if key in state:
                self.fields[target].setText(
                    str(state[key])
                )

        # Never restore saved passwords or legacy commands.


    def invalidate_bundle(self, *_):

        had_bundle = (
            self.bundle is not None
            or self.receipt is not None
        )

        self.bundle = None
        self.receipt = None

        if had_bundle:
            self.report(
                "Configuration changed. Export a new bundle "
                "or reopen a previously exported experiment."
            )

    def open_bundle(self):

        if self.busy:
            return

        directory = QFileDialog.getExistingDirectory(
            self, "Open existing AF3 bundle"
        )

        if not directory:
            return

        from ppigfinder.integrations.remote.af3_slurm_remote import (
            _read_bundle,
        )

        from ppigfinder.structure_prediction.af3_slurm_bundle import (
            AF3SlurmBundle,
        )

        try:
            root = Path(directory).absolute()

            manifest, _ = _read_bundle(root)

            remote = manifest["remote_root"]
            name = posixpath.basename(remote)

            if self.controller is not None:

                if self.controller.bundle_path(name) != remote:
                    raise ValueError(
                        "Bundle belongs to a different remote workspace"
                    )

            if not self.ask(
                "Open existing AF3 bundle",
                f"Open {manifest['job_count']} saved predictions "
                f"targeting {remote}? The saved bundle configuration "
                "will be used, not the current form values.",
            ):
                return

            self.fields["experiment"].setText(name)
            self.fields["remote_root"].setText(remote)
            self.fields["job_id"].clear()

            self.bundle = AF3SlurmBundle(
                root=root,
                remote_root=remote,
                job_count=manifest["job_count"],
                task_count=manifest["task_count"],
            )

            self.receipt = None

            self.report(f"EXISTING_BUNDLE={root}")

        except Exception as exc:
            self.fail(str(exc))

    def recover_experiment(self):

        controller = self.require_controller()

        if controller is None:
            return

        if self.bundle is None:
            self.fail("Open an existing bundle first.")
            return

        bundle = self.bundle

        self.launch(
            lambda: controller.recover_bundle(bundle.root),
            self.experiment_recovered,
        )

    def experiment_recovered(self, result):

        receipt, job_id, attempted = result

        self.receipt = receipt
        self.fields["job_id"].setText(job_id or "")

        self._remember_receipt(receipt, job_id)

        self.report(
            f"RECOVERED_EXPERIMENT={receipt.remote_root}"
        )

        if job_id:
            self.report(f"SLURM_JOB_ID={job_id}")

        elif attempted:
            self.report(
                "Previous submission attempt found, "
                "but the job ID was not recorded. "
                "Check the Slurm queue before retrying."
            )

        else:
            self.report("EXPERIMENT_UPLOADED_NOT_SUBMITTED")

    def download_results(self):

        controller = self.require_controller()
        receipt = self.receipt

        if controller is None:
            return

        if receipt is None:
            self.fail("Upload or recover an experiment first.")
            return

        directory = QFileDialog.getExistingDirectory(
            self, "Select local download parent directory"
        )

        if not directory:
            return

        name = posixpath.basename(receipt.remote_root)

        stamp = datetime.now(timezone.utc).strftime(
            "%Y%m%d_%H%M%S"
        )

        target = Path(directory) / (
            f"{name}_results_{stamp}"
        )

        if not self.ask(
            "Download experiment results",
            "Download the currently available results and logs? "
            "Running jobs may produce additional files later.",
        ):
            return

        self.launch(
            lambda: self._download_and_order(
                controller, receipt, target
            ),
            lambda result: self.report(
                json.dumps(result, indent=2)
            ),
        )


    _EXECUTION_TEXT_FIELDS = (
        "python",
        "script",
        "model_dir",
        "db_dir",
        "activation",
        "apptainer_command",
        "apptainer_image",
        "container_python",
        "container_script",
        "docker_image",
        "docker_gpu_request",
        "custom_command",
        "account",
        "qos",
        "memory",
        "walltime",
        "gres",
    )

    _EXECUTION_INTEGER_FIELDS = (
        "cpus",
        "jobs_per_task",
        "max_concurrent",
        "seeds",
        "gpu_retries",
        "gpu_retry_wait",
    )

    def project_state(self):

        state = self._connection_project_state()

        execution = {
            "schema_version": 1,
            "backend": self.backend.currentData(),
            "partition": self.partition.currentText(),
            "template_mode": self.template_mode.currentText(),
            "fields": {},
        }

        for key in self._EXECUTION_TEXT_FIELDS:

            field = self.fields.get(key)

            if isinstance(field, QLineEdit):
                execution["fields"][key] = field.text()

        for key in self._EXECUTION_INTEGER_FIELDS:

            field = self.fields.get(key)

            if isinstance(field, QSpinBox):
                execution["fields"][key] = field.value()

        state["execution_target"] = self.target.currentData()
        state["af3_execution"] = execution

        try:
            submissions = self._submissions_project_state()
        except Exception as exc:
            submissions = {}
            self.report(f"SUBMISSIONS_NOT_SAVED_IN_PROJECT: {exc}")

        if submissions:
            state["af3_submissions"] = submissions

        return state

    def _submissions_project_state(self):
        """Submission metadata that travels with the project file.

        Only job IDs, folders on the cluster and the original order of the
        list: no passwords and nothing that acts on the cluster.
        """

        groups = set(self._project_groups)
        host, user = self._identity()
        records = []
        orders = {}

        for item in history.load_records(
            host=host or None, user=user or None
        ):
            if item.get("group") not in groups:
                continue

            item = dict(item)
            order_file = item.pop("order_file", "")

            if order_file and item["group"] not in orders:
                try:
                    orders[item["group"]] = json.loads(
                        Path(order_file).read_text(encoding="utf-8")
                    )["order"]
                except (OSError, ValueError, KeyError, TypeError):
                    pass

            records.append(item)

        job_ids = self.value("job_id")

        if not records and not job_ids:
            return {}

        return {
            "schema_version": 1,
            "records": records,
            "orders": orders,
            "job_ids": job_ids,
        }

    def _restore_submissions(self, saved):
        """Put the submissions of a project back in the local history.

        Passive: it only fills the Monitor list and the job ID text. It
        never connects, submits, cancels or downloads anything.
        """

        if not isinstance(saved, dict) or saved.get("schema_version") != 1:
            return 0

        orders = saved.get("orders", {})
        count = 0

        for item in saved.get("records", []):
            if not isinstance(item, dict) or not item.get("remote_root"):
                continue

            item = dict(item)
            names = orders.get(item.get("group"))

            if isinstance(names, list) and names:
                try:
                    item["order_file"] = af3_job_order.save_order(
                        [{"name": n} for n in names],
                        item.get("group", "experiment"),
                    )
                except OSError:
                    pass

            history.add_record(item)
            self._project_groups.add(item.get("group", ""))
            count += 1

        ids = saved.get("job_ids", "")

        if isinstance(ids, str) and ids.strip():
            self.fields["job_id"].setText(ids.strip())

        self.refresh_history()

        if count:
            self.report(
                f"PROJECT_SUBMISSIONS_RESTORED={count} (history only; "
                "connect and use Refresh array status to see the state)"
            )

        return count

    def restore_project_state(self, state):

        if self.transport is not None or self.busy:
            self.report(
                "Disconnect and finish active operations "
                "before restoring another project."
            )

            try:
                self._restore_submissions(
                    state.get("af3_submissions")
                    if isinstance(state, dict) else None
                )
            except Exception as exc:
                self.report(f"SUBMISSIONS_NOT_RESTORED: {exc}")

            return

        if not isinstance(state, dict):
            raise ValueError("Invalid HPC project configuration")

        target_index = self.target.findData(
            state.get("execution_target", "remote")
        )

        self.target.setCurrentIndex(
            target_index if target_index >= 0 else 0
        )

        self._restore_connection_project_state(state)

        execution = state.get("af3_execution", {})

        if not isinstance(execution, dict):
            raise ValueError("Invalid AF3 execution configuration")

        version = execution.get("schema_version", 1)

        if version != 1:
            raise ValueError(
                "Unsupported AF3 execution configuration version"
            )

        values = execution.get("fields", {})

        if not isinstance(values, dict):
            raise ValueError("Invalid AF3 configuration fields")

        mode = execution.get("backend", "official")

        index = self.backend.findData(mode)

        if index < 0:
            index = self.backend.findData("official")

        self.backend.setCurrentIndex(index)

        for key in self._EXECUTION_TEXT_FIELDS:

            field = self.fields.get(key)
            value = values.get(key, "")

            if not isinstance(value, str):
                continue

            if isinstance(field, QLineEdit):
                field.setText(value)

        for key in self._EXECUTION_INTEGER_FIELDS:

            field = self.fields.get(key)
            value = values.get(key, 1)

            if not isinstance(field, QSpinBox):
                continue

            if type(value) is not int:
                continue

            if field.minimum() <= value <= field.maximum():
                field.setValue(value)

        partition = execution.get("partition", "")

        if isinstance(partition, str):
            self.partition.setCurrentText(partition)

        template_mode = execution.get("template_mode", "")

        index = self.template_mode.findText(template_mode)

        self.template_mode.setCurrentIndex(
            index if index >= 0 else 0
        )

        # A restored configuration does not establish a connection,
        # authorize submission or recover a remote job automatically.

        self.invalidate_bundle()

        self.fields["job_id"].clear()

        self.update_backend_fields()

        try:
            self._restore_submissions(state.get("af3_submissions"))
        except Exception as exc:
            self.report(f"SUBMISSIONS_NOT_RESTORED: {exc}")
