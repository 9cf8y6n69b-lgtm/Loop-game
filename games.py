"""كل الألعاب (بدون إمبيد)."""
import asyncio
import os
import random

import aiohttp
import discord

import icons
import render
from common import *
from data_ar import WORDS, CAPITALS, FLAGS
from data_bomb import BOMB_QA
from data_quiz import QUIZ
from shopdata import PROPS


def custom(key):
    return [tuple(x) for x in DB.d.get("custom", {}).get(key, []) if x]


def words():
    return WORDS + [x[0] for x in custom("words")]


def capitals():
    return CAPITALS + [x for x in custom("capitals") if len(x) >= 2]


FLAG_DIR = os.path.join(IMG_DIR, "flags")


async def flag_bytes(code):
    path = os.path.join(FLAG_DIR, code + ".png")
    if os.path.exists(path):
        with open(path, "rb") as f:
            return f.read()
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=6)) as s:
            async with s.get(f"https://flagcdn.com/w320/{code.lower()}.png") as r:
                if r.status == 200:
                    return await r.read()
    except Exception:
        pass
    return None


async def png(fn, *a, name="img.png", **kw):
    return discord.File(await asyncio.to_thread(fn, *a, **kw), name)


def button(view, label, cb, style=discord.ButtonStyle.secondary, **kw):
    b = discord.ui.Button(label=label, style=style, **kw)
    b.callback = cb
    view.add_item(b)
    return b


async def wait(ev, timeout):
    try:
        await asyncio.wait_for(ev.wait(), timeout)
        return True
    except asyncio.TimeoutError:
        return False


# ================================================================ الألعاب الفردية
def exact(answers):
    acc = {norm(a) for a in answers}
    return lambda c: norm(c) in acc


async def q_fast():
    w = random.choice(words())
    return w, exact([w]), w, None


async def q_fakk():
    w = random.choice(words())
    a = " ".join(w)
    return w, exact([a]), a, None


async def q_asbk():
    w = random.choice(words())
    return " ".join(w), exact([w]), w, None


async def q_capital():
    q = random.choice(capitals())
    return q[0], exact(q[1:]), q[1], None


async def q_flag():
    for q in random.sample(FLAGS, len(FLAGS)):
        data = await flag_bytes(q[0])
        if data:
            return "", exact(q[1:]), q[1], data
    raise RuntimeError("ما فيه صور أعلام")


def solo(name, slug, title, make):
    async def fn(g, rounds=5):
        scores, t = {}, g.T()
        for n in range(1, rounds + 1):
            content, check, reveal, flag = await make()
            await g.channel.send(file=await png(render.strip, title, content, t, flag))
            m = await first_answer(g, check, t)
            if m:
                scores[m.author.id] = scores.get(m.author.id, 0) + 1
                await m.add_reaction(icons.reaction("check"))
                await say(g, f"{m.author.mention} جاوب صح! ({scores[m.author.id]})")
            else:
                await say(g, f"انتهى الوقت، الإجابة: **{reveal}**")
            await asyncio.sleep(1.5)
        await finish_scores(g, scores, "solo")

    GAMES[name] = dict(fn=fn, slug=slug, title=title, kind="solo", t=15)


solo("اسرع", "fast", "أسرع", q_fast)
solo("فكك", "fakk", "فكك", q_fakk)
solo("اشبك", "asbk", "اشبك", q_asbk)
solo("اعلام", "flags", "أعلام", q_flag)
solo("عواصم", "capitals", "عواصم", q_capital)


# ================================================================ اكس او
LINES = [[(x, y) for x in range(3)] for y in range(3)] + [[(x, y) for y in range(3)] for x in range(3)] + \
        [[(0, 0), (1, 1), (2, 2)], [(2, 0), (1, 1), (0, 2)]]


class BotPlayer:
    """البوت كلاعب في اكس او"""
    mention = "البوت"


BOT = BotPlayer()


def xo_winner(c):
    for ln in LINES:
        t = c.get(ln[0])
        if t is not None and all(c.get(p) == t for p in ln):
            return t
    return None


def xo_score(c, turn, me):
    """نتيجة اللعب المثالي من منظور me: +1 فوز / 0 تعادل / -1 خسارة"""
    w = xo_winner(c)
    if w is not None:
        return 1 if w == me else -1
    if len(c) == 9:
        return 0
    scores = []
    for pos in [(x, y) for x in range(3) for y in range(3) if (x, y) not in c]:
        c[pos] = turn
        scores.append(xo_score(c, 1 - turn, me))
        del c[pos]
    return max(scores) if turn == me else min(scores)


