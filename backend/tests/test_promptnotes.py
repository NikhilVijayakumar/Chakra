from chakra_backend import promptnotes


def test_notes_are_cut_off_even_when_they_name_the_mark():
    answer, notes = promptnotes.split('{"verdict":"approve"}\nPROMPT_NOTES:{"confusing":["the PROMPT_NOTES: line"]}', False)
    assert answer == '{"verdict":"approve"}'
    assert notes == {"confusing": ["the PROMPT_NOTES: line"]}


def test_missing_tools_and_difficulty_are_kept():
    _, notes = promptnotes.split('done\nPROMPT_NOTES:{"missingTools":["a diff viewer"],"difficulty":4}', False)
    assert notes == {"missingTools": ["a diff viewer"], "difficulty": 4}
    assert promptnotes.split('done\nPROMPT_NOTES:{"difficulty":9}', False)[1] == {}
