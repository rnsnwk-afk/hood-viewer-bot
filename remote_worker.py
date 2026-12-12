"""Termux scheduler for the Vercel deployment. No database or bot secrets on this device."""

import json
import os
import time
from urllib.request import Request, urlopen

from dotenv import load_dotenv

load_dotenv()
url = os.environ["PUBLIC_URL"].rstrip("/") + "/api/jobs"
headers = {
    "Authorization": "Bearer " + os.environ["JOBS_SECRET"],
    "Content-Type": "application/json",
}
next_sync = 0
while True:
    synchronize = time.monotonic() >= next_sync
    req = Request(url, data=json.dumps({"sync": synchronize}).encode(), headers=headers)
    try:
        with urlopen(req, timeout=50) as response:
            result = json.loads(response.read() or b"{}")
        if synchronize:
            # A failed Kick sync is retried on schedule, not on every pass.
            next_sync = time.monotonic() + 120
            if result.get("sync") not in (None, "ok"):
                print("worker: sync", result["sync"], flush=True)
    except OSError as error:
        print("worker:", type(error).__name__, getattr(error, "code", ""), flush=True)
        time.sleep(15)
    time.sleep(45)
