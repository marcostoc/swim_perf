import sqlite3, pandas as pd

conn = sqlite3.connect('nuoto.db')

# Recupera tutti i risultati di LEDDA Giorgia per 50m SL
rows = conn.execute("""
    SELECT a.nome, a.anno, g.evento, g.vasca, c.nome AS comp, c.data_anno, c.data_mese,
           r.pos, r.tempo_str, r.tempo_sec
    FROM risultati r
    JOIN atleti a ON a.id = r.atleta_id
    JOIN gare g ON g.id = r.gara_id
    JOIN competizioni c ON c.id = r.competizione_id
    WHERE a.nome LIKE '%LEDDA%' AND g.evento = '50m Stile Libero'
    ORDER BY c.data_anno, c.data_mese, r.tempo_sec
""").fetchall()
print("LEDDA - 50m SL:")
for r in rows:
    print(f"  {r[5]}/{r[6]:02d}  pos={r[7]}  tempo={r[8]} ({r[9]:.2f}s)  comp={r[4]}")

print()
# Quanti atleti hanno un primo tempo > 2x il PB
df = pd.read_sql_query("""
    SELECT a.nome, a.anno, g.evento, g.vasca, g.distanza,
           c.data_anno, c.data_mese, r.tempo_str, r.tempo_sec
    FROM risultati r
    JOIN atleti a ON a.id = r.atleta_id
    JOIN gare g ON g.id = r.gara_id
    JOIN competizioni c ON c.id = r.competizione_id
    ORDER BY a.id, g.id, c.data_anno, c.data_mese, r.tempo_sec
""", conn)

group_key = ['nome','anno','evento','vasca']
first_t = df.sort_values(['data_anno','data_mese','tempo_sec']).groupby(group_key, as_index=False)['tempo_sec'].first().rename(columns={'tempo_sec':'primo'})
best_t = df.groupby(group_key, as_index=False)['tempo_sec'].min().rename(columns={'tempo_sec':'pb'})
merged = first_t.merge(best_t, on=group_key)
merged['ratio'] = merged['primo'] / merged['pb']
outliers = merged[merged['ratio'] > 1.5].sort_values('ratio', ascending=False)
print(f"\nAtleti con primo tempo > 1.5x il PB: {len(outliers)}")
print(outliers[['nome','anno','evento','vasca','primo','pb','ratio']].head(10).to_string())

conn.close()
