"""Calcule les données de la page « Statistiques » (lecture seule du corpus et du registre).
Usage : python3 -I statistiques.py  → écrit donnees-stats.json à côté de ce script.
Sources :
  - corpus figé du 25/11/2026 : liens cités par CW, liens internes vers les fiches ;
  - registre de vérification (lecture seule) : textes vérifiés, constats ;
  - étude du double standard : bord politique des 342 fiches personnalités."""
import csv, collections, html as H, json, os, re, sqlite3, sys
from urllib.parse import urlparse, unquote

ICI = os.path.dirname(os.path.abspath(__file__))
def _local(nom, env):  # réglages locaux, hors dépôt : variable d'environnement ou fichier caché à côté du script
    v = os.environ.get(env)
    if v: return v
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), nom)
    return open(p, encoding="utf-8").read().strip() if os.path.exists(p) else ""
PROJET = _local(".projet", "CONSPIRACY_PROJET")  # dossier des fichiers de publication du projet
sys.path.insert(0, os.path.join(PROJET, "scripts"))

corpus = json.load(open(os.path.join(PROJET, "donnees", "corpus-2026-11-25.json"), encoding="utf-8"))
db = sqlite3.connect("file:" + _local(".registre", "CONSPIRACY_REGISTRE") + "?mode=ro", uri=True)
db.row_factory = sqlite3.Row
textes = {r["id"]: dict(r) for r in db.execute("select id,genre,titre,url,date,statut,priorite from textes")}
for t in textes.values():  # hors champ mais vérifié : entre dans la base (même règle que build.py)
    if t["priorite"] == 9 and (t["statut"] or "").startswith("vérifié"): t["priorite"] = 8
pubs = collections.defaultdict(list)
for r in db.execute("select texte_id,verdict,gravite from affirmations where publiable='oui'"):
    pubs[r["texte_id"]].append(dict(r))
naff = collections.Counter(r[0] for r in db.execute("select texte_id from affirmations"))
db.close()

EQUIPE = {"conspiration", "rreichstadt", "rudyreichstadt", "tristanmf", "mtnn_victor", "valerieigounet"}
PODCASTS = ("open.spotify.com", "podcasts.apple.com", "deezer.com", "podcastaddict.com", "podcasts.google.com", "castbox.fm")
NAV = ("facebook.com/sharer", "twitter.com/intent", "x.com/intent", "linkedin.com/share", "wa.me", "t.me/share", "pinterest.")

def domaine(u):
    d = urlparse(u).netloc.lower()
    for p in ("www.", "m.", "mobile.", "amp.", "fr.", "en."):
        if d.startswith(p) and d.count(".") > 1: d = d[len(p):]
    return {"twitter.com": "x.com", "youtu.be": "youtube.com", "lemonde.fr": "lemonde.fr"}.get(d, d)

sources = collections.Counter()          # nombre de liens par domaine
sources_txt = collections.defaultdict(set)  # textes qui citent le domaine
maison = externes = 0
cites = collections.defaultdict(set)     # fiche (slug) -> textes qui y renvoient
notices = {}
for n in corpus["notices"]:
    slug = n["link"].rstrip("/").rsplit("/", 1)[-1]
    notices[slug] = {"id": f"N{n['id']}", "titre": H.unescape(n["title"]), "url": n["link"]}

for kind, items in (("A", corpus["posts"]), ("N", corpus["notices"])):
    for p in items:
        tid = f"{kind}{p['id']}"
        t = textes.get(tid)
        if not t or t["priorite"] == 9: continue
        for m in re.finditer(r'<a [^>]*href="([^"]+)"', p["html"] or ""):
            u = H.unescape(m.group(1)).strip()
            if not u.startswith("http") or any(x in u for x in NAV): continue
            d = domaine(u); path = urlparse(u).path.lower()
            if d.endswith("conspiracywatch.info"):
                mm = re.search(r"/notice/([^/?#]+)", path)
                if mm and mm.group(1) in notices and notices[mm.group(1)]["id"] != tid: cites[mm.group(1)].add(tid)
                continue
            if d.endswith(PODCASTS) or d in ("t.co", "bit.ly"): continue
            if d.startswith(("archive.", "web.archive.org")) or d in ("archive.is", "archive.ph", "archive.today"): d = "archives (Wayback, archive.today)"
            if d == "x.com":
                h = path.strip("/").split("/")[0]
                if h in ("hashtag", "search", "i", "intent"): continue
                if h in EQUIPE: d = "x.com (comptes de CW et de ses membres)"
            sources[d] += 1; sources_txt[d].add(tid)

