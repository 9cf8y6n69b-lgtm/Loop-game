"""النسخ الاحتياطي: يرسل كل بيانات البوت خاص لصاحبه."""
import io
import json
import time
import zipfile

import discord

from common import *

BACKUP_USER = 1345715711095472280


def build_backup():
    """data.json (نقاط، توب، عملات، مشتريات، إعدادات) + الصور المخصصة"""
    data = json.loads(json.dumps(DB.d))
    data.get("settings", {}).pop("dash_password", None)  # ما نرسل كلمة سر اللوحة
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("data.json", json.dumps(data, ensure_ascii=False))
        for f in sorted(os.listdir(CUSTOM_DIR)):
            z.write(os.path.join(CUSTOM_DIR, f), "images/custom/" + f)
    b.seek(0)
    return b


async def send_backup(member):
    """يرجع رسالة النتيجة"""
    if member.id != BACKUP_USER and not member.guild_permissions.administrator:
        return "هذا الأمر للإدارة فقط."
    try:
        user = bot.get_user(BACKUP_USER) or await bot.fetch_user(BACKUP_USER)
        name = time.strftime("backup-%Y-%m-%d-%H%M.zip")
        await user.send("النسخة الاحتياطية", file=discord.File(build_backup(), name))
    except discord.HTTPException:
        return "ما قدرت أرسل النسخة. تأكد إن الخاص مفتوح وإن صاحب الحساب في سيرفر فيه البوت."
    return "تم إرسال النسخة الاحتياطية بالخاص ✅"
