# app.py - Flask web server

import os
import threading
import time
from flask import Flask, jsonify, request, render_template
from pymongo import MongoClient
import pandas as pd
from aggregate_bars import create_1s_bars, create_1min_bars, create_5min_bars
from analytics_engine import calculate_pair_analytics
from streamer import start_tick_stream
import math
import csv
from io import StringIO

app = Flask(__name__)
client = MongoClient('mongodb://localhost:27017/')
db = client['crypto_analytics']

# ENDPOINT 1: Get recent ticks
@app.route('/api/ticks')
def get_ticks():
    symbol = request.args.get('symbol', 'BTCUSDT')
    limit = int(request.args.get('limit', 100))
    
    ticks = list(db.ticks.find(
        {'symbol': symbol}
    ).sort('timestamp', -1).limit(limit))
    
    # Convert MongoDB objects to JSON
    for tick in ticks:
        tick['_id'] = str(tick['_id'])
        tick['timestamp'] = tick['timestamp'].isoformat()
    
    return jsonify(ticks)

# ENDPOINT 2: Get OHLCV bars
@app.route('/api/ohlcv')
def get_ohlcv():
    symbol = request.args.get('symbol', 'BTCUSDT')
    timeframe = request.args.get('timeframe', '1m')  # 1s, 1m, 5m supported
    limit = int(request.args.get('limit', 200))
    
    collection = f"ohlcv_{timeframe}"
    bars = list(db[collection].find(
        {'symbol': symbol}
    ).sort('timestamp', -1).limit(limit))

    # Ensure chronological order for plotting
    bars.reverse()
    
    for bar in bars:
        bar['_id'] = str(bar['_id'])
        bar['timestamp'] = bar['timestamp'].isoformat()
    
    return jsonify(bars)

# ENDPOINT 3: Get analytics
@app.route('/api/analytics')
def get_analytics():
    symbol_pair = request.args.get('pair', 'BTCUSDT_ETHUSDT')
    limit = int(request.args.get('limit', 200))
    
    records = list(db.analytics.find(
        {'symbol_pair': symbol_pair}
    ).sort('timestamp', -1).limit(limit))

    # Return newest first, but convert to chronological for plotting
    records.reverse()

    def clean_value(v):
        try:
            if v is None:
                return None
            if isinstance(v, (int,)):
                return v
            f = float(v)
            if math.isnan(f) or math.isinf(f):
                return None
            return f
        except Exception:
            return None

    cleaned = []
    for doc in records:
        doc['_id'] = str(doc['_id'])
        if 'timestamp' in doc:
            doc['timestamp'] = doc['timestamp'].isoformat()
        if 'computed_at' in doc:
            doc['computed_at'] = doc['computed_at'].isoformat()
        # sanitize numeric fields to avoid NaN/Infinity in JSON
        for key in ('hedge_ratio', 'current_spread', 'z_score', 'correlation', 'adf_pvalue'):
            if key in doc:
                doc[key] = clean_value(doc.get(key))
        cleaned.append(doc)
    
    return jsonify(cleaned)


# ---- Alerts: rules + events ----

@app.route('/api/alerts/rules', methods=['GET', 'POST'])
def alert_rules():
    if request.method == 'POST':
        rule = request.get_json(force=True) or {}
        # basic structure: {pair, metric, op, threshold}
        pair = rule.get('pair', 'BTCUSDT_ETHUSDT')
        metric = rule.get('metric', 'z_score')
        op = rule.get('op', '>')
        threshold = float(rule.get('threshold', 2))
        rule_doc = {
            'pair': pair,
            'metric': metric,
            'op': op,
            'threshold': threshold,
            'created_at': pd.Timestamp.utcnow().to_pydatetime(),
        }
        # Upsert so "Save" acts as create-or-edit
        db.alert_rules.update_one(
            {'pair': pair, 'metric': metric},
            {'$set': rule_doc},
            upsert=True,
        )
        saved = db.alert_rules.find_one({'pair': pair, 'metric': metric})
        saved['_id'] = str(saved['_id'])
        return jsonify(saved), 201

    rules = []
    for doc in db.alert_rules.find().sort('created_at', -1).limit(50):
        doc['_id'] = str(doc['_id'])
        rules.append(doc)
    return jsonify(rules)


