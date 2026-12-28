#!/usr/bin/env python3
"""Met à jour lnr_index.json : effectifs LNR (transferts) + photos manquantes cherchées sur les sites des clubs."""
import sys, json, re, subprocess, unicodedata, datetime, getpass, ftplib
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlparse

ICI = Path(__file__).resolve().parent
FICHIER = ICI / "lnr_index.json"
SITES = {
    "bayonne": "https://www.abrugby.fr", "bordeaux-begles": "https://www.ubbrugby.com",
    "castres": "https://www.castres-olympique.com", "clermont": "https://www.asm-rugby.com",
    "la-rochelle": "https://www.staderochelais.com", "lyon": "https://www.lourugby.fr",
    "montpellier": "https://www.montpellier-rugby.com", "paris": "https://www.stade.fr",
    "pau": "https://www.section-paloise.com", "perpignan": "https://www.usap.fr",
    "racing-92": "https://www.racing92.fr", "toulon": "https://www.rctoulon.com",
    "toulouse": "https://www.stadetoulousain.fr", "vannes": "https://www.rugbyclubvannes.bzh",
}
POSTES = ["1ère ligne", "2ème ligne", "3ème ligne", "Demi de mêlée", "Demi d'ouverture", "Ailier", "Arrière", "Centre"]

def slug(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")

def lire(url):
    r = subprocess.run(["curl", "-sfL", "--max-time", "20", "-A", "Mozilla/5.0", url], capture_output=True)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""

class Page(HTMLParser):
    """Relève les liens, les images et, sur le site LNR, le poste de chaque joueur."""
    def __init__(self, html):
        super().__init__()
        self.liens, self.images, self.joueurs, self.poste, self.titre = [], [], {}, "", False
        self.feed(html)
    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag in ("h2", "h3"):
            self.titre = True
        if tag == "a" and a.get("href"):
            self.liens.append(a["href"])
            m = re.search(r"/joueur/\d+-([a-z0-9-]+)", a["href"])
            if m and self.poste:
                self.joueurs.setdefault(re.sub(r"-\d+$", "", m.group(1)), self.poste)
        if tag == "img":
            src = a.get("data-src") or a.get("src", "")
            self.images.append((a.get("alt", ""), src, a.get("class", "")))
    def handle_data(self, d):
        if self.titre and d.strip() in POSTES:
            self.poste = d.strip()
    def handle_endtag(self, tag):
        if tag in ("h2", "h3"):
            self.titre = False

def effectif(club, anciens):
    p = Page(lire(f"https://top14.lnr.fr/club/{club}/effectif-staff"))
    if len(p.joueurs) < 30:
        print(f"  {club} : page LNR illisible, ancien effectif conservé")
        return anciens
    for j in anciens:
        j["n"] = re.sub(r" \d+$", "", j["n"])
    avant = {slug(j["n"]): j for j in anciens}
    photos = {slug(alt): src for alt, src, cl in p.images if "player-img" in cl and "cdn.lnr.fr/joueur/" in src}
    noms = {slug(alt): alt for alt, src, cl in p.images if "player-img" in cl}
    liste = []
    for k, poste in p.joueurs.items():
        ancien = avant.get(k, {})
        nom = ancien.get("n") or noms.get(k) or k.replace("-", " ").title()
        liste.append({"n": nom, "u": photos.get(k) or ancien.get("u", ""), "p": poste})
    arrivees = [j["n"] for j in liste if slug(j["n"]) not in avant]
    departs = [j["n"] for k, j in avant.items() if k not in p.joueurs]
    if arrivees: print(f"  {club}, arrivées : {', '.join(arrivees)}")
    if departs: print(f"  {club}, départs : {', '.join(departs)}")
    return liste

def chercher_photos(club, manquants):
    """Parcourt les pages « effectif / joueurs » du site du club. Ne garde une image
    que si son texte ou son nom de fichier contient tous les mots du nom du joueur."""
    base = SITES[club]
    domaine = urlparse(base).netloc.replace("www.", "")
    a_voir, vues = [base], set()
    while a_voir and len(vues) < 100 and any(not j["u"] for j in manquants):
        url = a_voir.pop(0)
        if url in vues: continue
        vues.add(url)
        p = Page(lire(url))
        for alt, src, _ in p.images:
            if not src or src.startswith("data:"): continue
            mots = set((slug(alt) + "-" + slug(src.rsplit("/", 1)[-1])).split("-"))
            for j in manquants:
                if not j["u"] and set(slug(j["n"]).split("-")) <= mots:
                    j["u"] = urljoin(url, src)
                    print(f"  photo trouvée : {j['n']}  {j['u']}")
        for href in p.liens:
            lien = urljoin(url, href).split("#")[0]
            if domaine not in urlparse(lien).netloc or lien in vues: continue
            s = slug(urlparse(lien).path)
            if any(all(m in s for m in slug(j["n"]).split("-")) for j in manquants if not j["u"]):
                a_voir.insert(0, lien)
            elif re.search(r"effectif|equipe|joueur|squad|pro(-|$)", s):
                a_voir.append(lien)

def main():
    data = json.loads(FICHIER.read_text(encoding="utf-8")) if FICHIER.exists() else {"clubs": {}}
    for club in SITES:
        print(club)
        liste = effectif(club, data["clubs"].get(club, []))
        chercher_photos(club, [j for j in liste if not j["u"]])
        data["clubs"][club] = liste
    if not any(data["clubs"].values()):
        sys.exit("Aucun club lu : rien n'est modifié.")
    data["date"] = datetime.date.today().isoformat()
    if FICHIER.exists():
        FICHIER.replace(ICI / "lnr_index.ancien.json")
    FICHIER.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    reste = [j["n"] for l in data["clubs"].values() for j in l if not j["u"]]
    print(f"\n{len(reste)} joueurs sans photo : {', '.join(reste)}")

    login = input("\nIdentifiant Free pour envoyer le fichier (Entrée pour ne pas envoyer) : ").strip() if sys.stdin.isatty() else ""
    if login:
        with ftplib.FTP("ftpperso.free.fr", login, getpass.getpass("Mot de passe : "), timeout=30) as ftp:
            dossier = input("Dossier top14_data sur le site [top14_data] : ").strip() or "top14_data"
            ftp.cwd(dossier)
            with FICHIER.open("rb") as f:
                ftp.storbinary("STOR lnr_index.json", f)
        print("Fichier envoyé.")

if __name__ == "__main__":
    main()
