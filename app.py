"""
app.py — Dashboard Streamlit per l'analisi dei tempi di nuoto agonistico sardo.

Avvio:
    streamlit run app.py
"""

import sqlite3
from pathlib import Path
from functools import lru_cache

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

# ─── Configurazione pagina ────────────────────────────────────────────────────

st.set_page_config(
    page_title="Nuoto Sardegna — Tempi",
    page_icon="🏊",
    layout="wide",
    initial_sidebar_state="expanded",
)

DB_PATH = Path("nuoto.db")

# ─── Connessione DB ───────────────────────────────────────────────────────────

@st.cache_resource
def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def query(sql: str, params: tuple = ()) -> pd.DataFrame:
    return pd.read_sql_query(sql, get_conn(), params=params)


# ─── Dati di base (cached) ────────────────────────────────────────────────────

@st.cache_data(ttl=0)
def load_atleti() -> pd.DataFrame:
    return query("SELECT id, nome, anno, naz FROM atleti ORDER BY nome")

@st.cache_data(ttl=0)
def load_societa() -> pd.DataFrame:
    return query("SELECT id, nome FROM societa ORDER BY nome")

@st.cache_data(ttl=0)
def load_gare() -> pd.DataFrame:
    return query("""
        SELECT id, evento, distanza, stile, vasca, categoria, sesso
        FROM gare
        ORDER BY categoria, sesso, distanza, stile
    """)

@st.cache_data(ttl=0)
def load_competizioni() -> pd.DataFrame:
    return query("""
        SELECT id, nome, data_anno, data_mese,
               stagione
        FROM competizioni
        ORDER BY data_anno DESC, data_mese DESC, nome
    """)


# ─── Funzioni di query ────────────────────────────────────────────────────────

def get_atleta_risultati(atleta_id: int) -> pd.DataFrame:
    df = query("""
        SELECT
            g.categoria, g.sesso, g.evento, g.vasca,
            c.nome       AS competizione,
            c.data_anno  AS comp_anno,
            c.data_mese  AS comp_mese,
            r.pos,
            r.tempo_str,
            r.tempo_sec,
            s.nome   AS societa
        FROM risultati r
        JOIN gare        g ON g.id = r.gara_id
        JOIN competizioni c ON c.id = r.competizione_id
        JOIN societa     s ON s.id = r.societa_id
        WHERE r.atleta_id = ?
        ORDER BY g.evento, g.vasca, r.tempo_sec
    """, (atleta_id,))
    df["competizione_label"] = df.apply(
        lambda row: fmt_comp_label(row["competizione"], row["comp_anno"], row["comp_mese"]), axis=1
    )
    return df


def get_gara_classifica(gara_id: int) -> pd.DataFrame:
    df = query("""
        SELECT
            a.nome       AS atleta,
            a.anno       AS anno_nascita,
            s.nome       AS societa,
            c.nome       AS competizione,
            c.data_anno  AS comp_anno,
            c.data_mese  AS comp_mese,
            r.pos,
            r.tempo_str,
            r.tempo_sec
        FROM risultati r
        JOIN atleti      a ON a.id = r.atleta_id
        JOIN societa     s ON s.id = r.societa_id
        JOIN competizioni c ON c.id = r.competizione_id
        WHERE r.gara_id = ?
        ORDER BY r.tempo_sec
    """, (gara_id,))
    df["competizione_label"] = df.apply(
        lambda row: fmt_comp_label(row["competizione"], row["comp_anno"], row["comp_mese"]), axis=1
    )
    return df



def get_societa_atleti_pb(societa_id: int) -> pd.DataFrame:
    return query("""
        SELECT
            a.nome       AS atleta,
            a.anno       AS anno_nascita,
            g.categoria,
            g.sesso,
            g.evento,
            g.vasca,
            r_best.tempo_str AS pb_tempo,
            r_best.tempo_sec AS pb_sec
        FROM atleti a
        JOIN risultati r ON r.atleta_id = a.id AND r.societa_id = ?
        JOIN gare g ON g.id = r.gara_id
        JOIN (
            SELECT atleta_id, gara_id, MIN(tempo_sec) AS min_sec
            FROM risultati
            GROUP BY atleta_id, gara_id
        ) mb ON mb.atleta_id = r.atleta_id AND mb.gara_id = r.gara_id AND mb.min_sec = r.tempo_sec
        JOIN risultati r_best ON r_best.atleta_id = r.atleta_id
                              AND r_best.gara_id = r.gara_id
                              AND r_best.tempo_sec = mb.min_sec
        GROUP BY a.id, g.id
        ORDER BY a.nome, g.categoria, g.evento
    """, (societa_id,))


