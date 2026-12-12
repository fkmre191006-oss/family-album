# אלבום משפחתי · Family Album

מתמונות הטיול לאלבום מודפס ב־**Zooma**, בלי לסנן תמונה אחת ביד.

* **ייבוא מ־Google Photos:** בוחרים את התמונות בחלון של גוגל, במחשב או בטלפון.
* **המסלול חוזר:** Google Photos מוחקת את ה־GPS מהתמונות, והמערכת מחזירה אותו מ**ציר הזמן של Google Maps**
  לפי שעת הצילום. בבדיקה, 25 מתוך 25 התמונות קיבלו את המיקום המדויק.
* **בחירה ועיצוב:** Claude בוחר את הפריים הטוב מכל רגע, כותב כותרות מעובדות אמיתיות, מעמד ובודק כל עמוד.
  אף אחד לא נחתך, ושום דבר לא מומצא.
* **מוכן ל־Zooma:** תמונה לכל עמוד בגודל המדויק של המוצר, יחד עם קובץ הוראות. מעלים ל"אלבום ריק" וגוררים לפי המספרים.
* **Canva (לבחירה):** איור לשער או עיצוב נוסף.

המנוע הוא [Rega](https://github.com/tamirgur/rega-album-maker) של תמיר גור (MIT), כמו שהוא, בתיקייה `engine/rega`.
ראו `NOTICE.md`.

## בטלפון 📱
לחיצה כפולה על `start.bat`, וסורקים את ה־QR מהטלפון. הכתובת קבועה, ב־workers.dev כמו שאר האפליקציות. הכול מוסבר ב־**`docs/mobile.md`**.
ארבעה שלבים: תמונות, סיפור (מפה וכרטיס לכל יום), עיצוב, ואלבום עם הורדת ZIP לזומה.

## התקנה ב־Windows (פעם אחת)
1. **Python:** מתקינים מ־https://www.python.org/downloads/ ומסמנים ✔ "Add python.exe to PATH".
2. **הקוד:** מורידים את ה־repository (Code > Download ZIP) ומחלצים, למשל ל־`C:\family-album`.
3. **החבילות:** לחיצה כפולה על `install.bat`. או ב־PowerShell: `py -m pip install -r requirements.txt`
4. **Google Photos:** לפי `docs/google-setup.md`.
5. **ב־Claude (אפליקציית הדסקטופ, Cowork):** Customize > Plugins > Add marketplace > מוסיפים את התיקייה או את
   ה־repository > מתקינים **family-album**.

## שימוש
אומרים ל־Claude: **"תעשה לי אלבום מהטיול לאיטליה, התמונות ב־Google Photos"**, והוא מוביל אתכם שלב אחרי שלב.
מה שיעזור לו: קובץ ציר הזמן (`docs/timeline.md`), כמה מילים על כל יום, ומי בתמונות.

## פקודות (למתקדמים)
```
py run.py import-gphotos --dest "D:\Albums\ייבוא\איטליה"
py run.py brief --init "D:\Albums\ייבוא\איטליה" --albums "D:\Albums" --name "איטליה" --lang he
py run.py scan  "D:\Albums\ייבוא\איטליה" --work "<work>"
py run.py geotag --work "<work>" --timeline "C:\Users\me\Downloads\Timeline.json"
py run.py group --work "<work>" --geocode --lang he
...   (sheets, sample, layout, render, check: ראו engine/rega/SKILL.md)
py run.py zooma-products
py run.py zooma --work "<work>" --product deluxe-30 --cover hard
```

## מפת הדרכים
- [x] מנוע: ייבוא מ־Google Photos, ציר זמן, יצוא ל־Zooma, Skill ל־Claude
- [x] אפליקציה לנייד: אתר בעברית שרץ על המחשב בבית ונפתח מהטלפון (Cloudflare וקוד גישה)
- [x] Claude בוחר תמונות וכותב כותרות דרך ה־API
- [x] כתובת קבועה לטלפון (Cloudflare Worker ב־workers.dev)
- [ ] כיול מול העורך של Zooma, אחרי עמוד בדיקה אחד
- [ ] קליפים לסרטונים עם QR
