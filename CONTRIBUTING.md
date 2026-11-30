# Submit your first release

1. Choose **Use this template** in the [plugin template repository](https://github.com/pacnpal/mcpelevator-plugin-template) for a starter with SDK validation and a release workflow. You can also create a public GitHub repository with source, tests, license and an issue tracker. Install the existing [mcpelevator SDK](https://github.com/pacnpal/mcpelevator/tree/main/backend/sdk). Run `mcpe-recipe init client`. Set the namespace, name and three-part version in `client/recipe.json`. Run `mcpe-recipe validate client/recipe.json` and `mcpe-recipe pack client/recipe.json > plugin.mcpe.json`. Use the corresponding SDK pack command for another supported contribution.
2. In your publisher repository, select **Settings → General → Releases → Enable release immutability**. Commit and push the source. Draft a release with tag `vX.Y.Z` at that exact commit, upload `plugin.mcpe.json`, and publish. Changed bytes require a new version. Each release supplies one package. The [pilot release](https://github.com/pacnpal/mcpelevator-plugin-client-recipe/releases/tag/v0.1.0) includes a reproducible static recipe.
3. Fork this registry. For a first claim, add `publishers/<namespace>.json` with the namespace, numeric GitHub owner ID and a package-name-to-repository-ID map. Obtain both IDs with `gh api repos/OWNER/REPO --jq '[.owner.id, .id]'`. A personal claim comes from that account. An organization owner confirms a claim in the PR. For established reverse-domain namespaces provide control evidence. The project namespaces `mcpelevator` and `org.mcpelevator` are reserved. Delegation applies separately to each package.
4. With Git, Python and uv installed, generate the release record from the immutable asset. Provide the name of the registry review team responsible for accepting the submission. A merged listing is its attestation. Link the actual reviewers and review notes in the PR.

   ```sh
   tools/registry record https://github.com/OWNER/REPO/releases/tag/v0.1.0 \
     --summary 'What the plugin provides' --license MIT \
     --support https://github.com/OWNER/REPO/issues --reviewed-by 'REGISTRY-OWNER/REGISTRY maintainers'
   tools/registry generate
   ```

5. Commit the claim, version record and index. Open a PR describing the source-to-asset relationship, runtime, exact dependencies, grants and previous version. Review happens per version. The publisher can maintain direct installations immediately. Community discovery follows the reviewed merge.

## Maintainer review

Check the submitter's account or organization ownership independently. Match the numeric IDs against GitHub, verify the exact per-package delegation, and compare ownership to the last listed version. Transfers or replacement repositories require a separate CODEOWNERS-reviewed claim change with the former and new owners’ public confirmation or documented recovery evidence. Preserve historical release files and their original provenance.

Inspect the tagged source, license, issue tracker and actual packed JSON. Compare the tag target with the source commit, release and asset IDs, byte count and SHA-256. Review each contributed operation, added or removed grant, exact dependency and worker or setup command. Embedded adapters are executable code with the gateway OS identity. Record concrete findings and identify the reviewing maintainer in the PR. Publisher tests run in the publisher repository. CI reads submitted files as Git blobs using the base branch's validator, downloads bounded public asset bytes and parses them with a pinned gateway. Never execute a submission during registry review.

Edit only withdrawal status, reason and advisory on a historical release. Follow [the incident procedure](SECURITY.md). Use a new version for any change to package bytes. Review workflow, schema or validator upgrades separately from data changes, then update the pinned gateway commit and regenerate the schemas with `tools/registry schemas`.

## Run an independent registry

Create a new repository with a fresh Git history. Copy `tools/`, `schema/`, `site/`, `.github/`, the MIT license and guides from this registry. Start with empty `entries/` and `publishers/` directories and run `tools/registry generate` to create your first index. Use your own CODEOWNERS, reviewer name, Pages URL and security contact. Commit the generated `v1/index.json` on the default branch. Installation reads that file from a full commit SHA on GitHub. Pages is optional.

Under **Settings → Pages → Build and deployment → Source** choose **GitHub Actions**. Under **Settings → Branches → Add classic branch protection rule**, protect `main`, require a pull request, require **Validate registry**, require branches to be up to date, and disallow bypasses. Add a second trusted maintainer under **Settings → Collaborators** before requiring independent code-owner approval. Enable **Settings → Advanced Security → Private vulnerability reporting**. From Settings → Plugins on a gateway choose **Add registry** and enter your repository.
