import discord
from discord.ext import commands, tasks
import sqlite3
import requests
import os
import io
import qrcode
import json
from discord import app_commands
from dotenv import load_dotenv

# 1. Načtení tajných klíčů a konfigurace ze souboru .env
load_dotenv()
DISCORD_TOKEN = os.getenv('DISCORD_TOKEN')
FIO_TOKEN = os.getenv('FIO_TOKEN')

ID_SERVERU = int(os.getenv('ID_SERVERU'))
ID_OZNAMOVACIHO_KANALU = int(os.getenv('ID_OZNAMOVACIHO_KANALU'))
ID_ROLE_DARCE = int(os.getenv('ID_ROLE_DARCE'))
IBAN = os.getenv('IBAN')

# 2. Nastavení cest a dynamického čtení zpráv
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DB_PATH = os.path.join(BASE_DIR, 'charita.db')
CESTA_ZPRAVY = os.path.join(BASE_DIR, 'zpravy.json')

def ziskej_zpravu(klic, **kwargs):
    """Funkce pro live-reload textů: při každém zavolání přečte aktuální json."""
    try:
        with open(CESTA_ZPRAVY, 'r', encoding='utf-8') as f:
            zpravy = json.load(f)
            text = zpravy.get(klic, f"Chybí text pro klíč: {klic}")
            return text.format(**kwargs)
    except Exception as e:
        return f"Chyba čtení zpráv: {e}"

# 3. Nastavení bota a oprávnění
intents = discord.Intents.default()
intents.members = True
bot = commands.Bot(command_prefix="/", intents=intents)

def setup_database():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('''CREATE TABLE IF NOT EXISTS darci (discord_id TEXT PRIMARY KEY)''')
    c.execute('''
        CREATE TABLE IF NOT EXISTS platby (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            discord_id TEXT,
            castka REAL,
            datum DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (discord_id) REFERENCES darci (discord_id)
        )
    ''')
    c.execute('''CREATE TABLE IF NOT EXISTS tydenni_fond (id INTEGER PRIMARY KEY, vybrano_tento_tyden REAL DEFAULT 0)''')
    
    c.execute('SELECT id FROM tydenni_fond WHERE id = 1')
    if c.fetchone() is None:
        c.execute('INSERT INTO tydenni_fond (id, vybrano_tento_tyden) VALUES (1, 0)')
        
    conn.commit()
    conn.close()
    print("✅ Databáze 'charita.db' je připravena.")


@tasks.loop(minutes=3)
async def kontrola_banky():
    if not FIO_TOKEN:
        return
    
    url = f"https://fioapi.fio.cz/v1/rest/last/{FIO_TOKEN}/transactions.json"
    try:
        odpoved = requests.get(url)
        if odpoved.status_code == 200 and not odpoved.text.strip():
            return

        if odpoved.status_code == 200:
            data = odpoved.json()
            transakce = data.get("accountStatement", {}).get("transactionList", {}).get("transaction", [])
            if not transakce:
                return
                
            conn = sqlite3.connect(DB_PATH)
            c = conn.cursor()
            nova_castka_tyden = 0
            oznamovaci_kanal = bot.get_channel(ID_OZNAMOVACIHO_KANALU)
            
            for t in transakce:
                sloupec_castka = t.get("column1", {})
                sloupec_zprava = t.get("column16", {})
                castka = sloupec_castka.get("value", 0) if sloupec_castka else 0
                zprava = sloupec_zprava.get("value", "") if sloupec_zprava else ""
                
                if castka > 0:
                    nova_castka_tyden += castka
                    print(f"💰 Nová platba: {castka} Kč | Zpráva: {zprava}")
                    
                    discord_id = None
                    if zprava and zprava.strip().isdigit():
                        discord_id = zprava.strip()
                        c.execute('INSERT OR IGNORE INTO darci (discord_id) VALUES (?)', (discord_id,))
                        c.execute('INSERT INTO platby (discord_id, castka) VALUES (?, ?)', (discord_id, castka))
                    
                    if oznamovaci_kanal:
                        if discord_id:
                            text = ziskej_zpravu("oznameni_novy_dar", discord_id=discord_id, castka=castka)
                            await oznamovaci_kanal.send(text)
                            
                            server = bot.get_guild(ID_SERVERU)
                            if server:
                                try:
                                    clen = await server.fetch_member(int(discord_id))
                                    role = server.get_role(ID_ROLE_DARCE)
                                    if clen and role and role not in clen.roles:
                                        await clen.add_roles(role)
                                        print(f"Role přidělena uživateli: {clen.name}")
                                except discord.NotFound:
                                    print("Uživatel s tímto ID už na serveru není.")
                                except discord.Forbidden:
                                    print("⚠️ CHYBA: Bot nemá práva přidělit roli!")
                        else:
                            text = ziskej_zpravu("oznameni_anonymni_dar", castka=castka)
                            await oznamovaci_kanal.send(text)
                            
            if nova_castka_tyden > 0:
                c.execute('UPDATE tydenni_fond SET vybrano_tento_tyden = vybrano_tento_tyden + ? WHERE id = 1', (nova_castka_tyden,))
                conn.commit()
            conn.close()
            
    except Exception as e:
        print(f"❌ Chyba zpracování dat z banky: {e}")


