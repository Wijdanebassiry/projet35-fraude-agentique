"""Tableau de bord visuel, autonome (un seul fichier HTML, aucune installation, fonctionne hors connexion).
Lit les résultats déjà calculés (data/ et results/) et écrit results/dashboard_fraude.html.
Les labels (isFraud) ne servent qu'à l'évaluation : ils ne sont affichés que si « mode évaluation » est coché.

Usage (depuis la racine du projet) : python scripts/110_dashboard_html.py
"""
import json
from datetime import date
from pathlib import Path

import numpy as np
import pandas as pd

TEMPLATE = r'''<!doctype html>
<html lang="fr">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Détection de fraude multi-signaux : tableau de bord</title>
<style>
:root{--bg:#f6f6f3;--card:#fff;--ink:#1c1c1a;--mut:#66665f;--line:#e1e0da;--ok:#23857a;--warn:#d98f1e;--bad:#c93b4e;--acc:#3552d4;--soft:#eef0fa;--r:10px}
@media (prefers-color-scheme:dark){:root{--bg:#131312;--card:#1d1d1b;--ink:#ecebe5;--mut:#a4a39b;--line:#32322f;--ok:#4cc2b2;--warn:#f0b75a;--bad:#ef6f80;--acc:#93a5ff;--soft:#242840}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.5 system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
header{padding:22px 28px 6px;max-width:1180px;margin:0 auto}
h1{font-size:22px;margin:0 0 4px}
h2{font-size:17px;margin:0 0 10px}
.sub{color:var(--mut);margin:0}
main{max-width:1180px;margin:0 auto;padding:10px 28px 40px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(190px,1fr));gap:12px;margin:14px 0}
.kpi{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:12px 14px}
.kpi b{display:block;font-size:24px;line-height:1.2}
.kpi span{color:var(--mut);font-size:13px}
nav{display:flex;gap:6px;flex-wrap:wrap;margin:14px 0;border-bottom:1px solid var(--line)}
nav button{border:0;background:none;color:var(--mut);font:inherit;padding:9px 14px;cursor:pointer;border-bottom:2px solid transparent}
nav button[aria-selected=true]{color:var(--ink);border-bottom-color:var(--acc);font-weight:600}
nav button:focus-visible,.row:focus-visible,select:focus-visible,input:focus-visible,button:focus-visible{outline:2px solid var(--acc);outline-offset:2px}
section[hidden]{display:none}
.card{background:var(--card);border:1px solid var(--line);border-radius:var(--r);padding:16px 18px;margin-bottom:14px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
@media (max-width:860px){.grid2{grid-template-columns:1fr}}
.note{color:var(--mut);font-size:13.5px}
.take{background:var(--soft);border-radius:8px;padding:10px 12px;margin-top:10px}
svg{max-width:100%;height:auto;display:block}
svg text{fill:var(--ink);font:12px system-ui,sans-serif}
svg .mut{fill:var(--mut)}
svg .box{fill:var(--card);stroke:var(--line);stroke-width:1.2}
svg .boxa{fill:var(--soft);stroke:var(--acc);stroke-width:1.2}
svg .arrow{stroke:var(--mut);stroke-width:1.3;fill:none}
table{border-collapse:collapse;width:100%}
th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--line);font-size:13.5px}
th{color:var(--mut);font-weight:600;white-space:nowrap}
td.n,th.n{text-align:right;font-variant-numeric:tabular-nums}
.tools{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:10px}
select,input[type=search],.btn{font:inherit;color:var(--ink);background:var(--card);border:1px solid var(--line);border-radius:8px;padding:6px 10px}
.btn{cursor:pointer}
.btn[aria-pressed=true]{background:var(--soft);border-color:var(--acc);font-weight:600}
.badge{display:inline-block;border-radius:999px;padding:1px 9px;font-size:12px;font-weight:600;color:#fff}
.b-bloquer{background:var(--bad)}.b-verifier{background:var(--warn);color:#1c1c1a}.b-autoriser{background:var(--ok)}
.row{cursor:pointer}.row:hover,.row.sel{background:var(--soft)}
.split{display:grid;grid-template-columns:1.25fr 1fr;gap:14px;align-items:start}
@media (max-width:980px){.split{grid-template-columns:1fr}}
.detail dt{color:var(--mut);font-size:12.5px;margin-top:10px}
.detail dd{margin:2px 0 0}
.rbar{display:inline-block;height:8px;border-radius:4px;background:var(--acc);vertical-align:middle;margin-right:6px}
.pill{display:inline-block;background:var(--soft);border-radius:6px;padding:1px 7px;font-size:12.5px}
footer{color:var(--mut);font-size:12.5px;max-width:1180px;margin:0 auto;padding:0 28px 30px}
label.chk{display:flex;gap:6px;align-items:center;color:var(--mut);font-size:13.5px}
</style>
</head>
<body>
<header>
<h1>Détection de fraude transactionnelle multi-signaux</h1>
<p class="sub">Projet 35 · PaySim · workflow à faible autonomie, deux analyses parallèles (membre B) · résultats sur le jeu de test</p>
</header>
<main>
<div class="kpis" id="kpis"></div>
<nav role="tablist" id="tabs">
<button role="tab" data-t="vue" aria-selected="true">Vue d’ensemble</button>
<button role="tab" data-t="alertes" aria-selected="false">Alertes et décisions</button>
<button role="tab" data-t="couts" aria-selected="false">Coûts</button>
<button role="tab" data-t="llm" aria-selected="false">Essai du LLM</button>
<button role="tab" data-t="graphe" aria-selected="false">Apport du graphe</button>
</nav>

<section id="vue">
<div class="card"><h2>Le système</h2>
<svg viewBox="0 0 900 250" role="img" aria-label="Schéma du workflow : deux analyses en parallèle, évaluateur de risque, zone claire ou arbitre en zone grise, journal des décisions">
<defs><marker id="ar" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,0 L8,4 L0,8 z" style="fill:var(--mut)"/></marker></defs>
<rect class="box" x="10" y="95" width="110" height="50" rx="8"/><text x="65" y="124" text-anchor="middle">Transaction</text>
<rect class="boxa" x="170" y="35" width="190" height="50" rx="8"/><text x="265" y="57" text-anchor="middle">Analyste comportemental</text><text x="265" y="73" text-anchor="middle" class="mut">membre A</text>
<rect class="boxa" x="170" y="155" width="190" height="50" rx="8"/><text x="265" y="177" text-anchor="middle">Détecteur de graphe</text><text x="265" y="193" text-anchor="middle" class="mut">membre B</text>
<rect class="box" x="410" y="95" width="150" height="50" rx="8"/><text x="485" y="116" text-anchor="middle">Évaluateur de risque</text><text x="485" y="132" text-anchor="middle" class="mut">risque calibré (A)</text>
<rect class="box" x="620" y="30" width="150" height="50" rx="8"/><text x="695" y="52" text-anchor="middle">Zone claire</text><text x="695" y="68" text-anchor="middle" class="mut">décision par seuils</text>
<rect class="boxa" x="620" y="160" width="150" height="50" rx="8"/><text x="695" y="182" text-anchor="middle">Arbitre (zone grise)</text><text x="695" y="198" text-anchor="middle" class="mut">règles, outils, LLM</text>
<rect class="box" x="805" y="95" width="90" height="50" rx="8"/><text x="850" y="124" text-anchor="middle">Journal</text>
<path class="arrow" d="M120,110 L170,70" marker-end="url(#ar)"/><path class="arrow" d="M120,130 L170,170" marker-end="url(#ar)"/>
<path class="arrow" d="M360,60 L410,108" marker-end="url(#ar)"/><path class="arrow" d="M360,180 L410,132" marker-end="url(#ar)"/>
<path class="arrow" d="M560,108 L620,62" marker-end="url(#ar)"/><path class="arrow" d="M560,132 L620,182" marker-end="url(#ar)"/>
<path class="arrow" d="M770,62 L805,108" marker-end="url(#ar)"/><path class="arrow" d="M770,182 L805,132" marker-end="url(#ar)"/>
<text x="590" y="78" class="mut" text-anchor="end">risque hors zone grise</text><text x="590" y="195" class="mut" text-anchor="end">zone grise</text>
</svg>
<p class="note">Décisions possibles : <span class="badge b-autoriser">autoriser</span> <span class="badge b-verifier">vérifier</span> (revue humaine) <span class="badge b-bloquer">bloquer</span>. Si le LLM répond de façon invalide, l’arbitre se replie sur ses règles.</p></div>
<div class="grid2">
<div class="card"><h2>Où tombent les transactions du test ?</h2><div id="zonesChart"></div><p class="note" id="zonesNote"></p></div>
<div class="card"><h2>La dérive : taux de fraude par zone</h2><div id="driftChart"></div>
<div class="take" id="driftNote"></div></div>
</div>
</section>

<section id="alertes" hidden>
<div class="card">
<h2>Alertes de la zone grise</h2>
<div class="tools">
<label>Décision <select id="fDec"><option value="tous">toutes</option><option value="bloquer">bloquer</option><option value="verifier">vérifier</option></select></label>
<label>Tri <select id="fSort"><option value="p">probabilité de l’arbitre</option><option value="risque">risque calibré</option><option value="amount">montant</option></select></label>
<input type="search" id="fQ" placeholder="Rechercher un identifiant" aria-label="Rechercher un identifiant">
<label class="chk"><input type="checkbox" id="fEval"> mode évaluation (afficher la vérité terrain)</label>
</div>
<div class="split">
<div><table><thead><tr><th>Identifiant</th><th>Type</th><th class="n">Montant</th><th>Risque</th><th class="n">p arbitre</th><th>Décision</th><th id="thY" hidden>Réel</th></tr></thead><tbody id="tb"></tbody></table>
<p class="note" id="cnt"></p><button class="btn" id="more">Afficher plus</button></div>
<div class="card detail" id="detail" style="margin:0"><h2>Détail d’une décision</h2><p class="note">Clique sur une ligne pour voir pourquoi l’arbitre a décidé ainsi.</p></div>
</div>
<p class="note">Les labels (fraude ou non) ne servent qu’à évaluer le système : il ne les lit jamais pour décider.</p>
</div>
</section>

<section id="couts" hidden>
<div class="card"><h2>Coût global sur le test, selon le coût d’une revue humaine</h2>
<div class="tools" id="crBtns"></div>
<div id="costChart"></div>
<div id="costTable" style="margin-top:12px"></div>
<div class="take" id="costNote"></div></div>
</section>

<section id="llm" hidden>
<div class="card"><h2>Le vrai LLM (qwen2.5:3b via Ollama), essai exploratoire</h2>
<p class="note">100 transactions de la zone grise, avec puis sans la décision suggérée par les règles, un seul run par condition, calcul sur CPU.</p>
<div id="llmTable" style="overflow-x:auto"></div>
<div class="take" id="llmNote"></div></div>
</section>

<section id="graphe" hidden>
<div class="card"><h2>Ablation à protocole identique : PR-AUC sur le test</h2><div id="ablChart"></div>
<div class="take">Pris seul, le graphe est faible ; combiné au comportement il améliore la détection, mais ce gain vient de comptages liés à l’ancienneté des comptes, pas d’un effet de réseau : le graphe de PaySim est un ensemble d’étoiles (PageRank équivaut au degré entrant, Louvain redonne les composantes connexes).</div></div>
</section>
</main>
<footer>Généré le __DATE__ à partir de data/ et results/ · PaySim est un jeu simulé : l’heure du jour et les soldes rendent la fraude plus facile à détecter · le coût d’une revue humaine (0,5) est une hypothèse du projet.</footer>
<script id="data" type="application/json">__DATA__</script>
<script>
const $=s=>document.querySelector(s);
const D=JSON.parse($('#data').textContent);
const nf=new Intl.NumberFormat('fr-FR');
const fmt=n=>nf.format(Math.round(n));
const d1=(x,k=1)=>x.toFixed(k).replace('.',',');
const esc=s=>String(s==null?'':s).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const ZN={autoriser:'Autoriser',zone_grise:'Zone grise',bloquer:'Bloquer'};
const ZC={autoriser:'var(--ok)',zone_grise:'var(--warn)',bloquer:'var(--bad)'};
const zs=sp=>Object.fromEntries(D.zones.filter(z=>z.split===sp).map(z=>[z.zone,z]));
const zt=zs('test'), zv=zs('val');
const nTest=Object.values(zt).reduce((a,z)=>a+z.n,0);
const cg=D.cout_global, rv=cg.find(r=>r.politique.includes('vérifier')), rb=cg.find(r=>r.politique.includes('bloquer')), ra=cg.find(r=>r.politique.includes('arbitre'));
const CR=[['c025','0,25'],['c05','0,5'],['c10','1,0']];

/* indicateurs */
(function(){
 const g=rv.c05-ra.c05;
 const K=[[fmt(nTest),'transactions du jeu de test'],[fmt(zt.zone_grise.n),'en zone grise ('+d1(100*zt.zone_grise.n/nTest)+' % du test)'],
 [fmt(ra.c05),'coût global de l’arbitre (revue à 0,5)'],[fmt(g)+' ('+d1(100*g/rv.c05)+' %)','gain sur « tout vérifier »'],
 [fmt(rv.fa),'fraudes autorisées en zone claire (coût '+fmt(D.seuils.c_FN*rv.fa)+')']];
 $('#kpis').innerHTML=K.map(k=>'<div class="kpi"><b>'+k[0]+'</b><span>'+k[1]+'</span></div>').join('');
})();

/* onglets */
document.querySelectorAll('#tabs button').forEach(b=>b.addEventListener('click',()=>{
 document.querySelectorAll('#tabs button').forEach(x=>x.setAttribute('aria-selected',x===b));
 document.querySelectorAll('main > section').forEach(s=>s.hidden=s.id!==b.dataset.t);
}));

/* vue d'ensemble */
(function(){
 const order=['autoriser','zone_grise','bloquer']; let x=0; const W=520; let s='<svg viewBox="0 0 560 110" role="img" aria-label="Répartition des transactions du test par zone">';
 order.forEach(k=>{const w=Math.max(3,W*zt[k].n/nTest); s+='<rect x="'+(10+x)+'" y="20" width="'+w+'" height="34" rx="3" style="fill:'+ZC[k]+'"/>'; x+=w;});
 s+='<text x="10" y="14" class="mut">100 % des transactions du test</text>';
 order.forEach((k,i)=>{s+='<rect x="'+(10+i*175)+'" y="72" width="12" height="12" rx="2" style="fill:'+ZC[k]+'"/><text x="'+(28+i*175)+'" y="82">'+ZN[k]+' : '+fmt(zt[k].n)+' ('+d1(100*zt[k].n/nTest)+' %)</text>';});
 $('#zonesChart').innerHTML=s+'</svg>';
 $('#zonesNote').textContent='Seuils : autoriser si risque < '+String(D.seuils.seuil_bas).replace('.',',')+', bloquer s’il est ≥ '+String(D.seuils.seuil_haut).replace('.',',')+'. L’arbitre ne travaille que sur la zone grise.';
 let h='<svg viewBox="0 0 560 230" role="img" aria-label="Taux de fraude par zone, validation et test">';
 order.forEach((k,i)=>{const y=14+i*72, rv_=100*zv[k].fraudes/zv[k].n, rt=100*zt[k].fraudes/zt[k].n;
  h+='<text x="10" y="'+(y+4)+'">'+ZN[k]+'</text>';
  [['validation',rv_,0],['test',rt,1]].forEach(([nm,v,j])=>{const yy=y+12+j*20; const w=Math.max(2,330*v/100);
   h+='<text x="10" y="'+(yy+11)+'" class="mut">'+nm+'</text><rect x="90" y="'+yy+'" width="'+w+'" height="14" rx="3" style="fill:'+(j?ZC[k]:'var(--mut)')+'"/><text x="'+(96+w)+'" y="'+(yy+11)+'">'+d1(v,2)+' %</text>';});});
 $('#driftChart').innerHTML=h+'</svg>';
 const a=100*zv.autoriser.fraudes/zv.autoriser.n, b=100*zt.autoriser.fraudes/zt.autoriser.n, c=100*zv.zone_grise.fraudes/zv.zone_grise.n, e=100*zt.zone_grise.fraudes/zt.zone_grise.n;
 $('#driftNote').innerHTML='En zone « autoriser », la fraude passe de '+d1(a,2)+' % (validation) à '+d1(b,2)+' % (test), et en zone grise de '+d1(c)+' % à '+d1(e)+' %. Les seuils et les règles, calés sur la validation, tiennent mal sous dérive : c’est la cause principale du coût.';
})();

/* alertes */
const A=D.alertes; const st={dec:'tous',q:'',sort:'p',n:25,sel:null,ev:false};
const tb=$('#tb');
function rows(){
 let r=A.filter(a=>(st.dec==='tous'||a.dec===st.dec)&&(!st.q||String(a.id).includes(st.q.trim())));
 const k={p:'p',risque:'risque',amount:'amount'}[st.sort];
 r=r.slice().sort((x,y)=>(y[k]||0)-(x[k]||0)||y.risque-x.risque);
 return r;
}
function draw(){
 const r=rows(); $('#thY').hidden=!st.ev;
 tb.innerHTML=r.slice(0,st.n).map(a=>'<tr class="row'+(a.id===st.sel?' sel':'')+'" tabindex="0" data-id="'+a.id+'"><td>'+a.id+'</td><td>'+esc(a.type||'')+'</td><td class="n">'+(a.amount==null?'':fmt(a.amount))+'</td><td><span class="rbar" style="width:'+Math.round(a.risque*90)+'px"></span>'+d1(a.risque,2)+'</td><td class="n">'+d1(a.p,2)+'</td><td><span class="badge b-'+a.dec+'">'+(a.dec==='verifier'?'vérifier':a.dec)+'</span></td>'+(st.ev?'<td>'+(a.y?'fraude':'légitime')+'</td>':'')+'</tr>').join('');
 $('#cnt').textContent=Math.min(st.n,r.length)+' lignes affichées sur '+fmt(r.length);
 $('#more').hidden=st.n>=r.length;
}
function detail(id){
 const a=A.find(x=>x.id===id); if(!a)return; st.sel=id; draw();
 let h='<h2>Transaction '+a.id+'</h2><dl>';
 h+='<dt>Transaction</dt><dd>'+(a.type?esc(a.type)+', ':'')+(a.amount==null?'':'montant '+fmt(a.amount)+', ')+(a.step==null?'':'step '+a.step)+'</dd>';
 h+='<dt>Risque calibré (membre A)</dt><dd><b>'+d1(a.risque,3)+'</b> · zone grise entre '+String(D.seuils.seuil_bas).replace('.',',')+' et '+String(D.seuils.seuil_haut).replace('.',',')+'</dd>';
 h+='<dt>Raisons principales (contribution au risque)</dt><dd>'+(a.raisons?a.raisons.split(',').map(s=>'<span class="pill">'+esc(s.trim())+'</span>').join(' '):'non disponible')+'</dd>';
 h+='<dt>Arbitre à règles</dt><dd>probabilité estimée <b>'+d1(a.p,2)+'</b> → <span class="badge b-'+a.dec+'">'+(a.dec==='verifier'?'vérifier':a.dec)+'</span></dd>';
 h+='<dt>Justification</dt><dd>'+esc(a.just)+'</dd>';
 if(a.ld) h+='<dt>LLM (qwen2.5:3b), essai sur 100 transactions</dt><dd><span class="badge b-'+a.ld+'">'+(a.ld==='verifier'?'vérifier':a.ld)+'</span> '+esc(a.lj)+'</dd>';
 if(st.ev) h+='<dt>Vérité terrain (jamais utilisée pour décider)</dt><dd><b>'+(a.y?'fraude':'légitime')+'</b></dd>';
 $('#detail').innerHTML=h+'</dl>';
}
$('#fDec').onchange=e=>{st.dec=e.target.value;st.n=25;draw()};
$('#fSort').onchange=e=>{st.sort=e.target.value;st.n=25;draw()};
$('#fQ').oninput=e=>{st.q=e.target.value;st.n=25;draw()};
$('#fEval').onchange=e=>{st.ev=e.target.checked;draw();if(st.sel!=null)detail(st.sel)};
$('#more').onclick=()=>{st.n+=50;draw()};
tb.addEventListener('click',e=>{const t=e.target.closest('tr');if(t)detail(+t.dataset.id)});
tb.addEventListener('keydown',e=>{if(e.key==='Enter'){const t=e.target.closest('tr');if(t)detail(+t.dataset.id)}});
draw(); (function(){const f=A.find(a=>a.dec==='bloquer'); if(f) detail(f.id);})();

/* coûts */
let cr='c05';
function costs(){
 const W=620, maxT=Math.max(...[rv,rb,ra].map(r=>r[cr])), X=190;
 const lines=[['Tout vérifier',rv],['Tout bloquer',rb],['Arbitre à règles',ra]];
 let s='<svg viewBox="0 0 860 220" role="img" aria-label="Coût global par politique, zone claire et zone grise">';
 lines.forEach(([n,r],i)=>{const y=20+i*54, tot=r[cr], gris=tot-D.clair, wc=W*D.clair/maxT, wg=W*gris/maxT;
  s+='<text x="10" y="'+(y+20)+'">'+n+'</text><rect x="'+X+'" y="'+y+'" width="'+wc+'" height="30" style="fill:var(--mut)"/><rect x="'+(X+wc)+'" y="'+y+'" width="'+wg+'" height="30" style="fill:var(--acc)"/><text x="'+(X+wc+wg+8)+'" y="'+(y+20)+'"><tspan style="font-weight:600">'+fmt(tot)+'</tspan></text>';});
 s+='<rect x="'+X+'" y="190" width="12" height="12" style="fill:var(--mut)"/><text x="'+(X+18)+'" y="200">zones claires (décidées par les seuils, '+fmt(D.clair)+')</text><rect x="'+(X+360)+'" y="190" width="12" height="12" style="fill:var(--acc)"/><text x="'+(X+378)+'" y="200">zone grise (arbitre)</text></svg>';
 $('#costChart').innerHTML=s;
 $('#costTable').innerHTML='<table><thead><tr><th>Politique sur la zone grise</th><th class="n">Autorisées</th><th class="n">Vérifiées</th><th class="n">Bloquées</th><th class="n">Fraudes autorisées à tort</th><th class="n">Légitimes bloquées</th><th class="n">Coût global</th></tr></thead><tbody>'+lines.map(([n,r])=>'<tr><td>'+n+'</td><td class="n">'+fmt(r.autorisees)+'</td><td class="n">'+fmt(r.verifiees)+'</td><td class="n">'+fmt(r.bloquees)+'</td><td class="n">'+fmt(r.fa)+'</td><td class="n">'+fmt(r.lb)+'</td><td class="n"><b>'+fmt(r[cr])+'</b></td></tr>').join('')+'</tbody></table>';
 const g=rv[cr]-ra[cr]; const best=lines.slice().sort((x,y)=>x[1][cr]-y[1][cr])[0];
 $('#costNote').innerHTML='Coût = '+D.seuils.c_FN+' × fraudes autorisées à tort + '+D.seuils.c_FP+' × légitimes bloquées + coût de revue × revues. L’arbitre gagne <b>'+fmt(g)+'</b> ('+d1(100*g/rv[cr])+' %) sur « tout vérifier » : il n’autorise rien en zone grise et bloque directement quelques transactions très risquées. L’essentiel du coût vient des <b>'+fmt(rv.fa)+' fraudes autorisées en zone claire</b> (coût '+fmt(D.seuils.c_FN*rv.fa)+'), qu’aucun arbitre ne peut rattraper.'+(best[0]!=='Arbitre à règles'?' <b>Attention :</b> avec ce coût de revue, « '+best[0].toLowerCase()+' » est moins cher que l’arbitre ('+fmt(best[1][cr])+').':'');
}
$('#crBtns').innerHTML='<span class="note">Coût d’une revue humaine :</span>'+CR.map(([k,l])=>'<button class="btn" data-k="'+k+'" aria-pressed="'+(k===cr)+'">'+l+'</button>').join('');
$('#crBtns').addEventListener('click',e=>{const b=e.target.closest('button');if(!b)return;cr=b.dataset.k;document.querySelectorAll('#crBtns button').forEach(x=>x.setAttribute('aria-pressed',x===b));costs()});
costs();

/* LLM */
(function(){
 const L=D.llm; const cols=[['n','Transactions'],['fraudes','Fraudes dans l’échantillon'],['appels_llm','Appels du LLM'],['reponses_valides','Réponses valides'],['replis','Replis sur les règles'],['accord_avec_regles','Accord avec les règles'],['cout_workflow_LLM','Coût du LLM'],['cout_règles_seules','Coût des règles seules'],['cout_tout_vérifier','Coût « tout vérifier »'],['cout_tout_bloquer','Coût « tout bloquer »']];
 const nom=r=>String(r.nom).includes('sans')?'Sans la décision suggérée':'Avec la décision suggérée';
 $('#llmTable').innerHTML='<table><thead><tr><th>Mesure (mêmes 100 transactions)</th>'+L.map(r=>'<th class="n">'+nom(r)+'</th>').join('')+'</tr></thead><tbody>'+cols.map(c=>'<tr><td>'+c[1]+'</td>'+L.map(r=>'<td class="n">'+(c[0]==='accord_avec_regles'?fmt(100*r[c[0]])+' %':(r[c[0]]==null?'':String(r[c[0]]).replace('.',',')))+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
 const dif=A.filter(a=>a.ld&&a.ld!==a.dec); const lat=(D.latence.A+D.latence.B)/200;
 $('#llmNote').innerHTML='Le LLM répond « vérifier » pour 100 % des transactions, avec ou sans la décision suggérée : il égale « tout vérifier » et ne bat pas les règles. Il diffère des règles sur '+dif.length+' transaction'+(dif.length>1?'s':'')+', qu’il envoie en revue au lieu de les bloquer. Latence : environ '+Math.round(lat)+' s par transaction sur CPU, soit environ '+Math.round(lat*zt.zone_grise.n/3600)+' h pour toute la zone grise. Ses justifications ne s’appuient pas sur les coûts. Un seul modèle de 3 milliards de paramètres, un seul prompt : résultat exploratoire, à ne pas généraliser. Son intérêt possible est l’explication en langage naturel, pas la décision.';
})();

/* graphe */
(function(){
 const m=D.ablation, X=330, W=420; let s='<svg viewBox="0 0 800 '+(m.length*34+10)+'" role="img" aria-label="PR-AUC du test par modèle">';
 m.forEach((r,i)=>{const y=6+i*34, w=Math.max(2,W*r.test), fus=r.modele.startsWith('fusion');
  s+='<text x="10" y="'+(y+18)+'">'+esc(r.modele)+'</text><rect x="'+X+'" y="'+y+'" width="'+w+'" height="24" rx="3" style="fill:'+(fus?'var(--acc)':'var(--mut)')+'"/><text x="'+(X+w+8)+'" y="'+(y+17)+'">'+d1(r.test,3)+'  ·  rappel à FPR 1 % : '+d1(r.rappel,3)+'</text>';});
 $('#ablChart').innerHTML=s+'</svg>';
})();
</script>
</body>
</html>
'''

