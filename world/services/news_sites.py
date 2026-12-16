"""Frozen news and agency sites: per-site layout, URL scheme and article pages built from the article archive."""
import hashlib
import html
import re

CNA_CAT = {"政治": "aipl", "財經": "afe", "經濟": "afe", "產業": "afe", "國際": "aopl", "社會": "asoc", "生活": "ahel",
           "科技": "ait", "運動": "aspt", "體育": "aspt", "地方": "aloc", "文化": "acul", "公告": "acul", "交通": "ahel",
           "天氣": "ahel", "民生": "ahel", "醫療": "ahel", "防疫": "ahel", "重要": "firstnews"}

SITES = {
    "cna": {"lang": "zh-Hant-TW", "nav": ["首頁", "即時", "政治", "國際", "兩岸", "產經", "證券", "科技", "生活", "社會", "地方", "文化", "運動", "娛樂"],
            "latest": "即時新聞", "related": "相關新聞", "home": "首頁", "popular": "熱門新聞",
            "footer": "中央通訊社 Central News Agency　地址：10495 臺北市中山區松江路209號　客服信箱：service@cna.com.tw<br>"
                      "本網站之文字、圖片及影音，非經授權，不得轉載、公開播送或公開傳輸及利用。© 2026 CNA"},
    "cdc": {"lang": "zh-Hant-TW", "nav": ["首頁", "最新消息", "傳染病與防疫專題", "國際旅遊與健康", "預防接種", "應變整備", "法規資料", "關於CDC"],
            "latest": "新聞稿", "related": "相關資訊", "home": "首頁", "popular": "熱門資訊",
            "footer": "衛生福利部疾病管制署　地址：10050 臺北市中正區林森南路6號　民眾疾病通報及諮詢專線：1922<br>"
                      "本網站最佳瀏覽解析度為 1280x800　© 2026 Taiwan Centers for Disease Control"},
    "taipower": {"lang": "zh-Hant-TW", "nav": ["首頁", "關於台電", "新聞與公告", "資訊揭露", "電力供需", "用戶服務", "投資人專區"],
                 "latest": "新聞稿", "related": "其他新聞", "home": "首頁", "popular": "電力供需資訊",
                 "footer": "台灣電力股份有限公司　地址：100 臺北市中正區羅斯福路三段242號　客服專線：1911<br>© 2026 Taiwan Power Company"},
    "nidr": {"lang": "zh-Hant-TW", "nav": ["首頁", "關於本院", "研究單位", "最新消息", "研究成果", "資料平台", "人才招募"],
             "latest": "最新消息", "related": "其他消息", "home": "首頁", "popular": "公告",
             "footer": "國家疾病研究院 National Institute of Disease Research　地址：115 臺北市南港區研究院路二段128號<br>© 2026 NIDR"},
    "bbc": {"lang": "en-GB", "nav": ["Home", "News", "Sport", "Business", "Innovation", "Culture", "Travel", "Earth", "Video", "Live"],
            "latest": "Latest", "related": "Related", "home": "Home", "popular": "Most read",
            "footer": "Copyright 2026 BBC. All rights reserved. The BBC is not responsible for the content of external sites."},
    "reuters": {"lang": "en", "nav": ["World", "Business", "Markets", "Sustainability", "Legal", "Breakingviews", "Technology", "Investigations"],
                "latest": "Latest", "related": "Read Next", "home": "Home", "popular": "Most read",
                "footer": "All quotes delayed a minimum of 15 minutes. © 2026 Reuters. All rights reserved"},
}
CSS = ("body{font-family:system-ui,sans-serif;margin:0;color:#222}header{border-bottom:1px solid #ddd;padding:8px 24px}"
       "nav a{margin-right:14px;color:#333;text-decoration:none}main{display:flex;gap:32px;padding:16px 24px}"
       "section{flex:3}aside{flex:1;font-size:14px}footer{border-top:1px solid #ddd;padding:12px 24px;font-size:12px;color:#666}"
       "li{margin:6px 0}.meta{color:#777;font-size:13px}")


def _num(a):
    return int(hashlib.md5(a["id"].encode()).hexdigest()[:6], 16)


def article_path(a, local):
    """Each site's own URL shape for an article; local is the article's Taipei datetime."""
    f, n = a["feed"], _num(a)
    if f == "cna":
        return "/news/%s/%s%04d.aspx" % (CNA_CAT.get(a.get("category", ""), "firstnews"), local.strftime("%Y%m%d"), n % 10000)
    if f == "bbc":
        return "/news/articles/c%s%do" % (hashlib.md5(a["id"].encode()).hexdigest()[:9], n % 10)
    if f == "reuters":
        slug = re.sub(r"[^a-z0-9]+", "-", a["title"].lower()).strip("-")[:70].rstrip("-")
        return "/world/%s-%s/" % (slug, local.strftime("%Y-%m-%d"))
    if f == "cdc":
        return "/Bulletin/Detail/%s?typeid=9" % hashlib.md5(a["id"].encode()).hexdigest()[:22]
    if f == "taipower":
        return "/tw/News_Info/%d" % (17000 + n % 3000)
    return "/news/%d.html" % (2600 + n % 400)


