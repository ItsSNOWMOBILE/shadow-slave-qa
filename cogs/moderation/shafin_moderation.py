import discord
from discord.ext import commands

PHRASE = """By the power vested in me, I hereby declare Shafin a being who cannot exist
Anytime their messages are sent, they will be deleted. They will cease to exist."""

TARGET_ID = 1129481393051799602

class ShafinModeration(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.is_active = False

    @commands.Cog.listener()
    async def on_message(self, message):
        # Ignore own messages to prevent unexpected loops, although unlikely here
        if message.author.id == self.bot.user.id:
            return

        # Check for toggle phrase
        # Exact match required, stripping whitespace just in case
        if message.content.strip() == PHRASE.strip():
            # Check if author is owner
            if await self.bot.is_owner(message.author):
                self.is_active = not self.is_active
                print(f"Elli Moderation Mode: {'Active' if self.is_active else 'Inactive'}")
                await message.channel.send("[Your wish is my command.]")
                return

        # If active, check for target user
        if self.is_active and message.author.id == TARGET_ID:
            try:
                # Create/Get Webhook to impersonate
                webhook = None
                # Check for existing webhooks created by the bot
                current_webhooks = await message.channel.webhooks()
                for w in current_webhooks:
                    if w.user == self.bot.user:
                        webhook = w
                        break
                
                # Create if doesn't exist
                if not webhook:
                    webhook = await message.channel.create_webhook(name="Spectral Mirror")

                # Send "I'm sorry" as the user
                await webhook.send(
                    content="I have no aura",
                    username=message.author.display_name,
                    avatar_url=message.author.display_avatar.url
                )
                
                # Delete the original message
                await message.delete()

            except (discord.Forbidden, discord.NotFound, discord.HTTPException):
                # Silently fail if permissions are missing or message is gone
                pass

async def setup(bot):
    await bot.add_cog(ShafinModeration(bot))
