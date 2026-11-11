#!/usr/bin/env python3
"""Safely scaffold a GitLab workflow in the current repository."""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import quote, urlsplit

TEMPLATES = Path(__file__).resolve().parents[1] / "templates"
DOCS = {
    "docs/agents/issue-tracker.md": "issue-tracker-gitlab.md",
    "docs/agents/gitlab-workflow.md": "gitlab-workflow.md",
    "docs/agents/triage-labels.md": "triage-labels.md",
    "docs/agents/domain.md": "domain.md",
}
LABELS = {
    "needs-triage": "D9534F", "needs-info": "5BC0DE",
    "ready-for-agent": "428BCA", "ready-for-human": "F0AD4E",
    "wontfix": "777777", "workflow::triage": "D9534F",
    "workflow::in-progress": "34495E", "workflow::review": "E67E22",
    "workflow::done": "27AE60", "type::feature": "1ABC9C",
    "type::bug": "E74C3C", "type::refactor": "9B59B6",
    "type::doc": "95A5A6", "priority::P0": "D9534F",
    "priority::P1": "F0AD4E", "priority::P2": "5BC0DE",
}


def run(*args):
    return subprocess.run(args, text=True, capture_output=True, check=False)


def parse_remote(url):
    match = re.fullmatch(r"(?:[^/@:]+@)?([^/:]+):([^\s]+)", url)
    if "://" not in url and match:
        host, project = match.groups()
    else:
        parsed = urlsplit(url)
        if parsed.scheme not in ("https", "http", "ssh") or not parsed.hostname:
            raise ValueError("Unsupported origin URL")
        try:
            port = parsed.port
        except ValueError:
            raise ValueError("Unsupported origin URL") from None
        host = parsed.hostname + (f":{port}" if port else "")
        project = parsed.path.lstrip("/")
    project = project.removesuffix(".git").strip("/")
    if not re.fullmatch(r"[A-Za-z0-9.-]+(?::[0-9]+)?", host) or not re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)+", project) or any(p in (".", "..") for p in project.split("/")):
        raise ValueError("Unsupported origin URL")
    return host, project