def xo_bot_move(cells, me):
    free = [(x, y) for x in range(3) for y in range(3) if (x, y) not in cells]
    if random.random() < 0.25:  # يغلط أحياناً عشان تقدر تفوز عليه
        return random.choice(free)
    scored = [(xo_score({**cells, pos: me}, 1 - me, me), pos) for pos in free]
    best = max(s for s, _ in scored)
    return random.choice([pos for s, pos in scored if s == best])


class XOMode(discord.ui.View):
    def __init__(self, owner):
        super().__init__(timeout=None)
        self.owner, self.mode, self.ev = owner, None, asyncio.Event()
        for mode, label, style in (("person", "ضد شخص", discord.ButtonStyle.secondary),
                                   ("bot", "ضد البوت", discord.ButtonStyle.primary)):
            b = discord.ui.Button(label=label, style=style)
            b.callback = self.pick(mode)
            self.add_item(b)

    def pick(self, mode):
        async def cb(i):
            if i.user != self.owner:
                return await i.response.send_message("بس اللي شغّل اللعبة يختار", ephemeral=True)
            self.mode = mode
            await i.response.defer()
            self.ev.set()

        return cb


class TTT(discord.ui.View):
    def __init__(self, players):
        super().__init__(timeout=None)
        self.p, self.turn, self.cells, self.result = players, 0, {}, None
        self.moved = asyncio.Event()
        self.btn = {}
        for y in range(3):
            for x in range(3):
                b = discord.ui.Button(label="\u200b", row=y, style=discord.ButtonStyle.secondary)
                b.callback = self.click((x, y))
                self.btn[(x, y)] = b
                self.add_item(b)
        self.bot_turn()

    def place(self, pos):
        t, b = self.turn, self.btn[pos]
        self.cells[pos] = t
        b.label, b.disabled = "XO"[t], True
        b.style = discord.ButtonStyle.primary if t == 0 else discord.ButtonStyle.success
        if xo_winner(self.cells) is not None:
            self.result = t
        elif len(self.cells) == 9:
            self.result = -1
        else:
            self.turn = 1 - t

    def bot_turn(self):
        if self.result is None and self.p[self.turn] is BOT:
            self.place(xo_bot_move(self.cells, self.turn))

    def click(self, pos):
        async def cb(i):
            if self.result is not None or i.user != self.p[self.turn]:
                return await i.response.send_message("مو دورك", ephemeral=True)
            if pos in self.cells:
                return await i.response.defer()
            self.place(pos)
            self.bot_turn()
            await i.response.edit_message(content=self.status(), view=self)
            self.moved.set()

        return cb

    def status(self):
        a, b = self.p
        head = f"{a.mention} (X) ضد {b.mention} (O)\n"
        if self.result is None:
            return head + f"الدور: {self.p[self.turn].mention}"
        return head + ("تعادل!" if self.result == -1 else f"الفائز: {self.p[self.result].mention}")


@game("اكس", "xo", "اكس او", "group", 30)
async def g_xo(g):
    mode = XOMode(g.starter)
    m = await g.channel.send(content=f"{g.starter.mention} اختر: ضد شخص أو ضد البوت", view=mode, file=gfile(g))
    g.views.append((mode, m))
    if not await wait(mode.ev, 30):
        g.no_replay = True
        return await close(m, mode)
    await close(m, mode)
    if mode.mode == "bot":
        pl = [g.starter, BOT]
    else:
        try:
            await m.delete()
        except discord.HTTPException:
            pass
        pl = await lobby(g, 2, 2, 30, prejoin=True)
        if not pl:
            return
    random.shuffle(pl)
    v = TTT(pl)
    m = await say(g, v.status(), view=v)
    while v.result is None:
        v.moved.clear()
        if not await wait(v.moved, g.T()):
            await say(g, f"{v.p[v.turn].mention} ما لعب بالوقت وخسر.")
            v.result = 1 - v.turn
    await close(m, v)
    if v.result >= 0 and v.p[v.result] is not BOT:
        await finish(g, [v.p[v.result]])


# ================================================================ تصويت
@game("تصويت", "vote", "تصويت", "group", 30)
async def g_vote(g):
    names = [n for n, i in GAMES.items() if i["kind"] == "group" and n != "تصويت"]
    votes = {}
    end = int(time.time()) + g.T()

    def content():
        rows = "\n".join(f"{n} : **{sum(v == n for v in votes.values())}**" for n in names)
        return f"**التصويت على اللعبة**\n{rows}\nينتهي <t:{end}:R>"

    v = discord.ui.View(timeout=None)

    def pick(n):
        async def cb(i):
            votes[i.user.id] = n
            await i.response.edit_message(content=content())

        return cb

    for n in names:
        button(v, n, pick(n))
    m = await g.channel.send(content=content(), view=v, file=gfile(g))
    g.views.append((v, m))
    await asyncio.sleep(g.T())
    await close(m, v)
    g.no_replay = True
    if not votes:
        return await say(g, "ما أحد صوّت، انلغى التصويت.")
    cnt = {n: sum(x == n for x in votes.values()) for n in names}
    win = random.choice([n for n in names if cnt[n] == max(cnt.values())])
    await say(g, f"اللعبة الفائزة: **{win}** — تبدأ الحين!")
    g.next = win