@bot.event
async def on_ready():
    setup_database()
    if not kontrola_banky.is_running():
        kontrola_banky.start()
    await bot.tree.sync()
    print(f'🚀 Bot {bot.user} je online a připraven!')


@bot.tree.command(name="prispet", description="Vygeneruje osobní QR kód pro příspěvek na charitu.")
@app_commands.describe(castka="Kolik Kč chcete přispět?")
async def prispet(interaction: discord.Interaction, castka: int):
    discord_id = str(interaction.user.id)
    spayd = f"SPD*1.0*ACC:{IBAN}*AM:{castka:.2f}*CC:CZK*MSG:{discord_id}"
    
    qr = qrcode.QRCode(box_size=10, border=4)
    qr.add_data(spayd)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    
    soubor = discord.File(fp=buffer, filename="charita_qr.png")
    text = ziskej_zpravu("prispet_odpoved", castka=castka)
    
    await interaction.response.send_message(text, file=soubor, ephemeral=True)


@bot.tree.command(name="zebricek_vse", description="Zobrazí historicky největší dárce (síň slávy).")
async def zebricek_vse(interaction: discord.Interaction):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('SELECT discord_id, SUM(castka) as celkem FROM platby GROUP BY discord_id ORDER BY celkem DESC LIMIT 10')
    top_darci = c.fetchall()
    conn.close()

    if not top_darci:
        await interaction.response.send_message(ziskej_zpravu("zebricek_vse_prazdny"), ephemeral=True)
        return

    zprava = ziskej_zpravu("zebricek_vse_nadpis")
    for i, (discord_id, celkem) in enumerate(top_darci, 1):
        zprava += ziskej_zpravu("zebricek_vse_radek", poradi=i, discord_id=discord_id, celkem=celkem)

    embed = discord.Embed(description=zprava, color=discord.Color.gold())
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="zebricek_tyden", description="Zobrazí největší dárce za tento kalendářní týden.")
async def zebricek_tyden(interaction: discord.Interaction):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute("SELECT discord_id, SUM(castka) as celkem FROM platby WHERE strftime('%Y-%W', datum) = strftime('%Y-%W', 'now') GROUP BY discord_id ORDER BY celkem DESC LIMIT 10")
    top_darci = c.fetchall()
    conn.close()

    if not top_darci:
        await interaction.response.send_message(ziskej_zpravu("zebricek_tyden_prazdny"), ephemeral=True)
        return

    zprava = ziskej_zpravu("zebricek_tyden_nadpis")
    for i, (discord_id, celkem) in enumerate(top_darci, 1):
        zprava += ziskej_zpravu("zebricek_tyden_radek", poradi=i, discord_id=discord_id, celkem=celkem)

    embed = discord.Embed(description=zprava, color=discord.Color.orange())
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="admin_pridej_dar", description="[ADMIN] Manuálně přidá uživateli peníze do žebříčku a fondu.")
@app_commands.describe(uzivatel="Komu peníze přičíst?", castka="Kolik Kč přidal?")
async def admin_pridej_dar(interaction: discord.Interaction, uzivatel: discord.Member, castka: int):
    if not interaction.permissions.administrator:
        await interaction.response.send_message(ziskej_zpravu("chyba_prava"), ephemeral=True)
        return
        
    discord_id = str(uzivatel.id)
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    c.execute('INSERT OR IGNORE INTO darci (discord_id) VALUES (?)', (discord_id,))
    c.execute('INSERT INTO platby (discord_id, castka) VALUES (?, ?)', (discord_id, castka))
    c.execute('UPDATE tydenni_fond SET vybrano_tento_tyden = vybrano_tento_tyden + ? WHERE id = 1', (castka,))
    
    conn.commit()
    conn.close()
    
    role = interaction.guild.get_role(ID_ROLE_DARCE)
    if role and role not in uzivatel.roles:
        try:
            await uzivatel.add_roles(role)
        except discord.Forbidden:
            print(f"⚠️ CHYBA: Bot nemá práva dát roli uživateli {uzivatel.name}.")
            
    # --- NOVÁ ČÁST: Veřejné oznámení do hlavního chatu ---
    oznamovaci_kanal = bot.get_channel(ID_OZNAMOVACIHO_KANALU)
    if oznamovaci_kanal:
        verejny_text = ziskej_zpravu("oznameni_novy_dar", discord_id=discord_id, castka=castka)
        await oznamovaci_kanal.send(verejny_text)
    # -----------------------------------------------------
        
    # Tajné potvrzení pouze pro vás
    text = ziskej_zpravu("pridej_dar_uspech", castka=castka, discord_id=discord_id)
    await interaction.response.send_message(text, ephemeral=True)
    

