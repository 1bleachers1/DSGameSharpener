; Battle sprite fix for Pokemon Black (IRBO-8485) in 16:10 widescreen.
;
; The 3DS shows the widened 256x192 frame 1.2x wider than it is tall. The battle stage is
; 3D and the widescreen camera code already draws it 1/1.2 as wide, so it looks right.
; The Pokemon and trainer sprites are not: in the normal battle view the game draws them
; with a fixed 2D projection (1 unit = 1 pixel) at a position it takes from the camera,
; so their positions follow the wider view but their width does not, and they end up
; 1.2x too wide. This routine squeezes them horizontally by 1/1.2 around the point they
; stand on.
;
; Hook: the sprite base-matrix setup in the main ARM9 binary. The game has just sent
; MTX_TRANS(anchor) with r0 = 0x04000470 and is about to test flag30 ([sp+0x30]):
;     02015070  ldr r0, [sp, #0x30]   ; flag30: 1 = 2D view, 0 = sprite placed in the 3D world
;     02015072  cmp r0, #0
;     02015074  bne 0x0201507C        ; 2D view: skip the billboard matrix
;     02015076  add r0, sp, #0x148
;     02015078  blx 0x0207D8FC        ; 3D: multiply by the billboard matrix
; The code replaces the first two instructions with a call here, which sets the flags the
; same way, so the bne behaves as before. A scale sent right after the anchor applies to
; everything drawn for the sprite after it (its offset, rotation, scale and every cell).
;
; Squeezes only when the sprite is in the 2D view (flag30 != 0; in 3D close-ups the
; wider camera already narrows the sprites) and the 3D engine is shown on the upper
; screen (POWCNT1 bit 15; the 3DS does not stretch the lower screen).
;
; Lives in the unused "[SDK+NINTENDO:DWC...]" version string at 0x02005050..0x02005093:
; the only reference to that string passes it to a function that is just "bx lr", and
; nothing in the ARM9 binary, its overlays, the ARM7 binary or the DSi binaries points
; into it. No literal pool, so nothing in the routine is read as data.
;
;   armips IRBO-8485-sprites.s -strequ OUT routine.bin
;
; IRBO-8485.txt carries the 40 bytes this produces as an E (write block) code, followed
; by the hook "02015070 FFF6F7EF" (bl 0x02005060), written only if 0x02015070 still holds
; the original 0x2800980C.

K equ 0xD55                     ; squeeze factor in 20.12 fixed point: 0xD55 = 0.8333 = 1/1.2

.nds
.thumb
.create OUT, 0x02005060
squeeze:
    ldr   r1, [sp, #0x30]       ; caller's flag30 (bl does not move sp)
    cmp   r1, #0
    beq   @@ret                 ; 3D: Z=1, the caller multiplies the billboard matrix
    mov   r1, r0                ; r0 = MTX_TRANS (0x04000470)
    sub   r1, #0xB6
    sub   r1, #0xB6             ; 0x04000304 POWCNT1
    ldrh  r1, [r1]
    lsl   r1, r1, #16           ; bit 15 (3D engine on the upper screen) -> N
    bpl   @@keep                ; 3D on the lower screen: the 3DS does not stretch it
    mov   r1, K >> 8
    lsl   r1, r1, #8
    add   r1, K & 0xFF
    sub   r0, #4                ; MTX_SCALE (0x0400046C)
    str   r1, [r0]              ; x * K
    mov   r1, #1
    lsl   r1, r1, #12           ; 1.0
    str   r1, [r0]              ; y
    str   r1, [r0]              ; z
@@keep:
    cmp   r0, #0                ; r0 is an I/O address, so Z=0: the caller's bne is taken
@@ret:
    bx    lr
.close
