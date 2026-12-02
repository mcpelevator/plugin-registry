"""Build a deterministic registry. CI supplies Git blobs, never a publisher checkout."""

import argparse
import json
import os
import sys
from pathlib import Path
import subprocess

import httpx
from app.plugins.distribution import (
    PUBLISHED_INDEX_PATH, SOURCE_COMMITS_PATH, TRUSTED_REPOSITORIES_PATH, Index as LegacyIndex, PublishedIndex, PublisherClaim, RepositoryIndex as Index,
    RepositoryListing as Listing, SourceCommits,
)
from app.plugins.github import GitHub, INDEX_LIMIT, coordinates
from fastapi import HTTPException
from trusted_catalog import catalog, policies, validate_policy

SCHEMAS = {"publisher": PublisherClaim, "listing": Listing, "index": Index, "sources": SourceCommits}


def api_client():
    def api_auth(request):
        token = os.getenv("GH_TOKEN")
        if token and request.url.host == "api.github.com":
            request.headers["Authorization"] = "Bearer " + token
    return httpx.Client(timeout=8, trust_env=False, event_hooks={"request": [api_auth]})


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def git(*args):
    return subprocess.check_output(["git", *args])


def records(revision=None):
    paths = ("listings", "publishers", "v2/index.json", SOURCE_COMMITS_PATH, TRUSTED_REPOSITORIES_PATH)
    if revision:
        # No PR code, symlinks, filters, hooks, attributes or submodules run here.
        tree = git("ls-tree", "-r", "-l", "-z", revision, "--", *paths)
        files = {}
        total_size = 0
        for line in tree.split(b"\0"):
            if not line:
                continue
            meta, path = line.split(b"\t", 1)
            mode, kind, oid, size = meta.split()
            if mode != b"100644" or kind != b"blob" or int(size) > INDEX_LIMIT or len(files) >= 4096:
                raise ValueError("Expected bounded ordinary data files")
            total_size += int(size)
            if total_size > 4 * INDEX_LIMIT:
                raise ValueError("Registry inputs exceed the aggregate size limit")
            files[path.decode()] = git("cat-file", "blob", oid)
        return files
    files = {}
    for directory in paths[:2]:
        for p in Path(directory).rglob("*"):
            if p.is_symlink():
                raise ValueError("Registry files must be regular files")
            if p.is_file():
                files[p.as_posix()] = p.read_bytes()
    for path in paths[2:]:
        if Path(path).is_file():
            files[path] = Path(path).read_bytes()
    return files


def publisher_packages(github, repository, commit):
    packages = github.folder_packages(repository, commit=commit)
    return {
        identity: Listing(**package.model_dump(), **metadata, status="listed", reviewed_by=reviewer())
        for identity, (package, _, metadata) in packages.items()
    }


def reviewer():
    return Path(__file__).with_name("reviewer").read_text().strip()


def discover(github, url, commit=None):
    repo, tag = coordinates(url)
    if tag:
        raise ValueError("Enter a public publisher repository")
    if commit is None:
        commit = github.default_commit(github.repository(repo))
    options = publisher_packages(github, repo, commit)
    if not options:
        raise ValueError("No plugin YAML found one directory below the repository root")
    return commit, options


def published_catalog(github, registry=None):
    if registry is None:
        registry = os.environ.get("GITHUB_REPOSITORY") or git("remote", "get-url", "origin").decode().strip()
        registry = registry.removeprefix("git@github.com:").removeprefix("ssh://git@github.com/").removesuffix(".git")
    name, tag = coordinates(registry)
    if tag:
        raise ValueError("Enter a registry repository")
    raw = github.published_index(name, optional=True)
    return PublishedIndex.model_validate_json(raw) if raw is not None else None


