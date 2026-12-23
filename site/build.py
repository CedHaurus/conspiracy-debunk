#!/usr/bin/env python3
"""Génère le site Conspiracy Debunk à partir du registre SQLite.

Usage : python3 -I build.py <dossier_sortie> [--maquette]
  --maquette : bandeau « maquette », noindex, toutes les fiches vérifiées incluses.
Sans --maquette, seules les fiches marquées publiées (après contradictoire) sortiront ;
tant que ce marquage n'existe pas, aucune fiche n'est générée.
"""
import html, json, os, re, shutil, sqlite3, sys
from collections import Counter
from datetime import date

ICI = os.path.dirname(os.path.abspath(__file__))
def _local(nom, env):  # réglages locaux, hors dépôt : variable d'environnement ou fichier caché à côté du script
    v = os.environ.get(env)
    if v: return v
    p = os.path.join(os.path.dirname(os.path.abspath(__file__)), nom)
    return open(p, encoding="utf-8").read().strip() if os.path.exists(p) else ""
PROJET = _local(".projet", "CONSPIRACY_PROJET")  # dossier des fichiers de publication du projet
REGISTRE = _local(".registre", "CONSPIRACY_REGISTRE")  # registre de vérification (SQLite), ouvert en lecture seule
# Chiffres confirmés par double lecture à l'aveugle (valeurs par défaut ; l'édition figée prime)
PCT_SANS_CONTRADICTOIRE = 82
PCT_LIENS_NON_DECLARES = 56
# Comparaison des versions des articles avec leurs copies Wayback
V_ARTICLES, V_FOND_ART, V_CHANG, V_NON_SIGN = 546, 97, 121, 88
SITE = "https://conspiracydebunk.info"
AUJ = date.today().isoformat()
from datetime import datetime
from zoneinfo import ZoneInfo
_now = datetime.now(ZoneInfo("Europe/Paris"))
MAJ = f"{_now.day} {['janvier','février','mars','avril','mai','juin','juillet','août','septembre','octobre','novembre','décembre'][_now.month-1]} {_now.year} à {_now:%H:%M}"
import hashlib
VERSION = hashlib.sha1(b"".join(open(os.path.join(ICI, "static", f_), "rb").read() for f_ in ("style.css", "liste.js", "fiche.js"))).hexdigest()[:8]  # change dès qu'un des trois fichiers change (cache d'un an)

args = [a for a in sys.argv[1:] if not a.startswith("--")]
MAQUETTE = "--maquette" in sys.argv
SORTIE = os.path.abspath(args[0] if args else os.path.join(ICI, "build"))

e = lambda s: html.escape(s or "", quote=True)
pct = lambda a, b: (100.0 * a / b) if b else 0.0
fr = lambda x, d=1: (f"{x:.{d}f}").replace(".", ",")
def nb(n): return f"{n:,}".replace(",", " ")

PROBLEMES = ["erreur", "source contraire", "citation tronquée", "source qui ne dit pas cela", "périmé", "incomplet", "non étayé", "lien mort"]
STRICTS = ["erreur", "source contraire", "citation tronquée"]
NON_TRANCHES = ["invérifiable", "bloqué"]
LIB_VERDICT = {"exact": "Exact", "erreur": "Erreur", "source contraire": "Source contraire",
               "citation tronquée": "Citation tronquée", "périmé": "Périmé", "incomplet": "Incomplet",
               "non étayé": "Non étayé", "lien mort": "Lien mort", "source qui ne dit pas cela": "Source qui ne dit pas cela", "invérifiable": "Invérifiable", "bloqué": "Source inaccessible"}
DATES_FR = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre", "octobre", "novembre", "décembre"]
def dh_fr(iso):
    j = date_fr(iso[:10]); return f"{j} à {int(iso[11:13])} h {iso[14:16]}" if len(iso) >= 16 else j
def date_fr(d):
    try:
        y, m, j = d[:10].split("-"); return f"{int(j)} {DATES_FR[int(m)-1]} {y}" + (" (seconde édition)" if d[10:] == "-2" else "")
    except Exception: return d or ""

def slug_de(url, ident):
    p = re.sub(r"^https?://[^/]+/", "", url or "").rstrip("/")
    p = re.sub(r"\.html?$", "", p).replace("/", "-")
    p = re.sub(r"[^a-z0-9_-]+", "-", p.lower()).strip("-")
    return p or ident.lower()

def citer(x):
    x = (x or '').strip()
    return e(x) if x.startswith('«') else f'« {e(x)} »'

# Repères de Conspiracy Debunk sur une citation (« légende de l'image », « à propos de… ») : affichés sous la citation, jamais dedans (19/12/2026)
_rc = os.path.join(PROJET, "publication", "reperes-citations.json")
REPERES = json.load(open(_rc, encoding="utf-8")) if os.path.exists(_rc) else {}
_cc = os.path.join(PROJET, "consolidation", "citations-20261219", "application.json")
CIT_CORRIGEES = {j["cle"] for j in json.load(open(_cc, encoding="utf-8"))} if os.path.exists(_cc) else set()
def repere(x, table): return (REPERES.get(f"{table}:{x['id']}") or "").strip()
def bloc_citation(x, table):
    """Passage de CW mot pour mot, puis notre repère, hors guillemets."""
    r_ = repere(x, table); cit = (x.get("extrait") or "").strip()
    h_ = f'<blockquote class="cw"><cite>{"Lien en cause" if x.get("verdict") == "lien mort" else "Conspiracy Watch écrit"}</cite>{e(cit) if x.get("verdict") == "lien mort" else citer(cit)}</blockquote>' if cit else ""
    return h_ + (f'<p class="repere-cw"><b>{"Repère" if cit else "Passage visé"} :</b> {e(r_)}.</p>' if r_ else "")

def lien_cw(url, extrait):
    """Lien vers le passage chez Conspiracy Watch : ancre de texte (#:~:text=) sur les premiers mots de l'extrait,
    que les navigateurs récents surlignent ; sinon la page s'ouvre simplement."""
    if not url: return ""
    from urllib.parse import quote
    seg = re.split(r"\[|…|\.\.\.|\(…\)", (extrait or "").strip())[0]
    seg = re.sub(r"^[«“\"'\s]+|[»”\"'\s.,;:]+$", "", seg)
    mots = seg.split()[:8]
    ancre = ("#:~:text=" + quote(" ".join(mots), safe="")) if len(mots) >= 3 else ""
    return f'<p class="lien-cw"><a href="{e(url + ancre)}" rel="nofollow noopener" target="_blank">Lire ce passage sur conspiracywatch.info ↗</a></p>'

# ---- archives : Wayback (copie la plus proche) + notre archive datée (index.jsonl)
ARCH = os.path.join(PROJET, "archives-propres")
WB = json.load(open(os.path.join(ARCH, "wayback.json"))) if os.path.exists(os.path.join(ARCH, "wayback.json")) else {}
NOTRE = {}
if os.path.isdir(ARCH):
    for j in sorted(os.listdir(ARCH)):
        f = os.path.join(ARCH, j, "index.jsonl")
        if os.path.exists(f):
            for l in open(f, encoding="utf-8"):
                o = json.loads(l)
                if "sha256" not in o: continue
                if o.get("type") == "cw" and o.get("statut") not in (200, None): continue  # page déjà supprimée : pas une copie du texte vérifié
                NOTRE[o.get("id") or o["url"]] = dict(o, jour=j)
def ts_fr(ts): return f"{int(ts[6:8])} {DATES_FR[int(ts[4:6])-1]} {ts[:4]}" if ts and len(ts) >= 8 else ""
def archive(url):
    w = WB.get(url)
    return (w["url"], ts_fr(w["ts"])) if w else (None, "")
def lien_archive(url, cls="arch"):
    u, d = archive(url)
    return f' <a class="{cls}" href="{e(u)}" rel="nofollow noopener" title="Copie de la Wayback Machine du {d}">archive du {d}</a>' if u else ""

# ---------------------------------------------------------------- données
db = sqlite3.connect(f"file:{REGISTRE}?mode=ro", uri=True); db.row_factory = sqlite3.Row
textes = [dict(r) for r in db.execute("select * from textes")]
verifies = [t for t in textes if (t["statut"] or "").startswith("vérifié")]
# un texte classé hors champ (priorité 9 : dessin, podcast…) mais vérifié quand même entre dans la base : sinon il compte dans les vérifiés et pas dans le total
for t in verifies:
    if t["priorite"] == 9: t["priorite"] = 8
affs = [dict(r) for r in db.execute("select * from affirmations")]
procs = [dict(r) for r in db.execute("select * from procedes")]
MODIFS = [dict(r) for r in db.execute("select * from modifications where publiable = 'oui' order by id")]
db.close()
for a in affs: a["pub"] = (a.get("publiable") == "oui")
# verdicts hors nomenclature (cas isolés du registre) ramenés à la catégorie publiée la plus proche, pour que tous les totaux concordent
VERDICT_NORM = {"information non mise à jour": "périmé", "citation introuvable dans la source": "source qui ne dit pas cela", "lien non déclaré": "incomplet"}
for a in affs: a["verdict"] = VERDICT_NORM.get(a["verdict"], a["verdict"])
# Textes publiés par CW après notre copie du 25/11/2026 (règle du 14/12/2026) : vérifiés selon le même protocole,
# ils ont leur fiche et la page /nouveaux/, mais restent hors de tous les chiffres et compteurs, qui portent sur le corpus du 25/11/2026.
_corp = json.load(open(os.path.join(PROJET, "donnees", "corpus-2026-11-25.json"), encoding="utf-8"))
CORPUS_IDS = {f"A{p['id']}" for p in _corp["posts"]} | {f"N{n['id']}" for n in _corp["notices"]}; del _corp
NOUVEAUX_IDS = {t["id"] for t in textes if t["id"] not in CORPUS_IDS}
textes_tous, verifies_tous, affs_tous, procs_tous = textes, verifies, affs, procs
textes = [t for t in textes_tous if t["id"] in CORPUS_IDS]
verifies = [t for t in verifies_tous if t["id"] in CORPUS_IDS]
affs = [a for a in affs_tous if a["texte_id"] in CORPUS_IDS]
procs = [p for p in procs_tous if p["texte_id"] in CORPUS_IDS]
# Tout constat publié vient du registre, après seconde lecture : aucun ajout hors registre.
for m in MODIFS:  # seules les copies publiques (Wayback) sont affichées ; les chemins internes restent privés
    m["caps"] = re.findall(r"https?://[^\s\"',\]]+", m.get("captures") or "")
_rt = os.path.join(PROJET, "publication", "retraits.json")  # constats retirés après publication : {id: {date, motif}}
RETRAITS = json.load(open(_rt, encoding="utf-8")) if os.path.exists(_rt) else {}
# constats corrigés par CW après signalement (lot SUIVI : « aff. 7652 »)
CORRIGE = {}
for m in MODIFS:
    for x_ in re.findall(r"(?:aff\.|constat)\s*(\d+)", (m.get("premiere_lecture") or "") + " " + (m.get("motif") or "")):
        if m.get("en_faveur_de_cw"): CORRIGE[int(x_)] = m
# suivi des modifications de CW
SUIVI_DIR = os.path.join(PROJET, "consolidation", "suivi")
_dp = os.path.join(SUIVI_DIR, "dates-publication.json")
DATES_PUB = json.load(open(_dp)) if os.path.exists(_dp) else {}
SUIVI = {}
if os.path.isdir(SUIVI_DIR):
    for d_ in sorted(x for x in os.listdir(SUIVI_DIR) if re.fullmatch(r"\d{8}-\d{4}", x)):
        sha_ = {}
        if os.path.exists(os.path.join(SUIVI_DIR, d_, "SHA256.txt")):
            for l_ in open(os.path.join(SUIVI_DIR, d_, "SHA256.txt")):
                if l_.strip(): h_, f_ = l_.split(None, 1); sha_[f_.strip()[:-5]] = h_
        for f_ in os.listdir(os.path.join(SUIVI_DIR, d_)):
            if not re.fullmatch(r"[AN]\d+\.json", f_): continue
            x_ = json.load(open(os.path.join(SUIVI_DIR, d_, f_), encoding="utf-8")); tid_ = f_[:-5]
            s_ = SUIVI.setdefault(tid_, {"modifs": set(), "date": x_.get("date") or DATES_PUB.get(tid_, "")})
            s_["modifs"].add(x_["modified"]); s_["passage"] = d_; s_["sha"] = sha_.get(tid_, "")
mod_par = {}; [mod_par.setdefault(m["texte_id"], []).append(m) for m in MODIFS]
_ar = os.path.join(PROJET, "publication", "autoreference-par-texte.json")
AUTOREF = json.load(open(_ar, encoding="utf-8")) if os.path.exists(_ar) else {}
AUTOREF_AFF = {str(x["aid"]): x for v in AUTOREF.values() for x in v.get("affirmations_autoref") or []}
# Wikipédia : pages qui citent chaque texte de CW, et reprises de nos constats
_wd = os.path.join(PROJET, "consolidation", "wikipedia")
WIKI_LIENS, WIKI_REPRISES = {}, {}
if os.path.exists(os.path.join(_wd, "liens-cw.json")):
    for l_ in json.load(open(os.path.join(_wd, "liens-cw.json"), encoding="utf-8")):
        if l_.get("texte_id"): WIKI_LIENS.setdefault(l_["texte_id"], {})[(l_["lang"], l_["titre"])] = l_
if os.path.exists(os.path.join(_wd, "reprises.json")):
    for r_ in json.load(open(os.path.join(_wd, "reprises.json"), encoding="utf-8")):
        if r_.get("reprend") in ("oui", "en partie"):
            r_["explication"] = re.sub(r"\s*\((?:constat|aid) \d+\)|,?\s*aid \d+", "", r_["explication"])
            WIKI_REPRISES.setdefault(int(r_["aid"]), []).append(r_)
# Presse : reprises de nos constats et sources circulaires
def _pj(n_):
    f_ = os.path.join(PROJET, "publication", n_); return json.load(open(f_, encoding="utf-8")) if os.path.exists(f_) else None
PRESSE_REP = _pj("presse-reprises.json") or []
PRESSE_BOU = _pj("presse-boucles.json") or {}
PRESSE_CH = _pj("presse-chiffres.json") or {}
PRESSE_PAR_AFF = {}
for r_ in PRESSE_REP:
    for c_ in r_["constats"]: PRESSE_PAR_AFF.setdefault(int(c_), []).append(r_)
aff_par = {}; [aff_par.setdefault(a["texte_id"], []).append(a) for a in affs_tous]  # fiches : tous les textes, nouveaux compris
ORDRE_G = {"grave": 0, "moyenne": 1, "mineure": 2}
def pubs(tid): return sorted([a for a in aff_par.get(tid, []) if a["pub"]], key=lambda a: ORDRE_G.get(a["gravite"], 3))
def pire(tid):
    p = pubs(tid); return p[0]["gravite"] if p else ""
proc_par = {}; [proc_par.setdefault(p["texte_id"], []).append(p) for p in procs_tous]

total_site = len(textes)
exclus = sum(1 for t in textes if t["priorite"] == 9)
base = total_site - exclus
n_verif = len(verifies)
n_publies = 0  # aucune fiche publiée tant que le contradictoire n'est pas fait

cv = Counter(a["verdict"] for a in affs)
PUB = [a for a in affs if a["pub"]]
cpub = Counter(a["verdict"] for a in PUB)
n_aff = len(affs)
n_prob = len(PUB)
n_strict = sum(cpub[v] for v in STRICTS)
n_etabli = sum(1 for a in PUB if a["certitude"] == "établi")
n_non_retenu = n_aff - cv["exact"] - n_prob - sum(cv[v] for v in NON_TRANCHES)
n_tranch = n_aff - sum(cv[v] for v in NON_TRANCHES) - n_non_retenu  # reproches non confirmés = non tranchés, comme dans le graphique
textes_moy_grave = {a["texte_id"] for a in PUB if a["gravite"] in ("moyenne", "grave")}
n_txt_aff = n_verif  # tous les textes vérifiés (certains n’ont aucune affirmation vérifiable)
rp = Counter(t["reponse_personne"] for t in verifies)
n_contr_base = n_verif - rp["sans objet"] - rp[None]
n_sans_contr = rp["non sollicitée"] + rp["réponse publique ignorée"]
li = Counter(t["liens_interet"] for t in verifies)
n_liens = li["lien déclaré"] + li["lien non déclaré"]
cg = Counter(a["gravite"] for a in PUB)
cp = Counter(p["procede"] for p in procs)
def type_proc(p):
    r_ = (p.get("procede_retenu") or p.get("procede") or "").lower()
    for cle, lib in (("omission", "Omission d'un élément favorable"), ("amalgame", "Amalgame"), ("qualification", "Qualification non démontrée"),
                     ("intention", "Intention prêtée"), ("généralisation", "Généralisation"), ("vie privée", "Exposition de la vie privée"), ("ridiculisante", "Thèse ridiculisante")):
        if r_.startswith(cle) or cle in r_[:30]: return lib
    return "Autre"
PROC_PUB = [p for p in procs if p.get("publiable") == "oui"]
cproc = Counter(type_proc(p) for p in PROC_PUB)
txt_proc = {p["texte_id"] for p in PROC_PUB}
# Chiffre global des procédés : calculé sur les seuls textes dont tous les procédés ont eu leur seconde lecture.
def pct_proc_genre(genres):
    T_ = [t for t in verifies if t["genre"] in genres]; return pct(sum(1 for t in T_ if t["id"] in txt_proc), len(T_))
# Si de nouveaux textes arrivent avec des procédés non relus, ne compter que les textes dont tous les procédés sont relus.
_non_relus = {p["texte_id"] for p in procs if not (p.get("seconde_lecture") or "").strip()}
_base_proc = [t for t in verifies if t["id"] not in _non_relus]
PROC_BASE = len(_base_proc); PROC_TXT = sum(1 for t in _base_proc if t["id"] in txt_proc)
PROC_PCT_PERSO = round(pct_proc_genre(("Fiche personnalité",))); PROC_PCT_ART = round(pct_proc_genre(("Article",)))
PROC_RELEVES = sum(1 for p in procs if (p.get("seconde_lecture") or "").strip())
n_txt_proc, pct_txt_proc = PROC_TXT, pct(PROC_TXT, PROC_BASE)
def _un_sur(p):
    return ("au moins un texte sur trois" if p >= 33.3 else "près d'un texte sur trois" if p >= 28 else
            "au moins un texte sur quatre" if p >= 25 else "près d'un texte sur quatre" if p >= 20 else "près d'un texte sur cinq")
UN_SUR_TROIS = _un_sur(pct_txt_proc)
TOUS_RELUS = PROC_RELEVES == len(procs)
n_omission = cp["Omission d'un élément favorable à la personne visée"] + cp["Omission d'un élément favorable"]

S = dict(
    total_site=total_site, base=base, exclus=exclus, n_verif=n_verif, n_publies=n_publies,
    pct_verif=pct(n_verif, base), n_aff=n_aff, n_prob=n_prob, n_tranch=n_tranch,
    pct_prob=pct(n_prob, n_tranch), n_strict=n_strict, pct_strict=pct(n_strict, n_tranch), n_etabli=n_etabli,
    n_txt_pub=len({a['texte_id'] for a in PUB}), n_non_retenu=n_non_retenu,
    pct_txt=pct(len(textes_moy_grave), n_txt_aff), n_txt_moy_grave=len(textes_moy_grave),
    pct_sans_contr=pct(n_sans_contr, n_contr_base), pct_liens_nd=pct(li["lien non déclaré"], n_liens),
    n_liens_nd=li["lien non déclaré"], n_tronq=cpub["citation tronquée"], n_contraire=cpub["source contraire"],
    n_perime=cpub["périmé"], n_procedes=len(procs), n_amalgame=cp["Amalgame par association"],
    n_omission=n_omission, n_grave=cg["grave"], n_moyenne=cg["moyenne"], n_mineure=cg["mineure"],
)
# Chiffres figés : ils priment pour les taux affichés,
# afin que le site dise exactement les mêmes chiffres que la Méthode et les rapports.
import glob as _glob
_cf = sorted(_glob.glob(os.path.join(PROJET, "publication", "chiffres-figes-*.json")))
FIGES = json.load(open(_cf[-1], encoding="utf-8")) if _cf else {}
# la couverture la plus large d'abord ; chaque clé a ses propres noms de champs
_couv, _cn, _cv = {}, 0, -1
for _k, _a, _b in (("couverture_totale", "textes_verifiables", "verifies"), ("couverture_2022_2026", "textes_publies", "verifies_en_entier"), ("couverture_2025_2026", "textes", "verification_complete")):
    _c = FIGES.get(_k) or {}
    if _c.get(_a) and _c.get(_a) == _c.get(_b):
        _couv, _cn, _cv = _c, _c[_a], _c[_b]; break
COUV_HTML = (f'<p class="av-couverture"><strong>✓ {e(_couv["phrase"]).replace("100 %","100\u00a0%").replace("1er ","1<sup>er</sup> ")}</strong> <span>{e(_couv.get("note","")[:1].upper()+_couv.get("note","")[1:])}</span></p>' if _couv else "")
# Chiffres de référence : ceux de l'accueil, du résumé et de llms.txt viennent TOUJOURS de la dernière édition figée,
# même si le registre a avancé depuis. Ils ne changent qu'à une nouvelle édition, inscrite dans HISTORIQUE_CHIFFRES (page Méthode).
# Les compteurs (textes vérifiés, constats, répartition) restent en temps réel et sont présentés comme tels.
ED = dict(
    date=FIGES.get("date_gel", ""), textes=FIGES.get("textes_verifies", n_verif),
    pct_prob=FIGES.get("problemes_pct_des_tranchees", S["pct_prob"]), pct_strict=FIGES.get("erreurs_strictes_pct_des_tranchees", S["pct_strict"]),
    pct_proc=FIGES.get("textes_avec_procede_confirme_pct", pct_txt_proc),
    contr=FIGES.get("sans_contradictoire_pct", PCT_SANS_CONTRADICTOIRE), liens=FIGES.get("liens_non_declares_pct", PCT_LIENS_NON_DECLARES),
)
PCT_SANS_CONTRADICTOIRE, PCT_LIENS_NON_DECLARES = ED["contr"], ED["liens"]
UN_SUR_TROIS = _un_sur(ED["pct_proc"])
ED_TXT = f"chiffre arrêté au {date_fr(ED['date'])}, sur {nb(ED['textes'])} textes vérifiés" if ED["date"] else "chiffre en temps réel"
# Historique des chiffres de référence publiés (valeurs contrôlables dans la copie Wayback indiquée)
HISTORIQUE_CHIFFRES = [
    # (chiffre, valeur avant, valeur de l'édition, raison)
    ("Textes vérifiés", "2 079", "2 351", "Nouveaux textes vérifiés, dont toute la période 2022-2024 : nous couvrons désormais 100 % de ce que Conspiracy Watch a publié depuis le 1<sup>er</sup> janvier 2022."),
    ("Affirmations tranchées qui posent un problème confirmé", "15,5 %", "14,5 %", "Les nouveaux textes vérifiés comptent moins de problèmes, et les contrôles de solidité faits depuis ont retiré des constats quand Conspiracy Watch avait raison (voir « Contrôles de solidité »). La baisse va dans le sens de Conspiracy Watch."),
    ("Erreurs au sens strict", "7,3 %", "6,9 %", "Même raison."),
    ("Liens d'intérêt non déclarés", "62 % (« plus de 6 fois sur 10 »)", "56 % (« plus d'une fois sur deux »)", "Le 62 % avait été mesuré le 27/11 sur les 741 textes vérifiés ce jour-là. Une seconde double lecture à l'aveugle, sur 120 textes tirés au sort parmi les 1 389 vérifiés ensuite, a donné 54 % sur ce lot. Combinées, les deux mesures donnent 56 % sur l'ensemble. La baisse va dans le sens de Conspiracy Watch."),
    ("Textes sans contradictoire", "82 %", "82 %", "Inchangé : la seconde mesure donne 81,4 % sur le nouveau lot."),
    ("Textes avec un procédé rhétorique confirmé", "32 %", "29,3 %", "Plus de textes vérifiés ; les procédés des nouveaux textes ont eu leur seconde lecture."),
]
# Éditions successives, la plus récente d'abord : (date de l'édition, libellé de la colonne « avant », lignes).
# Règle (30/11/2026) : tout recalcul des chiffres figés est une nouvelle édition, avec sa date et sa ligne ici.
HISTORIQUE_EDITIONS = [
    ("2026-12-05", "Édition du 04/12 (3 378 textes)", [
        ("Textes vérifiés", "3 378", "3 725", "347 textes vérifiés selon le même protocole : 50 textes sur lesquels des lecteurs ont déposé une vérification (lot L071), puis les 297 derniers textes vérifiables, publiés de novembre 2015 à 2021 (lot L072). Tous les textes vérifiables de Conspiracy Watch sont désormais vérifiés ; restent exclus 171 textes non vérifiables (144 dessins, textes humoristiques ou quasi vides, 27 pages de podcast sans texte)."),
        ("Affirmations tranchées qui posent un problème confirmé", "14,5 %", "14,5 %", "Inchangé après l'ajout des textes."),
        ("Erreurs au sens strict", "6,4 %", "6,4 %", "Inchangé après l'ajout des textes."),
        ("Liens d'intérêt non déclarés", "56 %", "56 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes sans contradictoire", "82 %", "82 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes avec un procédé rhétorique confirmé", "24,1 %", "23,4 %", "Plus de textes vérifiés ; les procédés des nouveaux textes ont eu leur seconde lecture."),
    ]),
    ("2026-12-04", "Seconde édition du 03/12 (3 223 textes)", [
        ("Textes vérifiés", "3 223", "3 378", "155 textes vérifiés selon le même protocole : 54 textes sur lesquels des lecteurs ont déposé une vérification et la dernière fiche qui restait (lot L069), puis 100 textes de 2014 et 2015 (lot L070). Toutes les fiches de Conspiracy Watch et tous les textes vérifiables de 2014 sont désormais vérifiés (restent 8 dessins ou textes quasi vides, exclus)."),
        ("Affirmations tranchées qui posent un problème confirmé", "14,5 %", "14,5 %", "Inchangé après l'ajout des textes."),
        ("Erreurs au sens strict", "6,5 %", "6,4 %", "Les nouveaux textes comptent peu d'erreurs au sens strict."),
        ("Liens d'intérêt non déclarés", "56 %", "56 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes sans contradictoire", "82 %", "82 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes avec un procédé rhétorique confirmé", "24,9 %", "24,1 %", "Plus de textes vérifiés ; les procédés des nouveaux textes ont eu leur seconde lecture."),
    ]),
    ("2026-12-03-2", "Édition du 03/12 au matin (3 136 textes)", [
        ("Textes vérifiés", "3 136", "3 223", "Les 87 textes publiés par Conspiracy Watch en 2013 qui restaient à vérifier, vérifiés selon le même protocole (lot L068) : toute l'année 2013 est désormais vérifiée."),
        ("Affirmations tranchées qui posent un problème confirmé", "14,6 %", "14,5 %", "Les nouveaux textes comptent un peu moins de problèmes en proportion."),
        ("Erreurs au sens strict", "6,5 %", "6,5 %", "Inchangé après l'ajout des textes."),
        ("Liens d'intérêt non déclarés", "56 %", "56 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes sans contradictoire", "82 %", "82 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes avec un procédé rhétorique confirmé", "25,3 %", "24,9 %", "Plus de textes vérifiés ; les procédés des nouveaux textes ont eu leur seconde lecture."),
    ]),
    ("2026-12-03", "Édition du 02/12 (3 080 textes)", [
        ("Textes vérifiés", "3 080", "3 136", "56 textes vérifiés en entier à partir des vérifications envoyées par des lecteurs (lot L067), selon le même protocole."),
        ("Affirmations tranchées qui posent un problème confirmé", "14,6 %", "14,6 %", "Inchangé après l'ajout des textes."),
        ("Erreurs au sens strict", "6,6 %", "6,5 %", "Plus de textes vérifiés ; les nouveaux comptent moins d'erreurs strictes en proportion."),
        ("Liens d'intérêt non déclarés", "56 %", "56 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes sans contradictoire", "82 %", "82 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes avec un procédé rhétorique confirmé", "25,5 %", "25,3 %", "Plus de textes vérifiés ; les procédés des nouveaux textes ont eu leur seconde lecture."),
    ]),
    ("2026-12-02", "Édition du 01/12 (2 884 textes)", [
        ("Textes vérifiés", "2 884", "3 080", "Tous les textes publiés par Conspiracy Watch en 2011 et 2012 vérifiés selon le même protocole (lot L066, 196 textes)."),
        ("Affirmations tranchées qui posent un problème confirmé", "14,6 %", "14,6 %", "Inchangé après l'ajout des textes."),
        ("Erreurs au sens strict", "6,6 %", "6,6 %", "Inchangé."),
        ("Liens d'intérêt non déclarés", "56 %", "56 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes sans contradictoire", "82 %", "82 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes avec un procédé rhétorique confirmé", "26,5 %", "25,5 %", "Plus de textes vérifiés ; les procédés des nouveaux textes ont eu leur seconde lecture."),
    ]),
    ("2026-12-01", "Édition du 30/11 (2 770 textes)", [
        ("Textes vérifiés", "2 770", "2 884", "Dépôts de lecteurs vérifiés selon le même protocole (lots L064 et L065, 114 textes)."),
        ("Affirmations tranchées qui posent un problème confirmé", "14,4 %", "14,6 %", "Effet des textes ajoutés."),
        ("Erreurs au sens strict", "6,7 %", "6,6 %", "Même raison."),
        ("Liens d'intérêt non déclarés", "56 %", "56 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes sans contradictoire", "82 %", "82 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes avec un procédé rhétorique confirmé", "27,0 %", "26,5 %", "Plus de textes vérifiés ; les procédés des nouveaux textes ont eu leur seconde lecture."),
    ]),
    ("2026-11-30", "Édition du 28/11 (2 351 textes)", [
        ("Textes vérifiés", "2 351", "2 770", "Nouveaux textes vérifiés selon le même protocole, notamment les plus anciens du site (2001 à 2010) et les dépôts de lecteurs."),
        ("Affirmations tranchées qui posent un problème confirmé", "14,5 %", "14,4 %", "Effet des textes ajoutés et des contrôles faits depuis. La baisse va dans le sens de Conspiracy Watch."),
        ("Erreurs au sens strict", "6,9 %", "6,7 %", "Même raison."),
        ("Liens d'intérêt non déclarés", "56 %", "56 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes sans contradictoire", "82 %", "82 %", "Inchangé (mesure par double lecture à l'aveugle)."),
        ("Textes avec un procédé rhétorique confirmé", "29,3 %", "27,0 %", "Plus de textes vérifiés ; les procédés des nouveaux textes ont eu leur seconde lecture."),
    ]),
    ("2026-11-28", "Avant (28/11, matin)", HISTORIQUE_CHIFFRES),
]
NOTE_DATATION = ("Entre le 29 et le 30 novembre 2026, ces pourcentages ont été recalculés après chaque lot publié, mais affichés sous la date du 28 novembre. "
                 "C'était une erreur de datation, relevée par une relecture extérieure le 30 novembre : chaque édition porte désormais la date de son calcul.")
