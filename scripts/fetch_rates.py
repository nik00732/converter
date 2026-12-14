"""Забирает курсы, которые браузер не может получить напрямую (CORS), и пишет data/rates.json."""
import json, statistics, time, urllib.request, os
from datetime import datetime, timezone

FIATS = ["RUB", "KZT", "UAH", "TRY", "GEL", "AMD", "UZS", "BYN", "AED", "EUR"]
HEAD = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36",
        "Accept": "application/json", "Content-Type": "application/json"}
OUT = "data/rates.json"
KEEP = 432  # ~3 суток при запуске раз в 10 минут


def req(url, body=None):
    data = json.dumps(body).encode() if body is not None else None
    r = urllib.request.Request(url, data=data, headers=HEAD, method="POST" if body is not None else "GET")
    with urllib.request.urlopen(r, timeout=20) as resp:
        return json.loads(resp.read().decode())


def med(xs):
    return statistics.median(xs) if xs else None


def rapira():
    j = req("https://api.rapira.net/open/market/rates")
    arr = j if isinstance(j, list) else j.get("data") or []
    pairs = {}
    for it in arr:
        sym = str(it.get("symbol", "")).upper()
        p = it.get("close") or it.get("lastPrice") or it.get("price")
        try:
            p = float(p)
        except (TypeError, ValueError):
            continue
        if "/" in sym and p > 0:
            pairs[sym] = p
    if not pairs:
        raise RuntimeError("пустой ответ: " + json.dumps(j, ensure_ascii=False)[:200])
    return {"pairs": pairs}


def binance_p2p():
    out = {}
    for f in FIATS:
        row = {}
        for side in ("BUY", "SELL"):
            j = req("https://p2p.binance.com/bapi/c2c/v2/friendly/c2c/adv/search",
                    {"asset": "USDT", "fiat": f, "tradeType": side, "page": 1, "rows": 10, "payTypes": [], "publisherType": None})
            ps = [float(a["adv"]["price"]) for a in (j.get("data") or [])]
            if ps:
                row[side.lower()] = med(ps)
            time.sleep(0.4)
        if row:
            out[f] = row
    if not out:
        raise RuntimeError("нет объявлений: " + json.dumps(j, ensure_ascii=False)[:200])
    return {"fiat": out}


def bybit_p2p():
    out = {}
    for f in FIATS:
        row = {}
        for side, name in (("1", "buy"), ("0", "sell")):
            j = req("https://api2.bybit.com/fiat/otc/item/online",
                    {"tokenId": "USDT", "currencyId": f, "side": side, "size": "10", "page": "1", "payment": [], "amount": ""})
            items = (j.get("result") or {}).get("items") or []
            ps = [float(a["price"]) for a in items]
            if ps:
                row[name] = med(ps)
            time.sleep(0.4)
        if row:
            out[f] = row
    if not out:
        raise RuntimeError("нет объявлений: " + json.dumps(j, ensure_ascii=False)[:200])
    return {"fiat": out}


def main():
    try:
        with open(OUT) as fh:
            prev = json.load(fh)
    except Exception:
        prev = {}
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    sources = {}
    for name, fn in (("rapira", rapira), ("bp2p", binance_p2p), ("yp2p", bybit_p2p)):
        try:
            sources[name] = {"ok": True, "t": now, **fn()}
        except Exception as e:  # оставляем последние удачные данные и пишем ошибку
            old = (prev.get("sources") or {}).get(name) or {}
            sources[name] = {**old, "ok": False, "error": f"{type(e).__name__}: {e}"[:300], "errorAt": now}
            print(name, "ERROR", e)
    snap = {"t": now}
    for name in ("bp2p", "yp2p"):
        if sources[name].get("ok"):
            snap[name] = sources[name]["fiat"]
    if sources["rapira"].get("ok"):
        snap["rapira"] = {k: v for k, v in sources["rapira"]["pairs"].items() if k.startswith("USDT/") or k.endswith("/USDT")}
    hist = (prev.get("history") or []) + [snap]
    os.makedirs("data", exist_ok=True)
    with open(OUT, "w") as fh:
        json.dump({"updated": now, "sources": sources, "history": hist[-KEEP:]}, fh, ensure_ascii=False, separators=(",", ":"))
    print(json.dumps({k: {"ok": v.get("ok"), "error": v.get("error")} for k, v in sources.items()}, ensure_ascii=False))


if __name__ == "__main__":
    main()
