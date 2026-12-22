# Feature status and portability contract

**Status snapshot: 29 November 2026** — based on source inspection, automated integration tests and a real AF3 Slurm execution. A module being present is **not** proof of complete integration in the packaged GUI.

## What is present in source

| Component | Evidence in repository | Release interpretation |
|---|---|---|
| Genome input, ORF prediction | `ppigfinder/bioseq/`, `io/`, `ui/` | Code exists and legacy GUI offers associated workflow; reproducibility depends on backend versions |
| BLAST/HMMER annotation | `annotation/`, `services/`, UI modules | External executables optional; fallback behavior differs from full search backends |
| Genomic neighborhood | `neighborhood/`, UI modules | Candidate-prioritization concept supported; not direct PPI evidence |
| AlphaFold Server JSON export | `alphafold/server_json.py`, `services/alphafold_service.py` | JSON export capability; web submission remains manual |
| Native AF3 protein JSON | `structure_prediction/af3_input_writer.py` | Protein-only initial native writer; not equivalent to full AF3 molecule support |
| Local wrapper commands | `alphafold/af3_cli.py`, `services/alphafold_service.py` | Command construction and subprocess execution; requires an available wrapper |
| Slurm scripts / arrays | `structure_prediction/slurm_batch_writer.py`, `slurm_renderer.py` | Script generation; inspect resource mapping and backend commands before production |
| Result parsing | `alphafold/result_parser.py`, `services/alphafold_results_service.py` | Sequential/parallel parsing code; supported metrics depend on output format |
| Boltz-2 / FoldCP | `structure_prediction/*_input_writer.py` | Input scaffolding; job-runner code contains TODOs |
| SSH/SFTP | `integrations/remote/` | Optional, checksum-verified transfers with strict host-key checks. GUI round-trip has been tested on one host. |
| Slurm operations | `hpc/slurm.py`, `hpc/cli.py` | Resource discovery, script validation, submission, status, log paths and cancellation on a Slurm host. Command handling is covered by offline tests. |
| AF3 Slurm panel (GUI) | `ui/af3_slurm_widget.py`, `integrations/remote/af3_slurm_remote.py`, `af3_slurm_split.py`, `af3_slurm_status.py`, `af3_slurm_history.py`, `af3_slurm_classes.py`, `ui/af3_size_classes_dialog.py` | Single-archive upload, automatic split of long lists into several arrays, submission history with ID recovery, status summary and auto-refresh, optional grouping by token size with per-class resources. Offline Qt tests; a 4,302-prediction split was accepted by a real cluster. Group by size and reference resources are not yet proven on a full real run. |
| Local installation | `scripts/install_ppigfinder.py` | Graphical setup assistant and terminal installer. Installation and desktop launch verified on Windows. |
| Cross-platform packaging | `pyproject.toml`, `main.py`, PyQt launcher | Source install is documented; fresh OS install matrix needs verification |

## Architectural boundary (recommended)

```mermaid
flowchart TD
    UI[User interface / CLI] --> Core[Genomic and candidate-design core]
    Core --> Jobs[Backend-neutral job specification]
    Jobs --> AFServer[AlphaFold Server formatter]
    Jobs --> NativeAF3[Native AF3 formatter]
    Jobs --> Other[Alternative formatters]
    AFServer --> Web[Manual browser submission]
    NativeAF3 --> Local[Local execution adapter]
    NativeAF3 --> Cluster[Remote execution adapter]
    Cluster --> SLURM[Slurm]
    Cluster --> PBS[PBS / LSF later]
    Local --> Normalize[Result normalization]
    Web --> Normalize
    SLURM --> Normalize
    Normalize --> Report[Versioned metrics and reports]
```

**Prediction format ≠ execution environment.** A new cluster profile must not require modifications to the scientific gene/ORF/PPI logic. The AlphaFold Server JSON dialect must remain independent from the native AF3 dialect.

## Release readiness gates

- **Required:** the GUI starts in a fresh Python 3.11 desktop environment on each claimed OS; a sample genome can be loaded, ORFs predicted, and the project saved/reopened.
- **Required:** server JSON exports validate against the current AlphaFold Server accepted schema, and imported result files correctly map back to selected protein sequences.
- **Required before marking an HPC target supported:** preflight commands, secure authentication, resource mapping, non-nested Slurm job execution, monitoring, log collection and failure/retry handling are tested with a small real job.
- **Required:** no secrets, personal paths or institutional datasets are bundled into public files; external licenses are honored.
- **Recommended:** reproducible end-to-end fixture (a small FASTA + expected outputs), CI smoke tests, model-format fixture tests, documented benchmark results and current-version UI screenshots.

These gates are a **roadmap**, not an assertion that all are passing.

## Native AF3 integration (2026-11-20)

