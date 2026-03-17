# update_tickets.py

import os
import json
import sqlite3
from github import Github, GithubException
import logging
import sys
import asyncio
import aiohttp

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s [%(levelname)s] %(message)s',
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("update_tickets.log")
    ]
)

def load_config(config_path='config.json'):
    """Load configuration from a JSON file."""
    try:
        with open(config_path, 'r') as file:
            config = json.load(file)
            logging.info("Configuration loaded successfully.")
            return config
    except FileNotFoundError:
        logging.error(f"Configuration file '{config_path}' not found.")
        sys.exit(1)
    except json.JSONDecodeError as e:
        logging.error(f"Error decoding JSON from '{config_path}': {e}")
        sys.exit(1)

def get_last_processed_ticket_number(last_update_file):
    """Retrieve the last processed ticket number from a file."""
    if not os.path.exists(last_update_file):
        logging.info(f"Last update file '{last_update_file}' not found. Starting from ticket_number 0.")
        return 0
    try:
        with open(last_update_file, 'r') as file:
            last_ticket_number = int(file.read().strip())
            logging.info(f"Last processed ticket_number: {last_ticket_number}")
            return last_ticket_number
    except Exception as e:
        logging.error(f"Error reading '{last_update_file}': {e}")
        return 0

def set_last_processed_ticket_number(last_update_file, ticket_number):
    """Update the last processed ticket number in a file."""
    try:
        with open(last_update_file, 'w') as file:
            file.write(str(ticket_number))
            logging.info(f"Updated last processed ticket_number to: {ticket_number}")
    except Exception as e:
        logging.error(f"Error writing to '{last_update_file}': {e}")

def connect_to_database(database_path):
    """Connect to the SQLite database."""
    if not os.path.exists(database_path):
        logging.error(f"Database file '{database_path}' does not exist.")
        sys.exit(1)
    try:
        conn = sqlite3.connect(database_path)
        logging.info(f"Connected to database '{database_path}'.")
        return conn
    except sqlite3.Error as e:
        logging.error(f"SQLite error: {e}")
        sys.exit(1)

def fetch_new_closed_tickets(conn, last_ticket_number):
    """Fetch new closed tickets from the database."""
    try:
        cursor = conn.cursor()
        cursor.execute('''
            SELECT ticket_number, user_id, created_at 
            FROM ticket 
            WHERE status = 'closed' AND ticket_number > ?
            ORDER BY ticket_number ASC
        ''', (last_ticket_number,))
        tickets = cursor.fetchall()
        logging.info(f"Fetched {len(tickets)} new closed ticket(s).")
        return tickets
    except sqlite3.Error as e:
        logging.error(f"SQLite error during fetching tickets: {e}")
        return []

def fetch_existing_tickets_json(repo, tickets_json_path):
    """Fetch existing tickets.json from the GitHub repository."""
    try:
        contents = repo.get_contents(tickets_json_path)
        tickets_json = contents.decoded_content.decode('utf-8')
        tickets_data = json.loads(tickets_json)
        logging.info("Fetched existing tickets.json from GitHub.")
        return tickets_data, contents
    except GithubException as e:
        if e.status == 404:
            logging.warning("tickets.json not found in the repository. A new one will be created.")
            return [], None
        else:
            logging.error(f"GitHubException while fetching tickets.json: {e}")
            raise e
    except json.JSONDecodeError as e:
        logging.error(f"Error decoding JSON from tickets.json: {e}")
        return [], None

def upload_tickets_json(repo, tickets_json_path, tickets_data, contents=None):
    """Upload or update tickets.json in the GitHub repository."""
    try:
        tickets_json_str = json.dumps(tickets_data, indent=4)
        if contents:
            # Update existing tickets.json
            repo.update_file(
                contents.path,
                "Update tickets.json with new closed tickets",
                tickets_json_str,
                contents.sha
            )
            logging.info("Successfully updated tickets.json on GitHub.")
        else:
            # Create a new tickets.json
            repo.create_file(
                tickets_json_path,
                "Create tickets.json with closed tickets",
                tickets_json_str
            )
            logging.info("Successfully created tickets.json on GitHub.")
    except GithubException as e:
        logging.error(f"GitHubException while uploading tickets.json: {e}")
        raise e

