import logging
import os

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

# Load local development secrets from .env. The file is excluded by .gitignore.
load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("announcement_bot")


def get_token() -> str:
    token = os.getenv("DISCORD_TOKEN", "").strip()
    if not token:
        raise RuntimeError(
            "DISCORD_TOKEN is not set. Add it to an ignored .env file or your host's secret environment variables."
        )
    return token


class AnnouncementBot(commands.Bot):
    def __init__(self) -> None:
        # Slash commands do not need message-content or member intents.
        intents = discord.Intents.default()
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)

    async def setup_hook(self) -> None:
        # Register slash commands globally during startup.
        synced = await self.tree.sync()
        logger.info("Synced %d application command(s)", len(synced))

    async def on_ready(self) -> None:
        logger.info("Logged in as %s (ID: %s)", self.user, self.user.id if self.user else "unknown")


bot = AnnouncementBot()


@bot.tree.command(name="announce", description="Post an announcement in a server channel")
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.describe(
    channel="The channel in this server where the announcement will be posted",
    message="Announcement text (up to 1,900 characters)",
)
async def announce(
    interaction: discord.Interaction,
    channel: discord.TextChannel,
    message: app_commands.Range[str, 1, 1900],
) -> None:
    # Defense in depth: never allow posting to a channel from another server.
    if interaction.guild_id is None or channel.guild.id != interaction.guild_id:
        await interaction.response.send_message(
            "Please choose a text channel in this server.", ephemeral=True
        )
        return

    bot_member = interaction.guild.me if interaction.guild else None
    if bot_member is None:
        await interaction.response.send_message(
            "I couldn't verify my permissions in this server.", ephemeral=True
        )
        return

    permissions = channel.permissions_for(bot_member)
    if not permissions.view_channel or not permissions.send_messages:
        await interaction.response.send_message(
            "I need View Channel and Send Messages permission in that channel.",
            ephemeral=True,
        )
        return

    await interaction.response.defer(ephemeral=True)
    try:
        # Prevent user-supplied text from pinging everyone, roles, or users.
        await channel.send(
            message,
            allowed_mentions=discord.AllowedMentions.none(),
        )
    except discord.Forbidden:
        await interaction.followup.send(
            "Discord denied permission to post in that channel.", ephemeral=True
        )
    except discord.HTTPException:
        logger.exception("Discord API failed while posting an announcement")
        await interaction.followup.send(
            "Discord couldn't deliver the announcement. Please try again later.",
            ephemeral=True,
        )
    else:
        await interaction.followup.send("Announcement posted.", ephemeral=True)


@announce.error
async def announce_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
) -> None:
    if isinstance(error, app_commands.MissingPermissions):
        message = "You need the Manage Server permission to post announcements."
    elif isinstance(error, app_commands.NoPrivateMessage):
        message = "This command can only be used in a server."
    else:
        logger.error("Announcement command failed", exc_info=error)
        message = "The command failed unexpectedly. Please try again later."

    if interaction.response.is_done():
        await interaction.followup.send(message, ephemeral=True)
    else:
        await interaction.response.send_message(message, ephemeral=True)


if __name__ == "__main__":
    bot.run(get_token())
