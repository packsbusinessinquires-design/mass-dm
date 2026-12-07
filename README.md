# Discord Announcement Bot

A small Discord slash-command bot that posts announcements to a channel you choose. It does not send unsolicited direct messages or message server members individually.

## Requirements

- Python 3.10 or newer
- A Discord application and bot created in the [Discord Developer Portal](https://discord.com/developers/applications)

## Setup

1. In the Discord Developer Portal, create an application and add a bot. Copy its bot token. **Treat the token like a password; never post it or commit it to Git.** If it has been exposed, reset it in the Developer Portal before using the replacement.
2. Invite the bot to your server using the `bot` and `applications.commands` OAuth scopes. Give it only the permissions it needs: View Channels and Send Messages in the announcement channel.
3. Install dependencies:

   ```bash
   python -m venv .venv
   # Activate the virtual environment for your platform, then:
   python -m pip install -r requirements.txt
   ```

4. Copy `.env.example` to `.env` in the project directory. Put your **newly generated** token in `.env`, replacing the placeholder:

   ```dotenv
   DISCORD_TOKEN=your_new_token_here
   ```

   `.env` is listed in `.gitignore`, so Git will not track it. Do not paste the token into chat, source code, screenshots, or commits. If deploying to a hosting service, use its secret/environment-variable settings instead of uploading `.env`.
5. Start the bot from the project directory:

   ```bash
   python bot.py
   ```

6. In the server, use `/announce`, choose a text channel, and enter the announcement. The command is restricted to people with Manage Server permission; user/role/everyone mentions in the text are suppressed.

## Security notes

- This bot loads `DISCORD_TOKEN` from a local `.env` file using `python-dotenv`, or from the process environment.
- The bot uses default intents and does not request privileged message-content or member intents.
- There are no mass-DM commands or persistent bot-admin list.
- Keep the token out of source control and logs. Use a secret manager or environment variable when hosting the bot.
- Review channel permissions and limit who has Manage Server access in your Discord server.
