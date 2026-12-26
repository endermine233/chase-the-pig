"""
Chase-the-Pig style card game: simulator + Monte Carlo "best card" advisor.

Rules implemented (as described by the user):
  - 4 players, 13 cards each, must follow the led suit if possible.
  - Highest card of the led suit wins the trick (A high, 2 low); winner leads next.
  - Hearts 2-4 = 0, 5-10 = -10, J = -20, Q = -30, K = -40, A = -50   (all hearts = -200)
  - Q of spades = -100, J of diamonds = +100
  - 10 of clubs doubles the player's final hand value; alone (no hearts, Q♠ or J♦) it is +50
  - Collect ALL hearts -> hearts become positive (+200)
  - Collect all hearts + Q♠ + J♦ + 10♣ -> instant win (scored here as +1000)
  - A player reaching -1000 cumulative loses the game.

Usage:
  python pig_ai.py benchmark [games]         # AI vs heuristic bots
  python pig_ai.py advise                    # advisor during a real game (game gets saved)
  python pig_ai.py record                    # enter a game without advice, just to learn from it
  python pig_ai.py profiles                  # show what it has learned about each player
  python pig_ai.py demo-learning             # test that learning helps, on simulated players
"""
import random, sys, time

SUITS = "SHDC"          # spades, hearts, diamonds, clubs
RANKS = "23456789TJQKA"
DECK = [r + s for s in SUITS for r in RANKS]
QS, JD, TC = "QS", "JD", "TC"
HEART_VAL = {**{r: 0 for r in "234"}, **{r: -10 for r in "56789T"}, "J": -20, "Q": -30, "K": -40, "A": -50}

def rank(c): return RANKS.index(c[0])
def suit(c): return c[1]

def score_pile(pile):
    hearts = [c for c in pile if suit(c) == "H"]
    if len(hearts) == 13 and QS in pile and JD in pile and TC in pile:
        return 1000                                   # instant win
    if TC in pile and not hearts and QS not in pile and JD not in pile:
        return 50                                     # 10♣ as the only scoring card
    h = sum(HEART_VAL[c[0]] for c in hearts)
    if len(hearts) == 13:
        h = -h                                        # all hearts -> positive
    v = h + (-100 if QS in pile else 0) + (100 if JD in pile else 0)
    if TC in pile:
        v *= 2
    return v

def legal(hand, trick):
    if not trick:
        return list(hand)
    led = suit(trick[0][1])
    follow = [c for c in hand if suit(c) == led]
    return follow or list(hand)

def trick_winner(trick):
    led = suit(trick[0][1])
    return max((p for p in trick if suit(p[1]) == led), key=lambda p: rank(p[1]))[0]

def danger(c):
    """How bad a card is to be stuck with (higher = dump it sooner)."""
    if c == QS: return 200
    if suit(c) == "H": return 20 + 10 * rank(c)
    if c in ("AS", "KS"): return 120
    if c == TC: return 60
    if c == JD: return -100
    return rank(c)

