"""Build a deterministic registry. CI supplies Git blobs, never a publisher checkout."""

import argparse
import json
from pathlib import Path
import subprocess

import httpx
from app.plugins.distribution import Index, Listing, PublisherClaim, Release
from app.plugins.github import GitHub, INDEX_LIMIT, coordinates

SCHEMAS = {"publisher": PublisherClaim, "release": Listing, "index": Index}


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()


def git(*args):
    return subprocess.check_output(["git", *args])


def records(revision=None):
    paths = ("entries", "publishers", "v1/index.json")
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


def build(files, previous, *, verify=False):
    claims = {}
    entries = []
    for path, data in sorted(files.items()):
        if path.startswith("publishers/"):
            claim = PublisherClaim.model_validate_json(data)
            if path != f"publishers/{claim.namespace}.json":
                raise ValueError(f"Publisher path does not match claim: {path}")
            claims[claim.namespace] = claim
    if previous.keys() - files.keys():
        raise ValueError("Retain historical release records and claims. Withdraw by status.")
    for path, data in sorted(files.items()):
        if path.startswith("publishers/") or path == "v1/index.json":
            continue
        row = Listing.model_validate_json(data)
        if path != f"entries/{row.id}/{row.version}.json":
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
                with httpx.Client(timeout=8, trust_env=False) as client:
                    actual, _ = GitHub(client).release(row.repository, row.tag)
                if actual.model_dump() != row.model_dump(include=set(Release.model_fields)):
                    raise ValueError(f"Release bytes, origin or derived metadata differ: {path}")
            old_versions = [Listing.model_validate_json(v) for k, v in previous.items()
                            if k.startswith(f"entries/{row.id}/")]
            if old_versions:
                latest = max(old_versions, key=lambda r: tuple(map(int, r.version.split("."))))
                print(f"{row.id} grants added {sorted(set(row.grants) - set(latest.grants))}; removed {sorted(set(latest.grants) - set(row.grants))}")
        entries.append(row)
    index = Index(schema_version=1, entries=sorted(entries, key=lambda r: (r.id, tuple(map(int, r.version.split("."))))))
    result = encoded(index.model_dump())
    if len(result) > INDEX_LIMIT:
        raise ValueError("Index exceeds the gateway limit")
    return result


def main():
    parser = argparse.ArgumentParser()
    cmd = parser.add_subparsers(dest="action", required=True)
    cmd.add_parser("schemas")
    cmd.add_parser("generate")
    check = cmd.add_parser("check")
    check.add_argument("--base", required=True)
    check.add_argument("--candidate", required=True)
    submit = cmd.add_parser("record")
    submit.add_argument("release_url")
    for field in ("summary", "license", "support", "reviewed-by"):
        submit.add_argument("--" + field, required=True)
    args = parser.parse_args()
    if args.action == "schemas":
        directory = Path("schema/v1")
        directory.mkdir(parents=True, exist_ok=True)
        for name, model in SCHEMAS.items():
            schema = {"$schema": "https://json-schema.org/draft/2020-12/schema", **model.model_json_schema()}
            (directory / (name + ".json")).write_bytes(encoded(schema))
    elif args.action == "record":
        repo, tag = coordinates(args.release_url)
        if not tag:
            parser.error("Supply an exact release URL")
        with httpx.Client(timeout=8) as client:
            release, _ = GitHub(client).release(repo, tag)
        row = Listing(**release.model_dump(), status="listed", summary=args.summary,
                      license=args.license, support=args.support, reviewed_by=args.reviewed_by)
        path = Path("entries") / row.id / (row.version + ".json")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as output:
            output.write(encoded(row.model_dump()))
        print(path)
    elif args.action == "generate":
        files = records()
        # Use committed history for owners who transferred a package since an older release.
        has_head = subprocess.run(["git", "rev-parse", "--verify", "--quiet", "HEAD"],
                                  stdout=subprocess.DEVNULL, check=False).returncode == 0
        previous = records("HEAD") if has_head else {}
        result = build(files, previous)
        Path("v1").mkdir(exist_ok=True)
        Path("v1/index.json").write_bytes(result)
    else:
        files = records(args.candidate)
        result = build(files, records(args.base), verify=True)
        if result != files.get("v1/index.json"):
            raise ValueError("Regenerate v1/index.json")
        print("Validated package metadata, source history and deterministic index")


if __name__ == "__main__":
    main()
