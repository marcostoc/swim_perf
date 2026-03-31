#!/usr/bin/env python3
"""
nuoto_sardegna_pb.py
--------------------
Scarica i risultati delle gare Esordienti A e B da nuotosardegna.it,
estrae i tempi da PDF, calcola i personal best per atleta e gara,
salva CSV/Excel e genera grafici di comparazione.

Uso:
    python nuoto_sardegna_pb.py              # pipeline completa
    python nuoto_sardegna_pb.py --test-pdf URL  # testa parsing su un singolo PDF
"""

import re
import io
import sys
import time
import argparse
import logging
from pathlib import Path

import requests
import pdfplumber
import pandas as pd
import matplotlib.pyplot as plt
import matplotlib.ticker as mticker
import seaborn as sns
from bs4 import BeautifulSoup

# ─── Configurazione ───────────────────────────────────────────────────────────

BASE_URL = "https://www.nuotosardegna.it"
RESULTS_CAT = "/category/risultati-nuoto/"
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}
OUTPUT_DIR = Path("output")
OUTPUT_DIR.mkdir(exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s: %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)

# ─── Regex pattern ────────────────────────────────────────────────────────────

# Intestazione evento nel PDF
# es: "13/07/2025 - 15:30 50 m Stile Libero - ESORDIENTI A FEMMINE"
#     "29/03/2026 - 16:03 50 m Stile Libero - ES A FEMMINE"       (formato abbreviato)
EVENT_RE = re.compile(
    r"(\d{1,4})\s*m\s+"
    r"(Stile\s+Libero|Dorso|Rana|Farfalla|Delfino|Misti(?:\s+Individuale)?|Stile)"
    r"\s*-\s*"
    r"(ESORDIENTI\s+[AB]|ES\s+[AB])"   # accetta sia forma estesa che abbreviata
    r"\s+"
    r"(MASCHI|FEMMINE)",
    re.IGNORECASE,
)

# Pattern tempo: "31.15" | "1:02.34" | "1'05.3" (apostrofo = vasca 25m)
_TIME = r"(?:\d+[:'])?\d+[\.,]\d+"

# Riga atleta nella pagina di CLASSIFICA FINALE:
# [pos] [opt P] [opt IT] [COGNOME NOME] [anno] [NAZ] [società] [batt] [cors] [pos.] [tempo] [punti?]
# es: "1 NESTA Giulia 2014 ITA Atlantide ssd - Cagliari 1 5 1. 31.15 17.00"
RANK_RE = re.compile(
    r"^(\d{1,3})"               # posizione
    r"(?:\s+\d{1,3}){0,2}"      # campi P e IT (opzionali)
    r"\s+(.+?)"                  # COGNOME NOME
    r"\s+(20\d{2})"              # anno di nascita
    r"\s+([A-Z]{3})"             # nazionalità
    r"\s+(.+?)"                  # società
    r"\s+(\d{1,2})\s+(\d{1,2})" # batteria, corsia
    r"\s+\d+\.\s+"              # posizione in batteria (es "1.")
    r"(" + _TIME + r")",         # tempo
    re.IGNORECASE,
)

# Riga atleta nella pagina per SERIE (formato più semplice):
# [pos] [cors] [COGNOME NOME] [anno] [NAZ] [società] [tempo]
# es: "1 5 NESTA Giulia 2014 ITA Atlantide ssd - Cagliari 31.15"
SERIES_RE = re.compile(
    r"^(\d{1,3})\s+\d{1,2}"     # posizione e corsia
    r"\s+(.+?)"                  # COGNOME NOME
    r"\s+(20\d{2})"              # anno
    r"\s+([A-Z]{3})"             # naz
    r"\s+(.+?)"                  # società
    r"\s+(" + _TIME + r")\s*$",  # tempo (ultimo campo)
    re.IGNORECASE,
)

# ─── Scraping ─────────────────────────────────────────────────────────────────

