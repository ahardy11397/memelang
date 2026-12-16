# Releasing Memelang

This document defines the release artifact contract, automated CI workflows,
PyPI publishing setup, and manual release boundaries for `ahardy11397/memelang`.

---

## 1. Release asset contract

Every tagged GitHub Release (`v<VER>`, e.g. `v0.7.0-beta`) publishes one tarball
per supported platform plus a unified `SHA256SUMS` manifest:

```text
memelang-v<VER>-<platform>.tar.gz
SHA256SUMS
```

- **`<VER>`**: git tag without the leading `v` (e.g. `v0.7.0-beta` → `0.7.0-beta`).
- **`<platform>`**: one of:
  - `linux-x86_64`
  - `linux-aarch64`
  - `macos-arm64`
  - `macos-x86_64`
- **Tarball layout** (files sit directly at the archive root, with no wrapper
  directory):
  - `memelang` — executable bash driver (`run` / `build` / `transpile` / `check`)
  - `memelang-compiler` — native self-hosted Memelang compiler binary
  - `memesh` — native Memeshell hybrid interactive shell and script runner
  - `README.txt` — version- and platform-matched quick-start text generated
    from the release tag in CI so releases never ship a stale version string
- **`SHA256SUMS`**: standard GNU `sha256sum` format (`<64-hex>  <filename>`),
  sorted with `LC_ALL=C`, one line per tarball.

---

## 2. Native release matrix (`.github/workflows/release.yml`)

### Triggers

- **Tag push**: pushing any tag matching `v*`.
- **Manual dispatch (`workflow_dispatch`)**: supply `tag` (e.g. `v0.7.0-beta`)
  to build that exact git ref and upload/backfill its assets.

### Build matrix

| Runner | Platform string | Static linking |
|---|---|---|
| `ubuntu-24.04` | `linux-x86_64` | Yes (`-static`) |
| `ubuntu-24.04-arm` | `linux-aarch64` | Yes (`-static`) |
| `macos-15` | `macos-arm64` | No (Apple does not support fully static userland binaries) |
| `macos-15-intel` | `macos-x86_64` | No |

> **Runner note:** GitHub retired `macos-13`; the Intel entry uses the
> `macos-15-intel` label. If GitHub renames that runner, update the matrix
> entry to its current Intel macOS label.

### Per-platform build steps

1. **Checkout**: `actions/checkout@v4` with `submodules: recursive` and
   `fetch-depth: 0` at the target tag ref.
2. **Stage-1 compiler (`memelang-compiler`)**: compiled from
   `projects/meme-transpiler-c/selfhost/main.c` using:
   - Linux: `cc -std=c11 -O2 -static projects/meme-transpiler-c/selfhost/main.c -o stage/memelang-compiler -lm && strip stage/memelang-compiler`
   - macOS: `cc -std=c11 -O2 -D_DARWIN_C_SOURCE projects/meme-transpiler-c/selfhost/main.c -o stage/memelang-compiler -lm && strip stage/memelang-compiler`
   - *Why `-D_DARWIN_C_SOURCE`:* the generated C prelude uses `O_NOFOLLOW`,
     which Darwin's headers hide when `_POSIX_C_SOURCE` is defined. Passing
     `-D_DARWIN_C_SOURCE` exposes the BSD extension without changing the
     constant. **Follow-up:** guard/define `O_NOFOLLOW` in the C prelude
     upstream so generated programs compile on macOS without the extra flag.
   - *Why `main.c`:* Memelang's C transpiler inlines all 8 sibling modules
     (`ast`, `cgen`, `cgen_prelude`, `checker`, `expr`, `keywords`, `lexer`,
     `stmt`) into `selfhost/main.c`; the other `selfhost/*.c` files are
     standalone per-module emissions with `static` linkage. Compiling `main.c`
     directly produces the complete compiler without compiling 8 unused
     translation units.
