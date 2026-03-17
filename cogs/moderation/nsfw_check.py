import discord
from discord import app_commands, Interaction
from discord.ext import commands
import os
import json
import asyncio
from datetime import datetime, timezone
from PIL import Image
from io import BytesIO
import time

# Import the NSFW detector
try:
    from nsfw_detector import NSFWDetector
except ImportError:
    NSFWDetector = None

class NSFWCheck(commands.Cog):
    def __init__(self, bot):
        self.bot = bot
        self.detector = None
        self.config = self.load_config()
        self.setup_detector()
    
    def load_config(self):
        """Load configuration settings for NSFW detection"""
        try:
            with open('nsfw_config.json', 'r') as f:
                config = json.load(f)
        except FileNotFoundError:
            # Default configuration
            config = {
                "enabled": True,
                "threshold": 0.7,
                "log_channel_id": None,
                "action": "kick",  # Options: "none", "kick", "ban", "role"
                "nsfw_role_id": None,
                "dm_user": True,
                "dm_message": "Your profile picture was flagged as inappropriate. Please change it and try joining again."
            }
            # Save default config
            with open('nsfw_config.json', 'w') as f:
                json.dump(config, f, indent=4)
        return config
    
    def save_config(self):
        """Save the current configuration"""
        with open('nsfw_config.json', 'w') as f:
            json.dump(self.config, f, indent=4)
    
    def setup_detector(self):
        """Set up the NSFW detector"""
        if not NSFWDetector:
             print("❌ nsfw-detector not installed. Skipping init.")
             return
        try:
            self.detector = NSFWDetector()
            if not os.path.exists("./nsfw_model.h5"):
                print("⏳ Downloading NSFW detection model...")
                self.detector.download_model()
            print("✅ NSFW detection module initialized")
        except Exception as e:
            print(f"❌ Failed to initialize NSFW detector: {e}")
    
    async def check_avatar(self, member):
        """Check if a member's avatar is NSFW"""
        if not self.config["enabled"] or not self.detector or self.detector.model is None:
            return False, {}
        
        avatar_url = str(member.display_avatar.replace(size=512, format='png'))
        start_time = time.time()
        result = self.detector.is_nsfw_image_url(avatar_url, threshold=self.config["threshold"])
        process_time = time.time() - start_time
        
        if "error" in result:
            print(f"❌ Error checking avatar for {member.name}: {result['error']}")
            return False, result
        
        print(f"✓ Checked avatar for {member.name} in {process_time:.2f}s (NSFW Score: {result.get('nsfw_score', 0):.2f})")
        return result.get("is_nsfw", False), result
    
    async def handle_nsfw_avatar(self, member, result):
        """Handle a member with an NSFW avatar - send alert only"""
        # Create an embed for logging
        embed = discord.Embed(
            title="🚫 NSFW Avatar Detected",
            description=f"User {member.mention} ({member.name}) has joined with an inappropriate profile picture.",
            color=discord.Color.red()
        )
        embed.add_field(name="User ID", value=member.id, inline=True)
        embed.add_field(name="Joined At", value=f"<t:{int(datetime.now(timezone.utc).timestamp())}:F>", inline=True)
        embed.add_field(name="NSFW Score", value=f"{result.get('nsfw_score', 0):.2f}", inline=True)
        
        detailed = result.get('detailed_scores', {})
        score_details = "\n".join([f"**{k.capitalize()}**: {v:.2f}" for k, v in detailed.items()])
        embed.add_field(name="Score Details", value=score_details, inline=False)
        
        # Add avatar preview and link to profile
        embed.set_thumbnail(url=member.display_avatar.url)
        embed.add_field(
            name="Actions", 
            value=f"[View Profile](https://discord.com/users/{member.id})",
            inline=False
        )
        
        # Log to specified channel (alert channel)
        if self.config["log_channel_id"]:
            try:
                alert_channel = self.bot.get_channel(int(self.config["log_channel_id"]))
                if alert_channel:
                    await alert_channel.send(embed=embed)
                    print(f"✅ Sent NSFW avatar alert for {member.name} to channel")
                else:
                    print(f"❌ Alert channel not found: {self.config['log_channel_id']}")
            except Exception as e:
                print(f"❌ Error sending to alert channel: {e}")
        
        # DM the user if enabled (but now disabled by default)
        if self.config["dm_user"]:
            try:
                dm_embed = discord.Embed(
                    title="Notice: Profile Picture",
                    description=self.config["dm_message"],
                    color=discord.Color.orange()
                )
                await member.send(embed=dm_embed)
            except Exception as e:
                print(f"❌ Could not send DM to {member.name}: {e}")
        
        # Always return this message now as we're only alerting
        return f"⚠️ Detected NSFW avatar for {member.name} - alert sent to channel"
    
    @commands.Cog.listener()
    async def on_member_join(self, member):
        """Check new members for NSFW avatars"""
        if member.bot or not self.config["enabled"]:
            return
        
        # Process NSFW check independently, don't block the welcome message
        asyncio.create_task(self._process_nsfw_check(member))
    
    async def _process_nsfw_check(self, member):
        """Process NSFW check in the background"""
        try:
            is_nsfw, result = await self.check_avatar(member)
            
            if is_nsfw:
                action_result = await self.handle_nsfw_avatar(member, result)
                print(action_result)
        except Exception as e:
            print(f"❌ Error in NSFW check for {member.name}: {e}")
        
    nsfw_group = app_commands.Group(name="nsfw", description="NSFW detection commands")

    @nsfw_group.command(name="config", description="Configure NSFW detection settings")
    @app_commands.checks.has_permissions(administrator=True)
    @app_commands.describe(
        action="Action to take for NSFW avatars",
        enabled="Enable or disable NSFW detection",
        threshold="Threshold for NSFW detection (0.0-1.0)",
        log_channel="Channel to log NSFW detections",
        nsfw_role="Role to assign for NSFW avatars (if action is 'role')"
    )
    async def nsfw_config(
        self, 
        interaction: Interaction,
        action: str = None,
        enabled: bool = None,
        threshold: float = None,
        log_channel: discord.TextChannel = None,
        nsfw_role: discord.Role = None
    ):
        """Configure NSFW detection settings"""
        # Update configuration based on provided options
        if enabled is not None:
            self.config["enabled"] = enabled
        
        if action is not None:
            self.config["action"] = action
        
        if threshold is not None:
            self.config["threshold"] = threshold
        
        if log_channel is not None:
            self.config["log_channel_id"] = log_channel.id
        
        if nsfw_role is not None:
            self.config["nsfw_role_id"] = nsfw_role.id
        
        # Save updated configuration
        self.save_config()
        
        # Create embed to show current settings
        embed = discord.Embed(
            title="NSFW Detection Configuration",
            description="Current settings for NSFW avatar detection",
            color=discord.Color.blue()
        )
        
        embed.add_field(name="Enabled", value="✅ Yes" if self.config["enabled"] else "❌ No", inline=True)
        embed.add_field(name="Threshold", value=f"{self.config['threshold']:.2f}", inline=True)
        
        action_text = {
            "none": "No action",
            "kick": "Kick user",
            "ban": "Ban user",
            "role": "Assign role"
        }.get(self.config["action"], "Unknown")
        embed.add_field(name="Action", value=action_text, inline=True)
        
        log_channel_text = "Not set"
        if self.config["log_channel_id"]:
            channel = self.bot.get_channel(int(self.config["log_channel_id"]))
            log_channel_text = f"#{channel.name}" if channel else "Invalid channel"
        embed.add_field(name="Log Channel", value=log_channel_text, inline=True)
        
        role_text = "Not set"
        if self.config["nsfw_role_id"]:
            role = interaction.guild.get_role(int(self.config["nsfw_role_id"]))
            role_text = f"@{role.name}" if role else "Invalid role"
        embed.add_field(name="NSFW Role", value=role_text, inline=True)
        
        await interaction.response.send_message(embed=embed, ephemeral=True)
    
    @nsfw_group.command(name="test", description="Test NSFW detection on uploaded image")
    @app_commands.checks.has_permissions(moderate_members=True)
    @app_commands.describe(image="Image to test for NSFW content")
    async def test_nsfw_image(
        self,
        interaction: Interaction,
        image: discord.Attachment
    ):
        """Test NSFW detection on an uploaded image"""
        if not self.detector or self.detector.model is None:
            await interaction.response.send_message("⚠️ NSFW detection model is not loaded.", ephemeral=True)
            return
        
        # Check if the attachment is an image
        if not image.content_type or not image.content_type.startswith('image/'):
            await interaction.response.send_message("⚠️ Please upload an image file.", ephemeral=True)
            return
        
        await interaction.response.defer(ephemeral=True)
        
        try:
            # Download the image
            response = await image.read()
            img = Image.open(BytesIO(response))
            
            # Process the image through the NSFW detector
            start_time = time.time()
            result = self.detector.is_nsfw_image(img, threshold=self.config["threshold"])
            process_time = time.time() - start_time
            
            is_nsfw = result.get("is_nsfw", False)
            
            # Create response embed
            embed = discord.Embed(
                title="NSFW Detection Test Results",
                description=f"Results for uploaded image: `{image.filename}`",
                color=discord.Color.green() if not is_nsfw else discord.Color.red()
            )
            
            # Add a thumbnail of the image
            embed.set_thumbnail(url=image.url)
            
            if "error" in result:
                embed.add_field(name="Error", value=result["error"], inline=False)
            else:
                embed.add_field(
                    name="Result", 
                    value="✅ Safe" if not is_nsfw else "🚫 NSFW detected", 
                    inline=False
                )
                
                embed.add_field(
                    name="NSFW Score", 
                    value=f"{result.get('nsfw_score', 0):.2f} (Threshold: {self.config['threshold']:.2f})", 
                    inline=False
                )
                
                embed.add_field(
                    name="Processing Time", 
                    value=f"{process_time:.2f} seconds", 
                    inline=False
                )
                
                detailed = result.get('detailed_scores', {})
                score_details = "\n".join([f"**{k.capitalize()}**: {v:.2f}" for k, v in detailed.items()])
                embed.add_field(name="Score Details", value=score_details, inline=False)
            
            await interaction.followup.send(embed=embed, ephemeral=True)
            
        except Exception as e:
            await interaction.followup.send(f"❌ Error processing image: {str(e)}", ephemeral=True)

async def setup(bot):
    await bot.add_cog(NSFWCheck(bot))