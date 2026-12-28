"""Discover, scaffold and validate self-contained agent projects."""
import argparse
import ast
import json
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
    "resume-reviewer",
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
    elif args.command == "matrix":
        paths = changed(args.base)
        for path in paths:
            if not SLUG.fullmatch(path.name):
                raise ValueError(f"Invalid agent slug: {path.name}")
        print(json.dumps([p.name for p in paths]))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, SyntaxError, subprocess.CalledProcessError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
