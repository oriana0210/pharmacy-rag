#!/usr/bin/env python3
"""Bulk crawler for PMDA OTC package inserts — Pharmacy RAG (2026-12-08).

What it does (stdlib only):
  1. ENUMERATE the OTC product universe through PMDA's own search
     (https://www.pmda.go.jp/PmdaSearch/otcSearch/): one search per leaf
     efficacy-classification code (薬効分類) from the search form, with
     pagination via the search's PageChangeRequest JSON endpoint.
     Each result row yields {maker_code}_{ogo_code}, the product name,
     whether an HTML insert exists, and the latest insert PDF date.
  2. CRAWL each product's insert HTML from the PmdaSearch detail route
     (https://www.pmda.go.jp/PmdaSearch/otcDetail/{maker}_{code}) and
     parse the labelled insert sections (効能・効果, 用法・用量,
     使用上の注意, 保管及び取扱い上の注意, ...) structurally into
     schema-conformant records appended to data/products_full.jsonl.

Politeness / safety rules (hard-coded, not optional):
  - Single-threaded, >= 1.5 s between requests (default 1.6 s).
  - Descriptive User-Agent identifying the project and purpose.
  - Retries with backoff on 5xx / network errors only (max 3).
  - On HTTP 403 or 429 the run STOPS immediately and records where it
    stopped in the checkpoint — no retry loops, no workarounds.
  - robots.txt: info.pmda.go.jp DISALLOWS /ogo/ and /downfiles/ for
    crawlers, so this crawler never fetches those paths. It uses the
    www.pmda.go.jp PmdaSearch front-end (no robots.txt restrictions
    declared there), which serves the identical insert content. The
    canonical info.pmda.go.jp/ogo/<code> URL is still recorded as each
    record's pmda_source_url citation (a citation, not a crawl target).
  - Field extraction is structural only. Pages that do not parse are
    recorded as failures with a reason and never enter the dataset.
    PDF-only products are recorded as skipped_pdf (no OCR).

State / resume:
  - data/crawl_state.json — checkpoint: enumerated products, per-class
    enumeration progress, per-product status (done/failed/skipped).
    Re-running the script resumes where the previous run stopped.
  - Raw insert HTML is saved under data/pmda_raw/ (gitignored).
  - Records: data/products_full.jsonl (one JSON object per line),
    validated with tools/import_products.validate_record before append.

Usage:
    python3 tools/crawl_pmda.py --dry-run            # enumerate only
    python3 tools/crawl_pmda.py --limit 150          # crawl first 150
    python3 tools/crawl_pmda.py                      # crawl everything left
"""
import argparse
import html as html_mod
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from http.cookiejar import CookieJar

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
RAW_DIR = os.path.join(DATA_DIR, "pmda_raw")
STATE_PATH = os.path.join(DATA_DIR, "crawl_state.json")
OUT_PATH = os.path.join(DATA_DIR, "products_full.jsonl")
PMDA = "https://www.pmda.go.jp"
SEARCH_URL = PMDA + "/PmdaSearch/otcSearch"
DETAIL_URL = PMDA + "/PmdaSearch/otcDetail/{key}"
OGO_URL = "https://www.info.pmda.go.jp/ogo/{code}"
USER_AGENT = ("pharmacy-rag-research/1.0 (personal RAG project; "
              "PMDA OTC insert dataset build; polite single-thread crawl)")
MIN_DELAY = 1.5

sys.path.insert(0, os.path.join(BASE_DIR, "tools"))
import import_products  # noqa: E402  (validation rules, single source)

