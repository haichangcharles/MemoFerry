# MemoFerry release checklist

The public repository contains evaluation builds. A GitHub commit does not imply a package index release.

## Before public launch

- Confirm the project name, distribution ownership and intended public domain. Keep the existing repository, package name, plugin entry points and CLI stable for this release.
- Obtain the maintainer's license decision and review code, example packages, artwork and bundled assets for attribution and redistribution requirements. Add the approved license to the repository and distribution metadata. Update the READMEs and rebuild before publishing.
- Build from a clean checkout with `python -m build`. Run `python -m twine check --strict dist/*`. Install the wheel and source archive separately in clean environments. Run the [compatibility matrix](../.github/workflows/compatibility.yml) and compare package checksums with the tagged revision.
- Run the [quickstart](../README.md#quickstart) with an empty home directory. Confirm the original and current versions, native and hybrid Otter searches, and launch Studio. Verify an older SQLite store before and after switching readers on a backup.
- Check the [static site](../website/) in both languages. Review installation commands, links, copy controls and the release number. Configure the approved public site URL in repository metadata and documentation.
- With maintainer approval, tag the exact tested commit and publish the verified packages and site. Confirm installation outside the checkout. Retain the previous artifacts for rollback.

## Compatibility

The `memoferry` import is included in `context-map-agent` from 0.29.2. Do not instruct users to install a separate package named `memoferry`. The original `cma` namespace, `opencma.providers` entry point and `OPENCMA_*` environment variables remain supported. Refer to [upgrade notes](upgrade.md) for changes that affect stored data.
