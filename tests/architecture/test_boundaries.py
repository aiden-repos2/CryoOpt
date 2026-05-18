import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "src/cryoopt"
TOOLS = ROOT / "tools"

LAYER_RULES = {
    "foundation": frozenset({"foundation"}),
    "contracts": frozenset({"foundation", "contracts"}),
    "domain": frozenset({"foundation", "domain"}),
    "catalogs": frozenset({"foundation", "contracts", "domain", "catalogs"}),
    "physics": frozenset({"foundation", "domain", "physics"}),
    "analysis": frozenset({"foundation", "contracts", "domain", "physics", "analysis"}),
    # File readers recompute normalized inputs to verify saved runs.
    "io": frozenset({"foundation", "contracts", "domain", "io", "normalization"}),
    "normalization": frozenset({"foundation", "contracts", "domain", "normalization"}),
    "application": frozenset(
        {
            "foundation",
            "contracts",
            "catalogs",
            "domain",
            "io",
            "normalization",
            "physics",
            "analysis",
            "visualization",
            "reporting",
            "application",
        }
    ),
    "visualization": frozenset({"foundation", "contracts", "visualization"}),
    "reporting": frozenset({"foundation", "contracts", "visualization", "reporting"}),
    "gui": frozenset(
        {
            "foundation",
            "contracts",
            "application",
            "io",
            "visualization",
            "reporting",
            "gui",
        }
    ),
    "cli": frozenset({"foundation", "contracts", "io", "application", "cli"}),
}

FOUNDATION_FILES = {
    "immutable.py",
    "json_types.py",
    "constants.py",
    "fingerprint_encoding.py",
    "units.py",
    "validation_limits.py",
    "version.py",
}
ROOT_MODULES = FOUNDATION_FILES | {"__init__.py", "__main__.py"}
DEFERRED_PACKAGES = {
    "cost",
    "optimization",
    "quantum",
}
PROHIBITED_CATCH_ALL_FILES = {
    "common.py",
    "core.py",
    "helpers.py",
    "misc.py",
    "models.py",
    "utils.py",
}


def test_deferred_packages_remain_absent() -> None:
    present = {package for package in DEFERRED_PACKAGES if (SOURCE / package).exists()}
    assert present == set()


def test_every_production_module_has_an_approved_owner() -> None:
    unknown: list[Path] = []
    for path in SOURCE.rglob("*.py"):
        relative = path.relative_to(SOURCE)
        if len(relative.parts) == 1:
            if relative.name not in ROOT_MODULES:
                unknown.append(relative)
        elif relative.parts[0] not in LAYER_RULES:
            unknown.append(relative)
    assert unknown == []


def test_catch_all_module_names_are_absent() -> None:
    present = [
        path.relative_to(SOURCE)
        for path in SOURCE.rglob("*.py")
        if path.name in PROHIBITED_CATCH_ALL_FILES
    ]
    assert present == []


def test_internal_imports_follow_layer_direction() -> None:
    violations: list[str] = []
    for path in SOURCE.rglob("*.py"):
        owner = _layer(path)
        if owner is None:
            continue
        for imported in _imports(path):
            dependency = _imported_layer(imported)
            if dependency is not None and dependency not in LAYER_RULES[owner]:
                detail = f"{owner} imports {dependency} ({imported})"
                violations.append(f"{path.relative_to(ROOT)}: {detail}")
    assert violations == []


def test_third_party_dependencies_stay_with_owners() -> None:
    pydantic_allowed = {"contracts", "application"}
    for path in SOURCE.rglob("*.py"):
        imports = _imports(path)
        owner = _layer(path)
        if any(name == "pydantic" or name.startswith("pydantic.") for name in imports):
            assert owner in pydantic_allowed, path
        if any(name == "pint" or name.startswith("pint.") for name in imports):
            assert path == SOURCE / "units.py"
        if any(
            name == "matplotlib" or name.startswith("matplotlib.") for name in imports
        ):
            assert owner == "visualization", path
        for package, allowed_owner in (
            ("PySide6", "gui"),
            ("plotly", "visualization"),
            ("reportlab", "reporting"),
        ):
            if any(
                name == package or name.startswith(package + ".") for name in imports
            ):
                assert owner == allowed_owner, path


def test_scientific_dependencies_stay_in_physics() -> None:
    scientific = {"numpy", "scipy"}
    for path in SOURCE.rglob("*.py"):
        imports = {name.split(".", maxsplit=1)[0] for name in _imports(path)}
        if imports & scientific:
            assert _layer(path) == "physics", path


def test_deferred_dependencies_are_absent() -> None:
    prohibited = {"pandas", "pymoo"}
    imported_roots = {
        name.split(".", maxsplit=1)[0]
        for path in SOURCE.rglob("*.py")
        for name in _imports(path)
    }
    assert imported_roots.isdisjoint(prohibited)


def test_production_files_remain_below_review_trigger() -> None:
    oversized = [
        path
        for path in SOURCE.rglob("*.py")
        if len(path.read_text().splitlines()) > 300
    ]
    assert oversized == []


def test_tool_files_remain_below_review_trigger() -> None:
    oversized = [
        path for path in TOOLS.glob("*.py") if len(path.read_text().splitlines()) > 300
    ]
    assert oversized == []


def test_contract_fields_avoid_direct_mutable_container_types() -> None:
    prohibited = {"dict", "list", "Mapping", "MutableMapping", "Sequence"}
    violations: list[str] = []
    for path in (SOURCE / "contracts").glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for class_node in (
            node for node in tree.body if isinstance(node, ast.ClassDef)
        ):
            for field in (
                node for node in class_node.body if isinstance(node, ast.AnnAssign)
            ):
                names = {
                    node.id
                    for node in ast.walk(field.annotation)
                    if isinstance(node, ast.Name)
                }
                if names & prohibited:
                    violations.append(
                        f"{path.name}:{class_node.name}:{ast.unparse(field.target)}"
                    )
    assert violations == []


def _imports(path: Path) -> tuple[str, ...]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            names.append(node.module)
    return tuple(names)


def _layer(path: Path) -> str | None:
    relative = path.relative_to(SOURCE)
    if len(relative.parts) == 1:
        return "foundation" if relative.name in FOUNDATION_FILES else None
    return relative.parts[0] if relative.parts[0] in LAYER_RULES else None


def _imported_layer(module: str) -> str | None:
    if not module.startswith("cryoopt."):
        return None
    parts = module.split(".")
    if len(parts) < 2:
        return None
    child = parts[1]
    if child in LAYER_RULES:
        return child
    if f"{child}.py" in FOUNDATION_FILES:
        return "foundation"
    return None