def get_competizione_risultati(comp_id: int) -> pd.DataFrame:
    return query("""
        SELECT
            g.categoria, g.sesso, g.evento, g.vasca,
            r.pos,
            a.nome   AS atleta,
            a.anno   AS anno_nascita,
            s.nome   AS societa,
            r.tempo_str,
            r.tempo_sec
        FROM risultati r
        JOIN atleti      a ON a.id = r.atleta_id
        JOIN societa     s ON s.id = r.societa_id
        JOIN gare        g ON g.id = r.gara_id
        WHERE r.competizione_id = ?
        ORDER BY g.categoria, g.sesso, g.evento, g.vasca, r.pos
    """, (comp_id,))



# ─── Helpers UI ──────────────────────────────────────────────────────────────

_MESI_IT = ["", "gen", "feb", "mar", "apr", "mag", "giu",
            "lug", "ago", "set", "ott", "nov", "dic"]


def fmt_time(t: str) -> str:
    return t if t else "—"


def fmt_comp_date(anno, mese) -> str:
    """Ritorna una stringa 'mese/anno' leggibile, es. 'mar 2026'."""
    if pd.isna(anno) or anno is None:
        return ""
    mese_str = _MESI_IT[int(mese)] if mese and not pd.isna(mese) else ""
    return f"{mese_str} {int(anno)}" if mese_str else str(int(anno))


def fmt_comp_label(nome: str, anno, mese) -> str:
    """Aggiunge mese/anno al nome della competizione."""
    data = fmt_comp_date(anno, mese)
    return f"{nome}  [{data}]" if data else nome


def badge(label: str, color: str = "#0066cc") -> str:
    return (
        f'<span style="background:{color};color:white;padding:2px 8px;'
        f'border-radius:4px;font-size:0.8em;font-weight:600">{label}</span>'
    )


CAT_COLOR = {"EA": "#1a73e8", "EB": "#e8711a"}
GENDER_COLOR = {"M": "#2196F3", "F": "#E91E63"}
VASCA_COLOR = {"25m": "#9c27b0", "50m": "#009688"}

STILE_EMOJI = {
    "Stile Libero": "🏊",
    "Dorso": "🔄",
    "Rana": "🐸",
    "Farfalla": "🦋",
    "Delfino": "🐬",
    "Misti": "✨",
    "Misti Individuale": "✨",
    "Stile": "🏊",
}


def progress_chart(df: pd.DataFrame, title: str):
    """Grafico a linee della progressione tempi per un atleta su un evento."""
    if df.empty:
        return
    fig = px.line(
        df,
        x="competizione",
        y="tempo_sec",
        markers=True,
        text="tempo_str",
        title=title,
        labels={"tempo_sec": "Tempo (s)", "competizione": "Competizione"},
    )
    fig.update_traces(
        textposition="top center",
        line_color="#1a73e8",
        marker=dict(size=10),
    )
    fig.update_layout(
        xaxis_tickangle=-30,
        yaxis=dict(autorange="reversed"),  # tempi migliori in alto
        height=350,
        margin=dict(t=50, b=80),
    )
    st.plotly_chart(fig, use_container_width=True)


def ranking_chart(df: pd.DataFrame, title: str, n: int = 25):
    """Barre orizzontali per classifica/personal best."""
    top = df.head(n).reset_index(drop=True)
    if top.empty:
        return
    nome_col = "atleta" if "atleta" in top.columns else top.columns[0]
    tempo_col = "pb_sec" if "pb_sec" in top.columns else "tempo_sec"
    label_col = "pb_tempo" if "pb_tempo" in top.columns else "tempo_str"

    fig = go.Figure(go.Bar(
        x=top[tempo_col],
        y=top[nome_col],
        orientation="h",
        text=top[label_col],
        textposition="outside",
        marker_color=px.colors.sample_colorscale("Blues_r", [i / max(len(top) - 1, 1) for i in range(len(top))]),
    ))
    fig.update_layout(
        title=title,
        xaxis_title="Tempo (s)",
        yaxis=dict(autorange="reversed"),
        height=max(400, len(top) * 28),
        margin=dict(l=180, r=80, t=50, b=40),
    )
    st.plotly_chart(fig, use_container_width=True)


