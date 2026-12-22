# Releasing MemoFerry

The GitHub builds are available from [packages](../packages/). The first PyPI upload requires a maintainer license decision and a publisher registered with PyPI. A dry run never uploads packages.

## One-time setup

1. Review component attribution, example plugins and font licenses. Commit the approved `LICENSE` file and set `project.license` in `pyproject.toml`. Update the license statements in both READMEs. Rebuild the distributions after this change.
2. Configure a GitHub environment named [pypi](https://github.com/haichangcharles/MemoFerry/settings/environments) with protection for `main` and a reviewer where available.
3. In [PyPI account publishing](https://pypi.org/manage/account/publishing/) add a pending GitHub publisher with the exact fields below. If the project exists under your control, add the publisher in the project's publishing settings instead. A pending publisher does not reserve a name. No API token is needed.

| Field | Value |
| --- | --- |
| PyPI project | `memoferry` |
| Owner | `haichangcharles` |
| Repository | `MemoFerry` |
| Workflow filename | `publish.yml` |
| Environment | `pypi` |

## Validate and release

1. Verify the [compatibility jobs](https://github.com/haichangcharles/MemoFerry/actions/workflows/compatibility.yml) on the intended main commit. Test a backed-up workspace, both Otter routes, Studio and the bilingual quickstarts. Keep the old environment for rollback.
2. Run [MemoFerry PyPI](https://github.com/haichangcharles/MemoFerry/actions/workflows/publish.yml) on `main` with the exact version from `pyproject.toml` and publishing unchecked. Review both artifacts and their metadata. To check locally, run `python -m build` and `python -m twine check --strict dist/*`.
3. After release approval, rerun on the same commit with publishing checked. Verify the commit SHA before approving the environment. Only the publish job gets an OIDC identity. It downloads the build tested in that run. Do not reuse uploaded version numbers.
4. Verify the hashes on PyPI against the published run, then test outside the checkout in a fresh environment. Tag the released commit and switch the website and READMEs to the registry command once verified.

```bash
python -m pip install --no-cache-dir --index-url https://pypi.org/simple memoferry
python -m pip check
memoferry --version
python -I -c "from memoferry import Memory, Client"
```

See [upgrades](upgrade.md) for import compatibility and [PyPI's guide](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/) for first publication.