@app.route('/api/alerts/events')
def alert_events():
    pair = request.args.get('pair')
    limit = int(request.args.get('limit', 2))
    q = {}
    if pair:
        q['pair'] = pair
    events = []
    for doc in db.alert_events.find(q).sort('timestamp', -1).limit(limit):
        doc['_id'] = str(doc['_id'])
        if 'timestamp' in doc:
            doc['timestamp'] = doc['timestamp'].isoformat()
        events.append(doc)
    return jsonify(events)


# ---- Data export (CSV) ----

@app.route('/api/export/ohlcv')
def export_ohlcv():
    symbol = request.args.get('symbol', 'BTCUSDT')
    timeframe = request.args.get('timeframe', '1m')
    limit = int(request.args.get('limit', 1000))
    collection = f"ohlcv_{timeframe}"
    rows = list(db[collection].find({'symbol': symbol}).sort('timestamp', -1).limit(limit))
    rows.reverse()

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(['timestamp', 'symbol', 'open', 'high', 'low', 'close', 'volume', 'num_trades'])
    for r in rows:
        writer.writerow([
            r['timestamp'].isoformat(),
            r['symbol'],
            r['open'],
            r['high'],
            r['low'],
            r['close'],
            r['volume'],
            r.get('num_trades', ''),
        ])
    return output.getvalue(), 200, {
        "Content-Type": "text/csv",
        "Content-Disposition": f'attachment; filename="{symbol}_{timeframe}_ohlcv.csv"',
    }


@app.route('/api/export/analytics')
def export_analytics():
    pair = request.args.get('pair', 'BTCUSDT_ETHUSDT')
    limit = int(request.args.get('limit', 1000))
    rows = list(db.analytics.find({'symbol_pair': pair}).sort('timestamp', -1).limit(limit))
    rows.reverse()

    output = StringIO()
    writer = csv.writer(output)
    writer.writerow(['timestamp', 'pair', 'hedge_ratio', 'spread', 'z_score', 'correlation', 'signal'])
    for r in rows:
        writer.writerow([
            r.get('timestamp').isoformat() if r.get('timestamp') else '',
            pair,
            r.get('hedge_ratio', ''),
            r.get('current_spread', ''),
            r.get('z_score', ''),
            r.get('correlation', ''),
            r.get('signal', ''),
        ])
    return output.getvalue(), 200, {
        "Content-Type": "text/csv",
        "Content-Disposition": f'attachment; filename="{pair}_analytics.csv"',
    }



# ENDPOINT 4: Main dashboard page
@app.route('/')
def dashboard():
    return render_template('dashboard.html')


# ---- Background pipeline (aggregation + analytics) ----

PIPELINE_SYMBOLS = os.getenv("PIPELINE_SYMBOLS", "BTCUSDT,ETHUSDT").split(",")
PIPELINE_SLEEP_SECONDS = int(os.getenv("PIPELINE_SLEEP_SECONDS", "5"))
ANALYTICS_WINDOW = int(os.getenv("ANALYTICS_WINDOW", "20"))


def run_pipeline_once():
    for sym in PIPELINE_SYMBOLS:
        try:
            # 1s / 1m / 5m aggregations
            create_1s_bars(sym)
            create_1min_bars(sym)
            create_5min_bars(sym)
        except Exception as exc:
            print(f"[pipeline] aggregate error {sym}: {exc}")
    try:
        if len(PIPELINE_SYMBOLS) >= 2:
            calculate_pair_analytics(PIPELINE_SYMBOLS[0], PIPELINE_SYMBOLS[1], window=ANALYTICS_WINDOW)
    except Exception as exc:
        print(f"[pipeline] analytics error: {exc}")


def pipeline_worker():
    while True:
        run_pipeline_once()
        time.sleep(PIPELINE_SLEEP_SECONDS)


def start_background_pipeline():
    t = threading.Thread(target=pipeline_worker, daemon=True)
    t.start()


if __name__ == '__main__':
    # Start live tick streamer (direct to Mongo)
    start_tick_stream(db, PIPELINE_SYMBOLS)

    start_background_pipeline()
    app.run(debug=False, port=5000, use_reloader=False)