# ─── Sezioni ──────────────────────────────────────────────────────────────────

def sezione_atleta():
    st.header("👤 Ricerca per Atleta")

    atleti = load_atleti()

    # Ricerca
    ricerca = st.text_input("Cerca atleta (nome o parte di esso)", placeholder="es. Nesta")
    if ricerca:
        mask = atleti["nome"].str.contains(ricerca, case=False, na=False)
        atleti_filt = atleti[mask]
    else:
        atleti_filt = atleti

    if atleti_filt.empty:
        st.warning("Nessun atleta trovato.")
        return

    # Selezione atleta
    opciones = [f"{r.nome} ({r.anno})" for r in atleti_filt.itertuples()]
    scelta = st.selectbox("Seleziona atleta", opciones)
    idx = opciones.index(scelta)
    atleta_row = atleti_filt.iloc[idx]

    st.divider()

    # Dati atleta
    col1, col2, col3 = st.columns([2, 1, 1])
    col1.metric("Nome", atleta_row["nome"])
    col2.metric("Anno di nascita", atleta_row["anno"])
    col3.metric("Nazionalità", atleta_row["naz"])

    df = get_atleta_risultati(int(atleta_row["id"]))
    if df.empty:
        st.info("Nessun risultato trovato per questo atleta.")
        return

    # Sommario
    n_gare = df["competizione"].nunique()
    n_eventi = df["evento"].nunique()
    pb_sec = df["tempo_sec"].min()
    st.markdown(
        f"**{n_gare}** competizioni disputate &nbsp;·&nbsp; "
        f"**{n_eventi}** discipline diverse &nbsp;·&nbsp; "
        f"Miglior tempo assoluto: **{df.loc[df['tempo_sec']==pb_sec,'tempo_str'].iloc[0]}** "
        f"({df.loc[df['tempo_sec']==pb_sec,'evento'].iloc[0]})"
    )

    st.divider()

    # Tab per ogni evento disputato
    eventi_atleta = sorted(df["evento"].unique())
    tabs = st.tabs([
        f"{STILE_EMOJI.get(ev.split(' ',1)[1], '🏊')} {ev}" if ' ' in ev else ev
        for ev in eventi_atleta
    ])

    for tab, evento in zip(tabs, eventi_atleta):
        with tab:
            df_ev = df[df["evento"] == evento].sort_values("tempo_sec")

            for vasca, grp in df_ev.groupby("vasca"):
                v_badge = f"{'🟣' if vasca=='25m' else '🟢'} Vasca {vasca}"
                st.markdown(f"#### {v_badge}")

                pb_row = grp.iloc[0]
                col_a, col_b, col_c = st.columns(3)
                col_a.metric("Personal Best", pb_row["tempo_str"])
                col_b.metric("N° risultati", len(grp))
                col_c.metric("Categoria", pb_row["categoria"])

                # Tabella risultati
                st.dataframe(
                    grp[["competizione_label", "societa", "tempo_str", "pos"]]
                    .rename(columns={
                        "competizione_label": "Competizione",
                        "societa": "Società",
                        "tempo_str": "Tempo",
                        "pos": "Pos.",
                    }),
                    use_container_width=True,
                    hide_index=True,
                )

                # Grafico progressione (solo se >1 risultato)
                if len(grp) > 1:
                    grp_sorted = grp.sort_values(["comp_anno", "comp_mese", "competizione"]).copy()
                    grp_sorted["competizione"] = grp_sorted["competizione_label"]
                    progress_chart(
                        grp_sorted,
                        f"Progressione — {evento} (vasca {vasca})",
                    )


