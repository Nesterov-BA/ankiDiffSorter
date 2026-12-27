# Architecture

The root [add-on module](__init__.py) registers sorting, statistics and settings actions with `QAction`, `qconnect` and `mw.form.menuTools.addAction` at import. The code defines no Anki lifecycle or scheduler hooks. Both operations run synchronously on the GUI thread on demand. They read the active collection through `aqt.mw`.

| Component | Responsibility |
| --- | --- |
| [Root module](__init__.py) | Menu wiring, config reads, word and kanji reports and initial collection check |
| [get_diff.py](src/get_diff.py) | Collection reads, learning-state lookup, sentence analysis, kanji ranking and persistence |
| [ranking.py](src/ranking.py) | Static and dynamic ordering of eligible vocabulary notes |
| [statistics_dialog.py](src/statistics_dialog.py) | Read-only deck coverage and sentence distribution |
| [examples.py](src/examples.py) | Yomitan glossary extraction, word readings and bounded example lists |
| [furigana.py](src/furigana.py) | Plain-text projection, offsets into original text and highlighted HTML |
| [MeCab controller](src/mecab_controller/mecab_controller.py) | Tokenization, headwords, POS, readings, correction rules and token cache |
| [Basic MeCab controller](src/mecab_controller/basic_mecab_controller.py) | Executable and dictionary configuration, native subprocess I/O and errors |

```mermaid
flowchart TD
    Tools[Anki Tools menu] --> Mining[Sort sentences]
    Tools --> Kanji[Sort kanji]
    Tools --> Stats[Read-only statistics]
    Stats --> Words
    Stats --> Present
    Mining --> Review[Review-card word fields separated by interval]
    Mining --> Notes[Deck-tree cards grouped by note]
    Notes --> Text[Plain text and original offsets]
    Text --> MeCab[Local MeCab subprocess or token cache]
    MeCab --> Score[Sentence score and highlighted fields]
    Review --> Score
    MeCab --> Words[Optional headword counts across sentences]
    Words --> Order[Rank eligible notes by selected order]
    Order --> Batch
    Score --> Batch[Batch note and new-card updates]
    Kanji --> Stories[Look up optional RTK and Koohii fields]
    Stories --> Writes
    Kanji --> Counts[Count characters once per source note]
    Kanji --> Targets[Extract kanji from notes with new target cards]
    Counts --> Rank[Rank by count then character]
    Targets --> Rank
    Counts --> Examples[Select up to five words per kanji]
    Examples --> Writes
    Counts --> Missing[Report all missing kanji]
    Kanji --> Present[Read kanji across all scoped notes]
    Present --> Missing
    Rank --> Writes[Batch note and scoped new-card updates]
```

## Collection paths

