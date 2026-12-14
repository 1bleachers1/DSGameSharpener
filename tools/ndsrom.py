#!/usr/bin/env python3
"""Minimal Nintendo DS ROM reader: header, FAT, ARM9 overlay table, and the
NitroSDK "backward LZ" (BLZ) decompressor used for ARM9 binaries/overlays.

Only reads the ROM; never modifies it.
"""
import struct
from dataclasses import dataclass


def blz_decompress(data: bytes) -> bytes:
    """Decompress NitroSDK/CTR backward-LZ data (overlays, ARM9, 3DS .code).

    Footer (last 8 bytes):
      u32 bufferTopAndBottom: bits 0-23 = encoded length (incl. footer),
                              bits 24-31 = footer length
      u32 extraSize: decompressed size minus compressed size
    Decompression runs from the end of the buffer towards the start.
    """
    data = bytearray(data)
    top_bottom, extra = struct.unpack_from('<II', data, len(data) - 8)
    if extra == 0:
        return bytes(data)
    enc_len = top_bottom & 0xFFFFFF
    hdr_len = top_bottom >> 24
    out = bytearray(len(data) + extra)
    out[:len(data)] = data
    src = len(data) - hdr_len
    end = len(data) - enc_len
    dst = len(out)
    while src > end:
        src -= 1
        flags = out[src]
        for _ in range(8):
            if src <= end:
                break
            if flags & 0x80:
                src -= 2
                v = out[src] | (out[src + 1] << 8)
                disp = (v & 0x0FFF) + 3
                for _ in range((v >> 12) + 3):
                    dst -= 1
                    out[dst] = out[dst + disp]
            else:
                src -= 1
                dst -= 1
                out[dst] = out[src]
            flags = (flags << 1) & 0xFF
    return bytes(out)


@dataclass
class Overlay:
    ovl_id: int
    ram_addr: int
    ram_size: int
    bss_size: int
    file_id: int
    comp_size: int
    compressed: bool


class NDSRom:
    def __init__(self, path):
        self.path = path
        self.f = open(path, 'rb')
        self.hdr = self._read(0, 0x1000)
        h = self.hdr
        u32 = lambda o: struct.unpack_from('<I', h, o)[0]
        self.title = h[0:12].rstrip(b'\0').decode('ascii', 'replace')
        self.game_code = h[12:16].decode('ascii', 'replace')
        self.unit_code = h[0x12]
        self.rom_version = h[0x1E]
        self.header_crc = struct.unpack_from('<H', h, 0x15E)[0]
        self.arm9_off, self.arm9_entry, self.arm9_ram, self.arm9_size = (u32(0x20), u32(0x24), u32(0x28), u32(0x2C))
        self.arm7_off, self.arm7_entry, self.arm7_ram, self.arm7_size = (u32(0x30), u32(0x34), u32(0x38), u32(0x3C))
        self.fnt_off, self.fnt_size = u32(0x40), u32(0x44)
        self.fat_off, self.fat_size = u32(0x48), u32(0x4C)
        self.ovt9_off, self.ovt9_size = u32(0x50), u32(0x54)
        fat = self._read(self.fat_off, self.fat_size)
        self.fat = [struct.unpack_from('<II', fat, i * 8) for i in range(self.fat_size // 8)]
        self.overlays = []
        ovt = self._read(self.ovt9_off, self.ovt9_size)
        for i in range(self.ovt9_size // 32):
            (oid, ram, size, bss, _sinit_s, _sinit_e, fid, comp) = struct.unpack_from('<8I', ovt, i * 32)
            self.overlays.append(Overlay(oid, ram, size, bss, fid, comp & 0xFFFFFF, bool(comp >> 24 & 1)))

    def _read(self, off, size):
        self.f.seek(off)
        return self.f.read(size)

    def file_data(self, fid):
        start, end = self.fat[fid]
        return self._read(start, end - start)

    def overlay_data(self, ovl: Overlay) -> bytes:
        raw = self.file_data(ovl.file_id)
        return blz_decompress(raw) if ovl.compressed else raw

    def arm9_data(self) -> bytes:
        """ARM9 static binary, decompressed if the module params say so."""
        raw = self._read(self.arm9_off, self.arm9_size)
        # NitroSDK module params end with the nitrocode marker words 0xDEC00621, 0x2106C0DE:
        # +0x00 autoload list, +0x04 list end, +0x08 autoload start, +0x0C/+0x10 static bss,
        # +0x14 compressed static end (0 = not compressed), +0x18 SDK version, +0x1C marker.
        marker = raw.find(struct.pack('<II', 0xDEC00621, 0x2106C0DE))
        if marker < 0x1C:
            return raw
        mp = marker - 0x1C
        comp_end = struct.unpack_from('<I', raw, mp + 0x14)[0]
        if comp_end == 0:
            return raw
        comp_len = comp_end - self.arm9_ram
        # The BLZ stream only covers the tail; the uncompressed head (crt0, module params) is kept.
        return blz_decompress(raw[:comp_len]) + raw[comp_len:]

    def overlays_covering(self, addr):
        return [o for o in self.overlays if o.ram_addr <= addr < o.ram_addr + o.ram_size]


if __name__ == '__main__':
    import argparse
    ap = argparse.ArgumentParser(
        description='Print a DS ROM\'s game code and header CRC (the widescreen .bin name is '
                    'GAMECODE-HEADERCRC.bin), and the u16 that every overlay loaded at each given '
                    'address holds there. Read-only.',
        epilog='example: python3 tools/ndsrom.py game.nds 021F6EB8 02188FFC')
    ap.add_argument('rom')
    ap.add_argument('addr', nargs='*', help='hex RAM address(es) to look up')
    args = ap.parse_args()
    rom = NDSRom(args.rom)
    print(f'{rom.title} {rom.game_code} rev{rom.rom_version} headerCRC={rom.header_crc:04X} '
          f'overlays={len(rom.overlays)}')
    # TWiLight Menu++ builds the name with "%s-%X": upper-case hex, no zero padding.
    print(f'widescreen code file name: {rom.game_code}-{rom.header_crc:X}.bin')
    for addr in (int(a, 16) for a in args.addr):
        for o in rom.overlays_covering(addr):
            d = rom.overlay_data(o)
            val = struct.unpack_from('<H', d, addr - o.ram_addr)[0]
            print(f'  0x{addr:08X}: overlay {o.ovl_id} (0x{o.ram_addr:08X}+0x{o.ram_size:X}, '
                  f'compressed={o.compressed}) -> u16 = 0x{val:04X}')
