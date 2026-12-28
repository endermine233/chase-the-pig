#!/usr/bin/env python3
"""
Chase the Pig - LAN server.

Run this on ONE computer:      python3 server.py          (Windows: py server.py)
Optional port:                 python3 server.py 9000
Then everyone on the same Wi-Fi opens the address it prints, e.g. http://192.168.1.20:8080

It serves the game page and passes messages between the players' browsers.
The game itself runs in the browser of whoever creates a table (the host).

It also keeps a database of the hands played here (data/chase-the-pig.db, no
player names) and trains the AI on them every few hands (see train.py). Players
can switch saving off in the game; hands with anyone who opted out aren't saved.
Needs only Python 3.8+; nothing to install.
"""
import json, os, queue, re, socket, sys, threading, time
import train as trainer
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOM_RE = re.compile(r"^[a-z0-9][a-z0-9_.-]{0,47}$")
TOPIC_RE = re.compile(r"^[a-z][a-z0-9_.-]{0,47}$")
MAX_BODY = 64 * 1024
MAX_RECORD = 512 * 1024
RETRAIN_EVERY = 3            # hands
db_lock = threading.Lock()
saved_since_train = 0

lock = threading.Lock()
clients = {}   # peer id -> queue of outgoing messages
rooms = {}     # room name -> {peer id: presence dict}


def push(peer, msg):
    q = clients.get(peer)
    if q is not None:
        q.put(msg)


def room_update(room, joined=(), left=()):
    """Tell everyone in a room who is there now (call with lock held)."""
    members = rooms.get(room, {})
    lst = [{"peer": p, "presence": pr} for p, pr in members.items()]
    for p in list(members):
        push(p, {"type": "peers", "room": room, "peers": lst, "joined": list(joined), "left": list(left)})


def drop(peer):
    with lock:
        clients.pop(peer, None)
        for r in list(rooms):
            m = rooms[r]
            if peer in m:
                del m[peer]
                room_update(r, left=[peer])
            if not m:
                rooms.pop(r, None)


CARD_RE = re.compile(r"^[2-9TJQKA][SHDC]$")
WORD_RE = re.compile(r"^[a-z_]{1,40}$")


def _cards(v, n=None):
    return isinstance(v, list) and (n is None or len(v) == n) and all(isinstance(c, str) and CARD_RE.match(c) for c in v)


def save_hand(h):
    """Check a finished hand sent by a host browser and store it. Returns True if saved."""
    global saved_since_train
    if not isinstance(h, dict) or h.get("v") != 1:
        return False
    deal, tricks, decs = h.get("deal"), h.get("tricks"), h.get("decisions")
    if not (isinstance(deal, list) and len(deal) == 4 and all(_cards(x, 13) for x in deal)):
        return False
    if not (isinstance(tricks, list) and len(tricks) == 13 and isinstance(decs, list) and len(decs) <= 52):
        return False
    for t in tricks:
        if not (isinstance(t, list) and len(t) == 4 and all(isinstance(x, list) and len(x) == 2 and x[0] in (0, 1, 2, 3) and isinstance(x[1], str) and CARD_RE.match(x[1]) for x in t)):
            return False
    rows = []
    for d in decs:
        if not isinstance(d, dict) or d.get("seat") not in (0, 1, 2, 3) or d.get("who") not in ("human", "ai"):
            return False
        ctx, card = d.get("ctx"), d.get("card")
        lists = [d.get(k) for k in ("avail", "match", "heur")]
        if not (isinstance(ctx, str) and WORD_RE.match(ctx) and isinstance(card, str) and CARD_RE.match(card)
                and all(isinstance(x, list) and len(x) <= 8 and all(isinstance(a, str) and WORD_RE.match(a) for a in x) for x in lists)):
            return False
        level = d.get("level") if d.get("level") in ("easy", "normal", "hard") else None
        rows.append((d["seat"], d["who"], level, ctx, *[json.dumps(x) for x in lists], card))
    seats = h.get("seats") if isinstance(h.get("seats"), list) else []
    scores = h.get("scores") if isinstance(h.get("scores"), list) else []
    with db_lock:
        con = trainer.connect()
        cur = con.execute("INSERT INTO hands(saved_at, mode, rules, seats, deal, leader, reveals, forced, tricks, scores) VALUES (?,?,?,?,?,?,?,?,?,?)",
                          (time.strftime("%Y-%m-%d %H:%M:%S"), str(h.get("mode", ""))[:10], int(h.get("rules") or 0),
                           json.dumps(seats)[:400], json.dumps(deal), int(h.get("leader") or 0),
                           json.dumps(h.get("reveals") or {})[:200], json.dumps(h.get("forced"))[:10], json.dumps(tricks), json.dumps(scores)[:100]))
        hid = cur.lastrowid
        con.executemany("INSERT INTO decisions(hand_id, seat, who, level, ctx, avail, match, heur, card) VALUES (?,?,?,?,?,?,?,?,?)",
                        [(hid, *r) for r in rows])
        con.commit(); con.close()
        saved_since_train += 1
        due = saved_since_train >= RETRAIN_EVERY
        if due:
            saved_since_train = 0
    if due:
        threading.Thread(target=retrain, daemon=True).start()
    return True


