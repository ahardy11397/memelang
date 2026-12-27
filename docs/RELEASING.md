# Releasing Memelang

This document defines the release asset contract, automated CI/CD workflows,
and **machine-checked release criteria** for `ahardy11397/memelang`.

---

## 1. Release Asset Contract

Every tagged GitHub Release (`v<VER>`, e.g. `v0.8.1`) publishes:

```text
memelang-v<VER>-linux-x86_64.tar.gz
memelang-v<VER>-linux-aarch64.tar.gz
memelang-v<VER>-macos-arm64.tar.gz
memelang-v<VER>-macos-x86_64.tar.gz
SHA256SUMS
memelang-v<VER>-sbom.cdx.json
memelang-v<VER>-sbom.cdx.json.sha256
```

Plus GitHub SLSA build provenance attestations (`actions/attest-build-provenance`)
for every tarball, `SHA256SUMS`, and the CycloneDX 1.5 SBOM.

- **`<VER>`**: canonical version from root `VERSION` (git tag without the leading `v`, e.g. `v0.8.1` → `0.8.1`).
- **Tarball layout** (files sit directly at archive root, no wrapper directory):
  - `memelang` — portable POSIX/macOS compiler driver (`run` / `build` / `transpile` / `check`)
  - `memelang-compiler` — self-hosted Memelang-to-C11 compiler binary
  - `memesh` — Memeshell hybrid interactive shell and `.meme`/`.msh` script runner
  - `meme-tui` — terminal IDE and compiler inspector TUI
  - `README.txt` — version- and platform-matched quick-start text generated from the tag in CI
- **`SHA256SUMS`**: GNU `sha256sum` format (`<64-hex>  <filename>`), sorted with `LC_ALL=C`, covering all four platform tarballs.

> **Installer contract:** `https://memelang.hardytech.us/install.sh` depends on
> the exact filenames, platform strings (`linux-x86_64`, `linux-aarch64`,
> `macos-arm64`, `macos-x86_64`), archive root layout, and `SHA256SUMS` format.
> Never change any of these without updating `memelang-site/public/install.sh`
> in lockstep.

---

## 2. Enforceable Release Criteria (Gates)

Every release tag **must** pass all gates below before publishing:

