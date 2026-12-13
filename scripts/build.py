"""保存したデータから静的サイト（site/）を生成する。"""
import datetime as dt
import html
import json
import shutil
from pathlib import Path

import yaml
from jinja2 import Environment, DictLoader

ROOT = Path(__file__).resolve().parent.parent
CFG = yaml.safe_load((ROOT / "config.yaml").read_text(encoding="utf-8"))
HIST = ROOT / "data" / "history"
OUT = ROOT / "site"
WINDOW = 30  # 推移を見る日数


def load_history():
    files = sorted(HIST.glob("*.json"))[-WINDOW:]
    return [(f.stem, json.loads(f.read_text(encoding="utf-8"))) for f in files]


def sparkline(ranks, w=90, h=24):
    """順位の推移（上ほど上位）。欠けた日は線を切る。"""
    if not any(r for r in ranks):
        return ""
    n = len(ranks)
    pts, segs = [], []
    for i, r in enumerate(ranks):
        if r is None:
            if pts:
                segs.append(pts)
            pts = []
            continue
        x = 2 + (w - 4) * (i / max(n - 1, 1))
        y = 2 + (h - 4) * ((r - 1) / 29)
        pts.append(f"{x:.1f},{y:.1f}")
    if pts:
        segs.append(pts)
    lines = "".join(f'<polyline points="{" ".join(s)}"/>' for s in segs)
    return (f'<svg class="spark" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'aria-label="順位推移">{lines}</svg>')


def analyse(hist):
    """ジャンルごとに、今日の順位・前日比・ランクイン日数・価格の最安判定を作る。"""
    days = [d for d, _ in hist]
    today_snap = hist[-1][1]
    prev_snap = hist[-2][1] if len(hist) > 1 else {}
    result = {}
    for g in CFG["genres"]:
        s = g["slug"]
        rank_hist, price_hist = {}, {}
        for _, snap in hist:
            for it in snap.get(s, {}).get("ranking", []):
                rank_hist.setdefault(it["itemCode"], {})
                price_hist.setdefault(it["itemCode"], [])
            for it in snap.get(s, {}).get("ranking", []):
                price_hist[it["itemCode"]].append(it["itemPrice"])
        for d, snap in hist:
            for it in snap.get(s, {}).get("ranking", []):
                rank_hist[it["itemCode"]][d] = it["rank"]
        prev = {it["itemCode"]: it["rank"] for it in prev_snap.get(s, {}).get("ranking", [])}
        rows = []
        for it in today_snap.get(s, {}).get("ranking", []):
            c = it["itemCode"]
            ranks = [rank_hist.get(c, {}).get(d) for d in days]
            prices = price_hist.get(c, [it["itemPrice"]])
            p = prev.get(c)
            rows.append(dict(it,
                             delta=None if p is None else p - it["rank"],
                             is_new=p is None and len(hist) > 1,
                             days_in=sum(1 for r in ranks if r),
                             low=min(prices), high=max(prices),
                             is_low=len(prices) >= 3 and it["itemPrice"] <= min(prices)
                             and max(prices) > it["itemPrice"],
                             spark=sparkline(ranks)))
        p = CFG["picks"]
        hi = [x for x in today_snap.get(s, {}).get("high_rate", [])
              if (x.get("affiliateRate") or 0) >= p["high_rate_min"]
              and (x.get("reviewAverage") or 0) >= p["review_min"]][:8]
        pk = [x for x in today_snap.get(s, {}).get("pokkiri", [])
              if (x.get("reviewAverage") or 0) >= p["review_min"]][:12]
        result[s] = {"genre": g, "rows": rows, "picks": hi, "pokkiri": pk}
    return result


CSS = """
:root{--ink:#1d1d1f;--sub:#6e6e73;--line:#e5e5ea;--bg:#fafaf7;--acc:#bf0000;--up:#c2410c;--down:#2563eb;--ok:#15803d}
*{box-sizing:border-box}body{margin:0;font-family:-apple-system,"Hiragino Sans","Noto Sans JP",sans-serif;color:var(--ink);background:var(--bg);line-height:1.6}
a{color:inherit}header,main,footer{max-width:880px;margin:0 auto;padding:0 16px}
.pr{background:#fff4e5;border-bottom:1px solid #f5d6a8;font-size:12px;padding:6px 16px;text-align:center}
header{padding:20px 16px 8px}header h1{font-size:22px;margin:0}header h1 a{text-decoration:none}header p{margin:4px 0 0;color:var(--sub);font-size:13px}
nav{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0}nav a{font-size:13px;padding:4px 10px;border:1px solid var(--line);border-radius:999px;background:#fff;text-decoration:none}
h2{font-size:18px;margin:28px 0 8px;padding-left:8px;border-left:4px solid var(--acc)}
.note{font-size:12px;color:var(--sub)}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(160px,1fr));gap:10px}
.card{background:#fff;border:1px solid var(--line);border-radius:10px;padding:10px;font-size:13px;display:flex;flex-direction:column;gap:4px}
.card img{width:100%;aspect-ratio:1;object-fit:contain;background:#f4f4f4;border-radius:6px}
.card .nm{display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.price{font-weight:700}.shop{color:var(--sub);font-size:11px}
.btn{display:block;text-align:center;background:var(--acc);color:#fff;border-radius:6px;padding:6px;text-decoration:none;font-size:12px;margin-top:auto}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--line);border-radius:10px;overflow:hidden;font-size:13px}
th,td{padding:8px 6px;border-bottom:1px solid var(--line);vertical-align:top;text-align:left}th{font-size:11px;color:var(--sub);font-weight:600;background:#f4f4f2}
td.rk{font-weight:700;font-size:16px;width:36px;text-align:center}
.up{color:var(--up)}.down{color:var(--down)}.new{color:#fff;background:var(--up);border-radius:4px;padding:0 4px;font-size:10px}
.low{color:#fff;background:var(--ok);border-radius:4px;padding:0 4px;font-size:10px}
.spark polyline{fill:none;stroke:var(--acc);stroke-width:1.5}
footer{font-size:12px;color:var(--sub);padding:32px 16px}
@media(max-width:600px){.hide-sm{display:none}}
"""

BASE = """<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }}｜{{ site.title }}</title><meta name="description" content="{{ desc }}">
<link rel="canonical" href="{{ site.base_url }}{{ path }}"><style>{{ css }}</style></head><body>
<div class="pr">本ページはプロモーション（楽天アフィリエイト）を含みます。リンク経由の購入で運営者に報酬が入ることがあります。</div>
<header><h1><a href="{{ root }}index.html">{{ site.title }}</a></h1><p>{{ site.tagline }}</p>
<nav>{% for g in genres %}<a href="{{ root }}genre/{{ g.slug }}.html">{{ g.name }}</a>{% endfor %}
<a href="{{ root }}pokkiri.html">1000円ポッキリ</a></nav></header>
<main>{% block body %}{% endblock %}</main>
<footer>データ更新：{{ updated }}（楽天市場ランキング・商品検索APIより毎日自動取得）<br>
価格・在庫・送料は変わることがあります。購入前に必ず楽天市場の商品ページでご確認ください。<br>
<a href="{{ root }}about.html">このサイトについて・広告表記</a></footer></body></html>"""

MACROS = """{% macro card(it) %}<div class="card">
{% if it.image %}<img src="{{ it.image }}?_ex=200x200" alt="" loading="lazy">{% endif %}
<span class="nm">{{ it.itemName }}</span><span class="price">{{ "{:,}".format(it.itemPrice) }}円{% if it.postageFlag == 0 %}・送料込{% endif %}</span>
<span class="shop">{{ it.shopName }}{% if it.reviewAverage %}｜★{{ it.reviewAverage }}（{{ "{:,}".format(it.reviewCount) }}件）{% endif %}</span>
<a class="btn" href="{{ it.affiliateUrl or it.itemUrl }}" rel="sponsored nofollow noopener" target="_blank">楽天で見る</a></div>{% endmacro %}"""

INDEX = MACROS + """{% extends "base" %}{% block body %}
<p class="note">楽天市場の{{ genres|length }}ジャンルのランキングを毎日記録しています。お買い物マラソンやスーパーSALEの前に、「今いくらか」「最近順位を上げているのはどれか」を確認するのに使えます。</p>
<h2>順位が急上昇した商品</h2><p class="note">前日から10位以上順位を上げた商品</p>
<div class="cards">{% for it in risers %}{{ card(it) }}{% else %}<p class="note">本日は該当なし</p>{% endfor %}</div>
<h2>この30日で一番安い商品</h2><p class="note">ランキング入りしている商品のうち、記録期間中の最安値になっているもの</p>
<div class="cards">{% for it in lows %}{{ card(it) }}{% else %}<p class="note">本日は該当なし</p>{% endfor %}</div>
<h2>買いまわり向け 1000円ポッキリ</h2><p class="note">税込1,100円以下・送料無料・レビュー平均4.0以上（各ジャンル上位）</p>
<div class="cards">{% for it in pokkiri %}{{ card(it) }}{% endfor %}</div>
<p><a href="pokkiri.html">1000円ポッキリをもっと見る →</a></p>
<h2>PR ショップ注目アイテム</h2><p class="note">レビュー平均4.0以上で、ショップが紹介に力を入れている商品です。</p>
<div class="cards">{% for it in picks %}{{ card(it) }}{% endfor %}</div>
{% endblock %}"""

GENRE = MACROS + """{% extends "base" %}{% block body %}
<h2>{{ g.name }} ランキング（{{ today }}）</h2>
<p class="note">楽天市場の{{ g.name }}ジャンル上位30件。前日比・ランクイン日数・順位推移（直近{{ ndays }}日）付き。</p>
<table><tr><th>順位</th><th>商品</th><th class="hide-sm">推移</th><th>価格</th></tr>
{% for r in rows %}<tr><td class="rk">{{ r.rank }}<br>
{% if r.is_new %}<span class="new">NEW</span>{% elif r.delta and r.delta > 0 %}<span class="up">↑{{ r.delta }}</span>{% elif r.delta and r.delta < 0 %}<span class="down">↓{{ -r.delta }}</span>{% else %}<span class="note">→</span>{% endif %}</td>
<td><a href="{{ r.affiliateUrl or r.itemUrl }}" rel="sponsored nofollow noopener" target="_blank">{{ r.itemName }}</a><br>
<span class="shop">{{ r.shopName }}｜ランクイン{{ r.days_in }}日{% if r.reviewAverage %}｜★{{ r.reviewAverage }}{% endif %}</span></td>
<td class="hide-sm">{{ r.spark|safe }}</td>
<td><b>{{ "{:,}".format(r.itemPrice) }}円</b>{% if r.is_low %}<br><span class="low">期間最安</span>{% endif %}
{% if r.high > r.low %}<br><span class="note">{{ "{:,}".format(r.low) }}〜{{ "{:,}".format(r.high) }}円</span>{% endif %}</td></tr>{% endfor %}</table>
{% if picks %}<h2>PR {{ g.name }}のショップ注目アイテム</h2><div class="cards">{% for it in picks %}{{ card(it) }}{% endfor %}</div>{% endif %}
{% endblock %}"""

POKKIRI = MACROS + """{% extends "base" %}{% block body %}
<h2>1000円ポッキリ・送料無料（{{ today }}）</h2>
<p class="note">お買い物マラソンなどの買いまわりで店舗数を増やしたいときに。税込1,100円以下・送料無料・レビュー平均4.0以上の商品を、ジャンル別にレビュー件数順で並べています。</p>
{% for s in sections %}{% if s.pokkiri %}<h2>{{ s.genre.name }}</h2><div class="cards">{% for it in s.pokkiri %}{{ card(it) }}{% endfor %}</div>{% endif %}{% endfor %}
{% endblock %}"""

ABOUT = """{% extends "base" %}{% block body %}
<h2>このサイトについて</h2>
<p>楽天市場の公開APIから、ランキングと商品情報を毎日自動で取得して記録しているデータサイトです。順位の推移や価格の変化を、買い物前の下調べに使っていただくことを目的にしています。</p>
<h2>広告表記</h2>
<p>当サイトは楽天アフィリエイトに参加しています。商品リンクはアフィリエイトリンクで、リンク経由で購入があった場合、運営者に報酬が支払われることがあります。購入者の支払額は変わりません。</p>
<p>「PR」と表示した枠は、ショップがアフィリエイト報酬を高めに設定している商品から、レビュー評価などの条件で機械的に選んでいます。</p>
<h2>掲載情報について</h2>
<p>価格・送料・在庫・ランキングは取得時点のものです。最新の情報は楽天市場の商品ページでご確認ください。商品の効果・効能について当サイトが保証するものではありません。</p>
{% endblock %}"""


def main():
    hist = load_history()
    if not hist:
        raise SystemExit("data/history にデータがありません")
    today = hist[-1][0]
    data = analyse(hist)
    env = Environment(loader=DictLoader({"base": BASE, "index": INDEX, "genre": GENRE,
                                         "pokkiri": POKKIRI, "about": ABOUT}), autoescape=True)
    common = dict(site=CFG["site"], genres=CFG["genres"], css=CSS,
                  updated=today, today=today, ndays=len(hist))
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "genre").mkdir(parents=True)

    def render(tpl, path, root, title, desc, **kw):
        (OUT / path).write_text(env.get_template(tpl).render(
            **common, path=path, root=root, title=title, desc=desc, **kw), encoding="utf-8")

    all_rows = [r for s in data.values() for r in s["rows"]]
    risers = sorted([r for r in all_rows if (r["delta"] or 0) >= 10], key=lambda r: -r["delta"])[:8]
    lows = [r for r in all_rows if r["is_low"]][:8]
    pk = [it for s in data.values() for it in s["pokkiri"][:2]][:10]
    picks = sorted([it for s in data.values() for it in s["picks"]],
                   key=lambda x: -(x.get("reviewCount") or 0))[:8]
    render("index", "index.html", "", "楽天ランキングの順位・価格推移", CFG["site"]["tagline"],
           risers=risers, lows=lows, pokkiri=pk, picks=picks)
    for s in data.values():
        g = s["genre"]
        render("genre", f"genre/{g['slug']}.html", "../", f"{g['name']}ランキング 順位・価格推移",
               f"楽天市場{g['name']}ランキングの順位推移と価格の変化を毎日記録。",
               g=g, rows=s["rows"], picks=s["picks"])
    render("pokkiri", "pokkiri.html", "", "1000円ポッキリ 送料無料まとめ",
           "楽天お買い物マラソンの買いまわりに使える1000円ポッキリ・送料無料商品。",
           sections=list(data.values()))
    render("about", "about.html", "", "このサイトについて・広告表記", "運営方針と広告表記")

    urls = ["index.html", "pokkiri.html", "about.html"] + [f"genre/{g['slug']}.html" for g in CFG["genres"]]
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{html.escape(CFG['site']['base_url'] + u)}</loc><lastmod>{today}</lastmod></url>" for u in urls)
        + "</urlset>", encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {CFG['site']['base_url']}sitemap.xml\n")
    (OUT / ".nojekyll").write_text("")
    print(f"built {today}: {len(all_rows)} rows, risers={len(risers)}, lows={len(lows)}")


if __name__ == "__main__":
    main()