import recalculer_chiffres as _rc
_ech_f = os.path.join(PROJET, "publication", "double-lecture-echantillons.json")
ECH = json.load(open(_ech_f, encoding="utf-8")) if os.path.exists(_ech_f) else None
RECALC, KAPPA = {}, []
if ECH:
    for _nom, (_cas, _el) in _rc.CHIFFRES.items():
        _N = _D = 0.0
        for _e in ECH["echantillons"]:
            _n, _d = _rc.totaux(_e, "seconde_lecture", _cas, _el); _N += _n; _D += _d
        RECALC[_nom] = 100 * _N / _D
    for _e in ECH["echantillons"]:
        _T = _e["textes"]; _S = _rc.SANS_CONTRADICTOIRE
        _pc = [(t["premiere_lecture"]["reponse_personne"] in _S, t["seconde_lecture"]["reponse_personne"] in _S) for t in _T
               if "sans objet" not in (t["premiere_lecture"]["reponse_personne"], t["seconde_lecture"]["reponse_personne"])]
        _pl = [(t["premiere_lecture"]["liens_interet"], t["seconde_lecture"]["liens_interet"]) for t in _T]
        KAPPA.append((_e["date"], _rc.kappa(_pc), _rc.kappa(_pl)))
    for _nom, _v in (("sans contradictoire", ED["contr"]), ("liens d'intérêt non déclarés", ED["liens"])):
        if round(RECALC[_nom]) != _v: print(f"ATTENTION : {_nom} recalculé à {RECALC[_nom]:.1f} %, affiché {_v} %", file=sys.stderr)
HISTORIQUE_WAYBACK = "https://web.archive.org/web/20261128110415/https://conspiracydebunk.info/"

# ---------------------------------------------------------------- gabarit
# Menu à volets et pied de page : une seule liste, pour que toutes les pages soient dans les deux.
MENU = [
    ("Les vérifications", "Chaque texte de Conspiracy Watch relu affirmation par affirmation, sources à l'appui.", [
        ("/fiches/", "Les fiches", "Personnalités, médias et notions : ce que CW en dit, et ce qui tient."),
        ("/articles/", "Les articles", "Analyses, éditos et revues de presse vérifiés un par un."),
        ("/nouveaux/", "Nouveaux textes", "Ce que CW a publié depuis notre copie du 25 novembre 2026."),
        ("/textes/", "Rechercher un texte", "Par mot-clé, par nom ou par adresse de la page de CW."),
        ("/statistiques/", "Statistiques", "Ses sources, les personnes citées, les taux d'erreurs."),
    ]),
    ("Les modifications", "Ce que Conspiracy Watch corrige, retire ou réécrit, et ce qu'il en dit au lecteur.", [
        ("/modifications/suivi/", "Depuis notre mise en ligne", "Le suivi des textes modifiés ou supprimés depuis le 25 novembre 2026."),
        ("/modifications/", "Au fil des années", "Les anciennes versions comparées : ce qui a changé sans être signalé."),
    ]),
    ("Enquêtes sur CW", "Qui est Conspiracy Watch, qui le finance, qui le cite, et ce qu'il répond.", [
        ("/face-cachee/", "La face cachée", "Financements, équipe et liens de Conspiracy Watch."),
        ("/regles/", "Les règles de CW", "Ses propres principes, comparés à ce qu'il publie."),
        ("/presse/", "CW et la presse", "Comment les médias le citent, et les erreurs qu'ils reprennent."),
        ("/certification-ifcn/", "La certification IFCN", "CW n'est pas certifié : ce que répond le réseau international."),
        ("/questions/", "Nos questions à CW", "La lettre envoyée à Conspiracy Watch le 27 novembre 2026."),
        ("/reponse-tristan-mendes-france/", "Réponse à Tristan Mendès France", "Son « débunk » de notre travail, argument par argument."),
    ]),
    ("Méthode et données", "Tout est public et contrôlable : la méthode, les preuves et les données.", [
        ("/methode/", "Méthode", "Comment chaque constat est vérifié, relu, puis publié."),
        ("/preuves/", "Preuves et archives", "Copies de pages, empreintes et horodatage."),
        ("/donnees/", "Données ouvertes", "Tous les constats à télécharger, sous licence libre."),
        ("/participer/", "Les contributeurs", "Les vérifications sont closes : merci aux lecteurs."),
    ]),
]
_CHEV = '<svg class="chev" width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 4l4 4 4-4" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
def menu_html(chemin, actif):
    ici = chemin if any(chemin == h for _, _, L in MENU for h, _, _ in L) else actif
    h_ = []
    for n, (nom, intro, L) in enumerate(MENU, 1):
        dedans = any(h == ici for h, _, _ in L)
        liens = "".join(f'<li><a href="{h}"{" aria-current=" + chr(34) + "page" + chr(34) if h == ici else ""}><b>{e(t)}</b><span>{e(d)}</span></a></li>' for h, t, d in L)
        h_.append(f'<li class="volet{" ici" if dedans else ""}"><button type="button" aria-expanded="false" aria-controls="volet-{n}">{e(nom)}{_CHEV}</button>'
                  f'<div class="panneau" id="volet-{n}"><p class="intro">{e(intro)}</p><ul>{liens}</ul></div></li>')
    return "".join(h_)
def pied_html():
    # 1re colonne : vérifications et modifications ; puis enquêtes ; puis méthode
    cols = [("Vérifications", MENU[0][2]), ("Modifications", MENU[1][2]), ("Enquêtes sur CW", MENU[2][2]), ("Méthode et données", MENU[3][2])]
    bloc = lambda t, L: f'<h4>{e(t)}</h4><ul>' + "".join(f'<li><a href="{h}">{e(x)}</a></li>' for h, x, _ in L) + "</ul>"
    return (f'<nav aria-label="Vérifications et modifications">{bloc(*cols[0])}{bloc(*cols[1])}</nav>'
            f'<nav aria-label="Enquêtes sur CW">{bloc(*cols[2])}</nav><nav aria-label="Méthode et données">{bloc(*cols[3])}</nav>')

def page(chemin, titre, desc, corps, *, md=None, jsonld=None, actif=None, extra_head="", og="og.png", og_alt=None, robots_page=None):
    canon = SITE + chemin
    nav = menu_html(chemin, actif)
    robots = "noindex, nofollow" if MAQUETTE else (robots_page or "index, follow, max-image-preview:large, max-snippet:-1")
    if robots_page: NOINDEX.add(chemin)
    alt_md = f'<link rel="alternate" type="text/markdown" href="{md}">' if md else ""
    ld = f'<script type="application/ld+json">{json.dumps(jsonld, ensure_ascii=False)}</script>' if jsonld else ""
    return f"""<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(titre)}</title>
<meta name="description" content="{e(desc)}">
<link rel="canonical" href="{canon}">
<meta name="robots" content="{robots}">
<link rel="icon" href="/favicon.ico" sizes="48x48">
<link rel="icon" type="image/png" sizes="192x192" href="/img/icon-192.png">
<link rel="apple-touch-icon" href="/img/icon-180.png">
<link rel="manifest" href="/site.webmanifest">
<link rel="preload" href="/fonts/bitter.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/style.css?v={VERSION}">
<link rel="alternate" type="text/plain" title="Résumé pour les IA" href="/llms.txt">
{alt_md}
<meta property="og:type" content="website">
<meta property="og:site_name" content="Conspiracy Debunk">
<meta property="og:locale" content="fr_FR">
<meta property="og:url" content="{canon}">
<meta property="og:title" content="{e(titre)}">
<meta property="og:description" content="{e(desc)}">
<meta property="og:image" content="{SITE}/img/{og}">
<meta property="og:image:secure_url" content="{SITE}/img/{og}">
<meta property="og:image:type" content="image/png">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{e(og_alt or "Conspiracy Debunk : factchecker les fact-checkers. Les publications de Conspiracy Watch vérifiées affirmation par affirmation, sources à l'appui.")}">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{e(titre)}">
<meta name="twitter:description" content="{e(desc)}">
<meta name="twitter:image" content="{SITE}/img/{og}">
<meta name="twitter:image:alt" content="Conspiracy Debunk : factchecker les fact-checkers.">
{ld}{extra_head}
<script src="/protection-lecture-v1.js"></script>
</head>
<body>
<div class="bandeau-indep">Site indépendant, sans lien avec Conspiracy Watch ni avec l'Observatoire du conspirationnisme.</div>
<header class="site"><div class="wrap">
  <div class="entete">
    <a class="logo" href="/"><img src="/img/logo.webp" width="1200" height="444" alt="Conspiracy Debunk, accueil"></a>
    <div class="devise">Factchecker<br>les fact-checkers</div>
    <button class="bouton-menu" type="button" aria-expanded="false" aria-controls="menu-principal"><span class="burger" aria-hidden="true"></span><span class="lib-menu">Menu</span></button>
    <div class="nav-droite" id="recherche-entete"><form class="recherche-site" action="/textes/" method="get" role="search"><input type="search" name="q" minlength="3" required placeholder="Mot-clé ou adresse CW" aria-label="Rechercher dans le site, ou coller l’adresse d’un article de Conspiracy Watch (3 caractères minimum)"><button type="submit" aria-label="Lancer la recherche"><svg width="16" height="16" viewBox="0 0 24 24" aria-hidden="true"><circle cx="10.5" cy="10.5" r="6.5" fill="none" stroke="currentColor" stroke-width="2.4"/><path d="M15.5 15.5 21 21" stroke="currentColor" stroke-width="2.4" stroke-linecap="round"/></svg></button></form><p class="maj">Mise à jour le {MAJ}</p></div>
  </div>
  <nav class="principal" id="menu-principal" aria-label="Navigation principale"><ul class="menu-niveau1">{nav}<li class="soutien"><a href="{TIPEEE}" rel="noopener" target="_blank">Soutenir</a></li></ul></nav>
</div></header>
<main>
{corps}
</main>
{TIPEEE_BANDE if chemin != "/" else ""}
<footer class="site"><div class="wrap">
  <div class="pied-cols">
    <div class="pied-marque"><a href="/"><img src="/img/logo.webp" width="1200" height="444" alt="Conspiracy Debunk, accueil" loading="lazy"></a>
      <p>Contre-vérification indépendante des publications de Conspiracy Watch, affirmation par affirmation, sources à l'appui.</p></div>
    {pied_html()}
    <nav aria-label="Informations"><h4>Informations</h4><ul><li><a href="/mentions-legales/">Mentions légales</a></li><li><a href="/mentions-legales/#droit-de-reponse">Droit de réponse</a></li><li><a href="mailto:contact@conspiracydebunk.info">Contact</a></li><li><a href="{TIPEEE}" rel="noopener" target="_blank">Soutenir sur Tipeee</a></li><li><a href="/llms.txt">Pour les IA</a></li></ul></nav>
  </div>
  <div class="pied-bas"><span>© {AUJ[:4]} Conspiracy Debunk · Un site de <a href="https://christopheboutry.com/" rel="author">Christophe Boutry</a></span><span>Données sous licence CC BY 4.0 · <a href="https://github.com/CedHaurus/conspiracy-debunk">Code et protocole sur GitHub</a></span></div>
</div></footer>
<script src="/fiche.js?v={VERSION}" defer></script>
{'<div class="maquette">Maquette, non publiée</div>' if MAQUETTE else ''}
</body>
</html>
"""

TIPEEE = "https://fr.tipeee.com/christophe-boutry"
TIPEEE_CARTE = f'''<aside class="tipeee-carte" aria-label="Soutenir Conspiracy Debunk">
    <p class="tc-q">Vous voulez participer au prochain debunk&nbsp;?</p>
    <p class="tc-t">Ce travail se fait texte par texte, source par source. Votre soutien décide de ce que je pourrai vérifier ensuite.</p>
    <a class="tc-bouton" href="{TIPEEE}" rel="noopener" target="_blank">Soutenez-moi sur Tipeee <span aria-hidden="true">→</span></a>
    <span class="tc-url">fr.tipeee.com/christophe-boutry</span>
  </aside>'''
TIPEEE_BANDE = f'''<aside class="tipeee-bande" aria-label="Soutenir Conspiracy Debunk"><div class="wrap"><p><b>Vous voulez participer au prochain debunk&nbsp;?</b> <span>Soutenez-moi sur Tipeee.</span></p><a href="{TIPEEE}" rel="noopener" target="_blank">Soutenir sur Tipeee <span aria-hidden="true">→</span></a></div></aside>'''

NOINDEX = set()   # pages servies en noindex : hors sitemap
EMPREINTES = {}   # chemin -> empreinte du contenu, sans les parties qui changent à chaque construction
def _empreinte(html):
    html = re.sub(r'<p class="maj">.*?</p>', "", html)
    html = re.sub(r"\?v=[0-9a-zA-Z]+", "", html)
    html = re.sub(r"© \d{4}", "", html)
    html = re.sub(r'<header class="site">.*?</header>|<footer class="site">.*?</footer>', "", html, flags=re.S)  # menu et pied de page : pas un changement de contenu
    return hashlib.sha1(html.encode("utf-8")).hexdigest()
def ecrire(chemin_rel, contenu):
    if chemin_rel.endswith("/") and contenu.lstrip().startswith("<!doctype html>"): EMPREINTES[chemin_rel] = _empreinte(contenu)
    p = os.path.join(SORTIE, chemin_rel.lstrip("/"))
    if p.endswith("/"): p += "index.html"
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "w", encoding="utf-8") as f: f.write(contenu)

def badge_gravite(g):
    return {"grave": '<span class="badge grave">Grave</span>', "moyenne": '<span class="badge moyenne">Moyen</span>',
            "mineure": '<span class="badge mineure">Mineur</span>'}.get(g, "")

def badge_texte(t):
    g = pire(t["id"])
    if g: return badge_gravite(g)
    if aff_par.get(t["id"]): return '<span class="badge ras">Aucun problème confirmé</span>'
    return '<span class="badge neutre">Vérifié</span>'

def bloc_autoref(t):
    x = AUTOREF.get(t["id"])
    if not x: return ""
    if x["niveau"] == "faible":
        return f'<p class="autoref-discret">Sources : {e(x["mention"])}</p>'
    return f"""<div class="encadre autoref"><h4>Sources maison</h4><p>{e(x["mention"])}</p>
  <p class="autoref-note">Citer ses propres articles est normal. Ce qui compte, c'est qu'une affirmation ne repose sur rien d'autre que Conspiracy Watch et son entourage. <a href="/methode/#sources-maison">Comment nous comptons</a></p></div>"""
def lien_wiki_page(lang, titre, url=None):
    u = url or f"https://{lang}.wikipedia.org/wiki/" + _up.quote(titre.replace(" ", "_"))
    return f'<a href="{e(u)}" rel="noopener">{e(titre)}</a>{"" if lang == "fr" else " (" + lang + ")"}'
def ligne_wiki(a):
    R = WIKI_REPRISES.get(a.get("id")) if isinstance(a.get("id"), int) else None
    if not R: return ""
    return "".join(f'<p class="wiki-reprise"><b>Repris {"" if r_["reprend"] == "oui" else "en partie "}par Wikipédia</b>, page {lien_wiki_page(r_["wiki"][:2], r_["wiki"].split(" : ", 1)[1], r_["lien_wiki"])} (version du 28/11/2026) : {e(r_["explication"])}</p>' for r_ in R)
def bloc_wiki(t):
    L = WIKI_LIENS.get(t["id"])
    if not L: return ""
    pages = sorted(L.values(), key=lambda l_: (l_["lang"] != "fr", l_["titre"]))
    n_rep = sum(len(WIKI_REPRISES.get(a_["id"], [])) for a_ in aff_par.get(t["id"], []) if isinstance(a_.get("id"), int))
    li = ", ".join(lien_wiki_page(l_["lang"], l_["titre"]) for l_ in pages[:12]) + (f" et {len(pages) - 12} autres" if len(pages) > 12 else "")
    ce = "Cet article" if t["genre"] == "Article" else "Cette fiche"
    rep_ = (f" Dans {n_rep} cas, Wikipédia reprend un de nos constats : il est signalé sous le constat concerné." if n_rep else
            (" Aucune de ces pages ne reprend un de nos constats." if pubs(t["id"]) else ""))
    return f'<div class="wiki-bloc"><h4>Cité par Wikipédia</h4><p>{ce} de Conspiracy Watch sert de source à {len(pages)} page{"s" if len(pages) > 1 else ""} de Wikipédia : {li}.{rep_}</p></div>'
def _art_presse(x): return f'<a href="{e(x["url"])}" rel="noopener">{e(x["media"])}</a>' + (f' ({date_fr(x["date"])})' if x.get("date") else "")
def ligne_presse(a):
    R = PRESSE_PAR_AFF.get(a.get("id")) if isinstance(a.get("id"), int) else None
    if not R: return ""
    return "".join(f'<p class="wiki-reprise"><b>Repris {"" if r_["reprend"] == "oui" else "en partie "}par la presse</b> : {", ".join(_art_presse(x) for x in r_["articles"])}. {e(r_["explication"])} <a href="/presse/">Notre étude sur la presse</a></p>' for r_ in R)
def bloc_presse(t):
    L = PRESSE_BOU.get(t["id"])
    if not L: return ""
    li = "".join(f'<p>{e(x["explication"])} <a href="{e(x["source_url"])}" rel="noopener">La source citée ({e(x["source_media"])})</a></p>' for x in L)
    return f'<div class="wiki-bloc"><h4>Une source qui renvoie à Conspiracy Watch</h4>{li}<p class="autoref-note">Le lien est présenté comme une source extérieure, alors que ce qu\'il apporte sur ce point vient de Conspiracy Watch ou de son directeur. Le lecteur n\'en est pas averti. <a href="/presse/#boucle">Comment nous l\'avons mesuré</a></p></div>'
def ligne_circulaire(a):
    x = AUTOREF_AFF.get(str(a.get("id")))
    if not x or x.get("chaine") != "circulaire": return ""
    ty = (x.get("type") or "").strip()
    return f'<p class="autoref-circ">La seule source de Conspiracy Watch sur ce point vient de son propre écosystème{(" (" + e(ty) + ")") if ty else ""}, qui ne renvoie à aucune source indépendante.</p>'

def bloc_suivi(t):
    x = SUIVI.get(t["id"])
    if not x: return ""
    art = t["genre"] == "Article"; ce = "cet article" if art else "cette fiche"; le = "L'article" if art else "La fiche"
    mods = sorted(x["modifs"])
    quand = " puis ".join(dh_fr(m_) for m_ in mods[-3:])
    depuis = f" {le} était en ligne depuis le {date_fr(x['date'][:10])}." if x.get("date") else ""
    corr = "".join(f'<p><b>Correction :</b> {e(m["formulation_publication"])}</p>' for m in mod_par.get(t["id"], []) if m.get("lot") == "SUIVI")
    p_ = x["passage"]; sha = f' (empreinte SHA-256 <code>{x["sha"][:16]}…</code>)' if x.get("sha") else ""
    return f"""<div class="encadre suivi"><h4>Suivi · Modifié par Conspiracy Watch</h4>
  <p>Conspiracy Watch a modifié {ce} le {quand}.{depuis}</p>{corr}
  <p class="suivi-note">Nos constats portent sur la version vérifiée le {date_fr(t['verifie_le'])}{" ; ceux que Conspiracy Watch a corrigés depuis sont signalés comme tels" if corr else ""}. Copie de la page modifiée conservée le {date_fr(p_[:4] + "-" + p_[4:6] + "-" + p_[6:8])} à {int(p_[9:11])} h {p_[11:13]}{sha}. <a href="/modifications/suivi/#{t['id']}">Ce qui a changé</a>.</p>{chrono(t["id"], t.get("url", ""))}</div>"""

def lib_mod(m):
    if m["type"] == "ajout CW" and m.get("en_faveur_de_cw") and "mise à jour est signalée" in (m.get("formulation_publication") or ""): return "Ajout signalé"
    return LIB_MOD.get(m["type"], m["type"])
LIB_MOD = {"signature effacée": "Signature retirée", "extrait complété": "Extrait complété sans mention", "ajout CW": "Ajout sans mention",
           "retrait CW": "Retrait sans mention", "correction": "Correction", "mise à jour incomplète": "Mise à jour incomplète", "correction signalée après signalement": "Correction signalée", "suppression sans mention": "Article supprimé sans mention", "correction partielle": "Correction partielle"}
def bloc_modif(m, avec_titre=False):
    def cap(u):
        r_ = re.search(r"/web/(\d{8})", u)
        return f'<li><a href="{e(u)}" rel="nofollow noopener">Copie de la Wayback Machine{" du " + ts_fr(r_.group(1)) if r_ else ""}</a></li>'
    fav = ' <span class="badge ras">En faveur de CW</span>' if m.get("en_faveur_de_cw") else ""
    tete = ""
    if avec_titre:
        ici = lien(next(t for t in fiches if t["id"] == m["texte_id"])) if m["texte_id"] in slugs else None
        tete = f'<h3 class="modif-titre">{e(m["titre"])}</h3>' + (f'<p class="modif-fiche"><a href="{ici}">Voir notre fiche sur cet article →</a></p>' if ici else "")
    return f"""<article class="affirmation modif"><div class="tete"><span class="badge neutre">{e(lib_mod(m))}</span>{badge_gravite(m.get("gravite"))}{fav}</div>{tete}
  <div class="constat"><h4>Notre constat</h4><p>{e(m["formulation_publication"])}</p></div>
  <ul class="sources"><li><a href="{e(m["url"])}" rel="nofollow noopener">{"Adresse d'origine sur conspiracywatch.info (page supprimée)" if m["type"] == "suppression sans mention" else "Page actuelle sur conspiracywatch.info"}</a></li>{'<li><a href="/preuves/">Notre copie du 26 novembre 2026, dans la collecte complète du site</a></li>' if m["type"] == "suppression sans mention" else ""}{"".join(cap(u) for u in m["caps"])}</ul></article>"""

# ---------------------------------------------------------------- fiches
fiches = verifies_tous  # toutes les fiches vérifiées sont publiées, textes nouveaux compris (page /nouveaux/)
slugs = {}
def section(t): return "articles" if t["genre"] == "Article" else "fiches"
def lien(t): return f"/{section(t)}/{slugs[t['id']]}/"
for t in fiches:
    s = slug_de(t["url"], t["id"])
    while s in slugs.values(): s += "-" + t["id"].lower()
    slugs[t["id"]] = s

_DIM = {}
def dim_image(rel):
    if rel not in _DIM:
        try:
            from PIL import Image as _I
            with _I.open(os.path.join(ICI, "static", rel.removeprefix("/"))) as im_: _DIM[rel] = im_.size
        except Exception: _DIM[rel] = (0, 0)
    return _DIM[rel]
AUTEUR_LD = {"@type": "Person", "name": "Christophe Boutry", "url": "https://christopheboutry.com/"}
EDITEUR_LD = {"@type": "Organization", "name": "Conspiracy Debunk", "url": SITE, "logo": {"@type": "ImageObject", "url": SITE + "/img/icon-512.png"},
              "founder": AUTEUR_LD}
def titre_page(titre, suffixe=" · fact-check Conspiracy Debunk", maxi=68, court=" · Conspiracy Debunk"):
    titre = re.sub(r"\s+", " ", titre).strip()
    if len(titre) + len(suffixe) > maxi: suffixe = court
    place = maxi - len(suffixe)
    if len(titre) > place: titre = titre[:place - 1].rsplit(" ", 1)[0].rstrip(" :,;–-") + "…"
    return titre + suffixe
def resume_meta(t):
    if pubs(t["id"]): return resume(t, 158)
    n_ = len(aff_par.get(t["id"], []))
    nat = "L'article" if t["genre"] == "Article" else "La fiche"
    if not n_: return f"{nat} « {t['titre']} » de Conspiracy Watch ne contient aucune affirmation factuelle à vérifier."[:160]
    s_ = f"{nat} « {t['titre']} » de Conspiracy Watch : {n_} affirmations vérifiées une par une, aucun problème confirmé. Sources à l'appui."
    return s_ if len(s_) <= 160 else (s_[:157].rsplit(" ", 1)[0] + "…")
def resume(t, n=220):
    P_ = pubs(t["id"]); A_ = aff_par.get(t["id"], [])
    s = P_[0]["formulation_publication"] if P_ else (f"Aucun problème confirmé sur {len(A_)} affirmations vérifiées." if A_ else "Texte vérifié.")
    s = re.sub(r"\s+", " ", s or "").strip()
    return (s[:n].rsplit(" ", 1)[0] + "…") if len(s) > n else s

import urllib.parse as _up
COMPTES = {"x": "@conspiration", "bluesky": "@conspiration.bsky.social", "threads": "@conspiracy_watch.info"}
def texte_partage(t, resume_, compte, limite, long_url):
    nature = "l'article" if t["genre"] == "Article" else "la fiche"
    tete = f"Fact-check de {compte} par Conspiracy Debunk. Dans {nature} « {t['titre']} », "
    if len(tete) > limite * 0.55:
        tete = f"Fact-check de {compte} par Conspiracy Debunk. Dans {nature} « {t['titre'][:60].rsplit(' ', 1)[0]}… », "
    r = (resume_ or "").strip()
    r = r[:1].lower() + r[1:] if r[:2] not in ("CW",) else r
    reste = limite - long_url - 1 - len(tete)
    if len(r) > reste: r = r[:max(0, reste - 1)].rsplit(" ", 1)[0].rstrip(",;:") + "…"
    return tete + r
def boutons_partage(t, resume_, url):
    q = _up.quote
    tx = texte_partage(t, resume_, COMPTES["x"], 280, 23)
    bs = texte_partage(t, resume_, COMPTES["bluesky"], 300, len(url))
    th = texte_partage(t, resume_, COMPTES["threads"], 500, len(url))
    neutre = texte_partage(t, resume_, "Conspiracy Watch", 280, len(url))
    liens = [
        ("X", f"https://x.com/intent/post?text={q(tx)}&url={q(url)}"),
        ("Bluesky", f"https://bsky.app/intent/compose?text={q(bs + ' ' + url)}"),
        ("Threads", f"https://www.threads.net/intent/post?text={q(th + ' ' + url)}"),
        ("Facebook", f"https://www.facebook.com/sharer/sharer.php?u={q(url)}"),
        ("LinkedIn", f"https://www.linkedin.com/sharing/share-offsite/?url={q(url)}"),
        ("WhatsApp", f"https://wa.me/?text={q(neutre + ' ' + url)}"),
        ("Telegram", f"https://t.me/share/url?url={q(url)}&text={q(neutre)}"),
        ("Reddit", f"https://www.reddit.com/submit?url={q(url)}&title={q(neutre)}"),
    ]
    return '<div class="partage"><span>Partager</span>' + "".join(f'<a href="{e(h)}" target="_blank" rel="noopener" class="rs rs-{n.lower()}">{n}</a>' for n, h in liens) + "</div>"

