"""The Python scaler model must match profi200's C++ LgyFb model bit for bit.

Fixtures were produced with open_agb_firm/tools/lgyFbScaler's scaler core."""
import os

import numpy as np
from PIL import Image

from sharpener.kernels import load_kernel, nintendo_default
from sharpener.lgyfb import scale

FX = os.path.join(os.path.dirname(__file__), 'fixtures')


def _load(name):
    return np.asarray(Image.open(os.path.join(FX, name)).convert('RGB'))


def test_matches_reference_nintendo():
    k = nintendo_default()
    assert np.array_equal(scale(_load('lgyfb_in.png'), k, k), _load('lgyfb_ref_nintendo.png'))


def test_matches_reference_sharp():
    k = load_kernel('sharp_125')
    assert np.array_equal(scale(_load('lgyfb_in.png'), k, k), _load('lgyfb_ref_sharp.png'))


def test_matches_reference_widescreen():
    out = scale(_load('lgyfb_in.png'), load_kernel('wide_150'), load_kernel('sharp_125'))
    assert out.shape == (60, 96, 3)
    assert np.array_equal(out, _load('lgyfb_ref_wide.png'))
