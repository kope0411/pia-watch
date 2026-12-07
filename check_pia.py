"""チケットぴあの販売状況を監視し、「予定枚数終了」以外になったら通知する。

通知先は環境変数で切り替え:
  NTFY_TOPIC          … ntfy.sh のトピック名（スマホの ntfy アプリで購読）
  LINE_CHANNEL_TOKEN  … LINE Messaging API のチャネルアクセストークン
  LINE_USER_ID        … 送り先の自分の userId（Uxxxxxxxx...）
どちらか（または両方）を設定する。
"""
import json
import os
import re
import sys
import urllib.request

URL = "https://t.pia.jp/pia/ticketInformation.do?eventCd=2690239&rlsCd=002"
SOLD_OUT = "予定枚数終了"
# 買えるときに出やすい文言（どれか1つでも出たら「買える」とみなす）
AVAILABLE_HINTS = ["販売中", "残りわずか", "△", "○", "受付中"]
STATE_FILE = os.environ.get("STATE_FILE", "last_state.txt")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ja"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")


def judge(html: str) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", "", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    seats = re.findall(r"(\d{1,3}(?:,\d{3})*円)\s*(?:※[^円]*?)?\s*(予定枚数終了|販売中|残りわずか|受付中|△|○|×)", text)
    if "全席指定" not in text and SOLD_OUT not in text:
        return "unknown"  # ページ構造が変わった／ブロックされた
    if any(s[1] != SOLD_OUT and s[1] != "×" for s in seats):
        return "available"
    if any(h in text for h in AVAILABLE_HINTS) and text.count(SOLD_OUT) < 2:
        return "available"
    return "soldout"


def notify(msg: str) -> None:
    topic = os.environ.get("NTFY_TOPIC")
    if topic:
        req = urllib.request.Request(
            f"https://ntfy.sh/{topic}", data=msg.encode(),
            headers={"Title": "Ticket alert", "Priority": "urgent", "Click": URL})
        urllib.request.urlopen(req, timeout=15)
    token, uid = os.environ.get("LINE_CHANNEL_TOKEN"), os.environ.get("LINE_USER_ID")
    if token and uid:
        body = json.dumps({"to": uid, "messages": [{"type": "text", "text": msg}]}).encode()
        req = urllib.request.Request(
            "https://api.line.me/v2/bot/message/push", data=body,
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=15)


def main() -> None:
    try:
        state = judge(fetch(URL))
    except Exception as e:  # 一時的なエラーは黙ってスキップ
        print("fetch error:", e)
        return
    prev = open(STATE_FILE).read().strip() if os.path.exists(STATE_FILE) else ""
    print("state:", state, "(prev:", prev or "-", ")")
    if state == "available" and prev != "available":
        notify(f"🎫 チケットが買えるかも！今すぐ確認\n{URL}")
    if state != "unknown":
        open(STATE_FILE, "w").write(state)
    if "--test" in sys.argv:
        notify(f"テスト通知です（現在: {state}）")


if __name__ == "__main__":
    # LOOP=5 なら 60秒おきに5回チェック（GitHubの5分間隔を1分間隔にするため）
    import time
    loops = int(os.environ.get("LOOP", "1"))
    for i in range(loops):
        main()
        if i < loops - 1:
            time.sleep(60)
