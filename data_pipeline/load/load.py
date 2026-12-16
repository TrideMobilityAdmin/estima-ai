import time
from datetime import timedelta
import pandas as pd
from bson import ObjectId
from pymongo.errors import BulkWriteError

BATCH_SIZE = 1000
MAX_BATCH_ATTEMPTS = 3

def _insert_batch_with_retry(collection, batch):
    """
    Insert one batch, retrying when the connection drops mid-insert.
    Each document gets a fixed _id first, so a retry skips documents already saved
    (they show up as duplicate-key errors) instead of writing them twice.
    Returns the number of documents saved from this batch.
    """
    for record in batch:
        record.setdefault("_id", ObjectId())

    last_error = None
    for attempt in range(1, MAX_BATCH_ATTEMPTS + 1):
        try:
            collection.insert_many(batch, ordered=False)
            return len(batch)
        except BulkWriteError as bwe:
            errors = bwe.details.get("writeErrors", [])
            if errors and all(err.get("code") == 11000 for err in errors):
                return len(batch)  # every remaining document was already saved
            last_error = bwe
        except Exception as err:  # connection dropped, timeout, etc.
            last_error = err
        if attempt < MAX_BATCH_ATTEMPTS:
            print(f"Retrying batch (attempt {attempt + 1} of {MAX_BATCH_ATTEMPTS}) after error: {last_error}")
            time.sleep(5 * attempt)
    raise last_error

def append_to_database(collection, data):
    """
    Insert cleaned data into MongoDB collection in batches.
    """
    try:
        if data.empty:
            print("Empty dataframe received. Skipping database insertion.")
            return None

        records = data.to_dict(orient="records")
        cleaned_records = [
            {key: (value.total_seconds() if isinstance(value, timedelta) else None if pd.isna(value) else value)
             for key, value in record.items()}
            for record in records
        ]

        inserted_count = 0
        for i in range(0, len(cleaned_records), BATCH_SIZE):
            batch = cleaned_records[i:i + BATCH_SIZE]
            try:
                inserted_count += _insert_batch_with_retry(collection, batch)
            except Exception as batch_error:
                print(f"Error inserting batch {i // BATCH_SIZE}: {batch_error}")

        print(f"Successfully inserted {inserted_count} documents")
        return inserted_count
    except Exception as e:
        print(f"Error in append_to_database: {e}")
        return None