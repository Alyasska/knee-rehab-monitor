"""Demo video of the project, built from the project's own pages and renders: video/demo.mp4 (1920x1080, about 30 s).
Needs firefox (headless screenshots), kicad-cli for the board render, and the pip packages pillow and imageio-ffmpeg.

    python video/make_video.py            # a few minutes: the frames are browser screenshots, several per browser start
"""
import pathlib, subprocess, shutil, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg

ROOT = pathlib.Path(__file__).resolve().parent.parent
W, H, FPS = 1920, 1080, 30
TMP = pathlib.Path(tempfile.mkdtemp(prefix="kneevid"))
PROFILE = TMP / "ffp"; PROFILE.mkdir()
BAND = 104                                          # white information strip under the picture
VH = H - BAND
NOTO = "/usr/share/fonts/truetype/noto/NotoSans-%s.ttf"
F_TITLE, F_LABEL, F_VALUE = ImageFont.truetype(NOTO % "Bold", 28), ImageFont.truetype(NOTO % "Regular", 17), ImageFont.truetype(NOTO % "Regular", 24)
INK, MUTE, HAIR = (15, 42, 61), (86, 107, 123), (214, 224, 229)


def shot(url, name, h=VH):
    return shots([url], h)[0]


def shots(urls, h=VH, batch=8):
    """Screenshots of several pages per browser start: the pages are stacked as frames in one tall page, the browser takes
    one picture of it, and the picture is cut into the frames. Starting the browser is most of the cost of one screenshot."""
    out = []
    for k in range(0, len(urls), batch):
        part = urls[k:k + batch]
        page, png = TMP / "stack.html", TMP / "stack.png"
        page.write_text("<!doctype html><meta charset=utf-8><style>html,body{margin:0;background:#fff}iframe{display:block;border:0;width:%dpx;height:%dpx}</style>" % (W, h)
                        + "".join(f'<iframe src="{u}"></iframe>' for u in part))
        subprocess.run(["firefox", "--headless", "--no-remote", "--profile", str(PROFILE), f"--window-size={W},{h * len(part)}", "--screenshot", str(png), page.as_uri()],
                       capture_output=True, timeout=240)
        im = Image.open(png).convert("RGB")
        assert im.size == (W, h * len(part)), im.size
        out += [im.crop((0, j * h, W, (j + 1) * h)) for j in range(len(part))]
    return out


def caption(view, title, specs):
    """The picture on top, and under it a strip set like a data sheet line: name on the left, labelled values on the right."""
    im = Image.new("RGB", (W, H), (255, 255, 255))
    im.paste(view, (0, 0))
    d = ImageDraw.Draw(im)
    d.line([0, VH, W, VH], fill=HAIR, width=1)
    d.text((96, VH + BAND / 2), title, font=F_TITLE, fill=INK, anchor="lm")
    x = W - 96
    for label, value in reversed(specs):
        w = max(d.textlength(label.upper(), font=F_LABEL), d.textlength(value, font=F_VALUE))
        x -= w
        d.text((x, VH + 26), label.upper(), font=F_LABEL, fill=MUTE)
        d.text((x, VH + 50), value, font=F_VALUE, fill=INK)
        x -= 64
    return im


def card(html, name):
    p = TMP / f"{name}.html"
    p.write_text(f"""<!doctype html><meta charset=utf-8><style>
html,body{{margin:0;height:100%;background:#fff;color:#0f2a3d;font-family:'Noto Sans',sans-serif}}
body{{padding:150px 96px 0;box-sizing:border-box}}
h1{{font-size:44px;font-weight:700;margin:0 0 44px}}
table{{border-collapse:collapse;width:100%;font-size:32px}} td,th{{padding:20px 0;border-top:1px solid #d6e0e5;text-align:left;font-weight:400}}
tr:last-child td{{border-bottom:1px solid #d6e0e5}} th{{font-size:17px;letter-spacing:.06em;text-transform:uppercase;color:#566b7b;border-top:0;padding:0 0 12px}}
td:nth-child(2){{font-weight:700;font-variant-numeric:tabular-nums;width:330px}} td:nth-child(3){{color:#566b7b;font-size:26px;width:640px}}
</style>{html}""")
    return shot(p.as_uri(), name, H)


def ease(q):
    return q * q * (3 - 2 * q)


