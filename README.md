# Anki Difficulty Sorter

An Anki desktop add-on that assigns new-card positions for Japanese study. Open **Tools → Anki Difficulty Sorter** to run either command or change its settings.

- **Sort sentences** analyzes the configured sentence field with MeCab. It scores the sentence using familiar, learning and unknown headwords. Kana and kanji spellings such as `すべて` and `全て` can match by dictionary reading and part of speech. It writes the score to `Comment` and refreshes the Migaku-style fields `am-highlighted`, `am-all-morphs` and `am-unknown-morphs`.
- **Sort kanji** ranks kanji by how often they appear in the configured mining word field. Each source note contributes once, including when it has multiple cards. Repeated characters within the field still count. The add-on writes the count to `Frequency` and keeps the existing `Keyword`.

### Choose the sentence order

Open **Tools → Anki Difficulty Sorter → Settings… → Sort by**. Save the choice and run **Sort sentences** (formerly **Difficulty based reorder**). Changing the setting alone leaves the collection untouched.

- **Sentence difficulty** (default) puts lower scores first.
- **Word frequency in sentences** puts the most frequent target words first. Use dictionary forms in **Word field**. The sorter counts matching MeCab headwords in **Sentence field** across this deck and its subdecks, including review notes. For example, `食べた` and `食べます` each count toward `食べる`. Repeated words count each time. Multiple cards from one note contribute the sentence once.

The preview shows **Word** and **Count** for changed positions. Sorting and the missing-word report use the same matching rules. Exact spellings take priority. For a different spelling, the sorter compares dictionary readings and parts of speech across hiragana, katakana and kanji. For example, a card for `泳ぐ` can now count `およいだ`. This can change positions on the next frequency sort. Difficulty scores and source fields stay unchanged.

If multiple spellings in the deck could match a reading, the sorter leaves that occurrence out of individual counts and the missing-word list. It keeps distinct kanji spellings separate. MeCab can split a phrase or give a word an unexpected reading. Unmatched targets go last. Ties use spelling, then note ID.

After frequency sorting, a copyable report lists up to ten frequent Japanese words missing from the configured **Word field**, with occurrence counts. The check covers all notes in the selected deck and subdecks, including words on new, review, suspended and buried cards. The report skips particles, auxiliary verbs, punctuation and isolated marks such as `ー`. Run **Sort sentences** again to see the list even when the order is already up to date. The report creates no cards.

### Generate furigana from plain sentences

1. Open **Tools → Anki Difficulty Sorter → Settings…**. Under **Sentence field**, select a field containing the original Japanese text, such as `Sentence`.
2. Enable **Generate furigana with MeCab in am-highlighted** and save. This option is off by default.
3. Run **Sort sentences**, inspect **Note fields** and the proposed positions, then apply. Display `{{am-highlighted}}` in the card template to show the readings above the kanji.

For example, MeCab supplies the reading for `食べ` in `食べた`. The add-on writes `<ruby>食<rt>た</rt></ruby>べ` inside the highlight span. The source field is unchanged. No separate reading field or furigana add-on is required. Existing readings in the input are preserved. Unknown words can lack readings and names or ambiguous words may receive the wrong reading.

Inline formatting can cover part of a word. For example, `何<b>度</b>か` becomes `<ruby>何<b>度</b><rt>なんど</rt></ruby>か` inside the highlight span. Only `度` stays bold. Run **Sort sentences** again to refresh older highlights.

With the same input, toggling generation only changes the highlighted output. Switching the sentence field can change tokenization and scores if the source text or spacing differs. Check the preview before applying.

### Kanji stories

Open **Tools → Anki Difficulty Sorter → Settings…** and select the kanji deck. **Add and format stories when sorting kanji** is on by default. Clear the checkbox to keep sorting by frequency without reading [stories.csv](stories.csv) or changing stories. Your field choices are retained.

Choose **RTK field** and **Koohii field** independently from fields in the deck and its subdecks. An explicit choice matches only that exact name. If a note lacks that field, the sorter skips that story. Choose **Automatic** to detect the destination on each note type. The list shows a detected name, **no match**, or **by note type** if several names are present. Save the settings and run **Sort kanji**.

In automatic mode the sorter uses the first field present in each row below, from left to right.

| Source | Supported field names in priority order |
| --- | --- |
| *Remembering the Kanji* | `KoohiStory1`, `KoohiiStory1`, `Koohi Story 1`, `Koohii Story 1` |
| First available Koohii story | `KoohiStory2`, `KoohiiStory2`, `Koohi Story 2`, `Koohii Story 2` |

A note can use different spellings for the two fields, for example `KoohiiStory1` and `Koohii Story 2`. The sorter fills empty fields independently and skips missing stories and absent fields. Notes already in review can receive stories even when there are no new cards.

**Upgrading earlier imports.** Run **Sort kanji** again with stories enabled. If a field exactly matches the previous plain import for that kanji and source, the preview offers to convert it to HTML. Edited stories are preserved. Inspect the HTML in **Note fields** before applying. Anki's Undo restores the previous text and positions together.

On the card, `**leg**` appears in bold, `_mouth_` appears in italics and the author's name links to their profile. Use a normal field replacement such as `{{Koohii Story 2}}` in your template. The `text:` filter strips the formatting.

### Preview and study order

Both commands include subdecks of the selected decks. Position updates apply to eligible new cards in the selected tree. Cards currently in filtered decks, suspended cards and buried cards are excluded from repositioning. For position-based study across the tree, choose ascending position gathering and keep the gathered order in Anki's deck options. Other gather/sort settings can produce a different study sequence. Before writing, each command previews the number of card positions and notes to be updated. Inspect current and proposed positions and field values, then choose **Apply** or **Cancel**. If the proposed changes become stale, reopen the preview. To reverse a successful reorder, use Anki's **Edit → Undo**.

## Configuration

The default mining deck is `Mining`, with `Word` and `SentenceReading` as its input fields. The default kanji deck is `Kanji` with a `Kanji` field that contains one bare character per target note. Open **Tools → Anki Difficulty Sorter → Settings…** or select this add-on in **Tools → Add-ons** and click **Config**. Choose each deck and its input fields. The input field lists use note types found in the selected deck and its subdecks, and accept a typed name for an empty deck. Save applies the choices to the next run. Cancel discards the edits. [Architecture](ARCHITECTURE.md#ui-and-configuration) lists the output field requirements.

Sentence analysis accepts square-bracket readings such as `食[た]べた` and ruby such as `<ruby>漢字<rt>かんじ</rt></ruby>`. Readings are removed from the analysis text and kept inside the highlighted copy. The archive includes MeCab executables, libraries and dictionaries. The controller tries a system executable first and falls back to the packaged executable.

## Build and install

Run `python scripts/build_addon.py` from the repository root. In Anki, use **Tools → Add-ons → Install from file**, select `dist/ankiDiffSorter.ankiaddon` and restart Anki. The installed archive has been tested on Linux x86-64 with Anki 26.8.1.

## Tests

Run `python -m pytest tests` from the repository root with pytest and Anki's headless Python package installed. MeCab-backed tests skip if the configured executable cannot run. See [Testing](TESTING.md) for what the suite verifies.
