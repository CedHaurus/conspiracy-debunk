// Bouton « Retour à la recherche » : revient à la dernière liste consultée, avec ses filtres.
(function () {
  const a = document.querySelector("[data-retour]"); if (!a) return;
  try {
    const d = sessionStorage.getItem("cd-derniere-liste");
    if (d && new URL(d, location.href).origin === location.origin) a.href = d;
  } catch (e) {}
})();

// Arrivée depuis une recherche (?s=mot) : surligne le passage dans la page et y descend.
(function () {
  const terme = new URLSearchParams(location.search).get("s");
  if (!terme || terme.trim().length < 3) return;
  const norm = s => s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase();
  const cible = norm(terme.trim());
  const zone = document.querySelector("main") || document.body;
  const marche = document.createTreeWalker(zone, NodeFilter.SHOW_TEXT, {
    acceptNode: n => n.parentElement.closest("script,style,nav,header,footer,.fiche-outils,mark.trouve") ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_ACCEPT
  });
  const noeuds = []; let n; while ((n = marche.nextNode())) noeuds.push(n);
  let premier = null, total = 0;
  for (const t of noeuds) {
    const brut = t.nodeValue;
    // normalisation caractère par caractère pour garder les positions du texte d'origine
    let plat = "", pos = [];
    for (let i = 0; i < brut.length; i++) { const c = norm(brut[i]); for (const _ of c) pos.push(i); plat += c; }
    let i = plat.indexOf(cible); if (i < 0) continue;
    const frag = document.createDocumentFragment(); let dernier = 0;
    while (i >= 0) {
      const d = pos[i], f = pos[i + cible.length - 1] + 1;
      frag.append(brut.slice(dernier, d));
      const m = document.createElement("mark"); m.className = "trouve"; m.textContent = brut.slice(d, f); frag.append(m);
      premier = premier || m; total++; dernier = f;
      i = plat.indexOf(cible, i + cible.length);
    }
    frag.append(brut.slice(dernier)); t.replaceWith(frag);
  }
  if (!premier) return;
  for (let p = premier.parentElement; p; p = p.parentElement) if (p.tagName === "DETAILS") p.open = true;
  const bandeau = document.createElement("div"); bandeau.className = "bandeau-recherche";
  bandeau.innerHTML = `<span>${total} passage${total > 1 ? "s" : ""} contenant « <b></b> »</span><button type="button">Suivant ↓</button>`;
  bandeau.querySelector("b").textContent = terme.trim();
  document.body.append(bandeau);
  const marks = [...document.querySelectorAll("mark.trouve")]; let k = 0;
  const aller = (doux) => { marks.forEach(m => m.classList.remove("actif")); marks[k].classList.add("actif"); marks[k].scrollIntoView({ block: "center", behavior: doux ? "smooth" : "auto" }); };
  bandeau.querySelector("button").addEventListener("click", () => { k = (k + 1) % marks.length; aller(true); });
  // les images chargées après coup décalent la page : on recentre après le chargement complet, sauf si le lecteur a déjà défilé
  let bouge = false; addEventListener("wheel", () => bouge = true, { once: true, passive: true }); addEventListener("touchmove", () => bouge = true, { once: true, passive: true });
  setTimeout(() => aller(false), 300);
  const recentrer = () => { if (!bouge) aller(false); };
  if (document.readyState === "complete") setTimeout(recentrer, 400); else addEventListener("load", () => setTimeout(recentrer, 100));
  setTimeout(recentrer, 1500);
})();

// Menu sur téléphone : ouvre et ferme le menu et la recherche.
(function () {
  const b = document.querySelector(".bouton-menu"); if (!b) return;
  b.addEventListener("click", () => {
    const ouvert = document.body.classList.toggle("menu-ouvert");
    b.setAttribute("aria-expanded", ouvert ? "true" : "false");
    b.querySelector(".lib-menu").textContent = ouvert ? "Fermer" : "Menu";
    if (ouvert) { const i = document.querySelector("#recherche-entete input"); if (i && matchMedia("(min-width:761px)").matches) i.focus(); }
  });
  addEventListener("keydown", e => { if (e.key === "Escape" && document.body.classList.contains("menu-ouvert")) b.click(); });
})();

// Menu à volets : un seul ouvert à la fois ; Échap, clic ailleurs ou sortie au clavier le ferment.
(function () {
  const nav = document.getElementById("menu-principal"); if (!nav) return;
  const boutons = [...nav.querySelectorAll(".volet > button")];
  const fermer = sauf => boutons.forEach(b => { if (b !== sauf) b.setAttribute("aria-expanded", "false"); });
  const large = matchMedia("(min-width:901px)");
  boutons.forEach(b => b.addEventListener("click", () => {
    const ouvrir = b.getAttribute("aria-expanded") !== "true";
    fermer(b); b.setAttribute("aria-expanded", String(ouvrir));
  }));
  document.addEventListener("click", e => { if (large.matches && !e.target.closest(".volet")) fermer(); });
  nav.addEventListener("focusout", e => { if (large.matches && e.relatedTarget && !nav.contains(e.relatedTarget)) fermer(); });
  document.addEventListener("keydown", e => {
    if (e.key !== "Escape") return;
    const b = boutons.find(x => x.getAttribute("aria-expanded") === "true");
    if (b) { fermer(); if (large.matches) b.focus(); }
  });
  large.addEventListener("change", () => fermer());
})();