def sezione_evento():
    st.header("🏊 Ricerca per Evento / Disciplina")

    gare = load_gare()

    c1, c2, c3, c4 = st.columns(4)
    cat   = c1.selectbox("Categoria", ["Tutte"] + sorted(gare["categoria"].unique().tolist()))
    sesso = c2.selectbox("Sesso",     ["Tutti", "M", "F"])
    vasca = c3.selectbox("Vasca",     ["Tutte"] + sorted(gare["vasca"].unique().tolist()))

    mask = pd.Series([True] * len(gare))
    if cat   != "Tutte": mask &= gare["categoria"] == cat
    if sesso != "Tutti": mask &= gare["sesso"]     == sesso
    if vasca != "Tutte": mask &= gare["vasca"]     == vasca

    gare_filt = gare[mask]
    if gare_filt.empty:
        st.warning("Nessuna gara trovata con i filtri selezionati.")
        return

    ev_labels = [
        f"{r.evento} — {r.categoria} {'Maschi' if r.sesso=='M' else 'Femmine'} (vasca {r.vasca})"
        for r in gare_filt.itertuples()
    ]
    scelta = c4.selectbox("Gara", ev_labels)
    idx = ev_labels.index(scelta)
    gara_row = gare_filt.iloc[idx]

    st.divider()

    df_all = get_gara_classifica(int(gara_row["id"]))
    if df_all.empty:
        st.info("Nessun risultato per questa gara.")
        return

    # Filtri aggiuntivi: anno nascita + anno gara
    fa1, fa2 = st.columns(2)

    anni_nascita = sorted(df_all["anno_nascita"].dropna().unique().astype(int).tolist())
    anno_nasc_sel = fa1.selectbox(
        "Anno di nascita atleta", ["Tutti"] + [str(a) for a in anni_nascita], key="ev_anno"
    )

    anni_gara = sorted(df_all["comp_anno"].dropna().unique().astype(int).tolist())
    with fa2:
        if len(anni_gara) > 1:
            anno_gara_range = st.slider(
                "Anno della gara",
                min_value=min(anni_gara),
                max_value=max(anni_gara),
                value=(min(anni_gara), max(anni_gara)),
                key="ev_anno_gara",
            )
        else:
            anno_gara_range = (anni_gara[0], anni_gara[0]) if anni_gara else (None, None)
            st.selectbox("Anno della gara", [str(anni_gara[0])] if anni_gara else ["—"], key="ev_anno_gara_sel", disabled=True)

    if anno_nasc_sel != "Tutti":
        df_all = df_all[df_all["anno_nascita"] == int(anno_nasc_sel)]
    if anno_gara_range[0] is not None:
        df_all = df_all[
            df_all["comp_anno"].between(anno_gara_range[0], anno_gara_range[1])
        ]

    # Personal best per atleta
    df_pb = (
        df_all.sort_values("tempo_sec")
        .groupby(["atleta", "anno_nascita", "societa"], as_index=False)
        .first()
        .rename(columns={"tempo_str": "pb_tempo", "tempo_sec": "pb_sec"})
    )

    st.markdown(f"**{len(df_pb)}** atleti — **{df_all['competizione'].nunique()}** competizioni")

    tab_pb, tab_tutti = st.tabs(["🥇 Personal Best", "📋 Tutti i tempi"])

    with tab_pb:
        ranking_chart(
            df_pb,
            f"Personal Best — {gara_row['evento']} "
            f"{'Maschi' if gara_row['sesso']=='M' else 'Femmine'} "
            f"{gara_row['categoria']} (vasca {gara_row['vasca']})"
            + (f" — nati nel {anno_nasc_sel}" if anno_nasc_sel != "Tutti" else ""),
        )
        st.dataframe(
            df_pb[["atleta", "anno_nascita", "societa", "pb_tempo"]]
            .rename(columns={
                "atleta": "Atleta", "anno_nascita": "Anno",
                "societa": "Società", "pb_tempo": "PB",
            }),
            use_container_width=True, hide_index=True,
        )

    with tab_tutti:
        filtro_soc = st.multiselect(
            "Filtra per società",
            options=sorted(df_all["societa"].unique()),
        )
        df_show = df_all if not filtro_soc else df_all[df_all["societa"].isin(filtro_soc)]
        st.dataframe(
            df_show[["atleta", "anno_nascita", "societa", "competizione_label", "pos", "tempo_str"]]
            .rename(columns={
                "atleta": "Atleta", "anno_nascita": "Anno", "societa": "Società",
                "competizione_label": "Competizione", "pos": "Pos.", "tempo_str": "Tempo",
            }),
            use_container_width=True, hide_index=True,
        )


