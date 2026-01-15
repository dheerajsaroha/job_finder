from flask import Flask, render_template, request, jsonify
import requests
import feedparser
import re
from datetime import datetime
import random

app = Flask(__name__)

# -----------------------------
# Visa Sponsorship Heuristics
# -----------------------------
POSITIVE = [
    "visa sponsorship", "sponsorship available", "work visa", "sponsor visa",
    "immigration support", "relocation and visa", "global mobility", "h1b", "h-1b",
    "skilled worker visa", "tier 2 sponsorship"
]
NEGATIVE = [
    "no sponsorship", "not sponsor", "without sponsorship", "do not sponsor",
    "must have work authorization", "authorized to work", "no visa", "no relocation"
]
COUNTRY_SYNONYMS = {
    "uk": ["uk", "united kingdom", "england", "scotland", "wales", "london"],
    "us": ["us", "usa", "united states", "america", "new york", "california", "texas"],
    "uae": ["uae", "united arab emirates", "dubai", "abu dhabi"],
    "korea": ["korea", "south korea", "seoul"],
    "czech": ["czech", "czech republic", "prague"],
    "new zealand": ["new zealand", "nz", "auckland", "wellington"],
}


def clean_html(text: str) -> str:
    if not text:
        return ""
    return re.sub(r"<.*?>", "", text)

def visa_signal(text: str) -> str:
    t = (text or "").lower()
    pos = any(k in t for k in POSITIVE)
    neg = any(k in t for k in NEGATIVE)
    if pos and not neg:
        return "Likely"
    if neg and not pos:
        return "Unlikely"
    if pos and neg:
        return "Mixed"
    return "Unknown"

def is_india_location(loc: str) -> bool:
    t = (loc or "").lower()
    if "india" in t:
        return True
    indian_hints = [
        "delhi","noida","gurugram","gurgaon","mumbai","pune","bengaluru","bangalore",
        "hyderabad","chennai","kolkata","ahmedabad","jaipur","lucknow","kerala","haryana"
    ]
    return any(x in t for x in indian_hints)

def normalize_job(title, company, location, apply_link, source, description, date_posted=None):
    return {
        "title": title or "Untitled",
        "company": company or "Unknown",
        "location": location or "Unknown",
        "apply_link": apply_link or "#",
        "source": source or "Unknown",
        "description": clean_html(description or "")[:2000],
        "date_posted": date_posted,
        "visa_sponsorship": None,  # filled in filter step for foreign
    }

def dedupe(jobs):
    seen = set()
    out = []
    for j in jobs:
        key = (j.get("apply_link") or "") + "||" + (j.get("title") or "") + "||" + (j.get("company") or "")
        if key in seen:
            continue
        seen.add(key)
        out.append(j)
    return out

def keyword_match(job, title_kw: str, location_kw: str):
    t = (title_kw or "").lower().strip()
    l = (location_kw or "").lower().strip()
    blob = f"{job.get('title','')} {job.get('company','')} {job.get('location','')} {job.get('description','')}".lower()
    if t and t not in blob:
        return False
    if l and l not in blob:
        return False
    return True

# ============================================================
# ✅ SAFE SOURCE CONFIG (EDIT THESE)
# ============================================================

# Remote/public job boards
RSS_FEEDS = [
    {"name": "RemoteOK", "url": "https://remoteok.com/remote-dev-jobs.rss"},
    {"name": "WeWorkRemotely", "url": "https://weworkremotely.com/categories/remote-programming-jobs.rss"},
    # Add govt/company RSS feeds here
    # {"name": "GovRSS", "url": "https://example.gov/jobs/rss"},
]

# Your own Google Alerts RSS feeds (safe)
GOOGLE_ALERTS_FEEDS = [
    # {"name": "Alerts - Visa Sponsorship", "url": "PASTE_GOOGLE_ALERTS_RSS_URL"},
]

# ATS / Platforms: public endpoints (safe)
ATS_SOURCES = {
    "greenhouse": [
        # Find slug from: https://boards.greenhouse.io/<slug>
        # {"company": "airbnb", "label": "Airbnb"},
    ],
    "lever": [
        # Find slug from: https://jobs.lever.co/<slug>
        # {"company": "databricks", "label": "Databricks"},
    ],
    "smartrecruiters": [
        # Find slug from: https://careers.smartrecruiters.com/<slug>
        # {"company": "spotify", "label": "Spotify"},
    ],
}

# ============================================================
# Fetchers (Public endpoints + RSS)
# ============================================================

