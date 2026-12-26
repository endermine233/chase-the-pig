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

## Good to know

- Keep the terminal window open while you play. Ctrl+C stops the server.
- If the table's host closes their browser, the others get a **take over** button and the game continues.
- Every player's browser receives the whole game, so someone who inspects the page could see other hands. Fine among friends; don't play for stakes.
