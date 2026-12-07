import asyncio
import logging
import os

import discord
from discord import app_commands
from discord.ext import commands
from dotenv import load_dotenv

# =========================================================
#                    CONFIGURATION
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
    1446310348310446202,
    1112584464095252570,
}

ANNOUNCEMENT_ROLE = "Announcements"

DM_DELAY = 0
COOLDOWN = 0

if not TOKEN:
    raise RuntimeError("DISCORD_TOKEN is missing.")

if not AUTHORIZED_GUILDS:
    raise RuntimeError("GUILD_IDS is missing.")

# =========================================================
#                       LOGGING
# =========================================================

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

logger = logging.getLogger("massdm_bot")

# =========================================================
#                    BOT CONFIGURATION
# =========================================================

intents = discord.Intents.default()
intents.members = True

broadcast_lock = asyncio.Lock()


class MassDMBot(commands.Bot):

    def __init__(self):
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            allowed_mentions=discord.AllowedMentions.none(),
        )

    async def setup_hook(self):

        # Register only /massdm in authorized servers.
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

        # Remove obsolete global slash commands.
        # Includes the original /announce command.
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


bot = MassDMBot()

# =========================================================
#                    PERMISSION CHECK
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


# =========================================================
#                     MASS DM COMMAND
# =========================================================


@bot.tree.command(
    name="massdm",
    description="Send a private message to announcement members",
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
    message="The message to send"
)
async def massdm(
    interaction: discord.Interaction,
    message: app_commands.Range[str, 1, 1800],
):

    if broadcast_lock.locked():

        await interaction.response.send_message(
            "A broadcast is already running.",
            ephemeral=True,
        )
        return

    role = discord.utils.get(
        interaction.guild.roles,
        name=ANNOUNCEMENT_ROLE,
    )

    if role is None:

        await interaction.response.send_message(
            "The Announcements role does not exist.",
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
                if not member.bot and role in member.roles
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

        # =================================================
        #                  DELIVERY REPORT
        # =================================================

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
#                    ERROR HANDLING
# =========================================================


@massdm.error
async def massdm_error(
    interaction: discord.Interaction,
    error: app_commands.AppCommandError,
):

    if isinstance(error, app_commands.CommandOnCooldown):

        message = (
            f"Command is on cooldown. "
            f"Try again in {error.retry_after:.0f} seconds."
        )

    elif isinstance(error, app_commands.CheckFailure):

        message = "You are not authorized to use this command."

    else:

        logger.error(
            "Mass DM command failed",
            exc_info=error,
        )

        message = "An unexpected error occurred."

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


# =========================================================
#                       START BOT
# =========================================================


if __name__ == "__main__":
    bot.run(TOKEN)
