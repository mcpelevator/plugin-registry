"""Build a deterministic registry. CI supplies Git blobs, never a publisher checkout."""

import argparse
import json
import os
import sys
from pathlib import Path
import subprocess

import httpx
from app.plugins.distribution import Index as LegacyIndex, RepositoryIndex as Index, RepositoryListing as Listing, PublisherClaim
from app.plugins.github import GitHub, INDEX_LIMIT, coordinates
from fastapi import HTTPException

SCHEMAS = {"publisher": PublisherClaim, "listing": Listing, "index": Index}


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
    paths = ("listings", "publishers", "v2/index.json")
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
    index = Path(paths[2])
    if index.exists():
        files[paths[2]] = index.read_bytes()
    return files


def publisher_packages(github, repository):
    packages = github.folder_packages(repository)
    return {
        identity: Listing(**package.model_dump(), **metadata, status="listed", reviewed_by=reviewer())
        for identity, (package, _, metadata) in packages.items()
    }


def reviewer():
    return Path(__file__).with_name("reviewer").read_text().strip()


def discover(github, url):
    repo, tag = coordinates(url)
    if tag:
        raise ValueError("Enter a public publisher repository")
    options = publisher_packages(github, repo)
    if not options:
        raise ValueError("No plugin YAML found one directory below the repository root")
    return repo, options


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
    publishers = sorted({r.repository for r in index.entries if r.status == "listed"})
    failed = []
    for repository in publishers:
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
            if (row.id, row.version) not in recorded:
                print(f"- {repository} · {row.id} · {row.version}")
    if failed:
        print("\nIncomplete scan. Previously reported versions are retained for these unavailable repositories:")
        for repository in failed:
            print(f"- {repository}")


def prepare(github, url, plugin):
    repository, options = discover(github, url)
    rows = [row for row in options.values() if not plugin or row.id.split("/")[1] == plugin]
    if not rows:
        raise ValueError("Selected plugin was not discovered")
    files = records()
    proposed = dict(files)
    for row in rows:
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
    proposed["v2/index.json"] = build(proposed, files)
    for path, value in proposed.items():
        if files.get(path) != value:
            dest = Path(path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(value)
            print(path)


def build(files, previous, *, verify=False):
    claims = {}
    entries = []
    publishers = {}
    for path, data in sorted(files.items()):
        if path.startswith("publishers/"):
            claim = PublisherClaim.model_validate_json(data)
            if path != f"publishers/{claim.namespace}.json":
                raise ValueError(f"Publisher path does not match claim: {path}")
            claims[claim.namespace] = claim
    if previous.keys() - files.keys():
        raise ValueError("Retain historical release records and claims. Withdraw by status.")
    for path, data in sorted(files.items()):
        if path.startswith("publishers/") or path == "v2/index.json":
            continue
        row = Listing.model_validate_json(data)
        if path != f"listings/{row.id}/{row.version}.json":
            raise ValueError(f"Release path does not match identity: {path}")
        namespace, name = row.id.split("/")
        old = previous.get(path)
        if old:
            prior = Listing.model_validate_json(old)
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
            if verify:
                if row.repository not in publishers:
                    with api_client() as client:
                        publishers[row.repository] = publisher_packages(GitHub(client), row.repository)
                actual = publishers[row.repository].get(row.id)
                if actual != row:
                    raise ValueError(f"Publisher YAML, package bytes or derived metadata differ: {path}")
            old_versions = [Listing.model_validate_json(v) for k, v in previous.items()
                            if k.startswith(f"listings/{row.id}/")]
            if old_versions:
                latest = max(old_versions, key=lambda r: tuple(map(int, r.version.split("."))))
                print(f"{row.id} grants added {sorted(set(row.grants) - set(latest.grants))}; removed {sorted(set(latest.grants) - set(row.grants))}")
        entries.append(row)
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
    check = cmd.add_parser("check")
    check.add_argument("--base", required=True)
    check.add_argument("--candidate", required=True)
    submit = cmd.add_parser("record")
    submit.add_argument("repository")
    submit.add_argument("--plugin", help="Limit the proposed listing to one discovered plugin")
    scan = cmd.add_parser("discover")
    scan.add_argument("repository")
    args = parser.parse_args()
    if args.action == "schemas":
        directory = Path("schema/v2")
        directory.mkdir(parents=True, exist_ok=True)
        for name, model in SCHEMAS.items():
            schema = {"$schema": "https://json-schema.org/draft/2020-12/schema", **model.model_json_schema()}
            (directory / (name + ".json")).write_bytes(encoded(schema))
    elif args.action in ("updates", "record", "discover"):
        with api_client() as client:
            github = GitHub(client)
            if args.action == "updates":
                updates(github, args.previous_report.read_text() if args.previous_report else "")
            elif args.action == "record":
                prepare(github, args.repository, args.plugin)
            else:
                _, options = discover(github, args.repository)
                for row in options.values():
                    print(f"{row.id} {row.version} ({row.path}) — {row.digest}")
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
        result = build(files, records(args.base), verify=True)
        if not any(p.startswith("listings/") for p in files) and "v2/index.json" not in files:
            return
        if result != files.get("v2/index.json"):
            raise ValueError("Regenerate v2/index.json")
        print("Validated package metadata, source history and deterministic index")


if __name__ == "__main__":
    main()
