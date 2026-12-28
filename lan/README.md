# Chase the Pig on your local network

Play with up to 4 people on the same Wi-Fi. No internet or accounts needed.

## Start it (on one computer)

1. Install Python 3 if you don't have it (python.org). Nothing else is needed.
2. Open a terminal in this folder and run:
   - Mac / Linux: `python3 server.py`
   - Windows: `py server.py`
3. It prints two addresses, for example:

   ```
   On this computer:       http://localhost:8080
   Everyone on your Wi-Fi: http://192.168.1.20:8080
   ```

## Play

1. Everyone opens the **Wi-Fi address** in a browser (phone, tablet or laptop).
2. One person taps **Create lobby** on the front page, types their name and taps **Create a table**.
3. The others tap **Create lobby** too, type their names and tap **Join** next to that table.
4. Empty seats are played by the computer. The person who created the table runs the computer players, so their **Opponents** level and A♥ setting apply.

You can also play solo against the computer without creating a table.

## If others can't connect

- Make sure everyone is on the **same Wi-Fi** network as the computer running the server.
- The first time, your computer may ask whether to allow Python through the firewall. Choose **Allow** (private networks).
- Some guest or public Wi-Fi networks block devices from reaching each other. Use a home network or a phone hotspot instead.
- Port 8080 already in use? Run `python3 server.py 9000` and use port 9000 in the address.

## Game data and AI training

The server keeps its own database of the hands played on it, in `data/chase-the-pig.db` on the computer running the server. Nothing is sent anywhere else, and player names aren't saved. Both solo games and table games are saved.

- **Opting out:** each player can untick **Save my games on this server to train the AI** on the main page or in the lobby. If anyone at a table has it off, that table's hands aren't saved.
- **Training:** every 3 saved hands, the server retrains the AI on all saved games and prints a short report. You can also run `python3 train.py` yourself to see the report.
  - **How people play:** how real players choose cards in each kind of situation, so the computer players can predict people better.
  - **How the computer players play:** the computer players' own Normal and Hard choices, so their simulations match how they really play.
- **Safety check:** every 5th hand is kept back for testing. A model is only switched on when it predicts those held-out moves at least 5 points better than the built-in rules, so a small or unusual set of games can't make the AI worse.
- **Deleting the data:** stop the server and delete the `data` folder.

## Good to know

- Keep the terminal window open while you play. Ctrl+C stops the server.
- If the table's host closes their browser, the others get a **take over** button and the game continues.
- Every player's browser receives the whole game, so someone who inspects the page could see other hands. Fine among friends; don't play for stakes.