class Hlasovani(discord.ui.View):
    def __init__(self, seznam_cilu):
        super().__init__(timeout=None)
        self.hlasovali = set()
        self.seznam_cilu = seznam_cilu
        self.vysledky = {cil.get("title", "Neznámý"): 0 for cil in seznam_cilu}
        
        barvy = [discord.ButtonStyle.primary, discord.ButtonStyle.success, discord.ButtonStyle.danger, discord.ButtonStyle.secondary]
        
        for i, cil in enumerate(seznam_cilu):
            nazev_cile = cil.get("title", f"Cíl {i+1}")
            barva = barvy[i % len(barvy)]
            tlacitko = discord.ui.Button(label=nazev_cile, style=barva, custom_id=f"cil_{i}")
            tlacitko.callback = self.vytvor_callback(nazev_cile)
            self.add_item(tlacitko)

    def vygeneruj_embed(self):
        celkem_hlasu = sum(self.vysledky.values())
        
        embed = discord.Embed(
            title=ziskej_zpravu("hlasovani_embed_nadpis"),
            description=ziskej_zpravu("hlasovani_embed_popis"),
            color=discord.Color.blue()
        )
        
        for cil in self.seznam_cilu:
            nazev = cil.get("title", "Neznámý")
            popis = cil.get("description", "Bez popisu")
            hlasy = self.vysledky[nazev]
            
            procenta = (hlasy / celkem_hlasu * 100) if celkem_hlasu > 0 else 0
            plne_kosticky = int(procenta // 10)
            grafika = "🟩" * plne_kosticky + "⬜" * (10 - plne_kosticky)
            
            radek_nadpis = ziskej_zpravu("hlasovani_embed_radek_nadpis", nazev=nazev, hlasy=hlasy, procenta=procenta)
            radek_hodnota = ziskej_zpravu("hlasovani_embed_radek_hodnota", popis=popis, grafika=grafika)
            embed.add_field(name=radek_nadpis, value=radek_hodnota, inline=False)
            
        return embed

    def vytvor_callback(self, volba):
        async def callback(interaction: discord.Interaction):
            if not self.je_darce(interaction.user.id):
                await interaction.response.send_message(ziskej_zpravu("hlasovani_chyba_nejsi_darce"), ephemeral=True)
                return
            
            if interaction.user.id in self.hlasovali:
                await interaction.response.send_message(ziskej_zpravu("hlasovani_chyba_uz_hlasoval"), ephemeral=True)
                return
                
            self.hlasovali.add(interaction.user.id)
            self.vysledky[volba] += 1
            
            novy_embed = self.vygeneruj_embed()
            await interaction.message.edit(embed=novy_embed)
            
            text_uspech = ziskej_zpravu("hlasovani_uspech", volba=volba)
            await interaction.response.send_message(text_uspech, ephemeral=True)
            
        return callback

    def je_darce(self, discord_id):
        conn = sqlite3.connect(DB_PATH)
        c = conn.cursor()
        c.execute('SELECT discord_id FROM darci WHERE discord_id = ?', (str(discord_id),))
        vysledek = c.fetchone()
        conn.close()
        return vysledek is not None


@bot.tree.command(name="anketa", description="[ADMIN] Vytvoří hlasování o dalším charitativním cíli.")
async def vytvor_anketu(interaction: discord.Interaction):
    if not interaction.permissions.administrator:
        await interaction.response.send_message(ziskej_zpravu("chyba_prava"), ephemeral=True)
        return
        
    cesta_k_jsonu = os.path.join(BASE_DIR, 'cile.json')
    try:
        with open(cesta_k_jsonu, 'r', encoding='utf-8') as f:
            data = json.load(f)
            seznam_cilu = data.get("cile", [])
    except FileNotFoundError:
        await interaction.response.send_message(ziskej_zpravu("anketa_chyba_souboru"), ephemeral=True)
        return
        
    hlasovaci_panel = Hlasovani(seznam_cilu)
    pocatecni_embed = hlasovaci_panel.vygeneruj_embed()
    await interaction.response.send_message(embed=pocatecni_embed, view=hlasovaci_panel)


@bot.tree.command(name="uzavri_anketu", description="[ADMIN] Sobota: Vyhlásí vítěze ankety, ale výběr peněz běží dál.")
@app_commands.describe(vitez="Který cíl vyhrál v hlasování?") 
async def uzavri_anketu(interaction: discord.Interaction, vitez: str):
    if not interaction.permissions.administrator:
        await interaction.response.send_message(ziskej_zpravu("chyba_prava"), ephemeral=True)
        return

    embed = discord.Embed(
        title=ziskej_zpravu("konec_ankety_nadpis"),
        description=ziskej_zpravu("konec_ankety_popis", vitez=vitez),
        color=discord.Color.orange()
    )
    await interaction.response.send_message(content="", embed=embed)


@bot.tree.command(name="uzavri_vyber", description="[ADMIN] Neděle: Ukončí výběr peněz pro vítěze a vynuluje týdenní fond.")
async def uzavri_vyber(interaction: discord.Interaction):
    if not interaction.permissions.administrator:
        await interaction.response.send_message(ziskej_zpravu("chyba_prava"), ephemeral=True)
        return

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    c.execute('SELECT vybrano_tento_tyden FROM tydenni_fond WHERE id = 1')
    vysledek = c.fetchone()
    fond = vysledek[0] if vysledek else 0
    c.execute('UPDATE tydenni_fond SET vybrano_tento_tyden = 0 WHERE id = 1')
    conn.commit()
    conn.close()

    embed = discord.Embed(
        title=ziskej_zpravu("konec_vyberu_nadpis"),
        description=ziskej_zpravu("konec_vyberu_popis", fond=fond),
        color=discord.Color.gold()
    )
    await interaction.response.send_message(content="@everyone", embed=embed)

# Spuštění
bot.run(DISCORD_TOKEN)