"""Public web pages, served by the API itself, that anyone can open without
the app. Google asks for them: the Play Store and the Google sign-in consent
screen need a homepage and a privacy policy, and Play needs the
account-deletion page.

/                  what Mekuteriya is, with links to the other pages
/privacy           the privacy policy: the same words as the app's own
                   Privacy policy screen (keep the two the same)
/account-deletion  how to delete an account and what is deleted
"""

from html import escape

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from mekuteriya_backend.config import settings

router = APIRouter(tags=["pages"])

PLAY_STORE_URL = "https://play.google.com/store/apps/details?id=com.mekuteriya.mekuteriya"
PRIVACY_UPDATED = ("ታኅሣሥ 13 ቀን 2019 ዓ.ም.", "22 December 2026")

_STYLE = """
body{margin:0;background:#F3EEFF;color:#1C1530;
font-family:'Noto Sans Ethiopic','Segoe UI',Roboto,Helvetica,Arial,sans-serif;line-height:1.6}
main{max-width:640px;margin:32px auto;padding:28px;background:#fff;border-radius:16px;
border:1px solid #E6E0F5}
h1{font-size:22px;margin:0 0 12px} h2{font-size:17px;margin:24px 0 8px}
a{color:#6B38D4} .brand{color:#6B38D4;font-weight:700}
.muted{color:#6E6787;font-size:14px} hr{border:0;border-top:1px solid #E6E0F5;margin:28px 0}
nav{font-size:14px;margin-top:28px}
"""


def _page(title: str, body: str) -> str:
    """A page in the app's colours, with links to the other pages at the end."""
    return f"""<!DOCTYPE html>
<html lang="am"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>{_STYLE}</style></head>
<body><main>
<p class="brand">መቁጠሪያ · Mekuteriya</p>
{body}
<nav class="muted"><a href="/">መቁጠሪያ · Mekuteriya</a> ·
<a href="/privacy">የግላዊነት መመሪያ · Privacy policy</a> ·
<a href="/account-deletion">መለያ መሰረዝ · Delete your account</a></nav>
</main></body></html>"""


def _email_link() -> str | None:
    email = settings.support_email
    return f'<a href="mailto:{escape(email)}">{escape(email)}</a>' if email else None


def _contact() -> tuple[str, str]:
    """The Amharic and English sentence on writing to us, if an address is set."""
    link = _email_link()
    if link is None:
        return "", ""
    return (
        f"<p>ጥያቄ ወይም አስተያየት ካለዎት ወደ {link} ይጻፉልን።</p>",
        f"<p>For questions or feedback, write to {link}.</p>",
    )


@router.get("/", response_class=HTMLResponse, include_in_schema=False)
def home() -> str:
    contact_am, contact_en = _contact()
    return _page(
        "መቁጠሪያ · Mekuteriya",
        f"""
<h1>መቁጠሪያ</h1>
<p>የኢትዮጵያ ኦርቶዶክስ ተዋሕዶ ቤተ ክርስቲያን ረዳት መተግበሪያ፣ በአማርኛና በእንግሊዝኛ።</p>
<ul>
<li>የዕለቱ ቅዱሳንና ስንክሳር</li>
<li>የኢትዮጵያ ቀን መቁጠሪያ፣ በዓላትና አጽዋማት</li>
<li>በአቅራቢያዎ ያሉ አብያተ ክርስቲያናትና ወደ እነርሱ የሚወስድ መንገድ</li>
<li>ለቅዱሳን፣ ለበዓላት፣ ለአጽዋማትና ለጸሎት ሰዓት ማስታወሻ</li>
</ul>
{contact_am}

<hr>

<h1>Mekuteriya</h1>
<p>A companion app for the Ethiopian Orthodox Tewahedo Church, in Amharic and
English.</p>
<ul>
<li>The saints of each day and the Synaxarium</li>
<li>The Ethiopian calendar, feasts and fasts</li>
<li>Churches near you, with directions</li>
<li>Reminders for saints, feasts, fasts and prayer hours</li>
</ul>
{contact_en}

<p><a href="{PLAY_STORE_URL}">Google Play</a></p>
<p class="muted">የአብያተ ክርስቲያናት ቦታዎች · Church locations:
© <a href="https://www.openstreetmap.org/copyright">OpenStreetMap contributors</a></p>
""",
    )


