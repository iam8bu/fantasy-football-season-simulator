#!/usr/bin/env python3
"""Build the playoff predictor page and write index.html (the site's front page
during the playoffs).

    python3 playoffs.py && python3 build_playoff_dashboard.py

The regular-season dashboard (build_dashboard.py) is untouched and still works
for next season; for now it's frozen at regular-season.html and linked from here:

    python3 build_dashboard.py --no-new-archive --out regular-season.html \\
        --nav-link "index.html|Playoff predictor"

Each run archives a dated snapshot into snapshots/playoffs-<season>/ (one per
calendar date, like the regular-season snapshots), and all of them are embedded
so the dropdown can flip between rounds without a backend.
"""
import argparse
import json
from datetime import datetime
from html import escape as esc
from pathlib import Path

from build_dashboard import CSS, TABLE_JS, DEFAULT_LEAGUE_ID, THEME_HEAD_JS, THEME_BUTTON

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "output"

SNAPSHOT_LABELS = {1: "Before Quarterfinals", 2: "Before Semifinals", 3: "Before Championship", 4: "Final"}

PLAYOFF_CSS = """
.page-nav { text-align: center; margin-top: 16px; font-size: 12px; }
.page-nav a { color: var(--green); text-decoration: none; font-weight: 600; }
.page-nav a:hover { text-decoration: underline; }

.section-head {
  max-width: 900px; margin: 26px auto 0; padding: 0 14px;
  display: flex; align-items: baseline; justify-content: space-between; gap: 12px; flex-wrap: wrap;
}
.section-title {
  font-size: 12px; font-weight: 800; text-transform: uppercase; letter-spacing: .06em; color: var(--heading);
  border-left: 3px solid var(--green); padding-left: 9px !important; line-height: 1.2;
}
.section-head .section-title { margin: 0; padding: 0; }
h2.section-title.solo { max-width: 872px; margin: 26px auto 0; }
@media (max-width: 900px) { h2.section-title.solo { margin-left: 14px; margin-right: 14px; } }
.pick-hint { color: var(--muted); font-size: 12px; }
#reset-picks {
  background: var(--surface); color: var(--text); border: 1px solid var(--border);
  border-radius: 6px; padding: 4px 10px; font: inherit; font-size: 12px; cursor: pointer; margin-left: 8px;
}
#reset-picks:hover { border-color: var(--green); }
#reset-picks[disabled] { opacity: .4; cursor: default; border-color: var(--border); }

.bracket {
  max-width: 900px; margin: 10px auto 0; padding: 0 14px;
  display: grid; grid-template-columns: repeat(3, 1fr); gap: 14px; align-items: center;
}
.br-col { display: flex; flex-direction: column; gap: 14px; justify-content: space-around; height: 100%; }
.br-col-title {
  font-size: 10.5px; font-weight: 800; text-transform: uppercase; letter-spacing: .08em; color: var(--heading);
  text-align: center;
}
.game { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; overflow: hidden; }
.game-week { font-size: 10px; color: var(--muted); padding: 5px 10px 0; letter-spacing: .04em; }
.slot {
  display: flex; align-items: center; justify-content: space-between; gap: 8px;
  width: 100%; padding: 8px 10px; background: none; border: none; color: var(--text);
  font: inherit; text-align: left; border-left: 3px solid transparent;
}
.slot + .slot { border-top: 1px solid var(--border); }
button.slot { cursor: pointer; }
button.slot:hover { background: var(--surface2); }
.slot .nm { font-weight: 700; font-size: 14px; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.slot .sd { color: var(--muted); font-weight: 500; font-size: 11px; margin-right: 6px; }
.slot .pj { color: var(--muted); font-size: 11px; font-weight: 400; margin-left: 6px; font-variant-numeric: tabular-nums; }
.slot .pc { font-weight: 800; font-size: 13px; font-variant-numeric: tabular-nums; white-space: nowrap; }
.slot.fav .pc { color: var(--green); }
.slot.picked { border-left-color: var(--green); background: color-mix(in srgb, var(--green) 14%, transparent); }
.slot.picked .pc { color: var(--green); }
.slot.out { opacity: .4; }
.slot.tbd .nm { color: var(--muted); font-weight: 500; font-style: italic; font-size: 13px; }
.bracket-note { max-width: 900px; margin: 10px auto 0; padding: 0 14px; color: var(--muted); font-size: 12px; }

.tourn-table td.eliminated { color: var(--border); }
.delta { font-size: 10.5px; font-weight: 600; margin-left: 5px; }
.delta.up { color: var(--green); }
.delta.down { color: var(--red); }
.bye-tag {
  display: inline-block; margin-left: 6px; padding: 0 5px; border-radius: 4px;
  font-size: 10px; font-weight: 700; letter-spacing: .04em; text-transform: uppercase;
  color: var(--green); border: 1px solid color-mix(in srgb, var(--green) 50%, transparent);
}
@media (max-width: 640px) {
  .bracket { grid-template-columns: 1fr; }
}

/* -- Score distribution chart -- */
.dist-wrap { max-width: 900px; margin: 0 auto; padding: 10px 14px 8px; }
.dist-card { background: var(--surface); border: 1px solid var(--border); border-radius: 10px; padding: 14px 16px 10px; position: relative; }
.dist-tabs { display: flex; gap: 8px; flex-wrap: wrap; margin-bottom: 10px; }
.dist-tab {
  background: var(--surface2); color: var(--muted); border: 1px solid var(--border);
  border-radius: 6px; padding: 5px 11px; font: inherit; font-size: 12px; font-weight: 600; cursor: pointer;
}
.dist-tab:hover { color: var(--text); }
.dist-tab.active { color: var(--text); border-color: var(--green); }
.dist-legend { display: flex; gap: 16px; flex-wrap: wrap; font-size: 12px; color: var(--muted); margin-bottom: 4px; }
.dist-legend .sw { display: inline-block; width: 10px; height: 10px; border-radius: 3px; margin-right: 6px; vertical-align: -1px; }
.dist-legend b { color: var(--text); font-weight: 600; }
#dist-svg { width: 100%; height: auto; display: block; touch-action: pan-y; }
#dist-svg text { font-family: inherit; }
.dist-tip {
  position: absolute; pointer-events: none; background: var(--bg); border: 1px solid var(--border);
  border-radius: 6px; padding: 6px 9px; font-size: 12px; white-space: nowrap; display: none;
  font-variant-numeric: tabular-nums; z-index: 5;
}
.dist-tip .row { display: flex; align-items: center; gap: 6px; }
.dist-tip .sw { width: 8px; height: 8px; border-radius: 2px; }
.dist-tip .hd { color: var(--muted); margin-bottom: 2px; }

"""