# ================================================================ بومب
def _strip_al(s):
    return s[2:] if s.startswith("ال") and len(s) > 3 else s


def accepts(answers):
    acc = {_strip_al(norm(a)) for a in answers}
    return lambda c: _strip_al(norm(c)) in acc


def bomb_question(seen):
    for _ in range(20):
        kind = random.choices(["qa", "math", "capital", "letters"], [6, 2, 1, 2])[0]
        if kind == "qa":
            c = random.choice(list(BOMB_QA) + [("سؤال عام",) + x for x in custom("bomb") if len(x) >= 2])
            out = c[0], c[1], accepts(c[2:]), c[2]
        elif kind == "math":
            a, b, op = random.randint(3, 12), random.randint(3, 12), random.choice("+×")
            r = a + b if op == "+" else a * b
            out = "حساب", f"{a} {op} {b} = ؟", accepts([str(r)]), str(r)
        elif kind == "capital":
            q = random.choice(capitals())
            out = "عواصم", f"ما عاصمة {q[0]}؟", accepts(q[1:]), q[1]
        else:
            ws = [norm(w) for w in words() if len(w) >= 4]
            w = random.choice(ws)
            a, b = w[0], w[-1]

            def chk(c, a=a, b=b):
                n = norm(c)
                return len(n.split()) == 1 and len(n) >= 3 and n[0] == a and n[-1] == b and n not in reserved()

            out = "كلمة تبدأ وتنتهي بـ", f"{a}  ...  {b}", chk, w
        if out[1] not in seen:
            break
    seen.add(out[1])
    return out