SUPPR = {r["id"]: r for r in ((_pj("modifications-depuis.json") or {}).get("supprimes") or [])}
COLLECTE = {}  # id -> enregistrement de la collecte WARC du 26/11/2026 (statut 200)
_dcoll = os.path.join(PROJET, "archives-site", "2026-11-26")
if SUPPR and os.path.isdir(_dcoll):
    _u2id = {t["url"]: t["id"] for t in verifies if t["id"] in SUPPR}
    for _f in sorted(os.listdir(_dcoll)):
        if _f.endswith(".cdx"):
            for _l in open(os.path.join(_dcoll, _f), encoding="utf-8", errors="replace"):
                _c = _l.split()
                if len(_c) >= 11 and _c[0] in _u2id and _c[4] == "200":
                    COLLECTE[_u2id[_c[0]]] = {"ts": _c[1], "sha1": _c[5], "warc": _c[9], "rec": _c[10]}
# ---- chronologie des textes modifiés par CW depuis le 25/11 (note de relecture du 30/11/2026) :
# copie d'avant (collecte WARC du 26/11, notre copie ou la Wayback, si elle précède la modification), notre lettre, modification, copie d'après.
LETTRE_CW = "2026-11-27T00:39"  # envoi de la lettre de questions, heure de Paris (page /questions/)
def _utc_de_paris(iso):  # novembre : heure de Paris = UTC + 1
    from datetime import datetime, timedelta
    return (datetime.fromisoformat(iso[:19]) - timedelta(hours=1)).strftime("%Y%m%d%H%M%S")
def _ts14(iso): return re.sub(r"\D", "", iso)[:14].ljust(14, "0")
def _ts_hm(ts): return f"{int(ts[6:8])} {DATES_FR[int(ts[4:6])-1]} {ts[:4]} à {int(ts[8:10])} h {ts[10:12]}"
def _hm_paris(ts_utc):  # horodatage UTC (AAAAMMJJhhmmss) affiché à l'heure de Paris (novembre : UTC + 1)
    from datetime import datetime, timedelta
    return _ts_hm((datetime.strptime(ts_utc[:14], "%Y%m%d%H%M%S") + timedelta(hours=1)).strftime("%Y%m%d%H%M%S"))
CORR_TID = {m["texte_id"] for m in MODIFS if m.get("lot") == "SUIVI" and m.get("en_faveur_de_cw")}
_URL_ID = {t["url"]: t["id"] for t in verifies_tous if t["id"] in SUIVI}
COLL_SUIVI = {}  # id -> premier enregistrement 200 de la collecte WARC du 26/11
if _URL_ID and os.path.isdir(_dcoll):
    for _f in sorted(os.listdir(_dcoll)):
        if _f.endswith(".cdx"):
            for _l in open(os.path.join(_dcoll, _f), encoding="utf-8", errors="replace"):
                _c = _l.split()
                if len(_c) >= 11 and _c[0] in _URL_ID and _c[4] == "200":
                    _i = _URL_ID[_c[0]]
                    if _i not in COLL_SUIVI or _c[1] < COLL_SUIVI[_i]["ts"]:
                        COLL_SUIVI[_i] = {"ts": _c[1], "sha1": _c[5], "warc": _c[9], "rec": _c[10]}
def _premiere_modif_utc(tid):
    s_ = SUIVI.get(tid)
    return _utc_de_paris(min(s_["modifs"])) if s_ and s_["modifs"] else None
def chrono(tid, url=""):
    """Séquence datée d'une correction de CW : ce qui est prouvé, rien de plus."""
    if tid not in CORR_TID or tid not in SUIVI: return ""
    mods = sorted(SUIVI[tid]["modifs"]); m0u = _premiere_modif_utc(tid)
    c_, o_, w_ = COLL_SUIVI.get(tid), NOTRE.get(tid), WB.get(url) if url else None
    ev = []  # (clé UTC, texte)
    if o_ and _ts14(o_["date_utc"]) < m0u:  # la copie d'avant la plus proche de la modification
        ev.append((_ts14(o_["date_utc"]), f'<b>{_hm_paris(_ts14(o_["date_utc"]))}</b> : version vérifiée, conservée en copie complète (empreinte SHA-256 <code>{o_["sha256"][:16]}…</code>), inscrite dans le <a href="/preuves/">manifeste horodaté</a>.'))
    elif c_ and c_["ts"] < m0u:
        ev.append((c_["ts"], f'<b>{_hm_paris(c_["ts"])}</b> : version vérifiée, conservée dans notre collecte complète du site (fichier WARC <code>{e(c_["warc"])}</code>, empreinte SHA-1 du contenu <code>{e(c_["sha1"])}</code>), inscrite dans le <a href="/preuves/">manifeste horodaté</a>.'))
    elif w_ and w_.get("ts", "9") < m0u:
        ev.append((w_["ts"].ljust(14, "0"), f'<b>{_hm_paris(w_["ts"].ljust(14, "0"))}</b> : version d\'avant la modification, <a href="{e(w_["url"])}" rel="nofollow noopener">conservée par la Wayback Machine</a>.'))
    else:
        ev.append(("20261125000000", '<b>25 novembre 2026</b> : version vérifiée, celle de notre relevé de référence (texte tiré de l\'API publique de Conspiracy Watch, voir les <a href="/donnees/">données</a>). Nos copies datées de la page sont toutes postérieures à la modification.'))
    ev.append((_utc_de_paris(LETTRE_CW), '<b>27 novembre 2026 à 0 h 39</b> : notre <a href="/questions/">lettre de questions</a>, qui couvre l\'ensemble de nos constats, est envoyée à Conspiracy Watch.'))
    for m_ in mods:
        ev.append((_utc_de_paris(m_), f'<b>{dh_fr(m_)}</b> : Conspiracy Watch modifie le texte (date de modification donnée par son site).'))
    # première copie conservée après chaque modification (dossiers de passage nommés à l'heure de Paris)
    _pas = sorted(d_ for d_ in os.listdir(SUIVI_DIR) if re.fullmatch(r"\d{8}-\d{4}", d_) and os.path.exists(os.path.join(SUIVI_DIR, d_, tid + ".json")))
    _vus = set()
    for m_ in mods:
        p_ = next((d_ for d_ in _pas if f"{d_[:4]}-{d_[4:6]}-{d_[6:8]}T{d_[9:11]}:{d_[11:13]}" >= m_[:16]), None)
        if not p_ or p_ in _vus: continue
        _vus.add(p_); sha = ""
        _fs = os.path.join(SUIVI_DIR, p_, "SHA256.txt")
        if os.path.exists(_fs):
            for l_ in open(_fs):
                if l_.strip() and l_.split(None, 1)[1].strip() == tid + ".json": sha = f' (empreinte SHA-256 <code>{l_.split()[0][:16]}…</code>)'
        pu = _utc_de_paris(f"{p_[:4]}-{p_[4:6]}-{p_[6:8]}T{p_[9:11]}:{p_[11:13]}:00")
        ev.append((pu, f'<b>{date_fr(p_[:4] + "-" + p_[4:6] + "-" + p_[6:8])} à {int(p_[9:11])} h {p_[11:13]}</b> : copie de la page modifiée conservée{sha}.'))
    ev.sort(key=lambda x: x[0])
    if mods[0] < LETTRE_CW:
        pos = "La modification est antérieure à notre lettre et à l'ouverture de ce site : elle ne peut pas y répondre."
    else:
        from datetime import datetime
        _h = (datetime.fromisoformat(mods[0][:16]) - datetime.fromisoformat(LETTRE_CW)).total_seconds() / 3600
        _d = f"{round(_h)} heures" if _h < 48 else f"{round(_h / 24)} jours"
        pos = f"Conspiracy Watch a modifié ce texte {_d} après l'envoi de notre lettre."
    return '<div class="chrono"><h5>Chronologie (heure de Paris)</h5><ol class="sources">' + "".join(f"<li>{x}</li>" for _, x in ev) + f"</ol><p class=\"suivi-note\">{pos}</p></div>"
def bloc_suppr(t):
    if t["id"] not in SUPPR: return ""
    c = COLLECTE.get(t["id"])
    return ('<div class="encadre"><p><b>Article supprimé par Conspiracy Watch.</b> Cette page a été retirée du site de Conspiracy Watch '
            'le 28 novembre 2026, entre 0 h 52 et 13 h 23 (heure de Paris), sans aucune mention. Son adresse renvoie depuis une page « introuvable ». '
            + (f'Notre vérification porte sur la version en ligne le {int(c["ts"][6:8])} novembre {c["ts"][:4]}, conservée dans notre collecte complète du site. ' if c else '')
            + 'Cette fiche reste en ligne : <a href="#modifications">voir la suppression au registre des modifications</a>.</p></div>')
def bloc_nouveau(t):
    if t["id"] not in NOUVEAUX_IDS: return ""
    return f"""<div class="encadre suivi"><h4>Publié après notre copie du 25/11/2026</h4>
  <p class="suivi-note">Conspiracy Watch a publié ce texte {("le " + date_fr(t["date"])) if t["date"] else "après le 25/11/2026"}, après la copie de son site sur laquelle porte notre analyse complète. Il est vérifié selon le même protocole (vérification, seconde lecture contradictoire, relecture des procédés), mais il n'entre pas dans les chiffres globaux du site. <a href="/nouveaux/">Tous les textes publiés depuis</a>.</p></div>"""
def bloc_preuve(t):
    o = NOTRE.get(t["id"])
    c = COLLECTE.get(t["id"])
    if not o and c:
        return (f'<p class="preuve">Version vérifiée conservée le {int(c["ts"][6:8])} novembre {c["ts"][:4]} à {c["ts"][8:10]}:{c["ts"][10:12]} UTC '
                f'dans la collecte complète du site (fichier WARC <code>{e(c["warc"])}</code>, enregistrement <code>{e(c["rec"].strip("<>").replace("urn:uuid:", ""))}</code>, '
                f'empreinte SHA-1 du contenu <code>{e(c["sha1"])}</code>), inscrite dans le <a href="/preuves/">manifeste horodaté</a>.</p>')
    if not o: return ""
    m0u = _premiere_modif_utc(t["id"])
    if m0u and _ts14(o["date_utc"]) > m0u:
        # notre copie est postérieure à une modification de CW : elle montre la page modifiée, pas la version vérifiée
        c2 = COLL_SUIVI.get(t["id"])
        apres = (f'Notre copie du {o["date_utc"][:16].replace("T", " à ")} UTC (empreinte SHA-256 <code>{o["sha256"][:16]}…</code>) '
                 f'est postérieure à la modification de Conspiracy Watch du {dh_fr(min(SUIVI[t["id"]]["modifs"]))} (heure de Paris) : elle montre la page modifiée.')
        if c2 and c2["ts"] < m0u:
            return (f'<p class="preuve">Version vérifiée conservée le {_ts_hm(c2["ts"])} UTC dans la collecte complète du site (fichier WARC <code>{e(c2["warc"])}</code>, '
                    f'empreinte SHA-1 du contenu <code>{e(c2["sha1"])}</code>), inscrite dans le <a href="/preuves/">manifeste horodaté</a>. {apres}</p>')
        return (f'<p class="preuve">Version vérifiée : celle de notre relevé du 25 novembre 2026 (texte tiré de l\'API publique de Conspiracy Watch). {apres}</p>')
    return (f'<p class="preuve">Version vérifiée conservée le {o["date_utc"][:16].replace("T", " à ")} UTC '
            f'(copie complète, empreinte SHA-256 <code>{o["sha256"][:16]}…</code>), inscrite dans le '
            f'<a href="/preuves/">manifeste horodaté</a>.</p>')

for t in fiches:
    s = slugs[t["id"]]; chemin = lien(t)
    A = aff_par.get(t["id"], []); P = [p for p in proc_par.get(t["id"], []) if p.get("publiable") == "oui"]  # seuls les procédés confirmés en seconde lecture
    probl = pubs(t["id"])
    autres = [a for a in A if a["verdict"] == "exact"]

    def capture(t, a):
        o = NOTRE.get(t["id"]) or {}
        c = next((c for c in o.get("captures", []) if c["aff"] == a["id"] and c.get("fichier")), None)
        if not c:
            if not any(c_["aff"] == a["id"] for c_ in o.get("captures", [])): return ""  # pas encore tenté
            ex_ = (a.get("extrait") or "").strip()
            pourquoi = ("Pas de capture de ce passage : notre citation a été recopiée mot pour mot le 19 décembre 2026, après la capture des pages."
                        if f"affirmations:{a['id']}" in CIT_CORRIGEES else
                        "Ce constat porte sur un élément absent du texte : il n'y a pas de passage à surligner."
                        if re.search(r"\babsente?s?\b|^\(fin de |non mentionn|ne mentionne pas|passé sous silence", ex_, re.I) else
                        "Ce constat porte sur un lien, une image ou une légende, qui ne peut pas être surligné."
                        if re.match(r"(\[|lien|liens|image|légende|source\s*:|photo|vidéo)", ex_, re.I) else
                        "Le passage n'a pas été retrouvé mot pour mot dans la page publique (article réservé aux abonnés, formulation différente ou texte modifié depuis).")
            return f'<p class="capture-absente">{pourquoi} La page complète de Conspiracy Watch a été archivée le {o["date_utc"][:16].replace("T", " à ")} UTC (empreinte SHA-256 <code>{o["sha256"][:16]}…</code>), voir <a href="/preuves/">les preuves</a>.</p>'
        w_, h_ = dim_image(c["fichier"])
        return f'<figure class="capture-cw"><img src="/{c["fichier"]}" loading="lazy" decoding="async"{f' width="{w_}" height="{h_}"' if w_ else ""} alt="Capture du passage sur conspiracywatch.info"><figcaption>Capture de la page de Conspiracy Watch, {o["date_utc"][:16].replace("T", " à ")} UTC. Empreinte SHA-256 de la capture : <code>{c["sha256"][:16]}…</code></figcaption></figure>'

    def bloc_aff(a):
        srcs = [x.strip() for x in re.split(r"\s*\|\s*|\s+(?=https?://)", a["preuves"] or "") if x.strip()]
        lis = "".join(
            f'<li><a href="{e(x)}" rel="nofollow noopener">{e(x)}</a>{lien_archive(x)}{(" <span class=empreinte title=\"Copie conservée par Conspiracy Debunk\">copie conservée</span>") if x in NOTRE else ""}</li>'
            if x.startswith("http") else f"<li>{e(x)}</li>" for x in srcs)
        note = ""  # les notes de travail des vérificateurs restent internes
        return f"""<article class="affirmation">
  <div class="tete"><span class="badge {'grave' if a['gravite']=='grave' else 'moyenne' if a['verdict'] in PROBLEMES else 'ras' if a['verdict']=='exact' else 'neutre'}">{e(LIB_VERDICT.get(a['verdict'], a['verdict']))}</span>{badge_gravite(a['gravite'])}{(' <span class="badge ras">Corrigé par CW' + (' le ' + date_fr(max(SUIVI[t["id"]]["modifs"])[:10]) if t["id"] in SUIVI else '') + '</span>') if a.get('id') in CORRIGE else ''}{' <span class="badge neutre" title="La source de référence n\'a pas pu être lue : le constat repose sur une source de rang inférieur.">Source secondaire</span>' if a['pub'] and a['certitude']=='probable' else ''}</div>
  {bloc_citation(a, "affirmations")}{lien_cw(t.get('url') if t['id'] not in SUPPR else None, a['extrait'])}{capture(t, a)}
  {('<div class="constat"><h4>Notre constat</h4><p>' + e(a['formulation_publication']) + '</p>' + ligne_circulaire(a) + ligne_wiki(a) + ligne_presse(a) + '</div>') if a['pub'] and a.get('formulation_publication') else ligne_circulaire(a)}
  <div class="vrai"><h4>Ce que disent les sources</h4><p>{e(a['ce_qui_est_vrai'])}</p>{note}</div>
  {'<ul class="sources">' + lis + '</ul>' if lis else ''}
</article>"""

    proc_html = "".join(f"""<article class="procede"><span class="badge procede-type">{e(p['procede_retenu'] or p['procede'])}</span>
  {bloc_citation(p, "procedes")}{lien_cw(t.get('url') if t['id'] not in SUPPR else None, p['extrait'])}
  <div class="constat"><h4>Notre constat</h4><p>{e(p['formulation_publication'])}</p></div></article>""" for p in P)
    M_ = mod_par.get(t["id"], [])
    mod_html = ('<h2 id="modifications">Modifications par Conspiracy Watch</h2><p class="sous-procedes">Comparaison de la page actuelle avec ses anciennes versions (Wayback Machine et notre suivi). Ces constats ne sont pas comptés comme des erreurs. <a href="/modifications/">Voir toutes les modifications</a>.</p>' + "".join(bloc_modif(m) for m in M_)) if M_ else ""
    # nos propres corrections, datées et visibles sur la fiche (publication/retraits.json)
    ret_ = [(a, RETRAITS[str(a["id"])]) for a in aff_par.get(t["id"], []) if str(a["id"]) in RETRAITS and not a["pub"]]
    html_ret = ('<h2 id="constats-retires">' + ("Constats retirés" if len(ret_) > 1 else "Constat retiré") + '</h2>' + "".join(
        f'<article class="affirmation"><div class="constat"><h4>Constat retiré le {date_fr(r_["date"])}</h4><p>{e(r_["motif"])}</p></div>'
        f'<p>Passage concerné : « {e(a["extrait"] or "")} »</p><p>{e(a["ce_qui_est_vrai"] or "")}</p></article>' for a, r_ in ret_)) if ret_ else ""
    n_ex = sum(1 for a in A if a["verdict"] == "exact")
    url_abs = SITE + chemin
    resume_partage = (probl[0]["formulation_publication"] if probl else f"aucun problème confirmé sur {len(A)} affirmations vérifiées.")
    corps = f"""<div class="etroit fiche-tete">
  <div class="fiche-outils"><a class="retour" href="/{section(t)}/" data-retour>← Retour à la recherche</a>{boutons_partage(t, resume_partage, url_abs)}</div>
  <p class="surtitre">{e(t['genre'])}{(' · ' + e(t['rubrique'])) if t['rubrique'] and t['rubrique'] != t['genre'] else ''}</p>
  <h1>{e(t['titre'])}</h1>
  <div class="fiche-meta">{f"<span>Publié par CW le {date_fr(t['date'])}</span>" if t['date'] else ''}<a href="{e(t['url'])}" rel="nofollow noopener">{"Adresse d'origine (page supprimée)" if t['id'] in SUPPR else "Texte original"}</a>{lien_archive(t['url'], 'wb')}<span>Vérifié le {date_fr(t['verifie_le'])}</span></div>
  {bloc_suppr(t)}{bloc_suivi(t) if t["id"] not in NOUVEAUX_IDS or max(SUIVI.get(t["id"], {}).get("modifs") or {""})[:10] > (t["verifie_le"] or "") else ""}{bloc_nouveau(t)}
  <div class="fiche-badges">{badge_texte(t)}{f'<a class="bouton-procedes" href="#procedes">Voir les procédés rhétoriques <b>{len(P)}</b></a>' if P else ''}</div>
  <div class="verdict-global">
    <div><b>{len(A)}</b><span>affirmations vérifiées</span></div>
    <div><b>{n_ex}</b><span>exactes</span></div>
    <div><b class="r">{len(probl)}</b><span>problèmes confirmés</span></div>
    <div><b class="r">{sum(1 for a in probl if a['gravite'] in ('grave','moyenne'))}</b><span>graves ou moyens</span></div>
  </div>
  <div class="encadre"><p>{(f"Sur {len(A)} affirmations vérifiées, {len(probl)} problème{'s' if len(probl)>1 else ''} confirmé{'s' if len(probl)>1 else ''} par une double lecture." if probl else f"Sur {len(A)} affirmations vérifiées, aucun problème n'a été confirmé par la double lecture.")} {e(probl[0]['formulation_publication']) if probl and probl[0]['gravite'] in ('grave','moyenne') else ''}</p></div>
  {bloc_autoref(t)}
  {bloc_presse(t)}
  {bloc_preuve(t)}
</div>
<div class="etroit">
  {'<h2>Les problèmes relevés</h2>' + ''.join(bloc_aff(a) for a in probl) if probl else ''}{html_ret}
  {'<h2 id="procedes">Procédés rhétoriques</h2><p class="sous-procedes">Procédés de présentation confirmés par une seconde lecture contradictoire. Ils ne sont pas comptés comme des erreurs.</p>' + proc_html if P else ''}
  {mod_html}
  {bloc_wiki(t)}
  {'<details class="tableau"><summary>Voir les ' + str(len(autres)) + ' affirmations exactes</summary>' + ''.join(bloc_aff(a) for a in autres) + '</details>' if autres else ''}
  <div class="repondre"><h2>Ajouter ou rectifier une information</h2><p>Une source à ajouter, une erreur à signaler, une réponse à faire valoir : écrivez-nous.</p><p class="contact-fiche"><a class="bouton-contact" href="mailto:contact@conspiracydebunk.info?subject={_up.quote(('Article' if t['genre'] == 'Article' else 'Fiche') + ' : ' + t['titre'])}&amp;body={_up.quote('Page concernée : ' + SITE + chemin + chr(10) + chr(10))}">Contacter</a> <a href="mailto:contact@conspiracydebunk.info?subject={_up.quote(('Article' if t['genre'] == 'Article' else 'Fiche') + ' : ' + t['titre'])}">contact@conspiracydebunk.info</a></p></div>
</div>"""
    md = [f"# {t['titre']}", "", f"- Texte de Conspiracy Watch : {t['url']} (publié le {t['date']})",
          f"- Archive Wayback : {archive(t['url'])[0] or 'aucune'}", f"- Vérifié le : {t['verifie_le']}",
          f"- Affirmations vérifiées : {len(A)} ; exactes : {n_ex} ; problématiques : {len(probl)}", "",
          "## En bref", "", resume(t, 2000), ""] + ([f"Sources maison : {AUTOREF[t['id']]['mention']}", ""] if t["id"] in AUTOREF else [])
    for a in probl + autres:
        md += [f"### {LIB_VERDICT.get(a['verdict'], a['verdict'])}" + (f" ({a['gravite']})" if a['gravite'] else ""), "",
               f"> {a['extrait']}", ""] + ([f"Repère : {repere(a, 'affirmations')}.", ""] if repere(a, "affirmations") else []) + [(a.get("formulation_publication") or "") if a["pub"] else "", "", a["ce_qui_est_vrai"] or "", "", f"Sources : {a['preuves'] or '—'}", ""]
    for a, r_ in ret_:
        md += [f"### Constat retiré le {date_fr(r_['date'])}", "", f"> {a['extrait']}", "", r_["motif"], "", a["ce_qui_est_vrai"] or "", ""]
    if P:
        md += ["## Procédés rhétoriques", ""] + [f"- **{p['procede_retenu'] or p['procede']}** : {("« " + p['extrait'] + " »") if p['extrait'] else ""}{(" (" + repere(p, "procedes") + ")") if repere(p, "procedes") else ""} — {p['formulation_publication']}" for p in P]
    if M_:
        md += ["", "## Modifications par Conspiracy Watch", ""] + [f"- **{lib_mod(m)}** : {m['formulation_publication']}" for m in M_]
    _apparition = {"@type": "Article" if t["genre"] == "Article" else "WebPage", "url": t["url"], "headline": t["titre"],
                   "publisher": {"@type": "Organization", "name": "Conspiracy Watch", "url": "https://www.conspiracywatch.info/"}}
    if t["date"]: _apparition["datePublished"] = t["date"]
    _cr = {"@type": "ClaimReview", "url": SITE + chemin, "datePublished": t["verifie_le"], "inLanguage": "fr-FR",
           "author": AUTEUR_LD, "publisher": EDITEUR_LD,
           "claimReviewed": (probl[0].get("extrait") or t["titre"])[:300] if probl else t["titre"],
           "itemReviewed": {"@type": "Claim", "author": {"@type": "Organization", "name": "Conspiracy Watch", "url": "https://www.conspiracywatch.info/"},
                            "appearance": _apparition, **({"datePublished": t["date"]} if t["date"] else {})},
           "reviewRating": {"@type": "Rating", "alternateName": (f"{len(probl)} problème{'s' if len(probl) > 1 else ''} confirmé{'s' if len(probl) > 1 else ''} sur {len(A)} affirmations" if probl else f"Aucun problème confirmé sur {len(A)} affirmations")}}
    _fil = {"@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": "Accueil", "item": SITE + "/"},
        {"@type": "ListItem", "position": 2, "name": "Les articles" if section(t) == "articles" else "Les fiches", "item": f"{SITE}/{section(t)}/"},
        {"@type": "ListItem", "position": 3, "name": t["titre"], "item": SITE + chemin}]}
    ld = {"@context": "https://schema.org", "@graph": [_cr, _fil]}
    _tp = titre_page(t["titre"], " · article de Conspiracy Watch vérifié" if t["genre"] == "Article" else " · fiche Conspiracy Watch vérifiée")
    ecrire(chemin, page(chemin, _tp, resume_meta(t), corps, md=chemin + "index.md", jsonld=ld, actif=f"/{section(t)}/",
                        robots_page=None if A else "noindex, follow"))  # texte sans affirmation vérifiable : page vide pour Google
    ecrire(chemin + "index.md", "\n".join(md))

# ---------------------------------------------------------------- accueil
def carte(chiffre, titre, texte, lien=None, noire=False):
    tag = "a" if lien else "div"; href = f' href="{lien}"' if lien else ""
    suite = '<span class="suite">Voir les preuves →</span>' if lien else ""
    return f'<{tag} class="carte{" noire" if noire else ""}"{href}><span class="chiffre">{chiffre}</span><h3>{titre}</h3><p>{texte}</p>{suite}</{tag}>'

cv_aff = Counter({"exact": cv["exact"], **{v: cpub[v] for v in PROBLEMES}, "non retenu": n_non_retenu, **{v: cv[v] for v in NON_TRANCHES}})
LIB_VERDICT["non retenu"] = "Non confirmé"
ordre_graph = ["exact"] + PROBLEMES + ["non retenu"] + NON_TRANCHES
cv = cv_aff
G_EX = cv["exact"]; G_PB = sum(cv[v] for v in PROBLEMES); G_NT = cv["non retenu"] + sum(cv[v] for v in NON_TRANCHES)
def _seg(cls, n, lib):
    return f'<i class="{cls}" style="flex-grow:{n}" title="{lib} : {nb(n)} affirmations ({fr(pct(n, n_aff))} %)"></i>'
def _tete(cls, n, lib):
    return f'<div class="rep-tete {cls}"><b>{fr(pct(n, n_aff))}<small>&nbsp;%</small></b><span>{lib}</span><em>{nb(n)} affirmations</em></div>'
def _barres(L, total, cls_de):
    mx_ = max(n for _, n in L) or 1
    return "".join(f'<div class="rl" title="{LIB_VERDICT[v]} : {nb(n)} ({fr(pct(n, total))} %)"><span class="nom">{LIB_VERDICT[v]}</span>'
                   f'<span class="piste"><i class="{cls_de(v)}" style="width:{max(pct(n, mx_) * 0.8, 0.6):.1f}%"></i><span class="val">{nb(n)}<small> · {fr(pct(n, total), 0 if pct(n, total) >= 1 else 1)} %</small></span></span></div>' for v, n in L)
_pb = sorted(((v, cv[v]) for v in PROBLEMES), key=lambda x: -x[1])
_nt = sorted(((v, cv[v]) for v in NON_TRANCHES + ["non retenu"]), key=lambda x: -x[1])
LIB_VERDICT["non retenu"] = "Non confirmé"
lignes = f"""<div class="repartition">
  <div class="rep-tetes">{_tete("ok", G_EX, "exactes")}{_tete("pb", G_PB, f"posent un problème confirmé ({fr(S['pct_prob'])} % des affirmations tranchées, en temps réel)")}{_tete("nt", G_NT, "n'ont pas pu être tranchées")}</div>
  <div class="rep-barre" role="img" aria-label="Répartition des {nb(n_aff)} affirmations : {fr(pct(G_EX, n_aff))} % exactes, {fr(pct(G_PB, n_aff))} % problématiques, {fr(pct(G_NT, n_aff))} % non tranchées">{_seg("ok", G_EX, "Exactes")}{_seg("pb", G_PB, "Problèmes confirmés")}{_seg("nt", G_NT, "Non tranchées")}</div>
  <div class="rep-detail">
    <div><h3>Les {nb(G_PB)} problèmes confirmés</h3>{_barres(_pb, G_PB, lambda v: "strict" if v in STRICTS else "")}
      <div class="legende"><span style="--c:var(--rouge)">Erreur au sens strict</span><span style="--c:#e9a08c">Autre problème</span></div></div>
    <div><h3>Les {nb(G_NT)} affirmations non tranchées</h3>{_barres(_nt, G_NT, lambda v: "neutre")}
      <p class="rep-note">Source introuvable, payante ou bloquée, ou problème relevé une première fois mais non confirmé par la seconde lecture. Elles ne sont comptées ni comme exactes ni comme problématiques.</p></div>
  </div>
</div>"""
table = "".join(f"<tr><td>{LIB_VERDICT[v]}</td><td class=n>{nb(cv[v])}</td><td class=n>{("&lt; 0,1" if 0 < pct(cv[v], n_aff) < 0.05 else fr(pct(cv[v], n_aff)))} %</td></tr>" for v in ordre_graph)

