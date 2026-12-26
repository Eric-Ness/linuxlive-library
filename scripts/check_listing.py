"""Checks the distro folders a change touches, and says which to build or remove.

    python scripts/check_listing.py BASE HEAD [--pr-author LOGIN [--head-ref REF --same-repo]] [--many]
    python scripts/check_listing.py --slug SLUG
    python scripts/check_listing.py --all

BASE and HEAD are commits. Without --many (pull requests) the change must stay
inside one distros/<slug>/ folder, compared with where it branched from BASE;
with --many (a push to main) everything between BASE and HEAD counts. --slug
checks one existing folder (a rebuild by hand); --all checks every folder (the
monthly rebuild). Each touched folder that still exists must
hold linuxlive.yaml, listing.yaml and its art (PNG or JPEG in assets/), and
may hold a boot splash's Plymouth script (text, a .script in assets/), scripts
(text, in scripts/) and files (in files/) its spec names, at most 30 MB in all,
with a valid listing; with --pr-author, the listing's author must be the pull
request's author.

linuxlive.com opens pull requests for people who submit from the site: on a
branch submit/<login>/<slug> in this repository, under the account in
LIBRARY_SITE_SUBMITTERS (default Eric-Ness). Such a pull request (--same-repo,
--head-ref) counts as <login>'s: the listing's author must be <login>, and it
may change only distros/<slug>/. People without a GitHub account sign in to
linuxlive.com with an email address and are named ~<handle> (a GitHub login
never has a ~): their pull requests are on member/<handle>/<slug> and count as
~<handle>'s the same way. Pull requests from forks never count as the site's,
whatever their branch is called.

A distro whose spec runs code of its own (scripts or GitHub repos) is listed,
with every script and repo, in the job summary for the reviewer.

Writes build=<JSON list>, remove=<JSON list> and code=<JSON list> (the distros
with code of their own) to $GITHUB_OUTPUT when set, and prints LISTING OK when
everything passes.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SLUG = re.compile(r"[a-z0-9](?:[a-z0-9-]{1,38})[a-z0-9]")
# Taken by linuxlive's own example distros and the Library's index page.
RESERVED = {"lawn-darts-linux", "testos", "index"}
LICENSES = {"MIT-0", "MIT", "CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0"}
MAX_BYTES = 30 * 1024 * 1024
# linuxlive.com's submissions: a branch submit/<login>/<slug> (see the docstring).
SITE_BRANCH = re.compile(r"submit/([A-Za-z0-9](?:[A-Za-z0-9-]{0,38}))/([a-z0-9][a-z0-9-]*)")
# An email account's handle on linuxlive.com (src/worker/members.js there), without its ~.
MEMBER_BRANCH = re.compile(r"member/([a-z0-9][a-z0-9-]{1,28}[a-z0-9])/([a-z0-9][a-z0-9-]*)")
MAX_SCRIPT_BYTES = 256 * 1024
# A boot splash's Plymouth script (branding.splash, linuxlive v0.9.0); the
# pipeline's own limit. Its images are PNGs in assets/ like the other art.
MAX_SPLASH_SCRIPT_BYTES = 64 * 1024
FIELDS = {"name": 60, "author": 39, "tagline": 100, "about": 600, "credits": 400, "license": 20}
# Optional: the distro's own web site. https, a domain name (not an address or
# localhost), no user@ part; the site's Worker applies the same rule. And the
# site's GitHub repository (owner/name), which linuxlive.com tells about each
# new build; linuxlive-site's scripts/lib/distro-sites.mjs applies the same rule.
OPTIONAL = {"website": 200, "site_repo": 140}
WEBSITE = re.compile(r"https://(?=[^/:]*[A-Za-z])[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+(?::\d{1,5})?(?:/[^\s\"'<>\\]*)?")
SITE_REPO = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9]|-(?=[A-Za-z0-9])){0,38}/(?!\.\.?$)[A-Za-z0-9._-]{1,100}")


def website_problem(value: object) -> str | None:
    """Why a listing's website is refused, or None."""
    if not isinstance(value, str) or not value.strip():
        return "website, when given, must be a web address"
    if len(value) > OPTIONAL["website"]:
        return f"website is {len(value)} characters, at most {OPTIONAL['website']}"
    host = value[len("https://"):].split("/")[0].split(":")[0].lower()
    if not WEBSITE.fullmatch(value) or host == "localhost" or host.endswith(".localhost"):
        return "website must be an https:// address on a domain name, like https://example.org/my-distro"
    return None