@game("بومب", "bomb", "بومب", "group", 15)
async def g_bomb(g):
    alive = await lobby(g, 2, 20, 30)
    if not alive:
        return
    random.shuffle(alive)
    seen, rnd = set(), 1
    holder = random.choice(alive)
    while len(alive) > 1:
        level = min(4, (rnd - 1) // 3)
        secs = render.LEVELS[level][1]
        cap, q, check, reveal = bomb_question(seen)
        await g.channel.send(file=await png(render.round_card, level, rnd, secs))
        await asyncio.sleep(2)
        await g.channel.send(content=f"{holder.mention} القنبلة معك!", file=await png(render.strip, cap, q, secs))
        res = reserved()
        try:
            m = await bot.wait_for("message", timeout=secs, check=lambda m: m.channel == g.channel
                                   and m.author.id == holder.id and norm(m.content) not in res)
        except asyncio.TimeoutError:
            m = None
        others = [p for p in alive if p != holder]
        if m and check(m.content):
            await m.add_reaction(icons.reaction("check"))
            holder = random.choice(others)
        else:
            alive.remove(holder)
            await say(g, f"💥 انفجرت القنبلة في {holder.mention}\nالإجابة: **{reveal}** — المتبقين: {len(alive)}")
            holder = random.choice(alive)
        rnd += 1
        await asyncio.sleep(2)
    await finish(g, [alive[0]])


# ================================================================ هايد
@game("هايد", "hide", "هايد", "group", 15)
async def g_hide(g):
    alive = await lobby(g, 3, 10, 30)
    if not alive:
        return
    spots, done = {}, asyncio.Event()

    def numbers(cb, disabled=()):
        v = discord.ui.View(timeout=None)
        for n in range(1, 10):
            button(v, str(n), cb(n), row=(n - 1) // 3, disabled=n in disabled)
        return v

    def hide_cb(n):
        async def cb(i):
            if i.user not in alive:
                return await i.response.send_message("انت مو باللعبة", ephemeral=True)
            spots[i.user.id] = n
            await i.response.send_message(f"اختبأت في المكان {n}", ephemeral=True)
            if len(spots) == len(alive):
                done.set()

        return cb

    v = numbers(hide_cb)
    m = await say(g, f"على جميع اللاعبين اختيار مكان للاختباء فيه!\nعدد اللاعبين: **{len(alive)}**", view=v)
    await wait(done, g.T())
    await close(m, v)
    for p in alive:
        spots.setdefault(p.id, random.randint(1, 9))

    order = alive[:]
    random.shuffle(order)
    opened, turn = set(), 0
    head = "انتهى الوقت، كل اللاعبين اختاروا أماكنهم.\n"
    while len(alive) > 1 and turn < 100:
        seeker = order[turn % len(order)]
        turn += 1
        if seeker not in alive:
            continue
        choice, ev = [None], asyncio.Event()

        def seek_cb(n, seeker=seeker, choice=choice, ev=ev):
            async def cb(i):
                if i.user != seeker:
                    return await i.response.send_message("مو دورك", ephemeral=True)
                choice[0] = n
                await i.response.defer()
                ev.set()

            return cb

        v = numbers(seek_cb, opened)
        m = await say(g, f"{head}{seeker.mention} اختر زر للبحث عن اللاعبين المختبئين!\nاللاعبين المتبقين: **{len(alive)}**", view=v)
        await wait(ev, g.T())
        await close(m, v)
        n = choice[0]
        if n is None:
            head = f"{seeker.mention} ما اختار بالوقت.\n"
            if DB.settings["afk_kick"]:
                alive.remove(seeker)
                head = f"{seeker.mention} انطرد لعدم التفاعل.\n"
            continue
        found = [p for p in alive if p != seeker and spots[p.id] == n]
        for p in found:
            alive.remove(p)
        if not any(spots[p.id] == n for p in alive):
            opened.add(n)
        if found:
            head = f"{seeker.mention} لقى {'، '.join(p.mention for p in found)} في الزر رقم {n}!\n"
        else:
            head = f"اللاعب {seeker.mention} لم يجد أي لاعبين في الزر رقم {n}.\n"
    await say(g, head.strip())
    if len(alive) == 1:
        await finish(g, alive)
    else:
        await say(g, "انتهت المحاولات بدون فائز.")


# ================================================================ نرد
@game("نرد", "dice", "نرد", "group", 15)
async def g_dice(g):
    pl = await lobby(g, 2, 10, 30)
    if not pl:
        return
    random.shuffle(pl)
    t = [pl[0::2], pl[1::2]]
    pts = {p.id: 0 for p in pl}
    avs = {p.id: await avatar_bytes(p, 128) for p in pl}

    def total(i):
        return sum(pts[p.id] for p in t[i])

    async def board(rnd):
        a, b = ([(p.display_name, avs[p.id], pts[p.id]) for p in team] for team in t)
        await g.channel.send(file=await png(render.board, a, b, rnd))

    rnd = 1
    while rnd <= 3 or (total(0) == total(1) and rnd <= 6):
        await board(rnd)
        for k in range(len(t[0])):
            for side in (0, 1):
                if k >= len(t[side]):
                    continue
                p = t[side][k]
                roll = random.randint(1, 6)

                def content(r, p=p):
                    return f"{p.mention} لقد حصلت على `{r}` نقاط\nمجموع نقاطك الحالي: `{pts[p.id] + r}`"

                choice, ev = [None], asyncio.Event()
                v = discord.ui.View(timeout=None)

                def act(what, p=p, choice=choice, ev=ev):
                    async def cb(i):
                        if i.user != p:
                            return await i.response.send_message("مو دورك", ephemeral=True)
                        choice[0] = what
                        await i.response.defer()
                        ev.set()

                    return cb

                button(v, "العب مرة أخرى", act("again"), discord.ButtonStyle.primary)
                button(v, "تخطي", act("skip"))
                m = await say(g, content(roll), view=v, file=await png(render.die_buf, roll, side == 1, name="die.png"))
                await wait(ev, g.T())
                await close(m, v)
                if choice[0] == "again":  # الرمية الثانية تلغي الأولى
                    roll = random.randint(1, 6)
                    await say(g, content(roll), file=await png(render.die_buf, roll, side == 1, name="die.png"))
                pts[p.id] += roll
                await asyncio.sleep(1)
        rnd += 1
    await board(rnd - 1)
    if total(0) == total(1):
        return await say(g, "انتهت بالتعادل!")
    side = 0 if total(0) > total(1) else 1
    title = "فاز الفريق الأول" if side == 0 else "فاز الفريق الثاني"
    reward(g, t[side], "group")
    await g.channel.send(file=await png(render.teams, title, [avs[p.id] for p in t[side]], icon="dice"))


# ================================================================ تحدي
def quiz_item(kind, seen):
    """يرجع (القسم، السؤال، الصح، [الغلط]، كود العلم، عدد النجوم)"""
    if kind == "flag":
        c = random.sample(FLAGS, 4)
        return "أعلام", "علم أي دولة هذا؟", c[0][1], [x[1] for x in c[1:]], c[0][0], 0
    if kind == "capital":
        c = random.sample(CAPITALS, 4)
        return "عواصم", f"ما عاصمة {c[0][0]}؟", c[0][1], [x[1] for x in c[1:]], None, 0
    if kind == "math":
        op = random.choice("+-×")
        a, b = (random.randint(3, 12), random.randint(3, 12)) if op == "×" else (random.randint(30, 99), random.randint(5, 29))
        r = a + b if op == "+" else a - b if op == "-" else a * b
        wrong = random.sample([r + d for d in (-10, -2, -1, 1, 2, 10)], 3)
        return "أسرع حساب", f"{a} {op} {b} = ?", str(r), [str(x) for x in wrong], None, 0
    if kind == "stars":
        n = random.randint(8, 18)
        return "كم العدد؟", "كم عدد النجوم؟", str(n), [str(n + d) for d in random.sample([-3, -2, -1, 1, 2, 3], 3)], None, n
    pool = [q for q in QUIZ if q[0] not in seen] or QUIZ
    q = random.choice(pool)
    seen.add(q[0])
    return "معرفة", q[0], q[1], list(q[2:]), None, 0


@game("تحدي", "tahadi", "تحدي", "group", 15)
async def g_tahadi(g, total=20):
    pl = await lobby(g, 2, 20, 30)
    if not pl:
        return
    ids = {p.id for p in pl}
    scores, seen = {}, set()
    kinds = (["know", "flag", "math", "stars", "know", "capital", "know", "math", "flag", "know"] * 2)[:total]
    random.shuffle(kinds)
    for n, kind in enumerate(kinds, 1):
        cat, q, right, wrong, code, stars = quiz_item(kind, seen)
        flag = await flag_bytes(code) if code else None
        if code and not flag:
            cat, q, right, wrong, code, stars = quiz_item("know", seen)
        double = n % 5 == 0
        options = [right] + wrong
        random.shuffle(options)
        v = discord.ui.View(timeout=None)
        tried, won, ev = set(), [None], asyncio.Event()

        def answer(opt, right=right, tried=tried, won=won, ev=ev):
            async def cb(i):
                if i.user.id not in ids:
                    return await i.response.send_message("انت مو من اللاعبين", ephemeral=True)
                if won[0] or ev.is_set():
                    return await i.response.send_message("انتهى السؤال", ephemeral=True)
                if i.user.id in tried:
                    return await i.response.send_message("عندك محاولة وحدة", ephemeral=True)
                tried.add(i.user.id)
                if opt == right:
                    won[0] = i.user
                    ev.set()
                    return await i.response.send_message("إجابة صحيحة ✅", ephemeral=True)
                await i.response.send_message("إجابة خاطئة ❌", ephemeral=True)
                if len(tried) >= len(ids):
                    ev.set()

            return cb

        buttons = [button(v, o[:80], answer(o)) for o in options]
        m = await g.channel.send(file=await png(render.question, cat, q, n, total, double, flag, stars), view=v)
        g.views.append((v, m))
        await wait(ev, g.T())
        ev.set()
        buttons[options.index(right)].style = discord.ButtonStyle.success
        await close(m, v)
        if won[0]:
            uid = won[0].id
            scores[uid] = scores.get(uid, 0) + (2 if double else 1)
            await say(g, f"قام {won[0].mention} بالإجابة بشكل صحيح! (إجمالي النقاط: {scores[uid]})\nالإجابة: {right}")
        else:
            await say(g, f"لم يجب أحد إجابة صحيحة!\nالإجابة: {right}")
        await asyncio.sleep(3)
    await finish_scores(g, scores, "group")


# ================================================================ مافيا
AR = {"mafia": "مافيا", "doctor": "طبيب", "cop": "محقق", "citizen": "مواطن"}


@game("مافيا", "mafia", "مافيا", "group", 45)
async def g_mafia(g):
    pl = await lobby(g, 4, 20, 60)
    if not pl:
        return
    random.shuffle(pl)
    n = len(pl)
    nm = min(5, max(1, n // 4))
    role = {p.id: "mafia" if i < nm else "doctor" if i == nm else "cop" if i == nm + 1 else "citizen" for i, p in enumerate(pl)}
    alive = {p.id: p for p in pl}
    miss = {p.id: 0 for p in pl}
    doc_self = [False]

    async def reveal(i):
        r = role.get(i.user.id)
        if not r:
            return await i.response.send_message("انت مو باللعبة", ephemeral=True)
        mates = "، ".join(p.display_name for p in pl if role[p.id] == "mafia" and p.id != i.user.id)
        extra = f"\nزملاؤك: {mates or 'ما عندك'}" if r == "mafia" else ""
        await i.response.send_message(f"دورك: **{AR[r]}**{extra}", ephemeral=True)

    rv = discord.ui.View(timeout=None)
    button(rv, "اعرف دورك", reveal, discord.ButtonStyle.primary)
    rm = await say(g, "", view=rv, file=await png(render.roles, n - nm - 2, 1, 1, nm, name="roles.png"))
    await asyncio.sleep(20)
    await close(rm, rv)

    def winner_side():
        m = sum(role[u] == "mafia" for u in alive)
        if m == 0:
            return "citizens"
        return "mafia" if m >= len(alive) - m else None

    def kick_afk(ids):
        out = []
        for u in ids:
            if u in alive:
                miss[u] += 1
                if DB.settings["afk_kick"] and miss[u] >= 2:
                    out.append(f"انطرد {alive.pop(u).mention} لعدم التفاعل")
        return out

    night = 1
    while True:
        acts = {"mafia": {}, "doctor": None, "cop": None}
        ev = asyncio.Event()

        def check_done():
            ok = all(u in acts["mafia"] for u in alive if role[u] == "mafia")
            ok = ok and all(acts[r] is not None for r in ("doctor", "cop") if any(role[u] == r for u in alive))
            if ok:
                ev.set()

        def night_cb(r, acts=acts, ev=ev):
            async def cb(i):
                uid = i.user.id
                if ev.is_set() or uid not in alive or role[uid] != r:
                    return await i.response.send_message("هذا مو دورك", ephemeral=True)
                opts = [p for p in alive.values() if not (r == "mafia" and role[p.id] == "mafia")]
                if r == "doctor" and doc_self[0]:
                    opts = [p for p in opts if p.id != uid]

                async def pick(ii, t):
                    if ev.is_set() or t not in alive:
                        return await ii.response.edit_message(content="انتهى الوقت", view=None)
                    if r == "mafia":
                        acts["mafia"][uid] = t
                    else:
                        acts[r] = t
                    if r == "doctor" and t == uid:
                        doc_self[0] = True
                    miss[uid] = 0
                    msg = "تم ✅"
                    if r == "cop":
                        msg = f"{alive[t].display_name}: " + ("مافيا!" if role[t] == "mafia" else "مو مافيا")
                    await ii.response.edit_message(content=msg, view=None)
                    check_done()

                await ephemeral_pick(i, opts, "اختر:", pick)

            return cb

        nv = discord.ui.View(timeout=None)
        for r, label in (("mafia", "🔪 مافيا"), ("doctor", "💊 طبيب"), ("cop", "🕵️ محقق")):
            button(nv, label, night_cb(r))
        nmsg = await say(g, f"🌙 الليل {night} — الأحياء: {len(alive)}\nالمافيا والطبيب والمحقق: اضغطوا زر دوركم ({g.T()} ثانية)", view=nv)
        await wait(ev, g.T())
        ev.set()
        await close(nmsg, nv)
        afk = kick_afk([u for u in list(alive) if (role[u] == "mafia" and u not in acts["mafia"])
                        or (role[u] in ("doctor", "cop") and acts[role[u]] is None)])

        votes = list(acts["mafia"].values())
        victim = max(set(votes), key=lambda x: (votes.count(x), random.random())) if votes else None
        if victim is not None and victim == acts["doctor"]:
            news = "الطبيب أنقذ ضحية المافيا! ما مات أحد."
        elif victim in alive:
            news = f"المافيا قتلوا {alive.pop(victim).mention} (كان {AR[role[victim]]})"
        else:
            news = "الليل مرّ بهدوء."
        news = "\n".join([news] + afk)
        if winner_side():
            await say(g, news)
            break

        disc = int(DB.settings["discussion"])
        await say(g, f"☀️ النهار {night}\n{news}\nوقت النقاش: **{disc}** ثانية")
        await asyncio.sleep(disc)
        ballot, ev2 = {}, asyncio.Event()

        async def vote(i, ballot=ballot, ev2=ev2):
            if ev2.is_set() or i.user.id not in alive:
                return await i.response.send_message("ما تقدر تصوّت", ephemeral=True)

            async def pick(ii, t, uid=i.user.id):
                if not ev2.is_set():
                    ballot[uid] = t
                    miss[uid] = 0
                await ii.response.edit_message(content="تم تسجيل صوتك", view=None)
                if len(ballot) >= len(alive):
                    ev2.set()

            await ephemeral_pick(i, list(alive.values()), "صوّت لطرد مشتبه:", pick)

        vv = discord.ui.View(timeout=None)
        button(vv, "صوّت", vote, discord.ButtonStyle.primary)
        vm = await say(g, f"🗳️ التصويت ({g.T()} ثانية)", view=vv)
        await wait(ev2, g.T())
        ev2.set()
        await close(vm, vv)
        afk = kick_afk([u for u in list(alive) if u not in ballot])
        tally = {}
        for t in ballot.values():
            tally[t] = tally.get(t, 0) + 1
        out = "ما أحد انطرد (تعادل أو ما فيه أصوات)."
        tops = [t for t, c in tally.items() if c == max(tally.values())]
        if len(tops) == 1 and tops[0] in alive:
            out = f"انطرد {alive.pop(tops[0]).mention} وكان {AR[role[tops[0]]]}"
        await say(g, "\n".join([out] + afk))
        if winner_side():
            break
        night += 1
        await asyncio.sleep(3)

    side = winner_side()
    won = [p for p in pl if (role[p.id] == "mafia") == (side == "mafia")]
    lost = [p for p in pl if p not in won]
    titles = ("فاز فريق المافيا", "خسر فريق المواطنين") if side == "mafia" else ("فاز فريق المواطنين", "خسر فريق المافيا")
    reward(g, won, "group")
    file = await png(render.teams, titles[0], [await avatar_bytes(p) for p in won], titles[1],
                     [await avatar_bytes(p) for p in lost])
    await say(g, "\n".join(f"{p.mention}: {AR[role[p.id]]}" for p in pl), file=file)


# ================================================================ روليت
TARGETED = {"swap", "block", "attack", "link", "snipe"}


@game("روليت", "roulette", "روليت", "group", 15)
async def g_roulette(g):
    pl = await lobby(g, 3, 20, 60)
    if not pl:
        return
    alive = {p.id: p for p in pl}
    dead = {}
    nums = {p.id: k + 1 for k, p in enumerate(random.sample(pl, len(pl)))}
    prof = {p.id: DB.user(g.gid, p.id) for p in pl}
    ups = {u: set(prof[u]["ups"]) for u in alive}
    used = {u: set() for u in alive}
    shield = {u for u in alive if "shield" in ups[u]}
    hidden, blocked, pending, links, hack = set(), {}, {}, {}, [None]
    turn = {"chooser": None, "done": None}

    def kill(uid, pierce=False, by=None):
        if uid not in alive:
            return None
        if uid in shield and not pierce:
            shield.discard(uid)
            return f"🛡️ درع {alive[uid].mention} صدّ الإقصاء!"
        m = alive.pop(uid)
        dead[uid] = m
        if by in prof:
            prof[by]["rout"] += 1
        out = f"💥 طلع {m.mention}"
        other = links.pop(uid, None)
        if other in alive:
            dead[other] = alive.pop(other)
            out += f" وسحب معه {dead[other].mention}"
        return out

    def run_prop(uid, k, t):
        used[uid].add(k)
        me = alive[uid].mention
        if k == "bomb":
            pool = [x for x in alive if x != uid]
            res = [kill(v, by=uid) for v in random.sample(pool, min(3 if "bomb_up" in ups[uid] else 2, len(pool)))]
            return f"💣 {me} فجّر قنبلة!\n" + "\n".join(x for x in res if x)
        if k == "revive":
            back = random.sample(list(dead), min(2 if "revive_up" in ups[uid] else 1, len(dead)))
            if not back:
                used[uid].discard(k)
                return "ما فيه أحد مطرود يرجع!"
            for x in back:
                alive[x] = dead.pop(x)
            return f"❤️ {me} أنعش " + "، ".join(alive[x].mention for x in back)
        if k == "swap":
            nums[uid], nums[t] = nums[t], nums[uid]
            return f"🔁 {me} بدّل رقمه مع {alive[t].mention}"
        if k == "block":
            pending[t] = 2 if "block_up" in ups[uid] else 1
            return f"🔒 {me} منع {alive[t].mention} من خصائصه!"
        if k == "hide":
            hidden.add(uid)
            return f"🙈 {me} اختفى بهالجولة"
        if k == "link":
            links[uid] = t
            return f"🔗 {me} ربط مصيره بـ {alive[t].mention}"
        if k == "hack":
            hack[0] = uid
            return f"💻 {me} هكّر العجلة!"
        head = "⚔️ {} هجم!" if k == "attack" else "🎯 {} قنص!"
        return head.format(me) + "\n" + (kill(t, pierce=True, by=uid) or "")

    async def announce(txt):
        await say(g, txt)
        if turn["chooser"] not in alive:
            turn["done"].set()

    async def apply_prop(ii, k):
        uid = ii.user.id
        if uid not in alive or k in used[uid] or uid in blocked:
            return await ii.response.edit_message(content="غير متاح", view=None)
        if k == "reveal":
            used[uid].add(k)
            names = lambda s: "، ".join(alive[x].display_name for x in s if x in alive) or "ما فيه"
            lnk = "، ".join(f"{alive[a].display_name}→{alive[b].display_name}" for a, b in links.items() if a in alive and b in alive) or "ما فيه"
            return await ii.response.edit_message(content=f"المخفيين: {names(hidden)}\nالدروع: {names(shield)}\nالروابط: {lnk}", view=None)
        if k in TARGETED:
            opts = [alive[x] for x in alive if x != uid and (k == "snipe" or x not in hidden)]
            if not opts:
                return await ii.response.edit_message(content="ما فيه أهداف", view=None)

            async def picked(i3, t):
                if uid not in alive or t not in alive or k in used[uid]:
                    return await i3.response.edit_message(content="غير متاح", view=None)
                txt = run_prop(uid, k, t)
                await i3.response.edit_message(content="تم ✅", view=None)
                await announce(txt)

            return await ephemeral_pick(ii, opts, f"اختر الهدف لـ {PROPS[k][0]}", picked)
        txt = run_prop(uid, k, None)
        await ii.response.edit_message(content="تم ✅", view=None)
        await announce(txt)

    async def open_props(i):
        uid = i.user.id
        if uid not in alive:
            return await i.response.send_message("انت طالع من اللعبة", ephemeral=True)
        if uid in blocked:
            return await i.response.send_message("خصائصك ممنوعة بهالجولة", ephemeral=True)
        avail = [k for k in prof[uid]["props"] if k in PROPS and k not in used[uid]]
        if not avail:
            return await i.response.send_message(f"ما عندك خصائص متاحة (اشتر من `{prefix(i.guild.id)}متجر`)", ephemeral=True)
        sv = discord.ui.View(timeout=90)
        sel = discord.ui.Select(placeholder="اختر خاصية", options=[
            discord.SelectOption(label=PROPS[k][0], value=k, emoji=PROPS[k][2], description=PROPS[k][3][:90]) for k in avail])

        async def chosen(ii):
            await apply_prop(ii, sel.values[0])

        sel.callback = chosen
        sv.add_item(sel)
        await i.response.send_message("خصائصك:", view=sv, ephemeral=True)

    rnd = 0
    while len(alive) > 1 and rnd < 60:
        rnd += 1
        if hack[0] in alive:
            chooser, hack[0] = hack[0], None
        else:
            chooser = random.choice([u for u in alive if u not in hidden] or list(alive))
        cm = alive[chooser]
        order = sorted(alive, key=nums.get)
        gif, secs = await asyncio.to_thread(render.wheel_gif, [alive[u].display_name for u in order],
                                            order.index(chooser), await avatar_bytes(cm))
        await say(g, f"**{nums[chooser]} -** {cm.mention}", file=discord.File(gif, "wheel.gif"))
        await asyncio.sleep(secs + .5)

        choice, done = [None], asyncio.Event()
        turn.update(chooser=chooser, done=done)
        view = discord.ui.View(timeout=None)

        def target(t, chooser=chooser, choice=choice, done=done):
            async def cb(i):
                if i.user.id != chooser or done.is_set():
                    return await i.response.send_message("مو دورك", ephemeral=True)
                choice[0] = t
                await i.response.defer()
                done.set()

            return cb

        targets = [u for u in order if u != chooser and u not in hidden] or [u for u in order if u != chooser]
        for u in targets:
            button(view, f"{nums[u]} {alive[u].display_name}"[:80], target(u))
        button(view, "خصائصي", open_props, discord.ButtonStyle.primary)
        pm = await say(g, f"{cm.mention}, لديك **{g.T()} ثانية** لاختيار شخص لطرده.", view=view)
        await wait(done, g.T())
        done.set()
        await close(pm, view)

        if chooser not in alive:
            txt = f"{cm.mention} انطرد قبل ما يختار!"
        elif len(alive) < 2:  # الباقين طلعوا بالخصائص أثناء الجولة
            break
        elif choice[0] is None:
            if DB.settings["afk_kick"]:
                txt = f"{kill(chooser)} (ما تفاعل)"
            else:
                txt = kill(random.choice([u for u in alive if u != chooser]), by=chooser)
        else:
            txt = kill(choice[0], by=chooser) or "الهدف طلع قبل كذا."
        await say(g, txt)
        hidden.clear()
        for u in list(blocked):
            blocked[u] -= 1
            if blocked[u] <= 0:
                del blocked[u]
        blocked.update(pending)
        pending.clear()
        await asyncio.sleep(2)

    DB.save()
    if len(alive) == 1:
        w = next(iter(alive.values()))
        prof[w.id]["rwin"] += 1
        await finish(g, [w], coins=10)
    else:
        await say(g, "انتهت اللعبة بدون فائز.")
