"""Install a built archive in a disposable Anki desktop profile and exercise its menus."""

import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch


def run_smoke(archive, directory):
    for key in ("XDG_DATA_HOME", "XDG_CACHE_HOME", "XDG_CONFIG_HOME", "XDG_RUNTIME_DIR"):
        path = directory / key
        path.mkdir(mode=0o700)
        os.environ[key] = str(path)
    os.environ["ANKI_SINGLE_INSTANCE_KEY"] = f"ankiDiffSorter-smoke-{os.getpid()}"

    import aqt
    from anki.lang import set_lang
    from aqt.addons import InstallOk
    from aqt.profiles import ProfileManager
    from aqt.qt import QDialogButtonBox, QMessageBox, QProgressBar, QTabWidget, QTextBrowser, QTimer

    set_lang("en_US")
    base = directory / "Anki"
    base.mkdir()
    pm = ProfileManager(str(base))
    pm.setupMeta()
    pm.create("Smoke")
    pm.load("Smoke")
    pm.meta.update(defaultLang="en_US", firstRun=False, check_for_updates=False, check_for_addon_updates=False)
    pm.profile["autoSync"] = False
    pm.save()
    pm.db.close()

    app = aqt._run(["anki", "-b", str(base), "-p", "Smoke", "-l", "en_US"], exec=False)
    assert app is not None
    mw = aqt.mw

    def wait_for(condition):
        deadline = time.monotonic() + 15
        while not condition():
            if time.monotonic() >= deadline:
                raise TimeoutError("Anki did not reach the expected desktop state")
            app.processEvents()
            time.sleep(0.01)

    wait_for(lambda: mw.col is not None and mw.state == "deckBrowser")
    col = mw.col
    assert Path(col.path).resolve().is_relative_to(base)
    assert isinstance(mw.addonManager.install(str(archive)), InstallOk)
    mw.addonManager.loadAddons()
    import ankiDiffSorter as addon

    installed = Path(mw.addonManager.addonsFolder("ankiDiffSorter"))
    assert Path(addon.__file__).resolve().parent == installed
    from ankiDiffSorter.src.mecab_controller import basic_mecab_controller as basic
    from ankiDiffSorter.src.mecab_controller import mecab_exe_finder as finder
    from ankiDiffSorter.src.stories import load_stories

    def add_note(deck, fields):
        model = col.models.new(deck)
        for field in fields:
            col.models.add_field(model, col.models.new_field(field))
        template = col.models.new_template("Card")
        template["qfmt"] = "{{" + next(iter(fields)) + "}}"
        template["afmt"] = "{{FrontSide}}"
        col.models.add_template(model, template)
        col.models.add(model)
        note = col.new_note(model)
        for field, value in fields.items():
            note[field] = value
        col.add_note(note, col.decks.id(deck))
        return note

    sentence = add_note("Words::Child", {
        "Vocabulary": "犬", "Expression": "すべて", "Comment": "original",
        "VocabularyReading": "犬[いぬ]",
        "PrimaryDefinition": '<ul data-sc-content="glossary"><li>dog</li><li>hound</li></ul>',
        "am-highlighted": "", "am-all-morphs": "", "am-unknown-morphs": "",
    })
    new_card = sentence.cards()[0]
    new_card.due = 45
    col.update_card(new_card)
    learned = add_note("Words::Learned", {
        "Vocabulary": "全て", "VocabularyReadingHiragana": "すべて",
        "Expression": "全て、何<b>度</b>か、犬、犬、いぬ、猫、猫、和栗、薫子、あ、く、田中くん", "Comment": "",
        "am-highlighted": "", "am-all-morphs": "", "am-unknown-morphs": "",
    })
    review = learned.cards()[0]
    review.type = review.queue = 2
    review.ivl = 21
    col.update_card(review)
    duplicate = col.new_note(learned.note_type())
    duplicate["Vocabulary"] = "君"
    duplicate["VocabularyReadingHiragana"] = "きみ"
    duplicate["Expression"] = "全て、何度か、犬、犬、いぬ、猫、猫、和栗、薫子、あ、く、田中くん"
    col.add_note(duplicate, col.decks.id("Words::Child"))
    col.sched.suspend_cards(duplicate.card_ids())
    legacy_koohii = load_stories()["犬"][1]
    assert "**dog**" in legacy_koohii
    kanji = add_note("Characters::Child", {
        "Character": "犬", "Keyword": "dog", "Frequency": "", "KoohiiStory1": "My story", "Koohii Story 2": "",
        "My examples": "", "Examples": "unchanged",
        "Book story": "", "Community story": legacy_koohii,
    })
    top_level = {action.text(): action for action in mw.form.menuTools.actions()}
    menu = top_level["Anki Difficulty Sorter"].menu()
    commands = {action.text(): action for action in menu.actions()}
    config = addon.get_config()
    config["extra"] = "preserved"
    mw.addonManager.writeConfig("ankiDiffSorter", config)
    chosen = dict(deck_name="Words", word_field="Vocabulary", sentence_field="Expression",
                  kanji_deck="Characters", kanji_field="Character", examples_field="My examples")
    destinations = dict(rtk_story_field="Book story", koohii_story_field="Community story")
    saved_config = config | chosen | destinations | {
        "generate_furigana": True, "ignore_names": True, "single_character_filter": "kana",
        "example_order": "frequency",
    }

    def edit_settings(opener, save):
        errors = []

        def edit():
            dialog = app.activeModalWidget()
            try:
                assert isinstance(dialog, addon.SettingsDialog)
                buttons = dialog.findChild(QDialogButtonBox)
                assert dialog.values()["deck_name"] == "Mining"
                assert dialog.examples.currentText() == "Examples"
                assert dialog.sentence_sort.count() == 5
                assert dialog.example_order.currentData() == "known_frequency"
                assert dialog.values()["sentence_sort"] == "difficulty"
                assert not dialog.ignore_names.isChecked()
                assert dialog.single_character_filter.currentData() == "off"
                assert dialog.single_character_filter.findData("all") >= 0
                dialog.ignore_names.setChecked(True)
                dialog.single_character_filter.setCurrentText("Ignore kana only")
                assert not dialog.generate_furigana.isChecked()
                dialog.generate_furigana.setChecked(True)
                for key, value in chosen.items():
                    control = dialog.controls[key]
                    assert control.findText(value) >= 0
                    control.setCurrentText(value)
                dialog.findChild(QTabWidget).setCurrentIndex(1)
                dialog.example_order.setCurrentIndex(dialog.example_order.findData("frequency"))
                assert dialog.story_group.isChecked()
                assert "KoohiiStory1" in dialog.story_controls["rtk_story_field"].currentText()
                assert "Koohii Story 2" in dialog.story_controls["koohii_story_field"].currentText()
                for key, value in destinations.items():
                    field = dialog.story_controls[key]
                    assert field.currentData() == "" and field.findData(value) >= 0
                    field.setCurrentIndex(field.findData(value))
                dialog.kanji_deck.setCurrentText("Words")
                assert "missing in deck" in dialog.story_controls["rtk_story_field"].currentText()
                dialog.kanji_deck.setCurrentText("Characters")
                assert dialog.story_controls["rtk_story_field"].currentText() == "Book story"
                assert dialog.examples.currentText() == "My examples"
                if save:
                    dialog.examples.setCurrentText("Book story")
                    buttons.button(QDialogButtonBox.StandardButton.Save).click()
                    assert dialog.isVisible() and dialog.error.isVisible()
                    dialog.examples.setCurrentText("My examples")
                    community = dialog.story_controls["koohii_story_field"]
                    community.setCurrentText("Book story")
                    buttons.button(QDialogButtonBox.StandardButton.Save).click()
                    assert dialog.isVisible() and dialog.error.isVisible()
                    community.setCurrentText("Community story")
                    dialog.sentence.setEditText("Comment")
                    buttons.button(QDialogButtonBox.StandardButton.Save).click()
                    assert dialog.isVisible() and dialog.error.isVisible()
                    dialog.sentence.setEditText("Expression")
                    buttons.button(QDialogButtonBox.StandardButton.Save).click()
                else:
                    dialog.examples.clearEditText()
                    assert not dialog.example_order.isEnabled()
                    assert dialog.values()["examples_field"] == ""
                    dialog.sentence_sort.setCurrentIndex(dialog.sentence_sort.findData("word_frequency"))
                    dialog.story_group.setChecked(False)
                    buttons.button(QDialogButtonBox.StandardButton.Cancel).click()
            except Exception as error:
                errors.append(error)
                if dialog:
                    dialog.reject()

        QTimer.singleShot(0, edit)
        opener()
        if errors:
            raise errors[0]

    before_settings = col.undo_status().last_step
    edit_settings(commands["Settings…"].trigger, save=False)
    assert addon.get_config() == config
    edit_settings(mw.addonManager.configAction("ankiDiffSorter"), save=True)
    assert addon.get_config() == saved_config
    assert col.undo_status().last_step == before_settings

    def select_order(mode):
        dialog = app.activeModalWidget()
        dialog.sentence_sort.setCurrentIndex(dialog.sentence_sort.findData(mode))
        dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()

    def toggle_stories(enabled):
        errors = []

        def toggle():
            dialog = app.activeModalWidget()
            try:
                assert dialog.sentence_sort.currentData() == "word_frequency"
                assert dialog.ignore_names.isChecked()
                assert dialog.single_character_filter.currentData() == "kana"
                assert dialog.story_group.isChecked() != enabled
                dialog.story_group.setChecked(enabled)
                for key, value in destinations.items():
                    field = dialog.story_controls[key]
                    assert field.currentData() == value and field.isEnabled() == enabled
                dialog.findChild(QDialogButtonBox).button(QDialogButtonBox.StandardButton.Save).click()
            except Exception as error:
                errors.append(error)
                if dialog:
                    dialog.reject()

        QTimer.singleShot(0, toggle)
        commands["Settings…"].trigger()
        assert not errors, errors
        assert addon.get_config() == saved_config | {"stories_enabled": enabled}

    def trigger_and_undo(name, note, field, expected, due, stories=True):
        cid = note.cards()[0].id
        old_fields = list(note.fields)
        old_due = col.get_card(cid).due
        before = col.undo_status().last_step
        errors = []
        mode = saved_config["sentence_sort"]
        frequency = note.id == sentence.id and mode != "difficulty"
        has_report = frequency or note.id == kanji.id
        reports = []

        def inspect_report():
            dialog = app.activeModalWidget()
            try:
                report = dialog.findChild(QTextBrowser).toPlainText()
                if note.id == kanji.id:
                    assert dialog.windowTitle() == "Missing kanji"
                    assert report.splitlines()[3:] == ["1. 全 — 1", "2. 君 — 1"]
                    buttons = dialog.findChild(QDialogButtonBox)
                    next(b for b in buttons.buttons() if b.text() == "Copy kanji only").click()
                    assert app.clipboard().text() == "全君"
                else:
                    assert dialog.windowTitle() == addon.sentence_sort_options()[mode]
                    assert "1. 猫 — 2" in report and "犬" not in report and "全て" not in report
                    assert "すべて" not in report and "いぬ" not in report
                    assert all(word not in report for word in ("和栗", "薫子", "あ", "くい", "くん"))
                assert col.get_card(cid).due == due
                reports.append(report)
            except Exception as error:
                errors.append(error)
            finally:
                if dialog:
                    dialog.reject()

        def inspect_preview(accept, stale=False):
            dialog = app.activeModalWidget()
            try:
                assert isinstance(dialog, addon.PreviewDialog)
                tabs = dialog.findChild(QTabWidget)
                positions = tabs.widget(0).model().rows
                fields = tabs.widget(1).model().rows
                assert [(row.card_id, row.before, row.after) for row in positions] == [(cid, old_due, due)]
                if frequency:
                    headers = tabs.widget(0).model().headers
                    assert headers[4:6] == ("Word", "Count")
                    if mode == "dynamic":
                        assert headers[-1] == "New 1T" and positions[0].metric == 0
                    if mode == "known_kanji":
                        assert headers[-1] == "Unfamiliar kanji" and positions[0].metric == 1
                    assert (positions[0].word, positions[0].frequency) == ("犬", 3)
                assert (note.id, field, note[field], expected) in fields
                if note.id == kanji.id:
                    expected_fields = {"Frequency", "My examples"}
                    if stories:
                        expected_fields.update(destinations.values())
                    assert {row.name for row in fields} == expected_fields
                assert col.undo_status().last_step == before
                assert col.get_note(note.id).fields == old_fields and col.get_card(cid).due == old_due
                buttons = dialog.findChild(QDialogButtonBox)
                if stale:
                    card = col.get_card(cid)
                    card.due += 7
                    col.update_card(card)
                    QTimer.singleShot(0, dismiss_stale)
                if accept:
                    if has_report and not stale:
                        QTimer.singleShot(0, inspect_report)
                    next(button for button in buttons.buttons() if button.text() == "Apply").click()
                else:
                    buttons.button(QDialogButtonBox.StandardButton.Cancel).click()
            except Exception as error:
                errors.append(error)
                if dialog:
                    dialog.reject()

        messages = []

        def dismiss_stale():
            box = app.activeModalWidget()
            if isinstance(box, QMessageBox):
                messages.append(box.text())
                box.accept()

        QTimer.singleShot(0, lambda: inspect_preview(False))
        commands[name].trigger()
        assert not errors, errors
        assert col.undo_status().last_step == before

        QTimer.singleShot(0, lambda: inspect_preview(True, stale=True))
        commands[name].trigger()
        assert not errors, errors
        assert messages and "changed" in messages[0]
        assert col.get_note(note.id).fields == old_fields and col.get_card(cid).due == old_due + 7
        col.undo()
        before = col.undo_status().last_step

        QTimer.singleShot(0, lambda: inspect_preview(True))
        commands[name].trigger()
        assert not errors, errors
        assert col.get_note(note.id)[field] == expected
        if note.id == sentence.id:
            highlighted = col.get_note(learned.id)["am-highlighted"]
            assert '<span morph-status="known"><ruby>全<rt>すべ</rt></ruby>て</span>' in highlighted
            assert "<ruby>何<b>度</b><rt>なんど</rt></ruby>か" in highlighted
            assert "<ruby>和栗<rt>わぐり</rt></ruby>" in highlighted
            unknowns = col.get_note(learned.id)["am-unknown-morphs"].split(", ")
            assert "猫" in unknowns and not {"和栗", "薫子", "あ", "くい"}.intersection(unknowns)
            assert col.get_note(learned.id)["Expression"] == learned["Expression"]
        if note.id == kanji.id:
            saved = col.get_note(note.id)
            assert saved["Examples"] == "unchanged"
            assert saved["My examples"] == '<br><span style="color:lightgreen">犬[いぬ]</span>: dog; hound<br>'
            assert saved["KoohiiStory1"] == "My story" and saved["Koohii Story 2"] == ""
            if stories:
                assert "<em>large</em>" in saved["Book story"]
                assert saved["Community story"].startswith('1) <a href="http://kanji.koohii.com/profile/')
                assert "<strong>dog</strong>" in saved["Community story"]
            else:
                assert saved["Book story"] == "" and saved["Community story"] == legacy_koohii
        assert col.get_card(cid).due == due
        def close_empty_preview():
            dialog = app.activeModalWidget()
            try:
                assert isinstance(dialog, addon.PreviewDialog)
                buttons = dialog.findChild(QDialogButtonBox)
                assert [button.text() for button in buttons.buttons()] == ["Close"]
                buttons.button(QDialogButtonBox.StandardButton.Close).click()
            except Exception as error:
                errors.append(error)
                if dialog:
                    dialog.reject()

        step = col.undo_status().last_step
        QTimer.singleShot(0, inspect_report if has_report else close_empty_preview)
        commands[name].trigger()
        assert not errors, errors
        if has_report:
            assert len(reports) == 2 and reports[0].startswith("Sorting complete.")
            assert "already up to date" in reports[1]
            assert reports[0].splitlines()[1:] == reports[1].splitlines()[1:]
        assert col.undo_status().last_step == step
        assert mw.form.actionUndo.isEnabled() and name in mw.form.actionUndo.text()
        mw.form.actionUndo.trigger()
        wait_for(lambda: col.get_note(note.id).fields == old_fields and not mw.progress.busy())
        assert col.get_card(cid).due == old_due

    def inspect_stats():
        dialog = app.activeModalWidget()
        try:
            assert isinstance(dialog, addon.StatisticsDialog)
            bars = dialog.findChildren(QProgressBar)
            assert len(bars) == 7
            assert (bars[0].value(), bars[0].maximum()) == (1, 3)
            assert (bars[1].value(), bars[1].maximum()) == (0, 1)
            assert sum(b.value() for b in bars[-3:]) == 2
        except Exception as error:
            stats_errors.append(error)
        finally:
            dialog.reject()

    # Simulate a system without MeCab while retaining the installed fallback resolver.
    with patch.object(finder.shutil, "which", return_value=None), patch.object(
        finder, "default_hardcoded_paths", return_value=()
    ), patch.object(basic, "find_best_dic_dir", return_value=str(finder.SUPPORT_DIR)):
        trigger_and_undo("Sort sentences", sentence, "Comment", "0", 0)
        for mode in ("combined", "known_kanji", "dynamic", "word_frequency"):
            QTimer.singleShot(0, lambda: select_order(mode))
            commands["Settings…"].trigger()
            saved_config["sentence_sort"] = mode
            assert addon.get_config() == saved_config
            trigger_and_undo("Sort sentences", sentence, "Comment", "0", 1)
        stats_errors = []
        before_stats = col.undo_status().last_step
        QTimer.singleShot(0, inspect_stats)
        commands["Statistics…"].trigger()
        assert not stats_errors, stats_errors
        assert col.undo_status().last_step == before_stats
        assert Path(finder.find_executable("mecab")).parent == installed / "src/mecab_controller/support"
    toggle_stories(False)
    trigger_and_undo("Sort kanji", kanji, "Frequency", "1", 1, stories=False)
    toggle_stories(True)
    trigger_and_undo("Sort kanji", kanji, "Frequency", "1", 1)
    config = addon.get_config()
    config["sentence_field"] = "Comment"
    mw.addonManager.writeConfig("ankiDiffSorter", config)
    errors = []

    def dismiss_error():
        dialog = app.activeModalWidget()
        if isinstance(dialog, QMessageBox):
            errors.append(dialog.text())
            dialog.accept()

    before = col.undo_status().last_step
    QTimer.singleShot(0, dismiss_error)
    commands["Sort sentences"].trigger()
    assert len(errors) == 1 and "Comment" in errors[0]
    assert col.undo_status().last_step == before
    assert commands["Sort sentences"].isEnabled() and commands["Sort kanji"].isEnabled()
    print("Both Tools actions, Edit > Undo and invalid configuration feedback passed.", flush=True)
    mw.unloadProfileAndExit()
    app.exec()


if __name__ == "__main__":
    with TemporaryDirectory(prefix="anki-desktop-smoke-") as temp:
        run_smoke(Path(sys.argv[1]).resolve(strict=True), Path(temp))
