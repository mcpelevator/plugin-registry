# Maintain a YAML plugin registry

## Set up GitHub

1. Create a public repository from this registry’s code. Set your team’s name in `tools/reviewer`, set `.github/CODEOWNERS` to your maintainers and replace the example listings and ownership delegations with your own. Keep the version 2 index at `v2/index.json`.
2. Under **Settings → Pages → Build and deployment → Source**, choose **GitHub Actions**. The Pages workflow publishes the search directory and a copy of the index after a merge to `main`. For a different default branch, update the branch in the workflow.
3. Under **Settings → Rules → Rulesets**, protect your default branch. Require a pull request, review by a code owner, and the **Validate registry** status check. Keep the validation job’s token read-only. Its verifier comes from the trusted base and reads the proposed records as Git blobs. Publisher workers are inspected as text.
4. Administrators can paste your repository URL into **Settings → Plugins → Add registry**. Gateways show the publisher and the reviewing registry separately.

## Review a submission

1. Run `tools/registry discover OWNER/REPO`. Confirm the author controls the GitHub account for an `io.github.<owner>` namespace. For an organization or domain namespace, obtain public confirmation from its owner. Record the numeric owner and repository delegation under `publishers/`. The official namespace belongs to the mcpelevator organization.
2. Open each YAML file and the files it references. Review its license, support contact, requested grants, dependencies, setup fields and implementation. A worker runs with the gateway OS identity after local approval.
3. Run `tools/registry record OWNER/REPO`, optionally adding `--plugin NAME`. It resolves the publisher’s default branch once, builds the package at that commit, and records the inspected metadata and digest. To review a specific revision, supply `--commit FULL_SHA`. The directory and gateway look up the reviewed publisher commit by package digest in `v2/sources.json`. Inspect the diff under `listings/`, the publisher claim and the generated index. Record the ownership evidence and review findings in the PR.
4. A separate reviewer checks the change and merges it. The published digest binds the review to the bytes inspected. Later commits on the publisher’s default branch leave the reviewed source link and installation pinned. The gateway still verifies the repository identity, package digest and metadata before staging.
5. For an update, compare the previous version’s grants, runtime, dependencies and source. The scheduled update report finds newer versions and retains pending rows for unavailable publishers. Submit a new listing for each version.

## Trust a publisher repository

Review a change to `trusted-repositories.json` once to delegate publication for a namespace. Supply the public repository name, its numeric repository ID, the verified namespace, and a full `from_commit` on the default branch. Its owner must match the namespace claim in `publishers/`. Review that starting commit and the publisher’s merge protections before delegating. A trusted repository can introduce new plugins in its namespace. Existing delegations to other repositories take precedence.

The Pages workflow reads the default branch’s first-parent history from that commit on each run. It uses Git objects and the same package parser as the installer. Each distinct plugin version gets its first publisher commit and digest. Multiple merges between runs are included, and a package change at an existing version fails the build until the publisher restores it or bumps the version. A previously recorded withdrawal takes precedence. Set `through_commit` to stop accepting future versions while retaining the trust history.

The workflow runs on registry merges, on demand and every 15 minutes. GitHub can delay scheduled runs. The website and updated gateways both consume the published `v3/index.json` on the registry’s standard GitHub Pages site. A failed build leaves the previous deployment in place. Gateways require the catalog to match the registry’s current commit, so a change to trust or withdrawals takes effect before they stage another package. Version 2 clients continue to read the manually reviewed index in Git.

## Transfers and withdrawals

A repository rename retains its numeric repository ID. For a transfer, verify the old and new owners through an independent public channel, review the new owner’s numeric ID and package delegation, then approve the changed claim in its own PR. Keep historical records intact. Gateways require an explicit administrator decision when the publisher identity changes. A plugin with a different qualified ID is a separate installation.

To withdraw a version from the published directory, run `tools/registry withdraw NAMESPACE/NAME VERSION --reason 'Reason' --advisory https://example.org/advisory`. This also works for automatically published versions after a transfer. It copies the original publisher, source commit and release metadata into a withdrawal proposal. Review and merge that proposal. For a manually recorded version, you can also set its listing status to `withdrawn`, supply a reason and an HTTPS advisory, run `tools/registry generate`, then review and merge. Keep its digest in the index. Inform affected administrators through the advisory. They can disable the affected plugin and restore a previously verified local copy. Withdrawals are permanent.

## Install and upgrade

From **Settings → Plugins**, browse a registry or choose **Install from GitHub** and enter a publisher repository. Select a plugin, stage it and inspect its version, digest, runtime, grants and dependencies. Approve to activate it. Use **Check for updates → Review update** to compare permissions and affected Servers. The approved version runs until the administrator switches it. Rollback and recovery use verified local bytes even when the publisher is offline.

## Format

The [version 2 schemas](../schema/v2) describe publisher claims, one listing per qualified ID and version, and the deterministic index. A listing identifies the YAML within its repository and carries the package digest, repository and owner IDs, inspection results and reviewer. Review validation uses the trusted gateway’s parsers. The version 1 files are retained as historical records of the earlier GitHub Release format.
