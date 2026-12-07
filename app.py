import os, threading, asyncio, sqlite3, secrets, re, time
from datetime import datetime, timezone, timedelta
import discord, aiohttp
from discord.ext import commands, tasks
from discord import app_commands
from flask import Flask, request, session, redirect, render_template_string
from waitress import serve
TOKEN=os.environ["DISCORD_TOKEN"]
ADMIN=os.environ["ADMIN_USERNAME"]; PASSWORD=os.environ["ADMIN_PASSWORD"]; SECRET=os.environ["FLASK_SECRET_KEY"]
AI_KEY=os.getenv("OPENAI_API_KEY",""); PLACE=os.getenv("ROBLOX_PLACE_ID","")
db=sqlite3.connect("bot.db",check_same_thread=False); db.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY,v TEXT)"); db.execute("CREATE TABLE IF NOT EXISTS verify(uid TEXT PRIMARY KEY,rid TEXT,name TEXT,code TEXT)"); db.execute("CREATE TABLE IF NOT EXISTS counts(gid TEXT PRIMARY KEY,n INTEGER,last TEXT,best INTEGER)"); db.commit()
def cfg(k):
 r=db.execute("SELECT v FROM settings WHERE k=?",(k,)).fetchone()
 if r and r[0]: return r[0]
 defaults={"announcement_channel":"1579195192626512015"}
 return defaults.get(k,"")
def put(k,v): db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)",(k,v)); db.commit()
intents=discord.Intents.default(); intents.members=True; intents.message_content=True
bot=commands.Bot(command_prefix="!",intents=intents); loop=None
async def roblox(name):
 async with aiohttp.ClientSession() as s:
  async with s.post("https://users.roblox.com/v1/usernames/users",json={"usernames":[name]}) as r: data=await r.json()
  if not data.get("data"): return None
  uid=data["data"][0]["id"]
  async with s.get(f"https://users.roblox.com/v1/users/{uid}") as r: return await r.json()
async def game_info():
 if not PLACE:return "Nicht konfiguriert",0
 async with aiohttp.ClientSession() as session:
  async with session.get("https://apis.roblox.com/universes/v1/places/"+PLACE+"/universe") as response:
   if response.status!=200:return "Unbekannt",0
   universe=(await response.json()).get("universeId")
  if not universe:return "Unbekannt",0
  async with session.get("https://games.roblox.com/v1/games?universeIds="+str(universe)) as response:
   if response.status!=200:return "Unbekannt",0
   data=await response.json()
  game=data.get("data",[{}])[0]
  return ("Online",int(game.get("playing",0))) if game else ("Unbekannt",0)
async def answer(q):
 if not AI_KEY:
  low=q.lower()
  if any(x in low for x in ["verify","verifizierung","roblox"]): return "Bei der Roblox-Verifizierung: Nutze zuerst /verify mit deinem Roblox-Nutzernamen. Trage den angezeigten RLP-Code in deine öffentliche Roblox-Profilbeschreibung ein und nutze danach /verifycheck. Prüfe auch, ob die Verifizierungsrolle im Discord unter der Bot-Rolle steht."
  if any(x in low for x in ["ticket","support","hilfe"]): return "Nutze /ticketpanel und wähle danach Support. Das Team kann dir dann privat helfen."
  if any(x in low for x in ["bewerb","aufnahme","team"]): return "Für eine Team- oder RP-Bewerbung nutze das Bewerbungs-Panel im Server."
  return "Der KI-Dienst ist noch nicht verbunden (OPENAI_API_KEY fehlt). Du kannst trotzdem /ticketpanel für persönliche Hilfe nutzen. Häufige Hilfe: /verify für Roblox-Verifizierung, /serverstatus für den Spielstatus und /dienstnummer für deine RP-Dienstnummer."
 headers={"Authorization":"Bearer "+AI_KEY,"Content-Type":"application/json"}
 body={"model":"gpt-4o-mini","messages":[{"role":"system","content":"Du bist deutschsprachiger Support fuer eine Roblox-RP-Community. Erfinde keine Regeln. Frage niemals nach Passwoertern, Cookies oder Login-Codes."},{"role":"user","content":q[:2500]}]}
 async with aiohttp.ClientSession() as s:
  async with s.post("https://api.openai.com/v1/chat/completions",headers=headers,json=body) as r:
   if r.status!=200:return "KI gerade nicht erreichbar."
   return (await r.json())["choices"][0]["message"]["content"][:1800]
class TicketClose(discord.ui.View):
 def __init__(self):super().__init__(timeout=None)
 @discord.ui.button(label="Ticket schliessen",style=discord.ButtonStyle.danger,custom_id="rlp:ticket_close")
 async def close(self,i,b):
  owner=int(i.channel.topic.split(":")[1]) if i.channel.topic and (i.channel.topic.startswith("owner:") or i.channel.topic.startswith("admin-owner:") or i.channel.topic.startswith("application-owner:")) else 0
  support=i.guild.get_role(int(cfg("support_role") or 0)) if cfg("support_role") else None
  allowed=i.user.id==owner or i.user.guild_permissions.manage_channels or (support and support in i.user.roles)
  if not allowed:return await i.response.send_message("Keine Berechtigung.",ephemeral=True)
  await i.response.send_message("Ticket wird geschlossen.")
  await asyncio.sleep(2);await i.channel.delete()
class Ticket(discord.ui.View):
 def __init__(self):super().__init__(timeout=None)
 @discord.ui.button(label="Ticket erstellen",style=discord.ButtonStyle.primary,custom_id="rlp:ticket")
 async def create(self,i,b):
  support=i.guild.get_role(int(cfg("support_role") or 0)) if cfg("support_role") else None
  category=i.guild.get_channel(int(cfg("ticket_category") or 0)) if cfg("ticket_category") else None
  overwrites={i.guild.default_role:discord.PermissionOverwrite(view_channel=False),i.user:discord.PermissionOverwrite(view_channel=True,send_messages=True),i.guild.me:discord.PermissionOverwrite(view_channel=True,send_messages=True)}
  if support:overwrites[support]=discord.PermissionOverwrite(view_channel=True,send_messages=True)
  ch=await i.guild.create_text_channel("ticket-"+i.user.name.lower().replace(" ","-")[:20],category=category if isinstance(category,discord.CategoryChannel) else None,overwrites=overwrites,topic="owner:"+str(i.user.id))
  await ch.send(f"{i.user.mention} **Support-Ticket**\nBeschreibe dein Anliegen. Das Team hilft dir bald.",view=TicketClose())
  await i.response.send_message("Ticket erstellt: "+ch.mention,ephemeral=True)
@bot.event
async def on_ready():
 global loop; loop=asyncio.get_running_loop(); bot.add_view(Ticket()); bot.add_view(TicketClose()); bot.add_view(TicketPanel())
 if not getattr(bot,"synced",False): await bot.tree.sync(); bot.synced=True
 print("Bot online",bot.user)
 if not status_update.is_running(): status_update.start()
 if not rlp_watch_update.is_running() and PLACE and db.execute("SELECT 1 FROM lunar_watch_messages LIMIT 1").fetchone(): rlp_watch_update.start()
@tasks.loop(minutes=2)
async def status_update():
 ch=bot.get_channel(int(cfg("status_channel") or 0)) if cfg("status_channel") else None
 if isinstance(ch,discord.VoiceChannel) and PLACE:
  try:
   state,players=await game_info(); name="🎮 Roblox: "+state+" | "+str(players)+" Spieler"
   if ch.name!=name[:95]:await ch.edit(name=name[:95])
  except Exception as error:print("Statusfehler",error)
# Automatische Roblox-Serverüberwachung für RLP RP
db.execute("CREATE TABLE IF NOT EXISTS lunar_watch_messages(gid TEXT PRIMARY KEY, channel_id TEXT NOT NULL, message_id TEXT NOT NULL)")
db.commit()

async def fetch_public_servers():
    if not PLACE:
        return []
    url = f"https://games.roblox.com/v1/games/{PLACE}/servers/Public?sortOrder=Asc&limit=10"
    async with aiohttp.ClientSession() as session:
        async with session.get(url) as response:
            if response.status != 200:
                return []
            payload = await response.json()
    return payload.get("data", [])

def rlp_status_embed(servers):
    total = sum(int(server.get("playing", 0)) for server in servers)
    capacity = sum(int(server.get("maxPlayers", 0)) for server in servers)
    embed = discord.Embed(
        title="🚓 RLP RP – Roblox-Serverstatus",
        description=f"**Öffentliche Server gefunden:** {len(servers)}\n**Spieler in den angezeigten Servern:** {total}/{capacity}",
        color=discord.Color.blurple(),
        timestamp=datetime.now(timezone.utc)
    )
    if not servers:
        embed.add_field(name="Status", value="Keine öffentlichen Serverdaten verfügbar. Prüfe die ROBLOX_PLACE_ID und die Roblox-Schnittstelle.", inline=False)
    for index, server in enumerate(servers[:10], 1):
        playing = int(server.get("playing", 0))
        maximum = int(server.get("maxPlayers", 0))
        embed.add_field(
            name=f"Server {index} · {'🟢' if playing else '⚪'}",
            value=f"**Spieler:** {playing}/{maximum}\n**Server-ID:** `{str(server.get('id', 'unbekannt'))[:32]}`",
            inline=True
        )
    embed.set_footer(text="Automatische Aktualisierung alle 2 Minuten · Öffentliche Roblox-Daten")
    return embed

@tasks.loop(minutes=2)
async def rlp_watch_update():
    if not PLACE:
        return
    try:
        servers = await fetch_public_servers()
        embed = rlp_status_embed(servers)
        rows = db.execute("SELECT gid,channel_id,message_id FROM lunar_watch_messages").fetchall()
        for gid, channel_id, message_id in rows:
            channel = bot.get_channel(int(channel_id))
            if channel is None:
                continue
            try:
                message = await channel.fetch_message(int(message_id))
                await message.edit(embed=embed)
            except (discord.NotFound, discord.Forbidden, discord.HTTPException) as error:
                print("RLP RP Statusnachricht konnte nicht aktualisiert werden:", repr(error))
    except Exception as error:
        print("RLP RP Überwachungsfehler:", repr(error))

