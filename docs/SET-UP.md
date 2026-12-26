# Set Macro Terminal up on a Windows computer

For a new computer, or after the old one broke. You need no experience: follow the steps in order. It takes about an hour, and most of that is waiting for downloads.

## What you need before you start

| You need | Where it is |
| --- | --- |
| A Windows 11 computer with 8 GB of memory (16 GB is better) and 25 GB of free space | |
| The right to install programs (the password of an administrator) | |
| Your newest backup, such as `macro-terminal-full-2026-12-26_2211.zip` | Your Google Drive. Without one, the app starts empty and loads prices again |
| Your free API keys | Your password manager, or the websites in step 7 |
| Your IC Markets account number, its password (best the *investor* password, which cannot trade), and the name of its server | The e-mail of IC Markets |
| Your Google password, and your phone if Google asks for a code | |

**Do this today, while your computer still works:** keep the API keys and the IC Markets login in a password manager. They are never in a backup, on purpose.

## 1. Install three programs

1. Press the Windows key, type `powershell`, press Enter. A blue or black window opens.
2. Copy each line, paste it with a right click, and press Enter. Say Yes when Windows asks. Wait until one is finished before the next.

```powershell
wsl --install --no-distribution
```

```powershell
winget install --exact --id Docker.DockerDesktop
```

```powershell
winget install --exact --id astral-sh.uv
```

```powershell
winget install --exact --id Git.Git
```

3. **Restart the computer.**

What they are: Docker runs the app and its database in a box of their own (WSL is the part of Windows that it needs). uv runs the small program that connects the app to MetaTrader 5. Git gets the app, and later its updates.

## 2. Start Docker once

1. Open **Docker Desktop** from the Start menu, and accept its terms. You can skip the sign-in.
2. Wait until it says **Engine running** at the bottom left.
3. In its Settings (the gear), under General, switch on **Start Docker Desktop when you sign in to your computer**.

If it speaks of *virtualization*, that is switched off in the computer itself. Search the web for "enable virtualization" with the name of your computer, or ask somebody to help with this one step.

## 3. Install MetaTrader 5 of IC Markets

1. Download it from [IC Markets](https://www.icmarkets.com/global/en/forex-trading-platform-metatrader/metatrader-5), and install it without changing the folder.
2. Open it, choose File > Login to Trade Account, and enter your account number, password and server. Tick **Save password**.
3. Prices have to move in the window on the left. (At the weekend they stand still.)

The app only reads prices. It has no function that can place an order.

## 4. Get the app

In PowerShell, as in step 1:

```powershell
git clone https://github.com/ahsankhan609/trading-terminal "$HOME\Macro Terminal"
```

There is now a folder **Macro Terminal** in your user folder. Keep it where it is.

## 5. Start it

1. Open the folder **Macro Terminal**, and double-click **Start Macro Terminal**. Windows may ask whether you trust it the first time.
2. A window with text opens. The first time it downloads and builds everything, which takes 5 to 15 minutes.
3. When it is ready, the app opens in your browser by itself: **http://localhost:8420**

Keep the text window open, and minimise it. It connects the app to MetaTrader 5. Nothing breaks when you close it: prices only stop until you start it again.

## 6. Bring your data back

1. Download your newest backup from Google Drive. Do not unpack it.
2. In the app, press **Open now** if it still shows the start screen. Open **Settings > System and backup**.
3. Under **Bring back a backup**, press **Choose the file…** and choose your backup.
4. After about 3 minutes the app shows what is in it. Compare the numbers, and press **Use this data now**.
5. The app starts again with your prices, news, drawings, charts and settings. Then it loads what is missing since the backup.
6. When everything looks right, press **Delete** beside "Your data from before".

## 7. Enter your keys

Open **Settings > Connections and keys**. Paste each key, press **Save key**, then **Test connection**.

| Key | For | Get it (free) |
| --- | --- | --- |
| Google AI Studio | Sentiment, comments and reports. The most important one | https://aistudio.google.com/apikey |
| FRED | American economic data | https://fredaccount.stlouisfed.org/apikeys |
| Finnhub | News | https://finnhub.io/dashboard |
| Marketaux | News | https://www.marketaux.com/account/dashboard |
| OpenCode Zen | Sentiment when Google is busy | https://opencode.ai/auth |
| Unsplash | Photos on the start screen | https://unsplash.com/oauth/applications |

The IC Markets login is needed there only if MetaTrader 5 does not log in by itself.

## 8. Add the economic calendar to MetaTrader 5

MetaTrader keeps its calendar to itself, so a small service writes it into files. It has no trading function.

1. In MetaTrader 5, press **F4**. MetaEditor opens.
2. In MetaEditor, choose File > Open Data Folder, and open `MQL5`, then `Services`.
3. Copy the file `MacroTerminalCalendar.mq5` into it. It is in your folder Macro Terminal, under `backend\macro_terminal\mql5`.
4. In MetaEditor, open that file (left side, Services; press F5 there if you do not see it), and press **F7**. At the bottom it has to say `0 errors`.
5. Back in MetaTrader 5, in the Navigator on the left, right-click **Services > Add Service**, and choose **MacroTerminalCalendar**. Leave "Allow Algo Trading" **off**. Then right-click it and choose **Start**.

## 9. Start it together with Windows (optional)

1. In the folder Macro Terminal, right-click **Start Macro Terminal** and choose **Create shortcut** (on Windows 11 under "Show more options").
2. Press **Windows + R**, type `shell:startup`, press Enter. A folder opens. Drag the shortcut into it.
3. Right-click the shortcut there, choose Properties, set **Run** to **Minimized**, and press OK.

To stop that, delete the shortcut from that folder.

For an icon on the desktop: open http://localhost:8420 in Edge, then … > More tools > Apps > **Install this site as an app**. In Chrome it is ⋮ > Cast, save and share > Install page as app.

## Every day

- Open http://localhost:8420, or your icon.
- Once a week: Settings > System and backup > **Download a new backup**, and put the file on Google Drive. When it is there, you can delete the older one.

## When something does not work

| What you see | What to do |
| --- | --- |
| The page does not open | Is Docker Desktop running? Then double-click **Start Macro Terminal** |
| "The small window of Macro Terminal is not open on Windows" | Double-click **Start Macro Terminal** |
| "uv is not installed yet", although you did step 1 | Restart the computer, so that Windows finds it |
| "Docker Desktop is not installed yet", although it is | The same |
| No prices on a weekday | Open MetaTrader 5. Is it logged in? |
| The antivirus complains | Do not switch it off. Look at what it says and keep a picture of it. The start file is plain text: open it with a right click > Edit |
| "The database rejected the password" | The file `.env` in the folder was deleted or changed. Put the old one back |

Never use "Reset to factory defaults" or "Clean / Purge data" in Docker Desktop: they delete your data.
