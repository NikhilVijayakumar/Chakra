from chakra_backend import promptnotes


def test_notes_are_cut_off_even_when_they_name_the_mark():
    answer, notes = promptnotes.split('{"verdict":"approve"}\nPROMPT_NOTES:{"confusing":["the PROMPT_NOTES: line"]}', False)
    assert answer == '{"verdict":"approve"}'
    assert notes == {"confusing": ["the PROMPT_NOTES: line"]}