def site_repo_problem(value: object, author: object) -> str | None:
    """Why a listing's site_repo is refused, or None. It must be one of the
    author's own repositories, so linuxlive.com never sends its notices to
    someone else's."""
    if not isinstance(value, str) or not SITE_REPO.fullmatch(value):
        return "site_repo must be a GitHub repository as owner/name, like your-github-login/my-distro-site"
    if not isinstance(author, str) or value.split("/")[0].lower() != author.strip().lower():
        return f"site_repo must be a repository of the listing's author ({author}), not of {value.split('/')[0]}"
    return None
MAGIC = {".png": b"\x89PNG\r\n\x1a\n", ".jpg": b"\xff\xd8\xff", ".jpeg": b"\xff\xd8\xff"}


def site_submitters() -> set[str]:
    """The accounts linuxlive.com opens pull requests as, lowercased."""
    names = os.environ.get("LIBRARY_SITE_SUBMITTERS", "Eric-Ness")
    return {n.strip().lower() for n in names.split(",") if n.strip()}


def submitted_for(pr_author: str | None, head_ref: str | None, same_repo: bool) -> tuple[str, str] | None:
    """(login, slug) when linuxlive.com opened this pull request for login, else None."""
    if not pr_author or not head_ref or not same_repo or pr_author.lower() not in site_submitters():
        return None
    if match := SITE_BRANCH.fullmatch(head_ref):
        return (match.group(1), match.group(2))
    if match := MEMBER_BRANCH.fullmatch(head_ref):
        return ("~" + match.group(1), match.group(2))
    return None


def changed(base: str, head: str, since_branch: bool) -> list[str]:
    span = f"{base}...{head}" if since_branch else f"{base}..{head}"
    # -z: without it git quotes and escapes names that are not plain ASCII.
    out = subprocess.run(
        ["git", "-C", str(ROOT), "diff", "--name-only", "--no-renames", "-z", span],
        check=True, capture_output=True, encoding="utf-8",
    ).stdout
    return [path for path in out.split(chr(0)) if path]