@bot.tree.command(name="rlp-rp-server-setup", description="Erstellt die automatische RLP RP-Serveranzeige")
@app_commands.checks.has_permissions(manage_guild=True)
async def rlp_server_setup(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Discord-Server verfügbar.", ephemeral=True)
    if not PLACE:
        return await interaction.response.send_message("Die Roblox Place-ID fehlt. Bitte ROBLOX_PLACE_ID im Hosting eintragen.", ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        channel = discord.utils.get(interaction.guild.text_channels, name="rlp-rp-serverstatus")
        if channel is None:
            channel = await interaction.guild.create_text_channel("rlp-rp-serverstatus", reason="RLP RP Serverstatus")
        servers = await fetch_public_servers()
        message = await channel.send(embed=rlp_status_embed(servers))
        db.execute("INSERT OR REPLACE INTO lunar_watch_messages VALUES(?,?,?)",
                   (str(interaction.guild.id), str(channel.id), str(message.id)))
        db.commit()
        if not rlp_watch_update.is_running():
            rlp_watch_update.start()
        await interaction.followup.send(f"Fertig! Die automatische Serveranzeige ist in {channel.mention}. Sie wird alle 2 Minuten aktualisiert.", ephemeral=True)
    except discord.Forbidden:
        await interaction.followup.send("Mir fehlen die Rechte zum Erstellen eines Kanals oder zum Senden von Nachrichten.", ephemeral=True)

@bot.event
async def on_message(m):
 if m.guild and m.author.bot and bot.user and m.author.id != bot.user.id:
  protected_channel = cfg("bot_ban_channel_" + str(m.guild.id))
  if protected_channel and m.channel.id == int(protected_channel):
   try:
    await m.guild.ban(m.author, reason="RLP RP Bot-Schutz: Bot-Account hat im geschuetzten Chat geschrieben.")
    print("Bot-Account dauerhaft gebannt:", m.author, "Server:", m.guild.id)
   except discord.Forbidden:
    print("Bot-Schutz: Keine Berechtigung oder Rollen-Hierarchie verhindert Bann fuer", m.author)
   except discord.HTTPException as error:
    print("Bot-Schutz Bann fehlgeschlagen:", repr(error))
   return
 if m.author.bot:return
 if m.guild and cfg("anticheat_enabled_" + str(m.guild.id)) == "1" and isinstance(m.author, discord.Member):
  if not (m.author.guild_permissions.administrator or m.author.guild_permissions.manage_messages or m.author.guild_permissions.moderate_members):
   now = time.monotonic()
   key = (m.guild.id, m.author.id)
   recent = [stamp for stamp in anticheat_messages.get(key, []) if now - stamp < 8]
   recent.append(now)
   anticheat_messages[key] = recent
   reason = "Spam: mehr als 5 Nachrichten in 8 Sekunden" if len(recent) >= 6 else ("Mention-Spam: mindestens 6 Erwähnungen" if len(m.mentions) >= 6 else "")
   if reason:
    try:
     await m.delete()
     await m.author.timeout(datetime.now(timezone.utc) + timedelta(minutes=5), reason="RLP RP Anti-Spam: " + reason)
     await send_security_log(m.guild, f"🛡️ **Anti-Spam ausgelöst**\\nMitglied: {m.author.mention}\\nKanal: {m.channel.mention}\\nGrund: {reason}\\nMaßnahme: Nachricht gelöscht, 5 Minuten Timeout.")
    except discord.Forbidden:
     print("Anti-Spam: Fehlende Rechte zum Löschen oder Timeout.")
    except discord.HTTPException as error:
     print("Anti-Spam Fehler:", repr(error))
    anticheat_messages.pop(key, None)
    return
 if cfg("counting_channel") and m.channel.id==int(cfg("counting_channel")) and m.content.strip().isdigit():
  number=int(m.content.strip()); row=db.execute("SELECT n,last,best FROM counts WHERE gid=?",(str(m.guild.id),)).fetchone()
  current,last,best=(row[0],row[1],row[2]) if row else (0,"",0)
  if str(m.author.id)==str(last) or number!=current+1:await m.add_reaction("❌");return
  current+=1;best=max(best,current);db.execute("INSERT OR REPLACE INTO counts VALUES(?,?,?,?)",(str(m.guild.id),current,str(m.author.id),best));db.commit();await m.add_reaction("✅");return
 if AI_KEY and cfg("ai_channel") and m.channel.id==int(cfg("ai_channel")):
  async with m.channel.typing():reply=await answer(m.content)
  await m.reply(reply,mention_author=False)
@bot.tree.command(name="bot-schutz-setup", description="Richtet den Chat ein, in dem fremde Bot-Accounts automatisch gebannt werden")
@app_commands.checks.has_permissions(manage_guild=True)
async def bot_schutz_setup(interaction: discord.Interaction):
 if not interaction.guild:
  return await interaction.response.send_message("Nur auf einem Discord-Server verfuegbar.", ephemeral=True)
 me = interaction.guild.me
 if not me or not me.guild_permissions.ban_members:
  return await interaction.response.send_message("Mir fehlt die Berechtigung Mitglieder bannen. Aktiviere sie in den Bot-Rollenrechten.", ephemeral=True)
 await interaction.response.defer(ephemeral=True)
 try:
  channel = discord.utils.get(interaction.guild.text_channels, name="bot-schutz")
  if channel is None:
   channel = await interaction.guild.create_text_channel("bot-schutz", reason="RLP RP Bot-Schutz")
  put("bot_ban_channel_" + str(interaction.guild.id), str(channel.id))
  await channel.send("**RLP RP – Bot-Schutz aktiviert**\\nFremde Bot-Accounts, die hier schreiben, werden automatisch dauerhaft vom Discord-Server gebannt. Normale Mitglieder und dieser RLP RP Bot sind ausgenommen.")
  await interaction.followup.send(f"Fertig! Der Bot-Schutz ist in {channel.mention} aktiv.", ephemeral=True)
 except discord.Forbidden:
  await interaction.followup.send("Mir fehlen Rechte zum Erstellen des Kanals oder Senden von Nachrichten.", ephemeral=True)

anticheat_messages = {}

@bot.tree.command(name="anticheat-setup", description="Aktiviert den Anti-Spam-Schutz für diesen Discord-Server")
@app_commands.checks.has_permissions(manage_guild=True)
async def anticheat_setup(interaction: discord.Interaction):
 if not interaction.guild:
  return await interaction.response.send_message("Nur auf einem Server verfügbar.", ephemeral=True)
 me = interaction.guild.me
 if not me or not me.guild_permissions.manage_messages or not me.guild_permissions.moderate_members:
  return await interaction.response.send_message("Ich brauche die Rechte Nachrichten verwalten und Mitglieder moderieren (Timeout).", ephemeral=True)
 await interaction.response.defer(ephemeral=True)
 try:
  channel = discord.utils.get(interaction.guild.text_channels, name="rlp-sicherheitslog")
  if channel is None:
   channel = await interaction.guild.create_text_channel("rlp-sicherheitslog", reason="RLP RP Anti-Spam Sicherheitsprotokoll")
  put("security_log_channel", str(channel.id))
  put("anticheat_enabled_" + str(interaction.guild.id), "1")
  await channel.send("🛡️ **RLP RP Anti-Spam ist aktiv.** Hier werden erkannte Spam-Maßnahmen protokolliert.")
  await interaction.followup.send("Anti-Spam aktiviert! Mehr als 5 Nachrichten in 8 Sekunden oder mindestens 6 Erwähnungen lösen das Löschen der Nachricht und einen 5-Minuten-Timeout aus. Admins und Moderatoren sind ausgenommen.", ephemeral=True)
 except discord.Forbidden:
  await interaction.followup.send("Mir fehlen Rechte zum Erstellen des Sicherheitskanals.", ephemeral=True)

@bot.tree.command(name="anticheat-aus", description="Deaktiviert den automatischen Anti-Spam-Schutz")
@app_commands.checks.has_permissions(manage_guild=True)
async def anticheat_aus(interaction: discord.Interaction):
 if not interaction.guild:
  return await interaction.response.send_message("Nur auf einem Server verfügbar.", ephemeral=True)
 put("anticheat_enabled_" + str(interaction.guild.id), "0")
 await interaction.response.send_message("Anti-Spam wurde deaktiviert. Der Sicherheitskanal bleibt unverändert.", ephemeral=True)

@bot.event
async def on_member_join(m):
 ensure_wallet(m.guild.id,m.id)
 ch=m.guild.get_channel(int(cfg("welcome_channel") or 0)) if cfg("welcome_channel") else None
 if ch:
  text=cfg("welcome_text") or "Willkommen {user} auf {server}!"
  await ch.send(text.replace("{user}",m.mention).replace("{server}",m.guild.name))
@bot.tree.command(name="verify",description="Roblox-Profil verifizieren")
async def verify(i:discord.Interaction,username:str):
 await i.response.defer(ephemeral=True)
 try: p=await roblox(username)
 except Exception as e:
  print("Verify Roblox API Fehler:",repr(e)); return await i.followup.send("Roblox konnte gerade nicht erreicht werden. Bitte versuche es in einer Minute erneut.",ephemeral=True)
 if not p:return await i.followup.send("Roblox-Nutzer nicht gefunden.",ephemeral=True)
 code="RLP-"+secrets.token_hex(4).upper(); db.execute("INSERT OR REPLACE INTO verify VALUES(?,?,?,?)",(str(i.user.id),str(p["id"]),p["name"],code));db.commit()
 profile_id=p["id"]; await i.followup.send("Fuege "+code+" in deine oeffentliche Roblox-Profilbeschreibung ein: https://www.roblox.com/users/"+str(profile_id)+"/profile. Danach /verifycheck nutzen. Niemals Passwort oder Cookie teilen.",ephemeral=True)
@bot.tree.command(name="verifycheck",description="Roblox-Code pruefen")
async def verifycheck(i:discord.Interaction):
 await i.response.defer(ephemeral=True)
 if not i.guild:return await i.followup.send("Dieser Befehl funktioniert nur auf einem Discord-Server.",ephemeral=True)
 row=db.execute("SELECT rid,name,code FROM verify WHERE uid=?",(str(i.user.id),)).fetchone()
 if not row:return await i.followup.send("Zuerst /verify nutzen.",ephemeral=True)
 try: p=await roblox(row[1])
 except Exception as e:
  print("Verifycheck Roblox API Fehler:",repr(e)); return await i.followup.send("Roblox konnte gerade nicht erreicht werden. Bitte später erneut versuchen.",ephemeral=True)
 if not p or str(p["id"])!=row[0] or row[2] not in (p.get("description") or ""):return await i.followup.send("Code noch nicht gefunden. Prüfe, ob er exakt in deiner öffentlichen Profilbeschreibung steht, und versuche es erneut.",ephemeral=True)
 role=i.guild.get_role(int(cfg("verified_role") or 0)) if cfg("verified_role") else None
 if not role:return await i.followup.send("Verifizierungsrolle im Dashboard einstellen.",ephemeral=True)
 if role >= i.guild.me.top_role:return await i.followup.send("Die Verifizierungsrolle muss in den Servereinstellungen unter die höchste Bot-Rolle verschoben werden.",ephemeral=True)
 try: await i.user.add_roles(role,reason="Roblox-Verifizierung")
 except discord.Forbidden:return await i.followup.send("Discord verweigert die Rollenzuweisung. Prüfe die Bot-Berechtigung Rollen verwalten und die Rollenreihenfolge.",ephemeral=True)
 db.execute("DELETE FROM verify WHERE uid=?",(str(i.user.id),));db.commit()
 await i.followup.send("Erfolgreich verifiziert!",ephemeral=True)
@bot.tree.command(name="ticketpanel",description="Ticket-Panel senden")
@app_commands.checks.has_permissions(manage_guild=True)
async def ticketpanel(i:discord.Interaction):
 await i.channel.send("RLP RP – Support & Bewerbungen. Wähle eine Option:",view=TicketPanel());await i.response.send_message("Panel gesendet.",ephemeral=True)
@bot.tree.command(name="ask",description="Support-Assistent fragen")
async def ask(i:discord.Interaction,frage:str):
 await i.response.defer(ephemeral=True)
 try: result=await answer(frage)
 except Exception as e:
  print("Ask Fehler:",repr(e)); result="Der Ass ist gerade nicht erreichbar. Bitte nutze /ticketpanel, damit dir das Team helfen kann."
 await i.followup.send(result[:1900],ephemeral=True)
@bot.tree.command(name="serverstatus",description="Roblox-Spielstatus anzeigen")
async def serverstatus(i:discord.Interaction):
 state,players=await game_info()
 await i.response.send_message("Roblox-Spiel: **"+state+"** | Spieler: **"+str(players)+"**",ephemeral=True)
web=Flask(__name__);web.secret_key=SECRET;web.config["SESSION_COOKIE_HTTPONLY"]=True;web.config["SESSION_COOKIE_SECURE"]=True
PAGE="""<!doctype html>
<html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>RLP RP | Admin</title>
<style>
:root{color-scheme:dark;--bg:#090d18;--panel:#111a2b;--panel2:#172238;--line:#263550;--muted:#9aabc5;--text:#edf3ff;--accent:#6d8cff;--accent2:#35d5c2}
*{box-sizing:border-box}body{margin:0;background:radial-gradient(ellipse at 15% 0%,#1b2b50 0,transparent 42%),var(--bg);color:var(--text);font:15px/1.5 Inter,system-ui,Segoe UI,sans-serif}
.wrap{max-width:1050px;margin:0 auto;padding:32px 20px 60px}.top{display:flex;align-items:center;justify-content:space-between;gap:16px;margin-bottom:26px}
.brand{display:flex;align-items:center;gap:14px}.logo{width:46px;height:46px;border-radius:14px;background:linear-gradient(135deg,var(--accent),#8d5cff);display:grid;place-items:center;font-weight:900;font-size:19px;box-shadow:0 8px 30px #526eff40}
h1{font-size:25px;margin:0;letter-spacing:-.5px}.sub{color:var(--muted);margin:3px 0 0}.pill{border:1px solid #285c5c;background:#123333;color:#7ce6d7;border-radius:999px;padding:7px 12px;font-size:12px}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:18px}.card{background:linear-gradient(160deg,#152139,#101827);border:1px solid var(--line);border-radius:18px;padding:22px;box-shadow:0 14px 40px #0003}.wide{grid-column:1/-1}.card h2{font-size:16px;margin:0 0 5px}.hint{color:var(--muted);font-size:13px;margin:0 0 17px}
.fields{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px}.field label{display:block;color:#bdcbe0;font-size:12px;margin:0 0 6px}
input,textarea{width:100%;border:1px solid #30415f;background:#0b1322;color:var(--text);border-radius:10px;padding:11px 12px;font:inherit;outline:none}
input:focus,textarea:focus{border-color:var(--accent);box-shadow:0 0 0 3px #6d8cff22}textarea{min-height:100px;resize:vertical}
.actions{display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:18px}button{border:0;border-radius:10px;background:linear-gradient(135deg,var(--accent),#755cff);color:white;padding:11px 17px;font-weight:700;font-size:14px;cursor:pointer}
a{color:#b6c5ff;text-decoration:none}.logout{border:1px solid var(--line);padding:8px 12px;border-radius:10px;color:#c5d2e8}.note{font-size:12px;color:var(--muted)}
@media(max-width:680px){.grid,.fields{grid-template-columns:1fr}.wide{grid-column:auto}.top{align-items:flex-start}.pill{display:none}.wrap{padding:22px 14px 40px}}
</style></head><body><main class="wrap">
<header class="top"><div class="brand"><div class="logo">R</div><div><h1>RLP RP Control Center</h1><p class="sub">Server-Verwaltung · Einstellungen</p></div></div><span class="pill">● PRIVATER ADMINBEREICH</span></header>
<form method="post" action="/save"><input name="csrf" value="{{csrf}}" type="hidden">
<div class="grid"><section class="card wide"><h2>Discord-Kanäle & Rollen</h2><p class="hint">Trage die numerischen IDs aus dem Discord-Entwicklermodus ein.</p><div class="fields">
{% for k in keys %}<div class="field"><label>{{k.replace('_',' ')|title}}</label><input name="{{k}}" value="{{values[k]}}" placeholder="Discord-ID"></div>{% endfor %}
</div></section>
<section class="card wide"><h2>Willkommensnachricht</h2><p class="hint">Platzhalter: {user} für die Erwähnung und {server} für den Servernamen.</p><textarea name="welcome_text">{{values.welcome_text}}</textarea></section>
<section class="card wide"><h2>Änderungen speichern</h2><p class="hint">Die Einstellungen werden direkt in der Bot-Datenbank gespeichert.</p><div class="actions"><button type="submit">Einstellungen speichern</button><a class="logout" href="/logout">Abmelden</a></div></section>
</div></form>
<section class="card" style="margin-top:18px"><h2>📣 Ankündigung veröffentlichen</h2><p class="hint">Die Nachricht wird im oben eingestellten Ankündigungskanal gepostet.</p><form method="post" action="/announce"><input name="csrf" value="{{csrf}}" type="hidden"><textarea name="text" maxlength="1800" placeholder="Deine Ankündigung …"></textarea><div class="actions"><button type="submit">Ankündigung senden</button></div></form></section>
<p class="note" style="margin-top:20px">RLP RP Bot · Zugangsdaten niemals weitergeben.</p></main></body></html>"""
@web.get("/health")
def health():return {"ok":True}
@web.route("/",methods=["GET","POST"])
def login():
 if request.method=="POST" and request.form.get("user")==ADMIN and secrets.compare_digest(request.form.get("password",""),PASSWORD):session["admin"]=True;session["csrf"]=secrets.token_hex(16);return redirect("/dashboard")
 return """<!doctype html><html lang="de"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>RLP RP Login</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:radial-gradient(ellipse at 20% 0%,#1b2b50,transparent 45%),#090d18;color:#edf3ff;font:15px system-ui}.box{width:min(390px,calc(100% - 32px));padding:30px;background:#111a2b;border:1px solid #263550;border-radius:18px;box-shadow:0 20px 60px #0006}h1{margin:0 0 6px;font-size:23px}.muted{color:#9aabc5;margin:0 0 22px}input{width:100%;box-sizing:border-box;margin:7px 0;padding:12px;border:1px solid #30415f;border-radius:10px;background:#0b1322;color:white;font:inherit}button{width:100%;margin-top:12px;padding:12px;border:0;border-radius:10px;background:linear-gradient(135deg,#6d8cff,#755cff);color:white;font-weight:700;font-size:14px}</style></head><body><form class="box" method="post"><h1>RLP RP Control Center</h1><p class="muted">Melde dich im privaten Adminbereich an.</p><input name="user" autocomplete="username" placeholder="Benutzername" required><input name="password" type="password" autocomplete="current-password" placeholder="Passwort" required><button>Einloggen</button></form></body></html>"""
@web.get("/dashboard")
def dashboard():
 if not session.get("admin"):return redirect("/")
 keys=["verified_role","support_role","ticket_category","welcome_channel","counting_channel","status_channel","announcement_channel","ai_channel","security_log_channel","duty_log_channel","job_role_polizei","job_role_feuerwehr","job_role_rettungsdienst","job_role_adac","job_role_verwaltung","job_role_crime","job_role_justiz","job_role_mechaniker"];values={k:cfg(k) for k in keys};values["welcome_text"]=cfg("welcome_text");return render_template_string(PAGE,keys=keys,values=values,csrf=session["csrf"])
@web.post("/save")
def save():
 if not session.get("admin") or request.form.get("csrf")!=session.get("csrf"):return "Forbidden",403
 for k in ["verified_role","support_role","ticket_category","welcome_channel","counting_channel","status_channel","announcement_channel","ai_channel","security_log_channel","duty_log_channel","job_role_polizei","job_role_feuerwehr","job_role_rettungsdienst","job_role_adac","job_role_verwaltung","job_role_crime","job_role_justiz","job_role_mechaniker"]:put(k,request.form.get(k,""))
 put("welcome_text",request.form.get("welcome_text","")[:500])
 return redirect("/dashboard")
@web.post("/announce")
def announce():
 if not session.get("admin") or request.form.get("csrf")!=session.get("csrf"):return "Forbidden",403
 cid=int(cfg("announcement_channel") or 0);msg=request.form.get("text","")[:1800]
 if loop and cid:
  ch=bot.get_channel(cid)
  if ch:asyncio.run_coroutine_threadsafe(ch.send(msg),loop)
 return redirect("/dashboard")
@web.get("/logout")
def logout():session.clear();return redirect("/")

# Security logging and RP service numbers
db.execute("CREATE TABLE IF NOT EXISTS service_numbers(gid TEXT, uid TEXT, job TEXT, number TEXT, created_at TEXT, PRIMARY KEY(gid,uid))")
db.execute("CREATE TABLE IF NOT EXISTS duty_sessions(gid TEXT, uid TEXT, job TEXT, started_at TEXT, PRIMARY KEY(gid,uid))")
db.execute("CREATE TABLE IF NOT EXISTS rp_characters(gid TEXT, uid TEXT, rp_name TEXT, department TEXT, rank TEXT, bio TEXT, updated_at TEXT, PRIMARY KEY(gid,uid))")
db.execute("CREATE TABLE IF NOT EXISTS rp_incidents(gid TEXT, incident_id TEXT, title TEXT, location TEXT, units TEXT, details TEXT, status TEXT, created_by TEXT, created_at TEXT, closed_at TEXT, PRIMARY KEY(gid,incident_id))")
db.execute("CREATE TABLE IF NOT EXISTS admin_call_cooldowns(gid TEXT, uid TEXT, called_at TEXT, PRIMARY KEY(gid,uid))")
db.commit()

async def send_security_log(guild, text):
    channel_id = cfg("security_log_channel")
    if not channel_id:
        return
    channel = guild.get_channel(int(channel_id))
    if channel:
        try:
            await channel.send(text[:1900])
        except discord.HTTPException as error:
            print("Sicherheitslog konnte nicht gesendet werden:", error)

@bot.event
async def on_message_delete(message):
    if message.guild and not message.author.bot:
        await send_security_log(message.guild, f"🗑️ **Nachricht gelöscht**\nKanal: {message.channel.mention}\nAutor: {message.author.mention} ({message.author.id})")

@bot.event
async def on_message_edit(before, after):
    if before.guild and not before.author.bot and before.content != after.content:
        await send_security_log(before.guild, f"✏️ **Nachricht bearbeitet**\nKanal: {before.channel.mention}\nAutor: {before.author.mention} ({before.author.id})")

@bot.event
async def on_member_update(before, after):
    if before.guild and before.roles != after.roles:
        added = [r.name for r in after.roles if r not in before.roles]
        removed = [r.name for r in before.roles if r not in after.roles]
        details = []
        if added: details.append("Hinzugefügt: " + ", ".join(added[:8]))
        if removed: details.append("Entfernt: " + ", ".join(removed[:8]))
        await send_security_log(after.guild, f"🛡️ **Rollenänderung**\nMitglied: {after.mention} ({after.id})\n" + ("\n".join(details) or "Rollen geändert"))

@bot.event
async def on_guild_channel_update(before, after):
    await send_security_log(after.guild, f"🧰 **Kanal geändert**\nKanal: {after.mention} ({after.id})")

@bot.event
async def on_guild_role_update(before, after):
    await send_security_log(after.guild, f"🛡️ **Serverrolle geändert**\nRolle: **{after.name}** ({after.id})")

@bot.event
async def on_member_ban(guild, user):
    await send_security_log(guild, f"⛔ **Mitglied gebannt**\nNutzer: {user} ({user.id})")

@bot.tree.command(name="dienstnummer", description="RP-Beruf auswählen und Dienstnummer erhalten")
@app_commands.describe(beruf="Wähle deinen RP-Beruf")
@app_commands.choices(beruf=[
    app_commands.Choice(name="Polizei", value="Polizei"),
    app_commands.Choice(name="Feuerwehr", value="Feuerwehr"),
    app_commands.Choice(name="Rettungsdienst", value="Rettungsdienst"),
    app_commands.Choice(name="ADAC", value="ADAC"),
    app_commands.Choice(name="Verwaltung", value="Verwaltung"),
    app_commands.Choice(name="Crime", value="Crime"),
    app_commands.Choice(name="Justiz", value="Justiz"),
    app_commands.Choice(name="Mechaniker", value="Mechaniker")
])
async def dienstnummer(i: discord.Interaction, beruf: app_commands.Choice[str]):
    if not i.guild:
        return await i.response.send_message("Dieser Befehl funktioniert nur auf einem Server.", ephemeral=True)
    assigned_role = configured_job_roles(i.guild).get(beruf.value)
    if not assigned_role or assigned_role not in i.user.roles:
        return await i.response.send_message("Du musst zuerst mit /job diesen Beruf auswaehlen und die passende Rolle besitzen.", ephemeral=True)
    existing = db.execute("SELECT job,number FROM service_numbers WHERE gid=? AND uid=?", (str(i.guild.id), str(i.user.id))).fetchone()
    if existing and existing[0] == beruf.value:
        return await i.response.send_message(f"Deine Dienstnummer fuer **{beruf.value}** lautet bereits **{existing[1]}**.", ephemeral=True)
    prefixes = {"Polizei":"POL", "Feuerwehr":"FW", "Rettungsdienst":"RD", "ADAC":"ADAC", "Verwaltung":"V", "Crime":"CRIME", "Justiz":"JUS", "Mechaniker":"MECH"}
    prefix = prefixes[beruf.value]
    rows = db.execute("SELECT number FROM service_numbers WHERE gid=? AND job=?", (str(i.guild.id), beruf.value)).fetchall()
    highest = 0
    for row in rows:
        try: highest = max(highest, int(row[0].split("-")[-1]))
        except (ValueError, IndexError): pass
    number = f"{prefix}-{highest+1:04d}"
    db.execute("INSERT OR REPLACE INTO service_numbers VALUES(?,?,?,?,?)", (str(i.guild.id), str(i.user.id), beruf.value, number, datetime.now(timezone.utc).isoformat()))
    db.commit()
    await i.response.send_message(f"Deine RP-Dienstnummer: **{number}**\nBeruf: **{beruf.value}**", ephemeral=True)
    await send_security_log(i.guild, f"🪪 **Dienstnummer vergeben**\nMitglied: {i.user.mention}\nBeruf: {beruf.value}\nNummer: **{number}**")


# Bewerbungs-Tickets und zusätzliche Moderationsbefehle
class ApplicationModal(discord.ui.Modal, title="RLP RP – Bewerbung"):
    rp_name = discord.ui.TextInput(label="Dein RP-Name", max_length=80)
    age = discord.ui.TextInput(label="Wie alt bist du?", max_length=3)
    department = discord.ui.TextInput(label="Bereich / Abteilung", placeholder="z. B. Polizei, Feuerwehr, Support", max_length=80)
    experience = discord.ui.TextInput(label="Erfahrung und Motivation", style=discord.TextStyle.paragraph, max_length=900)

    async def on_submit(self, interaction: discord.Interaction):
        support = interaction.guild.get_role(int(cfg("support_role") or 0)) if cfg("support_role") else None
        category = interaction.guild.get_channel(int(cfg("ticket_category") or 0)) if cfg("ticket_category") else None
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            interaction.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)
        }
        if support:
            overwrites[support] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        try:
            channel = await interaction.guild.create_text_channel(
                "bewerbung-" + re.sub(r"[^a-z0-9-]", "", interaction.user.name.lower().replace(" ", "-"))[:18],
                category=category if isinstance(category, discord.CategoryChannel) else None,
                overwrites=overwrites,
                topic="application-owner:" + str(interaction.user.id)
            )
            embed = discord.Embed(title="Neue RP-Bewerbung", color=discord.Color.blurple(), timestamp=datetime.now(timezone.utc))
            embed.add_field(name="Discord", value=interaction.user.mention, inline=True)
            embed.add_field(name="RP-Name", value=str(self.rp_name), inline=True)
            embed.add_field(name="Alter", value=str(self.age), inline=True)
            embed.add_field(name="Bereich", value=str(self.department), inline=False)
            embed.add_field(name="Erfahrung / Motivation", value=str(self.experience), inline=False)
            await channel.send(content=(support.mention + " " if support else "") + f"Bewerbung von {interaction.user.mention}", embed=embed, view=TicketClose())
            await interaction.response.send_message("Deine Bewerbung wurde eingereicht: " + channel.mention, ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("Der Bot darf keine Bewerbungskanäle erstellen. Prüfe Kanal verwalten.", ephemeral=True)

class TicketPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Support-Ticket", style=discord.ButtonStyle.primary, emoji="🎫", custom_id="rlp:support_ticket")
    async def support_ticket(self, interaction: discord.Interaction, button: discord.ui.Button):
        support = interaction.guild.get_role(int(cfg("support_role") or 0)) if cfg("support_role") else None
        category = interaction.guild.get_channel(int(cfg("ticket_category") or 0)) if cfg("ticket_category") else None
        overwrites = {
            interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
            interaction.user: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
            interaction.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_channels=True)
        }
        if support:
            overwrites[support] = discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True)
        try:
            channel = await interaction.guild.create_text_channel(
                "support-" + re.sub(r"[^a-z0-9-]", "", interaction.user.name.lower().replace(" ", "-"))[:18],
                category=category if isinstance(category, discord.CategoryChannel) else None,
                overwrites=overwrites,
                topic="owner:" + str(interaction.user.id)
            )
            await channel.send(f"{interaction.user.mention} Willkommen im Support! Beschreibe hier dein Anliegen.", view=TicketClose())
            await interaction.response.send_message("Dein Ticket: " + channel.mention, ephemeral=True)
        except discord.Forbidden:
            await interaction.response.send_message("Der Bot darf keine Ticketkanäle erstellen. Prüfe Kanal verwalten.", ephemeral=True)

    @discord.ui.button(label="Bewerbung", style=discord.ButtonStyle.success, emoji="📝", custom_id="rlp:application")
    async def application(self, interaction: discord.Interaction, button: discord.ui.Button):
        await interaction.response.send_modal(ApplicationModal())

