"""Demo video of the project, built from the project's own pages and renders: video/demo.mp4 (1920x1080, about 30 s).
Needs firefox (headless screenshots), kicad-cli for the board render, and the pip packages pillow and imageio-ffmpeg.

    python video/make_video.py            # about 20 minutes: one browser screenshot per frame
"""
import pathlib, subprocess, shutil, sys, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg

ROOT = pathlib.Path(__file__).resolve().parent.parent
W, H, FPS = 1920, 1080, 30
TMP = pathlib.Path(tempfile.mkdtemp(prefix="kneevid"))
PROFILE = TMP / "ffp"; PROFILE.mkdir()
FONT = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf", 30)
FONT2 = ImageFont.truetype("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", 24)
NAVY, TEAL = (15, 42, 58), (15, 125, 111)


def shot(url, name):
    out = TMP / f"{name}.png"
    subprocess.run(["firefox", "--headless", "--no-remote", "--profile", str(PROFILE), f"--window-size={W},{H}", "--screenshot", str(out), url],
                   capture_output=True, timeout=90)
    return Image.open(out).convert("RGB").resize((W, H))


def caption(im, title, note=""):
    d = ImageDraw.Draw(im, "RGBA")
    tw = d.textlength(title, font=FONT) + (d.textlength("   " + note, font=FONT2) if note else 0)
    x0, y0 = (W - tw) / 2 - 28, H - 74
    d.rounded_rectangle([x0, y0, x0 + tw + 56, y0 + 58], 29, fill=NAVY + (240,))
    d.text((x0 + 28, y0 + 7), title, font=FONT, fill=(255, 255, 255))
    if note:
        d.text((x0 + 28 + d.textlength(title, font=FONT), y0 + 14), "   " + note, font=FONT2, fill=(170, 205, 215))
    return im


def card(html, name):
    p = TMP / f"{name}.html"
    p.write_text(f"""<!doctype html><meta charset=utf-8><style>
html,body{{margin:0;height:100%;background:#0f2a3a;color:#fff;font-family:'Noto Sans',sans-serif}}
body{{display:flex;flex-direction:column;justify-content:center;padding:0 180px;box-sizing:border-box}}
h1{{font-size:92px;margin:0 0 18px;letter-spacing:-1px}} h2{{font-size:40px;font-weight:400;margin:0;color:#aacdd7}}
.k{{color:#5fd0bd}} table{{border-collapse:collapse;margin-top:50px;font-size:38px}} td{{padding:14px 44px 14px 0;border-top:1px solid #2b4a5c}}
td:first-child{{font-weight:700;font-size:54px;color:#5fd0bd;white-space:nowrap}} small{{display:block;margin-top:46px;font-size:26px;color:#7f9dab}}
</style>{html}""")
    return shot(p.as_uri(), name)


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

    # 1 title
    t = card("<h1>Монитор реабилитации колена</h1><h2>Два носимых модуля: <span class=k>ЭМГ</span> четырёхглавой мышцы и <span class=k>угол колена</span>."
             " Экран врача на планшете.</h2><small>Проект и симуляция · тестовое задание R&amp;D · Алиаскар Бекишев</small>", "title")
    scene([t] * int(2.6 * FPS), fade=0)

    # 2 clinician screen, the open recording played about 5x faster
    def clinic(n=int(11 * FPS / 2)):               # the page itself updates 15 times a second: every frame is held twice
      for k in range(n):
        tt = 8 + (66 - 8) * k / (n - 1)
        im = shot((ROOT / "sim/clinic_6Asen.html").as_uri() + f"?t={tt:.2f}&snap=1&lang=ru&az={-0.6 + 0.35 * ease(k / (n - 1)):.3f}", "f")
        im = caption(im, "Экран врача", "ЭМГ, угол, счёт повторов · открытая запись, не пациент · ×5")
        for _ in range(2 if k < n - 1 else 2 + int(0.8 * FPS)):
            yield im
        print("clinic", k + 1, n, flush=True)
    scene(clinic())

    # 3 the module: closed, turning, then taken apart
    def module(n=int(8 * FPS)):
      for k in range(n):
        q = k / (n - 1)
        ex = ease(np.clip((q - 0.25) / 0.45, 0, 1))
        im = shot((ROOT / "cad/out/module_viewer.html").as_uri() + f"?snap=1&clean=1&still=1&ex={ex:.3f}&az={0.5 + 1.9 * q:.3f}", "f")
        cw, ch = int(W * 0.76), int(H * 0.76)                         # the page without its panels, centre enlarged
        im = im.crop(((W - cw) // 2, (H - ch) // 2, (W + cw) // 2, (H + ch) // 2)).resize((W, H), Image.LANCZOS)
        yield caption(im, "Модуль датчика", "корпус 58 × 29 × 14,2 мм · плата из KiCad · аккумулятор 140 мА·ч")
        print("module", k + 1, n, flush=True)
    scene(module())

    # 4 the routed board: slow push-in on the KiCad render
    src = Image.open(ROOT / "hw/out/render_top.png").convert("RGB")
    sw, sh = src.size; n = int(4 * FPS); imgs = []
    for k in range(n):
        z = 1.0 + 0.22 * ease(k / (n - 1)); cw, ch = sw / z, sw / z * H / W
        cx, cy = sw / 2, sh / 2
        im = src.crop((int(cx - cw / 2), int(cy - ch / 2), int(cx + cw / 2), int(cy + ch / 2))).resize((W, H), Image.LANCZOS)
        imgs.append(caption(im, "Плата модуля бедра", "42 × 24 мм, 2 слоя · XIAO nRF52840 Sense + ADS1292 · 43 проверки, DRC без ошибок"))
    scene(imgs)

    # 5 numbers
    e = card("""<h1 style="font-size:64px">Что проверено</h1><table>
<tr><td>43 из 43</td><td>повторов найдено детектором на открытых данных, PPV 95,6 %</td></tr>
<tr><td>12 методов</td><td>сравнены на одном разбиении; выбран порог по TKEO</td></tr>
<tr><td>≈ 1 мс</td><td>рассогласование двух модулей после синхронизации (модель радиоканала)</td></tr>
<tr><td>43 проверки</td><td>плат по даташиту и правилам KiCad, без ошибок</td></tr></table>
<small>Всё на открытых записях и в симуляции: платы не изготовлены, прошивки нет.</small>""", "end")
    scene([e] * int(4.5 * FPS))

    ff.stdin.close(); ff.wait()
    shutil.rmtree(TMP)
    print("wrote", out, state["n"] / FPS, "s", round(out.stat().st_size / 1e6, 1), "MB")


if __name__ == "__main__":
    main()