def sezione_squadra():
    st.header("🏟️ Ricerca per Squadra / Società")

    societa = load_societa()
    scelta = st.selectbox("Seleziona società", societa["nome"].tolist())
    soc_row = societa[societa["nome"] == scelta].iloc[0]

    st.divider()

    df = get_societa_atleti_pb(int(soc_row["id"]))
    if df.empty:
        st.info("Nessun dato per questa società.")
        return

    n_atleti = df["atleta"].nunique()
    n_eventi = df["evento"].nunique()
    st.markdown(f"**{n_atleti}** atleti &nbsp;·&nbsp; **{n_eventi}** discipline")

    tab_atleti, tab_evento = st.tabs(["👥 Per Atleta", "📊 Per Evento"])

    with tab_atleti:
        atleti_soc = sorted(df["atleta"].unique())
        for atleta in atleti_soc:
            df_atl = df[df["atleta"] == atleta]
            anno = df_atl["anno_nascita"].iloc[0]
            with st.expander(f"**{atleta}** ({anno})"):
                st.dataframe(
                    df_atl[["categoria", "sesso", "evento", "vasca", "pb_tempo"]]
                    .sort_values(["categoria", "evento"])
                    .rename(columns={
                        "categoria": "Cat.", "sesso": "Sesso",
                        "evento": "Evento", "vasca": "Vasca", "pb_tempo": "PB",
                    }),
                    use_container_width=True, hide_index=True,
                )

    with tab_evento:
        c1, c2, c3 = st.columns(3)
        cat   = c1.selectbox("Categoria", ["Tutte"] + sorted(df["categoria"].unique().tolist()), key="sq_cat")
        sesso = c2.selectbox("Sesso",     ["Tutti", "M", "F"], key="sq_sesso")
        vasca = c3.selectbox("Vasca",     ["Tutte"] + sorted(df["vasca"].unique().tolist()), key="sq_vasca")

        mask = pd.Series([True] * len(df))
        if cat   != "Tutte": mask &= df["categoria"] == cat
        if sesso != "Tutti": mask &= df["sesso"]     == sesso
        if vasca != "Tutte": mask &= df["vasca"]     == vasca

        df_filt = df[mask.values]
        if df_filt.empty:
            st.info("Nessun risultato con i filtri selezionati.")
        else:
            eventi = sorted(df_filt["evento"].unique())
            for ev in eventi:
                df_ev = df_filt[df_filt["evento"] == ev].sort_values("pb_sec")
                st.markdown(f"**{ev}**")
                st.dataframe(
                    df_ev[["atleta", "anno_nascita", "vasca", "pb_tempo"]]
                    .rename(columns={
                        "atleta": "Atleta", "anno_nascita": "Anno",
                        "vasca": "Vasca", "pb_tempo": "PB",
                    }),
                    use_container_width=True, hide_index=True,
                )


def sezione_gara():
    st.header("🏆 Ricerca per Competizione / Gara")

    comp = load_competizioni()
    comp["label"] = comp.apply(
        lambda r: fmt_comp_label(r["nome"], r["data_anno"], r["data_mese"]), axis=1
    )
    scelta = st.selectbox("Seleziona competizione", comp["label"].tolist())
    comp_row = comp[comp["label"] == scelta].iloc[0]

    st.divider()

    df = get_competizione_risultati(int(comp_row["id"]))
    if df.empty:
        st.info("Nessun risultato per questa competizione.")
        return

    n_atleti = df["atleta"].nunique()
    n_eventi = df[["evento", "vasca", "categoria", "sesso"]].drop_duplicates().shape[0]
    st.markdown(f"**{n_atleti}** atleti &nbsp;·&nbsp; **{n_eventi}** eventi")

    # Filtri
    c1, c2, c3, c4 = st.columns(4)
    cat   = c1.selectbox("Categoria", ["Tutte"] + sorted(df["categoria"].unique().tolist()), key="gc_cat")
    sesso = c2.selectbox("Sesso",     ["Tutti", "M", "F"], key="gc_sesso")
    vasca = c3.selectbox("Vasca",     ["Tutte"] + sorted(df["vasca"].unique().tolist()), key="gc_vasca")
    soc   = c4.selectbox("Società",   ["Tutte"] + sorted(df["societa"].unique().tolist()), key="gc_soc")

    mask = pd.Series([True] * len(df))
    if cat   != "Tutte": mask &= df["categoria"] == cat
    if sesso != "Tutti": mask &= df["sesso"]     == sesso
    if vasca != "Tutte": mask &= df["vasca"]     == vasca
    if soc   != "Tutte": mask &= df["societa"]   == soc
    df_filt = df[mask.values]

    if df_filt.empty:
        st.info("Nessun risultato con i filtri selezionati.")
        return

    # Raggruppa per evento
    eventi_unici = df_filt[["evento", "vasca", "categoria", "sesso"]].drop_duplicates()
    eventi_unici = eventi_unici.sort_values(["categoria", "sesso", "evento"])

    for _, ev_row in eventi_unici.iterrows():
        df_ev = df_filt[
            (df_filt["evento"]     == ev_row["evento"]) &
            (df_filt["vasca"]      == ev_row["vasca"])  &
            (df_filt["categoria"]  == ev_row["categoria"]) &
            (df_filt["sesso"]      == ev_row["sesso"])
        ].sort_values("tempo_sec")

        if df_ev.empty:
            continue

        emoji = STILE_EMOJI.get(ev_row["evento"].split(" ", 1)[1] if " " in ev_row["evento"] else "", "🏊")
        cat_l = ev_row["categoria"]
        sesso_l = "Maschi" if ev_row["sesso"] == "M" else "Femmine"
        vasca_l = ev_row["vasca"]
        label = f"{emoji} {ev_row['evento']} — {cat_l} {sesso_l} (vasca {vasca_l})"

        with st.expander(label, expanded=False):
            col_chart, col_table = st.columns([1, 1])

            with col_table:
                st.dataframe(
                    df_ev[["pos", "atleta", "anno_nascita", "societa", "tempo_str"]]
                    .rename(columns={
                        "pos": "Pos.", "atleta": "Atleta",
                        "anno_nascita": "Anno", "societa": "Società",
                        "tempo_str": "Tempo",
                    }),
                    use_container_width=True, hide_index=True,
                )

            with col_chart:
                top = df_ev.head(20)
                fig = go.Figure(go.Bar(
                    x=top["tempo_sec"],
                    y=top["atleta"],
                    orientation="h",
                    text=top["tempo_str"],
                    textposition="outside",
                    marker_color="#1a73e8",
                ))
                fig.update_layout(
                    yaxis=dict(autorange="reversed"),
                    height=max(300, len(top) * 28),
                    margin=dict(l=160, r=60, t=20, b=30),
                    xaxis_title="Secondi",
                )
                st.plotly_chart(fig, use_container_width=True)