ROOT = Path.cwd()
if not (ROOT / "data").exists() and (ROOT.parent / "data").exists():
    ROOT = ROOT.parent
D, R = ROOT / "data", ROOT / "results"


def propre(v):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return None
    return v


S = json.load(open(D / "seuils.json"))
risque = pd.read_parquet(D / "risque_calibre.parquet")
test = risque[risque["split"] == "test"].set_index("transaction_id")
regles = pd.read_parquet(D / "decisions_arbitre.parquet").set_index("transaction_id")
llm = pd.read_parquet(D / "decisions_llm.parquet").set_index("transaction_id")

ids = [int(i) for i in regles.index]
try:
    inf = pd.read_parquet(D / "paysim_split.parquet", columns=["transaction_id", "step", "type", "amount"],
                          filters=[("transaction_id", "in", ids)]).set_index("transaction_id")
except Exception as e:
    print("Détails de transaction indisponibles :", e)
    inf = pd.DataFrame(index=pd.Index(ids, name="transaction_id"), columns=["step", "type", "amount"])

al = (regles.drop(columns=["risque", "isFraud"], errors="ignore")
      .join(test[["risque", "raisons", "isFraud"]])
      .join(inf)
      .join(llm[["decision", "justification"]].rename(columns={"decision": "ld", "justification": "lj"})))
