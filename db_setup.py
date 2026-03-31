#!/usr/bin/env python3
"""
db_setup.py
-----------
Crea il database SQLite nuoto.db e importa tutti i dati dai CSV generati
dalla pipeline nuoto_sardegna_pb.py.

Schema:
  atleti        — anagrafica atleti (nome, anno nascita, naz)
  societa       — società sportive
  gare          — tipologie di gara (distanza, stile, vasca, categoria, sesso)
  competizioni  — manifestazioni (es. "5^ PROVA CIRCUITO REGIONALE ESORDIENTI A")
  risultati     — tutti i tempi individuali
  personal_best — VIEW: miglior tempo per atleta/gara/vasca
"""

import re
import sqlite3
from pathlib import Path
import pandas as pd


def _stagione(nome: str) -> str:
    """Deduce la stagione agonistica dal nome della competizione.
    Es. '5^ PROVA CIRCUITO REGIONALE ESORDIENTI A' (2025/2026) -> '2025-2026'
    Usa l'anno a 4 cifre presente nel nome, oppure la stagione corrente.
    """
    anni = re.findall(r"20\d{2}", nome)
    if anni:
        a = int(anni[0])
        # La stagione inizia a ottobre: es. 2025 -> stagione 2025-2026
        return f"{a}-{a+1}"
    return "sconosciuta"

DB_PATH = Path("nuoto.db")
CSV_TEMPI = Path("output/tutti_i_tempi.csv")

# ─── Schema ───────────────────────────────────────────────────────────────────

DDL = """
PRAGMA foreign_keys = ON;
PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS societa (
    id   INTEGER PRIMARY KEY,
    nome TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS atleti (
    id        INTEGER PRIMARY KEY,
    nome      TEXT    NOT NULL,
    anno      INTEGER NOT NULL,
    naz       TEXT    NOT NULL DEFAULT 'ITA',
    UNIQUE (nome, anno)
);

CREATE TABLE IF NOT EXISTS gare (
    id         INTEGER PRIMARY KEY,
    distanza   TEXT NOT NULL,   -- es. "50m", "100m"
    stile      TEXT NOT NULL,   -- es. "Stile Libero", "Dorso"
    evento     TEXT NOT NULL,   -- es. "50m Stile Libero"
    vasca      TEXT NOT NULL,   -- "25m" | "50m"
    categoria  TEXT NOT NULL,   -- "EA" | "EB"
    sesso      TEXT NOT NULL,   -- "M" | "F"
    UNIQUE (evento, vasca, categoria, sesso)
);

CREATE TABLE IF NOT EXISTS competizioni (
    id        INTEGER PRIMARY KEY,
    nome      TEXT    NOT NULL,
    stagione  TEXT,                   -- es. "2024-2025"
    data_anno INTEGER,                -- anno della gara (dal URL del PDF)
    data_mese INTEGER,                -- mese della gara (dal URL del PDF)
    UNIQUE (nome, data_anno, data_mese)
);

CREATE TABLE IF NOT EXISTS risultati (
    id             INTEGER PRIMARY KEY,
    atleta_id      INTEGER NOT NULL REFERENCES atleti(id),
    societa_id     INTEGER NOT NULL REFERENCES societa(id),
    gara_id        INTEGER NOT NULL REFERENCES gare(id),
    competizione_id INTEGER NOT NULL REFERENCES competizioni(id),
    pos            INTEGER,
    tempo_str      TEXT    NOT NULL,
    tempo_sec      REAL    NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_ris_atleta  ON risultati(atleta_id);
CREATE INDEX IF NOT EXISTS idx_ris_gara    ON risultati(gara_id);
CREATE INDEX IF NOT EXISTS idx_ris_tempo   ON risultati(tempo_sec);

-- VIEW: personal best per atleta e gara
CREATE VIEW IF NOT EXISTS personal_best AS
SELECT
    a.nome        AS atleta,
    a.anno        AS anno_nascita,
    a.naz         AS naz,
    s.nome        AS societa,
    g.categoria,
    g.sesso,
    g.evento,
    g.vasca,
    r.tempo_str   AS pb_tempo,
    r.tempo_sec   AS pb_sec,
    c.nome        AS competizione
FROM risultati r
JOIN atleti      a ON a.id = r.atleta_id
JOIN societa     s ON s.id = r.societa_id
JOIN gare        g ON g.id = r.gara_id
JOIN competizioni c ON c.id = r.competizione_id
WHERE r.id IN (
    SELECT id FROM risultati r2
    WHERE r2.atleta_id = r.atleta_id
      AND r2.gara_id   = r.gara_id
    ORDER BY r2.tempo_sec ASC
    LIMIT 1
);
"""

# ─── Import ───────────────────────────────────────────────────────────────────

def get_or_insert(cur: sqlite3.Cursor, table: str, key_col: str, value: str) -> int:
    cur.execute(f"SELECT id FROM {table} WHERE {key_col} = ?", (value,))
    row = cur.fetchone()
    if row:
        return row[0]
    cur.execute(f"INSERT INTO {table} ({key_col}) VALUES (?)", (value,))
    return cur.lastrowid


