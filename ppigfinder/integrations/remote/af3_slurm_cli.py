"""Portable native AF3/Slurm command-line workflow."""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import asdict
from getpass import getpass
from pathlib import Path
import json
import sys

from . import (
    RemoteProfile,
    OpenSSHTransport,
    SSHTransport,
)

from .af3_slurm_remote import RemoteAF3Slurm

from .af3_slurm_local import (
    LocalWorkspace,
    LocalAF3Slurm,
    require_slurm,
)

from ppigfinder.integrations.af3.runner import (
    AF3RunnerConfig,
)

from ppigfinder.structure_prediction.af3_slurm_bundle import (
    AF3SlurmConfig,
    write_af3_slurm_bundle,
)


@contextmanager
def controller_for(args):

    if not args.host:

        if args.user or args.port or args.ask_password:
            raise ValueError(
                "SSH options require --host"
            )

        require_slurm()

        yield LocalAF3Slurm(
            LocalWorkspace(args.workspace)
        )

        return

    profile = RemoteProfile(
        name="cli",
        host=args.host,
        username=args.user,
        port=args.port,
        remote_subdir=args.workspace,
    )

    password = (
        getpass("SSH password: ")
        if args.ask_password else None
    )

    transport_type = (
        OpenSSHTransport
        if OpenSSHTransport.is_available()
        else SSHTransport
    )

    transport = transport_type(
        profile,
        password=password,
    )

    try:

        transport.connect()

        yield RemoteAF3Slurm(transport)

    finally:

        transport.close()


def read_jobs(paths):

    jobs = []

    for path in paths:

        data = json.loads(
            Path(path).expanduser().read_text(
                encoding="utf-8"
            )
        )

        jobs.extend(
            data if isinstance(data, list)
            else [data]
        )

    if not jobs:
        raise ValueError("No prediction jobs supplied")

    return jobs


def parser():

    p = argparse.ArgumentParser(
        description=(
            "Prepare and manage native AF3 predictions "
            "on the current or a remote Slurm cluster."
        )
    )

    p.add_argument(
        "--host",
        default="",
        help="Remote SSH host; omit for Current HPC",
    )

    p.add_argument("--user", default="")
    p.add_argument("--port", type=int, default=0)

    p.add_argument(
        "--ask-password",
        action="store_true",
    )

    p.add_argument(
        "--workspace",
        default="ppigfinder-runs",
        help="HPC workspace relative to the user's home",
    )

    commands = p.add_subparsers(
        dest="action",
        required=True,
    )

    commands.add_parser("resources")

    prepare = commands.add_parser("prepare")

    prepare.add_argument(
        "--json", nargs="+", required=True
    )

    prepare.add_argument(
        "--name", required=True
    )

    prepare.add_argument(
        "--bundle", required=True
    )

    prepare.add_argument(
        "--command", required=True,
        help="AF3 executable or complete command template",
    )

    prepare.add_argument("--model-dir", default="")
    prepare.add_argument("--db-dir", default="")
    prepare.add_argument("--activation", default="")

    prepare.add_argument("--partition", default="")
    prepare.add_argument("--account", default="")
    prepare.add_argument("--qos", default="")

    prepare.add_argument(
        "--cpus", type=int, required=True
    )

    prepare.add_argument(
        "--memory", required=True
    )

    prepare.add_argument(
        "--walltime", required=True
    )

    prepare.add_argument(
        "--gres", required=True
    )

    prepare.add_argument(
        "--jobs-per-task", type=int, default=1
    )

    prepare.add_argument(
        "--max-concurrent", type=int, default=1
    )

    prepare.add_argument(
        "--seeds", nargs="+", type=int
    )

    prepare.add_argument(
        "--disable-templates",
        action="store_true",
    )

    recover = commands.add_parser("recover")
    recover.add_argument("bundle")

    submit = commands.add_parser("submit")
    submit.add_argument("bundle")

    submit.add_argument(
        "--confirm",
        action="store_true",
        required=True,
    )

    status = commands.add_parser("status")
    status.add_argument("job_id")

    download = commands.add_parser("download")
    download.add_argument("bundle")
    download.add_argument("--out", required=True)

    cancel = commands.add_parser("cancel")
    cancel.add_argument("job_id")

    cancel.add_argument(
        "--confirm",
        action="store_true",
        required=True,
    )

    return p


def execute(args, controller):

    if args.action == "resources":

        return {
            "resources": [
                asdict(row)
                for row in controller.resources()
            ]
        }

    if args.action == "prepare":

        remote_root = controller.bundle_path(
            args.name
        )

        runner = AF3RunnerConfig(
            mode="custom",
            custom_command=args.command,
            model_dir=args.model_dir,
            db_dir=args.db_dir,
        )

        resources = AF3SlurmConfig(
            cpus=args.cpus,
            memory=args.memory,
            walltime=args.walltime,
            gres=args.gres,
            partition=args.partition,
            account=args.account,
            qos=args.qos,
            jobs_per_task=args.jobs_per_task,
            max_concurrent=args.max_concurrent,
            activation_script=args.activation,
        )

        bundle = write_af3_slurm_bundle(
            read_jobs(args.json),
            Path(args.bundle).expanduser(),
            remote_root,
            runner,
            resources,
            seeds=args.seeds,
            use_templates=(
                False
                if args.disable_templates
                else None
            ),
        )

        print(
            f"BUNDLE={bundle.root}",
            file=sys.stderr,
        )

        receipt = controller.upload_bundle(
            bundle.root,
            args.name,
        )

        validation = controller.validate(receipt)

        return {
            "status": "PREPARED",
            "bundle": str(bundle.root),
            "receipt": asdict(receipt),
            "validation": validation,
            "submitted": False,
        }

    if args.action == "status":

        return controller.array_status(
            args.job_id
        )

    if args.action == "cancel":

        controller.cancel(
            args.job_id,
            confirm=args.confirm,
        )

        return {
            "job_id": args.job_id,
            "cancellation_requested": True,
        }

    receipt, job_id, attempted = (
        controller.recover_bundle(
            Path(args.bundle).expanduser()
        )
    )

    if args.action == "recover":

        return {
            "receipt": asdict(receipt),
            "job_id": job_id,
            "submission_attempted": attempted,
        }

    if args.action == "submit":

        if attempted:

            raise ValueError(
                "A submission attempt already exists. "
                "Use recover/status and inspect Slurm "
                "before taking further action."
            )

        job_id = controller.submit(
            receipt,
            confirm=args.confirm,
        )

        return {
            "status": "SUBMITTED",
            "job_id": job_id,
            "hpc_experiment": receipt.remote_root,
        }

    if args.action == "download":

        return controller.download_results(
            receipt,
            Path(args.out).expanduser(),
        )

    raise ValueError("Unsupported command")


def main(argv=None):

    args = parser().parse_args(argv)

    try:

        with controller_for(args) as controller:

            result = execute(
                args,
                controller,
            )

    except Exception as exc:

        print(
            f"ERROR: {type(exc).__name__}: {exc}",
            file=sys.stderr,
        )

        return 1

    print(json.dumps(result, indent=2))

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
