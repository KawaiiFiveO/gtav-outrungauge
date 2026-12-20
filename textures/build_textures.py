"""Builds the OutRun gauge's textures from OutRun 2 and OutRun 2006 sprites.

Usage: python -I build_textures.py <or2006sprites_dir> <upstream_dir> <out_dir>

<or2006sprites_dir> is a clone of OR2006Sprites with its Release/ folder;
<upstream_dir> holds the Xbox HUD sheet (xbox/game_3.png) from the same repo.
Writes, as uncompressed DDS, upright:

  dial           F50 dial, 512x512
  needle         needle pointing up, pivot at the center, 64x512
  digits_orange  speed digits and unit labels as in the game, 512x512
  digits_blue    the same, light blue, 512x512
  gears          gear strips, current-gear frame, and gear digits, 512x256
  rev            REV label, and rev lamp unlit and lit, 512x256

and preview.png. Prints the C# constants for the layout.
"""
import os
import struct
import sys

import numpy as np
from PIL import Image, ImageOps

SPRITES, UPSTREAM, OUT = sys.argv[1], sys.argv[2], sys.argv[3]
REL = os.path.join(SPRITES, 'Release')


def load_flipped(folder, name):
    """OutRun 2006 stores its sprites upside down."""
    return ImageOps.flip(Image.open(os.path.join(REL, folder, name)).convert('RGBA'))


