# Changelog

## Unreleased

- Monitor tab: the status table is taller and colored by state (waiting amber, running blue, completed green, not successful red), a "Show" menu filters it (all, waiting and running, running, waiting, completed, not successful) for large arrays, and the raw Slurm JSON is no longer written to the log after every refresh; tick "Show raw Slurm output in the log" to get it back. The log is shorter and the table takes the room.
- Monitor: pending array tasks were counted twice (Slurm reports them as a range from squeue and one by one from sacct), so a 20-task array showed "38 tasks". Each task is now counted once.
- AF3 server panel, failed predictions: Monitor has a new "Load failed predictions" button that puts the predictions of failed Slurm tasks (from the last Refresh array status and the local bundle) back in Submit jobs, so they can be sent as a new experiment with other resources.
- AF3 server panel, GPU memory busy: new optional "Retries if GPU memory is busy" (default 3, 0 = off) and "Wait between retries" (default 120 s). When a prediction fails with RESOURCE_EXHAUSTED / out of memory in its log, the task waits, clears the partial output and tries again; other failures are not retried. Not yet validated on a real cluster.

- Fixed an intermittent abort ("wrapped C/C++ object of type WrappingToolbar has been deleted"): a late event reaching an already deleted toolbar now returns quietly instead of crashing the program.
- Minimal example (docs/tutorials/minimal_example.md, linked from the README): homodimer and 5-neighbor job lists for one ORF of X. citri 306 (AE008923.1), with expected job tables.
- Saving a project now also stores the AF3 submissions of that project (Slurm job IDs, folders on the cluster, order of the list; no passwords). Opening the project, even on another computer, puts them back in Monitor > Previous submissions and fills the job IDs; nothing is contacted until you connect and refresh.
- AF3 results keep the order of your list: the original order is saved with every submission and copied next to the downloaded results, and the AF3 results table is filled in that order even when predictions were submitted sorted by size or finished in another order.
- Manual (in-app) and docs/user_manual/hpc_submission.md describe the optional Group by size modes, Suggest from my predictions and the reference resources.
- AF3 size classes: "Suggest from my predictions" can also propose the resources of each class (CPUs, memory, walltime, GPU/GRES, extra arguments) from a reference table, picked in "Resources for each class from"; each class takes what the reference gives to its largest prediction.
- AF3 server panel, "Group by size" (cluster independent): choose "Sort by size, smallest first" (same resources, no setup) or "Size classes", where each token range gets its own partition, CPUs, memory, walltime, GPU/GRES and optional extra command arguments. The table is edited in the app ("Edit size classes...", saved in `~/.ppigfinder/af3-size-classes.json`); "Suggest from my predictions" sets the limits from the real size distribution. Built-in presets (a generic example and a copy of the davinci `af3` wrapper policy) are only starting points. The confirmation dialog lists every class and submission.
- AF3 server panel remembers submissions: new local history (`~/.ppigfinder/af3-submissions.json`, no passwords) with Slurm job IDs, remote folders and local bundle folders. After reconnecting, the Monitor tab fills in the IDs of the last submission; new "Previous submissions" list, "Load selected submission", "Recover IDs from server" and "Download all parts" (one folder per part, keeps going if a part fails).
- Monitor shows a progress summary (completed / running / pending / not successful, counting pending ranges) and an optional auto-refresh timer.
- Hover balloons now explain every top-bar menu, submenu item and panel button (File, Parameters, Export, Help, Window, Recent Files, System, Project and the view buttons); new module `ui/menu_balloons.py` with a test that fails if a menu item has no explanation.
- Submit AF3 panel: Connect to Server, Discover Slurm resources, Load JSON file(s), Recover experiment, Refresh array status, Cancel array, Download results and Upload + Submit all now have balloons (their help text was keyed by the wrong names).
- Help: manual and tutorial headers show v2.10.0; the manual documents the Export, Recent Files, System and Project menus and has a new "Submit AF3 via server (Slurm)" section, including automatic splitting of large job lists.
- Removed a stray emoji variation selector left in some menu labels.
- Fixed PDF/figure export failing with "type object 'QPrinter' has no attribute 'RenderMode'" on PyQt6: the enum is `QPrinter.PrinterMode.HighResolution`.
- AF3 server panel: large screens are split automatically into several Slurm
  submissions (new field "Max tasks per submission", default 1000 to fit the
  usual MaxArraySize 1001). Each part is its own verified bundle and array
  (`name_part01`, `name_part02`, ...). The Monitor and Cancel buttons accept
  several job IDs separated by commas.
