import csv
import os
import threading
from typing import Dict, Any, List


CSV_FILE = "data.csv"
csv_lock = threading.Lock()


def append_to_csv(data: Dict[str, Any], fieldnames: List[str]) -> None:
    with csv_lock:
        file_exists = os.path.exists(CSV_FILE)
        with open(CSV_FILE, "a", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            if not file_exists:
                writer.writeheader()
            row_to_write = {key: data.get(key) for key in fieldnames}
            writer.writerow(row_to_write)

