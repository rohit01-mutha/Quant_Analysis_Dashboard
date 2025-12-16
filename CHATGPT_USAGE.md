### How AI Was Used

- **Architecture & Design**
  - Brainstormed and narrowed down the general pipeline Binance WebSocket ingestion - MongoDB - OHLCV aggregation - analytics - Flask API - Plotly dashboard - alerts and exports.
  - Assisted in picking of reasonable timeframes (1s/1m/5m) and layout of collection in MongoDB.

- **Implementation Assistance**
  - Python code generated and refined repeatedly:
    - `engine.py` (main trading engine)
- - `orderbook.py` (orderbook)
- - - `queues.py` (orderbook queues)
- - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - - -
    - MongoDB aggregation pipelines: (aggregate_bars.py)
    - analytics-engine.py (OLS hedge ratio, spread, Z-score, ADF, correlation, signals, alert evaluation)
    - app.py (Flask endpoints, background workflow, CSV exports, alert APIs)
  -   Assisted in the development of the Plotly based front-end (`templates/dashboard.html`) of:
    - Candlestick & volume charts
    - +-2s spread and Z-score charts.
    - Notification settings and presentation.
    - CSV download buttons.

- #### Debugging & Refactoring
  - Diagnosed and corrected prevalent problems like:
    - Timestamps that are not matched or missing when dataframes are merged.
    - Serialization errors (i.e. BSON serialization) (e.g. np.float64, np.bool, NaN/Infinity).
    - JSON/NaN front-end and axis settings.
  - Recommended defensive checks and more precise error messages.

### Your Role / Human Oversight

- You ran all the scripts on your local machine, set up the MongoDB and checked the system behaviour (data really flowing).
- You choose indicators, values, and interpretation of analytics (e.g. whether a signal such as a signal like a SELL_SPREAD/BUY_SPREAD is interesting).
- You still have responsibility on all the trading or financial decision-making; this project and the AI help is a research and educational project.

The prompts and interactions, which are considered at the high level, represent the mechanisms that facilitate communication between the interlocutor and the listener (Elder et al., 2017).<|human|>Prompts and interactions (High-Level) The prompts and interactions which are regarded at the high level are the mechanisms which help to communicate between the interlocutor and the listener (Elder et al., 2017).

The discussion mainly incorporated:

- Converting an existing HTML tick collector to an ingestion + analytics stack.
- Correcting runtime failures in analytics (DataFrame merge, ADF input size, NaN).
- Developing the dashboard to include additional charts and alerts and exporting.
- Unifying the system to be a one-command system (python app.py) with the help of streamer, aggregation, analytics, and Flask.
- Incorporating a documentation and architecture description. 


