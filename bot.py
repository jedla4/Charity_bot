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

# 1. Načtení tajných klíčů ze souboru .env
load_dotenv()
DISCORD_TOKEN = os.getenv('DISCORD_TOKEN')
FIO_TOKEN = os.getenv('FIO_TOKEN')

# ZDE VLOŽTE ZKOPÍROVANÉ ID KANÁLU (číslo bez uvozovek)
ID_OZNAMOVACIHO_KANALU = 1564588541445406761  
ID_SERVERU = 1538557464730140692             # ZDE VLOŽTE ID SERVERU
ID_ROLE_DARCE = 1564614407403601940          # ZDE VLOŽTE ID ROLE

# Úprava oprávnění bota (přidán řádek intents.members = True)
intents = discord.Intents.default()
intents.members = True
bot = commands.Bot(command_prefix="/", intents=intents)

# Zjištění absolutní cesty ke složce, kde leží tento skript (bot.py)
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
# Vytvoření absolutní cesty přímo k souboru databáze
DB_PATH = os.path.join(BASE_DIR, 'charita.db')

# 2. Nastavení bota pro moderní lomítkové (slash) příkazy
intents = discord.Intents.default()
bot = commands.Bot(command_prefix="/", intents=intents)

def setup_database():
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # 1. Hlavní tabulka uživatelů
    c.execute('''
        CREATE TABLE IF NOT EXISTS darci (
            discord_id TEXT PRIMARY KEY
        )
    ''')
    
    # 2. NOVÁ tabulka: Deník všech plateb (včetně automatického data)
    c.execute('''
        CREATE TABLE IF NOT EXISTS platby (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            discord_id TEXT,
            castka REAL,
            datum DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (discord_id) REFERENCES darci (discord_id)
        )
    ''')
    
    # 3. Týdenní fond
    c.execute('''
        CREATE TABLE IF NOT EXISTS tydenni_fond (
            id INTEGER PRIMARY KEY,
            vybrano_tento_tyden REAL DEFAULT 0
        )
    ''')
    
    c.execute('SELECT id FROM tydenni_fond WHERE id = 1')
    if c.fetchone() is None:
        c.execute('INSERT INTO tydenni_fond (id, vybrano_tento_tyden) VALUES (1, 0)')
        
    conn.commit()
    conn.close()
    print("✅ Databáze 'charita.db' je připravena v nové, lepší struktuře.")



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
            
            # 💡 Bot si najde správný kanál pro odeslání zprávy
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
                        
                        # A) Zajistíme, že uživatel existuje v seznamu dárců (pokud už tam je, nic se nestane)
                        c.execute('INSERT OR IGNORE INTO darci (discord_id) VALUES (?)', (discord_id,))
                        
                        # B) Zapíšeme konkrétní platbu jako nový řádek do deníku plateb
                        c.execute('INSERT INTO platby (discord_id, castka) VALUES (?, ?)', (discord_id, castka))
                    
                    # 📢 ODESLÁNÍ ZPRÁVY DO CHATU
                    # 📢 ODESLÁNÍ ZPRÁVY DO CHATU
                    if oznamovaci_kanal:
                        if discord_id:
                            await oznamovaci_kanal.send(f"🎉 **Máme nový dar!** Uživatel <@{discord_id}> právě přispěl částkou **{castka:,.0f} Kč**. Obrovské díky! 💙")
                            
                           # 👑 PŘIDĚLENÍ ROLE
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
                                    print("⚠️ CHYBA: Bot nemá práva! Běžte do Nastavení serveru -> Role a přetáhněte roli bota fyzicky NAD charitativní roli.")
                                except Exception as e:
                                    print(f"⚠️ Jiná chyba u role: {e}")
                                    
                        else:
                            await oznamovaci_kanal.send(f"🎉 **Máme nový dar!** Někdo právě anonymně přispěl částkou **{castka:,.0f} Kč**. Obrovské díky! 💙")
            if nova_castka_tyden > 0:
                c.execute('UPDATE tydenni_fond SET vybrano_tento_tyden = vybrano_tento_tyden + ? WHERE id = 1', (nova_castka_tyden,))
                conn.commit()
                
            conn.close()
            
    except Exception as e:
        print(f"❌ Chyba zpracování dat z banky: {e}")

