## Quant Analysis Dashboard

A full-stack quant analytics pipeline for streaming crypto futures trades from Binance, aggregating them into OHLCV bars, computing pair-trading analytics, and visualising everything in a live web dashboard with alerts and CSV export.

### Project Architecture (High-Level)

- **Data Source**: Binance Futures WebSocket trade streams (`@trade`).
- **Ingestion**: `streamer.py` (Python, `websocket-client`) subscribes to symbols, normalises ticks into `{symbol, timestamp, price, size}` and batches them into MongoDB (`ticks` collection).
- **Aggregation / Sampling**: `aggregate_bars.py` converts raw ticks into:
  - `ohlcv_1s` – 1-second OHLCV bars
  - `ohlcv_1m` – 1-minute OHLCV bars
  - `ohlcv_5m` – 5-minute OHLCV bars
- **Analytics Engine**: `analytics_engine.py` pulls recent 1m bars for a symbol pair (e.g. BTCUSDT/ETHUSDT) and computes:
  - Hedge ratio via OLS regression
  - Spread, rolling mean/std, and Z-score
  - ADF stationarity test
  - Rolling price correlation
  - Simple mean-reversion trading signal (BUY_SPREAD / SELL_SPREAD / NEUTRAL)
  - Writes results to MongoDB (`analytics`) and optionally logs alert events.
- **Backend API**: `app.py` (Flask) exposes REST endpoints for ticks, OHLCV bars, analytics, alerts, correlation, and CSV export.
- **Frontend**: `templates/dashboard.html` + Plotly render:
  - Candlestick and volume charts
  - Spread and Z-score time series with ±2σ bands
  - Live cards for latest price, Z-score, and signal
  - Alert configuration and trigger history (latest events)
- **Background Pipeline**: `app.py` starts:
  - the live tick streamer
  - a periodic task that recalculates OHLCV bars and analytics every few seconds.