@bot.tree.command(name="bewerbungspanel", description="Panel für Bewerbungen und Support senden")
@app_commands.checks.has_permissions(manage_guild=True)
async def bewerbungspanel(interaction: discord.Interaction):
    embed = discord.Embed(title="RLP RP – Support & Bewerbungen", description="Wähle unten aus, wobei wir dir helfen können. Bewerbungen werden privat an das Team übermittelt.", color=discord.Color.blurple())
    await interaction.channel.send(embed=embed, view=TicketPanel())
    await interaction.response.send_message("Panel wurde erstellt.", ephemeral=True)

@bot.tree.command(name="userinfo", description="Informationen über ein Servermitglied")
async def userinfo(interaction: discord.Interaction, mitglied: discord.Member):
    embed = discord.Embed(title="Mitglied: " + str(mitglied), color=discord.Color.blurple())
    embed.add_field(name="ID", value=str(mitglied.id))
    embed.add_field(name="Beigetreten", value=discord.utils.format_dt(mitglied.joined_at, style="R") if mitglied.joined_at else "Unbekannt")
    embed.add_field(name="Account erstellt", value=discord.utils.format_dt(mitglied.created_at, style="R"))
    embed.add_field(name="Rollen", value=", ".join(r.mention for r in mitglied.roles[1:])[:1000] or "Keine")
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="serverinfo", description="Informationen über diesen Discord-Server")
async def serverinfo(interaction: discord.Interaction):
    g = interaction.guild
    embed = discord.Embed(title=g.name, color=discord.Color.blurple())
    embed.add_field(name="Mitglieder", value=str(g.member_count))
    embed.add_field(name="Kanäle", value=str(len(g.channels)))
    embed.add_field(name="Rollen", value=str(len(g.roles)))
    embed.add_field(name="Server erstellt", value=discord.utils.format_dt(g.created_at, style="D"))
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="clear", description="Eine Anzahl eigener Nachrichten im Kanal löschen")
@app_commands.describe(anzahl="Anzahl zwischen 1 und 50")
@app_commands.checks.has_permissions(manage_messages=True)
async def clear(interaction: discord.Interaction, anzahl: app_commands.Range[int, 1, 50]):
    await interaction.response.defer(ephemeral=True)
    deleted = await interaction.channel.purge(limit=anzahl)
    await interaction.followup.send(f"{len(deleted)} Nachrichten gelöscht.", ephemeral=True)

@bot.tree.command(name="timeout", description="Ein Mitglied vorübergehend stummschalten")
@app_commands.checks.has_permissions(moderate_members=True)
async def timeout_member(interaction: discord.Interaction, mitglied: discord.Member, minuten: app_commands.Range[int, 1, 10080], grund: str = "Kein Grund angegeben"):
    if mitglied.top_role >= interaction.user.top_role and interaction.user.id != interaction.guild.owner_id:
        return await interaction.response.send_message("Du kannst dieses Mitglied aufgrund der Rollenreihenfolge nicht moderieren.", ephemeral=True)
    try:
        await mitglied.timeout(datetime.now(timezone.utc) + __import__("datetime").timedelta(minutes=minuten), reason=grund[:400])
        await interaction.response.send_message(f"{mitglied.mention} erhielt einen Timeout für {minuten} Minuten.", ephemeral=True)
        await send_security_log(interaction.guild, f"⏳ {mitglied.mention} erhielt Timeout: {minuten} Minuten. Grund: {grund[:300]}")
    except discord.Forbidden:
        await interaction.response.send_message("Mir fehlt die Berechtigung oder meine Rolle steht zu niedrig.", ephemeral=True)

