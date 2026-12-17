#!/usr/bin/env python3
"""Build a resumable, local-only vector index for WikiMed and English Wikipedia leads."""
import datetime
import hashlib
import json
import math
import os
import pathlib
import re
import sqlite3
import struct
import subprocess
import sys
import time
import urllib.request
from html.parser import HTMLParser

ROOT = pathlib.Path("/mnt/argos-archive")
DB = ROOT / "vectors/offline-zim-vectors.sqlite.building"
FINAL = ROOT / "vectors/offline-zim-vectors.sqlite"
STATE = ROOT / "tmp/offline-zim-vector-build-state.json"
LOG = ROOT / "logs/offline-zim-vector-build.json"
MODEL = "nomic-embed-text:v1.5"
EMBED_URL = "http://127.0.0.1:11435/api/embed"
DIM = 768
L1_CAP = 40_000_000_000
TOTAL_CAP = 680_000_000_000
CHECKPOINT_ENTRIES = 8192
MAX_HTML = 1_000_000
MAX_LEAD = 10_000
WIKIMED_NAME = "wikipedia_en_medicine_nopic_2026-10.zim"
WIKIPEDIA_NAME = "wikipedia_en_all_maxi_2026-08.zim"
LICENSE = (
    "Wikimedia article text: CC BY-SA 4.0 and/or GFDL, or public domain "
    "where indicated by the article; attribution and source links are retained "
    "in the named Kiwix ZIM. Check the article's own notices."
)
WIKIPEDIA_NONARTICLE_NAMESPACES = {
    "media", "talk", "user", "user talk", "wikipedia", "wikipedia talk",
    "file", "file talk", "mediawiki", "mediawiki talk", "template",
    "template talk", "help", "help talk", "category", "category talk",
    "portal", "portal talk", "book", "book talk", "draft", "draft talk",
    "education program", "education program talk", "timedtext",
    "timedtext talk", "module", "module talk", "gadget", "gadget talk",
    "gadget definition", "gadget definition talk", "topic",
}

assert ROOT.is_mount(), "Archive mount check failed"
assert (ROOT / "models/ollama-store-argos-20261209/.argos-storage-id").is_file()
assert not FINAL.exists(), f"Refusing to overwrite completed vector index: {FINAL}"
assert (ROOT / "software/python-modules/sqlite-vec-0.1.9").is_dir()
assert (ROOT / "software/python-modules/libzim-4.1.0/python-with-libzim").is_file()
sys.path.insert(0, str(ROOT / "software/python-modules/sqlite-vec-0.1.9"))
sys.path.insert(0, str(ROOT / "software/python-modules/libzim-4.1.0"))
import sqlite_vec
from libzim.reader import Archive

WIKIMED = ROOT / "zim/wikipedia" / WIKIMED_NAME
WIKIPEDIA = ROOT / "zim/wikipedia" / WIKIPEDIA_NAME
assert WIKIMED.is_file() and WIKIPEDIA.is_file()

ROOT.joinpath("vectors").mkdir(exist_ok=True)
ROOT.joinpath("tmp").mkdir(exist_ok=True)
ROOT.joinpath("logs").mkdir(exist_ok=True)

