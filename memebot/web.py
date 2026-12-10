"""내장 실시간 화면. 봇과 같은 프로세스에서 동작하며 기본은 본인 PC(127.0.0.1)에서만 열린다."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PAGE = r"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>memebot 실시간 현황</title>
<style>
:root{--bg:#f4f5f7;--panel:#fff;--fg:#1c2330;--muted:#667085;--line:#dfe3ea;--accent:#2457c5;--ok:#12805c;--bad:#c0362c;--warn:#a86400}
@media (prefers-color-scheme:dark){:root{--bg:#12151b;--panel:#1b2029;--fg:#e7eaf0;--muted:#98a2b3;--line:#2c3340;--accent:#7aa5ff;--ok:#4cc38a;--bad:#ff7b72;--warn:#e3b341;color-scheme:dark}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:15px/1.5 "Malgun Gothic","Apple SD Gothic Neo",system-ui,sans-serif}
main{max-width:1180px;margin:0 auto;padding:20px 16px 48px;display:flex;flex-direction:column;gap:18px}
header{display:flex;flex-wrap:wrap;align-items:baseline;gap:8px 16px}
h1{font-size:22px;margin:0;font-weight:600}h2{font-size:15px;margin:0 0 10px;font-weight:600}
.status{display:inline-flex;align-items:center;gap:6px;padding:2px 10px;border-radius:999px;border:1px solid var(--line);font-size:13px}
.dot{width:8px;height:8px;border-radius:50%;background:var(--muted)}.live .dot{background:var(--ok)}.dead .dot{background:var(--bad)}
.muted{color:var(--muted);font-size:13px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:12px}
.tile,.card{background:var(--panel);border:1px solid var(--line);border-radius:10px;padding:14px 16px;min-width:0}
.tile .l{color:var(--muted);font-size:13px}.tile .n{font-size:26px;font-variant-numeric:tabular-nums;margin-top:2px;overflow-wrap:anywhere}.tile .s{color:var(--muted);font-size:12px}
.grid2{display:grid;grid-template-columns:repeat(auto-fit,minmax(340px,1fr));gap:18px}
.scroll{overflow:auto;max-height:420px}
table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums}
th{text-align:left;color:var(--muted);font-size:12px;font-weight:600;padding:6px 8px;border-bottom:1px solid var(--line);white-space:nowrap;position:sticky;top:0;background:var(--panel)}
td{padding:6px 8px;border-bottom:1px solid var(--line);vertical-align:top}
.r{text-align:right;white-space:nowrap}.nw{white-space:nowrap}
.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}
.pill{display:inline-block;padding:0 8px;border-radius:999px;border:1px solid var(--line);font-size:12px;white-space:nowrap}
.empty{color:var(--muted);margin:4px 0 0}
svg{display:block;width:100%;height:240px}svg text{fill:var(--muted);font-size:12px}
.note{color:var(--muted);font-size:12px;max-width:80ch}
</style></head><body><main>
<header><h1>memebot 실시간 현황</h1><span id="status" class="status"><span class="dot"></span><span id="statusText">연결 중</span></span>
<span class="muted" id="clock"></span></header>
<p class="note">모의매매 화면이다. 체결가는 시세와 풀 모델로 추정한 값이며 실제 수익이 아니다. 2초마다 자동 갱신된다.</p>
<section class="tiles">
<div class="tile"><div class="l">현재 자산 (평가 포함)</div><div class="n" id="equity">—</div><div class="s" id="start"></div></div>
<div class="tile"><div class="l">수익률</div><div class="n" id="ret">—</div><div class="s">시작 자산 대비</div></div>
<div class="tile"><div class="l">현금</div><div class="n" id="cash">—</div><div class="s" id="openN"></div></div>
<div class="tile"><div class="l">승률</div><div class="n" id="win">—</div><div class="s" id="wl"></div></div>
<div class="tile"><div class="l">진행</div><div class="n" id="prog">—</div><div class="s" id="progS"></div></div>
</section>
<section class="tiles">
<div class="tile"><div class="l">포착한 후보</div><div class="n" id="an">—</div><div class="s">신규 페어, 거래량 급증</div></div>
<div class="tile"><div class="l">필터 탈락</div><div class="n" id="fi">—</div><div class="s">유동성 부족, 러그체크</div></div>
<div class="tile"><div class="l">패스</div><div class="n" id="pa">—</div><div class="s">돌파 없음 등</div></div>
<div class="tile"><div class="l">진입</div><div class="n" id="ex">—</div><div class="s">모의 매수 체결</div></div>
<div class="tile"><div class="l">돌파 대기</div><div class="n" id="pe">—</div><div class="s">결론 전 후보</div></div>
</section>
<section class="card"><h2>자산 변화</h2><svg id="chart" role="img" aria-label="시간에 따른 계좌 자산"></svg></section>
<div class="grid2">
<section class="card"><h2>보유 중</h2><div class="scroll"><table><thead><tr><th>종목</th><th class="r">투입</th><th class="r">평가</th><th class="r">등락</th><th class="r">보유</th></tr></thead><tbody id="pos"></tbody></table></div><p class="empty" id="posE"></p></section>
<section class="card"><h2>돌파 대기 후보</h2><div class="scroll"><table><thead><tr><th>종목</th><th class="r">대기</th><th>포착 사유</th></tr></thead><tbody id="pend"></tbody></table></div><p class="empty" id="pendE"></p></section>
</div>
<section class="card"><h2>청산 완료 거래</h2><div class="scroll"><table><thead><tr><th>청산 시각</th><th>종목</th><th class="r">투입</th><th class="r">손익</th><th class="r">수익률</th><th>청산 사유</th></tr></thead><tbody id="closed"></tbody></table></div><p class="empty" id="closedE"></p></section>
<section class="card"><h2>결정 기록 (최신순)</h2><div class="scroll"><table><thead><tr><th>시각</th><th>구분</th><th>종목</th><th>내용</th></tr></thead><tbody id="log"></tbody></table></div></section>
</main><script>
const $=id=>document.getElementById(id);
const usd=v=>'$'+Number(v).toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2});
const spct=v=>(v>0?'+':'')+v.toFixed(1)+'%';
const p2=n=>String(n).padStart(2,'0');
const tm=ts=>{const d=new Date(ts*1000);return p2(d.getHours())+':'+p2(d.getMinutes())+':'+p2(d.getSeconds())};
const KO=[["new pair","신규 페어"],["volume surge","거래량 급증"],["no breakout above 1h high within","1시간 고가 돌파 없음, 대기"],["1h high unavailable within","1시간 고가 확인 불가, 대기"],["max open positions reached","동시 보유 한도 도달"],["liquidity pulled","유동성 이탈"],["liquidity","유동성"],["take profit","익절"],["trailing stop","추적 손절"],["breakeven stop","본전 청산"],["scale out","분할 익절"],["recovered","회수"],["from high","(최고가 대비)"],["peak","최고 수익"],["top10 holders","상위 10개 지갑"],["top holder","최대 보유 지갑"],["insider holders","내부자 지갑"],["holder data unavailable","보유자 정보 없음"],["stop loss","손절"],["volume dropped","거래량 감소"],["from peak","(정점 대비)"],["max hold","최대 보유시간"],["rug check unavailable","러그체크 조회 불가"],["rug score","러그 점수"],["LP lock","LP 락"],["danger:","위험:"],["BUY","매수"],["SELL","매도"],["breakout","돌파"],["1h high","1시간 고가"],["of equity","(자산 대비)"],["price feed lost: written off","시세 끊김: 전손 처리"],["slip","슬리피지"],["pnl","손익"],["equity","자산"],["age","생성 후"],["resumed after","재개, 정지 시간"],["price feed failing","시세 조회 실패"],["price feed recovered after","시세 조회 복구, 중단 시간"],["run until","종료 예정"]];
const ko=s=>KO.reduce((a,[x,y])=>a.split(x).join(y),s||'');
const KIND={START:'시작',FEED:'시세 연결',PLAN:'일정',SEED:'이어받기',RESUME:'재개',SETUP:'후보 포착',FILTER:'필터 탈락',PASS:'패스',ENTRY:'진입',EXIT:'청산',SUMMARY:'종료'};
const KC={FILTER:'bad',PASS:'warn',ENTRY:'ok',EXIT:'ok'};
function rows(tb,list,make){tb.replaceChildren(...list.map(r=>{const tr=document.createElement('tr');make(r).forEach(([t,c])=>{const td=document.createElement('td');if(t instanceof Node)td.appendChild(t);else td.textContent=t;if(c)td.className=c;tr.appendChild(td)});return tr}))}
function chart(pts,start){const el=$('chart'),W=el.clientWidth||800,H=240,m={t:14,r:74,b:24,l:58};el.setAttribute('viewBox','0 0 '+W+' '+H);
 if(!pts.length){el.replaceChildren();return}
 let x0=pts[0][0],x1=pts[pts.length-1][0];if(x1-x0<300)x1=x0+300;
 let lo=Math.min(start,...pts.map(p=>p[1])),hi=Math.max(start,...pts.map(p=>p[1]));const pad=Math.max((hi-lo)*.15,hi*.005);lo-=pad;hi+=pad;
 const X=t=>m.l+(t-x0)/(x1-x0)*(W-m.l-m.r),Y=v=>H-m.b-(v-lo)/(hi-lo)*(H-m.t-m.b);
 const ns='http://www.w3.org/2000/svg',mk=(n,a,t)=>{const e=document.createElementNS(ns,n);for(const k in a)e.setAttribute(k,a[k]);if(t!==undefined)e.textContent=t;return e};
 const out=[];for(let i=0;i<=3;i++){const v=lo+(hi-lo)*i/3;out.push(mk('line',{x1:m.l,x2:W-m.r,y1:Y(v),y2:Y(v),stroke:'var(--line)'}));out.push(mk('text',{x:m.l-8,y:Y(v)+4,'text-anchor':'end'},'$'+v.toFixed(v<1000?1:0)))}
 const n=Math.max(2,Math.floor((W-m.l-m.r)/120));for(let i=0;i<=n;i++){const t=x0+(x1-x0)*i/n;out.push(mk('text',{x:X(t),y:H-6,'text-anchor':'middle'},tm(t).slice(0,5)))}
 out.push(mk('line',{x1:m.l,x2:W-m.r,y1:Y(start),y2:Y(start),stroke:'var(--muted)','stroke-dasharray':'4 4'}));
 out.push(mk('polyline',{points:pts.map(p=>X(p[0]).toFixed(1)+','+Y(p[1]).toFixed(1)).join(' '),fill:'none',stroke:'var(--accent)','stroke-width':2}));
 const L=pts[pts.length-1];out.push(mk('circle',{cx:X(L[0]),cy:Y(L[1]),r:4,fill:'var(--accent)'}));
 const lab=mk('text',{x:X(L[0])+8,y:Y(L[1])+4},usd(L[1]));lab.style.fill='var(--fg)';out.push(lab);el.replaceChildren(...out)}
let last=0;
function render(d){const s=d.summary;last=Date.now();
 $('status').className='status '+(d.running?'live':'');$('statusText').textContent=d.running?'실행 중 ('+d.mode+')':'종료됨';
 $('clock').textContent='마지막 갱신 '+tm(d.now);
 $('equity').textContent=usd(s.equity);$('start').textContent='시작 '+usd(s.start_equity);
 const ret=(s.equity/s.start_equity-1)*100;$('ret').textContent=spct(ret);$('ret').className='n '+(ret>0?'ok':ret<0?'bad':'');
 $('cash').textContent=usd(d.cash);$('openN').textContent='보유 중 '+s.open+'건';
 $('win').textContent=s.closed?(s.win_rate*100).toFixed(1)+'%':'—';$('wl').textContent=s.wins+'승 '+s.losses+'패 (청산 '+s.closed+'건)';
 $('prog').textContent=Math.min(100,d.elapsed/(d.hours*3600)*100).toFixed(0)+'%';$('progS').textContent=(d.elapsed/3600).toFixed(2)+' / '+d.hours+'시간';
 $('an').textContent=s.analyzed;$('fi').textContent=s.filtered;$('pa').textContent=s.passed;$('ex').textContent=s.executed;$('pe').textContent=s.pending;
 chart(d.curve,s.start_equity);
 rows($('pos'),d.positions,p=>[[p.symbol],[usd(p.cost),'r'],[usd(p.value),'r'],[spct(p.chg_pct),'r '+(p.chg_pct>0?'ok':'bad')],[p.held_min.toFixed(0)+'분','r']]);
 $('posE').textContent=d.positions.length?'':'보유 중인 포지션이 없다.';
 rows($('pend'),d.pending,p=>[[p.symbol],[p.age_min.toFixed(0)+'분','r'],[ko(p.rationale.join('; '))]]);
 $('pendE').textContent=d.pending.length?'':'대기 중인 후보가 없다.';
 rows($('closed'),d.closed.slice().reverse(),t=>{const c=t.pnl>0?'ok':'bad';return[[tm(t.exit_ts),'nw'],[t.symbol],[usd(t.allocated),'r'],[(t.pnl>0?'+':'−')+usd(Math.abs(t.pnl)),'r '+c],[spct(t.pnl/t.allocated*100),'r '+c],[ko(t.reason)]]});
 $('closedE').textContent=d.closed.length?'':'아직 청산된 거래가 없다. 시작 후 약 1시간은 가격 이력을 쌓는 구간이라 진입이 드물다.';
 rows($('log'),d.log.slice().reverse(),e=>{const p=document.createElement('span');p.className='pill '+(KC[e.kind]||'');p.textContent=KIND[e.kind]||e.kind;return[[tm(e.ts),'nw'],[p],[e.symbol],[ko(e.msg)]]})}
async function poll(){try{const r=await fetch('/api/state',{cache:'no-store'});render(await r.json())}catch(e){if(Date.now()-last>8000){$('status').className='status dead';$('statusText').textContent='봇과 연결 끊김 (봇이 꺼졌는지 확인)'}}}
poll();setInterval(poll,2000);
</script></body></html>
"""


class LiveServer:
    def __init__(self, host, port):
        self.payload = b"{}"
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                if self.path.startswith("/api/state"):
                    body, ctype = outer.payload, "application/json; charset=utf-8"
                elif self.path in ("/", "/index.html"):
                    body, ctype = PAGE.encode("utf-8"), "text/html; charset=utf-8"
                else:
                    self.send_error(404)
                    return
                self.send_response(200)
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *a):
                pass

        self.httpd = ThreadingHTTPServer((host, port), H)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def update(self, state):
        self.payload = json.dumps(state, ensure_ascii=False).encode("utf-8")