def check_folder(slug: str, pr_author: str | None) -> list[str]:
    problems = []
    folder = ROOT / "distros" / slug
    say = lambda msg: problems.append(f"distros/{slug}: {msg}")  # noqa: E731
    if not SLUG.fullmatch(slug):
        say("the folder name must be 3 to 40 lowercase letters, digits and dashes, not starting or ending with a dash")
    if slug in RESERVED:
        say("that name is taken")
    files = [p for p in folder.rglob("*") if not p.is_dir()]
    total = 0
    for p in files:
        rel = p.relative_to(folder).as_posix()
        if p.is_symlink():
            say(f"{rel} is a symbolic link")
            continue
        total += p.stat().st_size
        if rel in ("linuxlive.yaml", "listing.yaml") or rel.startswith("files/"):
            continue
        if rel.startswith("scripts/"):
            data = p.read_bytes()
            if b"\0" in data or len(data) > MAX_SCRIPT_BYTES:
                say(f"{rel}: scripts must be text files of at most {MAX_SCRIPT_BYTES >> 10} KB")
            continue
        suffix = p.suffix.lower()
        if rel.startswith("assets/") and suffix == ".script":
            data = p.read_bytes()
            if b"\0" in data or len(data) > MAX_SPLASH_SCRIPT_BYTES:
                say(f"{rel}: a splash script must be a text file of at most {MAX_SPLASH_SCRIPT_BYTES >> 10} KB")
            continue
        if not rel.startswith("assets/") or suffix not in MAGIC:
            say(f"{rel}: only linuxlive.yaml, listing.yaml, PNG or JPEG files and a splash's .script in assets/, scripts in scripts/ and files in files/ belong here")
        elif not p.read_bytes().startswith(MAGIC[suffix]):
            say(f"{rel} is not really a {suffix[1:].upper()} file")
    if total > MAX_BYTES:
        say(f"the folder holds {total} bytes, more than {MAX_BYTES}")

    try:
        listing = yaml.safe_load((folder / "listing.yaml").read_text(encoding="utf-8"))
    except FileNotFoundError:
        say("listing.yaml is missing")
        listing = None
    except yaml.YAMLError as exc:
        say(f"listing.yaml is not valid YAML: {exc}")
        listing = None
    if listing is not None:
        if not isinstance(listing, dict):
            say("listing.yaml must be a mapping of fields")
        else:
            for key in sorted(set(listing) - set(FIELDS) - set(OPTIONAL)):
                say(f"listing.yaml: unknown field {key!r}")
            if "website" in listing and (why := website_problem(listing["website"])):
                say(f"listing.yaml: {why}")
            if "site_repo" in listing and (why := site_repo_problem(listing["site_repo"], listing.get("author"))):
                say(f"listing.yaml: {why}")
            for key, limit in FIELDS.items():
                value = listing.get(key)
                if not isinstance(value, str) or not value.strip():
                    say(f"listing.yaml: {key} is missing or empty")
                elif len(value) > limit:
                    say(f"listing.yaml: {key} is {len(value)} characters, at most {limit}")
            if listing.get("license") not in LICENSES:
                say(f"listing.yaml: license must be one of {', '.join(sorted(LICENSES))}")
            if pr_author and str(listing.get("author", "")).lower() != pr_author.lower():
                say(f"listing.yaml: author is {listing.get('author')!r}, but the pull request is by {pr_author!r}")

    try:
        spec = yaml.safe_load((folder / "linuxlive.yaml").read_text(encoding="utf-8"))
    except FileNotFoundError:
        say("linuxlive.yaml is missing")
        spec = None
    except yaml.YAMLError as exc:
        say(f"linuxlive.yaml is not valid YAML: {exc}")
        spec = None
    # The full spec check is the pipeline's own, in the build; here only that
    # its art lies inside this folder.
    branding = spec.get("branding") if isinstance(spec, dict) else None
    if isinstance(branding, dict):
        for key in ("wallpaper", "logo"):
            path = branding.get(key)
            if isinstance(path, str):
                target = (folder / path).resolve()
                if not target.is_relative_to(folder.resolve()) or not target.is_file():
                    say(f"linuxlive.yaml: branding.{key} {path!r} is not a file in this folder")
        splash = branding.get("splash")
        if isinstance(splash, dict):
            named = [("branding.splash.script", splash.get("script"))]
            named += [(f"branding.splash.images[{i}]", path) for i, path in enumerate(splash.get("images") if isinstance(splash.get("images"), list) else [])]
            for where, path in named:
                if isinstance(path, str):
                    target = (folder / path).resolve()
                    if not target.is_relative_to(folder.resolve()) or not target.is_file():
                        say(f"linuxlive.yaml: {where} {path!r} is not a file in this folder")
    if isinstance(spec, dict):
        for where, path in spec_paths(spec):
            target = (folder / path).resolve()
            if not target.is_relative_to(folder.resolve()) or not target.is_file():
                say(f"linuxlive.yaml: {where} {path!r} is not a file in this folder")
    return problems


def spec_paths(spec: dict) -> list[tuple[str, str]]:
    """The files a spec's own additions name: files' src and every script."""
    out = []
    for i, entry in enumerate(spec.get("files") or []):
        if isinstance(entry, dict) and isinstance(entry.get("src"), str):
            out.append((f"files[{i}].src", entry["src"]))
    scripts = spec.get("scripts") or {}
    if isinstance(scripts, dict):
        for kind, paths in scripts.items():
            for i, path in enumerate(paths if isinstance(paths, list) else []):
                if isinstance(path, str):
                    out.append((f"scripts.{kind}[{i}]", path))
    return out


