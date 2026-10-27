import discord
from discord.ext import commands, tasks
import sqlite3
import requests
import os
from dotenv import load_dotenv

# 1. Načtení tajných klíčů ze souboru .env
load_dotenv()
DISCORD_TOKEN = os.getenv('DISCORD_TOKEN')
FIO_TOKEN = os.getenv('FIO_TOKEN')

# 2. Nastavení bota pro moderní lomítkové (slash) příkazy
intents = discord.Intents.default()
bot = commands.Bot(command_prefix="/", intents=intents)

# 3. Inicializace SQLite databáze
def setup_database():
    conn = sqlite3.connect('charita.db')
    c = conn.cursor()
    
    # Tabulka pro dlouhodobé profily dárců (žebříček)
    c.execute('''
        CREATE TABLE IF NOT EXISTS darci (
            discord_id TEXT PRIMARY KEY,
            celkem_poslano REAL DEFAULT 0
        )
    ''')
    
    # Tabulka pro aktuální týdenní cíl (průběžný fond)
    c.execute('''
        CREATE TABLE IF NOT EXISTS tydenni_fond (
            id INTEGER PRIMARY KEY,
            vybrano_tento_tyden REAL DEFAULT 0
        )
    ''')
    
    # Pokud fond ještě neexistuje, vytvoříme mu výchozí nulový záznam (id=1)
    c.execute('SELECT id FROM tydenni_fond WHERE id = 1')
    if c.fetchone() is None:
        c.execute('INSERT INTO tydenni_fond (id, vybrano_tento_tyden) VALUES (1, 0)')
        
    conn.commit()
    conn.close()
    print("✅ Databáze 'charita.db' je připravena.")

# 4. Smyčka pro kontrolu banky na pozadí (každých 5 minut)
@tasks.loop(minutes=5)
async def kontrola_banky():
    print("⏳ Spouštím kontrolu Fio banky...")
    
    # Fio API endpoint, který vrátí POUZE nové platby od posledního dotazu
    url = f"https://www.fio.cz/ib_api/rest/last/{FIO_TOKEN}/transactions.json"
    
    try:
        odpoved = requests.get(url)
        
        # HTTP 200 znamená, že banka úspěšně vrátila data
        if odpoved.status_code == 200:
            data = odpoved.json()
            
            # TODO: Zde napíšeme logiku, která vezme nová data z banky,
            # najde zprávu pro příjemce, identifikuje Discord uživatele
            # a zapíše peníze do SQLite databáze.
            
            print("✅ Spojení s bankou úspěšné, zkontrolovány nové platby.")
            
        # HTTP 409 je specifická chyba Fio banky, když se ptáte příliš rychle po sobě
        elif odpoved.status_code == 409:
            print("⚠️ Banka hlásí: Zpomalte, ptáte se příliš často.")
        else:
            print(f"❌ Chyba při komunikaci s bankou: Kód {odpoved.status_code}")
            
    except Exception as e:
        print(f"❌ Chyba sítě při kontrole banky: {e}")

# 5. Startovací procesy bota
@bot.event
async def on_ready():
    # Jakmile bot nastartuje, nejdřív připraví databázi...
    setup_database()
    
    # ...a hned poté spustí pětidenní cyklus kontroly banky.
    if not kontrola_banky.is_running():
        kontrola_banky.start()
        
    print(f'🚀 Bot {bot.user} je online a připraven!')

# Spuštění
bot.run(DISCORD_TOKEN)