3. **Compiler smoke test**: confirms `./stage/memelang-compiler --help` emits
   `Usage: transpile` (note: usage exits `1` by design) and
   `./stage/memelang-compiler check examples/hello.meme` exits `0`.
4. **Driver staging (`memelang`) & macOS `readlink -f` workaround**:
   - `projects/meme-transpiler-c/dist/memelang` currently resolves its own
     directory using `readlink -f "${BASH_SOURCE[0]}"`, which older macOS bash
     environments do not support.
   - Without modifying the submodule, the workflow stages a copy of the driver
     and replaces that line with a portable POSIX/bash symlink-resolution loop
     (`while [ -L "$SOURCE" ] ... readlink "$SOURCE" ... cd -P ... pwd`).
   - **Follow-up:** apply this portable `DIR` resolution upstream in
     `ahardy11397/meme-transpiler-c` (`dist/memelang`) and bump the submodule
     pointer in this umbrella repo. Once `readlink -f` is gone upstream, the CI
     patch branch becomes a no-op and copies the driver verbatim.
   - The macOS driver copy also gets `-D_DARWIN_C_SOURCE` appended to its
     default `MEMELANG_CFLAGS` (same `O_NOFOLLOW` reason as step 2), so
     `memelang run` / `build` work on macOS until the prelude fix lands.
   - On macOS the staged driver canonicalizes every `mktemp -d` directory with
     `pwd -P`: the compiler refuses write paths with a symlink ancestor, and
     macOS `TMPDIR` (`/var/folders/...`) resolves through `/var` ->
     `/private/var`. **Follow-up:** make the compiler/driver canonicalize
     platform temp dirs (or exempt `/var`, `/tmp`, `/etc` symlinks) upstream;
     macOS users compiling from a path under a symlinked directory will hit
     the same check.
5. **Memeshell (`memesh`)**: built via the staged driver from
   `projects/memesh/main.meme`:
   - Linux: `MEMELANG_CFLAGS="-std=c11 -O2 -static" ./stage/memelang build projects/memesh/main.meme -o stage/memesh`
   - macOS: `MEMELANG_CFLAGS="-std=c11 -O2 -D_DARWIN_C_SOURCE" ./stage/memelang build projects/memesh/main.meme -o stage/memesh`
   - Followed by `strip stage/memesh`, `./stage/memesh --version`, and
     `./stage/memesh -c 'print "ok"'`.
6. **Packaging**: generates version-matched `stage/README.txt`, packs the four
   files at the tarball root with `COPYFILE_DISABLE=1 tar -czf ...` (preventing
   macOS `._*` AppleDouble files), writes a per-platform `.sha256`, and uploads
   both as a workflow artifact.

### Release upload job (`release`)

- Runs on `ubuntu-24.04` after all four matrix jobs finish, with
  `permissions: contents: write`.
- Downloads all `dist-*` artifacts, verifies each per-platform `.sha256`, and
  generates a single sorted `SHA256SUMS` file across all tarballs.
- Checks `gh release view "$TAG"`. If the release does not exist yet, creates it
  with `gh release create "$TAG" --verify-tag --title "Memelang $TAG" --generate-notes`.
- Uploads all tarballs and `SHA256SUMS` using `gh release upload "$TAG" ... --clobber`.
  This is safe to re-run and preserves any existing release title, body/notes,
  and assets not being replaced.

---

## 3. Backfilling `v0.7.0-beta` and verifying checksums

To backfill multi-platform tarballs and `SHA256SUMS` onto the already-published
`v0.7.0-beta` release without altering its release notes:

1. In GitHub Actions, run the **Release** workflow (`workflow_dispatch`) with
   `tag = v0.7.0-beta`, or via CLI:
   ```bash
   gh workflow run release.yml -f tag=v0.7.0-beta
   ```
