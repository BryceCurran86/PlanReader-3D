from pb_once_per_drawing import LISTS_HELD, once_per_drawing


def _counted():
    runs = []

    @once_per_drawing
    def work(drawings, skip=frozenset(), *, scale=1.0):
        runs.append(scale)
        return [d * scale for d in drawings if d not in skip]

    return work, runs


def test_the_same_list_is_worked_out_once_for_each_question():
    work, runs = _counted()
    sheet = list(range(300))
    first = work(sheet, {1, 2}, scale=2.0)
    first.append("mine")
    assert work(sheet, {2, 1}, scale=2.0) == first[:-1] and len(runs) == 1
    work(sheet, {1, 2}, scale=3.0)
    assert len(runs) == 2


def test_an_equal_list_a_longer_one_and_a_short_one_are_worked_out_afresh():
    work, runs = _counted()
    sheet = list(range(300))
    work(sheet)
    work(list(sheet))
    sheet.append(300)
    assert work(sheet)[-1] == 300 and len(runs) == 3
    work([1])
    work([1])
    assert len(runs) == 5
    for _ in range(LISTS_HELD):
        work(list(range(250)))
    work(sheet)
    assert len(runs) == 6 + LISTS_HELD