# 5. Startovací procesy bota
@bot.event
async def on_ready():
    setup_database()
    
    if not kontrola_banky.is_running():
        kontrola_banky.start()
        
    # Tímto řádkem bot nahraje vaše lomítkové příkazy do menu Discordu
    await bot.tree.sync()
    
    print(f'🚀 Bot {bot.user} je online a připraven!')


@bot.tree.command(name="pokladna", description="Vygeneruje osobní QR kód pro příspěvek na charitu.")
@app_commands.describe(castka="Kolik Kč chcete přispět?")
async def pokladna(interaction: discord.Interaction, castka: int):
    # 1. Získáme unikátní ID uživatele
    discord_id = str(interaction.user.id)
    
    # 2. Sestavíme SPAYD formát (standard pro české bankovní QR kódy)
    # ⚠️ ZDE SI DOPLŇTE IBAN VAŠEHO TRANSPARENTNÍHO FIO ÚČTU (bez mezer) ⚠️
# 2. Sestavíme SPAYD formát (standard pro české bankovní QR kódy)
    iban = "CZ3420100000002103633918" 
    
    spayd = f"SPD*1.0*ACC:{iban}*AM:{castka:.2f}*CC:CZK*MSG:{discord_id}"
    
    # 3. Vykreslíme QR kód
    qr = qrcode.QRCode(box_size=10, border=4)
    qr.add_data(spayd)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    
    # 4. Uložíme obrázek do virtuální paměti
    buffer = io.BytesIO()
    img.save(buffer, format="PNG")
    buffer.seek(0)
    
    # 5. Odešleme zprávu s obrázkem viditelnou POUZE pro uživatele (ephemeral=True)
    soubor = discord.File(fp=buffer, filename="charita_qr.png")
    
    await interaction.response.send_message(
        f"Děkujeme za vaši štědrost! 💙\nZde je váš QR kód na **{castka} Kč**.\n*(Po zaplacení chvíli potrvá, než banka platbu zpracuje a připíše vám ji do žebříčku).* ",
        file=soubor,
        ephemeral=True
    )

@bot.tree.command(name="zebricek_vse", description="Zobrazí historicky největší dárce (síň slávy).")
async def zebricek_vse(interaction: discord.Interaction):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    # Jednoduše sečte všechny platby bez omezení času
    c.execute('''
        SELECT discord_id, SUM(castka) as celkem 
        FROM platby 
        GROUP BY discord_id 
        ORDER BY celkem DESC 
        LIMIT 10
    ''')
    top_darci = c.fetchall()
    conn.close()

    if not top_darci:
        await interaction.response.send_message("📭 Zatím nemáme žádné dárce.", ephemeral=True)
        return

    zprava = "🏆 **HISTORICKÁ SÍŇ SLÁVY (Celkem)** 🏆\n\n"
    for i, (discord_id, celkem) in enumerate(top_darci, 1):
        zprava += f"**{i}.** <@{discord_id}> — **{celkem:,.0f} Kč**\n"

    embed = discord.Embed(description=zprava, color=discord.Color.gold())
    await interaction.response.send_message(embed=embed)


@bot.tree.command(name="zebricek_tyden", description="Zobrazí největší dárce za tento kalendářní týden.")
async def zebricek_tyden(interaction: discord.Interaction):
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    # Omezí sčítání pouze na platby, jejichž číslo týdne a roku odpovídá dnešku
    c.execute('''
        SELECT discord_id, SUM(castka) as celkem 
        FROM platby 
        WHERE strftime('%Y-%W', datum) = strftime('%Y-%W', 'now')
        GROUP BY discord_id 
        ORDER BY celkem DESC 
        LIMIT 10
    ''')
    top_darci = c.fetchall()
    conn.close()

    if not top_darci:
        await interaction.response.send_message("📭 Tento týden zatím nikdo nepřispěl. Buď první! 💙", ephemeral=True)
        return

    zprava = "🔥 **TÝDENNÍ ŽEBŘÍČEK DÁRCŮ** 🔥\n*(Nuluje se automaticky každé pondělí)*\n\n"
    for i, (discord_id, celkem) in enumerate(top_darci, 1):
        zprava += f"**{i}.** <@{discord_id}> — **{celkem:,.0f} Kč**\n"

    embed = discord.Embed(description=zprava, color=discord.Color.orange())
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="pridej_dar", description="[ADMIN] Manuálně přidá uživateli peníze do žebříčku a fondu.")
@app_commands.describe(uzivatel="Komu peníze přičíst?", castka="Kolik Kč přidal?")
async def pridej_dar(interaction: discord.Interaction, uzivatel: discord.Member, castka: int):
    # Ochrana: Příkaz může použít pouze administrátor serveru
    if not interaction.permissions.administrator:
        await interaction.response.send_message("❌ K tomuto příkazu nemáš přístup.", ephemeral=True)
        return
        
    discord_id = str(uzivatel.id)
    
    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
