from common import *
from shopdata import PROPS, UPS, MAX_PROPS

NOMENTION = discord.AllowedMentions.none()


def daily_left(u):
    return max(0, int(u["daily"] + 86400 - time.time()))


def daily_text(u):
    left = daily_left(u)
    if left <= 0:
        return "متاح الآن [[check]]"
    h, m = left // 3600, (left % 3600) // 60
    return f"بعد {h} ساعة و{m} دقيقة" if h else f"بعد {m} دقيقة"


# ================================================================ points / top
def ranking(gid, slug=None):
    """[(uid, النقاط)] مرتبة — عامة، أو للعبة محددة"""
    users = DB.guild(gid).get("users", {})
    rows = ((int(k), u.get("games", {}).get(slug, 0) if slug else u.get("points", 0)) for k, u in users.items())
    return sorted((r for r in rows if r[1] > 0), key=lambda x: -x[1])


async def cmd_points(ctx, member=None):
    await ctx.defer()
    member = member or ctx.author
    u = DB.user(ctx.guild.id, member.id)
    rank = next((k for k, (uid, _) in enumerate(ranking(ctx.guild.id), 1) if uid == member.id), "-")
    data = await asyncio.to_thread(render.stats, await avatar_bytes(member), member.display_name, rank,
                                   u["solo"], u["group"], u["points"], u["coins"])
    await ctx.send(content=member.mention, file=discord.File(data, "points.png"), allowed_mentions=NOMENTION)


def find_game(text):
    """اسم اللعبة أو عنوانها (مثل: اكس او)"""
    name = resolve(text)
    if name:
        return name
    return next((k for k, v in GAMES.items() if norm(v["title"]) == norm(text)), None)


async def cmd_top(ctx, game=None):
    name = find_game(game) if game else None
    if game and not name:
        return await ctx.send(content="ما فيه لعبة بهذا الاسم: " + "، ".join(GAMES))
    top = ranking(ctx.guild.id, GAMES[name]["slug"] if name else None)[:5]
    head = f"**توب {GAMES[name]['title']}**" if name else "**التوب العام**"
    if not top:
        return await ctx.send(content=f"{head}\nما فيه نقاط للحين")
    rows = "\n".join(f"**{k}.** <@{uid}> — {pts}" for k, (uid, pts) in enumerate(top, 1))
    await ctx.send(content=f"{head}\n{rows}", allowed_mentions=NOMENTION)


# ================================================================ coins / daily / transfer
async def cmd_coins(ctx):
    u = DB.user(ctx.guild.id, ctx.author.id)
    txt = (f"{ctx.author.mention}\n[[coin]] **العملات:** {u['coins']}\n**اليومي:** {daily_text(u)}\n"
           f"**الخصائص:** {len(u['props'])} | **النقاط:** {u['points']}\n**الروليت:** {u['rwin']} فوز • {u['rout']} إقصاء")
    await ctx.send(content=txt, allowed_mentions=NOMENTION)


def claim_daily(gid, uid):
    u = DB.user(gid, uid)
    if daily_left(u) > 0:
        return False, f"[[clock]] المكافأة اليومية {daily_text(u)}"
    amount = int(DB.settings["daily"])
    u["coins"] += amount
    u["daily"] = time.time()
    DB.save()
    return True, f"[[gift]] استلمت **{amount}** عملات! رصيدك: **{u['coins']}** [[coin]]"


async def cmd_daily(ctx):
    ok, msg = claim_daily(ctx.guild.id, ctx.author.id)
    await ctx.send(content=f"{ctx.author.mention} {msg}", allowed_mentions=NOMENTION)


async def _move(ctx, member, amount, field, label, unit):
    if member is None or member.bot or member.id == ctx.author.id:
        return await ctx.send(content="حدد لاعب ثاني صحيح (منشن).")
    if not isinstance(amount, int) or amount <= 0:
        return await ctx.send(content="اكتب مبلغ صحيح أكبر من صفر.")
    me = DB.user(ctx.guild.id, ctx.author.id)
    if me[field] < amount:
        return await ctx.send(content=f"رصيدك من {unit} ما يكفي ({me[field]}).")
    other = DB.user(ctx.guild.id, member.id)
    me[field] -= amount
    other[field] += amount
    other["name"] = member.display_name
    DB.save()
    await ctx.send(content=f"[[check]] {ctx.author.mention} {label} {member.mention} **{amount}** {unit}", allowed_mentions=NOMENTION)