def atomic_json(path, data):
    tmp = path.with_name(path.name + ".tmp")
    raw = (json.dumps(data, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(raw)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)

def du(path):
    return int(subprocess.check_output(
        ["du", "-sx", "-B1", str(path)], text=True
    ).split()[0])

def budget_check():
    layer1 = du(ROOT / "core") + du(ROOT / "vectors")
    df = subprocess.check_output(
        ["df", "-B1", "--output=used", str(ROOT)], text=True
    ).splitlines()[-1].strip()
    used = int(df)
    if layer1 > L1_CAP:
        raise RuntimeError(f"Layer 1 cap reached: {layer1} > {L1_CAP}")
    if used > TOTAL_CAP:
        raise RuntimeError(f"Operational total cap reached: {used} > {TOTAL_CAP}")
    return layer1, used

def normalize(text):
    text = text.replace("\x00", " ").replace("\u200b", "")
    text = re.sub(r"[ \t\r\f\v]+", " ", text)
    text = re.sub(r" *\n *", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()

class LeadOnlyComplete(Exception):
    """Stop parsing once the first section begins in lead-only mode."""


class WikiText(HTMLParser):
    """Read article text inside MediaWiki's main content; retain tables and lists."""
    VOID = {"br", "img", "meta", "link", "hr", "input", "source", "wbr"}
    BLOCK = {"p", "li", "h1", "h2", "h3", "h4", "tr", "blockquote"}
    SKIP_TAGS = {"script", "style", "noscript", "svg", "iframe", "nav", "footer", "header"}
    SKIP_CLASSES = {
        "mw-editsection", "reference", "references", "reflist", "navbox",
        "vertical-navbox", "toc", "metadata", "catlinks", "printfooter",
        "sistersitebox", "portal", "noprint",
    }

    def __init__(self, fallback=False, collect_body=True, stop_after_lead=False):
        super().__init__(convert_charrefs=True)
        self.fallback = fallback
        self.collect_body = collect_body
        self.stop_after_lead = stop_after_lead
        self.main_depth = 0
        self.skip = []
        self.lead_done = False
        self.body = []
        self.lead = []
        self.body_chars = 0
        self.lead_chars = 0

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        classes = set((attrs.get("class") or "").split())
        if self.skip:
            if tag not in self.VOID:
                self.skip.append(tag)
            return
        is_main = (
            tag == "div"
            and ("mw-parser-output" in classes or attrs.get("id") == "mw-content-text")
        )
        if self.main_depth == 0:
            if is_main or (self.fallback and tag == "body"):
                self.main_depth = 1
                return
            return
        if tag in self.SKIP_TAGS or classes.intersection(self.SKIP_CLASSES):
            if tag not in self.VOID:
                self.skip = [tag]
            return
        if tag == "div":
            self.main_depth += 1
        if tag == "h2":
            self.lead_done = True
            if self.stop_after_lead:
                raise LeadOnlyComplete()
        if tag in self.BLOCK:
            if self.collect_body:
                self.body.append("\n")
            if not self.lead_done:
                self.lead.append("\n")
        if tag == "br":
            if self.collect_body:
                self.body.append("\n")
            if not self.lead_done:
                self.lead.append("\n")

    def handle_endtag(self, tag):
        if self.skip:
            if tag in self.skip:
                index = len(self.skip) - 1 - self.skip[::-1].index(tag)
                self.skip = self.skip[:index]
            return
        if self.main_depth == 0:
            return
        if tag in self.BLOCK and self.collect_body:
            self.body.append("\n")
        if tag in self.BLOCK and not self.lead_done:
            self.lead.append("\n")
        if tag == "div":
            self.main_depth = max(0, self.main_depth - 1)

    def handle_data(self, data):
        if self.main_depth == 0 or self.skip or not data.strip():
            return
        if self.collect_body:
            remaining = MAX_HTML - self.body_chars
            if remaining > 0:
                piece = data[:remaining]
                self.body.append(piece)
                self.body_chars += len(piece)
        if not self.lead_done and self.lead_chars < MAX_LEAD:
            piece = data[:MAX_LEAD - self.lead_chars]
            self.lead.append(piece)
            self.lead_chars += len(piece)
            if self.stop_after_lead and self.lead_chars >= MAX_LEAD:
                raise LeadOnlyComplete()

def parse_article(raw, lead_only=False):
    low = raw[:10000].lower()
    if b"http-equiv=\"refresh\"" in low or b"http-equiv='refresh'" in low:
        return "", ""
    decoded = raw.decode("utf-8", "replace")
    fallback = "mw-parser-output" not in decoded[:200000]
    parser = WikiText(fallback=fallback, collect_body=not lead_only,
                      stop_after_lead=lead_only)
    try:
        parser.feed(decoded)
    except LeadOnlyComplete:
        pass
    return normalize("".join(parser.lead)), normalize("".join(parser.body))

def split_chunks(text, limit=2400, overlap=240, min_tail=180):
    text = normalize(text)
    chunks = []
    start = 0
    while start < len(text):
        end = min(len(text), start + limit)
        if end < len(text):
            boundary = text.rfind(" ", start + limit // 2, end)
            if boundary > start:
                end = boundary
        piece = text[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(text):
            break
        start = max(start + 1, end - overlap)
    if len(chunks) > 1 and len(chunks[-1]) < min_tail:
        chunks[-2] = (chunks[-2] + "\n" + chunks[-1]).strip()
        chunks.pop()
    return chunks

def embed(texts):
    # The archive-only Ollama runner otherwise defaults to a small CPU thread
    # count. Eight threads tested fastest on Toronado without affecting Live.
    payload = json.dumps({"model": MODEL, "input": texts,
                          "options": {"num_thread": 8}}).encode("utf-8")
    request = urllib.request.Request(
        EMBED_URL, data=payload,
        headers={"Content-Type": "application/json"}, method="POST"
    )
    start = time.monotonic()
    with urllib.request.urlopen(request, timeout=240) as response:
        data = json.loads(response.read())
    raw_vectors = data.get("embeddings", [])
    vectors = [{"embedding": v, "index": i} for i, v in enumerate(raw_vectors)]
    if len(vectors) != len(texts):
        raise RuntimeError(f"Embedding count mismatch: {len(vectors)} != {len(texts)}")
    result = []
    for item in vectors:
        v = item.get("embedding")
        if not isinstance(v, list) or len(v) != DIM or not all(math.isfinite(x) for x in v):
            raise RuntimeError("Invalid or non-finite local embedding")
        result.append(struct.pack("<768f", *v))
    usage = {"prompt_tokens": data.get("prompt_eval_count", 0)}
    return result, time.monotonic() - start, usage

if DB.exists():
    if not STATE.is_file():
        raise RuntimeError("Partial database exists without its state file; refusing to overwrite it")
    state = json.loads(STATE.read_text())
else:
    if STATE.exists():
        raise RuntimeError("Build state exists without its partial database; inspect before proceeding")
    state = {
        "schema_version": 1,
        "database": str(DB.relative_to(ROOT)),
        "model": MODEL,
        "wiki_medical_zim": WIKIMED_NAME,
        "wikipedia_zim": WIKIPEDIA_NAME,
        "completed_phases": [],
        "phase": "wikimed",
        "phase_last_title": "",
        "phase_last_path": "",
        "counts": {},
        "started_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    }
    atomic_json(STATE, state)

conn = sqlite3.connect(DB, timeout=120)
conn.execute("PRAGMA journal_mode=WAL")
conn.execute("PRAGMA synchronous=NORMAL")
conn.execute("PRAGMA temp_store=MEMORY")
conn.execute("PRAGMA cache_size=-262144")
conn.enable_load_extension(True)
sqlite_vec.load(conn)
conn.enable_load_extension(False)
version = conn.execute("SELECT vec_version()").fetchone()[0]
conn.execute("""
CREATE TABLE IF NOT EXISTS documents (
  id INTEGER PRIMARY KEY,
  doc_key TEXT NOT NULL UNIQUE,
  corpus TEXT NOT NULL,
  title TEXT NOT NULL,
  article_path TEXT NOT NULL,
  zim_path TEXT NOT NULL,
  content TEXT NOT NULL,
  license TEXT NOT NULL
)""")
conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS vectors USING vec0(embedding float[768])")
conn.execute("CREATE VIRTUAL TABLE IF NOT EXISTS wikipedia_bits USING vec0(embedding bit[768])")
conn.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
conn.execute("INSERT OR REPLACE INTO metadata VALUES ('schema_version','1')")
conn.execute("INSERT OR REPLACE INTO metadata VALUES ('vector_extension',?)", (version,))
conn.commit()

stats = state.setdefault("counts", {})
for key in ("wikimed_scanned", "wikimed_redirects", "wikimed_small", "wikimed_empty",
            "wikimed_chunks", "wikipedia_scanned", "wikipedia_redirects",
            "wikipedia_small", "wikipedia_empty", "wikipedia_indexed",
            "wikipedia_namespace_skipped"):
    stats.setdefault(key, 0)
stats.setdefault("embedding_seconds", 0.0)
stats.setdefault("embedding_prompt_tokens", 0)
last_checkpoint = time.monotonic()
since_commit = 0
pending = []
pending_chars = 0

def insert_pending(batch, vectors):
    inserted = 0
    for item, blob in zip(batch, vectors):
        cur = conn.execute(
            "INSERT OR IGNORE INTO documents(doc_key,corpus,title,article_path,zim_path,content,license) "
            "VALUES(?,?,?,?,?,?,?)",
            (item["doc_key"], item["corpus"], item["title"], item["article_path"],
             item["zim_path"], item["content"], item["license"])
        )
        if cur.rowcount:
            if item["corpus"] == "wikipedia":
                # A float32 vector needs 3,072 bytes. Sign-binarized Nomic vectors
                # use 96 bytes and keep every article lead inside Layer 1's cap.
                conn.execute(
                    "INSERT INTO wikipedia_bits(rowid,embedding) "
                    "VALUES(?,vec_quantize_binary(?))", (cur.lastrowid, blob)
                )
            else:
                conn.execute("INSERT INTO vectors(rowid,embedding) VALUES(?,?)", (cur.lastrowid, blob))
            inserted += 1
    return inserted

def flush_pending():
    global pending, pending_chars, since_commit
    if not pending:
        return 0
    texts = [x["embedding_text"] for x in pending]
    blobs, elapsed, usage = embed(texts)
    stats["embedding_seconds"] = round(stats.get("embedding_seconds", 0.0) + elapsed, 3)
    stats["embedding_prompt_tokens"] = stats.get("embedding_prompt_tokens", 0) + int(usage.get("prompt_tokens", 0))
    inserted = insert_pending(pending, blobs)
    since_commit += inserted
    pending = []
    pending_chars = 0
    return inserted

def append_record(record, max_count, max_chars):
    global pending, pending_chars
    size = len(record["embedding_text"])
    if pending and (len(pending) >= max_count or pending_chars + size > max_chars):
        flush_pending()
    pending.append(record)
    pending_chars += size

def checkpoint(phase, title, path, force=False):
    global since_commit, last_checkpoint
    if not force and since_commit < 2048:
        return
    flush_pending()
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    state["phase"] = phase
    state["phase_last_title"] = title
    state["phase_last_path"] = path
    state["counts"] = stats
    state["updated_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    layer1, used = budget_check()
    state["layer1_allocated_bytes"] = layer1
    state["filesystem_used_bytes"] = used
    atomic_json(STATE, state)
    since_commit = 0
    last_checkpoint = time.monotonic()
    total = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
    print(json.dumps({
        "phase": phase, "last_title": title[:120], "documents": total,
        "counts": stats, "layer1_bytes": layer1, "filesystem_used_bytes": used,
        "elapsed_since_start_s": round(time.monotonic() - start_time, 1),
    }, ensure_ascii=False), flush=True)

start_time = time.monotonic()

def process_zim(phase, path, zim_name, full_articles, batch_count, batch_chars):
    global since_commit
    archive = Archive(str(path))
    if not archive.has_title_index:
        raise RuntimeError(f"ZIM has no title index: {zim_name}")
    if not archive.has_fulltext_index:
        raise RuntimeError(f"ZIM has no full-text index: {zim_name}")
    conn.execute("INSERT OR REPLACE INTO metadata VALUES (?,?)", (phase + "_zim", zim_name))
    conn.execute("INSERT OR REPLACE INTO metadata VALUES (?,?)", (phase + "_zim_uuid", str(archive.uuid)))
    conn.execute("INSERT OR REPLACE INTO metadata VALUES (?,?)", (phase + "_article_entries", str(archive.article_count)))
    conn.commit()
    resume = state.get("phase") == phase and bool(state.get("phase_last_path"))
    resume_title = state.get("phase_last_title", "")
    resume_path = state.get("phase_last_path", "")
    resume_found = not resume
    scanned_this_run = 0
    phase_key = phase + "_scanned"
    for entry in archive.iter_by_title():
        if not resume_found:
            if entry.title == resume_title and entry.path == resume_path:
                resume_found = True
            continue
        scanned_this_run += 1
        stats[phase_key] = stats.get(phase_key, 0) + 1
        title, article_path = entry.title, entry.path
        prefix, sep, _ = title.partition(":")
        nonarticle_namespace = (
            phase == "wikipedia" and not full_articles and sep
            and prefix.strip().casefold() in WIKIPEDIA_NONARTICLE_NAMESPACES
        )
        if nonarticle_namespace:
            stats["wikipedia_namespace_skipped"] += 1
        elif entry.is_redirect:
            stats[phase + "_redirects"] += 1
        else:
            item = entry.get_item()
            if item.mimetype != "text/html" or item.size < 400:
                stats[phase + "_small"] += 1
            else:
                raw = bytes(item.content)
                lead, body = parse_article(raw, lead_only=not full_articles)
                if full_articles:
                    content = body
                    chunks = split_chunks(content)
                    if not chunks:
                        stats[phase + "_empty"] += 1
                    else:
                        for number, chunk in enumerate(chunks):
                            record = {
                                "doc_key": f"{phase}:{article_path}:{number}",
                                "corpus": phase,
                                "title": title,
                                "article_path": article_path,
                                "zim_path": str(path.relative_to(ROOT)),
                                "content": chunk,
                                "license": LICENSE,
                                "embedding_text": f"search_document: WikiMed medical article. Title: {title}\n\n{chunk}",
                            }
                            append_record(record, batch_count, batch_chars)
                            stats[phase + "_chunks"] += 1
                else:
                    if len(lead) < 24:
                        stats[phase + "_empty"] += 1
                    else:
                        lead = lead[:8000]
                        record = {
                            "doc_key": f"{phase}:{article_path}",
                            "corpus": phase,
                            "title": title,
                            "article_path": article_path,
                            "zim_path": str(path.relative_to(ROOT)),
                            "content": lead,
                            "license": LICENSE,
                            "embedding_text": f"search_document: English Wikipedia article lead. Title: {title}\n\n{lead}",
                        }
                        append_record(record, batch_count, batch_chars)
                        stats[phase + "_indexed"] += 1
        if scanned_this_run % CHECKPOINT_ENTRIES == 0:
            flush_pending()
            checkpoint(phase, title, article_path, force=True)
    if not resume_found:
        raise RuntimeError(f"Could not resume at saved {phase} article {resume_title!r} / {resume_path!r}")
    flush_pending()
    conn.commit()
    conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    state["completed_phases"] = sorted(set(state.get("completed_phases", []) + [phase]))
    state["phase"] = phase
    state["phase_last_title"] = ""
    state["phase_last_path"] = ""
    state["counts"] = stats
    state["updated_utc"] = datetime.datetime.now(datetime.timezone.utc).isoformat()
    layer1, used = budget_check()
    state["layer1_allocated_bytes"] = layer1
    state["filesystem_used_bytes"] = used
    atomic_json(STATE, state)
    print(json.dumps({
        "phase_complete": phase, "article_entries": archive.article_count,
        "counts": stats, "layer1_bytes": layer1, "filesystem_used_bytes": used
    }), flush=True)

current_l1, current_used = budget_check()
reserve = 16_000_000_000
assert current_l1 + reserve <= L1_CAP, {
    "layer1_current": current_l1, "reserve": reserve, "cap": L1_CAP
}
assert current_used + reserve <= TOTAL_CAP, {
    "filesystem_used": current_used, "reserve": reserve, "total_cap": TOTAL_CAP
}
print(json.dumps({
    "preflight": "ok", "sqlite_vec": version,
    "layer1_current": current_l1, "reserve": reserve, "layer1_cap": L1_CAP,
    "filesystem_used": current_used, "total_cap": TOTAL_CAP,
    "wikimed_bytes": WIKIMED.stat().st_size, "wikipedia_bytes": WIKIPEDIA.stat().st_size,
}), flush=True)

if "wikimed" not in state.get("completed_phases", []):
    process_zim("wikimed", WIKIMED, WIKIMED_NAME, True, 64, 80_000)
if "wikipedia" not in state.get("completed_phases", []):
    process_zim("wikipedia", WIKIPEDIA, WIKIPEDIA_NAME, False, 256, 120_000)

flush_pending()
conn.commit()
conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
check = conn.execute("PRAGMA integrity_check").fetchone()[0]
if check != "ok":
    raise RuntimeError(f"SQLite integrity_check: {check}")
docs = conn.execute("SELECT count(*) FROM documents").fetchone()[0]
per_corpus = dict(conn.execute("SELECT corpus,count(*) FROM documents GROUP BY corpus"))
conn.close()
for p in (pathlib.Path(str(DB) + "-wal"), pathlib.Path(str(DB) + "-shm")):
    if p.exists():
        p.unlink()
os.chmod(DB, 0o644)
os.replace(DB, FINAL)
layer1, used = budget_check()
digest = hashlib.sha256()
with FINAL.open("rb") as f:
    for block in iter(lambda: f.read(8 * 1024 * 1024), b""):
        digest.update(block)
result = {
    "status": "complete", "path": str(FINAL.relative_to(ROOT)),
    "bytes": FINAL.stat().st_size, "sha256": digest.hexdigest(),
    "documents": docs, "by_corpus": per_corpus, "counts": stats,
    "sqlite_vec": version, "embedding_model": MODEL,
    "local_endpoint": EMBED_URL, "filesystem_layer1_bytes": layer1,
    "filesystem_used_bytes": used, "started_utc": state.get("started_utc"),
    "completed_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "offline_constraints": {
        "embedding_endpoint_loopback_only": True,
        "cloud_fallback": "none",
        "wikipedia_license": LICENSE,
        "wiki_medical_zim": WIKIMED_NAME,
        "wikipedia_zim": WIKIPEDIA_NAME,
        "wikipedia_lead_vector_format": "768-dimension sign-binarized bit[768]; 96 bytes/vector; Hamming retrieval, then Kiwix full-text/article reading",
        "wikimed_vector_format": "float32[768]",
    },
}
atomic_json(LOG, result)
state["completed"] = result
state["phase"] = "complete"
state["updated_utc"] = result["completed_utc"]
atomic_json(STATE, state)
print(json.dumps(result, ensure_ascii=False), flush=True)
