# DSGameSharpener

Sharp, clean DS games on a 3DS, and widescreen that shows more of the game world
instead of stretching the picture.

![Stock 3DS (left) and DSGameSharpener widescreen (right), Pokémon Black](docs/img/screens_town.png)

*Left: Pokémon Black as a 3DS shows it today: soft, with black bars. Right: DSGameSharpener
widescreen: the game draws 20% more of the world, and the 3DS scales it with a sharp
kernel. Both are rendered through a bit-exact model of the 3DS scaler, at the real screen
resolution (400×240 top, 320×240 bottom).*

## What's here

| Part | What it does |
|---|---|
| **Sharp scaler kernel** | Replaces the filter the 3DS uses to enlarge DS games. It is designed by optimisation against real game frames and a model of the eye, within the scaler hardware's rules. |
| **Sharp widescreen** | TWPatch's 384×240 widescreen mode enlarges the picture with nearest neighbour, so every other DS pixel is doubled. DSGameSharpener replaces that with exact area coverage: every DS pixel is exactly 1.5 screen pixels wide. |
| **Pokémon Black widescreen codes** | Codes that widen the game's 3D cameras, so the wider picture shows more of the world: TWiLight Menu++'s two overworld codes, plus a new battle code and a second overworld camera (untested). A new sprite fix keeps the Pokémon and trainers in battle from looking stretched. |
| **TwlBg patcher** | Puts the new kernels into the `TwlBg.cxi` that TWPatch makes on your own console. |
| **Tools** | Design and score kernels, preview any DS screenshot as a 3DS would show it, and find camera codes for other games. |

## Why DS games look blurry on a 3DS

A DS screen is 256×192 pixels. In DS mode the 3DS enlarges each DS screen by 1.25× to
320×240 (the top screen is 400×240, hence the black bars). A hardware scaler does this.
It filters every line with 6 taps and a small table of weights, which the TwlBg system
module programs.

Nintendo's table is a smooth, Lanczos-like interpolator. On pixel art it:

* spreads every edge over about 1.75 screen pixels;
* adds bright and dark fringes (halo) of up to 11.7% of an edge's contrast;
* does not add up to exactly 1.0, so flat colours come out up to 4 levels (of 255) off.

Holding START or SELECT while a DS game boots shows it unscaled instead. That is sharp,
but small, with a wide border.

## How sharp can 1.25× be?

At 1.25×, every 4 DS pixels must become 5 screen pixels, and a screen pixel cannot be
split. So no table can make every DS pixel a crisp block of the same size. There are two
ways to fail:

* **Nearest neighbour** (for example TWPatch's "Zero interpolation") makes every 4th
  pixel 2 screen pixels wide. Edges are hard, but pixel sizes are uneven: letters get
  thick and thin strokes, and scrolling shimmers.
* **Blending** keeps pixel sizes even, but an edge that falls inside a screen pixel gets
  an in-between colour.

The ideal picture has every DS pixel as a perfect 1.25×1.25 rectangle. DSGameSharpener
looks for the table whose output looks closest to that ideal *as the eye sees it* at
handheld distance.

## The algorithm

1. **A bit-exact scaler model.** `sharpener/lgyfb.py` reimplements the 3DS scaler
   (LgyFb): output patterns, phases, the 6-tap windows, coefficient masking, rounding and
   clamping. It matches profi200's C++ model of the hardware bit for bit
   (`tests/test_lgyfb.py`).
2. **The ideal image.** Each DS pixel is drawn as a perfect rectangle on a finer grid.
3. **An eye model.** The ideal and the screen are both blurred by a Gaussian of σ = 0.25
   screen pixels, roughly the eye's blur at handheld distance. Results are also reported
   at σ 0.15 and 0.35.
4. **Constrained least squares on real game lines.** It minimises
   ‖G<sub>σ</sub> (displayed − ideal)‖² over every row and column of 21 Pokémon Black
   frames (overworld, rooms, battle, text, title), with hard constraints:
   * each phase's weights add up to exactly 1.0, so flat colours are exact;
   * the hardware's rules (profi200's research, libn3ds `lgycap.c`): the first phase may
     hold only one non-zero weight, and the outer taps have smaller ranges;
   * mirror symmetry, so both edges of every pixel are treated alike.

   A small penalty on the outer taps keeps halos low. The constraints are solved exactly
   (null-space method), not approximated by penalties.
