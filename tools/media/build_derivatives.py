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
    if it.get('alpha'):  # feather every edge so no straight crop line shows on the navy band
        f = max(12, int(min(im.size) * 0.07)); mask = Image.new('L', im.size, 0)
        ImageDraw.Draw(mask).rectangle((f, f, im.width - f, im.height - f), fill=255)
        im.putalpha(ImageChops.multiply(im.getchannel('A'), mask.filter(ImageFilter.GaussianBlur(f / 2))))
    for w in it['widths']:
        r = im if im.width <= w else im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
        p = OUT / f"{it['out']}-{w}.webp"
        r.save(p, 'WEBP', quality=it.get('q', 72), method=6)
        total += p.stat().st_size
for f in sorted(glob.glob(str(SITE / 'assets/reels/*-poster.jpg'))) + [str(SITE / 'assets/reels' / n) for n in
        ('render-cinematico-segunda-vista.webp', 'modern-facade-interior.webp', 'mountain-home-photo.webp')]:
    im = Image.open(f).convert('RGB'); name = Path(f).stem.replace('-poster', '')
    box = im.convert('L').point(lambda v: 255 if v > 18 else 0).getbbox()  # trim letterbox / pillarbox bars
    if box: im = im.crop(box)
    r = im if im.width <= 480 else im.resize((480, round(im.height * 480 / im.width)), Image.LANCZOS)
    p = OUT / f'reel-{name}-480.webp'; r.save(p, 'WEBP', quality=70, method=6); total += p.stat().st_size
print(f'{len(list(OUT.iterdir()))} derivatives, images {total // 1024} KB, hero video {(OUT / "hero-desktop.mp4").stat().st_size // 1024} KB')