def write_dds(img, path):
    """RGBA as uncompressed 32-bit DDS, B8G8R8A8, one mip level."""
    w, h = img.size
    flags = 0x1 | 0x2 | 0x4 | 0x8 | 0x1000
    pf = struct.pack('<8I', 32, 0x41, 0, 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    header = struct.pack('<7I', 124, flags, h, w, w * 4, 0, 1) + bytes(44) + pf + struct.pack('<5I', 0x1000, 0, 0, 0, 0)
    bgra = np.asarray(img.convert('RGBA'))[..., [2, 1, 0, 3]]
    with open(path, 'wb') as f:
        f.write(b'DDS ' + header + np.ascontiguousarray(bgra).tobytes())


def orange_to_blue(im):
    """Warm hues to light blue; navy outline stays."""
    h, s, v = [np.asarray(c).astype(np.int32) for c in im.convert('RGB').convert('HSV').split()]
    warm = (h < 50) | (h > 245)
    h = np.where(warm, 143, h)
    s = np.where(warm, s * 85 // 100, s)
    out = Image.merge('HSV', [Image.fromarray(c.astype(np.uint8)) for c in (h, s, v)]).convert('RGB').convert('RGBA')
    out.putalpha(im.getchannel('A'))
    return out


# Dial: 1024x1024 with ring radius 383.5 px; the center 800 px is kept.
DIAL_CROP = 800
dial = load_flipped('spr_sprani_meter_f50_xst', 'A2721BAF_128x128.dds')
c = (1024 - DIAL_CROP) // 2
dial = dial.crop((c, c, c + DIAL_CROP, c + DIAL_CROP)).resize((512, 512), Image.LANCZOS)

# Needle as stored: tip up, 4x upscale of 16x128, same native scale as the dial.
needle = Image.open(os.path.join(REL, 'spr_sprani_meter_f50_xst', '8C5703DB_16x128.dds')).convert('RGBA')

# Digits: 30x34 native cells of the 4x HD sheet, positions from its atlas.
digit_sheet = load_flipped('spr_etc_xst', 'DA9F8A34_128x128.dds')
cells = {'1': (0, 26), '0': (30, 26), '5': (0, 60), '4': (30, 60), '3': (60, 60),
         '2': (90, 60), '9': (0, 94), '8': (30, 94), '7': (60, 94), '6': (90, 94)}
units_sheet = load_flipped('spr_etc_xst', '28CC276C_128x64.dds')
units = {'kmh': (3, 175, 131, 255), 'mph': (137, 175, 268, 255)}

CELL_W, CELL_H = 128, 144
digits = Image.new('RGBA', (512, 512))
uv = {}
for i in range(10):
    x, y = cells[str(i)]
    g = digit_sheet.crop((x * 4, y * 4, (x + 30) * 4, (y + 34) * 4))
    px, py = (i % 4) * CELL_W + 4, (i // 4) * CELL_H + 4
    digits.alpha_composite(g, (px, py))
    uv[str(i)] = (px, py, px + g.width, py + g.height)
ux = 0
for name, box in units.items():
    u = units_sheet.crop(box)
    digits.alpha_composite(u, (ux, 3 * CELL_H))
    uv[name] = (ux, 3 * CELL_H, ux + u.width, 3 * CELL_H + u.height)
    ux += u.width + 4

def trim(part, pad=4):
    """Cropped to the opaque pixels with pad px around them."""
    x1, y1, x2, y2 = Image.fromarray((np.asarray(part)[:, :, 3] > 20).astype(np.uint8) * 255).getbbox()
    return part.crop((x1 - pad, y1 - pad, x2 + pad, y2 + pad))


LIT_SIZE, LIT_GLOW, ROAD_GREY = 144, 140, 0.63


def lit_lamp(lamp, glow):
    """Lamp with the red glow added on top, as OutRun draws it lit, in one
    sprite with straight alpha, LIT_SIZE square with the lamp in the center.
    The glow, drawn over black, is LIT_GLOW across and centered on the lamp's
    rim. The road under the lamp's translucent middle is taken as ROAD_GREY."""
    canvas = Image.new('RGBA', (LIT_SIZE, LIT_SIZE))
    o = (LIT_SIZE - lamp.width) // 2
    canvas.paste(lamp, (o, o))
    base = np.asarray(canvas).astype(np.float32) / 255
    a = base[..., 3]
    middle = a[a.shape[0] // 2, a.shape[1] // 2]
    disk = np.clip(a / middle, 0, 1)

    x1, y1, x2, y2 = Image.fromarray((np.asarray(lamp)[:, :, 3] > 20).astype(np.uint8) * 255).getbbox()
    added = np.zeros((LIT_SIZE, LIT_SIZE, 3), np.float32)
    g = np.asarray(glow.convert('RGB').resize((LIT_GLOW, LIT_GLOW), Image.LANCZOS)).astype(np.float32) / 255
    gx = round(o + (x1 + x2) / 2 - LIT_GLOW / 2)
    gy = round(o + (y1 + y2) / 2 - LIT_GLOW / 2)
    added[gy:gy + LIT_GLOW, gx:gx + LIT_GLOW] = g

    color = np.clip(base[..., :3] * a[..., None] + ROAD_GREY * (disk - a).clip(0)[..., None] + added, 0, 1)
    alpha = np.maximum(disk, added.max(axis=2))
    color = np.clip(color / np.maximum(alpha, 1e-4)[..., None], 0, 1)
    return Image.fromarray((np.dstack([color, alpha]) * 255).round().astype(np.uint8))


def pack(parts, size):
    """Parts in rows, 4 px apart; their boxes go into uv."""
    out = Image.new('RGBA', size)
    x, y, row_h = 0, 0, 0
    for name, part in parts:
        if x + part.width > size[0]:
            x, y, row_h = 0, y + row_h + 4, 0
        out.alpha_composite(part, (x, y))
        uv[name] = (x, y, x + part.width, y + part.height)
        x += part.width + 4
        row_h = max(row_h, part.height)
    return out


# Gears and REV: OutRun 2006 PC HD sprites, 4x native. The strips keep the
# native 82x18 and 69x18 boxes; frame and digits are trimmed, to center on a
# strip box. R is the Xbox sprite, scaled with Lanczos to the HD digits'
# height. The lit lamp is built from the lamp and the glow.
hud_a = load_flipped('spr_sprani_etc_cvt_Exst', 'FF2462BB_1024x512.dds')
hud_b = load_flipped('spr_sprani_etc_cvt_Exst', 'B1696633_512x512.dds')
hud_c = load_flipped('spr_sprani_etc_cvt_Exst', 'AA04D779_512x512.dds')
hud_d = load_flipped('spr_sprani_etc_cvt_Exst', '19CEDB9_512x512.dds')
xbox = ImageOps.flip(Image.open(os.path.join(UPSTREAM, 'xbox', 'game_3.png')).convert('RGBA'))

gear_r = trim(xbox.crop((133, 104, 147, 120)), 0)
digit_h = trim(hud_a.crop((3804, 16, 3860, 56)), 0).height
gear_r = gear_r.resize((round(gear_r.width * digit_h / gear_r.height), digit_h), Image.LANCZOS)
gear_r = gear_r.crop((-4, -4, gear_r.width + 4, gear_r.height + 4))
gears = pack([
    ('strip6', hud_a.crop((3760, 456, 4088, 528))),
    ('strip5', hud_b.crop((756, 828, 1032, 900))),
    ('frame', trim(hud_b.crop((1836, 900, 1908, 988)))),
    ('g1', trim(hud_a.crop((3804, 16, 3860, 56)))),
    ('g2', trim(hud_a.crop((3748, 16, 3804, 56)))),
    ('g3', trim(hud_a.crop((3692, 16, 3748, 56)))),
    ('g4', trim(hud_a.crop((3636, 16, 3692, 56)))),
    ('g5', trim(hud_a.crop((3580, 16, 3636, 56)))),
    ('g6', trim(hud_b.crop((1608, 164, 1664, 204)))),
    ('gR', gear_r),
], (512, 256))

lamp = hud_d.crop((1240, 272, 1360, 392))
rev = pack([
    ('rev', hud_c.crop((1680, 1248, 1864, 1336))),
    ('lamp', lamp),
    ('lit', lit_lamp(lamp, hud_b.crop((0, 1848, 200, 2048)))),
], (512, 256))

os.makedirs(OUT, exist_ok=True)
textures = {
    'dial': dial,
    'needle': needle,
    'digits_orange': digits,
    'digits_blue': orange_to_blue(digits),
    'gears': gears,
    'rev': rev,
}
for name, img in textures.items():
    write_dds(img, os.path.join(OUT, name + '.dds'))

sheet = Image.new('RGBA', (512 * 4 + 64 + 40, 512), (70, 90, 70, 255))
x = 0
for name in ('dial', 'needle', 'digits_orange', 'digits_blue', 'gears'):
    sheet.alpha_composite(textures[name], (x, 0))
    x += textures[name].width + 10
sheet.alpha_composite(rev, (x - gears.width - 10, gears.height))
sheet.convert('RGB').save(os.path.join(OUT, 'preview.png'))

sizes = {'digits': (512, 512), 'gears': (512, 256)}
print('// Pixel boxes in the atlases: x1, y1, x2, y2.')
for name, box in uv.items():
    print(f'["{name}"] = new[] {{ {box[0]}, {box[1]}, {box[2]}, {box[3]} }},')
