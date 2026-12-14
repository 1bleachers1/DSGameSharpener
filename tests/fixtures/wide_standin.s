; Stand-in for TWPatch's widescreen payload, written for DSGameSharpener's tests.
;
; TWPatch (by Sono) is not redistributable, so the tests do not carry its payload.
; This program only reproduces what the patcher depends on: the scaler registers a
; 384x240 widescreen payload programs, and the nearest-neighbour 1.5x store loops
; (r2 = horizontal coefficients) that tools/patch_twlbg.py looks for and rewrites.
;
;   armips wide_standin.s -strequ OUT wide_standin.bin
;
.3ds
.thumb
.create OUT,0

        ldr     r1, =#0x1ED02200        ; top LCD: 384-pixel window, centred
        mov     r2, #8
        str     r2, [r1, #0x18]
        ldr     r2, =#391
        str     r2, [r1, #0x1C]
        ldr     r1, =#0x1EC11000        ; LgyFb, top screen: output 384x240
        ldr     r2, =#383 | (239 << 16)
        str     r2, [r1, #4]
        ldr     r0, =#0x1EC11300        ; horizontal matrix: length - 1, pattern
        mov     r3, #5
        str     r3, [r0]
        mov     r3, #0x1B               ; 0b011011: 6 outputs per 4 inputs
        str     r3, [r0, #4]
        add     r2, r0, #0              ; r2 = horizontal coefficients (+0x40)
        add     r2, #0x40
        mov     r1, #0                  ; nearest neighbour: taps 0-2 = 0
        mov     r3, #24
@@zero1:
        stmia   r2!, {r1}
        sub     r3, #1
        bne     @@zero1
        mov     r1, #0x40               ; tap 3 = 1.0 (0x4000)
        lsl     r1, r1, #8
        mov     r3, #8
@@one:
        stmia   r2!, {r1}
        sub     r3, #1
        bne     @@one
        mov     r1, #0                  ; taps 4-5 = 0
        mov     r3, #16
@@zero2:
        stmia   r2!, {r1}
        sub     r3, #1
        bne     @@zero2
        b       @@end
.pool
@@end:
.close
