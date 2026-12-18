"""Public web pages that Google Play asks for, served by the API itself.

/account-deletion: how to delete a Mekuteriya account and what is deleted.
Play requires this page, reachable without installing the app.
"""

from html import escape

from fastapi import APIRouter
from fastapi.responses import HTMLResponse

from mekuteriya_backend.config import settings

router = APIRouter(tags=["pages"])


def _contact() -> tuple[str, str]:
    """The Amharic and English sentence on writing to us, if an address is set."""
    email = settings.support_email
    if not email:
        return "", ""
    link = f'<a href="mailto:{escape(email)}">{escape(email)}</a>'
    am = (
        f"<p>መተግበሪያውን መክፈት ካልቻሉ፣ መለያዎን የከፈቱበትን ኢሜይል ጠቅሰው ወደ {link} ይጻፉልን፤ "
        "በ7 ቀናት ውስጥ እንሰርዘዋለን።</p>"
    )
    en = (
        f"<p>If you can't open the app, write to {link} from the email of your "
        "account, and we will delete it within 7 days.</p>"
    )
    return am, en


@router.get("/account-deletion", response_class=HTMLResponse, include_in_schema=False)
def account_deletion() -> str:
    contact_am, contact_en = _contact()
    return f"""<!DOCTYPE html>
<html lang="am"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Delete your Mekuteriya account · የመቁጠሪያ መለያዎን ይሰርዙ</title>
<style>
body{{margin:0;background:#F3EEFF;color:#1C1530;
font-family:'Noto Sans Ethiopic','Segoe UI',Roboto,Helvetica,Arial,sans-serif;line-height:1.6}}
main{{max-width:640px;margin:32px auto;padding:28px;background:#fff;border-radius:16px;
border:1px solid #E6E0F5}}
h1{{font-size:22px;margin:0 0 12px}} h2{{font-size:17px;margin:24px 0 8px}}
.brand{{color:#6B38D4;font-weight:700}} hr{{border:0;border-top:1px solid #E6E0F5;margin:28px 0}}
</style></head>
<body><main>
<p class="brand">መቁጠሪያ · Mekuteriya</p>

<h1>መለያዎን ይሰርዙ</h1>
<h2>በመተግበሪያው ውስጥ</h2>
<ol>
<li>መቁጠሪያን ይክፈቱና ይግቡ።</li>
<li>ከታች «ተጨማሪ» የሚለውን ይንኩ።</li>
<li>«መለያ ሰርዝ» የሚለውን ይንኩ፤ በይለፍ ቃልዎ ወይም በGoogle ያረጋግጡ።</li>
</ol>
{contact_am}
<h2>የሚሰረዘው</h2>
<p>መለያዎ (ኢሜይልዎና የይለፍ ቃልዎ)፣ ማስታወሻዎችዎ፣ የጠቆሟቸው አብያተ ክርስቲያናት እና
በሁሉም ስልኮች ላይ የገቡበት ሁሉ ወዲያውኑ ይሰረዛሉ። ምንም ነገር አይቀመጥም።</p>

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
suggested, and your sign-ins on every phone are deleted at once. Nothing is
kept.</p>
</main></body></html>"""
