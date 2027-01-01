"""Outside sources: Wiktionary, Tatoeba and Wikimedia Commons."""
import re
import time
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup

http = httpx.Client(headers={"User-Agent": "SuomenTuutori/0.1 (personal study app)"},
                    timeout=30, follow_redirects=True)

WORD_CLASSES = ("Noun", "Verb", "Adjective", "Adverb", "Pronoun", "Numeral", "Postposition",
                "Preposition", "Conjunction", "Interjection", "Particle", "Phrase", "Proper_noun")


def clean(text):
    return re.sub(r"\s+", " ", text).strip()


def wiktionary(word):
    url = f"https://en.wiktionary.org/wiki/{quote(word.replace(' ', '_'))}#Finnish"
    result = {"found": False, "url": url, "classes": [], "definitions": [], "tables": [],
              "synonyms": [], "family": [], "form_of": None}
    r = http.get("https://en.wiktionary.org/api/rest_v1/page/html/" + quote(word.replace(" ", "_"), safe=""))
    if r.status_code == 404:
        return result
    r.raise_for_status()
    heading = BeautifulSoup(r.text, "html.parser").find("h2", id="Finnish")
    if not heading:
        return result
    section = heading.parent
    result["found"] = True
    for junk in section.select("sup, style, .mw-editsection, .citation-whole, ul.wikt-quote-container"):
        junk.decompose()

    lemmas, plain = [], 0
    for h in section.find_all(["h3", "h4", "h5"]):
        kind = re.sub(r"_\d+$", "", h.get("id", ""))
        part = h.parent
        if kind in WORD_CLASSES:
            result["classes"].append(kind.replace("_", " ").lower())
            ol = part.find("ol", recursive=False)
            for li in ol.find_all("li", recursive=False) if ol else []:
                link = li.select_one(".form-of-definition-link a")
                if link:
                    lemmas.append(link.get_text().split("#")[0])
                else:
                    plain += 1
                for syn in li.select(".synonym a"):
                    result["synonyms"].append(syn.get_text())
                for extra in li.find_all(["ul", "dl", "ol"]):
                    extra.decompose()
                text = clean(li.get_text(""))
                if text:
                    result["definitions"].append(text)
        elif kind in ("Synonyms", "Derived_terms", "Related_terms"):
            key = "synonyms" if kind == "Synonyms" else "family"
            result[key] += [a.get_text() for a in part.select("li a") if a.get_text().strip()]
    if lemmas and not plain and lemmas[0] != word:
        result["form_of"] = lemmas[0]

    for table in section.select("table.inflection-table"):
        if table.find_parent("table", class_="inflection-table"):
            continue
        rows = []
        for tr in table.find_all("tr"):
            if tr.find_parent("table") is not table or tr.find("table"):
                continue
            cells = [{"h": c.name == "th", "t": clean(c.get_text(" ")),
                      "c": int(c.get("colspan", 1)), "r": int(c.get("rowspan", 1))}
                     for c in tr.find_all(["th", "td"], recursive=False)]
            if cells:
                rows.append(cells)
        if rows:
            result["tables"].append(rows)
    result["synonyms"] = list(dict.fromkeys(result["synonyms"]))[:15]
    result["family"] = list(dict.fromkeys(result["family"]))[:40]
    return result


def forms_of(word, tables):
    forms = [word]
    for rows in tables:
        for row in rows:
            forms += [c["t"] for c in row if not c["h"] and re.fullmatch(r"[a-zåäö-]{3,}", c["t"])]
    return list(dict.fromkeys(forms))[:14]


def tatoeba(forms):
    """Sentences by self-declared native speakers that contain one of the forms."""
    query = "|".join("=" + f for f in forms)
    found = {}
    # Translated sentences first, then any others to fill up.
    for extra in ({"trans:lang": "eng"}, {}):
        r = http.get("https://api.tatoeba.org/unstable/sentences",
                     params={"lang": "fin", "q": query, "is_native": "yes", "sort": "relevance",
                             "limit": 40, "showtrans:lang": "eng", **extra})
        r.raise_for_status()
        for s in r.json()["data"]:
            english = sorted(s.get("translations", []), key=lambda t: not t.get("is_direct"))
            found.setdefault(s["id"], {"id": s["id"], "fi": s["text"], "author": s.get("owner"),
                                       "en": english[0]["text"] if english else None})
        if len(found) >= 25:
            break
    return list(found.values())[:40]


def fetch(url, **kwargs):
    """GET with retries, as Wikimedia sometimes asks clients to slow down."""
    for wait in (2, 5, None):
        r = http.get(url, **kwargs)
        if r.status_code not in (429, 503) or wait is None:
            r.raise_for_status()
            return r
        time.sleep(wait)


def pictures(query):
    """Searches Commons, dropping leading words until something is found."""
    words = query.split()
    for start in range(len(words)):
        found = search_pictures(" ".join(words[start:]))
        if found:
            return found
    return []


def search_pictures(query):
    r = fetch("https://commons.wikimedia.org/w/api.php", params={
        "action": "query", "format": "json", "generator": "search", "gsrnamespace": 6,
        "gsrsearch": f"{query} filetype:bitmap", "gsrlimit": 8, "prop": "imageinfo",
        "iiprop": "url|extmetadata|mime", "iiurlwidth": 500})
    pages = sorted(r.json().get("query", {}).get("pages", {}).values(), key=lambda p: p["index"])
    out = []
    for p in pages:
        info = p["imageinfo"][0]
        meta = info.get("extmetadata", {})
        artist = BeautifulSoup(meta.get("Artist", {}).get("value", ""), "html.parser").get_text()
        if info.get("thumburl") and info.get("mime") in ("image/jpeg", "image/png"):
            out.append({"url": info["thumburl"], "page": info["descriptionurl"],
                        "credit": f"{clean(artist) or 'Unknown author'}, "
                                  f"{meta.get('LicenseShortName', {}).get('value', 'see source')}"})
    return out
