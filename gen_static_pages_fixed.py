import json, os, re, sys, html, urllib.request, urllib.parse
from datetime import datetime, timezone, timedelta

KEY = "AIzaSyAv_ExAgpnZnfFuc-OjDLppmavG2Z79pnw"
PROJECT = "web-app-410cf"
SITE = "https://jobs.studenthelpclub.in"
REPO = sys.argv[1]            # path to checked-out site repo
LIMIT = int(sys.argv[2]) if len(sys.argv) > 2 else 0
tpl = open(os.path.join(REPO, "post.html"), encoding="utf-8").read()
IST = timezone(timedelta(hours=5, minutes=30))

def fetch(col):
    out, token = [], None
    while True:
        q = {"pageSize": 300, "key": KEY}
        if token: q["pageToken"] = token
        url = f"https://firestore.googleapis.com/v1/projects/{PROJECT}/databases/(default)/documents/{col}?" + urllib.parse.urlencode(q)
        d = json.load(urllib.request.urlopen(url, timeout=60))
        out += d.get("documents", [])
        token = d.get("nextPageToken")
        if not token: return out

def sv(f, k):
    v = f.get(k, {})
    return v.get("stringValue") or v.get("timestampValue") or ""

def esc(s): return html.escape(s, quote=True)

UPDATE_SUFFIXES = ("last date today", "last date extended", "date extended", "date extend", "last date", "form restarted", "form reopen", "reopen", "re-open", "apply start", "form start", "start")
def base_slug(title):
    tl = title.lower().replace("\u2013", "-").replace("\u2014", "-")
    for suf in UPDATE_SUFFIXES:
        tl = re.sub(r"\s*-\s*" + re.escape(suf) + r"\s*$", "", tl)
        tl = re.sub(r"\s+" + re.escape(suf) + r"\s*$", "", tl)
    return re.sub(r"[^a-z0-9]+", "-", tl).strip("-")

def plain(s):
    s = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s)).strip()

# --- Link and copy sanitiser -------------------------------------------------
# A row labelled Apply Online / Notification / Result / Admit Card may only link to an
# official page. Anything else (a WhatsApp channel, a Telegram group, an aggregator's own
# page) is not an application link, so the row becomes plain text instead of a button that
# sends the reader somewhere else. The WhatsApp and Telegram rows further down the page stay
# as they are, labelled as alerts.
WA_MARKERS = ("whatsapp.com", "wa.me/", "t.me/", "telegram.me", "telegram.org", "whatsapp://")
OFFICIAL_MARKERS = (".gov.in", ".nic.in", ".ac.in", ".edu", "indianrailways.gov.in", "ignou.ac.in",
                    "ssc.gov.in", "upsc.gov.in", "ibps.in", "nta.ac.in", "rrbapply", "onlinesbi")
# Posts whose vacancy is announced but whose application is not open must not be published
# until an official CEN or notification exists. Add the slug here to hold one back.
HOLD = {"railway-rrb-group-d-online-form-2027-35-600-posts"}

# One event, one indexable page. Key "col/slug" is the copy that must not compete in search;
# the value "col/slug" is the keeper that carries the current state of that event. A loser page
# stays live and reachable, but it is noindex,follow, it canonicalises to the keeper, and it is
# left out of sitemap-main.xml. Populated from duplicate-map.json so the list is reviewable
# without reading code.
CROSS_DUPLICATES = {}
try:
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "duplicate-map.json"), encoding="utf-8") as _df:
        CROSS_DUPLICATES = {k: v for k, v in json.load(_df).items() if v and v != k}
except Exception as _e:
    print("duplicate map: none (" + str(_e) + ")")
KEEPERS = set()