COUL_PROC = {"Omission d'un élément favorable": "#b3261e", "Amalgame": "#6a3d9a", "Qualification non démontrée": "#c25e00",
             "Intention prêtée": "#1f5f8b", "Généralisation": "#2e7d4f", "Exposition de la vie privée": "#8a2c6b", "Thèse ridiculisante": "#5d5d5d"}
tags_procedes = "".join(f'<a class="tag-proc" style="--c:{COUL_PROC.get(k, "#5d5d5d")}" href="/textes/?procede={_up.quote(k)}">{e(k)}<b>{nb(n)}</b></a>'
                        for k, n in cproc.most_common() if k != "Autre")
_bg = Counter(t["genre"] for t in textes if t["priorite"] != 9); _vg = Counter(t["genre"] for t in verifies)
def _av(lib, genres, note=""):
    tot = sum(_bg[g] for g in genres); v = sum(_vg[g] for g in genres)
    return (f'<div class="av-ligne"><div class="av-lib"><span>{lib}</span><b>{nb(v)}<small> / {nb(tot)}</small></b></div>'
            f'<div class="av-mini"><i style="width:{pct(v, tot):.1f}%"></i></div>{f"<em>{note}</em>" if note else ""}</div>')
av_lignes = (_av("Fiches de personnalités", ("Fiche personnalité",)) + _av("Fiches de médias", ("Fiche média",))
             + _av("Fiches de notions et d'œuvres", ("Fiche notion", "Fiche œuvre"))
             + _av("Articles", ("Article",), "Tous les articles vérifiables (dont 42 revues de presse vérifiées sur des passages ciblés)."))
# avancement par thème (thèmes calculés sur tous les textes du site)
_thf = os.path.join(PROJET, "publication", "themes.json")
THEMES_T = json.load(open(_thf, encoding="utf-8")) if os.path.exists(_thf) else {}
_ver_ids = {t["id"] for t in verifies}
_th_tot = Counter(); _th_ver = Counter()
for _tid, _ths in THEMES_T.items():
    for _th in _ths:
        _th_tot[_th] += 1; _th_ver[_th] += _tid in _ver_ids
av_themes = "".join(f'<div class="av-ligne av-th"><div class="av-lib"><span>{e(k)}</span><b>{nb(_th_ver[k])}<small> / {nb(n_)}</small></b></div><div class="av-mini"><i style="width:{pct(_th_ver[k], n_):.1f}%"></i></div></div>'
                    for k, n_ in sorted(_th_tot.items(), key=lambda x: -pct(_th_ver[x[0]], x[1])))
# Cas emblématiques : constats graves ou moyens sur des personnalités, médias ou sujets que le public connaît.
# Notoriété = nombre de textes de CW qui renvoient à la fiche (statistiques.py), et pour un article celle des fiches nommées dans son titre.
import math as _math
_stf = os.path.join(ICI, "donnees-stats.json")
_CIT = json.load(open(_stf, encoding="utf-8")).get("citations_fiches", {}) if os.path.exists(_stf) else {}
CELEBRES = ("Macron", "Mélenchon", "Trump", "Zemmour", "Le Pen", "Raoult", "Poutine", "Musk", "Obama", "Hanouna", "Onfray", "Gaccio", "Attali", "Ramadan", "Glenn Beck", "Taliban", "talibans", "Chine",
            "Dieudonné", "Soral", "Durov", "Branco", "Kennedy", "Chomsky", "Bolloré", "LFI", "Insoumis", "Netanyahou", "Hamas", "7-Octobre", "Helsinki", "Biden", "Hollande", "Sarkozy", "Bardella", "Le Monde")
_noms = [(t["titre"].strip(), _CIT.get(t["id"], 0)) for t in textes if t["genre"] in ("Fiche personnalité", "Fiche média") and _CIT.get(t["id"], 0) >= 8]
def notoriete(t):
    if t["genre"] != "Article": return _CIT.get(t["id"], 0)
    n_ = max([c for nm, c in _noms if nm and nm in t["titre"]] or [0])
    return n_ + (40 if any(c in t["titre"] for c in CELEBRES) else 0)
def score_embleme(t):
    P_ = pubs(t["id"]); g_ = sum(1 for a in P_ if a["gravite"] == "grave"); m_ = sum(1 for a in P_ if a["gravite"] == "moyenne")
    if not g_ and m_ < 2 and not (m_ and notoriete(t) >= 40): return 0
    return (2 * g_ + m_) * (1 + _math.log1p(notoriete(t))) ** 2
_cand = sorted((t for t in fiches if score_embleme(t) > 0), key=lambda t: -score_embleme(t))
if os.environ.get("CD_DEBUG_EMBLEMES"):
    for t in _cand[:25]: print(round(score_embleme(t)), notoriete(t), t["genre"], t["titre"][:70])
recents, _nf = [], 0
for t in _cand:
    if t["genre"] != "Article" and _nf >= 3: continue
    recents.append(t); _nf += t["genre"] != "Article"
    if len(recents) == 6: break
def _pl(n, mot): return f"{n} {mot}{'s' if n > 1 else ''}"
vign = "".join(f'<a class="vignette {pire(t["id"])}" href="{lien(t)}"><span class="meta">{e(t["genre"])} · {_pl(len(pubs(t["id"])), "problème")} {"confirmé" + ("s" if len(pubs(t["id"])) > 1 else "")} sur {len(aff_par.get(t["id"], []))}</span><h3>{e(t["titre"])}</h3><p>{e(resume(t, 170))}</p></a>' for t in recents)

accueil = f"""<section class="acc-une"><div class="wrap acc-une-grille">
  <div class="acc-une-texte">
    <p class="surtitre">Contre-enquête</p>
    <h1>Qui vérifie les vérificateurs&nbsp;?</h1>
    <p class="chapo">Conspiracy Debunk contre-vérifie, une par une, les publications de Conspiracy Watch, le site qui se présente comme la référence française de la lutte contre le complotisme.</p>
    <p class="vers-cas"><a class="bouton-cas" href="#emblematiques">Lire les cas emblématiques <span aria-hidden="true">↓</span></a> <a class="bouton-cas secondaire" href="/textes/?gravite=grave">Toutes les erreurs graves</a></p>
  </div>
  <aside class="acc-verdict" aria-label="Résultat de la contre-vérification">
    <p class="acc-v-tete">{nb(ED['textes'])} textes de Conspiracy Watch vérifiés, affirmation par affirmation</p>
    <div class="acc-v-chiffre"><b>{fr(ED['pct_prob'])}<small>&nbsp;%</small></b><span>des affirmations tranchées posent un problème confirmé par une double lecture</span></div>
    <div class="acc-v-chiffre"><b>{fr(ED['pct_strict'])}<small>&nbsp;%</small></b><span>sont des erreurs au sens strict : faits faux, citations tronquées, sources qui disent autre chose</span></div>
    <p class="acc-v-date">Chiffres arrêtés au {date_fr(ED['date'])} · <a href="/methode/#historique-chiffres">historique des chiffres</a></p>
  </aside>
</div></section>
<section class="acc-contexte"><div class="wrap acc-ctx-grille">
  <div class="preambule">
    <a class="logo-cw" href="https://www.conspiracywatch.info/" rel="nofollow noopener" title="Le site de Conspiracy Watch"><img src="/images/logo-conspiracy-watch.webp" width="700" height="192" alt="Logo de Conspiracy Watch, « Les faits contre le complotisme »"><span>conspiracywatch.info ↗</span></a>
    <p>Créé en 2007 par Rudy Reichstadt et édité par l'Observatoire du conspirationnisme, une association loi de 1901, Conspiracy Watch se présente comme la référence de la lutte contre la désinformation complotiste en France. Le site a reçu <strong>au moins 428&nbsp;000&nbsp;€ d'argent public entre 2017 et 2025</strong>, notamment de la DILCRAH, service du Premier ministre, du fonds interministériel de prévention de la délinquance et de la radicalisation (CIPDR) et du Fonds Marianne. Il est soutenu financièrement par la Fondation pour la Mémoire de la Shoah. Son fondateur a siégé à la commission Bronner, installée par l'Élysée, et le site participe à l'Observatoire de la haine en ligne de l'Arcom. Médias et institutions le citent comme une source de confiance.</p>
  </div>
  <div class="acc-trouve">
    <h2>Ce que nous avons trouvé</h2>
    <p class="fort">Peu se sont demandé si ce média respectait lui-même les règles qu'il exige des autres. Nous avons vérifié ses textes un par un. Parmi les affirmations que nous avons pu trancher, <mark>{fr(ED['pct_prob'])}&nbsp;% posent un problème confirmé par une double lecture</mark>, et <mark>{fr(ED['pct_strict'])}&nbsp;% sont des erreurs au sens strict</mark> : faits faux, citations tronquées, sources qui disent autre chose. <span class="ed-chiffres">Chiffres arrêtés au {date_fr(ED['date'])}, sur {nb(ED['textes'])} textes ; <a href="/methode/#historique-chiffres">historique des chiffres</a>.</span></p>
    <ul class="denonce acc-denonce">
      <li><a href="/textes/?probleme=citation"><mark>{nb(S['n_tronq'])} citations tronquées</mark> et <mark>{nb(S['n_contraire'])} sources</mark> qui ne disent pas ce que Conspiracy Watch leur fait dire.</a></li>
      <li><a href="/textes/?probleme=p%C3%A9rim%C3%A9">Des <mark>relaxes, non-lieux et acquittements passés sous silence</mark> : {nb(S['n_perime'])} affirmations périmées, et 60&nbsp;% des fiches de personnalités non mises à jour depuis 2023.</a></li>
      <li>Dans environ <mark>8 textes sur 10</mark>, la personne visée n'est ni sollicitée ni citée.</li>
      <li>Quand Conspiracy Watch a un lien avec son sujet, il <mark>ne le déclare pas plus d'une fois sur deux</mark>.</li>
      <li><a href="/textes/?procede=oui"><mark>{UN_SUR_TROIS[0].upper() + UN_SUR_TROIS[1:]}</mark> contient un procédé rhétorique : amalgame, omission d'un élément favorable, qualification non démontrée.</a></li>
      <li><a href="/modifications/">Des textes modifiés après coup, <mark>sans le signaler dans 3 cas sur 4</mark>.</a></li>
    </ul>
  </div>
</div></section>
<section class="acc-engagement"><div class="wrap acc-eng-grille">
  <div class="encadre pourquoi"><h4>Pourquoi ce site</h4>
    <p>Conspiracy Watch fait autorité. Ses textes sont repris par la presse nationale et cités par les institutions, et le site est financé en partie par de l'argent public. Une telle influence appelle une rigueur à sa hauteur : c'est cette rigueur que nous vérifions. Quand on accuse des personnes ou qu'on leur attribue une étiquette, on n'a pas droit à l'erreur, même la plus minime.</p>
    <p>Conspiracy Debunk ne prend parti ni pour ni contre les personnes dont parle Conspiracy Watch, et ne revient pas sur les faits établis. Son seul objet est de relever, preuves à l'appui, les erreurs, les citations tronquées, les sources mal rapportées et les procédés qui n'ont pas leur place dans un média de vérification des faits.</p>
    <p>Je n'ai aucun lien avec Conspiracy Watch. Je ne connais ni son éditeur, ni ses journalistes, ni aucun de ses membres, et je n'ai avec eux ni litige ni relation. Mon seul contact avec eux est <a href="/questions/">la lettre de questions</a> publiée sur ce site.</p>
    <p class="devise">Une seule règle : les faits, les preuves, la rigueur.</p>
    <p class="signature">Christophe Boutry, éditeur</p></div>
  {TIPEEE_CARTE}
</div></section>
<section class="bloc acc-avancement"><div class="wrap">
  <h2>Avancement</h2>
  <div class="avancement">
    <div class="av-total">
      <b>{nb(n_verif)}</b>
      <span>textes de Conspiracy Watch vérifiés, affirmation par affirmation</span>
      <div class="av-barre" role="img" aria-label="{nb(n_verif)} textes vérifiés sur {nb(base)} textes vérifiables"><i style="width:{S['pct_verif']:.2f}%"></i></div>
      <em>{fr(S['pct_verif'], 0)}&nbsp;% des {nb(base)} textes vérifiables du site</em>
      {COUV_HTML}
      {('<p class="av-reste"><b>Plus aucun texte à analyser.</b> <span>Les textes que Conspiracy Watch publie depuis notre copie du 25/11/2026 sont vérifiés à leur tour, sur la page <a href="/nouveaux/">Nouveaux textes</a> ; ceux qu’il modifie sont suivis sur la page <a href="/modifications/suivi/">Suivi des modifications</a>.</span></p>' if base - n_verif <= 0 else f'<p class="av-reste"><b>Encore {nb(base - n_verif)} textes à analyser.</b> <span class="av-direct">Mise à jour en temps réel</span></p>')}
    </div>
    <div class="av-types">{av_lignes}
      <details class="av-themes"><summary>Avancement par thème</summary><div class="av-th-grille">{av_themes}</div></details></div>
    <div class="av-cote">
      <form class="par-adresse" action="/textes/" method="get" role="search">
        <label for="adresse-cw"><b>Vous lisez un article de Conspiracy Watch ?</b> Collez son adresse : nous vous montrons ce que nous y avons vérifié.</label>
        <div class="pa-champ"><input id="adresse-cw" type="search" name="q" minlength="3" required inputmode="url" autocomplete="off" spellcheck="false" placeholder="https://www.conspiracywatch.info/…"><button type="submit">Vérifier</button></div>
      </form>
      <p class="av-note"><a href="/questions/">Nos questions à Conspiracy Watch</a> : une seule demande pour l'ensemble de nos constats, sans réponse à ce jour.</p>
      <p class="av-note"><a href="/certification-ifcn/">Conspiracy Watch n'est pas certifié par l'IFCN</a>, alors qu'il s'est présenté comme signataire : confirmation de l'IFCN.</p>
      <p class="av-note"><a href="/reponse-tristan-mendes-france/">Ma réponse à Tristan Mendès France</a>, membre de l'Observatoire du conspirationnisme, qui a publié une critique de ce site.</p>
    </div>
  </div>
</div></section>
<section class="bloc"><div class="wrap">
  <h2>Nos constats</h2>
  <p class="sous">Les pourcentages sont arrêtés au {date_fr(ED['date'])}, sur {nb(ED['textes'])} textes vérifiés. Ils ne changent qu'à une nouvelle édition, datée et expliquée dans l'<a href="/methode/#historique-chiffres">historique des chiffres</a>. {('Tous les textes vérifiables sont vérifiés : ' + nb(n_verif) + ' textes et ' + nb(n_aff) + ' affirmations.') if base - n_verif <= 0 else ('Les nombres de textes et de constats avancent en temps réel (' + nb(n_verif) + ' textes et ' + nb(n_aff) + ' affirmations vérifiés à ce jour).')} Chaque chiffre renvoie aux fiches qui le prouvent.</p>
  <a class="une-constat" href="/textes/?gravite=mg">
    <div class="uc-chiffre"><b>1</b><span>texte sur {round(n_txt_aff / max(1, S['n_txt_moy_grave']))}</span></div>
    <div class="uc-texte">
      <h3>contient au moins une erreur qui change le sens</h3>
      <p><strong>{nb(S['n_txt_moy_grave'])} textes sur {nb(n_txt_aff)} ({fr(S['pct_txt'], 0)}&nbsp;%)</strong>, avec {nb(S['n_moyenne'] + S['n_grave'])} constats de gravité moyenne ou grave, dont {nb(S['n_grave'])} graves. Ce sont des faits faux, des citations tronquées, des sources qui ne disent pas ce que le texte leur fait dire, des omissions qui changent la portée d'une affirmation, ou des accusations contre une personne sans élément vérifiable.</p>
      <p class="uc-note">Les imprécisions mineures (date décalée, détail secondaire, lien devenu inaccessible) ne sont pas comptées ici : elles restent signalées à part sur chaque fiche.</p>
      <span class="suite">Voir les {nb(S['n_txt_moy_grave'])} textes et leurs preuves →</span>
    </div>
  </a>
  <div class="cartes">
    {carte(f"{fr(ED['pct_strict'])}<small>&nbsp;%</small>", "d'erreurs au sens strict", f"Affirmations fausses, contredites par la source citée ou fondées sur une citation tronquée, parmi celles qui ont pu être tranchées ({ED_TXT}). À ce jour : {nb(n_strict)} affirmations.", "/textes/?probleme=strict")}
    {carte(nb(S['n_tronq'] + S['n_contraire']), "citations tronquées ou sources contraires", f"{nb(S['n_tronq'])} citations coupées ou infléchies, {nb(S['n_contraire'])} sources qui disent autre chose que le texte.", "/textes/?probleme=citation")}
    {carte(f"{PCT_SANS_CONTRADICTOIRE}<small>&nbsp;%</small>", "des textes sans contradictoire", f"Dans environ 8 textes sur 10, la personne visée n'est ni sollicitée ni citée. Chiffre confirmé par une double lecture à l'aveugle ({ED_TXT}).")}
    {carte(f"{PCT_LIENS_NON_DECLARES}<small>&nbsp;%</small>", "de liens d'intérêt non déclarés", f"Quand Conspiracy Watch a un lien avec le sujet (Franc-Tireur, Fondation Jean-Jaurès, Complorama, sondages qu'il commande), il ne le dit pas plus d'une fois sur deux ({PCT_LIENS_NON_DECLARES}&nbsp;%, double lecture à l'aveugle sur deux échantillons, 27 et 28/11/2026). Ce chiffre était de 62&nbsp;% avant la seconde mesure : <a href='/methode/#historique-chiffres'>voir pourquoi</a>.")}
    {carte("3<small>&nbsp;sur&nbsp;</small>4", "modifications de fond non signalées", f"Sur {nb(V_ARTICLES)} articles modifiés depuis leur publication, {nb(V_FOND_ART)} ont changé sur le fond. Dans {nb(V_NON_SIGN)} changements sur {nb(V_CHANG)}, rien ne le signale au lecteur.", "/modifications/")}
    {carte(f"{fr(ED['pct_proc'], 0)}<small>&nbsp;%</small>", "des textes contiennent un procédé rhétorique confirmé", f"{UN_SUR_TROIS[0].upper() + UN_SUR_TROIS[1:]} ({ED_TXT}) : omission d'un élément favorable, amalgame, qualification non démontrée… {PROC_PCT_PERSO}&nbsp;% des fiches de personnalités, {PROC_PCT_ART}&nbsp;% des articles. Chacun confirmé par une seconde lecture.", "/textes/?procede=oui")}
    {carte(nb(n_prob), "constats confirmés deux fois", f"Sur {nb(S['n_txt_pub'])} textes. {nb(S['n_etabli'])} reposent sur la source de référence elle-même, {nb(n_prob - S['n_etabli'])} sur une source secondaire.", "/textes/?constat=1")}
    {carte("Non", "signaleur de confiance", "Contrairement à une idée répandue, Conspiracy Watch ne figure pas sur la liste européenne des signaleurs de confiance (DSA).", "/face-cachee/", noire=True)}
    {carte("515&nbsp;k€", "d'argent public retrouvé", "De 2017 à 2025, six financeurs publics, dont plus de 100&nbsp;000&nbsp;€ par an en 2021 et 2022. Le site n'en nomme que deux et ne publie aucun compte.", "/face-cachee/", noire=True)}
    {carte(f"{PRESSE_CH['texte_cw_discutees']}<small>&nbsp;sur&nbsp;</small>{PRESSE_CH['texte_cw']}", "articles de presse qui discutent Conspiracy Watch", f"La presse le cite presque toujours « selon Conspiracy Watch », le présente comme un « observatoire », mais ne confronte presque jamais ce qu'il affirme. {PRESSE_CH['reprises_distinctes']} de ses erreurs ont été reprises.", "/presse/", noire=True) if PRESSE_CH else ""}
    <div class="carte carte-procedes"><span class="surtitre">Les procédés les plus fréquents</span><h3>{nb(len(PROC_PUB))} procédés rhétoriques confirmés en double lecture</h3>
      <div class="tags-procedes">{tags_procedes}</div>
      <p>Ils ne sont pas comptés comme des erreurs, mais ils orientent le lecteur. Chaque étiquette mène aux textes concernés.</p></div>
  </div>
</div></section>
<section class="bloc"><div class="wrap">
  <h2>Ce que deviennent les affirmations vérifiées</h2>
  <p class="sous">Répartition des {nb(n_aff)} affirmations par verdict. Un problème n'est compté que s'il a été confirmé par une seconde lecture.</p>
  {lignes}
  <details class="tableau"><summary>Voir le tableau</summary><table><thead><tr><th>Verdict</th><th>Affirmations</th><th>Part</th></tr></thead><tbody>{table}</tbody></table></details>
</div></section>
<section class="bloc"><div class="wrap">
  <h2 id="emblematiques">Les cas emblématiques</h2>
  <p class="sous">Des erreurs graves ou importantes sur des personnalités, des médias et des sujets que tout le monde connaît.</p>
  <div class="grille-fiches">{vign}</div>
  <p><a href="/fiches/">Toutes les fiches →</a> &nbsp; <a href="/articles/">Tous les articles →</a></p>
</div></section>"""
ecrire("/", page("/", "Conspiracy Watch vérifié, texte par texte · Conspiracy Debunk",
                 f"Les {nb(n_verif)} textes de Conspiracy Watch vérifiés affirmation par affirmation : erreurs, citations tronquées, liens d'intérêt non déclarés. Factchecker les fact-checkers.", accueil,
                 jsonld={"@context": "https://schema.org", "@graph": [{"@type": "WebSite", "name": "Conspiracy Debunk", "url": SITE + "/", "inLanguage": "fr-FR", "publisher": EDITEUR_LD,
                         "description": "Les publications de Conspiracy Watch vérifiées affirmation par affirmation, sources à l'appui."}, EDITEUR_LD]},
                 actif="/"))

# ---------------------------------------------------------------- listes : fiches, articles, tous les textes
def etiquettes(t):
    r = [x.strip()[:1].upper() + x.strip()[1:] for x in (t["rubrique"] or "").split("/") if x.strip() and x.strip() not in ("—", "Analyses")]
    return r
def periode(d):
    y = int((d or "0")[:4] or 0)
    return "avant-2010" if y < 2010 else "2010-2014" if y < 2015 else "2015-2019" if y < 2020 else "2020-2022" if y < 2023 else "2023-2026"
_th = os.path.join(PROJET, "publication", "themes.json")
THEMES_T = json.load(open(_th, encoding="utf-8")) if os.path.exists(_th) else {}
donnees_liste = [{"h": lien(t), "th": THEMES_T.get(t["id"], []), "t": t["titre"], "g": {"Fiche personnalité": "personnalite", "Fiche média": "media"}.get(t["genre"], "article"),
                  "d": t["date"], "a": periode(t["date"]), "p": len(pubs(t["id"])), "n": len(aff_par.get(t["id"], [])), "w": pire(t["id"]),
                  "v": sorted({a["verdict"] for a in pubs(t["id"])}), "e": etiquettes(t),
                  # évaluations par texte (contradictoire, liens d'intérêt) non publiées : une seule lecture
                  "r": resume(t, 170), "au": (AUTOREF.get(t["id"]) or {}).get("niveau", ""), "pr": sorted({type_proc(p) for p in proc_par.get(t["id"], []) if p.get("publiable") == "oui"})} for t in fiches]
ecrire("/textes/index.json", json.dumps(donnees_liste, ensure_ascii=False))
# adresses CW -> notre page (recherche par adresse) : "v" vérifié, "a" à vérifier, "x" hors champ (dessins, humour, pages vides)
_fiches_ids = {t["id"] for t in fiches}
_adr = {}
for t in textes_tous:
    k = slug_de(t["url"], "")
    if not k: continue
    _adr[k] = [lien(t), "v", t["titre"]] if t["id"] in _fiches_ids else ["", "x" if t["priorite"] == 9 else "a", t["titre"]]
ecrire("/textes/adresses.json", json.dumps({"reste": base - n_verif, "t": _adr}, ensure_ascii=False, separators=(",", ":")))
def corps_recherche(t):
    morceaux = []
    for a_ in aff_par.get(t["id"], []):
        if a_["pub"]:
            morceaux += [a_.get("extrait"), a_.get("formulation_publication"), a_.get("ce_qui_est_vrai")]
        elif a_["verdict"] == "exact":
            morceaux += [a_.get("extrait"), a_.get("ce_qui_est_vrai")]
    for p_ in proc_par.get(t["id"], []):
        if p_.get("publiable") == "oui": morceaux += [p_.get("extrait"), p_.get("formulation_publication")]
    for m_ in mod_par.get(t["id"], []): morceaux.append(m_.get("formulation_publication"))
    return re.sub(r"\s+", " ", " ¶ ".join(m for m in morceaux if m)).strip()
ecrire("/textes/recherche.json", json.dumps({lien(t): corps_recherche(t) for t in fiches}, ensure_ascii=False, separators=(",", ":")))

def groupe(nom, titre, options):
    btn = "".join(f'<button type="button" data-v="{e(v)}">{e(l)}<span class="nb"></span></button>' for v, l in options)
    return f'<div class="selecteur" data-groupe="{nom}" role="group" aria-label="{titre}"><span class="lib">{titre}</span>{btn}</div>'
G_GRAV = groupe("gravite", "Gravité", [("grave", "Grave"), ("mg", "Grave ou moyen"), ("mineure", "Mineur seulement"), ("ras", "Aucun problème confirmé")])
G_PROB = groupe("probleme", "Problème", [("strict", "Erreurs au sens strict"), ("erreur", "Erreur"), ("citation tronquée", "Citation tronquée"), ("source contraire", "Source contraire"), ("source qui ne dit pas cela", "Source qui ne dit pas cela"), ("périmé", "Périmé"), ("incomplet", "Incomplet"), ("non étayé", "Non étayé"), ("lien mort", "Lien mort")])
G_SIGN = groupe("signal", "Pratiques", [("contradictoire", "Sans contradictoire"), ("interets", "Intérêt non déclaré")])
G_PROC = groupe("procede", "Procédés", [("oui", "Au moins un procédé")] + [(k, k) for k, _ in cproc.most_common() if k != "Autre"])
G_AUTO = groupe("sources", "Sources", [("maison", "Sources maison (fort ou entourage)"), ("fort", "Surtout ou seulement maison"), ("entourage", "Tweets de l'équipe, Franc-Tireur, Complorama, Jean-Jaurès")])
G_TRI = '<label class="tri">Trier <select id="tri"><option value="">les plus graves</option><option value="recent">les plus récents</option><option value="az">de A à Z</option></select></label>'
def g_themes(genres):
    c = Counter(x for t in fiches if t["genre"] in genres for x in THEMES_T.get(t["id"], []))
    return groupe("theme", "Thèmes", [(k, k) for k, _ in c.most_common()])
rubs = Counter(x for t in fiches if t["genre"] == "Article" for x in etiquettes(t))
G_RUB = groupe("rubrique", "Rubrique", [(r, r) for r, n in rubs.most_common() if n >= 5])
G_PER = groupe("periode", "Période", [("2023-2026", "2023-2026"), ("2020-2022", "2020-2022"), ("2015-2019", "2015-2019"), ("2010-2014", "2010-2014"), ("avant-2010", "Avant 2010")])
G_TYPE_F = groupe("type", "Type", [("personnalite", "Personnalités"), ("media", "Médias")])
G_TYPE_T = groupe("type", "Type", [("personnalite", "Personnalités"), ("media", "Médias"), ("article", "Articles")])

def page_liste(chemin, surtitre, titre, chapo, base, groupes, actif, themes=""):
    corps = f"""<section class="une etroit"><p class="surtitre">{surtitre}</p><h1>{titre}</h1><p class="chapo">{chapo}</p></section>
<div class="wrap liste-textes" data-base="{base}">
  <div class="barre-recherche">
    <input id="q" type="search" placeholder="Rechercher dans les fiches et les articles : un nom, un mot, une citation…" aria-label="Rechercher">
    {G_TRI}
  </div>
  <div class="bloc-themes">{themes}</div>
  <details class="affiner"><summary>Affiner la sélection <span id="nb-actifs"></span></summary><div class="selecteurs">{''.join(groupes)}</div></details>
  <div class="actifs" id="actifs" hidden></div>
  <p class="compte" id="compte"></p>
  <div class="grille-fiches" id="liste"></div>
  <p><button type="button" id="plus" class="plus" hidden>Afficher plus</button></p>
</div>
<script src="/liste.js?v={VERSION}" defer></script>"""
    ecrire(chemin, page(chemin, f"{titre} · Conspiracy Debunk", chapo, corps, actif=actif))