def fetch_remotive(query: str, limit: int):
    out = []
    try:
        r = requests.get("https://remotive.com/api/remote-jobs", params={"search": query}, timeout=20)
        if r.ok:
            data = r.json()
            for j in data.get("jobs", [])[:limit]:
                out.append(normalize_job(
                    title=j.get("title"),
                    company=j.get("company_name"),
                    location=j.get("candidate_required_location") or "Remote",
                    apply_link=j.get("url"),
                    source="Remotive",
                    description=j.get("description", ""),
                    date_posted=j.get("publication_date")
                ))
    except Exception:
        pass
    return out

def fetch_arbeitnow(title_kw: str, limit: int):
    out = []
    try:
        r = requests.get("https://www.arbeitnow.com/api/job-board-api", timeout=20)
        if r.ok:
            data = r.json()
            for j in data.get("data", []):
                blob = f"{j.get('title','')} {j.get('company_name','')} {j.get('location','')} {j.get('description','')}".lower()
                if title_kw.lower() not in blob:
                    continue
                out.append(normalize_job(
                    title=j.get("title"),
                    company=j.get("company_name"),
                    location=j.get("location"),
                    apply_link=j.get("url"),
                    source="Arbeitnow",
                    description=j.get("description", ""),
                    date_posted=j.get("created_at") or j.get("published_at")
                ))
                if len(out) >= limit:
                    break
    except Exception:
        pass
    return out

def fetch_usajobs(query: str, limit: int):
    out = []
    try:
        params = {"Keyword": query, "ResultsPerPage": min(limit, 25)}
        r = requests.get("https://data.usajobs.gov/api/search", params=params, timeout=20)
        if r.ok:
            data = r.json()
            items = data.get("SearchResult", {}).get("SearchResultItems", [])
            for it in items[:limit]:
                d = it.get("MatchedObjectDescriptor", {})
                title = d.get("PositionTitle")
                company = d.get("OrganizationName") or "US Government"
                locs = d.get("PositionLocationDisplay") or "United States"
                apply = d.get("PositionURI") or ""
                desc = d.get("UserArea", {}).get("Details", {}).get("JobSummary", "") or ""
                out.append(normalize_job(
                    title=title,
                    company=company,
                    location=locs,
                    apply_link=apply,
                    source="USAJOBS",
                    description=desc,
                    date_posted=d.get("PublicationStartDate")
                ))
    except Exception:
        pass
    return out

def fetch_rss(feed_name: str, feed_url: str, limit: int):
    out = []
    try:
        feed = feedparser.parse(feed_url)
        for entry in (feed.entries or [])[:limit]:
            title = clean_html(entry.get("title", "Untitled"))
            link = entry.get("link", "")
            summary = entry.get("summary", "") or entry.get("description", "")
            published = entry.get("published", "") or entry.get("updated", "")

            # RSS often lacks company/location, best-effort
            company = "Unknown"
            location = "Unknown"
            blob = (title + " " + clean_html(summary)).lower()
            if "remote" in blob:
                location = "Remote"

            out.append(normalize_job(
                title=title,
                company=company,
                location=location,
                apply_link=link,
                source=feed_name,
                description=summary,
                date_posted=published
            ))
    except Exception:
        pass
    return out

# -----------------------------
# ATS Fetchers (safe/public)
# -----------------------------

def fetch_greenhouse(company_slug: str, label: str, limit: int):
    """
    https://boards-api.greenhouse.io/v1/boards/<company>/jobs
    """
    out = []
    try:
        url = f"https://boards-api.greenhouse.io/v1/boards/{company_slug}/jobs"
        r = requests.get(url, timeout=20)
        if r.ok:
            data = r.json()
            for j in (data.get("jobs") or [])[:limit]:
                offices = j.get("offices") or []
                loc = " / ".join([o.get("name","") for o in offices if o.get("name")]) \
                      or (j.get("location") or {}).get("name") \
                      or "Unknown"
                out.append(normalize_job(
                    title=j.get("title"),
                    company=label,
                    location=loc,
                    apply_link=j.get("absolute_url"),
                    source="Greenhouse",
                    description=j.get("content", ""),
                    date_posted=j.get("updated_at")
                ))
    except Exception:
        pass
    return out

def fetch_lever(company_slug: str, label: str, limit: int):
    """
    https://api.lever.co/v0/postings/<company>?mode=json
    """
    out = []
    try:
        url = f"https://api.lever.co/v0/postings/{company_slug}?mode=json"
        r = requests.get(url, timeout=20)
        if r.ok:
            data = r.json()
            for j in data[:limit]:
                loc = (j.get("categories") or {}).get("location") or "Unknown"
                desc = clean_html(j.get("description", ""))
                out.append(normalize_job(
                    title=j.get("text"),
                    company=label,
                    location=loc,
                    apply_link=j.get("hostedUrl") or j.get("applyUrl"),
                    source="Lever",
                    description=desc,
                    date_posted=j.get("createdAt")
                ))
    except Exception:
        pass
    return out

