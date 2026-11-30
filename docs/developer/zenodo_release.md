# Zenodo archiving and release policy

## Published release v2.10.0

| Item | Verified value |
| --- | --- |
| GitHub release | [v2.10.0](https://github.com/leepusp/ppigfinder/releases/tag/v2.10.0) |
| Source commit | `16ccbbccc1bc8a2235d76a625a06ca686b801601` |
| Software release date | 2026-11-29 |
| Zenodo deposition | 24683167 |
| Version DOI | [10.5281/zenodo.24683167](https://doi.org/10.5281/zenodo.24683167) |
| Concept DOI | [10.5281/zenodo.24683166](https://doi.org/10.5281/zenodo.24683166) |
| Archived file | `ppigfinder-2.10.0-source.zip` |
| Archive MD5 | `23bfaaa76cce27822640f244b4e40142` |
| License | MIT |

The source ZIP was generated from the exact published
Git tag and deposited manually on Zenodo.

The public record and both DOI redirects were verified
on 2026-11-30.

The GitHub wheel and source distribution are available
separately from the Zenodo source archive.

Automatic GitHub integration did not list the repository.
Do not recreate the published release or create a
duplicate Zenodo record.

## Future releases

1. Validate the new software version on main.
2. Synchronize package version and CITATION.cff.
3. Remove the previous version-specific DOI from
   CITATION.cff when preparing a different version.
4. Validate software metadata before publishing.
5. Publish the GitHub release for the frozen commit.
6. Use **New version** on the existing Zenodo record
   to preserve the concept DOI series.
7. Verify the new public record and version DOI.
8. Update documentation and citation metadata on main
   without moving previously published tags.

Keep the five software creators, affiliations, licence
and preprint relation aligned.

Do not invent ORCIDs, funding or community identifiers.
Do not archive private data, credentials, model weights
or external databases with the software.

The offline metadata checker validates preparation only.
Its historical archive-status output does not query
Zenodo or establish whether a public record exists.

## Manuscript availability

> **Availability and implementation.** ppigFinder is
> implemented in Python 3.11 or later and is freely
> available under the MIT licence at https://github.com/leepusp/ppigfinder,
> with documentation and installation instructions for
> Linux, macOS and Windows. Version 2.10.0 is archived
> at https://doi.org/10.5281/zenodo.24683167.

## References

- [Zenodo software record](https://zenodo.org/records/24683167)
- [Zenodo GitHub integration](https://help.zenodo.org/docs/github/)
- [GitHub citation files](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-citation-files)
