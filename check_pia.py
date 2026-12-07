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
STATE_FILE = os.environ.get("STATE_FILE", "last_state.txt")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0 Safari/537.36")


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "ja"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode(r.headers.get_content_charset() or "utf-8", "replace")


PRICE = re.compile(r"\d{1,3}(?:,\d{3})*円")


def seat_section(text: str) -> str:
    """公演詳細の直後〜「利用可能な決済方法」の手前（席種と価格の一覧）を切り出す。"""
    end = text.find("利用可能な決済方法")
    if end < 0:
        return ""
    start = text.rfind("詳細を閉じる", 0, end)
    return text[start if start >= 0 else 0:end]


def judge(html: str) -> str:
    text = re.sub(r"<script.*?</script>|<style.*?</style>", "", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"(?:&nbsp;|\s)+", " ", text)
    section = seat_section(text)
    prices = list(PRICE.finditer(section))
    if not prices:
        return "unknown"  # ページ構造が変わった／ブロックされた
    # 各席種＝価格から次の価格（最後は一覧の終わり）までの区間。
    # その区間に「予定枚数終了」も「×」も無ければ、文言が何であれ買える可能性ありとみなす。
    for i, m in enumerate(prices):
        seg = section[m.end():prices[i + 1].start() if i + 1 < len(prices) else len(section)]
        if SOLD_OUT not in seg and "×" not in seg:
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
    # Actions の手動実行(workflow_dispatch)時は、通知経路の確認用にテスト通知を1回送る
    if os.environ.get("GITHUB_EVENT_NAME") == "workflow_dispatch":
        try:
            notify("テスト通知です（手動実行による通知経路の確認）\n" + URL)
            print("test notification sent")
        except Exception as e:
            print("test notification error:", e)
    for i in range(loops):
        main()
        if i < loops - 1:
            time.sleep(60)
