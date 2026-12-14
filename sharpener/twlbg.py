"""Patch TwlBg (the 3DS sysmodule that shows DS/DSi games) with new scaler kernels.

TwlBg programs the LgyFb hardware scaler. In normal DS mode it uses one 60-byte
table (6 taps x 5 phases, s16, 0x4000 = 1.0) for both axes of both screens.
TWPatch (by Sono) finds that table in TwlBg's decompressed .code and swaps it,
and its widescreen option ("DMPGL Wide 384x240") adds a small payload that
re-programs the top screen for 384x240 and writes a nearest-neighbour 1.5x
horizontal matrix. TWPatch saves the result as /luma/sysmodules/TwlBg.cxi.

This module edits such a TwlBg.cxi (or an unpatched TwlBg NCCH):

* the 1.25x table -> any kernel (default: DSGameSharpener "sharp")
* the widescreen payload's nearest 1.5x matrix -> area coverage (the 1.5x kernel
  Nintendo itself uses for GBA games), in the same 32 bytes of code

It never adds code, so it changes nothing else about how TwlBg runs.
"""
from __future__ import annotations

import hashlib
import struct

from . import blz
from .lgyfb import Kernel, hardware_problems

MEDIA = 0x200

# --- TWPatch widescreen payload (data/twl_wide.S, assembled by armips) -------------
# ... MOV r2, r0 ; ADD r2, #0x40  (r2 = 0x1EC11340, the top screen's X matrix)
_WIDE_PREFIX = bytes.fromhex('021c4032')
# three loops: 24 x 0, 8 x 0x4000 (tap 3), 16 x 0  ->  nearest neighbour, 1.5x
WIDE_NEAREST_CODE = bytes.fromhex('0021182302c2013bfcd140210902082302c2013bfcd10021102302c2013bfcd1')
# replacement, same 32 bytes (Thumb):
#   MOV r0,#0 ; MOV r3,#48 ; 1: STMIA r2!,{r0} ; SUB r3,#1 ; BNE 1b   zero all 48 entries
#   SUB r2,#128                                                         back to tap 2
#   MOV r1,#0x20 ; LSL r1,#8 ; LSL r3,r1,#1                             r1 = 0.5, r3 = 1.0
#   STMIA r2!,{r0,r1,r3} x2                                             tap 2 = 0 .5 1 0 .5 1
#   STR r3,[r2,#8] ; STR r1,[r2,#12] ; STR r3,[r2,#20] ; STR r1,[r2,#24] tap 3 = 1 .5 0 1 .5 0
#   NOP
WIDE_AREA_CODE = bytes.fromhex('0020302301c2013bfcd1803a202109024b000bc20bc29360d16053619161c046')
WIDE_KERNELS = {'nearest': WIDE_NEAREST_CODE, 'area': WIDE_AREA_CODE}


def table_bytes(k: Kernel) -> bytes:
    """The 60-byte in-code table for a 1.25x kernel (6 taps x 5 phases, u16 LE)."""
    if (k.pattern, k.length) != (0b01111, 5):
        raise ValueError('TwlBg\'s table is for the 1.25x pattern (01111, length 5)')
    return struct.pack('<30H', *[v & 0xFFFF for v in k.to_twpatch()])


