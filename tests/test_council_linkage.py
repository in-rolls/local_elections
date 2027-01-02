"""Read section numbers before any spelling fold can erase them."""

from local_elections.common.council_linkage import section_numbers


def test_read_numbers_before_fold():
    assert section_numbers("नगर (०२)", roman=False) == (2,)
    assert section_numbers("Khera-I", roman=True) == (1,)
    assert section_numbers("V Nagar", roman=False) == ()
    assert section_numbers("Xavier IV", roman=True) == (4,)
    assert section_numbers("ग्राम ३ / ४", roman=False) == (3, 4)
