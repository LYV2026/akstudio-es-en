#!/usr/bin/env python3
"""Build optimised image/video derivatives into site/assets/opt/ from tools/media/derivatives.json.
Originals are only read. Requires Pillow and ffmpeg (local tooling; not used in CI)."""
import glob, json, os, shutil, subprocess, sys
from pathlib import Path
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageOps

REPO = Path(__file__).resolve().parents[2]
SITE = REPO / 'site'
OUT = SITE / 'assets/opt'
spec = json.loads((REPO / 'tools/media/derivatives.json').read_text())
tmp = Path('/tmp/ak-media'); tmp.mkdir(exist_ok=True)
if OUT.exists(): shutil.rmtree(OUT)
OUT.mkdir(parents=True)
video = SITE / 'assets/hero-loft-video.mp4'
frame = tmp / 'hero-frame.png'
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', '0', '-i', str(video), '-frames:v', '1', str(frame)], check=True)
# desktop hero video: top 615 px (the embedded watermark sits lower), 1280 wide, no audio
subprocess.run(['ffmpeg', '-v', 'error', '-y', '-i', str(video), '-vf', 'crop=1440:615:0:0,scale=1280:-2', '-c:v', 'libx264',
                '-preset', 'veryfast', '-crf', '28', '-an', '-movflags', '+faststart', str(OUT / 'hero-desktop.mp4')], check=True)
total = 0
for it in spec['images']:
    src = frame if it['src'] == 'assets/opt-src-hero-frame.png' else SITE / it['src']
    im = ImageOps.exif_transpose(Image.open(src))
    im = im.convert('RGBA' if it.get('alpha') else 'RGB')
    if it.get('crop'): im = im.crop(tuple(it['crop']))
    if it.get('alpha'):  # same treatment for every process stage: content box, inset past torn edges, 3:2 cover crop
        bb = im.getchannel('A').point(lambda q: 255 if q > 24 else 0).getbbox()
        if bb: im = im.crop(bb)
        ix, iy = round(im.width * it.get('inset', 0.09)), round(im.height * it.get('inset', 0.09))
        im = im.crop((ix, iy, im.width - ix, im.height - iy))
        tw, th = (im.width, round(im.width / 1.5)) if im.width / 1.5 <= im.height else (round(im.height * 1.5), im.height)
        im = im.crop(((im.width - tw) // 2, (im.height - th) // 2, (im.width - tw) // 2 + tw, (im.height - th) // 2 + th))
    if it.get('alpha'):  # feather every edge so no straight crop line shows on the navy band
        f = max(12, int(min(im.size) * 0.07)); mask = Image.new('L', im.size, 0)
        ImageDraw.Draw(mask).rectangle((f, f, im.width - f, im.height - f), fill=255)
        im.putalpha(ImageChops.multiply(im.getchannel('A'), mask.filter(ImageFilter.GaussianBlur(f / 2))))
    if it.get('aspect'):  # centre cover-crop to width/height ratio
        a = it['aspect']; tw, th = (im.width, round(im.width / a)) if im.width / a <= im.height else (round(im.height * a), im.height)
        im = im.crop(((im.width - tw) // 2, (im.height - th) // 2, (im.width - tw) // 2 + tw, (im.height - th) // 2 + th))
    for w in it['widths']:
        r = im if im.width <= w else im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
        p = OUT / f"{it['out']}-{w}.webp"
        r.save(p, 'WEBP', quality=it.get('q', 72), method=6)
        total += p.stat().st_size
# clean video thumbnails from frames of the original videos (posters carry logos / bars)
for it in spec['video_thumbnails']['items']:
    v = SITE / 'assets/reels' / it['video']; name = Path(it['video']).stem
    dur = float(subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of', 'csv=p=0', str(v)], capture_output=True, text=True, check=True).stdout)
    fr = tmp / f'{name}.png'
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-ss', f'{dur * it["t"]:.2f}', '-i', str(v), '-frames:v', '1', str(fr)], check=True)
    im = Image.open(fr).convert('RGB')
    box = im.convert('L').point(lambda q: 255 if q > 18 else 0).getbbox()
    if box: im = im.crop(box)
    x0, y0, x1, y1 = it['box']; im = im.crop((round(x0 * im.width), round(y0 * im.height), round(x1 * im.width), round(y1 * im.height)))
    tw, th = (im.width, round(im.width * 10 / 16)) if im.width * 10 / 16 <= im.height else (round(im.height * 16 / 10), im.height)
    im = im.crop(((im.width - tw) // 2, (im.height - th) // 2, (im.width - tw) // 2 + tw, (im.height - th) // 2 + th))
    for w in (960, 480):
        r = im if im.width <= w else im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
        p = OUT / f'reel-{name}-{w}.webp'; r.save(p, 'WEBP', quality=72, method=6); total += p.stat().st_size
lg = Image.open(SITE / spec['logo']['src']).convert('RGBA')
lg = lg.crop(lg.getchannel('A').point(lambda q: 255 if q > 8 else 0).getbbox()); lg.save(OUT / spec['logo']['out'], optimize=True)
print(f'{len(list(OUT.iterdir()))} derivatives, images {total // 1024} KB, hero video {(OUT / "hero-desktop.mp4").stat().st_size // 1024} KB')
