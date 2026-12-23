import asyncio
import datetime
import json
import os
import pathlib
from dotenv import load_dotenv
from playwright.async_api import async_playwright
from google import genai
from google.genai import types

load_dotenv()
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

TARGET_SITES = [
    {"name": "PR TIMES（キャンペーン検索）", "url": "https://prtimes.jp/main/html/searchrlp/company_id/0?keyword=%E3%82%AD%E3%83%A3%E3%83%B3%E3%83%9A%E3%83%BC%E3%83%B3"},
    {"name": "マクドナルド キャンペーン", "url": "https://www.mcdonalds.co.jp/campaign/"},
    {"name": "セブン-イレブン キャンペーン", "url": "https://www.sej.co.jp/cmp/"},
    {"name": "ローソン キャンペーン", "url": "https://www.lawson.co.jp/campaign/"},
]

BLOCKED_RESOURCE_TYPES = {"image", "media", "font", "stylesheet"}
BLOCKED_DOMAINS = [
    "doubleclick.net", "googlesyndication.com", "google-analytics.com",
    "googletagmanager.com", "adservice.google.com", "facebook.net",
    "twitter.com", "x.com", "ads.", "banner"
]

async def block_heavy_resources(route):
    request = route.request
    if request.resource_type in BLOCKED_RESOURCE_TYPES:
        await route.abort()
        return
    if any(domain in request.url.lower() for domain in BLOCKED_DOMAINS):
        await route.abort()
        return
    await route.continue_()

async def fetch_site_text(context, site):
    page = await context.new_page()
    try:
        await page.goto(site["url"], wait_until="domcontentloaded", timeout=15000)
        await page.wait_for_timeout(1500)
        text = await page.evaluate("() => document.body.innerText")
        cleaned_text = "\n".join(line.strip() for line in text.splitlines() if line.strip())
        return {
            "source_name": site["name"],
            "source_url": site["url"],
            "content": cleaned_text[:8000]
        }
    except Exception as e:
        print(f"[スキップ] {site['name']} の取得に失敗: {e}")
        return None
    finally:
        await page.close()

async def crawl_all_sites():
    results = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(headless=True)
        context = await browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
        )
        await context.route("**/*", block_heavy_resources)
        for site in TARGET_SITES:
            print(f"巡回中: {site['name']} ...")
            data = await fetch_site_text(context, site)
            if data:
                results.append(data)
        await browser.close()
    return results

def generate_deals_json(crawled_data):
    today_str = datetime.date.today().isoformat()
    with open("system_prompt.txt", "r", encoding="utf-8") as f:
        system_prompt = f.read()
    articles_payload = json.dumps(crawled_data, ensure_ascii=False, indent=2)
    user_prompt = f"本日の基準日: {today_str}\n\n以下の巡回データからルールに従ってJSONを作成してください。\n\n{articles_payload}"
    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=system_prompt,
            temperature=0.0,
            response_mime_type="application/json",
        ),
    )
    return json.loads(response.text)

async def main():
    crawled_data = await crawl_all_sites()
    if not crawled_data:
        print("取得できたサイトがありませんでした。")
        return
    deals_data = generate_deals_json(crawled_data)
    with open("deals.json", "w", encoding="utf-8") as f:
        json.dump(deals_data, f, ensure_ascii=False, indent=2)

    history_dir = pathlib.Path("history")
    history_dir.mkdir(exist_ok=True)
    today_str = datetime.date.today().isoformat()
    daily_snapshot = {
        "date": today_str,
        "crawled_sites": [s["name"] for s in TARGET_SITES],
        "deals": deals_data.get("deals", []),
    }
    with open(history_dir / f"{today_str}.json", "w", encoding="utf-8") as f:
        json.dump(daily_snapshot, f, ensure_ascii=False, indent=2)
    print("完了！ deals.json と履歴を保存しました。")

if __name__ == "__main__":
    asyncio.run(main())