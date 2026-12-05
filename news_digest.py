import os, re, json, html, datetime, pathlib
import feedparser, requests

# RSS feed list: onno feed add/remove korte paren. Kono feed na challe script skip kore dey.
FEEDS = {
    "BBC World": "http://feeds.bbci.co.uk/news/world/rss.xml",
    "Al Jazeera": "https://www.aljazeera.com/xml/rss/all.xml",
    "The Guardian": "https://www.theguardian.com/world/rss",
    "The Daily Star": "https://www.thedailystar.net/frontpage/rss.xml",
    "Dhaka Tribune": "https://www.dhakatribune.com/feed",
}
PER_FEED = 12
TOP_N = 10
API_KEY = os.environ["GEMINI_API_KEY"]
BASE = "https://generativelanguage.googleapis.com/v1beta"
HEADERS = {"x-goog-api-key": API_KEY, "Content-Type": "application/json"}


def clean(text):
    return html.unescape(re.sub(r"<[^>]+>", " ", text or "")).strip()[:300]


def fetch_items():
    items, seen = [], set()
    for source, url in FEEDS.items():
        try:
            feed = feedparser.parse(url)
            for e in feed.entries[:PER_FEED]:
                title = clean(e.get("title"))
                key = title.lower()
                if not title or key in seen:
                    continue
                seen.add(key)
                items.append({
                    "id": len(items),
                    "source": source,
                    "title": title,
                    "summary": clean(e.get("summary")),
                    "link": e.get("link", ""),
                })
        except Exception as ex:
            print(f"skip {source}: {ex}")
    return items


def candidate_models():
    """Google theke ekhon available flash model-er list ane, notun gulo age."""
    names = []
    forced = os.environ.get("GEMINI_MODEL")
    if forced:
        names.append(forced)
    try:
        r = requests.get(f"{BASE}/models", headers=HEADERS,
                         params={"pageSize": 100}, timeout=30)
        r.raise_for_status()
        found = []
        for m in r.json().get("models", []):
            n = m["name"].replace("models/", "")
            ok = "generateContent" in m.get("supportedGenerationMethods", [])
            bad = any(x in n for x in ("lite", "image", "tts", "live", "audio", "embedding", "thinking"))
            if ok and "flash" in n and not bad:
                found.append(n)
        names += sorted(found, reverse=True)
    except Exception as ex:
        print(f"model list paoa gelo na: {ex}")
    return names[:6]


def ask_gemini(prompt):
    last_error = None
    for model in candidate_models():
        try:
            r = requests.post(
                f"{BASE}/models/{model}:generateContent",
                headers=HEADERS,
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseMimeType": "application/json"},
                },
                timeout=120,
            )
            if r.status_code != 200:
                print(f"{model}: {r.status_code} {r.text[:200]}")
                last_error = f"{model}: {r.status_code}"
                continue
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            text = re.sub(r"^```(?:json)?|```$", "", text.strip()).strip()
            print(f"model used: {model}")
            return json.loads(text)
        except Exception as ex:
            print(f"{model}: {ex}")
            last_error = str(ex)
    raise RuntimeError(f"kono model kaj korlo na. last error: {last_error}")


def analyse(items):
    listing = "\n".join(
        f"[{i['id']}] ({i['source']}) {i['title']} - {i['summary']}" for i in items
    )
    prompt = f"""Tumi ekjon news analyst. Niche aajker khobor er list. Tar moddhe theke bishher shobcheye important {TOP_N} ta khobor bachho (Bangladesh ar bishho dutoi mathay rakho).
Proti khobor er jonno shohoj Bangla-y likho. Shudhu JSON array return koro, onno kichu na. Proti item er format:
{{"id": <list er number>, "headline": "...", "summary": "1-2 line er summary", "why_important": "keno important, 1 line", "category": "rajniti/orthoniti/projukti/bishho/onno"}}

Khobor:
{listing}"""
    return ask_gemini(prompt)


def render(picks, items, date_str):
    by_id = {i["id"]: i for i in items}
    cards = []
    for p in picks:
        src = by_id.get(p.get("id"), {})
        cards.append(f"""
<article>
  <span class="tag">{html.escape(str(p.get('category','')))}</span>
  <h2>{html.escape(p.get('headline',''))}</h2>
  <p>{html.escape(p.get('summary',''))}</p>
  <p class="why"><b>Keno important:</b> {html.escape(p.get('why_important',''))}</p>
  <a href="{html.escape(src.get('link',''))}" target="_blank" rel="noopener">Source: {html.escape(src.get('source',''))} →</a>
</article>""")
    return f"""<!doctype html>
<html lang="bn"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Daily News Digest - {date_str}</title>
<style>
body{{font-family:system-ui,sans-serif;max-width:720px;margin:0 auto;padding:16px;background:#fafafa;color:#222}}
article{{background:#fff;border:1px solid #e3e3e3;border-radius:12px;padding:16px;margin:14px 0}}
h1{{font-size:1.4rem}} h2{{font-size:1.1rem;margin:8px 0}}
.tag{{font-size:.75rem;background:#eef;padding:2px 8px;border-radius:99px}}
.why{{color:#555}} a{{color:#0a58ca}}
@media(prefers-color-scheme:dark){{body{{background:#111;color:#eee}}article{{background:#1b1b1b;border-color:#333}}.why{{color:#aaa}}.tag{{background:#2a2a4a}}a{{color:#8ab4ff}}}}
</style></head><body>
<h1>Daily News Digest - {date_str}</h1>
<p><a href="archive/">Purono digest gulo</a></p>
{''.join(cards)}
<p style="font-size:.8rem;color:#888">AI diye toiri summary. Purono khobor er jonno source link e jan.</p>
</body></html>"""


def main():
    today = datetime.date.today().isoformat()
    items = fetch_items()
    print(f"{len(items)} items fetched")
    picks = analyse(items)
    page = render(picks, items, today)

    docs = pathlib.Path("docs")
    (docs / "archive").mkdir(parents=True, exist_ok=True)
    (docs / "index.html").write_text(page, encoding="utf-8")
    (docs / "archive" / f"{today}.html").write_text(page, encoding="utf-8")

    links = sorted(p.stem for p in (docs / "archive").glob("20*.html"))[::-1]
    index = "<!doctype html><meta charset='utf-8'><title>Archive</title><h1>Archive</h1><ul>" + "".join(
        f"<li><a href='{d}.html'>{d}</a></li>" for d in links) + "</ul><a href='../'>Aajker digest</a>"
    (docs / "archive" / "index.html").write_text(index, encoding="utf-8")


if __name__ == "__main__":
    main()
