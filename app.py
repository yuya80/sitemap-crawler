from flask import Flask, request, jsonify, send_file
import urllib.request
import xml.etree.ElementTree as ET
from urllib.parse import urljoin
import gzip
import io

app = Flask(__name__)

SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def fetch_url(url):
    """URLからコンテンツを取得（gzip対応）"""
    req = urllib.request.Request(url, headers={"User-Agent": "SitemapCrawler/1.0"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        data = resp.read()
        if url.endswith(".gz"):
            data = gzip.decompress(data)
        return data


def parse_sitemap(url, visited=None):
    """サイトマップを再帰的にパースし、全URLを返す"""
    if visited is None:
        visited = set()
    if url in visited:
        return []
    visited.add(url)

    try:
        data = fetch_url(url)
    except Exception as e:
        return [{"error": f"{url} の取得に失敗: {str(e)}"}]

    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return [{"error": f"{url} のXMLパースに失敗"}]

    urls = []

    # サイトマップインデックスの場合（入れ子のサイトマップ）
    for sitemap in root.findall(f"{SITEMAP_NS}sitemap"):
        loc = sitemap.find(f"{SITEMAP_NS}loc")
        if loc is not None and loc.text:
            urls.extend(parse_sitemap(loc.text.strip(), visited))

    # 通常のURL一覧
    for url_elem in root.findall(f"{SITEMAP_NS}url"):
        loc = url_elem.find(f"{SITEMAP_NS}loc")
        lastmod = url_elem.find(f"{SITEMAP_NS}lastmod")
        changefreq = url_elem.find(f"{SITEMAP_NS}changefreq")
        priority = url_elem.find(f"{SITEMAP_NS}priority")

        if loc is not None and loc.text:
            urls.append({
                "url": loc.text.strip(),
                "lastmod": lastmod.text.strip() if lastmod is not None and lastmod.text else "",
                "changefreq": changefreq.text.strip() if changefreq is not None and changefreq.text else "",
                "priority": priority.text.strip() if priority is not None and priority.text else "",
            })

    return urls


@app.route("/")
def index():
    return send_file("index.html")


@app.route("/api/crawl", methods=["POST"])
def crawl():
    data = request.get_json()
    base_url = data.get("url", "").strip().rstrip("/")
    if not base_url:
        return jsonify({"error": "URLを入力してください"}), 400

    # robots.txt からサイトマップURLを探す
    sitemap_urls = []
    try:
        robots_url = urljoin(base_url + "/", "robots.txt")
        robots_data = fetch_url(robots_url).decode("utf-8", errors="ignore")
        for line in robots_data.splitlines():
            if line.strip().lower().startswith("sitemap:"):
                sm_url = line.split(":", 1)[1].strip()
                if sm_url:
                    sitemap_urls.append(sm_url)
    except Exception:
        pass

    # robots.txt にサイトマップがなければデフォルトを試す
    if not sitemap_urls:
        sitemap_urls = [urljoin(base_url + "/", "sitemap.xml")]

    all_urls = []
    errors = []
    for sm_url in sitemap_urls:
        results = parse_sitemap(sm_url)
        for r in results:
            if "error" in r:
                errors.append(r["error"])
            else:
                all_urls.append(r)

    # 重複除去（URL順を保持）
    seen = set()
    unique_urls = []
    for u in all_urls:
        if u["url"] not in seen:
            seen.add(u["url"])
            unique_urls.append(u)

    return jsonify({"urls": unique_urls, "errors": errors, "count": len(unique_urls)})


if __name__ == "__main__":
    import os
    port = int(os.environ.get("PORT", 5050))
    print(f"\n  → ブラウザで http://localhost:{port} を開いてください\n")
    app.run(host="0.0.0.0", port=port)
