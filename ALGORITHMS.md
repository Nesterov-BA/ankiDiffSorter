# Difficulty and ordering algorithms

The [implementation](src/get_diff.py) contains several heuristics for choosing what to introduce next. Sentence scores depend on a learner's mining deck. Kanji ranks prioritize relevance to that deck's vocabulary. Neither has a calibrated scale of linguistic difficulty.

## Sentence and vocabulary cards

The scored input is the configured **sentence** field. The word field supplies familiarity evidence from review cards. The familiarity index keeps stored word values for exact lookup and adds their trimmed plain forms with HTML and furigana removed. Missing source fields return empty strings. The menu builds a mature set from `is:review prop:ivl>=21` and a young set from `is:review prop:ivl<21`. The interval is in days. An exact headword in both sets is mature. The cutoff is hardcoded and the rationale for 21 days is undocumented. This is a proxy for familiarity, with no recall probability calculation or FSRS state access.

`AnnotatedText` removes supported furigana and tags, drops sound/type placeholders, maps whitespace to spaces and maps fullwidth tilde to ASCII tilde. Bracketed readings require preceding text and kana-like contents. Closing inline formatting tags can separate the base from the opening bracket. In inputs such as `何<b>度</b>[なんど]か`, that reading now stays out of the token stream, which can change earlier scores for this markup. Ruby handling is based on patterns for base, `rt` and `rp`, rather than a general HTML parser. MeCab also strips the surrounding space and performs its own preprocessing. Tokens derive from its selected dictionary and [post-tokenization corrections](src/mecab_controller/replace_mistakes.py). Unknown dictionary nodes can fall back to their surface form as headword. Exact headword matches take priority, including an exact learning match over a mature reading match. As a fallback, the add-on matches a kana-only dictionary form with a kanji-containing dictionary form when both have the same katakana reading and part of speech. For example, a mature `全て` recognizes `すべて`. The add-on builds the fallback index once per scoring plan using batched MeCab calls on distinct vocabulary forms. Only entries analyzed as a single whole token contribute reading keys. The fallback uses dictionary forms because MeCab supplies an inflected token's surface reading.

For each token, classify mature as **known**, otherwise young as **learning**. Otherwise an unfiltered token is **unknown** if POS is other than symbol and the surface includes a code point in U+3040–309F, U+30A0–30FF or U+4E00–9FAF. Other tokens receive no status. These checks are ordered, so a matching set entry takes precedence over script and POS. Particles and auxiliaries can count as unknown. Classification still affects the score if a token cannot be aligned to the original for highlighting.

