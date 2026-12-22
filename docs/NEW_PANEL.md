# Setting up your panel

You need the panel and its power supply, a Mac that stays switched on, and your phone. It takes about 20 minutes.

## 1. Put the panel on your Wi-Fi

1. Plug the panel in. It shows **Join Wi-Fi** and a QR code.
2. Scan the code with your phone's camera to join the panel's own network (or join the **Pixelbricks-…** network it
   names in your phone's Wi-Fi settings).
3. A page opens on your phone. Pick your home Wi-Fi, type its password and tap **Join**.
4. The panel shows **No server**. If you scanned that screen's code to get here, this part is done.

The panel works with 2.4 GHz Wi-Fi only, and not with networks that have a sign-in page (hotels).
[More help with Wi-Fi](SETUP.md#3-wi-fi).

## 2. Set up the Mac with a coding assistant

The Mac must be on the same Wi-Fi as the panel. A coding assistant is an AI that works in your Mac's Terminal: it
installs the panel's app, deals with whatever comes up, and tells you what to click. Any that can run commands on your
Mac will do, for example [Claude Code](https://claude.com/claude-code), [Codex](https://github.com/openai/codex) or
[Gemini CLI](https://github.com/google-gemini/gemini-cli). Most need an account, some a paid one. Without one, use
[the other way](#2-another-way-set-up-the-mac-yourself) below.

1. Install one, following the steps on its page.
2. Open **Terminal** (press ⌘ Space, type `Terminal`, press Return), start the assistant as its page says, and sign in.
3. Paste this and press Return:

   ```
   I have a pixelbricks LED panel (https://github.com/astreet/pixelbricks) on my Wi-Fi, showing "No server".
   Set it up on this Mac: clone the repo into ~/pixelbricks, read its AGENTS.md, and install it. I'm new to this,
   so tell me whenever I need to click or type something, and help me pair the panel and choose my location.
   ```

4. Follow what it says. It asks before running commands: read them and allow them.

## 2 (another way). Set up the Mac yourself

1. Open **Terminal** (press ⌘ Space, type `Terminal`, press Return).
2. Copy this line, paste it into Terminal (⌘ V) and press Return:
   ```sh
   git clone https://github.com/astreet/pixelbricks ~/pixelbricks && ~/pixelbricks/install.sh
   ```
3. If a window offers to install the **command line developer tools**, click **Install** and wait for it to finish
   (up to 10 minutes). Then paste the line into Terminal again and press Return.
4. If macOS asks whether Python may accept incoming network connections, click **Allow**.
5. When Terminal says **Done**, the **Setup** page opens in your browser. Leave it open.

The app keeps running in the background, also after a restart. You can close Terminal.

## 3. Pair the panel with the server

Within a minute the panel finds the server and shows **Pair this panel** with a 6-digit code. Type the code on the Setup
page. The panel shows **Paired**.

## 4. Choose what it shows

On the Setup page, type your town under **Location** and save: the panel shows the weather around you. Scan the code
under **Your phone** to put the app on your phone, where you can pick another app (the planes overhead, a flight, …).

Something not working? [SETUP.md](SETUP.md) has every step in detail, and how to start again. Or ask your assistant.

## Next

Make the panel your own: [WRITING_APPS.md](WRITING_APPS.md) shows your first app in five minutes (or ask your assistant
to write one with you).
