import time
import functools

def with_retry(max_attempts=3, base_delay=2):
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            for attempt in range(max_attempts):
                try:
                    resp = fn(*args, **kwargs)
                    if hasattr(resp, 'status_code') and resp.status_code == 429:
                        wait = base_delay ** (attempt + 1)
                        print(f"  [RATE LIMIT] Waiting {wait}s before retry {attempt+1}/{max_attempts}...")
                        time.sleep(wait)
                        continue
                    return resp
                except Exception as e:
                    if attempt == max_attempts - 1:
                        raise
                    time.sleep(base_delay)
            raise Exception(f"Max retries ({max_attempts}) exceeded")
        return wrapper
    return decorator