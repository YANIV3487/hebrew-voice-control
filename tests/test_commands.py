# Command wording and program matching.  Runs anywhere: python tests/test_commands.py
import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'app'))
import voice as v
bad=0
def eq(a,b,m):
    global bad
    if a!=b: bad+=1; print("FAIL",m,"got",a,"want",b)
for s,n in {"שבע":7,"7":7,"עשר":10,"אחת עשרה":11,"שתים עשרה":12,"שתיים עשרה":12,"עשרים":20,"עשרים ושלוש":23,"עשרים ושתיים":22,"מאה":100,"מאה וחמש":105,"מאה עשרים ושבע":127,"מאה ועשר":110,"מאתיים":200,"שלום":None,"שלושים וחמש":35,"תשעים ותשע":99,"מאה ושתים עשרה":112}.items(): eq(v.parse_number(s),n,s)
P=v.parse
for a,w in [
 (("מספרים.",),("do","!numbers")),(("לחץ שבע.",),("click",(7,"left"))),(("לחץ על מספר 12",),("click",(12,"left"))),
 (("לחיצה כפולה 7",),("click",(7,"double"))),(("קליק ימני שלוש",),("click",(3,"right"))),
 (("שבע","",True),("click",(7,"left"))),(("שבע",),None),(("שמור בשם שיר חדש.",),("save_as","שיר חדש")),
 (("שמור",),("do","ctrl+s")),(("תפעיל ווינאמפ",),("open","ווינאמפ")),(("פתח קיובייס בבקשה",),("open","קיובייס")),
 (("נגן","cubase13"),("do","numenter")),(("עצור.","cubase13"),("do","num0")),(("הקלט","cubase13"),("do","nummultiply")),
 (("הקלט שלום","notepad"),("type","שלום")),(("הקלט שלום","cubase13"),None),(("הקלד שלום, מה נשמע?","notepad"),("type","שלום, מה נשמע")),
 (("נגן","winamp"),("do","mediaplay")),(("חפש מתכון לעוגה",),("search","מתכון לעוגה")),(("הגדל",),("do","!bigger")),
 (("הקטן",),("do","!smaller")),(("הגבר",),("volume",("change",10))),(("גלול למטה",),("do","pagedown")),(("גלול למעלה",),("do","pageup")),
 (("סגור חלון",),("do","alt+f4")),(("סגור חלום",),None),(("בטל",),("do","!cancel")),(("בטל פעולה",),("do","ctrl+z")),
 (("השיר הבא",),("do","medianext")),(("השיר הקודם",),("do","mediaprev")),(("לחץ אנטר",),("do","enter")),
 (("בלה בלה בלה",),None),(("",),None),(("...",),None),(("מחק",),("do","delete")),(("פתח מיקסר","cubase13"),("do","f3")),
 (("שמור בשם","notepad"),("do","!save_dialog")),(("חלון הבא",),("do","alt+tab")),(("השדה הבא",),("do","tab")),
]: eq(P(*a),w,a)
for a,w in {
"הגבר עוצמת הקול ל-60":("volume",("set",60)),"הגבר את עוצמת הקול ל-60.":("volume",("set",60)),"תגביר את הווליום לשישים":("volume",("set",60)),"הגבר עוצמת קול לשישים אחוז":("volume",("set",60)),
"תנמיך את הקול ל 25":("volume",("set",25)),"הנמך ב-20":("volume",("change",-20)),"תגביר בעשרים":("volume",("change",20)),"ווליום 40":("volume",("set",40)),"שים ווליום על 30%":("volume",("set",30)),
"תעלה את הווליום":("volume",("change",10)),"תוריד קצת את הווליום":("volume",("change",-10)),"הגבר את הקול לשבעים וחמש":("volume",("set",75)),"עוצמה מקסימום":("volume",("set",100)),"הגבר עוצמה למקסימום":("volume",("set",100)),"השתק":("volume",("mute",True)),"תשתיק את הקול":("volume",("mute",True)),"בטל השתקה":("volume",("mute",False)),"הגבר ל 600":None,
"הגבר למאה":("volume",("set",100)),"הגדל את הווליום":("volume",("change",10)),"הגבר בחמש":("volume",("change",5)),"הגבר לארבעים":("volume",("set",40)),
"פתח תפריט התחלה":("do","win"),"פתח את תפריט ההתחלה":("do","win"),"תפתח לי בבקשה את תפריט התחלה":("do","win"),"תפריט התחל":("do","win"),"אני רוצה לפתוח את תפריט ההתחלה":("do","win"),
"תסגור את החלון":("do","alt+f4"),"אפשר לסגור את החלון בבקשה":("do","alt+f4"),"תגלול למטה":("do","pagedown"),"תגדיל את המסך":("do","!bigger"),"תראה לי מספרים":("do","!numbers"),"סגור את העוזר":("do","!quit"),"תסגור בבקשה את העוזר":("do","!quit"),"סגור את העוזרת":None,"הגברת הווליום ל-60.":("volume",("set",60)),"הגברת עוצמת הקול ל-60":("volume",("set",60)),"הגבר הוא עוצמת ווליום ל-60":("volume",("set",60)),"בוליום 80":("volume",("set",80)),"ווליום שישי":("volume",("set",60)),
"פתח תפריט התחלה. תפריע לי":("do","win"),"פתח תפריט אתכם. תפריט אתכם":("open","תפריט אתכם"),"החלף מודל":("do","!next_model"),"השווה מודלים":("do","!compare"),"עוד עשיתי":None,"CT":None,"הקלד שלום. מה שלומך":("type","שלום. מה שלומך"),"סגור עוזר":("do","!quit"),"כן":None,"תעתיק":("do","ctrl+c"),"מה השעה?":("do","!time"),
"אני רוצה לפתוח את כרום":("open","את כרום"),"תפתח לי את התיקייה הורדות":("open","לי את התיקייה הורדות"),"סגור לשוניות":None,"פתח תפריט":("open","תפריט"),"הקלד אני רוצה הביתה":("type","אני רוצה הביתה"),
}.items(): eq(P(a),w,a)
for a,w in {"תיקיית הורדות":"הורדות","את תיקיית ההורדות":"הורדות","לי את התיקייה הורדות":"הורדות","מסמכים":"מסמכים","את המסמכים":"מסמכים","יוטיוב":"יוטיוב","את יוטיוב":"יוטיוב","סל המיחזור":"סל מיחזור","ווינאמפ":None}.items():
    q=v.find_place(a); eq(q and q[0],w,a)
