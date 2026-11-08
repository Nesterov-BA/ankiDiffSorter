from src.get_diff import _analyze, get_notes_from_deck
from src.mecab_controller import MecabController
from aqt import mw

mecab = MecabController()
# difficulty, formatted_sentence, all_headwords, all_unknowns = _analyze(
#     sentence="時代背景[じだいはいけい]を<b> 述[の]べる</b>の",
#     mature_list=["時代背景"],
#     young_list=["頂けます"],
#     mecab=mecab,
# )
# print(formatted_sentence)
# print(difficulty)
# print(all_headwords)
# print(all_unknowns)
print(get_notes_from_deck("Mining"))
