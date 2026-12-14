"""Build just the public site. The private workspace and API are separate."""
import argparse
import html
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
parser = argparse.ArgumentParser()
parser.add_argument("--origin", default="http://127.0.0.1:8080")
parser.add_argument("--email", default="kashifhussaintech77@gmail.com")
parser.add_argument("--studio", default="")
parser.add_argument("--verification", default="")
args = parser.parse_args()
host = r"https://[a-zA-Z0-9.-]+(?::\d+)?"
if not re.fullmatch(host + r"|http://127\.0\.0\.1:8080", args.origin):
    parser.error("Supply the public HTTPS origin without a path")
if args.studio and not re.fullmatch(host, args.studio):
    parser.error("Supply a separate HTTPS studio origin")
if not re.fullmatch(r"[\w.+-]+@[\w.-]+\.[a-zA-Z]+", args.email):
    parser.error("Invalid support address")
out = ROOT / "dist"
out.mkdir(exist_ok=True)
for name in ["site.css", "site.js", "mark.svg", "share.png"]:
    shutil.copyfile(ROOT/name, out/name)

pages = {
    "index": ("PolyGen AI Model Foundry | Model training and 3D assets",
              "Prepare datasets, compare training runs and test models in PolyGen. Generate and inspect GLB assets from text or a reference image.",
              (ROOT/"home.html").read_text(encoding="utf8")),
    "privacy": ("Privacy", "How PolyGen handles demo requests and optional site metrics.",
        """<h2>Demo requests</h2><p>We store your name, email, optional phone number and message in a private database to respond to your request. Our operator can review these records. If email notifications are enabled, Resend also processes this information. Please leave out credentials, private datasets and payment details.</p>
        <h2>Site activity</h2><p>If you opt in, this site counts visits, demo clicks, studio links, WhatsApp clicks and successful requests by day. The preference stays in your browser. You can change it on the home page. The server uses hashed network addresses for rate limiting. Hosting providers may keep access logs.</p>
        <h2>External services</h2><p>WhatsApp and Stripe open only when you choose them. Their own policies apply. Use test data only in the sandbox. This notice covers the public website. Model and dataset access is handled separately in the workspace.</p>
        <h2>Access and deletion</h2><p>Requests remain in operator storage until removed. Contact us below to ask for access, correction or deletion. Copies may remain in backups until they expire.</p>"""),
    "terms": ("Terms of use", "Scope and acceptable use of the PolyGen preview.",
        """<p>This site introduces PolyGen and accepts demo requests. A request does not create a subscription or guarantee workspace access.</p>
        <p>Only submit details you have permission to share. Do not use the form for bulk messages. Bring sample data you are authorised to use to a demo. Review generated models and 3D assets before using them in your own work.</p>
        <p>Features depend on available workers and compute capacity. Discuss any commercial use and support requirements with us before relying on a preview.</p>"""),
    "refunds": ("Refunds and cancellation", "How to cancel a PolyGen demo request.",
        """<p>Demo requests are free. This site does not accept real payments or start subscriptions. Test checkout, when available, uses Stripe test mode and creates no real charge.</p>
        <p>To cancel or reschedule, email us using the address you provided. If you see an unexpected charge, contact us with the date and reference. Never email card details.</p>"""),
    "404": ("Page not found", "Return to PolyGen AI Model Foundry.",
            '<p>This address does not lead to a PolyGen page.</p><a class="cta" href="/">Back to PolyGen</a>')
}
studio = f'<a href="{args.studio}/#foundry" data-count="studio">Open studio</a>' if args.studio else ""
verify = f'<meta name="google-site-verification" content="{html.escape(args.verification)}">' if args.verification else ""
urls = []
for slug,(title,desc,content) in pages.items():
    url = args.origin + ("/" if slug=="index" else f"/{slug}.html")
    if slug != "404":
        urls.append(url)
    seo = '<meta name="robots" content="noindex">' if slug=="404" else f'<link rel="canonical" href="{url}">'
    if slug != "index":
        content = f'<article><small>POLYGEN / FOUNDRY</small><h1>{title}</h1>{content}</article>'
        title += " | PolyGen"
    script = '<script src="/site.js" defer></script>' if slug=="index" else ""
    page = f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title><meta name="description" content="{desc}">{seo}{verify}
<meta property="og:title" content="{title}"><meta property="og:type" content="website">
<meta property="og:description" content="{desc}"><meta property="og:url" content="{url}">
<meta property="og:image" content="{args.origin}/share.png"><meta property="og:image:alt" content="PolyGen AI Model Foundry">
<meta name="twitter:card" content="summary_large_image"><link rel="icon" href="/mark.svg"><link rel="stylesheet" href="/site.css">{script}</head>
<body><a class="skip" href="#main">Skip to content</a><header><a class="brand" href="/"><img width="32" height="32" alt="" src="/mark.svg">PolyGen</a>
<nav><a href="/#workflow">Workflow</a><a href="/#pricing">Pricing</a>{studio}<form class="logout" action="/owner/logout" method="post"><button>Sign out</button></form></nav></header>
<main id="main">{content}</main>
<footer><div>© 2026 PolyGen · Md. Kashif Hussain · Hyderabad, India<br><a href="mailto:{args.email}">{args.email}</a></div>
<nav><a href="/privacy.html">Privacy Policy</a><a href="/terms.html">Terms</a><a href="/refunds.html">Refunds &amp; cancellation</a></nav></footer></body></html>"""
    (out/f"{slug}.html").write_text(page,encoding="utf8")
(out/"robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {args.origin}/sitemap.xml\n")
(out/"sitemap.xml").write_text('<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'+
    ''.join(f'<url><loc>{url}</loc></url>' for url in urls)+'</urlset>')
