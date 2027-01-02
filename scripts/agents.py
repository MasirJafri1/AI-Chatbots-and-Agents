"""Discover, scaffold and validate self-contained agent projects."""
import argparse
import ast
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AGENTS = ROOT / "agents"
TEMPLATE = ROOT / "templates" / "agent"
SLUG = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
# Remove each exemption when that legacy agent gains meaningful offline tests.
LEGACY_WITHOUT_TESTS = {
    "github-chat",
    "multi-pdf-chat",
    "research-paper-chat",
    "data-analysis",
    "web-video-summarizer",
    "langgraph-chatbot",
    "invoice-extractor",
    "news-reporter",
    "resume-ats",
    "text-to-sql"
}
IGNORED_DIRS = {".venv", "venv", "__pycache__", ".git", ".pytest_cache"}


def directories():
    return sorted(p for p in AGENTS.iterdir() if p.is_dir() and not p.name.startswith("."))


def metadata(path):
    data = json.loads((path / "agent.json").read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("agent.json must contain a JSON object")
    for key in ("name", "description", "entrypoint"):
        if not isinstance(data.get(key), str) or not data[key].strip():
            raise ValueError(f"agent.json requires nonempty {key}")
    return data


def python_files(path):
    for file in path.rglob("*.py"):
        if not any(part in IGNORED_DIRS for part in file.relative_to(path).parts):
            yield file


def check(path, base=""):
    if not SLUG.fullmatch(path.name):
        raise ValueError("Use a lowercase kebab-case slug")
    for name in ("README.md", "requirements.txt", ".env.example", "agent.json"):
        if not (path / name).is_file():
            raise ValueError(f"Missing {name}")
    data = metadata(path)
    entry = (path / data["entrypoint"]).resolve()
    if not entry.is_relative_to(path.resolve()) or not entry.is_file() or entry.suffix != ".py":
        raise ValueError("entrypoint must be an existing Python file within this agent")
    tests = list((path / "tests").glob("test_*.py"))
    runtime_changed = False
    if base:
        if not re.fullmatch(r"[0-9a-fA-F]{40}", base):
            raise ValueError("Invalid base commit")
        paths = subprocess.check_output(
            ["git", "diff", "--name-only", "--no-renames", "-z", base, "HEAD",
             "--", path.relative_to(ROOT).as_posix()], cwd=ROOT
        ).decode("utf-8").split("\0")
        runtime_changed = any(
            p.endswith((".py", "requirements.txt", "Dockerfile", "docker-compose.yml", "docker-compose.yaml", "docker-compose.prod.yaml"))
            for p in paths if p
        )
    if (path.name not in LEGACY_WITHOUT_TESTS or runtime_changed) and not tests:
        raise ValueError("New agents and changes to existing agent runtime code need offline tests")
    if path.name not in LEGACY_WITHOUT_TESTS:
        sample = TEMPLATE / "tests" / "test_app.py"
        if len(tests) == 1 and sample.is_file() and tests[0].read_bytes() == sample.read_bytes():
            raise ValueError("Replace the scaffold test with meaningful tests for your agent")
    for file in python_files(path):
        ast.parse(file.read_bytes(), filename=str(file))
    print(f"OK {path.name}")


def selected(slug):
    if not SLUG.fullmatch(slug):
        raise ValueError("Use a lowercase kebab-case slug")
    path = AGENTS / slug
    if not path.is_dir():
        raise ValueError(f"Unknown agent: {slug}")
    return path


ENV_NAME = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\s*=")


def _read_env_file(path):
    """Read local .env values for presence checks only; never display them."""
    values = {}
    if not path.is_file():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        match = ENV_NAME.match(line)
        if match:
            values[match.group(1)] = line[match.end():].strip()
    return values


def _has_value(value):
    if value is None:
        return False
    value = str(value).strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        value = value[1:-1].strip()
    return bool(value)


def _is_virtual_environment(path):
    """Return whether path has the standard markers of a Python venv."""
    if not path.is_dir() or not (path / "pyvenv.cfg").is_file():
        return False
    interpreters = (
        path / "bin" / "python",
        path / "bin" / "python3",
        path / "Scripts" / "python.exe",
    )
    return any(interpreter.is_file() for interpreter in interpreters)


def diagnose(path, environ=None, python_version=None):
    """Return diagnostic rows without exposing environment-variable values."""
    environ = os.environ if environ is None else environ
    python_version = sys.version.split()[0] if python_version is None else python_version
    rows = [("Python version", True, python_version)]
    try:
        data = metadata(path)
        rows.append(("Agent manifest", True, "agent.json"))
        entry = (path / data["entrypoint"]).resolve()
        valid_entry = (entry.is_relative_to(path.resolve()) and entry.is_file()
                       and entry.suffix == ".py")
        rows.append(("Agent entrypoint", valid_entry,
                     "entrypoint must be an existing Python file inside the agent"))
    except (OSError, ValueError, json.JSONDecodeError):
        rows.append(("Agent manifest", False, "Invalid or unreadable agent manifest"))
        rows.append(("Agent entrypoint", False, "Cannot validate without a valid manifest"))

    for filename, label in (
        ("README.md", "Agent README"),
        ("requirements.txt", "Requirements file"),
        (".env.example", "Environment example"),
    ):
        rows.append((label, (path / filename).is_file(), filename))

    venvs = [name for name in (".venv", "venv")
             if _is_virtual_environment(path / name)]
    rows.append(("Virtual environment", bool(venvs),
                 ", ".join(venvs) if venvs else "Create one with: python -m venv .venv"))

    example = path / ".env.example"
    if example.is_file():
        names = []
        for line in example.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if line.startswith("export "):
                line = line[7:].lstrip()
            match = ENV_NAME.match(line)
            if match and match.group(1) not in names:
                names.append(match.group(1))
        local_values = _read_env_file(path / ".env")
        for name in names:
            value = environ.get(name)
            configured = _has_value(value) or _has_value(local_values.get(name, ""))
            rows.append((name, configured, "Configured" if configured else "Not configured"))
    return rows


def doctor(slug):
    path = selected(slug)
    rows = diagnose(path)
    failed = False
    print(f"Environment diagnostics for {slug}:")
    fixed_labels = {"Agent manifest", "Agent entrypoint", "Agent README", "Requirements file",
                    "Environment example", "Virtual environment"}
    for label, ok, detail in rows:
        if label == "Python version":
            print(f"- {label}: OK ({detail})")
        elif label in fixed_labels:
            print(f"- {label}: {'OK' if ok else 'Missing'}" +
                  (f" ({detail})" if not ok else ""))
        else:
            print(f"- {label}: {'Configured' if ok else 'Not configured'}")
        failed = failed or not ok

    if failed:
        print("\nNext steps:")
        if any(not ok for label, ok, _ in rows if label in fixed_labels - {"Virtual environment"}):
            print(f"- Restore missing project configuration files in {path}.")
        if not any(ok for label, ok, _ in rows if label == "Virtual environment"):
            print(f"- Create an environment: python -m venv {path / '.venv'}")
        missing_vars = [label for label, ok, _ in rows
                        if label not in fixed_labels | {"Python version"} and not ok]
        if missing_vars:
            print(f"- Configure missing variable(s) in your shell or {path / '.env'}; see .env.example.")
    else:
        print("\nAll checks passed.")
    return 1 if failed else 0


def scaffold(slug, name, description):
    if not SLUG.fullmatch(slug):
        raise ValueError("Use a lowercase kebab-case slug")
    if not name.strip() or not description.strip():
        raise ValueError("Name and description must not be empty")
    dest = AGENTS / slug
    if dest.exists():
        raise ValueError(f"Already exists: {dest}")
    shutil.copytree(TEMPLATE, dest)
    (dest / "agent.json").write_text(json.dumps({
        "name": name, "description": description, "entrypoint": "app.py"
    }, indent=2) + "\n", encoding="utf-8")
    print(f"Created {dest.relative_to(ROOT)}. Replace the scaffold and tests.")


def changed(base):
    all_paths = directories()
    if not base or not re.fullmatch(r"[0-9a-fA-F]{40}", base) or not base.strip("0"):
        return all_paths
    try:
        result = subprocess.check_output(
            ["git", "diff", "--name-only", "--no-renames", "-z", base, "HEAD"],
            cwd=ROOT, stderr=subprocess.DEVNULL,
        )
    except subprocess.CalledProcessError:
        return all_paths
    paths = [p for p in result.decode("utf-8").split("\0") if p]
    if any(p.startswith(("scripts/", "templates/", ".github/workflows/")) for p in paths):
        return all_paths
    slugs = {p.split("/")[1] for p in paths if p.startswith("agents/") and len(p.split("/")) > 2}
    return [p for p in all_paths if p.name in slugs]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list")
    new = sub.add_parser("new")
    new.add_argument("slug")
    new.add_argument("--name", required=True)
    new.add_argument("--description", required=True)
    validate = sub.add_parser("check")
    validate.add_argument("slug", nargs="?")
    validate.add_argument("--base", default="")
    diagnose_parser = sub.add_parser("doctor", help="check an agent environment")
    diagnose_parser.add_argument("slug")
    matrix = sub.add_parser("matrix")
    matrix.add_argument("--base", default="")
    args = parser.parse_args()
    if args.command == "list":
        for path in directories():
            print(f"{path.name}: {metadata(path)['name']}")
    elif args.command == "new":
        scaffold(args.slug, args.name, args.description)
    elif args.command == "check":
        paths = [selected(args.slug)] if args.slug else directories()
        for path in paths:
            check(path, args.base)
    elif args.command == "doctor":
        return doctor(args.slug)
    elif args.command == "matrix":
        paths = changed(args.base)
        for path in paths:
            if not SLUG.fullmatch(path.name):
                raise ValueError(f"Invalid agent slug: {path.name}")
        print(json.dumps([p.name for p in paths]))


if __name__ == "__main__":
    try:
        sys.exit(main() or 0)
    except (ValueError, OSError, SyntaxError, subprocess.CalledProcessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