# The app's Privacy policy screen, word for word (lib/l10n/app_am.arb and
# app_en.arb, the privacy* texts); only "Profile" is "More", the tab's name.
_PRIVACY_AM = [
    (
        "አካባቢ",
        ("አብያተ ክርስቲያናትንና አቅጣጫን ሲመለከቱ ብቻ፣ እርስዎም ከፈቀዱ ብቻ ጥቅም ላይ ይውላል። "
        "አቅራቢያ ያሉ አብያተ ክርስቲያናትን ለማግኘት የተጠጋጋ ቦታ (በ100 ሜትር ገደማ) ወደ አገልጋያችን "
        "ይላካል። አይቀመጥም፣ ከመለያዎ ጋር አይያያዝም፣ በስተጀርባም በፍጹም አይከታተልም።"),
    ),
    (
        "ማስታወሻዎችና ቅንብሮች",
        ("ቋንቋ፣ ገጽታና የድምፅ ምርጫዎችዎ በዚህ ስልክ ላይ ይቆያሉ። ከገቡ፣ ማስታወሻዎችዎ በአዲስ ስልክ "
        "ላይ እንዲመለሱ በመለያዎ ውስጥም ይቀመጣሉ። ማሳወቂያዎችን የሚያሳየው ስልክዎ ራሱ ነው፤ እኛ "
        "መልእክት አንልክም፣ መቼ እንደከፈቷቸውም አናይም።"),
    ),
    (
        "መለያዎ",
        ("መለያ መክፈት ግዴታ አይደለም። ከከፈቱ፣ ኢሜይልዎን እንይዛለን። የይለፍ ቃልዎ ማንም፣ እኛም "
        "ጭምር፣ መልሶ ሊያነበው በማይችል በተመሰጠረ መልክ ብቻ ይቀመጣል። በ Google ከገቡ፣ የምናገኘው "
        "ኢሜይልዎንና የ Google መለያ ቁጥር ብቻ ነው፤ የ Google የይለፍ ቃልዎን በፍጹም አናገኝም። "
        "እንደገቡ የሚያቆይዎ ቁልፍ በስልክዎ ደህንነቱ በተጠበቀ ማከማቻ ይቀመጣል።"),
    ),
    (
        "ካርታና አቅጣጫ",
        ("የካርታ ምስሎቹ ከ OpenStreetMap አገልጋዮች ይመጣሉ። አብያተ ክርስቲያናት በመንገድ ምን ያህል "
        "እንደሚርቁ ለመለካትና መንገድ ለማሳየት የእርስዎና የአብያተ ክርስቲያናቱ ቦታ ወደ OpenStreetMap "
        "የመንገድ አገልግሎት ይላካል። Google Maps የሚከፈተው እርስዎ ሲመርጡ ብቻ ነው። እነዚህ "
        "አገልግሎቶች የራሳቸው የግላዊነት መመሪያ አላቸው።"),
    ),
    (
        "የቤተ ክርስቲያን ጥቆማ",
        ("ቤተ ክርስቲያን ሲጠቁሙ፣ እንድናረጋግጠው የጻፉትንና ምልክት ያደረጉበትን ቦታ ከመለያዎ ጋር "
        "እንይዛለን። የጸደቁ አብያተ ክርስቲያናት ያለ ስምዎ ለሁሉም ይታያሉ።"),
    ),
    (
        "አስተያየት",
        ("አስተያየት ሲልኩ፣ እንድናነበው መልእክትዎን፣ የመተግበሪያውን ስሪትና የስልክዎን ዓይነት (ለምሳሌ "
        "Android) እንይዛለን። ከገቡ ከመለያዎ ጋር ይቀመጣል። ያለ መለያ ሲልኩ ኢሜይልዎ የሚቀመጠው "
        "እንድንመልስልዎ ራስዎ ካስገቡት ብቻ ነው።"),
    ),
    (
        "የተጠቃሚዎች ቁጥር",
        ("መተግበሪያውን ስንት ሰው እንደሚጠቀም ለማወቅ፣ መተግበሪያው መጀመሪያ ሲከፈት የዘፈቀደ ቁጥር "
        "ይሠራል፤ ሲከፈትም (በቀን ቢበዛ አንድ ጊዜ) ይህን ቁጥር ከመተግበሪያው ስሪትና ከስልኩ ዓይነት ጋር "
        "ወደ አገልጋያችን ይልካል። ቁጥሩ ስለ እርስዎም ሆነ ስለ ስልክዎ ምንም አይገልጽም። ከገቡ ከመለያዎ "
        "ጋር ይያያዛል፤ መለያዎን ሲሰርዙ ይህ ትስስር ይጠፋል።"),
    ),
    (
        "የመለያ ደህንነት",
        ("የይለፍ ቃልን ወይም ኮድን በግምት ለመሞከር የሚደረግን ጥረት ለማስቆም፣ አገልጋያችን ያልተሳኩ "
        "ሙከራዎችን ከመጡበት ኢሜይልና የኢንተርኔት አድራሻ ጋር ለጥቂት ጊዜ ይመዘግባል። እነዚህ መዝገቦች "
        "ከአንድ ቀን በኋላ ይሰረዛሉ። በኢሜይል የምንልክልዎ ኮዶች ከ10 ደቂቃ በኋላ አይሠሩም።"),
    ),
    (
        "የብልሽት ሪፖርቶች",
        ("መተግበሪያው ሲበላሽ፣ የተበላሸውን የሚገልጽ ሪፖርት (ስሕተቱ፣ የመተግበሪያው ስሪት፣ የስልኩ "
        "ዓይነትና የAndroid ስሪት) ለማስተካከል እንዲረዳን ወደ Sentry ይላካል። ኢሜይልዎን፣ መለያዎን፣ "
        "አካባቢዎን፣ የኢንተርኔት አድራሻዎን ወይም የጻፉትን ፈጽሞ አያካትትም። ሪፖርቶቹ በ90 ቀናት "
        "ውስጥ ይሰረዛሉ።"),
    ),
    (
        "መረጃዎን መሰረዝ",
        ("በ«ተጨማሪ» ውስጥ ያለው «መለያ ይሰርዙ» መለያዎን፣ ማስታወሻዎችዎን፣ የቤተ ክርስቲያን "
        "ጥቆማዎችዎን፣ አስተያየቶችዎንና መግቢያዎችዎን ከአገልጋያችን ወዲያውኑ ያጠፋል። መውጣት መግቢያዎን ከዚህ ስልክ "
        'ያስወግዳል። <a href="/account-deletion">መለያ ስለ መሰረዝ</a>'),
    ),
]