al = al.sort_values(["p_arbitre", "risque"], ascending=False)

alertes = []
for tid, r in al.iterrows():
    alertes.append({
        "id": int(tid), "step": propre(r.get("step")), "type": propre(r.get("type")),
        "amount": None if propre(r.get("amount")) is None else round(float(r["amount"])),
        "risque": round(float(r["risque"]), 4), "p": round(float(r["p_arbitre"]), 4),
        "dec": r["decision"], "just": r["justification"], "raisons": propre(r.get("raisons")),
        "y": int(r["isFraud"]), "ld": propre(r.get("ld")), "lj": propre(r.get("lj"))})
for a in alertes:
    if a["step"] is not None:
        a["step"] = int(a["step"])

zones = pd.read_csv(R / "zones.csv")
cg = pd.read_csv(R / "cout_global.csv")
cout_global = []
for _, r in cg.iterrows():
    cout_global.append({
        "politique": r["politique"], "autorisees": int(r["autorisées"]), "verifiees": int(r["vérifiées"]),
        "bloquees": int(r["bloquées"]), "fa": int(r["fraudes autorisées à tort"]), "lb": int(r["légitimes bloquées"]),
        "c025": float(r["coût (c_revue=0.25)"]), "c05": float(r["coût (c_revue=0.5)"]), "c10": float(r["coût (c_revue=1.0)"])})