apps=[(n,n) for n in ["Cubase 12","Cubase 13","Cubase 13 Uninstall","Winamp","Winamp Help","Google Chrome","Microsoft Edge","Word","WordPad","Excel","Notepad","Notepad++","Calculator","Settings","File Explorer","Spotify","Adobe Photoshop 2025","Paint","Steam","VLC media player","Skype","Zoom Workplace","Uninstall Winamp","Media Player","eLicenser Control Center","Steinberg Download Assistant","מחשבון","Audacity"]]
for s,w in {"ווינאמפ":"Winamp","קיובייס":"Cubase 13","קיובייס 12":"Cubase 12","את קובייס":"Cubase 13","כרום":"Google Chrome","הדפדפן":"Google Chrome","וורד":"Word","אקסל":"Excel","פנקס רשימות":"Notepad","ספוטיפיי":"Spotify","פוטושופ":"Adobe Photoshop 2025","סקייפ":"Skype","מחשבון":"Calculator","Winamp":"Winamp","סטים":"Steam","אודסיטי":"Audacity","בננה":None,"הדלת":None,"חלון":None,"תוכנת ווינאמפ":"Winamp","הגדרות":"Settings"}.items():
    r=v.find_app(s,apps); eq(r and r[0],w,s)
eq(v.clean_filename('שיר: "חדש"?'),"שיר חדש","fn")
r=v.find_app("לי את כרום",apps); eq(r and r[0],"Google Chrome","li et")
for k in list(v.GLOBAL.values())+[a for p in v.PROGRAMS.values() for a in p.values()]:
    if k[0]=="!": assert hasattr(v.App,"do_"+k[1:]),k
    else:
        for c in k.split():
            for n in c.split("+"): assert n in v.VK,(k,n)
print("failures:",bad)

sys.exit(bool(bad))
