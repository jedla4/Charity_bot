======================================================
CHARITA BOT (Discord Bot)
======================================================

1. O PROJEKTU
Tento projekt je plně automatizovaný Discord bot. Jeho hlavním účelem je správa transparentního charitativního fondu. Bot samostatně komunikuje s bankou (Fio API), zapisuje dary do relační databáze, přiděluje dárcům role na serveru a umožňuje jim demokraticky hlasovat o tom, kam se vybrané peníze na konci týdne pošlou.

2. HLAVNÍ FUNKCE
- Integrace s Fio bankou: Každé 3 minuty stahuje přes API nové transakce.
- Automatické rozpoznání: Přečte Discord ID ze zprávy pro příjemce a spáruje platbu.
- Hot-Reload Textů: Veškeré texty bot načítá dynamicky ze souboru zpravy.json, lze je tedy měnit za běhu bez restartu.
- Generování QR kódů: Vytváří bankovní QR kódy ve formátu SPAYD (do virtuální paměti, nezahlcuje disk).
- Interaktivní ankety: Generování tlačítek pro hlasování s živým výpočtem procent. Hlasovat mohou pouze oveření dárci (1 uživatel = 1 hlas).
- Relační databáze: Uchovává historii plateb (včetně data), počítá týdenní fond a generuje historické i týdenní žebříčky štědrosti.

3. STRUKTURA SOUBORŮ
/bot.py         - Hlavní logika aplikace a zdrojový kód bota.
/charita.db     - SQLite databáze (vytvoří se sama při prvním spuštění).
/cile.json      - Seznam možností do ankety. Lze upravovat ručně.
/zpravy.json    - Všechny texty a hlášky bota. Podporuje Hot-Reload (změna za běhu).
/.env           - Skrytý soubor s konfigurací a tajnými klíči (Tokeny, ID kanálu, IBAN). Ignorován Gitem!

4. PŘÍKAZY PRO BĚŽNÉ UŽIVATELE
/prispet        - Vygeneruje osobní bankovní QR kód s ID uživatele.
/zebricek_tyden - Zobrazí Top 10 dárců v aktuálním kalendářním týdnu.
/zebricek_vse   - Zobrazí celkovou historickou Síň slávy (Top 10).

5. PŘÍKAZY PRO ADMINISTRÁTORY
/anketa         - Otevře interaktivní hlasování z možností v cile.json.
/uzavri_anketu  - Sobota: Vyhlásí vítěze ankety, ale nechá běžet sběr peněz.
/uzavri_vyber   - Neděle: Slavnostně uzavře týden, vypíše částku a vynuluje týdenní fond.
/pridej_dar     - Manuální připsání částky vybranému uživateli, přidá peníze do fondu a nasadí roli.

6. NASAZENÍ NA LINUX SERVER (Ubuntu/Oracle)

KROK A: Příprava prostředí
1. Stáhněte kód z repozitáře: git clone <odkaz_na_repozitar>
2. Přejděte do složky: cd <nazev_slozky>
3. Vytvořte virtuální prostředí: python3 -m venv venv
4. Aktivujte ho: source venv/bin/activate
5. Nainstalujte knihovny: pip install discord.py qrcode pillow requests python-dotenv

KROK B: Konfigurace
Vytvořte soubor .env (např. nano .env) a vyplňte jej:
DISCORD_TOKEN=vas_discord_token
FIO_TOKEN=vas_fio_token
ID_SERVERU=123456789
ID_OZNAMOVACIHO_KANALU=123456789
ID_ROLE_DARCE=123456789
IBAN=CZ0000000000000000000000

KROK C: Spuštění na pozadí (pomocí 'screen')
1. Vytvořte okno na pozadí: screen -S charita
2. Aktivujte v něm venv: source venv/bin/activate
3. Spusťte bota: python bot.py
4. Odejte z okna (Detach): Stiskněte Ctrl+A a následně D.
Bot nyní běží na pozadí serveru.

7. BĚŽNÁ ÚDRŽBA
- Úprava textů: Upravte 'zpravy.json', uložte. Projeví se okamžitě při další zprávě.
- Úprava ankety: Upravte 'cile.json', uložte. Projeví se při dalším zavolání /anketa.
- Zastavení bota: 
  1. Otevřete okno: screen -r charita
  2. Ukončete skript: Ctrl + C
  3. Zavřete okno: napište 'exit' a potvrďte Enterem.
======================================================