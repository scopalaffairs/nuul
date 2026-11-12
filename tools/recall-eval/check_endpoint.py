"""Check a running /api/recall against the done-criteria. Read-only client.

    python3 check_endpoint.py http://127.0.0.1:8001 <dir with pilot.json, samstage.json,
        judgments.json, known_asiapalast.json> > report.json

Prints one line per criterion: PASS, FAIL or INCONCLUSIVE, with the numbers.
Writes every returned (message_id, passage) to <dir>/returned_passages.json so the
verbatim check can compare them with the stored rows.
"""
import json
import statistics
import sys
import threading
import time
import urllib.request

BASE, DIR = sys.argv[1].rstrip("/"), sys.argv[2].rstrip("/")


def load(name):
    with open(f"{DIR}/{name}") as f:
        return json.load(f)


def call(path, body=None):
    request = urllib.request.Request(BASE + path, data=json.dumps(body).encode() if body else None,
                                     headers={"Content-Type": "application/json"})
    started = time.perf_counter()
    with urllib.request.urlopen(request, timeout=30) as response:
        payload = json.load(response)
    return payload, (time.perf_counter() - started) * 1000


def recall(query):
    return call("/api/recall", {"text": query["text"], "source_message_id": query.get("source_id")})


def verdict(name, state, detail):
    print(f"{state:13} {name}: {detail}")


queries = load("pilot.json") + load("samstage.json")
judgments = load("judgments.json")
known = set(load("known_asiapalast.json"))
returned, answers = [], {}

for query in queries:
    answer, _ = recall(query)
    answers[query["qid"]] = answer
    returned += [{"message_id": h["message_id"], "passage": h["passage"]} for h in answer["own"] + answer["assistant"]]
    failed = {leg: state for leg, state in answer["legs"].items() if state.startswith("failed")}
    if failed:
        verdict(f"legs {query['qid']}", "FAIL", failed)
with open(f"{DIR}/returned_passages.json", "w") as f:
    json.dump(returned, f, ensure_ascii=False)

naming = [q for q in queries if "asiapalast" in q["text"].lower()]
for query in naming:
    answer = answers[query["qid"]]
    got = {h["message_id"] for h in answer["own"] + answer["assistant"]} & known
    own = sum(1 for h in answer["own"] if h["message_id"] in known)
    verdict(f"asiapalast {query['qid']}", "PASS" if got else "FAIL",
            f"{len(got)} of {len(known)} known messages in the two top-10 lists ({own} own), rare words {answer['rare_words']}")
if not naming:
    verdict("asiapalast", "INCONCLUSIVE", "no paragraph names the word")

goedel = answers["q06"]["own"]
verdict("goedel", "PASS" if goedel and (goedel[0]["title"] or "").startswith("Kabbalistische Quersummen") else "FAIL",
        f"rank 1 own title: {goedel[0]['title'] if goedel else None}")

for split in ("pilot", "heldout"):
    rows = []
    for query in queries:
        grades = judgments.get(query["qid"])
        if query.get("split") != split or not grades or query["qid"] == "q07":
            continue
        hits = answers[query["qid"]]["own"] + answers[query["qid"]]["assistant"]
        judged = [grades[h["message_id"]] for h in hits if h["message_id"] in grades]
        rows.append((len(hits), len(judged), sum(1 for g in judged if g > 0)))
    if not rows:
        verdict(f"relevance {split}", "INCONCLUSIVE", "no judgments for this split yet")
        continue
    shown, judged, relevant = (sum(r[i] for r in rows) for i in range(3))
    state = "INCONCLUSIVE" if judged < shown * 0.8 else ("PASS" if relevant / judged >= 0.6 else "FAIL")
    verdict(f"relevance {split}", state,
            f"{relevant} of {judged} judged hits relevant, {shown - judged} of {shown} returned hits never judged")

ALIEN = [
    "Quetzalcoatl und Zirkoniumschrauben im Hyperraumhafen von Xibalba, aber nicht ohne Ombudsfrettchen.",
    "Poronhoitaja laskee tokkansa tunturissa ennen ensilunta ja korjaa aidat, jotka myrsky kaatoi.",
    "After the tea interval the spinner took three wickets and the follow-on was enforced at Headingley.",
]
for n, paragraph in enumerate(ALIEN, 1):
    nothing, _ = call("/api/recall", {"text": paragraph})
    count = len(nothing["own"]) + len(nothing["assistant"])
    # the control is only valid when none of its words occur in the corpus
    state = "INCONCLUSIVE" if nothing["rare_words"] else ("PASS" if count == 0 else "FAIL")
    verdict(f"nothing {n}", state, f"{count} hits, corpus words found: {nothing['rare_words']}")

client_ms, server_ms, leg_ms = [], [], {}
for n in range(102):
    answer, ms = recall(queries[n % len(queries)])
    client_ms.append(ms)
    server_ms.append(answer["ms"]["total"])
    for leg, value in answer["ms"].items():
        leg_ms.setdefault(leg, []).append(value)


def p95(values):
    return statistics.quantiles(values, n=20)[18]


verdict("latency", "PASS" if p95(client_ms) < 1000 else "FAIL",
        f"n={len(client_ms)} client p50 {statistics.median(client_ms):.0f} ms p95 {p95(client_ms):.0f} ms max {max(client_ms):.0f} ms; "
        f"server p50 {statistics.median(server_ms):.0f} ms p95 {p95(server_ms):.0f} ms; per leg p50/p95 "
        + ", ".join(f"{leg} {statistics.median(v):.0f}/{p95(v):.0f}" for leg, v in leg_ms.items() if len(v) > 20))

health_ms = []
for n in range(10):
    worker = threading.Thread(target=recall, args=(queries[n % len(queries)],))
    worker.start()
    time.sleep(0.05)
    _, ms = call("/health")
    health_ms.append(ms)
    worker.join()
verdict("not blocked", "PASS" if max(health_ms) < 300 else "FAIL",
        f"/health during a recall: median {statistics.median(health_ms):.0f} ms, max {max(health_ms):.0f} ms over 10 tries")
