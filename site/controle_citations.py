"""Contrôle des citations : tout passage affiché après « Conspiracy Watch écrit » doit se trouver mot pour mot
dans le texte de Conspiracy Watch. Les coupes se marquent par […]. Nos propres repères (« à propos de… »,
« légende de l'image ») vont dans publication/reperes-citations.json, jamais dans l'extrait.
Lecture seule. Usage : python3 controle_citations.py
Code de sortie 1 si une citation publiée n'est pas retrouvée : la mise en ligne est alors bloquée.
Comparaison : casse, ponctuation et typographie ignorées. Les mots, eux, doivent être identiques et dans l'ordre.
Exceptions : publication/exceptions-citations.json (texte lu sur une image, dans un encadré ou un chapeau absent
des copies texte, vérifié à l'œil). Les constats « lien mort » ne sont pas contrôlés : leur extrait désigne souvent
un lien, pas une phrase ; le site les affiche sous « Lien en cause ».
Les copies des textes de Conspiracy Watch, protégées par le droit d'auteur, ne sont pas dans ce dépôt."""
import collections, glob, html, json, os, re, sqlite3, sys, unicodedata

def _local(nom, env):  # réglages locaux, hors dépôt : variable d'environnement ou fichier caché à côté du script
    v = os.environ.get(env)
    f = os.path.join(os.path.dirname(os.path.abspath(__file__)), nom)
    return v or (open(f, encoding="utf-8").read().strip() if os.path.exists(f) else sys.exit(f"{env} non défini"))

def clean(s):
    s = html.unescape(s or ''); s = re.sub(r'<[^>]+>', ' ', s); return unicodedata.normalize('NFKC', s)
def mots(s): return re.findall(r'\w+', clean(s).lower())
def sans_reperes(s):  # les copies texte contiennent des repères techniques qui coupent les phrases
    return re.sub(r'[\[(]\s*archives?\s*[\])]|\[\s*\d+\s*\]', ' ', re.sub(r'\[lien\s*:[^\]]*\]', ' ', re.sub(r'<[^>]+>', ' ', s)), flags=re.I)

def charger_textes(P, ids):
    raw = collections.defaultdict(list)
    for f in glob.glob(glob.escape(P) + '/lots/*/textes/*.txt'):
        i = os.path.basename(f)[:-4]
        if i in ids: raw[i].append(open(f, encoding='utf8', errors='replace').read())
    C = json.load(open(P + '/donnees/corpus-2026-11-25.json', encoding='utf8'))
    for pre, k in (('A', 'posts'), ('N', 'notices')):
        L = C[k]; L = L.values() if isinstance(L, dict) else L
        for p in L:
            if isinstance(p, dict) and pre + str(p.get('id')) in ids:
                raw[pre + str(p['id'])].append(' '.join(x if isinstance(x, str) else json.dumps(x, ensure_ascii=False) for x in p.values()))
    for k, v in json.load(open(P + '/consolidation/chapeaux/chapeaux-articles.json', encoding='utf8'))['chapeaux'].items():
        if k in ids: raw[k].append(str(v))
    ref = {}
    for i, L in raw.items():
        t = '\n'.join(L); ref[i] = [' ' + ' '.join(mots(t)) + ' ', ' ' + ' '.join(mots(sans_reperes(t))) + ' ', re.sub(r'\W+', '', clean(sans_reperes(t)).lower())]
    return ref

def absents(ref, extrait):
    """Morceaux de l'extrait introuvables dans le texte de CW."""
    out = []
    for s in re.split(r'\[[^\]]*\]|\(\s*…\s*\)|…|\.\.\.|[«»"“”]|\s/\s|[;:()]|https?://\S+', clean(extrait)):
        m = mots(s or '')
        if not m: continue
        x = ' ' + ' '.join(m) + ' '
        if x in ref[0] or x in ref[1]: continue
        if len(m) >= 4 and ''.join(m) in ref[2]: continue  # mot coupé par une balise dans la copie
        out.append(s.strip())
    return out

def controler(P):
    db = sqlite3.connect('file:' + _local('.registre', 'CONSPIRACY_REGISTRE') + '?mode=ro', uri=True)
    L = [('affirmations', *r) for r in db.execute("select id,texte_id,coalesce(extrait,'') from affirmations where publiable='oui' and verdict!='lien mort'")]
    L += [('procedes', *r) for r in db.execute("select id,texte_id,coalesce(extrait,'') from procedes where publiable='oui'")]
    def lire(n):
        f = f'{P}/publication/{n}'; return json.load(open(f, encoding='utf8')) if os.path.exists(f) else {}
    exc, rep = lire('exceptions-citations.json'), lire('reperes-citations.json')
    ref = charger_textes(P, {x[2] for x in L}); pb = []
    for tab, i, t, e in L:
        k = f'{tab}:{i}'
        if k in exc: continue
        if not e.strip():
            if not (rep.get(k) or '').strip(): pb.append((k, t, ['extrait vide, sans repère']))
            continue
        m = absents(ref[t], e) if t in ref else ['texte de CW absent de nos copies']
        if m: pb.append((k, t, m))
    return len(L), pb

if __name__ == '__main__':
    n, pb = controler(_local('.projet', 'CONSPIRACY_PROJET'))
    print(f'CITATIONS CONTRÔLÉES : {n} ; INTROUVABLES : {len(pb)}')
    for k, t, m in pb: print('  -', k, t, '|', ' ## '.join(m)[:200])
    sys.exit(1 if pb else 0)
