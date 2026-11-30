"""다니 한자노트 앱의 '다니의 추천' 상품 목록(danikanji/products.json)을 만든다.

쿠팡 파트너스 Open API(상품 검색)를 HMAC 서명으로 호출한다. 키는 GitHub Secrets 에만 둔다.
  COUPANG_ACCESS_KEY, COUPANG_SECRET_KEY (환경 변수)

사용:
  python danikanji_coupang.py <out.json>                 # 실제 API 호출
  python danikanji_coupang.py <out.json> --fixture a.json # 저장된 API 응답으로 변환만 시험

API 문서: https://partners.coupang.com/#help/open-api
  GET /products/search  keyword(필수), limit(최대 10), imageSize. 1분당 최대 50회.
  subId 는 쓰지 않는다(등록하지 않은 채널 아이디는 정산에서 제외됨).
"""
import datetime
import hashlib
import hmac
import json
import os
import sys
import time
import urllib.parse
import urllib.request

DOMAIN = "https://api-gateway.coupang.com"
SEARCH_PATH = "/v2/providers/affiliate_open_api/apis/openapi/v1/products/search"

# (검색어, 앱에 보이는 주제). 사용자 선택(2026-11-28): 일본어·한자 교재, JLPT 문제집.
TOPICS = [
    ("일본어 한자 교재", "한자 교재"),
    ("JLPT 문제집", "JLPT 문제집"),
]
PER_TOPIC = 10
MAX_ITEMS = 12
IMAGE_SIZE = "230x230"
DISCLOSURE = "이 추천은 쿠팡 파트너스 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다."


def authorization(method: str, path: str, query: str, access_key: str, secret_key: str) -> str:
    signed_date = time.strftime("%y%m%dT%H%M%SZ", time.gmtime())
    message = signed_date + method + path + query
    signature = hmac.new(secret_key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()
    return f"CEA algorithm=HmacSHA256, access-key={access_key}, signed-date={signed_date}, signature={signature}"


def search(keyword: str, access_key: str, secret_key: str) -> dict:
    query = urllib.parse.urlencode(
        {"keyword": keyword, "limit": PER_TOPIC, "imageSize": IMAGE_SIZE}, quote_via=urllib.parse.quote
    )
    req = urllib.request.Request(
        f"{DOMAIN}{SEARCH_PATH}?{query}",
        headers={
            "Authorization": authorization("GET", SEARCH_PATH, query, access_key, secret_key),
            "Content-Type": "application/json;charset=UTF-8",
        },
    )
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def safe_url(u: str, hosts: tuple) -> bool:
    p = urllib.parse.urlparse(u or "")
    return p.scheme == "https" and any(p.hostname == h or (p.hostname or "").endswith("." + h) for h in hosts)


def to_items(responses: list) -> list:
    """[(주제, API 응답)] → 앱용 목록. 주제를 번갈아 섞고 같은 상품은 한 번만 넣는다."""
    per_topic = []
    for topic, resp in responses:
        if str(resp.get("rCode")) != "0":
            raise RuntimeError(f"API 오류({topic}): rCode={resp.get('rCode')} {resp.get('rMessage')}")
        rows = []
        for p in (resp.get("data") or {}).get("productData") or []:
            item = {
                "id": str(p.get("productId", "")),
                "name": str(p.get("productName", "")).strip(),
                "price": int(p.get("productPrice") or 0),
                "image": p.get("productImage", ""),
                "url": p.get("productUrl", ""),
                "rocket": bool(p.get("isRocket")),
                "topic": topic,
            }
            if not item["id"] or not item["name"] or item["price"] <= 0:
                continue
            if not safe_url(item["url"], ("coupang.com", "coupa.ng")) or not safe_url(item["image"], ("coupang.com", "coupangcdn.com")):
                continue
            rows.append(item)
        per_topic.append(rows)
    out, seen = [], set()
    for i in range(max((len(r) for r in per_topic), default=0)):
        for rows in per_topic:
            if i < len(rows) and rows[i]["id"] not in seen and len(out) < MAX_ITEMS:
                seen.add(rows[i]["id"])
                out.append(rows[i])
    return out


def main() -> int:
    if len(sys.argv) < 2:
        print(__doc__)
        return 2
    out_path = sys.argv[1]
    if "--fixture" in sys.argv:
        with open(sys.argv[sys.argv.index("--fixture") + 1], encoding="utf-8") as f:
            fixture = json.load(f)
        responses = [(topic, fixture) for _, topic in TOPICS]
    else:
        ak = os.environ.get("COUPANG_ACCESS_KEY", "").strip()
        sk = os.environ.get("COUPANG_SECRET_KEY", "").strip()
        if not ak or not sk:
            # 키가 아직 없으면 실패로 끝내지 않고 기존 목록(손으로 만든 고정 링크)을 그대로 둔다.
            print("::warning::COUPANG_ACCESS_KEY / COUPANG_SECRET_KEY 가 없어 기존 목록을 그대로 둡니다(GitHub Secrets 확인).")
            return 0
        responses = []
        for keyword, topic in TOPICS:
            responses.append((topic, search(keyword, ak, sk)))
            time.sleep(2)
    items = to_items(responses)
    if not items:
        print("상품이 0개라 파일을 바꾸지 않습니다.", file=sys.stderr)
        return 1
    feed = {
        "version": 1,
        "updatedAt": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "disclosure": DISCLOSURE,
        "items": items,
    }
    with open(out_path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(feed, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print(f"{len(items)}개 → {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