PLAYOFF_JS = """
var PICKS={};   // "a-b" (sorted roster ids) -> picked winner roster id
var CUR_KEY=null,DIST_SNAP_KEY=null;

function pairKey(a,b){return a<b?a+'-'+b:b+'-'+a;}
function erf(x){  // Abramowitz-Stegun 7.1.26
  var s=x<0?-1:1;x=Math.abs(x);var t=1/(1+0.3275911*x);
  var y=1-(((((1.061405429*t-1.453152027)*t)+1.421413741)*t-0.284496736)*t+0.254829592)*t*Math.exp(-x*x);
  return s*y;
}
function teamOf(snap,rid){
  for(var i=0;i<snap.teams.length;i++)if(snap.teams[i].roster_id===rid)return snap.teams[i];
  return null;
}
function knownWinner(snap,a,b){
  var B=snap.bracket,games=B.r1.concat(B.r2);if(B.final)games.push(B.final);
  for(var i=0;i<games.length;i++){var g=games[i];
    if(g[2]!=null&&pairKey(g[0],g[1])===pairKey(a,b))return g[2];}
  return null;
}
// Winner of a game if it's settled (real result) or picked, else null.
function decided(snap,a,b){
  var k=knownWinner(snap,a,b);if(k!=null)return k;
  var p=PICKS[pairKey(a,b)];return p!=null?p:null;
}
// P(a beats b) in week w, honoring real results and picks.
function pWin(snap,a,b,w){
  var d=decided(snap,a,b);if(d!=null)return d===a?1:0;
  var ma=snap.model[a][w],mb=snap.model[b][w];
  if(!ma||!mb)return 0.5;
  return 0.5*(1+erf((ma[0]-mb[0])/Math.sqrt(ma[1]*ma[1]+mb[1]*mb[1])/Math.SQRT2));
}
function seedOf(snap,rid){return teamOf(snap,rid).seed;}
function semisPairs(snap,winners){
  var alive=snap.teams.filter(function(t){return t.bye;}).map(function(t){return t.roster_id;}).concat(winners);
  alive.sort(function(x,y){return seedOf(snap,x)-seedOf(snap,y);});
  return [[alive[0],alive[3]],[alive[1],alive[2]]];
}
// Exact odds by enumerating every bracket path (4 x 4 x 2 outcomes).
function computeOdds(snap){
  var wk=snap.playoff_weeks,r1=snap.bracket.r1,res={};
  snap.teams.forEach(function(t){res[t.roster_id]={semis:0,fin:0,champ:0};});
  var g1=r1[0],g2=r1[1];
  [[g1[0],g1[1]],[g1[1],g1[0]]].forEach(function(o1){
    var p1=pWin(snap,o1[0],o1[1],wk[0]);if(!p1)return;
    [[g2[0],g2[1]],[g2[1],g2[0]]].forEach(function(o2){
      var p2=pWin(snap,o2[0],o2[1],wk[0]);if(!p2)return;
      var pr=p1*p2,sp=semisPairs(snap,[o1[0],o2[0]]);
      sp[0].concat(sp[1]).forEach(function(t){res[t].semis+=pr;});
      [[sp[0][0],sp[0][1]],[sp[0][1],sp[0][0]]].forEach(function(s1){
        var q1=pWin(snap,s1[0],s1[1],wk[1]);if(!q1)return;
        [[sp[1][0],sp[1][1]],[sp[1][1],sp[1][0]]].forEach(function(s2){
          var q2=pWin(snap,s2[0],s2[1],wk[1]);if(!q2)return;
          var pq=pr*q1*q2,f1=s1[0],f2=s2[0];
          res[f1].fin+=pq;res[f2].fin+=pq;
          var c=pWin(snap,f1,f2,wk[2]);
          res[f1].champ+=pq*c;res[f2].champ+=pq*(1-c);
        });
      });
    });
  });
  return res;
}

function renderPlayoff(key){
  if(key!==CUR_KEY){PICKS={};CUR_KEY=key;}
  var snap=SNAPSHOTS[key];
  var live=!!(snap.model&&snap.bracket);
  var base={},cur={};
  if(live){
    var saved=PICKS;PICKS={};base=computeOdds(snap);PICKS=saved;cur=computeOdds(snap);
  }
  var hasPicks=Object.keys(PICKS).length>0;
  var rows=snap.teams.map(function(t){
    var o=live?cur[t.roster_id]:{semis:t.semis_pct/100,fin:t.final_pct/100,champ:t.champ_pct/100};
    var b=live?base[t.roster_id]:o;
    return {t:t,v:[o.semis*100,o.fin*100,o.champ*100],b:[b.semis*100,b.fin*100,b.champ*100]};
  });
  rows.sort(function(x,y){return y.v[2]-x.v[2]||y.v[1]-x.v[1]||y.v[0]-x.v[0]||x.t.seed-y.t.seed;});

  var tbody=document.getElementById('standings-body');
  while(tbody.firstChild)tbody.removeChild(tbody.firstChild);
  var maxes=[0,1,2].map(function(i){return Math.max.apply(null,rows.map(function(r){return r.v[i];}))||1;});
  var colors=['38,160,106','38,160,106','184,122,26'];

  rows.forEach(function(r){
    var t=r.t,tr=document.createElement('tr');
    var seedTd=document.createElement('td');seedTd.textContent=t.seed;tr.appendChild(seedTd);
    var nameTd=document.createElement('td');
    nameTd.appendChild(document.createTextNode(t.team+' '));
    var rec=document.createElement('span');rec.className='record-inline';rec.textContent='('+t.record+')';
    nameTd.appendChild(rec);
    if(t.bye){var tag=document.createElement('span');tag.className='bye-tag';tag.textContent='Bye';nameTd.appendChild(tag);}
    tr.appendChild(nameTd);
    [0,1,2].forEach(function(i){
      var val=r.v[i],td=document.createElement('td');
      if(val<0.05)td.className='eliminated';
      var s=heatBg(val,maxes[i],colors[i]);if(s)td.setAttribute('style',s);
      td.setAttribute('data-v',val);
      var clinched=val>=99.95;
      td.textContent=clinched?'\u2713':val.toFixed(1)+'%';
      var d=val-r.b[i];
      if(hasPicks&&!clinched&&Math.abs(d)>=0.05){
        var sp=document.createElement('span');sp.className='delta '+(d>0?'up':'down');
        sp.textContent=(d>0?'+':'')+d.toFixed(1);td.appendChild(sp);
      }
      tr.appendChild(td);
    });
    if(key===LATEST_KEY&&ROSTER_DETAIL.teams[String(t.roster_id)]){
      tr.className='has-detail';
      tr.addEventListener('click',function(){openRosterModal(String(t.roster_id));});
    }
    tbody.appendChild(tr);
  });

  _tDir=-1;_tCol=4;
  document.querySelectorAll('#tourn-table th').forEach(function(th,i){
    th.className=i===4?'sort-active':'';
    th.innerHTML=th.innerHTML.replace(/[ \\u2191\\u2193]/g,'')+(i===4?' \\u2193':'');
  });
  var rb=document.getElementById('reset-picks');
  if(rb)rb.disabled=!hasPicks;
  renderBracket(snap,live);
  if(key!==DIST_SNAP_KEY){DIST_SNAP_KEY=key;renderDistTabs(snap);}
}

function sortTourn(col){
  var tbl=document.getElementById('tourn-table'),tbody=tbl.querySelector('tbody');
  var rows=Array.from(tbody.querySelectorAll('tr'));
  if(col===_tCol)_tDir*=-1;else{_tDir=(col<=1)?1:-1;_tCol=col;}
  function key(r){
    if(col===0)return parseFloat(r.cells[0].textContent);
    if(col===1)return r.cells[1].textContent.toLowerCase();
    return parseFloat(r.cells[col].getAttribute('data-v'));
  }
  rows.sort(function(a,b){var x=key(a),y=key(b);return (x<y?-1:x>y?1:0)*(col<=1?_tDir:-_tDir);});
  rows.forEach(function(r){tbody.appendChild(r);});
  tbl.querySelectorAll('th').forEach(function(th,i){
    th.className=i===_tCol?'sort-active':'';
    var up=(col<=1)?(_tDir===1):(_tDir!==-1);
    th.innerHTML=th.innerHTML.replace(/[ \\u2191\\u2193]/g,'')+(i===_tCol?(up?' \\u2191':' \\u2193'):'');
  });
}

// ---- Score distribution chart: each team's simulated points for this week ----
var DIST_COLORS=['var(--s1)','var(--s2)'];   // theme tokens; pair validated on both surfaces
var DIST_IDX=0,DIST_SNAP=null;
var BIN=5;   // y = share of simulations landing in each 5-point bucket

function npdf(x,m,s){var z=(x-m)/s;return Math.exp(-0.5*z*z)/(s*Math.sqrt(2*Math.PI));}
function svgEl(tag,attrs){
  var e=document.createElementNS('http://www.w3.org/2000/svg',tag),st='';
  for(var k in attrs){
    // CSS variables only work through style, not SVG presentation attributes.
    if((k==='fill'||k==='stroke')&&String(attrs[k]).indexOf('var(')===0)st+=k+':'+attrs[k]+';';
    else e.setAttribute(k,attrs[k]);
  }
  if(st)e.setAttribute('style',st);
  return e;
}

function renderDistTabs(snap){
  DIST_SNAP=snap;
  var sec=document.getElementById('dist-section');
  var games=(snap.matchups||[]).filter(function(m){return snap.model&&snap.model[m.teams[0]]&&snap.model[m.teams[0]][m.week];});
  if(!games.length){sec.style.display='none';return;}
  sec.style.display='';
  if(DIST_IDX>=games.length)DIST_IDX=0;
  document.getElementById('dist-title').textContent='Projected score range — Week '+games[0].week;
  var tabs=document.getElementById('dist-tabs');tabs.innerHTML='';
  games.forEach(function(m,i){
    var b=document.createElement('button');
    b.className='dist-tab'+(i===DIST_IDX?' active':'');
    b.textContent=teamOf(snap,m.teams[0]).team+' vs '+teamOf(snap,m.teams[1]).team;
    b.addEventListener('click',function(){DIST_IDX=i;renderDistTabs(snap);});
    tabs.appendChild(b);
  });
  drawDist(snap,games[DIST_IDX]);
}

function drawDist(snap,m){
  var W=860,H=300,L=46,R=16,T=18,B=40;
  var svg=document.getElementById('dist-svg');
  while(svg.firstChild)svg.removeChild(svg.firstChild);
  svg.setAttribute('viewBox','0 0 '+W+' '+H);
  var ser=m.teams.map(function(rid,i){
    var mv=snap.model[rid][m.week];
    // floor keeps a near-final team's curve drawable (a spike, not a zero-width line)
    return {rid:rid,t:teamOf(snap,rid),mean:mv[0],sd:Math.max(mv[1],1.5),color:DIST_COLORS[i]};
  });
  var lo=Math.max(0,Math.floor(Math.min(ser[0].mean-3.3*ser[0].sd,ser[1].mean-3.3*ser[1].sd)/10)*10);
  var hi=Math.ceil(Math.max(ser[0].mean+3.3*ser[0].sd,ser[1].mean+3.3*ser[1].sd)/10)*10;
  var yMaxRaw=Math.max.apply(null,ser.map(function(s){return npdf(s.mean,s.mean,s.sd)*BIN*100;}));
  var yStep=yMaxRaw>8?2:1, yMax=Math.ceil(yMaxRaw/yStep)*yStep;
  function X(v){return L+(v-lo)/(hi-lo)*(W-L-R);}
  function Y(v){return T+(1-v/yMax)*(H-T-B);}

  // Grid + axes (recessive)
  for(var g=0;g<=yMax+1e-9;g+=yStep){
    svg.appendChild(svgEl('line',{x1:L,x2:W-R,y1:Y(g),y2:Y(g),stroke:'var(--border)','stroke-width':g===0?1.2:0.6}));
    var tl=svgEl('text',{x:L-8,y:Y(g)+4,'text-anchor':'end','font-size':11,fill:'var(--muted)'});tl.textContent=g+'%';svg.appendChild(tl);
  }
  var xStep=(hi-lo)>160?25:20;
  for(var xv=Math.ceil(lo/xStep)*xStep;xv<=hi;xv+=xStep){
    var xt=svgEl('text',{x:X(xv),y:H-B+18,'text-anchor':'middle','font-size':11,fill:'var(--muted)'});xt.textContent=xv;svg.appendChild(xt);
  }
  var xl=svgEl('text',{x:(L+W-R)/2,y:H-6,'text-anchor':'middle','font-size':11,fill:'var(--muted)'});xl.textContent='Points scored';svg.appendChild(xl);
  var yl=svgEl('text',{x:12,y:(T+H-B)/2,'text-anchor':'middle','font-size':11,fill:'var(--muted)',transform:'rotate(-90 12 '+((T+H-B)/2)+')'});
  yl.textContent='% of simulations';svg.appendChild(yl);

  // Curves: translucent fill + 2px line, lower-projected team drawn first.
  var order=ser.slice().sort(function(a,b){return a.mean-b.mean;});
  order.forEach(function(s){
    var pts=[];
    for(var i=0;i<=200;i++){var x=lo+(hi-lo)*i/200;pts.push([X(x),Y(npdf(x,s.mean,s.sd)*BIN*100)]);}
    var line=pts.map(function(p,i){return (i?'L':'M')+p[0].toFixed(1)+' '+p[1].toFixed(1);}).join(' ');
    svg.appendChild(svgEl('path',{d:line+' L'+X(hi)+' '+Y(0)+' L'+X(lo)+' '+Y(0)+' Z',fill:s.color,'fill-opacity':0.16}));
    svg.appendChild(svgEl('path',{d:line,fill:'none',stroke:s.color,'stroke-width':2,'stroke-linejoin':'round'}));
  });
  // Direct labels at each peak (text in ink, not series color)
  ser.forEach(function(s){
    var px=X(s.mean),py=Y(npdf(s.mean,s.mean,s.sd)*BIN*100);
    svg.appendChild(svgEl('circle',{cx:px,cy:py,r:4,fill:s.color,stroke:'var(--surface)','stroke-width':2}));
    var t=svgEl('text',{x:px,y:py-9,'text-anchor':'middle','font-size':12,'font-weight':600,fill:'var(--text)'});
    t.textContent=s.t.team;svg.appendChild(t);
  });

  // Legend with head-to-head odds
  var p=pWin(snap,ser[0].rid,ser[1].rid,m.week);
  var leg=document.getElementById('dist-legend');leg.innerHTML='';
  ser.forEach(function(s,i){
    var it=document.createElement('span');
    var sw=document.createElement('span');sw.className='sw';sw.style.background=s.color;it.appendChild(sw);
    var b=document.createElement('b');b.textContent=s.t.team;it.appendChild(b);
    it.appendChild(document.createTextNode(' · wins '+((i?1-p:p)*100).toFixed(0)+'% of sims'));
    leg.appendChild(it);
  });

  // Hover: crosshair + tooltip with each team's share at that score
  var cross=svgEl('line',{y1:T,y2:H-B,stroke:'var(--muted)','stroke-width':1,'stroke-dasharray':'3 3',visibility:'hidden'});
  svg.appendChild(cross);
  var dots=ser.map(function(s){var c=svgEl('circle',{r:4,fill:s.color,stroke:'var(--surface)','stroke-width':2,visibility:'hidden'});svg.appendChild(c);return c;});
  var hit=svgEl('rect',{x:L,y:T,width:W-L-R,height:H-T-B,fill:'transparent'});svg.appendChild(hit);
  var tip=document.getElementById('dist-tip');
  function move(ev){
    var r=svg.getBoundingClientRect(),cx=(ev.touches?ev.touches[0].clientX:ev.clientX);
    var vx=(cx-r.left)/r.width*W; if(vx<L||vx>W-R){hide();return;}
    var val=Math.round(lo+(vx-L)/(W-L-R)*(hi-lo)), sx=X(val);
    cross.setAttribute('x1',sx);cross.setAttribute('x2',sx);cross.setAttribute('visibility','visible');
    tip.innerHTML='';
    var hd=document.createElement('div');hd.className='hd';hd.textContent=(val-2)+'–'+(val+2)+' pts';tip.appendChild(hd);
    ser.forEach(function(s,i){
      var y=npdf(val,s.mean,s.sd)*BIN*100;
      dots[i].setAttribute('cx',sx);dots[i].setAttribute('cy',Y(y));dots[i].setAttribute('visibility','visible');
      var row=document.createElement('div');row.className='row';
      var sw=document.createElement('span');sw.className='sw';sw.style.background=s.color;row.appendChild(sw);
      row.appendChild(document.createTextNode(s.t.team+'  '+y.toFixed(1)+'%'));tip.appendChild(row);
    });
    var card=tip.parentNode.getBoundingClientRect();
    var left=cx-card.left+12; if(left+150>card.width)left=cx-card.left-150;
    tip.style.left=left+'px';tip.style.top=(r.top-card.top+20)+'px';tip.style.display='block';
  }
  function hide(){tip.style.display='none';cross.setAttribute('visibility','hidden');dots.forEach(function(d){d.setAttribute('visibility','hidden');});}
  hit.addEventListener('mousemove',move);hit.addEventListener('touchmove',move,{passive:true});
  hit.addEventListener('touchstart',move,{passive:true});
  hit.addEventListener('mouseleave',hide);
}

function togglePick(a,b,rid){
  var k=pairKey(a,b);
  if(PICKS[k]===rid)delete PICKS[k];else PICKS[k]=rid;
  renderPlayoff(CUR_KEY);
}
function resetPicks(){PICKS={};renderPlayoff(CUR_KEY);}

function renderBracket(snap,live){
  var host=document.getElementById('bracket');
  host.innerHTML='';
  var wk=snap.playoff_weeks;
  if(!live){host.textContent='';return;}

  function slot(rid,opp,week,placeholder){
    var el;
    if(rid==null){
      el=document.createElement('div');el.className='slot tbd';
      var n0=document.createElement('span');n0.className='nm';n0.textContent=placeholder;el.appendChild(n0);
      return el;
    }
    var T=teamOf(snap,rid),settled=opp!=null&&knownWinner(snap,rid,opp)!=null;
    var clickable=opp!=null&&!settled;
    el=document.createElement(clickable?'button':'div');
    var cls='slot',d=opp!=null?decided(snap,rid,opp):null;
    if(d!=null)cls+=(d===rid?' picked':' out');
    var p=opp!=null?pWin(snap,rid,opp,week):null;
    if(d==null&&p!=null&&p>=0.5)cls+=' fav';
    el.className=cls;
    var left=document.createElement('span');left.style.minWidth='0';left.style.display='flex';left.style.alignItems='baseline';
    var sd=document.createElement('span');sd.className='sd';sd.textContent=T.seed;
    var nm=document.createElement('span');nm.className='nm';nm.textContent=T.team;
    left.appendChild(sd);left.appendChild(nm);
    var lv=snap.live&&snap.live.week===week&&snap.live.teams[String(rid)];
    if(lv&&!settled){
      var ls=document.createElement('span');ls.className='pj';
      ls.textContent=lv.scored.toFixed(1)+(lv.left?' \u00b7 '+lv.left+' to play':' \u00b7 done');
      left.appendChild(ls);
    }
    var pc=document.createElement('span');pc.className='pc';
    if(settled)pc.textContent=d===rid?'W':'L';
    else if(d!=null)pc.textContent=d===rid?'\\u2713':'';
    else if(p!=null)pc.textContent=(p*100).toFixed(0)+'%';
    el.appendChild(left);el.appendChild(pc);
    if(clickable){
      el.title='Pick '+T.team+' to win';
      el.addEventListener('click',function(){togglePick(rid,opp,rid);});
    }
    return el;
  }
  function game(a,b,week,phA,phB){
    var g=document.createElement('div');g.className='game';
    var w=document.createElement('div');w.className='game-week';w.textContent='Week '+week;g.appendChild(w);
    var ready=a!=null&&b!=null;
    g.appendChild(slot(a,ready?b:null,week,phA));
    g.appendChild(slot(b,ready?a:null,week,phB));
    return g;
  }
  function col(title,games){
    var c=document.createElement('div');c.className='br-col';
    var h=document.createElement('div');h.className='br-col-title';h.textContent=title;c.appendChild(h);
    games.forEach(function(g){c.appendChild(g);});
    return c;
  }

  // Quarterfinals, listed by better seed.
  var r1=snap.bracket.r1.slice().map(function(g){return seedOf(snap,g[0])<seedOf(snap,g[1])?[g[0],g[1]]:[g[1],g[0]];});
  r1.sort(function(x,y){return seedOf(snap,x[0])-seedOf(snap,y[0]);});
  var qfW=r1.map(function(g){return decided(snap,g[0],g[1]);});

  // Semifinals: reseeded once both quarterfinals are settled or picked.
  var byes=snap.teams.filter(function(t){return t.bye;}).sort(function(x,y){return x.seed-y.seed;});
  var sf;
  if(qfW[0]!=null&&qfW[1]!=null){sf=semisPairs(snap,qfW);}
  else{sf=[[byes[0].roster_id,null],[byes[1].roster_id,null]];}
  var sfW=sf.map(function(g){return g[1]!=null?decided(snap,g[0],g[1]):null;});

  host.appendChild(col('Quarterfinals',r1.map(function(g){return game(g[0],g[1],wk[0]);})));
  host.appendChild(col('Semifinals',[
    game(sf[0][0],sf[0][1],wk[1],'','Lowest remaining seed'),
    game(sf[1][0],sf[1][1],wk[1],'','Other QF winner')]));
  host.appendChild(col('Championship',[game(sfW[0],sfW[1],wk[2],'Semifinal winner','Semifinal winner')]));
}
"""


