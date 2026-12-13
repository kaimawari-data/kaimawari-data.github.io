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
            usual = sorted(prices)[len(prices) // 2]  # 記録期間の中央値＝ふだんの価格
            off = round((usual - it["itemPrice"]) / usual * 100) if usual and len(prices) >= 3 else 0
            rows.append(dict(it, usual=usual, off_pct=off if off >= 5 else 0,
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


def shelf_stable(items):
    """ペルソナA用：冷凍・冷蔵などを外した常温・日持ち商品。"""
    bad = CFG.get("perishable_words", [])
    return [x for x in items if not any(w in (x.get("itemName") or "") for w in bad)]


def sale_state(now):
    """開催中のセール、または7日以内に始まるセールを返す。"""
    fmt = "%Y-%m-%dT%H:%M"
    for s in CFG.get("sales") or []:
        st = dt.datetime.strptime(s["start"], fmt)
        en = dt.datetime.strptime(s["end"], fmt)
        if st <= now <= en:
            return {"name": s["name"], "live": True, "end": s["end"],
                    "end_label": en.strftime("%-m/%-d %H:%M")}
        if now < st <= now + dt.timedelta(days=7):
            return {"name": s["name"], "live": False, "start": s["start"],
                    "start_label": st.strftime("%-m/%-d %H:%M")}
    return None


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
.off{color:#fff;background:var(--acc);border-radius:4px;padding:0 4px;font-size:10px}
.sale{background:var(--acc);color:#fff;text-align:center;padding:10px 16px;font-size:14px;font-weight:700}
.sale small{display:block;font-weight:400;font-size:12px}
.lead{background:#fff;border:1px solid var(--line);border-radius:10px;padding:12px;font-size:13px}
footer{font-size:12px;color:var(--sub);padding:32px 16px}
@media(max-width:600px){.hide-sm{display:none}}
"""

BASE = """<!doctype html><html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{{ title }}｜{{ site.title }}</title><meta name="description" content="{{ desc }}">
<link rel="canonical" href="{{ site.base_url }}{{ path }}"><style>{{ css }}</style></head><body>
<div class="pr">本ページはプロモーション（楽天アフィリエイト）を含みます。リンク経由の購入で運営者に報酬が入ることがあります。</div>
{% if sale %}{% if sale.live %}<div class="sale">{{ sale.name }} 開催中！<span id="cd"></span>
<small>{{ sale.end_label }}まで。1ショップ1,000円以上で1店舗にカウント</small></div>
<script>(function(){var e=new Date("{{ sale.end }}:00+09:00"),o=document.getElementById("cd");function t(){var s=Math.max(0,(e-new Date())/1e3|0);o.textContent=" 終了まであと"+(s/3600|0)+"時間"+((s%3600)/60|0)+"分"}t();setInterval(t,3e4)})();</script>
{% else %}<div class="sale">{{ sale.start_label }}から {{ sale.name }}<small>今のうちに「あと1店舗」候補をチェック</small></div>{% endif %}{% endif %}
<header><h1><a href="{{ root }}index.html">{{ site.title }}</a></h1><p>{{ site.tagline }}</p>
<nav><a href="{{ root }}pokkiri.html">あと1店舗（1000円）</a>{% for w in worries %}<a href="{{ root }}genre/ladies-{{ w.slug }}.html">{{ w.label }}服</a>{% endfor %}
{% for g in genres %}<a href="{{ root }}genre/{{ g.slug }}.html">{{ g.name }}</a>{% endfor %}</nav></header>
<main>{% block body %}{% endblock %}</main>
<footer>データ更新：{{ updated }}（楽天市場ランキング・商品検索APIより毎日自動取得）<br>
価格・在庫・送料は変わることがあります。購入前に必ず楽天市場の商品ページでご確認ください。<br>
<a href="{{ root }}about.html">このサイトについて・広告表記</a></footer></body></html>"""

MACROS = """{% macro card(it) %}<div class="card">
{% if it.image %}<img src="{{ it.image }}?_ex=200x200" alt="" loading="lazy">{% endif %}
<span class="nm">{{ it.itemName }}</span><span class="price">{{ "{:,}".format(it.itemPrice) }}円{% if it.postageFlag == 0 %}・送料込{% endif %}</span>
{% if it.off_pct %}<span><span class="off">ふだんより{{ it.off_pct }}%安い</span></span>{% endif %}
<span class="shop">{{ it.shopName }}{% if it.reviewAverage %}｜★{{ it.reviewAverage }}（{{ "{:,}".format(it.reviewCount) }}件）{% endif %}</span>
<a class="btn" href="{{ it.affiliateUrl or it.itemUrl }}" rel="sponsored nofollow noopener" target="_blank">楽天で見る</a></div>{% endmacro %}"""

INDEX = MACROS + """{% extends "base" %}{% block body %}
<p class="lead">楽天市場の{{ genres|length }}ジャンルのランキングと価格を毎日記録しています。お買い物マラソンやスーパーSALEの前に、「ふだんより安いか」「あと1店舗を何で埋めるか」をすぐ確認できます。</p>
<h2>あと1店舗に！1000円ポッキリ（常温・日持ち）</h2><p class="note">送料無料・税込1,100円以下・レビュー平均4.0以上。冷凍・冷蔵品は除いています。</p>
<div class="cards">{% for it in pokkiri %}{{ card(it) }}{% endfor %}</div>
<p><a href="pokkiri.html">「あと1店舗」候補をもっと見る →</a></p>
<h2>ふだんより安くなっている商品</h2><p class="note">ランキング入り商品のうち、記録期間のふだんの価格（中央値）より5%以上安いもの</p>
<div class="cards">{% for it in lows %}{{ card(it) }}{% else %}<p class="note">本日は該当なし</p>{% endfor %}</div>
<h2>順位が急上昇した商品</h2><p class="note">前日から10位以上順位を上げた商品</p>
<div class="cards">{% for it in risers %}{{ card(it) }}{% else %}<p class="note">本日は該当なし</p>{% endfor %}</div>
{% if worries %}<h2>悩み別レディース服ランキング</h2><p class="note">{% for w in worries %}<a href="genre/ladies-{{ w.slug }}.html">{{ w.label }}</a>{% if not loop.last %}｜{% endif %}{% endfor %}</p>{% endif %}
<h2>PR ショップ注目アイテム</h2><p class="note">レビュー平均4.0以上で、ショップが紹介に力を入れている商品です。</p>
<div class="cards">{% for it in picks %}{{ card(it) }}{% endfor %}</div>
{% endblock %}"""

GENRE = MACROS + """{% extends "base" %}{% block body %}
<h2>楽天{{ g.name }}ランキング（{{ today }}更新）</h2>
<p class="note">楽天市場の{{ g.name }}ジャンル上位30件。前日比・ランクイン日数・順位推移（直近{{ ndays }}日）と、ふだんの価格との比較付き。</p>
<table><tr><th>順位</th><th>商品</th><th class="hide-sm">推移</th><th>価格</th></tr>
{% for r in rows %}<tr><td class="rk">{{ r.rank }}<br>
{% if r.is_new %}<span class="new">NEW</span>{% elif r.delta and r.delta > 0 %}<span class="up">↑{{ r.delta }}</span>{% elif r.delta and r.delta < 0 %}<span class="down">↓{{ -r.delta }}</span>{% else %}<span class="note">→</span>{% endif %}</td>
<td><a href="{{ r.affiliateUrl or r.itemUrl }}" rel="sponsored nofollow noopener" target="_blank">{{ r.itemName }}</a><br>
<span class="shop">{{ r.shopName }}｜ランクイン{{ r.days_in }}日{% if r.reviewAverage %}｜★{{ r.reviewAverage }}（{{ "{:,}".format(r.reviewCount) }}件）{% endif %}</span></td>
<td class="hide-sm">{{ r.spark|safe }}</td>
<td><b>{{ "{:,}".format(r.itemPrice) }}円</b>{% if r.off_pct %}<br><span class="off">ふだんより{{ r.off_pct }}%安い</span>{% elif r.is_low %}<br><span class="low">期間最安</span>{% endif %}
{% if r.high > r.low %}<br><span class="note">ふだん{{ "{:,}".format(r.usual) }}円</span>{% endif %}</td></tr>{% endfor %}</table>
{% if picks %}<h2>PR {{ g.name }}のショップ注目アイテム</h2><div class="cards">{% for it in picks %}{{ card(it) }}{% endfor %}</div>{% endif %}
{% endblock %}"""

POKKIRI = MACROS + """{% extends "base" %}{% block body %}
<h2>あと1店舗に使える1000円ポッキリ（{{ today }}更新）</h2>
<p class="lead">お買い物マラソン・スーパーSALEの買いまわりは、1ショップで税込1,000円以上買うと1店舗にカウントされます。「欲しい物は買ったけど、あと1〜2店舗足りない」ときに、ムダになりにくい常温・日持ちする食品と日用品だけを集めました。送料無料・税込1,100円以下・レビュー平均4.0以上が条件です。</p>
{% for sec in sections %}{% if sec.goods %}<h2>{{ sec.title }}</h2><p class="note">{{ sec.note }}</p><div class="cards">{% for it in sec.goods %}{{ card(it) }}{% endfor %}</div>{% endif %}{% endfor %}
{% endblock %}"""

WORRY = MACROS + """{% extends "base" %}{% block body %}
<h2>楽天「{{ w.keyword }}」レディース服 人気ランキング（{{ today }}更新）</h2>
<p class="lead">楽天市場のレディースファッションから「{{ w.keyword }}」の商品を、レビュー件数の多い順に並べています。お店で試着する時間がないときは、サイズ感についてのレビューが多い商品が失敗しにくいです。</p>
<div class="cards">{% for it in items %}{{ card(it) }}{% else %}<p class="note">本日のデータはありません</p>{% endfor %}</div>
{% if picks %}<h2>PR ショップ注目アイテム（{{ w.label }}）</h2><p class="note">ショップが紹介に力を入れている商品のうち、レビュー平均4.0以上のもの</p>
<div class="cards">{% for it in picks %}{{ card(it) }}{% endfor %}</div>{% endif %}
<p class="note">ほかの悩み：{% for o in worries %}{% if o.slug != w.slug %}<a href="ladies-{{ o.slug }}.html">{{ o.label }}</a> {% endif %}{% endfor %}</p>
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
    worries_data = hist[-1][1].get("_worries", {})
    worries = [w for w in CFG.get("worries", []) if w["slug"] in worries_data]
    now = dt.datetime.now(dt.timezone(dt.timedelta(hours=9))).replace(tzinfo=None)
    env = Environment(loader=DictLoader({"base": BASE, "index": INDEX, "genre": GENRE, "worry": WORRY,
                                         "pokkiri": POKKIRI, "about": ABOUT}), autoescape=True)
    common = dict(site=CFG["site"], genres=CFG["genres"], worries=worries, css=CSS,
                  sale=sale_state(now), updated=today, today=today, ndays=len(hist))
    if OUT.exists():
        shutil.rmtree(OUT)
    (OUT / "genre").mkdir(parents=True)

    def render(tpl, path, root, title, desc, **kw):
        (OUT / path).write_text(env.get_template(tpl).render(
            **common, path=path, root=root, title=title, desc=desc, **kw), encoding="utf-8")

    p = CFG["picks"]
    all_rows = [r for s in data.values() for r in s["rows"]]
    risers = sorted([r for r in all_rows if (r["delta"] or 0) >= 10], key=lambda r: -r["delta"])[:8]
    lows = sorted([r for r in all_rows if r["off_pct"]], key=lambda r: -r["off_pct"])[:8]

    def pk(slugs, n):
        items = [it for sl in slugs if sl in data for it in data[sl]["pokkiri"]]
        items = sorted(shelf_stable(items), key=lambda x: -(x.get("reviewCount") or 0))
        return items[:n]

    picks = sorted([it for s in data.values() for it in s["picks"]],
                   key=lambda x: -(x.get("reviewCount") or 0))[:8]
    render("index", "index.html", "", "楽天ランキングの順位・価格推移｜お買い物マラソン前の下調べに",
           "楽天市場のランキングと価格を毎日記録。ふだんより安い商品、あと1店舗に使える1000円ポッキリ、悩み別レディース服ランキング。",
           risers=risers, lows=lows, pokkiri=pk(["food", "sweets", "drink", "daily"], 8), picks=picks)
    for s in data.values():
        g = s["genre"]
        render("genre", f"genre/{g['slug']}.html", "../", f"楽天{g['name']}ランキング 毎日更新｜順位推移とふだんの価格",
               f"楽天市場{g['name']}ランキングを毎日記録。前日比・順位推移と、ふだんより安くなっている商品がわかります。",
               g=g, rows=s["rows"], picks=s["picks"])
    sections = [
        {"title": "常温・日持ちグルメ", "note": "麺・おやつ・レトルトなど、ストックしておけるもの", "goods": pk(["food", "sweets"], 16)},
        {"title": "飲み物ストック", "note": "水・お茶・コーヒーなど", "goods": pk(["drink"], 8)},
        {"title": "日用品ストック", "note": "消耗品は買いまわりの定番", "goods": pk(["daily"], 12)},
        {"title": "コスメ・美容", "note": "お試しサイズや消耗品", "goods": pk(["beauty"], 8)},
    ]
    render("pokkiri", "pokkiri.html", "", "お買い物マラソン あと1店舗に！1000円ポッキリ送料無料｜常温・日持ちグルメと日用品",
           "楽天の買いまわりで「あと1店舗」を埋める1000円ポッキリ・送料無料商品。冷凍・冷蔵を除いた常温・日持ち食品と日用品をレビュー順に。",
           sections=sections)
    for w in worries:
        items = worries_data.get(w["slug"], [])
        wp = [x for x in items if (x.get("affiliateRate") or 0) >= p["high_rate_min"]
              and (x.get("reviewAverage") or 0) >= p["review_min"]][:6]
        render("worry", f"genre/ladies-{w['slug']}.html", "../",
               f"楽天 {w['keyword']} レディース服 人気ランキング｜レビュー件数順・毎日更新",
               f"楽天市場の{w['keyword']}レディースファッションを、レビュー件数の多い順に毎日更新。サイズ感で失敗しにくい人気服がわかります。",
               w=w, items=items[:20], picks=wp)
    render("about", "about.html", "", "このサイトについて・広告表記", "運営方針と広告表記")

    urls = (["index.html", "pokkiri.html", "about.html"] + [f"genre/{g['slug']}.html" for g in CFG["genres"]]
            + [f"genre/ladies-{w['slug']}.html" for w in worries])
    (OUT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{html.escape(CFG['site']['base_url'] + u)}</loc><lastmod>{today}</lastmod></url>" for u in urls)
        + "</urlset>", encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {CFG['site']['base_url']}sitemap.xml\n")
    (OUT / ".nojekyll").write_text("")
    print(f"built {today}: {len(all_rows)} rows, risers={len(risers)}, lows={len(lows)}, worries={len(worries)}, sale={common['sale']}")


if __name__ == "__main__":
    main()
