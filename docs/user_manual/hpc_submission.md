# Run AlphaFold 3: desktop, terminal and HPC

AlphaFold 3 is an optional external dependency.
ppigfinder prepares protein prediction jobs, manages Slurm
execution and retrieves results. It does not install AF3,
model parameters, reference databases or cluster infrastructure.

## Choose an execution target

| Target | When to use it |
|---|---|
| Current HPC | ppigfinder is running on a cluster with Slurm access |
| Remote HPC | ppigfinder is running on another computer with SSH access to the cluster |
| Standalone execution | AF3 is installed on the current machine and no scheduler is required |
| AlphaFold Server | Export compatible JSON and submit manually through the website |

Current HPC does not require an SSH connection.

Both HPC modes support the same native protein-only AF3
bundle format, resource configuration and Slurm lifecycle.

## Prerequisites

- Python 3.11 or newer.
- An installed ppigfinder environment.
- A functional AF3 installation on the execution host.
- Access to the required model parameters and databases.
- Authorized Slurm resources for HPC execution.
- SSH/SFTP access for Remote HPC only.

Verify the AF3 executable and its arguments in the target
environment before preparing production jobs.

## Configure the AF3 command

ppigfinder does not assume an institutional executable,
scheduler partition, GPU model or database location.

The graphical interface supports Official Python,
Apptainer/Singularity, Docker and Custom command.

The terminal workflow accepts an executable or a complete
command template.

### Official AF3 command syntax

An executable name alone, such as `af3`, receives
the official AF3 arguments:

~~~bash
af3 --json_path={json_path} --model_dir={model_dir} --db_dir={db_dir} --output_dir={output_dir}
~~~

Model and database paths must be configured in this mode.

### Custom wrapper syntax

If the installed executable accepts different arguments,
provide a complete command template.

For example:

~~~bash
af3 --json-path {json_path} --job-name {job_name} --workdir {output_dir} --stage all --executor local
~~~

This example represents one possible wrapper interface.
Use the actual command supported by your installation.

Do not assume that all executables named af3 accept these
arguments.

| Placeholder | Meaning |
|---|---|
| `{json_path}` | Generated native AF3 input |
| `{output_dir}` | Prediction-specific output directory |
| `{job_name}` | Prediction name |
| `{model_dir}` | Configured model directory |
| `{db_dir}` | Configured database directory |

Input and output placeholders are required in complete
custom templates.

Model and database paths are optional when the wrapper
manages them internally and the corresponding placeholders
are absent.

All execution-side paths refer to the HPC environment.

The configured runner must execute inside the Slurm
allocation and must not submit another scheduler job.

Shell expressions are not evaluated in command templates.

## Run from the graphical interface

Open **Submit AF3**.

1. In **Connect**, select Current HPC or Remote HPC.
2. Initialize the current HPC workspace or connect through SSH.
3. Discover Slurm resources and configure the AF3 backend.
4. In **Submit jobs**, load prediction jobs from the session or JSON files (individual objects or grouped arrays).
5. Inspect the normalized job preview. The preview shows up to the first 1,000
   inputs; all loaded jobs remain available for submission.
6. Set the experiment name, CPU, memory, walltime, partition and GPU/GRES.
   Optionally set **Group by size** (see below).
   Predictions per task groups sequential predictions into a Slurm array task.
   Use **Preview AF3 command** to inspect the first prediction command; this
   is not an environment-activation test.
7. Click **Upload + Submit all** (remote) or **Stage + Submit all** (current HPC)
   and review the confirmation.
8. In **Monitor**, use the returned Slurm job ID and **Refresh array status**. The table shows each task; success means COMPLETED with exit code 0:0. A summary line counts tasks by state, and **Auto-refresh** can update it every few minutes.
9. In **Results**, download results and logs, then explicitly select
   **Import local AF3 results**. Download is not automatic import.

