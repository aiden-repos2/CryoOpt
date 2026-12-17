"""Explicit commands for a fresh Windows source trial."""

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class TrialStep:
    name: str
    command: tuple[str, ...]
    timeout: float
    report: Path | None = None


def trial_steps(
    source: Path,
    output: Path,
    bootstrap_python: str,
    *,
    cli_only: bool = False,
    build_bundle: bool = False,
    offscreen: bool = False,
    source_revision: str | None = None,
) -> tuple[TrialStep, ...]:
    if cli_only and build_bundle:
        raise ValueError("A desktop bundle requires the desktop trial")
    python = str(output / "environment/Scripts/python.exe")
    extras = ["desktop"] if not cli_only else []
    if build_bundle:
        extras.extend(("desktop-build", "dev"))
    install = str(source) + (f"[{','.join(extras)}]" if extras else "")
    # These versions match the bundled third-party notice manifests.
    pins = ("PySide6==6.11.2", "plotly==7.0.0") if build_bundle else ()
    steps = [
        TrialStep(
            "create-environment",
            (bootstrap_python, "-m", "venv", str(output / "environment")),
            120,
        ),
        TrialStep(
            "install",
            (python, "-m", "pip", "install", *pins, "--editable", install),
            1200,
        ),
        TrialStep("dependency-check", (python, "-m", "pip", "check"), 120),
        TrialStep("dependencies", (python, "-m", "pip", "list", "--format=json"), 120),
        TrialStep(
            "cli",
            (
                python,
                str(source / "tools/smoke_installed_package.py"),
                "--report",
                str(output / "cli.json"),
                "--run-file",
                str(output / "analysis-run.json"),
                "--export-bundle",
                str(output / "cli-export"),
                "--cell-id",
                "windows-source-trial",
            ),
            240,
            output / "cli.json",
        ),
    ]
    if source_revision:
        cli = steps[-1]
        steps[-1] = TrialStep(
            cli.name,
            (*cli.command, "--source-revision", source_revision),
            cli.timeout,
            cli.report,
        )
    if not cli_only:
        steps.append(
            TrialStep(
                "source-desktop",
                (
                    python,
                    "-m",
                    "tools.desktop.smoke_runtime",
                    "--output",
                    str(output / "source-desktop"),
                ),
                240,
                output / "source-desktop/smoke.json",
            )
        )
    if build_bundle:
        # Installing a path directly leaves its absolute URL in frozen metadata.
        wheels = str(output / "wheels")
        steps.append(
            TrialStep(
                "build-wheel",
                (python, "-m", "build", "--wheel", "--outdir", wheels),
                600,
            )
        )
        steps.append(
            TrialStep(
                "install-wheel",
                (
                    python,
                    "-m",
                    "pip",
                    "install",
                    "--no-index",
                    "--no-deps",
                    "--force-reinstall",
                    "--find-links",
                    wheels,
                    "cryoopt",
                ),
                120,
            )
        )
        command = [
            python,
            "-m",
            "tools.desktop.build",
            "--output",
            str(output / "build"),
            "--exploratory",
        ]
        if source_revision:
            command.extend(("--source-revision", source_revision))
        steps.append(TrialStep("build-bundle", tuple(command), 2400))
        for name, module in (
            ("bundle", "verify_bundle"),
            ("recovery", "verify_recovery"),
        ):
            command = [
                python,
                "-m",
                f"tools.desktop.{module}",
                "--bundle",
                str(output / "build/dist/CryoOpt"),
                "--output",
                str(output / name),
            ]
            if offscreen:
                command.extend(("--qt-platform", "offscreen"))
            steps.append(
                TrialStep(
                    name, tuple(command), 600, output / name / "verification.json"
                )
            )
    return tuple(steps)
