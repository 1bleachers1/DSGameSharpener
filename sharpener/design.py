"""Kernel design for the 3DS LgyFb scaler.

Goal: make a DS frame scaled by the 3DS look as close as possible to the
*ideal* image - every DS pixel drawn as a perfect, uniformly sized square
(1.25 x 1.25 screen pixels in normal mode, 1.5 x 1.25 in widescreen) - as a
human actually perceives it on the handheld's LCD.

Two building blocks:

1. ``area_kernel``: exact area-coverage (box) resampling. Each 3DS pixel shows
   the exact average of the ideal image over its footprint. This is the
   L2-optimal projection of the ideal image onto the 3DS pixel grid, keeps every
   DS pixel the same size (no "fat columns", no shimmer when scrolling) and
   blends at most two DS pixels per 3DS pixel.

2. ``PerceptualDesigner``: constrained least squares over the hardware's real
   degrees of freedom (6 taps x up to 8 phases, fixed window positions). It
   minimises || G_sigma * (displayed - ideal) ||^2 over real game lines, where
   G_sigma models the eye's point-spread at the handheld's viewing distance.
   sigma -> 0 reproduces area coverage; a realistic sigma (~0.25 px) adds just
   the edge contrast the eye needs to see the blended pixels as crisp edges.
   Hard constraints: per-phase unity gain (flat colours stay bit-exact), phase 0
   passes its pixel through (a hardware rule), and mirror symmetry (both edges of
   every DS pixel are treated alike). A penalty on the outer taps keeps
   ringing/halos small.

``quantize`` turns float weights into hardware coefficients (multiples of 16,
0x4000 = 1.0) while keeping every phase's sum exactly 0x4000.
"""
from __future__ import annotations

import numpy as np

from .lgyfb import Kernel, ONE, TAPS, _window_indices


# ----------------------------------------------------------------------------
# Geometry helpers
# ----------------------------------------------------------------------------

def line_geometry(in_len: int, pattern: int, length: int):
    """Exact per-output (phase, 6 source indices) for one line on the hardware."""
    k = Kernel(pattern, length)
    out_len = k.out_size(in_len)
    phase, idx, _ = _window_indices(in_len, out_len, k, 0)
    return k, out_len, phase, idx


def coverage(out_index: int, scale: float, src: int, offset: float = 0.0) -> float:
    """Fraction of output pixel [n, n+1) covered by source pixel `src` ([src*S, (src+1)*S) + offset)."""
    a0, a1 = out_index, out_index + 1
    b0, b1 = src * scale + offset, (src + 1) * scale + offset
    return max(0.0, min(a1, b1) - max(a0, b0))


def area_kernel(pattern: int, length: int, in_len: int = 256, name: str = '') -> Kernel:
    """Exact area-coverage weights expressed on the hardware's tap windows."""
    k, out_len, phase, idx = line_geometry(in_len, pattern, length)
    scale = out_len / in_len
    w = np.zeros((TAPS, length))
    seen = np.zeros(length, bool)
    # Use a steady-state output (well away from the clamped left edge) for each phase
    for n in range(2 * length, out_len):
        p = phase[n]
        if seen[p]:
            continue
        for t in range(TAPS):
            w[t, p] = coverage(n, scale, int(idx[n, t]))
        total = sum(coverage(n, scale, j) for j in range(in_len))
        if abs(w[:, p].sum() - total) > 1e-9:
            raise ValueError(f'phase {p}: area footprint does not fit in the hardware window')
        seen[p] = True
        if seen.all():
            break
    return quantize(w, pattern, length, name or f'area {scale:g}x')


# ----------------------------------------------------------------------------
# Perceptual least-squares design
# ----------------------------------------------------------------------------

def _gauss_matrix(n: int, sigma_samples: float) -> np.ndarray:
    """Dense 1D Gaussian blur operator with reflect boundaries (n x n)."""
    if sigma_samples <= 0:
        return np.eye(n)
    r = int(np.ceil(4 * sigma_samples))
    x = np.arange(-r, r + 1)
    g = np.exp(-0.5 * (x / sigma_samples) ** 2)
    g /= g.sum()
    G = np.zeros((n, n))
    for i in range(n):
        for k, v in zip(x, g):
            j = i + k
            if j < 0:
                j = -j - 1
            elif j >= n:
                j = 2 * n - j - 1
            G[i, j] += v
    return G