Long lists and closed sessions are covered in
[Large lists and previous submissions](#large-lists-and-previous-submissions).

The absolute HPC experiment path is resolved automatically
after initialization or connection.

Custom commands that manage their own model and database
paths do not require these fields.

The advanced controls support individual bundle export,
staging, validation, submission and recovery. Use **Upload only (SFTP)**
or **Stage only (no submission)** to prepare and verify a new bundle
without submitting. Later, use **Submit to Slurm** in Advanced submission.

### Large lists and previous submissions

**Large lists.** Slurm limits the size of one job array (`MaxArraySize`,
1001 on some clusters), and a very large upload in one piece can drop the
connection. When the loaded predictions need more tasks than **Max tasks
per submission**, ppigfinder uploads one archive and splits the list into
several Slurm submissions automatically, then shows every job ID. A
prediction that fails does not stop the others. If Slurm kills a whole task
(out of memory, time limit), the remaining predictions of that task are
lost when **Predictions per task** is above 1. Cluster limits on running
jobs per user (QOS) apply to all parts together; ask the administrators
if they are too low. Run a small pilot before sending thousands of
predictions.

**Previous submissions.** Every submission is remembered in
`~/.ppigfinder/af3-submissions.json` on the computer and user that made it
(no passwords are stored). In **Monitor**, the **Previous submissions**
list reloads the job IDs of a past submission after the program was
closed; **Load selected submission** fills them in. **Recover IDs from
server** reads the IDs again from the experiment folder on the cluster,
and **Recover experiment** does the same for an experiment that is not in
the history. **Download all parts** retrieves the results of every part
and needs the local bundle folders (`~/.ppigfinder/af3-bundles/`).
Saving the project (File > Save Project or Save Project As) also stores the submissions made or loaded in that session: job IDs, cluster folders and the order of the list, never passwords. Opening the project, on this or another computer, puts them back in the **Previous submissions** list and fills the job IDs. Nothing is sent to the cluster until you connect and click **Refresh array status**. Submissions made before this feature existed are not in the history: type
their job IDs once in Monitor. The history is not shared between
computers.

**Reading the status table.** After **Refresh array status** the line above
the table counts every task (completed, running, pending, not successful) and
the table colors each task by state: waiting in amber, running in blue,
completed in green, not successful in red. With thousands of tasks use the
**Show** menu to list only some of them (for example, Not successful); the
summary line always counts all tasks. The full scheduler answer is written to
the log only if **Show raw Slurm output in the log** is ticked.

**Re-running failed predictions.** An output folder that already exists is
not overwritten (`OUTPUT_EXISTS_OR_UNAVAILABLE`), so a failed prediction is
never resubmitted inside the same experiment. Instead, click **Refresh array
status** and then **Load failed predictions** in Monitor: the predictions of
every failed task of the listed job IDs go back to the Submit jobs tab, where
you can change the resources or Group by size and submit them as a new
experiment. It reads the local copy of the submission
(`~/.ppigfinder/af3-bundles/`) and sends nothing. If a task held several
predictions (Predictions per task above 1), all of its predictions are
loaded, including ones that had finished.

**Retries when the GPU memory is busy (optional).** On a GPU that is shared
(for example Slurm `shard`, which splits compute but not memory), another
process may hold the memory and a prediction fails at once with
`RESOURCE_EXHAUSTED` or "out of memory". **Retries if GPU memory is busy**
(default 3, 0 turns it off) makes the task wait **Wait between retries**
seconds (default 120, plus a few seconds at random) and try the same
prediction again, after removing its partial output. Only failures whose log
shows a GPU memory message are retried; any other error fails as before. The
waiting time counts against the walltime, and the log shows
`AF3_JOB_RETRY=...`. Not tested on a real cluster yet: run a small pilot
first.

### Group by size (optional)

The **Group by size** field of the Submit jobs tab is optional and
independent of the cluster. Large complexes need more memory and GPU than
small ones, and a fixed request either wastes resources or fails on the
largest predictions.

| Option | What it does |
|---|---|
| Off (default) | Every prediction uses the same resources, in the loaded order. |
| Sort by size, smallest first | No setup. Predictions are ordered by tokens (about one per residue, times the chain copies) and the small ones run first, with the resources of the form. |
| Size classes | Each size range has its own partition, CPUs, memory, walltime, GPU/GRES and extra arguments; each class is a separate submission, smallest first. The CPUs, Memory, Walltime and GRES fields of the form are ignored. |

Click **Edit size classes...** to fill the table (saved in
`~/.ppigfinder/af3-size-classes.json`):

- **Suggest from my predictions** sets the token limits from the real size
  distribution of the loaded predictions (1 to 8 classes).
- **Resources for each class from** is optional. With the form selected,
  every class starts with the form values. With a reference table (a
  generic example or the davinci `af3` policy for complexes), each class
  takes the resources the reference gives to its largest prediction.
- **Load preset** replaces the table with a starting point.

Sorting only changes the order in which the cluster runs the
predictions. The original order of your list is saved with every
submission and copied (as `ppigfinder_job_order.json`) next to the
downloaded results, so the **AF3 table results** are filled in the order
of your list, not the order of size or completion.

References and presets are examples, not guarantees: check memory, GPU and
walltime against your cluster, and run a small pilot with a few predictions
of different sizes before submitting a large list. The confirmation dialog
lists every class and submission before anything is sent. One failed
prediction does not stop the others.

Standalone execution without Slurm is available from the
same panel. Do not start standalone GPU inference on an
HPC login node.

## Run from the terminal

The terminal workflow uses the same bundle generation,
integrity verification and scheduler controllers as the
graphical submission component.

No graphical session is required.

### Current HPC

Run the following on a host with Slurm access, using the
ppigfinder Python environment.

Define a convenient shell function named `slurm`:

~~~bash
slurm() {
    python -m ppigfinder.integrations.remote.af3_slurm_cli "$@"
}
~~~

This function is an optional shortcut, not a native Slurm
scheduler executable.

After installing the updated package, the equivalent
installed command is `ppigfinder-af3-slurm`.

Discover resources:

~~~bash
slurm resources
~~~

### Remote HPC

Run the following from your local computer, using its
ppigfinder Python environment.

~~~bash
slurm() {
    python -m ppigfinder.integrations.remote.af3_slurm_cli \
        --host research-hpc \
        --user your_username \
        --ask-password \
        "$@"
}
~~~

Replace the SSH hostname and username with your own values.

Omit `--ask-password` when using configured SSH keys or
an SSH agent.

Host keys must be verified before connecting.
Passwords are requested interactively and are not stored.

The workspace defaults to `ppigfinder-runs` inside the
execution host's home directory.

Use `--workspace` before the subcommand to select a
different home-relative workspace. Keep the same target
and workspace for subsequent experiment operations.

On a computer without Slurm, specify the remote host.
Installing Slurm locally is unnecessary for Remote HPC.

### Prepare native AF3 predictions

Start with a native AF3 JSON exported from ppigfinder
or generated by a compatible native input writer.

The AlphaFold Server JSON dialect is not interchangeable
with native AF3 inputs.

~~~bash
EXPERIMENT=screening_001
BUNDLE="$HOME/.ppigfinder/af3-bundles/$EXPERIMENT"

slurm prepare \
    --json input.json \
    --name "$EXPERIMENT" \
    --bundle "$BUNDLE" \
    --command 'af3 --json-path {json_path} --job-name {job_name} --workdir {output_dir} --stage all --executor local' \
    --partition compute \
    --cpus 8 \
    --memory 128G \
    --walltime 02:00:00 \
    --gres gpu:1
~~~

The resources above are illustrative. Replace them with
requests authorized by your cluster. GPU sharing, account,
QoS and additional wrapper arguments depend on site policy.

The `--bundle` path refers to the client filesystem, while
the experiment name and workspace determine the execution
directory on the HPC.

The bundle path must not already exist and must be separate
from the HPC experiment directory.

Preparation generates native inputs, Slurm scripts,
a manifest and SHA-256 checksums. It stages the files,
verifies their integrity and validates the Slurm script.

Preparation does not submit a job.

Keep the generated bundle for subsequent recovery,
submission and result retrieval.

For a bare executable using official syntax, replace
the custom command with:

~~~bash
--command af3 --model-dir /path/to/models --db-dir /path/to/databases
~~~

These are arguments to the prepare command, not a separate
shell command.

### Submit

After reviewing the preparation result:

~~~bash
slurm submit "$BUNDLE" --confirm
~~~

Record the returned job ID.

An explicit confirmation flag is required.

The controller prevents duplicate submission attempts for
the same experiment. If submission is uncertain, inspect
the queue and recover the experiment instead of retrying.

### Monitor

~~~bash
slurm status 12345
~~~

Replace 12345 with the actual job ID.

The status report includes queue information, accounting
records and exit codes, when accounting is available.

### Recover

~~~bash
slurm recover "$BUNDLE"
~~~

Recovery verifies the experiment identity and reports the
previously recorded job ID and submission-attempt state.

### Retrieve completed results

Confirm successful job completion and exit code 0:0 before downloading final results. Downloads during execution may contain incomplete files.

After successful job completion:

~~~bash
slurm download "$BUNDLE" \
    --out "$HOME/af3-results/$EXPERIMENT"
~~~

The output directory must not already exist.

The controller verifies the bundle identity and copies
results and logs with checksum verification.

For Current HPC, the completed outputs are also accessible
directly in the experiment's results directory.

Import compatible structures and confidence files using
the ppigfinder AF3 results loader.

### Cancel

~~~bash
slurm cancel 12345 --confirm
~~~

Only cancel an authorized job that you intend to stop.

### Batch predictions

Provide multiple native JSON files with:

~~~bash
--json inputs/*.json
~~~

Configure the following additional prepare arguments
according to available resources:

~~~bash
--jobs-per-task 2 --max-concurrent 4
~~~

This assigns up to two sequential predictions per array
task and permits up to four concurrent tasks, subject to
scheduler policy.

Optional arguments include:

- `--seeds`: override model seeds.
- `--disable-templates`: disable structural templates.
- `--activation`: HPC environment activation script.
- `--account`: scheduler account.
- `--qos`: scheduler QoS.
- `--model-dir` and `--db-dir`: execution-side data paths.

Run `slurm --help` or `slurm prepare --help` for details.

## Troubleshooting

| Error | Action |
|---|---|
| Slurm tools unavailable | Use Remote HPC or run on a configured Slurm host |
| SSH authentication failed | Verify credentials, host key and standard SSH connectivity |
| Model/database directory required | Check whether the command uses official syntax or data-directory placeholders |
| Experiment already exists | Choose a new name or recover the existing experiment |
| No bundle prepared | Prepare and validate the experiment before submission |
| Submission attempt already exists | Recover the experiment and inspect the queue; do not resubmit blindly |
| Connection lost while uploading a very large list | Reconnect; large lists are sent as one archive, then split into several submissions. Reduce **Max tasks per submission** if the cluster limits arrays |
| Closed the program after submitting | **Monitor > Previous submissions > Load selected submission**, or **Recover IDs from server** |
| Some parts stay pending | Check the cluster limit of running jobs per user; the parts share it |
| Out-of-memory errors in large complexes | Use **Group by size** with classes that give more memory/GPU to large predictions, and run a pilot |

## Validation evidence

Real remote AF3 submission from a Linux/WSL desktop
has completed successfully on a Slurm HPC cluster.

The remote experiment completed in approximately 45 minutes
with exit code 0:0. The terminal workflow subsequently
recovered the experiment and downloaded 25 result files
and two Slurm log files with checksum verification.

The retrieved outputs included five sampled structures,
the selected structure, confidence data and ranking scores.

Current HPC execution without SSH has also passed real
resource discovery, bundle staging, integrity verification,
scheduler validation, submission, successful inference, experiment recovery and scientific result import.

The automated regression suite passed 210 tests and
19 subtests, including dedicated CLI regression tests.

The simplified graphical submission path has automated
Qt regression coverage. Complete manual GUI usability testing remains a separate gate.

A list of 4,302 predictions loaded in the graphical interface on a
Windows desktop was split automatically into five Slurm array submissions
that the cluster accepted and started. Group by size and the suggested
resources have automated tests but have not yet been proven on a full
real run.

Validation on one cluster does not establish compatibility
with every scheduler, runtime or authentication mechanism.

## AF3 result interpretation

Native AF3 predictions are imported as one primary record
per prediction. Individual diffusion samples are preserved
for detailed analysis.

The selected-model ranking score is read at full precision
from the native ranking CSV.

The modular parser supports optional sample-level analysis
through the Python API:

~~~python
from ppigfinder.services.alphafold_results_service import (
    AlphaFoldResultsService,
)

service = AlphaFoldResultsService()

jobs = service.parse_root_sequential("results")

all_models = service.parse_root_sequential(
    "results",
    include_samples=True,
)
~~~

The default mode avoids counting samples as independent
protein interaction predictions.

The modular parser and graphical lazy/full analysis backend
have been validated using real AlphaFold 3 results.

## Related documentation

- [AlphaFold 3 installation](af3_local_installation.md)
- [Protein interactions and structural prediction](alphafold.md)
- [Remote connections](remote_connections.md)
- [Feature status](../developer/feature_status.md)
