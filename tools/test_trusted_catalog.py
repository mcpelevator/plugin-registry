import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from app.plugins.distribution import PinnedListing, PublisherClaim
from trusted_catalog import TrustedRepository, add_history, check_history, validate_policy
from types import SimpleNamespace
from unittest.mock import patch
from contextlib import chdir, redirect_stdout
from io import StringIO
import registry


def registry_inputs():
    row = registry.Listing(id="org.example/sample", version="1.0.0", host_api="^1.0.0",
                           contributions=["client.recipe@1"], grants=[], dependencies={}, runtime="static",
                           repository="example/packages", repository_id=3, owner_id=2, path="sample/plugin.yml",
                           digest="f" * 64, size=123, summary="Sample", license="MIT", support="https://example.org",
                           status="listed", reviewed_by=registry.reviewer())
    files = {
        "v2/index.json": registry.encoded({"schema_version": 2, "entries": [row.model_dump()]}),
        "v2/sources.json": registry.encoded({row.digest: "a" * 40}),
        "publishers/org.example.json": registry.encoded({"namespace": "org.example", "owner_id": 2,
                                                       "packages": {"sample": 3}}),
        "trusted-repositories.json": registry.encoded([{"repository": row.repository, "repository_id": 3,
                                                     "namespace": "org.example", "from_commit": "a" * 40}]),
    }
    return files, row


