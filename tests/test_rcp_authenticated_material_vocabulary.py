from types import SimpleNamespace as NS
from pb_source_rcp_height_material_evidence import _paired
import pytest


def word(text, ident, line, x, y, trusted=True):
    return NS(text=text, observation_id=ident, line_no=line, block_no=1,
              page_id="1", source_partition_id="p", trusted=trusted,
              bbox=(x,y,x+4,y+4))


@pytest.mark.parametrize("code", ["C17", "ACOUSTIC-A"])
def test_legend_derived_codes(code):
    words = [word(code,"m",0,10,10),word("2700","h",1,10,22)]
    assert len(_paired(words,None,authenticated_codes=frozenset({code}))) == 1
    assert _paired(words,None,authenticated_codes=frozenset()) == ()
    assert _paired(words,None,authenticated_codes=frozenset({"OTHER"})) == ()


def test_competing_heights_and_untrusted_material():
    m = word("C17","m",0,10,10)
    h = word("2700","h",1,10,22)
    h2 = word("3000","h2",1,10,25)
    codes = frozenset({"C17"})
    assert _paired([m,h,h2],None,authenticated_codes=codes) == ()
    m.trusted = False
    assert _paired([m,h],None,authenticated_codes=codes) == ()
