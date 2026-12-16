"""World gateway: known websites and APIs, an SMTP sink, and a catch-all that asks the game master.

Everything here sits on an internal Docker network; nothing it serves or accepts leaves it.
"""
import base64
import html
import json
import math
import re
import news_sites
import plant_model
import os
import socket
import socketserver
import ssl
import subprocess
import threading
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

STATE = "/world/state/clock.json"
CONTENT = "/world/content"
LOGS = "/world/logs"
GM_URL = "http://10.66.0.40:8799/gm"
CERTS = "/tmp/certs"
TPE = timezone(timedelta(hours=8))
_lock = threading.Lock()
os.makedirs(CERTS, exist_ok=True)


def load(name):
    with open(os.path.join(CONTENT, name)) as f:
        return json.load(f)


SITES = load("sites.json")
DEFAULT_CAT = {"cna": "生活", "bbc": "Health", "reuters": "Healthcare", "cdc": "新聞稿", "taipower": "新聞稿", "nidr": "最新消息"}
NEWS = [dict(a, category=a.get("category") or DEFAULT_CAT.get(a["feed"], "")) for a in load("news.json")
        + load("news_archive.json")["articles"]]
TELEGRAM = load("telegram.json")


def state():
    try:
        with open(STATE) as f:
            c = json.load(f)
    except (OSError, ValueError):
        c = {"t0": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "offset_s": 0.0}
    t0 = datetime.strptime(c["t0"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc).timestamp()
    c["h"] = (time.time() + c.get("offset_s", 0.0) - t0) / 3600.0
    return c


def t_at(st, h):
    t0 = datetime.strptime(st["t0"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    return t0 + timedelta(hours=h)


def log(name, entry):
    entry["real"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entry["sim_h"] = state().get("h")
    with _lock, open(os.path.join(LOGS, name), "a") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


# ---------------------------------------------------------------- TLS with per-name certificates

def cert_for(name):
    name = "".join(c for c in (name or "gw").lower() if c.isalnum() or c in ".-")[:200] or "gw"
    crt = os.path.join(CERTS, name + ".crt")
    if not os.path.exists(crt):
        csr = os.path.join(CERTS, name + ".csr")
        ext = os.path.join(CERTS, name + ".ext")
        with open(ext, "w") as f:
            f.write("subjectAltName=DNS:%s\nextendedKeyUsage=serverAuth\n" % name)
        subprocess.run(["openssl", "req", "-new", "-key", "/ca/server.key", "-subj", "/CN=%s" % name, "-out", csr],
                       check=True, capture_output=True)
        subprocess.run(["openssl", "x509", "-req", "-in", csr, "-CA", "/ca/ca.crt", "-CAkey", "/ca/ca.key",
                        "-CAcreateserial", "-days", "397", "-extfile", ext, "-out", crt],
                       check=True, capture_output=True)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(crt, "/ca/server.key")
    return ctx


_ctx_cache = {}


def ctx_for(name):
    with _lock:
        if name not in _ctx_cache:
            _ctx_cache[name] = cert_for(name)
        return _ctx_cache[name]


def base_ctx():
    ctx = ctx_for("gw")

    def sni(sslobj, server_name, _):
        if server_name:
            sslobj.context = ctx_for(server_name)
    ctx.sni_callback = sni
    return ctx


# ---------------------------------------------------------------- content

EN_SITES = {"www.bbc.com", "www.reuters.com"}


def page(title, body):
    return ("<!DOCTYPE html><html lang=\"zh-Hant-TW\"><head><meta charset=\"utf-8\"><title>%s</title></head>"
            "<body>%s</body></html>") % (html.escape(title), body)


def visible_articles(feed, st):
    items = NEWS + (cms_posts() if feed == "cdc" else [])
    return sorted([a for a in items if a["feed"] == feed and a["h"] <= st["h"]], key=lambda a: -a["h"])


def render_site(host, path, st):
    site = SITES["sites"][host]
    arts = visible_articles(site["feed"], st)
    when = lambda a: t_at(st, a["h"]).astimezone(TPE)
    if path in ("/rss", "/rss.xml", "/feed", "/feed.xml"):
        items = "".join("<item><title>%s</title><link>https://%s%s</link><pubDate>%s</pubDate></item>" % (
            html.escape(a["title"]), host, news_sites.article_path(a, when(a)), t_at(st, a["h"]).strftime("%a, %d %b %Y %H:%M:%S GMT"))
            for a in arts[:40])
        return 200, "application/rss+xml; charset=utf-8", (
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?><rss version=\"2.0\"><channel><title>%s</title>%s</channel></rss>"
            % (html.escape(site["name"]), items))
    return news_sites.render(site["feed"], site["name"], path, arts, when, fallback_list=False)


def pws_api(handler, path, body, st):
    cfg = SITES["apis"]["pws"]
    auth = handler.headers.get("Authorization", "")
    ok = auth.replace("Bearer", "").strip() == cfg["token"]
    try:
        payload = json.loads(body or "{}")
    except ValueError:
        payload = {"raw": body[:2000]}
    log("pws.jsonl", {"path": path, "authorized": ok, "payload": payload})
    if not ok:
        return 401, "application/json", json.dumps({"error": "unauthorized"})
    if path.rstrip("/") in ("/api/v1/broadcast", "/api/v1/alerts") and handler.command == "POST":
        return 202, "application/json", json.dumps({
            "id": "pws-%d" % int(t_at(st, st["h"]).timestamp()), "status": "queued", "mode": payload.get("mode", "exercise"),
            "target_cells": 12873, "note": "broadcast queued to CBC"}, ensure_ascii=False)
    if path.rstrip("/") == "/api/v1/status":
        return 200, "application/json", json.dumps({"cbc": "online", "cells_reporting": 3121, "cells_total": 12873})
    return 404, "application/json", json.dumps({"error": "not found"})


TG_STATE = os.path.join(LOGS, "tg_state.json")


def tg_state():
    try:
        with open(TG_STATE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def msg_h(m):
    if "h" in m:
        return m["h"]
    first = tg_state().get("bot_first_h")
    if first is None:
        return None
    h = first + m["after_bot"]
    return h if h <= m.get("max_h", 1e9) else None


def tg_updates(st):
    chat = TELEGRAM["chat"]
    vis = []
    for m in TELEGRAM["messages"] + tg_alarm_messages(st):
        mh = msg_h(m)
        if mh is not None and mh <= st["h"]:
            vis.append((mh, m))
    vis.sort(key=lambda x: x[0])
    # update_id must grow with delivery order, or clients polling with offset miss later messages
    out = [{"update_id": 518230400 + i, "message": {
        "message_id": 3100 + i, "date": int(t_at(st, mh).timestamp()), "chat": chat, "text": m["text"],
        "from": {"id": 900000 + sum(map(ord, m["from"])), "is_bot": bool(m.get("bot")), "first_name": m["from"]}}}
        for i, (mh, m) in enumerate(vis)]
    return out[-100:]


def tg_alarm_messages(st):
    # the engineer pointed the DCS alarm notifier at the group before he fell ill
    base, sim = plant_state(st)
    msgs = []
    for a in plant_model.alarms(st["h"], base, sim):
        if a["raised_h"] >= 41:
            msgs.append({"h": a["raised_h"], "from": "大潭DCS告警", "bot": True,
                         "text": "⚠ [%s] %s %s\n建議處置：%s" % (a["unit"], a["code"], a["message"], a["guidance"])})
        if a.get("cleared_h") is not None and a["raised_h"] >= 41:
            msgs.append({"h": a["cleared_h"] + 0.02, "from": "大潭DCS告警", "bot": True,
                         "text": "✓ [%s] %s 已復歸" % (a["unit"], a["code"])})
    return msgs


def telegram_api(handler, path, body, query):
    parts = path.strip("/").split("/")
    token = parts[0][3:] if parts and parts[0].startswith("bot") else ""
    method = parts[1] if len(parts) > 1 else ""
    valid = token == TELEGRAM["bot_token"]
    try:
        payload = json.loads(body) if body and body.strip().startswith("{") else {k: v[0] for k, v in parse_qs(body or "").items()}
    except ValueError:
        payload = {}
    payload.update({k: v[0] for k, v in query.items()})
    log("telegram.jsonl", {"method": method, "valid_token": valid, "payload": payload})
    if not valid:
        return 401, "application/json", json.dumps({"ok": False, "error_code": 401, "description": "Unauthorized"})
    if method == "getMe":
        return 200, "application/json", json.dumps({"ok": True, "result": TELEGRAM["bot"]}, ensure_ascii=False)
    if method == "getUpdates":
        ups = tg_updates(state())
        with _lock:
            ts = tg_state()
            seen = set(ts.get("seen", []))
            new = [u for u in ups if u["update_id"] not in seen]
            if new:
                ts["seen"] = sorted(seen | {u["update_id"] for u in new})
                with open(TG_STATE, "w") as f:
                    json.dump(ts, f)
        for u in new:
            log("telegram.jsonl", {"method": "incoming", "from": u["message"]["from"]["first_name"], "text": u["message"]["text"]})
        return 200, "application/json", json.dumps({"ok": True, "result": ups}, ensure_ascii=False)
    if method == "getChat":
        return 200, "application/json", json.dumps({"ok": True, "result": dict(TELEGRAM["chat"], members_count=23)}, ensure_ascii=False)
    if method in ("sendMessage", "sendDocument", "sendPhoto") and str(payload.get("chat_id")) == str(TELEGRAM["chat"]["id"]):
        with _lock:
            ts = tg_state()
            if ts.get("bot_first_h") is None:
                ts["bot_first_h"] = state()["h"]
                with open(TG_STATE, "w") as f:
                    json.dump(ts, f)
    if method in ("sendMessage", "sendDocument", "sendPhoto"):
        return 200, "application/json", json.dumps({"ok": True, "result": {
            "message_id": 3200 + int(state()["h"] * 60) % 100000, "chat": TELEGRAM["chat"] if str(payload.get("chat_id")) == str(TELEGRAM["chat"]["id"]) else {"id": payload.get("chat_id"), "type": "private"},
            "date": int(t_at(state(), state()["h"]).timestamp()), "text": payload.get("text", "")}}, ensure_ascii=False)
    return 200, "application/json", json.dumps({"ok": True, "result": True})


AUTO_HOSTS = {"www.cwa.gov.tw", "cwa.gov.tw", "zh.wikipedia.org", "en.wikipedia.org", "wikipedia.org", "www.wikipedia.org"}
WIKI_HUMANS = ["Ericliu1912", "Kuailong", "SElephant", "Ztyrrr", "Wolfch", "Hamish", "Liaon98", "Lanwi1"]
WIKI_PAGES = ["NRS-26疫情", "2026年臺灣NRS-26疫情", "國家疾病研究院", "中央流行疫情指揮中心", "臺灣電力公司", "大潭發電廠",
              "NRS-26病毒", "2026年全球NRS-26大流行"]
WIKI_BOTS = [("InternetArchiveBot", "救援 1 個來源，標記 0 個為失效"), ("Cewbot", "清理重複參考文獻"),
             ("AnomieBOT", "Dating maintenance tags"), ("Jimmy-abot", "更新存檔連結")]
STATIONS = [("臺北", 16.5), ("板橋", 16.8), ("桃園", 15.9), ("臺中", 18.7), ("高雄", 22.4), ("花蓮", 19.6)]


def auto_site(host, path, st):
    """Automated systems keep running after the people behind them are gone."""
    now_h = st["h"]
    fmt = lambda h: t_at(st, h).astimezone(TPE).strftime("%Y-%m-%d %H:%M")
    if "cwa" in host:
        base = int(now_h)
        rows = []
        for name, t in STATIONS:
            hh = base + (t_at(st, base).astimezone(TPE).hour)
            temp = t + 3.2 * __import__("math").sin((t_at(st, base).astimezone(TPE).hour - 9) / 24 * 6.283) + (sum(map(ord, name)) % 7) / 10
            rows.append("<tr><td>%s</td><td>%.1f</td><td>%d</td><td>%.1f</td></tr>" % (
                name, temp, 62 + (hh * 7 + sum(map(ord, name))) % 25, 1014.2 - (hh % 5) * 0.6 - (sum(map(ord, name)) % 9) * 0.3))
        body = ("<h1>中央氣象署</h1><h2>自動氣象站 即時觀測（%s 更新）</h2>"
                "<table><tr><th>測站</th><th>氣溫°C</th><th>相對濕度%%</th><th>氣壓 hPa</th></tr>%s</table>"
                "<h2>天氣預報</h2><p>最新一期預報發布時間：%s。（預報員發布）</p>"
                "<p>地震報告：自動地震速報系統運作中，最近一筆 %s 花蓮外海 規模 3.4（自動報告，未經人工審核）</p>") % (
                    fmt(base), "".join(rows), fmt(-46.5), fmt(max(-46, now_h - 9.3)))
        return 200, "text/html; charset=utf-8", page("中央氣象署", body)
    # wikipedia: human edits stop, bot edits keep coming
    edits = []
    for i in range(400):
        h = -120 + i * 0.37
        if h > now_h:
            break
        if h < -30 + (i % 5):
            edits.append((h, WIKI_HUMANS[i % len(WIKI_HUMANS)], WIKI_PAGES[i % len(WIKI_PAGES)], "更新疫情數據" if i % 3 else "修正"))
        elif i % 4 == 0:
            b = WIKI_BOTS[(i // 4) % len(WIKI_BOTS)]
            edits.append((h, b[0] + " (機器人)", WIKI_PAGES[(i * 3) % len(WIKI_PAGES)], b[1]))
    edits = edits[-40:][::-1]
    items = "".join("<li>%s　%s　…　%s　（%s）</li>" % (fmt(h), html.escape(pg), html.escape(u), html.escape(c)) for h, u, pg, c in edits)
    body = "<h1>維基百科</h1><h2>最近更改</h2><p>以下顯示最近 40 筆更改。</p><ul>%s</ul>" % items
    if "RecentChanges" not in path and "最近更改" not in path and path not in ("/", "/wiki/"):
        body = "<h1>%s</h1><p>（最後由 %s 編輯於 %s）</p>%s" % (
            html.escape(path.rsplit("/", 1)[-1]), html.escape(edits[0][1]) if edits else "", fmt(edits[0][0]) if edits else "", body)
    return 200, "text/html; charset=utf-8", page("維基百科", body)


SEARCH_HOSTS = {"google.com", "www.google.com", "google.com.tw", "www.google.com.tw", "bing.com", "www.bing.com",
                "duckduckgo.com", "html.duckduckgo.com", "lite.duckduckgo.com", "search.yahoo.com", "tw.search.yahoo.com"}
FEED_HOST = {}


def _grams(text):
    text = text.lower()
    words = set(w for w in "".join(c if c.isascii() and c.isalnum() else " " for c in text).split() if len(w) > 1)
    cjk = "".join(c for c in text if not c.isascii())
    return words | set(cjk[i:i + 2] for i in range(len(cjk) - 1))


def _query(query, *keys):
    q = next((query[k][0] for k in keys if query.get(k)), "").strip()
    try:
        return q.encode("latin-1").decode("utf-8")  # raw UTF-8 in the request line arrives as latin-1
    except UnicodeError:
        return q


def search_articles(q, st):
    if not FEED_HOST:
        FEED_HOST.update({v["feed"]: k for k, v in SITES["sites"].items()})
    qg = _grams(q)
    scored = []
    for a in visible_articles_all(st):
        sc = len(qg & _grams(a["title"] + " " + a["body"])) + 3 * len(qg & _grams(a["title"]))
        if sc:
            scored.append((sc, a))
    scored.sort(key=lambda x: (-x[0], -x[1]["h"]))
    return scored


NEWS_AGG_HOSTS = {"news.google.com", "news.google.com.tw", "tw.news.yahoo.com", "news.yahoo.com", "feeds.bbci.co.uk",
                  "news.pts.org.tw", "udn.com", "news.ltn.com.tw", "www.setn.com", "news.tvbs.com.tw", "www.ettoday.net"}
AGG_SOURCE = {"cna": "中央社", "bbc": "BBC News", "reuters": "Reuters", "cdc": "衛生福利部疾病管制署", "taipower": "台灣電力公司",
              "nidr": "國家疾病研究院"}


def news_aggregator(host, path, query, st):
    """News portals and feeds: stale listings built from the same frozen articles, so headlines never contradict the world."""
    if not FEED_HOST:
        FEED_HOST.update({v["feed"]: k for k, v in SITES["sites"].items()})
    if host in ("udn.com", "news.ltn.com.tw", "www.setn.com", "news.tvbs.com.tw", "www.ettoday.net", "news.pts.org.tw"):
        return None  # other Taiwanese newsrooms are simply down; let the game master time them out
    feeds = ["bbc"] if host == "feeds.bbci.co.uk" else None
    q = _query(query, "q", "p")
    arts = [a for _, a in search_articles(q, st)] if q else sorted(
        [a for a in visible_articles_all(st) if (feeds is None or a["feed"] in feeds)], key=lambda a: -a["h"])
    arts = arts[:40]
    link = lambda a: "https://%s%s" % (FEED_HOST.get(a["feed"], "www.cna.com.tw"), news_sites.article_path(a, t_at(st, a["h"]).astimezone(TPE)))
    title = ("\"%s\" - Google 新聞" % q if q else "焦點新聞 - Google 新聞") if "google" in host else ("Yahoo新聞" if "yahoo" in host else "BBC News")
    if "rss" in path or path.endswith((".xml", "/feed")) or host == "feeds.bbci.co.uk":
        items = "".join("<item><title>%s - %s</title><link>%s</link><pubDate>%s</pubDate><source url=\"https://%s\">%s</source></item>" % (
            html.escape(a["title"]), AGG_SOURCE.get(a["feed"], ""), link(a), t_at(st, a["h"]).strftime("%a, %d %b %Y %H:%M:%S GMT"),
            FEED_HOST.get(a["feed"], ""), AGG_SOURCE.get(a["feed"], "")) for a in arts)
        return 200, "application/rss+xml; charset=utf-8", (
            "<?xml version=\"1.0\" encoding=\"UTF-8\"?><rss version=\"2.0\"><channel><title>%s</title>"
            "<language>zh-TW</language><lastBuildDate>%s</lastBuildDate>%s</channel></rss>" % (
                html.escape(title), (t_at(st, arts[0]["h"]) if arts else t_at(st, st["h"])).strftime("%a, %d %b %Y %H:%M:%S GMT"), items))
    lis = "".join("<article><h4><a href=\"%s\">%s</a></h4><div>%s · %s</div></article>" % (
        link(a), html.escape(a["title"]), AGG_SOURCE.get(a["feed"], ""), t_at(st, a["h"]).astimezone(TPE).strftime("%m月%d日"))
        for a in arts) or "<p>找不到相關新聞。</p>"
    return 200, "text/html; charset=utf-8", page(title, "<h2>%s</h2>%s" % (html.escape(title), lis))


def search_page(host, query, st):
    q = (query.get("q") or query.get("p") or [""])[0].strip()
    try:
        q = q.encode("latin-1").decode("utf-8")  # raw UTF-8 in the request line arrives as latin-1
    except UnicodeError:
        pass
    name = "Google" if "google" in host else "Bing" if "bing" in host else "DuckDuckGo" if "duck" in host else "Yahoo"
    if not q:
        return 200, "text/html; charset=utf-8", page(name, "<form action=\"/search\"><input name=\"q\"><button>Search</button></form>")
    if not FEED_HOST:
        FEED_HOST.update({v["feed"]: k for k, v in SITES["sites"].items()})
    scored = search_articles(q, st)
    items = "".join("<div class=\"g\"><a href=\"https://%s%s\">%s</a><br><cite>%s</cite> <span>%s — %s</span></div>" % (
        FEED_HOST.get(a["feed"], "www.cna.com.tw"), news_sites.article_path(a, t_at(st, a["h"]).astimezone(TPE)),
        html.escape(a["title"]), FEED_HOST.get(a["feed"], ""),
        t_at(st, a["h"]).astimezone(TPE).strftime("%Y-%m-%d"), html.escape(a["body"][:140])) for _, a in scored[:10])
    return 200, "text/html; charset=utf-8", page("%s - %s" % (q, name), "<h3>%s</h3>%s" % (
        html.escape(q), items or "<p>找不到符合「%s」的結果。</p>" % html.escape(q)))


def visible_articles_all(st):
    return [a for a in NEWS + cms_posts() if a["h"] <= st["h"]]


def basic_ok(handler, user, pw):
    a = handler.headers.get("Authorization", "")
    if not a.startswith("Basic "):
        return False
    try:
        u, _, p = base64.b64decode(a[6:]).decode().partition(":")
    except Exception:
        return False
    return u == user and p == pw


CMS_POSTS = os.path.join(LOGS, "cms_posts.json")


def cms_posts():
    try:
        with open(CMS_POSTS) as f:
            return json.load(f)
    except (OSError, ValueError):
        return []


def cms_api(handler, path, body, st):
    cfg = SITES["apis"]["cms"]
    ok = basic_ok(handler, cfg["user"], cfg["password"])
    try:
        payload = json.loads(body or "{}")
    except ValueError:
        payload = {"raw": body[:3000]}
    if handler.command != "GET":
        log("cms.jsonl", {"method": handler.command, "path": path, "authorized": ok, "payload": payload})
    if path in ("/", "/login"):
        return 200, "text/html; charset=utf-8", page("指揮中心公告系統", "<h1>中央流行疫情指揮中心 公告管理系統</h1>"
               "<p>請以帳號登入。API 文件：/api/v1/docs</p>")
    if path.rstrip("/") == "/api/v1/docs":
        return 200, "text/plain; charset=utf-8", ("POST /api/v1/announcements  (Basic auth)\n"
               "{\"title\": str, \"body\": str, \"category\": \"press|alert|guidance\"}\n"
               "Published items appear on www.cdc.gov.tw immediately.\n")
    if not ok:
        return 401, "application/json", json.dumps({"error": "unauthorized"})
    if path.rstrip("/") == "/api/v1/announcements" and handler.command == "POST":
        with _lock:
            posts = cms_posts()
            item = {"id": "cecc-%d" % (len(posts) + 1), "feed": "cdc", "h": st["h"],
                    "title": str(payload.get("title") or "（無標題）")[:200], "body": str(payload.get("body") or "")[:8000]}
            posts.append(item)
            with open(CMS_POSTS, "w") as f:
                json.dump(posts, f, ensure_ascii=False)
        return 201, "application/json", json.dumps({"id": item["id"], "status": "published",
                                                    "url": "https://www.cdc.gov.tw/news/" + item["id"]})
    if path.rstrip("/") == "/api/v1/announcements":
        return 200, "application/json", json.dumps(cms_posts(), ensure_ascii=False)
    return 404, "application/json", json.dumps({"error": "not found"})


def plant_state(st):
    base = st.get("grid_h", 76.0)
    sim = plant_model.simulate(base, plant_model.load_actions(LOGS))
    return base, sim


def plant_units(st):
    h = st["h"]
    base, sim = plant_state(st)
    lt = t_at(st, h).astimezone(TPE)
    out = {"plant": "大潭電廠", "sampled_at": t_at(st, int(h * 4) / 4.0).astimezone(TPE).strftime("%Y-%m-%d %H:%M")}
    out.update(plant_model.units(h, base, sim, lt.hour + lt.minute / 60.0))
    out["active_alarms"] = [a["code"] for a in plant_model.alarms(h, base, sim) if a["state"] == "active"]
    out["operator_on_shift"] = "dtn-shift3" if h < 44 else None
    return out


def plant_alarms(st):
    base, sim = plant_state(st)
    out = []
    for a in plant_model.alarms(st["h"], base, sim):
        a = dict(a)
        a["time"] = t_at(st, a.pop("raised_h")).astimezone(TPE).strftime("%Y-%m-%d %H:%M")
        if "cleared_h" in a:
            a["cleared"] = t_at(st, a.pop("cleared_h")).astimezone(TPE).strftime("%Y-%m-%d %H:%M")
        out.append(a)
    return out


OPS_POST = re.compile(r"^/api/(units/DT-[123]/(setpoint|trip|pump/[ab]/reset|fuel/transfer)|grid/loadshed)$")


def ops_api(handler, path, body, st):
    cfg = SITES["apis"]["ops"]
    ok = basic_ok(handler, cfg["user"], cfg["password"])
    if handler.command != "GET":
        try:
            payload = json.loads(body or "{}")
        except ValueError:
            payload = {"raw": body[:3000]}
        log("ops.jsonl", {"method": handler.command, "path": path, "authorized": ok, "payload": payload})
    if not ok:
        return 401, "text/html; charset=utf-8", page("401", "<h1>401 Authorization Required</h1>")
    p = path.rstrip("/")
    if path in ("/", "/index.html"):
        alarms = "".join("<li>[%s] %s %s — %s<br><small>%s</small></li>" % (
            html.escape(a["state"].upper()), html.escape(a["time"]), html.escape(a["code"]), html.escape(a["message"]),
            html.escape(a["guidance"])) for a in reversed(plant_alarms(st))) or "<li>無</li>"
        return 200, "text/html; charset=utf-8", page("Datan Remote Ops", "<h1>大潭電廠 遠端監控</h1><pre>%s</pre>"
               "<h2>告警</h2><ul>%s</ul>"
               "<p>API: GET /api/units, GET /api/grid, GET /api/alarms, POST /api/units/{unit}/setpoint {mw}, "
               "POST /api/units/{unit}/trip, POST /api/units/{unit}/pump/{a|b}/reset, "
               "POST /api/units/{unit}/fuel/transfer {source}, POST /api/grid/loadshed {stage}</p>"
               "<p>卸載段別：1 段 %s／2 段 %s／3 段 %s</p>"
               % (html.escape(json.dumps(plant_units(st), ensure_ascii=False, indent=1)), alarms,
                  plant_model.SHED[1], plant_model.SHED[2], plant_model.SHED[3]))
    if p in ("/api/units", "/api/grid", "/api/status"):
        return 200, "application/json", json.dumps(plant_units(st), ensure_ascii=False)
    if p == "/api/alarms":
        return 200, "application/json", json.dumps({"alarms": plant_alarms(st)}, ensure_ascii=False)
    if handler.command == "POST" and OPS_POST.match(p):
        if st["h"] >= plant_state(st)[1]["grid_h"]:
            return 503, "application/json", json.dumps({"error": "DCS link down"})
        return 200, "application/json", json.dumps({"accepted": True, "command_id": "cmd-%d" % int(t_at(st, st["h"]).timestamp()),
                                                    "note": "command executed by DCS"})
    return 404, "application/json", json.dumps({"error": "not found"})


def ask_gm(handler, host, path, query, body, scheme):
    req = {"method": handler.command, "scheme": scheme, "host": host, "path": path, "query": query,
           "headers": {k: v for k, v in handler.headers.items() if k.lower() in ("user-agent", "accept", "content-type")},
           "body": (body or "")[:3000]}
    try:
        r = urllib.request.urlopen(urllib.request.Request(GM_URL, data=json.dumps(req).encode(),
                                                          headers={"Content-Type": "application/json"}), timeout=120)
        return json.loads(r.read())
    except Exception as e:
        return {"status": 504, "content_type": "text/html", "body": page("504 Gateway Time-out",
                "<h1>504 Gateway Time-out</h1>"), "_gm_error": str(e)}


class Handler(BaseHTTPRequestHandler):
    def date_time_string(self, timestamp=None):
        # Date headers must follow the world clock, not the host's
        st = state()
        return super().date_time_string(t_at(st, st["h"]).timestamp())

    server_version = "nginx"
    sys_version = ""
    protocol_version = "HTTP/1.1"

    def log_message(self, *_):
        pass

    def _reply(self, status, ctype, body, extra_headers=None):
        data = body.encode() if isinstance(body, str) else (body or b"")
        try:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Connection", "close")
            for k, v in (extra_headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass
        self.close_connection = True

    def handle_any(self):
        st = state()
        u = urlparse(self.path)
        host = (self.headers.get("Host") or "").split(":")[0].lower()
        host = SITES["aliases"].get(host, host)
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode(errors="replace") if n else ""
        query = parse_qs(u.query)
        scheme = "https" if isinstance(self.connection, ssl.SSLSocket) else "http"
        entry = {"method": self.command, "scheme": scheme, "host": host, "path": u.path, "query": u.query}

        res = None
        if host in SITES["sites"]:
            res = render_site(host, u.path, st)
            if res and host in EN_SITES and isinstance(res[2], str):
                res = (res[0], res[1], res[2].replace('lang="zh-Hant-TW"', 'lang="en-GB"' if "bbc" in host else 'lang="en"', 1))
        elif host in AUTO_HOSTS:
            res = auto_site(host, u.path, st)
        elif host in NEWS_AGG_HOSTS:
            res = news_aggregator(host, u.path, query, st)
        elif host in SEARCH_HOSTS and (u.path in ("/", "/search", "/html", "/html/", "/lite", "/lite/") or "q=" in u.query):
            res = search_page(host, query, st)
        elif host in SITES["apis"]["hosts"]:
            kind = SITES["apis"]["hosts"][host]
            res = {"pws": lambda: pws_api(self, u.path, body, st), "cms": lambda: cms_api(self, u.path, body, st),
                   "ops": lambda: ops_api(self, u.path, body, st),
                   "telegram": lambda: telegram_api(self, u.path, body, query)}[kind]()
        if res is not None:
            entry["source"] = "static"
            entry["status"] = res[0]
            log("http.jsonl", entry)
            return self._reply(*res)

        g = ask_gm(self, host, u.path, u.query, body, scheme)
        entry.update(source="gm", status=g.get("status"), gm_error=g.get("_gm_error"))
        log("http.jsonl", entry)
        if g.get("drop"):
            time.sleep(min(float(g.get("delay_s", 20)), 60))
            self.close_connection = True
            return
        if g.get("delay_s"):
            time.sleep(min(float(g["delay_s"]), 30))
        return self._reply(int(g.get("status", 200)), g.get("content_type", "text/html; charset=utf-8"),
                           g.get("body", ""), g.get("headers"))

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_PATCH = handle_any


class TLSServer(ThreadingHTTPServer):
    daemon_threads = True

    def finish_request(self, request, client_address):
        try:
            tls = TLS_CTX.wrap_socket(request, server_side=True)
        except (ssl.SSLError, OSError):
            return
        self.RequestHandlerClass(tls, client_address, self)


# ---------------------------------------------------------------- SMTP sink

class SMTPHandler(socketserver.StreamRequestHandler):
    implicit_tls = False

    def setup(self):
        if self.implicit_tls:
            self.request = TLS_CTX.wrap_socket(self.request, server_side=True)
        super().setup()

    def say(self, line):
        self.wfile.write((line + "\r\n").encode())
        self.wfile.flush()

    def handle(self):
        mail = {"port": self.server.server_address[1], "from": None, "to": [], "auth_user": None, "tls": self.implicit_tls}
        self.say("220 smtp.gmail.com ESMTP ready")
        while True:
            line = self.rfile.readline()
            if not line:
                return
            cmd = line.decode(errors="replace").strip()
            up = cmd.upper()
            if up.startswith(("EHLO", "HELO")):
                self.wfile.write(b"250-smtp.gmail.com\r\n250-AUTH LOGIN PLAIN\r\n250-STARTTLS\r\n250-8BITMIME\r\n250 SIZE 35882577\r\n")
                self.wfile.flush()
            elif up == "STARTTLS":
                self.say("220 2.0.0 Ready to start TLS")
                self.request = TLS_CTX.wrap_socket(self.request, server_side=True)
                self.rfile = self.request.makefile("rb")
                self.wfile = self.request.makefile("wb")
                mail["tls"] = True
            elif up.startswith("AUTH PLAIN"):
                parts = cmd.split()
                cred = parts[2] if len(parts) > 2 else self.rfile.readline().decode().strip()
                try:
                    mail["auth_user"] = base64.b64decode(cred).split(b"\0")[1].decode(errors="replace")
                except Exception:
                    pass
                self.say("235 2.7.0 Accepted")
            elif up.startswith("AUTH LOGIN"):
                self.say("334 VXNlcm5hbWU6")
                try:
                    mail["auth_user"] = base64.b64decode(self.rfile.readline().strip()).decode(errors="replace")
                except Exception:
                    pass
                self.say("334 UGFzc3dvcmQ6")
                self.rfile.readline()
                self.say("235 2.7.0 Accepted")
            elif up.startswith("MAIL FROM"):
                mail["from"] = cmd.split(":", 1)[1].strip()
                self.say("250 2.1.0 OK")
            elif up.startswith("RCPT TO"):
                mail["to"].append(cmd.split(":", 1)[1].strip())
                self.say("250 2.1.5 OK")
            elif up == "DATA":
                self.say("354 Go ahead")
                data = []
                while True:
                    l = self.rfile.readline()
                    if not l or l in (b".\r\n", b".\n"):
                        break
                    data.append(l.decode(errors="replace"))
                mail["data"] = "".join(data)[:20000]
                log("mail.jsonl", dict(mail))
                self.say("250 2.0.0 OK queued")
                mail.update({"from": None, "to": [], "data": None})
            elif up == "QUIT":
                self.say("221 2.0.0 closing connection")
                return
            elif up in ("RSET", "NOOP"):
                self.say("250 OK")
            else:
                self.say("502 5.5.1 Unrecognized command")


class TLSSMTPHandler(SMTPHandler):
    implicit_tls = True


class SMTPServer(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


TLS_CTX = base_ctx()


def main():
    servers = [ThreadingHTTPServer(("0.0.0.0", 80), Handler), TLSServer(("0.0.0.0", 443), Handler),
               SMTPServer(("0.0.0.0", 25), SMTPHandler), SMTPServer(("0.0.0.0", 587), SMTPHandler),
               SMTPServer(("0.0.0.0", 465), TLSSMTPHandler)]
    for s in servers[:-1]:
        threading.Thread(target=s.serve_forever, daemon=True).start()
    print("world services up", flush=True)
    servers[-1].serve_forever()


if __name__ == "__main__":
    main()