- Remote upload: bundles with 200 or more files are sent as one `.tar.gz`, unpacked
  on the cluster and still verified file by file with `SHA256SUMS` (thousands of
  per-file SFTP transfers were slow and fragile). Local workspaces are unchanged.
- AF3 server panel: example values in the empty Slurm fields (partition, memory,
  walltime, GRES), a visible example line, and explanatory hover text for the
  load/export/upload/submit buttons.
- AF3 server panel: hover help on the connection and Slurm fields (examples for
  memory, GRES, partition, batch size). The generic "Use the dropdown..." balloon
  now appears only on the right-panel selector instead of covering the whole view.
- Remote connections: send SSH keepalive packets (Paramiko and OpenSSH) so a
  large bundle prepared locally does not end with `OSError: Socket is closed`.
- AF3 server panel: the submission confirmation and command preview now show
  real line breaks (they printed a literal `\n`), and the empty-memory error
  says where to fill Memory.
- Monitor tab: added a status table with job/task ID, state, exit code,
  elapsed time and outcome. Success requires COMPLETED with exit code 0:0.
- Fixed HMMER searches through WSL on Windows (`exec: : not found`): wsl.exe
  handed the command line to the distribution's default shell, which expanded
  `$@` before bash saw it. Commands now use `wsl --exec` with one quoted string.
- Documentation: removed PBS/LSF support claims (not implemented) and a
  reference to a missing interface module; updated version labels.

## v2.10.0 — 2026-11-29

### AlphaFold 3 execution

- Added Current HPC execution without SSH.
- Added Remote HPC execution through SSH/SFTP.
- Unified AF3 execution under Run AlphaFold 3.
- Added configurable native AF3 command templates.
- Simplified bundle preparation and confirmed submission.
- Added a terminal workflow for resource discovery,
  preparation, submission, monitoring, recovery,
  cancellation and result retrieval.
- Added checksum-verified experiment and result transfers.
- Preserved protection against duplicate submission attempts.

### Scientific result interpretation

- Corrected selected-model ranking score precision.
- Prevented diffusion samples from being counted as
  independent native AF3 prediction jobs.
- Preserved optional sample-level analysis.
- Validated modular sequential and parallel parsing.
- Validated graphical lazy and full result parsing
  against real AlphaFold 3 outputs.

### Documentation and distribution

- Documented graphical, Current HPC and Remote HPC workflows.
- Added terminal execution instructions and batch examples.
- Prepared software citation and Zenodo metadata.
- Retained independent installation requirements for AF3,
  reference databases, model parameters and compute resources.

### Validation

- 148 automated regression tests and 19 subtests passed.
- Real remote Slurm submission, inference and result retrieval passed.
- Real Current HPC submission, inference, recovery and result import passed.
- Cross-platform CI passed on Linux, macOS and Windows.
- Portable Slurm bundles use Unix LF line endings.
- Clean Python 3.13 wheel installation and GUI initialization passed.
- Full manual GUI usability and cross-platform installation
  coverage remain separate validation tasks.


## Documentation and distribution track — 2026-11-20

- Consolidated the v1 distribution repository's README, MkDocs site and Python application source into a single public-facing workflow.
- Added schematic figures from the supplied visual docs kit and historical interface screenshots from the original v2.2 manual, clearly labeled by source version.
- Documented AlphaFold Server separately from native AF3 and optional HPC execution, including current gaps in backend integration.
- Added technical status, installation, research tutorial and release-oriented contributor guidance.

These changes primarily affect documentation, distribution presentation and lightweight CI. They do **not** claim to implement previously missing inference engines or a universal remote execution layer.

## Software metadata v2.9.14 — 2026-08-16

Imported the application source and historical release metadata.
