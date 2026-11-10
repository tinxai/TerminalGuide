# PR #85 — current feature evidence and three concrete examples

Feature source commit: `ca11cac7e6ef31d1c9151d5190e494db40c3a555`. These full feature diffs cover all 16 changed files.

Separate demo fixture head: `65570d25a5c2c52bf25cb796ab646373e4642370`, base: `4c54596d2f39b0c6050e5be6fea01ff7d26883f8`.
The demo is not this repository's database/UI. It uses actual committed fixture source and real headless Chromium captures.

## Feature source change

- [docs/pr-evidence.md](feature-001.diff)
- [install.py](feature-002.diff)
- [skills/pageguide/SKILL.md](feature-003.diff)
- [skills/pageguide/references/pr.md](feature-004.diff)
- [skills/pageguide/scripts/git_diff.py](feature-005.diff)
- [skills/pageguide/scripts/pageguide.py](feature-006.diff)
- [skills/pageguide/scripts/pr_callout.py](feature-007.diff)
- [skills/pageguide/scripts/pr_compare.py](feature-008.diff)
- [skills/pageguide/scripts/pr_evidence.py](feature-009.diff)
- [skills/pageguide/scripts/pr_publish.py](feature-010.diff)
- [skills/pageguide/scripts/pr_render.py](feature-011.diff)
- [skills/pageguide/scripts/pr_visuals.py](feature-012.diff)
- [skills/pageguide/scripts/setup_env.py](feature-013.diff)
- [tests/test_pr_evidence.py](feature-014.diff)
- [tests/test_pr_publish.py](feature-015.diff)
- [tests/test_setup_env.py](feature-016.diff)

![Current feature CLI source](feature-cli-1.png)

## 1. General code change

Route report saves through a persistence function.

![Code example](example-code.png)

## 2. Added database

BEFORE: Submit report -> Report service. There is no database node.
AFTER: SQLite reports is added, with a new persists-report relationship. Green outlines identify the addition.

![Database addition](example-database-comparison.png)

[Full before diagram](example-database-before.png) · [Full after diagram](example-database-after.png)

## 3. App/website UI change

Real Chromium screenshots of the same committed HTML fixture state: blue Export becomes green Export report.
Button visibility/text was asserted in each version. Export behavior was not tested. Orange arrows are synthetic annotations, not a real desktop bigarrow capture.

![UI before and after](example-ui-comparison.png)

[Full before capture](example-ui-before.png) · [Full after capture](example-ui-after.png)

[Untouched before capture](example-ui-before-original.png) · [Untouched after capture](example-ui-after-original.png)

## Validation

[Captured publication/setup/diff/MCP/PDF/collection regressions: 96 tests](regression-tests.log)

[Backend fixture check: one report persisted in SQLite](fixture-backend-test.log)
