import os, threading, asyncio, sqlite3, secrets, re
from datetime import datetime, timezone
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
 r=db.execute("SELECT v FROM settings WHERE k=?",(k,)).fetchone(); return r[0] if r else ""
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
 if not AI_KEY:return "KI-Support ist noch nicht eingerichtet. Bitte erstelle ein Ticket."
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
  owner=int(i.channel.topic.split(":")[1]) if i.channel.topic and i.channel.topic.startswith("owner:") else 0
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
  await ch.send(f"{i.user.mention} Beschreibe dein Anliegen. Das Team hilft dir bald.",view=TicketClose())
  await i.response.send_message("Ticket erstellt: "+ch.mention,ephemeral=True)
@bot.event
async def on_ready():
 global loop; loop=asyncio.get_running_loop(); bot.add_view(Ticket()); bot.add_view(TicketClose())
 if not getattr(bot,"synced",False): await bot.tree.sync(); bot.synced=True
 print("Bot online",bot.user)
 if not status_update.is_running(): status_update.start()
@tasks.loop(minutes=2)
async def status_update():
 ch=bot.get_channel(int(cfg("status_channel") or 0)) if cfg("status_channel") else None
 if isinstance(ch,discord.VoiceChannel) and PLACE:
  try:
   state,players=await game_info(); name="🎮 Roblox: "+state+" | "+str(players)+" Spieler"
   if ch.name!=name[:95]:await ch.edit(name=name[:95])
  except Exception as error:print("Statusfehler",error)
@bot.event
async def on_message(m):
 if m.author.bot:return
 if cfg("counting_channel") and m.channel.id==int(cfg("counting_channel")) and m.content.strip().isdigit():
  number=int(m.content.strip()); row=db.execute("SELECT n,last,best FROM counts WHERE gid=?",(str(m.guild.id),)).fetchone()
  current,last,best=(row[0],row[1],row[2]) if row else (0,"",0)
  if str(m.author.id)==str(last) or number!=current+1:await m.add_reaction("❌");return
  current+=1;best=max(best,current);db.execute("INSERT OR REPLACE INTO counts VALUES(?,?,?,?)",(str(m.guild.id),current,str(m.author.id),best));db.commit();await m.add_reaction("✅");return
 if AI_KEY and cfg("ai_channel") and m.channel.id==int(cfg("ai_channel")):
  async with m.channel.typing():reply=await answer(m.content)
  await m.reply(reply,mention_author=False)
@bot.event
async def on_member_join(m):
 ch=m.guild.get_channel(int(cfg("welcome_channel") or 0)) if cfg("welcome_channel") else None
 if ch:\n  text=cfg("welcome_text") or "Willkommen {user} auf {server}!"\n  await ch.send(text.replace("{user}",m.mention).replace("{server}",m.guild.name))
@bot.tree.command(name="verify",description="Roblox-Profil verifizieren")
async def verify(i:discord.Interaction,username:str):
 await i.response.defer(ephemeral=True); p=await roblox(username)
 if not p:return await i.followup.send("Roblox-Nutzer nicht gefunden.",ephemeral=True)
 code="RLP-"+secrets.token_hex(4).upper(); db.execute("INSERT OR REPLACE INTO verify VALUES(?,?,?,?)",(str(i.user.id),str(p["id"]),p["name"],code));db.commit()
 profile_id=p["id"]; await i.followup.send("Fuege "+code+" in deine oeffentliche Roblox-Profilbeschreibung ein: https://www.roblox.com/users/"+str(profile_id)+"/profile. Danach /verifycheck nutzen. Niemals Passwort oder Cookie teilen.",ephemeral=True)
