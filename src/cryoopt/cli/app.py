"""Parse CryoOpt commands and report errors to the shell."""

import argparse
import json
import sys
from collections.abc import Sequence
from io import TextIOWrapper

from cryoopt.application.optimization_bundle import OptimizationBundleError
from cryoopt.cli.analyze import run_analyze
from cryoopt.cli.compare import run_compare
from cryoopt.cli.export import run_export
from cryoopt.cli.export_optimization import run_export_optimization
from cryoopt.cli.optimize import run_optimize
from cryoopt.cli.validate import run_validate
from cryoopt.io.diff_json import DiffJsonError
from cryoopt.io.optimization_json import OptimizationJsonError
from cryoopt.io.run_json import RunJsonError
from cryoopt.io.validation_json import ValidationJsonError
from cryoopt.version import RELEASE_NAME


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cryoopt",
        description=f"{RELEASE_NAME} estimates heat loads and cooling margins.",
    )
    parser.add_argument("--version", action="version", version=RELEASE_NAME)
    subcommands = parser.add_subparsers(dest="command", required=True)
    validate = subcommands.add_parser(
        "validate", help="validate a project without analysis"
    )
    validate.add_argument("project", help="path to a project JSON file")
    validate.add_argument(
        "--output", help="also write the validation report atomically"
    )
    validate.add_argument(
        "--compact", action="store_true", help="emit compact machine JSON"
    )
    validate.set_defaults(handler=run_validate)

    analyze = subcommands.add_parser("analyze", help="analyze one project scenario")
    analyze.add_argument("project", help="path to a project JSON file")
    analyze.add_argument("--scenario", help="scenario identifier to analyze")
    analyze.add_argument("--output", help="save the run as JSON")
    analyze.add_argument(
        "--compact", action="store_true", help="emit compact machine JSON"
    )
    analyze.set_defaults(handler=run_analyze)

    compare = subcommands.add_parser("compare", help="compare named project scenarios")
    compare.add_argument("project", help="path to a project JSON file")
    compare.add_argument("--baseline", required=True, help="baseline scenario ID")
    compare.add_argument(
        "--scenario",
        action="append",
        dest="scenarios",
        help="scenario ID to include; repeat to select multiple scenarios",
    )
    compare.add_argument("--output", help="save the scenario differences as JSON")
    compare.add_argument(
        "--compact", action="store_true", help="emit compact machine JSON"
    )
    compare.set_defaults(handler=run_compare)

    export = subcommands.add_parser(
        "export", help="export a saved run or scenario diff"
    )
    export.add_argument("result", help="path to a saved run or scenario diff")
    export.add_argument("--output", required=True, help="new export directory")
    export.add_argument(
        "--figures",
        choices=("none", "png", "svg", "both"),
        default="none",
        help="figure formats for a saved run",
    )
    export.set_defaults(handler=run_export)

    optimize = subcommands.add_parser(
        "optimize", help="evaluate a bounded set of supplied designs"
    )
    optimize.add_argument("problem", help="path to an optimization problem JSON file")
    optimize.add_argument(
        "--project",
        action="append",
        dest="projects",
        required=True,
        help="path to a pinned version-two project; repeat for authored designs",
    )
    optimize.add_argument(
        "--catalog",
        action="append",
        dest="catalogs",
        default=[],
        help="exact pinned bundled catalog JSON; repeat for each required catalog",
    )
    optimize.add_argument("--output", required=True, help="new study directory")
    optimize.set_defaults(handler=run_optimize)

    export_opt = subcommands.add_parser(
        "export-optimization", help="export a saved optimization study"
    )
    export_opt.add_argument("study", help="saved optimization study directory")
    export_opt.add_argument("--output", required=True, help="new export directory")
    export_opt.add_argument(
        "--figures", choices=("none", "png", "svg", "both"), default="none"
    )
    export_opt.add_argument(
        "--pdf", action="store_true", help="include compact PDF report"
    )
    export_opt.set_defaults(handler=run_export_optimization)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    if isinstance(sys.stdout, TextIOWrapper):
        # Redirected Windows output must preserve Unicode project data as UTF-8.
        sys.stdout.reconfigure(encoding="utf-8")
    parser = build_parser()
    arguments = parser.parse_args(argv)
    try:
        return int(arguments.handler(arguments))
    except (
        OSError,
        RunJsonError,
        DiffJsonError,
        ValidationJsonError,
        OptimizationBundleError,
        OptimizationJsonError,
    ) as exc:
        envelope = {
            "status": "output_error",
            "exit_code": 7,
            "error_type": type(exc).__name__,
            "message": str(exc),
        }
        print(json.dumps(envelope, sort_keys=True), file=sys.stdout)
        return 7
    except Exception as exc:  # Top-level crash boundary preserves a non-success exit.
        envelope = {
            "status": "internal_error",
            "exit_code": 10,
            "error_type": type(exc).__name__,
        }
        print(json.dumps(envelope, sort_keys=True), file=sys.stdout)
        return 10


if __name__ == "__main__":
    raise SystemExit(main())