def updates(github, previous_report=""):
    path = Path("v2/index.json")
    if path.is_file():
        index = Index.model_validate_json(path.read_bytes())
    elif Path("v1/index.json").is_file():
        # Keep tracking known publishers while their version 2 listings are reviewed.
        index = LegacyIndex.model_validate_json(Path("v1/index.json").read_bytes())
    else:
        return
    recorded = {(r.id, r.version) for r in index.entries}
    rules = policies(records())
    active = {key for key, rule in rules.items() if not rule.through_commit}
    publishers = {r.repository for r in index.entries if r.status == "listed"
                  and (r.repository_id, r.id.split("/")[0]) not in active}
    frozen = [rule for rule in rules.values() if rule.through_commit]
    if frozen:
        publishers.update(rule.repository for rule in frozen)
        published = published_catalog(github)
        if published:
            recorded.update((r.id, r.version) for r in published.entries)
    failed = []
    for repository in sorted(publishers):
        try:
            _, options = discover(github, repository)
        except (ValueError, HTTPException, httpx.HTTPError) as exc:
            print(f"Could not scan {repository}: {exc}", file=sys.stderr)
            failed.append(repository)
            for line in previous_report.splitlines():
                if line.startswith(f"- {repository} · "):
                    print(line)
            continue
        for row in options.values():
            if (row.repository_id, row.id.split("/")[0]) not in active and (row.id, row.version) not in recorded:
                print(f"- {repository} · {row.id} · {row.version}")
    if failed:
        print("\nIncomplete scan. Previously reported versions are retained for these unavailable repositories:")
        for repository in failed:
            print(f"- {repository}")


def prepare(github, url, plugin, commit=None):
    commit, options = discover(github, url, commit)
    rows = [row for row in options.values() if not plugin or row.id.split("/")[1] == plugin]
    if not rows:
        raise ValueError("Selected plugin was not discovered")
    files = records()
    proposed = dict(files)
    commits = SourceCommits.model_validate_json(files.get(SOURCE_COMMITS_PATH, b"{}")).root
    published = published_catalog(github) if policies(files) else None
    by_digest = {r.digest: r for r in published.entries} if published else {}
    for row in rows:
        original = by_digest.get(row.digest)
        if original and (original.id, original.repository_id, original.owner_id) == (row.id, row.repository_id, row.owner_id):
            row = Listing(**{k: getattr(original, k) for k in Listing.model_fields if k != "reviewed_by"},
                          reviewed_by=reviewer())
            commits.setdefault(row.digest, original.commit)
        else:
            commits.setdefault(row.digest, commit)
        path = f"listings/{row.id}/{row.version}.json"
        if path in files:
            old = Listing.model_validate_json(files[path])
            if old.repository_id != row.repository_id or old.digest != row.digest:
                raise ValueError(f"Package changed at an existing version; bump the YAML version: {path}")
            print(f"{row.id} {row.version}: already recorded ({old.status})")
            continue
        namespace, name = row.id.split("/")
        claim_path = f"publishers/{namespace}.json"
        claim = json.loads(proposed[claim_path]) if claim_path in proposed else {
            "namespace": namespace, "owner_id": row.owner_id, "packages": {}}
        if claim["owner_id"] != row.owner_id or claim["packages"].get(name, row.repository_id) != row.repository_id:
            raise ValueError("Existing ownership differs. A reviewed transfer is required.")
        claim["packages"][name] = row.repository_id
        proposed[claim_path] = encoded(claim)
        proposed[path] = encoded(row.model_dump())
    proposed[SOURCE_COMMITS_PATH] = encoded(commits)
    write_proposal(files, proposed)


def published_versions(github):
    index = published_catalog(github)
    return {(row.id, row.version): row for row in index.entries} if index else {}


def withdraw(github, identity, version, reason, advisory):
    original = published_versions(github).get((identity, version))
    if original is None:
        raise ValueError("Select an existing version from the registry's published directory")
    files = records()
    path = f"listings/{original.id}/{original.version}.json"
    row = Listing.model_validate_json(files[path]) if path in files else original
    data = row.model_dump(include=set(Listing.model_fields))
    listing = Listing.model_validate({**data, "status": "withdrawn", "reason": reason, "advisory": advisory})
    commits = SourceCommits.model_validate_json(files[SOURCE_COMMITS_PATH]).root
    if commits.setdefault(listing.digest, original.commit) != original.commit:
        raise ValueError("Retain the original published source when withdrawing a version")
    proposed = {**files, path: encoded(listing.model_dump()), SOURCE_COMMITS_PATH: encoded(commits)}
    write_proposal(files, proposed)