@bot.tree.command(name="verifycheck",description="Roblox-Code pruefen")
async def verifycheck(i:discord.Interaction):
 row=db.execute("SELECT rid,name,code FROM verify WHERE uid=?",(str(i.user.id),)).fetchone()
 if not row:return await i.response.send_message("Zuerst /verify nutzen.",ephemeral=True)
 p=await roblox(row[1])
 if not p or str(p["id"])!=row[0] or row[2] not in (p.get("description") or ""):return await i.response.send_message("Code nicht gefunden.",ephemeral=True)
 role=i.guild.get_role(int(cfg("verified_role") or 0)) if cfg("verified_role") else None
 if not role:return await i.response.send_message("Verifizierungsrolle im Dashboard einstellen.",ephemeral=True)
 await i.user.add_roles(role);db.execute("DELETE FROM verify WHERE uid=?",(str(i.user.id),));db.commit()
 await i.response.send_message("Erfolgreich verifiziert!",ephemeral=True)
@bot.tree.command(name="ticketpanel",description="Ticket-Panel senden")
@app_commands.checks.has_permissions(manage_guild=True)
async def ticketpanel(i:discord.Interaction):
 await i.channel.send("RLP RP Support – klicke zum Erstellen eines Tickets.",view=Ticket());await i.response.send_message("Panel gesendet.",ephemeral=True)
@bot.tree.command(name="ask",description="KI-Support fragen")
async def ask(i:discord.Interaction,frage:str):
 await i.response.defer(ephemeral=True);await i.followup.send(await answer(frage),ephemeral=True)
@bot.tree.command(name="serverstatus",description="Roblox-Spielstatus anzeigen")
async def serverstatus(i:discord.Interaction):
 state,players=await game_info()
 await i.response.send_message("Roblox-Spiel: **"+state+"** | Spieler: **"+str(players)+"**",ephemeral=True)
web=Flask(__name__);web.secret_key=SECRET;web.config["SESSION_COOKIE_HTTPONLY"]=True;web.config["SESSION_COOKIE_SECURE"]=True
PAGE="""<h1>RLP RP Admin Dashboard</h1><p>Privater Adminbereich</p><form method=post action=/save><input name=csrf value={{csrf}} type=hidden>{% for k in keys %}<p>{{k}} <input name={{k}} value={{values[k]}}></p>{% endfor %}<p>Willkommensnachricht</p><textarea name=welcome_text>{{values.welcome_text}}</textarea><button>Speichern</button></form><form method=post action=/announce><input name=csrf value={{csrf}} type=hidden><textarea name=text placeholder=Ankuendigung></textarea><button>Ankuendigung senden</button></form><a href=/logout>Abmelden</a>"""
@web.get("/health")
def health():return {"ok":True}
@web.route("/",methods=["GET","POST"])
def login():
 if request.method=="POST" and request.form.get("user")==ADMIN and secrets.compare_digest(request.form.get("password",""),PASSWORD):session["admin"]=True;session["csrf"]=secrets.token_hex(16);return redirect("/dashboard")
 return "<h1>RLP RP Admin Login</h1><form method=post><input name=user placeholder=Benutzer><input name=password type=password placeholder=Passwort><button>Login</button></form>"
@web.get("/dashboard")
def dashboard():
 if not session.get("admin"):return redirect("/")
 keys=["verified_role","support_role","ticket_category","welcome_channel","counting_channel","status_channel","announcement_channel","ai_channel"];values={k:cfg(k) for k in keys};values["welcome_text"]=cfg("welcome_text");return render_template_string(PAGE,keys=keys,values=values,csrf=session["csrf"])
@web.post("/save")
def save():
 if not session.get("admin") or request.form.get("csrf")!=session.get("csrf"):return "Forbidden",403
 for k in ["verified_role","support_role","ticket_category","welcome_channel","counting_channel","status_channel","announcement_channel","ai_channel"]:put(k,request.form.get(k,""))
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
if __name__=="__main__":
 threading.Thread(target=lambda:bot.run(TOKEN),daemon=True).start()
 serve(web,host="0.0.0.0",port=int(os.getenv("PORT","10000")))