5. **Quantisation** to the hardware format (multiples of 16, 0x4000 = 1.0), keeping each
   phase's sum exactly 0x4000.

The result is `kernels/sharp_125.json`. Its weights per tap (rows) and phase (columns):

```
tap 0   0   -0.001  -0.007  -0.014   0
tap 1   0    0      -0.014  -0.029   0
tap 2   0    0.220   0.521   0.824   1
tap 3   1    0.824   0.521   0.220   0
tap 4   0   -0.029  -0.014   0       0
tap 5   0   -0.014  -0.007  -0.001   0
```

That is area coverage (`kernels/pure_125.json`: blends of ¼, ½ and ¾) plus a little edge
contrast (−1% to −3% on the next pixels), just enough that the eye reads the blended pixels
as crisp edges.

For widescreen's 1.5× (4 → 6 pixels), the same optimisation returns exact area coverage:
each DS pixel becomes 1, ½ + ½, 1 screen pixels. It is the same table Nintendo uses for GBA
games (`kernels/wide_150.json`).

## Results

Scored on 21 frames of Pokémon Black through the bit-exact scaler model, against the ideal
picture, both blurred by the eye model. `python3 tools/evaluate.py` reproduces these
numbers. All columns and the widescreen table are in [docs/results.md](docs/results.md).

**Normal mode** (1.25×, both screens; detail SSIM at eye blur σ 0.25):

| Kernel | Detail SSIM | PSNR | Edge blend | Halo | Position error | Width variation | Flat error | Hardware rules |
|---|---|---|---|---|---|---|---|---|
| 3DS default (Nintendo) | 96.15 % | 34.07 dB | 1.75 px | 11.7 % | 0.13 px | 0.48 px | 4 | ok |
| TWPatch default ("Linear sharpen 1") | 95.66 % | 33.59 dB | 1.00 px | 12.5 % | 0.43 px | 0.13 px | 0 | **breaks** |
| TWPatch "Zero interpolation" (nearest) | 86.56 % | 28.70 dB | 0.00 px | 0.0 % | 0.62 px | 1.00 px | 0 | ok |
| TWPatch "Linear interpolation 1" | 95.65 % | 33.91 dB | 1.00 px | 0.8 % | 0.21 px | 0.12 px | 2 | ok |
| DSGameSharpener pure | 96.87 % | 35.66 dB | 0.75 px | 0.0 % | 0.08 px | 0.18 px | 0 | ok |
| **DSGameSharpener sharp** (default) | **97.18 %** | **35.99 dB** | 0.75 px | 4.7 % | **0.02 px** | 0.21 px | 0 | ok |

**Widescreen** top screen (1.5× across, 1.25× down; the edge and pixel columns are for the
horizontal kernel):

| Kernel | Detail SSIM | PSNR | Edge blend | Halo | Position error | Width variation | Flat error | Hardware rules |
|---|---|---|---|---|---|---|---|---|
| TWPatch widescreen (nearest across, its default table down) | 84.69 % | 25.45 dB | 0.00 px | 0.0 % | 0.75 px | 1.00 px | 0 | **breaks** |
| **DSGameSharpener widescreen** (area across, sharp down) | **97.14 %** | **33.68 dB** | 0.50 px | 0.0 % | 0.08 px | 0.00 px | 0 | ok |

Compared with the stock 3DS filter, the sharp kernel has 36% less squared error, less than
half the edge blur and less than half the halo, and flat colours are exact. In widescreen
it has 85% less squared error than TWPatch's nearest neighbour, and every DS pixel is the
same width.

* **Detail SSIM**: structural similarity to the ideal, on the parts of the frames with
  detail (100 = identical).
* **PSNR**: pooled over all frames.
* **Edge blend**: screen pixels per edge with an in-between colour.
* **Halo**: overshoot beside an edge, in % of the edge's contrast.
* **Position error**: how far a DS pixel's light lands from where it should, in screen pixels.
* **Width variation**: how much the apparent width of a DS pixel changes along the line
  (nearest neighbour: 1 vs 2 pixels).
* **Flat error**: the most a flat colour changes, in levels of 255.
* **Hardware rules**: whether the table obeys the scaler's documented limits. TWPatch's
  default table ("Linear sharpen 1") does not: its first phase has 3 non-zero weights.

