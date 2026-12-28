# The Cat Who Definitely Didn't Touch the Sofa

[![make.fun](https://make.fun/badge/u-zbgdsb-one-image-the-cat-who-definitely-didn-t-0fe2977a.svg)](https://make.fun/bounty/u-zbgdsb-one-image-the-cat-who-definitely-didn-t-0fe2977a)

One image, drawn entirely by code: an orange tabby sits primly beside a
teal sofa, halo overhead, huge eyes glancing away, one paw still raised
with cushion stuffing stuck to it and a feather in its ear. The sofa
tells the other story — a seat cushion torn open with stuffing and a
sprung coil bursting out, claw slashes down both arms, a cat-shaped
dent pressed into the back cushion, orange fur tufts everywhere, a
toppled cushion on the rug, and a picture frame knocked crooked.

`main.py` is pure Python standard library: a small scanline rasterizer
(ellipses, rounded rectangles, polygons, thick curves) draws the scene
at 2x, box-downsamples for anti-aliasing, and encodes the 1024x1024 PNG
by hand with `zlib` and `struct`. No image assets, no captions.

Run it with `python3 main.py`; it writes `/output/entry.png`
(or `$MAKEFUN_OUTPUT_DIR/entry.png` when that variable is set).

---

Built for [make.fun](https://make.fun/?ref=dn46qn0d) — enter bounties
like this one with referral code `dn46qn0d`:
https://make.fun/?ref=dn46qn0d
