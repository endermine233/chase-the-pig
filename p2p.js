/* Internet connection layer for Chase the Pig on a static host (GitHub Pages).
   Gives the game the same "room" interface it uses on claude.ai, using PeerJS
   (WebRTC, browser to browser). The first browser at a table becomes its hub
   and relays messages; if it leaves, another player's browser takes over the
   hub automatically. PeerJS's free public server only introduces the browsers
   to each other; game messages go directly between players. */
(() => {
  window.__P2P = true;
  const qs = new URLSearchParams(location.search);
  const OPTS = qs.get("peerhost")               // optional self-hosted PeerJS server, for testing
    ? {host: qs.get("peerhost"), port: +(qs.get("peerport") || 9000), path: qs.get("peerpath") || "/", secure: qs.get("peersecure") === "1"}
    : {};
  OPTS.debug = 0;
  const PREFIX = "chase-the-pig-v1-";
  const me = "p" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
  const freeze = o => Object.freeze(o);
  const wrap = (peer, presence) => freeze({peer, by: null, isMe: peer === me, sameTab: peer === me,
    kind: "viewer", guest: false, presence: freeze(presence || {}), updatedAt: Date.now()});
  const safe = f => (...a) => { try { f(...a); } catch (e) { console.error(e); } };

  function makeRoom(name) {
    const handlers = {}, peerH = [], connH = [];
    let peers = freeze([wrap(me, {})]), pres = {}, connected = false, left = false;
    let hubPeer = null, members = null;        // when this browser is the hub: label -> {conn, presence}
    let clientPeer = null, hubConn = null;     // when it is a client of another browser's hub

    const setConnected = v => { if (connected !== v) { connected = v; connH.forEach(f => safe(f)(v)); } };
    const deliverPeers = (list, joined, gone) => {
      peers = freeze(list.map(p => wrap(p.peer, p.presence)));
      const ch = {peers, joined: peers.filter(p => joined.includes(p.peer)), left: gone.map(peer => ({peer})), updated: []};
      peerH.slice().forEach(f => safe(f)(ch));
    };
    const deliverEmit = m => {
      const msg = {topic: m.topic, data: m.data, peer: m.peer, by: null, isMe: m.peer === me, sameTab: m.peer === me, kind: "viewer", guest: false};
      (handlers[m.topic] || []).slice().forEach(f => safe(f)(msg));
    };

    /* ---- hub side ---- */
    const hubList = () => [...members].map(([peer, m]) => ({peer, presence: m.presence}));
    const hubBroadcast = msg => {
      for (const [label, m] of members) {
        if (label === me) { if (msg.type === "peers") deliverPeers(msg.peers, msg.joined, msg.left); else deliverEmit(msg); }
        else if (m.conn && m.conn.open) { try { m.conn.send(msg); } catch (e) {} }
      }
    };
    const hubPeersChanged = (joined = [], gone = []) => hubBroadcast({type: "peers", peers: hubList(), joined, left: gone});
    function hubHandle(label, m) {
      if (!m || typeof m !== "object") return;
      if (m.k === "presence" && m.presence && typeof m.presence === "object") {
        const mm = members.get(label); if (mm) { mm.presence = m.presence; hubPeersChanged(); }
      }
      if (m.k === "emit" && typeof m.topic === "string") hubBroadcast({type: "emit", topic: m.topic, data: m.data, peer: label});
    }
    function becomeHub(peerObj) {
      hubPeer = peerObj; members = new Map([[me, {conn: null, presence: pres}]]);
      peerObj.on("connection", conn => {
        let label = null;
        conn.on("data", d => {
          if (!label) {                                    // first message names the browser
            if (!d || d.k !== "hello" || typeof d.label !== "string") return conn.close();
            label = d.label.slice(0, 40);
            members.set(label, {conn, presence: d.presence || {}});
            hubPeersChanged([label], []);
            return;
          }
          hubHandle(label, d);
        });
        const bye = () => { if (label && members.get(label)?.conn === conn) { members.delete(label); hubPeersChanged([], [label]); } };
        conn.on("close", bye); conn.on("error", bye);
      });
      peerObj.on("disconnected", () => { try { peerObj.reconnect(); } catch (e) {} });  // keep the table code claimed
      setConnected(true);
      hubPeersChanged([me], []);
    }

    /* ---- client side ---- */
    function becomeClient(peerObj, conn) {
      clientPeer = peerObj; hubConn = conn;
      conn.on("data", m => {
        if (!m || typeof m !== "object") return;
        if (m.type === "peers" && Array.isArray(m.peers)) deliverPeers(m.peers, m.joined || [], m.left || []);
        if (m.type === "emit") deliverEmit(m);
      });
      const lost = () => {
        if (hubConn !== conn || left) return;
        hubConn = null; setConnected(false);
        const others = peers.filter(p => p.peer !== me).map(p => p.peer);
        deliverPeers([{peer: me, presence: pres}], [], others);   // everyone else is unreachable for now
        try { peerObj.destroy(); } catch (e) {}
        clientPeer = null;
        setTimeout(() => connect(8), 400 + Math.random() * 1200);  // someone becomes the new hub; the rest follow
      };
      conn.on("close", lost); conn.on("error", lost);
      conn.send({k: "hello", label: me, presence: pres});
      setConnected(true);
    }

    /* claim the table code as hub; if someone already holds it, connect to them */
    function connect(tries) {
      return new Promise((resolve, reject) => {
        if (left) return reject({code: "invalid_argument", message: "left"});
        const hub = new Peer(PREFIX + name, OPTS);
        let settled = false;
        const done = (ok, v) => { if (!settled) { settled = true; (ok ? resolve : reject)(v); } };
        hub.on("open", () => { becomeHub(hub); done(true); });
        hub.on("error", err => {
          if (settled) return;
          try { hub.destroy(); } catch (e) {}
          if (err && err.type === "unavailable-id") {           // the table exists: join it
            const cli = new Peer(undefined, OPTS);
            const t = setTimeout(() => fail("timeout"), 12000);
            const fail = why => {
              clearTimeout(t); try { cli.destroy(); } catch (e) {}
              if (tries > 0) setTimeout(() => connect(tries - 1).then(() => done(true), e => done(false, e)), 700);
              else done(false, {code: "upstream_error", message: String(why)});
            };
            cli.on("open", () => {
              const conn = cli.connect(PREFIX + name, {reliable: true});
              conn.on("open", () => { clearTimeout(t); becomeClient(cli, conn); done(true); });
              conn.on("error", () => fail("conn"));
            });
            cli.on("error", e => fail(e && e.type));
          } else if (tries > 0) {
            setTimeout(() => connect(tries - 1).then(() => done(true), e => done(false, e)), 900);
          } else done(false, {code: "upstream_error", message: err ? err.type : "error"});
        });
      });
    }

    const room = {
      name,
      async emit(topic, data) {
        const body = JSON.stringify(data ?? null);
        if (new Blob([body]).size > 4096) throw {code: "invalid_argument", message: "message over 4 KiB"};
        if (!connected) return;
        if (members) hubHandle(me, {k: "emit", topic, data: JSON.parse(body)});
        else if (hubConn && hubConn.open) hubConn.send({k: "emit", topic, data: JSON.parse(body)});
      },
      on(topic, fn) { (handlers[topic] ||= []).push(fn); return () => { handlers[topic] = handlers[topic].filter(x => x !== fn); }; },
      async presence(patch) {
        for (const k in patch) { if (patch[k] === null) delete pres[k]; else pres[k] = patch[k]; }
        if (members) { members.get(me).presence = pres; hubPeersChanged(); }
        else if (hubConn && hubConn.open) hubConn.send({k: "presence", presence: pres});
      },
      peers: () => peers,
      onPeers(fn) {
        peerH.push(fn);
        setTimeout(() => safe(fn)({peers, joined: peers, left: [], updated: []}), 0);
        return () => { const i = peerH.indexOf(fn); if (i >= 0) peerH.splice(i, 1); };
      },
      connected: () => connected,
      onConnection(fn) { connH.push(fn); setTimeout(() => safe(fn)(connected), 0); return () => {}; },
      async leave() {
        left = true; setConnected(false);
        try { hubConn && hubConn.close(); } catch (e) {}
        try { clientPeer && clientPeer.destroy(); } catch (e) {}
        try { hubPeer && hubPeer.destroy(); } catch (e) {}
        rooms.delete(name);
      },
      _connect: connect,
      _isHub: () => !!members && members.size === 1
    };
    return room;
  }

  /* the lobby: just you (a static site has no list of open tables; friends join by code) */
  const rooms = new Map();
  let lobbyPres = {};
  const lobby = {
    name: "lobby",
    emit: async () => {}, on: () => () => {},
    async presence(patch) { for (const k in patch) { if (patch[k] === null) delete lobbyPres[k]; else lobbyPres[k] = patch[k]; } },
    peers: () => freeze([wrap(me, lobbyPres)]),
    onPeers(fn) { setTimeout(() => safe(fn)({peers: lobby.peers(), joined: lobby.peers(), left: [], updated: []}), 0); return () => {}; },
    connected: () => true,
    onConnection(fn) { setTimeout(() => fn(true), 0); return () => {}; },
    async join(name) {
      if (!/^[a-z0-9][a-z0-9_.-]{0,47}$/.test(name)) throw {code: "invalid_argument", message: "bad room name"};
      if (rooms.has(name)) return rooms.get(name);
      const r = makeRoom(name);
      rooms.set(name, r);
      try { await r._connect(2); } catch (e) { rooms.delete(name); throw e; }
      return r;
    }
  };

  window.claude = {use: async n => (n === "room" && typeof Peer === "function") ? lobby : null};
})();
