# Memelang Showcase & Archived Rungs

In `v0.8.1`, the Memelang umbrella repository was reorganized into a single
self-hosted monorepo (`compiler/`, `bootstrap/`, `tools/`, `stdlib/`, `corpus/`,
`tests/`, `docs/`). The 23 former git submodules were handled as follows:

- **4 active core toolchain repos** were merged directly into the monorepo with
  full git history preserved (`git subtree add`):
  - `meme-transpiler-c` → `compiler/` (final submodule SHA: `9ec7a166ea127707beea3d8474c6a784bb4e8bc7`)
  - `meme-tools` → `tools/meme-tools/` (final submodule SHA: `3172d6bd99bafb8c01614624b04e5a22131a520a`)
  - `memesh` → `tools/memesh/` (final submodule SHA: `3a01f6bae255311c887d84e21f93b6ba9f8d23c1`)
  - `meme-tui` → `tools/meme-tui/` (final submodule SHA: `5baa8140fdf71654dd6d6b8630ac3094cb5be78b`)
- **12 standalone demo apps** remain independent repositories listed below.
- **7 superseded bootstrap-ladder rungs** are preserved as historical GitHub
  repositories listed below.

---

## Standalone Demo Apps (Showcase Index)

| Repository | GitHub URL | Final Pinned SHA |
|---|---|---|
| `card-inventory` | https://github.com/ahardy11397/card-inventory | `03922551a7eea646a9d0479bd8c134303d4b397d` |
| `csv-analytics` | https://github.com/ahardy11397/csv-analytics | `f79f36f82154923b274cc573096339aa339131a1` |
| `expense-splitter` | https://github.com/ahardy11397/expense-splitter | `65c70b59369909e5318d4f349a1fa38ac8a3831b` |
| `flight-reservation` | https://github.com/ahardy11397/flight-reservation | `c5032c403817be364437a7110f49301ab502bb06` |
| `huffman-compressor` | https://github.com/ahardy11397/huffman-compressor | `94683c530b480084e0e35d7992dd4a327d73c29d` |
| `ledger` | https://github.com/ahardy11397/ledger | `6fb907f3dcce6e6f725dea97446e3ae47065aaed` |
| `library-system` | https://github.com/ahardy11397/library-system | `087a30b99b79e5313b0b37b7c22b91fdf8b9bf3f` |
| `markdown-to-html` | https://github.com/ahardy11397/markdown-to-html | `22c4b2b3fad900b93c0cd7ed0ac6919ce332237b` |
| `maze-solver` | https://github.com/ahardy11397/maze-solver | `71f014b5ee2d8ad947c7bd357cd45b753b94539a` |
| `payroll` | https://github.com/ahardy11397/payroll | `0a6b8c58cb1f398339127c75ee3423188914d07e` |
| `project-tracker` | https://github.com/ahardy11397/project-tracker | `e7e1d39e958d11de412d6622e9e856c786b2e117` |
| `spreadsheet-engine` | https://github.com/ahardy11397/spreadsheet-engine | `f9359c592a0ccadb5c38e3a67cc294764a111c1d` |

---

## Archived Bootstrap-Ladder Rungs

These repositories represent historical self-hosting rungs superseded by the
unified `compiler/` and `tools/` implementation.

| Repository | GitHub URL | Final Pinned SHA |
|---|---|---|
| `meme-tokenizer` | https://github.com/ahardy11397/meme-tokenizer | `7d4eed6f78813c34b8f66a549fa9bab57f091224` |
| `meme-canonical-checker` | https://github.com/ahardy11397/meme-canonical-checker | `c93012938f5d58c881c6571159c8e59ebddc43b9` |
| `meme-canonical-fixer` | https://github.com/ahardy11397/meme-canonical-fixer | `06c36dafab9bd04bfa227ae9ca78bbf8938dcb8c` |
| `meme-lock-check` | https://github.com/ahardy11397/meme-lock-check | `1a7e6fd5cd810462e536f97e1e4c59919c3a1fa5` |
| `meme-parser` | https://github.com/ahardy11397/meme-parser | `d84d3ef1327ba29256ba0205c8914c5561ec9294` |
| `meme-verify` | https://github.com/ahardy11397/meme-verify | `3deffbadbb1e0700fd748a052a6aa12f149c169d` |
| `meme-transpiler` | https://github.com/ahardy11397/meme-transpiler | `a5b9e246f5e3d4c55fc3347e8fc6e243c2e33374` |
