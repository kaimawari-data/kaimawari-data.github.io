"""楽天APIからランキング・高料率商品・1000円ポッキリ商品を取得し、日付ごとに保存する。

必要な環境変数（GitHub の Secrets に入れる）:
  RAKUTEN_APP_ID, RAKUTEN_ACCESS_KEY, RAKUTEN_AFFILIATE_ID
使い方:
  python scripts/fetch.py            # 本番取得
  python scripts/fetch.py --mock 14  # ダミーデータを14日分作る（動作確認用）
"""
import datetime as dt
import json
import os
import random
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
HIST = ROOT / "data" / "history"
JST = dt.timezone(dt.timedelta(hours=9))

KEEP = ("itemCode", "itemName", "itemPrice", "itemUrl", "affiliateUrl", "shopName",
        "reviewAverage", "reviewCount", "affiliateRate", "postageFlag", "rank", "image")


def slim(item):
    imgs = item.get("mediumImageUrls") or []
    img = imgs[0] if imgs else ""
    if isinstance(img, dict):
        img = img.get("imageUrl", "")
    item = dict(item, image=img.split("?")[0] if img else "")
    out = {k: item.get(k) for k in KEEP}
    out["itemName"] = (out["itemName"] or "")[:120]
    return out


def call(url, params):
    params = dict(params, applicationId=os.environ["RAKUTEN_APP_ID"],
                  affiliateId=os.environ.get("RAKUTEN_AFFILIATE_ID", ""),
                  format="json", formatVersion=2)
    site = CFG["site"]["base_url"]
    req = urllib.request.Request(
        url + "?" + urllib.parse.urlencode(params),
        headers={"accessKey": os.environ["RAKUTEN_ACCESS_KEY"],
                 "Referer": site,
                 "Origin": "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(site)),
                 "User-Agent": "kaimawari-data/1.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data = json.load(r)
            time.sleep(CFG["api"]["interval_sec"])
            return data.get("Items", [])
        except urllib.error.HTTPError as e:
            if e.code in (429, 503) and attempt < 3:
                time.sleep(5 * (attempt + 1))
                continue
            body = e.read().decode("utf-8", "replace")[:300]
            raise SystemExit(f"API error {e.code}: {body}")
    return []


def fetch_real():
    p, api = CFG["picks"], CFG["api"]
    out = {}
    for g in CFG["genres"]:
        print("fetch", g["name"], flush=True)
        ranking = [slim(i) for i in call(api["ranking_url"], {"genreId": g["id"]})][:30]
        hi = call(api["search_url"], {"genreId": g["id"], "sort": "-affiliateRate",
                                      "hits": p["per_genre_search"], "hasReviewFlag": 1})
        pk = call(api["search_url"], {"genreId": g["id"], "maxPrice": p["pokkiri_max_price"],
                                      "postageFlag": 1, "sort": "-reviewCount", "hits": 30})
        out[g["slug"]] = {"ranking": ranking,
                          "high_rate": [slim(i) for i in hi],
                          "pokkiri": [slim(i) for i in pk]}
    gid = {g["slug"]: g["id"] for g in CFG["genres"]}
    out["_features"], out["_stock"] = {}, {}
    for f in CFG.get("features", []):
        print("fetch feature", f["keyword"], flush=True)
        items = call(api["search_url"], {"genreId": gid[f["genre"]], "keyword": f["keyword"],
                                         "sort": "-reviewCount", "hits": 30, "hasReviewFlag": 1})
        out["_features"][f["slug"]] = [slim(i) for i in items]
    for st in CFG.get("stock_list", []):
        print("fetch stock", st["keyword"], flush=True)
        items = call(api["search_url"], {"genreId": gid[st["genre"]], "keyword": st["keyword"],
                                         "sort": "-reviewCount", "hits": 6, "hasReviewFlag": 1})
        out["_stock"][st["slug"]] = [slim(i) for i in items]
    return out


def fetch_mock(days):
    """API無しで画面と推移計算を確認するためのダミーデータ。"""
    rnd = random.Random(7)
    base = {}
    for g in CFG["genres"]:
        base[g["slug"]] = [{
            "itemCode": f"shop{n}:{g['slug']}{n}",
            "itemName": f"【サンプル】{g['name']}の人気商品 No.{n} まとめ買い 送料無料",
            "itemPrice": rnd.choice([980, 1000, 1080, 1980, 2980, 3480, 5400]),
            "itemUrl": "https://www.rakuten.co.jp/", "affiliateUrl": "https://www.rakuten.co.jp/",
            "shopName": f"サンプル商店{n}", "reviewAverage": round(rnd.uniform(3.6, 4.9), 2),
            "reviewCount": rnd.randint(10, 9000), "affiliateRate": rnd.choice([4, 4, 4, 5, 10, 15, 20]),
            "postageFlag": rnd.choice([0, 1]), "image": ""} for n in range(1, 41)]
    today = dt.datetime.now(JST).date()
    for d in range(days, 0, -1):
        day = today - dt.timedelta(days=d - 1)
        snap = {}
        for slug, items in base.items():
            sh = items[:]
            rnd.shuffle(sh)
            sh.sort(key=lambda x: -x["reviewCount"] * rnd.uniform(0.6, 1.4))
            rk = []
            for i, it in enumerate(sh[:30], 1):
                it = dict(it, rank=i,
                          itemPrice=int(it["itemPrice"] * rnd.choice([1, 1, 1, 0.9, 0.8])))
                rk.append(it)
            hi = sorted(items, key=lambda x: -x["affiliateRate"])[:30]
            pk = [x for x in items if x["itemPrice"] <= 1100 and x["postageFlag"]]
            snap[slug] = {"ranking": rk, "high_rate": hi, "pokkiri": pk}
        any_items = [x for v in base.values() for x in v]
        snap["_features"] = {f["slug"]: sorted(base.get(f["genre"], any_items), key=lambda x: -x["reviewCount"])[:20]
                             for f in CFG.get("features", [])}
        snap["_stock"] = {st["slug"]: sorted(base.get(st["genre"], any_items), key=lambda x: -x["reviewCount"])[:3]
                          for st in CFG.get("stock_list", [])}
        save(day, snap)


def save(day, snap):
    HIST.mkdir(parents=True, exist_ok=True)
    (HIST / f"{day.isoformat()}.json").write_text(
        json.dumps(snap, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("saved", day)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--mock":
        fetch_mock(int(sys.argv[2]) if len(sys.argv) > 2 else 14)
    else:
        save(dt.datetime.now(JST).date(), fetch_real())
