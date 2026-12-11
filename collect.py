#!/usr/bin/env python3
"""Winner Products collector - Egypt. Runs daily. Output: data/products.json + data/products.js"""
import json, os, re, sys, time, hashlib, datetime as dt
from urllib.parse import urlparse
import requests

ROOT = os.path.dirname(os.path.abspath(__file__))
CFG = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
DATA = os.path.join(ROOT, "data")
TODAY = dt.date.today().isoformat()
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/124 Safari/537.36"}
APIFY = os.environ.get("APIFY_TOKEN", "")


def log(*a): print("[collect]", *a, flush=True)


def apify_run(actor, payload, timeout=600):
    r = requests.post(f"https://api.apify.com/v2/acts/{actor}/run-sync-get-dataset-items",
                      params={"token": APIFY, "timeout": timeout}, json=payload, timeout=timeout + 30)
    r.raise_for_status()
    return r.json()


def days_since(s):
    try:
        d = dt.datetime.fromisoformat(str(s).replace("Z", "+00:00")[:19]).date()
        return max((dt.date.today() - d).days, 0)
    except Exception:
        return 0


# ---------- Source 1: Meta Ads Library (via Apify; official API doesn't return commercial ads for Egypt) ----------
def from_meta():
    out = []
    if not APIFY: log("meta: no APIFY_TOKEN, skipped"); return out
    for kw in CFG["keywords"]:
        try:
            urls = [{"url": "https://www.facebook.com/ads/library/?active_status=active&ad_type=all"
                            f"&country={CFG['country']}&q={requests.utils.quote(kw)}&search_type=keyword_unordered&media_type=all"}]
            items = apify_run(CFG["apify_meta_actor"], {"startUrls": urls, "resultsLimit": CFG["meta_results_per_keyword"]})
        except Exception as e:
            log("meta fail", kw, e); continue
        for it in items:
            snap = it.get("snapshot") or {}
            vids = snap.get("videos") or []
            imgs = snap.get("images") or []
            cards = snap.get("cards") or []
            link = snap.get("link_url") or (cards[0].get("link_url") if cards else "") or ""
            title = (snap.get("title") or (cards[0].get("title") if cards else "") or snap.get("page_name") or "").strip()
            body = (snap.get("body") or {}).get("text", "") if isinstance(snap.get("body"), dict) else ""
            img = (imgs[0].get("resized_image_url") or imgs[0].get("original_image_url")) if imgs else \
                  (vids[0].get("video_preview_image_url") if vids else (cards[0].get("resized_image_url") if cards else ""))
            vid = (vids[0].get("video_hd_url") or vids[0].get("video_sd_url")) if vids else ""
            ad_id = it.get("ad_archive_id") or it.get("adArchiveID")
            out.append(dict(source="meta", ad_id=str(ad_id), title=title, body=body, image=img, video=vid,
                            ad_url=f"https://www.facebook.com/ads/library/?id={ad_id}", landing=link,
                            page=snap.get("page_name", ""), days_active=days_since(it.get("start_date_formatted") or it.get("startDate")),
                            variations=int(it.get("collation_count") or 1), likes=0))
        time.sleep(1)
    log("meta:", len(out)); return out


# ---------- Source 2: TikTok Creative Center top ads ----------
def from_tiktok():
    out = []
    # try the public Creative Center endpoint first (unofficial, may change / block datacenter IPs)
    try:
        r = requests.get("https://ads.tiktok.com/creative_radar_api/v1/top_ads/v2/list", headers={**UA, "Referer": "https://ads.tiktok.com/business/creativecenter/"},
                         params=dict(page=1, limit=CFG["tiktok_limit"], period=CFG["tiktok_period_days"], country_code=CFG["country"], order_by="like"), timeout=30)
        mats = r.json().get("data", {}).get("materials", [])
        for m in mats:
            out.append(dict(source="tiktok", ad_id=str(m.get("id")), title=m.get("ad_title", ""), body="", image=m.get("video_info", {}).get("cover", ""),
                            video=(m.get("video_info", {}).get("video_url") or {}).get("720p", ""),
                            ad_url=f"https://ads.tiktok.com/business/creativecenter/topads/{m.get('id')}/pc/en", landing="", page=m.get("brand_name", ""),
                            days_active=CFG["tiktok_period_days"], variations=1, likes=int(m.get("like") or 0)))
    except Exception as e:
        log("tiktok direct fail", e)
    if not out and APIFY and not CFG["apify_tiktok_actor"].startswith("YOUR_"):
        try:
            for it in apify_run(CFG["apify_tiktok_actor"], {"country": CFG["country"], "period": CFG["tiktok_period_days"], "limit": CFG["tiktok_limit"]}):
                out.append(dict(source="tiktok", ad_id=str(it.get("id") or it.get("url")), title=it.get("title") or it.get("adTitle") or "", body="",
                                image=it.get("cover") or "", video=it.get("videoUrl") or "", ad_url=it.get("url", ""), landing=it.get("landingPage", ""),
                                page=it.get("brandName", ""), days_active=CFG["tiktok_period_days"], variations=1, likes=int(it.get("likes") or 0)))
        except Exception as e:
            log("tiktok apify fail", e)
    log("tiktok:", len(out)); return out