def own_code(slug: str) -> list[str]:
    """What a distro runs of its own, for the reviewer: scripts and GitHub repos."""
    try:
        spec = yaml.safe_load((ROOT / "distros" / slug / "linuxlive.yaml").read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return []
    if not isinstance(spec, dict):
        return []
    lines = [f"script ({where.split('[')[0].split('.')[1]}): distros/{slug}/{path}" for where, path in spec_paths(spec) if where.startswith("scripts.")]
    for repo in spec.get("repos") or []:
        if isinstance(repo, dict):
            lines.append(f"repo: {repo.get('url')}/tree/{repo.get('commit')} runs: {repo.get('run')}")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("base", nargs="?")
    parser.add_argument("head", nargs="?")
    parser.add_argument("--slug")
    parser.add_argument("--all", action="store_true", help="every distro folder (the monthly rebuild)")
    parser.add_argument("--pr-author")
    parser.add_argument("--head-ref", help="the pull request's branch")
    parser.add_argument("--same-repo", action="store_true", help="the branch is in this repository, not a fork")
    parser.add_argument("--many", action="store_true", help="allow several folders (a push to main)")
    args = parser.parse_args()

    problems = []
    slugs = set()
    if args.all:
        paths = [f"distros/{d.name}/listing.yaml" for d in sorted((ROOT / "distros").iterdir()) if d.is_dir()]
    elif args.slug:
        paths = [f"distros/{args.slug}/listing.yaml"]
        if not (ROOT / "distros" / args.slug).is_dir():
            problems.append(f"distros/{args.slug}: no such folder")
            paths = []
    elif args.base and args.head:
        paths = changed(args.base, args.head, since_branch=not args.many)
    else:
        parser.error("give BASE and HEAD, or --slug")
    for path in paths:
        parts = path.split("/")
        if len(parts) >= 3 and parts[0] == "distros":
            slugs.add(parts[1])
        elif not args.many:
            problems.append(f"{path}: a pull request may only change files in one distros/<slug>/ folder")
    if not (args.many or args.all) and len(slugs) > 1:
        problems.append(f"one distro per pull request; this one changes {', '.join(sorted(slugs))}")
    pr_author = args.pr_author
    if site := submitted_for(args.pr_author, args.head_ref, args.same_repo):
        pr_author, site_slug = site
        print(f"Submitted from linuxlive.com for {pr_author}")
        if slugs - {site_slug}:
            problems.append(f"the branch {args.head_ref} may only change distros/{site_slug}/")
    build = sorted(s for s in slugs if (ROOT / "distros" / s).is_dir())
    # Removal deletes library/<slug>/ in R2, so only ever a well-formed slug.
    remove = sorted(s for s in slugs - set(build) if SLUG.fullmatch(s))
    for slug in build:
        problems += check_folder(slug, pr_author)

    if problems:
        print("LISTING CHECK FAILED:\n- " + "\n- ".join(problems), file=sys.stderr)
        return 1
    code = {slug: own_code(slug) for slug in build}
    code = {slug: lines for slug, lines in code.items() if lines}
    for slug, lines in code.items():
        print(f"OWN CODE in {slug} (review every line before merging):\n- " + "\n- ".join(lines))
    if os.environ.get("GITHUB_STEP_SUMMARY") and code:
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            for slug, lines in code.items():
                out.write(f"### {slug} runs code of its own\n\nRead every script and repo before merging: they run as root in the build"
                          " and on every computer that installs it.\n\n" + "".join(f"- {line}\n" for line in lines) + "\n")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as out:
            out.write(f"build={json.dumps(build)}\nremove={json.dumps(remove)}\ncode={json.dumps(sorted(code))}\n")
    print(f"LISTING OK (build: {', '.join(build) or 'none'}; remove: {', '.join(remove) or 'none'})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