Close-ups at 4× (each block is one 3DS screen pixel):

![Normal mode close-ups](docs/img/compare_normal.png)

![Widescreen close-ups](docs/img/compare_wide.png)

## Widescreen

The 3DS top screen is 16:10. Real widescreen needs two parts working together:

1. **The game draws a wider view.** DS games build their 3D projection from an aspect
   ratio, usually 4:3 (0x1555 in the DS's fixed-point format). A cheat code raises it to
   16:10 (0x199A, ×1.2), so the game draws 20% more of the world into the same 256×192
   frame. In the frame itself the world now looks squeezed.
2. **The 3DS shows that frame wider.** TWPatch's widescreen option makes TwlBg scale the
   top screen to 384×240 (1.5× across instead of 1.25×). That un-squeezes it: the world has
   its normal proportions again, and you see more of it.

384 and not 400: the scaler repeats a pattern of at most 8 output pixels, so the widths it
can make are 256 × (outputs ÷ inputs). The widest that fits is 3 ÷ 2 = 384 (8 ÷ 5 would be
410), which leaves an 8-pixel bar on each side.

DSGameSharpener's part:

* the horizontal 1.5× uses area coverage instead of TWPatch's nearest neighbour (same 32
  bytes of the widescreen payload, rewritten);
* the vertical 1.25× and the bottom screen use the sharp kernel;
* `widescreen/IRBO-8485.bin` widens Pokémon Black's cameras and keeps its battle sprites in shape:

| Code | Does | Status |
|---|---|---|
| `92282308` | overworld camera in use (from TWiLight Menu++) | tested: widens the overworld and indoor maps |
| `92188FFC` | overworld camera setup (from TWiLight Menu++) | used when the overworld camera is created |
| `921C1BF0` | a second camera set up with the overworld | found by static analysis; no tested scene used it |
| `921F6EB8` | battle camera (new) | tested: battles are widened |
| `E2005060`, `52015070` | battle sprites (new): squeezes the Pokémon and trainer sprites back to their shape | tested: 1/1.2 as wide, standing in the same place |

The camera codes only write if the expected value is at that address, because many
overlays share these addresses. The sprite fix writes a 40-byte routine over an unused
text string in the game's main code, and hooks it in only where the original instructions
are.

![Battle as the 3DS shows it: 4:3, widescreen without the sprite fix, widescreen with it](docs/img/battle_sprites.png)

*Left: 4:3. Middle: widescreen with the camera codes alone: the stage is wider and in
proportion, but Tepig and Snivy are 1.2× too wide. Right: with the sprite fix. All three
through the scaler model with DSGameSharpener's kernels.*

**Why the sprites needed their own fix.** In the normal battle view the game draws the
Pokémon and trainers with a fixed 2D projection (one unit per pixel), at positions it takes
from the battle camera. The wider camera moves them to the right places but leaves them
4:3-wide, so the 3DS shows them 1.2× too wide. In close-ups the game places them in the 3D
world instead, where the wider camera already narrows them. The fix adds a horizontal
scale of 1/1.2 to each sprite's matrix, right after its position, so it shrinks around the
point it stands on, rotations and animations included. It does this only in the 2D view,
and only while the 3D picture is on the top screen (the 3DS doesn't stretch the bottom
one). Source: `widescreen/IRBO-8485-sprites.s`. It works on any sprite the game's animated
sprite system draws in its 2D view, so outside battles it may affect other scenes that use
it; the Pokémon summary screen (bottom screen, 3D placement) is unaffected.

**What stays stretched.** Anything else the game draws in 2D rather than through its 3D
camera is shown 1.2× wider: text boxes, menus, the battle HUD, the trainer portraits before
a battle. Scenes whose cameras these codes don't cover, such as the title screen, are
stretched too. The bottom screen has no widescreen mode.

## Install on a 3DS

You need:

* a 3DS, 2DS or New 3DS with **Luma3DS**, with **"Enable loading external FIRMs and
  modules"** turned on (hold SELECT while powering on to open Luma3DS's settings);
