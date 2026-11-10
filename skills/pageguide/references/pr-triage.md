# ATAM-informed selection of PR evidence

## Existing framework, limited adaptation

Use Carnegie Mellon SEI's **Architecture Tradeoff Analysis Method (ATAM)**:

- [ATAM overview](https://www.sei.cmu.edu/library/architecture-tradeoff-analysis-method-atam/)
- [ATAM: Method for Architecture Evaluation](https://www.sei.cmu.edu/library/atam-method-for-architecture-evaluation/)

ATAM evaluates architectural approaches against business drivers and quality
attributes using scenarios, utility-tree prioritization, risks, sensitivity points,
and tradeoffs. PageGuide adopts the scenario/importance/risk portion for PR triage.
It does **not** perform the full stakeholder-led ATAM process, prove architectural
risks, or claim ATAM defines screenshot ranking.

## Workflow: assess → choose evidence → local review → approval

1. Read the diff and relevant source/tests. Identify **outcomes**, not one story
   per file. For example, a caller edit, storage module, schema and tests can all
   support one outcome: "Persist reports in SQLite".
2. For each group, record affected quality attributes and a scenario: source of
   stimulus, stimulus, artifact, environment, response, response measure. Unknown
   requirements and measurements must remain unknown; never invent a test result.
3. Record technical risk as high/medium/low/unknown with a source-backed rationale.
   This is an authored judgment for review, not a mechanically proven risk score.
4. Business importance is **only** taken from explicit stakeholder requirements
   passed with `--requirements`. No stakeholder priority means **unknown**, not low.
   The agent may link a group to a supplied requirement ID, but cannot manufacture
   an importance rating or requirement.
5. Prioritize high-importance/high-risk outcomes first; then either dimension high;
   then medium; leave unknowns explicit. These stable priority buckets are a
   disclosed PR adaptation, **not an official ATAM numerical scoring algorithm**.
6. Choose a small evidence set. Prefer a source-backed diagram for component/data
   flow changes, actual before/after captures for visible UI changes, and a decisive
   code excerpt only where it adds information. Never score by lines changed.
7. Review all groups and the complete changed-file inventory locally. Only after
   approval run `pg pr publish REPORT --approve`. Incomplete planning drafts cannot
   be published, even if that flag is passed.

## Default evidence budget

- Maximum **three code images total**, normally one focused excerpt per outcome.
- Documentation/configuration and unselected files retain full **textual diffs**.
- Related tests/callers do not each get a screenshot merely because they changed.
- Supplied diagram/UI/PDF evidence is retained; redundant code screenshots are
  avoided for groups already illustrated by those visuals.
- All significant assessed outcomes remain visible, even without an allocated image.
- Requested but unavailable visual evidence is explicitly marked missing.
- Unchanged code pixels are reused when diff, note, focus, file tree and renderer
  are unchanged. Fresh citations still bind the report to its reviewed commit.

Validated agent assessments are also cached by the exact head commit, diffs,
stakeholder requirements, selected agent and assessment prompt. Every cache read
checks source anchors again. New source/requirements or `--refresh` triggers a new
assessment; cached importance is still derived from the current explicit inputs.

`--max-code-previews 0` produces a text-only code review while preserving supplied
visuals. `--refresh` bypasses both assessment and code-preview caches. `--full-code-evidence` is the
explicit old exhaustive export; it can be expensive and is not the default.

## Authored assessment JSON

Pass this with `--triage triage.json`. Replace every example path, quote and commit
with actual evidence; fabricated anchors fail validation.

```json
{
  "head_sha": "FULL_REVIEWED_HEAD_SHA",
  "overview": "## What changed\nReports now use persistent storage.\n\n## Not verified\nRecovery under storage failure has not been tested.",
  "groups": [
    {
      "id": "report-storage",
      "title": "Persist reports in SQLite",
      "explanation": "The report service now calls the persistent-store adapter instead of retaining an in-memory result.",
      "files": ["src/report.py", "src/database.py", "tests/test_report.py"],
      "quality_attributes": ["reliability", "availability"],
      "technical_risk": "high",
      "risk_rationale": "The save path introduces a persistent dependency; failure and recovery behavior need review.",
      "requirement_ids": ["R1"],
      "scenario": {
        "source": "report user",
        "stimulus": "save a report",
        "artifact": "report storage",
        "environment": "unknown",
        "response": "persist the report",
        "response_measure": "unknown"
      },
      "evidence": [{"path": "src/report.py", "quote": "persist_report(report)"}],
      "evidence_types": ["diagram", "code"]
    }
  ]
}
```

If the stakeholder actually supplied priority R1, provide:

```json
{
  "requirements": [
    {"id": "R1", "text": "Saved reports must survive a process restart.", "importance": "high"}
  ]
}
```

Use `--requirements requirements.json` alongside the assessment. Without explicit
ratings, omit requirement IDs and importance remains unknown. The tool ignores
an agent-supplied `business_importance` field; it derives that value from referenced
stakeholder inputs only.

## Validation and limits

The tool checks the reviewed head, changed paths, exact source quotes, requirement
IDs, and enum values. It records why evidence was chosen, what was omitted from
images, and what is missing. It does not prove that a rationale is correct or that
a requirement was linked to the right change: the reviewer must judge those.

Without an agent or authored plan, grouping uses conservative source-token signals
such as persistence or authentication references. Such groups are **candidates**,
with unknown technical risk/importance and no invented scenario. That fallback
is not equivalent to semantic architectural analysis. Filename size, diff length,
and generated-file volume are never business-priority inputs.
