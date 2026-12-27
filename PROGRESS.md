# Project progress

Audit baseline is Git `4975cdf`. Checked items reflect code or audit evidence.

## Implemented

- [x] [Switch sentence ordering](README.md#choose-the-sentence-order) between difficulty and local word frequency. Show word counts in the preview and retain difficulty in `Comment`. Use the same spelling matches for ranking and the ten most frequent missing words.
- [x] Group both actions under a Tools submenu and provide settings for decks, input fields, the story toggle and both story destinations, also accessible from the add-on manager.
- [x] [Filter names and short morphs](README.md#filter-unknown-words-and-suggestions) from unknown vocabulary and missing-word suggestions.
- [x] Analyze sentence text through MeCab, using the existing familiarity cutoffs and difficulty formula.
- [x] Remove supported furigana from analysis and preserve it in highlighted fields. Optionally [generate missing readings from MeCab](README.md#generate-furigana-from-plain-sentences) in `am-highlighted`, including words with nested inline formatting.
- [x] Render story emphasis and links as HTML. Upgrade exact prior imports through preview and undo, preserving edited stories.
- [x] Fill missing RTK and Koohii stories independently from the packaged CSV through the kanji preview and grouped undo, including [mixed field spellings](README.md#kanji-stories).
- [x] Count kanji occurrences from distinct source notes, including subdecks.
- [x] Scope due updates to eligible new cards in the target deck tree and preserve existing `Keyword` text.
- [x] Overwrite the approved sentence `Comment` field and restore its previous value with grouped undo.
- [x] Restore fields when a card batch fails or a note update would generate another card. Prevent Redo from reapplying the partial operation in the verified failure path.
- [x] Verify sentence reordering preserves review history, scheduling and FSRS state in a disposable Anki 26.8.1 collection.
- [x] Restore the test suite and wire it into CI. Verify cache capacity, controller isolation and stable unknown-morph serialization.
- [x] Build a runtime archive including vendored native assets. Install it through Anki 26.8.1 on Linux and verify both Tools actions, Edit → Undo and invalid configuration feedback in a disposable profile.
- [x] Preview both reorder operations, cancel before writing and reject stale proposals. Verify Apply and grouped undo through the desktop UI.
- [x] Measure a synthetic 1,000/10,000/100,000-card baseline. [Results](TESTING.md#performance-and-regression-gates)

## Partially implemented

- [ ] Define total order for equal sentence scores. Equal scores still produce equal positions.
- [ ] Support packaged use across Anki and OS versions. Linux x86-64 fallback is verified from the installed archive. macOS and Windows runtime verification is pending. Kanji ranking can now run without MeCab.
- [ ] Validate worst-case performance and recovery after a failed Anki merge or interrupted process. Analysis remains synchronous and batch saves are separate.

## Defects fixed from the original audit

- [x] Position updates on new kanji siblings outside the chosen tree.
- [x] Obsolete numeric assertions and incomplete collection doubles.
- [x] Unbounded cache insertion and cache sharing across controller configurations.
- [x] Kanji lookup failure after writes had begun on malformed mixed notes.

## Next steps

- [ ] Agree on the Anki and OS support matrix and resolve packaged MeCab distribution and release metadata.
- [ ] Evaluate position allocation and scheduler repositioning without moving unrelated cards.
- [ ] Profile heterogeneous collections, then agree on performance budgets.
- [ ] Evaluate optional difficulty settings and known-kanji personalization offline with owner-approved outcomes and data.

## Open research questions

- [ ] Which observable outcome should difficulty predict, and should kanji exposure and difficulty be evaluated separately?
- [ ] Do graded familiarity, reading-aware token identity or known kanji/components improve prediction over the current baseline?
- [ ] Which corpus, if any, would justify a new dependency and a separate data-source approval?