# fiches les plus citées par les autres textes de CW
genre_notice = {t["id"]: t["genre"] for t in textes.values()}
def top_cites(genre, n=15):
    L = [(slug, len(v)) for slug, v in cites.items() if genre_notice.get(notices[slug]["id"]) == genre]
    L.sort(key=lambda x: -x[1])
    out = []
    for slug, k in L[:n]:
        nid = notices[slug]["id"]; P = pubs.get(nid, [])
        out.append({"id": nid, "titre": notices[slug]["titre"], "url": notices[slug]["url"], "n": k,
                    "verifie": (textes[nid]["statut"] or "").startswith("vérifié"), "constats": len(P),
                    "graves_moyens": sum(1 for a in P if a["gravite"] in ("grave", "moyenne"))})
    return out

# bord politique (étude du double standard)
bords = []
_cl = os.path.join(PROJET, "consolidation", "double-standard", "classement.csv")
if os.path.exists(_cl):
    with open(_cl, encoding="utf-8") as f:
        sample = f.read(2048); f.seek(0)
        rows = list(csv.DictReader(f, delimiter=";" if sample.count(";") > sample.count(",") else ","))
    col = "libelle" if "libelle" in rows[0] else next((c for c in rows[0] if c.lower() in ("groupe", "bord", "orientation", "classe")), None)
    idc = next((c for c in rows[0] if c.lower() in ("id", "texte_id")), None)
    if col:
        g = collections.defaultdict(lambda: {"fiches": 0, "aff": 0, "pb": 0})
        for r in rows:
            k = r[col].strip(); g[k]["fiches"] += 1
            if idc:
                tid = r[idc].strip(); g[k]["aff"] += naff.get(tid, 0); g[k]["pb"] += len(pubs.get(tid, []))
        bords = [{"groupe": k, **v} for k, v in sorted(g.items(), key=lambda x: -x[1]["fiches"])]

# par année : textes publiés par CW, textes vérifiés, constats
annees = collections.defaultdict(lambda: {"publies": 0, "verifies": 0, "aff": 0, "pb": 0})
for t in textes.values():
    y = (t["date"] or "")[:4]
    if not y.isdigit() or t["priorite"] == 9 or t["genre"] != "Article": continue
    a = annees[y]; a["publies"] += 1
    if (t["statut"] or "").startswith("vérifié"):
        a["verifies"] += 1; a["aff"] += naff.get(t["id"], 0); a["pb"] += len(pubs.get(t["id"], []))

# Presse seulement, textes publiés depuis 2021 (création de Franc-Tireur)
PLATEFORMES = ("x.com", "t.co", "youtube.com", "tiktok.com", "wikipedia.org", "facebook.com", "instagram.com", "telegram.me", "t.me",
               "dailymotion.com", "rumble.com", "odysee.com", "vimeo.com", "spotify.com", "apple.com", "google.com", "amazon.", "linkedin.com",
               "threads.net", "bsky.app", "deezer.com", "soundcloud.com", "podcast", "reddit.com", "github.com", "archive", "gettr.com", "truthsocial.com", "vk.com", "change.org",
               "gouv.fr", "europa.eu", "legifrance", "assemblee-nationale.fr", "senat.fr", "jean-jaures.org", "ifop.com", "doi.org", "scholar.")
presse21 = collections.Counter(); presse21_txt = collections.defaultdict(set)
for kind, items in (("A", corpus["posts"]), ("N", corpus["notices"])):
    for p in items:
        tid = f"{kind}{p['id']}"; t = textes.get(tid)
        if not t or t["priorite"] == 9 or not (t["date"] or "")[:4] >= "2021": continue
        for m in re.finditer(r'<a [^>]*href="([^"]+)"', p["html"] or ""):
            u = H.unescape(m.group(1)).strip()
            if not u.startswith("http") or any(x in u for x in NAV): continue
            d = domaine(u)
            if d.endswith("conspiracywatch.info") or any(x in d for x in PLATEFORMES): continue
            if d == "franceinfo.fr": d = "francetvinfo.fr"  # même média (franceinfo), deux domaines
            presse21[d] += 1; presse21_txt[d].add(tid)
# Grandes affaires de l'actualité : combien de textes de CW les évoquent (recherche par mots-clés, accents et casse ignorés)
import unicodedata
def _n(x): return unicodedata.normalize("NFD", x).encode("ascii", "ignore").decode().lower()
_docs = []
for kind, items in (("A", corpus["posts"]), ("N", corpus["notices"])):
    for p in items:
        tid = f"{kind}{p['id']}"; t = textes.get(tid)
        if not t or t["priorite"] == 9: continue
        _docs.append((_n(H.unescape(t["titre"] or "")), _n(H.unescape(re.sub(r"<[^>]+>", " ", p["html"] or "")))))
