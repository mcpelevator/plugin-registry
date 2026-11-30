# mcpelevator community plugins

Each listing is a review of one immutable plugin release. The publisher owns the source, license, issues, and release assets. The registry records who reviewed the release and what bytes they reviewed. The gateway administrator approves those bytes and their requested permissions locally.

**Publish a plugin.** Put a YAML manifest in a second-level directory of your public repository, such as `plugins/studio/plugin.yml`. You can publish several plugins at the same version using independent tags. Paste the repository URL in the submission form. The registry discovers each plugin and checks its immutable release. [Submit a repository](https://github.com/mcpelevator/plugin-registry/issues/new?template=submit-release.yml) · [Author walkthrough](CONTRIBUTING.md) · [Publisher template](https://github.com/mcpelevator/plugin-template)

**Install a plugin.** Open **Settings → Plugins → Browse registries**, or choose **Install from GitHub** for a direct publisher release. Choose **Check for updates → Review update → Approve update** for an installed plugin. [Search the directory](https://mcpelevator.github.io/plugin-registry/) · [Installation and recovery](https://github.com/mcpelevator/mcpelevator#install-and-publish-gateway-plugins)

**Maintain the registry.** Review namespace ownership, derived package metadata and every new version before merging. [Review, validator versioning, and independent registries](docs/maintaining.md) · [Report or withdraw a compromised release](SECURITY.md)

## What gets recorded

For the [first listed release](entries/io.github.pacnpal/client-recipe/0.1.0.json), the package is `io.github.pacnpal/client-recipe`, the plugin version is `0.1.0`, and the host API contract is `^1.0.0`. These are three different fields. The publisher commit identifies the source of the plugin. Its SHA-256 identifies the actual downloaded package. Neither value requires the operator's gateway to run a particular Git commit.

The registry's own verifier currently imports code from a reviewed gateway revision. Maintainers choose that revision once for the registry. Authors submit their repository URL. [What each pin means and when to change it](docs/maintaining.md#what-each-version-or-digest-identifies)

The [v1 index](v1/index.json) is deterministic and can be consumed without Pages. The [v1 schemas and fixtures](schema/v1) and registry tooling are available to independent teams. Registry tooling is MIT licensed.