_PRIVACY_EN = [
    (
        "Location",
        ("Used only when you look at churches or directions, and only if you allow it. "
        "To find the nearest churches, a rounded position (about 100 metres) is sent to "
        "our server. It is not saved, not linked to your account, and never tracked in "
        "the background."),
    ),
    (
        "Reminders and settings",
        ("Your language, theme and sound choices stay on this phone. When you are signed "
        "in, your reminders are also saved in your account, so they come back on a new "
        "phone. Notifications are made by your phone itself: we do not send push "
        "messages and do not see when you open them."),
    ),
    (
        "Your account",
        ("An account is optional. If you make one, we keep your email address. Your "
        "password is stored only in a scrambled form that no one, not even us, can read "
        "back. If you sign in with Google, we receive only your email and a Google "
        "account number, never your Google password. The key that keeps you signed in "
        "is kept in your phone's secure storage."),
    ),
    (
        "Maps and directions",
        ("Map pictures are loaded from OpenStreetMap's servers. To measure how far "
        "churches are by road and to draw a route, your position and the churches' "
        "positions are sent to an OpenStreetMap routing service. Google Maps is used "
        "only when you choose to open it. These services have their own privacy "
        "policies."),
    ),
    (
        "Church suggestions",
        ("When you suggest a church, we keep what you wrote and the place you marked, "
        "with your account, so we can check it. Approved churches are shown to everyone "
        "without your name."),
    ),
    (
        "Feedback",
        ("When you send feedback, we keep your message, the app version and your phone "
        "type (for example Android), so we can read it. If you are signed in, it is kept "
        "with your account. Without an account, your email is kept only if you add it, so "
        "we can answer you."),
    ),
    (
        "Counting app users",
        ("To know how many people use the app, it makes a random number the first time it "
        "opens, and sends that number, the app version and the phone type to our server "
        "when it opens (at most once a day). The number says nothing about you or your "
        "phone. If you are signed in, it is linked to your account; deleting your account "
        "removes that link."),
    ),
    (
        "Keeping accounts safe",
        ("To stop people guessing passwords or codes, our server briefly notes failed "
        "tries with the email and internet address they came from. These notes are "
        "deleted after one day. Codes we email you stop working after 10 minutes."),
    ),
    (
        "Crash reports",
        ("When the app crashes, a report of what broke (the error, the app version, and "
        "the phone model and Android version) is sent to Sentry, the service that helps "
        "us fix it. It never includes your email, account, location, internet address or "
        "anything you typed. Reports are deleted within 90 days."),
    ),
    (
        "Deleting your data",
        ("Delete account, in More, removes your account, reminders, church suggestions, "
        "feedback and sign-ins from our server at once. Signing out removes your sign-in from this "
        'phone. <a href="/account-deletion">How to delete your account</a>'),
    ),
]


