import sqlite3, pandas as pd
conn = sqlite3.connect('nuoto.db')

print("=== Competizioni con duplicati ===")
rows = conn.execute("""
    SELECT c.nome, c.data_anno, c.data_mese, COUNT(*) as dup_groups
    FROM (
        SELECT atleta_id, gara_id, competizione_id, tempo_str, COUNT(*) as n
        FROM risultati
        GROUP BY atleta_id, gara_id, competizione_id, tempo_str
        HAVING n > 1
    ) d
    JOIN competizioni c ON c.id = d.competizione_id
    GROUP BY c.id
    ORDER BY dup_groups DESC
""").fetchall()
for r in rows:
    print(f"  {r[3]:4d} dup  {r[1]}/{r[2]}  {r[0]}")

conn.close()

# Controlla nel CSV
df = pd.read_csv('output/tutti_i_tempi.csv')
print()
print("=== Righe duplicate nel CSV per fonte ===")
dup = df[df.duplicated(subset=['full_name','year','event','pool','time_str','source','data_anno','data_mese'], keep=False)]
print(dup.groupby(['source','data_anno','data_mese']).size().sort_values(ascending=False).head(10).to_string())