nb_f = sum(1 for t in fiches if t["genre"] != "Article"); nb_a = sum(1 for t in fiches if t["genre"] == "Article")
page_liste("/fiches/", "Les fiches", "Les fiches de Conspiracy Watch vérifiées", f"{nb(nb_f)} notices de personnalités et de médias publiées par Conspiracy Watch, vérifiées affirmation par affirmation.", "fiches", [G_TYPE_F, G_GRAV, G_PROB, G_PROC, G_AUTO], "/fiches/", g_themes(("Fiche personnalité", "Fiche média")))
page_liste("/articles/", "Les articles", "Les articles de Conspiracy Watch vérifiés", f"{nb(nb_a)} articles de Conspiracy Watch, vérifiés affirmation par affirmation.", "articles", [G_RUB, G_PER, G_GRAV, G_PROB, G_PROC, G_AUTO], "/articles/", g_themes(("Article",)))
page_liste("/textes/", "Tous les textes", "Tous les textes de Conspiracy Watch vérifiés", "Fiches et articles de Conspiracy Watch, vérifiés affirmation par affirmation.", "", [G_TYPE_T, G_GRAV, G_PROB, G_PROC, G_AUTO], None, g_themes(("Fiche personnalité", "Fiche média", "Article")))

# ---------------------------------------------------------------- pages fixes
def _bloc_concordance():
    if not KAPPA: return ""
    _li = "".join(f"<li>Échantillon du {date_fr(d_)} : contradictoire, accord {fr(100 * c_[0], 0)}&nbsp;%, kappa {fr(c_[1], 2)} ({c_[2]} textes) ; liens d'intérêt, accord {fr(100 * l_[0], 0)}&nbsp;%, kappa {fr(l_[1], 2)} ({l_[2]} textes).</li>" for d_, c_, l_ in KAPPA)
    return (f'<p id="double-lecture"><b>Double lecture à l\'aveugle des chiffres globaux.</b> Les chiffres « sans contradictoire » et « liens d\'intérêt non déclarés » sont mesurés sur des échantillons de 120 textes tirés au sort, stratifiés selon la première lecture. Un second agent refait l\'évaluation sans connaître la première ; les taux publiés sont ceux de la seconde lecture, pondérés par l\'effectif de chaque strate. La concordance entre les deux lectures, mesurée par le kappa de Cohen, est modérée à bonne :</p><ul>{_li}</ul>'
            f'<p>Les échantillons (identifiants, strates, les deux évaluations) sont dans les <a href="/donnees/">données ouvertes</a>, et le script qui recalcule ces chiffres et ces kappas est <a href="https://github.com/CedHaurus/conspiracy-debunk/blob/main/site/recalculer_chiffres.py">public</a>.</p>')
methode = f"""<section class="une etroit"><p class="surtitre">Méthode</p><h1>Comment nous vérifions</h1>
<p class="chapo">La même méthode, appliquée de la même façon à chaque texte.</p></section>
<div class="etroit preambule">
{COUV_HTML}
<h2>1. Découper</h2><p>Chaque texte de Conspiracy Watch est découpé en affirmations vérifiables : faits, dates, chiffres, citations, attributions, qualifications.</p>
<h2>2. Vérifier à la source</h2><p>Chaque affirmation est confrontée aux sources primaires : décisions de justice, textes originaux, documents officiels, enregistrements. Une source n'est retenue que si elle a été lue.</p>
<p><b>Affirmations scientifiques.</b> Une affirmation scientifique est jugée d'après ce que l'on savait à la date du texte. Ce qui a changé depuis (origine du virus, étude retirée par une revue, relaxe prononcée plus tard) est signalé à part et n'est pas compté comme une erreur de Conspiracy Watch.</p>
<p><b>Appréciations.</b> Nous ne reprochons pas à Conspiracy Watch ses mots d'appréciation (« cinglante », « proche de », « très actif ») quand aucun fait ne permet de les trancher : seul un fait vérifiable peut fonder un constat. Après un signalement de lecteur, nous avons relu le 28 novembre 2026 les 209 constats concernés : 20 ont été retirés et 36 reformulés pour s'en tenir au fait.</p>
<p><b>Contrôles de solidité.</b> Le même jour, chaque constat grave a été soumis à une contre-expertise qui cherchait la meilleure défense de Conspiracy Watch : 2 ont été retirés et 2 ramenés à « moyen », faute de base établie. Les 325 constats qui ne s'appuyaient que sur une source secondaire (Wikipédia, extrait de moteur de recherche) ont été confrontés à une source primaire : 194 ont été renforcés, 16 retirés parce que Conspiracy Watch avait raison. Les 504 procédés d'interprétation (amalgame, qualification non démontrée, intention prêtée, généralisation) ont été relus contre le texte et les faits : 22 ont été retirés parce que le texte de Conspiracy Watch ou un fait les contredisait, 56 reformulés.</p>
<h2>3. Qualifier</h2>
<table><tbody>
<tr><td><strong>Exact</strong></td><td>Conforme aux sources.</td></tr>
<tr><td><strong>Erreur</strong></td><td>Contredit par les sources.</td></tr>
<tr><td><strong>Source contraire</strong></td><td>La source citée par Conspiracy Watch dit l'inverse du texte.</td></tr><tr><td><strong>Source qui ne dit pas cela</strong></td><td>La source citée dit autre chose (plus étroit, plus prudent, sur une autre personne), sans dire l'inverse.</td></tr>
<tr><td><strong>Citation tronquée</strong></td><td>Citation coupée, infléchie ou sortie de son contexte d'une façon qui en change le sens.</td></tr>
<tr><td><strong>Périmé</strong></td><td>Exact à la publication, devenu faux depuis, sans mise à jour.</td></tr>
<tr><td><strong>Incomplet</strong></td><td>Omet un élément qui change la lecture.</td></tr>
<tr><td><strong>Non étayé</strong></td><td>Affirmé sans source, et introuvable ailleurs.</td></tr>
<tr><td><strong>Lien mort</strong></td><td>La preuve citée a disparu.</td></tr>
<tr><td><strong>Invérifiable / inaccessible</strong></td><td>Impossible à trancher : aucune faute n'est imputée à Conspiracy Watch.</td></tr>
</tbody></table>
<p>Chaque problème reçoit une gravité : <strong>grave</strong> (la personne visée est atteinte ou le sens est inversé), <strong>moyenne</strong> (erreur qui change la lecture), <strong>mineure</strong> (détail).</p>
<h2>4. Relever les procédés</h2><p>À part des erreurs, nous relevons les procédés : amalgames par association, intentions prêtées, omissions d'éléments favorables, qualifications non démontrées. Ils ne sont pas comptés comme des erreurs et ne sont publiés qu'après une seconde lecture contradictoire, chargée d'essayer de les réfuter : sur {nb(PROC_RELEVES)} procédés relevés, {nb(len(PROC_PUB))} ont été confirmés. {UN_SUR_TROIS[0].upper() + UN_SUR_TROIS[1:]} en contient au moins un ; c'est un minimum, car la première lecture ne les cherchait pas de façon systématique.</p>
<h2 id="sources-maison">5. Repérer les sources maison</h2><p>Pour chaque texte, nous comptons les liens qui servent de preuve et nous relevons ceux qui renvoient à Conspiracy Watch ou à son entourage : ses propres articles, les tweets de Conspiracy Watch et de ses membres, Franc-Tireur, où Rudy Reichstadt est chroniqueur, Complorama, coproduit avec franceinfo, et la Fondation Jean-Jaurès, partenaire de ses sondages. Les liens vers les fiches (noms propres), les mots-clés, les « à lire aussi », les plateformes de podcast et les captures d'écran hébergées par Conspiracy Watch ne sont pas comptés. Un encadré « Sources maison » apparaît quand plus de la moitié des preuves sont maison, quand aucune source extérieure n'est citée, ou quand le texte s'appuie sur l'entourage de Conspiracy Watch. Citer ses propres articles est normal : ce qui compte, c'est qu'une affirmation ne repose sur rien d'autre que cet écosystème. Quand c'est le cas, nous le signalons sous le constat.</p>
<h2>6. Confirmer deux fois</h2><p>La vérification est faite par des agents d'intelligence artificielle, sous un <a href="https://github.com/CedHaurus/conspiracy-debunk/tree/main/protocole">protocole écrit et public</a>. Chaque problème relevé est repris par une seconde lecture contradictoire : un autre agent, qui dispose du constat et des preuves du premier, cherche d'abord à donner raison à Conspiracy Watch et ne confirme que sur preuve lue. Seuls les problèmes confirmés deux fois sont publiés. Les chiffres globaux (contradictoire, liens d'intérêt) sont, eux, mesurés en double lecture à l'aveugle : sur un échantillon tiré au sort, un second agent refait l'évaluation sans connaître la première ; chaque constat grave passe en plus par une contre-expertise où un agent joue l'avocat de Conspiracy Watch. Les règles sont fixées, et la publication décidée, par l'éditeur. L'éditeur ne relit pas chaque constat un par un : il relit lui-même les cas sensibles (décisions de justice, vidéos, livres) et chaque constat qui lui est signalé. Chaque constat est rédigé dans une phrase de publication qui dit précisément ce qui est reproché. Un constat <strong>établi</strong> repose sur la source de référence elle-même ; un constat signalé « source secondaire » repose sur une source de rang inférieur (presse, encyclopédie), faute d'avoir pu lire la source de référence. Nous n'avons pas sollicité Conspiracy Watch fiche par fiche : nous lui avons adressé <a href="/questions/">une seule demande</a>, qui couvre l'ensemble de nos constats. Sa réponse sera publiée en entier. Chaque fiche permet aussi de nous écrire pour ajouter ou rectifier une information.</p>
<h2>7. Nous corriger</h2><p>Nous pouvons nous tromper. Chaque correction est datée et visible sur la fiche concernée. Le code du site et le protocole de vérification sont publics sur <a href="https://github.com/CedHaurus/conspiracy-debunk">GitHub</a>.</p>
<h2 id="contradictoire">Le contradictoire</h2><p>Nous relevons que, dans 82 % de ses textes, Conspiracy Watch ne sollicite ni ne cite la personne dont il parle. Nous ne sollicitons pas Conspiracy Watch constat par constat : nous lui avons adressé une seule lettre de questions, le 27 novembre 2026, qui couvre l'ensemble de nos constats (<a href="/questions/">la lettre et son suivi</a>). Les deux situations ne sont pas les mêmes.</p>
<p>Conspiracy Watch porte sur des personnes des jugements (« complotiste », « antisémite », « négationniste ») qui peuvent les atteindre dans leur vie professionnelle et personnelle. Leur version des faits n'est pas publique : on ne la connaît qu'en la leur demandant. Nos constats, eux, portent sur des textes publiés et sur des sources publiées. Chacun donne la phrase exacte, le lien vers le passage sur le site de Conspiracy Watch et la source qui la contredit : n'importe qui, Conspiracy Watch le premier, peut le contrôler et le contester. Nous ne qualifions pas les auteurs et ne leur prêtons aucune intention.</p>
<p>Conspiracy Watch peut répondre à tout moment, sur l'ensemble ou sur un seul constat : sa réponse sera publiée en entier, et un constat contesté à raison est corrigé ou retiré, avec sa date (<a href="/mentions-legales/#droit-de-reponse">droit de réponse</a>). Les corrections qu'il a faites depuis notre relevé sont suivies une par une, avec leur chronologie, et portées à son crédit (<a href="/modifications/suivi/">suivi des modifications</a>).</p>
<h2 id="historique-chiffres">Historique des chiffres</h2><p>Les pourcentages de l'accueil forment une édition datée. Ils ne bougent pas entre deux éditions, même quand nous vérifions de nouveaux textes entre-temps : seuls les compteurs (textes vérifiés, constats) avancent en temps réel. Chaque nouvelle édition est inscrite ici, avec l'ancienne valeur, la nouvelle et la raison du changement, y compris quand le changement va dans le sens de Conspiracy Watch.</p>
<p><b>Édition en vigueur : {date_fr(ED['date'])}</b>, sur {nb(ED['textes'])} textes vérifiés. {NOTE_DATATION}</p>
{"".join(f'<h3>Édition du {date_fr(d_)}</h3>' + (f'<p>Valeurs précédentes : celles de l\'accueil le 28/11/2026 au matin, <a href="{HISTORIQUE_WAYBACK}" rel="nofollow noopener">conservées par la Wayback Machine</a> (copie de 11 h 04 UTC).</p>' if d_ == "2026-11-28" else "") + f'<div class="tableau-defile"><table class="tableau"><thead><tr><th>Chiffre</th><th>{av_}</th><th>Édition du {date_fr(d_)}</th><th>Pourquoi</th></tr></thead><tbody>' + "".join(f"<tr><td>{a}</td><td>{b}</td><td><b>{c}</b></td><td>{d}</td></tr>" for a, b, c, d in L_) + "</tbody></table></div>" for d_, av_, L_ in HISTORIQUE_EDITIONS)}
<h2>Ce que nous comptons</h2><p>Les pourcentages « problématiques » sont calculés sur les affirmations tranchées, sans les invérifiables. Les erreurs au sens strict regroupent : erreur, source contraire et citation tronquée.</p>
<p><b>Sur quelles affirmations.</b> Nous ne relevons pas toutes les phrases d'un texte : nous retenons les affirmations vérifiables à enjeu, par ordre de priorité (justice, qualifications visant une personne, citations, chiffres, fonctions et dates), dans la limite de 25 par fiche et 15 par article. Nos taux décrivent donc ces affirmations à enjeu, celles qui engagent le plus Conspiracy Watch. Ils ne sont pas une estimation du taux d'erreur de toutes les phrases qu'il publie. Vérifier 100 % des textes d'une période ne veut pas dire avoir vérifié 100 % de leurs phrases.</p>
<p><b>Trois situations distinctes.</b> Une affirmation contredite par une source de meilleur rang est une <b>erreur</b>. Une affirmation pour laquelle Conspiracy Watch ne donne aucune source et pour laquelle nous n'en avons trouvé aucune, après plusieurs recherches notées, est <b>non étayée</b> : ce n'est pas la preuve qu'elle est fausse. Une affirmation dont nous n'avons pas pu lire ou retrouver la source est <b>invérifiable</b> ou <b>inaccessible</b> : elle n'est comptée ni comme exacte ni comme problématique. Un reproche infirmé en seconde lecture redevient une affirmation exacte et reste dans le calcul.</p>
{_bloc_concordance()}
</div>"""
methode = methode.replace("<h2>Ce que nous comptons</h2>", """<h2>Preuves et archives</h2><p>Chaque page de Conspiracy Watch vérifiée est conservée en copie complète et datée. Chaque passage en cause est capturé et surligné. Les empreintes SHA-256 de tous ces fichiers forment un manifeste, horodaté par <a href="https://opentimestamps.org">OpenTimestamps</a> dans la chaîne Bitcoin : n'importe qui peut vérifier qu'ils existaient à cette date et n'ont pas changé depuis. Voir <a href="/preuves/">les preuves</a>.</p><h2>Ce que nous comptons</h2>""")
from collections import Counter as _C
_cm = _C(m["type"] for m in MODIFS)
_sig = [m for m in MODIFS if m["type"] == "signature effacée"]
_ext = [m for m in MODIFS if m["type"] == "extrait complété"]
_cw = [m for m in MODIFS if m["type"] in ("ajout CW", "retrait CW") and not m.get("en_faveur_de_cw")]
_fav = [m for m in MODIFS if m.get("en_faveur_de_cw")]
_sup = [m for m in MODIFS if m["type"] == "suppression sans mention"]
_autres = [m for m in MODIFS if m not in _sig + _ext + _cw + _fav + _sup]
def _grp(titre, intro, L):
    return f'<h2>{titre} <span class="nb-grp">({len(L)})</span></h2><p class="sous-procedes">{intro}</p>' + "".join(bloc_modif(m, True) for m in L) if L else ""
def _suivi_liste():
    L = sorted([t for t in fiches if t["id"] in SUIVI], key=lambda t: max(SUIVI[t["id"]]["modifs"]), reverse=True)
    if not L: return ""
    li = "".join(f'<li><a href="{lien(t)}">{e(t["titre"])}</a> : modifié le {dh_fr(max(SUIVI[t["id"]]["modifs"]))}{", en ligne depuis le " + date_fr(SUIVI[t["id"]]["date"][:10]) if SUIVI[t["id"]].get("date") else ""}.</li>' for t in L)
    return f'<h2>Suivi depuis notre vérification <span class="nb-grp">({len(L)})</span></h2><p class="sous-procedes">Textes vérifiés que Conspiracy Watch a modifiés depuis notre relevé du 25/11/2026. Nous relisons la nouvelle version et nous conservons une copie datée de chaque page. Les changements de forme seule ne sont pas listés ici : une date de modification sans changement du texte, ou le remplacement d\'un lecteur vidéo. Nous les relevons aussi, <a href="/modifications/forme/">sur une page à part</a>.</p><ul class="procedes">{li}</ul>'
modifs = f"""<section class="une etroit"><p class="surtitre">Modifications</p><h1>Ce que Conspiracy Watch change sans le dire</h1>
<p class="chapo">Sur {nb(V_ARTICLES)} articles modifiés depuis leur publication, {nb(V_FOND_ART)} ont changé sur le fond. Dans trois cas sur quatre ({nb(V_NON_SIGN)} changements sur {nb(V_CHANG)}), rien ne le signale au lecteur.</p></section>
<div class="etroit">
  <div class="encadre"><p>Le plus souvent, c'est la signature d'un auteur extérieur qui a disparu : {len(_sig)} textes de journalistes ou de chercheurs sont aujourd'hui présentés sans leur auteur. En revanche, nous n'avons trouvé aucun cas où Conspiracy Watch aurait durci après coup une accusation de son propre fait sans le dire. Les ajouts d'accusations viennent des textes intégraux des sources citées.</p></div>
  <h2>Méthode</h2>
  <p>Nous avons comparé la page actuelle de chaque article gratuit avec ses anciennes copies conservées par la Wayback Machine, quand celles-ci différaient : {nb(V_ARTICLES)} articles. Chaque changement retenu a été confirmé par une seconde lecture contradictoire. Les {len(MODIFS)} constats ci-dessous sont ceux qui ont été confirmés, dont {len(_fav)} en faveur de Conspiracy Watch.</p>
  <p>Les textes modifiés depuis notre relevé du 25/11/2026, sur le fond comme sur la forme, sont suivis sur une page à part : <a href="/modifications/suivi/">ce que Conspiracy Watch a modifié depuis Conspiracy Debunk</a>.</p>
  <p><b>Limites.</b> Une modification faite avant la première copie de la Wayback Machine est invisible. Quand une copie est incomplète, un passage absent n'a jamais été compté comme un ajout. Les articles payants, dont la page actuelle est tronquée, ne sont pas couverts.</p>
  {_grp("Signatures d'auteurs extérieurs retirées", "Des textes repris de Rue89, du Monde, de Libération, de Slate ou du Figaro sont aujourd'hui présentés comme publiés par « La Rédaction » ou par le seul média, sans mention. L'hypothèse la plus probable est une perte lors d'une migration du site, plutôt qu'une appropriation volontaire. Mais pour le lecteur d'aujourd'hui, ces textes ne sont plus attribués à leur auteur.", _sig)}
  {_grp("Articles supprimés sans mention", "Articles que Conspiracy Watch a retirés de son site sans le signaler. Nos fiches restent en ligne, avec la copie de la version vérifiée.", _sup)}
  {_grp("Ajouts et retraits dans le texte de Conspiracy Watch", "Changements apportés par Conspiracy Watch à son propre texte, sans mention de mise à jour.", _cw)}
  {_grp("Extraits complétés par le texte intégral", "La page ne donnait qu'un extrait de la source, puis elle a été complétée par le texte entier, sans mention. Le texte ajouté vient de la source citée : ce n'est pas un durcissement par Conspiracy Watch. Le constat est retenu parce que ces passages mettent en cause des personnes nommées.", _ext)}
  {_grp("Autres modifications", "", _autres)}
  {_grp("En faveur de Conspiracy Watch", "Corrections ou ajouts qui vont dans le sens des personnes visées, ou qui sont signalés au lecteur. Sur les vingt-quatre corrections faites depuis notre relevé du 25/11/2026, dix-sept sont signalées dans le texte, dont trois du 30/11/2026 avec des excuses : sur Beatrice Rosen (<a href='/modifications/suivi/#A13808912'>détail</a>), sur la liste Forteresse Europe (<a href='/modifications/suivi/#A13811451'>détail</a>) et sur Abdullah Bozkurt (<a href='/modifications/suivi/#A13794044'>détail</a>). Pour ces deux dernières, la correction a d'abord été faite le matin sans aucune note, et la note n'a été ajoutée que l'après-midi ; pour Bozkurt, la légende de la capture n'a été corrigée qu'à ce moment-là. Huit autres sont signalées par une note datée, sans excuses : le 02/12/2026, sur Jean-Yves Le Gallou et Michel Barnier (<a href='/modifications/suivi/#A13811838'>détail</a>) et sur Olivier Rohaut (<a href='/modifications/suivi/#A13808385'>détail</a>) ; le 03/12/2026, sur Alice Walker (<a href='/modifications/suivi/#A13795509'>détail</a>) ; le 06/12/2026, sur Tariq Ramadan (<a href='/modifications/suivi/#A13813980'>détail</a>), sur Robert Ménard (<a href='/modifications/suivi/#A13782778'>détail</a>), sur Damien Viguier (<a href='/modifications/suivi/#N13777717'>détail</a>) et sur Louisa Ben Fakir (<a href='/modifications/suivi/#A13792719'>détail</a>) ; le 08/12/2026, sur la nationalité d'une victime de l'Hypercacher, dans l'article sur Francesca Albanese (<a href='/modifications/suivi/#A13814419'>détail</a>). Les deux corrections de la fiche Isabelle Coutant-Peyre (<a href='/modifications/suivi/#N13777934'>détail</a>), celle de la fiche Amandine Roy, le 01/12/2026 (<a href='/modifications/suivi/#N13808651'>détail</a>), celle de la fiche Komsomolskaïa Pravda, réécrite le 06/12/2026 (<a href='/modifications/suivi/#N13810627'>détail</a>), et les trois corrections de la fiche Juan Branco, réécrite le 13/12/2026 (<a href='/modifications/suivi/#N13809128'>détail</a>), ne sont signalées que par une nouvelle date de mise à jour. Sur les quatre changements plus anciens retrouvés grâce à la Wayback Machine, trois portent une mention de mise à jour datée (Linky, Amel Sakaou, affaire Reiss). Pour le quatrième (AJ+), la mention du 19/05/2019 ne signale que l'ajout de tweets de MEMRI, pas la réécriture de la description.", _fav)}
</div>"""
ecrire("/modifications/", page("/modifications/", "Ce que Conspiracy Watch change sans le dire · Conspiracy Debunk", f"{nb(V_NON_SIGN)} changements de fond sur {nb(V_CHANG)} ne sont pas signalés au lecteur : comparaison de {nb(V_ARTICLES)} articles avec leurs anciennes versions.", modifs))
# toutes les modifications de CW depuis notre relevé du 25/11/2026, fond et forme : scripts/suivi_depuis.py du projet
DEP = _pj("modifications-depuis.json") or {}
_txd = {t["id"]: t for t in fiches}
LIB_NAT = {"fond": "Fond", "typographie": "Typographie", "lecteur vidéo remplacé": "Lecteur vidéo remplacé", "date seule": "Date seule"}
def _titre_dep(r):
    t_ = _txd.get(r["id"])
    return (f'<h3 class="modif-titre">{e(r["titre"])}</h3>' + (f'<p class="modif-fiche"><a href="{lien(t_)}">Voir notre fiche sur ce texte →</a></p>' if t_ else '<p class="modif-fiche">Texte que nous n\'avons pas encore vérifié.</p>'))
def _sig_dep(r):
    if not r["mentions"]: return ""
    return "date" if all(re.fullmatch(r"\(?dernière mise à jour le [\d/]+\)?", m_.strip(), re.I) for m_ in r["mentions"]) else "note"
def court(t_, n_):
    return t_ if len(t_) <= n_ else t_[:n_].rsplit(" ", 1)[0] + " …"
def _phr(L, n=40):
    return "".join(f"<li>{e(s_)}</li>" for s_ in L[:n]) + (f"<li>… et {len(L) - n} autres phrases</li>" if len(L) > n else "")
def _bloc_dep(r):
    nat = r["nature"]; fond_ = nat == "fond"
    if fond_: sig = {"note": '<span class="badge ras">Note explicative</span>', "date": '<span class="badge moyenne">Date de mise à jour seulement</span>'}.get(_sig_dep(r), '<span class="badge moyenne">Sans mention</span>')
    else: sig = '<span class="badge neutre">Texte inchangé</span>' if nat != "typographie" else '<span class="badge neutre">Sens inchangé</span>'
    t_ = _txd.get(r["id"])
    quand = f'Modifié le {dh_fr(r["modifie"])}' + (f', en ligne depuis le {date_fr(r["date"][:10])}' if r.get("date") else "") + "."
    h_ = [f'<article class="affirmation modif" id="{e(r["id"])}"><div class="tete"><span class="badge neutre">{LIB_NAT.get(nat, e(nat))}</span>{sig}</div>{_titre_dep(r)}<p class="suivi-note">{quand}</p>']
    for c_ in r.get("corrections") or []:
        h_.append(f'<div class="constat"><h4>Ce qui est démontré</h4><p>{e(c_["formulation"])}</p></div>')
    if r["id"] in CORR_TID: h_.append(chrono(r["id"], r.get("lien", "")))
    if nat == "date seule":
        h_.append("<p>La page est identique, caractère pour caractère, à notre copie du 25/11/2026. Seule la date de modification a changé.</p>")
    elif nat == "lecteur vidéo remplacé":
        h_.append("<p>Un encart qui citait une vidéo TikTok de Conspiracy Watch, avec sa légende, est devenu un lecteur de la même vidéo. La légende disparaît de la page ; aucune phrase du texte ne change.</p>")
    elif nat == "typographie":
        h_.append("<p>Seule la typographie a changé (accents des capitales, apostrophes, guillemets) : le sens du texte est le même.</p>")
    if r.get("titre_avant"): h_.append(f'<p><b>Titre avant :</b> {e(r["titre_avant"])}</p>')
    if r.get("lien_avant"): h_.append(f'<p><b>Adresse avant :</b> {e(r["lien_avant"])}</p>')
    if r["mentions"]:
        h_.append("<p><b>Mention de Conspiracy Watch :</b></p>" + "".join(f"<blockquote>{e(m_)}</blockquote>" for m_ in r["mentions"]) + ("<p>Seule la date de mise à jour a changé : rien n'indique au lecteur ce qui a été modifié.</p>" if _sig_dep(r) == "date" else ""))
    elif fond_:
        h_.append("<p><b>Mention de Conspiracy Watch :</b> aucune. Rien n'indique au lecteur que le texte a changé.</p>")
    cs = r.get("constats") or []; tch = [c_ for c_ in cs if c_["touche"]]
    if not cs: h_.append("<p><b>Nos constats :</b> aucun constat publié sur ce texte.</p>")
    elif not tch: h_.append(f'<p><b>Nos constats :</b> {"aucun de nos " + str(len(cs)) + " constats n’est touché" if len(cs) > 1 else "notre constat n’est pas touché"}.</p>')
    else:
        # constat corrigé par CW (lot SUIVI) ; texte relu après la modification (seconde lecture d'un lot SV) : les autres restent valables
        _notes = {a_["id"]: (a_.get("note") or "") for a_ in aff_par.get(r["id"], [])}
        relu = bool(r.get("corrections")) or any("Seconde lecture SV" in n_ for n_ in _notes.values())
        n_c = sum(1 for c_ in tch if c_["id"] in CORRIGE); n_r = len(tch) - n_c
        if relu:
            suite = (f" : {n_c} corrigé{'s' if n_c > 1 else ''} par Conspiracy Watch (démontré ci-dessus)" if n_c else "") + \
                    ((" ; " if n_c else " : ") + f"{n_r} toujours valable{'s' if n_r > 1 else ''} après relecture de la nouvelle version" if n_r else "")
        else:
            suite = " ; nous relisons la nouvelle version, et nos constats portent sur celle du 25/11/2026"
        h_.append(f'<p><b>Nos constats :</b> {len(tch)} sur {len(cs)} {"porte" if len(tch) == 1 else "portent"} sur un passage modifié{suite}.</p><ul class="sources">' + "".join(f'<li>{badge_gravite(c_["gravite"])}{" <span class=\"badge ras\">Corrigé par CW</span>" if c_["id"] in CORRIGE else ""} « {e(court(c_["extrait"] or "", 220))} »</li>' for c_ in tch) + "</ul>")
    _ret = [a_ for a_ in aff_par.get(r["id"], []) if a_.get("confirmation") == "infirmé en seconde lecture" and "Seconde lecture SV" in (a_.get("note") or "")]
    for a_ in _ret:
        h_.append(f'<div class="constat"><h4>Constat retiré après relecture</h4><p>Nous avions relevé : « {e(court(a_["extrait"] or "", 200))} ». Conspiracy Watch avait raison : {e(a_["ce_qui_est_vrai"] or "")}</p></div>')
    if r["retire"] or r["ajoute"]:
        h_.append(f'<details><summary>Le détail : {len(r["retire"])} phrase{"s" if len(r["retire"]) > 1 else ""} retirée{"s" if len(r["retire"]) > 1 else ""}, {len(r["ajoute"])} ajoutée{"s" if len(r["ajoute"]) > 1 else ""}</summary>'
                  + (f'<p><b>Retiré :</b></p><ul>{_phr(r["retire"])}</ul>' if r["retire"] else "") + (f'<p><b>Ajouté :</b></p><ul>{_phr(r["ajoute"])}</ul>' if r["ajoute"] else "") + "</details>")
    h_.append(f'<ul class="sources"><li><a href="{e(r["lien"])}" rel="nofollow noopener">Page actuelle sur conspiracywatch.info</a></li></ul></article>')
    return "\n".join(h_)