async def cmd_transfer(ctx, member, amount):
    await _move(ctx, member, amount, "points", "حوّل لـ", "نقطة")


async def cmd_give(ctx, member, amount):
    await _move(ctx, member, amount, "coins", "أعطى", "عملة")


# ================================================================ shop
class ShopView(discord.ui.View):
    def __init__(self, owner, mode="props"):
        super().__init__(timeout=300)
        self.owner, self.mode = owner, mode
        self.rebuild()

    def u(self):
        return DB.user(self.owner.guild.id, self.owner.id)

    async def interaction_check(self, i: discord.Interaction):
        if i.user.id != self.owner.id:
            await i.response.send_message(f"هذا مو متجرك — اكتب `{prefix(i.guild.id)}متجر` لفتح متجرك [[cart]]", ephemeral=True)
            return False
        return True

    # ---- text
    def text(self, note=""):
        u = self.u()
        bal = f"رصيدك: [[coin]] `{u['coins']}`"
        if self.mode in ("props", "ups"):
            src, owned = (PROPS, u["props"]) if self.mode == "props" else (UPS, u["ups"])
            title = "متجر خصائص الروليت" if self.mode == "props" else "متجر التطويرات"
            rows = "\n".join(f"{e} **{n}** ({p}) — {d}{' [[check]]' if k in owned else ''}" for k, (n, p, e, d) in src.items())
            body = f"**{title}**\n{bal}\n\n{rows}"
        else:
            props = "، ".join(PROPS[k][0] for k in u["props"] if k in PROPS) or "لا توجد"
            ups = "، ".join(UPS[k][0] for k in u["ups"] if k in UPS) or "لا توجد"
            body = (f"**حقيبتي**\n{bal}\nالنقاط: `{u['points']}`\nالمكافأة اليومية: {daily_text(u)}\n"
                    f"الروليت: `{u['rwin']}` فوز • `{u['rout']}` إقصاء\nالخصائص ({len(u['props'])}/{MAX_PROPS}): {props}\nالتطويرات: {ups}")
        return (note + "\n\n" if note else "") + body

    # ---- components
    def rebuild(self):
        self.clear_items()
        u = self.u()
        if self.mode in ("props", "ups"):
            src, owned = (PROPS, u["props"]) if self.mode == "props" else (UPS, u["ups"])
            items = [(k, n, p, e, d) for k, (n, p, e, d) in src.items() if k not in owned]
            ph = "اختر للشراء..."
            if items:
                sel = discord.ui.Select(placeholder=ph, options=[
                    discord.SelectOption(label=f"{n} ({p} عملة)", value=k, emoji=e, description=(d or None) and d[:90]) for k, n, p, e, d in items][:25])

                async def buy_cb(i: discord.Interaction, sel=sel):
                    note = self.buy(sel.values[0])
                    self.rebuild()
                    await i.response.edit_message(content=self.text(note), view=self)

                sel.callback = buy_cb
                self.add_item(sel)
        else:
            if daily_left(u) <= 0:
                b = discord.ui.Button(label=f"استلام المكافأة (+{DB.settings['daily']})", emoji="[[star]]", style=discord.ButtonStyle.success)

                async def daily_cb(i: discord.Interaction):
                    ok, msg = claim_daily(self.owner.guild.id, self.owner.id)
                    self.rebuild()
                    await i.response.edit_message(content=self.text(msg), view=self)

                b.callback = daily_cb
                self.add_item(b)
        for mode, label, emoji in (("props", "متجر الخصائص", "[[swords]]"),
                                   ("ups", "التطويرات", "[[shield]]"), ("bag", f"حقيبتي ({len(u['props']) + len(u['ups'])})", "[[bag]]")):
            if mode == self.mode:
                continue
            b = discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.secondary)

            async def go(i: discord.Interaction, mode=mode):
                self.mode = mode
                self.rebuild()
                await i.response.edit_message(content=self.text(), view=self)

            b.callback = go
            self.add_item(b)

    def buy(self, key):
        u = self.u()
        if self.mode == "props":
            name, price = PROPS[key][0], PROPS[key][1]
            owned, limit = u["props"], MAX_PROPS
        else:
            name, price = UPS[key][0], UPS[key][1]
            owned, limit = u["ups"], 99
        if key in owned:
            return "عندك هالعنصر أصلاً."
        if len(owned) >= limit:
            return "وصلت للحد الأقصى."
        if u["coins"] < price:
            return f"[[x]] رصيدك ما يكفي لشراء **{name}** (يلزم {price} [[coin]])"
        u["coins"] -= price
        owned.append(key)
        DB.save()
        return f"[[check]] اشتريت **{name}** بـ {price} [[coin]]"


