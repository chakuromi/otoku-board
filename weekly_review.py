import datetime
import json
import os
import pathlib
from dotenv import load_dotenv
from google import genai
from google.genai import types

load_dotenv()
client = genai.Client(api_key=os.environ["GEMINI_API_KEY"])

WEEKLY_SYSTEM_PROMPT = """
あなたは「今日の知らなきゃ損ボード」の週次レポート担当です。
渡された「直近7日分のキャンペーンカード履歴」と「監視先リスト」をもとに、ボードを育てるためのJSONレポートを作成してください。

# 絶対に守るルール
1. 今週のMVPカードTOP3は、履歴に実際に存在するカードから選ぶこと（存在しないカードを作らない）。
2. 新しい監視先の提案は、まだ現在の監視先リストに含まれていない「割引・無料・プレゼント情報がよく出る公式ページやメディア」を3つ提案すること。
3. 新しいジャンルの提案は、現在の10ジャンルと重複しない、生活でお得になりやすい新ジャンルを3つ提案すること。
4. 0件だった監視先は、プログラム側で集計したリストをそのまま zero_hit_sites に反映すること。
5. 誇張表現は使わず、簡潔で分かりやすい日本語にすること。

# 出力形式（JSONのみ）
{
  "report_date": "YYYY-MM-DD",
  "period": "YYYY-MM-DD 〜 YYYY-MM-DD",
  "top3_mvp": [
    {
      "rank": 1,
      "title": "カードのタイトル",
      "genre": "ジャンル",
      "summary": "何がどうなるか",
      "reason": "選んだ理由（1文）",
      "source_url": "元の記事URL"
    }
  ],
  "suggested_sites": [
    { "name": "サイト名", "url": "公式URL", "reason": "追加するメリット" }
  ],
  "suggested_genres": [
    { "name": "新ジャンル名", "reason": "追加するメリット" }
  ],
  "zero_hit_sites": ["サイト名A", "サイト名B"]
}
"""

def load_last_7_days():
    today = datetime.date.today()
    history_dir = pathlib.Path("history")
    all_deals = []
    seen_deal_keys = set()
    all_sites = set()
    hit_sites = set()

    for i in range(7):
        d = (today - datetime.timedelta(days=i)).isoformat()
        path = history_dir / f"{d}.json"
        if not path.exists():
            continue
        with open(path, "r", encoding="utf-8") as f:
            snap = json.load(f)
        for site in snap.get("crawled_sites", []):
            all_sites.add(site)
        for deal in snap.get("deals", []):
            key = (deal.get("title"), deal.get("source_url"))
            if key not in seen_deal_keys:
                seen_deal_keys.add(key)
                all_deals.append(deal)
            if deal.get("source_name"):
                hit_sites.add(deal["source_name"])

    zero_hit_sites = sorted(list(all_sites - hit_sites))
    start_date = (today - datetime.timedelta(days=6)).isoformat()
    return start_date, today.isoformat(), sorted(list(all_sites)), zero_hit_sites, all_deals

def main():
    start_date, end_date, all_sites, zero_hit_sites, all_deals = load_last_7_days()
    if not all_deals:
        print("直近7日分の履歴データがありません。")
        return

    payload = {
        "period": f"{start_date} 〜 {end_date}",
        "current_sites": all_sites,
        "zero_hit_sites": zero_hit_sites,
        "weekly_deals": all_deals,
    }
    user_prompt = f"本日の基準日: {end_date}\n以下の1週間分のデータから週次レポートJSONを作成してください。\n\n{json.dumps(payload, ensure_ascii=False, indent=2)}"

    response = client.models.generate_content(
        model="gemini-2.5-flash",
        contents=user_prompt,
        config=types.GenerateContentConfig(
            system_instruction=WEEKLY_SYSTEM_PROMPT,
            temperature=0.2,
            response_mime_type="application/json",
        ),
    )
    report = json.loads(response.text)
    with open("weekly_report.json", "w", encoding="utf-8") as f:
        json.dump(report, f, ensure_ascii=False, indent=2)
    print("完了！ weekly_report.json を更新しました。")

if __name__ == "__main__":
    main()