class PerceptualDesigner:
    """Accumulates the least-squares normal equations for one scaler axis."""

    def __init__(self, in_len: int, pattern: int, length: int, sigma: float, supersample: int = 8):
        self.in_len, self.pattern, self.length = in_len, pattern, length
        self.k, self.out_len, self.phase, self.idx = line_geometry(in_len, pattern, length)
        self.scale = self.out_len / in_len
        self.M = supersample
        sm = self.scale * self.M
        if abs(sm - round(sm)) > 1e-9:
            raise ValueError('scale * supersample must be an integer')
        self.SM = int(round(sm))
        self.n_hi = self.out_len * self.M
        G = _gauss_matrix(self.n_hi, sigma * self.M)
        # Displayed hi-res signal = U_out @ o ; ideal hi-res = U_src @ s
        U_out = np.kron(np.eye(self.out_len), np.ones((self.M, 1)))
        U_src = np.kron(np.eye(in_len), np.ones((self.SM, 1)))[:self.n_hi]
        GU_out = G @ U_out                            # (n_hi, out_len)
        GU_src = G @ U_src                            # (n_hi, in_len)
        # Error = || GU_out A(s) c - GU_src s ||^2 ; precompute the small Gram blocks
        self.Q = GU_out.T @ GU_out                    # (out_len, out_len)
        self.R = GU_out.T @ GU_src                    # (out_len, in_len)
        self.P = TAPS * length
        self.H = np.zeros((self.P, self.P))
        self.g = np.zeros(self.P)
        self.n_lines = 0
        # Parameter index of (output n, tap t): c[t, phase[n]] lives at t*L + phase[n]
        self.col = np.arange(TAPS)[None, :] * length + self.phase[:, None]

    def add_lines(self, lines: np.ndarray, batch: int = 512):
        """lines: (N, in_len) float array of training signals (one colour channel each)."""
        lines = np.asarray(lines, np.float64)
        onehot = np.zeros((self.out_len, TAPS, self.P))
        onehot[np.arange(self.out_len)[:, None], np.arange(TAPS)[None, :], self.col] = 1.0
        for b0 in range(0, len(lines), batch):
            S = lines[b0:b0 + batch]
            vals = S[:, self.idx]                                   # (B, out_len, TAPS)
            A = np.einsum('bot,otp->bop', vals, onehot)              # (B, out_len, P)
            QA = np.einsum('ij,bjp->bip', self.Q, A)
            self.H += np.einsum('bip,biq->pq', A, QA)
            self.g += np.einsum('bip,bi->p', A, S @ self.R.T)
            self.n_lines += len(S)

    def solve(self, ringing_penalty: float = 0.0, core_taps=(2, 3), identity_phases=(0,),
              symmetric: bool = True) -> np.ndarray:
        """Return float weights (6, length).

        Hard constraints: every phase sums to 1 (flat colours stay exact), and the phases
        in `identity_phases` pass one source pixel through unchanged (tap 3 = 1). The
        hardware only allows one non-zero entry in the first column (phase 0) of the
        matrix (profi200, libn3ds lgycap.c); Nintendo's own tables obey the same rule.
        With `symmetric`, the kernel is mirror-symmetric (tap t of phase p equals tap 5-t of
        phase L-1-p), so left and right edges of every DS pixel are treated alike; with
        phase 0 fixed this also makes the other full-pixel phase an exact copy.
        """
        P, L = self.P, self.length
        H = self.H / max(self.n_lines, 1)
        g = self.g / max(self.n_lines, 1)
        # Ridge on taps outside the core footprint discourages halos/ringing
        R = np.zeros(P)
        for t in range(TAPS):
            if t not in core_taps:
                R[t * L:(t + 1) * L] = 1.0
        scale = np.trace(H) / P
        Hr = H + ringing_penalty * scale * np.diag(R) + 1e-9 * scale * np.eye(P)
        used = np.zeros(L, bool)
        used[np.unique(self.phase)] = True
        rows, vals = [], []
        for p in range(L):
            if not used[p]:
                continue
            if p in identity_phases:
                for t in range(TAPS):
                    e = np.zeros(P)
                    e[t * L + p] = 1.0
                    rows.append(e)
                    vals.append(1.0 if t == 3 else 0.0)
            else:
                e = np.zeros(P)
                e[p::L] = 1.0
                rows.append(e)
                vals.append(1.0)
        if symmetric:
            for t in range(TAPS):
                for p in range(L):
                    a, b = t * L + p, (TAPS - 1 - t) * L + (L - 1 - p)
                    if a < b:
                        e = np.zeros(P)
                        e[a], e[b] = 1.0, -1.0
                        rows.append(e)
                        vals.append(0.0)
        C, v = np.array(rows), np.array(vals)
        # Null-space method: x = x0 + N z satisfies C x = v exactly for every z, even when
        # some constraints are redundant (phase 0 fixed + mirror symmetry fixes phase L-1).
        x0 = np.linalg.lstsq(C, v, rcond=None)[0]
        if np.abs(C @ x0 - v).max() > 1e-9:
            raise ValueError('kernel constraints are inconsistent')
        U, S, Vt = np.linalg.svd(C)
        rank = int((S > 1e-10 * S[0]).sum())
        N = Vt[rank:].T                                  # basis of {x : C x = 0}
        z = np.linalg.solve(N.T @ Hr @ N, N.T @ (g - Hr @ x0))
        sol = x0 + N @ z
        return sol.reshape(TAPS, L)


# ----------------------------------------------------------------------------
# Quantisation to hardware units
# ----------------------------------------------------------------------------

def quantize(w: np.ndarray, pattern: int, length: int, name: str = '') -> Kernel:
    """Round to multiples of 16 (bits 0-3 are ignored by the hardware) with exact unity gain."""
    w = np.asarray(w, np.float64)
    q = np.zeros((TAPS, 8), np.int64)
    for p in range(length):
        col = np.round(w[:, p] * ONE / 16).astype(np.int64) * 16
        err = ONE - col.sum()                      # always a multiple of 16
        if err:
            # put the correction on the tap whose rounding error was largest in that direction
            resid = w[:, p] * ONE - col
            t = int(np.argmax(resid * np.sign(err)))
            col[t] += err
        q[:, p] = col
    return Kernel(pattern, length, q, name)
