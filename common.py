import os
import re
import io
import json
import random
import asyncio
import time
import traceback

import discord
from discord.ext import commands
import render

DIR = os.path.dirname(os.path.abspath(__file__))
IMG_DIR = os.path.join(DIR, "images")
DATA_DIR = os.getenv("DATA_DIR") or DIR  # على Render حط مسار القرص الدائم
CUSTOM_DIR = os.path.join(DATA_DIR, "custom") if os.getenv("DATA_DIR") else os.path.join(IMG_DIR, "custom")
BANNER = os.path.join(DIR, "assets", "logo.png")
DATA = os.path.join(DATA_DIR, "data.json")
os.makedirs(CUSTOM_DIR, exist_ok=True)

# "guild" = لعبة وحدة لكل السيرفر ، "channel" = لعبة وحدة لكل روم
LOCK_SCOPE = "guild"

intents = discord.Intents.default()
intents.message_content = True
bot = commands.Bot(command_prefix="!", intents=intents)


# ================================================================ storage
DEFAULT_SETTINGS = {"timeouts": {}, "lobby": {}, "discussion": 60, "afk_kick": True, "daily": 5, "ping_here": False}
DEFAULT_USER = {"points": 0, "coins": 0, "daily": 0, "best": None, "rwin": 0, "rout": 0,
                "props": [], "ups": [], "imgs": [], "equip": None, "name": "", "solo": 0, "group": 0}


DEFAULT_PREFIX = "-"


class Store:
    def __init__(self, path):
        self.path = path
        try:
            with open(path, encoding="utf-8") as f:
                self.d = json.load(f)
        except Exception:
            self.d = {}

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.d, f, ensure_ascii=False)
        os.replace(tmp, self.path)

    @property
    def settings(self):
        s = self.d.setdefault("settings", {})
        for k, v in DEFAULT_SETTINGS.items():
            s.setdefault(k, dict(v) if isinstance(v, dict) else v)
        return s

    def guild(self, gid):
        return self.d.setdefault("guilds", {}).setdefault(str(gid), {})

    def user(self, gid, uid):
        u = self.guild(gid).setdefault("users", {}).setdefault(str(uid), {})
        for k, v in DEFAULT_USER.items():
            if k not in u:
                u[k] = list(v) if isinstance(v, list) else v
        return u


DB = Store(DATA)


def can_start(m: discord.Member):
    p = m.guild_permissions
    if p.administrator or p.manage_guild:
        return True
    rid = DB.guild(m.guild.id).get("role")
    return rid is None or any(r.id == rid for r in m.roles)


def room_ok(channel):
    rid = DB.guild(channel.guild.id).get("room")
    return rid is None or channel.id == rid


# ================================================================ text
_TASHKEEL = re.compile("[\u064B-\u0652\u0640\u200b]")
_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "0123456789" * 2)
_ARDIG = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def norm(s):
    s = _TASHKEEL.sub("", s).translate(_DIGITS)
    s = re.sub("[أإآ]", "ا", s).replace("ة", "ه").replace("ى", "ي")
    return " ".join(s.lower().split())


def ar_digits(n):
    return str(n).translate(_ARDIG)


# ================================================================ registry
GAMES = {}  # name -> dict(fn, slug, title, kind, t)
RESERVED = set()  # كلمات أوامر لا تُحسب كإجابات


def game(name, slug, title, kind, t=30):
    def deco(fn):
        GAMES[name] = dict(fn=fn, slug=slug, title=title, kind=kind, t=t)
        return fn

    return deco


def prefix(gid):
    return DB.guild(gid).get("prefix", DEFAULT_PREFIX)


def resolve(text):
    n = norm(text)
    for k in GAMES:
        if norm(k) == n:
            return k
    return None


def reserved():
    return RESERVED | {norm(k) for k in GAMES}