@bot.tree.command(name="kick", description="Ein Mitglied vom Server entfernen")
@app_commands.checks.has_permissions(kick_members=True)
async def kick_member(interaction: discord.Interaction, mitglied: discord.Member, grund: str = "Kein Grund angegeben"):
    if mitglied.top_role >= interaction.user.top_role and interaction.user.id != interaction.guild.owner_id:
        return await interaction.response.send_message("Du kannst dieses Mitglied aufgrund der Rollenreihenfolge nicht moderieren.", ephemeral=True)
    try:
        await mitglied.kick(reason=grund[:400])
        await interaction.response.send_message(f"{mitglied} wurde vom Server entfernt.", ephemeral=True)
        await send_security_log(interaction.guild, f"👢 {mitglied} wurde gekickt. Grund: {grund[:300]}")
    except discord.Forbidden:
        await interaction.response.send_message("Mir fehlt die Berechtigung oder meine Rolle steht zu niedrig.", ephemeral=True)

@bot.tree.error
async def on_app_command_error(interaction: discord.Interaction, error: app_commands.AppCommandError):
    print("Slash-Command Fehler:", repr(error))
    if isinstance(error, app_commands.MissingPermissions):
        message = "Dir fehlen die nötigen Discord-Berechtigungen für diesen Befehl."
    elif isinstance(error, app_commands.BotMissingPermissions):
        message = "Dem Bot fehlen Discord-Berechtigungen. Bitte prüfe seine Rollen und Rechte."
    else:
        message = "Der Befehl ist fehlgeschlagen. Bitte versuche es erneut oder erstelle ein Support-Ticket."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
    except discord.HTTPException:
        pass



# Natuerlichsprachige, bestaetigungspflichtige Serverauftraege
class ServerActionConfirm(discord.ui.View):
    def __init__(self, requester_id, action, name="", category="", message=""):
        super().__init__(timeout=90)
        self.requester_id=requester_id
        self.action=action
        self.name=name
        self.category=category
        self.message=message

    async def interaction_check(self, interaction):
        if interaction.user.id != self.requester_id:
            await interaction.response.send_message("Nur die Person, die den Auftrag erstellt hat, kann ihn bestaetigen.", ephemeral=True)
            return False
        return True

    @discord.ui.button(label="Auftrag bestaetigen", style=discord.ButtonStyle.success, emoji="✅")
    async def confirm(self, interaction, button):
        guild=interaction.guild
        try:
            if self.action=="textkanal":
                category=None
                if self.category:
                    category=discord.utils.get(guild.categories, name=self.category)
                    if category is None:
                        return await interaction.response.send_message("Die Kategorie wurde nicht gefunden. Bitte pruefe den Namen.",ephemeral=True)
                channel=await guild.create_text_channel(self.name,category=category,reason=f"Serverauftrag von {interaction.user}")
                result=f"Textkanal {channel.mention} wurde erstellt."
            elif self.action=="sprachkanal":
                category=None
                if self.category:
                    category=discord.utils.get(guild.categories, name=self.category)
                    if category is None:
                        return await interaction.response.send_message("Die Kategorie wurde nicht gefunden.",ephemeral=True)
                channel=await guild.create_voice_channel(self.name,category=category,reason=f"Serverauftrag von {interaction.user}")
                result=f"Sprachkanal **{channel.name}** wurde erstellt."
            elif self.action=="kategorie":
                category=await guild.create_category(self.name,reason=f"Serverauftrag von {interaction.user}")
                result=f"Kategorie **{category.name}** wurde erstellt."
            elif self.action=="ankuendigung":
                channel=discord.utils.get(guild.text_channels,name=self.name)
                if channel is None:
                    return await interaction.response.send_message("Diesen Textkanal gibt es nicht. Bitte pruefe den Kanalnamen.",ephemeral=True)
                await channel.send(self.message)
                result=f"Nachricht wurde in {channel.mention} gesendet."
            else:
                return await interaction.response.send_message("Unbekannter Auftrag.",ephemeral=True)
            await interaction.response.edit_message(content="✅ "+result,embed=None,view=None)
        except discord.Forbidden:
            await interaction.response.send_message("Mir fehlt die benoetigte Discord-Berechtigung. Pruefe Kanal verwalten bzw. Nachrichten senden.",ephemeral=True)
        except discord.HTTPException as error:
            print("Serverauftrag Discord-Fehler:",repr(error))
            await interaction.response.send_message("Discord konnte den Auftrag gerade nicht ausfuehren.",ephemeral=True)

    @discord.ui.button(label="Abbrechen", style=discord.ButtonStyle.danger, emoji="✖️")
    async def cancel(self, interaction, button):
        await interaction.response.edit_message(content="Auftrag abgebrochen.",embed=None,view=None)

@bot.tree.command(name="serverauftrag", description="Gib dem Serverassistenten einen Auftrag in normaler Sprache")
@app_commands.describe(auftrag="Zum Beispiel: Erstelle einen Kanal namens bewerbungen")
async def serverauftrag(interaction: discord.Interaction, auftrag: str):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfuegbar.",ephemeral=True)
    text=auftrag.strip()
    if len(text)>800:
        return await interaction.response.send_message("Der Auftrag ist zu lang (maximal 800 Zeichen).",ephemeral=True)
    low=text.lower()
    action=name=category=message=""
    if not interaction.user.guild_permissions.manage_channels:
        return await interaction.response.send_message("Du brauchst die Berechtigung **Kanaele verwalten**, um Serverauftraege zu erteilen.",ephemeral=True)

    # Kanal oder Kategorie erstellen
    m=re.search(r"(?:erstelle|erstell|mache|mach|lege an)\s+(?:einen?\s+)?(?:textkanal|kanal)\s+(?:namens?\s+|mit dem namen\s+)?([a-zA-Z0-9_-]{1,90})(?:\s+in der kategorie\s+([a-zA-Z0-9 _-]{1,80}))?",text,re.I)
    if m:
        action="textkanal"; name=m.group(1).lower().replace("_","-"); category=m.group(2).strip() if m.group(2) else ""
    else:
        m=re.search(r"(?:erstelle|erstell|mache|mach|lege an)\s+(?:einen?\s+)?sprachkanal\s+(?:namens?\s+)?([a-zA-Z0-9_-]{1,90})(?:\s+in der kategorie\s+([a-zA-Z0-9 _-]{1,80}))?",text,re.I)
        if m:
            action="sprachkanal"; name=m.group(1).lower().replace("_","-"); category=m.group(2).strip() if m.group(2) else ""
        else:
            m=re.search(r"(?:erstelle|erstell|mache|mach|lege an)\s+(?:eine?\s+)?kategorie\s+(?:namens?\s+)?([a-zA-Z0-9 _-]{1,90})",text,re.I)
            if m:
                action="kategorie"; name=m.group(1).strip()
            else:
                m=re.search(r"(?:schicke|sende|poste)\s+(?:eine?\s+)?(?:ankuendigung|nachricht)\s+in\s+(?:#)?([a-zA-Z0-9_-]{1,90})\s*:\s*(.+)",text,re.I|re.S)
                if m:
                    if not interaction.user.guild_permissions.manage_messages:
                        return await interaction.response.send_message("Fuer Ankuendigungen brauchst du **Nachrichten verwalten**.",ephemeral=True)
                    action="ankuendigung"; name=m.group(1).lower(); message=m.group(2).strip()
                    if not message or len(message)>1800:
                        return await interaction.response.send_message("Die Nachricht muss zwischen 1 und 1800 Zeichen lang sein.",ephemeral=True)
    if not action:
        return await interaction.response.send_message(
            "Diesen Auftrag verstehe ich noch nicht. Beispiele:\n"
            "• Erstelle einen Kanal namens bewerbungen\n"
            "• Erstelle einen Sprachkanal namens Besprechung\n"
            "• Erstelle eine Kategorie namens Support\n"
            "• Erstelle einen Kanal namens fragen in der Kategorie Support\n"
            "• Schicke eine Ankuendigung in news: Das Event startet um 19 Uhr.",
            ephemeral=True)
    preview=discord.Embed(title="Serverauftrag – bitte pruefen",description=f"**Dein Auftrag:** {text}\n\n**Aktion:** {action}\n**Name/Ziel:** {name}",color=discord.Color.orange())
    if category: preview.add_field(name="Kategorie",value=category)
    if message: preview.add_field(name="Nachricht",value=message[:1000],inline=False)
    await interaction.response.send_message(embed=preview,view=ServerActionConfirm(interaction.user.id,action,name,category,message),ephemeral=True)


# RP-Werkzeuge: Einsatzmeldungen, Funkverkehr und Notruf
@bot.tree.command(name="einsatz", description="Einen RP-Einsatz anlegen und bekanntgeben")
@app_commands.describe(titel="Kurzer Einsatzname", ort="Ort des Einsatzes", einheiten="Beteiligte Einheiten", lage="Beschreibung der RP-Lage")
@app_commands.checks.has_permissions(manage_messages=True)
async def einsatz(interaction: discord.Interaction, titel: str, ort: str, einheiten: str, lage: str):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfügbar.", ephemeral=True)
    if not titel.strip() or not ort.strip() or not einheiten.strip() or not lage.strip() or len(titel)>100 or len(ort)>100 or len(einheiten)>300 or len(lage)>1000:
        return await interaction.response.send_message("Bitte fülle alle Felder aus und beachte die Zeichenlimits.",ephemeral=True)
    gid=str(interaction.guild.id)
    previous=db.execute("SELECT MAX(CAST(SUBSTR(incident_id,5) AS INTEGER)) FROM rp_incidents WHERE gid=?",(gid,)).fetchone()[0] or 0
    incident_id=f"RLP-{previous+1:04d}"
    created=datetime.now(timezone.utc).isoformat()
    db.execute("INSERT INTO rp_incidents VALUES(?,?,?,?,?,?,?,?,?,?)",(gid,incident_id,titel.strip(),ort.strip(),einheiten.strip(),lage.strip(),"Offen",str(interaction.user.id),created,None))
    db.commit()
    embed=discord.Embed(title=f"🚨 RP-EINSATZ {incident_id}: {titel}",color=discord.Color.red(),timestamp=datetime.now(timezone.utc))
    embed.add_field(name="📍 Einsatzort",value=ort,inline=True)
    embed.add_field(name="🚓 Einheiten",value=einheiten,inline=True)
    embed.add_field(name="📊 Status",value="🟡 Offen",inline=True)
    embed.add_field(name="📝 Lage",value=lage,inline=False)
    embed.set_footer(text="RLP RP • Fiktiver Roleplay-Einsatz")
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="einsatzstatus", description="Status eines RP-Einsatzes aktualisieren")
@app_commands.describe(einsatznummer="Zum Beispiel RLP-0001", status="Neuer Einsatzstatus")
@app_commands.choices(status=[
    app_commands.Choice(name="Offen",value="Offen"),
    app_commands.Choice(name="Einheiten unterwegs",value="Unterwegs"),
    app_commands.Choice(name="Abgeschlossen",value="Abgeschlossen"),
    app_commands.Choice(name="Abgebrochen",value="Abgebrochen")
])
@app_commands.checks.has_permissions(manage_messages=True)
async def einsatzstatus(interaction: discord.Interaction, einsatznummer: str, status: app_commands.Choice[str]):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfügbar.",ephemeral=True)
    key=einsatznummer.strip().upper()
    row=db.execute("SELECT title,status FROM rp_incidents WHERE gid=? AND incident_id=?",(str(interaction.guild.id),key)).fetchone()
    if not row:
        return await interaction.response.send_message("Diese Einsatznummer wurde nicht gefunden.",ephemeral=True)
    closed=datetime.now(timezone.utc).isoformat() if status.value in ("Abgeschlossen","Abgebrochen") else None
    db.execute("UPDATE rp_incidents SET status=?,closed_at=? WHERE gid=? AND incident_id=?",(status.value,closed,str(interaction.guild.id),key))
    db.commit()
    await interaction.response.send_message(f"📋 **{key} – {row[0]}**: Status geändert von **{row[1]}** zu **{status.value}**.")

@bot.tree.command(name="einsatzliste", description="Zeigt offene RP-Einsätze")
async def einsatzliste(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfügbar.",ephemeral=True)
    rows=db.execute("SELECT incident_id,title,location,units,status,created_at FROM rp_incidents WHERE gid=? AND status NOT IN ('Abgeschlossen','Abgebrochen') ORDER BY created_at DESC LIMIT 15",(str(interaction.guild.id),)).fetchall()
    embed=discord.Embed(title="📟 Aktuelle RP-Einsätze",color=discord.Color.orange())
    if not rows:
        embed.description="Zurzeit gibt es keine offenen Einsätze."
    else:
        for incident_id,title,location,units,status,created in rows:
            stamp=int(datetime.fromisoformat(created).timestamp())
            embed.add_field(name=f"{incident_id} · {title}",value=f"📍 {location}\n🚓 {units}\nStatus: **{status}** · <t:{stamp}:R>",inline=False)
    await interaction.response.send_message(embed=embed)
@bot.tree.command(name="funk", description="Eine formatierte RP-Funkmeldung senden")
@app_commands.describe(rufname="Dein RP-Rufname oder deine Dienstnummer", nachricht="Funkdurchsage")
async def funk(interaction: discord.Interaction, rufname: str, nachricht: str):
    if len(rufname)>60 or not nachricht.strip() or len(nachricht)>1200:
        return await interaction.response.send_message("Rufname max. 60 Zeichen; Nachricht 1 bis 1200 Zeichen.",ephemeral=True)
    embed=discord.Embed(description=nachricht,color=discord.Color.dark_teal(),timestamp=datetime.now(timezone.utc))
    embed.set_author(name="📻 FUNKVERKEHR • "+rufname)
    embed.set_footer(text="RLP RP • In-Character")
    await interaction.response.send_message(embed=embed,allowed_mentions=discord.AllowedMentions.none())

@bot.tree.command(name="notruf", description="Einen privaten RP-Notruf an das Team melden")
@app_commands.describe(ort="Ort des Notrufs", grund="Was ist passiert? (nur RP, keine echten Notfälle)")
async def notruf(interaction: discord.Interaction, ort: str, grund: str):
    if len(ort)>120 or not grund.strip() or len(grund)>900:
        return await interaction.response.send_message("Ort max. 120 Zeichen; Beschreibung 1 bis 900 Zeichen.",ephemeral=True)
    support=interaction.guild.get_role(int(cfg("support_role") or 0)) if cfg("support_role") else None
    category=interaction.guild.get_channel(int(cfg("ticket_category") or 0)) if cfg("ticket_category") else None
    overwrites={
        interaction.guild.default_role:discord.PermissionOverwrite(view_channel=False),
        interaction.user:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True),
        interaction.guild.me:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,manage_channels=True)
    }
    if support: overwrites[support]=discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True)
    try:
        channel=await interaction.guild.create_text_channel(
            "notruf-"+re.sub(r"[^a-z0-9-]","",interaction.user.name.lower().replace(" ","-"))[:16],
            category=category if isinstance(category,discord.CategoryChannel) else None,
            overwrites=overwrites,
            topic="owner:"+str(interaction.user.id)
        )
        embed=discord.Embed(title="📞 RP-Notruf",color=discord.Color.red(),timestamp=datetime.now(timezone.utc))
        embed.add_field(name="Meldende Person",value=interaction.user.mention)
        embed.add_field(name="Ort",value=ort,inline=True)
        embed.add_field(name="Sachverhalt",value=grund,inline=False)
        embed.set_footer(text="Ausschließlich fiktives Roleplay – kein echter Notruf")
        await channel.send(content=(support.mention+" " if support else "")+interaction.user.mention,embed=embed,view=TicketClose())
        await interaction.response.send_message("Dein RP-Notruf wurde privat übermittelt: "+channel.mention,ephemeral=True)
    except discord.Forbidden:
        await interaction.response.send_message("Der Bot darf keinen privaten Notruf-Kanal erstellen. Prüfe Kanal verwalten.",ephemeral=True)

