"""Build a deterministic registry. CI supplies Git blobs, never a publisher checkout."""

import argparse
import json
import os
import sys
from pathlib import Path
from urllib.parse import quote
import subprocess

import httpx
from app.plugins.distribution import Index, Listing, PublisherClaim, Release
from app.plugins.github import GitHub, INDEX_LIMIT, coordinates
from fastapi import HTTPException
from sdk.mcpe_recipe import manifest as pack_recipe
from sdk.mcpe_recipe.publisher import descriptor

SCHEMAS = {"publisher": PublisherClaim, "release": Listing, "index": Index}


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


# Exact immutable source locations for two assets released before the root layout was adopted.
# Keyed by GitHub repository and asset IDs, and used only to verify the tagged source.
ARCHIVED_SOURCE_PATHS = {
    (1478416954, 814400431): "plugins/cloudflare/plugin.yml",
    (1478416954, 814409916): "plugins/client-recipe/plugin.yml",
}


def verify_declarations(github, release, path, data):
    raw, _ = github.read(
        f"/repos/{release.repository}/contents/{quote(path)}?ref={release.commit}",
        accept="application/vnd.github.raw+json", limit=131072)
    doc = descriptor(raw)
    if not doc or (f"{doc['namespace']}/{doc['name']}", doc["version"]) != (release.id, release.version):
        raise ValueError(f"Tagged source YAML and package identity/version differ for {release.tag}")
    manifest = dict(doc["manifest"])
    manifest.update(name=doc["name"], version=doc["version"])
    packed = json.loads(data)
    if manifest.get("kind") == "client.recipe@1":
        expected = pack_recipe({**manifest, "namespace": doc["namespace"]})
    else:
        expected = manifest
        expected["namespace" if manifest.get("point") == "server.setup@1" else "id"] = doc["namespace"]
        if "worker" in doc:
            worker = packed.pop("worker", {})
            suffix = Path(doc["worker"]).suffix
            if worker.get("runtime") != {".py": "python", ".mts": "typescript"}.get(suffix) or not worker:
                raise ValueError("Packed worker runtime differs from the YAML declaration")
        if "guide" in doc:
            contribution, = packed["contributes"]
            if contribution.get("point") != "skill.pack@1" or not isinstance(contribution.pop("instructions", None), str):
                raise ValueError("Expected packed skill guide")
    if packed != expected:
        raise ValueError("Packed manifest declarations differ from tagged YAML")
    return doc


def verified_listing(github, repository, tag, reviewer, trees):
    release, data = github.release(repository, tag)
    _, name = release.id.split("/")
    if tag != f"{name}-v{release.version}":
        raise ValueError("New listings need a plugin-scoped release tag")
    path = ARCHIVED_SOURCE_PATHS.get((release.repository_id, release.asset_id))
    if path is None:
        key = (repository, release.commit)
        if key not in trees:
            trees[key] = github.manifests(repository, release.commit)
        source = trees[key].get(name)
        if source is None:
            raise ValueError(f"Missing plugin YAML one directory below the root at {tag}")
        path = source["path"]
    doc = verify_declarations(github, release, path, data)
    return Listing(**release.model_dump(), status="listed", reviewed_by=reviewer,
                   **{k: doc[k] for k in ("summary", "license", "support")})


def reviewer():
    return Path(__file__).with_name("reviewer").read_text().strip()


def discover(github, url):
    repo, tag = coordinates(url)
    if tag:
        raise ValueError("Enter a public publisher repository")
    options = github.discover(repo)
    if not options:
        raise ValueError("No plugin YAML found one directory below the repository root")
    return repo, options


def updates(github, previous_report=""):
    index = Index.model_validate_json(Path("v1/index.json").read_bytes())
    recorded = {(r.id, r.version) for r in index.entries}
    publishers = sorted({r.repository for r in index.entries if "-v" in r.tag and r.status == "listed"})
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
        for opt in options:
            if opt["digest"] and (opt["id"], opt["version"]) not in recorded:
                print(f"- {repository} · {opt['id']} · {opt['version']}")
    if failed:
        print("\nIncomplete scan. Previously reported versions are retained for these unavailable repositories:")
        for repository in failed:
            print(f"- {repository}")


def prepare(github, url, plugin):
    repository, options = discover(github, url)
    if plugin and not any(o["name"] == plugin for o in options):
        raise ValueError("Selected plugin was not discovered")
    files = records()
    proposed = dict(files)
    trees = {}
    for option in options:
        if plugin and option["name"] != plugin:
            continue
        if not option["digest"]:
            print(f"{option['tag']}: awaiting an immutable package")
            continue
        row = verified_listing(github, repository, option["tag"], reviewer(), trees)
        if (option["id"], option["digest"]) != (row.id, row.digest):
            raise ValueError("Discovered identity or asset changed during resolution")
        path = f"entries/{row.id}/{row.version}.json"
        if path in files:
            old = Listing.model_validate_json(files[path])
            # GitHub can rename or transfer the repository without changing its numeric ID.
            immutable = set(Release.model_fields) - {"repository", "owner_id"}
            if old.model_dump(include=immutable) != row.model_dump(include=immutable):
                raise ValueError(f"Conflicting published origin or bytes: {path}")
            print(f"{row.tag}: already recorded ({old.status})")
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
    proposed["v1/index.json"] = build(proposed, files)
    for path, value in proposed.items():
        if files.get(path) != value:
            dest = Path(path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(value)
            print(path)


def build(files, previous, *, verify=False):
    claims = {}
    entries = []
    trees = {}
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
                with api_client() as client:
                    actual = verified_listing(GitHub(client), row.repository, row.tag, reviewer(), trees)
                if actual.model_dump() != row.model_dump():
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
        directory = Path("schema/v1")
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
                for row in options:
                    status = "published" if row["digest"] else "awaiting immutable package"
                    print(f"{row['id']} {row['version']} — {status}")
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
