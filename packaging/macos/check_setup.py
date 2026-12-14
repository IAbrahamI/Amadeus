#!/usr/bin/env python3
"""On a build machine, with the installed app running: goes through the setup as the page does, with the real Ollama and a
real model. The smallest proven model, because these machines have no graphics card worth the name."""
import json
import os
import sys
import time
import urllib.error
import urllib.request

DATA = os.path.expanduser("~/Library/Application Support/Amadeus/core")
TOKEN = open(os.path.join(DATA, "token")).read().strip()


def call(body=None):
    req = urllib.request.Request("http://127.0.0.1:8095/api/setup", json.dumps(body).encode() if body else None,
                                 {"authorization": f"Bearer {TOKEN}", "content-type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


# what each step leaves behind: when the page in the app's window starts the next step on its own (it starts "scan" as
# soon as Ollama runs), the job shown is already that next one, so a finished step is recognised by this instead
REACHED = {"ollama": lambda s: s.get("ollama") == "running", "scan": lambda s: bool(s.get("picks")),
           "begin": lambda s: bool(s.get("model_ready")), "memory": lambda s: bool(s.get("memory_ready"))}


def run(action, minutes, **extra):
    print(f"--- {action}", flush=True)
    try:
        call({"action": action, **extra})
    except urllib.error.HTTPError as e:  # the page in the app's window may have started the same step
        if e.code != 400:
            raise
    end, said = time.time() + minutes * 60, ""
    while time.time() < end:
        s = call()
        job = s.get("job") or {}
        if job.get("text") != said:
            said = job.get("text")
            print(" ", said, flush=True)
        if job.get("done") and job.get("kind") == action:
            return s, job
        if job.get("kind") not in (action, None, "") and REACHED[action](s):  # (the page went on to the next step)
            return s, {"kind": action, "error": "", "done": True, "text": "done, the page went on"}
        time.sleep(3)
    sys.exit(f"{action} took more than {minutes} minutes")


s, job = run("ollama", 8)
assert not job["error"] and s["ollama"] == "running", job
s, job = run("scan", 15)
assert not job["error"] and s["picks"], job
print("offered:", [(p["model"], p["size"], p["proven"]) for p in s["picks"]], flush=True)
assert s["picks"][0]["proven"], "a proven model comes first"
smallest = min((p for p in s["picks"] if p["proven"]), key=lambda p: p["size"])
s, job = run("begin", 25, model=smallest["model"], folder="")
print("result:", s.get("model_ready"), job["error"] or "passed", flush=True)
assert s["model_ready"], job
s, job = run("memory", 25)
print("memory:", s.get("memory_ready"), job["error"] or "passed", flush=True)
if not s["memory_ready"]:  # what the memory itself said during its check
    try:
        lines = open(os.path.expanduser("~/Library/Application Support/Amadeus/memory/check.log"), errors="replace").read().splitlines()
        keep = [l for l in lines if any(w in l for w in ("RETAIN", "retain", "LLM", "llm", "ERROR", "Error", "WARNING", "Traceback", "facts"))]
        print("\n".join(keep[-150:]), "\n--- last lines:\n" + "\n".join(lines[-25:]), flush=True)
    except OSError as e:
        print("no memory log:", e)
    try:
        lines = open(os.path.expanduser("~/Library/Application Support/Amadeus/memory/first-start.log"), errors="replace").read().splitlines()
        print("--- its first start (downloads):\n" + "\n".join(lines[-80:]), flush=True)
    except OSError as e:
        print("no first-start log:", e)
assert s["memory_ready"], job
for _ in range(60):  # the service, sealed off, as it runs from now on
    try:
        urllib.request.urlopen("http://127.0.0.1:8888/health", timeout=3).close()
        break
    except OSError:
        time.sleep(3)
else:
    sys.exit("the memory service didn't start")
key = json.load(open(os.path.expanduser("~/Library/Application Support/Amadeus/secrets/hindsight-keys.json")))["amadeus"]
req = urllib.request.Request("http://127.0.0.1:8888/v1/default/banks/amadeus-private/memories/recall", json.dumps({"query": "Was Amadeus set up on this computer?", "max_tokens": 300}).encode(),
                             {"authorization": f"Bearer {key}", "content-type": "application/json"})
t = time.time()
found = json.load(urllib.request.urlopen(req, timeout=120)).get("results", [])
print(f"memory service found {len(found)} memories in {time.time() - t:.1f}s", flush=True)
assert found, "the memory service found nothing"
print(call({"action": "finish"}))
for _ in range(60):  # finishing restarts the core (it reads your folder at start): wait until it answers again
    time.sleep(2)
    try:
        after = call()
        break
    except OSError:
        continue
else:
    sys.exit("the core didn't come back after the setup")
assert not after["needed"], "the setup is over"
print("setup finished")
