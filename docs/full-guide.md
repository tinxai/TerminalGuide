# 🍊 PageGuide Terminal: full guide

> This is the long version. For a short overview and install steps, see the [README](../README.md).

**Answers you can check.** Ask your coding agent a question about a PDF, a website,
a codebase or a log, and PageGuide shows the exact evidence: the highlighted passage,
the boxed element on the page, or the cited lines of code, with a plain-language
explanation beside it.

It brings the idea of the [PageGuide paper](https://pageguide.github.io/) to the terminal.

## What you can do

| Ask about | What you get |
|---|---|
| **A slide deck** | The cited words circled in red on the slide, in your own PowerPoint deck. See [slide decks](#open-slide-evidence-in-powerpoint-macos). |
| **A PDF or paper** | The exact passage highlighted on its page, in a color per claim. Open it in Skim. |
| **A website** | Screenshots with arrows pointing to the evidence, from a real browser run, including maps and charts drawn in a canvas. |
| **A codebase, log or CSV file** | Numbered callouts on the exact lines or rows, and a clickable diagram across files. |
| **A database** | The exact rows of a read-only query highlighted, from SQLite or a local or cloud Postgres such as Neon or Supabase. See [database results](#database-results). |
| **Several agents at once** | Every citation tagged with the agent that made it, a live inbox and full-screen dashboard, and a warning when two agents changed the same lines. See [running several agents](#running-several-agents-at-once). |
| **Jargon** | A plain-language explanation next to the original text. |

Several pieces of evidence for one answer open together: evidence list on the left,
explanation on the right.

## Quick start

You need **Python 3.9+** and macOS or Linux. [Herdr](https://herdr.dev) 0.9.3 or newer
is one way to click evidence open; WezTerm and iTerm2 work too (see
[Opening the evidence](#opening-the-evidence)).

**1. Install the skill**

```sh
npx skills add tinxai/pageguide_terminal -g
```

This uses the [skills](https://github.com/vercel-labs/skills) installer (Node.js 22.20+)
and works with Claude Code, Codex, Cursor, OpenCode and the other agents it supports.
Choose your agents when it asks, or pass `-a claude-code`. It installs the skill as
`pg`, so the command is `/pg` (Codex: `$pg`).

**2. Set up PDF and website support** (skip if you only need code, log and CSV evidence)

```sh
python3 ~/.claude/skills/pg/scripts/pageguide.py setup --launcher
```

Use the skill folder your agent installed to (for example `~/.agents/skills/pg`). This
creates a private Python environment with PyMuPDF, Pillow and Playwright, and downloads
Chromium. It is safe to run again, and `setup --check` only reports what is installed.
`--launcher` adds the `pg` command (used below); put `~/.local/bin` on your `PATH`. Other
options: `--no-browser` (skip Chromium), `--herdr`, `--macos-handler` and `--link-scheme`
(terminal setup, see [Opening the evidence](#opening-the-evidence)).

If you skip this step, the agent tells you and runs it the first time a PDF or website
task needs it.

To let OpenCode automatically connect to the local live-arrow tools for Numbers,
Weather and Stickies, run this once after installation:

```sh
python3 ~/.agents/skills/pg/scripts/pageguide.py setup --opencode-mcp
```

This installs the local MCP dependency, registers `pageguide-apps` globally in
OpenCode, and leaves app actions under the user's control. Existing OpenCode sessions
pick it up with `/reload`. macOS may ask once for Accessibility permission. The server
is allowlisted to those three apps and does not provide arbitrary desktop control.

<details>
<summary>Install from a clone instead (no Node.js)</summary>

```sh
git clone https://github.com/tinxai/pageguide_terminal.git
cd pageguide_terminal
python3 -m venv ~/.local/share/pageguide-pdf-venv
~/.local/share/pageguide-pdf-venv/bin/pip install 'PyMuPDF>=1.24' 'Pillow>=10' playwright
~/.local/share/pageguide-pdf-venv/bin/python -m playwright install chromium

# Claude Code
python3 install.py --skill-dir ~/.claude/skills/pageguide \
  --image-python ~/.local/share/pageguide-pdf-venv/bin/python --herdr
# Codex (default location is ~/.agents/skills/pageguide)
python3 install.py --image-python ~/.local/share/pageguide-pdf-venv/bin/python --herdr
export PATH="$HOME/.local/bin:$PATH"
```

Leave out `--herdr` if you don't use Herdr. `./setup.sh` is an all-in-one alternative
that also edits your shell startup file and configures Pi, but it does not create the
PDF and website environment.

</details>

**3. Try it**

```text
/pageguide read examples/papers/pageguide.pdf and cite the passage that says what current web agents lack
```

In Codex use `$pg ...`; in Pi use `/skill:pg ...`. If you installed with `npx`, use `/pg ...`.

## Example queries

```text
/pageguide read paper.pdf and explain its motivation, citing the passages
/pageguide find 2 mangos on amazon.com, my zipcode is 36830
/pageguide can you explain the codebase of this repo
/pageguide explain the jargon in your last answer, with examples
/pageguide find why the command failed in ./build.log
/pageguide in examples/csv/sales.csv, which row has the highest revenue? Cite that row and also explain why one revenue value is wrapped in quotes.
```

CSV and other text files are cited by row. PageGuide doesn't parse columns, so it
can't mark a whole column.

### Database results

PageGuide doesn't connect to a database. It saves the output of a read-only query
with `pg capture`, then cites the rows like any text file:

```text
/pageguide run "select id, email, total from orders order by total desc limit 5" read-only on my database with psql, save the result, and cite the row of the top spender
```

The agent runs the equivalent of
`pg capture -o orders.txt -- psql --csv -c "select ..."`. The database can be remote or
private, as long as your own `psql` can reach it (VPN or tunnel included). Keep
passwords out of the command by using `PGPASSWORD` or `~/.pgpass`, and add `limit`.

The result is a snapshot saved in plain text on your machine and read by the agent, so
use a read-only user and avoid sensitive columns. Highlights mark whole rows, not cells.

#### Set up a cloud database to try it

Checked with SQLite, Neon and Supabase (both Postgres). The free tiers and the names in
each dashboard change, so follow the current provider docs if a menu differs.

1. **Install `psql`.** On macOS: `brew install libpq`, then
   `export PATH=/opt/homebrew/opt/libpq/bin:$PATH`. On Debian or Ubuntu:
   `sudo apt install postgresql-client`.
2. **Create a project** on [Neon](https://neon.com) or [Supabase](https://supabase.com)
   and find its connection details (host, port, user, database, and the password you chose):
   - **Neon:** open the project and copy the connection string from **Connect**. The host
     ends in `neon.tech`. Neon's default role owns the database, so prefer a read-only role
     for anything real.
   - **Supabase:** click **Connect** and choose the **Session pooler**. The user looks like
     `postgres.<project-ref>` and the host like `aws-0-<region>.pooler.supabase.com`.
     The direct host (`db.<ref>.supabase.co`) is IPv6-only and fails on IPv4 networks.
3. **Set the details as environment variables** in your terminal, before starting your
   agent. Never paste the connection string into the chat, because it contains the password:

   ```sh
   export PGHOST=<host> PGPORT=5432 PGUSER=<user> PGDATABASE=<database> PGSSLMODE=require
   read -s PGPASSWORD && export PGPASSWORD    # type the password; it isn't shown
   psql -c "select 1"                         # should print a row
   ```

4. **Load fake data** (use test data, not real records):

   ```sh
   psql -c "create table orders(id int, email text, total numeric);
   insert into orders values (4012,'alice@example.com',9800),(3877,'bob@example.com',7450.5),(4190,'carol@example.com',6120),(3501,'dave@example.com',5990.25);"
   ```

5. **Ask the agent** from that same terminal, using the example query above. Ctrl-click
   the citation to see the row highlighted.

When you are done, delete the test project or reset its password.

## Checking one answer across apps

Real questions rarely live in one file. Ask one question that names several sources and the
answer comes back with a separate citation for each, so every claim can be checked in the
place it came from. Each citation opens the way its own type does: a slide in PowerPoint, a
PDF in Skim, everything else in the evidence pane.

| Use case | Ask something like | Evidence you get back |
|---|---|---|
| **Is the deck telling the truth?** | "Check `sales-review.pptx` against `orders.csv`. Which numbers on the slides are wrong?" | Each claim circled on its slide, next to the CSV rows that confirm or contradict it |
| **Why did the deploy fail?** | "Why did `build.log` fail, and which commit or code caused it?" | The failing log lines, the Git diff hunk, the retry code, and the vendor page that explains the error |
| **Contract versus reality** | "Does the invoice in `invoices.csv` match the price clause in `contract.pdf`?" | The clause highlighted on its PDF page and the invoice rows highlighted |
| **Policy check** | "Does what HR recorded in our database follow `remote-work-policy.pdf`?" | The policy sentence on its page and the exact database rows from a read-only query |
| **Paper claim versus code** | "The paper says it uses exponential backoff. Does `retry.py` do that?" | The paper passage highlighted and the function lines that implement it |
| **Review a data change** | "What did this PR change, and did the report numbers move?" | The diff, the query result before and after, and the slide or PDF that quotes the number |

A few things to know:

- Name the files or sources in your question. PageGuide reads only what you point it at.
- Each source gets its own link, so a wrong claim is checked at its source, not in a summary.
- For a slide deck, export it to PDF first and keep the `.pptx` next to it, and the agent can
  link the deck so a click opens PowerPoint (see
  [slide evidence](#open-slide-evidence-in-powerpoint-macos)).
- Email, chat and Excel or Word files are not supported yet. Export a spreadsheet to CSV, and
  a document to PDF, to cite them.

## Running several agents at once

When you run agents in parallel, in separate worktrees or panes, the hard part is judging
what each one did. PageGuide tags every citation with the agent that made it, the
repository and branch, and an optional label you choose, then collects them in one inbox:

```sh
pg inbox                       # newest evidence from every agent
pg inbox --agent codex         # one agent
pg inbox --repo app --since 2h # one repository, recent only
pg open --latest               # open the newest citation
pg inbox --watch               # leave it open in a pane; new evidence appears live
pg dashboard                   # full-screen view of every agent (below)
```

```text
  2m ago  codex · retry-fix · app@retry-fix  (2 citations)
          [1] Tests pass  https://pageguide.invalid/evidence/94f7.../1
 12m ago  claude · auth-refactor · app@auth-refactor  (1 citation)
          [1] Login flow changed  https://pageguide.invalid/evidence/ae44.../1
```

Open any link as usual. The inbox and the dashboard show who made each one
(`codex · retry-fix · app@retry-fix`). Claude Code, Codex, Pi and OpenCode are recognised automatically, including one started
from inside another. To name an agent's task, start it with `PAGEGUIDE_LABEL=auth-refactor`
(and `PAGEGUIDE_AGENT=...` for any other agent). Ask each agent to cite its completion
claims, such as the diff and the test output, and you can check them without reading five
transcripts.

### Try it in two minutes

```sh
git init -q demo && cd demo && seq 1 30 | sed 's/^/line /' > api.py
git add . && git commit -qm base
git worktree add -q ../auth  -b auth-refactor     # one worktree per agent
git worktree add -q ../retry -b retry-fix
sed -i.bak 's/^line 10$/line 10 AUTH/'  ../auth/api.py  && rm ../auth/api.py.bak
sed -i.bak 's/^line 10$/line 10 RETRY/' ../retry/api.py && rm ../retry/api.py.bak
pg conflicts      # reports the overlap and cites both edits side by side
pg dashboard      # in another pane
```

Then start an agent in each worktree (`PAGEGUIDE_LABEL=auth-refactor claude`, and so on) and
ask each one to cite what it changed. Their rows appear in the dashboard as they work.

### The dashboard

`pg dashboard` is a full-screen view in your terminal (no browser, works over SSH). Leave it
open in a pane while agents work:

```text
PageGuide dashboard  ·  3 agents  ·  3 new

▸ codex · retry-fix         1 new    just now  app@retry-fix  ⚠ overlaps auth-refactor
  claude · auth-refactor    1 new      2m ago  app@auth-refactor  ⚠ overlaps retry-fix
  pi · tests-fix             seen     12m ago  app@tests-fix

Evidence from codex · retry-fix  (app@retry-fix)
  ● [1] Retry added                                      just now
⚠ Same lines as auth-refactor: api.py
```

| Key | Action |
|---|---|
| `↑` `↓` | Choose an agent (or an evidence item once you press `→`) |
| `→` / `←` | Move into the evidence list / back to the agents |
| `Enter` | Open the evidence in the viewer; `q` brings you back here. On an agent row it opens the newest evidence you haven't opened yet |
| `r` / `u` | Mark an agent's evidence seen / new again |
| `x` / `X` | Stop the selected agent (asks first); `X` force-kills one that ignores `x` |
| `c` | Recheck overlaps now |
| `p` | Switch to the [plan view](#see-how-the-agents-relate) |
| `q` | Quit |

Each saved answer is one line, showing its first citation and `(+N more)`. Press `→` on it to
list its citations, `←` to fold it again, and `Enter` to open one. Agents are asked to cite only
the main evidence, so a long run does not bury the answer.

**Stopping an agent.** A `▶` after a name means that agent's process is still running. `x`
asks to stop it (`y` confirms, any other key cancels) by sending the normal "please quit"
signal; `X` force-kills if it ignores that. PageGuide checks that the process id still belongs to
that agent before sending anything, so it can't hit an unrelated program. This works only for
evidence made after this feature; older evidence has no recorded process. It stops the agent
itself; anything the agent already started may keep running.

**New** counts the evidence you haven't opened from the dashboard. It is remembered between
runs. The `⚠` warnings come from the same check as `pg conflicts` and refresh about every 15
seconds. `--agent`, `--repo`, `--branch` and `--label` narrow what it shows, and `--once`
prints a single frame as text.

### See how the agents relate

Parallel agents are rarely independent: the retry change should wait for the auth refactor.
PageGuide does not plan or run agents. You (or an agent you ask) keep the plan in a file, and
the dashboard **reads** it to show who waits for whom, as in ParallelPilot's planning step. A
plan is a short JSON file, by default `pageguide-plan.json` in your repo:

```json
{"name": "checkout", "tasks": [
  {"id": "schema", "title": "Fix the orders schema", "agent": "codex"},
  {"id": "auth",   "title": "Refactor login",        "agent": "claude", "depends_on": ["schema"]},
  {"id": "retry",  "title": "Add request retry",     "agent": "pi",     "depends_on": ["auth"]},
  {"id": "docs",   "title": "Update the docs",       "agent": "claude"}
]}
```

```sh
PAGEGUIDE_LABEL=auth claude     # start each agent in its own worktree, labelled with its task id
pg dashboard --plan plan.json   # or press p; it finds pageguide-plan.json in your repo, or $PAGEGUIDE_PLAN
pg plan plan.json               # just print the plan by waves (and check it is valid)
```

```text
PageGuide plan  ·  checkout  ·  1/4 done  ·  1 running

Needs attention
⚠ retry started before auth was marked done
⚠ auth and retry changed the same lines (api.py)
● docs is ready to start (claude)

Wave 1  (can start now)
▸ ✓ schema     codex    done            Fix the orders schema
  ○ docs       claude   ready to start  Update the docs
Wave 2  (after wave 1)
  ▶ auth       claude   running · 1 new Refactor login
    ↳ after schema ✓
Wave 3  (after wave 2)
  ◐ retry      pi       awaiting your review · 1 new
    ↳ after auth ▶
```

Tasks are grouped into waves, and **Needs attention** is your triage: an agent that started
before its dependency was marked done, two tasks that changed the same lines, work that stopped
and waits for your review, and tasks that can start now. An agent is matched to its task by its
label (`PAGEGUIDE_LABEL`). Status: `○` ready, `⏸` blocked, `▶` running, `◐` stopped with evidence
to review, `✓` done.

**PageGuide never edits your plan file.** A task is done when you put `"done": true` on it in the
file, or press `d` on it in the plan view, which is your own mark kept by the dashboard (like
the seen marks) and never written to the plan. Agents are told not to mark tasks done.

In the plan view: `↑↓` pick a task, `Enter` opens its newest evidence, `d` / `D` mark or unmark
done, `x` stops its agent, `r` marks its evidence seen, `p` or `Esc` goes back to the agent list.

### Spot conflicts between agents

Agents in separate `git worktree`s can edit the same lines without knowing it. From the main
repository:

```sh
pg conflicts                 # compares every worktree against main (or --base BRANCH)
```

```text
Base main · 3 worktrees

CONFLICT RISK  claude · auth-refactor  ×  codex · retry-fix
  both edited api.py  (lines 10-11 vs 11-12)
  git cannot merge the committed branches: api.py

no overlap     claude · auth-refactor  ×  tests-fix

Evidence for the overlapping lines (both sides stacked):
  [1] auth-refactor: lines 10-11  https://pageguide.invalid/evidence/a694.../1
  [2] retry-fix: lines 11-12      https://pageguide.invalid/evidence/a694.../2
```

It looks at each worktree's changes since it branched, **including uncommitted edits and new
files**, and reports a pair as a conflict risk only when both changed the same lines of the
base. Two agents touching different parts of one file show as "same file". Where branches are
committed, git itself is asked whether it can merge them (Git 2.38+). Each overlap is cited
with both sides stacked in one pane, so you can see the two edits next to each other.
`--json` prints the same for scripts, and `--no-cite` skips saving evidence. It compares line
positions, not meaning: two agents can still break each other's logic in different places.

Citations made before this feature have no owner and don't appear in the inbox. Evidence
from other machines isn't shared; the inbox lists this machine's.

## Make a hard answer easier to read

When an answer is hard to follow, ask for `/pg clarify`. It works only on the text you point
at (the last answer in this session, a file, or text you paste) and does nothing on ordinary prompts.

The hard spots are marked in the original text, each with a plain version beside it. The agent
picks spots such as stacked nouns ("horror movie soundtrack generator"), made-up phrases, nouns
used as verbs ("calendar it"), figurative wording and dropped "that". Sentences over 30 words are
flagged by the tool itself, not by the model. Open the links like any other evidence.

```bash
pg clarify answer.md --flags spots.json     # --max-words N changes the sentence limit
```

## Fewer repeated explanations

PageGuide remembers the jargon it has already explained, so agents gloss only what is new
to you. The list is one local file, shared by Claude Code, Codex and Pi.

```bash
pg terms check backoff idempotent     # new / explained / regloss / known
pg terms add backoff "waiting before trying again"
pg terms known idempotent             # stop explaining it, for good
pg terms forget backoff               # explain it again next time
pg terms list                         # this project's terms (--all for every project)
```

A term the agent explained is not repeated for 30 days, then it gets one short reminder.
Only `known` is permanent, and only you set it. Terms are kept per project by default
(`--global` for all), because words like "pipeline" mean different things in different repos.
The file is `~/.local/state/pageguide/terms.json`; it stays on your machine.

## Talk to your agent

Speak your next message instead of typing it. `pg voice` records from the microphone until
you press Enter, turns it into text on your Mac with a local Whisper model (nothing is
uploaded), prints it and copies it, so you can paste it as your message to Claude Code,
Codex or Pi. It is also the way to start an app task by voice, such as "open Numbers and add
the totals from column B".

```bash
pg voice --install            # once: adds the speech-to-text engine (the small model downloads on first use)
pg voice                      # speak, then press Enter
pg voice --seconds 10         # stop by itself after 10 seconds
pg voice --file note.m4a      # transcribe a recording you already have
```

macOS asks once to let your terminal use the microphone. English is the default; for another
language use `--model small --language fr`. This is input only: PageGuide does not send the
text to the agent for you, and it does not steer a running agent yet.

## Opening the evidence

Evidence appears as numbered links in the agent's answer. The links are IDs for evidence
saved on your machine, not web addresses, so a browser can't open them (it shows "site
can't be reached"). Set up your terminal once so a click opens the evidence instead:

| Terminal | Open a citation | One-time setup | Link type |
|---|---|---|---|
| [Herdr](#herdr) | Ctrl-click | `pg setup --herdr` | `https://pageguide.invalid/...` |
| [WezTerm](#wezterm) | Shift-click | `pg setup --wezterm` | `https://pageguide.invalid/...` |
| [iTerm2](#iterm2-macos) (macOS) | Cmd-click | `pg setup --macos-handler` | `pageguide://...` |
| [tmux and others](#tmux-and-other-terminals) | copy the link, run `pg open` | none | `https://pageguide.invalid/...` |

The link type is picked for you: Herdr and WezTerm run a click handler on the `https` link,
while iTerm2 can't, so there the link opens a small helper app. Neither is a real web
address. Hold the modifier shown when you click, because plain clicks may go to the agent.

`pg` is the command added by `setup --launcher` in the quick start. Restart your agent
after changing a setting. Updating the skill with `npx skills update` resets the Herdr
setup, so run `pg setup --herdr` again.

### Herdr

Needs [Herdr](https://herdr.dev) 0.9.3 or newer, both the program and the running server.

```sh
pg setup --herdr
```

Hold **Ctrl** and click a citation (Ctrl also on macOS). It opens in a pane over the
current one.

### WezTerm

One command adds the click handler to your WezTerm config:

```sh
pg setup --wezterm
```

It puts the handler above the `return config` line in `~/.wezterm.lua` (or creates the file),
keeps a backup next to it (`~/.wezterm.lua.bak-pageguide`), and does nothing if the handler is
already there. `pg setup --remove-wezterm` takes it out again. If your config has no
`return config` line, it stops and tells you, without touching the file.

Prefer to do it by hand? The handler is one small file in this repo,
**[`skills/pageguide/wezterm/pageguide.lua`](../skills/pageguide/wezterm/pageguide.lua)**. Copy
everything in it and paste it into `~/.wezterm.lua` above `return config`. It needs `pg` at
`~/.local/bin/pg`; create it with `pg setup --launcher`.

WezTerm reloads the file by itself. **Hold Shift and click** a citation. The installed
binding opens the link directly instead of completing a text selection, including when an
agent captures normal mouse input. The evidence opens in a new tab, and `q` closes it. Other
links still open in your browser.

### iTerm2 (macOS)

```sh
pg setup --macos-handler
```

This builds a small helper app, `~/Applications/PageGuide Link Handler.app`. iTerm2 can't run
code when you click a link, so in iTerm2 only, citations use `pageguide://` links that macOS
passes to the helper. **Cmd-click** a citation and the helper opens a new iTerm2 window
showing the evidence (Terminal.app if iTerm2 isn't installed). macOS asks once to let the
helper control iTerm2; allow it. `q` closes the window. Restart your agent after setup.

Herdr and WezTerm keep their normal `https` links, so the same machine can use all three.
The link type is chosen per terminal; force one with `pg setup --link-scheme https` or
`pageguide`, and go back with `--link-scheme auto`. Remove the app with
`pg setup --remove-macos-handler`.

### tmux and other terminals

Copy a citation link and run `pg open` in another pane, or `pg open --popup` inside tmux. If
the agent shows only `[1]`, ask it to "print the raw citation links". More in
[other terminals](other-terminals.md).

### In the viewer

| Key | Action |
|---|---|
| `q` / `Esc` | Close |
| `n` / `p` | Next or previous evidence |
| `o` | Compare with the original page or screenshot |
| `d` / `t` | Show the explanation / the extracted text |
| `x` | Open the PDF in Skim (macOS, PDF evidence) |

### Open PDF evidence in Skim (macOS)

[Skim](https://skim-app.sourceforge.io/) shows the full paper with native highlights and
your explanation attached as notes. To make a click on a PDF citation open Skim instead of
the pane:

```sh
mkdir -p ~/.config/pageguide && echo skim > ~/.config/pageguide/open-pdf-in
```

Delete the file to go back. You can also export one yourself:
`pg pdf skim CITATION_URL -o NEW_FOLDER --open`. macOS may ask you to allow Automation
the first time.

### Open slide evidence in PowerPoint (macOS)

Export the deck to PDF (one page per slide), then cite it and name the deck it came from:

```sh
pg pdf cite deck.pdf --slides --pptx deck.pptx --page 3 --quote 'exact words' \
  --note 'why it matters' -o NEW_FOLDER
```

To make a click on that citation open the deck in PowerPoint, on that slide, with the cited
words circled in red:

```sh
mkdir -p ~/.config/pageguide && echo powerpoint > ~/.config/pageguide/open-pdf-in
```

PageGuide never edits your deck. It saves a marked copy under
`~/.local/state/pageguide/evidence/pptx`, opens that, and deletes it when you close it in
PowerPoint (copies older than 7 days are also cleaned up). Other citations still open as before. Or do it by hand:
`pg pdf pptx CITATION_URL -o marked.pptx --open`. The deck needs the same slide count as the
PDF (hidden slides are not exported), and it must not change after you cite it.

## Apple Numbers and Calendar evidence

On macOS, PageGuide can create a checked Apple Numbers workbook, highlight the
selected revenue row, and print a terminal citation:

```sh
pg numbers demo --select lowest --cite --screenshot -o ~/Desktop/PageGuide-Numbers-Demo.numbers
./tests/test-numbers-app-evidence.sh  # screenshot + normal text evidence
```

It can also create ten private half-hour events in a dedicated `PageGuide Demo`
calendar and return one terminal citation per event:

```sh
pg calendar demo --cite --screenshot
./tests/test-calendar-app-evidence.sh  # screenshot + ten normal text citations
./tests/test-numbers-mcp-evidence.sh   # same toy task through real MCP stdio
./tests/test-calendar-mcp-evidence.sh  # same toy task through real MCP stdio
```

The Calendar events have no attendees or alerts. `--screenshot` embeds the actual
application window in every returned citation, so the terminal evidence pane opens
visually; press **D** there for the checked text details. Both helpers refuse to
replace their managed output by default; use `--force` only when replacement is intended.

Five additional local macOS toy tasks have real MCP stdio tools, normal text evidence,
and native-window screenshot evidence. MCP responses also contain an ordered `steps`
list: connection, relevant button/control, and verified result. Guide responses support
`guide_path="manual"` (return one browsable bundle of safe/reversible steps and stop
at a human checkpoint) and `guide_path="auto"` (perform safe steps while retaining every
arrowed before/after frame, pausing only for user-confirmation boundaries). Reversible
bundle preparation requires verified rollback; unsafe or unspecified actions are never
pre-executed. Every step highlights its Action/Observed
text lines and has a screenshot with a bright target rectangle that opens on a focused crop,
so reviewers can inspect the interaction instead of only the final state. The MCP
`live_arrow_guide` tool can also run ordered accessible targets (or verified global screen
rectangles) through `bigarrow point --until-click`: clicking the highlighted control advances
immediately to the next no-animation arrow. Closing an arrow or losing a target stops the
sequence. When several files are open, a target `window`/`document` focuses the exact file
before drawing its arrow. Terminal evidence remains authoritative:

```sh
./tests/test-voice-memos-mcp-evidence.sh  # opens without recording
./tests/test-capcut-mcp-evidence.sh       # opens without import/export/publish
./tests/test-stickies-mcp-evidence.sh     # creates a local PageGuide note
./tests/test-quicktime-mcp-evidence.sh    # opens a generated one-second test tone
./tests/test-weather-mcp-evidence.sh      # auto: searches for San Francisco
PAGEGUIDE_GUIDE_PATH=manual ./tests/test-weather-mcp-evidence.sh  # waits on one highlighted action
```

Voice Memos and CapCut may expose existing item names in their windows. Their screenshot
tests therefore require `PAGEGUIDE_ALLOW_PRIVATE_APP_SCREENSHOT=1` after review. Run all
five with `tests/test-native-apps-mcp-evidence.sh all` and that environment variable.

## Requirements

| Needed for | Requirement |
|---|---|
| Everything | Python 3.9+, macOS or Linux |
| Installing with `npx skills` | Node.js 22.20+ |
| Ctrl-click in Herdr | [Herdr](https://herdr.dev) 0.9.3+ (client **and** running server) |
| Shift-click in WezTerm | WezTerm with the handler above |
| Cmd-click in iTerm2 | macOS, iTerm2 (or Terminal.app) and the helper app |
| Evidence images in the pane | A terminal with Kitty graphics, such as Ghostty or Kitty |
| Circling slide evidence in PowerPoint | macOS, PowerPoint and python-pptx (installed by `setup`) |
| Spotting conflicts between agents | Git; Git 2.38+ also lets it confirm that committed branches cannot merge |
| PDF highlighting | PyMuPDF 1.24+ and Pillow 10+ (step 2) |
| Website tasks | Playwright and Chromium (step 2) |
| Open PDFs in Skim | macOS and the Skim app |
| Visual questions | Internet access to the PixelRAG API (a Wikipedia-based image index) |

Code, log and diff evidence need no extra packages and no API key.

## Update and uninstall

```sh
npx skills update                              # installed with npx
git pull --ff-only && python3 install.py ...   # installed from a clone
./remove.sh                                    # removes the skill, CLI and saved evidence
```

## If something doesn't work

- **A link opens a "site can't be reached" page.** Expected in a browser. Set up your
  terminal as in [Opening the evidence](#opening-the-evidence), or run `pg open LINK`.
- **`plugin requires Herdr 0.9.3 or newer`.** Run `herdr update` from a plain terminal outside
  Herdr, then `herdr server stop` (this closes your panes) and start Herdr again. Updating
  the program is not enough, because the old server keeps running. Check with `herdr status`.
- **No Ctrl-click, or a missing evidence pane.** Run `herdr plugin list` and look for
  `pageguide.evidence`. See [troubleshooting](troubleshooting.md).
- **Website tasks fail with "Executable doesn't exist" for a Chromium build such as
  `chromium_headless_shell-1208`, though Chromium is installed.** Playwright needs the exact
  browser build that matches its own version. The browser cache
  (`~/Library/Caches/ms-playwright` on macOS) is per user, not per terminal or agent, so
  WezTerm, iTerm2, Claude and Pi all see the same builds, one for each Playwright version that
  downloaded one (for example 1148, 1223 and 1248). The error means this run used a Python whose
  Playwright wants a build you don't have. The usual cause is a different `python3` first on your
  `PATH` (Anaconda, pyenv) with its own Playwright. Another agent can work at the same time if
  its Python matches a build already in the cache. Find out which Python was used with
  `python3 -c "import sys; print(sys.executable)"`, then either:
  - run PageGuide with the Python that `pg setup` prepared, which has the matching browser:
    `~/.local/share/pageguide-pdf-venv/bin/python ~/.claude/skills/pg/scripts/pageguide.py web ...`, or
  - install the missing build for that Python: `python3 -m playwright install chromium`.

  `pg setup --check` shows whether the setup environment has its browser.
- **A link is broken across two lines and clicking it fails.** A long link can be split by the
  terminal. New links are short (about 50 characters) so this is rare, and clicking only the first
  half now opens your newest evidence, where `n` / `p` move between that answer's citations.
  Copying the whole link, even across the line break, and running `pg open` also works, as does
  `pg open --latest`. Older, longer links keep working.
- **A PDF quote isn't found.** Quotes must match the page text exactly, one column at a time.
  Scanned PDFs need OCR, which isn't supported.

## More

- [Full reference](reference.md): every feature, option and viewer control
- [Skill instructions](../skills/pageguide/SKILL.md) and [references](../skills/pageguide/references)
- [Examples](../examples): a sample paper, slides, web runs and diagrams
- Tests: `python3 -m unittest tests.test_pageguide   # run one test file at a time`

PageGuide the paper: [arXiv:2604.23772](https://arxiv.org/abs/2604.23772).
