"""Read-only snapshot of the configured deck trees."""

from aqt.qt import (
    QDialog, QDialogButtonBox, QFormLayout, QGroupBox, QLabel,
    QProgressBar, Qt, QVBoxLayout, qconnect,
)

from .get_diff import CollectionStats
from .settings import label


class StatisticsDialog(QDialog):
    def __init__(self, parent, config: dict, stats: CollectionStats):
        super().__init__(parent)
        self.setWindowTitle(label("Statistics", "Статистика"))
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        decks = QLabel()
        decks.setTextFormat(Qt.TextFormat.PlainText)
        decks.setWordWrap(True)
        decks.setText(config["deck_name"] + "  ·  " + config["kanji_deck"])
        layout.addWidget(decks)

        def section(title):
            box = QGroupBox(title)
            layout.addWidget(box)
            return QFormLayout(box)

        def coverage(form, caption, hits, total):
            bar = QProgressBar()
            bar.setRange(0, max(1, total))
            bar.setValue(hits)
            bar.setFormat(f"{100 * hits / total:.1f}%  ·  {hits} / {total}" if total else "—")
            bar.setAlignment(Qt.AlignmentFlag.AlignCenter)
            form.addRow(caption, bar)

        learned = section(label("Words and kanji in review", "На повторении"))
        coverage(learned, label("Words", "Слова"), stats.learned_words, stats.words)
        coverage(learned, label("Kanji", "Кандзи"), stats.learned_kanji, stats.kanji)
        if stats.no_examples is not None:
            learned.addRow(label("Kanji without examples", "Кандзи без примеров"), QLabel(str(stats.no_examples)))

        form = section(label("Coverage by occurrences", "Покрытие по числу вхождений"))
        coverage(form, label("Words in sentences", "Слова в предложениях"), stats.word_hits, stats.word_total)
        coverage(form, label("Kanji in words", "Кандзи в словах"), stats.kanji_hits, stats.kanji_total)
        form = section(label("Distinct sentences", "Уникальные предложения"))
        total = stats.zero + stats.one + stats.many
        coverage(form, label("All words familiar", "Все слова знакомы"), stats.zero, total)
        coverage(form, label("One unknown (1T)", "Одно незнакомое слово (1T)"), stats.one, total)
        coverage(form, label("Two or more unknowns", "Два и более незнакомых"), stats.many, total)
        hint = QLabel(label(
            "A word or kanji is familiar once a card reaches review. Counts include subdecks. "
            "Particles, auxiliary verbs and filtered words are excluded from sentence statistics.",
            "Знакомыми считаются слова и кандзи с карточкой на повторении. Подколоды включены. "
            "В предложениях исключены частицы, вспомогательные глаголы и слова, скрытые фильтрами.",
        ))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        qconnect(buttons.rejected, self.reject)
        layout.addWidget(buttons)