# ---------------------------------------------------------------- heuristic bot
def heuristic_move(hand, trick, state):
    """A sensible rule-based player (also used inside Monte Carlo rollouts)."""
    moves = legal(hand, trick)
    if len(moves) == 1:
        return moves[0]
    played = state["played"]
    me = state["me"]
    if not trick:                                     # leading
        qs_out = QS not in played and QS not in hand
        def lead_key(c):
            k = rank(c)
            if suit(c) == "H": k += 8                 # avoid leading hearts
            if suit(c) == "S" and qs_out and rank(c) < rank(QS): k -= 6  # smoke out pig
            if c in (QS, JD, TC): k += 30
            return k
        return min(moves, key=lead_key)
    led = suit(trick[0][1])
    cards_in = [c for _, c in trick]
    if suit(moves[0]) != led or not any(suit(m) == led for m in moves):
        # void: discard. If a JD/positive trick is being won by someone else, still dump danger.
        return max(moves, key=danger)
    win_card = max((c for c in cards_in if suit(c) == led), key=rank)
    trick_val = score_pile(cards_in)
    last = len(trick) == 3
    under = [m for m in moves if rank(m) < rank(win_card)]
    over = [m for m in moves if rank(m) > rank(win_card)]
    if last and over and trick_val >= 0 and QS not in cards_in:
        # safe to win: dump highest (but don't win with QS onto nothing unless it's all we have)
        safe = [m for m in over if m != QS] or over
        if JD in cards_in or trick_val > 0:
            return min(safe, key=rank) if not under else max(safe, key=rank)
        return max(safe, key=rank)
    if under:
        # spade danger: don't drop QS on our own win; play highest card that still ducks
        return max(under, key=rank)
    # must win: if not last, play highest (we're winning anyway); avoid giving away QS to self
    non_qs = [m for m in over if m != QS] or over
    return max(non_qs, key=rank) if last else min(non_qs, key=rank)

def random_move(hand, trick, state):
    return random.choice(legal(hand, trick))

# ---------------------------------------------------------------- game engine
def play_hand(policies, hands, leader=None, record=None):
    hands = [list(h) for h in hands]
    piles = [[] for _ in range(4)]
    played, voids = set(), [set() for _ in range(4)]
    if leader is None:
        leader = next(i for i in range(4) if "2C" in hands[i])
    for _ in range(13):
        trick = []
        for k in range(4):
            p = (leader + k) % 4
            state = {"me": p, "played": played, "voids": voids, "piles": piles,
                     "hands_sizes": [len(h) for h in hands], "leader": leader}
            c = policies[p](hands[p], trick, state)
            assert c in legal(hands[p], trick)
            if trick and suit(c) != suit(trick[0][1]):
                voids[p].add(suit(trick[0][1]))
            hands[p].remove(c)
            trick.append((p, c))
            played.add(c)
        if record is not None:
            record.append([[p, c] for p, c in trick])
        leader = trick_winner(trick)
        piles[leader].extend(c for _, c in trick)
    return [score_pile(p) for p in piles]

# ---------------------------------------------------------------- Monte Carlo AI
def sample_world(me, hand, state, trick):
    """Deal the unseen cards to opponents consistently with known voids and hand sizes."""
    unseen = [c for c in DECK if c not in state["played"] and c not in hand]
    sizes = list(state["hands_sizes"])
    for _ in range(50):
        random.shuffle(unseen)
        hands = [[] for _ in range(4)]
        hands[me] = list(hand)
        pool = list(unseen)
        ok = True
        # place most-constrained players first
        order = sorted([p for p in range(4) if p != me], key=lambda p: -len(state["voids"][p]))
        for p in order:
            allowed = [c for c in pool if suit(c) not in state["voids"][p]]
            if len(allowed) < sizes[p]:
                ok = False; break
            take = allowed[:sizes[p]]
            hands[p] = take
            for c in take: pool.remove(c)
        if ok:
            return hands
    # fallback ignoring voids
    random.shuffle(unseen); hands = [[] for _ in range(4)]; hands[me] = list(hand); i = 0
    for p in range(4):
        if p != me:
            hands[p] = unseen[i:i + sizes[p]]; i += sizes[p]
    return hands

def rollout(me, first_card, hands, state, trick, objective, policies=None):
    policies = policies or [heuristic_move] * 4
    hands = [list(h) for h in hands]
    piles = [list(p) for p in state["piles"]]
    played = set(state["played"]); voids = [set(v) for v in state["voids"]]
    trick = list(trick)
    leader = state["leader"]
    forced = first_card
    while True:
        while len(trick) < 4:
            p = (leader + len(trick)) % 4
            st = {"me": p, "played": played, "voids": voids, "piles": piles,
                  "hands_sizes": [len(h) for h in hands], "leader": leader}
            c = forced if (forced and p == me) else policies[p](hands[p], trick, st)
            forced = None
            if trick and suit(c) != suit(trick[0][1]):
                voids[p].add(suit(trick[0][1]))
            hands[p].remove(c); trick.append((p, c)); played.add(c)
        leader = trick_winner(trick)
        piles[leader].extend(c for _, c in trick)
        trick = []
        if not hands[me]:
            break
    scores = [score_pile(p) for p in piles]
    if objective == "relative":
        return scores[me] - sum(scores[p] for p in range(4) if p != me) / 3
    return scores[me]

