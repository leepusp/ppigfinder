# Zenodo archiving and release-readiness checklist

## Source of record and release policy

The **official source repository** for ppigFinder is **https://github.com/leepusp/ppigfinder**. The next release will archive a new, validated commit from the main branch.

**Current status: metadata prepared; no Zenodo DOI or new GitHub Release.** Preparing the metadata does not publish a release or request a DOI. Until Zenodo processes an actual release, the manuscript must not state that the updated version is already archived.

**CITATION.cff** supplies the GitHub citation panel. **.zenodo.json** supplies the Zenodo metadata for GitHub-release archiving, and takes precedence over CITATION.cff if both are present. Keep creators, license, and related works aligned between them. Creators are currently the five software authors already listed in CITATION.cff. The bioRxiv preprint DOI **10.64898/2026.08.23.746524** is linked as **isDocumentedBy**; its author list need not be identical to the software creator list.

ORCIDs, grants, funders and Zenodo communities have deliberately not been invented. Add them only when confirmed by the project maintainers. Model weights, third-party databases, credentials, SSH keys, private datasets and large analysis outputs must not be included in the software release.

## Preparation (no deposition)

1. Consolidate the source code, documentation, optional remote integrations and full scientific regression tests. Preserve the reproducible project inputs and versions for the manuscript.
2. Assign a new release version to the enhanced distribution. Do not reuse the existing v2.9.14 tag. Synchronize pyproject.toml, CITATION.cff, the tag and GitHub Release.
3. Update date-released in CITATION.cff to the actual release date when the new release is finalized.
4. Review the five names, order, affiliations and license with the project maintainers. Verify any ORCID/grant/community identifiers before entering them.
5. Run the offline preparation check (Python 3.11+):

~~~bash
python scripts/release/verify_zenodo.py
~~~

6. When a candidate version is frozen, validate its exact tag, for example (replace with the real version):

~~~bash
python scripts/release/verify_zenodo.py --release-tag vX.Y.Z
~~~

That strict check rejects mismatched version or missing release date. Passing it is **not** proof of scientific release-readiness or evidence of a published DOI.

## Final publication (manual, only after approval)

1. Sign into **https://zenodo.org/** and link an authorized GitHub account.
2. Enable the official repository leepusp/ppigfinder in the authorized Zenodo GitHub integration.
3. After review and successful CI, create the actual Git tag and corresponding **GitHub Release** for the same frozen commit. A regular push to main is not an archival release.
4. Review the resulting Zenodo record for title, the five creators, affiliations, MIT license, preprint relation, source files and archive status.
5. Record the **version-specific DOI** for the exact software described by the manuscript and, separately, the **concept DOI** spanning subsequent versions. Do not invent either identifier.
6. Only after the DOI is real, update **CITATION.cff**, README, documentation and the manuscript. Confirm that each DOI refers to the intended record.

## Manuscript text — before deposition

> **Availability and implementation.** ppigFinder is implemented in Python 3.11 or later and is freely available under the MIT licence at https://github.com/leepusp/ppigfinder, together with documentation and installation instructions for Linux, macOS and Windows. A version-specific Zenodo DOI will be provided after the validated software release is archived.

## Manuscript text — only after the Zenodo DOI exists

> **Availability and implementation.** ppigFinder is implemented in Python 3.11 or later and is freely available under the MIT licence at https://github.com/leepusp/ppigfinder, together with documentation and installation instructions for Linux, macOS and Windows. The exact software version used in this study is archived at **[INSERT VERIFIED VERSION-SPECIFIC ZENODO DOI]**.

## Authoritative references

- [Zenodo: enable GitHub repository](https://help.zenodo.org/docs/github/enable-repository/)
- [Zenodo: describe software metadata](https://help.zenodo.org/docs/github/describe-software/)
- [Zenodo: archive GitHub release](https://help.zenodo.org/docs/github/archive-software/github-upload/)
- [GitHub: CITATION files](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-citation-files)