# ================================================================ images
def game_image(slug):
    # صورة مخصصة من اللوحة، وإلا المتحركة، وإلا الثابتة
    for p in (os.path.join(CUSTOM_DIR, slug + ".png"), os.path.join(IMG_DIR, slug + ".gif"),
              os.path.join(IMG_DIR, slug + ".png")):
        if os.path.exists(p):
            return p
    return BANNER


def gfile(g):
    p = game_image(g.slug)
    return discord.File(p, filename="game" + os.path.splitext(p)[1])


async def avatar_bytes(member, size=256):
    try:
        return await member.display_avatar.replace(size=size, format="png").read()
    except Exception:
        return None


async def get_member(g_or_guild, uid):
    guild = g_or_guild.channel.guild if hasattr(g_or_guild, "channel") else g_or_guild
    m = guild.get_member(uid)
    if m:
        return m
    try:
        return await guild.fetch_member(uid)
    except Exception:
        return None


# ================================================================ game object / lock
class Game:
    def __init__(self, name, starter, channel, event_points=0):
        info = GAMES[name]
        self.name, self.slug, self.title = name, info["slug"], info["title"]
        self.starter, self.channel = starter, channel
        self.task = None
        self.views = []
        self.first = True
        self.event_points = event_points
        self.next = None
        self.no_replay = False

    def T(self, default=None):
        return int(DB.settings["timeouts"].get(self.slug, default if default is not None else GAMES[self.name]["t"]))

    @property
    def gid(self):
        return self.channel.guild.id


ACTIVE = {}


def key(ch):
    return ch.guild.id if LOCK_SCOPE == "guild" else ch.id


async def say(g, content="", view=None, file=None):
    kw = {}
    if file is not None:
        kw["file"] = file
    if view is not None:
        kw["view"] = view
    m = await g.channel.send(content=content or None, **kw)
    if view is not None:
        g.views.append((view, m))
    return m


async def close(m, v):
    for c in v.children:
        c.disabled = True
    v.stop()
    try:
        await m.edit(view=v)
    except discord.HTTPException:
        pass


def reward(g, winners, kind, coins=3):
    """يضيف النقاط للفائزين ويرجع أسطر الجوائز"""
    out = []
    for w in winners:
        u = DB.user(g.gid, w.id)
        u["name"] = w.display_name
        if g.event_points:
            u["points"] += g.event_points
            u[kind] += g.event_points
            won = u.setdefault("games", {})
            won[g.slug] = won.get(g.slug, 0) + g.event_points
            out.append(f"{w.mention}: +{g.event_points} نقطة 🎁")
        else:
            u["points"] += 1
            u[kind] += 1
            u["coins"] += coins
            won = u.setdefault("games", {})
            won[g.slug] = won.get(g.slug, 0) + 1
            out.append(f"{w.mention}: +1 نقطة و +{coins} عملة")
    DB.save()
    return out


async def finish(g, winners, kind="group", coins=3):
    if not winners:
        return
    lines = reward(g, winners, kind, coins)
    avs = [await avatar_bytes(w) for w in winners]
    if len(winners) == 1:
        data = await asyncio.to_thread(render.winner, avs[0], winners[0].display_name)
    else:
        data = await asyncio.to_thread(render.teams, "الفائزين", avs, icon=None)
    await say(g, "\n".join(lines), file=discord.File(data, "win.png"))


async def finish_scores(g, scores, kind):
    if not scores:
        return await say(g, "انتهت اللعبة، ما أحد جاوب.")
    top = max(scores.values())
    members = [await get_member(g, u) for u, s in scores.items() if s == top]
    await say(g, "**النتائج**\n" + "\n".join(f"<@{u}> — {s}" for u, s in sorted(scores.items(), key=lambda x: -x[1])))
    await finish(g, [m for m in members if m], kind)


async def first_answer(g, check_fn, timeout=20):
    def chk(m):
        return m.channel == g.channel and not m.author.bot and check_fn(m.content)

    try:
        return await bot.wait_for("message", check=chk, timeout=timeout)
    except asyncio.TimeoutError:
        return None