@bot.tree.command(name="rp-hilfe", description="Zeigt die Roleplay-Befehle des Bots")
async def rp_hilfe(interaction: discord.Interaction):
    embed=discord.Embed(title="RLP RP • Befehlsübersicht",description="Werkzeuge für unser fiktives Roleplay.",color=discord.Color.blurple())
    embed.add_field(name="🚨 Einsatz",value="`/einsatz` – Einsatz anlegen\n`/einsatzliste` – offene Einsätze\n`/einsatzstatus` – Status aktualisieren",inline=False)
    embed.add_field(name="📻 Funk",value="`/funk` – formatierte Funkdurchsage",inline=False)
    embed.add_field(name="📞 Notruf",value="`/notruf` – privater RP-Notruf ans Team",inline=False)
    embed.add_field(name="👮 Dienst",value="`/dienstnummer` – RP-Dienstnummer beantragen",inline=False)
    embed.add_field(name="📝 Bewerbung",value="`/bewerbungspanel` – Bewerbungs- und Supportpanel (Team)",inline=False)
    embed.add_field(name="🛠 Server",value="`/serverauftrag` – bestätigungspflichtige Serveraufträge",inline=False)
    embed.set_footer(text="RP-Befehle sind nur für fiktive Spielsituationen gedacht.")
    await interaction.response.send_message(embed=embed,ephemeral=True)




# Dienstsystem und Charakterprofile (ausschliesslich fiktive RP-Daten)
class DepartmentChoice(str, __import__("enum").Enum):
    POLIZEI = "Polizei"
    FEUERWEHR = "Feuerwehr"
    RETTUNGSDIENST = "Rettungsdienst"
    VERWALTUNG = "Verwaltung"

@bot.tree.command(name="dienst", description="RP-Dienst beginnen oder beenden")
@app_commands.describe(aktion="Dienstbeginn oder Dienstende", bereich="Dein RP-Bereich")
@app_commands.choices(aktion=[
    app_commands.Choice(name="Dienst beginnen", value="start"),
    app_commands.Choice(name="Dienst beenden", value="ende")
], bereich=[
    app_commands.Choice(name="Polizei", value="Polizei"),
    app_commands.Choice(name="Feuerwehr", value="Feuerwehr"),
    app_commands.Choice(name="Rettungsdienst", value="Rettungsdienst"),
    app_commands.Choice(name="Verwaltung", value="Verwaltung")
])
async def dienst(interaction: discord.Interaction, aktion: app_commands.Choice[str], bereich: app_commands.Choice[str]):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfügbar.", ephemeral=True)
    gid, uid = str(interaction.guild.id), str(interaction.user.id)
    row = db.execute("SELECT job,started_at FROM duty_sessions WHERE gid=? AND uid=?", (gid,uid)).fetchone()
    if aktion.value == "start":
        if row:
            return await interaction.response.send_message(f"Du bist bereits seit <t:{int(datetime.fromisoformat(row[1]).timestamp())}:R> im Dienst ({row[0]}).", ephemeral=True)
        started = datetime.now(timezone.utc).isoformat()
        db.execute("INSERT INTO duty_sessions VALUES(?,?,?,?)", (gid,uid,bereich.value,started)); db.commit()
        message = f"🟢 **Dienstbeginn** · {interaction.user.mention} · {bereich.value}"
    else:
        if not row:
            return await interaction.response.send_message("Du bist aktuell nicht im Dienst.", ephemeral=True)
        started_at = datetime.fromisoformat(row[1])
        duration = max(0, int((datetime.now(timezone.utc)-started_at).total_seconds()))
        hours, rem = divmod(duration,3600); minutes = rem//60
        db.execute("DELETE FROM duty_sessions WHERE gid=? AND uid=?", (gid,uid)); db.commit()
        message = f"🔴 **Dienstende** · {interaction.user.mention} · {row[0]} · Dienstzeit: **{hours} Std. {minutes} Min.**"
    log_id = cfg("duty_log_channel")
    log_channel = interaction.guild.get_channel(int(log_id)) if log_id.isdigit() else None
    if log_channel:
        await log_channel.send(message)
    await interaction.response.send_message(message, ephemeral=True)

@bot.tree.command(name="dienststatus", description="Zeigt alle aktuell aktiven RP-Dienste")
async def dienststatus(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfügbar.", ephemeral=True)
    rows = db.execute("SELECT uid,job,started_at FROM duty_sessions WHERE gid=? ORDER BY started_at", (str(interaction.guild.id),)).fetchall()
    embed = discord.Embed(title="🟢 Aktive RP-Dienste", color=discord.Color.green())
    if not rows:
        embed.description = "Aktuell ist niemand im Dienst."
    else:
        for uid, job, started in rows[:25]:
            stamp = int(datetime.fromisoformat(started).timestamp())
            member = interaction.guild.get_member(int(uid))
            label = member.mention if member else f"Mitglied {uid}"
            embed.add_field(name=job, value=f"{label} · seit <t:{stamp}:R>", inline=False)
    await interaction.response.send_message(embed=embed)

@bot.tree.command(name="charakter", description="Speichert dein fiktives RP-Charakterprofil")
@app_commands.describe(rp_name="Name deiner RP-Figur", bereich="Polizei, Feuerwehr, Rettungsdienst oder Zivil", rang="Rang deiner Figur", hintergrund="Kurze fiktive Hintergrundgeschichte")
async def charakter(interaction: discord.Interaction, rp_name: str, bereich: str, rang: str, hintergrund: str):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfügbar.", ephemeral=True)
    values = [rp_name.strip(), bereich.strip(), rang.strip(), hintergrund.strip()]
    limits = [60,60,60,700]
    if any(not v or len(v)>limit for v,limit in zip(values,limits)):
        return await interaction.response.send_message("Bitte fülle alle Felder aus. Maximal: Name/Bereich/Rang 60, Hintergrund 700 Zeichen.", ephemeral=True)
    db.execute("INSERT OR REPLACE INTO rp_characters VALUES(?,?,?,?,?,?,?)", (str(interaction.guild.id),str(interaction.user.id),*values,datetime.now(timezone.utc).isoformat()))
    db.commit()
    await interaction.response.send_message("Dein fiktives RP-Charakterprofil wurde gespeichert. Nutze /rp-profil, um es anzusehen.", ephemeral=True)

@bot.tree.command(name="rp-profil", description="Zeigt ein gespeichertes RP-Charakterprofil")
@app_commands.describe(mitglied="Optional: Mitglied, dessen RP-Profil angezeigt werden soll")
async def rp_profil(interaction: discord.Interaction, mitglied: discord.Member = None):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfügbar.", ephemeral=True)
    target = mitglied or interaction.user
    row = db.execute("SELECT rp_name,department,rank,bio,updated_at FROM rp_characters WHERE gid=? AND uid=?", (str(interaction.guild.id),str(target.id))).fetchone()
    if not row:
        return await interaction.response.send_message("Für dieses Mitglied ist noch kein RP-Profil gespeichert.", ephemeral=True)
    embed = discord.Embed(title="🎭 RP-Charakter: "+row[0], description=row[3], color=discord.Color.blurple())
    embed.add_field(name="Bereich",value=row[1],inline=True)
    embed.add_field(name="Rang",value=row[2],inline=True)
    embed.set_footer(text="Fiktive Roleplay-Angaben · zuletzt aktualisiert "+datetime.fromisoformat(row[4]).strftime("%d.%m.%Y"))
    await interaction.response.send_message(embed=embed)




# Admin-Ruf: privater Hilfe-Kanal mit Spam-Schutz
@bot.tree.command(name="adminrufen", description="Ruft das Admin-Team in einem privaten Hilfe-Kanal")
@app_commands.describe(grund="Warum brauchst du das Admin-Team?")
async def adminrufen(interaction: discord.Interaction, grund: str):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfügbar.",ephemeral=True)
    if not grund.strip() or len(grund)>700:
        return await interaction.response.send_message("Bitte gib einen Grund mit maximal 700 Zeichen an.",ephemeral=True)
    support=interaction.guild.get_role(int(cfg("support_role") or 0)) if cfg("support_role") else None
    if not support:
        return await interaction.response.send_message("Das Admin-/Support-Team ist noch nicht eingerichtet. Bitte informiere die Serverleitung.",ephemeral=True)
    gid,uid=str(interaction.guild.id),str(interaction.user.id)
    previous=db.execute("SELECT called_at FROM admin_call_cooldowns WHERE gid=? AND uid=?",(gid,uid)).fetchone()
    if previous:
        elapsed=(datetime.now(timezone.utc)-datetime.fromisoformat(previous[0])).total_seconds()
        if elapsed<600:
            remaining=int(600-elapsed)
            return await interaction.response.send_message(f"Du kannst das Team in {remaining//60} Min. {remaining%60} Sek. erneut rufen.",ephemeral=True)
    existing=next((c for c in interaction.guild.text_channels if c.topic=="admin-owner:"+uid),None)
    if existing:
        return await interaction.response.send_message(f"Du hast bereits einen offenen Admin-Kanal: {existing.mention}",ephemeral=True)
    category=interaction.guild.get_channel(int(cfg("ticket_category") or 0)) if cfg("ticket_category") else None
    bot_member=interaction.guild.me
    overwrites={
        interaction.guild.default_role:discord.PermissionOverwrite(view_channel=False),
        interaction.user:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True),
        support:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True),
        bot_member:discord.PermissionOverwrite(view_channel=True,send_messages=True,read_message_history=True,manage_channels=True)
    }
    safe_name=re.sub(r"[^a-z0-9-]","",interaction.user.name.lower().replace(" ","-"))[:16] or "mitglied"
    try:
        channel=await interaction.guild.create_text_channel("admin-"+safe_name,category=category if isinstance(category,discord.CategoryChannel) else None,overwrites=overwrites,topic="admin-owner:"+uid)
        db.execute("INSERT OR REPLACE INTO admin_call_cooldowns VALUES(?,?,?)",(gid,uid,datetime.now(timezone.utc).isoformat()));db.commit()
        embed=discord.Embed(title="🛎️ Admin wurde gerufen",description=grund.strip(),color=discord.Color.orange(),timestamp=datetime.now(timezone.utc))
        embed.add_field(name="Mitglied",value=interaction.user.mention,inline=True)
        embed.set_footer(text="RLP RP • Admin-Support")
        await channel.send(content=support.mention,embed=embed,view=TicketClose(),allowed_mentions=discord.AllowedMentions(roles=True,users=False,everyone=False))
        await interaction.response.send_message(f"Das Admin-Team wurde benachrichtigt: {channel.mention}",ephemeral=True)
    except discord.Forbidden:
        await interaction.response.send_message("Mir fehlt die Berechtigung **Kanäle verwalten** oder **Nachrichten senden**.",ephemeral=True)

@bot.tree.command(name="robloxprofil", description="Zeigt öffentliche Informationen zu einem Roblox-Profil")
@app_commands.describe(username="Roblox-Benutzername")
async def robloxprofil(interaction: discord.Interaction, username: str):
    await interaction.response.defer(ephemeral=True)
    try:
        profile=await roblox(username)
    except Exception as error:
        print("Robloxprofil API Fehler:",repr(error))
        return await interaction.followup.send("Roblox ist gerade nicht erreichbar. Bitte später erneut versuchen.",ephemeral=True)
    if not profile:
        return await interaction.followup.send("Roblox-Profil nicht gefunden.",ephemeral=True)
    user_id=profile.get("id")
    embed=discord.Embed(title="🎮 Roblox-Profil: "+profile.get("name",username),url=f"https://www.roblox.com/users/{user_id}/profile",color=discord.Color.blurple())
    embed.add_field(name="Anzeigename",value=profile.get("displayName","Unbekannt"),inline=True)
    embed.add_field(name="Roblox-ID",value=str(user_id),inline=True)
    embed.add_field(name="Erstellt",value=profile.get("created","Unbekannt")[:10],inline=True)
    embed.add_field(name="Beschreibung",value=(profile.get("description") or "Keine öffentliche Beschreibung")[:900],inline=False)
    await interaction.followup.send(embed=embed,ephemeral=True)