# ... (začátek vašeho příkazu pridej_dar zůstává stejný)

    # Zápis do databáze
    c.execute('INSERT OR IGNORE INTO darci (discord_id) VALUES (?)', (discord_id,))
    c.execute('INSERT INTO platby (discord_id, castka) VALUES (?, ?)', (discord_id, castka))
    
    # 💡 NOVÝ ŘÁDEK: Okamžité přičtení manuální částky do týdenního fondu
    c.execute('UPDATE tydenni_fond SET vybrano_tento_tyden = vybrano_tento_tyden + ? WHERE id = 1', (castka,))
    
    # 1. NEJPRVE uložíme změny a zavřeme databázi
    conn.commit()
    conn.close()
    
    # 2. AŽ POTOM řešíme Discord a přidělování rolí
    role = interaction.guild.get_role(ID_ROLE_DARCE)
    if role and role not in uzivatel.roles:
        try:
            await uzivatel.add_roles(role)
        except discord.Forbidden:
            print(f"⚠️ CHYBA: Bot nemá práva dát roli uživateli {uzivatel.name}.")
            
    # 3. Nakonec odešleme zprávu adminovi
    await interaction.response.send_message(
        f"✅ Administrátor úspěšně připsal **{castka} Kč** uživateli {uzivatel.mention} a přidělil mu roli.",
        ephemeral=True
    )
    
