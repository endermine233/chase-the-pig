# Chase the Pig

A four-player trick-taking card game in the browser, based on the traditional Chinese game Gong Zhu (拱猪), played with house rules. Play against AI opponents or with friends online.

**Play:** https://endermine233.github.io/chase-the-pig/

A web game developed with AI assistance.

**Languages:** English and 中文 (Simplified Chinese). Switch with the language button on the main page or in the game's header; the choice is remembered, and Chinese is picked automatically on Chinese-language devices.

## How to play

Avoid the hearts and the Q♠ (the pig), win the J♦ (the goat), and watch out for the 10♣ (the doubler).

| Card | Value |
|---|---|
| Q♠ (pig) | −100 |
| A♥ / K♥ / Q♥ / J♥ | −50 / −40 / −30 / −20 |
| 5♥–10♥ | −10 each |
| 2♥–4♥ | 0 |
| J♦ (goat) | +100 |
| 10♣ (doubler) | doubles your hand score; if it's the only scoring card you take (no hearts, Q♠ or J♦), it's +50 instead (+100 if revealed) |

- You must follow the suit that was led if you can. The highest card of that suit wins the trick.
- The first hand is led by whoever holds the 3♠; after that, whoever took the Q♠ leads.
- **Revealing:** before each hand, the A♥, J♦, Q♠ or 10♣ may be revealed to double its value (the 10♣ becomes ×4, and a revealed A♥ doubles every heart). If three of the four are revealed, the fourth must be revealed too. A revealed Q♠, J♦ or 10♣ can't be played in the first round of its own suit (not led to start it, not played to follow it). When another suit is led and you can't follow, it may be thrown away, even before its own suit has been played.
- Take all 13 hearts and they count +200 instead of −200.
- Take all hearts plus Q♠, J♦ and 10♣ in one hand to win on the spot.
- A player who reaches −1000 loses, and everyone else wins.

The full rules are in the game under the **?** button.

## Ways to play

| Version | How | Folder |
|---|---|---|
| Online | Open the link above. Tap **Create lobby** to host a table, share the 4-character code, and friends enter it to join. Empty seats can be filled with AI players. | repository root |
| Local network | Run `python3 server.py` on one computer; everyone on the same Wi-Fi opens the address it prints. No internet needed. The server also saves the hands played on it (no names, players can opt out) and trains the AI on them. | [`lan/`](lan/) |
| Strategy engine | The Python simulator and Monte Carlo advisor the AI players are based on. | [`python/`](python/) |

## How the online multiplayer works

GitHub Pages only serves static files, so the players' browsers connect directly to each other with [PeerJS](https://peerjs.com/) (WebRTC). PeerJS's free public server only introduces the browsers; game messages go between players. The table creator's browser runs the game and the AI players; if the host leaves, another player can take over.

Some strict networks (certain mobile carriers, corporate or school networks) block direct browser connections. If a friend can't join, try another network such as home Wi-Fi.

Every player's browser receives the whole game state, so someone inspecting the page could see other hands. Fine among friends; don't play for stakes.

## AI players

Before each card, an AI deals the unseen cards to the other players in many possible ways that fit what it has seen, plays each deal to the end, and picks the card with the best average result (Monte Carlo search). Levels: Easy (rule-based), Normal (50 simulated deals), Hard (150).

## Credits

- Rules based on Gong Zhu, with this table's house rules.
- Built with Claude, made by Anthropic.
- [PeerJS](https://github.com/peers/peerjs) (MIT License, see `PEERJS-LICENSE`).
- Typeface: Rubik, from Google Fonts (SIL Open Font License).