async def cmd_shop(ctx, mode="props"):
    v = ShopView(ctx.author, mode)
    await ctx.send(content=v.text(), view=v, allowed_mentions=NOMENTION)


async def cmd_bag(ctx):
    await cmd_shop(ctx, "bag")


# ================================================================ event
class PointsModal(discord.ui.Modal, title="نقاط الفائز"):
    pts = discord.ui.TextInput(label="عدد النقاط (5 على الأقل)", default="5", max_length=5)

    def __init__(self, view):
        super().__init__()
        self.v = view

    async def on_submit(self, i: discord.Interaction):
        try:
            n = int(norm(self.pts.value))
        except ValueError:
            return await i.response.send_message("اكتب رقم صحيح", ephemeral=True)
        if n < 5:
            return await i.response.send_message("الحد الأدنى 5 نقاط", ephemeral=True)
        self.v.points = n
        await i.response.edit_message(content=self.v.text(), view=self.v)


class EventView(discord.ui.View):
    def __init__(self, owner, channel):
        super().__init__(timeout=300)
        self.owner, self.channel, self.game, self.points = owner, channel, None, 5
        names = [n for n in GAMES if n != "تصويت"][:25]
        sel = discord.ui.Select(placeholder="اختر اللعبة الفعالية...",
                                options=[discord.SelectOption(label=n, description=GAMES[n]["title"][:90]) for n in names])

        async def pick(i: discord.Interaction):
            self.game = sel.values[0]
            await i.response.edit_message(content=self.text(), view=self)

        sel.callback = pick
        self.add_item(sel)

    async def interaction_check(self, i: discord.Interaction):
        if i.user.id != self.owner.id:
            await i.response.send_message("هذي فعالية غيرك", ephemeral=True)
            return False
        return True

    def text(self):
        return (f"**إنشاء ايفنت ألعاب**\nاختر اللعبة، الحد الأدنى للنقاط **5**\n"
                f"[[joystick]] اللعبة: **{self.game or 'لم تُحدد'}**\n[[star]] نقاط الفائز: **{self.points}**")

    @discord.ui.button(label="تحديد النقاط", emoji="[[star]]", style=discord.ButtonStyle.secondary)
    async def set_points(self, i: discord.Interaction, b: discord.ui.Button):
        await i.response.send_modal(PointsModal(self))

    @discord.ui.button(label="بدء الفعالية", emoji="[[rocket]]", style=discord.ButtonStyle.success)
    async def start(self, i: discord.Interaction, b: discord.ui.Button):
        if not self.game:
            return await i.response.send_message("اختر اللعبة أولاً", ephemeral=True)
        err = await launch(self.channel, self.owner, self.game, event_points=self.points)
        if err:
            return await i.response.send_message(err, ephemeral=True)
        for c in self.children:
            c.disabled = True
        self.stop()
        await i.response.edit_message(content=f"[[joystick]] **{self.game}** — الفائز يحصل على **{self.points}** نقطة", view=self)


async def cmd_event(ctx):
    if not room_ok(ctx.channel):
        return await ctx.send(content="مو هذا روم الألعاب")
    if not can_start(ctx.author):
        return await ctx.send(content="ما عندك صلاحية تسوي ايفنت [[ban]]")
    v = EventView(ctx.author, ctx.channel)
    await ctx.send(content=v.text(), view=v)


# ================================================================ أزرار اللوبي (المتجر / الحقيبة) من لوبي الروليت
async def _hook_shop(i, mode="props"):
    v = ShopView(i.user, mode)
    await i.response.send_message(v.text(), view=v, ephemeral=True)


async def _hook_bag(i):
    await _hook_shop(i, "bag")


HOOKS["shop"] = _hook_shop
HOOKS["bag"] = _hook_bag
