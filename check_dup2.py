import pandas as pd

df = pd.read_csv('output/tutti_i_tempi.csv')

# Controlla quante righe uniche ci sono per ogni competizione
comp = 'CAMPIONATO REGIONALE ESTIVO ESORDIENTI A'
anno, mese = 2024, 7
sub = df[(df['source']==comp) & (df['data_anno']==anno) & (df['data_mese']==mese)]
print(f"Righe totali: {len(sub)}")

# Sono tutte duplicate? Controlla duplicati su tutti i campi
dup = sub.duplicated(keep=False)
print(f"Righe duplicate (tutti i campi): {dup.sum()}")

# Forse ci sono due PDF diversi? Controlla con subset senza 'pos'
dup2 = sub.duplicated(subset=['full_name','year','event','pool','time_str'], keep=False)
print(f"Duplicate su atleta+gara+tempo: {dup2.sum()}")

# Mostra un esempio duplicato
ex = sub[sub.duplicated(subset=['full_name','year','event','pool','time_str'], keep=False)].head(4)
print()
print("Esempio duplicato:")
print(ex[['full_name','year','event','pool','time_str','pos','club']].to_string())
