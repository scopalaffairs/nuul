"""Score each retrieval run against blind judgments, or build the judging page.

    python3 score.py page  pool.json judge.html
    python3 score.py score pool.json judgments.json
    python3 score.py selftest

Judgments: {"<qid>": {"<message id>": 0|1|2}}; 1 = related, 2 = exactly what I wanted.
A pooled candidate without a judgment makes the query inconclusive, never a miss.
"""
import json
import math
import random
import sys


def metrics(ranked, grades, k=10):
    relevant = sum(1 for g in grades.values() if g > 0)
    if not relevant:
        return None
    gains = [grades.get(i, 0) for i in ranked[:k]]
    dcg = sum((2 ** g - 1) / math.log2(n + 2) for n, g in enumerate(gains))
    ideal = sorted(grades.values(), reverse=True)[:k]
    idcg = sum((2 ** g - 1) / math.log2(n + 2) for n, g in enumerate(ideal))
    first = next((n + 1 for n, g in enumerate(gains) if g > 0), None)
    return {"recall": sum(1 for g in gains if g > 0) / relevant, "ndcg": dcg / idcg, "mrr": 1 / first if first else 0.0}


def score(pool, judgments):
    table, skipped = {}, []
    for q in pool["queries"]:
        grades = judgments.get(q["qid"], {})
        pooled = {i for ids in q["runs"].values() for i in ids}
        if pooled - grades.keys():
            skipped.append(f'{q["qid"]}: {len(pooled - grades.keys())} unjudged')
            continue
        for run, ranked in q["runs"].items():
            m = metrics(ranked, grades)
            if m:
                table.setdefault((q.get("split", "dev"), run), []).append(m)
    return table, skipped


def report(table, skipped):
    print(f'{"split":8} {"run":16} {"n":>3} {"recall@10":>10} {"nDCG@10":>8} {"MRR":>6}')
    for (split, run), rows in sorted(table.items()):
        mean = lambda key: sum(r[key] for r in rows) / len(rows)
        print(f'{split:8} {run:16} {len(rows):3} {mean("recall"):10.3f} {mean("ndcg"):8.3f} {mean("mrr"):6.3f}')
    for line in skipped:
        print("INCONCLUSIVE", line)


PAGE = """<!doctype html><meta charset="utf-8"><title>Recall-Goldsatz</title>
<style>
body{font:16px/1.5 system-ui;max-width:780px;margin:0 auto;padding:16px;background:#fafaf7;color:#1c1c1c}
.q{position:sticky;top:0;background:#fff8d6;border:1px solid #d8c96a;padding:12px;border-radius:6px;white-space:pre-wrap;max-height:30vh;overflow:auto}
.c{border:1px solid #ccc;background:#fff;border-radius:6px;padding:12px;margin:12px 0}
.c[data-g="0"]{opacity:.45}.c[data-g="1"]{border-color:#3a7}.c[data-g="2"]{border-color:#3a7;border-width:3px}
.meta{font-size:13px;color:#555}.x{white-space:pre-wrap;margin:8px 0}
button{font:inherit;padding:6px 12px;margin-right:6px;border:1px solid #888;border-radius:4px;background:#fff;cursor:pointer}
button.on{background:#1c1c1c;color:#fff}nav{display:flex;gap:8px;align-items:center;margin:12px 0;flex-wrap:wrap}
</style>
<nav><button id="prev">←</button><b id="pos"></b><button id="next">→</button><span id="left"></span>
<button id="export">Bewertungen speichern (JSON)</button></nav>
<div class="q" id="q"></div><div id="list"></div>
<script>
const DATA = __DATA__;
const KEY = "recall-judgments";
let J = {}; try { J = JSON.parse(localStorage.getItem(KEY)) || {}; } catch (e) {}
let n = 0;
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(J)); } catch (e) {} };
function render() {
  const q = DATA[n];
  document.getElementById("pos").textContent = `Absatz ${n + 1} / ${DATA.length}`;
  const open = DATA.reduce((s, d) => s + d.cands.filter(c => (J[d.qid] || {})[c.id] === undefined).length, 0);
  document.getElementById("left").textContent = `noch ${open} offen`;
  document.getElementById("q").textContent = q.text;
  const list = document.getElementById("list"); list.textContent = "";
  for (const c of q.cands) {
    const g = (J[q.qid] || {})[c.id];
    const el = document.createElement("div"); el.className = "c"; if (g !== undefined) el.dataset.g = g;
    const meta = document.createElement("div"); meta.className = "meta";
    meta.textContent = `${c.role === "user" ? "ich" : c.role} · ${c.date || "?"} · ${c.title || ""} · ${c.chars} Zeichen`;
    const x = document.createElement("div"); x.className = "x"; x.textContent = c.excerpt;
    el.append(meta, x);
    [["nicht", 0], ["verwandt", 1], ["genau das", 2]].forEach(([label, v]) => {
      const b = document.createElement("button"); b.textContent = label; if (g === v) b.className = "on";
      b.onclick = () => { (J[q.qid] = J[q.qid] || {})[c.id] = v; save(); render(); };
      el.append(b);
    });
    list.append(el);
  }
}
document.getElementById("prev").onclick = () => { n = Math.max(0, n - 1); render(); scrollTo(0, 0); };
document.getElementById("next").onclick = () => { n = Math.min(DATA.length - 1, n + 1); render(); scrollTo(0, 0); };
document.getElementById("export").onclick = () => {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify(J, null, 1)], {type: "application/json"}));
  a.download = "judgments.json"; a.click();
};
render();
</script>"""


def page(pool):
    rng = random.Random(7)
    data = []
    for q in pool["queries"]:
        ids = sorted({i for ids in q["runs"].values() for i in ids})
        rng.shuffle(ids)  # blind: no run name, no score, no rank
        cands = [{k: pool["docs"][f'{q["qid"]}:{i}'][k] for k in ("id", "role", "date", "title", "chars", "excerpt")}
                 for i in ids]
        data.append({"qid": q["qid"], "text": q["text"], "cands": cands})
    return PAGE.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))


def selftest():
    pool = {"queries": [{"qid": "q", "split": "dev", "runs": {"good": ["a", "b"], "bad": ["c", "d"]}}]}
    grades = {"q": {"a": 2, "b": 1, "c": 0, "d": 0}}
    table, skipped = score(pool, grades)
    assert not skipped and table[("dev", "good")][0]["recall"] == 1.0 and table[("dev", "bad")][0]["recall"] == 0.0
    swapped = metrics(["b", "a"], grades["q"])
    assert swapped["recall"] == 1.0 and swapped["ndcg"] < 1.0, "rank order must move nDCG but not recall"
    del grades["q"]["d"]
    table, skipped = score(pool, grades)
    assert not table and skipped == ["q: 1 unjudged"], "a missing judgment must be inconclusive"
    print("selftest ok")


if __name__ == "__main__":
    cmd = sys.argv[1]
    if cmd == "selftest":
        selftest()
    elif cmd == "page":
        open(sys.argv[3], "w").write(page(json.load(open(sys.argv[2]))))
    elif cmd == "score":
        report(*score(json.load(open(sys.argv[2])), json.load(open(sys.argv[3]))))
