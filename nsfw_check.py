import nextcord
from nextcord.ext import commands
import os
import json
import asyncio
from datetime import datetime
import tempfile
from PIL import Image, ImageDraw, ImageFont, ImageOps
from io import BytesIO
import requests
import time

# Import the NSFW detector
from nsfw_detector import NSFWDetector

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
        try:
            self.detector = NSFWDetector()
            if not os.path.exists("./nsfw_model.h5"):
                print("⏳ Downloading NSFW detection model...")
                self.detector.download_model()
            print("✅ NSFW detection module initialized")
        except Exception as e:
            print(f"❌ Failed to initialize NSFW detector: {e}")
            print("Make sure to install the required packages using:")
            print("pip install nsfw-detector tensorflow pillow")
    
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
        embed = nextcord.Embed(
            title="🚫 NSFW Avatar Detected",
            description=f"User {member.mention} ({member.name}) has joined with an inappropriate profile picture.",
            color=nextcord.Color.red()
        )
        embed.add_field(name="User ID", value=member.id, inline=True)
        embed.add_field(name="Joined At", value=f"<t:{int(datetime.now().timestamp())}:F>", inline=True)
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
                dm_embed = nextcord.Embed(
                    title="Notice: Profile Picture",
                    description=self.config["dm_message"],
                    color=nextcord.Color.orange()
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
        
        is_nsfw, result = await self.check_avatar(member)
        
        if is_nsfw:
            action_result = await self.handle_nsfw_avatar(member, result)
            print(action_result)
        
    @nextcord.slash_command(name="nsfw_config", description="Configure NSFW detection settings")
    @commands.has_permissions(administrator=True)
    async def nsfw_config(
        self, 
        interaction: nextcord.Interaction,
        action: str = nextcord.SlashOption(
            name="action",
            description="Action to take for NSFW avatars",
            choices={"None": "none", "Kick": "kick", "Ban": "ban", "Role": "role"},
            required=False
        ),
        enabled: bool = nextcord.SlashOption(
            name="enabled",
            description="Enable or disable NSFW detection",
            required=False
        ),
        threshold: float = nextcord.SlashOption(
            name="threshold",
            description="Threshold for NSFW detection (0.0-1.0)",
            min_value=0.0,
            max_value=1.0,
            required=False
        ),
        log_channel: nextcord.TextChannel = nextcord.SlashOption(
            name="log_channel",
            description="Channel to log NSFW detections",
            required=False
        ),
        nsfw_role: nextcord.Role = nextcord.SlashOption(
            name="nsfw_role",
            description="Role to assign for NSFW avatars (if action is 'role')",
            required=False
        )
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
        embed = nextcord.Embed(
            title="NSFW Detection Configuration",
            description="Current settings for NSFW avatar detection",
            color=nextcord.Color.blue()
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
    
    @nextcord.slash_command(name="check_avatar", description="Check a user's avatar for NSFW content")
    @commands.has_permissions(moderate_members=True)
    async def check_avatar_command(
        self,
        interaction: nextcord.Interaction,
        user: nextcord.Member = nextcord.SlashOption(
            name="user",
            description="User to check",
            required=True
        )
    ):
        """Check a specific user's avatar for NSFW content"""
        if not self.detector or self.detector.model is None:
            await interaction.response.send_message("⚠️ NSFW detection model is not loaded.", ephemeral=True)
            return
        
        await interaction.response.defer(ephemeral=True)
        
        is_nsfw, result = await self.check_avatar(user)
        
        embed = nextcord.Embed(
            title="Avatar Check Results",
            description=f"Results for {user.mention}'s avatar",
            color=nextcord.Color.green() if not is_nsfw else nextcord.Color.red()
        )
        
        embed.set_thumbnail(url=user.display_avatar.url)
        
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
            
            detailed = result.get('detailed_scores', {})
            score_details = "\n".join([f"**{k.capitalize()}**: {v:.2f}" for k, v in detailed.items()])
            embed.add_field(name="Score Details", value=score_details, inline=False)
        
        await interaction.followup.send(embed=embed, ephemeral=True)

def setup(bot):
    bot.add_cog(NSFWCheck(bot))