def mc_move(hand, trick, state, n_samples=60, objective="relative", verbose=False, policies=None):
    moves = legal(hand, trick)
    if len(moves) == 1:
        return moves[0]
    me = state["me"]
    totals = {m: 0.0 for m in moves}
    for _ in range(n_samples):
        world = sample_world(me, hand, state, trick)
        for m in moves:                               # same world for every move = fair comparison
            totals[m] += rollout(me, m, world, state, trick, objective, policies)
    avg = {m: t / n_samples for m, t in totals.items()}
    best = max(avg, key=avg.get)
    if verbose:
        for m in sorted(avg, key=avg.get, reverse=True):
            print(f"   {pretty(m):>4}: expected {avg[m]:+7.1f}")
    return best

def make_mc(n=60, objective="relative"):
    return lambda h, t, s: mc_move(h, t, s, n, objective)

# ---------------------------------------------------------------- benchmark
def benchmark(games=100, n=40):
    random.seed(1)
    names = {"mc": make_mc(n), "heur": heuristic_move, "rand": random_move}
    for opp in ("rand", "heur"):
        totals = [0, 0, 0, 0]; firsts = 0; t0 = time.time()
        for g in range(games):
            deck = DECK[:]; random.shuffle(deck)
            hands = [deck[i * 13:(i + 1) * 13] for i in range(4)]
            # seat the AI in every seat once per deal (duplicate format -> removes card luck)
            for seat in range(4):
                pols = [names[opp]] * 4; pols[seat] = names["mc"]
                s = play_hand(pols, hands)
                totals[0] += s[seat]
                totals[1] += sum(s[p] for p in range(4) if p != seat) / 3
                firsts += s[seat] == max(s)
            # baseline: all opponents-type in same deal
            s = play_hand([names[opp]] * 4, hands)
            totals[2] += sum(s) / 4
        hands_played = games * 4
        print(f"vs {opp:>5}: AI avg/hand {totals[0]/hands_played:+7.1f} | "
              f"opponents avg {totals[1]/hands_played:+7.1f} | "
              f"same-bot baseline {totals[2]/games:+7.1f} | "
              f"AI top score {100*firsts/hands_played:.0f}% of hands | {time.time()-t0:.0f}s")

# ---------------------------------------------------------------- learning from your games
import json, os
LOG_FILE, PROFILE_FILE = "games.jsonl", "profiles.json"

def context(moves, trick):
    """Describe the decision situation (what a player is choosing between)."""
    if not trick:
        return "lead"
    led = suit(trick[0][1])
    if suit(moves[0]) != led:
        return "discard"
    cards_in = [c for _, c in trick]
    win = max((c for c in cards_in if suit(c) == led), key=rank)
    duck = "canduck" if any(rank(m) < rank(win) for m in moves) else "mustwin"
    pts = "points" if score_pile(cards_in) < 0 or QS in cards_in else "clean"
    pos = "last" if len(trick) == 3 else "mid"
    return f"follow_{duck}_{pts}_{pos}"