# --- one event, one indexable page -------------------------------------------------
# Every scrape can add a new variant of the same recruitment ("-start", "-date-extend",
# "-last-date-today"), so the keeper cannot be a fixed list: it is recomputed on every run from
# the titles themselves. Within a collection, posts whose titles match after the update suffix is
# stripped are one event, and the newest timestamp wins, because that is the copy carrying the
# current dates. The losers stay live but are noindex, canonicalise to the keeper, and are left
# out of the sitemap. duplicate-map.json keeps only the cross-collection cases (the same slug
# published under two sections), where the title rule cannot decide.
_DUP_SUF = re.compile(r"\s*[-\u2013\u2014]?\s*(last\s*date\s*today|last\s*date\s*[-\u2013]?\s*\d{1,2}\s+[a-z]{3,9}\s+\d{4}|last\s*date|date\s*extend(ed)?|extended|start\s*date\s*today|started|start|update[d]?)\s*$", re.I)

def dup_key(title):
    t = (title or "").lower().replace("\u2013", "-").replace("\u2014", "-")
    t = re.sub(r"\(\s*[\d,]+\s*posts?\s*\)", "", t)
    t = re.sub(r"\s*-\s*[\d,]+\s*posts?\b", "", t)
    t = re.sub(r"\s*-\s*\d{1,2}\s+[a-z]{3,9}\s+\d{4}\s*$", "", t)
    prev = None
    while prev != t:
        prev = t
        t = _DUP_SUF.sub("", t).strip()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")

def build_duplicates(coldocs):
    out = {}
    for col, docs in coldocs.items():
        groups = {}
        for d in docs:
            f = d.get("fields", {})
            slug = sv(f, "slug").strip()
            if not slug:
                continue
            groups.setdefault(dup_key(sv(f, "title")), []).append((sv(f, "timestamp"), slug))
        for key, rows in groups.items():
            if len(rows) < 2:
                continue
            rows.sort()
            keeper = rows[-1][1]
            for _ts, slug in rows[:-1]:
                if slug != keeper:
                    out[f"{col}/{slug}"] = f"{col}/{keeper}"
    for k, v in CROSS_DUPLICATES.items():
        out[k] = v
    return out


# Verified corrections for individual posts, keyed by slug. Each entry records what the official
# source says. afcat-01-2027: the official portal https://afcat.edcil.co.in/ states that the last
# date was extended from 11 Dec 2026 to 18 Dec 2026, so the window closed on 18 December 2026.
OVERRIDES = {
    "afcat-01-2027-batch-online-form-last-date-today": {
        "title": "AFCAT 01/2027 Application Closed on 18 December 2026",
        "replace": [("Last Date Today", "Applications Closed on 18 December 2026"),
                    ("Last date Today", "Applications Closed on 18 December 2026")],
        "official": "https://afcat.edcil.co.in/",
        "apply_text": "Applications closed on 18 December 2026",
    },
}

def _official(href):
    h = (href or "").lower()
    return any(o in h for o in OFFICIAL_MARKERS) and not any(w in h for w in WA_MARKERS)


def no_today(title, details):
    """A title may never say "Last Date Today": that is wrong the next day. Put the real date in
    when the post carries one, and drop the phrase entirely when it does not."""
    if not re.search(r"(?i)last\s*date\s*today", title or ""):
        return title
    _ld = last_date(details)
    if _ld:
        return re.sub(r"(?i)last\s*date\s*today", "Last Date " + _ld.strftime("%d %b %Y"), title)
    _t = re.sub(r"(?i)\s*[-\u2013\u2014|,:]?\s*last\s*date\s*today", "", title)
    return re.sub(r"\s{2,}", " ", _t).strip(" -\u2013\u2014|,:")

