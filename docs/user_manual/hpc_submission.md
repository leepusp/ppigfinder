# Execution environments: from desktop to HPC

**HPC is optional.** ppigfinder's candidate discovery and JSON export are distinct from executing structure prediction. The application should not assume one cluster, SSH host, scheduler, GPU model or institutional account.

**HPC prerequisites:** The user or cluster administrator must provide a functional AlphaFold 3 installation, model parameters, databases, compatible runtime and authorized computational resources on the target HPC. ppigfinder does not install AlphaFold 3 or configure the cluster infrastructure.

## Choose your route

| Route | Required access | Current path |
|---|---|---|
| **AlphaFold Server** | Web browser/account | Export JSON; submit manually; download/import outputs |
| **Local AF3 wrapper** | Installed runner, models, databases, appropriate resources | Command preparation via `AlphaFoldService`; end-to-end environment-specific validation required |
| **Slurm cluster** | Cluster account, installed AF3 and suitable allocation | Graphical SSH/Slurm workflow or manual bundle execution; inspect resource directives before submitting |
| **PBS / LSF** | Cluster-specific tools | Files for adapters exist; modular submission path is not established as complete |
| **Boltz-2 / FoldCP** | Validated independent installations | Input writer scaffolding available; runner integration remains provisional |

## Distinguish two independent settings

- **Prediction backend**: AlphaFold Server, native AF3, or a future validated alternative. Determines input schema and resulting file formats.
- **Execution target**: manual web submission, local process, or a scheduler/cluster. Determines job execution, monitoring, transfer and cancellation.

An institution-specific profile should contain values such as hostname, SSH port, remote workspace, scheduler type, queue/partition name, GPU request syntax, module commands, executable locations, database roots and resource limits. None belongs in general-purpose source code as an irrevocable default.

For local AF3 (official Python runner, Docker or institutional wrapper) see
[AF3 installation and local execution](af3_local_installation.md). These local
adapters require no scheduler, remote connection or SSH.

## Submit AF3 from the graphical interface

The graphical workflow is available from
**AlphaFold → Submit AF3**.

AlphaFold 3 must already be installed and operational on the
target execution environment. ppigfinder does not install AF3,
its model parameters or its reference databases.

### Step 1 — Connect to the HPC cluster

Enter the SSH hostname or alias, username and port.
Port `0` uses the SSH configuration.

Select SSH key/agent authentication or password authentication,
then click **Connect**.

Click **Discover Slurm resources** to inspect the available
partitions and configured computational resources.

### Step 2 — Load prediction jobs

Generate prediction jobs in **AlphaFold → Job builder**,
then use **Load jobs from current session**.

Alternatively, use **Load JSON files** to import existing
prediction inputs.

The current Slurm bundle adapter supports native protein-only
AF3 inputs. Configure model seeds and template handling.

### Step 3 — Configure the AF3 execution backend

Choose the backend corresponding to the existing installation:

- **Official Python:** AF3 Python executable and official runner.
- **Apptainer / Singularity:** container executable and image.
- **Docker:** container image and explicit GPU allocation.
- **Custom command:** an existing executable or command template.

Model parameters, database paths and optional environment
activation must match the target installation.

When an executable named `af3` supports the official AF3
command-line arguments, enter its name and configure the
required model and database paths.

When an existing wrapper uses a different command-line
interface, supply its complete command template.

For example, a wrapper supporting these arguments can use:

~~~bash
af3 --json-path {json_path} --job-name {job_name} --workdir {output_dir} --stage all --executor local
~~~

This is an illustrative wrapper syntax, not a universal
AF3 command. Additional resource or installation-specific
arguments may be required.

Supported placeholders:

| Placeholder | Meaning |
|---|---|
| `{json_path}` | Generated native AF3 input JSON |
| `{output_dir}` | Prediction output directory |
| `{job_name}` | Prediction job name |
| `{model_dir}` | Configured model parameters directory |
| `{db_dir}` | Configured database directory |

A complete command template must contain `{json_path}` and
`{output_dir}`.

Use **Preview AF3 command** to review the rendered command.
Custom commands must execute within the allocated Slurm job
rather than submitting another scheduler job.

### Step 4 — Configure Slurm resources

Enter the partition, CPU count, memory, walltime and GPU/GRES
request allowed by the target cluster.

Account and QoS are optional where permitted by site policy.

Configure predictions per array task and the maximum number
of concurrent tasks.

There are no mandatory institution-specific resource defaults.

### Step 5 — Prepare and submit

1. Choose an experiment directory.
2. Click **Export bundle** to generate the native inputs,
   manifest, checksums and Slurm scripts.
3. Click **Upload bundle** to transfer the experiment.
4. Click **Validate Slurm** to verify the scheduler script.
5. Click **Submit to Slurm** and confirm the submission.

Alternatively, inspect and transfer the exported bundle
manually. From its remote experiment directory:

~~~bash
bash submit.sh --validate
bash submit.sh --submit
~~~

Do not submit the same experiment twice.

### Step 6 — Monitor and retrieve results

Use the returned Slurm job ID to refresh array status.

Existing experiments can be reopened and recovered.
Completed outputs and logs can be retrieved with
**Download results and logs**.