def candidates(action, moves, trick):
    """Which card(s) a style-level action points to (mostly exactly one card)."""
    def lo(cs): return [c for c in cs if rank(c) == min(map(rank, cs))] if cs else []
    def hi(cs): return [c for c in cs if rank(c) == max(map(rank, cs))] if cs else []
    if not trick:
        nonh = [m for m in moves if suit(m) != "H"]; h = [m for m in moves if suit(m) == "H"]
        picks = {"lowest_nonheart": lo(nonh), "lowest_heart": lo(h),
                 "highest_nonheart": hi(nonh), "highest_heart": hi(h)}
    else:
        led = suit(trick[0][1])
        if suit(moves[0]) != led:
            h = [m for m in moves if suit(m) == "H"]
            picks = {"max_danger": [max(moves, key=danger)], "highest_heart": hi(h),
                     "lowest": lo(moves), "highest": hi(moves)}
        else:
            win = max((c for _, c in trick if suit(c) == led), key=rank)
            under = [m for m in moves if rank(m) < rank(win)]
            over = [m for m in moves if rank(m) > rank(win)]
            picks = {"duck_high": hi(under), "duck_low": lo(under),
                     "win_low": lo(over), "win_high": hi(over)}
    if action == "other":
        named = {c for v in picks.values() for c in v}
        return [m for m in moves if m not in named]
    return picks.get(action, [])

ACTIONS = {"lead": ["lowest_nonheart", "highest_nonheart", "lowest_heart", "highest_heart", "other"],
           "discard": ["max_danger", "highest_heart", "lowest", "highest", "other"],
           "follow": ["duck_high", "duck_low", "win_low", "win_high", "other"]}

def classify(moves, trick, card):
    ctx = context(moves, trick)
    for a in ACTIONS[ctx.split("_")[0]]:
        if card in candidates(a, moves, trick):
            return ctx, a
    return ctx, None

def learned_policy(profile, prior_weight=2.0):
    """A player model: picks a style-action with the frequencies this person showed,
    blended with the default rule-based player when there is little data."""
    def pol(hand, trick, state):
        moves = legal(hand, trick)
        if len(moves) == 1:
            return moves[0]
        ctx = context(moves, trick)
        counts = profile.get(ctx) or profile.get("_" + ctx.split("_")[0], {})
        hcard = heuristic_move(hand, trick, state)
        opts, weights = [], []
        for a in ACTIONS[ctx.split("_")[0]]:
            cand = candidates(a, moves, trick)
            if cand:
                n, d = counts.get(a, [0, 0])
                prior = prior_weight if hcard in cand else 0.2
                opts.append(cand)
                weights.append((n + prior) / (d + prior_weight + 1))   # P(choose | available)
        cand = random.choices(opts, weights)[0]
        return random.choice(cand)
    return pol

def replay_decisions(game):
    """Every player plays all 13 cards, so after the game their full hand is known.
    Yields (seat, moves, trick_so_far, card_played) for each decision."""
    hands = [[] for _ in range(4)]
    for t in game["tricks"]:
        for p, c in t:
            hands[p].append(c)
    for t in game["tricks"]:
        trick = []
        for p, c in t:
            yield p, legal(hands[p], trick), list(trick), c
            hands[p].remove(c)
            trick.append((p, c))

def learn(log_file=LOG_FILE, games=None):
    if games is None:
        games = [json.loads(l) for l in open(log_file)] if os.path.exists(log_file) else []
    profiles = {}
    for g in games:
        for p, moves, trick, c in replay_decisions(g):
            if len(moves) == 1:
                continue
            ctx = context(moves, trick)
            prof = profiles.setdefault(g["players"][p], {}).setdefault(ctx, {})
            avail = [a for a in ACTIONS[ctx.split("_")[0]] if candidates(a, moves, trick)]
            match = [a for a in avail if c in candidates(a, moves, trick)]
            for a in avail:                      # store (times chosen, times available)
                n, d = prof.get(a, [0, 0])
                prof[a] = [n + (1 / len(match) if a in match else 0), d + 1]
    for prof in profiles.values():
        for ctx in [c for c in prof if not c.startswith("_")]:
            pool = prof.setdefault("_" + ctx.split("_")[0], {})
            for a, (n, d) in prof[ctx].items():
                pn, pd = pool.get(a, [0, 0]); pool[a] = [pn + n, pd + d]
    return profiles

