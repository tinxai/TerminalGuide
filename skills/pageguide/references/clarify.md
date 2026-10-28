# Clarify: make a hard answer easier to read

Use only when the user asks (`/pg clarify`, "make this clearer"). Never on plain prompts.

1. Take the text: your last answer in this session, a file, or text the user pasted.
   Do not read other sessions or terminal history. Save it to a file in a task folder.
2. Pick the few spots (at most ~10) a reader would trip on. Write a JSON array:
   `[{"quote": "exact text", "type": "stacked-nouns", "plain": "the same thing, simply"}]`
   Types: `long-sentence`, `stacked-nouns` (4+ nouns in a row), `coined-phrase` (a phrase
   you invented), `noun-as-verb` ("calendar it"), `figurative` (say the literal claim),
   `missing-that` (a dropped "that"), `other`. `quote` must match the text exactly;
   `plain` must keep the meaning, and say so if you are unsure it does.
3. Run `python3 SKILL_DIR/scripts/pageguide.py clarify TEXT.md --flags SPOTS.json --json`.
   Sentences over 30 words are flagged by the script itself (`--max-words N`); give your own
   `long-sentence` entry to supply the rewrite.
4. Return the citation links beside a one-line summary. The original text stays visible;
   each callout holds the plain version.