def safe(root, relative):
    path = root / relative
    for part in [path, *path.parents]:
        if part == root:
            break
        if part.is_symlink():
            raise ValueError(f"Symlink in destination: {relative}")
    return path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--skip-labels", action="store_true")
    parser.add_argument("--skip-auth-check", action="store_true")
    parser.add_argument("--default-branch")
    args = parser.parse_args()
    root_result = run("git", "rev-parse", "--show-toplevel")
    if root_result.returncode:
        raise ValueError("Current directory is not a Git repository")
    root = Path(root_result.stdout.strip()).resolve()
    remote = run("git", "remote", "get-url", "origin")
    if remote.returncode:
        raise ValueError("No git remote found for origin")
    host, project = parse_remote(remote.stdout.strip())
    version = run("glab", "--version")
    if version.returncode:
        raise ValueError("glab is unavailable")
    authenticated = False
    if not args.skip_auth_check:
        authenticated = run("glab", "auth", "status", "--hostname", host).returncode == 0
        if not authenticated:
            raise ValueError(f"Authentication failed for {host}; use --skip-labels --skip-auth-check for offline setup")
    if args.skip_auth_check and not args.skip_labels:
        raise ValueError("--skip-auth-check requires --skip-labels")
    api = ["glab", "api", "--hostname", host]
    endpoint = "projects/" + quote(project, safe="")
    branch = args.default_branch
    if not branch:
        ref = run("git", "symbolic-ref", "--quiet", "--short", "refs/remotes/origin/HEAD")
        if ref.returncode == 0 and ref.stdout.strip().startswith("origin/"):
            branch = ref.stdout.strip()[7:]
        elif authenticated:
            info = run(*api, endpoint)
            if info.returncode == 0:
                branch = json.loads(info.stdout).get("default_branch")
    if not branch or run("git", "check-ref-format", "--branch", branch).returncode:
        raise ValueError("Default branch unavailable or invalid; provide --default-branch")
    steering = "AGENTS.md" if (root / "AGENTS.md").exists() or (root / "AGENTS.md").is_symlink() else "CLAUDE.md" if (root / "CLAUDE.md").exists() or (root / "CLAUDE.md").is_symlink() else "AGENTS.md"
    paths = list(DOCS) + ["CHANGELOG.md", "CHANGELOGS.md", "GLOSSARY.md", "GLOSSARY-MAP.md", "docs/adr", "docs/adr/README.md", "docs/adr/0001-record-architecture-decisions.md", steering, ".gitlab-ci.yml"]
    for path in paths:
        destination = safe(root, path)
        if path in ("CHANGELOG.md", "CHANGELOGS.md") and destination.exists() and not destination.is_file():
            raise ValueError(f"{path} is not a regular file")
    print(f"GitLab: {host}/{project}; default branch: {branch}; {version.stdout.strip()}")
    print("CI configuration: " + ("present" if (root / ".gitlab-ci.yml").is_file() else "absent; pipeline not verified"))
    if not args.skip_labels:
        response = run(*api, endpoint + "/labels", "--paginate")
        if response.returncode:
            raise ValueError("Could not query project labels; no labels created")
        existing = {item["name"] for item in json.loads(response.stdout)}
        created = []
        for name, color in LABELS.items():
            if name in existing:
                continue
            response = run(*api, endpoint + "/labels", "--method", "POST", "--raw-field", "name=" + name, "--raw-field", "color=#" + color)
            if response.returncode:
                raise ValueError(f"Label creation failed at {name}; created before failure: {', '.join(created) or 'none'}")
            created.append(name)
        print(f"Labels synced: {len(created)} created, {len(LABELS) - len(created)} already present")
    else:
        print("Remote labels skipped")
    for dest, source in DOCS.items():
        path = safe(root, dest)
        if path.exists():
            print(f"Preserved {dest}")
            continue
        path.parent.mkdir(parents=True, exist_ok=True)
        text = (TEMPLATES / source).read_text().replace("<default-branch>", branch)
        path.write_text(text)
        print(f"Created {dest}")
    changelog = safe(root, "CHANGELOG.md")
    if changelog.exists():
        print("Preserved CHANGELOG.md")
    else:
        changelog.write_text(
            "# 项目变更记录\n\n"
            "记录需求、实现、验证状态、限制及 Issue/PR 链接。\n"
        )
        print("Created CHANGELOG.md")
    legacy_changelog = safe(root, "CHANGELOGS.md")
    if legacy_changelog.exists():
        print("Preserved legacy CHANGELOGS.md; merge unique content into CHANGELOG.md when convenient")
    if not (root / "GLOSSARY.md").exists() and not (root / "GLOSSARY-MAP.md").exists():
        (root / "GLOSSARY.md").write_text((TEMPLATES / "GLOSSARY.template.md").read_text())
    adr = root / "docs/adr"
    adr.mkdir(parents=True, exist_ok=True)
    if not any(adr.iterdir()):
        (adr / "0001-record-architecture-decisions.md").write_text((TEMPLATES / "adr-template.md").read_text())
        (adr / "README.md").write_text("# Architecture Decision Records\n\nRecord key decisions here.\n")
    file = root / steering
    text = file.read_text() if file.exists() else ""
    missing = [dest for dest in DOCS if dest not in text]
    if missing:
        if not re.search(r"^## Agent skills\s*$", text, re.MULTILINE):
            text += "\n\n## Agent skills\n"
        pointers = "\nGitLab workflow references:\n" + "".join(f"- [{Path(p).stem}]({p})\n" for p in missing)
        section = re.search(r"^## Agent skills\s*$", text, re.MULTILINE)
        assert section is not None
        next_section = re.search(r"^## ", text[section.end():], re.MULTILINE)
        position = section.end() + next_section.start() if next_section else len(text)
        text = text[:position].rstrip() + "\n" + pointers + "\n" + text[position:]
        file.write_text(text)
    if not ((root / "GLOSSARY.md").is_file() or (root / "GLOSSARY-MAP.md").is_file()):
        raise ValueError("Glossary or glossary map missing")
    print("Setup complete; existing documents preserved.")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, json.JSONDecodeError, KeyError, TypeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        sys.exit(1)