# ================================================================ lobby & small views
HOOKS = {}  # تسجّلها economy: shop / bag

class Lobby(discord.ui.View):
    def __init__(self, g, minp, maxp, end_ts, prejoin):
        super().__init__(timeout=None)
        self.g, self.minp, self.maxp, self.end = g, minp, maxp, end_ts
        self.players = [g.starter] if prejoin else []
        self.go = asyncio.Event()

        def btn(label, emoji, cb):
            b = discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.secondary)
            b.callback = cb
            self.add_item(b)

        btn("دخول", "[[plus]]", self.join)
        btn("خروج", "[[minus]]", self.leave)
        if g.slug == "roulette":
            btn("المتجر", "[[store]]", self.shop)
            btn("الحقيبة", "[[bag]]", self.bag)

    def content(self):
        ping = "@here\n" if DB.settings.get("ping_here") else ""
        return f"{ping}<t:{self.end}:R> — **({len(self.players)} / {self.maxp})**"

    async def join(self, i: discord.Interaction):
        if i.user in self.players:
            return await i.response.send_message("انت منضم أصلاً ", ephemeral=True)
        if len(self.players) >= self.maxp:
            return await i.response.send_message("اللوبي ممتلئ", ephemeral=True)
        self.players.append(i.user)
        await i.response.edit_message(content=self.content())
        await i.followup.send("[[check]] دخلت اللعبة", ephemeral=True)
        if len(self.players) >= self.maxp:
            self.go.set()

    async def leave(self, i: discord.Interaction):
        if i.user not in self.players:
            return await i.response.send_message("انت مو داخل اللعبة", ephemeral=True)
        self.players.remove(i.user)
        await i.response.edit_message(content=self.content())
        await i.followup.send("[[exit]] طلعت من اللعبة", ephemeral=True)

    async def shop(self, i: discord.Interaction):
        await HOOKS["shop"](i)

    async def bag(self, i: discord.Interaction):
        await HOOKS["bag"](i)


async def lobby(g, minp=2, maxp=20, wait=30, prejoin=False):
    """لوبي بنفس شكل البوت المرجعي: @here + عدّاد + صورة اللعبة + أزرار. يبدأ تلقائياً بعد المؤقت"""
    wait = int(DB.settings.get("lobby", {}).get(g.slug, wait))
    v = Lobby(g, minp, maxp, int(time.time()) + wait, prejoin)
    m = await g.channel.send(content=v.content(), view=v, file=gfile(g), allowed_mentions=discord.AllowedMentions(everyone=True))
    g.views.append((v, m))
    try:
        await asyncio.wait_for(v.go.wait(), wait)
    except asyncio.TimeoutError:
        pass
    for c in v.children:
        c.disabled = True
    v.stop()
    ok = len(v.players) >= minp
    try:
        await m.edit(view=v)
    except discord.HTTPException:
        pass
    if ok:
        await say(g, "تم تسجيل اللاعبين، سوف تبدأ اللعبة قريباً.")
        await asyncio.sleep(2)
    else:
        await say(g, f"تم إيقاف اللعبة لعدم وجود `{minp}` لاعبين على الأقل - ⛔")
        g.no_replay = True
    return list(v.players) if ok else None


async def ephemeral_pick(i, members, text, on_pick):
    """قائمة اختيار لاعب (سرّية)، on_pick(interaction, member_id)"""
    sv = discord.ui.View(timeout=90)
    sel = discord.ui.Select(
        placeholder="اختر...",
        options=[discord.SelectOption(label=m.display_name[:90], value=str(m.id)) for m in members][:25],
    )

    async def cb(ii: discord.Interaction):
        await on_pick(ii, int(sel.values[0]))

    sel.callback = cb
    sv.add_item(sel)
    if i.response.is_done():
        await i.followup.send(text, view=sv, ephemeral=True)
    else:
        await i.response.send_message(text, view=sv, ephemeral=True)