class TwlBg:
    """A TwlBg NCCH image (TwlBg.cxi as written by TWPatch)."""

    def __init__(self, data: bytes):
        self.data = bytearray(data)
        if self.data[0x100:0x104] != b'NCCH':
            raise ValueError('not an NCCH/CXI file (no "NCCH" magic at 0x100)')
        name = bytes(self.data[0x200:0x208])
        if name.rstrip(b'\0') != b'TwlBg':
            raise ValueError(f'this is {name.rstrip(bytes(1)).decode(errors="replace")!r}, not TwlBg')
        self.compressed = bool(self.data[0x20D] & 1)
        exefs = struct.unpack_from('<I', self.data, 0x1A0)[0] * MEDIA
        if not exefs:
            raise ValueError('NCCH has no ExeFS')
        self.exefs = exefs
        for i in range(10):
            ent = exefs + i * 16
            if bytes(self.data[ent:ent + 8]) == b'.code\0\0\0':
                self.entry = ent
                break
        else:
            raise ValueError('no .code in the ExeFS')
        off, size = struct.unpack_from('<II', self.data, self.entry + 8)
        self.code_off = exefs + MEDIA + off
        self.code_len = size
        raw = bytes(self.data[self.code_off:self.code_off + size])
        self.code = bytearray(blz.decompress(raw) if self.compressed else raw)
        # Space the .code may occupy: up to the next file in the ExeFS or the ExeFS end
        exefs_end = exefs + struct.unpack_from('<I', self.data, 0x1A4)[0] * MEDIA
        limit = exefs_end
        for i in range(10):
            ent = exefs + i * 16
            o, s = struct.unpack_from('<II', self.data, ent + 8)
            if s and ent != self.entry and exefs + MEDIA + o > self.code_off:
                limit = min(limit, exefs + MEDIA + o)
        self.slot = limit - self.code_off

    # -- inspection ----------------------------------------------------------------
    def find_tables(self, known: dict) -> list:
        """[(offset, name)] for every known 60-byte 1.25x table in the code."""
        found = []
        for name, tab in known.items():
            pat = struct.pack('<30H', *[v & 0xFFFF for v in tab])
            start = 0
            while True:
                i = self.code.find(pat, start)
                if i < 0:
                    break
                found.append((i, name))
                start = i + 1
        return sorted(set(found))

    def find_wide(self):
        """(offset, kind) of the widescreen payload's matrix code, or (-1, 'absent')."""
        hits = []
        for kind, code in WIDE_KERNELS.items():
            pat = _WIDE_PREFIX + code
            i = self.code.find(pat)
            while i >= 0:
                nxt = self.code[i + len(pat) + 1] if i + len(pat) + 1 < len(self.code) else 0
                if nxt & 0xF8 == 0xE0:              # followed by "B payload_end"
                    hits.append((i + len(_WIDE_PREFIX), kind))
                i = self.code.find(pat, i + 1)
        if len(hits) > 1:
            raise ValueError('more than one widescreen payload found')
        return hits[0] if hits else (-1, 'absent')

    # -- editing -------------------------------------------------------------------
    def set_table(self, offset: int, k: Kernel):
        bad = hardware_problems(k)
        if bad:
            raise ValueError(f'kernel {k.name!r} breaks hardware rules: {bad}')
        self.code[offset:offset + 60] = table_bytes(k)

    def set_table_raw(self, offset: int, table):
        """Write 30 raw u16 values (e.g. Nintendo's original table, bit for bit)."""
        self.code[offset:offset + 60] = struct.pack('<30H', *[v & 0xFFFF for v in table])

    def set_wide(self, offset: int, kind: str):
        self.code[offset:offset + 32] = WIDE_KERNELS[kind]

    def build(self) -> bytes:
        """Recompress .code into its slot and return the new file."""
        code = bytes(self.code)
        if self.compressed:
            # TWPatch's layout: the slot rounded to 0x200 and filled exactly
            target = min((self.code_len + 0x1FF) & ~0x1FF, self.slot)
            try:
                blob = blz.compress(code, size=target)
            except ValueError:
                blob = blz.compress(code)
            if len(blob) > self.slot:
                raise ValueError(f'patched code compresses to {len(blob):#x} bytes, '
                                 f'only {self.slot:#x} available')
        else:
            blob = code
        out = bytearray(self.data)
        out[self.code_off:self.code_off + self.slot] = blob + bytes(self.slot - len(blob))
        struct.pack_into('<I', out, self.entry + 12, len(blob))
        # Keep the ExeFS and NCCH hashes consistent (nothing checks them for
        # sysmodules loaded by Luma3DS, but it costs nothing)
        idx = (self.entry - self.exefs) // 16
        out[self.exefs + 0x200 - (idx + 1) * 32:self.exefs + 0x200 - idx * 32] = hashlib.sha256(blob).digest()
        region = struct.unpack_from('<I', out, 0x1A8)[0] * MEDIA
        if region:
            out[0x1C0:0x1E0] = hashlib.sha256(bytes(out[self.exefs:self.exefs + region])).digest()
        return bytes(out)
