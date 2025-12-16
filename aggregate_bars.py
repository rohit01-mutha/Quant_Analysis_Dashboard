# aggregate_bars.py - Converts ticks into candles

from pymongo import MongoClient
from datetime import datetime, timedelta, timezone

client = MongoClient('mongodb://localhost:27017/')
db = client['crypto_analytics']

def _time_range(symbol, start_time, end_time):
    """Find available tick time range if not provided."""
    if start_time is None or end_time is None:
        first_tick = db.ticks.find_one({'symbol': symbol}, sort=[('timestamp', 1)])
        last_tick = db.ticks.find_one({'symbol': symbol}, sort=[('timestamp', -1)])
        if not first_tick or not last_tick:
            print(f"⚠️  No ticks found for {symbol}, skipping.")
            return None, None
        start_time = start_time or first_tick['timestamp']
        end_time = end_time or last_tick['timestamp']
    return start_time, end_time


def _aggregate_ohlcv(unit, collection_name, symbol, start_time=None, end_time=None, bin_size=None):
    """
    Generic OHLCV aggregation from ticks for a given time unit.
    unit: 'second' | 'minute'
    bin_size: optional integer for coarser bins (e.g. 5 for 5m)
    """
    start_time, end_time = _time_range(symbol, start_time, end_time)
    if start_time is None or end_time is None:
        return

    date_trunc = {
        '$dateTrunc': {
            'date': '$timestamp',
            'unit': unit,
        }
    }
    if bin_size:
        date_trunc['$dateTrunc']['binSize'] = bin_size

    pipeline = [
        {
            '$match': {
                'symbol': symbol,
                'timestamp': {'$gte': start_time, '$lte': end_time}
            }
        },
        {
            '$group': {
                '_id': date_trunc,
                'open': {'$first': '$price'},
                'high': {'$max': '$price'},
                'low': {'$min': '$price'},
                'close': {'$last': '$price'},
                'volume': {'$sum': '$size'},
                'num_trades': {'$sum': 1}
            }
        },
        {'$sort': {'_id': 1}}
    ]

    result = list(db.ticks.aggregate(pipeline))
    bars = []
    for doc in result:
        bars.append({
            'symbol': symbol,
            'timestamp': doc['_id'],
            'open': doc['open'],
            'high': doc['high'],
            'low': doc['low'],
            'close': doc['close'],
            'volume': doc['volume'],
            'num_trades': doc['num_trades'],
        })

    if bars:
        db[collection_name].insert_many(bars)
        print(f"✅ Created {len(bars)} {collection_name} bars for {symbol}")
    else:
        print(f"⚠️  No {collection_name} bars generated for {symbol} in range {start_time} -> {end_time}")


def create_1s_bars(symbol, start_time=None, end_time=None):
    """1-second OHLCV."""
    _aggregate_ohlcv('second', 'ohlcv_1s', symbol, start_time, end_time)


def create_1min_bars(symbol, start_time=None, end_time=None):
    """
    Convert tick data into 1-minute OHLCV bars
    OHLCV = Open, High, Low, Close, Volume
    """
    _aggregate_ohlcv('minute', 'ohlcv_1m', symbol, start_time, end_time)


def create_5min_bars(symbol, start_time=None, end_time=None):
    """5-minute OHLCV."""
    _aggregate_ohlcv('minute', 'ohlcv_5m', symbol, start_time, end_time, bin_size=5)

# Run for all available data per symbol (auto-range)
def _run_default():
    for sym in ('BTCUSDT', 'ETHUSDT'):
        create_1s_bars(sym)
        create_1min_bars(sym)
        create_5min_bars(sym)
    print("✅ Bar aggregation complete!")


if __name__ == "__main__":
    _run_default()