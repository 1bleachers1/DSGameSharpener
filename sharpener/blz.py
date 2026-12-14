"""Nintendo "backward LZ" (BLZ / LZ77-reverse) used for 3DS ExeFS .code and DS overlays.

File layout (all little-endian):

    [ raw prefix | compressed stream | 0xFF padding | footer (8 bytes) ]

    footer u32 #0 : (header_len << 24) | enc_len   header_len = padding + 8
                                                   enc_len    = stream + padding + 8
    footer u32 #1 : decompressed size - file size

The stream is read backwards from the end and produces the decompressed data from
its end towards its start: a flag byte (MSB first; 1 = match) is followed by up to
eight tokens, a literal byte or a 2-byte match (length 3..18, distance 3..4098).
The raw prefix is the first bytes of the decompressed data stored as-is.

The 3DS decompresses .code *in place*: the file sits at the start of a buffer as
large as the decompressed data and is expanded from the end. The encoder therefore
keeps the write pointer at or above the read pointer at every token boundary.
"""
from __future__ import annotations

import struct

MIN_LEN, MAX_LEN = 3, 18
MIN_DIST, MAX_DIST = 3, 0x1002


def decompress(data: bytes) -> bytes:
    data = bytes(data)
    if len(data) < 8:
        raise ValueError('BLZ data too short')
    top, inc = struct.unpack_from('<II', data, len(data) - 8)
    hdr_len, enc_len = top >> 24, top & 0xFFFFFF
    if hdr_len < 8 or enc_len < hdr_len or enc_len > len(data):
        raise ValueError('bad BLZ footer')
    out_len = len(data) + inc
    out = bytearray(out_len)
    e = len(data) - enc_len
    i, o = len(data) - hdr_len, out_len
    while i > e:
        flags = data[i - 1]
        i -= 1
        for _ in range(8):
            if flags & 0x80:
                if i - 2 < e:
                    raise ValueError('BLZ stream truncated')
                v = data[i - 2] | (data[i - 1] << 8)
                i -= 2
                n, d = (v >> 12) + MIN_LEN, (v & 0xFFF) + MIN_DIST
                if o - n < 0 or o + d > out_len:
                    raise ValueError('BLZ match out of range')
                for _ in range(n):
                    o -= 1
                    out[o] = out[o + d]
            else:
                if i - 1 < e:
                    raise ValueError('BLZ stream truncated')
                i -= 1
                o -= 1
                out[o] = data[i]
            flags = (flags << 1) & 0xFF
            if i <= e:
                break
    if o > e:
        raise ValueError(f'BLZ stream ends at {o:#x}, raw prefix only covers {e:#x}')
    # The raw prefix may overlap the start of the decoded stream (TWPatch layout);
    # the overlapping bytes are identical in a valid file.
    if out[o:e] != data[o:e]:
        raise ValueError('BLZ raw prefix disagrees with the decoded stream')
    out[:e] = data[:e]
    return bytes(out)


def decompress_in_place(data: bytes, out_len: int) -> bytes:
    """Expand like the 3DS loader does: one buffer, file at its start, written from the end.

    Raises if a write would land on compressed bytes that have not been read yet, or
    would change a byte of the raw prefix."""
    buf = bytearray(out_len)
    buf[:len(data)] = data
    top, _ = struct.unpack_from('<II', data, len(data) - 8)
    hdr_len, enc_len = top >> 24, top & 0xFFFFFF
    e = len(data) - enc_len
    i, o = len(data) - hdr_len, out_len

    def put(pos, val):
        if e <= pos < i:
            raise ValueError(f'in-place decompression overwrites unread input at {pos:#x}')
        if pos < e and buf[pos] != val:
            raise ValueError(f'in-place decompression changes the raw prefix at {pos:#x}')
        buf[pos] = val

    while i > e:
        flags = buf[i - 1]
        i -= 1
        for _ in range(8):
            if flags & 0x80:
                v = buf[i - 2] | (buf[i - 1] << 8)
                i -= 2
                n, d = (v >> 12) + MIN_LEN, (v & 0xFFF) + MIN_DIST
                for _ in range(n):
                    o -= 1
                    put(o, buf[o + d])
            else:
                i -= 1
                o -= 1
                put(o, buf[i])
            flags = (flags << 1) & 0xFF
            if i <= e:
                break
    if o > e:
        raise ValueError('BLZ stream does not reach the raw prefix')
    return bytes(buf)