def summarize(profiles):
    labels = {"_lead": "Leading", "_follow": "Following suit", "_discard": "Void (discarding)"}
    for name, prof in profiles.items():
        print(f"\n{name}:")
        for k, lab in labels.items():
            if k in prof:
                parts = ", ".join(f"{a} {100*n/d:.0f}%" for a, (n, d) in
                                  sorted(prof[k].items(), key=lambda x: -x[1][0] / max(x[1][1], 1)) if d and n)
                print(f"  {lab:<18} {parts}")

def prediction_accuracy(games, model_for):
    """How often the model's most likely card matches what the player actually did."""
    hits = tot = 0
    for g in games:
        for p, moves, trick, c in replay_decisions(g):
            if len(moves) == 1 or g["players"][p] == "me":
                continue
            pol = model_for(g["players"][p])
            guesses = [pol(moves, trick,
                           {"me": p, "played": set(), "voids": [set()]*4, "piles": [[]]*4,
                            "hands_sizes": [13]*4, "leader": 0}) for _ in range(15)]
            hits += guesses.count(c) / 15; tot += 1
    return hits / max(tot, 1)

# ---------------------------------------------------------------- demo: does learning help?
def style_player(win_bias, dump_hearts, lead_high):
    """A simulated 'human' with consistent habits different from the default model."""
    def pol(hand, trick, state):
        moves = legal(hand, trick)
        if not trick:
            return max(moves, key=rank) if random.random() < lead_high else min(moves, key=rank)
        led = suit(trick[0][1])
        if suit(moves[0]) != led:
            hearts = [m for m in moves if suit(m) == "H"]
            if hearts and random.random() < dump_hearts:
                return max(hearts, key=rank)
            return min(moves, key=rank) if random.random() < 0.6 else max(moves, key=danger)
        return max(moves, key=rank) if random.random() < win_bias else min(moves, key=rank)
    return pol

def demo_learning(n_train=60, n_test=80, mc_n=30):
    random.seed(3)
    people = {"Ali": style_player(0.8, 0.1, 0.7),    # plays high, aggressive
              "Sara": style_player(0.1, 0.9, 0.1),   # ducks, dumps hearts
              "Omar": style_player(0.5, 0.5, 0.4)}
    names = ["me", "Ali", "Sara", "Omar"]
    def deal():
        d = DECK[:]; random.shuffle(d); return [d[i*13:(i+1)*13] for i in range(4)]
    # 1) "you" play & log games
    log = []
    for _ in range(n_train):
        rec = []
        play_hand([heuristic_move] + [people[n] for n in names[1:]], deal(), record=rec)
        log.append({"players": names, "tricks": rec})
    profiles = learn(games=log)
    summarize({k: v for k, v in profiles.items() if k != "me"})
    # 2) prediction accuracy on fresh games
    test_log = []
    for _ in range(n_test):
        rec = []
        play_hand([heuristic_move] + [people[n] for n in names[1:]], deal(), record=rec)
        test_log.append({"players": names, "tricks": rec})
    acc_default = prediction_accuracy(test_log, lambda n: heuristic_move)
    acc_learned = prediction_accuracy(test_log, lambda n: learned_policy(profiles[n]))
    print(f"\nPredicting opponents' next card on {n_test} new games:")
    print(f"  default model {100*acc_default:.0f}%   learned model {100*acc_learned:.0f}%")
    # 3) does the advisor score more with learned models?
    learned_pols = [heuristic_move] + [learned_policy(profiles[n]) for n in names[1:]]
    tot_d = tot_l = 0
    for g in range(n_test):
        hands = deal(); s = random.getstate()
        opp = [people[n] for n in names[1:]]
        random.setstate(s)
        a = play_hand([lambda h, t, st: mc_move(h, t, st, mc_n)] + opp, hands)
        random.setstate(s)
        b = play_hand([lambda h, t, st: mc_move(h, t, st, mc_n, policies=learned_pols)] + opp, hands)
        tot_d += a[0] - sum(a[1:]) / 3; tot_l += b[0] - sum(b[1:]) / 3
    print(f"\nAdvisor's score vs opponents' average, same {n_test} deals:")
    print(f"  default model {tot_d/n_test:+.1f} per hand   learned model {tot_l/n_test:+.1f} per hand")