def load_data(conn: sqlite3.Connection, df: pd.DataFrame):
    cur = conn.cursor()

    for _, row in df.iterrows():
        # Lookup / insert dimensioni
        soc_id = get_or_insert(cur, "societa", "nome", row["club"])

        # Competizione — chiave univoca: (nome, data_anno, data_mese)
        data_anno = int(row["data_anno"]) if pd.notna(row.get("data_anno")) else None
        data_mese = int(row["data_mese"]) if pd.notna(row.get("data_mese")) else None
        cur.execute(
            "SELECT id FROM competizioni WHERE nome = ? AND data_anno IS ? AND data_mese IS ?",
            (row["source"], data_anno, data_mese)
        )
        r = cur.fetchone()
        if r:
            comp_id = r[0]
        else:
            stagione = _stagione(row["source"])
            cur.execute(
                "INSERT INTO competizioni (nome, stagione, data_anno, data_mese) VALUES (?, ?, ?, ?)",
                (row["source"], stagione, data_anno, data_mese)
            )
            comp_id = cur.lastrowid

        cur.execute(
            "SELECT id FROM atleti WHERE nome = ? AND anno = ?",
            (row["full_name"], int(row["year"]))
        )
        r = cur.fetchone()
        if r:
            atl_id = r[0]
        else:
            cur.execute(
                "INSERT INTO atleti (nome, anno, naz) VALUES (?, ?, ?)",
                (row["full_name"], int(row["year"]), row["nat"])
            )
            atl_id = cur.lastrowid

        cur.execute(
            "SELECT id FROM gare WHERE evento = ? AND vasca = ? AND categoria = ? AND sesso = ?",
            (row["event"], row["pool"], row["category"], row["gender"])
        )
        r = cur.fetchone()
        if r:
            gara_id = r[0]
        else:
            cur.execute(
                "INSERT INTO gare (distanza, stile, evento, vasca, categoria, sesso) VALUES (?,?,?,?,?,?)",
                (row["distance"], row["stroke"], row["event"],
                 row["pool"], row["category"], row["gender"])
            )
            gara_id = cur.lastrowid

        cur.execute(
            "INSERT INTO risultati (atleta_id, societa_id, gara_id, competizione_id, pos, tempo_str, tempo_sec) "
            "VALUES (?, ?, ?, ?, ?, ?, ?)",
            (atl_id, soc_id, gara_id, comp_id,
             int(row["pos"]) if pd.notna(row["pos"]) else None,
             row["time_str"], float(row["time_sec"]))
        )

    conn.commit()


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    if not CSV_TEMPI.exists():
        print(f"File non trovato: {CSV_TEMPI}")
        print("Esegui prima: python nuoto_sardegna_pb.py")
        return

    df = pd.read_csv(CSV_TEMPI)
    print(f"Righe da importare: {len(df)}")

    conn = sqlite3.connect(DB_PATH)
    conn.executescript(DDL)

    # Migrazione: se lo schema di competizioni è obsoleto (UNIQUE su solo nome),
    # chiudi e ricrea il DB da zero.
    has_old = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name='competizioni'"
    ).fetchone()
    if has_old and "UNIQUE (nome, data_anno" not in has_old[0]:
        conn.close()
        DB_PATH.unlink()
        conn = sqlite3.connect(DB_PATH)
        conn.executescript(DDL)

    # Svuota le tabelle dati (mantiene lo schema e la view)
    conn.executescript("""
        DELETE FROM risultati;
        DELETE FROM atleti;
        DELETE FROM societa;
        DELETE FROM gare;
        DELETE FROM competizioni;
    """)
    print("Tabelle svuotate.")

    # Disabilita FK durante il bulk insert (riabilitato dopo con verifica)
    conn.execute("PRAGMA foreign_keys = OFF")
    print("Inserimento dati in corso...")
    load_data(conn, df)
    conn.execute("PRAGMA foreign_keys = ON")

    # Statistiche finali
    cur = conn.cursor()
    for table in ["atleti", "societa", "gare", "competizioni", "risultati"]:
        cur.execute(f"SELECT COUNT(*) FROM {table}")
        print(f"  {table:<15} {cur.fetchone()[0]:>6} righe")

    print()
    print("Esempio personal_best (top 5 EA Femmine 50m Stile Libero vasca 25m):")
    cur.execute("""
        SELECT atleta, anno_nascita, societa, pb_tempo
        FROM personal_best
        WHERE categoria='EA' AND sesso='F' AND evento='50m Stile Libero' AND vasca='25m'
        ORDER BY pb_sec ASC LIMIT 5
    """)
    for r in cur.fetchall():
        print(f"  {r[3]:>8}  {r[0]:<30} ({r[1]})  {r[2]}")

    conn.close()
    print(f"\nDB salvato in: {DB_PATH.resolve()}")


if __name__ == "__main__":
    main()