def retrain():
    try:
        with db_lock:
            model = trainer.train()
        print("\n  AI retrained on saved games:\n  " + trainer.describe(model).replace("\n", "\n  ") + "\n", flush=True)
    except Exception as e:
        print("  Training failed:", e, flush=True)


class Handler(BaseHTTPRequestHandler):
    server_version = "ChaseThePig/1.0"

    def log_message(self, *a):
        pass

    def _send(self, code, body=b"", ctype="text/plain; charset=utf-8"):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        url = urlparse(self.path)
        if url.path in ("/", "/index.html"):
            with open(os.path.join(HERE, "index.html"), encoding="utf-8") as f:
                page = f.read()
            # load the LAN connection layer before the game's own script
            page = page.replace("<head>", '<head>\n<script src="/lan.js"></script>', 1)
            self._send(200, page.encode("utf-8"), "text/html; charset=utf-8")
        elif url.path == "/lan.js":
            with open(os.path.join(HERE, "lan.js"), "rb") as f:
                self._send(200, f.read(), "application/javascript; charset=utf-8")
        elif url.path == "/model.json":
            try:
                with open(trainer.MODEL, "rb") as f:
                    self._send(200, f.read(), "application/json")
            except OSError:
                self._send(200, b"{}", "application/json")
        elif url.path == "/events":
            self.events(parse_qs(url.query).get("peer", [""])[0])
        else:
            self._send(404, b"Not found")

    def events(self, peer):
        if not re.match(r"^[A-Za-z0-9_-]{4,40}$", peer):
            return self._send(400, b"bad peer")
        q = queue.Queue()
        with lock:
            old = clients.get(peer)
            clients[peer] = q
        if old is not None:
            old.put(None)            # end the previous stream of a reconnecting browser
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()
        try:
            self.wfile.write(b"retry: 1500\n\n")
            self.wfile.flush()
            while True:
                try:
                    msg = q.get(timeout=10)
                except queue.Empty:
                    self.wfile.write(b": ping\n\n")   # also detects closed tabs
                    self.wfile.flush()
                    continue
                if msg is None:
                    break
                self.wfile.write(("data: " + json.dumps(msg, separators=(",", ":")) + "\n\n").encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            with lock:
                mine = clients.get(peer) is q
            if mine:
                drop(peer)

    def do_POST(self):
        path = urlparse(self.path).path
        if path == "/record":
            n = int(self.headers.get("Content-Length") or 0)
            if n <= 0 or n > MAX_RECORD:
                return self._send(413, b"too large")
            try:
                ok = save_hand(json.loads(self.rfile.read(n)))
            except Exception:
                ok = False
            return self._send(204 if ok else 400, b"" if ok else b"bad hand")
        if path != "/msg":
            return self._send(404, b"Not found")
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return self._send(413, b"too large")
        try:
            m = json.loads(self.rfile.read(n))
            peer, kind, room = m["peer"], m["k"], m["room"]
            assert isinstance(peer, str) and isinstance(room, str)
        except Exception:
            return self._send(400, b"bad message")
        if room != "lobby" and not ROOM_RE.match(room):
            return self._send(400, b"bad room")
        with lock:
            if peer not in clients:
                return self._send(409, b"not connected")
            members = rooms.setdefault(room, {})
            if kind == "join":
                pres = m.get("presence") if isinstance(m.get("presence"), dict) else {}
                new = peer not in members
                members[peer] = pres if (new or pres) else members[peer]
                room_update(room, joined=[peer] if new else [])
            elif kind == "leave":
                if peer in members:
                    del members[peer]
                    room_update(room, left=[peer])
            elif kind == "presence":
                pres = m.get("presence")
                if isinstance(pres, dict) and len(json.dumps(pres)) <= 4096 and peer in members:
                    members[peer] = pres
                    room_update(room)
            elif kind == "emit":
                topic = m.get("topic")
                if peer in members and isinstance(topic, str) and TOPIC_RE.match(topic) \
                        and len(json.dumps(m.get("data"))) <= 8192:
                    out = {"type": "emit", "room": room, "topic": topic, "data": m.get("data"), "peer": peer}
                    for p in list(members):
                        push(p, out)
            if not members:
                rooms.pop(room, None)
        self._send(204)


def lan_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))   # no packet is sent; this just picks the LAN interface
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8080
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    ip = lan_ip()
    print("\n  Chase the Pig is running.\n")
    print(f"  On this computer:      http://localhost:{port}")
    print(f"  Everyone on your Wi-Fi: http://{ip}:{port}\n")
    print("  Open it, tap 'Create lobby', create a table, and have the others join it.")
    con = trainer.connect(); saved = con.execute("SELECT COUNT(*) FROM hands").fetchone()[0]; con.close()
    print(f"  Games are saved in data/chase-the-pig.db to train the AI ({saved} hands so far).")
    if saved:
        retrain()
    print("  Press Ctrl+C to stop.\n")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("\n  Stopped.")
