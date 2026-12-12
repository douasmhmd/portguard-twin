"""Journal SQLite du moteur (P3) : événements, commandes et accusés de réception.

Règles de sécurité et de minimisation des données :
  - requêtes toujours paramétrées (les données viennent du réseau, jamais concaténées en SQL) ;
  - aucune donnée personnelle : zones, identifiants de drones et de commandes seulement ;
  - les textes sont assainis avant écriture (voir `nettoyer`) : ils sont renvoyés au twin ;
  - une colonne `session` rend les identifiants I1, R1, C1 uniques d'un lancement à l'autre.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
from pathlib import Path

# Catalogue des événements (backbone.md, section 9).
EVENEMENTS = {
    "DRONE_AMI", "VIOLATION", "SUSPECT", "INTRUS", "RECOMMANDATION",
    "COMMANDE_ENVOYEE", "ACK_OK", "ACK_ECHEC", "NOEUD_EN_LIGNE",
    "NOEUD_HORS_LIGNE", "DONNEE_REJETEE", "INCIDENT_CLOS",
}

_INTERDIT = re.compile(r"[^\w\s.,:;()=/%+\-·≥≤'’]")
LONGUEUR_MAX_TEXTE = 200


def nettoyer(texte: object) -> str:
    """Assainit un texte venant du réseau : retire les caractères de contrôle et ceux
    qui servent aux injections HTML (< > & ") puis limite la longueur."""
    brut = str(texte).replace("\n", " ").replace("\r", " ")
    return _INTERDIT.sub("?", brut)[:LONGUEUR_MAX_TEXTE]


SCHEMA = """
CREATE TABLE IF NOT EXISTS evenements (
    n       INTEGER PRIMARY KEY AUTOINCREMENT,
    session INTEGER NOT NULL,
    ts      INTEGER NOT NULL,
    type    TEXT    NOT NULL,
    zone    TEXT,
    texte   TEXT    NOT NULL
);
CREATE TABLE IF NOT EXISTS commandes (
    n              INTEGER PRIMARY KEY AUTOINCREMENT,
    session        INTEGER NOT NULL,
    id             TEXT    NOT NULL,
    ts             INTEGER NOT NULL,
    recommandation TEXT,
    zone           TEXT,
    actions        TEXT    NOT NULL,
    statut         TEXT    NOT NULL,
    delai_ms       INTEGER,
    detail         TEXT
);
CREATE TABLE IF NOT EXISTS acks (
    n        INTEGER PRIMARY KEY AUTOINCREMENT,
    session  INTEGER NOT NULL,
    ts       INTEGER NOT NULL,
    commande TEXT    NOT NULL,
    ok       INTEGER NOT NULL,
    detail   TEXT
);
CREATE INDEX IF NOT EXISTS idx_evenements_ts ON evenements(ts);
"""


class Journal:
    """Accès SQLite partagé entre le thread MQTT, la boucle asyncio et le temporisateur."""

    def __init__(self, chemin: str | Path, session: int):
        self.session = session
        if str(chemin) != ":memory:":
            Path(chemin).parent.mkdir(parents=True, exist_ok=True)
        self._verrou = threading.Lock()
        self._db = sqlite3.connect(str(chemin), check_same_thread=False)
        self._db.executescript(SCHEMA)
        self._db.commit()

    def evenement(self, ts: int, type_: str, zone: str | None, texte: str) -> dict:
        if type_ not in EVENEMENTS:
            raise ValueError(f"événement hors catalogue : {type_}")
        texte = nettoyer(texte)
        with self._verrou:
            self._db.execute(
                "INSERT INTO evenements (session, ts, type, zone, texte) VALUES (?, ?, ?, ?, ?)",
                (self.session, ts, type_, zone, texte),
            )
            self._db.commit()
        return {"ts": ts, "type": type_, "zone": zone, "texte": texte}

    def commande_envoyee(self, id_: str, ts: int, reco: str | None, zone: str | None,
                         actions: list[str], statut: str, detail: str | None = None) -> None:
        with self._verrou:
            self._db.execute(
                "INSERT INTO commandes (session, id, ts, recommandation, zone, actions, statut, detail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (self.session, id_, ts, reco, zone, json.dumps(actions), statut,
                 nettoyer(detail) if detail else None),
            )
            self._db.commit()

    def commande_resultat(self, id_: str, statut: str, delai_ms: int | None, detail: str | None) -> None:
        with self._verrou:
            self._db.execute(
                "UPDATE commandes SET statut = ?, delai_ms = ?, detail = ? WHERE session = ? AND id = ?",
                (statut, delai_ms, nettoyer(detail) if detail else None, self.session, id_),
            )
            self._db.commit()

    def ack(self, ts: int, commande: str, ok: bool, detail: str | None) -> None:
        with self._verrou:
            self._db.execute(
                "INSERT INTO acks (session, ts, commande, ok, detail) VALUES (?, ?, ?, ?, ?)",
                (self.session, ts, nettoyer(commande), int(ok), nettoyer(detail) if detail else None),
            )
            self._db.commit()

    def derniers_evenements(self, nombre: int = 20) -> list[dict]:
        """Les `nombre` derniers événements de la session, du plus ancien au plus récent."""
        with self._verrou:
            lignes = self._db.execute(
                "SELECT ts, type, zone, texte FROM evenements WHERE session = ? ORDER BY n DESC LIMIT ?",
                (self.session, nombre),
            ).fetchall()
        return [{"ts": ts, "type": t, "zone": z, "texte": x} for ts, t, z, x in reversed(lignes)]

    def lignes(self, table: str) -> list[tuple]:
        """Lecture brute d'une table du journal (tests et audit)."""
        if table not in {"evenements", "commandes", "acks"}:
            raise ValueError(table)
        with self._verrou:
            return self._db.execute(f"SELECT * FROM {table} ORDER BY n").fetchall()  # noqa: S608

    def fermer(self) -> None:
        with self._verrou:
            self._db.close()