def main():
    out = ROOT / "video" / "demo.mp4"
    ff = subprocess.Popen([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
                           "-c:v", "libx264", "-preset", "slow", "-crf", "18", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(out)], stdin=subprocess.PIPE)
    state = dict(last=None, n=0)                   # frames go straight to the encoder; scenes are joined with short cross-fades
    def put(im):
        ff.stdin.write(im.tobytes()); state["last"] = im; state["n"] += 1
    def scene(imgs, fade=12):
        imgs = iter(imgs); first = next(imgs)
        if state["last"] is not None and fade:
            a = state["last"]
            for k in range(fade):
                put(Image.blend(a, first, (k + 1) / (fade + 1)))
        put(first)
        for im in imgs:
            put(im)

    # 1 clinician screen, the open recording played about 5x faster
    def clinic(n=int(11 * FPS / 2)):               # the page itself updates 15 times a second: every frame is held twice
      urls = [(ROOT / "sim/clinic_6Asen.html").as_uri() + f"?t={8 + (66 - 8) * k / (n - 1):.2f}&snap=1&lang=ru&az={-0.6 + 0.35 * ease(k / (n - 1)):.3f}" for k in range(n)]
      for k, im in enumerate(shots(urls)):
        im = caption(im, "Приложение врача", [("Запись", "6Asen"), ("Воспроизведение", "×5")])
        for _ in range(2 if k < n - 1 else 2 + int(0.8 * FPS)):
            yield im
        print("clinic", k + 1, n, flush=True)
    scene(clinic(), fade=0)

    # 2 the module: closed, turning, then taken apart
    def module(n=int(8 * FPS)):
      urls = [(ROOT / "cad/out/module_viewer.html").as_uri() + f"?snap=1&clean=1&still=1&ex={ease(np.clip((k / (n - 1) - 0.25) / 0.45, 0, 1)):.3f}&az={0.5 + 1.9 * k / (n - 1):.3f}" for k in range(n)]
      for k, im in enumerate(shots(urls, batch=12)):
        cw, ch = int(W * 0.88), int(VH * 0.88)                         # the page without its panels, centre enlarged; the taken-apart
        top = (VH - ch) // 2 + 53                                      # module sits 53 px below the page centre and is 768 px tall
        im = im.crop(((W - cw) // 2, top, (W + cw) // 2, top + ch)).resize((W, VH), Image.LANCZOS)
        yield caption(im, "Сенсорный модуль", [("Исполнения", "бедро / голень"), ("Габариты", "46 × 28 × 14,2 мм"), ("Аккумулятор", "140 мА·ч")])
        print("module", k + 1, n, flush=True)
    scene(module())

    # 3 the two routed boards: slow push-in on the KiCad renders
    for png, sec, title, specs in (
            ("render_top.png", 4, "Печатная плата, модуль бедра", [("Размер", "42 × 24 мм"), ("Слои", "2"), ("МК / АЦП", "nRF52840 / ADS1292"), ("DRC", "0 ошибок")]),
            ("render_shank_top.png", 3, "Печатная плата, модуль голени", [("Размер", "42 × 24 мм"), ("Слои", "2"), ("МК / ИНС", "nRF52840 / LSM6DS3TR-C"), ("DRC", "0 ошибок")])):
        src = Image.open(ROOT / "hw/out" / png).convert("RGB")
        sw, sh = src.size; n = int(sec * FPS); imgs = []
        for k in range(n):
            z = 1.0 + 0.22 * ease(k / (n - 1)); cw, ch = sw / z, sw / z * VH / W
            cx, cy = sw / 2, sh / 2
            im = src.crop((int(cx - cw / 2), int(cy - ch / 2), int(cx + cw / 2), int(cy + ch / 2))).resize((W, VH), Image.LANCZOS)
            imgs.append(caption(im, title, specs))
        scene(imgs)

    # 4 numbers
    e = card("""<h1>Результаты проверки</h1><table>
<tr><th>Параметр</th><th>Значение</th><th>Условия</th></tr>
<tr><td>Чувствительность детектора</td><td>100 %</td><td>43 из 43 сокращений, открытые записи</td></tr>
<tr><td>Прогностическая ценность (PPV)</td><td>95,6 %</td><td>те же записи</td></tr>
<tr><td>Счёт повторов</td><td>21 / 21</td><td>записей, эталон: гониометр</td></tr>
<tr><td>Рассогласование модулей по времени</td><td>0,8 мс</td><td>модель радиоканала</td></tr>
<tr><td>Погрешность угла колена (RMSE)</td><td>0,63°</td><td>модель, положение сидя</td></tr>
<tr><td>Ошибки DRC</td><td>0</td><td>две платы, KiCad</td></tr></table>""", "end")
    scene([e] * int(4.5 * FPS))

    ff.stdin.close(); ff.wait()
    shutil.rmtree(TMP)
    print("wrote", out, state["n"] / FPS, "s", round(out.stat().st_size / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
