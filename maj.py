#!/usr/bin/env python3
"""Effectifs, entraîneurs et photos : Top 14 (LNR), Ligue 1 (ligue1.com), Europa League (uefa.com).
Photo manquante : site du club (Top 14), Wikipédia, TheSportsDB, All.Rugby."""
import html as entites, json, re, time, datetime, subprocess
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import quote
import maj_top14 as top
from maj_top14 import slug

ICI = Path(__file__).resolve().parent
AUJ = datetime.date.today().isoformat()
UA = "TP14-effectifs/4.0 (https://github.com/romg13/TP14)"
# Entraîneurs principaux Top 14 2026-2027 (Wikipédia, consulté le 28/12/2026) : à corriger ici en cas de changement
COACHS = {"bayonne": "Gerard Fraser", "bordeaux-begles": "Yannick Bru", "castres": "Xavier Sadourny",
    "clermont": "Christophe Urios", "la-rochelle": "Ronan O'Gara", "lyon": "Karim Ghezal", "montpellier": "Joan Caudullo",
    "pau": "Sébastien Piqueronies", "perpignan": "Laurent Labit", "racing-92": "Patrice Collazo", "paris": "Paul Gustard",
    "toulon": "Franck Azéma", "toulouse": "Ugo Mola", "vannes": "Jean-Noël Spitzer"}

def lire(url, agent=UA):
    r = subprocess.run(["curl", "-sfL", "--compressed", "--max-time", "30", "-A", agent, url], capture_output=True)
    return r.stdout.decode("utf-8", "replace") if r.returncode == 0 else ""

def lire_json(url):
    try: return json.loads(lire(url))
    except ValueError: return {}

def existe(url):
    return subprocess.run(["curl", "-sfIL", "--max-time", "15", "-A", UA, "-o", "/dev/null", url]).returncode == 0

def charger(nom):
    f = ICI / nom
    return json.loads(f.read_text(encoding="utf-8")) if f.exists() else {"clubs": {}, "noms": {}}

def ecrire(nom, data):
    (ICI / nom).write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

# ---------- Top 14 ----------
def top14():
    data = charger("lnr_index.json")
    for club in top.SITES:
        # une photo de secours est retirée ici puis remise par completer(), avec son étiquette
        anciens = [dict(j, u="") if j.get("s") else j for j in data["clubs"].get(club, []) if j["p"] != "Entraîneur"]
        liste = top.effectif(club, anciens)
        top.chercher_photos(club, [j for j in liste if not j["u"]])
        nom = COACHS[club]
        avant = next((j for j in data["clubs"].get(club, []) if j["p"] == "Entraîneur" and j["n"] == nom), {})
        data["clubs"][club] = [{"n": nom, "u": avant.get("u", ""), "p": "Entraîneur", "s": avant.get("s", "")}] + liste
    data["date"] = AUJ
    return data

# ---------- Ligue 1 ----------
API = "https://ma-api.ligue1.fr/"
def vraie_photo(assets):
    for cle in ("bustPictures", "facePictures"):
        u = (assets or {}).get(cle, {}).get("large", "")
        if "/players/" in u and "defaultAssets" not in u: return u      # pas les silhouettes grises
    return ""

def ligue1():
    data = charger("ligue1.json")
    clubs = lire_json(API + "championship-clubs").get("championshipsClubs", {})
    saison = max((c["season"] for c in clubs.values()), default=0)
    actifs = [c for c in clubs.values() if c["season"] == saison and c["championships"].get("1", {}).get("active")]
    print(f"Ligue 1 : {len(actifs)} clubs (saison {saison})")
    if len(actifs) < 16: return data
    neuf = {"date": AUJ, "clubs": {}, "noms": {}}
    for c in actifs:
        cle = slug(c["name"])
        r = lire_json(API + "championship-club-summary/" + c["id"])
        squad = r.get("squad", {})
        joueurs = squad.get("players", {})
        liste = []
        for groupe, poste in (("goalkeepersIds", "Gardien"), ("defendersIds", "Défenseur"),
                              ("midfieldersIds", "Milieu"), ("strikersIds", "Attaquant")):
            ids = squad.get(groupe, [])
            for i in (ids.values() if isinstance(ids, dict) else ids):
                j = joueurs.get(i)
                if j:
                    nom = f'{j.get("firstName") or ""} {j.get("lastName") or ""}'.strip()
                    liste.append({"n": nom, "u": vraie_photo(j.get("assets")), "p": poste, "a": (j.get("birthDate") or "")[:4]})
                    if j.get("jerseyNumber"): liste[-1]["no"] = j["jerseyNumber"]
        m = r.get("manager") or {}
        nom = (f'{m.get("firstName") or ""} {m.get("lastName") or ""}'.strip() or m.get("name", "")) if isinstance(m, dict) else str(m)
        if nom:
            liste.insert(0, {"n": nom, "u": vraie_photo(m.get("assets")) if isinstance(m, dict) else "", "p": "Entraîneur"})
        else:
            print(f"  {cle} : entraîneur absent ({json.dumps(m)[:200]})")
        if len(liste) < 15:
            print(f"  {cle} : effectif illisible, ancien conservé")
            liste = data["clubs"].get(cle, liste)
        neuf["clubs"][cle], neuf["noms"][cle] = liste, c["name"]
    return neuf