1. **Sentence.** The handler calls `col.find_cards` with `is:review` and `prop:ivl<21` or `prop:ivl>=21`. It intersects the results with the configured deck tree and retrieves word values once per matching note for each group. The writer groups scoped rows by note ID and analyzes each note once, including notes with zero eligible new cards. In frequency mode the planner counts all headword occurrences from the first copy of each distinct sentence across the deck tree. It retains all notes as vocabulary sources and checks each note's eligible cards independently. It then uses [one spelling lookup](ALGORITHMS.md#word-frequency-in-sentences) for both the frequency ranks and the missing-word report. Frequency mode reads optional [word readings](README.md#yomitan-readings) and checks other dictionary readings in batches to screen missing-word candidates. The preview shows the selected mode and includes the target word and its count for each changed position in frequency mode.
2. **Kanji.** Target discovery groups all scoped cards by note. The [story reader](src/stories.py) loads the local CSV once per plan when stories are enabled and a note has a kanji and at least one empty field or a field containing possible legacy Markdown. The reader checks nonempty candidates against the exact earlier import for the same kanji and source before [rendering inline HTML](DATASETS.md#kanji-stories). The planner can propose story and example changes for learning, review, suspended or buried cards. It limits ranking to notes with eligible new cards, validates the configured input and reads the source word field once per distinct scoped note. It saves counts to `Frequency` and positions to the eligible card IDs already in the plan. `Keyword` is preserved, including when a template uses it as a prompt.

The statistics command reads the same deck trees, builds a fresh sentence index and displays [coverage metrics](ALGORITHMS.md#learning-orders-and-statistics) without creating an apply plan or undo entry.

All commands resolve exact names through `col.decks.by_name` and descendant IDs through `col.decks.deck_and_child_ids`. Parameterized SQL reads cards by current `did` and requires `odid = 0`. Selecting a filtered deck directly is rejected. Cards temporarily in a filtered deck are excluded even when their original deck is selected. Suspended and buried new cards are excluded from position writes because eligibility requires type 0 and queue 0. Review-card search results and source frequency evidence can still include suspended or buried cards in ordinary decks. Note field changes are shared by all cards of that note. Note types are selected through the configured fields, without template-specific dispatch.

## UI and configuration

| Action | Config and defaults | Required input and output |
| --- | --- | --- |
| **Sort sentences** | `deck_name=Mining`, `word_field=Word`, `sentence_field=SentenceReading`, `sentence_sort=difficulty`, `generate_furigana=false` | Read word values and configured sentence field. Optionally add [MeCab readings](README.md#generate-furigana-from-plain-sentences) while rendering the highlighted copy. Write score to `Comment` and analysis to `am-highlighted`, `am-all-morphs`, `am-unknown-morphs`. |
| **Unknown-word filters** | `ignore_names=false`, `single_character_filter=off` | [Personal names and single characters](README.md#filter-unknown-words-and-suggestions) can be excluded from unknowns and suggestions. Single-character modes are `off`, `kana` and `all`. |
| **Sort kanji** | Source uses the same mining settings. Target uses `kanji_deck=Kanji`, `kanji_field=Kanji`. | Read a bare single kanji from each selected target note. Write the count to `Frequency` and use the rank as the new-card position. Preview and undo use the actual story field names. |
| **Kanji examples** | `examples_field=Examples`, `example_order=known_frequency` | Select an existing field or clear it to disable. The [example list](README.md#kanji-examples) shares preview and undo with frequency, stories and new-card positions. |
| **Add and format stories when sorting kanji** | `stories_enabled=true`, `rtk_story_field=""`, `koohii_story_field=""` | Each empty setting enables [automatic field lookup](README.md#kanji-stories). An explicit name replaces aliases for that source. Switching off preserves both settings and bypasses story lookup. |

[Defaults](config.json) and [stored overrides](meta.json) are consumed by `mw.addonManager.getConfig`. The locally installed Anki implementation merges overrides into defaults. When the API returns `None`, the reader supplies hardcoded defaults. The actions validate deck names, reject generated-field aliases for configured inputs, and report missing required fields or malformed kanji before writing. The [Qt settings dialog](src/settings.py) is accessible from the Tools submenu and the add-on manager via `setConfigAction`. It lists regular decks and suggests fields from note types in the selected deck tree. Existing mappings remain visible for empty or missing decks. The story selectors reuse the kanji field query. A saved destination missing from the current deck is labeled and retained. Settings and planning reject overlapping active story destinations, including conflicts with an automatic alias, configured inputs, `Keyword`, `Frequency` or sentence outputs. Save merges the mappings and checkbox state into the current add-on config. Cancel discards the edits. The three collection actions are disabled while one runs. The handlers refresh the UI on success and restore menu availability in `finally`. Analysis and writes are synchronous, without explicitly pumping the GUI event loop. Both menu paths first create a read-only change plan. The [modal preview](src/preview.py) shows eligible card position changes and note field differences, including notes with field-only changes. Cancel or closing the window discards the plan. Apply rechecks the active collection and config, recomputes the plan, and requires equality before using the grouped write API. The writer fetches fresh objects, checks the old field values and rechecks card eligibility, deck membership and due. After a successful apply, every frequency-based sentence order shows the [missing-word report](ALGORITHMS.md#word-frequency-in-sentences) and kanji sorting shows the [missing-kanji report](README.md#missing-kanji). Both use the validated plan. With no pending changes, these reports open directly without writing. Difficulty mode offers only Close in that case.

## Scheduling and storage

With `sentence_sort=difficulty` or no saved mode, sentence scores go directly into `Card.due`. With `word_frequency`, `combined`, `known_kanji` or `dynamic`, eligible new cards use the [one-based rank of their note](ALGORITHMS.md#word-frequency-in-sentences). Kanji always use one-based kanji ranks. The plugin calls collection update APIs and uses no scheduler repositioning API, position allocator, or follow-up adjustment to the next new position. Relative study order depends on Anki's active new-card gather/sort, deck limits and sibling behavior. The intended order within comparable position-based queues is ascending due. Collisions with existing positions and equal sentence scores are possible.

Generated fields and positions persist in the collection. Settings live in add-on JSON. There is no add-on database, persistent score cache, previous-position snapshot or network request in these paths. Each MeCab controller has a private token cache keyed by expression. The default positive capacity of 1,024 entries is enforced on insertion. Executable and dictionary discovery also have process-local function caches. Cache misses launch a native process per expression with a five-second communication timeout. [Datasets](DATASETS.md) covers discovery and native assets.

## Collection safety

| Area | Source audit |
| --- | --- |
| History and FSRS | Neither action explicitly updates revlog, intervals, card type, FSRS parameters or memory state. Headless regression tests verify preservation during sentence reordering with FSRS on and off and with a populated revlog. The backend queue is verified for kanji with a lowest-position gather and gather-order sort. Desktop behavior and other versions need verification. |
| Scope | The planned card IDs come only from the chosen tree and eligible queues. The collection identity is checked before writing. No explicit Qt event dispatch occurs while holding the plan. |
| Note data | Sentence fields, including owner-approved `Comment`, and kanji `Frequency` are written only when their generated value changes. Example updates require at least one match and an empty destination or recognizable generated list. Each story field requires a matching CSV value. Only empty fields and exact legacy imports are eligible. The preview records the original HTML for comparison before applying. All note fields are shared across sibling cards. |
| Write boundary and undo | After preparing the complete plan, the writer saves notes and cards with separate batch APIs, then merges them into one named Anki undo entry. If a note update would change card generation because a template uses a generated field, the operation rolls back. If a batch fails, it merges and undoes the partial change, then writes an empty undo marker to suppress replay via Redo. This restores data in the tested failure case, but the operation is not a single backend transaction. A process crash, failure to merge after both saves or failure during rollback requires Anki-level recovery. |
| Inputs and execution | Source text is piped locally to MeCab with argv and no shell. Executable and library provenance matter because they run under the user's account. Highlighting preserves source HTML and is unsuitable as an HTML sanitizer. |

The separation of plain analysis text from original offsets preserves annotations by design. Grouping by note avoids repeated analysis across sibling cards. Direct position updates avoid shifting unrelated cards. In difficulty mode equal scores still produce position ties and study order depends on Anki's active options. A scheduler repositioning API needs an explicit tie and position-allocation policy before adoption. See [Algorithms](ALGORITHMS.md#cost) for scaling and [Testing](TESTING.md) for reproduction and coverage.

## Code history and packaging

Git records the sentence scorer in `4024274`, furigana in `efc21f9`, unknown morphs in `4f6a1ec`, due recalculation in `e5d6be9`, kanji work in `df65f2c` and `be6783a`, and the current sentence bulk path and formula in `4975cdf`. The manifest says 0.2.0, Python metadata says 0.1.0, and Git includes tag `v0.3.0`. The [workflow](.github/workflows/build-ankiaddon.yml) runs headless tests under Python 3.13, builds the archive and exercises the Linux MeCab binary from the extracted package. The [builder](scripts/build_addon.py) includes the story table, the three platform executables, companion libraries, dictionary files and vendored license notices. Anki manages installation metadata and reads defaults from the packaged config.json. A system MeCab can work, subject to dictionary compatibility. If MeCab is unavailable during example ranking, the kanji action retains the review preference when selected, falls back to note ID for frequency ties and flags the fallback in the completion report.