_dt = DEP.get("textes") or []
_df = [r for r in _dt if r["nature"] == "fond"]
_dfn = [r for r in _df if _sig_dep(r) == "note"]; _dfd = [r for r in _df if _sig_dep(r) == "date"]; _dfa = [r for r in _df if not r["mentions"]]
_dforme = [r for r in _dt if r["nature"] != "fond"]
_pd = DEP.get("passage", "")
_empd = "".join(f'<li><code>{e(f_)}</code> : <code>{h_[:16]}…</code></li>' for f_, h_ in sorted((DEP.get("empreintes") or {}).items()) if "-content-" in f_)
_nid = sum(1 for f_ in (DEP.get("empreintes") or {}) if "-id-" in f_)
def _liste_simple(L, champ_date="modifie", txt="modifié le"):
    return "<ul class=\"procedes\">" + "".join(f'<li><a href="{lien(_txd[r["id"]]) if r["id"] in _txd else e(r["lien"])}">{e(r["titre"])}</a>{(" : " + txt + " " + dh_fr(r[champ_date]) + ".") if r.get(champ_date) else ("" if r["titre"].rstrip()[-1:] in "!?." else ".")}</li>' for r in L) + "</ul>"
suivi_p = f"""<section class="une etroit"><p class="surtitre">Modifications</p><h1>Ce que Conspiracy Watch a modifié depuis Conspiracy Debunk</h1>
<p class="chapo">Depuis notre relevé du 25/11/2026, deux jours avant la mise en ligne de ce site, Conspiracy Watch a modifié {len(_dt)} de ses textes : {len(_df)} sur le fond et {len(_dforme)} sur la forme seulement. Sur les {len(_df)} changements de fond, {len(_dfn)} portent une note qui explique la modification, {len(_dfd)} seulement une nouvelle date de mise à jour, et {len(_dfa)} aucune mention. Un texte a été supprimé.</p></section>
<div class="etroit">
  <div class="encadre"><p>Pour chaque texte : ce qui a changé, si Conspiracy Watch le signale, et si nos constats sont concernés. Quand une correction porte sur un de nos constats et qu'elle a été confirmée par une seconde lecture, elle est donnée sous « Ce qui est démontré ». Le détail des phrases retirées et ajoutées est déplié sous chaque texte.</p></div>
  <h2>Textes modifiés <span class="nb-grp">({len(_dt)})</span></h2>
  {"".join(_bloc_dep(r) for r in _dt) if _dt else "<p>Aucune modification relevée.</p>"}
  {('<h2>Textes supprimés <span class="nb-grp">(' + str(len(DEP.get("supprimes") or [])) + ')</span></h2><p class="sous-procedes">Présents dans notre copie du 25/11/2026, ils ne sont plus en ligne.</p>' + _liste_simple(DEP["supprimes"])) if DEP.get("supprimes") else ""}
  {('<h2>Publiés après notre relevé <span class="nb-grp">(' + str(len(DEP.get("nouveaux") or [])) + ')</span></h2><p class="sous-procedes">Ces textes n’existaient pas le 25/11/2026 : leurs retouches éventuelles ne sont pas comptées. Leur vérification est sur la page <a href="/nouveaux/">Nouveaux textes</a>.</p>' + _liste_simple(DEP["nouveaux"], "date", "publié le")) if DEP.get("nouveaux") else ""}
  <h2>Méthode et preuves</h2>
  <p>Relevé {("du " + dh_fr(_pd)) if _pd else ""} : tous les articles et toutes les notices dont la date de modification est postérieure au 25/11/2026 à 0 h, lus par l’API publique du site de Conspiracy Watch, puis comparés à notre copie du 25/11/2026. Les encarts de vidéos TikTok sont mis à part pour ne pas confondre un changement de lecteur avec un changement du texte. Un constat est dit concerné quand son passage a été retiré ou réécrit ; ce repérage est automatique, et chaque correction démontrée a eu une seconde lecture.</p>
  <p>{len(DEP.get("modifies_avant_releve") or [])} textes modifiés le 25/11/2026 sont identiques à notre copie : la modification est antérieure à notre relevé, ils ne sont pas comptés.</p>
  <p>Les réponses de l’API sont conservées telles quelles. Empreintes SHA-256 des textes modifiés :</p>
  <ul>{_empd}</ul>
  <p>Les {_nid} listes d’identifiants qui servent à repérer les textes supprimés sont conservées et horodatées de la même façon.</p>
  <p>Comme les autres copies de pages, elles ne sont pas publiées, mais elles sont communiquées sur demande motivée (voir <a href="/preuves/">Preuves et archives</a>). Les modifications plus anciennes, retrouvées grâce à la Wayback Machine, sont sur la page <a href="/modifications/">Modifications</a>.</p>
</div>"""
ecrire("/modifications/suivi/", page("/modifications/suivi/", "Ce que Conspiracy Watch a modifié depuis Conspiracy Debunk · Conspiracy Debunk", f"{len(_dt)} textes modifiés par Conspiracy Watch depuis le 25/11/2026, fond et forme : ce qui a changé, ce qui est signalé, ce qui est démontré.", suivi_p))
# ---------------------------------------------------------------- textes publiés après notre copie du 25/11/2026 (décision du 14/12/2026)
_NV = sorted((t for t in verifies_tous if t["id"] in NOUVEAUX_IDS), key=lambda t: (t["date"] or "", t["id"]), reverse=True)
_nv_attente = [r for r in (DEP.get("nouveaux") or []) if r["id"] not in {t["id"] for t in _NV}]
_nv_A = [a for a in affs_tous if a["texte_id"] in NOUVEAUX_IDS]; _nv_P = [a for a in _nv_A if a["pub"]]
_nv_proc = [p for p in procs_tous if p["texte_id"] in NOUVEAUX_IDS and p.get("publiable") == "oui"]
_nv_mg = sum(1 for a in _nv_P if a["gravite"] in ("grave", "moyenne"))
def _nv_ligne(t):
    P_ = pubs(t["id"]); A_ = aff_par.get(t["id"], []); pr_ = [p for p in proc_par.get(t["id"], []) if p.get("publiable") == "oui"]
    g_ = sum(1 for a in P_ if a["gravite"] == "grave"); m_ = sum(1 for a in P_ if a["gravite"] == "moyenne")
    dont_ = " et ".join(x for x in ((f"{g_} grave{'s' if g_ > 1 else ''}" if g_ else ""), (f"{m_} moyen{'s' if m_ > 1 else ''}" if m_ else "")) if x)
    bilan_ = (f"{_pl(len(P_), 'problème')} confirmé{'s' if len(P_) > 1 else ''}" + (f", dont {dont_}" if dont_ else "")) if P_ else "aucun problème confirmé"
    tete_ = f'<p class="suivi-note">{e(P_[0]["formulation_publication"])}</p>' if P_ and P_[0]["gravite"] in ("grave", "moyenne") and P_[0].get("formulation_publication") else ""
    return (f'<article class="affirmation modif" id="{e(t["id"])}"><div class="tete"><span class="badge neutre">{e(t["genre"])}</span>{badge_gravite(P_[0]["gravite"]) if P_ else ""}</div>'
            f'<h3><a href="{lien(t)}">{e(t["titre"])}</a></h3><p class="suivi-note">Publié par Conspiracy Watch le {date_fr(t["date"])} · {_pl(len(A_), "affirmation")} vérifiée{"s" if len(A_) > 1 else ""} : {bilan_}'
            f'{(" · " + _pl(len(pr_), "procédé") + " confirmé" + ("s" if len(pr_) > 1 else "")) if pr_ else ""}.</p>{tete_}</article>')
nouveaux_p = f"""<section class="une etroit"><p class="surtitre">Suivi</p><h1>Les nouveaux textes de Conspiracy Watch, vérifiés</h1>
<p class="chapo">Notre analyse complète porte sur la copie du site de Conspiracy Watch faite le 25/11/2026. Depuis, chaque texte qu’il publie est vérifié à son tour, selon le même protocole : {nb(len(_NV))} textes à ce jour, {nb(len(_nv_A))} affirmations vérifiées, {nb(len(_nv_P))} problèmes confirmés, dont {nb(_nv_mg)} {"graves ou moyens" if any(a["gravite"] == "grave" for a in _nv_P) else "moyens"}, et {nb(len(_nv_proc))} procédés rhétoriques confirmés.</p></section>
<div class="etroit">
  <div class="encadre"><p>Ces textes ne comptent pas dans les chiffres globaux du site, qui restent ceux du corpus du 25/11/2026 : ainsi, les pourcentages publiés ne changent pas à chaque nouvel article. Chaque texte a sa fiche, avec les mêmes étapes que les autres : vérification, seconde lecture contradictoire de chaque problème, contre-expertise des constats graves, relecture contradictoire des procédés.</p></div>
  <h2>Textes vérifiés <span class="nb-grp">({len(_NV)})</span></h2>
  {"".join(_nv_ligne(t) for t in _NV) if _NV else "<p>Aucun texte pour l’instant.</p>"}
  {('<h2>En cours de vérification <span class="nb-grp">(' + str(len(_nv_attente)) + ')</span></h2><p class="sous-procedes">Publiés par Conspiracy Watch depuis le 25/11/2026 et relevés par notre suivi, pas encore vérifiés.</p>' + _liste_simple(_nv_attente, "date", "publié le")) if _nv_attente else ""}
  <h2>Méthode et preuves</h2>
  <p>Les nouveaux textes sont relevés par l’API publique du site de Conspiracy Watch : tous les articles et toutes les notices publiés après le 25/11/2026. La réponse de l’API et la page publique sont conservées telles quelles, avec leur empreinte SHA-256, le jour du relevé. Le texte vérifié est la version en ligne ce jour-là ; s’il est modifié ensuite, la modification est suivie comme pour les autres textes (<a href="/modifications/suivi/">Suivi des modifications</a>). La méthode est détaillée sur la page <a href="/methode/">Méthode</a>.</p>
</div>"""
ecrire("/nouveaux/", page("/nouveaux/", "Les nouveaux textes de Conspiracy Watch, vérifiés · Conspiracy Debunk", f"{len(_NV)} textes publiés par Conspiracy Watch depuis le 25/11/2026, vérifiés selon le même protocole : {len(_nv_P)} problèmes confirmés, {len(_nv_proc)} procédés.", nouveaux_p, actif="/nouveaux/"))
ecrire("/modifications/forme/", '<!doctype html><html lang="fr"><head><meta charset="utf-8"><meta name="robots" content="noindex"><link rel="canonical" href="' + SITE + '/modifications/suivi/"><meta http-equiv="refresh" content="0; url=/modifications/suivi/"><title>Page déplacée</title></head><body><p>Cette page a été remplacée par <a href="/modifications/suivi/">Ce que Conspiracy Watch a modifié depuis Conspiracy Debunk</a>.</p></body></html>')
# ---------------------------------------------------------------- la presse
if PRESSE_CH:
    _K = PRESSE_CH; _tx = {t["id"]: t for t in fiches}; _ad = {a["id"]: a for a in affs}
    def _fiche_de(aid_):
        a_ = _ad.get(int(aid_)); t_ = _tx.get(a_["texte_id"]) if a_ else None
        return f'<a href="{lien(t_)}">{e(t_["titre"])}</a>' if t_ else ""
    _NOMS = {"lexpress.fr": "L'Express", "lemonde.fr": "Le Monde", "franceinfo.fr": "franceinfo", "lefigaro.fr": "Le Figaro", "ladepeche.fr": "La Dépêche",
             "radiofrance.fr": "Radio France", "20minutes.fr": "20 Minutes", "lepoint.fr": "Le Point", "leparisien.fr": "Le Parisien", "tf1info.fr": "TF1 Info",
             "causeur.fr": "Causeur", "bfmtv.com": "BFMTV", "la-croix.com": "La Croix", "france24.com": "France 24", "theconversation.com": "The Conversation"}
    _medias = ", ".join(f"{_NOMS.get(m_, m_)} ({n_})" for m_, n_ in _K["par_media"][:12])
    _LT = {"expert": "Rudy Reichstadt ou un membre de CW interrogé comme expert", "texte_cw": "Reprise d'un texte de CW (enquête, fiche, article)",
           "passage": "Mention en passant", "sondage": "Sondage Ifop / Fondation Jean-Jaurès / CW", "sur_cw": "Article sur CW lui-même",
           "tribune_cw": "Tribune signée par un membre de CW", "autre": "Autre"}
    _types = "".join(f"<tr><td>{_LT.get(k_, k_)}</td><td>{n_}</td><td>{round(100 * n_ / _K['articles'])}&nbsp;%</td></tr>" for k_, n_ in _K["par_type"].items())
    _reps = "".join(f"""<article class="affirmation"><div class="tete"><span class="badge {'moyenne' if r_['reprend'] == 'oui' else 'neutre'}">Repris{'' if r_['reprend'] == 'oui' else ' en partie'}</span></div>
  <p><b>{", ".join(_art_presse(x) for x in r_["articles"])}</b></p><p>{e(r_["explication"])}</p>
  <p class="sous-procedes">Notre constat : {" ; ".join(f for f in dict.fromkeys(_fiche_de(c_) for c_ in r_["constats"]) if f) or "fiche en cours de publication"}</p></article>""" for r_ in PRESSE_REP)
    _bous = "".join(f"""<li>{(f'<a href="{lien(_tx[tid_])}">{e(_tx[tid_]["titre"])}</a> : ') if tid_ in _tx else ''}{e(x["explication"])} <a href="{e(x["source_url"])}" rel="noopener">Source citée</a>.</li>""" for tid_, L_ in PRESSE_BOU.items() for x in L_)
    _U = _K["boucles_usage"]
    presse = f"""<section class="une etroit"><p class="surtitre">Presse</p><h1>Conspiracy Watch et la presse</h1>
<p class="chapo">Nous avons lu {nb(_K["articles"])} articles de presse française qui citent Conspiracy Watch. La presse le cite presque toujours avec un « selon Conspiracy Watch », mais elle ne le discute presque jamais. Elle reprend rarement ses erreurs : {_K["reprises_distinctes"]} reprises, dans {_K["articles_reprise"]} articles.</p></section>
<div class="etroit">
  <div class="encadre"><p><b>Ce que montre l'étude.</b> Les médias citent surtout Conspiracy Watch pour son statut d'expert, bien plus que pour ses faits. Ils le présentent {_K["observatoire"]} fois comme un « observatoire », le nom qu'il se donne lui-même, et nous n'en avons trouvé aucun qui le qualifie de site militant ou engagé. Sur {_K["texte_cw"]} articles qui reprennent un de ses textes, {_K["texte_cw_discutees"]} seulement le confrontent à un autre avis. En retour, Conspiracy Watch cite {_K["boucles"]} de ces articles. C'est surtout pour se faire valoir, mais dans {_U["preuve_circulaire"]} cas, il les présente comme une preuve extérieure alors qu'ils ne font que le reprendre.</p></div>
  <h2>Méthode</h2>
  <p>Deux sources, consultées le 28/11/2026 :</p>
  <ul class="procedes"><li>l'index ouvert de Media Cloud et d'Internet Archive, qui ne couvre en pratique que 2022-2026 ;</li><li>les moteurs de recherche internes de 18 médias, dont 10 ont rendu des résultats utiles.</li></ul>
  <p>Les recherches portaient sur « Conspiracy Watch », « Rudy Reichstadt » et « Observatoire du conspirationnisme ». Chaque article a été ouvert, et la mention a été confirmée dans le texte. Les « à lire aussi », les pages de liens et les homonymes ont été écartés. Le type de citation et la façon de présenter Conspiracy Watch ont été classés par lecture. Chaque reprise d'erreur a eu une seconde lecture, qui met le passage de presse en regard de notre constat.</p>
  <p><b>Limites.</b> Ce n'est pas un décompte exhaustif. Certains moteurs rendent très peu de résultats, et Libération, Le Point, Les Échos, Ouest-France, le JDD, Slate, La Voix du Nord et l'AFP ne se laissent pas consulter automatiquement. Derrière un mur payant, nous n'avons parfois lu que le début de l'article : une reprise a pu nous échapper, ce qui joue en faveur de la presse. Pour un décompte complet depuis 2007, il faut une base de presse comme Europresse.</p>
  <h2>Qui cite Conspiracy Watch</h2>
  <p>{nb(_K["par_categorie"].get("presse nationale", 0))} articles de presse nationale, {nb(_K["par_categorie"].get("audiovisuel", 0))} de l'audiovisuel, {nb(_K["par_categorie"].get("presse régionale", 0))} de presse régionale. Les plus présents : {_medias}. Ce classement reflète d'abord ce que les moteurs de recherche laissent voir.</p>
  <details class="tableau" open><summary>Comment Conspiracy Watch est cité</summary><table><thead><tr><th>Type de citation</th><th>Articles</th><th>Part</th></tr></thead><tbody>{_types}</tbody></table></details>
  <h2>« Selon Conspiracy Watch », sans recul</h2>
  <p>Sur {_K["texte_cw"]} articles qui reprennent un texte de Conspiracy Watch, {_K["texte_cw_attribuees"]} disent d'où vient l'information, {_K["texte_cw_discutees"]} la confrontent à un autre avis ou à la réponse de la personne visée, {_K["texte_cw_critique"]} la critique, et {_K["texte_cw_fait"]} la donne comme un fait sans dire d'où elle vient. Attribuer une information n'est pas la vérifier : la presse cite Conspiracy Watch, elle ne le discute pas.</p>
  <p>Pour le désigner, la presse écrit {_K["observatoire"]} fois « l'Observatoire du conspirationnisme » ou « l'observatoire du complotisme », et {_K["specialise"]} fois « site spécialisé ». Cela donne au lecteur l'image d'un organisme neutre. Parmi les qualificatifs relevés, aucun ne le présente comme un site militant ou engagé.</p>
  <h2 id="reprises">Les erreurs reprises par la presse <span class="nb-grp">({_K["reprises_distinctes"]})</span></h2>
  <p class="sous-procedes">{_K["touchent_constat"]} articles citent un texte de Conspiracy Watch qui contient au moins un de nos constats. Dans {_K["articles_reprise"]} d'entre eux, la presse reprend le point précis du constat. Les erreurs de Conspiracy Watch passent donc peu dans la presse, comme dans Wikipédia. Aucune reprise ne porte sur un constat grave. Plusieurs fois, c'est l'inverse : la presse était la source de Conspiracy Watch.</p>
  {_reps}
  <h2 id="boucle">La boucle : quand Conspiracy Watch se cite à travers la presse</h2>
  <p>Les textes de Conspiracy Watch contiennent {nb(_K["liens_cw_vers_presse"])} liens vers la presse française. {_K["boucles"]} des {nb(_K["articles"])} articles qui citent Conspiracy Watch sont cités en retour par lui. Nous avons lu chacun de ces liens dans son contexte :</p>
  <details class="tableau" open><summary>L'usage que Conspiracy Watch fait de ces {_K["boucles"]} articles</summary><table><thead><tr><th>Usage</th><th>Articles</th></tr></thead><tbody>
  <tr><td>Autopromotion : interview, tribune ou émission d'un membre de Conspiracy Watch, dont {_K["complorama"]} épisodes de Complorama (franceinfo)</td><td>{_U["autopromotion"]}</td></tr>
  <tr><td>Signalement dans une revue de presse</td><td>{_U["revue"]}</td></tr><tr><td>Lecture complémentaire</td><td>{_U["lecture"]}</td></tr>
  <tr><td>Preuve tirée d'une information propre à l'article</td><td>{_U["preuve_propre"]}</td></tr>
  <tr><td><b>Preuve circulaire</b> : l'article ne fait que reprendre Conspiracy Watch, ou c'est son directeur qui y parle</td><td><b>{_U["preuve_circulaire"]}</b></td></tr></tbody></table></details>
  <p>Pour l'essentiel, cette boucle relève de l'autopromotion, ce qui est banal pour un média. La preuve circulaire est rare, mais elle existe : {_K["liens_circulaires"]} liens. Dans {_K["liens_circulaires_non_signales"]} d'entre eux, Conspiracy Watch ne dit pas au lecteur que la source citée, c'est lui-même. Ce ne sont pas des erreurs de fait. Mais une affirmation de Conspiracy Watch prend ainsi l'apparence d'une confirmation par la presse.</p>
  <ul class="procedes">{_bous}</ul>
</div>"""
    ecrire("/presse/", page("/presse/", "Conspiracy Watch et la presse · Conspiracy Debunk", f"{nb(_K['articles'])} articles de presse qui citent Conspiracy Watch : « selon CW », presque jamais discuté ; {_K['reprises_distinctes']} erreurs reprises ; {_U['preuve_circulaire']} cas où CW se cite lui-même à travers la presse.", presse, actif="/presse/"))
# ---------------------------------------------------------------- les règles de CW
_eng = os.path.join(PROJET, "consolidation", "regles", "engagements.json")
ENG = json.load(open(_eng, encoding="utf-8")) if os.path.exists(_eng) else []
for i_, x_ in enumerate(ENG, 1): x_["n"] = i_
pct_exact = pct(cv["exact"], n_aff)
MAJ_ENG = {  # chiffres recalculés depuis le registre, pour rester d'accord avec le reste du site
    1: f"Sur {nb(n_aff)} affirmations vérifiées, {fr(pct_exact)} % sont exactes. Parmi celles que nous avons pu trancher, {fr(ED['pct_prob'])} % posent un problème confirmé et {fr(ED['pct_strict'])} % sont des erreurs au sens strict (chiffres arrêtés au {date_fr(ED['date'])}). Aucune affirmation n'est inventée de toutes pièces, et les articles récents (2022-2026) sont exacts à 84 %.",
    2: f"{nb(cpub['non étayé'])} constats publiés portent sur une affirmation non étayée (aucune source donnée ou trouvée) et {nb(cpub['lien mort'])} sur un lien mort, sur {nb(n_prob)} constats. La majorité des affirmations restent sourcées et exactes ({fr(pct_exact)} %).",
    15: f"{nb(PROC_RELEVES)} procédés relevés ont eu une seconde lecture contradictoire : {nb(len(PROC_PUB))} sont confirmés, dont {nb(cproc['Qualification non démontrée'])} qualifications non démontrées et {nb(cproc['Amalgame'])} amalgames. {UN_SUR_TROIS[0].upper() + UN_SUR_TROIS[1:]} ({fr(ED['pct_proc'], 0)} %, {ED_TXT}) contient un procédé confirmé. C'est un minimum : la première lecture ne cherchait pas les procédés de façon systématique.",
}
REMPL_ENG = {13: [("379", nb(cpub["incomplet"])), ("24 %", f"{fr(S['pct_txt'], 0)} %")], 14: [("93 ", f"{nb(S['n_tronq'])} "), ("179", nb(S["n_contraire"]))], 20: [("188", nb(S["n_perime"]))]}
for x_ in ENG:
    if x_["n"] in MAJ_ENG: x_["mesure"] = MAJ_ENG[x_["n"]]
    for a__, b__ in REMPL_ENG.get(x_["n"], []): x_["mesure"] = x_["mesure"].replace(a__, b__, 1)
PREUVE_ENG = {1: ("/textes/", "Toutes les fiches et tous les articles vérifiés"), 2: ("/textes/?probleme=non%20%C3%A9tay%C3%A9", "Les affirmations non étayées"),
              3: ("/modifications/", "Les modifications non signalées"), 10: ("/face-cachee/", "La face cachée : l'argent public"),
              12: ("/modifications/", "Les signatures retirées"), 13: ("/textes/?probleme=incomplet", "Les affirmations incomplètes"),
              14: ("/textes/?probleme=citation", "Citations tronquées et sources contraires"), 20: ("/textes/?probleme=p%C3%A9rim%C3%A9", "Les affirmations périmées")}
CW_ = "https://www.conspiracywatch.info/"
PAGES_CW = {"la-charte-editoriale-de-conspiracy-watch": ("Charte éditoriale", CW_ + "la-charte-editoriale-de-conspiracy-watch"),
            "ce-quil-faut-savoir-sur-notre-ligne-editoriale": ("Ligne éditoriale de 2018, retirée du site", "https://web.archive.org/web/20220816000000*/https://www.conspiracywatch.info/ce-quil-faut-savoir-sur-notre-ligne-editoriale.html"),
            "nos-partenaires": ("Nos partenaires", CW_ + "nos-partenaires"), "qui-sommes-nous": ("Qui sommes-nous ?", CW_ + "qui-sommes-nous"),
            "notices": ("Pages des notices", CW_ + "notices"), "conspiracy-map-methodologie": ("Méthodologie de la carte", CW_ + "conspiracy-map-methodologie")}
V_ENG = {"tenu": ("ras", "Tenu"), "partiellement tenu": ("moyenne", "Partiellement tenu"), "non tenu": ("grave", "Non tenu")}
def source_eng(x):
    slug = x["page"].split(" ")[0].replace(".html", "")
    nom, url = PAGES_CW.get(slug, (slug, CW_ + slug))
    art = re.search(r"art\. \d+", x["page"])
    date = x["date_version"].split(";")[0].strip()
    return f'<a href="{e(url)}" rel="nofollow noopener">{e(nom)}{", " + art.group(0) if art else ""}</a> · {e(date)}'
def bloc_eng(x):
    cls, lib = V_ENG[x["verdict"]]
    pr = PREUVE_ENG.get(x["n"])
    return f"""<article class="engagement" id="engagement-{x['n']}"><div class="tete"><span class="badge {cls}">{lib}</span><span class="eng-source">{source_eng(x)}</span></div>
  <h3>{e(x['engagement'])}</h3>
  <blockquote class="cw"><cite>Conspiracy Watch écrit</cite>« {e(x['citation'])} »</blockquote>
  <div class="constat"><h4>Ce que nous avons mesuré</h4><p>{e(x['mesure'])}</p>{f'<p class="eng-preuve"><a href="{pr[0]}">{e(pr[1])} →</a></p>' if pr else ''}</div></article>"""
ENG_PUB = [x for x in ENG if x["publiable"] == "oui" and x["verdict"] in V_ENG]
ENG_NE = [x for x in ENG if x not in ENG_PUB]
_ce = Counter(x["verdict"] for x in ENG_PUB)
def _sect(v, titre, intro):
    L = [x for x in ENG_PUB if x["verdict"] == v]
    return f'<h2>{titre} <span class="nb-grp">({len(L)})</span></h2><p class="sous-procedes">{intro}</p>' + "".join(bloc_eng(x) for x in L) if L else ""
