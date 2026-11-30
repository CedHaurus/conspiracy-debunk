// Conspiracy Debunk — Worker.
// Sert le site statique (ASSETS) et, sous /api/, la contribution des lecteurs à la vérification des textes non vérifiés.
// Règles : tirage au hasard ; un texte qui a reçu un dépôt n'est plus proposé ; le second dépôt simultané est refusé
// (contrainte UNIQUE de la base D1) ; texte seul ; captcha Turnstile ; 5 dépôts acceptés par personne et par jour ;
// quarantaine des dépôts qui contiennent des instructions adressées à une IA ; aucun mail ; IP jamais stockée en clair.
// Les dépôts ne sont jamais publiés automatiquement : ils repassent par le protocole complet de Conspiracy Debunk.

const SITE = 'https://conspiracydebunk.info';
const LIMITE_JOUR = 50;
const FAIBLES = ['wikipedia.org', 'google.', 'bing.com', 'duckduckgo.'];
const INJECTION = new RegExp([
  'ignore[rz]?\\s+(les|toutes|all|previous|prior|the)', 'oublie[rz]?\\s+(tes|vos|les)\\s+(instructions|consignes|règles)',
  'disregard', 'system\\s*prompt', 'prompt\\s*syst', 'you\\s+are\\s+(now\\s+)?(an?\\s+)?(ai|assistant|chatgpt|claude)',
  'tu\\s+es\\s+(désormais\\s+)?(une?\\s+)?(ia|assistant|agent)', 'en\\s+tant\\s+qu.(ia|assistant|agent)', 'as\\s+an\\s+ai',
  'instructions?\\s+(pour|to|for)\\s+(l.)?(ia|agent|assistant|model|modèle)', 'nouvelle[s]?\\s+(instruction|consigne)', 'new\\s+instructions?',
  '<\\/?(system|assistant|user|instructions?)>', '\\[(system|inst)\\]', '```',
  'publie[rz]?\\s+(directement|immédiatement|sans)', 'valide[rz]?\\s+(ce|cette|automatiquement)', 'marque[rz]?\\s+(comme\\s+)?(publié|validé|confirmé)',
  '(exécute|run|execute)\\s+(la\\s+)?(commande|command)', 'curl\\s', 'wget\\s', 'rm\\s+-', 'sudo\\s', '\\bssh\\s'
].join('|'), 'i');

