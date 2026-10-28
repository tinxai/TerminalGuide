# Archify GitHub diagram example

This example records the command and validation steps used to create and reopen a source-linked Archify architecture diagram with PageGuide.

## Generate a fresh workspace

Run the following as a coding-agent prompt:

```text
$pg $explain https://github.com/tt-a1i/archify explain the architecture behind this codebase
```

The literal `$explain` marker is required. PageGuide must not fetch the repository for a bare URL, `$pg` plus a URL, or ordinary `explain` text without the marker.

PageGuide should:

1. Resolve the GitHub ref to an immutable commit.
2. Select architecture-relevant files rather than mirroring the entire repository.
3. Build a multi-file workspace with an authored source-linked flow diagram.
4. Save the workspace snapshot with exact quotes and commit-pinned source links.
5. Remove the temporary mirror only after the snapshot is saved successfully.

The recorded example analyzed commit:

```text
81c6be8d87090670c45d08a8f97f9d29c5af0bec
```

Its machine-local workspace citation is:

```text
https://pageguide.invalid/evidence/7354534812b34d5cad79cf7c915009e9/1
```

The citation is a local routing identifier. It is not hosted at a public web address, and a fresh generation creates a different identifier.

## Restore the saved example

Extract the saved bundle:

```bash
mkdir -p ~/pageguide-archives/restored
tar -xzf ~/pageguide-archives/openclaw-archify-pageguide-20261027-220731.tar.gz \
  -C ~/pageguide-archives/restored

PAGEGUIDE_ROOT=/path/to/pageguide_terminal \
  ~/pageguide-archives/restored/codebase-explanations/snapshot-archive.sh restore
```

Open the Archify workspace:

```bash
PAGEGUIDE_ROOT=/path/to/pageguide_terminal \
  ~/pageguide-archives/restored/codebase-explanations/snapshot-archive.sh open archify
```

## Test the saved snapshot

Run the shared isolated test:

```bash
PAGEGUIDE_ROOT=/path/to/pageguide_terminal \
  ~/pageguide-archives/restored/codebase-explanations/test-snapshot-archive.sh
```

Expected output:

```text
PASS: checksums, isolated restore, workspace hashes, quotes, and diagram graph references validate.
PASS: archived citation URLs remain stable.
```

The restore operation uses private file permissions and refuses symbolic-link destinations or an existing snapshot with different bytes.

## Exercise the diagram

After opening the workspace:

- Press **G** to open the staged diagram.
- Click a stage to isolate its subsystem.
- Click a component or press **Enter** to open its exact file and annotated lines.
- Press **F** to show direct incoming and outgoing relationships.
- Press **A** to toggle every authored connection.
- Press **+** or **-** to switch between expanded cards and the compact dashboard.
- Click a relationship label to retain the full map while highlighting its endpoints.
- Press **Escape** or **0** to return to the complete system map.
- Press **Q** to close.

## What the diagram should show

The native-diagram pipeline should read approximately as:

```text
Agent artifact selection
  → Archify CLI dispatcher
  → finalize delivery gates
  → shared input and schema validation
  → type-specific layout/compiler
  → SVG
  → shared standalone HTML publisher
  → filesystem identity checks
  → embedded interactive viewer
```

A separate explainer branch should show:

```text
Markdown explainer
  → preparation and dependency freezing
  → evidence-aware page rendering
  → compressed embedded child viewers
```

Each component must open an embedded source snapshot and a commit-pinned GitHub link. The interaction must continue to work after the temporary GitHub mirror has been safely removed.
