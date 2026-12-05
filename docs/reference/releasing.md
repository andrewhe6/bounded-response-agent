# Making a release

How Person A makes a release of Bounded Response, from a commit on `main`. Nothing is published to a registry
(D24): a release is a tag on GitHub with its files. Each step runs on this computer; there is no CI (D12).

## The steps

1. **The version.** Move it wherever the current version is named (`pyproject.toml`, `product/__init__.py`, both
   installers, the README, the install guide and the tests that check them), in the pull request that the release
   comes from.
2. **The gate** (D62). On that commit, `python dev/release_check.py --linux --browser --labs ../bounded-response-docker
   --docker`. It runs the suite, its coverage, ruff, the types, the lock, the bill of materials, the audit, the wheel
   installed as the installers install it, and each lab's checks, and stops at the first that fails.
3. **The tag.** `git tag v<version> <commit>` and `git push origin v<version>`: Person A's step.
4. **The files.** `python dev/release_assets.py v<version>` writes them into `build/release/v<version>/` from the
   tagged commit's own files (`git archive`), never the working tree:

   | File | What it is |
   | --- | --- |
   | `bounded_response_agent-<version>-py3-none-any.whl` | The wheel, built as the gate builds it |
   | `install.ps1`, `install.sh` | The installers |
   | `requirements.lock` | The dependency lock, with every package's hashes |
   | `bounded-response-agent-<version>.cdx.json` | The bill of materials |
   | `SHA256SUMS` | The digest of each file above, as `sha256sum --check` reads it |

5. **The upload.** The command `release_assets.py` prints, `gh release create v<version> --verify-tag ...` with
   every file: Person A's step.
6. **The record.** `docs/releases/SHIP-v<version>.md`: what is in it, the gate's numbers, the audit's lines, and
   each file's digest as downloaded back from the release.

## The bill of materials

`dev/sbom.py` (TRUST-3, D77) writes a [CycloneDX 1.6](https://cyclonedx.org/docs/1.6/json/) JSON document from the
lock alone, so it names exactly what the installers install:

- every locked package as a component: its name, version and package URL (`pkg:pypi/<name>@<version>`), the
  SHA-256 hashes the lock allows on its PyPI distribution, and its environment marker when it has one
  (`python:environment-marker`; `pywin32`, for one, installs only on Windows);
- what needs each package, from the lock's `# via` lines, with Bounded Response's four direct pins under it;
- Bounded Response itself as the document's subject, with the wheel's SHA-256.

It has no timestamp, and its serial number comes from the lock's and the wheel's digests: the same lock and wheel
give the same bytes. `python dev/sbom.py --check` reads the lock into a document and writes nothing; the gate runs
it. A tool that reads CycloneDX (Dependency-Track, `grype sbom:<file>`, and others) can check it against its own
advisories.

## The audit

`python dev/lock.py --audit` runs pip-audit on the lock's exact versions with their hashes; it sends the packages'
names and versions to the public advisory database, nothing else. It prints one line for each known vulnerability,
with the versions that fix it:

- **A vulnerability with a fix holds the release** until the lock moves (`python dev/lock.py`, then the gate again).
- **One with no fix yet doesn't**: it is listed, and the release record names it with what it means here.

The record copies the audit's lines as they were on the day of the release.
