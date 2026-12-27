"""Read-only, virtualized tables for the reorder confirmation dialog."""

from html import escape

from aqt.qt import (
    QAbstractTableModel, QDialog, QDialogButtonBox, QHeaderView, QLabel,
    QModelIndex, QTableView, QTabWidget, Qt, QVBoxLayout, qconnect,
)

from .settings import label, sentence_sort_options


class ChangesModel(QAbstractTableModel):
    def __init__(self, headers, rows, parent):
        super().__init__(parent)
        self.headers = headers
        self.rows = rows

    def rowCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.rows)

    def columnCount(self, parent=QModelIndex()):
        return 0 if parent.isValid() else len(self.headers)

    def data(self, index, role):
        if not index.isValid():
            return None
        value = self.rows[index.row()][index.column()]
        if role == Qt.ItemDataRole.DisplayRole:
            return str(value)
        if role == Qt.ItemDataRole.ToolTipRole:
            return f"<pre>{escape(str(value))}</pre>"
        return None

    def headerData(self, section, orientation, role):
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return self.headers[section]
        return super().headerData(section, orientation, role)


class PreviewDialog(QDialog):
    def __init__(self, parent, title, deck, plan):
        super().__init__(parent)
        self.setWindowTitle(label("Preview", "Предпросмотр") + " — " + title)
        self.resize(820, 460)
        layout = QVBoxLayout(self)
        heading = QLabel()
        heading.setTextFormat(Qt.TextFormat.PlainText)
        heading.setText(label(f"Deck: {deck} (including subdecks)",
                              f"Колода: {deck} (включая подколоды)"))
        layout.addWidget(heading)
        if plan.sentence_sort:
            layout.addWidget(QLabel(sentence_sort_options()[plan.sentence_sort]))
        buttons = QDialogButtonBox()
        if plan.positions or plan.fields:
            tabs = QTabWidget()
            layout.addWidget(tabs)
            positions = sorted(plan.positions, key=lambda row: (row.after, row.card_id))
            position_headers = (
                label("Text", "Текст"), label("Card ID", "ID карточки"),
                label("Current", "Сейчас"), label("Proposed", "После применения"),
            )
            if plan.sentence_sort and plan.sentence_sort != "difficulty":
                position_headers += (label("Word", "Слово"), label("Count", "Вхождений"))
                if plan.sentence_sort != "word_frequency":
                    position_headers += (label("Unknown words", "Незнакомых слов"),)
                if plan.sentence_sort == "known_kanji":
                    position_headers += (label("Unfamiliar kanji", "Незнакомых кандзи"),)
                elif plan.sentence_sort == "dynamic":
                    position_headers += (label("New 1T", "Новых 1T"),)
                    layout.addWidget(QLabel(label(
                        "Unknown words and new 1T sentences are projected at each step.",
                        "Число незнакомых слов и новых 1T рассчитано на момент каждого шага.",
                    )))
            note_count = len({row.note_id for row in plan.fields})
            for caption, headers, rows, wide_columns in (
                (label("Card positions", "Позиции карточек") + f" ({len(positions)})",
                 position_headers, positions, (0,)),
                (label(f"Note fields · {note_count} notes", f"Поля заметок · заметок: {note_count}"),
                 (label("Note ID", "ID заметки"), label("Field", "Поле"),
                  label("Current", "Сейчас"), label("Proposed", "После применения")),
                 plan.fields, (2, 3)),
            ):
                view = QTableView()
                view.setModel(ChangesModel(headers, rows, view))
                view.verticalHeader().hide()
                view.setWordWrap(False)
                view.setAlternatingRowColors(True)
                for column in wide_columns:
                    view.horizontalHeader().setSectionResizeMode(column, QHeaderView.ResizeMode.Stretch)
                tabs.addTab(view, caption)
            tabs.setCurrentIndex(0 if positions else 1)
            apply = buttons.addButton(label("Apply", "Применить"), QDialogButtonBox.ButtonRole.AcceptRole)
            apply.setAutoDefault(False)
            cancel = buttons.addButton(QDialogButtonBox.StandardButton.Cancel)
            cancel.setDefault(True)
        else:
            layout.addWidget(QLabel(label("Cards and fields are already up to date.",
                                          "Позиции карточек и поля заметок уже актуальны.")))
            buttons.addButton(QDialogButtonBox.StandardButton.Close)
        qconnect(buttons.accepted, self.accept)
        qconnect(buttons.rejected, self.reject)
        layout.addWidget(buttons)
