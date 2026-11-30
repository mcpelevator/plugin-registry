# mcpelevator community plugins

Each listing is a review of one immutable plugin release. The publisher owns the source, license, issues, and release assets. The registry records who reviewed the release and what bytes they reviewed. The gateway administrator approves those bytes and their requested permissions locally.

**Publish a plugin.** Start with the [plugin template](https://github.com/pacnpal/mcpelevator-plugin-template). Once your release is public, [submit its GitHub Release URL](https://github.com/pacnpal/mcpelevator-plugins/issues/new?template=submit-release.yml). A maintainer prepares or reviews the listing PR. You can also prepare the PR yourself. Several plugins can share one publisher repository. Each v1 release contains one plugin and uses a distinct version tag. [First release and update walkthrough](CONTRIBUTING.md)

**Install a plugin.** Open **Settings → Plugins → Browse registries**, or choose **Install from GitHub** for a direct publisher release. Choose **Check for updates → Review update → Approve update** for an installed plugin. [Search the directory](https://pacnpal.github.io/mcpelevator-plugins/) · [Installation and recovery](https://github.com/pacnpal/mcpelevator#install-and-publish-gateway-plugins)

**Maintain the registry.** Review namespace ownership, derived package metadata and every new version before merging. [Review, validator versioning, and independent registries](docs/maintaining.md) · [Report or withdraw a compromised release](SECURITY.md)

## What gets recorded

For the [first listed release](entries/io.github.pacnpal/client-recipe/0.1.0.json), the package is `io.github.pacnpal/client-recipe`, the plugin version is `0.1.0`, and the host API contract is `^1.0.0`. These are three different fields. The publisher commit identifies the source of the plugin. Its SHA-256 identifies the actual downloaded package. Neither value requires the operator's gateway to run a particular Git commit.

The registry's own verifier currently imports code from a reviewed gateway revision. Maintainers choose that revision once for the registry. Authors supply a release URL and describe their plugin. [What each pin means and when to change it](docs/maintaining.md#what-each-version-or-digest-identifies)

The [v1 index](v1/index.json) is deterministic and can be consumed without Pages. The [v1 schemas and fixtures](schema/v1) and registry tooling are available to independent teams. Registry tooling is MIT licensed.
