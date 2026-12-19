# Agent guide

Anki Difficulty Sorter is a desktop add-on for Japanese learners. It assigns new-card positions from sentence scores or from the frequency of kanji in a mining deck. The two actions also write note fields.

## Repository map

- [Add-on entry point](__init__.py), [defaults](config.json), [manifest](manifest.json) and [config overrides](meta.json) live at the root.
- [Collection access and scoring](src/get_diff.py) implements both actions. [Furigana handling](src/furigana.py) works independently of Anki and MeCab.
- [Story lookup](src/stories.py) reads the owner-supplied [stories.csv](stories.csv) included in the add-on. Keep story updates inside the kanji preview and grouped undo.
- [Vendored MeCab controller](src/mecab_controller/README.md) wraps the native executable and dictionaries in its `support/` directory.
- [Tests](tests/pytest.ini) run from the source checkout. [Python packaging](pyproject.toml) exposes a placeholder CLI under [src/ankidiffsorter](src/ankidiffsorter/__init__.py). The desktop add-on loads the root module.
- [Build workflow](.github/workflows/build-ankiaddon.yml) packages the desktop add-on as a ZIP with an `.ankiaddon` extension.

## Develop and verify

- Use the existing Python 3.13 environment when available. [Project metadata](pyproject.toml) declares Python >=3.13, `aqt`, `mypy`, `pytest` and the `uv_build` backend. [uv.lock](uv.lock) pins the dependency graph.
- Run `python -m pytest tests` from the root with a provisioned interpreter. [Editor settings](.dir-locals.el) use `uv run python -m pytest tests`, which can synchronize the environment. See [check results and known failures](TESTING.md#current-checks).
- For a desktop smoke test, install the archive in an isolated Anki profile and run the two commands under **Tools**. [Architecture](ARCHITECTURE.md#ui-and-configuration) lists the required fields. The placeholder CLI and [test.py](test.py) are unsuitable as standalone desktop launch or automated test commands.
- Build with `python scripts/build_addon.py`. The [builder](scripts/build_addon.py) writes `dist/ankiDiffSorter.ankiaddon` from the runtime sources and listed native assets. CI and the editor use the same command. Verify the installed archive with the [desktop smoke test](tests/desktop_smoke.py).
- There is no configured formatter or lint gate. An ad hoc type check is `python -m mypy __init__.py src tests`. See [Testing](TESTING.md#current-checks) for its baseline. Match local Python indentation, naming and import style. Keep diffs focused, add types to new interfaces where useful and preserve vendored attribution.

## Collection safety and compatibility

- Test on disposable synthetic collections. Keep profile files, review logs, note text and personal deck exports out of commits, fixtures and diagnostics.
- Prefer Anki collection and scheduler APIs. Check repositioning semantics for the supported Anki versions and deck settings, including collateral shifts. Use parameterized read-only SQL only when necessary and document its schema assumptions. Avoid direct SQL writes.
- Plan and validate targets before writing. Recheck deck and card state on apply, including new-card eligibility, siblings, suspended/buried cards and filtered decks. Restrict changes to explicitly scoped cards and authorized note fields.
- Preserve review history, intervals, learning/review due values, FSRS settings and memory state. Obtain explicit owner/user approval for any change to learned-card scheduling or FSRS parameters.
- Provide verified grouped undo or equivalent restoration for reorder changes. Test failure paths and guard against reentrant actions and profile switches. The write path and remaining safety gaps are in [Architecture](ARCHITECTURE.md#collection-safety).
- Preserve existing config keys, field contracts and behavior for supported inputs unless the task calls for a change. Document intentional migrations, including changes in scores, field values and queue semantics. The supported desktop version range remains to be decided.

## Definition of done

Verify the normal entry point and affected edge cases. Run available checks, report environmental blockers and distinguish verified behavior from proposals. For collection writes, verify exact persisted changes and recovery in a disposable collection. Update the relevant documentation whenever architecture, scoring or functionality changes. Obtain separate approval before adding a data source.

See [Architecture](ARCHITECTURE.md), [Algorithms](ALGORITHMS.md), [Requirements](REQUIREMENTS.md), [Roadmap](ROADMAP.md), [Progress](PROGRESS.md), [Testing](TESTING.md) and [Datasets](DATASETS.md).