The optional [filters](README.md#filter-unknown-words-and-suggestions) operate on individual tokens before deduplicating unknowns or counting suggestions. The personal-name filter requires IPADIC subcategories `固有名詞,人名`. This excludes place names and honorific suffixes from the filter. With `single_character_filter=kana`, either a single kana surface or a single kana headword qualifies after NFKC normalization. This also catches isolated kana analyzed as fragments of longer words, so short inflected kana stems can be filtered too. Mode `all` additionally filters any single-character dictionary form. Ignored tokens still contribute to the length penalty and `am-all-morphs`. Generated readings can appear without a status span.

```text
unknown_count = number of distinct unknown headwords
young_count   = number of learning token occurrences
token_count   = number of all emitted tokens

base_difficulty(unknown_count) =
      0                              if unknown_count = 0
    100                              if unknown_count = 1
  1,000                              if unknown_count = 2
 10,000 + 1,000 × unknown_count       if unknown_count >= 3

difficulty = base_difficulty(unknown_count)
           + 10 × young_count
           + floor(0.5 × token_count)
```

All weights are fixed. The comments motivate the base as an i+1 heuristic, a smaller young-word penalty and a length penalty to separate longer texts. There is no documented fit, validation study or feature scaling. The jumps at 1, 2 and 3 unknowns dominate many short sentences. With enough tokens the additive penalties can override an adjacent unknown-count tier. Repeated unknowns affect length but are counted once in the base. Repeated learning tokens each add 10. Symbols and unclassified tokens contribute to length.

On standard empty tokenization the score is zero. Missing sentence or output fields abort the current batch during preparation. MeCab failures propagate. Difficulty is saved in `Comment` in both modes. In the default difficulty mode, eligible `due` positions equal the score. Equal scores produce the same due, without an add-on tie-breaker. `am-all-morphs` preserves token order and duplicates. `am-unknown-morphs` serializes distinct unknown headwords in Unicode order for reproducible output. One ruby element spanning several tokens is wrapped using the worst matched status (unknown > learning > known). That rule affects rendering only.

When `generate_furigana` is enabled, [the renderer](src/get_diff.py) reuses the surface reading of each aligned, highlighted token in the same analysis pass. It converts katakana to hiragana, uses the [controller formatter](src/mecab_controller/format.py) to separate okurigana and [split compound readings](src/mecab_controller/compound_furigana.py), and emits HTML ruby in the existing status span. For example, `取り戻す` gives `<ruby>取<rt>と</rt></ruby>り<ruby>戻<rt>もど</rt></ruby>す`. No second sentence tokenization is needed.

[AnnotatedText](src/furigana.py) maps each reading's start and end from the token's plain text to the original HTML. It preserves existing ruby and bracket readings, including a reading after a formatted kanji compound. The renderer combines the original inline tags, status spans and reading ranges in source order. When a style crosses a new boundary it closes and reopens the style to keep the tags nested. For example, `何<b>度か</b>` becomes `<ruby>何<b>度</b><rt>なんど</rt></ruby><b>か</b>`. A token containing a media placeholder or a structural tag such as `<br>` is left without generated ruby. Generation skips kana-only tokens, unsupported scripts and tokens without a usable reading. Reading selection and compound boundaries are dictionary-dependent heuristics. The generated HTML never feeds the scoring formula or vocabulary index.

Verified examples with system MeCab 0.996, system IPADIC and the bundled user dictionary.

| Input | Mature / young evidence | Calculation |
| --- | --- | --- |
| `犬[いぬ]` | Neither | One unknown, one token. 100 + 0 + 0 = **100**. |
| `犬[いぬ]` | Young `犬` | Zero unknowns, one learning token. 0 + 10 + 0 = **10**. |
| `犬[いぬ]` | Mature `犬` | No penalties. **0**. |
| `犬 犬` | Neither | One distinct unknown, two tokens. 100 + 0 + 1 = **101**. |
| `犬[いぬ]と<ruby>猫<rt>ねこ</rt></ruby>が走る。` | Mature `犬`, young `猫` | Unknowns `と`, `が`, `走る`. Six tokens including punctuation. 13,000 + 10 + 3 = **13,013**. |

### Word frequency in sentences

With `sentence_sort=word_frequency`, the planner counts occurrences in the same list of headwords used for `am-all-morphs`, before serialization. Each distinct sentence field contributes once across the mining deck tree, including notes with only review, suspended or buried cards. Filtered cards are excluded.

The planner compares the ordered MeCab surface forms of the entire sentence field, including punctuation. HTML, supported readings and spacing differences that leave token boundaries unchanged do not create extra copies. Different inflections remain distinct even if the headwords match. Each repeated word within one copy still contributes an occurrence. Every note supplies its own target word and generated fields. Compared with per-note counts, this can lower frequencies and change both the top ten and the proposed new-card order.

The planner strips markup and supported readings from the target word field, decodes HTML entities and trims whitespace. It uses Unicode NFKC on both word fields and sentence headwords, including half-width kana. A missing word field on a note with eligible cards aborts planning. Blank and unmatched targets get zero hits.

The frequency order and missing-word report share a single lookup across all scoped word fields. Each sentence headword follows these rules in order.

1. An exact normalized spelling receives the occurrence.
2. For a kana headword, prefer the complete normalized reading saved on kanji-containing entries. See [field priority](README.md#yomitan-readings). Dictionary guesses cannot override an explicit reading. Particle and auxiliary occurrences require exact matches.
3. Otherwise, compare whole dictionary forms using a batched MeCab lookup. Both forms must have matching katakana readings and parts of speech. At least one must be kana-only. Different kanji spellings never match each other by sound alone.
4. A unique matching spelling receives the occurrence. Multiple matching spellings establish presence in the deck, but the count cannot be assigned unambiguously. In this case none receives the occurrence.
5. Only unmatched headwords with at least one kana letter or kanji can enter the missing-word report. Exclude symbols, particles, bound auxiliaries and occurrences suppressed by the active filters. Before listing an unmatched kana headword, check alternative MeCab nodes for the deck's kanji words using `--all-morphs`. A whole dictionary form with the same reading and part of speech can suppress a suggestion. Ignore partial matches and personal-name nodes in this step. This extra check only screens the report and gives no frequency credit. Show up to ten words by descending count, then Unicode order.

```text
count(word) = sum of occurrences assigned to that deck spelling
sort_key(note) = (−count(word), word, note_id)
position(note) = one-based index among notes with eligible new cards
```

All eligible siblings share the note's position. Compared with earlier exact-only counts, alternate spellings can raise a word's count and change new-card positions. This has no effect on the difficulty formula, generated fields or scheduling of learned cards. Counts and suggestions stay in memory.

## Learning orders and statistics

[Ranking](src/ranking.py) uses the same distinct sentences and word counts. For each sentence, build a set of Japanese headwords after removing symbols, particles, bound auxiliaries and filtered words. Resolve unambiguous aliases to the deck spelling, then subtract vocabulary with a card matching Anki’s `is:review` in the selected tree. A ready 1T note has exactly its own target left. The original difficulty analysis and generated fields remain independent.

- `combined` puts ready 1T notes first, then uses fewer unknown words, descending target frequency, spelling and note ID.
- `known_kanji` prefixes that order with the number of distinct target kanji lacking a review card in the selected kanji deck tree.
- `dynamic` chooses a ready 1T note when possible. Within that group, or across the remaining choices when none are ready, maximize the number of distinct two-unknown sentences containing the word. Break ties by fewer remaining unknowns, frequency, spelling and note ID. Remove that target from all affected sentence sets, then update gains for transitions from three unknowns to two and from two to one. Defer additional notes for virtually learned spellings until all other spellings have been selected. An inverted index and priority queue avoid a full scan per selection. Virtual state lasts for one plan.

Statistics use the initial sets. The denominator for word coverage is the number of retained token occurrences across distinct sentences. Kanji coverage uses character occurrences in visible word fields once per source note. Hits require a reviewed spelling or character. The 0/1/2+ distribution counts distinct sentences with at least one retained token. The examples metric counts distinct target kanji without visible examples in any scoped note. Clearing the destination hides that metric.

## Kanji cards

`plan_kanji` ranks unique characters from eligible new cards. It accepts a single CJK unified or compatibility ideograph (including extensions supported by Python’s Unicode database) or `〇`. The iteration mark `々` is excluded. `_mining_evidence` streams the source word fields. Each word-field string is counted once per distinct source **note** with a card in the configured deck tree. Filtered cards are excluded. Character multiplicity is retained. HTML, furigana, alternative spellings and repetitions in those fields are counted as written.

```text
frequency(kanji) = sum over distinct source notes of occurrences(kanji, raw_word_field)
sort_key(kanji)  = (−frequency(kanji), Unicode code point of kanji)
rank(kanji)      = one-based index in ascending sort_key order
```

The feature is an unnormalized count with unit weight. It measures deck exposure, with biases from note selection and duplicate notes. There is no documented evidence that frequency estimates effort to learn a kanji. Missing word fields give zero contribution. Unseen kanji get frequency zero and fall after positive counts. Ties are resolved by code point, including zero-frequency ties. A missing required field or a target input other than one bare kanji on an eligible note fails before writes.

The missing-kanji report compares visible characters from the source word fields against the configured kanji field across all scoped target notes, including learning, review, suspended and buried cards. It removes supported markup, readings and media placeholders, decodes HTML entities and trims whitespace. It uses the same descending count and code point tie-break, with no limit. An empty target deck shows all source kanji. The report stays in memory and requires no writes.

For source notes `日本` (two sibling cards), `日本語` and `本棚`, targets `本`, `日`, `語`, `犬` get counts 3, 2, 1, 0 and ranks 1–4 in that order. With source `日本` alone, `日` and `本` both count one, and `日` ranks first because U+65E5 precedes U+672C.

For [examples](README.md#kanji-examples), the same pass visits distinct source notes in ascending ID order. Each visible word contributes at most once to each matching character’s list. Repeated spellings keep the first entry. With the default `Word` mapping, an empty or missing word can fall back to `Key` for examples only. The default `known_frequency` selects reviewed spellings first, then higher sentence frequency. `frequency` drops the review preference. `added` keeps source order. All three choose up to five distinct spellings after ranking with stable note ID ties. The renderer prefers bracketed readings in the configured word field’s `Reading` companion, then uses available kana readings including `ReadingHiragana` or annotations on the word. The first nonempty `ul[data-sc-content="glossary"]` in `PrimaryDefinition` supplies meanings joined with semicolons. Plain definitions are supported. The renderer escapes text before adding the light green spans and line breaks. The selector retains candidates per character and uses a bounded selection of five rows. Frequency orders additionally tokenize distinct sentence texts in batches and compute the vocabulary counts described above.

The same command looks up [kanji stories](DATASETS.md#kanji-stories) by the configured kanji field. Story availability and text have no effect on counts, ranks or sentence scores.

## Feature audit

| Scope | Feature | Implementation |
| --- | --- | --- |
| Kanji | Frequency | Raw character count within distinct source notes |
| Kanji | Stroke count, JLPT, school grade | Unused |
| Kanji | Reading count and difficulty, radicals and components | Unused |
| Kanji | Dependence on previously known kanji | Unused. Only target-card newness affects selection. |
| Word | Frequency and JLPT | Local frequency optionally determines positions. Neither affects difficulty scores. |
| Word | Word length and constituent-kanji difficulty | Unused. Sentence length contributes in tokens. |
| Word | Irregular readings and number of meanings | Unused as score features |
| Word | Morphological complexity | Unused as a feature. Segmentation, dictionary headwords and correction rules affect token counts and familiarity. |
| Word | Share of known kanji | Unused. Familiarity is based on whole headwords. |
| Word | Kana/kanji orthography | Affects segmentation, exact matches, kana/kanji reading matches and Japanese-script detection. No independent orthography weight. |

Exact headwords can conflate senses. A kana spelling can still be ambiguous, such as `はし`, which can represent `橋` or `箸`. The fallback requires one kana spelling and one kanji spelling, so `橋` and `箸` cannot match each other by reading. Bracket and ruby readings are removed from analysis. The index uses MeCab readings and parts of speech. Dictionary segmentation and script ranges can miss newer vocabulary, names, halfwidth kana or extended ideographs. Empty or sparse familiarity sets amplify the unknown-word penalties.

## Cost

Let `deck_cards` count eligible-to-read deck-tree rows, `review_hits` count review search results, and `sentence_notes` count distinct deck notes. Sentence collection work is linear in those counts at the Python level, excluding Anki query costs and native analysis. It deduplicates review evidence by note within each interval band, groups all rows in memory and buffers changed objects and generated field strings until save. Headword set lookups are expected constant time after hashing. Token classification and output assembly are linear in token/character volume apart from alignment and rendering. With `text_chars` input characters, repeated suffix slicing in furigana scanning can cost O(text_chars²). Sequential token search can rescan suffixes on alignment failures. Rendering sorts the segments and can scan and re-sort up to `token_count` segments for each ruby group. For `events` opening and closing boundaries and maximum formatting depth `depth`, merging formatting takes O(events log events + events × depth) time plus output copying. Per-note working memory is linear in text, token and rendered output volume. There is also [bounded controller-local token-cache memory](ARCHITECTURE.md#scheduling-and-storage). Native segmentation and subprocess launch costs are additional and dictionary-dependent.

Frequency mode adds a linear pass over the emitted tokens, a set of distinct sentence strings, counts grouped by headword and part of speech, a reading index over scoped vocabulary and an O(n log n) sort of the n notes with eligible cards. Sorting and reporting share dictionary lookups for distinct deck words and unmatched candidate headwords. It does not tokenize sentences a second time.

For kanji, let K be the number of distinct kanji across the source and target decks. Counting and sorting take O(source_chars + K log K) time plus markup parsing, target extraction and collection access. The planner streams source fields and keeps O(K) count and rank data alongside distinct source note IDs, target objects and pending writes.

## Proposed improvements and hypotheses

Decide how to break equal sentence scores without changing the score formula. Compare the implemented [per-note frequency count](REQUIREMENTS.md#owner-decisions-for-the-next-implementation) against the historical per-card baseline. Keep the existing difficulty formula and weights while evaluating candidate changes offline. Preserve comparable fixtures when changing token handling or weights. A research hypothesis is that graded familiarity, token identity including reading/sense, or known-component coverage better predicts introduction success. Another is that local frequency and structural difficulty improve different outcomes. Test these against baseline ranks on consented or synthetic data, with a predeclared outcome and held-out examples. See [Roadmap](ROADMAP.md) for priorities. No additional data source is implied.
