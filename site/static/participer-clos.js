// Page « Participer » close le 05/12/2026 : compteurs et liste « Publié grâce à vous ». Aucun script en ligne (CSP).
const $=id=>document.getElementById(id);
async function etat(){const r=await (await fetch('/api/etat')).json();$('n-deposes').textContent=r.deposes.toLocaleString('fr-FR');$('n-publies').textContent=(r.publies||0).toLocaleString('fr-FR');}
async function publies(){const l=await (await fetch('/api/publies')).json();if(!l.length)return;
  const esc=x=>(x||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  const fiche=u=>{const m=/conspiracywatch\.info\/(notice\/)?([^\/?#]+?)(?:\.html)?\/?(?:[?#].*)?$/.exec(u||'');return m?(m[1]?'/fiches/notice-'+m[2]+'/':'/articles/'+m[2]+'/'):u;};
  $('liste-publies').innerHTML=l.map(p=>`<li><a href="${esc(fiche(p.url))}">${esc(p.titre)}</a><span>Vérifié par ${esc(p.contributeur)} · publié le ${new Date(p.date_publication).toLocaleDateString('fr-FR')}</span></li>`).join('');}
etat();publies();