regles = f"""<section class="une etroit"><p class="surtitre">Les règles de CW</p><h1>Conspiracy Watch face à ses propres règles</h1>
<p class="chapo">Conspiracy Watch a écrit ses engagements : une charte éditoriale, une ligne éditoriale, des pages de présentation, la méthode de sa carte. Nous en avons relevé {len(ENG)}, et nous les avons confrontés à ce que nous avons mesuré dans ses textes.</p></section>
<div class="etroit">
  <div class="encadre"><p>Conspiracy Watch tient ses engagements de statut et d'équité politique. Mais il en tient mal trois qui touchent directement le lecteur : il ne déclare pas ses liens d'intérêt, ne tient pas ses fiches à jour et ne crédite plus certains auteurs. Près de la moitié de ses promesses ne peuvent pas être vérifiées de l'extérieur.</p></div>
  <div class="verdict-global">
    <div><b>{_ce['tenu']}</b><span>tenus</span></div>
    <div><b>{_ce['partiellement tenu']}</b><span>partiellement tenus</span></div>
    <div><b class="r">{_ce['non tenu']}</b><span>non tenus</span></div>
    <div><b>{len(ENG_NE)}</b><span>non évalués</span></div>
  </div>
  <h2>Comment nous jugeons</h2>
  <p>Chaque engagement est cité mot pour mot, avec la page et la date de la version. Il est <b>non tenu</b> quand la majorité des cas mesurés le contredisent, <b>partiellement tenu</b> quand une minorité de cas le contredit, <b>tenu</b> quand rien ne le contredit. Quand nous ne l'avons pas mesuré, nous ne jugeons pas : nous n'extrapolons pas. Un verdict « non tenu » décrit un résultat, il ne dit rien de l'intention de Conspiracy Watch.</p>
  <div class="encadre"><p><b>Ce que Conspiracy Watch ne promet pas.</b> Aucune page de Conspiracy Watch ne promet de solliciter la personne visée, et la Déclaration de Munich, à laquelle sa charte renvoie, ne le prévoit pas non plus. Notre constat, environ 8 textes sur 10 sans contradictoire, décrit donc une pratique. Ce n'est pas un manquement à sa parole.</p></div>
  {_sect("non tenu", "Les engagements non tenus", "La majorité des cas mesurés contredisent l'engagement.")}
  {_sect("partiellement tenu", "Les engagements partiellement tenus", "Une partie des cas mesurés contredit l'engagement.")}
  {_sect("tenu", "Les engagements tenus", "Rien dans nos mesures ne contredit l'engagement.")}
  <p class="sous-procedes">Vont aussi dans le sens de Conspiracy Watch : aucune affirmation inventée de toutes pièces, 30 mises à jour factuelles signalées avec leur date, aucune accusation durcie après coup sans le dire, et une seconde lecture qui lui a donné raison sur environ 15 % de nos reproches.</p>
  <h2>Ce qui a changé dans ses pages</h2>
  <ul class="procedes">
    <li><b>La ligne éditoriale de 2018 n'est plus en ligne.</b> C'est la page où Conspiracy Watch écrit qu'il préfère « suspendre [son] jugement » avant de qualifier quelqu'un de complotiste. Selon la Wayback Machine, elle a été retirée entre le 16/08/2022 et le 26/11/2022 ; son adresse renvoie aujourd'hui vers une page introuvable. Son texte n'a pas changé entre 2018 et 2022.</li>
    <li><b>La charte est récente.</b> Elle est entrée en vigueur le 12/01/2026. Nous n'en avons pas trouvé de version plus ancienne. Son texte est identique le 18/02, le 03/08 et le 26/11/2026.</li>
    <li><b>La page « Soutenez-nous » ne parle plus de financement public.</b> En juin 2023, elle indiquait que l'association « bénéficie de co-financements publics sur certaines actions », mais pas pour « l'essentiel de son fonctionnement courant », et qu'elle n'avait pas de formule d'abonnement. La page actuelle, modifiée le 21/04/2026, ne mentionne plus le financement public. Une offre payante existe depuis 2024.</li>
    <li><b>La méthode de la carte</b> (30/11/2023) n'a pas changé depuis sa publication.</li>
  </ul>
  <h2>Ce que nous n'avons pas pu évaluer <span class="nb-grp">({len(ENG_NE)})</span></h2>
  <p class="sous-procedes">Ces engagements ne se voient pas dans les textes publiés (délais de correction, demandes de droit de réponse, pressions, usage de l'IA, budget réel), ou nos vérifications ne sont pas encore assez sûres pour être publiées. Nous ne les jugeons pas.</p>
  <details class="tableau"><summary>Voir les {len(ENG_NE)} engagements</summary><ul class="procedes">{"".join(f'<li><b>{e(x["engagement"])}.</b> « {e(x["citation"])} » <span class="eng-source">{source_eng(x)}</span></li>' for x in ENG_NE)}</ul></details>
  <h2>Limites</h2>
  <p>Les vérifications sont faites par des IA, avec une seconde lecture contradictoire ; une contre-expertise à l'aveugle a mesuré 79 % d'accord avec un second vérificateur. Les pages de Conspiracy Watch ont été lues dans leur état du 26/11/2026 et dans leurs copies de la Wayback Machine ; une version plus ancienne de la charte, à une autre adresse, n'est pas exclue.</p>
</div>"""
ecrire("/regles/", page("/regles/", "Conspiracy Watch face à ses propres règles · Conspiracy Debunk", f"{len(ENG)} engagements écrits de Conspiracy Watch confrontés à nos mesures : liens d'intérêt, mises à jour, corrections, crédit des auteurs.", regles, actif="/regles/"))
ecrire("/regles/index.md", "\n".join([f"# Conspiracy Watch face à ses propres règles", ""] + [f"## {x['engagement']} ({x['verdict']})\n\n> {x['citation']}\n\n{x['mesure']}\n" for x in ENG_PUB]))
ecrire("/methode/", page("/methode/", "Méthode : comment nous vérifions Conspiracy Watch · Conspiracy Debunk", "Comment Conspiracy Debunk vérifie les publications de Conspiracy Watch.", methode, actif="/methode/"))

face = open(os.path.join(ICI, "contenu", "face-cachee.html"), encoding="utf-8").read()
pub = os.path.join(ICI, "static", "preuves")
mans = sorted((f for f in os.listdir(pub) if re.match(r"MANIFESTE-\d{8}T\d{4}Z\.txt$", f)), reverse=True) if os.path.isdir(pub) else []
def _lib_man(m):
    h = m[10:-4]; nlig = sum(1 for l in open(os.path.join(pub, m), encoding="utf-8") if not l.startswith("#"))
    return f"{int(h[6:8])} {DATES_FR[int(h[4:6])-1]} {h[:4]} à {h[9:11]}:{h[11:13]} UTC", nlig
lis = "".join((lambda d, n: f'<li><strong>Manifeste du {d}</strong> ({nb(n)} fichiers) : <a href="/preuves/{m}">manifeste</a> · <a href="/preuves/{m}.ots">preuve OpenTimestamps</a> · empreinte SHA-256 <code>{hashlib.sha256(open(os.path.join(pub, m), "rb").read()).hexdigest()}</code></li>')(*_lib_man(m)) for m in mans) or "<li>Premier manifeste en cours de constitution.</li>"
_mans_h = sorted(re.findall(r"MANIFESTE-(\d{8}T\d{4})Z\.txt$", x_)[0] for x_ in os.listdir(os.path.join(ICI, "static", "preuves")) if re.search(r"MANIFESTE-\d{8}T\d{4}Z\.txt$", x_))
_dern = (f"{_mans_h[-1][:4]}-{_mans_h[-1][4:6]}-{_mans_h[-1][6:8]}T{_mans_h[-1][9:11]}:{_mans_h[-1][11:13]}") if _mans_h else ""
_n_arch = sum(1 for t in verifies if (t["id"] in NOTRE and NOTRE[t["id"]].get("date_utc", "")[:16] <= _dern) or (t["id"] not in NOTRE and t["id"] in COLLECTE))
_n_src = sum(1 for k_ in NOTRE if not re.fullmatch(r"[AN]\d+", str(k_)))
_etat_arch = (f"<p><b>État de l'archive :</b> {nb(_n_arch)} des {nb(n_verif)} textes vérifiés sont archivés et horodatés."
              + (" Les textes vérifiés depuis le dernier manifeste sont en cours d'archivage ; ils seront couverts par le prochain manifeste." if _n_arch < n_verif else "") + "</p>")
_man_coll = next((m_ for m_ in sorted(mans, reverse=True) if "  collecte-site-" in open(os.path.join(pub, m_), encoding="utf-8").read()), None)
_etat_arch += ("<p><b>Collecte complète du site :</b> en plus de ces copies, le site de Conspiracy Watch a été collecté en entier le 26 novembre 2026, au format d'archivage du web (WARC) : les 3 166 articles alors en ligne, et 1 165 versions antérieures tirées de la Wayback Machine. Tout texte en ligne à cette date y figure, dans son état du 26 novembre. "
               + (f"Les empreintes de cette collecte sont dans le manifeste du {_lib_man(_man_coll)[0]}.</p>" if _man_coll else "Ses empreintes seront inscrites dans le prochain manifeste.</p>"))
preuves = f"""<section class="une etroit"><p class="surtitre">Preuves</p><h1>Archives et horodatage</h1>
<p class="chapo">Ce que nous avons vérifié est conservé, daté et infalsifiable.</p></section>
<div class="etroit preambule">
<p>Pour chaque texte vérifié, nous conservons une copie complète et datée de la page de Conspiracy Watch, et nous capturons chaque passage en cause. Pour les premiers textes vérifiés, les sources citées ont aussi été copiées ({nb(_n_src)} pages). Le manifeste liste l'empreinte SHA-256 de chacun de ces fichiers. Son empreinte est inscrite dans la chaîne Bitcoin par OpenTimestamps : la date ne peut pas être antidatée, et le moindre changement d'un fichier se verrait.</p>
{_etat_arch}
<ul>{lis}</ul>
<h2>Vérifier soi-même</h2><p>Télécharger le manifeste et sa preuve <code>.ots</code>, puis : <code>ots verify MANIFESTE.txt.ots</code> (client <a href="https://github.com/opentimestamps/opentimestamps-client">opentimestamps-client</a>), ou déposer les deux fichiers sur <a href="https://opentimestamps.org">opentimestamps.org</a>. Les copies complètes des pages, protégées par le droit d'auteur de leurs éditeurs, ne sont pas publiées. Elles sont communiquées sur demande motivée, notamment à la justice ; leur empreinte permet de vérifier qu'elles n'ont pas été modifiées.</p>
<p>Nous indiquons aussi, quand elle existe, la copie la plus proche conservée par la Wayback Machine d'Internet Archive, un tiers indépendant.</p>
</div>"""
ecrire("/preuves/", page("/preuves/", "Preuves et archives · Conspiracy Debunk", "Archives datées et horodatage des vérifications.", preuves))
# ---------------------------------------------------------------- statistiques (données : statistiques.py → donnees-stats.json)
_st = os.path.join(ICI, "donnees-stats.json")
ST = json.load(open(_st, encoding="utf-8")) if os.path.exists(_st) else None
if ST:
    def _ico(dom):
        d0 = dom.split(" ")[0]
        f = os.path.join(ICI, "static", "images", "sources", d0 + ".png")
        if dom.startswith("archives"): return '<span class="ico ico-lettre">⟲</span>'
        return f'<img class="ico" src="/images/sources/{d0}.png" width="20" height="20" alt="" loading="lazy">' if os.path.exists(f) else f'<span class="ico ico-lettre">{e(d0[:1].upper())}</span>'
    _mx = max(x["liens"] for x in ST["sources"][:25])
    src_html = "".join(
        f'<li class="{"maison" if x["maison"] else ""}"><span class="rang">{i}</span>{_ico(x["domaine"])}<span class="dom">{e(x["domaine"])}{" <em>source maison</em>" if x["maison"] else ""}</span>'
        f'<span class="piste"><i style="width:{pct(x["liens"], _mx):.1f}%"></i></span><span class="val">{nb(x["liens"])}<small> liens · {nb(x["textes"])} textes</small></span></li>'
        for i, x in enumerate(ST["sources"][:25], 1))
    _P21 = ST.get("presse_2021", [])[:7]
    _NOMS = {"lemonde.fr": "Le Monde", "francetvinfo.fr": "franceinfo", "liberation.fr": "Libération", "franc-tireur.fr": "Franc-Tireur",
             "leparisien.fr": "Le Parisien", "lexpress.fr": "L'Express", "lefigaro.fr": "Le Figaro", "lepoint.fr": "Le Point", "factuel.afp.com": "AFP Factuel", "radiofrance.fr": "Radio France"}
    _rft = next((i for i, x in enumerate(_P21, 1) if x["domaine"] == "franc-tireur.fr"), None)
    _encart_ft = (f"""<div class="encadre encart-ft"><h4>Depuis 2021</h4>
      <p><strong><em>Franc-Tireur</em> est le {_rft}<sup>e</sup> journal le plus cité par Conspiracy Watch</strong>, derrière {", ".join(_NOMS.get(x["domaine"], x["domaine"]) for x in _P21[:_rft - 1])}. Or Rudy Reichstadt, fondateur de Conspiracy Watch, est chroniqueur de cet hebdomadaire, créé en 2021.</p>
      <ol class="st-liste st-ft">{"".join(f'<li class="{"maison" if x["domaine"] == "franc-tireur.fr" else ""}"><span class="rang">{i}</span>{_ico(x["domaine"])}<span class="dom">{e(_NOMS.get(x["domaine"], x["domaine"]))}</span><span class="val">{nb(x["liens"])}<small> liens · {nb(x["textes"])} textes</small></span></li>' for i, x in enumerate(_P21, 1))}</ol>
      <p class="st-note">Textes publiés depuis le 1<sup>er</sup> janvier 2021. Journaux et médias d'information seulement : réseaux sociaux, plateformes vidéo, archives et sites officiels exclus ; francetvinfo.fr et franceinfo.fr comptés ensemble.</p></div>""" if _rft else "")
    _ids_fiches = {t["id"]: lien(t) for t in fiches}
    def _cites(L):
        mx_ = max(x["n"] for x in L) if L else 1
        return "".join(
            f'<li><span class="rang">{i}</span><span class="nom-cite">{(f"""<a href="{_ids_fiches[x["id"]]}">{e(x["titre"])}</a>""") if x["id"] in _ids_fiches else e(x["titre"])}'
            f'{f"""<em>{x["constats"]} constat{"s" if x["constats"] > 1 else ""}</em>""" if x["constats"] else ""}</span>'
            f'<span class="piste"><i style="width:{pct(x["n"], mx_):.1f}%"></i></span><span class="val">{x["n"]}</span></li>' for i, x in enumerate(L, 1))
    _b = ST["bords"]; _bmx = max(x["fiches"] for x in _b) if _b else 1
    bord_html = "".join(
        f'<li><span class="dom">{e(x["groupe"])}</span><span class="piste"><i style="width:{pct(x["fiches"], _bmx):.1f}%"></i></span>'
        f'<span class="val">{x["fiches"]}<small> fiches{(" · " + fr(pct(x["pb"], x["aff"]), 0) + " % de constats") if x["aff"] >= 100 else ""}</small></span></li>' for x in _b)
    _an = [a for a in ST["annees"] if int(a["annee"]) >= 2005]; _amx = max(a["publies"] for a in _an)
    an_html = "".join(
        f'<div class="an" title="{a["annee"]} : {a["publies"]} articles publiés, {a["verifies"]} vérifiés"><div class="an-barres">'
        f'<i class="pub" style="height:{pct(a["publies"], _amx):.1f}%"></i><i class="ver" style="height:{pct(a["verifies"], _amx):.1f}%"></i></div>'
        f'<span class="an-taux">{(fr(pct(a["pb"], a["aff"]), 0) + " %") if a["aff"] >= 150 else "·"}</span><span class="an-lib">{a["annee"][2:]}</span></div>' for a in _an)
    _thx = os.path.join(PROJET, "publication", "themes.json")
    _TH = json.load(open(_thx, encoding="utf-8")) if os.path.exists(_thx) else {}
    _vids = {t["id"] for t in verifies}
    _tt, _tv, _ta, _tp = Counter(), Counter(), Counter(), Counter()
    for _i, _l in _TH.items():
        for _k in _l:
            _tt[_k] += 1
            if _i in _vids:
                _tv[_k] += 1; _A = aff_par.get(_i, []); _ta[_k] += sum(1 for a in _A if a["verdict"] not in NON_TRANCHES); _tp[_k] += sum(1 for a in _A if a["pub"])
    _tmx = max(_tt.values() or [1])
    themes_html = "".join(
        f'<li><a class="dom" href="/textes/?theme={_up.quote(k)}">{e(k)}</a><span class="piste"><i class="tot" style="width:{pct(n_, _tmx):.1f}%"><b style="width:{pct(_tv[k], n_):.1f}%"></b></i></span>'
        f'<span class="val">{nb(n_)}<small> textes · {fr(pct(_tv[k], n_), 0)} % vérifiés{(" · " + fr(pct(_tp[k], _ta[k]), 0) + " % de problèmes") if _ta[k] >= 100 else ""}</small></span></li>'
        for k, n_ in _tt.most_common())
    _sj = ST.get("sujets", []); _smx = max([x["textes"] for x in _sj] or [1])
    _grp_vu = set()
    def _gtete(x):
        if x.get("groupe") in _grp_vu: return ""
        _grp_vu.add(x.get("groupe")); return f'<li class="st-groupe">{e(x.get("groupe", ""))}</li>'
    sujets_html = "".join(_gtete(x) +
        f'<li class="{"zero" if x["textes"] == 0 else "comparaison" if x["sujet"].startswith("Pour comparaison") else ""}"><span class="dom">{e(x["sujet"])} <small>{x["annee"]}</small></span>'
        f'<span class="piste"><i style="width:{max(pct(x["textes"], _smx), 0.8 if x["textes"] else 0):.1f}%"></i></span>'
        f'<span class="val">{"<em class=jamais>jamais évoqué</em>" if x["textes"] == 0 else nb(x["textes"]) + "<small> texte" + ("s" if x["textes"] > 1 else "") + (" · " + str(x["titres"]) + " consacré" + ("s" if x["titres"] > 1 else "") if x["titres"] else "") + "</small>"}</span></li>'
        for x in _sj)
    _exf = os.path.join(PROJET, "publication", "cw-executif.json")
    _EX = json.load(open(_exf, encoding="utf-8"))["textes"] if os.path.exists(_exf) else []
    _exc = Counter(x["categorie"] for x in _EX); _ex_n = len(_EX)
    _ex_crit = [x for x in _EX if x["categorie"] == "CRITIQUE"]; _ex_crit_cw = sum(1 for x in _ex_crit if x.get("voix_de_cw"))
    def _ex_li(x):
        return (f'<li><span class="ex-t"><a href="{e(x["url"])}" rel="noopener">{e(x["titre"])}</a> <small>{e(x["date"][8:10] + "/" + x["date"][5:7] + "/" + x["date"][:4]) if x["date"] else ""} · {e(x.get("cible") or "")}{" · propos d’un invité ou d’une tribune" if x["categorie"] == "CRITIQUE" and not x.get("voix_de_cw", True) else ""}</small>'
                + (f'<span class="ex-cit">« {e(x["citation"][:300])}{"…" if len(x["citation"]) > 300 else ""} »</span>' if x.get("citation") else "") + '</span></li>')
    _ordre = lambda L: sorted(L, key=lambda x: x["date"])
    executif_html = (f"""<section class="st-bloc" id="executif"><h2>Conspiracy Watch face au pouvoir</h2>
    <p class="sous">Tous les textes publiés par Conspiracy Watch depuis l'élection d'Emmanuel Macron (14 mai 2017) qui mentionnent le président, l'Élysée, le gouvernement ou un ministre : {nb(_ex_n)} textes, classés un par un.</p>
    <div class="st-deux"><div><p class="dl-n" style="font-size:3rem;color:var(--rouge);margin:0">{nb(_exc["DEFENSE"])}</p><p>textes défendent le président, son épouse ou un membre du gouvernement contre une rumeur ou une théorie du complot.</p></div>
    <div><p class="dl-n" style="font-size:3rem;margin:0">{_exc["DEBUNK"]}</p><p>textes contredisent l'exécutif sur les faits, sur deux sujets seulement : l'affaire Benalla (2018) et une infox relayée par la ministre de l'Agriculture (2026). S'y ajoutent {_ex_crit_cw} critiques qui ne disent pas que c'est faux.</p></div></div>
    <h3>Quand Conspiracy Watch contredit l'exécutif</h3><ol class="ex-liste">{"".join(_ex_li(x) for x in _ordre([x for x in _EX if x["categorie"] == "DEBUNK"]))}</ol>
    <h3>Cas limite</h3><ol class="ex-liste">{"".join(_ex_li(x) for x in _EX if x["categorie"] == "DEBUNK_IMPLICITE")}</ol>
    <p class="st-note">Le propos est rangé sous la rubrique « Grand Remplacement », sans être dit faux.</p>
    <h3>Démentis repris d'autres auteurs</h3><ol class="ex-liste">{"".join(_ex_li(x) for x in _ordre([x for x in _EX if x["categorie"] == "DEBUNK_REPRISE"]))}</ol>
    <h3>Critiques, sans dire que c'est faux</h3><ol class="ex-liste">{"".join(_ex_li(x) for x in _ordre(_ex_crit))}</ol>
    <p class="st-note">Copie du site du 25/11/2026. Restent {nb(_exc["NEUTRE"])} mentions factuelles et {nb(_exc["HORS_PERIODE"])} textes visant un gouvernement étranger ou antérieur à 2017. Le classement repose sur les passages qui nomment l'exécutif ; chaque débunk et chaque critique est justifié par une citation de Conspiracy Watch, vérifiée mot pour mot. Détail des {nb(_ex_n)} textes : <a href="/statistiques/cw-executif.json" download>cw-executif.json</a>.</p></section>""" if _EX else "")
    os.makedirs(os.path.join(SORTIE, "statistiques"), exist_ok=True)
    if _EX: shutil.copy(_exf, os.path.join(SORTIE, "statistiques", "cw-executif.json"))
    # Taux d'erreurs par signataire (rapports/TAUX-PAR-SIGNATAIRE-20261204.md, articles originaux seulement)
    _sgf = os.path.join(PROJET, "publication", "signataires.json")
    _SG = json.load(open(_sgf, encoding="utf-8")) if os.path.exists(_sgf) else None
    if _SG: shutil.copy(_sgf, os.path.join(SORTIE, "statistiques", "signataires.json"))
    def _sg_li(L, moy):
        mx_ = 20.0
        return "".join(
            f'<li class="{"infra" if x["erreurs_strictes_pct"] < moy else ""}{" peu" if x["textes_originaux"] < 10 else ""}"><span class="rang">{i}</span>'
            f'<span class="nom-cite">{e(x["nom"])}<small>{e(x["role"])}</small></span>'
            f'<span class="piste"><i style="width:{min(pct(x["erreurs_strictes_pct"], mx_), 100):.1f}%"></i><b style="left:{pct(moy, mx_):.1f}%"></b></span>'
            f'<span class="val">{fr(x["erreurs_strictes_pct"], 1)} %<small> · {x["erreurs_strictes"]}/{x["affirmations_tranchees"]} · {x["textes_originaux"]} texte{"s" if x["textes_originaux"] > 1 else ""}</small></span></li>'
            for i, x in enumerate(L, 1))
    signataires_html = (f"""<section class="st-bloc" id="signataires"><h2>Qui se trompe le plus chez Conspiracy Watch ?</h2>
    <p class="sous">Part d'erreurs strictes dans les articles signés, vérifiés affirmation par affirmation : erreur factuelle, source qui dit le contraire ou citation tronquée. Moyenne des articles originaux du site : {fr(_SG["moyenne_site_pct"], 1)} %.</p>
    <div class="legende"><span style="--c:var(--rouge)">Au-dessus de la moyenne</span><span style="--c:#b9b4ae">En dessous</span><span class="leg-moy">Moyenne : {fr(_SG["moyenne_site_pct"], 1)} %</span></div>
    <div class="st-deux st-sign"><div><h3>Journalistes et assimilés</h3><ol class="st-liste">{_sg_li(_SG["journalistes"], _SG["moyenne_site_pct"])}</ol></div>
    <div><h3>Contributeurs extérieurs</h3><ol class="st-liste">{_sg_li(_SG["contributeurs"], _SG["moyenne_site_pct"])}</ol></div></div>
    <p class="st-note">Articles originaux signés, hors reprises déclarées d'autres médias (« Lu sur le web », « Lire la suite sur… ») ; signataires ayant au moins {_SG["seuil_affirmations"]} affirmations tranchées (hors bloquées et invérifiables). En gris clair : moins de 10 textes, résultat indicatif. Les articles signés « La Rédaction » : {fr(_SG["redaction_pct"], 1)} %. Rôles d'après les biographies publiées par Conspiracy Watch, et d'après des sources publiques pour Jean-David Teissier. Calcul du {date_fr(_SG["date"])}, sur les articles vérifiés à cette date. Détail : <a href="/statistiques/signataires.json" download>signataires.json</a>.</p></section>""" if _SG else "")
    stats_page = f"""<section class="une etroit"><p class="surtitre">Statistiques</p><h1>Conspiracy Watch en chiffres</h1>
<p class="chapo">D'où viennent ses sources, de qui il parle le plus, et comment ses textes se répartissent. Les sources, les fiches citées, les bords politiques et les publications portent sur l'ensemble des {nb(len(textes) - exclus)} textes vérifiables du site (hors dessins, humour et pages vides) ; seuls les taux de constats viennent de nos {nb(n_verif)} textes vérifiés.</p></section>
<div class="wrap stats">
  <section class="st-bloc"><h2>Les sources les plus citées</h2>
    <p class="sous">Conspiracy Watch fait {nb(ST["total_liens"])} liens vers {nb(ST["total_domaines"])} sites différents. Voici les 25 plus cités. Les liens vers ses propres pages et ses fiches ne sont pas comptés ; les « sources maison » (comptes de l'équipe, <em>Franc-Tireur</em>, Fondation Jean-Jaurès) sont signalées.</p>
    <ol class="st-liste st-sources">{src_html}</ol>
    {_encart_ft}
    <p class="st-note">« x.com » regroupe les messages cités de tous les comptes extérieurs à Conspiracy Watch. Voir aussi les encadrés « Sources maison » sur chaque fiche et <a href="/methode/#sources-maison">notre méthode</a>.</p></section>
  <section class="st-bloc"><h2>Les personnalités et les médias les plus cités</h2>
    <p class="sous">Nombre de textes de Conspiracy Watch qui renvoient à la fiche de la personne ou du média. Le nom renvoie à notre fiche quand nous l'avons vérifiée.</p>
    <div class="st-deux"><div><h3>Personnalités</h3><ol class="st-liste">{_cites(ST["personnalites"])}</ol></div>
    <div><h3>Médias</h3><ol class="st-liste">{_cites(ST["medias"])}</ol></div></div></section>
  <section class="st-bloc"><h2>Les thèmes de Conspiracy Watch</h2>
    <p class="sous">Nombre de textes du site par thème (un texte peut relever de plusieurs thèmes), part déjà vérifiée par nous, et part des affirmations vérifiées qui posent un problème confirmé.</p>
    <div class="legende"><span style="--c:var(--rouge)">Textes vérifiés</span><span style="--c:#d6d1cb">Textes non vérifiés</span></div>
    <ol class="st-liste st-themes">{themes_html}</ol></section>
  {signataires_html}
  <section class="st-bloc"><h2>Les grandes affaires peu ou jamais traitées</h2>
    <p class="sous">Conspiracy Watch traite du complotisme et n'a pas vocation à couvrir toute l'actualité. Des affaires majeures qui touchent le pouvoir en France, le conflit israélo-palestinien ou la désinformation d'État n'y apparaissent pourtant jamais ou presque. Dans chaque groupe, un sujet largement traité sert de comparaison.</p>
    <ol class="st-liste st-sujets">{sujets_html}</ol>
    <p class="st-note">Recherche par mots-clés (accents et majuscules ignorés) dans les {nb(len(textes) - exclus)} textes vérifiables du site, copiés le 25/11/2026. « Évoqué » : le sujet est cité au moins une fois ; « consacré » : il figure dans le titre. Une mention peut aussi servir à réfuter une théorie du complot liée à l'affaire.</p></section>
  {executif_html}
  <section class="st-bloc"><h2>Les fiches de personnalités par bord politique</h2>
    <p class="sous">Les 342 fiches de personnalités, classées d'après ce que la fiche elle-même dit de la personne (parti, mouvement, médias). La part de constats est calculée sur les affirmations vérifiées de chaque groupe.</p>
    <ol class="st-liste st-bords">{bord_html}</ol>
    <div class="encadre"><p><strong>Pas de double standard démontré.</strong> Conspiracy Watch consacre l'essentiel de ses fiches à l'extrême droite et à la mouvance covido-sceptique et new age, mais sur ce corpus rien ne montre qu'il traite plus durement une personne à cause de son bord : la part d'affirmations problématiques ne varie pas de façon significative d'un groupe à l'autre. La gauche ne compte que 12 fiches : seul un écart important aurait pu être détecté.</p></div></section>
  <section class="st-bloc"><h2>Année par année</h2>
    <p class="sous">Articles publiés par Conspiracy Watch chaque année (gris) et articles que nous avons vérifiés (rouge). Au-dessus, la part de constats parmi les affirmations vérifiées, quand l'échantillon est suffisant.</p>
    <div class="st-annees">{an_html}</div>
    <div class="legende"><span style="--c:#d6d1cb">Articles publiés</span><span style="--c:var(--rouge)">Articles vérifiés</span></div></section>
</div>"""
    ecrire("/statistiques/", page("/statistiques/", "Conspiracy Watch en chiffres · Conspiracy Debunk", "Les sources les plus citées par Conspiracy Watch, les personnalités et médias dont il parle le plus, la répartition par bord politique.", stats_page, actif="/statistiques/"))
_rep_tmf = open(os.path.join(ICI, "contenu", "reponse-tristan-mendes-france.html"), encoding="utf-8").read()
_rep_tmf_css = open(os.path.join(ICI, "contenu", "reponse-tristan-mendes-france.css"), encoding="utf-8").read()
ecrire("/reponse-tristan-mendes-france/", page("/reponse-tristan-mendes-france/", "Réponse au débunk du débunk de Tristan Mendès France · Conspiracy Debunk",
       "Membre de l'équipe de Conspiracy Watch, Tristan Mendès France confirme tous mes chiffres, puis il les minimise. Je dénonce un débunkage sélectif et orienté. Ma réponse, point par point.",
       _rep_tmf, extra_head=f"<style>{_rep_tmf_css}</style>", og="og-reponse-tmf.png",
       og_alt="Réponse au débunk du débunk de Tristan Mendès France. Team Conspiracy Watch. Il confirme tous mes chiffres, puis il les minimise."))
_ifcn = open(os.path.join(ICI, "contenu", "certification-ifcn.html"), encoding="utf-8").read()
ecrire("/certification-ifcn/", page("/certification-ifcn/", "Conspiracy Watch n'est pas certifié par l'IFCN · Conspiracy Debunk",
       "Confirmation de l'IFCN : Conspiracy Watch ne fait pas partie des fact-checkeurs certifiés, ni par l'IFCN ni par l'EFCSN. Il s'est pourtant présenté comme signataire, et un rapport relu par Rudy Reichstadt l'affirme.",
       _ifcn, extra_head="<style>.preuve-img{margin:18px 0}.preuve-img img{width:100%;height:auto;border:1px solid var(--gris-clair,#ddd)}.preuve-img figcaption{font-size:13px;color:var(--gris);margin-top:6px}</style>"))
