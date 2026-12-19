from aqt import mw
from aqt.qt import QAction, QDialog, qconnect
from aqt.utils import showInfo, tooltip

from .src.get_diff import (
    SENTENCE_OUTPUT_FIELDS,
    apply_plan,
    plan_sentences,
    get_mature_words,
    get_young_words,
    plan_kanji,
)
from .src.mecab_controller.basic_mecab_controller import MecabProcessError
from .src.preview import PreviewDialog
from .src.settings import SettingsDialog, label


def get_config():
    """Return the add-on configuration dict with fallback defaults."""
    config = mw.addonManager.getConfig(__name__)
    if config is None:
        config = {
            "deck_name": "Mining",
            "word_field": "Word",
            "sentence_field": "SentenceReading",
            "generate_furigana": False,
            "kanji_deck": "Kanji",
            "kanji_field": "Kanji",
            "stories_enabled": True,
            "rtk_story_field": "",
            "koohii_story_field": "",
        }
    return config


def _run_reorder(prepare, deck_key, title, undo_label):
    if mw is None or mw.col is None:
        tooltip("Collection not available")
        return
    if not action.isEnabled():
        return

    action.setEnabled(False)
    kanji_button.setEnabled(False)
    try:
        col = mw.col
        config = get_config()
        plan = prepare(config)
        dialog = PreviewDialog(mw, title, config[deck_key], plan)
        if dialog.exec() != QDialog.DialogCode.Accepted or not (plan.positions or plan.fields):
            return
        if mw.col is not col or config != get_config() or plan != prepare(config):
            showInfo(label("The collection or settings changed. Open the preview again.",
                           "Коллекция или настройки изменились. Откройте предпросмотр заново."))
            return
        apply_plan(col, undo_label, plan)
        mw.reset()
        tooltip("Finished reordering")
    except (ValueError, KeyError, MecabProcessError) as error:
        showInfo(f"Unable to reorder cards. {error}")
    finally:
        mw.update_undo_actions()
        action.setEnabled(True)
        kanji_button.setEnabled(True)


def _reorder_sentences(config):
    deck_name = config["deck_name"]
    word_field = config["word_field"]
    if word_field in SENTENCE_OUTPUT_FIELDS:
        raise ValueError(f"'{word_field}' is a generated field. Configure a different word field.")

    return plan_sentences(
        deck_name,
        config["sentence_field"],
        mature_list=get_mature_words(deck_name, word_field),
        young_list=get_young_words(deck_name, word_field),
        generate_furigana=config.get("generate_furigana", False),
    )


def test_function() -> None:
    _run_reorder(_reorder_sentences, "deck_name", action.text(), "Difficulty based reorder")


def _reorder_kanji(config):
    plan, _ = plan_kanji(
        config["deck_name"],
        config["word_field"],
        config["kanji_deck"],
        config["kanji_field"],
        story_config=config,
    )
    return plan


def sort_kanji() -> None:
    _run_reorder(_reorder_kanji, "kanji_deck", kanji_button.text(), "Sort kanji")


def open_settings():
    if mw.col is None:
        tooltip(label("Open a profile to configure the sorter.", "Откройте профиль для настройки сортировки."))
        return
    dialog = SettingsDialog(mw.app.activeWindow() or mw, mw.col, get_config())
    if dialog.exec() == QDialog.DialogCode.Accepted:
        config = get_config()
        config.update(dialog.values())
        mw.addonManager.writeConfig(__name__, config)


menu = mw.form.menuTools.addMenu(label("Anki Difficulty Sorter", "Сортировка по сложности"))
action = QAction(label("Difficulty based reorder", "Сортировать предложения"), menu)
kanji_button = QAction(label("Sort kanji", "Сортировать кандзи"), menu)
qconnect(action.triggered, test_function)
qconnect(kanji_button.triggered, sort_kanji)
menu.addAction(action)
menu.addAction(kanji_button)
menu.addSeparator()
settings_action = menu.addAction(label("Settings…", "Настройки…"))
qconnect(settings_action.triggered, open_settings)
mw.addonManager.setConfigAction(__name__, open_settings)