@bot.tree.command(name="robloxgruppe", description="Zeigt öffentliche Informationen zu einer Roblox-Gruppe")
@app_commands.describe(gruppen_id="Numerische Roblox-Gruppen-ID")
async def robloxgruppe(interaction: discord.Interaction, gruppen_id: str):
    if not gruppen_id.isdigit() or len(gruppen_id)>15:
        return await interaction.response.send_message("Bitte gib eine gültige numerische Gruppen-ID an.",ephemeral=True)
    await interaction.response.defer(ephemeral=True)
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(f"https://groups.roblox.com/v1/groups/{gruppen_id}") as response:
                if response.status==404:
                    return await interaction.followup.send("Roblox-Gruppe nicht gefunden.",ephemeral=True)
                if response.status!=200:
                    return await interaction.followup.send("Roblox-Gruppeninfos sind gerade nicht verfügbar.",ephemeral=True)
                data=await response.json()
    except Exception as error:
        print("Robloxgruppe API Fehler:",repr(error))
        return await interaction.followup.send("Roblox ist gerade nicht erreichbar. Bitte später erneut versuchen.",ephemeral=True)
    embed=discord.Embed(title="👥 "+data.get("name","Roblox-Gruppe"),url=f"https://www.roblox.com/communities/{gruppen_id}",description=(data.get("description") or "Keine Beschreibung")[:900],color=discord.Color.blurple())
    embed.add_field(name="Gruppen-ID",value=gruppen_id,inline=True)
    embed.add_field(name="Mitglieder",value=str(data.get("memberCount","Unbekannt")),inline=True)
    owner=data.get("owner") or {}
    embed.add_field(name="Besitzer",value=owner.get("username","Unbekannt"),inline=True)
    await interaction.followup.send(embed=embed,ephemeral=True)

@bot.tree.command(name="robloxstatus", description="Zeigt den öffentlichen Roblox-Spielstatus und Spielerzahl")
async def robloxstatus(interaction: discord.Interaction):
    await interaction.response.defer(ephemeral=True)
    try:
        state,players=await game_info()
        await interaction.followup.send(f"🎮 **Roblox-Spielstatus:** {state}\n👥 **Aktuelle Spieler:** {players}\n\nÖffentliche Roblox-Daten; private Serverprotokolle sind nicht enthalten.",ephemeral=True)
    except Exception as error:
        print("Robloxstatus Fehler:",repr(error))
        await interaction.followup.send("Roblox-Status gerade nicht abrufbar.",ephemeral=True)




# Erweiterte Moderation, Teamruf und Community-Commands
db.execute("CREATE TABLE IF NOT EXISTS warnings(id INTEGER PRIMARY KEY AUTOINCREMENT, gid TEXT NOT NULL, uid TEXT NOT NULL, moderator TEXT NOT NULL, reason TEXT NOT NULL, created_at TEXT NOT NULL)")
db.commit()

@bot.tree.command(name="warn", description="Verwarnt ein Mitglied und informiert es privat")
@app_commands.describe(mitglied="Mitglied, das verwarnt wird", grund="Grund der Verwarnung")
@app_commands.checks.has_permissions(moderate_members=True)
async def warn_member(interaction: discord.Interaction, mitglied: discord.Member, grund: str):
    if mitglied.bot or mitglied.id == interaction.user.id:
        return await interaction.response.send_message("Bots oder dich selbst kannst du nicht verwarnen.", ephemeral=True)
    if mitglied.id == interaction.guild.owner_id or (interaction.user.id != interaction.guild.owner_id and mitglied.top_role >= interaction.user.top_role):
        return await interaction.response.send_message("Du kannst dieses Mitglied wegen der Rollen-Hierarchie nicht verwarnen.", ephemeral=True)
    if not grund.strip() or len(grund) > 700:
        return await interaction.response.send_message("Bitte gib einen Grund mit maximal 700 Zeichen an.", ephemeral=True)
    created = datetime.now(timezone.utc).isoformat()
    cur = db.execute("INSERT INTO warnings(gid,uid,moderator,reason,created_at) VALUES(?,?,?,?,?)",
                     (str(interaction.guild.id), str(mitglied.id), str(interaction.user.id), grund.strip(), created))
    warn_id = cur.lastrowid
    db.commit()
    total = db.execute("SELECT COUNT(*) FROM warnings WHERE gid=? AND uid=?",
                       (str(interaction.guild.id), str(mitglied.id))).fetchone()[0]
    dm_sent = True
    try:
        await mitglied.send(
            f"⚠️ Du hast auf **{interaction.guild.name}** eine Verwarnung erhalten.\n"
            f"**Grund:** {grund.strip()}\n**Moderator:** {interaction.user}\n"
            f"**Verwarnungs-ID:** #{warn_id}\n**Verwarnungen insgesamt:** {total}\n"
            "Wenn du Fragen hast, wende dich bitte respektvoll an das Serverteam."
        )
    except (discord.Forbidden, discord.HTTPException):
        dm_sent = False
    await interaction.response.send_message(
        f"{mitglied.mention} wurde verwarnt. Verwarnungs-ID: **#{warn_id}**. "
        + ("Die private Nachricht wurde zugestellt." if dm_sent else "Die DM konnte nicht zugestellt werden (Privatsphäre-Einstellungen)."),
        ephemeral=True
    )
    await send_security_log(interaction.guild,
        f"⚠️ **Verwarnung #{warn_id}**\nMitglied: {mitglied.mention} ({mitglied.id})\n"
        f"Moderator: {interaction.user.mention}\nGrund: {grund.strip()[:500]}\nGesamt: {total}")

@bot.tree.command(name="warns", description="Zeigt die Verwarnungen eines Mitglieds")
@app_commands.describe(mitglied="Mitglied; ohne Angabe werden deine Verwarnungen angezeigt")
async def warns(interaction: discord.Interaction, mitglied: discord.Member = None):
    target = mitglied or interaction.user
    if target.id != interaction.user.id and not interaction.user.guild_permissions.moderate_members:
        return await interaction.response.send_message("Du darfst nur deine eigenen Verwarnungen ansehen.", ephemeral=True)
    rows = db.execute("SELECT id,moderator,reason,created_at FROM warnings WHERE gid=? AND uid=? ORDER BY id DESC LIMIT 15",
                      (str(interaction.guild.id), str(target.id))).fetchall()
    if not rows:
        return await interaction.response.send_message(f"Für {target.mention} sind keine Verwarnungen gespeichert.", ephemeral=True)
    embed = discord.Embed(title=f"Verwarnungen · {target}", color=discord.Color.orange())
    for wid, moderator, reason, created in rows:
        stamp = int(datetime.fromisoformat(created).timestamp())
        embed.add_field(name=f"#{wid} · <t:{stamp}:d>", value=f"Grund: {reason[:500]}\nModerator-ID: {moderator}", inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="unwarn", description="Entfernt eine Verwarnung anhand ihrer ID")
@app_commands.describe(warn_id="ID aus /warns")
@app_commands.checks.has_permissions(moderate_members=True)
async def unwarn(interaction: discord.Interaction, warn_id: app_commands.Range[int, 1, 2147483647]):
    row = db.execute("SELECT uid,reason FROM warnings WHERE id=? AND gid=?",
                     (warn_id, str(interaction.guild.id))).fetchone()
    if not row:
        return await interaction.response.send_message("Diese Verwarnung wurde nicht gefunden.", ephemeral=True)
    db.execute("DELETE FROM warnings WHERE id=? AND gid=?", (warn_id, str(interaction.guild.id)))
    db.commit()
    await interaction.response.send_message(f"Verwarnung **#{warn_id}** wurde entfernt.", ephemeral=True)
    await send_security_log(interaction.guild, f"🧹 **Verwarnung #{warn_id} entfernt**\nMitglied-ID: {row[0]}\nGrund war: {row[1][:400]}\nDurch: {interaction.user.mention}")

@bot.tree.command(name="callteam", description="Benachrichtigt das Support-Team")
@app_commands.describe(grund="Wobei brauchst du Hilfe?")
async def callteam(interaction: discord.Interaction, grund: str):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfügbar.", ephemeral=True)
    role = interaction.guild.get_role(int(cfg("support_role") or 0)) if cfg("support_role") else None
    if not role:
        return await interaction.response.send_message("Das Support-Team ist noch nicht im Dashboard eingerichtet.", ephemeral=True)
    if not grund.strip() or len(grund) > 500:
        return await interaction.response.send_message("Bitte gib einen Grund mit maximal 500 Zeichen an.", ephemeral=True)
    await interaction.channel.send(
        f"{role.mention} – Hilfeanfrage von {interaction.user.mention}\n**Grund:** {grund.strip()}",
        allowed_mentions=discord.AllowedMentions(roles=True, users=False, everyone=False)
    )
    await interaction.response.send_message("Das Support-Team wurde benachrichtigt.", ephemeral=True)

@bot.tree.command(name="ankuendigung", description="Sendet eine Ankündigung in den konfigurierten Kanal")
@app_commands.describe(nachricht="Text der Ankündigung")
@app_commands.checks.has_permissions(manage_guild=True)
async def ankuendigung(interaction: discord.Interaction, nachricht: str):
    if not nachricht.strip() or len(nachricht) > 1800:
        return await interaction.response.send_message("Die Nachricht muss 1 bis 1800 Zeichen lang sein.", ephemeral=True)
    cid = cfg("announcement_channel")
    channel = interaction.guild.get_channel(int(cid)) if cid and cid.isdigit() else None
    if not isinstance(channel, discord.TextChannel):
        return await interaction.response.send_message("Bitte zuerst im Dashboard einen Ankündigungskanal einstellen.", ephemeral=True)
    embed = discord.Embed(title="📢 Ankündigung", description=nachricht.strip(), color=discord.Color.blurple(), timestamp=datetime.now(timezone.utc))
    embed.set_footer(text=f"Veröffentlicht von {interaction.user}")
    await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    await interaction.response.send_message(f"Ankündigung wurde in {channel.mention} veröffentlicht.", ephemeral=True)

@bot.tree.command(name="umfrage", description="Erstellt eine einfache Ja/Nein-Umfrage")
@app_commands.describe(frage="Deine Umfragefrage")
async def umfrage(interaction: discord.Interaction, frage: str):
    if not frage.strip() or len(frage) > 700:
        return await interaction.response.send_message("Die Frage muss 1 bis 700 Zeichen lang sein.", ephemeral=True)
    embed = discord.Embed(title="📊 Umfrage", description=frage.strip(), color=discord.Color.blurple())
    embed.set_footer(text=f"Erstellt von {interaction.user}")
    await interaction.response.send_message(embed=embed)
    message = await interaction.original_response()
    await message.add_reaction("👍")
    await message.add_reaction("👎")

@bot.tree.command(name="wuerfel", description="Würfelt eine Zahl zwischen 1 und 6")
async def wuerfel(interaction: discord.Interaction):
    result = secrets.randbelow(6) + 1
    await interaction.response.send_message(f"🎲 {interaction.user.mention} würfelt eine **{result}**!")


# Job-System: ein RP-Beruf pro Mitglied; Rollen steuern den Zugriff auf Abteilungskanaele.
JOB_ROLES = {
    "Polizei": "job_role_polizei",
    "Feuerwehr": "job_role_feuerwehr",
    "Rettungsdienst": "job_role_rettungsdienst",
    "ADAC": "job_role_adac",
    "Verwaltung": "job_role_verwaltung",
    "Crime": "job_role_crime",
    "Justiz": "job_role_justiz",
    "Mechaniker": "job_role_mechaniker",
}

def configured_job_roles(guild):
    found = {}
    for job_name, setting in JOB_ROLES.items():
        raw = cfg(setting)
        role = guild.get_role(int(raw)) if raw and raw.isdigit() else None
        if role:
            found[job_name] = role
    return found

@bot.tree.command(name="job", description="Waehle deinen RP-Beruf und erhalte die passende Rolle")
@app_commands.choices(beruf=[
    app_commands.Choice(name="Polizei", value="Polizei"),
    app_commands.Choice(name="Feuerwehr", value="Feuerwehr"),
    app_commands.Choice(name="Rettungsdienst", value="Rettungsdienst"),
    app_commands.Choice(name="ADAC", value="ADAC"),
    app_commands.Choice(name="Verwaltung", value="Verwaltung"),
    app_commands.Choice(name="Justiz", value="Justiz"),
    app_commands.Choice(name="Mechaniker", value="Mechaniker"),
])
async def job_waehlen(interaction: discord.Interaction, beruf: app_commands.Choice[str]):
    if not interaction.guild:
        return await interaction.response.send_message("Dieser Befehl funktioniert nur auf einem Server.", ephemeral=True)
    roles = configured_job_roles(interaction.guild)
    selected = roles.get(beruf.value)
    if not selected:
        return await interaction.response.send_message(f"Die Rolle fuer **{beruf.value}** ist noch nicht im Dashboard eingerichtet.", ephemeral=True)
    current = [role for role in roles.values() if role in interaction.user.roles]
    if current:
        return await interaction.response.send_message(f"Du hast bereits den Job **{current[0].name}**. Beende ihn zuerst mit `/job-kuendigen`.", ephemeral=True)
    if selected >= interaction.guild.me.top_role:
        return await interaction.response.send_message("Die Job-Rolle muss unter der hoechsten Bot-Rolle stehen.", ephemeral=True)
    try:
        await interaction.user.add_roles(selected, reason=f"RP-Job gewaehlt: {beruf.value}")
    except discord.Forbidden:
        return await interaction.response.send_message("Mir fehlt Rollen verwalten oder meine Bot-Rolle steht zu niedrig.", ephemeral=True)
    await interaction.response.send_message(f"Du bist jetzt **{beruf.value}**! Deine Job-Rolle wurde vergeben.", ephemeral=True)
    await send_security_log(interaction.guild, f"RP-Job gewaehlt: {interaction.user.mention} – {beruf.value}")

@bot.tree.command(name="crime-chat-setup", description="Erstellt einen privaten Crime-Chat fuer Mitglieder mit Crime-Rolle")
@app_commands.checks.has_permissions(manage_guild=True)
async def crime_chat_setup(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfuegbar.", ephemeral=True)
    roles = configured_job_roles(interaction.guild)
    crime_role = roles.get("Crime")
    if not crime_role:
        return await interaction.response.send_message("Bitte zuerst job_role_crime im Dashboard mit der Crime-Rollen-ID eintragen.", ephemeral=True)
    if crime_role >= interaction.guild.me.top_role:
        return await interaction.response.send_message("Die Crime-Rolle muss unter der hoechsten Bot-Rolle stehen.", ephemeral=True)
    existing = discord.utils.get(interaction.guild.text_channels, name="crime-chat")
    if existing:
        return await interaction.response.send_message(f"Der Crime-Chat existiert bereits: {existing.mention}", ephemeral=True)
    overwrites = {
        interaction.guild.default_role: discord.PermissionOverwrite(view_channel=False),
        crime_role: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True),
        interaction.guild.me: discord.PermissionOverwrite(view_channel=True, send_messages=True, read_message_history=True, manage_channels=True),
    }
    try:
        channel = await interaction.guild.create_text_channel("crime-chat", overwrites=overwrites, reason="Privater Crime-Chat")
    except discord.Forbidden:
        return await interaction.response.send_message("Mir fehlt die Berechtigung Kanaele verwalten.", ephemeral=True)
    await interaction.response.send_message(f"Privater Crime-Chat erstellt: {channel.mention}. Nur Mitglieder mit der Crime-Rolle koennen ihn sehen.", ephemeral=True)

