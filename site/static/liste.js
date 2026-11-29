(async function () {
  const racine = document.querySelector(".liste-textes");
  const base = racine.dataset.base; // "fiches", "articles" ou "" (tous)
  const liste = document.getElementById("liste"), compte = document.getElementById("compte");
  const q = document.getElementById("q"), plus = document.getElementById("plus");
  // Recherche par adresse : une adresse de Conspiracy Watch collée mène à notre page sur ce texte
  const brut = (new URLSearchParams(location.search).get("q") || "").trim();
  const parAdresse = /conspiracywatch\.info|^https?:\/\/|^www\.|^(web\.)?archive\./i.test(brut);
  if (parAdresse && await (async () => {
    const nb = n => n.toLocaleString("fr-FR");
    const montrer = (titre, texte) => {
      const b = document.createElement("div"); b.className = "pa-resultat"; b.setAttribute("role", "status");
      b.innerHTML = `<h2></h2><p></p><p class="pa-suite"><a href="/">Retour à l'accueil</a> · <a href="/textes/">Tous les textes vérifiés</a></p>`;
      b.querySelector("h2").textContent = titre; b.querySelector("p").innerHTML = texte;
      racine.prepend(b);
    };
    let u = brut.replace(/^https?:\/\/web\.archive\.org\/web\/[^/]+\//i, "");
    if (!/conspiracywatch\.info/i.test(u)) {
      if (/archive\.(ph|today|is|md|li|vn|fo)\//i.test(u)) montrer("Lien d'archive raccourci", "Nous ne pouvons pas lire ce type de lien. Collez plutôt l'adresse d'origine de l'article sur conspiracywatch.info.");
      else montrer("Ce n'est pas une adresse de Conspiracy Watch", "Collez l'adresse d'un article ou d'une fiche publié sur conspiracywatch.info, ou cherchez par mot-clé.");
      return false;
    }
    u = u.replace(/^.*?conspiracywatch\.info\/?/i, "").split(/[?#]/)[0];
    try { u = encodeURI(decodeURI(u)); } catch (e) {}
    const cle = u.replace(/\/+$/, "").replace(/\.html?$/i, "").replace(/\//g, "-").toLowerCase().replace(/[^a-z0-9_-]+/g, "-").replace(/^-+|-+$/g, "");
    const A = await (await fetch("/textes/adresses.json")).json();
    const r = cle && A.t[cle];
    if (r && r[1] === "v") { location.replace(r[0]); return true; }
    const titre = !r ? "" : /^«/.test(r[2]) ? r[2] : `« ${r[2]} »`;
    const esc = x => x.replace(/[&<>"]/g, c => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
    if (r && r[1] === "a") montrer("Pas encore vérifié", `Ce texte de Conspiracy Watch, ${esc(titre)}, n'a pas encore été vérifié. Encore <b>${nb(A.reste)}</b> textes à analyser : le site est mis à jour à chaque nouvelle vague.`);
    else if (r) montrer("Hors du champ de vérification", `Ce texte, ${esc(titre)}, est un dessin, une page d'humour ou une page sans contenu à vérifier : nous ne le vérifions pas.`);
    else if (!cle) montrer("Adresse incomplète", "C'est l'adresse de l'accueil de Conspiracy Watch. Collez celle d'un article ou d'une fiche.");
    else if (/^en-/.test(cle)) montrer("Version anglaise", "Nous vérifions les textes en français de Conspiracy Watch. Cherchez la version française de cet article, ou cherchez par mot-clé.");
    else montrer("Texte introuvable", "Cette adresse ne correspond à aucun texte de notre copie du site de Conspiracy Watch, faite le 25 novembre 2026. Il s'agit peut-être d'une page de rubrique, ou d'un texte publié depuis.");
    return false;
  })()) return;
  let data = await (await fetch("/textes/index.json")).json();
  if (base === "fiches") data = data.filter(t => t.g !== "article");
  if (base === "articles") data = data.filter(t => t.g === "article");

  const STRICT = ["erreur", "source contraire", "citation tronquée"];
  const groupes = [...document.querySelectorAll(".selecteur")];
  const etat = {};
  const params = new URLSearchParams(location.search);
  groupes.forEach(g => { etat[g.dataset.groupe] = params.get(g.dataset.groupe) || ""; });
  const triSel = document.getElementById("tri"); triSel.value = params.get("tri") || "";
  const actifs = document.getElementById("actifs"), nbActifs = document.getElementById("nb-actifs");
  const libelle = (g, v) => { const b = document.querySelector(`.selecteur[data-groupe="${g}"] button[data-v="${CSS.escape(v)}"]`); return b ? b.firstChild.textContent : v; };
  if (Object.entries(etat).some(([g, v]) => v && g !== "theme")) document.querySelector("details.affiner").open = true;
  q.value = parAdresse ? "" : (params.get("q") || "");
  const constatSeul = params.get("constat") === "1";

  const tests = {
    type: (t, v) => t.g === v,
    gravite: (t, v) => v === "grave" ? t.w === "grave" : v === "mg" ? (t.w === "grave" || t.w === "moyenne") : v === "mineure" ? t.w === "mineure" : v === "ras" ? t.p === 0 : true,
    probleme: (t, v) => v === "strict" ? t.v.some(x => STRICT.includes(x)) : v === "citation" ? t.v.some(x => x === "citation tronquée" || x === "source contraire") : t.v.includes(v),
    rubrique: (t, v) => t.e.includes(v),
    periode: (t, v) => t.a === v,
    theme: (t, v) => t.th.includes(v),
    sources: (t, v) => v === "maison" ? (t.au === "fort" || t.au === "entourage") : t.au === v,
    procede: (t, v) => v === "oui" ? (t.pr || []).length > 0 : (t.pr || []).includes(v),
  };
  const norm = s => s.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();
  // Texte intégral des pages (constats, citations, sources, procédés), chargé à la première recherche.
  let corps = null, corpsNorm = null, chargement = null;
  function chargerCorps() {
    if (!chargement) chargement = fetch("/textes/recherche.json").then(r => r.json()).then(j => {
      corps = j; corpsNorm = {}; for (const k in j) corpsNorm[k] = norm(j[k]); rendre(true);
    });
    return chargement;
  }
  function extrait(t, m) {
    if (!m || !corps || !corps[t.h]) return "";
    const i = corpsNorm[t.h].indexOf(m); if (i < 0) return "";
    const brut = corps[t.h], d = Math.max(0, i - 90), f = Math.min(brut.length, i + m.length + 110);
    const net = x => esc(x).replace(/¶/g, "·");
    return `<p class="extrait-recherche">${d > 0 ? "… " : ""}${net(brut.slice(d, i))}<mark>${net(brut.slice(i, i + m.length))}</mark>${net(brut.slice(i + m.length, f))}${f < brut.length ? " …" : ""}</p>`;
  }
  const esc = s => String(s).replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const rang = { grave: 0, moyenne: 1, mineure: 2, "": 3 };
  const LIB = { personnalite: "Fiche personnalité", media: "Fiche média", article: "Article" };

  function passe(t, sauf) {
    if (constatSeul && !t.p) return false;
    const m = q.value.trim().length >= 3 ? norm(q.value.trim()) : "";
    if (m && !norm(t.t + " " + t.r).includes(m) && !(corpsNorm && corpsNorm[t.h] && corpsNorm[t.h].includes(m))) return false;
    for (const [g, v] of Object.entries(etat)) if (g !== sauf && v && !tests[g](t, v)) return false;
    return true;
  }
  function resumeOuExtrait(t) {
    const m = q.value.trim().length >= 3 ? norm(q.value.trim()) : "";
    const x = m && !norm(t.t + " " + t.r).includes(m) ? extrait(t, m) : "";
    return x || `<p>${esc(t.r)}</p>`;
  }
  let limite = 60;
  function rendre(reinit) {
    if (reinit) limite = 60;
    // boutons actifs + nombre de résultats que donnerait chaque choix
    groupes.forEach(g => {
      const nom = g.dataset.groupe;
      g.querySelectorAll("button").forEach(b => {
        const actif = (etat[nom] || "") === b.dataset.v;
        b.setAttribute("aria-pressed", actif ? "true" : "false");
        const nbEl = b.querySelector(".nb");
        if (nbEl) {
          const n = data.filter(t => passe(t, nom) && (!b.dataset.v || tests[nom](t, b.dataset.v))).length;
          nbEl.textContent = " " + n; b.disabled = n === 0 && !actif;
        }
      });
    });
    let r = data.filter(t => passe(t));
    const tri = triSel.value;
    r.sort(tri === "recent" ? (a, b) => (b.d || "").localeCompare(a.d || "")
      : tri === "az" ? (a, b) => a.t.localeCompare(b.t, "fr")
      : (a, b) => rang[a.w] - rang[b.w] || b.p - a.p);
    compte.textContent = r.length + (r.length > 1 ? " textes" : " texte");
    liste.innerHTML = r.slice(0, limite).map(t => `<a class="vignette ${t.w === "grave" ? "grave" : ""}" href="${t.h}${q.value.trim().length >= 3 ? "?s=" + encodeURIComponent(q.value.trim()) : ""}"><span class="meta">${LIB[t.g]}${t.g === "article" && t.d ? " · " + t.d.slice(0, 4) : ""} · ${t.p ? t.p + " problème" + (t.p > 1 ? "s" : "") + " sur " + t.n : "aucun problème confirmé"}</span><h3>${esc(t.t)}</h3>${resumeOuExtrait(t)}</a>`).join("");
    plus.hidden = r.length <= limite;
    const u = new URLSearchParams();
    for (const [g, v] of Object.entries(etat)) if (v) u.set(g, v);
    if (tri) u.set("tri", tri);
    const choisis = Object.entries(etat).filter(([g, v]) => v);
    actifs.hidden = !choisis.length;
    actifs.innerHTML = choisis.map(([g, v]) => `<button type="button" data-g="${g}">${esc(libelle(g, v))}</button>`).join("") + (choisis.length > 1 ? '<button type="button" class="effacer" data-g="*">Tout effacer</button>' : "");
    const horsTheme = choisis.filter(([g]) => g !== "theme").length;
    nbActifs.textContent = horsTheme ? String(horsTheme) : "";
    if (q.value.trim()) u.set("q", q.value.trim());
    if (constatSeul) u.set("constat", "1");
    history.replaceState(null, "", location.pathname + (u.toString() ? "?" + u : ""));
    try { sessionStorage.setItem("cd-derniere-liste", location.pathname + (u.toString() ? "?" + u : "")); } catch (e) {}
  }
  groupes.forEach(g => g.addEventListener("click", ev => {
    const b = ev.target.closest("button"); if (!b) return;
    const nom = g.dataset.groupe;
    etat[nom] = etat[nom] === b.dataset.v ? "" : b.dataset.v;
    rendre(true);
  }));
  q.addEventListener("input", () => { if (q.value.trim()) chargerCorps(); rendre(true); });
  if (q.value.trim()) chargerCorps();
  triSel.addEventListener("change", () => rendre(true));
  actifs.addEventListener("click", ev => { const b = ev.target.closest("button"); if (!b) return;
    if (b.dataset.g === "*") Object.keys(etat).forEach(k => etat[k] = ""); else etat[b.dataset.g] = "";
    rendre(true); });
  plus.addEventListener("click", () => { limite += 60; rendre(false); });
  rendre(true);
})();
