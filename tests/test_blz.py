import random

import pytest

from sharpener import blz


def _cases():
    rnd = random.Random(7)
    # code-like: recurring instruction sequences of different lengths
    snippets = [bytes(rnd.getrandbits(8) for _ in range(2 * rnd.randint(2, 12))) for _ in range(200)]
    code = b''.join(rnd.choice(snippets) for _ in range(4000))
    return {
        'zeros': bytes(5000),
        'text': (b'the quick brown fox jumps over the lazy dog. ' * 200)[:7777],
        'period3': bytes([1, 2, 3]) * 1000,
        'noise+zeros': bytes(rnd.getrandbits(8) for _ in range(3000)) + bytes(3000),
        'code-like': code,
    }


@pytest.mark.parametrize('name', list(_cases()))
def test_round_trip_smallest(name):
    d = _cases()[name]
    c = blz.compress(d)
    assert len(c) < len(d) and len(c) % 4 == 0
    assert blz.decompress(c) == d
    assert blz.decompress_in_place(c, len(d)) == d


@pytest.mark.parametrize('name', list(_cases()))
def test_round_trip_fixed_slot(name):
    d = _cases()[name]
    size = (len(blz.compress(d)) + 0x1FF) & ~0x1FF
    if size >= len(d):
        pytest.skip('slot not smaller than data')
    c = blz.compress(d, size=size)
    assert len(c) == size
    assert blz.decompress(c) == d
    assert blz.decompress_in_place(c, len(d)) == d


def test_keeps_one_raw_byte():
    # TWPatch's decoder cannot write byte 0 with a match; the encoder must leave it raw
    import struct
    c = blz.compress(bytes(4096))
    top, _ = struct.unpack_from('<II', c, len(c) - 8)
    assert len(c) - (top & 0xFFFFFF) >= 1


def test_incompressible_raises():
    rnd = random.Random(1)
    with pytest.raises(ValueError):
        blz.compress(bytes(rnd.getrandbits(8) for _ in range(256)))
