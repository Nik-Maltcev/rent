import json
import re
import urllib.parse
import urllib.request
from datetime import datetime, timezone

token = re.search(r"^VK_SERVICE_TOKEN=(.+)$", open(".env").read(), re.M).group(1).strip()


def vk(m, p):
    url = "https://api.vk.com/method/" + m + "?" + urllib.parse.urlencode({**p, "access_token": token, "v": "5.199"})
    return json.loads(urllib.request.urlopen(url, timeout=15).read().decode("utf-8"))


for gid in [45655286, 22580415, 70190054]:
    topics = vk("board.getTopics", {"group_id": gid, "count": 20}).get("response", {}).get("items", [])
    for t in topics:
        title = t.get("title", "")
        if re.search(r"(сниму|снять|ищу)", title, re.I):
            c = vk("board.getComments", {"group_id": gid, "topic_id": t["id"], "count": 5, "sort": "desc", "extended": 1})
            if "error" in c:
                print(f"club{gid} topic {title}: ERR {c['error']['error_msg']}")
            else:
                resp = c["response"]
                print(f"=== club{gid} | Topic: {title} (total={resp['count']}) ===")
                for cm in resp["items"][:3]:
                    dt = datetime.fromtimestamp(cm["date"], timezone.utc).strftime("%Y-%m-%d %H:%M")
                    txt = re.sub(r"\s+", " ", cm.get("text", "")).strip()
                    print(f"  [{dt}] https://vk.com/id{cm['from_id']} -> {txt[:160]}")