SUJETS = [  # (groupe, sujet, année, motifs)
 ("Emmanuel Macron et le gouvernement", "Uber Files : Emmanuel Macron et le lobbying d'Uber", "2022", [r"uber.?files|macron.{0,100}\buber\b"]),
 ("Emmanuel Macron et le gouvernement", "Méga-bassines de Sainte-Soline", "2023", [r"sainte.?soline|mega.?bassines?"]),
 ("Emmanuel Macron et le gouvernement", "Vente d'Alstom à General Electric", "2014", [r"alstom"]),
 ("Emmanuel Macron et le gouvernement", "Masques déclarés « inutiles » par le gouvernement", "2020", [r"masques?[^.]{0,60}(inutile|ne servent)"]),
 ("Emmanuel Macron et le gouvernement", "Affaire McKinsey", "2022", [r"mckinsey"]),
 ("Emmanuel Macron et le gouvernement", "Fonds Marianne (dont Conspiracy Watch a bénéficié)", "2023", [r"fonds marianne"]),
 ("Emmanuel Macron et le gouvernement", "Pour comparaison : affaire Benalla", "2018", [r"benalla"]),
 ("Israël et Palestine", "Journalistes tués à Gaza", "2023-2026", [r"gaza.{0,300}journalistes?.{0,80}(tue|mort|assassin|cible)|journalistes?.{0,80}(tue|mort|assassin|cible).{0,300}gaza"]),
 ("Israël et Palestine", "Mort de Hind Rajab, 6 ans, à Gaza", "2024", [r"hind rajab"]),
 ("Israël et Palestine", "Campagne d'influence israélienne « STOIC »", "2024", [r"\bstoic\b|campagne d.influence israelienne"]),
 ("Israël et Palestine", "Logiciel espion israélien Pegasus (NSO)", "2021", [r"pegasus|\bnso group"]),
 ("Israël et Palestine", "Famine à Gaza", "2024-2025", [r"famine.{0,150}gaza|gaza.{0,150}famine"]),
 ("Israël et Palestine", "« Quarante bébés décapités » le 7-Octobre, information jamais confirmée", "2023", [r"bebes? decapite"]),
 ("Israël et Palestine", "Pour comparaison : accusation de génocide à Gaza", "2023-2026", [r"genocide.{0,150}gaza|gaza.{0,150}genocide"]),
 ("Ailleurs", "Couveuses du Koweït, fausse information de guerre", "1990", [r"couveuse|nayirah"]),
 ("Ailleurs", "Cambridge Analytica", "2018", [r"cambridge.?analytica"]),
 ("Ailleurs", "Lafarge et les groupes armés en Syrie", "2021", [r"lafarge"]),
 ("Ailleurs", "Pfizergate, SMS d'Ursula von der Leyen", "2021", [r"pfizergate", r"von der leyen[^.]{0,80}(sms|textos)"]),
 ("Ailleurs", "Qatargate au Parlement européen", "2022", [r"qatargate"]),
 ("Ailleurs", "Armes de destruction massive en Irak", "2003", [r"armes? de destruction massive"]),
 ("Ailleurs", "Pour comparaison : affaire Epstein", "2019", [r"epstein"]),
]
sujets = []
for grp, lib, an, pats in SUJETS:
    m = [(ti, tx) for ti, tx in _docs if any(re.search(p_, tx) or re.search(p_, ti) for p_ in pats)]
    sujets.append({"groupe": grp, "sujet": lib, "annee": an, "textes": len(m), "titres": sum(1 for ti, _ in m if any(re.search(p_, ti) for p_ in pats))})
total_liens = sum(sources.values())
out = {
    "total_liens": total_liens, "total_domaines": len(sources),
    "sources": [{"domaine": d, "liens": n, "textes": len(sources_txt[d]),
                 "maison": d in ("franc-tireur.fr", "x.com (comptes de CW et de ses membres)", "jean-jaures.org")} for d, n in sources.most_common(30)],
    "personnalites": top_cites("Fiche personnalité"), "medias": top_cites("Fiche média"),
    "citations_fiches": {notices[slug]["id"]: len(v) for slug, v in cites.items()},
    "bords": bords, "bord_colonnes": list(rows[0].keys()) if bords else [],
    "annees": [{"annee": y, **v} for y, v in sorted(annees.items())],
    "sujets": sujets,
    "presse_2021": [{"domaine": d, "liens": n, "textes": len(presse21_txt[d])} for d, n in presse21.most_common(8)],
}
json.dump(out, open(os.path.join(ICI, "donnees-stats.json"), "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(total_liens, "liens,", len(sources), "domaines ;", len(bords), "groupes ;", len(out["annees"]), "années")
print([ (s["domaine"], s["liens"]) for s in out["sources"][:12]])
print([(p["titre"], p["n"]) for p in out["personnalites"][:6]], [(p["titre"], p["n"]) for p in out["medias"][:6]])
print(bords)