def fetch_smartrecruiters(company_slug: str, label: str, limit: int):
    """
    https://api.smartrecruiters.com/v1/companies/<company>/postings
    """
    out = []
    try:
        url = f"https://api.smartrecruiters.com/v1/companies/{company_slug}/postings"
        r = requests.get(url, timeout=20)
        if r.ok:
            data = r.json()
            postings = data.get("content") or []
            for j in postings[:limit]:
                loc = "Unknown"
                if j.get("location"):
                    loc = f"{j['location'].get('city','')}, {j['location'].get('country','')}".strip(", ").strip() or "Unknown"

                desc = ""
                jobAd = j.get("jobAd")
                if isinstance(jobAd, dict):
                    sections = jobAd.get("sections", {})
                    desc = sections.get("jobDescription", "") or ""

                out.append(normalize_job(
                    title=j.get("name"),
                    company=label,
                    location=loc,
                    apply_link=j.get("ref") or j.get("applyUrl") or j.get("url"),
                    source="SmartRecruiters",
                    description=desc,
                    date_posted=j.get("releasedDate")
                ))
    except Exception:
        pass
    return out

# ============================================================
# Filters
# ============================================================

# def apply_filters(jobs, tab, country_kw, remote_only, internship_only, fresher_only, visa_only, title_kw, location_kw):
#     out = []
#     for j in jobs:
#         title = (j.get("title") or "").lower()
#         desc = (j.get("description") or "").lower()
#         loc = (j.get("location") or "").lower()

#         # keyword filter
#         if (title_kw or location_kw) and not keyword_match(j, title_kw, location_kw):
#             continue

#         # Tabs
#         if tab == "india":
#             # allow India locations OR remote/anywhere jobs
#             if not is_india_location(loc):
#                 if "remote" not in loc and "anywhere" not in loc and "worldwide" not in loc:
#                     continue

#         if tab == "foreign" and is_india_location(loc):
#             continue

#         # Country filter (foreign)
#         if tab == "foreign" and country_kw and country_kw != "all":
#             keys = COUNTRY_SYNONYMS.get(country_kw, [country_kw])
#             if not any(k in loc for k in keys):
#                 continue


#         # Remote only
#         if remote_only and ("remote" not in loc and "remote" not in desc):
#             continue

#         # Internship only
#         if internship_only and ("intern" not in title and "intern" not in desc):
#             continue

#         # Fresher/Entry only
#         if fresher_only:
#             # If it's an internship, treat it as fresher-friendly even if "junior" isn't written
#             is_intern = ("intern" in title or "intern" in desc)
#             keys = ["fresher","entry level","entry-level","junior","graduate","trainee","new grad","new graduate","0-1","0 to 1"]
#             if not is_intern and not any(k in title or k in desc for k in keys):
#                 continue


#         # Visa only (foreign)
#         if tab == "foreign":
#             v = visa_signal(desc)
#             j["visa_sponsorship"] = v
#             if visa_only and v != "Likely":
#                 continue
#         else:
#             j["visa_sponsorship"] = None

#         out.append(j)
#     return out
# def apply_filters(jobs, tab, country_kw, remote_only, internship_only, fresher_only, visa_only, title_kw, location_kw):
#     out = []

#     # more tolerant keywords
#     INTERN_WORDS = ["intern", "internship", "co-op", "coop", "trainee", "apprentice"]
#     ENTRY_WORDS = [
#         "fresher", "entry level", "entry-level", "junior", "graduate", "new grad",
#         "new graduate", "trainee", "0-1", "0 to 1", "0–1", "graduate program", "graduate programme"
#     ]
#     REMOTE_WORDS = ["remote", "anywhere", "worldwide", "work from home", "wfh", "distributed"]

#     for j in jobs:
#         title = (j.get("title") or "").lower()
#         desc = (j.get("description") or "").lower()
#         loc = (j.get("location") or "").lower()

#         # keyword filter (only when user actually searches)
#         if (title_kw or location_kw) and not keyword_match(j, title_kw, location_kw):
#             continue

#         # Tabs
#         if tab == "india":
#             # allow India locations OR remote/anywhere jobs
#             if not is_india_location(loc):
#                 if not any(w in loc or w in desc for w in REMOTE_WORDS):
#                     continue

#         if tab == "foreign" and is_india_location(loc):
#             continue

