# Set up your panel

**Copy this into a coding assistant in Terminal on the Mac that will run the panel. It does the rest.**

```
Set up my pixelbricks LED panel. It is on my Wi-Fi and shows "No server". On this Mac: clone
https://github.com/astreet/pixelbricks into ~/pixelbricks, read its AGENTS.md, and install it. I'm new to this, so
tell me whenever I need to click or type something. Then help me pair the panel and choose my location.
```

No coding assistant yet? Install one first, for example [Claude Code](https://claude.com/claude-code),
[Codex](https://github.com/openai/codex) or [Gemini CLI](https://github.com/google-gemini/gemini-cli), following the steps
on its page. Then open Terminal (⌘ Space, type `Terminal`, press Return), start it, and paste the text above.

---

Everything below is only needed if something goes wrong, or you'd rather do it by hand.

## Set up the Mac by hand

1. Open **Terminal** (press ⌘ Space, type `Terminal`, press Return).
2. Paste this line and press Return:
   ```sh
   git clone https://github.com/astreet/pixelbricks ~/pixelbricks && ~/pixelbricks/install.sh
   ```
3. If a window offers to install the **command line developer tools**, click **Install**, wait for it to finish (up to
   10 minutes), then paste the line again.
4. If macOS asks whether Python may accept incoming network connections, click **Allow**.
5. When Terminal says **Done**, the **Setup** page opens in your browser.

## Pair and choose your location

The panel finds the server within a minute and shows **Pair this panel** with a 6-digit code: type it on the Setup page.
Then enter your address under **Location** and save: the panel shows the weather around you. Scan the code under **Your
phone** to get the app on your phone.

## If the panel isn't on your Wi-Fi yet

It shows **Join Wi-Fi** and a QR code. Scan it with your phone, then pick your home Wi-Fi on the page that opens and type
its password. Only 2.4 GHz Wi-Fi without a sign-in page works.

More: [docs/SETUP.md](../docs/SETUP.md) has every step and how to start again, and
[docs/WRITING_APPS.md](../docs/WRITING_APPS.md) shows how to make the panel your own.