def _longest_matches(r: bytes, max_chain: int = 256):
    """For every position of r, the longest earlier match (length, distance) within the window."""
    n = len(r)
    best_len = [0] * n
    best_dist = [0] * n
    heads: dict = {}
    for pos in range(n - MIN_LEN + 1):
        key = r[pos:pos + 3]
        chain = heads.get(key)
        if chain is not None:
            limit = min(MAX_LEN, n - pos)
            bl, bd, tried = 0, 0, 0
            target = r[pos:pos + limit]
            for cand in reversed(chain):
                d = pos - cand
                if d < MIN_DIST:
                    continue
                if d > MAX_DIST or tried >= max_chain:
                    break
                tried += 1
                if r[cand:cand + limit] == target:
                    # an overlapping copy (d < length) repeats the last d bytes
                    bl, bd = limit, d
                    break
                ln = 3
                while ln < limit and r[cand + ln] == r[pos + ln]:
                    ln += 1
                if ln > bl:
                    bl, bd = ln, d
            # A source that overlaps the destination (d < length) is fine: comparing the
            # original bytes is exactly the decoder's byte-by-byte copy.
            if bl >= MIN_LEN:
                best_len[pos], best_dist[pos] = bl, bd
            chain.append(pos)
            if len(chain) > 4 * max_chain:
                del chain[:len(chain) - 2 * max_chain]
        else:
            heads[key] = [pos]
    return best_len, best_dist


def compress(data: bytes, size: int | None = None, max_chain: int = 256) -> bytes:
    """Compress `data`.

    size=None : smallest file (padded to a multiple of 4).
    size=S    : exactly S bytes, the layout TWPatch writes (raw prefix grows to fill),
                for putting the result back into a fixed slot. Raises if it cannot fit.
    """
    data = bytes(data)
    n = len(data)
    r = data[::-1]
    blen, bdist = _longest_matches(r, max_chain)
    # Optimal parse in bits: literal 9, match 17 (one flag bit each)
    INF = float('inf')
    cost = [INF] * (n + 1)
    choice = [1] * (n + 1)
    cost[n] = 0
    for pos in range(n - 1, -1, -1):
        c, ch = cost[pos + 1] + 9, 1
        for ln in range(MIN_LEN, blen[pos] + 1):
            v = cost[pos + ln] + 17
            if v < c:
                c, ch = v, ln
        cost[pos], choice[pos] = c, ch
    # Walk the parse, building the stream in reading order and the savings curve
    tokens = []
    pos = 0
    while pos < n:
        ln = choice[pos]
        tokens.append((pos, ln))
        pos += ln
    stream_rev = bytearray()      # stream in the order the decoder reads it
    bounds = [(0, 0)]             # (decompressed bytes done, stream bytes used)
    flag_at = -1
    for t, (pos, ln) in enumerate(tokens):
        if t % 8 == 0:
            flag_at = len(stream_rev)
            stream_rev.append(0)
        if ln == 1:
            stream_rev.append(r[pos])
        else:
            v = ((ln - MIN_LEN) << 12) | (bdist[pos] - MIN_DIST)
            stream_rev.append(v >> 8)
            stream_rev.append(v & 0xFF)
            stream_rev[flag_at] |= 0x80 >> (t % 8)
        bounds.append((pos + ln, len(stream_rev)))

    if size is None:
        # Stop where the savings peak: the smallest file, and always safe in place.
        # Keep at least one raw byte: TWPatch's decoder cannot write byte 0 with a match.
        k, c = max((b for b in bounds if b[0] < n), key=lambda b: (b[0] - b[1], -b[0]))
        raw = n - k
        pad = (-(raw + c)) % 4
        hdr = 8 + pad
        out = data[:raw] + bytes(stream_rev[:c][::-1]) + b'\xFF' * pad
        total = len(out) + 8
        if total > n:
            raise ValueError('data does not compress (store it uncompressed instead)')
        return out + struct.pack('<II', (hdr << 24) | (c + hdr), n - total)

    # TWPatch layout: stream right-aligned before an 8-byte footer, stop at the first
    # boundary where the stream has saved enough for the raw prefix to fit in front.
    if size >= n:
        raise ValueError('the slot is not smaller than the data: nothing to compress')
    need = n + 8 - size
    for k, c in bounds:
        if k - c >= need and 0 < k < n:
            raw_len = size - 8 - c
            out = data[:raw_len] + bytes(stream_rev[:c][::-1])
            return out + struct.pack('<II', (8 << 24) | (c + 8), n - size)
    raise ValueError(f'cannot compress {n:#x} bytes into {size:#x} bytes '
                     f'(best is {n - max(k - c for k, c in bounds) + 8:#x})')