2. Wait for all 4 build jobs and the `release` job to succeed.
3. Verify the uploaded assets and checksums:
   ```bash
   curl -fsSLO https://github.com/ahardy11397/memelang/releases/download/v0.7.0-beta/SHA256SUMS
   curl -fsSLO https://github.com/ahardy11397/memelang/releases/download/v0.7.0-beta/memelang-v0.7.0-beta-linux-x86_64.tar.gz

   # Linux:
   sha256sum -c SHA256SUMS --ignore-missing

   # macOS:
   shasum -a 256 -c SHA256SUMS --ignore-missing
   ```

---

## 4. PyPI Trusted Publishing (`.github/workflows/publish.yml`)

The Python reference toolchain (`memelang` import package, `meme` CLI) can be
published to PyPI via OIDC Trusted Publishing — no long-lived PyPI API tokens
are stored in GitHub Secrets.

> **Name conflict:** PyPI rejects `memelang` as "too similar to an existing
> project" (`meme-lang`, an unrelated 2022 package), and `meme` is also taken.
> Until a distinct PyPI distribution name is chosen (and set as `[project] name`
> in `pyproject.toml`), skip PyPI and use the wheel/sdist attached to GitHub
> Releases instead (see README).

### One-time PyPI & GitHub setup

1. **GitHub environment**: in repository **Settings → Environments**, create an
   environment named `pypi` (optionally add required reviewers or deployment
   branch/tag rules).
2. **PyPI Trusted Publisher**: on [pypi.org](https://pypi.org/manage/account/publishing/),
   add a Pending Publisher (for the very first release) or Trusted Publisher
   (once the project exists) with:
   - **PyPI Project Name**: the chosen distribution name (must match `[project] name` in `pyproject.toml`; `memelang` is currently rejected as too similar to `meme-lang`)
   - **Owner**: `ahardy11397`
   - **Repository name**: `memelang`
   - **Workflow name**: `publish.yml`
   - **Environment name**: `pypi`

### Publish workflow behavior

- **Triggers**: `release: types: [published]` and `workflow_dispatch`.
- **Permissions**: `id-token: write` (for PyPI OIDC exchange) and
  `contents: read`.
- **Build & upload**: installs Python 3.13 via `uv`, runs `uv build` to produce
  the wheel and sdist under `dist/`, and publishes them with
  `pypa/gh-action-pypi-publish@release/v1`.
- **Version hygiene**: before cutting a release, keep `version` in
  `pyproject.toml` and `__version__` in `src/memelang/__init__.py` synchronized
  (PEP 440 format, e.g. `0.7.0b0` for `v0.7.0-beta`). PyPI rejects duplicate
  uploads for an already-published version.

---

## 5. Website install-script contract

The one-line installer at `https://memelang.hardytech.us/install.sh` lives in
the separate website repository (`ahardy11397/memelang-site`) and relies on the
exact release contract above:

- Maps `uname -s` / `uname -m` to:
  - `Linux` + `x86_64` → `linux-x86_64`
  - `Linux` + `aarch64`/`arm64` → `linux-aarch64`
  - `Darwin` + `arm64` → `macos-arm64`
  - `Darwin` + `x86_64` → `macos-x86_64`
- Downloads `memelang-v<VER>-<platform>.tar.gz` and `SHA256SUMS` from GitHub
  Releases, verifies the tarball's SHA-256 digest against `SHA256SUMS`, and
  extracts `memelang`, `memelang-compiler`, and `memesh` from the archive root.

Do not change asset filenames, `<platform>` identifiers, tarball root layout, or
`SHA256SUMS` formatting without updating `install.sh` in lockstep.

---

## 6. What is NOT automated

The following distribution channels and steps remain manual:

- **Homebrew tap** formula updates.
- **AUR (`PKGBUILD`)** publishing.
- **Website deployment** for `https://memelang.hardytech.us`
  (`ahardy11397/memelang-site`).
- **macOS code signing / notarization** (unsigned Mach-O binaries downloaded via
  a browser may require removing the quarantine attribute via
  `xattr -d com.apple.quarantine ...`).
