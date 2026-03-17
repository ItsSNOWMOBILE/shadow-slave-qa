import nextcord
from pagination import Pagination
from nextcord import Interaction
from nextcord.ext import commands
from nextcord.ui import View, button

items = [
    {"name": f"Item {i}", "description": f"Description of Item {i}", "price": i * 10}
    for i in range(1, 10)
]

L = 5
class ShopPaginator(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @nextcord.slash_command(name="shop")
    async def shop(self, interaction: nextcord.Interaction):
        async def get_page(page: int):
            emb = nextcord.Embed(title="Items Catalog", description="")
            offset = (page - 1) * L
            for item in items[offset:offset + L]:
                emb.add_field(name=item["name"], value=f"{item['description']}\nPrice: ${item['price']}", inline=False)
            emb.set_author(name=f"Requested by {interaction.user}")
            total_pages = Pagination.compute_total_pages(len(items), L)
            emb.set_footer(text=f"Page {page} of {total_pages}")
            return emb, total_pages

        await Pagination(interaction, get_page).navigate()

def setup(bot):
    bot.add_cog(ShopPaginator(bot))
