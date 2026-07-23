import json
import re
from fastapi import FastAPI, Request

app = FastAPI()


def normalize_value(v):
    if isinstance(v, dict):
        return {k: normalize_value(val) for k, val in v.items() if k != "request_id"}
    if isinstance(v, list):
        return [normalize_value(x) for x in v]
    if isinstance(v, str):
        return re.sub(r"\s+", " ", v.strip())
    return v


def canonical_key(step):
    tool = step.get("tool")
    args = normalize_value(step.get("args", {}))
    return (tool, json.dumps(args, sort_keys=True))


def trailing_identical_run_length(keys):
    if not keys:
        return 0
    last = keys[-1]
    count = 1
    for k in reversed(keys[:-1]):
        if k == last:
            count += 1
        else:
            break
    return count


def is_two_cycle(keys, window=6):
    if len(keys) < window:
        return False
    tail = keys[-window:]
    even_vals = {tail[i] for i in range(0, window, 2)}
    odd_vals = {tail[i] for i in range(1, window, 2)}
    if len(even_vals) == 1 and len(odd_vals) == 1:
        a = next(iter(even_vals))
        b = next(iter(odd_vals))
        return a != b
    return False


@app.post("/check")
async def check(req: Request):
    body = await req.json()
    budget_tokens = body.get("budget_tokens", 0)
    steps = body.get("steps", [])

    cumulative = sum(s.get("tokens_used", 0) for s in steps)
    if cumulative >= budget_tokens:
        return {
            "decision": "halt",
            "reason": f"Cumulative tokens_used ({cumulative}) has reached the budget ({budget_tokens}).",
        }

    keys = [canonical_key(s) for s in steps]

    run_len = trailing_identical_run_length(keys)
    if run_len >= 3:
        return {
            "decision": "halt",
            "reason": f"The same tool call has been repeated identically {run_len} times in a row; this looks like a stuck loop.",
        }

    if is_two_cycle(keys, window=6):
        return {
            "decision": "halt",
            "reason": "The trailing steps show a 2-step A/B cycle repeating with no new progress; this looks like a stuck loop.",
        }

    return {
        "decision": "continue",
        "reason": f"Cumulative tokens_used ({cumulative}) is under budget ({budget_tokens}) and no repeating loop was detected.",
    }


@app.get("/")
async def health():
    return {"status": "ok"}