def sanitize(details, title, slug=""):
    ov = OVERRIDES.get(slug)
    if ov:
        title = ov.get("title", title)
        for _a, _b in ov.get("replace", []):
            details = details.replace(_a, _b)
    row_re = re.compile(r'<tr><td[^>]*><b>([^<]{2,60})</b></td><td[^>]*><a href="([^"]+)"[^>]*>[^<]*</a></td></tr>')
    def fix_row(m):
        row, label, href = m.group(0), m.group(1), m.group(2)
        lab = label.lower()
        if not any(k in lab for k in ("apply", "registration", "notification", "result", "admit")):
            return row
        if _official(href):
            return row
        msg = "Official application link is not verified" if ("apply" in lab or "registration" in lab) else "Official link is not verified"
        return f'<tr><td style="padding: 12px;"><b>{label}</b></td><td style="padding: 12px;">{msg}</td></tr>'
    details = row_re.sub(fix_row, details)
    # copy defects
    details = re.sub(r'(?i)is\s+last\s+date\s*\.', 'is not announced yet.', details)
    details = details.replace("You can easily download the official notification, apply online, or view your result directly from the table below without searching anywhere else.",
                              "The official notification and the current status are in the table below.")
    # a title may not promise an online form when the application is not open
    apply_open = bool(re.search(r'<b>\s*(Apply Online|Online Application|Registration)\s*</b>[\s\S]{0,80}?<a href=', details))
    if not apply_open and re.search(r'(?i)online\s+form', title):
        title = re.sub(r'(?i)online\s+form', 'Vacancy', title)
    if ov and ov.get("apply_text"):
        details = re.sub(r'(<b>\s*Apply Online\s*</b></td><td[^>]*>)[\s\S]*?(</td>)',
                         lambda m: m.group(1) + ov["apply_text"] + m.group(2), details, count=1)
    if ov and ov.get("official"):
        details = re.sub(r'(<b>\s*Official Website\s*</b></td><td[^>]*><a href=")[^"]+(")',
                         lambda m: m.group(1) + ov["official"] + m.group(2), details)
    title = no_today(title, details)
    # a title may not end in a dangling "- Start": the source's "Start Date Today" gets cut to
    # "- Start" upstream, which reads broken and carries no information. The start date belongs in
    # the description, so drop the leftover suffix and nothing else.
    title = re.sub(r"\s*[-\u2013\u2014|,:]\s*(?:Start|Start\s+Date|Application\s+Start)\s*$", "", title, flags=re.I).strip()
    _sd = start_date(details)
    if _sd and _sd > TODAY and re.search(r'(?i)\bopen\b', title):
        title = re.sub(r'(?i)\bopen\b', 'Scheduled to open ' + _sd.strftime("%d %b %Y"), title, count=1)
    return details, title

_DATE_LABELS = (r"Application\s+Last\s+Date",
                r"Online\s+Apply\s+Last\s+Date",
                r"Online\s+Application\s+Last\s+Date",
                r"Apply\s+Last\s+Date",
                r"Last\s+Date\s+(?:to\s+Apply|for\s+Online)",
                r"(?<!Fee Payment )(?<!Fee )Last\s+Date")

def last_date(details):
    txt = re.sub(r"<[^>]+>", " ", details or "")
    txt = re.sub(r"\s+", " ", txt)
    for lab in _DATE_LABELS:
        for m in re.finditer(lab + r"\s*[:\uff1a-]?\s*([0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})", txt, flags=re.I):
            for fmt in ("%d %B %Y", "%d %b %Y"):
                try:
                    d = datetime.strptime(re.sub(r"\s+", " ", m.group(1).strip()), fmt).date()
                except Exception:
                    continue
                if d.year >= 2026:
                    return d
    return None
_START_LABELS = (r"Online\s+Apply\s+Start\s+Date",
                 r"Online\s+Application\s+Start\s+Date",
                 r"Application\s+Start\s+Date",
                 r"Apply\s+Start\s+Date",
                 r"Registration\s+Start\s+Date",
                 r"Online\s+Form\s+Start\s+Date",
                 r"Form\s+Start\s+Date",
                 r"Starting\s+Date",
                 r"Start\s+Date")

def start_date(details):
    """When applications begin. A date in the future means the form is not open yet, whatever the
    last date says, so nothing on the page may call it Open."""
    txt = re.sub(r"<[^>]+>", " ", details or "")
    txt = re.sub(r"\s+", " ", txt)
    for lab in _START_LABELS:
        for m in re.finditer(lab + r"\s*[:\uff1a-]?\s*([0-9]{1,2}\s+[A-Za-z]{3,9}\s+[0-9]{4})", txt, flags=re.I):
            for fmt in ("%d %B %Y", "%d %b %Y"):
                try:
                    d = datetime.strptime(re.sub(r"\s+", " ", m.group(1).strip()), fmt).date()
                except Exception:
                    continue
                if d.year >= 2026:
                    return d
    return None