# Pattern per titoli di articoli relativi a Esordienti A o B
# Copre: "ESORDIENTI A/B", "ES. A/B", "ES.A/B",
#        "SPRING/WINTER/AUTUMN SWIMMING", "CRITERIA REGIONALI ES.*"
_ESORD_TITLE_RE = re.compile(
    r"ESORDIENTI\s+[AB]"
    r"|ES\.?\s*[AB]\b"
    r"|\bESA\b|\bESB\b"
    r"|(?:SPRING|WINTER|AUTUMN)\s+SWIMMING\s+ES"
    r"|CRITERIA\s+REGIONALI\s+(?:INVERNALI\s+)?ES"
    r"|CIRCUITO\s+(?:REGIONALE\s+)?ESORDIENTI"
    r"|CAMPIONATO\s+REGIONALE\s+(?:ESTIVO|INVERNALE)\s+ESORDIENTI",
    re.IGNORECASE,
)

# Non scendere oltre questa pagina dell'archivio (copre fino a inizio 2022)
MAX_PAGES = 4


def get_article_links() -> list[dict]:
    """
    Naviga le pagine della categoria 'risultati-nuoto' (fino a MAX_PAGES)
    e raccoglie tutti gli articoli riguardanti Esordienti A e B.
    """
    articles = []
    seen_urls: set[str] = set()

    for page in range(1, MAX_PAGES + 1):
        url = (
            BASE_URL + RESULTS_CAT
            if page == 1
            else BASE_URL + RESULTS_CAT + f"page/{page}/"
        )
        log.info(f"Scraping lista risultati — pagina {page}: {url}")

        try:
            resp = requests.get(url, headers=HEADERS, timeout=15)
        except requests.RequestException as e:
            log.warning(f"Errore connessione: {e}")
            break

        if resp.status_code == 404:
            log.info("Fine paginazione.")
            break
        resp.raise_for_status()

        soup = BeautifulSoup(resp.text, "lxml")

        for title_el in soup.select(".td-module-title a"):
            title = title_el.get_text(strip=True)
            href = title_el.get("href", "")
            if not href or href in seen_urls:
                continue
            if _ESORD_TITLE_RE.search(title):
                articles.append({"title": title, "url": href})
                seen_urls.add(href)
                log.debug(f"  Trovato: {title}")

        time.sleep(0.5)

    log.info(f"Totale articoli trovati: {len(articles)}")
    return articles


def get_pdf_urls_from_article(article_url: str) -> list[str]:
    """
    Apre la pagina di un articolo e restituisce tutti i link PDF
    che sembrano risultati (prefisso RIS_, CLASSIF_, o privi di esclusioni).
    """
    try:
        resp = requests.get(article_url, headers=HEADERS, timeout=15)
        resp.raise_for_status()
    except requests.RequestException as e:
        log.warning(f"  Impossibile accedere a {article_url}: {e}")
        return []

    soup = BeautifulSoup(resp.text, "lxml")
    pdfs = []

    for a in soup.select("a[href$='.pdf'], a[href*='.pdf?']"):
        href = a.get("href", "")
        text = a.get_text(strip=True).upper()
        fname = href.split("/")[-1].upper()

        # Esclude start list e disposizioni organizzative
        if any(kw in fname or kw in text for kw in ["STARTLIST", "START_LIST", "DISP", "ORGA"]):
            continue
        pdfs.append(href)

    return pdfs


# ─── Parsing PDF ──────────────────────────────────────────────────────────────

def time_to_seconds(t: str) -> float:
    """Converte '31.15', '1:02.34' o '1'05.3' (vasca 25m) in secondi float."""
    t = t.strip().replace(",", ".")
    # Supporta sia ':' che "'" come separatore minuti
    if ":" in t or "'" in t:
        sep = ":" if ":" in t else "'"
        mins, secs = t.split(sep, 1)
        return int(mins) * 60 + float(secs)
    return float(t)


