# Submit a plugin repository

Paste the public publisher repository in the [submission form](https://github.com/mcpelevator/plugin-registry/issues/new?template=submit-release.yml). For example, enter `mcpelevator/official-plugins`. This is the only field. The registry scans its default branch and reports each plugin, version and publication status on the issue. The same submission works for one plugin, several plugins, and future updates.

## How discovery works

A plugin descriptor is an ordinary YAML file inside an immediate subdirectory of the repository root. Choose the directory name and the filename. Root-level YAML and YAML nested inside a second directory fall outside discovery.

```text
studio/plugin.yml         → io.github.octo-lab/studio
desktop/console.yml       → io.github.octo-lab/console
```

Discovery accepts ordinary `.yml` and `.yaml` files immediately inside top-level folders. It ignores unrelated YAML, hidden paths, symbolic links and deeper descriptors. Plugin names must be unique in a repository. Each YAML can name its Python or TypeScript worker with `worker`, or a skill guide with `guide`. Their paths are relative to the descriptor’s folder. A static recipe can live entirely in YAML.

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

The first six fields identify and describe the plugin. The `manifest` object declares the SDK contribution, setup fields, permissions and dependencies. The gateway reads the referenced source as data and builds the package with its SDK. [Worker example](https://github.com/mcpelevator/official-plugins/blob/main/cloudflare/plugin.yml)

## Publish and submit

1. Create a top-level folder in a public GitHub repository. Add the YAML, any source it names, a license and a support link. The [template](https://github.com/mcpelevator/plugin-template) can create your first folder with `python3 init.py --name studio`.
2. Merge those files into the default branch. Direct installation now works using the repository URL. You can also export an optional offline package using the SDK.
3. Paste the repository URL into the submission form linked above. The discovery job identifies each plugin and its version. A maintainer checks ownership, reviews the code and permissions, then opens a listing PR.
4. After the listing merges, administrators can browse the community directory and approve the reviewed package locally.

## Update

Edit one plugin’s files, increase its own YAML version and merge the change. A trusted repository publishes automatically on the next directory build. Other publishers submit the same URL for review. Previously listed publishers are also checked for updates. A changed package at the same version is rejected. The directory links each reviewed version to its publisher commit. Gateways with source-pin support fetch the manifest and its referenced files at that commit and verify the reviewed package digest. The gateway keeps locally verified versions for rollback. [Maintainer and administrator guide](docs/maintaining.md)