# ─── Dashboard home ───────────────────────────────────────────────────────────

def sezione_home():
    st.header("📊 Riepilogo Generale")

    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Atleti",        query("SELECT COUNT(*) AS n FROM atleti").iloc[0,0])
    c2.metric("Società",       query("SELECT COUNT(*) AS n FROM societa").iloc[0,0])
    c3.metric("Tipologie gara",query("SELECT COUNT(*) AS n FROM gare").iloc[0,0])
    c4.metric("Competizioni",  query("SELECT COUNT(*) AS n FROM competizioni").iloc[0,0])
    c5.metric("Risultati",     query("SELECT COUNT(*) AS n FROM risultati").iloc[0,0])

    st.divider()

    col1, col2 = st.columns(2)

    with col1:
        st.subheader("Top 10 Personal Best — EA Maschi 50m Stile Libero (vasca 50m)")
        df = query("""
            SELECT atleta, anno_nascita, societa, pb_tempo, pb_sec
            FROM personal_best
            WHERE categoria='EA' AND sesso='M' AND evento='50m Stile Libero' AND vasca='50m'
            ORDER BY pb_sec LIMIT 10
        """)
        st.dataframe(
            df[["atleta","anno_nascita","societa","pb_tempo"]].rename(columns={
                "atleta":"Atleta","anno_nascita":"Anno","societa":"Società","pb_tempo":"PB"
            }),
            use_container_width=True, hide_index=True
        )

    with col2:
        st.subheader("Top 10 Personal Best — EA Femmine 50m Stile Libero (vasca 50m)")
        df = query("""
            SELECT atleta, anno_nascita, societa, pb_tempo, pb_sec
            FROM personal_best
            WHERE categoria='EA' AND sesso='F' AND evento='50m Stile Libero' AND vasca='50m'
            ORDER BY pb_sec LIMIT 10
        """)
        st.dataframe(
            df[["atleta","anno_nascita","societa","pb_tempo"]].rename(columns={
                "atleta":"Atleta","anno_nascita":"Anno","societa":"Società","pb_tempo":"PB"
            }),
            use_container_width=True, hide_index=True
        )

    st.divider()

    col3, col4 = st.columns(2)

    with col3:
        st.subheader("Atleti per Società")
        df = query("""
            SELECT s.nome AS societa, COUNT(DISTINCT r.atleta_id) AS atleti
            FROM risultati r JOIN societa s ON s.id=r.societa_id
            GROUP BY s.id ORDER BY atleti DESC LIMIT 15
        """)
        fig = px.bar(df, x="atleti", y="societa", orientation="h",
                     color="atleti", color_continuous_scale="Blues")
        fig.update_layout(yaxis=dict(autorange="reversed"), height=400,
                          margin=dict(l=180, r=20, t=20, b=30), showlegend=False)
        st.plotly_chart(fig, use_container_width=True)

    with col4:
        st.subheader("Risultati per Competizione")
        df = query("""
            SELECT c.nome AS competizione, COUNT(*) AS risultati
            FROM risultati r JOIN competizioni c ON c.id=r.competizione_id
            GROUP BY c.id ORDER BY risultati DESC
        """)
        fig = px.pie(df, names="competizione", values="risultati",
                     color_discrete_sequence=px.colors.qualitative.Set3)
        fig.update_layout(height=400, margin=dict(l=0, r=0, t=20, b=0))
        st.plotly_chart(fig, use_container_width=True)


