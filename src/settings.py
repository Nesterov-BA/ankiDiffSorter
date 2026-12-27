"""Desktop settings for deck and field mappings."""

from anki import lang
from aqt.qt import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QTabWidget,
    QWidget,
    QVBoxLayout,
    qconnect,
)

from .get_diff import SENTENCE_OUTPUT_FIELDS, kanji_output_fields
from .stories import STORY_FIELD_ALIASES, STORY_KEYS


def label(english, russian):
    return russian if lang.current_lang.startswith("ru") else english


def sentence_sort_options() -> dict[str, str]:
    return {
        "difficulty": label("Sentence difficulty", "По сложности предложения"),
        "word_frequency": label("Word frequency in sentences", "По частотности слова в предложениях"),
        "combined": label("1T first, then frequency", "Сначала 1T, затем по частотности"),
        "known_kanji": label("Familiar kanji first", "Сначала знакомые кандзи"),
        "dynamic": label("Dynamic 1T", "Динамическая 1T"),
    }


class SettingsDialog(QDialog):
    def __init__(self, parent, col, config):
        super().__init__(parent)
        self.setWindowTitle(label("Difficulty Sorter settings", "Настройки сортировки"))
        self.setMinimumWidth(420)
        self.col = col
        self.controls = {}
        self.deck_ids = {d.name: d.id for d in col.decks.all_names_and_ids(include_filtered=False)}
        layout = QVBoxLayout(self)
        tabs = QTabWidget()
        layout.addWidget(tabs)
        sentences, kanji = QWidget(), QWidget()
        tabs.addTab(sentences, label("Sentences", "Предложения"))
        tabs.addTab(kanji, label("Kanji", "Кандзи"))
        sentence_layout = QVBoxLayout(sentences)
        kanji_layout = QVBoxLayout(kanji)
        self.mining_deck, self.word, self.sentence = self._section(
            sentence_layout, label("Vocabulary and sentences", "Слова и предложения"), config,
            "deck_name", [
                ("word_field", label("Word field", "Поле слова")),
                ("sentence_field", label("Sentence field", "Поле предложения")),
            ],
        )
        self.story_group = QGroupBox(label(
            "Add and format stories when sorting kanji",
            "Добавлять и форматировать истории при сортировке кандзи",
        ))
        self.story_group.setToolTip(label(
            "Fill empty fields and format unchanged stories from earlier imports. Edited text is kept.",
            "Заполняет пустые поля и форматирует истории прошлых импортов. Ваши правки сохраняются.",
        ))
        self.story_group.setCheckable(True)
        self.story_group.setChecked(config.get("stories_enabled", True) is True)
        story_form = QFormLayout(self.story_group)
        self.story_controls = {}
        for key, source in zip(STORY_KEYS, ("RTK", "Koohii")):
            field = QComboBox()
            self.story_controls[key] = field
            story_form.addRow(label(f"{source} field", f"Поле {source}"), field)
        self.kanji_deck, self.kanji, self.examples = self._section(
            kanji_layout, label("Kanji cards", "Карточки кандзи"), config,
            "kanji_deck", [
                ("kanji_field", label("Kanji field", "Поле кандзи")),
                ("examples_field", label("Examples field", "Поле примеров")),
            ],
            refresh_stories=True,
        )
        self.examples.lineEdit().setClearButtonEnabled(True)
        self.examples.lineEdit().setPlaceholderText(label("Disabled", "Отключено"))
        self.examples.setToolTip(label(
            "Fill empty fields and refresh lightgreen examples with up to five words. Clear to disable.",
            "До пяти слов на кандзи. Заполняет пустые поля и обновляет примеры в формате lightgreen. "
            "Очистите название поля, чтобы отключить.",
        ))
        self.example_order.setEnabled(bool(self.examples.currentText()))
        qconnect(self.examples.currentTextChanged, lambda text: self.example_order.setEnabled(bool(text)))
        kanji_layout.addWidget(self.story_group)
        kanji_layout.addStretch()
        sentence_layout.addStretch()
        hint = QLabel(label(
            "Both decks include their subdecks. Kanji frequency is counted from the word field on the Sentences tab.",
            "Обе колоды включают подколоды. Частота кандзи считается по полю слова на вкладке «Предложения».",
        ))
        hint.setWordWrap(True)
        layout.addWidget(hint)
        self.error = QLabel()
        self.error.setWordWrap(True)
        self.error.hide()
        layout.addWidget(self.error)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        qconnect(buttons.accepted, self.accept)
        qconnect(buttons.rejected, self.reject)
        layout.addWidget(buttons)

    def _section(self, layout, title, config, deck_key, fields, *, refresh_stories=False):
        box = QGroupBox(title)
        layout.addWidget(box)
        form = QFormLayout(box)
        deck = QComboBox()
        deck.addItems(list(self.deck_ids))
        saved = config.get(deck_key)
        if isinstance(saved, str) and saved and saved not in self.deck_ids:
            # Preserve a missing deck mapping when the user edits the other action.
            deck.addItem(saved)
        deck.setCurrentIndex(deck.findText(saved) if isinstance(saved, str) else -1)
        self.controls[deck_key] = deck
        form.addRow(label("Deck", "Колода"), deck)

        inputs = []
        for key, caption in fields:
            field = QComboBox()
            field.setEditable(True)
            field.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
            value = config.get(key, "Examples" if key == "examples_field" else "")
            field.setEditText(value if isinstance(value, str) else "")
            self.controls[key] = field
            form.addRow(caption, field)
            inputs.append(field)

        if deck_key == "deck_name":
            self.sentence_sort = QComboBox()
            for mode, caption in sentence_sort_options().items():
                self.sentence_sort.addItem(caption, mode)
            saved_mode = config.get("sentence_sort", "difficulty")
            self.sentence_sort.setCurrentIndex(self.sentence_sort.findData(saved_mode))
            form.addRow(label("Sort by", "Сортировка"), self.sentence_sort)
            descriptions = {
                "difficulty": label("Lower sentence scores come first.", "Сначала предложения с меньшей сложностью."),
                "word_frequency": label("Each sentence counts once. Repeated words still count.",
                                        "Каждое предложение учитывается один раз. Повторы слов считаются."),
                "combined": label("Prioritize sentences where only the target word is unknown.",
                                  "Сначала предложения, где незнакомо только изучаемое слово."),
                "known_kanji": label("Fewer unfamiliar kanji in the word, then 1T and frequency.",
                                     "Меньше незнакомых кандзи в слове, затем 1T и частотность."),
                "dynamic": label("Prefer 1T words that turn more two-unknown sentences into 1T. Recalculate after each choice.",
                                 "Среди 1T выбирает слово, которое даст больше новых 1T. После каждого выбора пересчитывает очередь."),
            }
            hint = QLabel()
            hint.setWordWrap(True)
            def describe_order():
                hint.setText(descriptions.get(self.sentence_sort.currentData(), ""))
            qconnect(self.sentence_sort.currentIndexChanged, describe_order)
            describe_order()
            form.addRow(hint)
            self.generate_furigana = QCheckBox(label(
                "Generate furigana with MeCab in am-highlighted",
                "Генерировать фуригану через MeCab в am-highlighted",
            ))
            self.generate_furigana.setChecked(config.get("generate_furigana", False) is True)
            self.generate_furigana.setToolTip(label(
                "Select a plain sentence field above, e.g. Sentence. Existing readings are kept.",
                "Выберите выше поле с обычным текстом, например Sentence. Готовые чтения сохраняются.",
            ))
            form.addRow(self.generate_furigana)

            self.ignore_names = QCheckBox(label(
                "Ignore personal names", "Игнорировать имена и фамилии",
            ))
            self.ignore_names.setChecked(config.get("ignore_names", False) is True)
            self.ignore_names.setToolTip(label(
                "Skip names identified by MeCab in unknown words and missing-word suggestions.",
                "Исключать имена людей, распознанные MeCab, из неизвестных слов и списка отсутствующих слов.",
            ))
            form.addRow(self.ignore_names)
            self.single_character_filter = QComboBox()
            for mode, caption in (
                ("off", label("Keep all", "Учитывать все")),
                ("kana", label("Ignore kana only", "Игнорировать только кану")),
                ("all", label("Ignore all, including kanji", "Игнорировать все, включая кандзи")),
            ):
                self.single_character_filter.addItem(caption, mode)
            saved_filter = config.get("single_character_filter", "off")
            self.single_character_filter.setCurrentIndex(self.single_character_filter.findData(saved_filter))
            self.single_character_filter.setToolTip(label(
                "Applies to unknown words and suggestions. Kana only keeps single kanji such as 人.",
                "Влияет на неизвестные слова и список отсутствующих слов. "
                "Фильтр каны сохраняет слова из одного кандзи, например 人.",
            ))
            form.addRow(label("Single-character morphs", "Односимвольные морфемы"), self.single_character_filter)

        else:
            self.example_order = QComboBox()
            for key, caption in (
                ("known_frequency", label("Reviewed words, then frequency", "Сначала изученные, затем по частотности")),
                ("frequency", label("Word frequency in sentences", "По частотности в предложениях")),
                ("added", label("Order added", "По порядку добавления")),
            ):
                self.example_order.addItem(caption, key)
            self.example_order.setCurrentIndex(self.example_order.findData(config.get("example_order", "known_frequency")))
            form.addRow(label("Example order", "Порядок примеров"), self.example_order)

        def refresh(deck_name):
            names = set()
            if deck_name in self.deck_ids:
                models = set()
                for did in self.col.decks.deck_and_child_ids(self.deck_ids[deck_name]):
                    models.update(self.col.db.list(
                        "SELECT DISTINCT n.mid FROM cards c JOIN notes n ON n.id = c.nid "
                        "WHERE c.did = ? AND c.odid = 0", did,
                    ))
                for mid in models:
                    names.update(self.col.models.field_names(self.col.models.get(mid)))
            choices = sorted(names)
            for field in inputs:
                value = field.currentText()
                field.clear()
                field.addItems(choices)
                field.setEditText(value)
            if refresh_stories:
                self._refresh_story_fields(choices, config)

        qconnect(deck.currentTextChanged, refresh)
        refresh(deck.currentText())
        return (deck, *inputs)

    def _refresh_story_fields(self, names, config):
        for key, aliases in zip(STORY_KEYS, STORY_FIELD_ALIASES):
            field = self.story_controls[key]
            saved = field.currentData() if field.count() else config.get(key, "")
            field.clear()
            matches = [name for name in aliases if name in names]
            automatic = label("Automatic", "Автоматически")
            if len(matches) == 1:
                automatic += f" ({matches[0]})"
            elif not matches:
                automatic += label(" (no match)", " (нет совпадений)")
            else:
                automatic += label(" (by note type)", " (по типу заметки)")
            field.addItem(automatic, "")
            for name in names:
                field.addItem(name, name)
            if isinstance(saved, str) and saved:
                if saved not in names:
                    field.addItem(label(f"{saved} (missing in deck)", f"{saved} (нет в колоде)"), saved)
                field.setCurrentIndex(field.findData(saved))

    def values(self):
        return {
            **{key: control.currentText() for key, control in self.controls.items()},
            **{key: control.currentData() for key, control in self.story_controls.items()},
            "stories_enabled": self.story_group.isChecked(),
            "sentence_sort": self.sentence_sort.currentData(),
            "example_order": self.example_order.currentData(),
            "ignore_names": self.ignore_names.isChecked(),
            "single_character_filter": self.single_character_filter.currentData(),
            "generate_furigana": self.generate_furigana.isChecked(),
        }

    def accept(self):
        if self.example_order.currentIndex() < 0:
            self.error.setText(label("Choose an example order.", "Выберите порядок примеров."))
            self.error.show()
            return
        if self.single_character_filter.currentIndex() < 0:
            self.error.setText(label("Choose a single-character filter.", "Выберите фильтр односимвольных морфем."))
            self.error.show()
            self.single_character_filter.setFocus()
            return
        if self.sentence_sort.currentIndex() < 0:
            self.error.setText(label("Choose a sentence sort order.", "Выберите сортировку предложений."))
            self.error.show()
            self.sentence_sort.setFocus()
            return
        for control in self.controls.values():
            if control is self.examples and not control.currentText():
                continue
            if not control.currentText().strip():
                self.error.setText(label("Choose a deck and enter each field name.",
                                         "Выберите колоды и укажите названия полей."))
                self.error.show()
                control.setFocus()
                return
        for field, reserved in (
            (self.word, (*SENTENCE_OUTPUT_FIELDS, "Frequency")),
            (self.sentence, SENTENCE_OUTPUT_FIELDS),
            (self.kanji, ("Frequency",)),
        ):
            if field.currentText() in reserved:
                self.error.setText(label(
                    f"Choose another input field. The sorter writes to {field.currentText()}.",
                    f"Выберите другое входное поле. Сортировщик записывает результат в {field.currentText()}.",
                ))
                self.error.show()
                field.setFocus()
                return
        try:
            kanji_output_fields(self.word.currentText(), self.kanji.currentText(), self.values())
        except ValueError as error:
            self.error.setText(label(
                str(error),
                "Выберите разные поля для примеров, RTK и Koohii. Нельзя использовать входные поля, "
                "Keyword, Frequency и поля результатов сортировки предложений.",
            ))
            self.error.show()
            return
        super().accept()
