from aqt import mw
from aqt.qt import QAction, QDialog, QDialogButtonBox, qconnect
from aqt.utils import showInfo, showText, tooltip

from .src.get_diff import (
    morph_filters,
    SENTENCE_OUTPUT_FIELDS,
    apply_plan,
    collection_stats,
    plan_sentences,
    get_mature_words,
    get_young_words,
    plan_kanji,
)
from .src.mecab_controller.basic_mecab_controller import MecabProcessError
from .src.preview import PreviewDialog
from .src.settings import SettingsDialog, label, sentence_sort_options
from .src.statistics_dialog import StatisticsDialog


def get_config():
    """Return the add-on configuration dict with fallback defaults."""
    config = mw.addonManager.getConfig(__name__)
    if config is None:
        config = {
            "deck_name": "Mining",
            "word_field": "Word",
            "sentence_field": "SentenceReading",
            "sentence_sort": "difficulty",
            "ignore_names": False,
            "single_character_filter": "off",
            "generate_furigana": False,
            "kanji_deck": "Kanji",
            "kanji_field": "Kanji",
            "examples_field": "Examples",
            "example_order": "known_frequency",
            "stories_enabled": True,
            "rtk_story_field": "",
            "koohii_story_field": "",
        }
    return config


def _show_frequency_results(plan):
    if plan.positions or plan.fields:
        status = label("Sorting complete.", "Сортировка завершена.")
    else:
        status = label("Cards and fields are already up to date.",
                       "Позиции карточек и поля заметок уже актуальны.")
    if plan.missing_kanji is not None:
        if plan.example_frequency_unavailable:
            status += "\n" + label("MeCab unavailable. Examples were ordered without sentence counts.",
                                    "MeCab недоступен. Примеры отсортированы без частотности в предложениях.")
        entries = plan.missing_kanji
        title = label("Missing kanji", "Недостающие кандзи")
        heading = label(f"Missing kanji ({len(entries)}) · occurrences in words",
                        f"Недостающие кандзи ({len(entries)}) · число вхождений в словах")
        empty = label("All kanji in the vocabulary deck are already present.",
                      "Все кандзи из слов уже есть в колоде кандзи.")
    else:
        entries = plan.missing_words
        title = sentence_sort_options()[plan.sentence_sort]
        heading = label("Frequent words missing from the deck (occurrences)",
                        "Частые слова, которых нет в колоде (число вхождений)")
        empty = label("No missing words found.", "Новых слов в предложениях не найдено.")
    rows = [f"{i}. {word} — {count}" for i, (word, count) in enumerate(entries, 1)]
    report = "\n".join([heading, *rows]) if rows else empty
    result = showText(f"{status}\n\n{report}", title=title, copyBtn=True, run=False)
    assert result is not None
    dialog, buttons = result
    if plan.missing_kanji:
        kanji = "".join(char for char, _ in plan.missing_kanji)
        copy = buttons.addButton(label("Copy kanji only", "Скопировать только кандзи"),
                                 QDialogButtonBox.ButtonRole.ActionRole)
        qconnect(copy.clicked, lambda: mw.app.clipboard().setText(kanji))
    dialog.exec()


def _run_reorder(prepare, deck_key, title, undo_label):
    if mw is None or mw.col is None:
        tooltip("Collection not available")
        return
    if not action.isEnabled():
        return

    action.setEnabled(False)
    kanji_button.setEnabled(False)
    stats_action.setEnabled(False)
    try:
        col = mw.col
        config = get_config()
        plan = prepare(config)
        if plan.has_frequency_report and not (plan.positions or plan.fields):
            _show_frequency_results(plan)
            return
        dialog = PreviewDialog(mw, title, config[deck_key], plan)
        if dialog.exec() != QDialog.DialogCode.Accepted or not (plan.positions or plan.fields):
            return
        if mw.col is not col or config != get_config() or plan != prepare(config):
            showInfo(label("The collection or settings changed. Open the preview again.",
                           "Коллекция или настройки изменились. Откройте предпросмотр заново."))
            return
        apply_plan(col, undo_label, plan)
        mw.reset()
        if plan.has_frequency_report:
            _show_frequency_results(plan)
        else:
            tooltip("Finished reordering")
    except (ValueError, KeyError, MecabProcessError) as error:
        showInfo(f"Unable to reorder cards. {error}")
    finally:
        mw.update_undo_actions()
        action.setEnabled(True)
        kanji_button.setEnabled(True)
        stats_action.setEnabled(True)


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
        sentence_sort=config.get("sentence_sort", "difficulty"),
        filters=morph_filters(config),
        word_field=word_field,
        kanji_deck=config["kanji_deck"],
        kanji_field=config["kanji_field"],
        generate_furigana=config.get("generate_furigana", False),
    )


def sort_sentences() -> None:
    _run_reorder(_reorder_sentences, "deck_name", action.text(), action.text())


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


def show_statistics():
    if mw.col is None or not stats_action.isEnabled():
        return
    stats_action.setEnabled(False)
    action.setEnabled(False)
    kanji_button.setEnabled(False)
    try:
        col = mw.col
        config = get_config()
        stats = collection_stats(config)
        if mw.col is col:
            StatisticsDialog(mw, config, stats).exec()
    except (ValueError, KeyError, MecabProcessError) as error:
        showInfo(label("Unable to calculate statistics. ", "Не удалось рассчитать статистику. ") + str(error))
    finally:
        stats_action.setEnabled(True)
        action.setEnabled(True)
        kanji_button.setEnabled(True)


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
action = QAction(label("Sort sentences", "Сортировать предложения"), menu)
kanji_button = QAction(label("Sort kanji", "Сортировать кандзи"), menu)
qconnect(action.triggered, sort_sentences)
qconnect(kanji_button.triggered, sort_kanji)
menu.addAction(action)
menu.addAction(kanji_button)
stats_action = menu.addAction(label("Statistics…", "Статистика…"))
qconnect(stats_action.triggered, show_statistics)
menu.addSeparator()
settings_action = menu.addAction(label("Settings…", "Настройки…"))
qconnect(settings_action.triggered, open_settings)
mw.addonManager.setConfigAction(__name__, open_settings)
