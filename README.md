<div align="center">

# ppigfinder

**Protein–Protein Interaction Genomic Finder**

[![MIT license](https://img.shields.io/badge/license-MIT-34a853.svg)](LICENSE)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776ab.svg)](pyproject.toml)
[![PyQt6 desktop](https://img.shields.io/badge/desktop-PyQt6-5267b2.svg)](docs/user_manual/installation.md)
[![Documentation](https://img.shields.io/badge/docs-MkDocs-4257ad.svg)](https://leepusp.github.io/ppigfinder/)
[![bioRxiv preprint](https://img.shields.io/badge/bioRxiv-preprint-b31b1b.svg)](https://doi.org/10.64898/2026.08.23.746524)

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24683166.svg)](https://doi.org/10.5281/zenodo.24683166)

[Install](#install) · [Screenshots](#interface-gallery) · [Manual](https://leepusp.github.io/ppigfinder/)

![Workflow from genome import and ORF prediction to structural results](docs/assets/figures/pipeline.svg)

</div>

ppigfinder is a desktop application for exploring bacterial genomes and prioritizing protein–protein interaction candidates. It runs on Windows, Linux and macOS.

## What it does

- Load genomes and predict open reading frames (ORFs).
- Annotate proteins with BLAST+ and HMMER and inspect genomic neighborhoods.
- Build protein pairs and complexes, export AlphaFold Server or native AlphaFold 3 inputs, and import structural results.
- Transfer AF3 bundles with checksum verification, submit
  jobs remotely to Slurm and monitor their status. Long lists are split
  automatically, submissions are remembered, and predictions can
  optionally be grouped by token size with their own resources.
- Remote AF3 submission has been validated on a real HPC
  cluster from a WSL desktop. See the
  [execution guide](docs/user_manual/hpc_submission.md)
  for prerequisites and current validation boundaries.

Genome analysis and input preparation run locally. Structural inference needs a configured prediction engine and its data.

**AF3 execution from the terminal:** use the same native
prediction workflow on the current Slurm cluster or through
remote SSH/SFTP, without launching the graphical interface.
See the [terminal execution guide](docs/user_manual/hpc_submission.md#run-from-the-terminal).

**AlphaFold 3 is an optional external dependency.** Users or HPC administrators are responsible for installing and configuring AlphaFold 3, obtaining model parameters, preparing reference databases and providing compatible computational resources. ppigfinder does not install or distribute these components. See the [AlphaFold 3 setup guide](docs/user_manual/af3_local_installation.md).

## Requirements

The workflow has two kinds of steps with different needs:

- **Genome analysis and candidate selection** (loading the genome, ORF prediction, BLAST+ and HMMER annotation, neighborhood analysis, job design, result import and ranking) runs on a normal computer (Windows, Linux or macOS, Python 3.11+), on CPU only. HMMER on Windows runs through WSL.
- **Structure prediction of the protein pairs** is the heavy step and **requires AlphaFold 3 and a GPU**. It is the only step that does; no other tool in the workflow needs one. ppigfinder does not run it by itself: it prepares the inputs and submits them to an AlphaFold 3 installation, usually on a GPU cluster through Slurm, or on a local GPU workstation. For a few pairs, the AlphaFold Server web service can be used instead (manual upload, with its own limits and terms).

AlphaFold 3 is external and is installed by you or your HPC administrators, who also obtain its model parameters and databases; ppigfinder neither installs nor distributes them. Its requirements, set by Google DeepMind (checked 22 December 2026 against the official [installation](https://github.com/google-deepmind/alphafold3/blob/main/docs/installation.md) and [performance](https://github.com/google-deepmind/alphafold3/blob/main/docs/performance.md) notes; check them again for your version):

| Item | AlphaFold 3 requirement |
|---|---|
| Operating system | Linux (Ubuntu 22.04 LTS is the tested image) |
| GPU | NVIDIA, compute capability 8.0 or higher; 80 GB verified on A100 and H100 |
| GPU memory | Inputs up to 5,120 tokens fit on one 80 GB GPU. A100 40 GB reaches about 4,352 tokens only with unified memory and a configuration change; V100 about 1,280 tokens; P100 about 1,024 tokens |
| System RAM | At least 64 GB recommended (the genetic search can use much more for long targets) |
| Disk | Up to 1 TB; the databases download about 252 GB and unpack to about 630 GB; SSD recommended |
| Software | Rootless Docker and CUDA 12.6 on the host for the official container |
| Model parameters | Obtained separately from Google DeepMind under its terms |

CPU-only or Apple Silicon execution exists but is unsupported by AlphaFold 3 and roughly 100 times slower, which is not practical for screening many pairs. A token is about one residue, so a pair of two 500-residue proteins is about 1,000 tokens. On a shared cluster these needs are requested through Slurm (CPUs, memory, walltime, GPU/GRES); see the [execution guide](docs/user_manual/hpc_submission.md).

## Minimal example

A short walkthrough with expected outputs is in the [minimal example](docs/tutorials/minimal_example.md). It uses the *Xanthomonas citri* 306 genome (NCBI [AE008923.1](https://www.ncbi.nlm.nih.gov/nuccore/AE008923.1), 4,303 ORFs predicted with Pyrodigal) and, from one ORF in the ORF table (right-click, AlphaFold 3...), builds:

- a **homodimer** job (ORF2601, 557 aa, 1,114 residues in the pair): **Add + Predict homodimer**;
- **10 neighbor jobs** (5 upstream and 5 downstream ORFs): **Add + Predict vs 5 neighbors**.

It needs no GPU; the AlphaFold 3 predictions are a separate step. The page lists the expected job tables. The software version is archived at [10.5281/zenodo.24683167](https://doi.org/10.5281/zenodo.24683167).

## Interface gallery

Screenshots from the v2.2 user guide. See the [interface tour](docs/user_manual/interface_tour.md) for the current layout.

| Genome and ORFs | BLAST results |
| --- | --- |
| [![Genome and ORF view](docs/assets/screenshots/legacy-orf-prediction.webp)](docs/assets/screenshots/legacy-orf-prediction.webp) | [![BLAST results view](docs/assets/screenshots/legacy-blast.webp)](docs/assets/screenshots/legacy-blast.webp) |
| **HMM annotation** | **AlphaFold job design** |
| [![HMM annotation view](docs/assets/screenshots/legacy-hmmer.webp)](docs/assets/screenshots/legacy-hmmer.webp) | [![AlphaFold job design view](docs/assets/screenshots/legacy-af3-pairs.webp)](docs/assets/screenshots/legacy-af3-pairs.webp) |

## Install

**Official release v2.10.0:** activate an isolated Python 3.11+ environment and run:

```bash
python -m pip install "ppigfinder[gui,recommended] @ https://github.com/leepusp/ppigfinder/releases/download/v2.10.0/ppigfinder-2.10.0-py3-none-any.whl"
ppigfinder
```

[Release files and checksums](https://github.com/leepusp/ppigfinder/releases/tag/v2.10.0).

**Conda or Mamba** (run from a source checkout):

```bash
git clone https://github.com/leepusp/ppigfinder.git
cd ppigfinder
conda create -n ppigfinder -c conda-forge python=3.11 pip
conda run -n ppigfinder python -m pip install ".[gui,recommended]"
conda run -n ppigfinder ppigfinder
```

Replace `conda` with `mamba` in these commands if you use Mamba. The [installation guide](docs/user_manual/installation.md) also covers the downloadable wheel, the graphical installer and Python virtual environments.

## Documentation

- [User guide](docs/user_manual/complete_guide.md), [minimal example](docs/tutorials/minimal_example.md) and [worked example](docs/tutorials/xanthomonas.md)
- [AlphaFold 3 setup](docs/user_manual/af3_local_installation.md) and [Slurm execution](docs/user_manual/hpc_submission.md)
- [Project status](docs/developer/feature_status.md) and [contributing](CONTRIBUTING.md)

## Citation and license

Cite the software using [CITATION.cff](CITATION.cff). Version 2.10.0 is archived at [10.5281/zenodo.24683167](https://doi.org/10.5281/zenodo.24683167). The [concept DOI](https://doi.org/10.5281/zenodo.24683166) identifies all versions. For reproducibility, cite the version actually used. The workflow is described in the [bioRxiv preprint](https://doi.org/10.64898/2026.08.23.746524). ppigfinder is released under the [MIT License](LICENSE).