def sezione_miglioramenti():
    st.header("📈 Miglioramenti nel Tempo")
    st.caption(
        "Per ogni atleta e disciplina vengono confrontati il primo tempo registrato "
        "e il personal best. È mostrato solo chi ha almeno 2 risultati nella disciplina."
    )

    # ─── Filtri ───────────────────────────────────────────────────────────────
    col1, col2, col3, col4, col5 = st.columns(5)

    gare_df = load_gare()
    societa_df = load_societa()
    anni_df = query("SELECT DISTINCT anno FROM atleti ORDER BY anno")

    eventi_opz = ["Tutti"] + sorted(gare_df["evento"].unique().tolist())
    vasca_opz  = ["Tutte"] + sorted(gare_df["vasca"].unique().tolist())

    ev_sel   = col1.selectbox("Disciplina",      eventi_opz, key="miglio_ev")
    vasca_sel= col2.selectbox("Vasca",           vasca_opz,  key="miglio_vasca")
    cat_sel  = col3.selectbox("Categoria",       ["Tutte", "EA", "EB"], key="miglio_cat")
    sesso_sel= col4.selectbox("Sesso",           ["Tutti", "M", "F"],   key="miglio_sesso")

    anni_list = ["Tutti"] + [str(a) for a in anni_df["anno"].tolist()]
    anno_sel  = col5.selectbox("Anno di nascita", anni_list, key="miglio_anno")

    # Secondo filtro: società (più ampio, in una riga separata)
    soc_opz  = ["Tutte"] + societa_df["nome"].tolist()
    soc_sel  = st.selectbox("Società", soc_opz, key="miglio_soc")

    # ─── Query: tutti i risultati individuali ─────────────────────────────────
    df = query("""
        SELECT
            a.nome      AS atleta,
            a.anno      AS anno_nascita,
            s.nome      AS societa,
            g.categoria, g.sesso, g.evento, g.vasca,
            c.data_anno AS comp_anno,
            c.data_mese AS comp_mese,
            r.tempo_sec
        FROM risultati r
        JOIN atleti       a ON a.id = r.atleta_id
        JOIN societa      s ON s.id = r.societa_id
        JOIN gare         g ON g.id = r.gara_id
        JOIN competizioni c ON c.id = r.competizione_id
    """)

    # ─── Applica filtri ───────────────────────────────────────────────────────
    if ev_sel    != "Tutti":  df = df[df["evento"]      == ev_sel]
    if vasca_sel != "Tutte":  df = df[df["vasca"]       == vasca_sel]
    if cat_sel   != "Tutte":  df = df[df["categoria"]   == cat_sel]
    if sesso_sel != "Tutti":  df = df[df["sesso"]       == sesso_sel]
    if anno_sel  != "Tutti":  df = df[df["anno_nascita"]== int(anno_sel)]
    if soc_sel   != "Tutte":  df = df[df["societa"]     == soc_sel]

    if df.empty:
        st.info("Nessun dato con i filtri selezionati.")
        return

    # ─── Calcolo miglioramento ────────────────────────────────────────────────
    # Per ogni atleta+evento+vasca: primo tempo (cronologicamente) e PB
    group_key = ["atleta", "anno_nascita", "societa", "categoria", "sesso", "evento", "vasca"]

    # Ordina per data (anno, mese) poi per tempo, così .first() = primo storico
    df_sorted = df.sort_values(["comp_anno", "comp_mese", "tempo_sec"])

    first_time = (
        df_sorted.groupby(group_key, as_index=False)["tempo_sec"]
        .first()
        .rename(columns={"tempo_sec": "primo_sec"})
    )
    best_time = (
        df.groupby(group_key, as_index=False)["tempo_sec"]
        .min()
        .rename(columns={"tempo_sec": "pb_sec"})
    )
    n_risultati = (
        df.groupby(group_key, as_index=False)["tempo_sec"]
        .count()
        .rename(columns={"tempo_sec": "n_risultati"})
    )

    merged = first_time.merge(best_time, on=group_key).merge(n_risultati, on=group_key)

    # Solo chi ha migliorato (almeno 2 risultati, e pb < primo)
    merged = merged[merged["n_risultati"] >= 2].copy()
    merged["delta_sec"] = merged["primo_sec"] - merged["pb_sec"]
    merged["delta_pct"]  = (merged["delta_sec"] / merged["primo_sec"] * 100).round(1)

    # Converti secondi in stringa leggibile
    def sec_to_str(s: float) -> str:
        s = float(s)
        if s >= 60:
            m = int(s) // 60
            rem = s - m * 60
            return f"{m}:{rem:05.2f}"
        return f"{s:.2f}"

    merged["primo_str"] = merged["primo_sec"].apply(sec_to_str)
    merged["pb_str"]    = merged["pb_sec"].apply(sec_to_str)
    merged["miglioramento"] = merged["delta_sec"].apply(lambda x: f"-{x:.2f}s")

    merged = merged.sort_values("delta_sec", ascending=False)

    if merged.empty:
        st.info("Nessun atleta ha ancora migliorato il proprio tempo con i filtri selezionati.")
        return

    st.markdown(f"**{len(merged)}** progressioni trovate")

    # Grafico top 20 per miglioramento assoluto
    top = merged.head(20).reset_index(drop=True)
    top["label"] = top["atleta"] + " (" + top["anno_nascita"].astype(str) + ") — " + top["societa"] + " · " + top["evento"]
    fig = go.Figure(go.Bar(
        x=top["delta_sec"],
        y=top["label"],
        orientation="h",
        text=top["miglioramento"],
        textposition="outside",
        marker_color="#2ecc71",
    ))
    fig.update_layout(
        title="Top 20 miglioramenti assoluti (secondi)",
        xaxis_title="Secondi guadagnati",
        yaxis=dict(autorange="reversed"),
        height=max(400, len(top) * 30),
        margin=dict(l=280, r=80, t=50, b=40),
    )
    st.plotly_chart(fig, use_container_width=True)

    # Tabella
    st.dataframe(
        merged[[
            "atleta", "anno_nascita", "societa",
            "categoria", "sesso", "evento", "vasca",
            "primo_str", "pb_str", "miglioramento", "delta_pct", "n_risultati"
        ]].rename(columns={
            "atleta": "Atleta", "anno_nascita": "Anno", "societa": "Società",
            "categoria": "Cat.", "sesso": "Sesso", "evento": "Disciplina",
            "vasca": "Vasca", "primo_str": "Primo tempo",
            "pb_str": "Personal Best", "miglioramento": "Miglioramento",
            "delta_pct": "% miglio.", "n_risultati": "N° gare",
        }),
        use_container_width=True,
        hide_index=True,
    )