For a visual overview, see `architecture.mmd` (Mermaid). You can open this in [draw.io / diagrams.net](https://app.diagrams.net/) (File → Import from → Device) and export PNG/SVG.

---

### Dependencies

**Runtime**

- Python 3.10+
- MongoDB (local or remote, default URI: `mongodb://localhost:27017/`)

**Python packages**

Install with:

```bash
pip install -r requirements.txt
```

Typical contents:

- `flask`
- `pymongo`
- `pandas`
- `statsmodels`
- `numpy`
- `websocket-client`

*(Adjust versions to your environment as needed.)*

---

### Setup & Running

1. **Start MongoDB**

   Ensure a MongoDB instance is running and reachable at `mongodb://localhost:27017/` (or update the URI in `app.py` / other scripts).

2. **Install Python dependencies**

   ```bash
   pip install -r requirements.txt
   ```

3. **Run the unified app**

   ```bash
   python app.py
   ```

   This will:

   - start the Binance WebSocket tick streamer (`streamer.py`) for `PIPELINE_SYMBOLS`
   - periodically aggregate ticks into OHLCV bars (`aggregate_bars.py` logic)
   - periodically run analytics (`analytics_engine.py`)
   - start the Flask web server on `http://localhost:5000`

4. **Open the dashboard**

   Visit:

   - `http://localhost:5000` → Quant Analysis Dashboard

The dashboard automatically refreshes charts and analytics every few seconds.

---

### Data Flow & Methodology

#### 1. Tick Ingestion

- **Source**: Binance Futures trade streams
- **Normalisation**: Each trade is mapped to:

  ```json
  {
    "symbol": "BTCUSDT",
    "timestamp": "<Python datetime>",
    "price": 68000.5,
    "size": 0.0012,
    "imported_at": "<ingestion time>"
  }
  ```

- **Storage**: Inserted into `db.ticks` with an index on `(symbol, timestamp)` for efficient aggregation.

#### 2. OHLCV Aggregation (Sampling)

`aggregate_bars.py`:

- Groups ticks by time buckets using MongoDB aggregation (`$dateTrunc`):
  - **1s bars** → `ohlcv_1s`
  - **1m bars** → `ohlcv_1m`
  - **5m bars** → `ohlcv_5m` (`binSize: 5` minutes)
- For each bucket, computes:
  - `open` – first trade price
  - `high` – max price
  - `low` – min price
  - `close` – last trade price
  - `volume` – sum of `size`
  - `num_trades` – count of ticks

These OHLCV series form the basis for analytics and charting.

#### 3. Pair-Analytics & Signals

`analytics_engine.py`:

1. **Data loading**
   - Fetches the latest N (e.g. 500) 1m bars for `symbol_a` and `symbol_b` from `ohlcv_1m`.
   - Merges them on timestamp into a single DataFrame.

2. **Hedge Ratio (OLS)**
   - Regresses `close_b` on `close_a`:
     \[
     \text{price}_b = \beta \cdot \text{price}_a
     \]
   - `β` (hedge_ratio) is used to define the spread.

3. **Spread & Z-Score**
   - Spread:
     \[
     \text{spread}_t = \text{close}_{b,t} - \beta \cdot \text{close}_{a,t}
     \]
   - Rolling mean/std over a configurable window (e.g. 20 or 100 bars):
     \[
     \mu_t = \text{mean}(\text{spread}_{t-window+1:t}),\quad
     \sigma_t = \text{std}(\text{spread}_{t-window+1:t})
     \]
   - Z-Score:
     \[
     z_t = \frac{\text{spread}_t - \mu_t}{\sigma_t}
     \]

4. **Stationarity (ADF Test)**
   - Runs the Augmented Dickey-Fuller test on the spread to check for mean reversion.
   - Stores `adf_pvalue` and `is_stationary = (pvalue < 0.05)`.

5. **Rolling Correlation**
   - Computes rolling Pearson correlation between `close_a` and `close_b` over the same window.

6. **Signal Logic**
   - Simple Z-score threshold strategy:
     - `SELL_SPREAD` if `z_t > 2`
     - `BUY_SPREAD` if `z_t < -2`
     - Otherwise `NEUTRAL`

7. **Persistence**
   - Writes a compact analytics document into `db.analytics`, e.g.:

     ```json
     {
       "timestamp": "...",
       "symbol_pair": "BTCUSDT_ETHUSDT",
       "hedge_ratio": 0.03,
       "current_spread": 1.25,
       "z_score": 1.8,
       "correlation": 0.9,
       "is_stationary": true,
       "adf_pvalue": 0.01,
       "signal": "NEUTRAL",
       "computed_at": "..."
     }
     ```

#### 4. Alerts

- Simple rules stored in `alert_rules`:
  - `{pair, metric, op, threshold}`
  - Example: `{"pair": "BTCUSDT_ETHUSDT", "metric": "z_score", "op": ">", "threshold": 2}`
- Each analytics run evaluates rules and writes triggers into `alert_events` when conditions are met.
- Frontend:
  - Lets the user set the Z-score threshold.
  - Shows a popup when the latest Z-score crosses the threshold.
  - Displays only the last two triggered events.

#### 5. Frontend & APIs

- **APIs (`app.py`)**
  - `/api/ticks` – latest raw ticks
  - `/api/ohlcv` – sampled OHLCV bars for a symbol + timeframe
  - `/api/analytics` – time series of analytics for a symbol pair
  - `/api/alerts/rules` – create/update rules
  - `/api/alerts/events` – latest alert triggers
  - `/api/export/ohlcv` – CSV export of OHLCV data
  - `/api/export/analytics` – CSV export of analytics history
  - `/` – dashboard HTML

- **Dashboard (`templates/dashboard.html`)**
  - Uses `fetch` to call the APIs every few seconds.
  - Plotly for:
    - Candles and volume
    - Spread and Z-score (with ±2σ lines)
  - Alert configuration & recent triggers
  - CSV download buttons (OHLCV & analytics).

---

### ChatGPT Usage Transparency

A short, dedicated note is in `CHATGPT_USAGE.md`. In summary:

- ChatGPT was used to help design the architecture, implement and refactor Python/Flask/MongoDB code, write frontend JavaScript and Plotly integration, and prepare documentation.
- All code and logic were reviewed and run locally by the author; this system is for research/education only and **not** production trading advice.

---

### Next Steps / Extensions

Some ideas you can build on:

- Add more symbols and dynamic symbol selection on the frontend.
- Extend analytics (e.g. cointegration tests, volatility models, rolling betas).
- Persist and visualise backtest results more fully.
- Secure the API with authentication and add role-based access.
- Containerise with Docker and add environment-specific configs.


