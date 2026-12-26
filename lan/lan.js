/* LAN connection layer for Chase the Pig.
   Gives the game the same "room" interface it uses on claude.ai, but talks to
   server.py on your local network: Server-Sent Events to receive, POST to send. */
(() => {
  window.__LAN = true;
  const me = "p" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
  const rooms = new Map();
  let connected = false, gotLobby;
  const lobbyReady = new Promise(r => (gotLobby = r));
  const connH = [];

  const send = m => fetch("/msg", {
    method: "POST", headers: {"Content-Type": "application/json"},
    body: JSON.stringify({...m, peer: me})
  }).then(r => { if (!r.ok) throw {code: "upstream_error", message: "server said " + r.status}; })
    .catch(e => { throw e && e.code ? e : {code: "upstream_error", message: String(e)}; });

  function makeRoom(name) {
    const handlers = {}, peerH = [];
    let peers = Object.freeze([]), pres = {};
    const wrap = p => Object.freeze({peer: p.peer, by: null, isMe: p.peer === me, sameTab: p.peer === me,
      kind: "viewer", guest: false, presence: Object.freeze(p.presence || {}), updatedAt: Date.now()});
    const room = {
      name,
      _pres: () => pres,
      _peers(list, joined, left) {
        peers = Object.freeze(list.map(wrap));
        const ch = {peers, joined: peers.filter(p => joined.includes(p.peer)), left: left.map(peer => ({peer})), updated: []};
        peerH.slice().forEach(f => { try { f(ch); } catch (e) { console.error(e); } });
      },
      _emit(m) {
        const msg = {topic: m.topic, data: m.data, peer: m.peer, by: null, isMe: m.peer === me, sameTab: m.peer === me, kind: "viewer", guest: false};
        (handlers[m.topic] || []).slice().forEach(f => { try { f(msg); } catch (e) { console.error(e); } });
      },
      async emit(topic, data) {
        const body = JSON.stringify(data ?? null);
        if (new Blob([body]).size > 4096) throw {code: "invalid_argument", message: "message over 4 KiB"};
        if (!connected) return;
        await send({k: "emit", room: name, topic, data});
      },
      on(topic, fn) { (handlers[topic] ||= []).push(fn); return () => { handlers[topic] = handlers[topic].filter(x => x !== fn); }; },
      async presence(patch) {
        for (const k in patch) { if (patch[k] === null) delete pres[k]; else pres[k] = patch[k]; }
        if (connected) await send({k: "presence", room: name, presence: pres});
      },
      peers: () => peers,
      onPeers(fn) {
        peerH.push(fn);
        setTimeout(() => fn({peers, joined: peers, left: [], updated: []}), 0);
        return () => { const i = peerH.indexOf(fn); if (i >= 0) peerH.splice(i, 1); };
      },
      connected: () => connected,
      onConnection(fn) { connH.push(fn); setTimeout(() => fn(connected), 0); return () => {}; },
      async leave() { rooms.delete(name); if (connected) await send({k: "leave", room: name}).catch(() => {}); }
    };
    return room;
  }

  const lobby = makeRoom("lobby");
  rooms.set("lobby", lobby);
  lobby.join = async name => {
    if (!/^[a-z0-9][a-z0-9_.-]{0,47}$/.test(name)) throw {code: "invalid_argument", message: "bad room name"};
    if (rooms.has(name)) return rooms.get(name);
    const r = makeRoom(name);
    rooms.set(name, r);
    await send({k: "join", room: name, presence: {}});
    return r;
  };

  function open() {
    const es = new EventSource("/events?peer=" + encodeURIComponent(me));
    es.onopen = () => {
      connected = true;
      connH.forEach(f => f(true));
      for (const [name, r] of rooms) send({k: "join", room: name, presence: r._pres()}).catch(() => {});
    };
    es.onmessage = e => {
      let m; try { m = JSON.parse(e.data); } catch (_) { return; }
      const r = rooms.get(m.room);
      if (!r) return;
      if (m.type === "peers") { r._peers(m.peers, m.joined || [], m.left || []); if (m.room === "lobby") gotLobby(); }
      if (m.type === "emit") r._emit(m);
    };
    es.onerror = () => { if (connected) { connected = false; connH.forEach(f => f(false)); } };  // EventSource retries by itself
  }
  open();

  window.claude = {
    use: async n => {
      if (n !== "room") return null;
      await Promise.race([lobbyReady, new Promise(r => setTimeout(r, 4000))]);
      return connected ? lobby : null;
    }
  };
})();