Use **Import local AF3 results** or the main AF3 results
loader to inspect compatible prediction outputs.

### Validation status

A real AF3 prediction using the generated Slurm bundle
and an existing HPC wrapper has completed successfully.

The backend command builders, input normalization,
bundle generation, remote-operation logic and GUI configuration
have automated test coverage.

Real remote submission has also been validated from a
Linux/WSL desktop using the graphical submission component.

The validation covered:

- Password authentication through OpenSSH.
- SSH multiplexing and SFTP connectivity.
- Slurm resource discovery.
- Native AF3 input preparation.
- Checksum-verified bundle transfer.
- Slurm script validation.
- Actual array submission and job-ID retrieval.
- Queue and accounting status retrieval.
- AF3 initialization and MSA searches inside the allocation.

The final completion, integrated result download and
scientific result import are evaluated separately.

This validation does not imply compatibility with every
cluster, authentication mechanism or container runtime.

## Generic Slurm process (advanced users)

1. Confirm the intended native AF3 schema and run-command syntax on the target cluster.
2. Generate AF3 JSONs, a job manifest, and scheduler scripts from ppigfinder.
3. Review `#SBATCH` directives for CPU, RAM, wall time, partition, GPU/GRES and array concurrency.
4. Activate the actual AF3 environment **inside** the allocation. Ensure that any wrapper's local executor does not submit nested Slurm jobs.
5. Submit with `sbatch` according to local cluster policy.
6. Inspect `squeue`, `sacct` and job logs with the correct account permissions; only after completion, transfer outputs for parsing.

Run these commands **on a host with Slurm configured**, after installing ppigfinder there:

```bash
ppigfinder-slurm resources
ppigfinder-slurm validate path/to/reviewed_submit_af3.slurm
ppigfinder-slurm submit path/to/reviewed_submit_af3.slurm --confirm
ppigfinder-slurm status 12345
ppigfinder-slurm logs 12345
ppigfinder-slurm cancel 12345 --confirm
```

Replace `12345` with the returned job ID. Validation asks Slurm to check the script without enqueuing it. The logs command reports the stdout and stderr paths while Slurm retains the job details. The CLI uses the Slurm configuration of the host where it runs. The graphical SSH/SFTP dialog handles file transfers separately.

Use `resources` to inspect partition availability, time limits, node states, CPU, memory and configured GRES. Multiple rows for the same partition represent distinct node groups. These values describe the cluster configuration and do not guarantee job placement. Set partition, GPU/GRES, account and other resources according to the target site's policy. The generic script generator can receive a user-defined `SlurmClusterProfile` with partition and GPU mappings.

## Validate the Slurm lifecycle

From a source checkout on a Slurm host, in a directory shared with compute
nodes, use the ppigfinder environment's Python:

```bash
python scripts/developer/check_slurm_lifecycle.py
python scripts/developer/check_slurm_lifecycle.py --submit
```

The first command checks visible resources and validates the batch script
without submitting. The second submits a one-CPU job and checks the queue,
`sacct` exit status and log files. It uses 128 MiB and a two-minute time
limit. Supply `--partition`, `--account` or `--qos` if required by the site.
The script reports its output directory and requests cancellation of its own
job if it cannot confirm completion.


## Configurable AF3 execution command

The AF3 execution environment must be installed and configured
by the user or HPC administrator. ppigfinder does not install
AlphaFold 3, model parameters or reference databases.

The portable Submit AF3 workflow supports:

- Official Python installation.
- Docker.
- Apptainer or Singularity.
- Custom execution command.

### Executable with official AF3 syntax

Select Custom command and enter:

~~~bash
af3
~~~

Configure the model and database directories separately.
ppigfinder automatically adds the official AF3 arguments:

~~~bash
af3 --json_path={json_path} --model_dir={model_dir} --db_dir={db_dir} --output_dir={output_dir}
~~~

The executable name or absolute path can be changed according
to the target HPC installation.

### Executable with custom syntax

If the installed wrapper uses a different command-line
interface, enter its complete command template.

For example:

~~~bash
af3 --json-path {json_path} --job-name {job_name} --workdir {output_dir} --stage all --executor local
~~~

This is an example of a custom wrapper, not the official
AlphaFold 3 command-line interface.

The following placeholders are available:

| Placeholder | Meaning |
| --- | --- |
| {json_path} | Native AF3 input JSON |
| {output_dir} | Prediction output directory |
| {job_name} | Prediction name |
| {model_dir} | Model parameters directory |
| {db_dir} | Reference database directory |

Both input and output placeholders are required.

Model and database placeholders are optional in custom
templates when the installed executable manages these paths.

The command is expanded independently for each prediction.
Shell expressions are not evaluated.

When ppigfinder manages Slurm submission, the configured
executor must run inside the existing allocation without
submitting another scheduler job.

Use Preview AF3 command to inspect the generated arguments.

AF3 and Slurm execution settings are retained in the
project configuration. SSH passwords are not stored.

Do not include credentials or tokens in command templates
or shared project files.

### Validation status

Command construction, bundle generation, configuration
persistence and simulated execution are covered by automated
tests. Real inference requires an independently configured
and validated AlphaFold 3 installation.
