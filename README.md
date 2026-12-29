# Loop — بوت ألعاب ديسكورد

## التشغيل
- `pip install -r requirements.txt` ثم `python bot.py`
- متغيرات البيئة: `DISCORD_TOKEN` (مطلوب)، `DASH_PASSWORD`، `TWITCH_URL`
- فعّل **Message Content Intent**

## الألعاب
- **فردية:** اسرع، فكك، اشبك، اعلام، عواصم
- **جماعية:** تصويت، اكس، مافيا، بومب، هايد، روليت، نرد، تحدي
- **أوامر:** متجر، حقيبتي، عملات، يومي، توب، توب [اسم اللعبة]، نقاطي، تحويل، اعطاء، ايفنت، ايقاف، العاب
- **البيرفكس:** `-` (مثل `-روليت`)، يتغير بـ `-بيرفكس !` أو `/setprefix`
- **اكس او:** ضد شخص أو ضد البوت

## أوامر الإدارة (سلاش)
`/setroom` `/clearroom` `/setrole` `/clearrole` `/setprefix` `/addpoints` `/addcoins` `/resetpoints` `/setstatus` `/backup`

## ملفات
- `games.py` الألعاب، `render.py` رسم الصور، `assets/` و `images/` القوالب
- `data_quiz.py` أسئلة المعرفة في تحدي

## النسخ الاحتياطي
`/backup` أو `نسخ` يرسل ملف zip بالخاص. للاسترجاع: طفّ البوت، فك الملف داخل مجلد البوت (يستبدل `data.json`)، ثم شغّله.