def seconds_to_timestr(s: float) -> str:
    """Converte secondi float in stringa '31.15' o '1:02.34'."""
    if s >= 60:
        mins = int(s // 60)
        secs = s % 60
        return f"{mins}:{secs:05.2f}"
    return f"{s:.2f}"


def parse_event_line(line: str) -> dict | None:
    """Estrae categoria, gara e sesso dall'intestazione evento."""
    m = EVENT_RE.search(line)
    if not m:
        return None
    dist = m.group(1).strip()
    stroke = m.group(2).strip()
    cat_raw = m.group(3).strip().upper().replace(" ", "")
    gender_raw = m.group(4).strip().upper()

    # Gestisce sia "ESORDIENTIA" / "ESORDIENTIБ" che "ESA" / "ESB"
    category = "EA" if cat_raw.endswith("A") else "EB"
    gender = "M" if gender_raw == "MASCHI" else "F"
    event = f"{dist}m {stroke.title()}"

    return {
        "category": category,
        "gender": gender,
        "distance": f"{dist}m",
        "stroke": stroke.title(),
        "event": event,
    }


# Rimuove tempi di passaggio trascinati nel nome società
# es. "Esperia asd - Cagliari 1'14.21 1'15.99" → "Esperia asd - Cagliari"
# Rimuove tempi di passaggio in coda al nome società
# es. "Atlantide ssd - Elmas 37.4 41.1"  oppure "Sport.E.R. ssd 1'05.3 1'12.7"
_SPLIT_TRAIL_RE = re.compile(r"(\s+(?:\d+[:\'])??\d+[\.,]\d+)+\s*$")

# Tempi massimi plausibili per evento individuale (in secondi)
_MAX_TIME: dict[str, float] = {
    # Limiti realistici per esordienti A/B
    "50m":    75,   # 1'15" massimo assoluto per un 50m (errori di parsing oltre)
    "100m":  150,   # 2'30" massimo per un 100m
    "200m":  330,   # 5'30" massimo per un 200m
    "400m":  660,   # 11' massimo per un 400m
    "800m": 1400,
    "1500m": 2800,
}


def _clean_club(raw: str) -> str:
    return _SPLIT_TRAIL_RE.sub("", raw).strip()


def _is_valid_club(club: str) -> bool:
    """Il nome di una società inizia sempre con una lettera.
    Se inizia con una cifra è quasi certamente un tempo di passaggio
    (formato 400m+: la società è sulla riga successiva del PDF)."""
    return bool(club) and club[0].isalpha()


def _is_plausible(distance: str, time_sec: float) -> bool:
    """Scarta tempi palesemente sbagliati (staffette mal-parsate, ecc.)."""
    cap = _MAX_TIME.get(distance)
    return cap is None or time_sec <= cap


def parse_athlete_line(line: str, distance: str = "") -> dict | None:
    """
    Prova a estrarre i dati atleta da una riga PDF.
    Supporta sia il formato classifica finale che il formato per serie.
    """
    # Formato classifica finale
    m = RANK_RE.match(line)
    if m:
        t_sec = time_to_seconds(m.group(8))
        club = _clean_club(m.group(5))
        if not _is_plausible(distance, t_sec) or not _is_valid_club(club):
            return None
        return {
            "pos": int(m.group(1)),
            "full_name": m.group(2).strip(),
            "year": int(m.group(3)),
            "nat": m.group(4),
            "club": club,
            "time_str": m.group(8),
            "time_sec": t_sec,
        }

    # Formato serie
    m = SERIES_RE.match(line)
    if m:
        t_sec = time_to_seconds(m.group(6))
        club = _clean_club(m.group(5))
        if not _is_plausible(distance, t_sec) or not _is_valid_club(club):
            return None
        return {
            "pos": int(m.group(1)),
            "full_name": m.group(2).strip(),
            "year": int(m.group(3)),
            "nat": m.group(4),
            "club": club,
            "time_str": m.group(6),
            "time_sec": t_sec,
        }

    return None


def parse_pdf(pdf_bytes: bytes, source: str = "") -> list[dict]:
    """
    Analizza un PDF e restituisce la lista dei record gara.
    Ogni record contiene: category, gender, event, pos, full_name,
    year, nat, club, time_str, time_sec, source.
    """
    records = []
    current_event = None
    pool = "50m"  # default; aggiornato se troviamo "V. 25m" / "V. 50m"

    _POOL_RE = re.compile(r"V\.\s*(25|50)\s*m", re.IGNORECASE)

    try:
        with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
            for page_num, page in enumerate(pdf.pages, 1):
                text = page.extract_text()
                if not text:
                    continue

                for line in text.splitlines():
                    line = line.strip()
                    if not line:
                        continue

                    # Rileva lunghezza vasca dal PDF (es. "V. 25m")
                    pm = _POOL_RE.search(line)
                    if pm:
                        pool = f"{pm.group(1)}m"
                        continue

                    # Controlla se è un'intestazione evento
                    ev = parse_event_line(line)
                    if ev:
                        current_event = {**ev, "pool": pool}
                        continue

                    if current_event is None:
                        continue

                    # Reset su eventi non individuali (staffette, ecc.)
                    if re.search(r"STAFFETTA|RELAIS|\bREL\b|4X|4 X", line, re.I):
                        current_event = None
                        continue

                    # Ignora righe di intestazione colonne e righe non classificati
                    if re.search(r"COGNOME|SOCIETA|ARRIVO|PUNTI|NON CLASSIF", line, re.I):
                        continue

                    # Prova a estrarre dati atleta
                    dist = current_event.get("distance", "") if current_event else ""
                    ath = parse_athlete_line(line, distance=dist)
                    if ath:
                        records.append({
                            **current_event,
                            **ath,
                            "source": source,
                        })

    except Exception as e:
        log.warning(f"Errore parsing PDF ({source}): {e}")

    return records


# ─── Pipeline principale ──────────────────────────────────────────────────────

def run_pipeline():
    """Esegue la pipeline completa: scraping → parsing → personal best → grafici."""

    # 1. Raccolta articoli
    articles = get_article_links()
    if not articles:
        log.error("Nessun articolo trovato. Verifica la connessione o la struttura del sito.")
        return

    # 2. Raccolta URL PDF da ogni articolo
    all_pdf_urls: list[tuple[str, str]] = []  # (url, title)
    for art in articles:
        log.info(f"Cercando PDF in: {art['title']}")
        pdfs = get_pdf_urls_from_article(art["url"])
        for pdf_url in pdfs:
            all_pdf_urls.append((pdf_url, art["title"]))
        time.sleep(0.3)

    # Deduplica URL
    seen: set[str] = set()
    unique_pdfs = []
    for url, title in all_pdf_urls:
        if url not in seen:
            seen.add(url)
            unique_pdfs.append((url, title))

    log.info(f"PDF unici da analizzare: {len(unique_pdfs)}")

    # 3. Download e parsing PDF
    _URL_DATE_RE = re.compile(r"/(\d{4})/(\d{2})/")
    all_records: list[dict] = []
    for pdf_url, title in unique_pdfs:
        log.info(f"Download: {pdf_url}")
        try:
            resp = requests.get(pdf_url, headers=HEADERS, timeout=30)
            resp.raise_for_status()
            records = parse_pdf(resp.content, source=title)
            # Annota anno e mese dall'URL del PDF (es. /2026/03/)
            m = _URL_DATE_RE.search(pdf_url)
            anno_pdf = int(m.group(1)) if m else None
            mese_pdf = int(m.group(2)) if m else None
            for rec in records:
                rec["data_anno"] = anno_pdf
                rec["data_mese"] = mese_pdf
            log.info(f"  → {len(records)} righe estratte")
            all_records.extend(records)
        except Exception as e:
            log.warning(f"  Errore: {e}")
        time.sleep(0.3)

    if not all_records:
        log.error("Nessun dato estratto dai PDF. Potrebbe servire raffinare il parser.")
        return

    df = pd.DataFrame(all_records)
    log.info(f"Totale righe grezze: {len(df)}")

    # Deduplica: stesso atleta con stesso tempo nella stessa competizione
    # (può apparire in PDF "per serie" e PDF "classifica assoluta")
    before = len(df)
    df = (
        df.sort_values("pos", na_position="last")  # tieni la posizione più bassa (classifica assoluta)
        .drop_duplicates(
            subset=["full_name", "year", "event", "pool", "time_str",
                    "source", "data_anno", "data_mese"],
            keep="first",
        )
        .reset_index(drop=True)
    )
    if len(df) < before:
        log.info(f"Deduplicate {before - len(df)} righe (stesso atleta/tempo/gara/comp)")

    # 4. Calcolo personal best
    pb = compute_personal_bests(df)

    # 5. Salvataggio
    df.to_csv(OUTPUT_DIR / "tutti_i_tempi.csv", index=False, encoding="utf-8-sig")
    pb.to_csv(OUTPUT_DIR / "personal_best.csv", index=False, encoding="utf-8-sig")
    pb.to_excel(OUTPUT_DIR / "personal_best.xlsx", index=False)
    log.info(f"Salvati {len(pb)} personal best in '{OUTPUT_DIR}/'")

    # Stampa riepilogo a schermo
    print_summary(pb)

    # 6. Grafici
    generate_charts(pb)
    log.info(f"Grafici salvati in '{OUTPUT_DIR}/'")


def compute_personal_bests(df: pd.DataFrame) -> pd.DataFrame:
    """
    Per ogni atleta (full_name + year) e ogni gara, restituisce
    il tempo minimo registrato.
    """
    # Rimuovi tempi assenti o non validi
    df = df.dropna(subset=["time_sec"])
    df = df[df["time_sec"] > 0]

    group_cols = ["full_name", "year", "nat", "club", "event",
                  "category", "gender", "distance", "stroke", "pool"]

    pb = (
        df.sort_values("time_sec")
        .groupby(group_cols, as_index=False)
        .first()
        [group_cols + ["time_str", "time_sec", "source", "data_anno", "data_mese"]]
        .rename(columns={"time_str": "pb_time", "time_sec": "pb_sec"})
        .sort_values(["category", "gender", "event", "pb_sec"])
        .reset_index(drop=True)
    )
    return pb


def print_summary(pb: pd.DataFrame):
    """Stampa un riepilogo dei personal best per categoria/sesso/gara."""
    sep = "-" * 70
    sep_short = "-" * 60
    print(f"\n{sep}")
    print("PERSONAL BEST - ESORDIENTI SARDI")
    print(sep)

    for cat in ["EA", "EB"]:
        cat_label = "Esordienti A" if cat == "EA" else "Esordienti B"
        for gender in ["M", "F"]:
            gender_label = "Maschi" if gender == "M" else "Femmine"
            subset = pb[(pb["category"] == cat) & (pb["gender"] == gender)]
            if subset.empty:
                continue

            print(f"\n{sep_short}")
            print(f"  {cat_label} - {gender_label}  ({len(subset)} record)")
            print(sep_short)

            for event in sorted(subset["event"].unique()):
                ev_data = subset[subset["event"] == event].head(10)
                print(f"\n  {event}:")
                for _, row in ev_data.iterrows():
                    print(
                        f"    {row['pb_time']:>8}  "
                        f"{row['full_name']:<30} "
                        f"({row['year']})  "
                        f"{row['club']}"
                    )
    print()


# ─── Grafici ──────────────────────────────────────────────────────────────────

def generate_charts(pb: pd.DataFrame, top_n: int = 25):
    """
    Per ogni combinazione categoria/sesso/gara genera un grafico
    a barre orizzontali con i top_n atleti per personal best.
    """
    sns.set_theme(style="whitegrid", palette="Blues_r")
    chart_count = 0

    for cat in ["EA", "EB"]:
        cat_label = "Esordienti A" if cat == "EA" else "Esordienti B"
        for gender in ["M", "F"]:
            gender_label = "Maschi" if gender == "M" else "Femmine"
            subset = pb[(pb["category"] == cat) & (pb["gender"] == gender)]

            for event in sorted(subset["event"].unique()):
                ev_data = (
                    subset[subset["event"] == event]
                    .nsmallest(top_n, "pb_sec")
                    .reset_index(drop=True)
                )
                if ev_data.empty:
                    continue

                n = len(ev_data)
                fig, ax = plt.subplots(figsize=(13, max(5, n * 0.45)))

                colors = sns.color_palette("Blues_r", n)
                bars = ax.barh(
                    ev_data["full_name"],
                    ev_data["pb_sec"],
                    color=colors,
                    edgecolor="white",
                    linewidth=0.5,
                )

                # Annotazione tempo su ogni barra
                x_max = ev_data["pb_sec"].max()
                for bar, (_, row) in zip(bars, ev_data.iterrows()):
                    ax.text(
                        bar.get_width() + x_max * 0.005,
                        bar.get_y() + bar.get_height() / 2,
                        f"{row['pb_time']}  ({row['club'][:20]})",
                        va="center",
                        fontsize=8,
                        color="#333333",
                    )

                ax.invert_yaxis()  # tempo migliore in cima
                ax.set_xlabel("Tempo (secondi)", fontsize=10)
                ax.set_xlim(0, x_max * 1.35)
                ax.set_title(
                    f"{cat_label} — {gender_label}\n{event}  |  Personal Best",
                    fontsize=12,
                    fontweight="bold",
                    pad=12,
                )
                ax.tick_params(axis="y", labelsize=9)

                # Etichetta asse X con formato tempo
                def fmt_sec(x, _):
                    if x >= 60:
                        m = int(x // 60)
                        s = x % 60
                        return f"{m}:{s:05.2f}"
                    return f"{x:.2f}"

                ax.xaxis.set_major_formatter(mticker.FuncFormatter(fmt_sec))

                plt.tight_layout()
                safe = re.sub(r"[^\w]", "_", f"{cat}_{gender}_{event}")
                out_path = OUTPUT_DIR / f"pb_{safe}.png"
                fig.savefig(out_path, dpi=150, bbox_inches="tight")
                plt.close(fig)
                chart_count += 1

    log.info(f"Generati {chart_count} grafici.")


# ─── Test singolo PDF ─────────────────────────────────────────────────────────

def test_single_pdf(url: str):
    """Scarica e parsa un singolo PDF, stampa i record trovati."""
    log.info(f"Test parsing: {url}")
    resp = requests.get(url, headers=HEADERS, timeout=30)
    resp.raise_for_status()
    records = parse_pdf(resp.content, source="TEST")

    if not records:
        print("⚠ Nessun record estratto. Verifica il formato del PDF.")
        return

    df = pd.DataFrame(records)
    print(f"\nRecord estratti: {len(df)}\n")
    pd.set_option("display.max_columns", None)
    pd.set_option("display.width", 120)
    print(df[["category", "gender", "event", "pos", "full_name", "year", "club", "time_str"]].to_string(index=False))
    print()

    pb = compute_personal_bests(df)
    print(f"Personal best unici: {len(pb)}")
    print_summary(pb)


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Analisi tempi nuoto agonistico Sardegna")
    parser.add_argument(
        "--test-pdf",
        metavar="URL",
        help="Testa il parsing su un singolo PDF (senza scraping)",
    )
    args = parser.parse_args()

    if args.test_pdf:
        test_single_pdf(args.test_pdf)
    else:
        run_pipeline()
