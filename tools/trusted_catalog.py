"""Build the published directory from reviewed Git data, without checking out publisher code."""

import subprocess
import tempfile
from typing import Annotated

from app.plugins.blueprints import Namespace, WireModel
from app.plugins.distribution import (
    Commit, Coordinates, Number, PinnedListing, PublishedIndex, PublisherClaim,
    RepositoryIndex, SOURCE_COMMITS_PATH, SourceCommits, TRUSTED_REPOSITORIES_PATH,
)
from app.plugins.github import INDEX_LIMIT, packages_from_tree
from pydantic import Field, TypeAdapter


class TrustedRepository(WireModel):
    repository: Coordinates
    repository_id: Number
    namespace: Namespace
    from_commit: Commit
    through_commit: Commit | None = None


Policy = TypeAdapter(Annotated[list[TrustedRepository], Field(max_length=64)])


def policies(files):
    rules = Policy.validate_json(files.get(TRUSTED_REPOSITORIES_PATH, b"[]"))
    result = {(rule.repository_id, rule.namespace): rule for rule in rules}
    if len(result) != len(rules):
        raise ValueError("Duplicate trusted repository and namespace")
    for rule in rules:
        if f"publishers/{rule.namespace}.json" not in files:
            raise ValueError(f"Verify namespace ownership before trusting {rule.repository}")
    return result


def validate_policy(files, previous):
    current = policies(files)
    for key, old in policies(previous).items():
        new = current.get(key)
        if not new or new.from_commit != old.from_commit or (old.through_commit and new.through_commit != old.through_commit):
            raise ValueError("Retain historical trust ranges. Set through_commit to stop accepting new versions.")


def git_objects(directory, *args):
    return subprocess.check_output(["git", "-C", directory, *args])


def history(directory, start, tip):
    commits = git_objects(directory, "rev-list", "--first-parent", tip).decode().splitlines()
    if start not in commits:
        raise ValueError("The trusted start commit is missing from the default branch's first-parent history")
    return reversed(commits[:commits.index(start) + 1])


def packages_at(directory, repo, commit):
    tree = git_objects(directory, "ls-tree", "-r", "-l", "-z", commit)
    files = {}
    for record in tree.split(b"\0"):
        if not record:
            continue
        metadata, path = record.split(b"\t", 1)
        mode, kind, sha, size = metadata.split()
        if kind == b"blob" and mode in {b"100644", b"100755"}:
            files[path.decode()] = {"sha": sha.decode(), "size": int(size)}

    def read_blob(sha, limit):
        # packages_from_tree checks the size from the Git object database first.
        return git_objects(directory, "cat-file", "blob", sha)

    return packages_from_tree(repo, files, read_blob)


def add_history(entries, rule, claim, repo, directory, tip):
    if (repo["id"], repo["owner"]["id"]) != (rule.repository_id, claim.owner_id):
        raise ValueError(f"Trusted publisher identity changed: {rule.repository}")
    owner = repo["full_name"].split("/")[0].lower()
    if rule.namespace.startswith("io.github.") and rule.namespace != "io.github." + owner:
        raise ValueError("Personal namespace must match the GitHub owner")
    if rule.namespace in {"mcpelevator", "org.mcpelevator"} and claim.owner_id != 363257414:
        raise ValueError("Project namespace is reserved")
    for commit in history(directory, rule.from_commit, tip):
        for identity, (pkg, _, metadata) in packages_at(directory, repo, commit).items():
            namespace, name = identity.split("/")
            if namespace != rule.namespace:
                continue
            if claim.packages.get(name, repo["id"]) != repo["id"]:
                continue  # Prior publications keep their origin. Only the current delegate can add versions.
            key = identity, pkg.version
            old = entries.get(key)
            if old:
                # A reviewed repository transfer keeps its numeric ID and the former owner's pins.
                if old.repository_id != pkg.repository_id:
                    raise ValueError(f"Another publisher owns {identity} {pkg.version}")
                if old.digest != pkg.digest and commit == tip and old.status != "withdrawn":
                    raise ValueError(f"Published package changed at {identity} {pkg.version}; bump the YAML version")
                # A later version bump can recover from an intermediate unversioned edit.
                # The original bytes, commit and withdrawal always win.
                continue
            entries[key] = PinnedListing(**pkg.model_dump(), **metadata, commit=commit, status="listed",
                                         publisher_trusted=True, reviewed_by=f"{repo['full_name']} (trusted publisher)")


def check_history(entries, previous):
    for old in previous.entries:
        row = entries.get((old.id, old.version))
        if (row is None or (row.commit, row.digest, row.owner_id, row.repository_id) !=
                (old.commit, old.digest, old.owner_id, old.repository_id)):
            raise ValueError(f"Published history changed for {old.id} {old.version}; retain its original source")
        if old.status == "withdrawn" and row.status != "withdrawn":
            raise ValueError(f"Withdrawals are permanent: {old.id} {old.version}")


def catalog(github, files, registry_commit, previous=None):
    reviewed = RepositoryIndex.model_validate_json(files["v2/index.json"])
    sources = SourceCommits.model_validate_json(files[SOURCE_COMMITS_PATH]).root
    entries = {(r.id, r.version): PinnedListing(**r.model_dump(), commit=sources[r.digest]) for r in reviewed.entries}
    rules = policies(files).values()
    claims = {rule.namespace: PublisherClaim.model_validate_json(files[f"publishers/{rule.namespace}.json"])
              for rule in rules}
    if previous is not None:
        for old in previous.entries:
            key = old.id, old.version
            row = entries.get(key)
            if row is None and old.publisher_trusted:
                namespace, name = old.id.split("/")
                claim = claims.get(namespace)
                if claim and (claim.owner_id != old.owner_id or
                              claim.packages.get(name, old.repository_id) != old.repository_id):
                    # Replay active grants. Only a reviewed transfer needs its former publisher's row.
                    entries[key] = old
            elif row is not None and row.digest == old.digest:
                # Materializing a withdrawal or manual review retains its first published pin.
                entries[key] = row.model_copy(update={"commit": old.commit})
    for rule in rules:
        claim = claims[rule.namespace]
        repo = github.repository(rule.repository.lower())
        if rule.through_commit and previous is not None and repo["owner"]["id"] != claim.owner_id:
            continue  # A later namespace transfer cannot delegate new releases to the former publisher.
        tip = rule.through_commit or github.default_commit(repo)
        with tempfile.TemporaryDirectory() as directory:
            git_objects(directory, "init", "--bare", "--quiet")
            git_objects(directory, "fetch", "--quiet", "--no-tags", f"https://github.com/{repo['full_name']}.git", tip)
            add_history(entries, rule, claim, repo, directory, tip)
    if previous is not None:
        check_history(entries, previous)
    ordered = sorted(entries.values(), key=lambda row: (row.id, tuple(map(int, row.version.split(".")))))
    index = PublishedIndex(schema_version=3, registry_commit=registry_commit, entries=ordered)
    data = (index.model_dump_json(indent=2) + "\n").encode()
    if len(data) > INDEX_LIMIT:
        raise ValueError("Published directory exceeds the gateway size limit")
    return data
