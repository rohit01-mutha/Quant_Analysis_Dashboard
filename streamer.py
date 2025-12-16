"""
WebSocket tick streamer for Binance Futures.
Streams trades for the configured symbols and buffers inserts into MongoDB.
Requires: websocket-client (pip install websocket-client)
"""

import json
import threading
import time
from collections import deque
from datetime import datetime

try:
    import websocket  # type: ignore
except ImportError as exc:  # pragma: no cover - dependency missing
    raise SystemExit(
        "Missing dependency websocket-client. Install with: pip install websocket-client"
    ) from exc


def _normalize_trade(msg):
    """
    Convert a Binance trade message into our tick schema.
    Binance futures trade payload example fields:
      e: 'trade', E: event time (ms), s: symbol, p: price, q: qty, T: trade time (ms)
    """
    ts = datetime.fromtimestamp(msg["T"] / 1000.0)
    return {
        "symbol": msg["s"],
        "timestamp": ts,
        "price": float(msg["p"]),
        "size": float(msg["q"]),
        "imported_at": datetime.utcnow(),
    }


def start_tick_stream(db, symbols, batch_size=500):
    """
    Start a background thread that listens to Binance trades and writes to MongoDB.
    db: Mongo database handle
    symbols: iterable of symbols like ['BTCUSDT', 'ETHUSDT']
    """
    sym_list = [s.strip().lower() for s in symbols if s.strip()]
    if not sym_list:
        print("[streamer] No symbols configured; streamer not started.")
        return

    stream = "/".join(f"{sym}@trade" for sym in sym_list)
    url = f"wss://fstream.binance.com/stream?streams={stream}"
    buffer = deque()
    lock = threading.Lock()

    def flush():
        """Batch insert buffered ticks."""
        nonlocal buffer
        with lock:
            if not buffer:
                return
            batch = list(buffer)
            buffer.clear()
        try:
            db.ticks.insert_many(batch)
            print(f"[streamer] inserted {len(batch)} ticks")
        except Exception as exc:  # pragma: no cover - runtime guard
            print(f"[streamer] insert error: {exc}")

    def on_message(ws, message):
        try:
            payload = json.loads(message)
            data = payload.get("data") or payload
            if data.get("e") != "trade":
                return
            tick = _normalize_trade(data)
            with lock:
                buffer.append(tick)
                if len(buffer) >= batch_size:
                    batch = list(buffer)
                    buffer.clear()
                    try:
                        db.ticks.insert_many(batch)
                        print(f"[streamer] inserted {len(batch)} ticks")
                    except Exception as exc:
                        print(f"[streamer] insert error: {exc}")
        except Exception as exc:  # pragma: no cover - runtime guard
            print(f"[streamer] parse error: {exc}")

    def on_error(ws, error):  # pragma: no cover - runtime guard
        print(f"[streamer] websocket error: {error}")

    def on_close(ws, status, msg):  # pragma: no cover - runtime guard
        print(f"[streamer] websocket closed: {status} {msg}")
        flush()

    def worker():
        while True:
            try:
                ws = websocket.WebSocketApp(
                    url, on_message=on_message, on_error=on_error, on_close=on_close
                )
                print(f"[streamer] connecting {url}")
                ws.run_forever(ping_interval=20, ping_timeout=10)
            except Exception as exc:  # pragma: no cover - runtime guard
                print(f"[streamer] reconnect error: {exc}")
            flush()
            time.sleep(5)

    t = threading.Thread(target=worker, daemon=True, name="tick-streamer")
    t.start()
    print(f"[streamer] started for symbols: {', '.join(sym_list)}")