class Hlasovani(discord.ui.View):
    def __init__(self, seznam_cilu):
        super().__init__(timeout=None)
        self.hlasovali = set()
        self.seznam_cilu = seznam_cilu
        
        # 💡 Paměť pro počítání hlasů. Začne s nulami u každého cíle.
        self.vysledky = {cil.get("title", "Neznámý"): 0 for cil in seznam_cilu}
        
        barvy = [discord.ButtonStyle.primary, discord.ButtonStyle.success, discord.ButtonStyle.danger, discord.ButtonStyle.secondary]
        
        for i, cil in enumerate(seznam_cilu):
            nazev_cile = cil.get("title", f"Cíl {i+1}")
            barva = barvy[i % len(barvy)]
            
            tlacitko = discord.ui.Button(label=nazev_cile, style=barva, custom_id=f"cil_{i}")
            tlacitko.callback = self.vytvor_callback(nazev_cile)
            self.add_item(tlacitko)

    # 💡 Tato funkce postaví celou zprávu a vypočítá procenta i vizuální grafiku
    def vygeneruj_embed(self):
        celkem_hlasu = sum(self.vysledky.values())
        
        embed = discord.Embed(
            title="🗳️ Hlasování o novém cíli!",
            description="Týden se chýlí ke konci a je čas rozhodnout, kam pošleme vybrané peníze. Prostudujte si možnosti a klikněte na jedno z tlačítek dole.\n",
            color=discord.Color.blue()
        )
        
        for cil in self.seznam_cilu:
            nazev = cil.get("title", "Neznámý")
            popis = cil.get("description", "Bez popisu")
            hlasy = self.vysledky[nazev]
            
            # Výpočet procent (s ochranou proti dělení nulou na začátku)
            procenta = (hlasy / celkem_hlasu * 100) if celkem_hlasu > 0 else 0
            
            # Vykreslení lišty (10 kostiček celkem)
            plne_kosticky = int(procenta // 10)
            grafika = "🟩" * plne_kosticky + "⬜" * (10 - plne_kosticky)
            
            # Poskládáme nadpis s procenty a pod něj dáme popis s grafikou
            embed.add_field(
                name=f"🔹 {nazev} — {hlasy} hlasů ({procenta:.1f}%)", 
                value=f"{popis}\n{grafika}", 
                inline=False
            )
            
        return embed

    def vytvor_callback(self, volba):
        async def callback(interaction: discord.Interaction):
            if not self.je_darce(interaction.user.id):
                await interaction.response.send_message("❌ Hlasovat mohou pouze uživatelé, kteří se finančně zapojili.", ephemeral=True)
                return
            
            if interaction.user.id in self.hlasovali:
                await interaction.response.send_message("⚠️ Už jsi hlasoval! Každý dárce má jen jeden hlas.", ephemeral=True)
                return
                
            # 1. Zaznamenáme hlas do paměti
            self.hlasovali.add(interaction.user.id)
            self.vysledky[volba] += 1
            
            # 2. 💡 Okamžitě necháme vygenerovat novou zprávu s novými procenty a upravíme ji v chatu
            novy_embed = self.vygeneruj_embed()
            await interaction.message.edit(embed=novy_embed)
            
            # 3. Potvrdíme tajně uživateli, že se hlas uložil
            await interaction.response.send_message(f"✅ Tvůj tajný hlas pro **{volba}** byl úspěšně zaznamenán!", ephemeral=True)
            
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
        await interaction.response.send_message("❌ Na toto nemáš práva.", ephemeral=True)
        return
        
    cesta_k_jsonu = os.path.join(BASE_DIR, 'cile.json')
    try:
        with open(cesta_k_jsonu, 'r', encoding='utf-8') as f:
            data = json.load(f)
            seznam_cilu = data.get("cile", [])
    except FileNotFoundError:
        await interaction.response.send_message("❌ Soubor cile.json chybí!", ephemeral=True)
        return
        
    # Nyní jen vytvoříme třídu a necháme ji vygenerovat tu startovní zprávu s 0 %
    hlasovaci_panel = Hlasovani(seznam_cilu)
    pocatecni_embed = hlasovaci_panel.vygeneruj_embed()
    
    await interaction.response.send_message(embed=pocatecni_embed, view=hlasovaci_panel)

@bot.tree.command(name="uzavri_anketu", description="[ADMIN] Sobota: Vyhlásí vítěze ankety, ale výběr peněz běží dál.")
@app_commands.describe(vitez="Který cíl vyhrál v hlasování?")
async def uzavri_anketu(interaction: discord.Interaction, vitez: str):
    if not interaction.permissions.administrator:
        await interaction.response.send_message("❌ Na toto nemáš práva.", ephemeral=True)
        return

    embed = discord.Embed(
        title="🛑 Hlasování ukončeno!",
        description=f"Anketa je oficiálně uzavřena!\n\n👑 Vítězným cílem pro tento týden se stává: **{vitez}**",
        color=discord.Color.orange()
    )
    await interaction.response.send_message(content="@everyone", embed=embed)


@bot.tree.command(name="uzavri_vyber", description="[ADMIN] Neděle: Ukončí výběr peněz pro vítěze a vynuluje týdenní fond.")
async def uzavri_vyber(interaction: discord.Interaction):
    if not interaction.permissions.administrator:
        await interaction.response.send_message("❌ Na toto nemáš práva.", ephemeral=True)
        return

    conn = sqlite3.connect(DB_PATH)
    c = conn.cursor()
    
    # Zjištění finální částky
    c.execute('SELECT vybrano_tento_tyden FROM tydenni_fond WHERE id = 1')
    vysledek = c.fetchone()
    fond = vysledek[0] if vysledek else 0
    
    # Vynulování pro další týden
    c.execute('UPDATE tydenni_fond SET vybrano_tento_tyden = 0 WHERE id = 1')
    conn.commit()
    conn.close()

    embed = discord.Embed(
        title="🏁 Konec charitativního týdne!",
        description=f"Výběr peněz pro tento týden je u konce.\n\nSpolečně jsme pro vítězný cíl vybrali fantastických **{fond:,.0f} Kč**! 💙\n\nČástka bude v nejbližší době odeslána na transparentní účet organizace. Týdenní fond byl právě vynulován a my můžeme začít vybírat nanovo. Obrovské díky všem štědrým dárcům!",
        color=discord.Color.gold()
    )
    
    await interaction.response.send_message(content="@everyone", embed=embed)

# Spuštění
bot.run(DISCORD_TOKEN)