# ================================================================ launch / stop
class Replay(discord.ui.View):
    def __init__(self, name):
        super().__init__(timeout=90)
        self.name, self.msg = name, None

    @discord.ui.button(label="العب مرة ثانية", emoji="[[repeat]]", style=discord.ButtonStyle.primary)
    async def again(self, i: discord.Interaction, b: discord.ui.Button):
        err = await launch(i.channel, i.user, self.name)
        await i.response.send_message(err or f"[[repeat]] بدأت **{self.name}** من جديد", ephemeral=bool(err))
        if not err:
            self.stop()
            try:
                await self.msg.edit(view=None)
            except discord.HTTPException:
                pass

    async def on_timeout(self):
        try:
            await self.msg.edit(view=None)
        except Exception:
            pass


async def launch(channel, member, name, event_points=0):
    """يرجع نص الخطأ أو None"""
    if not getattr(channel, "guild", None):
        return "الألعاب داخل السيرفرات فقط."
    if name not in GAMES:
        return "لعبة غير معروفة."
    if not room_ok(channel):
        return f"الألعاب تشتغل بس في <#{DB.guild(channel.guild.id)['room']}>"
    if not can_start(member):
        return "ما عندك الرتبة اللي تشغّل الألعاب [[ban]]"
    k = key(channel)
    if k in ACTIVE:
        cur = ACTIVE[k]
        return f"فيه لعبة شغالة بالفعل: **{cur.name}** في {cur.channel.mention}\nلإيقافها اكتب `{prefix(channel.guild.id)}ايقاف`"
    g = Game(name, member, channel, event_points)
    ACTIVE[k] = g

    async def runner():
        ok = False
        try:
            await GAMES[name]["fn"](g)
            ok = True
        except asyncio.CancelledError:
            pass
        except Exception:
            traceback.print_exc()
            try:
                await channel.send("[[warn]] صار خطأ وتم إيقاف اللعبة.")
            except Exception:
                pass
        finally:
            for v, m in g.views:
                v.stop()
                try:
                    if any(not getattr(c, "disabled", True) for c in v.children):
                        for c in v.children:
                            c.disabled = True
                        await m.edit(view=v)
                except Exception:
                    pass
            if ACTIVE.get(k) is g:
                ACTIVE.pop(k, None)
        if not ok:
            return
        if g.next:
            err = await launch(channel, g.starter, g.next)
            if err:
                await channel.send(err)
        elif not g.no_replay:
            try:
                rv = Replay(name)
                rv.msg = await channel.send("[[repeat]] تبون جولة ثانية؟", view=rv)
            except Exception:
                pass

    g.task = asyncio.create_task(runner())
    return None


async def stop_game(channel, member):
    g = ACTIVE.get(key(channel))
    if not g:
        return "ما فيه لعبة شغالة."
    p = member.guild_permissions
    if not (member == g.starter or p.administrator or p.manage_guild or p.manage_messages):
        return "بس اللي شغّل اللعبة أو الإدارة يقدر يوقفها."
    ACTIVE.pop(key(channel), None)
    g.task.cancel()
    return f"[[stop]] تم إيقاف لعبة **{g.name}**"


# ================================================================ command context (نص أو سلاش)
class Ctx:
    def __init__(self, src):
        self.src = src
        self.is_slash = isinstance(src, discord.Interaction)
        self.sent = False

    @property
    def author(self):
        return self.src.user if self.is_slash else self.src.author

    @property
    def guild(self):
        return self.src.guild

    @property
    def channel(self):
        return self.src.channel

    async def defer(self):
        if self.is_slash and not self.src.response.is_done():
            await self.src.response.defer()
            self.sent = True

    async def send(self, **kw):
        if self.is_slash:
            if not self.src.response.is_done():
                await self.src.response.send_message(**kw)
                return
            await self.src.followup.send(**kw)
        else:
            await self.src.reply(mention_author=False, **kw)
