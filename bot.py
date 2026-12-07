import asyncio
import logging
import os

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

# =========================================================
# CONFIGURATION
# =========================================================

load_dotenv()

TOKEN = os.getenv("DISCORD_TOKEN", "").strip()

AUTHORIZED_GUILDS = {
    int(guild_id.strip())
    for guild_id in os.getenv("GUILD_IDS", "").split(",")
    if guild_id.strip()
}

AUTHORIZED_USERS = {
    1445955834210418698,
}

MAX_RECIPIENTS = 9999999
DM_DELAY = 0
COOLDOWN = 0

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN is missing.")

if not AUTHORIZED_GUILDS:
    raise RuntimeError("GUILD_IDS is missing.")

# =========================================================
# LOGGING
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger("discord_bot")

# =========================================================
# BOT CONFIGURATION
# =========================================================

intents = discord.Intents.default()
intents.members = True
intents.voice_states = True

broadcast_lock = asyncio.Lock()


class DiscordBot(commands.Bot):

    def __init__(self):
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def setup_hook(self):

        for guild_id in AUTHORIZED_GUILDS:

            guild = discord.Object(id=guild_id)

            self.tree.clear_commands(guild=guild)
            self.tree.copy_global_to(guild=guild)

            try:
                synced = await self.tree.sync(guild=guild)

                logger.info(
                    "Synced %d commands to server %s",
                    len(synced),
                    guild_id,
                )

            except discord.HTTPException:
                logger.exception(
                    "Failed to sync server %s",
                    guild_id,
                )

        self.tree.clear_commands(guild=None)
        await self.tree.sync()

        logger.info("Removed old global commands.")

    async def on_ready(self):

        logger.info("Logged in as %s", self.user)

        for guild in self.guilds:
            logger.info(
                "Connected to %s (%s)",
                guild.name,
                guild.id,
            )


bot = DiscordBot()

# =========================================================
# AUTHORIZATION
# =========================================================


def authorized(interaction: discord.Interaction):

    if interaction.guild is None:
        return False

    if interaction.guild_id not in AUTHORIZED_GUILDS:
        return False

    return (
        interaction.user.id == interaction.guild.owner_id
        or (
            interaction.user.id in AUTHORIZED_USERS
            and interaction.permissions.manage_guild
        )
    )


def voice_authorized(interaction: discord.Interaction):

    if interaction.guild is None:
        return False

    if interaction.guild_id not in AUTHORIZED_GUILDS:
        return False

    return (
        interaction.user.id == interaction.guild.owner_id
        or interaction.user.id in AUTHORIZED_USERS
    )


# =========================================================
# MASS DM COMMAND
# =========================================================


@bot.tree.command(
    name="massdm",
    description="Send a private message to the friend group",
)
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
@app_commands.check(authorized)
@app_commands.checks.cooldown(
    1,
    COOLDOWN,
    key=lambda interaction: interaction.guild_id,
)
@app_commands.describe(
    message="The message to send",
    consent_confirmed="Confirm everyone has agreed to receive DMs",
)
async def massdm(
    interaction: discord.Interaction,
    message: app_commands.Range[str, 1, 1800],
    consent_confirmed: bool,
):

    if not consent_confirmed:
        await interaction.response.send_message(
            "Please confirm that the recipients agree to receive DMs.",
            ephemeral=True,
        )
        return

    if broadcast_lock.locked():

        await interaction.response.send_message(
            "A broadcast is already running.",
            ephemeral=True,
        )
        return

    async with broadcast_lock:

        await interaction.response.defer(ephemeral=True)

        try:

            members = [
                member
                async for member in interaction.guild.fetch_members(
                    limit=None
                )
                if not member.bot
            ]

        except discord.HTTPException:

            await interaction.followup.send(
                "Unable to retrieve server members.",
                ephemeral=True,
            )
            return

        if not members:

            await interaction.followup.send(
                "No eligible recipients found.",
                ephemeral=True,
            )
            return

        if len(members) > MAX_RECIPIENTS:

            await interaction.followup.send(
                f"Broadcast cancelled. Maximum recipients: "
                f"{MAX_RECIPIENTS}.",
                ephemeral=True,
            )
            return

        successful = 0
        failed = 0

        announcement = (
            f"**Message from {interaction.guild.name}**\n\n"
            f"{message}"
        )

        for member in members:

            try:

                await member.send(
                    announcement,
                    allowed_mentions=discord.AllowedMentions.none(),
                )

                successful += 1

                logger.info(
                    "DM delivered to %s",
                    member.id,
                )

            except discord.Forbidden:

                failed += 1

                logger.warning(
                    "DM unavailable for %s",
                    member.id,
                )

            except discord.HTTPException:

                failed += 1

                logger.warning(
                    "DM failed for %s",
                    member.id,
                )

            await asyncio.sleep(DM_DELAY)

        embed = discord.Embed(
            title="Mass DM Complete",
            color=discord.Color.green(),
        )

        embed.add_field(
            name="Server",
            value=interaction.guild.name,
            inline=False,
        )

        embed.add_field(
            name="Recipients",
            value=str(len(members)),
            inline=True,
        )

        embed.add_field(
            name="Successful",
            value=str(successful),
            inline=True,
        )

        embed.add_field(
            name="Failed",
            value=str(failed),
            inline=True,
        )

        embed.set_footer(
            text=f"Requested by {interaction.user}"
        )

        await interaction.followup.send(
            embed=embed,
            ephemeral=True,
        )


