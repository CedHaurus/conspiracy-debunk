"""Recalcule, à partir des seules données publiques, les chiffres « sans contradictoire » et
« liens d'intérêt non déclarés » de Conspiracy Debunk, et la concordance entre les deux lectures.

Usage :
  python3 recalculer_chiffres.py                      # télécharge le fichier sur conspiracydebunk.info
  python3 recalculer_chiffres.py double-lecture-echantillons.json

Méthode :
  - chaque échantillon est tiré au sort par strate (selon la première lecture des liens d'intérêt) ;
  - un taux = somme pondérée des cas / somme pondérée des cas éligibles, le poids d'un texte étant
    l'effectif de sa strate divisé par le nombre de textes tirés dans cette strate ;
  - l'estimation d'ensemble additionne les totaux pondérés des deux échantillons ;
  - la concordance est le kappa de Cohen entre première et seconde lecture (textes non pondérés).
"""
import json, sys, urllib.request

URL = "https://conspiracydebunk.info/donnees/double-lecture-echantillons.json"
SANS_CONTRADICTOIRE = {"non sollicitée", "réponse publique ignorée"}


def charger():
    if len(sys.argv) > 1:
        return json.load(open(sys.argv[1], encoding="utf-8"))
    with urllib.request.urlopen(urllib.request.Request(URL, headers={"User-Agent": "recalcul"})) as r:
        return json.loads(r.read())


def valeurs(t, lecture):
    v = dict(t[lecture])
    if lecture == "seconde_lecture" and "correction_apres_lecture" in t:
        v.update({k: x for k, x in t["correction_apres_lecture"].items() if k in v})
    return v


CHIFFRES = {
    "sans contradictoire": (lambda v: v["reponse_personne"] in SANS_CONTRADICTOIRE,
                            lambda v: v["reponse_personne"] != "sans objet"),
    "liens d'intérêt non déclarés": (lambda v: v["liens_interet"] == "lien non déclaré",
                                     lambda v: v["liens_interet"] in ("lien non déclaré", "lien déclaré")),
}


def totaux(ech, lecture, cas, eligible):
    num = den = 0.0
    for t in ech["textes"]:
        s = ech["strates"][t["strate"]]
        w = s["effectif"] / s["tires"]
        v = valeurs(t, lecture)
        num += w * cas(v)
        den += w * eligible(v)
    return num, den


def kappa(paires):
    n = len(paires)
    cats = {a for a, _ in paires} | {b for _, b in paires}
    po = sum(a == b for a, b in paires) / n
    pe = sum((sum(a == c for a, _ in paires) / n) * (sum(b == c for _, b in paires) / n) for c in cats)
    return po, (po - pe) / (1 - pe), n


def main():
    d = charger()
    for nom, (cas, eligible) in CHIFFRES.items():
        print(f"\n{nom}")
        N = D = 0.0
        for ech in d["echantillons"]:
            n1, d1 = totaux(ech, "premiere_lecture", cas, eligible)
            n2, d2 = totaux(ech, "seconde_lecture", cas, eligible)
            N += n2; D += d2
            print(f"  échantillon du {ech['date']} : 1re lecture {100 * n1 / d1:.1f} %, seconde lecture {100 * n2 / d2:.1f} %")
        print(f"  ensemble (seconde lecture) : {100 * N / D:.1f} %")
    print("\nConcordance entre les deux lectures (kappa de Cohen)")
    for ech in d["echantillons"]:
        T = ech["textes"]
        pc = [(t["premiere_lecture"]["reponse_personne"] in SANS_CONTRADICTOIRE, t["seconde_lecture"]["reponse_personne"] in SANS_CONTRADICTOIRE)
              for t in T if "sans objet" not in (t["premiere_lecture"]["reponse_personne"], t["seconde_lecture"]["reponse_personne"])]
        pl = [(t["premiere_lecture"]["liens_interet"], t["seconde_lecture"]["liens_interet"]) for t in T]
        for lib, p in (("contradictoire (oui/non)", pc), ("liens d'intérêt (3 catégories)", pl)):
            po, k, n = kappa(p)
            print(f"  {ech['date']} · {lib} : accord {100 * po:.0f} %, kappa {k:.2f} (n = {n})")


if __name__ == "__main__":
    main()
