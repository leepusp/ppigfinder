# Optional remote connections (SSH/SFTP)

ppigfinder's genome/ORF/PPI features, native AF3 JSON export, AlphaFold Server
manual export and local result analysis **do not require a remote connection**.

The Remote Connections adapter lets users store **non-secret** host profiles,
test an SSH/SFTP session, upload one native AF3 JSON with SHA-256 readback,
and download a single file with checksum verification. This standalone connection dialog does not submit
prediction jobs.

For remote AF3 execution, use **Submit AF3**.
The dedicated workflow supports Slurm resource discovery,
verified bundle transfer, validation, submission, monitoring,
cancellation, recovery and result download. Long lists are split into
several submissions, previous submissions can be reloaded from the local
history, and an optional **Group by size** assigns resources by token size.

See the [Slurm submission guide](hpc_submission.md).

## Prerequisites

- Install ppigfinder with `bash scripts/install_ppigfinder.sh` (or install the
  `paramiko` optional dependency with `pip install -e '.[recommended]'`).
- Have SSH access to a host. SSH agent/key authentication or one-time password
  entry are supported. Interactive two-factor login mechanisms requiring a
  full TTY, ProxyJump/ProxyCommand and GSSAPI are **not yet implemented** in
  the modular Paramiko adapter.
- Trust the remote host key **after checking its fingerprint** using your OS's
  standard `ssh HOST` workflow. The connector rejects unknown/mismatched keys;
  it does not silently accept or create `known_hosts` entries.
- No GPU, AF3 model weights or Slurm are required to test a connection.

## Graphical interface

In the desktop application choose **System → Remote Connections (SSH/SFTP)**.
Select an existing profile or enter a profile name, SSH host alias, optional
username and port (0 uses SSH config), and a private directory below the remote
home. Click **Save profile**.

Click **Test SSH/SFTP**. With *Use SSH agent / keys* enabled, the connector
attempts your standard SSH keys/agent. If the host authenticates with a
password, uncheck that box; the dialog prompts for a password **in memory**,
for this one operation. It is never stored.

Click **Upload AF3 JSON + preview** and select a validated **native** AF3 JSON
(one top-level JSON object). The connector creates a unique, content-addressed
file under the profile's `remote_subdir/inputs/` and reads it back to verify the
full SHA-256 checksum. The preview displays the associated wrapper command.
**This preview is not a submit button**. Never execute it on an HPC login node;
use an approved compute allocation or the dedicated
Submit AF3 workflow.

**Download one result file** accepts a relative path inside the dedicated
project directory (e.g. `results/run1/summary_confidences.json`). It refuses
to overwrite an existing local file. Directory synchronization is not yet
implemented; import downloaded results through ppigfinder's current AF3
results importer when a complete result directory is available.

## Command line example: WSL → HPC

The following uses an **optional** HPC example. Substitute your own remote
host for other users. Run on your **local machine**, not inside an SSH session:

```bash
cd ~/git/ppigfinder
.venv/bin/ppigfinder-remote add \
  --name research-hpc \
  --host research-hpc \
  --user testuser \
  --remote-subdir ppigfinder-runs \
  --af3-wrapper af3

.venv/bin/ppigfinder-remote list

# Password-based SSH; do not put passwords on the command line.
.venv/bin/ppigfinder-remote test research-hpc --ask-password

# Prepare input first, or use an already generated native JSON.
.venv/bin/ppigfinder-remote upload research-hpc \
  --json ~/ppigfinder-tests/af3/test_complex.json \
  --ask-password
```

The upload reports `REMOTE_AF3_UPLOAD=PASS` only after verifying SHA-256, and
prints a **preview** suitable for review in the target site's allocated
execution environment. No inference or queue submission occurs.

To retrieve one **known** file, once it exists:

```bash
.venv/bin/ppigfinder-remote download research-hpc \
  --remote-relative results/experiment1/summary_confidences.json \
  --out ~/ppigfinder-results/summary_confidences.json \
  --ask-password
```

The paths above are examples; do not assume the result exists until an actual
prediction has completed. Remote uploads are restricted to a folder under the
remote user's home, and cannot contain `..`, absolute paths or shell syntax.

## Storage and security

Profiles are written to:

- Linux/WSL: `~/.config/ppigfinder/connections.json` or
  `$XDG_CONFIG_HOME/ppigfinder/connections.json`.
- macOS: the same user-specific XDG default (unless configured otherwise).
- Windows: the current user's `.config/ppigfinder/connections.json` by default.

On POSIX, the directory is mode 0700 and the file is mode 0600. The file stores
only the profile name, host alias, optional username/port, private workspace and
wrapper executable. Passwords, private keys and tokens **cannot** be included
in the saved schema. No settings are saved in the repository.

SSH client identity settings can be supplied by `~/.ssh/config`.
The OpenSSH transport delegates SSH configuration and
authentication to the system client.

The Paramiko fallback has more limited SSH configuration
support. Complex authentication and jump-host configurations
must be validated for the selected transport.

## OpenSSH authentication and troubleshooting

On Linux, WSL and macOS, the Submit AF3 workflow can use
the system OpenSSH client and existing SSH configuration.

Before connecting, verify standard SSH access and the
server fingerprint using the terminal. Unknown or changed
host keys must not be accepted without verification.

Password authentication uses a temporary in-memory
authentication bridge. Passwords are not saved in projects.

If SFTP negotiation fails, verify SSH authentication,
the SFTP subsystem and connection multiplexing.

The SSH master must use ControlMaster=yes without adding
the redundant -M option, which can enable interactive
confirmation mode and prevent non-interactive SFTP channels.

This multiplexing issue was corrected and real remote
Slurm submission was subsequently validated.

## Current limitations

- PBS and LSF execution are not validated.
- Complex authentication and multi-hop configurations
  require environment-specific verification.
- Automatic retry of ambiguous submissions is avoided
  to prevent duplicate jobs.
- Automated AlphaFold Server submission is not implemented.
- Terminal result retrieval has been validated. Scientific
  import through the remote workflow and Group by size on a full real run
  require separate validation.

Remote execution remains optional.