# =========================================================
# JOIN COMMAND
# =========================================================


@bot.tree.command(
    name="join",
    description="Join your current voice channel",
)
@app_commands.guild_only()
@app_commands.check(voice_authorized)
async def join(interaction: discord.Interaction):

    voice_state = interaction.user.voice

    if voice_state is None or voice_state.channel is None:

        await interaction.response.send_message(
            "You must join a voice channel first.",
            ephemeral=True,
        )
        return

    channel = voice_state.channel

    bot_member = interaction.guild.me

    if bot_member is None:

        await interaction.response.send_message(
            "Unable to verify bot permissions.",
            ephemeral=True,
        )
        return

    permissions = channel.permissions_for(bot_member)

    if not permissions.connect or not permissions.view_channel:

        await interaction.response.send_message(
            "I do not have permission to join this channel.",
            ephemeral=True,
        )
        return

    await interaction.response.defer(ephemeral=True)

    try:

        voice_client = interaction.guild.voice_client

        if voice_client and voice_client.is_connected():

            if voice_client.channel == channel:

                await interaction.followup.send(
                    "I am already in your voice channel.",
                    ephemeral=True,
                )
                return

            await voice_client.move_to(channel)

        else:

            await channel.connect(
                timeout=30,
                reconnect=True,
                self_deaf=True,
                self_mute=True,
            )

        logger.info(
            "Joined voice channel %s in server %s",
            channel.name,
            interaction.guild.name,
        )

        await interaction.followup.send(
            f"Joined **{channel.name}**.",
            ephemeral=True,
        )

    except Exception:

        logger.exception("Voice connection failed")

        await interaction.followup.send(
            "Unable to connect. Check Railway logs.",
            ephemeral=True,
        )


# =========================================================
# LEAVE COMMAND
# =========================================================


@bot.tree.command(
    name="leave",
    description="Disconnect from the voice channel",
)
@app_commands.guild_only()
@app_commands.check(voice_authorized)
async def leave(interaction: discord.Interaction):

    voice_client = interaction.guild.voice_client

    if voice_client is None:

        await interaction.response.send_message(
            "I am not connected to a voice channel.",
            ephemeral=True,
        )
        return

    await interaction.response.defer(ephemeral=True)

    try:

        await voice_client.disconnect()

        logger.info(
            "Disconnected from voice in server %s",
            interaction.guild.name,
        )

        await interaction.followup.send(
            "Disconnected from the voice channel.",
            ephemeral=True,
        )

    except Exception:

        logger.exception("Voice disconnection failed")

        await interaction.followup.send(
            "Unable to disconnect.",
            ephemeral=True,
        )


# =========================================================
# GLOBAL ERROR HANDLING
# =========================================================


@bot.tree.error
async def command_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError,
):

    original = getattr(error, "original", error)

    if isinstance(original, discord.HTTPException):

        if original.code in (40060, 10062):

            logger.warning(
                "Duplicate or expired interaction: %s",
                interaction.id,
            )
            return

    if isinstance(original, discord.InteractionResponded):
        return

    if isinstance(error, app_commands.CommandOnCooldown):

        message = (
            f"Command is on cooldown. "
            f"Try again in {error.retry_after:.0f} seconds."
        )

    elif isinstance(error, app_commands.CheckFailure):

        message = "You are not authorized to use this command."

    else:

        logger.error(
            "Command failed",
            exc_info=error,
        )

        message = "An unexpected error occurred."

    try:

        if interaction.response.is_done():

            await interaction.followup.send(
                message,
                ephemeral=True,
            )

        else:

            await interaction.response.send_message(
                message,
                ephemeral=True,
            )

    except discord.InteractionResponded:
        return

    except discord.HTTPException as exc:

        if exc.code not in (40060, 10062):
            logger.exception("Failed to send error response")


# =========================================================
# START BOT
# =========================================================


if __name__ == "__main__":
    bot.run(TOKEN, log_handler=None)