# ---------- Price extraction from landing page ----------
PRICE_RE = re.compile(r"(\d[\d,\.]{1,8})\s*(?:ج\.?م|جنيه|EGP|LE)", re.I)

def get_price(url):
    if not url: return ""
    try:
        h = requests.get(url, headers=UA, timeout=15).text
    except Exception:
        return ""
    for m in re.finditer(r'<script[^>]+ld\+json[^>]*>(.*?)</script>', h, re.S):
        try:
            j = json.loads(m.group(1)); stack = [j]
            while stack:
                x = stack.pop()
                if isinstance(x, list): stack += x
                elif isinstance(x, dict):
                    if "price" in x and x.get("price"): return f"{x['price']} {x.get('priceCurrency', 'EGP')}"
                    stack += list(x.values())
        except Exception:
            pass
    m = re.search(r'product:price:amount"\s+content="([\d\.,]+)', h) or re.search(r'content="([\d\.,]+)"\s+property="product:price:amount', h)
    if m: return f"{m.group(1)} EGP"
    m = PRICE_RE.search(re.sub(r"<[^>]+>", " ", h))
    return f"{m.group(1)} EGP" if m else ""


def key_of(p):
    host = urlparse(p["landing"]).netloc.replace("www.", "") if p["landing"] else ""
    t = re.sub(r"\W+", "", p["title"].lower())[:30]
    return hashlib.md5(f"{host}|{t}|{p['source'] if not host else ''}".encode()).hexdigest()[:12]


def score(p):
    return min(p["days_active"], 60) * 1.0 + min(p["variations"], 30) * 2.0 + min(p["likes"] / 1000, 30) + (5 if p["video"] else 0)


def main():
    os.makedirs(DATA, exist_ok=True)
    path = os.path.join(DATA, "products.json")
    old = {p["id"]: p for p in json.load(open(path, encoding="utf-8"))} if os.path.exists(path) else {}
    if "--demo" in sys.argv:
        raw = json.load(open(os.path.join(ROOT, "demo.json"), encoding="utf-8"))
    else:
        raw = from_meta() + from_tiktok()
    groups = {}
    for p in raw:
        g = groups.setdefault(key_of(p), dict(p, variations=0, likes=0, ads=[]))
        g["variations"] += p["variations"]; g["likes"] += p["likes"]
        g["days_active"] = max(g["days_active"], p["days_active"])
        g["ads"].append(p["ad_url"])
        for f in ("image", "video", "landing"):
            g[f] = g[f] or p[f]
    new = {}
    for k, g in groups.items():
        if g["source"] == "meta" and g["days_active"] < CFG["min_days_active"]: continue
        prev = old.get(k, {})
        price = prev.get("price") or ("" if "--demo" in sys.argv else get_price(g["landing"])) or g.get("price", "")
        new[k] = dict(id=k, title=g["title"] or g["page"], price=price, image=g["image"], video=g["video"], ad_url=g["ads"][0],
                      landing=g["landing"], source=g["source"], page=g["page"], days_active=g["days_active"], variations=g["variations"],
                      score=round(score(g), 1), first_seen=prev.get("first_seen", TODAY), last_seen=TODAY)
    for k, p in old.items():  # keep recently seen items that didn't show today
        if k not in new and (dt.date.fromisoformat(TODAY) - dt.date.fromisoformat(p["last_seen"])).days <= CFG["drop_after_days_unseen"]:
            new[k] = p
    items = sorted(new.values(), key=lambda x: -x["score"])
    payload = dict(updated=dt.datetime.now(dt.timezone.utc).isoformat(timespec="minutes"), country=CFG["country"], items=items)
    json.dump(payload, open(path, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    open(os.path.join(DATA, "products.js"), "w", encoding="utf-8").write("window.WINNERS=" + json.dumps(payload, ensure_ascii=False) + ";")
    log("saved", len(items), "products")

if __name__ == "__main__":
    main()
