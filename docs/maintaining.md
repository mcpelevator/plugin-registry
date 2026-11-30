# Maintain a plugin registry

## From submission to reviewed listing

1. A publisher submits a repository URL through a GitHub issue or opens a PR with the claim, version record and index. For an issue, inspect the request, create a branch in your own trusted registry checkout, and follow the [self-service PR steps](../CONTRIBUTING.md#prepare-a-listing-pr-yourself) on the publisher's behalf. Link the issue and the listing PR. An issue alone does not publish a listing.
2. Establish who controls the namespace. Check the submitting GitHub account for a personal namespace, or obtain a public confirmation from an organization owner for an organization namespace. For a reverse-domain claim, record independent evidence of control. Compare the numeric owner and repository IDs with GitHub and the existing per-package delegation. Multiple package names can delegate to one repository ID. The publisher repository and registry repository may also have the same ID. The project namespaces `mcpelevator` and `org.mcpelevator` are reserved.
3. Inspect the tagged source, license, support channel and packed JSON, including any embedded executable source. Verify the tag target, asset ID, size and digest. Compare the requested grants, runtime, dependency versions and contribution types with the previous release. A static client recipe renders data. Executable workers and setup commands run with the gateway's OS identity. Record the findings and actual reviewing maintainer in the PR. The listing's `reviewed_by` names the accepting registry reviewer or team.
4. Require **Validate registry** on the proposed change and review its diff. The read-only PR workflow checks out the trusted base branch and reads proposed data through Git blobs. For a new release it resolves the publisher's immutable tag and downloads and inspects the exact asset. Publisher builds and tests belong in the publisher repository. The registry compares its generated index with the proposed index.
5. Merge the reviewed PR. The gateway fetches `v1/index.json` at the registry default branch's resolved commit. The separate Pages workflow publishes the same index and the search interface. For a production check, search the directory for the release, then stage it on a clean gateway and compare its SHA-256 and grants with the entry.

### Updates, transfers and withdrawals

The daily **Find publisher updates** workflow rescans publishers with listed YAML releases and opens or updates one review queue issue. Run it manually from Actions, or run `tools/registry updates` locally. Each new version still requires a listing PR. Keep one historical record per plugin version. For an update, review the new record and compare grants, dependencies and runtime with the old one. For a change of owner or delegated repository, review the claim change separately. Obtain public confirmation from both owners or document the recovery evidence, verify numeric IDs and retain the provenance on all previous release records. A GitHub rename and an ownership transfer have different implications. Numeric IDs help distinguish them.

For a compromised release, preserve the record and digest. Set its status to `withdrawn`, give a reason and a public advisory URL, regenerate the index and merge the reviewed withdrawal. Gateways learn the advisory on refresh. Operators decide how to disable or replace an installed release. [Incident reporting and withdrawal](../SECURITY.md)

The first two immutable releases from `mcpelevator/official-plugins` were built before the one-directory layout was adopted. Their archived manifests are read at their original paths when verifying those two exact assets. Repository discovery and new listings use YAML in immediate subdirectories.

## What each version or digest identifies

| Value | Who chooses or derives it | What it controls |
|---|---|---|
| Plugin version and qualified ID | Publisher, for example `io.github.pacnpal/client-recipe` at `0.1.0` | Release identity, updates and exact plugin dependencies. New release tags have the form `client-recipe-v0.1.0`. |
| Host API requirement | Publisher's SDK-packed manifest, shown as `host_api` in the index | The interface the plugin expects, for example `^1.0.0`. The gateway must support the contribution type and contract. |
| Plugin source commit, owner/repo and release/asset IDs | Registry tool resolves these from the publisher's GitHub release | Provenance for the reviewed version. The source commit belongs to the publisher's repo. |
| Package SHA-256 | Computed from the actual downloaded bytes and checked against the GitHub asset digest | Identifies exactly what was reviewed, staged, approved or retained for rollback. The local approval also binds the grants. |
| Registry schema version and snapshot commit | Registry format and the commit read by the gateway | The meaning of the index fields and the exact reviewed feed used for an installation. |
| Authoring SDK dependency | The publisher's build tooling or template lockfile | Which CLI packs and validates source. Publishers may use another compatible SDK build and test the resulting bytes. |
| Registry verifier revision | Registry maintainers, in `tools/gateway-revision` | Which implementation verifies submissions and generates the published v1 schemas. This is a dependency of the registry tooling. |

### Why the registry currently records a gateway commit

The registry imports `app.plugins.github.GitHub` to verify immutable releases and `app.plugins.distribution` to inspect packed bytes and generate schemas. Those modules use the gateway's contribution-specific parsers. The Python authoring SDK under `backend/sdk` packs plugins and does not export that verifier. The registry wrapper checks out the configured revision, checks its Git identity and uses that revision's frozen backend dependency lock. It runs the inspection CLI without starting a gateway service.

An immutable reference gives two reviews using the same registry base the same parser and schema definitions. Tracking a moving `main` in CI would allow a gateway change to alter the result of an otherwise unchanged submission. Maintaining another implementation in the registry would require keeping two sets of release and permission checks in sync. Plugin compatibility is evaluated against the host API. The public listing format can be implemented by an independent team in any language.

**Decision.** Keep one maintainer-owned verifier revision while the shared verifier ships as gateway source. The author needs only the publisher repository URL for the browser submission. Installing a listed or direct plugin on a gateway does not read `tools/gateway-revision`. An independently versioned distribution that exports both the verifier and its schemas could replace the source checkout. At that point lock the distribution version and its digest, replay the compatibility checks below, and retire the gateway source pin.

The pilot README records the SDK source commit used to reproduce **its historical v0.1.0 bytes**. Copying that commit into another plugin is unnecessary. The template uses the same authoring SDK for its local packing and release workflow. [Publisher template](https://github.com/mcpelevator/plugin-template) · [Pilot source and reproduction steps](https://github.com/mcpelevator/plugin-client-recipe)

A new plugin using an already supported contribution can be reviewed with the existing verifier. A new host contribution such as `exposure.controller@1` needs a gateway that understands that contract and a registry verifier that can inspect it. The host contract and validator upgrade are reviewed once for that capability. A later plugin version using the same supported contract follows the ordinary release process. A publisher can publish an immutable release while those reviews are open. [Exposure controller host change](https://github.com/mcpelevator/mcpelevator/pull/475) · [Corresponding registry verifier change](https://github.com/mcpelevator/plugin-registry/pull/4)

### Upgrade the registry verifier deliberately

Use a separate, tooling-only PR. Select a reviewed gateway commit that contains the required verifier. Review changes to the GitHub resolver, parsers, and backend dependency lock since the previous verifier. Put the full commit in `tools/gateway-revision` when upgrading the verifier. Leave it in place for ordinary plugin version updates.

Regenerate the schemas and index in the registry root, validate the schema fixtures, and inspect the diff.

```sh
tools/registry schemas
tools/registry generate
uv run --no-project --with jsonschema python tools/test_schemas.py
git diff -- schema/v1 v1/index.json
```

Review intentional schema differences. Verify that existing listings still parse and the index is reproducible. To exercise the new release verification path, use an existing known-good immutable release in a disposable fresh registry with its publisher claim. Run `tools/registry record`, generate and commit the index, then run `tools/registry check --base BASE --candidate HEAD` where `BASE` is that registry's commit before the listing. Comparing two commits that already contain the same entry only tests historical checks. Keep the plugin source commit, asset identity and package digest intact. A breaking index-format change belongs in a new schema version.

## Run an independent registry

Start a new Git repository. Copy `tools/`, `schema/`, `site/`, `.github/` and the MIT license and guides. Choose your own CODEOWNERS, reviewer name in `tools/reviewer`, issue-form and guide links, security contact, and Pages URL. Create `entries/` and `publishers/`, then run `tools/registry generate` and commit the resulting `v1/index.json` on the default branch. Git, Python and uv are needed for the reference tools. Pages is optional for gateway discovery.

1. Under **Settings → General → Features**, enable **Issues**. Commit the submission form and its discovery workflow to the default branch. Authors can then use **Issues → New issue → Submit a publisher repository**.
2. Under **Settings → Pages → Build and deployment → Source**, choose **GitHub Actions**. Run **Actions → Publish directory → Run workflow**, selecting the default branch. Open the Pages link and check that `v1/index.json` matches the committed index.
3. Under **Settings → Branches**, add or edit the protection rule for `main`. Enable **Require a pull request before merging**, **Require status checks to pass before merging**, and **Require branches to be up to date before merging**. Select **Validate registry**, apply protection to administrators and save.
4. To enforce independent human review, give a second trusted maintainer **Write** access under **Settings → Collaborators and teams → Add people** for an organization repository. Once the invitation is accepted, edit the `main` rule, select **Require approvals**, choose **1** and save. Keep **Dismiss stale pull request approvals when new commits are pushed** enabled. If you require code-owner approvals, add the reviewers or their write-enabled team to `.github/CODEOWNERS`.
5. Enable private vulnerability reporting from the repository security settings. An incident reporter can then use **Security → Report a vulnerability**. [GitHub branch protection instructions](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/managing-a-branch-protection-rule)

Test by adding the repository under **Settings → Plugins → Add registry** on a clean gateway. Verify the displayed publisher and your registry's reviewer, stage one exact version, and approve it locally. The [pilot publisher's independent index](https://github.com/mcpelevator/plugin-client-recipe/blob/main/v1/index.json) illustrates how different registries can review the same asset.