def _sections(sections: list[tuple[str, str]]) -> str:
    return "\n".join(f"<h2>{title}</h2>\n<p>{text}</p>" for title, text in sections)


@router.get("/privacy", response_class=HTMLResponse, include_in_schema=False)
def privacy() -> str:
    contact_am, contact_en = _contact()
    updated_am, updated_en = PRIVACY_UPDATED
    return _page(
        "የግላዊነት መመሪያ · Privacy policy · Mekuteriya",
        f"""
<h1>የግላዊነት መመሪያ</h1>
<p class="muted">የተሻሻለው፦ {updated_am}</p>
<p>መቁጠሪያ ስለ እርስዎ የሚይዘው መረጃ በተቻለ መጠን አነስተኛ ነው፤ አይሸጥም፣ ለማንም አይሰጥም።
የሚጠቀመውና ለምን እንደሆነ እነሆ።</p>
{_sections(_PRIVACY_AM)}
{contact_am}

<hr>

<h1>Privacy policy</h1>
<p class="muted">Last updated: {updated_en}</p>
<p>Mekuteriya keeps as little about you as it can, and never sells or shares it.
Here is what it uses, and why.</p>
{_sections(_PRIVACY_EN)}
{contact_en}
""",
    )


def _deletion_contact() -> tuple[str, str]:
    """For a user who can't open the app: write to us, if an address is set."""
    link = _email_link()
    if link is None:
        return "", ""
    return (
        (f"<p>መተግበሪያውን መክፈት ካልቻሉ፣ መለያዎን የከፈቱበትን ኢሜይል ጠቅሰው ወደ {link} ይጻፉልን፤ "
        "በ7 ቀናት ውስጥ እንሰርዘዋለን።</p>"),
        (f"<p>If you can't open the app, write to {link} from the email of your "
        "account, and we will delete it within 7 days.</p>"),
    )


@router.get("/account-deletion", response_class=HTMLResponse, include_in_schema=False)
def account_deletion() -> str:
    contact_am, contact_en = _deletion_contact()
    return _page(
        "Delete your Mekuteriya account · የመቁጠሪያ መለያዎን ይሰርዙ",
        f"""
<h1>መለያዎን ይሰርዙ</h1>
<h2>በመተግበሪያው ውስጥ</h2>
<ol>
<li>መቁጠሪያን ይክፈቱና ይግቡ።</li>
<li>ከታች «ተጨማሪ» የሚለውን ይንኩ።</li>
<li>«መለያ ይሰርዙ» የሚለውን ይንኩ፤ በይለፍ ቃልዎ ወይም በGoogle ያረጋግጡ።</li>
</ol>
{contact_am}
<h2>የሚሰረዘው</h2>
<p>መለያዎ (ኢሜይልዎና የይለፍ ቃልዎ)፣ ማስታወሻዎችዎ፣ የጠቆሟቸው አብያተ ክርስቲያናት፣ አስተያየቶችዎ
እና በሁሉም ስልኮች ላይ የገቡበት ሁሉ ወዲያውኑ ይሰረዛሉ። ምንም ነገር አይቀመጥም።</p>

<hr>

<h1>Delete your account</h1>
<h2>In the app</h2>
<ol>
<li>Open Mekuteriya and sign in.</li>
<li>Tap "More" at the bottom.</li>
<li>Tap "Delete account", and confirm with your password or with Google.</li>
</ol>
{contact_en}
<h2>What is deleted</h2>
<p>Your account (your email and password), your reminders, the churches you
suggested, your feedback, and your sign-ins on every phone are deleted at once.
Nothing is kept.</p>
""",
    )
