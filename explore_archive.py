import requests
from bs4 import BeautifulSoup

H = {"User-Agent": "Mozilla/5.0"}
for pg in range(1, 10):
    url = (
        f"https://www.nuotosardegna.it/category/risultati-nuoto/page/{pg}/"
        if pg > 1
        else "https://www.nuotosardegna.it/category/risultati-nuoto/"
    )
    r = requests.get(url, headers=H, timeout=15)
    if r.status_code == 404:
        print(f"Pagina {pg}: 404 - fine")
        break
    soup = BeautifulSoup(r.text, "lxml")
    titles = soup.select(".td-module-title a")
    next_btn = soup.select_one("a.td-next-page, .td-icon-menu-right, a[aria-label='next-page']")
    print(f"Pagina {pg}: {len(titles)} articoli | next={bool(next_btn)}")
    for t in titles:
        txt = t.get_text(strip=True)
        print(f"  {txt}")
    print()
