# Making a release

How the maintainer makes a release of Bounded Response, from a commit on `main`. Nothing is published to a registry:
a release is a tag on GitHub with its files. Each step runs on this computer; there is no CI.

## Once: the release key

A release is signed with the maintainer's Ed25519 key (TRUST-2), and both installers refuse one that isn't. Make it
once, at a terminal:

```
python dev/release_sign.py --new-key
python dev/release_sign.py --pin
```

`--new-key` asks for a passphrase (twice, at least 12 characters) and writes the key, encrypted with it, to the
private folder's `release/signing-key.pem`, readable by this user alone, beside its public half
(`signing-key.pub`). It never prints the key or the passphrase. **Keep a copy of that folder and the passphrase
somewhere safe**: every installer released so far pins this key, so without it no installer accepts a new release.
`--pin` writes the public half into `bounded_agent/release_key.py` and both installers, with each installer's
release check; commit them together. `python dev/release_sign.py --check` (a step of the gate) fails until a key is
pinned, when the three places differ, or when an installer's release check isn't the one `release_sign.py` writes,
which also follows the lock: after `dev/lock.py` moves `cryptography`, `cffi` or `pycparser`, run `--pin` again.

## The steps

1. **The version.** Move it wherever the current version is named (`pyproject.toml`, `product/__init__.py`, both
   installers, the README, the install guide and the tests that check them), in the pull request that the release
   comes from.
2. **The gate**. On that commit, `python dev/release_check.py --linux --browser --labs ../bounded-response-docker
   --docker`. It runs the suite, its coverage, ruff, the types, the lock, the bill of materials, the release key, the
   audit, the wheel installed as the installers install it, and each lab's checks, and stops at the first that fails.
3. **The tag.** `git tag v<version> <commit>` and `git push origin v<version>`: the maintainer's step.
4. **The files.** `python dev/release_assets.py v<version> --sign` writes them into `build/release/v<version>/`
   from the tagged commit's own files (`git archive`), never the working tree, and asks for the key's passphrase to
   sign them:

   | File | What it is |
   | --- | --- |
   | `bounded_response_agent-<version>-py3-none-any.whl` | The wheel, built as the gate builds it |
   | `install.ps1`, `install.sh` | The installers |
   | `requirements.lock` | The dependency lock, with every package's hashes |
   | `bounded-response-agent-<version>.cdx.json` | The bill of materials |
   | `SHA256SUMS` | The digest of each file above, as `sha256sum --check` reads it |
   | `SHA256SUMS.sig` | The release key's signature of `SHA256SUMS`: 64 bytes, base64 |

   `python dev/release_sign.py --verify build/release/v<version>` checks the signature and every file again.

5. **The upload.** The command `release_assets.py` prints, `gh release create v<version> --verify-tag ...` with
   every file: the maintainer's step.
6. **The notes.** The release's notes on GitHub: what changed, what breaks a script, what wasn't checked, the
   gate's numbers, the audit's lines, and each file's digest as downloaded back from the release, with `--verify`
   run on the downloaded folder.

## What the installers check

For the wheel they download, the installers download `SHA256SUMS` and `SHA256SUMS.sig` from the same release,
install `cryptography` (with `cffi` and `pycparser`) into a scratch folder against the hashes they pin, verify the
signature with the key they pin and the wheel's digest against `SHA256SUMS`, and only then install. Any failure
installs nothing, and an upgrade stops no instance before the check passes. A wheel named on the command line or
by `BRA_WHEEL`, or one built from a clone, isn't checked, and the installer says so; `BRA_RELEASE` names a folder or
URL with a release's files, which are checked the same way. Afterwards they write what they checked beside the
installed program, which `bounded-agent version` prints. [install.md](../guides/install.md#check-a-release-by-hand)
says how a person checks the files by hand.

## The bill of materials

`dev/sbom.py` (TRUST-3) writes a [CycloneDX 1.6](https://cyclonedx.org/docs/1.6/json/) JSON document from the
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
- **One with no fix yet doesn't**: it is listed, and the release's notes name it with what it means here.

The notes copy the audit's lines as they were on the day of the release.
