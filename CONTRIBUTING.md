# Submit a plugin release

**If you already have an immutable GitHub Release with an asset named `plugin.mcpe.json`, [open the submission form](https://github.com/pacnpal/mcpelevator-plugins/issues/new?template=submit-release.yml).** Paste the exact release URL and tell us what the plugin does. A maintainer will prepare or review the listing PR. The same form works for your next version.

A publisher needs a public GitHub repository and a packed plugin. Choosing a gateway Git commit is a registry maintenance task. Compatibility is declared in the plugin's host API contract. [What the version and digest fields mean](docs/maintaining.md#what-each-version-or-digest-identifies)

## Can several plugins live in one repository?

Yes. Use an existing public repository you control, including a shared repository for a team. The template offers a convenient start for a *new* repository. A first-party publisher may also own the registry repository and publish releases there. The submission checker verifies the release and the per-package ownership claim in either case.

For example, a team can keep `plugins/studio/` and `plugins/console/` in one repository. Give each plugin its own qualified ID and source manifest, then assign both package names to the same numeric repository ID in the namespace claim shown below.

```json
{
  "namespace": "io.github.octo-lab",
  "owner_id": 12345,
  "packages": {
    "studio": 67890,
    "console": 67890
  }
}
```

**The v1 limit is one plugin per release.** Publish the selected plugin's packed bytes as `plugin.mcpe.json`. Tags are unique across a Git repository, and v1 requires exactly `vX.Y.Z` matching that plugin's version. The shared repo can publish Studio at `v0.1.0` and Console at `v0.2.0`. A second `v0.1.0` would collide with the first tag. Choose distinct release numbers if you share a repo. Package-prefixed tags and bundles of multiple plugins in one release require a future format change. Use the exact release URL when sharing or submitting a plugin.

## 1. Make your first plugin

1. In the [plugin template](https://github.com/pacnpal/mcpelevator-plugin-template), choose **Use this template → Create a new repository**. Choose your own account or organization and make the repository public. Keep the source, tests, license, support link and future releases there.
2. Clone your repository. Install Python, Git and [uv](https://docs.astral.sh/uv/getting-started/installation/). Run the following from the clone.

   ```sh
   python3 init.py
   # Edit recipe.json, then validate and pack the release asset.
   ./pack
   ```

   The starter creates a static client recipe. In a repository named `octo-lab/mcpelevator-plugin-studio`, its qualified ID would be `io.github.octo-lab/studio`. Its first version is `0.1.0`. Set the recipe's URL and credential-placeholder field names for your client. The pack command writes `plugin.mcpe.json` and prints its SHA-256.
3. Commit and push your source, including `recipe.json`. If you already build a supported plugin with the SDK, use your existing pack command and give its output the same asset filename. The SDK documents pack commands and examples for other contribution types. [SDK authoring guide](https://github.com/pacnpal/mcpelevator/tree/main/backend/sdk)

## 2. Publish the exact bytes

In your publisher repository, open **Settings → General → Releases**, select **Enable release immutability**, and save if prompted. Do this before publishing. The setting applies to future releases. [GitHub's release immutability instructions](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/establish-provenance-and-integrity/prevent-release-changes)

With the template, use **Actions → Publish plugin → Run workflow**, choosing your default branch. The workflow packs the committed source, drafts a release at that commit, uploads `plugin.mcpe.json`, publishes the release and checks immutability. For a manual release, draft the matching `vX.Y.Z` tag at the source commit, attach the packed file, then publish. Use one plugin per release.

Copy the release page URL ending in `/releases/tag/vX.Y.Z`. The number must match the package version exactly. The [pilot release](https://github.com/pacnpal/mcpelevator-plugin-client-recipe/releases/tag/v0.1.0) is a working example. Anyone using a gateway with registry support can now try **Settings → Plugins → Install from GitHub**, even while your community submission is awaiting review.

## 3. Ask for a listing

**Browser submission.** Open the form from your publisher account. Include the release URL, a short directory summary, license, HTTPS support link, plugin ID, and an explanation of its runtime, grants and dependencies. For a personal namespace the owner submits or publicly confirms the first claim. For an organization namespace, an organization owner confirms it. For an existing namespace under another naming convention, provide evidence of control. A maintainer links the listing PR to the request. [Submit a plugin release](https://github.com/pacnpal/mcpelevator-plugins/issues/new?template=submit-release.yml)

**Self-service PR.** Use this route if you want to prepare the listing files yourself. You can skip the issue. Work from the root of a fresh registry fork, separate from your plugin repository.

```sh
gh repo fork pacnpal/mcpelevator-plugins --clone
cd mcpelevator-plugins
git switch -c list-studio-v0.1.0
```

For a first package delegation, obtain the **numeric** owner and repository IDs from your publisher repository. Replace the example coordinates with your own.

```sh
gh api repos/octo-lab/mcpelevator-plugin-studio --jq '{owner_id: .owner.id, repository_id: .id}'
```

Create `publishers/io.github.octo-lab.json` with the following shape. Replace both example numbers with the API results. If your namespace already has a claim, add the package to its existing map and preserve the other packages. An ordinary version update reuses the existing claim.

```json
{
  "namespace": "io.github.octo-lab",
  "owner_id": 12345,
  "packages": {
    "studio": 67890
  }
}
```

Generate a release record from the public asset, then rebuild the index. Replace the release URL, summary, license and support URL. The reviewer field names the registry team responsible for accepting a listing. Maintainers confirm it during PR review.

```sh
tools/registry record https://github.com/octo-lab/mcpelevator-plugin-studio/releases/tag/v0.1.0 \
  --summary 'Adds a Studio client configuration to Add to client.' \
  --license MIT \
  --support https://github.com/octo-lab/mcpelevator-plugin-studio/issues \
  --reviewed-by 'pacnpal/mcpelevator-plugins maintainers'
tools/registry generate
git add publishers/ entries/ v1/index.json
git diff --cached
git commit -m 'List io.github.octo-lab/studio v0.1.0'
git push -u origin HEAD
gh pr create --repo pacnpal/mcpelevator-plugins --base main --web
```

The generator reads the package metadata and GitHub's release, tag and asset data. It writes `entries/<namespace>/<name>/<version>.json`. The generated entry includes the publisher's source commit, owner and repository IDs, release and asset IDs, byte count, SHA-256, host API, contribution types, runtime, grants and exact dependencies. You provide the directory description and support details. Inspect the pilot's [namespace claim](publishers/io.github.pacnpal.json), [release record](entries/io.github.pacnpal/client-recipe/0.1.0.json) and [merged submission](https://github.com/pacnpal/mcpelevator-plugins/pull/2) for a complete example.

## 4. Review and availability

In the PR, explain how to reproduce the packed file, what each grant is for, whether executable code runs, and what changed since the last version. Read-only CI inspects the release bytes as data. Maintainers verify namespace ownership, the source, the asset and the proposed listing. A successful validation checks the submission's data. A maintainer's reviewed merge lists the release.

After merge, the default branch contains the new index. GitHub Pages deploys the searchable directory separately. A gateway administrator can refresh the registry, select the version and stage the exact bytes. They see the publisher and registry reviewer and must approve the displayed digest and grants. A direct install identifies the publisher as its source. [Search the directory](https://pacnpal.github.io/mcpelevator-plugins/) · [Gateway installation and updates](https://github.com/pacnpal/mcpelevator#install-and-publish-gateway-plugins)

## Publishing the next version

1. Keep the same qualified ID and, in a shared repository, choose an unused release tag. Update the version in your manifest, commit your changes, and publish a new immutable release, for example `v0.2.0`. Preserve the earlier tag and asset.
2. Direct installations can discover the new publisher release immediately. For community discovery, submit the new release URL through the form or make another listing PR. Describe new grants, dependencies, runtime or behavior. Each listed version has its own review.
3. Administrators choose **Check for updates → Review update**. The gateway shows the grant changes and affected Servers. The approved version keeps running until the administrator chooses **Approve update**. A retained, verified release is available for rollback, subject to withdrawal and dependency checks.

## If submission stalls

| Symptom | What to check |
|---|---|
| The release cannot be selected | Check that the repository is public, the release is published and immutable, and the tag matches the packed three-part version. Publish a fresh version if immutability was enabled after the original release. |
| Missing asset, size or digest mismatch | Attach the SDK's packed JSON as `plugin.mcpe.json` to the draft before publishing. Use a new version for changed bytes. GitHub's generated source ZIP is a different file. |
| Missing owner or package delegation | Compare the qualified ID and per-package numeric IDs with the claim. A transfer requires a separate ownership review. |
| The index differs in CI | Run `tools/registry generate` from the registry root and commit the resulting `v1/index.json`. |
| Approval fails on the gateway | Verify the host supports the declared contract and contribution, approve required dependency versions, and review the exact digest and grants. |
| An existing release is compromised | Report it privately and follow the [withdrawal procedure](SECURITY.md). Keep the historical listing and digest. |