async def fetch_username_discord(session, user_id, discord_token):
    """Fetch the username from Discord API using user_id."""
    url = f"https://discord.com/api/users/{user_id}"
    headers = {
        "Authorization": f"Bot {discord_token}"
    }
    try:
        async with session.get(url, headers=headers) as response:
            if response.status == 200:
                data = await response.json()
                return data.get('username', f"{user_id}")
            elif response.status == 404:
                logging.warning(f"Discord user with ID {user_id} not found.")
                return f"{user_id}"
            else:
                logging.error(f"Failed to fetch Discord user {user_id}: HTTP {response.status}")
                return f"{user_id}"
    except Exception as e:
        logging.error(f"Exception while fetching Discord user {user_id}: {e}")
        return f"{user_id}"

async def fetch_all_usernames(user_ids, discord_token):
    """Fetch all usernames concurrently using Discord API."""
    usernames = {}
    async with aiohttp.ClientSession() as session:
        tasks = []
        for user_id in user_ids:
            task = asyncio.create_task(fetch_username_discord(session, user_id, discord_token))
            tasks.append((user_id, task))
        for user_id, task in tasks:
            username = await task
            usernames[user_id] = username
    return usernames

async def main():
    """Main function to update tickets.json."""
    # Load configuration
    config = load_config()
    
    github_token = config.get('github_token')
    repository = config.get('repository')
    transcripts_folder = config.get('transcripts_folder', 'transcripts')
    tickets_json_path = config.get('tickets_json_path', 'tickets.json')
    last_update_file = config.get('last_update_file', 'last_update.txt')
    database_path = config.get('database_path', 'tickets.db')
    discord_token = config.get('token')  # New configuration for Discord
    
    if not github_token:
        logging.error("GitHub token not found in configuration.")
        sys.exit(1)
    
    if not discord_token:
        logging.error("Discord token not found in configuration.")
        sys.exit(1)
    
    # Initialize GitHub connection
    try:
        g = Github(github_token)
        repo = g.get_repo(repository)
        logging.info(f"Connected to GitHub repository '{repository}'.")
    except GithubException as e:
        logging.error(f"GitHubException while accessing repository '{repository}': {e}")
        sys.exit(1)
    
    # Connect to the SQLite database
    conn = connect_to_database(database_path)
    
    # Get the last processed ticket_number
    last_ticket_number = get_last_processed_ticket_number(last_update_file)
    
    # Fetch new closed tickets
    new_tickets = fetch_new_closed_tickets(conn, last_ticket_number)
    
    if not new_tickets:
        logging.info("No new closed tickets to process.")
        conn.close()
        sys.exit(0)
    
    # Fetch existing tickets.json
    tickets_data, contents = fetch_existing_tickets_json(repo, tickets_json_path)
    
    # Extract unique user_ids from new_tickets
    user_ids = set([str(ticket[1]) for ticket in new_tickets])
    
    # Fetch usernames from Discord
    usernames = await fetch_all_usernames(user_ids, discord_token)
    
    # Process each new ticket
    for ticket in new_tickets:
        ticket_number, user_id, created_at = ticket
        user_id_str = str(user_id)
        
        user_name = usernames.get(user_id_str, f"{user_id_str}")  # Fallback if not found
        
        # Construct the transcript URL
        transcript_url = f"{transcripts_folder}/transcript_{ticket_number}.html"
        
        # Create a new ticket entry
        ticket_entry = {
            "ticket_number": ticket_number,
            "user_id": user_id_str,
            "user_name": user_name,
            "created_at": created_at,
            "transcript_url": transcript_url
        }
        
        # Append to tickets_data
        tickets_data.append(ticket_entry)
        logging.info(f"Added Ticket #{ticket_number} for user '{user_name}'.")
        
        # Update the last processed ticket_number
        if ticket_number > last_ticket_number:
            last_ticket_number = ticket_number
    
    # Upload or update tickets.json on GitHub
    try:
        upload_tickets_json(repo, tickets_json_path, tickets_data, contents)
    except GithubException:
        logging.error("Failed to upload tickets.json to GitHub.")
        conn.close()
        sys.exit(1)
    
    # Update the last processed ticket_number
    set_last_processed_ticket_number(last_update_file, last_ticket_number)
    
    # Close the database connection
    conn.close()
    logging.info("Database connection closed.")

if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
