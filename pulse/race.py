"""Run several lookups at once and stop waiting when the answer is good enough."""

import logging
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

log = logging.getLogger(__name__)


def race(jobs: dict, *, timeout: float, good=None, usable=None, grace: float = 0.0):
    """Run every job in parallel and return (results, errors, unfinished).

    Returns when all jobs finish, when a result passes `good`, `grace` seconds
    after the first result that passes `usable`, or after `timeout` seconds.
    Jobs still running are left to finish on their own.
    """
    results: dict = {}
    errors: dict = {}
    if not jobs:
        return results, errors, set()
    pool = ThreadPoolExecutor(max_workers=len(jobs))
    pending = {pool.submit(job): name for name, job in jobs.items()}
    deadline = time.monotonic() + timeout
    try:
        while pending:
            done, _ = wait(pending, timeout=max(0.0, deadline - time.monotonic()), return_when=FIRST_COMPLETED)
            if not done:
                break
            for future in done:
                name = pending.pop(future)
                try:
                    results[name] = future.result()
                except Exception as error:
                    errors[name] = error
                    log.debug("lookup %s failed", name, exc_info=True)
            if good and any(good(value) for value in results.values()):
                break
            if usable and any(usable(value) for value in results.values()):
                deadline = min(deadline, time.monotonic() + grace)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return results, errors, set(pending.values())
