# RLP RP Community Bot

Discord-Bot mit Roblox-Profilverifizierung, privatem Admin-Dashboard, KI-Support (OpenAI API), Tickets, Counting, Willkommensnachrichten, Ankuendigungen und Roblox-Spielstatus.

## Render-Setup
1. Repository in Render verbinden und das Blueprint render.yaml deployen.
2. In Render Environment eintragen: DISCORD_TOKEN, ADMIN_USERNAME, ADMIN_PASSWORD, OPENAI_API_KEY (optional), ROBLOX_PLACE_ID (Place-ID des Roblox-Spiels).
3. FLASK_SECRET_KEY wird automatisch generiert.
4. Im Discord Developer Portal Server Members Intent und Message Content Intent aktivieren.
5. Bot mit OAuth2-Scopes bot und applications.commands einladen. Berechtigungen: Manage Roles, Manage Channels, View Channels, Send Messages, Embed Links, Read Message History.
6. Nach dem Deploy die Render-Service-URL oeffnen und mit ADMIN_USERNAME und ADMIN_PASSWORD anmelden.
7. Im Dashboard die Discord-IDs fuer Verifizierungsrolle, Willkommenskanal, Counting-Kanal, Roblox-Status-Voicekanal, Ankuendigungskanal und KI-Kanal eintragen.
8. Bot-Rolle in Discord ueber die Verifizierungsrolle verschieben.

## Slash-Commands
- /verify username und /verifycheck
- /ticketpanel (Admin)
- /ask frage
- /serverstatus

## Sicherheit
Niemals Bot-Token, OpenAI-Key oder Admin-Passwort in GitHub committen. Nur Render Environment verwenden. Roblox-Verifizierung nutzt einen temporaeren Code in der oeffentlichen Profilbeschreibung; sie fragt niemals nach Passwort, Cookie oder Login-Code.

## Hinweise
Der Roblox-Status nutzt die oeffentliche Roblox-Games-API und zeigt Spielverfuegbarkeit/Spielerzahl, nicht den Zustand eines einzelnen privaten Servers. Fuer dauerhaftes Hosting einen bezahlten Render-Web-Service nutzen; kostenlose Instanzen koennen schlafen. SQLite ist fuer eine einzelne Instanz vorgesehen; vor Skalierung Backups und PostgreSQL ergaenzen.
