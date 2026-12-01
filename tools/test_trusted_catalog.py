import json
import subprocess
import tempfile
import unittest
from pathlib import Path

from app.plugins.distribution import PublisherClaim
from trusted_catalog import TrustedRepository, add_history, check_history, validate_policy
from types import SimpleNamespace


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
