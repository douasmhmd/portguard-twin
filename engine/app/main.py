"""PortGuard Twin — moteur de décision (P3).

Squelette : la structure est fixée, chaque TODO est une tâche de P3.
Contrat des messages : docs/contrat_mqtt.md
"""
import json
from pathlib import Path

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles

RACINE = Path(__file__).resolve().parents[2]
CONFIG = json.loads((RACINE / "config" / "port_config.json").read_text(encoding="utf-8"))

app = FastAPI(title="PortGuard Twin — moteur de décision")

# TODO P3 : charger le .env (python-dotenv)
# TODO P3 : connexion MQTT en TLS (paho-mqtt) et abonnement aux topics du contrat
# TODO P3 : état des zones en mémoire + journal SQLite


@app.websocket("/ws")
async def ws_twin(ws: WebSocket):
    """Canal temps réel avec la page du digital twin."""
    await ws.accept()
    # TODO P3 : envoyer {"type": "etat", ...} à chaque changement
    try:
        while True:
            message = json.loads(await ws.receive_text())
            # TODO P3 : {"type": "executer", "reco_id": ...} -> publier la commande sur MQTT
            _ = message
    except WebSocketDisconnect:
        pass


# Le moteur sert aussi la page du digital twin (dossier twin/).
# Déclaré en dernier pour ne pas masquer la route /ws.
app.mount("/", StaticFiles(directory=RACINE / "twin", html=True), name="twin")