| # | Gate | Enforced By | Automated? |
|---|---|---|---|
| 1 | 4-platform native CI build green (`linux-x86_64`, `linux-aarch64`, `macos-arm64`, `macos-x86_64`) | `.github/workflows/ci.yml` (`native-matrix`) & `release.yml` (`build`) | Yes |
| 2 | Stage 0 → Stage 1 → Stage 2 byte-identical reflexive fixed point (`seed == stage1 == stage2`) | `./scripts/build.sh` | Yes |
| 3 | ASan + UBSan clean over representative corpus programs and self-hosted tools | `./scripts/run_sanitizers.sh` | Yes |
| 4 | Automated compile/run verification of every fenced ```` ```meme ```` snippet in `docs/*.md` + site bundle export & relative link check | `python3 ./scripts/verify_doc_snippets.py` & `python3 ./scripts/export_site_bundle.py --check` | Yes |
| 5 | Clean repo root (zero stray `*.json`, `*.log`, `*.txt`, `build.lock`) & single shared frontend invariant | `./scripts/check_release_gates.sh` | Yes |
| 6 | Version-stamp sync across `VERSION`, `README.md`, `tools/memesh`, `tools/meme-tui`, `legacy/python-workshop`, and release tag `v<VER>` | `./scripts/sync_version.sh --check --tag v<VER>` | Yes |
| 7 | 3-gate independent review sign-off in order: **Code → Streamline → Security** | `AGENTS.md` Milestone Release Gate | Sign-off |
| 8 | Clean-container tarball & `SHA256SUMS` install smoke test (`memelang`, `memelang-compiler`, `memesh`, `meme-tui`) | `release.yml` (`smoke-install` via `./scripts/smoke_install_tarball.sh`) | Yes |
| 9 | CycloneDX 1.5 SBOM + SLSA build provenance attestation published alongside assets | `scripts/generate_sbom.py` & `actions/attest-build-provenance` in `release.yml` | Yes |
| 10 | Post-release live site sync verification (`healthz` + `install.sh` version match) | `./scripts/check_release_gates.sh --release-tag v<VER> --check-live-site` | Optional post-release |

---

## 3. CI/CD Workflows (`.github/workflows/`)

### Continuous Integration (`ci.yml`)

Triggered on every push to `main`, every pull request targeting `main`, and manual dispatch:

- **`native-matrix`**: 4-platform matrix (`ubuntu-24.04`, `ubuntu-24.04-arm`, `macos-15`, `macos-15-intel`). Runs `./scripts/build.sh` (full 3-stage fixed point + all 4 binaries, zero `sed`/Darwin hacks), smoke-tests every binary, and type-checks `corpus/hello.meme`, `corpus/fizzbuzz.meme`, and `corpus/advanced/*.meme` (skipping the documented `532_2d_lists.meme` gap).
- **`native-verification`** (`ubuntu-24.04`): runs `tests/memesh/run_memesh_oracle.sh`, `tests/meme-tui/run_meme_tui_oracle.sh`, `meme-tools` smoke checks, `./scripts/run_sanitizers.sh`, `python3 ./scripts/verify_doc_snippets.py`, and `./scripts/check_release_gates.sh --ci --skip-build`.
- **`compiler-oracle-and-legacy`** (`ubuntu-24.04`): installs the quarantined `legacy/python-workshop` venv via `uv`, builds the native toolchain, runs the full `tests/compiler/run_oracle_tests.sh` 2-way oracle, and runs the core legacy pytest suites (`test_doc_snippets`, `test_corpus_manifest`, `test_modules`, `test_v080_parity_closeout`, `test_wave_s3a_math`).

### Release Pipeline (`release.yml`)

Triggered on tag push (`v*`) or `workflow_dispatch` with `tag`:

1. **`release-gate`**: runs `./scripts/check_release_gates.sh --release-tag "$TAG"` (Gates 2–6). Fails fast before any platform release build runs.
2. **`build`** (`needs: release-gate`): builds all 4 platforms cleanly via `./scripts/build.sh` (static `-static` on Linux, native Mach-O on macOS — Darwin `_DARWIN_C_SOURCE` and `pwd -P` tempdir canonicalization are built upstream into `cgen_prelude.meme` and `compiler/driver/memelang`), strips binaries, smoke-tests all 4 tools, writes version-matched `README.txt`, and packages `memelang-v<VER>-<platform>.tar.gz` + `.sha256`.
3. **`smoke-install`** (`needs: build`): runs `./scripts/smoke_install_tarball.sh` inside a fresh `ubuntu:24.04` container with only `gcc`, `ca-certificates`, `curl`, and `tar` installed (zero repo checkout, zero Python) to prove the published tarball works from scratch.
4. **`release`** (`needs: [build, smoke-install]`): verifies all 4 `.sha256` files, generates `LC_ALL=C`-sorted `SHA256SUMS`, generates `memelang-v<VER>-sbom.cdx.json` + `.sha256`, emits SLSA build provenance attestations (`actions/attest-build-provenance`), creates the GitHub Release if missing, and uploads all assets with `--clobber`.

### Site Sync Pipeline (`sync-site.yml`)

Triggered on pushes to `main` touching `docs/**`, `VERSION`,
`scripts/export_site_bundle.py`, or `.github/workflows/sync-site.yml`, on
published GitHub Releases (`release: [published]`), and via `workflow_dispatch`
(with optional `tag` input):

1. Verifies version stamps via `./scripts/sync_version.sh --check` (plus
   `--tag "$SYNC_TAG"` for release/tag syncs).
2. On release/tag syncs, fetches the published `SHA256SUMS` file and passes it
   to `scripts/export_site_bundle.py --sha256sums SHA256SUMS`.
3. Exports `site-bundle/` (`docs/v<VER>/`, `docs/latest/`, `release.json`,
   `examples.json`, `manifest.json`), validates all H1 titles, heading anchors,
   and relative doc links, and uploads `memelang-site-bundle` (`site-bundle.tar.gz`
   + `.sha256`).
4. Sends a `repository_dispatch` event (`event_type: "memelang-site-sync"`) to
   `ahardy11397/memelang-site` using `secrets.MEMELANG_SITE_TOKEN` (a
   fine-grained PAT with `contents: write` on `ahardy11397/memelang-site`). When
   the secret is not yet configured, the workflow emits a notice/warning and
   exits `0` while keeping the uploaded bundle artifact.

`client_payload` schema:

```json
{
  "version": "0.8.1",
  "tag": "v0.8.1",
  "ref": "refs/tags/v0.8.1",
  "sha": "<commit-sha>",
  "event_name": "release",
  "source_repo": "ahardy11397/memelang",
  "workflow_run_id": "<run-id>",
  "artifact_name": "memelang-site-bundle",
  "bundle_sha256": "<64-hex>",
  "release": { "...": "contents of site-bundle/release.json" }
}
```

The receiver workflow in `ahardy11397/memelang-site`
(`.github/workflows/sync-from-memelang.yml`) listens on
`repository_dispatch: { types: [memelang-site-sync] }` (and manual
`workflow_dispatch`), checks out the public `ahardy11397/memelang` repository
at `client_payload.sha`/`tag`, fetches release `SHA256SUMS` when syncing a
release tag, exports the bundle via `scripts/export_site_bundle.py`, applies it
via `scripts/apply_site_bundle.py` (rendering static HTML docs, versioned
Markdown, `public/data/*.json`, `public/install.sh`, download cards, and
`sitemap.xml`), commits changes under `public/` to `main`, and deploys to
Cloudflare Workers (`memelang.hardytech.us`) when `CLOUDFLARE_API_TOKEN` and
`CLOUDFLARE_ACCOUNT_ID` are configured.

---

## 4. How to Cut a Release

```bash
# 1. Bump and synchronize all version stamps across the monorepo
./scripts/sync_version.sh 0.8.1

# 2. Run all machine-checked release gates locally
./scripts/check_release_gates.sh --release-tag v0.8.1

# 3. Complete the full native oracle suite
./tests/run_all_native.sh

# 4. Complete the 3-gate review (Code -> Streamline -> Security) per AGENTS.md

# 5. Commit version bump & fixes, tag, and push
git tag -a v0.8.1 -m "Memelang v0.8.1"
git push origin main --tags

# 6. After release.yml + site sync complete, verify live site & checksums
./scripts/check_release_gates.sh --release-tag v0.8.1 --skip-build --check-live-site
```

---

## 5. Legacy Python Workshop (Source-Only)

The quarantined Python reference compiler (`legacy/python-workshop/`) is **not**
published to GitHub Releases or PyPI. It stays in the repository solely as a
development oracle and optional LLM-dictation workbench until retirement at
`v1.0.0`. Its version is kept synchronized automatically by
`scripts/sync_version.sh` in PEP 440 format (e.g. `0.8.1-beta` → `0.8.1b0`).

---

## 6. Manual Distribution Channels

The following remain outside `release.yml`:

- **Homebrew tap** formula updates.
- **AUR (`PKGBUILD`)** publishing.
- **Website deployment** for `https://memelang.hardytech.us` (`ahardy11397/memelang-site`) — automated export + `repository_dispatch` are wired in `.github/workflows/sync-site.yml` (configure `secrets.MEMELANG_SITE_TOKEN` and the receiver workflow in `memelang-site` to complete end-to-end auto-deploy).
- **macOS code signing / notarization** (browser-downloaded unsigned binaries may need `xattr -d com.apple.quarantine ...`).
