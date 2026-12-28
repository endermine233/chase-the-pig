#!/usr/bin/env python3
"""
Chase the Pig - train the AI on games saved by the LAN server.

    python3 train.py            # retrain from data/chase-the-pig.db and print a report

The server also runs this by itself every few hands, so you don't have to.

What it learns (two separate models, written to data/model.json):
  human  - how the real people who play on this server choose cards: in each kind
           of situation (leading, following when you could duck, following a trick
           with points in it, throwing away, ...) how often they pick each option
           (lowest card, highest card, duck under the winner, dump the most
           dangerous card, ...). The computer players use it to predict people.
  ai     - the same thing for the computer players' own Normal/Hard choices, so that
           their simulations of each other match how they really play.

Each model is tested on hands it wasn't trained on (every 5th hand is held out) and
is only switched on if it predicts those held-out moves clearly better (by 5
points) than the game's built-in rules do.
"""
import json, os, sqlite3, sys, time

HERE = os.path.dirname(os.path.abspath(__file__))
DB = os.path.join(HERE, "data", "chase-the-pig.db")
MODEL = os.path.join(HERE, "data", "model.json")
MIN_DECISIONS = {"human": 300, "ai": 500}   # don't trust a model trained on less than this
MIN_TEST = 50
MARGIN = 0.05                               # must beat the built-in rules clearly, not by noise


def connect(path=DB):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    con = sqlite3.connect(path, timeout=10)
    con.executescript("""
      CREATE TABLE IF NOT EXISTS hands(
        id INTEGER PRIMARY KEY AUTOINCREMENT, saved_at TEXT, mode TEXT, rules INTEGER,
        seats TEXT, deal TEXT, leader INTEGER, reveals TEXT, forced TEXT, tricks TEXT, scores TEXT);
      CREATE TABLE IF NOT EXISTS decisions(
        hand_id INTEGER, seat INTEGER, who TEXT, level TEXT, ctx TEXT,
        avail TEXT, match TEXT, heur TEXT, card TEXT);
      CREATE INDEX IF NOT EXISTS decisions_hand ON decisions(hand_id);
    """)
    return con


def _add(counts, key, avail, match):
    d = counts.setdefault(key, {})
    for a in avail:
        n, t = d.get(a, [0, 0])
        d[a] = [n + (1 / len(match) if a in match else 0), t + 1]


def _predict(counts, ctx, avail, heur):
    """The option the trained model thinks is most likely (same formula as the game)."""
    kind = ctx.split("_")[0]
    c = counts.get(ctx) or counts.get("_" + kind) or {}
    def w(a):
        n, t = c.get(a, [0, 0])
        prior = 2 if a in heur else 0.2
        return (n + prior) / (t + 3)
    return max(avail, key=w)


def train(db_path=DB, out_path=MODEL):
    con = connect(db_path)
    hands = con.execute("SELECT COUNT(*) FROM hands").fetchone()[0]
    rows = con.execute("SELECT hand_id, who, level, ctx, avail, match, heur FROM decisions").fetchall()
    con.close()
    model = {"version": 1, "trained_at": time.strftime("%Y-%m-%d %H:%M:%S"), "hands": hands}
    report = {}
    for group in ("human", "ai"):
        sel = [r for r in rows if r[1] == group and (group == "human" or r[2] in ("normal", "hard"))]
        train_rows = [r for r in sel if r[0] % 5 != 0]
        test_rows = [r for r in sel if r[0] % 5 == 0]
        counts = {}
        for _, _, _, ctx, avail, match, _ in train_rows:
            avail, match = json.loads(avail), json.loads(match)
            if not avail or not match:
                continue
            _add(counts, ctx, avail, match)
            _add(counts, "_" + ctx.split("_")[0], avail, match)
        right_model = right_rules = tested = 0
        for _, _, _, ctx, avail, match, heur in test_rows:
            avail, match, heur = json.loads(avail), json.loads(match), json.loads(heur)
            if not avail or not match:
                continue
            tested += 1
            right_model += _predict(counts, ctx, avail, heur) in match
            right_rules += any(h in match for h in heur)
        acc_m = right_model / tested if tested else 0
        acc_r = right_rules / tested if tested else 0
        use = len(train_rows) >= MIN_DECISIONS[group] and tested >= MIN_TEST and acc_m >= acc_r + MARGIN
        model[group] = {"n": len(train_rows), "ctx": counts}
        model["use_" + group] = use
        report[group] = {"decisions": len(sel), "trained_on": len(train_rows), "tested_on": tested,
                         "model_accuracy": round(acc_m, 3), "built_in_rules_accuracy": round(acc_r, 3), "in_use": use}
    model["report"] = report
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(model, f, separators=(",", ":"))
    os.replace(tmp, out_path)
    return model


def describe(model):
    lines = [f"Hands saved: {model['hands']}"]
    names = {"human": "How people play", "ai": "How the computer players play"}
    for g in ("human", "ai"):
        r = model["report"][g]
        if not r["tested_on"]:
            lines.append(f"  {names[g]}: {r['decisions']} decisions saved, not enough held-out hands to test yet")
            continue
        verdict = "IN USE" if r["in_use"] else (
            f"not used yet (needs {MIN_DECISIONS[g]}+ training decisions)" if r["trained_on"] < MIN_DECISIONS[g]
            else f"not used (must beat the built-in rules by {MARGIN:.0%} first)")
        lines.append(f"  {names[g]}: trained on {r['trained_on']} decisions, tested on {r['tested_on']}: "
                     f"predicts {r['model_accuracy']:.0%} of moves vs {r['built_in_rules_accuracy']:.0%} for the built-in rules -> {verdict}")
    return "\n".join(lines)


if __name__ == "__main__":
    db = sys.argv[1] if len(sys.argv) > 1 else DB
    if not os.path.exists(db):
        print("No games saved yet. Play some hands on the LAN server first.")
        sys.exit(0)
    print(describe(train(db)))
