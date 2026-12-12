"""PortGuard Twin — moteur de décision (P3).

Assemble : configuration, journal SQLite, client MQTT, moteur, WebSocket du twin.
Contrat des messages : docs/contrat_mqtt.md · Règles : docs/backbone.md

Lancer (depuis engine/) :  uvicorn app.main:app --reload
Le serveur écoute sur 127.0.0.1 : ne pas ajouter --host 0.0.0.0 (le PC de démo est le PC sûreté).
"""
from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

from .configuration import charger_config
from .journal import Journal
from .moteur import Moteur
from .mqtt_client import ClientMqtt

RACINE = Path(__file__).resolve().parents[2]
load_dotenv(RACINE / ".env")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s : %(message)s")
log = logging.getLogger("portguard")

CONFIG = charger_config(RACINE / "config" / "port_config.json")
PERIODE_TICK_S = 0.5
TAILLE_MAX_MESSAGE_TWIN = 1024
HOTES_LOCAUX = {"localhost", "127.0.0.1", "::1"}


def origine_autorisee(origine: str | None) -> bool:
    """Un navigateur envoie l'en-tête Origin. Sans ce contrôle, n'importe quel site ouvert
    dans le navigateur de l'opérateur pourrait envoyer « executer » à ws://localhost:8000/ws
    (détournement de WebSocket entre sites). Un client sans navigateur n'envoie pas d'Origin."""
    if origine is None:
        return True
    supplementaires = {o.strip() for o in os.getenv("ALLOWED_ORIGINS", "").split(",") if o.strip()}
    if origine in supplementaires:
        return True
    return urlparse(origine).hostname in HOTES_LOCAUX


class Diffuseur:
    """Liste des pages du twin connectées au WebSocket."""

    def __init__(self):
        self._connexions: set[WebSocket] = set()
        self._taches: set[asyncio.Task] = set()

    def ajouter(self, ws: WebSocket) -> None:
        self._connexions.add(ws)

    def retirer(self, ws: WebSocket) -> None:
        self._connexions.discard(ws)

    def planifier(self, etat: dict) -> None:
        """Appelable depuis la boucle asyncio (appelé via call_soon_threadsafe)."""
        tache = asyncio.ensure_future(self.diffuser(etat))
        self._taches.add(tache)
        tache.add_done_callback(self._taches.discard)

    async def diffuser(self, etat: dict) -> None:
        texte = json.dumps(etat, ensure_ascii=False)
        for ws in list(self._connexions):
            try:
                await ws.send_text(texte)
            except Exception:
                self._connexions.discard(ws)


def _creer_client_mqtt(moteur: Moteur) -> ClientMqtt | None:
    hote = os.getenv("MQTT_HOST", "")
    utilisateur, mot_de_passe = os.getenv("MQTT_USER_ENGINE", ""), os.getenv("MQTT_PASS_ENGINE", "")
    if not hote or "xxxx" in hote or not utilisateur or mot_de_passe in {"", "a-remplir"}:
        log.warning("Identifiants HiveMQ absents du .env : le moteur démarre SANS MQTT "
                    "(le twin s'affiche, mais aucun capteur ni aucune commande).")
        return None
    return ClientMqtt(
        hote, int(os.getenv("MQTT_PORT", "8883")), utilisateur, mot_de_passe,
        os.getenv("TOPIC_PREFIX", "portguard"), moteur.on_message,
        tls=os.getenv("MQTT_TLS", "1") != "0",
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    boucle = asyncio.get_running_loop()
    diffuseur = Diffuseur()
    db = Path(os.getenv("DB_PATH", "engine/portguard.db"))
    journal = Journal(db if db.is_absolute() else RACINE / db, session=int(time.time()))
    client: ClientMqtt | None = None

    moteur = Moteur(
        CONFIG, journal,
        publier=lambda topic, charge, qos: client.publier(topic, charge, qos) if client else False,
        sur_changement=lambda etat: boucle.call_soon_threadsafe(diffuseur.planifier, etat),
        prefixe=os.getenv("TOPIC_PREFIX", "portguard"),
    )
    client = _creer_client_mqtt(moteur)
    if client:
        client.demarrer()

    async def boucle_tick():
        while True:
            moteur.tick()
            await asyncio.sleep(PERIODE_TICK_S)

    tache_tick = asyncio.create_task(boucle_tick())
    app.state.moteur, app.state.diffuseur, app.state.mqtt = moteur, diffuseur, client
    try:
        yield
    finally:
        tache_tick.cancel()
        if client:
            client.arreter()
        journal.fermer()


app = FastAPI(title="PortGuard Twin — moteur de décision", lifespan=lifespan)


@app.get("/api/sante")
def sante():
    """État du moteur pour le diagnostic (aucune donnée sensible)."""
    client = app.state.mqtt
    return {"mqtt_configure": client is not None, "mqtt_connecte": bool(client and client.connecte),
            "noeuds": app.state.moteur.etat()["noeuds"]}


@app.websocket("/ws")
async def ws_twin(ws: WebSocket):
    """Canal temps réel avec la page du digital twin."""
    if not origine_autorisee(ws.headers.get("origin")):
        log.warning("WebSocket refusé : origine %r", ws.headers.get("origin"))
        await ws.close(code=1008)
        return
    await ws.accept()
    moteur: Moteur = ws.app.state.moteur
    diffuseur: Diffuseur = ws.app.state.diffuseur
    diffuseur.ajouter(ws)
    try:
        await ws.send_text(json.dumps(moteur.etat(), ensure_ascii=False))  # état complet dès la connexion
        while True:
            texte = await ws.receive_text()
            try:
                message = json.loads(texte) if len(texte) <= TAILLE_MAX_MESSAGE_TWIN else None
            except ValueError:
                message = None
            moteur.on_message_twin(message)  # valide, puis exécute ou rejette en journalisant
    except WebSocketDisconnect:
        pass
    finally:
        diffuseur.retirer(ws)


# Le moteur sert aussi la page du digital twin (dossier twin/).
# Déclaré en dernier pour ne pas masquer la route /ws.
app.mount("/", StaticFiles(directory=RACINE / "twin", html=True), name="twin")