# ─── Main ─────────────────────────────────────────────────────────────────────

SEZIONI = {
    "🏠 Home":          sezione_home,
    "👤 Atleta":        sezione_atleta,
    "🏊 Evento":        sezione_evento,
    "🏟️ Squadra":      sezione_squadra,
    "🏆 Competizione":  sezione_gara,
    "📈 Miglioramenti": sezione_miglioramenti,
}

def main():
    if not DB_PATH.exists():
        st.error(f"Database non trovato: {DB_PATH.resolve()}")
        st.info("Esegui prima: `python nuoto_sardegna_pb.py` e `python db_setup.py`")
        st.stop()

    st.sidebar.image(
        "https://upload.wikimedia.org/wikipedia/commons/thumb/8/8b/"
        "Federazione_Italiana_Nuoto_logo.svg/200px-Federazione_Italiana_Nuoto_logo.svg.png",
        width=80,
    )
    st.sidebar.title("Nuoto Sardegna")
    st.sidebar.caption("Esordienti A & B — Tempi e Personal Best")
    st.sidebar.divider()

    scelta = st.sidebar.radio("Naviga", list(SEZIONI.keys()))
    st.sidebar.divider()
    if st.sidebar.button("🔄 Aggiorna dati"):
        st.cache_data.clear()
        st.rerun()
    st.sidebar.caption("Dati: nuotosardegna.it")

    SEZIONI[scelta]()


if __name__ == "__main__":
    main()
