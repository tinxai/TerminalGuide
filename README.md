<h1 align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
    <img src="docs/images/hero-light.png" alt="PageGuide Terminal" width="720">
  </picture>
</h1>

<p align="center"><b>Checkable answers from your coding agents, directly in your terminal.</b></p>

PageGuide makes your AI agent **show its evidence**, not just an answer:

- **See the proof.** The highlighted words, the arrow on the page, the exact lines of code. Click a citation, see the source.
- **Get guided.** A big arrow walks you click by click through Mac apps.
- **Stay private.** It runs in your terminal and keeps everything on your machine.

It brings the idea of the [PageGuide paper](https://pageguide.github.io/) to the terminal.

<p align="center"><img src="docs/images/overview.png" alt="PageGuide: answers you can check, in your terminal. Features: PDF highlights in Skim, proof on a website, a codebase as a diagram, a dashboard for many agents, and step-by-step big arrow guides." width="900"></p>

<p align="center">
  <img alt="version" src="https://img.shields.io/badge/version-v0.1.0-e8590c">
  <img alt="python" src="https://img.shields.io/badge/python-3.9%2B-3776ab">
  <img alt="platform" src="https://img.shields.io/badge/platform-macOS%20%7C%20Linux-555">
  <img alt="agents" src="https://img.shields.io/badge/works%20with-Claude%20Code%20%7C%20Codex%20%7C%20OpenCode%20%7C%20Pi-6e40c9">
  <img alt="privacy" src="https://img.shields.io/badge/evidence-stays%20on%20your%20machine-2da44e">
</p>

<p align="center">
  <a href="https://discord.gg/F8C4tzCE5q"><img alt="Discord" src="https://img.shields.io/badge/DISCORD-5865F2?style=for-the-badge&logo=discord&logoColor=white"></a>
  <a href="https://x.com/tin_ng_qn"><img alt="Creator on X" src="https://img.shields.io/badge/CREATOR%20ON%20X-000000?style=for-the-badge&logo=x&logoColor=white"></a>
</p>

<h2><img src="docs/images/h-install.png" alt="Install" width="100%"></h2>

You need a Mac or Linux machine with **Python 3.9+** and **Node.js 22.20+**.

**Easiest: let your agent install it.** Works with Claude Code, Codex, OpenCode and Pi.
Paste this to your agent:

```text
Install PageGuide for me by reading https://raw.githubusercontent.com/tinxai/pageguide_terminal/main/llms.txt
```

Then try: `/pg read examples/papers/pageguide.pdf and cite the passage that says what current web agents lack`.
Prefer to do it yourself? Follow the steps below.

**1. Install the skill**

```sh
npx skills add tinxai/pageguide_terminal -g
```

It works with the agents the installer lists. Choose yours, or add `-a claude-code`. The
command to use afterwards is `/pg` (in Codex, `$pg`).

**2. Set up PDF and website support** (skip it if you only need code and logs)

```sh
python3 ~/.claude/skills/pg/scripts/pageguide.py setup --launcher
```

This creates a private Python environment, downloads a browser for website tasks, and adds
the short `pg` command. It is safe to run again. Put `~/.local/bin` on your `PATH`.
(For Codex and others the skill folder is `~/.agents/skills/pg`.)

**3. Make citations clickable** (once, depending on your terminal)

| Terminal | Open a citation | Set up once with |
|---|---|---|
| Herdr | Ctrl-click | `pg setup --herdr` |
| WezTerm | Shift-click | `pg setup --wezterm` |
| iTerm2 | Cmd-click | `pg setup --macos-handler` |
| tmux or any other | copy the link, run `pg open LINK` | nothing |

The links look like `https://pageguide.invalid/...`. They are IDs for evidence saved on
your machine, not web pages, so a browser can't open them. Use one of the ways above.
Details: [Opening the evidence](docs/full-guide.md#opening-the-evidence).

**Reading PDFs? Use Skim (Mac, recommended).** A PDF page shown as an image inside a terminal
can be small or blurry. [Skim](https://skim-app.sourceforge.io/) is a free PDF reader that shows
the whole paper sharp, with the highlight and your explanation attached as notes. Turn it on
once, and clicking a PDF citation opens Skim at the cited page:

```sh
mkdir -p ~/.config/pageguide && echo skim > ~/.config/pageguide/open-pdf-in
```

Delete that file to go back to the in-terminal view. (Slide decks can open in PowerPoint instead:
use `powerpoint` in place of `skim`. More in the [full guide](docs/full-guide.md#open-pdf-evidence-in-skim-macos).)

**4. Try it**

```text
/pg read examples/papers/pageguide.pdf and cite the passage that says what current web agents lack
```

Click the citation it returns. The passage opens highlighted on its page (see the first
demo below).

<h2><img src="docs/images/h-demos.png" alt="See it in action" width="100%"></h2>

Real recordings of PageGuide. Each one starts with what you type.

<h3><img src="docs/images/h-pdf.png" alt="Don't trust the answer. See the page it came from." width="100%"></h3>

*Every claim comes with its proof, so you can check it in one click.*

```text
/pg cite the passage that says what current web agents lack
```

<p align="center"><img src="docs/images/skim-pdf.gif" alt="Skim opens the paper on the cited page, then zooms to the yellow highlight on the words: Answer not verifiable from the page" width="820"></p>

> **Skim opens your paper on the right page, with the exact words highlighted in yellow.** Sharp text, real PDF, and your explanation attached as a note.

<h3><img src="docs/images/h-web.png" alt="Find a fact on a website, with proof." width="100%"></h3>

*A real browser run, with an arrow on the exact words.*

```text
/pg find Nevado Mismi on the Amazon River Wikipedia page
```

<p align="center"><img src="docs/images/web-evidence.gif" alt="An orange arrow points at the words Nevado Mismi on a Wikipedia page; pressing O shows the original screenshot and N moves to the next match" width="760"></p>

> **An arrow on the evidence, plus the untouched screenshot.** Press `O` to compare, `N` for the next match.

<h3><img src="docs/images/h-code.png" alt="Understand a whole codebase in one picture." width="100%"></h3>

*From a wall of files to a diagram where every box links to its code.*

```text
/pg explain the code in this repo
```

<p align="center"><img src="docs/images/code-diagram.gif" alt="A diagram of the whole pipeline: clicking a box shows its evidence, and its link opens the exact lines in pageguide.py; another box opens pdf_evidence.py" width="900"></p>

> **Click a box, see its evidence. Click again, land on the exact lines.** Different boxes point into different files, so you can check each claim at its source. (This is PageGuide explaining its own code.)

<h3><img src="docs/images/h-agents.png" alt="Keep track of many agents at once." width="100%"></h3>

*Several agents in parallel: see who did what, and what you haven't reviewed yet.*

```sh
pg inbox          # newest evidence from every agent
pg dashboard      # full-screen live view
pg conflicts      # did two agents edit the same lines?
```

<p align="center"><img src="docs/images/dashboard.gif" alt="The dashboard lists three agents and their new evidence; pressing r marks one as seen and u marks it new again" width="640"></p>

> **One row per agent, with a count of what's new.** `r` marks it seen, `u` marks it new again. (Demo data.)

Every citation records which agent, repository and branch made it. Details: [the full guide](docs/full-guide.md#running-several-agents-at-once).

<h2><img src="docs/images/h-examples.png" alt="Example questions" width="100%"></h2>

```text
/pg read paper.pdf and explain its motivation, citing the passages
/pg find 2 mangos on amazon.com, my zipcode is 36830
/pg explain the code in this repo
/pg find why the command failed in ./build.log
/pg in examples/csv/sales.csv, which row has the highest revenue?
/pg explain the jargon in your last answer, with examples
```

<h2><img src="docs/images/h-arrow.png" alt="Step-by-step guides on your Mac (big arrow)" width="100%"></h2>

Ask "how do I…" and PageGuide shows you the way with a **big arrow** drawn on the screen.
It points at one button at a time. You click it, and the next arrow appears. Nothing is
clicked for you, and every step is also saved as a screenshot you can open later.

```text
/pg show me step by step how to add a filter in Numbers
/pg show me step by step how to search for Tokyo in Weather
```

<p align="center"><img src="docs/images/big-arrow.gif" alt="A big orange arrow points at the close button of a Stickies note labelled Step 1: close the note, then at the collapse button labelled Step 2: or collapse it" width="640"></p>

> **A big arrow on one control at a time, with the step written on it.** Here it points at a
> Stickies note's **close** button, then its **collapse** button.

**Tested with:** Apple **Numbers**, **Weather** and **Stickies**.

**Set it up once:**

1. Install the arrow tool: `brew install franzenzenhofer/tap/bigarrow`
2. In System Settings → Privacy & Security, allow **Accessibility** and **Screen
   Recording** for your terminal. `bigarrow doctor` tells you which are missing.
3. Connect the app tools to your agent, then restart the agent.
   - Claude Code: `./test-big-arrow/test-claude-code.sh --local --check-only` (it installs and
     checks everything, and prints three PASS lines when ready)
   - OpenCode: `pg setup --opencode-mcp`

More in [live on-screen arrows](docs/live-arrow-evidence.md).

**Websites and Chrome.** PageGuide can record a website walkthrough with its own browser
(`pg web`) and give you the screenshots afterwards. A live arrow in **your own Chrome** works
too, but only by screen position for now, and it is not part of the supported-apps list yet.
Chrome hides page buttons from the arrow tool unless you start it with
`--force-renderer-accessibility`.

<h2><img src="docs/images/h-diff.png" alt="Semantic Git diff: watch your Git changes, explained live" width="100%"></h2>

Keep a running, plain-language summary of your working tree while you code. Each time
your edits settle, PageGuide hands the diff to your coding agent — as **untrusted data,
with tools disabled** — and prints one short, cited bullet per changed file. It never
edits, stages, reverts, or commits anything.

```text
pg diff --watch              # explains every change; refreshes when you save
pg diff --once               # one summary (handy in scripts)
pg diff --staged             # explain the staged diff instead (git diff --cached)
pg diff --worktree feature   # point at a linked worktree by branch, folder, or path
```

<p align="center"><img src="docs/images/diff-watch.gif" alt="Running pg diff --watch: the command is typed, the agent is shown explaining the changes, then a CHANGES list appears with one cited bullet per changed file ending in an (Lx-Ly) link and its +N -N counts; Ctrl+clicking the (L18-L31) link opens the code workspace on src/auth.py with those exact lines highlighted and the cited note shown" width="820"></p>

> **Every bullet ends in a Ctrl-clickable `(Lx-Ly)` evidence link** to the exact lines
> that back it, with `+N`/`-N` counts. Press `Ctrl-C` to stop.

Limitations: diffs are capped at 2 MiB (truncation is shown); binary, symlink, oversized,
and deleted files appear as metadata, not contents; and it needs an installed coding agent
(Pi → OpenCode → Codex → Claude Code, or pass `--agent`).

<h2><img src="docs/images/h-fix.png" alt="If something doesn't work" width="100%"></h2>

- **A link shows "site can't be reached" in a browser.** Expected. Open it in your terminal
  as in step 3, or run `pg open LINK`.
- **A website task says Chromium is missing.** Run `pg setup` again, and check with
  `pg setup --check`.
- **No arrow appears.** Run `bigarrow doctor` and fix any permission it reports. The Mac
  app must be visible on the screen where you run it.
- **A PDF quote isn't found.** Quotes must match the page text exactly. Scanned PDFs need
  OCR, which isn't supported.

More fixes: [troubleshooting](docs/troubleshooting.md).

<h2><img src="docs/images/h-update.png" alt="Update and remove" width="100%"></h2>

```sh
npx skills update      # update
./remove.sh            # remove the skill, the pg command and saved evidence
```

**Stay updated**

- **Get release notifications:** at the top of this GitHub page, select **Watch → Custom →
  Releases**. Starring the project does not subscribe you to releases.
- **See what changed:** [Release notes](https://github.com/tinxai/pageguide_terminal/releases).
- **Use a feed reader:** [Subscribe to the release feed](https://github.com/tinxai/pageguide_terminal/releases.atom).

<h2><img src="docs/images/h-more.png" alt="More" width="100%"></h2>

- [Full guide](docs/full-guide.md): every feature in detail (databases, slide decks, Skim,
  plans for parallel agents, terminal setup)
- [Reference](docs/reference.md), [skill instructions](skills/pageguide/SKILL.md) and
  [examples](examples)
- Tests: run one file at a time, for example `python3 -m unittest tests.test_pageguide`

<h2><img src="docs/images/h-community.png" alt="Community" width="100%"></h2>

Questions, ideas or something to show? **[Join the PageGuide Discord](https://discord.gg/F8C4tzCE5q).**
Follow the creator on [X](https://x.com/tin_ng_qn).

- **#help:** stuck on install or a feature? Tell us your OS, terminal and agent.
- **#show-your-setup:** share screenshots of your terminal, Skim or dashboard.
- **#feedback, #feature-requests, #bug-reports:** tell us what to build or fix.
- **#dev-updates and #contributing:** follow releases and help build PageGuide.

<h2><img src="docs/images/h-references.png" alt="References" width="100%"></h2>

- The idea comes from the [PageGuide paper](https://pageguide.github.io/)
  ([arXiv:2604.23772](https://arxiv.org/abs/2604.23772)).
- Big arrow guides use [bigarrow](https://github.com/franzenzenhofer/big-arrow-on-the-screen)
  by Franz Enzenhofer (MIT).
- PDFs open in [Skim](https://skim-app.sourceforge.io/); they are read with
  [PyMuPDF](https://pymupdf.readthedocs.io/). Websites run in
  [Playwright](https://playwright.dev/).
- Agent tools use the [Model Context Protocol](https://modelcontextprotocol.io/).
- Citations open in [Herdr](https://herdr.dev/), [WezTerm](https://wezfurlong.org/wezterm/)
  or [iTerm2](https://iterm2.com/).

<h2><img src="docs/images/h-license.png" alt="License" width="100%"></h2>

[MIT](LICENSE) © 2026 tinxai. bigarrow is a separate project under its own MIT license.
