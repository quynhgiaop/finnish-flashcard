"""Suomen Tuutori web app. Start with ./run.sh"""
import datetime
import hashlib
import json
import logging
import re
import sqlite3
import threading
import wave
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse
from piper import PiperVoice
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

import practice
import sources
import tutor

ROOT = Path(__file__).parent
DATA = ROOT / "data"
for folder in ("audio", "images"):
    (DATA / folder).mkdir(parents=True, exist_ok=True)

app = FastAPI()
app.include_router(practice.router)
# Only answer to local names, so other web sites cannot reach the app through DNS tricks.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

voice = None
voice_lock = threading.Lock()
build_lock = threading.Lock()


def db():
    con = sqlite3.connect(DATA / "words.db")
    con.execute("CREATE TABLE IF NOT EXISTS words (word TEXT PRIMARY KEY, day TEXT, card TEXT)")
    return con


def load(word):
    con = db()
    row = con.execute("SELECT day, card FROM words WHERE word=?", (word,)).fetchone()
    con.close()
    if not row:
        return None
    return {**json.loads(row[1]), "day": row[0]}


def save(card):
    day = card.pop("day", None) or datetime.date.today().isoformat()
    con = db()
    with con:
        con.execute("INSERT OR REPLACE INTO words VALUES (?,?,?)",
                    (card["word"], day, json.dumps(card, ensure_ascii=False)))
    con.close()
    card["day"] = day
    return card


def existing(word):
    card = load(word.strip().lower())
    if not card:
        raise HTTPException(404, "That word is not saved.")
    return card


def set_picture(card, index):
    """Downloads the picture at this position in the search results."""
    found = sources.pictures(card["picture_query"])
    if not found:
        card["picture"] = None
        return
    index %= len(found)
    pic = found[index]
    r = sources.fetch(pic["url"])
    name = hashlib.sha1(pic["url"].encode()).hexdigest()[:16] + ".img"
    (DATA / "images" / name).write_bytes(r.content)
    card["picture"] = {"file": name, "credit": pic["credit"], "page": pic["page"], "index": index}


class Word(BaseModel):
    word: str
    confirmed: bool = False


@app.post("/api/words")
def add(body: Word):
    word = " ".join(body.word.lower().split())
    if not re.fullmatch(r"[a-zåäöšž][a-zåäöšž' -]{0,59}", word):
        raise HTTPException(400, "Type one Finnish word (letters only).")
    with build_lock:
        card = load(word)
        if card:
            return {"card": card, "already": True}
        try:
            card = tutor.build(word, body.confirmed)
        except Exception as e:
            raise HTTPException(502, str(e))
        if "confirm" in card:
            return card
        try:
            set_picture(card, 0)
        except Exception:
            logging.exception("No picture for %s", word)
            card["picture"] = None  # the card is still useful without one
        return {"card": save(card)}


@app.get("/api/words")
def history():
    con = db()
    rows = con.execute("SELECT word, day, card FROM words ORDER BY day DESC, rowid DESC").fetchall()
    con.close()
    return [{"word": w, "day": d, "meaning": json.loads(c)["meaning"]} for w, d, c in rows]


@app.get("/api/words/{word}")
def one(word: str):
    return existing(word)


@app.post("/api/words/{word}/recheck")
def recheck(word: str, body: dict):
    card = existing(word)
    try:
        tutor.check(card)
    except Exception as e:
        raise HTTPException(502, str(e))
    card["doubted"] = datetime.date.today().isoformat()
    return save(card)


@app.post("/api/words/{word}/picture")
def next_picture(word: str, body: dict):
    card = existing(word)
    try:
        set_picture(card, (card.get("picture") or {}).get("index", -1) + 1)
    except Exception as e:
        raise HTTPException(502, str(e))
    return save(card)


@app.put("/api/words/{word}/picture")
async def own_picture(word: str, request: Request):
    card = existing(word)
    if request.headers.get("content-type") not in ("image/jpeg", "image/png", "image/gif", "image/webp"):
        raise HTTPException(400, "Choose a JPEG, PNG, GIF or WebP picture.")
    content = await request.body()
    if len(content) > 10_000_000:
        raise HTTPException(400, "The picture is over 10 MB.")
    name = hashlib.sha1(content).hexdigest()[:16] + ".img"
    (DATA / "images" / name).write_bytes(content)
    card["picture"] = {"file": name, "credit": "Your own picture", "page": None, "index": -1}
    return save(card)


class Edit(BaseModel):
    path: str
    value: str


@app.post("/api/words/{word}/edit")
def edit(word: str, edits: list[Edit]):
    card = existing(word)
    for e in edits:
        m = re.fullmatch(r"(meaning|gradation)|(rections|extra_examples|phrases|family|synonyms|spoken|sentences)"
                         r"\.(\d+)\.(pattern|explanation|example_fi|example_en|fi|en|spoken|standard)", e.path)
        if not m:
            raise HTTPException(400, "Unknown field.")
        if m[1]:
            card[m[1]] = e.value
            item_id = m[1]
        else:
            items, i = card[m[2]], int(m[3])
            if i >= len(items) or m[4] not in items[i]:
                raise HTTPException(400, "Unknown field.")
            items[i][m[4]] = e.value
            item_id = f"{m[2]}.{i}"
        card.setdefault("edited", [])
        if item_id not in card["edited"]:
            card["edited"].append(item_id)
        card["flags"].pop(item_id, None)
    return save(card)


@app.get("/api/audio")
def audio(text: str):
    global voice
    if not 0 < len(text) <= 300:
        raise HTTPException(400, "Nothing to say.")
    path = DATA / "audio" / (hashlib.sha1(text.encode()).hexdigest()[:16] + ".wav")
    with voice_lock:
        if not path.exists():
            voice = voice or PiperVoice.load(DATA / "voices" / "fi_FI-harri-medium.onnx")
            part = path.with_suffix(".part")
            with wave.open(str(part), "wb") as out:
                voice.synthesize_wav(text, out)
            part.rename(path)
    return FileResponse(path, media_type="audio/wav")


@app.get("/images/{name}")
def image(name: str):
    if not re.fullmatch(r"[0-9a-f]{16}\.img", name):
        raise HTTPException(404)
    path = DATA / "images" / name
    if not path.exists():
        raise HTTPException(404)
    head = path.read_bytes()[:12]
    kind = ("image/png" if head.startswith(b"\x89PNG") else "image/gif" if head.startswith(b"GIF")
            else "image/webp" if head[8:] == b"WEBP" else "image/jpeg")
    return FileResponse(path, media_type=kind, headers={"X-Content-Type-Options": "nosniff"})


@app.get("/")
def index():
    return FileResponse(ROOT / "index.html")
