# חיבור ל־Google Photos (פעם אחת, כ־5 דקות)

כדי שהמערכת תוכל לבקש מ־Google Photos את התמונות שבחרתם, צריך "מפתח אפליקציה" משלכם. זה חינם.

1. **פרויקט:** נכנסים ל־https://console.cloud.google.com עם חשבון הגוגל שלכם, ויוצרים פרויקט חדש
   בשם `family-album` (תפריט הפרויקטים בראש העמוד > New project).
2. **הפעלת ה־API:** בתפריט: APIs & Services > Library, מחפשים **Photos Picker API**, ולוחצים Enable.
3. **מסך הסכמה:** APIs & Services > OAuth consent screen (או Google Auth Platform):
   * סוג המשתמשים: **External**. שם האפליקציה: `Family Album`. מייל: שלכם.
   * ב־**Audience / Test users** מוסיפים את כתובות הג'ימייל של מי שישתמש: שלך, של קרן וכן הלאה.
   * לא צריך "לפרסם" את האפליקציה. מצב Testing מספיק לשימוש משפחתי.
4. **מפתח:** APIs & Services > Credentials > Create credentials > **OAuth client ID** > סוג **Desktop app** >
   Create > **Download JSON**.
5. **שמירה:** שומרים את הקובץ בשם `client_secret.json` בתיקייה הזאת (יוצרים אותה אם צריך):
   `C:\Users\<שם המשתמש שלך>\.family-album\client_secret.json`
   **לא** בתיקיית הפרויקט, ולעולם לא ב־GitHub.

בפעם הראשונה שמייבאים, נפתח דפדפן עם בקשת הרשאה מגוגל. מופיעה בו אזהרה "Google hasn't verified this app",
וזה תקין: זו האפליקציה שלכם. לוחצים Continue ומאשרים.
ההרשאה היא **לקריאה בלבד, ורק לתמונות שאתם בוחרים**. במצב Testing גוגל מבקשת להתחבר מחדש בערך פעם בשבוע.
