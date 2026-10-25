# Research-paper and Skim demo

- `pageguide.pdf`: original 23-page PageGuide paper, downloaded from
  <https://arxiv.org/pdf/2604.23772> during this session (the saved version's
  source hash is recorded in `evidence.json`).
- `pageguide-highlighted.pdf`: the full paper with six native PageGuide highlight
  annotations, explanatory notes and evidence bookmarks on pages 4–6.
- `evidence.json`: the six numbered explanations, exact quotes, colors, page
  numbers and original PDF hash. Its PDF path is relative to this folder.
- `open-in-skim.applescript`: opens a specified PDF at a one-based page number
  on macOS with Skim installed.

From the repository root on your Mac:

```sh
osascript examples/papers/open-in-skim.applescript \
  "$PWD/examples/papers/pageguide-highlighted.pdf" 6
```

For new local evidence and a fresh explanation:

```text
$pg explain examples/papers/pageguide.pdf. Explain the system's workflow and show highlighted supporting passages in one PDF evidence pane. Open the highlighted PDF in Skim.
```

This is a portable PDF demo, not a copy of server-specific native citation URLs.
The source PDF stays unchanged. The highlighted copy retains all pages and
selectable text; it is not a flattened screenshot.