# ---------- Europa League ----------
UEFA = "https://www.uefa.com"
ROLES = {"goalkeepers": "Gardien", "defenders": "Défenseur", "midfielders": "Milieu", "forwards": "Attaquant",
         "coach": "Entraîneur", "coaches": "Entraîneur"}

class Effectif(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.liste, self.role, self.titre = [], "", False
        self.dans_numero, self.numero = False, None
        self.feed(html)
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "h2" and "squadlist--role" in (a.get("class") or ""):
            self.titre = True
        elif tag == "span" and "squad--player-num" in (a.get("class") or ""):
            self.dans_numero, self.numero = True, None
        elif tag == "pk-avatar" and self.role and a.get("alt"):
            self.liste.append({"n": a["alt"].strip(), "u": a.get("src") or "", "p": self.role})
            if self.numero and self.role != "Entraîneur": self.liste[-1]["no"] = self.numero
            self.numero = None
    def handle_data(self, d):
        if self.dans_numero and d.strip():
            self.numero = int(d.strip()) if d.strip().isdigit() else None
            self.dans_numero = False
        if self.titre and d.strip():
            self.role = ROLES.get(d.strip().lower(), d.strip())
            self.titre = False

def uefa():
    data = charger("uefa.json")
    page = lire(UEFA + "/uefaeuropaleague/clubs/")
    liens, avant = [], ""
    for href, num, nom in re.findall(r'href="(/uefaeuropaleague/clubs/(\d+)--([a-z0-9-]+)/)"', page):
        if any(l[1] == num for l in liens): continue
        if nom < avant: break                 # au-delà : les clubs éliminés avant la phase de ligue
        liens.append((href, num, nom)); avant = nom
    print(f"Europa League : {len(liens)} clubs")
    if len(liens) < 30: return data
    neuf = {"date": AUJ, "clubs": {}, "noms": {}}
    for href, num, cle in liens:
        html = lire(UEFA + href + "squad/")
        liste = Effectif(html).liste
        titre = re.search(r"<title>\s*([^|<]+?)\s*\|", html)
        vus = {slug(j["n"]) + j["p"]: j for j in data["clubs"].get(cle, [])}
        for j in liste:
            if j["u"] and not existe(j["u"]): j["u"] = ""
        if len(liste) < 15:
            print(f"  {cle} : effectif illisible, ancien conservé")
            liste = data["clubs"].get(cle, liste)
        elif not any(j["p"] == "Entraîneur" for j in liste):
            print(f"  {cle} : entraîneur non trouvé")
        neuf["clubs"][cle] = liste
        neuf["noms"][cle] = entites.unescape(titre.group(1)) if titre else cle
        time.sleep(1)
    return neuf

# ---------- Photos manquantes ----------
# Un homonyme en direct serait pire qu'une absence : en plus du nom, il faut pour un joueur
# son année de naissance (si connue) ou le nom de son club.
def mots(s): return set(slug(s).split("-"))
GENERIQUES = {"fc", "rc", "ac", "as", "sc", "club", "stade", "olympique", "de", "sporting", "athletic", "united", "city", "real"}

def meme_personne(texte, qui):
    if qui["coach"]: return True
    if qui["annee"]: return qui["annee"] in texte
    return bool((mots(qui["club"]) - GENERIQUES) & mots(texte))

def wikipedia(nom, sport, qui):
    for lang in ("fr", "en"):
        r = lire_json(f"https://{lang}.wikipedia.org/w/api.php?action=query&format=json&generator=search&gsrlimit=4"
                      f"&gsrsearch={quote(nom + ' ' + sport)}&prop=pageimages%7Cextracts&piprop=thumbnail&pithumbsize=600"
                      "&exintro=1&explaintext=1&exlimit=max")
        for p in sorted(r.get("query", {}).get("pages", {}).values(), key=lambda p: p.get("index", 9)):
            titre = re.sub(r"\s*\(.*\)", "", p.get("title", ""))
            texte = p.get("extract", "")[:1500]
            debut = texte[:400].lower()
            sport_ok = "rugby" in debut if sport == "rugby" else ("football" in debut and "rugby" not in debut)
            if mots(nom) <= mots(titre) and sport_ok and meme_personne(texte, qui) and p.get("thumbnail"):
                return p["thumbnail"]["source"]
        time.sleep(.2)
    return ""

def thesportsdb(nom, sport, qui):
    voulu = "Rugby" if sport == "rugby" else "Soccer"
    time.sleep(2.1)                            # clé gratuite : 30 requêtes par minute
    for p in lire_json("https://www.thesportsdb.com/api/v1/json/123/searchplayers.php?p=" + quote(nom)).get("player") or []:
        fiche = f'{p.get("dateBorn") or ""} {p.get("strTeam") or ""}'
        if p.get("strSport") == voulu and mots(nom) == mots(p.get("strPlayer", "")) and meme_personne(fiche, qui):
            return p.get("strCutout") or p.get("strThumb") or ""
    return ""

def allrugby(nom, sport, qui):
    if sport != "rugby": return ""
    s = slug(nom)
    page = lire("https://all.rugby/player/" + s, "Mozilla/5.0")
    m = re.search(rf"https://all\.rugby/photos/[^\"' ]+/{s}_[0-9a-f]+\.webp", page)
    return m.group(0) if m and meme_personne(page, qui) else ""

def completer(data, ancien, sport):
    connu = {slug(j["n"]): j for l in ancien["clubs"].values() for j in l if j.get("u") and j.get("s")}
    sources = [("Wikipédia", wikipedia), ("All.Rugby", allrugby), ("TheSportsDB", thesportsdb)]
    for club, liste in data["clubs"].items():
        for j in liste:
            qui = {"coach": j["p"] == "Entraîneur", "annee": j.pop("a", ""), "club": club}
            if j["u"]: continue
            if slug(j["n"]) in connu:
                j["u"], j["s"] = connu[slug(j["n"])]["u"], connu[slug(j["n"])]["s"]
                continue
            for nom_source, chercher in sources:
                u = chercher(j["n"], sport, qui)
                if u:
                    j["u"], j["s"] = u, nom_source
                    print(f"  photo {nom_source} : {j['n']}")
                    break

def main():
    rapport = [f"# Mise à jour du {AUJ}", ""]
    for titre, fichier, fabrique, sport in (("Top 14", "lnr_index.json", top14, "rugby"),
            ("Ligue 1", "ligue1.json", ligue1, "football"), ("Europa League", "uefa.json", uefa, "football")):
        try:
            ancien = charger(fichier)
            data = fabrique()
            completer(data, ancien, sport)
            ecrire(fichier, data)
        except Exception as e:                 # une source en panne ne bloque pas les autres
            print(f"{titre} : ÉCHEC {e!r}")
            rapport += [f"## {titre} : ÉCHEC ({e!r})", ""]
            continue
        tous = [(c, j) for c, l in data["clubs"].items() for j in l]
        sans = [f"{j['n']} ({c})" for c, j in tous if not j["u"]]
        sans_coach = [c for c, l in data["clubs"].items() if not any(j["p"] == "Entraîneur" for j in l)]
        rapport += [f"## {titre}", f"{len(data['clubs'])} clubs, {len(tous)} personnes, {len(sans)} sans photo.",
                    f"Clubs sans entraîneur : {', '.join(sans_coach) or 'aucun'}.", "",
                    "Sans photo : " + (", ".join(sans) or "aucun"), ""]
    (ICI / "rapport.md").write_text("\n".join(rapport), encoding="utf-8")
    print("\n".join(rapport))

if __name__ == "__main__":
    main()