def write_proposal(files, proposed):
    proposed["v2/index.json"] = build(proposed, files)
    for path, value in proposed.items():
        if files.get(path) != value:
            dest = Path(path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(value)
            print(path)


def build(files, previous, *, verify=False):
    validate_policy(files, previous)
    claims = {}
    entries = []
    publishers = {}
    published = None
    commits = SourceCommits.model_validate_json(files.get(SOURCE_COMMITS_PATH, b"{}")).root
    old_commits = SourceCommits.model_validate_json(previous.get(SOURCE_COMMITS_PATH, b"{}")).root
    if any(commits.get(digest) != commit for digest, commit in old_commits.items()):
        raise ValueError("Retain the reviewed source commit for each package digest")
    for path, data in sorted(files.items()):
        if path.startswith("publishers/"):
            claim = PublisherClaim.model_validate_json(data)
            if path != f"publishers/{claim.namespace}.json":
                raise ValueError(f"Publisher path does not match claim: {path}")
            claims[claim.namespace] = claim
    if previous.keys() - files.keys():
        raise ValueError("Retain historical release records and claims. Withdraw by status.")
    for path, data in sorted(files.items()):
        if path.startswith("publishers/") or path in {"v2/index.json", SOURCE_COMMITS_PATH, TRUSTED_REPOSITORIES_PATH}:
            continue
        row = Listing.model_validate_json(data)
        if path != f"listings/{row.id}/{row.version}.json":
            raise ValueError(f"Release path does not match identity: {path}")
        namespace, name = row.id.split("/")
        old = previous.get(path)
        prior = Listing.model_validate_json(old) if old else None
        if prior is None and row.status == "withdrawn" and TRUSTED_REPOSITORIES_PATH in previous:
            if published is None:
                # The validator reads the existing registry deployment independently of the proposed records.
                with api_client() as client:
                    published = published_versions(GitHub(client))
            original = published.get((row.id, row.version))
            if original and original.publisher_trusted and row.reviewed_by == original.reviewed_by:
                if commits.get(row.digest) != original.commit:
                    raise ValueError(f"Historical withdrawal changed its published source: {path}")
                prior = original
        if prior:
            immutable = set(Listing.model_fields) - {"status", "reason", "advisory"}
            if row.model_dump(include=immutable) != prior.model_dump(include=immutable):
                raise ValueError(f"Historical release metadata changed: {path}")
            if prior.status == "withdrawn" and row.status != "withdrawn":
                raise ValueError(f"Withdrawals are permanent: {path}")
        else:
            claim = claims.get(namespace)
            if not claim or (claim.owner_id, claim.packages.get(name)) != (row.owner_id, row.repository_id):
                raise ValueError(f"Missing owner or package delegation: {path}")
            owner = row.repository.split("/")[0].lower()
            if namespace.startswith("io.github.") and namespace != "io.github." + owner:
                raise ValueError("Personal namespace must match the GitHub owner")
            if namespace in {"org.mcpelevator", "mcpelevator"} and row.owner_id != 363257414:
                raise ValueError("Project namespace is reserved")
            old_versions = [Listing.model_validate_json(v) for k, v in previous.items()
                            if k.startswith(f"listings/{row.id}/")]
            if old_versions:
                latest = max(old_versions, key=lambda r: tuple(map(int, r.version.split("."))))
                print(f"{row.id} grants added {sorted(set(row.grants) - set(latest.grants))}; removed {sorted(set(latest.grants) - set(row.grants))}")
        if row.digest not in commits:
            raise ValueError(f"Missing reviewed source commit: {path}")
        if verify and (prior is None or (old and row.digest not in old_commits)):
            key = row.repository, commits[row.digest]
            if key not in publishers:
                with api_client() as client:
                    publishers[key] = publisher_packages(GitHub(client), *key)
            actual = publishers[key].get(row.id)
            # Status, advisories and reviewer belong to the registry.
            local_fields = {"status", "reason", "advisory"}
            if old:
                local_fields.add("reviewed_by")
            if actual is None or actual.model_dump(exclude=local_fields) != row.model_dump(exclude=local_fields):
                raise ValueError(f"Publisher YAML, package bytes or derived metadata differ: {path}")
        entries.append(row)
    if set(commits) != {row.digest for row in entries}:
        raise ValueError("Source commits must correspond to listed package digests")
    index = Index(schema_version=2, entries=sorted(entries, key=lambda r: (r.id, tuple(map(int, r.version.split("."))))))
    result = encoded(index.model_dump())
    if len(result) > INDEX_LIMIT:
        raise ValueError("Index exceeds the gateway limit")
    return result


def main():
    parser = argparse.ArgumentParser()
    cmd = parser.add_subparsers(dest="action", required=True)
    scan_updates = cmd.add_parser("updates")
    scan_updates.add_argument("--previous-report", type=Path)
    cmd.add_parser("schemas")
    cmd.add_parser("generate")
    publish = cmd.add_parser("publish")
    publish.add_argument("registry", help="Registry repository that serves this directory")
    check = cmd.add_parser("check")
    check.add_argument("--base", required=True)
    check.add_argument("--candidate", required=True)
    submit = cmd.add_parser("record")
    submit.add_argument("repository")
    submit.add_argument("--commit", help="Review a specific full publisher commit SHA")
    submit.add_argument("--plugin", help="Limit the proposed listing to one discovered plugin")
    withdrawal = cmd.add_parser("withdraw", help="Propose withdrawal of an exact published version")
    withdrawal.add_argument("identity")
    withdrawal.add_argument("version")
    withdrawal.add_argument("--reason", required=True)
    withdrawal.add_argument("--advisory", required=True)
    scan = cmd.add_parser("discover")
    scan.add_argument("repository")
    args = parser.parse_args()
    if args.action == "schemas":
        directory = Path("schema/v2")
        directory.mkdir(parents=True, exist_ok=True)
        for name, model in SCHEMAS.items():
            schema = {"$schema": "https://json-schema.org/draft/2020-12/schema", **model.model_json_schema()}
            (directory / (name + ".json")).write_bytes(encoded(schema))
    elif args.action in ("updates", "record", "discover", "withdraw"):
        with api_client() as client:
            github = GitHub(client)
            if args.action == "updates":
                updates(github, args.previous_report.read_text() if args.previous_report else "")
            elif args.action == "withdraw":
                withdraw(github, args.identity, args.version, args.reason, args.advisory)
            elif args.action == "record":
                prepare(github, args.repository, args.plugin, args.commit)
            else:
                _, options = discover(github, args.repository)
                for row in options.values():
                    print(f"{row.id} {row.version} ({row.path}) — {row.digest}")
    elif args.action == "publish":
        files = records("HEAD")
        if build(files, files) != files["v2/index.json"]:
            raise ValueError("Regenerate v2/index.json")
        with api_client() as client:
            github = GitHub(client)
            previous = published_catalog(github, args.registry)
            data = catalog(github, files, git("rev-parse", "HEAD").decode().strip(), previous)
        output = Path("site") / PUBLISHED_INDEX_PATH
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_bytes(data)
    elif args.action == "generate":
        files = records()
        # Use committed history for owners who transferred a package since an older release.
        has_head = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "HEAD"],
                                  stdout=subprocess.DEVNULL, check=False).returncode == 0
        previous = records("HEAD") if has_head else {}
        result = build(files, previous)
        Path("v2").mkdir(exist_ok=True)
        Path("v2/index.json").write_bytes(result)
    else:
        if git("diff", "--name-only", args.base, args.candidate, "--", "entries", "v1", "schema/v1"):
            raise ValueError("The version 1 archive is read-only. Submit version 2 listings.")
        files = records(args.candidate)
        previous = records(args.base)
        result = build(files, previous, verify=True)
        if not any(p.startswith("listings/") for p in files) and "v2/index.json" not in files:
            return
        if result != files.get("v2/index.json"):
            raise ValueError("Regenerate v2/index.json")
        if TRUSTED_REPOSITORIES_PATH in files and files != previous:
            with api_client() as client:
                github = GitHub(client)
                catalog(github, files, git("rev-parse", args.candidate).decode().strip(), published_catalog(github))
        print("Validated package metadata, source history and deterministic index")


if __name__ == "__main__":
    main()
