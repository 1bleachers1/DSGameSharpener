## Results

Normal mode: 14 frames (top + bottom, 256x192 -> 320x240). Widescreen: 7 top frames rendered with the 16:10 camera codes (256x192 -> 384x240).

### Normal mode (1.25x, both screens)

| Kernel | Detail SSIM, eye σ 0.15 / **0.25** / 0.35 | SSIM | PSNR | Edge blend | Halo | Pixel position error | Pixel width variation | Flat-colour error | Hardware rules |
|---|---|---|---|---|---|---|---|---|---|
| 3DS default (Nintendo) | 93.07 / **96.15** / 97.78 % | 98.25 % | 34.07 dB | 1.75 px | 11.7 % | 0.13 px | 0.48 px | 4 | ok |
| TWPatch "Linear sharpen 1" (TWPatch's default choice) | 92.65 / **95.66** / 97.18 % | 98.21 % | 33.59 dB | 1.00 px | 12.5 % | 0.43 px | 0.13 px | 0 | **breaks** |
| TWPatch "Sono's crisp (original patch)" | 80.37 / **84.17** / 87.00 % | 93.57 % | 27.90 dB | 0.25 px | 0.0 % | 0.62 px | 0.94 px | 0 | ok |
| TWPatch "Sono's crisp (tweaked)" | 79.08 / **83.03** / 86.02 % | 93.13 % | 27.60 dB | 0.50 px | 0.0 % | 0.62 px | 1.12 px | 0 | ok |
| TWPatch "Zero interpolation (double pixel)" | 83.00 / **86.56** / 89.15 % | 94.49 % | 28.70 dB | 0.00 px | 0.0 % | 0.62 px | 1.00 px | 0 | ok |
| TWPatch "Linear interpolation 1" | 92.84 / **95.65** / 97.18 % | 98.12 % | 33.91 dB | 1.00 px | 0.8 % | 0.21 px | 0.12 px | 2 | ok |
| TWPatch "Linear interpolation 2" | 85.78 / **89.24** / 91.76 % | 95.56 % | 30.19 dB | 0.75 px | 0.0 % | 0.30 px | 0.05 px | 0 | ok |
| TWPatch "Sharpen test 1" | 77.14 / **81.33** / 84.49 % | 92.25 % | 26.68 dB | 0.25 px | 18.8 % | 1.09 px | 0.97 px | 0 | **breaks** |
| **DSGameSharpener pure** | 94.21 / **96.87** / 98.22 % | 98.73 % | 35.66 dB | 0.75 px | 0.0 % | 0.08 px | 0.18 px | 0 | ok |
| **DSGameSharpener sharp** (default) | 94.49 / **97.18** / 98.52 % | 98.85 % | 35.99 dB | 0.75 px | 4.7 % | 0.02 px | 0.21 px | 0 | ok |

### Widescreen top screen (1.5x horizontal, 1.25x vertical)

| Kernel | Detail SSIM, eye σ 0.15 / **0.25** / 0.35 | SSIM | PSNR | Edge blend | Halo | Pixel position error | Pixel width variation | Flat-colour error | Hardware rules |
|---|---|---|---|---|---|---|---|---|---|
| TWPatch widescreen, default table (nearest H, "Linear sharpen 1" V) | 80.75 / **84.69** / 87.49 % | 91.45 % | 25.45 dB | 0.00 px | 0.0 % | 0.75 px | 1.00 px | 0 | **breaks** |
| TWPatch widescreen, Nintendo table (nearest H, Nintendo V) | 81.08 / **85.03** / 87.86 % | 91.61 % | 25.68 dB | 0.00 px | 0.0 % | 0.75 px | 1.00 px | 2 | ok |
| **DSGameSharpener widescreen pure** (area H, pure V) | 94.33 / **96.95** / 98.30 % | 98.31 % | 33.47 dB | 0.50 px | 0.0 % | 0.08 px | 0.00 px | 0 | ok |
| **DSGameSharpener widescreen sharp** (area H, sharp V, default) | 94.48 / **97.14** / 98.48 % | 98.41 % | 33.68 dB | 0.50 px | 0.0 % | 0.08 px | 0.00 px | 0 | ok |