* **TWPatch** by Sono, a 3DS app that patches your console's own TwlBg;
* a computer with Python 3 and `pip install -r requirements.txt` (numpy, Pillow);
* for widescreen: **TWiLight Menu++** with nds-bootstrap, which launches the game and
  applies the codes.

Nintendo's TwlBg code never leaves your console: TWPatch reads it from your 3DS, and
DSGameSharpener only edits the file TWPatch made. Nothing on the 3DS's internal memory is
changed. To undo everything, delete `sd:/luma/sysmodules/TwlBg.cxi`.

### 1. Make a TwlBg.cxi with TWPatch (on the 3DS)

Run TWPatch. Any table in its list is fine; the next step replaces it.

* For **normal mode**, hold **START** to save and exit.
* For **widescreen**, hold **START + X** to save and exit.

TWPatch writes `sd:/luma/sysmodules/TwlBg.cxi`. If you want both modes, run it twice and
copy the file off the SD card after each run.

### 2. Patch it (on a computer)

```bash
python3 tools/patch_twlbg.py TwlBg.cxi
```

It reports what it found (which TWPatch table, and whether the widescreen payload is
there), writes `TwlBg_sharp.cxi`, then reads the new file back and checks it. Options:

* `--kernel pure`: area coverage only, with no edge contrast at all;
* `--kernel nintendo`: put the stock 3DS table back;
* `--wide nearest`: keep TWPatch's nearest-neighbour widescreen;
* `--info`: only report what the file contains.

### 3. Copy it back

* **Normal mode, for every DS game:** copy `TwlBg_sharp.cxi` to
  `sd:/luma/sysmodules/TwlBg.cxi`.
* **Widescreen through TWiLight Menu++:** copy the patched widescreen file to
  `sd:/_nds/TWiLightMenu/TwlBg/Widescreen.cxi`. TWiLight Menu++ moves it into
  `/luma/sysmodules/` when it launches a game in widescreen, and puts your normal
  `TwlBg.cxi` back when you return to the menu.

### 4. Widescreen codes for Pokémon Black

Copy `widescreen/IRBO-8485.bin` to `sd:/_nds/TWiLightMenu/extras/widescreen/`. TWiLight
Menu++ uses a file there instead of its own bundled code for the game. Then set the game's
aspect ratio to 16:10 in TWiLight Menu++ (globally, or in the game's per-game settings).

The file only fits *Pokémon Black Version (USA, Europe) (NDSi Enhanced)*, game code IRBO
with header CRC 8485. `python3 tools/ndsrom.py game.nds` prints both values for any ROM.

## Other games

The sharp kernel works for every DS game: it replaces how the 3DS scales, not anything in
the game.

Widescreen needs codes for each game. TWiLight Menu++ ships codes for hundreds of games;
any of them work with the sharp widescreen TwlBg. To make codes for a game without any:

```bash
python3 tools/find_camera_aspect.py game.nds
```

This lists aspect-ratio constants next to a field-of-view pair, and every exact 4:3
value, in the ARM9 binary and all overlays. For each one it prints a conditional code and
the values other overlays hold at the same address. Test every candidate in an emulator.
Write the working codes in a text file like `widescreen/IRBO-8485.txt`, then run
`python3 tools/make_widescreen_bin.py codes.txt` to get the `.bin`.

How the Pokémon Black codes were found: the static scan lists the overlay literals
(0x02188FFC and 0x021C1BF0 hold exactly 4:3; 0x021F6EB8 is the battle camera, aspect 1.35
next to a 26° FOV). The codes were then tried in DeSmuME, rendering the same savestates with
and without them. TWiLight's two codes widen every overworld and indoor scene tested. The
battle code has to be active when a battle starts, because the battle camera is built
then. The second overworld camera (0x021C1BF0) is built by a function that never ran in the
tested scenes, so its effect is not confirmed.

The sprite fix came from logging the DS's 3D geometry commands in DeSmuME during a battle,
which led to the code that builds each sprite's matrix (0x02015062–0x02015172 in the main
binary) and its 2D/3D switch. It was tested by playing the same battle inputs with the
camera codes alone, with the fix, and with the fix's factor set to 1.0. With 1.0, every
frame is identical to the camera codes alone, so the hook changes nothing else. With 1/1.2,
the 47 of 72 sampled frames that show sprites in the 2D view change and the close-ups
don't; Snivy goes from 36 to 30 pixels wide with its centre unchanged, Tepig from 59 to 49,
and the trainers likewise.