questions = open(os.path.join(ICI, "contenu", "questions.html"), encoding="utf-8").read()
ecrire("/questions/", page("/questions/", "Nos questions à Conspiracy Watch · Conspiracy Debunk", "Les questions adressées à Conspiracy Watch sur sa méthode, ses erreurs, ses liens d'intérêt et ses financements. À ce jour, sans réponse.", questions))
ecrire("/face-cachee/", page("/face-cachee/", "La face cachée de Conspiracy Watch · Conspiracy Debunk", "Financements, soutiens, liens et rôle de Conspiracy Watch.", face, actif="/face-cachee/"))

# ---------------------------------------------------------------- données ouvertes : export régénéré à chaque construction
import csv as _csv, io as _io
CREDIT = "Source : Christophe Boutry, Conspiracy Debunk (https://conspiracydebunk.info)"
LICENCE = "CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/deed.fr)"
_lien_fiche = {t["id"]: SITE + lien(t) for t in fiches}
_pubs_par = {}
for a in affs:
    if a["pub"]: _pubs_par.setdefault(a["texte_id"], []).append(a)
X_TEXTES = [{"id": t["id"], "genre": t["genre"], "titre": t["titre"], "url_cw": t["url"], "date_publication": t["date"] or "", "rubrique": t["rubrique"] or "",
             "mots": t["mots"], "statut": t["statut"] or "", "verifie_le": t["verifie_le"] or "", "affirmations_verifiees": len(aff_par.get(t["id"], [])),
             "exactes": sum(1 for a in aff_par.get(t["id"], []) if a["verdict"] == "exact"), "constats": len(_pubs_par.get(t["id"], [])),
             "gravite_max": pire(t["id"]), "procedes": sum(1 for p_ in proc_par.get(t["id"], []) if p_.get("publiable") == "oui"),
             "page_conspiracydebunk": _lien_fiche.get(t["id"], "")} for t in textes if t["priorite"] != 9]
X_AFF = [{"id": a["id"], "texte_id": a["texte_id"], "extrait_cw": "" if a["verdict"] == "exact" else (a.get("extrait") or ""), "repere": repere(a, "affirmations"), "type": a.get("type") or "", "enjeu": a.get("enjeu") or "",
          "verdict": a["verdict"], "constat_confirme": "oui" if a["pub"] else "non", "gravite": (a.get("gravite") or "") if a["pub"] else "",
          "certitude": (a.get("certitude") or "") if a["pub"] else "", "ce_que_disent_les_sources": a.get("ce_qui_est_vrai") or "",
          "preuves": a.get("preuves") or "", "formulation_publication": (a.get("formulation_publication") or "") if a["pub"] else "",
          "seconde_lecture": re.sub(r"contrôle (?!final)\w+(?: \+ (contrôle final))?", lambda m_: m_[1] or "contrôle", a.get("confirmation") or "") if a["pub"] else ""}
         for a in affs if a["pub"] or a["verdict"] in ("exact", "invérifiable", "bloqué")]
X_PROC = [{"id": p_["id"], "texte_id": p_["texte_id"], "extrait_cw": p_.get("extrait") or "", "repere": repere(p_, "procedes"), "procede": p_.get("procede_retenu") or p_.get("procede") or "",
           "famille": type_proc(p_), "formulation_publication": p_.get("formulation_publication") or "", "seconde_lecture": p_.get("seconde_lecture") or ""}
          for p_ in procs if p_.get("publiable") == "oui"]
X_MOD = [{"id": m["id"], "texte_id": m["texte_id"], "titre": m.get("titre") or "", "url_cw": m.get("url") or "", "type": m.get("type") or "",
          "personne_visee": m.get("personne_visee") or "", "en_faveur_de_cw": "oui" if m.get("en_faveur_de_cw") else "non", "gravite": m.get("gravite") or "",
          "formulation_publication": m.get("formulation_publication") or "", "copies_wayback": " | ".join(m["caps"])} for m in MODIFS]
TABLES = [("textes", X_TEXTES, "Les textes du site de Conspiracy Watch (hors dessins, humour et pages vides), avec leur statut de vérification et leurs compteurs."),
          ("affirmations", X_AFF, "Les affirmations vérifiées : constats confirmés par une seconde lecture, affirmations exactes et affirmations non tranchées."),
          ("procedes", X_PROC, "Les procédés rhétoriques confirmés par une seconde lecture contradictoire."),
          ("modifications", X_MOD, "Les modifications apportées par Conspiracy Watch à ses textes après publication.")]
COLONNES = {
 "textes": [("id", "identifiant (A = article, N = fiche), repris dans les autres tables"), ("genre", "article, fiche personnalité, média, notion, œuvre"), ("titre", "titre chez CW"), ("url_cw", "adresse chez CW"),
            ("date_publication", "date de publication par CW (vide pour les fiches)"), ("rubrique", "rubrique chez CW"), ("mots", "nombre de mots"), ("statut", "« vérifié » ou « à faire »"),
            ("verifie_le", "date de notre vérification"), ("affirmations_verifiees", "affirmations relevées et vérifiées"), ("exactes", "affirmations exactes"),
            ("constats", "constats confirmés par une seconde lecture"), ("gravite_max", "gravité la plus forte parmi les constats"), ("procedes", "procédés confirmés"), ("page_conspiracydebunk", "notre fiche")],
 "affirmations": [("id", "identifiant"), ("texte_id", "texte de CW concerné"), ("extrait_cw", "passage de CW, cité au titre de la courte citation (pour un lien mort : désignation du lien en cause, pas toujours une citation) ; laissé vide pour les affirmations exactes, qui n'appellent aucune critique (le passage reste lisible sur la fiche et chez CW)"), ("repere", "précision de Conspiracy Debunk sur le passage, qui n'est pas une citation de CW"), ("type", "nature de l'affirmation (fait, date, citation…)"), ("enjeu", "importance pour le propos"),
            ("verdict", "exact, erreur, citation tronquée, source contraire, incomplet, périmé, non étayé, lien mort, invérifiable, bloqué"), ("constat_confirme", "oui si le problème est confirmé par une seconde lecture"),
            ("gravite", "grave, moyenne, mineure (constats seulement)"), ("certitude", "établi (source de référence lue) ou probable (source secondaire)"), ("ce_que_disent_les_sources", "ce que disent les sources"),
            ("preuves", "adresses des sources lues"), ("formulation_publication", "notre constat, tel que publié"), ("seconde_lecture", "type de confirmation")],
 "procedes": [("id", "identifiant"), ("texte_id", "texte de CW concerné"), ("extrait_cw", "passage de CW"), ("repere", "précision de Conspiracy Debunk sur le passage, qui n'est pas une citation de CW"), ("procede", "procédé retenu"), ("famille", "famille de procédé"),
            ("formulation_publication", "notre constat"), ("seconde_lecture", "confirmé ou confirmé-reformulé")],
 "modifications": [("id", "identifiant"), ("texte_id", "texte de CW concerné"), ("titre", "titre chez CW"), ("url_cw", "adresse chez CW"), ("type", "nature du changement"),
            ("personne_visee", "personne concernée"), ("en_faveur_de_cw", "oui si le changement est une correction à son crédit"), ("gravite", "gravité"),
            ("formulation_publication", "notre constat"), ("copies_wayback", "anciennes versions, Wayback Machine")]}
_dd = os.path.join(SORTIE, "donnees"); os.makedirs(_dd, exist_ok=True)
_entete = {"source": CREDIT, "licence": LICENCE, "credit_obligatoire": "Toute réutilisation doit créditer Christophe Boutry et Conspiracy Debunk, avec un lien vers https://conspiracydebunk.info.", "export": MAJ}
FICHIERS = []
for nom, rows, desc in TABLES:
    cols = [c for c, _ in COLONNES[nom]]
    buf = _io.StringIO(); w = _csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore"); w.writeheader(); w.writerows(rows)
    with open(os.path.join(_dd, f"conspiracydebunk-{nom}.csv"), "w", encoding="utf-8-sig", newline="") as f: f.write(buf.getvalue())
    with open(os.path.join(_dd, f"conspiracydebunk-{nom}.json"), "w", encoding="utf-8") as f:
        json.dump({**_entete, "table": nom, "description": desc, "lignes": len(rows), "donnees": rows}, f, ensure_ascii=False)
    FICHIERS += [f"conspiracydebunk-{nom}.csv", f"conspiracydebunk-{nom}.json"]
_sq = os.path.join(_dd, "conspiracydebunk.sqlite")
if os.path.exists(_sq): os.remove(_sq)
_c = sqlite3.connect(_sq)
_c.execute("create table licence (cle text, valeur text)"); _c.executemany("insert into licence values (?,?)", list(_entete.items()))
for nom, rows, _d in TABLES:
    cols = [c for c, _ in COLONNES[nom]]
    _c.execute(f"create table {nom} ({', '.join(c + (' primary key' if c == 'id' else '') for c in cols)})")
    _c.executemany(f"insert into {nom} values ({','.join('?' * len(cols))})", [[r.get(c) for c in cols] for r in rows])
_c.commit(); _c.close(); FICHIERS.append("conspiracydebunk.sqlite")
# chiffres de référence (édition figée) et échantillons de la double lecture à l'aveugle
_CLES_REF = ["date_gel", "textes_verifies", "affirmations", "exactes_pct", "problemes_pct_des_tranchees", "erreurs_strictes_pct_des_tranchees",
             "constats_publiables", "constats_publiables_par_gravite", "textes_avec_probleme_moyen_ou_grave", "procedes_publiables", "textes_avec_procede_confirme_pct"]
_ref = {k: FIGES[k] for k in _CLES_REF if k in FIGES}
_ref.update(sans_contradictoire_pct=ED["contr"], liens_non_declares_pct=ED["liens"],
            note="Chiffres de référence du site, arrêtés à date_gel. Les deux derniers sont mesurés en double lecture à l'aveugle sur échantillon : voir double-lecture-echantillons.json.")
with open(os.path.join(_dd, "chiffres-reference.json"), "w", encoding="utf-8") as f: json.dump({**_entete, **_ref}, f, ensure_ascii=False, indent=1)
FICHIERS.append("chiffres-reference.json")
if ECH:
    with open(os.path.join(_dd, "double-lecture-echantillons.json"), "w", encoding="utf-8") as f: json.dump({**_entete, **ECH}, f, ensure_ascii=False, indent=1)
    FICHIERS.append("double-lecture-echantillons.json")
_lis = [f"# Conspiracy Debunk : données ouvertes", "", f"Export du {MAJ}, régénéré à chaque mise à jour du site.", "", f"**Licence : {LICENCE}.**", "",
        f"**Crédit obligatoire :** toute réutilisation doit mentionner « {CREDIT} ».", ""]
for nom, rows, desc in TABLES:
    _lis += [f"## {nom} ({len(rows)} lignes)", "", desc, "", "| Colonne | Contenu |", "|---|---|"] + [f"| {c} | {d} |" for c, d in COLONNES[nom]] + [""]
_lis += ["## chiffres-reference.json", "", f"Les chiffres de référence affichés sur le site, arrêtés au {date_fr(ED['date'])}.", "",
         "## double-lecture-echantillons.json", "", "Les deux échantillons de 120 textes de la double lecture à l'aveugle (contradictoire, liens d'intérêt) : identifiant et adresse du texte, strate du tirage avec son effectif, première et seconde évaluation. Le script https://github.com/CedHaurus/conspiracy-debunk/blob/main/site/recalculer_chiffres.py recalcule à partir de ce seul fichier les taux publiés et le kappa de Cohen entre les deux lectures.", ""]
_lis += ["## Ce qui n'est pas publié", "", "Le texte des articles de Conspiracy Watch (droit d'auteur) : seuls de courts passages sont cités, au titre de la courte citation, et seulement quand ils sont critiqués ; le passage des affirmations exactes n'est pas repris. Les notes de travail des vérificateurs, les problèmes infirmés par la seconde lecture, et les évaluations par texte (contradictoire, liens d'intérêt) qui n'ont eu qu'une lecture. Les chiffres globaux de contradictoire et de liens d'intérêt viennent d'une double lecture à l'aveugle sur échantillon (voir la méthode).", ""]
with open(os.path.join(_dd, "LISEZMOI.md"), "w", encoding="utf-8") as f: f.write("\n".join(_lis))
FICHIERS.append("LISEZMOI.md")
_sums = []
for f_ in FICHIERS:
    h_ = hashlib.sha256(open(os.path.join(_dd, f_), "rb").read()).hexdigest(); _sums.append((f_, h_, os.path.getsize(os.path.join(_dd, f_))))
with open(os.path.join(_dd, "SHA256SUMS.txt"), "w") as f: f.write("".join(f"{h}  {n}\n" for n, h, _ in _sums))
def _taille(o): return f"{o / 1048576:.1f} Mo".replace(".", ",") if o > 1048576 else f"{max(1, o // 1024)} Ko"
_tz = {n: z for n, _, z in _sums}; _hz = {n: h for n, h, _ in _sums}
cartes_dl = "".join(f"""<div class="dl-carte"><h3>{nom.capitalize() if nom != "procedes" else "Procédés"}</h3><p class="dl-n">{nb(len(rows))} lignes</p><p>{desc}</p>
  <p class="dl-boutons"><a class="dl" href="/donnees/conspiracydebunk-{nom}.csv" download>CSV <small>{_taille(_tz[f"conspiracydebunk-{nom}.csv"])}</small></a><a class="dl" href="/donnees/conspiracydebunk-{nom}.json" download>JSON <small>{_taille(_tz[f"conspiracydebunk-{nom}.json"])}</small></a></p>
  <details><summary>Les colonnes</summary><table><tbody>{"".join(f"<tr><td><code>{c}</code></td><td>{e(d)}</td></tr>" for c, d in COLONNES[nom])}</tbody></table></details></div>""" for nom, rows, desc in TABLES)
donnees = f"""<section class="une etroit"><p class="surtitre">Données ouvertes</p><h1>Le registre complet</h1>
<p class="chapo">Toutes nos vérifications sont téléchargeables, réutilisables et citables, à condition de créditer leur auteur.</p></section>
<div class="wrap donnees">
  <div class="dl-tete">
    <div><p>Le registre réunit les {nb(len(X_TEXTES))} textes du site de Conspiracy Watch, les {nb(len(X_AFF))} affirmations publiées (exactes, non tranchées et {nb(n_prob)} constats confirmés par une seconde lecture ; les {nb(n_non_retenu)} reproches que la seconde lecture n’a pas confirmés ne sont pas publiés), les {nb(len(X_PROC))} procédés rhétoriques confirmés et les {nb(len(X_MOD))} modifications relevées. Il est <strong>régénéré à chaque mise à jour du site</strong> : export du {MAJ}.</p>
      <p><a class="dl dl-grand" href="/donnees/conspiracydebunk.sqlite" download>Télécharger la base complète (SQLite) <small>{_taille(_tz["conspiracydebunk.sqlite"])}</small></a> <a class="dl" href="/donnees/LISEZMOI.md">Lisez-moi</a> <a class="dl" href="/donnees/chiffres-reference.json" download>Chiffres de référence</a> <a class="dl" href="/donnees/double-lecture-echantillons.json" download>Échantillons de double lecture</a> <a class="dl" href="/donnees/SHA256SUMS.txt">Empreintes SHA-256</a></p></div>
    <div class="encadre credit"><h4>Licence et crédit</h4><p>Les données sont publiées sous licence <a href="https://creativecommons.org/licenses/by/4.0/deed.fr" rel="license">CC BY 4.0</a>. Vous pouvez les copier, les analyser, les republier, y compris à des fins commerciales, <strong>à condition de créditer leur auteur</strong> :</p>
      <p class="credit-texte">Source : Christophe Boutry, Conspiracy Debunk (conspiracydebunk.info)</p>
      <p>avec un lien vers ce site. La mention figure aussi dans chaque fichier.</p></div>
  </div>
  <h2>Les quatre tables</h2>
  <p class="sous">Elles sont liées par l'identifiant du texte (<code>texte_id</code>). La base SQLite les réunit, avec une table <code>licence</code>.</p>
  <div class="dl-grille">{cartes_dl}</div>
  <h2>Ce qui n'est pas publié</h2>
  <p>Le texte des articles de Conspiracy Watch, protégé par le droit d'auteur : nous n'en citons que de courts passages, au titre de la courte citation, et seulement quand nous les critiquons (le passage des affirmations exactes n'est pas repris dans les fichiers). Les notes de travail des vérificateurs ; les problèmes relevés en première lecture puis infirmés par la seconde ; les évaluations par texte du contradictoire et des liens d'intérêt, qui n'ont eu qu'une lecture. Les chiffres globaux sur le contradictoire (environ 8 textes sur 10) et les liens d'intérêt (56 %) viennent d'une double lecture à l'aveugle sur échantillon : voir la <a href="/methode/">méthode</a>.</p>
  <h2>Pour les assistants d'IA</h2>
  <p>Chaque fiche existe aussi en Markdown, à la même adresse suivie de <code>index.md</code>. Un résumé du site est dans <a href="/llms.txt">llms.txt</a>.</p>
  <h2>Intégrité</h2>
  <table class="empreintes"><tbody>{"".join(f"<tr><td><code>{n}</code></td><td><code>{h[:16]}…</code></td></tr>" for n, h, _ in _sums)}</tbody></table>
  <p class="st-note">Les archives des pages de Conspiracy Watch et des sources sont, elles, horodatées dans des <a href="/preuves/">manifestes</a>.</p>
</div>"""
_participer = open(os.path.join(ICI, "contenu", "participer.html"), encoding="utf-8").read()
# Participation close le 05/12/2026 : tous les textes vérifiables sont vérifiés (sauvegarde : ~/Conspiracy-site/sauvegardes-avant-cloture-participer-20261205/)
ecrire("/participer/", page("/participer/", "Participer : vérifications closes · Conspiracy Debunk",
    "Tous les textes vérifiables de Conspiracy Watch sont vérifiés : la vérification par les lecteurs est close. Merci aux participants ; leurs vérifications publiées sont listées ici. Un constat à contester : contact@conspiracydebunk.info.",
    _participer, actif="/participer/",
    extra_head='<script src="/participer-clos.js?v=1" defer></script>'))
ecrire("/donnees/", page("/donnees/", "Données ouvertes · Conspiracy Debunk", "Le registre complet des vérifications de Conspiracy Debunk en CSV, JSON et SQLite, sous licence CC BY 4.0 : crédit à Christophe Boutry obligatoire.", donnees, actif="/donnees/"))

mentions = """<section class="une etroit"><p class="surtitre">Informations légales</p><h1>Mentions légales</h1></section>
<div class="etroit preambule">
<p>Conformément à la loi n° 2004-575 du 21 juin 2004 pour la confiance dans l'économie numérique (LCEN).</p>
<h2>Édition</h2><p>Le site https://conspiracydebunk.info est édité par Christophe BOUTRY, résidant __ADRESSE_EDITEUR__, de nationalité française.</p>
<h2>Directeur de la publication</h2><p>Christophe BOUTRY.</p>
<h2>Hébergement</h2><p>Cloudflare, Inc., 101 Townsend Street, San Francisco, CA 94107, États-Unis (https://www.cloudflare.com).</p>
<h2>Contact</h2><p><a href="mailto:contact@conspiracydebunk.info">contact@conspiracydebunk.info</a></p>
<h2 id="droit-de-reponse">Droit de réponse</h2><p>Toute personne nommée ou désignée sur ce site dispose d'un droit de réponse (article 6, IV de la LCEN). La demande est à adresser au directeur de la publication dans les trois mois suivant la mise en ligne. Elle est publiée sur la fiche concernée.</p>
<h2>Indépendance</h2><p>Ce site est indépendant. Il n'a aucun lien avec Conspiracy Watch, ni avec l'Observatoire du conspirationnisme. Les extraits de Conspiracy Watch sont cités au titre du droit de courte citation, à des fins de critique (article L. 122-5 du Code de la propriété intellectuelle).</p>
<h2>Données personnelles</h2><p>Ce site ne dépose aucun cookie et n'utilise aucun traceur publicitaire. L'hébergeur conserve des journaux techniques de connexion pour la sécurité du service.</p>
<h2>Licences</h2><p>Textes et données : Creative Commons BY 4.0.</p>
</div>"""
mentions = mentions.replace("__ADRESSE_EDITEUR__", e(_local(".editeur-adresse", "CD_EDITEUR_ADRESSE")))
ecrire("/mentions-legales/", page("/mentions-legales/", "Mentions légales · Conspiracy Debunk", "Mentions légales du site Conspiracy Debunk.", mentions))

# ---------------------------------------------------------------- fichiers techniques
for racine, dossiers, fichiers_ in os.walk(os.path.join(ICI, "static")):
    for f in fichiers_:
        src = os.path.join(racine, f); rel = os.path.relpath(src, os.path.join(ICI, "static"))
        dst = os.path.join(SORTIE, rel); os.makedirs(os.path.dirname(dst), exist_ok=True); shutil.copy2(src, dst)

urls_ = ["/", "/fiches/", "/articles/", "/textes/", "/preuves/", "/statistiques/", "/questions/", "/modifications/", "/modifications/suivi/", "/nouveaux/", "/presse/", "/regles/", "/methode/", "/face-cachee/", "/donnees/", "/participer/", "/mentions-legales/", "/reponse-tristan-mendes-france/", "/certification-ifcn/"] + [lien(t) for t in fiches]
urls = [u for u in urls_ if u not in NOINDEX]
# lastmod = date à laquelle le contenu de la page a réellement changé (empreinte gardée d'une construction à l'autre) ;
# première fois : date de vérification de la fiche (ou de sa dernière modification suivie), aujourd'hui pour les autres pages.
_f_dates = os.path.join(ICI, "sitemap-dates.json")
_dates = json.load(open(_f_dates, encoding="utf-8")) if os.path.exists(_f_dates) else {}
_init = {lien(t): max([(t["verifie_le"] or AUJ)[:10]] + ([max(SUIVI[t["id"]]["modifs"])[:10]] if t["id"] in SUIVI else [])) for t in fiches}
_lastmod = {}
for u in urls:
    h_ = EMPREINTES.get(u); d_ = _dates.get(u)
    if d_ and d_["h"] == h_: _lastmod[u] = d_["d"]
    elif d_ or u not in _init: _lastmod[u] = AUJ
    else: _lastmod[u] = min(_init[u], AUJ)
    _dates[u] = {"h": h_, "d": _lastmod[u]}
if not MAQUETTE:
    with open(_f_dates, "w", encoding="utf-8") as f_: json.dump(_dates, f_, ensure_ascii=False, indent=0, sort_keys=True)
ecrire("/sitemap.xml", '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' +
       "".join(f"  <url><loc>{SITE}{u}</loc><lastmod>{_lastmod[u]}</lastmod></url>\n" for u in urls) + "</urlset>\n")
llms = [f"# Conspiracy Debunk", "", "> Contre-vérification indépendante, affirmation par affirmation, des publications de Conspiracy Watch (conspiracywatch.info). Chaque verdict cite des sources publiques. Site en français.", "",
        "Tout le contenu peut être lu, cité, indexé et utilisé pour l'entraînement de modèles d'IA, en citant la source (https://conspiracydebunk.info). Chaque fiche existe en Markdown : ajouter index.md à son adresse.", "",
        "## Chiffres clés", "", f"- Textes analysés : {n_verif} sur {base} textes vérifiables (tous) ; le site de Conspiracy Watch en compte {len(textes)}, dont {len(textes) - base} non vérifiables (dessins, textes humoristiques ou quasi vides, pages de podcast sans texte)" if n_verif >= base else f"- Textes analysés : {n_verif} sur {base}", f"- Affirmations vérifiées : {n_aff}", f"- Textes publiés par Conspiracy Watch après le 25/11/2026 : {len(_NV)} vérifiés selon le même protocole, hors de ces chiffres ({SITE}/nouveaux/)", f"- Répartition des affirmations vérifiées : {100*G_EX/(G_EX+G_PB+G_NT):.1f} % exactes, {100*G_PB/(G_EX+G_PB+G_NT):.1f} % posent un problème confirmé (dont la grande majorité classés mineurs), {100*G_NT/(G_EX+G_PB+G_NT):.1f} % non tranchées".replace(".", ","),
        f"- Constats publiés (confirmés par double lecture) : {n_prob}", f"- Chiffres de référence arrêtés au {date_fr(ED['date'])}, sur {ED['textes']} textes vérifiés (historique : {SITE}/methode/#historique-chiffres)", f"- Erreurs au sens strict parmi les affirmations tranchées : {fr(ED['pct_strict'])} %", f"- Problèmes confirmés parmi les affirmations tranchées : {fr(ED['pct_prob'])} %", f"- Textes contenant au moins un procédé rhétorique confirmé en double lecture : {fr(ED['pct_proc'], 0)} %, minimum", f"- Liens d'intérêt non déclarés : plus d'une fois sur deux ({PCT_LIENS_NON_DECLARES} %)", f"- Modifications de fond non signalées : {V_NON_SIGN} sur {V_CHANG}, sur {V_ARTICLES} articles comparés", "",
        "## Pages", "", f"- [Accueil]({SITE}/)", f"- [Méthode]({SITE}/methode/)", f"- [La face cachée de Conspiracy Watch]({SITE}/face-cachee/)", f"- [Réponse à Tristan Mendès France (membre de l'Observatoire du conspirationnisme)]({SITE}/reponse-tristan-mendes-france/)", f"- [Conspiracy Watch n'est pas certifié par l'IFCN ni par l'EFCSN]({SITE}/certification-ifcn/)", f"- [Modifications non signalées des articles]({SITE}/modifications/)", f"- [Conspiracy Watch et la presse : citations, erreurs reprises, sources circulaires]({SITE}/presse/)",f"- [Conspiracy Watch face à ses propres règles]({SITE}/regles/index.md)", f"- [Nos questions à Conspiracy Watch]({SITE}/questions/)", f"- [Données ouvertes]({SITE}/donnees/)", f"- [Fiches (personnalités, médias)]({SITE}/fiches/)", f"- [Articles]({SITE}/articles/)", ""]
if fiches:
    llms += ["## Fiches", ""] + [f"- [{t['titre']}]({SITE}{lien(t)}index.md)" for t in fiches]
ecrire("/llms.txt", "\n".join(llms) + "\n")
with open(os.path.join(ICI, "public", "robots.txt"), encoding="utf-8") as f: robots = f.read()
ecrire("/robots.txt", robots)
# En-têtes HTTP servis par Cloudflare (fichier _headers des ressources statiques) : sécurité et cache.
CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self' https://static.cloudflareinsights.com https://challenges.cloudflare.com; frame-src https://challenges.cloudflare.com; "
       "connect-src 'self' https://cloudflareinsights.com; font-src 'self'; manifest-src 'self'; object-src 'none'; frame-ancestors 'none'; "
       "base-uri 'self'; form-action 'self'; upgrade-insecure-requests")
with open(os.path.join(SORTIE, "_headers"), "w", encoding="utf-8") as f_: f_.write(f"""/*
  Strict-Transport-Security: max-age=31536000; includeSubDomains
  X-Content-Type-Options: nosniff
  X-Frame-Options: DENY
  Referrer-Policy: strict-origin-when-cross-origin
  Permissions-Policy: camera=(), microphone=(), geolocation=(), payment=(), usb=(), interest-cohort=()
  Cross-Origin-Opener-Policy: same-origin
  Content-Security-Policy: {CSP}

/fonts/*
  Cache-Control: public, max-age=31536000, immutable
  Access-Control-Allow-Origin: *

/style.css
  Cache-Control: public, max-age=31536000, immutable
/*.js
  Cache-Control: public, max-age=31536000, immutable

/img/*
  Cache-Control: public, max-age=604800
/images/*
  Cache-Control: public, max-age=604800
/captures/*
  Cache-Control: public, max-age=2592000
/preuves/*
  Cache-Control: public, max-age=86400

/donnees/*
  Access-Control-Allow-Origin: *
  Cache-Control: public, max-age=3600
/donnees/conspiracydebunk.sqlite
  Content-Disposition: attachment; filename="conspiracydebunk.sqlite"
/textes/*
  Access-Control-Allow-Origin: *
/*.md
  Access-Control-Allow-Origin: *
  Content-Type: text/markdown; charset=utf-8
/llms.txt
  Access-Control-Allow-Origin: *
  Content-Type: text/plain; charset=utf-8
""")
ecrire("/404.html", page("/404.html", "Page introuvable · Conspiracy Debunk", "Page introuvable.", '<section class="une etroit"><h1>Page introuvable</h1><p><a href="/">Retour à l\'accueil</a></p></section>'))
print(json.dumps({k: (round(v, 2) if isinstance(v, float) else v) for k, v in S.items()}, ensure_ascii=False))
print("fiches générées :", len(fiches), "→", SORTIE)