@bot.tree.command(name="job-kuendigen", description="Beendet deinen aktuellen RP-Beruf")
async def job_kuendigen(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Dieser Befehl funktioniert nur auf einem Server.", ephemeral=True)
    roles = configured_job_roles(interaction.guild)
    current = [role for role in roles.values() if role in interaction.user.roles]
    if not current:
        return await interaction.response.send_message("Du hast aktuell keinen RP-Job.", ephemeral=True)
    if any(role >= interaction.guild.me.top_role for role in current):
        return await interaction.response.send_message("Eine Job-Rolle steht ueber meiner Bot-Rolle. Bitte korrigiere die Rollenreihenfolge.", ephemeral=True)
    try:
        await interaction.user.remove_roles(*current, reason="RP-Job beendet")
    except discord.Forbidden:
        return await interaction.response.send_message("Mir fehlt Rollen verwalten oder meine Bot-Rolle steht zu niedrig.", ephemeral=True)
    names = ", ".join(role.name for role in current)
    await interaction.response.send_message(f"Dein RP-Job **{names}** wurde beendet und die Job-Rolle entfernt.", ephemeral=True)
    await send_security_log(interaction.guild, f"RP-Job beendet: {interaction.user.mention} – {names}")

@bot.tree.command(name="job-info", description="Zeigt deinen aktuellen RP-Beruf")
async def job_info(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Dieser Befehl funktioniert nur auf einem Server.", ephemeral=True)
    roles = configured_job_roles(interaction.guild)
    current = [role.name for role in roles.values() if role in interaction.user.roles]
    await interaction.response.send_message("Dein aktueller RP-Job: **" + (", ".join(current) if current else "Keiner") + "**", ephemeral=True)


# Virtuelles RP-Wirtschaftssystem (ausschliesslich Spielgeld)
db.execute("""CREATE TABLE IF NOT EXISTS rp_wallets(gid TEXT NOT NULL,uid TEXT NOT NULL,cash INTEGER NOT NULL DEFAULT 1000,bank INTEGER NOT NULL DEFAULT 0,last_salary TEXT,PRIMARY KEY(gid,uid))""")
db.execute("""CREATE TABLE IF NOT EXISTS rp_transactions(id INTEGER PRIMARY KEY AUTOINCREMENT,gid TEXT NOT NULL,actor TEXT NOT NULL,target TEXT,kind TEXT NOT NULL,amount INTEGER NOT NULL,note TEXT,created_at TEXT NOT NULL)""")
db.execute("""CREATE TABLE IF NOT EXISTS rp_invoices(id INTEGER PRIMARY KEY AUTOINCREMENT,gid TEXT NOT NULL,issuer TEXT NOT NULL,debtor TEXT NOT NULL,amount INTEGER NOT NULL,reason TEXT NOT NULL,status TEXT NOT NULL DEFAULT 'offen',created_at TEXT NOT NULL,paid_at TEXT)""")
db.execute("""CREATE TABLE IF NOT EXISTS rp_payout_requests(id INTEGER PRIMARY KEY AUTOINCREMENT,gid TEXT NOT NULL,uid TEXT NOT NULL,amount INTEGER NOT NULL,status TEXT NOT NULL DEFAULT 'offen',created_at TEXT NOT NULL,completed_at TEXT)""")
db.execute("""CREATE TABLE IF NOT EXISTS rp_properties(gid TEXT NOT NULL,plot_key TEXT NOT NULL,owner_id TEXT NOT NULL,purchased_at TEXT NOT NULL,PRIMARY KEY(gid,plot_key))""")
db.commit()

RP_SALARIES={job:500 for job in ["Polizei","Feuerwehr","Rettungsdienst","ADAC","Verwaltung","Crime","Justiz","Mechaniker"]}

def ensure_wallet(gid,uid):
    db.execute("INSERT OR IGNORE INTO rp_wallets(gid,uid,cash,bank,last_salary) VALUES(?,?,1000,0,NULL)",(str(gid),str(uid)))
    db.commit()
    return db.execute("SELECT cash,bank,last_salary FROM rp_wallets WHERE gid=? AND uid=?",(str(gid),str(uid))).fetchone()

def wallet_log(guild,actor,target,kind,amount,note=""):
    db.execute("INSERT INTO rp_transactions(gid,actor,target,kind,amount,note,created_at) VALUES(?,?,?,?,?,?,?)",
               (str(guild.id),str(actor),str(target) if target else None,kind,int(amount),note[:300],datetime.now(timezone.utc).isoformat()))
    db.commit()

RP_PLOTS = {
    "bauplatz_a1": ("Wohngebiet A1", 2500),
    "bauplatz_a2": ("Wohngebiet A2", 3500),
    "bauplatz_b1": ("Wohngebiet B1", 5000),
    "gewerbe_c1": ("Gewerbeflaeche C1", 8000),
}

@bot.tree.command(name="grundstuecke", description="Zeigt verfuegbare RP-Grundstuecke und Preise")
async def grundstuecke(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfuegbar.", ephemeral=True)
    embed = discord.Embed(title="Grundstuecksmarkt", description="Kaufe ein Grundstueck mit /grundstueck-kaufen. Bezahlt wird vom Bankkonto.", color=discord.Color.green())
    for key, (name, price) in RP_PLOTS.items():
        row = db.execute("SELECT owner_id FROM rp_properties WHERE gid=? AND plot_key=?", (str(interaction.guild.id), key)).fetchone()
        status = f"Verkauft an <@{row[0]}>" if row else "Frei"
        embed.add_field(name=name, value=f"Preis: **{price:,} RLP$**\nStatus: {status}".replace(",", "."), inline=False)
    await interaction.response.send_message(embed=embed, ephemeral=True)

@bot.tree.command(name="grundstueck-kaufen", description="Kauft ein freies RP-Grundstueck")
@app_commands.choices(grundstueck=[
    app_commands.Choice(name="Wohngebiet A1 - 2.500 RLP$", value="bauplatz_a1"),
    app_commands.Choice(name="Wohngebiet A2 - 3.500 RLP$", value="bauplatz_a2"),
    app_commands.Choice(name="Wohngebiet B1 - 5.000 RLP$", value="bauplatz_b1"),
    app_commands.Choice(name="Gewerbeflaeche C1 - 8.000 RLP$", value="gewerbe_c1"),
])
async def grundstueck_kaufen(interaction: discord.Interaction, grundstueck: app_commands.Choice[str]):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfuegbar.", ephemeral=True)
    name, price = RP_PLOTS[grundstueck.value]
    ensure_wallet(interaction.guild.id, interaction.user.id)
    db.execute("BEGIN IMMEDIATE")
    try:
        owned = db.execute("SELECT owner_id FROM rp_properties WHERE gid=? AND plot_key=?", (str(interaction.guild.id), grundstueck.value)).fetchone()
        wallet = db.execute("SELECT bank FROM rp_wallets WHERE gid=? AND uid=?", (str(interaction.guild.id), str(interaction.user.id))).fetchone()
        if owned:
            db.rollback()
            return await interaction.response.send_message("Dieses Grundstueck ist bereits verkauft.", ephemeral=True)
        if not wallet or wallet[0] < price:
            db.rollback()
            return await interaction.response.send_message(f"Du brauchst {price:,} RLP$ auf deinem Bankkonto. Zahle Bargeld zuerst mit /einzahlen ein.".replace(",", "."), ephemeral=True)
        db.execute("UPDATE rp_wallets SET bank=bank-? WHERE gid=? AND uid=?", (price, str(interaction.guild.id), str(interaction.user.id)))
        db.execute("INSERT INTO rp_properties(gid,plot_key,owner_id,purchased_at) VALUES(?,?,?,?)", (str(interaction.guild.id), grundstueck.value, str(interaction.user.id), datetime.now(timezone.utc).isoformat()))
        db.commit()
    except Exception:
        db.rollback()
        raise
    wallet_log(interaction.guild, interaction.user.id, None, "Grundstueck gekauft", price, name)
    await interaction.response.send_message(f"Glueckwunsch! **{name}** gehoert jetzt dir. Bezahlt: {price:,} RLP$ vom Bankkonto.".replace(",", "."), ephemeral=True)

@bot.tree.command(name="meine-grundstuecke", description="Zeigt deine gekauften RP-Grundstuecke")
async def meine_grundstuecke(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfuegbar.", ephemeral=True)
    rows = db.execute("SELECT plot_key FROM rp_properties WHERE gid=? AND owner_id=? ORDER BY purchased_at", (str(interaction.guild.id), str(interaction.user.id))).fetchall()
    if not rows:
        return await interaction.response.send_message("Du besitzt noch kein Grundstueck. Nutze /grundstuecke fuer freie Plaetze.", ephemeral=True)
    names = [f"**{RP_PLOTS[key][0]}** - {RP_PLOTS[key][1]:,} RLP$".replace(",", ".") for (key,) in rows if key in RP_PLOTS]
    await interaction.response.send_message("Deine Grundstuecke:\n" + "\n".join(names), ephemeral=True)

@bot.tree.command(name="konto",description="Zeigt dein RP-Bargeld und Bankguthaben")
async def konto(interaction: discord.Interaction):
    if not interaction.guild:return await interaction.response.send_message("Nur auf einem Server verfuegbar.",ephemeral=True)
    cash,bank,last=ensure_wallet(interaction.guild.id,interaction.user.id)
    embed=discord.Embed(title="RP-Konto",description=f"Kontoinhaber: {interaction.user.mention}",color=discord.Color.gold())
    embed.add_field(name="Bargeld",value=f"{cash:,} RLP$".replace(",","."),inline=True)
    embed.add_field(name="Bankguthaben",value=f"{bank:,} RLP$".replace(",","."),inline=True)
    embed.add_field(name="Gesamtvermoegen",value=f"{cash+bank:,} RLP$".replace(",","."),inline=False)
    await interaction.response.send_message(embed=embed,ephemeral=True)

@bot.tree.command(name="einzahlen",description="Zahlt Bargeld auf dein RP-Bankkonto ein")
async def einzahlen(interaction: discord.Interaction,betrag: app_commands.Range[int,1,1000000]):
    if not interaction.guild:return await interaction.response.send_message("Nur auf einem Server verfuegbar.",ephemeral=True)
    cash,bank,_=ensure_wallet(interaction.guild.id,interaction.user.id)
    if cash<betrag:return await interaction.response.send_message("Du hast nicht genug Bargeld.",ephemeral=True)
    db.execute("UPDATE rp_wallets SET cash=cash-?,bank=bank+? WHERE gid=? AND uid=?",(betrag,betrag,str(interaction.guild.id),str(interaction.user.id)))
    db.commit();wallet_log(interaction.guild,interaction.user.id,None,"Einzahlung",betrag)
    await interaction.response.send_message(f"{betrag:,} RLP$ wurden eingezahlt.".replace(",","."),ephemeral=True)

@bot.tree.command(name="abheben",description="Hebt Geld von deinem RP-Bankkonto ab")
async def abheben(interaction: discord.Interaction,betrag: app_commands.Range[int,1,1000000]):
    if not interaction.guild:return await interaction.response.send_message("Nur auf einem Server verfuegbar.",ephemeral=True)
    cash,bank,_=ensure_wallet(interaction.guild.id,interaction.user.id)
    if bank<betrag:return await interaction.response.send_message("Dein Bankguthaben reicht nicht aus.",ephemeral=True)
    db.execute("UPDATE rp_wallets SET cash=cash+?,bank=bank-? WHERE gid=? AND uid=?",(betrag,betrag,str(interaction.guild.id),str(interaction.user.id)))
    db.commit();wallet_log(interaction.guild,interaction.user.id,None,"Abhebung",betrag)
    await interaction.response.send_message(f"{betrag:,} RLP$ wurden abgehoben.".replace(",","."),ephemeral=True)

@bot.tree.command(name="auszahlung",description="Beantragt eine Auszahlung ins Roblox-RP-Spiel")
async def auszahlung(interaction: discord.Interaction, betrag: app_commands.Range[int,1,1000000]):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfuegbar.", ephemeral=True)
    cash, bank, _ = ensure_wallet(interaction.guild.id, interaction.user.id)
    if bank < betrag:
        return await interaction.response.send_message("Dein Bankguthaben reicht fuer diesen Antrag nicht aus.", ephemeral=True)
    support = interaction.guild.get_role(int(cfg("support_role") or 0)) if cfg("support_role") else None
    db.execute("UPDATE rp_wallets SET bank=bank-? WHERE gid=? AND uid=?", (betrag, str(interaction.guild.id), str(interaction.user.id)))
    cur = db.execute("INSERT INTO rp_payout_requests(gid,uid,amount,created_at) VALUES(?,?,?,?)",
                     (str(interaction.guild.id), str(interaction.user.id), betrag, datetime.now(timezone.utc).isoformat()))
    db.commit()
    request_id = cur.lastrowid
    wallet_log(interaction.guild, interaction.user.id, None, "Roblox-Auszahlung beantragt", betrag, f"Antrag #{request_id}")
    ping = support.mention if support else f"<@{interaction.guild.owner_id}>"
    await interaction.channel.send(f"{ping} **Roblox-Auszahlung #{request_id}**\nMitglied: {interaction.user.mention}\nBetrag: **{betrag:,} RLP$**\nStatus: **Offen**\nBitte im Roblox-Spiel auszahlen und danach /auszahlung-erledigt mit Antrags-ID {request_id} nutzen.".replace(",", "."))
    await interaction.response.send_message(f"Dein Antrag #{request_id} ueber {betrag:,} RLP$ wurde erstellt. Das Geld wurde bis zur Bearbeitung von deinem Bankkonto reserviert.".replace(",", "."), ephemeral=True)

@bot.tree.command(name="auszahlung-erledigt",description="Bestaetigt eine manuell ausgezahlte Roblox-RP-Auszahlung")
@app_commands.checks.has_permissions(manage_guild=True)
async def auszahlung_erledigt(interaction: discord.Interaction, antrags_id: app_commands.Range[int,1,2147483647]):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfuegbar.", ephemeral=True)
    row = db.execute("SELECT uid,amount,status FROM rp_payout_requests WHERE id=? AND gid=?", (antrags_id, str(interaction.guild.id))).fetchone()
    if not row or row[2] != "offen":
        return await interaction.response.send_message("Offener Auszahlungsantrag nicht gefunden.", ephemeral=True)
    db.execute("UPDATE rp_payout_requests SET status='ausgezahlt',completed_at=? WHERE id=? AND gid=?", (datetime.now(timezone.utc).isoformat(), antrags_id, str(interaction.guild.id)))
    db.commit()
    member = interaction.guild.get_member(int(row[0]))
    name = member.mention if member else f"<@{row[0]}>"
    await interaction.response.send_message(f"Auszahlung #{antrags_id} fuer {name} ueber {row[1]:,} RLP$ als erledigt markiert.".replace(",", "."))

@bot.tree.command(name="auszahlung-ablehnen",description="Lehnt einen Roblox-Auszahlungsantrag ab und erstattet das Geld")
@app_commands.checks.has_permissions(manage_guild=True)
async def auszahlung_ablehnen(interaction: discord.Interaction, antrags_id: app_commands.Range[int,1,2147483647], grund: str):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfuegbar.", ephemeral=True)
    row = db.execute("SELECT uid,amount,status FROM rp_payout_requests WHERE id=? AND gid=?", (antrags_id, str(interaction.guild.id))).fetchone()
    if not row or row[2] != "offen":
        return await interaction.response.send_message("Offener Auszahlungsantrag nicht gefunden.", ephemeral=True)
    ensure_wallet(interaction.guild.id, row[0])
    db.execute("UPDATE rp_wallets SET bank=bank+? WHERE gid=? AND uid=?", (row[1], str(interaction.guild.id), row[0]))
    db.execute("UPDATE rp_payout_requests SET status='abgelehnt',completed_at=? WHERE id=? AND gid=?", (datetime.now(timezone.utc).isoformat(), antrags_id, str(interaction.guild.id)))
    db.commit()
    wallet_log(interaction.guild, interaction.user.id, row[0], "Auszahlung erstattet", row[1], f"Antrag #{antrags_id}: {grund[:200]}")
    await interaction.response.send_message(f"Antrag #{antrags_id} abgelehnt. {row[1]:,} RLP$ wurden zurueckerstattet.".replace(",", "."))

@bot.tree.command(name="ueberweisen",description="Ueberweist RP-Geld an ein anderes Mitglied")
@app_commands.describe(empfaenger="Mitglied, das Geld erhalten soll",betrag="Betrag in RLP$",verwendungszweck="RP-Verwendungszweck")
async def ueberweisen(interaction: discord.Interaction,empfaenger: discord.Member,betrag: app_commands.Range[int,1,1000000],verwendungszweck: str="Private Ueberweisung"):
    if not interaction.guild:return await interaction.response.send_message("Nur auf einem Server verfuegbar.",ephemeral=True)
    if empfaenger.bot or empfaenger.id==interaction.user.id:return await interaction.response.send_message("Du kannst nur an ein anderes Mitglied ueberweisen.",ephemeral=True)
    _,bank,_=ensure_wallet(interaction.guild.id,interaction.user.id);ensure_wallet(interaction.guild.id,empfaenger.id)
    if bank<betrag:return await interaction.response.send_message("Dein Bankguthaben reicht nicht aus.",ephemeral=True)
    gid=str(interaction.guild.id);sender=str(interaction.user.id);receiver=str(empfaenger.id)
    db.execute("UPDATE rp_wallets SET bank=bank-? WHERE gid=? AND uid=?",(betrag,gid,sender))
    db.execute("UPDATE rp_wallets SET bank=bank+? WHERE gid=? AND uid=?",(betrag,gid,receiver))
    db.commit();wallet_log(interaction.guild,interaction.user.id,empfaenger.id,"Ueberweisung",betrag,verwendungszweck)
    await interaction.response.send_message(f"{betrag:,} RLP$ an {empfaenger.mention} ueberwiesen.".replace(",","."),ephemeral=True)
    await send_security_log(interaction.guild,f"RP-Ueberweisung: {interaction.user.mention} an {empfaenger.mention}: {betrag:,} RLP$".replace(",","."))

@bot.tree.command(name="gehalt",description="Holt dein RP-Berufsgehalt (einmal pro Stunde)")
async def gehalt(interaction: discord.Interaction):
    if not interaction.guild:return await interaction.response.send_message("Nur auf einem Server verfuegbar.",ephemeral=True)
    role_map=configured_job_roles(interaction.guild)
    active=[job_name for job_name,role in role_map.items() if role in interaction.user.roles]
    if len(active)!=1:return await interaction.response.send_message("Du brauchst genau einen aktiven RP-Beruf. Nutze zuerst /job.",ephemeral=True)
    job_name=active[0];amount=RP_SALARIES[job_name]
    ensure_wallet(interaction.guild.id,interaction.user.id)
    row=db.execute("SELECT last_salary FROM rp_wallets WHERE gid=? AND uid=?",(str(interaction.guild.id),str(interaction.user.id))).fetchone()
    now=datetime.now(timezone.utc)
    if row[0]:
        remaining=3600-(now-datetime.fromisoformat(row[0])).total_seconds()
        if remaining>0:return await interaction.response.send_message(f"Dein naechstes Gehalt ist in {int(remaining)//3600} Std. {(int(remaining)%3600)//60} Min. verfuegbar.",ephemeral=True)
    db.execute("UPDATE rp_wallets SET bank=bank+?,last_salary=? WHERE gid=? AND uid=?",(amount,now.isoformat(),str(interaction.guild.id),str(interaction.user.id)))
    db.commit();wallet_log(interaction.guild,interaction.user.id,None,"Gehaltszahlung",amount,job_name)
    await interaction.response.send_message(f"Gehaltszahlung fuer {job_name}: {amount:,} RLP$ aufs Bankkonto. Naechstes Gehalt in einer Stunde.".replace(",","."),ephemeral=True)

@bot.tree.command(name="rechnung",description="Stellt einem Mitglied eine RP-Rechnung")
@app_commands.describe(empfaenger="Rechnungsempfaenger",betrag="Betrag in RLP$",grund="Rechnungsgrund")
async def rechnung(interaction: discord.Interaction,empfaenger: discord.Member,betrag: app_commands.Range[int,1,1000000],grund: str):
    if not interaction.guild:return await interaction.response.send_message("Nur auf einem Server verfuegbar.",ephemeral=True)
    if empfaenger.bot or empfaenger.id==interaction.user.id or not grund.strip() or len(grund)>300:return await interaction.response.send_message("Bitte waehle ein anderes Mitglied und gib einen Grund mit maximal 300 Zeichen an.",ephemeral=True)
    ensure_wallet(interaction.guild.id,empfaenger.id)
    cur=db.execute("INSERT INTO rp_invoices(gid,issuer,debtor,amount,reason,created_at) VALUES(?,?,?,?,?,?)",(str(interaction.guild.id),str(interaction.user.id),str(empfaenger.id),betrag,grund.strip(),datetime.now(timezone.utc).isoformat()))
    db.commit();invoice_id=cur.lastrowid
    await interaction.response.send_message(f"RP-Rechnung #{invoice_id} ueber {betrag:,} RLP$ fuer {empfaenger.mention} erstellt.".replace(",","."),ephemeral=True)
    try:await empfaenger.send(f"Du hast auf {interaction.guild.name} die RP-Rechnung #{invoice_id} ueber {betrag:,} RLP$ erhalten. Grund: {grund.strip()}. Bezahle sie mit /rechnung-bezahlen und der Rechnungs-ID.".replace(",","."))
    except discord.HTTPException:pass

@bot.tree.command(name="rechnungen",description="Zeigt deine offenen RP-Rechnungen")
async def rechnungen(interaction: discord.Interaction):
    if not interaction.guild:
        return await interaction.response.send_message("Nur auf einem Server verfuegbar.",ephemeral=True)
    rows=db.execute("SELECT id,issuer,amount,reason,created_at FROM rp_invoices WHERE gid=? AND debtor=? AND status='offen' ORDER BY id DESC LIMIT 15",
                    (str(interaction.guild.id),str(interaction.user.id))).fetchall()
    if not rows:
        return await interaction.response.send_message("Du hast keine offenen RP-Rechnungen.",ephemeral=True)
    embed=discord.Embed(title="Offene RP-Rechnungen",color=discord.Color.orange())
    for invoice_id,issuer,amount,reason,created in rows:
        stamp=int(datetime.fromisoformat(created).timestamp())
        member=interaction.guild.get_member(int(issuer))
        issuer_name=member.display_name if member else "Unbekannt"
        embed.add_field(name=f"Rechnung #{invoice_id} · {amount:,} RLP$".replace(",","."),value=f"Aussteller: {issuer_name}\nGrund: {reason[:250]}\nErstellt: <t:{stamp}:d>\nBezahlen: /rechnung-bezahlen rechnungs_id:{invoice_id}",inline=False)
    await interaction.response.send_message(embed=embed,ephemeral=True)

@bot.tree.command(name="rechnung-bezahlen",description="Bezahlt eine offene RP-Rechnung vom Bankkonto")
async def rechnung_bezahlen(interaction: discord.Interaction,rechnungs_id: app_commands.Range[int,1,2147483647]):
    if not interaction.guild:return await interaction.response.send_message("Nur auf einem Server verfuegbar.",ephemeral=True)
    row=db.execute("SELECT issuer,debtor,amount,status FROM rp_invoices WHERE id=? AND gid=?",(rechnungs_id,str(interaction.guild.id))).fetchone()
    if not row or row[1]!=str(interaction.user.id):return await interaction.response.send_message("Rechnung nicht gefunden oder nicht fuer dich bestimmt.",ephemeral=True)
    issuer,debtor,amount,status=row
    if status!="offen":return await interaction.response.send_message("Diese Rechnung ist nicht mehr offen.",ephemeral=True)
    ensure_wallet(interaction.guild.id,issuer);_,bank,_=ensure_wallet(interaction.guild.id,interaction.user.id)
    if bank<amount:return await interaction.response.send_message("Dein Bankguthaben reicht nicht aus.",ephemeral=True)
    gid=str(interaction.guild.id)
    db.execute("UPDATE rp_wallets SET bank=bank-? WHERE gid=? AND uid=?",(amount,gid,debtor))
    db.execute("UPDATE rp_wallets SET bank=bank+? WHERE gid=? AND uid=?",(amount,gid,issuer))
    db.execute("UPDATE rp_invoices SET status='bezahlt',paid_at=? WHERE id=? AND gid=?",(datetime.now(timezone.utc).isoformat(),rechnungs_id,gid))
    db.commit();wallet_log(interaction.guild,interaction.user.id,issuer,"Rechnung bezahlt",amount,f"Rechnung #{rechnungs_id}")
    await interaction.response.send_message(f"Rechnung #{rechnungs_id} ueber {amount:,} RLP$ bezahlt.".replace(",","."),ephemeral=True)

@bot.tree.command(name="geld-anpassen",description="Verwaltet das RP-Guthaben eines Mitglieds")
@app_commands.checks.has_permissions(manage_guild=True)
@app_commands.choices(kontoart=[app_commands.Choice(name="Bank",value="bank"),app_commands.Choice(name="Bargeld",value="cash")])
async def geld_anpassen(interaction: discord.Interaction,mitglied: discord.Member,kontoart: app_commands.Choice[str],betrag: app_commands.Range[int,-1000000,1000000],grund: str):
    if not interaction.guild:return await interaction.response.send_message("Nur auf einem Server verfuegbar.",ephemeral=True)
    if mitglied.bot or betrag==0 or not grund.strip() or len(grund)>300:return await interaction.response.send_message("Bitte gib ein Mitglied, einen Betrag ungleich 0 und einen Grund an.",ephemeral=True)
    ensure_wallet(interaction.guild.id,mitglied.id);column=kontoart.value
    current=db.execute(f"SELECT {column} FROM rp_wallets WHERE gid=? AND uid=?",(str(interaction.guild.id),str(mitglied.id))).fetchone()[0]
    updated=current+betrag
    if updated<0 or updated>100000000:return await interaction.response.send_message("Das Ergebnis muss zwischen 0 und 100.000.000 RLP$ liegen.",ephemeral=True)
    db.execute(f"UPDATE rp_wallets SET {column}=? WHERE gid=? AND uid=?",(updated,str(interaction.guild.id),str(mitglied.id)))
    db.commit();wallet_log(interaction.guild,interaction.user.id,mitglied.id,"Admin-Geldanpassung",abs(betrag),f"{column}: {betrag}; {grund.strip()}")
    await interaction.response.send_message(f"RP-Konto von {mitglied.mention} angepasst. Neuer Stand: {updated:,} RLP$.".replace(",","."),ephemeral=True)
    await send_security_log(interaction.guild,f"RP-Geld angepasst: {mitglied.mention}, Admin {interaction.user.mention}, {betrag:+,} RLP$, Grund: {grund.strip()}".replace(",","."))

@bot.tree.command(name="transaktionsverlauf",description="Zeigt deine letzten RP-Geldbewegungen")
async def transaktionsverlauf(interaction: discord.Interaction):
    if not interaction.guild:return await interaction.response.send_message("Nur auf einem Server verfuegbar.",ephemeral=True)
    ensure_wallet(interaction.guild.id,interaction.user.id)
    rows=db.execute("SELECT kind,amount,note,created_at FROM rp_transactions WHERE gid=? AND (actor=? OR target=?) ORDER BY id DESC LIMIT 10",(str(interaction.guild.id),str(interaction.user.id),str(interaction.user.id))).fetchall()
    if not rows:return await interaction.response.send_message("Du hast noch keine RP-Transaktionen.",ephemeral=True)
    embed=discord.Embed(title="Letzte RP-Transaktionen",color=discord.Color.gold())
    for kind,amount,note,created in rows:
        stamp=int(datetime.fromisoformat(created).timestamp())
        embed.add_field(name=f"{kind} · {amount:,} RLP$".replace(",","."),value=f"{note or 'Kein Verwendungszweck'} · <t:{stamp}:R>",inline=False)
    await interaction.response.send_message(embed=embed,ephemeral=True)


# Start erst nach Definition aller Discord-Views und Commands
threading.Thread(target=lambda: bot.run(TOKEN), daemon=True).start()
serve(web, host="0.0.0.0", port=int(os.getenv("PORT", "10000")))
