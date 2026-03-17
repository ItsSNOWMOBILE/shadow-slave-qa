import nextcord
from nextcord.ext import commands
from PIL import Image, ImageDraw, ImageFont, ImageOps
from io import BytesIO
import requests

class ProfileCardCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    def generate_profile_card(
        self,
        username="Unknown",
        rank=1,
        level=1,
        current_exp=0,
        max_exp=100,
        avatar_img=None,
        width=800,
        height=200,
        background_color=(34, 34, 34),
        accent_color=(200, 30, 30),
        text_color=(255, 255, 255),
        font_path="arial.ttf"
    ):
        """
        Generates a profile card image in memory and returns a Pillow Image object.

        :param username: Display name.
        :param rank: User's rank.
        :param level: User's level.
        :param current_exp: Current XP.
        :param max_exp: XP needed for next level.
        :param avatar_img: A Pillow Image object for the user's avatar.
        :param width: Width of the card.
        :param height: Height of the card.
        :param background_color: Background color (R, G, B).
        :param accent_color: Accent color (R, G, B).
        :param text_color: Text color (R, G, B).
        :param font_path: Path to a .ttf font file.
        :return: A Pillow Image object.
        """
        # Create base image
        img = Image.new("RGB", (width, height), color=background_color)
        draw = ImageDraw.Draw(img)

        # Load fonts
        try:
            username_font = ImageFont.truetype(font_path, 40)
            details_font = ImageFont.truetype(font_path, 24)
        except IOError:
            username_font = ImageFont.load_default()
            details_font = ImageFont.load_default()

        # Avatar handling
        if avatar_img is None:
            # Placeholder if we have no avatar
            avatar_img = Image.new("RGBA", (100, 100), (255, 0, 0, 255))

        avatar_size = 100
        avatar_img = avatar_img.resize((avatar_size, avatar_size), Image.Resampling.LANCZOS)

        # Create a circular mask for the avatar
        mask = Image.new("L", (avatar_size, avatar_size), 0)
        mask_draw = ImageDraw.Draw(mask)
        mask_draw.ellipse((0, 0, avatar_size, avatar_size), fill=255)

        # Crop to circle
        avatar_img = ImageOps.fit(avatar_img, (avatar_size, avatar_size))
        avatar_img.putalpha(mask)

        # Position avatar
        avatar_x = 20
        avatar_y = (height - avatar_size) // 2
        img.paste(avatar_img, (avatar_x, avatar_y), avatar_img)

        # Draw the experience bar
        bar_width = 400
        bar_height = 20
        bar_x = avatar_x + avatar_size + 30
        bar_y = height // 2

        bar_outline_color = (70, 70, 70)
        draw.rounded_rectangle(
            [(bar_x, bar_y), (bar_x + bar_width, bar_y + bar_height)],
            radius=10,
            fill=bar_outline_color
        )

        # Calculate progress
        if max_exp > 0:
            progress_ratio = current_exp / max_exp
        else:
            progress_ratio = 0
        filled_width = int(bar_width * progress_ratio)

        draw.rounded_rectangle(
            [(bar_x, bar_y), (bar_x + filled_width, bar_y + bar_height)],
            radius=10,
            fill=accent_color
        )

        # Text: username
        username_x = bar_x
        username_y = bar_y - 45
        draw.text(
            (username_x, username_y),
            username,
            font=username_font,
            fill=text_color
        )

        # Text: rank & level
        details_text = f"Rank #{rank}   |   Level {level}"
        details_x = username_x
        details_y = bar_y + bar_height + 10
        draw.text(
            (details_x, details_y),
            details_text,
            font=details_font,
            fill=text_color
        )

        # Text: experience
        exp_text = f"{current_exp:,} / {max_exp:,} EXP"
        bbox = draw.textbbox((0, 0), exp_text, font=details_font)
        exp_text_width = bbox[2] - bbox[0]
        exp_text_x = bar_x + bar_width - exp_text_width
        exp_text_y = bar_y + bar_height + 10
        draw.text(
            (exp_text_x, exp_text_y),
            exp_text,
            font=details_font,
            fill=text_color
        )

        # Right-side accent bar
        accent_bar_width = 50
        accent_bar_x = width - accent_bar_width
        accent_bar_y = 0
        draw.rectangle(
            [(accent_bar_x, accent_bar_y), (width, height)],
            fill=accent_color
        )

        return img

    @nextcord.slash_command(name="profile", description="Generate a profile card for a user.")
    async def profile_command(
        self,
        interaction: nextcord.Interaction,
        user: nextcord.User = nextcord.SlashOption(
            description="User to generate the profile card for (optional).",
            required=False
        )
    ):
        """
        Generates a profile card for the specified user or the command invoker if none is provided.
        """
        await interaction.response.defer()  # Acknowledge the command

        # If no user is specified, use the person who invoked the command
        if not user:
            user = interaction.user

        # -- Placeholder logic for rank, level, etc. --
        # In a real scenario, you'd fetch these from a database or other source.
        rank = 31
        level = 72
        current_exp = 12758
        max_exp = 20200

        # Attempt to fetch the avatar from Discord (user.avatar may be None if default avatar)
        avatar_img = None
        if user.avatar:
            avatar_url = user.avatar.url
            try:
                response = requests.get(avatar_url)
                avatar_img = Image.open(BytesIO(response.content)).convert("RGBA")
            except Exception as e:
                print(f"Failed to fetch avatar: {e}")

        # Generate the profile card
        card_image = self.generate_profile_card(
            username=user.name,
            rank=rank,
            level=level,
            current_exp=current_exp,
            max_exp=max_exp,
            avatar_img=avatar_img
        )

        # Convert Pillow image to bytes
        img_bytes = BytesIO()
        card_image.save(img_bytes, format="PNG")
        img_bytes.seek(0)

        # Send the image as a file
        file = nextcord.File(img_bytes, filename="profile_card.png")
        await interaction.followup.send(file=file)

def setup(bot):
    bot.add_cog(ProfileCardCog(bot))
