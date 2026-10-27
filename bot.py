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
    
    # Pojistka: Zkontrolujeme, zda se token vůbec načetl ze souboru .env
    if not FIO_TOKEN:
        print("❌ KRITICKÁ CHYBA: FIO_TOKEN se nenačetl ze souboru .env!")
        return
    
    url = f"https://fioapi.fio.cz/v1/rest/last/{FIO_TOKEN}/transactions.json"
    
    try:
        odpoved = requests.get(url)
        
        # Přidáme lupu: Vypíšeme si surovou odpověď banky dřív, než na ni pustíme .json()
        if odpoved.status_code == 200 and not odpoved.text.strip():
            print("⚠️ Banka sice hlásí úspěch (200), ale poslala úplně PRÁZDNOU odpověď. Pravděpodobně úplně nový token bez nastavené zarážky.")
            return

        if odpoved.status_code == 200:
            data = odpoved.json()
            print("✅ Spojení s bankou úspěšné, zkontrolovány nové platby.")
            
        elif odpoved.status_code == 409:
            print("⚠️ Banka hlásí: Zpomalte, ptáte se příliš často.")
        else:
            print(f"❌ Chyba banky - Kód {odpoved.status_code}: {odpoved.text[:100]}")
            
    except Exception as e:
        print(f"❌ Chyba zpracování dat z banky: {e} | Surový text: '{odpoved.text[:50]}'")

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