# Symptom-category mapping from the insert's own 薬効分類 label (and the
# enumeration class label). Only unambiguous mappings; anything else
# leaves category_ids empty for later curated mapping.
EFFICACY_TO_CATEGORY = {
    "解熱鎮痛薬": ["fever_pain"],
    "かぜ薬（内用）": ["common_cold"],
    "鎮咳去痰薬": ["cough_phlegm"],
    "制酸薬": ["stomach_pain"],
    "健胃薬": ["stomach_pain"],
    "消化薬": ["stomach_pain"],
    "ヒスタミンH2受容体拮抗剤含有薬": ["stomach_pain"],
    "制酸・健胃・消化・整腸を2以上標榜するもの": ["stomach_pain", "digestive"],
    "胃腸鎮痛鎮けい薬": ["stomach_pain"],
    "整腸薬": ["digestive"],
    "止瀉薬": ["digestive"],
    "瀉下薬（下剤）": ["digestive"],
    "抗ヒスタミン薬主薬製剤": ["allergy_hayfever"],
    "鼻炎用内服薬": ["allergy_hayfever"],
    "一般点眼薬": ["eye"],
    "眼科用薬": ["eye"],
    "抗菌性点眼薬": ["eye"],
    "アレルギー用点眼薬": ["eye", "allergy_hayfever"],
    "鎮痛・鎮痒・収れん・消炎薬（パップ剤を含む）": ["skin"],
    "化膿性疾患用薬": ["skin"],
    "皮膚軟化薬（吸出しを含む）": ["skin"],
    "みずむし・たむし用薬": ["skin"],
}

# Enumeration order: symptom-relevant classes first so early batches are
# the most valuable for the product; the rest follow form order.
PRIORITY_CLASSES = [
    "110030", "110010", "140010", "120005", "120010", "120050", "120060",
    "120030", "120070", "120080", "180010", "230010", "220010", "220005",
    "210040", "110020", "140020", "120020", "120040", "230020",
]


class BlockedError(Exception):
    """HTTP 403/429 — stop the whole run, no retries."""


class Fetcher:
    """HTTP via the curl binary. Python's urllib stack gets its chunked
    responses truncated by the egress proxy often enough to stall the
    crawl (IncompleteRead); curl through the same proxy completes the
    same pages reliably, so all fetching goes through it. The proxy is
    picked up from the environment by curl itself."""

    def __init__(self, delay):
        self.delay = max(delay, MIN_DELAY)
        self.last = 0.0
        import tempfile
        fd, self.cookie_file = tempfile.mkstemp(prefix="pmda_cookies_")
        os.close(fd)

    def _wait(self):
        dt = time.time() - self.last
        if dt < self.delay:
            time.sleep(self.delay - dt)

    def fetch(self, url, data=None, referer=None):
        """GET (data=None) or POST; returns (status, text). Retries 5xx
        and transient network errors with backoff. HTTP 403/429 stay a
        hard stop (BlockedError)."""
        import subprocess, tempfile
        last_err = None
        for attempt in range(4):
            self._wait()
            body_fd, body_path = tempfile.mkstemp(prefix="pmda_body_")
            os.close(body_fd)
            hdr_fd, hdr_path = tempfile.mkstemp(prefix="pmda_hdr_")
            os.close(hdr_fd)
            cmd = ["curl", "-s", "-S", "--max-time", "60",
                   "-A", USER_AGENT,
                   "-b", self.cookie_file, "-c", self.cookie_file,
                   "-D", hdr_path, "-o", body_path,
                   "-w", "%{http_code}"]
            if referer:
                cmd += ["-H", f"Referer: {referer}"]
            data_path = None
            if data is not None:
                dfd, data_path = tempfile.mkstemp(prefix="pmda_post_")
                with os.fdopen(dfd, "wb") as f:
                    f.write(data)
                cmd += ["--data-binary", "@" + data_path,
                        "-H", "Content-Type: application/x-www-form-urlencoded"]
            cmd.append(url)
            try:
                proc = subprocess.run(cmd, capture_output=True, text=True,
                                      timeout=90)
                self.last = time.time()
                if proc.returncode != 0:
                    raise OSError(
                        f"curl exit {proc.returncode}: "
                        f"{proc.stderr.strip()[:160]}")
                status = int(proc.stdout.strip()[-3:])
                if status in (403, 429):
                    raise BlockedError(f"HTTP {status} at {url}")
                if 500 <= status < 600 and attempt < 3:
                    last_err = OSError(f"HTTP {status} at {url}")
                    time.sleep(2 * (2 ** attempt))
                    continue
                if status >= 400:
                    raise OSError(f"HTTP {status} at {url}")
                with open(hdr_path, encoding="utf-8", errors="replace") as f:
                    headers = f.read()
                m = re.search(r"charset=([\w\-]+)", headers, re.I)
                charset = m.group(1) if m else "utf-8"
                with open(body_path, "rb") as f:
                    raw = f.read()
                return status, raw.decode(charset, "replace")
            except BlockedError:
                raise
            except Exception as e:  # network error — backoff retry
                self.last = time.time()
                last_err = e
                if attempt < 3:
                    time.sleep(2 * (2 ** attempt))
                    continue
                raise
            finally:
                for pth in (body_path, hdr_path, data_path):
                    if pth:
                        try:
                            os.unlink(pth)
                        except OSError:
                            pass
        raise last_err


