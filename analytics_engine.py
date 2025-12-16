# analytics_engine.py - Calculate trading signals

from datetime import datetime
import pandas as pd
from pymongo import MongoClient
from statsmodels.regression.linear_model import OLS
from statsmodels.tsa.stattools import adfuller
import numpy as np

client = MongoClient('mongodb://localhost:27017/')
db = client['crypto_analytics']

def calculate_pair_analytics(symbol_a='BTCUSDT', symbol_b='ETHUSDT', window=100):
    """
    Calculate spread trading signals for two symbols
    """
    
    # Fetch last 500 bars for both symbols
    bars_a = list(db.ohlcv_1m.find(
        {'symbol': symbol_a}
    ).sort('timestamp', -1).limit(500))
    
    bars_b = list(db.ohlcv_1m.find(
        {'symbol': symbol_b}
    ).sort('timestamp', -1).limit(500))
    
    # Convert to pandas DataFrames
    df_a = pd.DataFrame(bars_a)
    df_b = pd.DataFrame(bars_b)

    # Basic validation to avoid KeyError/empty merges
    if df_a.empty or df_b.empty:
        raise ValueError(f"Missing bars: {symbol_a} rows={len(df_a)}, {symbol_b} rows={len(df_b)}. Run aggregate_bars.py first.")

    # Ensure timestamp column exists and is datetime
    for df in (df_a, df_b):
        if 'timestamp' not in df.columns:
            raise KeyError("timestamp column missing in OHLCV collection. Did aggregation write 'timestamp'?")
        df['timestamp'] = pd.to_datetime(df['timestamp'])
    
    # Merge on timestamp and drop rows with NaNs from misalignments
    df = pd.merge(df_a, df_b, on='timestamp', suffixes=('_a', '_b'))
    df = df.dropna(subset=['close_a', 'close_b']).sort_values('timestamp')

    if df.empty:
        raise ValueError("Merged dataframe is empty. Ensure both symbols share overlapping timestamps.")
    
    # STEP 1: Calculate hedge ratio using linear regression
    # Formula: price_b = hedge_ratio × price_a
    X = df['close_a'].values.reshape(-1, 1)  # Bitcoin price
    y = df['close_b'].values                  # Ethereum price
    
    model = OLS(y, X).fit()
    hedge_ratio = float(model.params[0])
    
    print(f"📊 Hedge Ratio: 1 BTC = {hedge_ratio:.2f} ETH")
    
    # STEP 2: Calculate spread
    # Spread = ETH_price - (hedge_ratio × BTC_price)
    df['spread'] = df['close_b'] - (hedge_ratio * df['close_a'])
    
    # STEP 3: Calculate Z-Score (how abnormal is current spread?)
    effective_window = min(window, max(1, len(df)))
    df['spread_mean'] = df['spread'].rolling(window=effective_window).mean()
    df['spread_std'] = df['spread'].rolling(window=effective_window).std()
    df['z_score'] = (df['spread'] - df['spread_mean']) / df['spread_std']

    # STEP 4: Statistical test (is spread mean-reverting?)
    clean_spread = df['spread'].dropna()
    adf_pvalue = None
    is_stationary = False
    # Require at least 5 points for a meaningful test
    if len(clean_spread) >= 5:
        adf_result = adfuller(clean_spread)
        adf_pvalue = float(adf_result[1])
        is_stationary = adf_pvalue < 0.05  # p-value < 0.05 means good for trading
    
    # STEP 5: Calculate rolling correlation
    df['correlation'] = df['close_a'].rolling(window=window).corr(df['close_b'])
    
    # Current values
    current = df.iloc[-1]
    
    # Convert numpy/pandas scalars to native Python types for Mongo
    def to_float(v):
        if v is None:
            return None
        try:
            val = float(v)
            if np.isnan(val):
                return None
            return val
        except Exception:
            return None

    analytics = {
        'timestamp': pd.to_datetime(current['timestamp']).to_pydatetime(),
        'symbol_pair': f"{symbol_a}_{symbol_b}",
        'hedge_ratio': to_float(hedge_ratio),
        'current_spread': to_float(current['spread']),
        'z_score': to_float(current['z_score']),
        'correlation': to_float(current['correlation']),
        'is_stationary': bool(is_stationary),
        'adf_pvalue': to_float(adf_pvalue),
        
        # Trading signals
        'signal': 'BUY_SPREAD' if (to_float(current['z_score']) or 0) < -2 else 
                 'SELL_SPREAD' if (to_float(current['z_score']) or 0) > 2 else 'NEUTRAL',
        
        'computed_at': datetime.now()
    }

    # Evaluate alert rules and store any triggers
    try:
        rules = list(db.alert_rules.find({'pair': analytics['symbol_pair']}))
        for rule in rules:
            metric = rule.get('metric', 'z_score')
            op = rule.get('op', '>')
            th = float(rule.get('threshold', 0))
            val = analytics.get(metric)
            if val is None:
                continue
            triggered = (
                (op == '>' and val > th) or
                (op == '<' and val < th) or
                (op == '>=' and val >= th) or
                (op == '<=' and val <= th)
            )
            if triggered:
                db.alert_events.insert_one({
                    'pair': analytics['symbol_pair'],
                    'metric': metric,
                    'op': op,
                    'threshold': th,
                    'value': float(val),
                    'timestamp': analytics['timestamp'],
                    'signal': analytics['signal'],
                })
    except Exception as exc:  # pragma: no cover - defensive
        print(f"[alerts] evaluation error: {exc}")
    
    # Store in MongoDB
    db.analytics.insert_one(analytics)
    
    print(f"✅ Analytics computed:")
    print(f"   Spread: {current['spread']:.2f}")
    print(f"   Z-Score: {current['z_score']:.2f}")
    print(f"   Signal: {analytics['signal']}")
    
    return analytics

def _run_default():
    calculate_pair_analytics('BTCUSDT', 'ETHUSDT', window=100)


if __name__ == "__main__":
    _run_default()
