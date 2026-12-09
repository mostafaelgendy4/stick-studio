# Fonts in this project

One family, two weights, for both Latin and Arabic: **IBM Plex Sans Arabic**.

| file | bytes | sha256 |
|---|---|---|
| IBMPlexSansArabic-Regular.ttf | 235924 | 6f611412270a132bbac838da9259d4c68569b4175f3b3b8fa3fa36a30b56dab9 |
| IBMPlexSansArabic-SemiBold.ttf | 244616 | 597bd5502e5997be4414e4c9c88834b30ff3784250c84f20bce2b20e53ebd467 |
| OFL.txt | 4456 | 7e6b2818edbd8f6a01ae80641cc8f16a51080d08fb4e532be3a0b6f74adb07da |

- Licence: SIL Open Font License 1.1, Copyright (c) 2017 IBM Corp. with Reserved
  Font Name "Plex". Full text: OFL.txt in this directory, retrieved from
  https://raw.githubusercontent.com/google/fonts/main/ofl/ibmplexsansarabic/OFL.txt
- OFL 1.1 permits commercial use, embedding in video, and redistribution with
  software. It does not permit selling the font by itself, and a modified
  version may not use the reserved name "Plex". Neither applies here: the files
  are unmodified and are embedded in rendered frames, not redistributed as a font.
- Pinned by sha256 above, not by branch name: the Google Fonts repository has no
  per-file release tag, so the hash is the version.
- Arabic shaping verified in this environment: Pillow 12.3.0 reports raqm and
  harfbuzz available, and the shaped width of a four-letter Arabic word is
  measurably narrower than the sum of its isolated glyphs (87.36 px vs 114.72 px
  at 40 px), which is what joining looks like when it is actually happening.