class TrustedCatalogTest(unittest.TestCase):
    def test_default_branch_is_the_only_publication_step(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)

            def git(*args):
                return subprocess.check_output(["git", "-C", folder, *args], text=True).strip()

            git("init", "-q", "-b", "main")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.org")
            doc = {"namespace": "org.example", "name": "sample", "version": "0.3.0", "summary": "Sample",
                   "license": "MIT", "support": "https://example.org",
                   "manifest": {"kind": "client.recipe@1", "urlField": "url", "credentialField": "token"}}
            manifest = root / "sample/plugin.yml"
            manifest.parent.mkdir()

            def publish(version):
                doc["version"] = version
                manifest.write_text(json.dumps(doc))
                git("add", "sample/plugin.yml")
                git("commit", "-qm", version)
                return git("rev-parse", "HEAD")

            first = publish("0.3.0")
            git("switch", "-qc", "draft")
            publish("0.4.0")
            git("switch", "-q", "main")
            second = publish("0.3.1")
            git("merge", "--no-ff", "-s", "ours", "-qm", "review", "draft")
            tip = git("rev-parse", "HEAD")
            repo = {"full_name": "example/packages", "id": 3, "owner": {"id": 2}}
            claim = PublisherClaim(namespace="org.example", owner_id=2, packages={"sample": 3})
            trust = TrustedRepository(repository=repo["full_name"], repository_id=3, namespace=claim.namespace,
                                      from_commit=first)
            entries = {}
            add_history(entries, trust, claim, repo, root, tip)
            self.assertEqual({r.version: r.commit for r in entries.values()}, {"0.3.0": first, "0.3.1": second})
            published = SimpleNamespace(entries=list(entries.values()))
            with self.assertRaisesRegex(ValueError, "Published history changed"):
                check_history({k: r for k, r in entries.items() if r.version != "0.3.1"}, published)
            entries[("org.example/sample", "0.3.0")].status = "withdrawn"
            add_history(entries, trust, claim, repo, root, tip)
            self.assertEqual(entries[("org.example/sample", "0.3.0")].status, "withdrawn")
            with self.assertRaisesRegex(ValueError, "identity changed"):
                add_history(entries, trust, claim, {**repo, "owner": {"id": 1}}, root, tip)
            doc["manifest"]["urlField"] = "uri"
            changed = publish("0.3.1")
            with self.assertRaisesRegex(ValueError, "Published package changed"):
                add_history(entries, trust, claim, repo, root, changed)
            third = publish("0.3.2")
            add_history(entries, trust, claim, repo, root, third)
            self.assertEqual([r.commit for r in entries.values()], [first, second, third])

            transferred_repo = {**repo, "full_name": "new-owner/packages", "owner": {"id": 4}}
            transferred_claim = claim.model_copy(update={"owner_id": 4})
            fourth = publish("0.3.3")
            add_history(entries, trust, transferred_claim, transferred_repo, root, fourth)
            self.assertEqual([(r.commit, r.owner_id) for r in entries.values()],
                             [(first, 2), (second, 2), (third, 2), (fourth, 4)])

    def test_catalog_requires_active_publishers_to_retain_published_history(self):
        files, row = registry_inputs()
        files["v2/index.json"] = registry.encoded({"schema_version": 2, "entries": []})
        files["v2/sources.json"] = b"{}"
        with tempfile.TemporaryDirectory() as folder:
            def git(*args):
                return subprocess.check_output(["git", "-C", folder, *args], text=True).strip()

            git("init", "-q", "-b", "main")
            git("config", "user.name", "Test")
            git("config", "user.email", "test@example.org")
            git("commit", "-qm", "Start publication", "--allow-empty")
            start = git("rev-parse", "HEAD")
            manifest = Path(folder) / row.path
            manifest.parent.mkdir()
            manifest.write_bytes(registry.encoded({
                "namespace": "org.example", "name": "sample", "version": "1.0.0",
                "summary": "Sample", "license": "MIT", "support": "https://example.org",
                "manifest": {"kind": "client.recipe@1", "urlField": "url", "credentialField": "token"},
            }))
            git("add", row.path)
            git("commit", "-qm", "Publish sample")
            release = git("rev-parse", "HEAD")
            rule = json.loads(files["trusted-repositories.json"])[0]
            files["trusted-repositories.json"] = registry.encoded([{**rule, "from_commit": start}])
            repo = {"full_name": row.repository, "id": row.repository_id, "owner": {"id": row.owner_id}}
            tip = release
            github = SimpleNamespace(repository=lambda name: repo, default_commit=lambda repo: tip)
            with patch.dict(os.environ, {"GIT_CONFIG_COUNT": "1",
                                         "GIT_CONFIG_KEY_0": f"url.{Path(folder).as_uri()}.insteadOf",
                                         "GIT_CONFIG_VALUE_0": f"https://github.com/{row.repository}.git"}):
                previous = registry.PublishedIndex.model_validate_json(registry.catalog(github, files, "c" * 40))
                self.assertEqual([(r.version, r.commit) for r in previous.entries], [("1.0.0", release)])
                tip = start
                with self.assertRaisesRegex(ValueError, "Published history changed"):
                    registry.catalog(github, files, "d" * 40, previous)

    def test_transfer_and_withdrawal_preserve_original_automatic_publication(self):
        files, _ = registry_inputs()
        index = json.loads(files["v2/index.json"])
        row = index["entries"].pop()
        original = PinnedListing(**row, commit="a" * 40, publisher_trusted=True)
        previous = registry.PublishedIndex(schema_version=3, registry_commit="c" * 40, entries=[original])
        files["v2/index.json"] = registry.encoded(index)
        rule = json.loads(files["trusted-repositories.json"])[0]
        repo = {"full_name": rule["repository"], "id": rule["repository_id"], "owner": {"id": row["owner_id"]}}
        claim_path = "publishers/org.example.json"
        claim = json.loads(files[claim_path])
        claim["packages"]["sample"] = 999
        files[claim_path] = registry.encoded(claim)
        with patch('trusted_catalog.git_objects'), patch('trusted_catalog.history', return_value=[rule["from_commit"]]), \
             patch('trusted_catalog.packages_at', return_value={row["id"]: (original, b"", {})}):
            github = SimpleNamespace(repository=lambda name: repo, default_commit=lambda repo: rule["from_commit"])
            out = registry.PublishedIndex.model_validate_json(registry.catalog(github, files, "d" * 40, previous))
            self.assertIn(original, out.entries)
            row.update(status="withdrawn", reason="retired", advisory="https://example.org/advisory")
            index["entries"].append(row)
            files["v2/index.json"] = registry.encoded(index)
            pins = json.loads(files[registry.SOURCE_COMMITS_PATH])
            pins[row["digest"]] = "b" * 40
            files[registry.SOURCE_COMMITS_PATH] = registry.encoded(pins)
            out = registry.PublishedIndex.model_validate_json(registry.catalog(github, files, "d" * 40, previous))
            withdrawal = next(r for r in out.entries if r.digest == original.digest)
            self.assertEqual((withdrawal.commit, withdrawal.status), (original.commit, "withdrawn"))

    def test_ended_trust_returns_publisher_to_manual_review(self):
        files, row = registry_inputs()
        rules = json.loads(files["trusted-repositories.json"])
        rules[0]["through_commit"] = rules[0]["from_commit"]
        files["trusted-repositories.json"] = registry.encoded(rules)
        newer = row.model_copy(update={"version": "9.9.9"})
        output = StringIO()
        with tempfile.TemporaryDirectory() as temp, chdir(temp):
            Path("v2").mkdir()
            Path("v2/index.json").write_bytes(files["v2/index.json"])
            with patch.object(registry, "records", return_value=files), patch.object(registry, "published_catalog", return_value=None), \
                 patch.object(registry, "discover", return_value=("a" * 40, {newer.id: newer})), redirect_stdout(output):
                registry.updates(None)
        self.assertIn(newer.version, output.getvalue())

    def test_recording_an_automatic_release_reuses_its_original_commit(self):
        files, row = registry_inputs()
        files["v2/index.json"] = registry.encoded({"schema_version": 2, "entries": []})
        files["v2/sources.json"] = b"{}"
        original = PinnedListing(**row.model_dump(), commit="a" * 40, publisher_trusted=True)
        with tempfile.TemporaryDirectory() as temp, chdir(temp):
            for path, data in files.items():
                dest = Path(path)
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(data)
            with patch.object(registry, "discover", return_value=("b" * 40, {row.id: row})), \
                 patch.object(registry, "published_catalog", return_value=SimpleNamespace(entries=[original])):
                registry.prepare(None, row.repository, None)
            self.assertEqual(json.loads(Path("v2/sources.json").read_bytes()), {row.digest: original.commit})

    def test_maintainer_can_withdraw_an_automatic_version_after_redelegation(self):
        files, row = registry_inputs()
        files["v2/index.json"] = registry.encoded({"schema_version": 2, "entries": []})
        files["v2/sources.json"] = b"{}"
        files["publishers/org.example.json"] = registry.encoded(
            {"namespace": "org.example", "owner_id": row.owner_id, "packages": {"sample": 999}})
        original = PinnedListing(**row.model_dump(), commit="b" * 40, publisher_trusted=True)
        published = registry.PublishedIndex(schema_version=3, registry_commit="c" * 40, entries=[original])
        github = SimpleNamespace(published_index=lambda name, optional: published.model_dump_json())
        command = ["registry", "withdraw", row.id, row.version, "--reason", "Retired",
                   "--advisory", "https://example.org/advisory"]
        with tempfile.TemporaryDirectory() as temp, chdir(temp), patch.dict(os.environ, GITHUB_REPOSITORY="example/registry"):
            for path, data in files.items():
                dest = Path(path)
                dest.parent.mkdir(exist_ok=True, parents=True)
                dest.write_bytes(data)
            with patch.object(registry, "GitHub", return_value=github), patch("sys.argv", command):
                registry.main()
                proposed = registry.records()
                validated = registry.Index.model_validate_json(registry.build(proposed, files, verify=True))
                withdrawn, = validated.entries
                self.assertEqual((withdrawn.repository_id, withdrawn.status, withdrawn.reason), (3, "withdrawn", "Retired"))
                self.assertEqual(json.loads(proposed["v2/sources.json"]), {row.digest: original.commit})
                self.assertEqual(proposed["publishers/org.example.json"], files["publishers/org.example.json"])
                path = f"listings/{row.id}/{row.version}.json"
                proposed[path] = registry.encoded({**withdrawn.model_dump(), "summary": "Edited summary"})
                with self.assertRaisesRegex(ValueError, "Historical release metadata changed"):
                    registry.build(proposed, files, verify=True)

    def test_stop_trusting_future_releases_preserves_history(self):
        start, end = "a" * 40, "b" * 40
        rule = {"namespace": "org.example", "repository": "example/packages", "repository_id": 3, "from_commit": start}

        def files(rules):
            return {"trusted-repositories.json": json.dumps(rules).encode(), "publishers/org.example.json": b"{}"}

        original, frozen = files([rule]), files([{**rule, "through_commit": end}])
        validate_policy(frozen, original)
        with self.assertRaisesRegex(ValueError, "Retain historical"):
            validate_policy(files([]), original)
        with self.assertRaisesRegex(ValueError, "Retain historical"):
            validate_policy(original, frozen)
