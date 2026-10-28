# OpenClaw GitHub diagram example

This example records the command and validation steps used to create and reopen a source-linked OpenClaw architecture diagram with PageGuide.

## Generate a fresh workspace

Run the following as a coding-agent prompt. The literal `$explain` marker is required before PageGuide may fetch GitHub source:

```text
$pg $explain https://github.com/openclaw/openclaw explain this codebase for me
```

PageGuide should:

1. Resolve the repository ref to an immutable commit.
2. Mirror only the architecture-relevant files into a temporary task directory.
3. Build a multi-file workspace with `view: "diagram"`.
4. Link every component to a checked source annotation and commit-pinned GitHub URL.
5. Save the immutable workspace snapshot before safely deleting the temporary mirror.

The recorded example analyzed commit:

```text
d552a038cf279176621be1c1c1c369a856767325
```

Its machine-local workspace citation is:

```text
https://pageguide.invalid/evidence/e106247672574318aa494612ac39a38f/1
```

The `.invalid` URL is a local evidence identifier, not a public website. A fresh run creates a new local identifier.

## Restore the saved example

The local archive created for this example is:

```text
~/pageguide-archives/openclaw-archify-pageguide-20261027-220731.tar.gz
```

Extract it and restore the embedded snapshots:

```bash
mkdir -p ~/pageguide-archives/restored
tar -xzf ~/pageguide-archives/openclaw-archify-pageguide-20261027-220731.tar.gz \
  -C ~/pageguide-archives/restored

PAGEGUIDE_ROOT=/path/to/pageguide_terminal \
  ~/pageguide-archives/restored/codebase-explanations/snapshot-archive.sh restore
```

Open the OpenClaw workspace:

```bash
PAGEGUIDE_ROOT=/path/to/pageguide_terminal \
  ~/pageguide-archives/restored/codebase-explanations/snapshot-archive.sh open openclaw
```

With the snapshot restored, its citation can also be Ctrl-clicked in Herdr.

## Test the archive

```bash
PAGEGUIDE_ROOT=/path/to/pageguide_terminal \
  ~/pageguide-archives/restored/codebase-explanations/test-snapshot-archive.sh
```

Expected output:

```text
PASS: checksums, isolated restore, workspace hashes, quotes, and diagram graph references validate.
PASS: archived citation URLs remain stable.
```

The test uses a temporary `XDG_STATE_HOME`, restores both snapshots without touching normal PageGuide state, and validates source hashes, annotation ranges, exact quotes, and graph references.

## Exercise the diagram

After opening the workspace:

- Press **G** to enter or leave the staged architecture diagram.
- Click a component or press **Enter** to open its exact source evidence.
- Press **F** to trace the selected component's direct relationships.
- Press **A** to show all authored connectors.
- Press **+** or **-** to expand or compact component cards.
- Click a connector to highlight the route and both endpoints.
- Press **Escape** to back out one semantic level; press **0** to restore the system map.
- Press **Q** to close the workspace.

## What the diagram should show

The main verified path is:

```text
CLI entry
  → exclusive Gateway owner
  → HTTP/WebSocket transport
  → typed RPC registry and authorization
  → agent/session routing
  → serialized session agent loop
  → core and plugin tools
  → runtime event bridge
  → channel-aware durable delivery
  → transcript and state persistence
```

Plugin relationships should also connect into the RPC registry and tool surface. Selecting a component must open the corresponding source range from the embedded snapshot, even when the temporary GitHub mirror no longer exists.
