import requests
from bs4 import BeautifulSoup

H = {"User-Agent": "Mozilla/5.0"}
r = requests.get("https://www.nuotosardegna.it/category/risultati-nuoto/", headers=H, timeout=15)
soup = BeautifulSoup(r.text, "lxml")

# Prova vari selettori
for sel in ["a.td-next-page", ".td-next-page", "a.td-icon-menu-right",
            ".td-icon-menu-right", "a[aria-label='next-page']",
            ".td-next-page-wrap", ".td-pagination"]:
    found = soup.select(sel)
    print(f"{sel!r:45} -> {len(found)} trovati")
    for el in found[:2]:
        print(f"  tag={el.name}, class={el.get('class')}, href={el.get('href','')[:60]}")