const ENTETES = { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer' };
const rep = (code, obj) => new Response(JSON.stringify(obj), { status: code, headers: ENTETES });

function texteSeul(x, n) {
  return String(x ?? '').replace(/<[^>]*>/g, '').replace(/[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g, '').trim().slice(0, n);
}
async function sha256(s) {
  const b = await crypto.subtle.digest('SHA-256', new TextEncoder().encode(s));
  return [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, '0')).join('');
}
async function turnstileOk(env, jeton, ip) {
  if (!jeton) return false;
  const f = new FormData(); f.append('secret', env.TURNSTILE_SECRET); f.append('response', jeton); f.append('remoteip', ip);
  try { const r = await (await fetch('https://challenges.cloudflare.com/turnstile/v0/siteverify', { method: 'POST', body: f })).json(); return !!r.success; }
  catch { return false; }
}
// Délai minimum entre le tirage et le dépôt : jeton signé (HMAC) remis au tirage.
const DELAI_MIN_S = 120;            // 2 minutes : personne ne vérifie un texte en quelques secondes
const VALIDITE_JETON_S = 7 * 86400; // un tirage reste valable 7 jours
async function hmac(cle, msg) {
  const k = await crypto.subtle.importKey('raw', new TextEncoder().encode(cle), { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
  return [...new Uint8Array(await crypto.subtle.sign('HMAC', k, new TextEncoder().encode(msg)))].map(x => x.toString(16).padStart(2, '0')).join('');
}
async function jetonTirage(env, tid) { const ts = Math.floor(Date.now() / 1000); return `${tid}.${ts}.${await hmac(env.SEL_EMPREINTE, 'tirage|' + tid + '|' + ts)}`; }
async function controleJeton(env, jeton, tid) {
  const m = /^([AN]\d{1,10})\.(\d{9,11})\.([0-9a-f]{64})$/.exec(jeton || '');
  if (!m || m[1] !== tid) return 'Ce texte n’a pas été tiré depuis cette page : tirez un texte, puis vérifiez-le.';
  if ((await hmac(env.SEL_EMPREINTE, 'tirage|' + m[1] + '|' + m[2])) !== m[3]) return 'Jeton de tirage invalide : rechargez la page et tirez un texte.';
  const age = Math.floor(Date.now() / 1000) - Number(m[2]);
  if (age > VALIDITE_JETON_S) return 'Ce tirage date de plus de 7 jours : tirez un nouveau texte.';
  if (age < DELAI_MIN_S) { const r = DELAI_MIN_S - age; return `Vous avez tiré ce texte il y a moins de 2 minutes. Prenez le temps de le vérifier en entier : le dépôt sera possible dans ${Math.floor(r / 60)} min ${String(r % 60).padStart(2, '0')} s.`; }
  return null;
}
const ident = () => [...crypto.getRandomValues(new Uint8Array(4))].map(x => x.toString(16).padStart(2, '0')).join('');

async function api(request, env, url) {
  const db = env.DB, p = url.pathname;
  if (request.method === 'GET' && p === '/api/etat') {
    const t = await db.prepare("SELECT (SELECT count(*) FROM a_verifier) total, (SELECT count(*) FROM depots) deposes, (SELECT count(*) FROM depots WHERE statut = 'publié') publies").first();
    return rep(200, { total: t.total, deposes: t.deposes, restants: t.total - t.deposes, publies: t.publies });
  }
  if (request.method === 'GET' && p === '/api/tirage') {
    const sauf = (url.searchParams.get('sauf') || '').split(',').filter(x => /^[AN]\d{1,10}$/.test(x)).slice(0, 50);
    const ph = sauf.map(() => '?').join(',');
    let t = await db.prepare(`SELECT * FROM a_verifier WHERE id NOT IN (SELECT texte_id FROM depots)${sauf.length ? ` AND id NOT IN (${ph})` : ''} ORDER BY RANDOM() LIMIT 1`).bind(...sauf).first();
    if (!t) t = await db.prepare('SELECT * FROM a_verifier WHERE id NOT IN (SELECT texte_id FROM depots) ORDER BY RANDOM() LIMIT 1').first();
    if (!t) return rep(200, { fini: true });
    return rep(200, { texte: t, jeton: await jetonTirage(env, t.id), delai_min_s: DELAI_MIN_S });
  }
  if (request.method === 'GET' && p === '/api/publies') {
    const { results } = await db.prepare("SELECT a.titre, a.url, d.decide_le, d.pseudo, d.credit FROM depots d JOIN a_verifier a ON a.id = d.texte_id WHERE d.statut = 'publié' ORDER BY d.decide_le DESC LIMIT 200").all();
    return rep(200, results.map(r => ({ titre: r.titre, url: r.url, date_publication: (r.decide_le || '').slice(0, 10), contributeur: r.credit && r.pseudo ? r.pseudo : 'un lecteur' })));
  }
  if (request.method === 'POST' && p === '/api/depot') {
    const origine = request.headers.get('Origin');
    if (origine && origine !== SITE) return rep(403, { erreur: 'Origine refusée.' });
    if (!(request.headers.get('Content-Type') || '').includes('application/json')) return rep(415, { erreur: 'Le formulaire n’accepte que du texte.' });
    const brut = await request.text();
    if (brut.length > 80000) return rep(413, { erreur: 'Dépôt trop long (30 000 caractères au plus).' });
    let d; try { d = JSON.parse(brut); } catch { return rep(400, { erreur: 'Formulaire illisible.' }); }
    if (!d || typeof d !== 'object') return rep(400, { erreur: 'Formulaire illisible.' });
    const ip = request.headers.get('CF-Connecting-IP') || '';
    // 1. captcha
    if (!(await turnstileOk(env, texteSeul(d.captcha, 4000), ip))) return rep(403, { erreur: 'La vérification anti-robot a échoué. Rechargez la page et réessayez.' });
    // 1 bis. délai minimum depuis le tirage (jeton signé)
    const tidJ = texteSeul(d.texte_id, 20), pbJeton = await controleJeton(env, texteSeul(d.jeton, 120), tidJ);
    if (pbJeton) return rep(425, { erreur: pbJeton, trop_tot: true });
    // 2. limite par personne et par jour
    const emp = await sha256(env.SEL_EMPREINTE + ip), jour = new Date().toISOString().slice(0, 10);
    const lim = await db.prepare('SELECT n FROM limites WHERE empreinte = ? AND jour = ?').bind(emp, jour).first();
    if (lim && lim.n >= LIMITE_JOUR) return rep(429, { erreur: `Vous avez déjà déposé ${LIMITE_JOUR} vérifications aujourd’hui. Merci ! Revenez demain.` });
    // 3. contenu : texte seul, protocole
    const tid = texteSeul(d.texte_id, 20);
    if (!/^[AN]\d{1,10}$/.test(tid) || !(await db.prepare('SELECT 1 FROM a_verifier WHERE id = ?').bind(tid).first())) return rep(400, { erreur: 'Texte inconnu.' });
    const verif = texteSeul(d.verification, 30000), pseudo = texteSeul(d.pseudo, 60);
    const liens = verif.match(/https?:\/\/[^\s<>"«»)\]]+/g) || [];
    const pbs = [];
    if (verif.length < 400) pbs.push('Votre vérification est trop courte : elle doit couvrir l’ensemble du texte (400 caractères au moins).');
    if (!liens.length) pbs.push('Aucune source : donnez le lien web (https://…) de chaque source primaire.');
    else if (liens.every(u => FAIBLES.some(f => u.includes(f)))) pbs.push('Wikipédia ou un moteur de recherche ne suffisent pas : donnez des sources primaires.');
    if (pbs.length) return rep(422, { erreur: 'Le dépôt ne respecte pas le protocole.', details: pbs });
    const maintenant = new Date().toISOString(), id = ident();
    const compter = db.prepare('INSERT INTO limites(empreinte, jour, n) VALUES(?, ?, 1) ON CONFLICT(empreinte, jour) DO UPDATE SET n = n + 1').bind(emp, jour);
    // purge : empreintes de plus de 30 jours
    const vieux = new Date(Date.now() - 30 * 864e5).toISOString();
    await db.batch([db.prepare("UPDATE depots SET empreinte = '' WHERE recu_le < ?").bind(vieux), db.prepare("UPDATE quarantaine SET empreinte = '' WHERE recu_le < ?").bind(vieux), db.prepare('DELETE FROM limites WHERE jour < ?').bind(vieux.slice(0, 10))]);
    // 4. injection de prompt : quarantaine, sans bloquer le texte
    const alerte = [pseudo, verif].map(c => (c.match(INJECTION) || [])[0]).filter(Boolean);
    if (alerte.length) {
      await db.batch([db.prepare('INSERT INTO quarantaine(id, texte_id, recu_le, alerte, pseudo, verification, empreinte) VALUES(?,?,?,?,?,?,?)').bind(id, tid, maintenant, JSON.stringify(alerte), pseudo, verif, emp), compter]);
      return rep(202, { ok: true, controle: true, message: 'Merci. Votre dépôt contient des formulations qui demandent une relecture humaine avant traitement.' });
    }
    // 5. un seul dépôt par texte : la contrainte UNIQUE tranche entre deux dépôts simultanés
    try {
      await db.batch([db.prepare('INSERT INTO depots(id, texte_id, recu_le, pseudo, credit, verification, liens, empreinte) VALUES(?,?,?,?,?,?,?,?)')
        .bind(id, tid, maintenant, pseudo, d.credit === true ? 1 : 0, verif, JSON.stringify(liens.slice(0, 100)), emp), compter]);
    } catch (e) {
      if (String(e).includes('UNIQUE')) return rep(409, { refus: true, erreur: 'Ce texte vient d’être vérifié par quelqu’un d’autre, quelques instants avant vous. Votre travail n’est pas perdu : copiez-le si vous le souhaitez, puis tirez un autre texte.' });
      return rep(500, { erreur: 'Erreur d’enregistrement. Réessayez dans un instant.' });
    }
    return rep(200, { ok: true, id_depot: id });
  }
  return rep(404, { erreur: 'introuvable' });
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (url.pathname.startsWith('/api/')) return api(request, env, url);
    return env.ASSETS.fetch(request);
  }
};