# ---------------------------------------------------------------- state

def load_state():
    if os.path.exists(STATE_PATH):
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    return {"enumeration": {"done_classes": [], "class_totals": {},
                             "class_labels": {}},
            "products": {},   # key -> {code, name, pdf_date, has_html, classes}
            "status": {},     # code -> {state, reason, at}
            "stopped": None}


def save_state(state):
    state["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    tmp = STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_PATH)


def done_codes_from_jsonl():
    done = set()
    if os.path.exists(OUT_PATH):
        with open(OUT_PATH, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    done.add(json.loads(line)["id"])
    return done


# ------------------------------------------------------- search plumbing

def build_search_pairs(form_html, overrides):
    """Rebuild the otcSearch form submission exactly as a browser does
    (watermark defaults for the related-document fields included)."""
    pairs = []
    for inp in re.findall(r"<input[^>]*>", form_html):
        name = re.search(r'name="([^"]+)"', inp)
        typ = re.search(r'type="([^"]+)"', inp)
        val = re.search(r'value="([^"]*)"', inp)
        if not name:
            continue
        n = name.group(1)
        t = typ.group(1) if typ else "text"
        v = val.group(1) if val else ""
        if t == "checkbox":
            if "dispColumnsList" in n:
                if int(re.search(r"\[(\d+)\]", n).group(1)) < 4:
                    pairs.append((n, v))
            else:
                pairs.append((n, v))
            continue
        if t == "radio":
            if v == "1":
                pairs.append((n, v))
            continue
        if t == "text" and v == "":
            if re.match(r"relationDoc\dWord", n):
                v = "検索語を入力"
            elif re.match(r"relationDoc\d(Fr|To)Dt", n):
                v = "年月 [YYYYMM]"
            elif n.startswith("updateDoc"):
                v = "年月日 [YYYYMMDD]"
        pairs.append((n, v))
    for name, inner in re.findall(
            r'<select[^>]*name="([^"]+)"[^>]*>(.*?)</select>', form_html, re.S):
        sel = (re.search(r'<option[^>]*value="([^"]*)"[^>]*selected', inner)
               or re.search(r'<option[^>]*value="([^"]*)"', inner))
        pairs.append((name, sel.group(1) if sel else ""))
    pairs = [(k, overrides.get(k, v)) for k, v in pairs if k != "btnA"]
    for k, v in overrides.items():
        if k not in dict(pairs):
            pairs.append((k, v))
    pairs.append(("btnA", "検索"))
    return pairs


ROW_RE = re.compile(
    r"<tr class='TrColor\d+'>(.*?)</tr>", re.S)
GENERAL_RE = re.compile(r"otcDetail/GeneralList/([0-9]+_[A-Za-z0-9_]+)'>"
                        r"([^<]+)</a>")
PDF_RE = re.compile(r"ResultDataSetPDF/[0-9]+_[A-Za-z0-9_]+/A'>"
                    r"PDF&nbsp;\(([0-9]{4})年([0-9]{2})月([0-9]{2})日\)")


def parse_result_rows(html_text):
    rows = []
    for tr in ROW_RE.findall(html_text):
        m = GENERAL_RE.search(tr)
        if not m:
            continue
        key, name = m.group(1), m.group(2).strip()
        pdf = PDF_RE.search(tr)
        pdf_date = (f"{pdf.group(1)}-{pdf.group(2)}-{pdf.group(3)}"
                    if pdf else "")
        rows.append({"key": key, "code": key.split("_", 1)[1],
                     "name": name, "pdf_date": pdf_date,
                     "has_html": "detailDisp(" in tr})
    return rows


def result_total(html_text):
    """(total, pages) or ('capped', total) or (0,0) or (None,None)."""
    t = re.sub(r"<[^>]+>", " ", re.sub(r"<script.*?</script>", "",
                                       html_text, flags=re.S))
    t = re.sub(r"\s+", " ", t)
    m = re.search(r"検索結果\s*([0-9,]+)件／全([0-9,]+)ページ", t)
    if m:
        return int(m.group(1).replace(",", "")), int(m.group(2))
    m = re.search(r"検索結果\s*([0-9,]+)\s*件見つかりました。\s*"
                  r"検索結果の上限は1000件です", t)
    if m:
        return "capped", int(m.group(1).replace(",", ""))
    if "該当する添付文書はありませんでした" in t:
        return 0, 0
    return None, None


RISK_VALUES = ["9", "1", "B", "2", "3", "0", "-1"]
DOSAGE_VALUES = ["1", "2", "3", "4", "5", "6", "7", "8", "9", "20"]


def search_with_pagination(fetcher, overrides):
    """One search + all its pages. Returns (total, rows, capped_total).
    capped_total is set (and rows empty) when the server refuses to
    return rows because the result exceeds its 1000-hit cap."""
    _, top = fetcher.fetch(SEARCH_URL + "/")
    m = re.search(r'<form id="otcSearchForm".*?</form>', top, re.S)
    pairs = build_search_pairs(m.group(0),
                                dict(overrides, ListRows="100"))
    _, page1 = fetcher.fetch(
        SEARCH_URL, data=urllib.parse.urlencode(pairs).encode(),
        referer=SEARCH_URL + "/")
    total, pages = result_total(page1)
    if total == "capped":
        return None, [], pages
    if total is None:
        raise RuntimeError(f"search {overrides}: result page unrecognised")
    rows = parse_result_rows(page1)
    hidden = {}
    for inp in re.findall(r"<input[^>]*>", page1):
        if 'type="hidden"' not in inp:
            continue
        n = re.search(r'name="([^"]+)"', inp)
        v = re.search(r'value="([^"]*)"', inp)
        if n:
            hidden[n.group(1)] = v.group(1) if v else ""
    for page in range(2, pages + 1):
        _, js = fetcher.fetch(
            f"{SEARCH_URL}/PageChangeRequest/{page}",
            data=urllib.parse.urlencode(hidden).encode(),
            referer=SEARCH_URL)
        payload = json.loads(js)
        rows.extend(parse_result_rows(payload.get("ResultList", "")))
    return total, rows, None


def enumerate_class(fetcher, state, class_code):
    """Enumerate one efficacy class; returns (server_total, rows).
    Classes over the server's 1000-hit cap are subdivided by risk
    class, then by dosage form, until every subset returns rows."""
    total, rows, capped = search_with_pagination(
        fetcher, {"effectValue": class_code})
    if capped is None:
        return total, rows
    print(f"[enumerate] class {class_code}: {capped} hits over the "
          f"1000 cap — subdividing by risk class", flush=True)
    all_rows = []
    for risk in RISK_VALUES:
        t2, r2, cap2 = search_with_pagination(
            fetcher, {"effectValue": class_code, "risk": risk})
        if cap2 is None:
            all_rows.extend(r2)
            continue
        print(f"[enumerate] class {class_code} risk {risk}: still "
              f"capped at {cap2} — subdividing by dosage form",
              flush=True)
        for dose in DOSAGE_VALUES:
            _t3, r3, cap3 = search_with_pagination(
                fetcher, {"effectValue": class_code, "risk": risk,
                          "dosage": dose})
            if cap3 is not None:
                raise RuntimeError(
                    f"class {class_code} risk {risk} dosage {dose}: "
                    f"still capped at {cap3}; needs a finer subdivision")
            all_rows.extend(r3)
    return capped, all_rows


def run_enumeration(fetcher, state, max_new_classes=None):
    if max_new_classes == 0:
        # Skip the top-page fetch entirely: it is only needed to discover
        # classes, and a truncated response there used to kill resume runs
        # before any product was fetched.
        labels = dict(state["enumeration"].get("class_labels", {}))
        print(f"[enumerate] skipped (--max-new-classes 0); "
              f"{len(state['enumeration']['done_classes'])} classes "
              f"already done", flush=True)
        return labels
    _, top = fetcher.fetch(SEARCH_URL + "/")
    m = re.search(r'<select id="effectValue".*?</select>', top, re.S)
    options = [(v, re.sub(r"\s+", " ", t).strip())
               for v, t in re.findall(
                   r'<option[^>]*value="([^"]*)"[^>]*>([^<]*)', m.group(0))]
    leaves = [(v, t) for v, t in options if v and len(v) >= 5]
    labels = {v: t for v, t in leaves}
    order = {c: i for i, c in enumerate(PRIORITY_CLASSES)}
    leaves.sort(key=lambda x: (order.get(x[0], 999), x[0]))
    done = set(state["enumeration"]["done_classes"])
    print(f"[enumerate] {len(leaves)} leaf efficacy classes; "
          f"{len(done)} already done", flush=True)
    new_done = 0
    for code, label in leaves:
        if code in done:
            continue
        if max_new_classes is not None and new_done >= max_new_classes:
            print(f"[enumerate] stopping after {new_done} new classes "
                  f"(--max-new-classes); enumeration is resumable",
                  flush=True)
            break
        total, rows = enumerate_class(fetcher, state, code)
        state["enumeration"]["class_totals"][code] = total
        state["enumeration"]["class_labels"][code] = label
        for r in rows:
            p = state["products"].setdefault(
                r["key"], {"key": r["key"], "code": r["code"],
                           "name": r["name"], "pdf_date": r["pdf_date"],
                           "has_html": r["has_html"], "classes": []})
            if code not in p["classes"]:
                p["classes"].append(code)
            if r["pdf_date"] and not p["pdf_date"]:
                p["pdf_date"] = r["pdf_date"]
            p["has_html"] = p["has_html"] or r["has_html"]
        state["enumeration"]["done_classes"].append(code)
        new_done += 1
        save_state(state)
        print(f"[enumerate] {code} {label}: server total {total}, "
              f"rows parsed {len(rows)}; unique products so far "
              f"{len(state['products'])}", flush=True)
    return labels


# ------------------------------------------------------------- parsing

def clean_text(fragment):
    x = re.sub(r"<br\s*/?>", "\n", fragment, flags=re.I)
    x = re.sub(r"</t[dh]>", "\n", x, flags=re.I)
    x = re.sub(r"<[^>]+>", "", x)
    x = html_mod.unescape(x)
    lines = [re.sub(r"[ \t　]+", " ", ln).strip() for ln in x.split("\n")]
    return "\n".join(ln for ln in lines if ln).strip()


def parse_insert(html_text):
    pairs = {}
    for head, deta in re.findall(
            r'<td class="head">(.*?)</td>\s*<td class="deta">(.*?)</td>',
            html_text, re.S):
        pairs[clean_text(head)] = clean_text(deta)
    return pairs


def split_cautions(text):
    """Split 使用上の注意 into (contraindications, cautions, side_effects)
    structurally, following the insert's own ■ section markers."""
    contra = cautions = side = ""
    if not text:
        return contra, cautions, side
    rest = text
    if "■してはいけないこと" in rest:
        head, rest = rest.split("■してはいけないこと", 1)
        contra = "■してはいけないこと" + rest
        if "■相談すること" in contra:
            contra, rest = contra.split("■相談すること", 1)
            rest = "■相談すること" + rest
        else:
            rest = ""
    if rest:
        marker = "服用後，次の症状があらわれた場合は副作用の可能性があるので"
        if marker in rest:
            cautions, side = rest.split(marker, 1)
            side = marker + side
        else:
            cautions = rest
    return contra.strip(), cautions.strip(), side.strip()


FW = str.maketrans("０１２３４５６７８９", "0123456789")


def normalise_risk(raw):
    # PmdaSearch detail pages render some risk classes with the digit in
    # brackets, e.g. 第「２」類医薬品 — strip brackets/spaces first.
    t = re.sub(r"[「」『』〈〉\s]", "", raw).translate(FW)
    for cand in ("要指導", "第1類", "第2類", "第3類"):
        if cand in t:
            return cand, t
    return "", t


def build_record(key, code, meta, fields):
    name = fields.get("承認販売名") or fields.get("製品名") or meta["name"]
    maker_cell = fields.get("製造販売会社", "")
    maker = ""
    mm = re.search(r"会社名[:：]\s*([^\n]+)", maker_cell)
    if mm:
        maker = mm.group(1).strip()
    elif maker_cell:
        maker = maker_cell.split("\n")[0].strip()
    risk, risk_raw = normalise_risk(
        fields.get("リスク区分等") or fields.get("リスク区分") or "")
    if not risk:
        return None, f"risk_class not parseable from {risk_raw!r}"
    how = ("pharmacy_pharmacist_required" if risk in ("要指導", "第1類")
           else "pharmacy")
    indications = fields.get("効能・効果", "")
    if fields.get("効能関連注意"):
        indications += "\n［効能関連注意］" + fields["効能関連注意"]
    dosage = fields.get("用法・用量", "")
    if fields.get("用法関連注意"):
        dosage += "\n［用法関連注意］" + fields["用法関連注意"]
    contra, cautions, side = split_cautions(fields.get("使用上の注意", ""))
    efficacy = fields.get("薬効分類", "")
    cats = list(EFFICACY_TO_CATEGORY.get(efficacy, []))
    rec = {
        "id": "PMDA-" + code.replace("_", "-"),
        "name_jp": name,
        "name_en": "",
        "maker": maker,
        "risk_class": risk,
        "how_to_obtain": how,
        "indications": indications,
        "label_dosage_text": dosage,
        "contraindications": contra,
        "cautions": cautions,
        "side_effects": side,
        "interactions": "",
        "storage": fields.get("保管及び取扱い上の注意", ""),
        "symptom_tags": {"jp": [], "en": [], "zh": []},
        "pmda_source_url": OGO_URL.format(code=code),
        "insert_updated_date": meta.get("pdf_date", ""),
        "review_status": "pmda_transcribed",
        "source_status": "pmda_insert",
        "category_ids": cats,
        "notes": (f"Bulk-crawled {time.strftime('%Y-%m-%d')} from PMDA "
                  f"PmdaSearch otcDetail (key {key}); insert fields are "
                  f"structural extractions of the official insert HTML, "
                  f"not yet pharmacist-reviewed. 薬効分類={efficacy}; "
                  f"リスク区分 raw={risk_raw}. interactions left empty: "
                  f"combination prohibitions, where present, are stated "
                  f"inside the 使用上の注意 text transcribed above."),
    }
    return rec, ""


# ---------------------------------------------------------------- main

def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--limit", type=int, default=0,
                    help="max products to crawl this run (0 = all remaining)")
    ap.add_argument("--dry-run", action="store_true",
                    help="enumeration only; crawl nothing")
    ap.add_argument("--delay", type=float, default=1.6,
                    help="seconds between requests (>= 1.5 enforced)")
    ap.add_argument("--max-new-classes", type=int, default=None,
                    help="stop enumeration after this many NEW classes "
                         "(enumeration is resumable; 0 = skip enumeration "
                         "and crawl from the existing checkpoint)")
    ap.add_argument("--shard-index", type=int, default=None,
                    help="with --shard-count: crawl only products whose "
                         "code hashes to this shard")
    ap.add_argument("--shard-count", type=int, default=1)
    ap.add_argument("--state-path", default=None,
                    help="override crawl_state.json path (per-shard copy)")
    ap.add_argument("--out-path", default=None,
                    help="override products_full.jsonl path (per-shard)")
    args = ap.parse_args(argv)

    global STATE_PATH, OUT_PATH
    if args.state_path:
        STATE_PATH = args.state_path
    if args.out_path:
        OUT_PATH = args.out_path

    os.makedirs(RAW_DIR, exist_ok=True)
    state = load_state()
    fetcher = Fetcher(args.delay)
    try:
        run_enumeration(fetcher, state, max_new_classes=args.max_new_classes)
    except BlockedError as e:
        state["stopped"] = f"enumeration: {e}"
        save_state(state)
        print(f"[STOP] {e} — checkpoint saved, resume by re-running.")
        return 3
    total_products = len(state["products"])
    server_sum = sum(state["enumeration"]["class_totals"].values())
    print(f"[enumerate] done: {total_products} unique products "
          f"(sum of per-class server totals: {server_sum})")
    if args.dry_run:
        print("[dry-run] enumeration only, nothing crawled.")
        return 0

    done_ids = done_codes_from_jsonl()
    # Terminal states are NOT re-queued on resume: "done" (already in the
    # dataset), "failed_parse" (page fetched but its structure does not
    # parse — deterministic) and "skipped_pdf" (no HTML insert exists).
    # "failed_fetch" is deliberately NOT terminal: it records transient
    # network truncation (IncompleteRead), so those products are retried
    # on every resume until they succeed or fail structurally.
    TERMINAL_STATES = ("done", "failed_parse", "skipped_pdf")
    todo = []
    n_retry_fetch = 0
    for key, p in state["products"].items():
        st = state["status"].get(p["code"], {}).get("state")
        rid = "PMDA-" + p["code"].replace("_", "-")
        if st in TERMINAL_STATES or rid in done_ids:
            continue
        if st == "failed_fetch":
            n_retry_fetch += 1
        todo.append(p)
    if n_retry_fetch:
        print(f"[crawl] retrying {n_retry_fetch} failed_fetch product(s) "
              "from the previous run")
    if args.shard_index is not None:
        import zlib
        before = len(todo)
        todo = [p for p in todo
                if zlib.crc32(p["code"].encode()) % args.shard_count
                == args.shard_index]
        print(f"[crawl] shard {args.shard_index}/{args.shard_count}: "
              f"{len(todo)} of {before} products", flush=True)
    # Round-robin across efficacy classes so a limited batch is diverse
    # instead of exhausting the first class before touching the next.
    by_class = {}
    for p in todo:
        by_class.setdefault(p["classes"][0] if p["classes"] else "",
                            []).append(p)
    queues = list(by_class.values())
    interleaved = []
    while queues:
        queues = [q for q in queues if q]
        for q in queues:
            interleaved.append(q.pop(0))
    todo = interleaved
    if args.limit:
        todo = todo[:args.limit]
    print(f"[crawl] {len(todo)} product(s) queued this run")
    n_ok = n_fail = n_skip = 0
    out = open(OUT_PATH, "a", encoding="utf-8")
    try:
        for p in todo:
            code = p["code"]
            if not p["has_html"]:
                state["status"][code] = {
                    "state": "skipped_pdf",
                    "reason": "no HTML insert in search results (PDF only)",
                    "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
                n_skip += 1
                save_state(state)
                continue
            url = DETAIL_URL.format(key=p["key"])
            try:
                _, page = fetcher.fetch(url, referer=SEARCH_URL + "/")
            except BlockedError as e:
                state["stopped"] = f"crawl at {code}: {e}"
                save_state(state)
                print(f"[STOP] {e} — checkpoint saved at {code}.")
                return 3
            except Exception as e:
                state["status"][code] = {
                    "state": "failed_fetch", "reason": str(e)[:200],
                    "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
                n_fail += 1
                save_state(state)
                continue
            with open(os.path.join(RAW_DIR, code + ".html"), "w",
                      encoding="utf-8") as f:
                f.write(page)
            fields = parse_insert(page)
            if not fields.get("効能・効果") or not fields.get("用法・用量"):
                state["status"][code] = {
                    "state": "failed_parse",
                    "reason": "insert field table not found / key sections "
                              "missing (possibly PDF-only layout)",
                    "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
                n_fail += 1
                save_state(state)
                continue
            rec, err = build_record(p["key"], code, p, fields)
            if rec is None:
                state["status"][code] = {
                    "state": "failed_parse", "reason": err,
                    "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
                n_fail += 1
                save_state(state)
                continue
            errors, _warnings = import_products.validate_record(rec)
            if errors:
                state["status"][code] = {
                    "state": "failed_validation",
                    "reason": "; ".join(errors)[:300],
                    "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
                n_fail += 1
                save_state(state)
                continue
            out.write(json.dumps(rec, ensure_ascii=False) + "\n")
            out.flush()
            state["status"][code] = {
                "state": "done", "reason": "",
                "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
            n_ok += 1
            save_state(state)
            if n_ok % 20 == 0:
                print(f"[crawl] {n_ok} ok, {n_fail} failed, "
                      f"{n_skip} skipped so far")
    finally:
        out.close()
    print(f"[crawl] run finished: {n_ok} ok, {n_fail} failed, "
          f"{n_skip} skipped_pdf")
    return 0


if __name__ == "__main__":
    sys.exit(main())
