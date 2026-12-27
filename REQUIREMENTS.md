# Requirements

## Confirmed product behavior

The source and [README](README.md) establish these supported workflows. See [Architecture](ARCHITECTURE.md) for precise selection and write behavior.

| ID | Scenario or contract | Current limits |
| --- | --- | --- |
| C1 | A learner triggers sentence-based ordering from **Tools** in the configured mining deck. New positions follow sentence difficulty by default or descending target word frequency in the deck’s sentences. | Both modes write the same difficulty score and analysis fields. Frequency mode also reports up to ten frequent words absent from the deck. Existing template/field names must match the configured input and fixed outputs. |
| C2 | A learner triggers kanji ordering in the configured target deck using raw character frequencies from the configured word field. | Expected target values are bare single characters. Position writes stay within the configured deck tree. Existing `Keyword` content is preserved. |
| C8 | When enabled, Sort kanji independently fills empty RTK and Koohii fields throughout the selected deck tree using [explicit or automatic destinations](README.md#kanji-stories). | Render inline formatting as HTML. Upgrade exact legacy imports while preserving edited text. Support note types with only one story field. Include story changes in preview, cancellation and undo even for a review-only deck. |
| C3 | Settings let learners choose the sentence sort order, filters for personal names and single-character morphs, both decks, three input fields and two story fields. Switching off story filling preserves the choices and leaves frequency ranking unchanged. | Thresholds, weights, other output fields and tie policy are fixed in code. |
| C4 | Supported bracket and ruby annotations are removed for analysis and preserved in the highlighted copy. Users can generate missing furigana in `am-highlighted` from the selected sentence field. | Generation is off by default and leaves source fields unchanged. Dictionary coverage, arbitrary HTML and malformed annotations limit rendering. |
| C5 | An absent source word field contributes an empty value for familiarity and kanji counts. Word frequency ordering requires the field on notes with eligible new cards. A present empty sentence normally scores zero. Missing or malformed required fields abort preparation. | The validation message identifies the first offending note and field. |
| C7 | Before either desktop reorder, inspect changed positions and note fields, then apply or cancel. | Apply rejects a stale preview. A completed reorder has one grouped undo entry. |
| C6 | MeCab and collection access run locally. | The native subprocess receives sentence text locally and inherits an environment. There is no online lookup or add-on telemetry in the audited code. |

## Mandatory collection safety for future changes

- **S1** Apply changes only to the authorized deck/card scope and intended note fields. Document how descendants, filtered cards, suspended/buried cards and siblings are handled. Validate before persisting.
- **S2** Preserve revlog, progress, learning/review due values, intervals, FSRS memory state, presets and parameters. Obtain explicit authorization for any intervention in learned-card schedules or FSRS settings. Verify with FSRS on and off in isolated profiles.
- **S3** Use supported Anki APIs for writes. Guarantee a recoverable operation and verify that undo restores original positions and overwritten fields together. Define what happens when applying fails after some writes.
- **S4** Use synthetic fixtures and isolated collections. Keep user data local, omit linguistic field contents from routine diagnostics and keep test collections out of publication artifacts.

These are safety requirements from the project brief. Their current gaps are recorded in [Collection safety](ARCHITECTURE.md#collection-safety).

## Owner decisions for the next implementation

- Count kanji frequency once per distinct source note, retaining repeated occurrences of a character within that note's word field. A source note with several cards contributes its field only once across the configured mining deck and its descendants.
- Include descendants of configured decks in scope. Use the mining deck and its descendants for sentence targets and familiarity evidence and for the source of kanji frequency. Use the configured kanji deck and its descendants as kanji targets. A sibling card outside the selected deck tree remains outside the position-write scope.
- Allow the sentence action to overwrite `Comment` with its calculated score. Preserve the old value in the operation's undo or restoration data. This decision covers `Comment` only.
- Keep the current sentence difficulty formula, its weights and the maturity cutoff. Keep kanji rank ordering by descending count and then code point. The requested kanji change is the unit of observation for the count.

These approved decisions are implemented. See [Algorithms](ALGORITHMS.md) for the calculation and [Testing](TESTING.md) for coverage.

## Proposed product and quality requirements

| ID | Proposal | Acceptance |
| --- | --- | --- |
| P1 | Make sort planning deterministic and reapplication idempotent. | Fixed inputs, tokenizer and settings yield the same ordering and serialized field values across processes. Applying twice preserves the first result and makes no redundant writes. |
| P2 | Support more note types and deck layouts through a documented schema. | Test ordinary, reversed and cloze templates, arbitrary configured field names, shared notes, nested decks and filtered decks. Apply the approved descendant scope and define filtered-deck handling. |
| P3 | Handle absent or malformed data predictably. | Validate config, note schema and MeCab health before writes. For each bad item define skip versus abort and give actionable feedback with counts. |
| P4 | Publish compatibility and performance targets. | Establish a tested Anki/OS matrix with FSRS modes. Record runtime and peak memory at 1,000, 10,000 and 100,000 cards. Agree on budgets before asserting pass/fail. |
| P5 | Expose configurable difficulty settings after baseline validation. | Publish ranges, defaults, feature meanings and migration behavior. Keep the existing heuristic available as a reproducible baseline. |