#         # Country filter (foreign)
#         if tab == "foreign" and country_kw and country_kw != "all":
#             keys = COUNTRY_SYNONYMS.get(country_kw, [country_kw])
#             if not any(k in loc for k in keys):
#                 continue

#         # Remote only
#         if remote_only and not any(w in loc or w in desc for w in REMOTE_WORDS):
#             continue

#         # Internship only (accept internship/trainee/co-op terms)
#         if internship_only and not any(w in title or w in desc for w in INTERN_WORDS):
#             continue

#         # Fresher/Entry only
#         if fresher_only:
#             is_intern = any(w in title or w in desc for w in INTERN_WORDS)
#             if not is_intern and not any(w in title or w in desc for w in ENTRY_WORDS):
#                 continue

#         # Visa only (foreign)
#         if tab == "foreign":
#             v = visa_signal(desc)
#             j["visa_sponsorship"] = v
#             if visa_only and v != "Likely":
#                 continue
#         else:
#             j["visa_sponsorship"] = None

#         out.append(j)

#     return out

def apply_filters(jobs, tab, country_kw, remote_only, internship_only, fresher_only, visa_only,
                  title_kw, location_kw, strict=True):
    out = []

    INTERN_WORDS = ["intern", "internship", "co-op", "coop", "trainee", "apprentice"]
    ENTRY_WORDS = [
        "fresher", "entry level", "entry-level", "junior", "graduate", "new grad",
        "new graduate", "trainee", "0-1", "0 to 1", "0–1", "graduate program", "graduate programme"
    ]
    REMOTE_WORDS = ["remote", "anywhere", "worldwide", "work from home", "wfh", "distributed"]

    for j in jobs:
        title = (j.get("title") or "").lower()
        desc  = (j.get("description") or "").lower()
        loc   = (j.get("location") or "").lower()

        # Only apply keyword filter if user actually typed something (search mode)
        if strict and (title_kw or location_kw) and not keyword_match(j, title_kw, location_kw):
            continue

        # Tabs
        if tab == "india":
            if not is_india_location(loc):
                if not any(w in loc or w in desc for w in REMOTE_WORDS):
                    continue

        if tab == "foreign" and is_india_location(loc):
            continue

        # Country filter (foreign)
        if tab == "foreign" and country_kw and country_kw != "all":
            keys = COUNTRY_SYNONYMS.get(country_kw, [country_kw])
            if not any(k in loc for k in keys):
                continue

        # Remote only (keep this even for homepage, because user explicitly toggles it)
        if remote_only and not any(w in loc or w in desc for w in REMOTE_WORDS):
            continue

        # ✅ IMPORTANT: skip strict fresher/intern filters on homepage
        if strict:
            if internship_only and not any(w in title or w in desc for w in INTERN_WORDS):
                continue

            if fresher_only:
                is_intern = any(w in title or w in desc for w in INTERN_WORDS)
                if not is_intern and not any(w in title or w in desc for w in ENTRY_WORDS):
                    continue

        # Visa labeling (foreign)
        if tab == "foreign":
            v = visa_signal(desc)
            j["visa_sponsorship"] = v
            if visa_only and v != "Likely":
                continue
        else:
            j["visa_sponsorship"] = None

        out.append(j)

    return out



# ============================================================
# Daily Feed (Indeed-like)
# ============================================================

DAILY_KEYWORDS = [
    "software engineer intern",
    "python intern",
    "data analyst intern",
    "machine learning intern",
    "ai intern",
    "backend intern",
    "frontend intern",
    "full stack intern",
    "devops intern",
    "data engineer intern",
    "graduate software engineer",
    "junior python developer",
    "entry level data analyst",
    "research intern",
    "product analyst intern",
]

def pick_daily_queries(n=5):
    day_seed = int(datetime.utcnow().strftime("%Y%m%d"))
    chosen = []
    for i in range(n):
        idx = (day_seed + i * 7) % len(DAILY_KEYWORDS)
        chosen.append(DAILY_KEYWORDS[idx])
    return chosen

def score_job(j):
    t = (j.get("title","") or "").lower()
    s = 0
    if "intern" in t: s += 4
    if "graduate" in t: s += 3
    if "junior" in t or "entry" in t: s += 2
    if "remote" in (j.get("location","") or "").lower(): s += 1
    return s

def top_jobs(jobs, limit=15):
    return sorted(jobs, key=lambda x: score_job(x), reverse=True)[:limit]

# ============================================================
# Aggregation
# ============================================================