The optional `ppigfinder/integrations/af3/` adapter now supports protein FASTA
conversion to **native one-object** AF3 JSON, local preflight, official
`run_alphafold.py`, Docker and compatible institutional wrapper **execution on
explicit opt-in**. AF3 itself, model parameters and databases are separate
external prerequisites. Container/runtime/GPU effectiveness has not been
validated end-to-end on every platform. AlphaFold Server manual JSON export
remains independent. Refer to the [AF3 setup manual](../user_manual/af3_local_installation.md).

## Opt-in execution contract (2026-11-20)

Scientific job input preparation now defaults to `execution_mode="export_only"`;
this requires neither SSH nor Slurm. `execution_mode="slurm"` is an explicit
opt-in for a configured scheduler profile. Unconfigured GPU resources fail
before a scheduler script is produced. The available AF3 wrapper must be
supplied by the execution environment, rather than loaded through an assumed
institutional module. Boltz-2 and FoldCP export inputs but do not execute;
their placeholder runner scripts fail explicitly with exit code 78.

**Implemented:** graphical SSH/SFTP connection management,
checksum-verified AF3 bundle transfer, Slurm validation,
submission, array monitoring, cancellation, experiment
recovery and result download.

The native protein-only AF3 workflow supports official Python,
Apptainer/Singularity, Docker and configurable custom commands.

**Validation evidence (29 November 2026):**

- A manually transferred ppigfinder-generated Slurm bundle
  completed real AlphaFold 3 inference.
- A subsequent remote experiment was submitted successfully
  through the AF3SlurmWidget methods from a WSL desktop.
- SSH/SFTP authentication, resource discovery, checksums,
  scheduler validation, submission and status retrieval passed.
- The remote AF3 process initialized and began MSA searches
  within its assigned Slurm allocation.
- The regression suite passed 123 tests and 19 subtests.

The integration test automated GUI field configuration and
directory selection while using the actual remote-operation
methods.

### Current HPC and terminal workflow

Additional real-cluster validation established:

- Successful completion of the remotely submitted AF3 job.
- Terminal SSH resource discovery and queue/accounting queries.
- Verified experiment recovery.
- Checksum-verified retrieval of 25 result files and two logs.
- Five sampled structures and their ranking/confidence files.
- Current HPC initialization without SSH.
- Current HPC bundle preparation, validation, real submission
  and recovery of the scheduler job ID.
- 140 automated tests and 19 subtests passed.

The terminal interface is available through
`ppigfinder-af3-slurm` or the corresponding Python module.

The [execution guide](../user_manual/hpc_submission.md)
documents an optional `slurm` shell function for both targets.

Current HPC end-to-end execution has passed.
Complete manual GUI usability remains a separate validation gate.

PBS and LSF execution are not established as supported.
AlphaFold Server remains a separate manual workflow. See the
[remote connections guide](../user_manual/remote_connections.md).


## Native AF3 result validation

The modular parser and graphical analysis backend have
been validated against real AF3 outputs retrieved from
a completed Slurm experiment.

- One primary record per native AF3 prediction.
- Individual diffusion samples remain accessible.
- Full-precision ranking score from ranking_scores.csv.
- Consistent selected-model pTM, ipTM and chain-pair ipTM.
- Sequential and parallel modular parsing agree.
- Graphical lazy and full parsing validated.
- Full PAE matrix loading validated.
- 148 regression tests and 19 subtests passed.

The native AF3 summary and full PAE matrix may contain
different numerical precision. Their respective metrics
are retained without changing classification criteria.


## v2.10.0 final validation

Both Remote HPC and Current HPC completed real AlphaFold 3
inference on a configured Slurm cluster with exit code 0:0.

Both experiments passed bundle recovery, checksum-verified
result retrieval and scientific result parsing.

| Metric | Remote HPC | Current HPC |
|---|---:|---:|
| Result files | 25 | 25 |
| Slurm logs | 2 | 2 |
| Independent predictions | 1 | 1 |
| Diffusion samples | 5 | 5 |
| pTM | 0.58 | 0.58 |
| ipTM | 0.22 | 0.22 |
| Chain-pair ipTM | 0.22 | 0.22 |
| Ranking score | 0.2953849119391988 | 0.2953849119391988 |

The selected-model ranking score agrees with the maximum
native AF3 ranking CSV value.

These experiments establish technical workflow consistency,
not biological evidence of protein interaction.

### Cross-platform regression coverage

| Platform | Passed | Skipped | Subtests |
|---|---:|---:|---:|
| Linux | 148 | 0 | 19 |
| macOS | 148 | 0 | 19 |
| Windows | 131 | 17 | 19 |

Windows exclusions concern native POSIX execution and
POSIX-specific SSH mechanisms. Portable bundle generation
and applicable scientific tests remain enabled.

Clean wheel installation, graphical initialization,
scientific parsing and real remote CLI communication
passed on Linux/WSL with Python 3.13.

Full manual GUI usability and compatibility with arbitrary
HPC installations remain outside this validation scope.