# ---------------------------------------------------------------- interactive advisor / recorder
SUIT_SYM = {"S": "♠", "H": "♥", "D": "♦", "C": "♣"}
def pretty(c): return ("10" if c[0] == "T" else c[0]) + SUIT_SYM[c[1]]
def parse(tok):
    tok = tok.strip().upper().replace("10", "T")
    for k, v in SUIT_SYM.items(): tok = tok.replace(v, k)
    if len(tok) != 2 or tok[0] not in RANKS or tok[1] not in SUITS:
        raise ValueError(f"bad card '{tok}' (use e.g. QS, 10C, AH, 7D)")
    return tok

def ask_card(prompt, default=None):
    while True:
        t = input(prompt).strip()
        if not t and default: return default
        try: return parse(t)
        except ValueError as e: print(" ", e)

def play_session(give_advice=True):
    print("Seats: you are 0, then 1,2,3 clockwise. Cards like QS 10C AH 7D.")
    names = ["me"] + [input(f"Name of player in seat {i}: ").strip() or f"P{i}" for i in (1, 2, 3)]
    profiles = learn()
    pols = [heuristic_move] + [learned_policy(profiles[n]) if n in profiles else heuristic_move
                               for n in names[1:]]
    known = [n for n in names[1:] if n in profiles]
    print(f"Learned profiles loaded for: {', '.join(known) or 'nobody yet'}")
    hand = [parse(t) for t in input("Your 13 cards: ").split()]
    leader = int(input("Who leads first trick (0-3)? "))
    played, voids, piles, sizes, log = set(), [set() for _ in range(4)], [[] for _ in range(4)], [13]*4, []
    for t in range(13):
        trick = []
        print(f"\n--- Trick {t+1} (leader: {names[leader]}) ---  hand: "
              f"{' '.join(pretty(c) for c in sorted(hand, key=lambda c: (c[1], rank(c))))}")
        for k in range(4):
            p = (leader + k) % 4
            if p == 0:
                best = None
                if give_advice:
                    st = {"me": 0, "played": played, "voids": voids, "piles": piles,
                          "hands_sizes": sizes, "leader": leader}
                    best = mc_move(hand, trick, st, n_samples=300, verbose=True, policies=pols)
                c = ask_card(f" Your card{' [enter = ' + pretty(best) + ']' if best else ''}: ", best)
                while c not in legal(hand, trick):
                    c = ask_card(" Not a legal card for you, try again: ")
                hand.remove(c)
            else:
                c = ask_card(f" {names[p]} played: ")
            if trick and suit(c) != suit(trick[0][1]):
                voids[p].add(suit(trick[0][1]))
            trick.append((p, c)); played.add(c); sizes[p] -= 1
        log.append([[p, c] for p, c in trick])
        leader = trick_winner(trick)
        piles[leader].extend(c for _, c in trick)
        print(f" {names[leader]} takes it. Scores: " +
              ", ".join(f"{names[i]} {score_pile(piles[i]):+d}" for i in range(4)))
    with open(LOG_FILE, "a") as f:
        f.write(json.dumps({"players": names, "tricks": log}) + "\n")
    print(f"\nGame saved to {LOG_FILE}. The advisor will use it next time.")

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "benchmark"
    if cmd == "advise":
        play_session(True)
    elif cmd == "record":
        play_session(False)
    elif cmd == "profiles":
        summarize(learn())
    elif cmd == "demo-learning":
        demo_learning()
    else:
        benchmark(int(sys.argv[2]) if len(sys.argv) > 2 else 30)
