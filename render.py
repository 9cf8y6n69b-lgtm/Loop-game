"""رسم كل صور اللعب (ثيم أسود/فضي — Loop). يحتاج Pillow فقط."""
import io
import math
import os
import random

from PIL import Image, ImageDraw, ImageFilter, ImageFont, features

DIR = os.path.dirname(os.path.abspath(__file__))
ASSETS = os.path.join(DIR, "assets")
FONT = os.path.join(DIR, "fonts", "DejaVuSans-Bold.ttf")
WHITE, SILVER, BLACK, GREY = (255, 255, 255), (205, 205, 205), (8, 8, 8), (120, 120, 120)

try:
    import arabic_reshaper
    from bidi.algorithm import get_display
except ImportError:  # pragma: no cover
    arabic_reshaper = None


def ar(t):
    """لو Pillow فيه raqm ما نحتاج نشكّل النص"""
    if features.check("raqm") or arabic_reshaper is None:
        return str(t)
    return get_display(arabic_reshaper.reshape(str(t)))


def font(size):
    return ImageFont.truetype(FONT, size)


def asset(name):
    return Image.open(os.path.join(ASSETS, name + ".png")).convert("RGBA")


def buf(img, width=None):
    if width and img.width > width:
        img = img.resize((width, img.height * width // img.width), Image.LANCZOS)
    b = io.BytesIO()
    img.save(b, "PNG")
    b.seek(0)
    return b


def text(d, xy, t, size, max_w=None, fill=WHITE, anchor="mm", shadow=True):
    f = font(size)
    s = ar(t)
    while max_w and size > 12 and d.textlength(s, font=f) > max_w:
        size -= 2
        f = font(size)
    if shadow:
        d.text((xy[0] + 3, xy[1] + 3), s, font=f, fill=(0, 0, 0), anchor=anchor)
    d.text(xy, s, font=f, fill=fill, anchor=anchor)


def lines(d, t, size, max_w):
    out = [""]
    for w in str(t).split():
        c = (out[-1] + " " + w).strip()
        if d.textlength(ar(c), font=font(size)) <= max_w or not out[-1]:
            out[-1] = c
        else:
            out.append(w)
    return out


def circle(img, avatar, cx, cy, size, ring=True):
    try:
        av = Image.open(io.BytesIO(avatar)).convert("RGBA").resize((size, size), Image.LANCZOS)
    except Exception:
        av = Image.new("RGBA", (size, size), GREY + (255,))
    m = Image.new("L", (size * 4, size * 4), 0)
    ImageDraw.Draw(m).ellipse((0, 0, size * 4 - 1, size * 4 - 1), fill=255)
    x, y = int(cx - size / 2), int(cy - size / 2)
    img.paste(av, (x, y), m.resize((size, size), Image.LANCZOS))
    if ring:
        ImageDraw.Draw(img).ellipse((x, y, x + size, y + size), outline=SILVER, width=max(2, size // 60))


# ---------------------------------------------------------------- شريط السؤال
def strip(title, content, seconds, flag=None):
    img = asset("strip")
    d = ImageDraw.Draw(img)
    text(d, (661, 100), title, 82, 700)
    if flag:
        fl = Image.open(io.BytesIO(flag)).convert("RGBA")
        s = min(300 / fl.width, 150 / fl.height)
        fl = fl.resize((int(fl.width * s), int(fl.height * s)), Image.LANCZOS)
        x, y = 661 - fl.width // 2, 238 - fl.height // 2
        d.rounded_rectangle((x - 8, y - 8, x + fl.width + 8, y + fl.height + 8), 10, fill=SILVER)
        img.alpha_composite(fl, (x, y))
    else:
        size = 62
        while size > 26 and len(lines(d, content, size, 880)) > (1 if size > 40 else 2):
            size -= 2
        ls = lines(d, content, size, 880)
        for i, ln in enumerate(ls):
            text(d, (655, 236 + (i - (len(ls) - 1) / 2) * size * 1.2), ln, size, 880)
    text(d, (282, 328), f"{seconds}ث", 26, shadow=False)
    return buf(img, 1000)


# ---------------------------------------------------------------- كرت صعوبة البومب
LEVELS = [("سهل", 15), ("متوسط", 12), ("صعب", 10), ("صعب جداً", 8), ("مستحيل", 7)]


def round_card(level, rnd, seconds):
    img = asset("round")
    d = ImageDraw.Draw(img)
    text(d, (925, 95), "مستوى الصعوبة", 52, fill=SILVER)
    text(d, (925, 215), LEVELS[level][0], 140, 500)
    text(d, (690, 418), str(seconds), 56)
    text(d, (995, 418), str(rnd), 56)
    for i in range(5):
        cx, cy = 396 - i * 72, 452
        pts = []
        for k in range(10):
            r = 26 if k % 2 == 0 else 11
            a = math.radians(-90 + k * 36)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        d.polygon(pts, fill=WHITE if i <= level else BLACK)
    return buf(img, 900)


# ---------------------------------------------------------------- الفائز
def winner(avatar, name):
    img = asset("winner")
    circle(img, avatar, 929, 360, 506)
    d = ImageDraw.Draw(img)
    text(d, (927, 724), name, 90, 740)
    return buf(img, 1000)


def teams(title, winners, lose_title=None, losers=(), icon="mafia"):
    """winners/losers: قائمة أفاتارات. خلفية شفافة"""
    W, per = 1400, 6

    def rows(n):
        return max(1, (n + per - 1) // per)

    h = 390 + rows(len(winners)) * 200 + (150 + rows(len(losers)) * 160 if lose_title else 0) + 170
    img = Image.new("RGBA", (W, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if icon == "mafia":
        ic = asset("mafia_icon")
        ic = ic.resize((ic.width * 140 // ic.height, 140), Image.LANCZOS)
        img.alpha_composite(ic, ((W - ic.width) // 2, 20))
    elif icon == "dice":
        img.alpha_composite(die(5).resize((140, 140)), (W // 2 - 70, 20))

    def outlined(y, t, size):
        d.text((W // 2, y), ar(t), font=font(size), fill=WHITE, anchor="mm", stroke_width=5, stroke_fill=BLACK)

    def grid(avs, y, size):
        for i, av in enumerate(avs):
            r, c = divmod(i, per)
            n = min(per, len(avs) - r * per)
            circle(img, av, W / 2 + (c - (n - 1) / 2) * (size + 40), y + r * (size + 24) + size / 2, size)
        return y + rows(len(avs)) * (size + 24)

    outlined(260, title, 100)
    y = grid(winners, 370, 176)
    if lose_title:
        outlined(y + 70, lose_title, 66)
        y = grid(losers, y + 140, 136)
    lg = asset("logo")
    lg = lg.resize((230, lg.height * 230 // lg.width), Image.LANCZOS)
    img.alpha_composite(lg, ((W - 230) // 2, int(y) + 20))
    return buf(img, 1000)


# ---------------------------------------------------------------- نقاطي
def stats(avatar, name, rank, solo, group, total, coins):
    img = asset("stats")
    circle(img, avatar, 602, 184, 234, ring=False)
    d = ImageDraw.Draw(img)
    text(d, (238, 140), name, 52, 380)
    d.rounded_rectangle((136, 203, 336, 269), 20, fill=(235, 235, 235))
    text(d, (236, 236), f"المركز {rank}", 36, 185, fill=BLACK, shadow=False)
    for (x, y), v, c in (((209, 458), solo, WHITE), ((576, 458), group, WHITE), ((209, 702), coins, WHITE), ((576, 702), total, BLACK)):
        text(d, (x, y), str(v), 84, 300, fill=c, shadow=False)
    return buf(img)


# ---------------------------------------------------------------- كروت أدوار المافيا
def roles(citizen, doctor, cop, mafia):
    img = asset("roles")
    d = ImageDraw.Draw(img)
    for x, n in zip((250, 584, 919, 1254), (citizen, doctor, cop, mafia)):
        text(d, (x, 41), str(n), 48, fill=BLACK, shadow=False)
    return buf(img, 1000)


# ---------------------------------------------------------------- نرد
PIPS = {1: [(1, 1)], 2: [(2, 0), (0, 2)], 3: [(0, 0), (1, 1), (2, 2)], 4: [(0, 0), (2, 0), (0, 2), (2, 2)],
        5: [(0, 0), (2, 0), (1, 1), (0, 2), (2, 2)], 6: [(0, 0), (2, 0), (0, 1), (2, 1), (0, 2), (2, 2)]}


def die(n, dark=False):
    img = Image.new("RGBA", (312, 320), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    face, edge, pip = ((45, 45, 45), (10, 10, 10), WHITE) if dark else ((245, 245, 245), (110, 110, 110), (20, 20, 20))
    d.rounded_rectangle((8, 30, 304, 316), 80, fill=edge)
    d.rounded_rectangle((8, 8, 304, 290), 80, fill=face)
    for x, y in PIPS[n]:
        cx, cy = 80 + x * 76, 73 + y * 76
        d.ellipse((cx - 29, cy - 29, cx + 29, cy + 29), fill=pip)
    return img


def die_buf(n, dark=False):
    return buf(die(n, dark), 200)


def board(team1, team2, rnd, total_rounds=3):
    """team: [(name, avatar, points)] بحد أقصى 5"""
    img = asset("board")
    d = ImageDraw.Draw(img)
    for x, team in ((191, team1), (837, team2)):
        text(d, (x, 158), str(sum(p[2] for p in team)), 84)
    for team, x0, right in ((team1, 51, False), (team2, 711, True)):
        for i, (name, av, pts) in enumerate(team[:5]):
            cy = (309, 373, 438, 504, 568)[i]
            ax = x0 + (45 if right else 217)
            circle(img, av, ax, cy, 42, ring=False)
            if right:
                text(d, (x0 + 245, cy), name, 24, 150, anchor="rm")
                text(d, (x0 + 80, cy), str(pts), 28, anchor="lm")
            else:
                text(d, (x0 + 180, cy), name, 24, 130, anchor="rm")
                text(d, (x0 + 18, cy), str(pts), 28, anchor="lm")
    text(d, (512, 404), f"{rnd} / {total_rounds}" if rnd <= total_rounds else "إضافية", 50)
    return buf(img)


# ---------------------------------------------------------------- عجلة الروليت
def _wheel_face(names, size):
    S = size * 2
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    n, c = len(names), S // 2
    step = 360 / n
    box = (20, 20, S - 20, S - 20)
    for i, name in enumerate(names):
        light = (225, 225, 225) if i % 2 == 0 else (185, 185, 185)
        d.pieslice(box, i * step, (i + 1) * step, fill=light, outline=(25, 25, 25), width=8)
    for i, name in enumerate(names):
        mid = (i + .5) * step
        lab = Image.new("RGBA", (int(c * .55), 70), (0, 0, 0, 0))
        text(ImageDraw.Draw(lab), (lab.width // 2, 35), name, 36 if n <= 12 else 28, lab.width - 8,
             fill=(20, 20, 20), shadow=False)
        rot = lab.rotate(-mid, expand=True, resample=Image.BICUBIC)
        x = c + math.cos(math.radians(mid)) * c * .63
        y = c + math.sin(math.radians(mid)) * c * .63
        img.alpha_composite(rot, (int(x - rot.width / 2), int(y - rot.height / 2)))
    d.ellipse(box, outline=(20, 20, 20), width=26)
    return img


def wheel_gif(names, index, avatar, size=400, frames=52):
    """تدور وتوقف وسهم اليمين على names[index]، وصورة صاحب الدور بالنص. ترجع (gif, مدة الثواني)"""
    face = _wheel_face(names, size)
    step = 360 / len(names)
    final = (index + .5) * step + random.uniform(-.3, .3) * step  # زاوية القطاع المطلوب
    start = final - 360 * 3
    face = face.resize((size, size), Image.LANCZOS)  # مرة وحدة عشان التوليد أسرع
    out, durations = [], []
    for k in range(frames):
        t = k / (frames - 1)
        ang = start + (final - start) * (1 - (1 - t) ** 2.5)
        fr = face.rotate(ang, resample=Image.BICUBIC)
        d = ImageDraw.Draw(fr)
        c = size // 2
        circle(fr, avatar, c, c, int(size * .28), ring=False)
        r = size * .14
        d.ellipse((c - r, c - r, c + r, c + r), outline=(20, 20, 20), width=8)
        d.polygon([(size - 34, c), (size - 2, c - 22), (size - 2, c + 22)], fill=WHITE, outline=BLACK)
        # GIF فيه شفافية لون واحد فقط
        alpha = fr.getchannel("A")
        p = fr.convert("RGB").convert("P", palette=Image.ADAPTIVE, colors=255)
        p.paste(255, mask=alpha.point(lambda a: 255 if a < 128 else 0))
        out.append(p)
        durations.append(60 if k < frames - 1 else 60000)
    b = io.BytesIO()
    out[0].save(b, "GIF", save_all=True, append_images=out[1:], duration=durations, transparency=255, disposal=2)
    b.seek(0)
    return b, (frames - 1) * .06


# ---------------------------------------------------------------- سؤال تحدي
def question(category, q, n, total=20, double=False, flag=None, stars=0):
    W, H = 1200, 760
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    for y in range(H):
        v = int(135 - 100 * y / H)
        d.line((0, y, W, y), fill=(v, v, v, 255))
    m = Image.new("L", (W, H), 0)
    ImageDraw.Draw(m).rounded_rectangle((0, 0, W - 1, H - 1), 55, fill=255)
    img.putalpha(m)
    d.rounded_rectangle((1, 1, W - 2, H - 2), 55, outline=SILVER, width=4)
    text(d, (W - 55, 76), category, 62, anchor="rm")
    d.rounded_rectangle((45, 45, 500, 108), 18, fill=BLACK)
    text(d, (272, 76), f"السؤال {n} من {total}" + (" - بنقطتين" if double else ""), 30, 430)
    d.rounded_rectangle((45, 140, W - 45, 600), 30, fill=BLACK, outline=SILVER, width=4)
    size = 60
    while size > 36 and len(lines(d, q, size, W - 200)) > 3:
        size -= 4
    ls = lines(d, q, size, W - 200)
    cy = 220 if (flag or stars) else 370
    for i, ln in enumerate(ls):
        text(d, (W / 2, cy + (i - (len(ls) - 1) / 2) * size * 1.45), ln, size)
    if flag:
        fl = Image.open(io.BytesIO(flag)).convert("RGBA")
        s = min(420 / fl.width, 270 / fl.height)
        fl = fl.resize((int(fl.width * s), int(fl.height * s)), Image.LANCZOS)
        img.alpha_composite(fl, ((W - fl.width) // 2, 430 - fl.height // 2))
    if stars:
        cells = random.sample([(x, y) for x in range(12) for y in range(4)], stars + 6)
        for i, (gx, gy) in enumerate(cells):
            cx, cy2 = 130 + gx * 85 + random.randint(-15, 15), 310 + gy * 75 + random.randint(-10, 10)
            if i < stars:
                pts = [(cx + (28 if k % 2 == 0 else 12) * math.cos(math.radians(-90 + k * 36)),
                        cy2 + (28 if k % 2 == 0 else 12) * math.sin(math.radians(-90 + k * 36))) for k in range(10)]
                d.polygon(pts, fill=WHITE)
            else:
                d.ellipse((cx - 20, cy2 - 20, cx + 20, cy2 + 20), fill=GREY)
    seg = (W - 110) / total
    for i in range(total):
        x1 = W - 55 - i * seg
        d.rounded_rectangle((x1 - seg + 10, 626, x1, 642), 8, fill=WHITE if i < n else BLACK)
    lg = asset("logo")
    lg = lg.resize((160, lg.height * 160 // lg.width), Image.LANCZOS)
    img.alpha_composite(lg, ((W - 160) // 2, 660))
    return buf(img, 1000)