def _fix_dateline(a, local):
    body = a["body"]
    if a["feed"] == "cna":
        body = re.sub(r"(（中央社記者[^）]{1,20}?)(\d{1,2})日電）", lambda m: "%s%d日電）" % (m.group(1), local.day), body, count=1)
    elif a["feed"] == "reuters":
        body = re.sub(r"^([A-Z][A-Za-z .,'-]{1,40}), [A-Z][a-z]{2} \d{1,2} \(Reuters\)",
                      lambda m: "%s, %s %d (Reuters)" % (m.group(1), local.strftime("%b"), local.day), body, count=1)
    return body


def _shell(feed, site_name, title, main, aside):
    s = SITES[feed]
    nav = "".join("<a href=\"/\">%s</a>" % html.escape(n) for n in s["nav"])
    return ("<!DOCTYPE html><html lang=\"%s\"><head><meta charset=\"utf-8\"><meta name=\"viewport\" content=\"width=device-width\">"
            "<title>%s</title><link rel=\"stylesheet\" href=\"/static/css/main.css\"></head><body>"
            "<header><a href=\"/\"><strong>%s</strong></a><nav>%s</nav></header>"
            "<main><section>%s</section><aside>%s</aside></main><footer>%s</footer></body></html>") % (
        s["lang"], html.escape(title), html.escape(site_name), nav, main, aside, s["footer"])


def render(feed, site_name, path, arts, when, fallback_list=True):
    """arts: visible articles newest first; when(a) -> Taipei datetime. Returns (status, ctype, body) or None."""
    s = SITES[feed]
    p = path.split("?")[0]
    if p.endswith(".css"):
        return 200, "text/css", CSS
    if p.endswith(".js"):
        return 200, "application/javascript", ""
    if p.rsplit(".", 1)[-1].lower() in ("png", "jpg", "jpeg", "gif", "svg", "ico", "woff", "woff2", "map", "webp"):
        return 404, "text/plain", "Not Found"
    by_path = {}
    for a in arts:
        by_path[article_path(a, when(a)).split("?")[0].rstrip("/")] = a
        by_path["/news/" + a["id"]] = a
    a = by_path.get(p.rstrip("/"))
    fmt = "%d %B %Y" if s["lang"].startswith("en") else "%Y/%m/%d %H:%M"
    side = "<h3>%s</h3><ol>%s</ol>" % (s["popular"], "".join(
        "<li><a href=\"%s\">%s</a></li>" % (article_path(x, when(x)), html.escape(x["title"])) for x in arts[:6]))
    if a:
        local = when(a)
        body = "".join("<p>%s</p>" % html.escape(t) for t in _fix_dateline(a, local).split("\n") if t.strip())
        rel = [x for x in arts if x is not a and x.get("category") == a.get("category")][:4] or [x for x in arts if x is not a][:4]
        main = ("<div class=\"meta\"><a href=\"/\">%s</a> › %s</div><h1>%s</h1><div class=\"meta\">%s</div>%s"
                "<h3>%s</h3><ul>%s</ul>") % (
            s["home"], html.escape(a.get("category") or s["latest"]), html.escape(a["title"]),
            local.strftime(fmt), body, s["related"],
            "".join("<li><a href=\"%s\">%s</a></li>" % (article_path(x, when(x)), html.escape(x["title"])) for x in rel))
        return 200, "text/html; charset=utf-8", _shell(feed, site_name, "%s | %s" % (a["title"], site_name), main, side)
    if re.match(r"^/(news/|world/[^/]+-\d{4}-\d{2}-\d{2}|Bulletin/Detail/|tw/News_Info/)", p) and not fallback_list:
        return 404, "text/html; charset=utf-8", _shell(feed, site_name, "404", "<h1>404</h1>", side)
    items = "".join("<li><span class=\"meta\">%s</span> <a href=\"%s\">%s</a> <span class=\"meta\">%s</span></li>" % (
        html.escape(x.get("category", "")), article_path(x, when(x)), html.escape(x["title"]), when(x).strftime(fmt))
        for x in arts[:30])
    main = "<h2>%s</h2><ul>%s</ul>" % (s["latest"], items)
    return 200, "text/html; charset=utf-8", _shell(feed, site_name, site_name, main, side)