## Tools

| Command | What it does |
|---|---|
| `python3 tools/preview.py shot.png --compare` | Shows a 256×192 DS screenshot as the 3DS would: stock on the left, sharp on the right. `--mode wide` for widescreen, `--kernel pure\|nintendo\|<preset>\|file.json`. |
| `python3 tools/design_kernels.py` | Designs `sharp_125`, `pure_125` and `wide_150` from the frames in `samples/` and writes `kernels/` (about 45 s). `--sigma` sets the eye blur, `--ring` the halo penalty. |
| `python3 tools/evaluate.py --report docs/results.md --images docs/img` | Scores the kernels (about 20 minutes) and draws the comparison images. |
| `python3 tools/patch_twlbg.py TwlBg.cxi` | Patches a TWPatch-made TwlBg (see above). |
| `python3 tools/find_camera_aspect.py game.nds` | Finds candidate widescreen codes. |
| `python3 tools/make_widescreen_bin.py codes.txt` | Turns a code text file into the `.bin` TWiLight Menu++ reads. |
| `python3 tools/ndsrom.py game.nds [addr ...]` | Shows a ROM's game code and header CRC, and what each overlay holds at an address. |

`kernels/` also has the tables as text matrices (`matrix_*.txt`, the format of profi200's
`lgyFbScaler` tool) and as a C header (`twpatch_kernels.h`, TWPatch's table layout).

The tests need pytest (`pip install pytest`; `unicorn` too for the tests that run ARM code):

```bash
python3 -m pytest tests
```

They check the scaler model against profi200's C++ model, the hardware rules of every
kernel, the BLZ compressor (in its own decoder, an in-place 3DS-style decoder and TWPatch's
layout), and the TwlBg patcher on synthetic files. A stand-in for TWPatch's widescreen
payload (`tests/fixtures/wide_standin.s`), with DSGameSharpener's change applied, runs on
an emulated ARM11, and the test reads back the scaler registers it programs. For the
Pokémon Black codes, they check that the `.bin` matches the text file, and run the battle
sprite routine inside the hooked game instructions on an emulated ARM: in the 2D view on
the top screen, on the bottom screen, and in the 3D view.

## Limits

* **Not tested on a real 3DS yet.** The scaler model is bit-exact with profi200's model of
  the hardware, the rewritten widescreen code was run on an emulated ARM11 inside TWPatch's
  payload, and the patched file's compression is checked with an in-place decoder like the
  3DS's. A patched `TwlBg.cxi` has not been booted on a console. If DS games show a black
  screen, delete `sd:/luma/sysmodules/TwlBg.cxi`.
* The patcher expects a file made by TWPatch, with exactly one known table.
* 1.25× can't be perfect (see above): DS pixels keep an even size and their position,
  but some edges are blended over one screen pixel.
* Widescreen stretches 2D layers (text, menus, the battle HUD) by 1.2× and leaves 8-pixel
  bars. Pokémon Black's battle sprites are squeezed back by its sprite fix; 2D sprites in
  other games stay stretched.
* The squeezed sprites are drawn 1/1.2 as wide by the DS itself, which drops one in six of
  their pixel columns before the 3DS widens them again, so they lose a little detail.
* The codes are for one release of Pokémon Black (IRBO, header CRC 8485). One camera code
  (0x021C1BF0) is untested. All the codes were tested in DeSmuME, not yet with TWiLight
  Menu++ on a 3DS.

## Credits

* **Sono**: TWPatch, which finds and patches TwlBg's scaler table and adds the widescreen
  mode. TWPatch's preset tables are listed in `sharpener/kernels.py` only so the patcher
  can recognise them and the benchmark can compare them.
* **profi200**: the research on the LgyFb scaler (open_agb_firm, libn3ds), its hardware
  rules, and the C++ scaler model used to check this one.
* **Kingcom**: armips, used to check the rewritten widescreen code and to assemble the
  tests' stand-in payload.
* **TWiLight Menu++ and nds-bootstrap** (DS-Homebrew): widescreen launching and the
  original Pokémon Black overworld codes.

DSGameSharpener contains no Nintendo code or game data. The `samples/` frames are
256×192 screenshots for measuring the scaler.
