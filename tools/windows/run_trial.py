"""Set up and exercise a native Windows source copy in a private environment."""

import argparse
import json
import sys
import tempfile
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from tools.windows.trial_commands import TrialStep, trial_steps
from tools.windows.trial_results import (
    environment_for,
    host_record,
    revision_from,
    validate_host,
    write_json,
    write_launchers,
)
from tools.windows.trial_source import copy_source, source_files

ROOT = Path(__file__).resolve().parents[2]


def execute_steps(
    steps: tuple[TrialStep, ...],
    source: Path,
    output: Path,
    environment: dict[str, str],
    run: Callable[..., Any],
) -> tuple[bool, list[dict[str, object]]]:
    records: list[dict[str, object]] = []
    for step in steps:
        print(f"Running {step.name}; see {output / 'logs'}", flush=True)
        record: dict[str, object] = {"name": step.name, "command": list(step.command)}
        records.append(record)
        try:
            result = run(
                list(step.command),
                source,
                environment,
                output / "logs" / f"{step.name}.log",
                timeout=step.timeout,
            )
            record.update(asdict(result))
            passed = (
                result.returncode == 0
                and not result.timed_out
                and result.group_exited_without_cleanup
            )
            if passed and step.report is not None:
                payload = json.loads(step.report.read_text(encoding="utf-8"))
                passed = isinstance(payload, dict) and payload.get("status") == "passed"
                record["report"] = str(step.report)
            record["status"] = "passed" if passed else "failed"
            if not passed:
                return False, records
        except Exception as error:
            record.update(status="failed", error=f"{type(error).__name__}: {error}")
            return False, records
    return True, records


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="New, non-existing results folder")
    parser.add_argument("--cli-only", action="store_true")
    parser.add_argument(
        "--offscreen",
        action="store_true",
        help="Label the desktop check as offscreen, for hosted CI",
    )
    parser.add_argument("--build-bundle", action="store_true")
    parser.add_argument("--source-revision")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print commands without installing or running anything",
    )
    arguments = parser.parse_args(argv)
    output = (
        arguments.output
        or Path(tempfile.gettempdir()) / f"CryoOpt-{uuid.uuid4().hex[:8]}"
    ).resolve()
    try:
        revision = revision_from(ROOT, arguments.source_revision)
        if arguments.build_bundle and revision is None:
            raise ValueError(
                "Build from a Git clone with Git on PATH, a Windows trial archive "
                "with SOURCE_REVISION.txt, or supply --source-revision"
            )
        tested_source = output / "source"
        steps = trial_steps(
            tested_source,
            output,
            sys.executable,
            cli_only=arguments.cli_only,
            build_bundle=arguments.build_bundle,
            offscreen=arguments.offscreen,
            source_revision=revision,
        )
        if output.exists():
            raise ValueError("Results folder already exists; choose a new path")
        if any(
            output.is_relative_to(ROOT / name) for name in ("src", "tools", "schemas")
        ):
            raise ValueError("Results cannot be placed inside the source input folders")
        if arguments.dry_run:
            print(
                json.dumps(
                    {
                        "execution": "not performed",
                        "output": str(output),
                        "steps": [
                            {"name": step.name, "command": list(step.command)}
                            for step in steps
                        ],
                    },
                    indent=2,
                )
            )
            return 0
        validate_host()
    except ValueError as error:
        parser.error(str(error))

    output.mkdir(parents=True, exist_ok=False)
    (output / "logs").mkdir()
    report: dict[str, object] = {
        **host_record(),
        "status": "failed",
        "source": str(ROOT),
        "tested_source": str(tested_source),
        "source_revision": revision,
        "installation": (
            "editable source trial followed by a local wheel for packaging"
            if arguments.build_bundle
            else "editable source trial"
        ),
        "desktop": (
            "not requested"
            if arguments.cli_only
            else "offscreen widgets"
            if arguments.offscreen
            else "native Windows"
        ),
        "manual_acceptance": "not performed",
        "output": str(output),
    }
    try:
        before = copy_source(ROOT, tested_source)
        write_json(
            output / "source-files.json",
            {name: len(data) for name, data in before.items()},
        )
        from tools.desktop.process_groups import run_owned_process

        passed, records = execute_steps(
            steps,
            tested_source,
            output,
            environment_for(output, offscreen=arguments.offscreen),
            run_owned_process,
        )
        report["steps"] = records
        report["source_unchanged"] = before == source_files(tested_source)
        if not report["source_unchanged"]:
            report["error"] = "The tested source changed during the trial"
        if passed and report["source_unchanged"]:
            write_launchers(output, desktop=not arguments.cli_only)
            report["status"] = "passed"
    except Exception as error:
        report["error"] = f"{type(error).__name__}: {error}"
    finally:
        report["finished_utc"] = datetime.now(UTC).isoformat()
        write_json(output / "trial.json", report)
    print(f"Trial {report['status']}. Results: {output}")
    return 0 if report["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