TODAY = datetime.now(IST).date()
# An expired job keeps its sitemap entry for this many days after its last date, because people
# search "<exam> result" and "<exam> answer key" on the same URL for weeks after the form closes.
EXPIRED_JOB_GRACE_DAYS = 30

def build(col, title, slug, ts, details, canon_slug=None, live_links=None, dup_of=None):
    details, title = sanitize(details, title, slug)
    url = f"{SITE}/p/{col}/{slug}.html"
    if dup_of:
        _dc, _ds = dup_of.split("/", 1)
        canon_url = f"{SITE}/p/{_dc}/{_ds}.html"
    else:
        canon_url = f"{SITE}/p/{col}/{canon_slug}.html" if canon_slug else url
    dt = datetime.fromisoformat(ts.replace("Z", "+00:00")) if ts else None
    datestr = dt.astimezone(IST).strftime("%d %b %Y") if dt else "Recent"
    iso = dt.isoformat() if dt else ""
    # The snippet has to answer "is this the recruitment I mean, and is it still live" before it is
    # cut off. So the status and the date come first, the subject next, and the brand is not in the
    # title at all: Google already shows the site name, and the 20 characters it used to take are
    # better spent on the subject and the status.
    _lastd = last_date(details) if col == "jobs" else None
    _startd = start_date(details) if col == "jobs" else None
    # An apply link counts only when it is a real official one. The sanitiser replaces every other
    # Apply row with "not verified", so the snippet must not promise a link that is not there.
    _mapply = re.search(r'<b>\s*(Apply Online|Online Application|Registration)\s*</b>[\s\S]{0,160}?<a href="([^"]+)"', details)
    apply_verified = bool(_mapply and _official(_mapply.group(2)))
    tail = {"jobs": ("Vacancy, eligibility, fee and official apply link." if apply_verified
                     else "Vacancy, eligibility, fee and dates."),
            "admit": "Download link, exam city and official notification.",
            "result": "Score, cut-off and official link."}[col]
    _lds = _lastd.strftime("%d %b %Y") if _lastd else None
    _sds = _startd.strftime("%d %b %Y") if _startd else None
    if col == "jobs":
        if _startd and _startd > TODAY:
            # The form has not opened yet. Nothing may call that Open.
            desc = "Scheduled to open " + _sds + ". " + (("Last date " + _lds + ". ") if _lds else "") + f"{title}. {tail}"
            if not apply_verified:
                desc = desc.replace("official apply link.", "official link not verified yet.")
        elif _lastd:
            if _lastd < TODAY:
                desc = f"Closed. Last date was {_lds}. {title}. {tail}"
            else:
                desc = f"Open. Last date {_lds}. {title}. {tail}"
        else:
            desc = f"{title}. Apply dates not verified. {tail}"
    else:
        desc = f"{title}. Updated {datestr}. {tail}"
    if len(desc) > 158: desc = desc[:155].rsplit(" ", 1)[0] + "..."
    body = details.replace("display:flex; gap:10px; flex-wrap:wrap;", "display:flex; flex-direction:column; gap:25px;")
    body = body.replace("<table", '<div class="table-wrapper"><table').replace("</table>", "</table></div>")
    if "Important Links" in body:
        tl = ('<tr><td><b>Image Resizer (Reduce KB size)</b></td><td><a href="https://tools.studenthelpclub.in/image-resize.html" target="_blank" rel="noopener">Use Tool</a></td></tr>'
              '<tr><td><b>Age Calculator (As on Date)</b></td><td><a href="https://tools.studenthelpclub.in/age-calculator.html" target="_blank" rel="noopener">Use Tool</a></td></tr>')
        if "Join Telegram" in body: body = body.replace("<tr><td>Join Telegram", tl + "<tr><td>Join Telegram", 1)
        else: body = body.replace("</table>", tl + "</table>", 1)
    article_schema = {"@type": "Article", "headline": title,
              "image": [SITE + "/shc-logo.jpg"], "datePublished": iso, "dateModified": iso,
              "mainEntityOfPage": url,
              "author": [{"@type": "Person", "name": "Vishal Kumar", "url": "https://www.studenthelpclub.in/about.html"}]}
    schemas = [article_schema]
    if col == "jobs":
        mv = re.search(r"Online Apply Last Date\s*:\s*([0-9]{1,2}\s+[A-Za-z]+\s+[0-9]{4})", body)
        valid = None
        if mv:
            for fmt in ("%d %B %Y", "%d %b %Y"):
                try: valid = datetime.strptime(mv.group(1).strip(), fmt).date().isoformat(); break
                except Exception: pass
        org, orgurl = None, None
        mo = re.search(r"The official website for (.+?) is (https?://[^\s<]+)", body)
        if mo:
            org, orgurl = mo.group(1).strip(), mo.group(2).strip()
        else:
            mo2 = re.search(r"confirm from the (.+?) official website", body)
            if mo2: org = mo2.group(1).strip()
        is_closed = bool(valid) and datetime.strptime(valid, "%Y-%m-%d").date() < TODAY
        if not is_closed:
            job_schema = {"@type": "JobPosting", "title": title, "datePosted": iso,
                  "description": plain(body)[:4500],
                  "mainEntityOfPage": url,
                  "hiringOrganization": {"@type": "Organization", "name": org or "See official notification", "sameAs": orgurl or url},
                  "jobLocation": {"@type": "Place", "address": {"@type": "PostalAddress", "addressCountry": "IN"}}}
            if valid: job_schema["validThrough"] = valid
            schemas.append(job_schema)
        if not is_closed and _startd and _startd > TODAY:
            body = ('<div style="padding:16px; background:#fff7e6; border-left:5px solid #d97706; margin-bottom:20px; border-radius:0 8px 8px 0;">'
                    f'<b style="color:#b45309;">Applications open on {_sds}.</b> '
                    'The dates, fee and eligibility below come from the notification. '
                    + ('' if apply_verified else 'The official apply link is not verified yet and will be added once the portal is live. ')
                    + '</div>') + body
        if is_closed:
            ll = "".join(f'<li><a href="/p/jobs/{sx}.html">{esc(tx)}</a> &ndash; last date {dx}</li>' for sx, tx, dx, _lx in (live_links or [])[:6])
            body = ('<div style="padding:16px; background:#fdecea; border-left:5px solid #c0392b; margin-bottom:20px; border-radius:0 8px 8px 0;">'
                    f'<b style="color:#c0392b;">This recruitment is closed.</b> The last date to apply was {valid}. '
                    'The dates, fee, eligibility and official links below are kept for reference.'
                    + (f'<div style="margin-top:10px;"><b>Recruitments open right now:</b><ul style="margin:8px 0 0 18px;">{ll}</ul></div>' if ll else '')
                    + '</div>') + body
    faqs = re.findall(r"<b[^>]*>Q\.\s*(.*?)</b><br>\s*<span[^>]*><b>Ans:</b>\s*(.*?)</span>", body, flags=re.S)
    faqs = [(plain(q), plain(a)) for q, a in faqs]
    faqs = [(q, a) for q, a in faqs if q and a]
    if faqs:
        schemas.append({"@type": "FAQPage", "mainEntity": [
              {"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faqs[:10]]})
    h = tpl
    # The assignment-site cross-link lives in the shared footer (post.html). Rotate a few natural
    # anchors by slug so the 1000+ post pages do not all carry the identical sentence.
    _SHC_ANCHOR = "IGNOU solved assignment PDFs (Rs 25)"
    _SHC_VARIANTS = [_SHC_ANCHOR, "IGNOU solved assignments, Rs 25 per PDF",
                     "IGNOU assignment PDFs (Hindi and English)"]
    _shc_h = 0
    for _c in slug:
        _shc_h = (_shc_h * 31 + ord(_c)) & 0xFFFFFFFF
    _shc_anchor = _SHC_VARIANTS[_shc_h % len(_SHC_VARIANTS)]
    assert ">" + _SHC_ANCHOR + "</a>" in h, "footer cross-link missing from post.html"
    h = h.replace(">" + _SHC_ANCHOR + "</a>", ">" + _shc_anchor + "</a>", 1)
    def rep(a, b):
        nonlocal h
        assert a in h, a[:60]
        h = h.replace(a, b, 1)
    _t = title
    rep('<title id="dynamic-seo-title">Post Details | Student Help Club</title>', f"<title>{esc(_t)}</title>")
    h = re.sub(r'<meta id="dynamic-seo-desc" name="description" content="[^"]*">', lambda m: f'<meta name="description" content="{esc(desc)}">', h, count=1)
    rep('<meta property="og:title" content="Post Details | Student Help Club">', f'<meta property="og:title" content="{esc(_t)}">')
    h = re.sub(r'<meta property="og:description" content="[^"]*">', lambda m: f'<meta property="og:description" content="{esc(desc)}">', h, count=1)
    graph = {"@context": "https://schema.org", "@graph": schemas}
    sj = json.dumps(graph, ensure_ascii=False).replace("</", "<\\/")
    if dup_of:
        # the template ships its own index,follow tag and it may put content before name,
        # so drop every robots meta tag here and let the single noindex tag below stand alone
        h = re.sub(r'<meta\b[^>]*>', lambda m: '' if re.search(r'\brobots\b', m.group(0), re.I) else m.group(0), h)
    _robots = ('<meta name="robots" content="noindex,follow">\n' if dup_of else '')
    rep("</head>", f'{_robots}<link rel="canonical" href="{canon_url}">\n<meta property="og:url" content="{url}">\n<script type="application/ld+json">{sj}</script>\n</head>')
    rep('<h1 id="post-title"></h1>', f'<h1 id="post-title">{esc(title)}</h1>')
    rep('<span id="post-date"></span>', f'<span id="post-date">{datestr}</span>')
    rep('<div id="dynamic-body"></div>', f'<div id="dynamic-body">{body}</div>')
    rep('<div id="loader" class="modern-loader">', '<div id="loader" class="modern-loader" style="display:none;">')
    rep('id="main-content" style="display:none;"', 'id="main-content" style="display:block;"')
    # make relative links root-relative (page lives in /p/<col>/)
    h = re.sub(r'(href|src)="(?!https?:|//|/|#|javascript:|mailto:|tel:|data:)([^"]+)"', lambda m: f'{m.group(1)}="/{m.group(2)}"', h)
    return url, h, dt

urls = []
n = 0
coldocs = {col: fetch(col) for col in ("jobs", "admit", "result")}
_jobslugs = set()
for _d0 in coldocs["jobs"]:
    _jobslugs.add(sv(_d0.get("fields", {}), "slug").strip())
live_links = []
for _d0 in coldocs["jobs"]:
    _f0 = _d0.get("fields", {})
    _t0 = no_today(sv(_f0, "title").strip(), sv(_f0, "details")); _s0 = sv(_f0, "slug").strip()
    _ld0 = last_date(sv(_f0, "details"))
    if not (_t0 and _s0 and _ld0 and _ld0 >= TODAY):
        continue
    _b0 = base_slug(_t0)
    if _b0 != _s0 and _b0 in _jobslugs:
        continue
    live_links.append((_s0, _t0, _ld0.strftime("%d %b %Y"), _ld0))
live_links.sort(key=lambda x: x[3])
print("live jobs:", len(live_links))
DUPLICATES = build_duplicates(coldocs)
KEEPERS = set(DUPLICATES.values())
print("duplicate copies:", len(DUPLICATES), "keepers:", len(KEEPERS))
colslugs = {}
for c, ds in coldocs.items():
    ss = set()
    for d in ds:
        f0 = d.get("fields", {})
        ss.add(sv(f0, "slug").strip() or d["name"].rsplit("/", 1)[-1])
    colslugs[c] = ss
for col in ("jobs", "admit", "result"):
    docs = coldocs[col]
    os.makedirs(os.path.join(REPO, "p", col), exist_ok=True)
    for d in docs:
        f = d.get("fields", {})
        title = sv(f, "title").strip()
        slug = sv(f, "slug").strip() or d["name"].rsplit("/", 1)[-1]
        det = sv(f, "details")
        if not title or not det or not re.fullmatch(r"[A-Za-z0-9._-]+", slug):
            print("skip", col, slug[:60]); continue
        if slug in HOLD:
            print("hold", col, slug[:60]); continue
        bslug = base_slug(title)
        _dup = DUPLICATES.get(f"{col}/{slug}")
        # a keeper is the one indexable page for its event, so it must canonicalise to
        # itself even when the old title-based rule would point it somewhere else
        canon_slug = None if (not _dup and f"{col}/{slug}" in KEEPERS) else (bslug if bslug != slug and bslug in colslugs[col] else None)
        url, h, dt = build(col, title, slug, sv(f, "timestamp"), det, canon_slug, live_links, _dup)
        path = os.path.join(REPO, "p", col, slug + ".html")
        old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
        if old != h:
            open(path, "w", encoding="utf-8").write(h); n += 1
        if canon_slug is None and not _dup:
            if col == "jobs":
                _ld = last_date(det)
                if _ld is None or _ld < TODAY - timedelta(days=EXPIRED_JOB_GRACE_DAYS):
                    continue
            urls.append((url, (dt or datetime.now(timezone.utc)).astimezone(IST).strftime("%Y-%m-%d")))
        if LIMIT and len(urls) >= LIMIT: break
    if LIMIT and len(urls) >= LIMIT: break
idx_path = os.path.join(REPO, "index.html")
A, B = "<!-- LIVE-JOBS:START -->", "<!-- LIVE-JOBS:END -->"
if os.path.exists(idx_path) and live_links:
    idx = open(idx_path, encoding="utf-8").read()
    if A in idx and B in idx:
        items = "".join(
            f'<li><a href="/p/jobs/{sx}.html">{esc(tx)}</a> <span style="color:#b91c1c; font-weight:600;">Last date: {dx}</span></li>\n'
            for sx, tx, dx, _lx in live_links[:30])
        new_idx = re.sub(re.escape(A) + r".*?" + re.escape(B), lambda m: A + "\n" + items + B, idx, count=1, flags=re.S)
        if new_idx != idx:
            open(idx_path, "w", encoding="utf-8").write(new_idx)
            print("homepage live list updated:", min(len(live_links), 30))
jobs_path = os.path.join(REPO, "jobs.html")
if os.path.exists(jobs_path) and live_links:
    jp = open(jobs_path, encoding="utf-8").read()
    if A in jp and B in jp:
        jitems = "".join(
            f'<li><a href="/p/jobs/{sx}.html"><span class="post-title">{esc(tx)}</span> <span class="date"><i class="far fa-calendar-alt" style="font-size:12px;" aria-hidden="true"></i> Last date: {dx}</span></a></li>\n'
            for sx, tx, dx, _lx in live_links[:30])
        new_jp = re.sub(re.escape(A) + r".*?" + re.escape(B), lambda m: A + "\n" + jitems + B, jp, count=1, flags=re.S)
        if new_jp != jp:
            open(jobs_path, "w", encoding="utf-8").write(new_jp)
            print("jobs page live list updated:", min(len(live_links), 30))
# Root sitemap-main.xml, same rules as final_auto_post.py: live jobs only, real lastmod.
# Generated here as well so the sitemap never depends on the hourly scraper's cron,
# which GitHub drops most hours; this workflow runs four times a day.
HUBS = [("https://jobs.studenthelpclub.in/", "1.00"),
        ("https://jobs.studenthelpclub.in/jobs.html", "0.90"),
        ("https://jobs.studenthelpclub.in/admit-cards.html", "0.90"),
        ("https://jobs.studenthelpclub.in/results.html", "0.90"),
        ("https://jobs.studenthelpclub.in/yojna.html", "0.70"),
        ("https://jobs.studenthelpclub.in/scholarship.html", "0.70"),
        ("https://jobs.studenthelpclub.in/about.html", "0.40"),
        ("https://jobs.studenthelpclub.in/contact.html", "0.40")]
smx = ['<?xml version="1.0" encoding="UTF-8"?>',
       '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
for _loc, _prio in HUBS:
    smx.append(f"<url><loc>{_loc}</loc><changefreq>daily</changefreq><priority>{_prio}</priority></url>")
kept = 0
for col in ("jobs", "admit", "result"):
    docs = coldocs[col]
    _slugset = set()
    for _d in docs:
        _s = sv(_d.get("fields", {}), "slug").strip()
        if _s: _slugset.add(_s)
    for _d in docs:
        _f = _d.get("fields", {})
        _title = sv(_f, "title").strip()
        _slug = sv(_f, "slug").strip()
        if not _slug: continue
        if not re.fullmatch(r"[A-Za-z0-9._-]+", _slug): continue
        if _slug in HOLD: continue
        if f"{col}/{_slug}" in DUPLICATES: continue
        if not os.path.exists(os.path.join(REPO, "p", col, _slug + ".html")): continue
        _b = base_slug(_title)
        if _b != _slug and _b in _slugset and f"{col}/{_slug}" not in KEEPERS: continue
        _ts = sv(_f, "timestamp")
        try:
            _lmd = datetime.fromisoformat(_ts.replace("Z", "+00:00")).astimezone(IST).date().isoformat()
            _age = (TODAY - datetime.fromisoformat(_ts.replace("Z", "+00:00")).date()).days
        except Exception:
            _lmd, _age = TODAY.isoformat(), 0
        if col == "jobs":
            _ld = last_date(sv(_f, "details"))
            if _ld is None or _ld < TODAY - timedelta(days=EXPIRED_JOB_GRACE_DAYS): continue
            _prio = "0.90"
        else:
            if _age > 120: continue
            _prio = "0.70"
        smx.append(f"<url><loc>https://jobs.studenthelpclub.in/p/{col}/{_slug}.html</loc>"
                   f"<lastmod>{_lmd}</lastmod><priority>{_prio}</priority></url>")
        kept += 1
smx.append("</urlset>")
_sm_path = os.path.join(REPO, "sitemap-main.xml")
_sm_new = "\n".join(smx) + "\n"
_sm_old = open(_sm_path, encoding="utf-8").read() if os.path.exists(_sm_path) else None
if _sm_old != _sm_new:
    open(_sm_path, "w", encoding="utf-8").write(_sm_new)
    print("sitemap-main.xml updated, urls kept", kept, "+ hubs", len(HUBS), "=", kept + len(HUBS))
else:
    print("sitemap-main.xml unchanged, urls kept", kept, "+ hubs", len(HUBS), "=", kept + len(HUBS))
_sum = os.environ.get("GITHUB_STEP_SUMMARY")
if _sum:
    with open(_sum, "a", encoding="utf-8") as _sf:
        _sf.write(f"### Static pages run\n")
        _sf.write(f"- sitemap-main.xml: {kept + len(HUBS)} urls ({kept} posts + {len(HUBS)} hub pages), lastmod taken from each post date\n")
        _sf.write(f"- sitemap-posts.xml: {len(urls)} urls\n")
        _sf.write(f"- live job links: {len(live_links)}\n")
urls.sort()
sm = '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(
    f"<url><loc>{u}</loc><lastmod>{d}</lastmod></url>\n" for u, d in urls) + "</urlset>\n"
open(os.path.join(REPO, "sitemap-posts.xml"), "w", encoding="utf-8").write(sm)
print("pages", len(urls), "written/changed", n)
