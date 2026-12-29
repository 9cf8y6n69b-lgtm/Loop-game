# Loop — بوت ألعاب ديسكورد

## التشغيل
- `pip install -r requirements.txt` ثم `python bot.py`
- متغيرات البيئة: `DISCORD_TOKEN` (مطلوب)، `DASH_PASSWORD`، `TWITCH_URL`
- فعّل **Message Content Intent**

## الألعاب
- **فردية:** اسرع، فكك، اشبك، اعلام، عواصم
- **جماعية:** تصويت، اكس، مافيا، بومب، هايد، روليت، نرد، تحدي
- **أوامر:** متجر، حقيبتي، عملات، يومي، توب، نقاطي، تحويل، اعطاء، ايفنت، ايقاف، العاب

## أوامر الإدارة (سلاش)
`/setroom` `/clearroom` `/setrole` `/clearrole` `/setprefix` `/addpoints` `/addcoins` `/resetpoints` `/setstatus`

## ملفات
- `games.py` الألعاب، `render.py` رسم الصور، `assets/` و `images/` القوالب
- `data_quiz.py` أسئلة المعرفة في تحدي