def gather_all_sources(query: str, title_kw: str, limit: int, tab: str, country_kw: str):
    jobs = []

    # Public endpoints
    jobs += fetch_remotive(query, limit=limit)
    jobs += fetch_arbeitnow(title_kw, limit=limit)

    # RSS feeds
    for f in RSS_FEEDS:
        jobs += fetch_rss(f["name"], f["url"], limit=limit)

    # Google Alerts feeds (your own)
    for f in GOOGLE_ALERTS_FEEDS:
        if f.get("url"):
            jobs += fetch_rss(f["name"], f["url"], limit=limit)

    # ATS
    for c in ATS_SOURCES.get("greenhouse", []):
        jobs += fetch_greenhouse(c["company"], c.get("label", c["company"]), limit=limit)
    for c in ATS_SOURCES.get("lever", []):
        jobs += fetch_lever(c["company"], c.get("label", c["company"]), limit=limit)
    for c in ATS_SOURCES.get("smartrecruiters", []):
        jobs += fetch_smartrecruiters(c["company"], c.get("label", c["company"]), limit=limit)

    # Government/public
    if tab == "foreign" and country_kw in ["all", "us", "usa", "united states", "america"]:
        jobs += fetch_usajobs(title_kw, limit=min(limit, 25))

    return dedupe(jobs)

# ============================================================
# Routes
# ============================================================

@app.route("/")
def home():
    return render_template("index.html")

@app.route("/api/jobs")
def api_jobs():
    title_kw = request.args.get("title", "").strip()
    location_kw = request.args.get("location", "").strip()
    tab = request.args.get("tab", "india").strip().lower()
    country_kw = request.args.get("country", "all").strip().lower()
    limit = int(request.args.get("limit", "30"))

    if not title_kw:
        return jsonify({"count": 0, "results": [], "error": "Job title is required."}), 400

    remote_only = request.args.get("remote_only", "false") == "true"
    internship_only = request.args.get("internship_only", "false") == "true"
    fresher_only = request.args.get("fresher_only", "true") == "true"
    visa_only = request.args.get("visa_only", "false") == "true"

    query = f"{title_kw} {location_kw}".strip()

    jobs = gather_all_sources(query, title_kw, limit, tab, country_kw)

    filtered = apply_filters(
        jobs, tab, country_kw,
        remote_only, internship_only, fresher_only, visa_only,
        title_kw, location_kw,
        strict=True
    )
    return jsonify({"count": len(filtered), "results": filtered[:limit]})

@app.route("/api/daily")
def api_daily():
    tab = request.args.get("tab", "india").strip().lower()
    country_kw = request.args.get("country", "all").strip().lower()
    visa_only = request.args.get("visa_only", "false") == "true"
    limit = int(request.args.get("limit", "15"))

    # Daily feed = fresher + intern always ON
    remote_only = False
    # internship_only = True
    # fresher_only = True
    internship_only = False
    fresher_only = False

    jobs = []
    queries = pick_daily_queries(n=5)
    per_query = max(10, limit)

    for q in queries:
        # Use query for Remotive, core keyword for Arbeitnow
        jobs += fetch_remotive(q, limit=per_query)
        jobs += fetch_arbeitnow(q.split()[0], limit=per_query)

    # RSS + Alerts
    for f in RSS_FEEDS:
        jobs += fetch_rss(f["name"], f["url"], limit=per_query)
    for f in GOOGLE_ALERTS_FEEDS:
        if f.get("url"):
            jobs += fetch_rss(f["name"], f["url"], limit=per_query)

    # ATS
    for c in ATS_SOURCES.get("greenhouse", []):
        jobs += fetch_greenhouse(c["company"], c.get("label", c["company"]), limit=per_query)
    for c in ATS_SOURCES.get("lever", []):
        jobs += fetch_lever(c["company"], c.get("label", c["company"]), limit=per_query)
    for c in ATS_SOURCES.get("smartrecruiters", []):
        jobs += fetch_smartrecruiters(c["company"], c.get("label", c["company"]), limit=per_query)

    # Govt/public
    if tab == "foreign" and country_kw in ["all", "us", "usa", "united states", "america"]:
        jobs += fetch_usajobs("intern OR graduate OR entry level", limit=min(per_query, 25))

    jobs = dedupe(jobs)

    filtered = apply_filters(
        jobs, tab, country_kw,
        remote_only, internship_only, fresher_only, visa_only,
        title_kw="", location_kw="",
        strict=False
    )
    seed = int(datetime.utcnow().strftime("%Y%m%d"))
    random.Random(seed).shuffle(filtered)


    top = top_jobs(filtered, limit=limit)
    return jsonify({"count": len(top), "results": top})

if __name__ == "__main__":
    app.run(debug=True, port=5000)