rv = next(r for r in cout_global if "vérifier" in r["politique"])
clair = S["c_FN"] * rv["fa"] + S["c_FP"] * rv["lb"]  # coût des zones claires (sans revue) : identique pour toutes les politiques

abl = pd.read_csv(R / "ablation_meme_protocole.csv")
ablation = [{"modele": r["modèle"], "val": float(r["val PR-AUC"]), "test": float(r["test PR-AUC"]),
             "rappel": float(r["test rappel@FPR1%"])} for _, r in abl.iterrows()]
la = pd.read_csv(R / "llm_analyse.csv")
llm_rows = json.loads(la.to_json(orient="records", force_ascii=False))

data = {"seuils": S, "zones": json.loads(zones.to_json(orient="records")), "cout_global": cout_global,
        "clair": clair, "ablation": ablation, "llm": llm_rows, "alertes": alertes,
        "latence": {"A": 2194, "B": 2052}}
payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")

html = (TEMPLATE
        .replace("__DATA__", payload).replace("__DATE__", date.today().strftime("%d/%m/%Y")))
out = R / "dashboard_fraude.html"
out.write_text(html, encoding="utf-8")
print(f"écrit : {out} ({out.stat().st_size / 1e6:.1f} Mo, {len(alertes)} transactions de la zone grise)")
