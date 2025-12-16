# import_ticks.py - Run this every time you download NDJSON

import json
from pymongo import MongoClient
from datetime import datetime

# Connect to MongoDB
client = MongoClient('mongodb://localhost:27017/')
db = client['crypto_analytics']

# Read the downloaded NDJSON file
file_path = 'ticks_2025-12-16T10-37-23.184Z.ndjson'

with open(file_path, 'r') as f:
    batch = []
    
    for line in f:
        # Parse each line as JSON
        raw_tick = json.loads(line)
        
        # Normalize the data
        clean_tick = {
            'symbol': raw_tick['symbol'],
            'timestamp': datetime.fromisoformat(raw_tick['ts'].replace('Z', '')),
            'price': float(raw_tick['price']),
            'size': float(raw_tick['size']),
            'imported_at': datetime.now()
        }
        
        batch.append(clean_tick)
        
        # Insert in batches of 1000 for speed
        if len(batch) >= 1000:
            db.ticks.insert_many(batch)
            print(f"Inserted {len(batch)} ticks")
            batch = []
    
    # Insert remaining ticks
    if batch:
        db.ticks.insert_many(batch)

print("✅ Import complete!")
print(f"Total ticks in database: {db.ticks.count_documents({})}")