def archive_snapshot(data: dict) -> tuple:
    snap_dir = ROOT / "snapshots" / f"playoffs-{data['season']}"
    snap_dir.mkdir(parents=True, exist_ok=True)
    key = datetime.now().strftime("%Y-%m-%d")
    snap = {k: v for k, v in data.items() if k != "roster_detail"}
    snap["date"] = key
    snap["label"] = SNAPSHOT_LABELS.get(data["current_round"], data["round_name"])
    lv = data.get("live")
    if lv:   # mid-week run, e.g. after TNF
        snap["label"] = f"{data['round_name']} \u2014 {lv['games_final']}/{lv['games_total']} games final"
    with open(snap_dir / f"{key}.json", "w") as f:
        json.dump(snap, f, indent=2)
    snaps = {}
    for p in sorted(snap_dir.glob("*.json")):
        with open(p) as f:
            s = json.load(f)
        snaps[s["date"]] = s
    return key, snaps


def build_html(data: dict, snapshots: dict, latest_key: str) -> str:
    league_name = data["league_name"]
    try:
        generated = datetime.fromisoformat(data["generated_at"]).strftime("%b %d, %Y")
    except Exception:
        generated = data.get("generated_at", "")
    options = "".join(
        f'<option value="{esc(k)}"{" selected" if k == latest_key else ""}>{esc(snapshots[k]["label"])}</option>'
        for k in sorted(snapshots)
    )
    snapshots_json = json.dumps(snapshots).replace("</", "<\\/")
    roster_json = json.dumps(data["roster_detail"]).replace("</", "<\\/")

    return "".join([
        '<!doctype html><html lang="en"><head>',
        '<meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1.0">',
        f"<title>{esc(league_name)} &mdash; Playoff Predictor</title>",
        f"<style>{CSS}{PLAYOFF_CSS}</style>",
        THEME_HEAD_JS,
        "</head><body>",
        "<header>",
        THEME_BUTTON,
        f"<h1>{esc(league_name)} <span>&mdash; Playoff Predictor</span></h1>",
        f'<p class="subtitle">Chance to reach each round, based on {data["n_sims"]:,} simulations '
        "of the remaining bracket.</p>",
        f'<p class="updated">Last updated {esc(generated)}</p>',
        "</header>",
        '<p class="page-nav"><a href="regular-season.html">Regular season odds &rarr;</a></p>',
        '<div class="snapshot-row">',
        '<label for="snapshot-select">Viewing</label>',
        f'<select id="snapshot-select" onchange="renderPlayoff(this.value)">{options}</select>',
        "</div>",
        '<div class="section-head"><h2 class="section-title">Bracket</h2>',
        '<span class="pick-hint">Click a team to see how the odds change if they win'
        '<button id="reset-picks" onclick="resetPicks()" disabled>Reset</button></span></div>',
        '<div class="bracket" id="bracket"></div>',
        '<h2 class="section-title solo">Odds by round</h2>',
        '<div class="tourn-wrap"><div class="tourn-scroll">',
        '<table id="tourn-table" class="tourn-table" style="min-width:460px"><thead><tr>',
        '<th onclick="sortTourn(0)">Seed</th>',
        '<th onclick="sortTourn(1)">Team</th>',
        '<th onclick="sortTourn(2)">Semifinals</th>',
        '<th onclick="sortTourn(3)">Final</th>',
        '<th onclick="sortTourn(4)" class="sort-active">Champion &#8595;</th>',
        '</tr></thead><tbody id="standings-body"></tbody></table>',
        "</div></div>",
        '<p class="detail-hint">Click a team to see its player projections for the playoff weeks.</p>',
        '<div id="dist-section">',
        '<h2 class="section-title solo" id="dist-title"></h2>',
        '<div class="dist-wrap"><div class="dist-card">',
        '<div class="dist-tabs" id="dist-tabs"></div>',
        '<div class="dist-legend" id="dist-legend"></div>',
        '<svg id="dist-svg" role="img" aria-label="Projected score distributions for this matchup"></svg>',
        '<div class="dist-tip" id="dist-tip"></div>',
        '</div></div></div>',
        "<script>",
        f"var SNAPSHOTS={snapshots_json};",
        f"var ROSTER_DETAIL={roster_json};",
        f"var LATEST_KEY='{latest_key}';",
        "var PLAYOFF_TEAMS=0,LAST_PLACE_COL=-1;",  # no playoff-line divider on this page
        "var _tDir=-1,_tCol=4;",
        TABLE_JS,
        PLAYOFF_JS,
        f"renderPlayoff(LATEST_KEY);",
        "</script>",
        "</body></html>",
    ])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--league-id", default=DEFAULT_LEAGUE_ID)
    args = ap.parse_args()
    path = DATA_DIR / f"playoff_sim_{args.league_id}.json"
    if not path.exists():
        raise SystemExit(f"No data at {path} -- run playoffs.py first.")
    with open(path) as f:
        data = json.load(f)
    key, snaps = archive_snapshot(data)
    out = ROOT / "index.html"
    out.write_text(build_html(data, snaps, key))
    print(f"Saved: {out}")
    print(f"Snapshot archived: snapshots/playoffs-{data['season']}/{key}.json ({len(snaps)} total)")


if __name__ == "__main__":
    main()
