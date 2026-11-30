# Submit a plugin repository

Paste the public publisher repository in the [submission form](https://github.com/mcpelevator/plugin-registry/issues/new?template=submit-release.yml). For example, enter `mcpelevator/official-plugins`. This is the only field. The registry scans its default branch and reports each plugin, version and publication status on the issue. The same submission works for one plugin, several plugins, and future updates.

## How discovery works

A plugin descriptor is an ordinary YAML file inside an immediate subdirectory of the repository root. Choose the directory name and the filename. Root-level YAML and YAML nested inside a second directory fall outside discovery.

```text
studio/plugin.yml         → io.github.octo-lab/studio
desktop/console.yml       → io.github.octo-lab/console
```

Discovery accepts `.yml` and `.yaml`, skips hidden paths and symlinks, and ignores unrelated YAML mappings. Every plugin needs a unique short name within the repository. Use up to 64 candidate YAML files of up to 128 KiB each, within a combined 2 MiB. Discovery examines up to 1,000 repository releases and requires a complete GitHub tree. Published versions remain available while a newer YAML version awaits release. Duplicate names and malformed descriptors produce a discovery error.

```yaml
namespace: io.github.octo-lab
name: studio
version: 1.0.0
summary: Adds a Studio connection to Add to client.
license: MIT
support: https://github.com/octo-lab/extensions/issues
manifest:
  kind: client.recipe@1
  urlField: url
  credentialField: token
```

YAML supplies all the metadata you author. The contribution-specific manifest defines the plugin behavior, host API, grants and dependencies supported by the SDK. Some static formats derive the grants from their contract. Put worker source or a skill guide alongside the YAML and reference it through the top-level `worker` or `guide` field. A release's numeric GitHub IDs, source commit and digest are calculated by the registry. The registry maintains its own reviewer identity. [Publisher template and examples](https://github.com/mcpelevator/plugin-template)

## Publish your first release

1. Start with an existing public repository you control or choose **Use this template → Create a new repository** in the publisher template.
2. With Git, Python and uv installed, run `python3 init.py --name studio` in the template. Edit the generated YAML. Run `./pack studio`, which writes `dist/studio/plugin.mcpe.json` and prints its digest. Commit your YAML, source, license, tests and lockfile.
3. In the publisher repository go to **Settings → General → Releases**, enable **Enable release immutability**, and save if prompted. This applies to future releases. [GitHub instructions](https://docs.github.com/en/code-security/how-tos/secure-your-supply-chain/establish-provenance-and-integrity/prevent-release-changes)
4. Under **Actions → Publish plugin → Run workflow**, choose the default branch and enter the YAML name, such as `studio`. The template builds at the selected commit, drafts `studio-v1.0.0`, attaches the packed file as `plugin.mcpe.json`, and publishes it. For a manual release, choose that exact source commit and tag and attach the file to the draft before publishing.
5. Submit your repository. You can request discovery before publishing. To list and install a version, the administrator and reviewer need an immutable asset whose bytes stay available after the review. Studio and Console can both release version `1.0.0` in the same repository. Their tags identify them separately.

## What happens after submission

The issue workflow uses the registry's trusted code to discover available versions. A maintainer confirms namespace control, inspects the exact version, and opens or reviews a listing PR. The generated claim binds package names to the publisher's numeric owner and repository IDs. A repository can hold multiple package delegations. Anyone may propose a repository. The proposing account does not acquire ownership by submitting it.

The registry looks up the published asset, checks its size and SHA-256, reads its packed JSON as data, and compares the declared identity, version, runtime and contribution settings with the YAML at the release's exact source commit. This preserves the description, license and support link that belonged to the release even if the default branch has since changed. Any executable worker needs source review. The read-only PR check independently repeats verification of each new entry. A maintainer reviews and merges each version record. [Maintainer walkthrough](docs/maintaining.md)

## Prepare a listing PR yourself

From the root of a trusted checkout of this registry, make a branch. These commands work for any public publisher repo.

```sh
git switch -c list-studio
tools/registry discover octo-lab/extensions
tools/registry record octo-lab/extensions
git diff
git add publishers entries v1/index.json
git commit -m 'List reviewed plugin versions from octo-lab/extensions'
git push -u origin HEAD
```

The record command prepares new claims, one record per published plugin version, and the deterministic index. It skips recorded releases, reports unpublished versions, and refuses a conflicting ownership claim or historical record. To propose just one plugin from a shared repository, add `--plugin studio`. Open a PR to the registry default branch and identify the submitter or public ownership evidence. The maintainer checks permissions, dependencies, affected behavior and source. Installed gateways pick up the listing on their next successful refresh.

## Install, update and recover

An administrator can paste your repository in **Settings → Plugins → Install from GitHub → Find plugins** and choose the plugin and version immediately after publication. A direct installation shows the publisher. A community installation also shows the registry that reviewed the exact release. Stage it, inspect the digest, requested permissions, dependencies and runtime, then approve locally. An executable worker runs with the gateway's OS identity.

To release an update, bump only that plugin's version in YAML, publish it again, then leave the daily registry scan to flag the new version for review. You can resubmit the same URL to request immediate discovery. Installed gateways offer **Check for updates → Review update**. The previous approval stays active while the administrator compares grants and affected Servers. Rollback selects previously verified local bytes. The read-only mount and recovery mode also work offline. [Gateway administrator guide](https://github.com/mcpelevator/mcpelevator#install-and-publish-gateway-plugins)

## Troubleshooting

| Symptom | What to check |
|---|---|
| No plugins discovered | Check the default branch, the file's depth, its YAML fields, and whether the repo is public. |
| Awaiting immutable package | Verify the tag is exactly `<name>-v<version>` and the release contains one uploaded `plugin.mcpe.json`. If a release was published with immutability disabled, publish a new version. |
| Conflicting IDs or unexpected grants | Review the source manifest and packed bytes. Each package name must be unique within the repository. A changed owner needs a separately reviewed transfer. |
| Review or approval fails | Verify the package digest, dependencies, host API and contribution compatibility. Registry review and each gateway's local approval are independent. |
| Compromised release | Follow the [withdrawal procedure](SECURITY.md) and preserve the historical digest. |
